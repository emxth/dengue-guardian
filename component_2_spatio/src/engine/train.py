import json
import os
import sys

import numpy as np
import pandas as pd
import torch
from sklearn.metrics import mean_absolute_error, mean_squared_error
from torch import nn

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
sys.path.append(os.path.join(BASE_DIR, "src"))

from engine.stgnn_model import AdaptiveSTGNN

DATA_DIR = os.path.join(BASE_DIR, "data")
MODELS_DIR = os.path.join(BASE_DIR, "saved_models")
os.makedirs(MODELS_DIR, exist_ok=True)

data_df = pd.read_csv(os.path.join(DATA_DIR, "fused_stgnn_tensor.csv"))
adj_df = pd.read_csv(os.path.join(DATA_DIR, "adjacency_matrix.csv"), index_col=0)

# 1. Graph Edge Index
source_nodes, target_nodes = np.where(adj_df.values == 1)
edge_index = torch.tensor(np.array([source_nodes, target_nodes]), dtype=torch.long)

# 2. Build (Weeks, Wards, 4) Feature Tensor & Targets
data_df["Date"] = pd.to_datetime(data_df["Date"])
data_df = data_df.sort_values(["Ward_Name", "Date"])

wards = sorted(data_df["Ward_Name"].unique())
num_wards = len(wards)
dates = sorted(data_df["Date"].unique())
num_weeks = len(dates)

SEQ_LEN = 8
HORIZONS = [1, 2, 4]

features = np.zeros((num_weeks, num_wards, 4), dtype=np.float32)
targets = np.zeros((num_weeks, num_wards), dtype=np.float32)

for w_idx, ward in enumerate(wards):
    ward_df = data_df[data_df["Ward_Name"] == ward].set_index("Date").reindex(dates)
    cases = ward_df["Cases"].ffill().bfill().fillna(0.0).to_numpy(dtype=np.float32)
    temp = ward_df["Temp"].ffill().bfill().fillna(27.0).to_numpy(dtype=np.float32)
    rain = (
        ward_df["Rainfall_roll_4w"].to_numpy(dtype=np.float32)
        if "Rainfall_roll_4w" in ward_df.columns
        else ward_df["Rainfall"].ffill().bfill().fillna(0.0).to_numpy(dtype=np.float32)
    )
    fog = (
        ward_df["Fogging_Executed"].fillna(0.0).to_numpy(dtype=np.float32)
        if "Fogging_Executed" in ward_df.columns
        else np.zeros(num_weeks, dtype=np.float32)
    )

    features[:, w_idx, 0] = cases
    features[:, w_idx, 1] = temp
    features[:, w_idx, 2] = rain
    features[:, w_idx, 3] = fog
    targets[:, w_idx] = cases

# Guardrail: fail fast if target series has no signal/variance
if float(targets.std()) < 1e-6 or float(targets.max()) == 0.0:
    raise ValueError(
        "Target 'Cases' tensor is all zeros or constant. Fix data_fusion.py before training."
    )

# 3. Chronological Train / Test Split Before Scaling (No Leakage)
split_week = max(SEQ_LEN + max(HORIZONS) + 1, int(num_weeks * 0.8))

feat_mean = features[:split_week].mean(axis=(0, 1), keepdims=True)
feat_std = np.where(
    features[:split_week].std(axis=(0, 1), keepdims=True) < 1e-6,
    1.0,
    features[:split_week].std(axis=(0, 1), keepdims=True),
)

target_mean = float(targets[:split_week].mean())
target_std = (
    float(targets[:split_week].std())
    if float(targets[:split_week].std()) >= 1e-6
    else 1.0
)

features_scaled = (features - feat_mean) / feat_std
targets_scaled = (targets - target_mean) / target_std

# 4. Rolling Windows
X_windows, Y_windows = [], []
for w in range(num_weeks - SEQ_LEN - max(HORIZONS) + 1):
    X_windows.append(features_scaled[w : w + SEQ_LEN])
    y_step = np.stack(
        [
            targets_scaled[w + SEQ_LEN + 0],  # 1-week ahead
            targets_scaled[w + SEQ_LEN + 1],  # 2-weeks ahead
            targets_scaled[w + SEQ_LEN + 3],  # 4-weeks ahead
        ],
        axis=1,
    )
    Y_windows.append(y_step)

if not X_windows:
    raise ValueError(
        f"Not enough weeks ({num_weeks}) to create rolling windows for SEQ_LEN={SEQ_LEN} and HORIZONS={HORIZONS}."
    )

X_tensor = torch.tensor(np.array(X_windows), dtype=torch.float32)
Y_tensor = torch.tensor(np.array(Y_windows), dtype=torch.float32)

train_size = max(1, int(len(X_tensor) * 0.8))
X_train, Y_train = X_tensor[:train_size], Y_tensor[:train_size]
X_test, Y_test = X_tensor[train_size:], Y_tensor[train_size:]
if len(X_test) == 0:
    X_test, Y_test = X_train, Y_train

# 5. Train Model
torch.manual_seed(42)
model = AdaptiveSTGNN(num_node_features=4, hidden_size=64)
optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-4)
scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=150)
criterion = nn.SmoothL1Loss()

epochs = 150
print("\n[INFO] Training Scaled Multi-Horizon STGNN...")
for epoch in range(epochs):
    model.train()
    total_loss = 0.0
    for i in range(len(X_train)):
        optimizer.zero_grad()
        preds = model(X_train[i], edge_index)
        loss = criterion(preds, Y_train[i])
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
        optimizer.step()
        total_loss += loss.item()
    scheduler.step()

    if (epoch + 1) % 25 == 0:
        print(
            f"Epoch {epoch + 1:03d}/{epochs} | Scaled Huber Loss: {total_loss / len(X_train):.4f}"
        )

# 6. Evaluate in Original Case Units
model.eval()
all_preds, all_actuals = [], []
with torch.no_grad():
    for i in range(len(X_test)):
        pred = model(X_test[i], edge_index).numpy() * target_std + target_mean
        actual = Y_test[i].numpy() * target_std + target_mean
        all_preds.append(np.clip(pred, 0.0, None))
        all_actuals.append(np.clip(actual, 0.0, None))

all_preds = np.array(all_preds)
all_actuals = np.array(all_actuals)

print("\n[BENCHMARK] Evaluation on Test Split (Original Case Units):")
for idx, horizon in enumerate(HORIZONS):
    preds_h = all_preds[:, :, idx].flatten()
    actuals_h = all_actuals[:, :, idx].flatten()
    rmse = float(np.sqrt(mean_squared_error(actuals_h, preds_h)))
    mae = float(mean_absolute_error(actuals_h, preds_h))
    non_zero = actuals_h > 0
    mape = (
        float(
            np.mean(
                np.abs((actuals_h[non_zero] - preds_h[non_zero]) / actuals_h[non_zero])
            )
            * 100
        )
        if np.any(non_zero)
        else 0.0
    )
    print(
        f"Horizon {horizon}w -> RMSE: {rmse:.2f} | MAE: {mae:.2f} | MAPE: {mape:.1f}%"
    )

# 7. Save Weights + Scaler Stats
model_save_path = os.path.join(MODELS_DIR, "stgnn_base.pt")
torch.save(model.state_dict(), model_save_path)

scaler_path = os.path.join(MODELS_DIR, "scaler_stats.json")
with open(scaler_path, "w", encoding="utf-8") as f:
    json.dump(
        {
            "wards": wards,
            "feature_mean": feat_mean.reshape(-1).tolist(),
            "feature_std": feat_std.reshape(-1).tolist(),
            "target_mean": target_mean,
            "target_std": target_std,
        },
        f,
        indent=2,
    )

print(f"\n[SUCCESS] Saved {model_save_path} and {scaler_path}")
