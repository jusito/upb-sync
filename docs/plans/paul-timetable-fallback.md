# Plan paul-timetable-fallback — PAUL-Sitzungen aus der Monatsansicht, wenn der ICS-Export eines Monats unbrauchbar ist

Paket `paul-timetable-fallback`, Branch `feat/paul-timetable-fallback`, Basis `c2ae911` (Tag
`pkg/paul-timetable-fallback/start`). Status: **Plan und Vertragsänderung im Entwurf, Review ausstehend; noch kein Code.**

## Auftrag

- Nutzer (Chat, 2026-11-16, über den Root): „Ja der Fehler existiert auch bei mir, können wir dann einfach die Termine
  über den regulären Stundenplan laden? D.h. als Fallback?“
- Root (2026-11-16): Ist der ICS-Export eines Monats unbrauchbar (leer, abgeschnitten, ungültig; genau zu definieren), die
  Sitzungen dieses Monats aus PAULs regulärem Stundenplan lesen. ICS bleibt der erste Weg, damit ein reparierter Export
  von selbst wieder genutzt wird. Gleiche Ausgabe (Titel, Beginn, Ende, Ort), stabile IDs beim Wechsel zwischen ICS und
  Rückfall (oder die Folge dokumentieren), gleiche Bereichs- und Vollständigkeitssemantik, wertfreies Log (Weg je Monat).
  Vertrag: GET-Abrufe der Stundenplanseiten nur mit `ARGUMENTS` unverändert aus Links von Seiten desselben Laufs,
  begrenzt auf die Monate mit gescheitertem ICS im Sync-Fenster, kein POST. Wochen- oder Monatsansicht nach Inhalt und
  Zahl der Requests wählen; Nebenwirkungen prüfen und festhalten.
- Root, Nachtrag (2026-11-16): Monatsansicht redigiert verfügbar (`samples/live-2026-11-16/paul/month_0.html`), die
  Wochenseiten neu redigiert (Menü-IDs lesbar); beide Ansichten für die Entscheidung berücksichtigen.
- Ablauf: erst dieser Plan samt Vertragsentwurf, Commit, dann **Halt bis zum Review** des Plans und Vertrags; Code erst
  nach Freigabe (Test zuerst).

## Befund

Werkzeuge: kleine Auswertungen außerhalb des Repos (Links, Vorlagenkommentare, Zellstruktur, Abgleich mit dem ICS), nur
auf redigiertem Material: `samples/live-2026-11-16/paul/` (Woche, Tag, Monat), `samples/live-2026-11-08/paul/`,
`.local/agents/har-redacted/paul_fresh_login_2026-11-10_pseudo.har` (Einträge #59 MLSSTART, #78/#90 SCHEDULER, #102 C4,
#127 ICS).

### ICS-Export kaputt (Root-Proben 2026-11-15/16, Nutzer im Browser bestätigt)

- C5 meldet „erfolgreich exportiert“; C7 liefert für jeden Monat `200`, `Content-Type: text/calendar`,
  `Content-Length: 1`, Inhalt „B“; unabhängig von Wartezeit, Headern, HTTP/2, Client und vorherigem SCHEDULER-Besuch.
  Am 2026-11-10 lieferte derselbe Weg im Browser ein vollständiges UTF-16-ICS (11 848 Bytes, 22 `VEVENT` für November).
- Heute: `read` (`paul_ics.py`) scheitert an „B“ mit `ics_invalid`; jeder Bereich `paul:sessions:<jjjj-mm>` ist
  unvollständig. Prüfungen (C3) laufen.
- Beobachtung: Die PAUL-Seiten tragen am 2026-11-10 `version: 14.10.008`, am 2026-11-16 `version: 15.00.007`
  (alle Vorlagen). Vermutung: Der Exportfehler kam mit dem Versionswechsel. Folge heute schon: jede PAUL-Seite erzeugt die
  Warnung `paul_version` (unverändert, nicht Teil dieses Pakets).

### Seitenstruktur

**Wochenansicht** (`PRGNAME=SCHEDULER`, `week.htm`, Menü `000440`):

- Je Termin eine Zelle `td.appointment` mit `abbr="<Wochentag> Spalte <n>"`, Zeitspanne `HH:MM - HH:MM` in
  `span.timePeriod`, Raum als `ACTION`-Link im selben `span` (fehlt bei abgesagten Terminen), vollständiger Titel nur als
  `title`-Attribut des `COURSEPREP`-Links, Linktext = Kurzname. Datum nur über die Kopfzeile (`-A<tt.mm.jjjj>` in den
  Tageslinks).
- Abgesagter Termin (16.11., ICS `LOCATION:Termin entfällt`): Zelle ohne Raum, sonst gleich — **die Absage ist in der
  Wochenansicht nicht erkennbar**.
- Ganztägige Termine in `td.fulltime` (im Material leer). Enthält ein Formular `weekform` (POST „Aktualisieren“).
- Eine Seite je Woche: Für November bis März (Fenster eines Wintersemesters) etwa 22–23 Requests.

**Monatsansicht** (`PRGNAME=MONTH`, `month.htm`, Menü `000440`):

- Kopf `div.tbhead` = „November 2026“; je Tag `div.tbMonthDay title="<Tag>"` (Tage anderer Monate als
  `emptyDay`, im Material 6 leere + 30 Tage); je Termin `div.appMonth > a.apmntLink` mit
  `title="HH:MM - HH:MM / <Ort> / <Titel>"`, Linktext „HH:MM - <Kurzname>“, Link auf `COURSEPREP` (wird nie abgerufen).
- **Abgleich** Monatsansicht (live 2026-11-16) gegen ICS November (Browser 2026-11-10): **22 von 22** Terminen gleich in
  Tag, Beginn, Ende, Ort und Titel, auch `Termin entfällt` als Ort beim abgesagten Termin.
- Kein Formular. Eine Seite je Monat.
- Links: `Monat`-Link der Wochenseite `-N<Sitzung>,-N000440,-A01.<mm>.<jjjj>,-A,-N<Ziffern>` (beobachtet #78, #90);
  auf der Monatsseite Vor/Zurück `-A<tt.mm.jjjj>,-AN|-AP,-N<Ziffern>` (Titel „Dezember“/„Oktober“). `MONTH`-Links stehen
  nur auf Stundenplanseiten, nicht auf MLSSTART, C3 oder C4 (geprüft: 2026-11-08 alle Seiten, #59, #102).
- Einstieg: Menülink „Stundenplan“ `-N<Sitzung>,-N000440,-A,-A,-N1,-N<Ziffern>,-N0` steht im Menü jeder angemeldeten
  Seite, auch auf der C4-Seite (#102), und zeigt die aktuelle Woche.
- `-N<Ziffern>` (sechstes bzw. fünftes Element) erscheint auch in `MYREGISTRATIONS` und `STUDENT_RESULT`; Vermutung:
  Personen- oder Studierenden-ID. Wird wie die Sitzungsnummer behandelt (nur im Speicher, maskiert, nie geloggt).

**Tagesansicht** (`schedule.htm`): ein Tag, ohne Mehrwert.

### Event-IDs heute und warum ICS-kompatible IDs aus dem Stundenplan nicht gehen

- Heute: `ids.paul_session(uid)` = `paul:session:<ICS-UID>`; die UID (15 Ziffern) ist je Termin verschieden.
- Die Stundenplanseiten tragen die UID nicht. Beleg: Im Mitschnitt 2026-11-10 stehen die ICS-UIDs im Klartext, obwohl
  `har_redact.py` alle `-N`-Werte der Seiten (#78, #90, auch die je Termin verschiedenen `COURSEPREP`-Elemente) sammelt
  und nach allen Dateien global ersetzt (`har_redact.py` Z. 314 ff.). Wäre ein `-N`-Wert gleich einer UID, wäre die UID
  im ICS ebenfalls ersetzt. Schluss (Folgerung, nicht direkt beobachtet): keine UID steht auf den Seiten.
- Gemeinsam in beiden Wegen sind Titel, Tag, Beginn, Ende und Ort (Abgleich oben).

### Nebenwirkungen (Ansehen von SCHEDULER und MONTH)

- CampusNet ist Closed Source; kein Code, keine Doku. Beobachtung: Der Menülink „Stundenplan“ (Standardansicht volle
  Woche, `-N0`) ist auf 2026-11-08 (ohne Besuch), 2026-11-10 vor (#59) und nach (#78, #90) dem Besuch und 2026-11-16 auf
  Wochen- und Monatsseite gleich. Keine sichtbar gespeicherte Ansichtswahl. Die Monatsseite hat kein Formular; das
  Formular der Wochenseite wird nie abgeschickt.
- Bewertung: Ansehen einer Seite wie im Browser, Grundlast nach A1; falls PAUL die zuletzt gesehene Ansicht doch merkt,
  ist das ein technischer Merker nach D46 (keine Nutzerhandlung, betrifft niemand anderen). Unbelegt im Detail [V].

## Design

### Wahl: Monatsansicht (Einstieg über eine Wochenseite)

| | Wochenansicht | Monatsansicht |
|---|---|---|
| Titel, Beginn, Ende, Ort | ja (Titel nur im `title`-Attribut, Datum aus der Kopfzeile) | ja, in einem `title`-Attribut; 22/22 gleich ICS |
| Absage („Termin entfällt“) | nicht erkennbar | ja, wie im ICS |
| Requests Nov–März | ~23 | 1 Wochenseite + 5 Monatsseiten |
| Formular auf der Seite | ja (`weekform`, nie benutzt) | nein |

Entscheidung (provisorisch, D559): Monatsansicht. Die Wochenseite wird nur einmal je Lauf als Einstieg geladen, weil
nur Stundenplanseiten `MONTH`-Links tragen; ihr Inhalt wird nicht ausgewertet.

### Wann der Rückfall greift (D558)

Ein Monat des Fensters braucht den Rückfall genau dann, wenn C4 die Monatsauswahl geliefert hat, der Monat darin
angeboten ist und der ICS-Weg für ihn **keinen brauchbaren Kalender** liefert:

- C5-Antwort nicht `200` oder unbekannte Seite, kein Exportlink (`paul_page_unknown`);
- C7 nicht `200` oder nicht `text/calendar` (`paul_page_unknown`);
- Inhalt nicht von `paul_ics.read` lesbar (`ics_invalid`, `ics_timezone`). Brauchbar heißt: UTF-16LE, ein vollständig
  geschlossenes `VCALENDAR` (der Basisleser verlangt das, `events/ics.py`), genau eine gültige `CampusNetZeit`-Zone,
  gültige `VEVENT`s. Das 1-Byte-„B“, ein leerer Inhalt und ein vor `END:VCALENDAR` abgeschnittener Export fallen
  darunter. Ein gültiger Kalender ohne `VEVENT` ist brauchbar (leerer Monat), kein Rückfall.

Kein Rückfall: `paul_month_missing` (PAUL bietet den Monat nicht an), C4-Seite unbrauchbar (dann fehlt auch der
Einstiegslink), Netzfehler (`NET_ERROR`: die Verbindung, nicht der Export, ist das Problem). Dafür wird das Lesen des
ICS (`paul_ics.read`) aus `prepare_paul` in `read_paul` direkt nach C7 vorgezogen (reine Funktion, keine neue Wirkung).

### Ablauf im Lauf (D559)

1. Wie heute: C3, C4, je Monat C5/C7 und Lesen des ICS. Ergebnis je Monat: Sitzungen oder Fehlercode.
2. Menge `F` = Monate mit Rückfall nach D558. Ist `F` leer: kein C8, kein C9.
3. C8: der Menülink „Stundenplan“ der C4-Seite (`-N<eigene Sitzung>,-N000440,-A,-A,-N1,-N<Ziffern>,-N0`), unverändert.
4. C9: der `Monat`-Link der C8-Seite (Form `-A01.<mm>.<jjjj>,-A,-N<Ziffern>`), danach nur die Vor/Zurück-Links
   (`-AN`/`-AP`) der zuletzt geladenen C9-Seite, bis alle Monate aus `F` gelesen sind. Monate zwischen zwei Monaten
   aus `F` werden durchlaufen; ihr Inhalt wird verworfen (ICS hat Vorrang).
5. Jede C9-Seite wird geprüft: Vorlage `month.htm`; Kopf = erwarteter Monat und Jahr; Tage 1 bis Monatsende je genau
   einmal; jeder Eintrag `a.apmntLink` mit `title` nach `^HH:MM - HH:MM / <Ort> / <Titel>$` (Ort darf leer sein →
   kein Ort; Titel nicht leer; Ende ≥ Beginn; `<Ort>` bis zum ersten ` / `, der Rest ist der Titel). Ein Eintrag in
   anderer Form (z. B. ganztägig oder über Mitternacht) macht die Seite unbekannt. Unbekannte Seite oder fehlender
   Folgelink: dieser und alle späteren Monate aus `F` bleiben unvollständig (`paul_month_view_unknown`), die Kette
   endet; früher gelesene Monate bleiben vollständig.
6. Obergrenze je Lauf: ein C8 und höchstens `len(Fenstermonate) + 1` C9; danach kein weiterer Request, Rest
   unvollständig.
7. Jeder Link wird vor dem Senden mit Herkunft (Regel C4 bzw. C8/C9) registriert wie heute der C7-Link
   (`environment.register.remember`, `context.remember_link`); Sitzungsnummer und `-N<Ziffern>` erscheinen nie im Log
   oder in Dateien. `-N<Ziffern>` muss in C8 und allen C9 gleich sein.

Zeit: wie ICS lokale Zeit `Europe/Berlin` (`CampusNetZeit`), über dasselbe `_time`.

### Ausgabe, IDs und Teilquelle

- Gleiche `Event`-Felder wie heute: Typ `course-event`, Titel, Beginn/Ende, Ort, `Attribution.OPEN`.
- **IDs (D560, provisorisch, Empfehlung A):**
  - (A) Beide Wege bilden dieselbe inhaltliche ID: `paul:session:<jjjjmmtt>T<hhmm>:<h>`, `<h>` = die ersten 12
    Hex-Zeichen von SHA-256 über den Titel (UTF-8). Gleiche (Beginn, Titel) mehrfach in einem Monat: nach (Ende, Ort)
    sortiert, ab dem zweiten Suffix `~2`, `~3` … Wechsel ICS ↔ Monatsansicht erzeugt dann keine Löschung; ein
    abweichender Ort ist eine Änderung desselben Termins. Folgen: einmaliger Wechsel aller schon gespeicherten
    `paul:session:<UID>` (Löschschutz M stellt das einmal zurück, Bestätigung nötig); eine verschobene Sitzung oder ein
    umbenannter Kurs wird gelöscht und neu angelegt statt geändert; die Frage O4 (UID stabil?) entfällt.
  - (B) ICS behält `paul:session:<UID>`, der Rückfall bekommt eigene IDs. Folge: Jeder Wechsel ersetzt alle Sitzungen
    der betroffenen Monate; das löst je Wechsel den Löschschutz M (≥ 50 % und ≥ 3) aus, Exit 2, Bestätigung nötig; bis
    dahin stehen alte und neue Termine doppelt im Kalender.
  - Vor der Umsetzung prüft der Root, ob die Server-Ablage schon `paul:session:<UID>`-Termine hält (`timetable.json`);
    wenn nein, kostet (A) nichts.
- **Teilquelle (D561, provisorisch):** Termine aus der Monatsansicht tragen weiter `paul-ics`; der Wert bedeutet ab jetzt
  „PAUL-Sitzungen eines Monats“ (ICS-Export oder Monatsansicht). Grund: `merge` löscht einen fehlenden Termin nur, wenn
  alle seine Teilquellen das Intervall abdecken; eine neue Teilquelle `paul-month-view` ließe frühere ICS-Termine eines
  Rückfallmonats nie verschwinden, oder ihre Abdeckung müsste für `paul-ics` mitzählen (Modell, `state`-Muster,
  Löschfreigabe, Kalender-Abnahme). Alternative: neue Teilquelle mit Mitabdeckung, mehr Änderung ohne Nutzen für die
  Ausgabe. Den Weg zeigt das Log (unten).
- Bereiche unverändert `paul:sessions:<jjjj-mm>`: vollständig, wenn ICS brauchbar oder die Monatsseite gültig gelesen
  ist; sonst unvollständig mit dem Fehler des Rückfalls (falls versucht), sonst dem des ICS. Abruf-Eintrag
  `paul-ics:<jjjj-mm>` und Kennzahl `paul_sessions_<jjjj>_<mm>` wie heute.

### Log (D562, provisorisch)

Je Fenstermonat eine Zeile `info`, `step=paul_sessions`, `ids=["<jjjj-mm>"]`, `comparison` ∈ `ics`, `month_view`,
`none`; bei `month_view` und `none` zusätzlich `error=<ICS-Fehlercode>` als Grund. Bei Abbruch der Kette eine Zeile
`warning`, `error=paul_month_view_unknown`. Keine Titel, Orte, Links, Sitzungs- oder Personennummern.

### Bekannte Grenzen

- Ob die Monatsansicht an sehr vollen Tagen Termine auslässt (z. B. „mehr …“), ist unbelegt (im Material höchstens 2
  je Tag) [V]; kein Hinweis darauf in der Vorlage. Live-Check L-TT2.
- Ein Termin ohne Ort oder mit anderer `title`-Form ist im Material nicht belegt; die Regel oben ist eine Annahme.

## Vertragsänderungen (Entwurf, mit diesem Plan zu prüfen; Einarbeitung nach Freigabe)

1. **`request-policy.md` §2.4** — zwei neue Zeilen, „Nicht erlaubt“ angepasst:

   | ID | Methode | `PRGNAME` | Menü-ID | weitere Parameter |
   |---|---|---|---|---|
   | C8 | GET | `SCHEDULER` | `000440` | `ARGUMENTS` genau `-N<eigene>,-N000440,-A,-A,-N1,-N<Ziffern>,-N0`, unverändert aus dem Menülink der C4-Seite desselben Laufs; höchstens einmal je Lauf und nur, wenn ein Monat nach D558 den Rückfall braucht |
   | C9 | GET | `MONTH` | `000440` | `ARGUMENTS` unverändert aus dem `Monat`-Link der C8-Seite (`-A01.<mm>.<jjjj>,-A,-N<Ziffern>`) oder aus dem Vor-/Zurück-Link einer C9-Seite desselben Laufs (`-A<tt.mm.jjjj>,-AN` bzw. `-AP`, `-N<Ziffern>`); `-N<Ziffern>` gleich C8; höchstens Fenstermonate + 1 je Lauf |

   Nicht erlaubt (neu): `SCHEDULER` und `MONTH` außer C8/C9 (Tages-, Arbeitswochen- und andere Wochenansichten,
   `weekform`-POST), `SCHEDULERPRINT`, `COURSEPREP`; übrige Liste unverändert.
   §3.1: Zeile „C8, C9 Stundenplan (Wochen-, Monatsansicht)“ — Ansehen, Grundlast A1, ein etwa gemerkter Ansichtsstand
   wäre technischer Merker (D46), unbelegt [V] — erlaubt.
2. **`nebenwirkungen.md`**: N-61 (C8 SCHEDULER Woche) und N-62 (C9 MONTH) mit dem Befund oben.
3. **`spec.md`**: §3 PAUL („Stundenplan als ICS-Export je Monat; ist er für einen Monat unbrauchbar, die Monatsansicht“
   mit Verweis D557–D562); §4.1 Bedeutung von `paul-ics`; §4.2 Zeile PAUL-Sitzung nach D560; Fehlerkatalog
   `paul_month_view_unknown`; Logkatalog `step=paul_sessions` mit `comparison`-Werten; O4 nach D560 erledigt oder
   bleibt; Live-Checks L-TT1 (Rückfall live: Monate `month_view`, Termine wie Browser) und L-TT2 (voller Tag).
4. **`decisions.md`** (nächste freie Nummer D557):
   - D557 Rückfall auf den regulären Stundenplan, wenn der ICS-Export eines Monats unbrauchbar ist; ICS bleibt erster
     Weg — **entschieden** (Nutzer, Chat 2026-11-16, Zitat oben).
   - D558 Definition „unbrauchbar“ und Ausschlüsse — provisorisch.
   - D559 Monatsansicht mit Wochenseite als Einstieg, Kette über Links, Grenzen — provisorisch.
   - D560 IDs (A) inhaltlich für beide Wege, Alternative (B) — provisorisch; Kandidat für eine Nutzerfrage, weil sich
     der Vertrag der Termin-ID ändert.
   - D561 Teilquelle `paul-ics` für beide Wege — provisorisch.
   - D562 Log je Monat — provisorisch.

## Tests (Test zuerst)

Fixtures synthetisch nach der beobachteten Struktur (erfundene Titel, Orte, Nummern), keine echten Seiten im Repo.

1. Parser Monatsansicht (`paul_pages` oder neues Modul): Einträge mit Ort, mit leerem Ort, `Termin entfällt`, Titel mit
   ` / `; Kopf ≠ erwarteter Monat → unbekannt; fehlender oder doppelter Tag → unbekannt; `title` in fremder Form,
   Ende < Beginn, leerer Titel → unbekannt; falsche Vorlage → unbekannt; Links `-AN`/`-AP`/`Monat` erkannt, andere
   `SCHEDULER`/`MONTH`-Links ignoriert; Monat über Zeitumstellung (Oktober, März) ergibt richtige UTC-Zeiten.
2. Menülink der C4-Seite gefunden; fehlt oder hat andere Form → kein C8, Monate aus `F` unvollständig.
3. Gleichwertigkeit: Ein synthetisches ICS und eine synthetische Monatsseite mit denselben Terminen ergeben dieselben
   `Event`s (IDs nach D560, Titel, Zeiten, Orte).
4. Ablauf mit Fake-Client: alle ICS brauchbar → kein C8/C9; nur November „B“ → C8 + ein C9, Dezember aus ICS;
   November und Februar kaputt → Kette Nov–Feb, Dez/Jan aus ICS; alle kaputt → 1 + Monate Requests; Monatsseite
   unbekannt in der Mitte → frühere vollständig, Rest `paul_month_view_unknown`, keine weiteren Requests;
   `paul_month_missing` und Netzfehler → kein Rückfall; gültiges leeres ICS → kein Rückfall; abgeschnitten vor
   `END:VCALENDAR` → Rückfall; Obergrenze greift.
5. Wechsel über zwei Läufe (ICS → Monatsansicht → ICS) über `merge`: keine Löschkandidaten, nur geänderter Ort; ein im
   Rückfallmonat verschwundener Termin wird Kandidat (Teilquelle `paul-ics`).
6. Policy: C8/C9 nur mit registrierter Herkunft aus demselben Lauf und genau den Formen oben; abgelehnt: konstruierte
   `ARGUMENTS`, Tagesansicht, Arbeitswoche (`-N1` am Ende), fremde Sitzungsnummer, anderes `-N<Ziffern>`, POST,
   `SCHEDULERPRINT`, `COURSEPREP`.
7. Log: je Monat eine `paul_sessions`-Zeile mit richtigem `comparison`; Lecktest mit erfundenen Werten für Sitzung,
   `-N<Ziffern>`, Titel, Ort in jeder Position; Feldnamen im Log-Prüfer.
8. Volle Suite, `check-contracts`, `rename_to_english.py check`, `generate_locations.py --check`,
   `git diff --check main...HEAD`; Docker-Abnahme durch den Root nach Plan.

## Offene Punkte für das Review

- D560 (A) oder (B); bei (A) Root-Prüfung der Server-Ablage auf vorhandene `paul:session:<UID>`.
- D561 Teilquelle beibehalten oder neue Teilquelle.
- Einstieg: alternativ wäre eine selbst gebaute `MONTH`-URL mit `-A01.<mm>.<jjjj>` nach der Grammatik von §2.4 möglich
  (ohne C8, ohne Kette); verworfen, weil der Auftrag nur unveränderte Links erlaubt.

## Abschluss

(folgt nach Umsetzung)
