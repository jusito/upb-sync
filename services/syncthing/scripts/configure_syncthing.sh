#!/bin/sh
# UPB Sync: Abgleich der Syncthing-Konfiguration mit SYNCTHING_DEVICES (plan device-sync §5.3, D394, D395). Nur von
# start_syncthing.sh aufgerufen, während die vorläufige Instanz pausiert läuft. Jede Änderung über die offizielle CLI;
# Adresse und API-Schlüssel liest sie aus config.xml. Ändert paused nur beim Anlegen (pausiert). Ausgabe: feste
# Zeilen, Geräte-IDs und Zähler.
set -eu

DATA=/srv/upb-sync/data

FOLDER=upb-sync
LABEL='UPB Sync'
changes=0

say() {
    printf '[syncthing] %s\n' "$1"
}

fail() {
    say "ERROR $2" >&2
    exit "$1"
}

cli() {
    env -u STGUIADDRESS syncthing cli "$@" </dev/null
}

listed() {
    printf '%s\n' "$1" | grep -qxF -- "$2"
}

changed() {
    changes=$((changes + 1))
    say "changed: $1"
}

# SYNCTHING_DEVICES als "ID|Name" je Wort; validate-env prüft die Liste vollständig, hier nur die zweite Linie.
read_devices() {
    devices=''
    count=0
    for entry in $(printf '%s' "${SYNCTHING_DEVICES:-}" | tr ',' ' '); do
        id=${entry##*=}
        name=''
        case "$entry" in *=*) name=${entry%=*} ;; esac
        case "$id" in *[!A-Z2-7-]*) fail 4 'SYNCTHING_DEVICES: not a list of device IDs' ;; esac
        case "$name" in *[!A-Za-z0-9._-]*) fail 4 'SYNCTHING_DEVICES: not a list of device IDs' ;; esac
        [ "${#id}" -eq 63 ] || fail 4 'SYNCTHING_DEVICES: not a list of device IDs'
        [ "$id" != "$own" ] || fail 4 "SYNCTHING_DEVICES: contains the server's own ID"
        devices="$devices $id|$name"
        count=$((count + 1))
    done
}

# Setzt eine Eigenschaft des Ordners nur, wenn sie abweicht.
set_folder() {
    current=$(cli config folders "$FOLDER" "$1" get) || fail 1 "syncthing cli failed: get folder $1"
    if [ "$current" != "$2" ]; then
        cli config folders "$FOLDER" "$1" set "$2" || fail 1 "syncthing cli failed: set folder $1"
        changed "folder $1"
    fi
}

set_option() {
    current=$(cli config options "$1" get) || fail 1 "syncthing cli failed: get option $1"
    if [ "$current" != "$2" ]; then
        cli config options "$1" set -- "$2" || fail 1 "syncthing cli failed: set option $1"
        changed "option $1"
    fi
}

reconcile_folder() {
    folders=$(cli config folders list) || fail 1 'syncthing cli failed: list folders'
    if ! listed "$folders" "$FOLDER"; then
        cli config folders add --id "$FOLDER" --label "$LABEL" --path "$DATA" --paused \
            || fail 1 'syncthing cli failed: add folder'
        changed 'folder added (paused)'
    fi
    set_folder type sendonly
    set_folder path "$DATA"
    set_folder label "$LABEL"
    set_folder ignore-perms true
}

reconcile_devices() {
    known=$(cli config devices list) || fail 1 'syncthing cli failed: list devices'
    wanted=$(for device in $devices; do printf '%s\n' "${device%%|*}"; done)
    for id in $known; do
        if [ "$id" != "$own" ] && ! listed "$wanted" "$id"; then
            cli config devices "$id" delete || fail 1 'syncthing cli failed: delete device'
            changed "device removed: $id"
        fi
    done
    shared=$(cli config folders "$FOLDER" devices list) || fail 1 'syncthing cli failed: list shares'
    for device in $devices; do
        id=${device%%|*}
        name=${device#*|}
        if ! listed "$known" "$id"; then
            if [ -n "$name" ]; then
                cli config devices add --device-id "$id" --name "$name" --paused \
                    || fail 1 'syncthing cli failed: add device'
            else
                cli config devices add --device-id "$id" --paused || fail 1 'syncthing cli failed: add device'
            fi
            changed "device added: $id"
        elif [ -n "$name" ]; then
            current=$(cli config devices "$id" name get) || fail 1 'syncthing cli failed: get device name'
            if [ "$current" != "$name" ]; then
                cli config devices "$id" name set "$name" || fail 1 'syncthing cli failed: set device name'
                changed "device name: $id"
            fi
        fi
        if ! listed "$shared" "$id"; then
            cli config folders "$FOLDER" devices add --device-id "$id" || fail 1 'syncthing cli failed: share folder'
            changed "folder shared: $id"
        fi
    done
}

[ "$#" -eq 0 ] || fail 4 'call: takes no arguments'
set -f
own=$(syncthing device-id </dev/null) || fail 1 'syncthing cli failed: device-id'
say "server device ID: $own"
read_devices
reconcile_folder
reconcile_devices
set_option uraccepted -1
set_option crenabled false
say "OK reconciled devices=$count changes=$changes"
