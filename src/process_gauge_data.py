'''
process_gauge_data.py: process fetched gauge data to compute rate of change 
and compare to historical P90 values
'''
import os
import pandas as pd
import numpy as np
from pathlib import Path

# resolve project root and data directory
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"

# input files
GAUGE_FILE = DATA_DIR / "gauge_data.csv"
HISTORICAL_FILE = DATA_DIR / "historical_p90.csv"

# output file
OUTPUT_FILE = DATA_DIR / "gauge_data_processed.csv"

# rate of change windows (5-minute interval data)
def compute_rate_of_change(df):
    df = df.copy()

    df["timestamp_utc"] = pd.to_datetime(df["timestamp_utc"], utc=True)
    df = df.sort_values(["site_no", "timestamp_utc"])

    roc_results = []

    for site, group in df.groupby("site_no"):
        g = group.sort_values("timestamp_utc").reset_index(drop=True)

        g["t_minus_1h"] = g["timestamp_utc"] - pd.Timedelta(hours=1)
        g["t_minus_3h"] = g["timestamp_utc"] - pd.Timedelta(hours=3)
        g["t_minus_6h"] = g["timestamp_utc"] - pd.Timedelta(hours=6)

        lookup = g[["timestamp_utc", "flow_cfs"]].rename(
            columns={"timestamp_utc": "t_lookup", "flow_cfs": "flow_lookup"}
        )

        # 1-hour ROC
        m1 = pd.merge_asof(
            g.sort_values("t_minus_1h"),
            lookup.sort_values("t_lookup"),
            left_on="t_minus_1h",
            right_on="t_lookup",
            direction="nearest",
            tolerance=pd.Timedelta(minutes=30),
        )
        g["flow_1h_ago"] = m1["flow_lookup"]

        # 3-hour ROC
        m3 = pd.merge_asof(
            g.sort_values("t_minus_3h"),
            lookup.sort_values("t_lookup"),
            left_on="t_minus_3h",
            right_on="t_lookup",
            direction="nearest",
            tolerance=pd.Timedelta(minutes=30),
        )
        g["flow_3h_ago"] = m3["flow_lookup"]

        # 6-hour ROC
        m6 = pd.merge_asof(
            g.sort_values("t_minus_6h"),
            lookup.sort_values("t_lookup"),
            left_on="t_minus_6h",
            right_on="t_lookup",
            direction="nearest",
            tolerance=pd.Timedelta(minutes=30),
        )
        g["flow_6h_ago"] = m6["flow_lookup"]

        # Percent changes
        g["pct_change_1h"] = (g["flow_cfs"] - g["flow_1h_ago"]) / g["flow_1h_ago"] * 100
        g["pct_change_3h"] = (g["flow_cfs"] - g["flow_3h_ago"]) / g["flow_3h_ago"] * 100
        g["pct_change_6h"] = (g["flow_cfs"] - g["flow_6h_ago"]) / g["flow_6h_ago"] * 100

        roc_results.append(g)

    return pd.concat(roc_results, ignore_index=True)

# prepare current data for comparison
def prepare_current_data(df):
    df["timestamp_utc"] = pd.to_datetime(df["timestamp_utc"], utc=True, errors="coerce")

    # --- CRITICAL FIX: Convert to Eastern Time ---
    df["timestamp_local"] = df["timestamp_utc"].dt.tz_convert("US/Eastern")

    df["day_of_year"] = df["timestamp_local"].dt.dayofyear
    df["date_local"] = df["timestamp_local"].dt.date

    return df.dropna(subset=["day_of_year", "flow_cfs", "site_no"])

# merge current data with historical P90
def compare_to_historical(df_cur, df_hist):
    """
    Interpolate historical P90 for each current gauge reading.
    Returns df with columns:
        p90_flow_cfs, ratio, high_flow, percentile
    """
    # ensure DOY is integer
    df_cur["day_of_year"] = df_cur["day_of_year"].astype(int)
    df_hist["day_of_year"] = df_hist["day_of_year"].astype(int)

    merged_list = []

    for site_no, group in df_cur.groupby("site_no"):
        hist = df_hist[df_hist["site_no"] == site_no].set_index("day_of_year").sort_index()

        if hist.empty:
            # no historical data for this site → NaN
            group["p90_flow_cfs"] = np.nan
        else:
            # interpolate/extrapolate P90 for current DOYs
            p90_interp = np.interp(
                group["day_of_year"],
                hist.index,
                hist["p90_flow_cfs"]
            )
            group["p90_flow_cfs"] = p90_interp

        merged_list.append(group)

    merged = pd.concat(merged_list, ignore_index=True)

    # calculate ratio, high_flow, percentile
    merged["ratio"] = merged["flow_cfs"] / merged["p90_flow_cfs"]
    merged.loc[merged["p90_flow_cfs"].isna(), "ratio"] = np.nan
    merged["high_flow"] = merged["ratio"] >= 1.0
    merged["percentile"] = merged["ratio"] * 100
    merged["percentile"] = merged["percentile"].replace([np.inf, -np.inf], np.nan)
    merged["percentile"] = pd.to_numeric(merged["percentile"], errors="coerce")
    merged.loc[merged["percentile"] < 0, "percentile"] = 0
    merged.loc[merged["percentile"] > 500, "percentile"] = 500
    merged["percentile"] = merged["percentile"].fillna(0)

    # ensure site_name exists
    if "site_name" not in merged.columns:
        merged["site_name"] = merged.get("site_name_current", merged.get("site_name_hist", "unknown"))

    return merged

# main processing function
def main():
    if not GAUGE_FILE.exists() or not HISTORICAL_FILE.exists():
        print("Missing input files! Run fetch_data AND fetch_historical first.")
        return

    df = pd.read_csv(GAUGE_FILE, dtype={"site_no": str})
    df_hist = pd.read_csv(HISTORICAL_FILE, dtype={"site_no": str})

    df = compute_rate_of_change(df)
    df = prepare_current_data(df)
    df = compare_to_historical(df, df_hist)

    df_latest = (
        df.sort_values("timestamp_utc")
          .drop_duplicates("site_no", keep="last")
    )

    if "site_name_x" in df_latest.columns:
        df_latest.rename(columns={"site_name_x": "site_name"}, inplace=True)
    if "site_name_y" in df_latest.columns:
        df_latest.rename(columns={"site_name_y": "site_name"}, inplace=True)

    df_latest.to_csv(OUTPUT_FILE, index=False)
    print(f"Saved processed dataset → {OUTPUT_FILE}")

if __name__ == "__main__":
    main()