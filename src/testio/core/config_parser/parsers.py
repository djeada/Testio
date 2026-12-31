"""
Parser for the JSON config file.
Gets the path to the config file as an input and returns
a Python representation of the config file as an output.


Example:

{
    "command": "python",
    "path": "path/to/script.py",
    "tests": [
        {
            "input": "input data",
            "output": "output data",
            "timeout": 10
        },
        {
            "input": [
                "input line 1",
                "input line 2"
            ],
            "output": [
                "output line 1",
                "output line 2"
            ],
            "timeout": 15
        }
    ]
}

becomes

TestSuiteConfig(
    command="python",
    path="path/to/script.py",
    tests=[
        TestData(
            input="input data",
            output="output data",
            timeout=10
        ),
        TestData(
            input=[
                "input line 1",
                "input line 2"
            ],
            output=[
                "output line 1",
                "output line 2"
            ],
            timeout=15
        )
    ]
)
"""

import json
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path
from string import Formatter
from typing import Any, List, Union

from testio.core.execution import isolation
from testio.core.execution.checker import Checker
from testio.core.execution.command_utils import (
    split_checker_command,
    split_command,
    validate_command_template,
)
from testio.core.execution.data import as_lines

from .data import MAX_WEIGHT, TestData, TestSuiteConfig

DEFAULT_TIMEOUT_SECONDS = 5


def get_max_test_timeout() -> float:
    """Upper bound for a single test's timeout (TESTIO_MAX_TEST_TIMEOUT, seconds)."""
    return float(os.environ.get("TESTIO_MAX_TEST_TIMEOUT", "300"))


class ConfigNotParsable(ValueError):
    """Raised when a config file cannot be read or fails validation."""

    def __init__(self, reason: str = "") -> None:
        self.reason = reason
        message = "Config file is not parsable"
        super().__init__(f"{message}: {reason}" if reason else message)


@dataclass
class CONFIG_SCHEMA:
    """
    Class that represents the json schema for the config file.
    """

    COMMAND: str = "command"
    PATH: str = "path"
    TESTS: str = "tests"
    TEST_INPUT: str = "input"
    TEST_OUTPUT: str = "output"
    TIMEOUT: str = "timeout"
    WEIGHT: str = "weight"
    USE_REGEX: str = "use_regex"
    INTERLEAVED: str = "interleaved"
    UNORDERED: str = "unordered"
    IGNORE_WHITESPACE: str = "ignore_whitespace"
    FLOAT_TOLERANCE: str = "float_tolerance"
    COMPILE_COMMAND: str = "compile_command"
    RUN_COMMAND: str = "run_command"
    CHECKER: str = "checker"


_COMMAND_FIELDS = (
    CONFIG_SCHEMA.COMMAND,
    CONFIG_SCHEMA.RUN_COMMAND,
    CONFIG_SCHEMA.COMPILE_COMMAND,
)
_FLAG_FIELDS = (
    CONFIG_SCHEMA.USE_REGEX,
    CONFIG_SCHEMA.INTERLEAVED,
    CONFIG_SCHEMA.UNORDERED,
    CONFIG_SCHEMA.IGNORE_WHITESPACE,
)


def _is_finite_number(value: Any) -> bool:
    # JSON integers are finite, even when too large to convert to float.
    if isinstance(value, int):
        return not isinstance(value, bool)
    return isinstance(value, float) and math.isfinite(value)


def _is_text_block(value: Any) -> bool:
    """A str, or a list of scalar lines (numbers are accepted and stringified)."""
    if isinstance(value, str):
        return True
    return isinstance(value, list) and all(
        isinstance(item, str) or _is_finite_number(item) for item in value
    )


def _normalise_text_block(value: Union[str, List[Any]]) -> Union[str, List[str]]:
    if isinstance(value, str):
        return value
    return [str(item) for item in value]


def _validate_placeholders(command: str, field: str) -> None:
    """Check each argument as the runner will format it, without expanding it."""
    if field == CONFIG_SCHEMA.COMPILE_COMMAND:
        allowed = {"source", "output"}
    elif "{" in command:
        allowed = {"output", "dir", "stem"}
    else:
        # A plain run command has the program path appended without formatting.
        return

    formatter = Formatter()
    for arg in split_command(command):
        for _, name, spec, conversion in formatter.parse(arg):
            if name is not None and (name not in allowed or spec or conversion):
                raise ValueError(f"Invalid placeholder in '{field}': {arg!r}")


def validate_config_data(data: Any) -> List[str]:
    """Return a list of human-readable problems with a config; empty if valid."""
    if not isinstance(data, dict):
        return ["config must be a JSON object"]

    errors: List[str] = []

    has_command = False
    run_command = data.get(CONFIG_SCHEMA.RUN_COMMAND)
    overrides_command = isinstance(run_command, str) and run_command.strip()
    for field_name in _COMMAND_FIELDS:
        value = data.get(field_name)
        if value is None:
            continue
        if not isinstance(value, str):
            errors.append(f"'{field_name}' must be a string")
            continue
        if value.strip():
            has_command = True
            try:
                validate_command_template(value, field_name)
                if field_name != CONFIG_SCHEMA.COMMAND or not overrides_command:
                    _validate_placeholders(value, field_name)
            except ValueError as exc:
                errors.append(str(exc))
    if not has_command:
        errors.append(
            "one of 'command', 'run_command' or 'compile_command' must be non-empty"
        )

    checker = data.get(CONFIG_SCHEMA.CHECKER)
    if checker is not None:
        if not isinstance(checker, str):
            errors.append("'checker' must be a string")
        else:
            try:
                split_checker_command(checker)
            except ValueError as exc:
                errors.append(f"Invalid checker: {exc}")

    path = data.get(CONFIG_SCHEMA.PATH)
    if not isinstance(path, str) or not path.strip():
        errors.append("'path' is required and must be a non-empty string")

    tests = data.get(CONFIG_SCHEMA.TESTS)
    if not isinstance(tests, list):
        errors.append("'tests' is required and must be a list")
        return errors

    max_timeout = get_max_test_timeout()
    for index, test in enumerate(tests, start=1):
        where = f"tests[{index}]"
        if not isinstance(test, dict):
            errors.append(f"{where} must be an object")
            continue
        for field_name in (CONFIG_SCHEMA.TEST_INPUT, CONFIG_SCHEMA.TEST_OUTPUT):
            if field_name not in test:
                errors.append(f"{where}: '{field_name}' is required")
            elif not _is_text_block(test[field_name]):
                errors.append(
                    f"{where}: '{field_name}' must be a string or a list of strings or finite numbers"
                )
        weight = test.get(CONFIG_SCHEMA.WEIGHT, 1)
        # JSON Schema considers 2 and 2.0 the same integer. Reject booleans,
        # numeric strings and fractions before converting to an integer.
        if not (
            _is_finite_number(weight)
            and 1 <= weight <= MAX_WEIGHT
            and weight == int(weight)
        ):
            errors.append(
                f"{where}: 'weight' must be an integer from 1 to {MAX_WEIGHT}"
            )
        timeout = test.get(CONFIG_SCHEMA.TIMEOUT, DEFAULT_TIMEOUT_SECONDS)
        if not _is_finite_number(timeout) or timeout <= 0:
            errors.append(f"{where}: 'timeout' must be a positive number of seconds")
        elif timeout > max_timeout:
            errors.append(f"{where}: 'timeout' must not exceed {max_timeout:g} seconds")
        for flag in _FLAG_FIELDS:
            if flag in test and not isinstance(test[flag], bool):
                errors.append(f"{where}: '{flag}' must be true or false")

        # Existing suites may set both flags. Unordered comparison takes precedence.
        output = test.get(CONFIG_SCHEMA.TEST_OUTPUT)
        if (
            test.get(CONFIG_SCHEMA.USE_REGEX) is True
            and not test.get(CONFIG_SCHEMA.UNORDERED)
            and _is_text_block(output)
        ):
            try:
                re.compile("\n".join(as_lines(output)))
            except (re.error, OverflowError, RecursionError, ValueError) as exc:
                errors.append(f"{where}: invalid regular expression in 'output': {exc}")

        tolerance = test.get(CONFIG_SCHEMA.FLOAT_TOLERANCE)
        if tolerance is not None and (
            not _is_finite_number(tolerance) or tolerance < 0
        ):
            errors.append(
                f"{where}: 'float_tolerance' must be a finite non-negative number"
            )

        token_mode = (
            test.get(CONFIG_SCHEMA.IGNORE_WHITESPACE) is True or tolerance is not None
        )
        if token_mode and (
            test.get(CONFIG_SCHEMA.USE_REGEX) or test.get(CONFIG_SCHEMA.UNORDERED)
        ):
            errors.append(
                f"{where}: 'ignore_whitespace' and 'float_tolerance' cannot be "
                "combined with 'use_regex' or 'unordered'"
            )

    return errors


class ConfigParser:
    def parse_from_path(
        self, path: Union[str, Path], *, allow_checker: bool = False
    ) -> TestSuiteConfig:
        """Load and validate a config file.

        :raises ConfigNotParsable: with a message describing every problem found.
        """
        return self.parse_from_json(
            self._load(path), checker_dir=Path(path).parent if allow_checker else None
        )

    def parse_from_json(
        self, json_data: Any, *, checker_dir: Path | None = None
    ) -> TestSuiteConfig:
        """Validate an already-decoded config.

        :raises ConfigNotParsable: with a message describing every problem found.
        """
        errors = validate_config_data(json_data)
        if errors:
            raise ConfigNotParsable("; ".join(errors))

        checker = None
        if json_data.get(CONFIG_SCHEMA.CHECKER) is not None:
            if checker_dir is None:
                raise ConfigNotParsable("Only local run and batch support a checker")
            if isolation.enabled():
                raise ConfigNotParsable(
                    "Custom checkers are unsupported with TESTIO_ISOLATION=bubblewrap"
                )
            try:
                checker = Checker.load(json_data[CONFIG_SCHEMA.CHECKER], checker_dir)
            except ValueError as exc:
                raise ConfigNotParsable(str(exc)) from exc

        tests = [
            TestData(
                input=_normalise_text_block(test[CONFIG_SCHEMA.TEST_INPUT]),
                output=_normalise_text_block(test[CONFIG_SCHEMA.TEST_OUTPUT]),
                timeout=test.get(CONFIG_SCHEMA.TIMEOUT, DEFAULT_TIMEOUT_SECONDS),
                weight=int(test.get(CONFIG_SCHEMA.WEIGHT, 1)),
                use_regex=test.get(CONFIG_SCHEMA.USE_REGEX, False),
                interleaved=test.get(CONFIG_SCHEMA.INTERLEAVED, False),
                unordered=test.get(CONFIG_SCHEMA.UNORDERED, False),
                ignore_whitespace=test.get(CONFIG_SCHEMA.IGNORE_WHITESPACE, False),
                float_tolerance=test.get(CONFIG_SCHEMA.FLOAT_TOLERANCE),
            )
            for test in json_data[CONFIG_SCHEMA.TESTS]
        ]

        return TestSuiteConfig(
            command=(json_data.get(CONFIG_SCHEMA.COMMAND) or "").strip(),
            path=json_data[CONFIG_SCHEMA.PATH],
            tests=tests,
            compile_command=(
                json_data.get(CONFIG_SCHEMA.COMPILE_COMMAND) or ""
            ).strip(),
            run_command=(json_data.get(CONFIG_SCHEMA.RUN_COMMAND) or "").strip(),
            checker=checker,
        )

    def validate(self, path: Union[str, Path]) -> bool:
        try:
            self.parse_from_path(path, allow_checker=True)
            return True
        except ConfigNotParsable:
            return False

    @staticmethod
    def _load(path: Union[str, Path]) -> Any:
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (ValueError, RecursionError) as exc:
            raise ConfigNotParsable(f"invalid JSON: {exc}") from exc
        except OSError as exc:
            raise ConfigNotParsable(f"cannot read {path}: {exc.strerror}") from exc
