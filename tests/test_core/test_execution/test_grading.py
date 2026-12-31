"""Points are a property of the test, independent of how it was executed."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from testio.core.config_parser.data import MAX_WEIGHT
from testio.core.config_parser.parsers import ConfigNotParsable, ConfigParser
from testio.core.execution.data import (
    ComparisonOutputData,
    ComparisonResult,
    ExecutionManagerFactory,
)
from testio.core.execution.manager import ExecutionManager
from testio.core.execution.result_utils import Grade


@given(
    st.lists(st.tuples(st.sampled_from(ComparisonResult), st.integers(1, MAX_WEIGHT)))
)
def test_grade_round_trip_and_order_independence(cases):
    results = [ComparisonOutputData(result=state, weight=w) for state, w in cases]
    grade = Grade.from_results(results)
    assert grade.total_points == sum(w for _, w in cases)
    assert grade.earned_points == sum(
        w for state, w in cases if state == ComparisonResult.MATCH
    )
    assert 0 <= grade.score <= 100
    assert Grade.from_stored(r.to_dict() for r in reversed(results)) == grade


def test_pre_weight_reports_are_still_readable():
    results = [
        {"result": "ComparisonResult.MATCH"},
        {"result_name": "MATCH"},
        {"result_name": "TIMEOUT"},
    ]
    grade = Grade.from_stored(results)
    assert grade.to_dict() == {"earned_points": 2, "total_points": 3, "score": 66.67}
    assert Grade.from_results([]).score == 0


@pytest.mark.parametrize(
    "credits,weight,points",
    [
        ([0.1, 0.2, 0.3], 1, 0.6),
        ([0.3], 3, 0.9),
        ([0.5], 4, 2),
    ],
)
def test_fractional_points_survive_reordering_and_storage(credits, weight, points):
    cases = [
        ComparisonOutputData(result=ComparisonResult.PARTIAL, weight=weight, credit=c)
        for c in credits
    ]
    grade = Grade.from_results(cases)
    assert grade == Grade(points, weight * len(cases))
    assert type(grade.earned_points) is type(points)
    assert grade == Grade.from_results(reversed(cases))
    assert grade == Grade.from_stored(c.to_dict() for c in cases)


def test_null_credit_uses_the_stored_verdict():
    assert Grade.from_stored(
        [
            {"weight": 2, "credit": None, "result_name": "EXECUTION_ERROR"},
            {"credit": None, "result_name": "MATCH"},
        ]
    ) == Grade(1, 3)


@pytest.mark.parametrize("weight", [float("inf"), float("nan"), -float("inf")])
def test_non_finite_weights_are_invalid(weight):
    with pytest.raises(ConfigNotParsable, match="weight"):
        ConfigParser().parse_from_json(
            {
                "path": "answer.py",
                "command": "python3",
                "tests": [{"input": "", "output": "", "weight": weight}],
            }
        )


def test_build_errors_keep_all_available_points():
    suite = ConfigParser().parse_from_json(
        {
            "path": "hello.c",
            "compile_command": "gcc {source} -o {output}",
            "tests": [
                {"input": "", "output": "hello", "weight": 4.0},
                {"input": "", "output": "bye"},
            ],
        }
    )
    data = ExecutionManagerFactory.create_execution_manager_data(suite, "./hello")
    assert type(data[0].weight) is int
    for case in data:
        case.compile_error = "Compilation failed"
    results = [ExecutionManager().run(case) for case in data]
    assert all(r.result == ComparisonResult.EXECUTION_ERROR for r in results)
    assert Grade.from_results(results) == Grade(0, 5)
