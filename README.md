# panda-sync

Spiegelt PANDA, PAUL und die Fristen-Seite der Uni-Webseite einseitig in eine lokale Ablage.

## Schnellstart

Linux mit **Docker + Compose**, `uv` und einem Editor vorausgesetzt. Alle Befehle **im Repository und in derselben Shell** ausführen.

**1. Python 3.14 prüfen** — fehlt es: bewusst mit `uv python install 3.14` herunterladen.

```sh
uv --offline python find 3.14
```

**2. Secret außerhalb des Repos vorbereiten** — neue Datei selbst im Editor als **UTF-8** befüllen; vorhandene weiterverwenden.

```sh
export UNI_ZUGANG_DATEI="$HOME/.config/panda/uni_zugang"
install -d -m 700 "$HOME/.config/panda"
test -e "$UNI_ZUGANG_DATEI" || (umask 077; set -C; : > "$UNI_ZUGANG_DATEI")
chmod 600 "$UNI_ZUGANG_DATEI"
```

```text
benutzer=<IMT-NUTZERNAME>
passwort=<PASSWORT>
```

Werte nur im Editor eingeben, nie in Shellbefehlen, Chat oder Repo. `UNI_ZUGANG_DATEI` enthält nur den Pfad; die Datei muss für die Container-UID lesbar sein.

**3. Verzeichnisse mit eigener UID/GID anlegen**

```sh
export SYNC_UID="$(id -u)" SYNC_GID="$(id -g)"
scripts/deploy/prepare_host_dirs.sh .
```

**4. Image bauen und Hilfe prüfen — kein Login**

```sh
docker compose build
docker compose run --rm sync --help
scripts/live_check.sh --help
```

**5. Später selbst starten: echter PANDA-Pilot mit Login.** Kurs-ID aus dem PANDA-Kurslink `/course/view.php?id=12345` übernehmen; `12345` ist nur ein Beispiel:

```sh
KURS_ID=12345  # durch die eigene Kurs-ID ersetzen
scripts/live_check.sh --quelle panda --kurs "$KURS_ID"
```

Die ID begrenzt die Kursinhalte; Login, globale Kursinventur und Kalender bleiben nötig. Auch `--dry-run` greift aufs Netz zu. Es läuft derzeit kein Zeitplandienst.

Verbindlich sind [docs/spec.md](docs/spec.md) und [docs/request-policy.md](docs/request-policy.md).

PANDA ist mit lokalen Fixtures und einem Loopback-Mock umgesetzt: Login, eingeschriebene
Kurse einschließlich Dashboard-Ausblendungen, positiver Studierenden-Nachweis, Kursinhalte,
Bewertungen, Ankündigungen sowie die Termin- und Medienübergabe. Ein PANDA-Lauf sendet die
Requests aus der Request-Policy; Quiz- und Workshop-Seiten bleiben gesperrt.

PAUL und Uni-Web sind ebenfalls mit lokalen Fixtures und einem Loopback-Mock umgesetzt (AP D).
Netzwerkgrenze, Secret-/Log-Vertrag, gemeinsames Terminmodell und Medienverarbeitung sind vorhanden.
Live-Abgleich einschließlich Live-Login und weiterer PAUL-Fakten bleibt AP F vorbehalten.
Bis zur Health-/Löschsteuerung in AP G ergänzen und aktualisieren die Adapter Termine,
entfernen aber keine bestehenden Termine. Aufbewahrung, Löschen und Zeitplan folgen in AP G.

## Betrieb im Detail

Der Container läuft mit schreibgeschütztem Dateisystem, ohne Capabilities und ohne
Healthcheck (One-shot-Job). Den Zeitplan (sonntags) regelt AP G.

### Nutzer und Rechte (UID/GID)

- Der Prozess im Container läuft als `SYNC_UID:SYNC_GID`, Standard `1000:1000` (Image-Nutzer
  `panda`). Die Werte gelten nur für den Container; im Image ist nichts an den Host gebunden.
- `prepare_host_dirs.sh` legt `data/ abgaben/ logs/ state/ config/` als **aufrufender Nutzer**
  mit Modus `0750` an. Darum müssen `SYNC_UID` und `SYNC_GID` genau diesem Nutzer entsprechen:
  `export SYNC_UID="$(id -u)" SYNC_GID="$(id -g)"` in derselben Shell wie die Compose-Aufrufe.
  Nach einem Shellwechsel die Exports aus dem Schnellstart erneut setzen.
- Ist der Host-Nutzer nicht `1000:1000` und fehlt der Export, kann der Container nicht in die
  Verzeichnisse schreiben. Der Lauf endet dann mit Exit 4 und
  `fehler=verzeichnis_nicht_beschreibbar` (bzw. `verzeichnis_nicht_lesbar` für `config/`),
  `schritt=pruefe_<verzeichnis>` auf stderr.
- Die Bind-Mounts sind mit `create_host_path: false` deklariert: Fehlt ein Verzeichnis, startet
  Compose den Container nicht (`bind source path does not exist`), statt es als root anzulegen.
  Außerhalb von Compose meldet `panda-sync` ein fehlendes Verzeichnis mit Exit 4 und
  `fehler=verzeichnis_fehlt`.
- Die Secret-Datei muss für `SYNC_UID` lesbar sein.

## Secret-Datei

Ein IMT-Account für PANDA und PAUL, als Docker-Secret `uni_zugang` aus einer Datei außerhalb
des Repos (nie als Umgebungsvariable). UTF-8, für den Container-Nutzer lesbar:

```
benutzer=<IMT-NUTZERNAME>
passwort=<PASSWORT>
```

Ohne `UNI_ZUGANG_DATEI` bindet Compose `/dev/null` ein. Ein leeres oder ungültiges Secret
beendet einen Lauf, der PANDA oder PAUL braucht, mit Exit 4 (`zugang_fehlt`), bevor ein Request
rausgeht. Lokal ohne Container: `PANDA_ZUGANG_DATEI=<datei> PANDA_ROOT=<wurzel> uv run panda-sync`.

## Verzeichnisse

| Pfad | Inhalt | Zugriff |
|---|---|---|
| `data/` | gespiegelte Kurse und Termine (spec.md §4) | Sync schreibt |
| `abgaben/` | leere Abgabeordner je Assignment; Inhalt gehört dem Nutzer | Sync legt nur an |
| `logs/` | ein JSON-Lines-Log je Lauf, nur Felder der Positivliste | Sync schreibt |
| `state/` | `state.json`: Dateien, Abrufe, Health, letzte Läufe | Sync schreibt |
| `config/` | `fristen-regeln.yaml` (AP D), `kurse.yaml` (AP G) | nur lesend |

## Exit-Codes

| Code | Bedeutung |
|---|---|
| 0 | alle Bereiche vollständig |
| 1 | Fehler oder ein Bereich unvollständig (auch Abbruch nach Login-Fehlschlag oder abgelaufenem Passwort) |
| 2 | vollständig, aber Löschungen zurückgestellt (Health-Check H2/H3) |
| 4 | ungültiger Aufruf, fehlendes Secret oder Verzeichnisse nicht vorbereitet (Ergänzung zu spec.md §6, Plan AP A A-2) |

## Entwicklung

```sh
uv sync                 # Python 3.14, httpx; pytest in der Gruppe dev
uv run pytest -q        # offline; Tests erreichen nur 127.0.0.1
git config core.hooksPath .githooks
```

## Vorbereiteter Live-Check (AP F)

Die Offline-Vorbereitung ist umgesetzt; Live-Login, UI-/Geräteabnahme und größerer Lauf
bleiben offen und benötigen einen konkreten Liveauftrag. A–E einschließlich der B-Reviewfixes
sind integriert. Der Kursselektor benötigt eine positive numerische ID und die explizite
Quelle `panda`. Er greift nach vollständiger Inventur vor dem ersten Kursabruf. Ohne Auswahl
bleibt der bisherige Gesamtlauf erhalten. Inventur und Kalender bleiben global, echte
allgemeine Termine möglich; bekannte fremde Kurse werden nicht exportiert. Der Pilot gibt
weder Vollständigkeit aller Kurse noch Löschungen frei. Der Pilot schreibt den globalen
Monatskalender-Fortschritt nicht fort, damit ein späterer Gesamtlauf fremde Kurstermine nachholt.

Der direkte Einstieg benötigt `uv` und bereits lokal verfügbares Python 3.14; er beschafft
keine Pakete und verwendet für Python `--offline`. Er startet genau einen Compose-Lauf,
verwirft dessen rohe stdout/stderr und gibt ausschließlich den begrenzten JSON-Bericht aus.
Kein Neustart, kein zusätzlicher Login und kein neues globales Zeitbudget. Nach Freigabe:

```sh
scripts/live_check.sh --help
scripts/live_check.sh --quelle panda --kurs "$KURS_ID"
scripts/live_check.sh --quelle paul
scripts/live_check.sh --quelle uni-web
# Vorhandenes Log rein offline auswerten; kein Secret und kein neuer Quelllauf:
scripts/live_check.sh --quelle panda --kurs "$KURS_ID" --bericht "logs/20261028T120000Z.log"  # Beispiel: vorhandenes Log wählen
```

`--dry-run` ist ein eigener lesender Netzlauf. Der Quellstatus bleibt bei Fehler, Signal oder
Timeout erhalten; ein Quellerfolg ohne gültigen Beleg endet mit 1. Ein neues Log muss die
frische, über Compose übergebene `PANDA_LAUF_ID` und die gewählte Quelle/Kurs-ID bestätigen.
Alte, fremde, ungültige oder unvollständige Logs liefern keine erfolgreiche Bestätigung.
Pflichtfelder und Quellregelzugehörigkeit der Netzereignisse sowie der feste Abschluss mit
gesendeten/abgelehnten Requestzahlen werden gegengeprüft. Gelesene Redirectziele zählen nicht als Request.
Bereichstypen/-zustände, Requestzahlen je Regel, Ablehnungen auch ohne Regel, erfolgreiche
ffmpeg-Dauern und bestätigte Mediendateizahlen sind auswertbar. Bodytransfer/RAM-Spitzen
sind `nicht_gemessen`; der Bericht ersetzt keine UI-, Geräte- oder Hash-/Reparaturprüfung.
Nur feste Kennungen, Fehlercodes und Zahlen verlassen die Auswertung; keine Namen, Pfade,
URLs, Titel oder Rohzeilen. Ein gespeicherter Bericht gehört in die ignorierte `.local/`-Ablage.
Die konkrete spätere Sequenz und offene Livebelege stehen in [AP F](docs/plans/AP-F.md).

## Videos

Die Medienverarbeitung lädt erst alle Quellen und kodiert anschließend nacheinander.
Videos werden als normales MP4 mit `faststart` gespeichert: H.264, CRF 27,
Preset `veryslow`, maximal 1280×720 ohne Hochskalieren und mit erhaltenem Seitenverhältnis.
Audio wird nur kopiert, wenn alle ausgegebenen Tonspuren nachweislich AAC sind;
sonst werden sie in AAC mit 128 kbit/s umgewandelt.
YouTube verwendet ausschließlich die gepinnte yt-dlp-Version ohne JS-Runtime,
Konto oder Cookies und sendet jeden Request durch die Request-Policy.

Quellvideos bleiben bis zur erfolgreichen Kodierung unter `state/teile/`.
Die Ausgabe entsteht ausschließlich im Arbeitsspeicher (memfd), wird geprüft und
erst dann atomar gespeichert. `PANDA_VIDEO_MAX_MIB` begrenzt eine Ausgabe
(Standard 2048 MiB); der Container braucht diese RAM-Menge plus Reserve.
Zusätzlich werden die Quelle, eine temporäre Zieldatei und gegebenenfalls die alte
Datei auf der Platte benötigt. Lange Vorlesungen können mehrere Minuten
Kodierzeit brauchen; bei einem Abbruch bleibt die alte Datei erhalten.

## PAUL, Uni-Web und Fristen

`--quelle paul` liest die Prüfungsliste für das aktuelle und angebotene spätere Semester
und exportiert den Stundenplan vom aktuellen Monat bis Semesterende. PAUL-Termine sind
verbindlich. Prüfungen tragen bis zur belegten stabilen Prüfungs-ID den Vorbehalt
`id-vorlaeufig`; Kurszuordnung erfolgt ausschließlich über eine eindeutige LV-Nummer im
`shortname` einer `kurs.json`. Stundenplansitzungen enthalten den Ort aus dem ICS. Nicht unterstützte zusätzliche
Zeitzonenübergänge werden als `ics_zeitzone` abgewiesen; der betroffene Monatsbestand bleibt.
Ungültige Quell-IDs machen nur die betroffene Prüfungsliste beziehungsweise den Monat
unvollständig; gültige andere Semester und Monate werden weiter verarbeitet.

`--quelle uni-web` liest Semester-/Vorlesungszeiten und prüft die zwei Fristenpanels auf
Textänderungen. Beide Adapter berechnen die gepflegten Regeln vollständig neu, einschließlich
T−2 aus vorhandenen beziehungsweise frisch gelesenen Prüfungen. Regeltermine sind
`verbindlich: false`. Die Startdatei liegt unter
[config/fristen-regeln.yaml](config/fristen-regeln.yaml) und muss im laufenden `config/`
vorhanden sein. Fehlende oder ungültige Regeln machen den Bereich unvollständig; der
vorhandene Regelbestand bleibt erhalten.

Die Regeldatei hat `version`, `geprueft` (Datum des tatsächlichen fachlichen Abgleichs) und
`regeln`. Jede Regel enthält `id`, `thema`, `geltungsbereich`, `typ`, `titel` und `beginn`,
optional `ende`, `uhrzeiten` und `vorbehalt`. Datumsformen:

- `tag_monat: {WS: "15.08.", SS: "15.02."}`, optional `werktag: naechster`
  (Montag bis Freitag ohne NRW-Feiertage).
- `bezug: semester.beginn|semester.ende|vorlesungszeit.beginn|<regel>.beginn|<regel>.ende`,
  optional `tage`; ein Regelbezug kann `@folgesemester` tragen.
- `datum: {WS2026-27: "2026-08-17"}` für ausdrücklich gepflegte Semesterwerte.
- `nter_wochentag: {monat: 1, wochentag: 2, n: 2}`; Wochentage zählen ab Montag = 0.
  `n: -1` bedeutet letzter Wochentag im Monat. Die KW-Sommerfrist ist der letzte Mittwoch
  im Juni, beispielsweise 2028 der 28.06.; sie ist weiterhin unverbindlich.
- `wochentag_folgewoche: {bezug: <regel>.beginn, wochentag: 4}`.
- Eine Datumsform kann unter `WS` und `SS` getrennt angegeben werden, wie beim KW-Fristende.
- `bezug: pruefungstermin`, `tage: -2` erzeugt je Prüfung mit bekanntem Datum eine
  Abmeldefrist mit `vorbehalt: stichtag-unklar`. Für unbekannte Prüfungsdaten entfällt sie.

Ein `uhrzeiten`-Eintrag muss `beginn`, `ende` und `beleg` enthalten; konkretes Semester gewinnt
vor `WS`/`SS`. Ohne passenden Beleg entsteht ein Datum ohne Uhrzeit. Insbesondere enthalten
Prüfungsphasen für SS 2027 keine ergänzte Uhrzeit. Doppelte IDs, unbekannte Schlüssel und
zyklische Bezüge werden abgewiesen. Fehlt ein Pflichtbezug, bleibt das gesamte Semester
im Regelbereich unverändert.

`regeln_pruefen` warnt nach einer beobachteten Textänderung weiter, bis `geprueft` mindestens
den Änderungstag erreicht. Beim ersten Hash gilt der Abrufstag als erstmalige Beobachtung.
Das Datum erst nach tatsächlicher Prüfung fortschreiben. W1-Grenzen liegen in
`state.json` unter `abrufe.uni-web.semestergrenzen`, Vorlesungsdaten unter `vorlesungszeiten`;
fehlen Grenzen, nutzt PAUL den gemeinsamen Oktober-/April-Ersatz und warnt. Abdeckung und
Abrufzeiten stehen für PAUL getrennt je Semesterliste und Monat. Die maßgeblichen
Terminbestände unter `state/termine/` stellen geänderte oder gelöschte Nutzdateien wieder her;
ungültige Bestandsdateien werden gesperrt.

Unbelegte leere PAUL-Prüfungslisten bleiben unvollständig. A2 ist als rekonstruiertes Fixture
markiert; Mehrfachexport ohne erneutes C4 und weitere offene PAUL-Fakten stehen in
[AP D §6](docs/plans/AP-D.md#6-offene-faktenfragen). Es gab für die Umsetzung keine neuen
Anfragen an reale Uni-Systeme.
