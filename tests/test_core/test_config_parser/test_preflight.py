"""Reject invalid commands and match patterns before running any programs."""

import pytest

from testio.core.config_parser.parsers import validate_config_data


def _errors(*, output="ok", use_regex=False, unordered=False, **commands):
    case = {
        "input": "",
        "output": output,
        "use_regex": use_regex,
        "unordered": unordered,
    }
    return validate_config_data({"path": "p.py", "tests": [case], **commands})


@pytest.mark.parametrize(
    "commands",
    [
        {"command": "  ", "run_command": "", "compile_command": ""},
        {"command": "python3 {source}"},
        {"command": "python3", "run_command": "python3 {oops}"},
        {"run_command": "python3 {output"},
        {"compile_command": "gcc {source} -o {stem}"},
    ],
)
def test_invalid_commands_fail_preflight(commands):
    assert _errors(**commands)


def test_only_effective_command_expands_placeholders():
    assert not _errors(
        command="python3 {source}",
        compile_command="javac {source}",
        run_command="java -cp {dir} {stem}",
    )
    assert not _errors(compile_command="gcc {source} -o {output}", run_command="")


def test_regex_uses_the_whole_output_and_respects_unordered_precedence():
    assert not _errors(command="python3", output=["(one", "two)"], use_regex=True)
    assert not _errors(command="python3", output="[", use_regex=True, unordered=True)
    for pattern in ("[", ["a", "("], "a{99999999999999999999999}"):
        errors = _errors(command="python3", output=pattern, use_regex=True)
        assert any("tests[1]" in e and "regular expression" in e for e in errors)


def test_reject_non_finite_numbers_in_line_arrays():
    case = {"input": [float("inf")], "output": [float("nan")]}
    errors = validate_config_data(
        {"path": "p.py", "command": "python3", "tests": [case]}
    )
    for field in ("input", "output"):
        assert any(field in e and "finite" in e for e in errors)
