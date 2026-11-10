#!/bin/sh
# UPB Sync, Docker-Abnahme vpn (plan vpn §8, D439): synthetische Test-PKI im Wegwerf-Container ohne Netz. CA, Server
# vpn.test, TLS für vimp.test und panda.test, Client-.p12 gültig, abgelaufen und im Legacy-Format (RC2, Probe P9),
# dazu PEM-Formen und Müll (D511).
# Das synthetische Importpasswort kommt über stdin. Aufruf: generate_pki.sh <ordner>
set -eu

[ "$#" -eq 1 ] || { echo '[generate-pki] ERROR call: generate_pki.sh <folder>' >&2; exit 4; }
mkdir -p "$1"
cd "$1"
umask 077
IFS= read -r secret
printf '%s' "$secret" >pass

leaf() {
    openssl req -newkey rsa:2048 -nodes -keyout "$1.key" -out "$1.csr" -subj "/CN=$2" 2>/dev/null
    printf '%s\n' "$3" >"$1.ext"
    openssl x509 -req -in "$1.csr" -CA ca.crt -CAkey ca.key -CAcreateserial -out "$1.crt" -days 30 \
        -extfile "$1.ext" 2>/dev/null
}

openssl req -x509 -newkey rsa:2048 -nodes -keyout ca.key -out ca.crt -subj /CN=UPB-Sync-Test-CA -days 30 \
    -addext basicConstraints=critical,CA:TRUE -addext keyUsage=critical,keyCertSign,cRLSign 2>/dev/null
leaf server vpn.test 'extendedKeyUsage=serverAuth
keyUsage=digitalSignature,keyEncipherment
basicConstraints=CA:FALSE'
leaf client synthetic-client 'extendedKeyUsage=clientAuth
keyUsage=digitalSignature
basicConstraints=CA:FALSE'
leaf vimp vimp.test 'subjectAltName=DNS:vimp.test
extendedKeyUsage=serverAuth'
leaf panda panda.test 'subjectAltName=DNS:panda.test
extendedKeyUsage=serverAuth'
openssl x509 -req -in client.csr -CA ca.crt -CAkey ca.key -out expired.crt -not_before 20250101000000Z \
    -not_after 20250102000000Z -extfile client.ext 2>/dev/null
openssl pkcs12 -export -inkey client.key -in client.crt -certfile ca.crt -out client.p12 -passout file:pass
openssl pkcs12 -export -inkey client.key -in expired.crt -certfile ca.crt -out expired.p12 -passout file:pass
openssl pkcs12 -export -legacy -inkey client.key -in client.crt -certfile ca.crt -out legacy.p12 -passout file:pass
# PEM-Formen und Müll (plan vpn-usability, D511): unverschlüsselt, mit dem Passwort verschlüsselt, ohne Schlüssel.
openssl pkcs12 -in client.p12 -passin file:pass -nodes -out plain.pem 2>/dev/null
cp pass pass-out
openssl pkcs12 -in client.p12 -passin file:pass -passout file:pass-out -out encrypted.pem 2>/dev/null
cat client.crt ca.crt >certonly.pem
{ printf 'synthetic-garbage'; head -c 600 /dev/urandom; } >garbage.bin
rm -f ./*.csr ./*.srl ./*.ext pass pass-out
chmod 644 ./*
