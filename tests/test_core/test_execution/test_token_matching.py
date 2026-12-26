"""Token-based matching across the shared execution path."""

import pytest

from testio.core.config_parser.parsers import ConfigNotParsable, ConfigParser
from testio.core.execution.comparator import OutputComparator
from testio.core.execution.data import (
    ComparisonInputData,
    ComparisonResult,
    ExecutionManagerFactory,
    ExecutionOutputData,
)
from testio.core.execution.manager import ExecutionManager


@pytest.mark.parametrize(
    "expected, actual, tolerance, matches",
    [
        ("hello world", "\thello  \nworld ", None, True),
        ("hello world", "helloworld", None, False),
        ("hello world", "world hello", None, False),
        ("", " \t\n", None, True),
        ("1", "1.0", None, False),
        ("result: -0.5 2", "result:\t-.50   +2E0", 0, True),
        ("result: 5", "Result: 5", 1, False),
        ("5kg", "5.0kg", 1, False),
        ("1 2", "1", 1, False),
        ("1", "1 2", 1, False),
        ("1.0", "1.1", 0.1, True),
        ("1.0", "1.10000000000000000000000000001", 0.1, False),
        ("-1e-4", "1e-4", 0.0002, True),
        ("9007199254740992", "9007199254740993", 0, False),
        ("0", "1e-400", 0, False),
        ("1", "1e999999999999999999999", 1, False),
        ("1", "NaN", 1, False),
        ("1", "-Infinity", 1, False),
        ("1000", "1_000", 1, False),
    ],
)
def test_token_matching(expected, actual, tolerance, matches):
    result = OutputComparator().compare(
        ComparisonInputData(
            expected_output=expected,
            execution_output=ExecutionOutputData(stdout=actual),
            ignore_whitespace=tolerance is None,
            float_tolerance=tolerance,
        )
    )
    assert result.result == (
        ComparisonResult.MATCH if matches else ComparisonResult.MISMATCH
    )
    assert result.expected_output == expected
    assert result.output == actual


@pytest.mark.parametrize("value", [float("inf"), float("-inf"), float("nan")])
def test_non_finite_tolerance_is_rejected(value):
    with pytest.raises(ConfigNotParsable, match=r"tests\[1\].*float_tolerance"):
        ConfigParser().parse_from_json(
            {
                "command": "python3",
                "path": "p.py",
                "tests": [{"input": "", "output": "", "float_tolerance": value}],
            }
        )


@pytest.mark.parametrize("tolerance", [float("inf"), float("nan"), -1, True])
def test_invalid_prepared_tolerance_cannot_pass_or_crash(tolerance):
    result = OutputComparator().compare(
        ComparisonInputData(
            expected_output="1",
            execution_output=ExecutionOutputData(stdout="2"),
            float_tolerance=tolerance,
        )
    )
    assert result.result == ComparisonResult.MISMATCH


def test_matching_modes_survive_execution_and_are_opt_in(tmp_path):
    program = tmp_path / "p.py"
    program.write_text('print("value:   1.0")\n')
    case = {"input": [], "output": "value: 1.0"}
    config = ConfigParser().parse_from_json(
        {
            "command": "python3",
            "path": program.name,
            "tests": [
                case,
                {**case, "ignore_whitespace": True},
                {**case, "output": "value: 1", "float_tolerance": 0},
                {**case, "output": "value: 1.1", "float_tolerance": 0.1},
            ],
        }
    )
    cases = ExecutionManagerFactory.build_for_file(config, str(program))
    manager = ExecutionManager()
    assert [manager.run(test).result for test in cases] == [
        ComparisonResult.MISMATCH,
        ComparisonResult.MATCH,
        ComparisonResult.MATCH,
        ComparisonResult.MATCH,
    ]
