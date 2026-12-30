import json
import os
import sys
from typing import Any

import matplotlib.pyplot as plt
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
REPORTS_DIR = os.path.join(BASE_DIR, "reports", "figures")
TABLES_DIR = os.path.join(BASE_DIR, "reports", "tables")

SEQ_LEN = 8
HORIZONS = [1, 2, 4]
HORIZON_LABELS = ["1-Week (7d)", "2-Week (14d)", "4-Week (28d)"]


def configure_publication_style() -> None:
    plt.rcParams.update(
        {
            "figure.dpi": 150,
            "savefig.dpi": 300,
            "font.size": 10,
            "axes.titlesize": 11,
            "axes.labelsize": 10,
            "legend.fontsize": 8.5,
            "xtick.labelsize": 9,
            "ytick.labelsize": 9,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": True,
            "grid.alpha": 0.25,
            "grid.linestyle": "--",
        }
    )


def load_scaler() -> dict[str, Any]:
    path = os.path.join(MODELS_DIR, "scaler_stats.json")
    if not os.path.exists(path):
        return {
            "feature_mean": np.zeros(4, dtype=np.float32),
            "feature_std": np.ones(4, dtype=np.float32),
            "target_mean": 0.0,
            "target_std": 1.0,
        }
    with open(path, "r", encoding="utf-8") as f:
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
    }


def build_edge_index(adj_df: pd.DataFrame) -> torch.Tensor:
    vals = adj_df.values
    src, dst = np.where((vals == 1) & (~np.eye(len(vals), dtype=bool)))
    if len(src) == 0:
        src, dst = np.where(vals == 1)
    return torch.tensor(np.vstack([src, dst]), dtype=torch.long)


def build_fused_windows(scaler: dict[str, Any]):
    fused_path = os.path.join(DATA_DIR, "fused_stgnn_tensor.csv")
    adj_path = os.path.join(DATA_DIR, "adjacency_matrix.csv")
    df = pd.read_csv(fused_path)
    adj_df = pd.read_csv(adj_path, index_col=0)

    wards = list(adj_df.columns)
    edge_index = build_edge_index(adj_df)

    df["Date"] = pd.to_datetime(df["Date"])
    df = df.sort_values(["Ward_Name", "Date"])
    dates = sorted(df["Date"].unique())
    num_weeks = len(dates)
    num_wards = len(wards)

    features = np.zeros((num_weeks, num_wards, 4), dtype=np.float32)
    targets = np.zeros((num_weeks, num_wards), dtype=np.float32)

    for w_idx, ward in enumerate(wards):
        w_df = df[df["Ward_Name"] == ward].set_index("Date").reindex(dates)
        cases = w_df["Cases"].ffill().bfill().fillna(0.0).to_numpy(dtype=np.float32)
        temp = w_df["Temp"].ffill().bfill().fillna(27.0).to_numpy(dtype=np.float32)
        rain = (
            w_df["Rainfall_roll_4w"].to_numpy(dtype=np.float32)
            if "Rainfall_roll_4w" in w_df.columns
            else w_df["Rainfall"].ffill().bfill().fillna(0.0).to_numpy(dtype=np.float32)
        )
        fog = (
            w_df["Fogging_Executed"].fillna(0.0).to_numpy(dtype=np.float32)
            if "Fogging_Executed" in w_df.columns
            else np.zeros(num_weeks, dtype=np.float32)
        )
        features[:, w_idx, 0] = cases
        features[:, w_idx, 1] = temp
        features[:, w_idx, 2] = rain
        features[:, w_idx, 3] = fog
        targets[:, w_idx] = cases

    features_scaled = (features - scaler["feature_mean"]) / scaler["feature_std"]
    targets_scaled = (targets - scaler["target_mean"]) / scaler["target_std"]

    X_s, Y_s, Y_raw, last_cases_raw = [], [], [], []
    for w in range(num_weeks - SEQ_LEN - max(HORIZONS) + 1):
        X_s.append(features_scaled[w : w + SEQ_LEN])
        Y_s.append(
            np.stack(
                [
                    targets_scaled[w + SEQ_LEN + 0],
                    targets_scaled[w + SEQ_LEN + 1],
                    targets_scaled[w + SEQ_LEN + 3],
                ],
                axis=1,
            )
        )
        Y_raw.append(
            np.stack(
                [
                    targets[w + SEQ_LEN + 0],
                    targets[w + SEQ_LEN + 1],
                    targets[w + SEQ_LEN + 3],
                ],
                axis=1,
            )
        )
        last_cases_raw.append(targets[w + SEQ_LEN - 1])

    X_t = torch.tensor(np.asarray(X_s, dtype=np.float32))
    Y_t = torch.tensor(np.asarray(Y_s, dtype=np.float32))
    Y_raw_arr = np.asarray(Y_raw, dtype=np.float32)
    last_cases_arr = np.asarray(last_cases_raw, dtype=np.float32)

    split = max(1, int(len(X_t) * 0.8))
    return (
        wards,
        edge_index,
        dates[SEQ_LEN : SEQ_LEN + len(X_t)],
        X_t[:split],
        Y_t[:split],
        X_t[split:],
        Y_t[split:],
        Y_raw_arr[split:],
        last_cases_arr[split:],
    )


class TemporalLSTMBaseline(nn.Module):
    def __init__(self, num_features: int = 4, hidden_size: int = 64):
        super().__init__()
        self.lstm = nn.LSTM(num_features, hidden_size, batch_first=True)
        self.head = nn.Linear(hidden_size, 3)

    def forward(self, x_seq: torch.Tensor) -> torch.Tensor:
        # x_seq: (SEQ_LEN, Wards, Features) -> (Wards, SEQ_LEN, Features)
        out, _ = self.lstm(x_seq.permute(1, 0, 2))
        return F_relu_safe(self.head(out[:, -1, :]))


def F_relu_safe(t: torch.Tensor) -> torch.Tensor:
    return torch.clamp(t, min=0.0)


def train_lstm_baseline(
    X_train: torch.Tensor, Y_train: torch.Tensor, epochs: int = 80
) -> TemporalLSTMBaseline:
    torch.manual_seed(42)
    lstm_model = TemporalLSTMBaseline(num_features=X_train.shape[-1], hidden_size=64)
    opt = torch.optim.AdamW(lstm_model.parameters(), lr=1e-3, weight_decay=1e-4)
    loss_fn = nn.SmoothL1Loss()

    for _ in range(epochs):
        lstm_model.train()
        for i in range(len(X_train)):
            opt.zero_grad()
            pred = lstm_model(X_train[i])
            loss = loss_fn(pred, Y_train[i])
            loss.backward()
            torch.nn.utils.clip_grad_norm_(lstm_model.parameters(), 1.0)
            opt.step()
    lstm_model.eval()
    return lstm_model


def compute_metrics(preds_raw: np.ndarray, actuals_raw: np.ndarray) -> dict[str, float]:
    p = np.clip(preds_raw, 0.0, None)
    a = np.clip(actuals_raw, 0.0, None)
    rmse = float(np.sqrt(mean_squared_error(a.reshape(-1), p.reshape(-1))))
    mae = float(mean_absolute_error(a.reshape(-1), p.reshape(-1)))
    mask = a > 0
    mape = (
        float(np.mean(np.abs((a[mask] - p[mask]) / a[mask])) * 100.0)
        if np.any(mask)
        else 0.0
    )
    return {"rmse": rmse, "mae": mae, "mape": mape}


def save_fig(fig: plt.Figure, stem: str) -> None:
    os.makedirs(REPORTS_DIR, exist_ok=True)
    png_path = os.path.join(REPORTS_DIR, f"{stem}.png")
    pdf_path = os.path.join(REPORTS_DIR, f"{stem}.pdf")
    fig.savefig(png_path, bbox_inches="tight")
    fig.savefig(pdf_path, bbox_inches="tight")
    plt.close(fig)
    print(f"[FIG] Saved {png_path} and {pdf_path}")


def plot_forecast_mc_dropout(
    test_dates: list,
    wards: list[str],
    actuals_14d: np.ndarray,
    mean_14d: np.ndarray,
    std_14d: np.ndarray,
) -> None:
    ward_idx = 0  # Representative ward (e.g., Malabe / index 0)
    x = np.arange(len(actuals_14d))
    actual = actuals_14d[:, ward_idx]
    mean = mean_14d[:, ward_idx]
    ci = 1.96 * std_14d[:, ward_idx]

    fig, ax = plt.subplots(figsize=(8.5, 4.2))
    ax.plot(x, actual, marker="o", linewidth=2, label="Observed / Reference Cases")
    ax.plot(x, mean, marker="s", linewidth=2, label="Adaptive STGNN (14-Day Mean)")
    ax.fill_between(
        x,
        np.clip(mean - ci, 0.0, None),
        mean + ci,
        alpha=0.22,
        label="95% MC Dropout CI",
    )
    ax.set_title(
        f"14-Day Forecast & Uncertainty Quantification ({wards[ward_idx]} — C2 Test Split)"
    )
    ax.set_xlabel("Test Window Index (Weekly Steps)")
    ax.set_ylabel("Dengue Cases")
    ax.legend(frameon=True)
    save_fig(fig, "fig1_forecast_mcdropout_14d")


def plot_model_comparison(rows: list[dict[str, Any]]) -> None:
    df_m = pd.DataFrame(rows)
    models = df_m["model"].tolist()
    x = np.arange(len(models))
    width = 0.36

    fig, ax = plt.subplots(figsize=(8.2, 4.2))
    ax.bar(x - width / 2, df_m["rmse_14d"], width, label="14-Day RMSE")
    ax.bar(x + width / 2, df_m["mae_14d"], width, label="14-Day MAE")
    ax.set_xticks(x)
    ax.set_xticklabels(models, rotation=15, ha="right")
    ax.set_ylabel("Error (Cases)")
    ax.set_title("Baseline & Ablation Comparison (14-Day Horizon, Lower is Better)")
    ax.legend(frameon=True)
    save_fig(fig, "fig2_model_comparison_14d")


def plot_drift_and_edge_weights(
    edge_index: torch.Tensor, scaler: dict[str, Any]
) -> None:
    anom_path = os.path.join(DATA_DIR, "anomaly_data.csv")
    report_path = os.path.join(MODELS_DIR, "drift_report.json")
    if not os.path.exists(anom_path):
        return

    anom_df = pd.read_csv(anom_path)
    weeks = sorted(anom_df["Week"].unique())
    model = AdaptiveSTGNN(num_node_features=4, hidden_size=64)
    model.load_state_dict(
        torch.load(os.path.join(MODELS_DIR, "stgnn_base.pt"), weights_only=True)
    )
    model.eval()

    # Compute mean dynamic edge weight across the anomaly stream
    edge_weights_mean = []
    residuals = []
    num_wards = anom_df["Ward_ID"].nunique()

    feat_seq = []
    targ_seq = []
    for w in weeks:
        wd = anom_df[anom_df["Week"] == w].sort_values("Ward_ID")
        rain_roll = wd["Rainfall"].to_numpy(dtype=np.float32)
        f = np.stack(
            [
                wd["Dengue_Cases"].to_numpy(dtype=np.float32),
                wd["Temp"].to_numpy(dtype=np.float32),
                rain_roll,
                wd["Fogging_Executed"].to_numpy(dtype=np.float32),
            ],
            axis=1,
        )
        feat_seq.append(f)
        targ_seq.append(wd["Dengue_Cases"].to_numpy(dtype=np.float32))

    feat_arr = (
        np.asarray(feat_seq, dtype=np.float32) - scaler["feature_mean"]
    ) / scaler["feature_std"]
    targ_arr = np.asarray(targ_seq, dtype=np.float32)

    with torch.no_grad():
        for i in range(len(weeks) - SEQ_LEN - 4):
            xw = torch.tensor(feat_arr[i : i + SEQ_LEN], dtype=torch.float32)
            ew = model.compute_dynamic_edge_weight(xw[-1], edge_index).cpu().numpy()
            edge_weights_mean.append(float(np.mean(ew)))
            pred = (
                model(xw, edge_index).cpu().numpy() * scaler["target_std"]
                + scaler["target_mean"]
            )
            y_true = np.stack(
                [targ_arr[i + 8], targ_arr[i + 9], targ_arr[i + 11]], axis=1
            )
            residuals.append(float(np.mean((pred - y_true) ** 2)))

    trigger_week = None
    if os.path.exists(report_path):
        with open(report_path, "r", encoding="utf-8") as f:
            trigger_week = json.load(f).get("trigger_week")

    x_weeks = weeks[SEQ_LEN : SEQ_LEN + len(residuals)]
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8.5, 5.4), sharex=True)

    ax1.plot(x_weeks, residuals, color="#c0392b", linewidth=1.8, label="Residual MSE")
    if trigger_week is not None:
        ax1.axvline(
            trigger_week,
            color="#1f2937",
            linestyle="--",
            linewidth=1.4,
            label=f"Drift Trigger (Week {trigger_week})",
        )
    ax1.set_ylabel("Residual MSE")
    ax1.set_title("Residual Concept Drift & Climate-Weighted Dynamic Adjacency Trace")
    ax1.legend(frameon=True)

    ax2.plot(
        x_weeks,
        edge_weights_mean,
        color="#0f766e",
        linewidth=1.8,
        label="Mean Dynamic Edge Weight",
    )
    ax2.set_xlabel("Anomaly Stream Week")
    ax2.set_ylabel("Edge Weight")
    ax2.legend(frameon=True)
    save_fig(fig, "fig3_drift_dynamic_adjacency")


def plot_ewc_retention() -> None:
    # Reported before/after scaled MSE values from ewc_train.py (synthetic stress stream)
    splits = ["Historical Baseline\n(Retention)", "Anomaly Stream\n(Adaptation)"]
    before = [3.8060, 185.2449]
    after = [3.6403, 76.9899]

    x = np.arange(len(splits))
    width = 0.34
    fig, ax = plt.subplots(figsize=(7.6, 4.0))
    ax.bar(x - width / 2, before, width, label="Before Adaptive EWC (stgnn_base.pt)")
    ax.bar(
        x + width / 2, after, width, label="After Adaptive EWC (stgnn_adapted_ewc.pt)"
    )
    ax.set_yscale("log")
    ax.set_xticks(x)
    ax.set_xticklabels(splits)
    ax.set_ylabel("Scaled MSE (Log Scale)")
    ax.set_title("EWC Stability–Plasticity Trade-Off (Synthetic Stress Stream)")
    ax.legend(frameon=True)
    save_fig(fig, "fig4_ewc_stability_plasticity")


def main() -> None:
    configure_publication_style()
    scaler = load_scaler()
    (
        wards,
        edge_index,
        test_dates,
        X_train,
        Y_train,
        X_test,
        Y_test,
        Y_test_raw,
        last_cases_raw,
    ) = build_fused_windows(scaler)

    # 1. Persistence baseline
    pers_preds = np.repeat(last_cases_raw[:, :, None], 3, axis=2)
    pers_14d = compute_metrics(pers_preds[:, :, 1], Y_test_raw[:, :, 1])

    # 2. Temporal LSTM baseline
    lstm_model = train_lstm_baseline(X_train, Y_train, epochs=80)
    lstm_preds_raw = []
    with torch.no_grad():
        for i in range(len(X_test)):
            p = (
                lstm_model(X_test[i]).cpu().numpy() * scaler["target_std"]
                + scaler["target_mean"]
            )
            lstm_preds_raw.append(np.clip(p, 0.0, None))
    lstm_preds_arr = np.asarray(lstm_preds_raw, dtype=np.float32)
    lstm_14d = compute_metrics(lstm_preds_arr[:, :, 1], Y_test_raw[:, :, 1])

    # 3. Adaptive STGNN (Base) + MC Dropout
    base_model = AdaptiveSTGNN(num_node_features=4, hidden_size=64)
    base_model.load_state_dict(
        torch.load(os.path.join(MODELS_DIR, "stgnn_base.pt"), weights_only=True)
    )
    base_model.eval()

    stgnn_mean_raw, stgnn_std_raw = [], []
    for i in range(len(X_test)):
        m_s, s_s = base_model.predict_with_uncertainty(X_test[i], edge_index, n_iter=30)
        m_raw = np.clip(
            m_s.cpu().numpy() * scaler["target_std"] + scaler["target_mean"], 0.0, None
        )
        s_raw = s_s.cpu().numpy() * scaler["target_std"]
        stgnn_mean_raw.append(m_raw)
        stgnn_std_raw.append(s_raw)
    stgnn_mean_arr = np.asarray(stgnn_mean_raw, dtype=np.float32)
    stgnn_std_arr = np.asarray(stgnn_std_raw, dtype=np.float32)
    stgnn_14d = compute_metrics(stgnn_mean_arr[:, :, 1], Y_test_raw[:, :, 1])

    # 4. Adaptive STGNN + EWC (if present)
    rows = [
        {
            "model": "Persistence",
            "rmse_14d": pers_14d["rmse"],
            "mae_14d": pers_14d["mae"],
            "mape_14d": pers_14d["mape"],
        },
        {
            "model": "LSTM (No Graph)",
            "rmse_14d": lstm_14d["rmse"],
            "mae_14d": lstm_14d["mae"],
            "mape_14d": lstm_14d["mape"],
        },
        {
            "model": "Adaptive STGNN (Base)",
            "rmse_14d": stgnn_14d["rmse"],
            "mae_14d": stgnn_14d["mae"],
            "mape_14d": stgnn_14d["mape"],
        },
    ]

    adapted_path = os.path.join(MODELS_DIR, "stgnn_adapted_ewc.pt")
    if os.path.exists(adapted_path):
        ewc_model = AdaptiveSTGNN(num_node_features=4, hidden_size=64)
        ewc_model.load_state_dict(torch.load(adapted_path, weights_only=True))
        ewc_model.eval()
        ewc_preds = []
        with torch.no_grad():
            for i in range(len(X_test)):
                p = (
                    ewc_model(X_test[i], edge_index).cpu().numpy()
                    * scaler["target_std"]
                    + scaler["target_mean"]
                )
                ewc_preds.append(np.clip(p, 0.0, None))
        ewc_arr = np.asarray(ewc_preds, dtype=np.float32)
        ewc_14d = compute_metrics(ewc_arr[:, :, 1], Y_test_raw[:, :, 1])
        rows.append(
            {
                "model": "Adaptive STGNN + EWC",
                "rmse_14d": ewc_14d["rmse"],
                "mae_14d": ewc_14d["mae"],
                "mape_14d": ewc_14d["mape"],
            }
        )

    os.makedirs(TABLES_DIR, exist_ok=True)
    summary_df = pd.DataFrame(rows)
    csv_path = os.path.join(TABLES_DIR, "benchmark_summary.csv")
    json_path = os.path.join(TABLES_DIR, "benchmark_summary.json")
    tex_path = os.path.join(TABLES_DIR, "benchmark_table.tex")

    summary_df.to_csv(csv_path, index=False)
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2)
    with open(tex_path, "w", encoding="utf-8") as f:
        f.write(summary_df.to_latex(index=False, float_format="%.2f"))

    print("\n=== Benchmark Summary (14-Day Horizon) ===")
    print(summary_df.to_string(index=False))

    plot_forecast_mc_dropout(
        test_dates,
        wards,
        Y_test_raw[:, :, 1],
        stgnn_mean_arr[:, :, 1],
        stgnn_std_arr[:, :, 1],
    )
    plot_model_comparison(rows)
    plot_drift_and_edge_weights(edge_index, scaler)
    plot_ewc_retention()


if __name__ == "__main__":
    main()
