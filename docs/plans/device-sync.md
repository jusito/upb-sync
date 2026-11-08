# Plan device-sync: Gerätesync mit Syncthing

Status: Entwurf 2026-11-08, Freigabe von Spec und Plan nach D71 · Spec-Paket: [device-sync-spec](device-sync-spec.md)
· Grundlage: [decisions.md](../decisions.md) D390 und D399 (Nutzer, entschieden 2026-11-08), D391–D398 (provisorisch);
D114, D116, D120, D132, D159, D173, D175, D281; [spec.md](../spec.md) §5.7 und die dort genannten Stellen in §1, §2,
§5.2, §6, §6.1, §8 (E23), §9 (O28) · Code `main` 97c2e47.

## 1. Ziel und Abgrenzung

**Anlass (Nutzer, 2026-11-08):** „Und wir brauchen jetzt noch eine Möglichkeit zum synchronisieren. Vorschläge?“ –
„Also mit Endgeräten“ – „1. Die Antwort ist "Ja!" 2. Ja war auch meine erste Wahl, wollte nur wissen ob du noch andere
Ideen hast. Nutze ich auch schon. Dann extra Dienst und in der .env werden syncthing "ids" konfiguriert mit denen
geteilt wird, wäre so meine naive Idee. Du hast in deiner Umgebung auch schon funktionierende Skripte um syncthing zu
"bedienen" evt hilfreich.“ – „Könnte anderer Host sein, dann musst du selber testen. Evt mit zwei syncthing instanzen
via docker.“

**Ziel:**

1. Ein optionaler, eigener Syncthing-Dienst (Profil `device-sync`) sendet `data/` als **Send Only** an die Geräte in
   `SYNCTHING_DEVICES` (D390, D391, D394).
2. Er liest `data/` nur. Einzige Schreibstelle sind `.stfolder` und `.stignore` beim ersten Einrichten (D393).
3. Er konfiguriert Ordner und Geräte bei jedem Start selbst; auf dem Server ist kein GUI-Schritt nötig (D395).
4. Die GUI ist nur auf `127.0.0.1` erreichbar und durch ein Passwort aus der `.env` geschützt; das Passwort erscheint
   in keiner Ausgabe (D396).
5. Ohne Profil ändert sich nichts.
6. Docker-Abnahme mit zwei Syncthing-Instanzen, ohne Netz außerhalb des Testnetzes (D399).

**Nicht Teil:** Änderungen an Sync, Kodierdienst, Kalenderdienst oder an der Ablage selbst (Garantie 4 und D281
bleiben). Ebenso nicht: Konfiguration der Geräte des Nutzers (README beschreibt sie), Verschlüsselte Ordner
(untrusted devices), WebDAV, rclone, Paperless (D390), automatische Digest-Updates (eigener Commit je Update, D391).

## 2. Befunde (Code `main` 97c2e47; Syncthing v2.1.7, gelesen 2026-11-08)

| Nr. | Befund | Quelle |
|---|---|---|
| B1 | Image `syncthing/syncthing:2.1.7`, Index-Digest `sha256:2b71da7c…f7546`, gleich `:2.1` und `:2`; amd64, arm64, arm/v7 | `docker buildx imagetools inspect` (kein Pull) |
| B2 | Image: alpine; `ENV PUID=1000 PGID=1000 HOME=/var/syncthing STGUIADDRESS=0.0.0.0:8384 STHOMEDIR=/var/syncthing/config`; `VOLUME /var/syncthing`; `EXPOSE 8384 22000/tcp 22000/udp 21027/udp`; Healthcheck `curl 127.0.0.1:8384/rest/noauth/health` alle 1 min; `ENTRYPOINT ["/bin/entrypoint.sh", "/bin/syncthing"]` | `Dockerfile` (Tag v2.1.7) |
| B3 | `entrypoint.sh`: als root `setcap -r` (Fehler ignoriert), `chown PUID:PGID $HOME` (nicht rekursiv, Fehler ignoriert), dann `su-exec`; sonst `exec "$@"` | `script/docker-entrypoint.sh` |
| B4 | Ordnerprüfung: nur `Stat(<ordner>/<markerName>)`; selbst angelegt wird nur der Standard `.stfolder`; `.stignore` nur im Ordner | `lib/config/folderconfiguration.go` |
| B5 | `syncthing generate --gui-user --gui-password=- --no-port-probing`: liest eine Zeile von stdin, lädt eine vorhandene Konfiguration, ändert nur GUI-Nutzer und -Passwort (bcrypt); legt Schlüssel und Konfiguration an, wenn sie fehlen; v2 legt keinen Standardordner an | `cmd/syncthing/generate/generate.go`, `lib/syncthing/utils.go` |
| B6 | `syncthing cli`: liest `STGUIADDRESS`/`STGUIAPIKEY`; sind beide leer, Adresse und API-Schlüssel aus `config.xml`; nur eines gesetzt → Fehler. Im Image ist `STGUIADDRESS` gesetzt | `cmd/syncthing/cli/main.go`, `client.go` |
| B7 | Unterbefehle `serve` (Standard), `cli`, `device-id`, `generate`; `--home`/`STHOMEDIR` gilt für alle; `STNOUPGRADE` | `cmd/syncthing/main.go` |
| B8 | Eine handgeschriebene `config.xml` bekäme für Felder eines `<folder>` Nullwerte (Standardwerte nur auf oberster Ebene) | `lib/config/config.go` `ReadXML` |
| B9 | `tests/test_repository_layout.py` verlangt je Dienstordner `Dockerfile`, `Dockerfile.dockerignore`, `compose.yaml`, `pyproject.toml`; `tests/test_compose_contract.py` verlangt Containerpfade unter `/srv/upb-sync/`, jeden `environment`-Wert als `${VAR:-standard}` und jede Variable auch in `validate-env`; `tests/test_template_env.py` verlangt, dass die Vorlage nur interpolierte Variablen nennt | Tests `main` 97c2e47 |
| B10 | `data/` enthält als interne Namen nur `.tmp-<8 hex>` (D159) und `.tmp-move-r<cmid>`/`.tmp-move-m<cmid>` (D217); Löschphase und Aufräumen fassen fremde Dateien nicht an (D281, D159 (7)); DEL2 prüft `.stignore`, `.stfolder` nur in Kursordnern | spec §5.2, §5.6; `services/sync/tests/test_deletion_run.py` |
| B11 | Docker im Devcontainer ist Docker-outside-of-Docker: Bind-Mounts lösen Hostpfade auf, ein Klon unter `/tmp` ist für den Daemon unsichtbar; Images aus Buildkontext gehen | Arbeitsumgebung |

## 3. Dienste, Image und Compose (D391, D392)

### 3.1 Dateien

```
services/syncthing/
  Dockerfile                 # Stage runtime: FROM syncthing/syncthing:2.1.7@sha256:2b71da7c…, COPY Skripte und Vorlage
  Dockerfile.dockerignore    # nur services/syncthing/scripts/ und services/syncthing/config/
  compose.yaml
  config/stignore
  scripts/initialize_syncthing.sh
  scripts/start_syncthing.sh
  scripts/configure_syncthing.sh
```

Dockerfile (Wortlaut; Kommentarzeile nach container-style):

```dockerfile
# UPB Sync: Syncthing für den Gerätesync (spec §5.7, D391); nur Skripte und .stignore-Vorlage auf dem offiziellen Image.
FROM syncthing/syncthing:2.1.7@sha256:2b71da7c0d0a91a6ae5285ad079226fecc0a365d08b27720e1f7037b018f7546 AS runtime
# style-except: runtime_command Start, Einrichtung und Abgleich des Dienstes (plan device-sync §4–§6)
COPY --chmod=755 services/syncthing/scripts/initialize_syncthing.sh \
    services/syncthing/scripts/start_syncthing.sh \
    services/syncthing/scripts/configure_syncthing.sh \
    /usr/local/bin/
COPY --chmod=644 services/syncthing/config/stignore /usr/local/share/upb-sync/stignore
```

Kein `USER`: Das Basisimage läuft als root nur bis zum Entrypoint; Compose setzt `user:` je Dienst (unten).

### 3.2 Compose (Skizze; maßgeblich sind spec §5.7 und die Tests DS4)

```yaml
# UPB Sync: Gerätesync mit Syncthing (Profil device-sync, spec §5.7, D390–D399); sendet data/ nur lesend an die
# Geräte in SYNCTHING_DEVICES. Betrieb aus dem Root; ohne Profil läuft nichts davon.
name: upb-sync
include:
  - ../util/compose.yaml
x-syncthing: &syncthing
  build: {context: ../.., dockerfile: services/syncthing/Dockerfile, target: runtime}
  image: upb-sync-syncthing:local
  pull_policy: build
  profiles: [device-sync]
  init: true
  read_only: true
  cap_drop: [ALL]
  security_opt: [no-new-privileges:true]
services:
  syncthing-init:
    <<: *syncthing
    restart: "no"
    network_mode: none
    user: "0:0"
    cap_add: [CHOWN, SETUID, SETGID]
    command: [/usr/local/bin/initialize_syncthing.sh]   # Entrypoint des Images: chown $HOME, su-exec
    environment:
      PUID: "${SYNC_UID:-1000}"
      PGID: "${SYNC_GID:-1000}"
    depends_on:
      validate-env: {condition: service_completed_successfully}
      initialize-storage: {condition: service_completed_successfully}
    volumes:
      - {type: volume, source: data, target: /srv/upb-sync/data}
      - {type: volume, source: syncthing, target: /var/syncthing}
  syncthing:
    <<: *syncthing
    restart: unless-stopped
    hostname: upb-sync
    user: "${SYNC_UID:-1000}:${SYNC_GID:-1000}"
    command: [/usr/local/bin/start_syncthing.sh]
    environment:
      SYNCTHING_GUI_PASSWORD: "${SYNCTHING_GUI_PASSWORD:-}"
      STNOUPGRADE: "1"
    healthcheck:   # wie im Image, nur mit schnellem Startintervall
      test: [CMD-SHELL, "curl -fkLsS -m 2 127.0.0.1:8384/rest/noauth/health | grep -o --color=never OK || exit 1"]
      interval: 1m
      timeout: 10s
      start_period: 1m
      start_interval: 2s
    ports:
      - {target: 8384, published: "8384", host_ip: 127.0.0.1, protocol: tcp}
      - {target: 22000, published: "22000", protocol: tcp}
      - {target: 22000, published: "22000", protocol: udp}
    networks: [syncthing]
    depends_on:
      validate-env: {condition: service_completed_successfully}
      syncthing-init: {condition: service_completed_successfully}
    volumes:
      - {type: volume, source: data, target: /srv/upb-sync/data, read_only: true}
      - {type: volume, source: syncthing, target: /var/syncthing}
  syncthing-config:
    <<: *syncthing
    restart: "no"
    network_mode: "service:syncthing"
    user: "${SYNC_UID:-1000}:${SYNC_GID:-1000}"
    command: [/usr/local/bin/configure_syncthing.sh]
    environment:
      SYNCTHING_DEVICES: "${SYNCTHING_DEVICES:-}"
    depends_on:
      validate-env: {condition: service_completed_successfully}
      syncthing: {condition: service_healthy}
    volumes:
      - {type: volume, source: syncthing, target: /var/syncthing, read_only: true}
volumes:
  data:
  syncthing:
networks:
  syncthing:
```

Hinweise für die Umsetzung:

- `command:` statt `entrypoint:`: Der Entrypoint des Images bleibt. Als root (`syncthing-init`) übereignet er nur
  `/var/syncthing` und wechselt per `su-exec` zu `PUID:PGID`; als Nutzer (`syncthing`, `syncthing-config`) führt er
  das Skript direkt aus (B3). Probe P5 bestätigt, dass `su-exec` mit `no-new-privileges` und nur `SETUID`/`SETGID`
  läuft.
- `PUID`/`PGID` und `STNOUPGRADE` sind feste Variablen des Images. Ihre Werte folgen nicht der Form
  `${NAME:-standard}`; `validate-env` erhält sie nicht. Die Tests in B9 bekommen dafür eine Ausnahmetabelle nur für
  diese drei Namen und nur in `services/syncthing/compose.yaml` (DS4).
- Containerpfade: `/var/syncthing` ist Ausnahme (D392); Test RL13 erhält sie nur für das Volume `syncthing`.
- Der Anker `x-syncthing` dient nur der Kürze dieser Skizze. Die Datei schreibt die Werte je Dienst aus wie die
  übrigen Dienstdateien („dieselben Sicherheitswerte ausgeschrieben“, §6.1).
- Override-Vorlage `docs/examples/compose.override.yaml`: `syncthing-init` und `syncthing` erhalten denselben
  Hostbind für `data/` (in `syncthing` mit `read_only: true`); `syncthing-config` nichts.

## 4. Marker und `.stignore` (D393): `initialize_syncthing.sh`

Läuft als `SYNC_UID` (nach `su-exec`), ohne Netz, ohne Secret. Ablauf:

1. Argumente: keine; ein Argument → Exit 4, Zeile `[syncthing-init] ERROR call: takes no arguments`.
2. Gibt es `/var/syncthing/config/config.xml`, ist nichts zu tun: Zeile `[syncthing-init] OK already set up`, Exit 0.
   `data/` wird dann nicht angefasst.
3. Erstes Einrichten:
   - `/srv/upb-sync/data` muss ein Ordner sein und dem eigenen Nutzer gehören, sonst Exit 4 (`data not writable`).
   - `.stfolder`: fehlt der Eintrag, `mkdir` (Modus 0750); ist er da (auch als Datei), bleibt er.
   - `.stignore`: fehlt der Eintrag, Kopie von `/usr/local/share/upb-sync/stignore` über eine temporäre Datei
     `.stignore.tmp-init` im selben Ordner und `mv` (atomar); ist er da, bleibt er bytegleich. Enthält er die Zeile
     `(?d).tmp-*` nicht als ganze Zeile, gibt das Skript `[syncthing-init] WARN .stignore without (?d).tmp-*` aus.
   - Zeile `[syncthing-init] OK first setup: markers ready`, Exit 0.
4. Ein Abbruch zwischen den Schritten ist unschädlich: Der nächste Start findet noch keine `config.xml` und
   wiederholt nur das Fehlende. Ein Rest `.stignore.tmp-init` wird beim nächsten ersten Einrichten überschrieben.
   Er kann nur vor dem ersten Start von Syncthing entstehen, bevor es ihn senden könnte.

Vorlage `config/stignore` (Wortlaut):

```
// UPB Sync (spec §5.7, D393): angelegt beim ersten Einrichten des Gerätesyncs. Temporäre Dateien der Ablage
// (.tmp-<8 hex>, .tmp-move-…) nie senden; (?d) erlaubt Syncthing, sie zu löschen, wenn sie das Löschen eines
// Ordners blockieren.
(?d).tmp-*
```

Marker fehlt später (B4): Syncthing stoppt den Ordner mit „folder marker missing“ und sendet nichts. README: erst
prüfen, ob `data/` das richtige Volume bzw. der richtige Bind ist. Erst dann den Marker anlegen, und zwar mit
`docker compose run --rm --no-deps --entrypoint /bin/mkdir syncthing-init -p /srv/upb-sync/data/.stfolder`. Das läuft
als root am Skript vorbei und legt einen leeren Ordner an; Syncthing prüft nur dessen Existenz. Bei einem
Hostverzeichnis (Override) geht auch `mkdir` auf dem Host. Probe P6 bestätigt den Befehl.

## 5. Geräte und Abgleich (D394, D395): `configure_syncthing.sh` und `env_checks`

### 5.1 Grammatik `SYNCTHING_DEVICES` (`env_checks.syncthing_devices`)

- Leer gültig (Standard leer, Compose `${SYNCTHING_DEVICES:-}`).
- Sonst 1–20 Einträge, getrennt durch `,`, ohne Leerzeichen; Eintrag `<id>` oder `<name>=<id>`.
- `<id>`: `[A-Z2-7]{7}(-[A-Z2-7]{7}){7}`; nach Entfernen der `-` 56 Zeichen in vier Blöcken zu 14, je 13 Datenzeichen
  und 1 Prüfzeichen (Luhn mod 32 über das Alphabet `A–Z2–7`, wie `luhnify` in `lib/protocol/deviceid.go`). Testfälle
  stammen aus echten IDs, die Probe P1 mit `syncthing generate` im gepinnten Image erzeugt (synthetische Schlüssel,
  danach verworfen; IDs sind keine Secrets).
- `<name>`: `[A-Za-z0-9][A-Za-z0-9._-]{0,31}`.
- Keine ID doppelt, kein Name doppelt.
- Regeltext bei Fehler (fest, ohne Wert): `must be empty or up to 20 different device IDs (name=ID allowed),
  separated by commas`.
- `env_checks.syncthing_devices_list(env)` liefert die geprüften Paare `(name|None, id)` für Tests; das Skript parst
  selbst (sh), die volle Prüfung liegt in `validate-env`.

### 5.2 `SYNCTHING_GUI_PASSWORD` (`env_checks.syncthing_gui_password`)

Leer gültig; sonst `_secret_rule` wie `IMT_PASS` (keine Steuerzeichen, mindestens `MIN_LENGTH` Bytes). In
`validate_env.SECRETS` (Register). `DEFAULTS` erhält beide Namen mit `""`.

### 5.3 Abgleich

Läuft als `SYNC_UID` im Netz-Namensraum von `syncthing`, Volume `syncthing` nur lesend. Jede Änderung geht über die
offizielle CLI; Adresse und API-Schlüssel liest sie aus `config.xml` (B6).

1. Argumente: keine (sonst Exit 4). `unset STGUIADDRESS` (B6).
2. Eigene ID: `syncthing device-id` (B7); Zeile `[syncthing-config] server device ID: <id>`.
3. Liste parsen (`,` und `=`); jede ID grob gegen `[A-Z2-7-]` und Länge 63 prüfen, sonst Exit 4 (zweite Linie). Die
   eigene ID in der Liste → Exit 4, Zeile `[syncthing-config] ERROR SYNCTHING_DEVICES: contains the server's own ID`.
4. Ordner: fehlt `upb-sync`, anlegen mit Pfad `/srv/upb-sync/data` und Label `UPB Sync`. Dann setzen: Typ
   `sendonly`, Pfad, Label, `ignorePerms` an (setzen nur, wenn abweichend; je Änderung eine feste Zeile).
5. Geräte: für jede ID der Liste fehlend → anlegen (Name, falls angegeben; Adresse `dynamic`); Name abweichend →
   setzen. Ordner mit dem Gerät teilen, falls nicht geteilt. Jedes Gerät des Servers außer dem eigenen, das nicht in
   der Liste steht → löschen (D394 (A)); damit endet auch die Freigabe.
6. Optionen: `urAccepted` = −1, `crashReportingEnabled` = false (nur wenn abweichend).
7. Zeile `[syncthing-config] OK devices=<n> shared=<n> changes=<n>`, Exit 0. Fehler der CLI → Zeile
   `[syncthing-config] ERROR syncthing cli failed: <step>` (fester englischer Name des Schritts), Exit 1.

Die genauen CLI-Unterbefehle (`syncthing cli config folders add`, `… folders upb-sync type set sendonly`,
`… devices add --device-id … --name …`, `… folders upb-sync devices add --device-id …`, `… devices <id> delete`,
`… options …`) bestätigt Probe P2 am gepinnten Image vor dem ersten Test. Weicht die CLI ab, gilt dieselbe Semantik
mit den belegten Befehlen. Fehlt ein Befehl ganz, nutzt das Skript die REST-API (`/rest/config/folders`,
`/rest/config/devices`) über `curl` mit dem Schlüssel als Header aus einer Datei. Der Schlüssel steht dann nie in
einem Argument; Zeile im Abschluss.

## 6. GUI-Passwort, Start und Logs (D396, D397): `start_syncthing.sh`

1. Argumente: keine (sonst Exit 4).
2. `SYNCTHING_GUI_PASSWORD` leer → Zeile `[syncthing] ERROR SYNCTHING_GUI_PASSWORD: must not be empty`, Exit 4
   (`restart: unless-stopped` zeigt `Restarting`). Das Projekt stoppt daran nicht; `validate-env` lässt leer zu.
3. Kein `set -x` im ganzen Skript. `printf '%s\n' "$SYNCTHING_GUI_PASSWORD" | syncthing generate --no-port-probing
   --gui-user=upb-sync --gui-password=-` (`printf` ist in der Shell eingebaut: kein Argument eines neuen Prozesses).
   Exit ≠ 0 → Zeile `[syncthing] ERROR generate failed`, Exit 1.
4. `unset SYNCTHING_GUI_PASSWORD`, dann `exec syncthing serve`. Der Wert steht damit nicht in der Umgebung des
   Syncthing-Prozesses; `docker inspect` zeigt ihn weiter, wie D114 es akzeptiert.
5. Ausgaben: nur stdout/stderr (D397). Syncthing selbst loggt auf stdout (`STLOGFILE` Standard `-`, B7).

## 7. Netz und Ports (D398)

- Eigenes Netz `syncthing`; Sync und Kalenderdienst hängen nicht daran.
- `127.0.0.1:8384` (GUI), `22000/tcp` und `22000/udp` auf allen Hostadressen; `21027/udp` nicht.
- Discovery, Relays, NAT-Traversal: Standard von Syncthing; der Abgleich fasst sie nicht an (F-DS2).
- README: Zugriff auf die GUI per `ssh -L 8384:127.0.0.1:8384 <server>`; anderer Hostport bei belegtem 22000 per
  Override mit `ports: !override`; Geräte im LAN bei Bedarf mit fester Adresse `tcp://<server>:22000`.

## 8. Docker-Abnahme (durch einen Subagenten, Abnahme durch den Root; D399)

Neuer Harness `services/syncthing/acceptance/acceptance.py` nach dem Muster von
`services/calendar-sync/acceptance/acceptance.py`. Klon des Commits unter `/tmp`, eigener Projektname
`upbdsaccept<hex>`, Wegwerf-Tags für jedes gebaute Image, synthetische `.env`, Aufräumen auch bei Fehler nur der
eigenen Container, Netze, Volumes und Images. Kein Bind-Mount von Dateien (B11): Eingaben kommen per `docker cp` oder
aus Hilfscontainern in Volumes. Kein Uni-Verkehr; der Sync läuft nicht (Testdaten schreibt ein Hilfscontainer als
`SYNC_UID` direkt ins Volume `data`). Ausgabe nur „gleich“/„verschieden“, Exit-Codes, Zähler und Geräte-IDs, nie das
Passwort oder der API-Schlüssel.

Testnetz: Ein Abnahme-Override setzt das Netz `syncthing` auf `internal: true`, damit kein Container das Testnetz
verlässt. Interne Netze veröffentlichen keine Ports. Die Portbindung prüft A1 deshalb statisch über `docker compose
config` (nur im Harness) und `HostConfig.PortBindings` von `docker inspect`. Auf beiden Instanzen schaltet der Harness
über die CLI sofort nach dem ersten Start `globalAnnounceEnabled`, `relaysEnabled` und `natEnabled` ab; das interne Netz
verhindert schon den Versuch davor. Instanz B ist ein zweiter Container aus dem gepinnten Basisimage (Wegwerfname,
eigenes Wegwerf-Volume, dasselbe Netz), mit eigenem GUI-Passwort aus `syncthing generate` über stdin.

| Nr. | Prüfung | bestanden, wenn |
|---|---|---|
| A0 | ohne Profil (`COMPOSE_PROFILES` leer) | `docker compose up -d` startet Sync, Kodier- und Kalenderdienst wie bisher; kein Container `syncthing*`, kein Volume `…_syncthing`, kein Netz `…_syncthing`; `docker compose config --services` ohne die drei |
| A1 | Rechte und Ports | mit Profil: `syncthing-init` Exit 0, `syncthing` `healthy`, `syncthing-config` Exit 0; `syncthing` und `syncthing-config` als `SYNC_UID`:`SYNC_GID` (`docker top`/`id`), `ReadonlyRootfs` bei allen drei, `CapAdd` nur bei `syncthing-init` (`CHOWN`, `SETUID`, `SETGID`), Mount `data` in `syncthing` `RW=false`; `PortBindings`: `8384/tcp` nur `127.0.0.1`, `22000/tcp` und `22000/udp`, kein `21027` |
| A2 | Erstes Einrichten | `data/.stfolder` (Ordner) und `data/.stignore` bytegleich mit der Vorlage; zweiter Start: `syncthing-init` meldet `already set up`, `data/` bytegleich und `mtime` gleich |
| A3 | Vorhandene `.stignore` | frisches Projekt mit vorbereiteter `data/.stignore` ohne die Zeile → bytegleich, Warnzeile |
| A4 | Ordner | `syncthing cli config folders upb-sync type get` = `sendonly`, Pfad `/srv/upb-sync/data`, `ignorePerms` an, Ordnerzustand `idle` ohne Fehler; GUI-Typ per CLI auf `sendreceive` geändert → nach `docker compose up -d` wieder `sendonly` |
| A5 | Paarung und Übertragung | B-ID in `SYNCTHING_DEVICES` von A; `up -d`; B fügt A mit Adresse `tcp://syncthing:22000` hinzu und nimmt die Freigabe `upb-sync` über seine CLI an (Typ `receiveonly` und, in einem zweiten Lauf, `sendreceive`); synthetischer Baum (Unterordner, Umlaute, eine Datei > 1 MiB) kommt bytegleich bei B an |
| A6 | `.tmp-*` | Hilfscontainer schreibt `data/WS2026-27/Kurs/.tmp-0123abcd` und einen Ordner `.tmp-move-m1/`; nach Scan bei A (`/rest/db/scan` über die CLI) und Abwarten des Abgleichs fehlen beide bei B; A zeigt sie als ignoriert (`syncthing cli … db/ignores` bzw. `db/browse` ohne sie) |
| A7 | Send Only | B (`sendreceive`) ändert eine Datei, legt eine an und löscht eine; nach Abgleich ist `data/` bei A bytegleich (Prüfsumme des Baums vor und nach), A meldet nur „out of sync“ bzw. lokale Abweichung, kein Schreibfehler am Mount |
| A8 | Entfernen | ID aus `SYNCTHING_DEVICES` entfernt, `up -d` → `syncthing-config` meldet `devices=0`; bei A ist B kein Gerät mehr und der Ordner mit niemandem geteilt; B zeigt A getrennt; Dateien bei B bleiben |
| A9 | Marker-Schutz | Override tauscht `data` von `syncthing` gegen ein leeres Wegwerf-Volume, `up -d` → Ordnerfehler „marker missing“ bei A, `syncthing-init` legt nichts an (`config.xml` vorhanden), B behält alle Dateien (keine Löschung übertragen) |
| A10 | Secrets | Passwort mit `$$`, `\"`, `#`, Leerzeichen und Umlaut (synthetisch): GUI-Anmeldung per `curl -u` aus einem Hilfscontainer im Netz-Namensraum mit dem Klartext gelingt (Status 200), mit falschem 401; der Klartext steht in keiner Ausgabe von `docker compose logs` (alle Dienste), in keiner Datei der Volumes `syncthing`, `data` und `logs` und nicht in `/proc/1/environ` von `syncthing` (nur bytegleich verglichen, nie ausgegeben); `config.xml` enthält einen bcrypt-Hash |
| A11 | `validate-env` | `SYNCTHING_DEVICES` mit falschem Prüfzeichen bzw. `SYNCTHING_GUI_PASSWORD` mit Steuerzeichen → Exit 4, Zeile mit dem Namen, Wert nicht in Ausgabe und `logs/`; leeres Passwort und Profil an → `syncthing` `Restarting` mit der festen Zeile, übrige Dienste laufen |
| A12 | eigene ID | eigene ID von A in `SYNCTHING_DEVICES` → `syncthing-config` Exit 4, Konfiguration unverändert |

Bestanden, wenn alle Punkte grün sind. Was ein Punkt nicht zeigen kann (etwa A1 die tatsächliche Erreichbarkeit von
`127.0.0.1:8384` auf dem Host, weil der Devcontainer nicht im Host-Netz läuft), steht im Abschluss und geht in die
Live-Checks.

## 9. Live-Checks des Nutzers (O28)

| Nr. | Gerät | Schritte | erfüllt, wenn |
|---|---|---|---|
| L-DS1 | Laptop (Syncthing des Nutzers) | `COMPOSE_PROFILES=device-sync`, Passwort und Laptop-ID in `.env`; `docker compose up -d`; Server-ID aus `docker compose logs syncthing-config`; auf dem Laptop Server-Gerät hinzufügen, Freigabe `UPB Sync` als Receive Only annehmen | Baum vollständig; `.tmp-*` nie sichtbar; eine lokale Änderung zeigt „Lokale Änderungen rückgängig machen“ |
| L-DS2 | Android (Syncthing-Fork; die offizielle App ist eingestellt) | ID ergänzen, `up -d`; auf dem Telefon Server hinzufügen, Freigabe annehmen bzw. „Auto Accept“ mit Standardtyp Receive Only | Dateien kommen über WLAN und Mobilnetz an (globale Discovery bzw. Relay, F-DS2) |
| L-DS3 | iOS (Möbius Sync, Drittanbieter) | wie L-DS2 | wie L-DS2; Pfadlänge im App-Ordner unproblematisch |
| L-DS4 | GUI | `ssh -L 8384:127.0.0.1:8384 <server>`, Browser `http://127.0.0.1:8384`, Nutzer `upb-sync` | Anmeldung mit dem Passwort; vom LAN aus ist `http://<server>:8384` nicht erreichbar |
| L-DS5 | Entfernen | eine ID aus `.env` entfernen, `up -d` | das Gerät verliert die Freigabe, seine Dateien bleiben |

## 10. Tests (Pflicht → Test, Test zuerst)

| ID | Pflicht | Datei | Fälle |
|---|---|---|---|
| DS1 | Grammatik `SYNCTHING_DEVICES` (D394) | `packages/core/tests/test_env_checks.py` | leer gültig; 1 und 20 Einträge gültig, 21 ungültig; `name=ID` und nur `ID`; Kleinbuchstaben, ohne `-`, 9 Gruppen, Zeichen `0`/`1`/`8`, falsches Prüfzeichen (je Block) ungültig; Leerzeichen, leerer Eintrag (`,,`, Komma am Ende), doppelte ID, doppelter Name, Name mit Leerzeichen oder 33 Zeichen ungültig; Regeltext enthält keinen Wert; IDs aus Probe P1 |
| DS2 | `SYNCTHING_GUI_PASSWORD` (D396) | `test_env_checks.py`, `services/util/tests/test_validate_env.py` | leer gültig; Steuerzeichen, zu kurz ungültig; gültiges Passwort ins Register (eine Zeile mit dem Wert wird `secret_filtered`); Fehlerzeile nennt nur den Namen; `CHECKS` und `DEFAULTS` enthalten beide Namen |
| DS3 | Vorlage (D173, D391) | `tests/test_template_env.py` | `# COMPOSE_PROFILES=`, `# SYNCTHING_DEVICES=`, `# SYNCTHING_GUI_PASSWORD=""` je genau einmal mit Erklärung; `COMPOSE_PROFILES` als einzige nicht interpolierte Variable erlaubt (Selbsttest: eine zweite solche Variable ist ein Befund); Standards = Compose = `DEFAULTS` |
| DS4 | Compose (D391, D392, D396, D398) | `tests/test_compose_contract.py` | Root-`include` um `services/syncthing/compose.yaml`; drei Dienste nur mit Profil `device-sync`; Image `upb-sync-syncthing:local`, `pull_policy: build`, Build wie die übrigen; Sicherheitswerte je Dienst; `syncthing-init`: `user 0:0`, `network_mode: none`, `cap_add` genau `CHOWN`, `SETUID`, `SETGID`, `data` beschreibbar; `syncthing`: `data` mit `read_only: true`, Volume `syncthing` unter `/var/syncthing`, kein `logs`/`state`, Ports genau wie §7, Netz `syncthing`, `environment` genau `SYNCTHING_GUI_PASSWORD`, `STNOUPGRADE`; `syncthing-config`: `network_mode: service:syncthing`, Volume `syncthing` `read_only`, `environment` genau `SYNCTHING_DEVICES`, `depends_on` `syncthing` `service_healthy`; `validate-env` prüft beide neuen Variablen mit demselben Ausdruck; `PUID`/`PGID`/`STNOUPGRADE` nur hier und als feste Ausnahme; kein `IMT_*`/`DAV_*` in Syncthing-Diensten; kein anderer Dienst erhält `SYNCTHING_*`; Override-Vorlage bindet `data` in `syncthing-init` und `syncthing` (dort `read_only`) |
| DS5 | Layout und Dockerfile (D391) | `tests/test_repository_layout.py`, `tests/test_build_contract.py` | `services/syncthing` mit `Dockerfile`, `Dockerfile.dockerignore`, `compose.yaml`, ohne `pyproject.toml` (einzige Ausnahme); `FROM syncthing/syncthing:2.1.7@sha256:<64 hex> AS runtime` (Tag und Digest, nie ohne Digest); kein `RUN`, kein `USER`; `.dockerignore` lässt nur `scripts/` und `config/` des Dienstes zu |
| DS6 | `start_syncthing.sh` (D396) | `tests/test_syncthing_scripts.py` | Stub `syncthing` im `PATH` protokolliert Argumente, stdin und Umgebung: Passwort nur auf stdin von `generate`, nie in Argumenten; `serve` ohne `SYNCTHING_GUI_PASSWORD` in der Umgebung; leer → Exit 4 und feste Zeile; Argument → Exit 4; `generate` scheitert → Exit 1; Ausgabe enthält das Passwort nie (Sonderzeichen wie A10) |
| DS7 | `initialize_syncthing.sh` (D393) | `test_syncthing_scripts.py` | ohne `config.xml`: `.stfolder` und `.stignore` angelegt, `.stignore` bytegleich mit der Vorlage; vorhandene `.stignore` bytegleich, Warnung nur ohne die Zeile; vorhandener `.stfolder` (auch als Datei) bleibt; mit `config.xml`: `data/` unverändert (Baum, Inhalte, `mtime`); `data/` fremder Eigentümer → Exit 4; Argument → Exit 4 |
| DS8 | `configure_syncthing.sh` (D394, D395) | `test_syncthing_scripts.py` | Stub mit Zustand (Ordner, Geräte, Freigaben, Optionen) für die bestätigten CLI-Befehle: leerer Start → Ordner `sendonly` usw., Geräte und Freigaben genau nach Liste, Optionen; zweiter Lauf ohne Änderung → keine ändernden Aufrufe; entferntes Gerät → gelöscht; Name geändert → gesetzt; eigene ID → Exit 4 ohne ändernden Aufruf; `STGUIADDRESS` beim Aufruf der CLI nicht gesetzt; CLI-Fehler → Exit 1; Ausgabe nur feste Zeilen, IDs und Zähler |
| DS9 | Ablage bleibt fremd (D281, D393) | `services/sync/tests/test_deletion_run.py`, `packages/core/tests/storage/test_storage.py` | `data/.stfolder/` und `data/.stignore` auf oberster Ebene bleiben nach Löschlauf (auch Semester außerhalb des Fensters) und Aufräumen der Temp-Dateien bytegleich |
| DS10 | Skriptstil | `tests/test_syncthing_scripts.py` | `sh -n` je Skript; Modus 0755 im Repository; `#!/bin/sh`, `set -eu`; kein `set -x`; kein `curl`/`wget` außer in der REST-Ausweichlösung (§5.3) |

## 11. Schritte (Test zuerst; je Schritt ein Conventional Commit)

| Nr. | Inhalt | Prüfung |
|---|---|---|
| 0 | Probe am gepinnten Image (kein Produktcode; Ergebnis in den Abschluss): P1 drei Geräte-IDs per `syncthing generate` in Wegwerf-Volumes; P2 CLI-Befehle aus §5.3 gegen eine laufende Wegwerf-Instanz (mit `unset STGUIADDRESS`), auch `device-id` bei schreibgeschütztem Volume; P3 Ordner `sendonly` auf schreibgeschütztem Mount mit `.stfolder` bleibt `idle`, `read_only: true` ohne `tmpfs` (sonst `tmpfs: /tmp` und Vermerk); P4 `.stfolder` als leerer Ordner genügt; P5 Entrypoint als root mit `cap_drop: ALL` + `CHOWN`/`SETUID`/`SETGID`, `no-new-privileges`, `read_only` übereignet nur die Volume-Wurzel und wechselt den Nutzer; P6 Marker-Befehl aus §4 legt einen von Syncthing akzeptierten Ordner an; P7 `start_interval` wird vom Daemon angenommen (sonst nur `start_period` und Vermerk); P8 `docker compose up -d` startet beendete One-shots erneut (`syncthing-config` läuft bei jedem `up -d`) | Befehle und Ergebnisse im Abschluss; keine Abweichung von §3–§7 oder Abweichung mit Begründung |
| 1 | `feat(util): check the Syncthing variables` (DS1, DS2, DS3 ohne Compose-Teil): `env_checks`, `validate_env.SECRETS`, `services/util/compose.yaml` (`validate-env` erhält beide), `template.env` (Wortlaut §12) | `uv run pytest packages/core/tests/test_env_checks.py services/util/tests tests/test_template_env.py tests/test_compose_contract.py -q` grün |
| 2 | `feat(syncthing): add the device sync service` (DS4–DS8, DS10): `services/syncthing/*`, Root-`compose.yaml`, Override-Vorlage, Tests | `uv run pytest tests -q` grün; `docker compose config --quiet` mit und ohne Profil (synthetische `.env`) |
| 3 | `test(sync): keep Syncthing markers at the storage root` (DS9) | Test grün ohne Produktänderung (sonst Befund an den Root) |
| 4 | `docs: describe the device sync` (README-Abschnitt §12, Hinweis bei „Lesbare Ablage“ und Syncthing-Absätzen; spec §5.7 an Proben angleichen) | `git diff --check`; `check-contracts` 0; Doku-Tests grün |
| 5 | Docker-Abnahme §8 (Subagent) | A0–A12 grün |
| 6 | Abschluss im Plan | — |

## 12. Wortlaut Vorlage und README

`template.env`, nach dem Kalenderblock:

```
# Optional: Gerätesync mit Syncthing (spec §5.7). Zum Einschalten COMPOSE_PROFILES=device-sync einkommentieren,
# SYNCTHING_GUI_PASSWORD und SYNCTHING_DEVICES setzen. Leer = Gerätesync aus. Wirkt nach docker compose up -d.
# COMPOSE_PROFILES=
# Passwort der Syncthing-GUI (Nutzer upb-sync, nur http://127.0.0.1:8384 auf dem Server). Syntax wie IMT_PASS:
# Doublequotes, jedes Dollarzeichen als $$.
# SYNCTHING_GUI_PASSWORD=""
# Geräte, mit denen data/ geteilt wird: Geräte-ID oder name=Geräte-ID, kommagetrennt ohne Leerzeichen, höchstens 20,
# z. B. laptop=AAAAAAA-…,phone=BBBBBBB-…. Nicht aufgeführte Geräte entfernt der Server beim nächsten Start.
# SYNCTHING_DEVICES=
```

README, neuer Abschnitt „Gerätesync (Syncthing)“: Einschalten (drei Zeilen der `.env`, `docker compose up -d`);
Server-ID (`docker compose logs syncthing-config` oder `docker compose exec syncthing syncthing device-id`);
auf jedem Gerät Server hinzufügen, Freigabe `UPB Sync` als Receive Only mit Papierkorb-Versionierung annehmen bzw.
„Auto Accept“; Geräte entfernen; GUI per SSH-Tunnel; was der Abgleich bei jedem Start zurücksetzt (D395); Ports, Hostport
ändern, feste Adresse; Marker und `.stignore` (einmalig angelegt, nicht in der GUI änderbar, weil `data/` nur lesend
eingebunden ist; Änderung im Hostverzeichnis bzw. über `syncthing-init`); Marker fehlt (§4); Volume `upb-sync_syncthing`
enthält Schlüssel und Datenbank: Löschen erzeugt eine neue Server-ID, alle Geräte müssen neu koppeln; `SYNC_UID`
geändert → Volume-Eigentümer passt nicht (keine automatische Rechteänderung). Logs nur `docker compose logs`
(D397). Absatz „Eigene Syncthing-Instanz statt des Dienstes“: `data/` per Override als Hostverzeichnis, in der eigenen
Instanz als Send Only teilen, `.stfolder` und `.stignore` selbst anlegen, Profil aus. Der bisherige Satz zu
`.stignore` bei „Lesbare Ablage“ verweist auf den neuen Abschnitt.

## 13. Risiken

| Nr. | Risiko | Gegenmaßnahme |
|---|---|---|
| R1 | Ein leeres oder falsches `data` wird als „alles gelöscht“ an die Geräte gesendet | Marker nur beim ersten Einrichten (D393); A9; Papierkorb-Versionierung auf den Geräten (README) |
| R2 | Port 22000 auf dem Host belegt (eigene Syncthing-Instanz des Nutzers) | `syncthing` startet nicht, Fehler in `docker compose ps`; Override mit anderem Hostport (README); F-DS1 |
| R3 | Die CLI ändert sich mit einem Digest-Update | Probe P2 und DS8 gegen die bestätigten Befehle; ein Update ist ein eigener Commit mit Docker-Abnahme |
| R4 | GUI-Änderungen an Ordner oder Geräten gehen beim nächsten Start verloren | dokumentiert (D395); `.env` ist die einzige Quelle |
| R5 | Globale Discovery und Relays geben IP und Geräte-ID an die Infrastruktur des Syncthing-Projekts | Standard wie auf den Geräten; abschaltbar in der GUI; F-DS2 |
| R6 | Halbe Datei während einer Übernahme wird gesendet | `(?d).tmp-*`; Übernahme per Umbenennen (D159) |
| R7 | Pfade zu lang auf Windows | D90 (58 Einheiten Präfix), README |
| R8 | Docker-outside-of-Docker verhindert Bind-Mounts im Harness | eigenes Image (D391), Eingaben per `docker cp` (B11) |
| R9 | `syncthing-config` scheitert unbemerkt (`up -d` wartet nicht auf ihn) | Exit-Code in `docker compose ps -a`, Zeile in den Logs; README |
| R10 | Image-Entrypoint ändert sein Verhalten als root | P5; Digest gepinnt |
| R11 | Andere Dienste erreichen die GUI | eigenes Netz; GUI mit Passwort; API-Schlüssel nur im Volume |

## 14. Definition of Done

- Schritte 0–4 committet, jeder Schritt mit den genannten Tests grün; ganze Suite grün.
- Docker-Abnahme A0–A12 grün im Wegwerfklon, Ergebnisse im Abschluss.
- spec §5.7 entspricht den Proben; README und `template.env` nach §12.
- Ohne Profil keine Änderung am bisherigen Betrieb (A0).
- Kein Secret in Ausgaben, Volumes außer dem bcrypt-Hash, Argumenten oder Logs (A10, DS6).
- Review-Gate nach AGENTS.md bestanden; Abschluss unten ausgefüllt.

## 15. Annahmen und offene Fragen

- Provisorisch: D391–D398 (Annahmen des Root bzw. des Drafters); Geräte-IDs sind keine Secrets (D394).
- F-DS1 Port 22000 und anderer Host, F-DS2 Discovery und Relays, F-DS3 Löschen entfernter Geräte, F-DS4
  `SYNCTHING_GUI_PASSWORD` in der `.env` (Erweiterung der Ausnahme in AGENTS.md, D57) ([decisions.md](../decisions.md)
  Offene Fragen). Ohne Zustimmung zu F-DS4 entfällt die Variable (Ausweichweg in D396); Schritt 1 wartet darauf.
- Lesart von „1. Die Antwort ist "Ja!"“ als Zustimmung zu Syncthing (D390), vom Root gegen seine Frage zu prüfen.

## Abschluss

ausstehend (Umsetzung).
