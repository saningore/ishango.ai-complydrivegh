"""Pages a learner or a clerk can open without a school login."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from complydrive.api.deps import get_db
from complydrive.services.directory import listed_schools, record_by_code
from complydrive.services.practice import grade, mastery_report, public_questions

router = APIRouter(tags=["public"])


class GradeBody(BaseModel):
    learner_name: str = Field(default="Learner", min_length=2)
    school_id: str = "public"
    responses: list[dict]


@router.get("/api/public/questions")
def get_questions() -> dict:
    return {"count": len(public_questions()), "items": public_questions()}


@router.post("/api/public/practice")
def post_practice(body: GradeBody, session: Session = Depends(get_db)) -> dict:
    try:
        result = grade(
            session,
            school_id=body.school_id or "public",
            learner_name=body.learner_name,
            responses=body.responses,
        )
        session.commit()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return result


@router.get("/api/public/practice/{school_id}")
def get_mastery(school_id: str, session: Session = Depends(get_db)) -> dict:
    return mastery_report(session, school_id)


@router.get("/api/public/records/{code}")
def get_record(code: str, session: Session = Depends(get_db)) -> dict:
    found = record_by_code(session, code)
    if found is None:
        raise HTTPException(status_code=404, detail="No training record for that code")
    return found


@router.get("/api/public/schools")
def get_schools(session: Session = Depends(get_db)) -> dict:
    rows = listed_schools(session)
    return {"count": len(rows), "items": rows}
