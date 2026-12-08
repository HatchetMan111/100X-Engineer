import React, { useCallback, useEffect, useState } from "react";

async function api(path, opts) {
  const res = await fetch(path, opts);
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json();
}

export default function Settings({ onBack, agent, keyState }) {
  const [tab, setTab] = useState("agent");
  const [agentKey, setAgentKey] = useState("");
  const [agentKeyVisible, setAgentKeyVisible] = useState(false);
  const [codexModel, setCodexModel] = useState("anthropic/claude-sonnet-4.5");
  const [codexBaseUrl, setCodexBaseUrl] = useState("https://openrouter.ai/api/v1");
  const [agentCommand, setAgentCommand] = useState("codex exec --sandbox workspace-write -c sandbox_workspace_write.network_access=true --skip-git-repo-check {brief}");
  const [agentLabel, setAgentLabel] = useState("Codex (OpenRouter)");
  const [verifyEnabled, setVerifyEnabled] = useState(true);
  const [testCommand, setTestCommand] = useState("");
  const [maxLogSizeMb, setMaxLogSizeMb] = useState(5);
  const [maxLogLines, setMaxLogLines] = useState(10000);
  const [cleanupOnStart, setCleanupOnStart] = useState(true);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");

  const load = useCallback(async () => {
    try {
      const [env, codex, cfg] = await Promise.all([
        api("/api/settings/agent-env"),
        api("/api/settings/codex-config"),
        api("/api/config"),
      ]);
      setAgentKey(env.openrouter_api_key || "");
      setCodexModel(codex.model || "anthropic/claude-sonnet-4.5");
      setCodexBaseUrl(codex.base_url || "https://openrouter.ai/api/v1");
      setAgentCommand(cfg.agent?.command || "");
      setAgentLabel(cfg.agent?.label || "Codex (OpenRouter)");
      setVerifyEnabled(cfg.verify?.enabled ?? true);
      setTestCommand(cfg.verify?.test_command || "");
      const logCfg = cfg.logging || {};
      setMaxLogSizeMb(logCfg.max_log_size_mb || 5);
      setMaxLogLines(logCfg.max_log_lines || 10000);
      setCleanupOnStart(logCfg.cleanup_on_start ?? true);
    } catch (e) { setErr(String(e)); }
  }, []);

  useEffect(() => { load(); }, [load]);

  async function saveAgentEnv() {
    setLoading(true); setErr(""); setMsg("");
    try {
      await api("/api/settings/agent-env", { method: "PATCH", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ openrouter_api_key: setAgentKey }) });
      setMsg("OpenRouter Key gespeichert");
      await api("/api/health").then(h => setTimeout(() => api("/api/health").then(h => setKeyState(h.key)), 100));
    } catch (e) { setErr(String(e)); }
    finally { setLoading(false); }
  }

  async function saveCodexConfig() {
    setLoading(true); setErr(""); setMsg("");
    try {
      await api("/api/settings/codex-config", { method: "PATCH", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ model: codexModel, base_url: codexBaseUrl }) });
      setMsg("Codex-Config gespeichert");
    } catch (e) { setErr(String(e)); }
    finally { setLoading(false); }
  }

  async function saveAppConfig() {
    setLoading(true); setErr(""); setMsg("");
    try {
      await api("/api/config", { method: "PATCH", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          agent: { command: agentCommand, label: agentLabel },
          verify: { enabled: verifyEnabled, test_command: testCommand },
          logging: { max_log_size_mb: maxLogSizeMb, max_log_lines: maxLogLines, cleanup_on_start: cleanupOnStart },
        })
      });
      setMsg("App-Config gespeichert");
    } catch (e) { setErr(String(e)); }
    finally { setLoading(false); }
  }

  const tabs = [
    ["agent", "OpenRouter Key"],
    ["codex", "Codex Modell"],
    ["app", "App & Logging"],
  ];

  return (
    <div className="settings">
      <div className="settings-header">
        <button className="btn back" onClick={onBack}>← Zurück</button>
        <h2>Einstellungen</h2>
      </div>

      {err && <div className="err">{err}</div>}
      {msg && <div className="msg">{msg}</div>}

      <div className="tabs">
        {tabs.map(([id, label]) => (
          <button key={id} className={tab === id ? "active" : ""} onClick={() => setTab(id)}>{label}</button>
        ))}
      </div>

      {tab === "agent" && (
        <div className="settings-panel">
          <h3>OpenRouter API Key</h3>
          <p className="hint">Der Key wird in <code>/opt/100x-engineer/agent.env</code> gespeichert (Mode 600). Er wird nur an den Agenten-Prozess vererbt, nicht an die Web-UI.</p>
          <div className="field">
            <label>OpenRouter API Key</label>
            <div className="input-with-toggle">
              <input
                type={agentKeyVisible ? "text" : "password"}
                value={agentKey}
                onChange={e => setAgentKey(e.target.value)}
                placeholder="sk-or-v1-..."
              />
              <button type="button" className="btn small" onClick={() => setAgentKeyVisible(!agentKeyVisible)}>
                {agentKeyVisible ? "Verbergen" : "Anzeigen"}
              </button>
            </div>
            <button className="btn" onClick={saveAgentEnv} disabled={loading}>Speichern</button>
          </div>
        </div>
      )}

      {tab === "codex" && (
        <div className="settings-panel">
          <h3>Codex Modell & OpenRouter</h3>
          <p className="hint">Die Config liegt in <code>/root/.codex/config.toml</code> im Container. Änderungen sind sofort wirksam (Codex liest die Datei bei jedem Lauf neu).</p>
          <div className="field">
            <label>Modell</label>
            <input value={codexModel} onChange={e => setCodexModel(e.target.value)} placeholder="z.B. anthropic/claude-sonnet-4.5" />
          </div>
          <div className="field">
            <label>OpenRouter Base URL</label>
            <input value={codexBaseUrl} onChange={e => setCodexBaseUrl(e.target.value)} placeholder="https://openrouter.ai/api/v1" />
          </div>
          <button className="btn" onClick={saveCodexConfig} disabled={loading}>Speichern</button>
        </div>
      )}

      {tab === "app" && (
        <div className="settings-panel">
          <h3>Agent & Verifikation</h3>
          <div className="field">
            <label>Agent-Befehl</label>
            <input value={agentCommand} onChange={e => setAgentCommand(e.target.value)} />
            <small>Platzhalter: {brief} = Prompt, {project} = Projektordner</small>
          </div>
          <div className="field">
            <label>Agent-Label (Anzeigename)</label>
            <input value={agentLabel} onChange={e => setAgentLabel(e.target.value)} />
          </div>
          <div className="field checkbox">
            <label>
              <input type="checkbox" checked={verifyEnabled} onChange={e => setVerifyEnabled(e.target.checked)} />
              Verifikation nach Lauf aktivieren
            </label>
          </div>
          <div className="field">
            <label>Test-Kommando (optional)</label>
            <input value={testCommand} onChange={e => setTestCommand(e.target.value)} placeholder="z.B. npm test oder pytest" />
            <small>Wird nach dem Agenten-Lauf ausgeführt. Exit ≠ 0 → needs-work.</small>
          </div>

          <h3 style={{marginTop: 20}}>Logging</h3>
          <div className="field">
            <label>Max. Log-Größe (MB)</label>
            <input type="number" value={maxLogSizeMb} onChange={e => setMaxLogSizeMb(Number(e.target.value))} min="1" max="100" />
          </div>
          <div className="field">
            <label>Max. Log-Zeilen</label>
            <input type="number" value={maxLogLines} onChange={e => setMaxLogLines(Number(e.target.value))} min="100" max="100000" />
          </div>
          <div className="field checkbox">
            <label>
              <input type="checkbox" checked={cleanupOnStart} onChange={e => setCleanupOnStart(e.target.checked)} />
              Logs beim Start rotieren (alte Einträge entfernen)
            </label>
          </div>

          <button className="btn" onClick={saveAppConfig} disabled={loading}>Speichern</button>
        </div>
      )}
    </div>
  );
}