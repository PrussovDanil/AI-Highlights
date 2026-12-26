"""Keep model state in a disposable worker and commit results in the caller."""

import ctypes
import multiprocessing as mp
import os
import sys
import threading
import time
from contextlib import contextmanager
from ctypes import wintypes
from multiprocessing.connection import Connection
from typing import Any, Callable, Iterator

from app.events import Event, write_event
from app.resources import MAX_AGE, Guard, ResourceError


class _Basic(ctypes.Structure):
    _fields_ = [
        ("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64),
        ("flags", wintypes.DWORD), ("minimum", ctypes.c_size_t), ("maximum", ctypes.c_size_t),
        ("active", wintypes.DWORD), ("affinity", ctypes.c_size_t),
        ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD),
    ]


class _Extended(ctypes.Structure):
    _fields_ = [("basic", _Basic), ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]


def _job(handle: int) -> Callable[[], None]:
    """Only the parent owns this non-inheritable Windows job handle."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    job = wintypes.HANDLE(kernel.CreateJobObjectW(None, None))
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    info = _Extended()
    info.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not (kernel.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
            and kernel.AssignProcessToJobObject(job, wintypes.HANDLE(handle))):
        error = ctypes.get_last_error()
        kernel.CloseHandle(job)
        raise ctypes.WinError(error)
    return lambda: kernel.CloseHandle(job)


def _serve(pipe: Connection, factory: Callable, params: tuple) -> None:
    # No model initialization or descendant process before the job is attached.
    with pipe:
        try:
            if pipe.recv() != "start":
                return
            with factory(*params) as compute:
                pipe.send((True, None))
                while (args := pipe.recv()) is not None:
                    pipe.send((True, compute(*args)))
        except (EOFError, BrokenPipeError):
            return
        except Exception:
            pipe.send((False, None))


class Worker:
    def __init__(self, guard: Guard, factory: Callable, params: tuple):
        self.guard = guard
        self.factory = factory
        self.params = params
        self.pipe: Connection | None = None
        self.done = threading.Event()
        self.interrupted = threading.Event()
        self.fault = False

    def _watch(self, generation: int) -> None:
        while not self.done.is_set():
            with self.guard.lock:
                self.fault = bool(self.guard.error or time.monotonic() - self.guard.updated > MAX_AGE)
                if self.fault or self.guard.generation != generation:
                    self.interrupted.set()
                    self.release()
                    self.release = lambda: None
                    self.process.terminate()
                    return
                self.guard.lock.wait(0.1)

    def _start(self) -> None:
        self.guard.checkpoint()
        with self.guard.lock:
            generation = self.guard.generation
            if self.guard.mode == "pause" or self.guard.error:
                raise ResourceError("Запуск прерван монитором ресурсов.")
        ctx = mp.get_context("spawn")
        parent, child = ctx.Pipe()
        self.process = ctx.Process(target=_serve, args=(child, self.factory, self.params))
        try:
            self.process.start()
        except BaseException:
            parent.close()
            raise
        finally:
            child.close()
        self.pipe = parent
        self.done.clear()
        self.interrupted.clear()
        self.fault = False
        self.watch = threading.Thread(target=self._watch, args=(generation,), daemon=True)
        self.release = lambda: None
        try:
            if os.name == "nt":
                self.release = _job(self.process.sentinel)
            self.watch.start()
        except BaseException:
            self.process.terminate()
            self.close()
            raise

    def close(self) -> None:
        if self.pipe is None:
            return
        self.done.set()
        if self.watch.ident is not None:
            self.watch.join()
        try:
            if self.process.is_alive() and not self.interrupted.is_set():
                try:
                    self.pipe.send(None)
                except OSError:
                    pass
                self.process.join(2)
        finally:
            self.pipe.close()
            self.pipe = None
            self.release()
            if self.process.is_alive():
                self.process.terminate()
            self.process.join(5)
            if self.process.is_alive():
                raise ResourceError("Не удалось завершить вычислительный процесс.")
            self.process.close()

    def _exchange(self, request: Any) -> Any:
        assert self.pipe is not None
        self.pipe.send(request)
        ok, result = self.pipe.recv()
        if not ok:
            raise RuntimeError("Ошибка локальной модели.")
        return result

    def __call__(self, *args: Any) -> Any:
        for attempt in range(2):
            try:
                if self.pipe is None:
                    self._start()
                    self._exchange("start")
                self.guard.checkpoint()
                if not self.interrupted.is_set():
                    result = self._exchange(args)
                    if not self.interrupted.is_set():
                        return result
            except (EOFError, OSError) as exc:
                if not self.interrupted.is_set():
                    raise RuntimeError("Потеряна связь с моделью.") from exc
            self.close()
            if self.guard.error:
                raise self.guard.error
            if self.fault:
                raise ResourceError("Вычисление остановлено из-за сбоя мониторинга или нехватки ресурсов.")
            write_event(Event.RESOURCE_INTERRUPT)
            if attempt:
                raise ResourceError("Повторное превышение температуры. Обработка остановлена.")
            print("Вычисление прервано. Ожидаю охлаждения для повтора блока.", file=sys.stderr)
            self.guard.checkpoint()
            write_event(Event.RESOURCE_RETRY)


@contextmanager
def managed(checkpoint: Callable[[], None], factory: Callable, *params: Any) -> Iterator[Callable]:
    if isinstance(checkpoint, Guard):
        worker = Worker(checkpoint, factory, params)
        try:
            yield worker
        finally:
            worker.close()
    else:
        checkpoint()
        with factory(*params) as compute:
            yield compute
