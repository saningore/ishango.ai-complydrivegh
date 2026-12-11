from typing import Literal

from pydantic import BaseModel, Field

DocType = Literal["LICENCE", "ROADWORTHY", "INSURANCE"]


class DashboardSummary(BaseModel):
    school_id: str
    total_drivers: int
    total_vehicles: int
    overdue_count: int
    due_soon_count: int
    ok_count: int
    disclaimer: str
    compliance_score: float | None = None
    compliance_band: str | None = None


class ComplianceScoreCard(BaseModel):
    school_id: str
    score: float
    band: str
    overdue_count: int
    due_soon_count: int
    ok_count: int
    high_risk_drivers: int
    total_documents: int
    recommendation: str


class DocumentRecord(BaseModel):
    doc_id: str
    entity_type: Literal["driver", "vehicle"]
    entity_id: str
    doc_type: DocType
    expiry_date: str
    status: Literal["OK", "DUE_SOON", "OVERDUE"]
    days_until_expiry: int


class DriverProfile(BaseModel):
    driver_id: str
    full_name: str
    phone: str
    licence_class: str
    licence_expiry: str
    documents: list[DocumentRecord] = Field(default_factory=list)
    risk_band: str | None = None
    risk_score: float | None = None


class VehicleProfile(BaseModel):
    vehicle_id: str
    plate_number: str
    vehicle_type: str
    roadworthy_expiry: str
    insurance_expiry: str
    documents: list[DocumentRecord] = Field(default_factory=list)


class ProcedureCard(BaseModel):
    doc_type: DocType
    title: str
    steps: list[str]
    required_documents: list[str]
    source_url: str
    last_reviewed: str
    disclaimer: str


class FeeSample(BaseModel):
    doc_type: DocType
    label: str
    amount_ghs_min: float
    amount_ghs_max: float
    note: str


class InsuranceComparisonRow(BaseModel):
    provider_sample: str
    cover_type: str
    indicative_premium_ghs: float
    note: str


class RiskAssessment(BaseModel):
    driver_id: str
    risk_score: float
    risk_band: Literal["low", "medium", "high"]
    model_version: str
    policy: str = "baseline_reminder_rule"
    production_model: bool = False
    reason: str = ""


class AssistantAnswer(BaseModel):
    question: str
    answer: str
    sources: list[str]
    disclaimer: str
    grounded: bool = False
    refused: bool = False
    citations: list[dict] = Field(default_factory=list)
