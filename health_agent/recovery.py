from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any


def compute_recovery_status(recovery: dict[str, Any]) -> dict[str, Any]:
    reasons: list[str] = []
    sleep_score = recovery.get("sleep_quality")
    sleep_hours = recovery.get("sleep_hours")
    hrv_night = recovery.get("hrv_night")
    hrv_7d = recovery.get("hrv_7d")
    rhr = recovery.get("rhr")
    rhr_7d = recovery.get("rhr_7d") or recovery.get("rhr_baseline")
    body_battery = recovery.get("body_battery_morning")

    flag = "yellow"
    if isinstance(sleep_hours, (int, float)) and sleep_hours < 6:
        reasons.append(f"sleep_hours={sleep_hours}")
        flag = "red"
    if isinstance(sleep_score, (int, float)) and sleep_score < 60:
        reasons.append(f"sleep_score={sleep_score}")
        flag = "red"

    if isinstance(hrv_night, (int, float)) and isinstance(hrv_7d, (int, float)) and hrv_7d > 0:
        delta = hrv_night - hrv_7d
        if delta <= -8:
            reasons.append(f"hrv_drop={delta}")
            flag = "red"
        elif delta <= -4 and flag != "red":
            reasons.append(f"hrv_slight_drop={delta}")

    if isinstance(rhr, (int, float)) and isinstance(rhr_7d, (int, float)):
        delta = rhr - rhr_7d
        if delta >= 6:
            reasons.append(f"rhr_up={delta}")
            flag = "red"
        elif delta >= 3 and flag != "red":
            reasons.append(f"rhr_slight_up={delta}")

    if isinstance(body_battery, (int, float)):
        if body_battery < 40:
            reasons.append(f"bb_low={body_battery}")
            flag = "red"
        elif body_battery < 60 and flag != "red":
            reasons.append(f"bb_mid={body_battery}")

    good_sleep = isinstance(sleep_hours, (int, float)) and isinstance(sleep_score, (int, float)) and sleep_hours >= 7 and sleep_score >= 75
    good_hrv = isinstance(hrv_night, (int, float)) and isinstance(hrv_7d, (int, float)) and hrv_night >= hrv_7d
    good_bb = isinstance(body_battery, (int, float)) and body_battery >= 75
    if flag != "red" and good_sleep and (good_hrv or good_bb):
        flag = "green"
        reasons.append("upgrade_green")

    readiness = "ok"
    if flag == "red":
        readiness = "low"
    elif flag == "green":
        readiness = "high"
    return {"recovery_flag": flag, "readiness_hint": readiness, "reasons": reasons}


def _safe_read_json(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not p.exists():
        return {}
    try:
        obj = json.loads(p.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def _normalize_recovery_item(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "date": item.get("date"),
        "sleep_hours": item.get("sleep_hours"),
        "sleep_quality": item.get("sleep_quality"),
        "hrv_night": item.get("hrv_night"),
        "hrv_7d": item.get("hrv_7d"),
        "rhr": item.get("rhr"),
        "rhr_7d": item.get("rhr_7d") or item.get("rhr_baseline"),
        "body_battery_morning": item.get("body_battery_morning"),
        "notes": item.get("notes"),
    }


def upsert_recovery_entries(path: str | Path, entries: list[dict[str, Any]]) -> Path:
    p = Path(path)
    obj = _safe_read_json(p)
    by_date = obj.get("by_date") if isinstance(obj.get("by_date"), dict) else {}

    # Backward compatibility: single-day recovery json.
    if not by_date and obj.get("date"):
        d = str(obj.get("date"))
        by_date[d] = _normalize_recovery_item(obj)

    for e in entries:
        if not isinstance(e, dict):
            continue
        d = str(e.get("date") or "").strip()
        if not d:
            continue
        by_date[d] = _normalize_recovery_item(e)

    out = {"by_date": dict(sorted(by_date.items(), key=lambda kv: kv[0]))}
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def load_recovery_for_date(path: str | Path, date_str: str) -> dict[str, Any]:
    p = Path(path)
    if not p.exists():
        return {}
    try:
        obj = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if isinstance(obj, dict):
        by_date = obj.get("by_date")
        if isinstance(by_date, dict):
            rec = by_date.get(date_str)
            return rec if isinstance(rec, dict) else {}
        # Backward compatibility: old single-day format.
        if obj.get("date") == date_str:
            return _normalize_recovery_item(obj)
    return {}


def parse_recovery_input_file(path: str | Path) -> list[dict[str, Any]]:
    p = Path(path)
    raw = p.read_text(encoding="utf-8").strip()
    if not raw:
        return []
    try:
        obj = json.loads(raw)
        if isinstance(obj, dict):
            return [obj]
        if isinstance(obj, list):
            return [x for x in obj if isinstance(x, dict)]
    except Exception:
        pass
    # fallback: JSONL
    out: list[dict[str, Any]] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                out.append(obj)
        except Exception:
            continue
    return out


def prompt_and_save_recovery(path: str | Path) -> Path:
    def ask(prompt: str, cast=None):
        value = input(prompt).strip()
        if value == "":
            return None
        if cast is None:
            return value
        try:
            return cast(value)
        except Exception:
            print("格式错误，请重新输入（或回车跳过）")
            return ask(prompt, cast=cast)

    today = date.today().isoformat()
    obj = {
        "date": today,
        "sleep_hours": ask("睡眠时长（小时，如 7.2）: ", float),
        "sleep_quality": ask("睡眠评分 0-100: ", int),
        "hrv_night": ask("昨夜 HRV: ", int),
        "hrv_7d": ask("HRV 7日均值: ", int),
        "rhr": ask("静息心率 RHR: ", int),
        "body_battery_morning": ask("Body Battery: ", int),
        "notes": ask("备注（可选）: ", str),
    }
    return upsert_recovery_entries(path, [obj])
