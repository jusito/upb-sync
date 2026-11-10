#!/bin/sh
# UPB Sync: eine eigene Zeile des Dienstes vpn (D436, D510). Schreibt `[upb-sync-vpn][<stufe>] <ereignis>` auf stderr
# und mit UTC-Zeit nach logs/vpn/console-<JJJJ-MM-TT>.log, höchstens LIMIT Bytes je Tag samt Schlusszeile, Dateien
# älter als KEEP_DAYS Tage gelöscht (wie D175, D211). Nur feste Wörter, Zähler und Sekunden: sonst Exit 4. Fehlt der
# Ordner oder ist er nicht beschreibbar, meldet es das einmal je Container und schreibt weiter nur auf stderr.
# Aufruf: log_vpn_event.sh INFO|WARN|ERROR <ereignis>
set -eu

LOG_DIR=/srv/upb-sync/logs/vpn
RUN_DIR=/run/vpn
LIMIT=4194304
KEEP_DAYS=14

PREFIX='[upb-sync-vpn]'

invalid_call() {
    line="${PREFIX}[ERROR] vpn_invalid_call"
    printf '%s\n' "$line" >&2
    append || unavailable
    exit 4
}

unavailable() {
    [ ! -e "$RUN_DIR/log-unavailable" ] || return 0
    : >"$RUN_DIR/log-unavailable" 2>/dev/null || true
    printf '%s[WARN] vpn_log_unavailable\n' "$PREFIX" >&2
}

# Löscht console-<datum>.log älter als KEEP_DAYS Tage, nur im eigenen Ordner, nur reguläre Dateien.
rotate() {
    cutoff=$(date -u -d "@$(($(date +%s) - KEEP_DAYS * 86400))" +%Y%m%d) || return 1
    for old in "$LOG_DIR"/console-????-??-??.log; do
        if [ ! -f "$old" ] || [ -L "$old" ]; then continue; fi
        day=${old##*/console-}
        day=${day%.log}
        case $day in [0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]) ;; *) continue ;; esac
        digits=$(printf '%s' "$day" | tr -d -)
        [ "$digits" -ge "$cutoff" ] || rm -f "$old" || return 1
    done
}

# Hängt die Zeile an; Rückgabe 1 bei jedem Fehler. Die Datei ist 0640, damit die Gruppe des Ordners sie lesen kann.
append() {
    [ -d "$LOG_DIR" ] && [ ! -L "$LOG_DIR" ] || return 1
    stamp=$(date -u +%Y-%m-%dT%H:%M:%SZ) || return 1
    file="$LOG_DIR/console-${stamp%%T*}.log"
    [ ! -L "$file" ] || return 1
    if [ ! -e "$file" ]; then
        rotate || return 1
        size=0
    else
        [ -f "$file" ] || return 1
        size=$(wc -c <"$file") || return 1
        ! tail -n 1 "$file" | grep -q ' vpn_log_truncated$' || return 0
    fi
    entry="$stamp $line"
    closing="$stamp ${PREFIX}[WARN] vpn_log_truncated"
    [ $((size + ${#closing} + 1)) -le "$LIMIT" ] || return 0
    [ $((size + ${#entry} + ${#closing} + 2)) -le "$LIMIT" ] || entry=$closing
    (umask 027 && printf '%s\n' "$entry" >>"$file") || return 1
}

[ "$#" -eq 2 ] || invalid_call
case $1 in INFO | WARN | ERROR) ;; *) invalid_call ;; esac
case $2 in '' | ' '* | *' ' | *'  '* | *[!a-z0-9_=\ ]*) invalid_call ;; esac
line="${PREFIX}[$1] $2"
printf '%s\n' "$line" >&2
append || unavailable
