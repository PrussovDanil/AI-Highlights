"""Windows user-bound credential storage for the private Telegram notifier."""
import ctypes as ct
from ctypes import wintypes as wt
import os
from pathlib import Path
import re
import tempfile

KEY = Path("secrets/notify.dpapi")


class Blob(ct.Structure):
    _fields_ = [("size", wt.DWORD), ("data", ct.c_void_p)]


def protect(value: bytes, *, decrypt: bool = False) -> bytes:
    dll = ct.WinDLL("crypt32", use_last_error=True)
    fn = dll.CryptUnprotectData if decrypt else dll.CryptProtectData
    buf = ct.create_string_buffer(value)
    src = Blob(len(value), ct.addressof(buf))
    dst = Blob()
    if not fn(ct.byref(src), None, None, None, None, 1, ct.byref(dst)):
        raise OSError("Windows credential store unavailable")
    try:
        return ct.string_at(dst.data, dst.size)
    finally:
        ct.memset(dst.data, 0, dst.size)
        ct.windll.kernel32.LocalFree(ct.c_void_p(dst.data))


def load() -> str:
    return protect(KEY.read_bytes(), decrypt=True).decode("ascii")


def install() -> None:
    import msvcrt
    print("Waiting for hidden input", flush=True)
    token = ""
    while True:
        c = msvcrt.getwch()
        if c in "\r\n":
            break
        if c == "\x03":
            raise KeyboardInterrupt
        token = token[:-1] if c == "\b" else token+c
    if not re.fullmatch(r"[0-9]{6,15}:[\w-]{30,80}", token, re.ASCII):
        raise ValueError("Invalid token format")
    data = protect(token.encode("ascii"))
    if protect(data, decrypt=True).decode("ascii") != token:
        raise RuntimeError("Credential verification failed")
    KEY.parent.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=KEY.parent, delete=False) as out:
        out.write(data)
    os.replace(out.name, KEY)
    print("Stored for this Windows user")


if __name__ == "__main__":
    install()
