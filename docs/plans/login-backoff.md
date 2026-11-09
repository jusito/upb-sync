# Plan login-backoff — Anmeldesperre nach einem abgebrochenen Lauf

Paket `login-backoff`, Branch `fix/login-backoff`, Basis `74a789d` (Tag `pkg/login-backoff/start`).

## Auftrag

- Beobachtung (Nutzer über den Root, 2026-11-09): Ein Handlauf meldete sich erfolgreich an, las rund 50
  PANDA-Seiten, dann drückte der Nutzer Strg+C. Der nächste Handlauf wurde mit `login_blocked` für 12 h abgelehnt.
- Vorschlag des Root, vom Nutzer angenommen (Chat, 2026-11-09: „Vorschläge 1-3 akzeptiert“):
  1. Abweisung (Exit 3): 12 h bleiben.
  2. Abbruch oder Absturz nach erfolgreicher Anmeldung: Sperre sofort aufheben.
  3. Abbruch oder Absturz vor oder während der Anmeldung: 3 h statt 12 h.
  Erklärung, die der Nutzer zu 2 sah: „Der Lauf merkt sich im Zeitplanerstand, sobald die Anmeldung erfolgreich
  war. Bricht er danach ab, hebt der Zeitplaner die Sperre auf.“
- Vorgaben des Root: „erfolgreiche Anmeldung“ umfasst jede Quelle, die sich im Lauf anmeldet (PANDA und PAUL je ein
  Versuch); ist der Versuch von PAUL gesendet und sein Ergebnis beim Abbruch offen, gilt das als „während der
  Anmeldung“ (3 h); kam es nicht mehr zu PAULs Versuch, wird aufgehoben. Der Vermerk muss einen Absturz des Kindes
  überstehen und zur Sperrreihenfolge (D191) und zur Regel „älteres Ergebnis wird verworfen“ passen. Die Schranke
  von 7 Abweisungen bis zum Halt und die Grenzen je 24 h bleiben. Nachholen, `slots_skipped`, `--force` und
  `--resume` prüfen.
- Abnahmekriterien: Test zuerst (rot, dann grün) in den Zeitplanertests; volle Suite, `check-contracts`,
  `rename_to_english.py check`, `generate_locations.py --check`, `git diff --check`.

## Befund

- `schedule_plan.reserve` setzt vor jedem Lauf `login_not_before = Start + 12 h`; `after_run` hebt sie bei `ok`,
  `error` und `run_not_startable` auf und lässt sie bei `aborted` und `run_crashed` stehen (D193 (3), D194 (4)).
  Der Zeitplaner wusste nicht, ob das Kind sich schon angemeldet hatte; ein abgebrochener Lauf sah aus wie einer,
  der vielleicht gerade abgewiesen wurde. Der Live-Fall folgt daraus direkt (Strg+C → Exit 130 → `aborted` → 12 h).
- Anmeldeversuche gibt es genau an zwei Stellen, beide im Kind (`upb-sync`): PANDA `Session.login` (P2, ein
  Versuch je Lauf) und PAUL `paul_login.log_in` (A3, ein Versuch je Lauf, nach einer Abweisung bei PANDA keiner).
  Das Kind hält die Ablagesperre; Schreiben in den Zeitplanerstand aus dem Kind hieße Standsperre nach Ablagesperre,
  gegen die Reihenfolge Dienst → Lauf → Stand → (im Kind) Ablage (D191).

## Entwurf (D470, provisorisch, Annahme des Root)

1. **Meldung des Kindes.** Der Zeitplaner gibt jedem Kind das Schreibende einer Pipe mit; ihre Nummer steht in
   `SYNC_LOGIN_FD`. Das Kind schreibt je Ereignis eine Zeile `<ereignis> <quelle>`: `attempt` unmittelbar vor dem
   Request mit den Zugangsdaten (P2 bzw. A3), `accepted`, sobald die Quelle sie angenommen hat (PANDA: Ende von
   `login` mit gültigem `sesskey`; PAUL: A3 mit 302 auf das gebundene A4-Ziel), `refused` bei `login_refused` oder
   `password_expired`. Feste Wörter, keine Werte. Ohne Variable (Live-Check, `--entrypoint upb-sync-start`),
   mit Nummer 0–2 oder wenn der Deskriptor keine Pipe ist, schreibt es nichts. Was in der Pipe steht, bleibt
   nach einem Absturz des Kindes lesbar; Schreiben in eine Pipe braucht keine Sperre.
2. **Stand der Anmeldung im Zeitplaner** (`login_report.Logins`): `refused`, sobald eine Quelle abgewiesen hat;
   sonst `logged_in`, wenn mindestens eine Quelle angenommen hat und kein Versuch offen ist; sonst offen (kein
   Versuch oder einer ohne Antwort).
3. **Sperre aus dem Stand** (`schedule_plan`): offen → mindestens Start + 3 h (`UNKNOWN_BACKOFF`); `logged_in` →
   aufgehoben; `refused` → mindestens Start + 12 h (`LOGIN_BACKOFF`, unverändert).
   - Vorab-Vermerk: mindestens Start + 3 h statt 12 h (der Stand ist noch offen).
   - Während des Laufs (geändert nach LB-R1): Liest der Zeitplaner eine Abweisung, vermerkt er die Sperre (12 h)
     sofort im Zeitplanerstand (`note_login`, Lesen, Ändern, Schreiben unter der Standsperre, die er nach der
     Laufsperre nimmt; Reihenfolge wie D191). Senken darf er sie erst nach dem Ende des Kindes; bis dahin bleibt die
     Vorab-Sperre von 3 h stehen. Er liest die Pipe bei jedem Warteschritt (höchstens 1 s) und nach dem Ende des
     Kindes bis zu ihrem Ende; dann vermerkt er den Stand, vor dem Ergebnis. Ein Vermerk zu einer Nummer, die der Stand nicht vergeben hat oder schon angewendet hat, ändert
     nichts (wie `result_stale`, ohne Zeile). Scheitert ein solcher Vermerk (Signal beim Warten auf die
     Standsperre, Schreibfehler), läuft das Kind weiter; das Ergebnis vermerkt die Sperre ohnehin.
   - Ergebnis: `ok`, `error`, `run_not_startable` heben auf (unverändert); Exit 3 bestätigt mindestens 12 h
     (unverändert); `aborted` und `run_crashed` nach dem Stand der Anmeldung (Punkt 3).
   - Unterbrochen (Zeitplaner beendet, bevor er das Ergebnis speichert): Es gilt der zuletzt vermerkte Stand, also
     3 h, solange das Kind lief (auch nach `accepted`), aufgehoben nur nach dem Ende des Kindes mit Stand angemeldet,
     12 h nach `refused`. Damit bleibt eine Abweisung auch dann 12 h
     gesperrt, wenn der Zeitplaner zwischen Ende des Kindes und Speichern des Ergebnisses stirbt (bisherige Zusage
     der Spec), solange er die Zeile `refused` vorher gelesen hat.
4. **Folge, Halt, Grenzen unverändert.** `aborted` und unbekannte Ergebnisse zählen weiter nicht zur Folge;
   `run_crashed` zählt weiter, auch nach erfolgreicher Anmeldung. Jede bestätigte oder gemeldete Abweisung sperrt
   12 h; daher bleiben höchstens 3 Abweisungen je 24 h und der Halt nach 72 h (höchstens 7) für Läufe ohne `--force`
   und ohne `--resume`. 3 h gelten nur, wenn keine Abweisung bekannt ist.
5. **Nachholen, `slots_skipped`, Handlauf.** `apply_backoff` liest nur `login_not_before`; eine kürzere oder
   aufgehobene Sperre lässt weniger oder keine Termine entfallen. Der Bezug (D192) bleibt: ein abgebrochener Termin
   wird nicht wiederholt. Ein Handlauf vermerkt Stand und Sperre gleich, nicht aber Termine. `--force` übergeht
   weiter Sperre und Halt; hebt eine Anmeldung in einem erzwungenen Lauf eine ältere Sperre auf, ist das dieselbe
   Wirkung wie ein Ergebnis `ok`. `--resume` unverändert.

Restrisiken (provisorisch hingenommen): Bricht ein Lauf genau zwischen der Abweisung und der Zeile `refused` ab
oder stirbt der Zeitplaner, bevor er sie liest, gilt 3 h statt 12 h; die Schranke je 24 h zählt ohnehin nur
bestätigte Ergebnisse (D191 (7)). Ein Abbruch vor dem ersten Versuch gilt nach Nutzerentscheidung 3 als „vor der
Anmeldung“ (3 h), obwohl kein Request mit Zugangsdaten gesendet wurde.

## Umsetzung

- `services/sync/src/upb_sync/login_report.py` (neu): `report` (Kind), `Logins` (Zeitplaner).
- `sources/panda/session.py`, `sources/paul_login.py`: Meldungen an den drei Stellen.
- `schedule_plan.py`: `UNKNOWN_BACKOFF`, `note_login`, Parameter `login` von `after_run`/`apply_result`.
- `scheduler.py`: Pipe und `SYNC_LOGIN_FD` je Kind, Lesen, `note_login`, Stand an das Ergebnis.
- Tests: `test_schedule_plan.py`, `test_scheduler.py`, `test_scheduler_manual.py`, `test_scheduler_kills.py`,
  `test_scheduler_process.py`, `scheduler_fakes.py`, `test_login_report.py` (neu), `sources/panda/test_session.py`,
  `sources/test_paul_login.py`.
- Doku: `docs/spec.md` (Lauf, Anmeldesperre, Handlauf), `README.md`, `docs/decisions.md` D470, Hilfetext.

## Abschluss

- Basis: `74a789d` (`pkg/login-backoff/start`).
- Entscheidungen: D470 (Nutzerentscheidungen 1–3 vom 2026-11-09, Ausformung provisorisch als Annahme des Root).
- Rot (Tests vor dem Code, auf `74a789d`): `test_schedule_plan.py`, `test_scheduler.py`, `test_scheduler_kills.py`,
  `test_scheduler_manual.py`, `test_login_report.py` brechen beim Sammeln ab (`login_report`, `note_login`,
  `UNKNOWN_BACKOFF` fehlen); `test_scheduler_process.py` 5 failed (Deskriptoren `[0, 1, 2]` ohne Pipe, Sperre nach
  `kill` mit Anmeldung bleibt, Strg+C nach Anmeldung sperrt); `sources/panda/test_session.py` und
  `sources/test_paul_login.py` 10 errors (keine Meldungen). Grün nach der Umsetzung: die betroffenen Module 396 passed
  (mit `tests/test_architecture.py`).
- Angepasste Erwartungen (Vertragsänderung D470, keine Abschwächung der Grenzen): Vorab-Sperre 3 h statt 12 h in
  `test_schedule_plan.py` (Vorab-Vermerk, unbekannter Lauf, Abbruch und Absturz nach Abweisung), `test_scheduler.py`
  (gescheitertes Ergebnis-Speichern, Signal beim Ergebnis), `test_scheduler_manual.py` (getöteter Handlauf),
  `test_scheduler_kills.py` (Tod nach Exit 0 ohne Meldung); Kind-Umgebung und Deskriptoren um `SYNC_LOGIN_FD`
  erweitert. Die Kill-Tests mit Exit 3 melden jetzt wie ein echtes Kind `attempt` und `refused`; die Zusagen „Sperre
  bleibt 12 h nach Tod vor dem Ergebnis“ und „höchstens 3 Versuche je 24 h über vier Tage mit Kills“ gelten
  unverändert.
- Abnahme: Volle Suite mit `.venv` des Worktrees im `PATH` (`uv sync --offline`): 5472 passed (976 s).
  `rename_to_english.py check` 0 Befunde (nach Einordnung neuer englischer Wörter in `english_words.toml` und
  Umbenennung eines Tests mit „still“), `rename_to_english.py check-contracts` 0 Befunde,
  `generate_locations.py --check` ohne Befund (nach `--write` für die neuen Funktionen), `git diff --check` ohne
  Befund. Docker-Abnahme entfällt: Compose und Images unverändert, die Pipe ist im Test mit echten Prozessen
  (`test_scheduler_process.py`, SIGKILL und SIGINT des Kindes) abgedeckt.
- Review-Runden:
  - Runde 1 (Codex, nicht freigabefähig): LB-R1 [high], `scheduler.py` Z. 201, 208–211: Nach `accepted panda`
    vermerkte der Zeitplaner während des Laufs `login_not_before = None`; sendet das Kind danach `attempt paul` (A3
    mit Zugangsdaten, vielleicht `refused paul`) und stirbt der Zeitplaner vor dem nächsten Lesen, steht keine
    Sperre im Stand (0 h statt des dokumentierten Rests von 3 h), ein Handlauf kann sofort neu anmelden. Codex
    reproduzierte das mit einer Fehlerinjektion über `Context.child` und echter Pipe. Erledigung: Der Zeitplaner
    senkt die Sperre nie, solange das Kind läuft; während des Laufs vermerkt er nur eine gelesene Abweisung (12 h),
    sonst bleibt die Vorab-Sperre (Start + 3 h). Aufheben, 3 h oder 12 h vermerkt er nach dem Ende des Kindes und
    dem Lesen der Pipe, dann folgt das Ergebnis. Preis: Stirbt der Zeitplaner selbst während eines angemeldeten
    Laufs, bleiben 3 h statt keiner Sperre (D470 Restrisiko); Strg+C und `docker compose stop` heben nach
    erfolgreicher Anmeldung weiter auf. Rot zuerst: `test_scheduler_kills.py::
    test_kill_during_the_run_keeps_a_block_before_every_further_login_lb_r1` (Kind schreibt je Warteschritt eine
    Phase; PANDA angenommen und gelesen, dann `attempt paul`/`refused paul`, Zeitplaner stirbt vor dem Lesen bzw.
    nach PAULs Annahme während des Laufs) 2 failed auf `448a257` (`None` statt `2026-11-09T13:00:00Z`), grün nach der
    Änderung; dazu Fall „beide angenommen, Abbruch“ in `test_scheduler.py` (hebt auf). Angepasst:
    `test_scheduler_process.py::test_manual_run_stopped_by_sigint_after_the_login_leaves_no_block_d470` erwartet
    während des Laufs die Vorab-Sperre von 3 h statt keiner, nach Strg+C weiter keine Sperre. Abnahme nach Runde 1: volle Suite
    5477 passed (1011 s), `rename_to_english.py check` 0 Befunde (nach Einordnung von „phased“, „dup“),
    `check-contracts` 0, `generate_locations.py --check` und `git diff --check` ohne Befund.
  - Runde 2 (Codex `8417589a`, auf `91791ec` nach Integration von main 4de6fcb): LB-R1 geschlossen, keine neuen
    Befunde, freigabefähig.
- Nutzerentscheidungen: „Vorschläge 1-3 akzeptiert“ (Chat, 2026-11-09), Zitat oben.
