"""One local notebook per invocation, independent of the Jupyter/Colab lifecycle."""

import argparse
import hashlib
import json
import os
import re
import secrets
import stat
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .workspace_files import file_request, valid_name

LIMIT = 32 * 1024 * 1024
BOOK = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,95}")


class Failure(Exception):
    pass


def validate(raw):
    if len(raw) > LIMIT:
        raise Failure(413)
    try:
        data = json.loads(raw.decode("utf-8"), parse_constant=lambda _: None)
        if not isinstance(data, dict) or data.get("nbformat") != 4 or not isinstance(data.get("cells"), list):
            raise Failure(422)
        for cell in data["cells"]:
            if not isinstance(cell, dict) or cell.get("cell_type") not in ("code", "markdown", "raw"):
                raise Failure(422)
            source = cell.get("source")
            if not isinstance(source, str) and not (isinstance(source, list) and all(isinstance(x, str) for x in source)):
                raise Failure(422)
    except (ValueError, RecursionError):
        raise Failure(422) from None


def revision(raw):
    return '"' + hashlib.sha256(raw).hexdigest() + '"' if raw is not None else '"new"'


class Book:
    def __init__(self, root, name):
        if not BOOK.fullmatch(name):
            raise ValueError("invalid notebook name")
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if root.resolve() != root.absolute():
            raise ValueError("작업 폴더에는 심볼릭 링크를 사용할 수 없습니다.")
        self.path = root / (name + ".ipynb")
        self.lock = threading.Lock()

    def read(self):
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return None
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise Failure(403)
            with os.fdopen(fd, "rb", closefd=False) as f:
                raw = f.read(LIMIT + 1)
            validate(raw)
            return raw
        finally:
            os.close(fd)

    def replace(self, path, raw):
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            try:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
                os.replace(f.name, path)
            finally:
                Path(f.name).unlink(missing_ok=True)

    def save(self, raw, expected):
        validate(raw)
        with self.lock:
            old = self.read()
            if old == raw:
                return
            if revision(old) != expected:
                raise Failure(409)
            if old is not None:
                self.replace(self.path.with_suffix(".bak.ipynb"), old)
            if self.read() != old:
                raise Failure(409)
            self.replace(self.path, raw)


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, *args):
        pass

    def handle_book(self):
        server = self.server
        allowed = self.headers.get("Origin") == server.origin
        payload = b""
        etag = None
        try:
            if not allowed:
                raise Failure(404)
            action = {"/lms/compute": "status", "/lms/compute/start": "start",
                      "/lms/compute/stop": "stop"}.get(self.path)
            gpu = "T4"
            if self.path.startswith("/lms/compute/start/"):
                action = "start"
                gpu = self.path.removeprefix("/lms/compute/start/")
            name = self.path.removeprefix("/lms/workspace/")
            files = self.path.startswith("/lms/files/")
            if files:
                name = self.path.removeprefix("/lms/files/")
                if not server.compute or not valid_name(name) or self.command not in ("POST", "OPTIONS"):
                    raise Failure(404)
            elif action:
                if not server.compute or self.command not in ("OPTIONS", "GET" if action == "status" else "POST"):
                    raise Failure(404)
            elif (not self.path.startswith("/lms/workspace/") or self.command == "POST"
                  or not BOOK.fullmatch(name)
                  or (server.book and name != server.book.path.stem)
                  or (not server.book and not valid_name(name))):
                raise Failure(404)
            if self.command == "OPTIONS":
                status = 204
            else:
                auth = self.headers.get("Authorization", "").encode()
                if not secrets.compare_digest(auth, ("token " + (server.control_token if action else server.token)).encode()):
                    raise Failure(403)
                if files:
                    size = int(self.headers.get("Content-Length", "-1"))
                    if not 0 < size <= LIMIT:
                        raise Failure(413)
                    req = json.loads(self.rfile.read(size))
                    with server.write_lock:
                        result = file_request(server.root, name, req)
                    payload = json.dumps(result).encode()
                    status = 200
                elif action:
                    expected = self.headers.get("If-Match") if action == "stop" else None
                    payload = json.dumps(server.compute.request(action, gpu, expected)).encode()
                    status = 200
                else:
                    book = server.book or Book(server.root, name)
                    book.lock = server.write_lock
                    if self.command == "GET":
                        raw = book.read()
                        status = 200 if raw is not None else 204
                        payload = raw or b""
                    else:
                        size = int(self.headers.get("Content-Length", "-1"))
                        if size < 1 or size > LIMIT:
                            raise Failure(413)
                        raw = self.rfile.read(size)
                        if len(raw) != size:
                            raise Failure(400)
                        book.save(raw, self.headers.get("If-Match"))
                        status = 204
                    etag = revision(raw)
        except Failure as e:
            status = e.args[0]
        except ValueError:
            status = 400
        except OSError:
            status = 500
        self.send_response(status)
        if allowed:
            self.send_header("Access-Control-Allow-Origin", server.origin)
            self.send_header("Access-Control-Allow-Methods", "GET, PUT, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type, If-Match")
            self.send_header("Access-Control-Expose-Headers", "ETag")
            self.send_header("Access-Control-Allow-Private-Network", "true")
        if etag:
            self.send_header("ETag", etag)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_OPTIONS = do_GET = do_PUT = do_POST = handle_book


def make_server(root, name, origin, port=8890, compute=None):
    parsed = urlsplit(origin)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or origin != f"{parsed.scheme}://{parsed.netloc}":
        raise ValueError("LMS 주소를 확인하세요.")
    book = Book(root, name) if name is not None else None
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.root = root
    server.write_lock = threading.Lock()
    server.compute = compute
    server.control_token = secrets.token_urlsafe(32)
    server.origin = origin
    server.book = book
    server.token = secrets.token_urlsafe(32)
    return server


def main():
    parser = argparse.ArgumentParser(description="과제 노트북 한 개를 내 PC에 저장합니다.")
    parser.add_argument("--origin", required=True)
    parser.add_argument("--book", required=True)
    args = parser.parse_args()
    try:
        with make_server(Path.home() / "LMS" / "workspace", args.book, args.origin) as server:
            print(f"저장 파일: {server.book.path}\n저장 토큰: {server.token}", flush=True)
            print("LMS 작업 공간에만 입력하세요. 종료하려면 Ctrl+C를 누르세요.")
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    except (ValueError, OSError) as e:
        parser.error(f"저장 서비스를 시작하지 못했습니다. 다른 과제의 저장 창과 경로를 확인하세요. {e}")


if __name__ == "__main__":
    main()
