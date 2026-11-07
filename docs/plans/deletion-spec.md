# Plan deletion-spec: Spec-Phase Löschsteuerung (AP G)

Status: Spec-Phase 2026-11-07, Freigabe nach D71 · Umsetzung: [deletion](deletion.md) · Grundlage:
[decisions.md](../decisions.md) D172, D195, D212 (Nutzer), D280–D292 (provisorisch — Annahme des Root); Code `main`
56490aa.

## Auftrag

Nutzer (Chat, 2026-11-07, wörtlich): „andere prios bitte. Buf packet, AP G, Dauerdienst, eownload passes, dann moodle
Abdeckung“. AP G ist damit Priorität 2.

Nutzerentscheidungen, auf denen das Paket beruht: D172/D212 (Kurse außerhalb des Fensters ohne Rückfrage löschen:
„3. Nein keine abfrage, niemand wird die lesen weil es ein service ist. Einfach entsprechen dlöachen.“), D154 („this
project aims for sync not for backup“), D159 (7) („Temp files können gelöscht werden, weil wir es ja einfach noch mal
syncen können.“), D40 (Reviews und Feedback bleiben bis zur Kurslöschung), D215 (Intent-Nachtrag Semesterfenster).

Vorgaben des Root (Auftrag 2026-11-07):

- Umfang nach D195: Health-Regeln H2–H4, Löschen verschwundener Inhalte in `data/`, Erstlauf-Regeln, Kurse außerhalb des
  Semesterfensters (D172, D212); verträglich mit scheduler (Spec auf `main`) und moodle-coverage (D234, in Review).
- Lieferung: Löschabschnitt in `spec.md`; Plan `deletion.md` mit Test-IDs DEL…, Schritten (Test zuerst),
  Kill-Matrizen für jedes Löschen, Docker-Abnahme, Risiken, Definition of Done; Entscheidungen ab D280, jeweils mit
  Kontext in einfachen Worten, Optionen und Empfehlung, markiert „provisorisch — Annahme des Root, nachträglich zu
  bestätigen“; echte Grundsatzfragen getrennt im Bericht; Intent-Änderung nur als markierter Vorschlag.
- Nur Doku; keine Requests an PANDA, PAUL oder Uni-Seiten; `.env`, `panda.examples/`, HAR-Dateien und
  `.local/export/` nicht lesen; Commit auf dem Branch, kein Merge, keine Tags.

Abnahmekriterien der Spec-Phase:

- Jede Löschart hat Bedingung, Folge, Schutz und Tests; jede Vertragsänderung außerhalb von D172/D212 ist als
  provisorische Annahme mit Optionen festgehalten.
- Verträglich mit D234 (übersprungene Elemente), Exit 2 und dem Zeitplaner; Kalender behandelt bewusst entfernte
  Bestände nicht als fehlend.
- `git diff --check` sauber; `check-contracts` 0 Befunde; Doku-Tests grün.

## Abschluss

- **Basis-Commit:** 56490aa (`main`), Tag `pkg/deletion-spec/start`; Branch `docs/deletion-spec`, Worktree
  `.local/agents/worktrees/deletion-spec`.
- **Belege (Drafter, 2026-11-07):** Code `main` 56490aa gelesen (Plan deletion §2 B1–B13: Speicher-, State-, Manifest-,
  Lauf-, Fenster-, Termin- und Kalendercode); Pläne operator-config §3.4 und Abschluss, scheduler §1 und §5.1,
  user-decisions §1 und §5.3, moodle-coverage §1–§3 und §12; Branches `feat/scheduler` und `feat/moodle-coverage` nur
  auf neue D-Nummern geprüft (D250–D255 belegt; kein Konflikt mit D280–D292).
- **Neue Entscheidungen:** D280–D292, alle provisorisch; D287 setzt die entschiedenen D172/D212 um. Kein
  Intent-Nachtrag nötig.
- **Fragen an den Nutzer:** F-DEL1 (Kalender-Bestätigung nach Exit 0 trotz D234), F-DEL2 (fremde Dateien in
  entfallenden Ordnern); Plan deletion §15.
- **Proben (Drafter, 2026-11-07, auf dem gestagten Entwurf):** `git diff --cached --check` sauber;
  `rename_to_english.py check` und `check-contracts` je 0 Befunde (vorher 1: `kennzahl` in einem Platzhalter, auf
  `<area>:<metric>` geändert); `tests/test_contract_docs.py`, `tests/test_english_contracts.py`,
  `tests/test_repository_layout.py` 26 passed. Nach jeder Review-Runde zu wiederholen.
- **Review-Runden:** ausstehend (Codex über den Root, D71).
