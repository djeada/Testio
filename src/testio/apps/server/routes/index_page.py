"""Public workspace entry point with private session history for teachers."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from testio.apps.server.auth import is_teacher_request
from testio.apps.server.database.exam_sessions import ExamSessionsTable

index_page_router: APIRouter = APIRouter()


@index_page_router.get("/play", response_class=HTMLResponse)
def bunny_trail(request: Request) -> HTMLResponse:
    """Serve the browser-only puzzle in either mode, independently of grading."""
    return request.app.state.templates.TemplateResponse(request, "bunny_trail.html", {})


@index_page_router.get("/", response_class=HTMLResponse)
def index_page(request: Request) -> HTMLResponse:
    mode = request.app.state.mode
    sessions = None
    if mode == "teacher" and is_teacher_request(request):
        sessions = ExamSessionsTable().recent_sessions()
    return request.app.state.templates.TemplateResponse(
        request,
        "index.html",
        {"mode": mode, "sessions": sessions},
        headers={"Cache-Control": "private, no-store"},
    )
