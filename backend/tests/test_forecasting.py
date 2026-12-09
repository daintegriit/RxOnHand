"""These tests check the forecaster's honesty, not just that it returns numbers."""

from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

from app.ai.forecasting import _project, backtest


def synthetic_series(days: int = 400, base: float = 20.0, weekend_drop: float = 0.4) -> pd.Series:
    index = pd.date_range(date.today() - timedelta(days=days - 1), periods=days, freq="D")
    rng = np.random.default_rng(7)
    values = []
    for i, ts in enumerate(index):
        level = base * (1 + 0.15 * i / days)
        shape = weekend_drop if ts.dayofweek >= 5 else 1.0
        values.append(max(rng.normal(level * shape, level * 0.12), 0))
    return pd.Series(values, index=index)


def test_projection_follows_the_weekly_shape():
    series = synthetic_series()
    forecast, sigma = _project(series, horizon=14)

    assert len(forecast) == 14
    assert (forecast >= 0).all()
    assert sigma > 0

    future = pd.date_range(series.index[-1] + pd.Timedelta(days=1), periods=14, freq="D")
    weekday = [f for f, ts in zip(forecast, future) if ts.dayofweek < 5]
    weekend = [f for f, ts in zip(forecast, future) if ts.dayofweek >= 5]
    assert np.mean(weekend) < np.mean(weekday)


def test_backtest_beats_the_naive_baseline_on_a_seasonal_series():
    result = backtest(synthetic_series(), horizon=7, folds=4)

    assert result["status"] == "ok"
    assert result["folds"] == 4
    # If this ever fails, the model regressed - do not silence it, fix the model.
    assert result["beats_baseline"], result


def test_backtest_declines_to_score_short_history():
    short = synthetic_series(days=40)
    assert backtest(short)["status"] == "insufficient_history"


def test_flat_demand_produces_near_zero_sigma():
    index = pd.date_range(date.today() - timedelta(days=120), periods=120, freq="D")
    flat = pd.Series([10.0] * 120, index=index)
    _, sigma = _project(flat, horizon=7)
    assert sigma < 1.0
