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
pathlib.Path('local').write_text('ok')
print('isolated')
"""
        result = run_process([sys.executable, "-c", script], timeout=5)
        assert result.stdout.strip() == "isolated", result.stderr


@pytest.mark.skipif(
    os.getenv("TESTIO_ISOLATION") != "bubblewrap", reason="opt-in Linux integration"
)
def test_explicit_submission_only(tmp_path):
    (tmp_path / "input.py").write_text("print('private')")
    (tmp_path / "solution.py").write_text(
        "import os,sys; print(os.path.exists(sys.argv[1])); open('out','w').close()"
    )
    result = run_process(
        ["python3", "solution.py", "input.py"],
        cwd=str(tmp_path),
        submission_file="solution.py",
        timeout=5,
    )
    assert result.stdout == "False\n", result.stderr
    assert result.returncode == 0
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("tool", ["node", "java", "go", "ruby", "rustc", "gcc"])
def test_refuses_other_languages(monkeypatch, tool):
    monkeypatch.setenv("TESTIO_ISOLATION", "bubblewrap")
    with pytest.raises(OSError, match="Python only"):
        run_process([tool])


def test_refuses_compilation(monkeypatch):
    monkeypatch.setenv("TESTIO_ISOLATION", "bubblewrap")
    with pytest.raises(OSError, match="compilation is disabled"):
        run_process(["gcc"], sandbox=False)


def test_denied_backend_never_runs_submission(monkeypatch, tmp_path):
    monkeypatch.setenv("TESTIO_ISOLATION", "bubblewrap")
    launcher = tmp_path / "bwrap"
    launcher.write_text("#!/bin/sh\necho 'bwrap: permission denied' >&2\nexit 1\n")
    launcher.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path))
    result = run_process([sys.executable, "-c", "print('unexpected')"])
    assert result.returncode == 1
    assert "permission denied" in result.stderr
    assert not result.stdout


def test_unknown_setting(monkeypatch):
    monkeypatch.setenv("TESTIO_ISOLATION", "typo")
    with pytest.raises(OSError, match="Unknown TESTIO_ISOLATION"):
        run_process([sys.executable, "-c", "pass"])


def test_requires_explicit_file(monkeypatch, tmp_path):
    monkeypatch.setenv("TESTIO_ISOLATION", "bubblewrap")
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/bwrap")
    secret = tmp_path / "secret.py"
    secret.write_text("print('private')")
    with pytest.raises(OSError, match="explicit submission"):
        run_process(["python3", str(secret)])
