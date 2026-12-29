import os

import numpy as np
import pandas as pd

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))


def build_c3_clinical_tensor(excel_path, climate_df, ward_mapping, save_path):
    """Builds the 26-week (Apr–Sep 2026) C3 integration tensor using seasonal 2025 Open-Meteo weather."""
    cases_df = pd.read_excel(excel_path, sheet_name="Case_Notifications")
    insp_df = pd.read_excel(excel_path, sheet_name="Inspection_History")
    comp_df = pd.read_excel(excel_path, sheet_name="Citizen_Complaints")

    for df, col in [
        (cases_df, "notification_date"),
        (insp_df, "inspection_date"),
        (comp_df, "received_date"),
    ]:
        df["Ward_Name"] = df["phi_range"].map(ward_mapping)
        df["Date"] = pd.to_datetime(df[col])

    def to_week_key(series):
        s = pd.to_datetime(series)
        return s.dt.to_period("W-MON").dt.end_time.dt.normalize()

    # 1. Weekly Cases (strictly from Case_Notifications)
    weekly_cases = (
        cases_df.dropna(subset=["Ward_Name"])
        .groupby(["Ward_Name", pd.Grouper(key="Date", freq="W-MON")])
        .size()
        .reset_index(name="Cases")
    )

    # 2. Weekly Inspections & Breeding-Site Rate (from Inspection_History)
    insp_df["breeding_found"] = (insp_df["result"] == "Breeding site found").astype(
        float
    )
    weekly_insp = (
        insp_df.dropna(subset=["Ward_Name"])
        .groupby(["Ward_Name", pd.Grouper(key="Date", freq="W-MON")])
        .agg(
            inspections=("inspection_id", "count"),
            breeding_rate=("breeding_found", "mean"),
        )
        .reset_index()
    )

    # 3. Weekly Citizen Complaints
    weekly_comp = (
        comp_df.dropna(subset=["Ward_Name"])
        .groupby(["Ward_Name", pd.Grouper(key="Date", freq="W-MON")])
        .size()
        .reset_index(name="Complaints")
    )

    # Align 2025-04-01..2025-09-30 Open-Meteo weather to 2026-04-01..2026-09-30 on exact week key
    aligned_climate = climate_df[
        (climate_df["Date"] >= "2025-04-01") & (climate_df["Date"] <= "2025-09-30")
    ].copy()
    aligned_climate["Date"] = (
        (aligned_climate["Date"] + pd.DateOffset(years=1))
        .dt.to_period("W-MON")
        .dt.to_timestamp()
    )
    aligned_climate = aligned_climate.groupby(
        ["Ward_Name", "Date"], as_index=False
    ).agg({"Temp": "mean", "Rainfall": "sum"})
    aligned_climate["date_aligned_climate"] = True

    weekly_cases["Date"] = to_week_key(weekly_cases["Date"])
    weekly_insp["Date"] = to_week_key(weekly_insp["Date"])
    weekly_comp["Date"] = to_week_key(weekly_comp["Date"])

    aligned_climate = climate_df[
        (climate_df["Date"] >= "2025-04-01") & (climate_df["Date"] <= "2025-09-30")
    ].copy()
    aligned_climate["Date"] = to_week_key(
        aligned_climate["Date"] + pd.DateOffset(years=1)
    )
    aligned_climate = aligned_climate.groupby(
        ["Ward_Name", "Date"], as_index=False
    ).agg({"Temp": "mean", "Rainfall": "sum"})
    aligned_climate["date_aligned_climate"] = True

    # Build full ward x week grid from union of clinical dates so no ward drops out
    all_wards = sorted(set(weekly_cases["Ward_Name"]).union(weekly_insp["Ward_Name"]))
    all_dates = sorted(set(weekly_cases["Date"]).union(weekly_insp["Date"]))
    grid = pd.MultiIndex.from_product(
        [all_wards, all_dates], names=["Ward_Name", "Date"]
    ).to_frame(index=False)

    c3_df = (
        grid.merge(weekly_cases, on=["Ward_Name", "Date"], how="left")
        .merge(weekly_insp, on=["Ward_Name", "Date"], how="left")
        .merge(weekly_comp, on=["Ward_Name", "Date"], how="left")
        .merge(aligned_climate, on=["Ward_Name", "Date"], how="left")
        .sort_values(["Ward_Name", "Date"])
        .reset_index(drop=True)
    )

    c3_df[["Cases", "inspections", "breeding_rate", "Complaints"]] = c3_df[
        ["Cases", "inspections", "breeding_rate", "Complaints"]
    ].fillna(0.0)
    c3_df["Temp"] = c3_df.groupby("Ward_Name")["Temp"].transform(
        lambda s: s.ffill().bfill()
    )
    c3_df["Rainfall"] = c3_df["Rainfall"].fillna(0.0)
    c3_df["data_source"] = "C3_SYNTHETIC_CLINICAL_INTEGRATION"
    c3_df.to_csv(save_path, index=False)
    print(f"[SUCCESS] Saved C3 clinical tensor ({c3_df.shape}) to {save_path}")


def fuse_datasets():
    print("--- Multi-Source Data Fusion ---")

    climate_path = os.path.join(BASE_DIR, "data", "live_climate_tensor.csv")
    if not os.path.exists(climate_path):
        raise FileNotFoundError(
            f"Missing {climate_path}. Run climate_connector.py first."
        )

    climate_df = pd.read_csv(climate_path)
    climate_df["Date"] = pd.to_datetime(climate_df["Date"])
    climate_df = climate_df.sort_values(["Ward_Name", "Date"]).reset_index(drop=True)

    # Epidemiological lag features (mosquito breeding & incubation lags)
    climate_df["Rainfall_lag_2w"] = (
        climate_df.groupby("Ward_Name")["Rainfall"].shift(2).fillna(0.0)
    )
    climate_df["Rainfall_roll_4w"] = (
        climate_df.groupby("Ward_Name")["Rainfall"]
        .rolling(4, min_periods=1)
        .mean()
        .reset_index(level=0, drop=True)
    )

    excel_path = os.path.join(
        BASE_DIR, "data", "kaduwela_c3_6_month_synthetic_data.xlsx"
    )
    ward_mapping = {
        "Malabe Range": "Malabe",
        "Battaramulla Range": "Battaramulla",
        "Kaduwela Town Range": "Kaduwela_Town",
        "Athurugiriya Range": "Athurugiriya",
        "Nawagamuwa / Ranala Range": "Koswatta",
    }

    allow_proxy = os.getenv("ALLOW_SYNTHETIC_PROXY", "0") == "1"

    if os.path.exists(excel_path):
        cases_df = pd.read_excel(excel_path, sheet_name="Case_Notifications")
        cases_df["Ward_Name"] = cases_df["phi_range"].map(ward_mapping)
        cases_df["notification_date"] = pd.to_datetime(cases_df["notification_date"])

        weekly_cases = (
            cases_df.dropna(subset=["Ward_Name"])
            .groupby("Ward_Name")
            .resample("W-MON", on="notification_date")
            .size()
            .reset_index(name="Cases")
            .rename(columns={"notification_date": "Date"})
        )

        fused_df = pd.merge(
            climate_df, weekly_cases, on=["Date", "Ward_Name"], how="left"
        )

        overlap_count = int(fused_df["Cases"].notna().sum())
        print(f"[INFO] Overlapping clinical weeks with climate data: {overlap_count}")

        if overlap_count == 0:
            if not allow_proxy:
                raise ValueError(
                    "Zero date overlap between climate_connector dates and "
                    "kaduwela_c3_6_month_synthetic_data.xlsx. Align the date ranges, "
                    "supply a multi-year clinical series, or set ALLOW_SYNTHETIC_PROXY=1 "
                    "only for local pipeline smoke tests."
                )
            print(
                "[WARN] Zero date overlap; generating proxy Cases because ALLOW_SYNTHETIC_PROXY=1."
            )
            rng = np.random.default_rng(42)
            fused_df["Cases"] = np.clip(
                np.round(
                    0.18 * fused_df["Rainfall_roll_4w"]
                    + rng.normal(5, 2, len(fused_df))
                ),
                0,
                None,
            )
        else:
            # Interpolate only inside each ward's observed clinical span, then fill remaining gaps with 0
            fused_df["Cases"] = (
                fused_df.groupby("Ward_Name")["Cases"]
                .transform(
                    lambda s: s.interpolate(method="linear", limit_area="inside")
                )
                .fillna(0.0)
            )
    else:
        if not allow_proxy:
            raise FileNotFoundError(
                f"Clinical Excel not found at {excel_path}. Place the file there or "
                "set ALLOW_SYNTHETIC_PROXY=1 for a local proxy smoke test."
            )
        print(
            "[WARN] Clinical Excel not found; deriving proxy Cases because ALLOW_SYNTHETIC_PROXY=1."
        )
        rng = np.random.default_rng(42)
        fused_df = climate_df.copy()
        fused_df["Cases"] = np.clip(
            np.round(
                0.18 * fused_df["Rainfall_roll_4w"] + rng.normal(5, 2, len(fused_df))
            ),
            0,
            None,
        )

    if "Fogging_Executed" not in fused_df.columns:
        fused_df["Fogging_Executed"] = 0.0

    fused_df = fused_df.sort_values(["Ward_Name", "Date"]).reset_index(drop=True)
    non_zero_rows = int((fused_df["Cases"] > 0).sum())

    if non_zero_rows == 0:
        raise ValueError(
            "Fused dataset has 0 non-zero Case rows. Refusing to save a dead training tensor."
        )

    save_path = os.path.join(BASE_DIR, "data", "fused_stgnn_tensor.csv")
    fused_df.to_csv(save_path, index=False)

    print("[SUCCESS] Fused dataset saved.")
    print(f"[INFO] Shape: {fused_df.shape} | Non-zero Case rows: {non_zero_rows}")


if __name__ == "__main__":
    fuse_datasets()

    excel_path = os.path.join(
        BASE_DIR, "data", "kaduwela_c3_6_month_synthetic_data.xlsx"
    )
    climate_path = os.path.join(BASE_DIR, "data", "live_climate_tensor.csv")
    c3_save_path = os.path.join(BASE_DIR, "data", "c3_clinical_integration_tensor.csv")

    ward_mapping = {
        "Malabe Range": "Malabe",
        "Battaramulla Range": "Battaramulla",
        "Kaduwela Town Range": "Kaduwela_Town",
        "Athurugiriya Range": "Athurugiriya",
        "Nawagamuwa / Ranala Range": "Koswatta",
    }

    if os.path.exists(excel_path) and os.path.exists(climate_path):
        climate_df = pd.read_csv(climate_path)
        climate_df["Date"] = pd.to_datetime(climate_df["Date"])
        build_c3_clinical_tensor(excel_path, climate_df, ward_mapping, c3_save_path)
