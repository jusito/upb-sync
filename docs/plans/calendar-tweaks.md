# Plan calendar-tweaks: Belegt und frei, Phasen, Anmeldeaufgaben, Fakultätsauswahl, Erinnerungen

Status: Entwurf 2026-11-08, Freigabe von Spec und Plan nach D71 · Spec-Paket:
[calendar-tweaks-spec](calendar-tweaks-spec.md) · Grundlage: [decisions.md](../decisions.md) D340–D345 (Nutzer,
entschieden 2026-11-08), D346–D351 (provisorisch; die Antworten zu F-CT1–F-CT3 provisorisch, empfohlen, Nutzer gefragt 2026-11-08); D104, D313, D314,
D316, D319, D322, D327; [spec.md](../spec.md) §3.1, §5.5 (Nachträge „Darstellung je Art“, „Anmeldephasen als
Aufgaben“, „Erinnerungen in der Aufgabenliste“), §6 · setzt das Paket [calendar-confirmation](calendar-confirmation.md)
voraus (auf `main`, f9eff6d).

## 1. Ziel und Abgrenzung

**Anlass (Nutzer, 2026-11-08):** „Wir sollten noch die VEVENT und VTODO Eigenschaften und überlappungen tweaken.
Semester braucht man vermutlich nie als eigenständigen Eintrag, Vorlesungszeit unklar, außerdem sind alle diese
generischen Einträge mit "beschäftigt" eingetragen. Es gibt außerdem Prüfungsanmeldung Phase 1 und KW Phase 1? Real
World Crypto hat für Mntag den 9 jetzt ein Todo und Kalendereintrag, kann sinnvoll sein bin ich mir nur unsicher.
Voschläge?“

**Ziel:**

1. Belegt (`OPAQUE`) sind nur echte Termine mit Dauer; Fristen, Phasen und Marker sind frei (D340, D350).
2. Semester ohne Eintrag; Vorlesungszeit als zwei ganztägige Marker (D341).
3. An- und Abmeldephasen als freier Ganztagsbalken; Anmeldephasen zusätzlich als Aufgabe (D343, D348).
4. Fristtermine als freier Zeitpunkt ohne Dauer; Aufgabe und Termin bleiben beide (D344).
5. Fakultätsauswahl `SYNC_FACULTIES` für die Fristen-Regeln, mit optionalem Feld `faculties` je Regel (D342, D349,
   D351).
6. Erinnerungen (`VALARM`) nur in Aufgaben: Beginn, Halbzeit, ohne Beginn 1 Tag vorher (D345–D347).

**Nicht Teil:** Änderungen an `events.json` (Schema, Zeiten), an request-policy §2.7 (kein neuer Request, K4 lässt
`VALARM` in einem `VTODO` schon zu, B6), an Löschen nach Tombstones (D327) außer den neuen Namen; Erinnerungen an
Terminen; `AUDIO`, `EMAIL`, RFC 9074.

## 2. Befunde (Code `main` f9eff6d, gelesen 2026-11-08)

| # | Befund | Folge |
|---|---|---|
| B1 | `ical.body` setzt `TRANSP:TRANSPARENT` nur für `Date`; ein `TimePoint` hat kein `TRANSP` und gilt nach RFC 5545 §3.8.2.7 als `OPAQUE` | Regelphasen mit `times` (z. B. `lv-phase-1` 08:00–23:59 über vier Wochen) erscheinen als wochenlang belegter Block; Uni-Web-Termine (immer `Date`) waren schon frei. Ursache der Beobachtung „beschäftigt“ |
| B2 | `uni_web.py` `_rule_events`: `RuleResult` mit `time_start` → `TimePoint(begin+time_start, finish+time_end)`, sonst `Date(begin, finish)` | Phasen kommen je nach Beleg als Zeitpunkt oder als Datum; die Darstellung muss beide abdecken. `times` gibt es nur für `WS`/`SS` (LV-Phasen) bzw. nur für `WS2026-27` (Prüfungsphasen) |
| B3 | `deadline-rules.yaml`: `pruefung-phase-1` (`general`) und `pruefung-phase-1-kw` (`faculty-kw`, Beginn = Beginn von `pruefung-phase-1`), `lv-abmeldung` und `lv-abmeldung-kw`; `lv-phase-1`/`-2` sind `registration` und haben kein KW-Gegenstück; `pruefung-phase-2` ist `teaching-units` | Ursache „Prüfungsanmeldung Phase 1 und KW Phase 1“; Filter nach Berechnung, damit `pruefung-phase-1-kw` seinen Bezug behält; `lv-phase-1`/`-2` gelten für beide (D351) |
| B4 | Uni-Web liefert je Semester `semester`, `lecture-period`, `lecture-free` (Weihnachten) als `Date`, Bestand `general-<sem>` | Semestergrenzen bleiben im Bestand (Bezug der Regeln, `semester_of`), nur der Kalender lässt sie weg |
| B5 | `service._desired` erzeugt je Termin genau ein Item, `unrepresentable` = `item_name(key, id)` bei `None`; `reconcile.tombstone_names` berechnet einen Namen je Tombstone | Für zwei Marker und D3 je Name müssen beide Stellen eine Namensmenge je Termin kennen (§3.3) |
| B6 | Policy `_dav_rejected`-Prüfung des PUT-Bodys zählt nur `BEGIN:VEVENT`/`BEGIN:VTODO` (`policy.py` Z. 612–616) | `VALARM` in einem `VTODO` passiert K4 ohne Policy-Änderung; Test CT15 hält das fest |
| B7 | `tasks.derive` nur für `course-<id>` und Module `assign`, `quiz`, `workshop`; `tasks.released` nur für Kursbestände und Fälligkeitstypen | Anmeldeaufgaben brauchen eigene Ableitung und eigenes Löschen (§4) |
| B8 | `tasks.item`: `sha256 = content_sha256(payload)`; `content_sha256` entfernt nur `DTSTAMP`/`LAST-MODIFIED` | Für D347 (5) wird der Hash über die Fassung mit allen Erinnerungen gebildet, der Body enthält nur künftige (§6.3) |
| B9 | `snapshot._marked`: `semester:<sem>` markiert alle Termine von `general-<sem>` und `timetable-<sem>` | Anmeldeaufgaben und Marker sind ohne Zusatz markiert, wenn ihr Termin markiert ist |
| B10 | `env_checks.DEFAULTS`, `CHECKS`; `start_sync.arguments` prüft `SYNC_UID`, `SYNC_GID`, `SYNC_SEMESTERS`, `SYNC_EXTRA_COURSES`; `cli.py` liest `course_selection(os.environ)`; `tests/test_template_env.py` verlangt Gleichheit von Vorlage, Compose und `DEFAULTS` | `SYNC_FACULTIES` folgt demselben Muster; Vorlage, Compose (Sync, `validate-env`) und `DEFAULTS` ändern sich im selben Commit (sonst rot) |

## 3. Darstellung der Termine (D340, D341, D343, D344, D350)

### 3.1 Tabelle

Wie spec §5.5 „Darstellung je Art“. Klassen in `ical`:

| Klasse | `type` | `time` | Ergebnis |
|---|---|---|---|
| Termin | `course-event`, `exam`, `start`, `other` | `time-point` mit `end` nach `start` | `DTSTART`, `DTEND`, `TRANSP:OPAQUE` |
| Zeitpunkt | jede Art außer Phase, Vorlesungszeit, Semester | `time-point` ohne Dauer, oder Frist (`submission`, `opens`, `closes`, `cutoff`, `grading-opens`, `grading-closes`) mit beliebigem `end` | nur `DTSTART`, `TRANSP:TRANSPARENT` |
| Phase | `registration`, `deregistration` | `time-point` oder `date` | `DTSTART;VALUE=DATE` Tag von `start` (Berlin), `DTEND;VALUE=DATE` Tag von `end` (sonst `start`) + 1; `TRANSPARENT`; mit Uhrzeit Zeile `Zeitraum: …` |
| Vorlesungszeit | `lecture-period` | `date` (oder `time-point`, dann die Tage in Berlin) | zwei Ressourcen „Vorlesungsbeginn“, „Vorlesungsende“, je ganztägig ein Tag, `TRANSPARENT` |
| Semester | `semester` | jede | keine Ressource, nicht `items_skipped` |
| Ganztägig | jede übrige Art | `date` | wie bisher, `TRANSPARENT` |

- `TRANSP` steht in jedem `VEVENT` genau einmal, nach `STATUS` (Position wie bisher bei `Date`).
- Beschreibung: `Zeitraum: TT.MM.JJJJ hh:mm – TT.MM.JJJJ hh:mm` (Phase mit Uhrzeit und `end`), `Ab: TT.MM.JJJJ hh:mm`
  (Phase mit Uhrzeit ohne `end`), `Zeitraum: TT.MM.JJJJ – TT.MM.JJJJ` (Marker); jeweils direkt nach `Art: …`. Ortszeit
  Europe/Berlin, ein Gedankenstrich `–` mit Leerzeichen.
- Marker: `SUMMARY:Vorlesungsbeginn` bzw. `SUMMARY:Vorlesungsende` (feste Beschriftung; der `title` des Termins
  steht nicht im Titel), `CATEGORIES:Allgemein`, `Art: Vorlesungszeit`, `Quelle: …`, `STATUS` wie beim Termin
  (`CANCELLED`, wenn markiert; Uni-Web ist verbindlich, also sonst kein `STATUS`).

### 3.2 Namen

- `n(key, id)` wie bisher (D104).
- Marker: `m(key, id, part)` = erste 32 Hexziffern von `sha256("upb-sync-calendar-v1\0" + key + "\0" + id + "\0" +
  part)`, `part` ∈ {`begin`, `end`}. Die Eingabe enthält ein drittes `\0`, ist also nie gleich der Eingabe von `n`.
- `names(key, event)` = {`n`, `m(begin)`, `m(end)`}: die möglichen Namen eines Termins, unabhängig von seinem Typ.

### 3.3 Löschen (zu D327)

- **D1:** Ein Tombstone `(key, id)` gibt alle drei möglichen Namen frei (`reconcile.tombstone_names` erhält eine
  Funktion, die eine Namensmenge liefert).
- **D3 je Name:** Für jeden Termin eines gültigen Bestands sind `names(key, event)` minus die Namen, die er in dieser
  Runde ergibt, freigegeben (Semester: alle drei; Vorlesungszeit: `n`; Termin ohne Zeitpunkt oder > 64 KiB: alle drei;
  sonst die zwei Marker-Namen). Ressourcen, die es nicht gibt, kosten nichts (Freigabe gilt nur für gelistete Namen).
- **D2, D4, D8** unverändert; der Dienststand ordnet jedem Marker den Bestand `key` zu.
- **Übergang (Review-Runde 1, CTS-R3: nur geänderter Vergleichsinhalt):** Ein PUT folgt nur, wo sich der Vergleichsinhalt
  (Body ohne `DTSTAMP`/`LAST-MODIFIED`, bei Aufgaben mit allen Erinnerungen der Regel, §6.3) ändert. Erste Runde nach
  dem Update:
  - PUT mit `If-Match`: jeder Termin als `time-point` (bisher ohne `TRANSP`, B1; Fristen verlieren zudem ein
    `DTEND`) und jede Phase mit Uhrzeit (wird ganztägig);
  - DELETE: je Semester-Termin seine Ressource, je Vorlesungszeit der alte Balken (D3); PUT mit `If-None-Match: *`:
    zwei Marker je Vorlesungszeit, jede neue Anmeldeaufgabe;
  - kein Request: ganztägige Termine (`date`) außer Semester und Vorlesungszeit; ihr Body bleibt bytegleich, weil
    `TRANSP:TRANSPARENT` schon an derselben Stelle steht und keine Zeile hinzukommt (§3.1);
  - Aufgaben: PUT nur für offene (`NEEDS-ACTION`), weil ihre Vergleichsfassung jetzt Erinnerungen hat; erledigte und
    markierte bleiben ohne Request (keine Erinnerungen, §6.1);
  - keine Rückfrage; KH4 (> 10 % Schreibfehler) gilt wie bisher.

## 4. Anmeldephasen als Aufgaben (D343, D348)

### 4.1 Ableitung

- Je Bestand `general-<sem>` und Termin `type = registration`, `time.kind` ≠ `unknown`: eine Aufgabe `PhaseTask(key,
  event, marked)`; jede Quelle (heute nur `rules`).
- Name `t(key, id)` = erste 32 Hexziffern von `sha256("upb-sync-tasks-v1\0" + key + "\0" + id)`; PANDA-Aufgaben nutzen
  dieselbe Domäne mit einer cmid (nur Ziffern), eine Termin-ID enthält immer `:`.

### 4.2 Abbildung

| Eigenschaft | Regel |
|---|---|
| `DUE` | Ende der Phase: `time-point` → `end` (sonst `start`) mit `TZID`; `date` → `VALUE=DATE` des Tags `end` |
| `DTSTART` | `start` mit gleichem Werttyp, nur wenn früher als `DUE` (D322) |
| `SUMMARY` | `title`; vor dem Beginn mit Präfix `[ab TT.MM.] ` (D316 Option B, wie PANDA-Aufgaben) |
| `CATEGORIES` | `Allgemein` |
| `URL` | `url` des Termins, nur kanonisch (Regeln haben keine) |
| `DESCRIPTION` | `CANCELED` (markiert), `Ab: …`, `Art: Anmeldung`, `Quelle: <SOURCES>` (Regel: `Regel (unverbindlich)`), je Vorbehalt `Vorbehalt: …`, Hinweis bei `ambiguous`, `Link: …` |
| `STATUS` | `CANCELLED` (Termin markiert, B9), sonst `NEEDS-ACTION`; nie `COMPLETED` |
| `VALARM` | §6 |

- Der Digest eines Takts nimmt Anmeldeaufgaben, deren Beginn erreicht ist, wie bisher über `tasks.started` auf.

### 4.3 Löschen

- (1) Tombstone `(key, id)` eines gültigen `general-<sem>`, der die ID nicht mehr hält → `t(key, id)` frei.
- (2) Bestand fehlt und steht in `retired_stores` → D2 wie bisher über den Dienststand.
- (3) Termin steht im gültigen Bestand, ergibt aber keine Aufgabe (`unknown`, anderer `type`) → `t(key, id)` frei.
- Sonst bleibt die Aufgabe (D8, `tasks_orphaned`).
- Ungültige Eingaben wie D327 (Review-Runde 1, CTS-R1): ein ungültiger Bestand (D6) → für seine Aufgaben weder PUT noch
  DELETE, andere Bestände laufen weiter; eine ungültige Tombstone-Datei (D7) → nur Löschen nach Tombstone (1) entfällt,
  (2), (3), Anlegen und Ändern laufen. Die Runde ist in beiden Fällen `incomplete`.

## 5. Fakultätsauswahl `SYNC_FACULTIES` (D342, D349, D351)

### 5.1 Sync

- `env_checks`: `DEFAULTS["SYNC_FACULTIES"] = "non-kw"`; Prüfung `sync_faculties`: leer oder `^(non-kw|kw)(,(non-kw|kw))?$`
  ohne Wiederholung; Fehlertext ohne Wert („must be non-kw, kw or both, comma-separated“); Leser `faculties(env)` →
  `frozenset`.
- `start_sync.arguments` prüft `SYNC_FACULTIES` mit den übrigen Sync-Werten; `cli.py` liest den Wert aus der Umgebung,
  ungültig → Exit 4 (`invalid_call`) vor Requests.
- Regeldatei (D351): `rule_file.py` lässt das optionale Feld `faculties` zu (nicht leere Liste aus `non-kw`, `kw`,
  ohne Wiederholung; sonst `rules_invalid`); Version bleibt 2. `RuleResult` erhält `faculties` (`frozenset`): das Feld,
  sonst `{"kw"}` für `scope: faculty-kw` und `{"non-kw"}` für alle anderen. `services/sync/config/deadline-rules.yaml`:
  `lv-phase-1` und `lv-phase-2` erhalten `faculties: [non-kw, kw]`, `checked` bleibt (keine fachliche Neuprüfung der
  Fristen-Seite).
- `uni_web._rule_events`: nach `calculate(...)` nur `RuleResult` mit `result.faculties & faculties` in Events wandeln.
  Die Berechnung selbst bleibt (Bezüge, `ReferenceMissing`).
- Löschen: Ein abgewählter Regeltermin fehlt im neuen Regelsatz; die Löschphase entfernt ihn nach §5.6 (Bereich
  `rules:<sem>` vollständig, Schutz M/H2/H3, Tombstone). Ein Pilot oder Einzelquellenlauf löscht nicht (D280).

### 5.2 Compose, Vorlage, README

- `services/sync/compose.yaml` und `services/util/compose.yaml` (`validate-env`): `SYNC_FACULTIES:
  "${SYNC_FACULTIES:-non-kw}"`.
- `template.env`, nach `SYNC_EXTRA_COURSES` (wörtlich):

  ```
  # Optional: Fakultät für die Fristen-Regeln: non-kw (alle außer KW), kw (Fakultät KW) oder beide, kommagetrennt
  # ohne Leerzeichen, z. B. non-kw,kw. KW-Regeln zählen als kw, alle übrigen als non-kw. Wirkt ab dem nächsten Lauf.
  # SYNC_FACULTIES=non-kw
  ```

- README, Abschnitt „PAUL, Uni-Web und Fristen“, neuer Absatz nach der Liste der Datumsformen (wörtlich, Zahlen
  anpassen, falls sich D-Nummern ändern):

  > **Fakultät (D342):** `SYNC_FACULTIES` in der `.env` wählt, welche Regeln in den allgemeinen Teil kommen: `non-kw`
  > (Standard; alle Regeln außer `scope: faculty-kw`), `kw` (nur `faculty-kw`) oder `non-kw,kw` (beide). Das
  > optionale Regelfeld `faculties: [non-kw, kw]` ordnet eine Regel ausdrücklich zu; so gelten die LV-Phasen 1 und 2
  > für beide (D351). Berechnet
  > werden immer alle Regeln; abgewählte Regeltermine verschwinden im nächsten Gesamtlauf aus Ablage und Kalender. Ein
  > ungültiger Wert stoppt `validate-env` mit `[validate-env] ERROR SYNC_FACULTIES: …`, ohne den Wert zu nennen.

- README, Abschnitt „PAUL, Uni-Web und Fristen“: in der Aufzählung der Regelfelder „optional `end`, `times`,
  `caveat`, `note` und `faculties`“.
- README, Abschnitt „Kalender (CalDAV)“, Punkte ergänzen: belegt nur Termine mit Dauer, sonst frei; Semester ohne
  Eintrag, Vorlesungszeit als zwei Marker; Phasen als Ganztagsbalken mit Uhrzeit in der Beschreibung; Anmeldephasen als
  Aufgabe; Fristen als Zeitpunkt ohne Dauer; Erinnerungen in Aufgaben (Beginn, Halbzeit ab 2 Tagen Spanne, sonst 1 Tag
  vorher; nie in der Vergangenheit; eigene Änderungen an Erinnerungen bleiben bis zur nächsten Änderung bei uns);
  Hinweis zum einmaligen Neuschreiben nach dem Update (Termine mit Uhrzeit, Phasen mit Uhrzeit, offene Aufgaben; Häkchen
  offener Aufgaben einmal überschrieben).

## 6. Erinnerungen (D345–D347)

### 6.1 Regel

| Fall | Erinnerungen |
|---|---|
| Aufgabe `NEEDS-ACTION` mit Beginn S < F | bei S; bei H = S + (F − S)/2 (abgerundet auf die Minute), nur bei F − S ≥ 2 Tagen |
| Aufgabe `NEEDS-ACTION` ohne Beginn, oder S ≥ F | bei F − 24 h |
| `COMPLETED` oder `CANCELLED` | keine |
| jedes `VEVENT` | keine |

- S und F: Zeitpunkt; bei `date` 08:00 Europe/Berlin dieses Tages (D347 (1)). Der Beginn zählt auch, wenn `DTSTART`
  nach D322 fehlt (anderer Werttyp).
- Gleiche Zeitpunkte zweier Erinnerungen ergeben eine.

### 6.2 Form (RFC 5545 §3.6.6, §3.8.6.3)

```
BEGIN:VALARM
ACTION:DISPLAY
TRIGGER;VALUE=DATE-TIME:20261115T070000Z
DESCRIPTION:<SUMMARY ohne Präfix, escaped>
END:VALARM
```

- Nach `PERCENT-COMPLETE`/`STATUS`, vor `END:VTODO`, zeitlich aufsteigend; gefaltet und escaped wie der Rest; Text nur
  aus dem Titel (Register-Prüfung des ganzen Bodys wie bisher).
- Kein `REPEAT`, `DURATION`, `ATTACH`, `ATTENDEE`, `UID`, `ACKNOWLEDGED`, `RELATED-TO`, `PROXIMITY`.

### 6.3 Vergangenheit und Abgleich (D347 (5))

- `tasks.body(task, …, now)` lässt jede Erinnerung mit Zeitpunkt ≤ `now` weg.
- `tasks.item` bildet zusätzlich die Vergleichsfassung mit allen Erinnerungen der Regel (ohne `now`-Filter) und setzt
  `sha256 = content_sha256(Vergleichsfassung)`. Der Präfix nach D316 bleibt Teil beider Fassungen (er ändert den Digest
  über `started` wie bisher).
- Folge: Das Verstreichen einer Erinnerung ändert weder `sha256` noch Digest; kein PUT. Ein PUT aus anderem Grund
  (Inhalt, Präfix, Nutzer hat gelöscht) sendet nur künftige Erinnerungen.
- Nach Verlust des Dienststands: einmaliges Überschreiben wie bisher (calendar-sync §6.4), dabei nur künftige.

### 6.4 Optionen (für das Review; Entscheidung D345, Ausformung provisorisch)

| Frage | Optionen | Wahl |
|---|---|---|
| Wo | Aufgaben; Termine; beide | Aufgaben (entschieden, D345): Termine meldeten jede Frist doppelt und jede Vorlesung |
| Aktion | `DISPLAY`; `AUDIO`; `EMAIL` | nur `DISPLAY` (entschieden): Radicale versendet keine Mails, Ton wählt das Programm |
| Form | absolut UTC; `RELATED=END` mit Dauer; `RELATED=START` | absolut (D346, provisorisch): eine Form auch für Datumswerte; kein Fehlgriff bei Programmen ohne `RELATED` |
| Vergangenheit | beim Schreiben weglassen; per PUT entfernen; immer senden | weglassen (D347, provisorisch) |
| Halbzeit | immer; ab 2 Tagen Spanne | ab 2 Tagen (D347, provisorisch, F-CT3) |

## 7. Tests (Pflicht → Test, Test zuerst)

DAV-Mock und Harness wie calendar-confirmation §8.

| # | Pflicht | Test (Datei) | Erwartung |
|---|---|---|---|
| CT1 | Belegt/frei (D340, D350) | `services/calendar-sync/tests/test_ical.py` | Tabelle §3.1 je Zeile: `course-event`, `exam`, `start`, `other` mit Dauer → `DTEND` und `TRANSP:OPAQUE`; ohne Dauer → kein `DTEND`, `TRANSPARENT`; `exam` als `date` → ganztägig, `TRANSPARENT`; genau eine `TRANSP`-Zeile je Body |
| CT2 | Fristen als Zeitpunkt (D344) | `test_ical.py` | `submission`, `opens`, `closes`, `cutoff`, `grading-*` mit `end` > `start` → nur `DTSTART`, `TRANSPARENT`; als `date` → ganztägig |
| CT3 | Phasen (D343) | `test_ical.py` | `registration`/`deregistration` als `time-point` 08:00 Tag A – 23:59 Tag B → `DTSTART;VALUE=DATE:A`, `DTEND;VALUE=DATE:B+1`, `Zeitraum: … 08:00 – … 23:59` direkt nach `Art:`; ohne `end` → ein Tag, `Ab: …`; als `date` → ohne Zeile `Zeitraum`; Tagesgrenze in Berlin (UTC-Abend) richtig; T−2-Abmeldung → ein Tag |
| CT4 | Semester, Marker (D341) | `test_ical.py`, `test_service.py` | `semester` → kein Item, `items_skipped` unverändert; `lecture-period` → zwei Items mit Namen `m(begin)`, `m(end)`, festen Titeln, `Zeitraum`, ein Tag je Marker; markiert → beide `CANCELLED` |
| CT5 | Namen und D1/D3 (§3.3) | `test_reconcile.py`, `test_service.py` | Tombstone einer Vorlesungszeit → beide Marker gelöscht; alter Einzelname `n` einer Vorlesungszeit gelistet → DELETE (D3); Semester-Ressource gelistet → DELETE; Termin wird `unknown` → alle drei Namen frei; `m` ≠ `n` für alle IDs der Fixtures |
| CT6 | Übergang (§3.3) | `test_service.py` | Kalender und Aufgabenliste mit Bodies eines Builds vor dem Paket: erste Runde → PUT mit `If-Match` für jeden Termin als `time-point` und jede Phase mit Uhrzeit, DELETE für Semester und alten Balken, PUT für Marker und neue Anmeldeaufgaben, PUT für offene Aufgaben; **kein PUT** für einen unveränderten ganztägigen Termin (z. B. `lecture-free`) und für eine erledigte sowie eine markierte Aufgabe (Body bytegleich bis auf Stempel); zweite Runde → 0 Schreib-Requests |
| CT7 | Anmeldeaufgaben bilden (D343, D348) | `services/calendar-sync/tests/test_tasks.py` | `registration` in `general-<sem>` → Aufgabe mit Tabelle §4.2 je Eigenschaft; `deregistration` → keine; `unknown` → keine; `registration` in `course-<id>` → keine; Name `t(key, id)` verschieden von jedem PANDA-Aufgabennamen der Fixtures; nie `COMPLETED`; Präfix vor dem Beginn und Digest wie CC23 |
| CT8 | Anmeldeaufgaben löschen (§4.3) | `test_tasks.py`, `test_service.py` | Tombstone der Regel-ID → DELETE; `retired_stores` → DELETE; Termin `unknown` → DELETE (D3); Bestand ungültig → für ihn weder PUT noch DELETE, andere Bestände normal, `incomplete` (D6); Tombstone-Datei ungültig → kein DELETE nach Tombstone, aber DELETE nach `retired_stores` und D3 sowie PUT neuer Aufgaben laufen, `incomplete` (D7); Termin fehlt ohne Tombstone → bleibt, `tasks_orphaned`; markiert (`event:`, `semester:`) → `CANCELLED`, keine Erinnerungen |
| CT9 | Erinnerungen (D345, D347) | `test_tasks.py` | Tabelle §6.1: Beginn und Halbzeit bei Spanne ≥ 2 Tagen; nur Beginn bei kürzerer Spanne; ohne Beginn F − 24 h; `date` → 08:00 Berlin (Sommer- und Winterzeit, UTC richtig); Beginn ohne `DTSTART` (anderer Werttyp) zählt; erledigt, markiert → keine; `VEVENT` → nie `VALARM` (Suche über alle CT1–CT4-Bodies) |
| CT10 | Form (D346) | `test_tasks.py` | genau `ACTION:DISPLAY`, `TRIGGER;VALUE=DATE-TIME:<…Z>`, `DESCRIPTION` = Titel ohne Präfix; kein `AUDIO`, `EMAIL`, `REPEAT`, `DURATION`, `UID` im `VALARM`; Faltung, Escaping, CRLF; aufsteigend; gleiche Zeitpunkte einmal |
| CT11 | Vergangenheit (D347 (5)) | `test_tasks.py`, `test_service.py` | mit Beginn (Spanne ≥ 2 Tage): `now` vor S → S und H; `now` nach S, vor H → nur H; `now` nach H → kein `VALARM`; ohne Beginn: `now` vor F − 24 h → genau F − 24 h, danach → kein `VALARM`; `sha256` gleich für `now` vor und nach S und nach H (bei gleichem Präfix); Uhr über H gestellt → Digest gleich, 0 Requests über drei Takte; danach Fälligkeit geändert → genau ein PUT ohne verstrichene Erinnerungen |
| CT12 | Häkchen und Erinnerungen des Nutzers (D345) | `test_reconcile.py`, `test_service.py` | Nutzer ändert eine Erinnerung (fremder ETag, gleiches eigenes `sha`) → 0 Requests; unsere Änderung → PUT mit `If-Match`, Erinnerungen nach Regel |
| CT13 | Fakultätsauswahl im Sync (D342, D349, D351) | `services/sync/tests/sources/test_uni_web_source.py`, `services/sync/tests/deadlines/` | `non-kw` → keine `faculty-kw`-Regel im Bestand, `pruefung-phase-1` da; `kw` → `faculty-kw`-Regeln und `lv-phase-1`/`-2` (Feld `faculties`), `pruefung-phase-1-kw` mit Beginn aus `pruefung-phase-1`, `pruefung-phase-1` fehlt; `non-kw,kw` und `kw,non-kw` → alle; Wechsel `non-kw,kw` → `non-kw` in einem Gesamtlauf → Regeltermine entfernt, Tombstones vorhanden; in einem Pilot → nichts gelöscht; Regeldatei: `faculties` leer, mit Wiederholung, unbekanntem Wert oder als Text → `rules_invalid`; ohne Feld Zuordnung nach `scope`; ausgelieferte Regeldatei gültig, `lv-phase-1`/`-2` mit beiden |
| CT14 | Variable (D342, D349) | `packages/core/tests/test_env_checks.py`, `services/util/tests/test_validate_env.py`, `services/sync/tests/test_start_sync.py`, `services/sync/tests/test_cli.py`, `tests/test_template_env.py`, `tests/test_compose_contract.py`, `tests/test_env_values_never_written.py` | gültig: leer, `non-kw`, `kw`, `non-kw,kw`, `kw,non-kw`; ungültig: `KW`, `kw,kw`, `kw, non-kw`, `wiwi`, `,kw`, Steuerzeichen → Name ohne Wert in der Ausgabe, Exit 4 im Sync vor Requests; Compose nur Sync und `validate-env` mit `${SYNC_FACULTIES:-non-kw}`; Vorlage `# SYNC_FACULTIES=non-kw` mit Erklärung; Wert nie in Logs oder `state/` |
| CT15 | Policy (B6) | `packages/core/tests/net/test_policy_dav.py` | K4 auf `<auf>` mit `VTODO` samt drei `VALARM` → zugelassen; `VEVENT` im selben Body weiter abgelehnt |
| CT16 | Bestehende Tests | — | Golden-Bodies in `test_ical.py`, `test_tasks.py` und der Acceptance-Erwartung bewusst neu (TRANSP, kein `DTEND` bei Fristen, Erinnerungen); CC9 „unmarkiert bytegleich zum Golden-Body vor dem Paket“ gilt gegen den neuen Golden-Body |

## 8. Docker-Abnahme (durch einen Subagenten, Abnahme durch den Root)

Wie calendar-confirmation §10 mit `services/calendar-sync/acceptance/acceptance.py radicale` (Wegwerf-Radicale hinter
TLS, synthetische `.env`, kein Uni-Verkehr); dazu `env-gate`.

1. `seed_payload` erhält in `general-WS2026-27`: `semester`, `lecture-period` (Datum), `registration` mit Uhrzeit
   (Beginn in der Vergangenheit, Ende ≥ 3 Tage in der Zukunft), `registration` als Datum (Beginn in der Zukunft),
   `deregistration`; in `timetable-WS2026-27` eine Sitzung mit Dauer; im Kurs eine Prüfung mit Dauer und eine Abgabe
   mit `end`.
2. T1 Darstellung: Sitzung und Prüfung `TRANSP:OPAQUE` mit `DTEND`; Abgabe ohne `DTEND`, `TRANSPARENT`; Phasen
   `VALUE=DATE`, `TRANSPARENT`; keine Semester-Ressource; genau zwei Marker; alle anderen `TRANSPARENT`.
3. T2 Übergang: Kalender zuerst mit dem Seed nach dem Format von calendar-confirmation (alter Golden-Stand inkl.
   Semester und Balken) füllen, dann neues Image → Semester und Balken gelöscht, Marker angelegt, zweite Runde nur K1
   und K3.
4. T3 Anmeldeaufgaben: zwei Aufgaben in `upb-sync-tasks/` (eine je `registration`), keine für `deregistration`;
   `DUE`, `DTSTART`, `Art: Anmeldung`; Tombstone der Regel-ID → Aufgabe und Balken gelöscht.
5. T4 Erinnerungen: Anmeldeaufgabe mit Beginn in der Vergangenheit → nur Halbzeit (falls künftig) und keine
   Beginn-Erinnerung; Aufgabe mit Beginn in der Zukunft → Beginn und Halbzeit; `TRIGGER;VALUE=DATE-TIME:…Z`, nur
   `ACTION:DISPLAY`; kein `VALARM` in einer Kalender-Ressource; Neustart ohne Änderung → nur K1 und K3 je Collection.
6. T5 `SYNC_FACULTIES`: `env-gate` mit `SYNC_FACULTIES=wiwi` → `validate-env` Exit ≠ 0, Zeile mit dem Namen, Wert nicht
   in Ausgabe und `logs/`; mit `kw,non-kw` → Exit 0; `docker compose config` (nur im Harness, nicht berichtet): die
   Variable nur in `sync` und `validate-env`.
7. G (unverändert): read-only, nicht-root, keine Werte aus der Umgebung in Logs und `state/`.

Ausgabe nur „gleich“/„verschieden“, Exit-Codes und Zahlen. Bestanden, wenn alle Punkte grün sind.

## 9. Schritte (Test zuerst; je Schritt ein Conventional Commit)

| # | Schritt | Prüfung → erwartet |
|---|---|---|
| 0 | Dieses Doku-Delta (Paket `calendar-tweaks-spec`) → Review (Codex, sonst D71-Ersatz) → Freigabe nach D71; F-CT1–F-CT3 sind mit der Empfehlung umgesetzt (provisorisch, Nutzer gefragt 2026-11-08) | Review ohne high/critical; `git diff --check` sauber; Doku-Tests und `check-contracts` grün |
| 1 | `feat(sync): choose the faculties of the deadline rules` (CT13, CT14): `env_checks`, `start_sync`, `cli`, `rule_file`, `deadline-rules.yaml`, `uni_web._rule_events`, beide Compose-Dateien, `template.env`, README-Absatz §5.2 | `uv run pytest packages/core/tests/test_env_checks.py services/util/tests services/sync/tests tests/test_template_env.py tests/test_compose_contract.py tests/test_env_values_never_written.py -q` grün |
| 2 | `feat(calendar-sync)!: mark only appointments with a duration as busy` (CT1–CT3) | `test_ical.py` grün |
| 3 | `feat(calendar-sync): show the lecture period as two markers and drop semester entries` (CT4–CT6) | `uv run pytest services/calendar-sync/tests -q` grün |
| 4 | `feat(calendar-sync): add registration phases to the task list` (CT7, CT8) | `test_tasks.py`, `test_service.py` grün |
| 5 | `feat(calendar-sync): remind of tasks at the start and halfway` (CT9–CT12, CT15) | `uv run pytest services/calendar-sync/tests packages/core/tests/net -q` grün |
| 6 | `docs: describe busy and free, markers, registration tasks and reminders` (README Kalender §5.2) | Referenzsuche „Vorlesungszeit“ und „Semester“ im Abschnitt Kalender stimmt mit spec §5.5 überein |
| 7 | `test(calendar-sync): extend the Radicale acceptance` (§8) | Docker-Abnahme bestanden |
| 8 | Abnahme: volle Suite, `check-contracts`, Docker-Abnahme durch einen Subagenten, unabhängiges Codereview | §11 |

## 10. Risiken

| # | Risiko | Gegenmaßnahme |
|---|---|---|
| R1 | Ein Programm ignoriert `TRANSP` bei Ganztagsterminen oder zeigt sie immer als belegt (aCalendar+ nicht geprüft) | `TRANSP` ausdrücklich in jedem `VEVENT`; Live-Prüfung L-CT1 |
| R2 | Programme unterstützen `VALARM` in `VTODO` verschieden: Android-Kalenderprovider über DAVx5 kennt für Termine meist nur „Minuten vor Beginn“; Aufgaben gehen über DAVx5 an eine Aufgaben-App (jtx Board, tasks.org, OpenTasks) mit eigener Unterstützung; aCalendar+ nicht geprüft | absolute Zeitpunkte (D346) sind die einfachste Form; Live-Prüfung L-CT2; fällt sie schlecht aus, Option B von D346 |
| R3 | Einwegsync: vom Nutzer geänderte Erinnerungen und Häkchen werden bei unserer nächsten Änderung überschrieben | entschieden (D345, D314); README nennt es |
| R4 | Mit dem Update ändert sich der Vergleichsinhalt vieler Ressourcen einmal (§3.3): jeder Termin mit Uhrzeit, jede Phase mit Uhrzeit, jede offene Aufgabe; Häkchen offener Aufgaben werden dabei einmal überschrieben | einmalig; ganztägige Termine, erledigte und markierte Aufgaben bleiben ohne Request (CT6); README-Hinweis; KH4 begrenzt Fehlerkaskaden |
| R5 | Ein Programm meldet beim ersten Abruf verpasste Erinnerungen nach | Erinnerungen in der Vergangenheit werden nie gesendet (D347 (5)) |
| R6 | Zeitpunkt ohne Dauer: manche Programme zeigen ihn als 0-Minuten-Termin oder ohne Uhrzeitbalken | so entschieden (D344); Aufgabe trägt die Fälligkeit zusätzlich |
| R7 | Eine allgemeine Regel, die auch für KW gilt, fehlt bei `kw` allein, wenn ihr das Feld `faculties` fehlt (B3) | D351: `lv-phase-1`/`-2` mit beiden; bei der Prüfung der Regeldatei je Semester `faculties` mitprüfen (README) |
| R8 | Wechsel der Auswahl entfernt mehrere Regeltermine auf einmal; M (≥ 50 % und ≥ 3) stellt zurück | so gewollt (§5.6): markiert im Kalender, bestätigt im nächsten Gesamtlauf |
| R9 | Phase mit Uhrzeit verliert im Balken die Uhrzeit | Zeile `Zeitraum: …` in der Beschreibung; Aufgabe fällig mit Uhrzeit |
| R10 | 08:00 für Daten ohne Uhrzeit passt nicht jedem | F-CT3; eine Konstante |

## 11. Definition of Done

- `uv run pytest -q` grün ohne Netz; jede Zeile CT1–CT16 hat einen Test.
- `rename_to_english.py check` und `check-contracts` je 0 Befunde; `tests/test_contract_docs.py` grün; keine neuen
  Fehlercodes (sonst spec §7.3 und `english_contracts.toml` nachziehen).
- Docker-Abnahme §8 bestanden (Bericht nur „gleich“/Exit-Codes/Zahlen), durch einen Subagenten, vom Root abgenommen.
- `template.env`, beide Compose-Dateien und `env_checks.DEFAULTS` gleich (`tests/test_template_env.py`); README nach
  §5.2.
- Unabhängiges Codereview (Codex, sonst D71-Ersatz) ohne high/critical; `git diff --check` sauber; Commits über
  `.githooks/pre-commit` ohne `--no-verify`.
- Live (Operator, eigener Liveauftrag): L-CT1 im Kalenderprogramm sind nur Stundenplan, Prüfungen und PANDA-Termine
  mit Dauer belegt, Phasen als Ganztagsbalken, zwei Marker, kein Semester; L-CT2 eine Aufgabe mit Beginn in 5 min und
  Fälligkeit in 3 Tagen meldet sich zum Beginn und zur Halbzeit, auch nach einem Häkchen-Test; L-CT3 nur die gewählte
  Fakultät erscheint. Bis dahin sind R1, R2 und R6 offen.

## 12. Annahmen und offene Fragen

- Entschieden (Nutzer 2026-11-08): D340–D345.
- Provisorisch — Annahme des Root, nachträglich zu bestätigen: D346 (Form absolut), D347 (Vergangenheit), D348
  (Anmeldeaufgaben), D349 (Filter im Sync), D350 (Klassen).
- provisorisch, empfohlen, Nutzer gefragt 2026-11-08 (Root, Tabelle „Offene Fragen“ in decisions.md): F-CT1 Option B, Feld `faculties` je Regel,
  `lv-phase-1`/`-2` für beide (D351); F-CT2 Prüfung nur mit Datum frei (D350); F-CT3 Halbzeit ab 2 Tagen und 08:00 für
  Daten (D347).
- Ändert eine Antwort die Empfehlung, passt der Root Plan und Spec vor Schritt 1 an.

## Abschluss

**Auftrag:** Root an den Umsetzungs-Subagenten (2026-11-08): Paket `calendar-tweaks` test-first und Schritt für Schritt
nach §9 umsetzen; führend sind dieser Plan (CT1–CT16, Schritte 0–8, Docker T1–T5/G, §11), spec §3.1, §5.5, §6,
D340–D351 und die Spec-Phase ([calendar-tweaks-spec](calendar-tweaks-spec.md), Review-Runde 1). Kern: `TRANSP` in
jedem `VEVENT`, Fristen als Zeitpunkt, Phasen als freier Ganztagsbalken mit `Zeitraum:`, Anmeldephasen als Aufgabe,
Marker der Vorlesungszeit statt Semester-Einträgen, `SYNC_FACULTIES` mit Feld `faculties` je Regel, `VALARM DISPLAY`
in Aufgaben (Beginn, Halbzeit ab 2 Tagen, sonst Fälligkeit − 24 h; absolut UTC; 08:00 für Daten; nie in der
Vergangenheit; ein verstreichender Erinnerungszeitpunkt löst keinen PUT aus), `template.env` und README nach §5.2.
Nutzerentscheidungen D340–D345; provisorisch D346–D351 (F-CT1–F-CT3 mit der Empfehlung). Umgesetzt ab Plan-Commit
88d290a.

**Basis:** 88d290a (Tag `pkg/calendar-tweaks/start`), Branch `feat/calendar-tweaks`, Worktree
`.local/agents/worktrees/calendar-tweaks`. Eine Basissuite vor dem Paket wurde nicht gemessen (der Hintergrundlauf
endete am Zeitlimit von 30 min, parallel zu Schritt 1).

### Schritte, rot/grün

| # | Commit | rot vor dem Schritt | grün nach dem Schritt |
|---|---|---|---|
| 1 | b05a37f Fakultätsauswahl im Sync (CT13, CT14) | 62 failed (Prüfung, Leser, Feld `faculties`, Filter, Compose, Vorlage) | Befehl §9 Schritt 1 samt Doku-Tests: 1876 passed; Golden `storage-readability.json` ohne die zwei KW-Regeltermine je Semester (Standard `non-kw`) |
| 2 | 2b37ce5 Belegt und frei (CT1–CT3, CT16) | `test_ical.py` 29 failed | `services/calendar-sync/tests` 332 passed; Golden-Bodies neu, `date_location` unverändert |
| 3 | f0b2cb7 Marker, Semester, Namen, Übergang (CT4–CT6) | 18 failed; CT4–CT6 gegen den Code von Schritt 2: 5 failed | 350 passed; mit den Kalendertests des Syncs 373 passed |
| 4 | e002637 Anmeldeaufgaben (CT7, CT8) | 17 failed; Dienststand-Schema 1 failed | 371 passed; `packages/core/tests/storage` und `test_calendar_confirmation.py` 521 passed |
| 5 | 3b69082 Erinnerungen (CT9–CT12, CT15) | CT9–CT12 ohne den Code: 14 failed; CT15 ohne Codeänderung grün (B6) | `services/calendar-sync/tests` und `packages/core/tests/net` 1500 passed |
| 6 | aa125a0 README Kalender | — | Referenzsuche „Vorlesungszeit“, „Semester“ im Abschnitt Kalender passt zu spec §5.5; Doku-Tests 44 passed |
| 7 | d46e0b7 Radicale-Abnahme (§8) | — | Harness-Test (Seed gegen den Code) 9 passed; Docker siehe unten, im ersten Lauf grün |

### Abnahme

- **Volle Suite** (`.venv/bin` im `PATH`, auf d46e0b7): 5353 passed (919 s).
- `rename_to_english.py check` 0 Befunde, `check-contracts` 0 Befunde, `generate_locations.py --check` sauber,
  `uv lock --offline --check` sauber, `git diff --check` sauber; Commits über `.githooks/pre-commit` ohne
  `--no-verify`.
- **Docker** (`.local/agents/scratch/calendar-tweaks/docker_acceptance.sh`, Wegwerfklon in `/tmp`, eigener
  Projektname und Wegwerf-Tags, Sync mit `network_mode: none`) auf d46e0b7: `env-gate` 59 passed, 0 failed (mit T5);
  `radicale` 56 passed, 0 failed (A–G, H1–H8, T1–T4). T2: Erstbefüllung mit einem Wegwerf-Image von
  `pkg/calendar-tweaks/start`, dann Übergangsrunde: `items_deleted` 2, `items_created` 2, `tasks_created` 2,
  `items_updated` 14, `tasks_updated` 3; zweite Runde nur K1 und K3. Container, Volumes, Images und Klone danach
  entfernt (geprüft).
- Live-Prüfungen L-CT1–L-CT3: ausstehend (Operator, eigener Liveauftrag); R1, R2, R6 bleiben bis dahin offen.

### Abweichungen und Annahmen

- D360 (provisorisch — Annahme des Root, nachträglich zu bestätigen): Ein `time-point` mit Dauer einer übrigen Art
  (z. B. `lecture-free`) behält `DTSTART` und `DTEND` und ist frei; §3.1 ließ den Fall offen.
- Die Fakultätsauswahl erreicht beide Regelschreiber (Uni-Web und PAUL rufen `_plan_rules`) über das neue Feld
  `Environment.faculties` (Standard aus `env_checks.DEFAULTS`); `cli.py` liest den Wert und reicht ihn weiter.
- Dienststand `calendar-sync.json`: Aufgaben dürfen jetzt auch einen Schlüssel `general-<sem>` tragen
  (`packages/core/.../storage/state.py`); ohne das wäre der Dienststand mit Anmeldeaufgaben ungültig.
- Aufgaben nennen je Vorbehalt eine Zeile `Vorbehalt: …` für jede Quelle (PANDA-Termine tragen keine Vorbehalte,
  die Bodies der PANDA-Aufgaben bleiben gleich).
- CT6 nutzt das Fixture `services/calendar-sync/tests/fixtures/before-calendar-tweaks.json`: Bodies, die der Code von
  88d290a erzeugt (Generator `.local/agents/scratch/calendar-tweaks/make_before_fixture.py`), werden mit einer
  Saat-Runde in DAV-Mock und Dienststand gelegt.
- Bestehende Tests angepasst: Kill-Szenario in `test_round.py` mit `lecture-free` statt `semester` (ein Semester ergibt
  keine Ressource mehr); `test_kw_summer_deadline_2028_stays_nonbinding` wählt `kw`; Hilfsfunktion `vtodo()` in
  `test_tasks.py` überspringt `VALARM`-Blöcke; Kalenderzustandstest erlaubt `general-<sem>` und lehnt jetzt
  `timetable-<sem>` ab.
- Abnahme §8: Das Image vor dem Paket wird aus `--before` (Standard `pkg/calendar-tweaks/start`) gebaut; T5 liest
  `logs/` über den Dienst `validate-env` (nur das Volume `logs`), nicht über `sync`.

### Review-Runden

Ausstehend (unabhängiges Codereview nach §11).
