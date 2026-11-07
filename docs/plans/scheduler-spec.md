# Plan scheduler-spec: Spec-Phase für Zeitplan und Dauerbetrieb des Syncs

Status: Spec-Phase 2026-11-06, Freigabe nach D71 · Umsetzung: [scheduler](scheduler.md) · Grundlage:
[decisions.md](../decisions.md) D190–D195 (neu); Root-Annahmen in D190–D195 provisorisch.

## Auftrag

Nutzer (Chat, 2026-11-06, über den Root; wörtlich):

1. „Warum endet der service eigentlich bei einem Fehler? Ich möchte eigentlich im .env evt via cron format angeben
   wann er sich aktualisieren soll und dann läuft er eben. Außer evt bei kritischen Fehlern sollte er komplett
   stoppen, username password funktioniert seit 24 Stunden nicht oder so.“
2. Regel des Nutzers 2026-11-04: „Wenn du Blocker hast nimmst du erst mal dein recommended oder simpelste Variante
   an, implementierst das und fragst mich nachher.“ (Grundlage der provisorischen Annahmen; Zitat bei D142)

Kontext des Root: `sync` ist heute ein One-shot-Dienst (Exit-Codes 0/1/4/130/143). Das ursprüngliche AP G (Zeitplan
und Löschen) wurde nie beauftragt. Verwandte Pläne: operator-config (Semesterfenster, Konsolendatei, `validate-env`,
D173), user-decisions (Branch `feat/user-decisions`: kein Dry-run, Arbeitsdatei für `ffmpeg`, Aufräumen), Dauerdienste
calendar-sync und encode-videos.

Vorgaben des Root (Auftrag 2026-11-06, Handoff freigegeben):

- Lieferung gestaged, kein Commit: `decisions.md` ab D190 (D160–D189 reserviert oder belegt), Delta in `spec.md`,
  Umsetzungsplan `scheduler.md` mit Tests, diese Datei. Nur Doku.
- Festzulegen: Zeitplan (`SYNC_SCHEDULE`, Europe/Berlin, Parser aus Standardbibliothek, Offline-Cache oder eigener,
  verpasste Läufe, Jitter, `validate-env`, Standard, Handlauf); Dauerdienst (Kindprozess bevorzugt, Ablagesperre,
  Zusammenspiel mit Kodier- und Kalenderdienst, Neustartregel, SIGTERM nach D72, Logzeilen, Zugangsdaten im
  Dauerprozess gegen D57/D114); Fehlerklassen (normal → nächster Termin; kritisch → Halt, mit Liste, Form für den
  Operator, Schutz vor Kontosperre); Löschen (AP G) im Paket oder getrennt; Umstieg (Compose, README, Vorlage nach
  D173).
- Wo der Nutzer nicht entschieden hat: empfohlene oder einfachste Variante als „provisorisch — Annahme des Root,
  nachträglich zu bestätigen“ mit Optionen und Erklärung in einfachen Worten.
- Tests im Plan: Cron-Parser mit Sommerzeit und unmöglichen Daten, falsche Uhr, kritischer Zustand über Neustarts,
  Kill/SIGTERM, keine Zugangsdaten in Prozess und Logs, soweit prüfbar.
- Keine Requests an PANDA, PAUL oder Uni-Seiten; `.env`, `panda.examples/`, HAR-Dateien und `.local/export/` nicht
  lesen.

Abnahmekriterien der Spec-Phase:

- Jede Vertragsänderung beruht auf dem Zitat oben oder ist als „provisorisch — Annahme des Root“ markiert.
- Die Erkennung abgelehnter Zugangsdaten ist mit Code- bzw. Quelltextstellen belegt, Vermutungen sind als [V]
  gekennzeichnet (spec §9 O26, O27).
- Der Plan enthält Tests für Parser und Sommerzeit, Planung mit falscher Uhr, Halt über Neustarts, Signale und Kills
  sowie Secret-Prüfungen.
- `git diff --cached --check` sauber; `check-contracts` 0 Befunde; Doku-Tests grün.

## Abschluss

- **Basis-Commit:** 7688da5 (`main`, user-decisions gemergt), leichter Tag `pkg/scheduler-spec/start` (zuerst auf
  0e80fad; nach Runde 1 auf Anweisung des Root mit der gestagten Arbeit auf 7688da5 neu aufgesetzt, Tag verschoben;
  einziger Konflikt die Statuszeile von `spec.md`, beide Deltas übernommen; vor Runde 2 erneut auf fdf7a31 mit den
  Doku-Paketen operator-config-addendum-spec D210–D217 und moodle-coverage-spec D230–D245, Tag verschoben; Konflikte:
  `decisions.md` (D190–D195 vor D210 einsortiert, Bereichshinweis um „belegt D190–D195“ ergänzt), Statuszeile und
  Konsolendatei-Absatz in `spec.md` (beide Seiten übernommen), offene Punkte O23–O25 von moodle-coverage belegt →
  eigene als O26 und O27 umnummeriert); Branch `docs/scheduler-spec`, Worktree
  `.local/agents/worktrees/scheduler-spec`.
- **Belege (Drafter, 2026-11-06):** Code `main` 0e80fad (Plan scheduler §2 B1–B12); Moodle-Quelltext
  `origin/MOODLE_405_STABLE` im lokalen Clone (`login/index.php` Z. 280–385, `lib/authlib.php`
  `login_attempt_failed`), nur gelesen; Stand von `feat/user-decisions` e6b93f0 und die Pläne operator-config und
  user-decisions (nur gelesen). Offline-Cache von uv: kein Cron-Parser.
- **Proben (Drafter, 2026-11-06, auf dem gestagten Entwurf):** `git diff --cached --check` sauber; `check-contracts` 0
  Befunde; `tests/test_contract_docs.py`, `tests/test_repository_layout.py`, `tests/test_english_contracts.py` 26 passed;
  volle Suite (`uv run pytest -q`) 3509 passed. Nach Runde 1 (auf 7688da5): `git diff --cached --check` sauber, `check-contracts` 0
  Befunde, dieselben Doku-Tests 26 passed, volle Suite 3693 passed. Nach dem Rebase auf fdf7a31: `git diff --cached
  --check` sauber, `check-contracts` 0 Befunde, dieselben Doku-Tests 26 passed, volle Suite 3693 passed. Nach Runde 2:
  `git diff --cached --check` sauber, `check-contracts` 0 Befunde, dieselben Doku-Tests 26 passed, volle Suite 3693
  passed. Nach Runde 3: `git diff --cached --check` sauber, `check-contracts` 0 Befunde, dieselben Doku-Tests
  26 passed, volle Suite 3693 passed. Nach Runde 4: `git diff --cached --check` sauber, `check-contracts` 0 Befunde, dieselben
  Doku-Tests 26 passed, volle Suite 3693 passed. Nach Runde 5: `git diff --cached --check` sauber, `check-contracts` 0 Befunde,
  dieselben Doku-Tests 26 passed, volle Suite 3693 passed.
- **Review-Runden:**
  - Runde 1 (Codex über den Root, 2026-11-06, `.local/agents/reviews/scheduler-spec-r1.json`, auf Indexbaum
    `0d62fe0`): nicht freigabefähig, 2 high, 1 medium. Eingearbeitet:
    - SCH-R1 (high) Die Antwort auf den Login-POST beweist keine falschen Zugangsdaten: ungültiges `logintoken`
      (`lib/moodlelib.php` Z. 3851–3865) und gescheiterter LDAP-Bind (`auth/ldap/auth.php` Z. 214–237) enden wie ein
      falsches Passwort (`login/index.php` Z. 286–295, 375–385); PAUL 200 ebenso wenig. Jetzt: Code `login_refused`
      („abgewiesen, Ursache offen“) statt `credentials_rejected`; PAUL nur bei 200 mit erneutem Anmeldeformular, jede
      andere Seite `login_failed`; eigene Regel: Anmeldesperre 12 h statt 6 h, Haltefrist 72 h statt 24 h (Optionen
      24 h und „nie“ vorgelegt); Eindeutigkeit über den Fehlertext verworfen (Moodle zeigt für alle Ursachen denselben
      Text, Folgen der Umleitung bräuchte eine Policy-Änderung). Tests für ungültiges Token, ausgefallenes Backend und
      unbekannte 200-Seiten. D193, D194, spec §6 und §9 O26/O27, Plan §2 B4a, §5.1, §5.2, SCH6, SCH12, R2a, R3.
    - SCH-R2 (high) Ein Kill zwischen Ende des Kindes und Speichern des Ergebnisses verlor Sperre und Folge. Jetzt
      Vorab-Vermerk: Vor jedem Kindstart wird der Stand gespeichert, als ende der Lauf mit `login_refused` (Sperre
      bis Start + 12 h als eigenes Feld `login_not_before`, Folge begonnen oder verlängert); erst das Ergebnis ersetzt
      ihn; beim Start wird der Halt auch auf einem Vorab-Vermerk geprüft. Kill-Tests direkt nach dem Ende des Kindes,
      vor und nach dem Speichern, und Dauer-Kill über 4 Tage bis zum Halt. D193 (3), D194 (4), spec §6, Plan §4.2,
      §4.4, §4.6, §5.1, SCH8.
    - SCH-R3 (medium) Sprang die Uhr während eines Laufs zurück, konnte `next_after(end)` denselben Termin erneut
      auslösen. Jetzt vermerkt jeder Lauf seinen Termin (`slot`); Bezug ist `max(slot, end bzw. start)`, jeder neue
      Termin liegt danach; Invariante und Test mit Rücksprung während des Laufs und Neustart. D192, spec §6, Plan
      §4.3, §4.6, SCH5.
  - Runde 2 (Codex über den Root, 2026-11-06, `.local/agents/reviews/scheduler-spec-r2.json`, auf Indexbaum
    `1bd8cd7`): nicht freigabefähig, 2 high, 1 medium; SCH-R2 und SCH-R3 behoben. Eingearbeitet:
    - SCH-R4 (high) Der Vorab-Vermerk zählte ein unbekanntes Ergebnis wie eine bestätigte Abweisung: Zwei Kills vor
      dem Kindstart im Abstand von 72 h hielten den Dienst ohne Login an, ein unbekannter Lauf plus eine echte Abweisung
      ebenso. Jetzt setzt der Vorab-Vermerk nur die Anmeldesperre; ein Lauf ohne gespeichertes Ergebnis ist
      „unbekannt“, hält die Sperre, zählt nie zur Folge, beendet keine und löst keinen Halt aus. Zum Halt zählen nur
      bestätigte Ergebnisse. Rest (Kill bei jeder Abweisung genau vor dem Speichern verhindert den Halt) dokumentiert,
      Sperre begrenzt weiter auf höchstens 3 Versuche je 24 h. Tests für beide Gegenbeispiele und Eigenschaften über
      zufällige Folgen. D193 (2), (3), spec §6, Plan §4.2 (7), §4.4, §5.1, SCH8, R2b.
    - SCH-R5 (medium) Handläufe umgingen Sperre und Zählung. Jetzt laufen `--once` und Aufrufe mit Argumenten über den
      Zeitplanerstand: bei Sperre Exit 4 `login_blocked`, im Halt Exit 5, außer mit `--force`; Vorab-Sperre und
      Ergebnis in Sperre und Folge (nicht in Terminen; Exit 4 eines Handlaufs zählt nicht); Änderungen des Stands
      immer als Lesen, Ändern, Schreiben unter einer kurzen Standsperre, damit Dienst und Handlauf nichts überschreiben.
      Ausgenommen und dokumentiert: `--help`, `--source uni-web`, Live-Check und direkter Einstieg `upb-sync-start`.
      Option „Handläufe bleiben frei“ vorgelegt. D191 (7), D194 (4), spec §6, Plan §4.1, §4.6, §4.7, §5.3, §5.4,
      SCH14, SCH15, SCH17, R2c.
    - SCH-R1 (high) bleibt bis zur Entscheidung des Nutzers offen: Solange „abgewiesen, Ursache offen“ zum Halt führt,
      kann auch eine Störung den Dienst anhalten. Beide Optionen mit Folgen in einfachen Worten in D193: (a) nie
      anhalten, alle 12 h neu versuchen mit Warnung; (b) nach 72 h anhalten bis `--resume`. Vorläufig (b),
      ausdrücklich als ausstehende Nutzerentscheidung markiert (D193, spec §6 Halt, Plan §5.1, §11, R2a); der Plan
      beschreibt die Abweichung für (a) und testet beide Varianten (SCH6).
  - Runde 3 (Codex über den Root, 2026-11-07, `.local/agents/reviews/scheduler-spec-r3.json`, auf Indexbaum
    `4e9c6c3`): SCH-R2, SCH-R3, SCH-R4 behoben; SCH-R1 begründet zurückgestellt (Entscheidung des Nutzers ausstehend,
    beide Optionen beschrieben und getestet); offen 1 high, 1 medium. Eingearbeitet:
    - SCH-R6 (high) Der Dienst prüfte vor dem Kindstart nur `halted`; eine Sperre, die ein Handlauf nach der Planung
      des Termins setzte (Dienst wartet auf 03:00, Handlauf um 02:59 abgewiesen, Sperre bis 14:59), wurde übergangen,
      zwei Fehlversuche in einer Minute. Jetzt sind Prüfung von Halt und Sperre und Vorab-Vermerk ein einziger Schritt
      `reserve` unter der Standsperre unmittelbar vor jedem automatischen Kindstart (auch Nachholen, erster Start);
      bei Sperre kein Kind, Neuplanung nach der Sperre. Test mit wartendem Dienst und Abweisung kurz vor dem Termin,
      Atomarität mit gleichzeitigem Handlauf. D194 (4), spec §6 Anmeldesperre, Plan §4.4, §5.1, §5.4, SCH17.
    - SCH-R5 (medium) `--force` widersprach der Schranke von 7 Fehlversuchen. Jetzt gilt die Schranke überall nur für
      Läufe ohne `--force`, ohne Zurücksetzen des Stands (`--resume`, Löschen der Datei) und mit bestätigten
      Ergebnissen; `--force` ist als bewusste Ausnahme des Operators mit möglichen zusätzlichen Fehlversuchen
      beschrieben, README und Hilfetext (`EPILOG` von `upb-sync`) sagen das. D191 (7), D193, D194 (4), spec §6
      Handlauf und §9 O27, Plan §5.1, §5.4, §6, R3, SCH17.
  - Runde 4 (Codex über den Root, 2026-11-07, auf Indexbaum `33869c2`): SCH-R5 und SCH-R6 behoben; SCH-R1 weiter
    zurückgestellt (Nutzerentscheidung); neu 1 high. Eingearbeitet:
    - SCH-R7 (high) Ergebnisse konnten entgegen der Startreihenfolge gespeichert werden: Dienstlauf A um 00:00,
      `--force`-Handlauf B um 00:01, dessen Kind auf die Ablagesperre wartet; B speichert `login_refused` vor A. Folge:
      `first > last` (Allowlist verletzt) bzw. ein älteres `ok` löscht eine neuere Abweisung samt Sperre. Jetzt hält
      jeder Elternprozess eines Laufs (Dienst, `--once`, `--force`, mit Argumenten) die Laufsperre
      `state/.sync-run.lock` von vor `reserve` bis nach dem Speichern des Ergebnisses; `--force` übergeht sie nie,
      Warten mit `run_lock_wait`; `--resume` und `--help` nehmen sie nicht. Reihenfolge Dienstsperre → Laufsperre →
      Standsperre → (Kind) Ablagesperre mit Begründung, warum kein Zyklus entsteht. Zweite Linie: fortlaufende
      Laufnummer (`next_seq`, `applied_seq`, `last_run.seq`); ein älteres Ergebnis wird verworfen (`result_stale`).
      Tests für beide Reihenfolgen, vertauschte Rollen, Kills beim Warten auf die Laufsperre und mit gehaltener
      Laufsperre, Sperrreihenfolge. D191 (3), spec §6 Lauf und Zeitplanerstand, Plan §4.4, §4.6, §4.7, §5.1, §5.4,
      SCH15, SCH17.
  - Runde 5 (Codex über den Root, 2026-11-07, auf Indexbaum `c477430`): SCH-R7 behoben; SCH-R1 unverändert
    zurückgestellt (Nutzerentscheidung); neu 2 high. Eingearbeitet:
    - SCH-R8 (high) Die Allowlist verlangte `last_run.seq`, `after_run` schrieb `last_run` aber ohne `seq`; ein
      normal beendeter Lauf ergab einen ungültigen Stand. Jetzt trägt `after_run` die Nummer aus `reserve` in
      `last_run`; `apply_result` liefert für jedes Ergebnis, auch `aborted`, automatisch wie von Hand, einen
      vollständigen gültigen Stand; `save_scheduler_state` prüft vor dem Schreiben; Anfangsstand festgelegt. Test über
      alle Ergebnisse und Eigenschaftstest über zufällige Folgen. Plan §5.1, SCH8.
    - SCH-R9 (high) `--resume` nahm die Laufsperre nicht und konnte den Stand löschen, während ein Handlauf eine
      Nummer reserviert hatte; dessen Ergebnis landete dann in einem leeren oder neuen Stand (`applied_seq = 1` bei
      `next_seq = 1`). Jetzt nimmt `--resume` D → R → S (Laufsperre 10 s, sonst `scheduler_busy`,
      `comparison=run_active`); kein Zyklus, weil ein Handlauf nie D nimmt. Zweite Linie: Ein Ergebnis mit `seq ≥
      next_seq` oder bei fehlender Datei wird verworfen (`result_stale`). Tests: Handlauf aktiv, `--resume` parallel,
      Handlauf endet bzw. wird gekillt. D191 (3), D193 (5), spec §6 Lauf und Halt, Plan §4.6, §5.1, §5.3, SCH8,
      SCH17.
  - Runde 6 (Codex über den Root, 2026-11-07, auf Indexbaum `feddf31`): freigabefähig; SCH-R8 und SCH-R9 behoben,
    SCH-R1 unverändert zurückgestellt (Nutzerentscheidung); ein Befund medium, vor dem Merge eingearbeitet:
    - SCH-R10 (medium) Zwei Testzeilen widersprachen den korrigierten Verträgen: SCH15 nannte für `--resume` noch die
      Sperrreihenfolge D → S (jetzt D → R → S wie §4.6 und §5.3), und SCH8 verlangte `last_run.seq` = Nummer des
      Laufs auch für Handläufe, die `last_run` nach §5.1 unverändert lassen (jetzt: beim Handlauf `last_run`
      byte-gleich dem Stand davor, `applied_seq` = Nummer des Laufs). Plan SCH8, SCH15.
- **Überschneidungen nach dem Rebase auf fdf7a31 (Drafter, 2026-11-06):** moodle-coverage D234 (ein unbekanntes
  Element macht nur seinen Bereich unvollständig, Exit 1) zählt als normale Klasse `error`, nie kritisch, keine
  Anmeldesperre; ausdrücklich in D193 (1), spec §6 und Plan §5.1 sowie Test in SCH7. Operator-config D211 (Konsolendatei
  entschieden) und D176: Zeitplaner als weiterer Einstieg mit Wächterkanälen, nur Kompaktzeilen, `location` aus
  `KNOWN_LOCATIONS`, Architekturtest; Plan §4.1 und SCH11. D212 (Löschen wegen des Fensters entschieden) ändert D195
  nicht: Umsetzung im Lösch-Paket. Keine weitere Überschneidung (D213–D217, D230–D233, D235–D245 berühren weder Exit-Codes
  noch Anmeldung, Zeitplan oder Compose des Syncs).
- **Abnahme:** _offen_
- **Nutzerentscheidungen:** Wunsch (Zeitplan, Dauerbetrieb, Halt bei kritischen Fehlern) entschieden (D190, D193); Ausformung in
  D190–D195 provisorisch, dem Nutzer nachträglich vorzulegen; Halt bei abgewiesener Anmeldung (D193, (a) nie oder
  (b) nach 72 h) vom Root am 2026-11-07 gefragt, vorläufig (b); _Antworten offen_.
