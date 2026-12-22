"""
KhushkSali - API for index.html (reads PostgreSQL, forwards map requests to GeoServer).
Replaces server.py. Does not change index.html.

Install once:   pip install fastapi uvicorn
Run:            python api.py        then open  http://localhost:8000
Needs DATABASE_URL in .env (same one load_data.py uses) and GeoServer running.
"""
import os
import re
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy import create_engine, text

HERE = Path(__file__).parent
load_dotenv(HERE / ".env")
engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)

GEOSERVER = os.environ.get("GEOSERVER_BASE", "http://localhost:8080")
WORKSPACE = "droughtproject"
LAYER = f"{WORKSPACE}:v_drought_map"
CLASSES = ["No drought", "Mild", "Moderate", "Severe", "Extreme"]

app = FastAPI(title="KhushkSali API")

# allow the page when it is opened from VS Code Live Server (port 5500 / 5501)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5500", "http://localhost:5500",
                   "http://127.0.0.1:5501", "http://localhost:5501"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

from ai import make_router  # noqa: E402  (AI reports, ask-the-data, forecast)


# ------------------------------------------------------------------ helpers
def month_date(value: str) -> date:
    """'2019-06' -> date(2019, 6, 1)"""
    if not re.fullmatch(r"\d{4}-\d{2}", value or ""):
        raise HTTPException(422, "month must look like 2019-06")
    y, m = map(int, value.split("-"))
    if not 1 <= m <= 12:
        raise HTTPException(422, "month must look like 2019-06")
    return date(y, m, 1)


def f(x):
    return None if x is None else float(x)


def rows(sql, **params):
    with engine.connect() as c:
        return [dict(r) for r in c.execute(text(sql), params).mappings()]


def one(sql, **params):
    r = rows(sql, **params)
    return r[0] if r else None


# ------------------------------------------------------------------ endpoints
@app.get("/api/config")
def config():
    return {"wms_url": f"/geoserver/{WORKSPACE}/wms", "layer": LAYER}


@app.get("/api/months")
def months():
    r = one("SELECT min(month) AS a, max(month) AS b FROM drought_status")
    if not r or r["a"] is None:
        raise HTTPException(404, "drought_status is empty")
    return {"first_month": r["a"].isoformat(), "last_month": r["b"].isoformat()}


@app.get("/api/summary")
def summary(month: str):
    d = month_date(month)
    counts = {r["drought_class"]: r["n"] for r in rows(
        "SELECT drought_class, count(*) AS n FROM drought_status WHERE month = :m GROUP BY 1", m=d)}
    mod = one("""
        SELECT count(*) AS n,
               coalesce(sum(e.population_2020), 0) AS pop,
               coalesce(sum(e.cropland_km2), 0)    AS crop
        FROM drought_status s
        LEFT JOIN exposure e USING (district_id)
        WHERE s.month = :m AND s.drought_class IN ('Moderate', 'Severe', 'Extreme')""", m=d)
    return {
        "month": d.isoformat(),
        "by_class": [{"drought_class": c, "districts": counts.get(c, 0)} for c in CLASSES],
        "moderate_or_worse": {"districts": mod["n"], "population": f(mod["pop"]),
                              "cropland_km2": f(mod["crop"])},
    }


@app.get("/api/rankings")
def rankings(month: str, limit: int = 5):
    d = month_date(month)
    limit = max(1, min(limit, 50))
    r = rows("""
        SELECT s.district_id, dd.name, dd.province, s.drought_score, s.drought_class
        FROM drought_status s JOIN districts dd USING (district_id)
        WHERE s.month = :m AND s.drought_score IS NOT NULL
        ORDER BY s.drought_score DESC LIMIT :n""", m=d, n=limit)
    for x in r:
        x["drought_score"] = f(x["drought_score"])
    return {"month": d.isoformat(), "districts": r}


@app.get("/api/at-point")
def at_point(lon: float, lat: float, month: str):
    d = month_date(month)
    r = one("""
        SELECT dd.district_id, dd.name, dd.province, s.drought_score, s.drought_class
        FROM districts dd
        LEFT JOIN drought_status s ON s.district_id = dd.district_id AND s.month = :m
        WHERE ST_Intersects(dd.geom, ST_SetSRID(ST_Point(:lon, :lat), 4326))
        LIMIT 1""", m=d, lon=lon, lat=lat)
    if not r:
        raise HTTPException(404, "no district at this point")
    r["drought_score"] = f(r["drought_score"])
    return r


@app.get("/api/districts/{district_id}/geometry")
def geometry(district_id: str):
    r = one("""SELECT ST_AsGeoJSON(coalesce(geom_web, geom))::json AS g, name
               FROM districts WHERE district_id = :i""", i=district_id)
    if not r:
        raise HTTPException(404, "district not found")
    return {"type": "Feature", "properties": {"name": r["name"]}, "geometry": r["g"]}


@app.get("/api/districts/{district_id}/timeseries")
def timeseries(district_id: str, start: str = "2001-01"):
    d = month_date(start)
    data = rows("""
        SELECT s.month, s.drought_score, r.spi_3, v.vhi
        FROM drought_status s
        LEFT JOIN rainfall_monthly   r ON r.district_id = s.district_id AND r.month = s.month
        LEFT JOIN vegetation_monthly v ON v.district_id = s.district_id AND v.month = s.month
        WHERE s.district_id = :i AND s.month >= :m
        ORDER BY s.month""", i=district_id, m=d)
    if not data:
        raise HTTPException(404, "no data for this district")
    return {"district_id": district_id, "data": [
        {"month": x["month"].isoformat(), "drought_score": f(x["drought_score"]),
         "spi_3": f(x["spi_3"]), "vhi": f(x["vhi"])} for x in data]}


@app.get("/api/districts/{district_id}")
def district(district_id: str, month: str):
    d = month_date(month)
    info = one("""
        SELECT dd.district_id, dd.name, dd.province, e.area_km2, e.population_2020, e.cropland_km2
        FROM districts dd LEFT JOIN exposure e USING (district_id)
        WHERE dd.district_id = :i""", i=district_id)
    if not info:
        raise HTTPException(404, "district not found")
    st = one("""SELECT drought_class, drought_score, n_components FROM drought_status
                WHERE district_id = :i AND month = :m""", i=district_id, m=d)
    ev = one("""SELECT start_month, end_month, duration_months, peak_score
                FROM drought_events WHERE district_id = :i
                ORDER BY peak_score DESC NULLS LAST, duration_months DESC LIMIT 1""", i=district_id)
    total = one("SELECT count(*) AS n FROM drought_events WHERE district_id = :i", i=district_id)["n"]
    return {
        "district_id": info["district_id"], "name": info["name"], "province": info["province"],
        "area_km2": f(info["area_km2"]), "population_2020": f(info["population_2020"]),
        "cropland_km2": f(info["cropland_km2"]), "events_total": total,
        "status": None if not st or st["drought_score"] is None else {
            "drought_class": st["drought_class"], "drought_score": f(st["drought_score"]),
            "n_components": st["n_components"]},
        "worst_event": None if not ev else {
            "start_month": ev["start_month"].isoformat(), "end_month": ev["end_month"].isoformat(),
            "duration_months": ev["duration_months"], "peak_score": f(ev["peak_score"])},
    }


@app.get("/api/overview")
def overview(month: str):
    d = month_date(month)
    r = rows("""
        SELECT s.district_id, dd.name, dd.province, s.drought_score AS score, s.drought_class,
               o.drought_score AS score_3m, e.population_2020 AS population
        FROM drought_status s
        JOIN districts dd USING (district_id)
        LEFT JOIN exposure e USING (district_id)
        LEFT JOIN drought_status o ON o.district_id = s.district_id
             AND o.month = (CAST(:m AS date) - INTERVAL '3 months')::date
        WHERE s.month = :m AND s.drought_score IS NOT NULL""", m=d)
    for x in r:
        for k in ("score", "score_3m", "population"):
            x[k] = f(x[k])
    return {"districts": r}


@app.get("/api/trend")
def trend(province: str = ""):
    r = rows("""
        SELECT s.month, avg(s.drought_score) AS score
        FROM drought_status s JOIN districts dd USING (district_id)
        WHERE :p = '' OR dd.province = :p
        GROUP BY s.month ORDER BY s.month""", p=province)
    return {"data": [{"month": x["month"].isoformat()[:7],
                      "score": None if x["score"] is None else round(float(x["score"]), 1)} for x in r]}


# ------------------------------------------------------------------ GeoServer pass-through
@app.get("/geoserver/{path:path}")
def geoserver_proxy(path: str, request: Request):
    url = f"{GEOSERVER}/geoserver/{path}"
    if request.url.query:
        url += "?" + request.url.query
    try:
        with urllib.request.urlopen(url, timeout=120) as r:
            return Response(r.read(), status_code=r.status,
                            media_type=r.headers.get("Content-Type", "application/octet-stream"))
    except urllib.error.HTTPError as e:
        return Response(e.read(), status_code=e.code,
                        media_type=e.headers.get("Content-Type", "text/plain"))
    except Exception as e:
        raise HTTPException(502, f"GeoServer not reachable: {e}")


# ------------------------------------------------------------------ AI router and the page itself
app.include_router(make_router(engine, rows, one, month_date))


@app.get("/")
@app.get("/website.html")
def home():
    # only index.html is served, never the folder (it holds .env with passwords)
    return FileResponse(HERE / "website.html")


if __name__ == "__main__":
    print("Open http://localhost:8000   (GeoServer must be running)")
    uvicorn.run(app, host="127.0.0.1", port=8000)
