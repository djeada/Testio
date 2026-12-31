"""The published JSON schema must agree with the parser."""

import json
from pathlib import Path

import pytest

jsonschema = pytest.importorskip("jsonschema")

from testio.core.config_parser.parsers import validate_config_data  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = json.loads(
    (ROOT / "src" / "testio" / "schemas" / "testio-config.schema.json").read_text()
)
EXAMPLE_CONFIGS = sorted((ROOT / "examples").glob("*/*.json"))


def _schema_errors(data):
    return list(jsonschema.Draft202012Validator(SCHEMA).iter_errors(data))


@pytest.mark.parametrize(
    "path", EXAMPLE_CONFIGS, ids=lambda p: p.parent.name + "/" + p.name
)
def test_examples_are_schema_and_parser_valid(path):
    data = json.loads(path.read_text())
    assert _schema_errors(data) == []
    assert validate_config_data(data) == []


@pytest.mark.parametrize(
    "config",
    [
        {
            "command": "python3",
            "path": "p.py",
            "tests": [{"input": "a", "output": "a"}],
        },
        {"run_command": "node", "path": "p.js", "tests": []},
        {"command": "python3", "path": "p.py", "checker": None, "tests": []},
        {
            "command": "python3",
            "path": "p.py",
            "checker": "python3 check.py",
            "tests": [],
        },
        {
            "compile_command": "gcc {source} -o {output}",
            "path": "p.c",
            "tests": [
                {"input": [], "output": [1, 2], "timeout": 0.5, "unordered": True}
            ],
        },
    ],
)
def test_valid_configs_accepted_by_both(config):
    assert _schema_errors(config) == []
    assert validate_config_data(config) == []


@pytest.mark.parametrize(
    "config",
    [
        {"path": "p.py", "tests": []},
        {"command": "python3", "path": "p.py", "checker": " ", "tests": []},
        {"command": "python3", "path": "p.py", "checker": True, "tests": []},
        {"checker": "./check", "path": "p.py", "tests": []},
        {"command": "   ", "path": "p.py", "tests": []},
        {"command": "python3", "path": "   ", "tests": []},
        {"command": "python3", "tests": []},
        {"command": "python3", "path": "p.py", "tests": {}},
        {"command": "python3", "path": "p.py", "tests": [{"output": "x"}]},
        {
            "command": "python3",
            "path": "p.py",
            "tests": [{"input": "", "output": "", "timeout": 0}],
        },
        {
            "command": "python3",
            "path": "p.py",
            "tests": [{"input": "", "output": "", "use_regex": "yes"}],
        },
    ],
)
def test_invalid_configs_rejected_by_both(config):
    assert _schema_errors(config) != []
    assert validate_config_data(config) != []


@pytest.mark.parametrize(
    "options,valid",
    [
        ({"ignore_whitespace": True}, True),
        ({"float_tolerance": 0}, True),
        ({"float_tolerance": 0.01, "ignore_whitespace": True}, True),
        ({"ignore_whitespace": False, "use_regex": True, "unordered": True}, True),
        ({"ignore_whitespace": 1}, False),
        ({"float_tolerance": -1}, False),
        ({"float_tolerance": True}, False),
        ({"float_tolerance": "1"}, False),
        ({"float_tolerance": None, "use_regex": True}, True),
        ({"float_tolerance": 0, "use_regex": True}, False),
        ({"float_tolerance": 1, "unordered": True}, False),
        ({"ignore_whitespace": True, "use_regex": True}, False),
        ({"ignore_whitespace": True, "unordered": True}, False),
    ],
)
def test_token_matching_validation(options, valid):
    config = {
        "command": "python3",
        "path": "p.py",
        "tests": [{"input": "", "output": "1", **options}],
    }
    assert (not _schema_errors(config)) == valid
    assert (not validate_config_data(config)) == valid


@pytest.mark.parametrize(
    "weight,valid",
    [
        (1, True),
        (2.0, True),
        (10000, True),
        (10001, False),
        (0, False),
        (-1, False),
        (2.5, False),
        ("2", False),
        (True, False),
        (None, False),
        ([], False),
        (10**400, False),
    ],
)
def test_weight_schema_matches_parser(weight, valid):
    suite = {
        "command": "python3",
        "path": "answer.py",
        "tests": [{"input": "a", "output": "b", "weight": weight}],
    }
    assert (not _schema_errors(suite)) == valid
    errors = validate_config_data(suite)
    assert (not errors) == valid
    if errors:
        assert "tests[1]" in errors[0] and "weight" in errors[0]
