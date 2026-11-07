# Plan small-follow-ups: wackeliger UD17-Test und Nutzerentscheidung D309

Status: kleines Folgepaket 2026-11-07 · Grundlage: `.local/agents/bugs.md`, Eintrag „Flaky:
test_old_log_with_writing_is_read_like_without_the_field_ud17“ (gefunden im Paket scheduler), Nutzerantwort zu
eingeschränkten Aktivitäten (AP G, spec §5.6, D235, D282).

## Auftrag

- Nutzer (2026-11-07): „Wackeligen test kannst du schon beauftragen“. Root an den Subagenten: Fehlschlag
  deterministisch machen und rot festhalten, dann den Test (oder, falls falsch, den Code) zeitunabhängig machen, ohne
  seine Absicht zu ändern; grün durch viele Läufe in Folge zeigen.
- Nutzer (2026-11-07) auf die Frage „Wird eine bisher sichtbare Aktivität in PANDA eingeschränkt, löscht ein voller
  Lauf ihren lokalen Ordner. Das entspricht „Spiegeln, nicht sichern“. So lassen?“: „Eingeschränkt, spiegeln nicht
  sichern ist korrekt.“ Root: als D309 festhalten; spec §5.6 und README nur ergänzen, wo das Verhalten fehlt.
- Abnahme: volle Suite, `rename_to_english.py check`, `check-contracts`, `generate_locations.py --check`, Doku-Tests.

## Wackeliger Test: Ursache und Fix

- **Ursache:** `evaluate` (`packages/core/src/upb_sync_core/output/pilot_report.py`) setzt `wall_time_ms` aus den
  echten Zeitstempeln von `run_start` und `run_end`. Der Test schreibt zwei Logs nacheinander (`writing` und ohne
  Feld) und vergleicht die Berichte bis auf `run` ganz. Braucht eines der Logs ≥ 1 ms, das andere nicht, weicht
  `wall_time_ms` ab. Der Code ist korrekt, der Test hängt vom Zeitverhalten ab.
- **Fix:** Der Test fixiert die Log-Uhr (`monkeypatch` auf `upb_sync_core.output.log._now`); beide Berichte haben
  `wall_time_ms` 0, der Vergleich aller übrigen Felder bleibt.

## D309

Eintrag in `docs/decisions.md`. Die Zeile „Aktivität“ in spec §5.6 nennt nur „`get_state` nennt sie nicht mehr“; ein
eingeschränktes cm steht aber weiter in `get_state`. Deshalb je ein Satz in spec §5.6 und im README (Abschnitt
„Eingeschränkte Aktivitäten“). Der Code entspricht schon der Regel: `structure.activities` enthält nur sichtbare cms
(`services/sync/src/upb_sync/sources/panda/structure.py`), die Löschphase führt jede Aktivität des Manifests, die
darin fehlt, als verschwunden (`services/sync/src/upb_sync/deletion.py`, `_course_areas`).

## Abschluss

- **Basis:** `main` 13b7d76 (Tag `pkg/small-follow-ups/start`), Branch `fix/small-follow-ups`.
- **Commits:** `1bcafb7` Testfix · `ccaa795` D309, spec §5.6, README · Plan mit Abschluss (dieser Commit).
- **Rot vor dem Fix** (Skripte außerhalb des Repos unter `.local/agents/scratch/small-follow-ups/`):
  - deterministisch mit injizierter Uhr (`log._now`; erstes Log 100 µs je Zeile, zweites 1 µs): 1 failed,
    `{'wall_time_ms': 2} != {'wall_time_ms': 0}`;
  - echte Uhr, Test 2000-mal im Prozess: 10 Fehlschläge.
- **Grün nach dem Fix:** dieselbe deterministische Probe 1 passed; 2000 Läufe im Prozess 0 Fehlschläge; 200 einzelne
  `pytest -p no:randomly -k …ud17`-Aufrufe in Folge 0 Fehlschläge; `test_pilot_report.py` 46 passed.
- **Prüfungen:** `uv sync --offline --frozen` im Worktree; volle Suite mit `.venv/bin` des Worktrees auf `PATH`
  (`pytest -q -p no:cacheprovider`): **5020 passed**. `rename_to_english.py check` 0 Befunde, `check-contracts`
  0 Befunde, `generate_locations.py --check` Exit 0; Doku-Tests (`tests/test_contract_docs.py`,
  `test_english_contracts.py`, `test_locations.py`, `test_rename_to_english.py`) 41 passed; `git diff --check` sauber.
- **Review-Runden:** ausstehend.
- **Nutzerentscheidungen:** D309 (siehe oben).
