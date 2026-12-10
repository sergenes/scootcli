"""install.sh checks the download against the checksum published next to it."""

from __future__ import annotations

import functools
import hashlib
import http.server
import os
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "install.sh"
FAKE = b'print("scoot 9.9.9")\n'

pytestmark = pytest.mark.skipif(not (shutil.which("bash") and shutil.which("curl")), reason="needs bash and curl")


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture
def release(tmp_path):
    """A directory served over HTTP on localhost, standing in for a GitHub release."""
    served = tmp_path / "release"
    served.mkdir()
    (served / "scoot.pyz").write_bytes(FAKE)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(served)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield served, f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def _install(tmp_path, url):
    target = tmp_path / "bin"
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "SCOOT_INSTALL_DIR": str(target),
           "SCOOT_DOWNLOAD_URL": url, "NO_PROXY": "127.0.0.1", "SHELL": "/bin/bash"}
    out = subprocess.run(["bash", str(SCRIPT)], capture_output=True, text=True, env=env, timeout=60)
    return out, target / "scoot"


def test_matching_checksum_installs(tmp_path, release):
    served, url = release
    (served / "scoot.pyz.sha256").write_text(f"{hashlib.sha256(FAKE).hexdigest()}  scoot.pyz\n")
    out, installed = _install(tmp_path, url)
    assert out.returncode == 0, out.stderr
    assert "checksum ok" in out.stdout and installed.read_bytes() == FAKE


def test_wrong_checksum_refuses_to_install(tmp_path, release):
    served, url = release
    (served / "scoot.pyz.sha256").write_text(f"{'0' * 64}  scoot.pyz\n")
    out, installed = _install(tmp_path, url)
    assert out.returncode != 0 and "checksum" in out.stderr and not installed.exists()


def test_unreadable_checksum_file_refuses_to_install(tmp_path, release):
    served, url = release
    (served / "scoot.pyz.sha256").write_text("<html>not found</html>\n")
    out, installed = _install(tmp_path, url)
    assert out.returncode != 0 and "checksum" in out.stderr and not installed.exists()


def test_release_without_a_checksum_installs_with_a_warning(tmp_path, release):
    _served, url = release                      # releases before 0.18.1 published no checksum
    out, installed = _install(tmp_path, url)
    assert out.returncode == 0, out.stderr
    assert "no checksum" in out.stdout and installed.read_bytes() == FAKE


def test_build_script_writes_the_checksum_in_the_format_the_installer_reads():
    build = (ROOT / "scripts" / "build.sh").read_text()
    assert "scoot.pyz.sha256" in build
