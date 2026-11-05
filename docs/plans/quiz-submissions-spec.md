# Plan quiz-submissions-spec: Spec-Phase für Test-Reviews und eigene Abgaben (Paket 5)

Status: Spec-Phase 2026-11-04, Freigabe nach D71 · Umsetzung: [quiz-submissions](quiz-submissions.md) · Grundlage:
[decisions.md](../decisions.md) D70, D140–D145; provisorisch D142, D143, D145; Intent-Nachtrag wartet auf den
Nutzer.

## Auftrag

Nutzer (2026-11-03, sofern nicht anders vermerkt):

- „Ich möchte das Abgaben auch gesynct werden, müssen aber wohl jede Abgabestatus von Hand durchgehen.“
- Auf die Rückfragen des Root zu (1) Review nach Testende, (2) echten Assignments mit Datei-Upload, (3) einer
  gespeicherten Review-Seite: „Der letzte Versuch zählt, und Kursleiter stellt ein ob angefangene Versuche
  automatisch abgegeben werden oder nicht.“ und „1. Ja 2. Ja 3. Hochgeladen“ (D140).
- „view.php bei aktuellem Versuch scheint mir in Ordnung. Bei Abgabe innerhalb Zeitfenster können wir gleich
  probieren.“ Danach, auf die Empfehlung, nur `review.php` zu nutzen: „Ja und ich dachte das passiert bei
  "fortsetzen" oder so, wenn wir dasn icht brauchen gut, dann nicht.“ (D70 ersetzt die erste Aussage).
- Zur Bewertungsübersicht: „Das wäre schön wenn wir das automatisch lesbar halten könnten für Menschen. Single page
  html, oder markdown.“ Erledigt Paket 4 (`grades.md`, D69 Punkt 6); hier nur abgegrenzt.
- 2026-11-04: „Wenn du Blocker hast nimmst du erst mal dein recommended oder simpelste Variante an, implementierst
  das und fragst mich nachher.“ (Grundlage für D142, D143, D145).
- Reihenfolge (2026-11-04): „Yes, like this (Recommended)“ für 3 ops-diagnostics → repo-layout → 4 readability →
  calendar → 5 quiz reviews/submissions.

Lieferung (Auftrag des Root): Intent-Zeile, Entscheidungen ab D140 mit wörtlichen Zitaten, Spec-Delta,
Request-Policy-Delta für jeden neuen Request mit Beleg im Moodle-Code, Umsetzungsplan `quiz-submissions.md`, diese
Datei; alles gestaged, kein Commit. Plan gegen Layout und Namen nach repo-layout und Paket 4.

Abnahmekriterien der Spec-Phase: Jeder neue Request hat eine Policy-Zeile mit Beleg (Datei:Zeile) zur
Nebenwirkungsfreiheit; keine Testseite und kein Versuch wird geöffnet; Grundsatzfragen ohne Nutzerentscheidung
sind als „provisorisch — Annahme des Root“ mit Optionen festgehalten; Abnahmekriterien der Umsetzung stehen im
Plan §8 und §11.

## Abschluss

- **Basis-Commit:** 9750d5c (`main` nach dem Merge von repo-layout-spec), Tag `pkg/quiz-submissions-spec/start`.
- **Integration von `main`:** Nach dem Gate (Baum 679cfdb, Commit 8e678e3) hat `main` Paket 3 aufgenommen (5f7baa7).
  Merge `main` → Branch ohne Konflikt (c6bd308), D-Nummern eindeutig. Anpassungen danach: Zeilenangabe
  `activities.py` Z. 110–113 → Z. 111–114 (D144, Plan B6), Codebasis im Plan 5f7baa7, `comparison`-Werte ohne
  feste Liste (Bezeichnermuster nach ops-diagnostics §4.3), der Eintrag `activity_skipped`/`blocked_d42` für P5
  `quiz` bleibt (Plan §6, QS13).
- **Belege (Drafter, 2026-11-04):** Moodle `MOODLE_405_STABLE` c0690bbc765 (Plan quiz-submissions §2 B1–B7),
  Samples `rwce-exercise01/` (Review) und `html/…Sheet 1…` (Aufgabe) ausgewertet; `rwce-exercise04/` (offener
  Versuch, `attempt.php`) und `rwce-bewertung/` (Paket 4) nur über die vorhandene Analyse; nur geschwärzte Kopien.
  Neue Regel-IDs: keine (P12 nur entsperrt; Assignment-Vollfassung steht schon auf P5 `assign`).
- **Proben (Drafter, 2026-11-04, auf dem gestagten Entwurf):** `git diff --cached --check` sauber;
  `check-contracts` 0 Befunde; `tests/test_contract_docs.py`, `tests/net/test_policy_rules.py`,
  `tests/test_english_contracts.py` 300 passed; volle Suite 2126 passed.
- **Review-Runden:**
  - Runde 1 (unabhängiger Reviewer, Befunde in `.local/agents/reviews/quiz-submissions-spec-r1.json`):
    „freigabefähig“, 2 medium, 9 low; alle eingearbeitet (Vorgaben des Root je Befund):
    - QS-R1 (medium) Eine Warnung in P11 sperrte alle Reviews des Kurses: Bindung je Instanz; eine Warnung
      überspringt nur diesen Test (`attempts_skipped`, `info`), ungültige Antwort oder fehlender Test → Kurs
      unvollständig (`review_unknown`/`attempts_unknown`; der fehlende Test geändert in Runde 2, QS-N1). D141, request-policy §3.4 Q, spec §3.2, Plan §4.1, QS4.
    - QS-R2 (medium) D145 widersprüchlich: spec §4 erlaubt ausdrücklich das Aufräumen eigener `.tmp-copy-*`-Reste
      als einzige Löschung; Kosten „eine gelöschte Kopie entsteht bei jedem Lauf neu“ in den Optionen; D33 als
      geändert vermerkt (D33, D145); Option A bleibt die provisorische Annahme. Plan §5.2.
    - QS-R3 (low) Entsperrtes P12 wäre Herkunft für P7: Policy P12 „keine Herkunft für P7, V1, Y“; per Regel
      durchgesetzt (`ALLOWED_REPLY_RULES` und `_PANDA_RULES` ohne P12, Plan §3, B7); Test in QS2.
    - QS-R4 (low) P12-Zeile „kein Fehler“ widersprach `session_lost`: Umleitung auf `/login/index.php` →
      `session_lost` in P12, Q und spec; Fall in QS3.
    - QS-R5 (low) Popup-Schließseite wäre jeden Lauf `review_unknown`: als `review_not_allowed` (`info`) erkannt
      (`access_manager.php` Z. 530–532, `renderer.php` Z. 694–713); D141, Q, Plan §4.1, Test in QS3.
    - QS-R6 (low) D142 ohne Quelle („Läufe sind wöchentlich“) und ohne Kosten: Satz entfernt; Kosten genannt
      (ärmeres Review überschreibt reicheres, R4; je Lauf und Versuch ein `attempt_reviewed`, für Lehrende
      sichtbar; ein Request je Versuch). Plan R5.
    - QS-R7 (low) Schritt 0 wartete auf die Bestätigung: Umsetzung startet mit den Annahmen, Bestätigung nachträglich.
    - QS-R8 (low) Testbefehl in Schritt 1 verfehlte den Doku-Abgleich der Policy: `$(git ls-files
      '*/test_policy_rules.py')` ergänzt.
    - QS-R9 (low) D37 nicht als ersetzt markiert: Status von D37 ergänzt (für Reviews ersetzt durch D70, D141).
    - QS-R10 (low) Policy-Text ungenau: Sitzungsbenachrichtigung bei Umleitung mit Meldung (`weblib.php`
      Z. 2184–2190) und Platzhalter-Beobachter `tool_log`, `tool_monitor` genannt, als technische Schreibvorgänge
      nach D31, A1 eingeordnet (request-policy §3.1 P12).
    - QS-R11 (low) `submission_unknown` beim Online-Text mehrdeutig: gilt nur für Datei-Felder; Online-Text mit
      externen Links ist in Ordnung (Plan §5.1); Fälle in QS10.
  - Runde 2 (unabhängiger Reviewer): „freigabefähig“; QS-R1 bis QS-R11 behoben. Neue Befunde, alle low, eingearbeitet:
    - QS-N1 Ein Test, der in `instances` und `warnings` fehlt, hat keinen geänderten Bereich und damit keine
      Versuche (`course/externallib.php` Z. 3515 lässt Instanzen ohne Änderung weg): jetzt „keine Versuche“,
      `info` mit `attempts_none`, Kurs vollständig; nur eine ungültige Antwort macht ihn unvollständig. D141,
      request-policy §3.4 Q, spec §3.2, Plan §4.1, §6, QS4 (neuer Fall).
    - QS-N2 Selbstwiderspruch „nur Ereignis, kein Beobachter im Moodle-Code“ in der Zelle P12 von
      request-policy §3.1 entfernt; die Zelle nennt die Platzhalter-Beobachter.
    - QS-N3 Plan R2 ordnet die Popup-Schließseite jetzt `review_not_allowed` zu (§4.1, QS3).
- **Abnahme:** nur Doku.
- **Nutzerentscheidungen:** D70, D140; offen beim Nutzer: Bestätigung von D142, D143, D145 und Freigabe des
  Intent-Nachtrags.
