#!/usr/bin/env bash
# =============================================================================
#  ⚙ 100x-engineer – One-Click-Installer (Proxmox VE)
#  https://github.com/HatchetMan111/100X-Engineer
#
#  Lokale Web-UI für den 100x-Workflow: Projekt anlegen, Brief rein, Lauf
#  starten (Plan → Build → Polish → Test → Review → Report), Live-Log und
#  Report ansehen. Vollständig lokal, kein Cloud-Dienst.
#
#  Architektur im Container: natives Python 3 (FastAPI + uvicorn) + SQLite +
#  React/Vite-Frontend (einmaliger Build beim Install, danach statisch) +
#  ein systemd-Service. Kein Docker nötig.
#
#  Installation (auf dem Proxmox-Host als root):
#    bash -c "$(wget -qLO - https://raw.githubusercontent.com/HatchetMan111/100X-Engineer/main/install/100x-engineer.sh)"
#
#  Mit Optionen (direkt hinter dem schließenden Anführungszeichen):
#    ... " --id 250 --memory 2048 --cores 2
#    ... " --agent codex --openrouter-key sk-or-v1-...
#
#  --agent     auto | claude | codex | none  (Standard: auto = nichts)
#  --openrouter-key  OpenRouter-Key; nur mit --agent codex sinnvoll.
#              Landet in /opt/100x-engineer/agent.env (mode 600).
#
#  --cores     1-32 (Standard: 2)
#  --memory    MB, 512-65536 (Standard: 2048)
#  --swap      MB, 0-65536 (Standard: 512)
#  --rootfs    GB, 4-1024 (Standard: 8)
#
#  --agent none  installiert keinen Agent (nur Web-UI)
#
#  Update / Status / Deinstall / Debug:
#    ... " --update | --status | --uninstall | --debug
#
#  Hinweis: Die Web-UI bindet an 0.0.0.0 und hat KEINE Authentifizierung.
#  Hinter Firewall belassen, nicht aus dem Internet erreichbar machen.
# =============================================================================

set -Eeuo pipefail

# ── Defaults ────────────────────────────────────────────────────────────────
APP_NAME="100x-engineer"
CT_HOSTNAME="100x-engineer"
REPO_URL="https://github.com/HatchetMan111/100X-Engineer"
RAW_URL="${X100E_RAW_URL:-https://raw.githubusercontent.com/HatchetMan111/100X-Engineer/main/install/100x-engineer.sh}"
ONE_LINER="bash -c \"\$(wget -qLO - ${RAW_URL})\""
# Basis-URLs für den Testbetrieb überschreibbar (Standard: GitHub).
RAW_BASE="${X100E_RAW_BASE:-https://raw.githubusercontent.com/HatchetMan111/100X-Engineer/main}"
TARBALL_BASE="${X100E_TARBALL_BASE:-https://codeload.github.com/HatchetMan111/100X-Engineer/tar.gz/refs/heads/main}"
APP_PORT="8790"
DEFAULT_CORES=2
DEFAULT_RAM=2048
DEFAULT_SWAP=512
DEFAULT_DISK=8

CT_ID=""
CT_STORAGE=""
CT_BRIDGE="vmbr0"
CT_IP=""
CT_TEMPLATE=""
WEB_PORT="$APP_PORT"
AGENT_CHOICE="${X100E_AGENT:-auto}"
OPENROUTER_KEY="${OPENROUTER_API_KEY:-}"
MODE="install"
DEBUG=0
ASSUME_YES=0
CT_CORES="${CT_CORES:-$DEFAULT_CORES}"
CT_MEMORY="${CT_MEMORY:-$DEFAULT_RAM}"
CT_SWAP="${CT_SWAP:-$DEFAULT_SWAP}"
CT_ROOTFS="${CT_ROOTFS:-$DEFAULT_DISK}"
UNPRIVILEGED="${UNPRIVILEGED:-1}"
TZ_NAME="${TZ:-Europe/Berlin}"
LOG_FILE="/tmp/${APP_NAME}-install.log"
STAGE_DIR=""

if [ -t 1 ]; then
  C_RESET=$'\033[0m'; C_INFO=$'\033[34m'; C_OK=$'\033[32m'
  C_WARN=$'\033[33m'; C_ERR=$'\033[31m'; C_BOLD=$'\033[1m'
else
  C_RESET=""; C_INFO=""; C_OK=""; C_WARN=""; C_ERR=""; C_BOLD=""
fi

msg_info() { echo "${C_INFO}ℹ${C_RESET} $*"; }
msg_ok()   { echo "${C_OK}✓${C_RESET} $*"; }
msg_warn() { echo "${C_WARN}!${C_RESET} $*"; }
msg_error(){ echo "${C_ERR}✗${C_RESET} $*" >&2; }
die() {
  msg_error "$*"
  if [ -f "${LOG_FILE:-/nonexistent}" ]; then
    msg_info "Letzte Logzeilen (${LOG_FILE}):"
    tail -n 15 "$LOG_FILE" 2>/dev/null | sed 's/^/    /' >&2 || true
  fi
  msg_info "Neu ausführen mit vollem bash -x-Trace:  ${ONE_LINER} --debug"
  exit 1
}

header() {
  echo "${C_BOLD}${APP_NAME} – Proxmox-VE-Installer${C_RESET}"
  echo
}

on_error() {
  local ec=$1 line=$2 cmd=$3 f=1
  msg_error "Installationsfehler – Exit-Code ${ec} in Zeile ${line}"
  msg_error "Fehlgeschlagener Befehl: ${cmd}"
  while (( f < ${#FUNCNAME[@]} )); do
    msg_error "  ↳ ${FUNCNAME[$f]}() @ ${BASH_SOURCE[$((f-1))]:-?}:${BASH_LINENO[$((f-1))]:-?}"
    f=$((f+1))
  done
  if [ -f "$LOG_FILE" ]; then
    msg_info "Letzte Logzeilen (${LOG_FILE}):"
    tail -n 15 "$LOG_FILE" | sed 's/^/    /' >&2 || true
  fi
  if [ -n "${CT_ID:-}" ] && pct status "$CT_ID" &>/dev/null; then
    msg_info "Container-Logs (Setup + Service):"
    pct exec "$CT_ID" -- sh -c '
        tail -n 40 /var/log/100x-engineer-setup.log 2>/dev/null
        echo "--- systemctl status 100x-engineer ---"
        systemctl status 100x-engineer --no-pager 2>/dev/null | head -n 12
        echo "--- journalctl -u 100x-engineer ---"
        journalctl -u 100x-engineer --no-pager 2>/dev/null | tail -n 20
    ' 2>/dev/null | sed 's/^/    /' >&2 || true
    msg_info "Container ${CT_ID} wurde NICHT gelöscht – Inspektion: pct enter ${CT_ID}"
    msg_info "Aufräumen: pct stop ${CT_ID} && pct destroy ${CT_ID} --purge"
  fi
  msg_info "Vollständiges Log: ${LOG_FILE}"
  msg_info "Neu ausführen mit vollem bash -x-Trace:  ${ONE_LINER} --debug"
  exit "$ec"
}
usage() {
  sed -n '3,24p' "$0" | sed 's/^# \{0,1\}//'
  exit 0
}

parse_args() {
  local -a args=("$@")
  if [[ "${0:0:1}" == "-" ]]; then
    args=("$0" "$@")
  fi
  if [[ "${args[0]:-}" == "--" ]]; then
    args=("${args[@]:1}")
  fi

  while [[ ${#args[@]} -gt 0 ]]; do
    case "${args[0]}" in
      --id|-ctid)   CT_ID="${args[1]}"; args=("${args[@]:2}") ;;
      --hostname)   CT_HOSTNAME="${args[1]}"; args=("${args[@]:2}") ;;
      --storage)    CT_STORAGE="${args[1]}"; args=("${args[@]:2}") ;;
      --cores)      CT_CORES="${args[1]}"; args=("${args[@]:2}") ;;
      --memory)     CT_MEMORY="${args[1]}"; args=("${args[@]:2}") ;;
      --swap)       CT_SWAP="${args[1]}"; args=("${args[@]:2}") ;;
      --rootfs)     CT_ROOTFS="${args[1]}"; args=("${args[@]:2}") ;;
      --bridge)     CT_BRIDGE="${args[1]}"; args=("${args[@]:2}") ;;
      --ip)         CT_IP="${args[1]}"; args=("${args[@]:2}") ;;
      --port)       WEB_PORT="${args[1]}"; args=("${args[@]:2}") ;;
      --agent)      AGENT_CHOICE="${args[1]}"; args=("${args[@]:2}") ;;
      --openrouter-key) OPENROUTER_KEY="${args[1]}"; args=("${args[@]:2}") ;;
      --update)     MODE="update"; args=("${args[@]:1}") ;;
      --uninstall)  MODE="uninstall"; args=("${args[@]:1}") ;;
      --status)     MODE="status"; args=("${args[@]:1}") ;;
      --yes|-y)     ASSUME_YES=1; args=("${args[@]:1}") ;;
      --debug)      DEBUG=1; args=("${args[@]:1}") ;;
      --help|-h)    usage ;;
      *)            die "Unbekannte Option: ${args[0]} (--help für Hilfe)" ;;
    esac
  done

  if [ "$DEBUG" -eq 1 ]; then
    set -x
  fi
}

validate_numeric_args() {
  # cores: 1-32
  if ! [[ "$CT_CORES" =~ ^[0-9]+$ ]] || [ "$CT_CORES" -lt 1 ] || [ "$CT_CORES" -gt 32 ]; then
    die "Ungültige CPU-Kerne: $CT_CORES (erlaubt: 1-32)"
  fi
  # memory: 512-65536 MB
  if ! [[ "$CT_MEMORY" =~ ^[0-9]+$ ]] || [ "$CT_MEMORY" -lt 512 ] || [ "$CT_MEMORY" -gt 65536 ]; then
    die "Ungültiger RAM: $CT_MEMORY MB (erlaubt: 512-65536)"
  fi
  # swap: 0-65536 MB
  if ! [[ "$CT_SWAP" =~ ^[0-9]+$ ]] || [ "$CT_SWAP" -lt 0 ] || [ "$CT_SWAP" -gt 65536 ]; then
    die "Ungültiger Swap: $CT_SWAP MB (erlaubt: 0-65536)"
  fi
  # rootfs: 4-1024 GB
  if ! [[ "$CT_ROOTFS" =~ ^[0-9]+$ ]] || [ "$CT_ROOTFS" -lt 4 ] || [ "$CT_ROOTFS" -gt 1024 ]; then
    die "Ungültige Disk: $CT_ROOTFS GB (erlaubt: 4-1024)"
  fi
  # agent choice
  case "$AGENT_CHOICE" in
    auto|claude|codex|none) ;;
    *) die "Unbekannter Agent: $AGENT_CHOICE (erlaubt: auto|claude|codex|none)" ;;
  esac
}

trap 'on_error $? $LINENO "$BASH_COMMAND"' ERR

require_host_prereqs() {
  local missing=()
  for tool in pct pveam pvesm pvesh; do
    command -v "$tool" >/dev/null 2>&1 || missing+=("$tool")
  done
  (( ${#missing[@]} == 0 )) || die "Fehlende Werkzeuge auf dem Proxmox-Host: ${missing[*]}"
  # X100E_ASSUME_ROOT=1 erlaubt den Mock-Test ohne echten root-Container.
  [ "$EUID" -eq 0 ] || [ "${X100E_ASSUME_ROOT:-0}" = "1" ] || die "Bitte als root ausführen."
}

find_ct_by_hostname() {
  # `pct list` enthält KEINEN Hostnamen – deshalb über `pct config` pro Container.
  local id
  for id in $(pct list 2>/dev/null | awk 'NR>1 {print $1}'); do
    if pct config "$id" 2>/dev/null | awk -F': ' '/^hostname:/{print $2}' | grep -qx "$CT_HOSTNAME"; then
      echo "$id"; return
    fi
  done
}
next_free_ctid() {
  if [ -n "$CT_ID" ]; then echo "$CT_ID"; return; fi
  pvesh get /cluster/nextid 2>/dev/null || {
    local max
    max=$(pct list 2>/dev/null | awk 'NR>1 {print $1}' | sort -n | tail -1)
    echo $(( ${max:-100} + 1 ))
  }
}

# Bevorzugt Thin-Pools (local-lvm) statt dir-Storages: neue Container landen
# automatisch auf dem großen Pool, nie auf der Host-Root-Platte.
pick_storage() {
  if [ -n "$CT_STORAGE" ]; then echo "$CT_STORAGE"; return; fi
  # Wichtig: Der Typ eines Thin-Pools ist "lvmthin" (nicht "thin") – deshalb
  # /thin/ statt ==thin, sonst landet alles auf der dir-Storage "local".
  local name
  name="$(pvesm status 2>/dev/null | awk 'NR>1 && $3=="active" && $2 ~ /thin/ {print $1; exit}')"
  [ -n "$name" ] || name="$(pvesm status 2>/dev/null | awk 'NR>1 && $3=="active" && $2=="dir" {print $1; exit}')"
  if [ -z "$name" ]; then
    msg_error "Kein aktiver Storage (Typ thin/dir) gefunden. Verfügbare Storages:"
    pvesm status 2>/dev/null | sed 's/^/    /' >&2 || true
    die "Bitte Storage explizit angeben: --storage <name>"
  fi
  echo "$name"
}

pick_template() {
  local arch ref
  arch="$(dpkg --print-architecture 2>/dev/null || echo amd64)"
  ref="$(pveam list local 2>/dev/null \
        | grep -oE "vztmpl/debian-1[23]-standard[^ ]*_${arch}\.tar\.zst" \
        | sort -rV | head -1 || true)"
  if [ -z "$ref" ]; then
    msg_info "Kein passendes Debian-Template vorhanden – lade herunter"
    pveam download local "debian-13-standard_${arch}.tar.zst" >/dev/null 2>&1 || true
    ref="$(pveam list local 2>/dev/null \
          | grep -oE "vztmpl/debian-1[23]-standard[^ ]*_${arch}\.tar\.zst" \
          | sort -rV | head -1 || true)"
  fi
  [ -n "$ref" ] || die "Kein Debian-Template gefunden (pveam download local …)"
  echo "local:$ref"
}

verify_ct_started() {
  local id=$1 status
  status="$(pct status "$id" 2>/dev/null | awk '{print $2}')"
  [ "$status" = "running" ] || die "Container $id läuft nicht (Status: ${status:-unbekannt})"
  msg_ok "Container $id läuft"
}

wait_ct_network() {
  local id=$1
  for _ in $(seq 1 30); do
    if pct exec "$id" -- getent hosts deb.debian.org >/dev/null 2>&1; then
      msg_ok "Netz im Container erreichbar"
      return 0
    fi
    sleep 2
  done
  die "Container $id bekommt keinen Netzwerkzugang (DNS/DHCP prüfen)"
}
do_status() {
  local id ip
  id="$(find_ct_by_hostname)"
  if [ -z "$id" ]; then msg_warn "Kein Container '$CT_HOSTNAME' vorhanden"; exit 0; fi
  echo "Container: $id"
  pct status "$id" || true
  ip="$(pct exec "$id" -- hostname -I 2>/dev/null | awk '{print $1}')"
  echo "IP: ${ip:-unbekannt}"
  echo "Web-UI: http://${ip:-<ip>}:$WEB_PORT"
  pct exec "$id" -- systemctl is-active 100x-engineer 2>/dev/null || true
}

do_uninstall() {
  local id
  id="$(find_ct_by_hostname)"
  [ -n "$id" ] || die "Kein Container '$CT_HOSTNAME' vorhanden"
  if [ "$ASSUME_YES" -ne 1 ]; then
    read -r -p "Container $id ($APP_NAME) wirklich löschen? [j/N] " reply
    case "$reply" in j|ja|J|Ja|YES|yes|y) ;; *) echo "Abbruch."; exit 0 ;; esac
  fi
  pct stop "$id" >/dev/null 2>&1 || true
  pct destroy "$id" || die "Container $id konnte nicht gelöscht werden"
  msg_ok "Container $id gelöscht"
}

do_install() {
  local existing ctid storage template
  existing="$(find_ct_by_hostname)"
  if [ -n "$existing" ]; then
    msg_info "Container '$CT_HOSTNAME' existiert bereits ($existing) – Update-Modus"
    MODE="update"
    CT_ID="$existing"
  fi

  ctid="${CT_ID:-$(next_free_ctid)}"
  CT_ID="$ctid"
  storage="$(pick_storage)"
  [ -n "$storage" ] || die "Storage-Erkennung lieferte leeren Namen – bitte --storage <name> setzen"
  template="${CT_TEMPLATE:-$(pick_template)}"

  if [ "$MODE" = "update" ]; then
    msg_info "Aktualisiere Container $ctid"
  else
    msg_info "Erstelle Container $ctid (Storage: $storage)"
    pct create "$ctid" "$template" \
      --hostname "$CT_HOSTNAME" \
      --cores "$CT_CORES" \
      --memory "$CT_MEMORY" \
      --swap "$CT_SWAP" \
      --rootfs "${storage}:${CT_ROOTFS}" \
      --net0 "name=eth0,bridge=${CT_BRIDGE},ip=${CT_IP:-dhcp},firewall=0" \
      --features "nesting=1,keyctl=1" \
      --unprivileged "$UNPRIVILEGED" \
      --onboot 1 \
      --start 1 \
      --description "100x-engineer - lokale Web-UI fuer den 100x-Workflow (Port ${WEB_PORT})" \
      --tags "100x-engineer" || die "pct create fehlgeschlagen"
    msg_ok "Container $ctid erstellt"
  fi

  verify_ct_started "$ctid"
  wait_ct_network "$ctid"
  msg_info "Lade Skripte"
  STAGE_DIR="$(mktemp -d)"
  stage="$STAGE_DIR"
  trap 'rm -rf "${STAGE_DIR:-}"' EXIT

  # jsDelivr zuerst: raw.githubusercontent.com hängt bei neuen Commits
  # minutenlang am CDN-Cache und liefert dann eine veraltete inner.sh.
  local ok=0 base
  for base in "https://cdn.jsdelivr.net/gh/HatchetMan111/100X-Engineer@main" \
              "https://raw.githubusercontent.com/HatchetMan111/100X-Engineer/main"; do
    if wget -qLO "$stage/inner.sh" "$base/install/100x-engineer-inner.sh" 2>/dev/null; then
      if grep -q "100X-ENGINEER-INNER-VERSION" "$stage/inner.sh"; then
        ok=1; break
      fi
    fi
  done
  [ "$ok" -eq 1 ] || die "Konnte 100x-engineer-inner.sh nicht laden (GitHub + jsDelivr fehlgeschlagen)"
  # Der Host übergibt AGENT_CHOICE – ein altes inner.sh ignoriert das still.
  if [ "$AGENT_CHOICE" != "auto" ] && ! grep -q "AGENT_CHOICE" "$stage/inner.sh"; then
    die "Geladenes inner.sh unterstützt --agent noch nicht (CDN-Lag). Bitte in 1–2 Minuten erneut versuchen."
  fi

  local tarball="$stage/src.tar.gz"
  ok=0
  # Cache-Buster: codeload/CDN liefern sonst minutenlang den alten Stand.
  local cb; cb="cb=$(date +%s)"
  for base in "${TARBALL_BASE}?${cb}" \
              "https://codeload.github.com/HatchetMan111/100X-Engineer/tar.gz/refs/heads/main?${cb}" \
              "https://github.com/HatchetMan111/100X-Engineer/archive/refs/heads/main.tar.gz?${cb}"; do
    if wget -qO "$tarball" "$base" 2>/dev/null && tar -tzf "$tarball" >/dev/null 2>&1; then
      ok=1; break
    fi
  done
  [ "$ok" -eq 1 ] || die "Konnte Quellcode nicht von GitHub laden"

  msg_info "Übertrage Dateien in Container $ctid"
  local work app_tar
  work="$(mktemp -d)"
  tar -xzf "$tarball" -C "$work" --strip-components=1 || die "Entpacken fehlgeschlagen"
  rm -rf "$work/.git"
  [ -d "$work/backend" ] || die "Entpackter Tarball ohne backend/ – falsches Repo/Branch?"

  # Alles als EINEN Tarball in den Container schieben und dort entpacken.
  app_tar="$stage/app.tar.gz"
  tar -czf "$app_tar" -C "$work" backend web systemd || die "App-Tarball fehlgeschlagen"
  pct push "$ctid" "$app_tar" /root/100x-engineer-app.tar.gz --perms 0644 >/dev/null
  pct exec "$ctid" -- mkdir -p /root/100x-engineer-src >/dev/null
  pct exec "$ctid" -- tar -xzf /root/100x-engineer-app.tar.gz -C /root/100x-engineer-src >/dev/null
  pct push "$ctid" "$stage/inner.sh" /root/100x-engineer-inner.sh --perms 0700 >/dev/null

  msg_info "Führe Installation im Container aus"
  if ! pct exec "$ctid" -- env \
      APP_PORT="$WEB_PORT" \
      AGENT_CHOICE="$AGENT_CHOICE" \
      OPENROUTER_KEY="$OPENROUTER_KEY" \
      TZ="$TZ_NAME" \
      bash -c "set -o pipefail; bash /root/100x-engineer-inner.sh 2>&1 | tee /var/log/100x-engineer-setup.log"
  then
    msg_error "Inneres Skript fehlgeschlagen – Details siehe oben"
    [ "$DEBUG" -eq 1 ] || msg_error "Erneut mit --debug starten für bash -x"
    exit 1
  fi

  verify_installation "$ctid"
  local ip
  ip="$(pct exec "$ctid" -- hostname -I 2>/dev/null | awk '{print $1}')"
  echo
  msg_ok "Fertig."
  echo
  echo "  Web-UI:    http://${ip:-<container-ip>}:$WEB_PORT"
  echo "  API:       http://${ip:-<container-ip>}:$WEB_PORT/api/health"
  echo "  Projekt:   $REPO_URL"
  echo "  Container: $ctid  (Hostname: $CT_HOSTNAME)"
  echo "  Logs:      pct exec $ctid -- journalctl -u 100x-engineer -n 30"
  echo
  msg_warn "Die Web-UI hat KEINE Authentifizierung und bindet an 0.0.0.0."
  msg_warn "Nicht aus dem Internet erreichbar machen."
  echo
}

verify_installation() {
  local id=$1
  msg_info "Verifiziere Installation"

  if ! pct exec "$id" -- systemctl is-active --quiet 100x-engineer; then
    msg_error "Service 100x-engineer läuft nicht"
    pct exec "$id" -- journalctl -u 100x-engineer -n 30 --no-pager >&2 || true
    die "Verifikation fehlgeschlagen"
  fi
  msg_ok "Service 100x-engineer ist aktiv"

  local code="" _
  for _ in $(seq 1 20); do
    code="$(pct exec "$id" -- curl -s -o /dev/null -w '%{http_code}' -m 4 "http://127.0.0.1:$WEB_PORT/api/health" 2>/dev/null || true)"
    [ "$code" = "200" ] && break
    sleep 1
  done

  if [ "$code" = "200" ]; then
    msg_ok "Web-UI antwortet (HTTP 200 auf Port $WEB_PORT)"
  else
    msg_error "Web-UI antwortet nicht (HTTP ${code:-keine Antwort})"
    pct exec "$id" -- journalctl -u 100x-engineer -n 30 --no-pager >&2 || true
    die "Verifikation fehlgeschlagen"
  fi

  if pct exec "$id" -- systemctl is-enabled --quiet 100x-engineer 2>/dev/null; then
    msg_ok "Service ist für Autostart aktiviert (reboot-sicher)"
  else
    msg_warn "Service ist NICHT für Autostart aktiviert"
  fi
}

main() {
  header
  parse_args "$@"
  require_host_prereqs

  validate_numeric_args

  case "$MODE" in
    status)    do_status; exit 0 ;;
    uninstall) do_uninstall; exit 0 ;;
  esac

  do_install
}

main "$@"