"""These tests check the forecaster's honesty, not just that it returns numbers."""

from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

from app.ai.forecasting import _project, backtest
from app.models import today


def synthetic_series(days: int = 400, base: float = 20.0, weekend_drop: float = 0.4) -> pd.Series:
    index = pd.date_range(today() - timedelta(days=days - 1), periods=days, freq="D")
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
    index = pd.date_range(today() - timedelta(days=120), periods=120, freq="D")
    flat = pd.Series([10.0] * 120, index=index)
    _, sigma = _project(flat, horizon=7)
    assert sigma < 1.0


# --- the series must not run past the last complete day -------------------


def test_the_series_stops_before_the_day_in_progress(session):
    """"No dispenses yet today" means the day is young, not that demand died.

    The zero-fill is right for a gap between two dispenses: a day with no
    demand is data. It is wrong for the day currently in progress, and Holt's
    method carries a trend, so a spurious trailing zero does not just dilute
    the mean -- it bends the slope. On 120 days of steady demand at 10/day a
    single trailing zero cuts the four-day projection from 40 units to 25,
    and two cut it to 14, which is below a 20-unit shelf and turns "order
    now" into "no action" two days before a stockout.

    No error, a plausible number, and an order that never gets placed.
    """
    from datetime import datetime, timedelta

    from app.ai.forecasting import daily_demand
    from app.models import Customer, DispenseEvent, Drug, Store, today

    store = Store(name="S", street="1 A St", city="C", state="NY", postal_code="11111",
                  latitude=40.0, longitude=-73.0)
    drug = Drug(ndc_code="9-9", name="D", generic_name="d", form="tablet", strength="1 mg")
    session.add_all([store, drug])
    session.commit()
    session.refresh(store)
    session.refresh(drug)

    # One dispense today, one yesterday. Today's is real but partial.
    for days_ago, qty in ((1, 10), (0, 3)):
        session.add(DispenseEvent(
            store_id=store.id, drug_id=drug.id, batch_id=1, quantity=qty,
            dispensed_at=datetime.combine(today() - timedelta(days=days_ago),
                                          datetime.min.time()),
        ))
    session.commit()

    series = daily_demand(session, drug.id, store_id=store.id)
    assert len(series) == 1, "the day in progress must not appear"
    assert series.index.max().date() == today() - timedelta(days=1)
    assert series.sum() == 10, "today's partial 3 units are not a full day's demand"

    # The exclusion is the default, not the only option: asking what has gone
    # out so far today is a fair question, it is just not a model input.
    running = daily_demand(session, drug.id, store_id=store.id, include_partial_day=True)
    assert running.sum() == 13
    assert running.index.max().date() == today()


def test_an_explicit_end_of_today_still_excludes_the_day_in_progress(session):
    """Every forecasting caller passes end=as_of, so the clamp must outrank it.

    The obvious implementation -- clamp only when the caller named no end --
    reads as more respectful of intent and would protect none of the callers
    that matter, because all five of them name one.
    """
    from datetime import datetime, timedelta

    from app.ai.forecasting import daily_demand
    from app.models import DispenseEvent, Drug, Store, today

    store = Store(name="S", street="1 A St", city="C", state="NY", postal_code="11111",
                  latitude=40.0, longitude=-73.0)
    drug = Drug(ndc_code="9-7", name="D", generic_name="d", form="tablet", strength="1 mg")
    session.add_all([store, drug])
    session.commit()
    session.refresh(store)
    session.refresh(drug)

    for days_ago, qty in ((1, 10), (0, 3)):
        session.add(DispenseEvent(
            store_id=store.id, drug_id=drug.id, batch_id=1, quantity=qty,
            dispensed_at=datetime.combine(today() - timedelta(days=days_ago),
                                          datetime.min.time()),
        ))
    session.commit()

    asked_for_today = daily_demand(session, drug.id, store_id=store.id, end=today())
    assert asked_for_today.sum() == 10, "naming today as the end must not admit a partial day"
    assert asked_for_today.index.max().date() == today() - timedelta(days=1)


def test_an_explicit_historical_end_is_respected(session):
    """Backtests ask for a past date, which is a complete day. Leave it alone."""
    from datetime import datetime, timedelta

    from app.ai.forecasting import daily_demand
    from app.models import DispenseEvent, Drug, Store, today

    store = Store(name="S", street="1 A St", city="C", state="NY", postal_code="11111",
                  latitude=40.0, longitude=-73.0)
    drug = Drug(ndc_code="9-8", name="D", generic_name="d", form="tablet", strength="1 mg")
    session.add_all([store, drug])
    session.commit()
    session.refresh(store)
    session.refresh(drug)

    for days_ago in (10, 9, 8):
        session.add(DispenseEvent(
            store_id=store.id, drug_id=drug.id, batch_id=1, quantity=5,
            dispensed_at=datetime.combine(today() - timedelta(days=days_ago),
                                          datetime.min.time()),
        ))
    session.commit()

    asked = today() - timedelta(days=8)
    series = daily_demand(session, drug.id, store_id=store.id, end=asked)
    assert series.index.max().date() == asked
