# Plan deletion: Löschsteuerung (AP G)

Status: Entwurf 2026-11-07, Freigabe von Spec und Plan nach D71; Ausformung von D172 und D212 sowie Root-Annahmen in
D280–D293 provisorisch, nachträglich beim Nutzer zu bestätigen · Spec-Paket: [deletion-spec](deletion-spec.md) ·
Grundlage: [decisions.md](../decisions.md) D30, D40, D106, D149, D154, D159, D172, D195, D212, D217, D234, D280–D293;
[spec.md](../spec.md) Garantie 5, §5.1, §5.3–§5.6, §6, §7.2, §7.3, §8 E21.

**Reihenfolge (Nutzer 2026-11-07, wörtlich):** „andere prios bitte. Buf packet, AP G, Dauerdienst, eownload passes,
dann moodle Abdeckung“. Das Bug-Paket ist gemergt (`main` a4595b9, u. a. Aufräumen unreferenzierter Rohdateien zu
Beginn des Syncs); die Umsetzung beginnt auf dem dann aktuellen `main`. Code- und Zeilenangaben gelten für `main`
56490aa, in §3.6 und §7 für a4595b9, und sind vor Schritt 1 neu zu suchen. Überschneidungen mit scheduler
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
- Änderung der Kalender-Bestätigung „späterer Lauf mit Exit 0“ für KH2/KH3 fremder Ursachen: eigenes kleines Paket
  nach AP G mit Bestätigung je Bestand (D293, Antwort (b) auf F-DEL1, §15).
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
| `seen` | Ziele aller Links dieses Laufs: bestätigt, neu geladen, als Teil fortgesetzt, Auftrag erzeugt oder von einem Link dieses Laufs bestätigt |
| `kept` | Teilbäume, die der Lauf absichtlich nicht liest: `my-submission/` jeder Aufgabe, deren Seite nicht gelesen wurde (A1, D39); `review-<k>.md` und `review-<k>/` jedes nicht neu geladenen Reviews (D155); `announcements/`, wenn `panda:announcements:<id>` unvollständig ist |
| `announcements` | IDs aus dem vollständig gelesenen Forum, sonst `None` |
| `metrics` | Kennzahlen nach §4.1 |

Fällig in einem freigegebenen Kurs:

- Ziel (Review-Runde 1, DS-R3): jedes Ziel aus der Vereinigung von `state.files[].local_path`, `parts[].target` und
  `encoding_jobs[].copies[].target` unter dem Kursordner (wie `_targets()`, B6), das nicht in `seen` liegt, nicht unter
  `kept` und kein D40-Inhalt einer verschwundenen Aktivität ist. Ein offener Teil oder Kodierauftrag schützt sein Ziel
  nicht; schützen kann nur ein Link dieses Laufs, der ihn erzeugt oder bestätigt (spec §5.1 „Ausstehende Videos“).
  Fällig sind dann die Datei am Ziel (falls vorhanden) und ihr Eintrag; ein Teil, der kein Eingang eines offenen
  Auftrags ist (unfertiger Download), entfällt mit seinem Ziel. Ein Ziel eines offenen Kodierauftrags behandelt §3.6;
  Eingänge eines Auftrags entfallen nie über ihr Ziel.
- Aktivität: Manifest-Eintrag des Kurses, cmid nicht in `activities`. Fällig sind ihr eigener Inhalt (Dateien mit
  Eintrag, `instructions.md`, `my-submission/` samt `online-text.md`) und, wenn sie keinen D40-Inhalt hat
  (`manifest.reviews` mit dieser cmid, `feedback.md`), ihr Eintrag und ihr Ordner (`rmdir`) bzw. ihre flache Datei.
  Mit D40-Inhalt bleibt der Eintrag unverändert (D283).
- Abschnitt: Manifest-Eintrag des Kurses nicht in `sections` → Eintrag, Ordner per `rmdir` (nach den Aktivitäten,
  tiefste zuerst).
- Ankündigung: nur bei `announcements` ≠ `None`; Eintrag nicht darin → `.md`, Anhangdateien mit Eintrag, Anhangordner
  per `rmdir`, Eintrag.

`drop_not_own_files` (D151) und `_drop_review_files` (D156) bleiben unverändert; sie arbeiten in Teilbeständen, die der
Lauf gerade vollständig gelesen hat, und sind mit den Regeln oben verträglich (DEL7).

### 3.4 Ältere Fassungen (D291)

Kein eigener Code: Die alte Fassung fehlt in `seen` und ist damit fällig. Im nächsten Lauf liefert `reserve` den Namen
ohne `~<8 hex>`, `_follow` benennt die neue Fassung um (B7), und `flatten_deferred` entfällt, wenn sonst nichts im
Ordner liegt. DEL9 prüft die Folge über zwei Läufe.

### 3.5 Termine (D282 (7); Review-Runden 2 und 3, DS-R6, DS-R8)

Die Quellen schreiben wie heute zuerst ohne Freigabe und behalten ihren `SourcesPlan` bis zum Laufende. In der
Löschphase gilt je Terminbestand (`course-<id>`, `general-<sem>`, `timetable-<sem>`) als eigener Bereich
`events:<bestand>`:

1. **Lesefreigabe (notwendige Bedingung, wie bisher):** `delete` = Teilquellen, deren Bereiche in diesem Lauf
   vollständig sind (bei `scope: full`). Abdeckung und Teilquelle entscheiden wie heute in `merge` (§5.3 der Spec),
   welcher fehlende Termin überhaupt löschbar wäre.
2. **Eine Terminverarbeitung für Kandidaten und Schreiben (Review-Runde 3, DS-R8):** Befund (Code `main` a4595b9):
   In `prepare_panda` enthält `FilePlan.new` nur ICS- und Monatstermine; die HTML-Termine stehen getrennt in
   `FilePlan.html` (`events/panda.py` Z. 305–310, 424–437) und werden erst im Schreibweg von `_join_kept_events`
   (Z. 447–458) mit den behaltenen Terminen verbunden; Ersetzungen (`superseded`, Phase 1) und Umzüge zwischen
   Beständen (`protected` in Phase 1, `superseded` über Bestände in Phase 2) entstehen erst in `write_panda`
   (Z. 495–522). Ein Probelauf von `merge` auf `inventory`, `new` und `coverage` hielte also aktuelle HTML-Termine
   für verschwunden. Deshalb werden diese Schritte ohne Schreiben in eine reine Funktion gezogen, die Kandidaten und
   Schreiben gemeinsam nutzen:
   - `resolve_panda(plan, delete, executable) -> {bestand: Resolution}` in `events/panda.py`: HTML-Verbindung wie
     `_join_kept_events` (deren innerer `merge` erhält dieselbe Freigabe und dasselbe `executable`), Phase 1 mit
     `protected` und `superseded`, Phase 2 mit den Ersetzungen über Bestände. `Resolution` hält je Bestand
     (Review-Runde 4, DS-R9) den **Zwischenstand** `phase_one` (Zielstand von Phase 1: neue und ersetzte Termine,
     dazu die alten Kopien umziehender Termine, die über `protected` im alten Bestand bleiben), den **Endstand**
     `final` (nach Phase 2: alte Kopien entfernt, deren Zielbestand nicht gesperrt ist) und `replaced` (IDs aus
     `superseded` beider Phasen). Gesperrte Bestände (`locked`) erscheinen nicht; ein Termin, dessen Zielbestand
     gesperrt ist, bleibt auch in `final` im alten Bestand (wie heute, Z. 515–517).
   - `resolve_sources(plan, delete, executable)` in `sources/uni_web.py` für PAUL und Uni-Web: je Datei `merge` wie in
     `_write`, mit denselben Feldern.
   - `write_panda` bzw. `_write` rufen die Funktion auf und schreiben in der Reihenfolge von heute (DS-R9):
     **Phase 1** schreibt `phase_one` jedes Bestands, der sich ändert; **Phase 2** beginnt erst, wenn jeder
     ungesperrte Bestand in Phase 1 ohne Fehler geschrieben ist, und schreibt dann `final` jedes Bestands mit
     `final` ≠ `phase_one`. Scheitert ein Schreiben in Phase 1 (`OSError`, `SecretInOutput`), unterbleibt Phase 2
     ganz; der Bereich wird wie heute unvollständig (`internal_error`), und die alten Kopien bleiben. Ein Bestand
     gilt als geschrieben, wenn `store.write` die maßgebliche Kopie `state/events/<key>.json` atomar ersetzt hat (danach
     die Kopie in `data/`). Invariante an jeder Schreibgrenze: Jeder umziehende Termin steht in mindestens einer
     maßgeblichen Kopie, die alte bleibt, bis die Zielkopie gespeichert ist. Danach `events.md` und `state.fetches`
     wie heute. Das Verhalten ohne `executable` ist byte-gleich mit heute (Golden- und bestehende Termin-Tests).
     `resolve_sources` hat keine Umzüge zwischen Dateien; dort ist `phase_one` = `final`.
   **Kandidaten** eines Bestands sind die IDs, die vor dem Lauf im Bestand stehen und nach `resolve_*(plan, delete,
   executable=None)` in **keinem** Endstand `final` irgendeines Bestands mehr vorkommen und nicht in `replaced`
   stehen. Die Prüfung nutzt nur `final`; das Schreiben nutzt beide Phasen.
   Ein Termin, der nur in einen anderen Bestand umzieht, und eine Ersetzung sind also nie Entfernungskandidaten;
   `superseded` bleibt von gewöhnlichen Entfernungen getrennt.
3. **Health je Bestand** nach §4.2: H2/H3 über die Kennzahlen der Teilquellen des Bestands, M über die Termine des
   Bestands; ergibt `executable[<bestand>]` = bestätigte ∪ freigegebene neue Kandidaten.
4. **Schreiben:** `write_panda`, `write_paul` und `write_uni_web` erhalten `executable` (Bestand → Menge der
   Termin-IDs) und rufen `resolve_*` damit auf. `merge(inventory, new, coverage, superseded, executable=None)` erhält den
   Parameter: Ein fehlender Termin entfällt nur, wenn Abdeckung bzw. Teilquelle ihn freigeben **und** (bei
   `executable` ≠ `None`) seine ID in `executable` steht; sonst bleibt er (`kept_ids`). Ersetzungen über `superseded`
   prüft `merge` nicht gegen `executable`; sie gelten wie heute unter der Lesefreigabe. `None` heißt „wie heute“ und
   bleibt den bestehenden Aufrufern und Tests vorbehalten. Die Löschphase übergibt immer ein ausdrückliches
   `executable` mit einem Eintrag für **jeden** Bestand des Plans, auch die leere Menge (nichts entfernen); ein
   fehlender Eintrag ist ein Programmfehler (`ValueError`), kein „wie heute“. Nach dem Schreiben gilt: entfernte IDs ⊆
   `executable` (Prüfung im Test, DEL10).

Beispiel (DEL10): `course-1` hat A–E zurückgestellt; im nächsten Lauf fehlen C–G. C–E sind bestätigt und entfallen;
F–G sind neu, H2 trifft, sie bleiben im Bestand und kommen nach `deferred["events:course-1"]`. Zwei Bestände derselben
Teilquelle werden unabhängig entschieden. Nur Bestände mit Änderung werden geschrieben (`store.write` schreibt nur bei
anderen Bytes).

### 3.6 Empfänger eines Kodierauftrags (Review-Runde 2, DS-R7)

Modell (Code `main` a4595b9): Der Schlüssel eines Auftrags ist `inputs[0]`; das **Hauptziel** ist
`state.parts[inputs[0]].target` (`encoding_service.py` `_destination`, Z. 345–356; `download.py` `open_job`,
Z. 244–254); `copies[]` hält nur die **zusätzlichen Ziele** mit eigenem `course`, `cmid`; die Rohdateien
`state/parts/<inputs[i]>.part` sind gemeinsame Eingänge aller Ziele. Empfänger eines Auftrags = Hauptziel ∪ Ziele der
Kopien. Jeder Empfänger ist ein eigener Kandidat `file:<ziel>` in seinem Kursbereich (§4.5).

- **Kopie verschwindet, Hauptziel bleibt:** Die Kopie entfällt aus `copies`; eine Datei am Kopieziel (ältere
  kodierte Fassung) samt Eintrag entfällt. Auftrag, `parts` und Rohdateien bleiben, auch wenn `copies` leer wird.
- **Hauptziel verschwindet, ein anderer Empfänger bleibt:** Beförderung: Die erste verbleibende Kopie in der
  Reihenfolge von `copies` wird Hauptziel. Im selben State-Speichern wird `target` jedes Eingangsteils, dessen `target`
  das alte Hauptziel ist, auf das neue gesetzt (Schlüssel bleiben, wie bei `carry`, `manifest.py` Z. 140–152), die
  Kopie verlässt `copies`, `course` und `cmid` des Auftrags übernehmen ihre Werte. Eine Datei am alten Hauptziel samt
  Eintrag entfällt. `inputs` und `source_content_sha256` bleiben unverändert.
- **Alle Empfänger verschwinden:** Auftrag und Eingangsteile entfallen im State-Speichern, die Rohdateien erst danach
  (wie `media/encoding.py` `_remove`, Z. 58–70). Ein Kill dazwischen hinterlässt unreferenzierte Rohdateien; sie
  entfernt die Aufräumung aus known-bugs zu Beginn des nächsten Laufs (`state.remove_unreferenced_parts`, `cli.py`
  Z. 242–247).
- **Kodierdienst:** Er kodiert in eine Arbeitsdatei unter `state/` ohne Bezug auf das Ziel und liest bei der
  Übernahme unter der Ablagesperre den aktuellen Auftrag: Er prüft nur `source_content_sha256` und `inputs`
  (`_takeover`, Z. 450–459), bestimmt das Hauptziel neu aus `parts[inputs[0]].target` und schreibt die Kopien aus dem
  aktuellen `copies` (Z. 481–495). Eine Beförderung oder entfernte Kopie wirkt also auf eine laufende Kodierung, ohne
  sie zu verwerfen; ein entfernter Auftrag führt zu `job_discarded` `comparison=job_changed`. Während eines Laufs kann
  keine Übernahme stattfinden (Ablagesperre). Nach einem Kill vor dem State-Speichern kann der Dienst noch an das alte
  Hauptziel übernehmen; der nächste Lauf findet dort eine Datei mit Eintrag, deren Quelle fehlt, und löscht sie (§7).

## 4. Health (D284–D286)

### 4.1 Kennzahlen und Basis

| Bereich | Kennzahlen (`<area>:<metric>` in `state.health`) | lokaler Bestand für M |
|---|---|---|
| `panda:course-list` | `courses` (Kurse mit Studierendenrolle) | Einheiten nach §5.2 |
| `panda:course:<id>` | `sections`, `activities`, `files` (Ziele der Links dieses Laufs) | Abschnitte, Aktivitäten, Ziele nach §3.3 (Dateien, Teile, Auftragskopien) unter dem Kursordner |
| `panda:announcements:<id>` | `announcements` | Ankündigungen des Kurses im Manifest |
| `events:<store>` je Terminbestand (DS-R6) | `<store>:<subsource>:events` je beitragender Teilquelle | Termine im Bestand |
| PAUL je Monat bzw. Prüfungsliste | `sessions` bzw. `exams` (zählen für H2/H3 des Bestands, in den sie schreiben) | — (Löschung über `events:<store>`) |
| `uni-web:table` | `rows` (wie PAUL) | — (Löschung über `events:<store>`) |

Die Basis setzt nur ein Lauf mit `scope: full`, in dem der Bereich vollständig ist und nach dem im Bereich nichts
zurückgestellt bleibt (§4.2). Schlüssel gelöschter Kurse und Semester entfallen. Schlüssel, die nicht dem Muster
entsprechen (Altbestand aus Version 1), entfallen beim ersten Speichern.

### 4.2 Regeln (`health.py`, reine Funktionen)

`decide(area, baseline, metrics, local, candidates, deferred_before, scope) -> Verdict` mit den Mengen `execute`,
`defer` (samt Regel), `drop` und dem Merker `baseline`:

- `scope != "full"` → keine Löschung, nichts ändert sich.
- keine Basis → `first`: keine Löschung, Basis setzen. Das gilt auch für `panda:course-list` und damit für Kurs- und
  Semesterlöschungen (§4.4, DS-R5).
- **Bestätigt** (Review-Runde 1, DS-R1) wird nur, was schon zurückgestellt war: `confirmed = candidates ∩
  deferred_before[area]` wird ausgeführt (`deletion_confirmed`), ohne erneute Prüfung.
- **Neu** ist `fresh = candidates − deferred_before[area]`. Nur `fresh` durchläuft H3 (Basis > 0, Wert 0), H2 (Rückgang
  ≥ 50 % und ≥ 3) und M (`|fresh| ≥ 0,5 × local` und `|fresh| ≥ 3`; beim Fenster `window`). Trifft eine Regel, wird
  `fresh` zurückgestellt, sonst ausgeführt. Reihenfolge H3, H2, M; die erste trifft die `comparison`.
- `drop = deferred_before[area] − candidates`: nicht mehr fällig, entfällt ohne Löschen.
- Basis: neu gesetzt, wenn nach dem Lauf im Bereich nichts zurückgestellt ist; sonst unverändert.
- `deferred[area]` nach dem Lauf = zurückgestellte `fresh` ∪ bestätigte Kandidaten, deren Löschung scheiterte (§7).

Beispiel (DEL12): Lauf 1 vermisst A–E von 8 → A–E zurückgestellt. Lauf 2 hat A–E wieder, vermisst F–J → A–E entfallen
aus `deferred`, F–J sind neu, M trifft → zurückgestellt, nichts gelöscht. Lauf 3 vermisst weiter F–J → bestätigt,
gelöscht.

### 4.3 H4 (D285)

`net/context.py` zählt je Quelle gesendete und gescheiterte Requests (Netzfehler, 429, ≥ 500). Nach dem Lesen der Quelle
in `cli.py`: Quote > 10 % und ≥ 3 → jeder Bereich der Quelle `INCOMPLETE` mit `request_failure_rate`, eine Zeile `error`
(§8). `write_panda` erhält wie vorgesehen die verringerte `complete`-Menge.

### 4.4 Erstlauf und Mindestbestand (D286)

- Ohne Basis keine Löschung im Bereich; einheitlich auch für `panda:course-list` (Review-Runde 1, DS-R5). Ablauf beim
  Umstieg und nach einem State-Verlust: Gesamtlauf 1 setzt alle Basen und löscht nichts, auch nicht wegen des Fensters;
  Gesamtlauf 2 löscht Verschwundenes und Kurse außerhalb des Fensters, sofern H2, H3, M bzw. der Fensterschutz nicht
  zurückstellen; ein zurückgestellter Rest folgt im Gesamtlauf 3.
- Kursliste ohne Basis und ohne Kurs → `INCOMPLETE` `course_list_incomplete` `comparison=minimum`; Uni-Web-Tabelle
  ohne Semesterzeile → `uniweb_table_unknown` `comparison=minimum`.

### 4.5 Kandidatenschlüssel und Speicherform (DS-R1)

Schlüssel je Art: `file:<ziel>` (Pfad relativ zu `data/`, für Dateien, Teile und Kopien), `activity:<cmid>`,
`section:<id>`, `announcement:<id>`, `event:<bestand>:<termin-id>`, `course:<id>`, `semester:<sem>`. `state.deferred`
wird ein Objekt `{<bereich>: {"since": <UTC>, "rule": <h2|h3|mass|window>, "candidates": [<schlüssel>, …]}}`
(sortiert, ohne Wiederholung). Das Feld war bisher eine nie beschriebene Liste; eine leere Liste `[]` aus älteren
States gilt als leer, eine nicht leere Liste ist ungültig (`ValueError` wie jeder Schemafehler). Keine neue
State-Version (kein Downgrade, D85). Verschiebt eine Umbenennung zwischen zwei Läufen den Pfad eines zurückgestellten
Ziels, ist der neue Schlüssel `fresh` und wird gegebenenfalls erneut zurückgestellt: nur Verzögerung, kein Verlust.

## 5. Kurse und Semester (D287, D288)

### 5.1 Fällige Kurse

Nur bei `scope: full`, vollständigem `panda:course-list` und vorhandener Basis (§4.4). Für jeden Kurs in
`manifest.courses` gilt die Zeile von §5.4 (Review-Runde 1, DS-R4):

- **In der Kursliste dieses Laufs:** `inprogress` und Semesterzuordnung nur aus diesem Lauf (`course.inprogress`,
  `semesters[course.id]` in `PandaSource.sync`); das gespeicherte `state.courses[<id>].inprogress` und `semester`
  zählen nie. Befund: Heute schreibt `_course` `state.courses[<id>]` nur für abgerufene Kurse
  (`sources/panda/__init__.py` Z. 184–190); ein Kurs außerhalb des Fensters behielte also ein altes `inprogress: true`.
  Die Umsetzung aktualisiert `inprogress`, `semester` und `shortname` für jeden gelisteten Kurs aus der Kursliste.
- **Nicht mehr in der Kursliste:** Zeile 6. Schützen dann nur zwei gespeicherte Eigenschaften: der Ordner liegt unter
  `data/unassigned/` (Zeile 5), oder die zuletzt festgestellte Rolle (`state.courses[<id>].role`, gesetzt von der
  letzten Rollenprüfung) ist lehrend oder unklar (Zeile 1a). Ein gespeichertes `inprogress` oder Semester schützt nie.
- Die Rolle ist für gelistete, aber nicht abgerufene Kurse ebenfalls die zuletzt festgestellte (der Lauf prüft sie nur
  beim Abruf); lehrend oder unklar schützt (Zeile 1a).

### 5.2 Fensterschutz

Einheiten: Kurse in `manifest.courses` mit Ordner (ohne Zeile 1a und 5) und vorhandene allgemeine Teile
`data/<sem>/general/`. M über (fällige Kurse + fällige Semesterteile) / Einheiten. `defer(window)` stellt alle
zurück; `panda:course-list` wird `DEFERRED`; `state.deferred["panda:course-list"]` hält die Kandidaten
(`course:<id>`, `semester:<sem>`). Bestätigung nach §4.2: nur diese Kandidaten; neue durchlaufen den Fensterschutz.

### 5.3 Löschen eines Kurses bzw. Semesterteils

Kurs: alle eigenen Dateien unter dem Kursordner (Ziele nach §3.3, erzeugte Dateien, Ankündigungen, Reviews,
`feedback.md`), Ordner per `rmdir` von unten; `state/events/course-<id>.json` (`delete_state`) und die Kopie
`events.json`; dann im State-Speichern das Vergessen nach dem Wiederaufnahme-Vertrag unten.

**Wiederaufnahme-Vertrag (Review-Runde 1, DS-R2):** Jede einzelne Löschung ist unabhängig; was gelang, wird vergessen,
was scheiterte, bleibt vollständig ableitbar:

- Ein Ziel bzw. eine erzeugte Datei, deren Löschung scheiterte, behält ihren Eintrag (`state.files`, Teil, Kopie) bzw.
  ihren haltenden Manifest-Eintrag.
- Ein Manifest-Eintrag (Aktivität, Abschnitt, Ankündigung, Review) entfällt erst, wenn unter seinem Pfad nichts Eigenes
  mehr liegt (fremder Inhalt zählt nicht, D281); sonst bleibt er samt Pfad.
- `manifest.courses[<id>]` und `state.courses[<id>]` entfallen erst, wenn kein eigener Eintrag des Kurses mehr bleibt
  und der Bestand `course-<id>` entfernt ist. Bis dahin bleibt der Kurs in `manifest.courses` und ist im nächsten
  Gesamtlauf nach §5.1 wieder fällig (er steht weiter außerhalb des Fensters bzw. nicht in der Liste).
- `course:<id>` bleibt in `state.deferred["panda:course-list"]`, falls die Löschung bestätigt war; der nächste Lauf
  setzt sie ohne neue Prüfung fort. Eine unbestätigte, aber freigegebene Kurslöschung, die scheiterte, bleibt
  fällig; der Fensterschutz zählt sie im nächsten Lauf als `fresh`, was höchstens verzögert.
- Der Bestand ist eine eigene Löschung: gelingt sie, kommt `course-<id>` sofort in `retired_stores`, auch wenn andere
  Dateien des Kurses scheiterten.
- Health-Schlüssel des Kurses entfallen mit `manifest.courses[<id>]`.

Dasselbe gilt für eine verschwundene Aktivität, einen Abschnitt und eine Ankündigung innerhalb eines Kurses. Semesterteil (D288): `general/events.json`, `events.md`, `timetable.json`, Bestände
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

1. Löschen in `data/` und `state/events/`.
2. Ein State-Speichern (atomar wie heute), samt entfallener Teile, Aufträge, Kopien und Beförderungen (§3.6).
3. Rohdateien entfallener Teile und Aufträge (`state/parts/<key>.part`) erst danach; ein Kill vor Schritt 3 lässt sie
   unreferenziert zurück, die Aufräumung aus known-bugs entfernt sie zu Beginn des nächsten Laufs (Review-Runde 2,
   DS-R7).

Nach einem Kill zwischen 1 und 2 zeigen Einträge auf fehlende Dateien; der nächste Gesamtlauf bildet dieselben
Löschungen neu (eine fehlende Datei zählt als gelöscht, M zählt sie als fällig und als lokal vorhanden) und speichert.
Eine bestätigte Zurückstellung verlässt `deferred` erst in Schritt 2. Fehlt nach einem Kill eine Datei, deren Quelle
noch besteht (Kill einer anderen Ursache), lädt der nächste Lauf sie wie heute neu. `OSError` je Datei: Datei und
Eintrag bleiben samt haltender Einträge (Wiederaufnahme-Vertrag §5.3), Zeile `os_error` `step=delete` mit `ids`,
Bereich `INCOMPLETE`, übrige Löschungen laufen weiter.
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
| DEL3 | Datei verschwunden | `test_deletion_run.py`, `services/encode-videos/tests/test_encoding_service.py`, `test_work_file_kills.py` | Datei, Eintrag, Teil, Auftragskopie weg; Auftrag ohne Kopie samt Rohdatei weg; `deleted` `comparison=file` `count`. DS-R3: Ziel nur als Teil (Download nicht fertig, keine Datei) bzw. nur als Kopie eines offenen Auftrags (kein `state.files`-Eintrag, keine Datei), Link verschwunden → Teil bzw. Kopie, Auftrag und Rohdateien weg, danach übernimmt der Kodierdienst nichts an dieses Ziel; Ziel mit offenem Auftrag, dessen Link dieser Lauf bestätigt → bleibt; Auftrag mit zwei Kopien, eine verschwunden → nur diese Kopie weg. DS-R7 (Empfänger, gegen den Code von `encode-videos`): (1) Hauptziel A bleibt, einzige Kopie B verschwindet → `copies` leer, Auftrag, `parts` und Rohdateien bleiben, Übernahme schreibt nur A; (2) Hauptziel A verschwindet, Kopie B bleibt → `parts[inputs[0]].target` = B (auch Audio-Eingang), B nicht mehr in `copies`, `course`/`cmid` von B, Datei an A weg, Rohdateien bleiben, Übernahme schreibt nur B; (3) beide verschwinden → Auftrag und Teile im State weg, Rohdateien danach; Kill dazwischen → nächster Start entfernt sie (`part_cleanup`); je Fall mit laufender Kodierung (Ersatz-`ffmpeg` schreibt und wartet, Sync läuft, dann Übernahme) → Übernahme an die verbleibenden Empfänger ohne `job_discarded` in (1) und (2), `job_changed` in (3); Übernahme nach dem State-Speichern → kein Schreiben an ein entfallenes Ziel; Kill des Syncs vor dem State-Speichern, Übernahme an A, nächster Lauf → A wieder gelöscht |
| DEL4 | Teilbestände bleiben | `test_deletion_run.py` | Aufgabe nach Bewertung (A1) → `my-submission/` bytegleich; Review ohne Änderung → `review-<k>/` bleibt; Forum unvollständig → `announcements/` bleibt, Rest des Kurses gelöscht |
| DEL5 | Aktivität, Abschnitt | `test_deletion_run.py` | verschwundene Aktivität (Ordner und flach) → weg samt Eintrag; Abschnitt leer → `rmdir`; mit D40-Inhalt → `review-1.md`, `review-1/`, `feedback.md` und Eintrag bleiben, Rest weg; Kurs danach gelöscht → alles weg |
| DEL6 | Ankündigung | `test_deletion_run.py` | entfernte Ankündigung → `.md`, Anhänge, Ordner, Eintrag weg; übersprungenes Forum (D234) → nichts |
| DEL7 | Verträglich mit D151, D156 | `sources/panda/test_writing.py`, `test_review_media_kills.py` | bestehende Fälle grün; kein Doppel-Löschen, keine Fehlzeile |
| DEL8 | Unvollständig hält nur sich | `test_deletion_run.py` | Kurs A mit übersprungenem Element (D234) bzw. Download-Fehler, Kurs B vollständig → A unverändert, B gelöscht; Exit 1 |
| DEL9 | Ältere Fassung | `test_deletion_run.py`, `sources/panda/test_placement_kills.py` | Lauf 1: `x.pdf` alt, `x~<8 hex>.pdf` neu; Lauf 2: alt weg; Lauf 3: neu heißt `x.pdf`, kein P7, flache Aktivität eingeklappt; Kürzungs-`~` bleibt |
| DEL10 | Termine | `packages/core/tests/events/test_merge.py`, `test_end_to_end.py`, `services/sync/tests/sources/test_paul_source.py`, `test_uni_web_source.py`, `test_deletion_run.py` | Freigabe nur bei vollständiger Teilquelle; ICS-Fenster-Fall aus §5.3 nicht gelöscht; PAUL-Monat ersetzt; Uni-Web-Zeile weg; H2 bei Terminen → zurückgestellt. DS-R6: `merge` mit `executable=None` = heutiges Verhalten (bestehende Fälle grün); ID in `executable`, aber nicht abgedeckt → bleibt; abgedeckt, aber nicht in `executable` → bleibt; Mischfall A–E zurückgestellt, dann C–G fehlend → C–E gelöscht, F–G bleiben und zurückgestellt, A–B nicht mehr zurückgestellt; zwei Bestände derselben Teilquelle (`course-1`, `course-2`, beide `panda-ics`) → einer zurückgestellt, der andere gelöscht; Ersetzung `panda:cm:` → `panda:event:` (auch über Bestände) geschieht trotz zurückgestellter Kandidaten im Bestand. DS-R8 (über `resolve_panda` gegen synthetische Kursseiten, ICS und Monatsansicht): (1) unveränderte HTML-Termine (6, nur aus `FilePlan.html`) → keine Kandidaten, kein `deletion_deferred`; (2) danach verschwinden 4 davon erstmals → normale Prüfung als neue Kandidaten (M → zurückgestellt), keine sofortige Bestätigung; im Folgelauf bestätigt; (3) Ersetzung `panda:cm:` → `panda:event:` und Umzug eines Termins von `course-<id>` nach `general-<sem>` → keine Entfernungskandidaten, Zielstand wie heute; `write_panda` ohne `executable` byte-gleich mit dem Stand vor der Änderung; fehlender Bestand in einem ausdrücklichen `executable` → `ValueError`. DS-R9 (`resolve_panda` und `write_panda`): Umzug E von A nach B → `phase_one` hat E in A und B, `final` nur in B, kein Kandidat; `OSError` beim Schreiben von B in Phase 1 → A unverändert mit E, B ohne E, keine Phase 2, Bereich unvollständig; Folgelauf mit Zielbestand B, dessen voriger Schreibversuch scheiterte → Phase 1 schreibt B mit E, Phase 2 entfernt E aus A; Zielbestand B gesperrt (`locked`) → E bleibt in A, auch in `final`; Kill nach Phase 1 (E in A und B) → Folgelauf entfernt E aus A, Kalender-Mock danach mit genau einer Ressource für E |
| DEL11 | Health rein | `packages/core/tests/test_health.py` (neu) | Tabelle für H3, H2 (Grenze 50 %/3: 6→3 ja, 5→3 nein, 4→2 nein), M (Grenze), `first`, `confirm`, `partial`; Reihenfolge der `comparison` |
| DEL12 | Zurückstellen und bestätigen | `test_deletion_run.py`, `packages/core/tests/test_health.py` | Einbruch → Exit 2, nichts gelöscht, `deferred` mit genau den Kandidaten, Basis gleich; Folgelauf gleicher Stand → gelöscht, `deletion_confirmed`; Folgelauf mit erholtem Stand → nichts gelöscht, Zurückstellung weg; Folgelauf mit Bereich unvollständig → bleibt zurückgestellt; Pilot bestätigt nie. DS-R1, wechselnde Kandidaten bei gleicher Zahl: Lauf 1 vermisst A–E von 8 → zurückgestellt; Lauf 2 hat A–E, vermisst F–J → nichts gelöscht, `deferred` = F–J (`mass`); Lauf 3 vermisst F–J → gelöscht. Teilüberdeckung: zurückgestellt A–E, Lauf 2 vermisst C–G → C–E bestätigt und gelöscht, F–G neu gegen M geprüft |
| DEL13 | H4 | `packages/core/tests/net/test_context.py`, `test_deletion_run.py` | 2 von 10 gescheitert (< 3) → nichts; 3 von 20 (15 %) → alle Bereiche der Quelle `request_failure_rate`, nichts gelöscht; 3 von 40 → nichts; Policy-Ablehnungen zählen nicht; 404 zählt nicht |
| DEL14 | Erstlauf, Mindestbestand | `test_deletion_run.py`, `sources/panda/test_course_list.py` | ohne `health` → nichts gelöscht, Basis gesetzt, auch kein Kurs außerhalb des Fensters (DS-R5); Gesamtlauf 2 → Verschwundenes und Fensterkurse gelöscht bzw. `window` zurückgestellt, Gesamtlauf 3 → Rest gelöscht; leere Kursliste ohne Basis → `minimum`; Uni-Web ohne Zeile → `minimum`; State verloren → alte Dateien bleiben |
| DEL15 | Kurs außerhalb des Fensters | `test_deletion_run.py`, `sources/panda/test_run_panda.py` | Zeile 6 → Ordner, Einträge, Teile, Aufträge, `state.courses`, Bestand und Kopie weg, `retired_stores` gesetzt; Zeilen 1a, 3, 4, 5 → bytegleich; Kursliste unvollständig → nichts; aus Kursliste verschwunden → gelöscht, in `unassigned/` → bleibt. DS-R4: gespeichert `inprogress: true`, Kursliste dieses Laufs führt ihn ohne `inprogress` und vor dem Fenster → gelöscht; gespeichert `inprogress: true`, Kurs nicht mehr in der Liste → gelöscht; gespeicherte Rolle lehrend, Kurs verschwunden → bleibt; nach dem Lauf trägt `state.courses` für jeden gelisteten Kurs `inprogress` und `semester` aus der Liste |
| DEL16 | Fensterschutz | `test_deletion_run.py` | jeweils mit vorhandener Basis der Kursliste (sonst DEL14): `SYNC_SEMESTERS` von 3 auf 1 mit 4 von 6 Einheiten fällig → Exit 2, `window`, Kandidaten in `deferred`; Folgelauf → genau diese gelöscht; weitere Einheit neu fällig im Folgelauf → neu gegen den Schutz geprüft; 1 von 6 → sofort; Uhr in der Zukunft mit `inprogress` in der Liste → laufende Kurse bleiben |
| DEL17 | Semesterteil | `test_deletion_run.py` | letzter Kurs des Semesters gelöscht → `general/` und Bestände weg, `data/<sem>/` per `rmdir`; Zusatzkurs im Semester → `general/` bleibt |
| DEL18 | Kalender | `services/calendar-sync/tests/test_reconcile.py`, `test_service.py` | Bestand in `retired_stores` fehlt → DELETE mit `If-Match`, kein KH3, nicht in KH2; ohne Exit-0-Gesamtlauf (KH0) → nichts; Bestand verloren ohne Eintrag → KH3 wie bisher; Schlüssel neu geschrieben → aus `retired_stores` |
| DEL19 | State-Schema | `packages/core/tests/storage/test_state.py` | `retired_stores` gültig; falscher Typ, Zeit ohne `Z`, 501 Einträge → begrenzt bzw. `ValueError`; State ohne Feld lädt; `health`-Altbestand mit fremden Schlüsseln lädt, Speichern lässt sie weg; `deferred`: `[]` lädt als leer, nicht leere Liste, unbekannte Regel, Kandidat ohne Präfix, doppelter Kandidat → `ValueError` |
| DEL20 | Signale | `services/sync/tests/test_cli_signals.py` | SIGTERM vor der Löschphase → 143, nichts gelöscht; SIGTERM während der Löschphase (injizierte Verzögerung) → ignoriert, Phase vollständig, Exit wie ohne Signal |
| DEL21 | Fehlerinjektion | `services/sync/tests/test_deletion_kills.py` (neu) | Matrix §10 |
| DEL22 | `OSError` | `test_deletion_kills.py` | EACCES beim `unlink` → Datei und Eintrag bleiben, `os_error` `step=delete`, Bereich unvollständig, übrige gelöscht; Folgelauf ohne Fehler → gelöscht. DS-R2: EACCES auf eine Datei mitten in einer Kurslöschung (bestätigt und unbestätigt) → alle anderen Dateien und der Bestand weg, `course-<id>` in `retired_stores`; `manifest.courses[<id>]`, `state.courses[<id>]`, der Eintrag der Datei und die Einträge ihrer Aktivität und ihres Abschnitts bleiben; Folgelauf ohne Fehler → Kurs vollständig weg, keine neue Zurückstellung bei bestätigter Löschung; ebenso innerhalb einer verschwundenen Aktivität |
| DEL23 | Log, Katalog | `packages/core/tests/output/test_log.py`, `tests/test_contract_docs.py`, `test_pilot_report.py`, `test_live_check.py` | alle neuen Zeilen strikt gültig; Katalog 126 Codes; F-Bericht mit `deferred`; keine Pfade im Log |
| DEL24 | Secrets | `test_deletion_run.py`, `helpers.secret_scan` | synthetisches Secret im Namen einer fremden Datei und eines Ordners → in keiner Ausgabe (Log, `state/`, Konsole) |
| DEL25 | Golden | `services/sync/tests/test_storage_golden.py` | Snapshot nach Lauf mit Löschungen und `retired_stores` |

## 10. Fehlerinjektion (Kill-Matrix)

Je Bereich: Kill an jedem Punkt, `torn` an jedem `write`, `OSError` ×3 an jedem Punkt. Prüfung nach jedem Fall: jede
eigene Datei in `data/` ist vollständig alt oder fehlt, nie halb; kein fremder Pfad geändert; `state.json` gültig
(alt oder neu); danach zwei saubere Läufe = Referenzlauf ohne Kill (Baum, State ohne Zeiten, Bestände, Kalender-Mock).

| Bereich | Operationen |
|---|---|
| K1 Datei verschwunden | `unlink` Datei, State-Speichern, danach `unlink` Rohdatei; Auftragsfälle (1)–(3) aus DEL3 (Kopie weg, Beförderung, alle weg) |
| K2 Aktivität ohne und mit D40-Inhalt, flach und Ordner | `unlink` je Datei, `rmdir` `my-submission/`, `rmdir` Ordner, State-Speichern |
| K3 Abschnitt und Unterabschnitt | `rmdir` von unten, State-Speichern |
| K4 Ankündigung | `unlink` `.md`, Anhänge, `rmdir`, State-Speichern |
| K5 Termine | `write_json` Bestand (`.tmp`, `fsync`, `replace`), Kopie in `data/`, `events.md`; DS-R9: Umzug von E aus `course-<id>` (A) nach `general-<sem>` (B) samt Entfernung eines Kandidaten in A, Kill und `OSError` an jeder Schreibgrenze beider Phasen (A und B, je `state/events/` und Kopie in `data/`) → in `state/events/` steht E in A oder B oder beiden, nie in keinem; ohne gespeicherte Zielkopie B steht E in A; zwei Folgeläufe → E nur in B |
| K6 Kurs | alle `unlink`, `rmdir`, `delete_state` Bestand, Kopie, State-Speichern mit `retired_stores`; zusätzlich je `unlink` `OSError` gefolgt von Kill an jedem späteren Punkt, danach Neustart ohne Fehler → Referenz (DS-R2) |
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
| 6 | `refactor(events): resolve the target state of every store in one function`, dann `feat(sync)!: release event deletion per store and candidate` (§3.5, `resolve_panda`, `resolve_sources`, `merge` mit `executable`; DEL10) | events, paul, uni-web grün |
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
| R6 | Fremde Dateien halten Ordner gelöschter Kurse | `deletion_skipped` mit `ids`; Nutzer räumt auf (D281, Antwort (A) auf F-DEL2) |
| R7 | Die Kalender-Bestätigung braucht Exit 0, den D234 seltener macht (fremde KH2/KH3-Fälle) | `retired_stores` deckt bewusste Löschungen; Rest im Folgepaket nach D293 |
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
  - Harness, Lauf 1 (ohne Basen): nichts gelöscht, Basen gesetzt; Lauf 2: verschwundene Datei, Aktivität, Ankündigung
    weg; fremde Notiz und `.stignore` bleiben; Kurs außerhalb des Fensters bei 4 von 6 Einheiten → Exit 2, `window`;
    Lauf 3 → gelöscht, `retired_stores` gesetzt;
  - `docker kill -s KILL` während der Löschphase (Verzögerung im Harness) → zwei Folgeläufe = Referenz;
  - `calendar-sync` gegen `dav_mock` im Projektnetz: Termine des gelöschten Kurses per DELETE entfernt, keine
    `calendar_deletion_deferred` mit `kh3`;
  - `helpers.secret_scan` über Volumes und `docker compose logs`: keine Marker; Dateien gehören `SYNC_UID:SYNC_GID`;
    Root-Dateisystem schreibgeschützt.
- Live-Check durch den Nutzer (Anleitung im Abschluss): L-DEL1 erster Gesamtlauf mit AP G → keine Löschung, auch nicht
  wegen des Fensters (nur Basen, DS-R5); L-DEL2 zweiter Gesamtlauf → `deleted`-Zeilen für Verschwundenes, Kurse
  außerhalb des Fensters gelöscht oder `deletion_deferred` mit `window`; L-DEL3 im Fall der Zurückstellung dritter
  Gesamtlauf → `deletion_confirmed`, ältere Kurse weg; L-DEL4 Kalender ohne Termine gelöschter Kurse.
- Unabhängiges Codereview (D71) ohne high/critical.

## 15. Annahmen und offene Fragen

- Provisorisch (Root, nachträglich vorzulegen): D280–D293.
- **F-DEL1** (Kalender-Bestätigung nach Exit 0 trotz D234): Antwort (b), Bestätigung je Bestand als eigenes kleines
  Paket nach AP G (D293); provisorisch, empfohlen, Nutzer nachträglich gefragt 2026-11-07 (Blocker-Regel, Zitat bei
  D142). Nicht in diesem Paket.
- **F-DEL2** (fremde Dateien in Ordnern, die entfallen sollen): Antwort (A), fremde Dateien und ihr Ordner bleiben
  (D281); provisorisch, empfohlen, Nutzer nachträglich gefragt 2026-11-07.
- Kein Intent-Nachtrag nötig: Intent „Kurse außerhalb davon werden wie andere Inhalte gelöscht“ und „das Projekt
  spiegelt, es sichert nicht“ decken D280–D292.

## Abschluss

Stand 2026-11-07, Umsetzung durch einen Subagenten des Root; letzte Gate-Runde und Merge hält `pkg/deletion/done` fest.

**Auftrag.** Nutzer 2026-11-07: „andere prios bitte. Buf packet, AP G, Dauerdienst, eownload passes, dann moodle
Abdeckung“ (AP G Priorität 2). Umgesetzt ab Plan-Commit 8ba125b (Spec und Plan nach D71 freigegeben), Schritte §12
1–11, Abnahmekriterien §9 (DEL1–DEL25), §10 (K1–K10) und §14. Nutzerpositionen laut Auftrag: das Projekt spiegelt,
sichert nicht; Kurse außerhalb des Fensters ohne Rückfrage (D212); Temp-Dateien dürfen einfach gelöscht werden;
Schutzregeln entscheiden automatisch; F-DEL1 (b) und F-DEL2 (A) provisorisch wie empfohlen.

**Basis-Commit.** 8ba125b (`pkg/deletion/start`), Branch `feat/deletion`.

**Schritte (Test zuerst; rot → grün).**

| # | Commit | rot | grün |
|---|---|---|---|
| 1 | 7874024 `feat(storage)` (DEL19) | `test_state.py` 15 failed | `packages/core/tests/storage` 398 passed |
| 2 | f64e134 `feat(core)` health (DEL11, DEL12) | Sammelfehler (Modul fehlt) | `test_health.py` 24 passed |
| 3 | 9416cec `feat(net)` H4, Katalog 126 (DEL13) | Sammelfehler `test_context.py`, `test_client.py` 7 failed, `test_cli.py` 1 failed | net 958, cli 3 passed |
| 4 | a36bfa5 `feat(panda)` `CourseReading` | 2 failed | 2 passed; Quellen 511 passed |
| 5 | 1ad0cdb `feat(sync)!` Löschphase (DEL1–DEL9, DEL12, DEL14, DEL20, DEL22–DEL24) | Sammelfehler gegen das Modul vor der Umsetzung (`Readings` fehlt) | `services/sync/tests` 859 passed |
| 6a | 5c811b5 `refactor(events)` `resolve_panda`, `resolve_sources`, `executable` (DEL10) | ImportError, `merge` TypeError, Uni-Web ImportError | events 141, PAUL/Uni-Web/End-to-End/Golden/Panda 306 passed |
| 6b | b99e534 `feat(sync)!` Termine je Bestand (DEL10) | 2 failed (Exit 0 statt 2) | 186 passed |
| 7 | 227e29a `feat(sync)!` Kurse und Semesterteile (DEL14–DEL17, DEL22 DS-R2) | Sammelfehler (`CourseListing`), Quelle 3 failed, Uni-Web-Minimum 1 failed | `services/sync/tests` 885 passed |
| 8 | 69d8da9 `feat(calendar-sync)` `retired_stores` (DEL18) | `reconcile` 3 TypeError, Dienst 1 failed | calendar-sync 214 passed |
| 9 | 658f81e `test(sync)` Kill-Matrix, Golden (DEL21, DEL25) | erste Läufe der Matrix: 3 Befunde im Code (unten) | 67 passed |
| 10 | 70fb8b1 `test(sync)` Testimporte; 74de4d2 `docs` README, Locations (DEL23) | DEL23-Tests ohne Codeänderung grün | Doku- und Vertragstests grün |
| — | 20698ac `docs(deletion)` D300–D308 | — | — |

DEL20 (Signale) entstand mit Schritt 5 ohne getrennten Rotlauf. Befunde der Kill-Matrix, in 658f81e behoben: (1) ein
`rmdir` eines Zwischenordners mit `OSError` hinterließ einen leeren Ordner ohne Eintrag (K1); (2) ein Kill zwischen
Löschen eines Semesterteils und State-Speichern verlor `retired_stores` der Bestände (K6); (3) ein gescheitertes
`rmdir` von `data/<sem>/` vergaß den Semesterteil (K6). Regeln dazu in D308.

**Kill-Matrix (`services/sync/tests/test_deletion_kills.py`).** Je Punkt Kill, `torn` an jedem `write`, EACCES, ENOSPC,
EIO; danach zwei saubere Läufe = Referenz (Baum, State, Bestände, Rohdateien, Journal):

| Bereich | Punkte | Fälle |
|---|---|---|
| K1 Datei, Teil, Auftragsempfänger (Kopie weg, Beförderung, alle weg) | 12 | 50 |
| K2+K3 Aktivitäten (Ordner, flach, mit D40-Inhalt), Abschnitt, Unterabschnitt | 18 | 74 |
| K4 Ankündigung | 10 | 42 |
| K5 Termine: Umzug A → B samt Entfernung in A, beide Phasen (Quelle und Löschphase) | 76 | 326; dazu Invariante „E in A oder B“ nach Kill und EIO an jedem Punkt |
| K6+K7 Kurs und Semesterteil, zusätzlich EACCES an jedem `unlink` gefolgt von Kill an jedem späteren Punkt | 25 | 329 |
| K8 Kill in bestätigter Löschung → Folgelauf ohne neue Zurückstellung | 10 | 42 |
| K9 ältere Fassung, Löschphase des Laufs mit neuer Fassung (Ordner / Einklappen), Kill und EACCES | je 7 | je 14 |
| K10 Kalender-Runde nach Kill vor dem State-Speichern (KH3), zwei Läufe, Runde löscht | gezielter Test | — |

Dazu echter SIGKILL in drei Phasen (nach dem ersten `unlink` eines Kurses, im State-Speichern, beim Ersetzen eines
Bestands) → zwei Läufe = Referenz. Kodierdienst nach Kill (DEL3): Übernahme an das alte Hauptziel, nächster Lauf löscht
es erneut (`test_encoding_service.py`).

**Abnahme.**
- Volle Suite (`.venv/bin` im PATH, `pytest -q`, ohne Netz) auf 20698ac: 4210 passed (12 min 40 s). Basis 8ba125b:
  4048 passed, 1 failed nur durch Dateiänderungen während des Laufs (allein grün).
- `rename_to_english.py check` 0, `check-contracts` 0, `generate_locations.py --check` 0 (in 74de4d2 neu erzeugt),
  Doku- und Vertragstests grün, `uv lock --offline --check` ok.
- Docker-Abnahme (Wegwerf-Klon in /tmp, Projekt `upbdelaccept<hex>`, Wegwerf-Tags, nur eigene benannte Volumes, keine
  Bind-Mounts, `sync` mit `network_mode: none`, Harness `.local/agents/scratch/deletion/docker_acceptance.py` und
  `inside.py`, Commit 20698ac): 17 passed, 0 failed — Build; Lauf 1 ohne Basen (Exit 0, 59 Basen, nichts gelöscht);
  Lauf 2 (Exit 2, `window` für 4 Kurse; verschwundene Datei, Aktivität, Ankündigung weg; Notiz und `.stignore`
  bleiben); `docker compose run --rm sync` ohne Netz Exit 1, Baum bytegleich; Lauf 3 (Exit 0, 4 Kurse gelöscht,
  `retired_stores`); Kalenderrunde löscht 12 Termine ohne `calendar_deletion_deferred`; `docker kill -s KILL` in der
  Löschphase, zwei Läufe danach = Referenz; Volumes und Ausgabe ohne Marker, alle Einträge 1000:1000, Wurzel
  schreibgeschützt; keine Volumes oder Images übrig.

**Abweichungen vom Plan.**
- Annahmen D300–D308 (provisorisch, nachträglich zu bestätigen), u. a.: ganzer Ordner einer ungelesenen Aufgabe
  bleibt (D300); `english_contracts.toml` erhält Identitätseinträge der zwei Codes (D305, Plan sagte „unverändert“);
  keine Löschphase nach Abbruch (D306); Kennzahlen der Terminbereiche `<teilquelle>:events` statt eigener
  PAUL-Monatsbereiche (D304).
- DEL3-Tests gegen den Kodierdienst liegen in `test_encoding_service.py` (nicht `test_work_file_kills.py`).
- K9 deckt die Löschphase des Laufs ab; Umbenennen und Einklappen der Folgeläufe decken die bestehenden OC20-Matrizen.
  K10 ist ein gezielter Test, keine volle Matrix. DEL9 „Kürzungs-`~` bleibt“ hat keinen eigenen Test (Code dafür
  unverändert).
- Docker-Abnahme Kalender: Runde des echten Kalendercodes im Container (abgeleitet vom Image `calendar-sync`) gegen den
  In-Process-`DavMock` auf demselben Volume, nicht gegen einen DAV-Server im Projektnetz.
- Bekannte Grenze: Löscht die Löschphase einen Termin, zeigt die `instructions.md` der Aktivität die Frist erst nach
  dem nächsten Lauf nicht mehr (die Texte entstehen im Quellschritt).
- Für den Merge: `cli.py` (Laufende) und `sources/panda/__init__.py` überschneiden sich mit scheduler und
  moodle-coverage (§11); wer später kommt, integriert und führt DEL4–DEL8 erneut aus.

**Live-Check (Nutzer, nach dem Merge):** L-DEL1 erster Gesamtlauf → keine `deleted`-Zeile, nur Basen; L-DEL2 zweiter
Gesamtlauf → `deleted`-Zeilen für Verschwundenes, Kurse außerhalb des Fensters gelöscht oder `deletion_deferred` mit
`window` (Exit 2); L-DEL3 bei Zurückstellung dritter Gesamtlauf (Zeitplan oder `docker compose run --rm sync --once`) →
`deletion_confirmed`, ältere Kurse weg; L-DEL4 Kalender ohne Termine gelöschter Kurse.

**Integration von `main` 470f097 (scheduler, Auftrag des Root 2026-11-07).** Merge `chore(deletion): integrate main`:
in `cli.py` läuft die Löschphase nach dem Ignorieren der Signale und vor `exit_code(…, refused=…)`, sodass Exit 3
`login_refused` vor 1 und 2 bleibt und der Zeitplaner Exit 2 als `ok` wertet; Katalog 131 Codes; README nennt
`--once` als Handlauf. Ein Lauf des Zeitplans und `--once` starten `upb-sync-start` ohne Argumente, also ohne Auswahl
`scope: full` mit Löschphase (Test `test_scheduled_and_once_runs_are_full_runs_with_the_deletion_phase_del1`).
D-Nummern ohne Kollision (scheduler D260–D261, deletion D280–D308). Suite und Docker-Abnahme der Integration stehen im
Bericht an den Root und im nächsten Review-Gate.

**Review-Runden.**
- Runde 1 (Codex, D71, auf dem integrierten Stand 57f55c3): freigabefähig mit einem Befund medium, der den Merge
  sperrte. DEL-R1: `_delete_semester` entfernte die Basen der Bestände eines Semesterteils, das abschließende
  `_remember` setzte sie für die im selben Lauf entschiedenen Terminbereiche wieder (z. B.
  `events:general-SS2024:panda-ics:events`); der nächste Lauf hielt den Semesterteil über diese Basis für vorhanden und
  meldete ihn erneut als gelöscht. Behebung: Bereiche entfernter Kurse und Bestände merkt sich die Phase
  (`_Phase.forget`); `_remember` überspringt sie, und ihr Vergessen wird nach `_remember` erneut angewandt. Test zuerst:
  `test_semester_part_removed_with_its_store_areas_is_no_candidate_again_del_r1` (rot: Basen
  `events:general-SS2024:*` blieben; grün nach der Behebung).
- Weitere Runden: ausstehend.

**Nutzerentscheidungen.** Keine neuen; D300–D308 sind Annahmen des Root nach der Blocker-Regel, nachträglich
vorzulegen.
