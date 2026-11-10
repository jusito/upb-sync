#!/bin/sh
# UPB Sync: OpenVPN-Hook des Dienstes vpn (plan vpn §5.2 Schritt 3; D435, D436, D510). `up` (--route-up) setzt die Marker
# connected und connected-once und nennt die Zahl der Hostrouten; `down` (--route-pre-down, auch vor einem Neustart
# nach ping-restart, Probe P8) entfernt connected und schreibt die Zeit des Verlusts nach lost-at. OpenVPN hängt an
# `down` weitere Argumente an (Gerät, MTU, Adressen); sie bleiben unbenutzt.
set -eu

RUN_DIR=/run/vpn
LOG=/usr/local/bin/log_vpn_event.sh

# Eigene Zeile auf stderr und nach logs/vpn/ (log_vpn_event.sh).
say() {
    "$LOG" "$1" "$2" || true
}

umask 077
case ${1:-} in
    up)
        routes=0
        while eval "[ -n \"\${route_network_$((routes + 1)):-}\" ]"; do
            routes=$((routes + 1))
        done
        : >"$RUN_DIR/connected-once"
        : >"$RUN_DIR/connected"
        say INFO "vpn_connected routes=$routes"
        ;;
    down)
        rm -f "$RUN_DIR/connected"
        date +%s >"$RUN_DIR/lost-at"
        say WARN vpn_disconnected
        ;;
    *)
        say ERROR vpn_invalid_call
        exit 4
        ;;
esac
