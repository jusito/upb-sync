# Plan ops-diagnostics: Kodier-Settings, Build-Kennung, Diagnose, HTML aus Ordnern, Abbruch per Signal

Status: Entwurf 2026-11-03, Freigabe nach D71 · Paket 3 der Reihenfolge Medien-zweistufig → Englisch →
Betrieb und Diagnose → Lesbarkeit → Test-Reviews · Grundlage: [spec.md](../spec.md) §5.2, §6, §7, §8
(Nachträge 2026-11-03), [decisions.md](../decisions.md) D12, D42, D44, D48, D54, D58–D67, D72–D74,
[request-policy.md](../request-policy.md) §1.6, P7 (unverändert) · setzt [Medien-zweistufig](Medien-zweistufig.md)
und das Englisch-Refactoring (Paket 2) voraus.

**Bezeichner:** Bestehende Namen stehen hier so, wie sie auf `main` 6dd4db3 bzw. im Plan Medien-zweistufig
heißen (`run_start`, `download_reply`, `medien/`, `kopf()` …). Bei der Umsetzung gelten deren englische
Namen aus der Codemod-Tabelle von Paket 2. Alle neuen Namen in diesem Plan sind schon englisch (D68).

**Nachtrag 2026-11-04 (Paket 2b):** Paket 3 wird nach Paket 2b umgesetzt; Log-Felder, Log-Werte,
Fehlercodes, Env-Variablen und Containerpfade in diesem Plan heißen nach
[english-contracts](english-contracts.md) §3. Der bisherige Code für gesperrte Requests nach einem Loginfehler heißt `run_halted` (D79);
`run_aborted` (§4.6) kommt als eigener neuer Code dazu. Neue Felder und Codes trägt Paket 3 in spec §7.3
ein, sonst scheitert der Katalogtest (EC4); alte Namen im Code meldet `check-contracts` (EC3).

## 1. Ziel und Abgrenzung

**Ziel:** Der Operator wählt Preset und Threads der Kodierung in der `.env` (D64). Jede Logdatei nennt
Version und Commit des Images (D65). Fehlerzeilen nennen eine feste Ursache statt eines Sammelcodes
(D66). HTML-Dateien aus Moodle-Ordnern landen in der Ablage, Login- und Fehlerseiten weiter nicht (D67).
Gewollte Überspringungen sehen nicht mehr wie Fehler aus. Ein Stopp per SIGTERM oder SIGINT hinterlässt ein
lesbares Laufende mit eigenem Exit-Code (D72).

**Nicht in diesem Paket:** neue Request-Regeln (P7 bleibt, keine Umleitung wird neu gefolgt); weitere
Kodierparameter (CRF, Auflösung, Audio); Neukodieren vorhandener Videos; Signalbehandlung des Kodierdienstes
(bleibt nach Medien-zweistufig §6.2); Lesbarkeit (D69, Paket 4); Test-Reviews (D70, Paket 5); Prüfung
ungespeicherter Änderungen im Build (D65: akzeptiert).

## 2. Annahmen

**Beobachtung** (Code auf 6dd4db3 und Worktree `feat/medien-zweistufig` b030578, Doku; 2026-11-03):

- B1 `kopf()` (`media/download.py` Z. 44–49) wirft `download_reply` gleich für Status ≠ 200/206,
  `Content-Encoding` ≠ identity und jeden HTML-Content-Type. `lade()` wirft denselben Code, wenn eine
  ViMP-Antwort nicht aus V3 kommt (Z. 233). Die Logzeile trägt keine Ursache.
- B2 `_fehler()` (`media/sync.py` Z. 77–92) bildet alles ohne eigenes Attribut auf `download_reply` ab.
  Von den Typen in `_ERWARTET` betrifft das nur `OSError`.
- B3 `lade()` folgt keiner Umleitung; eine 3xx-Antwort aus P7 endet in `kopf()` als `download_reply`.
  Nutzerlauf 20261103T172920Z: `download_reply` für cmid 3536172 2 ms nach P7 206; laut Nutzer fehlt
  `index.html` aus „Tutorial 02 Materials“ (`.local/agents/bugs.md`).
- B4 Moodle 4.5 (MOODLE_405_STABLE c0690bbc765, abgerufen 2026-11-03):
  `lib/filelib.php` `send_file_not_found()` sendet 404 vor der Fehlerseite;
  `lib/classes/output/core_renderer.php` `fatal_error()` sendet 404, mit `Range` 403 oder 407, und rendert
  `data-rel="fatalerror"` (<https://github.com/moodle/moodle/blob/MOODLE_405_STABLE/lib/classes/output/core_renderer.php>,
  <https://github.com/moodle/moodle/blob/MOODLE_405_STABLE/lib/filelib.php>).
- B5 Quiz und Workshop loggen `level=info` mit `error=blocked_d42` bzw. `blocked_n27`
  (`sources/panda/activities.py` Z. 74–75), Lehrendenkurse `course_skipped` mit `error=role_teaching`
  (`sources/panda/__init__.py` Z. 145, 154). Die Kompaktzeile auf stderr zeigt dann `error=…`; der
  F-Bericht sammelt jeden `error`-Wert in seine Fehlerliste (`output/pilot_report.py` Z. 150).
- B6 `cli.py` hat keinen Signal-Handler. SIGINT wird `KeyboardInterrupt` → `internal_error`, Exit 1, ohne
  `run_end`. SIGTERM beendet den Prozess sofort (Compose `init: true`, `panda-start` ersetzt sich per
  `exec`); `ablage.schreibe_strom` räumt Temp-Dateien nur bei einer Ausnahme auf (`storage.py` Z. 142).
  Der Sync hat keine eigenen Threads. `panda-live-check` gibt bei Signalen schon 128 + Nummer zurück
  (`scripts/runtime/live_check.py`), die Docker-Abnahme von Compose-only belegt 143/130.
- B7 `pilotbericht.auswerten` akzeptiert in `run_end` nur 0, 1, 2, 4.
- B8 Der Kodiernachweis ist `DateiEintrag.kodiert` (bool) plus `quellinhalt_sha256`; Kodierparameter
  stehen nicht im State (`storage/state.py`). Der Skip nach Medien-zweistufig §7.1 und §4.2 vergleicht nur
  Quellinhalt und Intaktheit.
- B9 Kodierdienst (b030578): `main()` prüft Argumente und `PANDA_VIDEO_MAX_MIB` vor dem Log und endet
  sonst mit 4; `service_start` hat keine Felder. `ffmpeg` bekommt `-preset veryslow` fest
  (`net/subprocesses.py` `befehl`).
- B10 x264 schreibt seine Optionen als Kennsatz in die Ausgabe. Probe mit lokalem ffmpeg 5.1.9
  (Image: 7.1.5): `veryslow`/auto → `ref=16 me=umh subme=10`; `medium` mit `-threads 1` vor `-i`,
  `-filter_threads 1` und `-threads 1` nach dem Encoder → `ref=3 me=hex subme=7 threads=1
  lookahead_threads=1`.
- B11 `.dockerignore` schließt `.git` aus; `pyproject.toml` hat `version = "0.1.0"`. Die Runtime-Stage hat
  Python, aber kein git.

**Vermutung:**

- V1 Fehlerseiten mit Status 200 entstehen bei `pluginfile.php` nicht, weil vor der Ausnahme keine Ausgabe
  beginnt. Abgesichert durch die Inhaltsprüfung (§4.4).
- V2 Nutzerhochgeladene HTML-Dateien enthalten die Merkmale aus §4.4 nur selten (z. B. gespeicherte
  Moodle-Seiten). Treffer sind gewollte Fehlalarme (Risiko §8).
- V3 Das Beenden nach einem Signal dauert Sekunden; `stop_grace_period` von 10 s reicht.

## 3. Dateien

```
src/panda_sync/media/encoder_settings.py  neu: VIDEO_PRESET/VIDEO_THREADS lesen und prüfen
src/panda_sync/media/encoding_service.py      Settings vor dem Log prüfen; service_start mit Feldern; an kodiere_strom
src/panda_sync/media/video.py             kodiere_strom(…, preset, threads)
src/panda_sync/net/subprocesses.py        FfmpegAufruf.preset/.threads, _pruefe, befehl
src/panda_sync/build_info.py               neu: version(), commit()
scripts/build/read_build_commit.py         neu: Commit aus .git lesen, ohne git
Dockerfile, .dockerignore                  Stage build-info; nur HEAD, refs/, packed-refs zulassen
src/panda_sync/output/log.py              Positivliste: version, commit, video_preset, video_threads, file_class
src/panda_sync/output/errors.py           os_error, run_aborted
src/panda_sync/media/download.py          kopf(): Ursachen, HTML nur für P7; Moodle-Merkmale prüfen
src/panda_sync/media/sync.py              _fehler: os_error; comparison und file_class in Fehlerzeilen
src/panda_sync/media/file_class.py        neu: Endung → Klasse
src/panda_sync/sources/panda/activities.py, sources/panda/__init__.py   Überspringen ohne fehler
src/panda_sync/run.py, cli.py             RunAborted, Handler, run_aborted, Exit 128 + n
src/panda_sync/output/pilot_report.py     run_end 130/143; version/commit in den Bericht
compose.yaml, template.env, README.md      VIDEO_* nur für encode-videos; Betrieb
```

Architektur bleibt: Prozesse nur in `net/subprocesses.py`, Schreiben nur über `ablage/` und `output/log.py`.
Nur der Kodierdienst importiert `encoder_settings`; der Sync liest keine `VIDEO_*`-Variable
(Architekturtest).

## 4. Verhalten

### 4.1 Kodier-Settings (D64)

- `encoder_settings.read(environ)`: `VIDEO_PRESET` ∈ {`veryslow`, `medium`}, `VIDEO_THREADS` ∈ {`auto`, `1`},
  exakt und klein geschrieben. Fehlt der Wert oder ist er leer → Standard (`veryslow`, `auto`); Compose
  setzt mit `${VIDEO_PRESET:-veryslow}` denselben Standard. Sonst `InvalidSetting(name)`.
- `encode-videos` prüft das zusammen mit den Argumenten und `PANDA_VIDEO_MAX_MIB` vor dem Log.
  Ungültig → eine Zeile auf stderr `error=invalid_call`, `comparison=video_preset` bzw.
  `video_threads`, nie der Wert; Exit 4; kein Log, keine Sperre (Medien-zweistufig §6.1, `Restarting`).
- Der Dienst gibt die Werte an `kodiere_strom` → `aufruf(…, preset=, threads=)`. `FfmpegAufruf` erhält
  `preset` (Standard `veryslow`) und `threads` (Standard `auto`); `_pruefe` lehnt andere Werte ab
  (`subprocess_rejected`), die Unterprozessgrenze bleibt eine feste Liste.
- `befehl`: `-preset <preset>`. Bei `threads=1` zusätzlich `-filter_threads 1` vorn, `-threads 1` vor jedem
  `-i` (Dekoder) und `-threads 1` nach `-c:v libx264` (Encoder). Bei `auto` keine Threadoption: Mit beiden
  Standards ist die Argumentliste identisch zu heute.
- `service_start` trägt `video_preset`, `video_threads`, `version`, `commit`.
- Kein State-Feld, keine Änderung am Kodiernachweis oder am Quellinhalt-Skip (B8): Ein Wechsel kodiert
  nichts neu. Offene Aufträge und ein durch den Neustart abgebrochener Versuch (SIGTERM, Auftrag bleibt
  offen) laufen mit dem neuen Wert.
- `compose.yaml`, Dienst `encode-videos`, `environment`: zusätzlich `VIDEO_PRESET: "${VIDEO_PRESET:-veryslow}"`
  und `VIDEO_THREADS: "${VIDEO_THREADS:-auto}"`. Der Dienst `sync` erhält sie nicht. `template.env`: beide
  Zeilen mit Standard und einem Kommentar (wirkt nur im Kodierdienst; `1` ist mehrfach langsamer; Wechsel
  kodiert nichts neu; wirkt nach `docker compose up -d`).

### 4.2 Build-Kennung (D65)

- `.dockerignore`: zusätzlich `!.git/HEAD`, `!.git/refs/`, `!.git/packed-refs`; alles andere aus `.git`
  bleibt ausgeschlossen, die `.env`-Ausschlüsse bleiben.
- `scripts/build/read_build_commit.py <kontext> <ausgabe>` (nur Standardbibliothek; ausführbar im Git-Index,
  Shebang `#!/usr/bin/env -S python3 -I`):
  1. `<kontext>/.git` ist kein Verzeichnis (Worktree: Datei; fehlt) → `unknown`.
  2. `HEAD` ist 40 oder 64 kleine Hex → das ist der Commit (losgelöst).
  3. `HEAD` ist `ref: refs/<pfad>` mit Pfadsegmenten aus `[A-Za-z0-9._/-]`, ohne `..`, ohne
     führendes `/`, höchstens 255 Zeichen → lose Datei `.git/refs/<pfad>` lesen (nur unter `.git/refs/`,
     kein Symlink); sonst in `packed-refs` die Zeile `<hex> refs/<pfad>` suchen (Kommentar- und
     `^`-Zeilen übergehen).
  4. Gefundener Wert nicht 40/64 kleine Hex, Datei unlesbar, Fehler jeder Art → `unknown`.
  Legt das Elternverzeichnis von `<ausgabe>` an, falls es fehlt (wie `mkdir -p`).
  Schreibt genau eine Zeile in `<ausgabe>`, nie ein Ref-Name, nie Ausgabe auf stdout. Fehlende oder
  ungültige Git-Daten (Fälle 1–4) → `unknown` und Exit 0. Falscher Aufruf (nicht genau zwei Argumente,
  `<kontext>` kein Verzeichnis) oder `<ausgabe>` nicht schreibbar → Exit 4 mit einer festen Zeile auf
  stderr ohne Pfad; der Build bricht dann ab.
- Dockerfile: neue Stage `build-info` auf `${PYTHON_IMAGE}`:
  `RUN --mount=type=bind,source=.,target=/context --mount=type=bind,source=scripts/build/read_build_commit.py,target=/usr/local/bin/read_build_commit.py set -eux; read_build_commit.py /context /build-info/commit;`
  (nackter Kommandoname wie `install_ffmpeg.sh`, Skill `container-style`).
  Der Bind-Mount des ganzen gefilterten Kontexts ist nötig, weil `.git/HEAD` im Worktree fehlt und ein
  `COPY` einer fehlenden Quelle den Build bräche. In der Runtime-Stage als letzte Dateianweisung vor `USER`:
  `COPY --from=build-info /build-info/commit /usr/local/share/panda-sync/build-commit`. Nur diese Datei
  gelangt ins Image; Kommentar der Stage nennt den Zweck.
- `build_info.version()`: `importlib.metadata.version("panda-sync")`, sonst `unknown`; Wert muss
  `[0-9A-Za-z][0-9A-Za-z.+!-]{0,39}` erfüllen, sonst `unknown`. `build_info.commit()`: liest die feste
  Datei, prüft wie oben, sonst `unknown` (lokaler Lauf ohne Image: `unknown`).
- `run_start` (Sync, auch `--dry-run`) und `service_start` tragen `version` und `commit`. Der F-Bericht
  übernimmt beide als Felder `version` und `commit`; fehlen sie in `run_start`, ist der Bericht
  `report_incomplete`.

### 4.3 Diagnose (D66, D74)

- **Ursachenklassen:** `MedienFehler` bekommt `comparison`. `download_reply` gibt es nur noch mit einer
  dieser Klassen:

  | Klasse | Fall |
  |---|---|
  | `login_redirect` | 3xx mit `Location`, aufgelöst gegen die Anfrage-URL, auf PANDA mit Pfad unter `/login/` |
  | `redirect` | jede andere 3xx-Antwort (nicht gefolgt, wie bisher) |
  | `status` | anderer Status als 200/206 und 3xx |
  | `encoding` | `Content-Encoding` ≠ identity |
  | `html_type` | HTML-Content-Type, wo HTML nicht erlaubt ist (§4.4) |
  | `moodle_page` | Merkmal einer Moodle-Seite in einer HTML-Datei (§4.4) |
  | `rule` | ViMP-Antwort nicht aus V3 |

  `_protokolliere_fehler` übernimmt `comparison` von jedem Fehlerobjekt, das eines trägt. Status und
  `Location` erscheinen nicht in der Fehlerzeile: Den Status hat die Requestzeile desselben Requests;
  `Location` wird nur verglichen, nie geloggt.
- **`os_error`:** `_fehler()` bildet `OSError` auf den neuen Code `os_error` ab, `comparison` = errno-Klasse:
  `enospc`, `edquot`, `eacces`, `eperm`, `erofs`, `eio`, `enoent`, `enametoolong`, `emfile`, sonst
  `other`, ohne errno `none`. Alle übrigen Typen aus `_ERWARTET` sind schon explizit abgebildet; der Fallback
  wird `internal_error` mit `location`, nie mehr `download_reply`. Wirkung unverändert: Bereich
  unvollständig, alte Datei bleibt.
- **`file_class`:** neues Logfeld in jeder Fehlerzeile von `medien.verarbeite`, wenn ein Ziel bekannt ist.
  Klasse aus der Endung des letzten Segments des Quellpfads (klein geschrieben); ViMP und YouTube: `video`.

  | Klasse | Endungen |
  |---|---|
  | `pdf` | pdf |
  | `html` | html, htm, xhtml |
  | `text` | txt, md, csv, tex, json, xml |
  | `office` | doc, docx, odt, rtf, xls, xlsx, ods, ppt, pptx, odp |
  | `image` | png, jpg, jpeg, gif, svg, webp, bmp, tif, tiff |
  | `video` | mp4, m4v, mov, mkv, webm, avi |
  | `audio` | mp3, m4a, wav, ogg, flac, aac |
  | `archive` | zip, tar, gz, tgz, bz2, xz, 7z, rar |
  | `code` | py, java, c, h, cpp, js, ts, ipynb, sh |
  | `none` | keine Endung |
  | `other` | alles andere |

- **Positivliste** (`output/log.py`): `version` und `commit` wie §4.2; `video_preset` ∈ {`veryslow`,
  `medium`}; `video_threads` ∈ {`auto`, `1`}; `file_class` aus der Tabelle. Die `comparison`-Werte erfüllen das
  bestehende Bezeichnermuster. Der F-Bericht akzeptiert die neuen Felder in Nicht-Request-Zeilen.

### 4.4 HTML aus `pluginfile.php` (D67, D73)

- `kopf(antwort, *, allow_html=False)`: HTML-Content-Type (`text/html`, `application/xhtml+xml`) ist nur
  erlaubt, wenn `allow_html`. `lade()` setzt `allow_html`, wenn `antwort.regel == "P7"` und die Endung des
  Quellpfads ohne Beachtung der Schreibweise `.html`, `.htm` oder `.xhtml` ist. Für V3, Y3 und andere Endungen bleibt es `html_type`. Die
  Prüfungen auf Status (3xx eingeschlossen) und Encoding laufen vorher wie bisher.
- **Inhaltsprüfung:** Für jede P7-Datei mit HTML-Endung, unabhängig vom Content-Type, prüft `lade()` nach
  vollständigem, vom Prüfer des Laufregisters geprüftem `schreibe_teil` und vor der Rückgabe, also bevor
  `bestaetige` sie nach `data/` schreibt, die ganze Teildatei auf diese Merkmale (ASCII, ohne Groß-/
  Kleinschreibung, über Chunkgrenzen hinweg): die Zuweisung `(?<![a-z0-9_$.])m\.cfg\s*=` als Muster, nicht
  als Teilstring (so bleibt etwa `system.cfg` erlaubt), dazu die Teilstrings `sesskey`, `logintoken`,
  `page-login-index` und `data-rel="fatalerror"`. Die Überlappung zwischen Chunks deckt die längste
  mögliche Fundstelle ab (Muster mit Leerraum: Leerraum vor `=` auf 64 Zeichen begrenzt). Ebenso beim Wiederverwenden eines vollständigen Quellcaches. Treffer → Teil
  löschen, `teile`-Eintrag entfernen und speichern, `download_reply` mit `moodle_page`.
- Eine unveränderte, intakte Zieldatei (Validatoren gleich, ohne Body) wird nicht erneut geprüft.
- Heruntergeladene HTML-Dateien werden nicht umgeschrieben (spec §7.2 Nachtrag). Request-Policy und
  Secretprüfung bleiben unverändert: Ein Secret des Laufs, etwa der eigene `sesskey`, löst wie bei jeder
  Datei schon beim Schreiben der Teildatei `secret_in_output` aus.
- `--dry-run`: kein Body, keine Inhaltsprüfung, geplant `download` wie bisher.

### 4.5 Absichtliche Überspringungen

- Quiz (D42) und Workshop (D44): `step=activity_skipped`, `level=info`, `source=panda`, `ids=[cmid]`,
  `comparison=blocked_d42` bzw. `blocked_n27`, kein `error`.
- Kurs mit belegter Lehrendenrolle (D54): `step=course_skipped`, `level=info`,
  `comparison=role_teaching`, kein `error`. Unklare Rolle bleibt Warnung mit `error=role_unclear` und
  Exit 1.
- Policy-Ablehnungen mit `blocked_*` bleiben Ablehnungen (Warnung mit `error`); sie treten nur auf, wenn
  Code eine gesperrte Seite anfragt.

### 4.6 Abbruch per Signal im Sync (D72)

- `run.py`: `RunAborted(BaseException)` mit `signum`. `cli.main` setzt als Erstes, vor Verzeichnisprüfung
  und Sperrwartezeit, Handler für SIGTERM und SIGINT. Der erste Handleraufruf setzt beide Signale auf
  `SIG_IGN` und wirft `RunAborted`; weitere Signale bleiben wirkungslos.
- Das Ausrollen nutzt die vorhandenen Aufräumpfade: Temp-Dateien weg (`schreibe_strom`), Teildateien nach
  den bisherigen Regeln, Transport geschlossen, Ablagesperre frei. Der Sync hat keine eigenen Threads (B6).
- `cli` fängt `RunAborted` vor dem allgemeinen `BaseException`-Zweig ab. Mit offenem Log: `run_aborted`
  (`level=warning`, `error=run_aborted`, `comparison=sigterm|sigint`), dann `run_end` mit
  `metric=exit_code`, `value` = 128 + Signal, `count` = Bereiche bis dahin. Ohne Log (vor dem Öffnen):
  nur die erste Zeile auf stderr. Exit 143 bzw. 130.
- Nach einem Abbruch: kein `state.vermerke_lauf`, keine Löschung, keine Health-Auswertung. Das hält das
  Ende kurz und lässt Health keinen halben Lauf als Vergleich nutzen.
- Endabschnitt: Unmittelbar vor `state.vermerke_lauf` (bzw. vor dem regulären `run_end`, wenn kein
  Vermerk folgt, etwa bei `--dry-run`) setzt `cli` beide Signale auf `SIG_IGN`. Ein Signal danach wirkt
  nicht mehr: Vermerk und reguläres `run_end` werden vollständig geschrieben, der berechnete Code
  gilt. So entsteht nie ein Vermerk ohne `run_end` oder ein zweites `run_end`.
- `panda-start` ersetzt sich per `exec` und ändert nichts. `panda-live-check` gibt weiter 128 + n zurück;
  der F-Bericht akzeptiert `run_end` mit 130 oder 143, ist dann `vollstaendig: false` und führt
  `run_aborted` in `error`.

## 5. fail-closed-Fälle

| Fall | Ergebnis |
|---|---|
| `VIDEO_PRESET` = `slow`, `Medium`, `veryslow ` (Leerzeichen); `VIDEO_THREADS` = `0`, `2`, `AUTO` | Exit 4 vor Log und Sperre, Wert nie ausgegeben |
| `FfmpegAufruf` mit anderem Preset oder anderer Threadzahl | `subprocess_rejected`, kein Prozess |
| `.git` fehlt oder ist eine Datei; `HEAD` leer, kaputt, mit `..`, auf fehlenden Ref; Ref-Wert kein Hex | `commit=unknown`, Exit 0, Build läuft weiter |
| Commit-Leser falsch aufgerufen oder Ziel nicht schreibbar | Exit 4, Build bricht ab |
| Build-Commit-Datei im Image fehlt oder ist ungültig; Paketversion fehlt | `unknown` im Log |
| 3xx aus P7, auch auf `/login/` | nicht gefolgt; `redirect` bzw. `login_redirect`; alte Datei bleibt |
| 404/403/407 mit Fehlerseite | `status`; alte Datei bleibt |
| HTML aus V3 oder Y3; HTML aus P7 mit Endung ≠ `.html`/`.htm`/`.xhtml` (z. B. `x.pdf`) | `html_type`, nichts sichtbar |
| HTML-Endung (beliebige Schreibweise) mit Moodle-Merkmal, auch geteilt über eine Chunkgrenze oder als `application/octet-stream` | `moodle_page`, Teil gelöscht, nichts sichtbar |
| HTML mit dem `sesskey` des Laufs | `secret_in_output` wie bisher |
| `OSError` ohne bekannte errno-Klasse bzw. ohne errno | `os_error` mit `other` bzw. `none` |
| Secret im Dateinamen eines fehlerhaften Downloads | nur `file_class`, kein Name |
| zweites Signal während des Beendens | ignoriert, genau ein `run_end` |
| Signal im Endabschnitt (nach `SIG_IGN` vor dem Vermerk) | ignoriert; regulärer Code, Vermerk und genau ein `run_end`, kein `run_aborted` |
| Signal beim Warten auf die Ablagesperre | stderr-Zeile, Exit 128 + n, keine Logdatei |

## 6. Pflichten → Tests (Test zuerst)

Δ0 wie in AP A §4. Signaltests starten `panda-sync` als echten Unterprozess gegen den lokalen Mock aus
`tests/helpers/`.

| # | Pflicht | Test (Datei) | Erwartung |
|---|---|---|---|
| OD1 | Settings beim Dienststart (D64) | `media/test_encoder_settings.py`, `media/test_encoding_service.py` | fehlend und leer → `veryslow`/`auto`; alle Werte aus §5 → Exit 4, zehn Starts ohne Logdatei, stderr ohne den Wert; gültige Werte erreichen `kodiere_strom` |
| OD2 | ffmpeg-Aufruf | `net/test_subprocesses.py` | Standards → Argumentliste gleich der Liste von heute (fest im Test); `medium` → `-preset medium`; `1` → `-filter_threads 1`, `-threads 1` vor jedem `-i`, `-threads 1` nach dem Encoder; anderer Wert → abgelehnt, kein Prozess |
| OD3 | Wirkung in der Ausgabe | `media/test_video.py` (echtes ffmpeg, kurzer Clip) | `medium`/`1` → Kennsatz enthält `subme=7`, `me=hex`, `threads=1`, `lookahead_threads=1`; Standard → bisherige E5-Prüfungen (`subme=10`, `me=umh`, `ref=16`) grün |
| OD4 | kein Neukodieren | `media/test_encoding_service.py`, `media/test_two_stage.py` | Eintrag `kodiert` mit Quellinhalt, Dienst mit `medium` → kein Auftrag, Ziel bytegleich; Sync mit bytegleicher ViMP-, YouTube- und Direktquelle → 0 Aufträge; offener Auftrag wird mit dem aktuellen Wert kodiert (Spion auf `befehl`) |
| OD5 | `service_start` | `media/test_encoding_service.py` | Zeile mit `video_preset`, `video_threads`, `version`, `commit`; keine `log_field_inadmissible` |
| OD6 | Compose und Vorlage | `test_compose_contract.py` | `encode-videos` hat genau `PANDA_VIDEO_MAX_MIB`, `VIDEO_PRESET`, `VIDEO_THREADS` mit Standards; `sync` hat kein `VIDEO_*`; `template.env` nennt beide mit Standard; Architekturtest: nur der Dienst importiert `encoder_settings` |
| OD7 | Commit-Leser | `test_read_build_commit.py` (neu, mit `tmp_path`) | losgelöst 40 und 64 Hex; loser Ref; nur `packed-refs` (mit Kommentar- und `^`-Zeilen); loser Ref vor `packed-refs`; `.git` als Datei; `.git` fehlt; `HEAD` leer, kaputt, `ref: refs/../x`, Symlink-Ref, fehlender Ref, Ref-Wert großgeschrieben oder 41 Hex → `unknown`, Exit 0, leeres stdout/stderr; Ausgabe nie ein Ref-Name; kein, ein oder drei Argumente, `<kontext>` kein Verzeichnis, Ziel in nicht schreibbarem Verzeichnis → Exit 4, stderr ohne Pfad; Elternverzeichnis von `<ausgabe>` fehlt → wird angelegt, Exit 0; Aufruf über den nackten Namen (ausführbares Bit im Index, Shebang) |
| OD8 | Image-Vertrag | `test_build_contract.py` (neu, liest Dockerfile und `.dockerignore`) | `.dockerignore` lässt aus `.git` genau `HEAD`, `refs/`, `packed-refs` zu und schließt `.env*` weiter aus; Stage `build-info` mit Bind-Mount; Runtime kopiert aus ihr nur `/build-info/commit`; kein `COPY .git` |
| OD9 | `build_info` und `run_start` | `test_build_info.py`, `test_cli.py`, `output/test_pilot_report.py` | Datei mit gültigem Commit → Wert; fehlend, ungültig, mit Zeilenrest → `unknown`; `run_start` mit `version` und `commit`, auch bei `--dry-run`; F-Bericht übernimmt beide; `run_start` ohne sie → `report_incomplete` |
| OD10 | Positivliste | `output/test_log.py` | neue Felder positiv; `commit` großgeschrieben, 39/41 Hex, Ref-Name, `version` mit Leerzeichen, unbekannte `file_class`, `video_preset=slow` → im strengen Modus abgelehnt, sonst `log_field_inadmissible` |
| OD11 | Ursachenklassen | `media/test_download.py`, `media/test_diagnoses.py` | je Klasse aus §4.3 ein Fall → genau diese Klasse in `comparison`; synthetisches Secret in `Location`-Query und Pfad → nirgends in Log, stderr, State; Fehlerzeile ohne `status`, Requestzeile mit `status`; jede Stelle, die `download_reply` wirft, setzt eine Klasse (Test über alle Fälle) |
| OD12 | `os_error` | `media/test_sync.py` | injiziertes `OSError` beim Schreiben und beim Lesen mit ENOSPC, EACCES, EIO, unbekannter errno, ohne errno → `os_error` mit `enospc`, `eacces`, `eio`, `other`, `none`; Bereich unvollständig, alte Datei bytegleich; kein `download_reply` |
| OD13 | `file_class` | `media/test_file_class.py`, `media/test_diagnoses.py` | Tabelle §4.3 vollständig; großgeschriebene Endung; Name mit synthetischem Secret und Fehler → nur `file_class`, Secret nirgends |
| OD14 | HTML aus P7 erlaubt | `media/test_download.py`, `sources/panda/test_run_panda.py` (Ordner-Fixture mit `index.html`) | `text/html` 200 → Datei bytegleich in `data/`, State-Eintrag, Kursbereich vollständig, Exit 0; zweiter Lauf mit gleichem `ETag` → kein Body; `.htm` und `.xhtml` ebenso |
| OD15 | HTML fail-closed | `media/test_download.py`, `media/test_diagnoses.py` | 303 auf `/login/index.php` → `login_redirect`, Δ0 (kein Folgerequest); 404 mit Fehlerseite → `status`; je Merkmal aus §4.4 → `moodle_page`, kein Teil, keine Datei, alte Datei bytegleich, Bereich unvollständig; Merkmal über eine Chunkgrenze; `.html` als `application/octet-stream` mit Merkmal → `moodle_page`; `x.pdf` als `text/html` → `html_type` (H1-Vorstufe aus AP-E bleibt grün); `INDEX.HTM` als `text/html` ohne Merkmal → übernommen, mit Merkmal → `moodle_page`; Datei mit `system.cfg = 1` und `M.cfgx` → übernommen, mit `M.cfg = {` und `M.cfg={` → `moodle_page`; HTML aus V3 und Y3 → `html_type`; HTML mit dem `sesskey` des Laufs → `secret_in_output`; vollständiger Quellcache mit Merkmal → `moodle_page` |
| OD16 | Überspringen ohne Fehler | `sources/panda/test_activities.py`, `sources/panda/test_run_panda.py`, `output/test_pilot_report.py` | Quiz und Workshop → `activity_skipped`, `info`, `comparison` wie §4.5, kein `error`; Lehrendenkurs → `course_skipped` ohne `error`, Exit 0; unklare Rolle unverändert Exit 1; Kompaktzeile ohne `error=`; F-Bericht ohne `blocked_d42` in `error` |
| OD17 | Abbruch per Signal | `test_cli_signals.py` (neu, Unterprozess) | SIGTERM während eines langsamen P7-Bodys → Exit 143, Log endet mit `run_aborted` (`sigterm`) und genau einem `run_end` mit 143; SIGINT → 130; keine `.tmp-*` unter `data/` und `state/`, Ziel unverändert, `state.json` gültig und `laeufe` unverändert; direkt danach startet ein zweiter Sync ohne Warten; zweites Signal 50 ms nach dem ersten → weiter genau ein `run_end`; Signal beim Warten auf eine gehaltene Ablagesperre → 143 ohne Logdatei; `--dry-run` ebenso; Signal im Endabschnitt (Spion hält vor `vermerke_lauf` an, Signal gesendet, dann weiter) → regulärer Code, Vermerk geschrieben, genau ein `run_end`, kein `run_aborted`; über `panda-start` gleicher Code; `panda-live-check` → 143, Bericht `vollstaendig: false` mit `run_aborted` |
| OD18 | Doku | Schritt 8 | README und `template.env` nennen `VIDEO_PRESET`/`VIDEO_THREADS` mit Wirkung und Standard, Build-Kennung im Log, Exit 130/143; `git diff --check` sauber |

**Docker-Abnahme** (Root, ohne Uni- und YouTube-Verkehr): Build im Hauptcheckout → `commit` in `service_start`
gleich `git rev-parse HEAD`; Build aus einem Worktree → `unknown`, Build erfolgreich; im Runtime-Image kein
`.git`, nur `/usr/local/share/panda-sync/build-commit`. `VIDEO_PRESET=medium` in einer synthetischen
`.env`, `docker compose up -d encode-videos` → `service_start` mit `medium`; `VIDEO_PRESET=slow` →
`Restarting`, keine neue Logdatei. `docker compose config --quiet` → 0; `sync` ohne `VIDEO_*` im
aufgelösten Environment (nur per Assertion geprüft, nicht ausgegeben).

## 7. Schritte (Test zuerst; je Schritt ein Conventional Commit)

Basis: `main` nach Medien-zweistufig und Paket 2; Worktree und Branch `feat/ops-diagnostics`.

| # | Schritt | Prüfung → erwartet |
|---|---|---|
| 0 | Dieses Doku-Delta → unabhängiges Review → Freigabe nach D71; `docs: define operations and diagnostics package` | Review freigabefähig; `git diff --check` sauber |
| 1 | `feat(encode): make video preset and threads configurable` (OD1–OD6) | `uv run pytest tests/media/test_encoder_settings.py tests/net/test_subprocesses.py tests/media/test_video.py tests/media/test_encoding_service.py tests/test_compose_contract.py -q` grün |
| 2 | `feat(build): record the build commit in the image` (OD7, OD8) | `uv run pytest tests/test_read_build_commit.py tests/test_build_contract.py -q` grün |
| 3 | `feat(log): log version and commit at start` (OD5 Rest, OD9, OD10) | `uv run pytest tests/test_build_info.py tests/test_cli.py tests/output -q` grün |
| 4 | `feat(media): classify download failures in the log` (OD11–OD13) | `uv run pytest tests/media -q` grün |
| 5 | `fix(media): keep HTML files from Moodle folders` (OD14, OD15) | `uv run pytest tests/media tests/sources/panda -q` grün |
| 6 | `fix(log): log intentional skips without error codes` (OD16) | `uv run pytest tests/sources/panda tests/output -q` grün |
| 7 | `feat(cli): end aborted runs with a logged exit code` (OD17) | `uv run pytest tests/test_cli_signals.py tests/test_live_check.py -q` grün |
| 8 | `docs: describe encoder settings, build id and abort codes` (OD18) | Referenzsuche `veryslow` in README und `template.env` → nur gewollte Treffer |
| 9 | Abnahme: volle Suite, Docker-Abnahme (§6), unabhängiges Code-Review (D71) | §10 |

## 8. Risiken

| Risiko | Gegenmaßnahme |
|---|---|
| `VIDEO_THREADS=1` mit `veryslow` auf einem schwachen Server überschreitet die Frist 600 s + Dauer → `ffmpeg_timeout` → Verwerfen und Neuladen je Sync (D63) | Messung AP-E (16 Kerne): 1 Thread kodiert etwa doppelt so schnell wie Echtzeit, also innerhalb der Frist; Vorlage nennt die Verlangsamung; bei `ffmpeg_timeout` im Dienstlog `medium` wählen. Keine neue Frist-Konfiguration |
| Ablage mit gemischten Presets | gewollt (D64: kein Neukodieren) |
| Moodle-Seite ohne jedes Merkmal mit HTML-Endung | Restrisiko, in spec §7.2 benannt; Status- und Umleitungsprüfung greifen vorher (B4) |
| Fehlalarm: hochgeladene HTML-Datei enthält ein Merkmal (V2) | fail-closed gewollt; sichtbar als `moodle_page` mit `file_class=html` und cmid, Bereich unvollständig |
| Builds aus Worktrees zeigen `commit=unknown` | akzeptiert (D65); Betrieb baut aus dem Hauptcheckout |
| `.git/refs/` und `packed-refs` im Buildkontext | nur in der Stage `build-info`, nie im Image; enthalten keine Secrets |
| Signal während eines blockierenden Lesens | Python wiederholt unterbrochene Systemaufrufe erst nach dem Handler (PEP 475), die Ausnahme greift; OD17 prüft das |
| SIGKILL nach `stop_grace_period` | kein `run_end`; Kernel gibt die Sperre frei; wie heute |
| Kodierdienst ändert sein Signalverhalten nicht | bewusst außerhalb (Medien-zweistufig §6.2) |

## 9. Ersetzte Aussagen

- [Medien-zweistufig](Medien-zweistufig.md) §3 „Keine neue Konfiguration“: gilt nicht mehr für Preset und
  Threads (D64); §9 und M16 „nur `PANDA_VIDEO_MAX_MIB`“: jetzt drei Variablen; M24 `veryslow`: Standard.
- [AP-E](AP-E.md) §2.3 „Erhalt … HTML statt Datei“ und §4, Zeile „H1 Vorstufe“: HTML bleibt abgelehnt außer
  nach §4.4; der Fall „200 `text/html` statt PDF“ bleibt abgelehnt.
- [AP-A](AP-A.md) §2.3 Positivliste: ergänzt um die Felder aus §4.3.
- spec §6 Exit-Codes: ergänzt um 130/143.

## 10. Definition of Done

- `uv run pytest -q` grün, ohne Netz; jede Zeile OD1–OD18 hat einen Test; jeder Abgelehnt-Fall mit Δ0.
- Docker-Abnahme aus §6 durch den Root.
- README und `template.env` aktualisiert; `git diff --check` sauber; Commits nach Conventional Commits über
  `.githooks/pre-commit`, ohne `--no-verify`.
- Unabhängiges Review (D71) ohne Befunde high oder critical.

## Abschluss

Entwurf 2026-11-04, vor dem Code-Review.

- **Auftrag:** Root-Agent: Plan ops-diagnostics (Paket 3, OD1–OD18) testfirst umsetzen, mit den englischen Namen
  nach D75 und dem Nachtrag 2026-11-04. Umgesetzt wurde der Planstand von `edc5172` (letzte Änderung der Plandatei vor
  der Basis). Nutzerentscheidungen: D64–D67, D72; Root-Ausformungen D73, D74, D79.
- **Basis-Commit:** 6356c1c
- **Commits:**
  - Umsetzung: 151b67e (encode: preset, threads), 1fe9500 (build: Commit im Image), 3ab50d5 (log: version,
    commit), 4a0e9ce (media: Ursachenklassen, `os_error`, `file_class`), 523b2d2 (media: HTML aus P7),
    c6c92e0 (log: Überspringen ohne `error`), 7589ad5 (cli: Abbruch per Signal), b7b3773 (docs: README).
  - ffd310a: Merge von `main` 0343f95, ohne Konflikte.
  - 8eea8ee: Merge von `main` 9750d5c (repo-layout-spec, nur Doku: D118–D134, spec §6.1, Pläne repo-layout*), ohne
    Konflikte.
  - 008a374: `test(architecture)`, der Architekturtest prüft jetzt wirklich `sources/`.
  - Review-Runde 1: f585d01 (OD-R1), 125842f (OD-R2), 54673c5 (OD-R3).
- **Suite:**
  - Baseline auf 6356c1c: `2126 passed in 156.09s`.
  - Nach jedem Schritt grün; nach Schritt 7 `2425 passed in 171.42s`.
  - Nach dem Merge von `main` 0343f95: `2425 passed in 172.63s`; nach dem Merge von `main` 9750d5c:
    `2425 passed in 174.81s`.
  - `rename_to_english.py check` und `check-contracts`: je 0 Befunde. `git diff --check` sauber.
- **Docker-Abnahme:** Wegwerfklon in `/tmp`, Compose-Projekt `pkg3-accept`, eigenes Image-Tag, Volumes des
  Projekts, kein Bind-Mount. Die Ressourcen sind danach entfernt.
  - **Compose:** `docker compose config --quiet` ergibt 0. Per Assertion: `sync` ohne `VIDEO_*`;
    `encode-videos` genau `PANDA_VIDEO_MAX_MIB`, `VIDEO_PRESET`, `VIDEO_THREADS`.
  - **Build aus dem Klon:** `HEAD` ist ein loser Ref. Die Build-Commit-Datei enthält
    `008a3741f784013dc08a61a507810059741b9faf`, gleich `HEAD`. `build_info` im Image ergibt
    `0.1.0 008a3741…`.
  - **packed-refs:** Zweiter Klon nach `git pack-refs --all`, Stage `build-info` → derselbe Commit.
  - **Build aus dem Worktree:** `.git` ist eine Datei → `unknown`, Build mit Exit 0.
  - **Buildkontext:** Eine Listing-Stage (`--output type=cacheonly`) zeigt aus `.git` nur `HEAD`,
    `packed-refs` und `refs/…`, dazu 0 `.env*`-Dateien.
  - **Skript und Shebang:** Die Stage `build-info` ruft `read_build_commit.py` über den nackten Namen auf (`DONE`).
    Damit wirken das ausführbare Bit über den Bind-Mount und `#!/usr/bin/env -S python3 -I`. `env -S` läuft
    auch im Image.
  - **Runtime-Image:** kein `.git`, `packed-refs` oder `read_build_commit.py`; nur
    `/usr/local/share/panda-sync/build-commit` (41 Byte).
  - **Kodierdienst, `VIDEO_PRESET=medium`, `VIDEO_THREADS=1`:** Synthetischer Auftrag, ffmpeg 7.1.5.
    - `service_start version=0.1.0 commit=008a3741… video_preset=medium video_threads=1`.
    - Danach `job_start`, `ffmpeg` mit Wert 0 und `job_taken_over`.
    - x264-Kennsatz: `subme=7`, `me=hex`, ` threads=1 `, `lookahead_threads=1`; kein `subme=10`, kein `me=umh`.
  - **Kodierdienst ohne Werte:** `service_start … video_preset=veryslow video_threads=auto`. Kennsatz
    `subme=10`, `me=umh`, `ref=16`, kein ` threads=1 `. Das zuvor kodierte Video blieb unverändert (`subme=7`).
  - **`VIDEO_PRESET=slow`:** Container `restarting`, Exit 4, 8 Neustarts in 25 s; stderr je Versuch
    `error=invalid_call comparison=video_preset`, ohne den Wert. Kodierdienst-Logs vorher 2, nachher 2.
  - **SIGTERM per `docker compose stop sync`:**
    - Laufender Lauf (Zugangsdatei als FIFO, blockiert vor jedem Request; `network_mode: none`): Exit 143. Log:
      `run_start`, `run_aborted` (`warning`, `sigterm`), `run_end` mit Wert 143; 0 Requestzeilen.
    - Wartend auf die Ablagesperre: Exit 143, stderr `[panda-sync][WARN] error=run_aborted comparison=sigterm`;
      Sync-Logs vorher 2, nachher 2.
  - **Zwischenfall:** Ein erster Stop-Versuch mit `PANDA_SOURCE=uni-web` brauchte keine Zugangsdaten. Der Sync
    versuchte deshalb W1 und W2 und lief durch. Wegen `network_mode: none` endeten beide mit `connect_error`;
    nichts verließ den Container. Der Lauf endete regulär mit Exit 1.
  - Nach den Korrekturen aus Review-Runde 1: `2440 passed in 174.31s`.
- **Abweichungen vom Plan:**
  1. `video_preset` und `video_threads` kamen schon in Schritt 1 in die Positivliste, weil der strenge
     Testlog im Dienst das verlangt. `file_class` kam in Schritt 3 dazu.
  2. HTML aus Y3 meldete der YouTube-Pfad zunächst als `youtube_version`. Mit OD-R2 behoben; keine Abweichung mehr.
  3. Nach einem Abbruch oder ab dem Endabschnitt bleiben SIGTERM und SIGINT bis zum Prozessende ignoriert.
     `cli.main` stellt die alten Handler nur her, wenn beides nicht eintrat. Grund: Ein zweites Signal nach
     schnellem Ausrollen beendete den Prozess sonst mit -2. Seit OD-R3 gilt das auch im Zweig `internal_error`
     und in der Schlussbereinigung von `_with_lock`. `tests/conftest.py` stellt die Handler je Test her.
  4. Testinfrastruktur:
     - `Route.pause_after` im Testserver;
     - `tests/helpers/signal_sync.py` startet die echte CLI als Unterprozess mit umgeleitetem Transport und
       Socket-Sperre;
     - `encode_jobs()` nimmt Settings.
  5. Neue Felder und Codes stehen als Identitätseinträge in `scripts/dev/english_contracts.toml`, neue
     englische Wörter in `english_words.toml`; beides verlangen `test_english_contracts` und `check`.
- **Vorgefundene Probleme:**
  - `test_sync_and_sources_without_encoding_and_subprocess` durchsuchte `quellen/` und prüfte damit keine
    Quelle. Behoben in 008a374; der Test ist danach grün.
  - Pytest-Artefakt, auch auf 6356c1c: Werden Testdateien aus `tests/media` gemischt mit `tests/*.py`
    übergeben, fehlen Fixtures („fixture 'clips' not found“). Die volle Suite ist nicht betroffen.
- **Review-Runden:**
  - Runde 1 (`.local/agents/reviews/ops-diagnostics-r1.json`): freigabefähig, drei Befunde low, alle testfirst behoben.
    - OD-R1: Der Lookbehind von `M.cfg =` hatte am Fensteranfang nach einer Chunkgrenze keinen Kontext.
      `system.cfg = 1` mit `m` bei Offset 65408 + k·65536 wurde als `moodle_page` verworfen. Rot: 3 Tests (65408,
      130944, Loader). Behoben in f585d01: ein Byte mehr Überlappung, Suche ab dem zweiten Byte jedes Folgefensters.
    - OD-R2: HTML aus Y3 kam als `youtube_version`. Rot: 2 Tests (YouTube-Pfad, `_check_piece`). Behoben in
      125842f: `html_type` geht als `download_reply` durch; die übrigen Kopffehler bleiben `youtube_version`.
    - OD-R3 (a): Die Handler wurden vor dem `try` von `cli.main` gesetzt; ein Signal dort ergab einen
      unbehandelten `RunAborted`. (b): Ein Signal im Zweig `internal_error` oder im `finally` von `_with_lock`
      ergab 143 ohne `run_aborted`/`run_end` im Log. Rot: 3 Tests. Behoben in 54673c5: Installation im `try`;
      beide Stellen ignorieren weitere Signale wie der Endabschnitt. Rest: ein Fenster von wenigen
      Bytecodes zwischen Auslösen der Ausnahme und Eintritt in den Zweig; dort endet der Lauf mit 143 und der
      stderr-Zeile.
  - Runde 2: ausstehend.
