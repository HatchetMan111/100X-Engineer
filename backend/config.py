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
        # {brief} wird durch den vollständig ausgearbeiteten Prompt ersetzt,
        # {project} durch den Projektordner. shlex-quoting übernimmt der Runner.
        "command": "claude -p {brief} --output-format stream-json --verbose",
        "label": "Claude Code",
        # Zusätzliche Umgebungsvariablen für den Agenten (z. B. OpenRouter).
        # Werte stehen besser in /opt/100x-engineer/agent.env (mode 600).
        "env": {},
    },
    "verify": {
        "enabled": True,
        # Optionale Befehle; leer = überspringen.
        "test_command": "",
        "screenshot_url": "",
        "viewports": [1440, 1024, 768, 390],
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


def load() -> dict[str, Any]:
    global _cache, _cache_mtime
    with _lock:
        mtime = _mtime()
        # Datei geändert? Dann neu lesen – kein Neustart nötig.
        if _cache is not None and mtime == _cache_mtime:
            return json.loads(json.dumps(_cache))
        data = json.loads(json.dumps(DEFAULTS))
        if mtime is not None:
            try:
                data = _merge(data, json.loads(CONFIG_PATH.read_text("utf-8")))
            except (OSError, ValueError):
                # Defekte Konfiguration nicht als Crash ausgeben, sondern Defaults.
                data = json.loads(json.dumps(DEFAULTS))
        _cache = data
        _cache_mtime = mtime
        return json.loads(json.dumps(data))


def save(patch: dict[str, Any]) -> dict[str, Any]:
    global _cache, _cache_mtime
    with _lock:
        current = load()
        merged = _merge(current, patch)
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(merged, indent=2, ensure_ascii=False), "utf-8")
        _cache = merged
        _cache_mtime = _mtime()
        return json.loads(json.dumps(merged))