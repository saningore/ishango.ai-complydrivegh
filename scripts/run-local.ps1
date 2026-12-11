# Run ComplyDrive GH on Windows (use from project root)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot\..

if (-not $env:COMPLYDRIVE_REFERENCE_DATE) {
    $env:COMPLYDRIVE_REFERENCE_DATE = "2026-11-10"
}
if (-not $env:COMPLYDRIVE_SEED_DEMO) {
    $env:COMPLYDRIVE_SEED_DEMO = "1"
}
if (-not $env:COMPLYDRIVE_ENV) {
    $env:COMPLYDRIVE_ENV = "development"
}

if (-not (Test-Path "data\models\late_renewal_risk.joblib")) {
    Write-Host "Training risk model..."
    python scripts/train_risk_model.py
}

Write-Host "Seeding demo tenants (MST + peers) if needed..."
python scripts/seed_demo_tenants.py

Write-Host "Starting server at http://127.0.0.1:8080/login"
Write-Host "Super admin: admin@complydrive.local / ChangeMe123!"
Write-Host "API docs: http://127.0.0.1:8080/docs"
python -m uvicorn complydrive.api.main:app --host 0.0.0.0 --port 8080
