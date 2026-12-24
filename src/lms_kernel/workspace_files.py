"""Small-file operations shared by the loopback service and Colab kernel."""

import base64
import errno
import os
import re
import stat
from contextlib import contextmanager
from pathlib import Path

MAX_BYTES = 16 * 1024 * 1024
MAX_LIST = 2000


def valid_name(name):
    return (isinstance(name, str) and len(name) <= 96
            and re.fullmatch(r"lab-[a-zA-Z0-9_-]+-[a-f0-9]{24}", name) is not None)


def component(value):
    if (not isinstance(value, str) or not value or value.startswith(".") or not value.isprintable()
            or "/" in value or "\\" in value or len(value.encode()) > 255):
        raise ValueError
    return value


def folder(root, name):
    if not valid_name(name):
        raise ValueError
    if root.resolve() != root.absolute():
        raise ValueError
    path = root / name
    if path.is_symlink():
        raise ValueError
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.resolve() != path.absolute():
        raise ValueError
    return path


@contextmanager
def directory(root, name, parts):
    if not isinstance(parts, list) or len(parts) > 32:
        raise ValueError
    flags = os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY
    fd = os.open(folder(root, name), flags)
    try:
        for part in parts:
            child = os.open(component(part), flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def kind(info):
    if stat.S_ISDIR(info.st_mode):
        return "dir"
    if stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
        return "file"
    raise ValueError


def _task(root, name, req):
    if not isinstance(req, dict):
        raise ValueError
    op = req.get("op")
    with directory(root, name, req.get("dir")) as fd:
        if op == "list":
            entries = []
            with os.scandir(fd) as items:
                for item in items:
                    try:
                        component(item.name)
                        info = item.stat(follow_symlinks=False)
                        item_type = kind(info)
                    except (ValueError, FileNotFoundError):
                        continue
                    if len(entries) >= MAX_LIST:
                        return {"entries": entries, "truncated": True}
                    entries.append({"name": item.name, "kind": item_type, "size": info.st_size})
            return {"entries": entries}
        leaf = component(req.get("name"))
        if op == "mkdir":
            os.mkdir(leaf, mode=0o700, dir_fd=fd)
        elif op == "upload":
            encoded = req.get("data")
            if not isinstance(encoded, str):
                raise ValueError
            raw = base64.b64decode(encoded, validate=True)
            if len(raw) > MAX_BYTES:
                return {"error": "파일은 16 MiB까지 전송할 수 있습니다."}
            out = os.open(leaf, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
            try:
                with os.fdopen(out, "wb") as stream:
                    stream.write(raw)
                    stream.flush()
                    os.fsync(stream.fileno())
            except OSError:
                os.unlink(leaf, dir_fd=fd)
                raise
        elif op == "read":
            if kind(os.stat(leaf, dir_fd=fd, follow_symlinks=False)) != "file":
                raise ValueError
            src = os.open(leaf, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            try:
                if kind(os.fstat(src)) != "file":
                    raise ValueError
                with os.fdopen(src, "rb", closefd=False) as stream:
                    raw = stream.read(MAX_BYTES + 1)
                if len(raw) > MAX_BYTES:
                    return {"error": "파일은 16 MiB까지 전송할 수 있습니다."}
                return {"data": base64.b64encode(raw).decode("ascii")}
            finally:
                os.close(src)
        elif op in ("delete", "rename"):
            entry = kind(os.stat(leaf, dir_fd=fd, follow_symlinks=False))
            if op == "delete":
                (os.rmdir if entry == "dir" else os.unlink)(leaf, dir_fd=fd)
            else:
                target = component(req.get("target"))
                try:
                    os.stat(target, dir_fd=fd, follow_symlinks=False)
                except FileNotFoundError:
                    os.rename(leaf, target, src_dir_fd=fd, dst_dir_fd=fd)
                else:
                    raise FileExistsError
        else:
            raise ValueError
        return {"ok": True}


def file_request(root, name, req):
    try:
        return _task(root, name, req)
    except FileExistsError:
        return {"error": "같은 이름이 이미 있습니다. 다른 이름을 사용하세요."}
    except FileNotFoundError:
        return {"error": "파일이나 폴더를 찾을 수 없습니다. 새로고침하세요."}
    except ValueError:
        return {"error": "경로와 파일 이름을 확인하세요. 숨김 파일과 링크는 지원하지 않습니다."}
    except OSError as e:
        if e.errno == errno.ENOTEMPTY:
            return {"error": "빈 폴더만 삭제할 수 있습니다."}
        return {"error": "파일 작업에 실패했습니다. 경로와 권한, 저장 공간을 확인하세요."}


def root_for(remote):
    return Path("/content/LMS") if remote else Path.home() / "LMS" / "workspace"
