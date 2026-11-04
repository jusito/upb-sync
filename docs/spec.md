# Spec: Uni-Stand lokal spiegeln

Status: freigegeben 2026-10-27 (Codex-Review 6, D41); Betriebsdelta D57 umgesetzt, unabhängige Codeabnahme ausstehend; Delta Medien-zweistufig (D58–D63, [Plan](plans/Medien-zweistufig.md)): vom Nutzer freigegeben 2026-11-03 nach unabhängigem Claude-Review (D62, keine offenen Befunde); Delta Betrieb und Diagnose (D64–D67, D72–D74, [Plan](plans/ops-diagnostics.md)): Entwurf 2026-11-03, Freigabe nach D71; Delta Lesbarkeit der Ablage (D69, D81–D93, [Plan](plans/readability.md)): Entwurf 2026-11-04, Freigabe nach D71 · Grundlage: [intent.md](intent.md), [decisions.md](decisions.md) D1–D47 · Sicherheitsvertrag:
diese Spec und [request-policy.md](request-policy.md) · Details, Tests, Risiken:
[plans/notes-from-spec.md](plans/notes-from-spec.md) · **[V]** = Vermutung, Klärung in §9.

## 1. Überblick

Ein Container (`sync`) läuft per Docker Compose auf einem eigenen Server. Er startet
zeitgesteuert oder von Hand, auch je Quelle (eigener Adapter), und schreibt den Stand in die Ablage.
Daneben läuft dauerhaft der netzlose Kodierdienst (`encode-videos`, D58–D60): Er kodiert die vom Sync
unverändert geladenen Videos nacheinander und legt nur die fertige Fassung in die Ablage (§5.2, §6).

| Quelle | Inhalt | Takt |
|---|---|---|
| PANDA (Moodle 4.5) | alle eingeschriebenen Kurse: Struktur, Dateien, Videos (MP4, ViMP, verlinktes YouTube), Anweisungen, Termine, Ankündigungen | sonntags |
| PAUL (CampusNet) | Stundenplan, eigene Prüfungstermine | sonntags |
| Uni-Web | Semester- und Vorlesungszeiten; Änderungserkennung der Fristen-Seite | sonntags |
| Fristen-Regeln | An- und Abmeldephasen als gepflegte Datei `config/deadline-rules.yaml` (D21) | je Semester von Hand prüfen |

## 2. Garantien

1. **Nur lesen.** Verboten sind An- und Abmeldung, Abgaben, Beiträge, Einstellungen und
   Präferenzen. Ansichts-, Log-, Abschluss- und Gelesen-Markierungen durch reines Lesen sind
   erlaubt (D31): Der Lauf setzt „angesehen“ und kann Forenbeiträge als gelesen markieren.
   Wo eine Seite Präferenzen oder mehr schreiben könnte, gilt eine belegte Sperr- oder
   Vorab-Prüfung (request-policy.md §3.2, §3.4; hier §3.2). Erlaubt ist auch Moodles
   Neuberechnung der Endnoten beim Lesen (D43). Einzige Ausnahme (D35): Beim Login mit
   abgelaufenem Passwort setzt Moodle `auth_forcepasswordchange`; der Lauf bricht sofort ab
   und meldet „Passwort abgelaufen“ (request-policy.md §3.3). Die Funde der
   Nebenwirkungsprüfung sind entschieden (D44, request-policy.md §3.5): Workshop-Seiten nie,
   höchstens ein Login-Versuch je Lauf. Rein technische Merker und Zwischenspeicher, die die
   Systeme beim normalen Ansehen selbst setzen, sind ohne Einzelrückfrage erlaubt (D46, z. B.
   Boost-Union-Menü-Merker, D45); verboten bleibt, was einer Handlung des Nutzers entspricht
   oder andere Personen betrifft. Leere technische Datensätze ohne Inhalt, etwa ein leerer
   Abgabedatensatz einer Gruppe, gelten als technisch (D47). Solche Funde stehen nur im Log und in der Fundtabelle.
2. **Eine Netzwerkgrenze.** Jeder Request, auch aus `yt-dlp`, wird vor dem Senden gegen
   [request-policy.md](request-policy.md) geprüft; Standard ist Ablehnen. Die Policy ist Teil
   des Sicherheitsvertrags, jede Änderung ist reviewpflichtig. `ffmpeg` hat kein Netzwerk;
   ein Unterprozess, dessen Requests sich nicht prüfen lassen, läuft nicht.
3. **Secrets** erscheinen nie in Logs, `state/`, Ablage, versionierten Dateien, Fehlermeldungen,
   Dateinamen oder Anwendungskonsolenausgabe, auch nicht kodiert (§7.1). Einzige lokale
   Eingabeausnahme ist die vom Operator gepflegte ignorierte `.env` (§6, D57). Secrets sind: Passwörter, Cookies,
   `sesskey`, `logintoken`, OIDC-Werte, `__RequestVerificationToken`, Export-`authtoken`,
   ViMP-Schlüssel und -Tokens, PAUL-Session-Nummer, `filetransfer.exe`-Links.
4. **Einweg:** Die Quellen gewinnen; lokale Änderungen in `data/` werden zurückgesetzt. Ausgenommen
   sind `submissions/` und exportierte Bewertungsdaten, die die Quelle nicht mehr zeigt (§3.2, D40).
   Bei Videos geschieht das zeitversetzt über den Kodierdienst (Vertragsänderung D58, §5.2).
5. **Kein Datenverlust durch unvollständiges Lesen:** Gelöscht wird nur, was in einem
   vollständig gelesenen Bestand fehlt (§5.1).
6. **Stabile Identität:** Ordner, Dateien und Termine werden über Quell-IDs erkannt, nie über
   Namen, Titel oder Zeitpunkte. Namen in der Ablage tragen keine IDs; die Zuordnung Quell-ID → Pfad
   steht im Manifest unter `state/` (§4, Nachtrag Paket 4). Nur ohne State (Erstlauf, verlorener State)
   gilt der deterministische Name aus §4 als Zuordnung; Dateien ohne State-Eintrag werden dann neu geladen.

## 3. Quellen

- **PANDA:** Login per Moodle-Formular. Kursliste, Struktur und Forenbeiträge kommen per AJAX,
  Texte aus Kurs- und Aktivitätsseiten (§3.2), Dateien aus `pluginfile.php`, Termine aus
  Kalenderexport und Monatsansicht (§5.3). Die Export-URL wird nie gespeichert.
- **PAUL:** OIDC-Login über `paul-dsf`, jeder Lauf frisch, ohne „angemeldet bleiben“.
  Stundenplan als ICS-Export je Monat, Prüfungen aus `EXAMREGISTRATION` (D44; An- und
  Abmeldelinks nie). `COURSEDETAILS` ist gesperrt, bis O6 geklärt ist; bis dahin gelten für
  LV-Fristen nur die Regeln.
- **YouTube (D32):** nur einzelne Videos, deren Link in PANDA steht; nur lesend, ohne
  Login, Konto und Cookies. Erlaubt sind nur YouTube-Hosts, dazu die Medienserver unter
  `googlevideo.com` (request-policy.md §2.6).
- **Uni-Web:** Semester- und Vorlesungszeiten aus der Termintabelle. Ändert sich die
  Fristen-Seite, steht die Warnung „Regeln prüfen“ im Log.

### 3.1 Fristen-Regeln

Jede Regel hat `id`, Geltungsbereich, Thema und Berechnung. Möglich sind: fester Tag und
Monat; Abstand zu einem Bezugsdatum (Semester- oder Vorlesungsbeginn, Prüfungstermin, andere
Regel); „nächster Werktag“ mit NRW-Feiertagen; feste Daten je Semester. Das Ergebnis ist ein
`zeitpunkt`, wenn die Seite eine Uhrzeit nennt, sonst ein `datum` (§4.3).

Themen sind LV-An- und -Abmeldung, Prüfungsan- und -abmeldung. Sie gelten allgemein, für die
Fakultät KW oder für einzelne Lehreinheiten; die Daten (Stand 2026-10-27) stehen in den
Notizen §7. Abweichungen von WiWi und ZfS sind nicht modelliert.

- **Prüfungsabmeldung bis O11:** Je PAUL-Prüfung mit bekanntem Datum T gilt `datum` T−2
  mit `vorbehalt: stichtag-unklar`, ohne Uhrzeit. Ohne Prüfungsdatum keine Frist.
- **Regel gegen PAUL:** Regeltermine sind `verbindlich: false`. Ein PAUL-Termin zu
  demselben Thema und derselben LV ist maßgeblich und verweist über `bezug` auf die
  Regel. Die Regel bleibt als allgemeiner Termin bestehen. Für Prüfungsfristen gibt es
  keine PAUL-Quelle (D24).
- Berechnet werden das aktuelle Semester und, falls Uni-Web es schon nennt, das nächste.

### 3.2 Rolle, Tests und Assignments (D36–D47)

Vorab-Prüfungen laufen über `core_course_check_updates` (AJAX, lesend) und für die Rolle über
die Bewertungsübersicht (Belege in request-policy.md §3.4). Was nicht vor dem Abruf feststeht, wird nicht abgerufen. Vorhandene
Exporte bleiben dann (D40).

- **Rolle (D38):** Synchronisiert werden nur Kurse mit **positiv nachgewiesener**
  Studierendensicht (Weg und Beleg: request-policy.md §3.4 R, Notizen §1). Fehlende
  Lehrenden-Merkmale beweisen nichts. Lehrende oder Tutor ist, wer für ein `quiz` oder
  `assign` die Bereiche `userattempts`, `usergrades` oder `usersubmissions` erhält oder den
  Bearbeiten-Schalter sieht. Ohne positiven Nachweis ist die Rolle unklar. Lehrenden- und
  unklare Kurse werden übersprungen, im Log gemeldet und nie gelöscht.
- **Tests (D37, D42):** Test- und Review-Seiten werden nicht abgerufen. Vorher müsste
  feststehen, dass kein offener Versuch existiert, und das belegt keine lesende Quelle (O17).
  Tests erscheinen mit Kursseitendaten und Terminen. Gibt es später einen belegten Nachweis,
  wird je Versuch das Review vollständig exportiert (`review__a<attemptid>.md`, Notizen §1).
- **Assignments (D39, D43, D47):** `mod/assign/view.php` nur, solange der Bereich `grades`
  leer ist; dann rendert die Seite kein PDF-Feedback. Sie legt dabei einen leeren
  Abgabedatensatz an, auch den der Gruppe (erlaubt, D46/D47). Erfasst werden Aufgabe, Anhänge
  und eigene Abgabe (`my-submission/`). Danach kommen Bewertung und Feedback-Text nur aus der
  Bewertungsübersicht `grade/report/user/index.php?id=<course>` (Bewertung im Manifest, sichtbar in
  `instructions.md` und `grades.md`; Feedback in `feedback.md`, §4), die veraltete Endnoten neu berechnen darf (D43). Kein korrigiertes PDF,
  keine Feedback-Dateien, nichts in `submissions/`.
- **Erhalt (D40):** Exportierte Reviews, Bewertungen, Feedback und eigene Abgaben bleiben
  bis zur Kurslöschung nach §5.4, auch wenn PANDA sie nicht mehr zeigt. Eine geänderte
  Quelle überschreibt den Export. Abgabekommentare werden nicht exportiert.
- **Nebenwirkungen (D44–D46, request-policy.md §3.5):** Workshops werden nicht abgerufen,
  weil der Abruf den Kurs für alle ändern kann; ihre Anleitung und Dateien fehlen.

## 4. Ablage

**Nachtrag 2026-11-04 (Paket 4, D69, D81–D93):** Dieser Abschnitt beschreibt das Layout ab der Umsetzung
von Paket 4. Bis dahin gilt das bisherige Layout mit ID-Suffixen; alte Namen und die Zuordnung alt → neu
stehen nur im [Plan readability](plans/readability.md) §3. Namen in Ablage und `state/` sind englisch (D68),
Beschriftungen in erzeugten Markdown-Dateien deutsch (D89).

```
data/<semester>/                            z. B. WS2026-27, SS2027
  general/events.json  timetable.json       Semester, Regeln, PAUL-Prüfungen; PAUL-Sitzungen
  <kursname>/
    instructions.md  events.json  events.md  grades.md
    announcements/<datum> <titel>.md  [<datum> <titel>/<anhänge>]
    NN <abschnitt>/[NN <unterabschnitt>/]
      NN <aktivität>/  [instructions.md]  <dateien>  [<aktivität>.mp4]
        [review__a<attemptid>.md]  [feedback.md  my-submission/]
data/unassigned/<kursname>/                 ohne sichere Semesterzuordnung (§5.4)
submissions/<semester>/<kursname>/<aktivität>/   neue Abgabeordner; vorhandene behalten ihren Namen
logs/  state/                               state/state.json mit Manifest
```

- **Namen** (D81, D83): ohne Quell-ID. Kurse heißen nach ihrem Namen ohne LV-Nummer am Anfang und ohne Sprachzusatz wie
  „(in English)“ am Ende, ersatzweise nach dem Kurznamen (D93); Abschnitte und Aktivitäten `NN <titel>`
  (`NN` = Position), Ankündigungen `<datum> <titel>.md` mit gleichnamigem Anhangordner (Datum der ersten Nachricht, Europe/Berlin), ViMP- und
  YouTube-Videos nach ihrer Aktivität (sonst Abschnitt bzw. Ankündigung) mit Endung `.mp4`. Jedes Segment ist
  auf Windows, Android, Linux und Mac gültig: `<`, `>`, `:`, `"`, `|`, `?`, `*`, `/`, `\` ersetzt oder
  entfernt, keine Windows-reservierten Namen (CON, PRN, AUX, NUL, COM1–9, LPT1–9 und Varianten), kein Punkt oder
  Leerzeichen am Ende, NFC, höchstens 120 Byte. **Pfadlänge (D90):** relativ zu `data/` bzw. `submissions/`,
  gezählt in UTF-16-Einheiten, ist jeder Dateipfad höchstens 200, jeder Ordnerpfad höchstens 160 und jedes
  Ordnersegment höchstens 64 Einheiten lang; so bleiben unter Windows (259 je Datei, 247 je Ordner) 58 Einheiten
  für den Syncthing-Ordner auf dem Gerät. Längere Namen kürzt der Lauf von oben nach unten auf Anfang + `~` +
  8 Hex von SHA-256 über den vollen Namen + Endung, mit einer Reserve je tieferer PANDA-Ebene; das Ergebnis hängt
  nur vom eigenen Namen und vom Elternpfad ab. Vorhandene Abgabeordner bleiben unverändert. Geschwister sind auch ohne Unterscheidung von Groß- und
  Kleinschreibung eindeutig: gleichnamige Elemente mit Quell-ID erhalten ` (2)` … in Reihenfolge der ID, Pfade
  anderer Manifest-Einträge gelten als belegt und werden nie übernommen, gleichnamige
  Downloads das bestehende Quellhash-Suffix `~<8 hex>`. Adapterdateinamen und `announcements/` bleiben im
  Zielordner reserviert. PAUL-Dateinamen kommen nie aus der Quelle. Regeln im Detail: Plan readability §5.
- **Manifest** (D82): Abschnitt `manifest` in `state/state.json`. Er ordnet jede Kurs-, Abschnitts-,
  Aktivitäts-, Ankündigungs- und Abgabeordner-ID ihrem Pfad zu und hält Kurs- und Aktivitätsdaten (Name, Art,
  Link, Abgabestatus) sowie jede Zeile der Bewertungsübersicht mit Werten und Feedback, geschlüsselt über ihre
  Posten-ID ohne Nutzer-ID; nichts davon liegt als Maschinendatei in der Ablage. Ein
  Ordner wird über das Manifest gefunden; bei neuem Namen, neuer Reihenfolge (`NN`), anderem Abschnitt oder
  Semester wird er in `data/` verschoben, nicht neu geladen, und alle Pfade in `state/` werden nachgetragen.
  Videos werden über Ordner und Quellpfad gefunden und bei neuem Namen umbenannt; offene Kodieraufträge folgen.
  Unterabschnitte liegen im Elternabschnitt an der Stelle ihrer Aktivität. Ohne State gilt Garantie 6.
- **Lesbare Dateien** (D86): `data/` enthält keine Maschinendateien außer `events.json` und `timetable.json`.
  Eine Aktivität hat höchstens eine `instructions.md` (Titel, Art, Link „In PANDA öffnen“, Fristen aus
  `events.json`, Bewertung, Abgabestatus, Beschreibung ohne PANDA-Bedienelemente wie Abschlussbedingungen). Der
  Kurs hat `instructions.md` (Kursname, Link, Abschnittstexte und Labels), `events.md` (alle Termine aus
  `events.json` als Tabelle) und `grades.md` (Bewertungsübersicht P13 als Tabelle, ohne Menütext; jede nicht mehr
  angezeigte Zeile, auch Kategorien, manuelle und berechnete Aspekte, bleibt samt Feedback nach D40). Keine leeren Markdown-Dateien: Leer ist, was nach Entfernen von
  Leerraum und Überschriften nichts enthält; der erzeugte Rahmen (Titel, Art, Link) zählt nicht. Wird eine
  erzeugte Datei leer, entfernt sie ein vollständiger Lauf des Kurses; `feedback.md` bleibt nach D40. Eine
  Zeile, die nur „[Link entfernt]“ enthielte, entfällt (§7.1 bleibt sonst gleich).
- **Abgabeordner (D33, D87):** Für jedes Assignment legt der Lauf einen leeren Ordner
  `submissions/<semester>/<kursname>/<aktivität>/` an, wenn das Manifest noch keinen kennt; ein gleichnamiger
  vorhandener Ordner wird übernommen, wenn kein anderer Eintrag ihn hält, ein Kurs mit vorhandenem Kursordner erhält die neue Aktivität darin.
  Nichts unter `submissions/` wird je umbenannt, verändert oder gelöscht, auch nicht mit dem Kurs (D13).
- **Umstellung (D85):** Der erste schreibende Lauf der neuen Version stellt einen Bestand mit State-Version 1 vor
  jedem Request in einem Schritt um: Umbenennen und Verschieben in `data/` und `state/`, Umschreiben der Schlüssel,
  Aufbau des Manifests aus den alten Adapterdateien und Suffixen, auch für vorhandene Abgabeordner. Kein
  Neudownload, SHA-256 und Kodieraufträge bleiben gültig. Ein Journal in `state/` macht die Umstellung
  idempotent und nach Abbruch fortsetzbar. `--dry-run` vor der Umstellung und jeder nicht fortsetzbare Fall enden
  mit Exit 4 (`migration_pending` bzw. `migration_failed`) vor jedem Request. Neue Dateien tragen Version 2;
  ältere Versionen lesen sie nicht und scheitern vor jedem Schreiben. Kein automatischer Downgrade. Ablauf:
  Plan readability §8.

### 4.1 `events.json` (auch `timetable.json`)

`{"version": 2, "events": [...]}`. Pflichtfelder je Termin: `id` (§4.2), `source` (`panda`, `paul`, `uni-web`,
`rules`), `subsources` (beitragende Teilquellen, z. B. `panda-ics`, `panda-month-view`, `panda-html`,
`panda-assignment-page`, `paul-ics`, `paul-exams`, `uni-web`, `rules`), `type` (`submission`, `opens`,
`closes`, `cutoff`, `start`, `exam`, `course-event`, `registration`, `deregistration`, `lecture-period`,
`semester`, `other`, `grading-opens`, `grading-closes`, `lecture-free`), `title` (Anzeigetext, kein Schlüssel),
`time` (§4.3), `binding` (`false` nur bei `rules`), `attribution` (`safe` über IDs oder `open`) und `fetched`
(UTC). Optional sind `caveats` (`cutoff-date-unclear`, `id-provisional`), `scope` (bei Regeln `general`,
`faculty-kw`, `teaching-units`), `location` (Raum laut Quelle, z. B. PAUL `LOCATION`), `course`,
`paul_course_number`, `activity`, `related` und `url` (nur nach §7.1). Unbekannte Felder und andere Versionen
werden abgelehnt. `events.json` ist die Schnittstelle für den Kalender; `events.md` ist nur eine Lesefassung.
Das ganze Schema steht in den Notizen §8 (Namen nach Plan readability §3.5).

### 4.2 Termin-Identität

| Herkunft | `id` | bis zur Klärung |
|---|---|---|
| PANDA-Kalender (ICS, Monatsansicht) | `panda:event:<eventid>` | – |
| PANDA-Aktivitätsdaten (HTML) | `panda:cm:<cmid>:<type>` | – |
| PAUL-Sitzung | `paul:session:<UID>` | ein Monat ersetzt den Monat als Ganzes, auch bei instabiler UID richtig (O4) |
| PAUL-Prüfung | `paul:exam:<prüfungs-id>` | `paul:exam:<LV-Nummer>:<Bezeichnung>` mit `caveats: [id-provisional]`, später einmalige Umschlüsselung (O5) |
| Uni-Web, Regel | `uni-web:<semester>:<zeile>`, `rules:<semester>:<regel-id>[:<prüfungs-id>]` | – |

- ICS und Monatsansicht mit gleicher Event-ID sind ein Termin. `type` und `activity`
  kommen aus den Metadaten der Monatsansicht, nie aus dem Anzeigetext; ohne sie gilt
  `other` mit `attribution: open`. Ein HTML-Datum mit gleicher `cmid` und gleichem `type`
  geht im Event auf; weichen die Zeiten ab, gilt das Event, und das Log warnt.
- Kurs ↔ PAUL-LV ist nur bei einem eindeutigen Treffer der LV-Nummer im Kurznamen eines Kurses im Manifest
  `safe` [V, O7]. Termine werden nie über Titel zugeordnet.
- Die Umstellung (§4) bildet alte IDs einmalig und eindeutig auf diese Formen ab (Plan readability §3.6).

### 4.3 Zeitmodell

| `kind` | Felder | Bedeutung |
|---|---|---|
| `time-point` | `start`, optional `end`: ISO 8601 mit Offset, Europe/Berlin | exakte Zeit |
| `date` | `start`, `end`: `YYYY-MM-DD`, `end` inklusive | ganze Tage |
| `unknown` | kein `start`, `raw_text` Pflicht | z. B. `k.Terminbuchung` |

- Uhrzeiten werden nie ergänzt. `raw_text` hält den Anzeigetext der Quelle.
- UTC (PANDA-ICS) wird mit dem Offset des Zeitpunkts umgerechnet. `CampusNetZeit` gilt als
  Europe/Berlin, wenn die `VTIMEZONE` dessen Regeln beschreibt, sonst Fehler. HTML-Zeiten
  gelten nur bei der Profilzeitzone Berlin, sonst `unknown` und Fehler.
- Zeitumstellung: Eine doppelte Ortszeit bekommt den früheren Offset und `ambiguous: true`,
  eine nicht existierende wird `unknown`. PAUL `00:01-23:59` bleibt wie angegeben (O11).

## 5. Synchronisierung

### 5.1 Vollständigkeit und Löschen

- **Bereiche** sind: die Kursliste, jeder Kurs, jede Termin-Teilquelle in ihrem gelesenen
  Intervall, jeder PAUL-Monat, die Prüfungsliste eines Semesters und die Uni-Web-Tabelle.
- **Vollständig gelesen** ist ein Bereich, wenn alle seine Requests erfolgreich waren, jede
  Seite als ihr Typ erkannt wurde, alle Seiten einer Liste gelesen sind und weder H1 noch
  H4 greift (§7.2).
- Gelöscht wird nur in vollständig gelesenen Bereichen, ohne Zurückstellung nach H2/H3,
  und erst, wenn alle Bereiche gelesen sind. Sonst bleibt der Bestand. `--dry-run` zeigt
  alle geplanten Änderungen, ohne sie auszuführen.
- **Ausstehende Videos (Nachtrag 2026-11-03, D58):** Ein Ziel mit offenem
  Kodierauftrag gilt für Löschen und H2/H3 als vorhanden; die alte Fassung bleibt bis zur Übernahme.
  Ein Link, der einen Auftrag erzeugt oder bestätigt, ist erfolgreich gelesen; offene Aufträge machen
  keinen Bereich unvollständig. Verworfene Aufträge (D63) und ein fehlender Kodierdienst wirken nur über den
  Meldebereich `panda:kodierung` (§6). Er ist kein Lesebereich: Er bestimmt Exit-Code und Bericht, hält
  aber kein Löschen auf.

### 5.2 Änderungen und Integrität

- **Geändert** ist eine Quelle, wenn ihr `ETag` sich ändert oder, ohne `ETag`, ihre Größe
  oder `Last-Modified`. Dann wird ohne Verlauf ersetzt. Ohne jede Versionsangabe lädt der
  Lauf jedes Mal und ersetzt nur bei geändertem Inhalt.
- Jeder Lauf prüft jede Datei in `data/` per SHA-256 gegen `state/` und stellt geänderte
  oder gelöschte Dateien aus der Quelle wieder her; Videos über einen Kodierauftrag, also erst nach
  dessen Übernahme (D58).
- Ein Download setzt nie Teile verschiedener Quellversionen zusammen. Die Datei wird erst
  sichtbar, wenn sie vollständig und geprüft ist. Validatoren gelten nur innerhalb derselben
  Quellressource; Teilzustand und Quellcache dürfen bei einem Quellenwechsel nicht weiterverwendet werden.
- **ViMP-Inhaltsidentität (Nachtrag 2026-10-28):** Beim freigegebenen
  V3-Abruf für `vimp/m<cmid>` gilt allein ein anderer eindeutiger Auth-`token`-Wert nicht als
  Inhaltswechsel. Kurs, cmid, Origin, Medienkey/Pfad, `format` und alle anderen Queryunterschiede
  bleiben gebunden (AP-E §2.4, Nachtrag); gesendete URL, Policy und Secretschutz bleiben gleich.
  Überspringen verlangt weiterhin passende Quellvalidatoren, lokalen SHA-256 und Kodiernachweis.
  Alte URI-Digests dürfen nur über die aktuelle vollständige URI zugeordnet werden; sonst ist
  gegebenenfalls einmaliges Laden/Kodieren nötig, auch bei gleicher Größe und `Last-Modified`.
- **ViMP-Kodierausgabe bei identischen Quellbytes (Nachtrag 2026-10-28):** Nach vollständigem,
  geprüftem V3-Neuabruf oder bewiesenem Quellcache darf eine intakte bestätigte Kodierausgabe
  bei gleichem Originalquell-SHA-256 erhalten bleiben, auch nach einem URI-/Validatorwechsel.
  Dafür trägt der Dateieintrag optional `quellinhalt_sha256`; ohne diesen Nachweis keine neue
  Bytevergleichsausnahme. Nach dem Quellenlesen den lokalen Encoded-SHA-256 erneut prüfen.
  Aktuelle Quellenbindung/Validatoren erst nach allen Guards bestätigen, Zielbytes/mtime erhalten.
  Ressourcenidentitäten und deren Cachegrenzen bleiben streng; ein notwendiger Medienbody bleibt
  ein Download. Legacy-/Reader-/Rollbackgrenzen und Commitreihenfolge: AP-E §2.4, Quellinhaltshash.
- **Y3-Redirects (Nachtrag 2026-10-28):** Nur nach dem gebundenen
  Redirectnachweis aus request-policy.md §2.6 folgen. Bei Redirects bindet die Quellidentität
  ursprüngliche und terminale URI einschließlich Query; ein Terminalwechsel erlaubt auch bei gleichem
  ETag kein Zusammensetzen von Teilen. Der Einantwort-Fallback verwirft zuvor alle Probe-Bytes
  (Fallback ersetzt durch den YouTube-Stückabruf, Nachtrag 2026-11-03).
- **YouTube-Stückabruf (Nachtrag 2026-11-03, D61; Vertragsänderung):** Jede Spur kommt nach einem
  Kopf-Request `bytes=0-0` in Range-Stücken zu höchstens 10 MiB, streng nacheinander; nie sind zwei
  Y3-Antworten zugleich offen. Der Einantwort-Fallback entfällt. Ohne starken `ETag` gelten Stücke als
  dieselbe Quellversion, wenn alle an dieselbe signierte Spur-URI desselben `yt-dlp`-Aufrufs gehen, auf
  demselben Redirect-Ziel enden, `Content-Range` exakt den angefragten Bereich mit der `filesize` der
  Extraktion als Gesamtgröße nennt, `Content-Encoding` identity ist und `ETag` und `Last-Modified` des
  Kopfs gleich bleiben; sonst wird die Spur verworfen. Das ersetzt für Y3 die Bindung über einen starken
  `ETag` durch die Bindung an die signierte URI; dass diese im Aufruf dieselben Bytes liefert, ist eine
  Annahme (O20). Requests je Spur: 1 + ⌈Größe / 10 MiB⌉ statt bisher 2 ohne starken `ETag`, nur an
  `*.googlevideo.com`.
  Spuren werden weiter nicht über Läufe fortgesetzt.
- **YouTube-Quellinhalt (Nachtrag 2026-11-03, D61):** Wie ViMP trägt ein bestätigtes YouTube-Video
  `quellinhalt_sha256`, gebildet über alle Spuren. Ergibt ein Neuabruf dieselben Rohbytes, entfällt die
  Kodierung; der Medienabruf bleibt, weil die signierte URI in der Identität steht (F10).
- Videos werden als H.264 gespeichert, CRF 27, Preset nach `VIDEO_PRESET` (Standard `veryslow`, D64), Audio AAC (D12, D20),
  maximal 1280×720 ohne Hochskalieren, mit erhaltenem Seitenverhältnis und geraden Encodermaßen
  (Nutzer: „720p als Zielgrenze“, 2026-10-27, D56), im Container
  MP4 mit `faststart`. Kodiert wird nur im Kodierdienst (D58). `ffmpeg` schreibt in eine Datei im
  Arbeitsspeicher (Obergrenze konfigurierbar, Standard 2 GiB); ihr Inhalt wird vor dem Schreiben auf die
  Platte als MP4 geprüft. Die Registerprüfung dieser Ausgabe entfällt (Vertragsänderung D58, §7.1).
  Die Integrität wird an der kodierten Datei geprüft, Änderungen an der Quellversion
  erkannt. Ein unveränderter Quellvalidator ersetzt keinen fehlenden Kodiernachweis, auch wenn eine
  vorhandene rohe Datei erst später als Video erkannt wird. Audio wird nur kopiert, wenn alle ausgegebenen Tonspuren nachweislich AAC sind;
  andernfalls werden sie in AAC mit 128 kbit/s umgewandelt.
- **Zweistufige Medienverarbeitung (Nachtrag 2026-11-03, D58–D60):** Der Sync lädt jedes neue oder
  geänderte Video nur unverändert nach `state/teile/`, geprüft wie jede Teildatei, und speichert erst
  danach einen dauerhaften Kodierauftrag; er startet nie `ffmpeg`. `data/` erhält nie eine Rohfassung;
  eine vorhandene alte Fassung bleibt, bis der Kodierdienst die neue übernimmt. Der Dienst kodiert
  höchstens ein Video zugleich. Er übernimmt nur, wenn Auftrag und SHA-256 der Rohquelle unter der
  Ablagesperre noch gelten, sonst verwirft er die Ausgabe. Rohdateien eines gespeicherten Auftrags werden
  weder verändert noch gelöscht, solange er auf sie verweist. Kodierung nach allen Downloads im Lauf
  (bisher AP-E E-5) entfällt. Nach einem Kodierfehler verwirft der Dienst Auftrag und Rohdateien; die alte
  Fassung bleibt, und der nächste Sync lädt das Original neu (D63). State, Sperren, Fehlerklassen:
  [Plan Medien-zweistufig](plans/Medien-zweistufig.md) §4–§7.
- **Kodier-Settings (Nachtrag 2026-11-03, D64; Vertragsänderung zu D12):** `VIDEO_PRESET` (`veryslow` oder
  `medium`) wählt das x264-Preset, `VIDEO_THREADS` (`auto` oder `1`) die Threads; `1` begrenzt Dekoder,
  Filter und Encoder auf je einen Thread. Ohne Wert gelten `veryslow` und `auto`, also der bisherige
  Aufruf. Der Kodierdienst liest beide beim Start; sie gelten für jede danach begonnene Kodierung.
  Der Kodiernachweis (`kodiert`, `quellinhalt_sha256`) enthält keine Kodiereinstellung: Ein Wechsel kodiert
  vorhandene Videos nicht neu, der Quellinhalt-Skip (E2, E8) bleibt unverändert. Offene Aufträge und ein
  durch den Neustart abgebrochener Versuch werden mit dem neuen Wert kodiert. Die Ablage kann daher
  Videos beider Presets enthalten. CRF, 720p-Grenze, Audioregel und `faststart` bleiben fest.

### 5.3 Termine: Abdeckung

- `state/` führt je Teilquelle getrennt die **Abrufzeit** und das **abgedeckte
  Ereignisintervall**. Das PANDA-ICS (`preset_what=all` bis O1) deckt −5 bis +365 Tage ab.
- Die PANDA-Monatsansicht liest jeder Lauf ab dem Monat der letzten erfolgreichen
  Abrufzeit (Erstlauf: Beginn des aktuellen Semesters) bis zum Monat am Ende des
  ICS-Fensters, etwa 13 Monate in einem Batch. So werden angebrochene Monate erneut
  gelesen, und jedes ICS-Event bekommt seine Metadaten.
- PANDA-HTML deckt alle Aktivitätsdaten der Kursseite ab, ohne Zeitfenster.
- Ein Termin wird nur gelöscht, wenn sein Zeitpunkt in einem Intervall liegt, das dieser
  Lauf vollständig gelesen hat, und keine Teilquelle ihn dort liefert. Fällt er nur aus
  dem ICS-Fenster, wird er nicht gelöscht.
- PAUL: Jeder Lauf exportiert die Monate vom aktuellen bis zum Semesterende, und jeder
  ersetzt den lokalen Monat; vergangene Monate bleiben bis zur Semesterlöschung. Prüfungen
  kommen für das aktuelle und jedes angebotene spätere Semester.
- Semestergrenzen kommen aus Uni-Web, sonst gilt WS = Oktober bis März, SS = April bis September.

### 5.4 Semester und Aufbewahrung

**Zuordnung** in dieser Reihenfolge: `semester` in `config/kurse.yaml` → Semesterkürzel im
Kurznamen (beobachtet `.WS2627`; Form für das SS offen, O7) → `startdate` in einem bekannten
Semester. Ohne Treffer kommt der Kurs nach `unzugeordnet/`. Die Zuordnung wird jeden Lauf neu
bestimmt; ändert sie sich, wird der Ordner verschoben.

**Entscheidung je Kurs.** Die erste zutreffende Zeile gilt; `submissions/` ist nie betroffen.

| # | Bedingung | Ergebnis |
|---|---|---|
| 1 | Kursliste dieses Laufs unvollständig | nichts löschen; bekannte Kurse wie bisher |
| 1a | Lehrenden- oder Tutorrolle, oder Rolle unklar (§3.2) | nicht synchronisieren, nicht löschen; Meldung im Log |
| 2 | `behalten_bis` ≥ heute in `config/kurse.yaml` | behalten; synchronisieren, solange er in der Kursliste steht, sonst unverändert lassen |
| 3 | in der Kursliste als `inprogress` | synchronisieren, nicht löschen |
| 4 | in der Kursliste, Semester aktuell oder später | synchronisieren |
| 5 | in `unzugeordnet/` | synchronisieren, solange er in der Kursliste steht; nie automatisch löschen |
| 6 | sicher einem älteren Semester zugeordnet oder aus der Kursliste verschwunden | nicht mehr abrufen; in `data/` löschen |

## 6. Betrieb

- **Namen der Außenverträge (Nachtrag 2026-11-04, D68, D75–D80; Paket 2b):** Env-Variablen,
  CLI-Optionen, Compose-Namen und Containerpfade, Log-Felder und -Werte, F-Bericht, Fehlercodes und
  Hilfetexte heißen englisch; Zuordnung und Umstieg in [Plan english-contracts](plans/english-contracts.md)
  §3 und §5. Namen: `PANDA_SOURCE`, `PANDA_COURSE`,
  `PANDA_RUN_ID`, `PANDA_CREDENTIALS_FILE`, `PANDA_CREDENTIALS_FORMAT` (`file` \| `operator-env`);
  `--source`, `--course`, `--report`; Volume `submissions` unter `/srv/panda/submissions` (Wurzelordner
  `submissions/`), Secret `uni_credentials`, Config `deadline_rules` aus `config/deadline-rules.yaml`,
  Dienstlog `logs/encoding-<UTC>.log`; Zugangsdatei mit `user=…`/`password=…`. Unverändert bleiben
  `IMT_USER`, `IMT_PASS`, `PANDA_DRY_RUN`, `PANDA_VIDEO_MAX_MIB`, `PANDA_ROOT`, `SYNC_UID`, `SYNC_GID`,
  `VIDEO_PRESET`, `VIDEO_THREADS`, `--dry-run`, Quellnamen, Regel-IDs, Dienste und Einstiege. Namen unter
  `state/`, Ablage-Inhalte und `termine.json` folgen mit Paket 4 (D76).
  **Kein Übergang:** Alte Namen werden nicht gelesen. Fail-closed (D77): Nicht leere alte
  Auswahlvariablen in der `.env` beenden den Compose-Start vor jeder Arbeit mit Exit 4 (`env_renamed`, ohne
  Wert); ein Eintrag mit dem alten Namen des Abgabe-Wurzelordners beendet den Sync vor Sperre, Log und
  Requests mit Exit 4 (`directory_renamed`); alte CLI-Optionen und eine Zugangsdatei mit den alten
  Zeilennamen scheitern mit Exit 4 wie jeder ungültige Aufruf. Die alten Namen stehen nur im Plan (§3,
  §4.2) und in `decisions.md`. Alte Logs bleiben unverändert und werden vom F-Bericht nicht ausgewertet;
  ein Dienststand mit alten Fehlercodes wird neu angelegt (D78). Der Umstieg des Operators (`.env`, eigenes
  Override, Aufrufe, Reihenfolge beim Start) steht im Plan §5; das README verweist darauf.
- Standardstart (D57, D59): `template.env` mit dem Editor als lokale ignorierte `.env` kopieren,
  dort konfigurieren, dann `docker compose up -d`. Voraussetzungen sind Docker mit Compose
  (geprüfte Basis v5.6.1) und ein Editor. Build und Speicherinitialisierung laufen über
  Compose; uv, Python, Hostskripte und ein separater Build sind keine Betriebsvoraussetzung.
  Der Sync bleibt ein One-shot-Job ohne automatischen Neustart; Zeitplan folgt erst in AP G.
  Weitere Läufe: `docker compose run --rm sync` oder erneut `docker compose up -d`. Weil der
  Kodierdienst dauerhaft läuft, endet `docker compose up` im Vordergrund nicht mehr von selbst (D59).
- **Kodierdienst (Nachtrag 2026-11-03, D58–D60):** eigener Compose-Dienst `encode-videos` aus demselben
  Image mit Einstieg `encode-videos` und `restart: unless-stopped`. Er läuft mit `network_mode: none`,
  nicht-root mit der UID/GID des Syncs, mit schreibgeschütztem Root-Dateisystem und ohne Capabilities;
  ohne Secret, `.env`-Mount, `env_file` und Regeldatei. Nur `PANDA_VIDEO_MAX_MIB`, `VIDEO_PRESET` und
  `VIDEO_THREADS` kommen einzeln ins Environment (D64); der Sync erhält die beiden `VIDEO_*`-Werte nicht. Er sieht `data/`, `logs/` und `state/`, nie `submissions/`. Er fragt in festem Takt ab, kodiert
  streng nacheinander und schreibt `state.json` nur unter der Ablagesperre `state/.sperre`; eine zweite
  Instanz wartet. SIGTERM durch Stop beendet `ffmpeg`, der Auftrag bleibt offen und zählt nicht. Fehler
  nach D63: Meldet `ffmpeg` selbst einen Fehler (Exit ≠ 0, Timeout, `video_too_large`, MP4-Prüfung,
  abgelehnter Aufruf), verwirft der Dienst Auftrag und Rohdateien, die alte Endfassung bleibt, und der
  nächste Sync lädt das Original neu und reiht wieder ein (höchstens ein Versuch je Sync). Unterbrechungen
  (fremdes Signal/OOM, Absturz, Stromausfall, Neustart) versucht er sofort erneut, nach drei Fehlschlägen
  in Folge wie zuvor. I/O- und Übernahmefehler wiederholt er mit Abstand bis 60 min, nach drei
  Fehlschlägen ebenso. Es gibt keine Sperre und keinen Entsperrbefehl. Ein dauerhaft scheiternder Start erscheint
  als `Restarting` (Neustart mit Backoff bis 1 min), ohne neue Logdatei je Versuch
  ([Plan](plans/Medien-zweistufig.md) §5–§6, §9).
- **Pilot vor Gesamtstart:** Für den Pilot nur `docker compose up -d encode-videos` starten; der
  Gesamtstart `docker compose up -d` startet auch den Sync im Umfang der `.env` und folgt erst nach
  erfolgreichem Pilot (§8 Live).
- Jeder `panda-sync`-Lauf (auch `--dry-run` und der F-Kindlauf) hält die Ablagesperre exklusiv vom Start
  bis zum Ende; ein zweiter Sync läuft nie parallel. Der Kodierdienst nimmt sie nur für eine Übernahme
  und hält einen Sync höchstens so lange auf.
- Die Vorlage enthält `IMT_USER`, `IMT_PASS`, `PANDA_SOURCE` (leer = alle), `PANDA_COURSE`
  (leer = keine Auswahl), `PANDA_DRY_RUN` (`true`/`false`, Standard `false`),
  `PANDA_VIDEO_MAX_MIB` (Standard `2048`), `VIDEO_PRESET` (Standard `veryslow`), `VIDEO_THREADS`
  (Standard `auto`) und die optionalen `SYNC_UID`/`SYNC_GID`
  (Standard `1000:1000`). Kurswahl erfordert `panda` und eine positive numerische ID.
  `VIDEO_PRESET` und `VIDEO_THREADS` erhält nur der Kodierdienst im Environment und prüft sie beim
  Start: leer oder fehlend gilt der Standard; jeder andere als die genannten Werte (exakt, klein geschrieben) beendet ihn vor dem Log mit
  Exit 4, ohne den Wert auszugeben (`Restarting` wie bei `PANDA_VIDEO_MAX_MIB`). Eine Änderung wirkt mit
  dem nächsten `docker compose up -d`, das den Dienst neu erstellt.
  Ungültige Auswahl, Boolean-, Speicher- oder Identitätswerte werden im Compose-Startadapter
  vor Requests abgewiesen. Die Speichergrenze wird auch bei expliziten CLI-Argumenten und
  im F-Kindprozess vor Requests geprüft, unabhängig von der Übernahme der `.env`-Auswahl.
  `--dry-run` bleibt ein Netzlauf. Explizite CLI-Argumente ersetzen die Auswahl aus `.env`;
  der direkte Aufruf bleibt `panda-sync [--source panda|paul|uni-web] [--course <courseid>] [--dry-run]`.
  `docker compose run --rm sync [Argumente]` nutzt denselben CLI-Pfad.
  Der gezielte PANDA-Pilot verwendet `--source panda --course <courseid>`: genau eine positive
  numerische ID, nur mit expliziter PANDA-Quelle. Erst nach vollständiger Kursinventur wird
  ausgewählt, vor Rollen-, Inhalts- und Medienabrufen. Unbekannte ID oder unvollständige
  Inventur → Exit 1 ohne Kursabruf; ungültiger Aufruf → Exit 4 vor Requests.
  Ohne Auswahl bleibt der Gesamtlauf erhalten. Kursinventur und Kalender bleiben global;
  die vollständige eindeutige Kurznamenzuordnung verhindert fremde Kursausgaben. Echte
  allgemeine Termine bleiben möglich. Ein Pilot belegt nur die ausgewählten Kursbereiche,
  keine Vollständigkeit aller Kurse und keine Löschfreigabe. Der globale Monatskalender-
  Abrufstand bleibt im ausgewählten Pilot unverändert, damit spätere Gesamtläufe fremde
  Kurstermine nachlesen.
- Die lokale `.env` wird als Datei-Secret schreibgeschützt eingebunden. Der Zugangslader
  liest nur die beiden IMT-Einträge als Daten, ohne Shellausführung oder Variablenauflösung.
  Beide Werte stehen einzeilig in doppelten Anführungszeichen: `\\` bedeutet Backslash,
  `\"` ein doppeltes Anführungszeichen und `$$` ein Dollarzeichen; `#` und einfache
  Anführungszeichen bleiben literal. Andere Escapeformen, einzelne Dollarzeichen,
  fehlende/doppelte IMT-Einträge, Zeilenumbrüche oder ungültige Werte werden vor Requests
  abgewiesen. Die Vorlage erklärt diese begrenzte Grammatik. Zugangsdaten gelangen weder
  in Container-Environment, Argumente, Buildkontext noch Image; die gesamte `.env` wird
  niemals als `env_file` an den Container weitergegeben. Der bisherige direkte CLI-Weg
  mit `PANDA_CREDENTIALS_FILE` und `user=…`/`password=…` bleibt unterstützt.
  Der Operator schützt seine `.env` und deren Sicherungen; Agenten prüfen keine echten Werte.
  Fehlende `.env` ist ein Compose-Startfehler. Aufgelöste Compose-Environment-Ausgaben
  und rohe Compose-Diagnosen sind keine freigegebenen Berichte.
- `data/`, `submissions/`, `logs/` und `state/` bleiben unter ihren bisherigen Containerpfaden
  persistent und consumer-unabhängig, standardmäßig in vier benannten Volumes. Nur der
  netzlose Initialisierungsjob läuft als root und richtet frische Volume-Wurzeln mit Modus
  `0750` für die Runtime-UID/GID ein; keine rekursive Rechteänderung. Der Sync bleibt
  nicht-root mit schreibgeschütztem Root-Dateisystem und ohne Capabilities. Falsche Rechte
  werden vor Requests gemeldet. Die UID/GID muss auch das nur gelesene Datei-Secret lesen
  können; bei restriktiver `.env` eines anderen Hostnutzers sind die beiden Werte anzupassen.
  `config/deadline-rules.yaml` kommt als schreibgeschützte Compose-Config aus dem Checkout.
- Vorhandene Hostbestände werden weder importiert noch umgeownt. Für deren Weiterverwendung
  wählt der Operator vor dem ersten neuen Start `compose.bind.yaml` zusätzlich zur Basisdatei
  über `COMPOSE_FILE=compose.yaml:compose.bind.yaml` in `.env`. Das Override bindet die vier
  vorhandenen Verzeichnisse mit `create_host_path: false` in den Sync und `data/`, `logs/` und
  `state/` in den Kodierdienst ein; der root-Job sieht sie nicht. Wer eine eigene Kopie des Overrides
  nutzt, ergänzt den Kodierdienst ebenso; fehlt er dort, meldet der Sync `encoding_service_missing`.
  Ohne dieses Opt-in verwenden neue Deployments benannte Volumes.
  Ein weiterer `up` bzw. ein Rebuild verwendet dieselben Volumes; kein Löschen mit `down -v`.
- Exit-Codes: `0` = alle Bereiche vollständig; `1` = Fehler oder ein Bereich
  unvollständig; `2` = vollständig, aber Löschungen nach H2/H3 zurückgestellt.
  `4` = Lauf nicht startbar, bevor ein Request rausgeht: ungültiger Aufruf, fehlende oder
  zu kurze Zugangsdaten, nicht vorbereitete oder nicht beschreibbare Verzeichnisse (D48),
  ab dem Nachtrag 2026-11-03 auch eine länger als 10 min belegte Ablagesperre (`storage_blocked`;
  Vertragsänderung: Exit 4 nach 10 min Sperrwartezeit), außerdem umbenannte Env-Variablen
  (`env_renamed`) und ein Abgabe-Wurzelordner unter altem Namen (`directory_renamed`, D77).
  `130` bzw. `143` = Lauf durch SIGINT bzw. SIGTERM abgebrochen (128 + Signalnummer, D72): Der Sync
  beendet sich geordnet, schreibt `run_aborted` und `run_end` ins Log, vermerkt den Lauf nicht in
  `state/` und löscht nichts. Kommt das Signal vor dem Öffnen des Logs (Verzeichnisprüfung, Warten auf die
  Ablagesperre), steht die Zeile nur auf stderr. Weitere Signale während des Beendens werden ignoriert,
  ebenso ein Signal nach Beginn des regulären Laufabschlusses (Vermerk und `run_end`).
  Dies sind Prozesscodes; der Compose-Client bei `up` hat eine eigene Exit-Semantik.
  Der Bereich `panda:kodierung` ist unvollständig (Exit 1), wenn ein noch nicht gemeldeter verworfener
  Auftrag eines Kurses dieses Laufs vorliegt (D63, mit Kurs/cmid im Bericht; Gemeldet-Marke je Kurs in
  `state.json`, die nur PANDA-Läufe für ihre ausgewerteten Kurse setzen), oder bei offenem
  Auftrag ohne aktiven Kodierdienst (`encoding_service_missing`, `encoding_service_silent`). Derselbe Lauf hat das
  Original schon neu eingereiht; gelingt die Kodierung, endet der nächste Lauf wieder mit 0. Offene
  Aufträge bei aktivem Dienst und Wiederholungsmeldungen ändern den Exit-Code nicht.
- **Build-Kennung (Nachtrag 2026-11-03, D65):** Das Image trägt die Paketversion und den Commit des
  Builds. `.dockerignore` lässt aus `.git/` nur `HEAD`, `refs/` und `packed-refs` zu; eine eigene
  Build-Stage liest daraus ohne git-Binary den Commit und gibt nur ihn an das Runtime-Image weiter, nie
  Ref-Namen oder `.git`-Dateien. Ist er nicht ermittelbar (Worktree mit `.git` als Datei, fehlender oder
  ungültiger Ref), steht dort `unknown`; der Build scheitert daran nie. Ungespeicherte Änderungen sind nicht
  erkennbar (akzeptiert). `run_start` und `service_start` loggen `version` und `commit`; der F-Bericht
  übernimmt beide aus `run_start`.
- Der F-Einstieg läuft im Image: `docker compose run --rm --entrypoint panda-live-check sync
  --source panda --course <courseid>`. Er startet genau einen Quelllauf als Kindprozess über
  `panda-start` mit expliziten CLI-Argumenten und dessen früher RAM-Prüfung, ohne Docker im
  Container. PAUL und Uni-Web laufen jeweils mit `--source paul` bzw.
  `--source uni-web`, ohne Kursargument. Kein automatischer Neustart oder weiterer Login.
  Für `--report <logdatei>` ein vorhandenes Image voraussetzen und zusätzlich
  `--no-deps --pull never` verwenden: ausschließlich vorhandenes Volume-Log auswerten,
  ohne Build, Pull, Initialisierung, Quelllauf oder Zugangsladung. Der `.env`-Mount
  allein lädt keine Zugangsdaten. Hilfe im gebauten Image ist auch ohne `.env` und Mounts
  über `docker run --rm panda-sync:local --help` verfügbar. Host-uv/Python entfällt.
  Ein konkreter Liveauftrag und die Secretbereitstellung durch den Operator bleiben nötig.
- Der Bericht enthält nur feste Quellen-/Bereichstypen, Zustände/Fehlercodes, numerische
  IDs und Zähler: Requests je Regel, alle Ablehnungen (auch ohne Regel), erfolgreiche
  ffmpeg-Aufrufe/-Dauern und tatsächlich bestätigte Mediendateien. Seit D58 nennt er zusätzlich
  ausstehende Videos je Kurs und den Kodierstand (offen, verworfen, Dienst); sein ffmpeg-Zähler bleibt
  dann 0, weil `ffmpeg` nur im Kodierdienst läuft (Belege im Dienstlog, §7.1). Wandzeit stammt aus
  den Logzeitstempeln; Bodytransfer und RAM-Spitze bleiben ohne Messung `not_measured`.
  Bereichsabschlüsse nutzen die vorhandene typisierte Log-Positivliste; Namen werden vor
  dem Loggen klassifiziert. Der Einstieg korreliert ein neues Log mit der ausschließlich
  für diesen Container erzeugten `PANDA_RUN_ID` (16 kleine Hexziffern, ungeprüft → Exit 4).
  Pflichtfelder/Quellregelzugehörigkeit und ein fester Abschluss mit tatsächlichen
  Request-/Ablehnungszahlen sichern den Gegenabgleich. `chain_ended` und
  `destination_read_only` sind geprüfte Nicht-Requests. Fehlende/ungültige Belege bleiben
  unvollständig; rohe externe Ausgabe wird verworfen.
  Quellfehler-/Signalstatus bleibt erhalten, fehlender Beleg macht Quellerfolg zu Exit 1.
  Der Bericht darf an Agenten gehen und bleibt lokal unversioniert. UI-/Geräteabnahme und
  private Hash-/Reparaturproben werden weiterhin durch den Operator nach AP F geführt.

## 7. Secrets, Logs und Health

### 7.1 Secret-Vertrag

- Vom Lauf geladene Auth-Daten bleiben im Speicher; die lokale Operator-Eingabe nach §6
  wird nur gelesen. Es gibt keinen Cookie-Jar auf der Platte,
  keinen HTTP-Cache und keine Secrets in Argumenten von Unterprozessen.
- Logs (je Lauf `logs/<zeitstempel>.log`, JSON Lines, jeder gesendete und abgelehnte
  Request mit Regel-ID), `state/` und Konsolenausgabe enthalten nur Felder einer festen
  Positivliste (Notizen §4; Namen in §7.3). Für Fehler gibt es dort `location`, die Code-Stelle. Der Kodierdienst
  schreibt je Dienststart `logs/encoding-<zeitstempel>.log` mit derselben Positivliste; Warteschlange
  `kodierung` und Dienststand `state/kodierdienst.json` haben eigene Allowlists ([Plan
  Medien-zweistufig](plans/Medien-zweistufig.md) §4, §6.4).
- Nie darin: URLs mit Query, Header, Bodies, Antworttexte, rohe Fehlertexte von
  Bibliotheken, Ausgaben von Unterprozessen.
- **Diagnose (Nachtrag 2026-11-03, D66, D72, D74):** Die Positivliste wächst nur um Felder mit festen
  Wertemengen: `version`, `commit` (40 oder 64 kleine Hex oder `unknown`), `video_preset`, `video_threads`
  und `file_class`. `download_reply` trägt in `comparison` immer eine Ursachenklasse (`status`,
  `redirect`, `login_redirect`, `encoding`, `html_type`, `moodle_page`, `rule`); den HTTP-Status trägt
  die Requestzeile desselben Requests, `Location` wird nie geloggt. Ein `OSError` ergibt `os_error` mit
  errno-Klasse in `comparison`, nie mehr den Fallback `download_reply`. Jede Fehlerzeile eines Medienlinks
  mit bekanntem Ziel trägt `file_class`, eine Klasse der Dateiendung, nie den Namen. Absichtliche
  Überspringungen (Tests nach D42, Workshops nach D44, Kurse mit belegter Lehrendenrolle nach D54) stehen als
  Stufe `info` ohne `error`, der Grund steht in `comparison`. Ein Abbruch per Signal schreibt `run_aborted`
  (Stufe `warning`, `error=run_aborted`, `comparison=sigterm|sigint`) und `run_end` mit 143 bzw. 130.
  Werte und Listen: [Plan ops-diagnostics](plans/ops-diagnostics.md) §4.
- **Jeder ausgegebene Link** (JSON und Markdown): Links auf `*.uni-paderborn.de` und `*.upb.de`
  werden nur kanonisch neu gebildet, nämlich PANDA `course/view.php?id=<n>`,
  `mod/<typ>/view.php?id=<n>`, `mod/forum/discuss.php?d=<n>`, `pluginfile.php/…` ohne Query
  oder ein relativer Pfad zur geladenen Datei. Alle anderen Links dorthin, auch PAUL und ViMP,
  werden zu „[Link entfernt]“. Links auf andere Hosts bleiben, außer sie enthalten ein Secret.
- **Kodierdienst (Nachtrag 2026-11-03; Vertragsänderung D58):** Der Dienst kennt kein Laufsecret, hat
  kein Netz und ein leeres `SecretRegister`. Für seine Ausgaben entfallen deshalb die Registerprüfung der
  kodierten Datei vor `data/`, die des neuen Dateieintrags und die zweite Linie für sein Log und seinen
  Dienststand. Secretfrei bleiben sie, weil jedes Rohbyte beim Download und bei jeder
  Cache-Wiederverwendung unter dem vollständigen Register des Laufs geprüft wird (Pflicht, ein Treffer
  verhindert den Auftrag), der Dienst nur diese Rohdateien, Felder aus `state/` und eigene Zahlen und
  Hashes verarbeitet, `ffmpeg` ohne Netz und Secretzugang nur Bitströme und Containerdaten umsetzt und
  Log und State nur Felder der Positivliste annehmen. Restrisiko: ein Secret in Quellmetadaten in einer
  vom Prüfer nicht erkannten Kodierung, das `ffmpeg` in eine erkannte umsetzt; vom Nutzer am 2026-11-03
  bewusst akzeptiert, die Härtung `-map_metadata -1` abgelehnt.

### 7.2 Health-Check

Er läuft vor dem Löschen und vergleicht je Quelle mit deren letztem erfolgreichen Lauf.
Kennzahlen: Kurse; je Kurs Abschnitte, Aktivitäten, Dateien, Ankündigungen; Termine je
Teilquelle; PAUL-Prüfungen und Sitzungen je Monat; Uni-Web-Zeilen.

| Regel | Bedingung | Folge |
|---|---|---|
| H1 | Seite nicht als ihr Typ erkannt, Login- oder Fehlerseite, ungültiges ICS | Bereich unvollständig; Exit 1 |
| H2 | Kennzahl sinkt um ≥ 50 % und um ≥ 3 | Löschungen im Bereich zurückgestellt; Exit 2 |
| H3 | Kennzahl fällt von > 0 auf 0 | wie H2 |
| H4 | > 10 % der Requests einer Quelle scheitern (mindestens 3) | alle Bereiche der Quelle unvollständig; Exit 1 |

- Bestätigt der nächste vollständige Lauf den Bestand, wird die zurückgestellte Löschung
  ausgeführt. **Legitimer Nullbestand:** Die Seite ist als ihr Typ erkannt und ausdrücklich
  leer. Das ist kein H1-Fall; der Übergang von > 0 auf 0 fällt aber unter H3.
- **Erstlauf:** Es gelten nur H1, H4 und ein Mindestbestand (PANDA ≥ 1 Kurs, Uni-Web
  ≥ 1 Semesterzeile). Der Erstlauf löscht nichts.
- **Ausstehende Videos (D58):** Ziele offener Kodieraufträge zählen bei der Kennzahl
  Dateien als vorhanden; ein offener Auftrag löst weder H2 noch H3 aus (§5.1).
- **H1 bei Dateien aus P7 (Nachtrag 2026-11-03, D67, D73; Vertragsänderung):** Eine HTML-Antwort aus
  `pluginfile.php` ist nicht mehr per se eine Login- oder Fehlerseite. Login- und Fehlerseiten erkennt der
  Lauf an der Umleitung (nie gefolgt; auf `/login/` → `login_redirect`), am Status (≠ 200/206 →
  `status`; Moodle 4.5 sendet Fehlerseiten mit 404, 403 oder 407) und am Inhalt. HTML wird nur als Datei
  übernommen, wenn alle Bedingungen gelten: direkte P7-Antwort 200/206 ohne Umleitung, `Content-Encoding`
  identity, Dateiendung `.html`, `.htm` oder `.xhtml` (Schreibweise egal), und die vollständig geladene
  Datei enthält kein Merkmal einer Moodle-Seite (Liste im Plan §4.4). Die Inhaltsprüfung gilt für jede P7-Datei mit dieser
  Endung, auch ohne HTML-Content-Type. Sonst: Datei nicht sichtbar, alte Datei und State-Eintrag
  unverändert, Kursbereich unvollständig (H1), `download_reply` mit `html_type` bzw. `moodle_page`.
  HTML aus V3, Y3 oder nach einer Umleitung bleibt immer abgelehnt. Request-Policy (P7 unverändert, keine
  Umleitung gefolgt) und Secretprüfung (jedes Byte durch den Prüfer des Laufregisters) bleiben gleich;
  heruntergeladene HTML-Dateien werden wie PDFs nicht umgeschrieben (die Linkregel aus §7.1 gilt für
  erzeugtes JSON und Markdown). Restrisiko: eine Moodle-Seite ohne jedes Merkmal mit HTML-Endung würde als
  Datei gespeichert.

### 7.3 Namensverträge (Nachtrag 2026-11-04, D68, D75–D79; Paket 2b)

Ein Test vergleicht die erste Spalte der Positivliste, die Stufen,
die Codes des Fehlerkatalogs und die Schlüssel des F-Berichts mit dem Code ([Plan
english-contracts](plans/english-contracts.md) EC4); Paket 3 ergänzt seine Felder und Codes hier.

**Positivliste** (Reihenfolge in JSON und Kompaktzeile):

| Feld | Wert |
|---|---|
| `time` | UTC-Zeitstempel |
| `run` | 16 kleine Hexziffern |
| `level` | Stufe (unten) |
| `source` | `panda`, `paul`, `uni-web` |
| `step` | Bezeichner `[a-z][a-z0-9_]{0,39}` |
| `rule` | Regel-ID der Request-Policy |
| `method` | HTTP-Methode |
| `host` | bekannter Host der Policy |
| `ids` | höchstens 50 nichtnegative Ganzzahlen |
| `status` | HTTP-Status 100–599 |
| `duration_ms` | nichtnegative Ganzzahl |
| `bytes` | nichtnegative Ganzzahl |
| `error` | Code aus dem Fehlerkatalog |
| `location` | `modul:funktion` |
| `metric` | Bezeichner |
| `value` | Zahl |
| `comparison` | Bezeichner |
| `count` | nichtnegative Ganzzahl |
| `version` | Paketversion `[0-9A-Za-z][0-9A-Za-z.+!-]{0,39}` oder `unknown` (D65) |
| `commit` | 40 oder 64 kleine Hexziffern oder `unknown` (D65) |
| `video_preset` | `veryslow`, `medium` (Kodierdienst, D64) |
| `video_threads` | `auto`, `1` (Kodierdienst, D64) |
| `file_class` | Klasse der Dateiendung: `pdf`, `html`, `text`, `office`, `image`, `video`, `audio`, `archive`, `code`, `none`, `other` (D74) |

**Stufen:** `info`, `warning`, `error`. Kompaktzeile auf stderr:
`[panda-sync][INFO|WARN|ERROR] field=value …` ohne `time`, `run` und `level`.

**Fehlerkatalog** (114 Codes):

| Gruppe | Codes |
|---|---|
| Lauf und Aufruf | `credentials_missing`, `invalid_call`, `not_implemented`, `internal_error`, `directory_missing`, `directory_not_writable`, `directory_not_readable`, `run_halted`, `run_aborted`, `login_failed`, `password_expired`, `forum_preference`, `env_renamed`, `directory_renamed` |
| Log und Secrets | `secret_filtered`, `secret_in_output`, `secret_too_short`, `log_field_inadmissible`, `library_log`, `python_warning` |
| Policy, allgemeine Regeln | `policy_url`, `policy_schema`, `policy_port`, `policy_host`, `policy_method`, `policy_path`, `policy_no_rule`, `policy_forbidden`, `parameter_unknown`, `parameter_duplicate`, `parameter_missing`, `parameter_value`, `parameter_conflict`, `sesskey_inadmissible`, `lang_inadmissible`, `body_invalid`, `batch_invalid`, `header_inadmissible` |
| Policy, Bedingungen | `only_as_redirect`, `role_missing`, `course_attribution`, `a1_missing`, `origin_missing`, `login_limit`, `paul_session`, `ytdlp_call_missing`, `blocked_d42`, `blocked_n27`, `blocked_o6` |
| Umleitungen | `redirect_destination_rejected`, `redirect_limit` |
| Netz | `net_timeout`, `net_error`, `response_too_large` |
| Ablage | `submissions_protected`, `path_invalid` |
| Termine | `ics_invalid`, `month_view_unknown`, `timezone_unknown`, `date_unreadable`, `event_label_unknown`, `event_time_deviation`, `event_ambiguous`, `events_inventory_invalid` |
| PAUL, Uni-Web, Fristen | `paul_login_form`, `paul_login_chain`, `paul_page_unknown`, `paul_version`, `paul_month_missing`, `paul_date_unknown`, `paul_exams_unknown`, `paul_exam_id_collision`, `ics_timezone`, `uniweb_table_unknown`, `deadlines_page_unknown`, `rules_check`, `rules_invalid`, `rules_missing`, `rule_reference_missing`, `semester_boundaries_fallback` |
| PANDA | `login_form_unknown`, `password_expiring`, `session_lost`, `page_unrecognized`, `report_incomplete`, `course_unknown`, `course_list_incomplete`, `structure_deviation`, `role_teaching`, `role_unclear`, `grade_unknown`, `submission_unknown`, `announcements_unknown` |
| Medien und Unterprozesse | `download_incomplete`, `download_reply`, `os_error`, `vimp_structure`, `youtube_extraction`, `youtube_no_format`, `youtube_version`, `lock_missing`, `subprocess_blocked`, `ffmpeg_error`, `ffmpeg_timeout`, `video_too_large`, `subprocess_rejected` |
| Zweistufige Medien | `storage_blocked`, `storage_write_error`, `raw_source_changed`, `encoding_crash`, `job_discarded`, `job_retry`, `encoding_service_missing`, `encoding_service_silent` |

**F-Bericht** (JSON auf stdout von `panda-live-check`): `source`, `ids`, `complete`, `areas` (je `type`,
`ids`, `status`, optional `error`), `requests`, `rejected`, `ffmpeg` (`succeeded`, `duration_ms`),
`confirmed_files`, `pending_files` (je `ids`, `count`), `resources` (`body_transfer`, `ram_peak`, ohne
Messung `not_measured`), `errors`, dazu je nach Log `mode` (`dry_run` \| `writing`), `exit_code`,
`wall_time_ms`, `run`, `version` und `commit` (aus der Startzeile des Laufs, D65) und bei PANDA `encoding` (`open`, `discarded`, `service`). Ungültiger Aufruf:
`{"complete": false, "errors": [...]}`.

## 8. Abnahme

Offline gegen Fixtures und lokalen Mock (D28, D29); die Testfälle stehen in den Notizen §5.

| Nr. | Garantie bzw. Ergebnis | nachgewiesen, wenn |
|---|---|---|
| S1 | nur Requests nach Policy | jede Regel positiv und negativ geprüft, auch Redirects, Batches, Parameterkonflikte |
| S2 | keine unerlaubten Präferenzänderungen | die Sperrbedingung blockiert P6 in beiden kritischen Fällen; `mode`, `o`, `userview` und `discuss.php` werden nie gesendet; nur D35- und D45/D46-Merker entstehen |
| S3 | keine Secrets | synthetische Secrets erscheinen in keinem Ausgabekanal, auch nicht kodiert und nicht in Markdown-Links, auch nicht über den Kodierdienst (Log, `state/`, Ablage) |
| S4 | kein Datenverlust | Timeout, Login-Seite, Einbruch und unvollständige Kursliste löschen nichts |
| S5 | YouTube unter Policy | synthetischer Replay-Mock der festen `yt-dlp`-Version: vollständiger Download, alle Requests in Y1–Y3; Cookie-, Fremdhost- und Manifest-Varianten abgelehnt; echter Verkehr nach O12 |
| S6 | Tests und Assignments nur lesend | Testseiten nie (D42); `assign/view.php` nie mit `grades`-Datensatz und nur bei positivem Rollennachweis; Bewertungsübersicht nur mit `id`; Sperren aus request-policy.md §3.5 greifen; nie `startattempt.php`, `attempt.php`, `processattempt.php`, `summary.php`, POST auf `review.php` oder `lang`; YouTube-Embed nur über `yt-dlp` |
| S7 | nur Studierendensicht | Kurs mit `user*`-Bereichen, Bearbeiten-Schalter oder ohne positiven Nachweis (auch Tutor ohne Abgaben) wird übersprungen und nie gelöscht |
| E1 | vollständige Kurse | Struktur, Unterabschnitte, Dateien, Anweisungen und alle Ankündigungsseiten |
| E2 | Änderungen und Pfade | zweiter Lauf lädt nichts Unverändertes; lokale Abweichungen wiederhergestellt; Umbenennen verschiebt; Abgabeordner bleiben; bytegleiche ViMP- und YouTube-Quellen erzeugen keinen Kodierauftrag |
| E3 | vollständige Termine | jeder PANDA-Termin mit Typ und Aktivität oder `zuordnung: offen`; nachträglich angelegter Termin im angebrochenen Monat erfasst |
| E4 | Zeit, PAUL, Regeln | Fälle aus §4.3 inkl. Zeitumstellung; Stundenplan mit `ort`; Beispieldaten (Notizen §7); Prüfungsabmeldung als `datum` mit Vorbehalt |
| E5 | Aufbewahrung, Videos | Entscheidung nach §5.4, auch bei verschwundenem Kurs mit `behalten_bis`; H.264, CRF 27, `veryslow` als Standard; MP4 mit `faststart`, Dauer, Keyframes und synchronem Ton (`ffprobe` an einer synthetischen Datei von 120 s), kodiert vom Kodierdienst |
| E6 | Tests und Assignments | Bewertung und Feedback-Text aus der Übersicht; Aufgabe, Anhänge und eigene Abgabe vor der Bewertung erfasst, danach keine Aufgabenseite mehr; vorhandene Exporte bleiben bis zur Kurslöschung, auch bei Neubewertung und Verschwinden |
| E7 | Zweistufige Medien (D58–D60) | Sync startet kein `ffmpeg`; `data/` erhält keine Rohfassung, die alte Fassung bleibt bis zur Übernahme; Aufträge überdauern Läufe und Neustarts; Übernahme nur unter der Ablagesperre mit unverändertem Auftrag und Rohquell-SHA-256, sonst verworfen; höchstens ein `ffmpeg`; SIGTERM lässt den Auftrag offen; Kodierfehler sofort verworfen und vom nächsten Sync neu geladen, Unterbrechungen sofort und I/O-Fehler mit Abstand wiederholt, je nach drei Fehlschlägen verworfen (D63); alte Endfassung bleibt dabei; Pilot nur mit `up -d encode-videos`; Kodierstand im Log, Exit 1 nach verworfenem Auftrag oder bei fehlendem Dienst ([Plan](plans/Medien-zweistufig.md) §11, M1–M19) |
| E8 | YouTube-Stückabruf (D61) | ohne starken `ETag` vollständige Spur aus Range-Stücken ≤ 10 MiB; abweichender Bereich, Gesamtgröße, Redirect-Ziel, `ETag`/`Last-Modified` oder Encoding verwirft die Spur ohne Mischung; nie zwei offene Y3-Antworten; Folgelauf mit gleichen Bytes kodiert nicht neu ([Plan](plans/Medien-zweistufig.md) §11, M20–M23) |
| E9 | Kodier-Settings (D64) | `medium` bzw. `1` erscheinen im ffmpeg-Aufruf und im x264-Kennsatz der Ausgabe; ohne Werte ist der Aufruf unverändert; ungültige Werte → Exit 4 vor dem Log; Wechsel kodiert vorhandene Videos nicht neu; `service_start` nennt beide; nur `encode-videos` erhält sie ([Plan](plans/ops-diagnostics.md) §6, OD1–OD6) |
| E10 | Build-Kennung (D65) | Commit aus losem Ref, `packed-refs` und losgelöstem `HEAD` gelesen; Worktree, fehlender oder ungültiger Ref → `unknown`, Build läuft; Runtime-Image ohne `.git`; `run_start` und `service_start` mit `version` und `commit` (OD5, OD7–OD10) |
| E11 | Diagnose im Log (D66, D74) | jede `download_reply`-Zeile mit Ursachenklasse; `OSError` → `os_error` mit errno-Klasse; `file_class` statt Name, auch bei Secret im Namen; Tests, Workshops und Lehrendenkurse ohne `error` (OD11–OD13, OD16) |
| E12 | HTML aus P7 (D67, D73) | `index.html` aus einem Ordner bytegleich übernommen; Login-Umleitung, Fehlerstatus, Moodle-Merkmale, falsche Endung, HTML aus V3/Y3 → abgelehnt, alte Datei bleibt, Bereich unvollständig (OD14, OD15) |
| E13 | Abbruch per Signal (D72) | SIGTERM bzw. SIGINT → Exit 143 bzw. 130, `run_aborted` und genau ein `run_end`; keine `.tmp-*`, Ablagesperre frei, `state/` gültig, kein Lauf-Vermerk; F-Bericht unvollständig mit `run_aborted` (OD17) |
| E14 | Englische Außenverträge (D68, D75–D80) | `check-contracts` meldet keinen alten Namen; Positivliste, Stufen, Fehlerkatalog und F-Bericht-Schlüssel aus §7.3 gleich dem Code; nicht leere alte Auswahlvariablen → Exit 4 `env_renamed` ohne Wert; Abgabe-Wurzelordner unter altem Namen → Exit 4 `directory_renamed`, Δ0; alte CLI-Optionen und alte Zeilen der Zugangsdatei → Exit 4 (alte Namen: Plan §3, §4.2); altes Log → F-Bericht unvollständig; `state.json` aus dbfee4f lädt unverändert; Ablage-Pfade und Terminwerte gegenüber dbfee4f unverändert; Hilfe englisch ([Plan](plans/english-contracts.md) §7, EC1–EC15) |
| E15 | Lesbare Ablage (D69, D81–D93) | jedes Segment unter `data/` und neuen Abgabeordnern plattformsicher, ohne Quell-ID, Pfade ≤ 200 bzw. Ordner ≤ 160 UTF-16-Einheiten und ohne Dubletten nach Groß-/Kleinschreibung; keine Maschinendatei außer `events.json` und `timetable.json`, keine leere Markdown-Datei; `instructions.md`, `events.md` und `grades.md` ohne PANDA-Bedienelemente und Menütext; Umbenennen in PANDA verschiebt ohne Download, Videos und offene Aufträge folgen; synthetischer Altbestand wird in einem Schritt umgestellt, ohne Download, mit gleichen SHA-256, idempotent und nach Abbruch fortsetzbar; Abgabeordner unverändert; `--dry-run` vor der Umstellung → Exit 4 ([Plan](plans/readability.md) §10, RD1–RD29) |

**Live** (Nutzer, `panda-live-check` im Image; Mocks beweisen keine Nebenwirkungsfreiheit fremder
Endpunkte): Zuerst wird genau ein ausdrücklich benannter PANDA-Kurs mit je einem Video
jeder vorhandenen Quelle gegen die Oberfläche geprüft; fehlende Quellen bleiben offen.
Diese Videos spielen auf den eigenen Geräten mit Daueranzeige, Springen vor und zurück und
synchronem Ton. Voraussetzung ist ein laufender Kodierdienst, gestartet nur mit
`docker compose up -d encode-videos`, nie mit dem Gesamtstart. Seit D58 lädt der Pilot Videos nur und reiht sie ein; der laufende Kodierdienst
kodiert sie danach (Beleg: `ffmpeg` und `job_taken_over` im Dienstlog). Geräteprüfung und
zweiter Pilotlauf folgen erst, wenn keine Aufträge des Kurses mehr offen sind; der zweite Lauf erzeugt
keinen neuen Auftrag, auch für YouTube nicht. O20 wird im selben Pilot geprüft.
Ein bewusst gestarteter zweiter Pilotlauf prüft unveränderte Inhalte und
Integrität; PAUL und Uni-Web werden getrennt abgeglichen. Erst nach erfolgreichem Pilot und
im Umfang des konkreten Liveauftrags folgt der größere Lauf über alle eingeschriebenen Kurse.
Die vollständige Endabnahme bleibt erforderlich; ein Pilot ersetzt sie nicht. Der Bericht
enthält kein Secret und beantwortet zusammen mit dem Operatorabgleich die Live-Checks aus §9.

## 9. Offene Punkte

Offene Faktenfragen; Live-Checks, die nur die Umsetzung betreffen (O8–O10), stehen in den Notizen §9.

| Nr. | Frage | bis zur Klärung | Klärung |
|---|---|---|---|
| O1 | Liefert `preset_what=all` mehr als `courses`? | `all` | Live-Check: Zahlen je Kategorie |
| O2 | Ist die Monatsansicht vollständig? Zoom und Grouptool fehlen im ICS | Vereinigung aller Teilquellen | Live-Check gegen einen Kurs |
| O3 | Code von `mod/vimp`; braucht `getMedium` vorher `playercomm`? | P5 `vimp` nur mit `id`; V2 wird gesendet (D44) | Live-Check ohne V2 |
| O4 | Ist die PAUL-ICS-`UID` stabil? | Monat wird als Ganzes ersetzt | zwei Exporte desselben Monats vergleichen |
| O5 | stabile Prüfungs-ID im PAUL-Link | vorläufige ID (§4.2) | geschwärzte Kopie analysieren bzw. Live-Check |
| O6 | Zugang zu `COURSEDETAILS` eigener LVs | gesperrt; nur Regeln | Live-Check bzw. neue geschwärzte Aufzeichnung |
| O7 | LV-Nummer im Kurznamen; Semesterkürzel im SS | `zuordnung: offen`; Zuordnung über `startdate` | Live-Check: Listen abgleichen |
| O11 | Prüfungsabmeldung: Stichtag, Uhrzeit; Bedeutung von `00:01-23:59` | §3.1, §4.3 | Prüfungsordnung bzw. ZIM; Nutzer |
| O12 | Welche Requests macht die feste `yt-dlp`-Version gegen das echte YouTube? | nur Y1–Y3, sonst Ablehnung; S5 offline gegen einen synthetischen Replay-Mock | Live-Check (`panda-live-check` im Image): Das Log zeigt jeden gesendeten und abgelehnten Request mit Regel-ID; erfüllt, wenn ein Video vollständig geladen ist und kein Request abgelehnt wurde. Ein `yt-dlp`-Update wiederholt den Check |
| O13 | Wie sieht die eigene Abgabedatei auf der Assignment-Seite aus (Beleg „Sheet 1“ ohne Datei-Link)? | Datei nach Moodle-Standard (`assignsubmission_file`); unbekannte Struktur → Bereich unvollständig, Exporte bleiben | gespeicherte Seite eines eingereichten, unbewerteten Assignments |
| O15 | Begrenzt PANDA Reviews zeitlich? [V] | letzter Export bleibt (D40) | Testeinstellungen bzw. Live-Beobachtung |
| O16 | Liegen Fragen- und Feedbackbilder unter `question` bzw. `grade`? | nur tatsächlich gefundene, policykonforme Links laden | Review bzw. Bewertungsübersicht mit Bild als Fixture |
| O17 | Gibt es eine lesende Quelle für „kein offener Versuch“ ohne Testseite? `check_updates` liefert nur Versuchs-IDs | Testseiten nicht abrufen | Recherche; Nutzerentscheidung über einen anderen Nachweis |
| O18 | Zeigt die Bewertungsübersicht auf PANDA die Spalte Feedback (`report_user_showfeedback`)? | Feedback-Text fehlt, wenn nicht | Live-Check |
| O19 | Enthält das ICS Schließtermine aus Nutzer- und Gruppen-Overrides? | gilt nur zusammen mit O17 | Live-Check |
| O20 | Behebt der Stückabruf den YouTube-Abbruch, und liefert googlevideo ohne starken `ETag` stabile Stücke? [V] | Stückabruf mit Bindung nach §5.2, kein Einantwort-Fallback | Live-Check im Pilot mit einem verlinkten YouTube-Video: vollständig geladen, kein `net_body`-Fehler, keine Ablehnung, kein `youtube_validator`, Y3-Zahl passend zu 1 + ⌈Größe / 10 MiB⌉ je Spur; sonst F9 |
