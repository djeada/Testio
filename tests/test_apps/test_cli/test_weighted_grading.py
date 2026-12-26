"""Weighted points coexist with test counts, CI exit codes and old suites."""

import csv
import json
from io import StringIO

import pytest

from testio.apps.cli.main import main


@pytest.fixture
def assignment(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    submissions = tmp_path / "submissions"
    submissions.mkdir()
    (submissions / "echo.py").write_text("print(input())")
    (submissions / "correct.py").write_text("print(input().upper())")
    suite = {
        "command": "python3",
        "path": "submissions",
        "tests": [
            {"input": "A", "output": "A", "weight": 3},
            {"input": "b", "output": "B"},
        ],
    }
    config = tmp_path / "suite.json"
    config.write_text(json.dumps(suite))
    return str(config)


def test_run_separates_score_from_pass_rate_across_files(assignment, capsys):
    assert main(["run", assignment, "-f", "json"]) == 1
    report = json.loads(capsys.readouterr().out)
    summary = report["summary"]
    assert summary["passed"] == 3
    assert summary["failed"] == 1
    assert summary["pass_rate"] == 75
    assert summary["earned_points"] == 7
    assert summary["total_points"] == 8
    assert summary["score"] == 87.5
    correct, echo = report["results"]
    assert correct["score"] == 100
    assert echo["score"] == 75
    assert echo["pass_rate"] == 50
    assert [t.get("weight", 1) for t in echo["tests"]] == [3, 1]


def test_run_console_and_saved_report(assignment, capsys, tmp_path):
    report = tmp_path / "report.json"
    assert main(["run", assignment, "-o", str(report)]) == 1
    output = capsys.readouterr().out
    assert "3/4 points (75.00%)" in output
    assert "7/8 points (87.50%)" in output
    assert "#1 (3/3 points) Test passed!" in output
    assert "#2 (0/1 point) Test failed" in output
    assert json.loads(report.read_text())["score"] == 87.5


def test_batch_uses_points_for_grades_and_passing_threshold(assignment, capsys):
    assert main(["batch", assignment, "submissions", "-q", "-f", "json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["summary"]["average_score"] == 87.5
    assert report["summary"]["pass_rate"] == 100
    _, echo = report["results"]
    assert echo["passed_tests"] == echo["failed_tests"] == 1
    assert echo["earned_points"] == 3
    assert echo["total_points"] == 4
    assert echo["score"] == 75
    assert echo["test_results"][0]["weight"] == 3


@pytest.mark.parametrize("fmt", ["csv", "html", "text"])
def test_batch_reports_points_alongside_test_counts(assignment, capsys, fmt):
    assert main(["batch", assignment, "submissions/echo.py", "-q", "-f", fmt]) == 0
    output = capsys.readouterr().out
    if fmt == "csv":
        row = next(csv.DictReader(StringIO(output)))
        assert row["Earned Points"] == "3"
        assert row["Total Points"] == "4"
        assert row["Passed Tests"] == "1"
        assert float(row["Score (%)"]) == 75
    else:
        assert "3/4" in output
        assert "75.00%" in output


def test_student_can_see_points_before_and_after_testing(assignment, capsys):
    assert main(["student", "practice", assignment]) == 0
    practice = capsys.readouterr().out
    assert "Total points: 4" in practice
    assert "3 points" in practice and "1 point" in practice

    assert main(["student", "test", "submissions/echo.py", assignment]) == 1
    output = capsys.readouterr().out
    assert "Score: 75.00%" in output
    assert "Points: 3/4" in output
    assert "Passed: 1/2" in output
    assert "PASS (3/3 points)" in output and "FAIL (0/1 point)" in output


def test_default_weights_keep_original_csv_columns_and_console(tmp_path, capsys):
    program = tmp_path / "answer.py"
    program.write_text("print('ok')")
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {
                "command": "python3",
                "path": program.name,
                "tests": [
                    {"input": "", "output": "ok"},
                    {"input": "", "output": "ok", "weight": 1},
                ],
            }
        )
    )
    assert main(["run", str(config)]) == 0
    assert "points" not in capsys.readouterr().out
    assert main(["batch", str(config), str(program), "-f", "csv", "-q"]) == 0
    header = next(csv.reader(StringIO(capsys.readouterr().out)))
    assert header == [
        "Student Name",
        "File Path",
        "Score (%)",
        "Passed Tests",
        "Failed Tests",
        "Total Tests",
    ]


def test_failing_one_point_still_fails_student_check(tmp_path, capsys):
    program = tmp_path / "answer.py"
    program.write_text("print('ok')")
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {
                "command": "python3",
                "path": program.name,
                "tests": [
                    {"input": "", "output": "ok", "weight": 10000},
                    {"input": "", "output": "missing"},
                ],
            }
        )
    )
    assert main(["student", "test", str(program), str(config)]) == 1
    output = capsys.readouterr().out
    assert "Score: 99.99%" in output
    assert "Points: 10000/10001" in output


def test_ci_still_fails_if_the_score_rounds_to_100(tmp_path, capsys):
    (tmp_path / "answer.py").write_text("print('ok')")
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {
                "command": "python3",
                "path": "answer.py",
                "tests": [
                    {"input": "a", "output": "ok", "weight": 10000},
                    {"input": "b", "output": "ok", "weight": 10000},
                    {"input": "c", "output": "missing"},
                ],
            }
        )
    )
    for fmt in ("json", "junitxml", "tap"):
        assert main(["run", str(config), "-f", fmt]) == 1
        report = capsys.readouterr().out
        if fmt == "json":
            summary = json.loads(report)["summary"]
            assert summary["score"] == 100
            assert summary["earned_points"] == 20000
            assert summary["total_points"] == 20001
            assert summary["failed"] == 1
        elif fmt == "junitxml":
            assert 'tests="3" failures="1"' in report
        else:
            assert "1..3" in report and "not ok 3" in report
