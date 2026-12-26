"""Start an exam or reopen a teacher's session monitor."""

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, Response

from testio.apps.server.auth import teacher_page_redirect
from testio.apps.server.database.exam_sessions import ExamSessionsTable
from testio.apps.server.settings import student_exam_url

exam_mode_page_router = APIRouter()


@exam_mode_page_router.get("/exam", response_class=HTMLResponse, response_model=None)
def exam_mode_page(request: Request, session: str | None = None) -> Response:
    redirect = teacher_page_redirect(request)
    if redirect is not None:
        return redirect
    context = {"mode": request.app.state.mode}
    if session is not None:
        record = ExamSessionsTable().get_session(session)
        if not record:
            raise HTTPException(status_code=404, detail="Exam session not found")
        context.update(
            session_id=session,
            student_url=student_exam_url(session),
            active=record["is_active"],
            total_tests=len(record["config_data"].get("tests", [])),
            program=record["config_data"].get("path", ""),
        )
    return request.app.state.templates.TemplateResponse(
        request,
        "exam_mode.html",
        context,
        headers={"Cache-Control": "private, no-store"},
    )
