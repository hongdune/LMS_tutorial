"""Local workspace supervisor. Only an explicit authenticated request allocates a VM."""

import asyncio
import json
import secrets
import shutil
import signal
import socket
import subprocess
import threading
import time
from pathlib import Path
from http.client import HTTPConnection

from .launch import InterruptGate, STOP_HINT, _stop_child, build_command, connect_link
from .workspace import Failure, make_server


GPUS = ("T4", "L4", "G4", "A100", "H100")


class Compute:
    """One private CLI session. Do not adopt or stop pre-existing user sessions."""

    def __init__(self, origin, cli):
        self.origin = origin
        self.cli = shutil.which(cli)
        self.lock = threading.RLock()
        self.cancel = threading.Event()
        self.worker = None
        self.closed = False
        self.state = "idle"
        self.gpu = None
        self.session = None
        self.bridge_token = None
        self.message = ""

    def request(self, action, gpu="T4", expected_session=None):
        with self.lock:
            if self.closed:
                raise Failure(503)
            if action == "start":
                if gpu not in GPUS:
                    raise Failure(400)
                if not self.cli:
                    raise Failure(503)
                if self.state != "idle" or self.session:
                    raise Failure(409)
                self.cancel.clear()
                self.gpu = gpu
                self.state = "starting"
                self.message = ""
                self.session = "lms-" + secrets.token_hex(5)
                self.worker = threading.Thread(target=self._run, daemon=True)
                self.worker.start()
            elif action == "stop":
                if expected_session is not None and expected_session != self.session:
                    raise Failure(409)
                if self.state == "unconfirmed":
                    self.state = "stopping"
                    self.worker = threading.Thread(target=self._release, daemon=True)
                    self.worker.start()
                elif self.state in ("starting", "ready"):
                    self.state = "stopping"
                    self.cancel.set()
            elif action != "status":
                raise Failure(404)
            return {
                "gpu": self.gpu, "gpus": GPUS,
                "state": self.state, "available": bool(self.cli), "session": self.session,
                "message": self.message, "token": self.bridge_token if self.state == "ready" else None,
            }

    def _check_port(self):
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(("127.0.0.1", 8892))

    def _run(self):
        error = ""
        allocated = False
        try:
            self._check_port()
            if self.cancel.is_set():
                return
            print(f"Colab {self.gpu} 요청 중: {self.session}. 수동 반납: colab stop -s {self.session}", flush=True)
            allocated = True
            # Inherit the terminal for the CLI's initial Google sign-in.
            with subprocess.Popen([self.cli, "new", "-s", self.session, "--gpu", self.gpu]) as proc:
                deadline = time.monotonic() + 240
                while proc.poll() is None:
                    if self.cancel.wait(0.25) or time.monotonic() >= deadline:
                        _stop_child(proc)
                        break
                if proc.returncode:
                    raise RuntimeError("allocation failed")
            if not self.cancel.is_set():
                asyncio.run(self._serve())
        except Exception:
            error = ("Colab 연결을 시작하지 못했습니다. 터미널의 CLI 로그인과 할당 결과를 확인하세요."
                     if allocated else "8892 포트를 확인하세요. Colab을 할당하지 않았습니다.")
        finally:
            with self.lock:
                self.message = error
                self.state = "stopping"
                self.bridge_token = None
            if allocated:
                self._release()
            else:
                self._finish(True)

    async def _serve(self):
        from .bridge import HelperInstaller, keep_fresh, start, stop_when_idle
        from .colab_session import ColabSession

        session = ColabSession(self.session, colab_cmd=self.cli)
        if self.cancel.is_set():
            return
        info = await asyncio.wait_for(session.refresh(), 45)
        if info.accelerator.upper() != self.gpu:
            raise RuntimeError("unexpected GPU allocation")
        if self.cancel.is_set():
            return
        installer = HelperInstaller(session)
        token = secrets.token_urlsafe(32)
        server = start(self.origin, 8892, token, session, helper_installer=installer)
        try:
            install = asyncio.create_task(installer.ensure())
            deadline = time.monotonic() + 90
            while not install.done():
                if self.cancel.is_set():
                    return
                if time.monotonic() > deadline:
                    raise TimeoutError
                await asyncio.sleep(0.25)
            if not install.result():
                raise RuntimeError("helper installation failed")
            with self.lock:
                if self.cancel.is_set():
                    return
                self.bridge_token = token
                self.state = "ready"
            idle = asyncio.create_task(stop_when_idle(session, 30 * 60))
            watch = asyncio.create_task(keep_fresh(session))
            while not self.cancel.is_set() and not idle.done() and not watch.done():
                await asyncio.sleep(0.25)
            if idle.done() and idle.result():
                with self.lock:
                    self.message = "30분 동안 사용하지 않아 Colab을 반납했습니다."
                    self.session = None
        finally:
            server.stop()

    def _finish(self, ok):
        with self.lock:
            if ok:
                self.session = None
                self.state = "idle"
                self.gpu = None
            else:
                self.state = "unconfirmed"
                print(f"반납 확인 필요: colab stop -s {self.session}", flush=True)

    def _release(self):
        if not self.session:
            self._finish(True)
            return
        try:
            proc = subprocess.run([self.cli, "stop", "-s", self.session], timeout=60,
                                  stdin=subprocess.DEVNULL)
            self._finish(proc.returncode == 0)
        except (OSError, subprocess.TimeoutExpired):
            self._finish(False)

    def close(self):
        with self.lock:
            self.closed = True
            self.cancel.set()
            worker = self.worker
        if worker:
            worker.join(timeout=120)
        if self.session:
            print(f"반납 상태를 확인하세요: colab stop -s {self.session}", flush=True)


def launch_workspace(args):
    if args.port in (8890, 8892) or not 0 < args.port < 65536:
        raise ValueError("저장 및 Colab 전용 포트(8890, 8892)를 제외한 포트를 지정하세요.")
    root = Path.home() / "LMS" / "workspace"
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    if root.resolve() != root.absolute():
        raise ValueError("작업 폴더는 심볼릭 링크일 수 없습니다.")
    config = Path.home() / ".config" / "colab-cli"
    config.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not config.is_symlink():
        config.chmod(0o700)
    compute = Compute(args.origin, args.colab_bin)
    token = secrets.token_urlsafe(32)
    url = f"http://127.0.0.1:{args.port}"
    gate = InterruptGate()
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: gate.press() and stop.set())
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: stop.set())
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(("127.0.0.1", args.port))
    with make_server(root, None, args.origin, compute=compute) as files:
        proc = subprocess.Popen(build_command(args.origin, args.port, token,
                                               idle_timeout_minutes=args.idle_timeout or 0), cwd=root)
        try:
            for _ in range(120):
                if stop.wait(0.25):
                    return
                if proc.poll() is not None:
                    raise RuntimeError("로컬 Jupyter 시작 실패. 포트와 터미널 출력을 확인하세요.")
                conn = HTTPConnection("127.0.0.1", args.port, timeout=1)
                try:
                    conn.request("GET", "/api/kernels", headers={"Authorization": "token " + token})
                    response = conn.getresponse()
                    if response.status == 200 and isinstance(json.load(response), list):
                        break
                except (OSError, ValueError):
                    pass
                finally:
                    conn.close()
            else:
                raise RuntimeError("로컬 Jupyter가 준비되지 않았습니다.")
            link = connect_link(args.origin, url, token)
            print(f"\n작업 공간 연결 링크 (공유 금지)\n{link}&storage={files.token}&control={files.control_token}",
                  flush=True)
            print(f"저장 위치: {root}\n{STOP_HINT}", flush=True)
            files.timeout = 0.3
            warned = False
            while not stop.is_set():
                files.handle_request()
                if proc.poll() is not None and not warned:
                    print("로컬 커널 서버가 종료되었습니다. 저장은 계속 가능합니다.", flush=True)
                    warned = True
        finally:
            compute.close()
            _stop_child(proc)
