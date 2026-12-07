#!/usr/bin/env bash
# =============================================================================
#  100x-engineer – Inneres Skript (läuft IM LXC-Container)
#  Wird vom Host-Skript über pct exec aufgerufen. Kein Docker, kein root-Server.
# =============================================================================
set -Eeuo pipefail

# 100X-ENGINEER-INNER-VERSION 4

APP_DIR="/opt/100x-engineer"
SRC_DIR="/root/100x-engineer-src"
APP_PORT="${APP_PORT:-8790}"
AGENT_CHOICE="${AGENT_CHOICE:-auto}"
OPENROUTER_KEY="${OPENROUTER_KEY:-}"
MODE="${MODE:-install}"
LOG_FILE="/var/log/100x-engineer-setup.log"

C_RESET=$'\033[0m'; C_INFO=$'\033[34m'; C_OK=$'\033[32m'; C_WARN=$'\033[33m'; C_ERR=$'\033[31m'
msg_info() { echo "${C_INFO}ℹ${C_RESET} $*"; }
msg_ok()   { echo "${C_OK}✓${C_RESET} $*"; }
msg_warn() { echo "${C_WARN}!${C_RESET} $*"; }
msg_error(){ echo "${C_ERR}✗${C_RESET} $*" >&2; }

on_error() {
  local ec=$1 line=$2 cmd=$3 f=1
  msg_error "Fehler im Container – Exit ${ec}, Zeile ${line}"
  msg_error "Befehl: ${cmd}"
  while (( f < ${#FUNCNAME[@]} )); do
    msg_error "  ↳ ${FUNCNAME[$f]}() @ ${BASH_SOURCE[$((f-1))]:-?}:${BASH_LINENO[$((f-1))]:-?}"
    f=$((f+1))
  done
  [ -f "$LOG_FILE" ] && { msg_info "Letzte Logzeilen:"; tail -n 25 "$LOG_FILE" | sed 's/^/    /' >&2; }
  exit "$ec"
}
trap 'on_error $? $LINENO "$BASH_COMMAND"' ERR

msg_info "Installiere Systempakete"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3 python3-venv python3-pip curl ca-certificates gnupg git >/dev/null

if ! command -v node >/dev/null 2>&1 || [ "$(node -v | cut -c2- | cut -d. -f1)" -lt 22 ]; then
  msg_info "Installiere Node.js 22"
  curl -fsSL https://deb.nodesource.com/setup_22.x -o /tmp/nodesource_setup.sh
  bash /tmp/nodesource_setup.sh >/dev/null 2>&1
  apt-get install -y -qq nodejs >/dev/null
  rm -f /tmp/nodesource_setup.sh
fi
msg_ok "Node $(node -v), npm $(npm -v)"

msg_info "Kopiere App nach ${APP_DIR}"
mkdir -p "$APP_DIR"
cp -r "$SRC_DIR/backend" "$SRC_DIR/web" "$SRC_DIR/systemd" "$APP_DIR/"
rm -rf "$APP_DIR/web/node_modules" "$APP_DIR/web/dist"
mkdir -p "$APP_DIR/projects"

msg_info "Python-Umgebung"
# Venv neu erstellen (evtl. kaputtes pip aus vorherigem Versuch entfernen)
rm -rf "$APP_DIR/venv"
python3 -m venv "$APP_DIR/venv"
# Workaround für pip 25.x Bug mit Python 3.13 (open_rich_spinner)
# Erst pip auf Version <25 festpinnen, DANN requirements installieren
"$APP_DIR/venv/bin/pip" install --quiet "pip<25" setuptools wheel
"$APP_DIR/venv/bin/pip" install --quiet -r "$APP_DIR/backend/requirements.txt"

msg_info "Baue Frontend (React/Vite)"
cd "$APP_DIR/web"
npm install --no-audit --no-fund --loglevel=error
npm run build
msg_ok "Frontend gebaut"

  if [ "$MODE" = "update" ]; then
    msg_info "Prüfe bestehenden Agent..."
    if [ "$AGENT_CHOICE" = "codex" ] && command -v codex >/dev/null 2>&1; then
      msg_ok "Codex bereits installiert – überspringe Installation"
    elif [ "$AGENT_CHOICE" = "claude" ] && command -v claude >/dev/null 2>&1; then
      msg_ok "Claude Code bereits installiert – überspringe Installation"
    else
      msg_info "Agent nicht gefunden oder Wechsel erkannt – installiere neu"
    fi
  fi

  msg_info "Richte Agent ein (${AGENT_CHOICE})"
case "$AGENT_CHOICE" in
  claude)
    npm install -g --no-audit --no-fund --loglevel=error @anthropic-ai/claude-code
    msg_ok "Claude Code installiert – Login nötig: pct exec <id> -- claude login"
    ;;
  codex)
    npm install -g --no-audit --no-fund --loglevel=error @openai/codex
    mkdir -p /root/.codex
    cat > /root/.codex/config.toml <<EOF
model_provider = "openrouter"
model = "${CODEX_MODEL:-anthropic/claude-sonnet-4.5}"

[model_providers.openrouter]
name = "OpenRouter"
base_url = "https://openrouter.ai/api/v1"
env_key = "OPENROUTER_API_KEY"
EOF
    if [ -n "$OPENROUTER_KEY" ]; then
      printf 'OPENROUTER_API_KEY=%s\n' "$OPENROUTER_KEY" > /opt/100x-engineer/agent.env
      chmod 600 /opt/100x-engineer/agent.env
      msg_ok "OpenRouter-Key in agent.env abgelegt (mode 600)"
    else
      touch /opt/100x-engineer/agent.env
      chmod 600 /opt/100x-engineer/agent.env
      msg_warn "Kein Key übergeben – OPENROUTER_API_KEY in /opt/100x-engineer/agent.env eintragen:"
      msg_warn "  echo 'OPENROUTER_API_KEY=sk-or-v1-...' > /opt/100x-engineer/agent.env && chmod 600 /opt/100x-engineer/agent.env"
    fi
    # bubblewrap für Codex-Sandbox prüfen
    if ! command -v bwrap >/dev/null 2>&1; then
      msg_info "Installiere bubblewrap für Codex-Sandbox"
      apt-get install -y -qq bubblewrap >/dev/null
    fi
    # Config IMMER auf Codex stellen, auch ohne Key – sonst bliebe claude aktiv.
    "$APP_DIR/venv/bin/python" - <<'PY'
import json, pathlib
p = pathlib.Path("/opt/100x-engineer/config.json")
cfg = json.loads(p.read_text()) if p.exists() else {}
cfg.setdefault("agent", {}).update({
    "command": "codex exec --sandbox workspace-write -c sandbox_workspace_write.network_access=true --skip-git-repo-check {brief}",
    "label": "Codex (OpenRouter)",
})
cfg.setdefault("verify", {}).update({
    "enabled": True, "test_command": "", "screenshot_url": "",
    "viewports": [1440, 1024, 768, 390],
})
p.write_text(json.dumps(cfg, indent=2, ensure_ascii=False))
PY
    msg_ok "Agent-Befehl auf Codex gestellt"
    ;;
  *)
    msg_warn "Kein Agent installiert – später per --agent claude|codex oder manuell"
    ;;
esac

msg_info "Richte systemd-Service ein"
sed "s/--port 8790/--port ${APP_PORT}/" "$APP_DIR/systemd/100x-engineer.service" \
  > "/etc/systemd/system/100x-engineer.service"
systemctl daemon-reload
systemctl enable 100x-engineer >/dev/null 2>&1
systemctl restart 100x-engineer

msg_info "Verifiziere"
for _ in $(seq 1 20); do
  systemctl is-active --quiet 100x-engineer && break
  sleep 1
done
systemctl is-active --quiet 100x-engineer || { journalctl -u 100x-engineer -n 30 --no-pager >&2; exit 1; }
msg_ok "Service aktiv"

code=""
for _ in $(seq 1 20); do
  code="$(curl -s -o /dev/null -w '%{http_code}' -m 4 "http://127.0.0.1:${APP_PORT}/api/health" || true)"
  [ "$code" = "200" ] && break
  sleep 1
done
[ "$code" = "200" ] || { journalctl -u 100x-engineer -n 30 --no-pager >&2; msg_error "HTTP ${code}"; exit 1; }
msg_ok "Web-UI antwortet (HTTP 200)"
msg_info "Räume apt-Cache auf"
apt-get clean
rm -rf /var/lib/apt/lists/*
msg_info "Fertig – 100x-engineer läuft auf Port ${APP_PORT}"