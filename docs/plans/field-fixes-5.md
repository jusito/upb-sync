# Paket field-fixes-5: Warnungen und Exit 1 aus den Service-Logs

## Auftrag

- Nutzer (Chat, 2026-11-21): „Check mal dir aktuellen Logs auf Probleme, läuft gerade als Service“.
- Root (Auftrag an den Subagenten, 2026-11-21), Befunde aus den Logs des Operators:
  1. Seit dem Lauf 2026-11-20 02:00Z (Code aff30c1; der Lauf am 2026-11-19 endete mit Exit 0) endet jeder Lauf mit
     Exit 1: `panda:events-html:72242` unvollständig mit `event_label_unknown` (Kurs 72242, Seminar mit zwei
     Workshops). Vermutung: Moodle 4.5 schaltet Workshop-Labels nach Ablauf in die Vergangenheitsform. Alle
     `activitydate`-Labels aller Module systematisch in beiden Sprachen prüfen.
  2. Warnung `paul_version` in jedem Lauf: PAUL meldet `15.00.007` (vorher `14.10.008`).
  3. Warnung `paul_date_unknown` in jedem Lauf (`upb_sync.sources.uni_web:_write`, `source=paul`).
  4. Optional: die Warnzeilen tragen keine Angabe; wertfreie Angabe (z. B. Modulname) ergänzen.
- Abnahmekriterien: Test zuerst (rot, dann grün) je Fix; Entscheidungen provisorisch (Root-Annahme); Spec und
  Bekanntlisten nachgeführt; volle Suite (aufgeteilt, Vordergrund), `check-contracts`, `rename_to_english.py check`,
  `generate_locations.py --check`, `git diff --check main...HEAD`.
- Keine Requests an PANDA oder PAUL. Öffentlich geladen: deutsches Sprachpaket Moodle 4.5
  (`download.moodle.org/download.php/direct/langpack/4.5/de.zip`, 2026-11-21).

Basis: `main` aff30c1 (Tag `pkg/field-fixes-5/start`), Branch `fix/field-fixes-5`.

## §1 Datumszeilen: Labels von Moodle 4.5 (D568)

### Befund

Quelle: `/workspace/moodle`, `git show origin/MOODLE_405_STABLE:mod/*/classes/dates.php`, `lang/en/*.php`, Sprachpaket
`de` 4.5. Labels je Modul (Präsens vor dem Datum, Vergangenheit danach):

| Modul | Schlüssel | Englisch | Deutsch | vor dem Fix bekannt |
|---|---|---|---|---|
| assign | `submissionsopen` / `submissionsopened` / `submissionsdue` | Opens / Opened / Due | Öffnet / Geöffnet / Fällig | ja (`_LABELS`) |
| choice, data, feedback, lesson, quiz, scorm | `core_course` `opens` / `opened` / `closes` / `closed` | Opens / Opened / Closes / Closed | Öffnet / Geöffnet / Schließt / Geschlossen | ja (`_LABELS`) |
| forum | `due` | Due | Fällig | ja (`_LABELS`) |
| workshop | `submissionsopen` / `submissionsopened` | Submissions open / opened | Abgaben öffnen / geöffnet | nur Präsens |
| workshop | `submissionsclose` / `submissionsclosed` | Submissions close / closed | Abgaben schließen / geschlossen | nur Präsens |
| workshop | `assessmentsopen` / `assessmentsopened` | Assessments open / opened | Beurteilungen öffnen / geöffnet | nur Präsens |
| workshop | `assessmentsclose` / `assessmentsclosed` | Assessments close / closed | Beurteilungen schließen / geschlossen | nur Präsens |
| chat | `nextchattime` | Next chat time | Nächster Chat | nein (nicht aufgenommen, s. u.) |

- Ursache: `_MODULE_LABELS['workshop']` in `packages/core/src/upb_sync_core/events/panda.py` kannte nur die vier
  Präsensformen. Sobald ein Workshop-Datum vergangen ist, zeigt Moodle die Vergangenheitsform; das unbekannte Label
  macht die Kurstermine unvollständig (`event_label_unknown`, Exit 1). Kurs 72242 hat zwei Workshops; das passt zum
  Beginn am 2026-11-20 [V: Datum der Workshop-Phase nicht aus Rohdaten belegt].
- Andere Module: alle Labels der Kernmodule waren schon bekannt (Test unten, ohne Codeänderung grün).
- Nicht aufgenommen: Chat (in den PANDA-Proben nicht vorhanden, Modul in Moodle 5.0 entfernt; der Sync besucht Chats
  nicht, spec §3.3). Grouptool und Zoom sind Fremd-Plugins ohne Quelle im Moodle-Repository; ihre bekannten Labels
  stammen aus den Proben, eine Vergangenheitsform ist nicht geprüft.
- `Letzte Abgabemöglichkeit` / `Cut-off date` (assign, Aufgabenseite) unverändert.

### Fix

Die acht Vergangenheitsformen (Deutsch, Englisch) ergeben denselben Typ wie die Präsensform.

### Test

`test_html_moodle_45_activity_date_labels_field_fixes_5` in `packages/core/tests/events/test_panda.py`: alle Labels
der Tabelle (außer Chat) je Modul ergeben genau einen Termin des erwarteten Typs, `complete=True`. Rot vor dem Fix:
genau die acht Workshop-Vergangenheitsformen.

## §2 PAUL-Version 15.00.007 (D569)

- Befund: `page()` in `services/sync/src/upb_sync/sources/paul_pages.py` kannte nur `14.10.008`. Proben ab
  `live-2026-11-15` tragen `15.00.007`; laut Root lesen Login, Prüfungen, Monatsansicht und Module live vollständig.
  Vorgesehen ist die Warnung als Hinweis auf eine ungeprüfte Version (AP-D „Seitentyp“, notes §PAUL).
- Fix: `KNOWN_VERSIONS = {'14.10.008', '15.00.007'}`; andere Versionen warnen weiter.
- Test: `test_known_paul_versions_field_fixes_5` (`14.10.008`, `15.00.007` ohne, `15.00.008`, `99.0` mit Warnung).

## §3 `k.Terminbuchung` (D570)

- Befund: die geschwärzte Prüfungsseite `live-2026-11-08` hat 7 Prüfungen, 4 davon mit Datum `k.Terminbuchung`
  (keine Terminbuchung); jedes andere Datum liest. AP-D sah dafür `unknown` mit `raw_text` und die Warnung
  `paul_date_unknown` vor; damit warnt jeder Lauf ohne Aussage.
- Fix: Konstante `NO_DATE_BOOKED`; eine Prüfung mit diesem Marker bleibt `unknown` mit `raw_text` (spec §4.3
  unverändert), warnt aber nicht. Ein sonst unlesbares Datum warnt weiter.
- Test: `test_no_date_booking_marker_without_warning_field_fixes_5` (Fixture: 4 Marker, keine Warnung; ein
  unbekanntes Monatskürzel warnt).

## §4 Logangabe für unbekannte Labels (D571)

- Befund: `prepare_panda` loggte je Fehlercode eine Sammelzeile ohne Angabe; Kurs und Aktivität standen nur im
  Bereich des Pilotberichts.
- Fix: `Projection.unknown_labels` (cmid, Modul) aus `build_activity_data`; `prepare_panda` loggt je unbekannter Zeile
  einmal `warning`, `error=event_label_unknown`, `ids=[Kurs, cmid]`, `comparison` = Modulname aus der festen
  Liste `KNOWN_MODULES` (D244; seit Review-Runde 1 in `upb_sync_core.events.panda`, `activities.py` importiert sie),
  sonst `other`, statt der Sammelzeile. Der Labeltext kommt nie ins Log. Keine neuen Felder oder Codes.
- Tests: `test_html_unknown_label_names_activity_field_fixes_5` (`test_panda.py`),
  `test_unknown_label_log_names_course_activity_and_module_field_fixes_5`,
  `test_unknown_label_log_module_from_fixed_list_and_per_line_field_fixes_5_r1_r2` (`test_end_to_end.py`).

## Doku

`docs/decisions.md` D568–D571, `docs/spec.md` Nachtrag 2026-11-21 im Logabschnitt, `docs/plans/notes-from-spec.md`
(PAUL-Version, `k.Terminbuchung`), `scripts/dev/english_words.toml` (drei englische Wörter).

## Abschluss

- **Auftrag:** oben (Nutzerzitat 2026-11-21, Root-Auftrag mit Befunden 1–3 und Logangabe).
- **Basis:** `main` aff30c1.
- **Rot (vor dem Fix):** 12 failed, 145 passed in `test_panda.py`, `test_end_to_end.py`, `test_paul_pages.py`: die
  acht Workshop-Vergangenheitsformen, beide Logangabe-Tests, `15.00.007`, `k.Terminbuchung`.
- **Abnahme (alles im Vordergrund, nach dem Fix):** `packages/core/tests` 3414 passed (2 Warnungen wie zuvor);
  `services/sync/tests/sources` 867 passed; übrige `services/sync/tests` 737 passed (die drei in paul-modules als
  vorbestehend genannten `test_live_check.py`-Fälle sind hier grün); `tests` + `calendar-sync`, `encode-videos`,
  `syncthing`, `util`, `vpn` 1330 passed. Ohne Befund: `rename_to_english.py check` (0, drei neue englische Wörter),
  `check-contracts` (0), `generate_locations.py --check`, `git diff --check main...HEAD`.
- **Docker-Abnahme:** keine (keine Änderung an Image, Compose oder Abhängigkeiten).
- **Review-Runden:**
  - Runde 1 (Codex, auf `468d6fe`): freigabefähig, zwei Befunde, beide Test zuerst behoben:
    - FF5-R1 [medium] `comparison` nahm jeden Bezeichner als Modulnamen (z. B. `operator_private_value`), entgegen der
      festen Liste D244. Fix: nur `KNOWN_MODULES`, sonst `other`; die Liste liegt jetzt einmal in
      `upb_sync_core.events.panda` (Duplikat in `activities.py` entfernt, dort importiert).
    - FF5-R2 [low] `build_activity_data` fasste Zeilen nach (cmid, Modul) zusammen; zwei unbekannte Labels derselben
      Aktivität ergaben nur eine Logzeile. Fix: ein Eintrag je Datumszeile.
    - Rot vor dem Fix: `test_html_unknown_label_names_activity_field_fixes_5` (zwei Zeilen einer Aktivität) und
      `test_unknown_label_log_module_from_fixed_list_and_per_line_field_fixes_5_r1_r2` (fremder Modulname → `other`,
      nicht im Log; zwei Zeilen derselben Aktivität → zwei Logzeilen); 2 failed, 139 passed.
    - Abnahme nach Runde 1: betroffene Tests (`test_panda.py`, `test_end_to_end.py`, `services/sync/tests/sources/panda`) 683
      passed; `packages/core/tests` 3415 passed (2 Warnungen wie zuvor); `services/sync/tests/sources` 867 passed;
      übrige `services/sync/tests` 737 passed; `tests` + übrige Dienste 1330 passed. Ohne Befund:
      `rename_to_english.py check` (0), `check-contracts` (0), `generate_locations.py --check`,
      `git diff --check main...HEAD`.
  - Runde 2 (Codex `162accb5`, auf `cd4f68a`): FF5-R1 und FF5-R2 geschlossen, keine neuen Befunde, freigabefähig.
- **Nutzerentscheidungen:** keine neuen; D568–D571 provisorisch (Root-Annahmen).
