# Plan AP A: Gerüst

Betriebsnachtrag D57: Host-Setup und alte F-Einstiege sind durch [Compose-only](Compose-only.md) ersetzt; folgende ursprüngliche Planung bleibt historisch.

Status: Entwurf 2026-10-27, überarbeitet nach Planreview 1 (4 Majors) · Grundlage: [spec.md](../spec.md),
[request-policy.md](../request-policy.md) (Sicherheitsvertrag), [notes-from-spec.md](notes-from-spec.md)
§2, §4, §5, [decisions.md](../decisions.md) · Stil: Skills `container-style`, `structure-project-automation`.

## 1. Ziel und Abgrenzung

**Ziel:** ein getestetes Gerüst für B–E: Paket mit CLI, Netzwerkgrenze (Request-Policy,
Standard Ablehnen), Secret- und Log-Vertrag, Ablage-Bausteine, Container; offline gegen einen
lokalen HTTP-Server.

**Nicht in A** (nur Schnittstellen): HTML-, AJAX-, ICS-Parser und Login-Abläufe (B, C, D, F);
die Rollen-, A1- und Präferenzabfrage selbst (B; A wertet nur die gelieferten Fakten aus);
Downloads, Wiederaufnahme, `ffmpeg`, `yt-dlp` und ihre Installation im Image (E);
Health-Check H1–H4, Lösch- und Aufbewahrungsentscheidung (G); Zeitplan sonntags (G);
Konfigurationsdateien `config/*.yaml` und ihr Parser (D, G).

**Spätere Abnahmen, die A nur vorbereitet:** Garantie 4 Einweg (Wiederherstellung, T-16) → E;
Garantie 5 kein Datenverlust (T-18, S4) → G; Garantie 6 Pfade → A (T-14 Teil A) und B (T-06);
Termin-Identität spec.md §4.2 (T-09, T-12) → C bzw. D.

**Annahmen** (im Review bestätigen):
- A-1 Python 3.14, als einzige Laufzeitabhängigkeit `httpx`, Lockfile mit `uv` (§2.1).
- A-2 Exit-Codes `0/1/2` nach spec.md §6. **Ergänzung zum Betriebsvertrag** (steht nicht in
  spec.md §6): ungültiger Aufruf oder fehlendes Secret → `4` (Hausstandard), denn `argparse`s `2`
  hieße „zurückgestellt“. Interner Fehler → `1`. README dokumentiert `4`; den Nachtrag in
  spec.md §6 bzw. `decisions.md` trägt der Orchestrator nach Freigabe ein.
- A-3 Ein Secret `uni_credentials` für PANDA und PAUL (ein IMT-Account): UTF-8, Zeilen `benutzer=…`, `passwort=…`.
- A-4 N-18 (höchstens ein Login-Versuch je Lauf) gilt konservativ auch für PAUL A3.
- A-5 Ein leerer Adapter meldet seinen Bereich als unvollständig (`not_implemented`, Exit 1).
- A-6 Kanonische Links (spec.md §7.1) und P6-Sperrbedingung (Policy §3.2) gehören zu A (Sicherheitsvertrag).
- A-7 „Pre-Commit“ meint `.githooks/pre-commit`; ein `pre-commit`-Framework wird nicht eingeführt.

## 2. Dateien und Struktur

```
pyproject.toml  uv.lock  .python-version  .dockerignore  Dockerfile  compose.yaml  README.md
scripts/deploy/prepare_host_dirs.sh   Host-Verzeichnisse mit passender UID anlegen
src/panda_sync/
  cli.py          argparse, Quellenauswahl, Exit-Code, oberster Fehlerfang
  run.py         Lauf-ID, Bereiche (vollständig | unvollständig | zurückgestellt) → Exit-Code
  quellen/        base.py (Protokoll Quelle), panda.py, paul.py, uni_web.py (leer)
  netz/
    rules.py     Policy als Daten: Regeltabelle P1–Y3, P11-Funktionen, Verbotsliste
    policy.py     prüfe(request, kontext) → Erlaubt(rule) | Abgelehnt(rule|None, fehler)
    context.py    Laufzustand: Fakten, Herkunft von URLs, Login-Zähler, Abbruch
    client.py     PolicyClient: prüfen → senden → loggen; Redirect-Schritt; Cookies je Host
    transport.py  einzige Stelle mit httpx; nimmt nur GepruefterRequest
    subprocesses.py  Schnittstellen ffmpeg (ohne Netz) und yt-dlp (Request-Handler)
  geheim/         credentials.py (Secret-Datei, maskiertes repr), register.py (Secrets und Kodierungen finden)
  ausgabe/        log.py (JSON Lines, Positivliste), errors.py (Katalog, ort), links.py (spec.md §7.1)
  ablage/
    paths.py      Bereinigung, ID-Suffix, NN, 120 Byte, Kollision (Notizen §2)
    storage.py     einziger Schreibweg: data/ atomar, submissions/ nur anlegen, Index nach ID
    state.py      State-Schema (Notizen §4) und atomares Schreiben
tests/            conftest.py (Netzsperre, lokaler Server), je Modul ein Ordner, fixtures/ (D29)
```

**Begründung:** Je Verantwortung ein Modul. Nur `net/transport.py` hat Netzzugriff, also gilt
„nichts ohne Prüfung“ strukturell. Der Architekturtest verbietet außerhalb davon nur
Netzzugriff: `httpx.Client`, `AsyncClient`, `HTTPTransport`, `httpx.get/post/stream`,
`socket`, `urllib.request`, `http.client`. Ein Import von `httpx.Request` als Typ ist erlaubt.
Regeln als Daten erlauben den Abgleich mit request-policy.md Zeile für Zeile.

### 2.1 Versionen

| Was | Version | Grund |
|---|---|---|
| Python | `3.14` (`.python-version`, `requires-python = "==3.14.*"`, Image `python:3.14-slim-trixie@sha256:…`) | ein Jahr ausgereift, Support bis 2030; 3.15 ist zu neu für `yt-dlp` und Wheels in E. Test und Image nutzen dieselbe Linie |
| `httpx` | `==0.28.1` | baut `httpx.Request` ohne Senden (Prüfung am fertigen Request), Transport direkt nutzbar ohne Client, also ohne Cookie-Jar, Redirects, Retries und Proxy aus Env |
| `pytest` | `==9.1.1` (Gruppe `dev`) | Testlauf; der lokale Server kommt aus der Stdlib (`http.server`) |
| `uv` | `0.13.6` (Image `ghcr.io/astral-sh/uv:0.13.6@sha256:…`, nur Build) | Lockfile mit Hashes, `uv sync --frozen` |
| Build-Backend | `uv_build>=0.13.6,<0.14` in `[build-system]` | baut das Paket aus `src/` ohne weitere Werkzeuge |

Sonst nichts. Digests per `docker buildx imagetools inspect <tag>` als sichtbares `ARG` eintragen.

### 2.2 Kernschnittstellen

- **Regel** (frozen dataclass): `id`, `host` (exakt oder `*.domain`), `method`, `pfad` (exakt
  oder Muster), `query`/`body` (Schema `{name: Typ, pflicht}`; `INT`, `HEX40`, `LEER`,
  `Aufzaehlung`, `Fest`), `json` (P11, Y2), `range`, `bedingungen`, `gesperrt` (z. B. `"D42"`),
  `endziel` (P2: `/my/`), `beleg` (Policy-Abschnitt, auch als Kommentar je Zeile).
- **Bedingung** (Enum, ausgewertet gegen `Kontext`): `NUR_REDIRECT_VON(ids)` (P1 `testsession`,
  P10, C1), `ROLLE_STUDIEREND` (P4–P7, P12; Kurs nach der Kursbindung unten), `VOR_ROLLE_ERLAUBT`
  (P11 `get_state`/`check_updates`, P13 einmal je Kurs), `A1_ERFUELLT` (P5 `assign`),
  `PRAEFERENZ_OK` (P6), `HERKUNFT(regeln)` (P7, V1–V3, C7, Y1-Start), `YTDLP_AUFRUF` (Y1–Y3),
  `HOECHSTENS_EINMAL` (P2, A3), `PAUL_SITZUNG` (erstes `ARGUMENTS`-Element = eigene Session-Nummer).
- **Herkunft** (frozen): `rule` (Antwort, in der der Link stand), `kurs`, `aufruf` (yt-dlp),
  `video` (YouTube-ID), je optional. `merke_link(url, herkunft)` speichert die normalisierte URL;
  eine URL aus zwei Kursen hat zwei Einträge.
- **Kursbindung:** Kursgebundene Requests (P4–P7, P12, P13, V1–V3) tragen `kurs=k` im
  `senden`-Aufruf. P4 und P13 prüfen `id == k`, P5 und P6 `ordne_cm_zu(id) == k` (Forum-cmid; ohne Zuordnung abgelehnt). P7 und V1–V3 haben
  keine Kurs-ID in der URL; sie sind nur erlaubt, wenn ein Herkunftseintrag `(url, kurs=k)`
  existiert **und** `rolle(k) == studierend`. Ein Link ohne Kurs ist für P7 nie abrufbar.
- **yt-dlp-Aufruf:** `kontext.starte_ytdlp(start_url, kurs) → Aufruf(id, video)` nur, wenn
  `start_url` als PANDA-Link mit Herkunft im Kurs `kurs` (Rolle studierend) gemerkt ist; `video`
  ist die ID aus der Start-URL (Embed → `watch?v=`). Y1–Y3 sind nur innerhalb eines offenen
  Aufrufs erlaubt. Y3 verlangt einen Herkunftseintrag mit `aufruf == aktueller Aufruf` und
  `video == Aufruf.video`; der Handler (E) merkt Medien-URLs nur aus Antworten zu diesem Video.
  `beende_ytdlp(aufruf)` macht alle Einträge des Aufrufs ungültig.
- **Kontext**: `setze_rolle(kurs, studierend|lehrend|unklar)`, `setze_a1(cmid)`,
  `setze_praeferenzen(useexperimentalui, displaymode)` (wertet Policy §3.2 aus),
  `merke_link`, `ordne_cm_zu(cmid, kurs)`, `setze_paul_sitzung(nr)`, `starte_ytdlp`/`beende_ytdlp`,
  `abbrechen(fehlercode)`: Danach wird **jeder** Request jeder Quelle abgelehnt
  (`run_halted`); Exit 1 (D35, N-18).
- **PolicyClient**: `senden(methode, url, *, query, form|json|content, range=None, kurs=None,
  ursprung=None, timeout=None) → Antwort`. Cookies hält er nur im Speicher, je exaktem Host; an
  Y-Hosts gehen nie Cookies.
- **Weiterleitungen:** `redirect(antwort)` (§1.6: 301/302/303 → GET ohne Body, 307/308 nur, wenn
  die Regel es erlaubt; höchstens 5 Sprünge) und `ziel(url, art="refresh"|"js", von=antwort)` für
  PAUL-`refresh` und JS-Weiterleitungen geben genau eines dieser Ergebnisse zurück:
  `Antwort` (Ziel erlaubt und gesendet); `KetteBeendet(rule)` (Ziel ist das in der Regel
  genannte Endziel, z. B. `/my/` bei P2; kein Fehler, Bereich nicht unvollständig);
  `ZielNurGelesen(url)` (P5 `url`: externes Ziel nur als Datum, nicht abgerufen);
  `ZielAbgelehnt(fehler)` (z. B. `redirect_destination_rejected`, `redirect_limit`). Nur `Antwort`
  erreicht den Transport.
- **Antwort** (Kontextmanager): `status`, `kopf` (nur lesend; `Set-Cookie` hat der Client schon
  übernommen und entfernt), `inhalt(max_bytes)` für kleine Seiten, `strom(chunk=64 KiB)` für
  Downloads. `close()` beim Verlassen von `with` gibt die Verbindung frei. Timeouts: Standard
  connect 10 s, read 60 s, write 60 s, pool 10 s, je Aufruf überschreibbar. Ein Timeout oder
  Netzfehler wird zu `NetzFehler(art)` ohne URL und ohne Originaltext.
- **Prüfung am fertigen Request:** Geprüft werden URL und Body des gebauten `httpx.Request`,
  nicht die Eingaben. Nur `policy.py` erzeugt `GepruefterRequest`; nur ihn nimmt `transport` an.
- **Quelle** (Protocol): `name`, `braucht_zugang: bool`, `synchronisiere(umgebung) → list[Bereich]`.
  `umgebung` enthält Client, Kontext, Ablage, Log, `dry_run` und optional den Zugang.
- **Unterprozesse**: `FfmpegAufruf` erzwingt `-protocol_whitelist file` und lokale Pfade;
  `YtDlpHandler` (Protocol) leitet jeden Request an `PolicyClient`. Andere Programme und Secrets
  als Argument werden abgelehnt. A startet nichts.

### 2.3 Secrets, Log, State

- `zugang.lade(/run/secrets/uni_credentials)` nur, wenn eine gewählte Quelle `braucht_zugang`; leer
  (Default `/dev/null`) → Exit 4, `credentials_missing`, vor jedem Request. Zugang, Cookies, `sesskey`,
  Tokens, PAUL-Session (spec.md §2.3) kommen beim Empfang ins `SecretRegister`.
- **Log:** `log.ereignis(**felder)` nimmt nur typisierte Felder aus Notizen §4 an (`host` aus
  der Policy, `ids` int, `error` aus dem Katalog, `location` = `modul:funktion`; kein Freitext).
  Unbekanntes Feld: im Test Fehler, im Betrieb verworfen plus `log_field_inadmissible`. Zweite
  Linie: Das Register prüft jede Zeile (roh, URL, Base64, Hex, HTML); Treffer → Zeile wird
  `error=secret_filtered`. Ziel `logs/<UTC-Zeitstempel>.log`, kompakt auch auf stderr;
  stdout bleibt leer außer bei `--help`.
- **Fehlerkanäle:** `cli.main` loggt Ausnahmen nur als Klasse und `location`, nie `str(exc)`; dazu
  `sys.`/`threading.excepthook` und `warnings.showwarning` → nur Kategorie ins Log.
- **Bibliothekslogging:** `logging.lastResort = None` reicht nicht, vorhandene Handler schreiben
  weiter. `log.zaehme_bibliotheken()` (beim Start und nach jedem Fremdimport, in E nach `yt_dlp`)
  entfernt die Handler aller Logger aus `logging.root.manager.loggerDict` und von Root, setzt
  `propagate=True` und hängt an Root einen Handler, der Nachricht und Argumente verwirft und nur
  `error=library_log`, `location=<Loggername>`, `level` loggt. Unterprozesse (E): stdout/stderr
  immer abgefangen, nie weitergereicht, nur Exit-Code und Dauer geloggt; `yt-dlp` bekommt per
  `logger=` denselben verwerfenden Adapter.
- **Prüfung vor jedem persistierenden Schreiben:** Alles, was auf die Platte geht, läuft durch
  `ablage` bzw. `state` und wird **vor** dem ersten Byte geprüft, also auch vor der temporären
  Datei: (1) jeder Pfadbestandteil (Ordner-, Datei- und Temp-Namen, auch bei `platziere` und
  `abgabeordner`); Temp-Namen sind `.tmp-<8 Hex zufällig>`; (2) Text- und JSON-Inhalt;
  (3) Byte-Ströme (`schreibe_strom`) je Chunk mit Überlappung von (längstes Secret − 1) Bytes.
  Ein Treffer bricht vor bzw. während des Schreibens ab, löscht die Temp-Datei, schreibt nichts
  an den Zielort und meldet `error=secret_in_output` (Bereich unvollständig).
- **State:** Dataclasses nach Notizen §4, JSON, über denselben Schreibweg. A schreibt selbst
  nur `laeufe` (Zeit, Exit-Code).

### 2.4 Ablage

- `pfade.segment(name, praefix, id)` → `<bereinigt>__<praefix><id>`, höchstens 120 Byte, das
  Suffix bleibt immer erhalten. `nn(i)`, `kollision(name, quellpfad)` → `~<8 Hex>`.
- `ablage.finde(id_suffix, unter)` sucht Ordner über das Suffix, nie über den Namen.
  `ablage.platziere(ziel, id_suffix)` verschiebt einen vorhandenen Ordner innerhalb von `data/`
  (`os.rename`, gleiches Dateisystem) oder legt ihn neu an.
- `ablage.schreibe(pfad, bytes)` und `ablage.schreibe_strom(pfad, chunks)`: Secret-Prüfung
  (§2.3), Temp-Datei im Zielordner, `fsync`, `os.replace`; nur unter `data/` und `state/`.
  `ablage.loesche(pfad)`: nur unter `data/`, folgt keinen Symlinks; die Entscheidung trifft G.
- `ablage.abgabeordner(semester, kurs, cmid)`: legt `submissions/<sem>/<kurz>__<kurs>/<akt>__m<cmid>/`
  nur an, wenn in `submissions/` kein Ordner `__m<cmid>` unter einem Ordner `__<kurs>` existiert.
  Jede andere Operation unter `submissions/` wirft `AbgabenGeschuetzt`. Symlinks in den Wurzeln werden
  abgelehnt. `--dry-run` sammelt die geplanten Operationen, statt sie auszuführen.

### 2.5 Container

- **Dockerfile** (`# syntax=docker/dockerfile:1`, `set -eux;`-Stil, keine `&&`), nach der
  uv-Docker-Anleitung. Stage `uv` liefert nur das Binär; alle anderen bauen auf demselben
  `PYTHON_IMAGE` auf (Venv-Skripte zeigen absolut auf `/usr/local/bin/python3.14`).
  - `dependencies`: `ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_PYTHON_DOWNLOADS=never
    UV_PYTHON=/usr/local/bin/python3 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy`; WORKDIR `/app`.
    `RUN --mount=from=uv,source=/uv,target=/usr/local/bin/uv`, `--mount=type=cache,target=/root/.cache/uv`,
    Bind-Mounts für `pyproject.toml` und `uv.lock`: `uv sync --frozen --no-dev --no-install-project`
    (eigene Schicht, ändert sich nur mit dem Lockfile).
  - `builder` (FROM `dependencies`): `COPY pyproject.toml uv.lock README.md /app/` und
    `COPY src/ /app/src/`, dann mit denselben uv- und Cache-Mounts
    `uv sync --frozen --no-dev --no-editable` (Paket als Wheel in `/opt/venv`, Quellen bleiben hier).
  - `runtime`: `COPY --from=builder /opt/venv /opt/venv`; Nutzer `panda`, UID/GID 1000 (`sync`
    gibt es in Debian schon); `ENV PATH=/opt/venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1
    PYTHONUNBUFFERED=1 PANDA_ROOT=/srv/panda`; `USER panda`; `ENTRYPOINT ["/opt/venv/bin/panda-sync"]`
    (absolut; nicht `sync` = `/bin/sync`), `CMD []`. Kein Healthcheck (One-shot-Job).
- **compose.yaml**: Service `sync` mit `build` (context `.`, target `runtime`),
  `image: panda-sync:local`, `pull_policy: never` (nur lokal gebaut), `init: true` (Signale), `restart: "no"`,
  `user: "${SYNC_UID:-1000}:${SYNC_GID:-1000}"`, `read_only: true`, `tmpfs: /tmp`,
  `cap_drop: [ALL]`, `security_opt: [no-new-privileges:true]`. Bind-Mounts (Intent, spec.md §6):
  `./data`, `./abgaben`, `./logs`, `./state` → `/srv/panda/…`, `./config` `read_only`. Secret `uni_credentials: file:
  ${UNI_ZUGANG_DATEI:-/dev/null}`: ohne Default scheitert `run --help` („bind source path does not
  exist“, geprüft 2026-10-27, Compose v5.6.1); `/dev/null` ergibt ein leeres Secret → Exit 4.
  Kommentar `# Zeitplan sonntags: AP G (Scheduler-Dienst oder Host-Timer)`.
- `scripts/deploy/prepare_host_dirs.sh ZIEL` (Pflicht: Compose-Projektverzeichnis) legt `data
  abgaben logs state config` als aufrufender Nutzer an (`install -d -m 0750`). Exit 0; 4 ohne
  Argument oder wenn ZIEL kein Verzeichnis ist; 5, wenn das Anlegen scheitert. ShellCheck, `bash -n`, 0755.
- `.dockerignore`: alles außer `pyproject.toml`, `uv.lock`, `README.md`, `src/`. `.gitignore`: `/data/ /abgaben/ /logs/ /state/`.

## 3. Schritte (Test zuerst; je Schritt ein Conventional Commit im Worktree)

Vorher: `git config core.hooksPath` liefert `.githooks`; Worktree auf Branch `ap-a-geruest`.

| # | Schritt (zuerst Test rot, dann Code) | Prüfung → erwartet |
|---|---|---|
| 1 | Projekt: `pyproject.toml`, `uv lock`, Paket- und Testskelett, `conftest.py` mit Netzsperre (`socket.connect` nur zu 127.0.0.1) und Smoke-Test | `uv run pytest -q` → `1 passed`; `uv run python -c "import panda_sync"` → Exit 0 |
| 2 | `ausgabe/` und `secret/register.py`: Positivliste, Fehlerkatalog, Kodierungsvarianten | `uv run pytest tests/output tests/secret -q` → grün; Test „unbekanntes Feld“ und „Base64-Secret“ zuerst rot gesehen |
| 3 | `net/rules.py` und `policy.py`: allgemeine Regeln §1.1–§1.11 und die Tabelle; Doku-Abgleich (IDs aus `request-policy.md` per Regex `^\| ([PVACWY]\d+) \|` = IDs im Code) | `uv run pytest tests/net/test_policy*.py -q` → grün; Meta-Test: jede ID hat einen Fall „erlaubt“ und einen „abgelehnt“, außer gesperrten (P12, C6) |
| 4 | `context.py`: Bedingungen aus §2.2, P6-Sperrbedingung (T-04), Abbruch | `uv run pytest tests/net/test_context.py -q` → grün |
| 5 | `transport.py`, `client.py`, `Antwort`, Weiterleitungsergebnisse; Testserver (`ThreadingHTTPServer` auf 127.0.0.1, zeichnet jeden Request auf; Test-Transport biegt `https://<host>` auf den Server um und lässt `Host` stehen) | `uv run pytest tests/net/test_client.py tests/net/test_transitions.py -q` → grün; jeder Abgelehnt-Fall aus §4 mit Transportdelta 0 und Logzeile mit `rule` und `fehler`; Timeout → `NetzFehler` ohne URL; nach `with` ist die Verbindung geschlossen |
| 6 | `subprocesses.py`: Protokolle und Startsperre | Test: `ffmpeg` ohne `-protocol_whitelist file` und mit URL-Eingabe → abgelehnt; `curl` → abgelehnt |
| 7 | `ablage/`: Pfade, Index, Verschieben, atomares Schreiben, Abgabenschutz, `--dry-run` | `uv run pytest tests/storage -q` → grün; der Hash über den `submissions/`-Baum ist nach allen Operationen unverändert |
| 8 | `cli.py`, `run.py`, leere Adapter | `uv run panda-sync --help` → Exit 0, zeigt `--source {panda,paul,uni-web}` und `--dry-run`; `--foo` → 4; `--source uni-web` → 1 mit `not_implemented`; panda ohne Secret → 4 `credentials_missing`; Exit-Mapping 0/1/2 als Unit-Test |
| 9 | Secret-Kanäle Ende-zu-Ende (S3, T-05 Teil A): ein Fake-Adapter nur im Test sendet gegen den Mock mit synthetischen Secrets (zur Laufzeit per `secrets.token_hex` erzeugt) in Cookie, Query, Body, Antwort, `Content-Disposition`, Exception, Markdown-Link, Datei- und Ordnername, Byte-Strom (Secret über eine Chunk-Grenze). Zusätzlich: ein vor dem Start an `httpx`/`httpcore` und Root gehängter `StreamHandler` loggt eine Meldung mit Secret; `warnings.warn` mit Secret; ein Fake-`ffmpeg` im Test-`PATH` schreibt das Secret auf stdout und stderr; Abbruch mitten in `schreibe_strom`. CLI als Unterprozess | `uv run pytest tests/secret/test_channels.py -q` → kein Treffer (roh, URL, Base64, Hex, HTML) in `logs/`, `state/`, `data/`, Datei- und Ordnernamen, Temp-Dateien (Verzeichnis-Scan während und nach dem Lauf), stdout, stderr; Zieldatei mit Secret existiert nicht, `error=secret_in_output` |
| 10 | Architekturtests (AST): Netzzugriff (Liste in §2) nur in `net/transport.py`, `subprocess` nur in `net/subprocesses.py`, `print` nur in `cli.py` (Help), schreibende Dateizugriffe (`open` mit Modus `w`/`a`/`x`/`+`, `write_*`, `os.replace`/`os.rename`/`mkdir`/`unlink`) nur in `ablage/` und `output/log.py`; lesendes `open` (z. B. `secret/credentials.py`) erlaubt | `uv run pytest tests/test_architecture.py -q` → grün; ein absichtlich eingefügtes `httpx.Client()` in einer Testkopie wird gemeldet |
| 11 | Container: `Dockerfile`, `.dockerignore`, `compose.yaml`, `prepare_host_dirs.sh`, `README.md` (Start, Secret-Datei, Verzeichnisse, Exit-Codes) | `docker compose config --quiet` → 0; `bash ~/.claude/skills/container-style/scripts/check_dockerfile_style.sh Dockerfile` → `ok`; `shellcheck` und `bash -n` für `prepare_host_dirs.sh` → leer; ohne Argument → 4; ZIEL unter einem Verzeichnis mit `chmod 0555` → 5 |
| 12 | Abnahme aus frischem Checkout: `git clone <worktree> /tmp/ap-a-frisch`, dort `scripts/deploy/prepare_host_dirs.sh .`, `docker compose build --no-cache` | `docker compose run --rm sync --help` → Exit 0; `docker compose run --rm sync` (kein Secret) → Exit 4, `credentials_missing` in `logs/`; `docker compose run --rm --entrypoint id sync` → `uid=1000`; `docker compose run --rm --entrypoint sh sync -c 'command -v uv'` → leer |

## 4. Abbildung Spec und Policy → Tests

**Transportdelta 0** (kurz Δ0) heißt: Aufrufzähler des Test-Transports und Requestliste des Testservers
sind nach dem Fall gleich wie vorher. **Jeder** Abgelehnt-Fall dieser Tabelle läuft zweimal:
als Unit-Test von `policy.prüfe` und durch den produktiven `PolicyClient` mit Test-Transport,
dort mit Transportdelta 0. Das gilt ausdrücklich für Batches, doppelte Parameter und `lang`.

| Garantie / Regel | Testfall (A) | Erwartung |
|---|---|---|
| S1, §1.1 Schema, Port, Host, Label | `test_allgemein`: `http`, Port 8443, IP, `user@`, `evilgooglevideo.com`, `googlevideo.com` ohne Label, Großschreibung, Punkt am Ende, `*.upb.de` | abgelehnt; `rr1---sn-x.googlevideo.com/videoplayback` mit Herkunft erlaubt |
| §1.2 Methoden | PUT, HEAD, DELETE auf P4 | abgelehnt |
| §1.3 Pfad | `..`, `//`, `%2e%2e`, Prozentkodierung außerhalb `pluginfile`/`getMedium` | abgelehnt; kodierter Dateiname in P7 erlaubt |
| §1.4 Parameter | unbekannt, doppelt, Pflicht fehlt, falscher Typ, gleicher Name in Query und Body | abgelehnt; Y1–Y3 ausgenommen |
| §1.5 `sesskey` | in Query von P4, im Body von P11, in GET P8 | abgelehnt; P9-Body und P11-Query erlaubt |
| §1.6 Redirects (T-02) | 301/302/303/307/308 auf erlaubte und unerlaubte Ziele, Fremdhost, `refresh`-Header, Kette von 6 | unerlaubtes Ziel: `ZielAbgelehnt`, Δ0; 303 → GET ohne Body; 307 auf P2 → abgelehnt; 6. Sprung `redirect_limit` |
| §1.6 JS-Weiterleitung | `ziel(art="js")` von C2 `STARTPAGE_DISPATCH` auf `MLSSTART`; auf `PRGNAME=LOGOUT` bzw. Fremdhost | erstes gesendet; sonst `ZielAbgelehnt(redirect_destination_rejected)`, Δ0 |
| P2-Kette, Erfolg | P2 → 303 `login/index.php?testsession=<n>` (P1, gesendet) → 303 `/my/` | `KetteBeendet("P2")`, kein `error`, Bereich nicht unvollständig; `/my/` Δ0 |
| P5 `url`, externes Ziel | P5 `url` → 303 auf `https://example.org/x` | `ZielNurGelesen`, Ziel Δ0, kein `error` |
| §1.7 Batches (T-03) | gemischt erlaubt/unerlaubt, falsche `args`, `index` doppelt oder nicht ab 0, `info` passt nicht | ganzer Request nicht gesendet |
| §1.8 Cookies | Cookie von `panda.` an `videos.`, jedes Cookie an Y-Host, `Authorization` an Y | nicht gesendet bzw. abgelehnt |
| §1.9, Garantie 2 | Unterprozess-Sperre (Schritt 6) | nur `ffmpeg` ohne Netz und `yt-dlp` über Handler |
| §1.10 | jeder gesendete und abgelehnte Request | genau eine Logzeile mit `rule` |
| §1.11 `lang` (T-25) | `lang=en` in Query und Body, auch `LANG` | abgelehnt bei jeder Regel |
| §1.12, S7 Rolle | P4/P5/P6/P7 ohne bzw. mit Rolle `lehrend`/`unklar`; P11 `get_state` und P13 vor der Rolle | ohne `studierend` abgelehnt; die Vorab-Requests sind erlaubt, P13 nur einmal je Kurs |
| P1–P4, P8, W1, W2 | je ein gültiger Request; dazu Zusatzparameter bzw. falscher Pfad | erlaubt / abgelehnt |
| P2, A3, N-18 (T-26) | zweiter Login-Request im Lauf, auch nach Timeout | abgelehnt, Δ0 |
| Sperre nach Loginfehlschlag (T-26) | `kontext.abbrechen("login_failed")`, danach P3, P11, W1 (andere Quelle), V1 | alle `run_halted`, Δ0; CLI-Exit 1, `login_failed` im Log |
| D35 (T-24c, Teil A) | `kontext.abbrechen("password_expired")`, danach P3 | `run_halted`, Δ0, Exit 1 |
| P5, S6, N-27 | `resource` mit `redirect=1`; `assign` ohne A1; `quiz` (D42); `workshop` (D44, N-27 im Log); `vimp` mit Zusatzparameter | nur der erste und `assign` mit A1 erlaubt |
| P6, S2 (T-04) | Präferenzen (1, x), (0, 4), (0, 1); `mode`, `o`, `page`; `discuss.php` | nur (0, 1) ohne Zusatzparameter erlaubt |
| P6, Kursbindung (§1.12) | produktiver Client: Präferenzen (0, 1), Rolle Kurs 1 studierend, Kurs 2 `lehrend`; P6 mit `kurs=1` und Forum-cmid aus Kurs 2; Forum-cmid ohne Zuordnung | abgelehnt, Δ0 |
| P7, Kursbindung | Herkunft `(url, kurs=1)`, Rolle 1 studierend, `kurs=1`; dieselbe URL nur aus Kurs 2 (`lehrend` bzw. `unklar`) gemerkt; mit `kurs=2` angefragt, obwohl nur unter 1 gemerkt; Link ohne Kurs; `assignfeedback_editpdf`; `Range` | erlaubt / Δ0 / Δ0 / Δ0 / Δ0 / erlaubt |
| P9, P10 | exakter Body; Zusatzfeld; P10 direkt statt als Redirect von P9 | erlaubt / abgelehnt / abgelehnt |
| P11-Funktionen | jede der 7 mit gültigen `args`; `core_user_update_user_preferences`, `gradereport_*`, `check_updates` ohne `filter=["configuration"]`, `get_user_preferences` mit `userid` | erlaubt / abgelehnt |
| P12, C6 (gesperrt) | gültig gebildeter Request | abgelehnt mit `gesperrt` (D42 bzw. O6) |
| P13, S6 | nur `id`; `userview`, `userid`; `grade/report/overview` | erlaubt / abgelehnt |
| Verbotsliste §2.1 | `startattempt.php`, `attempt.php`, `processattempt.php`, `summary.php`, POST `review.php`, `toggleflag.php`, `comment_ajax.php`, `logout.php`, `download_folder.php`, Assignment mit `action` | abgelehnt |
| V1–V3 | Werte aus der Herkunft; fremder Parametername, ohne Herkunft | erlaubt / abgelehnt |
| A1–A4, C1 | feste Parameter, `RememberLogin=false`; `RememberLogin=true`, fremde `ReturnUrl`, C1 ohne A4 | erlaubt / abgelehnt |
| C2–C5, C7 | eigene Session-Nummer und Menü-ID; fremde Session-Nummer, `REGEXAM`, `EXAMUNREG`, `ACTION`, C5-Body mit Zusatzfeld, C7 ohne C5-Link | erlaubt / abgelehnt |
| Y1–Y3 | Watch-URL aus PANDA, POST `/youtubei/v1/player`, `videoplayback` mit Herkunft; `/embed/…`, `/youtubei/v1/log_event`, `googleads.g.doubleclick.net`, `yt3.ggpht.com`, Cookie; Y1 außerhalb eines Aufrufs | erlaubt / abgelehnt (Δ0) |
| Y3, Aufrufbindung | Medien-URL aus Aufruf X im Aufruf Y; Medien-URL für Video B im Aufruf für Video A; Medien-URL nach `beende_ytdlp(X)`; `starte_ytdlp` mit Link aus Kurs ohne Rolle studierend | alle Δ0 |
| S3, §7.1 (T-05, Teil A) | Schritt 9; `links.py`: PANDA-Link mit `sesskey`, ViMP mit `key`, PAUL mit `ARGUMENTS` | kein Secret in allen Kanälen; PAUL- und ViMP-Links → „[Link entfernt]“ |
| §4 Pfade, Garantie 6 (T-14, Teil A) | Umbenennen, Umsortieren, Verschieben, Kollision, 120 Byte | Ordner über ID gefunden und verschoben |
| §4 Abgaben, D13 (T-15, Teil A) | Anlage zweimal, Kurs umbenannt, Schreib-, Lösch- und Umbenennversuch | einmal angelegt; jede Änderung wirft |
| §6 Exit-Codes, S4 (Teil A) | Bereiche vollständig / einer unvollständig / zurückgestellt; Ausnahme | 0 / 1 / 2 / 1; `--dry-run` schreibt nichts |

## 5. Was schiefgehen kann

| Risiko | Gegenmaßnahme |
|---|---|
| Ein httpx-`Client` speichert Cookies, folgt Redirects, nutzt Proxys aus Env | nur `HTTPTransport(retries=0)` direkt; der Architekturtest verbietet `httpx.Client` |
| Ein automatischer Retry wiederholt P2 (Kontosperre N-18) | `retries=0`; der Login-Zähler zählt den Versuch vor dem Senden, auch bei Timeout |
| Die Prüfung sieht andere Bytes als gesendet werden | Prüfung am fertigen `httpx.Request`, danach unveränderlich versiegelt |
| Umgehung durch Normalisierung (`%2e`, `\`, IDN, `:443`, Groß-/Kleinschreibung, `a[]`) | eine Normalisierung vor der Prüfung; im Zweifel ablehnen; Testfälle in §4 |
| Tabelle und request-policy.md laufen auseinander | Doku-Abgleich-Test (Schritt 3); Policy-Änderungen sind reviewpflichtig |
| Secrets über Tracebacks, vorhandene Logging-Handler, `warnings`, Unterprozessausgaben, Temp- oder Dateinamen | §2.3 (Fehlerkanäle, Bibliothekslogging, Prüfung vor dem Schreiben); Schritt 9 |
| Herkunft zu grob: Link aus Lehrendenkurs oder Medien-URL eines anderen Videos wird abrufbar | Kursbindung und Aufrufbindung (§2.2); Gegenproben in §4 |
| Image enthält das Paket nicht oder findet `panda-sync` nicht | `builder` kopiert `src/`; absoluter `ENTRYPOINT`; Abnahme aus frischem Checkout (Schritt 12) |
| `argparse` endet mit 2 (= „zurückgestellt“) | `error()` überschreiben → 4 (A-2) |
| `sync` = `/bin/sync` und Debian-Nutzer; fehlende Secret-Datei; Bind-Verzeichnisse als root | Befehl `panda-sync`, Nutzer `panda`; Default `/dev/null`; `prepare_host_dirs.sh` (§2.5) |
| `EXDEV` bei `os.rename` über Mounts; Symlinks führen aus der Wurzel | Verschieben nur in `data/`, Temp-Datei im Zielordner; `lstat`, Pfad nach `resolve()` unter der Wurzel |
| Der Pre-Commit-Hook schlägt bei Testliteralen an (`sesskey=…`, `password=…`) | Secrets zur Laufzeit erzeugen; Platzhalter wie `<SESSKEY>`; keine echten Daten in `tests/fixtures/` (D29) |
| Tests erreichen unbeabsichtigt das Netz | Netzsperre in `conftest.py` (autouse) |
| `uv` braucht Netz; Digest-Pins veralten; A wächst in B–E | einmal `uv sync` mit Netz; Pin-Pflege in G; nur Schnittstellen, keine Parser |

## 6. Definition of Done

- `uv run pytest -q` ist grün, ohne Netz. Jede Policy-ID hat Tests „erlaubt“ und „abgelehnt“
  (Meta-Test), außer den gesperrten P12 und C6.
- Aus einem frischen Checkout (Schritt 12): `docker compose config --quiet` und
  `docker compose build --no-cache` fehlerfrei; `docker compose run --rm sync --help` → Exit 0
  mit `--source` und `--dry-run`; ohne Secret → Exit 4; Nutzer `uid=1000`; kein `uv` im Image.
- `check_dockerfile_style.sh Dockerfile` → `ok`; `shellcheck` und `bash -n` sauber.
- Jeder Commit läuft durch `.githooks/pre-commit` ohne `--no-verify`. Die Commits folgen
  Conventional Commits (`build:`, `feat(netz):`, `feat(ablage):`, `test:`, `docs:`) und enden
  mit der Attributionszeile aus der Sitzung.
- In `notes-from-spec.md` sind §2 und §4 gestrichen bzw. auf diesen Plan verwiesen.
  `.local/agents/plan.md` ist aktualisiert.

## Abweichungen bei der Umsetzung

Stand 2026-10-27, Umsetzung durch Subagent im Worktree. Jede Abweichung ist minimal im Sinn des Plans.

1. **Branch:** Umsetzung auf dem Worktree-Branch `worktree-agent-a290a9da698b3236e` statt
   `ap-a-geruest` (Vorgabe des Orchestrators: auf dem Worktree-Branch bleiben).
2. **Schritte 3 und 4 in einem Test-zuerst-Zyklus:** Die Bedingungen der Policy brauchen den
   Kontext. Beide Testdateien zuerst geschrieben und rot gesehen, dann `rules.py`, `policy.py`,
   `context.py`; zwei Commits (Policy mit Kontext, Kontext-Tests).
3. **Zusätzliche Dateien:** `net/response.py` (Antwort, `NetzFehler`, `AntwortZuGross`; vermeidet
   einen Importzyklus mit `client.py`). Testhilfen unter `tests/helpers/` (Fallmatrix aus §4,
   Testserver mit umbiegendem Transport, Fake-Adapter für Schritt 9); pytest mit
   `--import-mode=importlib` und `pythonpath = ["tests"]`.
4. **`Umgebung` enthält das `SecretRegister`:** Adapter registrieren `sesskey`, Tokens und
   PAUL-Session beim Empfang (§2.3); §2.2 nannte das Feld nicht.
5. **`PolicyClient.senden(..., headers=...)`** für den yt-dlp-Handler (E). Vom Aufrufer gesetzte
   `Cookie`-Header an Nicht-Y-Hosts lehnt der Client ab (`header_inadmissible`); Cookies setzt nur
   der Client.
6. **Auslegungen, wo Plan oder Policy offen waren.** Nach Code-Review 1 gegen den Vertrag geprüft.
   *Angeglichen*, weil sie erlaubte Abrufe verhinderten:
   - Ausgeschriebenes `:443` ist gleichwertig zur URL ohne Port (§1.1).
   - Ein URL-Fragment wird nie gesendet und führt nicht mehr zur Ablehnung; Links werden ohne
     Fragment gemerkt.
   - P7: Link aus *jeder* erlaubten Antwort desselben Kurses mit Rolle studierend (§2.1 P7), also
     auch aus P3; vorher nur P4, P5, P6, P11, P13.
   - V3 „unverändert aus der V1/V2-Antwort“: die beobachteten Namen (`format`, `token`, Zahl) sind
     keine Positivliste mehr; Regel 4 (doppelte Namen) gilt weiter.
   - PAUL-Zusatzelemente in `ARGUMENTS` auch nach einer Weiterleitung von einer PAUL-Seite (§2.4),
     nicht nur aus gemerkten Links.

   *Behalten*, weil sie nur Unerlaubtes zusätzlich absichern:
   - Ändert `httpx.URL` die Eingabe sonst (Großschreibung, `..`, IDN, rohe Leerzeichen), wird
     abgelehnt (`policy_url`). §1.1 „Host exakt“, §1.3 „kein `..`“; Plan §4 listet Großschreibung
     als Ablehnfall. Links aus HTML sind kodiert; der Adapter übergibt sie so.
   - P11 kursgebundene Funktionen (Kalender mit `courseid` ≠ 1, Forumbeiträge) nur bei Rolle
     studierend: §1.12 erlaubt vor der Rollenprüfung nur `get_state`, `check_updates` und P13;
     Lehrenden- und unklare Kurse werden nach D38 nicht synchronisiert.
   - P11-`args` sind Pflicht (außer `sort`): fehlende Werte setzt Moodle auf Vorgaben außerhalb der
     Policy (`sortdirection=DESC`, `includenavigation=true`); ein Adapter kann sie immer angeben.
   - P13 nach der Rollenprüfung nur bei Rolle studierend: kein erlaubter Ablauf braucht P13 in
     einem nicht synchronisierten Kurs (D38).
   - A4 zusätzlich nur als Redirect-Ziel von A3.
   - Y1 `/watch?v=` und Y2 `videoId` = Video des offenen Aufrufs; Y2-Body ohne Schlüssel mit
     `cookie`, `authorization`, `password`, `sapisid`, `oauth` (§2.6, spec.md §3: nur in PANDA
     verlinkte Videos, ohne Anmeldedaten).
   - Header an Nicht-Y-Hosts nur aus einer festen Liste (`host`, `accept`, `accept-encoding`,
     `connection`, `user-agent`, `content-length`, `content-type`, `cookie`, `range` wo erlaubt);
     bedingte Requests sind ungetestet (O8). E erweitert die Liste bei Bedarf, reviewpflichtig.
   - 307/308 nur nach GET; Request-Body als Strom abgelehnt (Bytes vor dem Senden nicht prüfbar).
   - Exit-Code bei leerer Bereichsliste: 1 (nichts gelesen).
   - Abgelehnte Requests loggen als `rule` die Kandidatenregel nach Host und Pfad; bei fremdem
     Host gibt es keine `rule` (keine Einschränkung, nur Logging).
7. **Testdaten und Pre-Commit-Hook:** Der Hook meldet jedes `-N` mit 15 Ziffern als
   PAUL-Session und `password=…` als Zuweisung. Darum ist die Semester-ID im PAUL-Testfall
   gekürzt (`-N15178`) und die Feldnamen `password`/`Password` stehen in `rules.py` als
   Dict-Literal. Kein `--no-verify`.
8. **`check_dockerfile_style.sh Dockerfile` endet mit 1 ohne Ausgabe.** Ursache im Prüfskript
   (Zeile 46): `grep` ohne Treffer unter `pipefail`, wenn das Dockerfile kein `.sh` referenziert.
   Eine Kopie mit `|| true` an dieser Zeile meldet `[check-dockerfile-style][INFO] ok: Dockerfile`.
   Das Skill-Skript ist unverändert; die Korrektur gehört in den Skill.
9. **Schritt 12, Abnahme aus frischem Klon (`/tmp/ap-a-frisch`), nach Code-Review 1 wiederholt:**
   - `command -v uv` über `--entrypoint sh` lehnt die Sandbox dieser Sitzung ab; geprüft mit
     `docker compose run --rm --entrypoint /usr/bin/which sync uv` → Exit 1, keine Ausgabe.
   - Nach `prepare_host_dirs.sh .` mit `SYNC_UID=$(id -u) SYNC_GID=$(id -g)`: Exit 4,
     `credentials_missing` in `logs/`, `data/` und `state/` leer.
   - Mit Standard-UID 1000 (dieser Host: Nutzer 1001): Exit 4 mit
     `step=check_<dir> error=directory_not_writable` bzw. `…_nicht_lesbar` je
     Verzeichnis (vor Review: Exit 1, `internal_error`).
   - Ohne vorbereitete Verzeichnisse startet Compose den Container nicht (`create_host_path:
     false`): `bind source path does not exist: …/data`, Exit 1 von Compose; es entsteht kein
     Verzeichnis (vor Review: Docker legte sie als root an).
10. **Code-Review 1 (Codex), Änderungen über den Plan hinaus:**
    - `subprocesses.py`: fachlich enge Schnittstelle `FfmpegAufruf(eingabe, ausgabe, audio)` statt
      freier Argumentliste; die Argumente baut das Modul (D12/D20, Notizen §3), `fuehre_aus`
      prüft vor jedem Start erneut. `aufruf()` und `fuehre_aus()` bekommen Register und Wurzeln.
    - `SecretRegister`: sucht zusätzlich in prozentdekodierter, code-normalisierter und
      HTML-dekodierter Sicht und nach JSON-Formen; `enthaelt_struktur` prüft strukturierte Werte vor
      der Serialisierung (`Ablage.schreibe_json`, State, Log). Secrets unter 4 Byte werfen
      `SecretZuKurz` (Secret-Datei → Exit 4; kurzer Cookie-Wert → `secret_too_short` im Log).
    - Kontext-Fakten: `ordne_cm_zu(cmid, kurs, typ)` (Typ aus `module`); `binde_a4(url)` setzt der
      Client beim Senden von A3 aus dessen `ReturnUrl`. `check_updates` nur für bekannte `quiz`/
      `assign` des Kurses, A4 nur exakt die gebundene URL.
    - Policy: `Host`-Header muss genau der Host der URL sein; JSON ohne doppelte Schlüssel und
      ohne NaN/Infinity.
    - CLI: Verzeichnisprüfung vor dem Log, Exit 4 mit `directory_missing`,
      `directory_not_writable`, `directory_not_readable`. Compose-Bind-Mounts in Langform
      mit `create_host_path: false`.
    - Architekturtest löst Importaliase auf und meldet `__import__`/`importlib.import_module`.
11. **Code-Review 2 (Codex):**
    - Ströme: `StromPruefer` dekodiert jede Sicht fortlaufend (roh, Prozentcodes, HTML-Entitäten,
      JSON-Escapes) und hält unvollständige Kodierungen am Chunk-Ende zurück; ein fester
      Rohbyte-Puffer reichte nicht (HTML-Entitäten mit führenden Nullen sind unbegrenzt lang).
      Eine offene Kodierung über 64 KiB scheitert geschlossen. Nach Re-Review 2 gibt
      `StromPruefer.freigeben()` nur geprüfte Bytes zum Schreiben frei; den zurückgehaltenen Rest
      schreibt die Ablage erst nach der Prüfung (nächster Chunk bzw. `abschliessen()`), und sie
      leert den Schreibpuffer je Chunk, damit die Temp-Datei genau das Freigegebene enthält.
    - Kurzer Cookie-Wert (1–3 Byte): Antwort wird nicht freigegeben, Lauf bricht ab
      (`secret_too_short`, Exit 1), keiner ihrer Cookies wird gespeichert. Gilt für alle Hosts; ob
      ViMP oder YouTube kurze Cookies setzen, klärt der Live-Check (F) bzw. E.
    - P7-Herkunft nur aus einer Regel mit erlaubter Variante (`ERLAUBTE_ANTWORT_REGELN`, ohne P12
      und C6); `None` und unbekannte Regeln zählen nicht.
    - ffmpeg-Pfade: Unicode erlaubt; ausgeschlossen nur Protokollpräfix, führendes `-`, `%`
      (Bildfolgenmuster), Steuer- und Formatzeichen, leere, `.`- und `..`-Segmente.
