# Plan scheduler: Zeitplan und Dauerbetrieb des Syncs

Status: Entwurf 2026-11-06, Freigabe von Spec und Plan nach D71; Nutzerentscheidungen 2026-11-07 („Deine Vorschläge passen so.“): Standard
täglich 03:00, Halt bei Abweisung nach 72 h (SCH-R1 (b)), PAUL zählt mit, `Restarting`, Sperre 12 h, kein Live-Check
mit falschem Passwort; übrige Root-Annahmen in D190–D195 provisorisch, nachträglich beim Nutzer zu bestätigen · Spec-Paket: [scheduler-spec](scheduler-spec.md) · Grundlage:
[decisions.md](../decisions.md) D190–D195 (Nutzerwunsch vom 2026-11-06 mit Zitat in D190); [spec.md](../spec.md) §1,
§6 (Nachtrag Zeitplan), §7.1, §9 O26–O27 · setzt [user-decisions](user-decisions.md) und
[operator-config](operator-config.md) voraus (user-decisions seit 7688da5 auf `main`, operator-config noch nicht umgesetzt).

**Namensstand und Reihenfolge:** Code und Tests auf `main` 0e80fad, Spec-Phase auf `main` fdf7a31 (user-decisions
umgesetzt; Doku von operator-config-addendum D210–D217 und moodle-coverage D230–D245 gemergt). Die Umsetzung beginnt erst,
wenn auch die Umsetzung von operator-config (mit Nachtrag) auf `main` ist, weil die Pakete dieselben Dateien
ändern (`services/sync/src/upb_sync/cli.py`, `services/sync/scripts/start_sync.py`, `packages/core/src/upb_sync_core/env_checks.py`,
`services/util/src/upb_sync_util/validate_env.py`, alle Compose-Dateien, `template.env`, `tests/test_compose_contract.py`,
`tests/test_env_values_never_written.py`). Dieser Plan beschreibt den Stand danach: kein Dry-run, kein
`VIDEO_MAX_MIB`, kein `submissions/`; `env_checks.DEFAULTS`, Vorlagentest `tests/test_template_env.py` (D173),
Konsolendatei `upb_sync_core/output/console.py` (D175) und Wächterkanäle `install_guards` (D176) gibt es. Zeilenangaben
gelten für 0e80fad und sind nach den Merges neu zu suchen.

## 1. Ziel und Abgrenzung

**Ziel:**

1. `sync` läuft dauerhaft und startet zu den Terminen aus `SYNC_SCHEDULE` (Cron, Europe/Berlin) je einen Lauf als
   Kindprozess; ein normaler Fehler wartet auf den nächsten Termin (D190, D191).
2. Verpasste Termine werden höchstens einmal nachgeholt; ein Lauf über den nächsten Termin lässt diesen ausfallen
   (D192).
3. Kritische Fehler, die über eine Haltefrist in jedem Lauf auftreten (72 h bei abgewiesener Anmeldung, sonst 24 h),
   halten den Dienst an, sichtbar und mit einem Befehl fortsetzbar; eine abgewiesene Anmeldung erhält einen eigenen
   Code `login_refused`, Exit 3 und eine Anmeldesperre von 12 h, die vor jedem Lauf vorab vermerkt wird (D193,
   D194).

**Nicht in diesem Paket:**

- Löschsteuerung (AP G ohne Zeitplan: H2–H4, Löschen verschwundener Inhalte in `data/`, Erstlauf-Regeln, Kurse
  außerhalb des Fensters nach D172): eigenes Paket (D195).
- Benachrichtigung, Healthcheck, Webhook: nicht gewünscht (Intent „vorerst nicht nötig“, wie D110).
- Zeitzone, Jitter oder Mindestabstand einstellbar; mehrere Zeitpläne je Quelle.
- Änderungen an Kodier- und Kalenderdienst.

## 2. Befunde

Code `main` 0e80fad; Moodle-Quelltext aus dem lokalen Clone `/workspace/moodle`, Branch `origin/MOODLE_405_STABLE`, nur
gelesen.

- B1 Compose: `services/sync/compose.yaml` hat `restart: "no"`, `entrypoint: [upb-sync-start]` und den Kommentar
  „Sync als One-shot-Job; Zeitplan folgt separat in AP G“; ebenso der Kopf von `compose.yaml` im Root. Kodier- und
  Kalenderdienst laufen mit `restart: unless-stopped` und `init: true`.
- B2 `upb-sync-start` (`services/sync/scripts/start_sync.py`) bildet ohne eigene Argumente aus `SYNC_SOURCE` und
  `PANDA_COURSE` die Argumente und ersetzt sich per `os.execvp` durch `upb-sync`; die PID bleibt. Fehler davor: Exit 4
  bzw. 1, nur stderr.
- B3 `upb-sync` (`cli.py`): Signale nach D72 ab dem ersten Schritt (`_abort` → `RunAborted`, 128 + Signal), Ablagesperre
  mit 600 s Wartezeit (`lock.take`, sonst `storage_blocked`, Exit 4), `SYNC_RUN_ID` (16 kleine Hex) aus der Umgebung,
  `exit_code(areas, error=context.aborted is not None)` (Z. 270), `state.record_run` nur ohne Signal. Jede Ausnahme im
  Lauf wird als `internal_error` mit Exit 1 abgeschlossen (Z. 158–161); ein „interner Fehler“ ist also Exit 1, ein
  Absturz außerhalb von Python (OOM-Kill, Segfault) zeigt sich nur als Signal-Ende des Prozesses.
- B4 `login_failed` hat heute mehrere Ursachen. PANDA (`sources/panda/session.py` `login`, Z. 31–90): P1-Status ≠ 200,
  Netzfehler, nicht erkennbare Antwortseite, nicht verfolgbare Umleitung nach P2 (`_loginredirect`: `client.redirect`
  folgt nur Zielen der Policy, P1 erlaubt nur `testsession`) und fehlender `sesskey`. PAUL (`sources/paul_login.py`
  Z. 68–72, 109–112): A3 nicht 302 oder falsches Ziel, Netzfehler während des Versuchs. Netz- und Anmeldefehler sind
  also nicht unterscheidbar.
- B4a Moodle 4.5 unterscheidet die Ursachen einer Abweisung nach außen nicht: ungültiges `logintoken`
  (`lib/moodlelib.php` Z. 3851–3865, ohne Passwortprüfung), gescheiterter LDAP-Bind auch bei Störung
  (`auth/ldap/auth.php` Z. 214–237), falsches Passwort, gesperrtes Konto ergeben `invalidlogin` und dieselbe
  Umleitung (`login/index.php` Z. 286–295, 375–385; Codex-Review Runde 1, SCH-R1).
- B5 Moodle 4.5 `login/index.php`: Nach jedem Passwort-POST leitet Moodle um (Z. 375–385, „We must redirect after every
  password submission“): bei Erfolg auf `login/index.php?testsession=<id>` (Z. 284), sonst mit `loginerrormsg` in der
  Sitzung auf `login/index.php?loginredirect=…`. `lib/authlib.php` `login_attempt_failed`: Die Sperrzählung
  `login_failed_count` beginnt neu, wenn der letzte Fehlversuch länger als `lockoutwindow` zurückliegt (Moodle-Standard
  30 min); ohne `lockoutthreshold` keine Sperre. Ob PANDA diese Standards nutzt und ob das IMT zentral sperrt, ist
  unbekannt (spec §9 O27).
- B6 `paul_login.log_in` meldet sich nicht an, wenn der Lauf schon abgebrochen ist (`context.aborted`, Z. 57); nach einer
  Abweisung bei PANDA gibt es also keinen PAUL-Versuch im selben Lauf.
- B7 Zugangsdaten (`secret/credentials.py` `load_env_credentials`): `IMT_USER`/`IMT_PASS` gehen ins Register und werden
  danach aus `os.environ` entfernt; `/proc/<pid>/environ` behält sie (D114 akzeptiert).
- B8 Sperren (`storage/lock.py`): Namen als feste Liste, Deskriptoren mit `O_CLOEXEC`, `take(…, wait_time, tick)`,
  Reihenfolge Dienstsperre → Ablagesperre.
- B9 F-Bericht (`output/pilot_report.py` Z. 216): `run_end` gilt nur mit Exit-Code aus (0, 1, 2, 4, 130, 143).
- B10 Kalenderdienst (`calendar-sync` `service.py` `main`): Signale setzen nur ein `threading.Event`; Warten mit
  Zeitgrenze; nach Signal Exit 0. Muster für den Zeitplaner.
- B11 Zeitzone: `upb_sync_core.events.times.BERLIN = ZoneInfo('Europe/Berlin')`; das Image nutzt die Zonendaten des
  Basisimages wie die Termine. Die Standardbibliothek hat keinen Cron-Parser; im Offline-Cache von uv liegt keiner
  (nur `tzdata`); `uv.lock` enthält keinen.
- B12 Dienststände unter `state/` (`encoding-service.json`, `calendar-sync.json`) haben je eine Allowlist in
  `storage/state.py` und werden über `Storage.write_json` atomar geschrieben.

## 3. Ausdruck und Prüfung (D190)

### 3.1 Modul `packages/core/src/upb_sync_core/schedule.py`

- `ScheduleInvalid(Exception)` mit Attribut `rule` (fester englischer Text, nie der Wert).
- `parse(text: str) -> Schedule`:
  - Länge ≤ 120 Zeichen; Trennung an Läufen von ASCII-Leerzeichen und Tabs, führende und folgende werden ignoriert;
    genau fünf Felder.
  - Feld = Liste, durch `,` getrennt, ohne leere Elemente. Element: `*`, `*/n`, `a`, `a-b`, `a-b/n`; Zahlen
    `[0-9]{1,2}` (nur ASCII), `a ≤ b`, `n ≥ 1`, alle Werte in den Grenzen des Felds (Minute 0–59, Stunde 0–23, Tag
    1–31, Monat 1–12, Wochentag 0–7, 7 wird 0). `a/n` (ohne Bereich) ist ungültig.
  - `dom_star` bzw. `dow_star`: Feld beginnt mit `*` (auch `*/2`), wie Vixie-Cron.
  - Genau ein Minutenwert nach Auflösung (`0`, `00`, `0-0`, `*/60`; nicht `*`, `*/15`, `0,30`).
  - Möglichkeit: Ist `dom_star` falsch und `dow_star` wahr, muss es einen Monat der Menge mit einem Tag der Menge
    geben, der in diesem Monat existiert (Februar mit 29); sonst „never matches a calendar day“. Ist einer der beiden
    Werte wahr bzw. sind beide eingeschränkt (dann genügt der Wochentag), gibt es immer einen Tag.
  - Regeltexte: `must be five cron fields: minute hour day month weekday`, `must use numbers, *, a-b, lists and /n
    within the field limits`, `must name exactly one minute`, `never matches a calendar day`,
    `must not be longer than 120 characters`.
- `Schedule.day_matches(d: date) -> bool`: Monat in der Menge und, je nach Sternen, Tag und/oder Wochentag
  (`d.isoweekday() % 7`); beide eingeschränkt → einer genügt.
- `Schedule.next_after(instant: datetime) -> datetime | None` (`instant` mit Zeitzone; Ergebnis in UTC, streng
  später): Kalendertage in Europe/Berlin ab dem lokalen Datum von `instant`, höchstens 9 Jahre (deckt `29 2` über
  einen ausfallenden Schalttag 2100 hinaus nicht ab, das liegt außerhalb jeder Laufzeit); je passendem Tag die
  Stunden aufsteigend, die eine Minute: `naive.replace(tzinfo=BERLIN, fold=0)` → UTC; ergibt der Rückweg nach Berlin
  nicht dieselbe naive Uhrzeit, gibt es sie nicht (Sommerzeit-Lücke) → überspringen. `fold=0` liefert bei doppelter
  Uhrzeit nur das erste Mal; das zweite wird nie erzeugt. Erstes Ergebnis `> instant` gewinnt. Keine Schleife über
  Minuten.
- `Schedule.count_between(start, end) -> int`: Zahl der Termine in `(start, end]` über `next_after`, höchstens 10 000.
- Keine Abhängigkeit, keine Ein- und Ausgabe; reine Funktionen.

### 3.2 Prüfung, Standard, Vorlage, Compose

- `env_checks.DEFAULTS["SYNC_SCHEDULE"] = "0 3 * * *"` (täglich 03:00, Nutzer 2026-11-07); `env_checks.sync_schedule(env)`: Wert
  `env.get("SYNC_SCHEDULE", DEFAULTS[…])`, leer gilt wie fehlend (wie `VIDEO_PRESET`); sonst `parse`, Rückgabe `None`
  oder `rule`. Eintrag in `CHECKS`. `env_checks.schedule(env) -> Schedule` für den Dienst (gleiche Regel).
- `validate-env`: neue Zeile je Ergebnis wie bei den anderen Variablen; Compose gibt `SYNC_SCHEDULE:
  "${SYNC_SCHEDULE:-0 3 * * *}"` an `validate-env` und `sync`, sonst niemandem.
- `template.env` (Form nach D173, Gruppe nach den Quelleinstellungen):

  ```dotenv
  # Optional: Zeitplan des Syncs als Cron-Ausdruck mit fünf Feldern (Minute Stunde Tag Monat Wochentag), Uhrzeit
  # Europe/Berlin, genau eine Minute (höchstens ein Lauf je Stunde). Standard: täglich 03:00. Sonntags 05:30 wäre
  # 30 5 * * 0. Wirkt nach docker compose up -d. Uhrzeiten zwischen 02:00 und 02:59 entfallen einmal im Jahr.
  # SYNC_SCHEDULE=0 3 * * *
  ```

  Der Vorlagentest (OC7) erkennt den Namen über Compose und vergleicht `0 3 * * *` mit Compose und `DEFAULTS`.
- Abnahme der Compose-Interpolation in der Docker-Abnahme (§10): unquotiert (`SYNC_SCHEDULE=30 5 * * *`) und quotiert
  (`SYNC_SCHEDULE="30 5 * * *"`) kommen bytegleich an; `$` kommt nicht vor.

## 4. Zeitplaner (D191, D192)

### 4.1 Einstieg `upb-sync-scheduler`

- Modul `services/sync/src/upb_sync/scheduler.py` (Ablauf, Prozess, Signale) und reines Modul
  `services/sync/src/upb_sync/schedule_plan.py` (Planung, Klassen, Folge, Halt; ohne Uhr, Prozess, Ein- und Ausgabe).
  Konsolenbefehl `upb-sync-scheduler = "upb_sync.scheduler:main"` in `services/sync/pyproject.toml`; er liegt damit im
  venv des Images. Das Image-`ENTRYPOINT` bleibt `upb-sync` (Hilfe über `docker run --rm upb-sync:local --help`).
- Aufruf:
  - ohne Argumente: Zeitplaner (§4.2);
  - genau `--resume`: Zeitplanerstand löschen (§5.3);
  - `--once`, optional mit `--force`: Handlauf (§5.4) mit `upb-sync-start` ohne Argumente;
  - sonst: Handlauf (§5.4) mit `upb-sync-start <argv ohne --force>` (auch `--source …`, ungültige Argumente:
    `upb-sync-start` bzw. `upb-sync` prüfen und antworten wie heute); `--help` bzw. `-h` allein und `--source uni-web`
    ohne weitere Argumente: `os.execvp` wie heute, ohne Zeitplanerstand (keine Anmeldung);
  - `--resume` mit weiteren Argumenten, `--once` mit anderen Argumenten als `--force`, doppeltes `--force`: Exit 4
    `invalid_call`.
  - Scheitert der Start von `upb-sync-start`: `internal_error` mit fester `location`, Exit 1 (wie `start_sync.py`).
- Erster Schritt in jedem Fall: `install_guards()` und `console.install("sync")` (D176, D175, entschieden D211); die
  Konsolenzeilen von Zeitplaner und Kind landen in derselben Datei `logs/sync/console-<datum>.log` (Anhängen, eine
  Schreiboperation je Zeile, OC13). `upb-sync-scheduler` kommt in die Liste der Einstiege von operator-config §6.2.
  Ausgaben nur als Kompaktzeilen über `Log` (Positivliste, Register); kein `print`, kein roher stderr-Weg (der
  Architekturtest aus operator-config §6.3 gilt für `upb_sync/scheduler.py` und `upb_sync/schedule_plan.py`).
  `location` an Fangstellen nur über `location_of` aus `KNOWN_LOCATIONS`; nach dem Anlegen der Module
  `scripts/dev/generate_locations.py --write` (Drift-Test `tests/test_locations.py`).

### 4.2 Start des Zeitplaners

In dieser Reihenfolge, jede Zeile über `Log.only_stderr(register, strict=False)`:

1. Signalbehandlung: SIGTERM und SIGINT setzen nur `stop` (`threading.Event`) und merken das erste Signal.
2. `env_checks.sync_schedule` → Fehler: `level=error`, `error=invalid_call`, `step=check_schedule`, Exit 4.
3. Verzeichnisse `state/` und `logs/` unter `SYNC_ROOT` vorhanden und beschreibbar (wie `cli._directories_ready`) →
   sonst `directory_missing`/`directory_not_writable` mit `step=check_<name>`, Exit 4.
4. Register: `IMT_USER` und `IMT_PASS` nur eintragen, wenn sie ihre Prüfung bestehen (wie `validate-env`, D175 (4));
   kein Fehler, wenn nicht (dann scheitert der Lauf selbst mit `credentials_missing`).
5. Sperre `lock.take(root, lock.SCHEDULER, wait_time=10)` (neuer Name `.sync-scheduler.lock`) → `Blocked`:
   `error=scheduler_busy`, Exit 4.
6. Stand laden (§4.6) → ungültig: `error=scheduler_state_invalid`, Exit 4. Halt gesetzt: `level=error`,
   `error=scheduler_halted`, `comparison=<klasse>`, `at=<seit>`, Exit 5.
7. `last_run` ohne `end` (Zeitplaner wurde vor oder nach dem Start des Kindes, aber vor dem Speichern des Ergebnisses
   beendet): `level=warning`, `step=previous_run_unfinished`. Ergebnis unbekannt (SCH-R4): Der Stand bleibt, wie ihn
   der Vorab-Vermerk (§4.4) geschrieben hat; die Anmeldesperre steht, Folge und Halt bleiben unverändert (kein
   `halt_due` auf einem unbekannten Ergebnis). Der Lauf wird nicht wiederholt.
8. `step=scheduler_start` mit `version`, `commit`; dann Schleife (§4.3).

Signal vor Schritt 8: Exit 0 ohne Lauf, Zeile `step=scheduler_stop`, `comparison=sigterm` bzw. `sigint`.

### 4.3 Planung (`schedule_plan.py`, reine Funktionen)

Zeiten sind `datetime` in UTC, Sekunden genau (der Stand speichert ohne Bruchteile).

- `reference(last_run) = max(last_run.slot, last_run.end or last_run.start)` (SCH-R3): Der nächste Lauf gehört immer
  zu einem Termin `> reference`; damit läuft kein Termin zweimal, auch wenn die Uhr während eines Laufs zurückspringt
  (`end < slot`).
- `first_due(state, schedule, now) -> (due, slot, reason)`:
  - kein `last_run` → `(now, now, "first_start")`;
  - sonst `s = schedule.next_after(reference(last_run))`; `s ≤ now` → `(now, now, "catch_up")`, sonst
    `(s, s, "slot")`;
  - danach `apply_backoff`.
- `next_due(state, schedule, now) -> (due, slot, reason, skipped)`: `s = schedule.next_after(max(reference(last_run),
  now))`, `reason = "slot"`, `skipped = schedule.count_between(last_run.slot, max(reference(last_run), now))`
  (Termine nach dem eigenen bis jetzt); danach `apply_backoff`.
- `apply_backoff(state, schedule, due, slot, reason)`: Ist `state.login_not_before` gesetzt und `due <
  login_not_before`, dann `s = schedule.next_after(max(login_not_before − 1 s, reference))`, `due = slot = s`,
  `reason = "login_backoff"`; `skipped` erhöht sich um die Termine in `[due_alt, s)`.
- Invariante (Test): Jeder geplante `slot` ist größer als der `slot` des vorigen Laufs.
- Warten: Schleife `stop.wait(min(60, (due − clock()).total_seconds()))`; danach Wanduhr neu lesen. Läuft `clock() ≥
  due`, startet der Lauf. Sprünge der Wanduhr nach vorn ergeben genau einen Lauf, nach hinten ein späteres Warten.
- Zeilen: `step=run_planned`, `at=<due>`, `comparison=<reason>`; bei `skipped > 0` vorher `step=slots_skipped`,
  `count=<n>`, `comparison=run_active` bzw. `login_backoff`.

### 4.4 Kindprozess

- Laufsperre (SCH-R7): Ist der Termin fällig, nimmt der Dienst zuerst die Laufsperre R (§4.6; wartet hinter einem
  Handlauf mit `run_lock_wait`, ein Signal beendet das Warten mit Exit 0). Nach dem Erhalt liest er die Uhr neu; R
  hält er bis nach dem Speichern des Ergebnisses. Endet `reserve` mit `blocked` oder `halted`, gibt er R sofort frei.
- Prüfung und Vorab-Vermerk (SCH-R2, SCH-R4, SCH-R6) sind ein einziger Schritt unter der Standsperre (§4.6), Lesen,
  Prüfen, Ändern, Schreiben, unmittelbar vor jedem automatischen Kindstart (auch beim Nachholen und beim ersten Start):
  `reserve(state, now, slot) -> reserved | halted | blocked(until)`:
  - `halted` gesetzt (ein Handlauf kann ihn gesetzt haben) → Halt wie §4.2 (6) ohne Lauf;
  - `login_not_before > now` (ein Handlauf kann die Sperre gesetzt haben, nachdem der Dienst diesen Termin geplant
    hat) → nichts schreiben, kein Kind; `apply_backoff` auf dem neu geladenen Stand plant neu (`slots_skipped`,
    `comparison=login_backoff`, `run_planned` mit dem ersten Termin nach der Sperre);
  - sonst `run_id = new_run_id()` und `pre_run(state, start=now, slot)`, gespeichert, bevor die Standsperre frei wird:
    - `seq = next_seq`, `next_seq + 1`; `last_run = {seq, start: now, slot, end: null, exit_code: null, outcome: null}`;
    - `login_not_before = max(login_not_before, now + 12 h)`;
    - `streak` und `halted` unverändert (ein unbekanntes Ergebnis zählt nie).
  Scheitert das Speichern: `level=error`, `error=storage_write_error`, `step=scheduler_state`, kein Kind, Exit 1.
- `subprocess.Popen(["upb-sync-start"], env={**os.environ, "SYNC_RUN_ID": run_id}, stdin=DEVNULL, close_fds=True)`;
  stdout und stderr erbt das Kind (Docker-Log; das Kind spiegelt seine Zeilen selbst in die Konsolendatei). Keine
  Argumente, keine Shell. Die Sperrdeskriptoren haben `O_CLOEXEC` und `close_fds` schließt alle anderen.
- Zeile `step=sync_run_start` mit `run=<run_id>` (eigene `Log.only_stderr(…, run=run_id)` je Lauf).
- Warten: `proc.wait(timeout=1)` in einer Schleife; ist `stop` gesetzt und noch nicht weitergegeben,
  `proc.send_signal(<erstes Signal>)` genau einmal, dann weiter warten (ohne Zeitgrenze; Docker beendet nach der
  Stop-Frist hart).
- Ende: `outcome = classify(returncode, forwarded)` (§5.1), `end = now`; unter der Standsperre den Stand neu laden
  und `apply_result(state, seq, …)` (§5.1) anwenden; speichern, danach Laufsperre freigeben (Fehler → wie oben,
  Exit 1; der Vorab-Vermerk bleibt dann stehen, Ergebnis unbekannt); Zeile `step=sync_run_end`, `run=<run_id>`,
  `metric=exit_code`, `value=<returncode>`, `comparison=<outcome>`, `duration_ms`. Negativer `returncode` (Signal)
  wird als `128 + Signal` geloggt.
- Danach: `stop` gesetzt → `scheduler_stop`, Exit 0; Halt → `scheduler_halted`-Zeile, Exit 5; sonst `next_due`.

### 4.5 Signale

- SIGTERM/SIGINT beim Warten: Schleife endet sofort (`stop.wait`), Exit 0.
- Während eines Laufs: einmal weitergeben (gleiches Signal), Kind endet nach D72 mit 143 bzw. 130; Ergebnis `aborted`;
  Folge bleibt wie vor dem Lauf, die Anmeldesperre aus dem Vorab-Vermerk bleibt (§5.1); `end` wird vermerkt, also kein
  Nachholen nach D192 (5).
- Jedes weitere Signal setzt nur erneut `stop` (keine zweite Weitergabe).
- `init: true` bleibt; `tini` gibt Signale an den Zeitplaner weiter.

### 4.6 Zeitplanerstand `state/sync-scheduler.json`

- Sperren (alle `flock` mit `O_CLOEXEC`, Namen in `storage/lock.py`):
  - Dienstsperre `.sync-scheduler.lock` (D): hält der Dienst für seine ganze Laufzeit (ein Zeitplaner je Ablage);
    `--resume` prüft sie mit 10 s.
  - Laufsperre `.sync-run.lock` (R, SCH-R7): hält jeder Elternprozess eines Laufs, Dienst wie Handlauf (`--once`,
    `--force`, mit Argumenten), von unmittelbar vor `reserve` (§4.4) bzw. der Prüfung des Handlaufs (§5.4) bis nach dem
    Speichern des Ergebnisses, also auch während das Kind läuft. Warten ohne Zeitgrenze, Takt 1 s, einmal
    `level=info`, `step=run_lock_wait`; `on_wait` prüft `stop` (Signal beendet das Warten: Dienst Exit 0, Handlauf
    130 bzw. 143, ohne Reservierung und ohne Änderung des Stands). `--force` übergeht R nie. `--help` und
    `--source uni-web` ohne Anmeldung nehmen R nicht. `--resume` nimmt R nach D mit 10 s Wartezeit (SCH-R9), damit kein
    Stand gelöscht wird, solange ein Handlauf eine Nummer reserviert hat.
  - Standsperre `.sync-scheduler-state.lock` (S): jede Änderung des Stands ist Lesen, Ändern, Schreiben unter S
    (`wait_time=10`, sonst `scheduler_busy`, Exit 4); nie während eines Kindes gehalten.
  - Ablagesperre `.storage.lock` (A): nur im Kind (`upb-sync`), wie bisher.
  - Reihenfolge D → R → S → A. Kein Zyklus: Jeder Prozess nimmt Sperren nur in dieser Reihenfolge und gibt S frei,
    bevor er ein Kind startet; das Kind nimmt nur A und wartet nie auf D, R oder S; Kodier- und Kalenderdienst nehmen
    keine der drei neuen Sperren (ihre eigene Dienstsperre und A wie bisher); `--resume` nimmt D, dann R, dann S; ein Handlauf
    nimmt nie D, wartet also nie auf `--resume`, während er R hält. Es gibt also
    keinen Prozess, der eine spätere Sperre hält und auf eine frühere wartet.
  - Kill eines Elternprozesses gibt seine Sperren mit dem Prozess frei (`flock` je Dateibeschreibung); ein Lauf ohne
    gespeichertes Ergebnis ist unbekannt (§5.1).
- In `storage/state.py` neben den anderen Dienstständen: `SCHEDULER_FILE`, `SCHEDULER_VERSION = 1`,
  `check_scheduler_state`, `load_scheduler_state(root) -> dict | None | Invalid`, `save_scheduler_state(storage,
  payload)` über `Storage.write_json` (atomar, Registerprüfung).
- Allowlist (jedes andere Feld oder jeder andere Wert → ungültig):
  - `version`: 1;
  - `next_seq`: ganze Zahl ≥ 1; `applied_seq`: ganze Zahl ≥ 0 und < `next_seq` (SCH-R7);
  - `last_run`: `null` oder `{seq, start, slot, end, exit_code, outcome}` mit `seq` ganze Zahl ≥ 1, `start` und `slot` Zeit, `end` Zeit oder
    `null`, `exit_code` ganze Zahl −64…255 oder `null`, `outcome` aus `ok`, `error`, `login_refused`,
    `run_not_startable`, `run_crashed`, `aborted` oder `null`; `end`, `exit_code` und `outcome` sind gemeinsam `null`
    oder gemeinsam gesetzt;
  - `login_not_before`: Zeit oder `null`;
  - `streak`: `null` oder `{outcome, first, last, runs}` mit `outcome` kritisch, `first ≤ last`, `runs ≥ 1`;
  - `halted`: `null` oder `{outcome, since}` mit `outcome` kritisch.
- Zeiten im Format `_TIME` ohne Bruchteile. Fehlende Datei = kein Stand. Nicht lesbar oder ungültig =
  `scheduler_state_invalid` (§4.2).
- Kein Wert aus der Umgebung, keine Pfade, keine IDs außer Zeiten, Codes und Zahlen.

### 4.7 Ausgaben

- Neue `step`-Werte: `check_schedule`, `scheduler_start`, `run_planned`, `slots_skipped`, `sync_run_start`,
  `sync_run_end`, `previous_run_unfinished`, `scheduler_resumed`, `scheduler_stop`, `scheduler_state`,
  `manual_run_start`, `manual_run_end`, `manual_forced`, `run_lock_wait`, `result_stale`.
- Neues Feld `at` in `output/log.py` `CHECKER`: Zeichenkette nach `[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z`;
  Reihenfolge in `ORDER` nach `count`. spec §7.3 Positivliste ergänzen.
- Neue Codes in `ErrorCode`, Gruppe „Lauf und Aufruf“ in spec §7.3 (Zahl der Codes anpassen):
  `login_refused`, `login_blocked`, `scheduler_halted`, `scheduler_busy`, `scheduler_state_invalid`; dazu
  `scripts/dev/english_contracts.toml` (Test `test_repository_table_names_every_code_and_field`).
- Kein eigenes Dienstlog; der Lauf schreibt wie bisher `logs/<zeitstempel>.log` mit `run=<run_id>`.

### 4.8 Zugangsdaten

- Der Zeitplaner importiert den Lader `secret.credentials` nicht und sendet keine Requests (Architekturtest).
- `IMT_USER`/`IMT_PASS` bleiben in `os.environ` des Zeitplaners; das Kind erhält eine Kopie der Umgebung. Einziger
  `subprocess`-Aufruf und einziges `execvp` mit Umgebung im Modul ist der Start von `upb-sync-start`
  (Architekturtest über `ast`).
- Speicherinhalt des Prozesses ist nicht prüfbar; akzeptiert nach D114 (D191 (6)). Prüfbar und Pflicht: Argumente
  (`/proc/<pid>/cmdline`) von Zeitplaner und Kind, alle Ausgaben, `state/`, `logs/` ohne Wert (§7 SCH11).

## 5. Fehlerklassen und Halt (D193, D194)

### 5.1 Klassen, Folge, Sperre, Halt (`schedule_plan.py`)

- `classify(returncode, forwarded) -> outcome`:
  - `forwarded` → `aborted`;
  - 0, 2 → `ok`; 1 → `error` (auch ein übersprungenes Element nach D234 und jeder unvollständige Bereich);
    3 → `login_refused`; 4 → `run_not_startable`; 130, 143 → `aborted`;
  - jeder andere Wert (negativ = durch Signal beendet, etwa OOM-Kill; 5–129, 131–142, 144–255) → `run_crashed`.
- `HOLD = {login_refused: 72 h, run_not_startable: 24 h, run_crashed: 24 h}`; `LOGIN_BACKOFF = 12 h`.
- `after_run(state, seq, outcome, start, slot, end, *, manual=False) -> state` (auf dem neu geladenen Stand):
  - `last_run = {seq, start, slot, end, exit_code, outcome}` mit der `seq` dieses Laufs aus `reserve` (nicht bei
    `manual`; ein Handlauf lässt `last_run` unverändert) (SCH-R8);
  - Sperre: `ok`, `error`, `run_not_startable` → `login_not_before = null` (der Lauf hat sich nicht abweisen lassen
    bzw. keinen Request gesendet); `login_refused` → `max(state.login_not_before, start + 12 h)`; `aborted`,
    `run_crashed` → `max(state.login_not_before, start + 12 h)` (könnte abgewiesen worden sein);
  - Folge: `aborted` → unverändert; `ok`, `error` → `null`; kritisch: gleiche Klasse wie `state.streak.outcome` →
    `runs + 1`, `last = start`; sonst neue Folge `{outcome, first: start, last: start, runs: 1}`;
  - `manual` und `run_not_startable`: Sperre wie oben, Folge unverändert (meist ein Aufruffehler, §5.4);
  - `halted = state.halted or halt_due(state)`.
- `halt_due(state)`: `streak.runs ≥ 2` und `streak.last − streak.first ≥ HOLD[streak.outcome]` → `{outcome, since:
  now}`, sonst `null`. Nur nach einem bestätigten Ergebnis ausgewertet, nie auf einem Vorab-Vermerk (SCH-R4).
- `reserve(state, now, slot)`: §4.4, reine Funktion; prüft `halted` und `login_not_before` und liefert bei `reserved`
  den Stand nach `pre_run` mit `seq = next_seq` und `next_seq + 1`. Der Aufrufer hält die Laufsperre und, von Laden bis
  Speichern, die Standsperre (SCH-R6, SCH-R7). Ein Handlauf reserviert ebenso eine Nummer (ohne `last_run`).
- `apply_result(state, seq, outcome, start, slot, end, *, manual)` (zweite Linie, SCH-R7, SCH-R9): `seq ≤ applied_seq`
  oder `seq ≥ next_seq` (die Nummer stammt aus einem gelöschten oder neu angelegten Stand) → Stand unverändert, Zeile
  `level=warning`, `step=result_stale`; fehlt die Datei, wird nichts angelegt; sonst `after_run(…, seq, …)` und
  `applied_seq = seq`. Ergebnis ist für jedes `outcome` (`ok`, `error`, `login_refused`, `run_not_startable`,
  `run_crashed`, `aborted`), automatisch wie von Hand, ein vollständiger Stand, den `check_scheduler_state` annimmt;
  `save_scheduler_state` prüft vor dem Schreiben (SCH-R8). Neuer Stand ohne Datei: `{version: 1, next_seq: 1,
  applied_seq: 0, last_run: null, login_not_before: null, streak: null, halted: null}`. Mit der
  Laufsperre kommt das nicht vor; der Test erzwingt es über die reine Funktion.
- `pre_run(state, start, slot)`: §4.4; ändert nur `last_run` und `login_not_before`.
- Ergebnis „unbekannt“ (SCH-R4): ein `last_run` mit `end = null`. Es hält die Sperre aus dem Vorab-Vermerk, zählt nie
  zu einer Folge, beendet keine und löst keinen Halt aus. Eigenschaften (Test, über zufällige Folgen aus bestätigten
  und unbekannten Ergebnissen mit falscher Uhr): (1) Ein Halt setzt mindestens zwei bestätigte Läufe derselben
  kritischen Klasse voraus; (2) Folge und Halt sind gleich denen derselben Folge ohne die unbekannten Läufe; (3) die
  Sperre ist nie kürzer als ohne Kill. Rest: Wird jeder abgewiesene Lauf genau zwischen Ende des Kindes und Speichern
  unterbrochen, kommt es nie zum Halt; die Sperre begrenzt die Versuche ohne `--force` dennoch auf höchstens 3 in 24 h.
- `HOLD[login_refused]` = 72 h: Variante (b) „nach 72 h anhalten“, entschieden vom Nutzer 2026-11-07 („Deine Vorschläge passen so.“, D193,
  SCH-R1); Variante (a) (nie anhalten, `login_refused_again`) entfällt.
- Reine Funktionen; die Tests rechnen Folgen über Tage mit einer falschen Uhr durch (§7 SCH5–SCH7).

### 5.2 Abgewiesene Anmeldung im Sync

- `ErrorCode.LOGIN_REFUSED = "login_refused"`: Die Quelle hat die Anmeldung beantwortet und abgewiesen; die Ursache
  bleibt offen. Befund (Moodle 4.5): Falsches Passwort, unbekannter Nutzer, gesperrtes Konto, ungültiges `logintoken`
  (`lib/moodlelib.php` Z. 3851–3865), Captcha und ein gescheiterter LDAP-Bind (`auth/ldap/auth.php` Z. 214–237)
  ergeben alle `invalidlogin` und dieselbe Umleitung (`login/index.php` Z. 286–295, 375–385). Ein Code „Zugangsdaten
  falsch“ entfällt deshalb (Codex-Review Runde 1, SCH-R1).
- PANDA (`sources/panda/session.py`, `_loginredirect`): Ist die Antwort auf P2 eine Umleitung (301, 302, 303, 307,
  308) und ergibt `Location`, aufgelöst gegen die Antwort-URL, Host `panda.uni-paderborn.de`, Pfad `/login/index.php`
  und keinen Parameter `testsession`, dann `self.abort(ErrorCode.LOGIN_REFUSED)`, ohne der Umleitung zu folgen (kein
  weiterer Request, Location nie geloggt). Eine Antwort 200 auf P2 bleibt bei `_login_page` (Ablauf-Hinweis →
  `password_expired`, sonst `login_failed`). Jede andere Antwort unverändert.
- PAUL (`sources/paul_login.py`, A3): Status 200 und die Antwort besteht dieselbe Formularprüfung wie A2 (`_form`:
  Formular mit `__RequestVerificationToken`, `Username`, `Password`, `ReturnUrl` an `/IdentityServer/Account/Login`)
  → `context.abort(LOGIN_REFUSED)` und `PaulLoginError(LOGIN_REFUSED)`; Status 200 mit einer anderen Seite →
  `login_failed`; alles andere unverändert (`login_failed` bzw. `paul_login_chain`). Den neuen Token registriert
  `_form` wie bei A2.
- `password_expired` bleibt (D35) und endet ebenfalls mit Exit 3.
- `run.py`: `EXIT_REFUSED = 3`; `exit_code(areas, *, error=False, refused=False)`: `refused` → 3 vor 1 und 2.
  `cli.py`: `refused = context.aborted in (LOGIN_REFUSED, PASSWORD_EXPIRED)`; `EPILOG` nennt 3. Exit 4 und
  Signalcodes entstehen vorher bzw. außerhalb und gehen vor. `state.record_run` vermerkt 3.
- `output/pilot_report.py` Z. 216: 3 in die erlaubten Codes; `live_check.py` gibt den Code ohnehin weiter.
- `request-policy.md` §3.5 N-18: „nach einem Fehlschlag Abbruch mit `login_failed`, Exit 1“ → „… mit
  `login_refused` (Exit 3), wenn die Quelle die Anmeldung beantwortet und abgewiesen hat, sonst `login_failed`
  (Exit 1)“; §3.3 (D35) Exit 3 ergänzen. Keine Regel ändert sich, nur der gemeldete Code.

### 5.3 Fortsetzen (`--resume`)

- Wächter und Konsole wie §4.1; Verzeichnisse wie §4.2 (3).
- Sperren in der Reihenfolge D → R → S (§4.6, SCH-R9): Dienstsperre mit 10 s Wartezeit → belegt: `scheduler_busy`,
  Exit 4 (läuft der Dienst, ist er nicht angehalten); Laufsperre mit 10 s → belegt: `scheduler_busy`,
  `comparison=run_active`, Exit 4 (ein Handlauf läuft; erneut versuchen, wenn er endet); danach unter der Standsperre
  die Datei `state/sync-scheduler.json` entfernen (fehlt sie, ist das kein Fehler); Zeile `step=scheduler_resumed`,
  Exit 0; alle drei Sperren erst danach frei. Ein Handlauf, der danach R erhält, legt einen neuen Stand an.
- Der nächste Start des Dienstes (Docker-Neustart im Halt nach höchstens 1 min, oder `docker compose up -d`) hat keinen
  Stand und startet sofort einen Lauf (§4.3).

### 5.4 Handlauf (D191 (7), SCH-R5)

- Aufrufe nach §4.1 mit `--once` oder Argumenten, die eine Anmeldung zulassen. Kein Zeitplaner, keine Dienstsperre
  (der Dienst darf laufen); Wächter, Konsole, Verzeichnisse und `SYNC_SCHEDULE` wie §4.2 (1)–(4).
- Laufsperre R nehmen (§4.6; wartet hinter einem Dienst- oder anderen Handlauf, `run_lock_wait`), dann unter der
  Standsperre: Stand laden (ungültig → Exit 4 `scheduler_state_invalid`). Ohne `--force`:
  - `halted` gesetzt → `level=error`, `error=scheduler_halted`, `comparison=<klasse>`, `at=<seit>`, Exit 5;
  - `login_not_before > now` → `level=error`, `error=login_blocked`, `at=<login_not_before>`, Exit 4;
  jeweils ohne Kind und ohne Request. Mit `--force`: Zeile `level=warning`, `step=manual_forced`, `comparison=halted`
  bzw. `login_blocked`, dann weiter. Sonst `login_not_before = max(…, now + 12 h)` vorab speichern (kein `last_run`).
- Kind `upb-sync-start` mit den Argumenten wie §4.4 (Umgebung, `SYNC_RUN_ID`, Signale einmal weitergeben); Zeilen
  `step=manual_run_start` und `step=manual_run_end` (Exit-Code, Klasse, Dauer) mit der Lauf-ID.
- Ende: unter der Standsperre neu laden, `apply_result(state, seq, outcome, start, None, end, manual=True)`,
  speichern, dann R freigeben; der
  Handlauf endet mit dem Code des Kindes (nicht 5, auch wenn sein Ergebnis einen Halt auslöst; der Dienst hält dann
  vor seinem nächsten Lauf an, §4.4). `--force` hebt einen Halt nie auf.
- Kill des Handlaufs vor dem Speichern: Ergebnis unbekannt wie §5.1, die Sperre bleibt (der Dienst wartet bis zu
  12 h).
- Nicht erfasst: `upb-sync-live-check` (eigener Einstieg, nur mit Liveauftrag des Nutzers, eine Anmeldung) und ein
  direkter Aufruf mit `--entrypoint upb-sync-start`; README nennt beides. Die Schranke „höchstens 7 Abweisungen bis
  zum Halt, höchstens 3 je 24 h“ gilt für Dienst und Handläufe über `upb-sync-scheduler`, und nur für Läufe ohne
  `--force`, ohne Zurücksetzen des Stands (`--resume`, Löschen der Datei) und mit bestätigten Ergebnissen
  (SCH-R5, Runde 3). `--force` ist eine bewusste Ausnahme des Operators; jeder solche Lauf kann einen zusätzlichen
  Fehlversuch verursachen. Prüfung und Vorab-Sperre des Handlaufs sind wie in §4.4 ein Schritt unter der
  Standsperre.

## 6. Compose, Vorlage, README, Doku

- `services/sync/compose.yaml`: Kopfkommentar („Sync dauerhaft mit Zeitplan `SYNC_SCHEDULE` …“), `restart:
  unless-stopped`, `entrypoint: [upb-sync-scheduler]`, `SYNC_SCHEDULE` im `environment`; sonst unverändert (`init`,
  `read_only`, `cap_drop`, `user`, `tmpfs`, Volumes, Config). `compose.yaml` im Root: Kopfkommentar.
- `services/util/compose.yaml`: `SYNC_SCHEDULE` an `validate-env` mit gleichem Ausdruck.
- `template.env`: §3.2.
- Hilfetext: `upb-sync --help` (auch über `docker compose run --rm sync --help`) erhält im `EPILOG` einen festen
  Abschnitt zu `upb-sync-scheduler` mit `--once`, `--force` und `--resume`; zu `--force` wörtlich sinngemäß: „runs
  despite an active login block or a halt; a deliberate operator exception that can cause additional failed logins at
  PANDA or PAUL and is not covered by the attempt limit“.
- README: Betrieb (Dauerbetrieb, Zeitplan mit Beispielen, Sommerzeit, Nachholen, Handlauf `--once` und mit
  Argumenten, `--force` als bewusste Ausnahme mit möglichen zusätzlichen Fehlversuchen, Schranke nur ohne `--force`
  und ohne `--resume`, alter Aufruf `docker compose run --rm sync` ohne Argumente startet einen zweiten Zeitplaner und endet mit
  `scheduler_busy`), Abschnitt „Sync angehalten“ (Ursachen je Klasse, `Restarting (5)`, Zeile, Fortsetzen mit
  `docker compose run --rm sync --resume`), Exit-Codes (3; Codes des Zeitplaners), Live-Check unverändert, Löschen
  weiter nicht umgesetzt (D195).
- `docs/spec.md`: Status „umgesetzt“ am Nachtrag; §7.3 nach §4.7; die Sätze „bis zur Umsetzung … One-shot“ in §6
  entfernen.
- `docs/request-policy.md`: §5.2.

## 7. Tests (Pflicht → Test, Test zuerst)

Kill-Modell wie `tests/helpers/kills.py` (user-decisions): jede Speicherung des Zeitplanerstands und der Start des
Kindes sind Kill-Punkte. Secret-Prüfung mit `helpers.secret_scan` (roh, Base64, Hex, URL-kodiert). Uhr, Warten und
Kindstart sind im Zeitplaner injizierbar (`clock`, `wait`, `spawn`); Prozesstests verwenden ein Ersatz-
`upb-sync-start` auf `PATH`, das Argumente, Umgebung, offene Deskriptoren (`/proc/self/fd`) und Signale in eine Datei
unter `tmp_path` schreibt und nach Vorgabe endet oder auf ein Signal wartet.

| # | Pflicht | Ort | Nachweis |
|---|---|---|---|
| SCH1 | Grammatik | `packages/core/tests/test_schedule.py` | gültig: `0 3 * * 0`, `30 5 * * *`, `0 3 * * 7`, `0 0 1,15 * *`, `0 8-18/2 * * 1-5`, `00 03 * * 0`, `*/60 * * * *`, `0 0 29 2 *`, Tabs und mehrfache Leerzeichen, führende/folgende Leerzeichen; ungültig mit Regeltext und ohne Wert in der Ausnahme: 4 und 6 Felder, `""`, `* * * * *`, `*/15 * * * *`, `0,30 * * * *`, `60 * * * *`, `0 24 * * *`, `0 0 0 * *`, `0 0 32 * *`, `0 0 * 13 *`, `0 0 * * 8`, `5-1 * * * *`, `0 */0 * * *`, `0 5/2 * * *`, `0 3 * * SUN`, `@weekly`, `0 3 ? * *`, `0 3 L * *`, `0 3 * * 1#2`, `٣ 3 * * *` (nicht ASCII), `0 3 * * 0,`, `0 3 * * ,0`, `-1 3 * * *`, 121 Zeichen; nie zutreffend: `0 0 30 2 *`, `0 0 31 4,6,9,11 *`, `0 0 30 2 */1` (Wochentag beginnt mit `*` → UND) |
| SCH2 | Nächster Termin | `test_schedule.py` | ab 2026-11-06T10:00Z: Standard → 2026-11-07T02:00Z; `0 3 * * 0` → 2026-11-08T02:00Z; `30 5 * * *` → 2026-11-07T04:30Z; genau auf einem Termin → der nächste (streng später); `0 0 31 * *` → 2026-12-30T23:00Z; `0 0 29 2 *` → 2028-02-28T23:00Z; `0 0 10 * 5` (Tag 10 oder Freitag, beide eingeschränkt → ODER) → 2026-11-09T23:00Z (Dienstag, 10.11.); `0 0 10 * */5` (Wochentag beginnt mit `*` → UND, Sonntag oder Freitag) → 2027-01-09T23:00Z (Sonntag, 10.01.); `0 0 1 1 *` über Jahreswechsel; `count_between` über eine Woche stündlich = 168; Laufzeit von `next_after` für den schlechtesten gültigen Fall < 50 ms |
| SCH3 | Sommerzeit Europe/Berlin | `test_schedule.py` | 2026-10-25 (Winterzeit): `0 3 * * 0` → 02:00Z; `30 2 * * *` → nur 00:30Z, nicht 01:30Z, nächster 2026-10-26T01:30Z; `0 * * * *` um die Umstellung: 23:00Z, 00:00Z, 02:00Z (01:00Z = zweites 02:00 entfällt); 2027-03-28 (Sommerzeit): `0 3 * * 0` → 01:00Z; `30 2 * * *` → kein Termin am 28.03., nächster 2027-03-29T00:30Z; `0 * * * *`: 00:00Z (01:00 MEZ), 01:00Z (03:00 MESZ); `0 2 28 3 *` 2027 entfällt, 2028 vorhanden |
| SCH4 | Prüfung und Vorlage | `packages/core/tests/test_env_checks.py`, `services/util/tests/test_validate_env.py`, `tests/test_template_env.py`, `tests/test_compose_contract.py` | `sync_schedule`: fehlt, leer, Standard gültig; Fälle aus SCH1 → Regeltext ohne Wert; `validate-env` OK-/ERROR-Zeile mit Namen, Exit 4; Vorlage `# SYNC_SCHEDULE=0 3 * * 0` = Compose = `DEFAULTS`; Compose: Ausdruck nur bei `sync` und `validate-env`, gleich |
| SCH5 | Planung | `services/sync/tests/test_schedule_plan.py` | falsche Uhr: kein Stand → sofort; Stand mit Ende vor dem letzten Termin → genau ein Lauf sofort, auch nach 3 Wochen Ausfall (ein Lauf, nicht drei); kein Termin seit dem Bezug → nächster Termin; Lauf über zwei Termine → beide entfallen, `skipped = 2`, nächster nach dem Ende; Uhr springt 5 h vor (stündlich) → ein Lauf; Uhr springt 2 h zurück beim Warten → kein Lauf vor dem Termin; SCH-R3: Lauf für den Termin 03:00 (stündlich), Uhr springt während des Laufs auf 02:30 zurück, Ende 02:40 → nächster Termin 04:00, nie 03:00, auch nach Neustart des Zeitplaners mit diesem Stand; Invariante über zufällige Uhrfolgen (Sprünge vor und zurück, Neustarts): jeder `slot` > voriger `slot`; Neustart mit geändertem Ausdruck → Prüfung mit neuem Ausdruck; unvollendeter letzter Lauf (`end = null`) → Bezug `max(slot, start)`, kein Wiederholen vor dem nächsten Termin |
| SCH6 | Abgewiesene Anmeldung | `test_schedule_plan.py` | stündlich, jeder Lauf Exit 3: Läufe bei 0, 12, 24, 36, 48, 60, 72 h, Halt nach dem siebten (Variante (b), entschieden 2026-11-07; Variante (a) entfällt); höchstens drei Läufe in jedem 24-h-Fenster (Eigenschaftstest über die Ausdrücke `0 * * * *`, `17 */2 * * *`, `0 3 * * *`, `0 3 * * 0`, `0 9-17 * * 1-5` und Startzeiten über ein Jahr); täglich: Halt beim vierten (über die Umstellung auf Sommerzeit liegt eine Stunde weniger dazwischen → beim fünften); wöchentlich: Halt beim zweiten; Exit 3, dann 1, dann 3 → Folge neu, Sperre nach dem `error` aufgehoben; Exit 3, dann Signal-Abbruch, dann 3 → Folge bleibt, Sperre bleibt; Exit 3, dann `run_crashed` → Sperre bleibt; Nachholen beim Start innerhalb der Sperre → erster Termin nach ihrem Ende; Zählung `login_backoff`; `run_not_startable` und `run_crashed` halten nach 24 h, `login_refused` erst nach 72 h; `pre_run` ändert nur `last_run` und Sperre |
| SCH7 | Weitere Klassen | `test_schedule_plan.py` | `classify`: Tabelle für −9, −15 (nicht weitergegeben), 0–5, 127, 130, 137, 143, 255, weitergegeben; Exit 4 24 h lang → Halt `run_not_startable`; `run_crashed` ebenso; Wechsel 4 → 3 → neue Folge; Exit 0 oder 2 beendet jede Folge; Überschneidung moodle-coverage (D234): Exit 1 mit `element_skipped` bei jedem Lauf über 30 Tage (stündlich und wöchentlich) → nie Halt, keine Anmeldesperre, Folge bleibt `null` |
| SCH8 | Stand und Neustart | `packages/core/tests/storage/test_scheduler_state.py`, `services/sync/tests/test_scheduler.py`, `services/sync/tests/test_scheduler_kills.py` | Allowlist: jedes fehlende, zusätzliche oder falsch typisierte Feld, `first > last`, `runs = 0`, `outcome` unkritisch im Halt, `slot` fehlt → ungültig; ungültig → Exit 4 `scheduler_state_invalid` ohne Kind; Halt → Exit 5 ohne Kind und ohne Request, gleiche Zeile bei jedem Start; Kill an jedem Speichern und zwischen Speichern und Kindstart → Folgestart: je Termin höchstens ein Lauf, kein Kind ohne vorher gespeicherten Vorab-Vermerk; SCH-R2: (a) Kind endet mit 3, Kill des Zeitplaners direkt nach dem Ende des Kindes, (b) Kill unmittelbar vor dem Speichern des Ergebnisses → beim Neustart Sperre bis Start + 12 h, kein Lauf davor, Folge unverändert (Ergebnis unbekannt); (c) Kill nach dem Speichern → Sperre und Folge um den Lauf verlängert; Wiederholung von (a) bei jedem Lauf über 4 Tage stündlich → höchstens drei Läufe je 24 h, kein Halt (dokumentierter Rest); SCH-R4: (d) zwei Kills vor dem Kindstart im Abstand von 72 h, ohne jeden Login (Ersatz-Kind nie gestartet) → kein Halt, keine Folge, `previous_run_unfinished` je Neustart; (e) ein unbekannter Lauf, dann eine echte Abweisung ≥ 72 h später → Folge `runs = 1`, kein Halt; (f) Abweisung, unbekannt, Abweisung ≥ 72 h nach der ersten → Halt (zwei bestätigte, Unbekanntes beendet die Folge nicht); Eigenschaftstest §5.1 (1)–(3) über zufällige Folgen; Kill nach Exit 0 vor dem Speichern → Sperre 12 h (Preis, dokumentiert), nächster Lauf mit 0 hebt sie auf; Speichern scheitert (injiziert) → kein Kind bzw. Vorab-Vermerk bleibt, Exit 1; `--resume` entfernt die Datei, nächster Start sofort ein Lauf; `--resume` bei laufendem Zeitplaner → Exit 4 `scheduler_busy`; SCH-R8: für jedes `outcome` (`ok`, `error`, `login_refused`, `run_not_startable`, `run_crashed`, `aborted` nach weitergegebenem Signal) und für Dienst- wie Handlauf ergibt `apply_result` nach `reserve` einen Stand, den `check_scheduler_state` annimmt (`applied_seq` = Nummer des Laufs, `applied_seq < next_seq`; beim Dienstlauf `last_run.seq` = Nummer des Laufs, beim Handlauf `last_run` byte-gleich dem Stand vor dem Handlauf, nach §5.1), ebenso der Stand nach `pre_run` (unbekannt) und nach `result_stale`; Eigenschaftstest über zufällige Folgen aus Reservierung, Ergebnis, Kill und `--resume`, jeder geschriebene Stand gültig; ein ungültiger Stand wird nie geschrieben (`save_scheduler_state` lehnt ab, Exit 1) |
| SCH9 | Signale | `services/sync/tests/test_scheduler_process.py` | als Unterprozess: SIGTERM beim Warten → Exit 0 binnen 2 s, kein Kind, `scheduler_stop`; SIGTERM während des Kindes → Kind erhält genau ein SIGTERM, Zeitplaner vermerkt `aborted` mit 143 und endet mit 0; SIGINT entsprechend mit 130; zweites Signal → keine zweite Weitergabe; Signal vor der Sperre → Exit 0 ohne Stand; echtes `upb-sync` als Kind (Treiber wie `helpers/signal_sync.py`) → `run_aborted` im Lauflog, kein Eintrag in `runs`, Endstand wie ohne Zeitplaner |
| SCH10 | Kindprozess | `test_scheduler_process.py` | Argumente genau `["upb-sync-start"]`; Umgebung = Umgebung des Zeitplaners plus frische `SYNC_RUN_ID` (16 Hex, je Lauf neu); `stdin` leer; offene Deskriptoren nur 0–2 (keine Sperre geerbt); gleiche `run` in `sync_run_start`, `sync_run_end` und im Lauflog des echten Kindes; Exit-Code des Kindes in `sync_run_end`; Kind vom OOM-Typ (`os.kill(os.getpid(), SIGKILL)`) → `run_crashed`, `value=137` |
| SCH11 | Keine Werte nach außen | `tests/test_env_values_never_written.py`, `services/sync/tests/test_scheduler_process.py`, `tests/test_architecture.py` | synthetische `IMT_USER`/`IMT_PASS` (Marker, mit `$`, `"`, `\`, Leerzeichen): in stdout, stderr, `logs/` (rekursiv, Konsolendatei), `state/` (auch `sync-scheduler.json`) und `/proc/<pid>/cmdline` von Zeitplaner und Kind keine Variante; das Kind erhält beide Werte unverändert; eine Zeile, die einen Wert enthielte (injiziert), wird als `secret_filtered` ersetzt; Architekturtest: `upb_sync.scheduler` und `schedule_plan` importieren weder `secret.credentials` noch `net`, einziger Prozessstart ist `upb-sync-start`; Konsolenregel (D176, D211): jede Zeile des Zeitplaners in `logs/sync/console-<datum>.log` gleich seiner stderr-Zeile; Ausnahme im Zeitplaner (injiziert, Secret im Ausnahmetext) → nur `internal_error` mit `location` aus `KNOWN_LOCATIONS` ∪ {`upb_sync:exception`, `other:exception`} |
| SCH12 | Abweisung im Sync | `services/sync/tests/sources/panda/test_session.py`, `services/sync/tests/sources/test_paul_login.py`, `services/sync/tests/test_cli.py`, `packages/core/tests/output/test_pilot_report.py`, `services/sync/tests/test_live_check.py` | PANDA: P2 → 303 auf `/login/index.php?loginredirect=1` → `login_refused`, genau 2 Requests (kein Folgeabruf), PAUL ohne A1–A3, Uni-Web läuft, Exit 3, `runs[-1].exit_code == 3`; dieselbe Antwort im Mock für die Ursachen falsches Passwort, ungültiges `logintoken` und gescheiterter LDAP-Bind (der Mock prüft das Token und simuliert ein ausgefallenes Backend) → jeweils `login_refused`, nie ein Code, der falsche Zugangsdaten behauptet; P2 → `testsession` wie bisher; P2 → Umleitung auf fremden Pfad oder Host, Netzfehler bei P1 oder P2, Status 500 oder 503 → `login_failed`, Exit 1; P2 → 200 mit unbekannter Seite (Wartungsseite, leere Seite, Seite ohne `form#login`) → `login_failed`, Exit 1; 200 mit Ablauf-Hinweis → `password_expired`, Exit 3; PAUL allein: A3 200 mit dem Anmeldeformular → `login_refused`, Exit 3, neuer Token im Register; A3 200 mit unbekannter Seite (Fehlerseite, Formular mit anderen Feldern oder anderem Ziel) → `login_failed`, Exit 1; A3 Timeout, A3 302 mit falschem Ziel → `login_failed`, Exit 1; SIGTERM nach einer Abweisung → 143; F-Bericht akzeptiert `run_end` mit 3; Live-Check gibt 3 weiter; Kalender KH0 löscht nach einem Lauf mit 3 nichts |
| SCH13 | Compose | `tests/test_compose_contract.py` | `sync`: `restart: unless-stopped`, `entrypoint: [upb-sync-scheduler]`, `init: true`, sonst wie bisher (Rechte, Volumes, Environment, kein `env_file`); `SYNC_SCHEDULE` nur `sync` und `validate-env`; Kodier- und Kalenderdienst unverändert |
| SCH14 | Aufruf | `services/sync/tests/test_scheduler_process.py` | `--once` → Ersatz-`upb-sync-start` ohne Argumente, Exit-Code durchgereicht; `--force --source panda` → Argumente ohne `--force` durchgereicht; `--help` und `--source uni-web` per `execvp` ohne Standsperre und ohne Stand; `--once --source panda`, `--resume x`, `--force --force` → Exit 4 `invalid_call`; ungültiges `SYNC_SCHEDULE` → Exit 4 `invalid_call` vor jeder Sperre |
| SCH15 | Sperren | `test_scheduler.py` | zweiter Zeitplaner → `scheduler_busy` nach der Wartezeit (injiziert kurz), Exit 4; Handlauf (`--once`) neben laufendem Zeitplaner startet (keine Dienstsperre), wartet auf die Ablagesperre wie heute; Standsperre: Dienst und Handlauf ändern den Stand gleichzeitig (injizierte Verzögerung zwischen Laden und Schreiben) → keine Änderung geht verloren (Ergebnis des Handlaufs und des Dienstlaufs beide in Folge und Sperre); Laufsperre (SCH-R7): Reihenfolge der Sperren je Einstieg geprüft (Dienst D → R → S, Handlauf R → S, `--resume` D → R → S, Kind nur A), kein Einstieg nimmt eine frühere Sperre, während er eine spätere hält (Test über eine instrumentierte `lock.take`); kein Sperrdeskriptor im Kind (`/proc/self/fd`) |
| SCH16 | Log und Katalog | `packages/core/tests/output/test_log.py`, `tests/test_contract_docs.py`, `tests/test_english_contracts.py` | `at` gültig nur im Format; neue Codes in spec §7.3 und `english_contracts.toml`; alle neuen Zeilen strikt gültig (`strict=True` im Test) |
| SCH17 | Handlauf über den Stand (SCH-R5) | `services/sync/tests/test_scheduler_manual.py` | Sperre aktiv: `--once` und `--source panda` → Exit 4 `login_blocked` mit `at`, kein Kind, kein Request; mit `--force` → `manual_forced`, Kind startet; Halt: → Exit 5 ohne Kind, mit `--force` → Kind startet, Halt bleibt; Handlauf mit Exit 3 → Sperre bis Start + 12 h und Folge `login_refused` verlängert, `last_run` unverändert, der Dienst plant danach `login_backoff`; Handlauf mit Exit 0 → Sperre aufgehoben, Folge beendet; Handlauf mit Exit 4 → Folge unverändert; Handläufe mit Exit 3 bei jeder Gelegenheit gemischt mit Dienstläufen über 4 Tage → höchstens drei Abweisungen je 24 h ohne `--force`, Halt nach 72 h; ein Handlauf löst den Halt aus → er endet mit seinem Code, der Dienst hält vor seinem nächsten Lauf mit Exit 5; Kill des Handlaufs vor dem Speichern → unbekannt, Sperre bleibt; `--source uni-web` bei aktiver Sperre → läuft ohne Prüfung; SCH-R6: Dienst wartet auf den Termin 03:00, ein Handlauf um 02:59 endet mit Exit 3 und setzt `login_not_before = 14:59` → um 03:00 kein Kind, `slots_skipped` `comparison=login_backoff`, `run_planned` nicht vor 14:59, kein zweiter Login; ebenso, wenn die Sperre zwischen Planung und Reservierung durch einen Handlauf mit Kill (unbekannt) gesetzt wurde; Reservierung atomar (injizierte Verzögerung zwischen Laden und Schreiben, gleichzeitiger Handlauf → genau einer erhält die Reservierung, der andere `login_blocked` bzw. plant neu); `--force` bei aktiver Sperre → Handlauf startet, Dienst plant danach mit der neuen Sperre; Hilfetext enthält den `--force`-Hinweis; SCH-R7 mit echten Prozessen und Ersatz-Kind: (1) Dienstlauf A startet 00:00 und endet `ok`, `--force`-Handlauf B um 00:01 wartet auf R (`run_lock_wait`), läuft nach A und endet mit 3 → Endstand: B gespeichert nach A, Sperre und Folge `login_refused` aus B vorhanden, `first ≤ last`; (2) A endet mit 3, B mit 0 → A vor B gespeichert, Sperre von B aufgehoben, Folge beendet; beide Fälle auch mit vertauschten Rollen (Handlauf zuerst, Dienst wartet); (3) Kill von B während des Wartens auf R → kein Stand geändert, keine Nummer verbraucht, A unberührt; Kill von A mit gehaltenem R → R frei, B läuft, A unbekannt, Sperre bleibt; SIGTERM an den Dienst beim Warten auf R → Exit 0 ohne Reservierung; (4) zweite Linie: `apply_result` mit älterer Nummer (über die reine Funktion erzwungen, beide Reihenfolgen „ältere `ok` nach neuerer Abweisung“ und „ältere Abweisung nach neuerem `ok`“) → verworfen, `result_stale`, Stand gleich dem der neueren, Allowlist erfüllt; SCH-R9: Handlauf mit gehaltener Laufsperre (Ersatz-Kind wartet), Dienst gestoppt, `--resume` parallel → Exit 4 `scheduler_busy` `comparison=run_active` nach 10 s, Datei unverändert; Handlauf endet danach normal → Ergebnis gespeichert, `applied_seq < next_seq`; dasselbe, aber Handlauf wird mit gehaltener Laufsperre gekillt → `--resume` danach erfolgreich, Datei weg, nächster Lauf beginnt mit `next_seq = 1`; zweite Linie: Ergebnis mit `seq ≥ next_seq` gegen einen neu angelegten Stand (über die reine Funktion erzwungen) → `result_stale`, kein `applied_seq ≥ next_seq`; Ergebnis bei fehlender Datei → nichts angelegt; Sperrreihenfolge von `--resume` D → R → S im Instrumententest aus SCH15 |

## 8. Schritte (Test zuerst; je Schritt ein Conventional Commit)

| # | Schritt | Prüfung → erwartet |
|---|---|---|
| 0 | Dieses Doku-Delta (Paket `scheduler-spec`) → unabhängiges Review (Codex, D71) → Freigabe nach D71; Merge von `feat/user-decisions` und operator-config abwarten, Basis neu setzen | Review ohne high/critical |
| 1 | `feat(schedule): parse cron expressions in Europe/Berlin` (§3.1; SCH1–SCH3) | `uv run pytest packages/core/tests/test_schedule.py -q` grün |
| 2 | `feat(config): check SYNC_SCHEDULE` (§3.2, Compose-Umgebung, Vorlage; SCH4, SCH13 Teil) | `uv run pytest packages/core/tests/test_env_checks.py services/util/tests tests/test_template_env.py tests/test_compose_contract.py -q` grün |
| 3 | `feat(sync)!: report a refused login as login_refused with exit 3` (§5.2; SCH12, SCH16 Teil) | `uv run pytest services/sync/tests packages/core/tests/output tests/test_contract_docs.py tests/test_english_contracts.py -q` grün |
| 4 | `feat(storage): add the scheduler state and lock` (§4.6, Sperrname; SCH8 Teil) | `uv run pytest packages/core/tests/storage -q` grün |
| 5 | `feat(sync): plan runs, classify outcomes and halt` (§4.3, §5.1; SCH5–SCH7) | `uv run pytest services/sync/tests/test_schedule_plan.py -q` grün |
| 6 | `feat(sync)!: run the sync as a long-lived scheduler` (§4.1, §4.2, §4.4–§4.8, §5.3, §5.4, Compose; SCH8–SCH11, SCH13–SCH17) | `uv run pytest -q` grün |
| 7 | `docs: describe the schedule, manual runs, halt and resume` (§6: README, request-policy, spec) | `check-contracts` 0; Doku-Tests grün |
| 8 | Abnahme: volle Suite, Docker-Abnahme durch einen Subagenten (§10), unabhängiges Codereview (D71) | §10 |

## 9. Risiken

| # | Risiko | Gegenmaßnahme |
|---|---|---|
| R1 | Mit dem Standard täglich (Nutzer 2026-11-07) siebenmal so viele Läufe wie sonntags | höchstens ein Lauf je Stunde; Sperre 12 h nach Abweisung; `SYNC_SCHEDULE` in der `.env`; Intent-Nachtrag |
| R2 | Die Erkennung der Abweisung trifft PANDA oder PAUL nicht (O26): dann bleibt es `login_failed`, Exit 1, ohne Sperre und ohne Halt; bei stündlichem Zeitplan bis zu 24 Fehlversuche am Tag | Erkennung nach Moodle-Quelltext; Live-Check L-SCH1 vor einem häufigen Zeitplan; Moodle sammelt Fehlversuche nur innerhalb `lockoutwindow` (B5); README rät bis dahin zu höchstens täglich |
| R2a | Eine Störung der Anmeldung bei der Quelle (LDAP, Token, Wartung mit Umleitung) sieht aus wie falsche Zugangsdaten und hält nach 72 h an (SCH-R1) | Code sagt nur „abgewiesen, Ursache offen“; Haltefrist 72 h statt 24 h; Zeile und README nennen beide Ursachen; Fortsetzen mit `--resume`; (b) 72 h entschieden vom Nutzer 2026-11-07 (D193) |
| R2b | Ein Kill genau zwischen Ende des Kindes und Speichern bei jeder Abweisung verhindert den Halt (SCH-R4: unbekannte Ergebnisse zählen nicht) | Sperre bleibt (höchstens 3 Versuche je 24 h); jeder Neustart schreibt `previous_run_unfinished`; ein solcher Kill bei jedem Lauf zeigt sich als `Restarting` des Dienstes |
| R2c | Handläufe außerhalb des Stands (`upb-sync-live-check`, `--entrypoint upb-sync-start`) umgehen Sperre und Zählung (SCH-R5) | Live-Check nur mit Liveauftrag des Nutzers, eine Anmeldung; README warnt vor dem direkten Einstieg; Schranke gilt für Dienst und `upb-sync-scheduler` |
| R3 | IMT sperrt zentral schon bei wenigen Fehlversuchen (O27) | höchstens ein Versuch je Lauf, 12 h Sperre (vorab vermerkt, übersteht Kills), Halt nach 72 h: höchstens 7 Fehlversuche, 2 bis 3 je 24 h, für Läufe ohne `--force` und ohne `--resume`; `--force` in README und Hilfetext als Ausnahme mit möglichen zusätzlichen Fehlversuchen |
| R4 | Halt in einer Neustart-Schleife füllt `docker logs` (eine Zeile je Minute) | Konsolendatei ist begrenzt (4 MiB, 14 Tage); README nennt `--resume` und Log-Rotation von Docker |
| R5 | Docker beendet ein Kind nach der Stop-Frist (10 s) hart | Lauf ist killfest (Platzierungsjournal, Teildateien, State-Reihenfolge); nächster Termin bzw. `--once` |
| R6 | Falsche Uhr des Hosts | höchstens ein Lauf je Termin und kein Nachholen mehrerer Termine; Semesterfenster prüft weiter die Uhr (D170) |
| R7 | Gewohnter Aufruf `docker compose run --rm sync` startet jetzt einen Zeitplaner | bei laufendem Dienst sofort `scheduler_busy` (Exit 4); README; `--once` |
| R8 | Halt wegen PAUL-Abweisung stoppt auch PANDA | so entschieden vom Nutzer 2026-11-07 (D194 PAUL (a)); Zeile nennt die Klasse, Lauflog die Quelle |
| R9 | Ein Lauf hält die Ablagesperre lange; ein Handlauf wartet 10 min und endet mit Exit 4 | wie heute; README |
| R10 | Konflikte mit `feat/user-decisions` und operator-config | Umsetzung erst nach beiden, Basis neu |

## 10. Definition of Done

- `uv run pytest -q` grün ohne Netz; jede Zeile SCH1–SCH17 hat einen Test; `check-contracts` 0.
- Docker-Abnahme durch einen Subagenten, Root nimmt ab, ohne Uni-Verkehr (Docker-outside-of-Docker: keine Bind-Mounts
  von Containerpfaden, nur benannte Volumes eines eigenen Compose-Projekts, kein globales Prune; Override mit
  `network_mode: none` für `sync`, synthetische `.env` mit Markerwerten):
  - `docker compose up -d` mit frischen Volumes: `sync` bleibt `Up`; sofort ein Lauf (`run_planned`
    `comparison=first_start`), Ende mit Exit 1 (Netz), `sync_run_end` `comparison=error`, danach `run_planned` mit
    dem nächsten Tag 03:00 Europe/Berlin in UTC (Standard täglich);
  - `docker compose restart sync`: kein Lauf, `run_planned` `comparison=slot`;
  - `SYNC_SCHEDULE` auf eine Minute zwei bis drei Minuten in der Zukunft, `docker compose up -d`: Lauf zu dieser Minute,
    vorher keiner; einmal unquotiert, einmal quotiert in der `.env`;
  - Ablagesperre von einem zweiten Container gehalten (`docker compose run --rm --entrypoint python sync -c …`), Lauf
    wartet; `docker compose stop sync` → Kind endet mit 143, Zeitplaner mit 0 in weniger als 10 s, `run_aborted` im
    Lauflog;
  - gesetzter Halt im Stand (geschrieben über den Zeitplaner-Code in einem Hilfscontainer): `Restarting (5)`, je Start
    eine Zeile `scheduler_halted`, kein Lauflog; `docker compose run --rm sync --resume` → spätestens nach 1 min `Up`
    und ein Lauf;
  - `docker compose run --rm sync` bei laufendem Dienst → Exit 4 `scheduler_busy`; `docker compose run --rm sync --once`
    → ein Lauf, Exit 1 (Netz);
  - `SYNC_SCHEDULE="*/5 * * * *"` → `validate-env` stoppt mit `[validate-env] ERROR SYNC_SCHEDULE: must name exactly
    one minute`, kein Dienst startet;
  - `helpers.secret_scan` über alle Volumes, `docker compose logs` und `docker inspect`-freie Ausgaben: keine Marker;
    Root-Dateisystem schreibgeschützt; Dateien gehören `SYNC_UID:SYNC_GID`.
- Live-Check durch den Nutzer (Anleitung im Abschluss): L-SCH1 (falsches `IMT_PASS`) entfällt nach Entscheidung des
  Nutzers 2026-11-07 (kein Testlauf mit falschem Passwort); O26 bleibt offen. L-SCH2 Zeitplan auf eine nahe Uhrzeit → Lauf zur Minute, nächster
  Termin im Log. L-SCH3 Dienst über einen Termin gestoppt, dann gestartet → genau ein Nachholen.
- Unabhängiges Codereview (D71) ohne high/critical.

## 11. Entschiedene und offene Fragen

- Entschieden (Nutzer 2026-11-06): Zeitplan per Cron in der `.env`, Dauerbetrieb, Halt bei kritischen Fehlern wie
  „Zugangsdaten seit 24 Stunden abgelehnt“ (D190, D193, Zitat in D190).
- Provisorisch (Root, nachträglich vorzulegen): Name, Grammatik, Standard, Minutenregel, Sommerzeitregel, kein Jitter
  (D190); Kindprozess, Zugangsdaten in der Umgebung, Handlauf über den Stand mit `--force` (D191); einmaliges Nachholen
  (D192); Klassen, Fristen für `run_not_startable` und `run_crashed`, Form des Halts, `--resume`, Vorab-Vermerk nur mit
  Sperre (D193); Code `login_refused` (Ursache offen), Exit 3, 12 h Sperre, PAUL zählt mit (D194); Löschen als eigenes
  Paket (D195).
- Entschieden (Nutzer 2026-11-07, „Deine Vorschläge passen so.“): Standard täglich 03:00 mit Nachtrag im Intent (D190); Halt bei abgewiesener
  Anmeldung (b) nach 72 h (D193, SCH-R1); eine Abweisung bei PAUL zählt wie bei PANDA und kann den ganzen Dienst
  anhalten (D194); Halt als Exit 5 mit `Restarting` (D193); Sperre 12 h (D194); kein Live-Check mit falschem
  Passwort (L-SCH1 entfällt). Ein abgelaufenes Passwort hält wie jede Abweisung nach 72 h an (Vorschlag des Root).

## Abschluss

Umsetzung durch einen Subagenten im Worktree `.local/agents/worktrees/scheduler`, Branch `feat/scheduler`, 2026-11-07.

- **Auftrag (Root, 2026-11-07):** Paket `scheduler` test-first und schrittweise nach diesem Plan umsetzen (SCH1–SCH17,
  §8, §10). Ziel in den Worten des Nutzers (D190): „Warum endet der service eigentlich bei einem Fehler? Ich möchte
  eigentlich im .env evt via cron format angeben wann er sich aktualisieren soll und dann läuft er eben. Außer evt bei
  kritischen Fehlern sollte er komplett stoppen, username password funktioniert seit 24 Stunden nicht oder so.“
  Nutzerentscheidungen 2026-11-07 („Deine Vorschläge passen so.“): Standard täglich 03:00; Halt bei `login_refused`
  nach 72 h (SCH-R1 (b)); eine PAUL-Abweisung hält alles an; `Restarting` sichtbar; Sperre wie vorgeschlagen (12 h);
  kein Testlauf mit falschem Passwort. Eingetragen in D190, D193, D194, im Intent (Nachtrag) und in diesem Plan
  (Commit `e4a01c5`). Umgesetzt ab Plan-Stand `56490aa` plus `e4a01c5`.
- **Basis-Commit:** `56490aa` (Tag `pkg/scheduler/start`); `main` unverändert, keine Integration von `main` nötig.
- **Commits, rot und grün je Schritt:**

  | Schritt | Commit | rot (Test zuerst) | grün |
  |---|---|---|---|
  | 0 Nutzerentscheidungen | `e4a01c5` docs(scheduler) | — | Doku-Tests 26 passed |
  | 1 §3.1 Cron | `839af06` feat(schedule) | Sammelfehler (Modul fehlt) | `test_schedule.py` 67 passed |
  | 2 §3.2 `SYNC_SCHEDULE` | `017e352` feat(config) | 16 failed (env_checks, validate-env, Vorlage, Compose) | 218 passed; `tests/` 692 passed |
  | 3 §5.2 `login_refused` | `a43d9f4` feat(sync)! | Sammelfehler `test_cli.py` (Code fehlt), sonst 26 failed (Session, PAUL, `run`, F-Bericht) | Schrittbefehl 1068 passed |
  | 4 §4.6 Stand, Sperren | `38dc9b5` feat(storage) | Sammelfehler (Sperrname fehlt) | `packages/core/tests/storage` 429 passed |
  | 5 §4.3, §5.1 Planung | `3fc3c9d` feat(sync) | Sammelfehler (Modul fehlt) | `test_schedule_plan.py` 97 passed |
  | 6 Zeitplaner, Compose | `1fbb13d` feat(sync)! | Sammelfehler in `test_scheduler.py`, `_manual`, `_kills`; Prozesstests ohne Modul | Zeitplanertests 25 + 13 + 6 + 26 passed; volle Suite 4408 passed, 1 failed (`test_project_scripts`: neuer Konsolenbefehl, Erwartung ergänzt) |
  | 7 §6 Doku | `3cf9f00` docs | — (nur Doku) | Doku-, Englisch-, Layout-, Compose-, Vorlagentests 89 passed; `check-contracts` 0 |
  | 8 Abschluss, D260, D261 | dieser Commit | — | siehe Abnahme |

- **Abnahme (Suite):** `uv sync --offline --frozen` im Worktree; volle Suite mit `.venv/bin` auf `PATH` auf dem
  Endstand: **4408 passed, 1 failed in 741 s** (auf `3cf9f00` mit D260/D261 im Arbeitsbaum). Der eine
  Fehlschlag ist vorbestehend und zeitabhängig: `test_old_log_with_writing_is_read_like_without_the_field_ud17`
  vergleicht zwei F-Berichte samt `wall_time_ms` (1 gegen 0 ms); er scheitert auch auf `main` allein aufgerufen und
  besteht im Lauf seiner Datei (45 passed); dieses Paket ändert ihn nicht. Der Stand nach Schritt 6 (`1fbb13d`) hatte
  4408 passed und nur den inzwischen angepassten Skripttest rot. `rename_to_english.py check` 0 Befunde, `check-contracts` 0 Befunde,
  `scripts/dev/generate_locations.py --check` ohne Abweichung (je Schritt mit `--write` erneuert),
  `uv lock --offline --check` ohne Änderung.
- **Abnahme (Docker):** Wegwerf-Harness `.local/agents/scratch/scheduler/docker_acceptance.py` (nicht versioniert;
  `git clone --no-hardlinks` in `/tmp`, eigenes Projekt `upbschaccept<hex>`, Wegwerf-Tags mit Abbruch bei
  Produktions-Tag, nur projekteigene benannte Volumes, kein Bind-Mount, `sync` mit `network_mode: none`, synthetische
  `.env` aus der Vorlage mit Markern in `IMT_USER`/`IMT_PASS`) auf Commit `3cf9f00` (Code gleich dem Endstand):
  **37 passed, 0 failed**, danach 0 Volumes und 0 Images des Projekts. Ein erster Lauf auf `1fbb13d` hatte 36/37: Die
  Prüfung des Halts las `State.ExitCode` in einem Augenblick, in dem der neu gestartete Container lief (Harness-Fehler,
  nicht der Code); der zweite Lauf wartet auf `Restarting (5)`. Beobachtet:
  - frische Volumes, `docker compose up -d`: `sync` bleibt `Up`; `run_planned comparison=first_start`, Lauf endet mit
    Exit 1 (kein Netz), `sync_run_end … value=1 comparison=error`, danach `run_planned comparison=slot` mit dem
    nächsten 03:00 Europe/Berlin in UTC (`2026-11-08T02:00:00Z`);
  - `docker compose restart sync`: kein Lauf, `scheduler_stop comparison=sigterm`, dann `run_planned comparison=slot`;
    `docker compose logs --no-log-prefix sync` = Konsolendatei ohne Zeitstempel (22/22 Zeilen); Root-Dateisystem
    schreibgeschützt, Nutzer `1000:1000`, `init`;
  - `SYNC_SCHEDULE` auf eine Minute drei Minuten voraus, unquotiert und quotiert: kommt bytegleich im Container an,
    `run_planned` mit dieser Minute, vorher kein Lauf, zur Minute genau ein Lauf;
  - `docker compose run --rm sync` bei laufendem Dienst: Exit 4 `scheduler_busy`; `docker compose run --rm sync
    --once`: ein Lauf, Exit 1;
  - Ablagesperre von einem zweiten Container gehalten, `--resume`, `up -d`: der Lauf wartet; `docker compose stop
    sync` nach 1,2 s, Zeitplaner Exit 0, Kind `run_aborted comparison=sigterm`, `sync_run_end value=143
    comparison=aborted`;
  - Halt im Stand (geschrieben mit `state.save_scheduler_state` in einem Hilfscontainer): `docker compose ps` zeigt
    `Restarting (5)`, je Start genau die Zeile `error=scheduler_halted comparison=login_refused at=…`, kein Lauflog;
    `docker compose run --rm sync --resume` Exit 0, danach `Up` und ein Lauf binnen 1 min;
  - Marker in keinem Volume (`data`, `logs`, `state`, roh, Base64, Hex, URL-kodiert) und nicht in `docker compose logs`;
    alle 27 Einträge in den Volumes gehören `1000:1000`; `state/sync-scheduler.json` gültig;
  - `SYNC_SCHEDULE="*/5 * * * *"`: `validate-env` stoppt mit `[validate-env] ERROR SYNC_SCHEDULE: must name exactly
    one minute`, kein Dienst startet.
- **Live-Check (Nutzer):** L-SCH1 entfällt (Nutzerentscheidung 2026-11-07). L-SCH2: `SYNC_SCHEDULE` auf eine nahe Minute
  setzen, `docker compose up -d`, in `docker compose logs sync` die Zeilen `run_planned … at=<Minute in UTC>`, zur
  Minute `sync_run_start`/`sync_run_end` und danach den nächsten Termin prüfen. L-SCH3: `docker compose stop sync` über
  einen Termin, danach `docker compose up -d` → genau ein Lauf `comparison=catch_up`.
- **Abweichungen und Ausformungen:**
  - D260 (provisorisch): Die Lauf-ID erscheint nicht in den Zeilen des Zeitplaners (Kompaktzeile ohne `run`, §7.3);
    SCH10 prüft deshalb je Lauf eine frische `SYNC_RUN_ID` im Kind, nicht die Gleichheit mit der Zeitplanerzeile.
  - D261 (provisorisch): `comparison=no_slot` für einen Ausdruck ohne Termin in neun Jahren; `--force` allein oder
    doppelt ist `invalid_call`, mit `--help`/`--source uni-web` wirkungslos; Signal vor neuem Halt → Exit 0, der Halt
    wirkt beim nächsten Start; 0,1 s Takt für Sperren mit 10 s Wartezeit.
  - SCH12 „Uni-Web läuft“ nach einer PANDA-Abweisung: Der Code hält Uni-Web nach jedem Abbruch (D35) wie bisher mit
    `run_halted` an (`uni_web.py`); der Test prüft genau zwei Requests (P1, P2), keinen PAUL-Login und Exit 3. Kein
    neues Verhalten, Planaussage korrigiert.
  - SCH17 (2) mit vertauschten Rollen (Handlauf zuerst): Der Dienst wartet dann nicht auf die Laufsperre, weil der
    Vorab-Vermerk des Handlaufs ihn sofort `login_backoff` planen lässt (SCH-R6); der Prozesstest prüft das. Das Warten
    eines Handlaufs hinter einem Dienstlauf (`run_lock_wait`) zeigt der Prozesstest; das Warten des Dienstes selbst auf
    die Laufsperre ist nicht mit echten Prozessen geprüft (dieselbe Funktion `_run_lock`). Den Fall „Dienst plant,
    Handlauf setzt danach die Sperre“ prüfen die In-Prozess-Tests mit falscher Uhr (SCH-R6, auch mit Kill).
  - Docker-Abnahme „`run_aborted` im Lauflog“: Wartet das Kind noch auf die Ablagesperre, ist sein Lauflog nicht offen;
    die Zeile steht dann nur auf stderr und in der Konsolendatei (D72, unverändert). `run_aborted` im Lauflog prüft der
    Prozesstest mit dem echten `upb-sync` mitten im Download (SCH9).
  - SCH5 „Uhr springt 5 h vor“: ein Lauf; `slots_skipped` zählt die Termine nach dem eigenen bis zum Ende des Laufs
    (4 bei stündlich, der eigene Termin zählt nicht).
  - Exit 4 eines Handlaufs hebt die Sperre auf (§5.1 „Sperre wie oben“), die Folge bleibt.
  - `upb-sync-scheduler` darf als einziges Modul außerhalb von `net/subprocesses.py` `subprocess` nutzen
    (Architekturtest `ALLOWED_PROCESS`); ein eigener Test erlaubt dort nur `Popen(args)` mit `START` und
    `execvp(START)`.
- **Integration:** `57d2097` chore(scheduler): `main` `8ba125b` (known-bugs, deletion-spec) eingebunden; Konflikte nur in
  `docs/decisions.md` (D260, D261 vor D280–D293, Hinweis auf frei gehaltene Nummern zusammengeführt) und `docs/spec.md`
  (Statuszeile und Exit 2 nach `main`, Scheduler-Teil nach diesem Paket); volle Suite danach 4420 passed.
- **Review-Runden:**
  - Runde 1 (Codex über den Root, 2026-11-07): freigabefähig mit einem Befund medium. SCI-R1: `Context.take` wirft
    `_Stopped`, wenn beim Warten auf die Standsperre ein Signal kommt; `Context.update` fing nur `lock.Blocked`, also
    endete der Dienst mit `internal_error location=upb_sync.scheduler:on_wait` und Exit 1 statt `scheduler_stop` und 0,
    ein Handlauf ebenso statt mit 128 + Signal. Behoben test-first: Dienst und Handlauf fangen `_Stopped` an beiden
    Stellen (Reservierung, Ergebnis); vor der Reservierung bleibt der Stand unverändert, beim Speichern des Ergebnisses
    bleibt die Reservierung stehen (Ergebnis unbekannt, §5.1). Rot: 4 failed (Signal während gehaltener Standsperre vor
    der Reservierung und beim Ergebnis, je Dienst und Handlauf); grün: 4 passed, Zeitplanertests 75 passed; volle
    Suite 4424 passed; `check`, `check-contracts` 0, `generate_locations.py --check` sauber.
  - Weitere Runde: ausstehend.
