from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from .workouts import activities_on_date


def _read_json(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    if not p.exists():
        return {}
    try:
        obj = json.loads(p.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def _write_json(path: str | Path, obj: dict[str, Any]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def iso_week_key(date_str: str) -> str:
    d = datetime.fromisoformat(date_str).date()
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def _default_theme(week_key: str) -> str:
    themes = [
        "塞尔达·海拉鲁探索周",
        "塞尔达·神庙挑战周",
        "塞尔达·王国守护周",
    ]
    idx = int(week_key.split("W")[-1]) % len(themes)
    return themes[idx]


def _weekly_targets(long_term_goal: str, body_profile: dict[str, Any], wk7: dict[str, Any]) -> dict[str, Any]:
    goal = (long_term_goal or "").strip() or "general_health"
    fat_rate = body_profile.get("body_fat_rate") or body_profile.get("body_fat_pct") or 23.8
    weekly_minutes = (wk7.get("totals") or {}).get("minutes") or 0

    if "马甲线" in goal:
        target_minutes = 230 if weekly_minutes < 200 else 260
        strength_days = 2
        core_days = 3
        protein_note = "蛋白优先，每餐保证优质蛋白来源"
    else:
        target_minutes = 200
        strength_days = 2
        core_days = 2
        protein_note = "均衡饮食，保证恢复"

    return {
        "long_term_goal": goal,
        "weekly_minutes_target": target_minutes,
        "strength_days_target": strength_days,
        "core_days_target": core_days,
        "body_fat_reference": fat_rate,
        "nutrition_focus": protein_note,
    }


def _week_stages() -> list[dict[str, Any]]:
    return [
        {"day_index": 1, "name": "关卡1 起步", "focus": "稳定有氧 + 激活核心"},
        {"day_index": 2, "name": "关卡2 进阶", "focus": "力量基础 + 动作质量"},
        {"day_index": 3, "name": "关卡3 续航", "focus": "低中强度耐力"},
        {"day_index": 4, "name": "关卡4 恢复", "focus": "主动恢复 + 灵活性"},
        {"day_index": 5, "name": "关卡5 冲刺前", "focus": "中等刺激 + 核心"},
        {"day_index": 6, "name": "关卡6 稳态", "focus": "连续性与执行"},
        {"day_index": 7, "name": "关卡7 收官", "focus": "周复盘与恢复"},
    ]


def get_or_create_week_state(
    weekly_state_path: str | Path,
    today_date: str,
    long_term_goal: str,
    body_profile: dict[str, Any],
    wk7_summary: dict[str, Any],
) -> dict[str, Any]:
    week_key = iso_week_key(today_date)
    obj = _read_json(weekly_state_path)
    if obj.get("week_key") == week_key:
        return obj

    state = {
        "week_key": week_key,
        "start_date": _monday_of_week(today_date),
        "theme": _default_theme(week_key),
        "targets": _weekly_targets(long_term_goal, body_profile, wk7_summary),
        "stages": _week_stages(),
        "daily_closure": {},
        "total_points": 0,
    }
    _write_json(weekly_state_path, state)
    return state


def _monday_of_week(date_str: str) -> str:
    d = datetime.fromisoformat(date_str).date()
    monday = d - timedelta(days=d.weekday())
    return monday.isoformat()


def stage_for_date(week_state: dict[str, Any], date_str: str) -> dict[str, Any]:
    monday = datetime.fromisoformat(week_state.get("start_date", date_str)).date()
    d = datetime.fromisoformat(date_str).date()
    idx = max(1, min(7, (d - monday).days + 1))
    for s in week_state.get("stages", []):
        if s.get("day_index") == idx:
            return s
    return {"day_index": idx, "name": f"关卡{idx}", "focus": "稳步推进"}


def previous_date(date_str: str) -> str:
    d = datetime.fromisoformat(date_str).date()
    return (d - timedelta(days=1)).isoformat()


def _infer_planned_intensity(morning_report: dict[str, Any]) -> str:
    text = " ".join([str(morning_report.get("summary", ""))] + [str(x) for x in (morning_report.get("today_plan") or [])])
    if any(k in text for k in ["休息", "恢复", "轻活动", "拉伸"]):
        return "low"
    if any(k in text for k in ["间歇", "冲刺", "大重量", "高强度", "阈值"]):
        return "high"
    return "mid"


def _infer_actual_intensity(today_acts: list[dict[str, Any]]) -> str:
    if not today_acts:
        return "rest"
    hrs: list[float] = []
    for a in today_acts:
        hr = a.get("avg_hr")
        if isinstance(hr, (int, float)):
            hrs.append(float(hr))
    if not hrs:
        return "mid"
    avg = sum(hrs) / len(hrs)
    # Keep low bucket a bit wider so easy aerobic sessions are not over-classified as mid.
    if avg < 128:
        return "low"
    if avg < 145:
        return "mid"
    return "high"


@dataclass
class ClosureResult:
    score: int
    status: str
    note: str
    tomorrow_adjustment: str
    planned_intensity: str
    actual_intensity: str
    sport_alignment: str


def score_daily_closure(morning_report: dict[str, Any], raw_workouts: list[dict[str, Any]], date_str: str) -> ClosureResult:
    planned = _infer_planned_intensity(morning_report)
    today_acts = activities_on_date(raw_workouts, date_str)
    actual = _infer_actual_intensity(today_acts)
    anchor = " ".join([str(x) for x in (morning_report.get("today_plan") or [])])
    act_text = " ".join([str(a.get("type") or "") + " " + str(a.get("name") or "") for a in today_acts])
    sport_alignment = "unknown"
    if anchor:
        if any(k in anchor for k in ["骑", "跑", "划船", "力量", "步行"]):
            if (
                ("骑" in anchor and "Ride" in act_text)
                or ("跑" in anchor and "Run" in act_text)
                or ("划船" in anchor and "Row" in act_text)
                or ("力量" in anchor and "Weight" in act_text)
                or ("步行" in anchor and "Walk" in act_text)
            ):
                sport_alignment = "matched"
            else:
                sport_alignment = "mismatched"

    if planned == "low" and actual in {"rest", "low"}:
        return ClosureResult(
            95,
            "excellent",
            "与晨报恢复策略高度一致。",
            "明天可按恢复表现回到低中强度。",
            planned,
            actual,
            sport_alignment,
        )
    if planned == "low" and actual == "mid" and sport_alignment == "matched":
        return ClosureResult(
            84,
            "aligned",
            "实际刺激略高于低强度目标，但项目与节奏总体可控。",
            "明天维持低强度或恢复，避免连续加码。",
            planned,
            actual,
            sport_alignment,
        )
    if planned == "mid" and actual in {"low", "mid"}:
        return ClosureResult(
            88,
            "aligned",
            "执行与晨报计划基本一致。",
            "维持当前节奏，避免突然加码。",
            planned,
            actual,
            sport_alignment,
        )
    if planned == "high" and actual in {"mid", "high"}:
        return ClosureResult(
            85,
            "aligned",
            "完成了目标刺激，负荷匹配度良好。",
            "明天优先恢复与技术巩固。",
            planned,
            actual,
            sport_alignment,
        )
    if planned == "mid" and actual == "high":
        return ClosureResult(
            58,
            "deviated",
            "实际强度高于晨报建议，存在过载风险。",
            "次日降载：低强度有氧或恢复日。",
            planned,
            actual,
            sport_alignment,
        )
    if planned == "low" and actual == "high":
        return ClosureResult(
            40,
            "deviated",
            "与恢复导向计划明显偏离。",
            "次日必须恢复，取消高强度。",
            planned,
            actual,
            sport_alignment,
        )
    if planned == "high" and actual == "rest":
        return ClosureResult(
            62,
            "partial",
            "训练刺激未完成，可视为策略调整。",
            "次日按体感补中等强度，不追补课。",
            planned,
            actual,
            sport_alignment,
        )
    return ClosureResult(
        70,
        "partial",
        "执行与计划部分一致。",
        "明天按晨间恢复再做小幅调整。",
        planned,
        actual,
        sport_alignment,
    )


def update_daily_context(daily_context_path: str | Path, date_str: str, patch: dict[str, Any]) -> dict[str, Any]:
    obj = _read_json(daily_context_path)
    days = obj.setdefault("days", {})
    day = days.setdefault(date_str, {})
    day.update(patch)
    _write_json(daily_context_path, obj)
    return obj


def get_daily_context(daily_context_path: str | Path, date_str: str) -> dict[str, Any]:
    obj = _read_json(daily_context_path)
    return ((obj.get("days") or {}).get(date_str) or {})


def update_week_progress(weekly_state_path: str | Path, date_str: str, closure: ClosureResult) -> dict[str, Any]:
    state = _read_json(weekly_state_path)
    if not state:
        return {}
    daily = state.setdefault("daily_closure", {})
    daily[date_str] = {"score": closure.score, "status": closure.status}
    state["total_points"] = int(sum(v.get("score", 0) for v in daily.values()))
    _write_json(weekly_state_path, state)
    return state


def week_plan_lines(week_state: dict[str, Any]) -> list[str]:
    targets = week_state.get("targets") or {}
    lines: list[str] = []
    lines.append(
        f"本周目标：总训练 {targets.get('weekly_minutes_target', 220)} 分钟，力量 {targets.get('strength_days_target', 2)} 天，核心 {targets.get('core_days_target', 3)} 天。"
    )
    for s in week_state.get("stages", []):
        lines.append(f"D{s.get('day_index')}: {s.get('name')}｜{s.get('focus')}")
    return lines


def weekly_recap_summary(week_state: dict[str, Any]) -> dict[str, Any]:
    daily = week_state.get("daily_closure") or {}
    if not daily:
        return {"completion_rate": 0, "avg_score": 0, "deviated_days": 0}
    scores = [int(v.get("score", 0)) for v in daily.values()]
    deviated = sum(1 for v in daily.values() if v.get("status") == "deviated")
    completion_rate = round(100.0 * len(daily) / 7.0, 1)
    avg_score = round(sum(scores) / len(scores), 1) if scores else 0
    return {"completion_rate": completion_rate, "avg_score": avg_score, "deviated_days": deviated}


def next_week_draft(week_state: dict[str, Any], recap: dict[str, Any]) -> dict[str, Any]:
    targets = dict(week_state.get("targets") or {})
    minutes = int(targets.get("weekly_minutes_target", 220))
    deviated = int(recap.get("deviated_days", 0))
    avg_score = float(recap.get("avg_score", 0))

    if deviated >= 3 or avg_score < 65:
        minutes = max(180, minutes - 40)
        intensity_days = 1
        focus = "先恢复连续性，减少高强度"
    elif avg_score >= 85 and deviated <= 1:
        minutes = min(320, minutes + 20)
        intensity_days = 2
        focus = "稳中小幅进阶"
    else:
        intensity_days = 1
        focus = "维持当前节奏，控制波动"

    return {
        "weekly_minutes_target": minutes,
        "intensity_days_target": intensity_days,
        "strength_days_target": targets.get("strength_days_target", 2),
        "core_days_target": targets.get("core_days_target", 3),
        "focus": focus,
        "draft_week_recipe": [
            "D1 低中强度有氧 + 核心激活",
            "D2 力量基础（全身）",
            "D3 低强度恢复",
            "D4 中等耐力有氧",
            "D5 力量 + 核心",
            "D6 低强度活动或休息",
            "D7 周复盘与恢复",
        ],
    }
