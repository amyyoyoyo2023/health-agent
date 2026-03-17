from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from typing import Any
from urllib.request import Request, urlopen

from .recovery import compute_recovery_status
from .training_load import compute_load_metrics, load_gate_from_acwr
from .workouts import summarize_workouts_for_days


@dataclass
class Message:
    role: str
    content: str


def _must_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing env var: {name}")
    return value


def _strip_code_fence(text: str) -> str:
    s = (text or "").strip()
    if s.startswith("```"):
        if "\n" in s:
            s = s.split("\n", 1)[1]
        if "```" in s:
            s = s.rsplit("```", 1)[0]
    return s.strip()


def _extract_first_json_object(text: str) -> str:
    s = (text or "").strip()
    start = s.find("{")
    end = s.rfind("}")
    if start != -1 and end != -1 and end > start:
        return s[start : end + 1]
    return s


def _safe_json_loads(raw: str) -> dict[str, Any]:
    cleaned = _extract_first_json_object(_strip_code_fence(raw))
    try:
        obj = json.loads(cleaned)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    return {}


def llm_chat(messages: list[Message], model: str | None = None) -> str:
    api_key = _must_env("OPENROUTER_API_KEY")
    base = os.getenv("OPENROUTER_BASE", "https://openrouter.ai/api/v1").rstrip("/")
    timeout_s = float(os.getenv("OPENROUTER_TIMEOUT_SECONDS", "240"))
    url = f"{base}/chat/completions"
    payload = {
        "model": model or os.getenv("DEFAULT_MODEL", "openai/gpt-5.3-codex"),
        "messages": [{"role": m.role, "content": m.content} for m in messages],
        "temperature": 0.4,
    }
    req = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(req, timeout=timeout_s) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"]


def _fallback_report(mode: str, readiness: str, load_gate: str) -> dict[str, Any]:
    summary = "数据不足，先按保守策略执行。"
    if mode == "morning":
        summary = "【恢复结论】：一般。建议今天以中低强度训练为主，优先保证恢复。"
    elif mode == "evening":
        summary = "今日完成情况已记录，明日训练方向以次日恢复指标为准。"
    elif mode == "week_plan":
        summary = "本周计划已初始化，建议按周目标执行并保持每日闭环。"
    elif mode == "weekly_recap":
        summary = "本周复盘已生成，建议下周延续有效策略并修正偏差。"
    elif mode == "weekly":
        summary = "本周训练与恢复数据已汇总，建议下周维持渐进负荷。"
    return {
        "summary": summary,
        "readiness": readiness,
        "load_gate": load_gate,
        "today_plan": ["中低强度训练或主动恢复，依据体感微调。"],
        "week_plan": ["维持 3-4 次训练，至少 1 天恢复日。"],
        "why": ["依据恢复与训练负荷门控结果生成。"],
        "cautions": ["出现持续疲劳或异常不适时，及时降载。"],
    }


def generate_llm_report(
    mode: str,
    user_input: str,
    today: dict[str, Any],
    recovery: dict[str, Any],
    history: dict[str, Any],
    workouts: list[dict[str, Any]],
    today_date: str,
    continuity_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    wk7 = summarize_workouts_for_days(workouts, today_date=today_date, days=7)
    wk28 = summarize_workouts_for_days(workouts, today_date=today_date, days=28)
    load_stats = compute_load_metrics(history, today_date)
    gate_info = load_gate_from_acwr(load_stats.get("acwr"))
    recovery_info = compute_recovery_status(recovery)
    load_gate = gate_info["load_gate"]
    readiness_hint = recovery_info["readiness_hint"]

    if mode == "morning":
        instruction = (
            "输出【早报】。summary 必须以“【恢复结论】：好/一般/差”开头，"
            "并引用至少两项恢复相关字段。"
            "若 continuity_context 中存在 yesterday_closure=deviated，则 today_plan 必须降载。"
        )
    elif mode == "evening":
        instruction = (
            "输出【晚报】。重点复盘今天执行情况（训练或休息）的意义，并给出明天方向。"
            "summary 不得以恢复结论开头。"
            "若 continuity_context 提供了 morning_plan_anchor，则必须对照它给出执行偏差评价。"
        )
    elif mode == "week_plan":
        instruction = (
            "输出【周计划】。结合长期目标与体成分，给出本周目标、训练配方、每日关卡建议。"
            "week_plan 字段必须给出 7 天可执行安排。"
        )
    elif mode == "weekly_recap":
        instruction = (
            "输出【周复盘】。汇总本周执行一致性、负荷与恢复表现，给下周调整建议。"
            "summary 要包含完成度与下周优先改进点。"
        )
    else:
        instruction = (
            "输出【周报】。summary 必须包含最近7天训练次数、总分钟、类型分布、强度分布、长时耐力日。"
            "week_plan 给下周配方（强度日X天、恢复日Y天、长距离0/1天）。"
        )

    system = Message(
        role="system",
        content=(
            "你是训练与恢复分析助手。只输出 JSON，不要 Markdown，不要额外文本。"
            "JSON 必须包含: summary, readiness, load_gate, today_plan, week_plan, why, cautions。"
            "字段约束：readiness 必须等于给定 readiness_hint，load_gate 必须等于给定 load_gate。"
            "所有输出使用中文。"
        ),
    )
    user = Message(
        role="user",
        content=(
            f"模式: {mode}\n"
            f"任务: {instruction}\n"
            f"用户诉求: {user_input}\n"
            f"today_date: {today_date}\n"
            f"today_json: {json.dumps(today, ensure_ascii=False)}\n"
            f"recovery_json: {json.dumps(recovery, ensure_ascii=False)}\n"
            f"wk7: {json.dumps(wk7, ensure_ascii=False)}\n"
            f"wk28: {json.dumps(wk28, ensure_ascii=False)}\n"
            f"load_stats: {json.dumps(load_stats, ensure_ascii=False)}\n"
            f"load_gate={load_gate}\n"
            f"readiness_hint={readiness_hint}\n"
            f"continuity_context: {json.dumps(continuity_context or {}, ensure_ascii=False)}\n"
            "按以下格式输出 JSON："
            '{"summary":"","readiness":"low|ok|high","load_gate":"ok|no-intensity|limit-intensity|unknown",'
            '"today_plan":[""],"week_plan":[""],"why":[""],"cautions":[""]}'
        ),
    )

    try:
        raw = llm_chat([system, user])
        parsed = _safe_json_loads(raw)
        if not parsed:
            fb = _fallback_report(mode, readiness_hint, load_gate)
            fb["why"] = ["LLM 返回非 JSON，已使用规则兜底。"]
            return fb
        parsed["readiness"] = readiness_hint
        parsed["load_gate"] = load_gate
        for k in ("today_plan", "week_plan", "why", "cautions"):
            if not isinstance(parsed.get(k), list):
                parsed[k] = []
        if not isinstance(parsed.get("summary"), str):
            parsed["summary"] = ""
        return parsed
    except Exception as exc:
        print(f"[health-agent] OpenRouter failed: {exc}", file=sys.stderr)
        fb = _fallback_report(mode, readiness_hint, load_gate)
        fb["why"] = [f"LLM 调用失败，已兜底: {type(exc).__name__}"]
        return fb
