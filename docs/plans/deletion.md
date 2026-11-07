# Plan deletion: Löschsteuerung (AP G)

Status: Entwurf 2026-11-07, Freigabe von Spec und Plan nach D71; Ausformung von D172 und D212 sowie Root-Annahmen in
D280–D292 provisorisch, nachträglich beim Nutzer zu bestätigen · Spec-Paket: [deletion-spec](deletion-spec.md) ·
Grundlage: [decisions.md](../decisions.md) D30, D40, D106, D149, D154, D159, D172, D195, D212, D217, D234, D280–D292;
[spec.md](../spec.md) Garantie 5, §5.1, §5.3–§5.6, §6, §7.2, §7.3, §8 E21.

**Reihenfolge (Nutzer 2026-11-07, wörtlich):** „andere prios bitte. Buf packet, AP G, Dauerdienst, eownload passes,
dann moodle Abdeckung“. Die Umsetzung beginnt nach dem Bug-Paket (`fix/known-bugs`) auf dem dann aktuellen `main`.
Code- und Zeilenangaben gelten für `main` 56490aa und sind vor Schritt 1 neu zu suchen. Überschneidungen mit scheduler
und moodle-coverage: §11.

## 1. Ziel und Abgrenzung

Ziel: Der Sync spiegelt auch das Verschwinden. Was eine Quelle in einem vollständig gelesenen Bestand nicht mehr zeigt,
entfällt lokal; Kurse außerhalb des Fensters entfallen ohne Rückfrage (D212). Schutzregeln entscheiden automatisch; ein
Dienst ohne Aufsicht verliert nie Daten durch unvollständiges Lesen (Garantie 5).

In diesem Paket:

1. Löschphase am Laufende je Bereich, nur in Gesamtläufen (D280), nur Eigenes (D281).
2. Verschwundene Dateien, Aktivitäten, Abschnitte, Ankündigungen und Termine je Art (D282), D40-Inhalt (D283),
   ältere Fassungen (D291).
3. Health: Basis, H2, H3, M, H4, Erstlauf, Mindestbestand, Bestätigung, Exit 2 (D284–D286, D292).
4. Kurse außerhalb des Fensters und verschwundene Kurse mit Fensterschutz (D287), allgemeiner Teil älterer Semester
   (D288).
5. Kalender: `retired_stores` (D289).
6. Log, Katalog, README, Fehlerinjektion an jedem Lösch-Kill-Punkt, Docker-Abnahme.

**Nicht in diesem Paket:**

- Zeitplan (Paket scheduler, D195); Temp-Dateien (D159 unverändert; `.tmp-*` unter `state/` ohne Journal bleiben, siehe
  Risiko R10).
- Änderung der Kalender-Bestätigung „späterer Lauf mit Exit 0“ für KH2/KH3 fremder Ursachen (offene Frage F-DEL1 in
  §13).
- Aufräumen von `submissions/`, Volumes und Hostordnern (nur der Nutzer, D154 (5)).
- Ein Dry-run (D158).

## 2. Befunde (Code `main` 56490aa)

- B1 Nichts Verschwundenes wird gelöscht: `write_panda`, `write_paul`, `write_uni_web` erhalten immer
  `delete=frozenset()` (`sources/panda/__init__.py` Z. 142, `paul.py` Z. 172, `uni_web.py` Z. 211); `merge` behält
  dann jeden alten Termin (`events/merge.py` Z. 19–39). Manifest-Einträge werden nur angelegt und aktualisiert
  (`writing.py` Z. 988–990). README Z. 56–57: „Health-, Löschsteuerung und Zeitplan folgen in AP G“.
- B2 Vorhandene Löschwege: `Storage.delete` (`rmtree`/`unlink`, „AP G makes the decision“, `storage.py` Z. 299–308),
  `delete_file` (nur reguläre Dateien, Z. 310–321), `remove_empty_folder` (Z. 323–335), `delete_state` (Z. 413–420),
  `delete_part` (Z. 259–263); `put(path, None)` für erzeugte Dateien (Z. 287–297). Gezielte Löschungen gibt es nur in
  `drop_not_own_files` (D151, `writing.py` Z. 818–838), `_drop_review_files` (D156, Z. 1081–1090), `_leave_folder`
  beim Einklappen (Z. 543–548), der Umstellung (`migration.py`) und dem Temp-Aufräumen (D159).
- B3 Bereiche: `Area(name, status, error)` mit `COMPLETE`, `INCOMPLETE`, `DEFERRED` (`run.py` Z. 38–48); `exit_code`
  liefert 2 bei `DEFERRED` (Z. 51–57), aber kein Code setzt `DEFERRED`. Namen u. a. `panda:course-list`,
  `panda:course:<id>`, `panda:announcements:<id>`, `panda:grades:<id>`, `panda:events-ics`, `panda:events-month-view`,
  `panda:events-html:<id>`, `panda:encoding`, PAUL-Bereiche je Monat bzw. Prüfungsliste (`paul.py` Z. 119, 139),
  `uni-web:table`, `uni-web:deadlines`, `rules:<sem>`.
- B4 Health: `State.health` (`dict[str, float]`) und `State.deferred` (`list[str]`) stehen nur im Schema
  (`state.py` Z. 219–220, 253–254), werden von der Umstellung übernommen (`migration.py` Z. 630) und nie geschrieben
  oder gelesen. H2–H4 sind nicht umgesetzt; `write_panda` hat nur den Haken „H4 can withdraw read completeness“
  (`events/panda.py` Z. 490–492). Ein Mindestbestand wird nicht geprüft.
- B5 `runs`: `Run(time, exit_code, scope)`, höchstens 100 (`state.py` Z. 26, 189–210); `scope = "partial"` bei
  `--source` oder `--course`, sonst `full`, auch wenn das Fenster Kurse auslässt (`cli.py` Z. 279). `record_run` fehlt
  bei Signal, Exit 4 und internem Fehler.
- B6 Zuordnung: `state.files[]` (`FileEntry`) hat `source_path` und `local_path`, aber weder Kurs noch cmid; die
  Zugehörigkeit folgt aus dem Ordner von `local_path`. Manifest: `courses`, `sections`, `activities` (optional
  `file: true`), `announcements`, `grade_items`, `reviews` (`manifest.py` Z. 15, 89–123); `carry()` trägt Pfade nach
  (Z. 140–152). Teile `parts[<sha256(target)[:16]>]`, Kodieraufträge `encoding_jobs[k].copies[]` mit `target`,
  `course`, `cmid`. `_targets()` sammelt alle Pfade aus Dateien, Teilen und Kopien (`writing.py` Z. 196–201).
- B7 Ältere Fassungen: Ein neuer Quellpfad unter gleichem Namen erhält `<name>~<sha256(source_path)[:8]>`
  (`media/folders.py` Z. 83–95, `paths.py` Z. 25–28); alte Datei und Eintrag bleiben (`media/sync.py` Z. 67–70; Plan
  operator-config R13). `flatten_deferred` lässt den Ordner dann stehen (`writing.py` Z. 291, 315).
- B8 Fenster: `in_scope` (`sources/panda/semester.py` Z. 31–35), `course_skipped` mit `outside_window`
  (`sources/panda/__init__.py` Z. 147–163). Nicht abgerufene Kurse behalten Ordner, State und Bestand (OC6).
- B9 Terminbestände: `events/store.write` schreibt `state/events/<key>.json` und dann die Kopie in `data/`
  (`events/store.py` Z. 44–63); niemand entfernt einen Bestand.
- B10 Kalender: `reconcile.plan` (`services/calendar-sync/src/upb_sync_calendar_sync/reconcile.py` Z. 84–149) mit KH0,
  KH1a, KH3 (Schlüssel nicht in `present_keys`), KH2 (≥ 50 % und ≥ 3); Zurückstellung in `calendar-sync.json`
  (`state.py` Z. 368–371), ausgeführt nach einem späteren Gesamtlauf mit Exit 0. Der Dienst kann einen bewusst
  entfernten Bestand nicht von einem verlorenen unterscheiden. `snapshot.read` liest `state.json` und `state/events/`
  unter der Ablagesperre, nie `data/` (`snapshot.py` Z. 45–102).
- B11 Laufbeginn (`cli.py` Z. 225–241): Umstellung, Platzierungsjournal, Temp-Aufräumen, dann Zugangsdaten. Laufende
  (Z. 270–284): `exit_code`, `_ignore_signals()`, `record_run`, `run_end`.
- B12 Log: `step`, `metric`, `comparison` haben nur das Muster `[a-z][a-z0-9_]{0,39}` (`output/log.py` Z. 28); der
  Katalog `ErrorCode` hat 124 Codes, `tests/test_contract_docs.py` vergleicht ihn mit spec §7.3.
- B13 Zeitplaner (Paket scheduler, Umsetzung pausiert): wertet Exit 0 und 2 als `ok` (Plan scheduler §5.1).

## 3. Löschphase und Bestand

### 3.1 Ablauf im Lauf (D280)

In `cli.py` nach dem Lesen und Schreiben aller Quellen:

1. Die Quellen liefern zusätzlich zu `areas` ihre **Lesebestände** (§3.3) und Kennzahlen (§4.1).
2. `_ignore_signals()` rückt vor die Löschphase (heute vor `record_run`); ein Signal davor beendet den Lauf wie heute
   ohne Löschen.
3. `deletion.run(storage, state, areas, readings, scope, now)` (neues Modul `services/sync/src/upb_sync/deletion.py`)
   – bei `scope == "partial"` sofort zurück, keine Änderung; sonst:
   a. Health je Bereich entscheiden (§4, reine Funktionen in `packages/core/src/upb_sync_core/health.py`);
   b. fällige Löschungen je freigegebenem Bereich bilden (§3.3, §5);
   c. Termine mit Freigabe neu schreiben (§3.5);
   d. in `data/` und `state/events/` löschen, Teile löschen (§7);
   e. ein State-Speichern: Einträge, Manifest, Aufträge, `health`, `deferred`, `retired_stores`;
   f. Zeilen nach §8; geänderte Bereiche (`deferred`, `incomplete` bei `os_error`) zurückgeben.
4. `exit_code`, `record_run`, `run_end` wie heute.

### 3.2 Eigentum (D281)

`deletion.owned(path)`: nur die vier Arten aus D281 (1). Reservierte Adapternamen kommen aus der vorhandenen Konstante
`RESERVED_NAMES` bzw. den Adaptern; ein Name gilt nur in einem Ordner, den das Manifest hält (`courses`, `sections`,
`activities`, `reviews`) oder in `data/<sem>/general/`. Gelöscht wird über `Storage.delete_file` (nur reguläre Datei)
und `Storage.remove_empty_folder`; `Storage.delete` (`rmtree`) ruft die Löschphase nie auf. Ein Architekturtest hält
das fest (DEL2).

### 3.3 Lesebestand je Kurs (D282, D283)

`PandaSource` gibt je Kurs ein `CourseReading` zurück (Datenklasse in `deletion.py`):

| Feld | Inhalt |
|---|---|
| `course` | Kurs-ID |
| `complete` | Bereich `panda:course:<id>` vollständig |
| `sections`, `activities` | IDs aus `get_state` dieses Laufs |
| `seen` | Ziele (`local_path`) aller Links dieses Laufs: bestätigt, neu geladen, Teil, Ziel eines offenen Auftrags |
| `kept` | Teilbäume, die der Lauf absichtlich nicht liest: `my-submission/` jeder Aufgabe, deren Seite nicht gelesen wurde (A1, D39); `review-<k>.md` und `review-<k>/` jedes nicht neu geladenen Reviews (D155); `announcements/`, wenn `panda:announcements:<id>` unvollständig ist |
| `announcements` | IDs aus dem vollständig gelesenen Forum, sonst `None` |
| `metrics` | Kennzahlen nach §4.1 |

Fällig in einem freigegebenen Kurs:

- Datei: Eintrag in `state.files` mit `local_path` unter dem Kursordner, nicht in `seen`, nicht unter `kept`, nicht
  D40-Inhalt einer verschwundenen Aktivität.
- Aktivität: Manifest-Eintrag des Kurses, cmid nicht in `activities`. Fällig sind ihr eigener Inhalt (Dateien mit
  Eintrag, `instructions.md`, `my-submission/` samt `online-text.md`) und, wenn sie keinen D40-Inhalt hat
  (`manifest.reviews` mit dieser cmid, `feedback.md`), ihr Eintrag und ihr Ordner (`rmdir`) bzw. ihre flache Datei.
  Mit D40-Inhalt bleibt der Eintrag unverändert (D283).
- Abschnitt: Manifest-Eintrag des Kurses nicht in `sections` → Eintrag, Ordner per `rmdir` (nach den Aktivitäten,
  tiefste zuerst).
- Ankündigung: nur bei `announcements` ≠ `None`; Eintrag nicht darin → `.md`, Anhangdateien mit Eintrag, Anhangordner
  per `rmdir`, Eintrag.
- Teile mit fälligem Ziel; Kopien mit fälligem Ziel; ein Auftrag ohne Kopie entfällt samt Rohdateien (Weg wie D63).

`drop_not_own_files` (D151) und `_drop_review_files` (D156) bleiben unverändert; sie arbeiten in Teilbeständen, die der
Lauf gerade vollständig gelesen hat, und sind mit den Regeln oben verträglich (DEL7).

### 3.4 Ältere Fassungen (D291)

Kein eigener Code: Die alte Fassung fehlt in `seen` und ist damit fällig. Im nächsten Lauf liefert `reserve` den Namen
ohne `~<8 hex>`, `_follow` benennt die neue Fassung um (B7), und `flatten_deferred` entfällt, wenn sonst nichts im
Ordner liegt. DEL9 prüft die Folge über zwei Läufe.

### 3.5 Termine (D282 (7))

Die Quellen schreiben wie heute zuerst ohne Freigabe. Die Löschphase ruft `write_panda`, `write_paul` und
`write_uni_web` mit demselben Plan erneut auf, jetzt mit `delete` = Teilquellen, die vollständig sind und nach §4 nicht
zurückgestellt; nur Bestände mit Änderung werden geschrieben (`store.write` schreibt nur bei anderen Bytes). Dafür
behalten die Quellen ihren `SourcesPlan` bis zum Laufende. Alternative bei zu großem Eingriff: `merge` direkt mit der
Freigabe auf die Bestände anwenden; Entscheidung im Schritt 6 nach dem Rot-Test, Ergebnis im Abschluss.

## 4. Health (D284–D286)

### 4.1 Kennzahlen und Basis

| Bereich | Kennzahlen (`<area>:<metric>` in `state.health`) | lokaler Bestand für M |
|---|---|---|
| `panda:course-list` | `courses` (Kurse mit Studierendenrolle) | Einheiten nach §5.2 |
| `panda:course:<id>` | `sections`, `activities`, `files` | Abschnitte, Aktivitäten, Dateien mit Eintrag unter dem Kursordner |
| `panda:announcements:<id>` | `announcements` | Ankündigungen des Kurses im Manifest |
| Termin-Teilquelle je Bestand | `<store>:<subsource>:events` | Termine dieser Teilquelle im Bestand |
| PAUL je Monat bzw. Prüfungsliste | `sessions` bzw. `exams` | Termine im Bestand |
| `uni-web:table` | `rows` | Termine der Teilquelle `uni-web` |

Die Basis setzt nur ein Lauf, in dem der Bereich vollständig ist und nichts zurückgestellt wird (bzw. eine
Bestätigung ausgeführt wird). Schlüssel gelöschter Kurse und Semester entfallen. Schlüssel, die nicht dem Muster
entsprechen (Altbestand aus Version 1), entfallen beim ersten Speichern.

### 4.2 Regeln (`health.py`, reine Funktionen)

`decide(area, baseline, metrics, local, due, deferred_before, scope) -> Verdict` mit `release`, `defer(rule)`,
`confirm`, `first`:

- `scope != "full"` → keine Löschung (nie `defer`).
- keine Basis → `first` (keine Löschung, Basis setzen).
- Bereich im Feld `deferred` aus dem Vorlauf → `confirm` (Löschen, Basis neu, Name raus).
- H3: Basis > 0, Wert 0 → `defer(h3)`; H2: Rückgang ≥ 50 % und ≥ 3 → `defer(h2)`; M: `due ≥ 0,5 × local` und
  `due ≥ 3` → `defer(mass)` (beim Fenster `window`).
- sonst `release`.

Reihenfolge der Prüfung: H3, H2, M; die erste trifft die `comparison`.

### 4.3 H4 (D285)

`net/context.py` zählt je Quelle gesendete und gescheiterte Requests (Netzfehler, 429, ≥ 500). Nach dem Lesen der Quelle
in `cli.py`: Quote > 10 % und ≥ 3 → jeder Bereich der Quelle `INCOMPLETE` mit `request_failure_rate`, eine Zeile `error`
(§8). `write_panda` erhält wie vorgesehen die verringerte `complete`-Menge.

### 4.4 Erstlauf und Mindestbestand (D286)

- Ohne Basis keine Löschung im Bereich.
- Kursliste ohne Basis und ohne Kurs → `INCOMPLETE` `course_list_incomplete` `comparison=minimum`; Uni-Web-Tabelle
  ohne Semesterzeile → `uniweb_table_unknown` `comparison=minimum`.

## 5. Kurse und Semester (D287, D288)

### 5.1 Fällige Kurse

Nur bei `scope: full` und vollständigem `panda:course-list`. Für jeden Kurs in `manifest.courses`: Zeile von §5.4 aus
Kursliste dieses Laufs, `state.courses[<id>]` (Rolle, `inprogress`) und Fenster. Fällig nur Zeile 6. Ein Kurs in
`unassigned/` (Pfad unter `data/unassigned/`) ist nie fällig. Rolle lehrend oder unklar (gemerkt in
`state.courses[<id>].role`) → nie fällig.

### 5.2 Fensterschutz

Einheiten: Kurse in `manifest.courses` mit Ordner (ohne Zeile 1a und 5) und vorhandene allgemeine Teile
`data/<sem>/general/`. M über (fällige Kurse + fällige Semesterteile) / Einheiten. `defer(window)` stellt alle
zurück; `panda:course-list` wird `DEFERRED`; `state.deferred` erhält `panda:course-list`. Bestätigung nach §4.2.

### 5.3 Löschen eines Kurses bzw. Semesterteils

Kurs: alle eigenen Dateien unter dem Kursordner (Dateien mit Eintrag, erzeugte Dateien, Ankündigungen, Reviews,
`feedback.md`), Ordner per `rmdir` von unten; `state/events/course-<id>.json` (`delete_state`) und die Kopie
`events.json`; dann im State-Speichern: alle Manifest-Einträge mit `course == id` bzw. Pfad unter dem Kursordner,
`state.files` darunter, Teile und Kopien mit `course == id`, `state.courses[<id>]`, Health-Schlüssel, `retired_stores`
+= `course-<id>`. Semesterteil (D288): `general/events.json`, `events.md`, `timetable.json`, Bestände
`general-<sem>`, `timetable-<sem>`, Ordner per `rmdir`, dann `data/<sem>/` per `rmdir`; `retired_stores` += beide
Schlüssel. Ein Semesterteil ist erst fällig, wenn nach den Kurslöschungen dieses Laufs kein Kursordner des Semesters
im Manifest steht.

## 6. Kalender (D289)

- `state.py`: optionales Feld `retired_stores: dict[str, str]` (UTC `JJJJ-MM-TTThh:mm:ssZ`), höchstens 500 (älteste
  fallen weg); `events/store.write` bzw. der Schreiber entfernt den Schlüssel, wenn er den Bestand schreibt.
- `snapshot.read` liest das Feld; `reconcile.plan`: Ressourcen eines Schlüssels, der fehlt und in `retired_stores`
  steht, werden ohne KH3 gelöscht und nicht in die KH2-Zählung aufgenommen; KH0, KH1, KH4 unverändert.
- Kein neuer Wartezustand: Die Löschphase liegt im Lauf unter der Ablagesperre, der Schnappschuss auch.

## 7. Reihenfolge, Abbruch, Fehler (D290)

1. Löschen in `data/` und `state/events/`, Teile in `state/parts/`, Rohdateien verworfener Aufträge.
2. Ein State-Speichern (atomar wie heute).

Nach einem Kill zwischen 1 und 2 zeigen Einträge auf fehlende Dateien; der nächste Gesamtlauf bildet dieselben
Löschungen neu (eine fehlende Datei zählt als gelöscht, M zählt sie als fällig und als lokal vorhanden) und speichert.
Eine bestätigte Zurückstellung verlässt `deferred` erst in Schritt 2. Fehlt nach einem Kill eine Datei, deren Quelle
noch besteht (Kill einer anderen Ursache), lädt der nächste Lauf sie wie heute neu. `OSError` je Datei: Datei und
Eintrag bleiben, Zeile `os_error` `step=delete` mit `ids`, Bereich `INCOMPLETE`, übrige Löschungen laufen weiter.
Kodierdienst: übernimmt er nach einem Kill an ein schon gelöschtes Ziel, ist es im nächsten Lauf wieder fällig.

## 8. Log und Exit (D292)

| Zeile | Felder |
|---|---|
| `info` `step=deleted` | `source`, `ids` (Kurs bzw. leer), `comparison` ∈ `file`, `activity`, `section`, `announcement`, `events`, `course`, `semester`, `count` |
| `warning` `step=deletion_deferred` | `error=deletion_deferred`, `ids`, `comparison` ∈ `h2`, `h3`, `mass`, `window`, `metric`, `value`, `count` |
| `info` `step=deletion_confirmed` | wie oben ohne `error` |
| `info` `step=deletion_skipped` | `ids`, `comparison` ∈ `foreign_content`, `not_regular`, `count` |
| `error` `step=delete` | `error=os_error`, `ids` |
| `error` H4 | `error=request_failure_rate`, `source`, `metric=failed_requests`, `value`, `count` |

Keine Pfade im Log. Katalog +2 Codes (`deletion_deferred` in „Ablage“, `request_failure_rate` in „Netz“), Zahl im Titel
126; `scripts/dev/english_contracts.toml` unverändert, weil keine alten Namen betroffen sind. F-Bericht: Status
`deferred` (`pilot_report.py`). README: Abschnitt „Löschen“ (Regeln, Schutz, Bestätigung, Exit 2, Umstieg nach D286
(4), Handlauf zum Bestätigen), Zeilen 56–57, 106 und 264 nachgezogen.

## 9. Tests (Pflicht → Test, Test zuerst)

Kill-Modell wie `tests/helpers/kills.py`: jede mutierende Dateioperation von `upb_sync_core.storage.storage` (anlegen,
`write`, `fsync`, `ftruncate`, `os.replace`, `RENAME_NOREPLACE`, `unlink`, `mkdir`, `rmdir`) ist ein nummerierter
Punkt; `torn` schreibt die Hälfte; `OSError` (EACCES, ENOSPC, EIO) wirkt einmal. Quellen über `tests/helpers/testserver.py`
und `panda_routes.py`, `paul_mock.py`; Kalender über `dav_mock.py`. Fremde Dateien sind in jedem Szenario dabei: Notiz,
`.stignore`, Symlink auf eine Datei außerhalb, Ordner `.stfolder`.

| # | Pflicht | Ort | Nachweis |
|---|---|---|---|
| DEL1 | Nur Gesamtlauf | `services/sync/tests/test_deletion_run.py` (neu) | gleicher fälliger Bestand: `--source panda`, `--course <id>`, `--source paul` → nichts gelöscht (Baum bytegleich, mtime gleich), State bis auf `runs` gleich; ohne Auswahl → gelöscht |
| DEL2 | Nur Eigenes | `test_deletion_run.py`, `tests/test_architecture.py` | Notiz, `.stignore`, Symlink, `.stfolder`, `*.sync-conflict-*`, fremde `.tmp-x` bleiben bytegleich, Symlink-Ziel unberührt; Ordner mit Fremdem bleibt, `deletion_skipped` `foreign_content`; eigener Pfad als Symlink → bleibt, Eintrag weg, `not_regular`; `deletion.py` ruft `Storage.delete` nie |
| DEL3 | Datei verschwunden | `test_deletion_run.py` | Datei, Eintrag, Teil, Auftragskopie weg; Auftrag ohne Kopie samt Rohdatei weg; `deleted` `comparison=file` `count` |
| DEL4 | Teilbestände bleiben | `test_deletion_run.py` | Aufgabe nach Bewertung (A1) → `my-submission/` bytegleich; Review ohne Änderung → `review-<k>/` bleibt; Forum unvollständig → `announcements/` bleibt, Rest des Kurses gelöscht |
| DEL5 | Aktivität, Abschnitt | `test_deletion_run.py` | verschwundene Aktivität (Ordner und flach) → weg samt Eintrag; Abschnitt leer → `rmdir`; mit D40-Inhalt → `review-1.md`, `review-1/`, `feedback.md` und Eintrag bleiben, Rest weg; Kurs danach gelöscht → alles weg |
| DEL6 | Ankündigung | `test_deletion_run.py` | entfernte Ankündigung → `.md`, Anhänge, Ordner, Eintrag weg; übersprungenes Forum (D234) → nichts |
| DEL7 | Verträglich mit D151, D156 | `sources/panda/test_writing.py`, `test_review_media_kills.py` | bestehende Fälle grün; kein Doppel-Löschen, keine Fehlzeile |
| DEL8 | Unvollständig hält nur sich | `test_deletion_run.py` | Kurs A mit übersprungenem Element (D234) bzw. Download-Fehler, Kurs B vollständig → A unverändert, B gelöscht; Exit 1 |
| DEL9 | Ältere Fassung | `test_deletion_run.py`, `sources/panda/test_placement_kills.py` | Lauf 1: `x.pdf` alt, `x~<8 hex>.pdf` neu; Lauf 2: alt weg; Lauf 3: neu heißt `x.pdf`, kein P7, flache Aktivität eingeklappt; Kürzungs-`~` bleibt |
| DEL10 | Termine | `packages/core/tests/events/test_end_to_end.py`, `services/sync/tests/sources/test_paul_source.py`, `test_uni_web_source.py` | Freigabe nur bei vollständiger Teilquelle; ICS-Fenster-Fall aus §5.3 nicht gelöscht; PAUL-Monat ersetzt; Uni-Web-Zeile weg; H2 bei Terminen → zurückgestellt |
| DEL11 | Health rein | `packages/core/tests/test_health.py` (neu) | Tabelle für H3, H2 (Grenze 50 %/3: 6→3 ja, 5→3 nein, 4→2 nein), M (Grenze), `first`, `confirm`, `partial`; Reihenfolge der `comparison` |
| DEL12 | Zurückstellen und bestätigen | `test_deletion_run.py` | Einbruch → Exit 2, nichts gelöscht, `deferred` gesetzt, Basis gleich; Folgelauf gleicher Stand → gelöscht, `deletion_confirmed`; Folgelauf mit erholtem Stand → nichts gelöscht, Zurückstellung weg; Folgelauf mit Bereich unvollständig → bleibt zurückgestellt; Pilot bestätigt nie |
| DEL13 | H4 | `packages/core/tests/net/test_context.py`, `test_deletion_run.py` | 2 von 10 gescheitert (< 3) → nichts; 3 von 20 (15 %) → alle Bereiche der Quelle `request_failure_rate`, nichts gelöscht; 3 von 40 → nichts; Policy-Ablehnungen zählen nicht; 404 zählt nicht |
| DEL14 | Erstlauf, Mindestbestand | `test_deletion_run.py`, `sources/panda/test_course_list.py` | ohne `health` → nichts gelöscht, Basis gesetzt; leere Kursliste ohne Basis → `minimum`; Uni-Web ohne Zeile → `minimum`; State verloren → alte Dateien bleiben |
| DEL15 | Kurs außerhalb des Fensters | `test_deletion_run.py` | Zeile 6 → Ordner, Einträge, Teile, Aufträge, `state.courses`, Bestand und Kopie weg, `retired_stores` gesetzt; Zeilen 1a, 3, 4, 5 → bytegleich; Kursliste unvollständig → nichts; aus Kursliste verschwunden → gelöscht, in `unassigned/` → bleibt |
| DEL16 | Fensterschutz | `test_deletion_run.py` | `SYNC_SEMESTERS` von 3 auf 1 mit 4 von 6 Einheiten fällig → Exit 2, `window`; Folgelauf → gelöscht; 1 von 6 → sofort; Uhr in der Zukunft mit `inprogress` → laufende Kurse bleiben |
| DEL17 | Semesterteil | `test_deletion_run.py` | letzter Kurs des Semesters gelöscht → `general/` und Bestände weg, `data/<sem>/` per `rmdir`; Zusatzkurs im Semester → `general/` bleibt |
| DEL18 | Kalender | `services/calendar-sync/tests/test_reconcile.py`, `test_service.py` | Bestand in `retired_stores` fehlt → DELETE mit `If-Match`, kein KH3, nicht in KH2; ohne Exit-0-Gesamtlauf (KH0) → nichts; Bestand verloren ohne Eintrag → KH3 wie bisher; Schlüssel neu geschrieben → aus `retired_stores` |
| DEL19 | State-Schema | `packages/core/tests/storage/test_state.py` | `retired_stores` gültig; falscher Typ, Zeit ohne `Z`, 501 Einträge → begrenzt bzw. `ValueError`; State ohne Feld lädt; `health`-Altbestand mit fremden Schlüsseln lädt, Speichern lässt sie weg |
| DEL20 | Signale | `services/sync/tests/test_cli_signals.py` | SIGTERM vor der Löschphase → 143, nichts gelöscht; SIGTERM während der Löschphase (injizierte Verzögerung) → ignoriert, Phase vollständig, Exit wie ohne Signal |
| DEL21 | Fehlerinjektion | `services/sync/tests/test_deletion_kills.py` (neu) | Matrix §10 |
| DEL22 | `OSError` | `test_deletion_kills.py` | EACCES beim `unlink` → Datei und Eintrag bleiben, `os_error` `step=delete`, Bereich unvollständig, übrige gelöscht; Folgelauf ohne Fehler → gelöscht |
| DEL23 | Log, Katalog | `packages/core/tests/output/test_log.py`, `tests/test_contract_docs.py`, `test_pilot_report.py`, `test_live_check.py` | alle neuen Zeilen strikt gültig; Katalog 126 Codes; F-Bericht mit `deferred`; keine Pfade im Log |
| DEL24 | Secrets | `test_deletion_run.py`, `helpers.secret_scan` | synthetisches Secret im Namen einer fremden Datei und eines Ordners → in keiner Ausgabe (Log, `state/`, Konsole) |
| DEL25 | Golden | `services/sync/tests/test_storage_golden.py` | Snapshot nach Lauf mit Löschungen und `retired_stores` |

## 10. Fehlerinjektion (Kill-Matrix)

Je Bereich: Kill an jedem Punkt, `torn` an jedem `write`, `OSError` ×3 an jedem Punkt. Prüfung nach jedem Fall: jede
eigene Datei in `data/` ist vollständig alt oder fehlt, nie halb; kein fremder Pfad geändert; `state.json` gültig
(alt oder neu); danach zwei saubere Läufe = Referenzlauf ohne Kill (Baum, State ohne Zeiten, Bestände, Kalender-Mock).

| Bereich | Operationen |
|---|---|
| K1 Datei verschwunden | `unlink` Datei, `unlink` Teil, `unlink` Rohdatei, State-Speichern |
| K2 Aktivität ohne und mit D40-Inhalt, flach und Ordner | `unlink` je Datei, `rmdir` `my-submission/`, `rmdir` Ordner, State-Speichern |
| K3 Abschnitt und Unterabschnitt | `rmdir` von unten, State-Speichern |
| K4 Ankündigung | `unlink` `.md`, Anhänge, `rmdir`, State-Speichern |
| K5 Termine | `write_json` Bestand (`.tmp`, `fsync`, `replace`), Kopie in `data/`, `events.md` |
| K6 Kurs | alle `unlink`, `rmdir`, `delete_state` Bestand, Kopie, State-Speichern mit `retired_stores` |
| K7 Semesterteil | `unlink` drei Dateien, zwei Bestände, `rmdir` zwei Ordner, State-Speichern |
| K8 Bestätigung | Kill mitten in einer bestätigten Löschung → nächster Lauf setzt fort ohne neue Zurückstellung |
| K9 Ältere Fassung über drei Läufe | Löschen, dann Umbenennen und Einklappen (Platzierungsjournal wie OC20) |
| K10 Dienste dazwischen | nach Kill: Kodierdienst übernimmt an gelöschtes Ziel; Kalender-Runde mit gelöschtem Bestand ohne `retired_stores` (KH3) → nach zwei Läufen = Referenz, Kalender ohne die Termine |

Dazu echter SIGKILL in drei Phasen (nach dem ersten `unlink` eines Kurses, vor dem State-Speichern, während
`write_json` eines Bestands). Die Zahl der Punkte je Bereich steht im Abschluss.

## 11. Überschneidungen

- **scheduler (Spec auf `main`, Umsetzung pausiert, Reihenfolge danach):** Exit 2 → `ok`, keine Änderung. Beide ändern
  `cli.py` (Laufende); wer später kommt, integriert. Der Zeitplaner startet den Lauf ohne Auswahl, also `scope: full`.
- **moodle-coverage (in Review, nicht auf `main`):** D234 macht einen Kurs mit übersprungenem Element unvollständig;
  AP G löscht dort nichts (DEL8). `Skips` liefert die cmids; `CourseReading.complete` folgt nur dem Bereichsstatus.
  Beide ändern `sources/panda/__init__.py` und `writing.py`; wer später kommt, integriert und führt DEL4–DEL8 erneut.
  D255 (fehlendes `url`) ist ein übersprungenes Element, also kein Löschen.
- **download-passes:** ändert Downloads; `seen` muss alle Ziele aller Durchgänge enthalten (DEL3 nach dessen Merge).
- **operator-config:** OC6 („Kurs außerhalb des Fensters bleibt bytegleich“) wird ersetzt durch DEL15; der Test wird
  angepasst, nicht gelöscht (Pilot und `scope: partial` bleiben bytegleich).

## 12. Schritte (Test zuerst; je Schritt ein Conventional Commit)

| # | Schritt | Prüfung → erwartet |
|---|---|---|
| 0 | Doku-Delta (Paket `deletion-spec`) → Review (Codex, D71) → Freigabe; Merge des Bug-Pakets abwarten, Basis neu | Review ohne high/critical |
| 1 | `feat(storage): keep health, deferred areas and retired stores in the state` (§4.1, §6; DEL19) | `uv run pytest packages/core/tests/storage -q` grün |
| 2 | `feat(core): decide deletions by H2, H3 and mass deletion` (§4.2; DEL11) | `uv run pytest packages/core/tests/test_health.py -q` |
| 3 | `feat(net): mark a source incomplete above the request failure rate` (§4.3; DEL13, Katalog) | net, contract docs grün |
| 4 | `feat(panda): report what each course read` (§3.3 `CourseReading`; Teil DEL4) | panda-Tests grün, keine Verhaltensänderung |
| 5 | `feat(sync)!: delete vanished content in fully read areas` (§3.1–§3.4, §7, §8; DEL1–DEL9, DEL12, DEL14, DEL20, DEL22–DEL24) | `uv run pytest services/sync/tests -q` grün |
| 6 | `feat(sync)!: release event deletion per subsource` (§3.5; DEL10) | events, paul, uni-web grün |
| 7 | `feat(sync)!: delete courses outside the window and old semesters` (§5; DEL15–DEL17) | sync grün |
| 8 | `feat(calendar-sync): delete events of retired stores` (§6; DEL18) | calendar-sync grün |
| 9 | Kill-Matrix (DEL21, §10) und Golden (DEL25) | `test_deletion_kills.py` grün, Zahl der Punkte notiert |
| 10 | `docs: describe deletion, deferral and exit 2` (README, spec §7.3 Tabelle, Locations neu erzeugen) | `check-contracts` 0, Doku-Tests grün, `tests/test_locations.py` grün |
| 11 | Abnahme: volle Suite, Docker-Abnahme durch einen Subagenten (§14), unabhängiges Codereview (D71) | §14 |

## 13. Risiken

| # | Risiko | Gegenmaßnahme |
|---|---|---|
| R1 | Ein Parserfehler lässt Inhalte verschwinden, und der nächste Lauf bestätigt die Löschung | H1 zuerst (unbekannte Seite → unvollständig); D234; H2/H3/M stellen einen Lauf lang zurück; Mirror, kein Backup (D154) |
| R2 | Umstieg: ältere Kurse aus der Zeit vor D170 entfallen auf einmal | Fensterschutz → eine Zurückstellung; README und Abschluss nennen es (D286 (4)) |
| R3 | Falsche Uhr | `inprogress` hält laufende Kurse (D287 (4)); spätere Semester immer behalten |
| R4 | Kill mitten im Löschen | aus State abgeleitet (D290), K1–K10 |
| R5 | Eine nicht löschbare Datei (Rechte) | `os_error`, Exit 1, nie Exit 4; README nennt Eigentümer `SYNC_UID:SYNC_GID` |
| R6 | Fremde Dateien halten Ordner gelöschter Kurse | `deletion_skipped` mit `ids`; Nutzer räumt auf (Frage F-DEL2) |
| R7 | Die Kalender-Bestätigung braucht Exit 0, den D234 seltener macht (fremde KH2/KH3-Fälle) | `retired_stores` deckt bewusste Löschungen; Rest ist Frage F-DEL1 |
| R8 | Zweiter Aufruf von `write_*` mit Freigabe ändert Abrufstände doppelt | gleiche Werte (idempotent); DEL10; Alternative in §3.5 |
| R9 | Konflikte mit scheduler, moodle-coverage, download-passes | Reihenfolge des Nutzers; §11 |
| R10 | `.tmp-*` unter `state/` nach einem Kill (kein Journal, B11) | außerhalb von AP G; Kalender schreibt dort unter eigener Sperre, ein Aufräumen bräuchte deren Abstimmung |

## 14. Definition of Done

- `uv run pytest -q` grün ohne Netz; jede Zeile DEL1–DEL25 hat einen Test; `check-contracts` 0.
- Docker-Abnahme durch einen Subagenten, Root nimmt ab, ohne Uni-Verkehr (Docker-outside-of-Docker: keine Bind-Mounts
  von Containerpfaden, nur benannte Volumes eines eigenen Compose-Projekts, kein globales Prune). Wegwerf-Harness unter
  `.local/agents/scratch/deletion/` (nicht versioniert), das im gebauten Image einen synthetischen Bestand in die
  Volumes legt und `upb_sync.cli` mit dem Test-Transport gegen einen Loopback-Mock im selben Container startet
  (`network_mode: none`):
  - `docker compose run --rm sync` mit `network_mode: none` gegen echten Bestand mit fälligen Löschungen: Exit 1, Baum
    bytegleich (alle Bereiche unvollständig);
  - Harness, Lauf 1 und 2: verschwundene Datei, Aktivität, Ankündigung weg; fremde Notiz und `.stignore` bleiben;
    Kurs außerhalb des Fensters bei 4 von 6 Einheiten → Exit 2, Lauf 3 → gelöscht, `retired_stores` gesetzt;
  - `docker kill -s KILL` während der Löschphase (Verzögerung im Harness) → zwei Folgeläufe = Referenz;
  - `calendar-sync` gegen `dav_mock` im Projektnetz: Termine des gelöschten Kurses per DELETE entfernt, keine
    `calendar_deletion_deferred` mit `kh3`;
  - `helpers.secret_scan` über Volumes und `docker compose logs`: keine Marker; Dateien gehören `SYNC_UID:SYNC_GID`;
    Root-Dateisystem schreibgeschützt.
- Live-Check durch den Nutzer (Anleitung im Abschluss): L-DEL1 erster Gesamtlauf mit AP G → keine Löschung außer
  Fenster (Basen); L-DEL2 zweiter Gesamtlauf → `deleted`-Zeilen, ältere Kurse weg (ggf. nach `deletion_deferred`
  `window`); L-DEL3 Kalender ohne Termine gelöschter Kurse.
- Unabhängiges Codereview (D71) ohne high/critical.

## 15. Annahmen und offene Fragen

- Provisorisch (Root, nachträglich vorzulegen): D280–D292.
- **F-DEL1** (an den Nutzer): Der Kalender führt zurückgestellte Löschungen (KH2, KH3) nur nach einem Gesamtlauf mit
  Exit 0 aus; seit D234 kann Exit 0 lange ausbleiben. Optionen: (a) so lassen; (b) der Sync vermerkt je Lauf die
  vollständig gelesenen Bestände, und der Kalender bestätigt je Bestand (Empfehlung, eigenes kleines Paket nach AP G);
  (c) Exit 1 wie 0 werten (weniger Schutz).
- **F-DEL2** (an den Nutzer): Fremde Dateien in Ordnern, die entfallen sollen. Optionen: (A) bleiben, Ordner bleibt
  (Empfehlung, D281); (B) ganzer Ordner wird entfernt (Garantie 4 „lokale Änderungen werden zurückgesetzt“ wörtlich).
- Kein Intent-Nachtrag nötig: Intent „Kurse außerhalb davon werden wie andere Inhalte gelöscht“ und „das Projekt
  spiegelt, es sichert nicht“ decken D280–D292.

## Abschluss

Wird von der Umsetzung vor der letzten Gate-Runde ausgefüllt: Auftrag (Plan-Commit), Basis-Commit, Commits,
Review-Runden mit Befunden, Abnahme (Suite, Kill-Matrix mit Punktzahlen, Docker), Live-Check, Nutzerentscheidungen.
