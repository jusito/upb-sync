# Plan calendar-confirmation: Bestätigung je Bestand, Markierung zurückgestellter Termine, Aufgabenliste

Status: Entwurf 2026-11-07, Freigabe von Spec und Plan nach D71 · Spec-Paket:
[calendar-confirmation-spec](calendar-confirmation-spec.md) · Grundlage: [decisions.md](../decisions.md) D310–D315
(Nutzer, entschieden), D316 (provisorisch, Nutzer gefragt), D317–D325 (provisorisch — Annahme des Root, nachträglich
zu bestätigen), D293 (F-DEL1), D98, D103, D106, D149, D284, D289, D308; [spec.md](../spec.md) §5.5, §5.6, §7.3, §8
E16, E22; [request-policy.md](../request-policy.md) §2.7 · setzt die Pakete [calendar-sync](calendar-sync.md) und
[deletion](deletion.md) voraus (beide auf `main`).

## 1. Ziel und Abgrenzung

**Problem (Szenario 3, Auftrag des Root 2026-11-07):** Kurs A enthält dauerhaft ein unbekanntes Element; jeder Lauf
endet nach D234 mit Exit 1. Kurs B wird vollständig gelesen, 6 seiner 10 Termine verschwinden. Der Sync stellt nach M
je Kandidat zurück (`state.deferred`) und löscht im nächsten Gesamtlauf. Der Kalenderdienst führt eigene
Zurückstellungen (KH2, KH3) aber nur nach einem Gesamtlauf mit Exit 0 aus (D106) und löscht nach KH0 gar nichts mehr,
sobald die letzten 100 Einträge von `runs` keinen Exit 0 enthalten (B5). Veraltete Termine bleiben dann für immer.

**Ziel Teil 1 (D310–D312):** Der Kalender spiegelt jeden Terminbestand. Löschungen eines Bestands folgen dem Sync,
sobald der neueste Gesamtlauf den Bestand bestätigt hat, unabhängig vom Exit-Code und von anderen Beständen. Termine,
deren Löschung der Sync zurückstellt, tragen im Kalender `STATUS:CANCELLED` und vor der Beschreibung die Zeile
`CANCELED`. Nach der Bestätigung entfallen sie; tauchen sie wieder auf, entfällt die Markierung. Leitsatz des Nutzers:
synchronisieren, nicht klug sein.

**Ziel Teil 2 (D313–D316):** Aufgaben (assign), Tests (quiz) und die Abgabephase von Workshops erscheinen zusätzlich
als Aufgaben (`VTODO`) in einer eigenen Aufgabenliste „UPB Sync Aufgaben“, mit Beginn und Fälligkeit, automatisch
erledigt nach eigener Abgabe bzw. beendetem Testversuch. Die Termine im Kalender bleiben unverändert.

**Nicht in diesem Paket:** weitere Request-Arten (K1–K5 bleiben mit einem zweiten Ziel; neu ist nur K6, ein lesender
REPORT nach Verlust des Dienststands, D325), Änderungen an den Schutzregeln
des Syncs (H2, H3, M, Fenster), `retired_stores` (D289, unverändert), Erinnerungen, Farben, GET auf Ressourcen,
Rückschreiben vom Kalender in die Ablage. **Mögliche Erweiterung (D313, nicht umgesetzt):** An- und Abmeldephasen aus
PAUL und Uni-Web als Aufgaben.

## 2. Befunde (Code `main` 13b7d76, gelesen 2026-11-07)

- B1 `services/calendar-sync/src/upb_sync_calendar_sync/reconcile.py` `plan`: KH0 (`full_run_exists(runs)` ohne
  Zeitgrenze), KH1a (ein ungültiger Bestand → kein DELETE in der ganzen Runde), KH3 (Bestand mit gemerkten Einträgen
  fehlt oder ist leer; Soll leer), KH2 (≥ 50 % und ≥ 3 der eigenen), Bestätigung nur durch `full_run_exists(runs,
  after=since)`, also Exit 0 und `scope: full`. `retired` löscht ohne KH3 (D289).
- B2 Ein Termin verlässt einen Bestand nur in der Löschphase eines Gesamtlaufs: Die Quellen schreiben mit
  `delete=frozenset()` (`sources/panda/__init__.py:207`, `paul.py:173`, `uni_web.py:233`), also ohne Abdeckung und
  ohne Ersetzung; erst `deletion._write_events` schreibt ein zweites Mal mit `executable` je Bestand. Ein Bestand
  verschwindet nur über `_drop_store` (dann in `retired_stores`) oder durch Verlust von `state/`.
- B3 `deletion._event_areas` bildet je Bestand einen Bereich `events:<bestand>`, sobald mindestens eine seiner
  Teilquellen freigegeben ist (`_released`) und eine Kennzahl hat. Für einen Kursbestand genügen ICS oder
  Monatsansicht; das HTML eines Kurses mit unbekannten Datumszeilen ist nur für diesen Kurs nicht freigegeben
  (`events/panda.py:391–400`). Gesperrte (ungültige) Bestände bekommen keinen Bereich.
- B4 `health.decide` liefert ohne Basis `rule="first"` (nichts ausgeführt, nichts zurückgestellt; D286). Kandidaten
  der Termine haben die Form `event:<bestand>:<id>`, die des Kursbereichs `course:<id>` und `semester:<sem>`
  (`deletion.py` `_course_list_area`); `state.deferred` hält sie je Bereich (`storage/state.py` `_check_deferred`).
- B5 `cli.py:311–318`: Löschphase, dann `state.record_run(storage, exit_code, scope)` als eigenes State-Speichern;
  `runs` hält höchstens 100 Einträge (`MAX_RUNS`). Ein Abbruch (`context.aborted`) überspringt die Löschphase und
  wird vermerkt; ein Signal davor beendet den Lauf ohne Vermerk (D72).
- B6 `ical.body`: `STATUS:TENTATIVE` nur bei `binding: false`, sonst kein `STATUS`; `DESCRIPTION` aus festen Zeilen;
  `content_sha256` ohne `DTSTAMP`/`LAST-MODIFIED`. `reconcile.plan` überschreibt jede fremd geänderte Ressource
  (gemerkter ETag ≠ Listen-ETag) mit `If-Match` (calendar-sync §6.2).
- B7 `snapshot.read` liest `runs`, Manifest (`courses.path/url`, `activities.url`), Bestände und `retired_stores`;
  `state.deferred` und `manifest.reviews` liest der Dienst bisher nicht.
- B8 `storage/state.py` `check_calendar_state`: `calendar-sync.json` Version 1 mit Pflichtfeld `deferred`
  (`rule` ∈ `kh2`, `kh3`); `last_round.status` ∈ `complete`, `incomplete`, `deferred`.
- B9 Tests, die das alte Verhalten festschreiben: `services/calendar-sync/tests/test_reconcile.py` (KH0, KH1a, KH2,
  KH3, DEL18), `test_service.py:240` (KH1a), `services/sync/tests/test_deletion_kills.py:597–599` (`kh3`),
  `packages/core/tests/storage/test_calendar_state.py` (`deferred` mit `kh2`/`kh3`); README Abschnitt Kalender
  (`comparison=kh0`, Freigabe „nur lesend“); `acceptance.py` `seed_payload` (`runs` ohne `stores`).
- B10 RFC 5545 (abgerufen 2026-11-07, `rfc5545.txt`): §3.8.1.11 `statvalue-event = "TENTATIVE" / "CONFIRMED" /
  "CANCELLED"`, `statvalue-todo = "NEEDS-ACTION" / "COMPLETED" / "IN-PROCESS" / "CANCELLED"`, `STATUS` höchstens
  einmal je Komponente; der Wert schreibt sich mit zwei L. §3.6.2: `DTSTART` und `DUE` dürfen zusammen stehen (nur
  `DUE` und `DURATION` nicht). §3.8.2.3: steht `DTSTART` dabei, hat `DUE` denselben Werttyp, ist **später** als
  `DTSTART` und genau dann Ortszeit, wenn `DTSTART` Ortszeit ist. §3.8.2.1: `COMPLETED` ist ein Zeitpunkt in UTC.
  §3.8.1.8: `PERCENT-COMPLETE` 0–100, 100 = erledigt. Eine feste Kopplung von `STATUS:COMPLETED`, `COMPLETED` und
  `PERCENT-COMPLETE` schreibt die RFC nicht vor (ihr Beispiel zeigt `COMPLETED` mit `STATUS:NEEDS-ACTION`).
- B11 Termine einer Aktivität tragen `activity` = cmid; Typen aus `events/panda.py:128–209`: assign `due` →
  `submission`, Beginn `opens`, `cutoff`; quiz `open`/`close` → `opens`/`closes`; workshop `opensubmission` →
  `opens`, `closesubmission` → `submission`, Beurteilung `grading-opens`/`grading-closes`.
- B12 Eigene Abgabe: `manifest.activities.<cmid>.status` hält die Statustabelle der Aufgabenseite nur als
  beschriftete Texte (`writing.py:1172–1201`), also sprachabhängig. Moodle 4.5 setzt an die Statuszelle die Klasse
  `submissionstatus<status>` (`mod/assign/classes/output/renderer.php:714`, Gruppenabgabe `:748`, Branch
  `MOODLE_405_STABLE`); `<status>` ∈ `new`, `reopened`, `draft`, `submitted` (`mod/assign/locallib.php:30–33`).
- B13 (Review-Runde 2) RFC 5545 §3.8.8.2: Eigenschaften mit Präfix `X-` sind in jeder Komponente erlaubt. RFC 4791
  §7.9 (abgerufen 2026-11-07): `calendar-multiget` REPORT ist für CalDAV-Server Pflicht („Support … is REQUIRED“),
  nimmt eine Liste von `DAV:href` und liefert `calendar-data` je Ressource; `Depth` „SHOULD NOT be sent“.
  Beendete Testversuche stehen in `manifest.reviews` mit `cmid` und optional `finished` (`storage/manifest.py`
  `check`). Für Workshops liest der Sync keine eigene Abgabe.

## 3. Bestätigte Bestände im Sync (D317)

### 3.1 Vertrag

- Jeder `runs`-Eintrag mit `scope: full` trägt zusätzlich `stores`: die sortierte Liste der Terminbestände, die dieser
  Lauf **bestätigt** hat. Einträge mit `scope: partial` tragen das Feld nie. Ein Eintrag mit `scope: full` ohne Feld
  (vor diesem Paket geschrieben) gilt als `stores: []`.
- **Bestätigt** ist ein Bestand `<key>`, wenn die Löschphase dieses Laufs über seinen Bereich `events:<key>`
  entschieden hat und alle fünf Bedingungen gelten:
  1. der Bestand ist **vollständig gelesen** (Review-Runde 2, CCS-R1): Jede Teilquelle, die eine in diesem Lauf
     schreibende Quelle für diesen Bestand liefern kann, ist in diesem Lauf für ihn freigegeben (`_released`, nach
     H4). Für einen Kursbestand sind das ICS, Monatsansicht und das HTML dieses Kurses samt Aufgabenseiten (die
     HTML-Abdeckung des Kurses steht im Plan, `events/panda.py:391–400`); für `general-<sem>` ICS und Monatsansicht
     bzw. Uni-Web und Regeln; für `timetable-<sem>` die PAUL-Teilquellen. Welche Teilquellen eine Quelle je
     Bestandsart liefern kann, steht als feste Tabelle im Code (Test CC1);
  2. der Bereich hatte eine Basis (`verdict.rule != "first"`, D286);
  3. der Bestand wurde in diesem Lauf nicht entfernt (Bereich nicht in `phase.forgotten`; dann gilt
     `retired_stores`);
  4. jede freigegebene Löschung des Bereichs gelang (`area.failed` leer);
  5. das zweite Schreiben seiner Quelle meldete kein Problem (`_write_events` ohne `*:write`-Bereich dieser Quelle),
     und das State-Speichern der Löschphase gelang.
- In einfachen Worten: Bestätigt ist ein Bestand, wenn der Sync ihn in diesem Gesamtlauf aus allen seinen Teilquellen
  vollständig gelesen und mit allem Schutz (H2, H3, M) entschieden hat, was ihm fehlt. Das entspricht wörtlich D310
  („nur wenn klar ist das die Termine korrekt extrahiert wurden“). Ein Kurs mit übersprungenem Element (D234)
  bestätigt seinen Bestand, solange das Element nicht die Datumszeilen oder die Kursseite betrifft (dann ist sein HTML
  vollständig); sonst bleibt sein Bestand im Kalender unverändert, bis er wieder vollständig gelesen wird. Der Kurs B
  aus Szenario 3 ist davon unberührt.
- **Neuaufbau (CCS-R1, Runde 2):** Nach Verlust eines Bestands baut der Sync ihn nur aus den Teilquellen neu auf, die
  er liest; die Termine einer ausfallenden Teilquelle fehlen dann, ohne dass eine Löschphase sie entfernt hätte.
  Bedingung 1 hält die Bestätigung zurück, solange eine Teilquelle des Bestands ausfällt, Bedingung 2 den ersten
  Gesamtlauf danach. Bestätigt wird er erst, wenn ein Gesamtlauf mit Basis alle Teilquellen gelesen hat; dann stehen
  ihre künftigen Termine wieder im Bestand. Was danach fehlt, sind nur Termine außerhalb der gelesenen Intervalle
  (vergangene, R3).
- Ein Lauf mit `context.aborted` hat keine Löschphase und vermerkt `stores: []`; ein Teillauf vermerkt kein `stores`.
- Höchstens 500 Schlüssel je Eintrag (wie `retired_stores`); Schlüssel nach `EVENTS_KEY`, eindeutig, sortiert.

### 3.2 Umsetzung

- `storage/state.py`: `Run.stores: list[str] | None = None`; `_run` prüft Muster, Eindeutigkeit, Grenze und dass
  `stores` nur bei `scope == "full"` vorkommt; `save` lässt `stores` bei `None` weg (wie `scope`).
  `record_run(..., stores: list[str] | None = None)` setzt bei `scope == "full"` `stores` (sortiert, Standard `[]`).
  Keine neue State-Version; ältere Builds lehnen einen State mit dem Feld ab (strenger Reader, D85; wie
  `retired_stores`).
- `deletion.run` liefert zusätzlich die Menge der bestätigten Bestände (z. B. als Feld eines kleinen
  Ergebnisobjekts); `cli.py` übergibt sie an `record_run`. Bei `scope != full`, Abbruch oder gescheitertem
  State-Speichern der Löschphase ist sie leer. Kein neues Log-Feld im Sync.

## 4. Kalender und Aufgabenliste: Löschregeln je Bestand (D318, D315, D325)

### 4.1 Begriffe

- **Neuester Gesamtlauf:** der letzte Eintrag in `runs` mit `scope: full`. **Bestätigte Bestände** sind seine
  `stores`; ohne solchen Eintrag ist die Menge leer.
- **Bestandsschlüssel in der Ressource (D325, Review-Runde 2, CCS-R1):** Jede Ressource, die der Dienst schreibt
  (`VEVENT` und `VTODO`), trägt die Eigenschaft `X-UPB-SYNC-STORE:<schlüssel>` (RFC 5545 §3.8.8.2 erlaubt
  X-Eigenschaften). Der Wert ist der Bestandsschlüssel nach `EVENTS_KEY`, keine Termin-ID (calendar-sync §5: keine
  Quell-IDs im Text). Die Zeile geht in den Inhalts-Hash ein; nach dem Update schreibt die erste Runde daher jede
  Soll-Ressource einmal neu (PUT mit `If-Match`), und ein Altbestand ohne Eigenschaft bleibt nur bei Ressourcen, die
  nicht mehr Soll sind.
- **Zuordenbar** ist eine eigene Ressource (`<32 hex>.ics`), wenn ihr Bestand feststeht: (1) aus dem Dienststand der
  Collection (`items[name].key`); sonst (2) aus ihrer Eigenschaft `X-UPB-SYNC-STORE`. Für (2) liest der Dienst nur die
  eigenen Löschkandidaten ohne Dienststandeintrag, mit REPORT `calendar-multiget` (RFC 4791 §7.9, Regel K6) in
  Gruppen zu höchstens 100 `href`, und merkt das Ergebnis als `items`-Eintrag (`key`, `sha256` des gelesenen Bodys,
  `etag` aus der Antwort). Das geschieht praktisch nur nach Verlust oder Wechsel von `calendar-sync.json`; Kosten:
  ⌈n / 100⌉ REPORTs einmalig. Nicht zuordenbar ist eine eigene Ressource nur, wenn auch die Eigenschaft fehlt oder
  ungültig ist (Altbestand vor diesem Paket) oder ihr REPORT scheitert.
- Eine Aufgabe gehört zum Bestand ihres Kurses (`course-<id>`).
- **Löschkandidat** wie bisher: ein Kind der Collection, das nicht Soll ist, keine Collection und mit `getetag`.
- Die Regeln gelten je Collection (Kalender `<kal>`, Aufgabenliste `<auf>`) gleich.

### 4.2 Regeln

| # | Löschkandidat | Folge |
|---|---|---|
| L1 | zuordenbar, Bestand gültig und bestätigt | DELETE mit `If-Match` |
| L2 | zuordenbar, Bestand fehlt und steht in `retired_stores` (D289) | DELETE mit `If-Match` |
| L3 | zuordenbar, Bestand gültig, aber nicht bestätigt | bleibt; `calendar_deletion_deferred`, `comparison=unconfirmed` |
| L4 | zuordenbar, Bestand fehlt, nicht in `retired_stores` | bleibt; `comparison=missing` |
| L5 | zuordenbar, Bestand ungültig (`events_inventory_invalid`) | bleibt; `comparison=invalid`; Runde `incomplete` |
| L6 | fremd (Name nicht `<32 hex>.ics`) | DELETE mit `If-Match`, wenn mindestens ein Bestand bestätigt ist und kein Bestand des Schnappschusses ungültig ist; sonst bleibt (`comparison=unconfirmed` bzw. `invalid`) |
| L7 | eigen, aber nicht zuordenbar (Altbestand ohne `X-UPB-SYNC-STORE` nach Verlust des Dienststands, REPORT gescheitert) | bleibt, nie automatisch gelöscht; `comparison=unattributed`; der Operator kann sie von Hand löschen (README, R5) |

- **PUTs** (Anlegen, Ändern, Markieren, Erledigen) laufen für jeden gültigen Bestand in jeder Runde, unabhängig von
  der Bestätigung (D320). Ein ungültiger Bestand liefert kein Soll; seine Ressourcen bleiben nach L5 unverändert.
- **Unverändert:** KH1 (kein `state.json`, ungültig, andere Version oder `migration.json` → keine Runde),
  `If-Match`/`If-None-Match`, 412, Liste, die Fälle aus calendar-sync §6.2 (Ausnahme für Aufgaben: §6.4); die Spalte
  „nur nach §7“ verweist jetzt auf L1–L7. **KH4** gilt je Collection: Scheitern > 10 % der Schreib-Requests einer
  Collection (mindestens 3), endet deren Teil der Runde; die andere Collection läuft weiter (Grund: lehnt ein Server
  `VTODO` ab, soll das den Kalender nicht stoppen). REPORTs zählen nicht als Schreib-Requests.
- **Warum das genügt (CCS-R1):** Jede eigene Ressource hat damit dauerhaft ihren Bestand, auch ohne Dienststand, und
  fällt unter L1–L5; gelöscht wird sie nur, wenn ihr eigener Bestand vollständig gelesen und bestätigt ist oder bewusst
  entfernt wurde. Die Bestätigung eines anderen Bestands (B) reicht nie. Ein teilweise neu aufgebauter Bestand ist nicht
  bestätigt (§3.1 Bedingung 1). Das frühere Nachrechnen der Namen und die „bekannten Bestände“ aus Runde 1 entfallen.
- **Entfallen:** KH0 (ersetzt durch L1, L3, L6: ohne Gesamtlauf mit bestätigtem Bestand wird nichts gelöscht), KH2
  (der Sync schützt jeden Bestand mit M, H2, H3; zurückgestellte Termine sind markiert statt verborgen), KH3
  (fehlender Bestand: L2/L4; leerer Bestand oder leeres Soll: nur nach Bestätigung, also nach H3 des Syncs), die
  Bestätigung über einen späteren Exit 0 und der Dienststandteil `deferred` (§7).
- **Vorrang für das Log:** `invalid` vor `missing` vor `unattributed` vor `unconfirmed`; eine Zeile
  `calendar_deletion_deferred` je Collection und Runde, `count` = zurückgehaltene Löschungen.

### 4.3 Warum diese Regeln sicher genug sind (Fälle)

| Fall | heute | neu |
|---|---|---|
| Szenario 3: A dauerhaft Exit 1, B verliert 6 von 10 | Sync stellt zurück, löscht im nächsten Lauf; Kalender löscht, wenn KH2 nicht greift, sonst nie (kein Exit 0) | Lauf 1: Sync stellt zurück, Kalender markiert die 6. Lauf 2: Sync löscht, B bestätigt → Kalender löscht (L1). A ist bestätigt, wenn sein HTML vollständig ist, sonst L3 |
| Erstlauf, nur Pilot oder Einzelquelle | KH0: nichts | kein Gesamtlauf → nichts bestätigt → L3, L6: nichts |
| `state/` ganz verloren (auch `calendar-sync.json`) | KH1 bis zum ersten Lauf; KH0 bis Exit 0; KH2 stellt zurück; Bestätigung nach weiterem Exit 0 | Ressourcen per REPORT ihrem Bestand zugeordnet. Pilot: nichts; Gesamtlauf 1: ohne Basen → nichts bestätigt; Gesamtlauf 2: Bestände, die vollständig gelesen sind, bestätigt → deren nicht mehr gelieferte Ressourcen entfallen (L1; nur vergangene, R3); Bestände mit ausfallender Teilquelle → L3; Bestände, die kein Lauf mehr schreibt → L4 |
| Dienststand und Bestand A verloren, A per Pilot oder bei ausfallender Teilquelle nur teilweise neu aufgebaut, B bestätigt (CCS-R1, Runden 1 und 2) | KH3 bzw. KH0 bis Exit 0 | Ressourcen von A per `X-UPB-SYNC-STORE` A zugeordnet: A fehlt → L4; A teilweise neu → nicht bestätigt (Teilquelle fehlt bzw. keine Basis) → L3; erst wenn ein Gesamtlauf mit Basis A vollständig liest, gilt L1, und dann stehen die künftigen Termine wieder in A |
| nur `state.json` und Bestände verloren, `calendar-sync.json` da | wie oben | Bestände fehlen → L4; nach Neuaufbau → L3, solange eine Teilquelle fehlt oder keine Basis da ist; danach L1 |
| ein Bestand ungültig | keine DELETEs in der ganzen Runde, solange er ungültig ist | nur seine Ressourcen bleiben (L5); andere Bestände löschen weiter; Fremdes bleibt (L6) |
| Altbestand ohne `X-UPB-SYNC-STORE`, Dienststand verloren | KH0/KH2 | L7: bleibt; Operator löscht von Hand (R5) |
| Bestand von Hand gelöscht | KH3, nach Exit 0 gelöscht | L4: bleibt (Restrisiko R4) |
| PANDA mit H4, PAUL nicht erreichbar | Exit 1, keine Bestätigung | deren Bestände nicht bestätigt → L3; die anderen löschen |
| Kurs außerhalb des Fensters gelöscht | `retired_stores` → sofort (D289) | unverändert (L2), auch für seine Aufgaben |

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
- Sonst ändert sich nichts. Ein unmarkierter Termin ergibt bytegleich den heutigen Body bis auf die neue Zeile
  `X-UPB-SYNC-STORE` (§4.1; Golden-Test CC6).
- Die Markierung ändert `sha256`: Markieren und Entmarkieren ist ein PUT mit `If-Match`, ohne neue Fälle.

### 5.3 Ablauf

1. Lauf N: Der Sync stellt `event:<key>:<id>` zurück; der Termin bleibt im Bestand. Runde danach: PUT mit
   Markierung.
2. Lauf N+1 (Gesamtlauf, Bereich wieder entschieden): Der Sync löscht den Termin und bestätigt `<key>`. Runde: DELETE
   (L1); ebenso die Aufgabe, deren Fälligkeitstermin er war.
3. Liefert die Quelle den Termin in Lauf N+1 wieder, verwirft der Sync den Kandidaten (`drop`, D284 (5)). Runde: PUT
   ohne Markierung.
4. Ein Lauf, in dem der Bereich nicht entschieden wird, lässt `state.deferred` und damit die Markierung stehen.

## 6. Aufgabenliste (D313, D314, D316, D322–D324)

### 6.1 Welche Aufgaben

**Grundsatz (Review-Runde 1, CCS-R2):** Eine Aufgabe ergibt sich allein aus dem Terminbestand und lebt genau so lange
wie ihr Fälligkeitstermin. Das Manifest liefert nur Zusätze (Aktivitätsname, `submitted`); fehlt der
Aktivitätseintrag, bleibt die Aufgabe. Grund: Die Löschphase entfernt den Aktivitätseintrag einer verschwundenen
Aktivität (`deletion.py:298`) auch dann, wenn die Löschung ihrer Termine im Bereich `events:<bestand>` zurückgestellt
ist; hinge die Aufgabe am Manifest, entfiele sie sofort, ohne Markierung und ohne Bestätigung.

Je Kursbestand `course-<id>` und Aktivität `<cmid>` höchstens eine Aufgabe, wenn der Bestand einen Fälligkeitstermin
dieser Aktivität hat. Das **Modul** steht im Termin selbst: Termine mit `activity` tragen `url` =
`https://panda.uni-paderborn.de/mod/<modul>/view.php?id=<cmid>` (Monatsansicht und Kursseiten-HTML,
`events/panda.py:183–186`, `:249–251`; `join` behält diese URL). Nur `<modul>` ∈ {`assign`, `quiz`, `workshop`}
mit `id` = `activity` zählt; jede andere oder fehlende URL ergibt keine Aufgabe.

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
| Ressourcenname, `UID` | `n = sha256("upb-sync-tasks-v1\0" + <key> + "\0" + <cmid>)`, 32 kleine Hexziffern; `<n>.ics`, `UID:<n>@upb-sync`. Stabil, solange Kurs und cmid bleiben (Garantie 6); andere Domäne als Termine, also nie dieselbe UID wie ein Termin |
| `DTSTAMP`, `LAST-MODIFIED` | Zeitpunkt des PUT (nicht im Inhalts-Hash) |
| `X-UPB-SYNC-STORE` | Schlüssel des Kursbestands (§4.1, D325) |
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
  (§5.1), mit dem Titel des Termins und ohne `submitted` (der Eintrag fehlt); erst die bestätigte Löschung des Termins
  entfernt sie (L1). Wechselt sie dabei von erledigt auf offen, ist das eine Änderung bei uns (§6.4).

### 6.4 Häkchen des Nutzers (D314)

Abweichung von calendar-sync §6.2 nur für die Aufgabenliste:

| Soll | in der Liste | Dienststand | Aktion |
|---|---|---|---|
| ja | ja | `sha` gleich dem eigenen Soll, Listen-ETag ≠ gemerkter ETag (vom Nutzer geändert, z. B. abgehakt) | nichts senden, gemerkten ETag behalten |
| ja | ja | `sha` des Solls ≠ gemerkter `sha` (unsere Seite hat sich geändert) | PUT mit `If-Match` des Listen-ETags, überschreibt die Änderung des Nutzers |

- Einwegsync: Das Häkchen bleibt, bis sich die Aufgabe bei uns ändert (D314 (4)). Löscht der Nutzer die Aufgabe, legt
  die nächste Runde sie neu an. Eigene neue Aufgaben des Nutzers in dieser Liste sind fremd und werden nach L6
  gelöscht (D98).
- Ohne Dienststand (verloren) wird wie bisher einmal mit `If-Match` überschrieben (calendar-sync §6.4).

### 6.5 Beginn (D316, Option A+B als Entwurf; Nutzer gefragt)

- **A (Minimum, immer):** `DTSTART` und `DUE` nach §6.2, dazu die Zeile `Ab: …` in der Beschreibung (nach einer
  `CANCELED`-Zeile). Grund: aCalendar+ kennt bei Aufgaben nur die Fälligkeit.
- **B (Entwurf):** Bis zum Beginn trägt `SUMMARY` den Präfix `[ab TT.MM.] `. Die Abbildung hängt dann von der Uhrzeit
  ab: Der Dienst bestimmt in jedem Takt die Menge der Aufgaben, deren Beginn erreicht ist, und nimmt sie in den Digest
  auf. Ab dem Beginn ändert sich der Digest, die nächste Runde (spätestens nach einem Takt von 60 s) schreibt die
  Aufgabe ohne Präfix (PUT mit `If-Match`; ein Häkchen davor wird dabei überschrieben, §6.4).
- **C (nicht vorgesehen):** Aufgabe erst ab dem Beginn anlegen.
- Wählt der Nutzer nur A, entfallen der Präfix, der Zeitanteil des Digests und Test CC22 (B-Teil); der Rest bleibt.

### 6.6 Collection und Policy (D324)

- Aufgabenliste `<auf>` = `<home>upb-sync-tasks/`, Anzeigename `UPB Sync Aufgaben`, `supported-calendar-component-set`
  nur `VTODO`. Finden, Anlegen (MKCALENDAR nur nach K1 404 auf genau `<auf>`), Übernehmen (vorhandene Collection mit
  `VTODO` in `supported-calendar-component-set`) wie beim Kalender (D103).
- Policy request-policy §2.7: K1 auch auf `<auf>`, K2 auch auf `<auf>` mit festem Body (Anzeigename, nur `VTODO`,
  `calendar-timezone`), K3 auf `<kal>` oder `<auf>`, K4 auf `<kal><32 hex>.ics` oder `<auf><32 hex>.ics` (Body ein
  `VCALENDAR` mit genau einem `VEVENT` bzw. `VTODO`), K5 direktes Kind von `<kal>` oder `<auf>` aus dem letzten K3
  derselben Collection; dazu K6 (§7, D325) für beide Collections. Kein neuer Header.
- **Fehler je Collection:** `dav_calendar_invalid` bzw. `dav_calendar_create_failed` für `<auf>` beenden nur den Teil
  der Aufgabenliste (Runde `incomplete`, Backoff wie bisher); der Kalender wird abgeglichen. Netz-, Anmelde- und
  Serverfehler beenden die ganze Runde wie bisher.
- Reihenfolge je Runde: Kalender (Liste, PUTs, DELETEs), danach Aufgabenliste (Liste, PUTs, DELETEs); streng
  nacheinander.

## 7. Schnappschuss, Dienststand, Status, Log (D321)

- `snapshot.read` liest zusätzlich `state.deferred`, `manifest.activities.*.{name, submitted}` und
  `manifest.reviews.*.{cmid, finished}`; es bildet `confirmed` (neuester Gesamtlauf) und `marked` (§5.1).
- **Digest:** wie bisher, dazu `runs[].stores`, `marked`, je Aktivität `name`, `submitted` und die
  `finished`-Werte je cmid; mit Option B im Dienst zusätzlich die Menge der Aufgaben mit erreichtem Beginn. Eine
  einmalige zusätzliche Netzrunde nach dem Update ist hinnehmbar.
- **`calendar-sync.json` Version 2:** `{version: 2, calendar_sha256, items, last_round, tasks}`; `tasks` ist `null`
  oder `{calendar_sha256, items}` (gleiches Schema wie oben); `deferred` entfällt. Eine Datei Version 1 wird gelesen:
  `items` und `last_round` bleiben, `deferred` wird verworfen, `tasks` ist `null`; geschrieben wird Version 2. Ältere
  Builds behandeln Version 2 als fehlend (je Termin einmal PUT mit `If-Match`); ein Rückweg ist wegen
  `runs[].stores` ohnehin ausgeschlossen (R7).
- **K6 (D325, Policy request-policy §2.7):** REPORT `calendar-multiget` auf `<kal>` bzw. `<auf>`, ohne `Depth`, fester
  Body (`DAV:getetag`, `C:calendar-data`) mit 1–100 `DAV:href`, nur direkte Kinder derselben Collection aus dem
  letzten K3 mit eigenem Namen, die nicht Soll sind und keinen Dienststandeintrag haben; Antwort 207 höchstens 8 MiB,
  `<!DOCTYPE`/`<!ENTITY` abgelehnt. Gelesen wird aus `calendar-data` nur die entfaltete Zeile `X-UPB-SYNC-STORE`;
  der Wert muss `EVENTS_KEY` voll entsprechen, sonst gilt die Ressource als nicht zuordenbar. Der Body wird nie
  geloggt oder gespeichert, nur sein Inhalts-Hash. Ein K6 mit 4xx oder einem Fehlerstatus je `href` lässt die
  betroffenen Ressourcen in dieser Runde nicht zuordenbar (L7); Netz- und Serverfehler beenden die Runde wie bisher.
- `last_round.status` unverändert: `deferred`, wenn Löschungen nach L3–L7 zurückgehalten wurden (ohne Backoff, D149);
  `incomplete` bei L5, KH4, 412, Signal, Netz-, Server- oder Collection-Fehler.
- **Log:** `calendar_deletion_deferred` (Code unverändert, `warning`) mit `comparison` ∈ `unconfirmed`, `missing`,
  `invalid`, `unattributed`; Kennzahl `items_adopted_by_store` bzw. `tasks_adopted_by_store` (per K6 zugeordnet); `kh0`, `kh1a`, `kh2`, `kh3` entfallen. Zeilen der Aufgabenliste tragen `metric` mit Präfix `tasks_`
  (`tasks_events`, `tasks_created`, `tasks_updated`, `tasks_deleted`, `tasks_unchanged`, `tasks_skipped`,
  `tasks_failed`, `tasks_deferred`, `tasks_kept_by_user`); neu für beide `items_marked` bzw. `tasks_marked` und
  `tasks_completed`. Neue `step`-Werte `tasks_created`, `tasks_adopted` (wie `calendar_created`, `calendar_adopted`).
  Weitere Kennzahlzeilen nur nach einer Änderung (D149). Kein neuer Fehlercode; spec §7.3 erhält einen Nachtrag.

## 8. Tests (Pflicht → Test, Test zuerst)

DAV-Mock wie calendar-sync §13, erweitert um eine zweite Collection mit `supported-calendar-component-set` und einen
Schalter „VTODO abgelehnt“; End-to-End-Harness wie deletion §9 (`services/sync/tests/test_deletion_kills.py`:
`Scenario`, `run_once`, `_calendar`).

| # | Pflicht | Test (Datei) | Erwartung |
|---|---|---|---|
| CC1 | Sync bestätigt je Bestand (D317) | `services/sync/tests/test_deletion.py`, `test_cli.py` | Gesamtlauf: `stores` = entschiedene Bereiche mit Basis, deren Teilquellen alle freigegeben sind (Tabelle je Bestandsart); ohne Basis (`first`), fehlende Teilquelle (HTML des Kurses unvollständig, H4, PAUL aus), entfernter Bestand, gescheiterte Löschung, Schreibproblem der Quelle, gescheitertes State-Speichern → nicht enthalten; Kurs mit unbekannter Aktivitätsseite, aber vollständigen Datumszeilen → enthalten; Abbruch → `stores: []`; Pilot und Einzelquelle → kein Feld; **Neuaufbau:** Bestand fehlt, Lauf baut ihn ohne eine Teilquelle neu auf → nicht enthalten, auch im nächsten Gesamtlauf mit Basis nicht, solange die Teilquelle ausfällt |
| CC2 | Schema `runs[].stores` | `packages/core/tests/storage/test_state.py` | Rundlauf; fehlend = `[]`; bei `partial` abgelehnt; ungültiger Schlüssel, Dublette, > 500 → `ValueError`; State ohne Feld lädt und speichert bytegleich |
| CC3 | Schnappschuss | `services/calendar-sync/tests/test_snapshot.py` | `confirmed` aus dem neuesten `full`-Eintrag (nicht aus älteren, nicht aus `partial`); `marked` aus `event:`, `course:`, `semester:`; IDs mit Doppelpunkten; unbekannte Bestände ignoriert; Digest ändert sich mit `marked`, `stores`, `submitted`, `finished`, `name` |
| CC4 | Regeln L1–L7 (D318, D325) | `test_reconcile.py` | jede Zeile §4.2 positiv und negativ, für beide Collections; PUTs laufen in jeder Zeile; L6 ohne bestätigten Bestand bzw. mit ungültigem Bestand → bleibt; L7 → nie DELETE; Zuordnung über Dienststand vor Eigenschaft; Vorrang `invalid` > `missing` > `unattributed` > `unconfirmed`; Status `deferred` bzw. `incomplete`; kein Wert `kh*` mehr |
| CC5 | Szenario 3 (Reconcile) | `test_reconcile.py` | `runs` nur mit Exit 1, neuester `full` mit `stores` = [B] → 6 DELETEs für B; Ressourcen von A außerhalb des Solls bleiben, wenn A nicht bestätigt ist; 60 % eigene Löschungen → kein Zurückstellen mehr |
| CC6 | Markierung im Body (D312) | `test_ical.py` | `STATUS:CANCELLED` genau einmal, auch bei `binding: false` und bei erledigter Aufgabe; `DESCRIPTION` beginnt mit `CANCELED\n`; Escaping, Faltung, CRLF; deterministisch; `sha256` markiert ≠ unmarkiert; unmarkierter Termin bytegleich zum Golden-Body vor dem Paket |
| CC7 | Lebenslauf der Markierung (D311, D319) | `test_service.py` | zurückgestellt → genau ein PUT mit `If-Match`, markiert; Runde ohne Änderung → kein Schreib-Request; bestätigt → DELETE; Termin wieder da → PUT ohne Markierung; `course:<n>` → alle Termine und Aufgaben von `course-<n>` markiert, `semester:<sem>` → beide Bestände; danach `retired_stores` → DELETE (L2) |
| CC8 | Fehlender Bestand | `test_reconcile.py`, `test_service.py` | nicht in `retired_stores` → 0 DELETE, `comparison=missing`, Status `deferred`, kein Backoff; in `retired_stores` → DELETE ohne Bestätigung (DEL18 bleibt grün) |
| CC9 | Ungültiger Bestand | `test_reconcile.py`, `test_service.py` | seine Ressourcen ohne PUT und DELETE; anderer bestätigter Bestand löscht; Fremdes und nicht Zuordenbares bleibt; Status `incomplete`, `comparison=invalid` |
| CC10 | `state/` verloren, Zuordnung über `X-UPB-SYNC-STORE` (CCS-R1) | `test_service.py` | Kalender mit 40 eigenen Ressourcen aus A und B und 1 fremden, `state/` samt `calendar-sync.json` leer: Runde → K6 ordnet alle eigenen zu (je 100 `href` ein REPORT), `items` gemerkt, zweite Runde ohne K6; Pilot (Exit 0) → 0 DELETE; Gesamtlauf 1 ohne Basen → 0 DELETE, fremde bleibt. **Übergang je Bestand, für beide Collections:** A fehlt → L4; A per Pilot bzw. bei ausfallender Teilquelle teilweise neu, künftiger Termin X der ausgefallenen Teilquelle fehlt in A → X bleibt (L3), auch wenn B bestätigt ist und ein Gesamtlauf mit Basis folgt; Teilquelle wieder gelesen, A bestätigt → X ist wieder Soll (kein DELETE), nur nicht mehr gelieferte vergangene Termine gelöscht (L1); fremde nach dem ersten bestätigten Bestand gelöscht (L6) |
| CC11 | Nur `state.json` und Bestände verloren | `test_service.py` | `calendar-sync.json` bleibt, kein K6: L4 bis zum Neuaufbau, L3 nach Gesamtlauf 1 und solange eine Teilquelle fehlt, L1 erst nach vollständigem Gesamtlauf mit Basis. Gemischt: Bestand A verloren, B bestätigt → Ressourcen von A nach L4, von B nach L1 |
| CC12 | Dienststand Version 2 | `packages/core/tests/storage/test_calendar_state.py`, `test_service.py` | Schema §7; Version 1 mit `deferred` (`kh2`, `kh3`) gelesen, `items` bleiben (kein Neu-PUT nach dem Update), als Version 2 geschrieben; unbekanntes Feld → fehlend |
| CC13 | Log | `test_service.py`, `tests/test_contract_docs.py` | `calendar_deletion_deferred` mit `unconfirmed`/`missing`/`invalid` je Collection; Kennzahlen §7; nur Positivliste; spec §7.3 gleich dem Code (EC4) |
| CC14 | Ende zu Ende (Szenario 3) | `services/sync/tests/test_calendar_confirmation.py` (neu) | echter Sync mit Mock-Quellen, Kurs A mit unbekannter Aktivitätsseite (Exit 1), Kurs B verliert 6 von 10: Runde nach Lauf 1 → 6 markiert, 0 DELETE; nach Lauf 2 (wieder Exit 1) → 6 DELETE, A unverändert; Variante: Termine kommen in Lauf 2 zurück → Markierung weg, 0 DELETE |
| CC15 | Kill-Matrix Sync (§9.1) | `services/sync/tests/test_deletion_kills.py` | jede Zeile §9.1; danach zwei Folgeläufe und eine Runde = Lauf ohne Kill |
| CC16 | Kill- und Fehler-Matrix Dienst (§9.2, §9.3) | `services/calendar-sync/tests/test_round.py`, `test_service_process.py` | jede Zeile §9.2, §9.3 |
| CC17 | Bestehende Tests | B9 | KH-Tests durch CC4–CC11 ersetzt; `test_deletion_kills.py` K6 erwartet `missing` statt `kh3` und danach das Löschen über `retired_stores`; CS6 unverändert grün |
| CC18 | Aufgaben bilden (D313, D322) | `services/calendar-sync/tests/test_ical.py`, `test_tasks.py` (neu) | Tabelle §6.1 je Modul; mehrere Termine eines Typs → frühester; `unknown`-Fälligkeit → keine Aufgabe; Beginn mit anderem Werttyp oder nicht früher → kein `DTSTART`; Modul aus `url` des Termins: `assign`, `quiz`, `workshop` → Aufgabe, anderes Modul, fehlende URL oder `id` ≠ `activity` → keine; Aktivität fehlt im Manifest → Aufgabe mit dem Titel des Fälligkeitstermins, offen; **CCS-R2:** Aktivität verschwunden (Eintrag von der Löschphase entfernt) und Fälligkeitstermin zurückgestellt → Aufgabe bleibt, markiert, kein DELETE; erst die bestätigte Löschung des Termins → DELETE; Aktivität verschwunden und Termin sofort gelöscht → DELETE erst, wenn der Bestand bestätigt ist (L1); Tabelle §6.2 je Eigenschaft; `DUE` bei `date`; UID verschieden vom Termin gleicher ID; Termine im Kalender bytegleich mit und ohne Aufgaben |
| CC19 | Erledigt (D314, D323) | `services/sync/tests/sources/test_panda_assign.py`, `packages/core/tests/storage/test_manifest.py`, `test_tasks.py` | Klasse `submissionstatussubmitted` (auch Gruppenabgabe) → `submitted` gesetzt und über Läufe gleich; `new`, `draft`, `reopened`, ohne Klasse → entfernt; Seite nicht gelesen → bleibt; Schema `_STAMP`; Test mit `finished` → `COMPLETED` frühester Wert; Workshop nie; `STATUS:COMPLETED`, `COMPLETED`, `PERCENT-COMPLETE:100`; offen → `NEEDS-ACTION` ohne `COMPLETED` |
| CC20 | Häkchen des Nutzers (§6.4) | `test_reconcile.py`, `test_service.py` | fremder ETag bei gleichem eigenem `sha` → 0 Requests über drei Runden; unsere Änderung → PUT mit `If-Match` (Häkchen überschrieben); vom Nutzer gelöscht → PUT mit `If-None-Match: *`; Kalender-Termine weiter nach calendar-sync §6.2 überschrieben |
| CC21 | Beginn Option A (D316) | `test_tasks.py` | Zeile `Ab: …` nach `CANCELED`, vor `Art:`; Zeitpunkt und Datum; ohne Beginn keine Zeile |
| CC22 | Beginn Option B (D316) | `test_tasks.py`, `test_service.py` | vor dem Beginn Präfix `[ab TT.MM.] `; Uhr über den Beginn gestellt → Digest ändert sich, nächster Takt → genau ein PUT ohne Präfix; danach kein weiterer PUT |
| CC23 | Collection und Policy (D324) | `test_dav.py`, `net/test_policy_dav.py` | `<auf>` 404 → genau ein MKCALENDAR mit nur `VTODO` und Anzeigename; vorhanden mit `VTODO` → übernommen; nur `VEVENT` → `dav_calendar_invalid`, Kalender trotzdem abgeglichen; K1–K5 auf `<auf>` positiv, andere Pfade, `<home>` selbst, Kind einer anderen Collection → abgelehnt, Δ0 |
| CC24 | KH4 je Collection | `test_service.py` | Server lehnt jeden `VTODO`-PUT ab → Teil Aufgabenliste endet nach KH4, Kalender schreibt und löscht weiter |
| CC25 | Altbestand ohne Eigenschaft (D325) | `test_service.py`, `test_reconcile.py` | Ressource mit eigenem Namen ohne `X-UPB-SYNC-STORE` (Body eines Builds vor dem Paket), Dienststand verloren, nicht Soll → K6 liefert keine Eigenschaft → L7, nie DELETE, `comparison=unattributed`, über drei Runden; mit Dienststand (Version 1 gelesen) → nach `items` zugeordnet, L1–L5; Soll-Ressource ohne Eigenschaft → einmal PUT mit `If-Match`, danach mit Eigenschaft und kein weiterer PUT; ungültiger Wert (`course-0`, Text) → L7 |
| CC26 | K6 und Eigenschaft (D325) | `test_ical.py`, `test_dav.py`, `net/test_policy_dav.py` | jeder Body (Termin, Aufgabe) mit genau einer Zeile `X-UPB-SYNC-STORE:<schlüssel>`, gefaltet nach RFC 5545; K6 nur auf `<kal>`/`<auf>`, ohne `Depth`, 1–100 `href` aus dem letzten K3 derselben Collection, nur eigene Namen ohne Dienststandeintrag; mehr als 100, fremdes `href`, andere Collection, `Depth` gesetzt, Methode auf ein Kind → abgelehnt, Δ0; 207 mit Fehlerstatus je `href` → nur diese L7; DOCTYPE → abgelehnt; `calendar-data` erscheint in keinem Log und keinem `state/` |

## 9. Fehlerinjektion

### 9.1 Kill-Matrix Sync (Laufende)

Injektion wie deletion §10 (`Injector` an jedem Schreibvorgang). Referenz: derselbe Lauf ohne Kill.

| # | Kill nach … | Zustand danach | Erwartung nach Runde, Folgelauf und Runde |
|---|---|---|---|
| KS1 | Löschungen in `data/` und `state/events/`, vor dem State-Speichern der Löschphase | Bestände geändert, `state.deferred` alt, kein `runs`-Eintrag | Runde: Bestätigung aus dem vorigen Gesamtlauf; gelöscht wird nur für dort bestätigte Bestände (die Löschungen des Syncs waren freigegeben); Folgelauf leitet dieselben Löschungen ab; Ergebnis = Referenz |
| KS2 | State-Speichern der Löschphase, vor `record_run` | `state.deferred` neu, kein `runs`-Eintrag | Markierungen schon sichtbar; Löschungen wie KS1; Ergebnis = Referenz |
| KS3 | `record_run` (atomares `write_json`) | Eintrag ganz oder gar nicht | nie ein halber Eintrag; mit Eintrag = Referenz |
| KS4 | Signal vor der Löschphase (D72) | kein Eintrag, keine Löschung | Runde ändert nichts außer Markierungen alter Zurückstellungen |
| KS5 | State-Speichern des Kurses mit neuem `submitted` | Manifest alt oder neu (atomar) | Aufgabe offen bzw. erledigt; der nächste Lauf setzt denselben Wert (über Läufe gleich) |

### 9.2 Kill-Matrix Dienst (Runde)

SIGKILL des Dienstes nach dem k-ten Schreib-Request (k = 1 … n; Termin markieren und entmarkieren, Aufgabe anlegen,
erledigen und markieren, DELETE in beiden Collections) und vor dem Speichern von `calendar-sync.json`.

| # | Kill | Erwartung nach Neustart und einer Runde |
|---|---|---|
| KK1 | nach PUT eines Termins | Liste zeigt neuen ETag; `items` alt → PUT mit `If-Match` (gleicher Inhalt) oder Übernahme; Kalender = Referenz |
| KK2 | nach PUT einer Aufgabe | wie KK1; die Regel §6.4 greift nicht, weil der gemerkte `sha` alt ist (PUT mit gleichem Inhalt) |
| KK3 | nach DELETE | Ressource fehlt; `items`-Eintrag entfällt (Fall „nein/nein/Eintrag“); Collection = Referenz |
| KK4 | während des Speicherns von `calendar-sync.json` | atomar: alter oder neuer Stand; beide Collections = Referenz |
| KK5 | zwischen Kalender- und Aufgabenteil | Kalender fertig, Aufgabenliste alt; nächste Runde gleicht sie ab |
| KK6 | nach K6, vor dem Speichern der Zuordnung | nächste Runde liest per K6 erneut; Ergebnis = Referenz |

Für jede Zeile: kein DELETE ohne `If-Match`, keine Ressource gelöscht, die die Referenz behält, kein Häkchen des
Nutzers überschrieben, das die Referenz behält.

### 9.3 Fehler-Matrix Dienst

| # | Fehler | Erwartung |
|---|---|---|
| KF1 | 412 auf PUT der Markierung oder einer Aufgabe | neue Runde sofort (calendar-sync §6.3) |
| KF2 | 4xx auf PUT (`dav_item_rejected`) | Termin bzw. Aufgabe bleibt alt, `items_failed`/`tasks_failed`, zählt für KH4 der Collection |
| KF3 | 5xx bzw. Netzfehler mitten in den DELETEs | Runde `incomplete`, Backoff; nächste Runde setzt fort |
| KF4 | 404 auf DELETE | als gelöscht gezählt (wie heute) |
| KF5 | > 10 % Schreibfehler einer Collection (mindestens 3) | KH4: deren Teil endet; die andere läuft (CC24) |
| KF6 | `state.json` mit ungültigem `stores` oder `submitted` | strenger Reader → KH1, keine Runde (der Sync schreibt nie so) |
| KF7 | MKCALENDAR auf `<auf>` scheitert | `dav_calendar_create_failed`, Aufgabenteil `incomplete`, Kalender abgeglichen |
| KF8 | K6 mit 4xx, Fehlerstatus je `href`, ungültigem `calendar-data` oder Eigenschaft mit falschem Wert | betroffene Ressourcen L7 in dieser Runde, nie DELETE; nächste Runde versucht erneut |
| KF9 | K6 mit 5xx, Netzfehler oder > 8 MiB | Runde endet `incomplete`, Backoff; kein DELETE eines nicht zugeordneten Namens |

## 10. Docker-Abnahme (durch einen Subagenten, Abnahme durch den Root)

Wie calendar-sync §16 mit `services/calendar-sync/acceptance/acceptance.py radicale` (Wegwerf-Radicale hinter TLS,
synthetische `.env`, kein Uni-Verkehr). Seed per `compose run` bei gestopptem `calendar-sync`; jede Stufe: Seed,
`up -d --no-deps calendar-sync`, auf `reconcile_end` warten, Collections im Radicale-Container lesen.

1. `seed_payload` erhält `stores` im `runs`-Eintrag (sonst löscht F den Fremdtermin nicht mehr, L6) und zwei
   Aktivitäten im Manifest (`assign` mit `opens` und `submission`, `quiz` mit `opens` und `closes`).
2. F (erweitert): zusätzlich `upb-sync-tasks/` mit Anzeigename „UPB Sync Aufgaben“ und nur `VTODO`; genau zwei
   Aufgaben; `DTSTART` und `DUE` mit `TZID`; `Ab: …` in der Beschreibung; Kalender unverändert mit allen Terminen.
3. H1 Markierung: `state.deferred` hält `event:course-72243:panda:event:2`; neuester `full`-Eintrag mit Exit 1 und
   `stores: ["course-72243"]` → Ressource von Termin 2 mit `STATUS:CANCELLED` und `DESCRIPTION:CANCELED\n…`, die
   anderen nicht.
4. H2 Szenario 3: Termin 2 entfernt, `deferred` leer, neuer `full`-Eintrag mit Exit 1 → Ressource gelöscht.
5. H3 Wiederauftauchen: Termin 3 markiert, dann wieder ohne → Bytes bis auf `DTSTAMP`/`LAST-MODIFIED` gleich der
   ursprünglichen Ressource.
6. H4 Fehlender Bestand: `general-WS2026-27` gelöscht ohne `retired_stores` → bleibt, Log `comparison=missing`; mit
   `retired_stores` → gelöscht.
7. H5 Erledigt und Häkchen: `submitted` am `assign` → `STATUS:COMPLETED`, `PERCENT-COMPLETE:100`; die Quiz-Aufgabe
   per PUT im Radicale-Container als erledigt geändert → nach Neustart unverändert; danach Fälligkeit im Bestand
   geändert → überschrieben.
8. H6 Option B: Beginn in der Zukunft → `[ab TT.MM.] ` im Titel; Beginn in der Vergangenheit → ohne Präfix.
9. H7 Zweiter Start ohne Änderung → nur K1 und K3 (je Collection).
10. H8 Dienststand verloren: `calendar-sync.json` gelöscht, Bestand `general-WS2026-27` gelöscht ohne `retired_stores`
    → K6 im Log, Ressource dieses Bestands bleibt (`missing`), Ressourcen von `course-72243` nach `items` gemerkt;
    zweiter Start → kein K6. Eine von Hand ohne `X-UPB-SYNC-STORE` angelegte Ressource mit eigenem Namensmuster →
    bleibt (`unattributed`).
11. G (unverändert): read-only, nicht-root, keine Werte aus der Umgebung in Logs und `state/`.

Ausgabe nur „gleich“/„verschieden“, Exit-Codes und Zahlen. Bestanden, wenn alle Punkte grün sind.

## 11. Schritte (Test zuerst; je Schritt ein Conventional Commit)

| # | Schritt | Prüfung → erwartet |
|---|---|---|
| 0 | Dieses Doku-Delta (Paket `calendar-confirmation-spec`) → Review (Codex, sonst D71-Ersatz) → Freigabe nach D71; Antwort des Nutzers zu D316 abwarten oder A+B umsetzen (Blocker-Regel) | Review ohne high/critical; `git diff --check` sauber; Doku-Tests und `check-contracts` grün |
| 1 | `feat(state): record the confirmed event stores of a full run` (CC2) | `uv run pytest packages/core/tests/storage -q` grün |
| 2 | `feat(sync): confirm event stores in the deletion phase` (CC1, CC15 KS1–KS4) | `uv run pytest services/sync/tests -q` grün |
| 3 | `feat(panda): remember when the own submission was submitted` (CC19 Sync-Teil, KS5) | `uv run pytest services/sync/tests packages/core/tests/storage -q` grün |
| 4 | `feat(calendar-sync): mark deferred events as cancelled` (CC6) | `test_ical.py` grün |
| 5 | `feat(calendar-sync): read confirmed stores, markers, activities and reviews` (CC3) | `test_snapshot.py` grün |
| 6 | `feat(calendar-sync)!: delete per confirmed store instead of after exit 0, map own resources by X-UPB-SYNC-STORE` (CC4, CC5, CC7–CC12, CC17, CC25) | `uv run pytest services/calendar-sync/tests packages/core/tests/storage -q` grün |
| 7 | `feat(net): allow the task list as a second DAV collection and the multiget REPORT K6` (CC23, CC26 Policy) | `uv run pytest services/calendar-sync/tests packages/core/tests/net -q` grün |
| 8 | `feat(calendar-sync): mirror assignments, tests and workshops as tasks` (CC18–CC24, CC26) | `uv run pytest services/calendar-sync/tests -q` grün |
| 9 | `feat(calendar-sync): log withheld deletions, markers and tasks` (CC13); spec §7.3 Nachtrag gegen Code | `uv run pytest services/calendar-sync/tests tests/test_contract_docs.py -q` grün |
| 10 | `test(sync): calendar confirmation end to end and kill matrices` (CC14–CC16) | `uv run pytest services/sync/tests services/calendar-sync/tests -q` grün |
| 11 | `docs: describe confirmation, the cancelled marker and the task list` (README Kalender: Bestätigung je Bestand, Markierung, Aufgabenliste lesend und schreibend freigeben, damit Häkchen möglich sind) | Referenzsuche `kh0`, `KH0–KH3` in README → keine Treffer |
| 12 | `test(calendar-sync): extend the Radicale acceptance` (§10) | Docker-Abnahme bestanden |
| 13 | Abnahme: volle Suite, `check-contracts`, Docker-Abnahme durch einen Subagenten, unabhängiges Codereview | §13 |

## 12. Risiken

| # | Risiko | Gegenmaßnahme |
|---|---|---|
| R1 | Manche Kalenderprogramme blenden `STATUS:CANCELLED` aus, statt sie durchgestrichen zu zeigen (nicht geprüft) | dann wirkt die Markierung wie ein frühes Löschen während der Frist; die Zeile `CANCELED` bleibt sichtbar, wo der Termin gezeigt wird; Live-Prüfung L-CC1 |
| R2 | Der Kalender prüft Einbrüche nicht mehr selbst (KH2 entfällt): ein Fehler in den Schutzregeln des Syncs wirkt direkt | M, H2, H3 sind je Bestand getestet (deletion DEL11, DEL12); CC5, CC14; Nutzer: synchronisieren, nicht klug sein (D311) |
| R3 | Nach Verlust von `state/` fehlen alte Termine im neu aufgebauten Bestand und entfallen im zweiten Gesamtlauf auch im Kalender | wie calendar-sync R5 (heute nach der KH2-Bestätigung); der erste Gesamtlauf löscht nichts (CC10) |
| R4 | Ein Bestand fehlt ohne `retired_stores` (von Hand gelöscht; Kill im Semesterteil ohne Basis, D308): seine Termine bleiben dauerhaft | Warnung `comparison=missing` je Netzrunde; der Sync trägt jede eigene Bestandslöschung in `retired_stores` ein (D289), die Kill-Matrix der Löschung leitet sie nach (K6) |
| R5 | Nicht zuordenbare eigene Ressourcen (Altbestand ohne `X-UPB-SYNC-STORE`, wenn der Dienststand verloren geht, bevor sie gelöscht sind) bleiben dauerhaft (L7). Nach Verlust von ganz `state/` (auch `retired_stores`) bleiben ebenso die Ressourcen von Beständen, die kein Lauf mehr schreibt (L4), z. B. eines Kurses außerhalb des Fensters | Warnung `comparison=unattributed` bzw. `missing` je Netzrunde; der Operator löscht sie von Hand im Kalenderprogramm oder auf dem Server (README); der Altbestand entsteht nur aus Ressourcen, die beim Update nicht mehr Soll waren, und verschwindet, sobald der Dienststand sie zuordnet und ihr Bestand bestätigt ist |
| R5a | Erste Runde nach dem Update schreibt jede Soll-Ressource einmal neu (neue Zeile `X-UPB-SYNC-STORE`); Häkchen in der Aufgabenliste werden dabei einmal überschrieben | einmalig je Ressource ein PUT mit `If-Match`; README-Hinweis |
| R6 | `runs` wird größer | ca. 15 Schlüssel je Gesamtlauf, höchstens 100 Einträge, unter 50 KiB; Grenze 500 je Eintrag |
| R7 | Ältere Builds lehnen einen State mit `runs[].stores` oder `submitted` ab | wie `retired_stores` (D289, D85): kein Downgrade; Images von Sync und Kalender stammen aus demselben Commit |
| R8 | aCalendar+ zeigt bei Aufgaben nur die Fälligkeit (Angabe des Nutzers über den Root) | Beginn zusätzlich in der Beschreibung (A) und vor dem Beginn im Titel (B, D316); Live-Prüfung L-CC2 |
| R9 | Ein Testversuch ohne ladbares Review steht nicht in `manifest.reviews`; der Test bleibt offen | Nutzer kann abhaken (§6.4); Live-Prüfung L-CC2; bei Bedarf eigene Quelle in einem Folgepaket |
| R10 | Workshops werden nie automatisch erledigt | Häkchen des Nutzers bleibt (§6.4); bekannt und im README genannt |
| R11 | Eine Änderung bei uns (auch das Entfernen des Präfixes nach B) überschreibt ein Häkchen | so entschieden (D314: Einwegsync); B ändert die Aufgabe genau einmal zum Beginn |
| R12 | Viele alte, nie abgegebene Aufgaben erscheinen als überfällig | sie verschwinden mit dem Kurs außerhalb des Fensters (D172); offene Frage F-CC4 |
| R13 | Ein Server ohne `VTODO`-Unterstützung | KH4 je Collection (CC24), `dav_calendar_create_failed` bzw. `dav_calendar_invalid` nur für die Aufgabenliste; O21 erweitert |

## 13. Definition of Done

- `uv run pytest -q` grün ohne Netz; jede Zeile CC1–CC26 hat einen Test, jede Zeile aus §9 ist abgedeckt.
- `rename_to_english.py check` und `check-contracts` je 0 Befunde; `tests/test_contract_docs.py` grün (spec §7.3
  Nachtrag gleich dem Code).
- Docker-Abnahme §10 bestanden (Bericht nur „gleich“/Exit-Codes/Zahlen), durch einen Subagenten, vom Root abgenommen.
- README Abschnitt Kalender beschreibt Bestätigung je Bestand, Markierung, Aufgabenliste (Freigabe lesend und
  schreibend, Häkchen bleiben bis zur nächsten Änderung bei uns, Workshops nie automatisch erledigt) und
  `comparison=unconfirmed|missing|invalid`; kein Hinweis mehr auf `kh0` oder Exit 0 als Voraussetzung.
- request-policy §2.7 gleich dem Code (CC23).
- Unabhängiges Codereview (Codex, sonst D71-Ersatz) ohne high/critical; `git diff --check` sauber; Commits über
  `.githooks/pre-commit` ohne `--no-verify`.
- Live (Operator, eigener Liveauftrag): L-CC1 ein zurückgestellter Termin erscheint im Client als abgesagt bzw. mit
  `CANCELED` und verschwindet nach dem nächsten Gesamtlauf; L-CC2 Aufgabenliste in aCalendar+ mit Fälligkeit, Beginn
  in Beschreibung bzw. Titel, Häkchen bleibt bis zur nächsten Änderung, eigene Abgabe → erledigt. Bis dahin sind R1,
  R8 und R9 offen.

## 14. Annahmen und offene Fragen

- Entschieden (Nutzer 2026-11-07): D310–D315.
- Provisorisch — Annahme des Root, nachträglich zu bestätigen: D317, D318, D321, D323, D324, D325.
- Provisorisch mit Empfehlung, Nutzer gefragt 2026-11-07 (Tabelle „Offene Fragen“ in decisions.md):
  - **Beginn (D316):** A, A+B oder A+C; Empfehlung und Entwurf A+B.
  - **F-CC1:** Änderungen und neue Termine eines nicht bestätigten Bestands sofort (D320, Empfehlung) oder erst nach
    seiner Bestätigung (Vorschlag des Root „bleibt unverändert“)?
  - **F-CC2:** Markierung auch für alle Termine und Aufgaben eines Kurses oder Semesterteils, dessen Löschung
    zurückgestellt ist (D319, Empfehlung ja)?
  - **F-CC3:** Beschreibungszeile `CANCELED` wie vom Nutzer geschrieben; der RFC-Wert ist `CANCELLED` (D312,
    Empfehlung: so lassen).
  - **F-CC4:** Aufgaben auch für längst vergangene, nie abgegebene Aktivitäten (D322, Empfehlung ja, spiegeln; sie
    entfallen mit dem Kurs) oder erst ab einem Stichtag?
- Ändert eine Antwort die Empfehlung, passt der Root Plan und Spec vor Schritt 1 an (für D316 nur §6.5 und CC22).
