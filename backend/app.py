"""100x-engineer – FastAPI-API + statisches React-Frontend."""

from __future__ import annotations

import asyncio
import json
import re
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

app = FastAPI(title="100x-engineer", version="0.1.0")
DIST = Path(__file__).resolve().parent.parent / "web" / "dist"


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