# Plan host-folders-location — Hostordner bleiben unter `.local/export`

## Auftrag

Nutzer, Chat 2026-11-23: „Habe ich doch gesagt .local/export bitte behalten.“ Antworten auf den Fragenkatalog:
„1. Passt 2. Siehe Screenshot 3. Ja alte korrigieren aber lokal, der andere service synct es dann automatisch. 4. Ja
5. Ok passt 6. Hm... würde .local/export gerne behalten, was kostet uns das? 7. Ok 8. Ja mein nutzer 9. Download ok
10. Nein“.

Abnahme: beide Vorlagen binden `./.local/export/{data,logs,state}`; Tests, Docs und Entscheidungen (D583, D572–D575
und D580–D582 entschieden) passen dazu.

## Basis

`main` 4031ab3 (Tag `pkg/host-folders-location/start`), Branch `fix/host-folders-location`.

## Änderungen

- `docs/examples/compose.override.yaml`, `compose.vpn.override.yaml`: Quellen `./.local/export/{data,logs,state}`,
  Kopfkommentare angepasst; `create_host_path: true` und die Binds von `initialize-storage` unverändert.
- `template.env`, `README.md`, `docs/spec.md`, `docs/operations.md`: neuer Ort; Hinweis zu root-eigenem `.local/` auf
  einem frischen Klon samt Abhilfe; Umzugshinweise auf den Repository-Root entfernt.
- `docs/decisions.md`: D583 neu; D572–D575, D580–D582 auf entschieden.
- Tests: `tests/test_compose_contract.py` (`HOST_FOLDERS`), `tests/test_template_env.py` (Ortstext), zuerst rot.

## Abschluss

- Rot vor der Änderung: 2 failed (`test_bind_opt_in_binds_the_host_folders_of_the_root_hf1`,
  `test_compose_file_section_field_fixes_6`).
- Grün: `tests/` 764 passed.
- `rename_to_english.py check` und `check-contracts`: 0 Befunde; `generate_locations.py --check`: Exit 0.
- `git diff --check main...HEAD`: ohne Befund (vom Root nachgeholt).
- `docker compose config --quiet` mit synthetischer Datei: OK für Kopie, direkt per `COMPOSE_FILE`, VPN direkt und
  VPN mit Kopien.
- Docker-Abnahme: keine; es ändern sich nur Pfade, der Mechanismus ist in host-folders abgenommen (S1–S4).
- Review-Runde 1 (Codex ec4ebdb4): freigabefähig; Befund HFL-R1 (medium: Abnahme nur per Verweis auf den done-Tag)
  behoben durch diesen Abschnitt.
- Letzte Gate-Runde und Merge-Commit: Annotation von `pkg/host-folders-location/done`.
