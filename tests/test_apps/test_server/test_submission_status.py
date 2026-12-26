"""Final exam results survive reloads but remain scoped to the original claim."""

import pytest
from fastapi.testclient import TestClient

from testio.apps.server.app.testio_server import create_app
from testio.apps.server.database.exam_sessions import ExamSessionsTable
from testio.apps.server.routes import exam_session

STATUS = "/api/exam/submission_status"
SUBMIT = "/api/exam/submit_code"
CODE = "print(input())"


@pytest.fixture
def student():
    with TestClient(create_app("student")) as client:
        yield client


@pytest.fixture
def claim(teacher_client, student):
    suite = {
        "command": "python3",
        "path": "answer.py",
        "tests": [
            {"input": "first", "output": "first"},
            {"input": "secret", "output": "private-answer"},
        ],
    }
    created = teacher_client.post(
        "/api/exam/create_session", json={"config_data": suite}
    )
    identity = {"session_id": created.json()["session_id"], "student_id": "Ada"}
    return student.post("/api/exam/join", json=identity).json()


def test_recover_stored_result_without_regrading_or_exposing_answers(
    claim, student, teacher_client, monkeypatch
):
    session = claim["session_id"]
    assert student.post(STATUS, json=claim).json() == {"submitted": False}
    submitted = student.post(SUBMIT, json={**claim, "code": CODE})
    assert submitted.status_code == 200

    async def no_execution(*args, **kwargs):
        pytest.fail("Looking up a submission must never run code")

    monkeypatch.setattr(exam_session, "run_submission", no_execution)
    restored = student.post(STATUS, json=claim)
    assert "no-store" in restored.headers["cache-control"]
    assert restored.json() == {
        "submitted": True,
        "passed_tests": 1,
        "total_tests": 2,
        "score": 50,
        "test_results": submitted.json()["test_results"],
    }
    for result in restored.json()["test_results"]:
        assert set(result) == {"test", "result", "result_name"}

    assert teacher_client.post(f"/api/exam/end_session/{session}").status_code == 200
    assert student.post(STATUS, json=claim).json() == restored.json()
    assert teacher_client.delete(f"/api/exam/session/{session}").status_code == 200
    assert student.post(STATUS, json=claim).status_code == 404


def test_released_claim_cannot_be_used_to_recover_someone_elses_grade(
    claim, student, teacher_client
):
    session = claim["session_id"]
    identity = {"session_id": session, "student_id": "Ada"}
    release = f"/api/exam/session/{session}/participants/Ada"
    conflict = student.post("/api/exam/join", json=identity)
    assert conflict.status_code == 409
    assert teacher_client.delete(release).status_code == 200
    replacement = student.post("/api/exam/join", json=identity).json()
    assert student.post(SUBMIT, json={**replacement, "code": CODE}).status_code == 200
    assert student.post(STATUS, json=identity).status_code == 422
    assert student.post(STATUS, json=claim).status_code == 403
    assert (
        student.post(STATUS, json={**replacement, "student_id": "Bob"}).status_code
        == 403
    )
    assert teacher_client.delete(release).status_code == 200
    assert student.post(STATUS, json=replacement).status_code == 403
    retry = student.post("/api/exam/join", json=identity)
    assert retry.status_code == 409
    assert retry.json() == conflict.json()
    assert "final submission" in retry.json()["detail"]


@pytest.mark.parametrize(
    ("change", "expected"), [("end", 403), ("delete", 404), ("reset", 403)]
)
def test_session_and_participant_are_checked_at_write_time(
    claim, student, monkeypatch, change, expected
):
    session = claim["session_id"]
    db = ExamSessionsTable()
    grade = exam_session.run_submission

    async def change_while_grading(*args, **kwargs):
        result = await grade(*args, **kwargs)
        if change == "end":
            assert db.end_session(session)
        elif change == "delete":
            assert db.delete_session(session)
        else:
            assert db.remove_participant(session, "Ada")
            assert db.register_participant(session, "Ada")
        return result

    monkeypatch.setattr(exam_session, "run_submission", change_while_grading)
    response = student.post(SUBMIT, json={**claim, "code": CODE})
    assert response.status_code == expected
    assert db.get_student_submission(session, "Ada") is None
