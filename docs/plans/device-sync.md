# Plan device-sync: Gerätesync mit Syncthing

Status: Entwurf 2026-11-08, Freigabe von Spec und Plan nach D71; Nutzer-Review vor dem Merge 2026-11-09: kein
Profil, leere `SYNCTHING_DEVICES` = Gerätesync aus (D426, Abschluss; ersetzt die Profil-Stellen unten); Runde 2:
`restart: unless-stopped`, bei leerer Liste Leerlauf statt Exit (D426 (3)); Runde 3 (Codex): Healthcheck im
Leerlauf gesund (DS-R1)
· Spec-Paket: [device-sync-spec](device-sync-spec.md)
· Grundlage: [decisions.md](../decisions.md) D390, D399 und D400 (Nutzer, entschieden 2026-11-08), D391–D398 (provisorisch);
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

1. Ein optionaler, eigener Syncthing-Dienst (ohne Profil, an mit nicht leerer `SYNCTHING_DEVICES`, D426) sendet
   `data/` als **Send Only** an die Geräte in
   `SYNCTHING_DEVICES` (D390, D391, D394).
2. Er liest `data/` nur. Einzige Schreibstelle sind `.stfolder` und `.stignore` beim ersten Einrichten (D393).
3. Er konfiguriert Ordner und Geräte bei jedem Start selbst; auf dem Server ist kein GUI-Schritt nötig. Daten fließen
   erst nach vollständigem Abgleich und wirksamen Ignorierregeln (D393, D395).
4. Die GUI ist nur auf `127.0.0.1` erreichbar und durch ein bei jedem Start neu erzeugtes Passwort geschützt, das
   nur im `tmpfs` des Containers liegt und in keiner Ausgabe erscheint (D396, D400).
5. Mit leerer `SYNCTHING_DEVICES` endet `syncthing-init` mit Exit 0 und `syncthing` wartet im Leerlauf, sonst ändert
   sich nichts (D426).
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
| B12 | Compose `command:` ergänzt den Entrypoint des Images: aus `["/bin/entrypoint.sh", "/bin/syncthing"]` plus `command: [x.sh]` würde `/bin/syncthing x.sh` (Codex-Review Runde 1, DSS-R1). Ein gesetztes `entrypoint:` verwirft das `CMD` des Images | B2; Docker-Semantik |
| B13 | `serve --paused` setzt vor dem Start der Verbindungen alle Geräte und Ordner der Konfiguration auf pausiert (`setPauseState` über `cfgWrapper.Modify`); `--no-restart` beendet den Prozess statt eines internen Neustarts (Absturz, GUI, Upgrade) | `cmd/syncthing/main.go` (`Paused`, `NoRestart`, `setPauseState`) |
| B14 | Ignorierregeln: „The first pattern that matches will decide the fate of a given file.“; `!` hebt nur nachfolgende, breitere Muster auf; `//` ist Kommentar; `#include` fügt Muster an seiner Stelle ein | docs.syncthing.net/users/ignoring.html (2026-11-08) |
| B15 | Vorbild für Läufe des echten Syncs ohne Netz: Harness der Löschsteuerung startet `upb_sync.cli` mit Test-Transport gegen einen Loopback-Mock im Sync-Image, `network_mode: none` | [Plan deletion](deletion.md) §14, Abschluss |

## 3. Dienste, Image und Compose (D391, D392)

### 3.1 Dateien

```
services/syncthing/
  Dockerfile                 # Stage runtime: FROM syncthing/syncthing:2.1.7@sha256:2b71da7c…, COPY Skripte und Vorlage
  Dockerfile.dockerignore    # nur services/syncthing/scripts/ und services/syncthing/config/
  compose.yaml
  config/stignore
  scripts/initialize_syncthing.sh   # syncthing-init: Marker beim ersten Einrichten (§4)
  scripts/start_syncthing.sh        # syncthing: Prüfen, Passwort, pausierter Abgleich, Freigabe, exec (§6)
  scripts/configure_syncthing.sh    # von start_syncthing.sh aufgerufen: Abgleich über die CLI (§5.3)
  acceptance/acceptance.py          # Docker-Abnahme (§8)
```

Dockerfile (Wortlaut):

```dockerfile
# UPB Sync: Syncthing für den Gerätesync (spec §5.7, D391); nur Skripte und .stignore-Vorlage auf dem offiziellen Image.
FROM syncthing/syncthing:2.1.7@sha256:2b71da7c0d0a91a6ae5285ad079226fecc0a365d08b27720e1f7037b018f7546 AS runtime
# style-except: runtime_command Start, Einrichtung und Abgleich des Dienstes (plan device-sync §4–§6)
COPY --chmod=755 services/syncthing/scripts/initialize_syncthing.sh \
    services/syncthing/scripts/start_syncthing.sh \
    services/syncthing/scripts/configure_syncthing.sh \
    /usr/local/bin/
COPY --chmod=644 services/syncthing/config/stignore /usr/local/share/upb-sync/stignore
# Ersetzt ["/bin/entrypoint.sh", "/bin/syncthing"] des Basisimages (B12, DSS-R1).
ENTRYPOINT ["start_syncthing.sh"]
CMD []
```

Kein `USER`: Das Basisimage läuft ohne `user:` als root. Compose setzt `user:` je Dienst; als root läuft nur
`syncthing-init` bis zum Wechsel in `/bin/entrypoint.sh`.

### 3.2 Compose (Skizze; maßgeblich sind spec §5.7 und DS4)

Die Datei schreibt die Werte je Dienst aus wie die übrigen Dienstdateien (kein YAML-Anker).

```yaml
# UPB Sync: Gerätesync mit Syncthing (spec §5.7, D390–D399, D426); sendet data/ nur lesend an die Geräte in
# SYNCTHING_DEVICES, erst nach vollständigem Abgleich. Betrieb aus dem Root; ist die Liste leer, enden beide Dienste
# sofort mit Exit 0.
name: upb-sync
include:
  - ../util/compose.yaml
services:
  syncthing-init:
    build: {context: ../.., dockerfile: services/syncthing/Dockerfile, target: runtime}
    image: upb-sync-syncthing:local
    pull_policy: build
    init: true
    restart: "no"
    read_only: true
    cap_drop: [ALL]
    cap_add: [CHOWN, SETUID, SETGID]
    security_opt: [no-new-privileges:true]
    network_mode: none
    user: "0:0"
    # Basisimage-Skript: chown $HOME (nicht rekursiv), dann su-exec PUID:PGID initialize_syncthing.sh (B3, DSS-R1)
    entrypoint: [/bin/entrypoint.sh, initialize_syncthing.sh]
    environment:
      PUID: "${SYNC_UID:-1000}"
      PGID: "${SYNC_GID:-1000}"
      SYNCTHING_DEVICES: "${SYNCTHING_DEVICES:-}"
    depends_on:
      validate-env: {condition: service_completed_successfully}
      initialize-storage: {condition: service_completed_successfully}
    volumes:
      - {type: volume, source: data, target: /srv/upb-sync/data}
      - {type: volume, source: syncthing, target: /var/syncthing}
  syncthing:
    build: {context: ../.., dockerfile: services/syncthing/Dockerfile, target: runtime}
    image: upb-sync-syncthing:local
    pull_policy: build
    init: true
    restart: unless-stopped
    read_only: true
    cap_drop: [ALL]
    security_opt: [no-new-privileges:true]
    hostname: upb-sync
    user: "${SYNC_UID:-1000}:${SYNC_GID:-1000}"
    entrypoint: [start_syncthing.sh]
    environment:
      SYNCTHING_DEVICES: "${SYNCTHING_DEVICES:-}"
    tmpfs:   # GUI-Passwort je Start (D400); nicht persistent, nur der Dienstnutzer
      - /run/syncthing:uid=${SYNC_UID:-1000},gid=${SYNC_GID:-1000},mode=0700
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
volumes:
  data:
  syncthing:
networks:
  syncthing:
```

Hinweise für die Umsetzung:

- **Einstieg (DSS-R1):** Beide Dienste setzen `entrypoint:` und kein `command:`; das Image setzt
  `ENTRYPOINT ["start_syncthing.sh"]` und `CMD []`. `syncthing-init` nutzt `/bin/entrypoint.sh` des Basisimages
  nur für den Wechsel von root zu `PUID:PGID` (`su-exec` sucht das Skript im `PATH`). Probe P5 startet genau diese
  Compose-Dateien (nicht `docker run`) und belegt den Prozessbaum (`docker top`) beider Dienste.
- Healthcheck: der des Basisimages (`/rest/noauth/health`, alle 1 min). Kein Dienst hängt davon ab. Nachtrag
  Codex-Review Runde 3 (DS-R1): Das Dockerfile wiederholt ihn per `HEALTHCHECK` (Intervall 1 min, Timeout 10 s wie B2)
  mit dem Vorsatz `[ -z "${SYNCTHING_DEVICES:-}" ] ||`; im Leerlauf (D426) läuft keine GUI, der Dienst gilt als gesund.
- `PUID`/`PGID` sind feste Variablen des Basisimages; ihre Werte folgen nicht der Form `${NAME:-standard}`, und
  `validate-env` erhält sie nicht. Die Tests in B9 bekommen dafür eine Ausnahme nur für diese zwei Namen und nur in
  `syncthing-init` (DS4).
- Containerpfade: `/var/syncthing` ist Ausnahme (D392); Test RL13 erhält sie nur für das Volume `syncthing`.
- `tmpfs` `/run/syncthing` (D400): Docker übergibt `uid`, `gid` und `mode` als Mount-Optionen an `tmpfs`; Probe P9
  bestätigt das mit `read_only: true`. Es gibt keinen Ausweichweg (Codex-Review Runde 4, DSS-R7): Scheitert P9,
  stoppt die Umsetzung vor Schritt 1, und der Vertrag bleibt (Ordner 0700 und Datei 0600, beide im Besitz des
  Dienstnutzers). Eine andere Lösung braucht eine eigene Entscheidung des Root.
- Override-Vorlage `docs/examples/compose.override.yaml`: `syncthing-init` und `syncthing` erhalten denselben
  Hostbind für `data/` (in `syncthing` mit `read_only: true`).

## 4. Marker und `.stignore` (D393)

### 4.1 Erstes Einrichten: `initialize_syncthing.sh`

Läuft als `SYNC_UID` (nach `su-exec`), ohne Netz, ohne Secret. Ablauf:

1. Argumente: keine; ein Argument → Exit 4, Zeile `[syncthing-init] ERROR call: takes no arguments`.
2. Gibt es `/var/syncthing/config/config.xml`, ist nichts zu tun: Zeile `[syncthing-init] OK already set up`, Exit 0.
   `data/` wird dann nicht angefasst.
3. Erstes Einrichten:
   - `/srv/upb-sync/data` muss ein Ordner sein und dem eigenen Nutzer gehören, sonst Exit 4 (`data not writable`).
   - `.stfolder`: fehlt der Eintrag, `mkdir` (Modus 0750); ist er da (auch als Datei), bleibt er.
   - `.stignore`: fehlt der Eintrag (auch kein Symlink), Kopie der Vorlage über `.stignore.tmp-init` im selben Ordner
     und `mv` (atomar). Ist er da, bleibt er bytegleich; ob er wirkt, prüft jeder Start (§4.2).
   - Zeile `[syncthing-init] OK first setup: markers ready`, Exit 0.
4. Ein Abbruch zwischen den Schritten ist unschädlich: Der nächste Start findet noch keine `config.xml` und
   wiederholt nur das Fehlende. Ein Rest `.stignore.tmp-init` (Abbruch vor dem `mv`) wird beim nächsten Lauf
   überschrieben und umbenannt. Weil `syncthing` erst nach erfolgreichem `syncthing-init` startet, liegt er bei
   keiner Freigabe mehr vor.

Vorlage `config/stignore` (Wortlaut):

```
// UPB Sync (spec §5.7, D393): angelegt beim ersten Einrichten des Gerätesyncs. Diese Zeile muss die erste Regel
// bleiben; sonst gibt Syncthing nichts frei. Temporäre Dateien der Ablage (.tmp-<8 hex>, .tmp-move-…) nie senden;
// (?d) erlaubt Syncthing, sie zu löschen, wenn sie das Löschen eines Ordners blockieren. Eigene Regeln darunter.
(?d).tmp-*
```

### 4.2 Wirksamkeit bei jedem Start (DSS-R3)

In `start_syncthing.sh`, vor jedem Start einer Syncthing-Instanz:

- `data/.stignore` ist eine reguläre Datei und kein Symlink (`[ -f ] && [ ! -L ]`).
- Zeilen lesen, je Zeile ein `\r` am Ende entfernen; Leerzeilen und Zeilen, die mit `//` beginnen, überspringen.
- Die erste übrige Zeile ist genau `(?d).tmp-*` (Bytevergleich, kein Trimmen von Leerzeichen).
- Sonst: Zeile `[syncthing] ERROR .stignore: first rule must be (?d).tmp-*`, Exit 4, keine Instanz gestartet, Datei
  unverändert.

Begründung der Regel: Bei Syncthing entscheidet das erste passende Muster (B14). Steht `(?d).tmp-*` als erstes
wirksames Muster, ist jeder Name `.tmp-*` auf jeder Ebene ignoriert. Kein späteres `!`-Muster und kein späteres
`#include` kann das ändern. Ein `#include` oder eine Negation vor der Zeile ist selbst die erste wirksame Zeile und
blockiert.

Rest: Der Operator kann die Datei während des Betriebs im Hostverzeichnis ändern; Syncthing liest sie beim nächsten
Scan, die Prüfung folgt erst beim nächsten Start (R3). Im Container ist `data/` schreibgeschützt, und kein Dienst
schreibt die Datei (D281).

### 4.3 Marker fehlt später

Syncthing stoppt den Ordner mit „folder marker missing“ und sendet nichts. README: erst prüfen, ob `data/` das
richtige Volume bzw. der richtige Bind ist. Erst dann den Marker anlegen, und zwar mit `docker compose run --rm
--no-deps --entrypoint /bin/mkdir syncthing-init -p /srv/upb-sync/data/.stfolder`. Das läuft als root am Skript
vorbei und legt einen leeren Ordner an; Syncthing prüft nur dessen Existenz. Bei einem Hostverzeichnis (Override)
geht auch `mkdir` auf dem Host. Probe P6 bestätigt den Befehl.

## 5. Geräte und Abgleich (D394, D395)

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

### 5.2 GUI-Passwort je Start (D396, D400)

Nutzer (2026-11-08): „Lass die syncthing Datei doch einfach in einem Volume, oder im nicht persistenten Teil und wird
neu generiert bei neuem container. Ist doch egal.“ (ersetzt die erste Antwort zu F-DS4, D400)

- Keine Variable, keine Hostdatei, kein `env_file`, kein Eintrag in der `.env`; `env_checks`, `validate-env` und
  `template.env` kennen kein GUI-Passwort.
- `start_syncthing.sh` (Schritt 3 in §6) erzeugt bei jedem Start einen neuen Wert: `pw=$(tr -dc 'A-Za-z0-9'
  </dev/urandom | head -c 32)`. Er prüft, dass genau 32 Zeichen ankamen, sonst Exit 1. `pw` ist eine nicht
  exportierte Shellvariable.
- Setzen: `printf '%s\n' "$pw" | syncthing generate --no-port-probing --gui-user=upb-sync --gui-password=-`
  (`printf` ist eingebaut, kein Argument eines neuen Prozesses), vor jeder Syncthing-Instanz.
- Ablegen: `umask 077`; Temp-Datei `/run/syncthing/.gui-password.<pid>` schreiben, dann `mv` auf
  `/run/syncthing/gui-password` (atomar, 0600, Eigentümer der Dienstnutzer). Danach `unset pw`.
- Lesen durch den Operator: `docker compose exec syncthing cat /run/syncthing/gui-password` (läuft als Dienstnutzer).
- Lebensdauer: Der `tmpfs` beginnt mit jedem Containerstart leer (neu erstellt oder neu gestartet). Jeder Start setzt
  einen neuen Wert, der vorige gilt nicht mehr. In `config.xml` steht nur der bcrypt-Hash.

### 5.3 Abgleich: `configure_syncthing.sh`

Wird nur von `start_syncthing.sh` aufgerufen, während die vorläufige Instanz mit `--paused` läuft (§6). Jede Änderung
geht über die offizielle CLI mit `env -u STGUIADDRESS syncthing cli …`; Adresse und API-Schlüssel liest die CLI aus
`config.xml` (B6). Das Skript ändert nichts an `paused`, außer beim Anlegen des Ordners (pausiert).

1. Argumente: keine (sonst Exit 4).
2. Eigene ID: `syncthing device-id` (B7); Zeile `[syncthing] server device ID: <id>`.
3. Liste parsen (`,` und `=`); jede ID grob gegen `[A-Z2-7-]` und Länge 63 prüfen, sonst Exit 4 (zweite Linie). Die
   eigene ID in der Liste → Exit 4 vor jedem ändernden Aufruf, Zeile
   `[syncthing] ERROR SYNCTHING_DEVICES: contains the server's own ID`.
4. Ordner: fehlt `upb-sync`, anlegen mit Pfad `/srv/upb-sync/data`, Label `UPB Sync`, pausiert. Dann setzen: Typ
   `sendonly`, Pfad, Label, `ignorePerms` an (nur wenn abweichend; je Änderung eine feste Zeile).
5. Geräte: Jedes Gerät des Servers außer dem eigenen, das nicht in der Liste steht → löschen (D394 (A)), zuerst. Dann
   für jede ID der Liste: fehlend → anlegen (Name, falls angegeben; Adresse `dynamic`); Name abweichend → setzen;
   Ordner mit dem Gerät teilen, falls nicht geteilt.
6. Optionen: `urAccepted` = −1, `crashReportingEnabled` = false (nur wenn abweichend).
7. Zeile `[syncthing] OK reconciled devices=<n> changes=<n>`, Exit 0. Fehler der CLI → Zeile
   `[syncthing] ERROR syncthing cli failed: <step>` (fester englischer Name des Schritts), Exit 1.

Die genauen CLI-Unterbefehle (`syncthing cli config folders add`, `… folders upb-sync type set sendonly`,
`… folders upb-sync paused set true|false`, `… devices add --device-id … --name …`, `… devices <id> paused set false`,
`… folders upb-sync devices add --device-id …`, `… devices <id> delete`, `… options …`,
`syncthing cli operations shutdown`) bestätigt Probe P2 am gepinnten Image vor dem ersten Test. Weicht die CLI ab,
gilt dieselbe Semantik mit den belegten Befehlen. Fehlt ein Befehl ganz, nutzt das Skript die REST-API
(`/rest/config/…`, `/rest/system/shutdown`) über `curl` mit dem Schlüssel als Header aus einer Datei; der Schlüssel
steht dann nie in einem Argument (Vermerk im Abschluss).

## 6. Start, Freigabe und Neustarts (D395, D396, D397): `start_syncthing.sh`

Jede Syncthing-Instanz dieses Dienstes startet nur über dieses Skript (Einstieg nach §3.2). Kein `set -x`.

1. Argumente: keine (sonst Exit 4).
2. `.stignore` wirksam (§4.2), sonst Exit 4.
3. Neues Passwort nach §5.2 erzeugen und über stdin mit `syncthing generate` setzen.
4. Passwort nach §5.2 in `/run/syncthing/gui-password` ablegen, `unset pw`. Jeder Fehler in 3 oder 4 → Zeile
   `[syncthing] ERROR gui password failed` (ohne Wert), Exit 1, keine Instanz gestartet.
5. Vorläufige Instanz: `syncthing serve --paused --no-restart --no-upgrade --no-browser
   --gui-address=127.0.0.1:8384 &`; `trap` für TERM und INT beendet sie (`kill -TERM`, `wait`) und endet mit 143
   bzw. 130. Warten auf `/rest/noauth/health` höchstens 60 s, sonst Fehler.
6. `configure_syncthing.sh` (§5.3); Exit ≠ 0 → Fehler mit dessen Code.
7. Freigabe: jedes Gerät der Liste `paused set false`, zuletzt Ordner `upb-sync` `paused set false`. Zeile
   `[syncthing] OK released`.
8. Vorläufige Instanz beenden (`syncthing cli operations shutdown`, `wait`); Trap entfernen.
9. `exec syncthing serve --no-restart --no-upgrade --no-browser` (GUI nach Image-Standard `0.0.0.0:8384`).

**Fehler (Codex-Review Runde 2, DSS-R6):** Jeder Fehler in 5–9 beendet zuerst die vorläufige Instanz (`kill
-TERM`, `wait`, nach 10 s `kill -KILL`), dann endet das Skript mit dem Code, und Docker startet über dieses Skript neu
(wieder pausiert, B13). Kein Fehler führt zu Schritt 9. Je nach Zeitpunkt gilt:

| Zeitpunkt | Fehler | Zustand beim Fehler | Folge |
|---|---|---|---|
| vor der Freigabe | 5, 6 oder ein `paused set false` eines Geräts in 7 | Ordner pausiert, nichts wurde gesendet | Instanz beenden, Exit 4 bzw. 1 |
| während der Freigabe | `paused set false` des Ordners meldet einen Fehler | unbestimmt: Syncthing kann die Änderung übernommen haben | Instanz beenden, Exit 1; wurde sie übernommen, gilt die Zeile darunter |
| nach der Freigabe | 8 (`operations shutdown` scheitert, oder die Instanz endet nicht in 10 s) oder 9 (`exec` scheitert) | Ordner frei, Geräte genau nach der in 6 abgeglichenen Liste, `.stignore` in 2 geprüft | Instanz beenden (TERM, nach 10 s KILL), Exit 1, kein `exec`, kein weiterer Start im selben Lauf |

Nach einer erfolgreichen Freigabe darf die vorläufige Instanz bis zu ihrem Ende Daten senden, aber nur an die
Geräte, die Schritt 6 abgeglichen hat, und nur mit der in Schritt 2 geprüften `.stignore`. Das gilt auch, wenn
Schritt 8 scheitert. Eine zweite Instanz neben ihr startet nie: `exec` folgt nur auf ein bestätigtes Ende der
vorläufigen Instanz (`wait` mit Exit-Code). Zusätzlich hält Syncthing selbst eine Sperre auf das Home-Verzeichnis
(`flock` auf die Sperrdatei in `syncthingMain`, `cmd/syncthing/main.go`; ein zweiter `serve` endet mit Fehler).

**Neustart-Vertrag:**

| Anlass | Weg | Folge |
|---|---|---|
| `docker compose up -d` (neu erstellt, etwa nach Änderung der `.env`, oder gestartet) | Docker → Skript | Schritte 1–9 |
| Leere `SYNCTHING_DEVICES` (D426) | Skript schreibt nach 1 eine Zeile und wartet im Leerlauf; TERM/INT → Exit 0 | kein Schritt 2–9 |
| Exit des Skripts mit Fehler | `restart: unless-stopped` (Backoff) → Skript | erneut 1–9, jeder Versuch beginnt pausiert |
| Absturz, OOM oder Ende von Syncthing nach Schritt 9 | `--no-restart`: Prozess endet → Container endet → Docker → Skript | erneut 1–9 |
| „Restart“ in der GUI oder über die REST-API | wie Absturz (`--no-restart`) | erneut 1–9 |
| Neustart des Hosts oder des Docker-Daemons | `unless-stopped` → Skript (D426 (3)) | erneut 1–9 bzw. Leerlauf |
| `docker compose stop`/`down` | SIGTERM an den Hauptprozess (Schritt 9) bzw. an das Skript (Trap) | Ende ohne Freigabe einer neuen Konfiguration |

Damit gilt: Daten fließen nur aus einer Instanz, deren Start die Schritte 1–6 vollständig bestanden hat. Sie gehen
nur an die in Schritt 6 abgeglichenen Geräte, mit der in Schritt 2 geprüften `.stignore`.

**Logs (D397):** nur stdout/stderr; Syncthing selbst loggt auf stdout (`STLOGFILE` Standard `-`). Die Skripte geben
nur feste Zeilen, Geräte-IDs und Zähler aus.

## 7. Netz und Ports (D398)

- Eigenes Netz `syncthing`; Sync und Kalenderdienst hängen nicht daran.
- `127.0.0.1:8384` (GUI), `22000/tcp` und `22000/udp` auf allen Hostadressen; `21027/udp` nicht. Während Schritt 5–8
  lauscht die GUI nur auf `127.0.0.1` im Container und ist auch über die Portbindung nicht erreichbar.
- Discovery, Relays, NAT-Traversal: Standard von Syncthing; der Abgleich fasst sie nicht an (F-DS2).
- README: Zugriff auf die GUI per `ssh -L 8384:127.0.0.1:8384 <server>`; anderer Hostport bei belegtem 22000 per
  Override mit `ports: !override`; Geräte im LAN bei Bedarf mit fester Adresse `tcp://<server>:22000`.

## 8. Docker-Abnahme (durch einen Subagenten, Abnahme durch den Root; D399)

Harness `services/syncthing/acceptance/acceptance.py` nach dem Muster von
`services/calendar-sync/acceptance/acceptance.py`. Klon des Commits unter `/tmp`, eigener Projektname
`upbdsaccept<hex>`, Wegwerf-Tags für jedes gebaute Image, synthetische `.env`, Aufräumen auch bei Fehler nur der
eigenen Container, Netze, Volumes und Images. Kein Bind-Mount von Dateien (B11): Eingaben kommen per `docker cp` oder
aus Hilfscontainern in Volumes. Ausgabe nur „gleich“/„verschieden“, Exit-Codes, Zähler und Geräte-IDs, nie das
Passwort oder der API-Schlüssel.

**Netzgrenze (DSS-R4):** Der Dienst `sync`, der Kodierdienst und der Kalenderdienst werden nie gestartet. Gestartet
werden nur `validate-env` und `initialize-storage` (beide `network_mode: none`) als Abhängigkeiten,
`syncthing-init` (`none`), `syncthing` (Netz `syncthing`), Instanz B und Hilfscontainer. Ein Abnahme-Override setzt
das Netz `syncthing` auf `internal: true`; Hilfscontainer laufen mit `network_mode: none` bzw. im Testnetz. Interne
Netze veröffentlichen keine Ports; die Portbindung prüft A1 deshalb statisch (`docker compose config` nur im Harness,
`HostConfig.PortBindings`). Auf beiden Instanzen schaltet der Harness über die CLI `globalAnnounceEnabled`,
`relaysEnabled` und `natEnabled` ab. Das geschieht bei A in der pausierten Phase des ersten Starts per Wiederholung,
bei B vor dem Start per `generate`/CLI; das interne Netz verhindert jeden Versuch davor. Instanz B ist ein zweiter
Container aus dem gepinnten Basisimage (Wegwerfname, Wegwerf-Volume, dasselbe Netz, eigenes GUI-Passwort über stdin).

**Läufe des echten Syncs (DSS-R5, B15):** Ein Hilfscontainer aus dem Sync-Image (Wegwerf-Tag, `network_mode: none`,
Volumes `data`, `logs`, `state` des Projekts) startet `upb_sync.cli` mit dem Test-Transport gegen einen Loopback-Mock
im selben Container, nach dem Harness der Löschsteuerung. Synthetische Quellen: ein Kurs mit `f1.pdf` (2 MiB) und
`f2.pdf`. Lauf 1 legt beide an und setzt die Basen; Lauf 2: `f1.pdf` mit neuen Bytes (der Mock liefert sie langsam,
mindestens 30 s, damit `.tmp-<8 hex>` sichtbar liegt), `f2.pdf` verschwunden. Bei Bedarf Lauf 3, bis die
Löschsteuerung `f2.pdf` löscht (Regeln AP G, ohne Zurückstellung). Zusätzlich legt ein Hilfscontainer als `SYNC_UID`
die fremde Datei `data/WS2026-27/<kurs>/notiz.txt` an.

**Produktionskonfiguration (DSS-R4):** statisch, ohne Start. `docker compose config` ohne Profil am Commit gegen
dieselbe Ausgabe an `pkg/device-sync/start` (synthetische `.env`): alle Dienste, Volumes und Netze gleich; einzige
Abweichung ist die neue Umgebungsvariable `SYNCTHING_DEVICES` von `validate-env`.

| Nr. | Prüfung | bestanden, wenn |
|---|---|---|
| A0 | ohne Profil (`COMPOSE_PROFILES` leer; seit D426 ersetzt durch die Prüfung „leere Liste“ im Abschluss) | `docker compose create` (nichts gestartet) legt keinen Container `syncthing*`, kein Volume `…_syncthing` und kein Netz `…_syncthing` an; `docker compose config --services` ohne die zwei; statischer Vergleich oben gleich |
| A1 | Rechte, Einstieg, Ports | mit Profil (`up -d syncthing`): `syncthing-init` Exit 0, `syncthing` läuft; Prozessbaum (`docker top`): `syncthing-init` lief `initialize_syncthing.sh` als `SYNC_UID`, `syncthing` hat `tini` → `syncthing serve --no-restart …` als `SYNC_UID`, kein `/bin/syncthing <skript>` (DSS-R1); `ReadonlyRootfs` bei beiden; `CapAdd` nur bei `syncthing-init` (`CHOWN`, `SETUID`, `SETGID`); Mount `data` in `syncthing` `RW=false`; `PortBindings`: `8384/tcp` nur `127.0.0.1`, `22000/tcp` und `22000/udp`, kein `21027` |
| A2 | Erstes Einrichten | `data/.stfolder` (Ordner) und `data/.stignore` bytegleich mit der Vorlage; zweiter Start: `syncthing-init` meldet `already set up`, `data/` bytegleich und `mtime` gleich |
| A3 | Unwirksame `.stignore` (DSS-R3) | je ein frisches Projekt mit vorbereiteter `data/.stignore`: (a) ohne die Zeile, (b) `!.tmp-x` vor der Zeile, (c) `#include x` vor der Zeile, (d) Symlink, (e) Zeile erst nach einer anderen Regel. Je Fall: `syncthing` endet mit Exit 4 und der festen Zeile (`Restarting`), Datei bytegleich; B ist gepaart (ID in der Liste) und erhält in 2 min keine Datei und keinen Ordner-Index (`/rest/db/status` bei B ohne `upb-sync` bzw. 0 Dateien); danach (f) dieselbe Datei mit `(?d).tmp-*` als erster Regel und `!.tmp-x` dahinter → Freigabe, und eine Datei `.tmp-x` kommt bei B nicht an |
| A4 | Ordner | CLI an A: Typ `sendonly`, Pfad `/srv/upb-sync/data`, `ignorePerms` an, nicht pausiert, Zustand `idle`; Typ per CLI auf `sendreceive` geändert und `docker compose restart syncthing` → wieder `sendonly` |
| A5 | Paarung und Übertragung | B-ID in `SYNCTHING_DEVICES` von A; `up -d`; B fügt A mit Adresse `tcp://syncthing:22000` hinzu und nimmt die Freigabe `upb-sync` über seine CLI an (`receiveonly`; in A7 `sendreceive`); synthetischer Baum (Unterordner, Umlaute, eine Datei > 1 MiB) kommt bytegleich bei B an |
| A6 | `.tmp-*` | Hilfscontainer legt `data/WS2026-27/Kurs/.tmp-0123abcd` und `data/…/.tmp-move-m1/` an; nach Scan fehlen beide bei B, und `db/browse` bei A führt sie nicht |
| A7 | Send Only | B (`sendreceive`) ändert, legt an und löscht je eine Datei; nach Abgleich ist `data/` bei A bytegleich (Prüfsumme des Baums vor und nach), A meldet nur „out of sync“, kein Schreibfehler am Mount |
| A8 | Ersetzen und Löschen durch den Sync (DSS-R5) | nach Lauf 1 hat B `f1.pdf`, `f2.pdf`, `notiz.txt` bytegleich; während Lauf 2 fragt der Harness jede Sekunde Dateiliste von B und `db/browse` von A ab: nie ein Name `.tmp-*`; nach Lauf 2 (bzw. 3): `f1.pdf` bei B gleich den neuen Bytes (SHA-256), `f2.pdf` bei B entfernt, `notiz.txt` bei A und B bytegleich, eine bei B lokal angelegte Datei im `receiveonly`-Ordner bleibt; Exit-Codes der Läufe nach AP G |
| A9 | Entfernen | ID aus `SYNCTHING_DEVICES` entfernt, `up -d` → Zeile `devices=0`; bei A ist B kein Gerät mehr und der Ordner mit niemandem geteilt; danach in `data/` neue Datei `x1` → nicht bei B; Dateien bei B bleiben |
| A10 | Fehler vor und während des Abgleichs (DSS-R2) | Ausgang: B gepaart und abgeglichen. (a) vor dem Entfernen: Liste ohne B, aber mit der eigenen ID von A → Exit 4 vor jeder Änderung, `Restarting`; neue Datei `x2` in `data/` erreicht B in 2 min nicht, und `config.xml` im Volume zeigt den Ordner pausiert (ein Hilfscontainer liest nur dieses Attribut); (b) während des Entfernens: Liste ohne B; der Harness beendet das Skript per `docker exec … kill -KILL <pid des Skripts>` nach der Zeile `server device ID` mit Verzögerungen 0, 0,2, 0,5, 1 und 2 s; nach jedem Abbruch startet Docker selbst neu (`RestartCount` steigt), und `x3` erreicht B nie; am Ende ist B entfernt (wie A9) |
| A11 | Automatische Neustarts | B in der Liste: (a) `docker exec … kill -KILL <pid von syncthing serve>` → Container endet, Docker startet neu, Zeilen zeigen erneut pausierten Start, Abgleich und `released`; neue Datei `y1` kommt danach bei B an; (b) „Restart“ über die CLI von A (`operations restart`) → derselbe Weg; (c) zwischen zwei solchen Neustarts B aus der Liste entfernt (`.env` geändert, nur `docker compose restart`, ohne Neuerstellen) → Umgebung unverändert, B bleibt geteilt; mit `up -d` (neu erstellt) entfernt, `y2` nie bei B |
| A12 | Marker-Schutz | Override tauscht `data` von `syncthing` gegen ein leeres Wegwerf-Volume, `up -d` → Ordnerfehler „marker missing“ bzw. `.stignore`-Fehler (Exit 4); B behält alle Dateien (keine Löschung übertragen) |
| A13 | GUI-Passwort (D400) | `docker compose exec syncthing cat /run/syncthing/gui-password` liefert 32 Zeichen `[A-Za-z0-9]` (nur Länge und Zeichenklasse ausgegeben); GUI-Anmeldung aus einem Hilfscontainer im Netz-Namensraum von A mit `curl --config -`: Der Harness liest den Wert mit `docker compose exec` in eine Variable des Harness (nie ausgegeben) und gibt die Zeile `user = "upb-sync:<password>"` nur über stdin an den Hilfscontainer (`docker run -i`, Eingabe per `input=`); Nutzer und Passwort stehen damit in keinem Argument und keiner Umgebung. Ergebnis: 200, mit falschem Wert 401 (Codex-Review Runde 4, DSS-R8); Datei 0600, Eigentümer `SYNC_UID`, Ordner 0700 auf `tmpfs` (`/proc/mounts`); als anderer Nutzer (`exec -u 4242`) nicht lesbar; `docker compose restart syncthing` → neuer Wert, der alte ergibt 401; der Wert steht in keiner Ausgabe von `docker compose logs` (alle Dienste), in keiner Datei der Volumes `syncthing`, `data`, `logs`, nicht im Image, nicht in `docker inspect` (Environment, Argumente) von `syncthing`, `syncthing-init` und jedem Hilfscontainer, nicht in `/proc/<pid>/environ` oder `/proc/<pid>/cmdline` eines Prozesses im Container `syncthing` und im Hilfscontainer (abgefragt, während `curl` läuft; der Hilfscontainer startet dazu `curl` im Hintergrund und liest beide Dateien aller eigenen Prozesse) und in keinem Argument und keiner Umgebung, die der Harness selbst an einen Unterprozess übergibt (der Harness protokolliert jede Argumentliste und Umgebung intern und prüft sie) (nur bytegleich verglichen, nie ausgegeben); `config.xml` enthält einen bcrypt-Hash |
| A14 | `validate-env` | `SYNCTHING_DEVICES` mit falschem Prüfzeichen → Exit 4, Zeile mit dem Namen, Wert nicht in Ausgabe und `logs/`; `syncthing-init` und `syncthing` starten dann nicht; `docker compose config` (nur im Harness): kein Dienst hat `SYNCTHING_GUI_PASSWORD` oder `env_file` |

Bestanden, wenn alle Punkte grün sind. Was ein Punkt nicht zeigen kann (etwa A1 die tatsächliche Erreichbarkeit von
`127.0.0.1:8384` auf dem Host, weil der Devcontainer nicht im Host-Netz läuft), steht im Abschluss und geht in die
Live-Checks.

## 9. Live-Checks des Nutzers (O28)

| Nr. | Gerät | Schritte | erfüllt, wenn |
|---|---|---|---|
| L-DS1 | Laptop (Syncthing des Nutzers) | Laptop-ID in `SYNCTHING_DEVICES` der `.env` (D426); `docker compose up -d`; Server-ID aus `docker compose logs syncthing`; auf dem Laptop Server-Gerät hinzufügen, Freigabe `UPB Sync` als Receive Only annehmen | Baum vollständig; `.tmp-*` nie sichtbar; eine lokale Änderung zeigt „Lokale Änderungen rückgängig machen“ |
| L-DS2 | Android (Syncthing-Fork; die offizielle App ist eingestellt) | ID ergänzen, `up -d`; auf dem Telefon Server hinzufügen, Freigabe annehmen bzw. „Auto Accept“ mit Standardtyp Receive Only | Dateien kommen über WLAN und Mobilnetz an (globale Discovery bzw. Relay, F-DS2) |
| L-DS3 | iOS (Möbius Sync, Drittanbieter) | wie L-DS2 | wie L-DS2; Pfadlänge im App-Ordner unproblematisch |
| L-DS4 | GUI | `ssh -L 8384:127.0.0.1:8384 <server>`, Browser `http://127.0.0.1:8384`, Nutzer `upb-sync` | Anmeldung mit dem Passwort; vom LAN aus ist `http://<server>:8384` nicht erreichbar |
| L-DS5 | Entfernen | eine ID aus `.env` entfernen, `up -d` | das Gerät verliert die Freigabe, seine Dateien bleiben |

## 10. Tests (Pflicht → Test, Test zuerst)

| ID | Pflicht | Datei | Fälle |
|---|---|---|---|
| DS1 | Grammatik `SYNCTHING_DEVICES` (D394) | `packages/core/tests/test_env_checks.py` | leer gültig; 1 und 20 Einträge gültig, 21 ungültig; `name=ID` und nur `ID`; Kleinbuchstaben, ohne `-`, 9 Gruppen, Zeichen `0`/`1`/`8`, falsches Prüfzeichen (je Block) ungültig; Leerzeichen, leerer Eintrag (`,,`, Komma am Ende), doppelte ID, doppelter Name, Name mit Leerzeichen oder 33 Zeichen ungültig; Regeltext enthält keinen Wert; IDs aus Probe P1 |
| DS2 | Kein GUI-Passwort in der Konfiguration (D400) | `tests/test_compose_contract.py`, `tests/test_template_env.py`, `packages/core/tests/test_env_checks.py` | `SYNCTHING_GUI_PASSWORD` kommt in keiner Compose-Datei, nicht in `template.env`, nicht in `env_checks` (`CHECKS`, `DEFAULTS`) und nicht in `validate_env.SECRETS` vor; kein Dienst hat `env_file` |
| DS3 | Vorlage (D173, D391, D426) | `tests/test_template_env.py` | `# SYNCTHING_DEVICES=` genau einmal mit Erklärung; kein `COMPOSE_PROFILES` (Selbsttest: eine nur von Compose gelesene Variable ist ein Befund); Standards = Compose = `DEFAULTS` |
| DS4 | Compose (D391, D392, D396, D398) | `tests/test_compose_contract.py` | Root-`include` um `services/syncthing/compose.yaml`; genau zwei Dienste, ohne Profil, kein Dienst hängt von ihnen ab (D426); Image `upb-sync-syncthing:local`, `pull_policy: build`, Build wie die übrigen; Sicherheitswerte je Dienst ausgeschrieben; **`entrypoint` gesetzt und kein `command`** (`syncthing-init` `[/bin/entrypoint.sh, initialize_syncthing.sh]`, `syncthing` `[start_syncthing.sh]`, DSS-R1); `syncthing-init`: `user 0:0`, `network_mode: none`, `cap_add` genau `CHOWN`, `SETUID`, `SETGID`, `data` beschreibbar, `environment` genau `PUID`/`PGID` aus `SYNC_UID`/`SYNC_GID` und `SYNCTHING_DEVICES` (D426); `syncthing`: `data` mit `read_only: true`, Volume `syncthing` unter `/var/syncthing`, kein `logs`/`state`, Ports genau wie §7, Netz `syncthing`, `environment` genau `SYNCTHING_DEVICES`, `tmpfs` genau `/run/syncthing:uid=${SYNC_UID:-1000},gid=${SYNC_GID:-1000},mode=0700` (D400), `restart: unless-stopped` (D426 (3)); `validate-env` prüft `SYNCTHING_DEVICES` mit demselben Ausdruck; kein `IMT_*`/`DAV_*` in Syncthing-Diensten; kein anderer Dienst erhält `SYNCTHING_*`; Override-Vorlage bindet `data` in beide (in `syncthing` `read_only`) |
| DS5 | Layout und Dockerfile (D391) | `tests/test_repository_layout.py`, `tests/test_build_contract.py` | `services/syncthing` mit `Dockerfile`, `Dockerfile.dockerignore`, `compose.yaml`, ohne `pyproject.toml` (einzige Ausnahme); `FROM syncthing/syncthing:2.1.7@sha256:<64 hex> AS runtime` (Tag und Digest, nie ohne Digest); `ENTRYPOINT ["start_syncthing.sh"]` und `CMD []` (DSS-R1); kein `RUN`, kein `USER`; `.dockerignore` lässt nur `scripts/` und `config/` des Dienstes zu |
| DS6 | `start_syncthing.sh` (D395, D396) | `tests/test_syncthing_scripts.py` | Stub `syncthing` im `PATH` mit Zustand (Ordner, Geräte, `paused`, laufende Instanz) protokolliert Argumente, stdin und Umgebung jedes Aufrufs: **GUI-Passwort (D400):** 32 Zeichen `[A-Za-z0-9]`, nur auf stdin von `generate`, nie in Argumenten oder der Umgebung eines Aufrufs; `generate` vor dem ersten `serve` (also vor jeder Freigabe); zwei Starts ergeben verschiedene Werte; `/run/syncthing/gui-password` (im Test über die Pfadzeile, siehe unten) enthält genau den an `generate` gegebenen Wert, Modus 0600, Eigentümer der aufrufende Nutzer, keine Temp-Datei übrig; `/dev/urandom` liefert zu wenig, `generate` scheitert oder Ablage scheitert → Exit 1 ohne `serve`; Reihenfolge `generate` → `serve --paused …` → Abgleich → Freigabe (Geräte, zuletzt Ordner) → `shutdown` → `exec serve` ohne `--paused`; Argument → Exit 4 ohne `serve`; **Fehlerinjektion an jedem Aufruf k nach `serve --paused` (DSS-R2, DSS-R6), je Zeitpunkt nach §6: (a) vor der Freigabe (Abgleich, `paused set false` eines Geräts): kein `paused set false` für den Ordner; (b) beim `paused set false` des Ordners; (c) nach der Freigabe (`operations shutdown` scheitert; Instanz endet nicht in 10 s, Stub ignoriert TERM): TERM und danach KILL an die vorläufige Instanz. In allen drei Fällen: vorläufige Instanz beendet, kein zweites `serve`, kein `exec`, Exit ≠ 0. In jedem Lauf (mit und ohne Fehler) steht der `paused set false` des Ordners nach dem letzten ändernden Aufruf des Abgleichs und nach der `.stignore`-Prüfung, und er betrifft nur Geräte der Liste**; SIGTERM während des Abgleichs → Instanz beendet, Exit 143; stdout und stderr enthalten das Passwort in keinem Fall; **leere oder fehlende `SYNCTHING_DEVICES` (D426 (3)):** genau eine Zeile `[syncthing] OK disabled: SYNCTHING_DEVICES is empty`, keine `.stignore`-Prüfung, kein Passwort, kein Aufruf von `syncthing`, der Prozess läuft weiter (Leerlauf); SIGTERM → Exit 0 binnen 2 s, kein Kindprozess übrig |
| DS7 | `initialize_syncthing.sh` (D393) | `test_syncthing_scripts.py` | ohne `config.xml`: `.stfolder` und `.stignore` angelegt, `.stignore` bytegleich mit der Vorlage; vorhandene `.stignore` bytegleich; vorhandener `.stfolder` (auch als Datei) bleibt; mit `config.xml`: `data/` unverändert (Baum, Inhalte, `mtime`); `data/` fremder Eigentümer → Exit 4; Argument → Exit 4 |
| DS8 | `configure_syncthing.sh` (D394, D395) | `test_syncthing_scripts.py` | Stub mit Zustand für die bestätigten CLI-Befehle: leerer Start → Ordner pausiert angelegt, `sendonly` usw., Geräte und Freigaben genau nach Liste, Optionen; Löschen vor Anlegen; zweiter Lauf ohne Änderung → keine ändernden Aufrufe; entferntes Gerät → gelöscht; Name geändert → gesetzt; eigene ID → Exit 4 ohne ändernden Aufruf; kein Aufruf ändert `paused` außer beim Anlegen; `STGUIADDRESS` bei keinem CLI-Aufruf gesetzt; CLI-Fehler → Exit 1; Ausgabe nur feste Zeilen, IDs und Zähler |
| DS9 | `.stignore`-Prüfung (D393, DSS-R3) | `test_syncthing_scripts.py` | bestanden: Vorlage; Vorlage mit CRLF; Kommentare und Leerzeilen davor; eigene Regeln, `!.tmp-x` und `#include x` dahinter. Blockiert (Exit 4, feste Zeile, Datei bytegleich, kein `serve`): fehlt, Symlink, Ordner, leer, nur Kommentare, andere erste Regel, `!.tmp-x` davor, `#include x` davor, ` (?d).tmp-*` mit Leerzeichen, `(?d).tmp-*x`, BOM am Anfang |
| DS10 | Ablage bleibt fremd (D281, D393) | `services/sync/tests/test_deletion_run.py`, `packages/core/tests/storage/test_storage.py` | `data/.stfolder/` und `data/.stignore` auf oberster Ebene bleiben nach Löschlauf (auch Semester außerhalb des Fensters) und Aufräumen der Temp-Dateien bytegleich |
| DS11 | Skriptstil | `tests/test_syncthing_scripts.py` | `sh -n` je Skript; Modus 0755 im Repository; `#!/bin/sh`, `set -eu`; kein `set -x`; kein `curl`/`wget` außer in der REST-Ausweichlösung (§5.3) |

Feste Pfade (`/srv/upb-sync/data`, `/var/syncthing`, `/run/syncthing`, `/usr/local/share/upb-sync/stignore`) stehen
je Skript in einer Zeile am Anfang. Die Tests DS6–DS9 laufen mit Kopien der Skripte, in denen nur diese Zeilen auf
temporäre Ordner zeigen. Im Produktcode gibt es dafür keinen Schalter.

## 11. Schritte (Test zuerst; je Schritt ein Conventional Commit)

| Nr. | Inhalt | Prüfung |
|---|---|---|
| 0 | Probe am gepinnten Image mit den Compose-Dateien dieses Plans in einem Wegwerfprojekt (kein Produktcode; Ergebnis in den Abschluss): P1 drei Geräte-IDs per `syncthing generate` in Wegwerf-Volumes; P2 CLI-Befehle aus §5.3 gegen eine laufende Wegwerf-Instanz (mit `env -u STGUIADDRESS`), auch `device-id` und `paused set`; P3 Ordner `sendonly` auf schreibgeschütztem Mount mit `.stfolder` bleibt `idle`, `read_only: true` ohne `tmpfs` (sonst `tmpfs: /tmp` und Vermerk); P4 `.stfolder` als leerer Ordner genügt; P5 **genau die Compose-Kombination aus §3.2** (Image-`ENTRYPOINT`/`CMD`, `entrypoint:` je Dienst): `syncthing-init` übereignet nur die Volume-Wurzel und läuft als Dienstnutzer, `syncthing` startet `start_syncthing.sh` (Prozessbaum), kein `/bin/syncthing` mit Skript als Argument; P6 Marker-Befehl aus §4.3; P7 `serve --paused`: kein Gerät verbindet sich, kein Index wird gesendet, bis die Freigabe erfolgt (B mit gültiger Freigabe als Gegenstelle); P8 `--no-restart`: Absturz (KILL) und `operations restart` beenden den Container, Docker startet neu; P9 `tmpfs` `/run/syncthing` mit `uid`, `gid`, `mode=0700` unter `read_only: true` gehört dem Dienstnutzer und ist nach `docker compose restart` leer (scheitert P9: Stopp, Rückfrage an den Root, kein Ausweichweg, DSS-R7); `tr`, `head` und `/dev/urandom` im Image (busybox) liefern 32 Zeichen | Befehle und Ergebnisse im Abschluss; keine Abweichung von §3–§7 oder Abweichung mit Begründung |
| 1 | `feat(util): check the Syncthing device list` (DS1, DS2, DS3 ohne Compose-Teil): `env_checks` (`SYNCTHING_DEVICES`), `services/util/compose.yaml` (`validate-env` erhält `SYNCTHING_DEVICES`), `template.env` (Wortlaut §12) | `uv run pytest packages/core/tests/test_env_checks.py services/util/tests tests/test_template_env.py tests/test_compose_contract.py -q` grün |
| 2 | `feat(syncthing): add the device sync service` (DS4–DS9, DS11): `services/syncthing/*`, Root-`compose.yaml`, Override-Vorlage, Tests | `uv run pytest tests -q` grün; `docker compose config --quiet` mit und ohne Profil (synthetische `.env`) |
| 3 | `test(sync): keep Syncthing markers at the storage root` (DS10) | Test grün ohne Produktänderung (sonst Befund an den Root) |
| 4 | `docs: describe the device sync` (README-Abschnitt §12, Hinweis bei „Lesbare Ablage“ und Syncthing-Absätzen; spec §5.7 an Proben angleichen) | `git diff --check`; `check-contracts` 0; Doku-Tests grün |
| 5 | `test(syncthing): add the Docker acceptance` (`services/syncthing/acceptance/acceptance.py`) und Abnahme §8 (Subagent) | A0–A14 grün |
| 6 | Abschluss im Plan | — |

## 12. Wortlaut Vorlage und README

`template.env`, nach dem Kalenderblock:

```
# Optional: Gerätesync mit Syncthing (spec §5.7). Zum Einschalten SYNCTHING_DEVICES setzen. Leer = Gerätesync aus;
# der Dienst syncthing endet dann sofort mit Exit 0. Wirkt nach docker compose up -d. Das GUI-Passwort erzeugt der
# Dienst bei jedem Start selbst: docker compose exec syncthing cat /run/syncthing/gui-password
# Geräte, mit denen data/ geteilt wird: Geräte-ID oder name=Geräte-ID, kommagetrennt ohne Leerzeichen, höchstens 20,
# z. B. laptop=AAAAAAA-…,phone=BBBBBBB-…. Nicht aufgeführte Geräte entfernt der Server beim nächsten Start.
# SYNCTHING_DEVICES=
```

README, neuer Abschnitt „Gerätesync (Syncthing)“: Einschalten (zwei Zeilen der `.env`, `docker compose up -d`; eine
Änderung der `.env` wirkt erst mit `up -d`, nicht mit `restart`); Server-ID (`docker compose logs syncthing` oder
`docker compose exec syncthing syncthing device-id`); auf jedem Gerät Server hinzufügen, Freigabe `UPB Sync` als
Receive Only mit Papierkorb-Versionierung annehmen bzw. „Auto Accept“; Geräte entfernen; GUI per SSH-Tunnel mit
Nutzer `upb-sync` und dem Passwort aus `docker compose exec syncthing cat /run/syncthing/gui-password` (jeder Start
des Containers setzt ein neues, ein altes Browser-Login gilt dann nicht mehr); was der
Abgleich bei jedem Start zurücksetzt und dass jeder Start pausiert beginnt (D395); Ports, Hostport ändern, feste
Adresse; Marker und `.stignore` (einmalig angelegt, erste Regel muss `(?d).tmp-*` bleiben, sonst startet der Dienst
nicht; nicht in der GUI änderbar, weil `data/` nur lesend eingebunden ist; nach einer Änderung im Hostverzeichnis
neu starten); Marker fehlt (§4.3); Volume `upb-sync_syncthing` enthält Schlüssel und Datenbank: Löschen erzeugt eine
neue Server-ID, alle Geräte müssen neu koppeln; `SYNC_UID` geändert → Volume-Eigentümer passt nicht (keine
automatische Rechteänderung). Logs nur `docker compose logs` (D397). Absatz „Eigene Syncthing-Instanz statt des
Dienstes“: `data/` per Override als Hostverzeichnis, in der eigenen Instanz als Send Only teilen, `.stfolder` und
`.stignore` selbst anlegen, `SYNCTHING_DEVICES` leer (D426). Der bisherige Satz zu `.stignore` bei „Lesbare Ablage“ verweist auf den
neuen Abschnitt.

## 13. Risiken

| Nr. | Risiko | Gegenmaßnahme |
|---|---|---|
| R1 | Ein leeres oder falsches `data` wird als „alles gelöscht“ an die Geräte gesendet | Marker nur beim ersten Einrichten (D393); A12; Papierkorb-Versionierung auf den Geräten (README) |
| R2 | Port 22000 auf dem Host belegt (eigene Syncthing-Instanz des Nutzers) | `syncthing` startet nicht, Fehler in `docker compose ps`; Override mit anderem Hostport (README); F-DS1 |
| R3 | `.stignore` wird während des Betriebs im Hostverzeichnis unwirksam gemacht | im Container schreibgeschützt, kein Dienst schreibt sie; Prüfung bei jedem Start (§4.2); README: nach Änderung neu starten; Restrisiko nur durch den Operator |
| R4 | Die CLI ändert sich mit einem Digest-Update | Probe P2, DS6 und DS8 gegen die bestätigten Befehle; ein Update ist ein eigener Commit mit Docker-Abnahme |
| R5 | GUI-Änderungen an Ordner oder Geräten gehen beim nächsten Start verloren | dokumentiert (D395); `.env` ist die einzige Quelle |
| R6 | Globale Discovery und Relays geben IP und Geräte-ID an die Infrastruktur des Syncthing-Projekts | Standard wie auf den Geräten; abschaltbar in der GUI; F-DS2 |
| R7 | Halbe Datei während einer Übernahme wird gesendet | `(?d).tmp-*` als erste Regel, bei jedem Start geprüft; Übernahme per Umbenennen (D159); A8 |
| R8 | Pfade zu lang auf Windows | D90 (58 Einheiten Präfix), README |
| R9 | Docker-outside-of-Docker verhindert Bind-Mounts im Harness | eigenes Image (D391), Eingaben per `docker cp` (B11) |
| R10 | Ein Gerät, das aus der Liste entfernt wurde, behält Zugriff, weil der Abgleich scheitert oder ein Neustart ihn umgeht | jeder Start pausiert, Freigabe erst nach vollständigem Abgleich, `--no-restart` (§6, D395); DS6, A10, A11 |
| R11 | Ein Neustart ohne Neuerstellen (`docker compose restart`) nutzt die alte Umgebung | README: `.env`-Änderungen mit `up -d`; A11 (c) |
| R12 | Image-Entrypoint ändert sein Verhalten als root | P5; Digest gepinnt; nur `syncthing-init` nutzt ihn |
| R13 | Andere Dienste erreichen die GUI | eigenes Netz; GUI mit Passwort; API-Schlüssel nur im Volume |
| R14 | Zwei Syncthing-Starts je Containerstart verlängern den Start | nur Sekunden; Option B in D395 als Ausweg |
| R15 | Das GUI-Passwort ändert sich bei jedem Containerstart; ein gespeichertes Browser-Passwort passt dann nicht | vom Nutzer so gewählt (D400); README nennt den Befehl zum Auslesen |

## 14. Definition of Done

- Schritte 0–5 committet, jeder Schritt mit den genannten Tests grün; ganze Suite grün.
- Docker-Abnahme A0–A14 grün im Wegwerfklon, Ergebnisse im Abschluss.
- spec §5.7 entspricht den Proben; README und `template.env` nach §12.
- Ohne Profil keine Änderung am bisherigen Betrieb (A0, statischer Vergleich); seit D426: mit leerer
  `SYNCTHING_DEVICES` endet `syncthing-init` mit Exit 0, `syncthing` läuft im Leerlauf, die übrigen starten
  (Abschluss, Nutzer-Review).
- Kein Secret in Ausgaben, Volumes außer dem bcrypt-Hash, Argumenten oder Logs (A13, DS6).
- Review-Gate nach AGENTS.md bestanden; Abschluss unten ausgefüllt.

## 15. Annahmen und offene Fragen

- Provisorisch: D391–D398 (Annahmen des Root bzw. des Drafters); Geräte-IDs sind keine Secrets (D394).
- F-DS1 (Port 22000, Override bei Konflikt), F-DS2 (Discovery und Relays an) und F-DS3 (entfernte Geräte löschen):
  Empfehlungen übernommen, provisorisch, empfohlen, Nutzer gefragt 2026-11-08, keine Gegenstimme
  ([decisions.md](../decisions.md) Offene Fragen, D394, D398).
- F-DS4 entschieden (Nutzer 2026-11-08): neues GUI-Passwort je Start im `tmpfs` des Containers (D400); keine
  Änderung an AGENTS.md.
- Lesart von „1. Die Antwort ist "Ja!"“ als Zustimmung zu Syncthing (D390), vom Root gegen seine Frage zu prüfen.

## Abschluss

- **Auftrag (Root, 2026-11-08):** Umsetzung des Pakets `device-sync` nach diesem Plan (Plan-Commit d4f5613), test-first
  Schritt für Schritt. Nutzerentscheidungen: eigener Dienst; Geräte-IDs in der `.env` (`SYNCTHING_DEVICES`);
  automatische Freigabe, Send Only; Abnahme mit zwei Syncthing-Instanzen in Docker (D399); GUI-Passwort bei jedem Start
  neu, nur im `tmpfs` (D400); F-DS1 bis F-DS3 wie empfohlen. Grenzen: nur Wegwerfklone, -Tags, -Projekte und -Netze unter
  `/tmp`; interne Netze ohne Discovery, Relays und NAT; einziger externer Zugriff der Pull von
  `syncthing/syncthing:2.1.7` per Digest; kein Sync mit Netz; kein Merge, keine Tags; Harness unter
  `.local/agents/scratch/device-sync/`.
- **Basis-Commit:** d4f5613 (Tag `pkg/device-sync/start`); Branch `feat/device-sync`, Worktree
  `.local/agents/worktrees/device-sync`.
- **Schritt 0, Proben (2026-11-08, Wegwerfprojekt `dsprobeb440b1` unter `/tmp`, internes Netz, Ports zurückgesetzt):**
  Digest per `docker buildx imagetools inspect` gleich `sha256:2b71da7c…f7546`, Pull nur per Digest.
  - P1: drei Geräte-IDs per `generate` in Wegwerf-Volumes (`network none`); Testfälle DS1/DS6–DS8.
  - P2: CLI-Befehle bestätigt (mit `env -u STGUIADDRESS`): `syncthing device-id`; `cli config folders list|add --id
    --label --path --paused`; `folders upb-sync {type,path,label,ignore-perms,paused} get|set`;
    `folders upb-sync devices list|add --device-id`; `devices list|add --device-id --name --paused`;
    `devices <id> {name,paused} get|set`, `devices <id> delete` (entfernt auch die Freigabe); Optionen `uraccepted`
    (`set -- -1`), `crenabled`, `global-ann-enabled`, `relays-enabled`, `natenabled`; `operations shutdown|restart`.
    Fehler enden ≠ 0. `devices add` ohne `--paused` legt ein freies Gerät an (D424). `generate --gui-password=-`
    gibt kein Passwort aus; `config.xml` enthält nur den bcrypt-Hash. Keine REST-Ausweichlösung nötig.
  - P3: Send Only auf schreibgeschütztem Mount mit `.stfolder`, `read_only: true` ohne weiteres `tmpfs`: `idle`, keine
    Fehler. P4: leerer Ordner `.stfolder` genügt.
  - P5: genau die Compose-Kombination aus §3.2: `syncthing-init` lief als 1000 (su-exec), Volume-Wurzel 1000:1000
    (nicht rekursiv); `syncthing`: `docker-init -- start_syncthing.sh` → per `exec` `syncthing serve …` (Monitor plus
    Kindprozess `/bin/syncthing serve`); kein `/bin/syncthing <skript>`. **Befund:** `COPY --chmod=644` der Vorlage legt
    den Elternordner mit 0644 an (BuildKit), `syncthing-init` scheitert → Vorlage ohne `--chmod` (D420).
  - P6: **Befund:** Marker-Befehl aus §4.3 scheitert als root (kein `DAC_OVERRIDE`); mit `--user 1000:1000` belegt
    (D421, README).
  - P7: `serve --paused`: 60 s keine Verbindung, kein Index bei B; Freigabe des Geräts → verbunden, aber nichts
    gesendet; Freigabe des Ordners → Datei kommt an.
  - P8: `--no-restart`: KILL des Kindprozesses oder des Monitors und `operations restart` beenden den Container,
    `RestartCount` steigt.
  - P9: `tmpfs` `/run/syncthing` mit `uid`, `gid`, `mode=0700` unter `read_only: true`: im Container 1000:1000 0700
    (der Host zeigt per userns-remap verschobene IDs), Datei 0600; nach `docker compose restart` leer; busybox `tr`/`head`
    liefern 32 Zeichen. **Bestanden, kein Ausweichweg nötig.**
- **Umsetzung (rot → grün, je Schritt ein Commit):**
  - Schritt 1 `01319d8` `feat(util): check the Syncthing device list`: rot 58 failed/246 passed; grün 305 passed
    (Prüfbefehl des Plans). Nachtrag `ee6f9f8` `fix(util): register the device list check in the locations`
    (`tests/test_locations.py` verlangte `generate_locations.py --write`).
  - Schritt 2 `f68032e` `feat(syncthing): add the device sync service`: rot 38 failed/38 passed plus Sammelfehler von
    `tests/test_syncthing_scripts.py` (Dienstdateien entfernt); grün 123 passed; `uv run pytest tests -q` 610 passed;
    `docker compose config --quiet` mit und ohne Profil (synthetische `.env`, Kopie unter `/tmp`) und mit
    Override-Vorlage gültig. Zusätzlich nötig: `exclude = ["services/syncthing"]` im uv-Workspace (D423) samt
    `tests/test_project_scripts.py`.
  - Schritt 3 `9a8c358` `test(sync): keep Syncthing markers at the storage root`: DS10 grün ohne Produktänderung (kein
    Rot möglich, Charakterisierung wie im Plan vorgesehen); 130 passed.
  - Schritt 4 `278a510` `chore(dev): classify the English words of the device sync` (27 Befunde von
    `rename_to_english.py check` aus Schritt 1 und 2) und `db64a73` `docs: describe the device sync` (README-Abschnitt
    „Gerätesync (Syncthing)“ nach §12, spec §5.7 und §6.1 nach den Proben, D420–D424). `template.env` nach §12
    (Wortlaut) kam mit Schritt 1.
  - Schritt 5: Harness `.local/agents/scratch/device-sync/acceptance.py` mit `inside.py` (nicht versioniert, Auftrag
    des Root; Plan §11 sah `services/syncthing/acceptance/` und einen Commit vor, D425 (4)).
- **Abweichungen vom Plan (mit Grund):**
  - Dockerfile: Vorlage ohne `--chmod` (D420). Marker-Befehl mit `--user` (D421). uv-Workspace `exclude` (D423).
  - Bereitschaft der vorläufigen Instanz über `syncthing cli show system` statt `curl …/rest/noauth/health`; neue
    Geräte mit `--paused` (D424). Die Skripte rufen kein `curl` auf.
  - Fehlerzeilen der Skripte gehen nach stderr; die Ablage des Passworts unterdrückt Fehlermeldungen der Shell
    (sonst stünde ein Pfad außerhalb der festen Zeilen in der Ausgabe).
  - DS6: Fehlerinjektion an jedem Aufruf nach `serve --paused` außer der Bereitschaftsprobe (wird bis 60 s wiederholt,
    ein Fehler dort ist kein Fehlerfall) und dem `exec`-`serve` selbst.
  - Docker-Abnahme: Python-Images offline (D422), A3 im gekoppelten Projekt mit gestopptem Dienst, A8 mit Halt vor dem
    Umbenennen, A13 mit `/meta.js` und 403 (D425). A10 (a) prüft statt `paused` in `config.xml`, dass `config.xml` (ohne GUI-Abschnitt)
    unverändert bleibt: Befund zu B13, die Pause von `serve --paused` wird nicht gespeichert, jeder Start pausiert neu
    (D425 (5)). A8 liegt im Szenario der Testhelfer unter
    `data/unassigned/Zweiter Kurs/` statt `data/WS2026-27/<kurs>/`; die Dateinamen sind `01 Folie eins.pdf` und
    `02 Folie zwei.pdf` (Einzeldateien, D217).
- **Abnahme:**
  - Ganze Suite: 5488 passed (db64a73, 17:00 min). `rename_to_english.py check` 0 Befunde, `check-contracts` 0
    Befunde, `generate_locations.py --check` 0, `uv lock --offline --check` gültig, `git diff --check` sauber,
    Doku-Tests (`test_contract_docs`, `test_english_contracts`, `test_rename_to_english`, `test_repository_layout`,
    `test_template_env`, `test_compose_contract`, `test_architecture`, `test_run`, `test_pilot_report`) 235 passed.
  - Docker A0–A14 (2026-11-09, Projekt `upbdsacceptce5f02c3`, Klon von db64a73; Code wie HEAD): **35 von 35 Punkten
    grün, 22 min**, danach kein Container, Volume, Netz oder Image des Laufs übrig. Ergebnisse je Punkt: A0 `create` ohne
    Profil legt 5 Container ohne Syncthing an, Volumes nur `data`, `logs`, `state`, nichts gestartet; statischer
    Vergleich mit `pkg/device-sync/start` ohne Abweichung außer `SYNCTHING_DEVICES` von `validate-env`. A1 Ports
    (`config` und `HostConfig.PortBindings` eines nie gestarteten Containers) `8384/tcp` nur `127.0.0.1`, `22000/tcp`,
    `22000/udp`; Prozessbaum `docker-init -- start_syncthing.sh` → `syncthing serve --no-restart …` als 1000;
    `ReadonlyRootfs` beide, `CapAdd` nur `syncthing-init`, `data` in `syncthing` `RW=false`, Marker gehören 1000.
    A2 Marker bytegleich mit der Vorlage, zweiter Start `already set up`, `data/` unverändert (Baum, Bytes, `mtime`).
    A3 (a)–(e) je Exit 4 mit fester Zeile, `restarting`, Datei unverändert, neue Datei 2 min nicht bei B; (f)
    Freigabe, `.tmp-x` nie bei B. A4 Ordner `sendonly`, Pfad, `ignorePerms`, frei, `idle`; `sendreceive` nach
    Neustart wieder `sendonly`. A5 Baum mit Unterordnern, Umlauten und 1,5 MiB bytegleich bei B. A6 `.tmp-*` weder
    bei B noch im Index von A. A7 Änderungen von B (`sendreceive`) lassen `data/` bytegleich, A meldet 3 fehlende
    Einträge, keine Schreibfehler. A8 Lauf 1 Exit 0, B hat f1, f2, `notiz.txt`; Lauf 2 Exit 0: `.tmp-<8 hex>` in 17
    von 19 Abfragen in `data/`, 0-mal bei B und im Index; f1 mit neuen Bytes, f2 entfernt, `notiz.txt` gleich, lokale
    Datei bei B bleibt. A9 `devices=0`, A kennt nur sich, Ordner mit niemandem geteilt, `x1` nicht bei B, Dateien bei
    B bleiben. A10 (a) eigene ID: Exit 4, keine Änderungszeile, `config.xml` ohne GUI-Abschnitt unverändert, `x2` 2 min
    nicht bei B; (b) KILL des Skripts 0, 0,2 und 0,5 s nach der Zeile `server device ID` → jeweils Neustart durch
    Docker; bei 1 s war der Start schon fertig (B entfernt); `x3` nie bei B. A11 (a) KILL von `syncthing serve` und
    (b) `operations restart` → Neustart, erneut pausiert, abgeglichen, freigegeben, `y1` kommt an; (c) `restart`
    behält die alte Umgebung, `up -d` entfernt B, `y2` nie bei B. A12 leeres `data`-Volume: Start blockiert, B
    behält 36 von 36 Dateien. A13 Passwort 32 Zeichen; Anmeldung an `/meta.js` richtig 200, falsch 403; Datei 0600,
    Ordner 0700 von 1000 auf `tmpfs`, Nutzer 4242 kann nicht lesen; Wert in keinem Log, `inspect`, `/proc`, Volume,
    Image oder Argument des Harness; `config.xml` mit bcrypt; nach `restart` neuer Wert, alter abgelehnt. A14 falsches
    Prüfzeichen: `validate-env` Exit 4 mit Variablennamen, Wert in keiner Ausgabe und nicht in `logs/`,
    `syncthing-init` und `syncthing` nie gestartet, kein `SYNCTHING_GUI_PASSWORD`, kein `env_file`.
    Frühere Läufe (Harness-Fehler) in `run1.txt`–`run4.txt` neben dem Harness; Lauf 3 zeigte R3 (D425 (2)), Lauf 4 den
    Befund zu B13 (D425 (5)).
  - Nicht durch die Abnahme belegt (Live-Checks): die tatsächliche Erreichbarkeit von `127.0.0.1:8384` und `22000`
    auf dem Host (der Devcontainer läuft nicht im Host-Netz, die Abnahme setzt die Ports im internen Netz zurück und
    prüft sie statisch: `docker compose config` und `HostConfig.PortBindings` eines erzeugten, nie gestarteten
    Containers), globale Discovery und Relays (im Testnetz aus), der Build der Python-Images aus ihren Dockerfiles
    (D422).
- **Entscheidungen:** D420–D425 neu, provisorisch — Annahme des Root, nachträglich zu bestätigen. D410–D419 bleiben für
  field-fixes-2 frei.
- **Review-Runden:**
  - **Runde 1, Nutzer-Review vor dem Merge (Chat, 2026-11-09, über den Root):** „Kein Profil dafür, wenn in der .env
    SYNCTHING_DEVICES= leer ist => kann er ja mit exit 0 exiten, ansonten startet er.“ und „Der hinweis war mein
    review, das kommt vor dem merge rein“. Befund: Schalter über das Profil `device-sync` statt über die Geräteliste.
    Umsetzung (D426, Commit 7e6a8c4 auf 1221129): beide Dienste ohne `profiles`; leere oder fehlende
    `SYNCTHING_DEVICES` → `initialize_syncthing.sh` und `start_syncthing.sh` enden direkt nach der Argumentprüfung mit
    Exit 0 und `OK disabled: SYNCTHING_DEVICES is empty` (keine Marker, keine `.stignore`-Prüfung, kein Passwort, kein
    Aufruf von `syncthing`); `syncthing-init` erhält dafür `SYNCTHING_DEVICES`; `syncthing` mit `restart: on-failure`;
    `COMPOSE_PROFILES` samt Sonderregel aus `template.env` und `tests/test_template_env.py` entfernt; README, spec §5.7,
    §1, §6, E23 und dieser Plan (§1, §3.2, §6, §8 A0, §9, §10, §12, §14) nachgezogen. Nicht leer: unverändert.
    - Rot (Tests zuerst, `test_syncthing_scripts.py`, `test_compose_contract.py`, `test_template_env.py`): 17 failed,
      89 passed; grün: 106 passed. Ganze Suite (7e6a8c4, `.venv` im `PATH`): 5514 passed, 17:37 min.
      `rename_to_english.py check` meldete danach 2 neue Wörter (`unset`, `anything`), klassifiziert in
      `english_words.toml`; dann 0 Befunde. `check-contracts` 0, `generate_locations.py --check` 0,
      `uv lock --offline --check` gültig, `git diff --check main...HEAD` sauber.
    - Docker-Prüfung (2026-11-09, Harness `.local/agents/scratch/device-sync/review.py` auf `acceptance.py`,
      Wegwerfklon von 7e6a8c4, Projekt `upbdsaccept<hex>`, internes Netz, Ports zurückgesetzt; Lauf 2
      `review-run2.txt`): **20 von 20 grün, 4 min**, danach nichts des Laufs übrig. (a) leere und fehlende Liste,
      `docker compose up -d` des ganzen Projekts Exit 0: `syncthing` Exit 0 mit genau einer Zeile `OK disabled`, nach
      30 s weiter `exited`, `RestartCount` 0, auch nach einem zweiten `up -d`; `syncthing-init` Exit 0 mit
      `OK disabled`; `validate-env` und `initialize-storage` Exit 0, `sync`, `encode-videos`, `calendar-sync` laufen
      (mit `sleep infinity` aus dem Offline-Image, D422); keine Marker in `data/`, Volume `syncthing` leer. (b) mit B in
      der Liste: Marker angelegt, pausierter Start, Abgleich, Freigabe, Richtlinie `on-failure`, Datei kommt bei B an;
      KILL von `syncthing serve` und `operations restart` → Docker startet neu (RestartCount 0→1→2), erneut pausiert
      und freigegeben; Start mit eigener ID (Exit 4) → wiederholte Neustarts; danach Liste geleert, `up -d`: Exit 0,
      bleibt beendet, `config.xml` (ohne GUI-Abschnitt) unverändert, neue Datei erreicht B nicht. Beobachtung:
      `docker stop` der laufenden Instanz endet mit Exit 0; ein Neustart des Daemons startet sie unter `on-failure`
      also nicht neu (D426 (3) (a), Docker-Doku). Lauf 1 (`review-run1-harness-fail.txt`) 19/20: Harnessfehler, der
      zweite `up -d` startet denselben Container und die Logs zählten den ersten Lauf mit; Prüfung auf `--since`
      umgestellt.
    - Offen für den Nutzer: D426 (3) (a), keine automatische Rückkehr nach Host- oder Daemon-Neustart (Optionen in
      D426); Marker-Teil von (2) ist eine Annahme des Umsetzers.
  - **Runde 2, Nutzerentscheidung zu D426 (3) (a) (Chat, 2026-11-09, über den Root; Wahl unter drei Optionen):**
    „Leerlauf statt Exit (Recommended)“. Befund aus Runde 1: Unter `restart: on-failure` kommt `syncthing` nach einem
    Neustart des Hosts oder des Docker-Daemons nicht zurück. Vorher `main` (74a789d, field-fixes-4) integriert:
    d4fae2a `chore(device-sync): integrate main`, ohne Konflikte; `docs/decisions.md` (D460, D461 von `main`) in
    numerischer Reihenfolge, `generate_locations.py --check` 0. Umsetzung (D426 (3) neu gefasst, Commit 0950255):
    `syncthing` mit `restart: unless-stopped` wie die übrigen dauerhaften Dienste; bei leerer oder fehlender Liste
    schreibt `start_syncthing.sh` die Zeile `OK disabled: SYNCTHING_DEVICES is empty` und wartet danach im Leerlauf
    (`sleep` in einer Schleife, keine Schlüssel, keine `config.xml`, kein Syncthing-Prozess); TERM oder INT beenden ihn
    sofort mit Exit 0 und beenden auch das wartende `sleep`. `syncthing-init` unverändert: One-shot, `restart: "no"`,
    Exit 0 ohne Marker. Folge neu in D426 (3) (b): Die Hostports bleiben im Leerlauf belegt. README, spec §5.7 und E23,
    `template.env`, dieser Plan (Status, §1, §3.2, §6 Neustart-Vertrag, DS4, DS6, §14) nachgezogen. D432 (vpn-spec)
    nennt `COMPOSE_PROFILES` weiter als bisherige Ausnahme; der Querverweis steht schon in D426 (4), D432 bleibt
    unverändert.
    - Rot (Tests zuerst, `test_syncthing_scripts.py`, `test_compose_contract.py`, `test_template_env.py`): 3 failed,
      103 passed (Leerlauf-Test für leere und fehlende Liste, Richtlinie `unless-stopped`); grün: 106 passed. Ganze
      Suite (0950255, `.venv` im `PATH`): 5522 passed, 17:39 min. `rename_to_english.py check` meldete 2 neue Wörter
      (`pgid`, `killpg`), klassifiziert in `english_words.toml`; dann 0 Befunde. `check-contracts` 0,
      `generate_locations.py --check` 0, `uv lock --offline --check` gültig, `git diff --check main...HEAD` sauber,
      `shellcheck` des Skripts sauber.
    - Docker-Prüfung (2026-11-09, Harness `.local/agents/scratch/device-sync/review2.py` auf `acceptance.py`,
      Wegwerfklon von 0950255 unter `/tmp`, Projekt `upbdsaccept<hex>`, Wegwerf-Tags, internes Netz, Ports
      zurückgesetzt; Lauf 2 `review2-run2.txt`): **26 von 26 grün, 4,3 min**, danach kein Container, Volume, Netz oder
      Image des Laufs übrig. (a) leere und fehlende Liste, `docker compose up -d` des ganzen Projekts Exit 0:
      `syncthing` nach 30 s `running`, genau eine Zeile `OK disabled`, Prozesse nur `docker-init`, `sh` und `sleep`,
      `RestartCount` 0, Richtlinie `unless-stopped`; `syncthing-init` Exit 0 mit `OK disabled`, Richtlinie `no`;
      `validate-env`, `initialize-storage` Exit 0, `sync`, `encode-videos`, `calendar-sync` laufen; keine Marker,
      Volume `syncthing` leer; zweites `up -d` lässt denselben Container laufen; `docker restart` (0,6 s) → wieder im
      Leerlauf mit einer neuen Zeile; KILL des Skripts → Docker startet neu (`RestartCount` 0→1), wieder im Leerlauf
      (Ersatz für einen Daemon-Neustart, der im Devcontainer nicht geprüft werden kann); `docker stop` 0,1–0,2 s,
      Exit 0, bleibt beendet. (b) mit B in der Liste: Marker, pausierter Start, Abgleich, Freigabe, Richtlinie
      `unless-stopped`, Datei kommt bei B an; KILL von `syncthing serve` → Neustart (0→1), erneut freigegeben, neue Datei
      kommt an; Liste geleert, `up -d`: Leerlauf, `config.xml` (ohne GUI-Abschnitt) unverändert, neue Datei erreicht B
      nicht, `docker stop` 0,2 s mit Exit 0. Lauf 1 (`review2-run1-harness-fail.txt`) 24/26: Harnessfehler, der
      KILL traf `docker-init` (PID 1, im Container gegen KILL geschützt) statt der Shell; Auswahl korrigiert.
    - Nicht durch die Prüfung belegt: ein echter Neustart des Docker-Daemons oder Hosts (Docker-outside-of-Docker);
      belegt sind Richtlinie `unless-stopped` und die Rückkehr in den Leerlauf bei jedem Start.
    - Offen für den Nutzer: Marker-Teil von D426 (2) bleibt eine Annahme des Umsetzers.
  - **Runde 3, Codex-Code-Review (2026-11-09, über den Root; Urteil freigabefähig):** ein Befund.
    - **DS-R1 [low]:** `services/syncthing/compose.yaml` (Dienst `syncthing`) und `start_syncthing.sh` (Zweig
      `idle`): Im Leerlauf läuft keine GUI, der vom Basisimage geerbte Healthcheck (B2) fragt aber weiter
      `127.0.0.1:8384/rest/noauth/health` ab; der Container wird `unhealthy`, obwohl er wie vorgesehen läuft.
      **Behoben** (Commit 97ad308 auf 18650fc, `main` 4de6fcb integriert): Das Dockerfile setzt `HEALTHCHECK` mit
      Intervall und Timeout des Basisimages und dem Befehl `[ -z "${SYNCTHING_DEVICES:-}" ] || <Prüfung des
      Basisimages>`. Das ist dieselbe Bedingung, mit der `start_syncthing.sh` in den Leerlauf geht; Skript und Compose
      bleiben unverändert. Ort Dockerfile statt Compose, weil der Leerlauf zum Image gehört (Skill `container-style`:
      allgemein gültiger Healthcheck im Dockerfile). §3.2 nachgezogen; spec und README beschreiben den Healthcheck von
      `syncthing` nicht.
    - Rot (Test zuerst, `test_syncthing_scripts.py`, neuer Test führt den `HEALTHCHECK` des Dockerfiles mit `sh` und
      einem `curl`-Ersatz aus: leere und fehlende Liste gesund ohne Abfrage, mit Liste Abfrage wie im Basisimage, Fehler
      → ungesund): 4 failed; grün: 4 passed. `test_build_contract.py` erwartet die Instruktion `HEALTHCHECK`.
      `test_syncthing_scripts.py`, `test_compose_contract.py`, `test_build_contract.py`: 99 passed.
      `check_dockerfile_style.sh` (Skill `container-style`) ok. `rename_to_english.py check` meldete 4 neue Wörter
      (`healthcheck`, `curl`, `healthy`, `polled`), klassifiziert in `english_words.toml`; dann 0 Befunde.
      `check-contracts` 0, `generate_locations.py --check` 0, `git diff --check main...HEAD` sauber. Ganze Suite
      (Baum dieses Doku-Commits, `.venv` im `PATH`): 5535 passed, 17:31 min.
    - Docker-Prüfung (2026-11-09, Harness `.local/agents/scratch/device-sync/review3.py` auf `acceptance.py`,
      Wegwerfklon von 97ad308 unter `/tmp`, Projekt `upbdsaccept7467efd3`, Wegwerf-Tags, internes Netz, Ports
      zurückgesetzt; `review3-run1.txt`): **6 von 6 grün, 3,6 min**, danach kein Container, Volume, Netz oder Image des
      Laufs übrig. H0 Image: `CMD-SHELL` mit `${SYNCTHING_DEVICES:-}` unverändert (keine Ersetzung beim Build),
      Intervall 60 s, Timeout 10 s. H1 leere und fehlende Liste: Leerlauf mit genau einer Zeile `OK disabled`, nach
      61 s `healthy`, Prüfung Exit 0, `FailingStreak` 0. H2 Liste mit einem Gerät: freigegeben, 57 s danach `healthy`,
      Ausgabe der Prüfung `OK` (GUI geantwortet).
  - **Runde 4, Codex-Code-Review (2026-11-09, über den Root; auf 1f8e80e nach Integration von `main` 27eef92):**
    DS-R1 geschlossen, keine neuen Befunde, freigabefähig.
