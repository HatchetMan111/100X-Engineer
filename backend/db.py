"""SQLite-Zugriff für 100x-engineer. Ein Modul, drei Tabellen."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__import__("os").environ.get("X100E_DB", "/opt/100x-engineer/app.db"))

_lock = threading.Lock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    return con


def init() -> None:
    with _lock, connect() as con:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                slug TEXT NOT NULL UNIQUE,
                brief TEXT NOT NULL DEFAULT '',
                path TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                mode TEXT NOT NULL DEFAULT '100x',
                brief TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'running',
                exit_code INTEGER,
                verdict TEXT,
                log_path TEXT,
                report_path TEXT,
                error TEXT,
                started_at TEXT NOT NULL,
                finished_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_runs_project ON runs(project_id, id DESC);
            """
        )


def _row(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row else None


def create_project(name: str, slug: str, brief: str, path: str) -> dict:
    with _lock, connect() as con:
        cur = con.execute(
            "INSERT INTO projects (name, slug, brief, path, created_at) VALUES (?,?,?,?,?)",
            (name, slug, brief, path, _now()),
        )
        return _row(con.execute("SELECT * FROM projects WHERE id=?", (cur.lastrowid,)).fetchone())


def list_projects() -> list[dict]:
    with _lock, connect() as con:
        rows = con.execute(
            "SELECT p.*, (SELECT COUNT(*) FROM runs r WHERE r.project_id=p.id) AS runs "
            "FROM projects p ORDER BY p.id DESC"
        ).fetchall()
        return [dict(r) for r in rows]


def get_project(pid: int) -> dict | None:
    with _lock, connect() as con:
        return _row(con.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone())


def get_project_by_slug(slug: str) -> dict | None:
    with _lock, connect() as con:
        return _row(con.execute("SELECT * FROM projects WHERE slug=?", (slug,)).fetchone())


def delete_project(pid: int) -> None:
    with _lock, connect() as con:
        con.execute("DELETE FROM runs WHERE project_id=?", (pid,))
        con.execute("DELETE FROM projects WHERE id=?", (pid,))


def create_run(pid: int, mode: str, brief: str, log_path: str) -> dict:
    with _lock, connect() as con:
        cur = con.execute(
            "INSERT INTO runs (project_id, mode, brief, log_path, started_at) VALUES (?,?,?,?,?)",
            (pid, mode, brief, log_path, _now()),
        )
        return _row(con.execute("SELECT * FROM runs WHERE id=?", (cur.lastrowid,)).fetchone())


def finish_run(
    rid: int,
    status: str,
    exit_code: int | None,
    verdict: str | None,
    report_path: str | None,
    error: str | None,
) -> None:
    with _lock, connect() as con:
        con.execute(
            "UPDATE runs SET status=?, exit_code=?, verdict=?, report_path=?, error=?, finished_at=? "
            "WHERE id=?",
            (status, exit_code, verdict, report_path, error, _now(), rid),
        )


def get_run(rid: int) -> dict | None:
    with _lock, connect() as con:
        return _row(con.execute("SELECT * FROM runs WHERE id=?", (rid,)).fetchone())


def list_runs(pid: int | None = None, limit: int = 50) -> list[dict]:
    with _lock, connect() as con:
        sql = "SELECT r.*, p.name AS project_name FROM runs r JOIN projects p ON p.id=r.project_id"
        args: list = []
        if pid is not None:
            sql += " WHERE r.project_id=?"
            args.append(pid)
        sql += " ORDER BY r.id DESC LIMIT ?"
        args.append(limit)
        return [dict(r) for r in con.execute(sql, args).fetchall()]


def to_json(value: dict | None) -> str:
    return json.dumps(value, ensure_ascii=False)