from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from complydrive.api.deps import require_module
from complydrive.api.store_access import clear_store_cache, get_store
from complydrive.domain.models import DriverProfile, VehicleProfile
from complydrive.services.audit import log_event
from complydrive.services.fleet import (
    build_csv_templates_zip,
    build_import_template,
    commit_excel_import,
    delete_driver,
    delete_vehicle,
    preview_excel_import,
    upsert_driver,
    upsert_vehicle,
)
from complydrive.services.identity import AuthContext

router = APIRouter(tags=["fleet"])


class DriverUpsertRequest(BaseModel):
    driver_id: str = Field(min_length=1, max_length=64)
    full_name: str = Field(min_length=1, max_length=255)
    phone: str = Field(min_length=3, max_length=64)
    licence_class: str = Field(min_length=1, max_length=32)
    licence_expiry: date


class VehicleUpsertRequest(BaseModel):
    vehicle_id: str = Field(min_length=1, max_length=64)
    plate_number: str = Field(min_length=1, max_length=64)
    vehicle_type: str = Field(min_length=1, max_length=64)
    roadworthy_expiry: date
    insurance_expiry: date


@router.post("/compliance/drivers", response_model=DriverProfile)
def create_or_update_driver(
    body: DriverUpsertRequest,
    auth: AuthContext = Depends(require_module("drivers", mutate=True)),
) -> DriverProfile:
    store = get_store(auth.school_id)
    try:
        upsert_driver(
            store.session,
            school_id=auth.school_id,
            driver_id=body.driver_id,
            full_name=body.full_name,
            phone=body.phone,
            licence_class=body.licence_class,
            licence_expiry=body.licence_expiry,
        )
        log_event(
            store.session,
            school_id=auth.school_id,
            action="driver_upsert",
            actor=auth.actor,
            entity_type="driver",
            entity_id=body.driver_id,
        )
        store.session.commit()
        clear_store_cache()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    profile = get_store(auth.school_id).get_driver(body.driver_id)
    if not profile:
        raise HTTPException(status_code=500, detail="Driver save failed")
    return profile


@router.patch("/compliance/drivers/{driver_id}", response_model=DriverProfile)
def patch_driver(
    driver_id: str,
    body: DriverUpsertRequest,
    auth: AuthContext = Depends(require_module("drivers", mutate=True)),
) -> DriverProfile:
    body.driver_id = driver_id
    return create_or_update_driver(body, auth)


@router.delete("/compliance/drivers/{driver_id}")
def remove_driver(
    driver_id: str,
    auth: AuthContext = Depends(require_module("drivers", mutate=True)),
) -> dict:
    store = get_store(auth.school_id)
    ok = delete_driver(store.session, school_id=auth.school_id, driver_id=driver_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Driver not found")
    log_event(
        store.session,
        school_id=auth.school_id,
        action="driver_delete",
        actor=auth.actor,
        entity_type="driver",
        entity_id=driver_id,
    )
    store.session.commit()
    clear_store_cache()
    return {"ok": True}


@router.post("/compliance/vehicles", response_model=VehicleProfile)
def create_or_update_vehicle(
    body: VehicleUpsertRequest,
    auth: AuthContext = Depends(require_module("vehicles", mutate=True)),
) -> VehicleProfile:
    store = get_store(auth.school_id)
    try:
        upsert_vehicle(
            store.session,
            school_id=auth.school_id,
            vehicle_id=body.vehicle_id,
            plate_number=body.plate_number,
            vehicle_type=body.vehicle_type,
            roadworthy_expiry=body.roadworthy_expiry,
            insurance_expiry=body.insurance_expiry,
        )
        log_event(
            store.session,
            school_id=auth.school_id,
            action="vehicle_upsert",
            actor=auth.actor,
            entity_type="vehicle",
            entity_id=body.vehicle_id,
        )
        store.session.commit()
        clear_store_cache()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    profile = get_store(auth.school_id).get_vehicle(body.vehicle_id)
    if not profile:
        raise HTTPException(status_code=500, detail="Vehicle save failed")
    return profile


@router.patch("/compliance/vehicles/{vehicle_id}", response_model=VehicleProfile)
def patch_vehicle(
    vehicle_id: str,
    body: VehicleUpsertRequest,
    auth: AuthContext = Depends(require_module("vehicles", mutate=True)),
) -> VehicleProfile:
    body.vehicle_id = vehicle_id
    return create_or_update_vehicle(body, auth)


@router.delete("/compliance/vehicles/{vehicle_id}")
def remove_vehicle(
    vehicle_id: str,
    auth: AuthContext = Depends(require_module("vehicles", mutate=True)),
) -> dict:
    store = get_store(auth.school_id)
    ok = delete_vehicle(store.session, school_id=auth.school_id, vehicle_id=vehicle_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Vehicle not found")
    log_event(
        store.session,
        school_id=auth.school_id,
        action="vehicle_delete",
        actor=auth.actor,
        entity_type="vehicle",
        entity_id=vehicle_id,
    )
    store.session.commit()
    clear_store_cache()
    return {"ok": True}


@router.get("/compliance/import/template.xlsx")
def download_template(auth: AuthContext = Depends(require_module("drivers"))) -> Response:
    content = build_import_template()
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="complydrive-import-template.xlsx"'},
    )


@router.get("/compliance/import/templates.csv.zip")
def download_csv_templates(auth: AuthContext = Depends(require_module("drivers"))) -> Response:
    content = build_csv_templates_zip()
    return Response(
        content=content,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="complydrive-csv-templates.zip"'},
    )


@router.post("/compliance/import/excel")
async def import_excel(
    file: UploadFile = File(...),
    commit: bool = Query(False),
    auth: AuthContext = Depends(require_module("drivers", mutate=True)),
) -> dict:
    # Also require vehicles module for vehicle sheet commits
    if not auth.has_module("vehicles"):
        raise HTTPException(status_code=403, detail="Missing module permission: vehicles")
    raw = await file.read()
    if not raw:
        raise HTTPException(status_code=400, detail="Empty file")
    try:
        if not commit:
            return {"committed": False, **preview_excel_import(raw)}
        store = get_store(auth.school_id)
        result = commit_excel_import(store.session, school_id=auth.school_id, content=raw)
        log_event(
            store.session,
            school_id=auth.school_id,
            action="excel_import",
            actor=auth.actor,
            detail=f"drivers={result['drivers_upserted']} vehicles={result['vehicles_upserted']}",
        )
        store.session.commit()
        clear_store_cache()
        return {"committed": True, **result}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
