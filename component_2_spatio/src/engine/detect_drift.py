import json
import os
import sys

import numpy as np
import pandas as pd
import torch
from torch import nn

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
sys.path.append(os.path.join(BASE_DIR, "src"))

from engine.stgnn_model import AdaptiveSTGNN

DATA_DIR = os.path.join(BASE_DIR, "data")
MODELS_DIR = os.path.join(BASE_DIR, "saved_models")


def load_scaler():
    scaler_path = os.path.join(MODELS_DIR, "scaler_stats.json")
    if not os.path.exists(scaler_path):
        return None
    with open(scaler_path, "r", encoding="utf-8") as f:
        stats = json.load(f)
    feat_mean = np.asarray(stats["feature_mean"], dtype=np.float32).reshape(-1)
    feat_std = np.asarray(stats["feature_std"], dtype=np.float32).reshape(-1)
    feat_std = np.where(feat_std < 1e-6, 1.0, feat_std)
    target_mean = float(stats["target_mean"])
    target_std = (
        float(stats["target_std"]) if float(stats["target_std"]) >= 1e-6 else 1.0
    )
    return feat_mean, feat_std, target_mean, target_std


def build_edge_index(adj_df):
    vals = adj_df.values
    src, dst = np.where((vals == 1) & (~np.eye(len(vals), dtype=bool)))
    return torch.tensor(np.vstack([src, dst]), dtype=torch.long)


def build_stream_tensors(df, seq_len=8):
    df = df.sort_values(["Ward_ID", "Week"]).copy()
    if "Rainfall_roll_4w" not in df.columns:
        df["Rainfall_roll_4w"] = df.groupby("Ward_ID")["Rainfall"].transform(
            lambda s: s.rolling(4, min_periods=1).mean()
        )

    weeks_list = sorted(df["Week"].unique())
    num_weeks = len(weeks_list)
    num_wards = df["Ward_ID"].nunique()

    features = np.zeros((num_weeks, num_wards, 4), dtype=np.float32)
    targets = np.zeros((num_weeks, num_wards), dtype=np.float32)

    for idx, w in enumerate(weeks_list):
        w_data = df[df["Week"] == w].sort_values("Ward_ID")
        features[idx] = w_data[
            ["Dengue_Cases", "Temp", "Rainfall_roll_4w", "Fogging_Executed"]
        ].to_numpy(dtype=np.float32)
        targets[idx] = w_data["Dengue_Cases"].to_numpy(dtype=np.float32)

    X_windows, Y_windows = [], []
    for i in range(num_weeks - seq_len - 4):
        X_windows.append(features[i : i + seq_len])
        Y_windows.append(
            np.stack([targets[i + 8], targets[i + 9], targets[i + 11]], axis=1)
        )

    return (
        np.asarray(X_windows, dtype=np.float32),
        np.asarray(Y_windows, dtype=np.float32),
        weeks_list,
    )


def run_drift_detection(z_threshold=2.0, window_size=8, beta=0.5):
    anomaly_path = os.path.join(DATA_DIR, "anomaly_data.csv")
    adj_path = os.path.join(DATA_DIR, "adjacency_matrix.csv")
    model_path = os.path.join(MODELS_DIR, "stgnn_base.pt")

    anomaly_df = pd.read_csv(anomaly_path)
    adj_df = pd.read_csv(adj_path, index_col=0)
    edge_index = build_edge_index(adj_df)

    model = AdaptiveSTGNN(num_node_features=4, hidden_size=64)
    model.load_state_dict(torch.load(model_path, weights_only=True))
    model.eval()

    scaler = load_scaler()
    X_raw, Y_raw, weeks_list = build_stream_tensors(anomaly_df, seq_len=8)

    if scaler is not None:
        feat_mean, feat_std, target_mean, target_std = scaler
        X_in = (X_raw - feat_mean) / feat_std
    else:
        target_mean, target_std = 0.0, 1.0
        X_in = X_raw

    X_tensor = torch.tensor(X_in, dtype=torch.float32)
    Y_tensor = torch.tensor(Y_raw, dtype=torch.float32)

    criterion = nn.MSELoss()
    residuals = []
    z_scores = []
    drift_detected = False
    trigger_week = None

    print("\n--- Monitoring Outbreak Stream (Residual Z-Score Drift Logic) ---")
    with torch.no_grad():
        for step in range(len(X_tensor)):
            pred_scaled = model(X_tensor[step], edge_index).numpy()
            pred_cases = (
                np.clip(pred_scaled * target_std + target_mean, 0.0, None)
                if scaler is not None
                else np.clip(pred_scaled, 0.0, None)
            )
            mse = float(criterion(torch.tensor(pred_cases), Y_tensor[step]).item())
            residuals.append(mse)

            if len(residuals) > window_size:
                hist = np.asarray(residuals[-(window_size + 1) : -1], dtype=np.float32)
                mu = float(hist.mean())
                sigma = max(float(hist.std()), 1e-3)
                z_score = (mse - mu) / sigma
            elif len(residuals) > 1:
                hist = np.asarray(residuals[:-1], dtype=np.float32)
                mu = float(hist.mean())
                sigma = max(float(hist.std()), 1e-3)
                z_score = (mse - mu) / sigma
            else:
                z_score = 0.0

            z_scores.append(z_score)
            current_week = int(weeks_list[step + 8])

            if abs(z_score) > z_threshold:
                if not drift_detected:
                    drift_detected = True
                    trigger_week = current_week
                print(
                    f"[ALERT] Week {current_week}: MSE={mse:.2f} | Z={z_score:.2f} (> {z_threshold})"
                )
            else:
                print(f"Week {current_week}: MSE={mse:.2f} | Z={z_score:.2f} [Nominal]")

    max_abs_z = float(np.max(np.abs(z_scores))) if z_scores else 0.0
    severity = max(0.0, max_abs_z - z_threshold)
    recommended_lambda = float(np.clip(500.0 / (1.0 + beta * severity), 50.0, 500.0))

    report = {
        "drift_detected": drift_detected,
        "trigger_week": trigger_week,
        "z_threshold": z_threshold,
        "window_size": window_size,
        "max_abs_z_score": round(max_abs_z, 3),
        "severity": round(severity, 3),
        "recommended_ewc_lambda": round(recommended_lambda, 2),
        "mean_residual_mse": round(float(np.mean(residuals)), 3) if residuals else 0.0,
    }

    os.makedirs(MODELS_DIR, exist_ok=True)
    report_path = os.path.join(MODELS_DIR, "drift_report.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    if drift_detected:
        print(
            f"\n[ACTION] Drift triggered at Week {trigger_week} "
            f"(severity={severity:.2f}, lambda_eff={recommended_lambda:.1f})."
        )
    print(f"[REPORT] Saved drift report to {report_path}")
    return report


if __name__ == "__main__":
    run_drift_detection()
