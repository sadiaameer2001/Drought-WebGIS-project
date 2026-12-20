"""Run:  pip install pytest  then  pytest -q   (no database needed)"""
import os
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("DATABASE_URL", "sqlite://")      # api.py needs a URL to import; nothing is queried

import ai                                                 # noqa: E402
from api import month_date                                # noqa: E402
from fastapi import HTTPException                         # noqa: E402


def test_month_date_ok():
    assert month_date("2019-06") == date(2019, 6, 1)


@pytest.mark.parametrize("bad", ["2019-13", "2019", "June 2019", "", "2019-6"])
def test_month_date_rejects(bad):
    with pytest.raises(HTTPException):
        month_date(bad)


def test_check_sql_accepts_select_and_with():
    assert ai.check_sql("SELECT 1;") == "SELECT 1"
    assert ai.check_sql("```sql\nSELECT name FROM districts\n```").startswith("SELECT")
    assert ai.check_sql("WITH a AS (SELECT 1) SELECT * FROM a")


@pytest.mark.parametrize("bad", [
    "DROP TABLE districts", "SELECT 1; DELETE FROM exposure", "UPDATE districts SET name='x'",
    "SELECT pg_sleep(10)", "SELECT * INTO newtable FROM districts", "SELECT 1 -- hi",
    "SELECT set_config('a','b',false)", "COPY districts TO '/tmp/x'", "", "SHOW all"])
def test_check_sql_rejects(bad):
    with pytest.raises(ValueError):
        ai.check_sql(bad)


def _synthetic(n_months=240, n_districts=20, seed=0):
    rng = np.random.default_rng(seed)
    months = [date(2001 + i // 12, i % 12 + 1, 1) for i in range(n_months)]
    data = np.zeros((n_months, n_districts))
    data[0] = 30
    for t in range(1, n_months):                           # persistent AR(1) series
        data[t] = np.clip(0.9 * data[t - 1] + 3 + rng.normal(0, 4, n_districts), 0, 100)
    return pd.DataFrame(data, index=months, columns=[f"D{i}" for i in range(n_districts)])


def test_forecast_beats_or_matches_persistence_and_is_in_range():
    P = _synthetic()
    models = ai.fit_models(P)
    for h in ai.HORIZONS:
        assert models[h]["rmse_model"] <= models[h]["rmse_persistence"] * 1.02
    f = ai.forecast_for(P, models, "D3")
    assert [p["month"] for p in f["forecast"]] == ["2021-01", "2021-02", "2021-03"]
    assert all(0 <= p["score"] <= 100 for p in f["forecast"])


def test_forecast_unknown_district():
    P = _synthetic()
    with pytest.raises(KeyError):
        ai.forecast_for(P, ai.fit_models(P), "nope")


def test_add_months_wraps_year():
    assert ai.add_months(date(2025, 11, 1), 3) == date(2026, 2, 1)
