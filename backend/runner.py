"""Ein Lauf: Agenten-Befehl starten, Log schreiben, Ergebnis einordnen."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import threading
import time
from pathlib import Path

import config
import db
import prompts

_THREADS: dict[int, threading.Thread] = {}
_THREADS_LOCK = threading.Lock()
_CANCELLED: set[int] = set()
_CANCELLED_LOCK = threading.Lock()
AGENT_ENV = Path(os.environ.get("X100E_AGENT_ENV", "/opt/100x-engineer/agent.env"))


def _get_log_limits() -> tuple[int, int]:
    """Holt Log-Limits aus der Config mit Defaults."""
    cfg = config.load()
    logging_cfg = cfg.get("logging", {})
    max_size = logging_cfg.get("max_log_size_mb", 5) * 1_000_000
    max_lines = logging_cfg.get("max_log_lines", 10000)
    return max_size, max_lines


def _load_env_file() -> dict[str, str]:
    """agent.env: eine KEY=VALUE-Zeile pro Variable. Fehlt sie, ist es egal."""
    if not AGENT_ENV.exists():
        return {}
    out: dict[str, str] = {}
    for raw in AGENT_ENV.read_text("utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        out[key.strip()] = value.strip().strip('"').strip("'")
    return out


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


def _cleanup_old_threads() -> None:
    """Entfernt beendete Threads aus dem Tracking-Dict."""
    with _THREADS_LOCK:
        dead = [rid for rid, t in _THREADS.items() if not t.is_alive()]
        for rid in dead:
            _THREADS.pop(rid, None)
            with _CANCELLED_LOCK:
                _CANCELLED.discard(rid)


def cancel_run(rid: int) -> bool:
    """Markiert einen Lauf als abgebrochen. Der Thread prüft dies beim nächsten Log-Schreiben."""
    with _CANCELLED_LOCK:
        _CANCELLED.add(rid)
    return True


def is_cancelled(rid: int) -> bool:
    with _CANCELLED_LOCK:
        return rid in _CANCELLED


def start(project_id: int, mode: str, brief: str) -> dict:
    project = db.get_project(project_id)
    if project is None:
        raise ValueError("Projekt nicht gefunden")
    cfg = config.load()
    root = Path(cfg["workspace"]) / project["slug"]
    root.mkdir(parents=True, exist_ok=True)

    # Log-Rotation vor neuem Lauf
    log_path = root / f"run-{mode.replace('/', '-')}.log"
    _rotate_log(log_path)

    run = db.create_run(project_id, mode, brief, str(log_path))

    thread = threading.Thread(target=_execute, args=(run, project, cfg, root, log_path), daemon=True)
    with _THREADS_LOCK:
        _THREADS[run["id"]] = thread
    thread.start()

    # Cleanup alle 10 Starts
    if len(_THREADS) % 10 == 0:
        _cleanup_old_threads()

    return db.get_run(run["id"])


def _rotate_log(log_path: Path) -> None:
    """Rotiert Log-Datei wenn sie zu groß ist."""
    if not log_path.exists():
        return
    try:
        max_size, max_lines = _get_log_limits()
        if log_path.stat().st_size > max_size:
            lines = log_path.read_text("utf-8", errors="replace").splitlines()
            if len(lines) > max_lines:
                kept = lines[-max_lines:]
                log_path.write_text("\n".join(kept) + "\n", "utf-8")
    except OSError:
        pass


def is_running(rid: int) -> bool:
    with _THREADS_LOCK:
        thread = _THREADS.get(rid)
    return bool(thread and thread.is_alive())


def stop_run(rid: int) -> bool:
    """Versucht einen laufenden Run zu stoppen (SIGTERM an den Prozess)."""
    # Der Thread selbst kann nicht direkt gestoppt werden, aber wir können
    # das Log kennzeichnen. Der Agent-Prozess läuft in einem separaten
    # Prozessbaum, den wir hier nicht direkt erreichen können.
    # Für echte Prozess-Beendigung bräuchten wir PID-Tracking.
    return False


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
            if "codex" in cfg["agent"]["command"] and key_status() != "ok":
                status = key_status()
                hint = (
                    f"OPENROUTER_API_KEY fehlt in {AGENT_ENV}."
                    if status == "missing"
                    else f"Der Key in {AGENT_ENV} ist noch der Platzhalter."
                )
                log.write(f"[abgebrochen] {hint}\n")
                log.write("Echten Key setzen:\n")
                log.write(f'  printf "OPENROUTER_API_KEY=%s\\n" "sk-or-v1-..." > {AGENT_ENV} && chmod 600 {AGENT_ENV}\n')
                error = hint
                exit_code = 78
                db.finish_run(rid, "done", exit_code, "needs-work", None, error)
                return
            proc = subprocess.Popen(
                cmd,
                cwd=str(root),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                env={**os.environ, **cfg["agent"].get("env", {}), **_load_env_file(),
                     "X100E_PROJECT": str(root)},
            )
            assert proc.stdout is not None
            for line in proc.stdout:
                if is_cancelled(rid):
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                    error = "Lauf abgebrochen (Benutzer)"
                    exit_code = 130
                    break
                log.write(line)
                log.flush()
            else:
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
                # KEIN shell=True – Kommando als Liste ausführen
                test_args = shlex.split(test_cmd)
                proc = subprocess.run(test_args, cwd=str(root), capture_output=True, text=True)
                log.write(proc.stdout or "")
                log.write(proc.stderr or "")
                log.write(f"[test exit {proc.returncode}]\n")
                if proc.returncode != 0:
                    error = f"Test fehlgeschlagen (Exit {proc.returncode})"

    status = "done"
    db.finish_run(rid, status, exit_code, _verdict(exit_code, report_path and Path(report_path), error),
                  report_path, error)

    # Cleanup nach Abschluss
    _cleanup_old_threads()
    _rotate_log(log_path)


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


def screens_dir(rid: int) -> Path | None:
    """Ordner .100x/screens/ im Projekt – dort legt der Agent seine Bilder ab."""
    run = db.get_run(rid)
    if not run:
        return None
    project = db.get_project(run["project_id"])
    if not project:
        return None
    path = Path(project["path"]) / ".100x" / "screens"
    return path if path.is_dir() else None


def list_screens(rid: int) -> list[str]:
    path = screens_dir(rid)
    if path is None:
        return []
    allowed = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
    return sorted(p.name for p in path.iterdir() if p.is_file() and p.suffix.lower() in allowed)


def screen_file(rid: int, name: str) -> Path | None:
    # Kein Pfad-Ausbruch: nur reine Dateinamen aus dem eigenen Ordner.
    if not name or name != Path(name).name or name.startswith("."):
        return None
    path = screens_dir(rid)
    if path is None:
        return None
    candidate = path / name
    return candidate if candidate.is_file() else None


def cleanup() -> None:
    """Entfernt alte/zu große Log-Dateien."""
    max_size, _ = _get_log_limits()
    for path in Path(config.load()["workspace"]).glob("*/run-*.log"):
        try:
            if path.stat().st_size > max_size:
                _rotate_log(path)
        except OSError:
            pass


def key_status() -> str:
    """ok | missing | placeholder – ohne den Key je auszugeben."""
    env = _load_env_file()
    key = env.get("OPENROUTER_API_KEY", "").strip()
    if not key:
        return "missing"
    # Echte OpenRouter-Keys sind lang (sk-or-v1- + ~64 Zeichen).
    if len(key) < 40 or "DEIN" in key.upper() or "ECHT" in key.upper():
        return "placeholder"
    return "ok"


def which_agent() -> str | None:
    template = config.load()["agent"]["command"]
    first = shlex.split(template)[0] if template.strip() else ""
    return shutil.which(first) if first else None