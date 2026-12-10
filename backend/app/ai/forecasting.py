"""Module 1 - demand forecasting and reorder planning.

Method (deliberately simple, and benchmarked against a naive baseline):
  level/trend  : Holt's linear method with damping, fit by grid search on the
                 training window rather than an optimizer, so it is reproducible.
  weekly shape : multiplicative day-of-week index from the trailing 8 weeks.
  uncertainty  : residual sigma over the training window, not a model assumption.
  reorder point: mean demand over lead time + z(service level) * sigma * sqrt(LT).

Every response carries a rolling-origin backtest against a seasonal-naive
baseline. If the model does not beat the baseline, the response says so - do not
present a forecast number in the UI without the skill score next to it.
"""

from datetime import UTC, date, datetime, timedelta
from statistics import NormalDist
from typing import Any

import numpy as np
import pandas as pd
from sqlmodel import Session, select

from app.ai.base import AIModule, ModuleResult, ModuleStatus, register
from app.core.config import settings
from app.models import DispenseEvent, Drug, today
from app.services import inventory

MIN_HISTORY_DAYS = 60
INTERMITTENT_ZERO_SHARE = 0.6


def daily_demand(
    session: Session,
    drug_id: int,
    store_id: int | None = None,
    end: date | None = None,
    include_partial_day: bool = False,
) -> pd.Series:
    """Units dispensed per calendar day, zero-filled across the full range.

    store_id=None aggregates the chain, which is the right series for a supplier
    conversation and the wrong one for a single counter's reorder point.

    The series stops at the last COMPLETE day unless `include_partial_day` is
    set, and the default holds even when the caller names an explicit `end` --
    every forecasting caller passes `end=as_of`, so an opt-in default would
    protect none of them.

    Pass True only to ask what has been dispensed so far today, never to feed
    a model. See the comment on the clamp below for what a partial day does to
    a trend.
    """
    end = end or today()

    # Never let the series run past the last COMPLETE day.
    #
    # The zero-fill below is right for a gap between two dispenses -- a day
    # with no demand is data. It is wrong for the day currently in progress,
    # where "no dispenses yet" means the day is young, not that nobody wants
    # the drug. A nightly run just after midnight UTC would otherwise append a
    # near-empty day to every series.
    #
    # Holt's method carries a trend, so a trailing zero does not merely dilute
    # the mean -- it bends the slope. On 120 days of steady demand at 10/day,
    # two trailing zeros drop the four-day projection from ~40 units to ~6,
    # which turns "order now" into "no action" while the shelf has two days
    # left on it. That is the whole failure mode: no error, a plausible
    # number, and an order that never gets placed.
    if not include_partial_day:
        end = min(end, today() - timedelta(days=1))

    statement = select(DispenseEvent.dispensed_at, DispenseEvent.quantity).where(
        DispenseEvent.drug_id == drug_id,
        DispenseEvent.dispensed_at <= datetime.combine(end, datetime.max.time()),
        DispenseEvent.voided_at.is_(None),  # a cancelled fill was never demand
    )
    if store_id is not None:
        statement = statement.where(DispenseEvent.store_id == store_id)
    rows = session.exec(statement).all()
    if not rows:
        return pd.Series(dtype="float64")

    frame = pd.DataFrame(rows, columns=["dispensed_at", "quantity"])
    frame["day"] = pd.to_datetime(frame["dispensed_at"]).dt.normalize()
    series = frame.groupby("day")["quantity"].sum().astype("float64")
    full_index = pd.date_range(series.index.min(), pd.Timestamp(end), freq="D")
    return series.reindex(full_index, fill_value=0.0)


def _dow_index(series: pd.Series, weeks: int = 8) -> np.ndarray:
    """Multiplicative day-of-week factors, clipped so a quiet Sunday can't zero a forecast."""
    tail = series.tail(weeks * 7)
    if len(tail) < 14 or tail.mean() <= 0:
        return np.ones(7)
    factors = tail.groupby(tail.index.dayofweek).mean() / tail.mean()
    out = np.ones(7)
    for dow, value in factors.items():
        out[int(dow)] = float(value)
    out = np.clip(out, 0.2, 2.5)
    return out * (7 / out.sum()) if out.sum() > 0 else np.ones(7)


def _holt(values: np.ndarray, alpha: float, beta: float, phi: float) -> tuple[float, float, np.ndarray]:
    level, trend = float(values[0]), 0.0
    fitted = np.zeros_like(values, dtype="float64")
    for i, actual in enumerate(values):
        fitted[i] = level + phi * trend
        prev_level = level
        level = alpha * actual + (1 - alpha) * (level + phi * trend)
        trend = beta * (level - prev_level) + (1 - beta) * phi * trend
    return level, trend, fitted


def _fit(values: np.ndarray) -> tuple[float, float, float, float, np.ndarray]:
    """Grid search alpha/beta on in-sample MAE. Small grid, deterministic, fast."""
    best = None
    for alpha in (0.05, 0.1, 0.2, 0.35, 0.5):
        for beta in (0.0, 0.02, 0.05, 0.1):
            level, trend, fitted = _holt(values, alpha, beta, 0.95)
            mae = float(np.mean(np.abs(values - fitted)))
            if best is None or mae < best[0]:
                best = (mae, alpha, beta, level, trend, fitted)
    mae, alpha, beta, level, trend, fitted = best
    return level, trend, alpha, beta, fitted


def _project(series: pd.Series, horizon: int) -> tuple[np.ndarray, float]:
    values = series.to_numpy(dtype="float64")
    level, trend, _, _, fitted = _fit(values)
    dow = _dow_index(series)

    # Residuals must be measured against the seasonal fit, not the level fit.
    # Skipping this inflates sigma by the weekly swing and oversizes safety stock.
    in_sample_seasonal = fitted * np.array([dow[ts.dayofweek] for ts in series.index])
    residual_sigma = (
        float(np.std(values - in_sample_seasonal, ddof=1)) if len(values) > 2 else 0.0
    )

    start = series.index[-1] + pd.Timedelta(days=1)
    future = pd.date_range(start, periods=horizon, freq="D")
    base = np.array([max(level + 0.95 * trend * (h + 1), 0.0) for h in range(horizon)])
    seasonal = np.array([dow[ts.dayofweek] for ts in future])
    return np.maximum(base * seasonal, 0.0), residual_sigma


def backtest(series: pd.Series, horizon: int = 7, folds: int = 4) -> dict:
    """Rolling origin. Compares the model against 'next week looks like last week'."""
    if len(series) < MIN_HISTORY_DAYS + horizon * folds:
        return {"status": "insufficient_history", "folds": 0}

    model_errors, baseline_errors = [], []
    for fold in range(folds, 0, -1):
        cutoff = len(series) - horizon * fold
        train, test = series.iloc[:cutoff], series.iloc[cutoff : cutoff + horizon]
        if len(train) < MIN_HISTORY_DAYS or len(test) < horizon:
            continue
        prediction, _ = _project(train, horizon)
        baseline = train.tail(horizon).to_numpy(dtype="float64")  # seasonal naive, lag 7
        actual = test.to_numpy(dtype="float64")
        model_errors.append(np.mean(np.abs(prediction - actual)))
        baseline_errors.append(np.mean(np.abs(baseline - actual)))

    if not model_errors:
        return {"status": "insufficient_history", "folds": 0}

    model_mae = float(np.mean(model_errors))
    baseline_mae = float(np.mean(baseline_errors))
    skill = 1 - model_mae / baseline_mae if baseline_mae > 0 else 0.0
    return {
        "status": "ok",
        "folds": len(model_errors),
        "horizon_days": horizon,
        "model_mae": round(model_mae, 3),
        "seasonal_naive_mae": round(baseline_mae, 3),
        "skill_vs_baseline": round(skill, 3),
        "beats_baseline": model_mae < baseline_mae,
    }


class DemandForecastModule(AIModule):
    key = "forecasting"
    name = "Demand forecast and reorder plan"
    description = (
        "Projects daily dispensing per drug, sizes safety stock from observed variability, "
        "and returns a reorder point with a backtested error estimate."
    )
    status = ModuleStatus.IMPLEMENTED
    requires = ["dispense history (60+ days per drug per store)", "supplier lead times"]

    def run(self, session: Session, **kwargs: Any) -> ModuleResult:
        drug_id: int = kwargs["drug_id"]
        store_id: int = kwargs["store_id"]
        horizon: int = int(kwargs.get("horizon_days") or settings.forecast_horizon_days)
        as_of: date = kwargs.get("as_of") or today()

        drug = session.get(Drug, drug_id)
        if drug is None:
            raise ValueError(f"unknown drug {drug_id}")

        series = daily_demand(session, drug_id, store_id=store_id, end=as_of)
        stock = inventory.on_hand(session, drug_id, store_id, as_of=as_of)
        lead_time = drug.lead_time_days or settings.default_lead_time_days
        service_level = drug.service_level or settings.default_service_level
        z = NormalDist().inv_cdf(min(max(service_level, 0.5), 0.999))

        notes: list[str] = []
        if series.empty or len(series) < 14:
            return ModuleResult(
                module=self.key,
                generated_at=datetime.now(UTC).isoformat(),
                confidence="none",
                notes=["Not enough dispense history to forecast. Showing stock only."],
                data={
                    "drug_id": drug_id,
                    "store_id": store_id,
                    "drug_name": drug.name,
                    "on_hand": stock,
                    "history_days": int(len(series)),
                    "forecast": [],
                },
            )

        zero_share = float((series == 0).mean())
        intermittent = zero_share > INTERMITTENT_ZERO_SHARE
        if intermittent:
            notes.append(
                f"Demand is intermittent ({zero_share:.0%} zero-days). Point forecasts are "
                "unreliable here; treat the reorder point as the decision, not the daily curve."
            )
        if len(series) < MIN_HISTORY_DAYS:
            notes.append(f"Only {len(series)} days of history; below the {MIN_HISTORY_DAYS}-day floor.")

        forecast, sigma = _project(series, horizon)
        mean_daily = float(series.tail(90).mean())
        lead_time_demand = float(forecast[:lead_time].sum()) if horizon >= lead_time else mean_daily * lead_time
        safety_stock = z * sigma * (lead_time**0.5)
        reorder_point = lead_time_demand + safety_stock

        cumulative = np.cumsum(forecast)
        stockout_day = next((i for i, total in enumerate(cumulative) if total >= stock), None)
        stockout_date = (as_of + timedelta(days=int(stockout_day) + 1)).isoformat() if stockout_day is not None else None
        days_of_supply = round(stock / mean_daily, 1) if mean_daily > 0 else None

        target_stock = reorder_point + mean_daily * lead_time
        recommended_order = max(int(round(target_stock - stock)), 0)

        quality = backtest(series)
        if quality.get("status") == "ok" and not quality["beats_baseline"]:
            notes.append(
                "Model does not beat the seasonal-naive baseline on backtest. "
                "Use the baseline number and investigate before trusting this forecast."
            )

        confidence = "high"
        if intermittent or len(series) < MIN_HISTORY_DAYS or quality.get("status") != "ok":
            confidence = "low"
        elif not quality.get("beats_baseline", False):
            confidence = "medium"

        return ModuleResult(
            module=self.key,
            generated_at=datetime.now(UTC).isoformat(),
            confidence=confidence,
            notes=notes,
            data={
                "drug_id": drug_id,
                "store_id": store_id,
                "drug_name": drug.name,
                "on_hand": stock,
                "history_days": int(len(series)),
                "mean_daily_demand": round(mean_daily, 2),
                "residual_sigma": round(sigma, 2),
                "lead_time_days": lead_time,
                "service_level": service_level,
                "safety_stock": round(safety_stock, 1),
                "reorder_point": round(reorder_point, 1),
                "should_order_now": stock <= reorder_point,
                "recommended_order_units": recommended_order,
                "days_of_supply": days_of_supply,
                "projected_stockout_date": stockout_date,
                "forecast": [
                    {"date": (as_of + timedelta(days=i + 1)).isoformat(), "units": round(float(v), 2)}
                    for i, v in enumerate(forecast)
                ],
                "backtest": quality,
            },
        )


forecast_module = register(DemandForecastModule())
