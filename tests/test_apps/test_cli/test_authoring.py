"""Author and export suites without changing how answers are graded."""

import json

import pytest

from testio.apps.cli.commands.generate import create_test_case_interactive
from testio.apps.cli.main import main
from testio.core.config_parser.parsers import validate_config_data


@pytest.mark.parametrize(
    ("choices", "flags"),
    [
        ([""], {}),
        (["regex"], {"use_regex": True}),
        (["unordered"], {"unordered": True}),
        (["ignore-whitespace"], {"ignore_whitespace": True}),
        (["numeric", "0"], {"float_tolerance": 0}),
        (
            ["unknown", "numeric", "-1", "nan", "inf", "x", "1e-3"],
            {"float_tolerance": 0.001},
        ),
    ],
)
def test_generate_one_matching_mode(monkeypatch, choices, flags):
    answers = iter(["", "  2.5  ", "", "0.5", "y", "y", *choices, ""])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    case = create_test_case_interactive()
    assert case == {
        "input": [],
        "output": ["  2.5  "],
        "timeout": 0.5,
        "interleaved": True,
        **flags,
    }
    assert (
        validate_config_data({"path": "p.py", "command": "python3", "tests": [case]})
        == []
    )


def test_generate_reprompts_for_whole_points_in_range(monkeypatch):
    answers = iter(
        ["", "ok", "", "", "y", "n", "regex", "0", "1.5", "bad", "10001", "3"]
    )
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    case = create_test_case_interactive()
    assert case["weight"] == 3
    assert case["use_regex"]


def test_generate_custom_prompts_for_valid_command_and_timeout(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTIO_MAX_TEST_TIMEOUT", "2")
    answers = iter(["", "ruby", "", "ok", "", "0", "3", "bad", "", "n", "n"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    path = tmp_path / "custom.json"
    assert main(["generate", str(path), "-t", "custom", "-p", "program.rb"]) == 0
    config = json.loads(path.read_text())
    assert config["command"] == "ruby"
    assert config["tests"][0]["timeout"] == 2
    assert validate_config_data(config) == []


def test_generate_custom_template_obeys_timeout_limit(tmp_path, monkeypatch):
    monkeypatch.setenv("TESTIO_MAX_TEST_TIMEOUT", "0.25")
    path = tmp_path / "custom.json"
    assert main(["generate", str(path), "-t", "custom", "-n"]) == 0
    assert validate_config_data(json.loads(path.read_text())) == []


@pytest.mark.parametrize(
    ("interruption", "message"),
    [(EOFError, "Input ended unexpectedly."), (KeyboardInterrupt, "Aborted.")],
)
def test_generate_interrupted_overwrite_keeps_file(
    tmp_path, monkeypatch, capsys, interruption, message
):
    path = tmp_path / "suite.json"
    original = b'{"original": true}\r\n'
    path.write_bytes(original)

    def interrupt(prompt):
        assert "Overwrite?" in prompt
        raise interruption

    monkeypatch.setattr("builtins.input", interrupt)
    assert main(["generate", str(path), "-t", "python"]) == 1
    assert path.read_bytes() == original
    captured = capsys.readouterr()
    assert captured.out.strip() == message
    assert captured.err == ""


@pytest.mark.parametrize("fmt", ["md", "html"])
def test_export_preserves_lines_and_describes_matching(tmp_path, fmt):
    path = tmp_path / "quiz.json"
    config = {
        "path": "answer.py",
        "run_command": "python3",
        "tests": [
            {"input": [0, "", "  text "], "output": [0.5], "float_tolerance": 0},
            {
                "input": "",
                "output": "a\n```\nb",
                "ignore_whitespace": True,
                "float_tolerance": None,
                "weight": 4,
            },
        ],
    }
    path.write_text(json.dumps(config))
    args = ["export", str(path), "-o", str(tmp_path), "-f", fmt]
    assert main(args) == 0
    sheet = path.with_suffix("." + fmt).read_text()
    assert "0\n\n  text " in sheet
    assert "Absolute tolerance 0" in sheet
    assert "Ignore whitespace" in sheet
    assert "5 seconds" in sheet
    assert "python3" in sheet
    assert "0.5" not in sheet

    assert main([*args, "--include-solutions", "--no-include-inputs"]) == 0
    solutions = path.with_suffix("." + fmt).read_text()
    for document in (sheet, solutions):
        assert "Test Case 1 (1 point)" in document
        assert "Test Case 2 (4 points)" in document
        assert "Total points:" in document
    assert "0.5" in solutions
    assert "  text " not in solutions
    if fmt == "md":
        assert "````\na\n```\nb\n````" in solutions
