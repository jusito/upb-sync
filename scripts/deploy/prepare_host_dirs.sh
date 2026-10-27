#!/bin/bash

set -euo pipefail

# Legt die Bind-Mount-Verzeichnisse des Compose-Dienstes `sync` als aufrufender
# Nutzer an, damit Docker sie nicht als root erzeugt. Wiederholbar.
# Exit: 0 ok, 4 Aufruffehler, 5 Anlegen gescheitert.

readonly EXIT_SUCCESS=0
readonly EXIT_CALLER_ERROR=4
readonly EXIT_INTERNAL_ERROR=5
readonly HOST_DIRECTORIES=(data abgaben logs state config)
readonly DIRECTORY_MODE=0750

log_info() {
    echo "[prepare-host-dirs][INFO] $*" >&2
}

log_error() {
    echo "[prepare-host-dirs][ERROR] $*" >&2
}

usage() {
    echo "Usage: ${0##*/} ZIEL" >&2
    echo "  ZIEL  Compose-Projektverzeichnis; darin entstehen ${HOST_DIRECTORIES[*]} (Modus ${DIRECTORY_MODE})" >&2
}

create_host_directories() {
    local -r target=$1
    local directory

    for directory in "${HOST_DIRECTORIES[@]}"; do
        if ! install -d -m "$DIRECTORY_MODE" -- "$target/$directory"; then
            log_error "Anlegen gescheitert: $target/$directory"
            return "$EXIT_INTERNAL_ERROR"
        fi
    done
}

main() {
    if [[ $# -eq 1 && ( $1 == "-h" || $1 == "--help" ) ]]; then
        usage
        return "$EXIT_SUCCESS"
    fi
    if [[ $# -ne 1 ]]; then
        usage
        return "$EXIT_CALLER_ERROR"
    fi
    local -r target=$1
    if [[ ! -d "$target" ]]; then
        log_error "ZIEL ist kein Verzeichnis: $target"
        return "$EXIT_CALLER_ERROR"
    fi

    create_host_directories "$target" || return "$EXIT_INTERNAL_ERROR"
    log_info "Verzeichnisse bereit in $target: ${HOST_DIRECTORIES[*]}"
    return "$EXIT_SUCCESS"
}

main "$@"
