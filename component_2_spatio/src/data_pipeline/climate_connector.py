import os
import time

import pandas as pd
import requests

# Standardized GPS Coordinates for the Kaduwela MOH region wards
WARD_COORDINATES = {
    "Malabe": {"lat": 6.9044, "lon": 79.9562},
    "Battaramulla": {"lat": 6.8986, "lon": 79.9167},
    "Koswatta": {"lat": 6.9056, "lon": 79.9234},
    "Kaduwela_Town": {"lat": 6.9333, "lon": 79.9833},
    "Athurugiriya": {"lat": 6.8742, "lon": 79.9897},
}


def fetch_historical_climate(start_date="2021-01-01", end_date="2025-12-31"):
    """
    Pulls multi-year historical climate data from Open-Meteo's Archive API
    for all Kaduwela MOH wards.
    """
    print(f"--- Fetching Climate Data ({start_date} to {end_date}) ---")
    all_ward_data = []
    url = "https://archive-api.open-meteo.com/v1/archive"

    for ward, coords in WARD_COORDINATES.items():
        print(f"Pulling {ward} ({coords['lat']}, {coords['lon']})...")
        params = {
            "latitude": coords["lat"],
            "longitude": coords["lon"],
            "start_date": start_date,
            "end_date": end_date,
            "daily": ["temperature_2m_mean", "precipitation_sum"],
            "timezone": "Asia/Colombo",
        }

        response = requests.get(url, params=params, timeout=30)
        if response.status_code == 200:
            daily_data = response.json().get("daily", {})
            df = pd.DataFrame(
                {
                    "Date": pd.to_datetime(daily_data.get("time")),
                    "Temp": daily_data.get("temperature_2m_mean"),
                    "Rainfall": daily_data.get("precipitation_sum"),
                }
            )
            df["Ward_Name"] = ward
            all_ward_data.append(df)
        else:
            print(f"[ERROR] Failed for {ward}: {response.text}")

        time.sleep(0.5)

    if not all_ward_data:
        raise RuntimeError("No climate data fetched from Open-Meteo.")

    return pd.concat(all_ward_data, ignore_index=True)


def aggregate_to_weekly(daily_df):
    """Converts daily climate data into weekly W-MON aggregates per ward."""
    daily_df = daily_df.sort_values(by=["Ward_Name", "Date"])
    weekly_list = []

    for ward, group in daily_df.groupby("Ward_Name"):
        weekly = (
            group.set_index("Date")
            .resample("W-MON")
            .agg({"Temp": "mean", "Rainfall": "sum"})
            .reset_index()
        )
        weekly["Ward_Name"] = ward
        weekly_list.append(weekly)

    weekly_df = pd.concat(weekly_list, ignore_index=True)
    weekly_df["Temp"] = weekly_df.groupby("Ward_Name")["Temp"].transform(
        lambda s: s.ffill().bfill()
    )
    weekly_df["Rainfall"] = weekly_df["Rainfall"].fillna(0.0)
    return weekly_df.sort_values(["Ward_Name", "Date"]).reset_index(drop=True)


if __name__ == "__main__":
    raw_climate_df = fetch_historical_climate()
    weekly_tensor_data = aggregate_to_weekly(raw_climate_df)

    base_dir = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
    save_path = os.path.join(base_dir, "data", "live_climate_tensor.csv")
    os.makedirs(os.path.dirname(save_path), exist_ok=True)
    weekly_tensor_data.to_csv(save_path, index=False)

    print(f"[SUCCESS] Saved {len(weekly_tensor_data)} rows to {save_path}")
