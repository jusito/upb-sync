# Plan calendar-tweaks-spec: Spec-Phase Belegt und frei, Phasen, Anmeldeaufgaben, Fakultätsauswahl, Erinnerungen

Status: Spec-Phase 2026-11-08, Freigabe nach D71 · Umsetzung: [calendar-tweaks](calendar-tweaks.md) · Grundlage:
[decisions.md](../decisions.md) D340–D345 (Nutzer, entschieden 2026-11-08), D346–D351 (provisorisch; die Antworten zu
F-CT1–F-CT3 provisorisch, empfohlen, Nutzer gefragt 2026-11-08); Code `main` f9eff6d.

## Auftrag

Nutzer (Chat, 2026-11-08, über den Root, wörtlich): „Wir sollten noch die VEVENT und VTODO Eigenschaften und
überlappungen tweaken. Semester braucht man vermutlich nie als eigenständigen Eintrag, Vorlesungszeit unklar, außerdem
sind alle diese generischen Einträge mit "beschäftigt" eingetragen. Es gibt außerdem Prüfungsanmeldung Phase 1 und KW
Phase 1? Real World Crypto hat für Mntag den 9 jetzt ein Todo und Kalendereintrag, kann sinnvoll sein bin ich mir nur
unsicher. Voschläge?“

Vorschläge des Root und Antworten des Nutzers (2026-11-08, wörtlich):

1. Belegt nur für echte Termine, Semester ohne Eintrag, Vorlesungszeit als zwei Marker: „1 passt“ (D340, D341).
2. Fakultätsfilter: „Evt sollten wir non-kw,kw als option anbieten, default non-kw, mehre Einträge erlaubt mit
   Separator“ (D342).
3. Phasen als freier Ganztagsbalken, Anmeldephasen als Aufgabe: „Anmeldephase ist Aufgabe, ja, Abmeldung nicht.“ (D343)
4. Doppelte Fälligkeit, Fälligkeitstermin als freier Zeitpunkt: „Dann lassen wir es doppelt“ (D344).
5. Erinnerungen: „können wir Benachrichtigungen im Kalender eigentlich sinnvoll nutzen? Z.b. Erinnerung am Anfang und
   zur Halbzeit?“; während der Spec-Phase: „Was für Möglichkeiten hat man bei VALARM? Naja Halbzeit können wir ja auch
   berechnen. Überschreiben ist ok.“ und „Kein Audio, kein Email bitte. ok deine Vorschläge finde ich passend.“ (D345)

Vorgaben des Root (Auftrag 2026-11-08): spec §5.5 und verwiesene Stellen, `template.env` und README-Abschnitt zur
Variable; Plan `calendar-tweaks.md` mit Test-IDs CT…, Schritten (Test zuerst), Docker-Abnahme (DAV-Mock), Risiken,
Definition of Done; Entscheidungen ab D340; Optionen und Abwägungen zu `VALARM` in der Spec; RFC 5545 zu `VALARM` in
`VTODO`, `TRIGGER` (`RELATED`, absolut) und `ACTION:DISPLAY` prüfen. Nur Doku; keine Requests an Uni-Systeme; `.env`,
`panda.examples/`, HAR-Dateien und `.local/export/` nicht lesen; Commit auf dem Branch, kein Merge, keine Tags.

Abnahmekriterien der Spec-Phase:

- Jede Regel (belegt/frei, Marker, Phasen, Anmeldeaufgaben, Fakultätsauswahl, Erinnerungen) hat Bedingung, Folge und
  Tests; jede Ausformung außerhalb der Nutzerentscheidungen ist provisorisch mit Optionen festgehalten.
- `git diff --check` sauber; `check-contracts` 0 Befunde; Doku-Tests grün.

## Abschluss

- **Basis-Commit:** f9eff6d (`main`), Tag `pkg/calendar-tweaks-spec/start`; Branch `docs/calendar-tweaks-spec`,
  Worktree `.local/agents/worktrees/calendar-tweaks-spec`.
- **Belege (Drafter, 2026-11-08):** Code `main` f9eff6d gelesen: `services/calendar-sync` (`ical.py`, `tasks.py`,
  `reconcile.py`, `service.py`, `snapshot.py`), `packages/core/src/upb_sync_core/events/model.py` und `panda.py`,
  `services/sync/src/upb_sync/sources/uni_web.py` und `paul.py`, `deadlines/calculation.py`,
  `services/sync/config/deadline-rules.yaml`, `packages/core/src/upb_sync_core/net/policy.py` (K4-Body),
  `env_checks.py`, Compose-Dateien, `tests/test_template_env.py`; RFC 5545 §3.2.14, §3.3.6, §3.6.1, §3.6.2, §3.6.6,
  §3.8.2.7, §3.8.6.3 (rfc-editor.org, 2026-11-08). Befunde im Plan §2 (B1–B10).
- **Ergebnis:** spec §3.1 (Fakultätsauswahl), §5.5 (Nachträge „Darstellung je Art“, „Anmeldephasen als Aufgaben“,
  „Erinnerungen in der Aufgabenliste“ mit Optionen), §6 (`SYNC_FACULTIES`, Vorlage, `validate-env`); Plan
  [calendar-tweaks](calendar-tweaks.md) mit CT1–CT16; D340–D351; F-CT1–F-CT3.
- **Abweichung vom Auftrag (Drafter):** `template.env` und README sind in dieser Phase nicht geändert. Grund:
  `tests/test_template_env.py` verlangt, dass jede Variable der Vorlage auch in Compose und `env_checks.DEFAULTS`
  steht; eine Vorlagenzeile ohne Code macht den Doku-Test rot, und ein README-Absatz zu einer Variable, die noch
  nicht wirkt, wäre falsch. Der Wortlaut beider steht im Plan §5.2 und kommt in Schritt 1 zusammen mit Compose und
  `env_checks`.
- **Entscheidungen:** D340–D345 entschieden (Nutzer 2026-11-08); D346–D351 provisorisch.
- **Fragen an den Nutzer:** F-CT1 (KW allein verliert die allgemeinen LV-Phasen), F-CT2 (Prüfung nur mit Datum frei),
  F-CT3 (Halbzeit ab 2 Tagen, 08:00 für Daten). Auf Anweisung des Root (2026-11-08) mit der Empfehlung übernommen,
  provisorisch, empfohlen, Nutzer gefragt 2026-11-08: F-CT1 Option B als D351 (optionales Feld `faculties` je Regel, `lv-phase-1`/`-2` für
  beide), F-CT2 frei (D350), F-CT3 ja (D347). Die Abweichung zu `template.env` und README hat der Root angenommen.
- **Proben (Drafter, 2026-11-08, auf dem gestagten Entwurf):** `git diff --cached --check` sauber;
  `rename_to_english.py check` und `check-contracts` je 0 Befunde; `tests/test_contract_docs.py`,
  `tests/test_english_contracts.py`, `tests/test_repository_layout.py`, `tests/test_template_env.py`,
  `tests/test_architecture.py`, `tests/test_compose_contract.py`, `tests/test_rename_to_english.py`,
  `packages/core/tests/test_run.py`, `packages/core/tests/output/test_pilot_report.py` 221 passed. Nach der Übernahme
  von F-CT1–F-CT3 (D351) erneut: sauber, je 0 Befunde, dieselben Tests 221 passed.
- **Review-Runden:**
  - **Runde 1 (Codex, 2026-11-08, auf 42a4f1a):** Urteil freigabefähig; drei Befunde medium, alle eingearbeitet:
    - CTS-R1: Plan §4.3 hatte die Folgen von ungültigem Bestand (D6) und ungültiger Tombstone-Datei (D7) vertauscht.
      Jetzt wie D327: ungültiger Bestand → für ihn weder PUT noch DELETE; ungültige Tombstone-Datei → nur das Löschen
      nach Tombstone entfällt. CT8 um den zweiten Fall erweitert.
    - CTS-R2: CT11 erwartete nach S eine Erinnerung bei F, die §6.1 mit Beginn nicht vorsieht. Jetzt: nach S nur die
      künftige H, nach H keine; ohne Beginn getrennt mit F − 24 h.
    - CTS-R3: „jede Ressource einmal neu“ beim Übergang war falsch. Plan §3.3, R4, README-Hinweis, spec §5.5
      „Übergang“ und „Erinnerungen“, D350 beschreiben jetzt nur den geänderten Vergleichsinhalt (Termine und Phasen
      mit Uhrzeit, offene Aufgaben); CT6 prüft, dass ein unveränderter ganztägiger Termin sowie eine erledigte und eine
      markierte Aufgabe keinen PUT erhalten.
    Proben danach: `git diff --cached --check` sauber, `check` und `check-contracts` je 0 Befunde, dieselben Tests 221
    passed.
  - Weitere Runden: ausstehend.
