import json
from typing import Optional
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from config import BASE_DIR, EVIDENCE_DIR, MOCK_HARDWARE
from core.db_manager import (
    fetch_alerts,
    fetch_latest_telemetry,
    fetch_telemetry_history,
    insert_detection_feedback,
)
from core.schemas import FeedbackCreate, TelemetryRecord

# Initialize FastAPI application for Component 1 Edge Telemetry
app = FastAPI(
    title="Dengue Guardian - Component 1 Edge AI API",
    description=(
        "Exposes localized mosquito breeding risk assessments, microclimatic "
        "suitability, annotated detection evidence, alerts, and YOLO container counts."
    ),
    version="1.2.0",
)

# Enable CORS so the React Native mobile app and Vite web dashboard can access all routes
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Ensure evidence directory exists and mount it over HTTP at /static/evidence
EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static/evidence", StaticFiles(directory=str(EVIDENCE_DIR)), name="evidence")


def export_shared_contract():
    # Export the updated Pydantic TelemetryRecord schema to /shared_contracts
    shared_dir = BASE_DIR.parent / "shared_contracts"
    shared_dir.mkdir(parents=True, exist_ok=True)
    contract_path = shared_dir / "c1_telemetry_schema.json"

    schema_dict = TelemetryRecord.model_json_schema()
    with open(contract_path, "w", encoding="utf-8") as f:
        json.dump(schema_dict, f, indent=2)

    print(f"[Contract] Exported shared JSON schema to: {contract_path}")


@app.get("/api/v1/health")
def health_check():
    # Return operational status of the Component 1 Edge AI node
    return {
        "component": "Component 1: Edge AI Mosquito Breeding Risk Assessment System",
        "status": "online",
        "hardware_mode": "MOCK_SIMULATION" if MOCK_HARDWARE else "PHYSICAL_RASPBERRY_PI",
    }


@app.get("/api/v1/telemetry/latest")
def get_latest_risk_assessment():
    # Return the latest localized risk record with per_class_counts and evidence_image_url
    record = fetch_latest_telemetry()
    if record is None:
        raise HTTPException(status_code=404, detail="No telemetry records found in edge database.")
    return record


@app.get("/api/v1/telemetry/history")
def get_risk_assessment_history(limit: int = Query(default=20, ge=1, le=100)):
    # Return historical telemetry and risk assessment records
    records = fetch_telemetry_history(limit=limit)
    return {
        "count": len(records),
        "records": records,
    }


@app.get("/api/v1/alerts")
def get_alerts(
    risk_level: Optional[str] = Query(default=None, description="Filter by All, High, or Medium"),
):
    # Return active or historical breeding risk alerts for display on the PHI mobile app
    items = fetch_alerts(risk_level=risk_level)
    return {
        "count": len(items),
        "alerts": items,
    }


@app.post("/api/v1/evidence/feedback")
def submit_detection_feedback(payload: FeedbackCreate):
    # Store PHI field verification feedback for detected breeding containers
    saved = insert_detection_feedback(
        is_accurate=payload.is_accurate,
        false_positive_notes=payload.false_positive_notes,
        phi_id=payload.phi_id,
    )
    return {
        "message": "Detection feedback recorded successfully",
        "feedback": saved,
    }