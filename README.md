# panda-sync

Spiegelt PANDA, PAUL und die Fristen-Seite der Uni-Webseite einseitig in eine lokale Ablage.
Verbindlich sind [docs/spec.md](docs/spec.md) und [docs/request-policy.md](docs/request-policy.md).

Stand AP A (Gerüst): Netzwerkgrenze, Secret- und Log-Vertrag, Ablage-Bausteine und Container
sind fertig. Die Quellen-Adapter sind noch leer; jeder Lauf meldet seine Bereiche als
unvollständig (`nicht_umgesetzt`, Exit 1) und sendet keinen Request.

## Start

```sh
scripts/deploy/prepare_host_dirs.sh .     # data/ abgaben/ logs/ state/ config/ als eigener Nutzer
export SYNC_UID="$(id -u)" SYNC_GID="$(id -g)"
export UNI_ZUGANG_DATEI=/pfad/außerhalb/des/repos/uni_zugang
docker compose build
docker compose run --rm sync --help
docker compose run --rm sync [--quelle panda|paul|uni-web] [--dry-run]
```

Der Container läuft mit schreibgeschütztem Dateisystem, ohne Capabilities und ohne
Healthcheck (One-shot-Job). Den Zeitplan (sonntags) regelt AP G.

### Nutzer und Rechte (UID/GID)

- Der Prozess im Container läuft als `SYNC_UID:SYNC_GID`, Standard `1000:1000` (Image-Nutzer
  `panda`). Die Werte gelten nur für den Container; im Image ist nichts an den Host gebunden.
- `prepare_host_dirs.sh` legt `data/ abgaben/ logs/ state/ config/` als **aufrufender Nutzer**
  mit Modus `0750` an. Darum müssen `SYNC_UID` und `SYNC_GID` genau diesem Nutzer entsprechen:
  `export SYNC_UID="$(id -u)" SYNC_GID="$(id -g)"` in derselben Shell, oder dauerhaft in einer
  `.env` neben `compose.yaml` (nicht versioniert, ohne Secrets).
- Ist der Host-Nutzer nicht `1000:1000` und fehlt der Export, kann der Container nicht in die
  Verzeichnisse schreiben. Der Lauf endet dann mit Exit 4 und
  `fehler=verzeichnis_nicht_beschreibbar` (bzw. `verzeichnis_nicht_lesbar` für `config/`),
  `schritt=pruefe_<verzeichnis>` auf stderr.
- Die Bind-Mounts sind mit `create_host_path: false` deklariert: Fehlt ein Verzeichnis, startet
  Compose den Container nicht (`bind source path does not exist`), statt es als root anzulegen.
  Außerhalb von Compose meldet `panda-sync` ein fehlendes Verzeichnis mit Exit 4 und
  `fehler=verzeichnis_fehlt`.
- Die Secret-Datei muss für `SYNC_UID` lesbar sein.

## Secret-Datei

Ein IMT-Account für PANDA und PAUL, als Docker-Secret `uni_zugang` aus einer Datei außerhalb
des Repos (nie als Umgebungsvariable). UTF-8, für den Container-Nutzer lesbar:

```
benutzer=<IMT-NUTZERNAME>
passwort=<PASSWORT>
```

Ohne `UNI_ZUGANG_DATEI` bindet Compose `/dev/null` ein. Ein leeres oder ungültiges Secret
beendet einen Lauf, der PANDA oder PAUL braucht, mit Exit 4 (`zugang_fehlt`), bevor ein Request
rausgeht. Lokal ohne Container: `PANDA_ZUGANG_DATEI=<datei> PANDA_ROOT=<wurzel> uv run panda-sync`.

## Verzeichnisse

| Pfad | Inhalt | Zugriff |
|---|---|---|
| `data/` | gespiegelte Kurse und Termine (spec.md §4) | Sync schreibt |
| `abgaben/` | leere Abgabeordner je Assignment; Inhalt gehört dem Nutzer | Sync legt nur an |
| `logs/` | ein JSON-Lines-Log je Lauf, nur Felder der Positivliste | Sync schreibt |
| `state/` | `state.json`: Dateien, Abrufe, Health, letzte Läufe | Sync schreibt |
| `config/` | `fristen-regeln.yaml`, `kurse.yaml` (ab AP D, G) | nur lesend |

## Exit-Codes

| Code | Bedeutung |
|---|---|
| 0 | alle Bereiche vollständig |
| 1 | Fehler oder ein Bereich unvollständig (auch Abbruch nach Login-Fehlschlag oder abgelaufenem Passwort) |
| 2 | vollständig, aber Löschungen zurückgestellt (Health-Check H2/H3) |
| 4 | ungültiger Aufruf, fehlendes Secret oder Verzeichnisse nicht vorbereitet (Ergänzung zu spec.md §6, Plan AP A A-2) |

## Entwicklung

```sh
uv sync                 # Python 3.14, httpx; pytest in der Gruppe dev
uv run pytest -q        # offline; Tests erreichen nur 127.0.0.1
git config core.hooksPath .githooks
```

## Videos

Die Medienverarbeitung lädt erst alle Quellen und kodiert anschließend nacheinander.
Videos werden als normales MP4 mit `faststart` gespeichert: H.264, CRF 27,
Preset `veryslow`, maximal 1280×720 ohne Hochskalieren und mit erhaltenem Seitenverhältnis.
Audio wird nur kopiert, wenn alle ausgegebenen Tonspuren nachweislich AAC sind;
sonst werden sie in AAC mit 128 kbit/s umgewandelt.
YouTube verwendet ausschließlich die gepinnte yt-dlp-Version ohne JS-Runtime,
Konto oder Cookies und sendet jeden Request durch die Request-Policy.

Quellvideos bleiben bis zur erfolgreichen Kodierung unter `state/teile/`.
Die Ausgabe entsteht ausschließlich im Arbeitsspeicher (memfd), wird geprüft und
erst dann atomar gespeichert. `PANDA_VIDEO_MAX_MIB` begrenzt eine Ausgabe
(Standard 2048 MiB); der Container braucht diese RAM-Menge plus Reserve.
Zusätzlich werden die Quelle, eine temporäre Zieldatei und gegebenenfalls die alte
Datei auf der Platte benötigt. Lange Vorlesungen können mehrere Minuten
Kodierzeit brauchen; bei einem Abbruch bleibt die alte Datei erhalten.
