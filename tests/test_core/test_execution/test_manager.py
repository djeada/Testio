"""Tests for ExecutionManager."""

import shlex
import sys
from pathlib import Path

import pytest

from testio.core.config_parser.parsers import ConfigParser
from testio.core.execution.data import (
    ComparisonResult,
    ExecutionManagerFactory,
    ExecutionManagerInputData,
)
from testio.core.execution.manager import ExecutionManager


def _make_input(command, inputs, outputs, interleaved=False, timeout=10):
    return ExecutionManagerInputData(
        command=command,
        input=inputs,
        output=outputs,
        timeout=timeout,
        interleaved=interleaved,
        use_regex=False,
        unordered=False,
    )


def test_run_simple_match():
    """Echo command should produce MATCH."""
    data = _make_input(
        command=f"{sys.executable} -c \"print('hello')\"",
        inputs=[],
        outputs=["hello"],
    )
    result = ExecutionManager().run(data)
    assert result.result == ComparisonResult.MATCH


def test_run_timeout():
    """Long-running process should return TIMEOUT result."""
    data = _make_input(
        command=f'{sys.executable} -c "import time; time.sleep(60)"',
        inputs=[],
        outputs=["anything"],
        timeout=1,
    )
    result = ExecutionManager().run(data)
    assert result.result == ComparisonResult.TIMEOUT


def test_run_mismatch():
    """Wrong output should return MISMATCH."""
    data = _make_input(
        command=f"{sys.executable} -c \"print('wrong')\"",
        inputs=[],
        outputs=["expected"],
    )
    result = ExecutionManager().run(data)
    assert result.result == ComparisonResult.MISMATCH


def test_compile_error_is_reported_not_dropped(tmp_path):
    """A submission that fails to compile must show up as a failed result."""
    import shutil

    from testio.core.config_parser.data import TestData, TestSuiteConfig

    if shutil.which("gcc") is None:
        pytest.skip("gcc not available")

    (tmp_path / "bad.c").write_text("int main( {")
    (tmp_path / "good.c").write_text('#include <stdio.h>\nint main(){puts("ok");}')
    config = TestSuiteConfig(
        command="",
        path=str(tmp_path),
        tests=[TestData(input=[], output=["ok"], timeout=5)],
        compile_command="gcc {source} -o {output}",
    )

    data = ExecutionManagerFactory.from_test_suite_config_server(config)
    results = {
        Path(path).name: ExecutionManager().run(items[0])
        for path, items in data.items()
    }

    assert results["good.c"].result == ComparisonResult.MATCH
    assert results["bad.c"].result == ComparisonResult.EXECUTION_ERROR
    assert "Compilation failed" in results["bad.c"].error


def test_go_compilation_skips_virtual_memory_limit():
    """Only Go-built programs opt out of RLIMIT_AS, not other compilers."""
    from testio.core.config_parser.data import TestData, TestSuiteConfig

    for command, should_limit in (
        ("go build -o {output} {source}", False),
        ("gcc {source} -o {output}", True),
        ("", True),
    ):
        config = TestSuiteConfig(
            command="",
            path="solution.go",
            tests=[TestData(input=["A"], output=["Hello, A!"], timeout=10)],
            compile_command=command,
        )
        data = ExecutionManagerFactory.create_execution_manager_data(
            config, "solution.go"
        )
        assert data[0].limit_address_space is should_limit


@pytest.mark.parametrize("interleaved", [False, True])
def test_stdin_distinguishes_eof_and_blank_lines(tmp_path, interleaved):
    program = tmp_path / "count.py"
    program.write_text("import sys\nprint(repr(sys.stdin.read()))\n")
    examples = [
        ([], ""),
        ("", ""),
        ([""], "\n"),
        ("\n", "\n"),
        (["", ""], "\n\n"),
        (["x", ""], "x\n\n"),
        ("x\n", "x\n"),
        ("x\n\n", "x\n\n"),
        ("x\n\ny", "x\n\ny\n"),
    ]
    config = ConfigParser().parse_from_json(
        {
            "command": "python3",
            "path": program.name,
            "tests": [
                {"input": value, "output": repr(stdin), "interleaved": interleaved}
                for value, stdin in examples
            ],
        }
    )
    for test in ExecutionManagerFactory.build_for_file(config, str(program)):
        result = ExecutionManager().run(test)
        assert result.result == ComparisonResult.MATCH, result


def test_crlf_normalization_keeps_whitespace_and_regex_patterns():
    program = r"import sys; sys.stdout.buffer.write(b'x\r\ny \r\n\r\n')"
    data = _make_input(
        command=shlex.join([sys.executable, "-c", program]),
        inputs=[],
        outputs=["x\r\ny \r\n"],
    )
    result = ExecutionManager().run(data)
    assert result.result == ComparisonResult.MATCH
    assert result.output == result.expected_output == "x\ny "

    data.use_regex = True
    result = ExecutionManager().run(data)
    assert result.expected_output == "x\r\ny \r\n"
    assert result.result == ComparisonResult.MISMATCH
