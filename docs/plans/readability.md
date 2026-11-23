# Plan readability: Lesbarkeit der Ablage (Paket 4)

Status: Entwurf 2026-11-04, Freigabe nach D71 · Paket 4 der Reihenfolge Medien-zweistufig → Englisch (2a, 2b)
→ Betrieb und Diagnose (Paket 3) → Lesbarkeit → Test-Reviews (Paket 5) · Grundlage:
[decisions.md](../decisions.md) D13, D33, D40, D68, D69 (Punkte 1–8), D76, D77, D81–D88 (Ausformungen dieses
Plans), D89–D92 (Nutzerantworten zu F11–F14), D93 (Kursordnername), [spec.md](../spec.md) §2 Garantie 6, §4 · setzt [english-contracts](english-contracts.md) (2b) und
[ops-diagnostics](ops-diagnostics.md) (Paket 3) voraus.

**Namensstand:** Alte Namen stehen so, wie sie auf `main` e9265a8 heißen. Paket 2b lässt State, Ablage-Inhalte
und `termine.json` bytegleich (2b EC13, EC15); nur der Abgabe-Wurzelordner heißt nach 2b `submissions/`.
„Altbestand“ meint daher: Ablage und State im Format von e9265a8 unter der Wurzel `submissions/`. Dieser Plan ist
neben `docs/decisions.md` und `english-contracts.md` die einzige Doku, in der diese alten Namen dauerhaft stehen.

**Pfade nach Paket repo-layout:** Paket 4 setzt auf dem uv-Workspace auf. Pfade `src/panda_sync/…` und `tests/…` in
diesem Plan gelten übersetzt nach [Plan repo-layout](repo-layout.md) §5.3 (Module) und §8 (Tests), z. B.
`src/panda_sync/storage/` → `packages/core/src/upb_sync_core/storage/`, `src/panda_sync/sources/` →
`services/sync/src/upb_sync/sources/`; die Zuordnung je Datei steht in `scripts/dev/workspace_moves.toml`.

## 1. Ziel und Abgrenzung

**Ziel:** Ein Mensch liest `data/` per Syncthing auf Windows, Android, Linux und Mac (D69). Jeder Name ist dort
gültig und ohne Quell-ID. Jeder Ordner zeigt, was er enthält: je Aktivität höchstens eine lesbare
`instructions.md`, je Kurs `instructions.md`, `events.md` und `grades.md`. Es gibt keine leere Markdown-Datei und
keine Maschinendatei im Leserordner. Die Identität Quell-ID → Pfad steht im Manifest unter `state/`. Alle Namen
in Ablage und `state/` sind englisch (D68, D76). Der erste Lauf der neuen Version stellt den Bestand in einem
Schritt um, ohne Neudownload und ohne Datenverlust.

**Nicht in diesem Paket:**

- neue Requests oder eine Änderung der Request-Policy. Alle Inhalte stammen aus Seiten, die der Lauf schon liest
  (Kursseite, Aktivitätsseiten, P13, Kalender);
- Löschen verschwundener Elemente (AP G, spec §5.1);
- Namen der Test-Reviews (`review__a<attemptid>.md` bleibt reserviert; Paket 5);
- `config/kurse.yaml` (nicht implementiert; Schlüssel kommen englisch, wenn es kommt);
- `events.md` für `general/`: eigenes kleines Folgepaket (D91);
- Weglassen leerer Aktivitätsordner: Sie bleiben vorerst (D92);
- Prosa in README, Spec und Plänen bleibt deutsch (D68, D80).

## 2. Annahmen

**Beobachtung** (Code auf e9265a8, Sample und Exportnamen, gelesen 2026-11-04):

- B1 `storage/paths.py` `clean` ersetzt nur `/` und `\`; `segment` hängt `__<präfix><id>` an und kürzt den Rest
  auf 120 Byte. `:` bleibt (24 Namen im Export, z. B. `11_Hybrid Analysis: Harvester, Heapster__s668807`).
- B2 Ordner werden über ihr ID-Suffix gefunden (`Storage.find`, `Storage.place`, `writing._move`), Abgabeordner
  ebenso (`Storage.submission_dir`). `writing._move` trägt bei jeder Verschiebung `lokaler_pfad`, `teile.ziel`
  und `kodierung.kopien.ziel` nach.
- B3 Teilschlüssel K0 = `sha256(relativer Zielpfad)[:16]` (`media/download.py` `entry_key`). Vorhandene Teile
  findet `_part_key` über `ziel`, nicht über den Schlüssel; Aufträge verweisen über den Schlüssel auf Teile und
  über Pfade auf Kopien. Schlüssel und SHA-256 bleiben deshalb bei einer Umbenennung gültig.
- B4 ViMP-Ziel ist immer `video.mp4` (`media/sync.py:183`), YouTube `youtube__<videoid>.mp4` (`:144`).
- B5 Die Bewertungsübersicht (Sample `samples/rwce-bewertung/`, Moodle 4.5) hat in `.column-grade` ein
  Aktionsmenü (`div.action-menu` mit `sr-only` „Aktionen“ und Menüpunkt „Bewertungsanalyse“).
  `grades.read_grades` nimmt den ganzen Zellentext (`get_text`). Folge: „-“ wird zu „- Aktionen
  Bewertungsanalyse“, gilt als Bewertung und landet in `bewertung.json`; echte Werte tragen dasselbe Anhängsel.
  Das Sample hat 20 Zeilen: Kategorien, manuelle und berechnete Aspekte, Zwischen- und Kurssumme, nur 2 mit
  `/mod/`-Link. Die Namenszelle trennt Art (`span.text-uppercase`) und Name (`.rowtitle`).
- B6 PAUL ordnet Kurse über `data/<sem>/*/kurs.json` zu (`sources/paul.py:98`, `_courses`).
- B7 Die Kurs-`anweisungen.md` enthält nur `# <fullname>` (`writing.py:78`). Abschnitts-`anweisungen.md` enthält
  Abschnittstext, Labels und die Kursseitentexte der Aktivitäten. ViMP-Seiten übernehmen ganz `#region-main`
  (`activities.py`), also auch `activity-information` („Abschlussbedingungen“) und `activity-dates`
  (Moodle MOODLE_405_STABLE `lib/templates/activity_header.mustache`, `course/templates/activity_info.mustache`);
  die Beschreibung steht dort in `.activity-description#intro` innerhalb von `.activity-header`.
- B8 Links außerhalb der kanonischen Formen werden als ganzer Anker zu „[Link entfernt]“ (`output/markdown.py`).
- B9 Alte Leser prüfen die Version vor jedem Schreiben: `state.load` (`version != 1` → `ValueError`),
  `events/model.from_json`, `deadlines/rule_file.check` und `check_service_state` (je Version 1). Der alte
  PANDA-Lauf lädt den State nach dem Login, vor jedem Schreiben. Der alte Kodierdienst lädt den State vor
  Übernahme und Verwerfen (`_takeover`, `_discard`) und bricht dort ab.
- B10 Löschen in `data/` ist nicht umgesetzt (AP G). Kurse werden nur nach vollständigem Lesen geschrieben
  (`write_course`). `zurueckgestellt` und `health` werden nie gefüllt; Bereichsnamen sind nicht persistent.
- B11 Export (nur Namen, `.local/export/data`, 2026-11-04): 2 Kurse, 95 `aktivitaet.json`, 86 `anweisung.md`,
  20 `anweisungen.md`, 26 Ankündigungen, 14 `bewertung.json`, 12 `video.mp4`. Gleiche Aktivitätsnamen im
  selben Abschnitt kommen vor (`06_Tutorial 1__m…`, `07_Tutorial 1__m…`).
- B13 Pfadlängen im Export (nur Namen, 2026-11-04, UTF-16-Einheiten relativ zu `data/`, mit ID-Suffixen): 449
  Einträge, längster Pfad 200 (5 Ebenen), 23 über 160; Ordnerpfade höchstens 151; längstes Ordnersegment 90.
- B12 Sperren über `flock`: `state/.sperre` (Ablage) und `state/.kodierdienst.sperre` (Dienst). Den
  Dienststand `kodierdienst.json` schreibt nur der Kodierdienst.

**Vermutung:**

- V1 Syncthing selbst kommt unter Windows mit Pfaden über 260 Zeichen zurecht; Explorer und andere Programme
  ohne aktivierte lange Pfade nicht. Deshalb gilt eine harte Grenze (D90, §5.6).
- V2 In `data/` des Nutzers liegen keine eigenen Dateien; die Migration lässt unbekannte Einträge trotzdem
  unangetastet (§8.2).

## 3. Zuordnung alt → neu

**Wertregel:** Werte aus Enums sind der englische Membername in Kleinbuchstaben, `_` wird `-`
(`GRADING_OPENS` → `grading-opens`); Schlüssel in snake_case. Wörter folgen dem Glossar
`scripts/dev/english_words.toml`. Unverändert bleiben Quellnamen `panda`, `paul`, `uni-web`, Regel-IDs,
Semesternamen (`WS2026-27`), die Hash-Domänen `vimp-inhalt-v1` und `youtube-quellinhalt-v1` und Inhalte aus
den Quellen (Titel, Seitentexte, die Slugs in `uni-web:<sem>:other-<slug>`).

### 3.1 Ablage

| alt | neu |
|---|---|
| `data/<sem>/allgemein/` | `data/<sem>/general/` |
| `allgemein/termine.json`, `allgemein/stundenplan.json` | `general/events.json`, `general/timetable.json` |
| `data/unzugeordnet/` | `data/unassigned/` |
| Kursordner `<kurzname>__<courseid>/` | `<kursname>/` ohne LV-Nummer (§5.2, D93) |
| `kurs.json` | entfällt → Manifest `courses` (§4) |
| `termine.json` (Kurs) | `events.json` |
| – | `events.md` (neu, §6.4) |
| `anweisungen.md` (Kurs, nur Überschrift) | `instructions.md` mit Kursname, Link und Abschnittstexten (§6.3) |
| `ankuendigungen/<datum>__d<discussionid>.md` | `announcements/<datum> <titel>.md` |
| `ankuendigungen/<datum>__d<discussionid>/` (Anhänge) | `announcements/<datum> <titel>/` |
| – | `grades.md` (neu, §6.5) |
| Abschnitt `NN_<titel>__s<sectionid>/` | `NN <titel>/` |
| `anweisungen.md` (Abschnitt) | entfällt, Text in Kurs-`instructions.md`; Altbestand nicht mehr gelesener Kurse: `instructions.md` im Abschnitt (§8.2) |
| Aktivität `NN_<name>__m<cmid>/` | `NN <name>/` |
| `aktivitaet.json` | entfällt → Manifest `activities` |
| `anweisung.md` | `instructions.md` (§6.2) |
| `bewertung.json` | entfällt → Manifest `grade_items` (§4); sichtbar in `instructions.md` und `grades.md` |
| `feedback.md` | unverändert |
| `eigene_abgabe/` | `my-submission/` |
| `video.mp4` (ViMP) | `<aktivität>.mp4` (§5.2) |
| `youtube__<videoid>.mp4` | `<besitzer>.mp4` (§5.2) |
| Platzhalter `unbenannt` | `unnamed` |
| Kollisionssuffix `~<8 hex>` | unverändert |
| `submissions/<sem>/<kurz>__<id>/<akt>__m<cmid>/` (vorhanden) | bleibt unverändert (D13) |
| neuer Abgabeordner | `submissions/<sem>/<kursname>/<aktivität>/` (§7) |

### 3.2 Dateien unter `state/`

| alt | neu |
|---|---|
| `state/state.json` (Version 1) | `state/state.json` (Version 2) |
| `state/.sperre` | `state/.storage.lock` |
| `state/.kodierdienst.sperre` | `state/.encoding-service.lock` |
| `state/kodierdienst.json` (Version 1) | `state/encoding-service.json` (Version 2) |
| `state/teile/<schlüssel>.teil` | `state/parts/<schlüssel>.part` |
| `state/termine/kurs-<id>.json` | `state/events/course-<id>.json` |
| `state/termine/allgemein-<sem>.json`, `stundenplan-<sem>.json` | `state/events/general-<sem>.json`, `timetable-<sem>.json` |
| – | `state/migration.json` (Journal, nur während der Migration, §8.3) |

### 3.3 `state.json`

| alt | neu |
|---|---|
| `version: 1` | `version: 2` |
| `dateien` | `files` |
| `teile` | `parts` |
| `kurse` | `courses` |
| `abrufe` | `fetches` |
| `health` | `health` |
| `zurueckgestellt` | `deferred` |
| `laeufe` | `runs` |
| `kodierung` | `encoding_jobs` |
| `kodiermeldungen` | `encoding_reports` |
| – | `manifest` (§4) |

| Bereich | alt → neu |
|---|---|
| `files[]` | `quellpfad` → `source_path`, `etag`, `groesse` → `size`, `last_modified`, `sha256`, `lokaler_pfad` → `local_path`, `kodiert` → `encoded`, `spuren` → `tracks`, `quellidentitaet` → `source_identity`, `quellinhalt_sha256` → `source_content_sha256` |
| `tracks[]` | `format_id`, `groesse` → `size`, `last_modified`, `etag`, `quellidentitaet` → `source_identity` |
| `version` (in `parts`, `encoding_jobs`) | `groesse` → `size`, `last_modified`, `etag` |
| `parts.<k>` | `quellidentitaet` → `source_identity`, `quellpfad` → `source_path`, `ziel` → `target`, `etag`, `gesamt` → `total`, `laenge` → `length`, `vollstaendig` → `complete`, `version`, `sha256`, `format_id` |
| `courses.<id>` | `semester`, `shortname`, `inprogress`, `rolle` → `role` (`studierend` → `student`, `lehrend` → `teaching`, `unklar` → `unclear`); `pfad` entfällt → `manifest.courses.<id>.path` |
| `fetches`, Schlüssel | `panda-ics`, `panda-monatsansicht` → `panda-month-view`, `panda-html:<id>`, `paul-ics:<YYYY-MM>`, `paul-pruefungen:<sem>` → `paul-exams:<sem>`, `uni-web`, `uni-web-fristen` → `uni-web-deadlines`, `regeln` → `rules` |
| `fetches`, Werte | `abgerufen` → `fetched`, `von` → `from`, `bis` → `until`, `semestergrenzen` → `semester_boundaries` (`name`, `beginn` → `begin`, `ende` → `end`), `vorlesungszeiten` → `lecture_periods` (`<sem>`: `beginn` → `begin`, `ende` → `end`), `sha256`, `geaendert` → `changed` |
| `runs[]` | `zeit` → `time`, `exit_code` |
| `encoding_jobs.<k>` | `eingaben` → `inputs`, `quellinhalt_sha256` → `source_content_sha256`, `quellpfad` → `source_path`, `version`, `quellidentitaet` → `source_identity`, `spuren` → `tracks`, `audio` (`copy`, `aac`), `dauer` → `duration`, `kurs` → `course`, `cmid`, `kopien` → `copies` (`ziel` → `target`, `kurs` → `course`, `cmid`), `seit` → `since` |
| `encoding_reports.<courseid>` | `epoche` → `epoch`, `nr` → `number` |

Schlüssel von `parts` und `encoding_jobs` (16 Hex) bleiben; neue Teile erhalten K0 aus dem neuen Zielpfad.

### 3.4 `encoding-service.json`

`version` 1 → 2; `epoche` → `epoch`, `naechste_nr` → `next_number`, `herzschlag` → `heartbeat`,
`versuch` → `attempt` (`auftrag` → `job`, `quellinhalt_sha256` → `source_content_sha256`, `beginn` → `started`,
`abbruch` → `interrupted`), `fehlschlaege` → `failures` (`quellinhalt_sha256` → `source_content_sha256`,
`seit` → `since`, `anzahl` → `count`), `verworfen` → `discarded` (`nr` → `number`, `auftrag` → `job`,
`kurs` → `course`, `cmid`, `fehler` → `error`, `zeit` → `time`), `wiederholungen` → `retries` (`nr` → `number`,
`kurs` → `course`, `cmid`, `fehler` → `error`, `anzahl` → `count`, `zuletzt` → `last`). Die Fehlercodes sind
seit 2b englisch und bleiben.

### 3.5 `events.json` und `timetable.json`

| alt | neu |
|---|---|
| `{"version": 1, "termine": [...]}` | `{"version": 2, "events": [...]}` |
| `id`, `quelle`, `herkunft`, `typ`, `titel`, `zeit`, `verbindlich`, `zuordnung`, `abgerufen` | `id`, `source`, `subsources`, `type`, `title`, `time`, `binding`, `attribution`, `fetched` |
| `vorbehalt`, `geltungsbereich`, `ort`, `kurs`, `lv_nummer`, `aktivitaet`, `bezug`, `url` | `caveats`, `scope`, `location`, `course`, `paul_course_number`, `activity`, `related`, `url` |
| `zeit`: `art`, `start`, `ende`, `mehrdeutig`, `rohtext` | `time`: `kind`, `start`, `end`, `ambiguous`, `raw_text` |
| `art`: `zeitpunkt`, `datum`, `unbekannt` | `kind`: `time-point`, `date`, `unknown` |
| `quelle`: `panda`, `paul`, `uni-web`, `regeln` | `source`: `panda`, `paul`, `uni-web`, `rules` |
| `herkunft`: `panda-ics`, `panda-monatsansicht`, `panda-html`, `panda-aufgabenseite`, `paul-ics`, `paul-pruefungen`, `uni-web`, `regeln` | `subsources`: `panda-ics`, `panda-month-view`, `panda-html`, `panda-assignment-page`, `paul-ics`, `paul-exams`, `uni-web`, `rules` |
| `typ`: `abgabe`, `oeffnet`, `schliesst`, `cutoff`, `start`, `pruefung`, `veranstaltung`, `anmeldung`, `abmeldung`, `vorlesungszeit`, `semester`, `sonstiges`, `beurteilung-oeffnet`, `beurteilung-schliesst`, `vorlesungsfrei` | `type`: `submission`, `opens`, `closes`, `cutoff`, `start`, `exam`, `course-event`, `registration`, `deregistration`, `lecture-period`, `semester`, `other`, `grading-opens`, `grading-closes`, `lecture-free` |
| `zuordnung`: `sicher`, `offen` | `attribution`: `safe`, `open` |
| `vorbehalt`: `stichtag-unklar`, `id-vorlaeufig` | `caveats`: `cutoff-date-unclear`, `id-provisional` |
| `geltungsbereich`: `allgemein`, `fakultaet-kw`, `lehreinheiten` | `scope`: `general`, `faculty-kw`, `teaching-units` |

### 3.6 Termin-IDs

| alt | neu |
|---|---|
| `panda:event:<eventid>` | unverändert |
| `panda:cm:<cmid>:<typ>` | `panda:cm:<cmid>:<type>` mit englischem Typ (§3.5) |
| `paul:sitzung:<UID>` | `paul:session:<UID>` |
| `paul:pruefung:<prüfungs-id>`, `paul:pruefung:<LV>:<Bezeichnung>` | `paul:exam:<prüfungs-id>`, `paul:exam:<LV>:<Bezeichnung>` |
| `uni-web:<sem>:<zeile>` mit `semester`, `vorlesungszeit`, `vorlesungsfrei-weihnachten`, `sonstiges-<slug>` | `uni-web:<sem>:<line>` mit `semester`, `lecture-period`, `lecture-free-christmas`, `other-<slug>` |
| `regeln:<sem>:<regel-id>[:<prüfungs-id>]` | `rules:<sem>:<regel-id>[:<prüfungs-id>]` |

`related` und die Prüfungs-IDs in Regel-IDs werden mit derselben Abbildung umgeschrieben. Die Abbildung ist
bijektiv; jede alte ID hat genau eine neue (Garantie 6 bleibt).

### 3.7 Regeldatei `config/deadline-rules.yaml`

`version` 1 → 2; `geprueft` → `checked`, `regeln` → `rules`; je Regel `id`, `thema` → `topic`,
`geltungsbereich` → `scope`, `typ` → `type`, `titel` → `title`, `beginn` → `begin`, `ende` → `end`,
`uhrzeiten` → `times` (`beginn` → `begin`, `ende` → `end`, `beleg` → `evidence`), `vorbehalt` → `caveat`,
`hinweis` → `note`. Ausdrücke: `tag_monat` → `day_month`, `bezug` → `reference`, `tage` → `days`,
`werktag: naechster` → `workday: next`, `datum` → `date`, `nter_wochentag` → `nth_weekday` (`monat` → `month`,
`wochentag` → `weekday`, `n`), `wochentag_folgewoche` → `weekday_next_week` (`bezug` → `reference`,
`wochentag` → `weekday`). Werte: `thema` `lv-anmeldung`, `lv-abmeldung`, `pruefung-anmeldung`,
`pruefung-abmeldung` → `course-registration`, `course-deregistration`, `exam-registration`,
`exam-deregistration`; `typ` und `geltungsbereich` wie §3.5; Bezüge `pruefungstermin` → `exam-date`,
`semester.beginn`/`.ende` → `semester.begin`/`.end`, `vorlesungszeit.beginn` → `lecture-period.begin`,
`<regel-id>.beginn|ende[@folgesemester]` → `<regel-id>.begin|end[@next-semester]`. Die Datei kommt aus dem
Checkout; der Umsetzungscommit schreibt sie um. Eine Datei mit Version 1 ergibt `rules_invalid` (Bereich
unvollständig, vorhandener Regelbestand bleibt), kein Lesepfad für alte Schlüssel.

### 3.8 Interne Werte (nicht persistent außer wie oben)

| Art | alt → neu |
|---|---|
| Bereichsnamen | `panda:kursliste` → `panda:course-list`, `panda:kursauswahl` → `panda:course-selection`, `panda:kurs:<id>` → `panda:course:<id>`, `panda:bewertungen:<id>` → `panda:grades:<id>`, `panda:ankuendigungen:<id>` → `panda:announcements:<id>`, `panda:termine-ics` → `panda:events-ics`, `panda:termine-monatsansicht` → `panda:events-month-view`, `panda:termine-html:<id>` → `panda:events-html:<id>`, `…:termine-bestand:<key>` → `…:events-inventory:<key>`, `panda:termine-schreiben` → `panda:events-write`, `<name>:schreiben` → `<name>:write`, `panda:kodierung` → `panda:encoding`, `paul:pruefungen:<sem>` → `paul:exams:<sem>`, `paul:sitzungen:<YYYY-MM>` → `paul:sessions:<YYYY-MM>`, `uni-web:tabelle` → `uni-web:table`, `uni-web:fristen` → `uni-web:deadlines`, `regeln[:<sem>]` → `rules[:<sem>]`; `paul`, `paul:login` bleiben |
| Inventarschlüssel | `kurs-<id>`, `allgemein-<sem>`, `stundenplan-<sem>` → `course-<id>`, `general-<sem>`, `timetable-<sem>` |
| Inventarstatus | `fehlt`, `gueltig`, `gesperrt` → `missing`, `valid`, `locked` |
| Exception-Texte, `repr` | englisch, kein Vertrag |
| übrige deutsche Stringwerte, die 2b als Kollision stehen ließ (z. B. Medienart `datei`) | englisch nach der Wertregel, soweit nicht schon in 2b umgestellt |

`output/pilot_report.py` ordnet Bereichsnamen festen Typen zu (2b §4.4); die Muster folgen dieser Tabelle, die
Typen im F-Bericht bleiben.

### 3.9 Neue Codes und Logwerte

- Fehlercodes (Gruppe Ablage): `migration_pending` (Dry-run vor ausstehender Migration), `migration_failed`
  (Migration nicht ausführbar oder nicht fortsetzbar). Entfallen: `env_renamed`, `directory_renamed` (§9).
  Der Umsetzungscommit trägt das in spec §7.3 ein (EC4).
- Schritte: `migration_start`, `migration_plan`, `migration_end`; Kennzahl `migration_operations`; im Dienst
  `migration_pending` (Stufe `info`, ohne `error`) und `service_state_migrated`.

## 4. Manifest

**Ort:** Abschnitt `manifest` in `state/state.json` (D82). Grund: Das Manifest ändert sich immer zusammen mit
`files[].local_path`, `parts.<k>.target` und `encoding_jobs.<k>.copies[].target`; in einer Datei geschieht das
mit einem atomaren Schreiben.

```json
"manifest": {
  "courses": {"72243": {"path": "data/WS2026-27/Real World Crypto Engineering", "semester": "WS2026-27",
              "shortname": "L.079.05704.WS2627", "fullname": "…",
              "url": "https://panda.uni-paderborn.de/course/view.php?id=72243"}},
  "sections": {"869334": {"course": 72243, "parent": null, "position": 2, "title": "03 TLS",
               "path": "data/WS2026-27/Real World Crypto Engineering/02 03 TLS"}},
  "activities": {"3516727": {"course": 72243, "section": 869337, "position": 5, "name": "Exercise 01",
                 "module": "assign", "url": "https://panda.uni-paderborn.de/mod/assign/view.php?id=3516727",
                 "path": "data/…/05 00 Intro & Intro Crypto/05 Exercise 01",
                 "status": {"Abgabestatus": "…"}}},
  "announcements": {"123456": {"course": 72243, "date": "2026-10-28", "title": "…",
                    "path": "data/…/announcements/2026-10-28 Titel.md"}},
  "grade_items": {"72243": {
      "category-67822": {"kind": "category", "parent": "category-67782", "position": 4, "name": "CTFs"},
      "item-501234": {"kind": "item", "parent": "category-67822", "position": 6, "type": "Manueller Aspekt",
                      "name": "CSR CTF", "values": {"grade": "…", "range": "…", "percentage": "…"},
                      "feedback": "…"},
      "item-501240": {"kind": "item", "parent": "category-67782", "position": 14, "type": "Test",
                      "name": "Exercise 01", "cmid": 3516727, "values": {"grade": "…"}}}},
  "submissions": {"3516727": {"course": 72243, "path": "submissions/WS2026-27/Real World Crypto Engineering/Exercise 01"}},
  "submission_courses": {"72243": "submissions/WS2026-27/Real World Crypto Engineering"}
}
```

- Schlüssel sind Moodle-IDs als Dezimalstring; sie sind siteweit eindeutig. Pfade sind relativ zur Wurzel, ohne
  `.`, `..` und leere Teile, unter `data/` bzw. `submissions/`. Kein Pfad kommt zweimal vor.
- `status` (nur `assign`) ist optional; Werte gehen wie heute durch `replace_links`.
- **`grade_items`** (D40 für jede Zeile der Bewertungsübersicht, Review H1): je Kurs jede P13-Zeile mit Namen,
  geschlüsselt über die Posten-ID aus der `id` der Namenszelle: `row_<gradeitemid>_<userid>` → `item-<gradeitemid>`,
  `cat_<categoryid>_<userid>` → `category-<categoryid>` (Moodle MOODLE_405_STABLE
  `grade/report/user/classes/report/user.php`). Die Nutzer-ID wird nie gespeichert. Felder: `kind` (`category`,
  `item`), `parent` (Schlüssel der nächsten Kategorie aus den `cat_<id>`-Klassen der Zeile), `position`
  (Tabellenreihenfolge beim letzten Lesen), `type` (Art aus der Namenszelle, z. B. „Test“, „Manueller Aspekt“),
  `name`, optional `cmid` (wie heute über den `mod/<typ>/view.php`-Link), `values` (Spalten `grade`, `range`,
  `percentage`, `lettergrade`, `rank`, `weight`, `contributiontocoursetotal`, soweit vorhanden) und `feedback`
  (Markdown nach §6.1). Altbestand aus `bewertung.json` ohne Posten-ID steht unter `cm-<cmid>` (§8.2).
- `title` und `name` sind die Quellwerte, nicht die bereinigten Namen. Der Anhangordner einer Ankündigung ist
  `path` ohne `.md`.
- Der State wird wie heute über `Storage.write_json` geschrieben; die Secretprüfung deckt das Manifest mit ab.
- **Lebensdauer:** Der PANDA-Lauf schreibt die Einträge eines Kurses nur nach vollständigem Lesen dieses Kurses,
  zusammen mit dessen Ablage. Ein Eintrag verschwindet nur mit seinem Ordner (Löschung nach spec §5.1, §5.4).
  `grade_items`: Jede gelesene Zeile aktualisiert `kind`, `parent`, `position`, `type`, `name` und `cmid`. Ein
  Wert in `values` und `feedback` wird nur durch einen nicht leeren Wert ungleich „-“ überschrieben; „-“, leer
  oder eine fehlende Zeile lassen den gespeicherten Stand (D40: „eine geänderte Quelle überschreibt den Export“,
  eine nicht mehr gezeigte nicht). Liest der Lauf eine Zeile `item-<id>` mit einer cmid, für die `cm-<cmid>`
  existiert, übernimmt er dessen Werte, soweit die neue Zeile dort „-“ oder nichts hat, und entfernt `cm-<cmid>`.
  Einträge verschwinden nur mit dem Kurs (§5.4).
  `submissions` und `submission_courses` werden nie entfernt (D13).
- **Leser:** PANDA-Ablage (§5.5), Abgabeordner (§7), lesbare Dateien (§6), PAUL-Kurszuordnung (statt
  `*/kurs.json`: alle `manifest.courses` mit passendem `semester`, Treffer der LV-Nummer im `shortname`).

## 5. Namensregeln

### 5.1 Bereinigung `safe_name`

Reihenfolge für jedes Namenssegment unter `data/` und jedes neue unter `submissions/`:

1. HTML-Entities auflösen (wie bisher), Unicode NFC, Steuer- und Formatzeichen entfernen, `\xa0` → Leerzeichen.
2. Ersetzen: `: ` → ` - `; jedes übrige `:`, `<`, `>`, `|`, `/`, `\` → `-`; `"` → `'`; `?` und `*` entfallen.
3. Leerraum zu einem Leerzeichen zusammenfassen; Punkte und Leerzeichen am Anfang und Ende entfernen.
4. Windows-reservierte Stämme: Ist der Teil vor dem ersten Punkt ohne Rücksicht auf Groß-/Kleinschreibung
   `CON`, `PRN`, `AUX`, `NUL`, `COM0`–`COM9`, `LPT0`–`LPT9` oder `COM¹`–`COM³`, `LPT¹`–`LPT³`, wird an den
   Stamm `_` angehängt (`con.txt` → `con_.txt`).
5. Länge: höchstens 120 Byte UTF-8 für das ganze Segment einschließlich `NN `, Zähler, `~<8 hex>` und Endung.
   Gekürzt wird der Stamm an einer Zeichengrenze; die Endung bleibt. Danach Schritt 3 erneut.
6. Leer → `unnamed`.

`safe_name` ist idempotent. Die Grenze für den ganzen Pfad folgt in §5.6.

**Stamm und Endung** (Review L2): Nur Dateien haben eine Endung, nämlich `.` + 1 bis 16 ASCII-Buchstaben oder
-Ziffern am Ende (`.pdf`, `.mp4`, `.tar` von `x.tar.gz` gilt nicht, nur `.gz`). Bei Ordnern und Dateien ohne solche
Endung ist das ganze Segment der Stamm, auch wenn es Punkte enthält (`L.079.05704`, `Version 1.2`). Zähler und
Kürzung wirken immer auf das Ende des Stamms, also vor der Endung (`Sheet (2).pdf`, `Version 1.2 (2)`).

### 5.2 Namensschema

| Element | Name |
|---|---|
| Semester | `<semester>` bzw. `unassigned` |
| Allgemeiner Teil | `general` |
| Kurs | Kursname nach §5.2.1 (D93) |
| Abschnitt, Unterabschnitt | `NN <safe_name(titel)>`, `NN` = Position wie bisher |
| Aktivität | `NN <safe_name(name)>` |
| Ankündigung | Stamm `<datum> <safe_name(titel)>` (Datum der ersten Nachricht, Europe/Berlin; Titel = Betreff der ersten Nachricht), einmal als Ordnersegment eindeutig gemacht und gekürzt (§5.3, §5.6, ≤ 64); daraus Datei `<stamm>.md` und Anhangordner `<stamm>/` (Review M1) |
| ViMP-Video | `<safe_name(aktivitätsname)>.mp4` |
| YouTube-Video | `<besitzer>.mp4`: Aktivitätsname, bei Links aus Abschnittstexten der Abschnittstitel, bei Ankündigungen `<datum> <titel>` |
| Datei aus `pluginfile.php` | `safe_name` je Segment des Quellpfads wie bisher; Video → Endung `.mp4` |
| neuer Abgabeordner | `submissions/<semester>/<kursname>/<safe_name(aktivitätsname)>` (§7) |

#### 5.2.1 Kursname (D93)

Nutzer: „Kursname ohne LV-Nr.“ (Option: z. B. `Real World Crypto Engineering`; LV-Nummer und Zusätze wie
„(in English)“ fallen weg; höchstens 64 Zeichen; Zähler bei Kollision). Regel, auf `fullname` angewandt:

1. HTML-Entities auflösen, Leerraum zusammenfassen (wie §5.1 Schritt 1 und 3).
2. LV-Nummern am Anfang entfernen: wiederholt `^[A-Z][0-9]?\.[0-9]{3}\.[0-9]{5}(\.[A-Za-z0-9]+)?` samt folgender
   Trenner aus Leerzeichen, `-`, `–`, `:`, `/`, `,`, `;` (`L.079.05704 Real …` → `Real …`;
   `L.079.05800.SS24 - X` → `X`; `L.079.05704/L.079.05705 X` → `X`).
3. Sprachzusätze am Ende entfernen, wiederholt, ohne Rücksicht auf Groß-/Kleinschreibung, mit oder ohne Leerzeichen
   davor: `(` + optional `in ` oder `auf ` + einer von `English`, `Englisch`, `German`, `Deutsch`,
   `englischer Sprache`, `deutscher Sprache`, `engl.`, `dt.` + `)`. Beispiele: `Real World Crypto
   Engineering(in English)` → `Real World Crypto Engineering`, `Seminar X (auf Deutsch)` → `Seminar X`.
   Andere Klammerzusätze bleiben (`Analysis (Part 2)`).
4. `safe_name` (§5.1); bleibt `unnamed` übrig (Name bestand nur aus LV-Nummer und Zusatz), gilt stattdessen
   `safe_name(shortname)`.
5. Eindeutigkeit (§5.3, Zähler) und Kürzung als Ordnersegment (§5.6, höchstens 64 Einheiten).

Die Regel ist deterministisch und hängt nur von `fullname` und `shortname` ab. Ändert PANDA den Kursnamen, zieht der
Ordner um (§5.4). Die LV-Nummer bleibt im Manifest (`shortname`) für die PAUL-Zuordnung.

### 5.3 Eindeutigkeit

- Zwei Namen im selben Elternordner sind gleich, wenn sie nach NFC und `casefold` gleich sind.
- Reservierte Namen gelten als belegt: im Semesterordner `general`; im Kursordner `announcements`,
  `instructions.md`, `events.json`, `events.md`, `grades.md`; im Aktivitätsordner `instructions.md`,
  `feedback.md`, `my-submission`, `review__a<n>.md`; in `general/` `events.json`, `timetable.json`. Ordnernamen
  der Manifest-Kinder gelten im Elternordner auch für Dateien als belegt.
- Elemente mit Quell-ID (Kurse, Abschnitte, Aktivitäten, Ankündigungsstämme, Videos, Abgabeordner) bilden je
  Elternordner **Namensgruppen**: Elemente mit gleichem Basisnamen (Name nach §5.2 ohne Zähler). Belegt sind
  reservierte Namen, Pfade anderer Manifest-Einträge in diesem Ordner, auch verschwundener, die in diesem Lauf
  nicht gelesen werden, und vorhandene Einträge ohne Manifest-Eintrag, die nicht übernommen werden (§5.4).
  Innerhalb einer Gruppe erhalten die Elemente in aufsteigender Reihenfolge der Quell-ID (Videos: Quellpfad
  `vimp/m<cmid>` bzw. `youtube/<id>`) den ersten freien Namen aus Basisname, `Basisname (2)`, `(3)` … (Zähler am
  Ende des Stamms). Der volle Name hängt also nur von Basisname, Elternordner und den Quell-IDs der gleichnamigen
  Geschwister ab, nicht von anderen Geschwistern oder der Reihenfolge im HTML (Review M2, L2).
- Dateien aus `pluginfile.php`: wie bisher `~<8 hex>` aus dem Quellpfad (`paths.collision`), jetzt auch bei
  Gleichheit nach `casefold`.

### 5.4 Finden und Umbenennen

Für jedes Element mit Quell-ID gilt:

1. Wunschpfad = neuer Pfad des Elternelements / Name nach §5.2, §5.3 und §5.6.
2. Ist-Pfad = Manifestpfad, wenn er existiert; sonst ein Eintrag `.tmp-move-<art><id>` im Elternordner
   (Abbruchrest, Schritt 4); sonst der Wunschpfad, wenn er als Ordner existiert und kein anderer Manifest-Eintrag
   ihn hält (Übernahme, §5.5; Review M2); sonst keiner. Ein Pfad, den ein anderer Manifest-Eintrag hält, wird nie
   übernommen; nach §5.3 ist er ohnehin belegt.
3. Kein Ist-Pfad → Ordner anlegen. Ist = Wunsch → nichts. Sonst umbenennen (`os.rename`, gleiche Partition).
4. Ist der Wunschpfad von einem anderen Manifest-Element belegt, das in diesem Lauf selbst umbenannt wird
   (Tausch zweier gleichnamiger Aktivitäten), zieht das Element zuerst nach `.tmp-move-<art><id>` (`art` = `c`,
   `s`, `m`, `d`, `v`), dann an den Wunschpfad; jede Umbenennung ohne Ersetzen (§8.3). Ist er von etwas außerhalb des Manifests belegt, wird nichts
   verschoben: Kursbereich unvollständig mit `path_invalid`.
5. Nach jeder Umbenennung trägt der Lauf alle Pfade unterhalb nach: Manifest, `files[].local_path`,
   `parts.<k>.target`, `encoding_jobs.<k>.copies[].target` (Verallgemeinerung von `writing._move`). Der State
   wird nach den Umbenennungen eines Kurses gespeichert, wie heute.

Videos (ViMP, YouTube) haben keinen Manifesteintrag. Sie werden über (Ordner, Quellpfad) aus `files`, `parts`
und `encoding_jobs` gefunden. Ändert sich ihr Wunschname, wird die Datei umbenannt, nicht neu geladen; ein
offener Auftrag folgt über `parts.<k>.target` bzw. `copies[].target`, der Kodierdienst übernimmt an den neuen
Ort. Für Dateien aus `pluginfile.php` gilt dasselbe: ein bekannter Pfad bleibt nur, solange er dem Wunschnamen
entspricht.

### 5.5 Ohne State

Fehlt `state/state.json` (Erstlauf, verlorener State), ist das Manifest leer. Dann ordnet der Lauf über die
deterministischen Namen zu (§5.4 Schritt 2): Existiert der Wunschpfad, wird er übernommen, sonst angelegt.
Dateien ohne `files`-Eintrag lädt der Lauf neu (wie heute). Ordner, die zu keinem Wunschpfad passen, bleiben
unberührt; eine Migration findet ohne State-Version 1 nicht statt (§8.1).

### 5.6 Pfadlänge (D90)

Nutzer: „Müsste hart auf unter 260 kürzen […] hart limit wäre gut, mit kürzen.“ Windows begrenzt ohne lange
Pfade einen Dateipfad auf 259 und einen Ordnerpfad auf 247 Zeichen (`MAX_PATH` 260 mit Nullzeichen;
`CreateDirectory` lässt 12 Zeichen für einen 8.3-Namen frei). Der Pfad auf dem Gerät ist Präfix des
Syncthing-Ordners + Trennzeichen + relativer Pfad.

- **Gezählt** werden UTF-16-Codeeinheiten (wie Windows; Zeichen außerhalb der BMP zählen 2) des Pfads relativ zu
  `data/` bzw. `submissions/`, mit `/` als einer Einheit.
- **Grenzen:** jeder Dateipfad ≤ 200, jeder Ordnerpfad ≤ 160, jedes Ordnersegment ≤ 64. Neben der Byte-Grenze aus
  §5.1 gelten diese Grenzen für alle vom Lauf vergebenen Namen.
- **Begründung:** Mit 200 bleiben für das Präfix auf dem Gerät 259 − 1 − 200 = 58 Einheiten, z. B.
  `C:\Users\&lt;Benutzer&gt;\Syncthing\panda` (37). Ordner unterschreiten mit 160 die Ordnergrenze bei jedem
  zulässigen Präfix (58 + 1 + 160 < 247) und lassen jeder Datei darin mindestens 39 Einheiten. Segmentmaximum
  und Reserve (unten) halten tiefere Ebenen frei: Ein langer Kurs- oder Abschnittstitel verbraucht nicht das
  Budget der Aktivitäten darunter. Der heutige Bestand erreicht mit ID-Suffixen 200 (B13); ohne Suffixe kürzt die Regel nur
  wenige Namen. Eine größere Grenze ließe zu wenig Präfix, eine kleinere kürzte häufiger. Es gibt keine
  Konfiguration; das README nennt die Präfixgrenze (58 Einheiten, Ordner des geteilten Syncthing-Ordners auf dem
  Gerät; wer die Wurzel statt `data/` teilt, rechnet `data/` zum Präfix).
- **Kürzen**, von oben nach unten, je Segment, nach der Eindeutigkeit aus §5.3:
  1. Budget = Grenze − Länge des fertigen Elternpfads − 1. Für Ordner zusätzlich höchstens 64 und abzüglich einer
     Reserve: 17 Einheiten je PANDA-Ordnerebene, die darunter noch folgen kann (Kurs 3: Abschnitt, Unterabschnitt,
     Aktivität; Abschnitt 2; Unterabschnitt 1), dazu 14 für `/my-submission` auf jeder Ebene bis einschließlich
     der Aktivität (Review L1). Die Reserve hängt nur von der Ebene ab, nicht davon, ob es Unterabschnitte oder eine
     Abgabe gibt. Feste Ordnernamen (`general`, `announcements`, `my-submission`, `unassigned`) werden nie gekürzt;
     die Reserve hält auch sie unter 160.
  2. Passt der volle Name (nach §5.1 und §5.3, mit Zähler), bleibt er.
  3. Sonst: Anfang des Stamms + `~` + die ersten 8 Hex von SHA-256 über den vollen Namen + Endung (Endung
     nach §5.1). Der Anfang wird an einer Zeichengrenze so gekürzt, dass das Segment genau ins Budget passt;
     Punkte und Leerzeichen an seinem Ende entfallen. `NN ` am Anfang bleibt so erhalten.
  4. Mindestlänge: Ordner 16 Einheiten, Dateien `~<8 hex>` + Endung. Mit der Reserve erhält jede PANDA-Ebene
     mindestens 16 Einheiten. Schlimmster Fall mit Trennzeichen: `unassigned` 10, Kurs 64 (75), Abschnitt 36
     (112), Unterabschnitt 16 (129), Aktivität 16 (146), `my-submission` (160); jede Datei passt (≥ 39 > 9 + 16). Nur Unterordner aus `mod_folder`
     unter einem fast vollen Ordnerpfad können das Minimum verfehlen; dann wird das Element nicht gespeichert:
     `path_invalid`, Bereich unvollständig, alte Fassung bleibt.
- **Eigenschaften:** deterministisch; die Kürzung hängt nur vom vollen Namen (§5.3, mit Zähler) und vom
  Elternpfad ab, nicht von Kindern, anderen Geschwistern oder der Reihenfolge, und bleibt daher über Läufe gleich.
  Ein Name ändert sich nur, wenn sich der eigene Name, die Namensgruppe (§5.3) oder ein Elternpfad ändert (dann
  Umbenennen nach §5.4). Volle Namen sind unter Geschwistern
  eindeutig (§5.3), gekürzte unterscheiden sich durch den Hash; die Eindeutigkeitsprüfung läuft danach erneut,
  ein Treffer (Hashkollision) ergibt `path_invalid`. Die Endung bleibt. Gekürzte Namen sind idempotent: Ein
  zweiter Lauf erzeugt denselben Namen.
- Der volle Titel steht weiter in `instructions.md` bzw. im Manifest. Vorhandene Abgabeordner behalten ihren Namen
  (D13), auch wenn er die Grenze überschreitet; neue halten sie ein.
- Ein Kürzen der jeweils längsten Segmente über den ganzen Pfad scheidet aus: Würde ein Ordnername wegen eines
  langen Kinds gekürzt, müssten alle Geschwister mitwandern, und Namen hingen von Kindern ab, die später dazukommen.
  Segmentmaximum, Reserve und Kürzen von oben verhindern das.

## 6. Lesbare Dateien

### 6.1 Leer-Regel

- Eine Markdown-Datei ist leer, wenn nach Entfernen aller Zeilen aus Leerraum und aller ATX-Überschriften
  (`#` … `######`) nichts bleibt. Leere Dateien werden nicht geschrieben.
- Erzeugte Dateien (§6.2–§6.5) haben einen Rahmen (Titel, Art, PANDA-Link). Sie werden nur geschrieben, wenn
  mindestens ein Inhaltsteil vorliegt; der Rahmen allein zählt als leer.
- Wird eine vorhandene erzeugte Datei leer, entfernt der Lauf sie, nur in einem vollständig gelesenen
  Kursbereich (Garantie 5). Ausnahmen: `feedback.md` bleibt nach D40; Ankündigungen haben immer Inhalt.
- Eine Zeile oder ein Absatz, der nur aus „[Link entfernt]“ besteht (auch als Listenpunkt), entfällt. Ein
  entfernter Link mit Beschriftung wird zur Beschriftung ohne Link; ohne Beschriftung entfällt er. Spec §7.1 bleibt
  sonst unverändert: Kein nicht kanonischer Link erscheint.

### 6.2 `instructions.md` je Aktivität

```markdown
# <Aktivitätsname>

Aufgabe · [In PANDA öffnen](https://panda.uni-paderborn.de/mod/assign/view.php?id=<cmid>)

## Fristen

- Geöffnet: Mo, 03.11.2026, 10:00
- Fällig: Mo, 10.11.2026, 23:59

## Bewertung

8,50 (Bereich 0–10, 85,00 %)

## Abgabe

- Abgabestatus: …
- Bewertungsstatus: …

## Beschreibung

…
```

- **Art:** feste Bezeichnung je Modul: `resource` Datei, `folder` Ordner, `page` Textseite, `url` Link, `vimp`
  Video, `assign` Aufgabe, `quiz` Test, `forum` Forum, `workshop` Gegenseitige Beurteilung; sonst der Modulname.
  Alle Beschriftungen in erzeugten Markdown-Dateien sind deutsch (D89).
- **Fristen:** alle Termine des Kurses mit `activity` = cmid aus dem Terminbestand dieses Laufs (§6.6), in der
  Reihenfolge von `events.json`. Bezeichnung je `type` (fest, z. B. `opens` Geöffnet, `submission` Fällig,
  `cutoff` Letzte Abgabemöglichkeit, `closes` Schließt, `grading-closes` Beurteilung bis, `other` Termin).
  `time-point` als `Mo, 10.11.2026, 23:59`, `date` als `10.11.2026` bzw. `10.11.2026–14.11.2026`, `unknown` als
  `raw_text`. Zusätze in Klammern: `ambiguous` „Uhrzeit mehrdeutig“, `cutoff-date-unclear` „Stichtag unklar“,
  `binding: false` „unverbindlich“.
- **Bewertung:** aus dem `grade_items`-Eintrag des Kurses mit dieser `cmid` (sonst `cm-<cmid>`), nur wenn `values.grade` weder leer noch „-“ ist.
- **Abgabe** (nur `assign`): aus `status` nur die Zeilen „Abgabestatus“ und „Bewertungsstatus“ (auch englische
  PANDA-Beschriftung „Submission status“, „Grading status“). Zeilen wie „Verbleibende Zeit“ entfallen, weil sie
  die Datei bei jedem Lauf ändern würden.
- **Beschreibung:** Text der Aktivitätsseite (`assign` Intro, `page` Inhalt, `url` Ziel als Link mit dem
  Aktivitätsnamen, `vimp` Beschreibung); ist er leer oder fehlt die Seite (`resource`, `folder`, `quiz`, `forum`,
  übrige Module), der Kursseitentext der Aktivität (`.activity-altcontent`). Vor der Umwandlung entfernt der Lauf
  `.activity-information`, `.completion-info`, `.automatic-completion-conditions`, `.activity-dates`,
  `[data-region="activity-information"]`, `[data-region="activity-dates"]` und den `sr-only`-Text in
  `.activity-header` (B7). Eine Überschrift, deren Text gleich dem Aktivitätsnamen ist, entfällt.
- Inhaltsteile sind Fristen, Bewertung, Abgabe und Beschreibung (§6.1).

### 6.3 `instructions.md` je Kurs

`# <fullname>`, Zeile `[In PANDA öffnen](https://panda.uni-paderborn.de/course/view.php?id=<id>)`, dann je
Abschnitt in Kursreihenfolge `## <Abschnittstitel>` (Unterabschnitte `###`) mit Abschnittstext
(`.summarytext`/`.summary`) und Labels an ihrer Stelle. Kursseitentexte anderer Aktivitäten stehen in deren
`instructions.md`, nicht hier. Ein Abschnitt ohne Text und ohne Label erscheint nicht. Inhaltsteile sind
Abschnittstexte und Labels. Abschnittsordner erhalten keine eigene Datei; eine vorhandene Abschnitts-
`instructions.md` (Altbestand, §8.2) entfernt der erste vollständige Lauf des Kurses.

### 6.4 `events.md` je Kurs

```markdown
# Termine – <fullname>

| Wann | Was | Art | Aktivität |
|---|---|---|---|
| Mo, 10.11.2026, 23:59 | Exercise 01 ist fällig | Fällig | Exercise 01 |
```

Eine Zeile je Termin aus dem `events.json` des Kurses, gleiche Reihenfolge, Format wie §6.2; „Aktivität“ ist
der Name aus dem Manifest, sonst leer. `|` in Zellen wird maskiert. Keine Links, keine Trennung nach „vergangen“,
damit die Datei nur mit `events.json` wechselt. Sie wird zusammen mit `events.json` geschrieben (gleiche
Vollständigkeitsregel); ohne Termine wird sie nicht geschrieben bzw. entfernt. `events.json` bleibt die
Schnittstelle für den Kalender (spec §4.1).

### 6.5 `grades.md` je Kurs und Parserkorrektur

**Parser (P13, B5):** Vor dem Lesen jeder Zelle entfernt er `.action-menu`. Die Namenszelle liefert Art
(`.text-uppercase`) und Name (`.rowtitle`, sonst Zellentext) getrennt. „-“ gilt als unbewertet. Er liest jetzt
alle Zeilen mit Namen in Tabellenreihenfolge: Kategorien, Aspekte mit und ohne Aktivität, Summen, jeweils mit
Posten-ID, Elternkategorie und Feedback (§4 `grade_items`). Zeilen ohne erkennbare Posten-ID machen den Bereich
unvollständig (`grade_unknown`), wie heute eine nicht zuordenbare Zeile. Die Zuordnung zu cmid bleibt wie heute
(Link `mod/<typ>/view.php?id=` mit passendem Modul).

```markdown
# Bewertungen – <fullname>

| Bewertungsaspekt | Art | Bewertung | Bereich | Prozentsatz |
|---|---|---|---|---|
| **Exercises** | Kategorie | | | |
| [Exercise 01](https://panda.uni-paderborn.de/mod/quiz/view.php?id=…) | Test | 8,50 | 0–10 | 85,00 % |
| Gesamtergebnis Exercises | Gesamtergebnis | – | 0–100 | – |

## Feedback

### Exercise 01

…
```

- Quelle ist allein `manifest.grade_items` des Kurses nach dem Lesen (§4), nicht die Seite direkt. Zeilen, die P13
  in diesem Lauf gezeigt hat, stehen in Tabellenreihenfolge; Werte nach der Erhaltregel aus §4 (ein gespeicherter
  Wert bleibt, wenn P13 jetzt „-“ zeigt).
- Spalten aus P13, soweit vorhanden; fehlende Spalte → leere Zelle. Links nur kanonisch (spec §7.1).
- „Feedback“ als eigener Abschnitt je Zeile mit nicht leerem Feedback (Mehrzeiler passen nicht in Tabellen).
- Einträge, die P13 in diesem Lauf nicht gezeigt hat (Kategorien, manuelle und berechnete Aspekte, Aktivitäten,
  `cm-<cmid>` aus dem Altbestand), folgen samt Feedback unter `## Nicht mehr in PANDA angezeigt` in derselben
  Tabellenform, geordnet nach gespeicherter `position`, dann Schlüssel (D40, Review H1).
- Inhaltsteil ist jede Aspektzeile; nur Kategorien oder keine Zeilen → nicht geschrieben bzw. entfernt.
- Die Fixture `tests/fixtures/panda/html/grade_report.html` entsteht aus dem Sample `samples/rwce-bewertung/`:
  nur `table.user-grade` mit Aktionsmenüs, `row_`/`cat_`-IDs und allen Zeilenarten; Werte, Feedback, Kursnummer
  und die Nutzer-ID in den IDs durch erfundene ersetzt, ohne Skripte, unter 64 KiB, Eintrag in `herkunft.json` (Fixture-Vertrag
  `test_fixtures_clean.py`). Eigene Noten und Daten Dritter gelangen nicht ins Repository.

### 6.6 Zeitpunkt des Schreibens

Der PANDA-Lauf rendert Kurs- und Aktivitätstexte beim Lesen eines Kurses und hält sie im Speicher. Nach dem
Terminschritt (`write_panda`) schreibt er je vollständig gelesenem Kurs `instructions.md` (Kurs, Aktivitäten) und
`grades.md`; Fristen kommen aus dem dann gültigen Terminbestand des Kurses (bei gesperrtem Bestand der letzte
gültige). `events.md` schreibt der Terminschritt selbst. Ein unvollständiger Kurs behält seine Dateien; Fristen
in Aktivitätsdateien können dann bis zum nächsten vollständigen Lauf hinter `events.md` zurückliegen.

## 7. Abgabeordner

- Nichts unter `submissions/` wird umbenannt, verändert oder gelöscht (D13). Der Lauf legt nur leere Ordner an.
- Für jedes `assign` eines vollständig gelesenen Kurses, ohne Eintrag in `manifest.submissions` (in dieser
  Reihenfolge):
  1. Existiert `submission_courses.<course>`, ist er der Kursordner, sonst
     `submissions/<semester>/<kursname>` (§5.2.1) mit Eindeutigkeit nach §5.3; ein vorhandener gleichnamiger
     Ordner wird übernommen, wenn ihn kein anderer Eintrag in `submission_courses` hält; dann eintragen.
  2. Aktivitätsordner `<safe_name(name)>` darin, Eindeutigkeit nach §5.3 mit allen Pfaden aus
     `manifest.submissions` in diesem Kursordner als belegt. Ein vorhandener gleichnamiger Ordner (z. B. vom Nutzer
     angelegt) wird nur übernommen, wenn ihn kein anderer `submissions`-Eintrag hält; sonst Zähler
     (`Exercise 01 (2)` für eine zweite Aufgabe gleichen Namens, Review M2). Ein gleichnamiger Nicht-Ordner zählt
     als belegt.
  3. Pfad in `manifest.submissions.<cmid>` eintragen.
- Mit Eintrag: existiert der Pfad, nichts; fehlt er (vom Nutzer gelöscht oder umbenannt), wird er an derselben
  Stelle leer neu angelegt (wie heute beim fehlenden Suffixtreffer). Der Name folgt späteren Umbenennungen der
  Aktivität nicht.
- Bestehende Ordner mit ID-Suffix übernimmt einmalig die Migration (§8.2); danach sucht kein Code mehr nach
  Suffixen. Neue Aktivitäten eines Kurses mit altem Kursordner landen in diesem Ordner (Name mit Suffix bleibt).

## 8. Migration

### 8.1 Auslöser und Ort

- `panda-sync` (nicht `--dry-run`) migriert nach Sperre, Log und `run_start`, vor Zugangsdaten und Requests,
  unabhängig von Quelle und Kursauswahl, wenn `state/migration.json` existiert (fortsetzen) oder
  `state/state.json` die Version 1 trägt (neu planen). Version 2 ohne Journal: nichts. Fehlt `state.json`:
  nichts (§5.5). Jede andere Version oder ein ungültiger v1-State: Exit 4 `migration_failed`, nichts geändert.
- `--dry-run` mit ausstehender Migration plant nur, loggt `metric=migration_operations` und endet mit Exit 4
  `migration_pending` vor jedem Request. Der Operator sieht so den Umfang, bevor er schreibend startet.
- **Sperren vor der Planung** (Review L2): Der Sync hält wie jeder Lauf `state/.storage.lock`. Existiert
  `state/.sperre`, nimmt er sie vor dem Lesen des Bestands zusätzlich (gleiche Wartezeit von 10 min, sonst Exit 4
  `storage_blocked`), weil ein alter Kodierdienst mitten in einer Übernahme sein könnte. Erst dann plant er. Er hält
  beide bis zum Ende der Migration und löscht `.sperre` danach, solange er sie noch hält. Das ist neben dem Journal
  der einzige Zugriff auf einen alten Namen außerhalb des Migrationscodes.
- Der Kodierdienst migriert nie `data/` oder `state.json`. Findet er ein Journal oder State-Version 1, loggt er
  einmal `step=migration_pending` (Stufe `info`) und wartet im normalen Takt, ohne Fehlerzählung.

### 8.2 Plan (nur lesend)

Eingabe: `state.json` v1, Verzeichnisbaum unter `data/` und `submissions/`, Inhalte der Adapterdateien. Ergebnis
ist eine Liste von Operationen und der neue State v2 (mit Manifest):

| alt | Operation |
|---|---|
| Ordner `…__<courseid>`, `NN_…__s<id>`, `NN_…__m<cmid>` | umbenennen nach §5.2; Kursname nach §5.2.1 aus `kurs.json` (`fullname`, `shortname`), Aktivität aus `aktivitaet.json` `name`, sonst aus dem alten Namen ohne `NN_` und Suffix |
| `allgemein/`, `unzugeordnet/`, `ankuendigungen/`, `eigene_abgabe/` | umbenennen nach §3.1 |
| `<datum>__d<id>.md` und `<datum>__d<id>/` | umbenennen zu `<stamm>.md` bzw. `<stamm>/` nach §5.2; Titel aus der ersten Zeile `## …` der Datei, sonst `announcement` |
| `video.mp4` (Eintrag mit Quellpfad `vimp/m<cmid>`), `youtube__<id>.mp4` | umbenennen nach §5.2 |
| jede Datei mit `files`-Eintrag und jedes Segment darüber | `safe_name` je Segment, Eindeutigkeit §5.3, Pfadlänge §5.6 |
| `anweisung.md` | `instructions.md`, Inhalt unverändert; leer nach §6.1 → löschen |
| Abschnitts-`anweisungen.md` | `instructions.md` im Abschnitt, Inhalt unverändert; leer → löschen |
| Kurs-`anweisungen.md` | löschen (nur Überschrift, B7) |
| `kurs.json`, `aktivitaet.json` | Inhalt ins Manifest, dann löschen |
| `bewertung.json` | Werte nach der Menütextregel unten bereinigen; bleibt ein `grade` ungleich leer und „-“, nach `grade_items.<course>.cm-<cmid>` (`kind` `item`, `cmid`, `name` aus `aktivitaet.json`, `values`); `feedback.md` bleibt als Datei; dann löschen |
| `termine.json`, `stundenplan.json`, `state/termine/*.json` | nach §3.5 und §3.6 umschreiben, unter neuem Namen schreiben, alte Datei löschen |
| `state/teile/<k>.teil` | `state/parts/<k>.part` |
| `submissions/<sem>/<x>__<cid>/<y>__m<cmid>/` | nur lesen: `submissions.<cmid>`, `submission_courses.<cid>` |
| alles andere | unverändert; Anzahl im Log (`count`) |

- **Menütext in alten Werten** (B5, Review L2): Endet ein Wert aus `bewertung.json` nach Zusammenfassen des
  Leerraums auf ` Aktionen Bewertungsanalyse` oder ` Actions Grade analysis`, oder ist er genau einer dieser
  Texte, wird dieser Teil entfernt. Andere Werte bleiben unverändert.
- Neue Pfade aller Einträge von `files`, `parts`, `encoding_jobs.copies` und `courses.pfad` entstehen aus derselben
  Segmentabbildung. Schlüssel, `sha256`, `source_identity`, `source_content_sha256` bleiben (B3).
- **Fehlende Quellen** (Review M3): Umbenennungen plant die Migration nur für Einträge, die auf der Platte
  existieren. Für State-Einträge ohne Datei (`files` mit fehlender Datei, Ziele offener Aufträge, die noch nicht
  kodiert sind, Teile ohne `.teil`) schreibt sie nur den Pfad im State um und behält den Eintrag. Grund: Ziele
  offener Aufträge fehlen regulär, bis der Dienst übernimmt; ein verworfener Eintrag würde Auftrag und Kopien
  verwaisen lassen. Eine fehlende Datei mit Eintrag stellt der nächste Lauf wie heute aus der Quelle wieder her
  (spec §5.2), unter dem neuen Pfad. Ein Teileintrag ohne `.teil` wird wie heute beim nächsten Abruf verworfen.
- Jeder Zielpfad hält die Grenzen aus §5.6 ein; zu lange Altpfade (B13) werden dabei gekürzt, durch Umbenennen.
  Unbekannte Einträge und vorhandene Abgabeordner bleiben, auch wenn sie zu lang sind.
- **Vorprüfung** (Review M3), vor dem Schreiben des Journals, ohne Änderung: jede Quelle einer Umbenennung existiert
  und ist kein Symlink; jeder Zielname ist im Elternordner eindeutig nach §5.3, auch gegenüber Einträgen, die
  bleiben; jedes Ziel existiert nicht oder ist selbst Quelle einer Umbenennung im selben Elternordner; kein Eintrag
  `.tmp-move-*` existiert; jeder Zielpfad hält §5.6 ein; `submissions/` wird nur gelesen. Jeder Verstoß → Exit 4
  `migration_failed` mit `step=migration_plan`, nichts geändert, kein Journal.
- `events.md` und `grades.md` entstehen nicht in der Migration, sondern im nächsten vollständigen Kurslauf.

### 8.3 Journal und Reihenfolge

1. `state/migration.json` atomar schreiben: `{"version": 1, "operations": [...], "state": <state v2>}`. Der neue
   State steht im Journal, damit ein Wiederaufsetzen nicht einen halb umbenannten Baum neu planen muss. Jede
   Umbenennung trägt `from`, `tmp` (`.tmp-move-<index>`), `to` und `ino` der Quelle, erhoben in der Vorprüfung
   (`lstat`, Review M5). `st_dev` steht nicht im Journal, weil es sich nach einem Neustart des Hosts ändern kann
   (Review L5).
2. Umbenennungen je Elternordner, Elternordner von unten nach oben (tiefste zuerst), damit jede Quelle beim
   Ausführen unter ihrem alten Elternpfad liegt. Je Elternordner zweiphasig (Review M3): erst jede Quelle nach
   `<eltern>/.tmp-move-<index>` (Index der Operation im Journal), dann jedes `.tmp-move-<index>` an sein Ziel.
   Ketten und Zyklen (`a` → `b`, `b` → `a`, auch Fälle nur in Groß-/Kleinschreibung) lösen sich so ohne Sonderfall.
   Phase 2 eines Ordners beginnt erst, wenn Phase 1 für alle Operationen dieses Ordners erledigt ist.
3. Umschreiben der Terminbestände (Daten und `state/events/`), Verschieben der Teile.
4. `state.json` v2 atomar schreiben.
5. Löschen (`kurs.json`, `aktivitaet.json`, `bewertung.json`, leere Markdown-Dateien, leere alte Ordner
   `state/teile/`, `state/termine/`), alte Sperrdatei löschen.
6. Journal löschen; `migration_end` mit `metric=migration_operations`.

**Stand einer Umbenennung** (Review M5, M6, L5): Beim Ausführen und beim Wiederaufsetzen bestimmt der Lauf den
Stand der Operationen von oben nach unten (flache Pfade zuerst), nicht über Namen:

1. Ist eine Umbenennung eines Vorfahren (deren `from` ein echter Präfix des eigenen `from` ist) in Phase 2 offen
   oder erledigt, gilt die Operation als erledigt. Das ist gültig, weil von unten nach oben ausgeführt wird: Phase 1
   eines Elternordners beginnt erst, wenn alle Operationen darunter erledigt sind. Die Pfade der Kinder unter dem
   alten Elternpfad müssen dann nicht mehr existieren.
2. Sonst entscheidet, wo das Objekt mit dem `ino` aus dem Journal liegt (`lstat` auf `from`, `tmp`, `to`): unter
   `from` → Phase 1 offen; unter `tmp` → Phase 2 offen; unter `to` → erledigt; an keiner der drei Stellen →
   `migration_failed`. Verglichen wird nur `ino`. Zusätzlich muss das gefundene Objekt dasselbe `st_dev` haben wie
   sein Elternordner zum Zeitpunkt der Prüfung, sonst `migration_failed` (Mount-Grenze, der Inode wäre nicht
   vergleichbar).

Ein anderes Objekt unter einem dieser Namen (in einem Zyklus liegt unter `to` zunächst die Quelle einer anderen
Operation) ist für diese Operation bedeutungslos. Der Inode bleibt bei `rename` im selben Dateisystem erhalten, und
bis zum Ende von Schritt 2 löscht die Migration nichts, sodass kein Inode neu vergeben wird.

**Nie auf einen vorhandenen Pfad:** Jede Umbenennung in `data/` und `state/` (Migration und §5.4) nutzt
`renameat2` mit `RENAME_NOREPLACE` (Linux, über `ctypes` aus der glibc). Ist das Ziel belegt, schlägt sie fehl, und
nichts wird überschrieben. Fehlt `renameat2` (Symbol oder `ENOSYS`, `EINVAL` des Dateisystems), prüft der Lauf das
Ziel mit `lstat` und benennt erst dann mit `os.rename` um; das ist unter der exklusiven Ablagesperre ausreichend,
weil kein anderer Prozess der Anwendung in diesem Moment schreibt. Ein belegtes Ziel ergibt `migration_failed`
(bzw. `path_invalid` in §5.4).

Umschreiben gilt als erledigt, wenn das Ziel gültig v2 ist; Löschen, wenn der Pfad fehlt. Jeder andere Zustand
endet mit Exit 4 `migration_failed` und dem Index der Operation in `count`; das
Journal bleibt, jeder weitere Lauf endet ebenso, bis der Operator den Fall geklärt hat (README). Ein Abbruch
(Signal, Absturz) zwischen zwei Operationen, zwischen den Phasen oder nach einem Schritt wird beim nächsten Lauf
fortgesetzt. Es gibt keine Kopie und keinen
Neudownload; ein Lauf, der die Migration abschließt, setzt danach normal fort.

### 8.4 Kodierdienst und Aufträge

- Offene Aufträge bleiben: `encoding_jobs` erhält neue Schlüsselnamen und Zielpfade, die Rohdateien liegen unter
  `state/parts/` mit demselben Schlüssel und SHA-256. Der nächste Takt des neuen Dienstes kodiert sie an das neue
  Ziel (§5.4).
- `encoding-service.json`: Der neue Dienst migriert beim Start seinen Dienststand selbst (einziger Schreiber, B12).
  Er hält `.encoding-service.lock`; fehlt die neue Datei und existiert `kodierdienst.json`, nimmt er zusätzlich
  `.kodierdienst.sperre` (wartet, solange ein alter Dienst sie hält; Review L2). Erst dann liest er die alte
  Datei; ist sie gültig v1, schreibt er sie nach §3.4 um (Epoche, Zähler, noch nicht gemeldete Verwerfungen
  bleiben), loggt `service_state_migrated`, löscht `kodierdienst.json` und, solange er sie hält, die alte
  Sperrdatei, dann gibt er sie frei. Ungültig → neue Epoche wie heute (D78). Der Sync liest nur den neuen Namen; fehlt er,
  gilt der Dienst als fehlend (`encoding_service_missing` bei offenen Aufträgen).

### 8.5 Rückweg und alte Leser

- Neue Dateien tragen Version 2 (`state.json`, `events.json`, `timetable.json`, `encoding-service.json`,
  Regeldatei). Alte Leser scheitern daran vor jedem Schreiben (B9): alter Sync nach dem Login, alter Dienst ohne
  Übernahme oder Verwerfen. Neue Leser lehnen Version 1 außerhalb der Migration ab.
- Kein automatischer Downgrade. Rückweg nur über eine vorherige Sicherung von `state/` und `data/`, beide
  gemeinsam zurückgespielt (README).
- Der Migrationscode liest alte Namen nur für diesen Umstieg. Rückbau, sobald der Root den migrierten Stand des
  Nutzer-Deployments belegt hat (Vorschlag: mit Paket 5, D85).

### 8.6 Syncthing

Syncthing sieht jede Umbenennung als Löschen plus Anlegen; gleiche Blöcke verwendet es wieder, große Dateien werden
in der Regel nicht erneut übertragen. Die Migration erzeugt einmalig viele solche Änderungen. Hingenommen; das README
nennt es zusammen mit dem Hinweis, den Ordner auf dem Server als „Send Only“ einzurichten, damit Umbenennungen
oder Löschungen auf einem Gerät nicht in die Ablage zurückwandern.

## 9. Rückbau der Umstiegssperren (D77)

Voraussetzung: Der Root hat belegt, dass das Nutzer-Deployment mit 2b läuft (ein Lauf ohne `env_renamed` und
`directory_renamed`, Override mit `/srv/panda/submissions`). Dann entfallen: die Durchreichung von
`PANDA_QUELLE`/`PANDA_KURS` in `compose.yaml`, die Prüfung in `panda-start`, die Prüfung auf einen Eintrag
`abgaben` in `_directories_ready`, die Codes `env_renamed` und `directory_renamed`, die `[[keep]]`-Einträge dafür
in `scripts/dev/english_contracts.toml`, die Sätze dazu in spec §6 und die Tests EC5 (Sperrteil) und EC9 aus 2b.
Danach ignoriert der Sync beide Namen. Ohne den Beleg bleibt der Rückbau aus und der Schritt entfällt (§11).

## 10. Pflichten → Tests (Test zuerst)

Δ0 wie in AP A §4 (kein Request). Neue Testdateien: `tests/storage/test_manifest.py`,
`tests/storage/test_migration.py`, `tests/output/test_views.py`, Helfer `tests/helpers/legacy_storage.py`
(synthetischer Altbestand). Der 2b-Snapshot `tests/fixtures/golden/storage-dbfee4f.json` (EC15) wird durch
`storage-readability.json` ersetzt; EC13 und EC15 gelten danach in der Form von RD3 und RD8.

| # | Pflicht | Test (Datei) | Erwartung |
|---|---|---|---|
| RD1 | `safe_name` | `storage/test_paths.py` | jede Zeile aus §5.1: `a: b` → `a - b`, `10:15` → `10-15`, `x?` → `x`, `"q"` → `'q'`, `CON`, `con.txt`, `COM1`, `LPT9`, `COM¹` → `_`, `x. ` → `x`, `.x` → `x`, NFD → NFC, leer → `unnamed`, 4-Byte-Zeichen an der 120-Byte-Grenze, Endung bleibt; idempotent (Hypothesis über beliebige Texte: Ergebnis gültig nach dem Prüfer unten) |
| RD2 | Eindeutigkeit | `storage/test_paths.py`, `media/test_folders.py` | `Tutorial 1`/`tutorial 1` → ` (2)` für die größere ID, unabhängig von der Eingabereihenfolge; `general`, `announcements`, `instructions.md` belegt; `Sheet.pdf`/`sheet.pdf` → `~<hash>` |
| RD3 | Layout ohne IDs, plattformsicher | `test_storage_golden.py` (Snapshot `storage-readability.json`) | Fixture-Läufe PANDA, PAUL, Uni-Web in leere Wurzel: Pfade und Schlüssel gleich dem Snapshot; Prüfer für jedes Segment unter `data/` und `submissions/`: keine verbotenen Zeichen, kein reservierter Stamm, kein Punkt oder Leerzeichen am Ende, ≤ 120 Byte, Dateipfad ≤ 200 und Ordnerpfad ≤ 160 UTF-16-Einheiten, Ordnersegment ≤ 64, keine Geschwister gleich nach `casefold`/NFC, kein Muster `__[a-z]?[0-9]+` am Ende; keine `kurs.json`, `aktivitaet.json`, `bewertung.json`, keine deutschen Dateinamen aus §3.1; Ordnerpfad ≤ 160 gilt ohne Ausnahme auch für `my-submission/` (Review L1) |
| RD4 | Manifest | `storage/test_manifest.py`, `sources/panda/test_writing.py` | jeder Kurs, Abschnitt, jede Aktivität, Ankündigung und jeder Abgabeordner hat einen Eintrag mit existierendem Pfad; Schema wie §4, unbekannte Schlüssel → `ValueError`; zweiter Lauf: `state.json` und `data/` bytegleich |
| RD5 | Umbenennen über das Manifest | `sources/panda/test_writing.py`, `sources/panda/test_run_panda.py` | neuer Titel, neue Position, anderer Abschnitt, anderes Semester → verschoben, 0 Downloads, SHA-256 gleich; Tausch zweier gleichnamiger Aktivitäten über `.tmp-move-*`; Abbruch zwischen den Phasen → nächster Lauf vollendet; fremder Eintrag am Ziel → `path_invalid`, nichts verschoben; neues Element mit gleichem `NN` und Namen wie ein verschwundener Manifest-Eintrag → ` (2)`, der Ordner des verschwundenen bleibt unberührt und wird nicht übernommen; vorhandener gleichnamiger Ordner, den ein anderer Eintrag hält, wird nie übernommen (Review M2) |
| RD6 | ohne State | `sources/panda/test_run_panda.py` | leerer State, vorhandener deterministischer Baum → übernommen, keine Verschiebung, Dateien neu geladen; Ordner mit ID-Suffix unberührt |
| RD7 | Videos | `media/test_encoding.py`, `media/test_encoding_service.py`, `sources/panda/test_run_panda.py` | ViMP und YouTube als `<besitzer>.mp4`, zwei YouTube-Videos in einem Ordner → ` (2)` nach Video-ID; Aktivität umbenannt → Datei umbenannt, kein Download, kein neuer Auftrag; offener Auftrag (Hauptziel und Kopie) folgt, Dienst übernimmt an den neuen Pfad |
| RD8 | State v2 | `storage/test_state.py` | geschriebene Schlüssel = Tabelle §3.3 (Mengenvergleich); `version` 2; Version 1 und 3 → `ValueError` außerhalb der Migration |
| RD9 | Dienststand v2 | `media/test_encoding_service.py` | Schlüssel nach §3.4; v1-Datei → beim Start umgeschrieben, Epoche, `next_number`, `discarded` erhalten, alte Datei und Sperrdatei weg, `service_state_migrated`; ungültig → neue Epoche; Journal oder State v1 → `migration_pending`, keine Übernahme, kein Fehlerzähler |
| RD10 | Termine v2 | `events/test_model.py`, `events/test_ids.py`, `events/test_store.py` | Felder und Werte nach §3.5, IDs nach §3.6, `version` 2; v1 → `ValueError` (Bestand `locked`); Abbildung alter IDs bijektiv |
| RD11 | Regeldatei v2 | `deadlines/test_rule_file.py`, `sources/test_uni_web_source.py` | `config/deadline-rules.yaml` aus dem Checkout gültig, Ergebnisse gleich wie vor der Umstellung (Termine nach §3.6 abgebildet); Version 1 → `rules_invalid` |
| RD12 | Migrationsprobe | `storage/test_migration.py` mit `helpers/legacy_storage.py` | Altbestand im Format e9265a8 (Kurs mit Abschnitt, Unterabschnitt, Aktivitäten, `video.mp4` mit Eintrag, `youtube__<id>.mp4`, offener Auftrag mit Kopie, unvollständiges Teil, Ankündigungen mit Anhangordner, `bewertung.json` mit Menütext, `feedback.md`, `eigene_abgabe/`, Namen mit `:`, `?`, Punkt am Ende, ein Pfad über 200 Einheiten, `allgemein/`, `unzugeordnet/`, `state/termine/`, `kodierdienst.json`, alte Abgabeordner) → Baum und State gleich dem Erwartungsbild; jede Datei mit gleichem Inode und SHA-256; alle Pfade in `files`, `parts`, `copies`, Manifest existieren; Abgabebaum unverändert (Hash vor = nach); Δ0; danach normaler Fixture-Lauf mit 0 Downloads und 0 neuen Aufträgen. Gegenprobe: Pfadformen und State-Schlüssel des Helfers gleich dem 2b-Snapshot `storage-dbfee4f.json` |
| RD13 | idempotent, wiederaufnehmbar | `storage/test_migration.py` | Fehlerinjektion nach jeder Operation k → nächster Lauf → gleiches Endbild; zweiter Lauf nach Abschluss ändert nichts; Journal am Ende entfernt; Zyklus `a` ↔ `b` und Kette `a` → `b` → `c` im selben Ordner mit Fehlerinjektion vor und nach jeder einzelnen Umbenennung beider Phasen sowie nach Schritt 2, 3, 4 und 5 → Fortsetzung bis zum gleichen Endbild, jede Datei mit gleichem Inode und Inhalt, nie `migration_failed` (Review M5); Abbruch nach Phase 2 bzw. nach Phase 1 der Umbenennung eines Elternordners mit umbenannten Kindern (Kurs und Abschnitt mit Aktivitäten) → Kinder gelten über die Vorfahrenregel als erledigt, Fortsetzung ohne `migration_failed` (Review M6); geändertes `st_dev` von `data/` zwischen Abbruch und Fortsetzung (simuliert, gleicher Inode) → Fortsetzung gelingt (Review L5) |
| RD14 | Konflikt, Dry-run | `storage/test_migration.py`, `test_cli.py` | Quelle und Ziel vorhanden → Exit 4 `migration_failed`, `count` = Index, nichts weiter geändert, Journal bleibt, Folgelauf ebenso; Planungskonflikt → nichts geändert; `--dry-run` mit v1 → Exit 4 `migration_pending`, Baum-Hash gleich, Δ0; unbekannte Version → Exit 4; Vorprüfung ohne Änderung und ohne Journal bei: Ziel von einem bleibenden Eintrag belegt, Zielnamen gleich nur nach `casefold`, Quelle ist Symlink, `.tmp-move-*` vorhanden, Ziel über §5.6; fehlende Datei mit `files`-Eintrag und noch nicht kodiertes Ziel eines offenen Auftrags → nur State-Pfad umgeschrieben, kein Fehler; Zyklus `a` ↔ `b` und reiner Wechsel der Schreibweise gelingen zweiphasig; Abbruch zwischen Phase 1 und 2 → Fortsetzung (Review M3); Objekt aus dem Journal an keiner der drei Stellen → `migration_failed`, nichts verschoben; fremdes Objekt unter `to` vor Phase 2 → `migration_failed`, fremdes Objekt bleibt bytegleich; `renameat2` nicht verfügbar (simuliert) → Prüfweg mit `lstat`, gleiches Ergebnis; kein Aufruf ersetzt je einen vorhandenen Pfad (Spion auf der Umbenennfunktion) |
| RD15 | alte Sperre | `storage/test_migration.py` | gehaltene `.sperre` (zweiter Prozess) → Migration wartet bis zur Freigabe, danach `.sperre` gelöscht |
| RD16 | Leer-Regel | `output/test_views.py`, `sources/panda/test_writing.py` | nur Leerraum, nur Überschrift, nur Überschriften, nur Rahmen → keine Datei; vorhandene Datei wird leer → entfernt im vollständigen Kurslauf, bleibt bei unvollständigem; `feedback.md` bleibt (D40); Zeile nur „[Link entfernt]“ entfällt, Beschriftung bleibt ohne Link |
| RD17 | Aktivitäts-`instructions.md` | `output/test_views.py`, `output/test_markdown.py`, `sources/panda/test_activities.py` | `vimp.html`: kein „Abschlussbedingungen“, keine Datumszeilen des Kopfs, Beschreibung erhalten; Titel, Art, PANDA-Link, Fristen aus Terminen mit `activity`, Bewertung, Abgabestatus nur erlaubte Zeilen; Überschrift gleich Titel einmal; `resource` ohne Text → keine Datei |
| RD18 | Kurs-`instructions.md` | `output/test_views.py`, `sources/panda/test_writing.py` | `kurs_unterabschnitte_rekonstruiert.html`: Kursname, Link, Abschnittstexte und Labels in Reihenfolge, Unterabschnitte `###`; Abschnitt ohne Text fehlt; keine Abschnittsdatei; alte Abschnittsdatei nach vollständigem Lauf entfernt |
| RD19 | `grades.md` | `output/test_views.py`, `sources/panda/test_grades.py` | aus `grade_report.html`: alle Zeilen in Tabellenreihenfolge mit Art; keine Zelle enthält „Aktionen“ oder „Bewertungsanalyse“; Feedbackabschnitt; Manifest-Bewertung ohne P13-Zeile unter „Nicht mehr in PANDA angezeigt“; nur Kategorien → keine Datei; Erhalt jeder Zeile (Review H1): zweiter Lauf mit einer Fixture-Variante ohne eine Kategorie, einen manuellen und einen berechneten Aspekt und eine Aktivität → alle vier samt Werten und Feedback unter „Nicht mehr in PANDA angezeigt“; Zeile jetzt mit „-“ → gespeicherter Wert bleibt; neuer Wert überschreibt; `cm-<cmid>` aus dem Altbestand wird beim Lesen der Zeile mit dieser cmid zusammengeführt und entfernt |
| RD20 | Parserkorrektur | `sources/panda/test_grades.py` | `grade` der beiden Testzeilen = Zahlwert ohne Menütext; „-“ → unbewertet, kein `grade` im Manifest, keine Bewertung in `instructions.md`; Posten-IDs `item-<id>` und `category-<id>` aus `row_`/`cat_`; die Nutzer-ID der Fixture steht nirgends im State; Zeile ohne Posten-ID → `grade_unknown`; Elternkategorie aus den `cat_`-Klassen; Menütextregel für Altwerte (`8,50 Aktionen Bewertungsanalyse` → `8,50`, `- Aktionen Bewertungsanalyse` → kein Eintrag, `Actions Grade analysis` ebenso) |
| RD21 | `events.md` | `output/test_views.py`, `events/test_store.py` | eine Zeile je Termin in `events.json`-Reihenfolge; `time-point`, `date`, Zeitraum, `unknown`, `ambiguous`, `cutoff-date-unclear`, `binding: false`; `\|` maskiert; ändert sich nur mit `events.json`; ohne Termine keine Datei |
| RD22 | Abgabeordner | `storage/test_storage.py`, `sources/panda/test_writing.py` | neues `assign` → `submissions/<sem>/<kurz>/<name>/`, ohne ID; vorhandener Altordner (Manifest) bleibt und wird nicht dupliziert; Kurs mit Altordner → neue Aktivität darin; gleichnamiger Nutzerordner übernommen; gleichnamige Datei → ` (2)`; jede Schreib-, Umbenenn- oder Löschoperation unter `submissions/` außer `mkdir` → `SubmissionsProtected`; zweite Aufgabe gleichen Namens im selben Kurs → `Exercise 01 (2)`, der Ordner der ersten wird nicht übernommen; Kursordner nach §5.2.1 (Review M2) |
| RD23 | PAUL-Zuordnung | `sources/test_paul_source.py` | Zuordnung über `manifest.courses` statt `kurs.json`; gleiches Ergebnis wie vorher für die Fixture; zwei Treffer → `open` |
| RD24 | keine neuen Requests | `sources/panda/test_run_panda.py`, `sources/test_paul_source.py` | Requests je Regel in den Fixture-Läufen gleich der Basis vor Paket 4 |
| RD25 | Secrets | `sources/panda/test_writing.py` | synthetisches Secret in Aktivitätsname, Ankündigungsbetreff, Bewertungsfeedback und Abschnittstext → in keinem Pfad, nicht im Manifest, in keiner erzeugten Datei (S3) |
| RD26 | Rückbau D77 | `test_start_sync.py`, `test_cli.py`, `test_compose_contract.py`, `test_contract_docs.py` | gesetztes `PANDA_QUELLE` → normaler Start; Wurzel mit `abgaben` → normaler Lauf; `compose.yaml` ohne die zwei Variablen; Katalog ohne `env_renamed`, `directory_renamed`, mit `migration_pending`, `migration_failed` (EC4) |
| RD27 | Doku | Schritt 8 | README nennt neues Layout, „Send Only“, Präfixgrenze für den Syncthing-Ordner auf dem Gerät, Syncthing-Hinweis, Migration mit Sicherung und Dry-run, Konfliktfall; `git diff --check` sauber |
| RD28 | Pfadlänge | `storage/test_paths.py`, `sources/panda/test_writing.py`, `media/test_folders.py` | Dateipfad mit genau 200 Einheiten bleibt, mit 201 gekürzt; Zählung in UTF-16 (`ä` 1, Emoji 2); Endung und `NN ` bleiben; Form `<anfang>~<8 hex><endung>` mit Hash über den vollen Namen; Ordnerpfad > 160 und Ordnersegment > 64 gekürzt; Reserve: schlimmster Fall aus §5.6 (`unassigned`, Kurs, Abschnitt und Unterabschnitt je 100 Zeichen) → jede Ebene ≥ 16, Aktivität und Datei gespeichert; zwei Geschwister mit gleichem langem Anfang → verschiedene Hashes; Ergebnis abhängig nur vom vollen Namen (Basisname und IDs gleichnamiger Geschwister, §5.3) und vom Elternpfad, unabhängig von anderen Geschwistern, Kindern und Reihenfolge (§5.6); zweiter Lauf gleich; kürzerer Elternname → Kind wird wieder länger (Umbenennen, kein Download); `mod_folder`-Unterordner ohne Platz → `path_invalid`, Bereich unvollständig, Δ Dateien 0; vorhandener zu langer Abgabeordner bleibt; Ankündigung mit langem Titel: Stamm einmal gekürzt (≤ 64), `.md` und Anhangordner tragen denselben Stamm, zwei lange gleich beginnende Titel → verschiedene Stämme (Review M1); Ordner mit Punkt (`Version 1.2`) erhält Zähler und Kürzung am Ende, keine Endung; schlimmster Fall aus §5.6 einschließlich `my-submission` ≤ 160 |
| RD29 | Kursname (D93) | `storage/test_paths.py`, `sources/panda/test_writing.py` | `L.079.05704 Real World Crypto Engineering(in English)` → `Real World Crypto Engineering`; `L.079.05800.SS24 - Program Analysis` → `Program Analysis`; `L.079.05704/L.079.05705 X` → `X`; `Seminar X (auf Deutsch)`, `Y (in German)`, `Z (Englisch)` → ohne Zusatz; `Analysis (Part 2)` bleibt; `L.079.05704 (in English)` → Kurzname; Name über 64 Einheiten → gekürzt mit Hash; zwei Kurse gleichen Namens im Semester → ` (2)` nach Kurs-ID; geänderter `fullname` → Ordner verschoben, kein Download; PAUL-Zuordnung über `shortname` unverändert |

**Docker-Abnahme** (Root, ohne Uni- und YouTube-Verkehr): Image bauen; Testwurzel aus `legacy_storage.py` als
Bind; `docker compose run --rm sync --dry-run` → Exit 4 `migration_pending`, Baum unverändert;
`docker compose up -d encode-videos` mit v1-State → `migration_pending` im Dienstlog, keine Übernahme; ein
schreibender Lauf ohne Netz (`--source uni-web`, Netzfehler erwartet) → Migration abgeschlossen vor dem
Netzfehler, Dienst kodiert danach den offenen Auftrag an das neue Ziel; Windows-Gegenprobe: Baum per Syncthing
oder Kopie auf ein NTFS-Laufwerk ohne Fehler (Operator, optional im Pilot).

## 11. Schritte (Test zuerst; je Schritt ein Conventional Commit)

Basis: `main` nach Paket 2b und Paket 3; Worktree und Branch `feat/readability`.

| # | Schritt | Prüfung → erwartet |
|---|---|---|
| 0 | Dieses Doku-Delta → unabhängiges Review → Freigabe nach D71; `docs: specify readable storage` | Review freigabefähig; `git diff --check` sauber |
| 1 | `feat(storage): build platform-safe names` (RD1, RD2, RD28 Einheiten) | `uv run pytest tests/storage/test_paths.py tests/media/test_folders.py -q` grün |
| 2 | `fix(panda): strip action menus from grade cells` mit Fixture (RD20) | `uv run pytest tests/sources/panda/test_grades.py tests/sources/panda/test_fixtures_clean.py -q` grün |
| 3 | `refactor!: rename state, event and rule schemas to English` (RD8, RD10, RD11, Teil RD9 ohne Migration; §3.2–§3.8; Regeldatei umgeschrieben); Layout noch alt | volle Suite grün; EC15-Snapshot nur in State-Schlüsseln und Terminwerten geändert |
| 4 | `feat!: store courses without IDs using a manifest` (RD3–RD7, RD22–RD25, RD28, RD29; Snapshot `storage-readability.json`) | volle Suite grün; RD24 Requests unverändert |
| 5 | `feat: write readable instructions, events and grades` (RD16–RD19, RD21) | `uv run pytest tests/output tests/sources/panda -q` grün |
| 6 | `feat: migrate existing storage in one step` (RD12–RD15, Rest RD9) | `uv run pytest tests/storage/test_migration.py tests/media/test_encoding_service.py tests/test_cli.py -q` grün |
| 7 | `revert: remove the switch-over guards of D77` (RD26), nur mit Beleg nach §9; sonst entfällt der Schritt und F-B bleibt offen | `uv run pytest tests/test_start_sync.py tests/test_cli.py tests/test_compose_contract.py tests/test_contract_docs.py -q` grün |
| 8 | `docs: describe the readable storage layout` (RD27): README (Layout, Syncthing „Send Only“, Präfixgrenze 58 Einheiten, Migration, Sicherung, Konflikt), spec mechanisch nach §13, `.local/agents/followup-lesbarkeit.md` danach löschen | `git diff --check` sauber; `check-contracts` 0 |
| 9 | Abnahme: volle Suite, Docker-Abnahme (§10), unabhängiges Code-Review (D71), Migrationshinweis an den Nutzer | §15 |

## 12. Risiken

| Risiko | Gegenmaßnahme |
|---|---|
| Migration bricht mitten im Baum ab | Journal mit vollständigem Plan und Ziel-State, idempotente Operationen, Fehlerinjektion je Operation (RD13) |
| Wiederaufsetzen in Ketten, Zyklen oder nach umbenanntem Elternordner verwechselt Objekte oder überschreibt | Stand je Umbenennung über Inode und Vorfahrenregel, nie Umbenennen auf einen vorhandenen Pfad (`RENAME_NOREPLACE`), Fehlerinjektion je Phase (RD13, RD14, Review M5) |
| Migration verliert oder lädt Daten neu | nur `rename`, keine Kopie; Inode- und SHA-Vergleich, 0 Downloads im Folgelauf (RD12); Adapterdateien erst nach `state.json` v2 gelöscht |
| Alter Kodierdienst übernimmt während der Migration | Migration hält zusätzlich `.sperre`; alter Dienst lädt v2 nicht (B9, RD15) |
| Neuer Dienst startet vor dem ersten Sync | wartet mit `migration_pending`, kein Fehlerzähler (RD9) |
| Name ändert sich ständig (Zähler, Reihenfolge) | Zähler nach Quell-ID, nicht nach HTML-Reihenfolge (RD2) |
| Kursname ändert sich in PANDA oder enthält eine unbekannte LV-Nummern- oder Sprachform | Ordner zieht um (kein Download, RD29); feste, getestete Muster; Rest bleibt im Namen und ist nur kosmetisch |
| Bewertungszeilen verschwinden aus P13 (D40) | `grade_items` je Posten-ID, Erhaltregel, eigener Abschnitt (RD19, Review H1) |
| Migration trifft unerwartete Zustände (fehlende Dateien, Ketten, Groß-/Kleinschreibung) | Vorprüfung ohne Änderung, nur vorhandene Quellen, zweiphasige Umbenennung (RD14, Review M3) |
| Tausch gleichnamiger Elemente blockiert | zweiphasig über `.tmp-move-<art><id>`, Abbruchrest wird gefunden (RD5) |
| Windows-Pfade über 260 Zeichen | harte Grenze 200/160 mit Kürzen und Reserve je Ebene (§5.6, RD28); README nennt die Präfixgrenze; Pilot prüft auf einem Windows-Gerät |
| Gekürzte Namen sind schwer lesbar | Kürzen nur über der Grenze, Anfang und `NN ` bleiben, voller Titel in `instructions.md`; Export zeigt wenige Fälle (B13) |
| Präfix auf dem Gerät länger als 58 Einheiten | README; kein Laufzeitschutz möglich (der Server kennt das Gerät nicht) |
| Fremde Einträge in `data/` oder `submissions/` kollidieren | zählen als belegt; Migration bricht vor jeder Änderung ab; Abgabeordner nur `mkdir` |
| Bewertung verschwindet aus der Sicht (D40) | Abschnitt „Nicht mehr in PANDA angezeigt“ (RD19) |
| Lesbare Dateien ändern sich bei jedem Lauf (Syncthing-Last) | keine Laufzeitwerte (Abrufzeit, „vergangen“, „Verbleibende Zeit“); RD4 zweiter Lauf bytegleich |
| UI-Text von PANDA ändert sich (Klassen) | Entfernliste aus Moodle 4.5 belegt (B7); Fixture `vimp.html`; neue Reste fallen im Pilot auf |
| Termin-IDs ändern sich für einen künftigen Kalender | einmalige bijektive Abbildung (§3.6); noch kein Consumer angebunden |
| Rückbau D77 zu früh | nur mit Beleg des Root (§9) |
| Snapshot aus 2b passt nicht mehr | bewusst ersetzt (§10); Gegenprobe des Helfers gegen den alten Snapshot (RD12) |

## 13. Ersetzte Aussagen

- spec §2 Garantie 6, §4, §4.1–§4.3, §3.2 (Dateinamen), §8 E15: in diesem Delta neu gefasst.
- spec §3.1, §5, §6, §7, §8 und `notes-from-spec.md` §8: alte Namen aus §3 (z. B. `state/teile/`, `.sperre`,
  `kodierdienst.json`, `quellinhalt_sha256`, `kodiert`, `zuordnung: offen`, `regeln`, `verbindlich: false`)
  ersetzt der Umsetzungscommit (Schritt 8) nach den Tabellen in §3; die D77-Sätze in §6 entfallen mit Schritt 7.
- spec §7.3 Fehlerkatalog: `migration_pending`, `migration_failed` hinzu; `env_renamed`, `directory_renamed`
  entfallen (Schritt 6 bzw. 7, EC4).
- README: Containerpfade-Tabelle (`state/`-Inhalt), PAUL-Zuordnung über `kurs.json`, Rückweg-Absatz.
- [english-contracts](english-contracts.md) §11 F-B: mit diesem Plan beantwortet (§9); EC13 und EC15 durch RD8 und
  RD3 ersetzt.
- AP-B, AP-C, AP-D, AP-E: Layout und Feldnamen gelten nach diesem Plan; die Pläne bleiben als Verlauf unverändert.

## 14. Offene Fragen

F11–F14 hat der Nutzer am 2026-11-04 beantwortet (D89–D92). Folgepaket: `events.md` für `general/` (D91).

| # | Frage | Empfehlung | bis zur Klärung |
|---|---|---|---|
| F-B (2b) | Umstiegssperren zurückbauen | mit Paket 4, Voraussetzung §9 | §11 Schritt 7 |

## 15. Definition of Done

- `uv run pytest -q` grün, ohne Netz; jede Zeile RD1–RD29 hat einen Test; Abgelehnt-Fälle mit Δ0.
- Migrationsprobe (RD12, RD13) grün; Docker-Abnahme aus §10 durch den Root.
- `check-contracts` 0 Befunde; Fehlerkatalog in spec §7.3 gleich dem Code (EC4).
- README und Spec beschreiben nur das neue Layout; alte Namen nur hier und in `decisions.md`; `git diff --check`
  sauber; Commits nach Conventional Commits über `.githooks/pre-commit`, ohne `--no-verify`.
- Unabhängiges Review (D71) ohne Befunde high oder critical.
- Migrationshinweis an den Nutzer: Sicherung von `state/` (und nach Wunsch `data/`), `--dry-run` zeigt den
  Umfang, dann `docker compose up -d`; Syncthing-Folgen (§8.6).

## Abschluss

### Auftrag und Basis

- **Auftrag:** Umsetzung dieses Plans durch einen Subagenten (Auftrag des Root 2026-11-05): Schritte 1–8 test
  zuerst, Abnahme §15 ohne Review-Gate, ohne Merge und ohne `pkg/readability/done`. Plan-Commit 0dd6690
  (`docs: define readable storage layout and migration`), Kopfhinweis zu repo-layout b85891b; Entscheidungen
  D81–D93. Zusatzpflicht aus dem Planreview (L6): Vorfahrenregel mit `Path.is_relative_to`, RD13-Fall mit
  Geschwisterordnern gleichen Namensanfangs.
- **Basis:** `main` b6b1465 (repo-layout gemerged); leichter Tag `pkg/readability/start` auf b6b1465, Branch
  `feat/readability`, Worktree `.local/agents/worktrees/readability`.

### Zuordnung der Planpfade (repo-layout §5.3, §8, §9)

| Plan | Umsetzung |
|---|---|
| `src/panda_sync/storage/{paths,state,storage,lock}.py`, neu `manifest.py`, `migration.py` | `packages/core/src/upb_sync_core/storage/…` |
| `src/panda_sync/output/markdown.py`, neu `views.py`; `events/` | `packages/core/src/upb_sync_core/output/…`, `…/events/…` |
| `src/panda_sync/media/download.py`, `encoding.py` | `packages/core/src/upb_sync_core/media/…` |
| `src/panda_sync/media/{folders,sync,job}.py`, `sources/`, `deadlines/`, `cli.py` | `services/sync/src/upb_sync/…` |
| `src/panda_sync/media/encoding_service.py` | `services/encode-videos/src/upb_sync_encode_videos/encoding_service.py` |
| `config/deadline-rules.yaml` | `services/sync/config/deadline-rules.yaml` |
| `tests/storage/test_{paths,manifest,migration,state,storage}.py`, `tests/output/test_views.py`, `tests/events/…` | `packages/core/tests/…` |
| `tests/media/test_folders.py`, `tests/sources/…`, `test_cli.py`, `test_storage_golden.py` | `services/sync/tests/…` |
| `tests/media/test_encoding_service.py` | `services/encode-videos/tests/test_encoding_service.py` |
| RD7 (Sync und Kodierdienst zusammen) | `tests/media/test_video_names.py` (repo-layout §8) |
| `tests/helpers/legacy_storage.py`, `helpers/portable.py` | `tests/helpers/…` |
| Snapshot `storage-readability.json` | `services/sync/tests/fixtures/golden/`; der 2b-Snapshot für die RD12-Gegenprobe aus b6b1465 unter `tests/fixtures/legacy/storage-dbfee4f.json` |
| `panda-sync`, `panda-start`, `/srv/panda`, Image `panda-sync:local` | `upb-sync`, `upb-sync-start`, `/srv/upb-sync`, Images nach repo-layout §6.1 |

### Commits

| Commit | Schritt |
|---|---|
| 3aed02b | 1 `feat(storage): build platform-safe names` |
| ee2d633 | 2 `fix(panda): strip action menus from grade cells` |
| 0236262 | 3 `refactor!: rename state, event and rule schemas to English` |
| 0d2dcc5 | 4 `feat!: store courses without IDs using a manifest` |
| a2874ea | 5 `feat: write readable instructions, events and grades` |
| 6ebd542 | 6 `feat: migrate existing storage in one step` |
| — | 7 entfällt (kein Beleg nach §9, siehe unten) |
| 5d1e5a4 | 8 `docs: describe the readable storage layout` |
| dieser Commit | Abschluss, D146 |

### Rot/Grün je Schritt (beobachtet)

| Schritt | Rot | Grün |
|---|---|---|
| Basis | — | Suite 2501 passed; `check` 0, `check-contracts` 0, `uv lock --offline --check` 0 |
| 1 | `test_paths.py` 46 failed/15 passed, `test_folders.py` 5 failed/5 passed | 61 + 10 passed; Suite 2552 passed |
| 2 | `test_grades.py` Sammelfehler (`read_grade_rows` fehlt) | grades, fixtures_clean, role 17 passed; Suite 2555 passed |
| 3 | Suite nach dem Codemod (Bezeichner mit `rename_to_english.py apply` und einer Behelfstabelle, Strings mit einem Behelfs-Codemod, 1705 Stellen): Kern 64 failed, weitere in Sync, Kodierdienst und Root (22 Keep-Zähler) | Suite 2559 passed; EC15-Snapshot neu erzeugt: Pfade unter `data/` und `submissions/` und Terminzahlen gleich, nur State-Schlüssel und Terminfelder/-werte geändert |
| 4 | neue Tests auf dem Stand von Schritt 3 (Hilfs-Worktree, PYTHONPATH auf dessen Quellen): `test_writing.py`, `test_manifest.py`, `test_video_names.py` Sammelfehler; neue `test_storage.py`-Fälle ohne `move`/`create_folder` | Suite 2572 passed; RD24 Requests je Regel vor (0236262) = nachher: P1 4, P2 4, P3 2, P4 4, P5 30, P6 6, P7 18, P8 2, P9 2, P10 2, P11 22, P13 8, V1 6 |
| 5 | `test_views.py` 2 failed/11 passed vor der Linkregel (§6.1) | Suite 2590 passed; Snapshot mit `instructions.md`, `events.md`, `grades.md` neu erzeugt |
| 6 | `test_migration.py` auf a2874ea: Sammelfehler (Modul fehlt); RD9-Diensttests auf dem Dienst von a2874ea 3 failed/1 passed; Mutationsprobe L6: Vorfahrenregel mit `str.startswith` → `test_ancestor_rule_by_path_not_by_text_prefix` und die Abbruchschleife failed | `test_migration.py` 30 passed (Abbruch an jedem der über 40 Kontrollpunkte), CLI 3 neue passed; Suite 2627 passed |
| 8 | — (Doku) | `check-contracts` 0, `git diff --check` sauber, Doku-Vertragstests 38 passed |

### Abnahme

- **Suite** (`PYTHONDONTWRITEBYTECODE=1 uv run --offline --no-sync --no-env-file pytest -q -p no:cacheprovider`)
  auf dem Stand dieses Commits: 2627 passed in 180 s.
- **Prüfwerkzeuge:** `scripts/dev/rename_to_english.py check` 0 findings, `check-contracts` 0 findings,
  `uv lock --offline --check` 0.
- **Docker-Abnahme (§10)** auf 5d1e5a4, Wegwerf-Klon (`git clone --no-hardlinks`) in `/tmp`, eigenes
  Compose-Projekt mit Wegwerf-Images und -Volumes, Override mit `network_mode: none` auch für `sync`, synthetische
  `.env` ohne Zugangsdaten; Altbestand aus `legacy_storage.py` (Teil des offenen Auftrags durch ein mit `ffmpeg`
  erzeugtes 2-s-Video ersetzt) per `tar` in die Volumes:
  - `SYNC_DRY_RUN=true SYNC_SOURCE=panda docker compose run --rm sync` → Exit 4, `step=migration_plan
    metric=migration_operations value=49 count=2`, `error=migration_pending`; Baum (Namen und Inhalte) unverändert
    bis auf die eigene Sperrdatei `state/.storage.lock`.
  - `docker compose up -d encode-videos` mit State-Version 1 → `service_state_migrated` (aus `kodierdienst.json`),
    dann `step=migration_pending`; keine Übernahme, Auftrag und `state/teile/` unverändert.
  - `SYNC_SOURCE=panda docker compose run --rm sync` ohne Zugangsdaten → `migration_start`, `migration_plan`,
    `migration_end value=49`, dann Exit 4 `credentials_missing`; kein Request (0 Logzeilen mit `method`).
    Statt `--source uni-web` mit erwartetem Netzfehler, damit kein Request auch nur versucht wird.
  - Danach `job_start`, `ffmpeg`, `job_taken_over`: der Dienst kodierte den offenen Auftrag an das neue Ziel
    `…/02 Vorlesung 1/Vorlesung 1 (2).mp4` und die Kopie `data/unassigned/Zweiter Kurs/01 Abschnitt/Abschnitt.mp4`;
    `encoding_jobs` leer, `state/parts/` nur noch mit dem unvollständigen Teil.
  - Aufgeräumt: `compose down -v` des Projekts, die drei Wegwerf-Images entfernt, `/tmp`-Ordner gelöscht; keine
    Nutzer-Images oder -Volumes berührt. Die Windows-Gegenprobe (NTFS) bleibt dem Operator (§10, optional).

### Abweichungen vom Plan

- **Schritt 7 (Rückbau D77) entfällt:** Der Auftrag enthielt keinen Beleg nach §9 (Lauf des Nutzer-Deployments
  ohne `env_renamed`/`directory_renamed`). F-B bleibt offen; `env_renamed`, `directory_renamed` und ihre Tests
  bleiben. Der Root kann den Rückbau mit Beleg als kleines Folgepaket nachholen.
- **RD1:** Hypothesis ist nicht im Lockfile; statt dessen eine Zufallsprobe mit festem Seed über 3000 Texte.
- **RD20, Menütextregel für Altwerte:** liegt bei der Migration im Kern und ist in `test_migration.py` getestet,
  nicht in `test_grades.py`.
- **RD12 „normaler Fixture-Lauf mit 0 Downloads und 0 neuen Aufträgen“:** geprüft als „jeder `files`-Eintrag ist
  nach der Migration intakt (`Loader.intact`), Auftragsschlüssel unverändert“ und in der Docker-Abnahme durch die
  Übernahme des offenen Auftrags; kein PANDA-Fixture-Lauf auf dem migrierten Helferbaum (dessen IDs passen nicht
  zum PandaScenario). Gegenprobe zum 2b-Snapshot als Teilmenge: jede Pfadform und jeder State-Schlüssel des
  Snapshots kommt im Helfer vor.
- **Vorprüfung „Ziel von einem bleibenden Eintrag belegt“:** tritt nur bei festen Namen auf (`general`,
  `unassigned`, `announcements`, `my-submission`, `instructions.md`); sonst gilt ein vorhandener Eintrag nach §5.3
  als belegt und der Name erhält einen Zähler. Ungültige alte Terminbestände bleiben unverändert liegen (gezählt).
- **§6.2 Beschreibung und §6.6 Zeitpunkt:** siehe D146; Kurs-`instructions.md` und `grades.md` schreibt der
  Kursschritt, Aktivitäts-`instructions.md` der Schritt nach `write_panda`; bei gesperrtem Terminbestand bleiben die
  Aktivitätsdateien des letzten Laufs.
- **Schnittstellen:** `Storage.move`, `Storage.create_folder`, `Storage.put`, `Storage.delete_state`,
  `Storage.submission_dir(path)`; die Namen `rename`/`mkdir` wertet der Architekturtest als direktes Schreiben.
  Kursordnernamen bildet der Lauf für die ganze Kursliste je Semester, damit der Zähler der Kurs-ID folgt.
  `vimp.html` erhielt einen synthetischen Aktivitätskopf nach Moodle 4.5 (Herkunft vermerkt).
- **§3.8:** Ausnahmetexte (153) und übrige interne Werte (z. B. `net`, `whole`, `retry`, `interruption`,
  Seitentyp `assignment`, Dry-run-Planwerte) englisch; `typ` heißt in lokalen Namen jetzt `type`.
- Schritt 8: `.local/agents/followup-lesbarkeit.md` im Hauptcheckout gelöscht (Inhalt steht in D69, D81–D93 und
  diesem Plan).

### Provisorische Annahmen des Root (Blocker-Regel 2026-11-04)

- D146 (Beschreibung: Kursseitentext zusätzlich, zuletzt geschriebene Beschreibung und Status bei nicht gelesener
  Aufgabenseite).
- Schritt 7 ausgelassen mangels Beleg (Planregel §9, keine neue Entscheidung).

### Nutzerentscheidungen

Keine neuen.

### Review-Runden

**Runde 1 (Claude-Ersatzreviewer `lucas-review` nach D71/D62, weil Codex gesperrt war, Urteil „freigabefähig“, 1 medium, 7 low; Befunde
`.local/agents/reviews/readability-r1.json`).** Je Befund Test zuerst, dann Behebung auf `feat/readability`:

| Befund | Behebung | Rot → Grün | Commit |
|---|---|---|---|
| F1 medium: Kollisionssuffix (`reserve`) und `.mp4` heben einen Pfad über D90 (Reviewer: 209 bzw. 204 Einheiten) | `reserve(…, base=data)` hängt Suffix bzw. Endung an den vollen Namen und kürzt danach; gilt für Dateien, ViMP und YouTube | `test_folders.py` Sammelfehler (`as_video`, `base` fehlen) → 12 passed | 595543b |
| F2 low: `with_suffix(".mp4")` kürzt Namen mit Punkt | `as_video` nach der Endungsregel §5.1 (`Talk 1.2 recording` → `Talk 1.2 recording.mp4`) | wie F1 | 595543b |
| F3 low: unbewertete Zellen in `grades.md` leer statt „–“ | angezeigte „-“ der aktuellen P13-Zeile erscheinen als „–“; im Manifest wird weiter kein „-“ gespeichert (RD20) | `test_grades_md…` failed → passed | bb75ff7 |
| F4 low: README-Rückweg konnte `state/` allein zurückspielen | Sicherung von `state/` mit `data/`; nach `migration_failed` fortsetzen oder beide gemeinsam zurückspielen, nie `state/` allein | Doku | 2719cd4 |
| F5 low: unlesbare `state.json` meldete `migration_failed` | nur ein lesbarer State der Version 1 oder einer anderen Version ist ein Migrationsfall; unlesbar → normaler State-Fehler des Laufs | `test_unreadable_state_is_not_a_migration` 3 failed → passed | 16b241b |
| F6 low: D146-Dedupe per Teilstring | Vergleich ohne Markdown-Auszeichnung, Groß-/Kleinschreibung und Leerraum; D146 bleibt provisorisch (Nutzer bestätigt später) | `test_course_page_text_is_not_repeated…` failed (Text doppelt) → passed | d7d1b76 |
| F7 low: harter Abbruch zwischen Umbenennung und State-Speichern verlor nachgetragene Pfade | findet der Lauf einen Ordner unter `.tmp-move-*` oder am Wunschpfad, während das Manifest noch den alten Pfad nennt, trägt er alle Pfade darunter nach | `test_hard_kill…` 2 failed → passed | ecf35f1 |
| F8 low: ungültige `kodierdienst.json` blieb liegen; Schritte 5/6 nicht testfirst | Datei wird mit der alten Sperrdatei entfernt (neue Epoche wie D78); die Testfirst-Lücke steht bereits oben | `test_invalid_old_service_state…` failed → passed | 5d8d1a3 |

**Harter Abbruch beim Platzieren (F7, seit Runde 5 systematisch geschlossen, siehe N5):** Vor der ersten
Umbenennung der Platzierung eines Kurses schreibt der Lauf `state/placement.json` mit dem Inode jedes Ordners,
den das Manifest für den Kurs nennt (und jeder Ankündigungsdatei samt Anhangordner); nach dem State-Speichern,
das die Umbenennungen festhält, entfernt er die Datei. Findet der nächste Lauf sie und nennt `state.json` noch
die aufgezeichneten Pfade, sucht er jeden Ordner über seinen Inode und trägt die Pfade in zwei Durchgängen nach.
**Belegt** durch `test_placement_kills.py`: sieben Szenarien (Tausch in einem Ordner, Tausch über Ordner, Zyklus
aus drei, Dreierkette vorwärts und rückwärts, neues Element auf einem alten Pfad, Vorab-Verschiebung in einen im
selben Lauf umbenannten Unterabschnitt), SIGKILL nach jeder Umbenennung, vor jedem State-Speichern und vor dem
Entfernen des Journals (54 Abbruchpunkte), danach zwei Läufe: kein Fehler, kein `path_invalid`, Endbild gleich
dem Lauf ohne Abbruch (Ordner, eigene Dateien, Dateieinträge), keine Datei verloren, kein `.tmp-move-*` und kein
Journal übrig. **Nicht durch diesen Test belegt:** ein Abbruch während der Wiederherstellung selbst (sie speichert
erst den State, dann entfernt sie das Journal; ein zweiter Durchgang erkennt am geänderten State, dass nichts mehr
nachzutragen ist), Umbenennungen von Ankündigungen (gleicher Mechanismus, kein eigenes Szenario) und das
Umbenennen von Videodateien in der Mediensynchronisation (Umbenennung, dann sofort State-Speichern; nach einem
Abbruch dazwischen findet der nächste Lauf den alten Eintrag im selben Ordner, die alte Datei fehlt, und er trägt
nur die Pfade auf den neuen Namen nach, ohne erneuten Download; Spur des Reviewers in Runde 6). Der Kodierdienst
übernimmt keinen Auftrag, solange das Journal besteht (N6).
SIGTERM und SIGINT enden geordnet mit State-Speichern (D72).

Abnahme nach Runde 1: Suite 2634 passed in 180 s; `check` 0, `check-contracts` 0, `uv lock --offline --check` 0,
`git diff --check` sauber.

**Runde 2 (Claude-Ersatzreviewer `lucas-review` nach D71/D62, weil Codex gesperrt war, Urteil „freigabefähig“).** F1–F8 als behoben bestätigt. Ein neuer Befund:

| Befund | Behebung | Rot → Grün | Commit |
|---|---|---|---|
| N1 low: Die F7-Restrisikobeschreibung traf nicht zu. SIGKILL zwischen den beiden Umbenennungen der zweiten Phase eines Tauschs: `_current(B)` lieferte den Manifestpfad, unter dem schon A lag, statt B's eigenem `.tmp-move-m<B>`; `_move` scheiterte dann an `RENAME_NOREPLACE`, der Kurs blieb bei jedem Lauf `path_invalid` | `_current` prüft zuerst den eigenen `.tmp-move-<buchstabe><id>`, nimmt einen Manifestpfad nicht, dessen Halter selbst unter seinem Temporärnamen liegt, und übernimmt dann den Wunschpfad; wiederhergestellte Pfade werden in zwei Durchgängen nachgetragen, damit ein Tausch kein Element in das andere trägt. Restrisiko-Text zu F7 berichtigt (oben) | `test_hard_kill_between_the_two_renames_of_a_swap` failed (`PathInvalid`) → passed | fe47ef5 |

Abnahme nach Runde 2: Suite 2635 passed in 181 s; `check` 0, `check-contracts` 0, `uv lock --offline --check` 0,
`git diff --check` sauber.

**Runde 3 (Claude-Ersatzreviewer `lucas-review` nach D71/D62, weil Codex gesperrt war, Urteil „freigabefähig“).** N1 als behoben bestätigt. Ein neuer, schon vorher
bestehender Befund:

| Befund | Behebung | Rot → Grün | Commit |
|---|---|---|---|
| N2 medium: Zieht ein Element X in einen später sortierten Ordner und braucht ein anderes Element Y (verschoben oder neu) X' alten Pfad, lief Y's Gruppe zuerst; `_move` warf `PathInvalid`, weil X noch nicht weg war, und der Kurs blieb bei jedem Lauf `path_invalid` (Probe des Reviewers: „Aufgabe“ von „01 Abschnitt“ nach „02 Zwei“, eine vorhandene oder neue „Aufgabe“ an Position 1 in „01 Abschnitt“). Widerspricht §5.4 Schritt 4 und D83 | Ist ein Wunschpfad von einem Element dieses Laufs belegt, das seinen Ordner verlässt, zieht dieses zuerst auf seinen eigenen `.tmp-move-<buchstabe><id>` im Wunschordner; die Eigen-Temporärregel aus N1 übernimmt es in seiner Gruppe. F7-Restrisiko um die liegenbleibenden Dateien ergänzt (oben) | RD5 `test_move_across_folders_frees_the_old_path_for_another_element`: Fälle vorhandenes Y und neues Y 2 failed (`PathInvalid`), Gegenrichtung passed → alle 3 passed | 6603204 |

Abnahme nach Runde 3: Suite 2638 passed in 183 s; `check` 0, `check-contracts` 0, `uv lock --offline --check` 0,
`git diff --check` sauber.

**Runde 4 (Claude-Ersatzreviewer `lucas-review` nach D71/D62, weil Codex gesperrt war, Urteil „freigabefähig“).** N2 als behoben bestätigt; Proben für Zyklen und Dreierketten in
beiden Richtungen bestehen. Zwei neue Befunde:

| Befund | Behebung | Rot → Grün | Commit |
|---|---|---|---|
| N3 low (a), nachgestellt: SIGKILL nach der Vorab-Verschiebung über Ordnergrenzen und vor dem State-Speichern ließ den Kurs bei `path_invalid`, weil `_in_transit` den Temporärnamen des Halters nur im selben Ordner suchte | `_current` sucht den eigenen Temporärnamen im Wunschordner und neben dem alten Pfad, `_in_transit` den des Halters neben dessen Pfad und in dessen Wunschordner; zusätzlich wird der State nach jeder Gruppe mit einer Umbenennung gespeichert | `test_hard_kill_after_a_cross_folder_pre_move` (X unter `02 Zwei/.tmp-move-m<X>`, neues `01 Abschnitt/01 Aufgabe`) failed (`PathInvalid`) → passed | 0bfa3f3 |
| N3 low (b), nur verfolgt: Vorab-Verschiebung in einen Unterabschnitt, der im selben Lauf umbenannt wird, legte dessen Zielordner leer an; die Gruppe des Unterabschnitts scheiterte | Vorab-Verschiebung in den Wunschordner nur, wenn er schon existiert, sonst auf den eigenen Temporärnamen neben dem alten Pfad; `_current` findet beide | `test_pre_move_into_a_subsection_renamed_in_the_same_run` failed (`PathInvalid`) → passed | 0bfa3f3 |
| N4 low: Runden 1–3 waren Codex zugeschrieben | Zuschreibung berichtigt: Claude-Ersatzreviewer `lucas-review` nach D71/D62, weil Codex gesperrt war; gleiche Formulierung für Runde 4 | Doku | dieser Commit |

Abnahme nach Runde 4: Suite 2640 passed in 183 s; `check` 0, `check-contracts` 0, `uv lock --offline --check` 0,
`git diff --check` sauber.

**Runde 5 (Claude-Ersatzreviewer `lucas-review` nach D71/D62, weil Codex gesperrt war, Urteil „freigabefähig“).** N3 und N4 als behoben bestätigt. Ein neuer Befund; auf Weisung
des Root nach drei Runden mit Abbruch-Randfällen systematisch geschlossen statt Einzelfall um Einzelfall:

| Befund | Behebung | Rot → Grün | Commit |
|---|---|---|---|
| N5 medium: SIGKILL innerhalb einer Ordnergruppe eines Zyklus über Ordner (nach X' Vorab-Verschiebung und Y's Umbenennung, vor dem Speichern) führte in jedem späteren Lauf zu `ValueError: manifest path twice`; `ValueError` stand nicht in `_EXPECTED`, die ganze PANDA-Quelle brach ab | Platzierungsjournal `state/placement.json` mit Inodes vor der ersten Umbenennung, Wiederherstellung über Inodes in zwei Durchgängen vor jeder Pfadberechnung (`recover_placement` beim Start der PANDA-Quelle); das Speichern je Gruppe aus Runde 4 entfällt. `ValueError` aus State- und Manifestprüfungen macht nur den betroffenen Kurs unvollständig (`internal_error`). Abbruch-Text oben neu gefasst | siehe Matrix; `test_state_consistency_error_only_makes_its_course_incomplete` failed (`ValueError` entkam) → passed | a83569b |

Fehlerinjektionsmatrix (`test_placement_kills.py`, Abbruch nach jeder Umbenennung, vor jedem State-Speichern,
ab der Behebung auch vor dem Entfernen des Journals; je Abbruch zwei Folgeläufe):

| Szenario | Rot auf fb248d1 (Abbruchpunkte, fehlgeschlagen) | Grün auf a83569b (Abbruchpunkte, fehlgeschlagen) |
|---|---|---|
| Tausch in einem Ordner | 7, 2 (Endbild vertauscht nach Umbenennung 4 und vor dem Speichern) | 7, 0 |
| Tausch über Ordner | 8, 4 (`ValueError` nach Umbenennung 1–3 und vor dem Speichern) | 7, 0 |
| Zyklus aus drei | 11, 7 (`ValueError`) | 9, 0 |
| Dreierkette vorwärts | 10, 6 (`ValueError` 4, `PathInvalid` 2) | 9, 0 |
| Dreierkette rückwärts | 10, 2 (`PathInvalid`) | 9, 0 |
| neues Element auf altem Pfad | 6, 0 | 5, 0 |
| Vorab-Verschiebung in umbenannten Unterabschnitt | 10, 0 | 8, 0 |
| **Summe** | **62, 21** | **54, 0** |

Die Zahl der Abbruchpunkte sinkt, weil das Speichern je Gruppe entfällt; das Entfernen des Journals kam als
Abbruchpunkt hinzu.

Abnahme nach Runde 5: Suite 2648 passed in 185 s; `check` 0, `check-contracts` 0, `uv lock --offline --check` 0,
`git diff --check` sauber.

**Runde 6 (Claude-Ersatzreviewer `lucas-review` nach D71/D62, weil Codex gesperrt war, Urteil „freigabefähig“).** N5 als behoben bestätigt, nachgeprüft mit echten
`os._exit`-Abbrüchen auch mit Kursumbenennung, 0 Fehlschläge. Ein neuer Befund:

| Befund | Behebung | Rot → Grün | Commit |
|---|---|---|---|
| N6 low: Der Kodierdienst beachtete `state/placement.json` nicht; zwischen einem harten Abbruch beim Platzieren und dem nächsten PANDA-Lauf konnte er einen Auftrag mit veraltetem Ziel in `state.json` übernehmen | `tick` übernimmt keinen Auftrag, solange das Journal besteht, und loggt einmal `step=placement_pending` (Stufe `info`, ohne Fehlerzählung), wie bei ausstehender Migration; der Dateiname liegt als `PLACEMENT_FILE` im Kern. Abschluss-Text zum Umbenennen von Videodateien nach der Spur des Reviewers berichtigt | `test_pending_placement_no_takeover_until_the_sync_recovered` failed (Übernahme, `tick` 0 statt 60) → passed | 7843a8d |

Abnahme nach Runde 6: Suite 2649 passed in 186 s; `check` 0, `check-contracts` 0, `uv lock --offline --check` 0,
`git diff --check` sauber.

**Runde 7 (Claude-Ersatzreviewer `lucas-review` nach D71/D62, weil Codex gesperrt war, Urteil „freigabefähig“).** N6 als behoben bestätigt. Zwei neue Befunde:

| Befund | Behebung | Rot → Grün | Commit |
|---|---|---|---|
| N7 low: `recover_placement` lief erst nach erfolgreicher PANDA-Anmeldung; bei scheiternder Anmeldung oder nur `paul`/`uni-web` hielt ein liegengebliebenes Journal den Kodierdienst an | Die Wiederherstellung läuft in der CLI in jedem schreibenden Lauf unter der Ablagesperre direkt nach dem Migrationsschritt, vor Zugangsdaten, Anmeldung und Quellauswahl (`step=placement_recovered`); scheitert sie, endet der Lauf mit Exit 4 und `error=storage_write_error step=placement_recovery` statt mit einem Absturz; README nennt den Handeingriff. Der Aufruf in der PANDA-Quelle entfällt | `test_placement_recovered_before_credentials_and_sources` (`--source panda` ohne Zugangsdaten, `--source paul`) und `test_placement_recovery_failure_is_reported` 3 failed → passed | b60c606, e41bd13 |
| N8 low: README nannte `state/placement.json` nicht | README: Zweck der Datei, Warten von `encode-videos` mit `placement_pending`, wann sie verschwindet, Vorgehen bei gescheiterter Wiederherstellung; Zeile `state/` der Containerpfad-Tabelle ergänzt | Doku | e41bd13 |

Abnahme nach Runde 7: Suite 2652 passed in 186 s; `check` 0, `check-contracts` 0, `uv lock --offline --check` 0,
`git diff --check` sauber.
