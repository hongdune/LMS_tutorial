"""install.sh into a throwaway HOME (local runtime only; the Colab CLI step is checked by hand).

Installs this checkout with --source, so it needs network access for the dependencies.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "install.sh"

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="bash installer")


def _run(home: Path, *args, path=None):
    env = {"HOME": str(home), "PATH": path or os.environ["PATH"], "TERM": "dumb", "SHELL": "/bin/bash"}
    # Piped like `curl ... | bash -s -- ...`.
    return subprocess.run(["bash", "-s", "--", *args], input=SCRIPT.read_text(), env=env,
                          capture_output=True, text=True, timeout=600)


def test_installs_into_home_and_is_safe_to_rerun(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    # The Python running the tests can create venvs; put it first so the script picks it.
    shim = tmp_path / "bin"
    shim.mkdir()
    (shim / "python3").symlink_to(sys.executable)
    path = f"{shim}:{os.environ['PATH']}"

    first = _run(home, "--source", str(REPO), "--origin", "https://lms.test", path=path)
    assert first.returncode == 0, first.stdout + first.stderr
    link = home / ".local/bin/lms-runtime"
    assert link.resolve() == (home / ".lms-runtime/venv/bin/lms-runtime").resolve()
    assert "lms-runtime --workspace --origin https://lms.test" in first.stdout
    assert "건너뜀" in first.stdout  # no --colab
    help_ = subprocess.run([str(link), "--help"], capture_output=True, text=True, timeout=60)
    assert help_.returncode == 0 and "--colab" in help_.stdout

    python = home / ".lms-runtime/venv/bin/python"
    workspace = home / "LMS/workspace"
    workspace.mkdir(parents=True)
    files = {"lesson.ipynb": b'{"cells":[]}', "data.csv": b"x,y\n1,2\n"}
    for name, content in files.items():
        (workspace / name).write_bytes(content)
    subprocess.run([str(python), "-m", "pip", "install", "pyfiglet==1.0.2"], check=True, timeout=180)
    check = (
        "from importlib.metadata import version; import pyfiglet, lms_kernel; "
        "assert version('pyfiglet') == '1.0.2' and pyfiglet.figlet_format('test'); "
        "assert version('lms-kernel') == lms_kernel.__version__ == '0.7.0'"
    )
    subprocess.run([str(python), "-c", check], check=True)
    second = _run(home, "--source", str(REPO), path=path)
    assert second.returncode == 0, second.stdout + second.stderr
    subprocess.run([str(python), "-c", check], check=True)
    for name, content in files.items():
        assert (workspace / name).read_bytes() == content
    assert "이미 설정돼 있음" in second.stdout
    assert (home / ".bashrc").read_text().count(".local/bin") == 1


def test_reports_missing_venv_module(tmp_path):
    fake = tmp_path / "bin"
    fake.mkdir()
    real = shutil.which("python3") or sys.executable
    for name in ("python3", "python3.10", "python3.11", "python3.12", "python3.13", "python3.14"):
        script = fake / name
        script.write_text(f'#!/bin/sh\ncase "$*" in *ensurepip*) exit 1;; esac\nexec "{real}" "$@"\n')
        script.chmod(0o755)
    result = _run(tmp_path, path=f"{fake}:{os.environ['PATH']}")
    assert result.returncode == 1
    assert "venv 모듈이 없습니다" in result.stderr and "-venv" in result.stderr
    assert not (tmp_path / ".lms-runtime").exists()


def test_rejects_unknown_option(tmp_path):
    result = _run(tmp_path, "--bogus")
    assert result.returncode == 1 and "--bogus" in result.stderr


def _disable_update_check(settings: Path) -> str:
    """Run only that function of install.sh, under the same shell options as main()."""
    functions = SCRIPT.read_text().removesuffix('main "$@"\n')
    assert functions != SCRIPT.read_text()
    result = subprocess.run(
        ["bash", "-s", "--", sys.executable, str(settings), "0.7.5"],
        input=functions + 'set -euo pipefail\ndisable_update_check "$@"\necho finished\n',
        capture_output=True, text=True, timeout=60)
    assert result.returncode == 0 and result.stdout.endswith("finished\n"), result.stdout + result.stderr
    return result.stdout


def test_update_check_is_disabled_when_there_is_no_settings_file(tmp_path):
    settings = tmp_path / "settings.json"
    output = _disable_update_check(settings)
    assert json.loads(settings.read_text()) == {"enable_update_check": False}
    assert settings.stat().st_mode & 0o777 == 0o600
    assert "알림을 껐습니다" in output and "0.7.5" in output and "다시 켜려면" in output

    before = settings.read_bytes()
    assert "이미 꺼져 있음" in _disable_update_check(settings)
    assert settings.read_bytes() == before


def test_update_check_keeps_other_settings(tmp_path):
    settings = tmp_path / "settings.json"
    other = {"update_url": "https://example.test/한글", "latest_version": "0.8.1", "future": {"a": [1, None]}}
    settings.write_text(json.dumps(other))
    assert "알림을 껐습니다" in _disable_update_check(settings)
    assert json.loads(settings.read_text()) == {**other, "enable_update_check": False}


@pytest.mark.parametrize("value, message", [("true", "바꾸지 않았습니다"), ("false", "이미 꺼져 있음")])
def test_update_check_keeps_an_existing_value(tmp_path, value, message):
    settings = tmp_path / "settings.json"
    original = f'{{"enable_update_check":{value},   "latest_version": "0.8.1"}}'
    settings.write_text(original)
    assert message in _disable_update_check(settings)
    assert settings.read_text() == original


@pytest.mark.parametrize("content", [b'{"enable_update_check": tru', b"", b"[]", b"\xff\xfe"])
def test_update_check_leaves_unreadable_settings_alone(tmp_path, content):
    settings = tmp_path / "settings.json"
    settings.write_bytes(content)
    assert "끄지 못했습니다" in _disable_update_check(settings)
    assert settings.read_bytes() == content


def test_colab_cli_version_matches_the_bridge_pin():
    from lms_kernel.colab_session import PINNED_CLI_VERSION

    assert f'local COLAB_CLI_VERSION="{PINNED_CLI_VERSION}"' in SCRIPT.read_text()
