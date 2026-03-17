from __future__ import annotations

import base64
import json
import os
from email.mime.application import MIMEApplication
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

TOKEN_URL = "https://oauth2.googleapis.com/token"
SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"


def _required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing env var: {name}")
    return value


def get_access_token() -> str:
    req = Request(
        TOKEN_URL,
        data=urlencode(
            {
                "client_id": _required_env("GMAIL_CLIENT_ID"),
                "client_secret": _required_env("GMAIL_CLIENT_SECRET"),
                "refresh_token": _required_env("GMAIL_REFRESH_TOKEN"),
                "grant_type": "refresh_token",
            }
        ).encode("utf-8"),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["access_token"]


def send_email(
    to_addr: str,
    subject: str,
    body: str,
    html_body: str | None = None,
    inline_images: list[str] | None = None,
    attachments: list[str] | None = None,
) -> dict:
    token = get_access_token()
    inline_images = inline_images or []
    attachments = attachments or []

    # mixed
    msg = MIMEMultipart("mixed")
    msg["To"] = (to_addr or "").strip()
    msg["From"] = "me"
    msg["Subject"] = subject

    # alternative (plain + html)
    alt = MIMEMultipart("alternative")
    alt.attach(MIMEText(body or "", "plain", "utf-8"))

    html = html_body
    if html is None and inline_images:
        imgs = "".join(
            [f'<p><img src="cid:inline_{i}" style="max-width:100%;height:auto;" /></p>' for i, _ in enumerate(inline_images)]
        )
        html = f"<html><body><pre>{(body or '').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')}</pre>{imgs}</body></html>"
    if html is not None:
        alt.attach(MIMEText(html, "html", "utf-8"))

    msg.attach(alt)

    for i, path in enumerate(inline_images):
        p = Path(path)
        data = p.read_bytes()
        part = MIMEImage(data)
        part.add_header("Content-ID", f"<inline_{i}>")
        part.add_header("Content-Disposition", "inline", filename=p.name)
        msg.attach(part)

    for path in attachments:
        p = Path(path)
        data = p.read_bytes()
        part = MIMEApplication(data, Name=p.name)
        part.add_header("Content-Disposition", "attachment", filename=p.name)
        msg.attach(part)

    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("utf-8")

    req = Request(
        SEND_URL,
        data=json.dumps({"raw": raw}).encode("utf-8"),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data
