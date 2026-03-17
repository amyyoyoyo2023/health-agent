#!/usr/bin/env python3
from __future__ import annotations

import argparse
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Circle, Drawing, Line, PolyLine, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

from generate_deep_analysis_report import estimate_load, load_json, parse_date


def build_chart_data(data_dir: Path) -> dict:
    workouts = load_json(data_dir / "workouts.json")
    recovery = load_json(data_dir / "recovery_log.json")["by_date"]
    vo2 = load_json(data_dir / "vo2max_1y_2025-04_to_2026-03.json")

    for item in workouts:
        item["_date"] = parse_date(item["date"])
        item["distance_km"] = float(item.get("distance_km") or 0.0)
        item["duration_min"] = float(item.get("duration_min") or 0.0)
        avg_hr = item.get("avg_hr") or item.get("average_heartrate")
        item["avg_hr"] = float(avg_hr) if avg_hr is not None else None
        item["estimated_load"] = estimate_load(item["duration_min"], item["avg_hr"])

    workouts.sort(key=lambda row: row["_date"])
    end_date = max(item["_date"] for item in workouts)

    weekly = defaultdict(lambda: {"duration_h": 0.0, "load": 0.0})
    for row in workouts:
        iso = row["_date"].isocalendar()
        key = f"{iso.year}-W{iso.week:02d}"
        weekly[key]["duration_h"] += row["duration_min"] / 60.0
        weekly[key]["load"] += row["estimated_load"]
    weekly_rows = []
    for week in sorted(weekly)[-16:]:
        weekly_rows.append(
            {
                "week": week,
                "duration_h": round(weekly[week]["duration_h"], 1),
                "load": round(weekly[week]["load"], 0),
            }
        )

    recent84_start = end_date - timedelta(days=83)
    hr_bins = Counter()
    for row in workouts:
        if row["_date"] < recent84_start:
            continue
        if row.get("sport_type") not in {"跑步", "跑步机"}:
            continue
        hr = row["avg_hr"]
        if hr is None:
            continue
        if hr < 150:
            hr_bins["<150"] += 1
        elif hr < 160:
            hr_bins["150-159"] += 1
        elif hr < 170:
            hr_bins["160-169"] += 1
        else:
            hr_bins[">=170"] += 1

    recovery_rows = []
    for ds, row in sorted(recovery.items()):
        recovery_rows.append(
            {
                "date": ds,
                "sleep_hours": float(row["sleep_hours"]) if row.get("sleep_hours") is not None else None,
                "hrv_night": float(row["hrv_night"]) if row.get("hrv_night") is not None else None,
                "rhr": float(row["rhr"]) if row.get("rhr") is not None else None,
            }
        )

    monthly = defaultdict(lambda: {"total_h": 0.0, "by_sport_h": defaultdict(float)})
    for row in workouts:
        month = row["date"][:7]
        monthly[month]["total_h"] += row["duration_min"] / 60.0
        sport = row.get("sport_type") or "其他"
        group = sport if sport in {"跑步", "跑步机", "骑行"} else "其他"
        monthly[month]["by_sport_h"][group] += row["duration_min"] / 60.0
    monthly_rows = []
    for month in sorted(monthly)[-12:]:
        monthly_rows.append(
            {
                "month": month,
                "total_h": round(monthly[month]["total_h"], 1),
                "by_sport_h": dict(monthly[month]["by_sport_h"]),
            }
        )

    return {
        "weekly_rows": weekly_rows,
        "intensity_bins": [(label, hr_bins.get(label, 0)) for label in ["<150", "150-159", "160-169", ">=170"]],
        "recovery_rows": recovery_rows[-28:],
        "vo2_points": vo2.get("monthly_points", []),
        "monthly_rows": monthly_rows,
    }


def add_title(draw: Drawing, text: str, subtitle: str = "") -> None:
    draw.add(String(0, draw.height - 10, text, fontName="STSong-Light", fontSize=14, fillColor=colors.HexColor("#111827")))
    if subtitle:
        draw.add(
            String(
                0,
                draw.height - 26,
                subtitle,
                fontName="STSong-Light",
                fontSize=9,
                fillColor=colors.HexColor("#6b7280"),
            )
        )


def weekly_load_drawing(rows: list[dict]) -> Drawing:
    width, height = 500, 220
    left, right, top, bottom = 35, 10, 38, 24
    plot_w = width - left - right
    plot_h = height - top - bottom
    draw = Drawing(width, height)
    add_title(draw, "近16周训练负荷", "柱状：训练时长（小时）。折线：估算内部负荷。")
    max_hours = max((row["duration_h"] for row in rows), default=1.0)
    max_load = max((row["load"] for row in rows), default=1.0)
    for i in range(5):
        y = bottom + plot_h * i / 4
        draw.add(Line(left, y, left + plot_w, y, strokeColor=colors.HexColor("#e5e7eb"), strokeWidth=0.7))
    draw.add(Line(left, bottom, left, bottom + plot_h, strokeColor=colors.HexColor("#94a3b8"), strokeWidth=0.8))
    draw.add(Line(left, bottom, left + plot_w, bottom, strokeColor=colors.HexColor("#94a3b8"), strokeWidth=0.8))
    bar_w = plot_w / max(len(rows), 1) * 0.62
    step = plot_w / max(len(rows), 1)
    points = []
    for idx, row in enumerate(rows):
        x = left + idx * step + (step - bar_w) / 2
        bar_h = 0 if max_hours == 0 else plot_h * row["duration_h"] / max_hours
        draw.add(Rect(x, bottom, bar_w, bar_h, fillColor=colors.HexColor("#93c5fd"), strokeColor=None))
        px = left + idx * step + step / 2
        py = bottom + (0 if max_load == 0 else plot_h * row["load"] / max_load)
        points.extend([px, py])
        draw.add(String(px, 8, row["week"][-3:], fontName="Helvetica", fontSize=7, textAnchor="middle"))
    if points:
        draw.add(PolyLine(points, strokeColor=colors.HexColor("#0f766e"), strokeWidth=1.8))
        for i in range(0, len(points), 2):
            draw.add(Circle(points[i], points[i + 1], 2.2, fillColor=colors.HexColor("#0f766e"), strokeColor=None))
    return draw


def intensity_drawing(bins: list[tuple[str, int]]) -> Drawing:
    width, height = 420, 220
    left, right, top, bottom = 35, 10, 38, 24
    plot_w = width - left - right
    plot_h = height - top - bottom
    draw = Drawing(width, height)
    add_title(draw, "近84天跑步强度分布", "按平均心率区间统计跑步与跑步机训练次数。")
    max_count = max((count for _, count in bins), default=1)
    for i in range(5):
        y = bottom + plot_h * i / 4
        draw.add(Line(left, y, left + plot_w, y, strokeColor=colors.HexColor("#e5e7eb"), strokeWidth=0.7))
    draw.add(Line(left, bottom, left + plot_w, bottom, strokeColor=colors.HexColor("#94a3b8"), strokeWidth=0.8))
    bar_w = plot_w / max(len(bins), 1) * 0.55
    step = plot_w / max(len(bins), 1)
    for idx, (label, count) in enumerate(bins):
        x = left + idx * step + (step - bar_w) / 2
        bar_h = 0 if max_count == 0 else plot_h * count / max_count
        fill = colors.HexColor("#93c5fd") if "160" not in label and "170" not in label else colors.HexColor("#fca5a5")
        draw.add(Rect(x, bottom, bar_w, bar_h, fillColor=fill, strokeColor=None))
        draw.add(String(x + bar_w / 2, bottom + bar_h + 6, str(count), fontName="Helvetica", fontSize=8, textAnchor="middle"))
        draw.add(String(x + bar_w / 2, 8, label, fontName="Helvetica", fontSize=7, textAnchor="middle"))
    return draw


def recovery_drawing(rows: list[dict]) -> Drawing:
    width, height = 500, 220
    left, right, top, bottom = 35, 10, 38, 24
    plot_w = width - left - right
    plot_h = height - top - bottom
    draw = Drawing(width, height)
    add_title(draw, "近28天恢复趋势", "标准化展示睡眠、HRV 与静息心率的相对走势。")
    for i in range(5):
        y = bottom + plot_h * i / 4
        draw.add(Line(left, y, left + plot_w, y, strokeColor=colors.HexColor("#e5e7eb"), strokeWidth=0.7))
    draw.add(Line(left, bottom, left + plot_w, bottom, strokeColor=colors.HexColor("#94a3b8"), strokeWidth=0.8))
    metrics = [
        ("sleep_hours", colors.HexColor("#2563eb"), "睡眠"),
        ("hrv_night", colors.HexColor("#0f766e"), "HRV"),
        ("rhr", colors.HexColor("#dc2626"), "RHR"),
    ]
    step = plot_w / max(len(rows) - 1, 1)
    for idx, (key, color, label) in enumerate(metrics):
        vals = [row[key] for row in rows if row[key] is not None]
        if not vals:
            continue
        lo, hi = min(vals), max(vals)
        if lo == hi:
            lo -= 1
            hi += 1
        points = []
        for pos, row in enumerate(rows):
            val = row[key]
            if val is None:
                continue
            x = left + pos * step
            y = bottom + plot_h * ((val - lo) / (hi - lo))
            points.extend([x, y])
        draw.add(PolyLine(points, strokeColor=color, strokeWidth=1.7))
        for i in range(0, len(points), 2):
            draw.add(Circle(points[i], points[i + 1], 1.8, fillColor=color, strokeColor=None))
        lx = width - 110
        ly = height - 18 - idx * 12
        draw.add(Line(lx, ly, lx + 12, ly, strokeColor=color, strokeWidth=2))
        draw.add(String(lx + 16, ly - 3, label, fontName="STSong-Light", fontSize=8))
    for idx in [0, len(rows) // 4, len(rows) // 2, len(rows) * 3 // 4, len(rows) - 1]:
        if 0 <= idx < len(rows):
            x = left + idx * step
            draw.add(String(x, 8, rows[idx]["date"][5:], fontName="Helvetica", fontSize=6, textAnchor="middle"))
    return draw


def vo2_drawing(points: list[dict]) -> Drawing:
    width, height = 420, 220
    left, right, top, bottom = 35, 10, 38, 24
    plot_w = width - left - right
    plot_h = height - top - bottom
    draw = Drawing(width, height)
    add_title(draw, "VO2max 月度趋势", "Garmin 2025-04 到 2026-03 的月度点位。")
    vals = [float(point["value"]) for point in points]
    lo, hi = min(vals), max(vals)
    if lo == hi:
        lo -= 1
        hi += 1
    for i in range(5):
        y = bottom + plot_h * i / 4
        draw.add(Line(left, y, left + plot_w, y, strokeColor=colors.HexColor("#e5e7eb"), strokeWidth=0.7))
    draw.add(Line(left, bottom, left + plot_w, bottom, strokeColor=colors.HexColor("#94a3b8"), strokeWidth=0.8))
    step = plot_w / max(len(points) - 1, 1)
    poly = []
    for idx, point in enumerate(points):
        x = left + idx * step
        y = bottom + plot_h * ((float(point["value"]) - lo) / (hi - lo))
        poly.extend([x, y])
        draw.add(Circle(x, y, 2.1, fillColor=colors.HexColor("#0f766e"), strokeColor=None))
        draw.add(String(x, 8, point["month"][5:], fontName="Helvetica", fontSize=6, textAnchor="middle"))
    draw.add(PolyLine(poly, strokeColor=colors.HexColor("#0f766e"), strokeWidth=1.8))
    return draw


def monthly_timeline_drawing(rows: list[dict]) -> Drawing:
    width, height = 500, 230
    left, right, top, bottom = 35, 10, 42, 26
    plot_w = width - left - right
    plot_h = height - top - bottom
    draw = Drawing(width, height)
    add_title(draw, "近12个月训练时间轴", "堆叠柱状展示月度训练时长结构。")
    cats = [
        ("跑步", colors.HexColor("#0f766e")),
        ("跑步机", colors.HexColor("#60a5fa")),
        ("骑行", colors.HexColor("#f59e0b")),
        ("其他", colors.HexColor("#cbd5e1")),
    ]
    max_hours = max((row["total_h"] for row in rows), default=1.0)
    for i in range(5):
        y = bottom + plot_h * i / 4
        draw.add(Line(left, y, left + plot_w, y, strokeColor=colors.HexColor("#e5e7eb"), strokeWidth=0.7))
    draw.add(Line(left, bottom, left + plot_w, bottom, strokeColor=colors.HexColor("#94a3b8"), strokeWidth=0.8))
    step = plot_w / max(len(rows), 1)
    bar_w = step * 0.6
    for idx, row in enumerate(rows):
        x = left + idx * step + (step - bar_w) / 2
        y_cursor = bottom
        for key, color in cats:
            value = row["by_sport_h"].get(key, 0.0)
            if value <= 0:
                continue
            seg_h = plot_h * value / max_hours
            draw.add(Rect(x, y_cursor, bar_w, seg_h, fillColor=color, strokeColor=None))
            y_cursor += seg_h
        draw.add(String(x + bar_w / 2, 8, row["month"][5:], fontName="Helvetica", fontSize=6, textAnchor="middle"))
    legend_x = width - 95
    for idx, (label, color) in enumerate(cats):
        ly = height - 18 - idx * 12
        draw.add(Rect(legend_x, ly - 6, 8, 8, fillColor=color, strokeColor=None))
        draw.add(String(legend_x + 12, ly - 2, label, fontName="STSong-Light", fontSize=7))
    return draw


def build_styles():
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    styles = getSampleStyleSheet()
    styles.add(
        ParagraphStyle(
            name="ZhBody",
            parent=styles["BodyText"],
            fontName="STSong-Light",
            fontSize=10.5,
            leading=16,
            wordWrap="CJK",
            spaceAfter=5,
        )
    )
    styles.add(
        ParagraphStyle(
            name="ZhTitle",
            parent=styles["Title"],
            fontName="STSong-Light",
            fontSize=20,
            leading=26,
            alignment=TA_CENTER,
            spaceAfter=12,
        )
    )
    styles.add(
        ParagraphStyle(
            name="ZhH1",
            parent=styles["Heading1"],
            fontName="STSong-Light",
            fontSize=16,
            leading=22,
            spaceBefore=10,
            spaceAfter=8,
        )
    )
    styles.add(
        ParagraphStyle(
            name="ZhH2",
            parent=styles["Heading2"],
            fontName="STSong-Light",
            fontSize=13,
            leading=18,
            spaceBefore=8,
            spaceAfter=6,
        )
    )
    styles.add(
        ParagraphStyle(
            name="ZhBullet",
            parent=styles["BodyText"],
            fontName="STSong-Light",
            fontSize=10.5,
            leading=16,
            wordWrap="CJK",
            leftIndent=12,
            firstLineIndent=-8,
            bulletIndent=0,
            spaceAfter=4,
        )
    )
    styles.add(
        ParagraphStyle(
            name="ZhNumber",
            parent=styles["BodyText"],
            fontName="STSong-Light",
            fontSize=10.5,
            leading=16,
            wordWrap="CJK",
            leftIndent=14,
            firstLineIndent=-12,
            spaceAfter=4,
        )
    )
    return styles


def story_from_markdown(md_path: Path, chart_data: dict):
    styles = build_styles()
    story = []
    image_re = re.compile(r"!\[.*?\]\((.*?)\)")
    with md_path.open(encoding="utf-8") as f:
        lines = [line.rstrip("\n") for line in f]

    chart_map = {
        "weekly_load_16w.svg": weekly_load_drawing(chart_data["weekly_rows"]),
        "intensity_84d.svg": intensity_drawing(chart_data["intensity_bins"]),
        "recovery_28d.svg": recovery_drawing(chart_data["recovery_rows"]),
        "vo2max_12m.svg": vo2_drawing(chart_data["vo2_points"]),
        "monthly_timeline_12m.svg": monthly_timeline_drawing(chart_data["monthly_rows"]),
    }

    def inline_markup(text: str) -> str:
        text = escape(text)
        text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
        text = re.sub(r"`(.+?)`", r"<font name='Courier'>\1</font>", text)
        return text

    for idx, line in enumerate(lines):
        if not line.strip():
            story.append(Spacer(1, 4))
            continue
        if line.strip() == "---":
            story.append(Spacer(1, 6))
            continue
        if line.startswith("# "):
            story.append(Paragraph(inline_markup(line[2:].strip()), styles["ZhTitle"]))
            continue
        if line.startswith("## "):
            if idx > 0:
                story.append(Spacer(1, 4))
            story.append(Paragraph(inline_markup(line[3:].strip()), styles["ZhH1"]))
            continue
        if line.startswith("### "):
            story.append(Paragraph(inline_markup(line[4:].strip()), styles["ZhH2"]))
            continue
        if line.startswith("- ") or line.startswith("* "):
            story.append(Paragraph(f"• {inline_markup(line[2:].strip())}", styles["ZhBullet"]))
            continue
        if re.match(r"^\d+\.\s", line):
            story.append(Paragraph(inline_markup(line.strip()), styles["ZhNumber"]))
            continue
        match = image_re.match(line.strip())
        if match:
            chart_name = Path(match.group(1)).name
            drawing = chart_map.get(chart_name)
            if drawing is not None:
                story.append(Spacer(1, 6))
                story.append(drawing)
                story.append(Spacer(1, 8))
            continue
        story.append(Paragraph(inline_markup(line.strip()), styles["ZhBody"]))
    return story


def add_page_number(canvas, doc):
    canvas.setFont("Helvetica", 9)
    canvas.setFillColor(colors.HexColor("#6b7280"))
    canvas.drawRightString(A4[0] - 18 * mm, 12 * mm, f"Page {doc.page}")


def render_png_previews(pdf_path: Path, out_dir: Path, max_pages: int = 3) -> list[Path]:
    import pypdfium2 as pdfium

    out_dir.mkdir(parents=True, exist_ok=True)
    pdf = pdfium.PdfDocument(str(pdf_path))
    paths = []
    for index in range(min(len(pdf), max_pages)):
        page = pdf[index]
        bitmap = page.render(scale=2.0)
        image = bitmap.to_pil()
        out_path = out_dir / f"{pdf_path.stem}_page_{index + 1}.png"
        image.save(out_path)
        paths.append(out_path)
    return paths


def main():
    parser = argparse.ArgumentParser(description="Render the Chinese deep analysis report into one PDF.")
    parser.add_argument("--report-md", required=True)
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--output-pdf", required=True)
    parser.add_argument("--preview-dir", required=True)
    args = parser.parse_args()

    report_md = Path(args.report_md)
    output_pdf = Path(args.output_pdf)
    preview_dir = Path(args.preview_dir)
    chart_data = build_chart_data(Path(args.data_dir))

    story = story_from_markdown(report_md, chart_data)
    output_pdf.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        str(output_pdf),
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=18 * mm,
        title="Lion 深度分析报告",
        author="Codex",
    )
    doc.build(story, onFirstPage=add_page_number, onLaterPages=add_page_number)
    previews = render_png_previews(output_pdf, preview_dir)
    print(output_pdf)
    for path in previews:
        print(path)


if __name__ == "__main__":
    main()
