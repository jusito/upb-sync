# Plan paul-timetable-fallback — PAUL-Sitzungen aus der Monatsansicht, wenn der ICS-Export eines Monats unbrauchbar ist

Paket `paul-timetable-fallback`, Branch `feat/paul-timetable-fallback`, Basis `c2ae911` (Tag
`pkg/paul-timetable-fallback/start`). Status: **Umgesetzt; Live-Check bestanden; Codereview Runde 2 freigabefähig.**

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
5. Jede C9-Seite wird **strukturell vollständig** geprüft (Review TTF-R1). Gültig ist sie nur, wenn alles gilt:
   - Vorlage `month.htm`; `div.tbhead` = erwarteter Monat und Jahr („November 2026“).
   - Das Monatsraster enthält nur Zellen `td.tbMonthDayCell` (neben den Wochennummern `th.KW_month` und den
     Spaltenköpfen), jede mit genau einem `div.tbMonthDay`.
   - Leerer Tag `div.tbMonthDay.emptyDay`: nur `img alt="empty"`, Leerraum, Kommentare.
   - Tag mit `title="<n>"`: Die Tage 1 bis Monatsende kommen je genau einmal in aufsteigender Folge vor. Kindelemente
     genau: ein `div.tbsubhead` (ein Link, Text = `<n>`), danach null oder mehr `div.appMonth`; sonst kein Element und
     kein Text außer Leerraum und Kommentaren.
   - Jedes `div.appMonth` enthält genau einen `a.apmntLink` und sonst nur `br`, Leerraum, Kommentare. Sein `title`
     passt auf `^(HH:MM) - (HH:MM) / (<Ort>) / (<Titel>)$` (Ort darf leer sein → kein Ort; `<Ort>` bis zum ersten
     ` / `, der Rest ist der Titel; Titel nach Normalisierung nicht leer; Ende ≥ Beginn), und sein Linktext beginnt mit
     derselben Beginnzeit `HH:MM - `.
   - Seitenweit: Anzahl `div.appMonth` = Anzahl `a.apmntLink` = Anzahl erkannter Einträge; außerhalb des Rasters kein
     Element mit Klasse `appMonth` oder `apmntLink`.

   Damit macht jeder nicht erkannte Termincontainer, ein anders dargestellter Eintrag (ganztägig, über Mitternacht,
   anderer Typ) und jeder Überlauf- oder „mehr“-Hinweis im Tag (ein zusätzliches Element oder Text) die Seite
   unbekannt; nichts wird übersprungen. Unbekannte Seite oder fehlender Folgelink: dieser und alle späteren Monate aus
   `F` bleiben unvollständig (`paul_month_view_unknown`): keine Abdeckung, keine Löschkandidaten, der Bestand bleibt.
   Die Kette endet; früher gelesene Monate bleiben vollständig.
6. Obergrenze je Lauf: ein C8 und höchstens `len(Fenstermonate) + 1` C9; danach kein weiterer Request, Rest
   unvollständig.
7. Jeder Link wird vor dem Senden mit Herkunft (Regel C4 bzw. C8/C9) registriert wie heute der C7-Link
   (`environment.register.remember`, `context.remember_link`); Sitzungsnummer und `-N<Ziffern>` erscheinen nie im Log
   oder in Dateien. `-N<Ziffern>` muss in C8 und allen C9 gleich sein.

Zeit: wie ICS lokale Zeit `Europe/Berlin` (`CampusNetZeit`), über dasselbe `_time`.

### Ausgabe, IDs und Teilquelle

- Gleiche `Event`-Felder wie heute: Typ `course-event`, Titel, Beginn/Ende, Ort, `Attribution.OPEN`.
- **IDs (D560, provisorisch, Root-Annahme 2026-11-16: Option A).** Beide Wege bilden dieselbe inhaltliche ID; die
  ICS-UID wird nicht mehr verwendet.
  - **Form (Review TTF-R3):** drei Teile wie bisher, `paul:session:<k>`, mit
    `<k>` = `<jjjjmmtt>T<hhmm>-<h>[~<n>]`: lokaler Beginn (Europe/Berlin, wie im ICS und in der Monatsansicht), `<h>`
    = die ersten 16 Hex-Zeichen (64 Bit) von SHA-256 über den normalisierten Titel in UTF-8, `~<n>` mit `n` ≥ 2 nur für
    Duplikate. Muster `[0-9]{8}T[0-9]{4}-[0-9a-f]{16}(~([2-9]|[1-9][0-9]+))?`.
  - **Erzeugen und Prüfen (Review TTF-R6):** neue Funktion in `events/ids.py` (z. B. `paul_session_key(begin, title,
    n)`), die beide Wege benutzen. `check` behält den Dreiteil-Zweig `paul:session:<x>`; die neue Form ist reserviert:
    Beginnt `<x>` mit `[0-9]{8}T`, muss es das neue Muster ganz erfüllen (sonst ungültig, z. B. `~1`, Großbuchstaben im
    Hash, fehlende Minuten); jedes andere `<x>` ist eine Alt-ID nach der bisherigen Regel von `paul_session` (freier
    Text ohne `:` und Steuerzeichen). Alt-UIDs (Ziffern) beginnen nie so. Alt-IDs bleiben lesbar
    (`events.json`, `timetable.json`, `state`, Kalender) und werden nie mehr erzeugt; ein Lauf, der den Monat
    vollständig liest, ersetzt sie wie jede verschwundene ID. Nach Root-Prüfung hält die Ablage des Nutzers keine
    `paul:session:`-Termine (kein `timetable.json`); der Umstieg kostet dort nichts. Tests: Erzeugen, `check` für neue,
    alte und ungültige Formen, Rundlauf über `events.json`/`timetable.json` und `state`.
  - **Titel-Normalisierung, beide Wege gleich:** Text nach dem Entschlüsseln (ICS: entfaltet und entmaskiert über den
    Basisleser; HTML: Attributwert über den Parser, Entitäten aufgelöst), Unicode NFC, jede Folge von Leerraum (auch
    NBSP) zu einem Leerzeichen, außen getrimmt. Der gespeicherte Titel ist dieser normalisierte Text.
  - **Kollision des gekürzten Hashes:** Haben im selben Monat zwei Termine denselben Beginn, verschiedene normalisierte
    Titel und dasselbe `<h>` (also denselben Schlüssel), wird nichts überschrieben: der Monat ist unvollständig mit `paul_session_id_collision`
    (neuer Fehlercode, analog `paul_exam_id_collision`), keine Abdeckung, keine Kandidaten. Monatsübergreifend sind
    Kollisionen ausgeschlossen, weil der Beginn Teil der ID ist.
  - **Gruppen nach dem erzeugten Schlüssel (Review TTF-R5):** Gruppiert wird nach dem Schlüssel ohne Suffix
    (`<jjjjmmtt>T<hhmm>-<h>`), nicht nach dem genauen Beginn. Der ICS-Leser nimmt Sekunden an; Termine mit Beginn
    10:00:00 und 10:00:30 fallen so in dieselbe Gruppe. In einer Gruppe gilt: verschiedene normalisierte Titel →
    Kollision (oben); gleiche Titel → Duplikate.
  - **Duplikate (Review TTF-R2):** Gleiche Gruppe und gleicher normalisierter Titel mehrfach im Monat (z. B. parallele
    Gruppen eines Kurses, oder Beginn in derselben Minute mit verschiedenen Sekunden): nach (genauer Beginn, Ende, Ort;
    fehlender Ort zuerst) sortiert; der erste ohne Suffix, die weiteren `~2`, `~3` …
    Völlig gleiche Einträge (auch Ende und Ort) zählen einzeln. Grenze: Die Zuordnung zwischen ununterscheidbaren
    Geschwistern ist nicht stabil. Verhalten, das der Abgleich daraus macht (immer: Ergebnis = Stand der Quelle):
    - einer entfällt → die verbleibenden rücken auf (`~2` wird ohne Suffix, mit geändertem Ende/Ort als Änderung), die
      höchste Nummer wird Löschkandidat; genau so viele Kandidaten wie Termine entfallen;
    - einer kommt hinzu → je nach Sortierung neue höchste Nummer oder Aufrücken; nur Neuanlage und Änderungen;
    - Orts- oder Endänderung ordnet um → die Geschwister tauschen den Inhalt (Änderungen), keine Löschung.
    Termine ohne Geschwister sind davon nicht betroffen.
  - **Folgen von A:** Wechsel ICS ↔ Monatsansicht erzeugt keine Löschung; ein abweichender Ort ist eine Änderung
    desselben Termins. Eine verschobene Sitzung oder ein umbenannter Kurs wird Löschkandidat plus Neuanlage statt
    Änderung; die Kandidaten durchlaufen den Löschschutz (unten). Die Frage O4 (UID stabil?) entfällt.
  - **Löschschutz genau (Review TTF-R4, spec §5.6, D284, D212):** Erreichen die neuen Kandidaten eines Bereichs ≥ 50 %
    und ≥ 3 seines eigenen Bestands derselben Art (M; dazu H2/H3), werden sie zurückgestellt: nicht gelöscht,
    `state.deferred`, Exit 2 (wenn kein Bereich unvollständig ist), der Kalender markiert sie `STATUS:CANCELLED` mit
    erster Beschreibungszeile `CANCELED` (D312). Niemand wird gefragt: Ein späterer Lauf mit `scope: full`, der den
    Bereich vollständig liest, bestätigt die noch fälligen Kandidaten von selbst; dann werden sie entfernt, und der
    Kalender löscht sie über Tombstones (D326). Unterhalb der Schwellen (z. B. 1–2 Kandidaten) wird sofort gelöscht.
  - Verworfene Option B (UID für ICS, eigene IDs im Rückfall): Jeder Wechsel macht alle Sitzungen der betroffenen
    Monate zu Kandidaten plus Neuanlagen; ab den Schwellen von M zurückgestellt (bis dahin alt und neu doppelt, die
    alten als `CANCELLED` markiert), sonst sofort gelöscht.
- **Absage „Termin entfällt“ (Review TTF-R4):** Heute bildet der ICS-Weg eine Absage nur als Ort ab
  (`LOCATION:Termin entfällt` → `location`), ohne Status; kein Code wertet „entfällt“ aus (geprüft: keine Fundstelle
  außerhalb der Tests; `STATUS:CANCELLED` setzt nur der Kalenderdienst für zurückgestellte Löschungen). Die
  Monatsansicht liefert denselben Text an derselben Stelle (`<Ort>`); er wird genauso als `location` übernommen. Eine
  Absage ist damit eine Ortsänderung desselben Termins, kein Löschkandidat und keine Löschmarke.
- **Teilquelle (D561, provisorisch, Root-Annahme 2026-11-16):** Termine aus der Monatsansicht tragen weiter `paul-ics`; der Wert bedeutet ab jetzt
  „PAUL-Sitzungen eines Monats“ (ICS-Export oder Monatsansicht). Grund: `merge` löscht einen fehlenden Termin nur, wenn
  alle seine Teilquellen das Intervall abdecken; eine neue Teilquelle `paul-month-view` ließe frühere ICS-Termine eines
  Rückfallmonats nie verschwinden, oder ihre Abdeckung müsste für `paul-ics` mitzählen (Modell, `state`-Muster,
  Löschfreigabe, Kalender-Abnahme). Alternative: neue Teilquelle mit Mitabdeckung, mehr Änderung ohne Nutzen für die
  Ausgabe. Den Weg zeigt das Log (unten).
- Bereiche unverändert `paul:sessions:<jjjj-mm>`: vollständig, wenn ICS brauchbar oder die Monatsseite gültig gelesen
  ist; sonst unvollständig mit dem Fehler des Rückfalls (falls versucht), sonst dem des ICS. Abruf-Eintrag
  `paul-ics:<jjjj-mm>` und Kennzahl `paul_sessions_<jjjj>_<mm>` wie heute.

### Log (D562, provisorisch)

Je Fenstermonat eine Zeile `info`, `step=paul_sessions`, `ids=[<jjjjmm>]` (Ganzzahl, weil der Log-Prüfer `ids` nur
als Ganzzahlen zulässt), `comparison` ∈ `ics`, `month_view`,
`none`; bei `month_view` und `none` zusätzlich `error=<ICS-Fehlercode>` als Grund. Bei Abbruch der Kette eine Zeile
`warning`, `error=paul_month_view_unknown`. Keine Titel, Orte, Links, Sitzungs- oder Personennummern.

### Bekannte Grenzen

- Ob die Monatsansicht an sehr vollen Tagen Termine auslässt (z. B. „mehr …“), ist unbelegt (im Material höchstens 2
  je Tag) [V]. Ohne Beleg gilt die konservative Regel aus Schritt 5: Ein Überlaufhinweis ist ein zusätzliches Element
  oder Text im Tag und macht den Monat unvollständig. Was die Struktur nicht verrät, ist ein stilles Weglassen ohne
  jeden Hinweis; dafür Live-Check **L-TT2** mit Abnahmekriterium: Der Operator wählt im ersten Lauf mit Rückfall eine
  Woche mit dem vollsten Tag; die Zahl der Sitzungen je Tag dieser Woche in `timetable.json` ist gleich der Zahl der
  Termine je Tag in PAULs Wochenansicht im Browser. Ergebnis mit Datum in diesem Plan; bei Abweichung wird der Rückfall
  per Folgepaket abgeschaltet oder auf Wochenseiten umgestellt.
- Ein Termin ohne Ort oder mit anderer `title`-Form ist im Material nicht belegt; die Regel oben ist eine Annahme.

## Vertragsänderungen (Entwurf, mit diesem Plan zu prüfen; Einarbeitung nach Freigabe)

1. **`request-policy.md` §2.4** — zwei neue Zeilen, „Nicht erlaubt“ angepasst:

   | ID | Methode | `PRGNAME` | Menü-ID | weitere Parameter |
   |---|---|---|---|---|
   | C8 | GET | `SCHEDULER` | `000440` | `ARGUMENTS` genau `-N<eigene>,-N000440,-A,-A,-N1,-N<Ziffern>,-N0`, unverändert aus dem Menülink der C4-Seite desselben Laufs; höchstens einmal je Lauf und nur, wenn ein Monat nach D558 den Rückfall braucht |
   | C9 | GET | `MONTH` | `000440` | `ARGUMENTS` unverändert aus einem Link einer C8- oder C9-Seite desselben Laufs, genau `-N<eigene>,-N000440,-A01.<mm>.<jjjj>,-A,-N<Ziffern>` (Link „Monat“) oder `-N<eigene>,-N000440,-A<tt.mm.jjjj>,-AN` bzw. `-AP`,`-N<Ziffern>` (Vor/Zurück); der Sync folgt nur „Monat“ der C8-Seite und Vor/Zurück der C9-Seiten, verlangt dasselbe `-N<Ziffern>` wie in C8 und sendet höchstens Fenstermonate + 1 je Lauf |

   Nicht erlaubt (neu): `SCHEDULER` und `MONTH` außer C8/C9 (Tages-, Arbeitswochen- und andere Wochenansichten,
   `weekform`-POST), `SCHEDULERPRINT`, `COURSEPREP`; übrige Liste unverändert.
   §3.1: Zeile „C8, C9 Stundenplan (Wochen-, Monatsansicht)“ — Ansehen, Grundlast A1, ein etwa gemerkter Ansichtsstand
   wäre technischer Merker (D46), unbelegt [V] — erlaubt.
2. **`nebenwirkungen.md`**: N-61 (C8 SCHEDULER Woche) und N-62 (C9 MONTH) mit dem Befund oben.
3. **`spec.md`**: §3 PAUL („Stundenplan als ICS-Export je Monat; ist er für einen Monat unbrauchbar, die Monatsansicht“
   mit Verweis D557–D562); §4.1 Bedeutung von `paul-ics`; §4.2 Zeile PAUL-Sitzung nach D560 (Form, Normalisierung,
   Duplikate, Kollision, Alt-IDs lesbar); Fehlerkatalog `paul_month_view_unknown`, `paul_session_id_collision`; Logkatalog `step=paul_sessions` mit `comparison`-Werten; O4 nach D560 erledigt oder
   bleibt; Live-Checks L-TT1 (Rückfall live: Monate `month_view`, Termine wie Browser) und L-TT2 (voller Tag).
4. **`decisions.md`** (nächste freie Nummer D557):
   - D557 Rückfall auf den regulären Stundenplan, wenn der ICS-Export eines Monats unbrauchbar ist; ICS bleibt erster
     Weg — **entschieden** (Nutzer, Chat 2026-11-16, Zitat oben).
   - D558 Definition „unbrauchbar“ und Ausschlüsse — provisorisch.
   - D559 Monatsansicht mit Wochenseite als Einstieg, Kette über Links, Grenzen — provisorisch.
   - D560 IDs inhaltlich für beide Wege (Option A) samt Form, Normalisierung, Duplikat- und Kollisionsregel, Alt-IDs
     lesbar — provisorisch (Root-Annahme 2026-11-16; Ablage ohne `paul:session:`-Termine).
   - D561 Teilquelle `paul-ics` für beide Wege — provisorisch (Root-Annahme 2026-11-16).
   - D562 Log je Monat — provisorisch.

## Tests (Test zuerst)

Fixtures synthetisch nach der beobachteten Struktur (erfundene Titel, Orte, Nummern), keine echten Seiten im Repo.

1. Parser Monatsansicht (`paul_pages` oder neues Modul): Einträge mit Ort, mit leerem Ort, `Termin entfällt`, Titel mit
   ` / `; Kopf ≠ erwarteter Monat → unbekannt; fehlender, doppelter oder ungeordneter Tag → unbekannt; `title` in
   fremder Form, Ende < Beginn, leerer Titel, Linktext mit anderer Beginnzeit → unbekannt; falsche Vorlage → unbekannt;
   Links `-AN`/`-AP`/`Monat` erkannt, andere `SCHEDULER`/`MONTH`-Links ignoriert; Monat über Zeitumstellung (Oktober,
   März) ergibt richtige UTC-Zeiten.
2. Strukturelle Vollständigkeit (TTF-R1), je Fall → unbekannt: `div.appMonth` ohne Link; `div.appMonth` mit zwei
   Links; Link ohne `div.appMonth`; zusätzliches Element im Tag (z. B. `div class="more"` oder `a` „mehr …“); Text im
   Tag außerhalb der Container; ganztägig dargestellter Eintrag (anderes `title`); `apmntLink` außerhalb des Rasters;
   leerer Tag mit Inhalt; Rasterzelle anderer Klasse. Dazu Ende-zu-Ende: gespeicherter Bestand + solche Seite → Bereich
   unvollständig, keine `paul-ics`-Abdeckung, keine Löschkandidaten, Bestand unverändert.
3. Menülink der C4-Seite gefunden; fehlt oder hat andere Form → kein C8, Monate aus `F` unvollständig.
4. IDs (TTF-R2, TTF-R3, TTF-R5, TTF-R6): Generator und `check` für neue Form, Alt-ID `paul:session:<15 Ziffern>`,
   ungültige reservierte Formen (vier Teile, `~1`, Großbuchstaben, fehlende Minuten) werden abgelehnt; gleicher Titel
   mit Beginn 10:00:00 und 10:00:30 → eine Gruppe, `~2`, nichts überschrieben; Rundlauf über `timetable.json` und `state`; Normalisierung (NFC/NFD, NBSP,
   Mehrfach-Leerraum, ICS-Faltung und `\,`-Maskierung gegen HTML-Entitäten) ergibt in beiden Wegen dieselbe ID;
   erzwungene Hash-Kollision (Hashfunktion im Test ersetzt) → `paul_session_id_collision`, nichts überschrieben, keine
   Kandidaten; Duplikate: Vergabe `~2`/`~3`, dann je ein Lauf mit entferntem ersten, hinzugefügtem und umsortiertem
   Geschwister (Kandidatenzahl = entfallene Termine, sonst nur Änderungen).
5. Gleichwertigkeit: Ein synthetisches ICS und eine synthetische Monatsseite mit denselben Terminen ergeben dieselben
   `Event`s (IDs, Titel, Zeiten, Orte); „Termin entfällt“ in beiden Wegen als `location`, kein Status.
6. Ablauf mit Fake-Client: alle ICS brauchbar → kein C8/C9; nur November „B“ → C8 + ein C9, Dezember aus ICS;
   November und Februar kaputt → Kette Nov–Feb, Dez/Jan aus ICS; alle kaputt → 1 + Monate Requests; Monatsseite
   unbekannt in der Mitte → frühere vollständig, Rest `paul_month_view_unknown`, keine weiteren Requests;
   `paul_month_missing` und Netzfehler → kein Rückfall; gültiges leeres ICS → kein Rückfall; abgeschnitten vor
   `END:VCALENDAR` → Rückfall; Obergrenze greift.
7. Wechsel und Löschfluss (TTF-R4) über mehrere Läufe mit den vorhandenen Helfern für Löschsteuerung und Kalender:
   (a) ICS → Monatsansicht → ICS: keine Kandidaten, nur Änderungen (Ort); (b) Absage (Ort wird „Termin entfällt“):
   Änderung derselben ID, kein Kandidat, keine Marke; (c) Monatsansicht ohne 3 von 4 Terminen: M stellt zurück
   (`state.deferred`, Exit 2), der Kalender markiert die drei `STATUS:CANCELLED`/`CANCELED`; folgender vollständiger
   `scope: full`-Lauf bestätigt, entfernt sie, Tombstones im Kalender; (d) ein entfallener von vier Terminen: sofort
   gelöscht, Tombstone; (e) ein im Rückfallmonat verschwundener ICS-Termin wird Kandidat (Teilquelle `paul-ics`).
8. Policy: C8/C9 nur mit registrierter Herkunft aus demselben Lauf und genau den Formen oben; abgelehnt: konstruierte
   `ARGUMENTS`, Tagesansicht, Arbeitswoche (`-N1` am Ende), fremde Sitzungsnummer, anderes `-N<Ziffern>`, POST,
   `SCHEDULERPRINT`, `COURSEPREP`.
9. Log: je Monat eine `paul_sessions`-Zeile mit richtigem `comparison`; Lecktest mit erfundenen Werten für Sitzung,
   `-N<Ziffern>`, Titel, Ort in jeder Position; Feldnamen im Log-Prüfer.
10. Volle Suite, `check-contracts`, `rename_to_english.py check`, `generate_locations.py --check`,
   `git diff --check main...HEAD`; Docker-Abnahme durch den Root nach Plan.

## Offene Punkte für das Review

- Einstieg: alternativ wäre eine selbst gebaute `MONTH`-URL mit `-A01.<mm>.<jjjj>` nach der Grammatik von §2.4 möglich
  (ohne C8, ohne Kette); verworfen, weil der Auftrag nur unveränderte Links erlaubt.

## Review-Runden

- **Runde 1** (Codex, Plan auf `3bde003`): nicht freigabefähig. Vorher Root-Annahmen (2026-11-16): D560 Option A (die
  Ablage des Nutzers hält keine `paul:session:`-Termine, kein `timetable.json`), D561 Teilquelle `paul-ics`; beide
  provisorisch.
  - TTF-R1 [high] Vollständigkeit nur über vorhandene Links geprüft; übersehene Container, andere Darstellungen oder
    Überlaufhinweise gäben volle Abdeckung und Löschkandidaten. → Schritt 5: strukturelle Eins-zu-eins-Prüfung von
    Tagen, Containern und Einträgen; alles Unbekannte macht den Monat unvollständig (keine Abdeckung, keine Kandidaten);
    L-TT2 mit Abnahmekriterium; Tests 2.
  - TTF-R2 [medium] Duplikat-Suffix nicht stabil; Normalisierung und Hash-Kollision offen. → Grenze und Verhalten bei
    Entfallen, Hinzukommen, Umsortieren beschrieben; Normalisierung für beide Wege gleich; Kollision →
    `paul_session_id_collision` ohne Überschreiben; Tests 4.
  - TTF-R3 [medium] Vierteilige ID passt nicht zu `ids.check` (`events/ids.py` Z. 77). → ID bleibt dreiteilig
    (`paul:session:<jjjjmmtt>T<hhmm>-<h>[~n]`), Generator und `check` im Umfang, Alt-IDs lesbar, Rundlauf-Tests.
  - TTF-R4 [medium] Löschschutz falsch beschrieben („Bestätigung nötig“); Absage-Darstellung offen. → Löschschutz nach
    §5.6 genau (automatische Bestätigung durch späteren vollständigen Lauf, Schwellen, Kalendermarke, Tombstones);
    „Termin entfällt“ bleibt `location` wie heute im ICS-Weg, keine Marke; Flusstest 7.
- **Runde 2** (Codex, Plan auf `754bdde`): freigabefähig; TTF-R1 und TTF-R4 erledigt, R2/R3 weitgehend. Vor der
  Umsetzung im Plan geklärt:
  - TTF-R5 [medium] Sekunden: Gruppierung und Kollision nicht am erzeugten Schlüssel ausgerichtet. → Gruppen nach dem
    Schlüssel ohne Suffix; Sekunden-Test.
  - TTF-R6 [medium] `check` mit „neu oder Alt-Text“ lässt ungültige neue Formen als Alt-Text durch. → neue Form
    reserviert (Präfix `[0-9]{8}T` wird streng geprüft); Negativtests.
  - Danach GO des Root für die Umsetzung (2026-11-16).

## Abschluss

- **Auftrag:** Nutzer 2026-11-16 (Zitat oben, D557); Root-Auftrag und Nachtrag (Monatsansicht) 2026-11-16; GO des Root
  nach Plan-Review-Runde 2 (2026-11-16). Umgesetzt ab Plan-Commit `48aebf9` (Stand nach Runde 2).
- **Basis:** `c2ae911` (Tag `pkg/paul-timetable-fallback/start`).
- **Plan-Reviews:** Runde 1 auf `3bde003` nicht freigabefähig (TTF-R1–R4), Runde 2 auf `754bdde` freigabefähig (TTF-R5,
  TTF-R6 vor der Umsetzung im Plan geklärt). Codereview: Runde 1 (Codex `d55e6683`, `63f1bdb`) nicht freigabefähig
  (TTF-C1 high, TTF-C2 medium), behoben in `7de2831`; Runde 2 (Codex, `7de2831`) freigabefähig, keine neuen Befunde;
  Hinweis ohne Blockade: der Skip in `test_paul_month_view.py` (Text vor dem Linktext) kann entfallen. Live-Re-Check des
  Root auf `7de2831` (2026-11-16): unverändert bestanden (alle Monate month_view, 22/17/16/6/0, alle Bereiche vollständig).
- **Umsetzung (Test zuerst, je Schritt rot, dann grün):**
  - `events/ids.py`: `session_title`, `paul_session_base`, `paul_session_key`; `check` prüft die reservierte Form
    `[0-9]{8}T…` streng, Alt-IDs bleiben lesbar; `paul_session` lehnt die reservierte Form ab.
  - `output/errors.py`: `paul_month_view_unknown`, `paul_session_id_collision`.
  - `net/rules.py`: C8 (`SCHEDULER`, Herkunft C4) und C9 (`MONTH`, Herkunft C8/C9) mit genauen `ARGUMENTS`-Formen,
    erst Herkunft, dann Sitzung geprüft; `SCHEDULERPRINT` verboten.
  - `paul_pages.py`: `scheduler_menu_link`, `month_entry_link`, `month_view` mit struktureller Eins-zu-eins-Prüfung.
  - `paul_ics.py`: UID mit Steuer- oder Formatzeichen → `ics_invalid` (bisher über die ID-Bildung); `SessionRaw.uid`
    darf `None` sein (Monatsansicht).
  - `paul.py`: Lesen des ICS direkt nach C7; Rückfallkette `_read_month_view`; `MonthSessions`; `session_events`
    (Schlüssel, Gruppen, Geschwister, Kollision) für beide Wege; Logzeilen `paul_sessions` und `paul_month_view`.
  - Verträge: request-policy §2.4 C8/C9, „Nicht erlaubt“, §3.1, Status; nebenwirkungen N-61, N-62; spec §3, §4.1,
    §4.2, Fehlerkatalog (133), Nachtrag Log, O4 entfallen, O30 mit L-TT1/L-TT2, Status; decisions D557–D562.
  - Fixtures: `month.html` (synthetisch, Struktur der redigierten Live-Seite, byte-gleich mit
    `helpers.paul_mock.month_page`), `week.html`, Menülink in `export.html`; Herkunft in `herkunft.json`. Mock: Routen
    `SCHEDULER`, `MONTH`, Personennummer.
  - Tests: `test_ids.py` (+3 Gruppen), `test_paul_ics.py` (unbrauchbare Exporte, UID), `test_paul_month_view.py`
    (Parser, Einstiegslinks, 16 Strukturfälle, Fixture = Helfer), `test_paul_fallback.py` (Ablauf, Grenzen, Gleichwertigkeit,
    Wechsel, Geschwister, Sekunden, Kollision, Lecktest), `test_paul_timetable_flow.py` (Wechsel, Absage, Zurückstellung
    mit Kalendermarke, Bestätigung, Tombstones, sofortige Löschung), Policy-Fälle C8/C9.
  - Repo-Pflege: `english_contracts.toml` (zwei neue Codes), `english_words.toml` (neue Wörter), `locations.py`
    neu erzeugt.
- **Abnahme** (worktree-eigene `.venv` nach `uv sync --all-packages --offline`, alles im Vordergrund):
  - `packages/core/tests`: 3299 passed (2 Warnungen `MarkupResemblesLocatorWarning` wie zuvor).
  - `tests` + `calendar-sync` + `encode-videos` + `util`: 1327 passed, 3 failed (`test_english_contracts` 1,
    `test_locations` 2: neue Codes und Orte noch nicht eingetragen); nach `english_contracts.toml` und
    `generate_locations.py --write` beide Dateien erneut: 16 passed.
  - `services/sync/tests/sources`: 745 passed.
  - übrige `services/sync/tests`: 733 passed, 3 failed in `test_live_check.py`
    (`test_new_log_must_prove_exactly_own_run[eigen-0]`, `test_present_old_log_no_confirmation_of_new_run`,
    `test_new_service_log_file_changes_the_f_report_not`, jeweils `report_incomplete`); dieselben 3 scheitern auf `main`
    `c2ae911` mit dessen `.venv` ebenso (vorbestehend, nicht Teil dieses Pakets; Ursache nicht untersucht).
  - Ohne Befund: `rename_to_english.py check` (0), `check-contracts` (0), `generate_locations.py --check`,
    `git diff --check main...HEAD` und für den Arbeitsstand.
  - Docker-Abnahme: keine (keine Änderung an Image, Compose oder Abhängigkeiten).
  - Nach den Suiten verlangte der Pre-Commit-Hook andere erfundene Nummern (15-stellige `-N`-Werte in Fixture, Mock und
    Test durch kürzere ersetzt; nur `COURSEPREP`-Links, die nie gelesen werden). Danach alle PAUL-, ID-, Policy- und
    Vertragsdoku-Tests erneut: 645 passed; `git diff --check main...HEAD` ohne Befund.
- **Nutzerentscheidungen:** D557 (entschieden 2026-11-16). D558–D562 provisorisch (Root-Annahmen).
- **Live-Check (Root, 2026-11-16, auf `63f1bdb`):** L-TT1 bestanden: C8 1×, C9 5×; 2026-11 bis 2027-02 `ics_invalid` →
  `month_view`, 2027-03 `paul_page_unknown` → `month_view`; Sitzungen 22/17/16/6/0; alle Bereiche `paul:sessions:*`
  vollständig. L-TT2 bestanden: in der aktuellen Woche gleicht die Zahl der Sitzungen je Tag der Wochenansicht im Browser.
- **Codereview Runde 1** (Codex, auf `63f1bdb`): nicht freigabefähig.
  - TTF-C1 [high] Die Strukturprüfung sah nur `td`; ein unbekanntes `th`, zusätzliche Rasterelemente und ihr Text
    blieben ungeprüft, die Endzählung erfasste nur bekannte Klassen (nachgestellt: Eintrag in `th.unknownAppointments`
    mit geänderten Klassen → 7 statt 6 Sitzungen erkannt, ein Löschkandidat bei Monatsabdeckung; `<tr class="more">`
    angenommen). Behoben (Test zuerst): `_grid_cells` prüft die ganze Rasterhierarchie gegen eine Allow-List (Zeilen
    ohne Attribute; Kopfzeile `th#KW` und sieben Wochentage mit Text; je Woche `th.nb.KW_month` mit genau einem Link
    mit Wochennummer, dann 1–7 `td.tbMonthDayCell`); Linktexte nur als Blatt (`_leaf`); leerer Tag genau ein `img`.
    Mock und Fixture tragen jetzt Kalenderwochen wie live (`  44` …). Tests: 9 Rasterfälle, Mutationstest (ein
    Element oder Text vor bzw. hinter jedem Element des Rasters, ausgenommen der eigene Linktext eines Eintrags → jeweils
    abgelehnt), Ende-zu-Ende: Bestand bleibt, keine Abdeckung, keine Kandidaten.
  - TTF-C2 [medium] Die Monatszeile trug den Fehler nur für Rückfallmonate; bei unbrauchbarer C4-Seite oder fehlendem
    Monat stand `comparison=none` ohne Fehler. Behoben (Test zuerst): Gründe für alle Fenstermonate vor dem Rückfall
    gemerkt; ein abgebrochener Rückfall behält den ICS-Fehler als Grund.
  - Abnahme Runde 1 (volle Suite im Vordergrund, vier Teile): `packages/core/tests` 3299 passed; `tests` + übrige
    Dienste 1330 passed; `services/sync/tests/sources` 759 passed; übrige `services/sync/tests` 733 passed, 3 failed
    (dieselben vorbestehenden `test_live_check.py`-Fälle wie oben, auch auf `main`). Ohne Befund:
    `rename_to_english.py check` (0, zwei neue Wörter in `english_words.toml`), `check-contracts` (0),
    `generate_locations.py --check` (nach `--write` für `_leaf`, `_grid_cells`), `git diff --check main...HEAD`.
