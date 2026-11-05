# Plan follow-ups: kleine Folgepakete

Status: Umsetzung 2026-11-05 · Branch `feat/follow-ups` · Basis `6529f6d` (`pkg/follow-ups/start`).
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
- **Ansatz (Root-Annahme, provisorisch, D152):** Je Spur speichert der Eintrag zusätzlich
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

(folgt nach der Umsetzung)
