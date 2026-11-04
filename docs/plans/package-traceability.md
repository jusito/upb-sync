# Plan package-traceability: Pakete nachvollziehbar halten

Status: kleines Doku-Paket 2026-11-04 · Grundlage: [decisions.md](../decisions.md) D95,
Regel in [AGENTS.md](../../AGENTS.md) „Arbeitsweise des Hauptagenten“.

## Auftrag

Nutzer (2026-11-04):

- „ja bitte aufnehmen, Ziel ist es dabei das jede Änderung pro Paket nachvollziehbar ist.
  Damit haben wir auch für später einen Benchmark z.B. in dem wir andere Skills oder andere
  Agents dieselben Aufgaben probieren lassen.“
- „ab jetzt“
- „Und wichtig, nach dem merge müssen worktrees aufgeräumt werden.“

Abnahmekriterium: Die Regel ist in AGENTS.md und D95 festgehalten und so konkret, dass sie
ausführbar ist.

## Abschluss

- **Basis-Commit:** 6356c1c
- **Review-Runden:**
  - Runde 1, Claude-Ersatzreviewer nach D71: freigabefähig mit T1 bis T5 (Abschluss enthält
    eigenen Merge nicht; Gate erfasst den Merge nicht; Slug und Zuschnitt offen; Eingabe für
    Benchmark fehlt; Merge-Nachricht). Alle eingearbeitet.
  - Runde 2: freigabefähig, T6–T8 eingearbeitet; T7 (Start-Tag) gesetzt.
  - Runde 3: Ergebnis in der Annotation von `pkg/package-traceability/done`.
- **Abnahme:** nur Doku, `git diff --check`.
- **Nutzerentscheidungen:** D95.
