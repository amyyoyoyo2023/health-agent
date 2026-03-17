from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path

from .advisor import ReadinessResult, build_training_plan, evaluate_readiness, weekly_summary
from .models import DailyRecord


def _fmt(v, digits: int = 1) -> str:
    if v is None:
        return "N/A"
    if isinstance(v, float):
        return f"{v:.{digits}f}"
    return str(v)


def morning_report(
    record: DailyRecord,
    load_gate: str | None = None,
    load_stats: dict | None = None,
    recovery_status: dict | None = None,
) -> str:
    readiness: ReadinessResult = evaluate_readiness(record)
    plan = build_training_plan(record, readiness)
    ds = record.daily_snapshot
    now = datetime.now().strftime("%Y-%m-%d %H:%M")

    lines = [
        f"# 早报 | {record.user_profile.user_id} | {ds.date.isoformat()}",
        "",
        f"- 生成时间: {now}",
        f"- 准备度评分: **{readiness.score}/100** ({readiness.level})",
        f"- 今日策略: {readiness.action}",
        "",
        "## 关键依据",
    ]
    lines.extend([f"- {r}" for r in readiness.reasons] or ["- 数据不足，按保守策略执行"])
    lines.extend(
        [
            "",
            "## 今日训练建议",
        ]
    )
    lines.extend([f"- {item}" for item in plan])
    lines.extend(
        [
            "",
            "## 负荷门控",
            f"- load_gate: {load_gate or 'N/A'}",
            f"- ACWR: {_fmt((load_stats or {}).get('acwr'))}",
            f"- ATL(7d): {_fmt((load_stats or {}).get('atl_7d'))}",
            f"- CTL(28d): {_fmt((load_stats or {}).get('ctl_28d'))}",
            "",
            "## 恢复输入（可选）",
            f"- recovery_flag: {(recovery_status or {}).get('recovery_flag', 'N/A')}",
            f"- readiness_hint: {(recovery_status or {}).get('readiness_hint', 'N/A')}",
            "",
            "## 今日观测数据",
            f"- 睡眠评分: {_fmt(ds.sleep.score)}",
            f"- 睡眠时长(分钟): {_fmt(ds.sleep.duration_min)}",
            f"- 静息心率: {_fmt(ds.recovery.resting_hr)}",
            f"- HRV (RMSSD): {_fmt(ds.recovery.hrv_rmssd)}",
            f"- Body Battery: {_fmt(ds.recovery.body_battery)}",
            f"- 步数: {_fmt(ds.steps)}",
            "",
            "## 多模态指导占位",
            "- 动作图: 可根据训练计划匹配动作图片库",
            "- 视频: 可输出 5-10 分钟训练短视频链接（按器械条件筛选）",
        ]
    )
    return "\n".join(lines) + "\n"


def evening_report(record: DailyRecord, today_activities: list[dict] | None = None) -> str:
    ds = record.daily_snapshot
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [
        f"# 晚报 | {record.user_profile.user_id} | {ds.date.isoformat()}",
        "",
        f"- 生成时间: {now}",
        "",
        "## 今日回顾",
        f"- 训练次数: {len(record.workouts)}",
        f"- 步数: {_fmt(ds.steps)}",
        f"- 主观酸痛: {_fmt(ds.subjective.soreness)}",
        f"- 主观压力: {_fmt(ds.subjective.stress)}",
        f"- 主观心情: {_fmt(ds.subjective.mood)}",
        "",
        "## 睡前建议",
        "- 睡前 2 小时避免高强度训练与大量进食",
        "- 如酸痛明显，进行 10 分钟低强度拉伸",
        "- 目标入睡时间固定，保证连续睡眠窗口",
    ]
    if today_activities:
        lines.extend(["", "## 今日活动明细（来自 workouts）"])
        for activity in today_activities:
            lines.append(
                f"- {activity.get('type') or 'unknown'} | {activity.get('name') or 'unknown'} | "
                f"{_fmt(activity.get('minutes'))} min | avg_hr={_fmt(activity.get('avg_hr'))}"
            )
    if ds.subjective.notes:
        lines.extend(["", "## 用户备注", f"- {ds.subjective.notes}"])
    return "\n".join(lines) + "\n"


def weekly_report(records: list[DailyRecord], workout_summary: dict | None = None, load_gate: str | None = None) -> str:
    summary = weekly_summary(records)
    dates = [r.daily_snapshot.date for r in records]
    start = min(dates).isoformat() if dates else "N/A"
    end = max(dates).isoformat() if dates else "N/A"
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [
        f"# 周报 | {start} ~ {end}",
        "",
        f"- 生成时间: {now}",
        f"- 覆盖天数: {summary['days']}",
        f"- 平均睡眠评分: {_fmt(summary['avg_sleep_score'])}",
        f"- 平均静息心率: {_fmt(summary['avg_rhr'])}",
        f"- 平均 Body Battery: {_fmt(summary['avg_body_battery'])}",
        f"- 本周训练次数: {summary['total_workouts']}",
        "",
        "## 训练汇总（workouts）",
        f"- 7日次数: {_fmt((workout_summary or {}).get('count'))}",
        f"- 7日分钟数: {_fmt((workout_summary or {}).get('minutes'))}",
        f"- 类型分布: {_fmt((workout_summary or {}).get('types'))}",
        f"- load_gate: {load_gate or 'N/A'}",
        "",
        "## 异常与建议",
    ]
    lines.extend([f"- {a}" for a in summary["alerts"]])
    lines.extend(
        [
            "",
            "## 下周执行建议",
            "- 保持 3-4 次基础训练频率（含 1-2 次力量）",
            "- 每周至少 1 天主动恢复（步行/拉伸/低强度骑行）",
            "- 每天记录主观疲劳（1-10）用于动态调节",
        ]
    )
    return "\n".join(lines) + "\n"


def save_json_report(path: str | Path, report: dict) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def report_to_email_text(mode: str, report: dict) -> str:
    lines: list[str] = [f"[health-agent] {mode.upper()} 报告", ""]
    lines.append(f"Summary：{report.get('summary', '')}")
    lines.append(f"Readiness：{report.get('readiness', '')}")
    lines.append(f"Load gate：{report.get('load_gate', '')}")
    lines.append("")

    def add_section(title: str, items):
        lines.append(title)
        if not items:
            lines.append("- （空）")
        else:
            for item in items:
                lines.append(f"- {item}")
        lines.append("")

    add_section("Today plan：", report.get("today_plan"))
    add_section("Week plan：", report.get("week_plan"))
    add_section("Why：", report.get("why"))
    add_section("Cautions：", report.get("cautions"))
    return "\n".join(lines)
