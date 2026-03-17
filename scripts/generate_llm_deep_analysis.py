#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

from health_agent.llm_agent import Message, llm_chat


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_text(path: Path | None) -> str:
    if not path:
        return ""
    return path.read_text(encoding="utf-8")


def build_payload(data_dir: Path) -> dict:
    workouts = load_json(data_dir / "workouts.json")
    recovery = load_json(data_dir / "recovery_log.json")
    body = load_json(data_dir / "body_profile.json")
    vo2 = load_json(data_dir / "vo2max_1y_2025-04_to_2026-03.json")
    subjective = load_json(data_dir / "subjective_notes.json")

    return {
        "body_profile": body,
        "vo2_latest": vo2.get("latest"),
        "vo2_range": vo2.get("range"),
        "vo2_delta_1y": vo2.get("delta_1y"),
        "subjective_notes": subjective[-3:] if isinstance(subjective, list) else subjective,
        "workouts_count": len(workouts),
        "workouts_tail": workouts[-25:],
        "recovery_total_days": len((recovery or {}).get("by_date", {})),
        "recovery_tail": list((recovery or {}).get("by_date", {}).items())[-30:],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a deep analysis report with an LLM.")
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--mode", choices=["gpt", "gemini", "integrated"], required=True)
    parser.add_argument("--base-report")
    parser.add_argument("--appendix-report")
    parser.add_argument("--peer-report-a")
    parser.add_argument("--peer-report-b")
    args = parser.parse_args()

    data_dir = Path(args.data_dir)
    output = Path(args.output)

    payload = build_payload(data_dir)
    base_report = load_text(Path(args.base_report)) if args.base_report else ""
    appendix_report = load_text(Path(args.appendix_report)) if args.appendix_report else ""
    peer_report_a = load_text(Path(args.peer_report_a)) if args.peer_report_a else ""
    peer_report_b = load_text(Path(args.peer_report_b)) if args.peer_report_b else ""

    system = Message(
        role="system",
        content=(
            "你是资深耐力训练分析师和运动健康顾问。"
            "请基于提供的数据与草稿做深度分析，不要只罗列数据。"
            "输出必须是中文 Markdown，结构清晰，可执行。"
            "不要做医疗诊断，但可做风险提示与就医触发条件。"
        ),
    )

    if args.mode == "integrated":
        task = (
            "请输出一份“整合版深度分析报告”。"
            "你需要综合两份模型报告与抽样附录，抽取一致结论，指出分歧，并给出你最终更推荐采纳的判断。"
            "必须包含：核心结论、运动员画像、身体结构与承载、时间轴、强度与负荷、恢复与睡眠、抽样附录整合结论、"
            "风险分级、未来4周建议、现在就能做/接下来观察/仍需补的数据。"
            "每个章节都要有“结论 + 证据 + 解释 + 建议”。"
            "如果两份模型报告存在不一致，请明确写出“分歧点”和“你的整合判断”。"
        )
    elif args.mode == "gemini":
        task = (
            "请按类似深度分析 skill 的逻辑输出一份“Gemini版深度分析报告”。"
            "必须包含：运动员画像分析、身体结构与运动承载分析、时间轴分析、强度与训练负荷分析、"
            "恢复与睡眠分析、负荷-恢复联动、运动类型标签分析、适合运动类型推断、风险分级、未来4周建议、"
            "现在就能做/接下来观察/需要补的数据。"
            "每个章节都给出“结论 + 数据证据 + 解释 + 建议”，并注明不确定结论的置信度。"
            "把抽样附录中的发现整合进主判断，不要只重复附录。"
        )
    else:
        task = (
            "请按类似深度分析 skill 的逻辑输出一份“GPT版深度分析报告”。"
            "必须包含：运动员画像分析、身体结构与运动承载分析、时间轴分析、强度与训练负荷分析、"
            "恢复与睡眠分析、负荷-恢复联动、运动类型标签分析、适合运动类型推断、风险分级、未来4周建议、"
            "现在就能做/接下来观察/需要补的数据。"
            "每个章节都给出“结论 + 数据证据 + 解释 + 建议”，并注明不确定结论的置信度。"
            "把抽样附录中的发现整合进主判断，不要只重复附录。"
        )

    user_content = [
        task,
        "",
        "结构化数据摘要 JSON：",
        json.dumps(payload, ensure_ascii=False),
    ]
    if base_report:
        user_content.extend(["", "基础报告草稿：", base_report])
    if appendix_report:
        user_content.extend(["", "抽样深挖附录：", appendix_report])
    if peer_report_a:
        user_content.extend(["", "参考报告 A：", peer_report_a])
    if peer_report_b:
        user_content.extend(["", "参考报告 B：", peer_report_b])

    raw = llm_chat([system, Message(role="user", content="\n".join(user_content))], model=args.model)

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(raw, encoding="utf-8")

    meta = {
        "model": args.model,
        "mode": args.mode,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "output": str(output),
        "inputs": {
            "base_report": str(args.base_report) if args.base_report else None,
            "appendix_report": str(args.appendix_report) if args.appendix_report else None,
            "peer_report_a": str(args.peer_report_a) if args.peer_report_a else None,
            "peer_report_b": str(args.peer_report_b) if args.peer_report_b else None,
        },
    }
    output.with_suffix(".meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    print(output)


if __name__ == "__main__":
    main()
