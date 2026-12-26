"""This module defines a FastAPI router for rendering the homework mode web page."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, Response

from testio.apps.server.auth import teacher_page_redirect

homework_mode_page_router: APIRouter = APIRouter()


@homework_mode_page_router.get(
    "/homework", response_class=HTMLResponse, response_model=None
)
def homework_mode_page(request: Request) -> Response:
    """Render the homework grading page.

    :return: The HTML content of the homework mode web page.
    """
    redirect = teacher_page_redirect(request)
    if redirect is not None:
        return redirect
    templates = request.app.state.templates
    mode = getattr(request.app.state, "mode", "teacher")
    return templates.TemplateResponse(request, "homework_mode.html", {"mode": mode})
