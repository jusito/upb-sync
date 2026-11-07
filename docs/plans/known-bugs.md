# Plan known-bugs: zwei bekannte Fehler, Test zuerst

Status: kleines Fehlerpaket 2026-11-07 · Grundlage: `.local/agents/bugs.md`, Einträge „Kursseite: Label „Schließt:“
wird nie erkannt“ und „Rohdatei nach Kill zwischen Commit und Löschen bleibt liegen“ (beide gefunden 2026-11-05 im
Paket user-decisions).

## Auftrag

Nutzer (2026-11-07, wörtlich): „andere prios bitte. Buf packet, AP G, Dauerdienst, eownload passes, dann moodle
Abdeckung“. Dies ist das Fehlerpaket („Buf packet“), Priorität 1. Root (2026-11-07, Auftrag an den Subagenten): beide
Fehler Test zuerst beheben, je Fehler ein Conventional Commit, dazu ein Doku-Commit; keine Requests an PANDA, PAUL oder
Uni-Seiten; kein Merge, keine Tags.

Basis: `main` 56490aa (Tag `pkg/known-bugs/start`), Branch `fix/known-bugs`.

## KB1: Label „Schließt:“ auf der Kursseite

- **Ursache:** `build_activity_data` in `packages/core/src/upb_sync_core/events/panda.py` normalisierte das Label mit
  `casefold()`; das macht aus „ß“ „ss“. Die Schlüssel `schließt` (`_LABELS`) sowie „abgaben schließen“ und
  „beurteilungen schließen“ (`_MODULE_LABELS` für den Workshop) trafen daher nie: kein Termin, `event_label_unknown`,
  Kurstermine unvollständig.
- **Fix:** `lower()` statt `casefold()` (lässt „ß“ stehen; `review_phase` liest das Label schon so).
- **Test:** `test_html_closing_labels_kb1` in `packages/core/tests/events/test_panda.py`: `Schließt:` (assign, quiz),
  `Abgaben schließen:` und `Beurteilungen schließen:` (workshop) mit `Montag, 2. November 2026, 23:59` und Zeitzone
  Berlin ergeben genau einen Termin des erwarteten Typs (`closes`, `submission`, `grading-closes`) um
  `2026-11-02T23:59+01:00`, kein `event_label_unknown`, `complete=True`.
- **Fixtures:** `kurs.html` (zwei Zeilen `Schließt:`) und `kurs_seminar.html` (vier Workshop-Zeilen) prüft kein
  Golden- oder Erwartungstest auf Termine; keine Erwartungsdatei musste angepasst werden.

## KB2: Rohdatei nach Kill zwischen Commit und Löschen

- **Ursache:** `_takeover` im Kodierdienst committet `state.json` (Auftrag weg, `parts`-Einträge weg) und löscht danach
  die Rohdateien (N-7, gewollte Reihenfolge). Ein Kill oder `OSError` an genau diesen Punkten (`fsync` des Ordners nach
  dem Commit, `unlink` der Rohdatei) ließ `state/parts/<key>.part` ohne Verweis liegen; nichts räumte sie weg.
- **Eigentümer und Sperre:** `.part`-Dateien schreibt nur der Sync (`media/download.py`, `write_part`); er hält die
  Ablagesperre `state/.storage.lock` den ganzen Lauf. Der Kodierdienst liest Rohdateien ohne Sperre (`ffmpeg`), prüft
  sie in `_takeover` unter der Ablagesperre erneut und löscht sie nur unter ihr; `state.json` schreibt jeder Dienst
  nur unter dieser Sperre. Eine `.part` ohne `parts`-Eintrag nutzt der Sync nie: Fortsetzen und Wiederverwenden setzen
  einen Eintrag voraus, sonst wird sie vor dem Schreiben gelöscht.
- **Ort:** der Sync zu Beginn, unter der Ablagesperre, direkt nach `remove_temp_leftovers` (vor Zugangsdaten und
  Quellen). Der Kodierdienst beim Start oder Tick schied aus: Er müsste die Ablagesperre nehmen, die ein laufender Sync
  den ganzen Lauf hält.
- **Fix:** `Storage.remove_part_leftovers(referenced)` löscht in `state/parts/` jede reguläre `<16 Hex>.part`, deren
  Schlüssel nicht in `referenced` steht; kein Ordner, kein Symlink, kein anderer Name, keinem Symlink folgen (auch
  nicht beim Ordner selbst); `OSError` ist eine Warnung `step=part_cleanup`, Erfolg `step=part_cleanup` mit `count`.
  `state.remove_unreferenced_parts(storage)` lädt `state.json` und gibt als Verweise `parts` und die Eingaben aller
  offenen Aufträge. `upb_sync.cli` ruft es zu Beginn jedes Laufs; ist `state.json` nicht lesbar (`ValueError`,
  `OSError`), bleibt alles liegen. README „Temp-Dateien“ ergänzt.
- **Sicherheit laufender Arbeit:** Eine Rohdatei eines offenen Auftrags ist referenziert und bleibt, auch während
  `ffmpeg` sie liest oder die Übernahme wartet. Eine `.part`, die ein laufender Sync gerade schreibt, hat noch keinen
  Eintrag; ein zweiter Sync kommt aber nicht an der Ablagesperre vorbei. Ein Kodierdienst mit veraltetem Schnappschuss
  verliert höchstens eine Rohdatei, deren Auftrag der Stand schon nicht mehr kennt; seine Übernahme prüft unter der
  Sperre neu und verwirft (`job_changed`).
- **Tests:**
  - UD18 (`services/encode-videos/tests/test_work_file_kills.py`): `finish` lässt nach dem Kill zuerst einen Sync
    aufräumen (Auftrag evtl. noch offen), dann Neustart und Ticks, dann den nächsten Sync (`next_sync`: Temp-Reste und
    unreferenzierte Rohdateien). Jede verbleibende unreferenzierte `.part` ist jetzt ein Fehler (vorher: genau zwei
    erlaubte Punkte). Die drei echten SIGKILL-Fälle laufen über dasselbe `finish`.
  - `test_sync_during_a_job_keeps_its_raw_file_kb2`: Aufräumen während der Übernahme entfernt nur die fremde
    unreferenzierte Datei; die Rohdatei des Auftrags bleibt, die Übernahme gelingt.
  - `test_job_input_without_part_entry_keeps_its_raw_file_kb2`: eine nur als Auftragseingabe genannte Rohdatei bleibt.
  - `packages/core/tests/storage/test_storage.py`: nur reguläre unreferenzierte `<16 Hex>.part` gehen; referenzierte,
    andere Namen, Ordner, Symlink bleiben, kein Symlink wird verfolgt; ohne Ordner oder mit Symlink-Ordner nichts.
  - `services/sync/tests/test_cli.py`: der Lauf räumt unter der Sperre vor den Quellen auf (`part_cleanup` count 1);
    ein blockierter zweiter Sync lässt eine gerade geschriebene `.part` stehen; unlesbarer State löscht nichts.

## Abschluss

- **Auftrag:** siehe oben; umgesetzt ab Basis 56490aa.
- **Commits:** `a67614b` KB1 · `40e3e15` KB2 · Doku (dieser Commit).
- **KB1 rot/grün:** rot vor dem Fix (`test_panda.py`): 4 failed, 13 passed (alle vier Fälle ohne Termin). Grün nach
  `lower()`: 17 passed; `packages/core/tests/events` und `services/sync/tests` zusammen 951 passed.
- **KB2 rot/grün:** rot, zuerst `ImportError` (neue Funktion fehlt); danach gegen vorübergehende No-op-Stubs (nicht
  committet): 4 failed, 7 passed. UD18 meldete „unreferenced part“ an Punkt 30 (`fsync`) und 31 (`unlink`) von 38, je
  für Kill, EACCES, ENOSPC und EIO; dazu rot der Speichertest, der Lauftest und der Test während der Übernahme. Die
  Wächtertests (referenziert, in Arbeit, unlesbarer State) waren erwartungsgemäß schon grün. Grün nach dem Fix:
  11 passed; die betroffenen Dateien samt `packages/core/tests/output` 344 passed.
- **Suite und Prüfungen:** volle Suite auf `40e3e15` mit `.venv/bin` im `PATH` (`uv sync --offline --frozen`;
  `PYTHONDONTWRITEBYTECODE=1 pytest -q -p no:cacheprovider`): 1 failed, 4048 passed in 716 s; rot war nur
  `test_repository_has_no_old_contract_names` wegen eines alten Tokens in dieser (damals unversionierten) Plandatei,
  behoben im Doku-Commit. Danach Doku- und Vertragstests (`tests/test_contract_docs.py`, `test_english_contracts.py`,
  `test_rename_to_english.py`, `test_locations.py`, `test_repository_layout.py`, `test_architecture.py`) 120 passed;
  `rename_to_english.py check` 0 und `check-contracts` 0 Befunde; `generate_locations.py --check` 0 (in `40e3e15` neu
  erzeugt: zwei neue Orte); `uv lock --offline --check` ohne Änderung.
- **Docker:** nicht nötig (Compose und Dockerfiles unverändert).
- **Abweichungen:** keine vom Auftrag. Testnamen tragen `_kb1`/`_kb2`, weil `rename_to_english.py check` „sharp“,
  „bugs“, „orphan“, „leaves“ und „being“ nicht kennt; das Glossar blieb unberührt.
- **Review-Runden:** Runde 1 ausstehend.
- **Nutzerentscheidungen:** keine neuen; keine neue D-Nummer.
