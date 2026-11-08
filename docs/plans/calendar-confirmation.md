# Plan calendar-confirmation: Löschen nach Tombstones, Markierung zurückgestellter Termine, Aufgabenliste

Status: Entwurf 2026-11-07, Freigabe von Spec und Plan nach D71; seit Review-Runde 3 nach der Entscheidung des Root
„der Kalender leitet Löschungen nicht mehr per Diff ab, er führt die ausdrücklichen Löschungen des Syncs aus“ ·
Spec-Paket: [calendar-confirmation-spec](calendar-confirmation-spec.md) · Grundlage: [decisions.md](../decisions.md)
D310–D315 (Nutzer, entschieden), D316 (provisorisch, Nutzer gefragt), D319, D321–D324 und D326–D328 (provisorisch);
D317, D318, D320 und D325 sind seit Runde 3 ersetzt; D293 (F-DEL1), D98, D103, D106, D149, D284, D289, D308;
[spec.md](../spec.md) §5.5, §5.6, §7.3, §8 E16, E22; [request-policy.md](../request-policy.md) §2.7 · setzt die
Pakete [calendar-sync](calendar-sync.md) und [deletion](deletion.md) voraus (beide auf `main`).

## 1. Ziel und Abgrenzung

**Problem (Szenario 3, Auftrag des Root 2026-11-07):** Kurs A enthält dauerhaft ein unbekanntes Element; jeder Lauf
endet nach D234 mit Exit 1. Kurs B wird vollständig gelesen, 6 seiner 10 Termine verschwinden. Der Sync stellt nach M
je Kandidat zurück (`state.deferred`) und löscht im nächsten Gesamtlauf. Der Kalenderdienst leitet Löschungen aus
dem Unterschied zwischen Kalender und Bestand ab und schützt sich dabei selbst (KH0, KH2, KH3); bestätigt wird nur
nach einem Gesamtlauf mit Exit 0 (D106), und nach 100 Läufen ohne Exit 0 löscht er gar nichts mehr (B5). Veraltete
Termine bleiben dann für immer.

**Ziel Teil 1 (D310, D311, D312; Mechanismus seit Runde 3 D326, D327):** Der Kalender führt die Löschungen aus, die
der Sync ausdrücklich vorgenommen hat. Jedes Entfernen einer Termin-ID aus einem Bestand hinterlässt einen
**Tombstone**; der Kalender löscht genau die Ressourcen dieser Tombstones und der bewusst entfernten Bestände
(`retired_stores`). Neue und geänderte Termine schreibt er wie bisher. Was der Sync nicht ausdrücklich entfernt hat
(verlorener oder teilweise neu aufgebauter Bestand, verlorener Dienststand), bleibt stehen. Termine, deren Löschung
der Sync zurückstellt, tragen `STATUS:CANCELLED` und vor der Beschreibung die Zeile `CANCELED`, bis ein Tombstone oder
ihr Wiederauftauchen sie auflöst. Leitsatz des Nutzers: synchronisieren, nicht klug sein (D311). Der Exit-Code spielt
keine Rolle mehr: Der Sync löscht nur in vollständig gelesenen Bereichen mit Schutz (spec §5.6), und genau diese
Löschungen erreichen den Kalender.

**Ziel Teil 2 (D313–D316):** Aufgaben (assign), Tests (quiz) und die Abgabephase von Workshops erscheinen zusätzlich
als Aufgaben (`VTODO`) in einer eigenen Aufgabenliste „UPB Sync Aufgaben“, mit Beginn und Fälligkeit, automatisch
erledigt nach eigener Abgabe bzw. beendetem Testversuch. Die Termine im Kalender bleiben unverändert.

**Nicht in diesem Paket:** neue Request-Arten (K1–K5 bleiben, mit einem zweiten Ziel), Änderungen an den
Schutzregeln des Syncs (H2, H3, M, Fenster), `retired_stores` (D289, unverändert), Erinnerungen, Farben, GET oder
REPORT auf Ressourcen, Rückschreiben vom Kalender in die Ablage. **Mögliche Erweiterung (D313, nicht umgesetzt):**
An- und Abmeldephasen aus PAUL und Uni-Web als Aufgaben.

## 2. Befunde (Code `main` 13b7d76, gelesen 2026-11-07)

- B1 `services/calendar-sync/src/upb_sync_calendar_sync/reconcile.py` `plan`: Löschkandidat ist jedes Kind, das nicht
  Soll ist; KH0 (`full_run_exists(runs)` ohne Zeitgrenze), KH1a (ein ungültiger Bestand → kein DELETE in der ganzen
  Runde), KH3, KH2, Bestätigung nur durch einen späteren Lauf mit Exit 0 und `scope: full`; `retired` löscht ohne KH3
  (D289).
- B2 Ein Termin verlässt einen Bestand nur in der Löschphase eines Gesamtlaufs: Die Quellen schreiben mit
  `delete=frozenset()` (`sources/panda/__init__.py:207`, `paul.py:173`, `uni_web.py:233`), also ohne Abdeckung und
  ohne Ersetzung; erst `deletion._write_events` schreibt ein zweites Mal mit `executable` je Bestand. Dabei entfernt
  der Schreiber Termine aus drei Gründen: freigegebene Löschung (`merge` mit Abdeckung und `executable`), Ersetzung
  (`panda:cm:…` → `panda:event:…`, `superseded`) und Umzug zwischen Beständen (Phase 2). Ein ganzer Bestand
  verschwindet nur über `_drop_store` (dann in `retired_stores`) oder durch Verlust von `state/`.
- B3 Alle Bestandsdateien schreibt eine Funktion: `packages/core/src/upb_sync_core/events/store.py` `write` (erst
  `state/events/<key>.json`, dann `data/…/events.json`, beide atomar über `Storage.write_json`). Die vorige
  State-Kopie liest sie schon für den Bytevergleich.
- B4 `health.decide` liefert ohne Basis `rule="first"` (D286). Kandidaten der Termine haben die Form
  `event:<bestand>:<id>`, die des Kursbereichs `course:<id>` und `semester:<sem>` (`deletion.py` `_course_list_area`);
  `state.deferred` hält sie je Bereich (`storage/state.py` `_check_deferred`).
- B5 `cli.py:311–318`: Löschphase, dann `state.record_run`; `runs` hält höchstens 100 Einträge (`MAX_RUNS`).
- B6 `ical.body`: `STATUS:TENTATIVE` nur bei `binding: false`, sonst kein `STATUS`; `DESCRIPTION` aus festen Zeilen;
  `content_sha256` ohne `DTSTAMP`/`LAST-MODIFIED`. `reconcile.plan` überschreibt jede fremd geänderte Ressource mit
  `If-Match` (calendar-sync §6.2). Der Ressourcenname ist `sha256("upb-sync-calendar-v1\0" + key + "\0" + id)` (D104),
  also aus Bestand und ID ohne Dienststand berechenbar.
- B7 `snapshot.read` liest `runs`, Manifest (`courses.path/url`, `activities.url`), Bestände und `retired_stores`;
  Dateien unter `state/events/`, die nicht `<key>.json` heißen, ignoriert er.
- B8 `storage/state.py` `check_calendar_state`: `calendar-sync.json` Version 1 mit Pflichtfeld `deferred`
  (`rule` ∈ `kh2`, `kh3`); `last_round.status` ∈ `complete`, `incomplete`, `deferred`.
- B9 Tests, die das alte Verhalten festschreiben: `services/calendar-sync/tests/test_reconcile.py` (KH0, KH1a, KH2,
  KH3, DEL18), `test_service.py:240` (KH1a), `services/sync/tests/test_deletion_kills.py:597–599` (`kh3`),
  `packages/core/tests/storage/test_calendar_state.py` (`deferred` mit `kh2`/`kh3`); README Abschnitt Kalender
  (`comparison=kh0`, Freigabe „nur lesend“); `acceptance.py` (Seed, Szenario F).
- B10 RFC 5545 (abgerufen 2026-11-07, `rfc5545.txt`): §3.8.1.11 `statvalue-event = "TENTATIVE" / "CONFIRMED" /
  "CANCELLED"`, `statvalue-todo = "NEEDS-ACTION" / "COMPLETED" / "IN-PROCESS" / "CANCELLED"`, `STATUS` höchstens
  einmal je Komponente; der Wert schreibt sich mit zwei L. §3.6.2: `DTSTART` und `DUE` dürfen zusammen stehen (nur
  `DUE` und `DURATION` nicht). §3.8.2.3: steht `DTSTART` dabei, hat `DUE` denselben Werttyp, ist **später** als
  `DTSTART` und genau dann Ortszeit, wenn `DTSTART` Ortszeit ist. §3.8.2.1: `COMPLETED` ist ein Zeitpunkt in UTC.
  §3.8.1.8: `PERCENT-COMPLETE` 0–100, 100 = erledigt. Eine feste Kopplung von `STATUS:COMPLETED`, `COMPLETED` und
  `PERCENT-COMPLETE` schreibt die RFC nicht vor.
- B11 Termine einer Aktivität tragen `activity` = cmid; Typen aus `events/panda.py:128–209`: assign `due` →
  `submission`, Beginn `opens`, `cutoff`; quiz `open`/`close` → `opens`/`closes`; workshop `opensubmission` →
  `opens`, `closesubmission` → `submission`, Beurteilung `grading-opens`/`grading-closes`. Termine mit `activity`
  tragen `url` = `https://panda.uni-paderborn.de/mod/<modul>/view.php?id=<cmid>` (`:183–186`, `:249–251`).
- B12 Eigene Abgabe: `manifest.activities.<cmid>.status` hält die Statustabelle der Aufgabenseite nur als
  beschriftete Texte (`writing.py:1172–1201`), also sprachabhängig. Moodle 4.5 setzt an die Statuszelle die Klasse
  `submissionstatus<status>` (`mod/assign/classes/output/renderer.php:714`, Gruppenabgabe `:748`, Branch
  `MOODLE_405_STABLE`); `<status>` ∈ `new`, `reopened`, `draft`, `submitted` (`mod/assign/locallib.php:30–33`).
  Beendete Testversuche stehen in `manifest.reviews` mit `cmid` und optional `finished`. Für Workshops liest der Sync
  keine eigene Abgabe.

## 3. Tombstones im Sync (D326)

### 3.1 Vertrag

- **Datei:** `state/event-tombstones.json`, `{"version": 1, "removed": {"<bestand>": {"<id>": {"at": "<UTC>",
  "activity": <cmid> | null, "type": "<typ>"}}}}`. Eine Datei für alle Bestände, außerhalb von `state/events/` (der
  Kalender und der Sync lesen dort nur `<key>.json`); `events.json` und das Bestandsschema ändern sich nicht. Bestand
  nach `EVENTS_KEY`, ID nach dem Muster der Termin-IDs (spec §4.2), `at` UTC `JJJJ-MM-TTThh:mm:ssZ`, `activity` und
  `type` die Werte des entfernten Termins.
- **Vorgänger:** Maßgeblich ist allein die State-Kopie `state/events/<key>.json` vor dem Schreiben (nicht die Kopie in
  `data/`, die `read` sonst ersatzweise nimmt). Fehlt sie oder ist sie ungültig, hat der Bestand **keinen Vorgänger**.
- **Schreiben eines Bestands** (`events/store.write`), in dieser Reihenfolge, jeder Schritt atomar über
  `Storage.write_json` und nur, wenn er etwas ändert (Review-Runde 4, CCS-R5):
  1. *Ohne Vorgänger:* alle Tombstones dieses Bestands verwerfen (Tombstone-Datei schreiben). Ein Neuaufbau nach
     Verlust, ein Pilot auf leerem State und ein neuer Bestand beginnen so ohne alte Tombstones.
     *Mit Vorgänger:* die Tombstones aller IDs entfernen, die dieser Schreibvorgang (wieder) schreibt.
  2. Bestandsdateien schreiben (State-Kopie, dann `data/`).
  3. *Nur mit Vorgänger:* für jede ID des Vorgängers, die nicht mehr geschrieben wird, einen Tombstone mit der
     Laufzeit anlegen; der Grund spielt keine Rolle (freigegebene Löschung, Ersetzung, Umzug in einen anderen Bestand,
     Ersatz eines PAUL-Monats).
- **Warum jeder Abbruch harmlos ist:** Ein Tombstone entsteht erst, nachdem die Bestandsdatei die ID nicht mehr enthält
  (Schritt 3 nach 2), und verschwindet, bevor sie die ID wieder enthält (Schritt 1 vor 2). Ein Abbruch zwischen den
  Schritten hinterlässt daher höchstens einen fehlenden Tombstone (die Ressource bleibt als Rest, R5), nie einen
  veralteten. Nach einem Verlust des Bestands verwirft Schritt 1 alle alten Tombstones, bevor der neue Bestand
  geschrieben wird; ein alter Tombstone kann also nie einen neu aufgebauten Bestand treffen.
- **Geltungsbereich:** Alle regulären Schreibwege für Bestände laufen über `events/store.write`: die Quellen
  (`write_panda`, `_write` für PAUL und Uni-Web) und die Löschphase (`_write_events`). Daneben schreibt nur die
  einmalige Umstellung `storage/migration.py` (Version 1 → 2, `state/termine/` → `state/events/`) Bestände direkt.
  Sie läuft nur auf einem State ohne Version 2 und vor jedem Request; ihre Bestände haben keinen Vorgänger. Sie
  erzeugt keine Tombstones und löscht vor ihrem ersten Bestandsschreiben eine vorhandene `state/event-tombstones.json`
  (es kann keine geben; die Regel schließt den Fall nur ab, Test CC26).
- **Bestandslöschung:** `_drop_store` entfernt mit dem Bestand dessen Tombstones (der Kalender nutzt dann
  `retired_stores`).
- **Bereinigen:** Beim Schreiben entfallen Tombstones älter als 90 Tage; höchstens 20 000 Einträge, die ältesten
  fallen weg. Ein Kalender, der länger aussetzt, lässt die betroffenen Ressourcen stehen (R5).
- **Prüfung:** Die Datei geht durch dieselbe Secretprüfung wie die Bestände (IDs können Freitext enthalten,
  `paul:exam:<LV>:<Bezeichnung>`). Eine ungültige Datei liest der Sync als leer, meldet `events_inventory_invalid`
  (`comparison=tombstones`) und überschreibt sie beim nächsten Schritt 1 oder 3; verlorene Tombstones bedeuten nur
  stehenbleibende Ressourcen.
- Keine neue State-Version, kein neues Feld in `state.json`; der Sync liest die Datei sonst nicht.

### 3.2 Umsetzung

- `events/store.py`: `write` liest vor dem Schreiben die State-Kopie (IDs, `activity`, `type`) und ruft
  `tombstones.before_write(storage, key, previous, written_ids)` (Schritt 1), schreibt die Bestandsdateien und ruft
  `tombstones.after_write(storage, key, removed, now)` (Schritt 3). Neues Modul `events/tombstones.py` (lesen, prüfen,
  verwerfen, vermerken, bereinigen, schreiben). Die Laufzeit kommt vom Aufrufer (eine Zeit je Lauf).
- `deletion._drop_store`: nach erfolgreichem Entfernen `tombstones.forget(storage, key)`.
- `storage/migration.py` `execute`: vor dem ersten Schreibvorgang `rewrite` nach `state/events/` eine vorhandene
  Tombstone-Datei entfernen.
- Keine Änderung an `merge`, `resolve_panda`, Löschphase, Schutzregeln oder `runs`.

## 4. Kalender und Aufgabenliste: Löschen (D327)

### 4.1 Begriffe

- **Ressourcenname:** Termin `n = sha256("upb-sync-calendar-v1\0" + key + "\0" + id)[:32]` (D104), Aufgabe
  `sha256("upb-sync-tasks-v1\0" + key + "\0" + cmid)[:32]` (§6.2), jeweils `<n>.ics`. Beide sind aus Bestand und ID
  bzw. cmid berechenbar, ohne Dienststand.
- **Tombstone eines Termins** `(key, id)`: Eintrag in `state/event-tombstones.json` des Schnappschusses.
- **Darstellbar** ist ein Termin, wenn er eine Ressource ergibt (Zeitpunkt nicht `unknown`, Body ≤ 64 KiB, kein Secret);
  eine Aufgabe, wenn §6.1 sie ableitet.

### 4.2 Regeln (je Collection gleich)

| # | Fall | Folge |
|---|---|---|
| D1 | Tombstone `(key, id)`, Bestand `key` vorhanden und gültig, `id` nicht in ihm, Ressource `name(key, id)` in der Liste | DELETE mit `If-Match` |
| D1t | Tombstone `(key, id)` eines **Fälligkeitstermins** (`type` ∈ `submission`, `closes`) mit `activity = c`, Bestand `key` vorhanden und gültig, keine Aufgabe `(key, c)` mehr ableitbar, kein Fälligkeitstermin von `c` mehr im Bestand (auch keiner mit `unknown`; Code-Review Runde 1, CCI-R1), Ressource `name(key, c)` in der Aufgabenliste | DELETE mit `If-Match`. Tombstones anderer Termine der Aktivität (`opens`, `cutoff`, Beurteilung) löschen nie eine Aufgabe (Review-Runde 4, CCS-R5) |
| D2 | Bestand fehlt und steht in `retired_stores` (D289) | DELETE jeder eigenen Ressource, die der Dienststand diesem Bestand zuordnet |
| D3 | Termin steht im gültigen Bestand, ergibt aber keine Ressource mehr (`unknown`, zu groß, Secret), und seine Ressource steht im Kalender | DELETE mit `If-Match`. Gilt nur für Termine: eine Aufgabe, die nicht ableitbar ist, ohne dass ein Fälligkeitstermin einen Tombstone hat, bleibt (D8; Review-Runde 4, CCS-R6) |
| D4 | fremde Ressource (Name nicht `<32 hex>.ics`) | DELETE mit `If-Match` in jeder Runde (D98 unverändert; Frage F-CC5) |
| D5 | Tombstone `(key, id)`, aber `id` steht wieder im Bestand | nichts (der Bestand gewinnt) |
| D6 | Bestand ungültig | keine DELETEs und keine PUTs für ihn; `calendar_deletion_deferred`, `comparison=invalid`; Runde `incomplete` |
| D7 | Tombstone-Datei ungültig | kein D1/D1t in dieser Runde; `comparison=invalid`; Runde `incomplete` |
| D8 | jede andere eigene Ressource, die nicht Soll ist (Bestand fehlt ohne `retired_stores`, teilweise neu aufgebaut, Dienststand verloren, vor dem Update gelöscht, Tombstone abgelaufen; Aufgabe, deren Fälligkeitstermin ohne Tombstone fehlt) | bleibt; Kennzahl `items_orphaned` bzw. `tasks_orphaned`; der Operator kann sie von Hand löschen (R5) |

- **PUTs** (Anlegen, Ändern, Markieren, Erledigen) laufen für jeden gültigen Bestand in jeder Runde, wie bisher.
- **Unverändert:** KH1 (kein `state.json`, ungültig, andere Version oder `migration.json` → keine Runde),
  `If-Match`/`If-None-Match`, 412, Liste, die Fälle aus calendar-sync §6.2 (Ausnahme für Aufgaben: §6.4), deren
  Spalte „nur nach §7“ jetzt auf D1–D8 verweist. **KH4** gilt je Collection: Scheitern > 10 % der Schreib-Requests
  einer Collection (mindestens 3), endet deren Teil der Runde; die andere läuft weiter.
- **Entfallen:** KH0, KH1a (ersetzt durch D6), KH2, KH3, die Bestätigung über einen späteren Exit 0, der
  Dienststandteil `deferred`, jede Ableitung einer Löschung aus dem Unterschied zwischen Kalender und Bestand.
  Aus Runde 1 und 2 entfallen außerdem „bestätigte Bestände“ (`runs[].stores`, D317), die Regeln L1–L7 (D318), die
  Eigenschaft `X-UPB-SYNC-STORE` und der REPORT K6 (D325).
- Der Dienststand bleibt für ETag und Inhalts-Hash (calendar-sync §6.4) und für D2 nötig; für D1, D1t, D3 und D4 nicht.
- **D1t über den Typ statt über die gemerkte ID:** Der Dienst müsste die ID des Fälligkeitstermins sonst im
  Dienststand merken und verlöre sie mit ihm. Die Typprüfung ist gleich sicher: Eine Aufgabe entfällt nur, wenn
  keiner ihrer Fälligkeitstermine mehr im Bestand steht und der Sync einen davon in der laufenden Linie des Bestands
  ausdrücklich entfernt hat (nach einem Verlust verwirft Schritt 1 alle alten Tombstones).

### 4.3 Fälle

| Fall | heute | neu |
|---|---|---|
| Szenario 3: A dauerhaft Exit 1, B verliert 6 von 10 | Sync löscht im nächsten Lauf; Kalender löscht, wenn KH2 nicht greift, sonst nie (kein Exit 0) | Lauf 1: Sync stellt zurück, Kalender markiert die 6. Lauf 2: Sync entfernt sie, 6 Tombstones → 6 DELETEs (D1) |
| Erstlauf, Pilot, Einzelquelle | KH0: nichts | kein Entfernen aus einer State-Kopie → keine Tombstones → nichts gelöscht |
| `state/` ganz verloren | KH1, KH0 bis Exit 0, KH2 | Tombstones, Bestände und Dienststand weg → nichts gelöscht; neu aufgebaute Bestände ergeben PUTs; alte Ressourcen bleiben (D8, R5) |
| Bestand A verloren, per Pilot oder bei ausfallender Teilquelle teilweise neu aufgebaut (CCS-R1, CCS-R5) | KH3/KH0 | Neuaufbau ohne Vorgänger → alte Tombstones von A verworfen, keine neuen; künftiger Termin X der ausgefallenen Teilquelle bleibt (D8); liest ein späterer Lauf X wieder, ist X Soll; entfernt der Sync X später ausdrücklich, folgt D1 |
| Öffnungstermin O einer Aktivität entfernt (Tombstone), Fälligkeitstermin D bleibt; später Verlust und Teilneuaufbau ohne D (CCS-R5 A) | — | Tombstone von O verworfen (Schritt 1); und selbst ohne Verlust löscht er die Aufgabe nie (kein Fälligkeitstyp) → Aufgabe bleibt (D8) |
| X wieder geschrieben, Abbruch danach; später Verlust und Teilneuaufbau ohne X (CCS-R5 B) | — | Tombstone von X vor dem Schreiben entfernt (Schritt 1); nach dem Verlust ohnehin alle verworfen → X bleibt |
| Pilot nach Verlust liefert nur den Öffnungstermin einer Aktivität (Teilquelle der Fälligkeit aus) (CCS-R6) | — | Aufgabe nicht ableitbar, aber kein Tombstone eines Fälligkeitstermins → bleibt (D8) |
| Dienststand verloren | KH0/KH2 nach Verlust | D1, D1t, D3 und D4 unverändert (Namen berechenbar); nur D2 betrifft nach dem Verlust keine Ressource mehr (D8) |
| Teilquelle fällt dauerhaft aus (z. B. Monatsansicht) (CCS-R3) | Exit 1, nie bestätigt | die übrigen Teilquellen löschen wie im Sync; was der Sync wegen fehlender Abdeckung behält, bleibt auch im Kalender |
| ein Bestand ungültig | keine DELETEs in der ganzen Runde | nur er bleibt unverändert (D6); andere löschen weiter |
| Termin mit `unknown` statt Zeitpunkt | gelöscht (nicht Soll) | gelöscht (D3) |
| Ersetzung `panda:cm:<c>:submission` → `panda:event:<n>`, Umzug in einen anderen Bestand | Diff | Tombstone der alten ID → DELETE der alten Ressource, PUT der neuen; die Aufgabe `(key, c)` bleibt, weil sie ableitbar bleibt (D1t greift nicht) |
| Kurs außerhalb des Fensters gelöscht | `retired_stores` → sofort | unverändert (D2), auch für seine Aufgaben |
| Termin, der vor dem Update aus einem Bestand entfernt wurde | Diff | kein Tombstone → bleibt (D8, D328) |

## 5. Markierung zurückgestellter Termine und Aufgaben (D311, D312, D315, D319)

### 5.1 Welche

Ein Termin `<id>` im Bestand `<key>` ist **markiert**, wenn `state.deferred` des Schnappschusses einen dieser
Kandidaten hält:

- `event:<key>:<id>` (Bereich `events:<key>`, M, H2, H3);
- `course:<n>` und `<key>` = `course-<n>` (Bereich `panda:course-list`, Fensterschutz oder H2/H3 der Kursliste): alle
  Termine des Bestands;
- `semester:<sem>` und `<key>` ∈ {`general-<sem>`, `timetable-<sem>`}: alle Termine beider Bestände.

Eine **Aufgabe** ist markiert, wenn ihr Fälligkeitstermin (§6.1) markiert ist. Andere Kandidaten (`file:`,
`activity:`, `section:`, `announcement:`) markieren nichts; die Termine einer verschwundenen Aktivität sind eigene
`event:`-Kandidaten. Kandidaten zu Beständen, die nicht im Schnappschuss stehen, werden ignoriert. Zerlegung:
`event:` + Schlüssel nach `EVENTS_KEY` + `:` + Rest (IDs enthalten Doppelpunkte, Schlüssel nie).

### 5.2 Form (B10)

- `STATUS:CANCELLED` (zwei L). Bei `binding: false` ersetzt es `STATUS:TENTATIVE`, bei Aufgaben `NEEDS-ACTION` bzw.
  `COMPLETED`, weil `STATUS` je Komponente nur einmal stehen darf. `COMPLETED` und `PERCENT-COMPLETE` einer erledigten
  Aufgabe bleiben stehen.
- `DESCRIPTION`: erste Zeile `CANCELED` (Schreibweise des Nutzers, D312), danach unverändert die übrigen Zeilen.
  Escaping und Faltung wie bisher; der Zeilenumbruch ist `\n` im TEXT-Wert.
- Sonst ändert sich nichts. Ein unmarkierter Termin ergibt bytegleich den heutigen Body (Golden-Test CC9); nach dem
  Update entsteht also kein PUT für unveränderte Termine.
- Die Markierung ändert `sha256`: Markieren und Entmarkieren ist ein PUT mit `If-Match`, ohne neue Fälle.

### 5.3 Ablauf

1. Lauf N: Der Sync stellt `event:<key>:<id>` zurück; der Termin bleibt im Bestand. Runde danach: PUT mit
   Markierung.
2. Lauf N+1: Der Sync bestätigt und entfernt den Termin; `store.write` legt den Tombstone an. Runde: DELETE (D1);
   war er ein Fälligkeitstermin und ist die Aufgabe nicht mehr ableitbar, auch sie (D1t).
3. Liefert die Quelle den Termin in Lauf N+1 wieder, verwirft der Sync den Kandidaten (`drop`, D284 (5)). Runde: PUT
   ohne Markierung.
4. Ein Lauf, in dem der Bereich nicht entschieden wird, lässt `state.deferred` und damit die Markierung stehen.

## 6. Aufgabenliste (D313, D314, D316, D322–D324)

### 6.1 Welche Aufgaben

**Grundsatz (Review-Runde 1, CCS-R2):** Eine Aufgabe ergibt sich allein aus dem Terminbestand und lebt genau so lange
wie ihr Fälligkeitstermin. Das Manifest liefert nur Zusätze (Aktivitätsname, `submitted`); fehlt der
Aktivitätseintrag, bleibt die Aufgabe. Grund: Die Löschphase entfernt den Aktivitätseintrag einer verschwundenen
Aktivität (`deletion.py:298`) auch dann, wenn die Löschung ihrer Termine zurückgestellt ist.

Je Kursbestand `course-<id>` und Aktivität `<cmid>` höchstens eine Aufgabe, wenn der Bestand einen Fälligkeitstermin
dieser Aktivität hat. Das **Modul** steht im Termin selbst (B11): Nur `url` =
`https://panda.uni-paderborn.de/mod/<modul>/view.php?id=<cmid>` mit `<modul>` ∈ {`assign`, `quiz`, `workshop`} und
`id` = `activity` zählt; jede andere oder fehlende URL ergibt keine Aufgabe.

| Modul | Fälligkeit (`DUE`) | Beginn |
|---|---|---|
| `assign` | Termin `submission`, sonst `closes` | `opens` |
| `quiz` | `closes` | `opens` |
| `workshop` (Abgabephase) | `submission` (`closesubmission`) | `opens` (`opensubmission`) |

- Termine der Aktivität sind die mit `activity` = `<cmid>` in diesem Bestand. Gibt es mehrere eines Typs (etwa durch
  Überschreibungen), gilt der früheste nach `sort_key` (eine Frist lieber zu früh als zu spät; D322).
- Ohne Fälligkeit mit Zeitpunkt (`time.kind` ≠ `unknown`) keine Aufgabe; ein Beginn mit `unknown` entfällt.
- `cutoff`, `grading-opens`, `grading-closes`, Prüfungen, Vorlesungen und alle Termine aus PAUL und Uni-Web werden
  keine Aufgaben. Alle Termine bleiben unverändert im Kalender (D313 (3)).

### 6.2 Abbildung `VCALENDAR` mit genau einem `VTODO`

| Eigenschaft | Regel |
|---|---|
| Ressourcenname, `UID` | `n = sha256("upb-sync-tasks-v1\0" + <key> + "\0" + <cmid>)`, 32 kleine Hexziffern; `<n>.ics`, `UID:<n>@upb-sync`. Stabil, solange Kurs und cmid bleiben (Garantie 6); andere Domäne als Termine |
| `DTSTAMP`, `LAST-MODIFIED` | Zeitpunkt des PUT (nicht im Inhalts-Hash) |
| `DUE` | wie `DTSTART` eines Termins: `;TZID=Europe/Berlin:` bzw. `;VALUE=DATE:` (bei `date` das Ende `end`, inklusiv als Tag der Fälligkeit) |
| `DTSTART` | Beginn nur, wenn er denselben Werttyp wie `DUE` hat und früher ist (RFC 5545 §3.8.2.3); sonst kein `DTSTART` |
| `SUMMARY` | `<Kursname>: <Aktivitätsname>` mit dem Namen aus `manifest.activities.<cmid>.name`; fehlt der Eintrag, der `title` des Fälligkeitstermins; ohne Kursname nur dieser Name. Option B (D316): vor dem Beginn mit Präfix `[ab TT.MM.] ` |
| `CATEGORIES` | Kursname wie bei Terminen |
| `URL` | `url` des Fälligkeitstermins, nur kanonisch nach spec §7.1 |
| `DESCRIPTION` | Zeilen in dieser Reihenfolge: `CANCELED` (nur markiert); `Ab: TT.MM.JJJJ hh:mm` bzw. `Ab: TT.MM.JJJJ` (nur mit Beginn, Ortszeit Europe/Berlin; Option A, D316); `Art: Aufgabe \| Test \| Workshop-Abgabe`; `Kurs: <Name>`; `Quelle: PANDA`; bei `ambiguous` der Hinweis wie bei Terminen; `Link: <URL>` |
| `STATUS` | `CANCELLED` (markiert), sonst `COMPLETED` (erledigt), sonst `NEEDS-ACTION` |
| `COMPLETED`, `PERCENT-COMPLETE` | nur erledigt: `COMPLETED:<UTC>` (§6.3) und `PERCENT-COMPLETE:100` |

- Feste `VTIMEZONE` wie bei Terminen, kein `TRANSP`, kein `METHOD`, Body höchstens 64 KiB, Text nur aus Feldern, die der
  Sync unter dem Register geschrieben hat, Prüfung gegen das Register vor dem PUT (wie calendar-sync §5).
- Deterministisch bis auf `DTSTAMP`/`LAST-MODIFIED` und, nur mit Option B, den Präfix vor dem Beginn.

### 6.3 Erledigt (D314, D323)

| Modul | erledigt, wenn … | `COMPLETED` |
|---|---|---|
| `assign` | `manifest.activities.<cmid>.submitted` gesetzt ist (ohne Aktivitätseintrag: offen) | dieser Wert |
| `quiz` | `manifest.reviews` mindestens einen Eintrag mit `cmid` und `finished` hat (Reviews bleiben bis zur Kurslöschung, D40) | frühester `finished` |
| `workshop` | nie automatisch (keine Quelle, B12) | — |

- **Neu im Sync:** optionales Feld `submitted` (UTC `JJJJ-MM-TTThh:mm:00Z`, Format `_STAMP` des Manifests) am
  Aktivitätseintrag einer Aufgabe. Liest der Lauf die Aufgabenseite und trägt die Statuszelle die Klasse
  `submissionstatussubmitted` (B12; auch bei Gruppenabgabe), bleibt ein vorhandener Wert, sonst wird die Laufzeit
  (auf die Minute) gesetzt. Zeigt die gelesene Seite einen anderen Status (`new`, `draft`, `reopened`, keine Klasse),
  entfällt das Feld. Liest der Lauf die Seite nicht (A1-Gate, D39), bleibt der gespeicherte Wert wie `status`.
  Sprachunabhängig, ohne neuen Request. Keine neue State-Version; ältere Builds lehnen ein Manifest mit dem Feld ab.
- Der Dienst liest dafür zusätzlich `manifest.activities.<cmid>.{name, submitted}` und
  `manifest.reviews.*.{cmid, finished}`.
- Eine verschwundene Aktivität, deren Fälligkeitstermin zurückgestellt ist, bleibt als Aufgabe stehen, markiert
  (§5.1), mit dem Titel des Termins und ohne `submitted` (der Eintrag fehlt); erst der Tombstone des Termins entfernt
  sie (D1t). Wechselt sie dabei von erledigt auf offen, ist das eine Änderung bei uns (§6.4).

### 6.4 Häkchen des Nutzers (D314)

Abweichung von calendar-sync §6.2 nur für die Aufgabenliste:

| Soll | in der Liste | Dienststand | Aktion |
|---|---|---|---|
| ja | ja | `sha` gleich dem eigenen Soll, Listen-ETag ≠ gemerkter ETag (vom Nutzer geändert, z. B. abgehakt) | nichts senden, gemerkten ETag behalten |
| ja | ja | `sha` des Solls ≠ gemerkter `sha` (unsere Seite hat sich geändert) | PUT mit `If-Match` des Listen-ETags, überschreibt die Änderung des Nutzers |

- Einwegsync: Das Häkchen bleibt, bis sich die Aufgabe bei uns ändert (D314 (4)). Löscht der Nutzer die Aufgabe, legt
  die nächste Runde sie neu an. Eigene neue Aufgaben des Nutzers in dieser Liste sind fremd (D4).
- Ohne Dienststand (verloren) wird wie bisher einmal mit `If-Match` überschrieben (calendar-sync §6.4).

### 6.5 Beginn (D316, Option A+B als Entwurf; Nutzer gefragt)

- **A (Minimum, immer):** `DTSTART` und `DUE` nach §6.2, dazu die Zeile `Ab: …` in der Beschreibung (nach einer
  `CANCELED`-Zeile). Grund: aCalendar+ kennt bei Aufgaben nur die Fälligkeit.
- **B (Entwurf):** Bis zum Beginn trägt `SUMMARY` den Präfix `[ab TT.MM.] `. Die Abbildung hängt dann von der Uhrzeit
  ab: Der Dienst bestimmt in jedem Takt die Menge der Aufgaben, deren Beginn erreicht ist, und nimmt sie in den Digest
  auf. Ab dem Beginn ändert sich der Digest, die nächste Runde (spätestens nach einem Takt von 60 s) schreibt die
  Aufgabe ohne Präfix (PUT mit `If-Match`; ein Häkchen davor wird dabei überschrieben, §6.4).
- **C (nicht vorgesehen):** Aufgabe erst ab dem Beginn anlegen.
- Wählt der Nutzer nur A, entfallen der Präfix, der Zeitanteil des Digests und Test CC23 (B-Teil); der Rest bleibt.

### 6.6 Collection und Policy (D324)

- Aufgabenliste `<auf>` = `<home>upb-sync-tasks/`, Anzeigename `UPB Sync Aufgaben`, `supported-calendar-component-set`
  nur `VTODO`. Finden, Anlegen (MKCALENDAR nur nach K1 404 auf genau `<auf>`), Übernehmen (vorhandene Collection mit
  `VTODO` in `supported-calendar-component-set`) wie beim Kalender (D103).
- Policy request-policy §2.7: K1 auch auf `<auf>`, K2 auch auf `<auf>` mit festem Body (Anzeigename, nur `VTODO`,
  `calendar-timezone`), K3 auf `<kal>` oder `<auf>`, K4 auf `<kal><32 hex>.ics` oder `<auf><32 hex>.ics` (Body ein
  `VCALENDAR` mit genau einem `VEVENT` bzw. `VTODO`), K5 direktes Kind von `<kal>` oder `<auf>` aus dem letzten K3
  derselben Collection. Keine neue Methode, kein neuer Header.
- **Fehler je Collection:** `dav_calendar_invalid` bzw. `dav_calendar_create_failed` für `<auf>` beenden nur den Teil
  der Aufgabenliste (Runde `incomplete`, Backoff wie bisher); der Kalender wird abgeglichen. Netz-, Anmelde- und
  Serverfehler beenden die ganze Runde wie bisher.
- Reihenfolge je Runde: Kalender (Liste, PUTs, DELETEs), danach Aufgabenliste (Liste, PUTs, DELETEs); streng
  nacheinander.

## 7. Schnappschuss, Dienststand, Status, Log (D321, D327)

- `snapshot.read` liest unter der Ablagesperre zusätzlich `state/event-tombstones.json` (fehlt sie, ist sie leer;
  ungültig → D7), `state.deferred`, `manifest.activities.*.{name, submitted}` und `manifest.reviews.*.{cmid,
  finished}`; es bildet `tombstones` und `marked` (§5.1). Größengrenze 32 MiB gesamt wie bisher.
- **Digest:** wie bisher, dazu SHA-256 der Tombstone-Datei, `marked`, je Aktivität `name`, `submitted` und die
  `finished`-Werte je cmid; mit Option B im Dienst zusätzlich die Menge der Aufgaben mit erreichtem Beginn. Eine
  einmalige zusätzliche Netzrunde nach dem Update ist hinnehmbar.
- **`calendar-sync.json` Version 2:** `{version: 2, calendar_sha256, items, last_round, tasks}`; `tasks` ist `null`
  oder `{calendar_sha256, items}` (gleiches Schema wie oben); `deferred` entfällt. Eine Datei Version 1 wird gelesen:
  `items` und `last_round` bleiben, `deferred` wird verworfen, `tasks` ist `null`; geschrieben wird Version 2. Ältere
  Builds behandeln Version 2 als fehlend (je Termin einmal PUT mit `If-Match`).
- `last_round.status`: `complete`, `incomplete` (D6, D7, KH4, 412, Signal, Netz-, Server- oder Collection-Fehler);
  `deferred` kommt nicht mehr vor und wird beim Lesen als `complete` behandelt.
- **Log:** `calendar_deletion_deferred` (Code unverändert, `warning`) nur noch mit `comparison=invalid` (D6, D7);
  `kh0`, `kh1a`, `kh2`, `kh3` entfallen. Neue Kennzahlen in `reconcile_end`: `items_marked`, `items_orphaned` (D8) und
  für die Aufgabenliste mit Präfix `tasks_` (`tasks_events`, `tasks_created`, `tasks_updated`, `tasks_deleted`,
  `tasks_unchanged`, `tasks_skipped`, `tasks_failed`, `tasks_kept_by_user`, `tasks_marked`, `tasks_completed`,
  `tasks_orphaned`); `deletions_deferred` entfällt. Neue `step`-Werte `tasks_created`, `tasks_adopted`. Weitere
  Kennzahlzeilen nur nach einer Änderung (D149). Im Sync: `events_inventory_invalid` mit `comparison=tombstones`.
  Kein neuer Fehlercode; spec §7.3 erhält einen Nachtrag.

## 8. Tests (Pflicht → Test, Test zuerst)

DAV-Mock wie calendar-sync §13, erweitert um eine zweite Collection mit `supported-calendar-component-set` und einen
Schalter „VTODO abgelehnt“; End-to-End-Harness wie deletion §9 (`services/sync/tests/test_deletion_kills.py`:
`Scenario`, `run_once`, `_calendar`).

| # | Pflicht | Test (Datei) | Erwartung |
|---|---|---|---|
| CC1 | Tombstone je Entfernen (D326) | `packages/core/tests/events/test_tombstones.py` (neu), `test_store.py` | mit Vorgänger: weniger IDs → je fehlender ID ein Tombstone mit Laufzeit, `activity` und `type`; gleiche oder mehr IDs → keiner; wieder geschriebene ID → ihr Tombstone entfällt; ohne Vorgänger (State-Kopie fehlt oder ungültig, Kopie nur in `data/`) → alle Tombstones des Bestands verworfen, keine neuen; Bestandsdateien bytegleich wie vor dem Paket; Tombstone-Datei nur geschrieben, wenn sich etwas ändert |
| CC2 | Gründe (D326) | `services/sync/tests/test_deletion.py`, `packages/core/tests/events/test_panda_events.py` | freigegebene Löschung, Ersetzung `panda:cm:` → `panda:event:`, Umzug zwischen Beständen (Tombstone nur im alten Bestand), Ersatz eines PAUL-Monats → je Tombstone; zurückgestellter Kandidat, Pilot, Einzelquelle, Erstlauf, Neuaufbau nach Verlust → keiner |
| CC3 | Bereinigen, Grenzen, Reihenfolge (CCS-R5) | `test_tombstones.py` | älter als 90 Tage → entfernt; über 20 000 → älteste entfernt; `_drop_store` → Tombstones des Bestands entfernt; ungültige Datei → leer gelesen, `events_inventory_invalid` (`comparison=tombstones`), beim nächsten Schritt 1 oder 3 neu geschrieben; Secret in einer ID → kein Schreiben; Spion auf `write_json`: Schritt 1 (Verwerfen bzw. Entfernen wieder geschriebener IDs) vor den Bestandsdateien, Schritt 3 (neue Tombstones) danach |
| CC4 | Löschregeln D1–D8 (D327) | `services/calendar-sync/tests/test_reconcile.py` | jede Zeile §4.2 positiv und negativ, für beide Collections; PUTs laufen in jeder Zeile; eigene Ressource ohne Tombstone, nicht Soll → nie DELETE, gezählt als `orphaned`; Namen ohne Dienststand berechnet; kein Wert `kh*`, keine Bestätigung über `runs` |
| CC5 | Szenario 3 | `test_reconcile.py`, `test_service.py` | `runs` nur mit Exit 1; Bestand B ohne 6 Termine, 6 Tombstones → 6 DELETEs; Ressourcen von A ohne Tombstones bleiben; 60 % eigene Löschungen → kein Zurückstellen |
| CC6 | Verlust, Neuaufbau, alte Tombstones (CCS-R1, CCS-R5) | `test_service.py`, `services/sync/tests/test_calendar_confirmation.py` | für beide Collections: `state/` ganz leer → 0 DELETE außer Fremdem; Bestand A fehlt → 0 DELETE für A; A per Pilot bzw. ohne eine Teilquelle neu aufgebaut, B mit Tombstones → nur B gelöscht, künftiger Termin X von A bleibt über weitere Gesamtläufe; **alter Tombstone überlebt nicht:** Tombstone für X (bzw. für den Öffnungstermin O einer Aktivität) von vor dem Verlust, `state/events/A.json` gelöscht, Teilneuaufbau ohne X bzw. ohne den Fälligkeitstermin → Tombstone verworfen, Termin X und Aufgabe bleiben; `calendar-sync.json` verloren → D1, D1t, D3, D4 unverändert |
| CC7 | Dauerhaft fehlende Teilquelle (CCS-R3) | `services/sync/tests/test_calendar_confirmation.py` (neu) | Monatsansicht fällt in jedem Lauf aus: Termine, die ICS und HTML vollständig abdecken und der Sync entfernt, werden im Kalender gelöscht; Termine, die der Sync mangels Abdeckung behält, bleiben in beiden |
| CC8 | Ungültige Eingaben | `test_reconcile.py`, `test_service.py` | ungültiger Bestand → für ihn weder PUT noch DELETE, andere normal, `comparison=invalid`, `incomplete` (ersetzt KH1a); ungültige Tombstone-Datei → kein D1/D1t, D2–D4 laufen, `incomplete` |
| CC9 | Markierung im Body (D312) | `test_ical.py` | `STATUS:CANCELLED` genau einmal, auch bei `binding: false` und bei erledigter Aufgabe; `DESCRIPTION` beginnt mit `CANCELED\n`; Escaping, Faltung, CRLF; deterministisch; `sha256` markiert ≠ unmarkiert; unmarkierter Termin bytegleich zum Golden-Body vor dem Paket |
| CC10 | Lebenslauf der Markierung (D311, D319) | `test_service.py` | zurückgestellt → genau ein PUT mit `If-Match`, markiert; Runde ohne Änderung → kein Schreib-Request; Tombstone → DELETE; Termin wieder da → PUT ohne Markierung; `course:<n>` → alle Termine und Aufgaben von `course-<n>` markiert, `semester:<sem>` → beide Bestände; danach `retired_stores` → DELETE (D2) |
| CC11 | `retired_stores` | `test_reconcile.py`, `test_service.py` | Bestand fehlt, in `retired_stores` → DELETE aller ihm im Dienststand zugeordneten Ressourcen ohne weitere Bedingung (DEL18 bleibt grün); fehlt, nicht in `retired_stores` → 0 DELETE (D8) |
| CC12 | Dienststand Version 2 | `packages/core/tests/storage/test_calendar_state.py`, `test_service.py` | Schema §7; Version 1 mit `deferred` (`kh2`, `kh3`) gelesen, `items` bleiben (kein Neu-PUT nach dem Update), als Version 2 geschrieben; `last_round.status: deferred` gelesen; unbekanntes Feld → fehlend |
| CC13 | Log | `test_service.py`, `tests/test_contract_docs.py` | `calendar_deletion_deferred` nur mit `invalid`; Kennzahlen §7; nur Positivliste; spec §7.3 gleich dem Code (EC4) |
| CC14 | Ende zu Ende (Szenario 3) | `services/sync/tests/test_calendar_confirmation.py` | echter Sync mit Mock-Quellen, Kurs A mit unbekannter Aktivitätsseite (Exit 1), Kurs B verliert 6 von 10: Runde nach Lauf 1 → 6 markiert, 0 DELETE; nach Lauf 2 (wieder Exit 1) → 6 DELETE, A unverändert; Variante: Termine kommen in Lauf 2 zurück → Markierung weg, 0 DELETE |
| CC15 | Kill-Matrix Sync (§9.1) | `services/sync/tests/test_deletion_kills.py` | jede Zeile §9.1 |
| CC16 | Kill- und Fehler-Matrix Dienst (§9.2, §9.3) | `services/calendar-sync/tests/test_round.py`, `test_service_process.py` | jede Zeile §9.2, §9.3 |
| CC17 | Bestehende Tests | B9 | KH-Tests durch CC4–CC11 ersetzt; `test_deletion_kills.py` K6 erwartet nach dem Kill keinen DELETE (statt `kh3`) und nach `retired_stores` das Löschen; CS6 unverändert grün bis auf die Zeile „nur nach §7“ |
| CC18 | Aufgaben bilden und löschen (D313, D322, CCS-R5, CCS-R6) | `services/calendar-sync/tests/test_ical.py`, `test_tasks.py` (neu) | Tabelle §6.1 je Modul; Modul aus `url` (anderes Modul, fehlende URL, `id` ≠ `activity` → keine); mehrere Termine eines Typs → frühester; Beginn mit anderem Werttyp oder nicht früher → kein `DTSTART`; Aktivität fehlt im Manifest → Titel des Fälligkeitstermins, offen; Aktivität verschwunden, Fälligkeitstermin zurückgestellt → Aufgabe bleibt markiert; Tombstone des Fälligkeitstermins und keine Aufgabe mehr ableitbar → DELETE (D1t); Tombstone des Öffnungs- oder `cutoff`-Termins → nie DELETE; nur Öffnungs- oder `cutoff`-Termin vorhanden, Fälligkeitstermin fehlt ohne Tombstone (auch `unknown`) → Aufgabe bleibt (D8, nicht D3); Ersetzung des Fälligkeitstermins → Aufgabe bleibt; Tabelle §6.2 je Eigenschaft; UID verschieden vom Termin gleicher ID |
| CC19 | Erledigt (D314, D323) | `services/sync/tests/sources/test_panda_assign.py`, `packages/core/tests/storage/test_manifest.py`, `test_tasks.py` | Klasse `submissionstatussubmitted` (auch Gruppenabgabe) → `submitted` gesetzt und über Läufe gleich; `new`, `draft`, `reopened`, ohne Klasse → entfernt; Seite nicht gelesen → bleibt; Schema `_STAMP`; Test mit `finished` → `COMPLETED` frühester Wert; Workshop nie; `STATUS:COMPLETED`, `COMPLETED`, `PERCENT-COMPLETE:100`; offen → `NEEDS-ACTION` ohne `COMPLETED` |
| CC20 | Häkchen des Nutzers (§6.4) | `test_reconcile.py`, `test_service.py` | fremder ETag bei gleichem eigenem `sha` → 0 Requests über drei Runden; unsere Änderung → PUT mit `If-Match`; vom Nutzer gelöscht → PUT mit `If-None-Match: *`; Kalender-Termine weiter nach calendar-sync §6.2 überschrieben |
| CC21 | Collection und Policy (D324) | `test_dav.py`, `net/test_policy_dav.py` | `<auf>` 404 → genau ein MKCALENDAR mit nur `VTODO` und Anzeigename; vorhanden mit `VTODO` → übernommen; nur `VEVENT` → `dav_calendar_invalid`, Kalender trotzdem abgeglichen; K1–K5 auf `<auf>` positiv; andere Pfade, `<home>` selbst, Kind einer anderen Collection, REPORT → abgelehnt, Δ0 |
| CC22 | Beginn Option A (D316) | `test_tasks.py` | Zeile `Ab: …` nach `CANCELED`, vor `Art:`; Zeitpunkt und Datum; ohne Beginn keine Zeile |
| CC23 | Beginn Option B (D316) | `test_tasks.py`, `test_service.py` | vor dem Beginn Präfix `[ab TT.MM.] `; Uhr über den Beginn gestellt → Digest ändert sich, nächster Takt → genau ein PUT ohne Präfix; danach kein weiterer PUT |
| CC24 | KH4 je Collection | `test_service.py` | Server lehnt jeden `VTODO`-PUT ab → Teil Aufgabenliste endet nach KH4, Kalender schreibt und löscht weiter |
| CC25 | Update (D328) | `test_service.py` | Kalender mit Ressourcen eines Builds vor dem Paket, darunter eine, deren Termin vor dem Update entfernt wurde: erste Runde → 0 PUT für unveränderte Termine, 0 DELETE für die alte, `items_orphaned` = 1; Fremdes wie bisher gelöscht |
| CC26 | Umstellung Version 1 → 2 (D326) | `packages/core/tests/storage/test_migration.py` | Umstellung schreibt Bestände ohne Tombstones; eine vorhandene `state/event-tombstones.json` ist vor dem ersten Bestandsschreiben entfernt; danach erzeugt der erste Lauf für die umgestellten Bestände Tombstones nur für IDs, die er entfernt |

## 9. Fehlerinjektion

### 9.1 Kill-Matrix Sync

Injektion wie deletion §10 (`Injector` an jedem Schreibvorgang). Referenz: derselbe Lauf ohne Kill.

| # | Kill nach … | Zustand danach | Erwartung |
|---|---|---|---|
| KS1 | Schritt 3 fehlt: Bestandsdateien geschrieben, vor der Tombstone-Datei | ID fehlt im Bestand, kein Tombstone | Runde: kein DELETE (Ressource bleibt, `orphaned`); Folgelauf erzeugt keinen Tombstone (der Vorgänger hat die ID schon nicht mehr); Rest wie R5 |
| KS1a | State-Kopie geschrieben, vor `data/` | wie KS1 | wie KS1; `data/` wird im Folgelauf gleich geschrieben |
| KS2 | Schritt 1 (Tombstone einer wieder geschriebenen ID entfernt), vor den Bestandsdateien | kein Tombstone, ID noch nicht im Bestand | Runde: kein DELETE, kein PUT; Folgelauf schreibt die ID → PUT; nie ein veralteter Tombstone (CCS-R5 B) |
| KS2a | Schritt 1 ohne Vorgänger (alle Tombstones des Bestands verworfen), vor den Bestandsdateien | Bestand fehlt, keine Tombstones | Runde: nichts gelöscht; Folgelauf baut den Bestand ohne Tombstones auf |
| KS3 | Tombstone-Datei (atomar, Schritt 1 oder 3) | alt oder neu, nie halb | mit neuer Datei = Referenz |
| KS4 | Phase 1 eines Umzugs (Zielbestand geschrieben, alte Kopie noch da) | ID in beiden Beständen, kein Tombstone | Runde: Ressource im Zielbestand angelegt, alte bleibt; Folgelauf entfernt die alte Kopie mit Tombstone → DELETE; Ergebnis = Referenz |
| KS5 | State-Speichern der Löschphase (`state.deferred`) | Bestände und Tombstones neu, `state.deferred` alt | Markierungen alt bis zum nächsten Lauf; Löschungen nach Tombstones = Referenz |
| KS6 | State-Speichern des Kurses mit neuem `submitted` | Manifest alt oder neu (atomar) | Aufgabe offen bzw. erledigt; der nächste Lauf setzt denselben Wert |

Für jede Zeile: Der Kalender löscht nie eine Ressource, deren ID die Bestandsdatei noch enthält oder für die der Sync
nichts entfernt hat, und nie eine Aufgabe, deren Fälligkeitstermin nicht ausdrücklich entfernt wurde. Zusätzlich je
Zeile: danach Verlust von `state/events/<key>.json` und Teilneuaufbau ohne die betroffene ID → kein DELETE.

### 9.2 Kill-Matrix Dienst (Runde)

SIGKILL des Dienstes nach dem k-ten Schreib-Request (k = 1 … n; Termin markieren und entmarkieren, Aufgabe anlegen,
erledigen und markieren, DELETE nach D1, D1t, D2, D3, D4 in beiden Collections) und vor dem Speichern von
`calendar-sync.json`.

| # | Kill | Erwartung nach Neustart und einer Runde |
|---|---|---|
| KK1 | nach PUT eines Termins | Liste zeigt neuen ETag; `items` alt → PUT mit `If-Match` (gleicher Inhalt) oder Übernahme; Kalender = Referenz |
| KK2 | nach PUT einer Aufgabe | wie KK1; die Regel §6.4 greift nicht, weil der gemerkte `sha` alt ist |
| KK3 | nach DELETE nach Tombstone | Ressource fehlt; der Tombstone steht noch, die Ressource nicht mehr in der Liste → nichts; Collection = Referenz |
| KK4 | während des Speicherns von `calendar-sync.json` | atomar: alter oder neuer Stand; beide Collections = Referenz |
| KK5 | zwischen Kalender- und Aufgabenteil | Kalender fertig, Aufgabenliste alt; nächste Runde gleicht sie ab |

Für jede Zeile: kein DELETE ohne `If-Match`, keine Ressource gelöscht, die die Referenz behält, kein Häkchen des
Nutzers überschrieben, das die Referenz behält.

### 9.3 Fehler-Matrix Dienst

| # | Fehler | Erwartung |
|---|---|---|
| KF1 | 412 auf PUT oder DELETE | neue Runde sofort (calendar-sync §6.3) |
| KF2 | 4xx auf PUT (`dav_item_rejected`) | Termin bzw. Aufgabe bleibt alt, `items_failed`/`tasks_failed`, zählt für KH4 der Collection |
| KF3 | 5xx bzw. Netzfehler mitten in den DELETEs | Runde `incomplete`, Backoff; nächste Runde setzt fort (Tombstones stehen noch) |
| KF4 | 404 auf DELETE | als gelöscht gezählt (wie heute) |
| KF5 | > 10 % Schreibfehler einer Collection (mindestens 3) | KH4: deren Teil endet; die andere läuft (CC24) |
| KF6 | `state.json` mit ungültigem `submitted` | strenger Reader → KH1, keine Runde (der Sync schreibt nie so) |
| KF7 | MKCALENDAR auf `<auf>` scheitert | `dav_calendar_create_failed`, Aufgabenteil `incomplete`, Kalender abgeglichen |
| KF8 | Tombstone-Datei ungültig, zu groß oder mit Schlüssel außerhalb `EVENTS_KEY` | D7: kein D1/D1t, `comparison=invalid`, `incomplete` |

## 10. Docker-Abnahme (durch einen Subagenten, Abnahme durch den Root)

Wie calendar-sync §16 mit `services/calendar-sync/acceptance/acceptance.py radicale` (Wegwerf-Radicale hinter TLS,
synthetische `.env`, kein Uni-Verkehr). Seed per `compose run` bei gestopptem `calendar-sync`; jede Stufe: Seed,
`up -d --no-deps calendar-sync`, auf `reconcile_end` warten, Collections im Radicale-Container lesen.

1. `seed_payload` erhält zwei Aktivitäten (`assign` mit `opens` und `submission`, `quiz` mit `opens` und `closes`,
   je mit Modul-URL).
2. F (erweitert): zusätzlich `upb-sync-tasks/` mit Anzeigename „UPB Sync Aufgaben“ und nur `VTODO`; genau zwei
   Aufgaben; `DTSTART` und `DUE` mit `TZID`; `Ab: …` in der Beschreibung; Kalender unverändert mit allen Terminen;
   Fremdtermin gelöscht (D4).
3. H1 Markierung: `state.deferred` hält `event:course-72243:panda:event:2`, `runs` nur mit Exit 1 → Ressource von
   Termin 2 mit `STATUS:CANCELLED` und `DESCRIPTION:CANCELED\n…`, die anderen nicht.
4. H2 Tombstone (Szenario 3): Termin 2 aus dem Bestand entfernt, Tombstone `(course-72243, panda:event:2)`,
   `deferred` leer → Ressource gelöscht; ebenso die Aufgabe, deren Fälligkeitstermin entfernt wurde (`type`
   `submission`); ein Tombstone nur des Öffnungstermins der anderen Aktivität lässt deren Aufgabe stehen.
5. H3 Wiederauftauchen: Termin 3 markiert, dann wieder ohne → Bytes bis auf `DTSTAMP`/`LAST-MODIFIED` gleich der
   ursprünglichen Ressource.
6. H4 Ohne Tombstone: Termin 4 aus dem Bestand entfernt ohne Tombstone → Ressource bleibt, `items_orphaned` = 1;
   `general-WS2026-27` gelöscht ohne `retired_stores` → bleibt; mit `retired_stores` → gelöscht.
7. H5 Dienststand verloren: `calendar-sync.json` gelöscht, Tombstone für Termin 5 → Ressource gelöscht.
8. H6 Erledigt und Häkchen: `submitted` am `assign` → `STATUS:COMPLETED`, `PERCENT-COMPLETE:100`; die Quiz-Aufgabe
   per PUT im Radicale-Container als erledigt geändert → nach Neustart unverändert; danach Fälligkeit im Bestand
   geändert → überschrieben.
9. H7 Option B: Beginn in der Zukunft → `[ab TT.MM.] ` im Titel; Beginn in der Vergangenheit → ohne Präfix.
10. H8 Zweiter Start ohne Änderung → nur K1 und K3 (je Collection).
11. G (unverändert): read-only, nicht-root, keine Werte aus der Umgebung in Logs und `state/`.

Ausgabe nur „gleich“/„verschieden“, Exit-Codes und Zahlen. Bestanden, wenn alle Punkte grün sind.

## 11. Schritte (Test zuerst; je Schritt ein Conventional Commit)

| # | Schritt | Prüfung → erwartet |
|---|---|---|
| 0 | Dieses Doku-Delta (Paket `calendar-confirmation-spec`) → Review (Codex, sonst D71-Ersatz) → Freigabe nach D71; Antwort des Nutzers zu D316 und F-CC5 abwarten oder Empfehlung umsetzen (Blocker-Regel) | Review ohne high/critical; `git diff --check` sauber; Doku-Tests und `check-contracts` grün |
| 1 | `feat(events): record a tombstone for every event removed from a store` (CC1–CC3, CC26, CC15 KS1–KS4); Umstellung entfernt eine Tombstone-Datei vor dem ersten Bestandsschreiben | `uv run pytest packages/core/tests/events services/sync/tests -q` grün |
| 2 | `feat(panda): remember when the own submission was submitted` (CC19 Sync-Teil, KS6) | `uv run pytest services/sync/tests packages/core/tests/storage -q` grün |
| 3 | `feat(calendar-sync): mark deferred events as cancelled` (CC9) | `test_ical.py` grün |
| 4 | `feat(calendar-sync): read tombstones, markers, activities and reviews` (Schnappschuss, Digest) | `test_snapshot.py` grün |
| 5 | `feat(calendar-sync)!: delete only what the sync removed` (CC4–CC8, CC10–CC12, CC17, CC25) | `uv run pytest services/calendar-sync/tests packages/core/tests/storage -q` grün |
| 6 | `feat(net): allow the task list as a second DAV collection` (CC21 Policy) | `uv run pytest services/calendar-sync/tests packages/core/tests/net -q` grün |
| 7 | `feat(calendar-sync): mirror assignments, tests and workshops as tasks` (CC18–CC24) | `uv run pytest services/calendar-sync/tests -q` grün |
| 8 | `feat(calendar-sync): log markers, orphans and tasks` (CC13); spec §7.3 Nachtrag gegen Code | `uv run pytest services/calendar-sync/tests tests/test_contract_docs.py -q` grün |
| 9 | `test(sync): calendar deletion end to end and kill matrices` (CC7, CC14–CC16) | `uv run pytest services/sync/tests services/calendar-sync/tests -q` grün |
| 10 | `docs: describe tombstones, the cancelled marker and the task list` (README Kalender: Löschen nur nach ausdrücklicher Löschung des Syncs, Reste von Hand löschen, Markierung, Aufgabenliste lesend und schreibend freigeben) | Referenzsuche `kh0`, `KH0–KH3` in README → keine Treffer |
| 11 | `test(calendar-sync): extend the Radicale acceptance` (§10) | Docker-Abnahme bestanden |
| 12 | Abnahme: volle Suite, `check-contracts`, Docker-Abnahme durch einen Subagenten, unabhängiges Codereview | §13 |

## 12. Risiken

| # | Risiko | Gegenmaßnahme |
|---|---|---|
| R1 | Manche Kalenderprogramme blenden `STATUS:CANCELLED` aus, statt sie durchgestrichen zu zeigen (nicht geprüft) | dann wirkt die Markierung wie ein frühes Löschen während der Frist; die Zeile `CANCELED` bleibt sichtbar, wo der Termin gezeigt wird; Live-Prüfung L-CC1 |
| R2 | Der Kalender prüft Einbrüche nicht mehr selbst (KH2 entfällt): ein Fehler in den Schutzregeln des Syncs wirkt direkt | M, H2, H3 sind je Bestand getestet (deletion DEL11, DEL12); CC5, CC14; Nutzer: synchronisieren, nicht klug sein (D311) |
| R3 | Nach Verlust von `state/` baut der Sync Bestände nur aus den gelesenen Intervallen neu auf | im Kalender bleiben die alten Ressourcen stehen (keine Tombstones), statt wie bisher nach der KH2-Bestätigung zu entfallen |
| R4 | Ein Bestand fehlt ohne `retired_stores` (von Hand gelöscht; Kill im Semesterteil ohne Basis, D308) | seine Ressourcen bleiben (D8), Kennzahl `items_orphaned` |
| R5 | **Reste:** Eigene Ressourcen ohne Tombstone bleiben stehen: nach Verlust von `state/` oder eines Bestands, nach einem Kill zwischen Bestandsdatei und Tombstone-Datei (KS1, KS2), nach einer Kalenderpause über 90 Tage, für Termine, die der Sync vor dem Update entfernt hat (D328), und nach Verlust des Dienststands für die Ressourcen eines danach bewusst entfernten Bestands (D2) | Kennzahl `items_orphaned`/`tasks_orphaned` in jeder Netzrunde; README: Reste im Kalenderprogramm oder auf dem Server von Hand löschen. Bewusst so (Entscheidung des Root, Runde 3): ein Rest schadet weniger als eine falsche Löschung |
| R6 | `state/event-tombstones.json` wächst | Bereinigen nach 90 Tagen, höchstens 20 000 Einträge |
| R7 | Ältere Builds lehnen ein Manifest mit `submitted` ab | wie `retired_stores` (D289, D85): kein Downgrade; Images von Sync und Kalender stammen aus demselben Commit. Die Tombstone-Datei stört ältere Builds nicht |
| R8 | aCalendar+ zeigt bei Aufgaben nur die Fälligkeit (Angabe des Nutzers über den Root) | Beginn zusätzlich in der Beschreibung (A) und vor dem Beginn im Titel (B, D316); Live-Prüfung L-CC2 |
| R9 | Ein Testversuch ohne ladbares Review steht nicht in `manifest.reviews`; der Test bleibt offen | Nutzer kann abhaken (§6.4); Live-Prüfung L-CC2 |
| R10 | Workshops werden nie automatisch erledigt | Häkchen des Nutzers bleibt (§6.4); im README genannt |
| R11 | Eine Änderung bei uns (auch das Entfernen des Präfixes nach B) überschreibt ein Häkchen | so entschieden (D314: Einwegsync) |
| R12 | Viele alte, nie abgegebene Aufgaben erscheinen als überfällig | sie verschwinden mit dem Kurs außerhalb des Fensters (D172); Frage F-CC4 |
| R13 | Ein Server ohne `VTODO`-Unterstützung | KH4 je Collection (CC24), `dav_calendar_create_failed` bzw. `dav_calendar_invalid` nur für die Aufgabenliste; O21 erweitert |

## 13. Definition of Done

- `uv run pytest -q` grün ohne Netz; jede Zeile CC1–CC26 hat einen Test, jede Zeile aus §9 ist abgedeckt.
- `rename_to_english.py check` und `check-contracts` je 0 Befunde; `tests/test_contract_docs.py` grün (spec §7.3
  Nachtrag gleich dem Code).
- Docker-Abnahme §10 bestanden (Bericht nur „gleich“/Exit-Codes/Zahlen), durch einen Subagenten, vom Root abgenommen.
- README Abschnitt Kalender beschreibt Löschen nur nach ausdrücklicher Löschung des Syncs, das Löschen von Resten von
  Hand, Markierung, Aufgabenliste (Freigabe lesend und schreibend, Häkchen bleiben bis zur nächsten Änderung bei uns,
  Workshops nie automatisch erledigt); kein Hinweis mehr auf `kh0` oder Exit 0 als Voraussetzung.
- request-policy §2.7 gleich dem Code (CC21).
- Unabhängiges Codereview (Codex, sonst D71-Ersatz) ohne high/critical; `git diff --check` sauber; Commits über
  `.githooks/pre-commit` ohne `--no-verify`.
- Live (Operator, eigener Liveauftrag): L-CC1 ein zurückgestellter Termin erscheint im Client als abgesagt bzw. mit
  `CANCELED` und verschwindet nach dem nächsten Gesamtlauf; L-CC2 Aufgabenliste in aCalendar+ mit Fälligkeit, Beginn
  in Beschreibung bzw. Titel, Häkchen bleibt bis zur nächsten Änderung, eigene Abgabe → erledigt. Bis dahin sind R1,
  R8 und R9 offen.

## 14. Annahmen und offene Fragen

- Entschieden (Nutzer 2026-11-07): D310–D315. Seit Runde 3 setzt sie ein anderer Mechanismus um (D326, D327): Der
  Sync vermerkt nicht mehr gelesene Bestände, sondern jede ausdrückliche Löschung; die Absicht von D310 („nur wenn klar
  ist das die Termine korrekt extrahiert wurden“) bleibt, weil der Sync nur in vollständig gelesenen Bereichen mit
  Schutz löscht. Den Nutzer nachträglich informieren.
- Provisorisch — Entscheidung bzw. Annahme des Root, nachträglich zu bestätigen: D321, D323, D324, D326, D327, D328.
- Ersetzt in Runde 3: D317, D318, D320 (gegenstandslos), D325.
- Provisorisch mit Empfehlung, Nutzer gefragt 2026-11-07 (Tabelle „Offene Fragen“ in decisions.md):
  - **Beginn (D316):** A, A+B oder A+C; Empfehlung und Entwurf A+B.
  - **F-CC1:** gegenstandslos seit Runde 3 (es gibt keine Bestätigung mehr; Anlegen und Ändern laufen immer).
  - **F-CC2:** Markierung auch für alle Termine und Aufgaben eines Kurses oder Semesterteils, dessen Löschung
    zurückgestellt ist (D319, Empfehlung ja)?
  - **F-CC3:** Beschreibungszeile `CANCELED` wie vom Nutzer geschrieben; der RFC-Wert ist `CANCELLED` (D312,
    Empfehlung: so lassen).
  - **F-CC4:** Aufgaben auch für längst vergangene, nie abgegebene Aktivitäten (D322, Empfehlung ja, spiegeln; sie
    entfallen mit dem Kurs) oder erst ab einem Stichtag?
- **F-CC5 (neu, an den Nutzer):** Fremde Ressourcen weiter in jeder Runde löschen (D98 „Kalender gehört ganz panda“,
  so im Entwurf, D4) oder nie automatisch löschen und nur zählen (Empfehlung des Root in Runde 3)? Beides ist einfach;
  das Löschen braucht keine Schutzregel mehr, weil ein fremder Name nie eine eigene Ressource ist.
- Ändert eine Antwort die Empfehlung, passt der Root Plan und Spec vor Schritt 1 an.

## Abschluss

**Auftrag:** Root an den Umsetzungs-Subagenten (2026-11-07): Paket `calendar-confirmation` test-first und Schritt für
Schritt nach §11 umsetzen; Plan (CC1–CC26, §9, §10, §13), spec §5.5, D310–D328, request-policy §2.7 und die
Spec-Phase ([calendar-confirmation-spec](calendar-confirmation-spec.md), 5 Review-Runden) sind führend. Kern: Der Sync
schreibt Tombstones (D326), der Kalender löscht nur nach Tombstones, `retired_stores` oder D3; zurückgestellte Termine
tragen `STATUS:CANCELLED` und `CANCELED`; Aufgaben in der Liste „UPB Sync Aufgaben“ (D316 A+B, `submitted` aus
Moodle). Nutzerentscheidungen D310–D315, D322; provisorisch mit Empfehlung D316, F-CC2–F-CC5, D326–D328. Umgesetzt ab
Plan-Commit 3cfaa2d.

**Basis:** `main` 3cfaa2d (Tag `pkg/calendar-confirmation/start`), Branch `feat/calendar-confirmation`, Worktree
`.local/agents/worktrees/calendar-confirmation`. Basissuite vor dem Paket: 5020 passed (887 s).

### Schritte, rot/grün

| # | Commit | rot vor dem Schritt | grün nach dem Schritt |
|---|---|---|---|
| 1 | 608b9b6 Tombstones im Sync (CC1–CC3, CC26, KS1–KS4) | 26 failed (Modul `tombstones` fehlt, `write` ohne `now`, Umstellung, Gründe) | `packages/core/tests/events`, `storage`, `services/sync/tests`: 1905 passed |
| 2 | 441847c `submitted` (CC19 Sync, KS6) | 10 failed | Sync- und Ablage-Tests grün; Golden `storage-readability.json` um `submitted` ergänzt |
| 3 | baa8f4e Markierung im Body (CC9) | 9 failed (`marked` fehlt); Golden-Hashes vor der Änderung festgehalten | `services/calendar-sync/tests` 223 passed |
| 4 | 06eb22b Schnappschuss und Digest | 4 failed | 227 passed |
| 5 | bd45b8e Löschen nach Tombstones (CC4–CC8, CC10–CC12, CC17, CC25) | Sammelfehler (`tombstone_names` fehlt), 5 failed im Dienststand | Kalender + Dienststand 265 passed, `tests/` 546 passed |
| 6 | 7f92254 Policy der Aufgabenliste (CC21) | 98 failed | `test_policy_dav.py` 100 passed; Netz + Kalender 1343 passed |
| 7 | 49e3fe1 Aufgabenliste (CC18–CC24) | 3 Sammelfehler (`tasks`, `ensure_tasks`, `TASKS_DISPLAYNAME` fehlen) | Kalender + Netz 1395 passed |
| 8 | de6052c Log (CC13) | 2 failed | Kalender + `test_contract_docs.py` 289 passed |
| 9 | 4e9f42d Ende zu Ende und Kill-Matrizen (CC6, CC7, CC14–CC16) | nur Tests; ohne Codeänderung grün (Testerwartungen zweimal berichtigt) | 325 passed |
| 10 | cb0aeee README | — | Referenzsuche `kh0`, `KH0`–`KH3` im README: keine Treffer; `tests/` 547 passed |
| 11 | 66c51ac Radicale-Abnahme (§10) | erster Docker-Lauf: E, F und H-Stufen rot, weil der Log-Leser des Harness am Konsolenordner `logs/calendar-sync/` scheiterte (Fehler schon auf `main`, Prüfungen B und D waren dadurch leer grün) | Leser überspringt Ordner; Docker 42/42 |

### Abnahme

- **Volle Suite** (`.venv/bin` im `PATH`, auf 66c51ac plus diesem Abschluss): 5184 passed (909 s), Basis 5020.
- `rename_to_english.py check` 0 Befunde, `check-contracts` 0 Befunde, `generate_locations.py --check` sauber,
  Doku-Tests (`tests/`) grün, `uv lock --offline --check` sauber, `git diff --check` sauber; Commits über
  `.githooks/pre-commit` ohne `--no-verify`.
- **Kill-Matrizen:** KS (Sync, §9.1) je Punkt Kill, halber Schreibvorgang und EIO: `remove` 98 Punkte/225 Fälle,
  `readd` 46/106, `rebuild` 24/56 — nie ein veralteter Tombstone, nach zwei Läufen gleich der Referenz; dieselben
  Punkte mit Kalenderrunde danach (98/46/24 Kills): kein DELETE einer im Bestand gehaltenen ID, nur nach Tombstones,
  nach Verlust und Teilneuaufbau kein DELETE. KS6 Kill beim Speichern mit neuem `submitted`. KK (Dienst, §9.2):
  21 Request-Grenzen × vor/nach = 42 Fälle mit Markieren, Entmarkieren, Anlegen, Erledigen, D1, D1t, D2, D3, D4 in
  beiden Collections und einem Häkchen des Nutzers: nach drei Runden gleich der Referenz, Häkchen erhalten, jede
  Schreibanfrage bedingt. KF1–KF8 durch CC8, CC24, KF2–KF4, KF6, KF7 und die Schnappschusstests.
- **Docker** (`.local/agents/scratch/calendar-confirmation/docker_acceptance.sh`, Wegwerfklon in `/tmp`, eigener
  Projektname und Wegwerf-Tags, Sync mit `network_mode: none`): 42 passed, 0 failed auf 66c51ac (A–G und H1–H8);
  Container, Volumes, Images und Klon danach entfernt.

### Abweichungen und Annahmen

- D330 (Zeitpunkt eines Tombstones = Zeit des Schreibens), D331 (Ende-zu-Ende ab dem Schreiben der Termine statt
  vollem `PandaSource`-Lauf), D332 (`*_orphaned` nur nach einer Änderung geloggt, `calendar_deletion_deferred` einmal je
  Runde), alle provisorisch — Annahme des Root, nachträglich zu bestätigen.
- Testdateien nach vorhandenen Namen: CC2 in `services/sync/tests/test_deletion_run.py`,
  `packages/core/tests/events/test_end_to_end.py` und `services/sync/tests/sources/test_paul_source.py`; CC19 in
  `services/sync/tests/sources/panda/test_assign.py` und `test_run_panda.py`; KK/KF in `test_round.py`.
- K4 prüft jetzt auch im Kalender genau ein `VEVENT` (request-policy §2.7 Nachtrag); der K4-Testbody enthält dafür ein
  `VEVENT`.
- Abnahme §10: eine dritte Aktivität (zweite Aufgabe) für H2, damit H6 die erste Aufgabe erledigen kann; H5 nutzt
  Termin 6, weil Termin 5 keinen Zeitpunkt hat; H4 ändert zusätzlich einen Titel, damit die Kennzahlzeile erscheint
  (D332).
- Bestehende Tests angepasst: zweite Collection (K1/K3/MKCALENDAR je Collection), K10 und das Kill-Szenario der Runde
  mit Tombstone statt Diff.

### Review-Runden

**Runde 1** (Codex, Codereview auf 4f27ff8): nicht freigabefähig, ein Befund.

| # | Schwere | Befund | Behebung |
|---|---|---|---|
| CCI-R1 | high | `tasks.released` (D1t) prüfte nicht, ob noch ein anderer Fälligkeitstermin derselben Aktivität im Bestand steht; mit `derive`, das `unknown` ausschließt, löschte eine Ersetzung `panda:cm:<c>:submission` → `panda:event:<n>` mit späterem `unknown` des Nachfolgers die Aufgabe (von Codex mit regulärem Schreiber und Dienst gegen den DAV-Mock reproduziert: `tasks_deleted: 1`), D3 traf also indirekt Aufgaben | test-first: Tabellentest in `test_tasks.py` (Nachfolger `submission`/`closes` mit `unknown`, Fälligkeitstermin ohne URL) und Regressionstest im Dienst (Ersetzung → bekannter Nachfolger → derselbe mit `unknown`: Aufgabe und Häkchen bleiben), rot: 5 failed, der Dienstest mit `tasks_deleted` 1; D1t gibt nur noch frei, wenn kein Fälligkeitstermin (`submission`, `closes`) der Aktivität mehr im Bestand steht, gleich mit welchem Zeitpunkt; spec §5.5, D327 und §4.2 D1t um diesen Satz präzisiert |

Weitere Runden: ausstehend.
