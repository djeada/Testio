"""CLI generation and reports must leave their source files intact."""

import json

import pytest

from testio.apps.cli.main import main


def _suite(folder):
    folder.mkdir(exist_ok=True)
    config = folder / "config.json"
    program = folder / "alice.py"
    program.write_text("print('ok')")
    config.write_text(
        json.dumps(
            {
                "command": "python3",
                "path": program.name,
                "tests": [{"input": "", "output": "ok"}],
            }
        )
    )
    return config, program


def test_generate_noninteractive_requires_force_and_protects_program(tmp_path):
    config, program = _suite(tmp_path)
    contents = config.read_bytes()
    assert main(["generate", str(config), "-n"]) == 1
    assert config.read_bytes() == contents
    assert main(["generate", str(config), "-n", "--force"]) == 0
    assert config.read_bytes() != contents
    source = program.read_bytes()
    assert main(["generate", str(program), "-n", "--force", "-p", program.name]) == 1
    assert program.read_bytes() == source


@pytest.mark.parametrize("command", ["run", "batch"])
@pytest.mark.parametrize("alias", ["config", "symlink", "hardlink"])
def test_report_cannot_replace_input(tmp_path, capsys, command, alias):
    config, program = _suite(tmp_path)
    inputs = [config.read_bytes(), program.read_bytes()]
    output = tmp_path / "report.json"
    if alias == "config":
        output = config
    elif alias == "symlink":
        output.symlink_to(program)
    else:
        output.hardlink_to(program)
    args = [command, str(config), "-o", str(output)]
    if command == "batch":
        args.append(str(program))
    assert main(args) == 1
    assert "overwrite input" in capsys.readouterr().err
    assert [config.read_bytes(), program.read_bytes()] == inputs


@pytest.mark.parametrize("command", ["run", "batch"])
def test_missing_report_parent_stops_before_tests(
    tmp_path, capsys, monkeypatch, command
):
    config, program = _suite(tmp_path / "suite")
    output = tmp_path / "missing" / "report.json"

    def unexpected_executor(*args, **kwargs):
        pytest.fail("Report destination must be checked before any tests run.")

    monkeypatch.setattr(
        f"testio.apps.cli.commands.{command}.ProcessPoolExecutor", unexpected_executor
    )
    args = [command, str(config), "-f", "json", "-o", str(output)]
    if command == "batch":
        args.append(str(program))
    assert main(args) == 1
    captured = capsys.readouterr()
    assert str(output.parent) in captured.err
    assert len(captured.err.strip().splitlines()) == 1
    assert not output.parent.exists()


@pytest.mark.parametrize("command", ["run", "batch"])
@pytest.mark.parametrize("bare_name", [True, False])
def test_report_existing_parent_works(tmp_path, monkeypatch, command, bare_name):
    config, program = _suite(tmp_path / "suite")
    monkeypatch.chdir(tmp_path)
    if bare_name:
        output = tmp_path / "report.json"
        output_arg = output.name
    else:
        output = tmp_path / "reports" / "report.json"
        output.parent.mkdir()
        output_arg = str(output)
    args = [command, str(config), "-f", "json", "-o", output_arg]
    if command == "batch":
        args.append(str(program))
    assert main(args) == 0
    assert json.loads(output.read_text())


def test_export_still_creates_output_folder(tmp_path):
    config, _ = _suite(tmp_path / "suite")
    output = tmp_path / "new-folder"
    assert main(["export", str(config), "-f", "md", "-o", str(output)]) == 0
    assert (output / "config.md").is_file()


def test_export_detects_collisions_before_writing(tmp_path, capsys):
    first, _ = _suite(tmp_path / "first")
    second, _ = _suite(tmp_path / "second")
    output = tmp_path / "config.html"
    output.write_text("existing report")
    assert main(["export", str(first), str(second), "-o", str(tmp_path)]) == 1
    assert "Multiple outputs" in capsys.readouterr().err
    assert output.read_text() == "existing report"


def test_batch_counts_each_program_once_and_omits_configuration(tmp_path):
    config, program = _suite(tmp_path / "submissions")
    report = tmp_path / "grades.json"
    args = ["batch", str(config), str(program.parent), str(program), "-f", "json", "-q"]
    assert main([*args, "-o", str(report)]) == 0
    grades = json.loads(report.read_text())
    assert grades["summary"]["total_students"] == 1
    assert grades["results"][0]["student_name"] == "alice"
    assert grades["results"][0]["score"] == 100


def test_run_skips_its_own_suite_when_grading_a_directory(tmp_path):
    config, _ = _suite(tmp_path)
    suite = json.loads(config.read_text())
    suite["path"] = "."
    config.write_text(json.dumps(suite))
    (tmp_path / "alias.json").hardlink_to(config)
    assert main(["run", str(config), "-q"]) == 0


def test_run_skips_hidden_files_when_grading_a_directory(tmp_path, capsys):
    config, program = _suite(tmp_path)
    submissions = tmp_path / "submissions"
    submissions.mkdir()
    program.rename(submissions / program.name)
    (submissions / ".gitkeep").touch()
    suite = json.loads(config.read_text())
    suite["path"] = submissions.name
    config.write_text(json.dumps(suite))
    assert main(["run", str(config)]) == 0
    assert ".gitkeep" not in capsys.readouterr().out


def test_run_grades_a_hidden_file_named_in_the_suite(tmp_path, capsys):
    config, program = _suite(tmp_path)
    hidden = program.rename(tmp_path / ".alice.py")
    suite = json.loads(config.read_text())
    suite["path"] = hidden.name
    config.write_text(json.dumps(suite))
    assert main(["run", str(config)]) == 0
    assert hidden.name in capsys.readouterr().out
