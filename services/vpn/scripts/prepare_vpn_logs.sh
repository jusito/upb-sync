#!/bin/sh
# UPB Sync: One-shot vpn-init vor dem Dienst vpn (D510). Läuft als Dienstnutzer und legt logs/vpn/ an, für die Gruppe
# SYNC_GID schreibbar und mit setgid (2770): vpn läuft als root ohne DAC_OVERRIDE, nur mit dieser Zusatzgruppe, und
# seine Dateien erben so die Gruppe. Bestmöglich wie die Konsolendateien (D175): geht es nicht, eine feste Zeile und
# Exit 0, vpn startet trotzdem und schreibt nur nach stderr. Aufruf: prepare_vpn_logs.sh
set -eu

LOG_DIR=/srv/upb-sync/logs/vpn

if [ ! -L "$LOG_DIR" ] && { [ -d "$LOG_DIR" ] || mkdir "$LOG_DIR" 2>/dev/null; } && chmod 2770 "$LOG_DIR" 2>/dev/null
then
    exit 0
fi
printf '[upb-sync-vpn][WARN] vpn_log_unavailable\n' >&2
