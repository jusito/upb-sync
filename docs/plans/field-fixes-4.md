# Plan field-fixes-4 — eigene Abgabe von „Sheet 1“ nicht gespiegelt

Paket `field-fixes-4`, Branch `fix/field-fixes-4`, Basis `77c4c80` (Tag `pkg/field-fixes-4/start`).

## Auftrag

- Nutzer (2026-11-09): „Nagut, meine Abgabe für Exercise 1 Agentic software engineering wurde heute Nacht
  synchronisiert?“
- Root (Beobachtung aus Logs, Zustand und Ablage des Operators): Kurs 71763, Aufgabe „Sheet 1“, cmid 3534242,
  fällig So 2026-11-08 23:59 Europe/Berlin, in der Nacht vor der Frist abgegeben; P13 zeigt die Zeile unbewertet
  („–“). Die Läufe 2026-11-08 18:38Z und 19:19Z lasen die Aufgabenseite (`media_start ids=[71763, 3534242]`). Der
  geplante Lauf 2026-11-09T02:00Z (Code 786be61) verarbeitete den Kurs, schrieb aber keine Zeile mit 3534242;
  `instructions.md` sagt weiter „Bisher wurden keine Aufgaben abgegeben“, `my-submission/` fehlt.
- Ziel: Die eigene Abgabe einer unbewerteten Aufgabe wird im nächsten Lauf gespiegelt, ohne den Schutz von A1
  zu schwächen (keine Aufgabenseite nach der Bewertung oder mit PDF-Feedback, request-policy P5 `assign/view.php`).
  Eine übersprungene Aufgabenseite hinterlässt eine Logzeile (`info`, mit Grund) statt eines stillen `continue`.
- Vorgabe: Bleibt der Fix im Vertrag von A1, Test zuerst umsetzen; lockert er den Schutz vor dauerhaften
  Änderungen, nach dem Befund anhalten und Optionen mit Empfehlung berichten.

## Befund

Moodle-Belege aus `MOODLE_405_STABLE` (`/workspace/moodle`, `git show origin/MOODLE_405_STABLE:<pfad>`; der
Arbeitsbaum dort steht auf `main` 6.0dev, die Zeilen weichen ab).

1. **Unser Code.** `services/sync/src/upb_sync/sources/panda/__init__.py:334-336` (Basis) übersprang jede Aufgabe
   außerhalb von `role.a1` ohne Logzeile. `role.py:104-106` (Basis) verlangt für A1: Rolle studierend, gültige P11
   ohne Warnung, P13-Zeile vorhanden und unbewertet, cm in P11 vorhanden und **kein Bereich `grades`**. Das ist
   der Vertrag aus request-policy §3.4 A1: „Der Bereich `grades` ist leer, es gibt also keinen
   `assign_grades`-Datensatz des Nutzers.“
2. **P11 meldet `grades` unabhängig vom Filter.** `mod/assign/lib.php:1463-1486`: `assign_check_updates_since()`
   setzt `submissions` und `grades` für jeden `assign_submission`- bzw. `assign_grades`-Datensatz des Nutzers mit
   `timecreated > since OR timemodified > since`; P11 sendet `since: 0`, also meldet jeder vorhandene Datensatz.
   Der Filter `configuration` wirkt nur in `course_check_module_updates_since()`.
3. **Das eigene Speichern oder Einreichen legt keinen `assign_grades`-Datensatz an.** `submit_for_grading()`
   (`locallib.php:6834`), `save_submission()` (`:7625`) und `update_submission()` schreiben nur
   `assign_submission` und über `gradebook_item_update()` die Gradebook-Note (`datesubmitted`, keine Note).
   Alle Aufrufe `get_user_grade(…, true)` in `mod/assign/locallib.php` liegen in Bewertungswegen der Lehrenden
   (Schnellbewertung, Bewertungsformular, Zurücksetzen auf Entwurf, Stapel-Workflow).
4. **Aber das PDF-Feedback-Plugin legt ihn nach jeder Abgabe an.** `assignfeedback_editpdf` hört auf
   `submission_created` und `submission_updated` (`feedback/editpdf/db/events.php:29,33`), die die
   Abgabe-Plugins beim Speichern auslösen. Ist das Plugin in der Aufgabe aktiv, stellt
   `observer::queue_conversion()` (`classes/event/observer.php:53-68`) die Ad-hoc-Aufgabe `convert_submission` ein.
   Diese ruft im Cron `document_services::get_combined_pdf_for_attempt()` auf (`classes/task/convert_submission.php:102`),
   die über `get_combined_document_for_attempt()` (`classes/document_services.php:274`, Aufruf `:284`)
   `get_user_grade($userid, true, $attemptnumber)` ausführt. `get_user_grade()` (`locallib.php:3958-4014`) legt
   dann einen Platzhalter an: `grade = -1`, `grader = -1`, `timecreated` = jetzt (`:4009` `insert_record`).
5. **Folge.** Nach der Abgabe und dem nächsten Cron von PANDA meldet P11 für die Aufgabe `grades` mit der ID des
   Platzhalters, obwohl niemand bewertet hat und P13 weiter „–“ zeigt. A1 scheitert an `'grades' in checked[i]`,
   die Aufgabenseite wird nicht mehr gelesen, `my-submission/` und `instructions.md` bleiben auf dem Stand vor der
   Abgabe. Das passt zu allen Beobachtungen: vor der Abgabe (18:38Z, 19:19Z) gelesen, nach der Abgabe (02:00Z)
   still übersprungen; Rolle, P13-Zeile und die übrigen Aktivitäten des Kurses unverändert. Andere Gründe
   (Warnung in P11, fehlende Instanz, anderer `since`) hätten den ganzen Kurs bzw. auch die früheren Läufe
   betroffen. Nicht live belegt [V]: dass PDF-Feedback in „Sheet 1“ aktiv ist (in PANDA nur für Lehrende
   sichtbar); es ist in Moodle standardmäßig aktiv, wenn Ghostscript eingerichtet ist.
6. **Warum A1 den Datensatz ausschließt.** request-policy P5 `assign/view.php` mit PDF-Feedback (Zeile
   „keine Markierung; darum A1“): Die Studierendensicht ruft `get_assign_feedback_status_renderable()` auf
   (`locallib.php:5487`), liest `get_user_grade($user->id, false)` (`:5494`) und ruft bei vorhandenem Datensatz
   und nicht leerem Feedback-Plugin `editpdf::view()` auf (`feedback/editpdf/locallib.php:371`). Diese ruft bei
   veröffentlichten Anmerkungen (`has_annotations_or_comments($grade->id, false)`, `:375`) `get_widget()` (`:382`),
   das Stempeldateien dauerhaft kopiert (`:59`, `create_file_from_storedfile` `:104`, `:116`, `:135`). Ein
   Platzhalter ohne Anmerkungen löst das nicht aus; ein Datensatz mit veröffentlichten PDF-Anmerkungen ohne Note
   schon. Weder P11 (`grades` nennt nur IDs, keine Zeiten, keine Note) noch P13 (Note „–“, Feedback-Spalte nur
   aus dem Gradebook-Text, ohne PDF-Anmerkungen) unterscheiden die beiden Fälle.

Schluss: Den Platzhalter zuzulassen hieße, A1 von „kein `assign_grades`-Datensatz“ auf „P13 zeigt keine Note“ zu
lockern. Dann läse der Lauf die Seite auch bei PDF-Feedback ohne Note, und `get_widget()` könnte Stempeldateien
kopieren — genau die Wirkung, die request-policy als „keine Markierung“ einstuft. Das ist eine Vertragsänderung,
die den Schutz lockert; nach Auftrag hier angehalten.

### Optionen zur Spiegelung (Entscheidung des Nutzers)

- **A — Vertrag bleibt (Stand nach diesem Paket).** Kein Lesen nach dem Platzhalter. Folge: In Aufgaben mit
  PDF-Feedback wird die eigene Abgabe praktisch nie gespiegelt (nur, wenn ein Lauf zwischen Abgabe und Cron
  liegt); jetzt mit Logzeile `comparison=grade_record`.
- **B — A1 auf D39 wörtlich: Seite lesen, solange P13 die Zeile unbewertet zeigt, auch mit `grades`.** Eine
  Zeile in `role.py`, request-policy §3.4 A1 und P5-Zeilen neu. Restrisiko: Bei veröffentlichten PDF-Anmerkungen
  ohne Note (ohne Bewertungsworkflow, sonst bleibt das Plugin verborgen) kopiert `get_widget()` fehlende
  Stempeldateien in den Bereich der Bewertung und in `systemstamps`. Meist sind sie schon kopiert, weil die
  Lehrperson beim Anmerken dasselbe `get_widget()` aufruft; neu kopiert wird ein seither neu eingerichteter
  Stempel und, wenn die Kopie in `systemstamps` fehlt (alte Bestände, wiederhergestellte Backups), auch ein
  vorhandener Bewertungsstempel (`feedback/editpdf/locallib.php` Z. 121–135, Codex-Review Runde 1). Braucht nach AGENTS.md die doppelte Bestätigung oder die Einstufung als technischer Zwischenspeicher
  nach D46.
- **C — Neue rein lesende Vorprüfung oder Quelle,** z. B. `mod_assign_get_submission_status` für Abgabe und
  Feedback-Dateibereiche ohne `assign/view.php`. Schützt vollständig, wenn der Dienst nichts schreibt; das ist
  nicht geprüft (er ruft u. a. `update_effective_access()` und die Feedback-Renderables auf,
  `mod/assign/externallib.php:2343-2465`). Neue Request-Art, braucht Moodle-Analyse, request-policy-Zeile und
  Spec-Paket.

Empfehlung: **B**, weil es der Nutzerentscheidung D39 („nur solange die Bewertungsübersicht keine Bewertung
zeigt“) entspricht, das Restrisiko eng ist (PDF-Feedback ohne Note und neuer Stempel) und keine neue Request-Art
nötig ist. Wer jede Kopie ausschließen will: C als eigenes Spec-Paket. Bis zur Entscheidung gilt A.

**Entschieden (Nutzer 2026-11-09, doppelt bestätigt): B** (D461). Erklärung des Root: „Sobald jemand eine Aufgabe
mit PDF-Anmerkungen bewertet hat, ändert das bloße Öffnen der Aufgabenseite etwas in PANDA. Moodle kopiert dabei
Stempelbilder der Lehrenden, die sie für Anmerkungen in PDFs nutzen, dauerhaft in deine Bewertung.“ Antwort: „Das
scheint mir akzeptabel, weil ich es beim öffnen selber unabsichtig getriggert hätte. B! B!“

## Fix (in diesem Paket, im Vertrag)

- `services/sync/src/upb_sync/sources/panda/role.py`: `RoleProof.a1_skipped` nennt je Aufgabe, die A1 nicht
  erfüllt, den ersten gescheiterten Teil in der Reihenfolge `grade_row_missing` (keine P13-Zeile), `graded`
  (P13 zeigt eine Note), `updates_unknown` (P11 ungültig, mit Warnung oder ohne die Instanz), `grade_record`
  (Bereich `grades`). `a1` bleibt in der Menge unverändert (D460).
- `services/sync/src/upb_sync/sources/panda/__init__.py`: Statt des stillen `continue` eine Zeile `info`,
  `step=assignment_skipped`, `comparison=<Grund>`, `ids=[Kurs, cmid]`, ohne `error`; der Kurs bleibt vollständig.
- `docs/spec.md`: neue Werte im Nachtrag der Logwerte und beim Absatz „Eigene Abgabe“; `docs/decisions.md` D460.

### Rot/Grün

- `services/sync/tests/sources/panda/test_field_fixes_4.py`: Gründe je Fall in `check_role` und Logzeile im Lauf
  (Platzhalter `grades` bei „–“, bewertet, ohne P13-Zeile). Rot vor der Änderung (`RoleProof` ohne
  `a1_skipped`, keine Zeile `assignment_skipped`), danach grün.

## Fix nach Entscheidung B (D461)

- `role.py` `_a1_skipped`: Die Bedingung `'grades' in checked[i]` entfällt; die übrigen Teile von A1 bleiben (Rolle
  studierend, gültige P11 ohne Warnung mit der Instanz, P13-Zeile vorhanden und ohne Note). Der Grund
  `grade_record` kommt nicht mehr vor.
- `docs/decisions.md` D461 (entschieden; D460 vermerkt die Ablösung), `docs/request-policy.md` (P5-Zeile,
  Nebenwirkung „P5 `assign/view.php` mit PDF-Feedback“, §3.4 A1), `docs/spec.md` (Assignments, „Eigene Abgabe“,
  Nachtrag der Logwerte, S6).

### Rot/Grün (D461)

- `test_field_fixes_4.py`: `test_a1_names_the_failed_part[grades-None]` (P11 `grades`, P13 „–“ erfüllt A1) und neu
  `test_placeholder_grade_record_reads_own_submission` (Lauf liest P5 und spiegelt `my-submission/` mit
  `online-text.md`, keine Zeile `assignment_skipped`); `test_skipped_assignment_page_is_logged` behält nur den
  bewerteten Fall (`graded`). `test_role.py::test_positive_role_and_strict_a1[grades-student-True]` erwartet A1.
  Rot vor der Änderung an `role.py`: 3 failed, 27 passed (A1 leer mit `a1_skipped={9900001: 'grade_record'}`, kein
  Abruf von `/mod/assign/view.php`); danach 30 passed.

## Abschluss

- Basis: `77c4c80` (`pkg/field-fixes-4/start`).
- Entscheidungen: D460 (Logzeile für übersprungene Aufgabenseiten), provisorisch als Annahme des Root,
  nachträglich zu bestätigen; Teil `grade_record` und „A1 unverändert“ abgelöst durch D461. D461 (Option B: A1 ohne
  P11-Bereich `grades`, Aufgabenseite solange P13 keine Note zeigt; Stempelkopie durch `assignfeedback_editpdf`
  beim Ansehen hingenommen), entschieden vom Nutzer 2026-11-09, doppelt bestätigt.
- Umsetzung B ab Commit `cc0a2ee` (Diagnose und Logzeile D460).
- Abnahme (Stand D460, `cc0a2ee`): Volle Suite mit `.venv` des Worktrees im `PATH`: 5405 passed (932 s). Ohne Befund:
  `rename_to_english.py check` und `check-contracts` (je 0 Befunde), `generate_locations.py --check` (nach
  `--write` für die neue Funktion `role:_a1_skipped`), `git diff --check`. Docker-Abnahme entfällt, weil Compose
  und Images unverändert sind.
- Abnahme (Stand D461): Volle Suite mit `.venv` des Worktrees im `PATH`: 5405 passed (975 s; ein Fall entfällt, ein
  Test kommt hinzu). `rename_to_english.py check` 0 Befunde (nach Umbenennung des neuen Tests), `check-contracts`
  0 Befunde, `generate_locations.py --check` ohne Befund, `git diff --check` ohne Befund. Docker-Abnahme entfällt
  (Compose und Images unverändert).
- Review-Runden: Runde 1 (Codex `5afeedc8`, auf `e08a757`): freigabefähig, ein Befund low (Risikobeschreibung
  der Stempelkopie zu eng), im Plan korrigiert; Code unverändert.
- Nutzerentscheidungen: D461 (Option B, 2026-11-09, Zitat in D461 und im Befund oben).
