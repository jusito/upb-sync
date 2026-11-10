# UPB Sync: optionales Uni-VPN nur für ViMP (spec §6.2, D433, D510); Alpine mit OpenVPN, vier Skripte und die
# Konfiguration.
FROM alpine:3.22@sha256:49340b346798875b5592e5d420241f2f9cfba5f47e62ebb1446a1b34734e898f AS runtime
# Feste Paketstände der Linie 3.22 (gelesen 2026-11-09, Probe P2); ein Update ist ein eigener, getesteter Commit.
RUN set -eux; \
    apk add --no-cache openvpn=2.6.20-r0 iproute2=6.15.0-r0 openssl=3.5.9-r0;
# style-except: runtime_command Start, OpenVPN-Hook, Logzeile und Logordner des Dienstes (plan vpn §5.2, D510)
COPY --chmod=0755 services/vpn/scripts/start_vpn.sh \
    services/vpn/scripts/report_vpn_state.sh \
    services/vpn/scripts/log_vpn_event.sh \
    services/vpn/scripts/prepare_vpn_logs.sh \
    /usr/local/bin/
COPY services/vpn/config/upb-vpn.ovpn /etc/openvpn/upb-vpn.ovpn
# Gesund nur bei stehendem Tunnel (D435 (2)); der Marker liegt im tmpfs /run/vpn.
HEALTHCHECK --interval=60s --timeout=5s --start-period=120s --retries=3 CMD ["test", "-e", "/run/vpn/connected"]
# Läuft als root: nur root mit NET_ADMIN richtet tun-Gerät und Routen ein; Grenze sind cap_drop und
# no-new-privileges in der Compose-Datei (D433).
ENTRYPOINT ["start_vpn.sh"]
CMD []
