"""Checker protocol and the boundary between trusted suites and submissions."""

import pytest

from testio.core.config_parser.parsers import (
    ConfigNotParsable,
    ConfigParser,
    validate_config_data,
)
from testio.core.execution.checker import Checker, CheckerError, parse_verdict


@pytest.mark.parametrize(
    "text",
    [
        "",
        "[]",
        '{"credit":1}\n{"credit":0}',
        '{"credit":1} debug',
        "{}",
        '{"credit":"1"}',
        '{"credit":true}',
        '{"credit":false}',
        '{"credit":null}',
        '{"credit":-0.1}',
        '{"credit":1.1}',
        '{"credit":-1e-500}',
        '{"credit":1.0000000000000001}',
        '{"credit":' + "9" * 400 + "}",
        '{"credit":1e9999}',
        '{"credit":NaN}',
        '{"credit":Infinity}',
        '{"credit":1,"extra":NaN}',
        '{"credit":0,"message":42}',
        '{"credit":1,"message":null}',
    ],
)
def test_invalid_verdict_is_a_suite_error(text):
    with pytest.raises(CheckerError):
        parse_verdict(text)


@pytest.mark.parametrize("value", ["1e-500", "0.99999999999999999"])
def test_valid_fraction_stays_partial_after_float_conversion(value):
    credit, _ = parse_verdict('{"credit":' + value + "}")
    assert 0 < credit < 1


@pytest.mark.parametrize(
    "source, reason",
    [
        ("import time; time.sleep(10)", "timed out"),
        ("print('x' * 4096)", "output limit"),
        ("print('not JSON')", "JSON"),
        (r"""import sys; sys.stdout.buffer.write(b'{"credit":1,"\xff":0}')""", "UTF-8"),
    ],
)
def test_unusable_checker(tmp_path, monkeypatch, source, reason):
    monkeypatch.setenv("TESTIO_MAX_OUTPUT_KB", "1")
    (tmp_path / "check.py").write_text(source)
    checker = Checker.load("python3 check.py", tmp_path)
    with pytest.raises(CheckerError, match=reason):
        checker.run("", "", "", 0.5)


def test_checker_is_copied_before_running_submissions(tmp_path):
    path = tmp_path / "check.py"
    path.write_text("""import sys
print("warning", file=sys.stderr)
print('{"credit": 0.5}')
""")
    checker = Checker.load("python3 check.py", tmp_path)
    path.write_text("raise SystemExit(1)")
    assert checker.run("", "", "", 5) == (0.5, None)


@pytest.mark.parametrize(
    "command",
    [
        False,
        "",
        "python3",
        "unknown check.py",
        "python3 -c",
        "python3 ../check.py",
        "./{output}",
    ],
)
def test_invalid_checker_commands_fail_preflight(command):
    data = {"command": "python3", "path": "p.py", "tests": [], "checker": command}
    assert any("checker" in error for error in validate_config_data(data))


def test_untrusted_json_cannot_select_a_local_checker(tmp_path):
    data = {
        "command": "python3",
        "path": "p.py",
        "tests": [],
        "checker": "python3 check.py",
    }
    with pytest.raises(ConfigNotParsable, match="checker"):
        ConfigParser().parse_from_json(data)
    folder = tmp_path / "suite"
    folder.mkdir()
    (tmp_path / "elsewhere.py").touch()
    (folder / "check.py").symlink_to(tmp_path / "elsewhere.py")
    with pytest.raises(ValueError, match="check.py"):
        Checker.load(data["checker"], folder)
