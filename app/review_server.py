"""Read-only loopback review pages with a stable browser permission scope."""
import argparse
import hashlib
import html
import json
import os
import re
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from app.recording_cache import atomic_json

PORT = 18642
ROOT = Path("workspace")
CATALOG = "review-pages"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def checked(root: Path, file: Path) -> Path:
    relative = file.absolute().relative_to(root.absolute())
    if ".." in relative.parts or file.is_symlink():
        raise ValueError("Invalid review path")
    real = file.resolve(strict=True)
    real.relative_to(root.resolve(strict=True))
    if not real.is_file():
        raise ValueError("Missing review file")
    return real


def register(page: Path, title: str, count: int, *, voice: bool, root: Path = ROOT) -> str:
    if not 1 <= count <= 20 or page.suffix != ".html" or not title.strip():
        raise ValueError("Invalid review")
    raw = checked(root, page).read_bytes()
    key = digest(raw)[:24]
    folder = page.parent.parent if voice else page.parent
    files = {"form/review.html" if voice else "review.html": page}
    for i in range(1, count + 1):
        name = f"{i:02}.mp4"
        files[name] = folder / name
    paths = {name: checked(root, path).relative_to(root.resolve()).as_posix()
             for name, path in files.items()}
    record = dict(title=title, voice=voice, paths=paths, sha256=digest(raw))
    target = root / CATALOG / (key + ".json")
    if not target.exists() or json.loads(target.read_bytes()) != record:
        atomic_json(target, record)
    return f"http://localhost:{PORT}/{key}/{next(iter(files))}"


def page_record(root: Path, key: str) -> dict:
    if not re.fullmatch("[0-9a-f]{24}", key):
        raise ValueError("Invalid page")
    data = json.loads(checked(root, root / CATALOG / (key + ".json")).read_bytes())
    if data["sha256"][:24] != key:
        raise ValueError("Changed review")
    return data


def index(root: Path) -> bytes:
    cards = []
    for path in sorted((root / CATALOG).glob("*.json"), key=lambda x: x.stat().st_mtime_ns, reverse=True):
        entry = page_record(root, path.stem)
        page = "form/review.html" if entry["voice"] else "review.html"
        label = "Юмор, монтаж и голос" if entry["voice"] else "Визуальные шутки без звука"
        cards.append(f'<a href="/{path.stem}/{page}"><b>{html.escape(entry["title"])}</b>'
                     f'<span>{label} · {len(entry["paths"])-1} видео</span></a>')
    return ("""<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AI Highlights · Подборки</title><style>
body{background:#10151c;color:#f4f6ff;font:17px/1.5 system-ui;margin:8vh auto;padding:0 20px;max-width:720px}
small{color:#87dfd3;letter-spacing:.14em}h1{font-size:34px}a{display:block;background:#1b2531;
color:inherit;border:1px solid #3c5063;border-radius:14px;padding:20px;margin:14px 0;text-decoration:none}
a:hover,a:focus{border-color:#87dfd3}b{font-size:21px}span{display:block;color:#a8f4de}
p{color:#bac6d4}</style><small>AI HIGHLIGHTS · ЛОКАЛЬНО</small><h1>Подборки для оценки</h1>"""
            + "".join(cards) + """<p>Обнови страницу, чтобы увидеть новые подборки.
Черновики сохраняются в этом браузере. Скачай оценки перед очисткой данных сайта.</p></html>""").encode()


class Server(ThreadingHTTPServer):
    allow_reuse_address = False

    def __init__(self, root: Path, port: int = PORT):
        self.root = root.resolve(strict=True)
        super().__init__(("127.0.0.1", port), Review)

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class Review(BaseHTTPRequestHandler):
    server: Server
    timeout = 15

    def log_message(self, *args):
        pass

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if (self.headers.get("Host") != f"localhost:{self.server.server_port}"
                or self.headers.get("Sec-Fetch-Site") == "cross-site"
                and self.headers.get("Sec-Fetch-Mode") != "navigate"):
            return self.send_error(403)
        try:
            self.serve()
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass
        except (KeyError, OSError, ValueError, TypeError):
            self.send_error(404)

    def headers_for(self, kind, size, voice=False):
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Permissions-Policy", "camera=(), microphone=" + ("(self)" if voice else "()"))
        self.send_header("Content-Security-Policy", "default-src 'none'; media-src 'self' blob:; "
                         "style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
                         "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        self.end_headers()

    def document(self, body, voice=False):
        self.send_response(200)
        self.headers_for("text/html; charset=utf-8", len(body), voice)
        if self.command == "GET":
            self.wfile.write(body)

    def serve(self):
        root = self.server.root
        if self.path == "/":
            return self.document(index(root))
        match = re.fullmatch(r"/([0-9a-f]{24})/((?:form/)?review\.html|[0-9]{2}\.mp4)", self.path)
        if not match:
            return self.send_error(404)
        key, name = match.groups()
        entry = page_record(root, key)
        path = checked(root, root / entry["paths"][name])
        if name.endswith(".html"):
            body = path.read_bytes()
            if digest(body) != entry["sha256"]:
                return self.send_error(409)
            return self.document(body, entry["voice"])
        if path.name != name:
            return self.send_error(404)
        with path.open("rb") as stream:
            size = os.fstat(stream.fileno()).st_size
            first, last = 0, size-1
            request = self.headers.get("Range")
            if request is not None:
                span = re.fullmatch(r"bytes=([0-9]{0,15})-([0-9]{0,15})", request)
                if not span or not any(span.groups()):
                    return self.send_error(416)
                a, b = span.groups()
                first = int(a) if a else max(0, size-int(b))
                if a and b:
                    last = min(int(b), last)
                if first > last:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    return self.headers_for("video/mp4", 0)
            self.send_response(206 if request else 200)
            self.send_header("Accept-Ranges", "bytes")
            if request:
                self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
            remaining = last-first+1
            self.headers_for("video/mp4", remaining)
            if self.command == "GET":
                stream.seek(first)
                while remaining:
                    part = stream.read(min(65536, remaining))
                    if not part:
                        break
                    self.wfile.write(part)
                    remaining -= len(part)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("start", "stop"))
    args = parser.parse_args()
    stop = ROOT / CATALOG / "STOP"
    stop.parent.mkdir(parents=True, exist_ok=True)
    if args.command == "stop":
        stop.touch()
        return
    with Server(ROOT) as server:
        stop.unlink(missing_ok=True)
        server.timeout = 1
        print(f"http://localhost:{PORT}/", flush=True)
        try:
            while not stop.exists():
                server.handle_request()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
