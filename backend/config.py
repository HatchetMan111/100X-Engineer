"""Konfiguration von 100x-engineer – eine JSON-Datei, keine Cloud.

Die Datei liegt unter CONFIG_PATH (Standard /opt/100x-engineer/config.json).
Sie hält, welcher Agenten-Befehl einen Lauf ausführt und wie verifiziert wird.
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

CONFIG_PATH = Path(os.environ.get("X100E_CONFIG", "/opt/100x-engineer/config.json"))

DEFAULTS: dict[str, Any] = {
    "port": 8790,
    "workspace": "/opt/100x-engineer/projects",
    "agent": {
        "command": "claude -p {brief} --output-format stream-json --verbose",
        "label": "Claude Code",
        "env": {},
    },
    "verify": {
        "enabled": True,
        "test_command": "",
        "screenshot_url": "",
        "viewports": [1440, 1024, 768, 390],
    },
    "logging": {
        "max_log_size_mb": 5,
        "max_log_lines": 10000,
        "cleanup_on_start": True,
    },
}

_lock = threading.Lock()
_cache: dict[str, Any] | None = None
_cache_mtime: float | None = None


def _mtime() -> float | None:
    try:
        return CONFIG_PATH.stat().st_mtime
    except OSError:
        return None


def _merge(base: dict[str, Any], over: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def _validate_config(data: dict[str, Any]) -> dict[str, Any]:
    """Validiert und ergänzt fehlende Felder mit Defaults."""
    validated = dict(DEFAULTS)
    for key, value in data.items():
        if isinstance(value, dict) and isinstance(validated.get(key), dict):
            validated[key] = _merge(validated[key], value)
        else:
            validated[key] = value
    # Typ-Prüfungen
    if not isinstance(validated.get("port"), int):
        validated["port"] = DEFAULTS["port"]
    if not isinstance(validated.get("workspace"), str):
        validated["workspace"] = DEFAULTS["workspace"]
    agent = validated.get("agent")
    if not isinstance(agent, dict):
        validated["agent"] = DEFAULTS["agent"]
    else:
        if not isinstance(agent.get("command"), str):
            agent["command"] = DEFAULTS["agent"]["command"]
        if not isinstance(agent.get("label"), str):
            agent["label"] = DEFAULTS["agent"]["label"]
        if not isinstance(agent.get("env"), dict):
            agent["env"] = {}
    verify = validated.get("verify")
    if not isinstance(verify, dict):
        validated["verify"] = DEFAULTS["verify"]
    else:
        if not isinstance(verify.get("enabled"), bool):
            verify["enabled"] = DEFAULTS["verify"]["enabled"]
        if not isinstance(verify.get("test_command"), str):
            verify["test_command"] = ""
        if not isinstance(verify.get("screenshot_url"), str):
            verify["screenshot_url"] = ""
        if not isinstance(verify.get("viewports"), list):
            verify["viewports"] = DEFAULTS["verify"]["viewports"]
    logging_cfg = validated.get("logging")
    if not isinstance(logging_cfg, dict):
        validated["logging"] = DEFAULTS["logging"]
    else:
        if not isinstance(logging_cfg.get("max_log_size_mb"), int):
            logging_cfg["max_log_size_mb"] = DEFAULTS["logging"]["max_log_size_mb"]
        if not isinstance(logging_cfg.get("max_log_lines"), int):
            logging_cfg["max_log_lines"] = DEFAULTS["logging"]["max_log_lines"]
        if not isinstance(logging_cfg.get("cleanup_on_start"), bool):
            logging_cfg["cleanup_on_start"] = DEFAULTS["logging"]["cleanup_on_start"]
    return validated


def load() -> dict[str, Any]:
    global _cache, _cache_mtime
    with _lock:
        mtime = _mtime()
        if _cache is not None and mtime == _cache_mtime:
            return json.loads(json.dumps(_cache))
        data = dict(DEFAULTS)
        if mtime is not None:
            try:
                data = _merge(data, json.loads(CONFIG_PATH.read_text("utf-8")))
            except (OSError, ValueError):
                data = dict(DEFAULTS)
        data = _validate_config(data)
        _cache = data
        _cache_mtime = mtime
        return json.loads(json.dumps(data))


def save(patch: dict[str, Any]) -> dict[str, Any]:
    global _cache, _cache_mtime
    with _lock:
        current = load()
        merged = _merge(current, patch)
        merged = _validate_config(merged)
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(merged, indent=2, ensure_ascii=False), "utf-8")
        _cache = merged
        _cache_mtime = _mtime()
        return json.loads(json.dumps(merged))