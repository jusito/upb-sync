#!/bin/sh
# UPB Sync: jeder Start des Dienstes syncthing (plan device-sync §6, D395, D396, D400). Prüft .stignore, setzt ein neues
# GUI-Passwort, gleicht die Konfiguration an einer pausierten vorläufigen Instanz ab, gibt erst danach Geräte und
# zuletzt den Ordner frei und startet Syncthing dann per exec als Hauptprozess. Kein Fehler führt zum exec.
set -eu

DATA=/srv/upb-sync/data
RUN_DIR=/run/syncthing

GUI_USER=upb-sync
FOLDER=upb-sync
FIRST_RULE='(?d).tmp-*'
instance=''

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

# Erste wirksame Zeile ohne Leerzeilen, //-Kommentare und \r am Zeilenende, bytegenau (plan §4.2).
stignore_effective() {
    [ -f "$DATA/.stignore" ] && [ ! -L "$DATA/.stignore" ] || return 1
    first=$(sed 's/\r$//' "$DATA/.stignore" | grep -v -e '^$' -e '^//' | head -n 1)
    [ "$first" = "$FIRST_RULE" ]
}

# Neues Passwort je Start (D400): nur Shellvariable, an generate nur über stdin, abgelegt nur im tmpfs.
set_gui_password() {
    pw=$(tr -dc 'A-Za-z0-9' </dev/urandom | head -c 32) || return 1
    [ "${#pw}" -eq 32 ] || return 1
    printf '%s\n' "$pw" | syncthing generate --no-port-probing --gui-user="$GUI_USER" --gui-password=- >/dev/null \
        || return 1
    (umask 077 && printf '%s' "$pw" >"$RUN_DIR/.gui-password.$$") 2>/dev/null || return 1
    mv -f "$RUN_DIR/.gui-password.$$" "$RUN_DIR/gui-password" 2>/dev/null \
        || { rm -f "$RUN_DIR/.gui-password.$$"; return 1; }
    unset pw
}

# Wartet höchstens $1 Sekunden auf das Ende der vorläufigen Instanz; 0, wenn sie beendet ist.
instance_ended() {
    waited=0
    while kill -0 "$instance" 2>/dev/null; do
        [ "$waited" -lt "$1" ] || return 1
        sleep 1
        waited=$((waited + 1))
    done
    wait "$instance" || true
}

stop_instance() {
    [ -n "$instance" ] || return 0
    kill -TERM "$instance" 2>/dev/null || true
    if ! instance_ended 10; then
        kill -KILL "$instance" 2>/dev/null || true
        wait "$instance" 2>/dev/null || true
    fi
    instance=''
}

abort() {
    [ -z "$2" ] || say "ERROR $2" >&2
    stop_instance
    exit "$1"
}

instance_ready() {
    waited=0
    until cli show system >/dev/null 2>&1; do
        kill -0 "$instance" 2>/dev/null && [ "$waited" -lt 60 ] || return 1
        sleep 1
        waited=$((waited + 1))
    done
}

# Leerlauf ohne Gerätesync (D426): kein Prozess außer sleep; TERM/INT (docker stop) beendet sofort mit Exit 0.
idle() {
    pause=''
    trap '[ -z "$pause" ] || kill "$pause" 2>/dev/null || true; exit 0' TERM INT
    while :; do
        sleep 86400 &
        pause=$!
        wait "$pause" || true
    done
}

release() {
    for entry in $(printf '%s' "${SYNCTHING_DEVICES:-}" | tr ',' ' '); do
        cli config devices "${entry##*=}" paused set false || abort 1 'syncthing cli failed: release device'
    done
    cli config folders "$FOLDER" paused set false || abort 1 'syncthing cli failed: release folder'
    say 'OK released'
}

[ "$#" -eq 0 ] || fail 4 'call: takes no arguments'
# Leere Liste = Gerätesync aus (D426): Leerlauf vor Prüfung, Passwort und jedem Aufruf von syncthing.
if [ -z "${SYNCTHING_DEVICES:-}" ]; then
    say 'OK disabled: SYNCTHING_DEVICES is empty'
    idle
fi
set -f
stignore_effective || fail 4 '.stignore: first rule must be (?d).tmp-*'
set_gui_password || fail 1 'gui password failed'

syncthing serve --paused --no-restart --no-upgrade --no-browser --gui-address=127.0.0.1:8384 &
instance=$!
trap 'stop_instance; exit 143' TERM
trap 'stop_instance; exit 130' INT
instance_ready || abort 1 'syncthing did not start'
say 'OK started paused'

configure_syncthing.sh || abort "$?" ''
release

cli operations shutdown || abort 1 'syncthing cli failed: shutdown'
instance_ended 10 || abort 1 'syncthing did not stop'
instance=''
trap - TERM INT
exec syncthing serve --no-restart --no-upgrade --no-browser
