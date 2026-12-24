import json
import threading
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection

import pytest

from lms_kernel.workspace import Book, make_server, revision

ORIGIN = "https://lms.example.org"


def data(text):
    return json.dumps({"nbformat": 4, "nbformat_minor": 4, "metadata": {}, "cells": [
        {"cell_type": "markdown", "metadata": {}, "source": text}
    ]}).encode()


@pytest.fixture
def local(tmp_path):
    with make_server(tmp_path, "lab", ORIGIN, 0) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()

        def request(method="GET", body=None, origin=ORIGIN, path="/lms/workspace/lab", auth=True, tag='"new"'):
            conn = HTTPConnection(*server.server_address, timeout=2)
            headers = {"Origin": origin, "If-Match": tag}
            if auth:
                headers["Authorization"] = "token " + server.token
            conn.request(method, path, body, headers)
            r = conn.getresponse()
            result = r.status, r.headers, r.read()
            conn.close()
            return result

        try:
            yield request
        finally:
            server.shutdown()
            thread.join()


def test_independent_of_compute(local, tmp_path):
    assert local("OPTIONS", auth=False)[1]["Access-Control-Allow-Origin"] == ORIGIN
    assert local()[0] == 204
    assert local("PUT", data("first"))[0] == 204
    _, headers, body = local()
    assert body == data("first")
    assert local("PUT", data("next"), tag=headers["ETag"])[0] == 204
    assert Book(tmp_path, "lab").read() == data("next")
    assert (tmp_path / "lab.bak.ipynb").read_bytes() == body
    assert local("PUT", data("stale"), tag=headers["ETag"])[0] == 409
    assert local("PUT", b"invalid")[0] == 422
    assert local()[2] == data("next")


def test_access(local, tmp_path):
    assert local(auth=False)[0] == 403
    assert local(origin="https://elsewhere.invalid")[0] == 404
    assert local(path="/lms/workspace/other")[0] == 404
    with pytest.raises(ValueError):
        Book(tmp_path, "../outside")
    other = tmp_path / "other"
    other.write_bytes(data("private"))
    (tmp_path / "lab.ipynb").symlink_to(other)
    assert local()[0] == 500
    assert local("PUT", data("replace"))[0] == 500
    assert other.read_bytes() == data("private")


def test_conflict(local, tmp_path):
    with ThreadPoolExecutor(2) as pool:
        codes = list(pool.map(lambda s: local("PUT", data(s))[0], ("one", "two")))
    assert sorted(codes) == [204, 409]
    _, headers, _ = local()
    (tmp_path / "lab.ipynb").write_bytes(data("edited externally"))
    assert local("PUT", data("overwrite"), tag=headers["ETag"])[0] == 409


def test_failed_write_keeps_original(tmp_path, monkeypatch):
    book = Book(tmp_path, "lab")
    book.save(data("old"), revision(None))

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr("os.replace", fail)
    with pytest.raises(OSError):
        book.save(data("new"), revision(data("old")))
    assert book.read() == data("old")
    assert list(tmp_path.iterdir()) == [book.path]
