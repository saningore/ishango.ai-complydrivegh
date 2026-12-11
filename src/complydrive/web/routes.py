from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from complydrive.api.deps import get_db
from complydrive.config import MODEL_DIR, SESSION_COOKIE
from complydrive.ml.policy import gate_status
from complydrive.services.directory import listed_schools, record_by_code
from complydrive.services.identity import user_from_session_token
from complydrive.services.practice import public_questions

WEB_ROOT = Path(__file__).resolve().parent
TEMPLATES = Jinja2Templates(directory=str(WEB_ROOT / "templates"))

router = APIRouter(tags=["web"])


def _current_user(request: Request, session: Session):
    return user_from_session_token(session, request.cookies.get(SESSION_COOKIE))


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, session: Session = Depends(get_db)) -> HTMLResponse:
    user = _current_user(request, session)
    if user:
        target = "/admin" if user.is_super_admin else "/"
        return RedirectResponse(url=target, status_code=303)
    return TEMPLATES.TemplateResponse(request, "login.html", {"title": "Sign in · ComplyDrive"})


@router.get("/accept-invite", response_class=HTMLResponse)
def accept_invite_page(request: Request) -> HTMLResponse:
    token = request.query_params.get("token", "")
    return TEMPLATES.TemplateResponse(
        request,
        "accept_invite.html",
        {"title": "Accept invite · ComplyDrive", "token": token},
    )


@router.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request, session: Session = Depends(get_db)) -> HTMLResponse:
    user = _current_user(request, session)
    if not user:
        return RedirectResponse(url="/login", status_code=303)
    if not user.is_super_admin:
        return RedirectResponse(url="/", status_code=303)
    return TEMPLATES.TemplateResponse(
        request,
        "admin.html",
        {"title": "Platform admin · ComplyDrive", "user_email": user.email, "user_name": user.full_name},
    )


@router.get("/models", response_class=HTMLResponse)
def models_page(request: Request, session: Session = Depends(get_db)) -> HTMLResponse:
    user = _current_user(request, session)
    if not user:
        return RedirectResponse(url="/login", status_code=303)
    if not user.is_super_admin:
        return RedirectResponse(url="/", status_code=303)
    report_path = MODEL_DIR / "lab_report.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else None
    return TEMPLATES.TemplateResponse(
        request,
        "models.html",
        {
            "title": "Model lab · ComplyDrive",
            "user_email": user.email,
            "user_name": user.full_name,
            "report": report,
            "gate": gate_status(session),
        },
    )


@router.get("/gate", response_class=HTMLResponse)
def gate_page(request: Request, session: Session = Depends(get_db)) -> HTMLResponse:
    user = _current_user(request, session)
    if not user:
        return RedirectResponse(url="/login", status_code=303)
    return TEMPLATES.TemplateResponse(request, "gate.html", {"title": "Yard gate · ComplyDrive"})


@router.get("/r/{code}", response_class=HTMLResponse)
def record_page(code: str, request: Request, session: Session = Depends(get_db)) -> HTMLResponse:
    found = record_by_code(session, code)
    return TEMPLATES.TemplateResponse(
        request,
        "record.html",
        {"title": "Training record · ComplyDrive", "record": found, "code": code},
    )


@router.get("/schools", response_class=HTMLResponse)
def schools_page(request: Request, session: Session = Depends(get_db)) -> HTMLResponse:
    return TEMPLATES.TemplateResponse(
        request,
        "schools.html",
        {"title": "Driving schools · ComplyDrive", "schools": listed_schools(session)},
    )


@router.get("/practice", response_class=HTMLResponse)
def practice_page(request: Request) -> HTMLResponse:
    return TEMPLATES.TemplateResponse(
        request,
        "practice.html",
        {"title": "Practice · ComplyDrive", "questions": public_questions()},
    )


@router.get("/", response_class=HTMLResponse)
def home(request: Request, session: Session = Depends(get_db)) -> HTMLResponse:
    user = _current_user(request, session)
    if not user:
        return RedirectResponse(url="/login", status_code=303)
    return TEMPLATES.TemplateResponse(
        request,
        "index.html",
        {
            "title": "ComplyDrive GH",
            "user_email": user.email,
            "user_name": user.full_name,
            "is_super_admin": user.is_super_admin,
        },
    )
