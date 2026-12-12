"""Single workspace ownership and loopback binding regression tests."""
import os
from pathlib import Path
import socket
import subprocess
import sys

import pytest

from lab.launcher import WorkspaceInUse, reserve_loopback_port, workspace_lease


def test_workspace_lock_blocks_a_second_process_and_releases_after_exit(tmp_path):
    code = "from lab.launcher import workspace_lease; import sys\nwith workspace_lease(sys.argv[1]): print('acquired')"
    def probe():
        return subprocess.run([sys.executable, "-c", code, str(tmp_path)], cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    with workspace_lease(tmp_path):
        result = probe()
        assert result.returncode != 0
        assert b"WorkspaceInUse" in result.stderr
    result = probe()
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == b"acquired"


def test_reserved_loopback_port_stays_owned_until_closed():
    with reserve_loopback_port() as listener:
        assert listener.getsockname()[0] == "127.0.0.1"
        port = listener.getsockname()[1]
        with pytest.raises(OSError):
            reserve_loopback_port(port)
    with reserve_loopback_port(port) as replacement:
        assert replacement.getsockname()[1] == port


@pytest.mark.parametrize("port", [-1, 0, 65536])
def test_explicit_invalid_port_is_rejected(port):
    with pytest.raises(ValueError):
        reserve_loopback_port(port)
