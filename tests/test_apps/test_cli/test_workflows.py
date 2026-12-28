"""End-to-end CLI workflows: scaffold, generate, grade, export, report."""

import json
import os
import re
import shlex
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from testio.apps.cli.commands.generate import generate_template
from testio.apps.cli.main import main
from testio.core.config_parser.parsers import validate_config_data

LANGUAGES = ["python", "c", "cpp", "java", "nodejs", "ruby", "go", "rust"]
TOOLCHAIN = {
    "python": "python3",
    "c": "gcc",
    "cpp": "g++",
    "java": "java",
    "nodejs": "node",
    "ruby": "ruby",
    "go": "go",
    "rust": "rustc",
}


@pytest.fixture
def in_tmp(tmp_path):
    cwd = os.getcwd()
    os.chdir(tmp_path)
    try:
        yield tmp_path
    finally:
        os.chdir(cwd)


def test_assignment_hints_quote_paths_with_spaces(in_tmp, capsys):
    assignment = Path("Week 1")
    config = str(assignment / "config.json")

    assert main(["init", str(assignment)]) == 0
    batch = capsys.readouterr().out.split("4. Run: ")[1].splitlines()[0]
    assert shlex.split(batch) == [
        "testio",
        "batch",
        config,
        str(assignment / "submissions"),
    ]

    assert main(["student", "practice", config]) == 0
    practice = capsys.readouterr().out.split("To test your solution, use:\n")[1]
    command = practice.splitlines()[0].strip()
    assert shlex.split(command) == ["testio", "student", "test", "<your_file>", config]


@pytest.mark.parametrize("language", LANGUAGES)
def test_generated_templates_are_valid(language):
    assert validate_config_data(generate_template(language, "prog")) == []


@pytest.mark.parametrize(
    ("limit", "expected"), [("0.25", 0.25), ("2.75", 2.75), ("10", 10), ("300", 10)]
)
def test_init_respects_maximum_timeout(in_tmp, monkeypatch, limit, expected):
    monkeypatch.setenv("TESTIO_MAX_TEST_TIMEOUT", limit)
    assert main(["init", "hw"]) == 0
    config = json.loads((in_tmp / "hw" / "config.json").read_text())
    assert [test["timeout"] for test in config["tests"]] == [expected, expected]
    assert validate_config_data(config) == []


@pytest.mark.parametrize("language", LANGUAGES)
def test_init_scaffold_solution_passes(in_tmp, language):
    """`testio init --with-solution` must produce a suite its own solution passes."""
    if shutil.which(TOOLCHAIN[language]) is None:
        pytest.skip(f"{TOOLCHAIN[language]} not installed")

    assert (
        main(["init", "hw", "-t", "homework", "-l", language, "--with-solution"]) == 0
    )
    config_path = in_tmp / "hw" / "config.json"
    config = json.loads(config_path.read_text())
    assert validate_config_data(config) == []

    config["path"] = "solution/"
    config_path.write_text(json.dumps(config))
    os.chdir(in_tmp / "hw")
    assert main(["run", "config.json", "-q"]) == 0


@pytest.mark.parametrize("language", LANGUAGES)
def test_init_readme_self_check_command_passes(in_tmp, capsys, language):
    """The README's command must test a solution in the assignment root."""
    if shutil.which(TOOLCHAIN[language]) is None:
        pytest.skip(f"{TOOLCHAIN[language]} not installed")

    assert main(["init", "hw", "-l", language, "--with-solution"]) == 0
    assignment = in_tmp / "hw"
    solution = next((assignment / "solution").iterdir())
    shutil.copy(solution, assignment)

    readme = (assignment / "README.md").read_text()
    (command,) = re.findall(r"```bash\n(.+)\n```", readme)
    assert command == f"testio student test {solution.name} config.json"

    os.chdir(assignment)
    capsys.readouterr()
    assert main(shlex.split(command)[1:]) == 0
    assert "Passed: 2/2" in capsys.readouterr().out
    assert json.loads(Path("config.json").read_text())["path"] == "submissions/"
    assert list(Path("submissions").iterdir()) == []


def test_go_student_template_compiles(in_tmp):
    """A new Go assignment must not have unused imports in its student template."""
    if shutil.which("go") is None:
        pytest.skip("go not installed")

    assert main(["init", "hw", "-l", "go"]) == 0
    result = subprocess.run(
        [
            "go",
            "build",
            "-o",
            str(in_tmp / "student"),
            str(in_tmp / "hw" / "template.go"),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr


def _suite(tmp_path, tests, program="print(input())"):
    (tmp_path / "prog.py").write_text(program)
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps({"command": "python3", "path": "prog.py", "tests": tests})
    )
    return config


def test_run_json_report(tmp_path, capsys):
    config = _suite(
        tmp_path,
        [{"input": ["a"], "output": ["a"]}, {"input": ["b"], "output": ["x"]}],
    )
    assert main(["run", str(config), "-f", "json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["summary"]["passed"] == 1
    assert report["summary"]["failed"] == 1


def test_run_junit_and_tap_reports(tmp_path):
    config = _suite(tmp_path, [{"input": ["a"], "output": ["a"]}])
    junit = tmp_path / "out.xml"
    tap = tmp_path / "out.tap"
    assert main(["run", str(config), "-f", "junitxml", "-o", str(junit)]) == 0
    assert main(["run", str(config), "-f", "tap", "-o", str(tap)]) == 0
    ET.parse(junit)  # well-formed
    assert tap.read_text().startswith("TAP version 13")


def test_junit_report_escapes_xml_invalid_characters(tmp_path):
    config = _suite(
        tmp_path,
        [{"input": [], "output": ["expected\x00 <text> & é"]}],
        "print('\\x1b[31mactual & é')",
    )
    report = tmp_path / "out.xml"
    assert main(["run", str(config), "-f", "junitxml", "-o", str(report)]) == 1
    failure = ET.parse(report).find(".//failure")
    assert failure is not None
    assert "expected\\x00 <text> & é" in failure.text
    assert "\\x1b[31mactual & é" in failure.text


def test_tap_diagnostics_preserve_quoted_output(tmp_path):
    expected = 'He said "don\'t"'
    actual = 'It\'s "different"\n\x1b[31m\x85🙂'
    error = 'Warning: "can\'t"'
    config = _suite(
        tmp_path,
        [{"input": [], "output": expected}],
        f"import sys; print({actual!r}); sys.stderr.write({error!r})",
    )
    report = tmp_path / "out.tap"
    assert main(["run", str(config), "-f", "tap", "-o", str(report)]) == 1
    block = report.read_text().split("  ---\n", 1)[1].split("\n  ...", 1)[0]
    diagnostics = dict(
        (key.strip(), json.loads(value))
        for key, value in (line.split(":", 1) for line in block.splitlines())
    )
    assert diagnostics == {"expected": expected, "got": actual, "error": error}


def test_console_output_has_no_ansi_when_not_a_tty(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    config = _suite(tmp_path, [{"input": ["a"], "output": ["b"]}])
    main(["run", str(config)])
    assert "\033[" not in capsys.readouterr().out


@pytest.mark.parametrize("report_format", ["json", "csv"])
@pytest.mark.parametrize("quiet", [False, True])
def test_batch_report_stdout_contains_only_report(
    tmp_path, capsys, report_format, quiet
):
    subs = tmp_path / "subs"
    subs.mkdir()
    (subs / "alice.py").write_text("print(input())")
    config = _suite(tmp_path, [{"input": ["hi"], "output": ["hi"]}])
    args = ["batch", str(config), str(subs), "-f", report_format, "-p", "1"]
    if quiet:
        args.append("-q")

    assert main(args) == 0
    captured = capsys.readouterr()
    if report_format == "json":
        report = json.loads(captured.out)
        assert report["summary"]["total_students"] == 1
        assert report["results"][0]["student_name"] == "alice"
        assert report["results"][0]["score"] == 100.0
    else:
        lines = captured.out.splitlines()
        assert lines[0] == (
            "Student Name,File Path,Score (%),Passed Tests,Failed Tests,Total Tests"
        )
        assert lines[1].startswith("alice,")
        assert lines[1].endswith(",100.0,1,0,1")

    messages = ("Found 1 submissions to test.", "Running tests...")
    for message in messages:
        assert message not in captured.out
        assert (message in captured.err) is not quiet


def test_batch_grades_and_escapes_html(tmp_path):
    subs = tmp_path / "subs"
    subs.mkdir()
    (subs / "good.py").write_text("print(input())")
    (subs / "<img src=x onerror=alert(1)>.py").write_text("print('nope')")
    config = _suite(tmp_path, [{"input": ["hi"], "output": ["hi"]}])
    report = tmp_path / "report.html"

    assert (
        main(["batch", str(config), str(subs), "-f", "html", "-o", str(report), "-q"])
        == 0
    )

    html = report.read_text()
    assert "<img src=x" not in html
    assert "&lt;img src=x onerror=alert(1)&gt;" in html


def test_batch_compiles_c_submissions(tmp_path):
    if shutil.which("gcc") is None:
        pytest.skip("gcc not installed")
    subs = tmp_path / "subs"
    subs.mkdir()
    (subs / "ok.c").write_text('#include <stdio.h>\nint main(){puts("hi");}\n')
    (subs / "broken.c").write_text("int main( {\n")
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {
                "compile_command": "gcc {source} -o {output}",
                "path": "subs",
                "tests": [{"input": [], "output": ["hi"]}],
            }
        )
    )
    out = tmp_path / "grades.json"
    assert (
        main(["batch", str(config), str(subs), "-f", "json", "-o", str(out), "-q"]) == 0
    )
    scores = {
        r["student_name"]: r["score"] for r in json.loads(out.read_text())["results"]
    }
    assert scores == {"ok": 100.0, "broken": 0.0}


def test_export_escapes_html_and_can_hide_inputs(tmp_path):
    config = _suite(tmp_path, [{"input": ["a < b && c > d"], "output": ["<b>"]}])
    out = tmp_path / "out"

    assert (
        main(
            ["export", str(config), "-f", "html", "-o", str(out), "--include-solutions"]
        )
        == 0
    )
    html = (out / "config.html").read_text()
    assert "a &lt; b &amp;&amp; c &gt; d" in html
    assert "&lt;b&gt;" in html

    assert (
        main(["export", str(config), "-f", "md", "-o", str(out), "--no-include-inputs"])
        == 0
    )
    assert "a < b" not in (out / "config.md").read_text()


def test_export_pdf_without_backend_fails_loudly(tmp_path, capsys):
    try:
        import weasyprint  # noqa: F401

        pytest.skip("weasyprint installed")
    except ImportError:
        pass
    try:
        import pdfkit  # noqa: F401

        pytest.skip("pdfkit installed")
    except ImportError:
        pass
    config = _suite(tmp_path, [{"input": [], "output": []}])
    assert main(["export", str(config), "-f", "pdf", "-o", str(tmp_path / "o")]) == 1
    assert (tmp_path / "o" / "config.html").exists()
    captured = capsys.readouterr()
    for hint in (captured.out, captured.err):
        assert "testio[pdf] @ git+https://github.com/djeada/Testio.git" in hint


def test_validate_rejects_non_object_config(tmp_path):
    config = tmp_path / "config.json"
    config.write_text("[1, 2]")
    assert main(["validate", str(config)]) == 1


def test_validate_accepts_schema_default_timeout(tmp_path):
    config = _suite(tmp_path, [{"input": ["a"], "output": ["a"]}])
    assert main(["validate", str(config)]) == 0


def test_generate_non_interactive_writes_valid_config(tmp_path):
    out = tmp_path / "gen.json"
    assert main(["generate", str(out), "-t", "c", "-n"]) == 0
    assert validate_config_data(json.loads(Path(out).read_text())) == []
