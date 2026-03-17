from __future__ import annotations

import os
import time
from typing import Any
import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen

TOKEN_URL = "https://www.strava.com/oauth/token"
API_BASE = "https://www.strava.com/api/v3"


def _required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing env var: {name}")
    return value


def refresh_access_token_if_needed() -> tuple[str, str, int]:
    client_id = _required_env("STRAVA_CLIENT_ID")
    client_secret = _required_env("STRAVA_CLIENT_SECRET")
    refresh_token = _required_env("STRAVA_REFRESH_TOKEN")
    access_token = os.getenv("STRAVA_ACCESS_TOKEN", "")
    expires_at = int(os.getenv("STRAVA_EXPIRES_AT") or "0")

    if access_token and time.time() < (expires_at - 300):
        return access_token, refresh_token, expires_at

    req = Request(
        TOKEN_URL,
        data=urlencode(
            {
                "client_id": client_id,
                "client_secret": client_secret,
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            }
        ).encode("utf-8"),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["access_token"], data["refresh_token"], data["expires_at"]


def list_activities(access_token: str, after_ts: int, per_page: int = 50, max_pages: int = 10) -> list[dict[str, Any]]:
    all_items: list[dict[str, Any]] = []
    for page in range(1, max_pages + 1):
        qs = urlencode({"per_page": min(per_page, 200), "page": page, "after": int(after_ts)})
        req = Request(
            f"{API_BASE}/athlete/activities?{qs}",
            headers={"Authorization": f"Bearer {access_token}"},
            method="GET",
        )
        with urlopen(req, timeout=30) as resp:
            items = json.loads(resp.read().decode("utf-8"))
        if not items:
            break
        all_items.extend(items)
        if len(items) < per_page:
            break
    return all_items
