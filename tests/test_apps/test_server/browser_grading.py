"""Opt-in Chromium regression test. See CONTRIBUTING.md for setup."""

import json
import os
import socket
import threading
import time

import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright


@pytest.fixture
def site(teacher_app, monkeypatch):
    # Use the per-test SQLite files and teacher key from conftest.py.
    monkeypatch.delenv("TESTIO_STUDENT_BASE_URL", raising=False)
    server = uvicorn.Server(uvicorn.Config(teacher_app, log_level="warning"))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                if not thread.is_alive() or time.monotonic() > deadline:
                    pytest.fail("Testio did not start")
                time.sleep(0.05)
            yield f"http://127.0.0.1:{sock.getsockname()[1]}"
        finally:
            server.should_exit = True
            thread.join(timeout=10)


@pytest.fixture
def browser():
    with sync_playwright() as playwright:
        chromium = playwright.chromium.launch(
            executable_path=os.getenv("TESTIO_CHROMIUM_PATH")
        )
        try:
            yield chromium
        finally:
            chromium.close()


@pytest.mark.parametrize("outcome", ["success", "server-error", "network-error"])
def test_practice_shortcut_waits_for_pending_request(site, browser, outcome):
    page = browser.new_page(base_url=site)
    page.route(
        "**/*",
        lambda route: (
            route.continue_()
            if route.request.url.startswith(f"{site}/")
            else route.abort()
        ),
    )
    page.add_init_script("""
        window.practiceCalls = 0;
        const fetchRequest = window.fetch;
        window.fetch = (url, options) => {
            if (url === '/execute_tests') window.practiceCalls++;
            return fetchRequest(url, options);
        };
        """)
    pending = []
    page.route("**/execute_tests", pending.append)
    page.route(
        "**/student_submission",
        lambda route: route.fulfill(
            json={
                "message": "Synthetic submission received",
                "submission_id": "practice-regression",
                "submitted_at": "2026-01-01T00:00:00Z",
            }
        ),
    )
    page.goto("/student")
    page.fill("#code-editor", "print('fixture')")
    page.fill("#student-name", "Test Student")
    page.fill("#problem-description", "Exercise fixture")

    run_button = page.locator("#test-code-btn")
    with page.expect_request("**/execute_tests"):
        run_button.click()
    expect(run_button).to_be_disabled()
    for shortcut in ("Control+Enter", "Meta+Enter"):
        page.locator("#code-editor").press(shortcut)
    assert page.evaluate("window.practiceCalls") == 1
    assert len(pending) == 1

    page.click("#submit-code-btn")
    expect(page.locator("#submission-status")).to_contain_text(
        "Synthetic submission received"
    )
    expect(run_button).to_be_disabled()

    success = {"total_tests": 1, "total_passed_tests": 1}
    if outcome == "success":
        pending[0].fulfill(json=success)
    elif outcome == "server-error":
        pending[0].fulfill(status=500, json={"detail": "Synthetic practice error"})
    else:
        pending[0].abort("failed")
    expect(run_button).to_be_enabled()

    with page.expect_request("**/execute_tests"):
        page.locator("#code-editor").press("Control+Enter")
    assert page.evaluate("window.practiceCalls") == 2
    pending[1].fulfill(json=success)
    expect(page.locator("#feedback-area")).to_contain_text("100%")
    expect(run_button).to_be_enabled()
    page.close()


def test_practice_page_explains_why_a_test_failed(site, browser):
    def result(result_name, output="", error=""):
        return {
            "expected_output": "ok",
            "output": output,
            "error": error,
            "result_name": result_name,
        }

    tests = [
        result("MATCH", output="ok"),
        result("MISMATCH", output="wrong"),
        result("EXECUTION_ERROR", "partial", "ValueError: <b>boom</b>"),
        result("TIMEOUT", error="Execution did not finish in time."),
    ]
    page = browser.new_page(base_url=site)
    page.route("https://cdnjs.cloudflare.com/**", lambda route: route.abort())
    page.route(
        "**/execute_tests",
        lambda route: route.fulfill(
            json={
                "total_tests": len(tests),
                "total_passed_tests": 1,
                "results": [{"tests": tests}],
            }
        ),
    )
    page.goto("/student")
    page.fill("#code-editor", "print('fixture')")
    page.click("#test-code-btn")

    results = page.locator("#feedback-area .test-result")
    expect(results.locator(".test-header")).to_contain_text(
        [
            "Test 1: Passed",
            "Test 2: Failed",
            "Test 3: Runtime error",
            "Test 4: Timed out",
        ]
    )
    for index in (0, 1):
        expect(results.nth(index)).not_to_contain_text("Error:")
    # The program's output stays visible and the error is shown as plain text.
    expect(results.nth(2).locator(".test-output")).to_have_text(
        ["ok", "partial", "ValueError: <b>boom</b>"]
    )
    expect(results.nth(2).locator("b")).to_have_count(0)
    expect(results.nth(3).locator(".test-output").last).to_have_text(
        "Execution did not finish in time."
    )
    page.close()


def test_download_grade_and_submit(site, browser, tmp_path):
    # Separate browser contexts ensure the student never sees the teacher cookie.
    page = browser.new_page(base_url=site)
    student = browser.new_page(viewport={"width": 320, "height": 720})
    errors = []
    for tab in (page, student):
        tab.on("pageerror", lambda exc: errors.append(exc))
        tab.set_default_timeout(10000)

    page.goto("/config-generator")
    page.fill("#api-key-input", os.environ["TESTIO_TEACHER_API_KEY"])
    page.click("#login-btn")
    page.fill("[name=input]", "  hi\n\nthere ")
    page.fill("[name=output]", "Data  3.14")
    page.select_option("[name=match]", "float_tolerance")
    page.fill("[name=tolerance]", "0.01")
    page.click(".duplicate")
    page.locator("[name=match]").last.select_option("ignore_whitespace")
    page.locator("[name=output]").last.fill("Data 3.141")
    page.click("#check-btn")
    expect(page.locator("#status")).to_contain_text("passed")

    # A download must reflect edits made since the last server check.
    page.locator("[name=timeout]").last.fill("2.5")
    with page.expect_download() as download:
        page.click("#download-btn")
    suite = tmp_path / "suite.json"
    download.value.save_as(suite)
    tests = json.loads(suite.read_text())["tests"]
    assert tests[0]["input"] == ["  hi", "", "there "]
    assert tests[1]["timeout"] == 2.5

    passing = tmp_path / "pass.py"
    passing.write_text("print('Data    3.141')")
    failing = tmp_path / "fail.py"
    failing.write_text("print('Data 9')")
    page.goto("/homework")
    page.set_input_files("#config-file", suite)
    page.set_input_files("#student-files", [passing, failing])
    page.click("#run-homework-btn")
    expect(page.locator("#avg-score")).to_have_text("50.00%")
    page.check("#review-only")
    with page.expect_download() as download:
        page.click("#export-csv-btn")
    report = download.value.path().read_text()
    assert "fail.py" in report and "pass.py" not in report

    page.goto("/exam")
    page.set_input_files("#config-file", suite)
    page.click("#start-exam-btn")
    page.wait_for_url("**/exam?session=*")
    student.goto(page.input_value("#student-url"))
    student.fill("#student-id-input", "student1")
    student.fill("#code-editor", passing.read_text())
    student.reload()
    expect(student.locator("#student-id-input")).to_have_value("student1")
    expect(student.locator("#code-editor")).to_have_value(passing.read_text())
    student.click("#test-code-btn")
    expect(student.locator(".score-value")).to_have_text("100%")
    student.reload()
    expect(student.locator("#student-id-input")).to_be_disabled()
    expect(student.locator("#code-editor")).to_have_value(passing.read_text())
    expect(student.locator("#submit-code-btn")).to_be_enabled()
    assert student.evaluate("document.documentElement.scrollWidth <= innerWidth")
    student.click("#submit-code-btn")
    student.keyboard.press("Escape")
    expect(student.locator("#submission-modal")).to_be_hidden()
    student.click("#submit-code-btn")
    # The server commits the answer but the client loses its response.
    attempts = []

    def lose_receipt(route):
        attempts.append(route.fetch().status)
        route.abort()

    student.route("**/api/exam/submit_code", lose_receipt)
    student.click("#confirm-submit-btn")
    expect(student.locator("#submit-code-btn")).to_have_text("Submitted")
    assert student.evaluate("sessionStorage.length") == 0
    student.reload()
    expect(student.locator("#submit-code-btn")).to_have_text("Submitted")
    expect(student.locator("#submit-code-btn")).to_be_disabled()
    expect(student.locator(".score-value")).to_have_text("100%")
    assert attempts == [200]

    page.click("#refresh-btn")
    expect(page.locator("#results")).to_contain_text("100.00%")
    page.goto("/")
    page.get_by_text("View session").click()
    page.once("dialog", lambda dialog: dialog.accept())
    page.click("#end-btn")
    expect(page.locator("#session-status")).to_have_text("Ended")
    assert student.reload().status == 403
    assert not errors


def test_reopen_and_edit_a_suite_without_losing_inputs(site, browser, tmp_path):
    page = browser.new_page(base_url=site, viewport={"width": 390, "height": 820})
    page.set_default_timeout(7000)
    page.goto("/config-generator")
    page.fill("#api-key-input", os.environ["TESTIO_TEACHER_API_KEY"])
    page.click("#login-btn")
    original = {
        "$schema": "testio-config.schema.json",
        "path": "solve.py",
        "command": "python3",
        "tests": [
            {"input": [9007199254740993, ""], "output": "x", "float_tolerance": 0},
            {"input": [""], "output": "[a-z]+", "use_regex": True, "interleaved": True},
        ],
    }
    source = tmp_path / "source.json"
    source.write_text(json.dumps(original))
    page.set_input_files("#open-file", source)
    expect(page.locator("#status")).to_contain_text("Opened source.json")
    assert page.input_value("#path") == "solve.py"
    assert page.locator("[name=input]").last.input_value() == "\n"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.locator("[name=output]").first.fill("  edited\n\nanswer ")
    preview = page.locator("#json-preview").text_content()

    # An invalid upload or a cancelled overwrite cannot discard work.
    invalid = tmp_path / "invalid.json"
    invalid.write_text("{}")
    page.set_input_files("#open-file", invalid)
    expect(page.locator("#open-error")).to_be_visible()
    assert page.locator("#json-preview").text_content() == preview
    page.once("dialog", lambda dialog: dialog.dismiss())
    page.set_input_files("#open-file", source)
    expect(page.locator("#open-btn")).to_be_enabled()
    assert page.locator("#json-preview").text_content() == preview

    page.click("#check-btn")
    expect(page.locator("#status")).to_contain_text("passed")
    with page.expect_download() as download:
        page.click("#download-btn")
    result = json.loads(download.value.path().read_text())
    assert result["$schema"] == original["$schema"]
    assert result["run_command"] == "python3"
    first, second = result["tests"]
    assert first["input"] == ["9007199254740993", ""]
    assert first["output"] == ["  edited", "", "answer "]
    assert first["float_tolerance"] == 0
    assert second["input"] == [""]
    assert second["output"] == ["[a-z]+"]
    assert second["use_regex"] and second["interleaved"]
    assert json.loads(source.read_text()) == original


def test_weighted_grades_across_workspaces(site, browser, tmp_path):
    """One of two tests passed is worth three out of four points."""
    teacher = browser.new_page(base_url=site, viewport={"width": 390, "height": 820})
    teacher.set_default_timeout(10000)
    teacher.goto("/config-generator")
    teacher.fill("#api-key-input", os.environ["TESTIO_TEACHER_API_KEY"])
    teacher.click("#login-btn")
    teacher.fill("[name=input]", "4")
    teacher.fill("[name=output]", "4")
    points = teacher.get_by_role("spinbutton", name="Points")
    expect(points).to_have_value("1")
    for invalid in ("", "0", "1.5", "10001"):
        points.fill(invalid)
        assert not points.evaluate("el => el.validity.valid")
        expect(teacher.locator("#point-total")).to_contain_text("Check")
    points.fill("3")
    teacher.click(".duplicate")
    expect(points.last).to_have_value("3")
    expect(teacher.locator("#point-total")).to_have_text("6 points available")
    teacher.locator("[name=input]").last.fill("-4")
    points.last.fill("1")
    teacher.click("#check-btn")
    expect(teacher.locator("#status")).to_contain_text("passed")
    with teacher.expect_download() as download:
        teacher.click("#download-btn")
    suite = tmp_path / "absolute.json"
    download.value.save_as(suite)
    data = json.loads(suite.read_text())
    assert data["tests"][0]["weight"] == 3 and "weight" not in data["tests"][1]
    teacher.set_input_files("#open-file", suite)
    expect(teacher.locator("#status")).to_contain_text("Opened")
    expect(points.first).to_have_value("3")
    expect(teacher.locator("#point-total")).to_have_text("4 points available")
    assert teacher.evaluate("document.documentElement.scrollWidth <= innerWidth")

    program = tmp_path / "partial.py"
    program.write_text("print(input())")
    teacher.goto("/homework")
    teacher.set_input_files("#config-file", suite)
    teacher.set_input_files("#student-files", program)
    teacher.click("#run-homework-btn")
    expect(teacher.locator("#avg-score")).to_have_text("75.00%")
    row = teacher.locator("#student-results summary")
    expect(row).to_contain_text("1 / 2 passed · 3 / 4 points")
    row.click()
    expect(teacher.locator(".test-case h3").first).to_contain_text("3 / 3 points")
    expect(teacher.locator(".test-case h3").last).to_contain_text("0 / 1 point")
    with teacher.expect_download() as download:
        teacher.click("#export-csv-btn")
    assert '"75","3","4"' in download.value.path().read_text()

    assert teacher.request.post("/update_test_suite", data=data).ok
    student = browser.new_page(base_url=site, viewport={"width": 320, "height": 720})
    student.set_default_timeout(10000)
    # Exercise the offline textarea fallback without loading CodeMirror from a CDN.
    student.route("https://cdnjs.cloudflare.com/**", lambda route: route.abort())
    student.goto("/student")
    student.fill("#code-editor", program.read_text())
    student.click("#test-code-btn")
    expect(student.locator(".stat-value").first).to_have_text("75%")
    expect(student.locator(".test-summary")).to_contain_text("3 / 4 points")
    assert student.evaluate("document.documentElement.scrollWidth <= innerWidth")

    teacher.goto("/exam")
    teacher.set_input_files("#config-file", suite)
    teacher.click("#start-exam-btn")
    teacher.wait_for_url("**/exam?session=*")
    student.goto(teacher.input_value("#student-url"))
    student.fill("#student-id-input", "student1")
    student.fill("#code-editor", program.read_text())
    student.click("#submit-code-btn")
    student.click("#confirm-submit-btn")
    expect(student.locator(".score-value")).to_have_text("75%")
    student.reload()
    expect(student.locator(".score-display")).to_contain_text("3 / 4 points")
    assert student.evaluate("document.documentElement.scrollWidth <= innerWidth")
    teacher.click("#refresh-btn")
    expect(teacher.locator("#results")).to_contain_text("75.00% · 3 / 4 points")


def _expect_theme(page, dark):
    expect(page.locator("html")).to_have_attribute(
        "data-theme", "dark" if dark else "light"
    )
    expect(page.locator("#theme-toggle")).to_have_attribute(
        "aria-pressed", str(dark).lower()
    )


def _change_system_theme(page, color_scheme):
    # Wait for the browser's media-query change event before checking the menu.
    page.evaluate("""() => {
            window.themeChange = new Promise(resolve => {
                window.matchMedia('(prefers-color-scheme: dark)')
                    .addEventListener('change', () => resolve(), {once: true});
            });
        }""")
    page.emulate_media(color_scheme=color_scheme)
    page.evaluate("window.themeChange")


def test_theme_follows_system_until_user_toggles(site, browser):
    page = browser.new_page(base_url=site, color_scheme="light")
    page.goto("/")
    _expect_theme(page, False)
    _change_system_theme(page, "dark")
    _expect_theme(page, True)
    _change_system_theme(page, "light")
    _expect_theme(page, False)
    assert page.evaluate("localStorage.getItem('testio-theme')") is None

    page.click("#theme-toggle")
    _expect_theme(page, True)
    _change_system_theme(page, "dark")
    _change_system_theme(page, "light")
    _expect_theme(page, True)

    # The saved choice also takes priority on a subsequent page load.
    page.reload()
    _expect_theme(page, True)
    _change_system_theme(page, "dark")
    _change_system_theme(page, "light")
    _expect_theme(page, True)
    page.close()


def test_theme_keyboard_choice_survives_system_change_without_storage(site, browser):
    page = browser.new_page(base_url=site, color_scheme="light")
    page.add_init_script("""Object.defineProperty(window, 'localStorage', {get() {
            throw new DOMException('Storage unavailable', 'SecurityError');
        }});""")
    page.goto("/")
    _expect_theme(page, False)
    _change_system_theme(page, "dark")
    _expect_theme(page, True)
    _change_system_theme(page, "light")
    _expect_theme(page, False)

    page.keyboard.press("Control+Shift+T")
    _expect_theme(page, True)
    _change_system_theme(page, "dark")
    _change_system_theme(page, "light")
    _expect_theme(page, True)
    page.close()
