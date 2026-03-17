from __future__ import annotations

import json
import os
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse
from urllib.request import Request, urlopen
from urllib.parse import urlencode

AUTH_URL = "https://www.strava.com/oauth/authorize"
TOKEN_URL = "https://www.strava.com/oauth/token"


def _required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing env var: {name}")
    return value


def run_local_oauth() -> dict:
    client_id = _required_env("STRAVA_CLIENT_ID")
    client_secret = _required_env("STRAVA_CLIENT_SECRET")
    redirect_uri = os.getenv("STRAVA_REDIRECT_URI", "http://localhost:8080/callback")

    auth_url = (
        f"{AUTH_URL}?client_id={client_id}"
        f"&redirect_uri={redirect_uri}"
        f"&response_type=code"
        f"&scope=activity:read_all"
        f"&approval_prompt=force"
    )

    print("Open this URL to authorize Strava:")
    print(auth_url)
    try:
        webbrowser.open(auth_url)
    except Exception:
        pass

    class Handler(BaseHTTPRequestHandler):
        token_payload = {}

        def do_GET(self):
            parsed = urlparse(self.path)
            if parsed.path != "/callback":
                self.send_response(404)
                self.end_headers()
                return

            code = (parse_qs(parsed.query).get("code") or [None])[0]
            if not code:
                self.send_response(400)
                self.end_headers()
                self.wfile.write(b"Missing code in callback")
                return

            req = Request(
                TOKEN_URL,
                data=urlencode(
                    {
                        "client_id": client_id,
                        "client_secret": client_secret,
                        "code": code,
                        "grant_type": "authorization_code",
                    }
                ).encode("utf-8"),
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                method="POST",
            )
            with urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            Handler.token_payload = {
                "access_token": data.get("access_token"),
                "refresh_token": data.get("refresh_token"),
                "expires_at": data.get("expires_at"),
                "scope": data.get("scope"),
                "athlete_id": (data.get("athlete") or {}).get("id"),
            }

            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(json.dumps(Handler.token_payload, ensure_ascii=False, indent=2).encode("utf-8"))

    server = HTTPServer(("localhost", 8080), Handler)
    print("Listening on http://localhost:8080 ...")
    server.handle_request()
    return Handler.token_payload
