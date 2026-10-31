"""SMTP settings for scripts that run outside Flask (cron jobs).

The admin panel stores the Brevo login/key in ``system_configs`` of
``data/marketing_dashboard.db``; Flask code reads them through SQLAlchemy, but cron
scripts have no app context and used to read only ``BREVO_SMTP_USER``/``PASSWORD`` from
the environment — empty under cron, so every login failed with 535. This reads the same
table directly (read-only), with the environment as a fallback, matching
``dashboard.admin_api._resolve_smtp_settings``.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "marketing_dashboard.db"
KEYS = ("BREVO_SMTP_HOST", "BREVO_SMTP_PORT", "BREVO_SMTP_LOGIN", "BREVO_SMTP_KEY",
        "FROM_EMAIL", "FROM_NAME")


def _db_values(db_path: Path = DB_PATH) -> dict:
    if not db_path.is_file():
        return {}
    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5)
        try:
            rows = con.execute(
                f"SELECT key, value FROM system_configs WHERE key IN ({','.join('?' * len(KEYS))})",
                KEYS).fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return {}
    return {k: (v or "") for k, v in rows}


def resolve_smtp(db_path: Path = DB_PATH) -> dict:
    cfg = _db_values(db_path)
    env = os.getenv
    username = cfg.get("BREVO_SMTP_LOGIN") or env("BREVO_SMTP_LOGIN") or env("BREVO_SMTP_USER") or ""
    port_raw = cfg.get("BREVO_SMTP_PORT") or env("BREVO_SMTP_PORT") or "587"
    return {
        "smtp_server": cfg.get("BREVO_SMTP_HOST") or env("BREVO_SMTP_HOST") or "smtp-relay.brevo.com",
        "smtp_port": int(port_raw) if str(port_raw).isdigit() else 587,
        "username": username,
        "password": cfg.get("BREVO_SMTP_KEY") or env("BREVO_SMTP_KEY") or env("BREVO_SMTP_PASSWORD") or "",
        "from_email": cfg.get("FROM_EMAIL") or env("FROM_EMAIL") or "team@buildly.io",
    }
