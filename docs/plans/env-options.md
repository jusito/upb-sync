# Plan env-options: Optionen über die `.env` für Kalender, Erinnerungen, Nacharbeiten und Videos

Status: Paket 2026-11-26 · Branch `feat/env-options` · Basis `main` 0700435 (`pkg/env-options/start`) · Entscheidungen
D586–D591 · Spec §5.5 (Nachtrag 2026-11-26).

## Auftrag

Nutzer (Chat, 2026-11-26), wörtlich:

1. „Ich möchte gerne für Vorlesungen und Übungen eine Aufgabe bekommen, s.d. ich antippen kann ob ich die schon
   aufgearbeitet habe.“
2. „Ich möchte über die .env Konfigurationsoptionen anbieten. D.h. z.B. genau diese Termine an/aus, Fristen nur Start /
   Ende / beide / aus, Videos an/aus, auch wieder mit default werten auskommentiert.“
3. „Termin wäre vermutlich zu feingranular, eher Kurswoche, muss nicht außer du sagst dieser Fall würde extra code
   erfordern der nur für jetzt einmalig ist. C d beantwortet sich von selsbt? F ja bin offen für Vorschläge“
4. „Reminders sollten tage sein vor der man eine Benachrichtigung möchte, 0 ist dann off? Exams nicht, reminders und
   tasks ja“.

Aufwand: moderat und verhältnismäßig (Nutzer: „denk bitte auch hier an moderaten verhältnismäßigen Aufwand“); je Teil
ein eigener Commit, damit er einzeln rücknehmbar ist.

Abnahmekriterien: je Teil Test zuerst (rot, dann grün); `services/calendar-sync/tests`, `services/util/tests`,
`services/sync/tests`, `tests/`, `packages/core/tests` grün; `rename_to_english.py check` und `check-contracts`,
`generate_locations.py --check`, `git diff --check main...HEAD` sauber; `docker compose config --quiet` mit Standard- und
abweichenden Werten. Docker-Abnahme: keine (nur `config`).

## Basis

`main` 0700435. Branch `feat/env-options`, Worktree `.local/agents/worktrees/env-options`.

## Annahmen des Root (provisorisch, in D586–D591 festgehalten)

- Standard `CALENDAR_REMINDER_DAYS` = 1 (wie die frühere Regel „einen Tag vorher“); Format „Nacharbeiten: ‹Kurs› (KW ‹n›)“;
  die Nacharbeiten liegen in derselben Liste „UPB Sync Aufgaben“; ganztägig Montag bis Sonntag.
- Kurs = Titel der PAUL-Sitzungen; Woche = ISO-Woche (Europe/Berlin) des Beginns; abgesagt = Ort „Termin entfällt“;
  eine zum Löschen vorgemerkte Sitzung zählt noch.
- Typzuordnung der Fristen (Teil C), siehe dort.
- `SYNC_VIDEOS` erkennt Videos an Linkart und Dateiendung, nicht am Inhaltstyp der Antwort (Teil F).
- Ausschalten entfernt die Einträge beim nächsten Abgleich (Teil G, D591).

## Änderungen

Je Teil eine Zeile: Befund → Änderung → Test (Rot/Grün).

**A · Nacharbeiten-Aufgaben** (`ff39edb`, `feat(env-options)`, `CALENDAR_REVIEW_TASKS`)

- Befund: Der Stundenplan ergibt nur Termine; eine Aufgabe zum Abhaken gab es nicht. Das Zustandsschema
  `calendar-sync.json` erlaubte nur `course-*` und `general-*` als Aufgaben-Schlüssel; ohne Tombstone entfernt D8 nie.
- Änderung: `tasks.py`: `derive` leitet je Stundenplan-Speicher, Titel und ISO-Woche eine Aufgabe ab
  (`REVIEW`, Beginn Montag, fällig Sonntag als `Date`, Stellvertreter-Ereignis ohne Ort, URL und Vorbehalt), `alarms`
  und Präfix nach D316 lassen sie aus; `service.py`: eine Aufgabe, deren Woche keine zählende Sitzung mehr hat, wird
  freigegeben, solange der Speicher vorhanden und gültig ist; `state.py`: `timetable-*` als Aufgaben-Schlüssel; Config,
  Compose (`calendar-sync`, `validate-env`), `template.env`; Seeds der Abnahme (`EXPECTED_TASKS` 6).
- Test: `test_review_tasks.py` (13 Tests: Woche und Kurs, Absage, Berlin-Zeit und Jahreswechsel, Form, Stabilität
  gegen Raum, Zeit und Uhr, Service: anlegen, aus, Häkchen bleibt, Woche entfällt, Speicher fehlt), Kern und Config.
  Rot: 29 fehlgeschlagen auf der Basis (mit zurückgesetztem `env_checks.py`); grün nach der Änderung.

**B · Sitzungen** (`0998acd`, `CALENDAR_SESSIONS`)

- Befund: Sitzungen erscheinen immer als `VEVENT`.
- Änderung: `ical.is_session`; `service._desired` erzeugt für abgeschaltete Sitzungen nichts und gibt ihre Namen frei
  (auch gemerkte ohne Termin im Bestand).
- Test: `test_calendar_options.py` B1–B4. Rot: 3 von 4 (B1 ist der Standard) vor der Änderung des Dienstes; grün danach.

**C · Fristen** (`e0d9b43`, `CALENDAR_DEADLINES`)

- Befund: Keine Wahl der Seite einer Frist.
- Typzuordnung aus `events/panda.py` (`_EVENT_TYPE`, Datumszeilen): Start-Seite `opens` (`open`, `opensubmission`,
  Anmeldebeginn „öffnet“), `start` („startet“, Zoom), `grading-opens` (`openassessment`, „Beurteilungen öffnen“);
  End-Seite `submission` (`closesubmission`, „fällig“, „Abgaben schließen“), `closes` (`close`, „schließt“,
  Anmeldeende), `cutoff` („Letzte Abgabemöglichkeit“), `grading-closes` (`closeassessment`, „Beurteilungen
  schließen“). Nur Quelle `panda` in einem Kurs-Speicher; `other`, Anmeldephasen, Prüfungen, allgemeine Termine,
  Sitzungen und alle Aufgaben bleiben unberührt.
- Änderung: `ical.OPENING`, `ical.CLOSING`, `ical.deadline_hidden`; `_hidden` im Dienst.
- Test: `test_calendar_options.py` C1 (je Modus), C2 (Wechsel entfernt und legt an). Rot: 4 von 9 mit abgeschalteter
  Filterung (Mutation); grün danach.

**D · Aufgaben** (`874e6a0`, `CALENDAR_TASKS`)

- Befund: Die Aufgaben aus Abgaben, Tests, Workshops und Anmeldephasen ließen sich nicht abschalten.
- Änderung: `_task_on`, `_switched_released` (gemerkte und ableitbare Namen der abgeschalteten Art); unabhängig von
  `CALENDAR_REVIEW_TASKS`.
- Test: `test_calendar_options.py` D1–D4. Rot: 4 von 13 vor der Änderung; grün danach.

**E · Erinnerungen** (`1eb4fd7`, `CALENDAR_REMINDER_DAYS`, Bruch der bisherigen Regel)

- Befund: Die Regel (Beginn, Halbzeit, sonst ein Tag vorher; D345, D347) war nicht einstellbar.
- Änderung: `tasks.alarms(task, days)`: genau eine Erinnerung (Datum: 08:00 Europe/Berlin am Tag F−N, Zeitpunkt:
  F − N×24 h), 0 = keine, Nacharbeiten nie; `body` und `item` bekommen `reminder_days`; `HALFWAY_FROM` entfällt; der
  Vergleichs-Hash enthält die Erinnerung, ein neuer Wert schreibt offene Aufgaben einmal neu; Seeds der Abnahme.
- Test: die Tests CT9–CT11 in `test_tasks.py` und `test_service.py` auf die neue Regel umgestellt, neu EO-E1–E7 und
  `test_calendar_options.py` E1/E2. Rot: 9 von 60 in `test_tasks.py` vor der Änderung; grün danach.

**F · Videos** (`9add7bd`, `SYNC_VIDEOS`)

- Befund: Der Sync lädt jedes Video; die Löschphase behandelt Dateien, die ein Lauf nicht bestätigt, als entfallen.
- Änderung: `media.job.is_video` (Linkart oder Videoendung), `media.sync.process` überspringt solche Links ohne Request
  und meldet eine schon geladene Datei oder einen offenen Kodierauftrag als gesehen (daher löscht keine Löschphase
  sie); `Environment.videos`, CLI, Startskript, Compose (`sync`, `validate-env`), Hilfe, Vorlage; `flatten` macht aus
  einer Ressource mit Video keine neue Einzeldatei. Kodierdienst unverändert.
- Test: `test_videos_off.py` (kein Request und nichts geschrieben je Linkart, Dateien laden wie bisher, offener Auftrag
  und bestätigte Datei bleiben gesehen), `test_deletion_run.py` (volle Läufe des echten PANDA-Quelltexts mit
  Löschphase: die Datei bleibt, kein Request), CLI und Startskript. Rot: Importfehler vor der Änderung; mit
  abgeschaltetem Behalten (Mutation) fallen genau die zwei Tests, die das Behalten belegen; grün danach.

**G · Verdrahtung** (in jedem Teil): Variable nur im nutzenden Dienst über `environment:` (D114), `validate-env` prüft sie
mit derselben Funktion (`env_checks`, D116; Standard in `DEFAULTS`, leer = Standard), `template.env` auskommentiert mit
Standard und deutscher Erklärung. Prüfungen: `tests/test_compose_contract.py`, `tests/test_template_env.py`.

**H · Doku**: `docs/spec.md` Nachtrag 2026-11-26 (§5.5), `docs/operations.md` (Kalender, Videos),
`docs/decisions.md` D586–D591, dieser Plan.

## Abnahme

- Läufe (2026-11-26, Branch-Spitze): `services/calendar-sync/tests`, `services/util/tests`, `packages/core/tests` und
  `tests/` zusammen: 4803 bestanden; `services/sync/tests`: 1631 bestanden. Nicht gelaufen: `services/encode-videos/tests`
  (der Kodierdienst ist unverändert).
- `rename_to_english.py check` und `check-contracts`: 0 Befunde; `generate_locations.py --check`: sauber;
  `git diff --check main...HEAD`: sauber.
- `docker compose --env-file <synthetische Datei> config --quiet` mit den Standardwerten und mit
  `CALENDAR_SESSIONS=off`, `CALENDAR_DEADLINES=end`, `CALENDAR_TASKS=off`, `CALENDAR_REVIEW_TASKS=off`,
  `CALENDAR_REMINDER_DAYS=7`, `SYNC_VIDEOS=off`: beide ohne Fehler; jede Variable erscheint genau in dem Dienst und in
  `validate-env`.
- **Docker-Abnahme: keine** (nur `config`). Die Abnahme-Skripte `services/calendar-sync/acceptance/acceptance.py`
  sind an die neue Zahl der Aufgaben und die neue Erinnerungsregel angepasst, aber nicht gegen Docker gelaufen; ihr
  Test gegen die Rechenregeln des Codes (`test_acceptance_harness.py`) ist grün.
- Ehrlicher Vermerk zum Test zuerst: Die Tests der Dienste und der Verdrahtung waren je Teil vor der Änderung des Dienstes
  rot (siehe oben). Die Kern- und Config-Tests der Schalter B–F entstanden zusammen mit `env_checks`, nicht einzeln
  rot beobachtet; für A wurde `env_checks` zurückgesetzt und Rot beobachtet.

## Grenzen und offene Punkte

- Ein Video, dessen Typ nur die Antwort zeigt (Dateiname ohne Videoendung, etwa `lecture.bin` mit `video/mp4`), lädt auch
  mit `SYNC_VIDEOS=off`: davor ist kein Request nötig, danach schon. Das Verhalten ist nicht eigens getestet.
- Ein anderer Wert für `CALENDAR_REMINDER_DAYS` ändert den Inhalt jeder offenen Aufgabe: ein Häkchen an einer bei uns
  offenen Aufgabe geht dabei einmal verloren (D314, D591).
- Das Gate (Codex-Review, Merge) macht der Hauptagent.

## Review-Runden

- **Codex-Review Runde 1** (auf `fad6737`): nicht freigabefähig, ein Befund.
  - EO-R1 (high) `services/sync/src/upb_sync/media/sync.py`: `_kept` fand bei zwei Video-Einzeldateien derselben Quelle
    im selben Ordner für beide Links den ersten Treffer; die zweite vorhandene Datei galt als nicht gesehen und wurde
    Löschkandidat (verletzt D590). Behandelt: Eine Einzeldatei-Ressource (`link.name`) findet ihre Datei über ihren
    Namen im Ordner und nur, wenn der Pfad im Zustand steht (Datei, Teil oder Kopie eines offenen Auftrags).
    Rot (Test zuerst, ohne Fix): `test_two_single_files_of_one_source_both_stay_seen_eo_r1` (Medien) und
    `test_two_resources_of_one_video_source_both_survive_videos_off_eo_r1` (volle Läufe mit Löschphase, drei Läufe
    mit `SYNC_VIDEOS=off`); grün mit dem Fix. `services/sync/tests`: 1633 bestanden (vorher 1631 + zwei neue).
    `rename_to_english.py check` 0 Befunde, `git diff --check` sauber.
  - Bewertung des Codex-Reviews zur Abweichung vom Test zuerst (Kern- und Config-Tests der Schalter B–F ohne
    einzeln beobachtetes Rot): kein Blocker.
