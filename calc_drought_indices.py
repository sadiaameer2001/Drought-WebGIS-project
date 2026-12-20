"""
DroughtWatch Pakistan - Step 3: calculate drought indices.

Run from your webgis_project folder:
    python calc_drought_indices.py            (reads ./Data)
    python calc_drought_indices.py "path/to/Data"

Needs: pip install pandas numpy scipy

Reads (from the Data folder):
    districts_static.csv
    rainfall_*.csv  ndvi_*.csv  lst_*.csv  soil_moisture_*.csv

Writes (to ./processed), ready to load into PostGIS:
    districts_table.csv        district info + population + cropland
    rainfall_monthly.csv       rain_mm, spi_1, spi_3, spi_6
    vegetation_monthly.csv     ndvi, lst_c, vci, tci, vhi, lst_anomaly_z
    soil_moisture_monthly.csv  sm_surface, sm_rootzone, sm_anomaly_z
    drought_status.csv         drought_score (0-100) and drought_class
                               score = 40% SPI-3 + 35% VHI + 25% soil moisture (ERA5-Land)
    drought_events.csv         periods of 3+ months at Moderate drought or worse
"""
import glob
import os
import sys

import numpy as np
import pandas as pd
from scipy.stats import gamma, norm

# ------------------------------------------------------------------ settings
DATA = sys.argv[1] if len(sys.argv) > 1 else "Data"
OUT = "processed"
os.makedirs(OUT, exist_ok=True)

SPI_SCALES = [1, 3, 6]               # months
SPI_MAIN = 3                         # SPI scale used in the drought score
BASE_START, BASE_END = 1991, 2020    # reference period for SPI
SCORE_START = "2001-01-01"           # drought score starts when MODIS starts

# weights of the three parts of the drought score (they are re-scaled if a part is missing)
WEIGHTS = {"spi": 0.40, "vhi": 0.35, "soil": 0.25}   # LST not added separately: TCI is already inside VHI

# score classes: 0-20 No drought, 20-40 Mild, 40-60 Moderate, 60-80 Severe, 80-100 Extreme
CLASS_BINS = [-0.01, 20, 40, 60, 80, 100.01]
CLASS_LABELS = ["No drought", "Mild", "Moderate", "Severe", "Extreme"]

EVENT_THRESHOLD = 40                 # score at "Moderate" or worse
EVENT_MIN_MONTHS = 3


# ------------------------------------------------------------------ load
def load_monthly(prefix):
    files = sorted(glob.glob(os.path.join(DATA, prefix + "_*.csv")))
    if not files:
        sys.exit(f"No files named {prefix}_*.csv found in {DATA}")
    df = pd.concat([pd.read_csv(f, dtype={"ADM2_CODE": str}) for f in files], ignore_index=True)
    df = df.rename(columns={"ADM2_CODE": "district_id"})
    df = df.drop(columns=["ADM2_NAME", "ADM1_NAME"], errors="ignore")
    df["month"] = pd.to_datetime(df["month"])
    df = df.drop_duplicates(["district_id", "month"])
    print(f"loaded {prefix}: {len(files)} files, {len(df)} rows, "
          f"{df['month'].min():%Y-%m} to {df['month'].max():%Y-%m}")
    return df


rain = load_monthly("rainfall")
ndvi = load_monthly("ndvi")
lst = load_monthly("lst")
soil = load_monthly("soil_moisture")

static_path = os.path.join(DATA, "districts_static.csv")
districts = pd.read_csv(static_path, dtype={"ADM2_CODE": str}).rename(
    columns={"ADM2_CODE": "district_id", "ADM2_NAME": "district", "ADM1_NAME": "province"}
)
districts.to_csv(os.path.join(OUT, "districts_table.csv"), index=False)


# ------------------------------------------------------------------ 1. SPI
def spi_series(x):
    """SPI for one district. x = rolling rainfall totals indexed by month."""
    out = pd.Series(np.nan, index=x.index)
    for m in range(1, 13):
        in_month = (x.index.month == m) & x.notna()
        vals = x[in_month]
        base = vals[(vals.index.year >= BASE_START) & (vals.index.year <= BASE_END)]
        if len(base) < 20:
            continue
        nonzero = base[base > 0]
        if len(nonzero) < 10 or nonzero.std() == 0:
            continue                                   # too dry or too little data
        p_zero = 1 - len(nonzero) / len(base)          # chance of a zero total
        a, _, scale = gamma.fit(nonzero, floc=0)
        cdf = p_zero + (1 - p_zero) * gamma.cdf(vals, a, loc=0, scale=scale)
        out[in_month] = norm.ppf(np.clip(cdf, 1e-6, 1 - 1e-6))
    return out.clip(-3, 3)


wide = rain.pivot(index="month", columns="district_id", values="rain_mm").sort_index()
wide = wide.reindex(pd.date_range(wide.index.min(), wide.index.max(), freq="MS"))
wide.index.name = "month"
wide.columns.name = None

table = rain[["district_id", "month", "rain_mm"]].copy()
for k in SPI_SCALES:
    print(f"calculating SPI-{k} ...")
    rolled = wide.rolling(k, min_periods=k).sum()
    spi_wide = rolled.apply(spi_series, axis=0)
    spi_wide.index.name = "month"
    long = spi_wide.reset_index().melt(
        id_vars="month", var_name="district_id", value_name=f"spi_{k}"
    )
    long["district_id"] = long["district_id"].astype(table["district_id"].dtype)
    table = table.merge(long, on=["district_id", "month"], how="left")

# ------------------------------------------------------------------ 2. vegetation, temperature, soil
table = table.merge(ndvi[["district_id", "month", "ndvi"]], on=["district_id", "month"], how="left")
table = table.merge(lst[["district_id", "month", "lst_c"]], on=["district_id", "month"], how="left")
table = table.merge(
    soil[["district_id", "month", "sm_surface", "sm_rootzone"]],
    on=["district_id", "month"], how="left",
)
table["moy"] = table["month"].dt.month
grp = table.groupby(["district_id", "moy"])


def span(col):
    mn, mx = grp[col].transform("min"), grp[col].transform("max")
    return mn, mx, (mx - mn).replace(0, np.nan)


def zscore(col):
    mean, std = grp[col].transform("mean"), grp[col].transform("std").replace(0, np.nan)
    return (table[col] - mean) / std


mn, mx, rng = span("ndvi")
table["vci"] = (table["ndvi"] - mn) / rng * 100            # low = poor vegetation
mn, mx, rng = span("lst_c")
table["tci"] = (mx - table["lst_c"]) / rng * 100           # low = unusually hot
table["vhi"] = 0.5 * table["vci"] + 0.5 * table["tci"]     # low = stressed
table["lst_anomaly_z"] = zscore("lst_c")                   # high = hotter than normal
table["sm_anomaly_z"] = zscore("sm_rootzone")              # low = drier than normal

# ------------------------------------------------------------------ 3. combined drought score
comp = pd.DataFrame(index=table.index)
comp["spi"] = np.clip(-table[f"spi_{SPI_MAIN}"] / 2, 0, 1) * 100   # SPI -2 or lower = 100
comp["vhi"] = np.clip((40 - table["vhi"]) / 40, 0, 1) * 100         # VHI 0 = 100, 40+ = 0
comp["soil"] = np.clip(-table["sm_anomaly_z"] / 2, 0, 1) * 100

w = pd.Series(WEIGHTS)
available = comp.notna()
weighted_sum = (comp.fillna(0) * w).sum(axis=1)
weight_total = (available * w).sum(axis=1)
score = (weighted_sum / weight_total).where(available["spi"] & (weight_total > 0))
table["drought_score"] = score.round(1)
table["n_components"] = available.sum(axis=1)
table["drought_class"] = pd.cut(
    table["drought_score"], bins=CLASS_BINS, labels=CLASS_LABELS
).astype("object")

status = table[(table["month"] >= SCORE_START) & table["drought_score"].notna()]
status = status[["district_id", "month", "drought_score", "drought_class", "n_components"]]


# ------------------------------------------------------------------ 4. drought events
def find_events(g):
    # put every month in place, so a missing month breaks a run instead of joining two droughts
    g = g.set_index("month").reindex(
        pd.date_range(g["month"].min(), g["month"].max(), freq="MS")
    ).rename_axis("month").reset_index()
    g["district_id"] = g["district_id"].ffill()
    flag = g["drought_score"] >= EVENT_THRESHOLD
    run_id = (flag != flag.shift()).cumsum()
    rows = []
    for _, seg in g[flag].groupby(run_id[flag]):
        if len(seg) >= EVENT_MIN_MONTHS:
            peak = seg.loc[seg["drought_score"].idxmax()]
            rows.append({
                "district_id": seg["district_id"].iloc[0],
                "start_month": seg["month"].min(),
                "end_month": seg["month"].max(),
                "duration_months": len(seg),
                "mean_score": round(seg["drought_score"].mean(), 1),
                "peak_score": peak["drought_score"],
                "peak_month": peak["month"],
            })
    return pd.DataFrame(rows)


events = pd.concat(
    [find_events(g) for _, g in status.groupby("district_id")], ignore_index=True
)

# ------------------------------------------------------------------ 5. save
def fmt(df, cols=None):
    df = df.copy()
    for c in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[c]):
            df[c] = df[c].dt.strftime("%Y-%m-%d")
    return df.round(4)


outputs = {
    "rainfall_monthly.csv": table[["district_id", "month", "rain_mm"]
                                  + [f"spi_{k}" for k in SPI_SCALES]],
    "vegetation_monthly.csv": table.loc[
        table["ndvi"].notna(),
        ["district_id", "month", "ndvi", "lst_c", "vci", "tci", "vhi", "lst_anomaly_z"]],
    "soil_moisture_monthly.csv": table.loc[
        table["sm_rootzone"].notna(),
        ["district_id", "month", "sm_surface", "sm_rootzone", "sm_anomaly_z"]],
    "drought_status.csv": status,
    "drought_events.csv": events,
}
for name, df in outputs.items():
    fmt(df).to_csv(os.path.join(OUT, name), index=False)
    print(f"saved processed/{name}: {len(df)} rows")

# ------------------------------------------------------------------ 6. quick validation
print("\n--- CHECK: average drought score by province, 2018-2019 vs all years ---")
chk = status.merge(districts[["district_id", "district", "province"]], on="district_id")
mask = (chk["month"] >= "2018-01-01") & (chk["month"] <= "2019-12-31")
summary = pd.DataFrame({
    "2018_2019": chk[mask].groupby("province")["drought_score"].mean(),
    "all_years": chk.groupby("province")["drought_score"].mean(),
}).round(1).sort_values("2018_2019", ascending=False)
print(summary.to_string())

print("\n--- CHECK: 10 districts with the highest average score in 2018-2019 ---")
print(chk[mask].groupby(["province", "district"])["drought_score"].mean()
      .round(1).sort_values(ascending=False).head(10).to_string())

latest = chk["month"].max()
print(f"\n--- Latest month ({latest:%Y-%m}): number of districts per class ---")
print(chk[chk["month"] == latest]["drought_class"].value_counts().to_string())
print("\nDone. Files are in ./processed")
