from __future__ import annotations

from dataclasses import dataclass
from statistics import mean

from .models import DailyRecord


@dataclass
class ReadinessResult:
    score: int
    level: str
    reasons: list[str]
    action: str


def _safe_mean(values: list[float]) -> float | None:
    if not values:
        return None
    return mean(values)


def evaluate_readiness(record: DailyRecord) -> ReadinessResult:
    score = 50
    reasons: list[str] = []

    sleep_score = record.daily_snapshot.sleep.score
    if sleep_score is not None:
        if sleep_score >= 85:
            score += 20
            reasons.append("睡眠评分较高")
        elif sleep_score >= 70:
            score += 8
            reasons.append("睡眠评分中等")
        else:
            score -= 12
            reasons.append("睡眠评分偏低")
    else:
        reasons.append("缺少睡眠评分，降低结论置信度")

    body_battery = record.daily_snapshot.recovery.body_battery
    if body_battery is not None:
        if body_battery >= 75:
            score += 12
            reasons.append("身体电量充足")
        elif body_battery >= 50:
            score += 5
            reasons.append("身体电量一般")
        else:
            score -= 10
            reasons.append("身体电量偏低")

    resting_hr = record.daily_snapshot.recovery.resting_hr
    base_rhr = record.user_profile.resting_hr_baseline
    if resting_hr is not None and base_rhr is not None:
        delta = resting_hr - base_rhr
        if delta >= 6:
            score -= 12
            reasons.append(f"静息心率较基线升高 {delta} bpm")
        elif delta <= -3:
            score += 8
            reasons.append(f"静息心率较基线更优 ({delta} bpm)")

    hrv = record.daily_snapshot.recovery.hrv_rmssd
    hrv_base = record.user_profile.hrv_baseline_rmssd
    if hrv is not None and hrv_base is not None and hrv_base > 0:
        ratio = hrv / hrv_base
        if ratio < 0.8:
            score -= 14
            reasons.append("HRV 显著低于基线")
        elif ratio >= 1.1:
            score += 10
            reasons.append("HRV 高于基线")

    soreness = record.daily_snapshot.subjective.soreness
    if soreness is not None and soreness >= 7:
        score -= 12
        reasons.append("主观酸痛较高")

    stress = record.daily_snapshot.subjective.stress
    if stress is not None and stress >= 7:
        score -= 8
        reasons.append("主观压力较高")

    score = max(0, min(100, score))
    if score >= 75:
        level = "high"
        action = "可进行中高强度训练（主课 + 轻量补充）"
    elif score >= 55:
        level = "medium"
        action = "建议中低强度有氧或技术训练，控制总量"
    else:
        level = "low"
        action = "优先恢复：轻活动、拉伸、睡眠和营养"

    return ReadinessResult(score=score, level=level, reasons=reasons, action=action)


def build_training_plan(record: DailyRecord, readiness: ReadinessResult) -> list[str]:
    goal = (record.user_profile.training_goal or "").lower()

    if readiness.level == "low":
        return [
            "20-40 分钟低强度步行或骑行（RPE 2-3）",
            "10 分钟灵活性训练（髋/踝/胸椎）",
            "晚上提前 30-60 分钟入睡",
        ]

    if goal in {"general_health", "health", "wellness"}:
        if readiness.level == "high":
            return [
                "主训练：45-60 分钟二区有氧（可跑步/骑行）",
                "附加：20 分钟全身力量（推/拉/蹲）",
                "训练后 10 分钟拉伸和补水",
            ]
        return [
            "30-45 分钟二区有氧（RPE 4-5）",
            "15 分钟核心稳定训练",
            "日步数目标：>= 8000",
        ]

    return [
        "30-50 分钟轻到中等强度有氧",
        "15-20 分钟目标专项辅助练习",
        "记录主观疲劳与训练完成度，供明日调整",
    ]


def weekly_summary(records: list[DailyRecord]) -> dict:
    if not records:
        return {
            "days": 0,
            "avg_sleep_score": None,
            "avg_rhr": None,
            "avg_body_battery": None,
            "total_workouts": 0,
            "alerts": ["本周暂无可用数据"],
        }

    sleep_scores = [r.daily_snapshot.sleep.score for r in records if r.daily_snapshot.sleep.score is not None]
    rhrs = [r.daily_snapshot.recovery.resting_hr for r in records if r.daily_snapshot.recovery.resting_hr is not None]
    batteries = [
        r.daily_snapshot.recovery.body_battery
        for r in records
        if r.daily_snapshot.recovery.body_battery is not None
    ]

    total_workouts = sum(len(r.workouts) for r in records)
    alerts: list[str] = []
    if sleep_scores and _safe_mean([float(x) for x in sleep_scores]) < 75:
        alerts.append("平均睡眠评分偏低，建议优先改善作息")
    if batteries and _safe_mean([float(x) for x in batteries]) < 55:
        alerts.append("身体电量整体偏低，建议安排恢复周")
    if total_workouts == 0:
        alerts.append("本周无训练记录，建议从 3 次短训练重新建立节奏")

    if not alerts:
        alerts.append("整体状态稳定，可按计划渐进增加训练量")

    return {
        "days": len(records),
        "avg_sleep_score": _safe_mean([float(x) for x in sleep_scores]),
        "avg_rhr": _safe_mean([float(x) for x in rhrs]),
        "avg_body_battery": _safe_mean([float(x) for x in batteries]),
        "total_workouts": total_workouts,
        "alerts": alerts,
    }

