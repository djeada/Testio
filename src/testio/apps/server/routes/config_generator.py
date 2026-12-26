"""Build and check test suites without executing programs or saving a suite."""

from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, Response

from testio.apps.server.auth import require_teacher_auth, teacher_page_redirect
from testio.apps.server.uploads import parse_config_or_400
from testio.core.config_parser.parsers import (
    DEFAULT_TIMEOUT_SECONDS,
    get_max_test_timeout,
)
from testio.core.config_parser.templates import LANGUAGE_TEMPLATES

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
