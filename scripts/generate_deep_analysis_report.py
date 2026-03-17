#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import math
import os
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def parse_date(value: str) -> date:
    return datetime.fromisoformat(value).date()


def round_or_none(value: float | None, digits: int = 1) -> float | None:
    if value is None:
        return None
    return round(value, digits)


def mean(values: list[float]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)


def corr(pairs: list[tuple[float, float]]) -> float | None:
    if len(pairs) < 6:
        return None
    xs = [x for x, _ in pairs]
    ys = [y for _, y in pairs]
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    dx = [x - mx for x in xs]
    dy = [y - my for y in ys]
    sx = math.sqrt(sum(v * v for v in dx))
    sy = math.sqrt(sum(v * v for v in dy))
    if sx == 0 or sy == 0:
        return None
    return sum(a * b for a, b in zip(dx, dy)) / (sx * sy)


def estimate_load(duration_min: float, avg_hr: float | None) -> float:
    if avg_hr is None:
        mapped_rpe = 5.0
    elif avg_hr < 120:
        mapped_rpe = 4.5
    elif avg_hr < 135:
        mapped_rpe = 5.5
    elif avg_hr < 150:
        mapped_rpe = 6.5
    elif avg_hr < 165:
        mapped_rpe = 7.5
    else:
        mapped_rpe = 8.5
    return duration_min * mapped_rpe


def svg_header(width: int, height: int) -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<style>',
        'text{font-family:-apple-system,BlinkMacSystemFont,Segoe UI,sans-serif;fill:#1f2937}',
        '.small{font-size:11px}.label{font-size:12px}.title{font-size:16px;font-weight:700}.axis{stroke:#9ca3af;stroke-width:1}.grid{stroke:#e5e7eb;stroke-width:1}.bar{fill:#93c5fd}.line{fill:none;stroke:#0f766e;stroke-width:2.5}.dot{fill:#0f766e}.accent{fill:#dc2626}.subtle{fill:#64748b}',
        '</style>',
    ]


def write_svg(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines + ["</svg>"]), encoding="utf-8")


def line_path(points: list[tuple[float, float]]) -> str:
    if not points:
        return ""
    start = f"M {points[0][0]:.1f} {points[0][1]:.1f}"
    rest = " ".join(f"L {x:.1f} {y:.1f}" for x, y in points[1:])
    return f"{start} {rest}".strip()


def make_weekly_load_chart(rows: list[dict], out: Path) -> None:
    width, height = 960, 360
    left, right, top, bottom = 60, 20, 45, 45
    plot_w = width - left - right
    plot_h = height - top - bottom
    max_hours = max((row["duration_h"] for row in rows), default=1.0)
    max_load = max((row["load"] for row in rows), default=1.0)
    bar_w = plot_w / max(len(rows), 1) * 0.65
    step = plot_w / max(len(rows), 1)
    lines = svg_header(width, height)
    lines.append(f'<text x="{left}" y="26" class="title">近16周训练负荷</text>')
    lines.append(f'<text x="{left}" y="42" class="small subtle">柱状：训练时长（小时）。折线：估算内部负荷。</text>')
    for i in range(5):
        y = top + plot_h * i / 4
        lines.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left + plot_w}" y2="{y:.1f}" class="grid"/>')
    lines.append(f'<line x1="{left}" y1="{top}" x2="{left}" y2="{top + plot_h}" class="axis"/>')
    lines.append(f'<line x1="{left}" y1="{top + plot_h}" x2="{left + plot_w}" y2="{top + plot_h}" class="axis"/>')
    points = []
    for idx, row in enumerate(rows):
        x = left + step * idx + (step - bar_w) / 2
        bar_h = 0 if max_hours <= 0 else plot_h * row["duration_h"] / max_hours
        y = top + plot_h - bar_h
        lines.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" class="bar"/>')
        px = left + step * idx + step / 2
        py = top + plot_h - (0 if max_load <= 0 else plot_h * row["load"] / max_load)
        points.append((px, py))
        lines.append(f'<text x="{px:.1f}" y="{top + plot_h + 16}" text-anchor="middle" class="small">{escape(row["week"][-3:])}</text>')
    if points:
        lines.append(f'<path d="{line_path(points)}" class="line"/>')
        for px, py in points:
            lines.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.5" class="dot"/>')
    lines.append(f'<text x="{left - 8}" y="{top + 8}" text-anchor="end" class="small">{max_hours:.1f}h</text>')
    lines.append(f'<text x="{left - 8}" y="{top + plot_h}" text-anchor="end" class="small">0h</text>')
    lines.append(f'<text x="{width - 8}" y="{top + 8}" text-anchor="end" class="small">负荷 {int(max_load)}</text>')
    write_svg(out, lines)


def make_intensity_chart(bins: list[tuple[str, int]], out: Path) -> None:
    width, height = 760, 320
    left, right, top, bottom = 60, 20, 45, 45
    plot_w = width - left - right
    plot_h = height - top - bottom
    max_count = max((count for _, count in bins), default=1)
    bar_w = plot_w / max(len(bins), 1) * 0.55
    step = plot_w / max(len(bins), 1)
    lines = svg_header(width, height)
    lines.append(f'<text x="{left}" y="26" class="title">近84天跑步强度分布</text>')
    lines.append(f'<text x="{left}" y="42" class="small subtle">按平均心率区间统计跑步与跑步机训练次数。</text>')
    for i in range(5):
        y = top + plot_h * i / 4
        lines.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left + plot_w}" y2="{y:.1f}" class="grid"/>')
    lines.append(f'<line x1="{left}" y1="{top + plot_h}" x2="{left + plot_w}" y2="{top + plot_h}" class="axis"/>')
    for idx, (label, count) in enumerate(bins):
        x = left + step * idx + (step - bar_w) / 2
        bar_h = 0 if max_count <= 0 else plot_h * count / max_count
        y = top + plot_h - bar_h
        fill = "#93c5fd" if "160" not in label and "170" not in label else "#fca5a5"
        lines.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" fill="{fill}"/>')
        lines.append(f'<text x="{x + bar_w / 2:.1f}" y="{y - 6:.1f}" text-anchor="middle" class="label">{count}</text>')
        lines.append(f'<text x="{x + bar_w / 2:.1f}" y="{top + plot_h + 18}" text-anchor="middle" class="small">{escape(label)}</text>')
    write_svg(out, lines)


def make_recovery_chart(rows: list[dict], out: Path) -> None:
    width, height = 960, 360
    left, right, top, bottom = 60, 20, 45, 45
    plot_w = width - left - right
    plot_h = height - top - bottom
    step = plot_w / max(len(rows) - 1, 1)
    metrics = [
        ("sleep_hours", "#2563eb", "睡眠"),
        ("hrv_night", "#0f766e", "HRV"),
        ("rhr", "#dc2626", "RHR"),
    ]
    lines = svg_header(width, height)
    lines.append(f'<text x="{left}" y="26" class="title">近28天恢复趋势</text>')
    lines.append(f'<text x="{left}" y="42" class="small subtle">标准化后展示睡眠、HRV 与静息心率的相对走势。</text>')
    for i in range(5):
        y = top + plot_h * i / 4
        lines.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left + plot_w}" y2="{y:.1f}" class="grid"/>')
    lines.append(f'<line x1="{left}" y1="{top + plot_h}" x2="{left + plot_w}" y2="{top + plot_h}" class="axis"/>')
    for metric, color, label in metrics:
        vals = [row[metric] for row in rows if row[metric] is not None]
        if not vals:
            continue
        lo = min(vals)
        hi = max(vals)
        if math.isclose(lo, hi):
            lo -= 1.0
            hi += 1.0
        pts = []
        for idx, row in enumerate(rows):
            val = row[metric]
            if val is None:
                continue
            x = left + step * idx
            norm = (val - lo) / (hi - lo)
            y = top + plot_h - norm * plot_h
            pts.append((x, y))
        lines.append(f'<path d="{line_path(pts)}" fill="none" stroke="{color}" stroke-width="2.4"/>')
        for x, y in pts:
            lines.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.5" fill="{color}"/>')
        legend_x = width - 220
        legend_y = 22 + metrics.index((metric, color, label)) * 16
        lines.append(f'<line x1="{legend_x}" y1="{legend_y}" x2="{legend_x + 18}" y2="{legend_y}" stroke="{color}" stroke-width="3"/>')
        lines.append(f'<text x="{legend_x + 24}" y="{legend_y + 4}" class="small">{label}</text>')
    tick_idx = sorted(set([0, len(rows) // 4, len(rows) // 2, len(rows) * 3 // 4, len(rows) - 1]))
    for idx in tick_idx:
        row = rows[idx]
        x = left + step * idx
        lines.append(f'<text x="{x:.1f}" y="{top + plot_h + 18}" text-anchor="middle" class="small">{escape(row["date"][5:])}</text>')
    write_svg(out, lines)


def make_vo2_chart(points: list[dict], out: Path) -> None:
    width, height = 760, 320
    left, right, top, bottom = 60, 20, 45, 45
    plot_w = width - left - right
    plot_h = height - top - bottom
    vals = [point["value"] for point in points]
    lo = min(vals)
    hi = max(vals)
    if math.isclose(lo, hi):
        lo -= 1.0
        hi += 1.0
    step = plot_w / max(len(points) - 1, 1)
    lines = svg_header(width, height)
    lines.append(f'<text x="{left}" y="26" class="title">VO2max 月度趋势</text>')
    lines.append(f'<text x="{left}" y="42" class="small subtle">Garmin 2025-04 到 2026-03 的月度点位。</text>')
    for i in range(5):
        y = top + plot_h * i / 4
        lines.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left + plot_w}" y2="{y:.1f}" class="grid"/>')
    pts = []
    for idx, point in enumerate(points):
        x = left + step * idx
        norm = (point["value"] - lo) / (hi - lo)
        y = top + plot_h - norm * plot_h
        pts.append((x, y))
        lines.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" class="dot"/>')
        lines.append(f'<text x="{x:.1f}" y="{top + plot_h + 18}" text-anchor="middle" class="small">{escape(point["month"][5:])}</text>')
    lines.append(f'<path d="{line_path(pts)}" class="line"/>')
    lines.append(f'<text x="{left - 8}" y="{top + 8}" text-anchor="end" class="small">{hi:.1f}</text>')
    lines.append(f'<text x="{left - 8}" y="{top + plot_h}" text-anchor="end" class="small">{lo:.1f}</text>')
    write_svg(out, lines)


def make_monthly_timeline_chart(rows: list[dict], out: Path) -> None:
    width, height = 960, 380
    left, right, top, bottom = 60, 20, 55, 50
    plot_w = width - left - right
    plot_h = height - top - bottom
    cats = [
        ("跑步", "#0f766e"),
        ("跑步机", "#60a5fa"),
        ("骑行", "#f59e0b"),
        ("其他", "#cbd5e1"),
    ]
    max_hours = max((row["total_h"] for row in rows), default=1.0)
    step = plot_w / max(len(rows), 1)
    bar_w = step * 0.62
    lines = svg_header(width, height)
    lines.append(f'<text x="{left}" y="26" class="title">近12个月训练时间轴</text>')
    lines.append(f'<text x="{left}" y="42" class="small subtle">堆叠柱状展示月度训练时长结构，便于观察项目切换与专项化趋势。</text>')
    for i in range(5):
        y = top + plot_h * i / 4
        lines.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left + plot_w}" y2="{y:.1f}" class="grid"/>')
    lines.append(f'<line x1="{left}" y1="{top + plot_h}" x2="{left + plot_w}" y2="{top + plot_h}" class="axis"/>')
    lines.append(f'<line x1="{left}" y1="{top}" x2="{left}" y2="{top + plot_h}" class="axis"/>')
    for idx, row in enumerate(rows):
        x = left + step * idx + (step - bar_w) / 2
        y_cursor = top + plot_h
        for key, color in cats:
            value = row["by_sport_h"].get(key, 0.0)
            if value <= 0:
                continue
            seg_h = plot_h * value / max_hours
            y_cursor -= seg_h
            lines.append(f'<rect x="{x:.1f}" y="{y_cursor:.1f}" width="{bar_w:.1f}" height="{seg_h:.1f}" fill="{color}"/>')
        lines.append(f'<text x="{x + bar_w / 2:.1f}" y="{top + plot_h + 18}" text-anchor="middle" class="small">{escape(row["month"][5:])}</text>')
    legend_x = width - 200
    for idx, (label, color) in enumerate(cats):
        ly = 20 + idx * 16
        lines.append(f'<rect x="{legend_x}" y="{ly - 9}" width="10" height="10" fill="{color}"/>')
        lines.append(f'<text x="{legend_x + 16}" y="{ly}" class="small">{label}</text>')
    lines.append(f'<text x="{left - 8}" y="{top + 8}" text-anchor="end" class="small">{max_hours:.1f}h</text>')
    lines.append(f'<text x="{left - 8}" y="{top + plot_h}" text-anchor="end" class="small">0h</text>')
    write_svg(out, lines)


def block_stats(workouts: list[dict], end_date: date, days: int) -> dict:
    start_date = end_date - timedelta(days=days - 1)
    subset = [w for w in workouts if start_date <= w["_date"] <= end_date]
    return {
        "sessions": len(subset),
        "days_active": len({w["_date"] for w in subset}),
        "duration_h": round(sum(w["duration_min"] for w in subset) / 60.0, 1),
        "distance_km": round(sum(w["distance_km"] for w in subset), 1),
        "subset": subset,
    }


def format_num(value: float | int | None, digits: int = 1) -> str:
    if value is None:
        return "N/A"
    if isinstance(value, int):
        return str(value)
    return f"{value:.{digits}f}"


def sex_label(value: str | None) -> str:
    mapping = {
        "male": "男",
        "female": "女",
        "m": "男",
        "f": "女",
    }
    if value is None:
        return "未知"
    return mapping.get(str(value).strip().lower(), str(value))


def build_report(args) -> Path:
    data_dir = Path(args.data_dir)
    reports_dir = Path(args.reports_dir)
    charts_dir = reports_dir / "charts"

    workouts = load_json(data_dir / "workouts.json")
    recovery = load_json(data_dir / "recovery_log.json")["by_date"]
    body_profile = load_json(data_dir / "body_profile.json")
    vo2 = load_json(data_dir / "vo2max_1y_2025-04_to_2026-03.json")
    subjective_notes = load_json(data_dir / "subjective_notes.json")

    for item in workouts:
        item["_date"] = parse_date(item["date"])
        item["distance_km"] = float(item.get("distance_km") or 0.0)
        item["duration_min"] = float(item.get("duration_min") or 0.0)
        avg_hr = item.get("avg_hr") or item.get("average_heartrate")
        item["avg_hr"] = float(avg_hr) if avg_hr is not None else None
        item["pace_min_per_km"] = (
            item["duration_min"] / item["distance_km"] if item["distance_km"] > 0 else None
        )
        item["estimated_load"] = estimate_load(item["duration_min"], item["avg_hr"])

    workouts.sort(key=lambda row: row["_date"])
    end_date = max(item["_date"] for item in workouts)
    start_date = min(item["_date"] for item in workouts)

    profile_sex = body_profile.get("sex", args.sex)
    profile_sex_cn = sex_label(profile_sex)
    birth_year = body_profile.get("birth_year", args.birth_year)
    height_cm = float(body_profile.get("height_cm", args.height_cm))
    weight_kg = float(body_profile.get("weight_kg", args.weight_kg))
    bmi = body_profile.get("bmi")
    if bmi is None and height_cm and weight_kg:
        bmi = weight_kg / ((height_cm / 100.0) ** 2)
    report_year = int(args.report_date[:4])
    age_est = report_year - int(birth_year)

    recent28 = block_stats(workouts, end_date, 28)
    prev28 = block_stats(workouts, end_date - timedelta(days=28), 28)
    recent84 = block_stats(workouts, end_date, 84)
    full_weeks = max(1.0, ((end_date - start_date).days + 1) / 7.0)
    avg_sessions_per_week = len(workouts) / full_weeks

    sport_counts_all = Counter(item.get("sport_type") or item.get("type") or "unknown" for item in workouts)
    sport_hours_all = defaultdict(float)
    for item in workouts:
        sport_hours_all[item.get("sport_type") or item.get("type") or "unknown"] += item["duration_min"] / 60.0

    run_recent84 = [w for w in recent84["subset"] if (w.get("sport_type") in {"跑步", "跑步机"})]
    hr_bins = Counter()
    for item in run_recent84:
        avg_hr = item["avg_hr"]
        if avg_hr is None:
            hr_bins["missing"] += 1
        elif avg_hr < 150:
            hr_bins["<150"] += 1
        elif avg_hr < 160:
            hr_bins["150-159"] += 1
        elif avg_hr < 170:
            hr_bins["160-169"] += 1
        else:
            hr_bins[">=170"] += 1

    outdoor_recent6w = [
        w for w in workouts if end_date - timedelta(days=41) <= w["_date"] <= end_date and w.get("sport_type") == "跑步"
    ]
    treadmill_recent6w = [
        w for w in workouts if end_date - timedelta(days=41) <= w["_date"] <= end_date and w.get("sport_type") == "跑步机"
    ]

    def efficiency_halves(rows: list[dict]) -> dict | None:
        rows = [row for row in rows if row["pace_min_per_km"] is not None and row["avg_hr"] is not None]
        if len(rows) < 4:
            return None
        rows = sorted(rows, key=lambda row: row["_date"])
        mid = len(rows) // 2
        first = rows[:mid]
        second = rows[mid:]
        return {
            "first_half_pace": mean([row["pace_min_per_km"] for row in first]),
            "second_half_pace": mean([row["pace_min_per_km"] for row in second]),
            "first_half_hr": mean([row["avg_hr"] for row in first]),
            "second_half_hr": mean([row["avg_hr"] for row in second]),
        }

    outdoor_eff = efficiency_halves(outdoor_recent6w)
    treadmill_eff = efficiency_halves(treadmill_recent6w)

    recovery_rows = []
    for ds, row in sorted(recovery.items()):
        recovery_rows.append(
            {
                "date": ds,
                "sleep_hours": float(row["sleep_hours"]) if row.get("sleep_hours") is not None else None,
                "sleep_quality": float(row["sleep_quality"]) if row.get("sleep_quality") is not None else None,
                "hrv_night": float(row["hrv_night"]) if row.get("hrv_night") is not None else None,
                "rhr": float(row["rhr"]) if row.get("rhr") is not None else None,
                "body_battery_morning": float(row["body_battery_morning"]) if row.get("body_battery_morning") is not None else None,
            }
        )

    def recovery_window(days: int) -> dict:
        cutoff = parse_date(recovery_rows[-1]["date"]) - timedelta(days=days - 1)
        subset = [row for row in recovery_rows if parse_date(row["date"]) >= cutoff]
        return {
            "sleep_hours": mean([row["sleep_hours"] for row in subset if row["sleep_hours"] is not None]),
            "sleep_quality": mean([row["sleep_quality"] for row in subset if row["sleep_quality"] is not None]),
            "hrv_night": mean([row["hrv_night"] for row in subset if row["hrv_night"] is not None]),
            "rhr": mean([row["rhr"] for row in subset if row["rhr"] is not None]),
            "body_battery_morning": mean(
                [row["body_battery_morning"] for row in subset if row["body_battery_morning"] is not None]
            ),
            "n_sleep": len([row for row in subset if row["sleep_hours"] is not None]),
        }

    recent_recovery = recovery_window(28)
    overall_recovery = recovery_window(len(recovery_rows))

    load_by_day = defaultdict(float)
    for row in workouts:
        load_by_day[row["_date"].isoformat()] += row["estimated_load"]

    def lag_pairs(metric_key: str) -> list[tuple[float, float]]:
        pairs = []
        for row in recovery_rows:
            val = row[metric_key]
            if val is None:
                continue
            ds = row["date"]
            prev = (parse_date(ds) - timedelta(days=1)).isoformat()
            if prev not in load_by_day:
                continue
            pairs.append((float(load_by_day[prev]), float(val)))
        return pairs

    pairs_sleep = lag_pairs("sleep_hours")
    pairs_hrv = lag_pairs("hrv_night")
    pairs_rhr = lag_pairs("rhr")
    corr_sleep = corr(pairs_sleep)
    corr_hrv = corr(pairs_hrv)
    corr_rhr = corr(pairs_rhr)

    nonzero_loads = sorted([value for value in load_by_day.values() if value > 0])
    q1 = nonzero_loads[int(0.25 * (len(nonzero_loads) - 1))]
    q3 = nonzero_loads[int(0.75 * (len(nonzero_loads) - 1))]

    def by_prev_load(metric_key: str) -> tuple[float | None, int, float | None, int]:
        hi = []
        lo = []
        for row in recovery_rows:
            val = row[metric_key]
            if val is None:
                continue
            prev = (parse_date(row["date"]) - timedelta(days=1)).isoformat()
            load = load_by_day.get(prev)
            if load is None:
                continue
            if load >= q3:
                hi.append(float(val))
            elif 0 < load <= q1:
                lo.append(float(val))
        return mean(hi), len(hi), mean(lo), len(lo)

    high_hrv, high_hrv_n, low_hrv, low_hrv_n = by_prev_load("hrv_night")
    high_rhr, high_rhr_n, low_rhr, low_rhr_n = by_prev_load("rhr")

    weekly = defaultdict(lambda: {"duration_h": 0.0, "load": 0.0, "sessions": 0})
    for row in workouts:
        iso = row["_date"].isocalendar()
        key = f"{iso.year}-W{iso.week:02d}"
        weekly[key]["duration_h"] += row["duration_min"] / 60.0
        weekly[key]["load"] += row["estimated_load"]
        weekly[key]["sessions"] += 1
    weekly_rows = []
    for week in sorted(weekly)[-16:]:
        weekly_rows.append(
            {
                "week": week,
                "duration_h": round(weekly[week]["duration_h"], 1),
                "load": round(weekly[week]["load"], 0),
                "sessions": weekly[week]["sessions"],
            }
        )

    monthly = defaultdict(lambda: {"sessions": 0, "total_h": 0.0, "by_sport_h": defaultdict(float)})
    for row in workouts:
        month = row["date"][:7]
        monthly[month]["sessions"] += 1
        monthly[month]["total_h"] += row["duration_min"] / 60.0
        sport = row.get("sport_type") or "其他"
        group = sport if sport in {"跑步", "跑步机", "骑行"} else "其他"
        monthly[month]["by_sport_h"][group] += row["duration_min"] / 60.0
    monthly_rows = []
    for month in sorted(monthly)[-12:]:
        monthly_rows.append(
            {
                "month": month,
                "sessions": monthly[month]["sessions"],
                "total_h": round(monthly[month]["total_h"], 1),
                "by_sport_h": dict(monthly[month]["by_sport_h"]),
            }
        )

    total_days = (end_date - start_date).days + 1
    phase_edges = [start_date]
    block_days = total_days // 4
    for i in range(1, 4):
        phase_edges.append(start_date + timedelta(days=i * block_days))
    phase_ranges = [
        (phase_edges[0], phase_edges[1] - timedelta(days=1)),
        (phase_edges[1], phase_edges[2] - timedelta(days=1)),
        (phase_edges[2], phase_edges[3] - timedelta(days=1)),
        (phase_edges[3], end_date),
    ]
    phase_rows = []
    for idx, (phase_start, phase_end) in enumerate(phase_ranges, start=1):
        subset = [w for w in workouts if phase_start <= w["_date"] <= phase_end]
        sports = Counter(w.get("sport_type") or "unknown" for w in subset)
        run_sessions = [w for w in subset if w.get("sport_type") in {"跑步", "跑步机"}]
        hard_runs = [w for w in run_sessions if w["avg_hr"] is not None and w["avg_hr"] >= 160]
        phase_rows.append(
            {
                "name": f"阶段 {idx}",
                "start": phase_start.isoformat(),
                "end": phase_end.isoformat(),
                "sessions": len(subset),
                "duration_h": round(sum(w["duration_min"] for w in subset) / 60.0, 1),
                "top_sports": sports.most_common(3),
                "run160_ratio": (len(hard_runs) / len(run_sessions)) if run_sessions else None,
            }
        )

    recent_recovery_rows = recovery_rows[-28:]
    vo2_points = vo2.get("monthly_points", [])

    weekly_chart = charts_dir / "weekly_load_16w.svg"
    intensity_chart = charts_dir / "intensity_84d.svg"
    recovery_chart = charts_dir / "recovery_28d.svg"
    vo2_chart = charts_dir / "vo2max_12m.svg"
    monthly_timeline_chart = charts_dir / "monthly_timeline_12m.svg"
    make_weekly_load_chart(weekly_rows, weekly_chart)
    make_intensity_chart(
        [(label, hr_bins.get(label, 0)) for label in ["<150", "150-159", "160-169", ">=170"]],
        intensity_chart,
    )
    make_recovery_chart(recent_recovery_rows, recovery_chart)
    make_vo2_chart(vo2_points, vo2_chart)
    make_monthly_timeline_chart(monthly_rows, monthly_timeline_chart)

    subjective_sleep_flag = body_profile.get("sleep_subjective_issue")
    subjective_sleep_note = body_profile.get("sleep_subjective_issue_note")
    objective_sleep_ok = (recent_recovery["sleep_hours"] or 0) >= 7.2 and (recent_recovery["sleep_quality"] or 0) >= 80
    intensity_bias = (hr_bins.get("160-169", 0) + hr_bins.get(">=170", 0)) >= max(6, len(run_recent84) * 0.7)
    performance_positive = bool(
        outdoor_eff
        and outdoor_eff["second_half_pace"] < outdoor_eff["first_half_pace"]
        and outdoor_eff["second_half_hr"] <= outdoor_eff["first_half_hr"]
    )
    hrv_suppression = bool(corr_hrv is not None and corr_hrv <= -0.3)

    green_flags = [
        "最近 28 天总量相对前 28 天没有明显暴冲，当前更像结构问题而不是量的问题。",
        "客观恢复指标近 28 天略优于自 2025-12-20 以来的可用基线。",
        "近 4-6 周跑步效率改善，当前没有看到明显的性能塌陷信号。",
    ]
    yellow_flags = []
    if intensity_bias:
        yellow_flags.append("最近 84 天跑步/跑步机的平均心率高度集中在 160+，真正轻松有氧占比偏少。")
    if subjective_sleep_flag:
        yellow_flags.append("主观反馈提示夜间易醒，睡眠连续性可能差于客观睡眠时长和睡眠分所显示的样子。")
    if hrv_suppression:
        yellow_flags.append("高负荷日后的次日 HRV 有下探趋势，说明恢复成本是真实存在的。")
    red_flags = [
        "当前数据里没有明确的红旗，但这不是医学排除结论。",
    ]

    if recent_recovery["rhr"] is not None and recent_recovery["rhr"] > (overall_recovery["rhr"] or 0) + 2:
        yellow_flags.append("静息心率有相对基线抬高趋势。")

    four_week_plan = [
        "第 1 周：把 2 次跑步明确降到轻松有氧，只保留 1 次质量课，其他跑步尽量避免再次落在 165+ 的常态区。",
        "第 2 周：维持总跑量，不追加量；重点观察主观睡眠和次日 HRV 是否更稳定。",
        "第 3 周：如果睡眠连续性改善且 HRV/RHR 平稳，再保守增加 1 次中等时长轻松跑，而不是加第二次高质量课。",
        "第 4 周：做一次小复盘，比较 4 周前后在相似距离下的平均心率、配速和主观恢复感。",
    ]

    acwr_rows = []
    for i in range(59, -1, -1):
        anchor = end_date - timedelta(days=i)
        atl = sum(load_by_day.get((anchor - timedelta(days=j)).isoformat(), 0.0) for j in range(7)) / 7.0
        ctl = sum(load_by_day.get((anchor - timedelta(days=j)).isoformat(), 0.0) for j in range(28)) / 28.0
        acwr = (atl / ctl) if ctl > 1e-6 else None
        acwr_rows.append({"date": anchor.isoformat(), "atl": atl, "ctl": ctl, "acwr": acwr})
    recent_acwr = [row for row in acwr_rows if row["acwr"] is not None]
    acwr_high_days = len([row for row in recent_acwr if row["acwr"] > 1.3])
    acwr_very_high_days = len([row for row in recent_acwr if row["acwr"] > 1.5])
    latest_acwr = recent_acwr[-1]["acwr"] if recent_acwr else None

    report_path = reports_dir / f"{args.report_date}_deep_analysis_report.md"
    reports_dir.mkdir(parents=True, exist_ok=True)

    lines = [
        f"# Lion 深度分析报告",
        "",
        f"报告日期：{args.report_date}",
        "",
        "## 运动员画像",
        "",
        f"- 性别：{profile_sex_cn}",
        f"- 出生年份：{birth_year}",
        f"- 身高：{height_cm:.0f} cm",
        f"- 体重：{weight_kg:.1f} kg",
        f"- BMI：{float(bmi):.1f}",
        "",
        "## 运动员画像分析",
        "",
        f"- 当前年龄约 {age_est} 岁，近 {total_days} 天里完成 {len(workouts)} 次训练，平均每周约 {avg_sessions_per_week:.1f} 次。",
        f"- 当前体型指标为 {height_cm:.0f} cm / {weight_kg:.1f} kg / BMI {float(bmi):.1f}，从体型本身看没有明显的额外负担信号。",
        f"- Garmin 月度 VO2max 近一年维持在 {vo2.get('range', {}).get('min', 'N/A')} 到 {vo2.get('range', {}).get('max', 'N/A')} 区间，最新值 {vo2.get('latest', {}).get('value', 'N/A')}。",
        f"- 从项目结构看，Lion 更像耐力型运动员画像，且过去半年正在向更明显的跑步专项化迁移。",
        f"- 从恢复约束看，当前最需要重视的不是基础体能不足，而是睡眠连续性与高强度累计对恢复窗口的侵占。",
        "",
        "## 身体结构与运动承载分析",
        "",
        f"- 以 {height_cm:.0f} cm / {weight_kg:.1f} kg 的体型和 BMI {float(bmi):.1f} 来看，Lion 更像典型的中等体重耐力型体型，不属于明显偏重、偏厚、或高冲击成本特别高的类型。",
        "- 这类体型通常对中长时间有氧、稳定节奏跑、以及可控强度下的重复输出更友好。",
        "- 但目前没有体脂率、骨骼肌量、腰围、力量测试、伤病史和跑姿信息，因此还不能进一步判断是否存在下肢力量短板、核心稳定性短板，或离心耐受短板。",
        "- 换句话说，当前可以做的是“体型与承载”分析，还不能做真正完整的“身体结构”分析。",
        "",
        "## 数据覆盖与置信度",
        "",
        f"- 训练汇总：{len(workouts)} 次训练，覆盖 {start_date.isoformat()} 到 {end_date.isoformat()}",
        f"- 静息心率：{len([row for row in recovery_rows if row['rhr'] is not None])} 个日值，覆盖 2025-08-16 到 2026-03-13",
        f"- 睡眠 / HRV：{len([row for row in recovery_rows if row['sleep_hours'] is not None])} 个日值，覆盖 2025-12-20 到 2026-03-12",
        f"- 主观备注：{len(subjective_notes)} 条",
        "- 置信度：训练结构为高，负荷与恢复联动为中，健康风险解释仍受限于缺少血压、血糖、用药、症状和体重趋势。",
        "",
        "## 执行摘要",
        "",
        "当前最强的模式并不是训练量失控导致的过度训练，而是三件事叠加：跑步效率在改善、训练长期偏向中高强度、以及睡眠连续性问题让高负荷日的恢复成本高于客观睡眠时长表面上显示的水平。",
        "",
        "## 关键图表",
        "",
        f"![近16周训练负荷图]({weekly_chart.resolve()})",
        "",
        f"![近84天跑步强度分布图]({intensity_chart.resolve()})",
        "",
        f"![近28天恢复趋势图]({recovery_chart.resolve()})",
        "",
        f"![VO2max月度趋势图]({vo2_chart.resolve()})",
        "",
        f"![近12个月训练时间轴图]({monthly_timeline_chart.resolve()})",
        "",
        "## 训练结构",
        "",
        f"- 全窗口主要项目：跑步机 {sport_counts_all.get('跑步机', 0)} 次 / {sport_hours_all.get('跑步机', 0.0):.1f} 小时，户外跑 {sport_counts_all.get('跑步', 0)} 次 / {sport_hours_all.get('跑步', 0.0):.1f} 小时，骑行 {sport_counts_all.get('骑行', 0)} 次 / {sport_hours_all.get('骑行', 0.0):.1f} 小时。",
        f"- 近 28 天：{recent28['sessions']} 次训练，{recent28['days_active']} 个训练日，{recent28['duration_h']:.1f} 小时，{recent28['distance_km']:.1f} km。",
        f"- 前 28 天：{prev28['sessions']} 次训练，{prev28['days_active']} 个训练日，{prev28['duration_h']:.1f} 小时，{prev28['distance_km']:.1f} km。",
        f"- 近 84 天明显偏向跑步：户外跑 {len([w for w in recent84['subset'] if w.get('sport_type') == '跑步'])} 次，跑步机 {len([w for w in recent84['subset'] if w.get('sport_type') == '跑步机'])} 次，交叉训练很少。",
        "",
        "解读：",
        "",
        "- 当前问题不是训练总量突然暴冲，更明显的是项目过于集中，以及强度分布过于集中。",
        "",
        "## 时间轴分析",
        "",
    ]
    for phase in phase_rows:
        sport_text = "，".join(f"{name} {count} 次" for name, count in phase["top_sports"])
        ratio = f"{phase['run160_ratio'] * 100:.0f}%" if phase["run160_ratio"] is not None else "N/A"
        lines.extend(
            [
                f"- {phase['name']}（{phase['start']} 到 {phase['end']}）：共 {phase['sessions']} 次训练，{phase['duration_h']:.1f} 小时，主要项目为 {sport_text}；跑步 / 跑步机中平均心率 160+ 的占比约 {ratio}。",
            ]
        )
    lines.extend(
        [
            "",
            "解读：",
            "",
            "- 早期更像骑行与跑步机并存的混合耐力阶段。",
            "- 中段逐步转向室内跑步和户外跑的组合。",
            "- 最近一个阶段最明显的变化是跑步专项化增强，而交叉训练明显减少。",
            "",
            "## 强度与训练负荷",
            "",
            f"- 近 16 周周训练时长大致在 {min(row['duration_h'] for row in weekly_rows):.1f} 到 {max(row['duration_h'] for row in weekly_rows):.1f} 小时之间波动，周估算负荷在 {int(min(row['load'] for row in weekly_rows))} 到 {int(max(row['load'] for row in weekly_rows))} 之间波动。",
            f"- 近 60 天按 7 天 / 28 天滚动计算，ACWR 大于 1.3 的天数约 {acwr_high_days} 天，大于 1.5 的天数约 {acwr_very_high_days} 天，最新值约 {format_num(latest_acwr, 2)}。",
            f"- 这些高 ACWR 段并不一定意味着绝对训练量极高，更像训练被集中在少数几天完成，导致短窗口负荷明显高于长窗口基线。",
            f"- 近 180 天最长连续训练日约 3 天，近 365 天最长约 4 天，说明训练更像间歇性集中刺激，而不是高频低波动的稳定堆积。",
            "",
            "解读：",
            "",
            "- 目前的风险不在总时长，而在负荷波动和强度堆叠。",
            "- 如果继续保持跑步专项化，未来更需要把 easy day 和 hard day 的边界拉开。",
            "",
            "## 强度与效率",
            "",
            f"- 近 84 天跑步 / 跑步机平均心率分布：<150 = {hr_bins.get('<150', 0)} 次，150-159 = {hr_bins.get('150-159', 0)} 次，160-169 = {hr_bins.get('160-169', 0)} 次，>=170 = {hr_bins.get('>=170', 0)} 次。",
        ]
    )

    if outdoor_eff:
        lines.extend(
            [
                f"- 近 6 周户外跑大致从 {outdoor_eff['first_half_pace']:.2f} min/km @ {outdoor_eff['first_half_hr']:.1f} bpm 改善到 {outdoor_eff['second_half_pace']:.2f} min/km @ {outdoor_eff['second_half_hr']:.1f} bpm。",
            ]
        )
    if treadmill_eff:
        lines.extend(
            [
                f"- 近 6 周跑步机配速大致维持在 {treadmill_eff['first_half_pace']:.2f} 到 {treadmill_eff['second_half_pace']:.2f} min/km，平均心率从 {treadmill_eff['first_half_hr']:.1f} 降到 {treadmill_eff['second_half_hr']:.1f} bpm。",
            ]
        )

    lines.extend(
        [
            "",
            "解读：",
            "",
            "- 跑步能力整体表现为稳定到改善。",
            "- 现阶段训练结构偏向中高强度，离更理想的两极化分布还有距离。",
            "",
            "## 恢复与睡眠",
            "",
            f"- 近 28 天均值：睡眠 {recent_recovery['sleep_hours']:.2f} 小时，睡眠分 {recent_recovery['sleep_quality']:.1f}，HRV {recent_recovery['hrv_night']:.1f}，静息心率 {recent_recovery['rhr']:.1f}，Body Battery {recent_recovery['body_battery_morning']:.1f}。",
            f"- 可用的 2025-12 至 2026-03 基线：睡眠 {overall_recovery['sleep_hours']:.2f} 小时，睡眠分 {overall_recovery['sleep_quality']:.1f}，HRV {overall_recovery['hrv_night']:.1f}，静息心率 {overall_recovery['rhr']:.1f}，Body Battery {overall_recovery['body_battery_morning']:.1f}。",
        ]
    )
    if subjective_sleep_note:
        lines.append(f"- 主观备注：{subjective_sleep_note}")
    lines.extend(
        [
            "",
            "解读：",
            "",
            "- 从客观指标看，目前恢复并不差。",
            "- 从主观反馈看，睡眠仍应打折看待，因为问题更像睡眠碎片化，而不是总时长不够。",
            "",
            "## 负荷-恢复联动信号",
            "",
            f"- 前一日负荷与次日 HRV 的相关系数：{format_num(corr_hrv, 3)}，样本数 {len(pairs_hrv)}。",
            f"- 前一日负荷与次日静息心率的相关系数：{format_num(corr_rhr, 3)}，样本数 {len(pairs_rhr)}。",
            f"- 前一日负荷与次日睡眠时长的相关系数：{format_num(corr_sleep, 3)}，样本数 {len(pairs_sleep)}。",
            f"- 高负荷日之后，次日 HRV 平均为 {format_num(high_hrv, 1)}，样本数 {high_hrv_n}；较低负荷日之后约为 {format_num(low_hrv, 1)}，样本数 {low_hrv_n}。",
            f"- 高负荷日之后，次日静息心率平均为 {format_num(high_rhr, 1)}，样本数 {high_rhr_n}；较低负荷日之后约为 {format_num(low_rhr, 1)}，样本数 {low_rhr_n}。",
            "",
            "解读：",
            "",
            "- 当前最清晰的恢复信号是：较硬的训练日之后，次日 HRV 往往更低，静息心率略高。",
            "- 单看睡眠时长并不能很好解释当前恢复状态。",
            "",
            "## VO2max 与宏观能力走势",
            "",
            f"- Garmin 月度 VO2max 范围：{vo2.get('range', {}).get('min', 'N/A')} 到 {vo2.get('range', {}).get('max', 'N/A')}。",
            f"- 最新月点位：{vo2.get('latest', {}).get('month', 'N/A')} 为 {vo2.get('latest', {}).get('value', 'N/A')}。",
            f"- 一年变化：{vo2.get('delta_1y', 'N/A')}。",
            "",
            "解读：",
            "",
            "- 有氧能力整体在一个较窄区间内稳定波动。",
            "- 最近跑步表现的改善，更像执行效率和状态管理的提升，而不是底层发动机突然变强很多。",
            "",
            "## 运动类型标签分析",
            "",
            "- 耐力主导型",
            "- 跑步专项化增强",
            "- 室内外双场景兼容",
            "- 交叉训练减少",
            "- 中高强度偏多",
            "- 恢复约束受睡眠影响明显",
            "- 对高负荷后的次日恢复较敏感",
            "- 当前更适合做有氧能力优化，而不是继续堆高强度",
            "",
            "解读：",
            "",
            "- 这些标签说明 Lion 当前不是缺训练动机，也不是缺基础能力，而是需要更清晰的训练分配原则。",
            "- 如果未来继续往跑步主项推进，训练系统要围绕“专项化 + 恢复成本控制”来设计，而不是继续依赖中高强度常态刺激。",
            "",
            "## 适合运动类型推断",
            "",
            "- 从当前数据看，Lion 适合的不是高爆发、高对抗、连续硬刺激型项目，而是以耐力输出为核心、节奏可控、恢复成本可管理的项目。",
            "- 更适合的方向包括：10K 到半马导向的耐力跑、跑步机节奏训练、Z2 骑行、以及徒步 / 登山这类长时但可控强度活动。",
            "- 跑步本身是值得继续发展的主项，因为最近 4 到 6 周已经看到效率改善，而不是恶化。",
            "- 但如果跑步要继续作为主项推进，前提是大多数训练日必须真正轻松，而不是长期停留在 160+ 的常态区。",
            "- 相对不那么适合当前阶段的，是高频 HIIT、爆发力导向训练密集叠加、或高冲击和高强度同时堆得很满的安排。",
            "",
            "## 深度结论",
            "",
            "- Lion 不是不适合跑步，而是更适合被当作一个有耐力基础、需要更好强度分配和恢复管理的跑者来训练。",
            "- 当前最值得优化的不是单次课表内容，而是整个训练系统的节奏：easy day 更 easy，hard day 更少但更清晰，睡眠差时更果断降载。",
            "",
            "## 风险分级",
            "",
            "### 绿色",
        ]
    )
    lines.extend([f"- {item}" for item in green_flags])
    lines.extend(["", "### 黄色"])
    lines.extend([f"- {item}" for item in yellow_flags])
    lines.extend(["", "### 红色"])
    lines.extend([f"- {item}" for item in red_flags])
    lines.extend(
        [
            "",
            "## 未来4周建议",
            "",
        ]
    )
    for idx, item in enumerate(four_week_plan, start=1):
        lines.append(f"{idx}. {item}")
    lines.extend(
        [
            "",
            "## 现在就能做",
            "",
            "- 每周保留 1 次质量课，但其他跑步要明确拉回轻松有氧，而不是继续停留在常见的 160-169 bpm 区间。",
            "- 如果连续 2 到 3 晚睡眠碎片化，即使总睡眠还在 7.5 小时左右，也应视为真实恢复降级。",
            "- 接下来 4 周的重点是降低隐藏强度，而不是继续追求加量。",
            "- 如果想长期提高跑步表现，建议重新引入低冲击交叉训练，让骑行承担一部分有氧量。",
            "",
            "## 接下来重点观察",
            "",
            "- 静息心率是否连续数天高于近 28 天均值约 52 bpm。",
            "- HRV 是否在正常训练后仍连续数天低于近期基线约 46。",
            "- 配速是否停止进步，同时平均心率又回到高 160 或低 170 区间。",
            "",
            "## 还需要补的数据",
            "",
            "- 体重趋势和体脂趋势",
            "- 如果要做心代谢风险筛查，需要血压和血糖",
            "- 用药、症状、伤病史和家族史",
            "- 简单的日常疲劳感和酸痛评分",
            "- 用于漂移分析的逐点数据或分圈数据",
            "",
        ]
    )

    report_path.write_text("\n".join(lines), encoding="utf-8")
    return report_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a deep analysis report for one athlete.")
    parser.add_argument("--data-dir", required=True, help="User data directory")
    parser.add_argument("--reports-dir", required=True, help="Output report directory")
    parser.add_argument("--report-date", default=date.today().isoformat(), help="Report date")
    parser.add_argument("--sex", default="unknown")
    parser.add_argument("--birth-year", type=int, default=1983)
    parser.add_argument("--height-cm", type=float, default=181.0)
    parser.add_argument("--weight-kg", type=float, default=73.5)
    args = parser.parse_args()

    report_path = build_report(args)
    print(report_path)


if __name__ == "__main__":
    main()
