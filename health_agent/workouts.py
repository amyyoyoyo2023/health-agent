from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any


def _parse_dt(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return None


def _to_date_str(s: str | None) -> str:
    dt = _parse_dt(s)
    if dt:
        return dt.date().isoformat()
    if s and len(s) >= 10:
        return s[:10]
    return ""


def load_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_workouts_raw(path: str | Path) -> list[dict[str, Any]]:
    obj = load_json(path)
    if isinstance(obj, list):
        return [x for x in obj if isinstance(x, dict)]
    if isinstance(obj, dict) and isinstance(obj.get("workouts"), list):
        return [x for x in obj["workouts"] if isinstance(x, dict)]
    return []


def normalize_workout(item: dict[str, Any]) -> dict[str, Any]:
    start_local = item.get("start_date_local")
    start_utc = item.get("start_date")
    moving_sec = item.get("moving_time_sec")
    if moving_sec is None:
        moving_sec = item.get("moving_time")
    if moving_sec is None:
        moving_sec = item.get("elapsed_time")

    duration_min = None
    try:
        if moving_sec is not None and float(moving_sec) > 0:
            duration_min = round(float(moving_sec) / 60.0, 1)
    except Exception:
        duration_min = None

    distance_m = item.get("distance_m")
    if distance_m is None:
        distance_m = item.get("distance")
    distance_km = None
    try:
        if distance_m is not None and float(distance_m) > 0:
            distance_km = round(float(distance_m) / 1000.0, 2)
    except Exception:
        distance_km = None

    date_str = item.get("date") or _to_date_str(start_local or start_utc)
    return {
        "date": date_str,
        "start_date": start_utc,
        "start_date_local": start_local,
        "type": item.get("type") or item.get("sport_type"),
        "name": item.get("name"),
        "duration_min": item.get("duration_min", duration_min),
        "distance_km": item.get("distance_km", distance_km),
        "avg_hr": item.get("avg_hr", item.get("average_heartrate")),
        "max_hr": item.get("max_hr", item.get("max_heartrate")),
    }


def to_history_workouts(raw_workouts: list[dict[str, Any]]) -> dict[str, Any]:
    workouts: list[dict[str, Any]] = []
    for item in raw_workouts:
        normalized = normalize_workout(item)
        if not normalized.get("date"):
            continue
        workouts.append(
            {
                "date": normalized["date"],
                "duration_min": normalized.get("duration_min"),
                "avg_hr": normalized.get("avg_hr"),
            }
        )
    workouts.sort(key=lambda x: x.get("date") or "")
    return {"workouts": workouts}


def activities_on_date(raw_workouts: list[dict[str, Any]], date_str: str) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for item in raw_workouts:
        normalized = normalize_workout(item)
        if normalized.get("date") != date_str:
            continue
        result.append(
            {
                "type": normalized.get("type"),
                "name": normalized.get("name"),
                "minutes": normalized.get("duration_min"),
                "distance_km": normalized.get("distance_km"),
                "avg_hr": normalized.get("avg_hr"),
            }
        )
    return result


def summarize_recent_workouts(raw_workouts: list[dict[str, Any]], today_date: str, days: int = 7) -> dict[str, Any]:
    try:
        today_d = datetime.fromisoformat(today_date).date()
    except Exception:
        today_d = date.today()
    start_d = today_d.fromordinal(today_d.toordinal() - days + 1)

    within: list[dict[str, Any]] = []
    for item in raw_workouts:
        normalized = normalize_workout(item)
        ds = normalized.get("date")
        if not ds:
            continue
        try:
            d = datetime.fromisoformat(ds).date()
        except Exception:
            continue
        if start_d <= d <= today_d:
            within.append(normalized)

    total_minutes = 0.0
    type_counts: dict[str, int] = {}
    for item in within:
        workout_type = item.get("type") or "Unknown"
        type_counts[workout_type] = type_counts.get(workout_type, 0) + 1
        if isinstance(item.get("duration_min"), (int, float)):
            total_minutes += float(item["duration_min"])

    return {
        "count": len(within),
        "minutes": round(total_minutes, 1),
        "types": type_counts,
    }


def _intensity_bucket(avg_hr: Any) -> str:
    if avg_hr is None:
        return "unknown"
    try:
        x = float(avg_hr)
    except Exception:
        return "unknown"
    if x < 120:
        return "low"
    if x < 145:
        return "mid"
    return "high"


def summarize_workouts_for_days(raw_workouts: list[dict[str, Any]], today_date: str, days: int) -> dict[str, Any]:
    try:
        today_d = datetime.fromisoformat(today_date).date()
    except Exception:
        today_d = date.today()
    start_d = today_d.fromordinal(today_d.toordinal() - days + 1)

    window: list[dict[str, Any]] = []
    for item in raw_workouts:
        normalized = normalize_workout(item)
        ds = normalized.get("date")
        if not ds:
            continue
        try:
            d = datetime.fromisoformat(ds).date()
        except Exception:
            continue
        if start_d <= d <= today_d:
            window.append(normalized)

    window.sort(key=lambda x: (x.get("date") or "", x.get("name") or ""))
    totals = {"count": 0, "minutes": 0.0, "types": {}}
    intensity = {"low": 0, "mid": 0, "high": 0, "unknown": 0}
    long_days = 0

    for item in window:
        totals["count"] += 1
        workout_type = item.get("type") or "Unknown"
        totals["types"][workout_type] = totals["types"].get(workout_type, 0) + 1
        duration = item.get("duration_min")
        if isinstance(duration, (int, float)):
            totals["minutes"] += float(duration)
        intensity[_intensity_bucket(item.get("avg_hr"))] += 1
        dist = item.get("distance_km")
        if (isinstance(dist, (int, float)) and dist >= 20) or (isinstance(duration, (int, float)) and duration >= 60):
            long_days += 1

    last_activity = window[-1] if window else None
    days_since = None
    if last_activity and last_activity.get("date"):
        try:
            days_since = (today_d - datetime.fromisoformat(last_activity["date"]).date()).days
        except Exception:
            days_since = None

    return {
        "today": [w for w in window if w.get("date") == today_date],
        "last_n_days": window,
        "last_activity": last_activity,
        "last_activity_date": (last_activity or {}).get("date"),
        "days_since_last_activity": days_since,
        "intensity": intensity,
        "long_days": long_days,
        "totals": {
            "count": totals["count"],
            "minutes": round(totals["minutes"], 1),
            "types": totals["types"],
        },
    }
