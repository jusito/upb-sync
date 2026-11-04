# Plan english-contracts: Außenverträge englisch (Paket 2b)

Status: Entwurf 2026-11-04, Freigabe nach D71 · Paket 2b der Reihenfolge Medien-zweistufig → Englisch
(2a intern auf `main` dbfee4f, 2b Außenverträge) → Betrieb und Diagnose (Paket 3) → Lesbarkeit (Paket 4) →
Test-Reviews · Grundlage: [decisions.md](../decisions.md) D48, D57, D64–D74 und D68 („code and file names
should be english not german“; „Ja umbenennen, nein kein legacy support, das nutze nur ich“), D75–D80
(Ausformungen dieses Plans), [spec.md](../spec.md) §6, §7, §8 · Vorschlagsliste:
`.local/agents/english-names-contracts.md` (Codemod-Bericht 2a).

**Namensstand in diesem Plan:** Alte Namen stehen so, wie sie auf `main` dbfee4f heißen. Die neuen Namen
gelten ab dem Umsetzungscommit aus §8 Schritt 3. Dieser Plan ist zusammen mit `docs/decisions.md` die
einzige Doku, in der alte Namen dauerhaft stehen bleiben (§6.5).

## 1. Ziel und Abgrenzung

**Ziel:** Jeder Name, den ein Operator, ein Skript oder ein Agent außerhalb des Codes sieht oder setzt,
ist englisch: Env-Variablen, CLI-Optionen, Compose-Namen und Containerpfade, Log-Felder und Log-Werte,
F-Bericht, Fehlercodes, Hilfetexte und Meldungen. Alte Namen werden nicht gelesen (D68, kein Übergang).
Wo ein vergessener alter Name den Lauf still erweitern oder Abgaben an einen zweiten Ort lenken würde,
bricht der Start mit Exit 4 und einem festen Hinweis ab (D77). Die Umbenennung läuft mechanisch über eine
Erweiterung des Codemods aus 2a; ein Test hält Positivliste, Fehlerkatalog und Spec gleich.

**Nicht in diesem Paket (D76):**

- Alles unter `state/`: Schlüssel von `state.json` und `kodierdienst.json`, Dateinamen (`state.json`,
  `kodierdienst.json`, `.sperre`, Teil- und Rohdateien) und die Hash-Domänen `vimp-inhalt-v1` und
  `youtube-quellinhalt-v1`. Kommt gebündelt mit Paket 4 (eine Migration).
- Ablage-Inhalte: Datei- und Ordnernamen unter `data/` (`termine.json`, `kurs.json`, `allgemein/` …),
  Feldnamen von `termine.json` und das Innere von `submissions/` (bisher `abgaben/`). Paket 4 (D69).
- Schlüssel und Werte in der Regeldatei (`regeln`, `typ`, `beginn` …), weil sie in `termine.json` fließen.
  Nur der Dateiname ändert sich (§3.3). Paket 4.
- Interne Stringwerte, die weder geloggt noch ausgegeben werden: Bereichsnamen (`panda:kurs:<id>`,
  `uni-web:tabelle` …), `Subsource`-Werte (`panda-monatsansicht` …), Inventarstatus (`gesperrt`),
  Exception-Texte (`"State-Schema"`), `repr`-Texte. Sie sind mit State-Schlüsseln und Ablage-Namen
  verflochten (`abrufe`-Schlüssel, Inventarschlüssel `kurs-<id>`). Paket 4.
- Prosa: README, Spec, Pläne und Kommentare in `template.env` bleiben deutsch (D68, D80).
- Regel-IDs der Request-Policy (`P1` … `Y3`), Quellnamen `panda`, `paul`, `uni-web`, Dienst- und
  Einstiegsnamen, `IMT_USER`, `IMT_PASS`, `SYNC_UID`, `SYNC_GID`, `PANDA_DRY_RUN`,
  `PANDA_VIDEO_MAX_MIB`, `PANDA_ROOT`, `VIDEO_PRESET`, `VIDEO_THREADS` (schon englisch oder sprachneutral).
- Neue Felder und Codes aus Paket 3. Sie sind dort schon englisch geplant; Paket 3 setzt nach 2b um und
  nutzt die neuen Namen (Nachtrag in [ops-diagnostics](ops-diagnostics.md)).

## 2. Annahmen

**Beobachtung** (Code und Doku auf dbfee4f, gelesen 2026-11-04, ohne `.env`, Logs oder Ablage):

- B1 `output/errors.py` hat 110 Codes, nicht rund 102. Neun sind schon englisch (`policy_url`,
  `policy_schema`, `policy_port`, `policy_host`, `login_limit`, `redirect_limit`, `paul_version`,
  `youtube_version`, `ffmpeg_timeout`). Die Membernamen sind seit 2a englisch (`CREDENTIALS_MISSING`).
- B2 `RUN_ABORTED = "lauf_abgebrochen"` markiert gesperrte Requests nach einem Laufabbruch durch
  Loginfehler oder Passwortablauf (`net/policy.py`, `sources/paul.py`, `sources/uni_web.py`). Paket 3
  plant `run_aborted` neu für den Signalabbruch (D72). Eine 1:1-Übersetzung kollidiert (D79).
- B3 `output/log.py`: `CHECKER` hat 16 Felder plus `zeit` und `lauf`; Stufen `info`, `warnung`,
  `fehler`; Kompaktformat `[panda-sync][INFO|WARN|ERROR] feld=wert …`. Tests loggen streng
  (`strict=True`, `tests/conftest.py`): Ein unbekanntes Feld wirft dort.
- B4 Fehlercodes stehen persistent nur in `state/kodierdienst.json` (`verworfen[].fehler`,
  `wiederholungen{}.fehler`, geprüft gegen den Katalog in `storage/state.py`). Ein ungültiger Dienststand
  gilt heute als fehlend; der Dienst beginnt dann mit neuer Epoche (`load_service_state`).
  `state.json` enthält keine Fehlercodes.
- B5 Compose reicht nur ausdrücklich gelistete Variablen in den Container. Nach einer Umbenennung in
  `compose.yaml` sieht der Container `PANDA_QUELLE` aus einer alten `.env` nicht mehr; der Sync liefe ohne
  Auswahl, also als Gesamtlauf über alle Quellen und Kurse.
- B6 Compose führt Volume-Listen nach Ziel zusammen. Ein Override mit altem Ziel `/srv/panda/abgaben`
  ergibt neben dem Bind ein neues leeres Volume unter `/srv/panda/submissions`; der Sync schriebe neue
  Abgabeordner dorthin. Der Nutzer betreibt laut Root ein Override gleich `compose.bind.yaml`.
- B7 Der Codemod (`scripts/dev/rename_to_english.py`) schützt Log-Schlüsselwörter (`protected_keywords`)
  und lässt Stringwerte unverändert. Er hat `[[strings]]` für Einzelfälle und `[keep]` für Datenschlüssel.
- B8 Mehrere alte Namen sind zugleich State-, `termine.json`-, Ablage-, Bereichsnamen- oder Seitentext-Werte
  (§3.11). Ermittelt per AST-Suche nach jedem alten Namen aus §3 als ganzem Literal in `src`, `scripts/runtime`
  und `tests` (2026-11-04, Review-Befund H1 nachgeprüft): etwa Ablage-Ordner `ankuendigungen`
  (`sources/panda/writing.py:117`, `sources/panda/announcements.py:101`), `termine.json`-Wert `unbekannt`
  (`events/model.py:207`, `:232`), Bereichsnamen-Teile `kurs`, `bewertungen`, `ankuendigungen`
  (`sources/panda/__init__.py:109` als Tupel, `:185` als f-String), `passwort` (PANDA-Loginseite,
  `sources/panda/session.py:96`).
- B8a `output/pilot_report.py` leitet Bereichstypen aus internen Bereichsnamen ab
  (`n.replace('-', '_')` für `kurs`, `bewertungen`, `ankuendigungen`, `termine-html`, Z. 23–24) und nutzt `fehler`
  für zwei Ziele: Log-Feld bzw. `bereiche[].fehler` (→ `error`) und Berichtsschlüssel (→ `errors`).
- B9 `.githooks/pre-commit` meldet `pass(word)?\s*[=:]` mit einem Wert ab sechs Zeichen.
- B10 Kennzahlen der PANDA-Termine werden aus `Subsource`-Werten abgeleitet
  (`'termine_'+subsource.replace('-','_')`); die `Subsource`-Werte bleiben bis Paket 4.
- B11 Es gibt keine Log-Fixtures unter `tests/fixtures/`; Tests erzeugen Logs selbst.

**Vermutung:**

- V1 Die `.env` des Nutzers enthält höchstens `PANDA_QUELLE` und `PANDA_KURS` als umbenannte Namen.
  Agenten lesen sie nicht; die Umstiegssperre (§4.2) fängt beides ab.
- V2 Die benannten Volumes des Nutzers sind ungenutzt (Bind über Override); ein neues Volume
  `submissions` braucht dort keine Datenkopie. **Vom Root vor der Umsetzung lesend zu prüfen**, ohne den
  Inhalt auszugeben (Review L4):
  1. `docker volume ls --format '{{.Name}}'` und nur auf das genaue Vorhandensein von `<projekt>_abgaben`
     prüfen. Fehlt es, ist V2 erfüllt und Schritt 2 entfällt (ein `docker run -v` würde das Volume anlegen).
  2. `docker run --rm --network none --user "<SYNC_UID>:<SYNC_GID>" -v <projekt>_abgaben:/v:ro
     --entrypoint find panda-sync:local /v -mindepth 1 -maxdepth 1 -printf x -quit`. Die Volume-Wurzel hat
     Modus `0750` für die Runtime-UID/GID; ohne `--user` scheitert `find` an den Rechten. Die Ausgabe ist
     höchstens ein `x`, nie ein Name. Auswertung: Exit 0 und leer → „leer“; Exit 0 und `x` → „nicht leer“;
     jeder andere Exit-Code → „unklar“, behandelt wie „nicht leer“, bis der Root den Grund geklärt hat.
  Ergebnis in `docs/decisions.md` festhalten; „nicht leer“ oder „unklar“ macht §5 Schritt 8 zur Pflicht
  (§11 F-C).

## 3. Zuordnung alt → neu

Die Tabellen sind vollständig für den Stand dbfee4f. `=` heißt unverändert. Sie gehen 1:1 in
`scripts/dev/english_contracts.toml` (§6); der Tabellentest (EC1) und `check-contracts` (EC3) prüfen,
dass Code und Tabelle übereinstimmen.

### 3.1 Env-Variablen (`.env`, Compose, Prozessumgebung)

| alt | neu | gesetzt von | Operator |
|---|---|---|---|
| `PANDA_QUELLE` | `PANDA_SOURCE` | `.env` → Compose `sync` | umbenennen, falls gesetzt |
| `PANDA_KURS` | `PANDA_COURSE` | `.env` → Compose `sync` | umbenennen, falls gesetzt |
| `PANDA_LAUF_ID` | `PANDA_RUN_ID` | `panda-live-check` für seinen Kindlauf | nichts |
| `PANDA_ZUGANG_DATEI` | `PANDA_CREDENTIALS_FILE` | direkter CLI-Aufruf ohne Compose | eigene Aufrufe |
| `PANDA_ZUGANG_FORMAT` | `PANDA_CREDENTIALS_FORMAT` | `compose.yaml` | nichts |

Werte: `PANDA_CREDENTIALS_FORMAT` `datei` → `file`, `operator-env` =. `PANDA_SOURCE` `panda`, `paul`,
`uni-web` =. `PANDA_COURSE` positive Zahl =.
Unverändert: `IMT_USER`, `IMT_PASS`, `PANDA_DRY_RUN` (`true`/`false`), `PANDA_VIDEO_MAX_MIB`, `PANDA_ROOT`,
`SYNC_UID`, `SYNC_GID`, `COMPOSE_FILE`, `VIDEO_PRESET`, `VIDEO_THREADS` (Paket 3), `YTDLP_NO_PLUGINS`
(intern gesetzt).

### 3.2 CLI

| Einstieg | alt | neu |
|---|---|---|
| `panda-sync`, `panda-start` | `--quelle panda\|paul\|uni-web` | `--source panda\|paul\|uni-web` |
| `panda-sync`, `panda-start` | `--kurs <courseid>` | `--course <courseid>` |
| `panda-live-check` | `--quelle`, `--kurs` | `--source`, `--course` |
| `panda-live-check` | `--bericht <logdatei>` | `--report <logfile>` |

Unverändert: `--dry-run`, `--help`, `initialize-storage --uid --gid`, `encode-videos` ohne Optionen,
Einstiegsnamen `panda-sync`, `panda-start`, `panda-live-check`, `initialize-storage`, `encode-videos`.
Argparse-Ziele folgen (`arguments.source`, `.course`, `.report`). Hilfetexte (`description`, `help`,
Epilog) werden englisch (D80); der Epilog nennt `PANDA_ROOT`, `PANDA_RUN_ID`, `PANDA_CREDENTIALS_FILE`.

### 3.3 Compose, Container und Dateien

| alt | neu |
|---|---|
| Volume `abgaben` (Docker: `<projekt>_abgaben`) | `submissions` (`<projekt>_submissions`) |
| Containerpfad `/srv/panda/abgaben` | `/srv/panda/submissions` |
| Wurzelordner `abgaben/` unter `PANDA_ROOT` (`cli.WRITABLE`, `storage.SUBMISSIONS`, `initialize_storage.PATHS`) | `submissions/` |
| Secret `uni_zugang`, Pfad `/run/secrets/uni_zugang` (`credentials.DEFAULT_PATH`) | `uni_credentials`, `/run/secrets/uni_credentials` |
| Config `fristen_regeln` | `deadline_rules` |
| Datei `config/fristen-regeln.yaml`, Ziel `/srv/panda/config/fristen-regeln.yaml` | `config/deadline-rules.yaml`, `/srv/panda/config/deadline-rules.yaml` |
| Dienstlog `logs/kodierung-<UTC>.log` (`Log.open_in(prefix=…)`) | `logs/encoding-<UTC>.log` |

Unverändert: Dienste `sync`, `encode-videos`, `initialize-storage`; Volumes `data`, `logs`, `state`;
Pfade `/srv/panda/data`, `/logs`, `/state`, `/config`; Image `panda-sync:local`; Lauflog
`logs/<UTC>.log`; Hostquellen in `compose.bind.yaml` (`./.local/export/abgaben` bleibt Sache des Hosts).

Python-Literale dieser Verträge (Review L2) sind ganze Literale und laufen über Regel 1 (§6.3):
`"abgaben"` in `cli.py:34` (`WRITABLE`), `storage/storage.py:29` (`SUBMISSIONS`) und
`scripts/runtime/initialize_storage.py:11` (`PATHS`) über `[values]`; `'config/fristen-regeln.yaml'` in
`sources/uni_web.py:92` und in Tests über `[paths]` (dieselbe Tabelle steuert `git mv` und das Literal);
`"/run/secrets/uni_zugang"` (`secret/credentials.py:14`) und Testdateinamen `uni_zugang` über `[compose]`.
Literale, die einen dieser Namen nur als Teil enthalten (f-Strings, zusammengesetzte Pfade), stellt die
Umsetzung nach Regel 4 von Hand um; `check-contracts` meldet sie als Teiltreffer.

### 3.4 Zugangsdatei im Format `file`

| alt | neu |
|---|---|
| Zeile `benutzer=…` | `user=…` |
| Zeile `passwort=…` | `password=…` |

Das Format `operator-env` liest unverändert `IMT_USER` und `IMT_PASS`.

### 3.5 Log-Felder (Positivliste) und Konsolenformat

| alt | neu | Wert (unverändert) |
|---|---|---|
| `zeit` | `time` | UTC-Zeitstempel |
| `lauf` | `run` | 16 kleine Hex |
| `stufe` | `level` | §3.6 |
| `quelle` | `source` | `panda`, `paul`, `uni-web` |
| `schritt` | `step` | Bezeichner |
| `regel` | `rule` | Regel-ID |
| `methode` | `method` | HTTP-Methode |
| `host` | = | bekannter Host |
| `ids` | = | Ganzzahlen |
| `status` | = | 100–599 |
| `dauer_ms` | `duration_ms` | Ganzzahl |
| `bytes` | = | Ganzzahl |
| `fehler` | `error` | Code aus §3.8 |
| `ort` | `location` | `modul:funktion` |
| `kennzahl` | `metric` | Bezeichner |
| `wert` | `value` | Zahl |
| `vergleich` | `comparison` | Bezeichner |
| `anzahl` | `count` | Ganzzahl |

Reihenfolge in JSON und Kompaktzeile bleibt (`time`, `run`, dann wie oben). Kompaktzeile:
`[panda-sync][INFO|WARN|ERROR] step=… error=…`, ohne `time`, `run`, `level`; die Labels bleiben.
`ort`-Fallback `unbekannt:unbekannt` → `unknown:unknown` (Regel 1). Der Modulfallback `"unbekannt"`
(`output/errors.py:149`, `output/log.py:244`) und `LogFieldInadmissible("unbekannt")` (`output/log.py:118`)
werden `"unknown"` nur von Hand (Regel 4), weil `unbekannt` zugleich `termine.json`-Wert ist (§3.11).

### 3.6 Log-Werte

**`level`:** `info` =, `warnung` → `warning`, `fehler` → `error`.

**`step`**, Sync:

| alt | neu | alt | neu |
|---|---|---|---|
| `lauf_start` | `run_start` | `lauf_ende` | `run_end` |
| `bereich_ende` | `area_end` | `netz_abschluss` | `net_completion` |
| `kette_beendet` | `chain_ended` | `ziel_nur_gelesen` | `destination_read_only` |
| `netz_kopf` | `net_head` | `netz_body` | `net_body` |
| `pruefe_data` | `check_data` | `pruefe_abgaben` | `check_submissions` |
| `pruefe_logs` | `check_logs` | `pruefe_state` | `check_state` |
| `pruefe_config` | `check_config` | `kurs_uebersprungen` | `course_skipped` |
| `initialisiere_speicher` | `initialize_storage` | (neu, §4.2) | `check_env` |

**`step`**, Medien und Kodierdienst:

| alt | neu | alt | neu |
|---|---|---|---|
| `medien_start` | `media_start` | `medien_vorbereitung` | `media_preparation` |
| `medien_download` | `media_download` | `medien_bestaetigung` | `media_confirmation` |
| `integritaet_abweichung` | `integrity_deviation` | `integritaet_wiederhergestellt` | `integrity_restored` |
| `kodierung_stand` | `encoding_state` | `kodierung_meldung` | `encoding_report` |
| `dienst_start` | `service_start` | `dienst_ende` | `service_end` |
| `dienst_fehler` | `service_error` | `dienst_wartet` | `service_waiting` |
| `auftrag_start` | `job_start` | `auftrag_uebernommen` | `job_taken_over` |
| `auftrag_verworfen` | `job_discarded` | `auftrag_wiederholung` | `job_retry` |
| `ffmpeg` | = | | |

**`step`**, ViMP, YouTube, Secretschutz:

| alt | neu | alt | neu |
|---|---|---|---|
| `vimp_playercomm_abruf` | `vimp_playercomm_fetch` | `vimp_registrierung` | `vimp_registration` |
| `vimp_quellenwahl` | `vimp_source_choice` | `vimp_medienpfad` | `vimp_media_path` |
| `vimp_dauer` | `vimp_duration` | `vimp_reg_medienkey` | `vimp_reg_media_key` |
| `youtube_erststatus` | `youtube_first_status` | `youtube_folgestatus` | `youtube_next_status` |
| `youtube_erstkopf` | `youtube_first_head` | `youtube_rangekopf` | `youtube_range_head` |
| `youtube_rangestatus` | `youtube_range_status` | `youtube_gesamtgroesse` | `youtube_total_size` |
| `youtube_teilzustand` | `youtube_part_state` | `youtube_body_zu_kurz` | `youtube_body_too_short` |
| `youtube_body_zu_lang` | `youtube_body_too_long` | `youtube_redirect_ressource` | `youtube_redirect_resource` |
| `youtube_redirect_ziel` | `youtube_redirect_destination` | `youtube_redirect_herkunft` | `youtube_redirect_origin` |
| `secret_pfad` | `secret_path` | `secret_struktur` | `secret_structure` |
| `secret_strom` | `secret_stream` | `secret_strom_abschluss` | `secret_stream_completion` |
| `secret_teil_resume` | `secret_part_resume` | `secret_teil_strom` | `secret_part_stream` |
| `secret_teil_abschluss` | `secret_part_completion` | `secret_dateieintrag` | `secret_file_entry` |

Unverändert: `vimp_embed`, `vimp_cmid`, `vimp_embed_status`, `vimp_sources`, `vimp_playercomm`,
`vimp_playercomm_status`, `vimp_reg_token`, `vimp_reg_query`, `youtube_encoding`, `youtube_range`,
`youtube_validator`, `youtube_redirect`, `youtube_redirect_location`, `youtube_redirect_limit`, `secret_json`.

**`metric`** (Kennzahlen und Bereichstypen in `area_end`):

| alt | neu | alt | neu |
|---|---|---|---|
| `aktivitaeten` | `activities` | `bestaetigte_dateien` | `confirmed_files` |
| `kodierung_ausstehend` | `encoding_pending` | `auftraege` | `jobs` |
| `termine_panda_ics` | `events_panda_ics` | `termine_panda_monatsansicht` | `events_panda_month_view` |
| `termine_panda_html` | `events_panda_html` | `termine_panda_aufgabenseite` | `events_panda_assignment_page` |
| `paul_pruefungen_<sem>` | `paul_exams_<sem>` | `paul_sitzungen_<jjjj>_<mm>` | `paul_sessions_<jjjj>_<mm>` |
| `uniweb_zeilen` | `uniweb_rows` | `exit_code`, `requests` | = |
| Bereich `quelle` | `source` | `kursliste` | `course_list` |
| `kursauswahl` | `course_selection` | `kodierung` | `encoding` |
| `kurs` | `course` | `bewertungen` | `grades` |
| `ankuendigungen` | `announcements` | `termine_html` | `events_html` |
| `termine_ics` | `events_ics` | `termine_monatsansicht` | `events_month_view` |
| `termine_schreiben` | `events_write` | `termine_bestand` | `events_inventory` |
| `termine_bestand_allgemein` | `events_inventory_general` | `schreiben` | `write` |
| `regeln` | `rules` | `pruefungen` | `exams` |
| `sitzungen` | `sessions` | `tabelle` | `table` |
| `fristen` | `deadlines` | `login` | = |

**`comparison`:**

| alt | neu | Herkunft |
|---|---|---|
| `schreibend` | `writing` | `run_start`; `dry_run` = |
| `vollstaendig`, `unvollstaendig`, `zurueckgestellt` | `complete`, `incomplete`, `deferred` | `AreaStatus` in `area_end` |
| `datei` | `file` | Medienart in `media_start`; `video`, `vimp`, `youtube` = |
| `dienst_aktiv`, `dienst_still`, `dienst_fehlt` | `service_active`, `service_silent`, `service_missing` | `encoding_state` |
| `auftrag_geaendert` | `job_changed` | Kodierdienst |
| `meldungen_verdraengt` | `reports_displaced` | `service_error` |
| `neu_laden` | `reload` | `job_discarded` |
| `ziel_belegt` | `destination_occupied` | `job_retry`; `signal` = |
| `variantenfund` | `variant_finding` | Secret-Strom |
| `offene_kodierung_grenze` | `open_encoding_boundary` | Secret-Strom |
| `variantenfund_und_kodierung_grenze` | `variant_finding_and_encoding_boundary` | Secret-Strom |

Unverändert: HTTPX-Klassen (`connect_error`, `read_timeout`, `transport_error` …) und Fehlercodes als
`comparison` in `encoding_report` (folgen §3.8).

### 3.7 F-Bericht (`panda-live-check`, JSON auf stdout)

| alt | neu | alt | neu |
|---|---|---|---|
| `quelle` | `source` | `ids` | = |
| `vollstaendig` | `complete` | `bereiche` | `areas` |
| `bereiche[].typ` | `areas[].type` | `bereiche[].zustand` | `areas[].status` |
| `bereiche[].fehler` | `areas[].error` | `requests` | = |
| `abgelehnt` | `rejected` | `ffmpeg.erfolgreich` | `ffmpeg.succeeded` |
| `ffmpeg.dauer_ms` | `ffmpeg.duration_ms` | `bestaetigte_dateien` | `confirmed_files` |
| `ausstehende_dateien` | `pending_files` | `…[].anzahl` | `…[].count` |
| `ressourcen` | `resources` | `bodytransfer`, `ram_spitze` | `body_transfer`, `ram_peak` |
| Wert `nicht_gemessen` | `not_measured` | `fehler` (Liste) | `errors` |
| `modus` (`dry_run`, `schreibend`) | `mode` (`dry_run`, `writing`) | `exit_code` | = |
| `wandzeit_ms` | `wall_time_ms` | `lauf` | `run` |
| `kodierung` | `encoding` | `kodierung.offen`, `.verworfen`, `.dienst` | `encoding.open`, `.discarded`, `.service` |

Die Kurzantwort bei ungültigem Aufruf oder internem Fehler heißt `{"complete": false, "errors": [...]}`.

### 3.8 Fehlercodes (110 auf dbfee4f, dazu 2 neue)

Regel (D75): neuer Wert = Membername in Kleinbuchstaben. Einzige Ausnahme: `RUN_ABORTED` heißt künftig
`RUN_HALTED` = `run_halted` (D79).

| alt | neu | alt | neu |
|---|---|---|---|
| `zugang_fehlt` | `credentials_missing` | `ungueltiger_aufruf` | `invalid_call` |
| `nicht_umgesetzt` | `not_implemented` | `interner_fehler` | `internal_error` |
| `verzeichnis_fehlt` | `directory_missing` | `verzeichnis_nicht_beschreibbar` | `directory_not_writable` |
| `verzeichnis_nicht_lesbar` | `directory_not_readable` | `lauf_abgebrochen` | `run_halted` |
| `login_fehlgeschlagen` | `login_failed` | `passwort_abgelaufen` | `password_expired` |
| `forum_praeferenz` | `forum_preference` | `secret_gefiltert` | `secret_filtered` |
| `secret_in_ausgabe` | `secret_in_output` | `secret_zu_kurz` | `secret_too_short` |
| `log_feld_unzulaessig` | `log_field_inadmissible` | `bibliothek_log` | `library_log` |
| `python_warnung` | `python_warning` | `policy_url` | = |
| `policy_schema` | = | `policy_port` | = |
| `policy_host` | = | `policy_methode` | `policy_method` |
| `policy_pfad` | `policy_path` | `policy_keine_regel` | `policy_no_rule` |
| `policy_verboten` | `policy_forbidden` | `parameter_unbekannt` | `parameter_unknown` |
| `parameter_doppelt` | `parameter_duplicate` | `parameter_fehlt` | `parameter_missing` |
| `parameter_wert` | `parameter_value` | `parameter_konflikt` | `parameter_conflict` |
| `sesskey_unzulaessig` | `sesskey_inadmissible` | `lang_unzulaessig` | `lang_inadmissible` |
| `body_ungueltig` | `body_invalid` | `batch_ungueltig` | `batch_invalid` |
| `header_unzulaessig` | `header_inadmissible` | `nur_als_redirect` | `only_as_redirect` |
| `rolle_fehlt` | `role_missing` | `kurs_zuordnung` | `course_attribution` |
| `a1_fehlt` | `a1_missing` | `herkunft_fehlt` | `origin_missing` |
| `login_limit` | = | `paul_sitzung` | `paul_session` |
| `ytdlp_aufruf_fehlt` | `ytdlp_call_missing` | `gesperrt_d42` | `blocked_d42` |
| `gesperrt_n27` | `blocked_n27` | `gesperrt_o6` | `blocked_o6` |
| `redirect_ziel_abgelehnt` | `redirect_destination_rejected` | `redirect_limit` | = |
| `netz_timeout` | `net_timeout` | `netz_fehler` | `net_error` |
| `antwort_zu_gross` | `response_too_large` | `abgaben_geschuetzt` | `submissions_protected` |
| `pfad_ungueltig` | `path_invalid` | `ics_ungueltig` | `ics_invalid` |
| `monatsansicht_unbekannt` | `month_view_unknown` | `zeitzone_unbekannt` | `timezone_unknown` |
| `datum_unlesbar` | `date_unreadable` | `termin_label_unbekannt` | `event_label_unknown` |
| `termin_zeit_abweichung` | `event_time_deviation` | `termin_mehrdeutig` | `event_ambiguous` |
| `termine_bestand_ungueltig` | `events_inventory_invalid` | `paul_login_formular` | `paul_login_form` |
| `paul_login_kette` | `paul_login_chain` | `paul_seite_unbekannt` | `paul_page_unknown` |
| `paul_version` | = | `paul_monat_fehlt` | `paul_month_missing` |
| `paul_datum_unbekannt` | `paul_date_unknown` | `paul_pruefungen_unbekannt` | `paul_exams_unknown` |
| `paul_pruefung_id_kollision` | `paul_exam_id_collision` | `ics_zeitzone` | `ics_timezone` |
| `uniweb_tabelle_unbekannt` | `uniweb_table_unknown` | `fristen_seite_unbekannt` | `deadlines_page_unknown` |
| `regeln_pruefen` | `rules_check` | `regeln_ungueltig` | `rules_invalid` |
| `regeln_fehlen` | `rules_missing` | `regel_bezug_fehlt` | `rule_reference_missing` |
| `semestergrenzen_ersatz` | `semester_boundaries_fallback` | `login_formular_unbekannt` | `login_form_unknown` |
| `passwort_laeuft_ab` | `password_expiring` | `sitzung_verloren` | `session_lost` |
| `seite_unerkannt` | `page_unrecognized` | `bericht_unvollstaendig` | `report_incomplete` |
| `kurs_unbekannt` | `course_unknown` | `kursliste_unvollstaendig` | `course_list_incomplete` |
| `struktur_abweichung` | `structure_deviation` | `rolle_lehrend` | `role_teaching` |
| `rolle_unklar` | `role_unclear` | `bewertung_unbekannt` | `grade_unknown` |
| `abgabe_unbekannt` | `submission_unknown` | `ankuendigungen_unbekannt` | `announcements_unknown` |
| `download_unvollstaendig` | `download_incomplete` | `download_antwort` | `download_reply` |
| `vimp_struktur` | `vimp_structure` | `youtube_extraktion` | `youtube_extraction` |
| `youtube_kein_format` | `youtube_no_format` | `youtube_version` | = |
| `sperre_fehlt` | `lock_missing` | `unterprozess_gesperrt` | `subprocess_blocked` |
| `ffmpeg_fehler` | `ffmpeg_error` | `ffmpeg_timeout` | = |
| `video_zu_gross` | `video_too_large` | `unterprozess_abgelehnt` | `subprocess_rejected` |
| `ablage_gesperrt` | `storage_blocked` | `ablage_schreibfehler` | `storage_write_error` |
| `rohquelle_geaendert` | `raw_source_changed` | `kodierung_absturz` | `encoding_crash` |
| `auftrag_verworfen` | `job_discarded` | `auftrag_wiederholung` | `job_retry` |
| `kodierdienst_fehlt` | `encoding_service_missing` | `kodierdienst_still` | `encoding_service_silent` |
| (neu, §4.2) | `env_renamed` | (neu, §4.2) | `directory_renamed` |

Paket 3 ergänzt danach `os_error` und `run_aborted` (D72, D74).

### 3.9 Weitere Ausgaben

- `initialize-storage` schreibt bei Fehlern die feste stderr-Zeile
  `{"level":"error","error":"directory_not_writable","step":"initialize_storage"}`.
- `Log.LogFieldInadmissible` trägt `unknown` statt `unbekannt` (nur im strengen Testmodus sichtbar).

### 3.10 Bleibt bewusst (Grund)

| Name | Grund |
|---|---|
| alle Schlüssel und Dateinamen unter `state/`, `.sperre`, `kodierdienst.json` | State-Migration in Paket 4 (D76) |
| `vimp-inhalt-v1`, `youtube-quellinhalt-v1` | Hash-Domänen persistenter Identitäten; nie ändern |
| Bereichsnamen, `Subsource`-Werte, Inventarschlüssel `kurs-<id>`, `allgemein-<sem>`, `stundenplan-<sem>` | intern, mit `abrufe` und Ablage verflochten; Paket 4 |
| Feldnamen und Werte in `termine.json`, Regeldatei-Inhalt, Ablage-Dateinamen | Paket 4 (D69) |
| Seitentexte, die der Parser erkennt (`passwort`, `kennwort`, `abgaben öffnen` …) | Inhalte von PANDA/PAUL, kein Vertrag |
| Regel-IDs, Quellnamen, Dienst- und Einstiegsnamen | sprachneutral bzw. schon englisch |

### 3.11 Kollisionen

Diese alten Namen haben neben ihrer Vertragsrolle eine zweite Rolle aus §3.10 oder eine testinterne
Bedeutung. Regel 1 ersetzt sie nie; sie ändern sich nur an Log- und Berichtsstellen (Regel 2) oder von Hand
(Regel 4). Ermittelt per AST-Suche (B8), Stand dbfee4f:

| Name | zweite Rolle (Beispielstelle) |
|---|---|
| `zeit` | `state.json` Lauf, `termine.json`, `kodierdienst.json` (`storage/state.py:277`, `events/model.py:173`) |
| `quelle` | `termine.json`-Feld (`events/model.py:178`) |
| `ort` | `termine.json`-Feld (`events/model.py:158`, `events/store.py:47`) |
| `fehler` | `kodierdienst.json`-Schlüssel (`storage/state.py:277`); in `pilot_report.py` zwei Ziele (B8a) |
| `anzahl` | `kodierdienst.json`-Schlüssel (`storage/state.py:273`) |
| `kurs` | State, `termine.json`, Auftragsschlüssel, Bereichsname (`storage/state.py:34`, `sources/panda/__init__.py:109`) |
| `kursliste` | Bereichsnamen-Teil in Tests (`tests/output/test_pilot_report.py`, `tests/test_live_check.py`); bei der Umsetzung gefunden |
| `typ` | `termine.json`-Feld, Regeldatei (`events/model.py:178`, `deadlines/rule_file.py:85`) |
| `vollstaendig` | Teil-Schlüssel in `state.json` (`storage/state.py:26`, `media/download.py:405`) |
| `zurueckgestellt` | `State`-Feld (`storage/state.py:217`) |
| `verworfen` | `kodierdienst.json`-Schlüssel, interne Meldungsart (`storage/state.py:250`, `media/encoding.py:203`) |
| `offen` | `termine.json`-Wert `zuordnung: offen` (`events/model.py:49`) |
| `kodierung` | `State`-Feld (`storage/state.py:209`) |
| `regeln` | `Subsource`-Wert, `abrufe`-Schlüssel, Regeldatei, Bereichsname (`events/model.py:26`, `deadlines/rule_file.py:77`, `sources/uni_web.py:94`) |
| `ankuendigungen` | Ablage-Ordner (`sources/panda/writing.py:117`, `sources/panda/announcements.py:101`), Bereichsname (`sources/panda/__init__.py:109`, `:185`) |
| `bewertungen` | Bereichsname (`sources/panda/__init__.py:109`, `:185`) |
| `unbekannt` | `termine.json`-Wert `zeit.art` (`events/model.py:207`, `:232`), Fixture-Schlüssel |
| `datei` | Testinhalt und Medienart (`media/job.py:10`; Tests nur Bytes) |
| `benutzer`, `passwort` | Seitentext der PANDA-Loginseite (`sources/panda/session.py:96`) |
| `schreiben` | testinterne Kanalnamen (`tests/test_architecture.py:82`, `tests/storage/test_state.py:121`) |
| `modus` | Konfiguration des Test-ffmpeg (`tests/helpers/fake_ffmpeg.py:28`) |
| `abgelehnt` | interne Zählart (`output/log.py:128`), Testfall (`tests/media/test_encoding_service.py:625`) |
| `dienst` | Testhilfe für Ersetzungen (`tests/sources/panda/test_run_panda.py:453`) |

Die Liste stammt aus der AST-Suche (B8) und ist kein automatischer Test. Eine abgeleitete Prüfung im Code
entfällt (Review M5): Sie scheiterte an rund 100 gewöhnlichen Vertragsliteralen (Schrittlisten in Tests,
`dienst_*`, `uniweb_zeilen`, Fehlercodes in Tests) und bräuchte eine eigene Positivliste aller
Vertragskontexte. Die Absicherung gegen übersehene Doppelrollen sind EC15 (Ablage, Terminwerte und
State-Schlüssel bleiben gegenüber dbfee4f gleich) und EC13, dazu die volle Suite. Findet die Umsetzung eine
weitere Doppelrolle, kommt der Name in `[collisions]` und in diese Tabelle.

## 4. Verhalten

### 4.1 Kein Altname wird gelesen

Code, Compose und Vorlage kennen nur die neuen Namen. Einzige Ausnahme sind die Umstiegssperren aus
§4.2, die alte Namen nur erkennen, nie verwenden. Alte CLI-Optionen scheitern am Parser: Exit 4,
`error=invalid_call`, wie jeder ungültige Aufruf (D48). Eine Zugangsdatei mit `benutzer=`/`passwort=`
ergibt `credentials_missing`, Exit 4, vor jedem Request.

### 4.2 Umstiegssperren (D77)

- **Env:** `compose.yaml` reicht im Dienst `sync` zusätzlich `PANDA_QUELLE: "${PANDA_QUELLE:-}"` und
  `PANDA_KURS: "${PANDA_KURS:-}"` durch, mit Kommentar „nur erkennen, nie verwenden (D77)“.
  `panda-start` prüft als Erstes, vor jeder anderen Prüfung und auch bei expliziten Argumenten: Ist einer
  der beiden Werte nicht leer, schreibt er je Name eine stderr-Zeile
  `[panda-sync][ERROR] step=check_env error=env_renamed comparison=panda_quelle` (bzw. `panda_kurs`) und
  endet mit Exit 4. Kein Wert wird ausgegeben. Leere alte Zeilen aus der alten Vorlage sind erlaubt.
  `panda-live-check` erbt das über seinen Kindlauf (Bericht unvollständig, Exit 4).
- **Ordner:** `panda-sync` prüft in `_directories_ready` vor Sperre, Log und Requests zusätzlich, ob
  unter der Wurzel ein Eintrag `abgaben` existiert (auch Symlink oder Datei). Dann:
  `step=check_submissions error=directory_renamed comparison=abgaben`, Exit 4. Das fängt ein Override mit
  altem Ziel (B6) und einen lokalen Altordner. Der Kodierdienst sieht `submissions/` nie und prüft nichts.
- Keine weiteren Sperren: `PANDA_RUN_ID` und `PANDA_CREDENTIALS_FORMAT` setzen nur Code und `compose.yaml`
  desselben Checkouts; ein altes `PANDA_ZUGANG_DATEI` führt zum Standardpfad und damit fail-closed zu
  `credentials_missing`.
- Rückbau: mit Paket 4 (§11 F-B).

### 4.3 Hilfe und Meldungen

`--help` von `panda-sync`, `panda-live-check` und `initialize-storage` ist englisch: Beschreibung,
Optionshilfen, Epilog mit Umgebung und Exit-Codes (0, 1, 2, 4; 130/143 folgen mit Paket 3).
Meldungen auf stderr sind die Kompaktzeilen aus §3.5. `template.env` ändert die Variablennamen; ihre
Kommentare bleiben deutsch wie README und Spec (D80).

### 4.4 Kennzahlen der Terminquellen

Die PANDA-Kennzahlen entstehen nicht mehr aus `Subsource`-Werten (B10), sondern aus einer festen Tabelle
`Subsource` → Kennzahl in `events/panda.py`. So bleibt der `Subsource`-Wert (State, Paket 4) stabil,
und der Logname ist englisch. PAUL und Uni-Web bilden ihre Kennzahlen weiter selbst, mit neuen Präfixen.

Ebenso `output/pilot_report.py` (B8a): Die Bereichsnamen-Muster bleiben intern (`panda:kurs:<id>`,
`regeln` …), die Bereichstypen werden nicht mehr mit `n.replace('-', '_')` abgeleitet, sondern stehen als
feste Paare Muster → Typ im Code. Damit hat jedes Literal in dieser Datei genau ein Ziel; die Umstellung ist
Teil von §8 Schritt 2 (zunächst mit alten Typnamen, verhaltensgleich).

### 4.5 Dienststand mit alten Codes (D78)

`state/kodierdienst.json` mit alten Codes besteht die Katalogprüfung nicht mehr. Wie heute bei jedem
ungültigen Dienststand gilt er als fehlend: Der Dienst beginnt mit neuer Epoche, der Sync meldet bis zum
ersten Herzschlag `encoding_service_missing`, falls Aufträge offen sind. Folgen: Noch nicht gemeldete
Verwerfungen erscheinen nicht mehr im Sync-Bericht (das Original wurde schon neu eingereiht), Fehlschlag-
und Wiederholungszähler beginnen neu. Offene Aufträge in `state.json` bleiben und werden kodiert.
Keine Werte-Migration in 2b.

### 4.6 Alte Logs und F-Bericht (D78)

Alte Logdateien bleiben, wie sie sind; `kodierung-*.log` neben neuen `encoding-*.log`. Der F-Bericht
wertet nur neue Logs aus: Eine Zeile mit unbekanntem Feld ist ungültig, ein altes Log ergibt
`complete: false` mit `report_incomplete`. Es gibt keinen Lesepfad für alte Namen.

## 5. Migration für den Operator

Gilt für das bestehende Nutzer-Deployment (Bind über `compose.override.yaml`) und allgemein.

1. Warten, bis kein Sync läuft; `docker compose stop`. Kein `down -v`.
2. Checkout aktualisieren.
3. `.env`: `PANDA_QUELLE` → `PANDA_SOURCE` und `PANDA_KURS` → `PANDA_COURSE`, Werte unverändert. Sonst
   nichts: `IMT_USER`, `IMT_PASS`, `PANDA_DRY_RUN`, `PANDA_VIDEO_MAX_MIB`, `SYNC_UID`, `SYNC_GID`,
   `COMPOSE_FILE` bleiben. Vergessen → Exit 4 `env_renamed` (§4.2).
4. Eigenes Override (`compose.override.yaml` oder Kopie von `compose.bind.yaml`): im Dienst `sync` das
   Ziel `/srv/panda/abgaben` → `/srv/panda/submissions`. Die Quelle (`./.local/export/abgaben`) bleibt;
   Hostpfade werden nicht umbenannt. `encode-videos` hat kein solches Ziel. Wer das Override unverändert
   aus `compose.bind.yaml` übernommen hat, kopiert die neue `compose.bind.yaml`. Vergessen → Exit 4
   `directory_renamed`.
5. Eigene Aufrufe: `--quelle` → `--source`, `--kurs` → `--course`, `--bericht` → `--report`; direkter
   CLI-Weg: `PANDA_ZUGANG_DATEI` → `PANDA_CREDENTIALS_FILE`, Zeilen `user=`/`password=`.
   Logauswertungen und F-Bericht-Leser nutzen die Namen aus §3.5–§3.7.
6. Bauen, ohne zu starten: `docker compose build`.
7. Nur die Speicherinitialisierung: `docker compose up initialize-storage`. Sie legt das Volume
   `submissions` neu an und richtet es ein; kein Sync und kein Kodierdienst laufen.
8. Benannte Volumes: `<projekt>_abgaben` bleibt unberührt liegen. Hat es Inhalt (für das Nutzer-Deployment
   prüft der Root das vor der Umsetzung, V2), jetzt kopieren:
   `docker run --rm --network none --user "<SYNC_UID>:<SYNC_GID>" -v <projekt>_abgaben:/from:ro
   -v <projekt>_submissions:/to --entrypoint cp panda-sync:local -a /from/. /to/`. Das alte Volume
   bleibt als Sicherung; Löschen ist eine eigene Entscheidung des Operators. Ohne Inhalt entfällt der
   Schritt. Eine Sperre dafür gibt es nicht (§11 F-C): Nur ein Deployment existiert (D68), und V2 klärt
   seinen Stand vorab.
9. Erst jetzt starten: `docker compose up -d`. Der Kodierdienst legt bei alten Codes einen neuen
   Dienststand an (§4.5).
10. Lokale Läufe mit `PANDA_ROOT`: Ordner `abgaben/` in `submissions/` umbenennen und
    `config/fristen-regeln.yaml` in `config/deadline-rules.yaml` (oder die Datei aus dem Checkout neu
    kopieren); sonst Exit 4 `directory_renamed` bzw. Bereich unvollständig mit `rules_missing` (Exit 1).
11. Alte Logs bleiben lesbar als Datei, werden aber nicht mehr ausgewertet (§4.6).

## 6. Umsetzung über die Codemod-Erweiterung

### 6.1 Tabelle

Neue Datei `scripts/dev/english_contracts.toml`, gelesen vom bestehenden `rename_to_english.py`.
Abschnitte: `[scope]` (Python: `src`, `tests`, `scripts/runtime`; Text: `README.md`, `template.env`,
`compose.yaml`, `compose.bind.yaml`, `Dockerfile`, `docs/*.md`, `docs/plans/*.md`; ausgenommen:
`docs/decisions.md`, `docs/plans/english-contracts.md`, `scripts/dev/*`, Codemod-Tests),
`log_calls` als Attributaufrufe auf Log-Objekten (Review L3): `.event(...)`, wenn der Empfänger ein Name
oder Attribut mit letztem Bezeichner `log`, `_log`, `message`, `service` oder `_ACTIVE` ist, `self.event(...)`
innerhalb der Klasse `Log` in `output/log.py`, oder ein Aufruf von `Log.only_stderr(...)` bzw.
`Log.open_in(...)`; dazu `self._log_event(...)` in `net/client.py`. Bloße Namen wie `event(...)` zählen nie
(Testhelfer `tests/events/test_end_to_end.py:36`, `:209`). Ein anderer `.event(...)`-Aufruf mit alten
Feldnamen als Schlüsselwort ist ein Befund von `check-contracts` (§6.2 b), keine Ersetzung.
`log_reader_files` als feste Liste: `src/panda_sync/output/log.py`,
`src/panda_sync/output/pilot_report.py`, `scripts/runtime/live_check.py`, `tests/output/test_log.py`,
`tests/output/test_pilot_report.py`, `tests/test_live_check.py`. Dann je Vertrag ein Abschnitt mit
`alt = "neu"`: `[env]`, `[cli]`, `[compose]` (nur volle Tokens, siehe unten), `[paths]`, `[log_fields]`,
`[log_values.level]`,
`[log_values.step]`, `[log_values.metric]`, `[log_values.comparison]`, `[report_keys]`, `[values]`,
`[error_codes]`; dazu `[collisions] names = [...]` (§3.11) und `[[keep]]` (Datei, Name, Anzahl, Grund) für
bewusst verbleibende alte Namen im Code, etwa die Umstiegssperren aus §4.2. `[[keep]]` gilt nur für
Python- und Compose-Dateien; die Doku regelt §6.5.

`[compose]` (Review L5) bildet nur volle Tokens ab, nie den bloßen Namen `abgaben`: Containerpfad
`/srv/panda/abgaben` → `/srv/panda/submissions`; in `compose.yaml` die Zeile `    source: abgaben` →
`    source: submissions` und der Volume-Schlüssel als ganze Zeile `  abgaben:` → `  submissions:`;
`uni_zugang`, `/run/secrets/uni_zugang`, `fristen_regeln` und `/srv/panda/config/fristen-regeln.yaml` als
ganze Tokens. Der bloße Name `abgaben` steht nur in `[values]` und gilt dort nur für ganze Python-Literale
(Regel 1). `[protected_tokens]` nennt Text, der unverändert bleiben muss, auch wenn er einen alten Namen
enthält: die Hostquelle `./.local/export/abgaben` in `compose.bind.yaml`, README und Doku. `apply-contracts`
lässt sie unberührt, `check-contracts` meldet jede Änderung an ihnen.

### 6.2 Befehle

- `apply-contracts`: prüft erst alle Tabellen, schreibt dann; bei einem Tabellenfehler Exit 2, nichts
  geschrieben (wie `apply`).
- `check-contracts`: meldet (a) jeden alten Nicht-Kollisionsnamen als ganzes Literal oder Text-Token;
  (b) jeden alten Feldnamen als Schlüsselwort in `log_calls`; (c) jeden alten Namen, auch Kollisionen, als
  ganzes Literal in `log_reader_files` und an Log-Stellen (Wert eines Log-Schlüsselworts, Zuweisung an
  `step` oder `comparison`, Argument von `_secret_found`, `_net_diagnosis`, `_y3_diagnosis`,
  `_y3_rejected`, `MediaError(step=…)`); (d) Literale mit `<altes_feld>=` (Kompaktformat, auch in Tests);
  (e) Literale, die einen alten Namen aus `[env]`, `[compose]` oder `[paths]` nur enthalten (Teiltreffer);
  (f) jeden Stringwert an einer Log-Stelle oder als `ErrorCode`-Wert, dessen Wörter das Glossar
  `english_words.toml` als deutsch einstuft und der in keiner Tabelle steht; (g) jedes Literal mit einem
  alten Log-Feld- oder Berichtsnamen, auch Kollisionen, in `tests/`, wenn es linker Operand von `in` oder
  `not in`, Index (`z["fehler"]`) oder erstes Argument von `.get(...)` ist (Review M4). So werden
  Abwesenheitsprüfungen wie `"fehler" not in z` (`tests/net/test_transitions.py:92`, `:102`,
  `tests/media/test_encoding_service.py:253`) und `"quelle" not in …` (`tests/media/test_encoding_service.py:445`,
  `:1018`) zu Handstellen und nach der Umbenennung nicht grundlos grün. Ein Treffer, der wirklich einen
  State- oder `termine.json`-Schlüssel prüft, kommt mit Datei, Name und Anzahl in `[[keep]]`. Ausgenommen
  sind `[[keep]]` (mit genauer Anzahl) und die zwei Doku-Dateien aus §6.5. Exit 1 bei Befunden.

### 6.3 Regeln

1. Python-Stringliteral (kein Docstring, kein Bytes-Literal, kein f-String-Teil), dessen ganzer Inhalt ein
   alter Name aus `[env]`, `[cli]`, `[compose]`, `[paths]`, `[log_values.*]`, `[report_keys]`, `[values]`
   oder `[error_codes]` ist und nicht in `[collisions]` steht → neuer Name, überall im Python-Scope.
   Ein Name, der in mehreren Abschnitten mit verschiedenen Zielen stünde, ist ein Tabellenfehler (Regel 7).
2. Aufrufe von `log_calls`: Schlüsselwortnamen → `[log_fields]`, auch Kollisionsnamen. Stringliterale im
   Wertausdruck eines Schlüsselworts → die Werte-Tabelle dieses Felds (`stufe` → `[log_values.level]`,
   `schritt` → `.step`, `kennzahl` → `.metric`, `vergleich` → `.comparison`), auch Kollisionen; das gilt
   für das Literal selbst und für die Zweige eines bedingten Ausdrucks, nicht für dessen Bedingung. So wird
   `stufe="fehler" if kind == "verworfen" else "warnung"` zu `level="error" if kind == "verworfen" else
   "warning"`; `"verworfen"` bleibt (Review L1). `dict(...)`, `update(...)` und andere geschützte Aufrufe
   bleiben unberührt.
3. Entfällt (Review M2): Es gibt keine automatische Ersetzung von Kollisionsnamen in ganzen Dateien.
   `log_reader_files` dient nur `check-contracts` (§6.2 c).
4. Von Hand im selben Commit, Grundlage ist die Befundliste von `check-contracts`: Kollisionsnamen außerhalb
   von Regel 2, darunter alle Kollisionen in `log_reader_files` (in `pilot_report.py` `fehler` je Stelle zu
   `error` oder `errors`, B8a); f-String-Teile (`f"pruefe_{name}"`); Zusammensetzungen (`'termine_'+…`,
   §4.4); `"unbekannt"` als Modulfallback (§3.5); Treffer aus §6.2 (g) in Tests. Die strengen Logtests (B3)
   und EC3 sichern das ab.
5. Textdateien: volle Tokens aus `[env]`, `[cli]`, `[compose]`, `[paths]` überall (z. B. `PANDA_QUELLE`,
   `--kurs`, `uni_zugang`, `/srv/panda/abgaben`). Namen aus den übrigen Abschnitten nur in
   Markdown-Codespannen und Codeblöcken, als ganzes Token ohne Pfadteil davor
   (`(?<![\w./-])name(?![\w-])`, auch `feld=wert`), und nur Nicht-Kollisionen. `[protected_tokens]` bleiben
   unberührt (`./.local/export/abgaben`). Prosa bleibt unberührt. Ausgenommen sind die zwei Dateien aus §6.5.
6. `[paths]`: `config/fristen-regeln.yaml` → `config/deadline-rules.yaml` per `git mv`; dieselbe Zeile
   steuert das Python-Literal (Regel 1) und das Text-Token (Regel 5).
7. Tabellenprüfung vor dem Schreiben: neue Namen erfüllen die Konvention (Env `^PANDA_[A-Z0-9_]+$`,
   CLI `^--[a-z][a-z0-9-]*$`, Log und Codes `^[a-z][a-z0-9_]{0,39}$`); je Abschnitt eindeutig; kein neuer
   Name ist ein alter Name desselben Abschnitts (keine Ketten); `[error_codes]` folgt der Membernamen-
   Regel aus §3.8 außer `run_halted`; kein alter Name hat abschnittsübergreifend zwei verschiedene Ziele,
   außer er steht in `[collisions]` (dann gilt nur Regel 2 bzw. Regel 4).

### 6.4 Idempotenz

Ein zweites `apply-contracts` ändert nichts; `check-contracts` meldet nach Schritt 3 null Befunde. Der
Test EC3 läuft dauerhaft in der Suite und fängt alte Namen, die spätere Pakete (Paket 3) neu einführen.

### 6.5 Doku

Gewählt ist die einfachere Variante aus dem Review (M1): Alte Namen stehen absichtlich nur in
`docs/decisions.md` (Verlauf) und in diesem Plan (Zuordnung, Migration). Beide Dateien sind von apply und
check ausgenommen; es gibt keine Marker und kein `[[keep]]` in der Doku. Spec, README, `ops-diagnostics.md`
und alle anderen Dokumente nennen keine alten Namen absichtlich, sondern verweisen für Umstieg und
Umstiegssperren auf §4.2 und §5 dieses Plans. Das gilt auch für den README-Abschnitt aus §8 Schritt 7.
Spec, README, `request-policy.md`, `nebenwirkungen.md` und alle übrigen Pläne werden nach Regel 5
umgeschrieben; Kollisionen in der Doku (z. B. `ort` in `termine.json` gegenüber `ort` im Log) ordnet die
Umsetzung von Hand zu, Grundlage ist die Befundliste von `check-contracts`. Die Übergangssätze in spec §6
(„Bis zur Umsetzung von Paket 2b …“), §7.3 („Gilt ab der Umsetzung …“) und im Nachtrag von
`ops-diagnostics.md` entfernt bzw. kürzt der Umsetzungscommit (§8 Schritt 3) von Hand.
Die ausgenommenen Dokumente stehen in der Liste `[scope].migration_docs` in
`scripts/dev/english_contracts.toml`: außer `decisions.md` und diesem Plan auch `readability.md` (Paket 4).
Regel: Ein Plan mit einer Migrationstabelle alt → neu kommt auf diese Liste.

## 7. Pflichten → Tests (Test zuerst)

Δ0 wie in AP A §4 (kein Request). Neue Testdateien: `tests/test_english_contracts.py` (Codemod-Teil,
synthetisches Mini-Repository unter `tmp_path`), `tests/test_contract_docs.py` (Spec-Abgleich).

| # | Pflicht | Test (Datei) | Erwartung |
|---|---|---|---|
| EC1 | Tabelle gültig | `test_english_contracts.py` | Konventionen, Eindeutigkeit, keine Ketten, Membernamen-Regel; jeder Wert aus `ErrorCode` und `CHECKER` steht als neuer Name in der Tabelle; kaputte Tabelle → Exit 2, nichts geschrieben. **Ein Ziel je Literal:** Kein alter Name erhält über Regel 1 und Regel 2 zwei verschiedene neue Namen, außer er steht in `[collisions]`; Gegenprobe mit einer Tabelle, die `fehler` in `[report_keys]` auf `errors` und in `[log_fields]` auf `error` abbildet, ohne `[collisions]` → Tabellenfehler. Die frühere abgeleitete Kollisionsprüfung entfällt (§3.11, Review M5) |
| EC2 | Regeln 1–7 | `test_english_contracts.py` | Literal ersetzt; Log-Schlüsselwort ersetzt, `dict(zeit=…)` nicht; `stufe="fehler" if k == "verworfen" else "warnung"` → `level="error" if k == "verworfen" else "warning"`; Kollisionsliteral außerhalb von Regel 2 unverändert, auch in `log_reader_files`; `[[keep]]` unverändert; f-String unverändert; Markdown: Codespanne ersetzt, Prosa, `decisions.md` und `english-contracts.md` nicht; `git mv` und Literal `'config/fristen-regeln.yaml'`; `log.event(fehler=…)`, `Log.only_stderr(…).event(…)` und `self._log_event(…)` ersetzt, bloßes `event(zeit=…)` nicht (L3); in Compose `source: abgaben`, Schlüssel `abgaben:` und `/srv/panda/abgaben` ersetzt, `./.local/export/abgaben` unverändert, auch in einer Markdown-Codespanne (L5); `check-contracts` meldet `"fehler" not in z`, `z["quelle"]` und `z.get("fehler")` in `tests/` (M4); zweiter Lauf ändert nichts |
| EC3 | keine alten Namen | `test_english_contracts.py` (auf dem echten Repository) | `check-contracts` → 0 Befunde; ein eingeschleustes `log.event(fehler=…)` bzw. `schritt="kurs_uebersprungen"` → Befund (Gegenprobe) |
| EC4 | Spec = Code | `test_contract_docs.py` | Codespannen der ersten Spalte der Positivliste in spec §7.3 = `("time", "run", *CHECKER)`; Stufen = `_SEVERITIES`; Codespannen der Fehlerkatalog-Tabelle = `{c.value for c in ErrorCode}`, jeder genau einmal; F-Bericht-Schlüssel in §7.3 = Schlüssel von `evaluate()` für ein gültiges Log |
| EC5 | Umstiegssperre Env | `test_start_sync.py`, `test_compose_contract.py` | `PANDA_QUELLE=panda` bzw. `PANDA_KURS=1` → Exit 4, Zeile mit `env_renamed` und `comparison`, Wert nicht in stderr, kein `exec`; beide → zwei Zeilen; leer → normal; mit expliziten Argumenten ebenso Exit 4; Compose: `sync` hat `PANDA_SOURCE`, `PANDA_COURSE`, `PANDA_CREDENTIALS_FORMAT: operator-env` und die zwei Sperrvariablen, `encode-videos` nur `PANDA_VIDEO_MAX_MIB`; Secret `uni_credentials`; Config `deadline_rules` mit Ziel `/srv/panda/config/deadline-rules.yaml`; Volume `submissions` unter `/srv/panda/submissions`; `compose.bind.yaml` bindet `./.local/export/abgaben` nach `/srv/panda/submissions` |
| EC6 | CLI und Hilfe | `test_cli.py`, `test_live_check.py`, `test_initialize_storage.py` | `--source`, `--course`, `--report` wirken; `--quelle`, `--kurs`, `--bericht` → Exit 4 `invalid_call`, Δ0; `--help` nennt `PANDA_RUN_ID`, `PANDA_CREDENTIALS_FILE` und enthält keines der Wörter aus einer festen deutschen Prüfliste (`Quelle`, `Kurs`, `Umgebung`, `Fehler`, `vollständig`, `Verzeichnis`, `nur`, `oder`) |
| EC7 | Log | `output/test_log.py` | Zeile hat nur Schlüssel aus §3.5; Stufen `info`, `warning`, `error`; Kompaktzeile `[panda-sync][ERROR] error=invalid_call`; strenger Modus wirft bei `fehler=`; `ort`-Fallback `unknown:unknown`; Kodierdienst-Log heißt `encoding-<UTC>.log` |
| EC8 | F-Bericht | `output/test_pilot_report.py`, `test_live_check.py` | Schlüssel aus §3.7; ein im Test geschriebenes Log mit alten Feldnamen → `complete: false`, `errors` enthält `report_incomplete`; Kurzantwort `{"complete": false, "errors": ["invalid_call"]}` |
| EC9 | Umstiegssperre Ordner | `test_cli.py`, `test_initialize_storage.py` | Wurzel mit `abgaben/` (Ordner, Datei, Symlink) → Exit 4, `directory_renamed`, keine Logdatei, Δ0; ohne → wie bisher; `initialize-storage` kennt nur `submissions` |
| EC10 | Zugangsdatei | `secret/test_credentials.py`, `secret/test_operator_env.py` | `user=`/`password=` → geladen; `benutzer=`/`passwort=` → `credentials_missing`; Format `file` und `operator-env` gültig, `datei` → `credentials_missing`; Standardpfad `/run/secrets/uni_credentials`; Testzeilen ohne Hook-Treffer (B9) |
| EC11 | Dienststand | `media/test_encoding_service.py` | Dienststand mit altem Code `ffmpeg_fehler` → ungültig, Dienst startet mit neuer Epoche und läuft; `state.json` mit offenem Auftrag bleibt gültig und der Auftrag wird kodiert |
| EC12 | Kennzahlen | `events/test_panda.py`, `sources/test_paul_source.py`, `sources/test_uni_web_source.py` | Namen aus §3.6 `metric`; `Subsource`-Werte unverändert |
| EC13 | State unverändert | `storage/test_state.py` | `state.json` aus dbfee4f (im Test erzeugt) lädt und speichert bytegleich; keine Schlüsseländerung |
| EC14 | Doku | Schritt 7 | README nennt neue Namen und verweist für den Umstieg auf §5 dieses Plans, ohne alte Namen (§6.5); `template.env` mit `PANDA_SOURCE`, `PANDA_COURSE`; `git diff --check` sauber |
| EC15 | Ablage und Termine unverändert (D76, Review H1) | `tests/test_storage_golden.py` (neu), Snapshot `tests/fixtures/golden/storage-dbfee4f.json` | Fixture-Läufe für PANDA (Testserver aus `tests/helpers/`), PAUL und Uni-Web in eine leere Wurzel; festgehalten werden die sortierten relativen Pfade unter `data/` und unter dem Abgabe-Wurzelordner (Wurzelname normalisiert), die Schlüssel und festen Werte jeder `termine.json` (`zeit.art`, `zuordnung`, `typ`, `quelle`, `herkunft`) sowie die Schlüssel von `state.json` und `kodierdienst.json`; Zeitstempel und Hashes normalisiert. Der Snapshot entsteht in Schritt 2 auf dem Stand vor der Umbenennung; nach Schritt 3 ist er unverändert gleich, insbesondere `ankuendigungen/` und `zeit.art = unbekannt` |

**Docker-Abnahme** (Root, ohne Uni- und YouTube-Verkehr, synthetische `.env`): `docker compose config
--quiet` → 0; `docker run --rm panda-sync:local --help` englisch; `.env` mit `PANDA_QUELLE=paul` →
`docker compose run --rm sync` endet mit 4 und `env_renamed`, kein Request; Override mit altem Ziel
`/srv/panda/abgaben` → 4 und `directory_renamed`; `docker compose up -d encode-videos` → Log
`encoding-<UTC>.log` mit `service_start`; Reihenfolge aus §5 Schritt 6–9 gegen ein Testprojekt: nach
`up initialize-storage` läuft kein `sync`-Container, Kopierbefehl aus Schritt 8 überträgt Inhalt und
Rechte zwischen zwei Testvolumes.

## 8. Schritte (Test zuerst; je Schritt ein Conventional Commit)

Basis: `main` dbfee4f (oder Nachfolger ohne Paket 3); Worktree und Branch `refactor/english-contracts`.
Vor Schritt 1 prüft der Root V2 (§2) lesend und hält das Ergebnis fest (§11 F-C).

| # | Schritt | Prüfung → erwartet |
|---|---|---|
| 0 | Dieses Doku-Delta → unabhängiges Review → Freigabe nach D71; `docs: define English external contracts` | Review freigabefähig; `git diff --check` sauber |
| 1 | `feat(dev): add contract tables to the English codemod` (EC1, EC2) | `uv run pytest tests/test_english_contracts.py tests/test_rename_to_english.py -q` grün; `check-contracts` auf dem Repository meldet die erwarteten Befunde |
| 2 | `refactor: name metrics and area types explicitly` (§4.4: Kennzahlen der Terminquellen und Bereichstypen in `pilot_report.py` als feste Tabellen, Werte zunächst alt) und `test: pin storage layout and event values` (EC15, Snapshot auf diesem Stand) | volle Suite grün, Logzeilen bytegleich; EC15 grün |
| 3 | `refactor!: rename external contracts to English` (EC3 zuerst rot, dann `apply-contracts`, Handstellen nach §6.3 Regel 4, Hilfetexte bleiben für Schritt 5) mit Fußzeile `BREAKING CHANGE:` und Verweis auf §5 | volle Suite grün; `check-contracts` 0; zweiter Lauf ändert nichts; EC7, EC8, EC10–EC13 und EC15 grün |
| 4 | `feat: reject renamed environment variables and the old submissions directory` (EC5, EC9) | `uv run pytest tests/test_start_sync.py tests/test_compose_contract.py tests/test_cli.py tests/test_initialize_storage.py -q` grün |
| 5 | `feat(cli): show help texts in English` (EC6) | `uv run pytest tests/test_cli.py tests/test_live_check.py tests/test_initialize_storage.py -q` grün |
| 6 | `test: compare the spec catalog with the code` (EC4) | `uv run pytest tests/test_contract_docs.py -q` grün |
| 7 | `docs: describe the switch to English contract names` (EC14): README-Abschnitt „Umstieg auf englische Namen“ mit Verweis auf §5 (ohne alte Namen, §6.5), Betriebstexte; `.local/agents/english-names-contracts.md` danach löschen | `git diff --check` sauber; `check-contracts` 0 |
| 8 | Abnahme: volle Suite, Docker-Abnahme (§7), unabhängiges Code-Review (D71), Migrationshinweis an den Nutzer | §12 |

## 9. Risiken

| Risiko | Gegenmaßnahme |
|---|---|
| Kollisionsname wird auch als State-, `termine.json`- oder Ablage-Name ersetzt; `state.json` lädt nicht oder Ordner wie `ankuendigungen/` wandern | Kollisionen nie über Regel 1 (§6.3); §3.11 aus der AST-Suche; EC13 und EC15 halten State, Ablage und Terminwerte gegenüber dbfee4f fest |
| Ein Literal hat in einer Datei zwei Ziele (`fehler` in `pilot_report.py`) | keine Dateiregel mehr (Regel 3 entfällt); EC1 prüft „ein Ziel je Literal“; Handstellen je Vorkommen |
| Absichtliche Altnamen in der Doku werden umgeschrieben | alte Namen nur in `decisions.md` und diesem Plan, beide ausgenommen (§6.5) |
| Ein Test prüft Abwesenheit (`"fehler=" not in stderr`, `"fehler" not in z`) und wird nach der Umbenennung grundlos grün | `check-contracts` meldet `<altes_feld>=` und Kollisionsliterale als Operand von `in`/`not in`, Index oder `.get` in Tests (§6.2 d, g); Review der Handstellen |
| Regel 2 trifft eine fremde Funktion namens `event` | nur Attributaufrufe auf Log-Objekten (§6.1, Review L3) |
| Bloßer Name `abgaben` trifft die Hostquelle | `[compose]` nur volle Tokens, `[protected_tokens]` (§6.1, Review L5) |
| Vergessene deutsche Werte im Code, die in keiner Tabelle stehen | Glossarprüfung in `check-contracts` (§6.2) an allen Log-Stellen |
| Operator vergisst `.env` oder Override; Pilot wird Gesamtlauf bzw. Abgaben landen im leeren Volume | Umstiegssperren §4.2 mit Exit 4 vor Requests; Migrationsliste §5 |
| Nicht gemeldete Verwerfungen gehen beim Umstieg verloren | bewusst (D78); Original ist schon neu eingereiht; Hinweis in README |
| Pre-commit-Hook meldet `password=` in Testzeilen (B9) | Testwerte unter sechs Zeichen oder zur Laufzeit zusammengesetzt; kein `--no-verify` |
| Paket 3 führt alte Namen wieder ein (`kurs_uebersprungen`, `run_aborted`-Kollision) | Nachtrag in ops-diagnostics; EC3 dauerhaft in der Suite; D79 |
| Fremde Skripte lesen alte Logs oder Berichte | nur der Nutzer betroffen (D68); §5 Schritt 5 |
| Benannte Volumes mit Inhalt werden still ersetzt, weil `up -d` den Sync vor dem Kopieren startet | Reihenfolge §5 Schritt 6–9 (bauen, nur `initialize-storage`, kopieren, dann `up -d`); altes Volume bleibt; V2 vom Root vorab geprüft; Docker-Abnahme prüft Reihenfolge und Kopie |
| Große Handstellenzahl in Tests | strenge Logtests (B3) schlagen bei falschen Feldern fehl; Schritt 3 bleibt ein reiner Umbenennungscommit |

## 10. Ersetzte Aussagen

- spec §6 Vorlage, CLI und F-Einstieg: neue Namen; Exit 4 auch für `env_renamed` und `directory_renamed`
  (erweitert D48).
- spec §6 „Der bisherige direkte CLI-Weg mit `PANDA_ZUGANG_DATEI` und `benutzer=…`/`passwort=…` bleibt
  unterstützt“: gilt mit `PANDA_CREDENTIALS_FILE` und `user=…`/`password=…`.
- [ops-diagnostics](ops-diagnostics.md): Namen nach §3; neuer Code `run_aborted` kollidiert nicht mehr
  (D79).
- [AP-A](AP-A.md) §2.3, [Compose-only](Compose-only.md), [Medien-zweistufig](Medien-zweistufig.md),
  [AP-F](AP-F.md): Namen nach §3 (mechanisch, §6.5).

## 11. Offene Fragen an den Root

| # | Frage | Empfehlung | bis zur Klärung |
|---|---|---|---|
| F-A | Volume, Containerpfad und Wurzelordner `abgaben` jetzt (2b) oder mit Paket 4, das Abgabeordner ohnehin neu regelt (D69 Punkt 5)? | 2b wie beauftragt: Es ist ein Mount- und Pfadvertrag, das Innere bleibt; die Sperre §4.2 schützt D13; Paket 4 behält die einzige Inhalts-Migration | Plan wie geschrieben |
| F-B | Umstiegssperren (§4.2) mit Paket 4 zurückbauen oder dauerhaft behalten? | mit Paket 4 zurückbauen: Dann ist der Nutzer nachweislich umgestiegen, und Paket 4 bringt eine eigene Migration | im Paket-4-Plan festhalten |
| F-C | Braucht ein benanntes Volume `abgaben` mit Inhalt eine Sperre (altes Volume nur lesend einbinden, nicht leer → Exit 4)? | Nein, solange V2 „leer“ ergibt: Dann ist der Hinweis in §5 genug, und eine Sperre wäre ein zweiter Altname in `compose.yaml`. Ergibt V2 „nicht leer“ oder „unklar“, wird Schritt 8 Pflicht und der Root führt ihn mit dem Nutzer vor dem ersten `up -d` aus; eine Sperre nur, falls der Nutzer das nicht selbst tun will | V2 vor Schritt 1 prüfen |

## 12. Definition of Done

- `uv run pytest -q` grün, ohne Netz; jede Zeile EC1–EC15 hat einen Test; Abgelehnt-Fälle mit Δ0.
- `check-contracts` meldet 0 Befunde; ein zweites `apply-contracts` ändert nichts.
- Docker-Abnahme aus §7 durch den Root.
- README, `template.env`, `compose.yaml`, `compose.bind.yaml` und Spec nutzen nur neue Namen, außer den
  `[[keep]]`-Stellen im Code und in `compose.yaml` (§4.2); `git diff --check` sauber; Commits nach Conventional Commits über
  `.githooks/pre-commit`, ohne `--no-verify`.
- Unabhängiges Review (D71) ohne Befunde high oder critical.
- Migrationshinweis (§5) an den Nutzer weitergegeben.
