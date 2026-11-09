#!/bin/sh
# UPB Sync: erstes Einrichten des Gerätesyncs (Dienst syncthing-init, plan device-sync §4.1, D393). Läuft als
# SYNC_UID nach su-exec, ohne Netz und ohne Secret. Nur solange das Volume syncthing keine config.xml hat, legt es in
# data/ den Marker .stfolder und die Vorlage .stignore an, jeweils nur, wenn sie fehlen; fremde Dateien bleiben.
set -eu

DATA=/srv/upb-sync/data
VOLUME=/var/syncthing
TEMPLATE=/usr/local/share/upb-sync/stignore

say() {
    printf '[syncthing-init] %s\n' "$1"
}

fail() {
    say "ERROR $1" >&2
    exit 4
}

[ "$#" -eq 0 ] || fail 'call: takes no arguments'

# Leere Liste = Gerätesync aus (D426): keine Marker in data/.
if [ -z "${SYNCTHING_DEVICES:-}" ]; then
    say 'OK disabled: SYNCTHING_DEVICES is empty'
    exit 0
fi

if [ -e "$VOLUME/config/config.xml" ]; then
    say 'OK already set up'
    exit 0
fi

if [ -L "$DATA" ] || [ ! -d "$DATA" ] || [ "$(stat -c %u "$DATA")" != "$(id -u)" ]; then
    fail 'data not writable'
fi

if [ ! -e "$DATA/.stfolder" ] && [ ! -L "$DATA/.stfolder" ]; then
    mkdir -m 0750 "$DATA/.stfolder"
fi

if [ ! -e "$DATA/.stignore" ] && [ ! -L "$DATA/.stignore" ]; then
    rm -f "$DATA/.stignore.tmp-init"
    cp "$TEMPLATE" "$DATA/.stignore.tmp-init"
    mv -f "$DATA/.stignore.tmp-init" "$DATA/.stignore"
fi

say 'OK first setup: markers ready'
