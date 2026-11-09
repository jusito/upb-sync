#!/bin/sh
# UPB Sync, Docker-Abnahme vpn (plan vpn §8, D439, D490): OpenVPN-Server als Mock ohne tun-Gerät. Der Docker-Host der
# Abnahme hat kein /dev/net/tun; der Server läuft daher im Punkt-zu-Punkt-TLS-Modus mit --dev null und sendet per
# push, was ein echter Server sendet (Adresse, route-gateway, Keepalive), dazu Routen, redirect-gateway und DNS, die
# der Client mit route-nopull verwerfen muss. Das Mock-ViMP lauscht auf 10.98.0.10 (lo) dieses Namespaces.
set -eu

ip addr add 10.98.0.10/32 dev lo
exec openvpn --tls-server --float --dev null --port 1194 --proto udp --ca /mock/ca.crt --cert /mock/server.crt \
    --key /mock/server.key --dh none --auth SHA512 --tun-mtu 1300 --ping 5 --ping-restart 15 \
    --push "topology subnet" --push "ifconfig 10.99.0.2 255.255.255.0" --push "route-gateway 10.99.0.1" \
    --push "ping 5" --push "ping-restart 15" --push "route 10.97.0.0 255.255.255.0" --push "redirect-gateway def1" \
    --push "dhcp-option DNS 10.99.0.1" --verb 3
