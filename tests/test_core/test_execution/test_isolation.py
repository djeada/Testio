import os
import socket
import sys

import pytest

from testio.core.execution.process import run_process


def test_refuses_missing_backend(monkeypatch):
    monkeypatch.setenv("TESTIO_ISOLATION", "bubblewrap")
    monkeypatch.setenv("PATH", "")
    with pytest.raises(OSError, match="requires bwrap"):
        run_process([sys.executable, "-c", "print(1)"])


@pytest.mark.skipif(
    os.getenv("TESTIO_ISOLATION") != "bubblewrap", reason="opt-in Linux integration"
)
def test_no_host_access(tmp_path):
    secret = tmp_path / "secret"
    secret.write_text("private")
    other = tmp_path / "other"
    other.mkdir()
    sibling = other / "answer"
    sibling.write_text("42")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        script = f"""
import pathlib, socket
assert not pathlib.Path({str(secret)!r}).exists()
assert not pathlib.Path({str(sibling)!r}).exists()
assert socket.socket().connect_ex({listener.getsockname()!r}) != 0
pathlib.Path('/tmp/local').write_text('ok')
print('isolated')
"""
        result = run_process([sys.executable, "-c", script], timeout=5)
        assert result.stdout.strip() == "isolated", result.stderr


@pytest.mark.skipif(
    os.getenv("TESTIO_ISOLATION") != "bubblewrap", reason="opt-in Linux integration"
)
def test_runtime_address_limit(monkeypatch):
    monkeypatch.setenv("TESTIO_RUNTIME_AS_MB", "2048")
    result = run_process(
        [
            sys.executable,
            "-c",
            "import resource; print(resource.getrlimit(resource.RLIMIT_AS))",
        ],
        limit_address_space=False,
        timeout=5,
    )
    assert result.stdout.strip() == str((2**31, 2**31)), result.stderr
    monkeypatch.setenv("TESTIO_RUNTIME_AS_MB", "0")
    with pytest.raises(OSError, match="Invalid TESTIO_RUNTIME_AS_MB"):
        run_process([sys.executable, "-c", "pass"], limit_address_space=False)
