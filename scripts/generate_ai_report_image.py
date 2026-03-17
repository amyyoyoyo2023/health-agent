#!/usr/bin/env python3
from __future__ import annotations

import argparse
import base64
import json
import os
import re
from datetime import datetime
from pathlib import Path
from urllib.request import Request, urlopen


def infer_state(report: dict, mode: str) -> str:
    readiness = str(report.get("readiness", "")).lower()
    load_gate = str(report.get("load_gate", "")).lower()
    summary = str(report.get("summary", ""))
    # Morning: recovery oriented; Evening: execution quality oriented.
    if mode == "evening":
        closure = report.get("closure") if isinstance(report.get("closure"), dict) else {}
        status = str(closure.get("status", "")).lower()
        score = closure.get("score")
        if status in {"excellent", "aligned"}:
            return "good"
        if status == "deviated":
            return "caution"
        if isinstance(score, (int, float)):
            if float(score) >= 85:
                return "good"
            if float(score) < 65:
                return "caution"
        if re.search(r"(很有价值|完成了|执行良好|稳定|有效|不错|到位|有助于)", summary):
            return "good"
        if re.search(r"(未完成|中断|偏差|疲劳明显|状态差|不佳)", summary):
            return "caution"
        return "steady"

    if readiness == "high" and ("好" in summary or "恢复结论】：好" in summary):
        return "good"
    if readiness == "low" or load_gate == "no-intensity" or "差" in summary:
        return "caution"
    return "steady"


def state_style(state: str) -> tuple[str, str]:
    if state == "good":
        return ("开心自信、精神饱满、挥旗助威（不流汗）", "状态在线，继续加油！")
    if state == "caution":
        return ("温和认真、专注鼓励、举牌提醒恢复（不流汗）", "先恢复，再发力！")
    return ("元气微笑、积极鼓掌、拉拉队姿态（不流汗）", "稳住节奏，也在进步！")


def infer_train_decision(report: dict) -> tuple[str, str]:
    readiness = str(report.get("readiness", "")).lower()
    gate = str(report.get("load_gate", "")).lower()
    summary = str(report.get("summary", ""))
    if readiness == "low" or gate == "no-intensity" or "不练" in summary or "休息" in summary:
        return ("今天以恢复为主", "休息/轻活动")
    if gate == "limit-intensity":
        return ("可以练，但限制强度", "低-中强度")
    return ("可以正常训练", "中等强度")


def pick_sports(today_plan: list[str]) -> list[str]:
    text = " ".join(today_plan)
    options: list[str] = []
    mapping = [
        (r"(骑|cycling|bike)", "骑行"),
        (r"(跑|run)", "跑步"),
        (r"(划船|row)", "划船机"),
        (r"(力量|weight|无氧)", "力量"),
        (r"(走|步行|walk)", "快走"),
        (r"(游泳|swim)", "游泳"),
    ]
    for pattern, label in mapping:
        if re.search(pattern, text, re.I) and label not in options:
            options.append(label)
    if not options:
        options = ["快走", "骑行", "力量"]
    return options[:3]


def extract_completed_sports(report: dict) -> list[str]:
    text_parts = [str(report.get("summary", ""))]
    for key in ("why", "today_plan"):
        values = report.get(key) or []
        if isinstance(values, list):
            text_parts.extend([str(v) for v in values])
    text = " ".join(text_parts)
    found: list[str] = []
    mapping = [
        (r"(划船|row)", "划船机"),
        (r"(力量|无氧|weight|strength)", "力量训练"),
        (r"(骑|cycling|bike)", "骑行"),
        (r"(跑|run)", "跑步"),
        (r"(走|步行|walk)", "快走"),
        (r"(游泳|swim)", "游泳"),
    ]
    for pattern, label in mapping:
        if re.search(pattern, text, re.I) and label not in found:
            found.append(label)
    return found[:3]


def extract_completed_sports_from_workouts(workouts_path: str, date_str: str) -> list[str]:
    p = Path(workouts_path)
    if not p.exists():
        return []
    try:
        obj = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return []
    items = obj if isinstance(obj, list) else (obj.get("workouts", []) if isinstance(obj, dict) else [])

    found: list[str] = []
    mapping = [
        (r"(划船|row)", "划船机"),
        (r"(力量|无氧|weight|strength|weighttraining)", "力量训练"),
        (r"(骑|cycling|bike|ride)", "骑行"),
        (r"(跑|run)", "跑步"),
        (r"(走|步行|walk|hike)", "快走"),
        (r"(游泳|swim)", "游泳"),
    ]

    for a in items:
        if not isinstance(a, dict):
            continue
        s = str(a.get("start_date_local") or a.get("start_date") or a.get("date") or "")
        d = s[:10] if len(s) >= 10 else ""
        if d != date_str:
            continue
        text = " ".join([str(a.get("type") or ""), str(a.get("sport_type") or ""), str(a.get("name") or "")])
        for pattern, label in mapping:
            if re.search(pattern, text, re.I) and label not in found:
                found.append(label)
    return found[:3]


def mascot_line(state: str, decision: str, sports: list[str], character: str) -> str:
    lead = sports[0] if sports else "训练"
    if character == "林克":
        if state == "good":
            return f"今天这关先拿下{lead}，稳住节奏，体力条留给后面的Boss战。"
        if state == "caution":
            return f"先别硬闯，我带你用轻负荷过关，状态回满再开下一关。"
        return f"按任务板推进{lead}，不贪刀，稳稳通关。"
    if state == "good":
        return f"状态在线！先把{lead}稳稳做完，今天你会越练越顺！"
    if state == "caution":
        return f"今天先别硬刚，我陪你把{lead}练轻一点，质量拉满就赢了。"
    if "限制强度" in decision:
        return f"我们走稳一点路线，{lead}做扎实，明天再冲也不迟！"
    return f"节奏很棒，先把{lead}完成，今天照样有进步！"


def mascot_line_evening(state: str, sports: list[str], character: str) -> str:
    lead = " + ".join(sports[:2]) if sports else "今天训练"
    if character == "林克":
        if state == "good":
            return f"{lead}这关过得漂亮，今晚先回营地补给，明天继续推进主线。"
        if state == "caution":
            return f"{lead}已完成，但体力消耗偏大，今晚回营地恢复，明天降载。"
        return f"{lead}今日稳定通关，今晚整理装备，明天再开下一关。"
    if state == "good":
        return f"今天这组 {lead} 收得很漂亮！今晚补给和睡眠到位，明天继续稳。"
    if state == "caution":
        return f"{lead} 已完成，今晚先把恢复做满，明天我们按降载节奏走。"
    return f"{lead} 今天稳稳打卡，收操放松做好，明天再推进一小步。"


def pick_evening_animal(animal: str) -> str:
    # Avoid repeating morning mascot (default morning is often 小马).
    if animal == "小马":
        return "柴犬"
    return animal


def _extract_week_stages(report: dict) -> list[str]:
    lines = report.get("week_plan") or []
    if not isinstance(lines, list):
        lines = []
    out: list[str] = []
    for x in lines:
        s = str(x).strip()
        if not s:
            continue
        # Normalize legacy "D1 ..."/"D2 ..." prefixes to avoid map label confusion.
        s = re.sub(r"^\s*[Dd]\d+\s*[:：\-]?\s*", "", s)
        out.append(s)
    if len(out) < 7:
        defaults = [
            "D1 低中强度有氧 + 核心激活",
            "D2 力量基础（全身）",
            "D3 低强度恢复",
            "D4 中等耐力有氧",
            "D5 力量 + 核心",
            "D6 低强度活动或休息",
            "D7 周复盘与恢复",
        ]
        for d in defaults:
            if len(out) >= 7:
                break
            out.append(d)
    return out[:7]


def build_week_map_prompt(report: dict, theme: str, character: str) -> str:
    stages = _extract_week_stages(report)
    summary = str(report.get("summary", ""))
    targets = report.get("why") or []
    target_line = "；".join([str(x) for x in targets[:2]]) if isinstance(targets, list) else ""
    return f"""
请生成一张中文游戏地图风格海报，竖版 9:16，主题是《塞尔达 王国之泪》训练冒险周。

核心美术要求（最高优先级）：
- 画风对齐《塞尔达 王国之泪》：奇幻冒险、手绘质感、半写实游戏概念图风格。
- 禁止Q版、禁止幼态卡通、禁止扁平贴纸风、禁止儿童插画风。
- 角色必须是“林克”的经典青年英雄形象：正常人体比例、冒险装备、英气自然，不要变成通用小人。
- 视觉应像“游戏世界地图 + 任务路线”，不是手机UI，不是信息图模板。

构图与信息要求：
- 地图标题：海拉鲁训练周地图
- 副标题：七天主线任务
- 一张完整地图，清晰标出 7 个发光节点，并用发光路径连接形成闯关路线。
- 地图节点只做“图形节点”，不要在节点旁写 D1/D2 或日期文字，避免拥挤和错误编号。
- 在地图右侧单独放“七天任务清单”卡片，严格按 7 行展示（每行只出现一次）：
  1. {stages[0]}
  2. {stages[1]}
  3. {stages[2]}
  4. {stages[3]}
  5. {stages[4]}
  6. {stages[5]}
  7. {stages[6]}
- 地图含 3 类区域：草原区、山地区、神庙区，对应不同训练难度。
- 放置“本周目标”小卡片（2-3条）：训练总量、力量/核心目标、恢复约束。
- 画面中保留林克角色（不是图标），并给一句符合林克气质的短台词：冷静、果断、务实。

文字与输出约束：
- 全中文，禁止英文和字母
- 若模型倾向输出英文地名，强制替换为中文：草原区、山地区、神庙区
- 若出现英文标题（例如 Weekly Goals），必须改成中文“本周目标”
- 七天任务清单必须保持 7 行完整且不重复，不得跳号
- 不出现“第一块/第二块/提示词”等说明性词
- 保持高可读性，避免文字过密
- 允许奇幻地图质感与光影，但不要过暗

参考摘要：
{summary}
{target_line}
    """.strip()


def _date_label_cn(date_str: str | None) -> str:
    if not date_str:
        return ""
    try:
        d = datetime.fromisoformat(date_str[:10])
        return f"{d.month}月{d.day}日"
    except Exception:
        return date_str


def _week_date_labels_cn(week_start_date: str | None) -> list[str]:
    if not week_start_date:
        return ["第1天", "第2天", "第3天", "第4天", "第5天", "第6天", "第7天"]
    try:
        d0 = datetime.fromisoformat(week_start_date[:10])
    except Exception:
        return ["第1天", "第2天", "第3天", "第4天", "第5天", "第6天", "第7天"]
    labels: list[str] = []
    for i in range(7):
        d = d0.fromordinal(d0.toordinal() + i)
        labels.append(f"{d.month}月{d.day}日")
    return labels


def _morning_basis_lines(report: dict) -> list[str]:
    lines: list[str] = []
    summary = str(report.get("summary", ""))
    why = report.get("why") or []
    if "睡眠" in summary:
        lines.append("昨夜睡眠与睡眠评分决定了恢复基础。")
    if "HRV" in summary or "hrv" in summary.lower():
        lines.append("HRV 相对近期均值的变化提示了自主神经恢复状态。")
    if "静息心率" in summary or "rhr" in summary.lower():
        lines.append("静息心率相对基线的抬升/回落用于判断是否需要降载。")
    if len(lines) < 2 and isinstance(why, list):
        for item in why:
            s = str(item).strip()
            if not s:
                continue
            lines.append(s)
            if len(lines) >= 2:
                break
    if not lines:
        lines = ["综合睡眠、HRV 与静息心率等恢复指标，今天以控强度推进。"]
    return lines[:2]


def build_prompt(
    report: dict,
    mode: str,
    character: str,
    completed_override: list[str] | None = None,
    stage_label: str | None = None,
    report_date: str | None = None,
    week_start_date: str | None = None,
) -> str:
    if mode == "weekly-recap-finale":
        recap = report.get("recap_metrics") if isinstance(report.get("recap_metrics"), dict) else {}
        completion = recap.get("completion_rate", "N/A")
        avg_score = recap.get("avg_score", "N/A")
        deviated = recap.get("deviated_days", "N/A")
        nxt = report.get("next_week_draft") if isinstance(report.get("next_week_draft"), dict) else {}
        focus = str(nxt.get("focus", "稳中推进"))
        mins = nxt.get("weekly_minutes_target", "N/A")
        intensity_days = nxt.get("intensity_days_target", "N/A")
        strength_days = nxt.get("strength_days_target", "N/A")
        core_days = nxt.get("core_days_target", "N/A")
        summary = str(report.get("summary", ""))
        return f"""
请生成一张中文竖版海报（9:16），作为《塞尔达 王国之泪》林克系列的“周收尾图”。

美术风格：
- 对齐《王国之泪》：奇幻冒险、手绘质感、半写实。
- 角色是林克标准青年形象，非Q版，收官氛围。

版式（三块清晰卡片）：
1) 顶部：本周收官结论
   - 标题：本周收官
   - 日期标签：{_date_label_cn(report_date)} 周复盘
   - 核心指标：完成度 {completion}%｜闭环均分 {avg_score}｜偏离天数 {deviated}
   - 一句收官评语（务实，不鸡汤）
2) 中部：本周战果
   - 用 2-3 行中文总结本周训练结果与恢复表现（基于下面摘要）
   - 摘要参考：{summary}
3) 底部：下周主线任务
   - 焦点：{focus}
   - 目标卡：周训练 {mins} 分钟；强度日 {intensity_days} 天；力量 {strength_days} 天；核心 {core_days} 天
   - 林克对话：一条“收官后进入下周主线”的台词

强约束：
- 全中文，禁止英文和字母
- 不出现提示词结构词
- 信息清晰、层级明确，适合作为系列收尾图
""".strip()

    if mode == "week-plan-map":
        stages = _extract_week_stages(report)
        labels = _week_date_labels_cn(week_start_date)
        # Use date labels to avoid Day index confusion in generated maps.
        report2 = dict(report)
        report2["week_plan"] = [f"{labels[i]} {stages[i]}" for i in range(7)]
        return build_week_map_prompt(report2, theme="塞尔达 王国之泪", character=character)

    state = infer_state(report, mode=mode)
    face, cheer = state_style(state)
    summary = str(report.get("summary", ""))
    main_plan = ""
    plans = report.get("today_plan") or []
    if isinstance(plans, list) and plans:
        main_plan = str(plans[0])
    if not main_plan:
        main_plan = "40分钟区2有氧"

    mode_title = "恢复结论" if mode == "morning" else "执行结论"
    panel_title = "今日计划" if mode == "morning" else "明日方向"

    palettes = [
        "薄荷绿+奶白+柠檬黄点缀",
        "天空蓝+暖白+珊瑚橙点缀",
        "蜜桃粉+米白+草绿点缀",
    ]
    palette = palettes[0] if mode == "morning" else "天空蓝+暖白+橙色点缀"
    style_hint = (
        "运动应用吉祥物贴纸风：圆润线条、扁平上色、简洁高对比、可爱但专业。"
        "避免写实和复杂背景，不要复刻任何品牌logo。"
    )

    decision, intensity = infer_train_decision(report)
    sports = pick_sports(plans if isinstance(plans, list) else [])
    talk = mascot_line(state, decision, sports, character=character)
    sports_text = "、".join(sports)
    core_word = "好" if state == "good" else "一般" if state == "steady" else "谨慎"

    if mode == "morning":
        if character == "林克":
            stage = stage_label or (_date_label_cn(report_date) + " 晨报" if report_date else "今日晨报")
            basis_lines = _morning_basis_lines(report)
            return f"""
请生成一张中文竖版海报（9:16），用于晨报，题材是《塞尔达 王国之泪》。

美术风格（最高优先级）：
- 对齐《王国之泪》：奇幻冒险、手绘质感、半写实游戏概念图。
- 禁止Q版、禁止扁平卡通贴纸风、禁止幼态人物。
- 角色必须是林克的标准青年英雄形象（正常比例、英气自然）。

版式要求（按你给的参考图风格）：
- 顶部卷轴标题 + 三块信息区：恢复结论框、今日计划框、底部角色对话框。
- 信息层级强、标题显著、框体清晰，整体可读性优先。

画面内容（晨报）：
1) 顶部卷轴标题
   - 文案：海拉鲁训练周地图 - {stage}
2) 第一信息框：恢复结论
   - 主结论：{core_word}
   - 结论下方补充一句主线推进文案（务实，不鸡汤）
   - 结论下方增加“判断依据”1-2条：
     - {basis_lines[0]}
     - {basis_lines[1] if len(basis_lines) > 1 else basis_lines[0]}
3) 第二信息框：今日计划
   - 主句：{main_plan}
   - 训练项目：{sports_text}
   - 运动示意必须是林克本人动作（例如轻松骑行/快走），不能只用通用图标。
4) 第三信息框：角色对话
   - 林克头像 + 对话气泡：{talk}
   - 语气：冷静、果断、鼓励，不鸡汤。

文字与约束：
- 全中文，禁止英文和字母
- 禁止出现提示词结构词（如第一块/第二块）
- 信息简洁，重点突出，不要长段落
- 风格与“海拉鲁训练周地图”保持同系列

参考摘要：
{summary}
""".strip()

        return f"""
请生成一张中文卡通信息海报，竖版 9:16。整体轻快、明朗、活力，不要灰暗。
风格：{style_hint}
配色：{palette}

版式必须是三块均衡卡片（不要让第一块过大）：
1) 核心结论卡（约占 30%-35%）
   - 标题：恢复结论
   - 结论词：{core_word}，但不要做成超大单字霸屏
   - 用更可爱表达：例如“状态徽章/贴纸”样式（圆角徽章 + 小图标 + 短词）
   - 徽章文案示例（任选其一并优化）：`😊 好状态` / `🟢 恢复在线` / `状态良好`
   - 同卡补充两行关键句：
     - 训练决策：{decision}
     - 强度建议：{intensity}
2) 今日计划卡（约占 30%-35%）
   - 标题：今日计划
   - 主句：{main_plan}
   - 训练项目胶囊按钮（2-3个）：{sports_text}
3) 角色互动卡（约占 30%-35%）
   - 角色：{character}，姿态是“拉拉队员”在鼓励用户，不可疲惫，不可流汗
   - 动作和表情必须匹配上面的结论与强度建议
   - 对话气泡文案：{talk}

文字规范：
- 全中文，少字大字，强信息层级
- 不要长段落，不要英文，不要密集说明
- 严禁任何英文字母（A-Z/a-z）出现在画面文字里
- 不要固定模板腔，语气要自然有“活人感”
- 视觉精致感要求：留白充足、圆角统一、线条干净、按钮和徽章尺寸协调

这次报告参考摘要：
{summary}
""".strip()

    # Evening layout: evaluation + tonight notes + mascot, style aligned with morning.
    completed = completed_override or extract_completed_sports(report)
    completed_text = " + ".join(completed) if completed else "今日训练"
    cautions = report.get("cautions") or []
    tips = [str(x) for x in cautions[:2]] if isinstance(cautions, list) else []
    if len(tips) < 2:
        extra = [
            "晚餐优先蛋白质+碳水，避免油炸和过晚进食。",
            "睡前30分钟做轻拉伸，保证连续睡眠。",
        ]
        for t in extra:
            if t not in tips:
                tips.append(t)
            if len(tips) >= 2:
                break
    analysis = "，".join([str(x) for x in (report.get("why") or [])[:2]]) if isinstance(report.get("why"), list) else ""
    closure = report.get("closure") if isinstance(report.get("closure"), dict) else {}
    closure_status = str(closure.get("status", "")).lower()
    closure_score = closure.get("score")
    verdict = "好" if state == "good" else "一般" if state == "steady" else "谨慎"
    if mode == "evening":
        if closure_status == "excellent":
            verdict = "优秀"
        elif closure_status in {"aligned", "partial"}:
            verdict = "良好"
        elif closure_status == "deviated":
            verdict = "偏离"
    evening_character = pick_evening_animal(character)
    mascot_talk = mascot_line_evening(state, completed if completed else ["训练"], character=character)
    closure_line = ""
    if mode == "evening" and isinstance(closure_score, (int, float)):
        closure_line = f"（闭环评分 {int(closure_score)} 分）"
    day_label = _date_label_cn(report_date)

    if mode == "evening" and character == "林克":
        return f"""
请生成一张中文竖版海报（9:16），用于晚报，题材是《塞尔达 王国之泪》。

美术风格（最高优先级）：
- 对齐《王国之泪》：奇幻冒险、手绘质感、半写实游戏概念图。
- 禁止Q版、禁止扁平卡通贴纸风、禁止幼态人物。
- 角色必须是林克的标准青年英雄形象（正常比例、英气自然）。

画面内容（晚报）：
1) 顶部：执行结论
   - 标题：执行结论
   - 日期标签：{day_label} 晚报
   - 结论标签：{verdict}{closure_line}
   - 今日完成项目：{completed_text}
   - 2-3行简短分析：效率、效果、偏差（若有）
2) 中部：今晚注意事项
   - 两条建议：
     - {tips[0]}
     - {tips[1]}
3) 底部：角色互动
   - 必须是林克本人形象（不是通用图标）
   - 对话气泡：{mascot_talk}
   - 语境是“今天已完成训练，准备恢复与明日推进”

关键约束：
- 全中文，禁止英文和字母
- 运动项目示意必须由林克动作表达（例如骑行动作），不能只用通用图标
- 不出现“第一块/第二块”等提示词结构词
- 风格与周地图、晨报保持同系列

参考摘要：
{summary}
{analysis}
""".strip()

    return f"""
请生成一张中文卡通信息海报，竖版 9:16。风格与晨报一致：轻快、明亮、运动App吉祥物贴纸感。
整体风格：{style_hint}
配色方向：天空蓝+暖白+珊瑚橙点缀（不要灰蒙蒙，不要整张黄色）。
画面结构要求：纯卡片海报，不要手机壳、设备边框、机械外壳、仪表盘外框。

必须三大内容区：
1) 第一块（约35%）
   - 标题：执行结论
   - 结论标签：{verdict}{closure_line}
   - 仅画今天实际完成的项目：{completed_text}
   - 严禁画未完成项目（例如今天没跑步就不能画跑步）
   - 给 2-3 行简短分析文本（不是只有结论）：效率如何、效果如何
   - 文案禁止重复表达：同一含义只说一次，不要“总训练约X分钟”连续重复
   - 分析参考：{analysis if analysis else summary}

2) 第二块（约30%）
   - 标题：今晚注意事项
   - 两条清晰建议：
     - {tips[0]}
     - {tips[1]}
   - 视觉上做成卡片/清单样式

3) 第三块（约35%）
   - 角色 {evening_character} 做“拉拉队员”动作，精神饱满，不流汗
   - 表情：{face}
   - 对话气泡：{mascot_talk}
   - 语境必须是“今天已经练完”，禁止出现“你会越练越顺/先把训练做完”这类训练前口吻

设计约束：
- 全中文，信息清晰，留白充足
- 文案自然，不机械模板腔
- 不要英文，不要复杂背景噪音
- 严禁任何英文字母（A-Z/a-z）出现在画面文字里
- 运动项目标签必须中文（例如“跑步/骑行/力量训练”），禁止出现 Running/Runing/Ride/Workout
- 保持和晨报风格统一（同系列感）
- 不要把提示词或结构说明画进图里，禁止出现“头图/中区/下区/第一块/第二块/第三块”等词
""".strip()


def call_openrouter_image(prompt: str, model: str) -> bytes:
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise RuntimeError("Missing OPENROUTER_API_KEY")

    payload = {
        "model": model,
        "modalities": ["image", "text"],
        "messages": [{"role": "user", "content": prompt}],
        "image_config": {"aspect_ratio": "9:16", "image_size": "2K"},
    }
    req = Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(req, timeout=180) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    msg = data["choices"][0]["message"]
    images = msg.get("images") or []
    if not images:
        raise RuntimeError(f"No image returned: {data}")
    image_url = images[0]["image_url"]["url"]
    if not image_url.startswith("data:image/"):
        raise RuntimeError("Unexpected image format from model")
    _, b64 = image_url.split(",", 1)
    return base64.b64decode(b64)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate cartoon report image with dynamic mascot mood")
    parser.add_argument("--input", required=True, help="Report json path")
    parser.add_argument("--output", required=True, help="Output image path (.png)")
    parser.add_argument("--mode", choices=["morning", "evening", "week-plan-map", "weekly-recap-finale"], required=True, help="Report mode")
    parser.add_argument("--animal", default=None, help="Deprecated alias; use --character")
    parser.add_argument("--character", default="小马", help="Character, e.g. 林克/小马/柴犬")
    parser.add_argument("--model", default="google/gemini-3.1-flash-image-preview", help="OpenRouter image model")
    parser.add_argument("--workouts", default="data/workouts.json", help="Workouts path for actual completed sports")
    parser.add_argument("--date", help="Date YYYY-MM-DD for completed sports; defaults to report filename date")
    parser.add_argument("--stage-label", help="Optional stage label for game-themed narrative, e.g. D1 起步关")
    parser.add_argument("--report-date", help="Optional report date label YYYY-MM-DD")
    parser.add_argument("--week-start-date", help="Optional week start date YYYY-MM-DD for map labels")
    args = parser.parse_args()

    report = json.loads(Path(args.input).read_text(encoding="utf-8"))
    character = args.character or args.animal or "小马"
    completed_override = None
    date_str = args.date
    if not date_str:
        m = re.search(r"(\d{4}-\d{2}-\d{2})", Path(args.input).name)
        date_str = m.group(1) if m else datetime.now().strftime("%Y-%m-%d")
    if args.mode == "evening":
        completed_override = extract_completed_sports_from_workouts(args.workouts, date_str)
    report_date = args.report_date or date_str
    prompt = build_prompt(
        report,
        mode=args.mode,
        character=character,
        completed_override=completed_override,
        stage_label=args.stage_label,
        report_date=report_date,
        week_start_date=args.week_start_date,
    )
    img = call_openrouter_image(prompt, model=args.model)
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(img)
    print(f"generated: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
