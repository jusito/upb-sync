# Plan AP D: PAUL, Uni-Web und Fristen-Regeln

Status: offline umgesetzt 2026-10-28; Live-Fakten bleiben AP F · Grundlage: [spec.md](../spec.md) §3, §3.1, §4.1–§4.3, §5.1, §5.3,
[request-policy.md](../request-policy.md) §2.3–§2.5, §3.5 (N-18, N-48–N-56),
[decisions.md](../decisions.md) D16, D21, D22, D24, D44, D49–D52, [notes-from-spec.md](notes-from-spec.md)
§1 PAUL/Uni-Web, §5 (T-11–T-13), §7, §8, Recherche `.local/agents/research/paul-und-fristen.md`.
Baut auf dem Gerüst aus [AP-A.md](AP-A.md) auf (Code unter `src/panda_sync/`).

## 1. Ziel und Abgrenzung

**Ziel:** `--quelle paul` und `--quelle uni-web` liefern offline gegen Fixtures und den lokalen
Mock die Termine nach spec.md §4: PAUL-Prüfungen, PAUL-Sitzungen (`stundenplan.json` mit `ort`),
Semester- und Vorlesungszeiten, berechnete Fristen aus `config/fristen-regeln.yaml`.

**In D:** PAUL-Login A1–A4, C1, C2 (höchstens ein A3 je Lauf); C3 `EXAMREGISTRATION` für das
aktuelle und jedes angebotene spätere Semester; Stundenplan C4 → C5 → C7 je Monat vom
aktuellen bis zum Semesterende; W1-Tabelle; W2-Änderungserkennung („Regeln prüfen“, spec.md §3);
Regeldatei, NRW-Feiertage, Berechnung je Semester, Prüfungsabmeldung T−2.

**Nicht in D:** `COURSEDETAILS` (C6 bleibt gesperrt, O6); `REGEXAM`, `EXAMUNREG`, `EXAMDETAILS`
nie; Termintypen, Zeitmodell und Schreiben von `termine.json` (C, §2.2); Health H2/H3, Erstlauf-
Regel, Löschentscheidung, Zeitplan sonntags (G); Live-Login (F); `config/kurse.yaml` (G).

**Annahmen** (im Review bestätigen):
- D-1 PAUL-Prüfungen stehen in `data/<sem>/allgemein/termine.json` (spec.md §4). „Zum Kurs“
  heißt: Feld `kurs` und `zuordnung: sicher` bei eindeutigem LV-Treffer im Kurznamen (§4.2, O7);
  keine Kopie in den Kursordner. Sitzungen haben im ICS keine LV-Nummer, bleiben also `offen`.
- D-2 W2 gehört zu D, obwohl der Auftrag nur W1 nennt: spec.md §1/§3 verlangt die Warnung.
- D-3 „Bei Abweichung gilt PAUL“ (D21, §3.1): Heute liefert keine PAUL-Seite Fristen desselben
  Themas (D24, C6 gesperrt). D baut deshalb keinen Abgleich; Regeltermine sind immer
  `verbindlich: false`, PAUL-Termine `true`. Der `bezug`-Abgleich kommt mit O6.
- D-4 Kein Wochentags-Gate im Code: „sonntags“ (D22) ist der Zeitplan aus G; Handläufe gehen immer.
- D-5 Login (A-4, N-18): Antwortet A3 nicht mit 302 auf das gebundene A4-Ziel, gilt der Login als
  gescheitert → `kontext.abbrechen(login_fehlgeschlagen)`, Exit 1, kein zweiter Versuch. Fehler
  vor A3 oder nach A4 machen nur die PAUL-Bereiche unvollständig.
- D-6 Semestergrenzen für PAUL kommen aus `state.abrufe["uni-web"]` (letzter erfolgreicher
  W1-Lauf, als C-`Semestergrenze`), sonst Ersatz aus C `semester_von` (D49; WS = Okt–März, SS =
  Apr–Sep) mit Warnung (§5.3); D baut kein eigenes. Keine Änderung der Quellenreihenfolge in `cli.py`.
- D-6a Regeltermine eines Semesters berechnet **jeder** D-Lauf vollständig neu, der eine Eingabe
  liest: `uni-web` mit den Prüfungen aus dem Bestand, `paul` mit den Grenzen aus dem State. So
  ist `regeln` je Datei immer ganz gedeckt, und ein Lauf löscht nie die T−2-Fristen des anderen.
- D-7 Regelarten: die aus §3.1 plus zwei Kalenderformen, die die Seite braucht: „n-ter Wochentag
  im Monat“ (KW: zweiter Mittwoch im Januar, letzter Mittwoch im Juni) und „Wochentag der Folgewoche“ (Phase 2: Freitag der
  Folgewoche). Bezug „Beginn der zweiten LV-Phase“ = der verschobene, tatsächliche Beginn.
- D-8 Uni-Web-`<zeile>` (§4.2) = Kürzel des Zeilenlabels (`semester`, `vorlesungszeit`,
  `vorlesungsfrei-weihnachten`); die Tabelle hat keine IDs, der Index ist instabiler.
- D-9 Alle Zeilen der Prüfungsliste werden exportiert, auch mit Link „Anmelden“; ein Status wird
  nicht modelliert (kein Feld in §4.1). An- und Abmeldelinks werden weder gemerkt noch geloggt.
- D-10 Neue Laufzeitabhängigkeit `PyYAML` (gepinnt, `yaml.safe_load`). HTML mit `beautifulsoup4`
  (D50) und dem Stdlib-Backend `html.parser`; ist B noch nicht gemergt, fügt D es selbst hinzu,
  Konflikte in `pyproject.toml`/`uv.lock` löst der Rebase (D52).

## 2. Dateien und Schnittstellen

```
config/fristen-regeln.yaml          Regelmenge Stand 2026-10-27 (Notizen §7), geprueft-Datum
src/panda_sync/
  sources/paul_login.py             OIDC-Kette, Formularprüfung, Sitzungsnummer → Kontext + Register
  sources/paul_pages.py            Seitentyp und Version, EXAMREGISTRATION, Exportformular, Exportlink
  sources/paul_ics.py               UTF-16LE, VTIMEZONE-Prüfung, VEVENTs (naive Ortszeit); Lesen über C `events/ics.py`
  sources/paul.py                   PaulQuelle: Ablauf, Bereiche, Abbildung auf C-Termine
  sources/uni_web_pages.py         W1 → Semesterzeilen; W2 → Hash der Panels 4 und 5
  sources/uni_web.py                UniWebQuelle: W1, W2, Regeln berechnen, Abbildung
  deadlines/rule_file.py             YAML laden und validieren
  deadlines/holidays.py              NRW-Feiertage (Osterformel), naechster_werktag
  deadlines/calculation.py             Regeln → (Datum, Uhrzeit|None)-Paare je Semester; T−2
  output/errors.py                 + Codes aus §2.4
tests/fixtures/paul/  tests/fixtures/uniweb/   anonymisiert (D29), §2.3
tests/sources/  tests/deadlines/  tests/test_fixtures_anonymous.py
tests/helpers/paul_mock.py           eigene Routen-Datei (D51): PRGNAME und Body; Platzhalter zur Laufzeit
tests/helpers/testserver.py          unverändert; vorhandene callable Route aus AP E verwendet
```

Parser liefern einfache Rohdatensätze (`SitzungRoh`, `PruefungRoh`, `SemesterZeile`,
`RegelErgebnis`) mit `date`/naiver Ortszeit, ohne `Termin`. Nur `paul.py` und `uni_web.py`
bilden auf C ab. Semesternamen und -grenzen, ICS-Grundleser und IDs kommen aus C (§2.2).

### 2.1 Abläufe

- **Login:** A1 (feste URL aus `regeln.py`) → `redirect` → A2 → Formular lesen: Felder genau
  `ReturnUrl`, `CancelUrl`, `Username`, `Password`, `RememberLogin`, `button`,
  `__RequestVerificationToken`, sonst `paul_login_formular` vor A3 → A3 (`RememberLogin=false`)
  → 302 → A4 → 302 → C1 → `refresh` über `client.ziel(art="refresh")` → C2 `STARTPAGE_DISPATCH`
  → `window.location.href` über `ziel(art="js")` → C2 `MLSSTART`. Die Sitzungsnummer kommt aus
  `ARGUMENTS=-N(\d{15})` im `refresh`-Ziel; `#sessionId` muss gleich sein. Beim Empfang ins
  Register: Sitzungsnummer, Token, `ReturnUrl`, `code`, `session_state`; Cookies regelt der Client.
- **Prüfungen:** C3 ohne Semester → Liste, `select#semester` (Text `WS 2026/27` → `WS2026-27`,
  `selected`). Für das aktuelle Semester (falls nicht gewählt) und jedes spätere ein C3 mit
  `-N<Semester-ID>`. `tbsubhead level02` = LV-Nummer und Titel, `level03` = Art, `tbdata` =
  Bezeichnung (`td[2]`, Leerraum normalisiert) und Datum (`td[3]`). Nur Text, keine Links.
  Vollständig ist eine Liste nur mit ≥ 1 erkannter `tbdata`-Zeile. Null Zeilen oder eine
  unbekannte Zeilenstruktur trotz bekanntem Template → `paul_pruefungen_unbekannt`, Bereich
  unvollständig, Bestand bleibt. Ein Leerzustand gilt erst, wenn sein Hinweistext belegt und im
  Parser als Konstante mit Beleg eingetragen ist (O-D3).
- **Datum (`td[3]`):** `Di, 9. Feb. 2027 00:01-23:59` → Zeitpunkt 00:01–23:59 wie angegeben
  (O11); ohne Uhrzeit → `datum`; `k.Terminbuchung` oder unbekanntes Monatskürzel → `unbekannt`
  mit `rohtext`, Warnung `paul_datum_unbekannt`. `rohtext` wird immer gesetzt.
- **Stundenplan:** C4 einmal → Formular prüfen (`month`-Optionen `Y<jjjj>M<mm>`) → je Zielmonat
  C5 → `a.img_arrowRight[href*="filetransfer.exe"]` → `merke_link(Herkunft(regel="C5"))`, Link
  ins Register → C7 (`inhalt(max_bytes=2 MiB)`, `text/calendar`). `Content-Disposition` wird
  nie gelesen. Zielmonat nicht angeboten → Monat unvollständig (`paul_monat_fehlt`).
- **ICS:** UTF-16LE ohne BOM (BOM toleriert) dekodieren, dann C `events/ics.py`. Gültig nur
  mit `BEGIN/END:VCALENDAR` und `VTIMEZONE` `CampusNetZeit` genau nach Europe/Berlin (STANDARD
  `-1SU` Okt. 03:00 +0200→+0100, DAYLIGHT `-1SU` März 02:00 +0100→+0200), sonst `ics_zeitzone`
  bzw. `ics_ungueltig` (H1). `DTSTART`/`DTEND` nur mit `TZID=CampusNetZeit`, andere Formen
  → `ics_ungueltig`. Kalender ohne VEVENT = legitimer Nullbestand.
- **Seitentyp (H1):** Jede PAUL-Seite muss ihren Template-Kommentar tragen (`filename:
  exam_registration.htm`, `scheduler_export.htm`, `download_printed_files.htm`), sonst
  `paul_seite_unbekannt`. `version:` ≠ `14.10.008` → Warnung `paul_version`, kein Abbruch.
- **W1:** `table.contenttable`, Kopfzeile mit `strong` (`Wintersemester 2026/27`, `Vorschau
  Sommersemester 2027`), Zeilen `Label | dd.mm.yyyy – dd.mm.yyyy` (`–` oder `-`). Ohne Tabelle,
  ohne Semesterzeile oder mit unlesbarem Datum → `uniweb_tabelle_unbekannt` (H1). Unbekanntes
  Label → `typ: sonstiges`, Warnung. Grenzen der Semester → `state.abrufe["uni-web"]`.
- **W2:** Panels über den Text von `button.accordion-button` finden („An- und Abmeldephasen für
  Module und Lehrveranstaltungen“, „… für Prüfungen“), Text normalisieren, SHA-256.
  `state.abrufe["uni-web-fristen"] = {sha256, geaendert}`; `geaendert` = erster Lauf mit neuem
  Hash. Warnung `regeln_pruefen`, solange `geaendert` > `geprueft` der Regeldatei. Button fehlt
  → Bereich `uni-web:fristen` unvollständig.
- **Zwei Phasen je Adapter (wie C §2.2, C-10):** `bereite_paul_vor(umgebung, roh, *, jetzt) →
  PaulPlan` bzw. `bereite_uni_web_vor(…) → UniWebPlan` lesen alle Bestände über C `speicher.lese`
  und bilden Termine, Abdeckung, Bereiche, Kennzahlen und State-Abrufe je Datei; sie schreiben
  nichts. `schreibe_paul(umgebung, plan, state, *, vollstaendig, loeschen=∅)` bzw.
  `schreibe_uni_web(…)` schreiben: nur Teilquellen in `loeschen` gehen in `abdeckung` ein,
  State-Abrufe nur für `vollstaendig`, gesperrte Dateien bleiben unberührt. Bis G übergibt
  `synchronisiere` `vollstaendig = plan.vollstaendig`, `loeschen = ∅`: Gelieferte Termine werden
  ergänzt und aktualisiert, nichts wird entfernt. Kennzahlen (`paul_sitzungen_<jjjj>_<mm>`,
  `paul_pruefungen_<sem>`, `uniweb_zeilen`) gehen als `kennzahl`/`wert` ins Log; H1–H4 und
  Erstlauf prüft G zwischen beiden Schritten.

### 2.2 Schnittstelle zu C (schmal; nach [AP-C.md](AP-C.md) §2.1, Entwurf vom selben Tag)

D nutzt aus `panda_sync.events` nur dies, und nur in `paul.py`, `uni_web.py`, `paul_ics.py`:

| C-Modul | D nutzt | wofür |
|---|---|---|
| `modell` | `Termin`, `Zeitpunkt`, `Datum`, `Unbekannt`, `Quelle`, `Teilquelle`, `Typ`, `Zuordnung`, `Vorbehalt` | Termine bauen; Invarianten (`verbindlich=False` genau bei `regeln`) prüft C |
| `zeit` | `aus_ortszeit(naiv, rohtext)`, `ganztags(start, ende_inkl)`, `unbekannt(rohtext)` | CampusNetZeit, PAUL-Datum, Regeln; Zeitumstellung nach §4.3 |
| `ids` | `paul_sitzung`, `paul_pruefung_vorlaeufig`, `uni_web`, `regel(semester, regel_id, pruefung="<LV>:<Bezeichnung>")` | IDs nach §4.2 (Freitext ohne `:`) |
| `ics` | Entfalten, Escapes, Komponenten, `IcsUngueltig` | Grundlage von `paul_ics.py` |
| `semester` | `Semestergrenze`, `semester_von`, Namen `WS2026-27`/`SS2027` | Zuordnung, Ersatzgrenzen |
| `abdeckung` | `Intervall`, `GANZ`, `monatsintervalle(monate)` | was ein Lauf vollständig gelesen hat |
| `zusammenfuehrung` | `fuehre_zusammen(bestand, neu, abdeckung, abgeloest=∅)` | nur Gedecktes und Freigegebenes ersetzen; D übergibt `abgeloest = ∅` (erst die Umschlüsselung nach O5 braucht es) |
| `speicher` (C-9) | `lese(ablage, schluessel, pfad) → Bestand(zustand, termine)`, `schreibe(ablage, register, schluessel, pfad, termine)` | maßgeblich ist `state/termine/<schlüssel>.json`, `data/` wird daraus neu geschrieben; `gesperrt` → Datei unberührt, Bereich unvollständig |

Schlüssel und Dateien: `allgemein-<sem>` → `data/<sem>/allgemein/termine.json` (PAUL-Prüfungen,
Uni-Web, Regeln; gemeinsam mit C's PANDA-Terminen ohne Kurs), `stundenplan-<sem>` →
`data/<sem>/allgemein/stundenplan.json`. Teilquellen und Abdeckung je Datei (nur bei Freigabe in
`loeschen`): `paul-ics` → `monatsintervalle` der vollständigen Monate (`stundenplan-<sem>`); `paul-pruefungen` → `GANZ` je vollständig gelesener Semesterliste;
`uni-web` → `GANZ` je Semester der Tabelle; `regeln` → `GANZ` je Semester, dessen Regeln alle berechnet sind (D-6a; sonst nicht in der Abdeckung).
`herkunft` ist immer genau die eigene Teilquelle. `vorbehalt` ist eine Menge (C-6). Die
Weihnachtszeile bekommt `Typ.VORLESUNGSFREI` (D49, ergänzt C).
D nutzt C's gemergten Code (D52: Welle 2 nach C und E, parallel zu B); weicht er von AP-C §2.1
ab, ändert D nur die Abbildung.

Von B nutzt D nur `kurs.json` (`id`, `shortname`) unter `data/<sem>/`, um LV-Nummern eindeutig
zuzuordnen; fehlt es, bleibt `zuordnung: offen`.

### 2.3 Regeldatei (Ausschnitt) und Fixtures

```yaml
version: 1
geprueft: 2026-10-27                     # Fristen-Seite zuletzt gegen die Regeln geprüft
regeln:
  - id: lv-phase-1
    thema: lv-anmeldung                  # lv-anmeldung | lv-abmeldung | pruefung-anmeldung | pruefung-abmeldung
    geltungsbereich: allgemein           # allgemein | fakultaet-kw | lehreinheiten
    typ: anmeldung
    titel: "LV-An- und -Abmeldung, Phase 1"
    beginn: {tag_monat: {WS: "15.08.", SS: "15.02."}, werktag: naechster}
    ende:   {tag_monat: {WS: "15.09.", SS: "15.03."}}
    uhrzeiten:                           # ohne passenden Eintrag: datum
      WS: {beginn: "08:00", ende: "23:59", beleg: "fristen-und-termine Panel 4, 2026-10-27"}
      SS: {beginn: "08:00", ende: "23:59", beleg: "fristen-und-termine Panel 4, 2026-10-27"}
  - id: pruefung-phase-1
    beginn: {bezug: lv-phase-2.beginn, tage: 21}
    ende:   {bezug: pruefung-phase-1.beginn, tage: 35}
    uhrzeiten:
      WS2026-27: {beginn: "00:01", ende: "23:59", beleg: "Panel 5, Beispiel WiSe 26/27, 2026-10-27"}
  - id: pruefung-abmeldung               # je PAUL-Prüfung mit Datum T: datum T−2
    beginn: {bezug: pruefungstermin, tage: -2}
    vorbehalt: stichtag-unklar
```

Bezüge: `semester.beginn|ende`, `vorlesungszeit.beginn`, `<regel>.beginn|ende` (auch
`@folgesemester`), `pruefungstermin`; dazu `nter_wochentag` (`n: -1` = letzter) und
`wochentag_folgewoche` (D-7). Die KW-Sommerfrist endet am letzten Mittwoch im Juni.
Unbekannte Schlüssel, doppelte IDs, Zyklen → `regeln_ungueltig`, Bereich `regeln`
unvollständig. Fehlt einer Regel ein Pflichtbezug (z. B. `vorlesungszeit.beginn` ohne Uni-Web),
wird das Semester nicht teilweise geschrieben: Warnung `regel_bezug_fehlt`, Bereich
`regeln:<sem>` unvollständig, `regeln` fehlt für diese Datei in der Abdeckung, der Bestand
bleibt ganz. Kein Pflichtbezug ist das Prüfungsdatum: ohne Datum gibt es keine T−2-Frist (§3.1).

**Uhrzeiten je Semester und Phase (Review N8):** `uhrzeiten` hat Schlüssel `WS`, `SS` oder ein
konkretes Semester (`WS2026-27`, gewinnt), je mit `beginn`, `ende` und `beleg` (Quelle und
Datum). Ohne passenden Eintrag wird `datum` ohne Uhrzeit ausgegeben. Belege zum Start: LV-Phasen
WS und SS 08:00/23:59 (Fristen-Seite Panel 4, beobachtet 2026-10-27); Prüfungsanmeldung nur
`WS2026-27` (Beispiele Panel 5: 00:01/23:59, KW 08:00/23:59). Für SS 2027 gibt es keinen Beleg,
also `datum`. Beginn und Ende eines Eintrags tragen beide eine Uhrzeit, sonst ungültig.

**Fixtures** (D29), aus `/workspace/panda/.local/agents/har-redacted/paul_cal_export.har`
(Einträge 1, 3, 58, 67, 83) und `/workspace/panda/.local/agents/har-redacted/pruefungsanmeldungen.har`
(Eintrag 3) mit einem ignorierten Skript `.local/agents/scratch/paul_fixtures.py`, das nur
Seitenteile übernimmt und alles Persönliche ersetzt: Klarname, Nachrichten (`MLSSTART` ist
synthetisch), LV-Titel, LV-Nummern (`L.999.0000n`), Räume (`A 1 101`), UIDs (`999…`, 15 Ziffern),
Semester-IDs gekürzt (`15178`, wie AP A). Platzhalter `{{SESSIONNO}}`, `{{FILETRANSFER}}`,
`{{TOKEN}}`, `{{CODE}}` füllt `paul_mock.py` zur Laufzeit mit `secrets`-Werten. Die ICS-Fixtures
werden als UTF-16LE geschrieben. Das A2-Formular fehlt im HAR; das Fixture trägt den Kommentar `<!-- rekonstruiert, nicht beobachtet -->` und folgt der
Recherche (O-D1). Uni-Web: je URL höchstens ein anonymer GET ohne Cookies nach
`.local/agents/samples/uniweb/`; Fixtures nur aus `table.contenttable` bzw. dem Accordion,
ohne Navigation, Kontaktboxen und E-Mail-Adressen. Varianten werden von Hand abgeleitet.

### 2.4 Neue Fehlercodes

`paul_login_formular`, `paul_login_kette`, `paul_seite_unbekannt`, `paul_version`,
`paul_monat_fehlt`, `paul_datum_unbekannt`, `paul_pruefungen_unbekannt`, `paul_pruefung_id_kollision`, `ics_ungueltig`,
`ics_zeitzone`, `uniweb_tabelle_unbekannt`, `fristen_seite_unbekannt`, `regeln_pruefen`,
`regeln_ungueltig`, `regeln_fehlen`, `regel_bezug_fehlt`, `semestergrenzen_ersatz`.

## 3. Schritte (Test zuerst; je Schritt ein Conventional Commit im Worktree)

Vorher (D52): C und E sind auf `main` gemergt; Branch auf aktuellem `main`; `git config core.hooksPath`
→ `.githooks`; `uv run pytest -q` grün. Die Schritte laufen in dieser Reihenfolge, keiner vorgezogen.

| # | Schritt (zuerst Test rot, dann Code) | Prüfung → erwartet |
|---|---|---|
| 1 | Fixtures erzeugen (§2.3); `test_fixtures_anonym.py`: jede Ziffernfolge ≥ 12 ist `0{14}1` oder `999\d{12}`; kein `filetransfer.exe?` außer `{{FILETRANSFER}}`; keine `mailto:`; keine `-N` mit 15 Ziffern außer der anonymen; Template-Kommentare vorhanden; das A2-Fixture trägt die Markierung „rekonstruiert“ | `uv run pytest tests/test_fixtures_anonymous.py -q` → grün; `grep -rniFf .local/agents/commit-denylist.txt tests/fixtures/` → leer; `git add tests/fixtures && .githooks/pre-commit` → Exit 0 |
| 2 | `deadlines/holidays.py`: Feiertage 2024, 2026, 2027 als Liste; `naechster_werktag` für Sa, So, Ostermontag | `uv run pytest tests/deadlines/test_holidays.py -q` → grün; 2026-08-15 → 2026-08-17, 2024-04-01 → 2024-04-02 |
| 3 | `deadlines/rule_file.py` und `config/fristen-regeln.yaml`; `uv add pyyaml==<aktuell, Wheel cp314>` | `uv run pytest tests/deadlines/test_rule_file.py -q` → grün: echte Datei lädt, jeder `uhrzeiten`-Eintrag hat `beleg`; unbekannter Schlüssel, nur eine Uhrzeit, fehlender Beleg, doppelte ID, Zyklus → `regeln_ungueltig` |
| 4 | `deadlines/calculation.py` (T-13) | `uv run pytest tests/deadlines/test_calculation.py -q` → grün mit den Werten aus §4 „Regeln“ |
| 5 | `uni_web_seiten.py` mit `beautifulsoup4` (`uv add`, falls B noch fehlt); Namen aus `Wintersemester 2026/27`, `Vorschau Sommersemester 2027`, `WS 2026/27` über C `semester` | `uv run pytest tests/sources/test_uni_web_pages.py -q` → WS 2026/27 und SS 2027 mit je 3 bzw. 2 Zeilen; `–` und `-`; kaputtes Datum, fehlende Tabelle → Fehler; W2-Hash ändert sich nur mit Panel 4/5 |
| 6 | `sources/paul_ics.py` auf C `events/ics.py` | `uv run pytest tests/sources/test_paul_ics.py -q` → 12 Sitzungen mit `LOCATION`; gefaltete Zeile, Escapes, BOM; leerer Kalender = 0; fremde `VTIMEZONE`, `TZID` ≠ CampusNetZeit, fehlendes `END:VCALENDAR` → Fehler |
| 7 | `sources/paul_pages.py` (`beautifulsoup4`, Namen über C `semester`) | `uv run pytest tests/sources/test_paul_pages.py -q` → 8 Prüfungen unter 6 LVs, 4 mit `k.Terminbuchung`; Semesteroptionen mit `selected`; Exportformular, Exportlink; in keinem Ergebnis ein `REGEXAM`-, `EXAMUNREG`- oder `EXAMDETAILS`-Link; doppelte Bezeichnung je LV → `paul_pruefung_id_kollision`; Tabelle ohne `tbdata` und bekanntes Template mit fremder Zeilenstruktur → `paul_pruefungen_unbekannt` |
| 8 | `sources/paul_login.py` und `tests/helpers/paul_mock.py` (D51). Dispatch über den Erweiterungspunkt in `testserver.py`: `route_funktion(fn)`, `fn(Aufzeichnung) → Route | None`, vor den festen Routen gefragt. Wie AP-E §2 („Route als Funktion der Anfrage“); E merged nach D52 zuerst und baut ihn, D nutzt ihn und ergänzt höchstens, was fehlt. Unterklasse allein reicht nicht, weil `_bearbeite` die Routen im inneren Handler sucht | `uv run pytest tests/sources/test_paul_login.py -q` → Requestfolge genau A1, A2, A3, A4, C1, C2, C2; Fälle aus §4 „Login“ |
| 9 | `paul.py`, `uni_web.py`: `bereite_*_vor`/`schreibe_*`, Abbildung auf C, Teilquellen, Bereiche, T−2, LV-Zuordnung, State | `uv run pytest tests/sources/test_paul_source.py tests/sources/test_uni_web_source.py -q` → grün; `bereite_*_vor` schreibt nichts (Verzeichnis-Hash gleich); State-Kopie und `data/` byte-gleich |
| 10 | Ende-zu-Ende über die CLI im Unterprozess gegen den Mock, mit Secret-Scan (Hilfen aus AP A Schritt 9) | `uv run pytest tests/sources/test_end_to_end_d.py -q` → `--quelle uni-web` Exit 0; `--quelle paul` Exit 0; Fälle aus §4 „S3“ und „Bereiche“ |
| 11 | Gesamtsuite, Architektur, Doku | `uv run pytest -q` → grün ohne Netz; `tests/test_architecture.py` unverändert grün; README-Abschnitt Regeldatei; Notizen §1 PAUL/Uni-Web und §7 auf diesen Plan verwiesen |

## 4. Abbildung Spec und Policy → Tests

Δ0 wie in AP A: Testserver und Transportzähler unverändert. „Nie gesendet“ heißt hier stärker:
Der Adapter versucht es nicht (keine Logzeile mit `policy_verboten`).

| Garantie / Regel | Testfall (D) | Erwartung |
|---|---|---|
| S1, Policy §2.3–§2.5 | ganzer PAUL- und Uni-Web-Lauf gegen den Mock | jede Aufzeichnung trägt eine Regel aus A1–A4, C1–C5, C7, W1, W2; Reihenfolge wie §2.1 |
| §2.4 Verbote, N-51 | Fixtures enthalten Links auf `REGEXAM`, `EXAMUNREG`, `EXAMDETAILS`, `COURSEDETAILS`, `LOGOUT`, `MONTH`, `SCHEDULER`, `ACTION` | kein Request dorthin, keine Ablehnung im Log, kein gemerkter Link |
| C6, O6 | Lauf mit Prüfungsliste | kein `COURSEDETAILS`; LV-Fristen nur aus Regeln |
| C7 Herkunft | C7 mit Link aus einem anderen Lauf bzw. ohne C5 | `herkunft_fehlt`, Δ0 |
| N-18, D-5 (T-26) | A3 → 200 mit Formular; A3-Timeout; danach W1 | ein A3, kein zweiter; `login_fehlgeschlagen`, Exit 1; W1 `lauf_abgebrochen` |
| Login-Kette | A2 mit Zusatzfeld; A1 Netzfehler; C1 ohne `refresh`; `#sessionId` ≠ `refresh` | kein A3, `paul_login_formular`; PAUL unvollständig ohne Abbruch; `paul_login_kette` |
| §3 frischer Login | A3-Body | `RememberLogin=false` genau einmal; kein Cookie in `state/`, `logs/`, `data/` |
| S3, spec.md §2.3, §7.1 (T-05) | Sitzungsnummer, `cnsc`, Token, `code`, `session_state`, Exportlink, `Content-Disposition` mit Sitzungsnummer, synthetisch | kein Treffer (roh, URL, Base64, Hex, HTML) in Logs, State, Ablage, Dateinamen, stdout/stderr; Termine ohne `url` |
| §4.2 IDs (T-12) | Prüfungs- und ICS-Fixture | `paul:sitzung:<UID>`; `paul:pruefung:<LV>:<Bezeichnung>` + `id-vorlaeufig`; `uni-web:WS2026-27:vorlesungszeit`; `regeln:WS2026-27:pruefung-abmeldung:<prüfungs-id>` |
| §4.2 Zuordnung, O7 | `kurs.json` mit eindeutigem, doppeltem und fehlendem LV-Treffer; gleicher Titel | `kurs` + `sicher` nur beim eindeutigen; sonst `offen`; nie über Titel |
| §4.3 (T-11) | ICS mit 25.10.2026 02:30 und 28.03.2027 02:30; `00:01-23:59`; `k.Terminbuchung`; fremde Zeitzone | `mehrdeutig: true` bzw. `unbekannt` (über C); Zeitpunkt wie angegeben; `unbekannt` + `rohtext`; `ics_zeitzone`, Monat unvollständig |
| E4 Stundenplan | ICS Oktober 2026 | `stundenplan.json` mit 12 Sitzungen, `ort` = `LOCATION`, `typ: veranstaltung`, `zuordnung: offen` |
| §5.3 Monate | Lauf am 2026-10-27, Grenzen aus State bzw. ohne State; `loeschen = {paul-ics}` | C5 für `Y2026M10` … `Y2027M03`; ohne State Warnung `semestergrenzen_ersatz`, gleiche Monate; September-Bestand bleibt (nicht gedeckt) |
| §5.3 Prüfungen | Optionen SS 2027 (später), WS 2026/27 (gewählt), SS 2026 (früher) | C3 ohne und mit `-N<SS-2027-ID>`; kein C3 für SS 2026; SS-2026-Bestand bleibt |
| §5.1 Bereiche (H1) | ein Monat liefert Login-Seite, einer leeres ICS; Prüfungsseite ohne Template-Kommentar | nur dieser Monat unvollständig, Exit 1, andere Monate geschrieben; leerer Monat vollständig mit 0; Prüfungsbestand unverändert |
| §5.1, §7.2 Nullbestand, O-D3 | Bestand mit 3 Prüfungen; dann Liste mit 0 Zeilen; dann bekanntes Template mit unbekannter Zeilenstruktur; jeweils mit `loeschen` = alle | beide Male `paul_pruefungen_unbekannt`, Exit 1, alle 3 Prüfungen und ihre T−2-Fristen bleiben |
| §3.1 Regeln (T-13) | Regeldatei, W1-Fixture, Prüfung am 09.02.2027 | WS 26/27: LV-Phase 1 2026-08-17T08:00+02:00–2026-09-15T23:59+02:00 (Samstag verschoben); Phase 2 2026-10-01T08:00+02:00–2026-10-31T23:59+01:00; LV-Abmeldung `datum` 2026-12-31, KW 2027-03-31; Prüfungsanmeldung 2026-10-22T00:01+02:00–2026-11-26T23:59+01:00, KW bis 2027-01-13T23:59+01:00; Phase 2 2027-03-01T00:01+01:00–2027-03-12T23:59+01:00; Abmeldung `datum` 2027-02-07, `stichtag-unklar` |
| §3.1 Feiertag, Folgesemester | SS 2024 synthetisch; SS 2027 | LV-Phase 2 SS 2024 ab 2024-04-02T08:00+02:00 (Ostermontag); SS-2027-Phase 2 `datum` 2027-08-30 (15.08.2027 Sonntag → 16.08. + 14 Tage) bis 2027-09-10 |
| N8, Uhrzeit mit Beleg | SS 2027 mit der Start-Regeldatei | LV-Phase 1 2027-02-15T08:00+01:00–2027-03-15T23:59+01:00 (Beleg SS); Prüfungsanmeldung `datum` 2027-04-22–2027-05-27, KW `datum` bis 2027-06-30 (kein Beleg für SS 2027) |
| §3.1 KW-Sommerfrist | SS 2026, 2027, 2028, 2029 | letzter Mittwoch im Juni: 24., 30., 28., 27.; stets unverbindlich, ohne ergänzte Uhrzeit |
| H1 Zeitzonenübergänge | CampusNetZeit mit zusätzlichem STANDARD-/DAYLIGHT-RDATE, EXDATE oder EXRULE | `ics_zeitzone`, nur dieser Monat unvollständig; Bestand bleibt, gültige Monate laufen weiter |
| H1 Quell-IDs | U+200B in Prüfungsbezeichnung bzw. ICS-UID; andere Liste/anderer Monat gültig | enger Bereichsfehler `paul_pruefungen_unbekannt` bzw. `ics_ungueltig`; keine Abruf-/Löschfreigabe für den betroffenen Bereich, alte Daten und T−2 bleiben |
| N8, §3.1 | Regeln ohne Uhrzeit; Prüfung mit `k.Terminbuchung` | `datum` ohne Uhrzeit; keine T−2-Frist |
| Garantie 5, fehlender Bezug | Bestand mit `regeln:<sem>:…`-Terminen; dann Regel mit `vorlesungszeit.beginn`, Lauf ohne Uni-Web-Grenzen, `loeschen` = alle | `regel_bezug_fehlt`, `regeln:<sem>` unvollständig, Exit 1; alle Regeltermine des Semesters bleiben unverändert |
| §3.1 Semester | W1 mit Vorschau SS 2027 bzw. ohne | Regeln für WS 26/27 und SS 2027 bzw. nur WS 26/27 |
| D-6a, Garantie 5 | PAUL-Lauf, danach Uni-Web-Lauf, beide mit `loeschen` = alle; dann entfällt eine Prüfung | T−2-Frist bleibt nach dem Uni-Web-Lauf; nach dem nächsten PAUL-Lauf ist sie weg, die Semesterregeln bleiben |
| C-10 Freigabe | Monat mit 12 Sitzungen im Bestand, neuer Export mit 10; einmal `loeschen = ∅` (wie bis G), einmal `{paul-ics}`; dasselbe für Prüfungen und Regeln | ohne Freigabe 12 bleiben (10 aktualisiert), mit Freigabe genau 10; Erstlauf entfernt nichts |
| C-9 Bestand | `stundenplan-<sem>` in `state/termine/` gültig, `data/…/stundenplan.json` lokal geändert bzw. gelöscht; State-Kopie mit ungültigem Datensatz | `data/` aus der State-Kopie neu geschrieben (Garantie 4); ungültig → `termine_bestand_ungueltig`, beide Dateien unverändert, Bereich unvollständig |
| D21, D-3 | alle Regeltermine; alle PAUL-Termine | `verbindlich: false`, `quelle: regeln`, `geltungsbereich` gesetzt; PAUL `true` |
| §3 Uni-Web, W2 | Panel 5 geändert, `geprueft` älter; Panel 1 geändert; Button fehlt | Warnung `regeln_pruefen` in jedem Lauf bis `geprueft` neuer ist; keine Warnung; `uni-web:fristen` unvollständig |
| §6 `--dry-run` | ganzer Lauf | `data/` und `state/` unverändert, geplante Operationen geloggt |
| D22, D-4 | Lauf an einem Mittwoch | läuft wie sonntags |

## 5. Risiken

| Risiko | Gegenmaßnahme |
|---|---|
| C's gemergter Code weicht von AP-C §2.1 ab | Abbildung nur in `paul.py`/`uni_web.py`, `paul_ics.py`; Abgleich vor Schritt 1 |
| B und D fügen `beautifulsoup4` parallel hinzu | gleiche Version wie B; Konflikt in `pyproject.toml`/`uv.lock` per Rebase (D50, D52) |
| Echtes A2-Formular weicht vom synthetischen ab (O-D1) | Feldprüfung bricht vor A3 ab, kein Fehlversuch; Live-Check in F |
| Fehlversuch sperrt das IMT-Konto (N-18) | `HoechstensEinmal` aus A; `retries=0`; Abbruch nach Fehlschlag; Test T-26 |
| PAUL-Update ändert Templates | Template-Kommentar als Seitentyp (H1), Versionswarnung; Fixtures je Seite |
| Sitzung läuft mitten im Lauf ab | Seite als Login erkannt → Bereich unvollständig; kein neuer Login |
| Mehrere C5 ohne erneutes C4 scheitern (O-D2) | Monat unvollständig, Bestand bleibt; Live-Check in F |
| Fixtures tragen Namen oder Sitzungsdaten | Skript ersetzt, `test_fixtures_anonym.py`, Denylist, Pre-Commit-Hook; Werte zur Laufzeit |
| Pre-Commit-Hook meldet Testdaten (`-N` + 15 Ziffern) | Platzhalter, gekürzte Semester-IDs, `-N…` zur Laufzeit gebildet |
| Regel falsch gelesen (Bezug, Verschiebung) | Abgleich mit den Beispielen der Seite (T-13), `verbindlich: false`, `geprueft`-Warnung |
| `zoneinfo` findet `Europe/Berlin` im Image nicht | regelt C (C-7, AP-C Schritt 11); D verlässt sich darauf |
| W2-Hash schlägt bei Kosmetik an | nur Panels 4/5, Text normalisiert (Leerraum, `&shy;`); Warnung, kein Fehler |

## 6. Offene Faktenfragen

| Nr. | Frage | bis zur Klärung | Klärung |
|---|---|---|---|
| O-D1 | Markup des A2-Formulars (`paul-dsf`, nicht im HAR) | synthetisches Fixture, Feldprüfung | öffentliche Login-Seite speichern bzw. Live-Check F |
| O-D2 | Gehen mehrere C5 hintereinander ohne C4; ist der Link nur kurz gültig? | C4 einmal, C5 je Monat, C7 sofort | Live-Check F |
| O-D3 | Wie zeigt `EXAMREGISTRATION` eine leere Liste (Hinweistext)? | 0 Zeilen = unvollständig, Bestand bleibt; ein leeres späteres Semester gibt Exit 1 | Live-Check bzw. gespeicherte Seite eines Semesters ohne Prüfungen |
| O-D4 | Monatskürzel außer `Feb.` und andere Zeitformen in `td[3]` | bekannte Kürzel, sonst `unbekannt` | weitere Seiten aus F |
| O-D5 | Stehen Prüfungen auch im ICS (z. B. Februar 2027)? | erscheinen dort als Sitzung | Export Februar in F |
| O-D6 | Zählt eine Zeile mit „Anmelden“ als eigene Prüfung? | exportiert (D-9) | Nutzer |
| — | O4, O5, O6, O7, O11 (spec.md §9) | wie dort | wie dort |

## 7. Definition of Done

- `uv run pytest -q` ist grün, ohne Netz; jeder Fall aus §4 hat einen Test.
- Im Ende-zu-Ende-Test ist die Requestliste genau die erwartete; kein Request auf einen
  verbotenen `PRGNAME`; höchstens ein A3.
- Fixtures bestehen `test_fixtures_anonym.py`, Denylist-Grep und Pre-Commit-Hook ohne `--no-verify`.
- `config/fristen-regeln.yaml` ergibt für WS 26/27 die Beispieldaten (Notizen §7).
- Commits nach Conventional Commits (`feat(paul):`, `feat(uni-web):`, `feat(fristen):`, `test:`,
  `docs:`) mit Attributionszeile; `.local/agents/plan.md` aktualisiert; Notizen §1 PAUL/Uni-Web
  und §7 auf diesen Plan verwiesen.

## 8. Umsetzungsnachweis (offline, 2026-10-28)

Die Umsetzung nutzt C und den aus E vorhandenen Erweiterungspunkt: Routenwerte können
`fn(Aufzeichnung) → Route` sein. PAUL registriert seine eigenen Funktionen in
`tests/helpers/paul_mock.py`; der gemeinsame Handler bleibt unverändert. Parser-Pins:
`beautifulsoup4==4.15.0`, `PyYAML==6.0.3` (offizielle PyPI-Metadaten und CP314-Wheels geprüft).
Bis AP G übergeben die produktiven Adapter keine Löschfreigaben. Die freigegebene Übergabe
liefert einen staged Snapshot; Commit und Merge erfolgen ausschließlich beim Hauptagenten.

Fixture-Provenienz: `pruefungen.html` aus dem redigierten Prüfungs-HAR, Eintrag 3;
C4-/C5-Teile und `oktober.ics` aus `paul_cal_export.har`, Einträge 58/67/83. C4 bewahrt das
relative Formularziel und die `week`-Auswahlstruktur. Namen, LV-/Semesterwerte, Räume und
UIDs sind synthetisch ersetzt. C1/Dispatch sind synthetisch minimierte Weiterleitungsfixtures nach dem
beobachteten Ablauf; ihre Template-Kommentare sind rekonstruiert; `mlsstart.html` ist ausdrücklich synthetisch ohne Nachrichten.
`login.html` ist als rekonstruiert/nicht beobachtet markiert. W1/W2 stammen aus den bereits
vorhandenen öffentlichen Snapshots vom 2026-10-27; nur Tabellen beziehungsweise die beiden
Fristenpanels wurden übernommen. Für die Umsetzung gab es keine neuen Uni-Requests.

Die Fälle aus §4 werden durch folgende Tests einschließlich Gegenproben abgedeckt
(unter `tests/sources/`, sofern nicht anders angegeben):

| Matrixbereich | konkrete Prüfung |
|---|---|
| S1, genaue Requests, verbotene Ziele | `test_ende_zu_ende_d.py::test_cli_ganzlauf_und_secretkanäle`, `test_paul_quelle.py::test_request_monate_semester_und_keine_aktionslinks` |
| Verbotene Links nie gemerkt, C6 gesperrt | `test_paul_quelle.py::test_c7_ohne_c5_delta_null_und_verbotene_links_nie_gemerkt` |
| C7 nur aus demselben Lauf und nach C5 | `test_paul_quelle.py::test_c7_herkunft_nur_im_selben_lauf`, `test_c7_ohne_c5_delta_null_und_verbotene_links_nie_gemerkt` |
| N-18, A3 nur einmal, Timeout, späteres W1 | `test_paul_login.py::test_a3_timeout_bricht_lauf_ab_kein_zweiter_versuch`, `test_ende_zu_ende_d.py::test_loginabbruch_verhindert_nachfolgendes_w1` |
| Formular, Kette, Netzfehler, Sessionwiderspruch | `test_paul_login.py::test_login_gegenproben`, `test_netzfehler_ausserhalb_a3_kein_laufabbruch`, `test_fremdes_a4_ziel_nach_a3_abbruch_vor_dem_get` |
| Frischer Login, Register und RememberLogin | `test_paul_login.py::test_login_genaue_kette_und_secrets` |
| S3 alle Kanäle, Kodierungsvarianten, Dateinamen | `test_ende_zu_ende_d.py::test_cli_ganzlauf_und_secretkanäle` mit gemeinsamem `SecretRegister`-Scanner |
| IDs, Vorbehalte, Zeiten, Orte | `test_paul_quelle.py::test_readonly_prepare_c_zeit_modell_ids_und_orte`, `test_uni_web_quelle.py::test_prepare_pur_und_state_nutzdatei_gleich` |
| Eindeutiger/doppelter/fehlender LV-Treffer | `test_paul_quelle.py::test_lv_nur_eindeutig_aus_shortname` |
| Zeitumstellung, 00:01, unbekanntes Datum, fremde Zone | `test_paul_quelle.py::test_zeitumstellungen_ueber_c`, `test_paul_seiten.py::test_datumsformen`, `test_paul_ics.py::test_strukturelle_gegenproben` |
| Monats-/Semesterplanung, State oder Ersatz | `test_paul_quelle.py::test_request_monate_semester_und_keine_aktionslinks`, `test_state_grenzen_und_frueher_gewaehltes_semester`, `test_monatsgrenze_nach_berliner_ortsdatum` |
| Fehlender Monat, Teilausfall, legitimes leeres ICS | `test_paul_quelle.py::test_fehler_eines_monats_verhindert_andere_monate_nicht`, `test_teilmonate_loginfehler_und_legitime_nullbestände` |
| Unbelegte Null-Prüfungsliste, unbekannte Zeilen, Bestand | `test_paul_quelle.py::test_unbelegte_leerliste_erhaelt_pruefungen_und_t2`, `test_paul_seiten.py::test_leer_keine_unbelegte_null_liste_und_kollision` |
| NRW-Feiertage, feste Tage, Werktage, Bezüge, Folgesemester | `tests/deadlines/test_holidays.py`, `tests/deadlines/test_calculation.py` |
| Gepflegte WS-Beispiele, SS ohne erfundene Uhrzeiten | `tests/deadlines/test_calculation.py::test_ws_beispiele`, `test_ss_keine_erfundenen_pruefungsuhrzeiten`, `test_ostermontag_verschiebt_tatsaechlichen_bezug` |
| Strikte Regeldatei, doppelte IDs/Schlüssel, Zyklen, Belege | `tests/deadlines/test_rule_file.py` |
| Fehlender Pflichtbezug oder Regeldateifehler schützt alles | `test_uni_web_quelle.py::test_regelfehler_kein_teilweises_ersetzen` |
| Vorschau oder nur aktuelles Semester | `test_uni_web_quelle.py::test_prepare_pur_und_state_nutzdatei_gleich`, `test_nur_aktuelles_semester_ohne_vorschau` |
| D-6a: PAUL → Uni-Web → weggefallene Prüfung | `test_paul_quelle.py::test_getrennte_laeufe_t2_vollstaendig_neu` |
| Löschfreigaben für Sitzungen, Prüfungen und Regeln | `test_paul_quelle.py::test_sitzungen_loeschfreigabe_monat_aussen`, `test_pruefungen_und_regeln_brauchen_eigene_loeschfreigabe`, `test_uni_web_quelle.py::test_regel_loeschen_braucht_freigabe` |
| Außerhalb der Abdeckung, spätes H4 | `test_paul_quelle.py::test_vergangener_monat_und_semester_werden_nicht_gedeckt`, `test_spaete_h4_freigabe_keine_abrufe_keine_loeschung` |
| Maßgeblicher State, lokale Änderung/Löschung, gesperrt | `test_paul_quelle.py::test_c_state_massgeblich_gesperrt_bleibt` |
| W2-Änderungswarnung und fehlender Button | `test_uni_web_quelle.py::test_w2_warnung_bis_geprueft_und_unvollstaendige_panels`, `test_uni_web_seiten.py::test_hash_nur_panels_4_5_und_normalisierter_text` |
| Unbekannte W1-Zeile, Template-/Versionsprüfung, relative Form | `test_uni_web_quelle.py::test_unbekanntes_uniweb_label_als_sonstiges`, `test_paul_quelle.py::test_export_versionswarnungen_bleiben_sichtbar`, `test_paul_seiten.py::test_beobachtetes_relatives_exportziel_und_week_select` |
| dry-run und Handlauf am Mittwoch | `test_ende_zu_ende_d.py::test_cli_ganzlauf_und_secretkanäle`, `test_uni_web_quelle.py::test_uniweb_dry_run_und_mittwoch` |
| Fixtureanonymität und Architektur | `tests/test_fixtures_anonymous.py`, unveränderte `tests/test_architecture.py`, vollständige gemeinsame Denylist und Pre-Commit-Hook |

Die offenen Fakten O-D1–O-D6 bleiben unverändert für F. Die Tests sind kein Nachweis eines
Live-Logins, einer leeren echten Prüfungsliste oder der mehrfachen echten C5-Nutzung.


### Korrekturen nach Erstreview b9f14e03

D-R1: Der lokale Fristenbeleg nennt für KW im Sommersemester den letzten Mittwoch im Juni;
die Regeldatei bildet ihn mit `nter_wochentag: {monat: 6, wochentag: 2, n: -1}` ab.
`test_kw_sommerfrist_letzter_mittwoch_statt_festem_tag` prüft 2026–2029, insbesondere 2028
mit 28.06. `test_kw_sommerfrist_2028_bleibt_unverbindlich` prüft die C-Abbildung und
unveränderte Unverbindlichkeit.

D-R2: CampusNetZeit akzeptiert ausschließlich die unterstützten RRULE-Übergänge und
beschreibende Metadaten. Zusätzliche `RDATE`-/`EXDATE`-/`EXRULE`-Definitionen und unbekannte
Observanz-Eigenschaften werden als `ics_zeitzone` abgewiesen.
`test_nicht_unterstuetzte_uebergangseigenschaften_abgewiesen` prüft STANDARD und DAYLIGHT
gegen das unveränderte beobachtete Kalenderfixture;
`test_zusaetzlicher_zeitzonenuebergang_blockiert_nur_betroffenen_monat` prüft Bestandserhalt,
fehlende Abdeckung/Abrufaktualisierung des betroffenen Monats und erfolgreiche gültige Teilbereiche.

D-R3: `ValueError` wird ausschließlich direkt um die beiden C-ID-Konstruktoraufrufe in der
PAUL-Abbildung als quellenspezifischer Bereichsfehler übersetzt. Andere Fehler werden dadurch
nicht verschluckt. `test_ungueltige_quell_id_schuetzt_nur_betroffenen_bereich` prüft beide
Quelldatenarten mit U+200B, gültige andere Semester/Monate, tatsächliche Löschung in gültiger
Abdeckung, fehlende Abruf-/Löschfreigabe des defekten Bereichs sowie Erhalt alter Daten und T−2.
