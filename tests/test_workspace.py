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


def test_workspace_capabilities(tmp_path):
    from lms_kernel.workspace_runtime import Compute

    compute = Compute(ORIGIN, "/missing/colab")
    with make_server(tmp_path, None, ORIGIN, 0, compute) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()

        def call(path, token, method="GET", body=None, origin=ORIGIN):
            conn = HTTPConnection(*server.server_address, timeout=2)
            headers = {"Origin": origin, "Authorization": "token " + token, "If-Match": '"new"'}
            conn.request(method, path, body, headers)
            r = conn.getresponse()
            result = r.status, r.read()
            conn.close()
            return result

        try:
            book = "/lms/workspace/lab-localhost-demo-" + "a"*24
            files = book.replace("/workspace/", "/files/")
            body = json.dumps({"op":"list", "dir":[]}).encode()
            assert call(files, server.control_token, "POST", body)[0] == 403
            assert call(files, server.token, "POST", body, origin="https://other.invalid")[0] == 404
            code, listing = call(files, server.token, "POST", body)
            assert code == 200 and json.loads(listing) == {"entries": []}
            control = "/lms/compute"
            assert call(book, server.control_token)[0] == 403
            assert call(control, server.token)[0] == 403
            assert call(control, server.control_token, origin="https://wrong.test")[0] == 404
            assert call(control + "/start", server.control_token)[0] == 404
            assert call(control + "/start", server.control_token, "POST")[0] == 503
            assert call(control + "/start/missing", server.control_token, "POST")[0] == 400
            assert call(control + "/start/L4", server.token, "POST")[0] == 403
            assert call(book + ".bak", server.token)[0] == 404
            assert call(book, server.token, "PUT", data("A"))[0] == 204
            assert call(book[:-1] + "b", server.token)[0] == 204
            assert call(book, server.token) == (200, data("A"))
            code, payload = call(control, server.control_token)
            assert code == 200 and json.loads(payload)["state"] == "idle"
        finally:
            server.shutdown()
            thread.join()


@pytest.mark.parametrize("gpu", [None, "T4", "L4", "G4", "A100", "H100"])
def test_managed_session_lifecycle(monkeypatch, gpu):
    """No real CLI, GPU, or external network, even when Colab is installed."""
    from lms_kernel import workspace_runtime as module

    compute = module.Compute(ORIGIN, "/missing/colab")
    compute.cli = "mock-colab"
    commands = []
    ready = threading.Event()

    class Process:
        returncode = 0

        def __init__(self, argv, **kwargs):
            commands.append(argv)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def poll(self):
            return self.returncode

    async def serve():
        with compute.lock:
            compute.state = "ready"
        ready.set()
        compute.cancel.wait(3)

    monkeypatch.setattr(module.subprocess, "Popen", Process)
    monkeypatch.setattr(module.subprocess, "run", Process)
    monkeypatch.setattr(compute, "_serve", serve)
    monkeypatch.setattr(compute, "_check_port", lambda: None)
    assert not commands and compute.request("status")["state"] == "idle"
    with pytest.raises(module.Failure):
        compute.request("start", "invalid")
    assert not commands
    result = compute.request("start", gpu) if gpu else compute.request("start")
    assert result["gpu"] == (gpu or "T4")
    name = result["session"]
    assert ready.wait(2)
    with pytest.raises(module.Failure):
        compute.request("start")
    with pytest.raises(module.Failure):
        compute.request("stop", expected_session="stale-session")
    assert compute.request("status")["state"] == "ready"
    assert compute.request("stop", expected_session=name)["state"] == "stopping"
    compute.close()
    assert commands == [["mock-colab", "new", "-s", name, "--gpu", gpu or "T4"],
                        ["mock-colab", "stop", "-s", name]]
    assert compute.state == "idle"


def test_attachment_folder_and_kernel(tmp_path, monkeypatch):
    import os
    from lms_kernel import frontend, workspace_files

    name = "lab-localhost-demo-" + "a" * 24
    pc, vm = tmp_path / "pc", tmp_path / "vm"
    monkeypatch.setattr(workspace_files, "root_for", lambda remote: vm if remote else pc)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(frontend.workspace_dir, "_current", None, raising=False)
    frontend.workspace_dir(name, 0)
    assert os.getcwd() == str(pc / name)
    req = {"op": "upload", "name": "데이터.csv", "data": "YSxiCg==", "dir": []}
    assert workspace_files.file_request(pc, name, req) == {"ok": True}
    assert (pc / name / "데이터.csv").read_bytes() == b"a,b\n"
    assert "error" in workspace_files.file_request(pc, name, {**req, "data": ""})
    frontend.workspace_dir(name, 1)
    assert os.getcwd() == str(vm / name)
    assert frontend.workspace_files(name, json.dumps({"op": "list", "dir": []})).data["entries"] == []
    assert frontend.workspace_files(name, json.dumps(req)).data["ok"]
    assert frontend.workspace_files(name, json.dumps({**req, "op":"read"})).data["data"] == req["data"]


def test_attachment_operations(tmp_path):
    from lms_kernel.workspace_files import file_request

    name = "lab-localhost-demo-" + "b" * 24

    def run(op, leaf="", path=None, **options):
        return file_request(tmp_path, name, {"op":op, "dir":path or [], "name":leaf, **options})

    assert run("mkdir", "data")["ok"]
    assert run("upload", "a", ["data"], data="QQ==")["ok"]
    assert "error" in run("delete", "data")
    assert run("rename", "a", ["data"], target="b")["ok"]
    assert run("read", "b", ["data"])["data"] == "QQ=="
    assert run("upload", "a", ["data"], data="")["ok"]
    assert "error" in run("rename", "a", ["data"], target="b")
    assert "error" in run("list", path=[".."])
    assert "error" in run("read", "/etc/hosts")
    assert "error" in run("rename", "data", target="../elsewhere")
    assert "error" in run("upload", ".hidden", data="")
    (tmp_path / name / "link").symlink_to(tmp_path)
    assert "error" in run("list", path=["link"])
    assert [i["name"] for i in run("list")["entries"]] == ["data"]
    assert run("delete", "a", ["data"])["ok"]
    assert run("delete", "b", ["data"])["ok"]
    assert run("delete", "data")["ok"]


def test_lesson_directory_opt_in(tmp_path, monkeypatch):
    from pathlib import Path
    from lms_kernel import frontend, workspace_files

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(workspace_files, "root_for", lambda remote: tmp_path / ("vm" if remote else "pc"))
    first = "lab-lesson-" + "a" * 24
    second = "lab-lesson-" + "b" * 24
    upload = json.dumps({"op":"upload", "dir":[], "name":"sample.txt", "data":"YWJj"})
    assert frontend.workspace_files(first, upload, 0).data["ok"]
    assert not frontend.lesson_dir(first, 0).data["active"]
    assert Path.cwd() == tmp_path
    assert frontend.lesson_dir(first, 0, True).data["active"]
    assert Path("sample.txt").read_text() == "abc"
    monkeypatch.chdir("..")
    info = frontend.lesson_dir(first, 0).data
    assert not info["active"]
    assert info["cwd"] == str(tmp_path / "pc")
    assert info["path"] == str(tmp_path / "pc" / first)
    assert frontend.lesson_dir(first, 0, True).data["cwd"] == info["path"]
    assert not frontend.lesson_dir(second, 0).data["active"]
    assert not frontend.lesson_dir(first, 1).data["active"]
    assert Path("sample.txt").read_text() == "abc"
    assert frontend.lesson_dir(second, 0, True).data["active"]
    assert not Path("sample.txt").exists()
    assert frontend.lesson_dir(first, 0, True).data["active"]
    assert Path("sample.txt").read_text() == "abc"
