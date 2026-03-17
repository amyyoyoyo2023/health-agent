from __future__ import annotations

from datetime import date, datetime
from typing import Any


def _parse_date(s: str) -> date:
    return datetime.strptime(s, "%Y-%m-%d").date()


def _get_num(d: dict[str, Any], key: str) -> float | None:
    v = d.get(key)
    if v is None:
        return None
    try:
        return float(v)
    except Exception:
        return None


def estimate_session_load(workout: dict[str, Any]) -> float:
    duration = _get_num(workout, "duration_min") or 0.0
    rpe = _get_num(workout, "rpe")
    if rpe is not None:
        return duration * rpe

    avg_hr = _get_num(workout, "avg_hr")
    if avg_hr is not None:
        if avg_hr < 120:
            mapped_rpe = 4.5
        elif avg_hr < 135:
            mapped_rpe = 5.5
        elif avg_hr < 150:
            mapped_rpe = 6.5
        elif avg_hr < 165:
            mapped_rpe = 7.5
        else:
            mapped_rpe = 8.5
        return duration * mapped_rpe

    return duration * 5.0


def compute_load_metrics(history: dict[str, Any], today_str: str) -> dict[str, Any]:
    workouts: list[dict[str, Any]] = history.get("workouts", []) or []
    today = _parse_date(today_str)
    by_day: dict[date, float] = {}

    for workout in workouts:
        ds = workout.get("date")
        if not ds:
            continue
        try:
            workout_date = _parse_date(ds)
        except Exception:
            continue
        if workout_date > today:
            continue
        by_day[workout_date] = by_day.get(workout_date, 0.0) + estimate_session_load(workout)

    def avg_over_days(days: int) -> float:
        total = 0.0
        for i in range(days):
            d = today.fromordinal(today.toordinal() - i)
            total += by_day.get(d, 0.0)
        return total / float(days)

    atl_7d = avg_over_days(7)
    ctl_28d = avg_over_days(28)
    acwr = (atl_7d / ctl_28d) if ctl_28d > 1e-6 else None

    daily_loads = [
        {
            "date": today.fromordinal(today.toordinal() - i).isoformat(),
            "load": round(by_day.get(today.fromordinal(today.toordinal() - i), 0.0), 2),
        }
        for i in range(28)
    ][::-1]

    return {
        "atl_7d": round(atl_7d, 2),
        "ctl_28d": round(ctl_28d, 2),
        "acwr": round(acwr, 3) if acwr is not None else None,
        "daily_loads_28d": daily_loads,
    }


def load_gate_from_acwr(acwr: float | None) -> dict[str, str]:
    if acwr is None:
        return {"load_gate": "unknown", "rule": "ACWR unavailable; use conservative load."}
    if acwr > 1.30:
        return {"load_gate": "no-intensity", "rule": "ACWR>1.30: avoid intensity and reduce load."}
    if acwr > 1.10:
        return {"load_gate": "limit-intensity", "rule": "1.10<ACWR<=1.30: limit intensity."}
    return {"load_gate": "ok", "rule": "ACWR<=1.10: load is stable."}

