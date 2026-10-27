# Spec: Uni-Stand lokal spiegeln

Status: draft 2026-10-27 · Grundlage: [intent.md](intent.md) · Herkunft der
Befunde: Recherchen vom 2026-10-27 (lokal unter `.local/agents/research/`).

Diese Spec beschreibt, **was** der Dienst tut. Wie er es umsetzt, steht je
Arbeitspaket unter `docs/plans/`.

## 1. Überblick

Ein Container (`sync`) läuft per Docker Compose auf einem eigenen Server. Er
startet zeitgesteuert, meldet sich bei den Quellen an, liest den Stand und
schreibt ihn in die Ablage. Jede Quelle ist ein eigener Adapter.

| Quelle | Inhalt | Takt |
|---|---|---|
| PANDA | Kurse, Struktur, Dateien, Videos, Anweisungen, Termine, Ankündigungen | sonntags |
| PAUL | Stundenplan, Prüfungstermine, Anmeldefristen je Veranstaltung | sonntags |
| Uni-Web | Semester- und Vorlesungszeiten | sonntags |
| Fristen-Regeln | An- und Abmeldephasen als gepflegte Datei im Repo | einmal je Semester von Hand prüfen |

Ein manueller Lauf ist jederzeit möglich, auch für einzelne Quellen.

## 2. Unverletzliche Regeln

1. **Keine dauerhaften Änderungen auf entfernten Systemen.** Der HTTP-Client
   lässt nur Requests durch, die auf einer Allowlist stehen (§7). Alles
   andere bricht mit Fehler ab, bevor der Request rausgeht.
2. **Secrets** (Passwörter, Cookies, `sesskey`, Tokens, Session-Nummern,
   Export-URLs) erscheinen nie in Logs, Ablage, Repo oder Fehlermeldungen.
3. **Einwegsynchronisierung:** Die Quellen gewinnen. Lokale Änderungen in
   der gespiegelten Ablage werden beim nächsten Lauf überschrieben.
   Ausgenommen ist `abgaben/` (§4).

## 3. Zugang

### PANDA (`panda.uni-paderborn.de`, Moodle 4.5)

- Der Mobile-Webservice ist abgeschaltet; Webservice-Pfade liefern 403.
- Login über das Formular `login/index.php` (`logintoken`, Benutzername,
  Passwort). Danach Session-Cookie und `sesskey`.
- Lesende AJAX-Funktionen über `lib/ajax/service.php?sesskey=…`. Nur
  Funktionen mit `ajax => true` sind verfügbar (§7).
- Seiten als HTML, Dateien über `pluginfile.php` mit Session-Cookie.
- Termine bevorzugt aus dem Kalenderexport (`calendar/export_execute.php`,
  ICS, UTC). Die Export-URL ist ein Secret.
- Videos: MP4-Ressourcen über `pluginfile.php`; ViMP über
  `videos.uni-paderborn.de` (`media/embed` → `media/playercomm` →
  `getMedium/<key>.mp4`, eigene Cookies und Tokens); YouTube-Links über
  `yt-dlp`.

### PAUL (`paul.uni-paderborn.de`, CampusNet)

- Login über OIDC bei `paul-dsf.uni-paderborn.de` (Formular `Username`,
  `Password`, `__RequestVerificationToken`), danach Session-Nummer in
  `ARGUMENTS=-N…`. Seiten ohne JavaScript abrufen; das HTML ist CampusNet
  Classic.
- Stundenplan: ICS-Export je Monat (`SCHEDULER_EXPORT` →
  `SCHEDULER_EXPORT_START` → `filetransfer.exe`), UTF-16LE, Zeitzone
  `CampusNetZeit` = Europe/Berlin.
- Prüfungstermine: `EXAMREGISTRATION` (Liste). Die Links „Anmelden“
  (`REGEXAM`) und „Abmelden“ (`EXAMUNREG`) werden **nie** aufgerufen.
- Anmeldefristen je Veranstaltung: `COURSEDETAILS`, Tabelle
  „Anmeldefristen“. Die Seite ist öffentlich.

### Uni-Web

- Semester- und Vorlesungszeiten: Tabelle unter
  `https://www.uni-paderborn.de/zv/3-3/studienorganisation/termine/`.
- An- und Abmeldephasen für Prüfungen stehen nur als Regeltext auf
  `https://www.uni-paderborn.de/studium/paul-info/fristen-und-termine`. Sie
  werden als Datei im Repo gepflegt (`config/fristen-regeln.yaml`) und für
  das jeweilige Semester ausgerechnet, mit NRW-Feiertagen für „nächster
  Werktag“. Weicht ein konkretes PAUL-Datum ab, gilt PAUL.

## 4. Ablage

Wurzel ist ein per Bind-Mount eingebundenes Verzeichnis (`data/`).

```
data/
  <semester>/                         z. B. WS2026-27, SS2027
    allgemein/
      termine.json                    Semester, Vorlesungszeit, An-/Abmeldephasen
      stundenplan.json                PAUL-Veranstaltungstermine
    <kurzname>__<courseid>/           z. B. L.079.05705__71763
      kurs.json                       id, Name, Kurzname, Start, Ende, Quelle, Abrufzeit
      termine.json                    alle Termine des Kurses
      anweisungen.md                  Kurs- und Abschnittstexte, Labels in Kursreihenfolge
      ankuendigungen/<datum>__<id>.md
      NN_<abschnitt>__<sectionid>/
        NN_<aktivität>__<cmid>/
          aktivitaet.json             Typ, URL, Termine, Quell-ETags
          anweisung.md                Intro bzw. Seiteninhalt
          <dateien>                   Ressourcen, Ordnerinhalt, Videos
abgaben/<semester>/<kurzname>__<courseid>/<aktivität>__<cmid>/
                                      leer angelegt, nie verändert oder gelöscht
logs/                                 je Lauf eine Datei (§8)
state/                                ETags, letzte Läufe, Health-Werte; kein Secret
```

- Namen werden für Dateisysteme bereinigt: Steuerzeichen und
  Mehrfach-Escapes entfernen, `/` ersetzen, Länge begrenzen. IDs im Namen
  halten Pfade bei Umbenennungen stabil; `NN` ist die Reihenfolge der Quelle.
- **Semester** eines Kurses: aus seinem Startdatum (WS = Oktober bis März,
  SS = April bis September).

### `termine.json`

Liste von Objekten, gleich für alle Quellen:

| Feld | Pflicht | Bedeutung |
|---|---|---|
| `id` | ja | stabil, `<quelle>:<typ>:<quell-id>` |
| `quelle` | ja | `panda`, `paul`, `uni-web`, `regeln` |
| `typ` | ja | z. B. `abgabe`, `oeffnet`, `schliesst`, `cutoff`, `pruefung`, `veranstaltung`, `anmeldung_beginn`, `anmeldung_ende`, `abmeldung_ende`, `vorlesungszeit`, `semester` |
| `titel` | ja | Anzeigetext der Quelle |
| `start` | ja | ISO 8601 mit Offset, Europe/Berlin |
| `ende` | nein | ISO 8601 mit Offset |
| `ganztaegig` | ja | bool |
| `kurs` | nein | `courseid` bzw. LV-Nummer |
| `aktivitaet` | nein | `cmid` |
| `ort` | nein | Raum |
| `url` | nein | Link zur Quelle, ohne Secrets |
| `abgerufen` | ja | Zeitpunkt des Abrufs |

Termine, die aus dem Fenster des PANDA-Exports fallen (5 Tage zurück),
bleiben erhalten, solange der Kurs aufbewahrt wird.

## 5. Synchronisierung

- **Änderungen erkennen:** Dateien über den `ETag` der Quelle. Unverändert
  heißt: kein erneuter Download. Abgebrochene Downloads werden per Range
  fortgesetzt.
- **Überschreiben:** Eine geänderte Quelle überschreibt die lokale Fassung,
  ohne Verlauf. In der Quelle entfernte Elemente werden lokal entfernt.
- **Videos:** H.264 (`libx264`), CRF 27, Preset `veryslow`; Audio kopieren,
  wenn es AAC ist, sonst AAC 128 kbit/s. ETag und Größe der Quelle werden
  gespeichert, weil die Kodierung nicht mehr vergleichbar ist. Gemessen an
  einer Probe: Video rund 95 kbit/s statt 1,35 Mbit/s, PSNR 45 dB.
- **Aufbewahrung:** Behalten wird das aktuelle Semester. Ältere Semester
  werden gelöscht, außer ein Kurs hat ein Behalten-bis-Datum
  (`config/aufbewahrung.yaml`, `courseid: YYYY-MM-DD`). `abgaben/` wird nie
  gelöscht. Löschen zeigt `--dry-run` vorher an.

## 6. Betrieb

- `docker compose run --rm sync [--quelle panda|paul|uni-web] [--dry-run]`
  startet einen Lauf. Ein zweiter Dienst oder Host-Timer startet ihn
  sonntags.
- Zugangsdaten kommen als Docker-Secret aus einer Datei außerhalb des Repos.
  Geht die Session verloren, meldet der Lauf sich neu an.
- Bind-Mounts: `data/`, `abgaben/`, `logs/`, `state/`, `config/` (nur
  lesend).
- Exit-Code 0 bei Erfolg, ungleich 0 bei Fehlern; Teilfehler (eine Datei)
  brechen den Lauf nicht ab, stehen aber im Log und im Exit-Code.
- `scripts/live_check.sh`: Der Nutzer startet einen lesenden Live-Lauf; der
  Bericht enthält nur Zahlen, Strukturen und Fehler, keine Inhalte oder
  Secrets, und darf an Agenten weitergegeben werden.

## 7. Allowlist (Durchsetzung von §2.1)

Standard ist Ablehnen. Erlaubt sind:

| Host | Methode | Erlaubt |
|---|---|---|
| `panda.uni-paderborn.de` | GET | Seiten unter `course/`, `mod/*/view.php`, `mod/forum/discuss.php`, `mod/folder/`, `pluginfile.php`, `calendar/export_execute.php`, `login/index.php`; **keine** URL mit `sesskey` außer AJAX; kein `login/logout.php` |
| `panda.uni-paderborn.de` | POST | `login/index.php`; `lib/ajax/service.php` nur mit Funktionen aus einer festen Liste (Kursliste, `core_courseformat_get_state`, Kalender-Ansichten); `calendar/export.php` für Exportformulare |
| `videos.uni-paderborn.de` | GET | `media/embed`, `media/playercomm`, `getMedium/` |
| `paul-dsf.uni-paderborn.de` | GET, POST | nur der Login-Ablauf (`connect/authorize`, Login-Formular) |
| `paul.uni-paderborn.de` | GET, POST | `mgrqispi.dll` nur mit `PRGNAME` aus einer festen Liste (Login, Startseite, `EXAMREGISTRATION`, `COURSEDETAILS`, `SCHEDULER`, `MONTH`, `SCHEDULER_EXPORT`, `SCHEDULER_EXPORT_START`); `filetransfer.exe`. Nie `REGEXAM`, `EXAMUNREG` oder andere Anmelde-Programme |
| `www.uni-paderborn.de` | GET | die beiden Seiten aus §3 |
| YouTube | GET | nur über `yt-dlp` für verlinkte Videos |

Jede Erweiterung der Allowlist ist eine Änderung dieser Spec.

## 8. Logs und Health

- Je Lauf eine Datei `logs/<zeitstempel>.log` (JSON Lines) mit Quelle,
  Schritt, URL ohne Secrets, Status, Dauer und Fehler. Ein Filter schwärzt
  bekannte Secret-Muster, bevor geschrieben wird.
- Nach jedem Lauf vergleicht ein deterministischer Health-Check Kennzahlen
  mit dem letzten Lauf: Kurse, Abschnitte, Aktivitäten, Termine,
  Ankündigungen und Fehlerquote je Quelle. Fällt eine Zahl auf 0 oder bricht
  sie stark ein, ist der Lauf fehlgeschlagen und das Log nennt die Kennzahl.
  Typische Ursache: Moodle- oder PAUL-Update ändert das HTML.

## 9. Abnahme des Durchstichs

1. Ein Lauf gegen das echte PANDA legt für einen Kurs Struktur, Dateien,
   `anweisungen.md`, Ankündigungen und `termine.json` an; der Nutzer gleicht
   sie mit der Oberfläche ab.
2. Ein zweiter Lauf lädt keine unveränderte Datei erneut.
3. Ein Request außerhalb der Allowlist schlägt im Test fehl, ohne dass er
   rausgeht.
4. Logs, Ablage und `state/` enthalten nach einem Live-Lauf kein Secret
   (Secret-Scan).

## 10. Risiken

| Risiko | Folge | Gegenmaßnahme |
|---|---|---|
| HTML ändert sich durch ein Moodle- oder PAUL-Update | Parser liefern nichts oder Falsches | Health-Check (§8), Fixtures je Seitentyp |
| Login ändert sich (MFA, Captcha) | Betrieb ohne Browser bricht | Fehler im Log; dann neue Intent |
| Allowlist zu weit | Dauerhafte Änderung auf PANDA oder PAUL | Standard Ablehnen, Tests je Regel, Änderung nur über die Spec |
| Secrets in Logs oder Ablage | Account-Übernahme | Schwärz-Filter, Secret-Scan in Tests und vor dem Commit |
| Plattenplatz durch Videos | Server voll | Neukodierung (~150 MB je 90 min), Aufbewahrung je Semester |
| ViMP-Token oder Ablauf ändert sich | Videos fehlen | Fehler je Video im Log, Rest des Laufs läuft weiter |
| Sonntag ist zu selten für kurzfristige Deadlines | Termin fehlt in der Woche | Manueller Lauf; Takt ist konfigurierbar |
