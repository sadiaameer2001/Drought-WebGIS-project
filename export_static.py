"""Export the drought database to static files for GitHub Pages.
Creates docs/data/districts.geojson and docs/data/scores.json
Needs EXPORT_DATABASE_URL in .env, for example
EXPORT_DATABASE_URL=postgresql://web_reader:YOUR_PASSWORD@localhost:5432/drought
"""
import json
import os
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

url = os.environ.get("EXPORT_DATABASE_URL")
if not url:
    raise SystemExit("Add EXPORT_DATABASE_URL to .env")

engine = create_engine(url)
out = Path("docs/data")
out.mkdir(parents=True, exist_ok=True)

CLASSES = ["None", "Mild", "Moderate", "Severe", "Extreme"]

# ---------- districts.geojson (simplified so the file stays small) ----------
dist = pd.read_sql("""
    SELECT d.district_id, d.name, d.province,
           e.population_2020, e.cropland_km2,
           ST_AsGeoJSON(ST_SimplifyPreserveTopology(d.geom, 0.004), 4) AS g
    FROM districts d LEFT JOIN exposure e USING (district_id)
    ORDER BY d.district_id""", engine)

features = []
for r in dist.itertuples():
    features.append({
        "type": "Feature",
        "properties": {
            "id": str(r.district_id), "name": r.name, "province": r.province,
            "pop": None if pd.isna(r.population_2020) else int(r.population_2020),
            "crop": None if pd.isna(r.cropland_km2) else round(float(r.cropland_km2), 1),
        },
        "geometry": json.loads(r.g),
    })
with open(out / "districts.geojson", "w") as f:
    json.dump({"type": "FeatureCollection", "features": features}, f,
              separators=(",", ":"))

# ---------- scores.json (one array per district and variable) ----------
status = pd.read_sql(
    "SELECT district_id, month, drought_score, drought_class FROM drought_status",
    engine)
status["month"] = pd.to_datetime(status["month"]).dt.strftime("%Y-%m")
months = sorted(status["month"].unique())
ids = [str(i) for i in dist["district_id"]]


def table(sql, col):
    df = pd.read_sql(sql, engine)
    df["month"] = pd.to_datetime(df["month"]).dt.strftime("%Y-%m")
    return df.pivot(index="month", columns="district_id", values=col).reindex(months)


def clean(values, nd=2):
    return [None if pd.isna(v) else round(float(v), nd) for v in values]


status["cls"] = status["drought_class"].map({c: i for i, c in enumerate(CLASSES)})
score = status.pivot(index="month", columns="district_id", values="drought_score").reindex(months)
cls = status.pivot(index="month", columns="district_id", values="cls").reindex(months)
rain = table("SELECT district_id, month, rain_mm FROM rainfall_monthly", "rain_mm")
ndvi = table("SELECT district_id, month, ndvi FROM vegetation_monthly", "ndvi")
sm = table("SELECT district_id, month, sm_rootzone FROM soil_moisture_monthly", "sm_rootzone")

data = {}
for i in ids:
    data[str(i)] = {
        "s": clean(score[i], 1) if i in score else [],
        "c": [None if pd.isna(v) else int(v) for v in cls[i]] if i in cls else [],
        "r": clean(rain[i], 1) if i in rain else [],
        "n": clean(ndvi[i], 3) if i in ndvi else [],
        "m": clean(sm[i], 3) if i in sm else [],
    }

with open(out / "scores.json", "w") as f:
    json.dump({"months": months, "classes": CLASSES, "d": data}, f,
              separators=(",", ":"))

for p in sorted(out.glob("*")):
    print(p, round(p.stat().st_size / 1024), "KB")
print("Done.")