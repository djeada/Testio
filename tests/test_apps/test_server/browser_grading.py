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
    student.click("#test-code-btn")
    expect(student.locator(".score-value")).to_have_text("100%")
    assert student.evaluate("document.documentElement.scrollWidth <= innerWidth")
    student.click("#submit-code-btn")
    student.keyboard.press("Escape")
    expect(student.locator("#submission-modal")).to_be_hidden()
    student.click("#submit-code-btn")
    student.click("#confirm-submit-btn")
    expect(student.locator("#submit-code-btn")).to_have_text("Submitted")

    page.click("#refresh-btn")
    expect(page.locator("#results")).to_contain_text("100.00%")
    page.goto("/")
    page.get_by_text("View session").click()
    page.once("dialog", lambda dialog: dialog.accept())
    page.click("#end-btn")
    expect(page.locator("#session-status")).to_have_text("Ended")
    assert student.reload().status == 403
    assert not errors
