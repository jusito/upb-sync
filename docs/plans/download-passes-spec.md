# Plan download-passes-spec: Spec-Phase für weniger Download-Durchgänge

Status: Spec-Phase 2026-11-05, Freigabe nach D71 · Umsetzung: [download-passes](download-passes.md) · Grundlage:
[decisions.md](../decisions.md) D180–D182 (neu, alle provisorisch — Annahme des Root); Recherche
`.local/agents/research/download-performance.md` (Paket 2).

## Auftrag

Nutzer (2026-11-04, AskUserQuestion über den Root): Freigabe des Folgepakets „Download performance“. Vorher hatte der
Nutzer beobachtet, dass während eines Syncs ein CPU-Kern voll ausgelastet ist (htop, `.local/agents/bugs.md`,
2026-11-03). Paket 1 dieser Recherche (`secret-check-speed`, A + C) ist auf `main` (080a7c9).

Regel des Nutzers 2026-11-04: „Wenn du Blocker hast nimmst du erst mal dein recommended oder simpelste Variante an,
implementierst das und fragst mich nachher.“ (Grundlage der provisorischen Annahmen; Zitat bei D142). Der Nutzer will
erst die Information, dann die Entscheidung.

Vorgaben des Root (Auftrag 2026-11-05 und Antwort auf den Handoff-Check):

- Paket 2 der Recherche: F (Hash beim Schreiben), B (zweite Prüfung in `confirm` sparen), E (ein Integritäts-Hash je
  Datei und Lauf; Zweck des Start-Scans klären, nichts verlieren), D (Index für `reserve()`), G nur wenn nützlich.
- Lieferung gestaged, kein Commit: `decisions.md` ab D180 (D160–D179 vergeben oder frei gehalten), Delta in `spec.md`
  wo vertraglich, Umsetzungsplan `download-passes.md` mit Tests, diese Datei. Nur Doku.
- Vertragsfragen (B, E) als „provisorisch — Annahme des Root, nachträglich zu bestätigen“ mit Optionen A/B und
  Empfehlung, in einfachen Worten erklärt.
- Harte Grenze: B darf kein Byte, das nicht unter dem aktuellen Register geprüft wurde, nach `data/`, `state/` oder in
  die Logs bringen; das ist zu beweisen oder B an Bedingungen zu knüpfen, mit Tests. Hinweis des Root: Die
  Copy-on-write-Variantenmenge des Registers (secret-check-speed) kann als Generation im Prozess dienen.
- Plan gegen den Stand nach `feat/user-decisions` und operator-config, Überschneidungen benennen; Umsetzung beginnt
  erst nach beiden Merges.
- Tests: differenziell (alt gegen neu für Hashes, Integrität und `reserve()`), Fehlerinjektion an Schreib- und
  Bestätigungswegen, Messskript mit Vorher-/Nachher-Zahlen; Basis mit dem vorhandenen Skript auf synthetischen Daten
  messen, wenn billig.
- `.local/agents/plan.md` gehört dem Root. Keine Requests an PANDA, PAUL oder Uni-Seiten; `.env`, `panda.examples/`,
  HAR-Dateien und `.local/export/` nicht lesen.

Abnahmekriterien der Spec-Phase:

- Jede Vertragsänderung ist als „provisorisch — Annahme des Root“ mit Optionen und Empfehlung festgehalten.
- Für B ist belegt, dass kein ungeprüftes Byte `data/`, `state/` oder Logs erreicht; der Plan hat dafür Tests mit
  Fehlerinjektion.
- Der Zweck des Start-Scans ist mit Code-Stellen und Herkunft belegt; die Empfehlung zu E erhält ihn.
- Der Plan enthält differenzielle Tests, Kill-Matrix, Messskript und Abnahmezahlen mit Basiswerten.
- `git diff --cached --check` sauber; `check-contracts` 0 Befunde; Doku-Tests grün.

## Abschluss

- **Basis-Commit:** 2013a1c (`main`), leichter Tag `pkg/download-passes-spec/start`; Branch
  `docs/download-passes-spec`, Worktree `.local/agents/worktrees/download-passes-spec`.
- **Belege (Drafter, 2026-11-05):** Code `main` 2013a1c (Plan download-passes §2 B1–B7); Herkunft des Start-Scans
  7b886c5 (2026-10-28) und AP-E §2.3; Stand von `feat/user-decisions` 80a868b und `docs/plans/user-decisions.md`,
  `docs/plans/operator-config.md` (nur gelesen). Messung der Basis: `scripts/dev/time_secret_check.py --mb 64
  --entries 1000` und ein Wegwerfskript außerhalb des Repos über `Storage.write_part`, `Loader.confirm` und `reserve()`
  (synthetisch, 12 Secrets; Zahlen im Plan §2).
- **Proben (Drafter, 2026-11-05, auf dem gestagten Entwurf):** `git diff --cached --check` sauber; `check-contracts`
  und `check` je 0 Befunde; `tests/test_contract_docs.py`, `tests/test_repository_layout.py`,
  `tests/test_english_contracts.py` 26 passed; `.githooks/pre-commit` auf dem Index Exit 0. Nach Runde 1 und nach Runde 2
  ebenso (sauber, je 0 Befunde, 26 passed, Exit 0).
- **Review-Runden:**
  - Runde 1 (Codex über den Root, 2026-11-05, `.local/agents/reviews/download-passes-spec-r1.json`, auf Indexbaum
    `fae7264`): nicht freigabefähig, 2 high, 1 medium; F, D und E ohne blockierenden Befund. Eingearbeitet:
    - DP-R1 (high) Im Schnellweg von B waren Identitätsprüfung und Schreiben nicht atomar: Ein `remember()` nach
      `unchanged()` und vor dem Schreiben eines Blocks bzw. vor `os.replace` ließ Bytes unter einem Register dauerhaft
      werden, gegen das sie nicht geprüft waren (von Codex mit dem echten `SecretRegister` und `StreamChecker`
      nachgestellt). Jetzt: `StreamChecker.held()` nimmt die Sperre des Registers; Prüfung plus genau ein Blockschreiben
      bzw. Prüfung plus Umbenennen laufen darunter, `remember()` wartet; Begründung der kurzen Haltezeit (keine eigenen
      Threads im Sync). D180, spec §7.1, Plan §3.1–§3.3, DP6 (Wettlauf in beiden Reihenfolgen vor dem Schreiben und vor
      `os.replace`, je mit Kill), R1, R8.
    - DP-R2 (high) G nahm `_copy` den Speicherstand, weil `enter` nur noch den Eintrag bauen sollte. Jetzt: `enter`
      speichert weiter; G nutzt eine reine Funktion `_file_entry`. D182, Plan §7, neuer Test DP18 (State nach `_copy`
      neu laden), R5.
    - DP-R3 (medium) DP8 und D182 erwarteten `integrity_deviation` auch beim ersten Download, den `load` ohne alten
      Eintrag nicht meldet (`download.py` Z. 346). Jetzt getrennt: erster Download ohne Meldung, Ersetzen mit
      `integrity_deviation` und `integrity_restored`. D182, Plan §7, DP8.
    - Nebenbei: Verweis auf das `_taken`-Orakel in Plan §6 auf DP14 berichtigt (stand auf DP13).
  - Runde 2 (Codex über den Root, 2026-11-05, auf Indexbaum `c2d937f`): freigabefähig; DP-R1 bis DP-R3 behoben, 1
    medium. Eingearbeitet:
    - DP-R4 (medium) DP6(d) ließ nach einem Kill am `os.replace` nur die alte Datei oder ein geprüftes Temp-Präfix zu;
      nach erfolgreichem Umbenennen und Kill liegt aber richtig die neue vollständige Datei ohne Temp-Datei vor (von
      Codex mit SIGKILL geprüft), wie DP8 es schon zulässt. DP6(d) an DP8 angeglichen.
- **Nutzerentscheidungen:** D180–D182 provisorisch, nachträglich beim Nutzer zu bestätigen (Empfehlung jeweils A).
