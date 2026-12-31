"""Local suites can judge answers without grading a broken checker."""

import csv
import json
from io import StringIO
from pathlib import Path

import pytest
from fastapi import HTTPException

from testio.apps.cli.main import main
from testio.apps.cli.result_renderer import ResultRenderer
from testio.apps.cli.string_consts import COLOR_CODES
from testio.apps.server.uploads import parse_config_or_400
from testio.core.config_parser.parsers import ConfigNotParsable, ConfigParser
from testio.core.execution.data import ComparisonOutputData, ComparisonResult


@pytest.fixture
def suite(tmp_path, monkeypatch):
    folder = tmp_path / "week 1"
    submissions = folder / "submissions"
    submissions.mkdir(parents=True)
    # Run from the student directory, which even has a file of the same name.
    monkeypatch.chdir(submissions)
    (submissions / "check.py").write_text("print('2 3')")
    (submissions / "other.py").write_text("print('1 4')")
    (submissions / "wrong.py").write_text("print('2 4')")
    checker = folder / "check.py"
    checker.write_text("""import json, sys
from pathlib import Path
source, reference, answer = (Path(p).read_text() for p in sys.argv[1:])
assert source == "5\\n\\n" and reference == "2 3"
ok = sum(map(int, answer.split())) == int(source)
print(json.dumps({"credit": float(ok), "message": "OK" if ok else "Wrong sum"}))
""")
    config = folder / "suite.json"
    config.write_text(
        json.dumps(
            {
                "command": "python3",
                "checker": "python3 check.py",
                "path": "submissions",
                "tests": [{"input": [5, ""], "output": "2 3", "weight": 4}],
            }
        )
    )
    return config, checker


def configure(config, **updates):
    config.write_text(json.dumps({**json.loads(config.read_text()), **updates}))


@pytest.mark.parametrize("command", ["run", "batch"])
def test_checker_decides_each_answer(suite, capsys, command):
    config, _ = suite
    batch = command == "batch"
    args = [command, str(config), "-f", "json", "-q"]
    assert main(args + (["."] if batch else [])) == (0 if batch else 1)
    report = json.loads(capsys.readouterr().out)
    results = report["results"]
    assert [r["score"] for r in results] == [100, 100, 0]
    cases = [r["test_results" if batch else "tests"][0] for r in results]
    assert [t["credit"] for t in cases] == [1, 1, 0]
    assert all(isinstance(t["credit"], int) for t in cases)
    assert [t["message"] for t in cases] == ["OK", "OK", "Wrong sum"]
    assert cases[-1]["error"] == ""
    if batch:
        assert report["summary"]["pass_rate"] == pytest.approx(200 / 3)
    else:
        assert report["summary"]["passed"] == 2


def test_validate_checks_suite_file_without_running_it(suite, capsys):
    config, checker = suite
    marker = config.parent / "ran"
    checker.write_text(f"from pathlib import Path\nPath({str(marker)!r}).touch()")
    assert main(["validate", str(config)]) == 0
    assert ConfigParser().validate(config)
    assert not marker.exists()
    capsys.readouterr()
    checker.unlink()
    original = config.read_bytes()
    assert main(["validate", "--fix", str(config)]) == 1
    assert "check.py" in capsys.readouterr().out
    assert config.read_bytes() == original


@pytest.mark.parametrize(
    "command", ["./check.py", "python3 submissions", "python3 linkdir/check.py", None]
)
def test_checker_preflight(suite, command):
    config, checker = suite
    (checker.parent / "linkdir").symlink_to(Path.cwd(), target_is_directory=True)
    configure(config, checker=command)
    assert ConfigParser().validate(config) == (command is None)
    assert main(["validate", str(config)]) == int(command is not None)


def test_student_and_server_cannot_run_suite_checkers(suite, capsys):
    config, _ = suite
    for args in (["test", "other.py"], ["practice"]):
        assert main(["student", *args, str(config)]) == 1
        assert "checker" in capsys.readouterr().err
    with pytest.raises(ConfigNotParsable, match="checker"):
        ConfigParser().parse_from_path(config, allow_checker=False)
    with pytest.raises(HTTPException) as exc:
        parse_config_or_400(json.loads(config.read_text()))
    assert exc.value.status_code == 400 and "checker" in exc.value.detail


def test_direct_checker_target_is_skipped(suite, capsys):
    config, checker = suite
    configure(config, path=checker.name)
    assert main(["run", str(config)]) == 1
    assert "No files to test" in capsys.readouterr().err


@pytest.mark.parametrize("command", ["run", "batch"])
def test_checker_is_neither_a_submission_nor_a_report(suite, capsys, command):
    config, checker = suite
    alias = Path("alias.py")
    alias.hardlink_to(checker)
    original = checker.read_bytes()
    args = [command, str(config), "-q", "-f", "json"]
    if command == "batch":
        args.append(".")
    assert main([*args, "-o", str(alias)]) == 1
    assert "overwrite input" in capsys.readouterr().err
    assert checker.read_bytes() == original
    main(args)
    assert len(json.loads(capsys.readouterr().out)["results"]) == 3


def test_successful_run_with_quoted_local_executable(suite):
    config, checker = suite
    checker = checker.rename(config.parent / "check sum")
    checker.write_text("#!/usr/bin/env python3\n" + checker.read_text())
    checker.chmod(0o700)
    configure(config, checker="'./check sum'", path="submissions/other.py")
    assert main(["validate", str(config)]) == 0
    assert main(["run", str(config)]) == 0


@pytest.mark.parametrize(
    "command,reason",
    [
        ("run", "bad reference"),
        ("batch", "bad reference"),
        ("run", "could not run checker"),
        ("batch", "invalid JSON"),
        ("run", "UTF-8"),
        ("batch", "credit must be"),
    ],
)
def test_checker_failure_withholds_the_whole_report(suite, capsys, command, reason):
    config, checker = suite
    if reason == "could not run checker":
        checker.write_text("#!/nonexistent/testio-interpreter\n")
        checker.chmod(0o700)
        configure(config, checker="./check.py", path="submissions/wrong.py")
    else:
        failure = {
            "bad reference": """print('{"credit":1}'); sys.exit('bad reference')""",
            "invalid JSON": "print('not JSON')",
            "UTF-8": r"""sys.stdout.buffer.write(b'{"credit":1,"message":"\xff"}')""",
            "credit must be": """print('{"credit":-1e-500}')""",
        }[reason]
        checker.write_text(f"""import sys
from pathlib import Path
if '2 4' in Path(sys.argv[3]).read_text():
    {failure}
else:
    print('{{"credit": 1}}')
""")
    report = config.parent / "grades.json"
    report.write_text("previous report")
    args = [command, str(config), "-f", "json", "-o", str(report), "-q"]
    assert main(args + (["."] if command == "batch" else [])) == 3
    output = capsys.readouterr()
    assert output.out == ""
    assert (
        "checker" in output.err
        and "No grades issued" in output.err
        and reason in output.err
    )
    assert "wrong.py" in output.err and "test 1" in output.err
    assert report.read_text() == "previous report"


def test_checker_uses_student_limits_and_filtered_environment(suite, monkeypatch):
    pytest.importorskip("resource")
    config, checker = suite
    configure(config, path="submissions/other.py")

    monkeypatch.setenv("TESTIO_SANDBOX_CPU_SECS", "4")
    monkeypatch.setenv("TESTIO_PRIVATE_MARKER", "hidden")
    common = """import os, resource, sys
from pathlib import Path
assert 'TESTIO_PRIVATE_MARKER' not in os.environ
limits = [resource.getrlimit(r) for r in (resource.RLIMIT_CPU, resource.RLIMIT_FSIZE,
                                         resource.RLIMIT_CORE, resource.RLIMIT_AS)]
assert limits[0] == (4, 9)
"""
    Path("other.py").write_text(common + "print(limits)")
    checker.write_text(common + """assert Path(sys.argv[3]).read_text() == str(limits)
print('{"credit":1}')
""")
    assert main(["run", str(config)]) == 0


@pytest.mark.parametrize(
    "command,source,reason",
    [
        ("batch", "raise SystemExit(1)", "status 1"),
        ("run", "import time; time.sleep(10)", "TIMEOUT"),
        ("run", "not valid python", "Compilation failed"),
        ("run", "print('x' * 4096)", "Output limit"),
    ],
)
def test_student_failure_never_invokes_checker(
    suite, capsys, monkeypatch, command, source, reason
):
    config, checker = suite
    checker.write_text("raise SystemExit(2)")
    monkeypatch.setenv("TESTIO_MAX_OUTPUT_KB", "1")
    Path("check.py").write_text(source)
    configure(
        config,
        path="submissions/check.py",
        tests=[{"input": "", "output": "", "timeout": 0.5}],
    )
    if reason == "Compilation failed":
        configure(config, compile_command="python3 -m py_compile {source}")
    batch = command == "batch"
    args = [command, str(config)] + (["check.py"] if batch else [])
    assert main([*args, "-q", "-f", "json"]) == (0 if batch else 1)
    result = json.loads(capsys.readouterr().out)["results"][0]
    case = result["test_results" if batch else "tests"][0]
    assert result["score"] == 0 and "credit" not in case
    if reason == "TIMEOUT":
        assert case["result_name"] == "TIMEOUT"
    else:
        assert (
            case.get("result_type") or case["result"]
        ) == "ComparisonResult.EXECUTION_ERROR"
        assert reason in case["error"]


@pytest.mark.parametrize("command", ["run", "batch"])
def test_checker_fraction_is_neither_a_match_nor_zero(suite, capsys, command):
    config, checker = suite
    checker.write_text(
        """print('{"credit": 0.625, "message": "接近"}')""", encoding="utf-8"
    )
    args = [command, str(config), "-f", "json"]
    batch = command == "batch"
    assert main(args + (["check.py"] if batch else [])) == (0 if batch else 1)
    report = json.loads(capsys.readouterr().out)
    first = report["results"][0]
    case = first["test_results" if batch else "tests"][0]
    assert case["credit"] == 0.625 and case["message"] == "接近"
    assert first["passed_tests"] == 0
    assert first["earned_points"] == 2.5 and first["score"] == 62.5
    if batch:
        assert report["summary"]["pass_rate"] == 100
    else:
        assert case["result_name"] == "PARTIAL"


def one_point_suite(suite, credits):
    config, checker = suite
    configure(config, tests=[{"input": "", "output": "2 3"}])
    checker.write_text("""import json, sys
from pathlib import Path
print(json.dumps({"credit": float(Path(sys.argv[3]).read_text())}))
""")
    for name, credit in zip(["check.py", "other.py", "wrong.py"], credits):
        Path(name).write_text(f"print({credit})")
    return config


@pytest.mark.parametrize("fmt", ["text", "csv", "html"])
def test_batch_shows_points_for_one_point_tests_with_partial_credit(suite, capsys, fmt):
    config = one_point_suite(suite, [0.6667, 0.5, 0.0004])
    args = ["batch", str(config), ".", "-q", "-f", fmt]
    assert main(args) == 0
    text = capsys.readouterr().out
    if fmt == "csv":
        rows = list(csv.DictReader(StringIO(text)))
        assert [r["Score (%)"] for r in rows] == ["66.67", "50.00", "0.04"]
        assert [r["Earned Points"] for r in rows] == ["0.6667", "0.5", "0.0004"]
        assert all(r["Total Points"] == "1" for r in rows)
    else:
        assert "Points" in text and "0.0004/1" in text
        assert text.count("66.67%") == text.count("0.04%") == 2
    configure(config, checker=None)
    assert main(args) == 0
    assert "Points" not in capsys.readouterr().out


@pytest.mark.parametrize(
    "options", [["--report"], ["-o", "saved.json"], ["-f", "junitxml"], ["-f", "tap"]]
)
def test_partial_credit_in_run_reports(suite, capsys, monkeypatch, options):
    config, checker = suite
    configure(config, path="submissions/other.py")
    checker.write_text("""print('{"credit": 0.625}')""")
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv("FORCE_COLOR", "1")
    assert main(["run", str(config), *options]) == 1
    text = capsys.readouterr().out
    if "junitxml" in options:
        assert '<failure message="PARTIAL">' in text
    elif "tap" in options:
        assert "not ok 1" in text
    else:
        assert (
            COLOR_CODES.WARNING in text and "#1 (2.5/4 points) Partial credit" in text
        )
        assert (
            "Input: \n5" in text
            and "Expected output: \n2 3" in text
            and "Result: \n1 4" in text
        )
        (report,) = Path.cwd().glob("*.json")
        assert json.loads(report.read_text())["earned_points"] == 2.5


def test_partial_without_credit_does_not_print_none(capsys):
    ResultRenderer().render(
        ComparisonOutputData(result=ComparisonResult.PARTIAL), 1, show_points=True
    )
    output = capsys.readouterr().out
    assert "Partial credit" in output and "None" not in output


def test_fractional_summaries_across_files(suite, capsys):
    config = one_point_suite(suite, [0.1, 0.2, 0])
    assert main(["run", str(config)]) == 1
    text = capsys.readouterr().out
    assert "0.1/1 points" in text and "0.3/3 points (10.00%)" in text
    config = one_point_suite(suite, [0.001, 0.002, 0.003])
    assert main(["batch", str(config), ".", "-q", "-f", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["summary"]["average_score"] == 0.2


@pytest.mark.parametrize("command", ["run", "batch"])
def test_omitted_checker_keeps_exact_comparison(suite, capsys, command):
    config, _ = suite
    data = json.loads(config.read_text())
    del data["checker"]
    config.write_text(json.dumps(data))
    batch = command == "batch"
    args = [command, str(config), "-q", "-f", "json"]
    assert main(args + (["."] if batch else [])) == (0 if batch else 1)
    results = json.loads(capsys.readouterr().out)["results"]
    assert [r["score"] for r in results] == [100, 0, 0]
    for result in results:
        case = result["test_results" if batch else "tests"][0]
        assert "credit" not in case and "message" not in case


@pytest.mark.parametrize("command", ["run", "batch"])
def test_isolation_rejects_checker_before_execution(
    suite, monkeypatch, capsys, command
):
    from testio.core.execution.data import ExecutionManagerFactory

    config, _ = suite
    monkeypatch.setenv("TESTIO_ISOLATION", "bubblewrap")

    def unexpected_submission(*args, **kwargs):
        pytest.fail("Submission prepared before rejecting the checker")

    method = "build_for_file" if command == "batch" else "from_test_suite_config_local"
    monkeypatch.setattr(ExecutionManagerFactory, method, unexpected_submission)
    args = [command, str(config)] + (["."] if command == "batch" else [])
    assert main(args) == 1
    captured = capsys.readouterr()
    assert "checkers are unsupported with TESTIO_ISOLATION=bubblewrap" in (
        captured.out + captured.err
    )
