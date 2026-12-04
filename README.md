# ⚙ 100x-engineer

Lokale Web-UI für den **100x-Workflow**: Projekt anlegen, einen Satz Brief
eintippen, Lauf starten – und der Agent arbeitet den Auftrag nach der 100x-Methode
ab (Plan → Build → Polish → Test → Review → Report). Live-Log im Browser, Report
am Ende. Vollständig lokal, kein Cloud-Dienst, keine Weitergabe nach außen.

> Die Methode ist inspiriert vom Open-Source-Skill
> [100x-engineer-skill](https://github.com/DeadInternetStudios/100x-engineer-skill)
> (MIT). Dieses Projekt ist eine eigenständige, lokal gehostete Web-App, die
> dieselbe Vorgehensweise als Prompt an einen Agenten übergibt und die Belege
> (Log, Screenshots, Report) selbst verwaltet.

## Einzeiler-Installation (Proxmox-Host, als root)

```bash
bash -c "$(wget -qLO - https://raw.githubusercontent.com/HatchetMan111/100x-engineer/main/install/100x-engineer.sh)"
```

Optionen direkt hinter dem schließenden Anführungszeichen:

```bash
... " --id 250 --memory 2048 --cores 2 --disk 12
... " --update      # Container aktualisieren
... " --status      # Status + URL anzeigen
... " --uninstall   # Container löschen (fragt nach)
... " --debug       # volles bash -x-Trace
```

Das Skript erzeugt einen **unprivilegierten LXC** (Standard: 2 vCPU, 2 GB RAM,
512 MB Swap, 8 GB Disk), nimmt die **nächste freie CT-ID** und den **Thin-Pool**
(`local-lvm`), installiert Python 3, Node.js 22, die App und den systemd-Service.
Danach prüft es selbst: Service aktiv, `GET /api/health` = HTTP 200, Autostart
gesetzt. Container bekommt `onboot: 1`.

## Web-UI

`http://<container-ip>:8790`

- **Projekte** anlegen (Name genügt, Slug wird erzeugt)
- **Brief** eintippen, Modus wählen, **Lauf starten**
- **Live-Log** per SSE, danach **Report** (`.100x/REPORT.html`) öffnen

## Modi

| Modus | Zweck |
|---|---|
| `100x` | Normal: bauen, polieren, testen, zweites Modell reviewt |
| `100x-mockup` | Schneller erster Eindruck, kein Review |
| `100x-solo` | Alles in einem Chat, ohne Subagenten |
| `100x-overnight` | Langer Lauf, trifft Entscheidungen selbst |
| `100x-judge` | Nur reviewen, nichts Neues bauen |
## Agenten konfigurieren

Welcher Befehl einen Lauf ausführt, steht in
`/opt/100x-engineer/config.json`:

```json
{
  "agent": { "command": "claude -p {brief} --output-format stream-json --verbose", "label": "Claude Code" },
  "verify": { "enabled": true, "test_command": "", "screenshot_url": "", "viewports": [1440, 1024, 768, 390] }
}
```

`{brief}` wird durch den ausgearbeiteten Prompt ersetzt, `{project}` durch den
Projektordner. Der Befehl wird **nicht** über eine Shell ausgeführt, sondern
sauber in Argumente zerlegt – keine Injection über den Brief.

Ohne installierten Agenten startet die App trotzdem, zeigt aber
`Agent: kein Agent gefunden` und jeder Lauf endet mit einer klaren Fehlermeldung
im Log.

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