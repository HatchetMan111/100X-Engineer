"""Ein Lauf: Agenten-Befehl starten, Log schreiben, Ergebnis einordnen."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import threading
from pathlib import Path

import config
import db
import prompts

_THREADS: dict[int, threading.Thread] = {}


def _build_command(template: str, brief: str, project: Path) -> list[str]:
    """Platzhalter ersetzen und sauber quoten – keine Shell-Injection."""
    filled = template.replace("{brief}", shlex.quote(brief)).replace(
        "{project}", shlex.quote(str(project))
    )
    return shlex.split(filled)


def _verdict(exit_code: int, report: Path | None, error: str | None) -> str:
    if error or exit_code != 0:
        return "needs-work"
    if report is not None:
        return "ready"
    return "fine"


def start(project_id: int, mode: str, brief: str) -> dict:
    project = db.get_project(project_id)
    if project is None:
        raise ValueError("Projekt nicht gefunden")
    cfg = config.load()
    root = Path(cfg["workspace"]) / project["slug"]
    root.mkdir(parents=True, exist_ok=True)
    log_path = root / f"run-{mode.replace('/', '-')}.log"
    run = db.create_run(project_id, mode, brief, str(log_path))

    thread = threading.Thread(target=_execute, args=(run, project, cfg, root, log_path), daemon=True)
    _THREADS[run["id"]] = thread
    thread.start()
    return db.get_run(run["id"])


def is_running(rid: int) -> bool:
    thread = _THREADS.get(rid)
    return bool(thread and thread.is_alive())


def _execute(run: dict, project: dict, cfg: dict, root: Path, log_path: Path) -> None:
    rid = run["id"]
    error: str | None = None
    exit_code = -1
    try:
        prompt = prompts.expand(run["brief"], run["mode"], str(root))
        cmd = _build_command(cfg["agent"]["command"], prompt, root)
        with log_path.open("w", encoding="utf-8") as log:
            log.write(f"$ {' '.join(cmd)}\n\n")
            log.flush()
            proc = subprocess.Popen(
                cmd,
                cwd=str(root),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                env={**os.environ, "X100E_PROJECT": str(root)},
            )
            assert proc.stdout is not None
            for line in proc.stdout:
                log.write(line)
                log.flush()
            exit_code = proc.wait()
            log.write(f"\n[exit {exit_code}]\n")
    except FileNotFoundError as exc:
        error = f"Agenten-Befehl nicht gefunden: {exc.filename}"
    except OSError as exc:
        error = f"Prozess konnte nicht gestartet werden: {exc}"
    except Exception as exc:  # noqa: BLE001 – Fehlerkette vollständig protokollieren
        error = f"{type(exc).__name__}: {exc}"

    report = root / ".100x" / "REPORT.html"
    report_path = str(report) if report.exists() else None

    if error is None and cfg["verify"].get("enabled"):
        test_cmd = (cfg["verify"].get("test_command") or "").strip()
        if test_cmd:
            with log_path.open("a", encoding="utf-8") as log:
                log.write(f"\n$ {test_cmd}\n")
                log.flush()
                proc = subprocess.run(test_cmd, shell=True, cwd=str(root), capture_output=True, text=True)
                log.write(proc.stdout or "")
                log.write(proc.stderr or "")
                log.write(f"[test exit {proc.returncode}]\n")
                if proc.returncode != 0:
                    error = f"Test fehlgeschlagen (Exit {proc.returncode})"

    status = "done"
    db.finish_run(rid, status, exit_code, _verdict(exit_code, report_path and Path(report_path), error),
                  report_path, error)


def log_tail(rid: int, offset: int = 0) -> tuple[str, int]:
    run = db.get_run(rid)
    if not run or not run["log_path"]:
        return "", offset
    path = Path(run["log_path"])
    if not path.exists():
        return "", offset
    data = path.read_text("utf-8", errors="replace")
    return data[offset:], len(data)


def report_html(rid: int) -> str | None:
    run = db.get_run(rid)
    if not run or not run["report_path"]:
        return None
    path = Path(run["report_path"])
    return path.read_text("utf-8", errors="replace") if path.exists() else None


def cleanup() -> None:
    for path in Path(config.load()["workspace"]).glob("*/run-*.log"):
        if path.stat().st_size > 5_000_000:
            path.unlink(missing_ok=True)


def which_agent() -> str | None:
    template = config.load()["agent"]["command"]
    first = shlex.split(template)[0] if template.strip() else ""
    return shutil.which(first) if first else None