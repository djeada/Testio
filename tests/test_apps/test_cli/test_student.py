"""Tests for the student CLI command helpers."""

import argparse
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from testio.apps.cli.commands import student


def build_parser() -> argparse.ArgumentParser:
    """Create a parser with the student command registered."""
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command")
    student.add_parser(subparsers)
    return parser


@pytest.mark.parametrize(
    "filename, options",
    [
        ("solution", ["--language", "nodejs"]),
        ("solution", ["-l", "nodejs"]),
        ("solution", ["--language", "js"]),
        ("solution", ["-l", "js"]),
        ("solution", ["--language", "javascript"]),
        ("solution", ["-l", "javascript"]),
        ("solution.js", ["--language", "auto"]),
        ("solution.js", ["-l", "auto"]),
        ("solution.js", []),
    ],
)
def test_student_check_runs_node(tmp_path, filename, options):
    path = tmp_path / filename
    path.write_text("const answer = 42;")
    args = build_parser().parse_args(["student", "check", str(path), *options])

    with patch("subprocess.run") as run_mock:
        run_mock.return_value = subprocess.CompletedProcess([], 0, "", "")
        assert args.func(args) == 0

    run_mock.assert_called_once_with(
        ["node", "--check", str(path)],
        capture_output=True,
        text=True,
        timeout=30,
    )


@pytest.mark.parametrize("flag", ["--language", "-l"])
def test_student_check_rejects_unknown_language(flag, capsys):
    with pytest.raises(SystemExit) as exc:
        build_parser().parse_args(["student", "check", "solution.js", flag, "unknown"])
    assert exc.value.code == 2
    assert "unknown" in capsys.readouterr().err


def test_check_syntax_uses_current_python_executable():
    """Test that Python syntax checks use the active interpreter."""
    file_path = Path("solution.py")

    with patch("subprocess.run") as run_mock:
        run_mock.return_value = subprocess.CompletedProcess([], 0, "", "")
        result = student.check_syntax(file_path, "python")

    run_mock.assert_called_once_with(
        [sys.executable, "-m", "py_compile", str(file_path)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result["valid"] is True


def test_check_syntax_supports_nodejs():
    """Test that Node.js syntax checking uses node --check."""
    file_path = Path("solution.js")

    with patch("subprocess.run") as run_mock:
        run_mock.return_value = subprocess.CompletedProcess([], 1, "", "SyntaxError")
        result = student.check_syntax(file_path, "nodejs")

    run_mock.assert_called_once_with(
        ["node", "--check", str(file_path)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result["valid"] is False
    assert result["errors"] == ["SyntaxError"]


def test_student_check_cannot_pass_without_a_toolchain(tmp_path, capsys):
    path = tmp_path / "solution.c"
    path.write_text("not valid C")
    with patch("subprocess.run", side_effect=FileNotFoundError("gcc")):
        args = build_parser().parse_args(["student", "check", str(path)])
        assert student.execute_check(args) == 1
    output = capsys.readouterr().out
    assert "not found" in output
    assert "passed" not in output


def test_student_check_runs_ruby_syntax_check():
    with patch("subprocess.run") as run_mock:
        run_mock.return_value = subprocess.CompletedProcess([], 1, "", "syntax error")
        result = student.check_syntax(Path("solution.rb"), "ruby")
    assert run_mock.call_args.args[0] == ["ruby", "-c", "solution.rb"]
    assert result["valid"] is False


def test_run_tests_compiles_c_submission(tmp_path):
    """`student test` must honour compile_command (C, C++, Rust, ...)."""
    import shutil

    from testio.apps.cli.commands.student import run_tests

    if shutil.which("gcc") is None:
        pytest.skip("gcc not available")

    source = tmp_path / "solution.c"
    source.write_text('#include <stdio.h>\nint main(){puts("hi");return 0;}\n')
    config = {
        "compile_command": "gcc {source} -o {output}",
        "path": "solution.c",
        "tests": [{"input": [], "output": ["hi"]}],
    }

    results = run_tests(source, config, tmp_path / "config.json")

    assert results["passed_tests"] == results["total_tests"] == 1


@pytest.mark.parametrize(
    "outcome, valid, errors",
    [
        (subprocess.CompletedProcess([], 0, "", ""), True, []),
        (subprocess.CompletedProcess([], 1, "", "bad code"), False, ["bad code"]),
        (
            subprocess.TimeoutExpired("javac", 30),
            False,
            ["Compilation/syntax check timed out"],
        ),
    ],
    ids=["success", "compiler-failure", "exception"],
)
def test_student_check_cleans_up_java_output(tmp_path, outcome, valid, errors):
    source = tmp_path / "Main.java"
    source.write_text("class Main {}")
    seen = []

    def fake_javac(command, **kwargs):
        out_dir = Path(command[command.index("-d") + 1])
        seen.append((out_dir, out_dir.is_dir()))
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    with patch("subprocess.run", side_effect=fake_javac):
        results = [student.check_syntax(source, "java") for _ in range(2)]

    for result in results:
        assert result["valid"] is valid
        assert result["errors"] == errors
    for out_dir, existed in seen:
        assert existed
        assert not out_dir.exists()
    assert seen[0][0] != seen[1][0]
    assert source.read_text() == "class Main {}"
