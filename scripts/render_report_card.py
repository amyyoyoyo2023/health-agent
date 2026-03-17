#!/usr/bin/env python3
from __future__ import annotations

import argparse
import html
import json
import re
from pathlib import Path


def wrap_text(text: str, width: int) -> list[str]:
    lines: list[str] = []
    buf = ""
    count = 0
    for ch in text:
        w = 2 if ord(ch) > 127 else 1
        if ch == "\n":
            lines.append(buf)
            buf = ""
            count = 0
            continue
        if count + w > width:
            lines.append(buf)
            buf = ch
            count = w
        else:
            buf += ch
            count += w
    if buf:
        lines.append(buf)
    return lines or [""]


def pick_verdict(summary: str) -> str:
    if "好" in summary:
        return "好!!!"
    if "差" in summary:
        return "谨慎"
    return "一般"


def pick_mode_title(raw_title: str) -> str:
    title = raw_title.lower()
    if "evening" in title or "晚报" in raw_title:
        return "执行结论"
    if "weekly" in title or "周报" in raw_title:
        return "本周结论"
    return "恢复结论"


def extract_main_plan(today_plan: list[str]) -> str:
    if not today_plan:
        return "30-45分钟 轻中强度有氧"
    s = today_plan[0]
    dur = re.search(r"(\d+\s*[-~–]?\s*\d*\s*分钟|\d+\s*分钟)", s)
    zone = re.search(r"(Z2|Z1|区2|二区|低强度|中等强度)", s)
    chunks = []
    if dur:
        chunks.append(dur.group(1).replace(" ", ""))
    if zone:
        chunks.append(zone.group(1))
    if chunks:
        return f"{' '.join(chunks)} 训练"
    return s[:18] + ("..." if len(s) > 18 else "")


def activity_pills(today_plan: list[str], summary: str) -> list[str]:
    text = " ".join(today_plan) + " " + summary
    options = []
    if re.search(r"骑|cycling|bike", text, re.I):
        options.append("骑行")
    if re.search(r"跑|run", text, re.I):
        options.append("跑步")
    if re.search(r"走|步行|walk", text, re.I):
        options.append("步行")
    if re.search(r"力|weight|strength", text, re.I):
        options.append("力量")
    if not options:
        options = ["有氧", "恢复"]
    return options[:3]


def render_svg(data: dict, title: str) -> str:
    summary = str(data.get("summary", ""))
    today_plan = data.get("today_plan") or []
    cautions = data.get("cautions") or []
    why = data.get("why") or []

    verdict = pick_verdict(summary)
    mode_title = pick_mode_title(title)
    plan_main = extract_main_plan(today_plan if isinstance(today_plan, list) else [])
    pills = activity_pills(today_plan if isinstance(today_plan, list) else [], summary)
    tips = (cautions if isinstance(cautions, list) else [])[:2]
    if not tips:
        tips = (why if isinstance(why, list) else [])[:2]
    if not tips:
        tips = ["保持节奏，控制强度上限。"]

    w, h = 900, 1500
    navy = "#111735"
    paper = "#f6f2e8"
    accent = "#2f3a76"
    pill_dark = "#4a4a4a"

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        "<defs>",
        '<filter id="noise"><feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" stitchTiles="stitch"/><feColorMatrix type="saturate" values="0"/><feComponentTransfer><feFuncA type="table" tableValues="0 0.03"/></feComponentTransfer></filter>',
        "</defs>",
        f'<rect x="0" y="0" width="{w}" height="{h}" fill="{paper}"/>',
        f'<rect x="0" y="0" width="{w}" height="{h}" filter="url(#noise)"/>',
        f'<rect x="24" y="24" width="{w-48}" height="{h-48}" rx="26" fill="none" stroke="{navy}" stroke-width="4"/>',
        # Panel 1
        f'<rect x="46" y="52" width="{w-92}" height="370" rx="24" fill="none" stroke="{navy}" stroke-width="4"/>',
        f'<text x="{w/2}" y="140" text-anchor="middle" fill="{navy}" font-size="82" font-weight="800" font-family="PingFang SC, Noto Sans CJK SC, sans-serif">{html.escape(mode_title)}</text>',
        f'<ellipse cx="{w/2}" cy="290" rx="170" ry="112" fill="none" stroke="{navy}" stroke-width="5"/>',
        f'<text x="{w/2}" y="320" text-anchor="middle" fill="{navy}" font-size="92" font-weight="900" font-family="PingFang SC, Noto Sans CJK SC, sans-serif">{html.escape(verdict)}</text>',
        f'<text x="{w/2}" y="395" text-anchor="middle" fill="{accent}" font-size="34" font-weight="700" font-family="PingFang SC, Noto Sans CJK SC, sans-serif">状态: {html.escape(str(data.get("readiness", "")).upper())} / 门控: {html.escape(str(data.get("load_gate", "")))}</text>',
        # Panel 2
        f'<rect x="46" y="456" width="{w-92}" height="420" rx="24" fill="none" stroke="{navy}" stroke-width="4"/>',
        f'<text x="96" y="550" fill="{navy}" font-size="78" font-weight="800" font-family="PingFang SC, Noto Sans CJK SC, sans-serif">今日计划</text>',
        f'<text x="96" y="690" fill="{navy}" font-size="72" font-weight="800" font-family="PingFang SC, Noto Sans CJK SC, sans-serif">{html.escape(plan_main)}</text>',
    ]

    # Pills
    pill_x = 96
    pill_y = 740
    for i, pill in enumerate(pills):
        x = pill_x + i * 250
        fill = pill_dark if i == 0 else "none"
        txt_color = paper if i == 0 else navy
        lines.append(f'<rect x="{x}" y="{pill_y}" width="220" height="88" rx="44" fill="{fill}" stroke="{navy}" stroke-width="4"/>')
        lines.append(
            f'<text x="{x+110}" y="{pill_y+58}" text-anchor="middle" fill="{txt_color}" font-size="54" font-weight="700" font-family="PingFang SC, Noto Sans CJK SC, sans-serif">{html.escape(pill)}</text>'
        )

    # Panel 3
    lines.extend(
        [
            f'<rect x="46" y="910" width="{w-92}" height="548" rx="24" fill="none" stroke="{navy}" stroke-width="4"/>',
            f'<text x="96" y="995" fill="{navy}" font-size="70" font-weight="800" font-family="PingFang SC, Noto Sans CJK SC, sans-serif">关键提醒</text>',
        ]
    )

    ty = 1070
    for tip in tips:
        for idx, line in enumerate(wrap_text(tip, 56)[:3]):
            prefix = "• " if idx == 0 else "  "
            lines.append(
                f'<text x="96" y="{ty}" fill="{navy}" font-size="40" font-weight="600" font-family="PingFang SC, Noto Sans CJK SC, sans-serif">{html.escape(prefix + line)}</text>'
            )
            ty += 56
        ty += 24

    lines.extend(
        [
            f'<rect x="580" y="1260" width="240" height="120" rx="24" fill="none" stroke="{navy}" stroke-width="4"/>',
            f'<text x="700" y="1340" text-anchor="middle" fill="{navy}" font-size="72" font-weight="900" font-family="PingFang SC, Noto Sans CJK SC, sans-serif">加油!!</text>',
            f'<text x="{w/2}" y="{h-24}" text-anchor="middle" fill="{accent}" font-size="24" font-family="PingFang SC, Noto Sans CJK SC, sans-serif">{html.escape(title)}</text>',
            "</svg>",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Render report JSON to concise SVG card")
    parser.add_argument("--input", required=True, help="Report json path")
    parser.add_argument("--output", required=True, help="Output svg path")
    parser.add_argument("--title", default="Health Agent Report", help="Card title")
    args = parser.parse_args()

    data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_svg(data, title=args.title), encoding="utf-8")
    print(f"rendered: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

