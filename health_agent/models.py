from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any


@dataclass
class UserProfile:
    user_id: str
    age: int | None
    sex: str | None
    height_cm: float | None
    weight_kg: float | None
    training_goal: str | None
    max_hr: int | None
    resting_hr_baseline: int | None
    hrv_baseline_rmssd: float | None
    injury_notes: str | None


@dataclass
class SleepData:
    duration_min: int | None
    score: int | None


@dataclass
class RecoveryData:
    hrv_rmssd: float | None
    resting_hr: int | None
    body_battery: int | None


@dataclass
class SubjectiveData:
    soreness: int | None
    stress: int | None
    mood: int | None
    notes: str | None


@dataclass
class DailySnapshot:
    date: date
    sleep: SleepData
    recovery: RecoveryData
    steps: int | None
    subjective: SubjectiveData


@dataclass
class DailyRecord:
    user_profile: UserProfile
    daily_snapshot: DailySnapshot
    workouts: list[dict[str, Any]]

