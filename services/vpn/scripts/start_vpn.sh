#!/bin/sh
# UPB Sync: Dienst vpn, Uni-VPN nur für ViMP (spec §6.2, plan vpn §5.2; D431, D434, D435, D440, D510–D512). Schreibt
# die Zugangsdaten nach /run/vpn, macht aus .p12 oder PEM eine .p12 für OpenVPN, prüft sie ohne Netz (feste Gründe) und
# hält OpenVPN in Runden: je Runde neue Auflösung der Hosts und eine Hostroute je IPv4-Adresse. Pausen wachsen bis --max-pause; steht der Tunnel --give-up-after Sekunden nicht,
# hält der Dienst bis HUP. Endet nur auf TERM (143) oder INT (130), damit der Sync sein Netz behält.
# Aufruf: start_vpn.sh --first-pause <s> --max-pause <s> --give-up-after <s> <host>…
set -eu

RUN_DIR=/run/vpn
CONFIG=/etc/openvpn/upb-vpn.ovpn
HOOK=/usr/local/bin/report_vpn_state.sh
LOG=/usr/local/bin/log_vpn_event.sh
CHECK_INTERVAL=10

CERTIFICATE_FILE="$RUN_DIR/certificate.p12"
PASSWORD_FILE="$RUN_DIR/certificate-password"
VALUE_FILE="$RUN_DIR/certificate.value"
ENCODED_FILE="$RUN_DIR/certificate.base64"
INPUT_FILE="$RUN_DIR/certificate.input"
EXPORT_FILE="$RUN_DIR/certificate-export"
child=''
sleeper=''
retry_requested=0
prepared=''
reason=''

# Eigene Zeile auf stderr und nach logs/vpn/ (log_vpn_event.sh, D510).
say() {
    "$LOG" "$1" "$2" || true
}

invalid_call() {
    rm -f "$PASSWORD_FILE" "$VALUE_FILE"
    say ERROR vpn_invalid_call
    exit 4
}

# Ganze Zahl > 0 ohne führende Null.
check_seconds() {
    case $1 in
        '' | 0* | *[!0-9]*) invalid_call ;;
    esac
}

now() {
    date +%s
}

# Schläft $1 Sekunden im Hintergrund; ein Signal mit trap unterbricht das Warten sofort.
nap() {
    sleep "$1" &
    sleeper=$!
    wait "$sleeper" || true
    sleeper=''
}

wake() {
    [ -z "$sleeper" ] || kill "$sleeper" 2>/dev/null || true
}

stop_openvpn() {
    [ -n "$child" ] || return 0
    kill -TERM "$child" 2>/dev/null || true
    wait "$child" || true
    child=''
}

on_hup() {
    # Läuft openvpn, wirkt HUP nicht (plan §5.2 Schritt 6).
    [ -n "$child" ] && return 0
    retry_requested=1
    wake
}

on_stop() {
    wake
    stop_openvpn
    rm -f "$RUN_DIR/connected"
    exit "$1"
}

# Schreibt beide Werte nur mit Builtins, bevor irgendein Kindprozess startet (D434, Review VU-R3); danach stehen sie
# nicht mehr in der Umgebung. Ohne Zertifikat schreibt es nichts.
write_credentials() {
    [ -n "${VPN_CERTIFICATE:-}" ] || return 1
    printf '%s' "${VPN_CERTIFICATE_PASSWORD:-}" >"$PASSWORD_FILE"
    printf '%s' "$VPN_CERTIFICATE" >"$VALUE_FILE"
}

# Form der dekodierten Datei aus den ersten Bytes, wie upb_sync_core.vpn_certificate.form: pkcs12 (DER-Folge mit
# Version 3), truncated (kürzer als ihr Kopf angibt), pem (mit Zertifikat) oder unknown.
input_form() {
    # shellcheck disable=SC2046 # Wortzerlegung gewollt: je Byte eine Zahl
    set -- $(od -An -tu1 -N9 "$INPUT_FILE")
    if [ "$#" -lt 2 ] || [ "$1" != 48 ]; then
        if grep -q -e '-----BEGIN CERTIFICATE-----' "$INPUT_FILE"; then echo pem; else echo unknown; fi
        return 0
    fi
    length=$2
    shift 2
    header=2
    if [ "$length" -gt 132 ]; then
        echo unknown
        return 0
    elif [ "$length" -gt 128 ]; then
        count=$((length - 128))
        length=0
        while [ "$count" -gt 0 ]; do
            [ "$#" -gt 0 ] || { echo truncated; return 0; }
            length=$((length * 256 + $1))
            header=$((header + 1))
            count=$((count - 1))
            shift
        done
    elif [ "$length" = 128 ]; then
        length=0  # BER mit unbestimmter Länge: kein Abgleich mit der Größe
    fi
    if [ "$(wc -c <"$INPUT_FILE")" -lt $((header + length)) ]; then
        echo truncated
    elif [ "${1:-}" = 2 ] && [ "${2:-}" = 1 ] && [ "${3:-}" = 3 ]; then
        echo pkcs12
    else
        echo unknown
    fi
}

# Eine .p12 (auch Legacy, -legacy liest RC2/3DES, Probe P9): Passwort, dann privater Schlüssel. Nur Exit-Status zählen.
prepare_pkcs12() {
    [ -s "$PASSWORD_FILE" ] || { reason=credentials_missing; return 1; }
    if ! openssl pkcs12 -legacy -in "$INPUT_FILE" -passin "file:$PASSWORD_FILE" -noout >/dev/null 2>&1; then
        reason=certificate_password_wrong
        return 1
    fi
    if ! openssl pkcs12 -legacy -in "$INPUT_FILE" -passin "file:$PASSWORD_FILE" -nocerts -nodes 2>/dev/null \
        | openssl pkey -noout >/dev/null 2>&1; then
        reason=certificate_key_missing
        return 1
    fi
    mv "$INPUT_FILE" "$CERTIFICATE_FILE"
}

# Eine PEM-Datei mit Zertifikat und Schlüssel, verschlüsselt mit dem Passwort oder unverschlüsselt (dann darf es leer
# sein, D511): als .p12 mit einem frischen Passwort für OpenVPN; openssl wählt das Zertifikat zum Schlüssel.
prepare_pem() {
    grep -q -e 'PRIVATE KEY-----' "$INPUT_FILE" || { reason=certificate_key_missing; return 1; }
    passin=pass:
    [ ! -s "$PASSWORD_FILE" ] || passin="file:$PASSWORD_FILE"
    if ! openssl pkey -in "$INPUT_FILE" -passin "$passin" -noout >/dev/null 2>&1; then
        if [ -s "$PASSWORD_FILE" ]; then reason=certificate_password_wrong; else reason=credentials_missing; fi
        return 1
    fi
    openssl rand -hex 32 >"$EXPORT_FILE"
    if ! openssl pkcs12 -export -in "$INPUT_FILE" -inkey "$INPUT_FILE" -passin "$passin" \
        -passout "file:$EXPORT_FILE" -out "$CERTIFICATE_FILE" >/dev/null 2>&1; then
        reason=certificate_key_missing
        return 1
    fi
    mv "$EXPORT_FILE" "$PASSWORD_FILE"
}

# Einmal beim Start: ohne Leerraum (D511), dekodiert, erkennt die Form und legt certificate.p12 mit
# certificate-password an (D511, D512).
prepare_certificate() {
    tr -d '[:space:]' <"$VALUE_FILE" >"$ENCODED_FILE"
    if grep -q '[^A-Za-z0-9+/=]' "$ENCODED_FILE" || ! base64 -d <"$ENCODED_FILE" >"$INPUT_FILE" 2>/dev/null \
        || [ ! -s "$INPUT_FILE" ]; then
        reason=certificate_not_base64
        return 1
    fi
    case $(input_form) in
        pkcs12) prepare_pkcs12 ;;
        pem) prepare_pem ;;
        truncated) reason=certificate_truncated; return 1 ;;
        *) reason=certificate_format_unknown; return 1 ;;
    esac
}

# Vor jeder Runde ohne Netz (D491 (4)): Ergebnis der Vorbereitung, dann Öffnen und Ablaufdatum der .p12.
check_certificate() {
    if [ "$prepared" != ok ]; then
        reason=$prepared
        return 1
    fi
    if ! openssl pkcs12 -legacy -in "$CERTIFICATE_FILE" -passin "file:$PASSWORD_FILE" -nokeys -clcerts \
        -out /dev/null >/dev/null 2>&1; then
        reason=certificate_password_wrong
        return 1
    fi
    if ! openssl pkcs12 -legacy -in "$CERTIFICATE_FILE" -passin "file:$PASSWORD_FILE" -nokeys -clcerts 2>/dev/null \
        | openssl x509 -noout -checkend 0 >/dev/null 2>&1; then
        reason=certificate_expired
        return 1
    fi
}

# Anker der Frist: Start, HUP oder der letzte Tunnelverlust, den report_vpn_state.sh down schreibt.
update_anchor() {
    [ -f "$RUN_DIR/lost-at" ] || return 0
    read -r lost <"$RUN_DIR/lost-at" || return 0
    case $lost in '' | *[!0-9]*) return 0 ;; esac
    [ "$lost" -le "$anchor" ] || anchor=$lost
}

deadline_passed() {
    [ ! -e "$RUN_DIR/connected" ] || return 1
    update_anchor
    [ $(($(now) - anchor)) -ge "$give_up_after" ]
}

# IPv4-Adressen aller Hosts, je einmal; bestmöglich, eine später neue Adresse geht bis zur nächsten Runde direkt (D440).
resolve_addresses() {
    for host in $hosts; do
        getent ahostsv4 "$host" 2>/dev/null || true
    done | awk '$2 == "STREAM" { print $1 }' | sort -u
}

# Eine Runde: 0 = war verbunden, 1 = nie verbunden, 2 = Frist abgelaufen (openvpn beendet).
round() {
    retry_requested=0
    round_start=$(now)
    rm -f "$RUN_DIR/connected" "$RUN_DIR/connected-once"
    set --
    for address in $(resolve_addresses); do
        set -- "$@" --route "$address" 255.255.255.255 vpn_gateway
    done
    [ "$#" -gt 0 ] || return 1
    openvpn --config "$CONFIG" --pkcs12 "$CERTIFICATE_FILE" --askpass "$PASSWORD_FILE" \
        --providers legacy default --script-security 2 --route-up "$HOOK up" --route-pre-down "$HOOK down" \
        --tmp-dir "$RUN_DIR" --suppress-timestamps "$@" &
    child=$!
    while kill -0 "$child" 2>/dev/null; do
        if deadline_passed; then
            stop_openvpn
            return 2
        fi
        nap "$CHECK_INTERVAL"
    done
    wait "$child" || true
    child=''
    rm -f "$RUN_DIR/connected"
    [ -e "$RUN_DIR/connected-once" ] || return 1
}

# Pause nach einer Runde ohne Aufbau: 0 = abgelaufen, 2 = Frist abgelaufen, 3 = HUP.
pause_for() {
    say WARN "vpn_round_failed pause=$1"
    end=$(($(now) + $1))
    while :; do
        [ "$retry_requested" = 0 ] || return 3
        ! deadline_passed || return 2
        left=$((end - $(now)))
        [ "$left" -gt 0 ] || return 0
        [ "$left" -le "$CHECK_INTERVAL" ] || left=$CHECK_INTERVAL
        nap "$left"
    done
}

# Halt: keine Runde mehr, keine Tunnelroute, der Container läuft weiter; HUP beendet ihn.
halt() {
    say ERROR "vpn_halted reason=$1"
    while [ "$retry_requested" = 0 ]; do
        nap 3600
    done
}

restart_requested() {
    retry_requested=0
    say INFO vpn_retry_requested
    anchor=$(now)
    pause=$first_pause
}

umask 077
written=0
if write_credentials; then
    written=1
fi
unset VPN_CERTIFICATE VPN_CERTIFICATE_PASSWORD

first_pause='' max_pause='' give_up_after=''
while [ "$#" -gt 0 ]; do
    case $1 in
        --first-pause | --max-pause | --give-up-after)
            [ "$#" -ge 2 ] || invalid_call
            check_seconds "$2"
            case $1 in
                --first-pause) [ -z "$first_pause" ] || invalid_call; first_pause=$2 ;;
                --max-pause) [ -z "$max_pause" ] || invalid_call; max_pause=$2 ;;
                --give-up-after) [ -z "$give_up_after" ] || invalid_call; give_up_after=$2 ;;
            esac
            shift 2
            ;;
        -*) invalid_call ;;
        *) break ;;
    esac
done
if [ -z "$first_pause" ] || [ -z "$max_pause" ] || [ -z "$give_up_after" ] || [ "$#" -eq 0 ]; then
    invalid_call
fi
[ "$first_pause" -le "$max_pause" ] || invalid_call
for host in "$@"; do
    case $host in
        '' | -* | *[!A-Za-z0-9.-]*) invalid_call ;;
    esac
done
hosts=$*

trap on_hup HUP
trap 'on_stop 143' TERM
trap 'on_stop 130' INT
say INFO vpn_starting
if [ "$written" = 0 ]; then
    prepared=credentials_missing
elif prepare_certificate; then
    prepared=ok
else
    prepared=$reason
fi
rm -f "$VALUE_FILE" "$ENCODED_FILE" "$INPUT_FILE" "$EXPORT_FILE"

anchor=$(now)
pause=$first_pause
while :; do
    if ! check_certificate; then
        halt "$reason"
        restart_requested
        continue
    fi
    result=0
    round || result=$?
    case $result in
        0)
            # Tunnel stand und ist verloren: Frist ab dem Verlust (lost-at dieser Runde, sonst jetzt), sofort die
            # nächste Runde (plan §5.2 Schritt 5).
            anchor=$round_start
            update_anchor
            [ "$anchor" -gt "$round_start" ] || anchor=$(now)
            pause=$first_pause
            continue
            ;;
        2)
            halt no_connection
            restart_requested
            continue
            ;;
    esac
    if deadline_passed; then
        halt no_connection
        restart_requested
        continue
    fi
    result=0
    pause_for "$pause" || result=$?
    case $result in
        2) halt no_connection; restart_requested; continue ;;
        3) restart_requested; continue ;;
    esac
    pause=$((pause * 2))
    [ "$pause" -le "$max_pause" ] || pause=$max_pause
done
