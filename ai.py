"""
KhushkSali - phases 8 and 9: AI situation reports, "ask the data" chat, forecast.

Used by api.py (make_router). Needs in .env:
    GROQ_API_KEY=gsk_...                    (reports and chat, free tier; no extra package needed)   -- or --
    ANTHROPIC_API_KEY=sk-ant-...            (reports and chat)
    ASK_DATABASE_URL=postgresql://ask_ro:PASSWORD@localhost:5432/drought   (chat only, see setup_ask_role.sql)
Optional:
    LLM_PROVIDER=groq            (groq or anthropic; default: groq if GROQ_API_KEY is set)
    LLM_MODEL=openai/gpt-oss-120b
The instructions given to the AI are in prompts.json next to this file: edit them there.
"""
import json
import os
import re
import time
from datetime import date
from decimal import Decimal

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import create_engine, text

PROVIDER = os.environ.get("LLM_PROVIDER") or ("groq" if os.environ.get("GROQ_API_KEY") else "anthropic")
LLM_MODEL = os.environ.get("LLM_MODEL") or ("openai/gpt-oss-120b" if PROVIDER == "groq" else "claude-sonnet-5-5")
TEST_FROM = date(2019, 1, 1)       # forecast skill is measured on 2019 onwards
LAGS = 3
HORIZONS = (1, 2, 3)


# ------------------------------------------------------------------ instructions for the AI (prompts.json)
DEFAULT_PROMPTS = {
    "report": ("You write short drought situation reports for Pakistani district and provincial officials. "
               "Use ONLY the numbers in the JSON. Do not invent causes, events, impacts or forecasts. "
               "Write 4 to 5 plain-English sentences: current class and score, how it changed over the last "
               "3 months, what rainfall (spi_3: below 0 is drier than normal), vegetation (vhi: below 40 is stressed) "
               "and soil moisture (sm_anomaly_z: below 0 is drier than normal) show, and who is exposed. "
               "If n_components is below 3, say one indicator is missing. Missing values are null: do not mention them. "
               "End with: Scores are satellite-based indicators, not an official drought declaration."),
    "sql": ("You translate questions about Pakistan drought data into ONE PostgreSQL SELECT query. "
            "Return only the SQL, no explanation, no markdown. Use only these tables.\n{schema}\n"
            "Rules: always join districts for names; round numbers with ::numeric; "
            "add ORDER BY and LIMIT 50 unless the user asks for a count or average; "
            "months are dates such as '2019-06-01'; for a year use month >= 'YYYY-01-01' AND month < 'YYYY+1-01-01'. "
            "If the question cannot be answered from these tables, return exactly: SELECT 'not answerable' AS message"),
    "answer": ("You answer a question using ONLY the query result given. Be brief (2-4 sentences), plain English, "
               "give the key numbers, and say so if the result is empty. Do not add outside facts."),
}


def load_prompts() -> dict:
    p = dict(DEFAULT_PROMPTS)
    f = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prompts.json")
    if os.path.exists(f):
        try:
            with open(f, encoding="utf-8") as fh:
                p.update({k: v for k, v in json.load(fh).items() if k in p and isinstance(v, str) and v.strip()})
        except Exception as e:
            print("prompts.json ignored:", e)
    return p


PROMPTS = load_prompts()


# ------------------------------------------------------------------ LLM helper
def llm(system: str, user: str, max_tokens: int = 700) -> str:
    try:
        if PROVIDER == "groq":
            key = os.environ.get("GROQ_API_KEY")
            if not key:
                raise HTTPException(503, "GROQ_API_KEY is not set in .env")
            import urllib.request, urllib.error
            payload = {"model": LLM_MODEL, "max_tokens": max_tokens + 1500, "temperature": 0.2,
                       "messages": [{"role": "system", "content": system},
                                    {"role": "user", "content": user}]}
            if LLM_MODEL.startswith("openai/gpt-oss"):
                payload["reasoning_effort"] = "low"      # keeps answers fast and leaves room for the text
            body = json.dumps(payload).encode()
            req = urllib.request.Request(
                "https://api.groq.com/openai/v1/chat/completions", data=body, method="POST",
                headers={"Authorization": "Bearer " + key, "Content-Type": "application/json",
                         "User-Agent": "khushksali/1.0"})
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    data = json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                detail = e.read().decode("utf-8", "replace")[:300]
                raise HTTPException(502, f"Groq error {e.code}: {detail}")
            return (data["choices"][0]["message"]["content"] or "").strip()
        key = os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise HTTPException(503, "ANTHROPIC_API_KEY is not set in .env")
        import anthropic
        msg = anthropic.Anthropic(api_key=key).messages.create(
            model=LLM_MODEL, max_tokens=max_tokens, system=system,
            messages=[{"role": "user", "content": user}])
        return "".join(b.text for b in msg.content if b.type == "text").strip()
    except HTTPException:
        raise
    except ModuleNotFoundError as e:
        raise HTTPException(503, f"Missing package '{e.name}'. Run: python -m pip install {e.name}")
    except Exception as e:                       # network, quota, bad key ...
        raise HTTPException(502, f"AI service error: {type(e).__name__}: {e}")


# ------------------------------------------------------------------ simple rate limit (protects your API bill)
_calls = []
def rate_limit(per_minute=20):
    now = time.time()
    _calls[:] = [t for t in _calls if now - t < 60]
    if len(_calls) >= per_minute:
        raise HTTPException(429, "Too many AI requests, wait a minute.")
    _calls.append(now)


# ------------------------------------------------------------------ safe SQL for "ask the data"
SCHEMA = """PostgreSQL tables (read-only). Dates are the first day of each month, 2001-01-01 onwards.
districts(district_id text PK, name text, province text)
exposure(district_id, area_km2, population_2020, cropland_km2)
drought_status(district_id, month date, drought_score float 0-100, drought_class text, n_components int)
   drought_class is one of: 'No drought' (<20), 'Mild' (20-40), 'Moderate' (40-60), 'Severe' (60-80), 'Extreme' (>80)
rainfall_monthly(district_id, month, rain_mm, spi_1, spi_3, spi_6)
vegetation_monthly(district_id, month, ndvi, lst_c, vci, tci, vhi, lst_anomaly_z)
soil_moisture_monthly(district_id, month, sm_surface, sm_rootzone, sm_anomaly_z)
drought_events(district_id, start_month, end_month, duration_months, mean_score, peak_score, peak_month)
Join on district_id. Province names include Punjab, Sindh, Balochistan, Khyber Pakhtunkhwa, Gilgit Baltistan, Azad Kashmir."""

_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|alter|create|truncate|grant|revoke|copy|call|do|execute|"
    r"vacuum|analyze|set|reset|into|listen|notify|lock|begin|commit|rollback)\b", re.I)
_DANGEROUS = re.compile(r"\b(pg_\w*|lo_\w*|dblink\w*|current_setting|set_config|txid\w*)", re.I)


def check_sql(sql: str) -> str:
    """Return a cleaned single SELECT statement or raise ValueError."""
    s = (sql or "").strip().strip("`").strip()
    s = re.sub(r"^sql\s*\n", "", s, flags=re.I).strip().rstrip(";").strip()
    if not s:
        raise ValueError("empty query")
    if ";" in s:
        raise ValueError("only one statement is allowed")
    if "--" in s or "/*" in s:
        raise ValueError("comments are not allowed")
    if not re.match(r"(?is)^(select|with)\b", s):
        raise ValueError("only SELECT queries are allowed")
    if _FORBIDDEN.search(s) or _DANGEROUS.search(s):
        raise ValueError("query uses a forbidden keyword")
    return s


def jsonable(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (date,)):
        return v.isoformat()
    return v


# ------------------------------------------------------------------ forecast (pooled linear model, numpy only)
def _dataset(P: pd.DataFrame, h: int):
    """Rows: one per (month t, district). Features: s_t, s_t-1, s_t-2, season of target month. Target: s_t+h."""
    A = P.to_numpy(dtype=float)
    T, N = A.shape
    tmonths = np.array([d.month for d in P.index])
    X, y, base, when = [], [], [], []
    for t in range(LAGS - 1, T - h):
        feats = np.stack([A[t - k] for k in range(LAGS)], axis=1)         # N x LAGS
        target = A[t + h]
        ok = ~np.isnan(feats).any(axis=1) & ~np.isnan(target)
        if not ok.any():
            continue
        m = tmonths[t + h]
        season = np.array([np.sin(2 * np.pi * m / 12), np.cos(2 * np.pi * m / 12)])
        f = np.hstack([np.ones((ok.sum(), 1)), feats[ok], np.tile(season, (ok.sum(), 1))])
        X.append(f); y.append(target[ok]); base.append(feats[ok][:, 0])
        when += [P.index[t + h]] * int(ok.sum())
    return np.vstack(X), np.concatenate(y), np.concatenate(base), np.array(when)


def fit_models(P: pd.DataFrame) -> dict:
    """Per horizon: final coefficients (fit on all data) and test error vs 'no change' baseline."""
    out = {}
    for h in HORIZONS:
        X, y, base, when = _dataset(P, h)
        train = np.array([w < TEST_FROM for w in when])
        test = ~train
        info = {"coef": np.linalg.lstsq(X, y, rcond=None)[0]}
        if train.sum() > 50 and test.sum() > 50:
            b = np.linalg.lstsq(X[train], y[train], rcond=None)[0]
            pred = np.clip(X[test] @ b, 0, 100)
            info["rmse_model"] = float(np.sqrt(np.mean((pred - y[test]) ** 2)))
            info["rmse_persistence"] = float(np.sqrt(np.mean((base[test] - y[test]) ** 2)))
        out[h] = info
    return out


def add_months(d: date, n: int) -> date:
    k = d.year * 12 + (d.month - 1) + n
    return date(k // 12, k % 12 + 1, 1)


def forecast_for(P: pd.DataFrame, models: dict, district_id: str) -> dict:
    if district_id not in P.columns:
        raise KeyError(district_id)
    s = P[district_id].to_numpy(dtype=float)
    last = s[-LAGS:][::-1]                                    # s_t, s_t-1, s_t-2
    if np.isnan(last).any():
        raise ValueError("the latest months have no score for this district")
    last_month = P.index[-1]
    points = []
    for h in HORIZONS:
        m = add_months(last_month, h).month
        x = np.hstack([[1.0], last, [np.sin(2 * np.pi * m / 12), np.cos(2 * np.pi * m / 12)]])
        info = models[h]
        points.append({"month": add_months(last_month, h).strftime("%Y-%m"),
                       "score": float(np.clip(x @ info["coef"], 0, 100)),
                       "rmse_test": info.get("rmse_model"),
                       "rmse_persistence": info.get("rmse_persistence")})
    return {"district_id": district_id, "from_month": last_month.strftime("%Y-%m"),
            "latest_score": float(last[0]), "forecast": points,
            "note": "Experimental statistical forecast of the drought score. Not an official outlook."}


# ------------------------------------------------------------------ router
class AskBody(BaseModel):
    question: str
    lang: str = "en"


def make_router(engine, rows, one, month_date):
    r = APIRouter()
    state = {"P": None, "models": None}
    ask_url = os.environ.get("ASK_DATABASE_URL")
    ask_engine = create_engine(ask_url, pool_pre_ping=True) if ask_url else None
    report_cache = {}

    def load_forecast():
        if state["models"] is None:
            data = rows("SELECT district_id, month, drought_score FROM drought_status")
            df = pd.DataFrame(data)
            if df.empty:
                raise HTTPException(404, "drought_status is empty")
            df["drought_score"] = df["drought_score"].astype(float)
            P = df.pivot(index="month", columns="district_id", values="drought_score").sort_index()
            state["P"], state["models"] = P, fit_models(P)
        return state["P"], state["models"]

    @r.get("/api/forecast")
    def forecast(district_id: str):
        P, models = load_forecast()
        try:
            return forecast_for(P, models, district_id)
        except KeyError:
            raise HTTPException(404, "district not found")
        except ValueError as e:
            raise HTTPException(404, str(e))

    @r.get("/api/report")
    def report(district_id: str, month: str, lang: str = "en"):
        d = month_date(month)
        key = (district_id, d, lang)
        if key in report_cache:
            return report_cache[key]
        info = one("""SELECT dd.name, dd.province, e.area_km2, e.population_2020, e.cropland_km2
                      FROM districts dd LEFT JOIN exposure e USING (district_id)
                      WHERE dd.district_id = :i""", i=district_id)
        if not info:
            raise HTTPException(404, "district not found")
        hist = rows("""SELECT s.month, s.drought_score, s.drought_class, s.n_components,
                              r.spi_3, v.vhi, m.sm_anomaly_z
                       FROM drought_status s
                       LEFT JOIN rainfall_monthly r ON r.district_id = s.district_id AND r.month = s.month
                       LEFT JOIN vegetation_monthly v ON v.district_id = s.district_id AND v.month = s.month
                       LEFT JOIN soil_moisture_monthly m ON m.district_id = s.district_id AND m.month = s.month
                       WHERE s.district_id = :i AND s.month <= :m
                       ORDER BY s.month DESC LIMIT 12""", i=district_id, m=d)
        if not hist or hist[0]["month"] != d:
            raise HTTPException(404, "no data for this district and month")
        rate_limit()
        facts = {"district": info["name"], "province": info["province"], "month": d.strftime("%B %Y"),
                 "population_2020": jsonable(info["population_2020"]),
                 "cropland_km2": jsonable(info["cropland_km2"]),
                 "latest_12_months_newest_first": [{k: (round(jsonable(v), 2) if isinstance(jsonable(v), float) else jsonable(v))
                                                    for k, v in h.items()} for h in hist]}
        system = PROMPTS["report"] + (" Write the reply in Urdu." if lang == "ur" else "")
        text_out = llm(system, json.dumps(facts, default=str))
        res = {"district_id": district_id, "month": month, "text": text_out}
        report_cache[key] = res
        return res

    @r.post("/api/ask")
    def ask(body: AskBody):
        q = (body.question or "").strip()
        if not 3 <= len(q) <= 300:
            raise HTTPException(422, "question must be 3 to 300 characters")
        if ask_engine is None:
            raise HTTPException(503, "ASK_DATABASE_URL is not set in .env (see setup_ask_role.sql)")
        rate_limit()
        sql_raw = llm(PROMPTS["sql"].replace("{schema}", SCHEMA), q, max_tokens=500)
        try:
            sql = check_sql(sql_raw)
        except ValueError as e:
            raise HTTPException(400, f"The generated query was rejected: {e}")
        try:
            with ask_engine.connect() as c:
                c.exec_driver_sql("SET TRANSACTION READ ONLY")
                c.exec_driver_sql("SET LOCAL statement_timeout = 5000")
                res = c.execute(text(f"SELECT * FROM ({sql}) AS q LIMIT 200"))
                cols = list(res.keys())
                data = [[jsonable(v) for v in row] for row in res.fetchall()]
        except Exception as e:
            raise HTTPException(400, f"The query could not be run: {str(e).splitlines()[0][:200]}")
        answer = llm(
            PROMPTS["answer"] + (" Write the reply in Urdu." if body.lang == "ur" else ""),
            json.dumps({"question": q, "columns": cols, "rows": data[:30], "total_rows": len(data)}, default=str),
            max_tokens=400)
        return {"question": q, "answer": answer, "sql": sql, "columns": cols, "rows": data[:50]}

    return r