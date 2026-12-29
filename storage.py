"""Lagring av utgifter lokalt eller i ett separat privat GitHub-repo."""

from __future__ import annotations

import base64
import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable

import requests

from logic import empty_data, normalize_data

DEFAULT_LOCAL_DATA_PATH = Path("data/expenses.json")
DEFAULT_GITHUB_DATA_PATH = "expenses.json"
DEFAULT_BRANCH = "main"
GITHUB_API = os.environ.get("GITHUB_API", "https://api.github.com")
MAX_RETRIES = 5
REQUEST_TIMEOUT = 20
_WRITE_LOCK = threading.Lock()


class StorageError(Exception):
    """Fel vid läsning eller skrivning av utgiftsdata."""


def _read_streamlit_secrets() -> dict[str, Any]:
    try:
        import streamlit as st

        secrets = st.secrets
        return {key: secrets[key] for key in secrets}
    except Exception:
        return {}


def load_config(overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """Hämta lagringskonfiguration från argument, miljövariabler eller st.secrets."""
    config: dict[str, Any] = {
        "GITHUB_TOKEN": os.environ.get("GITHUB_TOKEN", ""),
        "GITHUB_REPO": os.environ.get("GITHUB_REPO", ""),
        "GITHUB_BRANCH": os.environ.get("GITHUB_BRANCH", DEFAULT_BRANCH),
        "GITHUB_DATA_PATH": os.environ.get("GITHUB_DATA_PATH", DEFAULT_GITHUB_DATA_PATH),
        "DATA_PATH": os.environ.get("DATA_PATH", str(DEFAULT_LOCAL_DATA_PATH)),
    }
    secrets = _read_streamlit_secrets()
    for key in ("GITHUB_TOKEN", "GITHUB_REPO", "GITHUB_BRANCH", "GITHUB_DATA_PATH"):
        if secrets.get(key):
            config[key] = secrets.get(key)
    if overrides:
        for key, value in overrides.items():
            if value is not None:
                config[key] = value
    config["GITHUB_TOKEN"] = str(config.get("GITHUB_TOKEN") or "").strip()
    config["GITHUB_REPO"] = str(config.get("GITHUB_REPO") or "").strip()
    config["GITHUB_BRANCH"] = str(config.get("GITHUB_BRANCH") or DEFAULT_BRANCH).strip() or DEFAULT_BRANCH
    github_path = str(config.get("GITHUB_DATA_PATH") or DEFAULT_GITHUB_DATA_PATH).strip()
    config["GITHUB_DATA_PATH"] = github_path.lstrip("/") or DEFAULT_GITHUB_DATA_PATH
    config["DATA_PATH"] = str(config.get("DATA_PATH") or DEFAULT_LOCAL_DATA_PATH)
    return config


def github_enabled(config: dict[str, Any] | None = None) -> bool:
    cfg = config or load_config()
    return bool(cfg.get("GITHUB_TOKEN") and cfg.get("GITHUB_REPO"))


def persistence_status(config: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = config or load_config()
    if github_enabled(cfg):
        repo = cfg["GITHUB_REPO"]
        branch = cfg["GITHUB_BRANCH"]
        path = cfg["GITHUB_DATA_PATH"]
        return {
            "mode": "github",
            "active": True,
            "label": "GitHub-lagring aktiv",
            "detail": f"Utgifterna sparas i det privata repot {repo} ({branch}/{path}).",
        }
    return {
        "mode": "local",
        "active": False,
        "label": "Lokal lagring",
        "detail": (
            "GitHub-hemligheter saknas, så data sparas bara lokalt i data/expenses.json. "
            "På Streamlit Community Cloud försvinner lokal data när appen somnar."
        ),
    }


def _headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "utgiftskollen-bogfors-ekonomi",
    }


def _contents_url(repo: str, path: str) -> str:
    return f"{GITHUB_API}/repos/{repo}/contents/{path.lstrip('/')}"


def _github_path(cfg: dict[str, Any]) -> str:
    return str(cfg.get("GITHUB_DATA_PATH") or DEFAULT_GITHUB_DATA_PATH)


def _decode_github_content(payload: dict[str, Any]) -> dict[str, Any]:
    encoding = payload.get("encoding")
    content = payload.get("content") or ""
    if encoding == "base64":
        raw = base64.b64decode(content).decode("utf-8")
    else:
        raw = content
    if not raw.strip():
        return empty_data()
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise StorageError("Kunde inte tolka utgiftsfilen från GitHub.") from exc
    return normalize_data(parsed)


def _encode_content(data: dict[str, Any]) -> str:
    text = json.dumps(normalize_data(data), ensure_ascii=False, indent=2) + "\n"
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def _local_path(config: dict[str, Any]) -> Path:
    return Path(config.get("DATA_PATH") or DEFAULT_LOCAL_DATA_PATH)


def read_local(config: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = config or load_config()
    path = _local_path(cfg)
    if not path.exists():
        data = empty_data()
        write_local(data, cfg)
        return data
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise StorageError(f"Kunde inte läsa {path}.") from exc
    return normalize_data(parsed)


def write_local(data: dict[str, Any], config: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = config or load_config()
    path = _local_path(cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = normalize_data(data)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(normalized, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp_path.replace(path)
    return normalized


def _github_get_file(cfg: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    url = _contents_url(cfg["GITHUB_REPO"], _github_path(cfg))
    response = requests.get(
        url,
        headers=_headers(cfg["GITHUB_TOKEN"]),
        params={"ref": cfg["GITHUB_BRANCH"]},
        timeout=REQUEST_TIMEOUT,
    )
    if response.status_code == 404:
        return None, None
    if response.status_code >= 400:
        raise StorageError(
            f"Kunde inte läsa från GitHub ({response.status_code}): {response.text[:300]}"
        )
    payload = response.json()
    if isinstance(payload, list):
        raise StorageError("Sökvägen på GitHub pekar på en mapp, inte en fil.")
    return _decode_github_content(payload), payload.get("sha")


def _github_put_file(
    cfg: dict[str, Any],
    data: dict[str, Any],
    sha: str | None,
    message: str,
) -> requests.Response:
    url = _contents_url(cfg["GITHUB_REPO"], _github_path(cfg))
    body: dict[str, Any] = {
        "message": message,
        "content": _encode_content(data),
        "branch": cfg["GITHUB_BRANCH"],
    }
    if sha:
        body["sha"] = sha
    return requests.put(
        url,
        headers=_headers(cfg["GITHUB_TOKEN"]),
        json=body,
        timeout=REQUEST_TIMEOUT,
    )


def read_github(config: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = config or load_config()
    data, _sha = _github_get_file(cfg)
    if data is None:
        return empty_data()
    return data


def write_github(
    data: dict[str, Any],
    config: dict[str, Any] | None = None,
    message: str = "Uppdatera utgifter från Utgiftskollen",
    retry_on_conflict: bool = True,
) -> dict[str, Any]:
    cfg = config or load_config()
    normalized = normalize_data(data)
    last_error = "Okänt fel vid GitHub-skrivning."
    attempts = MAX_RETRIES if retry_on_conflict else 1

    for attempt in range(attempts):
        _current, sha = _github_get_file(cfg)
        response = _github_put_file(cfg, normalized, sha, message)
        if response.status_code in (200, 201):
            return normalized
        if response.status_code in (409, 422):
            last_error = (
                f"Konflikt när filen skulle sparas (försök {attempt + 1}/{attempts})."
            )
            if not retry_on_conflict:
                raise StorageError(last_error)
            time.sleep(0.4 * (attempt + 1))
            continue
        raise StorageError(
            f"Kunde inte spara till GitHub ({response.status_code}): {response.text[:300]}"
        )

    raise StorageError(
        last_error + " Ladda om sidan och försök igen så att den senaste versionen hämtas."
    )


def load_data(config: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = config or load_config()
    if github_enabled(cfg):
        return read_github(cfg)
    return read_local(cfg)


def save_data(
    data: dict[str, Any],
    config: dict[str, Any] | None = None,
    message: str = "Uppdatera utgifter från Utgiftskollen",
) -> dict[str, Any]:
    cfg = config or load_config()
    if github_enabled(cfg):
        return write_github(data, cfg, message=message)
    return write_local(data, cfg)


def update_data(
    mutator: Callable[[dict[str, Any]], dict[str, Any]],
    config: dict[str, Any] | None = None,
    message: str = "Uppdatera utgifter från Utgiftskollen",
) -> dict[str, Any]:
    """Läs senaste sparade data, ändra den och skriv tillbaka.

    Varje ändring utgår från lagringen, inte från en gammal sessionskopia.
    Om GitHub svarar med konflikt läses filen om och ändringen görs igen.
    """
    cfg = config or load_config()
    last_error: Exception | None = None
    with _WRITE_LOCK:
        for attempt in range(MAX_RETRIES):
            current = load_data(cfg)
            updated = normalize_data(mutator(current))
            try:
                if github_enabled(cfg):
                    return write_github(updated, cfg, message=message, retry_on_conflict=False)
                return write_local(updated, cfg)
            except StorageError as exc:
                last_error = exc
                if "Konflikt" not in str(exc) and "409" not in str(exc) and "422" not in str(exc):
                    raise
                time.sleep(0.3 * (attempt + 1))
        raise StorageError(
            str(last_error) if last_error else "Kunde inte spara efter flera försök."
        )
