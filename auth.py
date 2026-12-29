"""Lösenordsskydd för den publika Streamlit-appen."""

from __future__ import annotations

import hashlib
import hmac
import os
import time
from typing import Any

MAX_FAILED_ATTEMPTS = 5
LOCKOUT_SECONDS = 25


def _read_streamlit_secrets() -> dict[str, Any]:
    try:
        import streamlit as st

        return {key: st.secrets[key] for key in st.secrets}
    except Exception:
        return {}


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes", "on", "ja"}


def load_auth_config(overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    secrets = _read_streamlit_secrets()
    config = {
        "APP_PASSWORD": os.environ.get("APP_PASSWORD", ""),
        "DEV_NO_PASSWORD": os.environ.get("DEV_NO_PASSWORD", ""),
    }
    if secrets.get("APP_PASSWORD") not in (None, ""):
        config["APP_PASSWORD"] = secrets.get("APP_PASSWORD")
    if "DEV_NO_PASSWORD" in secrets:
        config["DEV_NO_PASSWORD"] = secrets.get("DEV_NO_PASSWORD")
    if overrides:
        for key, value in overrides.items():
            if value is not None:
                config[key] = value
    config["APP_PASSWORD"] = str(config.get("APP_PASSWORD") or "")
    config["DEV_NO_PASSWORD"] = _as_bool(config.get("DEV_NO_PASSWORD"))
    return config


def password_is_configured(config: dict[str, Any] | None = None) -> bool:
    cfg = config or load_auth_config()
    return bool(str(cfg.get("APP_PASSWORD") or "").strip())


def local_password_opt_out(config: dict[str, Any] | None = None) -> bool:
    """Tillåt appen utan lösenord bara när DEV_NO_PASSWORD är uttryckligen satt."""
    cfg = config or load_auth_config()
    return bool(cfg.get("DEV_NO_PASSWORD")) and not password_is_configured(cfg)


def passwords_match(entered: str, expected: str) -> bool:
    entered_digest = hashlib.sha256(str(entered).encode("utf-8")).digest()
    expected_digest = hashlib.sha256(str(expected).encode("utf-8")).digest()
    return hmac.compare_digest(entered_digest, expected_digest)


def lockout_remaining(failed_attempts: int, locked_until: float, now: float | None = None) -> int:
    current = time.time() if now is None else now
    if failed_attempts < MAX_FAILED_ATTEMPTS:
        return 0
    remaining = int(max(0, locked_until - current))
    return remaining


def register_failure(failed_attempts: int, now: float | None = None) -> tuple[int, float]:
    current = time.time() if now is None else now
    attempts = failed_attempts + 1
    locked_until = current + LOCKOUT_SECONDS if attempts >= MAX_FAILED_ATTEMPTS else 0.0
    return attempts, locked_until
