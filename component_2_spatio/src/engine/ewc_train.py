import json
import os
import sys

import numpy as np
import pandas as pd
import torch
from torch import nn

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
sys.path.append(os.path.join(BASE_DIR, "src"))

from engine.detect_drift import (
    build_edge_index,
    build_stream_tensors,
    load_scaler,
    run_drift_detection,
)
from engine.stgnn_model import AdaptiveSTGNN

DATA_DIR = os.path.join(BASE_DIR, "data")
MODELS_DIR = os.path.join(BASE_DIR, "saved_models")


def build_scaled_tensors(df, scaler):
    X_raw, Y_raw, _ = build_stream_tensors(df, seq_len=8)
    if scaler is not None:
        feat_mean, feat_std, target_mean, target_std = scaler
        X_scaled = (X_raw - feat_mean) / feat_std
        Y_scaled = (Y_raw - target_mean) / target_std
    else:
        X_scaled, Y_scaled = X_raw, Y_raw
    return (
        torch.tensor(X_scaled, dtype=torch.float32),
        torch.tensor(Y_scaled, dtype=torch.float32),
    )


class AdaptiveEWC:
    def __init__(self, model, dataset, edge_index):
        self.model = model
        self.edge_index = edge_index
        self.params = {
            n: p.clone().detach()
            for n, p in model.named_parameters()
            if p.requires_grad
        }
        self.fisher = self._compute_fisher(dataset)

    def _compute_fisher(self, dataset):
        fisher = {
            n: torch.zeros_like(p)
            for n, p in self.model.named_parameters()
            if p.requires_grad
        }
        self.model.eval()
        criterion = nn.MSELoss()
        X_data, Y_data = dataset

        for i in range(len(X_data)):
            self.model.zero_grad()
            out = self.model(X_data[i], self.edge_index)
            loss = criterion(out, Y_data[i])
            loss.backward()
            for n, p in self.model.named_parameters():
                if p.grad is not None:
                    fisher[n] += p.grad.data.pow(2) / max(len(X_data), 1)
        return fisher

    def penalty(self, new_model):
        loss = torch.tensor(0.0, device=self.edge_index.device)
        for n, p in new_model.named_parameters():
            if p.requires_grad and n in self.fisher:
                loss = loss + (self.fisher[n] * (p - self.params[n]).pow(2)).sum()
        return loss


def evaluate_scaled_mse(model, X, Y, edge_index):
    model.eval()
    criterion = nn.MSELoss()
    losses = []
    with torch.no_grad():
        for i in range(len(X)):
            out = model(X[i], edge_index)
            losses.append(float(criterion(out, Y[i]).item()))
    return float(np.mean(losses))


def load_or_compute_drift_report():
    report_path = os.path.join(MODELS_DIR, "drift_report.json")
    if os.path.exists(report_path):
        with open(report_path, "r", encoding="utf-8") as f:
            return json.load(f)
    return run_drift_detection()


def main():
    adj_df = pd.read_csv(os.path.join(DATA_DIR, "adjacency_matrix.csv"), index_col=0)
    base_df = pd.read_csv(os.path.join(DATA_DIR, "spatio_temporal_data.csv"))
    anomaly_df = pd.read_csv(os.path.join(DATA_DIR, "anomaly_data.csv"))
    edge_index = build_edge_index(adj_df)

    drift_report = load_or_compute_drift_report()
    severity = float(drift_report.get("severity", 0.0))

    scaler = load_scaler()
    X_base, Y_base = build_scaled_tensors(base_df, scaler)
    X_anom, Y_anom = build_scaled_tensors(anomaly_df, scaler)

    model = AdaptiveSTGNN(num_node_features=4, hidden_size=64)
    model_path = os.path.join(MODELS_DIR, "stgnn_base.pt")
    model.load_state_dict(torch.load(model_path, weights_only=True))

    pre_base_mse = evaluate_scaled_mse(model, X_base, Y_base, edge_index)
    pre_anom_mse = evaluate_scaled_mse(model, X_anom, Y_anom, edge_index)

    shift_ratio = pre_anom_mse / max(pre_base_mse, 1e-6)
    base_lambda = 500.0
    beta = 0.5
    severity_scaled_lambda = base_lambda / (1.0 + beta * severity)
    ewc_lambda = float(
        np.clip(severity_scaled_lambda / max(shift_ratio, 1.0), 50.0, 500.0)
    )

    print("\n[INFO] Computing Fisher Information Matrix on Historical Data...")
    ewc = AdaptiveEWC(model, (X_base, Y_base), edge_index)

    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-4)
    criterion = nn.MSELoss()

    print(
        f"[INFO] Adaptive EWC Retraining (severity={severity:.2f}, shift_ratio={shift_ratio:.2f}, lambda={ewc_lambda:.1f})..."
    )
    epochs = 60
    for epoch in range(epochs):
        model.train()
        total_loss = 0.0
        for i in range(len(X_anom)):
            optimizer.zero_grad()
            out = model(X_anom[i], edge_index)
            task_loss = criterion(out, Y_anom[i])
            loss = task_loss + ewc_lambda * ewc.penalty(model)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
            optimizer.step()
            total_loss += float(task_loss.item())

        if (epoch + 1) % 15 == 0:
            print(
                f"Epoch {epoch + 1:02d}/{epochs} | Task MSE: {total_loss / len(X_anom):.4f}"
            )

    post_base_mse = evaluate_scaled_mse(model, X_base, Y_base, edge_index)
    post_anom_mse = evaluate_scaled_mse(model, X_anom, Y_anom, edge_index)

    print("\n--- Before vs. After Adaptive EWC (Scaled MSE) ---")
    print(f"Historical Baseline MSE : {pre_base_mse:.4f} -> {post_base_mse:.4f}")
    print(f"Anomaly Stream MSE    : {pre_anom_mse:.4f} -> {post_anom_mse:.4f}")

    adapted_save_path = os.path.join(MODELS_DIR, "stgnn_adapted_ewc.pt")
    torch.save(model.state_dict(), adapted_save_path)
    print(f"[SUCCESS] Saved adapted weights to {adapted_save_path}")


if __name__ == "__main__":
    main()
