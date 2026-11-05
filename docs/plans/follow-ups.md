# Plan follow-ups: kleine Folgepakete

Status: umgesetzt 2026-11-05, Review ausstehend · Branch `feat/follow-ups` · Basis `6529f6d` (`pkg/follow-ups/start`).
Grundlage: [decisions.md](../decisions.md) D91, F10 (wird D152), Abweichung `cal_event` aus Paket 2
([english-contracts](english-contracts.md)).

## Auftrag

Nutzer 2026-11-04 (AskUserQuestion, über den Root): Freigabe der kleinen Folgepakete
„events.md general, cal_event naming, Download performance, F10 YouTube skip“. Download-Performance
läuft als eigenes Forschungspaket und gehört nicht hierher.

Abnahmekriterien (Root): je Punkt Test zuerst mit Rot/Grün-Beleg; Suite, `rename_to_english.py check`
und `check-contracts`, `uv lock --offline --check` grün; keine Requests an PANDA, PAUL oder Uni-Seiten,
nur synthetische Fixtures; Konventionelle Commits über die Hooks.

## 1. `events.md` für `general/` (D91)

- **Ziel:** D91 (Nutzer: „Ja, als kleines Folgepaket“): Neben `data/<semester>/general/events.json`
  liegt eine lesbare `events.md`, wie je Kurs (Plan readability §6.4).
- **Ansatz:** `events.md` entsteht dort, wo `events.json` geschrieben wird: `events.store.write`
  schreibt sie für Schlüssel `general-<semester>` aus demselben Bestand mit; damit gilt dieselbe
  Vollständigkeitsregel für alle drei Schreiber (PANDA, PAUL, Uni-Web und Regeln). Ohne Termine wird sie
  nicht geschrieben bzw. entfernt. Form wie je Kurs, aber ohne Spalte „Aktivität“ (im allgemeinen
  Bereich gibt es keine Aktivität):

  ```markdown
  # Termine – Allgemein WS2026-27

  | Wann | Was | Art |
  |---|---|---|
  | 12.10.2026–05.02.2027 | Vorlesungszeit | Vorlesungszeit |
  ```

  `timetable.json` (PAUL-Sitzungen) erhält keine Lesefassung; D91 nennt nur `events.md`.
- **Tests:** `test_views.py` (Form, Maskierung, leer → `None`); `test_store.py` (`write` für `general-*`
  legt `events.md` an, leerer Bestand entfernt sie, Kurs- und `timetable-*`-Schlüssel nicht); ein
  Quell-Lauftest (Uni-Web) mit `general/events.md`; Golden-Snapshot `storage-readability.json` neu.

## 2. Namen `cal_event` → `event`

- **Ziel:** In Paket 2 hießen `termin`/`termine` wegen Namensgleichheit mit Moodle-Events `cal_event`/
  `cal_events` (`.local/agents/plan.md`, Abweichung Paket 2). Jetzt einheitlich `event`/`events`.
- **Ansatz:** Nur interne Namen (Variablen, Parameter, Dataclass-Felder `cal_events` an `Inventory`,
  `Projection`, `MergeResult`, `UniWebRaw`). Wo im selben Gültigkeitsbereich schon `event`/`events`
  steht, bekommt der andere Name einen sprechenden Namen statt einer Kollision. Kein Vertrag betroffen:
  JSON-Feld ist schon `events`, Log-Felder und State-Schlüssel enthalten `cal_event` nicht. Die
  Codemod-Tabelle `english_names.toml` zeigt danach `termin = "event"`.
- **Tests:** Refactoring: Suite vor und nach gleich; `git grep cal_event` leer; `rename_to_english.py
  check` grün.

## 3. F10: YouTube ohne Medienabruf als unverändert (D152)

- **Ziel:** F10 fragte, ob ein YouTube-Video ohne erneuten Medienabruf als unverändert gelten darf, wenn
  `itag`, `clen` und `lmt` in der signierten Spur-URL gleich bleiben (Nutzer 2026-11-03 „vorerst nein“,
  2026-11-04 freigegeben). Heute lädt jeder Lauf jede Spur voll, weil die Quellidentität die signierte
  URI enthält.
- **Ansatz (D152, zunächst Root-Annahme, Nutzer 2026-11-05 bestätigt):** Je Spur speichert der Eintrag zusätzlich
  `content_key` = SHA-256 über `["youtube-url-v1", source_path, itag, clen, lmt]` (nur ein Digest verlässt
  den Speicher, wie `source_identity`). Haben alle drei Werte genau einmal und nur Ziffern, und ist die
  lokale Datei intakt (SHA-256 wie im Eintrag), gleicher Quellpfad, gleiche Spurzahl und je Spur gleiche
  `format_id` und `content_key`, gilt das Video als unverändert: kein Kopf-Request, kein Stückabruf, keine
  Kodierung. Fehlt ein Wert oder weicht einer ab, läuft der Abruf wie bisher (D61). Altbestände ohne
  `content_key` laden einmal voll und tragen ihn danach. Nur lokal, keine URL-Prüfung im Netz.
- **Tests:** `test_youtube_ranges.py` bzw. Medien-Regressionstests: zweiter Lauf mit neuer Signatur, gleichen
  `itag`/`clen`/`lmt` → kein Y3-Request; anderes `lmt` → voller Abruf; fehlendes `lmt` → voller Abruf;
  beschädigte lokale Datei → voller Abruf; State-Schema erlaubt `content_key`, lehnt kaputten Wert ab.

## Abschluss

### Auftrag

Siehe oben: Nutzerfreigabe 2026-11-04 „events.md general, cal_event naming, Download performance, F10 YouTube
skip“ (ohne Download-Performance). Umgesetzt ab Plan-Commit `b6ffeae`.

### Basis und Commits

Basis `6529f6d` (`pkg/follow-ups/start`, leichter Tag). Reihenfolge abweichend vom Plan: Punkt 2 zuerst, weil
Punkte 1 und 3 dieselben Dateien berühren.

| Commit | Inhalt |
|---|---|
| `b6ffeae` | `docs(follow-ups)`: dieser Plan |
| `3d70741` | `refactor(events)`: `cal_event` → `event` (Punkt 2) |
| `d4f8b47` | `feat(events)`: `general/events.md` (Punkt 1, D91) |
| `cb2f02e` | `feat(media)!`: YouTube ohne Medienabruf bei gleichem `itag`/`clen`/`lmt` (Punkt 3, D152) |
| `0711117` | `docs(follow-ups)`: Abschluss |
| `0f5000d` | `fix(media)`: Review Runde 1, F1–F4 |

### Abnahme (beobachtet)

| Schritt | Rot | Grün | Suite danach |
|---|---|---|---|
| Basis | – | – | 3236 passed |
| Punkt 2 | Refactoring ohne neue Tests | `git grep cal_event` nur noch in diesem Plan | 3236 passed |
| Punkt 1 | `test_views.py`, `test_store.py`, `test_uni_web_source.py`: 3 failed, 41 passed (`general_events_md` fehlt; `general/events.md` fehlt) | 44 passed; Golden `storage-readability.json` mit `GOLDEN_WRITE=1` neu: nur drei Zeilen `general/events.md` dazu | 3241 passed |
| Punkt 3 | `test_youtube_ranges.py`, `test_state.py`, `test_youtube.py`: 4 failed, 184 passed (`KeyError: 'content_key'`, `track schema`, Y3-Requests im Folgelauf) | 188 passed | 3252 passed |
| Runde 1 | F3: `test_skip_logs_one_info_line_with_ids_only` 1 failed (keine Logzeile); F2: Gegenprobe mit entfernter Spurzahl-, Intakt- und Einmal-Prüfung 4 failed | `test_youtube_ranges.py` 50 passed | siehe Endstand |

Endstand nach Runde 1 (Baum von `0f5000d` plus diesem Abschluss): Suite 3257 passed (vor Runde 1: 3252). Prüfungen auf der Spitze: `rename_to_english.py check` 0 Befunde, `check-contracts` 0 Befunde,
`uv lock --offline --check` ohne Änderung. Docker: nicht nötig (keine Änderung an Images, Compose oder
Diensten außerhalb der Python-Pakete), nicht gelaufen.

### Abweichungen und Ausformungen

- Punkt 2: Gleichnamige lokale Namen erhielten sprechende Namen statt `event`: `moodle_events` in
  `write_panda`, Testhelfer `moodle_event` in `test_end_to_end.py`, `ics_events` in `test_paul_source.py`.
  Der Modulalias in `sources/panda/__init__.py` heißt jetzt `events`. Kein Vertrag betroffen
  (`check-contracts` 0 Befunde; JSON-Feld, Log-Felder und State-Schlüssel unverändert).
  `english_names.toml` zeigt `termin = "event"`, `termine = "events"`.
- Punkt 1: Ort ist `events.store.write` (alle Schreiber von `general-*`), nicht nur der PANDA-Terminschritt.
  Doku: spec §4 (Layout, Lesbare Dateien), README, D91-Status.
- Punkt 3: `english_words.toml` kennt `clen` und `lmt` als englische Fachwörter (wie schon `itag`).
  `state.json` erlaubt `tracks[].content_key` (Digest); ältere Builds lehnen einen solchen State ab
  (Commit als `!` markiert). Doku: spec §5.2 Nachtrag, README, F10 aus „Offene Fragen“ nach D152.
- **Rückweg (Review Runde 1, F4):** Ein Build vor D152 lehnt `state.json` mit `content_key` ab
  (`track schema`). Rückweg: die Schlüssel `content_key` aus `files[].tracks[]` und
  `encoding_jobs.*.tracks[]` entfernen oder den State zurücksetzen; danach lädt der nächste Lauf jedes
  YouTube-Video einmal voll. Steht auch im README.

### Root-Annahmen und Nutzerentscheidungen

- D91 (Nutzer 2026-11-04): umgesetzt. Ausformung ohne Spalte „Aktivität“ und ohne Lesefassung für
  `timetable.json` als einfachste Lesart (F13-Wortlaut ist nicht mehr erhalten, D91 nennt nur `events.md`).
- D152: Variante (A), Überspringen vor dem Kopf-Request. Zunächst Root-Annahme; entschieden durch den
  Nutzer 2026-11-05 (Sammelfrage D148/D149/D152, „Accept all (Recommended)“; Teil D152: „YouTube videos are not re-downloaded when YouTube's own size/modification markers are unchanged“).

### Review-Runden

- **Runde 1** (Code-Review über den Root, 2026-11-05): „freigabefähig“, vier Befunde low, alle in `0f5000d`
  eingearbeitet:
  - F1: D152 vom Nutzer bestätigt (2026-11-05) → D152 „entschieden“ mit Zitat; README, spec §5.2 und dieser
    Plan ohne „provisorisch“.
  - F2: Tests für Spurzahl 2→1 und 1→2, doppelten Marker und fehlende Zieldatei
    (`test_no_skip_on_track_count_repeated_marker_or_missing_target`).
  - F3: ein Überspringen loggt einmal `step=youtube_unchanged`, Stufe `info`, nur `ids` (Kurs-ID). Der Name
    passt zum Logvertrag (`step` = Bezeichner `[a-z][a-z0-9_]{0,39}`, spec §7); Test
    `test_skip_logs_one_info_line_with_ids_only`. README und spec nennen den Schritt.
  - F4: Rückweg-Hinweis zu `content_key` im README und oben unter „Abweichungen und Ausformungen“.
- Weitere Runden: ausstehend.
