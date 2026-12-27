"""Tests for the application mode separation (student vs teacher)."""

import re
import sys

sys.path.append(".")

import pytest
from fastapi.testclient import TestClient

from testio.apps.server.app.testio_server import _get_cors_settings, create_app
from testio.apps.server.settings import (
    get_app_database_path,
    get_config_database_path,
)


class TestApplicationModes:
    """Test class for application mode functionality."""

    @pytest.fixture
    def teacher_client(self, teacher_headers):
        """Create an authenticated test client for teacher mode."""
        app = create_app(mode="teacher")
        with TestClient(app, headers=teacher_headers) as client:
            yield client

    @pytest.fixture
    def student_client(self):
        """Create a test client for student mode."""
        app = create_app(mode="student")
        with TestClient(app) as client:
            yield client

    def test_teacher_mode_index_page(self, teacher_client):
        """Test that teacher mode renders the teacher home page."""
        response = teacher_client.get("/")
        assert response.status_code == 200
        # Teacher mode should have teacher-specific content
        assert "Teacher" in response.text
        assert (
            "Config Generator" in response.text
            or "Homework Mode" in response.text
            or "Examination Mode" in response.text
        )

    def test_student_mode_index_page(self, student_client):
        """Test that student mode renders the student home page."""
        response = student_client.get("/")
        assert response.status_code == 200
        # Student mode should have student-specific content
        assert "Student" in response.text
        assert "My Workspace" in response.text or "Start Coding" in response.text

    def test_teacher_mode_has_config_generator(self, teacher_client):
        """Test that teacher mode has access to config generator."""
        response = teacher_client.get("/config-generator")
        assert response.status_code == 200

    def test_student_mode_no_config_generator(self, student_client):
        """Test that student mode does not have access to config generator."""
        response = student_client.get("/config-generator")
        # Should return 404 as the route is not registered
        assert response.status_code == 404

    def test_teacher_mode_has_homework(self, teacher_client):
        """Test that teacher mode has access to homework mode."""
        response = teacher_client.get("/homework")
        assert response.status_code == 200

    def test_student_mode_no_homework(self, student_client):
        """Test that student mode does not have access to homework mode."""
        response = student_client.get("/homework")
        # Should return 404 as the route is not registered
        assert response.status_code == 404

    def test_teacher_mode_has_exam(self, teacher_client):
        """Test that teacher mode has access to exam mode."""
        response = teacher_client.get("/exam")
        assert response.status_code == 200

    def test_student_mode_no_exam(self, student_client):
        """Test that student mode does not have access to exam mode."""
        response = student_client.get("/exam")
        # Should return 404 as the route is not registered
        assert response.status_code == 404

    @pytest.mark.parametrize("client", ["student_client", "teacher_client"])
    @pytest.mark.parametrize(
        "tag, field_id, limit, help_id",
        [
            ("input", "student-name", 200, "student-name-help"),
            ("textarea", "problem-description", 10_000, "problem-desc-help"),
        ],
    )
    def test_student_page_field_limits(
        self, request, client, tag, field_id, limit, help_id
    ):
        response = request.getfixturevalue(client).get("/student")
        assert response.status_code == 200
        field = re.search(rf'<{tag}\b[^>]*\bid="{field_id}"[^>]*>', response.text)
        assert field
        assert f'maxlength="{limit}"' in field.group()
        assert f'aria-describedby="{help_id}"' in field.group()

        hints = re.findall(
            rf'<small\b[^>]*\bid="{help_id}"[^>]*>([^<]*)</small>', response.text
        )
        assert len(hints) == 1
        assert f"{limit:,} characters" in hints[0]

    def test_student_mode_has_execute_tests(self, student_client):
        """Test that student mode has access to execute tests API."""
        response = student_client.post(
            "/execute_tests", json={"script_text": "print('hello')"}
        )
        # Route exists; without a loaded test suite it reports 404 (not 500)
        assert response.status_code in [200, 404]

    def test_teacher_mode_menubar(self, teacher_client):
        """Test that teacher mode uses teacher menubar."""
        response = teacher_client.get("/")
        assert response.status_code == 200
        # Teacher menubar should show teacher badge
        assert "mode-badge teacher" in response.text or "Teacher" in response.text

    def test_student_mode_menubar(self, student_client):
        """Test that student mode uses student menubar."""
        response = student_client.get("/")
        assert response.status_code == 200
        # Student menubar should show student badge
        assert "mode-badge student" in response.text or "Student" in response.text

    def test_default_mode_is_teacher(self):
        """Test that default mode is teacher when not specified."""
        app = create_app()  # No mode specified
        assert app.state.mode == "teacher"

    def test_app_state_stores_mode(self):
        """Test that the mode is stored in app state."""
        teacher_app = create_app(mode="teacher")
        student_app = create_app(mode="student")

        assert teacher_app.state.mode == "teacher"
        assert student_app.state.mode == "student"


def test_cors_defaults_are_safe(monkeypatch):
    monkeypatch.delenv("TESTIO_ALLOW_ORIGINS", raising=False)

    allow_origins, allow_credentials = _get_cors_settings()

    assert allow_origins == []
    assert allow_credentials is False


def test_cors_settings_read_from_environment(monkeypatch):
    monkeypatch.setenv(
        "TESTIO_ALLOW_ORIGINS",
        "https://example.com, https://student.example.com",
    )

    allow_origins, allow_credentials = _get_cors_settings()

    assert allow_origins == [
        "https://example.com",
        "https://student.example.com",
    ]
    assert allow_credentials is True


def test_database_paths_default_safely(monkeypatch):
    monkeypatch.delenv("TESTIO_APP_DB_PATH", raising=False)
    monkeypatch.delenv("TESTIO_CONFIG_DB_PATH", raising=False)

    assert get_app_database_path() == "testio.db"
    assert get_config_database_path() == "test.db"


def test_database_paths_read_from_environment(monkeypatch):
    monkeypatch.setenv("TESTIO_APP_DB_PATH", "/tmp/app.sqlite")
    monkeypatch.setenv("TESTIO_CONFIG_DB_PATH", "/tmp/config.sqlite")

    assert get_app_database_path() == "/tmp/app.sqlite"
    assert get_config_database_path() == "/tmp/config.sqlite"
