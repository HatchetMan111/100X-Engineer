# ⚙ 100x-engineer

Lokale Web-UI für den **100x-Workflow**: Projekt anlegen, einen Satz schreiben,
Lauf starten – und der Agent arbeitet den Auftrag nach der 100x-Methode ab
(Plan → Build → Polish → Test → Review → Report). Live-Log im Browser, Report am
Ende. Vollständig lokal, kein Cloud-Dienst.

> Die Methode ist inspiriert vom Open-Source-Skill
> [100x-engineer-skill](https://github.com/DeadInternetStudios/100x-engineer-skill)
> (MIT). Dieses Projekt ist eine eigenständige, lokal gehostete Web-App, die
> dieselbe Vorgehensweise als Prompt an einen Agenten übergibt und die Belege
> (Log, Screenshots, Report) selbst verwaltet.

---

## Installation (Proxmox-Host, als root)

```bash
bash -c "$(wget -qLO - https://raw.githubusercontent.com/HatchetMan111/100X-Engineer/main/install/100x-engineer.sh)"
```

Optionen direkt hinter dem schließenden Anführungszeichen:

```bash
... " --id 250 --memory 2048 --cores 2 --rootfs 12
... " --agent codex --openrouter-key sk-or-v1-...
... " --agent none      # keinen Agent installieren
... " --update      # Container aktualisieren
... " --status      # Status + URL anzeigen
... " --uninstall   # Container löschen (fragt nach)
... " --debug       # volles bash -x-Trace
```

Parameter-Validierung:
- `--cores`: 1-32
- `--memory`: 512-65536 MB
- `--swap`: 0-65536 MB
- `--rootfs`: 4-1024 GB
- `--agent`: auto | claude | codex | none

Das Skript erzeugt einen **unprivilegierten LXC** (Standard: 2 vCPU, 2 GB RAM,
512 MB Swap, 8 GB Disk), nimmt die **nächste freie CT-ID** und den **Thin-Pool**
(`local-lvm`), installiert Python 3, Node.js 22, die App und den systemd-Service.
Danach prüft es selbst: Service aktiv, `GET /api/health` = HTTP 200, Autostart
gesetzt. Der Container bekommt `onboot: 1`.

**Der Installer installiert bewusst kein Modell mit.** Ohne `--agent` läuft die
App, aber jeder Lauf endet mit „Agenten-Befehl nicht gefunden". Siehe
[Schritt 1](#schritt-1--agent-einrichten-einmalig).

Am Ende steht die Adresse da, zum Beispiel:

```
Web-UI:    http://10.120.1.179:8790
Container: 113  (Hostname: 100x-engineer)
```
---

## Benutzung

### Schritt 1 – Agent einrichten (einmalig)

Die App denkt nicht selbst. Sie startet bei jedem Lauf einen **Agenten**, und der
Agent braucht ein Modell. Drei Wege:

**A) OpenRouter (kein Abo, ein Key)** – empfohlen, wenn du schon einen
OpenRouter-Key hast. Der Installer richtet Codex + OpenRouter ein:

```bash
bash -c "$(wget -qLO - https://raw.githubusercontent.com/HatchetMan111/100X-Engineer/main/install/100x-engineer.sh)" \
  --agent codex --openrouter-key sk-or-v1-DEINKEY
```

Der Key landet in `/opt/100x-engineer/agent.env` (mode 600) und wird nur an den
Agenten-Prozess vererbt, nicht an die Web-UI. Kosten entstehen pro Lauf im
OpenRouter-Konto.

**B) Claude-Abo** – Claude Code installieren und einloggen:

```bash
pct exec 113 -- npm install -g @anthropic-ai/claude-code
pct exec 113 -- claude login
```

**C) Später manuell** – Agent nachträglich installieren, dann in
`/opt/100x-engineer/config.json` den Befehl anpassen.

Danach prüfen, ob die App ihn sieht:

```bash
curl -s http://10.120.1.179:8790/api/health
# {"ok":true,"app":"100x-engineer","agent":"/usr/bin/codex"}
```

Der Pfad kann abweichen (`/usr/local/bin/claude` o. ä.) – wichtig ist, dass
`agent` nicht `null` ist.

Steht dort `"agent":null`, fehlt der Agent noch – die App läuft trotzdem, aber
jeder Lauf endet mit `Agenten-Befehl nicht gefunden: …`.

### Schritt 2 – Web-UI öffnen

`http://<container-ip>:8790` im Browser. Links die Projektliste, rechts der
Arbeitsbereich.

### Schritt 3 – Projekt anlegen

Name in das Feld unter **Projekte** tippen, `+` drücken. Fertig – der Slug und
der Projektordner werden automatisch erzeugt. Ein Projekt ist der Ort, in dem der
Agent arbeitet; mehrere Projekte bleiben getrennt.

### Schritt 4 – Brief schreiben

Den Auftrag in das Textfeld tippen. Ein Satz reicht, aber je genauer, desto
besser. Der Agent bekommt daraus einen vollständigen Auftrag (Ziel, Regeln, die
sechs Eigenschaften pro Block, die acht Schritte, die harte Prüfung).

Beispiel:

> Ein Rechner für die Werkstatt: Materialkosten, Arbeitszeit und Stundensatz
> eingeben, Ergebnis als Angebot mit Mehrwertsteuer anzeigen. Auf dem Handy
> bedienbar, PDF-Export.

Gut sind drei Dinge im Brief: **was** gebaut wird, **für wen**, und **was nicht
brechen darf** (z. B. „Beträge immer auf zwei Dezimalen, nie 12,5 statt 12,50").

### Schritt 5 – Lauf starten

Modus wählen, **Lauf starten**. Der Lauf läuft im Hintergrund weiter, auch wenn
der Browser zu ist.

### Schritt 6 – Live-Log lesen

Beim Starten eines Laufs öffnet sich das Log und wächst live mit (SSE). Darin
steht der ausgearbeitete Prompt und alles, was der Agent ausgibt. Die Punkte in
der Liste zeigen den Stand: **gelb** = läuft, **grün** = fertig, **rot** =
Fehler.

### Schritt 7 – Report öffnen

Steht ein Report bereit, erscheint oben **Report ↗**. Er liegt zusätzlich im
Projektordner als `.100x/REPORT.html` und enthält den Moment, den Test, die
Ergebnisse und die offenen Punkte.

Hat der Agent Bilder unter `.100x/screens/` abgelegt, erscheinen sie unter dem
Log als **Screenshots** – anklickbar in voller Größe. Die Bilder werden aus dem
Projektordner gelesen, nicht aus dem Report.

### Modi

| Modus | Zweck |
|---|---|
| `100x` | Normal: bauen, polieren, testen, zweites Modell reviewt |
| `100x-mockup` | Schneller erster Eindruck, kein Review |
| `100x-solo` | Alles in einem Chat, ohne Subagenten |
| `100x-overnight` | Langer Lauf, trifft Entscheidungen selbst |
| `100x-judge` | Nur reviewen, nichts Neues bauen |

### Was die Anzeigen bedeuten

| Anzeige | Bedeutung |
|---|---|
| `running` | Lauf läuft noch |
| `done` + `ready` | Fertig, Exit 0, Report liegt vor |
| `done` + `fine` | Fertig, Exit 0, aber kein Report erzeugt |
| `done` + `needs-work` | Fehler oder Exit ≠ 0 – Grund steht im Log |
| `Agent: kein Agent gefunden` | Agent fehlt (Schritt 1) |

### Typische Fehler

| Meldung | Ursache / Lösung |
|---|---|
| `Agenten-Befehl nicht gefunden: claude` | Agent nicht installiert → Schritt 1 |
| `Agenten-Befehl nicht gefunden: codex` | `--agent codex` beim Install vergessen |
| `OAUTH / 401` im Log | OpenRouter-Key fehlt/falsch → `agent.env` prüfen |
| `Projekt nicht gefunden` | Projekt wurde gelöscht, Seite neu laden |
| Log bleibt leer | Agent startet nicht; Befehl in der Config prüfen |
| `Kein Report vorhanden` | Agent hat kein `.100x/REPORT.html` geschrieben |

---

## Konfiguration

`/opt/100x-engineer/config.json`:

```json
{
  "agent": {
    "command": "codex exec --sandbox workspace-write -c sandbox_workspace_write.network_access=true --skip-git-repo-check {brief}",
    "label": "Codex (OpenRouter)",
    "env": {}
  },
  "verify": { "enabled": true, "test_command": "", "screenshot_url": "", "viewports": [1440, 1024, 768, 390] }
}
```

`{brief}` wird durch den ausgearbeiteten Prompt ersetzt, `{project}` durch den
Projektordner. Der Befehl wird **nicht** über eine Shell ausgeführt, sondern
sauber in Argumente zerlegt – keine Injection über den Brief.

**Secrets** gehören nicht in die Config, sondern in
`/opt/100x-engineer/agent.env`:

```
OPENROUTER_API_KEY=sk-or-v1-...
```

Eine `KEY=VALUE`-Zeile pro Variable, `#` für Kommentare. Die Datei wird bei jedem
Lauf gelesen und nur an den Agenten vererbt.

`verify.test_command` ist optional: wird ein Test-Befehl eingetragen, läuft er
nach dem Agenten und ein Nicht-Null-Exit macht den Lauf zu `needs-work`.

## Update / Deinstall

```bash
# Update (holt den Code neu, baut Frontend neu, startet Service neu)
... " --update

# Deinstall
... " --uninstall
```

Alternativ im Container:

```bash
pct exec 113 -- bash -c 'cd /opt/100x-engineer/web && npm install && npm run build && systemctl restart 100x-engineer'
```

## Architektur

```
Host (Proxmox)
 └─ LXC 113 (unprivilegiert, onboot=1)
     ├─ FastAPI + uvicorn  (Port 8790, 0.0.0.0)
     ├─ SQLite             (/opt/100x-engineer/app.db)
     ├─ React/Vite-Frontend (statisch aus web/dist)
     └─ systemd: 100x-engineer.service (Restart=always)
```

## Sicherheit

Die Web-UI hat **keine Authentifizierung** und bindet an `0.0.0.0`. Sie ist für
das Heimlabor gedacht. Nicht aus dem Internet erreichbar machen; Zugriff nur aus
dem LAN oder über VPN.

## Lizenz

MIT – siehe [LICENSE](LICENSE).

---

## Troubleshooting

### Agent startet nicht / `Agenten-Befehl nicht gefunden`

1. Prüfen ob Agent installiert ist:
   ```bash
   pct exec 113 -- which codex
   # oder
   pct exec 113 -- which claude
   ```
2. Falls nicht: Neu installieren mit `--agent codex` oder `--agent claude`
3. Bei Codex: `bubblewrap` muss installiert sein (Installer macht das automatisch)

### OpenRouter 401 / 403 Fehler

- Key in `/opt/100x-engineer/agent.env` prüfen (muss `sk-or-v1-...` sein, ca. 73 Zeichen)
- Key neu setzen:
  ```bash
  pct exec 113 -- bash -c 'printf "OPENROUTER_API_KEY=%s\n" "sk-or-v1-DEINKEY" > /opt/100x-engineer/agent.env && chmod 600 /opt/100x-engineer/agent.env'
  ```
- Key-Status in der Web-UI prüfen (neben Agent-Name): `ok` / `placeholder` / `missing`

### Container startet nicht / `pct create` fehlgeschlagen

- Storage prüfen: `pvesm status` – `local-lvm` muss `active` sein
- Template prüfen: `pveam list local` – Debian 12/13 muss vorhanden sein
- Netzwerk: Bridge `vmbr0` muss existieren, DHCP muss laufen

### Web-UI nicht erreichbar nach Reboot

```bash
pct exec 113 -- systemctl status 100x-engineer
pct exec 113 -- journalctl -u 100x-engineer -n 50
```
- Port 8790 in Container-Firewall offen? (`pct exec 113 -- nft list ruleset`)

### Logs wachsen unkontrolliert

- Log-Rotation ist aktiv (Standard: 5 MB / 10.000 Zeilen)
- Config anpassen in `/opt/100x-engineer/config.json` → `logging`
- Manuell rotieren: `pct exec 113 -- systemctl restart 100x-engineer`

### Codex `bubblewrap` Warnung

```bash
pct exec 113 -- apt-get install -y bubblewrap
```
Der Installer installiert das automatisch, falls fehlend.

### Model-Wechsel bei Codex/OpenRouter

Datei `/root/.codex/config.toml` im Container bearbeiten:
```toml
model = "openai/gpt-5-mini"
# oder
model = "google/gemini-2.5-pro"
```
Kein Neustart nötig – Codex liest die Datei bei jedem Lauf neu.

### Config-Änderungen werden nicht wirksam

Die Config wird per mtime überwacht – Änderungen an `/opt/100x-engineer/config.json` sind sofort aktiv (kein Neustart nötig).

---

## Modell wählen (Codex + OpenRouter)

`/root/.codex/config.toml` im Container:

```toml
model_provider = "openrouter"
model = "anthropic/claude-sonnet-4.5"
```

Für ein günstigeres Modell die Zeile `model` ersetzen, z. B.
`openai/gpt-5-mini`, `google/gemini-2.5-pro` oder `deepseek/deepseek-chat`.
Danach nichts neu starten – Codex liest die Datei bei jedem Lauf.

Grenzen des Modells beachten: sehr kleine Modelle halten die 100x-Struktur
(acht Schritte, sechs Eigenschaften) oft nicht durch und liefern dann lieber
schnell etwas Hübsches statt etwas Geprüftem.
