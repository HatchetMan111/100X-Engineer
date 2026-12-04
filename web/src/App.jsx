import React, { useCallback, useEffect, useRef, useState } from "react";

const MODES = [
  ["100x", "Normal"],
  ["100x-mockup", "Mockup"],
  ["100x-solo", "Solo"],
  ["100x-overnight", "Overnight"],
  ["100x-judge", "Judge"],
];

async function api(path, opts) {
  const res = await fetch(path, opts);
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json();
}

export default function App() {
  const [projects, setProjects] = useState([]);
  const [runs, setRuns] = useState([]);
  const [sel, setSel] = useState(null);
  const [run, setRun] = useState(null);
  const [log, setLog] = useState("");
  const [brief, setBrief] = useState("");
  const [mode, setMode] = useState("100x");
  const [name, setName] = useState("");
  const [agent, setAgent] = useState("");
  const [keyState, setKeyState] = useState("");
  const [screens, setScreens] = useState([]);
  const [err, setErr] = useState("");
  const es = useRef(null);

  const load = useCallback(async () => {
    try {
      const [p, r, h] = await Promise.all([api("/api/projects"), api("/api/runs"), api("/api/health")]);
      setProjects(p); setRuns(r); setAgent(h.agent || "kein Agent gefunden");
      setKeyState(h.key || "");
    } catch (e) { setErr(String(e)); }
  }, []);

  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    if (!run) { setScreens([]); return; }
    api(`/api/runs/${run.id}/screens`).then(setScreens).catch(() => setScreens([]));
  }, [run?.id, log]);

  useEffect(() => {
    if (!run) return;
    if (es.current) es.current.close();
    const src = new EventSource(`/api/runs/${run.id}/events`);
    es.current = src;
    setLog("");
    src.onmessage = (ev) => {
      const data = JSON.parse(ev.data);
      if (data.text) setLog((prev) => prev + data.text);
      if (data.done) { src.close(); load(); }
    };
    return () => src.close();
  }, [run?.id, load]);

  async function addProject() {
    if (!name.trim()) return;
    await api("/api/projects", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, brief: "" }) });
    setName(""); load();
  }

  async function startRun() {
    if (!sel) return;
    const r = await api(`/api/projects/${sel.id}/runs`, { method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode, brief }) });
    setRun(r); load();
  }

  const selRuns = runs.filter((r) => r.project_id === sel?.id);

  return (
    <div className="app">
      <header>
        <div className="brand"><span className="badge">100x</span> engineer</div>
        <div className="agent">Agent: <b>{agent}</b>
          {keyState && keyState !== "ok" && (
            <span className="keywarn">
              {keyState === "missing" ? " · kein API-Key" : " · Key ist Platzhalter"}
            </span>
          )}
        </div>
      </header>

      {err && <div className="err">{err}</div>}

      <main>
        <aside>
          <h2>Projekte</h2>
          <div className="new">
            <input value={name} onChange={(e) => setName(e.target.value)}
              placeholder="Neues Projekt" onKeyDown={(e) => e.key === "Enter" && addProject()} />
            <button onClick={addProject}>+</button>
          </div>
          <ul>
            {projects.map((p) => (
              <li key={p.id} className={sel?.id === p.id ? "on" : ""} onClick={() => { setSel(p); setRun(null); }}>
                <b>{p.name}</b><small>{p.runs} Läufe</small>
              </li>
            ))}
          </ul>
        </aside>

        <section>
          {!sel && <div className="empty">Projekt wählen oder anlegen.</div>}
          {sel && (
            <>
              <h2>{sel.name}</h2>
              <textarea rows={4} value={brief} onChange={(e) => setBrief(e.target.value)}
                placeholder="Ein Satz: Was soll gebaut werden?" />
              <div className="row">
                <select value={mode} onChange={(e) => setMode(e.target.value)}>
                  {MODES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </select>
                <button className="go" onClick={startRun}>Lauf starten</button>
              </div>

              <h3>Läufe</h3>
              <ul className="runs">
                {selRuns.map((r) => (
                  <li key={r.id} className={run?.id === r.id ? "on" : ""} onClick={() => setRun(r)}>
                    <span className={`dot ${r.status}`} />
                    #{r.id} {r.mode} <small>{r.verdict || r.status}</small>
                  </li>
                ))}
              </ul>

              {run && (
                <div className="run">
                  <div className="row">
                    <b>Lauf #{run.id}</b>
                    {run.report_path && (
                      <a href={`/api/runs/${run.id}/report`} target="_blank" rel="noreferrer">Report ↗</a>
                    )}
                  </div>
                  <pre>{log || "…"}</pre>
                  {screens.length > 0 && (
                    <>
                      <h3>Screenshots</h3>
                      <div className="shots">
                        {screens.map((s) => (
                          <a key={s.name} href={s.url} target="_blank" rel="noreferrer">
                            <img src={s.url} alt={s.name} loading="lazy" />
                            <span>{s.name}</span>
                          </a>
                        ))}
                      </div>
                    </>
                  )}
                </div>
              )}
            </>
          )}
        </section>
      </main>
    </div>
  );
}