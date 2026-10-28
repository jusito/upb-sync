# Plan AP C: Terminmodell und PANDA-Termine (offline)

Status: Entwurf 2026-10-27, abgeglichen mit [AP-B.md](AP-B.md) und [AP-D.md](AP-D.md) (D49–D54; Welle 1
parallel zu E, D52) · Grundlage: [spec.md](../spec.md) §2, §4.1–§4.3, §5.1, §5.3, §7,
[request-policy.md](../request-policy.md) P8–P11, [notes-from-spec.md](notes-from-spec.md) §1 (Kalender),
§5 (T-09–T-11), §8, [AP-A.md](AP-A.md) (Ablage, State, Log, Links) · Belege: `research/panda-har.md`,
`research/panda-examples.md` (unter `.local/agents/`).

## 1. Ziel und Abgrenzung

**Ziel:** (1) ein gemeinsames, getestetes Terminmodell `panda_sync.termine` (Schema von
`termine.json`/`stundenplan.json`, Zeitmodell, IDs, Abdeckung, Zusammenführung, Lesen und
Schreiben), das D für PAUL, Uni-Web und Regeln nutzt; (2) PANDA-Termine aus Kalender-ICS,
Monatsansicht (AJAX) und Aktivitätsdaten der Kursseite, zusammengeführt und je Kurs sowie in
`allgemein/` geschrieben. Alles offline gegen Fixtures.

**Nicht in C:** jeder Request (P8 → P9 → P10, P11-Batch, Kursseite: B); HTML-Parsing der Kursseite
(B liefert Rohzeilen); PAUL-ICS, `VTIMEZONE`-Prüfung `CampusNetZeit`, Prüfungen, Uni-Web, Regeln (D);
Health H2/H3, Erstlauf-Regel, Lösch- und Aufbewahrungsentscheidung (G); ICS-Ausgabe, Radicale (später).

**Annahmen** (im Review bestätigen):
- C-1 B führt alle PANDA-Requests aus und übergibt Rohdaten nach §2.2; C sendet nichts und sieht
  die Export-URL nie (spec.md §3: nie speichern). B nutzt die Fixtures aus `tests/fixtures/termine/`
  als Mock-Antworten für P10 und P11 (AP-B §5.1); C braucht keine Testserver-Routen (sonst nach D51
  in `tests/hilfen/termine_routen.py`).
- C-2 Monatsansicht nur per AJAX `core_calendar_get_calendar_monthly_view` (`courseid=1`, alle Monate in
  einem Batch, Notizen §1). Ihr JSON ist **nicht belegt** (HAR-Eintrag #0 ist die HTML-Ansicht); das
  Fixture folgt dem Moodle-4.5-Exporter und den sechs Events aus #0 [V]. Unbekannte Struktur → Bereich
  unvollständig.
- C-3 Abgedecktes ICS-Intervall konservativ: `[abruf − 5 d + 1 d, abruf + 365 d − 1 d)` (Rand 1 Tag
  für Rundung und Serveruhr; Vorgabe `calendar_exportlookback/-lookahead` 5/365 [V]).
- C-4 PANDA-Termine ohne Kurs (`preset_what=all`: Nutzer-, Gruppen-, Bereichs-, Website-Termine)
  gehen nach `data/<semester>/allgemein/termine.json`, Semester nach Startdatum. ICS-Events ohne
  Metadaten landen über `CATEGORIES` = Kurzname im Kurs (eindeutiger Treffer in der Kursliste,
  `zuordnung: offen`), sonst in `allgemein/`. Die ID bleibt davon unberührt.
- C-5 Termine aus Kursen, die nicht synchronisiert werden (Rolle nicht studierend, älteres
  Semester; D38, D54), schreibt C nirgends hin; vorhandene Dateien dieser Kurse bleiben unberührt.
- C-6 `vorbehalt` ist eine Liste (eine Regel zu einer vorläufigen Prüfungs-ID kann
  `stichtag-unklar` und `id-vorlaeufig` tragen).
- C-7 Eigener ICS-Leser (~80 Zeilen) statt neuer Abhängigkeit; `zoneinfo` mit dem `tzdata` des
  Images (`python:3.14-slim` installiert es), geprüft in Schritt 11.
- C-8 Aufgabenseiten (D49): B liefert auch die `activity-dates` der Assignment-Seiten (Öffnet,
  Cut-off), aber nur, solange sie abgerufen werden dürfen (D39). Sie bilden die eigene Teilquelle
  `panda-aufgabenseite`. Was nur sie liefert, wird nur gelöscht, wenn die Seite in diesem Lauf
  vollständig gelesen wurde oder die cmid auf der vollständigen Kursseite fehlt; nach der Bewertung
  bleibt es also erhalten.
- C-9 Maßgeblicher Bestand jeder Termindatei ist ihre Kopie unter `state/termine/<schlüssel>.json`
  (`kurs-<courseid>`, `allgemein-<semester>`, für D `stundenplan-<semester>`), nicht die Datei in
  `data/`. Jeder Lauf prüft `data/…/termine.json` dagegen und schreibt Abweichungen neu; so werden lokale Änderungen und
  Löschungen in `data/` zurückgesetzt, auch bei nur behaltenen Terminen (Garantie 4, spec.md §5.2).
- C-10 C löscht nur mit ausdrücklicher Freigabe des Aufrufers (§2.2). Bis G sie nach vollständigem
  Lesen und H1–H4 erteilt, ist sie leer: Gelieferte Termine werden ergänzt und aktualisiert, kein
  vorhandener Termin wird entfernt (auch nicht im Erstlauf).

## 2. Dateien und Schnittstellen

```
src/panda_sync/termine/           gemeinsames Modell (Schnittstelle für B und D, D49), ohne Netz
  __init__.py        exportiert monate_zu_lesen (Schreibweise in AP-B)
  modell.py          Termin, Zeit, Enums; zu_json / von_json, Invarianten
  zeit.py            BERLIN, aus_utc, aus_unix, aus_ortszeit, ganztags, unbekannt, sortierschluessel
  ids.py             ID-Konstruktoren und Prüfmuster je Herkunft (spec.md §4.2)
  ics.py             RFC-5545-Leser: Entfalten, Escapes, Parameter, Komponenten; IcsUngueltig
  abdeckung.py       Intervall, Abdeckung, ics_fenster, monatsintervalle, monate_zu_lesen, deckt
  zusammenfuehrung.py  fuehre_zusammen(bestand, neu, abdeckung) → Ergebnis
  speicher.py        lese(ablage, schluessel, pfad) → Bestand; schreibe(ablage, register, schluessel, pfad, termine)
  semester.py        Semestergrenze, semester_von(datum, grenzen=()), Namen WS2026-27 / SS2027
  panda.py           Rohdaten-Typen (von B), ICS-/Monats-/HTML-Abbildung, Typtabellen, bereite_panda_vor, schreibe_panda
src/panda_sync/ausgabe/fehler.py  neue Codes (§2.4)
tests/termine/                    test_<modul>.py je Modul, test_ende_zu_ende.py
tests/fixtures/termine/           §2.5
```

### 2.1 Modell (für D verbindlich)

- `Quelle(StrEnum)`: `panda`, `paul`, `uni-web`, `regeln`. `Teilquelle(StrEnum)`: `panda-ics`,
  `panda-monatsansicht`, `panda-html`, `panda-aufgabenseite`, `paul-ics`, `paul-pruefungen`, `uni-web`,
  `regeln`
  (Präfix passt zur Quelle; neue Werte reviewpflichtig).
- `Typ(StrEnum)`: Notizen §8 plus `beurteilung-oeffnet`, `beurteilung-schliesst` (Workshop) und
  `vorlesungsfrei` (Uni-Web, D49).
  `Zuordnung`: `sicher`, `offen`. `Vorbehalt`: `stichtag-unklar`, `id-vorlaeufig`.
- Zeit (frozen): `Zeitpunkt(start, ende=None, mehrdeutig=False, rohtext=None)`, `start`/`ende` aware
  in `BERLIN`, `ende ≥ start`; `Datum(start, ende, rohtext=None)`, `date`, `ende` inklusive;
  `Unbekannt(rohtext)` mit nicht leerem `rohtext`. `Zeit = Zeitpunkt | Datum | Unbekannt`.
- `Termin` (frozen): Pflicht `id, quelle, herkunft: frozenset[Teilquelle], typ, titel, zeit,
  verbindlich, zuordnung, abgerufen` (aware UTC); optional `vorbehalt: frozenset = ∅,
  geltungsbereich, ort, kurs: int, lv_nummer, aktivitaet: int, bezug: str (Termin- oder Regel-ID), url`.
  Invarianten: ID-Präfix = Quelle; `herkunft` nicht leer und zur Quelle passend; `verbindlich` ist
  `False` genau bei `regeln`; sonst `ValueError` (Programmierfehler, kein Laufzeitpfad).
- JSON: `{"version": 1, "termine": [...]}`, sortiert nach `sortierschluessel` (Start in UTC,
  `Datum` ab 00:00 Berlin, `Unbekannt` zuletzt), dann `id`. Zeit als
  `{"art": "zeitpunkt", "start": "2026-11-08T23:59:00+01:00", "ende"?, "mehrdeutig"?: true, "rohtext"?}`,
  `{"art": "datum", "start": "2026-12-24", "ende": "2026-12-24"}`, `{"art": "unbekannt", "rohtext": "…"}`.
  Optionale Felder fehlen statt `null`. `von_json` ist streng (unbekanntes Feld, falscher Offset → Fehler).
- **zeit.py:** `aus_utc(dt)` und `aus_unix(s)` → `Zeitpunkt` mit dem Offset des Zeitpunkts.
  `aus_ortszeit(naiv, rohtext)`: doppelte Ortszeit → früherer Offset, `mehrdeutig=True`; nicht
  existente → `Unbekannt(rohtext)`; Erkennung über `fold=0/1` und Rundreise über UTC.
  `ganztags(start, ende_inkl)`, `unbekannt(rohtext)`. Uhrzeiten werden nie ergänzt.
- **ids.py:** `panda_event(eventid)`, `panda_cm(cmid, typ)`, `paul_sitzung(uid)`,
  `paul_pruefung(pruefungs_id)`, `paul_pruefung_vorlaeufig(lv_nummer, bezeichnung)` (D setzt
  `id-vorlaeufig`), `uni_web(semester, zeile)`, `regel(semester, regel_id, pruefung=None)`;
  `pruefe(id, quelle)`. `pruefung` ist der Rest einer PAUL-Prüfungs-ID nach `paul:pruefung:`, also
  auch die vorläufige Form `<LV-Nummer>:<Bezeichnung>`. Jeder Freitextteil (UID, Bezeichnung) ist
  ohne `:` und Steuerzeichen, sonst Fehler.
- **abdeckung.py:** `Intervall(von, bis)` UTC, halboffen; `Abdeckung = tuple[Intervall, ...] | GANZ |
  Aktivitaeten(cmids)` (`GANZ`: ohne Zeitfenster, z. B. eine vollständig gelesene Kursseite;
  `Aktivitaeten`: nur Termine dieser `aktivitaet`, für C-8). `deckt(abdeckung, termin)`: `Zeitpunkt`
  über `start`, `Datum` nur, wenn alle Tage (00:00 bis Folgetag 00:00 Berlin) innen liegen,
  `Unbekannt` nur bei `GANZ` oder `Aktivitaeten`. `ics_fenster(abruf)` nach C-3; `monatsintervalle(monate)` (Monatsgrenzen
  Berlin → UTC); `monate_zu_lesen(letzter_abruf | None, semesterbeginn, jetzt)` vom Monat der letzten
  erfolgreichen Abrufzeit (Erstlauf: Semesterbeginn) bis zum Monat von `jetzt + 365 d`.
- **zusammenfuehrung.py:** `fuehre_zusammen(bestand, neu, abdeckung: Mapping[Teilquelle, Abdeckung],
  abgeloest: frozenset[str] = ∅) → Ergebnis(termine, neu_ids, geaendert_ids, geloescht_ids,
  behalten_ids)`, je Datei einmal, rein funktional. ID in `neu` → ersetzt den Bestand (ohne Verlauf).
  ID nur im Bestand → gelöscht genau dann, wenn **jede** Teilquelle ihrer `herkunft` in `abdeckung`
  steht und ihre Zeit deckt, oder wenn sie in `abgeloest` steht (ein gelieferter Termin ersetzt sie,
  §2.3); sonst unverändert behalten (alte `abgerufen`). Der Aufrufer übergibt `abdeckung` und
  `abgeloest` nur für freigegebene Teilquellen (C-10). Doppelte IDs in `neu` → `ValueError`. Fremde Quellen
  bleiben so unberührt: Ein PANDA-Lauf löscht in `allgemein/` nie PAUL- oder Regeltermine. Für D gilt
  dasselbe: Ein PAUL-Monat ist ein `Intervall` von `paul-ics` und ersetzt den Monat als Ganzes (O4).
- **speicher.py** (C-9): `lese(ablage, schluessel, pfad) → Bestand(zustand, termine)` mit `zustand`
  `fehlt | gueltig | gesperrt`. Quelle ist die State-Kopie; fehlt sie, gilt die Datei in `data/`
  (Übergang nach State-Verlust), fehlen beide → `fehlt`, leer. Ist die maßgebliche Datei kein gültiges
  JSON oder ist **ein** Datensatz ungültig → `gesperrt`: Diese Datei wird in diesem Lauf weder in
  `state/` noch in `data/` geschrieben, Fehler `termine_bestand_ungueltig` mit `ort`, ihr Bereich ist
  unvollständig (Exit 1). Eine ungültige oder geänderte Datei in `data/` neben gültiger State-Kopie ist
  kein Fehler; sie wird überschrieben. `schreibe(ablage, register, schluessel, pfad, termine)`: `url`
  über `links.kanonisch`, `titel`, `ort`, `rohtext`, `geltungsbereich` über `links.ersetze_links`,
  dann erst die State-Kopie, dann `data/` mit identischem Inhalt, beides über `ablage.schreibe_json`
  (Secret-Prüfung, atomar, `--dry-run`). Gilt auch für `stundenplan.json` (D).
- **semester.py** (einziges `semester_von`, D49): `Semestergrenze(name, beginn, ende)` mit
  `zu_json`/`von_json` (D legt sie in `state.abrufe["uni-web"]` ab); `name(art, jahr)` →
  `WS2026-27`/`SS2027` für die Uni-Web-Köpfe; `semester_von(datum, grenzen=())` → Name aus den Grenzen
  von D, sonst WS = Oktober–März, SS = April–September (spec.md §5.3). B ruft es für `startdate` (§5.4).

### 2.2 Rohdaten-Schnittstelle zu B (in `termine/panda.py`, B füllt sie)

```python
@dataclass(frozen=True)
class AktivitaetsDatum:      # eine Zeile `[data-region="activity-dates"] > div`
    cmid: int; modul: str    # technischer Typ aus get_state `module`, nicht `modname`
    seite: Seite             # `kurs` (Kursseite) oder `aufgabe` (mod/assign/view.php, D49)
    aktivitaet_name: str     # Anzeigename der Aktivität (nur für `titel`)
    label: str; wert: str    # Text aus `strong` (mit Doppelpunkt) und Resttext, Leerraum normalisiert
@dataclass(frozen=True)
class KursTermineRoh:
    kurs: int; vollstaendig: bool   # Kursseite als Typ erkannt, alle Aktivitäten gelesen (B)
    cmids: frozenset[int]           # alle Aktivitäten der Kursseite (für C-8)
    aufgabenseiten: frozenset[int]  # Assignment-cmids, deren Seite dieser Lauf vollständig las
    profilzeitzone: str             # `M.cfg.usertimezone` roh, z. B. "Europa/Berlin"
    daten: tuple[AktivitaetsDatum, ...]; abgerufen: datetime
@dataclass(frozen=True)
class PandaTermineRoh:
    ics: bytes | None               # Body der P10-Antwort; None = Abruf gescheitert oder kein ICS (H1)
    ics_abgerufen: datetime         # UTC
    monate: Mapping[tuple[int, int], Mapping] | None   # (jahr, monat) → `data` je Batch-Index; None = Batch gescheitert
    monate_abgerufen: datetime
    kurse: tuple[KursTermineRoh, ...]
```

B ruft vorher `monate_zu_lesen(letzter_abruf, semesterbeginn, jetzt)` für den Batch;
`letzter_abruf` steht in `state.abrufe["panda-monatsansicht"]["abgerufen"]`. Einstieg für den Adapter
(B/F), in zwei Schritten, damit G zwischen Lesen und Schreiben prüfen kann:

- `bereite_panda_vor(umgebung, roh, ziele, *, jetzt) → PandaPlan`: liest alle PANDA-Bestände
  (`kurs-*` der Ziele und alle `allgemein-*`), bildet die Termine je Datei, Abdeckung, Ablösungen,
  Bereiche, Kennzahlen und State-Abrufe. Schreibt nichts. `PandaZiele(kurse: Mapping[int, Path]`
  (Ordner synchronisierter Kurse), `kurzname: Mapping[str, int]` (Kursliste), `grenzen:
  tuple[Semestergrenze, ...])`.
- `schreibe_panda(umgebung, plan, state, *, vollstaendig: frozenset[Teilquelle], loeschen:
  frozenset[Teilquelle] = ∅) → list[Bereich]`: `vollstaendig` ⊆ `plan.vollstaendig` nach H1/H4,
  `loeschen` ⊆ `vollstaendig` nach H2/H3 und Erstlauf (G). Nur Teilquellen in `loeschen` gehen in
  `abdeckung` und `abgeloest` ein; State-Abrufe nur für `vollstaendig`. Gesperrte Dateien bleiben
  unberührt. B übergibt bis zu G `vollstaendig = plan.vollstaendig`, `loeschen = ∅`.

### 2.3 PANDA-Abbildung (spec.md §4.2, §4.3)

- **ICS:** UTF-8 (BOM erlaubt), `VCALENDAR` mit `VEVENT`s. `UID` `^\d{1,18}@panda\.uni-paderborn\.de$`
  → `panda:event:<n>`. `DTSTART`/`DTEND` in UTC (`…Z`) → `aus_utc`; `DTEND = DTSTART` → kein `ende`;
  `VALUE=DATE` → `Datum` (`DTEND` exklusiv → inklusiv). Andere Formen, doppelte UID, falsche Struktur,
  ungültiges UTF-8 → `ics_ungueltig`, Bereich `panda-ics` unvollständig (H1). `titel` = `SUMMARY`.
  Ein leeres `VCALENDAR` ist ein legitimer Nullbestand.
- **Monatsansicht:** Events aus `weeks[].days[].events[]`, nach `id` entdoppelt. Pflicht `id`,
  `name`, `timestart`, `timeduration`, `eventtype`, `course.id` bzw. kein Kurs. `typ` aus
  (`modulename`, `eventtype`): `assign/due` → `abgabe`, `*/open` → `oeffnet`, `*/close` → `schliesst`,
  Workshop `opensubmission`/`closesubmission`/`openassessment`/`closeassessment` → `oeffnet`/`abgabe`/
  `beurteilung-oeffnet`/`beurteilung-schliesst`, sonst `sonstiges`. `aktivitaet` = cmid aus `url`
  `mod/<modulename>/view.php?id=<n>` (Modulname muss passen). `zuordnung: sicher`, wenn Metadaten da
  sind und ein Modul-Event seine cmid hat. Events nur in der Monatsansicht (vor dem ICS-Fenster, O2)
  werden eigene Termine (`aus_unix`).
- **Join:** gleiche Event-ID = ein Termin, `herkunft` vereinigt. Zeit und Titel aus dem ICS; `typ`,
  `aktivitaet`, `kurs` nur aus der Monatsansicht; ohne sie `sonstiges` und `zuordnung: offen` (C-4).
  `url` = kanonischer Aktivitäts- bzw. Kurslink.
- **Aktivitätsdaten:** (`modul`, `label`) → `typ` mit derselben Typtabelle: `Öffnet:`/`Geöffnet:` →
  `oeffnet`; `Fällig:` → `abgabe`; `Schließt:`/`Geschlossen:` → `schliesst`; `Letzte Abgabemöglichkeit:`
  → `cutoff` [V]; Workshop `Abgaben öffnen:`/`Abgaben schließen:`/`Beurteilungen öffnen:`/
  `Beurteilungen schließen:`; Grouptool `Anmeldebeginn:`/`Anmeldeende:` → `oeffnet`/`schliesst`;
  Zoom `Startet:` → `start`; englische Varianten [V]. `wert` im Format `Montag, 19. Oktober 2026, 11:00`
  (bzw. englisch [V]) → `aus_ortszeit`; ohne Uhrzeit → `Datum`; unlesbar → `Unbekannt` plus Warnung
  `datum_unlesbar`. Profilzeitzone nicht `Europa/Berlin`/`Europe/Berlin` → `Unbekannt`, Fehler
  `zeitzone_unbekannt`, Bereich unvollständig. Unbekanntes Label → nicht geschrieben,
  `termin_label_unbekannt`, Bereich `panda-html` des Kurses unvollständig (nichts löschen).
- **HTML ↔ Event:** Ein Datum mit gleicher `cmid` und gleichem `typ` geht im Event auf, auch in
  einem behaltenen Event des Bestands (außerhalb des Fensters). Bei abweichender Zeit gilt das Event,
  Warnung `termin_zeit_abweichung`. Mehrere passende Events (Overrides, O19): das mit gleicher Zeit,
  sonst die kleinste Event-ID, Warnung `termin_mehrdeutig`. Ohne Event: `panda:cm:<cmid>:<typ>`,
  `zuordnung: sicher`, `kurs` gesetzt. Hat derselbe Termin später ein Event, geht der `panda:cm`-Eintrag
  darin auf (spec.md §4.2): Ein geliefertes Event mit gleicher `aktivitaet` und gleichem `typ` löst
  jeden `panda:cm:<cmid>:<typ>` des Bestands ab (`abgeloest`), unabhängig von dessen `herkunft`, also
  auch einen behaltenen Aufgabenseiten-Termin eines inzwischen bewerteten Assignments.
- **Aufgabenseite (C-8):** gleiche Label- und Typtabelle. Gleiche (`cmid`, `typ`) wie auf der
  Kursseite → ein Termin, `herkunft` beide; bei abweichender Zeit gilt die Aufgabenseite, Warnung
  `termin_zeit_abweichung` (ein Event geht beiden vor). Cut-off und Öffnet kommen meist nur von hier.
- **Je Datei** (Kursordner aus `ziele.kurse`, sonst `allgemein/` nach `semester_von`): `lese` →
  `fuehre_zusammen` mit `abdeckung = {panda-ics: ics_fenster, panda-monatsansicht: monatsintervalle,
  panda-html: GANZ, panda-aufgabenseite: Aktivitaeten(aufgabenseiten ∪ (Bestands-cmids − cmids))}`
  (nur vollständige; die beiden letzten nur in Kursdateien mit vollständiger Kursseite) → `schreibe`.
- **Dateiübergreifend (Garantie 6):** Eine Event-ID steht in höchstens einer PANDA-Datei. Liefert der
  Lauf `panda:event:<n>` für Datei X und steht die ID im Bestand von Datei Y, ist der Zielwechsel
  bestätigt: Y bekommt die ID in `abgeloest`, unabhängig von der alten Zeit und jeder Abdeckung.
  Freigabe nach C-10 (Teilquelle des Events in `loeschen`), X darf nicht gesperrt sein; Y wird nur
  geändert, wenn sie ein Ziel dieses Laufs ist (sonst C-5).
- **Zwei Phasen in `schreibe_panda`** (auch bei gegenseitigem Wechsel A → B und B → A):
  (1) Jede Zieldatei wird mit allen gelieferten Terminen geschrieben (State-Kopie, dann `data/`).
  Eine ID, die dieser Lauf für irgendeine Datei liefert, wird dabei in keiner anderen Datei gelöscht,
  auch nicht über die Abdeckung; nur Ablösungen innerhalb derselben Datei (`panda:cm` → Event) gelten
  sofort, weil sie in einem atomaren Schreibvorgang liegen. (2) Erst wenn Phase 1 für alle Dateien
  erfolgreich war, bekommen die alten Dateien ihre dateiübergreifenden `abgeloest`-IDs und werden neu
  geschrieben. Scheitert ein Schreibvorgang, entfällt Phase 2. Dann stehen Einträge kurz doppelt da,
  verloren geht keiner. Der nächste Lauf mit Lieferung bereinigt die Dubletten.
- **State** (`state.abrufe`, nur bei vollständigem Bereich): `panda-ics` und `panda-monatsansicht` →
  `{"abgerufen", "von", "bis"}` (ISO 8601 UTC, `Z`), `panda-html:<kurs>` → `{"abgerufen"}`. Der Aufrufer speichert.
- **Bereiche und Log** (Schema `<quelle>:<bereich>` wie in B und D): `panda:termine-ics`,
  `panda:termine-monatsansicht`, `panda:termine-html:<kurs>`; Kennzahlen je Teilquelle
  (`kennzahl=termine_panda_ics`, `wert`) für G. Log nur mit Feldern der Positivliste (IDs als `ids`).

### 2.4 Fehlercodes (Ergänzung `ausgabe/fehler.py`)

`ics_ungueltig`, `monatsansicht_unbekannt`, `zeitzone_unbekannt`, `datum_unlesbar`,
`termin_label_unbekannt`, `termin_zeit_abweichung`, `termin_mehrdeutig`, `termine_bestand_ungueltig`
(Stufe `fehler`, sperrt die Datei). `ics_ungueltig` nutzt D mit (AP-D §2.4); C legt es an, weil C in Welle 1 zuerst merged. Eigener
Block in `fehler.py`, damit der parallele Branch von E (D52) konfliktarm rebased.

### 2.5 Fixtures `tests/fixtures/termine/` (D29: anonymisiert, verkleinert)

| Datei | Herkunft | Inhalt |
|---|---|---|
| `panda_export.ics` | `.local/agents/har-redacted/calender_export.har`, Eintrag #52 (22 Events) | 9 Events, je Baustein einer (fällig, is due, beginnt, endet, closes, 4 Workshop-Phasen); CRLF, Faltung, `PRODID`, Feldreihenfolge wie beobachtet; Event-IDs `9000001…`; Kurznamen bleiben (öffentlich, wie in AP-B); `SUMMARY` „Aufgabe k ist fällig.“ usw., `DESCRIPTION` Platzhalter mit `\n` und `\,`; Zeiten beibehalten (21:59Z-Fall) |
| `panda_monate_batch.json` | Struktur Moodle 4.5 [V], Event-Felder wie Eintrag #0 | vollständige P11-Antwort `[{"error": false, "data": …}]` für Oktober und November 2026 (B nutzt sie als Mock-Antwort); gleiche IDs wie das ICS; zwei Quiz-Öffnungen nur hier (vor dem Fenster); ein Kurs-Event ohne Modul, ein Nutzer-Event ohne Kurs (`all`, O1); ein Event mit Override-Zwilling |
| `aktivitaetsdaten.json` | Labels aus `.local/agents/samples/html/` (18 beobachtete Paare, davon 2 von der Aufgabenseite) | `KursTermineRoh` mit erfundenen Namen und Werten, Seite `kurs` und `aufgabe`, synthetischer Cut-off |
| `sommerzeit.ics`, `ganztags.ics` | synthetisch | UTC `2026-10-25T00:30Z`/`01:30Z`, `2027-03-28T00:59Z`/`01:00Z`; `VALUE=DATE` ein- und mehrtägig, ohne `DTEND` |
| `bestand_*.json` | synthetisch | State-Kopien: Termine außerhalb (−30 d, +400 d) und innerhalb des Fensters, `panda:cm`-Eintrag (auch nur von der Aufgabenseite), PAUL- und Regeltermin in `allgemein/`; gemischter Bestand mit einem ungültigen Datensatz; kein JSON |

Erzeugung einmalig mit einem nicht versionierten Skript unter `.local/agents/scratch/`
(`python3 -I`, liest nur die geschwärzte Kopie). Kurs- und cm-IDs verfremdet es über
`.local/agents/scratch/fixture-ids.json`, das C als Erster anlegt und B weiterführt (AP-B §5.1).
Prüfung in Schritt 1.

## 3. Schritte (Test zuerst; je Schritt ein Conventional Commit im Worktree)

| # | Schritt (zuerst Test rot, dann Code) | Prüfung → erwartet |
|---|---|---|
| 1 | Fixtures nach §2.5 erzeugen | `python3 -I .local/agents/scratch/termine_fixtures.py pruefe tests/fixtures/termine .local/agents/har-redacted/calender_export.har` → `0 Treffer` (Original-UIDs, -Kurs- und -cm-IDs, -SUMMARY-Wörter außer Bausteinen); `grep -rliF -f /tmp/namen.txt tests/fixtures/termine` (Denylist wie AP-B §5.1) → keine Ausgabe; `git commit` läuft durch `.githooks/pre-commit` |
| 2 | `modell.py`, `ids.py`: Invarianten, JSON-Rundreise, strenges `von_json` | `uv run pytest tests/termine/test_modell.py tests/termine/test_ids.py -q` → grün; „Regel mit `verbindlich: true`“, „Unbekannt ohne `rohtext`“, „ID-Präfix ≠ Quelle“ zuerst rot; Rundreise beider 02:30-Instanzen vom 25.10.2026 (`+02:00` mit `mehrdeutig`, `+01:00`) ergibt zwei verschiedene, unveränderte Zeitpunkte |
| 3 | `zeit.py`: UTC, Unix, Ortszeit, Sommerzeit, ganztags | `uv run pytest tests/termine/test_zeit.py -q` → grün: `00:30Z` → `02:30+02:00`, `01:30Z` → `02:30+01:00`; Ortszeit 25.10.2026 02:30 → `+02:00`, `mehrdeutig`; 28.03.2027 02:30 → `unbekannt` mit `rohtext` |
| 4 | `ics.py`: Entfalten, Escapes, Parameter, `VALUE=DATE`, LF statt CRLF, Strukturfehler | `uv run pytest tests/termine/test_ics.py -q` → grün; fehlendes `END:VEVENT`, HTML-Login-Seite → `IcsUngueltig` |
| 5 | `abdeckung.py`, `semester.py` | `uv run pytest tests/termine/test_abdeckung.py tests/termine/test_semester.py -q` → grün: T-10-Monatslisten (Lauf 1.11. → ab Nov.; Ausfall 21 d; Erstlauf ab Semesterbeginn), Rand nach C-3, `Datum` am Intervallrand nicht gedeckt; Herbstumstellung: Oktober 2026 = `[2026-09-30T22:00Z, 2026-10-31T23:00Z)`, `Datum` 25.10.2026 deckt 25 h, beide 02:30-Instanzen liegen im Oktober |
| 6 | `zusammenfuehrung.py` | `uv run pytest tests/termine/test_zusammenfuehrung.py -q` → grün: Löschen nur bei voller Abdeckung aller `herkunft`-Teilquellen; außerhalb behalten; Teilquelle fehlt in `abdeckung` → behalten; fremde Quelle unberührt; `abgeloest` entfernt auch Ungedecktes; doppelte ID → `ValueError` |
| 7 | `panda.py`: ICS, Monatsansicht, Join, Kurs- und Aufgabenseite, Typtabelle, Zuordnung, Zielwahl | `uv run pytest tests/termine/test_panda.py -q` → grün (Fälle aus §4: T-09, E3, C-4, C-5, C-8) |
| 8 | `speicher.py` und Fehlercodes | `uv run pytest tests/termine/test_speicher.py tests/ausgabe -q` → grün; Titel mit PANDA-Link samt `sesskey` → kanonisch; synthetisches Secret im Titel → nichts geschrieben, `secret_in_ausgabe`; gemischter Bestand mit einem ungültigen Datensatz → `gesperrt`, State-Kopie und `data/`-Datei byte-gleich |
| 9 | `bereite_panda_vor` und `schreibe_panda` Ende-zu-Ende mit `tmp_path`-Ablage | `uv run pytest tests/termine/test_ende_zu_ende.py -q` → grün: Kursdateien und `allgemein/` wie erwartet; `bereite_panda_vor` schreibt nichts; zweiter Lauf mit gleichen Rohdaten ändert nur `abgerufen`; `--dry-run` schreibt nichts; Erstlauf, H2/H3 (`loeschen = ∅`) und spätes H4 (`vollstaendig = ∅`) entfernen keinen Bestandstermin; State-Abrufe nur für `vollstaendig`; gegenseitiger Zielwechsel mit Schreibfehler verliert keinen Termin |
| 10 | Gesamtlauf, Architektur | `uv run pytest -q` → grün, ohne Netz; `tests/test_architektur.py` grün (`termine/` ohne Netz, Schreiben nur über `ablage`) |
| 11 | Zeitzonendaten im Image | `docker compose build`, dann `docker compose run --rm --entrypoint /opt/venv/bin/python sync -c "import zoneinfo; print(zoneinfo.ZoneInfo('Europe/Berlin'))"` → `Europe/Berlin` |

## 4. Abbildung Spec → Tests

| Garantie / Regel | Testfall (C) | Erwartung |
|---|---|---|
| Garantie 6, §4.2 Identität | gleiches Event in zwei Läufen mit neuem Titel, neuer Zeit, anderem Kurs | gleiche `panda:event:<n>` |
| Garantie 6 dateiübergreifend | Event wechselt Kurs A → B und Zeit; alter Zeitpunkt (−30 d) außerhalb aller gelesenen Intervalle; Gegenprobe ohne Freigabe und mit gesperrtem B | mit Freigabe genau ein Eintrag (in B), A ohne ihn; ohne Freigabe bzw. bei gesperrtem B bleibt A unverändert |
| Garantie 5/6, gegenseitiger Wechsel | Event 1 wechselt A → B, Event 2 B → A; erzwungener Schreibfehler zwischen den Dateien in Phase 1 und in Phase 2 | in jeder State-Kopie zusammen jedes Event mindestens einmal; nächster Lauf ohne Fehler: jedes genau einmal, in seiner neuen Datei |
| §4.2 ICS ↔ Monatsansicht | Fixture-Paar | ein Termin, `herkunft` beide; `typ`/`aktivitaet` nie aus `SUMMARY` |
| §4.2 ohne Metadaten (T-09) | Event nur im ICS | `typ: sonstiges`, `zuordnung: offen`; Kurs über `CATEGORIES`, sonst `allgemein/` |
| §4.2 HTML im Event | gleiche cmid/Typ, gleiche bzw. abweichende Zeit; Override-Zwilling | ein Termin; Zeit des Events und `termin_zeit_abweichung`; `termin_mehrdeutig` |
| T-09 Fenster | ICS mit Events in 1 und 300 Tagen, Monatsansichten | beide angereichert, `zuordnung: sicher` |
| E3, T-10 angebrochener Monat | Lauf 1.11.; Event am 2.11. erst danach angelegt; Lauf 8.11.; Ausfall 21 d; Erstlauf | November erneut in `monate_zu_lesen`, Termin erfasst; nichts außerhalb gelesener Intervalle gelöscht |
| §5.3 Erhalt außerhalb des Fensters | Bestand −30 d und +400 d, nicht geliefert | behalten mit alter `abgerufen`; HTML-Datum geht weiter im behaltenen Event auf |
| §5.3, Garantie 5 Löschen | Bestand im Fenster, nicht geliefert: ICS vollständig / ICS ungültig / Monatsansicht `None` | gelöscht nur, wenn alle `herkunft`-Teilquellen vollständig und deckend sind |
| §5.1, H1 | ICS = Login-HTML, falsche UID, doppelte UID; Monats-JSON ohne `weeks` | Bereich unvollständig, Bestand unverändert, kein State-Eintrag |
| §7.2 Nullbestand | leeres `VCALENDAR` | Bereich vollständig, Kennzahl 0 (H3 bewertet G) |
| §4.3 UTC, Sommerzeit (T-11, PANDA-Teil) | `sommerzeit.ics`; Ortszeit 25.10. 02:30 und 28.03. 02:30 | Offsets je Zeitpunkt; `mehrdeutig: true`; `unbekannt` mit `rohtext` |
| §4.3 Profilzeitzone ≠ Berlin | `profilzeitzone="Europa/London"` | `unbekannt`, `zeitzone_unbekannt`, Bereich unvollständig |
| §4.3 ganztags, Uhrzeit nie ergänzt | `ganztags.ics`; HTML-Wert ohne Uhrzeit | `datum`, `ende` inklusive; keine Uhrzeit erfunden |
| §4.1 Schema | Kombinationen aus Pflicht- und Optionalfeldern; unbekanntes Feld | Rundreise gleich; `von_json` lehnt ab |
| §3.2, C-5 Rolle | Event eines nicht synchronisierten Kurses | in keiner Datei; dessen `termine.json` unverändert |
| D49, C-8 Aufgabenseite | Cut-off nur von der Aufgabenseite; nächster Lauf ohne Aufgabenseite (bewertet); dann cmid fehlt auf der vollständigen Kursseite | erst geschrieben, dann behalten, dann gelöscht; gleiches Fälligkeitsdatum von beiden Seiten → ein Termin |
| §4.2 Ablösung, C-8 | behaltener `panda:cm:<cmid>:abgabe` nur von der Aufgabenseite; danach bewertetes Assignment, Kalender liefert Event mit gleicher cmid und `abgabe` | genau ein Termin (`panda:event:<n>`) |
| §5.1, C-10 Freigabe | Erstlauf; H2/H3 (`loeschen = ∅`); H4 nach dem Vorbereiten (`vollstaendig = ∅`) | kein Bestandstermin entfernt; ohne `vollstaendig` kein State-Abruf |
| C-9 ungültiger Bestand | `allgemein-<sem>` mit PANDA-, PAUL- und Regelterminen, ein Datensatz ungültig; kein JSON | `termine_bestand_ungueltig`, Bereich unvollständig; State-Kopie und `data/`-Datei unverändert, PAUL- und Regeltermine erhalten |
| Garantie 3, §7.1 | Titel mit `sesskey`-Link, ViMP-Link, synthetischem Secret | kanonisch bzw. „[Link entfernt]“; Secret → nichts geschrieben |
| Garantie 4, §5.2 | in `data/`: geänderter Titel eines gelieferten und eines nur behaltenen Termins (außerhalb des Fensters), gelöschte Datei, Datei ohne gültiges JSON | der nächste Lauf stellt jede aus der State-Kopie wieder her, ohne Fehler |
| §5.1 `--dry-run` | Ende-zu-Ende mit `dry_run=True` | keine Datei, `ablage.geplant` enthält jede `termine.json` |
| Schnittstelle D, D49 | PAUL- und Regeltermin über `ids` (auch `regel(…, pruefung="<LV>:<Bezeichnung>")`), `zeit`, `speicher`; `Typ.VORLESUNGSFREI`; `Semestergrenze`-Rundreise; `name("WS", 2026)` | gültig, Rundreise gleich, `WS2026-27`; ein PANDA-Lauf lässt sie in `allgemein/` stehen |

## 5. Risiken

| Risiko | Gegenmaßnahme |
|---|---|
| JSON der Monatsansicht weicht vom Code ab (C-2) | strenge Prüfung → Bereich unvollständig, nichts gelöscht; Live-Check in F (Schlüssel und Zahlen gegen die Oberfläche) |
| `preset_what=all` liefert andere Events als das belegte `courses` (O1) | synthetische Nutzer- und Website-Events; Zahlen je Kategorie im Live-Check |
| Labels in anderem Tempus oder Englisch | Tabelle mit beobachteten und [V]-Varianten; Unbekanntes sperrt nur das Löschen und steht im Log |
| Fensterrand: Termin knapp außerhalb wird gelöscht | Rand 1 Tag (C-3); Löschen nur bei Deckung durch alle Teilquellen der `herkunft` |
| `panda:cm` wird später `panda:event` (ID-Wechsel) | so in spec.md §4.2 vorgesehen; ein Test hält fest, dass kein Doppel entsteht |
| Zwei Läufe schreiben gleichzeitig `allgemein/termine.json` | Lesen, Zusammenführen, Schreiben je Lauf; parallele Läufe verhindert G (Sperre) |
| State-Kopie geht verloren oder wird beschädigt | Rückfall auf `data/` (C-9); Beschädigung sperrt nur diese Datei und meldet Exit 1 |
| Ablösung entfernt einen Termin, dessen Ersatz nicht geschrieben wird | nur mit Freigabe; Ersatzdatei nicht gesperrt; zwei Phasen: erst alle Ersatztermine sichern, dann bereinigen |
| Fixtures enthalten echte Namen oder IDs | Prüfskript in Schritt 1, Pre-Commit-Hook, Denylist |
| Paralleler Branch E (D52) ändert auch `fehler.py` | eigener Block; wer später merged, rebased |
| D braucht weitere Felder oder Typen | Erweiterung von `Typ`/`Teilquelle` reviewpflichtig; Schema-Version bleibt 1, solange nur Optionalfelder dazukommen |

## 6. Definition of Done

- `uv run pytest -q` grün, ohne Netz; jede Zeile aus §4 hat mindestens einen Test, rot vor grün.
- `termine/` ist ohne Netz und schreibt nur über `Ablage`; Architekturtest grün.
- D kann `modell`, `zeit`, `ids`, `ics`, `abdeckung`, `zusammenfuehrung`, `speicher`, `semester`
  ohne Änderung nutzen (Test „Schnittstelle D“). Geändert gegenüber dem Stand, den AP-D §2.2 nennt:
  `lese`/`schreibe` nehmen den Schlüssel der State-Kopie (C-9), `fuehre_zusammen` hat `abgeloest`.
- Fixtures sind anonymisiert (Schritt 1: `0 Treffer`); jeder Commit ohne `--no-verify`, nach
  Conventional Commits (`feat(termine):`, `test(termine):`), mit der Attributionszeile der Sitzung.
- Schritt 11 zeigt `Europe/Berlin` im Image.
- In `notes-from-spec.md` §8 auf diesen Plan verwiesen; T-09, T-10, T-11 (PANDA-Teil) als hier
  umgesetzt markiert; `.local/agents/plan.md` aktualisiert.

## 7. Umsetzungshinweise für B und D

- Die Schnittstellen aus §2.1 und §2.2 sind umgesetzt. `zu_json(termine)` und
  `von_json(dokument)` lesen/schreiben das versionierte Dokument; zusätzlich
  hat `Termin` entsprechende Methoden für einen einzelnen Datensatz.
- Der gemeinsame ICS-Leser heißt `ics.lese(bytes)`. Er liefert eine
  `Komponente` mit `name`, `eigenschaften`, `komponenten`; `eins(name,
  pflicht=False)` liest eine optionale Eigenschaft und lehnt Duplikate ab.
  Eine Eigenschaft hat `wert` (unverändert), `text` (TEXT-Escapes aufgelöst)
  und `parameter`. D prüft `VTIMEZONE` und deutet `CampusNetZeit` selbst.
- `PandaPlan` enthält `dateien`, `vollstaendig`, `bereiche`, `abrufe` und
  `kennzahlen`. B übergibt bis AP G `vollstaendig=plan.vollstaendig` und
  keine Löschfreigabe. Abrufe verändern nur das übergebene State-Objekt;
  der Aufrufer speichert es. Im Dry-run bleibt auch dieses Objekt unverändert.
- Bei einem Schreibfehler meldet `schreibe_panda` einen unvollständigen
  Bereich `panda:termine-schreiben` und führt keine weiteren Schreibphasen
  oder Abruf-Vermerke aus. Bereits gesicherte State-Kopien bleiben für den
  Folgelauf nutzbar.
- Die Fixtures behalten Originalzeitwerte, Kalenderkopf und öffentliche
  Kurs-Kurznamen; die Herkunft steht in `tests/fixtures/termine/README.md`.
  Die rekonstruierte Monatsstruktur bleibt bis zum Live-Check in F eine
  Annahme. Die gemeinsame ignorierte ID-Zuordnung hat die Schlüssel `kurse`
  und `cmids` (Original-ID als String → synthetische numerische ID).
- Die schrittweisen Commits aus §3 entfallen in der Implementierungsübergabe:
  Der Orchestrator erhält einen gestagten Snapshot für Review und Commit.

### Abweichungen und Reviewkorrektur APC-01

Das Code-Review `7a4a94a2` fand einen High-Befund: Ein im Kalender nicht mehr
geliefertes, vollständig gedecktes altes Event wurde durch ein HTML-Match
erneut als geliefert eingetragen. Dadurch verdrängte seine alte Zeit
(28.10.2026, 11:00) die neue HTML-Zeit (29.10.2026, 12:00), obwohl alle
Teilquellen vollständig und zum Löschen freigegeben waren.

Erst `schreibe_panda` bestimmt deshalb anhand der tatsächlichen
Löschfreigabe und jeder Datei-Abdeckung die weiterhin zu behaltenden
Alt-Events. Der HTML-Abgleich erfolgt dort; Zeitabweichungen werden beim
Schreiben gemeldet. Die interne Trennung der Kalender- und HTML-Termine
ist unter APC-02 beschrieben. B und D brauchen keine Anpassung ihrer
Aufrufsignaturen.

Regressionsprüfungen über den vollständigen Schreibpfad sichern sowohl den
neuen HTML-Termin bei voller Freigabe als auch den alten Event-Termin
außerhalb der Abdeckung, bei fehlender Monatsquelle, ohne Löschfreigabe und
bei spätem H4. Ein weiterer Test verwendet denselben vorbereiteten Plan
zuerst ohne und dann mit Löschfreigabe, ohne den Plan zu verändern.

### Reviewkorrektur APC-02

Das Re-Review `7a4a94a2` bestätigte APC-01, fand aber einen weiteren
High-Befund: Ein aktuelles Event verbrauchte HTML bereits in der
Vorbereitung. Damit konnte ein zulässig behaltenes Alt-Event mit gleicher
Aktivität und exakt passender HTML-Zeit beim späteren Abgleich nicht mehr
gewinnen. Das aktuelle Event erhielt die HTML-Herkunft fälschlich. Bei
späterer Kalenderabdeckung und gleichzeitig unvollständigem HTML konnte
das Alt-Event wegen seiner fehlenden HTML-Herkunft gelöscht werden.

`DateiPlan` erhält deshalb das optionale interne Feld
`html: tuple[Termin, ...] = ()`. Es enthält die abgebildeten HTML-Termine
vor jeder Zuordnung zu Events; `neu` enthält nur den ICS-/Monats-Join.
`schreibe_panda` gleicht HTML einmal gemeinsam gegen aktuell gelieferte
und anhand der tatsächlichen Löschfreigabe weiterhin zu behaltende Events
ab. Ein Treffer mit gleicher Zeit geht dadurch vor der kleinsten Event-ID.
Die B/D-Aufrufsignaturen und bisherigen benötigten Planfelder bleiben
erhalten; Aufrufer müssen das neue interne Feld nicht selbst befüllen.

Die mehrstufige Regression verwendet ein altes Event am 27.10.2027
außerhalb der konservativen ICS-Abdeckung, ein aktuelles Event am
28.10.2026 derselben Aktivität und HTML mit exakt der Altzeit. Eine Woche
später decken beide Kalenderquellen das alte Event, liefern es aber nicht;
HTML ist dann unvollständig. Geprüft werden die richtige Herkunft im
ersten Lauf und der Erhalt im zweiten Lauf. Die Kontrollprobe setzt die
korrekte HTML-Herkunft manuell und bestätigt denselben Löschschutz.

### Schnittstellenkorrektur aus AP B: identische Ausgabe (2026-10-28)

Der vollständige B-Zweitlauf reproduzierte eine Verletzung von AP-B §4 Schritt 13:
`termine.speicher.schreibe` ersetzte auch bytegleiche Termindateien und änderte ihre mtime.
Der Orchestrator hat die enge Korrektur in B ausdrücklich freigegeben: Vergleich der
endgültigen kanonisierten JSON-Bytes je State- und Nutzdatei, Schreiben nur bei Abweichung.
Die öffentlichen Aufrufe, A.Ablage und das Terminmodell bleiben unverändert.

Modell-/Struktur-/Secretprüfung sowie Pfad-, Symlink-, Wurzel- und Namensprüfung wirken
auch vor einem No-op. Die Reihenfolge State vor Data bleibt erhalten; veränderte oder
gelöschte lokale Nutzdateien werden weiter aus dem maßgeblichen Bestand repariert.
`test_speicher.py` ergänzt dafür Idempotenz, Reparatur, Schreibreihenfolge und Guard-Gegenproben;
`test_lauf_panda.py` prüft den vollständigen identischen Zweitlauf. Die bisherigen Prüfungen
für gesperrten Bestand gelten weiter. Diese Erweiterung gehört zum unabhängigen B-Review.
