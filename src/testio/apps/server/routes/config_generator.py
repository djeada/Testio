"""Build and check test suites without executing programs or saving a suite."""

from dataclasses import fields
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, Response

from testio.apps.server.auth import require_teacher_auth, teacher_page_redirect
from testio.apps.server.uploads import parse_config_or_400
from testio.core.config_parser.data import MAX_WEIGHT, TestData
from testio.core.config_parser.parsers import (
    DEFAULT_TIMEOUT_SECONDS,
    get_max_test_timeout,
)
from testio.core.config_parser.templates import LANGUAGE_TEMPLATES
from testio.core.execution.data import as_input_lines, as_lines
from testio.core.execution.runner import join_input_lines

config_generator_page_router = APIRouter()


@config_generator_page_router.get(
    "/config-generator", response_class=HTMLResponse, response_model=None
)
def config_generator_page(request: Request) -> Response:
    redirect = teacher_page_redirect(request)
    if redirect is not None:
        return redirect
    maximum = get_max_test_timeout()
    return request.app.state.templates.TemplateResponse(
        request,
        "config_generator.html",
        {
            "mode": request.app.state.mode,
            "languages": LANGUAGE_TEMPLATES,
            "max_timeout": maximum,
            "max_weight": MAX_WEIGHT,
            "timeout": min(DEFAULT_TIMEOUT_SECONDS, maximum),
        },
    )


@config_generator_page_router.post("/api/config/validate")
def validate_suite(
    config: dict[str, Any], _auth: None = Depends(require_teacher_auth)
) -> dict[str, int]:
    """Check a draft against this server's parser without loading it for students."""
    suite = parse_config_or_400(config)
    return {"total_tests": len(suite.tests)}


@config_generator_page_router.post("/api/config/open")
def open_suite(
    config: dict[str, Any],
    response: Response,
    _auth: None = Depends(require_teacher_auth),
) -> dict[str, Any]:
    """Convert a trusted suite into editable text without loading it for students."""
    response.headers["Cache-Control"] = "private, no-store"
    suite = parse_config_or_400(config)
    # Editable fields must round-trip through HTML input controls and JS numbers.
    # Refuse unsupported metadata instead of dropping it from the download.
    extra = config.keys() - {f.name for f in fields(suite)} - {"$schema"}
    case_keys = {f.name for f in fields(TestData)}
    for case in config["tests"]:
        extra.update(case.keys() - case_keys)
    if extra:
        raise HTTPException(
            400, "The editor cannot preserve these fields: " + ", ".join(sorted(extra))
        )

    command = suite.run_command or suite.command
    if any(
        "\n" in value or "\r" in value
        for value in (suite.path, command, suite.compile_command)
    ):
        raise HTTPException(400, "The editor needs single-line paths and commands.")
    if "$schema" in config and not isinstance(config["$schema"], str):
        raise HTTPException(400, "The schema reference must be a string.")

    tests = []
    for case in suite.tests:
        if case.float_tolerance is not None and case.float_tolerance > 2**53 - 1:
            raise HTTPException(
                400, "This tolerance is too large to edit precisely in a browser."
            )
        tests.append(
            {
                **vars(case),
                "input": join_input_lines(as_input_lines(case.input)),
                "output": "\n".join(as_lines(case.output)),
            }
        )
    return {
        "path": suite.path,
        "run_command": command,
        "compile_command": suite.compile_command,
        "tests": tests,
        **({"$schema": config["$schema"]} if "$schema" in config else {}),
    }
