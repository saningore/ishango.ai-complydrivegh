from __future__ import annotations

import json
from contextlib import asynccontextmanager
from datetime import date

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request as StarletteRequest

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import select

from complydrive.agents.assistant import answer_question
from complydrive.api.admin_routes import router as admin_router
from complydrive.api.auth_routes import router as auth_router
from complydrive.api.deps import require_api_key
from complydrive.api.fleet_routes import router as fleet_router
from complydrive.api.pilot_routes import router as pilot_router
from complydrive.api.loop_routes import router as loop_router
from complydrive.api.public_routes import router as public_router
from complydrive.api.school_ops_routes import router as school_ops_router
from complydrive.api.store_access import clear_store_cache, get_scorer, get_store, reset_api_caches as _reset_store_caches
from complydrive.config import (
    APP_ENV,
    APP_VERSION,
    AUTH_DISABLED,
    CORS_ORIGINS,
    DEFAULT_SCHOOL_ID,
    DISCLAIMER,
    GRADIO_ENABLED,
    IS_PRODUCTION,
    MODEL_DIR,
    MODEL_VERSION,
    PACKAGE_ROOT,
    assert_production_secrets,
)
from complydrive.db.models import Vehicle
from complydrive.db.session import reset_engine_cache
from complydrive.domain.models import (
    AssistantAnswer,
    ComplianceScoreCard,
    DashboardSummary,
    DocType,
    DriverProfile,
    RiskAssessment,
    VehicleProfile,
)
from complydrive.knowledge.authority import citation_block
from complydrive.knowledge.ingest import run_knowledge_pipeline
from complydrive.knowledge.review import list_approved, list_pending, review_document
from complydrive.ml.policy import apply_production_policy, score_driver_production
from complydrive.pipeline.etl import run_pipeline
from complydrive.services.audit import list_audit_events, log_event
from complydrive.services.auth import set_school_api_key, verify_request_api_key
from complydrive.services.billing import get_subscription, start_checkout
from complydrive.services.compliance_score import compute_compliance_score
from complydrive.services.offline_pack import build_offline_pack
from complydrive.services.outcomes import outcome_report
from complydrive.services.quality import validate_ops_frames
from complydrive.services.reminders import dispatch_queued_reminders, list_reminders, plan_baseline_reminders
from complydrive.services.renewals import default_new_expiry, record_renewal
from complydrive.services.reports import build_weekly_digest, export_documents_csv
from complydrive.web.routes import router as web_router


class ReviewRequest(BaseModel):
    approve: bool = True
    reviewer: str = "admin"


class CheckoutRequest(BaseModel):
    plan: str = Field(default="growth")


class RenewalRequest(BaseModel):
    entity_type: str = Field(description="driver or vehicle")
    entity_id: str
    doc_type: DocType
    new_expiry: date | None = None
    renewed_on: date | None = None
    actor: str = "admin"


_gradio_mounted = False


def _mount_gradio(store) -> None:
    global _gradio_mounted
    if _gradio_mounted or not GRADIO_ENABLED:
        return
    import gradio as gr

    from complydrive.gradio_ui.app import build_gradio_app

    gr.mount_gradio_app(app, build_gradio_app(store, get_scorer()), path="/app")
    _gradio_mounted = True


@asynccontextmanager
async def lifespan(app: FastAPI):
    assert_production_secrets()
    try:
        store = get_store()
        apply_production_policy(store)
        get_scorer().load()
        run_knowledge_pipeline(store.session, auto_approve=True)
        store.session.commit()
    except Exception:
        if IS_PRODUCTION:
            raise
        store = None
    if store is not None:
        try:
            _mount_gradio(store)
        except Exception:
            if IS_PRODUCTION:
                raise
    yield
    try:
        get_store().close()
    except Exception:
        pass


app = FastAPI(
    title="ComplyDrive GH API",
    description="Transport compliance API for Ghana driving schools (multi-tenant).",
    version=APP_VERSION,
    lifespan=lifespan,
)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: StarletteRequest, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if IS_PRODUCTION:
            response.headers.setdefault(
                "Strict-Transport-Security",
                "max-age=31536000; includeSubDomains",
            )
        return response


_cors_origins = CORS_ORIGINS or (["*"] if not IS_PRODUCTION else [])
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins or ["https://localhost"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(SecurityHeadersMiddleware)

app.mount(
    "/static",
    StaticFiles(directory=str(PACKAGE_ROOT / "web" / "static")),
    name="static",
)
app.include_router(web_router)
app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(fleet_router)
app.include_router(pilot_router)
app.include_router(school_ops_router)
app.include_router(public_router)
app.include_router(loop_router)


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "version": APP_VERSION,
        "env": APP_ENV,
        "auth_disabled": AUTH_DISABLED,
    }


@app.get("/health/ready")
def health_ready() -> dict:
    """Readiness: DB reachable, model file present, knowledge approved count."""
    try:
        store = get_store()
        dash = store.dashboard()
        model_ok = (MODEL_DIR / "late_renewal_risk.joblib").exists()
        from sqlalchemy import func, select
        from complydrive.db.models import KnowledgeDocument, School

        approved = int(
            store.session.scalar(
                select(func.count())
                .select_from(KnowledgeDocument)
                .where(KnowledgeDocument.status == "approved")
            )
            or 0
        )
        schools = int(store.session.scalar(select(func.count()).select_from(School)) or 0)
        ready = dash.total_drivers > 0 and model_ok
        warnings: list[str] = []
        if AUTH_DISABLED and IS_PRODUCTION:
            warnings.append("AUTH_DISABLED is on in production")
        if not model_ok:
            warnings.append("risk model missing")
        return {
            "status": "ready" if ready and not warnings else "degraded",
            "version": APP_VERSION,
            "env": APP_ENV,
            "model_loaded": model_ok,
            "model_version": MODEL_VERSION,
            "drivers": dash.total_drivers,
            "schools": schools,
            "approved_knowledge": approved,
            "compliance_score": dash.compliance_score,
            "warnings": warnings,
        }
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"not ready: {exc}") from exc


@app.get("/compliance/dashboard", response_model=DashboardSummary)
def compliance_dashboard(school_id: str = Depends(require_api_key)) -> DashboardSummary:
    return get_store(school_id).dashboard()


@app.get("/compliance/offline/pack")
def compliance_offline_pack(school_id: str = Depends(require_api_key)) -> dict:
    """Fleet, calendar risk, and citation-gated extracts for the phone cache."""
    return build_offline_pack(get_store(school_id))


@app.get("/compliance/score", response_model=ComplianceScoreCard)
def compliance_score(school_id: str = Depends(require_api_key)) -> ComplianceScoreCard:
    return ComplianceScoreCard(**compute_compliance_score(get_store(school_id)))


@app.get("/compliance/overdue")
def compliance_overdue(school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    items = store.overdue_documents()
    return {"count": len(items), "items": items, "disclaimer": DISCLAIMER}


@app.get("/compliance/due-soon")
def compliance_due_soon(school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    items = store.due_soon_documents()
    return {"count": len(items), "items": items, "disclaimer": DISCLAIMER}


@app.get("/compliance/drivers", response_model=list[DriverProfile])
def list_drivers(school_id: str = Depends(require_api_key)) -> list[DriverProfile]:
    return get_store(school_id).list_drivers()


@app.get("/compliance/drivers/{driver_id}", response_model=DriverProfile)
def get_driver(driver_id: str, school_id: str = Depends(require_api_key)) -> DriverProfile:
    store = get_store(school_id)
    driver = store.get_driver(driver_id)
    if not driver:
        raise HTTPException(status_code=404, detail="Driver not found")
    score, band, _detail = score_driver_production(store, driver_id)
    driver.risk_score = score
    driver.risk_band = band
    return driver


@app.get("/compliance/vehicles", response_model=list[VehicleProfile])
def list_vehicles(school_id: str = Depends(require_api_key)) -> list[VehicleProfile]:
    store = get_store(school_id)
    rows = store.session.scalars(select(Vehicle).where(Vehicle.school_id == school_id)).all()
    return [store.get_vehicle(v.vehicle_id) for v in rows]  # type: ignore[misc]


@app.get("/compliance/vehicles/{vehicle_id}", response_model=VehicleProfile)
def get_vehicle(vehicle_id: str, school_id: str = Depends(require_api_key)) -> VehicleProfile:
    vehicle = get_store(school_id).get_vehicle(vehicle_id)
    if not vehicle:
        raise HTTPException(status_code=404, detail="Vehicle not found")
    return vehicle


@app.get("/compliance/procedures/{doc_type}")
def get_procedure(doc_type: DocType, school_id: str = Depends(require_api_key)):
    card = get_store(school_id).procedure_card(doc_type)
    if not card:
        raise HTTPException(status_code=404, detail="Procedure not found")
    return card


@app.get("/compliance/fees/sample")
def sample_fees(school_id: str = Depends(require_api_key)):
    return {"fees": get_store(school_id).sample_fees(), "disclaimer": DISCLAIMER}


@app.get("/compliance/insurance/sample-comparison")
def insurance_comparison(school_id: str = Depends(require_api_key)):
    return {"rows": get_store(school_id).insurance_comparison(), "disclaimer": DISCLAIMER}


@app.get("/compliance/risk/{driver_id}", response_model=RiskAssessment)
def driver_risk(driver_id: str, school_id: str = Depends(require_api_key)) -> RiskAssessment:
    store = get_store(school_id)
    if not store.get_driver(driver_id):
        raise HTTPException(status_code=404, detail="Driver not found")
    score, band, detail = score_driver_production(store, driver_id)
    return RiskAssessment(
        driver_id=driver_id,
        risk_score=score,
        risk_band=band,  # type: ignore[arg-type]
        model_version=detail["policy"],
        policy=detail["policy"],
        production_model=bool(detail["gate_open"]),
        reason=detail["reason"],
    )


@app.get("/compliance/model/metrics")
def model_metrics(school_id: str = Depends(require_api_key)) -> dict:
    meta_path = MODEL_DIR / "model_meta.json"
    eval_path = MODEL_DIR / "eval_report.json"
    payload: dict = {"model_meta": None, "evaluation": None}
    if meta_path.exists():
        payload["model_meta"] = json.loads(meta_path.read_text(encoding="utf-8"))
    if eval_path.exists():
        payload["evaluation"] = json.loads(eval_path.read_text(encoding="utf-8"))
    return payload


@app.post("/compliance/assistant/ask", response_model=AssistantAnswer)
def assistant_ask(
    question: str = Query(..., min_length=3),
    school_id: str = Depends(require_api_key),
) -> AssistantAnswer:
    return answer_question(question, get_store(school_id))


@app.post("/compliance/pipeline/run")
def pipeline_run(school_id: str = Depends(require_api_key)) -> dict:
    clear_store_cache()
    result = run_pipeline(school_id=school_id, auto_approve_knowledge=True)
    store = get_store(school_id)
    log_event(store.session, school_id=school_id, action="pipeline_run", detail=str(result.get("tables")))
    store.session.commit()
    return result


@app.post("/compliance/renewals/record")
def renewals_record(body: RenewalRequest, school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    renewed_on = body.renewed_on or store.today
    new_expiry = body.new_expiry or default_new_expiry(renewed_on)
    try:
        result = record_renewal(
            store.session,
            school_id=school_id,
            entity_type=body.entity_type,
            entity_id=body.entity_id,
            doc_type=body.doc_type,
            new_expiry=new_expiry,
            renewed_on=renewed_on,
            actor=body.actor,
        )
        store.session.commit()
        clear_store_cache()
        return result
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/compliance/reminders/plan")
def reminders_plan(school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    created = plan_baseline_reminders(store.session, store.school_id, today=store.today)
    log_event(store.session, school_id=school_id, action="reminders_plan", detail=f"queued={len(created)}")
    store.session.commit()
    return {"queued": len(created), "items": [{"id": r.id, "message": r.message} for r in created]}


@app.get("/compliance/reminders")
def reminders_list(status: str | None = None, school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    items = list_reminders(store.session, store.school_id, status=status)
    return {
        "count": len(items),
        "items": [
            {
                "id": r.id,
                "entity_id": r.entity_id,
                "doc_type": r.doc_type,
                "status": r.status,
                "message": r.message,
                "scheduled_for": r.scheduled_for.isoformat(),
            }
            for r in items
        ],
    }


@app.post("/compliance/reminders/dispatch")
def reminders_dispatch(school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    sent = dispatch_queued_reminders(store.session, store.school_id, today=store.today)
    log_event(store.session, school_id=school_id, action="reminders_dispatch", detail=f"sent={sent}")
    store.session.commit()
    return {"sent": sent}


@app.get("/compliance/knowledge")
def knowledge_list(status: str = "approved", school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    docs = list_approved(store.session) if status == "approved" else list_pending(store.session)
    return {
        "count": len(docs),
        "items": [
            {
                "doc_key": d.doc_key,
                "title": d.title,
                "source_name": d.source_name,
                "source_url": d.source_url,
                "status": d.status,
                "category": d.category,
                "authority": d.authority,
                "fetch_status": d.fetch_status,
                "citable": citation_block(d)[0],
                "quality_notes": d.quality_notes,
            }
            for d in docs
        ],
    }


@app.get("/compliance/knowledge/trust")
def knowledge_trust(school_id: str = Depends(require_api_key)) -> dict:
    """Corpus gate: what may be quoted, what is waiting, and which outreach policy is live."""
    from sqlalchemy import select

    from complydrive.db.models import KnowledgeDocument, SourceFetch

    store = get_store(school_id)
    docs = list(store.session.scalars(select(KnowledgeDocument)).all())
    fetches = list(
        store.session.scalars(select(SourceFetch).order_by(SourceFetch.fetched_at.desc()).limit(8)).all()
    )
    citable = [d for d in docs if citation_block(d)[0]]
    pending_official = [
        d for d in docs if d.authority == "official" and d.fetch_status == "live" and d.status == "pending_review"
    ]
    return {
        "citable": len(citable),
        "pending_official": len(pending_official),
        "samples": sum(1 for d in docs if d.authority in {"fixture", "sample"}),
        "news": sum(1 for d in docs if d.authority == "news"),
        "message": (
            "Fees, laws, and official steps are quoted only from a human-approved live extract "
            "of an allowlisted DVLA, NRSA, NIC, GRA, police, ministry, or legislation host. "
            "Fixtures, sample price files, and news alerts are not official sources."
        ),
        "recent_fetches": [
            {
                "source_name": row.source_name,
                "requested_url": row.requested_url,
                "http_status": row.http_status,
                "quality_ok": row.quality_ok,
                "notes": row.notes,
            }
            for row in fetches
        ],
        "outcomes": outcome_report(store),
    }


@app.post("/compliance/knowledge/ingest")
def knowledge_ingest(school_id: str = Depends(require_api_key)) -> dict:
    """Fetch allowlisted official and news pages into the review queue. Does not approve them."""
    store = get_store(school_id)
    result = run_knowledge_pipeline(store.session, auto_approve=False, fetch_live=True)
    log_event(
        store.session,
        school_id=school_id,
        action="knowledge_ingest",
        detail=f"accepted={result.get('live_accepted', 0)} rejected={result.get('live_rejected', 0)}",
    )
    store.session.commit()
    return result


@app.get("/compliance/outcomes")
def compliance_outcomes(school_id: str = Depends(require_api_key)) -> dict:
    return outcome_report(get_store(school_id))


@app.post("/compliance/knowledge/{doc_key}/review")
def knowledge_review(
    doc_key: str,
    body: ReviewRequest,
    school_id: str = Depends(require_api_key),
) -> dict:
    store = get_store(school_id)
    try:
        doc = review_document(store.session, doc_key, approve=body.approve, reviewer=body.reviewer)
        log_event(
            store.session,
            school_id=school_id,
            action="knowledge_review",
            actor=body.reviewer,
            entity_id=doc_key,
            detail=doc.status,
        )
        store.session.commit()
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    citable, reason = citation_block(doc)
    return {
        "doc_key": doc.doc_key,
        "status": doc.status,
        "reviewed_by": doc.reviewed_by,
        "citable": citable,
        "citation_reason": reason,
    }


@app.post("/compliance/risk/batch-score")
def risk_batch_score(school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    policy = apply_production_policy(store)
    log_event(
        store.session,
        school_id=school_id,
        action="risk_batch_score",
        detail=f"updated={policy['risk_scores_updated']} policy={policy['policy']}",
    )
    store.session.commit()
    return {**policy, "updated": policy["risk_scores_updated"]}


@app.get("/compliance/digest/weekly")
def weekly_digest(school_id: str = Depends(require_api_key)) -> dict:
    return build_weekly_digest(get_store(school_id))


@app.get("/compliance/export/documents.csv")
def export_documents(school_id: str = Depends(require_api_key)) -> Response:
    csv_text = export_documents_csv(get_store(school_id))
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="complydrive-{school_id}-documents.csv"'},
    )


@app.get("/compliance/data-quality")
def data_quality(school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    import pandas as pd
    from complydrive.config import DATA_RAW

    report = validate_ops_frames(
        pd.read_csv(DATA_RAW / "drivers.csv"),
        pd.read_csv(DATA_RAW / "vehicles.csv"),
        pd.read_csv(DATA_RAW / "renewal_history.csv"),
    )
    return {"school_id": school_id, **report.to_dict()}


@app.get("/compliance/audit")
def audit_trail(limit: int = Query(50, ge=1, le=200), school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    events = list_audit_events(store.session, school_id, limit=limit)
    return {
        "count": len(events),
        "items": [
            {
                "id": e.id,
                "action": e.action,
                "actor": e.actor,
                "entity_type": e.entity_type,
                "entity_id": e.entity_id,
                "detail": e.detail,
                "created_at": e.created_at.isoformat(),
            }
            for e in events
        ],
    }


@app.post("/schools/{school_id}/api-key")
def rotate_api_key(school_id: str, x_api_key: str | None = Header(default=None)) -> dict:
    """Issue/rotate a per-school API key. Requires global COMPLYDRIVE_API_KEY when auth enabled."""
    store = get_store(school_id)
    if not verify_request_api_key(store.session, school_id, x_api_key):
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key")
    raw = set_school_api_key(store.session, school_id)
    log_event(store.session, school_id=school_id, action="rotate_api_key", actor="admin")
    store.session.commit()
    return {"school_id": school_id, "api_key": raw, "note": "Store this key securely; it is shown once."}


@app.get("/billing/subscription")
def billing_subscription(school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    sub = get_subscription(store.session, store.school_id)
    if not sub:
        raise HTTPException(status_code=404, detail="Subscription not found")
    return {
        "school_id": sub.school_id,
        "plan": sub.plan,
        "amount_ghs": sub.amount_ghs,
        "status": sub.status,
        "provider": sub.provider,
    }


@app.post("/billing/checkout")
def billing_checkout(body: CheckoutRequest, school_id: str = Depends(require_api_key)) -> dict:
    store = get_store(school_id)
    try:
        payload = start_checkout(store.session, store.school_id, plan=body.plan)
        log_event(store.session, school_id=school_id, action="billing_checkout", detail=body.plan)
        store.session.commit()
        return payload
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def reset_api_caches() -> None:
    _reset_store_caches()
    reset_engine_cache()
