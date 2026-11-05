# Plan operator-config: Semesterfenster, Vorlage, eigene Nummerierung und Konsolendatei

Status: Entwurf 2026-11-05, Freigabe von Spec und Plan nach D71; Root-Annahmen in D170–D172, D174 und D175
provisorisch, nachträglich beim Nutzer zu bestätigen · Spec-Paket: [operator-config-spec](operator-config-spec.md) ·
Grundlage: [decisions.md](../decisions.md) D170–D176 (Nutzerwünsche vom 2026-11-05 mit Zitaten);
[spec.md](../spec.md) §4 (Namen), §5.4, §6, §7.1 · setzt [user-decisions](user-decisions.md) voraus (Branch
`feat/user-decisions`, noch nicht auf `main`).

**Namensstand und Reihenfolge:** Code und Tests auf `main` 080a7c9. Die Umsetzung beginnt erst, wenn
`feat/user-decisions` auf `main` ist, weil beide Pakete dieselben Module ändern (`sources/panda/writing.py`,
`sources/panda/__init__.py`, `cli.py`, `scripts/start_sync.py`, `env_checks.py`, alle Compose-Dateien,
`template.env`, `tests/test_compose_contract.py`, `tests/test_env_values_never_written.py`). Dieser Plan beschreibt den
Stand danach: kein `SYNC_DRY_RUN`, kein `--dry-run`, kein `VIDEO_MAX_MIB`, kein `submissions/`, keine Umstiegssperren
aus D77 (D157), Kill-Helfer `tests/helpers/kills.py`. Zeilenangaben gelten für 080a7c9
und sind nach dem Merge neu zu suchen.

## 1. Ziel und Abgrenzung

**Ziel:**

1. `SYNC_SEMESTERS` (Standard 1) begrenzt die abgerufenen Kurse auf ein Semesterfenster; `SYNC_EXTRA_COURSES`
   nimmt einzelne Kurse dazu (D170, D171).
2. `template.env` zeigt Pflicht (einkommentiert, leer) und Optionales (auskommentiert mit Standard); ein Test hält
   Vorlage, Compose und `validate-env` gleich (D173).
3. Ordner, deren Elemente selbst nummeriert sind, erhalten kein `NN ` (D174, B).
4. Jeder Dienst schreibt seine geprüfte Konsolenausgabe automatisch nach `logs/<dienst>/console-<datum>.log`; kein
   Einstieg gibt über Pythons Fehler-, Warn- und `logging`-Kanäle einen ungeprüften Traceback, `repr()` oder Namen
   aus (D175 B, D176); rohe Schreibwege fremden Codes bleiben ein dokumentierter Rest nur in `docker logs`.

**Nicht in diesem Paket:**

- Löschen von Kursen außerhalb des Fensters (D172): gehört zur Löschsteuerung AP G. Hier wird ein solcher Kurs nur
  nicht mehr abgerufen; Ordner, State, Terminbestand und Kalendertermine bleiben unverändert.
- `config/kurse.yaml` (`semester`, `behalten_bis`, spec §5.4 Zeile 2): heute ohne Datei und ohne Leser
  (`course_options` wird nie befüllt); bleibt unverändert offen (§11).
- Docker-eigene Ereignisse (Neustart, OOM-Kill) in der Konsolendatei; Rotation der Lauf- und Dienstlogs
  `logs/<zeitstempel>.log`, `encoding-…`, `calendar-…` (bleiben wie bisher ohne Rotation).
- Wrapper-Prozess je Dienst (D175 A, A′): nicht gewählt.

## 2. Befunde

Code `main` 080a7c9; Sample nur als geschwärzte Kopie unter `.local/agents/samples/`.

- B1 Kursauswahl: `PandaSource.sync` (`sources/panda/__init__.py` Z. 85–125) liest die Kursliste aus
  `allincludinghidden` und `inprogress` (`course_list.py`) und ruft ohne `--course` jeden Kurs ab. Spec §5.4 Zeile 6
  („älteres Semester: nicht mehr abrufen“) ist nicht umgesetzt; Löschen in `data/` ebenso nicht (README, AP G).
- B2 Semester: `semester.attribution` (Überschreibung → `.WS<yy><yy>` im Kurznamen → `startdate` über
  `events.semester.semester_of` → `unassigned`); `semester_of` mit Grenzen, sonst Oktober/April. In der CLI wird
  `PandaSource()` ohne Grenzen gebaut; es gilt also der Rückfall.
- B3 Termine eines nicht abgerufenen Kurses: `events.panda.prepare_panda` übergeht ICS-, Monats- und HTML-Termine
  von Kursen ohne Ziel (`destinations.courses`, Z. 386, 410); ihr Bestand `course-<id>` bleibt unverändert. Die
  Kurznamenzuordnung bleibt über die ganze Kursliste (B16 in `bugs.md`).
- B4 Auswahl aus der Umgebung: `upb-sync-start` (`scripts/start_sync.py`) bildet aus `SYNC_SOURCE` und
  `PANDA_COURSE` CLI-Argumente, aber nur ohne eigene Argumente. Werte, die auch bei expliziten Argumenten gelten
  sollen, liest `upb-sync` heute schon selbst (`SYNC_ROOT`, `SYNC_RUN_ID`).
- B5 Namen: `writing.paths_for` (Z. 104–131) bildet `f"{paths.nn(position)} {paths.safe_name(titel)}"` für Abschnitte,
  Unterabschnitte und Aktivitäten (ohne Labels); `Topic.position` beginnt bei 1 (Abschnitt 0 = Position 1,
  `structure.py`). Eindeutigkeit über `paths.unique`, Kürzen über `paths.shorten`; Umbenennen über `place`/`_move`
  mit `.tmp-move-<buchstabe><id>` und Journal `state/placement.json` (`_Journal`, `recover_placement`).
- B6 Beleg Nummerierung: Kursseite „Real World Crypto Engineering“: Abschnitte „General“, „03 TLS“,
  „02 Certificates“, „01 Certificates“, „00 Intro & Intro Crypto“; Aktivitäten darin gemischt („03 TLS“, „Exercise
  04“, „Material Tutorial 04“, „03-TLS“, „01_Certificates2“ zweimal, „Tutorial 04“ zweimal).
- B7 stderr: `Log._write` (`output/log.py`) prüft jede Zeile (Positivliste, `contains_structure`, `contains`) und
  schreibt die Kompaktzeile auf stderr, mit Datei auch als JSON. `Log.only_stderr` vor dem Öffnen des Logs: Aufruf-,
  Verzeichnis-, Sperr-, Start- und Signalzeilen von `upb-sync`, `upb-sync-start`, `encode-videos`, `calendar-sync`
  (`calendar_disabled`). `validate-env` schreibt feste Zeilen mit `print` (Name und Regel, nie Wert),
  `initialize-storage` eine feste JSON-Zeile. `yt-dlp` läuft mit `quiet` und eigenem Logger, `ffmpeg` mit
  `stderr=DEVNULL`, der Kindlauf des Live-Checks mit `stdout`/`stderr=DEVNULL`.
- B8 Ungeprüfte Kanäle: `install_error_channels` ersetzt `sys.excepthook`, `threading.excepthook` und
  `warnings.showwarning` erst nach dem Öffnen des Logs und stellt danach die alten Kanäle wieder her;
  `upb-sync-start` ersetzt nichts; `sys.unraisablehook` ersetzt kein Einstieg. Pythons Standardausgabe dieser Kanäle
  enthält `str()` der Ausnahme bzw. `repr()` des Objekts; `httpx.Request.__repr__` enthält die volle URL samt Query.
  Kein Fund, aber nicht ausgeschlossen → D176, `bugs.md`.
- B9 Volumes: `validate-env` hat heute keine Volumes (`test_validate_env_checks_every_variable_with_the_expression_of_its_user_cs18`);
  das Util-Image hat kein `SYNC_ROOT`. `initialize-storage` richtet nur leere, root-eigene Wurzeln ein und läuft nach
  `validate-env`. Das Override `docs/examples/compose.override.yaml` bindet `logs/` für `sync`, `encode-videos` und
  `calendar-sync`.

## 3. Semesterfenster und Zusatzkurse (D170–D172)

### 3.1 Prüfung

- `env_checks.py`: zwei neue benannte Prüfungen, Standard wie Compose:
  - `SYNC_SEMESTERS`: `env.get("SYNC_SEMESTERS", "1")` passt auf `[1-9][0-9]?` (ASCII), sonst
    `"must be a number from 1 to 99"`. Leer ist ungültig (Compose übergibt nie leer, weil `${SYNC_SEMESTERS:-1}`).
  - `SYNC_EXTRA_COURSES`: leer, oder `[1-9][0-9]{0,17}(,[1-9][0-9]{0,17}){0,49}` ohne doppelte ID, sonst
    `"must be empty or up to 50 different positive course IDs separated by commas"`.
  - Beide in `CHECKS`; eine Hilfsfunktion `course_selection(env) -> (int, frozenset[int])` liefert die geprüften Werte
    oder `ValueError` ohne Wert.
- `validate-env` prüft beide (über `CHECKS`, ohne Sonderfall).
- `upb-sync` (`cli._main`): nach dem Parsen der Argumente `course_selection(os.environ)`; `ValueError` →
  `invalid_call`, Exit 4, vor Sperre, Log und Requests. `upb-sync-start` prüft beide als zweite Linie mit
  `env_checks.failures` (wie heute `SYNC_UID`), unabhängig davon, ob Argumente übergeben sind. Kein neues
  CLI-Argument. Hilfetext `EPILOG`: zwei Zeilen unter „Environment“.
- Compose: `sync` und `validate-env` erhalten `SYNC_SEMESTERS: "${SYNC_SEMESTERS:-1}"` und
  `SYNC_EXTRA_COURSES: "${SYNC_EXTRA_COURSES:-}"`; kein anderer Dienst.

### 3.2 Auswahl im PANDA-Lauf

- Neue reine Funktion in `sources/panda/semester.py`:
  `in_scope(course, semester, *, today, semesters, extra, boundaries) -> bool` mit
  `index("SS<y>") = 2y`, `index("WS<y>-<yy>") = 2y + 1`. Wahr, wenn `course.id in extra`, `course.inprogress`,
  `semester == "unassigned"` oder `index(semester) >= index(semester_of(today, boundaries)) - (semesters - 1)`.
  `today` ist das Datum Europe/Berlin von `now` beim Laufstart.
- `PandaSource.__init__` erhält `semesters=1, extra=frozenset()`; `cli._run` übergibt die Werte aus 3.1.
- `PandaSource.sync`: Ohne `self.course` werden nach der Kursliste nur Kurse mit `in_scope` abgerufen. Für jeden
  anderen eine Zeile `info`, `source=panda`, `step=course_skipped`, `comparison=outside_window`, `ids=[<id>]`, kein
  Bereich, kein State-Eintrag geändert. `course_dirs` bleibt über die ganze Kursliste (Zähler stabil).
- Zusatz-IDs: Ist die Kursliste vollständig, je ID ohne Treffer eine Zeile `warning`, `source=panda`,
  `step=extra_course`, `error=course_unknown`, `ids=[<id>]`; kein Bereich. Ist sie unvollständig, keine solche Zeile.
- Mit `self.course` (Pilot) bleibt alles wie heute: genau dieser Kurs, auch außerhalb des Fensters; Fenster und
  Zusatzkurse wirken nicht.

### 3.3 Termine, Kalender, Umfang

- Termine: keine Änderung an `prepare_panda`; nicht abgerufene Kurse haben kein Ziel (B3). Der Abrufstand der
  Monatsansicht schreitet wie bei einem Gesamtlauf fort; ein später wieder aufgenommener Kurs erhält ältere
  Monatsdaten nicht nachträglich (wie eine neue Einschreibung heute; R3).
- `record_run(scope=…)` unverändert (D117): `full` ohne `--source`/`--course`.
- Kalender: unverändert. Der Bestand `course-<id>` eines nicht abgerufenen Kurses bleibt, seine Termine bleiben im
  Kalender, bis AP G den Kurs löscht.

### 3.4 Bestand außerhalb des Fensters (D172)

Kein Löschen in diesem Paket. Ein Test hält fest, dass Ordner, `state.json`-Einträge, `state/events/course-<id>.json`
und `events.json` eines Kurses außerhalb des Fensters byte- und mtime-gleich bleiben (OC6). Die Vorgaben aus D172 für
AP G stehen im Abschluss als Übergabe.

## 4. Vorlage `template.env` (D173)

Zielinhalt (Stand nach user-decisions; Texte der Erklärungen dürfen in der Umsetzung kürzer werden, die Form nicht):

```dotenv
# Im Editor als lokale .env kopieren; echte Werte nie teilen oder versionieren.
# Einkommentierte Zeilen sind Pflicht. Auskommentierte Zeilen zeigen den Standard; zum Ändern einkommentieren.
# Compose gibt jedem Dienst nur seine Werte einzeln weiter (D112, D114);
# validate-env prüft jede Variable vor jedem Start und nennt bei einem Fehler nur ihren Namen (D116).

# Pflicht: Uni-Zugangsdaten (IMT). Genau diese einzeilige Doublequote-Syntax. Sonderzeichen:
# Backslash als \\, Doppelquote als \", Dollar als $$. #, ', Leerzeichen und = bleiben literal.
# Jedes Dollarzeichen IMMER als $$ schreiben: ein einzelnes $ ersetzt Compose still, kein Prüfschritt merkt das.
# Keine weiteren Escapes oder Inline-Kommentare in diesen Zeilen.
IMT_USER=""
IMT_PASS=""

# Optional: Quelle. Leer = alle Quellen; sonst panda, paul oder uni-web.
# SYNC_SOURCE=
# Optional: Pilot mit genau einem PANDA-Kurs (positive Kurs-ID), nur mit SYNC_SOURCE=panda.
# PANDA_COURSE=
# Optional: Zahl der Semester, deren Kurse abgerufen werden: das aktuelle und die davor (1–99).
# SYNC_SEMESTERS=1
# Optional: weitere PANDA-Kurs-IDs aus anderen Semestern, kommagetrennt ohne Leerzeichen, z. B. 12345,67890.
# SYNC_EXTRA_COURSES=

# Optional, nur Kodierdienst encode-videos; wirkt nach docker compose up -d. Ein Wechsel kodiert nichts neu.
# Preset: veryslow (kleinste Dateien) oder medium (deutlich schneller).
# VIDEO_PRESET=veryslow
# Threads: auto (alle Kerne) oder 1 (mehrfach langsamer, schont den Server).
# VIDEO_THREADS=auto

# Optional: Nutzer- und Gruppen-ID der Dienste. Bei privater .env müssen diese IDs sie lesen können.
# SYNC_UID=1000
# SYNC_GID=1000
# Bestehende Hostverzeichnisse: docs/examples/compose.override.yaml als compose.override.yaml in den Root kopieren.

# Optional: Kalender (CalDAV, z. B. Radicale; D96, D115). Alle drei auskommentiert = Kalender aus.
# Zum Einschalten alle drei einkommentieren und setzen; ist nur einer gesetzt, stoppt validate-env das Projekt.
# Nur https mit DNS-Namen und öffentlich gültigem Zertifikat (D109). Vorschlag für den Dienstnutzer: upb-sync.
# Passwort in derselben Doublequote-Syntax wie IMT_PASS; jedes Dollarzeichen als $$.
# DAV_SERVER=
# DAV_USER=
# DAV_PASSWORD=""
```

Prüfregel (Test OC7, neue Datei `tests/test_template_env.py`, reine Funktion `template_findings(template_text,
compose_texts) -> list[str]`, damit sich die Prüfung selbst testen lässt):

1. Variablen aus Compose: jeder Ausdruck `${NAME}`, `${NAME:-standard}` oder `${NAME-standard}` in allen
   Compose-Dateien (Root und `services/*/compose.yaml`, Override-Vorlage nicht), gelesen aus dem geladenen YAML in
   `environment`, `user` und `command`. Ein Name mit zwei verschiedenen Standards ist ein Befund. Ein Name ohne
   Standard (`${NAME}`) ist ein Befund.
2. Pflichtmenge: `NAME` ist Pflicht, wenn `env_checks.CHECKS[NAME]` mit einer gültigen Grundbelegung und `NAME` =
   Compose-Standard (also dem Wert, den Compose ohne Eintrag in der `.env` übergibt) einen Fehler liefert. Erwartet heute: `{IMT_USER, IMT_PASS}`.
3. Pflichtzeile: genau eine Zeile `NAME=""` oder `NAME=` (nicht auskommentiert).
4. Optionale Zeile: genau eine Zeile `# NAME=<standard>`; bei leerem Standard auch `# NAME=""`. Verglichen werden
   Werte, nicht Prüfergebnisse (Codex-Review Runde 1, OC-R2): `<standard>` der Vorlage, der Compose-Standard und
   `env_checks.DEFAULTS[NAME]` sind als Zeichenkette gleich. `DEFAULTS` ist die eine Tabelle, aus der jede Prüfung
   in `env_checks` und jeder lesende Dienst den Wert einer fehlenden Variable nimmt (`env.get(NAME, DEFAULTS[NAME])`;
   heute verstreute Literale wie `"1000"`, `""` für `VIDEO_PRESET` werden ersetzt; leer bleibt bei `VIDEO_PRESET`
   und `VIDEO_THREADS` gleichwertig zum Standard). Zusätzlich muss der Dienstleser für `{}` und für
   `{NAME: DEFAULTS[NAME]}` denselben Wert liefern (`course_selection`, `read_encoder_settings`, `calendar-sync`
   `config.load`, `initialize-storage`-Argumente aus Compose).
5. Keine andere einkommentierte Zuweisung; keine auskommentierte Zuweisung für einen Namen, den Compose nicht
   verwendet; jede Zuweisungszeile hat direkt darüber eine Kommentarzeile oder eine weitere Zuweisungszeile
   derselben Gruppe, und die Gruppe beginnt mit einer Kommentarzeile ohne Zuweisung.
6. `SYNC_CREDENTIALS_FORMAT: env` und andere feste Werte ohne `${…}` zählen nicht.

Bestehende Prüfungen, die feste Vorlagenzeilen erwarten (`test_compose_contract.py` OD6, RL12), werden auf die neue
Form umgestellt.

## 5. Eigene Nummerierung (D174, B)

- `storage/paths.py`: `NUMBERED = re.compile(r"[0-9]{1,3}(?:[ ._\-–]|\Z)", re.ASCII)` und
  `numbered(name) -> bool` (Treffer am Anfang des bereinigten Namens, `match`, nicht `search`).
- `writing.paths_for`: Die Kinder je Elternordner werden wie heute gesammelt, aber zuerst ohne Präfix als
  `(kind, id, position, safe_name)`. Danach je Gruppe:
  - zählende Elemente = alle, außer auf Kursebene (`parents is None`) dem Abschnitt mit `position == 1`, wenn er nicht
    nummeriert ist;
  - `ohne_präfix = len(zählende) >= 2 and all(numbered(n) for n in zählende)`;
  - Basisname = `safe_name` bei `ohne_präfix`, sonst `f"{nn(position)} {safe_name}"`.
  Danach unverändert `_name` (Eindeutigkeit §5.3, Kürzen §5.6) und `place`. Reservierte Namen und gehaltene Pfade
  bleiben belegt; das Präfix ist keine Voraussetzung der Eindeutigkeit.
- Keine State-Änderung, keine Umstellung: Ein Wechsel ist eine Umbenennung wie bei neuem Titel oder neuer
  Position (Manifest, `_move` in zwei Phasen, Journal). Videos (`<besitzer>.mp4`) heißen nach dem Namen ohne `NN`
  wie bisher; offene Kodieraufträge folgen über `carry`.
- Budget: `LEVEL_RESERVE` bleibt (ein Name ohne Präfix ist kürzer).

## 6. Konsolendatei (D175, B) und frühe Fehlerkanäle (D176)

### 6.1 Modul `upb_sync_core/output/console.py`

- `Console(service, logs_dir, *, clock, limit=4 MiB, keep_days=14)`; `install(service)` legt eine Instanz je Prozess
  an (`logs_dir = Path(os.environ.get("SYNC_ROOT", ".")) / "logs"`), `mirror(line)` schreibt.
- Datei `logs_dir/<service>/console-<JJJJ-MM-TT>.log`, Datum UTC beim Schreiben jeder Zeile. Ordner mit `0o750`
  anlegen, wenn er fehlt; ein Ordner oder eine Datei, die ein Symlink ist, gilt als nicht beschreibbar
  (`O_NOFOLLOW`, `lstat`). Datei `os.open(…, O_WRONLY|O_APPEND|O_CREAT|O_NOFOLLOW|O_CLOEXEC, 0o640)`, je Zeile genau
  ein `os.write` von `"<UTC %Y-%m-%dT%H:%M:%S.%fZ> <zeile>\n"`.
- Grenze: Ist die Datei ≥ `limit`, nichts schreiben; würde die Zeile sie überschreiten, stattdessen einmal die feste
  Kompaktzeile `[upb-sync][WARN] step=console_truncated`.
- Rotation beim ersten Schreiben je Prozess und Datum: im eigenen Ordner reguläre Dateien (`lstat`) mit Namen
  `console-[0-9]{4}-[0-9]{2}-[0-9]{2}.log` und Datum älter als `keep_days` entfernen; nichts anderes.
- Fehler (`OSError` jeder Art): Mirror für den Rest des Prozesses aus, einmal `[upb-sync][WARN]
  step=console_unavailable` nur auf stderr; nie eine Ausnahme nach außen, nie ein anderer Exit-Code.
- Die Datei erhält nur Zeilen, die schon geprüft auf stderr gingen; `Console` prüft nichts selbst und nimmt keine
  anderen Eingaben an.

### 6.2 Anbindung

- `Log._write`: Nach dem Schreiben der (geprüften bzw. durch `secret_filtered` ersetzten) Kompaktzeile auf stderr
  im selben Lock `console.mirror(compact)`. Gilt für `open_in` und `only_stderr`.
- Einstiege rufen als ersten Schritt `install(service)` und die Kanäle aus 6.3: `upb-sync-start`, `upb-sync`,
  `upb-sync-live-check` → `sync`; `encode-videos`; `calendar-sync`; `validate-env`. `initialize-storage` nur 6.3,
  ohne Konsolendatei.
- `validate-env`: statt `print` eine Funktion `emit(line)`, die die Zeile gegen ein Register aus `IMT_USER`,
  `IMT_PASS` und `DAV_PASSWORD` prüft (nur Werte, die ihre eigene Prüfung bestehen; Treffer → feste Zeile
  `[validate-env] ERROR secret_filtered`), dann auf stderr schreibt und spiegelt. Dazu `SYNC_ROOT=/srv/upb-sync` im
  Util-Image.
- Compose: `validate-env` erhält genau `volumes: [{type: volume, source: logs, target: /srv/upb-sync/logs}]` und
  `user: "${SYNC_UID:-1000}:${SYNC_GID:-1000}"` (Codex-Review Runde 1, OC-R3); `console.install` schreibt in
  `validate-env` nur, wenn `os.geteuid() != 0` und `logs/` (per `lstat`, kein Symlink) dieser UID gehört, sonst
  `console_unavailable`. Sonst bleibt alles (`network_mode: none`, `read_only`, keine Secrets, kein `env_file`). `docs/examples/compose.override.yaml`
  bindet `./.local/export/logs` auch für `validate-env`. `initialize-storage` unverändert.

### 6.3 Frühe Fehlerkanäle (D176)

- `output/log.py`: `install_guards()` ersetzt `sys.excepthook`, `threading.excepthook`, `sys.unraisablehook` und
  `warnings.showwarning` durch Kanäle, die über `Log.only_stderr(SecretRegister(), strict=False)` nur `level=error`,
  `error=internal_error` bzw. `level=warning`, `error=python_warning` mit `location` schreiben (gleiche Bildung wie
  `_excepthook`, `_show_warning`; für `unraisablehook` `location_of(args.exc_value)`, ohne `args.object`).
- `install_error_channels(log)` ersetzt zusätzlich `sys.unraisablehook`; das Wiederherstellen in `cli`,
  `encoding_service` und `calendar-sync` sichert und setzt auch `sys.unraisablehook` und kehrt damit zu den Kanälen
  aus `install_guards` zurück.
- `logging` (Codex-Review Runde 1, OC-R1): `install_guards()` setzt `logging.lastResort = None`, entfernt vorhandene
  Handler des Root-Loggers und hängt einen `_GuardHandler` an (Stufe WARNING), der je Datensatz nur
  `level`, `error=library_log` und `location` aus dem Loggernamen über `Log.only_stderr` schreibt, nie `msg`, `args`
  oder `exc_info`, und `handleError` stumm hält. Weil der Root-Logger so nie ohne Handler ist, legt
  `logging.warning(…)` keinen `StreamHandler` über `basicConfig` an. `tame_libraries(log)` ersetzt ihn während eines
  Laufs durch den `_DiscardingHandler` des Logs; `untame_libraries()` entfernt nur diesen und setzt den
  `_GuardHandler` wieder ein, statt den Root-Logger leer zu lassen. Gleiches gilt für Bibliotheken, die nach dem
  Laufende noch loggen (Shutdown, `atexit`).
- Feste `location` (Codex-Review Runde 2, OC-R4): eine Funktion je Art in `output/errors.py`, von Wächter- und
  Laufkanälen gleich benutzt (ersetzt `_location_from_logger_name` und die Bildung in `_show_warning`):
  - `logger_location(name)`: erstes Segment (`name.split(".")[0]`) in `KNOWN_LOGGERS` = {eigene Pakete `upb_sync`,
    `upb_sync_core`, `upb_sync_util`, `upb_sync_encode_videos`, `upb_sync_calendar_sync`, `httpx`, `httpcore`, `h11`,
    `yt_dlp`, `urllib3`, `charset_normalizer`, `bs4`, `yaml`, `asyncio`, `concurrent`, `py`, `root`} →
    `<segment>:log`, sonst `other:log`; der Rest des Namens geht nie hinaus.
  - `warning_location(category)`: `category.__module__ == "builtins"` und `category.__name__` in der Liste der
    eingebauten Warnungsklassen (`Warning`, `UserWarning`, `DeprecationWarning`, `PendingDeprecationWarning`,
    `SyntaxWarning`, `RuntimeWarning`, `FutureWarning`, `ImportWarning`, `UnicodeWarning`, `BytesWarning`,
    `ResourceWarning`, `EncodingWarning`) → `builtins:<Name>`, sonst `other:warning`.
  - `channel_location(exc)` (Codex-Review Runden 3 und 4; für alle Hook-Kanäle: `excepthook`,
    `threading.excepthook`, `unraisablehook`, vor, im und nach dem Lauf): innerster Frame,
    `name = frame.f_globals.get("__name__")`; nur das erste Segment, wenn `name` ein `str` ist und dieses Segment in
    `KNOWN_LOGGERS` steht → `<segment>:exception`, sonst `other:exception`. Kein Modulpfad, kein Funktionsname,
    keine Laufzeitprüfung (sie beweist kein Vertrauen: Runde 3 `exec` mit gefälschtem `__name__`, Runde 4 eingesetztes
    Modul `upb_sync_core.SYNTHETIC_MODULE_SECRET` in `sys.modules`).
  - `location_of(exc)` der Fangstellen im Code (heute `module:function`, D66): Kandidat ist
    `f"{frame.f_globals.get('__name__')}:{frame.f_code.co_name}"` des innersten Frames. Ausgegeben wird er nur, wenn
    er in `KNOWN_LOCATIONS` steht, sonst `channel_location(exc)`. `KNOWN_LOCATIONS` ist ein `frozenset`-Literal in
    `packages/core/src/upb_sync_core/output/locations.py`, erzeugt von `scripts/dev/generate_locations.py` aus
    `packages/*/src` und `services/*/src` per `ast`: je Datei der Modulname aus dem Pfad unter `src/`
    (`__init__.py` → Paketname), dazu `<module>` und jeder Name eines `FunctionDef`/`AsyncFunctionDef` auf jeder
    Tiefe (Methoden und verschachtelte Funktionen eingeschlossen), `<lambda>` bei `Lambda`, `<genexpr>` bei
    `GeneratorExp`. Damit ist jede mögliche Ausgabe eine im Repository versionierte Zeichenkette aus dem eigenen
    Quelltext; ein eingeschleustes Modul oder `exec` kann höchstens ein schon gelistetes Paar treffen. Skripte unter
    `services/*/scripts` laufen als `__main__` und sind nicht gelistet (ihre Fangstellen nutzen feste Literale).
    Die festen `location=`-Literale im Code bleiben.
  - Test `tests/test_locations.py`: `generate_locations.collect(root)` über den aktuellen Baum == `KNOWN_LOCATIONS`
    (kein Drift; Meldung nennt fehlende und überzählige Paare); jedes feste `location=`-Literal im Code erfüllt die Grammatik
    von `location`; `generate_locations.py --check` ist Teil der Suite, `--write` erneuert die Datei.
- Architekturtest (`tests/test_architecture.py`, Codex-Review Runde 2): Im eigenen Code (`packages/*/src`,
  `services/*/src`, `services/*/scripts`) kein `sys.stderr.write`, `print(…, file=sys.stderr)`, `os.write(2, …)`,
  `traceback.print_*`, `logging.StreamHandler`, `logging.basicConfig`,
  `faulthandler.enable` außer in `output/log.py` (Kompaktzeile), `output/console.py` und `validate_env.emit`; einzige weitere
  Ausnahme ist die feste Zeile von `initialize-storage` (reines String-Literal, im Test benannt).
  Prüfung über `ast`, nicht über Textsuche.

## 7. Tests (Pflicht → Test, Test zuerst)

Kill-Modell wie `services/sync/tests/sources/panda/test_placement_kills.py` und `tests/helpers/kills.py`
(user-decisions): jede mutierende Dateioperation und jedes State-Speichern ist ein Kill-Punkt; nach dem Kill zwei
Folgeläufe; Endstand gleich dem Lauf ohne Kill. Secret-Prüfung mit `helpers.secret_scan` (roh, Base64, Hex,
URL-kodiert) über `data/`, `logs/` (rekursiv, auch `logs/<dienst>/`), `state/`, stdout und stderr.

| # | Pflicht | Ort | Nachweis |
|---|---|---|---|
| OC1 | Prüfungen | `packages/core/tests/test_env_checks.py` | `SYNC_SEMESTERS`: fehlt, `1`, `2`, `99` gültig; `""`, `0`, `00`, `01`, `100`, `-1`, ` 1`, `1 `, `1.0`, `abc`, `١` ungültig. `SYNC_EXTRA_COURSES`: fehlt, `""`, `7`, `12,345`, 50 IDs gültig; `0`, `12,`, `,12`, `12,,13`, `12 ,13`, `12, 13`, `12,12`, 51 IDs, 19 Ziffern, `1e3` ungültig. Regeltexte ohne Wert; `course_selection` liefert `(1, frozenset())` ohne Variablen |
| OC2 | `validate-env` | `services/util/tests/test_validate_env.py`, `tests/test_env_values_never_written.py` | OK-/ERROR-Zeilen für beide Namen, Exit 4 bei Fehler, Zusammenfassung; CS19 mit den neuen Variablen grün |
| OC3 | Lesen in `upb-sync` | `services/sync/tests/test_cli.py`, `test_start_sync.py` | ungültiger Wert → Exit 4 `invalid_call` ohne Log und Request, auch mit `--source panda`; gültige Werte erreichen `PandaSource` auch bei expliziten Argumenten; `--help` nennt beide |
| OC4 | Fenster | `services/sync/tests/sources/panda/test_semester.py` | Tabelle mit `today` 2026-11-05 (WS2026-27): N=1 → WS2026-27 ja, SS2027 ja, SS2026 nein, `inprogress` SS2026 ja, `unassigned` ja, Zusatz SS2025 ja; N=2 → SS2026 ja, WS2025-26 nein; N=3 → WS2025-26 ja. Grenzen ohne Uni-Web: 2027-03-31 → WS2026-27, 2027-04-01 → SS2027; mit Grenzen aus Uni-Web, die abweichen; Jahreswechsel; Uhrzeit 23:30 UTC am 31.03. (Europe/Berlin schon 01.04.) |
| OC5 | Lauf | `services/sync/tests/sources/panda/test_run_panda.py` (Mock zählt Requests) | Kurs außerhalb: kein `core_courseformat_get_state`, keine Kursseite, keine Datei-Requests, je Kurs eine `outside_window`-Zeile; Zusatzkurs aus altem Semester wird abgerufen und liegt unter seinem Semester; unbekannte Zusatz-ID → eine `course_unknown`-Zeile mit `step=extra_course`, Exit 0, Bereiche wie ohne sie; unvollständige Kursliste → keine solche Zeile; Pilot (`--course`) auf Kurs außerhalb → abgerufen, Zusatzkurse nicht; Zusatzkurs mit Lehrendenrolle → übersprungen wie bisher; `runs[-1].scope == "full"` ohne Auswahl |
| OC6 | Bestand bleibt | wie OC5 | zweiter Lauf, in dem ein vorher abgerufener Kurs aus dem Fenster fällt (Uhr verstellt bzw. N verkleinert): Kursordner, `state.json`-Einträge des Kurses, `state/events/course-<id>.json`, `events.json` byte- und mtime-gleich; ICS-Termin dieses Kurses nirgends geschrieben; nichts gelöscht |
| OC7 | Vorlage | `tests/test_template_env.py` | `template_findings` auf echter Vorlage und Compose → leer; Pflichtmenge `{IMT_USER, IMT_PASS}`; Selbsttests mit veränderten Kopien je Befundart: fehlende Variable, verwaiste Variable, optionale einkommentiert, Pflicht auskommentiert, falscher Standard, zwei Standards in Compose, Zuweisung ohne Erklärung, Variable nur in `user:` oder `command:`, Ausdruck ohne Standard; abweichender, aber gültiger Standard (OC-R2): Compose `${VIDEO_THREADS:-1}` bzw. `${SYNC_UID:-1001}` bei unveränderter Vorlage, Vorlage `# VIDEO_PRESET=medium`, `DEFAULTS["SYNC_SEMESTERS"] = "2"` (monkeypatch) → je ein Befund. Dazu `packages/core/tests/test_env_checks.py`: jede Prüfung und jeder Dienstleser liefert für fehlende Variable und für `DEFAULTS[NAME]` dasselbe Ergebnis bzw. denselben Wert |
| OC8 | Erkennung | `packages/core/tests/storage/test_paths.py` | ja: `00 Intro`, `01_Certificates2`, `03-TLS`, `1. Einführung`, `7`, `12–Teil`; nein: `3D-Druck`, `2026 Rückblick`, `Exercise 04`, `١ Intro` (nicht ASCII) |
| OC9 | Gruppenregel | `services/sync/tests/sources/panda/test_writing.py` | Struktur nach B6 → Kursordner `General`, `03 TLS`, `02 Certificates`, `01 Certificates`, `00 Intro & Intro Crypto`; gemischte Aktivitäten behalten `NN `; Abschnitt 0 nummeriert → zählt mit; Ausnahme nur auf Kursebene und nur für Position 1; Unterabschnitt-Gruppe; genau ein zählendes Element → mit Präfix; Labels zählen nicht; zwei gleiche Namen `01 Slides` → `01 Slides`, `01 Slides (2)` nach ID; Gleichheit nach Casefold/NFC; von fremdem Manifest-Eintrag gehaltener Name → nächster Zähler; Kürzen mit Grenze 64 unverändert |
| OC10 | Wechsel ohne Neuladen | `test_writing.py`, `test_run_panda.py` | Lauf 1 mit Präfix, Lauf 2 alle nummeriert → Ordner umbenannt, 0 Downloads, SHA-256 gleich, `state.files`, `manifest`, `manifest.reviews` nachgetragen, `review-<k>/` und `my-submission/` mitgezogen, offener Kodierauftrag folgt; Lauf 3 mit neuem Element ohne Nummer → zurück; Kettentausch: Element Y heißt jetzt `02 Intro`, den Namen hielt bisher X (`02 Intro` mit Präfix) |
| OC11 | Kill beim Wechsel | `services/sync/tests/sources/panda/test_placement_kills.py` | Szenarien aus OC10 (beide Richtungen, Kettentausch, Unterabschnitt): Kill an jedem Rename, jedem State-Speichern, beim Schreiben und Entfernen von `placement.json` → zwei Folgeläufe; Endstand wie ohne Kill, keine `.tmp-move-*`, kein Journal, kein `path_invalid`, keine Datei verloren, kein P7 |
| OC12 | Golden | `services/sync/tests/test_storage_golden.py` | bestehender Snapshot unverändert (Fixtures ohne Eigennummerierung); neuer Fall mit B6-Struktur |
| OC13 | Konsolendatei | `packages/core/tests/output/test_console.py` | Pfad und Name; Datumswechsel um 00:00 UTC (falsche Uhr); 4-MiB-Grenze → genau eine `console_truncated`, danach nichts; Rotation: entfernt nur `console-<datum>.log` älter als 14 Tage im eigenen Ordner, lässt fremde Namen, andere Ordner, Unterordner und Symlinks (Ziel unberührt) stehen; Ordner oder Datei als Symlink → `console_unavailable`; nicht beschreibbar, `ENOSPC`, `EIO` (injiziert) → eine `console_unavailable` auf stderr, Rückgabe normal; zwei Prozesse schreiben je 10 000 Zeilen gleichzeitig → jede Zeile genau einmal und unzerteilt |
| OC14 | Gleich stderr | `services/sync/tests/test_cli.py`, `test_start_sync.py`, `services/encode-videos/tests/test_encoding_service_process.py`, `services/calendar-sync/tests/test_service_process.py`, `services/util/tests/test_validate_env.py` | je Einstieg als Unterprozess, auch Startfehler vor dem Log, `calendar_disabled`, Signal vor dem Log: Zeilen der Konsolendatei ohne Zeitstempel == stderr-Zeilen; `initialize-storage` legt nichts unter `logs/` an |
| OC15 | Secrets in Konsole | `services/sync/tests/secret/test_channels.py`, `services/calendar-sync/tests/test_channels.py`, `tests/test_env_values_never_written.py`, neu `tests/test_console_secrets.py` | synthetische Secrets (Passwort, Cookie, `sesskey`, Export-`authtoken` in URL-Query, `DAV_PASSWORD`) in: Ausnahme in `upb-sync-start` vor jedem Log, in `upb-sync` vor dem Öffnen des Logs, in einem Thread, in `__del__` (unraisable) mit einem `httpx.Request` mit Secret-Query als Objekt, beim Beenden des Interpreters; `warnings.warn` mit Secret vor und nach `install_error_channels`; `ResourceWarning` einer offenen Datei, deren Pfad das Secret enthält; `logging.warning`/`logging.getLogger("httpx").error` mit dem Secret in Nachricht und Argumenten vor dem Lauf, während des Laufs, nach `untame_libraries` und in einer `atexit`-Funktion beim Beenden, auch nach `logging.lastResort = None` und ohne vorherigen Handler (Reproduktion OC-R1: nur Kanäle ersetzt → Fund; mit `install_guards` → nur `library_log`); Root-Logger hat nach dem Lauf genau den `_GuardHandler`; Secret im Loggernamen (`logging.getLogger("httpx.<secret>")`, `getLogger("<secret>")`), in Name und `__module__` einer eigenen Warnungsklasse und im `__name__` der Globals einer Funktion, die eine Ausnahme wirft (`exec` mit gefälschtem `__name__`); Reproduktion Runde 3: `exec("def SYNTHETIC_EXCEPTION_SECRET():\n raise ValueError()", {"__name__": "upb_sync_core.output.log"})` mit Aufruf über Hook-Kanal und über eine Fangstelle → in beiden Fällen `upb_sync_core:exception` (nur das bekannte erste Segment), nie der Funktionsname; mit `__name__` = `<secret>.x` → `other:exception`; Runde 4: `name = "upb_sync_core.SYNTHETIC_MODULE_SECRET"`, `sys.modules[name] = types.ModuleType(name)`, `exec("def fail():\n raise ValueError()", vars(module))`, Aufruf über Hook-Kanal und über eine Fangstelle → in beiden Fällen `upb_sync_core:exception`, weder `SYNTHETIC_MODULE_SECRET` noch `fail`; dasselbe mit einem Modulnamen, der ein gelistetes Modul ersetzt, und einer nicht gelisteten Funktion → `upb_sync_core:exception`; jede Ausgabe von `location_of` liegt in `KNOWN_LOCATIONS` ∪ {`<segment>:exception`, `other:exception`} (Eigenschaftstest über zufällige Namen); auch nicht `upb_sync_core.output.log:…`; Gegenprobe: echte Ausnahme in einer gelisteten Funktion eines eigenen Moduls → im Hook-Kanal nur `<erstes Segment>:exception` (z. B. `upb_sync_core:exception`, kein Modulpfad), an der Fangstelle das gelistete Paar `<modul>:<funktion>` aus `KNOWN_LOCATIONS`; gefälschter Name außerhalb der Wurzeln (`upb_sync_x.y`, `upb_syncx`) → nicht validiert, je vor dem Laden der Zugangsdaten (leeres Register) und im Lauf → nur `other:log`, `other:warning`, `other:exception` bzw. die gekürzte bekannte Form (OC-R4, Probe `location=httpx.SYNTHETIC_LOGGER_SECRET:log`); Architekturtest nach §6.3 mit einer Positiv- und einer Negativdatei; Secret als Wert eines Logfelds → in stdout, stderr und allen Dateien unter `logs/` keine Variante, stattdessen `internal_error`, `python_warning` bzw. `secret_filtered`; `validate-env` mit `IMT_PASS` = `IMT_PASS…` (Name als Teil des Werts) → Zeilen gefiltert, kein Wert, Exit-Code wie ohne Filter |
| OC16 | Compose | `tests/test_compose_contract.py`, `services/util/tests/test_validate_env.py` | `validate-env` hat genau das Volume `logs`, `user` gleich dem Ausdruck von `sync` und sonst wie CS18; als root bzw. mit fremdem Eigentümer von `logs/` keine Datei, `console_unavailable`, Exit-Code unverändert; Override-Vorlage bindet `logs/` für `validate-env`; `initialize-storage` unverändert; `SYNC_SEMESTERS`, `SYNC_EXTRA_COURSES` nur bei `sync` und `validate-env`, mit gleichem Ausdruck; Util-Image setzt `SYNC_ROOT` |

## 8. Schritte (Test zuerst; je Schritt ein Conventional Commit)

| # | Schritt | Prüfung → erwartet |
|---|---|---|
| 0 | Dieses Doku-Delta (Paket `operator-config-spec`) → unabhängiges Review (Codex, D71) → Freigabe nach D71; Merge von `feat/user-decisions` abwarten, Basis neu setzen | Review ohne high/critical |
| 1 | `feat(config): check SYNC_SEMESTERS and SYNC_EXTRA_COURSES` (§3.1; OC1–OC3, OC16 Teil) | `uv run pytest packages/core/tests/test_env_checks.py services/util/tests services/sync/tests/test_cli.py services/sync/tests/test_start_sync.py tests/test_compose_contract.py tests/test_env_values_never_written.py -q` grün |
| 2 | `feat(panda): sync only the semester window and the extra courses` (§3.2–§3.4; OC4–OC6) | `uv run pytest services/sync/tests/sources -q` grün |
| 3 | `docs(config)!: mark required and optional variables in template.env` (§4; OC7) | `uv run pytest tests -q` grün |
| 4 | `feat(storage): drop the NN prefix in folders with their own numbering` (§5; OC8–OC12) | `uv run pytest packages/core/tests/storage services/sync/tests -q` grün |
| 5 | `fix(output): route every error channel through the allowlist from the first line` (§6.3; OC15 Teil Kanäle) | `uv run pytest packages/core/tests/output services/sync/tests/secret services/calendar-sync/tests -q` grün |
| 6 | `feat(output): mirror the checked console output to logs/<service>/` (§6.1, §6.2; OC13–OC16) | `uv run pytest -q` grün |
| 7 | `docs: describe the semester window, the template layout, own numbering and console files` (README: Betrieb, Ablage, Logs; spec-Status) | `check-contracts` 0; `tests/test_contract_docs.py` grün |
| 8 | Abnahme: volle Suite, Docker-Abnahme durch einen Subagenten (§10), unabhängiges Codereview (D71) | §10 |

## 9. Risiken

| # | Risiko | Gegenmaßnahme |
|---|---|---|
| R1 | Mit dem Standard 1 aktualisiert der Sync Kurse älterer Semester nicht mehr (heute ruft er alle ab, B1) | im Abschluss und README genannt; `SYNC_EXTRA_COURSES`, `SYNC_SEMESTERS`; nichts wird gelöscht (D172 bis AP G) |
| R2 | Falsche Semesterzuordnung (SS-Kürzel offen, O7; `startdate` außerhalb) legt einen laufenden Kurs vor das Fenster | `inprogress` bleibt drin; je Kurs eine `outside_window`-Zeile; Zusatzkurs als Ausweg |
| R3 | Ein später wieder aufgenommener Kurs erhält vergangene Monatsansicht-Daten nicht nachträglich | wie eine neue Einschreibung heute; ICS (−5 bis +365 Tage) und HTML-Daten der Kursseite decken das Wesentliche |
| R4 | Ein Gruppenwechsel benennt viele Ordner um; Syncthing sieht Verschiebungen | Mindestzahl 2, Ausnahme Abschnitt 0; Verschieben statt Neuladen; Journal (OC11) |
| R5 | Ein Titel mit führender Zahl ohne Nummerierungsabsicht (`10 Tipps`) | wirkt nur, wenn alle Elemente der Gruppe so beginnen |
| R6 | Konsolendateien füllen das Volume `logs` | 4 MiB je Datei, 14 Tage, vier Dienste: höchstens etwa 224 MiB |
| R7 | `validate-env` kann beim ersten Start vor der Initialisierung nicht schreiben; ein unbrauchbarer `SYNC_UID`/`SYNC_GID` lässt Docker schon den Start des Containers abbrechen, ohne Zeile von `validate-env`, und Docker gibt den ungeprüften Wert womöglich wieder (OC-R5) | `console_unavailable` nur auf stderr, Exit-Code unverändert; Rest nach D175 (4): nur in Dockers Ausgabe beim Operator, die Anwendung speichert nichts, setzt Fehlkonfiguration voraus; README „nur Zahlen“; Docker-Abnahme mit Markerwert hält fest, was Docker ausgibt |
| R8 | Die neuen Kanäle verbergen Details echter Fehler | wie heute `internal_error` mit `location`; Tests zeigen die Stelle |
| R9 | Ein späteres AP G löscht durch ein verkleinertes Fenster viele Kurse auf einmal | Vorgaben aus D172 (Schutzregel nach H2, nur nach vollständiger Kursliste ohne Auswahl) |
| R10 | Konflikte mit `feat/user-decisions` | Umsetzung erst nach dessen Merge, Basis neu |

## 10. Definition of Done

- `uv run pytest -q` grün ohne Netz; jede Zeile OC1–OC16 hat einen Test; `check-contracts` 0.
- Docker-Abnahme durch einen Subagenten, Root nimmt ab, ohne Uni-Verkehr (Docker-outside-of-Docker: keine
  Bind-Mounts von Containerpfaden, nur benannte Volumes eines eigenen Compose-Projekts, kein globales Prune):
  - frische Volumes, synthetische `.env` aus der Vorlage mit nur `IMT_USER`/`IMT_PASS` einkommentiert: `validate-env`
    besteht, erster Start ohne Konsolendatei von `validate-env` (`console_unavailable` in `docker compose logs`),
    zweiter Start mit `logs/validate-env/console-<datum>.log`;
  - `encode-videos` mit ungültigem `VIDEO_PRESET`: `Restarting`, alle Startzeilen in einer Konsolendatei, Größe
    begrenzt;
  - `calendar-sync` aus: `calendar_disabled` in `logs/calendar-sync/console-<datum>.log`;
  - `docker compose run --rm sync --source uni-web` gegen einen Mock ohne Netz bzw. mit `network_mode: none`
    (Netzfehler erwartet): Zeilen aus `docker compose logs sync` ohne Präfix = Zeilen der Konsolendatei ohne
    Zeitstempel; Dateien gehören `SYNC_UID:SYNC_GID`; Root-Dateisystem schreibgeschützt;
  - `SYNC_SEMESTERS=0` → `validate-env` stoppt mit `[validate-env] ERROR SYNC_SEMESTERS: …`;
  - eigenes Compose-Projekt mit `SYNC_UID=1234`, `SYNC_GID=1234` (OC-R3): erster Start mit frischen Volumes →
    `validate-env` läuft als 1234:1234 (`docker compose ps`/Inspect des beendeten Containers), keine
    Konsolendatei, `console_unavailable`; nach `initialize-storage` zweiter Start →
    `logs/validate-env/console-<datum>.log` gehört 1234:1234, Modus 0640; `logs/` enthält keinen root-eigenen
    Eintrag; `SYNC_UID=0` → `validate-env` meldet `ERROR SYNC_UID`, schreibt nichts, `initialize-storage` startet
    nicht; `SYNC_UID=abc` → Compose bricht ab, kein Dienst startet;
  - OC-R5: `SYNC_UID` bzw. `SYNC_GID` = synthetischer, als sensibel markierter Wert (`SENSITIVE-MARKER-<16 hex>`, frisch
    erzeugt, kein echtes Secret): `docker compose up -d` → kein Dienst startet; die Abnahme hält fest, ob und wo der
    Marker erscheint (Compose-Ausgabe, `docker inspect` `.State.Error` des Containers, `docker compose logs`, Docker
    Events) und dass er in keinem Volume (`data`, `logs`, `state`) und in keiner Datei des Projekts steht
    (`helpers.secret_scan`-Varianten). Das Ergebnis geht in den Abschluss und, falls Docker ihn wiedergibt, als
    Rest in README und D175.
- Live-Check durch den Nutzer (Anleitung im Abschluss): L-OC1 Lauf mit Standard → nur Kurse des aktuellen Semesters
  (plus `inprogress`) im Log abgerufen, ältere mit `outside_window`; L-OC2 ein Zusatzkurs → abgerufen; L-OC3
  „Real World Crypto Engineering“ → Abschnittsordner ohne `NN `; L-OC4 nach dem Lauf liegen alle Dienstausgaben unter
  `logs/<dienst>/`, ohne Export.
- Unabhängiges Codereview (D71) ohne high/critical.

## 11. Entschiedene und offene Fragen

- Entschieden (Nutzer 2026-11-05): die Regel der Vorlage (D173); Wünsche in D170, D171, D175 im Grundsatz.
- Provisorisch (Root, nachträglich vorzulegen): Namen und Semantik von D170 und D171, darunter „unbekannte
  Zusatz-ID nur Warnung“; D172 Empfehlung A; D174 B samt Ausnahme Abschnitt 0 und Mindestzahl 2; D175 B statt
  Wrapper samt Grenzen 4 MiB und 14 Tage.
- Offen: Braucht der Intent einen Nachtrag („Behalten wird das aktuelle Semester; Ausnahme je Kurs per Datum“ →
  Fenster und Zusatzkurse)? Bleibt `config/kurse.yaml` mit `behalten_bis` (spec §5.4 Zeile 2) neben
  `SYNC_EXTRA_COURSES` nötig, obwohl es heute weder Datei noch Leser gibt?

## Abschluss

Wird von der Umsetzung vor der letzten Gate-Runde ausgefüllt: Auftrag (Plan-Commit), Basis-Commit, Commits,
Review-Runden mit Befunden, Abnahme (Suite, Docker), Nutzerentscheidungen, Übergabe an AP G (D172).
