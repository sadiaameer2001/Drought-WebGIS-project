import os
from pathlib import Path

import geopandas as gpd
import pandas as pd
from dotenv import load_dotenv
from shapely.geometry import MultiPolygon
from sqlalchemy import create_engine, text

# .env sits next to this script, e.g.
# DATABASE_URL=
load_dotenv(Path(__file__).parent / ".env")
engine = create_engine(os.environ["DATABASE_URL"])

# ---------- 0. Safety check: tables must exist and be empty ----------
with engine.connect() as c:
    try:
        n = c.execute(text("SELECT count(*) FROM districts")).scalar()
    except Exception:
        raise SystemExit("Tables not found. Run setup_db.py first (creates the tables).")
if n > 0:
    raise SystemExit(f"districts already has {n} rows. Data is already loaded, nothing done.")

# ---------- 1. Districts (GeoJSON) ----------
gdf = gpd.read_file("Data/districts.geojson").to_crs(4326)
gdf = gdf.rename(columns={"ADM2_CODE": "district_id", "ADM2_NAME": "name",
                          "ADM1_NAME": "province"})
gdf = gdf[["district_id", "name", "province", "geometry"]].rename_geometry("geom")
gdf["district_id"] = gdf["district_id"].astype(str)   # text codes like PAK.001.001.001


def to_multipolygon(g):
    if g is None:
        return None
    if g.geom_type == "Polygon":
        return MultiPolygon([g])
    if g.geom_type == "MultiPolygon":
        return g
    if g.geom_type == "GeometryCollection":      # keep only the polygon pieces
        polys = []
        for part in g.geoms:
            if part.geom_type == "Polygon":
                polys.append(part)
            elif part.geom_type == "MultiPolygon":
                polys.extend(part.geoms)
        return MultiPolygon(polys) if polys else None
    return None


gdf["geom"] = gdf["geom"].make_valid().apply(to_multipolygon)
bad = gdf["geom"].isna()
if bad.any():
    print("WARNING: dropped districts with no polygon:", gdf.loc[bad, "name"].tolist())
    gdf = gdf[~bad]
gdf = gdf.set_geometry("geom").set_crs(4326, allow_override=True)

gdf.to_postgis("districts", engine, if_exists="append", index=False)
print("districts:", len(gdf))

# simplified copy for fast web maps
with engine.begin() as c:
    c.execute(text("""UPDATE districts
                      SET geom_web = ST_Multi(ST_SimplifyPreserveTopology(geom, 0.005))"""))

valid_ids = set(gdf["district_id"])


# ---------- 2. CSV tables ----------
def load(path, table, cols, date_cols=()):
    df = pd.read_csv(path, keep_default_na=False, na_values=[""], dtype={"district_id": str})
    df.columns = [c.strip() for c in df.columns]
    df = df[cols].copy()
    for c in date_cols:
        df[c] = pd.to_datetime(df[c]).dt.date
    bad = ~df["district_id"].isin(valid_ids)
    if bad.any():
        print(f"  WARNING {table}: {bad.sum()} rows with unknown district_id, e.g.",
              df.loc[bad, "district_id"].unique()[:5])
        df = df[~bad]
    df.to_sql(table, engine, if_exists="append", index=False, chunksize=5000, method="multi")
    print(f"{table}: {len(df)} rows")


load("processed/districts_table.csv", "exposure",
     ["district_id", "area_km2", "population_2020", "cropland_km2"])

load("processed/rainfall_monthly.csv", "rainfall_monthly",
     ["district_id", "month", "rain_mm", "spi_1", "spi_3", "spi_6"], ["month"])

load("processed/vegetation_monthly.csv", "vegetation_monthly",
     ["district_id", "month", "ndvi", "lst_c", "vci", "tci", "vhi", "lst_anomaly_z"],
     ["month"])

load("processed/soil_moisture_monthly.csv", "soil_moisture_monthly",
     ["district_id", "month", "sm_surface", "sm_rootzone", "sm_anomaly_z"], ["month"])

load("processed/drought_status.csv", "drought_status",
     ["district_id", "month", "drought_score", "drought_class", "n_components"],
     ["month"])

load("processed/drought_events.csv", "drought_events",
     ["district_id", "start_month", "end_month", "duration_months",
      "mean_score", "peak_score", "peak_month"],
     ["start_month", "end_month", "peak_month"])

print("Done.")
