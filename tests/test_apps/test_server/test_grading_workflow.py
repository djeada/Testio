"""Integration checks for suite drafts, batch grading and separate exam servers."""

import csv
import json
from io import StringIO

import pytest
from fastapi.testclient import TestClient

from testio.apps.server.app.testio_server import create_app
from testio.apps.server.database.configuration_data import load_suite_config_json

STUDENT_SITE = "https://students.example.org"
SUITE = {
    "command": "python3",
    "path": "answer.py",
    "tests": [
        {"input": "hidden-input", "output": "HIDDEN-INPUT", "ignore_whitespace": True}
    ],
}


def test_validate_draft_requires_teacher_and_preserves_active_suite(
    teacher_client, anon_client, monkeypatch
):
    url = "/api/config/validate"
    assert anon_client.post(url, json=SUITE).status_code == 401
    assert teacher_client.post("/update_test_suite", json=SUITE).status_code == 200

    monkeypatch.setenv("TESTIO_MAX_TEST_TIMEOUT", "0.75")
    editor = teacher_client.get("/config-generator")
    assert editor.context["timeout"] == editor.context["max_timeout"] == 0.75
    case = {"input": "", "output": "3.14", "timeout": 0.75, "float_tolerance": 0.01}
    draft = {**SUITE, "tests": [case]}
    assert teacher_client.post(url, json=draft).json() == {"total_tests": 1}
    for tests in ([], [{**case, "timeout": 1}], [{**case, "use_regex": True}]):
        assert (
            teacher_client.post(url, json={**draft, "tests": tests}).status_code == 400
        )
    load_suite_config_json.invalidate()
    assert load_suite_config_json() == SUITE


def _batch(client, tests):
    config = {
        "name": "echo",
        "command": "python3",
        "code": "import sys\nprint(sys.stdin.read())",
        "tests": tests,
    }
    return client.post("/api/batch/execute", json={"configurations": [config]})


def test_batch_uses_suite_matching_rules_without_rounding_integers(teacher_client):
    # A float conversion would round this limit up and pass the last test.
    limit = 2**53 + 3
    response = _batch(
        teacher_client,
        [
            {"input": "a  b", "output": "a b", "ignore_whitespace": True},
            {"input": "1.1", "output": [1], "float_tolerance": 0.1, "timeout": 2.5},
            {"input": ["a", "b"], "output": "b\na", "unordered": True},
            {"input": [limit], "output": str(limit)},
            {"input": str(limit + 1), "output": "0", "float_tolerance": limit},
        ],
    )
    assert response.status_code == 200
    tests = response.json()["results"][0]["test_results"]
    assert [test["passed"] for test in tests] == [True, True, True, True, False]


@pytest.mark.parametrize(
    ("tests", "status"),
    [
        ([], 422),
        ([{"unordered": 1}], 422),
        ([{"ignore_whitespace": "false"}], 422),
        ([{"float_tolerance": True}], 422),
        ([{"float_tolerance": -1}], 422),
        ([{"float_tolerance": 0, "unordered": True}], 400),
    ],
)
def test_batch_rejects_invalid_cases(teacher_client, tests, status):
    assert _batch(teacher_client, tests).status_code == status


@pytest.fixture
def student_client():
    with TestClient(create_app("student"), base_url=STUDENT_SITE) as student:
        yield student


@pytest.fixture
def exam(teacher_client, monkeypatch):
    monkeypatch.setenv("TESTIO_STUDENT_BASE_URL", STUDENT_SITE + "/")
    response = teacher_client.post(
        "/api/exam/create_session", json={"config_data": SUITE}
    )
    assert response.status_code == 200
    session_id = response.json()["session_id"]
    assert response.json()["session_url"] == f"{STUDENT_SITE}/student/{session_id}"
    return session_id


def test_separate_student_server_grades_privately_and_teacher_can_export(
    exam, teacher_client, student_client
):
    public = student_client.get(f"/api/exam/session/{exam}/public")
    assert public.json()["total_tests"] == 1
    assert "config_data" not in public.json()
    page = student_client.get(f"/student/{exam}")
    assert page.status_code == 200
    assert "hidden-input" not in (public.text + page.text).lower()

    identity = {"session_id": exam, "student_id": "-Ada"}
    joined = student_client.post("/api/exam/join", json=identity)
    assert joined.status_code == 200
    payload = {**joined.json(), "code": "print('  ', input().upper())"}
    for action in ("test_code", "submit_code"):
        response = student_client.post(f"/api/exam/{action}", json=payload)
        assert response.status_code == 200
        assert response.json()["score"] == 100
        assert "hidden-input" not in response.text.lower()
        assert set(response.json()["test_results"][0]) == {
            "test",
            "result",
            "result_name",
        }

    assert teacher_client.get("/").context["sessions"][0]["submissions"] == 1
    export = f"/api/export/session/{exam}"
    assert teacher_client.get(export).json()["submissions"][0]["student_id"] == "-Ada"
    for url in (export, "/api/export/all-sessions"):
        report = teacher_client.get(url, params={"format": "csv"})
        (row,) = csv.DictReader(StringIO(report.text))
        assert row["Student ID"] == "'-Ada"
        assert row["Passed Tests"] == "1"


def test_teacher_history_and_monitor_follow_exam_lifecycle(
    exam, teacher_client, student_client, anon_client
):
    monitor = f"/exam?session={exam}"
    full = f"/api/exam/session/{exam}"
    export = f"/api/export/session/{exam}"
    for url in (full, export, f"/api/exam/submissions/{exam}"):
        assert student_client.get(url).status_code == 404
        assert anon_client.get(url).status_code == 401
    assert student_client.get(monitor).status_code == 404
    assert anon_client.get(monitor, follow_redirects=False).status_code == 303
    for client in (student_client, anon_client):
        assert exam not in client.get("/").text

    home = teacher_client.get("/")
    assert monitor in home.text
    assert "no-store" in home.headers["cache-control"]
    opened = teacher_client.get(monitor)
    assert opened.context["session_id"] == exam
    assert opened.context["student_url"] == f"{STUDENT_SITE}/student/{exam}"
    assert opened.context["active"] is True
    assert "no-store" in opened.headers["cache-control"]
    assert "hidden-input" not in (home.text + opened.text).lower()

    assert teacher_client.post(f"/api/exam/end_session/{exam}").status_code == 200
    assert teacher_client.get(monitor).context["active"] is False
    assert teacher_client.get("/").context["sessions"][0]["is_active"] is False
    assert student_client.get(full + "/public").json()["is_active"] is False
    assert student_client.get(f"/student/{exam}").status_code == 403
    assert teacher_client.get(export).status_code == 200

    assert teacher_client.delete(full).status_code == 200
    assert exam not in teacher_client.get("/").text
    assert teacher_client.get(monitor).status_code == 404
    assert teacher_client.get(export).status_code == 404
    assert student_client.get(full + "/public").status_code == 404


def test_empty_suites_never_start_grading(teacher_client):
    suite = {**SUITE, "tests": []}
    assert teacher_client.post("/update_test_suite", json=suite).status_code == 400
    assert (
        teacher_client.post(
            "/api/exam/create_session", json={"config_data": suite}
        ).status_code
        == 400
    )
    files = {
        "config_file": ("suite.json", json.dumps(suite), "application/json"),
        "student_files": ("answer.py", b"print(0)", "text/plain"),
    }
    assert teacher_client.post("/homework_submission", files=files).status_code == 400


def test_open_suite_preserves_text_and_never_activates_it(teacher_client, anon_client):
    url = "/api/config/open"
    suite = {
        **SUITE,
        "$schema": "testio-config.schema.json",
        "tests": [
            {"input": [2**53 + 1, ""], "output": ["line 1", "", "  line 3 "]},
            {"input": "\n", "output": [0.0], "float_tolerance": 0},
        ],
    }
    assert anon_client.post(url, json=suite).status_code == 401
    response = teacher_client.post(url, json=suite)
    assert response.status_code == 200
    assert "no-store" in response.headers["cache-control"]
    opened = response.json()
    assert opened["$schema"] == suite["$schema"]
    first, second = opened["tests"]
    assert first["input"] == "9007199254740993\n\n"
    assert first["output"] == "line 1\n\n  line 3 "
    assert second["input"] == "\n"
    assert second["output"] == "0.0"
    assert second["float_tolerance"] == 0
    assert load_suite_config_json() is None


@pytest.mark.parametrize(
    "extra",
    [
        {"notes": "private"},
        {"tests": [{"input": "", "output": "", "points": 3}]},
        {"tests": [{"input": "", "output": "", "float_tolerance": 2**53 + 1}]},
        {"path": "one\ntwo.py"},
    ],
)
def test_open_suite_refuses_lossy_edits(teacher_client, extra):
    response = teacher_client.post("/api/config/open", json={**SUITE, **extra})
    assert response.status_code == 400
