from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from .models import DailyRecord, DailySnapshot, RecoveryData, SleepData, SubjectiveData, UserProfile


def _to_date(value: str) -> date:
    return date.fromisoformat(value)


def _to_int(value):
    if value is None:
        return None
    return int(value)


def _to_float(value):
    if value is None:
        return None
    return float(value)


def load_daily_record(path: str | Path) -> DailyRecord:
    p = Path(path)
    raw = json.loads(p.read_text(encoding="utf-8"))

    up = raw.get("user_profile", {})
    ds = raw.get("daily_snapshot", {})
    sleep = ds.get("sleep", {})
    rec = ds.get("recovery", {})
    subj = ds.get("subjective", {})

    user_profile = UserProfile(
        user_id=str(up.get("user_id", "unknown")),
        age=_to_int(up.get("age")),
        sex=up.get("sex"),
        height_cm=_to_float(up.get("height_cm")),
        weight_kg=_to_float(up.get("weight_kg")),
        training_goal=up.get("training_goal"),
        max_hr=_to_int(up.get("max_hr")),
        resting_hr_baseline=_to_int(up.get("resting_hr_baseline")),
        hrv_baseline_rmssd=_to_float(up.get("hrv_baseline_rmssd")),
        injury_notes=up.get("injury_notes"),
    )

    snapshot = DailySnapshot(
        date=_to_date(ds.get("date", date.today().isoformat())),
        sleep=SleepData(duration_min=_to_int(sleep.get("duration_min")), score=_to_int(sleep.get("score"))),
        recovery=RecoveryData(
            hrv_rmssd=_to_float(rec.get("hrv_rmssd")),
            resting_hr=_to_int(rec.get("resting_hr")),
            body_battery=_to_int(rec.get("body_battery")),
        ),
        steps=_to_int(ds.get("steps")),
        subjective=SubjectiveData(
            soreness=_to_int(subj.get("soreness")),
            stress=_to_int(subj.get("stress")),
            mood=_to_int(subj.get("mood")),
            notes=subj.get("notes"),
        ),
    )

    workouts = raw.get("workouts") or []
    return DailyRecord(user_profile=user_profile, daily_snapshot=snapshot, workouts=workouts)


def load_records_from_dir(data_dir: str | Path) -> list[DailyRecord]:
    root = Path(data_dir)
    records: list[DailyRecord] = []
    for path in sorted(root.glob("*.json")):
        try:
            records.append(load_daily_record(path))
        except Exception:
            # Keep ingestion robust for mixed files.
            continue
    return records


def write_markdown(path: str | Path, content: str) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p

