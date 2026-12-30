import json
import os
import sys
from datetime import datetime, timezone
from typing import Any

import numpy as np
import pandas as pd
import torch
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from pymongo import MongoClient

# Load environment variables from the .env file
load_dotenv()

# --- 1. Path & AI Model Setup ---
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
sys.path.append(os.path.join(BASE_DIR, "src"))

from api.tasks import process_edge_telemetry
from engine.stgnn_model import AdaptiveSTGNN

DATA_DIR = os.path.join(BASE_DIR, "data")
MODELS_DIR = os.path.join(BASE_DIR, "saved_models")

adj_df = pd.read_csv(os.path.join(DATA_DIR, "adjacency_matrix.csv"), index_col=0)
wards = list(adj_df.columns)

# Standardized GPS Coordinates for the Kaduwela MOH region wards
WARD_COORDINATES = {
    "Malabe": [79.9562, 6.9044],
    "Battaramulla": [79.9167, 6.8986],
    "Koswatta": [79.9234, 6.9056],
    "Kaduwela_Town": [79.9833, 6.9333],
    "Athurugiriya": [79.9897, 6.8742],
}

source_nodes, target_nodes = np.where(adj_df.values == 1)
edge_index = torch.tensor(np.array([source_nodes, target_nodes]), dtype=torch.long)


def load_scaler_stats() -> dict[str, Any]:
    scaler_path = os.path.join(MODELS_DIR, "scaler_stats.json")
    if not os.path.exists(scaler_path):
        return {
            "feature_mean": np.zeros(4, dtype=np.float32),
            "feature_std": np.ones(4, dtype=np.float32),
            "target_mean": 0.0,
            "target_std": 1.0,
            "loaded": False,
        }

    with open(scaler_path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    feat_mean = np.asarray(raw["feature_mean"], dtype=np.float32).reshape(-1)
    feat_std = np.asarray(raw["feature_std"], dtype=np.float32).reshape(-1)
    feat_std = np.where(feat_std < 1e-6, 1.0, feat_std)

    target_mean = float(raw.get("target_mean", 0.0))
    target_std = float(raw.get("target_std", 1.0))
    if abs(target_std) < 1e-6:
        target_std = 1.0

    return {
        "feature_mean": feat_mean,
        "feature_std": feat_std,
        "target_mean": target_mean,
        "target_std": target_std,
        "loaded": True,
    }


def load_drift_report() -> dict[str, Any]:
    report_path = os.path.join(MODELS_DIR, "drift_report.json")
    if not os.path.exists(report_path):
        return {
            "drift_detected": False,
            "trigger_week": None,
            "severity": 0.0,
            "recommended_ewc_lambda": None,
            "source": "default",
        }

    with open(report_path, "r", encoding="utf-8") as f:
        report = json.load(f)

    report["source"] = "drift_report.json"
    return report


scaler_stats = load_scaler_stats()

# Load Model Weights (base or EWC-adapted if toggled via env)
use_adapted = os.getenv("USE_ADAPTED_MODEL", "0") == "1"
adapted_path = os.path.join(MODELS_DIR, "stgnn_adapted_ewc.pt")
base_path = os.path.join(MODELS_DIR, "stgnn_base.pt")
model_path = (
    adapted_path if (use_adapted and os.path.exists(adapted_path)) else base_path
)
model_label = "STGNN-EWC v1.0" if model_path == adapted_path else "STGNN v1.0"

model = AdaptiveSTGNN(num_node_features=4, hidden_size=64)
model.load_state_dict(torch.load(model_path, weights_only=True))
model.eval()


def unscale_predictions(scaled_tensor: torch.Tensor) -> np.ndarray:
    arr = scaled_tensor.detach().cpu().numpy().astype(np.float32)
    unscaled = arr * scaler_stats["target_std"] + scaler_stats["target_mean"]
    return np.clip(unscaled, 0.0, None)


# --- Data Helper Function ---
def get_latest_live_tensor() -> torch.Tensor:
    """Fetches the most recent 8 weeks of fused real-world data and applies training scaling."""
    df = pd.read_csv(os.path.join(DATA_DIR, "fused_stgnn_tensor.csv"))
    df["Date"] = pd.to_datetime(df["Date"])
    df = df.sort_values(by=["Ward_Name", "Date"])

    tensor_data = np.zeros((8, len(wards), 4), dtype=np.float32)
    for w_idx, ward in enumerate(wards):
        ward_data = df[df["Ward_Name"] == ward].tail(8)
        if len(ward_data) < 8:
            raise HTTPException(
                status_code=500,
                detail=f"Insufficient history for ward '{ward}' (expected 8 weeks, got {len(ward_data)}).",
            )

        rain_col = (
            "Rainfall_roll_4w"
            if "Rainfall_roll_4w" in ward_data.columns
            else "Rainfall"
        )
        fog_vals = (
            ward_data["Fogging_Executed"].to_numpy(dtype=np.float32)
            if "Fogging_Executed" in ward_data.columns
            else np.zeros(8, dtype=np.float32)
        )

        tensor_data[:, w_idx, 0] = ward_data["Cases"].to_numpy(dtype=np.float32)
        tensor_data[:, w_idx, 1] = ward_data["Temp"].to_numpy(dtype=np.float32)
        tensor_data[:, w_idx, 2] = ward_data[rain_col].to_numpy(dtype=np.float32)
        tensor_data[:, w_idx, 3] = fog_vals

    scaled_tensor = (tensor_data - scaler_stats["feature_mean"]) / scaler_stats[
        "feature_std"
    ]
    return torch.tensor(scaled_tensor, dtype=torch.float32)


# --- 2. MongoDB Setup ---
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
mongo_client = MongoClient(MONGO_URI)
db = mongo_client["dengue_guardian"]
forecast_collection = db["forecast_logs"]

# --- 3. FastAPI Initialization ---
app = FastAPI(title="Adaptive Spatio-Temporal Dengue Intelligence API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class SimulationRequest(BaseModel):
    ward_id: int
    fogging_executed: float
    source_reduction_pct: float


# --- 4. RESTful API Endpoints ---
@app.get("/api/v1/health")
def health_check():
    drift = load_drift_report()
    return {
        "status": "Active",
        "model": model_label,
        "scaler_loaded": scaler_stats["loaded"],
        "drift_detected": bool(drift.get("drift_detected", False)),
        "drift_trigger_week": drift.get("trigger_week"),
        "drift_severity": drift.get("severity", 0.0),
        "recommended_ewc_lambda": drift.get("recommended_ewc_lambda"),
        "drift_source": drift.get("source", "default"),
    }


@app.get("/api/v1/forecast/{ward_id}")
def get_forecast(ward_id: int):
    if ward_id < 0 or ward_id >= len(wards):
        raise HTTPException(status_code=404, detail="Ward ID not found.")

    X_live = get_latest_live_tensor()

    with torch.no_grad():
        scaled_preds = model(X_live, edge_index)
        pred_cases = float(unscale_predictions(scaled_preds)[ward_id, 1])

    now = datetime.now(timezone.utc)
    forecast_collection.insert_one(
        {
            "timestamp": now,
            "ward_name": wards[ward_id],
            "predicted_cases_14d": round(pred_cases, 1),
            "model": model_label,
        }
    )

    return {
        "ward": wards[ward_id],
        "horizon": "14-Day",
        "predicted_cases": round(pred_cases, 1),
        "status": "High Risk" if pred_cases > 20 else "Moderate Risk",
    }


@app.post("/api/v1/simulate")
def run_digital_twin(req: SimulationRequest):
    if req.ward_id < 0 or req.ward_id >= len(wards):
        raise HTTPException(status_code=404, detail="Ward ID not found.")

    X_baseline = get_latest_live_tensor()

    with torch.no_grad():
        scaled_preds = model(X_baseline, edge_index)
        base_pred = float(unscale_predictions(scaled_preds)[req.ward_id, 1])

        fogging_impact = 0.15 * req.fogging_executed
        source_impact = 0.30 * req.source_reduction_pct
        total_reduction = min(max(fogging_impact + source_impact, 0.0), 0.95)
        sim_pred = base_pred * (1.0 - total_reduction)

    return {
        "ward": wards[req.ward_id],
        "baseline_forecast": round(base_pred, 1),
        "simulated_forecast": round(sim_pred, 1),
        "cases_averted": round(base_pred - sim_pred, 1),
    }


@app.post("/api/v1/ingest/vector-data")
def ingest_vector_data(payload: dict[str, Any]):
    task = process_edge_telemetry.delay(payload)
    return {
        "status": "queued",
        "task_id": task.id,
        "message": "Data payload pushed to Redis broker for asynchronous processing.",
    }


@app.get("/api/v1/hotspots/geojson")
def get_hotspot_geojson():
    X_live = get_latest_live_tensor()

    mean_scaled, std_scaled = model.predict_with_uncertainty(
        X_live, edge_index, n_iter=50
    )
    mean_cases_all = unscale_predictions(mean_scaled)
    std_cases_all = (
        std_scaled.detach().cpu().numpy().astype(np.float32)
        * scaler_stats["target_std"]
    )

    features = []
    now = datetime.now(timezone.utc)

    for ward_id, ward_name in enumerate(wards):
        mean_cases = float(mean_cases_all[ward_id, 1])
        std_dev = float(std_cases_all[ward_id, 1])

        ci_lower = max(0.0, mean_cases - (1.96 * std_dev))
        ci_upper = mean_cases + (1.96 * std_dev)

        risk_level = "High Risk" if mean_cases > 20 else "Moderate Risk"
        color_hex = "#ef4444" if mean_cases > 20 else "#f59e0b"

        features.append(
            {
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": WARD_COORDINATES.get(ward_name, [0.0, 0.0]),
                },
                "properties": {
                    "ward_id": ward_id,
                    "ward_name": ward_name,
                    "predicted_cases": round(mean_cases, 1),
                    "confidence_interval": [round(ci_lower, 1), round(ci_upper, 1)],
                    "uncertainty_std": round(std_dev, 2),
                    "risk_level": risk_level,
                    "marker-color": color_hex,
                },
            }
        )

        forecast_collection.insert_one(
            {
                "timestamp": now,
                "ward_name": ward_name,
                "predicted_cases_14d": round(mean_cases, 1),
                "ci_lower": round(ci_lower, 1),
                "ci_upper": round(ci_upper, 1),
                "model": model_label,
            }
        )

    return {
        "type": "FeatureCollection",
        "metadata": {
            "model": f"{model_label}-MCDropout",
            "horizon": "14-Day",
            "generated_at": now.isoformat(),
        },
        "features": features,
    }
