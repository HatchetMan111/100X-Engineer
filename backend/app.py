"""100x-engineer – FastAPI-API + statisches React-Frontend."""

from __future__ import annotations

import asyncio
import json
import os
import re
import shlex
import unicodedata
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import config
import db
import prompts
import runner

try:
    import tomllib
except ImportError:
    import tomli as tomllib
import tomli_w

app = FastAPI(title="100x-engineer", version="0.1.0")
DIST = Path(__file__).resolve().parent.parent / "web" / "dist"
AGENT_ENV = Path(os.environ.get("X100E_AGENT_ENV", "/opt/100x-engineer/agent.env"))
# Codex config path - use /tmp for tests, /root/.codex/config.toml for production
CODEX_CONFIG = Path(os.environ.get("X100E_CODEX_CONFIG", "/root/.codex/config.toml"))


@app.on_event("startup")
def _startup() -> None:
    db.init()
    runner.cleanup()


def slugify(name: str) -> str:
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text or "projekt"


class ProjectIn(BaseModel):
    name: str
    brief: str = ""


class RunIn(BaseModel):
    mode: str = "100x"
    brief: str = ""


class ConfigIn(BaseModel):
    agent: dict | None = None
    verify: dict | None = None
    logging: dict | None = None


class AgentEnvIn(BaseModel):
    openrouter_api_key: str | None = None


class CodexConfigIn(BaseModel):
    model: str | None = None
    base_url: str | None = None
    model_provider: str | None = None


@app.get("/api/health")
def health() -> dict:
    return {
        "ok": True,
        "app": "100x-engineer",
        "agent": runner.which_agent(),
        "key": runner.key_status(),
    }


@app.get("/api/config")
def get_config() -> dict:
    return config.load()


@app.patch("/api/config")
def patch_config(patch: ConfigIn) -> dict:
    return config.save({k: v for k, v in patch.model_dump().items() if v is not None})


@app.get("/api/settings/agent-env")
def get_agent_env() -> dict:
    """Liest die agent.env Datei."""
    if not AGENT_ENV.exists():
        return {"openrouter_api_key": ""}
    data = {}
    for line in AGENT_ENV.read_text("utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        data[key.strip()] = value.strip().strip('"').strip("'")
    return {"openrouter_api_key": data.get("OPENROUTER_API_KEY", "")}


@app.patch("/api/settings/agent-env")
def patch_agent_env(payload: AgentEnvIn) -> dict:
    """Schreibt die agent.env Datei (nur OPENROUTER_API_KEY)."""
    AGENT_ENV.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    if payload.openrouter_api_key is not None:
        lines.append(f'OPENROUTER_API_KEY={payload.openrouter_api_key}')
    else:
        # Behalte bestehenden Key
        if AGENT_ENV.exists():
            for line in AGENT_ENV.read_text("utf-8", errors="replace").splitlines():
                if line.strip().startswith("OPENROUTER_API_KEY="):
                    lines.append(line)
    AGENT_ENV.write_text("\n".join(lines) + "\n", "utf-8")
    AGENT_ENV.chmod(0o600)
    return {"ok": True, "message": "Agent-Env aktualisiert"}


@app.get("/api/settings/codex-config")
def get_codex_config() -> dict:
    """Liest die Codex config.toml."""
    if not CODEX_CONFIG.exists():
        return {"model": "anthropic/claude-sonnet-4.5", "base_url": "https://openrouter.ai/api/v1", "model_provider": "openrouter"}
    import tomllib
    try:
        data = tomllib.loads(CODEX_CONFIG.read_text("utf-8"))
        model = data.get("model", "anthropic/claude-sonnet-4.5")
        provider = data.get("model_providers", {}).get("openrouter", {})
        return {
            "model": model,
            "base_url": provider.get("base_url", "https://openrouter.ai/api/v1"),
            "model_provider": data.get("model_provider", "openrouter"),
        }
    except Exception:
        return {"model": "anthropic/claude-sonnet-4.5", "base_url": "https://openrouter.ai/api/v1", "model_provider": "openrouter"}


@app.patch("/api/settings/codex-config")
def patch_codex_config(payload: CodexConfigIn) -> dict:
    """Schreibt die Codex config.toml."""
    CODEX_CONFIG.parent.mkdir(parents=True, exist_ok=True)
    import tomllib
    import tomli_w
    
    data = {}
    if CODEX_CONFIG.exists():
        try:
            data = tomllib.loads(CODEX_CONFIG.read_text("utf-8"))
        except Exception:
            pass
    
    if payload.model is not None:
        data["model"] = payload.model
    if payload.model_provider is not None:
        data["model_provider"] = payload.model_provider
    if payload.base_url is not None:
        if "model_providers" not in data:
            data["model_providers"] = {}
        if "openrouter" not in data["model_providers"]:
            data["model_providers"]["openrouter"] = {}
        data["model_providers"]["openrouter"]["base_url"] = payload.base_url
        data["model_providers"]["openrouter"]["name"] = "OpenRouter"
        data["model_providers"]["openrouter"]["env_key"] = "OPENROUTER_API_KEY"
    
    CODEX_CONFIG.write_text(tomli_w.dumps(data), "utf-8")
    return {"ok": True, "message": "Codex-Config aktualisiert"}


@app.get("/api/projects")
def projects() -> list[dict]:
    return db.list_projects()


@app.post("/api/projects")
def add_project(payload: ProjectIn) -> dict:
    name = payload.name.strip()
    if not name:
        raise HTTPException(400, "Name fehlt")
    base = slugify(name)
    slug, n = base, 2
    while db.get_project_by_slug(slug) is not None:
        slug, n = f"{base}-{n}", n + 1
    cfg = config.load()
    path = Path(cfg["workspace"]) / slug
    path.mkdir(parents=True, exist_ok=True)
    return db.create_project(name, slug, payload.brief.strip(), str(path))


@app.delete("/api/projects/{pid}")
def remove_project(pid: int) -> dict:
    if db.get_project(pid) is None:
        raise HTTPException(404, "Projekt nicht gefunden")
    db.delete_project(pid)
    return {"ok": True}


@app.post("/api/projects/{pid}/runs")
def add_run(pid: int, payload: RunIn) -> dict:
    project = db.get_project(pid)
    if project is None:
        raise HTTPException(404, "Projekt nicht gefunden")
    if payload.mode not in prompts.MODES:
        raise HTTPException(400, f"Unbekannter Modus: {payload.mode}")
    return runner.start(pid, payload.mode, payload.brief.strip() or project["brief"])


@app.get("/api/runs")
def runs(project_id: int | None = None) -> list[dict]:
    return db.list_runs(project_id)


@app.get("/api/runs/{rid}")
def run_detail(rid: int) -> dict:
    run = db.get_run(rid)
    if run is None:
        raise HTTPException(404, "Lauf nicht gefunden")
    run["running"] = runner.is_running(rid)
    return run


@app.get("/api/runs/{rid}/log")
def run_log(rid: int, offset: int = 0) -> dict:
    text, length = runner.log_tail(rid, max(offset, 0))
    return {"text": text, "offset": length}


@app.get("/api/runs/{rid}/events")
async def run_events(rid: int) -> StreamingResponse:
    async def gen():
        offset = 0
        while True:
            text, length = runner.log_tail(rid, offset)
            if text:
                offset = length
                yield f"data: {json.dumps({'text': text})}\n\n"
            run = db.get_run(rid)
            if run is None or run["status"] != "running":
                yield f"data: {json.dumps({'done': True, 'status': run['status'] if run else 'gone'})}\n\n"
                return
            await asyncio.sleep(0.5)

    return StreamingResponse(gen(), media_type="text/event-stream")


@app.post("/api/runs/{rid}/cancel")
def cancel_run(rid: int) -> dict:
    run = db.get_run(rid)
    if run is None:
        raise HTTPException(404, "Lauf nicht gefunden")
    if run["status"] == "running":
        runner.cancel_run(rid)
        return {"ok": True, "message": "Abbruch signalisiert"}
    return {"ok": False, "message": f"Lauf ist nicht aktiv (Status: {run['status']})"}


@app.post("/api/runs/{rid}/retry")
def retry_run(rid: int) -> dict:
    run = db.get_run(rid)
    if run is None:
        raise HTTPException(404, "Lauf nicht gefunden")
    if run["status"] == "running":
        raise HTTPException(400, "Lauf läuft bereits")
    # Neuer Lauf mit gleichen Parametern
    new_run = runner.start(run["project_id"], run["mode"], run["brief"])
    return new_run
def run_report(rid: int) -> HTMLResponse:
    html = runner.report_html(rid)
    if html is None:
        raise HTTPException(404, "Kein Report vorhanden")
    return HTMLResponse(html)


@app.get("/api/runs/{rid}/screens")
def run_screens(rid: int) -> list[dict]:
    return [
        {"name": name, "url": f"/api/runs/{rid}/screens/{name}"}
        for name in runner.list_screens(rid)
    ]


@app.get("/api/runs/{rid}/screens/{name}")
def run_screen(rid: int, name: str) -> FileResponse:
    path = runner.screen_file(rid, name)
    if path is None:
        raise HTTPException(404, "Kein Screenshot")
    return FileResponse(path)


@app.get("/", response_model=None)
def index():
    if (DIST / "index.html").exists():
        return HTMLResponse((DIST / "index.html").read_text("utf-8"))
    return JSONResponse({"app": "100x-engineer", "hint": "Frontend nicht gebaut"})


if DIST.exists():
    app.mount("/", StaticFiles(directory=str(DIST), html=True), name="web")