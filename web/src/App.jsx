import React, { useCallback, useEffect, useRef, useState } from "react";
import Settings from "./Settings.jsx";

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

function formatBytes(bytes) {
  if (bytes < 1024) return bytes + " B";
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + " KB";
  return (bytes / (1024 * 1024)).toFixed(1) + " MB";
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
  const [loading, setLoading] = useState(false);
  const [logModal, setLogModal] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const es = useRef(null);
  const logTextRef = useRef("");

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
  }, [run?.id]);

  useEffect(() => {
    if (!run) return;
    if (es.current) es.current.close();
    const src = new EventSource(`/api/runs/${run.id}/events`);
    es.current = src;
    setLog("");
    logTextRef.current = "";
    src.onmessage = (ev) => {
      const data = JSON.parse(ev.data);
      if (data.text) {
        logTextRef.current += data.text;
        setLog(logTextRef.current);
      }
      if (data.done) { src.close(); load(); }
    };
    src.onerror = () => {
      setTimeout(() => {
        if (run && run.status === "running") load();
      }, 2000);
    };
    return () => src.close();
  }, [run?.id, load]);

  async function addProject() {
    if (!name.trim()) return;
    setLoading(true);
    try {
      await api("/api/projects", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, brief: "" }) });
      setName(""); load();
    } catch (e) { setErr(String(e)); }
    finally { setLoading(false); }
  }

  async function startRun() {
    if (!sel || loading) return;
    setLoading(true);
    try {
      const r = await api(`/api/projects/${sel.id}/runs`, { method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode, brief }) });
      setRun(r); load();
    } catch (e) { setErr(String(e)); }
    finally { setLoading(false); }
  }

  async function cancelRun() {
    if (!run) return;
    try {
      await api(`/api/runs/${run.id}/cancel`, { method: "POST" });
      load();
    } catch (e) { setErr(String(e)); }
  }

  async function retryRun() {
    if (!run) return;
    setLoading(true);
    try {
      const r = await api(`/api/runs/${run.id}/retry`, { method: "POST" });
      setRun(r); load();
    } catch (e) { setErr(String(e)); }
    finally { setLoading(false); }
  }

  function copyLog() {
    navigator.clipboard.writeText(logTextRef.current || log);
  }

  function downloadLog() {
    const blob = new Blob([logTextRef.current || log], { type: "text/plain" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `run-${run?.id || "log"}.txt`;
    a.click();
    URL.revokeObjectURL(url);
  }

  function handleBriefChange(e) {
    setBrief(e.target.value);
  }

  const selRuns = runs.filter((r) => r.project_id === sel?.id);

  return (
    <div className="app">
      <header>
        <div className="brand"><span className="badge">100x</span> engineer</div>
        <div className="header-right">
          <div className="agent">Agent: <b>{agent}</b>
            {keyState && keyState !== "ok" && (
              <span className="keywarn">
                {keyState === "missing" ? " · kein API-Key" : " · Key ist Platzhalter"}
              </span>
            )}
          </div>
          <button className="btn settings-btn" onClick={() => setShowSettings(true)}>Einstellungen</button>
        </div>
      </header>

      {err && <div className="err" onClick={() => setErr("")}>{err} <span className="dismiss" onClick={(e)=>{e.stopPropagation();setErr("")}}>×</span></div>}

      {showSettings ? (
        <Settings onBack={() => setShowSettings(false)} agent={agent} keyState={keyState} />
      ) : (
        <main>
          <aside>
            <h2>Projekte</h2>
            <div className="new">
              <input value={name} onChange={(e) => setName(e.target.value)}
                placeholder="Neues Projekt" onKeyDown={(e) => e.key === "Enter" && addProject()} />
              <button onClick={addProject} disabled={loading}>+</button>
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
                <textarea rows={4} value={brief} onChange={handleBriefChange}
                  placeholder="Ein Satz: Was soll gebaut werden?" />
                <div className="brief-meta">{brief.length} Zeichen</div>
                <div className="row">
                  <select value={mode} onChange={(e) => setMode(e.target.value)} disabled={loading}>
                    {MODES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                  </select>
                  <button className="go" onClick={startRun} disabled={loading || !brief.trim()}>
                    {loading ? "…" : "Lauf starten"}
                  </button>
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
                    <div className="run-header">
                      <b>Lauf #{run.id}</b>
                      <div className="run-actions">
                        {run.report_path && (
                          <a href={`/api/runs/${run.id}/report`} target="_blank" rel="noreferrer" className="btn">Report ↗</a>
                        )}
                        {run.status === "running" && (
                          <button className="btn danger" onClick={cancelRun}>Stop</button>
                        )}
                        {(run.status === "done" || run.status === "error") && (
                          <button className="btn" onClick={retryRun}>Retry</button>
                        )}
                        <button className="btn" onClick={copyLog}>Copy Log</button>
                        <button className="btn" onClick={downloadLog}>Download Log</button>
                        <button className="btn" onClick={() => setLogModal(true)}>Full Log</button>
                      </div>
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
      )}

      {logModal && (
        <div className="modal" onClick={() => setLogModal(false)}>
          <div className="modal-content" onClick={e => e.stopPropagation()}>
            <div className="modal-header">
              <h3>Log: Lauf #{run?.id}</h3>
              <button className="close" onClick={() => setLogModal(false)}>×</button>
            </div>
            <pre>{logTextRef.current || log || "…"}</pre>
          </div>
        </div>
      )}
    </div>
  );
}