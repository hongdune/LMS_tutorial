"""Start the LMS student runtime.

Usage:
    lms-runtime --origin https://lms.example.com [--port 8888]
    lms-runtime --colab <session> --origin https://lms.example.com [--port 8888]

Without ``--colab`` a local Jupyter Server is started. With ``--colab`` a local bridge
relays the same Jupyter API to a Colab runtime allocated by the Colab CLI.
"""

import argparse
import asyncio
import logging
import os
import secrets
import shutil
import signal
import subprocess
import sys
import time
from urllib.parse import quote

DEFAULT_ORIGIN = "http://localhost:3000"
# Contract 2.1. Change the contract first if these defaults change.
DEFAULT_IDLE_TIMEOUT_MINUTES = 0  # local: off
DEFAULT_COLAB_IDLE_TIMEOUT_MINUTES = 60  # colab: return the VM with `colab stop`
CULL_INTERVAL_SECONDS = 300
DEBUG_DROP_REPLY_NOTICE = (
    "[진단] --debug-drop-reply-once: 커널마다 첫 셀 실행의 응답(execute_reply, idle)을 브라우저로 보내지 않습니다.\n"
    "  info() 같은 헬퍼 호출(silent 실행)은 세지 않습니다."
)


COLAB_NOTICE = (
    "참고: Colab 런타임은 LMS나 이 브리지의 설정과 관계없이 Colab 정책에 따라 예고 없이 종료될 수 있습니다\n"
    "  (컴퓨트 유닛 소진, 최대 사용 시간, 사용량 제한 등). 오래 걸리는 학습은 중간 결과를 저장하세요.\n"
    "  Colab은 커널이 아니라 런타임(VM) 단위로 컴퓨트 유닛을 씁니다. LMS 페이지를 닫거나 커널이 종료돼도 "
    "런타임을 반납하기 전까지는 계속 쓰입니다.\n"
    "  {idle}다 쓰면 `colab stop -s {session}`으로 바로 반납하세요."
)
COLAB_IDLE_ON = "모든 커널이 {minutes}분 동안 쉬면 브리지가 런타임을 자동으로 반납합니다(--idle-timeout, 0이면 끔). "
COLAB_IDLE_OFF = "자동 반납이 꺼져 있습니다(--idle-timeout 0). "
COLAB_IDLE_STOPPED = (
    "\n[lms-runtime] 모든 커널이 {minutes}분 동안 쉬어서 Colab 런타임을 반납했습니다(`colab stop -s {session}`). "
    "이제 컴퓨트 유닛이 쓰이지 않습니다.\n"
    "  다시 쓰려면 `colab new -s {session}`으로 런타임을 새로 받은 뒤 lms-runtime을 다시 실행하세요."
)
# Ctrl+C is also what students press to copy the URL/Token from the terminal; when the
# selection is lost it becomes SIGINT. One Ctrl+C only warns, a second one within
# INTERRUPT_CONFIRM_SECONDS stops the runtime.
INTERRUPT_CONFIRM_SECONDS = 5.0
STOP_HINT = "종료하려면 Ctrl+C를 두 번 누르세요."
INTERRUPT_NOTICE = (
    "\n[lms-runtime] Ctrl+C를 받았습니다. 런타임은 계속 실행 중입니다. "
    "종료하려면 {seconds}초 안에 Ctrl+C를 한 번 더 누르세요.\n"
    "  등록 정보를 복사할 때는 드래그한 뒤 Ctrl+Shift+C 또는 마우스 오른쪽 버튼을 쓰세요."
)
INTERRUPT_STOPPING = "[lms-runtime] 종료합니다."
LOCAL_STOP_TIMEOUT = 15.0
ROOT_NOTICE = (
    "참고: root 계정으로 실행 중입니다. LMS에서 실행하는 코드도 root 권한으로 실행됩니다."
)


class InterruptGate:
    """Decides whether a Ctrl+C stops the runtime: only a second one within the window."""

    def __init__(self, window: float = INTERRUPT_CONFIRM_SECONDS, clock=time.monotonic):
        self.window = window
        self.clock = clock
        self._first = None

    def press(self) -> bool:
        now = self.clock()
        if self._first is not None and now - self._first <= self.window:
            print(INTERRUPT_STOPPING, file=sys.stderr, flush=True)
            return True
        self._first = now
        print(INTERRUPT_NOTICE.format(seconds=int(self.window)), file=sys.stderr, flush=True)
        return False


def running_as_root() -> bool:
    return hasattr(os, "geteuid") and os.geteuid() == 0


def build_command(
    origin: str,
    port: int,
    token: str,
    debug_drop_reply_once: bool = False,
    idle_timeout_minutes: int = DEFAULT_IDLE_TIMEOUT_MINUTES,
    allow_root: bool | None = None,
) -> list[str]:
    cmd = [
        sys.executable, "-m", "lms_kernel.server",
        "--no-browser",
        f"--port={port}",
        # The printed URL must be the real one: fail instead of moving to the next port.
        "--ServerApp.port_retries=0",
        "--ServerApp.ip=127.0.0.1",
        f"--ServerApp.allow_origin={origin}",
        f"--IdentityProvider.token={token}",
        "--ServerApp.identity_provider_class=lms_kernel.auth.StrictOriginIdentityProvider",
        # Ctrl+C reaches the whole foreground process group; run_local() decides.
        "--LMSServerApp.ignore_sigint=True",
    ]
    if running_as_root() if allow_root is None else allow_root:
        # Jupyter refuses root by default, a guard meant for shared servers. This runtime only
        # runs the student's own code on their own PC (often a root-only WSL distro), so allow it.
        cmd.append("--ServerApp.allow_root=True")
    if idle_timeout_minutes > 0:
        # Contract 2.1: cull idle kernels even with a tab still connected, never busy ones.
        cmd += [
            f"--MappingKernelManager.cull_idle_timeout={idle_timeout_minutes * 60}",
            f"--MappingKernelManager.cull_interval={CULL_INTERVAL_SECONDS}",
            "--MappingKernelManager.cull_connected=True",
            "--MappingKernelManager.cull_busy=False",
        ]
    if debug_drop_reply_once:
        cmd.append(
            "--ServerApp.kernel_websocket_connection_class=lms_kernel.debug.DropReplyOnceConnection"
        )
    return cmd


def connect_link(origin: str, url: str, token: str) -> str:
    """Contract 2.4: the LMS registers the runtime from the fragment (never sent to a server)."""
    return f"{origin.rstrip('/')}/runtime/connect#url={quote(url, safe='')}&token={quote(token, safe='')}"


def print_registration(port: int, token: str, origin: str | None = None) -> None:
    """URL and Token, plus the connect link (contract 2.4) when --origin was given."""
    url = f"http://127.0.0.1:{port}"
    print("LMS 런타임 등록 정보 (LMS 사이트의 런타임 설정에 입력하세요)", flush=True)
    print(f"  URL  : {url}", flush=True)
    print(f"  Token: {token}", flush=True)
    if origin:
        print("  연결 링크 (Ctrl+클릭으로 열면 LMS에 바로 등록됩니다):", flush=True)
        print(f"  {connect_link(origin, url, token)}", flush=True)


def run_colab_bridge(args, token: str) -> int:
    from .bridge import HelperInstaller, keep_fresh, probe, start, stop_when_idle
    from .colab_session import (
        PINNED_CLI_VERSION, ColabSession, SessionFormatError, SessionGone, cli_version, loose_config_dir,
    )

    if shutil.which(args.colab_bin) is None:
        print(
            f"`{args.colab_bin}` 명령을 찾을 수 없습니다. Colab CLI를 설치하고 PATH에 추가하세요.",
            file=sys.stderr,
        )
        return 1

    logging.basicConfig(level=logging.WARNING, format="[lms-runtime] %(message)s")
    version = cli_version(args.colab_bin)
    if version != PINNED_CLI_VERSION:
        found = f"설치된 버전은 {version}입니다" if version else "설치된 버전을 확인하지 못했습니다"
        print(
            f"경고: lms-runtime은 Colab CLI {PINNED_CLI_VERSION}에서 검증했습니다({found}). "
            "세션 파일 형식이 다르면 브리지가 동작하지 않을 수 있습니다.\n"
            f"  `pip install google-colab-cli=={PINNED_CLI_VERSION}`로 맞추는 것을 권합니다.",
            file=sys.stderr,
            flush=True,
        )
    loose = loose_config_dir(args.colab_config)
    if loose:
        directory, mode = loose
        print(
            f"경고: {directory} 권한이 {mode:o}입니다. Colab CLI는 이 폴더의 로그와 파일에 "
            "Google 로그인 자격증명과 런타임 토큰을 평문으로 남깁니다.\n"
            f"  다른 사용자가 읽지 못하도록 `chmod 700 {directory}`를 실행하세요.",
            file=sys.stderr,
            flush=True,
        )
    session = ColabSession(args.colab, sessions_path=args.colab_config, colab_cmd=args.colab_bin)

    async def main() -> int:
        print(f"Colab 세션 '{args.colab}' 확인 중...", flush=True)
        try:
            info = await session.refresh()
        except SessionFormatError as e:
            print(e, file=sys.stderr, flush=True)
            return 1
        except SessionGone:
            print(
                "  `colab sessions`로 세션 이름을 확인하거나 `colab new -s <이름>`으로 새로 만드세요.",
                file=sys.stderr,
            )
            return 1
        hw = "CPU" if info.accelerator == "NONE" else info.accelerator
        if not await probe(info):
            print(
                "Colab 런타임이 응답하지 않습니다. `colab status`로 세션 상태를 확인하세요. "
                "브리지는 계속 실행하며, 런타임이 응답하면 바로 사용할 수 있습니다.",
                file=sys.stderr,
                flush=True,
            )
        installer = HelperInstaller(session)
        try:
            server = start(
                args.origin, args.port, token, session,
                helper_installer=installer,
                upstream_reconnect=not args.no_upstream_reconnect,
                debug_drop_upstream_after=args.debug_drop_upstream_after,
                debug_drop_reply_once=args.debug_drop_reply_once,
            )
        except OSError as e:
            print(f"포트 {args.port}를 열 수 없습니다: {e.strerror}", file=sys.stderr)
            return 1
        print(f"Colab 런타임에 연결했습니다 (세션 '{args.colab}', {hw}).", flush=True)
        await installer.ensure()
        idle = args.idle_timeout
        idle_text = COLAB_IDLE_ON.format(minutes=idle) if idle > 0 else COLAB_IDLE_OFF
        print(COLAB_NOTICE.format(session=args.colab, idle=idle_text), flush=True)
        if args.debug_drop_reply_once:
            print(DEBUG_DROP_REPLY_NOTICE, flush=True)
        print_registration(args.port, token, args.origin_given)
        print(f"{STOP_HINT} Colab 런타임은 `colab stop`으로 따로 종료합니다.", flush=True)
        stop = asyncio.Event()
        gate = InterruptGate()
        loop = asyncio.get_running_loop()
        loop.add_signal_handler(signal.SIGINT, lambda: gate.press() and stop.set())

        async def idle_stop():
            if await stop_when_idle(session, idle * 60):
                print(COLAB_IDLE_STOPPED.format(minutes=idle, session=args.colab), file=sys.stderr, flush=True)

        async def serve():
            await keep_fresh(session)
            # Session is gone: keep answering 503 so the browser gets a clear error.
            await asyncio.Event().wait()

        idle_task = asyncio.ensure_future(idle_stop()) if idle > 0 else None
        serving = asyncio.ensure_future(serve())
        stopping = asyncio.ensure_future(stop.wait())
        try:
            await asyncio.wait({serving, stopping}, return_when=asyncio.FIRST_COMPLETED)
            if serving.done():
                serving.result()  # surface an unexpected error
        finally:
            loop.remove_signal_handler(signal.SIGINT)
            for task in (serving, stopping, idle_task):
                if task is not None:
                    task.cancel()
            server.stop()
        return 0

    try:
        return asyncio.run(main())
    except KeyboardInterrupt:
        return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Start the LMS student runtime")
    parser.add_argument(
        "--origin", default=None,
        help=f"LMS site origin allowed to connect (default: {DEFAULT_ORIGIN}); also prints a connect link",
    )
    parser.add_argument("--port", type=int, default=8888)
    parser.add_argument("--workspace", action="store_true", help="노트북 저장, 로컬 실행, 선택형 Colab 통합")
    parser.add_argument(
        "--idle-timeout",
        type=int,
        metavar="MINUTES",
        default=None,
        help=(
            "auto shutdown after MINUTES with every kernel idle; busy kernels are kept, 0 disables. "
            f"Local: shut down idle kernels (default: {DEFAULT_IDLE_TIMEOUT_MINUTES}, off). "
            f"Colab: return the VM with `colab stop` (default: {DEFAULT_COLAB_IDLE_TIMEOUT_MINUTES})"
        ),
    )
    parser.add_argument(
        "--colab",
        metavar="SESSION",
        help="relay a Colab runtime allocated with `colab new -s SESSION` instead of starting a local kernel",
    )
    parser.add_argument(
        "--colab-config",
        metavar="PATH",
        default=None,
        help="Colab CLI session file (default: ~/.config/colab-cli/sessions.json)",
    )
    parser.add_argument("--colab-bin", default="colab", help="Colab CLI executable (default: colab)")
    parser.add_argument(
        "--no-upstream-reconnect",
        action="store_true",
        help=argparse.SUPPRESS,  # diagnostics: close the browser WebSocket on every upstream drop
    )
    parser.add_argument(
        "--debug-drop-upstream-after",
        type=float,
        metavar="SECONDS",
        default=None,
        help=argparse.SUPPRESS,  # diagnostics: close each Colab-side WebSocket once after N s
    )
    parser.add_argument(
        "--debug-drop-reply-once",
        action="store_true",
        help=(
            "diagnostics: per kernel, do not send the execute_reply and idle status of the "
            "first cell (first non-silent execution) to the browser. Silent helper calls such "
            "as lms_kernel.frontend.info() are not counted"
        ),
    )
    args = parser.parse_args()
    # The connect link (contract 2.4) is printed only for an origin the student gave.
    args.origin_given = args.origin
    if args.origin is None:
        args.origin = DEFAULT_ORIGIN
    if args.idle_timeout is not None and args.idle_timeout < 0:
        parser.error("--idle-timeout must be 0 or greater")

    if args.workspace:
        if args.colab or args.colab_config:
            parser.error("--workspace에서는 화면에서 Colab을 선택하세요.")
        from .workspace_runtime import launch_workspace
        try:
            launch_workspace(args)
        except (OSError, ValueError, RuntimeError) as error:
            parser.error(str(error))
        return

    token = secrets.token_urlsafe(32)
    if args.colab:
        if args.idle_timeout is None:
            args.idle_timeout = DEFAULT_COLAB_IDLE_TIMEOUT_MINUTES
        sys.exit(run_colab_bridge(args, token))

    print_registration(args.port, token, args.origin_given)
    if running_as_root():
        print(ROOT_NOTICE, flush=True)
    if args.debug_drop_reply_once:
        print(DEBUG_DROP_REPLY_NOTICE, flush=True)
    idle = DEFAULT_IDLE_TIMEOUT_MINUTES if args.idle_timeout is None else args.idle_timeout
    if idle > 0:
        print(f"{idle}분 동안 쓰지 않은 커널은 자동으로 종료됩니다 (--idle-timeout, 0이면 끔).", flush=True)
    print(STOP_HINT, flush=True)
    code = run_local(build_command(
        args.origin, args.port, token,
        debug_drop_reply_once=args.debug_drop_reply_once,
        idle_timeout_minutes=idle,
    ))
    if code != 0:
        print(
            f"[lms-runtime] Jupyter Server가 종료됐습니다(코드 {code}). 위 오류를 확인하세요. "
            f"포트 {args.port}를 이미 쓰고 있다면 그 프로그램을 끄거나 --port로 다른 포트를 지정하세요.",
            file=sys.stderr, flush=True,
        )
    sys.exit(code)


def run_local(cmd: list[str]) -> int:
    """Run the Jupyter Server child; it ignores SIGINT, this process asks for a second Ctrl+C."""
    def on_signal(signum, frame):
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, on_signal)
    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, on_signal)
    gate = InterruptGate()
    proc = subprocess.Popen(cmd)
    try:
        while True:
            try:
                return proc.wait()
            except KeyboardInterrupt:
                if gate.press():
                    return 0
    finally:
        _stop_child(proc)


def _stop_child(proc: subprocess.Popen) -> None:
    """SIGTERM lets Jupyter Server shut its kernels down; SIGKILL if it hangs."""
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=LOCAL_STOP_TIMEOUT)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        proc.kill()
        proc.wait()


if __name__ == "__main__":
    main()
