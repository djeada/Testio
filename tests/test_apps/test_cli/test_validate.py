"""Regression tests for validation, strict warnings and in-place normalization."""

import json
from pathlib import Path
from stat import S_IMODE

import pytest

from testio.apps.cli.commands.validate import fix_config
from testio.apps.cli.main import main
from testio.core.config_parser.parsers import DEFAULT_TIMEOUT_SECONDS, ConfigParser
from testio.core.execution.data import ExecutionManagerFactory


def _write(config, **changes):
    suite = {
        "command": "python3",
        "path": "example.py",
        "tests": [{"input": "", "output": "hello"}],
        **changes,
    }
    config.write_text(json.dumps(suite))
    return suite


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"path": [42]}, "path"),
        ({"tests": 42}, "tests"),
        ({"tests": []}, "test cases"),
        ({"tests": [None]}, "tests[1]"),
        ({"tests": [{"input": "", "output": "", "weight": 0}]}, "weight"),
        ({"tests": [{"input": 1, "output": None, "interleaved": True}]}, "input"),
        ({"tests": [{"input": "", "output": "", "timeout": 10**400}]}, "timeout"),
        ({"tests": [{"input": "", "output": "", "timeout": "long"}]}, "timeout"),
        (
            {"tests": [{"input": "", "output": "", "float_tolerance": -1}]},
            "float_tolerance",
        ),
    ],
)
def test_strict_fix_leaves_invalid_files_intact(tmp_path, capsys, changes, field):
    config = tmp_path / "bad.json"
    _write(config, **changes)
    original = config.read_bytes()

    assert main(["validate", "--strict", "--fix", str(config)]) == 1
    messages = capsys.readouterr().out.splitlines()
    assert any("ERROR:" in line and field in line for line in messages)
    assert config.read_bytes() == original


def test_fix_preserves_execution_data_metadata_and_permissions(tmp_path, capsys):
    config = tmp_path / "suite.json"
    suite = _write(
        config,
        **{"$schema": "https://example.com/schema.json"},
        tests=[
            {"input": " a \n\nb\n", "output": "", "ignore_whitespace": True},
            {
                "input": [0, "x"],
                "output": "value\t3.0",
                "timeout": 0.3,
                "weight": 3,
                "float_tolerance": 0,
            },
        ],
    )
    config.chmod(0o640)

    def inputs():
        parsed = ConfigParser().parse_from_path(config)
        return ExecutionManagerFactory.create_execution_manager_data(
            parsed, parsed.path
        )

    before = inputs()
    assert main(["validate", "--fix", str(config)]) == 0
    messages = capsys.readouterr().out
    assert "Normalized" in messages
    assert "Total points: 4" in messages
    assert "whitespace-insensitive" in messages
    assert "absolute tolerance" in messages
    assert S_IMODE(config.stat().st_mode) == 0o640
    assert inputs() == before
    suite["tests"][0].update(
        input=[" a ", "", "b"], output=[], timeout=DEFAULT_TIMEOUT_SECONDS
    )
    suite["tests"][1]["output"] = ["value\t3.0"]
    assert json.loads(config.read_text()) == suite
    assert not fix_config(config)


def test_fix_processes_remaining_files_after_error(tmp_path, capsys):
    bad = tmp_path / "broken.json"
    bad.write_bytes(b"\xff")
    good = tmp_path / "good.json"
    _write(good)
    assert main(["validate", "--fix", str(bad), str(good)]) == 1
    assert "Invalid JSON" in capsys.readouterr().out
    assert bad.read_bytes() == b"\xff"
    assert json.loads(good.read_text())["tests"][0]["input"] == []


def test_fix_retains_blank_input_lines_and_regex_terminators(tmp_path):
    config = tmp_path / "config.json"
    _write(
        config,
        tests=[
            {"input": "\n", "output": "a\n", "use_regex": True},
            {"input": "a\n\n", "output": []},
        ],
    )
    assert fix_config(config)
    first, second = json.loads(config.read_text())["tests"]
    assert first["input"] == [""]
    assert first["output"] == ["a", ""]
    assert second["input"] == ["a", ""]


def test_fix_keeps_symlink_and_skips_an_already_normalized_file(tmp_path, capsys):
    config = tmp_path / "suite.json"
    _write(config, tests=[{"input": "", "output": "", "float_tolerance": None}])
    link = tmp_path / "alias.json"
    link.symlink_to(config)
    assert main(["validate", "--fix", str(link), str(config)]) == 0
    assert link.is_symlink()
    messages = capsys.readouterr().out
    assert "Already normalized" in messages
    assert "absolute tolerance" not in messages


def test_failed_replace_leaves_original_and_cleans_up(tmp_path, monkeypatch, capsys):
    config = tmp_path / "suite.json"
    _write(config)
    original = config.read_bytes()

    def fail_replace(self, target):
        raise PermissionError("cannot replace")

    monkeypatch.setattr(Path, "replace", fail_replace)
    assert main(["validate", "--fix", str(config)]) == 1
    assert "cannot replace" in capsys.readouterr().out
    assert config.read_bytes() == original
    assert list(tmp_path.iterdir()) == [config]


def test_strict_counts_interleaved_lines_without_rewriting(tmp_path, capsys):
    config = tmp_path / "suite.json"
    _write(
        config,
        tests=[
            {"input": "a\nb", "output": "c", "interleaved": True, "timeout": 0.2},
            {"input": "", "output": "", "timeout": 90},
        ],
    )
    original = config.read_bytes()
    assert main(["validate", "--strict", str(config)]) == 0
    messages = capsys.readouterr().out
    assert "Test 1: Interleaved test has fewer outputs" in messages
    assert "Test 1: Very short timeout" in messages
    assert "Test 2: Long timeout" in messages
    assert config.read_bytes() == original
