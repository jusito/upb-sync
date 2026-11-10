# Plan vpn: Optionales Uni-VPN für ViMP

Status: Entwurf 2026-11-08, Freigabe von Spec und Plan nach D71 · Spec-Paket: [vpn-spec](vpn-spec.md) · Grundlage:
[decisions.md](../decisions.md) D430, D431, D434, D438 (Nutzer, entschieden 2026-11-08), D432, D433, D435–D437, D439, D440 (provisorisch; D440 Entscheidung des Root nach Codex-Review Runde 1); D57, D112, D114,
D116, D120, D132, D173, D175, D194, D373, D391, D397; [spec.md](../spec.md) §6.2 und die dort genannten Stellen in §1,
§2, §8 (E24), §9 (O29); [request-policy.md](../request-policy.md) Nachtrag VPN · Code `main` d4f5613, `main` 0fe65a2 integriert · Recherche
`.local/agents/research/vpn-aswe.md` (lokal).

**Nutzerentscheidung (2026-11-08, über den Root, wörtlich):** „VPN, ja sollte erst mal passen.“ Angenommen sind die Empfehlungen zu F-VPN1 (A)
(Zertifikat als Base64 und Importpasswort in der `.env`, nur an `vpn` und `validate-env`, `docker inspect` als bekannte
Grenze), F-VPN2 (A) (Dauerverbindung) und F-VPN3 (nur ViMP durch den Tunnel); D431, D434, D438 entschieden. Die
Umsetzung ist damit nicht mehr blockiert.

## 1. Ziel und Abgrenzung

**Anlass:** ViMP ist nur aus dem Uni-Netz erreichbar. Der Server bekommt auf TCP 443 „Connection refused“; D373
stellt den Host nach drei `connect_error` im Lauf ab. Nutzer (Chat, 2026-11-08, über den Root): „Wir haben eine
Lösung in /workspace/aswe-ws2627 . Allerdings, wir sollten sie nur optional einbauen (extra compose.yml die ich in
die .env mit reinpacke) Und der approach dort ist nur einzelne url durch die VPN zu tunneln, evt brauchen wir das
hier nicht sondern machen damit alles. Müsste man sich im Detail anschauen was sinnvoll ist.“

**Ziel:**

1. Ein optionaler Dienst `vpn` verbindet sich mit dem Uni-VPN (OpenVPN, Netzwerkzertifikat). Eingeschaltet wird er
   mit einer Zusatzdatei, die der Nutzer in der `.env` über `COMPOSE_FILE` nennt (D430, D432).
2. Steht der Tunnel, laufen Verbindungen des Syncs zu den bekannten IPv4-Adressen von `videos.uni-paderborn.de`
   durch ihn. Tunnelrouten gibt es nur für diese Zieladressen; ein anderer Name mit derselben Adresse ginge ebenfalls
   durch den Tunnel, weil Routing nur Adressen kennt. Alle übrigen Adressen gehen direkt (D431, D437, VPS-R5).
3. Steht der Tunnel nicht, oder ist eine Adresse unbekannt, geht der Sync direkt wie ohne VPN. Solange die Uni den
   Direktweg abweist, zeigt sich das wie heute als `connect_error` bzw. D373; die übrigen Quellen laufen weiter. Es
   gibt keine Sperre des Direktwegs (D440).
4. Wiederholung mit wachsenden Pausen und Halt nach 72 h ohne Tunnel, gerechnet ab Start bzw. tatsächlichem
   Tunnelverlust, ohne Endlosschleife; Zertifikatsfehler halten sofort (D435).
5. Die Zugangsdaten erhalten nur `vpn` und `validate-env`. Sie stehen in keiner Ausgabe, keinem Argument und keiner
   Umgebung von `openvpn` (D434).
6. Ohne Zusatzdatei ändert sich nichts.
7. Docker-Abnahme gegen einen OpenVPN-Server als Mock, ohne Kontakt zu Uni-Systemen (D439).

**Nicht Teil:** Codeänderungen am Sync, an der Request-Policy-Prüfung oder an D373. Ebenso nicht: ein Zeitfenster um
`SYNC_SCHEDULE` (D438 (B), ggf. Folgepaket); VPN für andere Dienste; IPv6 durch den Tunnel (ein AAAA-Weg geht direkt, D437); eine Sperre des Direktwegs (D440); vom Server gesendete
DNS-Server; ein SOCKS- oder HTTP-Proxy; automatische Digest-Updates.

## 2. Befunde

Code `main` d4f5613; Referenz `/workspace/aswe-ws2627` 229be28, nur gelesen, ohne `.env` und Zertifikate.

| Nr. | Befund | Beleg |
|---|---|---|
| B1 | Die Referenz nutzt OpenVPN mit der Universitätsdatei „Config Version 4.2“ (2025-12-03): `remote vpn.uni-paderborn.de 1194 udp`, `redirect-gateway def1 ipv6`, `pkcs12`, eingebettete CA. Die Datei enthält kein `auth-user-pass`, kein `tls-auth` und kein `static-challenge` | aswe `vpn/upb_linux_udp_full.ovpn:1-8,16-21,39,48-83` |
| B2 | Die Anmeldung erfolgt mit dem Netzwerkzertifikat (`.p12` aus dem Serviceportal, „Version 2“) und dem Importpasswort, nicht mit IMT-Benutzer und -Passwort | aswe `start_vpn.sh:24-33,46-47`, `README.md:84-94` |
| B3 | „Nur einzelne URL“ heißt dort: Der VPN-Container tunnelt alles, `socat` leitet Port 443 eines Hosts weiter, und der Dev-Container zeigt den Namen per `/etc/hosts` (als root umgeschrieben) auf `vpn`. Ohne Zertifikat leitet `socat` direkt weiter | aswe `start_vpn.sh:5-22`, `.devcontainer/runtime/entrypoint.sh:21-30` |
| B4 | Die Universitätsdatei erlaubt einen Uni-Split-Tunnel durch Auskommentieren von `redirect-gateway` (dann gelten nur Server-Routen; welche Präfixe das sind, ist unbelegt) | aswe `ovpn:16-18` |
| B5 | „One VPN connection per person at a time“ (ohne Quelle) | aswe `README.md:105-106` |
| B6 | Der Transport des Syncs ignoriert Proxy-Variablen (`trust_env=False`, `retries=0`). Ein Proxy-Ansatz bräuchte Codeänderungen | `packages/core/src/upb_sync_core/net/transport.py:1-15` |
| B7 | D373 zählt nur `connect_error`, und zwar je Host; `httpx.ConnectError` wird zu `connect_error`. Eine von `socat` angenommene, dann geschlossene Verbindung wäre `remote_protocol_error` oder `read_error` und zählte nicht | `net/client.py:35,146-169`, `net/response.py:12-28` (Stand `main` 0fe65a2) |
| B8 | ViMP ist genau ein Host (`HOST_VIMP`); V1–V3 liegen alle dort | `net/rules.py:18`, request-policy.md §2.2 |
| B9 | Der Sync läuft als `SYNC_UID`, `read_only`, mit `cap_drop: [ALL]`, ohne `networks:`, ohne Ports. Er kann `/etc/hosts` nicht ändern; `network_mode` lässt sich ergänzen | `services/sync/compose.yaml` |
| B10 | `encode-videos`, `validate-env` und `initialize-storage` laufen mit `network_mode: none` | `services/encode-videos/compose.yaml`, `services/util/compose.yaml` |
| B11 | Overrides über weitere Compose-Dateien wirken auf Dienste aus `include:` (Präzedenz: `docs/examples/compose.override.yaml`). Ist `COMPOSE_FILE` gesetzt, lädt Compose `compose.override.yaml` nicht mehr selbst (Compose-Dokumentation; Probe P1) | `docs/examples/compose.override.yaml:1-5`, spec §6.1 |
| B12 | Tests listen die Compose-Dateien fest auf: `COMPOSE_FILES` in `tests/test_template_env.py:14-15` und `SERVICE_FILES` in `tests/test_compose_contract.py:11-13`. Die Root-`include`-Liste ist fest (`:32-35`) | Tests |
| B13 | `validate-env` behandelt `IMT_USER`, `IMT_PASS` und `DAV_PASSWORD` als Secrets. Die Regel für DAV („alle leer = aus, einer gesetzt = alle Pflicht“) ist das Muster für die VPN-Werte | `services/util/src/upb_sync_util/validate_env.py:18`, `packages/core/src/upb_sync_core/env_checks.py:202-239` |
| B14 | Das Paket device-sync (umgesetzt nach `main` d4f5613) ändert dieselben Dateien: `template.env`, `env_checks`, `services/util/compose.yaml` und die Vertragstests | Plan [device-sync](device-sync.md) §11 |

Folge aus B14: Die Umsetzung von vpn beginnt erst nach dem Merge von device-sync, auf dem dann aktuellen `main`
(Code-Pakete auf denselben Modulen laufen nacheinander, AGENTS.md).

## 3. Variante, Dienst und Compose (D431–D433, D437)

### 3.1 Abwägung

| Kriterium | (a1) `socat` wie Referenz | **(a2) Hostroute, geteilter Namespace** | (b) alles durch den Tunnel | (c) Uni-Routen des Servers |
|---|---|---|---|---|
| Policy und Hosts | unverändert | unverändert | unverändert; YouTube läuft über das Uni-Netz | unverändert |
| VPN fällt aus | `socat` nimmt an und schließt: kein `connect_error`, D373 greift nicht (B7) | ViMP geht direkt wie ohne VPN (heute abgewiesen → `connect_error`, D373); Rest unberührt (D440) | Routen fallen weg → alles direkt; der Wechsel bricht laufende Verbindungen aller Quellen ab | alle Uni-Hosts direkt; Wechsel bricht PANDA-Verbindungen ab |
| Last am Uni-VPN | nur ViMP | nur ViMP | alles inkl. YouTube | alle Uni-Hosts |
| Störung laufender Läufe | nur ViMP | nur ViMP | Tunnelwechsel bricht PANDA-Downloads ab | wie (b) für Uni-Hosts |
| IMT-Login | direkt | direkt (unverändert) | über VPN | über VPN |
| Einfachheit | feste IP, `extra_hosts`, `socat` an Tunnelzustand koppeln | ein Skript mit Routen, kein Weiterleiter | Universitätsdatei fast unverändert | eine Zeile, aber Präfixe unbekannt |
| Wer braucht es | Sync | Sync | Sync | Sync |
| DNS | `socat` löst im VPN-Container auf | gleicher Resolver für Sync und `vpn` | gleich | gleich |

Empfehlung (a2) (D431). Nur der Sync braucht das VPN; `encode-videos` hat kein Netz, und `calendar-sync` spricht nie
mit Uni-Systemen.

### 3.2 Dateien

```
services/vpn/
  Dockerfile                  # Stage runtime: alpine:3.22@sha256:<Schritt 0>, apk mit festen Versionen
  Dockerfile.dockerignore     # nur services/vpn/scripts/ und services/vpn/config/
  compose.yaml                # Zusatzdatei (D432), nicht im Root-include
  config/upb-vpn.ovpn         # Universitätsdatei 4.2 mit den Abweichungen aus §5.1
  scripts/start_vpn.sh        # Einstieg: Vorprüfung, Zugangsdaten, Routen, Runden, Halt
  scripts/report_vpn_state.sh # OpenVPN-Hook route-up/route-pre-down: Marker und feste Zeile
```

Dockerfile (Skizze):

```dockerfile
# syntax=docker/dockerfile:1
# UPB Sync: optionales Uni-VPN nur für ViMP (spec §6.2, D433).
FROM alpine:3.22@sha256:<digest> AS runtime
RUN set -eux; \
    apk add --no-cache openvpn=<v> iproute2=<v> openssl=<v>;
# style-except: runtime_command Start und Hook des Dienstes
COPY --chmod=0755 services/vpn/scripts/start_vpn.sh services/vpn/scripts/report_vpn_state.sh /usr/local/bin/
COPY services/vpn/config/upb-vpn.ovpn /etc/openvpn/upb-vpn.ovpn
HEALTHCHECK --interval=60s --timeout=5s --start-period=120s --retries=3 CMD ["test", "-e", "/run/vpn/connected"]
ENTRYPOINT ["start_vpn.sh"]
```

Der Container läuft als root, denn nur root mit `NET_ADMIN` richtet tun-Gerät und Routen ein. Die Grenze bilden
`cap_drop: [ALL]` und `no-new-privileges` (D433).

### 3.3 Compose (Skizze; maßgeblich sind spec §6.2 und VPN4)

```yaml
# UPB Sync: optionales Uni-VPN nur für ViMP (spec §6.2, D430–D439). Nicht im Root-include; einschalten mit
# COMPOSE_FILE=compose.yaml:services/vpn/compose.yaml in der .env (mit Override: compose.yaml:compose.override.yaml:…).
# Nicht allein nutzbar; Pfade relativ zum Repository-Root (erste Compose-Datei).
services:
  vpn:
    build:
      context: .
      dockerfile: services/vpn/Dockerfile
      target: runtime
    image: upb-sync-vpn:local
    pull_policy: build
    init: true
    restart: unless-stopped
    read_only: true
    cap_drop:
      - ALL
    cap_add:
      - NET_ADMIN
    devices:
      - /dev/net/tun:/dev/net/tun
    security_opt:
      - no-new-privileges:true
    entrypoint: [start_vpn.sh]
    command: [--first-pause, "900", --max-pause, "21600", --give-up-after, "259200", videos.uni-paderborn.de]
    depends_on:
      validate-env:
        condition: service_completed_successfully
    # Nur diese zwei Werte, einzeln (D114, D434); keine IMT-Zugangsdaten.
    environment:
      VPN_CERTIFICATE: "${VPN_CERTIFICATE:-}"
      VPN_CERTIFICATE_PASSWORD: "${VPN_CERTIFICATE_PASSWORD:-}"
    tmpfs:
      - /run/vpn:mode=0700

  # Nur ViMP läuft durch den Tunnel; der Sync teilt dafür den Netz-Namespace von vpn (D431).
  sync:
    network_mode: service:vpn
    depends_on:
      vpn:
        condition: service_started
        restart: true
```

`validate-env` erhält `VPN_CERTIFICATE` und `VPN_CERTIFICATE_PASSWORD` in `services/util/compose.yaml`, also immer
(D116, wie DAV). Kein weiterer Dienst wird geändert.

## 4. Zugangsdaten und Prüfung (D434)

| Variable | Form | Prüfung `validate-env` (`env_checks`) | Nutzer |
|---|---|---|---|
| `VPN_CERTIFICATE` | Base64 der `.p12`, eine Zeile (`base64 -w0 Network_Certificate.p12`) | leer, oder: Alphabet `A–Z a–z 0–9 + /`, Padding `=` korrekt, kein Leerraum; dekodiert 1–65 536 Bytes; erstes Byte `0x30` | `vpn`, `validate-env` |
| `VPN_CERTIFICATE_PASSWORD` | Doublequote-Syntax wie `IMT_PASS` | leer, oder `_secret_rule` wie `IMT_PASS` | `vpn`, `validate-env` |
| beide | — | beide leer gültig; genau einer gesetzt → Fehler am fehlenden Namen | — |

- `validate_env.SECRETS` um beide Namen ergänzen (Registerprüfung der Ausgabe).
- `start_vpn.sh` geht so vor:
  1. Es prüft, dass beide Werte nicht leer sind; sonst gilt der Halt `credentials_missing`.
  2. Es setzt `umask 077`, schreibt mit dem Builtin `printf` nach `/run/vpn/certificate-password` und dekodiert über
     `printf '%s' "$VPN_CERTIFICATE" | base64 -d > /run/vpn/certificate.p12`. `printf` ist ein Builtin; `base64`
     liest den Wert nur über stdin.
  3. Danach folgt `unset VPN_CERTIFICATE VPN_CERTIFICATE_PASSWORD`, vor jedem weiteren Programmaufruf außer
     `base64`.
- Vorprüfung ohne Netz:
  - `openssl pkcs12 -in /run/vpn/certificate.p12 -passin file:/run/vpn/certificate-password -nokeys -clcerts` und
    danach `openssl x509 -noout -checkend 0`.
  - Ergebnisse: `certificate_invalid` (Datei lässt sich nicht öffnen, auch nicht mit `-legacy`, Probe P9) bzw.
    `certificate_expired`.
  - Ausgaben von `openssl` gehen nach `/dev/null`, nur der Exit-Status zählt.
- `openvpn` erhält `--pkcs12 /run/vpn/certificate.p12 --askpass /run/vpn/certificate-password`, bei Bedarf zusätzlich
  `--providers legacy default` (P9).
- Kein `set -x`. Kein Wert erscheint als Argument eines externen Programms, als Dateiname oder in einer Zeile.
- Grenze wie D114: Werte aus `environment:` bleiben in `docker inspect` von `vpn` und `validate-env` (und in
  `/proc/1/environ` des Init-Prozesses) sichtbar. Das `unset` hält sie nur aus der Umgebung von `openssl`, `openvpn`
  und den Hooks. Option (B) aus F-VPN1 (Compose-Secret-Dateien) vermiede das; der Nutzer hat (A) gewählt und die
  Grenze damit angenommen.
- AGENTS.md erhält in der Ausnahme zu D57 genau die zwei Namen (Wortlaut §12, entschieden mit F-VPN1). Das ist eine
  Doku-Änderung im Schritt 1.

## 5. Verbindung, Routen und Wiederholung (D435, D438)

### 5.1 Konfiguration `config/upb-vpn.ovpn`

Grundlage ist die Universitätsdatei 4.2 vom 2025-12-03, kopiert aus aswe `vpn/upb_linux_udp_full.ovpn`, nicht von
Uni-Servern. Sie weicht nur so ab:

| Universitätsdatei | hier | Grund |
|---|---|---|
| `redirect-gateway def1 ipv6` | entfällt | nur ViMP (D431) |
| `pkcs12 Network_Certificate.p12` | entfällt | `--pkcs12` aus `/run/vpn` (D434) |
| — | `route-nopull` | keine Server-Routen, keine Server-DNS (D437) |
| — | `connect-retry 60 600`, `connect-retry-max 3` | eine Runde ist begrenzt (D435) |
| `verb 3` | `verb 1` | nur Fehler im Log (D436) |

Kopf der Datei: Herkunft, Version, Datum und diese Liste als Kommentar. Alles andere bleibt bytegleich (VPN10).
Kommt eine neue Universitätsversion, wird sie in einem eigenen Commit übernommen.

### 5.2 Ablauf von `start_vpn.sh`

Aufruf: `start_vpn.sh --first-pause <s> --max-pause <s> --give-up-after <s> <host>…`. Fehlende oder ungültige
Argumente führen zu Exit 4 mit einer festen Zeile, bevor irgendetwas anderes geschieht. Das ist der einzige Exit
außer dem Signal-Exit.

1. Zeile `vpn_starting`.
2. Die Zugangsdaten werden geschrieben und vorgeprüft (§4). Bei einem Fehler folgt der Halt mit Grund, ohne Netz.
3. **Runde:**
   1. Zu Beginn wird `/run/vpn/connected-once` gelöscht. Dann werden die IPv4-Adressen jedes Hosts mit
      `getent ahostsv4` aufgelöst. Keine Adresse → die Runde ist gescheitert, weiter mit Schritt 5 (wie „nie
      verbunden“).
   2. Danach startet `openvpn --config /etc/openvpn/upb-vpn.ovpn --pkcs12 … --askpass … --script-security 2
      --route-up 'report_vpn_state.sh up' --route-pre-down 'report_vpn_state.sh down'`, mit
      `--route <ip> 255.255.255.255 vpn_gateway` je Adresse, als Kindprozess. Die Auflösung ist bestmöglich: Eine
      später neue Adresse geht bis zur nächsten Runde direkt (D440).
   3. `report_vpn_state.sh up` legt `/run/vpn/connected` an, setzt `/run/vpn/connected-once` und schreibt
      `vpn_connected routes=<n>`. `down` entfernt den Marker, schreibt die Zeit (`date +%s`) nach
      `/run/vpn/lost-at` und gibt `vpn_disconnected` aus. OpenVPN ruft `down` (`--route-pre-down`) bei jedem Abbau
      der Routen auf, auch vor einer internen Wiederverbindung nach `ping-restart` (Probe P8).
4. **Frist (VPS-R3):** Der Anker ist `anchor`. Beim Start und bei HUP ist er die aktuelle Zeit; nach jedem `down`
   ist er der Wert aus `/run/vpn/lost-at`. Während `openvpn` läuft, prüft der Überwacher alle 10 s (`sleep 10` im
   Hintergrund und `wait`, damit Signale sofort wirken):
   - Marker vorhanden → keine Frist.
   - Marker fehlt und `now − anchor ≥ --give-up-after` → TERM an `openvpn`, warten, Halt
     `vpn_halted reason=no_connection`. Das gilt auch, wenn `openvpn` nach einem Abbruch noch intern wiederholt.
5. Endet `openvpn`, prüft das Skript `/run/vpn/connected-once` dieser Runde:
   - Wenn gesetzt, setzt es die Pause auf `--first-pause` zurück. Der Anker ist der Verlustzeitpunkt aus
     `lost-at`. Dann folgt sofort die nächste Runde, weil OpenVPN seine eigenen Wiederholungen schon ausgeschöpft
     hat.
   - Wenn nicht gesetzt, gibt es `vpn_round_failed pause=<s>` aus und wartet. Die Pause verdoppelt sich bis
     `--max-pause`. Auch in der Pause gilt die Frist aus Schritt 4 (Prüfung alle 10 s): Bei Ablauf folgt der Halt,
     ohne weitere Runde.

   Die Frist läuft also über Prozessgrenzen und Pausen hinweg ab dem letzten tatsächlichen Verlust bzw. dem Start.
6. **Signale:**
   - **HUP** beendet eine Pause oder einen Halt und startet sofort eine Runde (`vpn_retry_requested`). Die
     72-h-Zählung beginnt dann neu. Gibt es keine gültigen Zugangsdaten (Halt aus Schritt 2), prüft das Skript erst
     erneut vor. Läuft `openvpn`, wirkt HUP nicht.
   - **TERM/INT** beendet `openvpn` mit TERM, wartet auf das Ende und endet mit 143 bzw. 130.
7. Halt heißt: Das Skript wartet nur noch auf Signale (`sleep` in kurzen Schritten bzw. `wait`). Es gibt keine
   Tunnelrouten mehr, der Sync geht für ViMP direkt (D440), und der Container läuft weiter.

Zustände für Tests (VPN8):

| Zustand | Ereignis | Folge |
|---|---|---|
| Runde, verbunden | `down` | Marker weg, `anchor = lost-at`, Frist läuft |
| Runde, nicht verbunden | Prüfung: `now − anchor ≥ Grenze` | TERM an `openvpn`, `vpn_halted reason=no_connection` |
| Runde | `openvpn` endet, war in der Runde verbunden | Pause zurücksetzen, `anchor` = Verlustzeit, sofort neue Runde |
| Runde | `openvpn` endet, nie verbunden, Frist nicht abgelaufen | `vpn_round_failed pause=<p>`, Pause `p`, dann `p = min(2p, max)` |
| Pause | Prüfung: Frist abgelaufen | `vpn_halted reason=no_connection`, keine Runde |
| Pause | Ablauf | Runde |
| Pause/Halt | HUP | `vpn_retry_requested`, `anchor = now`, Runde (bzw. erst Vorprüfung) |
| jeder | TERM/INT | `openvpn` beenden, Exit 143/130 |

### 5.3 Zusammenspiel mit dem Sync

- Ist der Tunnel unten, geht der Sync für ViMP direkt wie ohne VPN (D440). Solange die Uni das abweist, wird
  „refused“ zu `httpx.ConnectError` und `connect_error`; nach drei Fehlern greift D373 (`net_skipped`,
  `host_unreachable`), und Kurse mit Videos bleiben unvollständig wie heute. Am Sync ändert sich nichts.
- **Begründung D440:** Eine verlässliche Sperre des Direktwegs bräuchte eine Sperre schon vor dem Start des Syncs,
  erzwungenes DNS und eine IPv6-Behandlung (Codex-Review Runde 1, VPS-R1, VPS-R2). ViMP-Inhalte sind öffentlich; der
  Direktweg ist kein Sicherheitsproblem und nach Aufhebung der Sperre der gewünschte Weg.
- Geteilter Namespace (Probe P4, D492): `docker compose restart vpn` startet den Sync über `restart: true` in
  `depends_on` mit, beide teilen danach den Namespace. Ändert sich die Konfiguration von `vpn`, erstellt
  `docker compose up -d` beide neu. `docker compose up -d --force-recreate vpn` allein lässt den Sync mit nur `lo`,
  bis ein weiteres `docker compose up -d` ihn neu erstellt. Startet die Engine denselben Container `vpn` neu
  (`docker restart`, Neustart-Policy nach einem Absturz, der nach §5.2 nur bei einem Fehler im Skript vorkommt),
  bleibt der Sync ohne Netz; `docker compose up -d` repariert das nicht, nur `docker compose restart vpn` (R4).

## 6. Logs (D436)

Feste Zeilen auf stderr, Präfix `[upb-sync-vpn]`:

| Ereignis | Stufe | Felder |
|---|---|---|
| `vpn_starting` | INFO | — |
| `vpn_connected` | INFO | `routes=<n>` |
| `vpn_disconnected` | WARN | — |
| `vpn_round_failed` | WARN | `pause=<s>` |
| `vpn_retry_requested` | INFO | — |
| `vpn_halted` | ERROR | `reason=credentials_missing\|certificate_invalid\|certificate_expired\|no_connection` |
| `vpn_invalid_call` | ERROR | — (Exit 4) |

Die Ausgabe von OpenVPN (`verb 1`) geht ungeprüft auf stderr. `--suppress-timestamps` ist gesetzt. Es gibt keine
Datei unter `logs/` (Abweichung von D175 wie D397). Diese Ereignisse gehören nicht in den Fehlerkatalog von §7.3, weil
sie keine Codes der Python-Dienste sind.

## 7. Netz und DNS (D437)

- `vpn` hängt im Compose-Standardnetz wie bisher der Sync. Der Sync nutzt dessen Namespace, also auch dessen
  `/etc/resolv.conf` (Dockers Resolver) und `/etc/hosts` (Probe P5).
- OpenVPN ändert DNS nicht (`route-nopull`, kein `up`-Skript für DNS). `videos.uni-paderborn.de` wird öffentlich
  aufgelöst. Ob die öffentliche Adresse durch den Tunnel erreichbar ist, klärt L-VPN2 (O29). Falls nicht, bräuchte
  es ein Folgepaket mit dem Uni-DNS im Tunnel (R6).
- Ändert sich die Adresse während einer stehenden Verbindung, läuft die neue Adresse direkt (D440) und scheitert
  heute mit „refused“, bis die nächste Runde neu auflöst (R5).
- IPv6: Durch den Tunnel geht ViMP nur über IPv4. Das Compose-Standardnetz hat kein IPv6. Ein AAAA-Weg ginge direkt
  wie jeder andere Rückfall (D437, D440).
- Keine Ports, kein `extra_hosts` im Produkt. Calendar-sync und Syncthing nutzen eigene Namespaces.

## 8. Docker-Abnahme (durch einen Subagenten, Abnahme durch den Root; D439)

Umsetzung 2026-11-09: Der Docker-Host der Agenten hat kein `/dev/net/tun`; Testimage und Mock-Server laufen mit
`dev null`, Routen durch `tun0` bleiben Live-Checks (D490, Abschluss). A10 prüft das Verhalten aus Probe P4 (D492).

Im Wegwerfklon mit eigenem Projektnamen (`upb-sync-vpn-test`), synthetischer `.env` und Testnetz `internal: true`;
kein Paket verlässt das Testnetz. Eingaben kommen per Build oder `docker cp`, nicht per Bind-Mount (Docker-outside-of-
Docker). Testbausteine unter `services/vpn/acceptance/`:

- **Test-PKI:** Ein Wegwerf-Container mit `openssl` erzeugt sie. Sie umfasst eine CA, ein Serverzertifikat mit
  CN `vpn.test` und Client-`.p12`-Dateien mit synthetischem Passwort (gültig, abgelaufen, falsches Passwort). Dazu
  kommt eine `.p12` im Legacy-Format (RC2/3DES) für P9.
- **Mock-VPN-Server:** ein OpenVPN-Server aus demselben Alpine-Paketstand (`server 10.99.0.0 255.255.255.0`,
  `topology subnet`, `keepalive 5 15`). Auf `lo` trägt er die Adresse `10.98.0.10/32`. Dort lauscht das Mock-ViMP
  `openssl s_server -www` auf 443, also nur durch den Tunnel erreichbar.
- **Mock-PANDA:** `openssl s_server -www` im Testnetz, direkt erreichbar.
- **Testimage `vpn`:** `FROM upb-sync-vpn:local`, ersetzt nur `/etc/openvpn/upb-vpn.ovpn` durch die Testfassung.
  Diese entspricht der Produktfassung bis auf `remote`, `<ca>`, `verify-x509-name vpn.test` und `connect-retry 2 4`.
  Das Test-Override setzt `extra_hosts: vimp.test:10.98.0.10`, kurze Pausen und `command` mit Ziel `vimp.test`.
  Für A5 (b) gibt es eine zweite Testfassung mit `connect-retry-max 50`, damit `openvpn` bei Fristablauf noch
  intern wiederholt.
- **Zeitgrenzen für den Healthstatus (VPS-R4):** Sie folgen aus den Parametern des Produkt-Healthchecks (`interval`
  60 s, `timeout` 5 s, `retries` 3). Der Test liest sie per `docker inspect` aus dem Image und ändert sie nicht.
  `healthy` muss spätestens `interval + timeout + 5 s` nach dem Anlegen des Markers gelten, also 70 s. `unhealthy`
  muss spätestens `retries × interval + timeout + 10 s` nach dem Entfernen des Markers gelten, also 195 s. Marker und
  Zeilen prüft der Test getrennt davon mit eigenen, kürzeren Grenzen.

| Nr. | Fall | erfüllt, wenn |
|---|---|---|
| A0 | ohne Zusatzdatei | `docker compose config` ist gleich dem auf `main` vor dem Paket bis auf die neuen `validate-env`-Variablen; kein Dienst `vpn`, Sync ohne `network_mode` |
| A1 | mit Zusatzdatei | nur `sync` hat `network_mode: service:vpn`; `vpn` mit `cap_add` genau `NET_ADMIN`, `devices` genau tun, `read_only`, `tmpfs` `/run/vpn`, Umgebung genau die zwei VPN-Werte; `calendar-sync`, `encode-videos`, `validate-env`, `initialize-storage` unverändert; mit `compose.override.yaml` in `COMPOSE_FILE` bleiben dessen Volumes wirksam |
| A2 | Aufbau | Marker `/run/vpn/connected` und Zeile `vpn_connected routes=1` innerhalb von 30 s nach dem Start; Healthstatus getrennt: `healthy` innerhalb der abgeleiteten Grenze (70 s nach dem Marker); im Namespace `ip route get 10.98.0.10` → `tun0`, `ip route get <Mock-PANDA>` → `eth0`; HTTPS aus dem Sync-Container (httpx wie `Transport`, Test-CA) an `vimp.test` → 200, Absender beim Mock-ViMP aus `10.99.0.0/24`; an Mock-PANDA → 200 über `eth0` |
| A3 | Tunnel fällt aus | Mock-Server stoppen: (a) Marker weg, `/run/vpn/lost-at` gesetzt und Zeile `vpn_disconnected` spätestens `ping-restart` (15 s) + 10 s danach; (b) getrennt davon Healthstatus `unhealthy` innerhalb der abgeleiteten Grenze (195 s nach dem Entfernen des Markers); (c) `ip route get 10.98.0.10` → `eth0` wie ohne VPN (D440), der Request an `vimp.test` erreicht das Mock-ViMP nicht (Mock-Log ohne neue Verbindung; im Testnetz `connect_error` oder `connect_timeout`); Mock-PANDA weiter 200; `vpn` und Sync laufen weiter |
| A4 | Runden und Pausen | bei gestopptem Server Zeilen `vpn_round_failed` mit verdoppelter, gedeckelter Pause (Test: 5/10/10 s); Server wieder starten → nächste Runde verbindet, Pause zurückgesetzt |
| A5 | Frist und Halt (VPS-R3) | (a) nie verbunden, Server von Anfang an gestoppt, `--give-up-after 30`: `vpn_halted reason=no_connection` zwischen 30 s und 45 s nach dem Start, auch wenn gerade eine Pause läuft; (b) zuvor verbunden, danach erfolglose interne Wiederverbindungen: Tunnel steht 40 s mit `--give-up-after 20` (kein Halt, solange er steht), dann Server stoppen; Halt zwischen 20 s und 35 s nach `lost-at`, obwohl `openvpn` noch intern wiederholt; `openvpn` danach beendet; (c) nach dem Halt 60 s keine neue Zeile und kein `openvpn`-Prozess; ViMP-Route über `eth0` |
| A6 | HUP | `docker compose kill -s HUP vpn` im Halt → `vpn_retry_requested`, Verbindung steht wieder (Server läuft) |
| A7 | falsches Passwort, abgelaufenes Zertifikat, fehlende Werte | Halt mit `certificate_invalid`, `certificate_expired` bzw. `credentials_missing`; der Mock-Server zählt keinen Verbindungsversuch (Serverlog); `vpn` und Sync laufen; genau ein Wert gesetzt → `validate-env` Exit 4, nichts startet |
| A8 | Legacy-`.p12` | P9-Ergebnis bestätigt: verbindet (bzw. dokumentierter Halt `certificate_invalid` mit README-Hinweis) |
| A9 | Secrets | synthetisches Passwort, Base64-Wert und ein Teilstück davon erscheinen nicht in `docker compose logs` aller Dienste, nicht unter `logs/`, nicht in `/proc/*/cmdline` und nicht in `/proc/<openvpn>/environ` von `vpn`; `/run/vpn/*` hat Modus 0600; `docker inspect` des Syncs zeigt keinen VPN-Wert. Bekannte Grenze, nicht geprüft als Fehler: `docker inspect` von `vpn` und `validate-env` zeigt die Werte (D114, D434, F-VPN1) |
| A10 | Neuerstellen und Neustart (D492) | `docker compose up -d --force-recreate vpn` allein → Sync hat nur `lo`; danach `docker compose up -d` → Sync neu erstellt mit Netz; `docker compose restart vpn` → Sync mit neu gestartet, gleicher Namespace wie `vpn`, Netz wie in A2 |
| A11 | kein anderer Dienst im Tunnel | Netz-Namespace (`/proc/1/ns/net`) von `calendar-sync` ≠ `vpn`; `encode-videos` ohne Netz; nur `sync` teilt `vpn` |
| A12 | Rechte | `CapEff` von `start_vpn.sh` und `openvpn` genau `NET_ADMIN`; Sync `CapEff` 0 wie bisher; Wurzeldateisystem von `vpn` schreibgeschützt |
| A13 | Ausschalten | `COMPOSE_FILE` entfernen, `docker compose up -d --remove-orphans` → kein `vpn`, Sync wieder im Standardnetz |

## 9. Live-Checks des Nutzers (O29)

Erst nach Merge, mit dem echten Zertifikat, auf dem Server. Kein Agent verbindet sich mit dem Uni-VPN.

| Nr. | Schritte | erfüllt, wenn |
|---|---|---|
| L-VPN1 | `.p12` aus dem Serviceportal, `base64 -w0` in `VPN_CERTIFICATE`, Passwort, `COMPOSE_FILE` setzen; `docker compose up -d` | `docker compose ps vpn` `healthy`; Log `vpn_connected routes=<n ≥ 1>` |
| L-VPN2 | `docker compose exec sync python -c` mit einem HEAD auf `https://videos.uni-paderborn.de/` (Befehl in spec §6.2) | eine HTTP-Antwort statt `connect_error` |
| L-VPN3 | `docker compose exec vpn ip route get <Adresse von panda.uni-paderborn.de>` und `… <Adresse von videos.uni-paderborn.de>` | PANDA über `eth0`, ViMP über `tun0` |
| L-VPN4 | während `vpn` verbunden ist, das VPN auf dem Laptop verbinden | Antwort auf F-VPN2: Bleiben beide verbunden, oder meldet `vpn` `vpn_disconnected` bzw. der Laptop eine Trennung? |
| L-VPN5 | Pilot `docker compose run --rm sync --source panda --course <Kurs mit ViMP-Video>` (`PANDA_COURSE` entfällt mit D500) | Video geladen, kein `host_unreachable` |
| L-VPN6 | `COMPOSE_FILE` entfernen, `docker compose up -d --remove-orphans` | kein `vpn`; Lauf wie vorher (ViMP wieder `connect_error`) |
| L-VPN7 | nach einem Neustart des Hosts (oder des Docker-Daemons) mit eingeschaltetem VPN: Befehl aus L-VPN2 und `docker compose exec sync python -c "import socket; print(socket.if_nameindex())"` | der Sync hat `eth0`; sonst `docker compose restart vpn` (D492, Probe P4) |

Falls L-VPN1 mit `certificate_invalid` hält, obwohl das Passwort stimmt: Legacy-Format (R2, P9). Seit Plan
[vpn-usability](vpn-usability.md) (D512) nennt der Halt einen genauen Grund; Abhilfe je Grund: docs/operations.md,
Fehlerbehebung.

## 10. Tests (Pflicht → Test, Test zuerst)

| ID | Pflicht | Datei | Fälle |
|---|---|---|---|
| VPN1 | Prüfung der VPN-Werte (D434) | `packages/core/tests/test_env_checks.py` | beide leer gültig; nur einer gesetzt → Fehler am fehlenden Namen (beide Richtungen); gültige Base64 einer DER-Folge; Leerraum, Zeilenumbruch, falsches Alphabet, falsches Padding, 0 Bytes, 65 537 Bytes, erstes Byte ≠ `0x30` → Fehler; Passwort mit Steuerzeichen → Fehler; Meldungen ohne Wert |
| VPN2 | `validate-env` (D116, D434) | `services/util/tests/` | beide Namen in `SECRETS`; synthetische Werte erscheinen in keiner Ausgabe; Exit 4 bei genau einem Wert |
| VPN3 | Vorlage (D173, D432) | `tests/test_template_env.py` | `COMPOSE_FILES` um `services/vpn/compose.yaml`; `# COMPOSE_FILE=`, `# VPN_CERTIFICATE=`, `# VPN_CERTIFICATE_PASSWORD=""` je genau einmal mit Erklärung; `COMPOSE_FILE` als nicht interpolierte Variable erlaubt (seit D426 die einzige; Selbsttest: `COMPOSE_PROFILES` und `COMPOSE_PROJECT_NAME` bleiben Befunde) |
| VPN4 | Compose (D431–D434) | `tests/test_compose_contract.py` | Root-`include` unverändert (ohne vpn); `services/vpn/compose.yaml` hat genau die Dienste `vpn` und `sync`; `sync` nur mit `network_mode: service:vpn` und `depends_on.vpn` (`service_started`, `restart: true`); `vpn` mit Werten aus §3.3 (Image, `pull_policy`, Build, `init`, `restart`, `read_only`, `cap_drop` ALL, `cap_add` genau NET_ADMIN, `devices` genau tun, `security_opt`, `tmpfs`, `entrypoint`, `command`); keine `ports`, `volumes`, `secrets`, `env_file`, `privileged`, `network_mode`; VPN-Variablen nur in `vpn` und `validate-env`; `IMT_*`, `DAV_*` nicht in `vpn`; kein anderer Dienst in irgendeiner Compose-Datei mit `network_mode: service:vpn` |
| VPN5 | Layout und Dockerfile (D433) | `tests/test_repository_layout.py`, `tests/test_build_contract.py` | `services/vpn` mit `Dockerfile`, `Dockerfile.dockerignore`, `compose.yaml`, `config/`, `scripts/`, ohne `pyproject.toml` (Ausnahme wie syncthing); `FROM alpine:3.22@sha256:…`; `apk add` mit festen Versionen; `COPY --chmod=0755` mit `style-except`; `HEALTHCHECK` auf `/run/vpn/connected`; `ENTRYPOINT ["start_vpn.sh"]`; `.dockerignore` lässt nur `services/vpn/scripts/` und `services/vpn/config/` zu, keine `.env` |
| VPN6 | Zugangsdaten und Vorprüfung (D434, D435 (5)) | `tests/test_vpn_scripts.py` | Stubs `openssl`, `openvpn`, `ip`, `getent`, `base64` (echt), `sleep` im `PATH` protokollieren Argumente, stdin und Umgebung: fehlende Werte → `vpn_halted reason=credentials_missing`, kein `openvpn`; `openssl` scheitert → `certificate_invalid`; `checkend` scheitert → `certificate_expired`; Dateien 0600 mit erwarteten Bytes; kein Wert in Argumenten, Umgebung von `openssl`/`openvpn` oder Ausgabe |
| VPN7 | Routen (D431, D435 (1), D440) | `test_vpn_scripts.py` | Auflösung je Runde neu (zweite Runde mit anderer Stub-Antwort → andere `--route`); kein `ip route`-Aufruf mit `unreachable`, `blackhole` oder `prohibit`; `openvpn` mit `--route <ip> 255.255.255.255 vpn_gateway` je Adresse, `--config`, `--pkcs12`, `--askpass`, `--script-security 2`, Hooks; keine Adresse → Runde gescheitert, kein `openvpn` |
| VPN8 | Runden, Pausen, Frist, Halt, Signale (D435) | `test_vpn_scripts.py` | Zustandstabelle §5.2 mit Stub-Uhr bzw. kleinen Werten: Pausenfolge `p, 2p, …, max`; Rücksetzen nach Verbindung; Anker = Start, HUP oder `lost-at` (eine lange stehende Verbindung führt nach dem Verlust nicht sofort zum Halt); Halt bei Fristablauf in einer Pause und während eines noch laufenden, nicht verbundenen `openvpn` (TERM an den Stub), ohne weiteren `openvpn`-Aufruf; HUP in Pause und Halt; HUP während `openvpn` wirkungslos; TERM beendet `openvpn` und endet 143; ungültige Argumente → Exit 4 `vpn_invalid_call` |
| VPN9 | Hook (D435, D436) | `test_vpn_scripts.py` | `up` legt Marker und `connected-once` an, Zeile `vpn_connected routes=<n>`; `down` entfernt den Marker, schreibt `lost-at` (Stub-Uhr) und die Zeile `vpn_disconnected`; unbekanntes Argument → Exit 4 |
| VPN10 | Konfiguration (D431, D437) | `test_vpn_scripts.py` | `upb-vpn.ovpn` gleich der Universitätsdatei 4.2 (Prüfsumme der Vorlage im Test) bis auf genau die Liste in §5.1; genau ein `remote vpn.uni-paderborn.de 1194 udp`; kein `redirect-gateway`, `auth-user-pass`, `up`, `down`, `dhcp-option` |
| VPN11 | Skriptstil | `test_vpn_scripts.py` | `sh -n`; Modus 0755; `#!/bin/sh`, `set -eu`; kein `set -x`; kein `curl`/`wget`; `VPN_CERTIFICATE` und `VPN_CERTIFICATE_PASSWORD` nur in `printf`- und `unset`-Zeilen |

Feste Pfade (`/run/vpn`, `/etc/openvpn/upb-vpn.ovpn`) stehen je Skript in einer Zeile am Anfang. VPN6–VPN9 laufen
mit Kopien, in denen nur diese Zeilen auf temporäre Ordner zeigen (wie device-sync §10).

## 11. Schritte (Test zuerst; je Schritt ein Conventional Commit)

| Nr. | Inhalt | Prüfung |
|---|---|---|
| 0 | Probe im Wegwerfprojekt, kein Produktcode; Ergebnis in den Abschluss. P1: `docker compose config` mit `COMPOSE_FILE` (mit und ohne `compose.override.yaml`) zeigt aufgelösten Buildkontext Root, gemergtes `depends_on` und `network_mode` des Syncs. P2: Digest `alpine:3.22` per `docker buildx imagetools inspect` (nur Manifest), Paketversionen `openvpn`, `iproute2`, `openssl` in Alpine 3.22. P3: gegen den Mock-Server: `route-nopull` mit `--route <ip>` setzt nur die Hostroute; vom Server gesendete Routen und `redirect-gateway` wirken nicht; ein zweiter Name mit derselben Zieladresse (`extra_hosts: vimp-alias.test:10.98.0.10`) geht ebenfalls durch den Tunnel (`ip route get` → `tun0`, Mock-ViMP sieht Absender aus `10.99.0.0/24`), ein Name mit anderer Adresse über `eth0`; nach Abbau geht die Adresse über `eth0`. P4: Verhalten des Syncs bei `up -d --force-recreate vpn` und `restart vpn`. P5: `/etc/hosts` und `resolv.conf` im geteilten Namespace. P6: OpenVPN-Quelle der gepinnten Version: Was gibt `verb 1` aus (keine gesendeten Optionen, kein Inhaber des Client-Zertifikats); wird `auth-token` geschwärzt? P7: `EHOSTUNREACH` → `httpx.ConnectError`. P8: OpenVPN endet nach `connect-retry-max`, auch im Fall „zuvor verbunden, danach erfolglose interne Wiederverbindungen“ (nach `ping-restart`); `--route-pre-down` läuft bei jedem Abbau, auch vor der internen Wiederverbindung; falls nicht, Ausweg `pull-filter ignore ping-restart` plus `ping-exit` bzw. Management-Schnittstelle (Ergebnis an den Root). P9: Legacy-`.p12` mit `openssl pkcs12` und `openvpn` (mit und ohne `-legacy` bzw. `--providers legacy default`) | Probenergebnisse im Plan; Abweichungen von spec §6.2 an den Root |
| 1 | `feat(util): check the VPN certificate settings` (VPN1–VPN3 ohne Compose-Teil): `env_checks`, `validate_env.SECRETS`, `services/util/compose.yaml`, `template.env` (§12); AGENTS.md (zwei Namen in der Ausnahme, Wortlaut §12) | `uv run pytest packages/core/tests services/util/tests tests/test_template_env.py -q` grün |
| 2 | `feat(vpn): add the optional VPN service for ViMP` (VPN4–VPN11): `services/vpn/*`, Tests | `uv run pytest tests -q` grün; `docker compose config --quiet` mit und ohne `COMPOSE_FILE` (synthetische `.env`) |
| 3 | `docs: describe the optional VPN` (README §12; spec §6.2 an Proben angleichen) | `git diff --check`; `check-contracts` 0; Doku-Tests grün |
| 4 | `test(vpn): add the Docker acceptance` (`services/vpn/acceptance/`) und Abnahme §8 (Subagent) | A0–A13 grün |
| 5 | Abschluss im Plan | — |

## 12. Wortlaut Vorlage, AGENTS.md und README

`template.env`, nach dem Kalenderblock (und nach dem Block des Gerätesyncs):

```
# Optional: Uni-VPN nur für Videos aus ViMP (spec §6.2). Zum Einschalten COMPOSE_FILE auf
# compose.yaml:services/vpn/compose.yaml setzen (mit compose.override.yaml:
# compose.yaml:compose.override.yaml:services/vpn/compose.yaml) und beide VPN-Werte setzen. Wirkt nach docker compose up -d.
# COMPOSE_FILE=
# Netzwerkzertifikat aus dem Serviceportal (.p12) als Base64 in einer Zeile: base64 -w0 Network_Certificate.p12
# VPN_CERTIFICATE=
# Importpasswort des Zertifikats, Syntax wie IMT_PASS; jedes Dollarzeichen als $$.
# VPN_CERTIFICATE_PASSWORD=""
```

AGENTS.md, Abschnitt „Daten und Sicherheit“, Ausnahme zu D57 (F-VPN1 (A), entschieden 2026-11-08; nur diese zwei
Werte). Bisher: „Der Operator darf seine IMT- und DAV-Zugangsdaten (`DAV_PASSWORD`) selbst in der ignorierten lokalen
`.env` als Startkonfiguration pflegen.“ Neu:

```
  `.local/agents/`. Enge Ausnahme (Nutzer 2026-10-28, D57; erweitert 2026-11-08, D434): Der Operator darf
  seine IMT- und DAV-Zugangsdaten (`DAV_PASSWORD`) sowie, nur für den optionalen VPN-Dienst, das
  Netzwerkzertifikat als Base64 und dessen Importpasswort (`VPN_CERTIFICATE`, `VPN_CERTIFICATE_PASSWORD`)
  selbst in der ignorierten lokalen `.env` als Startkonfiguration pflegen.
```

Am Ende desselben Absatzes, nach „… keine Werte aus der Umgebung.“, kommt ein Satz dazu:

```
  Die VPN-Werte erhalten nur `vpn` und `validate-env`; wie alle Werte aus `environment:` sind sie für
  Docker-Berechtigte in `docker inspect` sichtbar (bekannte Grenze, D114, D434).
```

Sonst ändert sich an AGENTS.md nichts. Die Zertifikatsdatei selbst (`.p12`) liegt nie im Repository.

README, neuer Abschnitt „Uni-VPN für ViMP (optional)“. Er beschreibt:

- Anlass und Umfang: nur ViMP durch den Tunnel.
- Zertifikat im Serviceportal (Benutzerverwaltung → Netzwerk Einstellungen → Neues Zertifikat erstellen, Version 2)
  und `base64 -w0`.
- Die `.env`-Zeilen samt dem Hinweis zu `compose.override.yaml` in `COMPOSE_FILE`.
- Prüfen mit `docker compose ps vpn`, `docker compose logs vpn` und dem Befehl aus L-VPN2.
- Pausen, Halt und `docker compose kill -s HUP vpn`.
- Dass eine `.env`-Änderung erst mit `up -d` wirkt.
- Ausschalten mit `--remove-orphans`.
- Dass eine Verbindung je Person die VPN-Sitzung auf dem Laptop verdrängen kann (F-VPN2).
- Dass ein abgelaufenes Zertifikat zum Halt führt.
- Was der Dienst nicht tut: keine anderen Dienste, keine Uni-DNS, kein IPv6.

## 13. Risiken

| Nr. | Risiko | Gegenmaßnahme |
|---|---|---|
| R1 | Eine Verbindung je Person: Server und Laptop verdrängen sich gegenseitig, mit Pausen ein Hin und Her | Pausen ab 15 min; L-VPN4; Dauerverbindung vom Nutzer gewählt (F-VPN2); bei Konflikt Zeitfenster als Folgepaket (D438 (B)) |
| R2 | OpenSSL 3 liest ein Legacy-`.p12` (RC2/3DES) nicht | P9, A8; `-legacy` bzw. `--providers legacy default`; sonst README: Zertifikat neu exportieren |
| R3 | Nutzungsbedingungen des Uni-VPN verbieten eine Dauerverbindung eines Servers [V] | O29; Nutzer klärt; Ausschalten ist eine Zeile |
| R4 | Neustart von `vpn` durch die Engine (Absturz, `docker restart`) oder `up -d --force-recreate vpn` allein lässt den Sync ohne Netz (geteilter Namespace, D492) | Skript endet nur auf Signal; `depends_on.restart: true`; P4, A10, L-VPN7; README und spec §6.2: nach jedem Eingriff `docker compose restart vpn`, nie `--force-recreate vpn` allein |
| R5 | ViMP wechselt die Adresse während einer stehenden Verbindung | neue Adresse geht bis zur nächsten Runde direkt (D440); neue Auflösung je Runde, bestmöglich; L-VPN5; Folgepaket: periodisches Nachauflösen |
| R6 | Öffentlich aufgelöste Adresse ist durch den Tunnel nicht erreichbar (Split-DNS) | L-VPN2; Folgepaket mit Uni-DNS im Tunnel |
| R7 | Zertifikat läuft ab, ViMP fehlt unbemerkt | Halt `certificate_expired`, `unhealthy`; D373-Zeilen im Lauf; README |
| R8 | OpenVPN-Ausgabe enthält mehr als erwartet | `verb 1`; P6; A9 |
| R9 | Host ohne `/dev/net/tun` | Start scheitert mit Docker-Meldung; nur mit Zusatzdatei |
| R10 | Nutzer setzt `COMPOSE_FILE` ohne `compose.override.yaml` und verliert Bind-Mounts | Vorlage und README nennen beide Zeilen; A1 |
| R11 | Base64-Zeile in der `.env` sehr lang oder umbrochen | `validate-env` (VPN1) mit Meldung am Namen |
| R12 | Paket device-sync ändert dieselben Dateien | Umsetzung nach dessen Merge (B14) |

## 14. Definition of Done

- AGENTS.md nach §12 ergänzt (F-VPN1 entschieden), nur um die zwei VPN-Werte.
- Schritte 0–4 committet, jeder Schritt mit den genannten Tests grün, ganze Suite grün.
- Docker-Abnahme A0–A13 grün im Wegwerfklon, ohne Paket außerhalb des Testnetzes; Ergebnisse im Abschluss.
- Ohne `COMPOSE_FILE` keine Änderung am bisherigen Betrieb außer den zwei neuen, leeren Variablen in
  `validate-env` (A0).
- Kein VPN-Wert in Ausgaben, Logs, Argumenten oder der Umgebung von `openvpn` (A9, VPN6).
- spec §6.2 entspricht den Proben; README und `template.env` nach §12.
- Review-Gate nach AGENTS.md bestanden; Abschluss unten ausgefüllt. Live-Checks L-VPN1–L-VPN6 liegen beim Nutzer.

## 15. Annahmen und offene Fragen

- Entschieden: D430 (optional, Zusatzdatei über die `.env`, Umfang abwägen); D431, D434, D438 (Nutzer 2026-11-08,
  „VPN, ja sollte erst mal passen.“: F-VPN1 (A) Zugangsdaten in der `.env`, F-VPN2 (A) Dauerverbindung, F-VPN3 nur ViMP).
- Provisorisch: D432, D433, D435–D437, D439; D440 (Entscheidung des Root nach Codex-Review Runde 1: ohne Tunnel
  direkt, keine Sperre).
- Offen bleiben nur Fakten (O29, Live-Checks L-VPN1–L-VPN6), keine Nutzerfragen.
- Vermutungen [V]: Zertifikatsanmeldung berührt die IMT-Sperre nicht; öffentliche ViMP-Adresse ist durch den Tunnel
  erreichbar; Uni-VPN erlaubt eine Dauerverbindung (O29).

## Abschluss

- **Auftrag (Root, 2026-11-09):** Umsetzung dieses Plans (freigegeben; spec §6.2, D430–D440, request-policy Nachtrag
  VPN) test-first je Schritt, auf `main` 54cd8d8 statt d4f5613. Abgleich mit `main`: device-sync gemergt (kein
  `COMPOSE_PROFILES` mehr, D426), login-backoff, field-fixes-3/4, paul-c2 (Entscheidungen bis D480, neue ab D490); README
  kurz halten, Betriebsdetails in spec und Plan. Nutzerentscheidungen: F-VPN1 (A), F-VPN2 (A), F-VPN3 (nur ViMP), Zitat
  „VPN, ja sollte erst mal passen.“ (2026-11-08). Grenzen: kein Kontakt zu Uni-Systemen, keine echte VPN-Verbindung,
  keine echten Zugangsdaten; Docker nur im Wegwerfklon unter `/tmp` mit eigenen Projektnamen und Tags; kein Merge,
  keine Tags.
- **Basis-Commit:** 54cd8d8 (Tag `pkg/vpn/start`); Branch `feat/vpn`, Worktree `.local/agents/worktrees/vpn`.
- **Schritt 0, Proben (2026-11-09, Wegwerf-Container und -Projekte unter `/tmp`, internes Netz):**
  - P2: `alpine:3.22` Index-Digest `sha256:49340b34…e898f` (3.22.8, `docker buildx imagetools inspect`); `apk policy`:
    `openvpn` 2.6.20-r0, `iproute2` 6.15.0-r0, `openssl` 3.5.9-r0.
  - **Befund tun:** Der Docker-Host der Agenten hat kein `/dev/net/tun`, `mknod` ist auch mit `--privileged` verboten.
    Proben und Abnahme laufen mit `dev null`; der Mock-Server ist ein Punkt-zu-Punkt-TLS-Server (D490).
  - P1: Mit `COMPOSE_FILE=compose.yaml:services/vpn/compose.yaml` ist der Buildkontext der Root, `sync` hat
    `network_mode: service:vpn`, kein `networks`, und `depends_on` ist zusammengeführt. Mit `compose.override.yaml` in
    `COMPOSE_FILE` bleiben dessen Bind-Mounts; ohne es dort gelten Volumes (R10).
  - P3 (nur Konfiguration, ohne tun): `route-nopull` verwirft gesendete `route`, `redirect-gateway` und `dhcp-option`;
    `route-gateway` gilt, `vpn_gateway` löst auf, der Hook sieht genau `route_network_1` der eigenen Hostroute. Routen
    durch `tun0` sind hier nicht prüfbar.
  - P4: `restart vpn` startet `sync` mit; `up -d --force-recreate vpn` allein lässt `sync` ohne Netz bis zum nächsten
    `up -d`; ein Neustart durch die Engine ebenso, den nur `restart vpn` repariert (D492).
  - P5: geteilter Namespace mit gleicher `resolv.conf` und `/etc/hosts` (auch `extra_hosts` von `vpn`).
  - P6, P8, P9: siehe D491. P8: `route-pre-down` läuft beim Abbau nach `ping-restart`; danach endet OpenVPN wegen
    `auth-nocache` mit Exit 1, es gibt keine interne Wiederverbindung. P9: Legacy-`.p12` nur mit `-legacy` bzw.
    `--providers legacy default`.
  - P7: `ENETUNREACH` (101) und `EHOSTUNREACH` (113) werden zu `httpx.ConnectError`.
- **Umsetzung (rot → grün, je Schritt ein Commit):**
  - Schritt 1 `6bb7d3a` `feat(util): check the VPN certificate settings` (VPN1–VPN3, AGENTS.md nach §12): rot 70 failed,
    298 passed; grün 368 passed. Mit `tests/test_locations.py` nach `generate_locations.py --write`: 3176 passed.
  - Schritt 2 `03018f4` `feat(vpn): add the optional VPN service for ViMP` (VPN4–VPN11): rot 42 failed und 44 errors
    bei 63 passed; grün `tests/` 681 passed. Der Rauchtest im Alpine-Image zeigte zwei Fehler, beide zuerst als Test
    (rot, dann grün): Hook mit Pfad (feste Zeile `HOOK=`) und `--tmp-dir /run/vpn` (D491 (1)). `tests/test_vpn_scripts.py`
    viermal hintereinander 49 passed.
  - `20714c5` `chore(dev): classify the English words of the VPN service` (`rename_to_english.py check` danach 0).
  - Schritt 3 `22b9e81` `docs: describe the optional VPN` (README kurz, spec §6.2, E24, O29, D432, D490–D492).
  - Schritt 4 `7ce9047` `test(vpn): add the Docker acceptance` (Layouttest rot 1 failed, dann grün).
- **Abweichungen vom Plan (mit Grund):**
  - Abnahme mit `dev null` statt tun (D490). Testimage zusätzlich mit `dev null`, `route-noexec`, `ifconfig-noexec`,
    `hand-window`; Test-Override mit `devices: !reset []`. Serverausfall als `docker compose pause` des Mock-Servers,
    damit sein Name auflösbar bleibt. Keine zweite Testfassung mit `connect-retry-max 50` (OpenVPN wiederholt nach
    P8 nie selbst), dafür für A5 (b) eine mit `hand-window 40`. Das Testimage baut auf dem Wegwerf-Tag des
    Produktimages auf, nicht auf `upb-sync-vpn:local`. Python-Dienste aus einem Offline-Wegwerf-Image wie D422.
  - A2 und A3 (c) ohne Routen durch `tun0`, ohne HTTPS durch den Tunnel und ohne „über `eth0`“ (internes Netz ohne
    Standardroute): geprüft sind die Hostroute im Aufruf, die verworfenen Push-Optionen und ViMP mit `ConnectError`
    ohne Tunnel. A10 prüft das Verhalten aus P4 statt „Sync wird mit erstellt“ (D492).
  - Konfiguration: `redirect-gateway` und `pkcs12` auskommentiert statt entfernt (der Weg der Universitätsdatei);
    VPN10 prüft die Prüfsumme der Universitätsdatei nach dem Rückgängigmachen genau dieser Abweichungen.
  - `start_vpn.sh`: Hook mit Pfad und `--tmp-dir` (D491 (1)); immer Legacy-Provider (D491 (2)); Vorprüfung vor jeder
    Runde (D491 (4)); Adressen aller Hosts zusammen dedupliziert; HUP setzt auch die Pause auf `--first-pause` zurück;
    der Hook setzt selbst `umask 077`. VPN11 erlaubt die Namen der Werte außer in `printf` und `unset` auch in der
    Prüfung `[ -n … ]` (Builtin).
  - `template.env`: Wortlaut §12, die lange Zeile umbrochen. README nur ein kurzer Abschnitt (Auftrag); Zertifikat,
    Prüfbefehl L-VPN2, Neustarts, Grenzen stehen in spec §6.2 „Betrieb“. Neuer Live-Check L-VPN7 (D492).
  - `pyproject.toml`: `exclude` um `services/vpn` (wie D423), sonst bricht `uv run` ab.
- **Abnahme:**
  - Ganze Suite (7ce9047, `.venv` im `PATH`): 5724 passed, 18:55 min. `rename_to_english.py check` 0 Befunde, `check-contracts` 0 Befunde,
    `generate_locations.py --check` 0, `uv lock --offline --check` gültig, `shellcheck` der vier neuen Skripte sauber,
    Stilprüfung `check_dockerfile_style.sh` des Dockerfiles ok, `git diff --check main...HEAD` sauber;
    `docker compose config --quiet` mit und ohne `COMPOSE_FILE` und mit Override gültig.
  - Docker A0–A13 (2026-11-09, Projekt `upbvpnaccept553f3116`, Klon von 7ce9047; Code wie HEAD): **45 von 45 Punkten
    grün, 525 s**, danach kein Container, Volume oder Netz des Projekts übrig; Proben-Images und das gezogene
    Alpine-Image entfernt. Externer Zugriff nur der Build des VPN-Images (Alpine per Digest, `apk`). Ergebnisse: A0
    `docker compose config` ohne `COMPOSE_FILE` gleich `pkg/vpn/start` bis auf die zwei leeren Werte von `validate-env`,
    kein `vpn`. A1 nur `sync` im Namespace von `vpn`, übrige Dienste unverändert; `vpn` mit `NET_ADMIN`, einem Gerät
    `/dev/net/tun`, `read_only`, `tmpfs`, genau zwei Werten; mit Override bleiben dessen Bind-Mounts. Paketstände im
    Image wie gepinnt. R9: auf diesem Host scheitert der Produktstart mit „error gathering device information while
    adding custom device "/dev/net/tun"“. A2 `vpn_connected routes=1` und Marker nach 3,3 s, `healthy` 4 s danach
    (Start-Intervall von Docker), Healthcheck 60 s/5 s/3; Push-Optionen verworfen; genau eine Hostroute im Aufruf;
    gleicher Namespace; Mock-PANDA 200 mit Absender `vpn`; ViMP ohne Tunnel `ConnectError`, Mock-ViMP ohne Verbindung.
    A3 (a) nach 13 s Marker weg, `lost-at`, `vpn_disconnected`; (b) `unhealthy` nach 165 s; (c) ViMP `ConnectError`,
    PANDA 200, beide Dienste laufen. A4 Pausen 5/10/10 s, Server zurück → verbunden, danach wieder 5 s. A5 (a) Halt
    35,5 s nach dem Start; (b) 40 s verbunden ohne Halt (Frist 20 s), dann Halt 24,4 s nach `lost-at` während des
    Handshakes der nächsten Runde (keine `vpn_round_failed` dazwischen), `openvpn` beendet; (c) 60 s keine Zeile, kein
    `openvpn`, keine Tunnelroute. A6 HUP im Halt → `vpn_retry_requested`, verbunden. A7 falsches Passwort, abgelaufenes
    Zertifikat, beide leer → Halt mit `certificate_invalid`, `certificate_expired`, `credentials_missing`, kein
    Verbindungsversuch am Server; genau ein Wert → `validate-env` Exit 4, `vpn` und `sync` nicht gestartet. A8 Legacy-
    `.p12` verbindet. A9 Passwort, Base64-Wert und ein Stück davon in keinem Compose-Log und nicht unter `logs/`, in
    keiner `cmdline` und nicht in der Umgebung von `openvpn`; `/run/vpn/*` 0600; `docker inspect` von `sync` ohne
    VPN-Wert (bekannte Grenze: `vpn` zeigt sie). A10 `--force-recreate vpn` allein: `sync` nur `lo`, nach `up -d` neu
    erstellt mit Netz; `restart vpn` startet `sync` mit, danach gleicher Namespace und PANDA 200. A11 nur `sync` mit
    `container:<vpn>`, `calendar-sync` im Standardnetz, `encode-videos` und die One-shots `none`. A12 `CapEff` von
    `start_vpn.sh` und `openvpn` 0x1000 (`NET_ADMIN`), `sync` 0, `ReadonlyRootfs`. A13 ohne Zusatzdatei mit
    `--remove-orphans`: kein `vpn`, `sync` im Standardnetz. Frühere Läufe mit Harness-Fehlern (`run1.txt`–`run4.txt`,
    Lauf 4 schon 45/45) unter `.local/agents/scratch/vpn/`, Lauf 5 in `run5.txt`.
  - Nicht durch die Abnahme belegt (Live-Checks L-VPN1–L-VPN7): Routen durch `tun0`, ViMP durch den Tunnel, PANDA über
    `eth0` mit Standardroute, das echte Uni-VPN, ein Neustart des Daemons oder Hosts (D490, D492).
- **Entscheidungen:** D490–D492 neu, provisorisch (Annahme des Umsetzers, vom Root zu bestätigen); D432 ohne
  `COMPOSE_PROFILES` (seit D426).
- **Review-Runden:**
  - Codex-Code-Review Runde 1 (HEAD 281d844, Urteil freigabefähig): VPN-R1 [medium], nur Doku: §5.3, R4 und A10
    beschrieben nach einem Absturz von `vpn` die Wiederherstellung durch `docker compose up -d` bzw. ein automatisches
    Neuerstellen des Syncs, entgegen D492 und der Abnahme. Behoben: §5.3, R4 und A10 unterscheiden Neustart durch die
    Engine (nur `docker compose restart vpn` hilft) und Neuerstellen durch Compose; spec §6.2 und README nannten den
    Weg schon richtig, unverändert.
