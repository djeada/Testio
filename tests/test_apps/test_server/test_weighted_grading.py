"""The same submission should earn the same grade in every workspace."""

import csv
import json
from io import StringIO

import pytest

from testio.apps.server.execution import _timeout_result
from testio.core.execution.data import ComparisonResult, ExecutionManagerInputData
from testio.core.execution.result_utils import Grade

SUITE = {
    "command": "python3",
    "path": "answer.py",
    "tests": [
        {"input": "4", "output": "4", "weight": 3},
        {"input": "-4", "output": "4"},
    ],
}
CODE = "print(input())"
GRADE = {"score": 75, "earned_points": 3, "total_points": 4}


def test_queue_timeout_keeps_weight():
    result = _timeout_result(ExecutionManagerInputData(weight=7))
    assert result.result == ComparisonResult.TIMEOUT
    assert Grade.from_results([result]) == Grade(0, 7)


def test_draft_then_practice(teacher_client):
    draft = teacher_client.post("/api/config/open", json=SUITE).json()
    assert [t["weight"] for t in draft["tests"]] == [3, 1]
    assert teacher_client.post("/update_test_suite", json=SUITE).status_code == 200
    practice = teacher_client.post("/execute_tests", json={"script_text": CODE}).json()
    assert GRADE.items() <= practice.items()
    assert practice["total_passed_tests"] == 1
    assert practice["results"][0]["passed_tests_ratio"] == 50


def test_homework_and_exercise_scores_match(teacher_client):
    config_file = ("suite.json", json.dumps(SUITE), "application/json")
    program = ("answer.py", CODE, "text/plain")
    homework = teacher_client.post(
        "/homework_submission",
        files={"config_file": config_file, "student_files": program},
    )
    exercise = teacher_client.post(
        "/api/exercise/submit",
        data={"student_name": "Ada"},
        files={"config_file": config_file, "code_file": program},
    )
    assert homework.status_code == exercise.status_code == 200
    for result in (homework.json()["student_results"][0], exercise.json()):
        assert GRADE.items() <= result.items()
        assert result["total_tests"] == 2 and result["passed_tests"] == 1
        assert result["test_results"][0]["weight"] == 3
    saved = teacher_client.get(
        f"/student_submissions/{exercise.json()['submission_id']}"
    )
    assert saved.json()["score"] == 75
    assert saved.json()["test_results"] == exercise.json()["test_results"]


def _batch_config(tests):
    return {"name": "echo", "command": "python3", "code": CODE, "tests": tests}


def test_batch_pools_points_across_configurations(teacher_client):
    # 3/4 and 0/5 give 3/9 overall. Averaging the percentages would give 37.5%.
    extra = {"input": "4", "output": "5", "weight": 5.0}
    configs = [_batch_config(SUITE["tests"]), _batch_config([extra])]
    response = teacher_client.post(
        "/api/batch/execute", json={"configurations": configs}
    )
    assert response.status_code == 200
    data = response.json()
    assert GRADE.items() <= data["results"][0].items()
    assert data["results"][1]["test_results"][0]["weight"] == 5
    assert data["total_passed"] == 1 and data["total_tests"] == 3
    assert data["earned_points"] == 3 and data["total_points"] == 9
    assert data["overall_score"] == 33.33


@pytest.mark.parametrize("bad", [True, "2", 0, 1.5, 10001, None])
def test_invalid_weight_rejected_before_grading(teacher_client, bad):
    tests = [{"input": "", "output": "", "weight": bad}]
    for route in ("/api/config/open", "/api/config/validate"):
        response = teacher_client.post(route, json={**SUITE, "tests": tests})
        assert response.status_code == 400
        assert "weight" in response.json()["detail"]
    response = teacher_client.post(
        "/api/batch/execute", json={"configurations": [_batch_config(tests)]}
    )
    assert response.status_code == 422


def _submit_exam(teacher, student, suite, name):
    created = teacher.post("/api/exam/create_session", json={"config_data": suite})
    session = created.json()["session_id"]
    identity = {"session_id": session, "student_id": name}
    claim = student.post("/api/exam/join", json=identity).json()
    for action in ("test_code", "submit_code", "submission_status"):
        payload = claim if action == "submission_status" else {**claim, "code": CODE}
        response = student.post("/api/exam/" + action, json=payload)
        assert response.status_code == 200
        data = response.json()
        assert data["passed_tests"] == 1 and data["total_tests"] == 2
        if suite == SUITE:
            assert GRADE.items() <= data.items()
        else:
            assert data["score"] == 50
        for test in data["test_results"]:
            assert set(test) == {"test", "result", "result_name"}
    return session


def test_saved_grades_recovery_statistics_and_mixed_exports(
    teacher_client, anon_client
):
    exam = _submit_exam(teacher_client, anon_client, SUITE, "Ada")
    stats = teacher_client.get(f"/api/stats/session/{exam}").json()
    assert stats["average_score"] == 75 and stats["pass_rate"] == 100
    url = f"/api/export/session/{exam}"
    report = teacher_client.get(url).json()["submissions"][0]
    assert report["score"] == 75
    assert report["test_summary"] == {
        "passed": 1,
        "failed": 1,
        "total": 2,
        "earned_points": 3,
        "total_points": 4,
    }

    plain = {**SUITE, "tests": [dict(t, weight=1) for t in SUITE["tests"]]}
    other = _submit_exam(teacher_client, anon_client, plain, "Lin")
    original = teacher_client.get(f"/api/export/session/{other}?format=csv")
    assert "Earned Points" not in original.text
    for route in (url, "/api/export/all-sessions"):
        csv_export = teacher_client.get(route, params={"format": "csv"})
        rows = {r["Student ID"]: r for r in csv.DictReader(StringIO(csv_export.text))}
        assert rows["Ada"]["Earned Points"] == "3"
        assert rows["Ada"]["Total Points"] == "4"
        assert rows["Ada"]["Passed Tests"] == "1"
        if route.endswith("all-sessions"):
            assert rows["Lin"]["Earned Points"] == "1"
            assert rows["Lin"]["Total Points"] == "2"
