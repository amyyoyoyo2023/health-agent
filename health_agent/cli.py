from __future__ import annotations

import argparse
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .continuity import (
    get_daily_context,
    get_or_create_week_state,
    iso_week_key,
    next_week_draft,
    previous_date,
    score_daily_closure,
    stage_for_date,
    update_daily_context,
    update_week_progress,
    week_plan_lines,
    weekly_recap_summary,
)
from .llm_agent import generate_llm_report
from .recovery import load_recovery_for_date, parse_recovery_input_file, prompt_and_save_recovery, upsert_recovery_entries
from .reports import report_to_email_text, save_json_report
from .workouts import activities_on_date, load_workouts_raw, summarize_workouts_for_days, to_history_workouts


DEFAULT_MODE_PATHS = {
    "input": "data/data_today.json",
    "recovery": "data/recovery_log.json",
    "history": "data/history.json",
    "workouts": "data/workouts.json",
    "body_profile": "data/body_profile.json",
    "daily_context": "data/daily_context.json",
    "weekly_state": "data/weekly_state.json",
    "raw_activities": "data/strava_activities_raw.json",
    "sync_state": "data/sync_state.json",
}

DEFAULT_SYNC_PATHS = {
    "raw_out": "data/strava_activities_raw.json",
    "workouts_out": "data/workouts.json",
    "sync_state": "data/sync_state.json",
}

DEFAULT_BUILD_HISTORY_PATHS = {
    "workouts": "data/workouts.json",
    "output": "data/history.json",
}

DEFAULT_RECOVERY_PATHS = {
    "output": "data/recovery_log.json",
}


def _safe_user_id(value: str) -> str:
    clean = "".join(ch for ch in str(value) if ch.isalnum() or ch in {"-", "_"}).strip("._-")
    return clean or "default"


def _user_data_dir(user_id: str) -> Path:
    return Path("data") / "users" / _safe_user_id(user_id)


def _user_reports_dir(user_id: str) -> Path:
    return Path("reports") / "users" / _safe_user_id(user_id)


def _ns_data(path: str, user_id: str) -> str:
    return str(_user_data_dir(user_id) / Path(path).name)


def _default_out(mode: str, date_str: str, user_id: str | None = None) -> Path:
    if user_id:
        return _user_reports_dir(user_id) / f"{date_str}_{mode}.json"
    return Path("reports") / f"{date_str}_{mode}.json"


def _apply_user_namespace(args) -> str | None:
    user_id = getattr(args, "user_id", None)
    if not user_id:
        return None
    user_id = _safe_user_id(user_id)

    for key, default in DEFAULT_MODE_PATHS.items():
        if hasattr(args, key) and getattr(args, key) == default:
            setattr(args, key, _ns_data(default, user_id))

    for key, default in DEFAULT_SYNC_PATHS.items():
        if hasattr(args, key) and getattr(args, key) == default:
            setattr(args, key, _ns_data(default, user_id))

    for key, default in DEFAULT_BUILD_HISTORY_PATHS.items():
        if hasattr(args, key) and getattr(args, key) == default:
            setattr(args, key, _ns_data(default, user_id))

    for key, default in DEFAULT_RECOVERY_PATHS.items():
        if hasattr(args, key) and getattr(args, key) == default:
            setattr(args, key, _ns_data(default, user_id))

    return user_id


def _safe_read_json(path: str | Path):
    p = Path(path)
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _activity_dt(item: dict) -> datetime | None:
    for key in ("start_date_local", "start_date", "date"):
        value = item.get(key)
        if not value:
            continue
        s = str(value)
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except Exception:
            if len(s) >= 10:
                try:
                    dt = datetime.fromisoformat(s[:10]).replace(tzinfo=timezone.utc)
                    return dt
                except Exception:
                    continue
    return None


def _latest_workout_dt(workouts: list[dict]) -> datetime | None:
    dts = [d for d in (_activity_dt(w) for w in workouts) if d is not None]
    return max(dts) if dts else None


def _workout_key(item: dict) -> str:
    wid = item.get("id")
    if wid is not None:
        return f"id:{wid}"
    return "|".join(
        [
            str(item.get("start_date_local") or item.get("start_date") or item.get("date") or ""),
            str(item.get("type") or item.get("sport_type") or ""),
            str(item.get("name") or ""),
            str(item.get("moving_time") or item.get("moving_time_sec") or item.get("duration_min") or ""),
        ]
    )


def _merge_workouts(existing: list[dict], incoming: list[dict]) -> list[dict]:
    merged: dict[str, dict] = {}
    for item in existing + incoming:
        if not isinstance(item, dict):
            continue
        merged[_workout_key(item)] = item
    result = list(merged.values())
    result.sort(key=lambda x: str(x.get("start_date_local") or x.get("start_date") or x.get("date") or ""))
    return result


def _maybe_auto_sync_strava(args, today_date: str) -> None:
    if not getattr(args, "auto_sync_strava", True):
        return
    require_fresh = getattr(args, "require_fresh_workouts", True)
    max_data_lag_hours = int(getattr(args, "max_data_lag_hours", 2))
    workouts_path = Path(args.workouts)
    existing = load_workouts_raw(workouts_path) if workouts_path.exists() else []
    latest = _latest_workout_dt(existing)
    now_utc = datetime.now(timezone.utc)
    if latest:
        lag_hours = max(0.0, (now_utc - latest).total_seconds() / 3600.0)
    else:
        lag_hours = 9999.0

    # If we synced recently, data is considered fresh even if user has no new activity.
    state_path = Path(getattr(args, "sync_state", "data/sync_state.json"))
    state = _safe_read_json(state_path) if state_path.exists() else {}
    last_sync_at = (state or {}).get("last_sync_at")
    if last_sync_at:
        try:
            sync_dt = datetime.fromisoformat(last_sync_at)
            if sync_dt.tzinfo is None:
                sync_dt = sync_dt.replace(tzinfo=timezone.utc)
            sync_lag_hours = max(0.0, (now_utc - sync_dt.astimezone(timezone.utc)).total_seconds() / 3600.0)
            if sync_lag_hours <= max_data_lag_hours:
                print(
                    f"auto-sync: recently synced (sync_lag_hours={sync_lag_hours:.1f}, latest_activity_lag_hours={lag_hours:.1f})"
                )
                return
        except Exception:
            pass

    missing_env = [
        name
        for name in ("STRAVA_CLIENT_ID", "STRAVA_CLIENT_SECRET", "STRAVA_REFRESH_TOKEN")
        if not os.getenv(name)
    ]
    if missing_env:
        msg = f"auto-sync: skipped (missing env: {', '.join(missing_env)})"
        print(msg)
        if require_fresh:
            raise RuntimeError(msg)
        return

    gap_hours = int(max(0.0, lag_hours))
    lookback_hours = max(12, min(24 * 14, gap_hours + 24))
    after_dt = (latest - timedelta(hours=lookback_hours)) if latest else (now_utc - timedelta(days=30))
    after_ts = int(after_dt.timestamp())

    try:
        from .connectors.strava import list_activities, refresh_access_token_if_needed

        access_token, _, _ = refresh_access_token_if_needed()
        max_pages = max(10, min(120, max(1, gap_hours // 6) * 4))
        incoming = list_activities(access_token=access_token, after_ts=after_ts, per_page=200, max_pages=max_pages)
        merged = _merge_workouts(existing, incoming)

        workouts_path.parent.mkdir(parents=True, exist_ok=True)
        workouts_path.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")

        raw_path = Path(getattr(args, "raw_activities", "data/strava_activities_raw.json"))
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_text(json.dumps(incoming, ensure_ascii=False, indent=2), encoding="utf-8")

        if getattr(args, "history", None):
            history_obj = to_history_workouts(merged)
            history_path = Path(args.history)
            history_path.parent.mkdir(parents=True, exist_ok=True)
            history_path.write_text(json.dumps(history_obj, ensure_ascii=False, indent=2), encoding="utf-8")

        state_path = Path(getattr(args, "sync_state", "data/sync_state.json"))
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(
            json.dumps(
                {
                    "last_sync_at": datetime.now().isoformat(timespec="seconds"),
                    "sync_after_utc": after_dt.isoformat(),
                    "fetched_count": len(incoming),
                    "workouts_total": len(merged),
                    "latest_activity_utc": (_latest_workout_dt(merged) or now_utc).isoformat(),
                    "max_data_lag_hours": max_data_lag_hours,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        new_latest = _latest_workout_dt(merged)
        new_lag = (now_utc - new_latest).total_seconds() / 3600.0 if new_latest else 9999.0
        print(
            f"auto-sync: pulled={len(incoming)} merged={len(merged)} "
            f"latest_utc={new_latest.isoformat() if new_latest else 'N/A'} "
            f"(lag_hours={new_lag:.1f} lookback_hours={lookback_hours} max_pages={max_pages})"
        )
        # Successful sync means "latest known data has been fetched now".
        if require_fresh:
            print(f"auto-sync: freshness confirmed by sync timestamp (activity_lag_hours={new_lag:.1f})")
    except Exception as exc:
        msg = f"auto-sync: skipped ({type(exc).__name__}: {exc})"
        print(msg)
        if require_fresh:
            raise RuntimeError(msg)


def _build_continuity_context(mode: str, args, today_date: str, today: dict, workouts: list[dict]) -> tuple[dict, dict]:
    body_profile = _safe_read_json(getattr(args, "body_profile", "data/body_profile.json"))
    long_goal = (body_profile.get("long_term_goal") or body_profile.get("training_goal") or "general_health")
    wk7 = summarize_workouts_for_days(workouts, today_date=today_date, days=7)
    week_state = get_or_create_week_state(
        weekly_state_path=args.weekly_state,
        today_date=today_date,
        long_term_goal=str(long_goal),
        body_profile=body_profile if isinstance(body_profile, dict) else {},
        wk7_summary=wk7,
    )
    today_stage = stage_for_date(week_state, today_date)
    yesterday = previous_date(today_date)
    y_ctx = get_daily_context(args.daily_context, yesterday)

    continuity_context = {
        "week_key": week_state.get("week_key") or iso_week_key(today_date),
        "theme": week_state.get("theme"),
        "targets": week_state.get("targets"),
        "today_stage": today_stage,
        "yesterday_closure": (y_ctx.get("closure") or {}).get("status"),
        "yesterday_adjustment": (y_ctx.get("closure") or {}).get("tomorrow_adjustment"),
    }

    if mode == "evening":
        m_ctx = get_daily_context(args.daily_context, today_date)
        continuity_context["morning_plan_anchor"] = m_ctx.get("morning_plan_anchor")
    return continuity_context, week_state


def _run_mode(mode: str, args) -> int:
    user_id = _apply_user_namespace(args)
    today = _safe_read_json(args.input)
    if not isinstance(today, dict):
        today = {}

    snapshot = today.get("daily_snapshot") or {}
    today_date = snapshot.get("date") or time.strftime("%Y-%m-%d")
    _maybe_auto_sync_strava(args, today_date=today_date)
    recovery = load_recovery_for_date(args.recovery, today_date) if args.recovery else {}
    history = _safe_read_json(args.history) if args.history else {}
    workouts = load_workouts_raw(args.workouts) if args.workouts and Path(args.workouts).exists() else []
    continuity_context, week_state = _build_continuity_context(mode, args, today_date, today, workouts)

    prompt = args.prompt
    if mode == "morning" and continuity_context.get("yesterday_closure") == "deviated":
        prompt += "。昨日执行偏离计划，今天请优先降载恢复。"
    if mode == "evening" and continuity_context.get("morning_plan_anchor"):
        prompt += f"。请对照晨报计划锚点：{continuity_context.get('morning_plan_anchor')} 做一致性评估。"

    report = generate_llm_report(
        mode=mode,
        user_input=prompt,
        today=today,
        recovery=recovery if isinstance(recovery, dict) else {},
        history=history if isinstance(history, dict) else {},
        workouts=workouts,
        today_date=today_date,
        continuity_context=continuity_context,
    )

    if mode == "morning":
        yesterday_status = continuity_context.get("yesterday_closure")
        yesterday_adj = continuity_context.get("yesterday_adjustment")
        if yesterday_status:
            followup = (
                f"连续性跟踪：昨晚闭环状态={yesterday_status}。"
                + (f" 今日执行策略：{yesterday_adj}" if yesterday_adj else "")
            )
            report["continuity"] = {
                "yesterday_closure": yesterday_status,
                "today_strategy": yesterday_adj or "按恢复指标常规推进",
                "today_stage": continuity_context.get("today_stage"),
            }
            report.setdefault("why", []).append(followup)
        if continuity_context.get("yesterday_closure") == "deviated":
            report.setdefault("cautions", []).append("昨晚执行偏离计划：今天按降载方案执行，不加码。")
            report.setdefault("why", []).append("连续性策略：先恢复再推进，避免累积疲劳。")
        plan_anchor = " | ".join([(report.get("today_plan") or [""])[0], (report.get("summary") or "")[:80]]).strip(" |")
        update_daily_context(
            args.daily_context,
            today_date,
            {
                "morning_plan_anchor": plan_anchor,
                "morning_plan": report.get("today_plan") or [],
                "morning_summary": report.get("summary") or "",
                "morning_report_file": str(args.output or _default_out(mode, today_date, user_id=user_id)),
            },
        )

    if mode == "evening":
        morning_ctx = get_daily_context(args.daily_context, today_date)
        morning_plan_for_closure = {
            "summary": morning_ctx.get("morning_summary") or "",
            "today_plan": morning_ctx.get("morning_plan") or [morning_ctx.get("morning_plan_anchor", "")],
        }
        closure = score_daily_closure(
            morning_report=morning_plan_for_closure,
            raw_workouts=workouts,
            date_str=today_date,
        )
        report["closure"] = {
            "score": closure.score,
            "status": closure.status,
            "note": closure.note,
            "tomorrow_adjustment": closure.tomorrow_adjustment,
            "planned_intensity": closure.planned_intensity,
            "actual_intensity": closure.actual_intensity,
            "sport_alignment": closure.sport_alignment,
        }
        report["deviation_analysis"] = {
            "deviation_point": (
                "实际强度高于计划"
                if closure.status == "deviated" and closure.actual_intensity in {"high", "mid"}
                else "基本符合计划"
            ),
            "risk": (
                "过载风险上升，可能影响次日恢复"
                if closure.status == "deviated"
                else "风险可控，维持当前节奏"
            ),
            "next_day_action": closure.tomorrow_adjustment,
        }
        report.setdefault("why", []).append(
            f"闭环评分: {closure.score} ({closure.status})，计划强度={closure.planned_intensity}，实际强度={closure.actual_intensity}"
        )
        report.setdefault("why", []).append(f"项目一致性: {closure.sport_alignment}")
        report.setdefault("cautions", []).append(f"次日调整建议: {closure.tomorrow_adjustment}")
        update_daily_context(
            args.daily_context,
            today_date,
            {
                "evening_report_file": str(args.output or _default_out(mode, today_date, user_id=user_id)),
                "closure": {
                    "score": closure.score,
                    "status": closure.status,
                    "note": closure.note,
                    "tomorrow_adjustment": closure.tomorrow_adjustment,
                    "planned_intensity": closure.planned_intensity,
                    "actual_intensity": closure.actual_intensity,
                    "sport_alignment": closure.sport_alignment,
                },
                "actual_activities": activities_on_date(workouts, today_date),
            },
        )
        update_week_progress(args.weekly_state, today_date, closure)

    if mode == "week_plan":
        report["week_plan"] = week_plan_lines(week_state)
        report.setdefault("why", []).append(f"本周主题: {week_state.get('theme')}")
        report.setdefault("why", []).append(f"周目标: {json.dumps(week_state.get('targets'), ensure_ascii=False)}")

    if mode == "weekly_recap":
        recap = weekly_recap_summary(week_state)
        report["recap_metrics"] = recap
        draft = next_week_draft(week_state, recap)
        report["next_week_draft"] = draft
        report.setdefault("summary", "")
        report["summary"] = (
            report["summary"]
            + f" 本周完成度 {recap['completion_rate']}%，闭环均分 {recap['avg_score']}，偏离天数 {recap['deviated_days']}。"
        ).strip()
        report.setdefault("why", []).append(f"周积分: {week_state.get('total_points', 0)}")
        report.setdefault("week_plan", []).append(
            f"下周草案：总量 {draft['weekly_minutes_target']} 分钟，强度日 {draft['intensity_days_target']} 天。"
        )

    out = save_json_report(args.output or _default_out(mode, today_date, user_id=user_id), report)
    print(f"{mode} report generated: {out}")
    return 0


def cmd_morning(args) -> int:
    return _run_mode("morning", args)


def cmd_evening(args) -> int:
    return _run_mode("evening", args)


def cmd_weekly(args) -> int:
    return _run_mode("weekly", args)


def cmd_week_plan(args) -> int:
    return _run_mode("week_plan", args)


def cmd_weekly_recap(args) -> int:
    return _run_mode("weekly_recap", args)


def cmd_sync_strava(args) -> int:
    _apply_user_namespace(args)
    from .connectors.strava import list_activities, refresh_access_token_if_needed

    def _mask(secret: str | None) -> str:
        if not secret:
            return "N/A"
        s = str(secret)
        if len(s) <= 8:
            return "*" * len(s)
        return f"{s[:4]}...{s[-4:]}"

    after_ts = int(time.time()) - int(args.days) * 24 * 3600
    access_token, new_refresh_token, new_expires_at = refresh_access_token_if_needed()
    activities = list_activities(
        access_token=access_token,
        after_ts=after_ts,
        per_page=args.per_page,
        max_pages=args.max_pages,
    )

    raw_path = Path(args.raw_out)
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw_path.write_text(json.dumps(activities, ensure_ascii=False, indent=2), encoding="utf-8")

    workouts_path = Path(args.workouts_out)
    workouts_path.parent.mkdir(parents=True, exist_ok=True)
    existing = load_workouts_raw(workouts_path) if workouts_path.exists() else []
    merged = _merge_workouts(existing, activities) if args.merge else activities
    workouts_path.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")

    state_path = Path(args.sync_state)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    now_utc = datetime.now(timezone.utc)
    latest = _latest_workout_dt(merged)
    state_path.write_text(
        json.dumps(
            {
                "last_sync_at": now_utc.isoformat(timespec="seconds"),
                "sync_after_utc": datetime.fromtimestamp(after_ts, tz=timezone.utc).isoformat(),
                "fetched_count": len(activities),
                "workouts_total": len(merged),
                "latest_activity_utc": (latest or now_utc).isoformat(),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print(f"downloaded activities: {len(activities)}")
    print(f"saved raw -> {raw_path}")
    if args.merge:
        print(f"saved workouts -> {workouts_path} (merged total={len(merged)})")
    else:
        print(f"saved workouts -> {workouts_path} (overwrite total={len(merged)})")
    print(f"saved sync state -> {state_path}")
    print(f"new_refresh_token(masked): {_mask(new_refresh_token)}")
    print(f"new_expires_at: {new_expires_at}")
    return 0


def cmd_strava_reauth(args) -> int:
    from .connectors.strava_oauth_local import run_local_oauth

    def _mask(secret: str | None) -> str:
        if not secret:
            return "N/A"
        s = str(secret)
        if len(s) <= 8:
            return "*" * len(s)
        return f"{s[:4]}...{s[-4:]}"

    data = run_local_oauth()
    print("\n=== Strava reauth completed ===")
    print("Update STRAVA_* values in your local secrets file.")
    print(f"STRAVA_ACCESS_TOKEN: {_mask(data.get('access_token'))}")
    print(f"STRAVA_REFRESH_TOKEN: {_mask(data.get('refresh_token'))}")
    print(f"STRAVA_EXPIRES_AT: {data.get('expires_at')}")
    print("Full tokens are intentionally not printed for safety.")
    print("=== End ===")
    return 0


def cmd_build_history(args) -> int:
    _apply_user_namespace(args)
    raw_workouts = load_workouts_raw(args.workouts)
    history = to_history_workouts(raw_workouts)
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"history generated: {out} (workouts={len(history.get('workouts', []))})")
    return 0


def cmd_capture_recovery(args) -> int:
    _apply_user_namespace(args)
    out = prompt_and_save_recovery(args.output)
    print(f"recovery saved: {out}")
    return 0


def cmd_upsert_recovery(args) -> int:
    _apply_user_namespace(args)
    entries = parse_recovery_input_file(args.input)
    if not entries:
        print("no valid recovery entries found")
        return 1
    out = upsert_recovery_entries(args.output, entries)
    print(f"recovery upserted: {out} (entries={len(entries)})")
    return 0


def _guess_mode_from_report(path: Path) -> str:
    name = path.name.lower()
    if "_morning" in name:
        return "morning"
    if "_evening" in name:
        return "evening"
    if "_week_plan" in name:
        return "week_plan"
    if "_weekly_recap" in name:
        return "weekly_recap"
    if "_weekly" in name:
        return "weekly"
    return "report"


def cmd_send_email(args) -> int:
    from .delivery.gmail import send_email

    report_path = Path(args.report)
    raw = report_path.read_text(encoding="utf-8")
    mode = args.mode or _guess_mode_from_report(report_path)

    body = raw
    if report_path.suffix.lower() == ".json":
        parsed = _safe_read_json(report_path)
        if isinstance(parsed, dict):
            body = report_to_email_text(mode, parsed)

    html_body = None
    inline_images = args.image or []
    if inline_images:
        img_html = "".join(
            [f'<p><img src="cid:inline_{i}" style="max-width:100%;height:auto;" /></p>' for i, _ in enumerate(inline_images)]
        )
        body_html = body.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>")
        html_body = f"<html><body><div>{body_html}</div>{img_html}</body></html>"

    resp = send_email(
        to_addr=args.to,
        subject=args.subject,
        body=body,
        html_body=html_body,
        inline_images=inline_images,
    )
    print(f"email sent: {resp.get('id', 'unknown-id')}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Health agent CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    def add_common_mode_args(p):
        p.add_argument("--user-id", help="User namespace for isolated data/reports paths")
        p.add_argument("--input", default="data/data_today.json", help="Path to daily input json")
        p.add_argument("--recovery", default="data/recovery_log.json", help="Path to recovery log json")
        p.add_argument("--history", default="data/history.json", help="Path to history json")
        p.add_argument("--workouts", default="data/workouts.json", help="Path to workouts json")
        p.add_argument("--body-profile", default="data/body_profile.json", help="Path to body profile json")
        p.add_argument("--daily-context", default="data/daily_context.json", help="Path to daily continuity context")
        p.add_argument("--weekly-state", default="data/weekly_state.json", help="Path to weekly continuity state")
        p.add_argument("--raw-activities", default="data/strava_activities_raw.json", help="Path to raw activities json")
        p.add_argument("--sync-state", default="data/sync_state.json", help="Path to auto-sync state json")
        p.add_argument("--auto-sync-strava", dest="auto_sync_strava", action="store_true", default=True, help="Auto refresh workouts from Strava before report generation")
        p.add_argument("--no-auto-sync-strava", dest="auto_sync_strava", action="store_false", help="Disable Strava auto refresh")
        p.add_argument("--max-data-lag-hours", type=int, default=2, help="Max allowed staleness for latest workout data (hours)")
        p.add_argument("--require-fresh-workouts", dest="require_fresh_workouts", action="store_true", default=True, help="Fail if fresh Strava sync cannot be confirmed")
        p.add_argument("--allow-stale-workouts", dest="require_fresh_workouts", action="store_false", help="Allow report generation with stale workouts")
        p.add_argument(
            "--prompt",
            default="根据今天的健康与训练负荷数据，生成对应模式的报告",
            help="User intent prompt for the agent",
        )
        p.add_argument("--output", help="Output report path (.json recommended)")

    morning = sub.add_parser("morning", help="Generate morning report (JSON, LLM)")
    add_common_mode_args(morning)
    morning.set_defaults(func=cmd_morning)

    evening = sub.add_parser("evening", help="Generate evening report (JSON, LLM)")
    add_common_mode_args(evening)
    evening.set_defaults(func=cmd_evening)

    weekly = sub.add_parser("weekly", help="Generate weekly report (JSON, LLM)")
    add_common_mode_args(weekly)
    weekly.set_defaults(func=cmd_weekly)

    week_plan = sub.add_parser("week-plan", help="Generate weekly plan at week start (JSON, LLM)")
    add_common_mode_args(week_plan)
    week_plan.set_defaults(func=cmd_week_plan)

    weekly_recap = sub.add_parser("weekly-recap", help="Generate weekly recap at week end (JSON, LLM)")
    add_common_mode_args(weekly_recap)
    weekly_recap.set_defaults(func=cmd_weekly_recap)

    sync_strava = sub.add_parser("sync-strava", help="Sync activities from Strava API")
    sync_strava.add_argument("--user-id", help="User namespace for isolated data paths")
    sync_strava.add_argument("--days", type=int, default=60, help="How many recent days to fetch")
    sync_strava.add_argument("--per-page", type=int, default=50, help="Strava pagination page size")
    sync_strava.add_argument("--max-pages", type=int, default=10, help="Maximum pages to fetch")
    sync_strava.add_argument("--raw-out", default="data/strava_activities_raw.json", help="Path to raw activities output")
    sync_strava.add_argument("--workouts-out", default="data/workouts.json", help="Path to workouts output")
    sync_strava.add_argument("--sync-state", default="data/sync_state.json", help="Path to sync state json")
    sync_strava.add_argument("--merge", dest="merge", action="store_true", default=True, help="Merge with existing workouts (default)")
    sync_strava.add_argument("--no-merge", dest="merge", action="store_false", help="Overwrite workouts with fetched activities")
    sync_strava.set_defaults(func=cmd_sync_strava)

    reauth = sub.add_parser("strava-reauth", help="Re-authorize Strava and print new refresh token")
    reauth.set_defaults(func=cmd_strava_reauth)

    build_history = sub.add_parser("build-history", help="Build history.json from workouts.json")
    build_history.add_argument("--user-id", help="User namespace for isolated data paths")
    build_history.add_argument("--workouts", default="data/workouts.json", help="Path to workouts json")
    build_history.add_argument("--output", default="data/history.json", help="Path to history json")
    build_history.set_defaults(func=cmd_build_history)

    capture_recovery = sub.add_parser("capture-recovery", help="Interactively input recovery metrics")
    capture_recovery.add_argument("--user-id", help="User namespace for isolated data paths")
    capture_recovery.add_argument("--output", default="data/recovery_log.json", help="Path to output recovery log json")
    capture_recovery.set_defaults(func=cmd_capture_recovery)

    upsert_recovery = sub.add_parser("upsert-recovery", help="Upsert recovery entries from file into recovery log")
    upsert_recovery.add_argument("--user-id", help="User namespace for isolated data paths")
    upsert_recovery.add_argument("--input", required=True, help="Path to input json (object/list/jsonl)")
    upsert_recovery.add_argument("--output", default="data/recovery_log.json", help="Path to output recovery log json")
    upsert_recovery.set_defaults(func=cmd_upsert_recovery)

    send = sub.add_parser("send-email", help="Send report file via Gmail API")
    send.add_argument("--report", required=True, help="Path to report json/text file")
    send.add_argument("--to", required=True, help="Receiver email address")
    send.add_argument("--subject", default="health-agent report", help="Email subject")
    send.add_argument("--mode", help="Optional mode override: morning/evening/weekly")
    send.add_argument("--image", action="append", help="Inline image path (can be used multiple times)")
    send.set_defaults(func=cmd_send_email)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
