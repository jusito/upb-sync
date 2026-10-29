# panda-sync

Spiegelt PANDA, PAUL und die Fristen-Seite der Uni-Webseite einseitig in eine lokale Ablage.

## Schnellstart

Docker mit Compose (geprüft mit v5.6.1) und ein Editor genügen.

1. `template.env` im Editor als lokale `.env` kopieren.
2. In `.env` IMT-Benutzername und Passwort eintragen und Quelle/Kurs auswählen.
   Leer bedeutet alle Quellen beziehungsweise keine Kursauswahl. Für einen Pilotlauf
   `PANDA_QUELLE=panda` und die positive numerische `PANDA_KURS` aus dem Kurslink eintragen.
3. Im Repository starten:

```sh
docker compose up
```

Compose baut das Image, initialisiert die Daten-Volumes und startet genau einen Sync.
Der erste Build kann Pakete und Basisimages herunterladen. Nach einer Codeaktualisierung
baut derselbe Befehl mit Cache neu; ein weiterer Aufruf startet einen weiteren Lauf.
Der Job endet anschließend. Ein Zeitplandienst ist noch nicht umgesetzt.
Auch `PANDA_DRY_RUN=true` greift mit Login aufs Netz zu. Ein PANDA-Pilot benötigt die
vollständige Kursinventur und den globalen Kalender; die Kurs-ID begrenzt Kursinhalte.

Reale Zugangsdaten nur selbst im Editor pflegen. `.env` und Sicherungen sind ignoriert
und vom Image-Build ausgeschlossen. Für IMT-Werte gilt genau die in der Vorlage erklärte
einzeilige Doublequote-Syntax: `\\` für Backslash, `\"` für Doppelquote, `$$` für Dollar.
`#` und einfache Anführungszeichen bleiben literal. Keine Variablenreferenzen, weiteren
Escapes oder Inline-Kommentare in den beiden IMT-Zeilen. Fehlende/kurze oder ungültige
Werte enden vor einem Request mit Prozesscode 4; fehlt `.env`, startet Compose nicht.

Verbindlich sind [Spec](docs/spec.md) und [Request-Policy](docs/request-policy.md).
A–E und F-Vorbereitung sind gegen lokale Fixtures/Loopback-Mocks geprüft. Liveabgleich,
Geräteprüfung sowie der größere Lauf bleiben dem konkreten F-Liveauftrag vorbehalten.
Quiz-/Review- und Workshopseiten bleiben gesperrt. Health-, Löschsteuerung und Zeitplan
folgen in AP G; bestehende Termine werden derzeit ergänzt und aktualisiert, nicht gelöscht.

## Betrieb im Detail

`sync` bleibt nicht-root, mit schreibgeschütztem Root-Dateisystem, ohne Capabilities und
mit `restart: no`. Nur der netzlose Job `initialize-storage` läuft als root: Er setzt
Modus und Eigentümer der vier frischen leeren Volume-Wurzeln, niemals rekursiv.
Bestehende passende Wurzeln bleiben unverändert; falsche Rechte werden gemeldet.
Standard ist UID/GID `1000:1000`. Die gewählte UID/GID muss die private Operator-`.env`
lesen können. Bei anderer Datei-Ownership die optionalen `SYNC_UID`/`SYNC_GID` in `.env`
anpassen. Eine private Datei mit Modus 0600 benötigt dieselbe UID; ein bewusst gewählter
leseberechtigter privater Gruppenmodus kann über die GID zugänglich gemacht werden.
Keine Host-ID-Abfrage oder Verzeichnisvorbereitung gehört zum normalen Start.

Die gesamte `.env` wird nur als readonly Datei-Secret eingebunden; ausschließlich die
nichtgeheimen Auswahlwerte gehen einzeln ins Container-Environment. Der Zugangslader
interpretiert nur `IMT_USER` und `IMT_PASS`, führt keinen Shellcode aus und löst keine
Variablen auf. Der direkte CLI-Weg mit `PANDA_ZUGANG_DATEI` und den alten UTF-8-Zeilen
`benutzer=…`/`passwort=…` bleibt außerhalb des Compose-Operator-Modus unterstützt.
Rohe Compose-Diagnosen sowie `config --environment` sind keine sicheren Berichte;
keine aufgelösten Konfigurations- oder Umgebungswerte teilen.

| Containerpfad | Inhalt | Speicherung |
|---|---|---|
| `/srv/panda/data/` | gespiegelte Kurse und Termine | benanntes Volume `data` |
| `/srv/panda/abgaben/` | leere Assignmentordner; vorhandener Inhalt gehört dem Nutzer | benanntes Volume `abgaben` |
| `/srv/panda/logs/` | ein JSONL-Log je Lauf, feste Positivliste | benanntes Volume `logs` |
| `/srv/panda/state/` | Zustand, Terminbestände, temporäre Quellvideos | benanntes Volume `state` |
| `/srv/panda/config/fristen-regeln.yaml` | gepflegte Regeln aus dem Checkout | readonly Compose-Config |

Die Volumes bleiben beim Beenden, erneuten Starten und Rebuild erhalten. `docker compose down`
erhält sie ebenfalls; `down -v` würde sie löschen. Die Ablage bleibt consumer-unabhängig.

Fehlerdiagnosen erscheinen im JSONL-Log und kompakt auf stderr. `medien_start`
nennt die feste Medienart in `vergleich`; `ids` enthält die Kurs-ID und, wenn
vorhanden, die cmid. Diese IDs bleiben auch bei der späteren `medien_kodierung`
erhalten. ViMP meldet `vimp_embed` und `vimp_playercomm_abruf` vor den Abrufen;
Strukturfehler unterscheiden über `schritt` fehlende cmid, Embedstatus, Sources-JSON,
Secretregistrierung, Quellenwahl, Medienpfad, Playercomm-Link, Dauer und Playercommstatus
(`vimp_cmid`, `vimp_embed_status`, `vimp_sources`, `vimp_registrierung`,
`vimp_quellenwahl`, `vimp_medienpfad`, `vimp_playercomm`, `vimp_dauer`,
`vimp_playercomm_status`). Die Auswahl und die Grenze 720p ohne Upscale bleiben erhalten.
Registrierungsabbrüche unterscheiden `vimp_reg_medienkey`, `vimp_reg_token` und
`vimp_reg_query`. Nur am HTTPS-ViMP-Host (auch `:443`, ohne Userinfo) und passenden
Endpunkt werden öffentliche Metadaten ausgenommen: das aus `sources[].src` gelesene
`format` bei `/getMedium/<key>.mp4` unabhängig von Wert und Länge; die Quell-URL
bleibt unverändert. Bei `playercomm` bleiben die Ausnahmen `action=mediaview`,
`context=embeded` und eine dezimale `id`.
Andere nichtleere Querywerte bleiben konservativ geschützt; vorhandene leere oder
zu kurze Keys/Tokens brechen ab. Bereits registrierte Secrets werden nie entfernt.
Die bestehende Request-Policy entscheidet weiterhin, welche Parameter erforderlich sind.
Der Schreibschutz unterscheidet `secret_pfad`, `secret_json`, `secret_struktur`,
`secret_strom`, `secret_strom_abschluss`, `secret_teil_resume`, `secret_teil_strom`,
`secret_teil_abschluss` und `secret_dateieintrag` (Metadaten vor dem Ersetzen).
Bei Stromprüfungen unterscheidet `vergleich` einen `variantenfund` vom konservativen
Abbruch über der Grenze (`offene_kodierung_grenze`); `variantenfund_und_kodierung_grenze` meldet beides.
Die Kennungen enthalten keine Secretwerte oder Registrierungsherkunft. Grenzen und
Schreibschutz bleiben unverändert; ohne Grundkennung bleibt die Ursache unbekannt.
`netz_kopf` beziehungsweise `netz_body` nennen in `vergleich` eine feste HTTPX-Kategorie,
etwa `connect_error`, `read_error`, `remote_protocol_error` oder `read_timeout`;
unbekannte Transportfehler werden `transport_error`. Diese zusätzlichen Diagnosezeilen
zählen keine weiteren Requests. Fehlercodes und Exit-Codes bleiben erhalten; URLs,
Quelltexte, Titel, Dateinamen und ursprüngliche Exceptiontexte werden nicht ausgegeben.
Bei `youtube_version` unterscheidet `schritt` erste, Fallback- und folgende Antwortstatus
(`youtube_erststatus`, `youtube_fallbackstatus`, `youtube_folgestatus`), Kopffehler
(`youtube_erstkopf`, `youtube_fallbackkopf`, `youtube_rangekopf`),
Encoding, Rangestatus/-grenzen, Gesamtgröße, Validator, Teilzustand und zu kurzen/langen Body
(`youtube_encoding`, `youtube_rangestatus`, `youtube_range`, `youtube_gesamtgroesse`,
`youtube_validator`, `youtube_teilzustand`, `youtube_body_zu_kurz`, `youtube_body_zu_lang`).
Der vorhandene Fallback auf eine einzelne vollständige Antwort ohne starken Validator bleibt
erhalten; mehrere Teilantworten brauchen weiterhin denselben starken Validator.

### Vorhandene Hostbestände weiterverwenden

Vor dem ersten neuen Start die kommentierte `COMPOSE_FILE=compose.yaml:compose.bind.yaml`-Zeile
in `.env` aktivieren und die bisherige UID/GID übernehmen. Das Override bindet nur die vier
zuvor aus den Volumes exportierten Verzeichnisse `.local/export/{data,abgaben,logs,state}/`
in den Sync ein.
Fehlende Verzeichnisse werden abgewiesen. Der root-Job sieht diese Bind-Mounts nicht.
Es gibt keine automatische Übernahme, Löschung oder Rechteänderung des Altbestands.
Ohne Opt-in verwendet ein neues Deployment eigene benannte Volumes.

### Hilfe, Quellauswahl und sicherer F-Bericht

Nach vorhandenem Image ohne Secret/Mounts Hilfe lesen:

```sh
docker run --rm panda-sync:local --help
```

Explizite CLI-Argumente ersetzen die Quell-/Kurs-/Dry-run-Auswahl aus `.env`.
Die RAM-Grenze wird auch dann und im F-Kindprozess vor Requests geprüft.
Nach konkretem Liveauftrag (Beispiel-ID durch die beauftragte Kurs-ID ersetzen):

```sh
docker compose run --rm --entrypoint panda-live-check sync --quelle panda --kurs 12345
docker compose run --rm --entrypoint panda-live-check sync --quelle paul
docker compose run --rm --entrypoint panda-live-check sync --quelle uni-web
```

Der Image-Einstieg startet genau ein `panda-start`-Kind, verwirft dessen rohe stdout/stderr
und verwendet die vorhandene strenge Logauswertung. Kein Neustart oder zusätzlicher Login.
Eine frische `PANDA_LAUF_ID` korreliert ausschließlich den eigenen Lauf. Alte, fremde,
ungültige oder unvollständige Logs bestätigen keinen Erfolg. Quellfehler-/Signalstatus bleibt;
ein Quellerfolg ohne gültigen Beleg wird 1. Der Pilot schreibt den globalen Monatskalender-
Fortschritt nicht fort, damit ein späterer Gesamtlauf fremde Termine nachliest.

Ein vorhandenes Volume-Log rein offline auswerten, mit vorhandenem Image und ohne Build/Pull:

```sh
docker compose run --rm --no-deps --pull never --entrypoint panda-live-check sync --quelle panda --kurs 12345 --bericht logs/20261028T120000Z.log
```

Die Auswahl und der Logname sind Beispiele. Kein Init, Quelllauf, Transport oder Zugangslader;
der readonly `.env`-Mount allein lädt keine Zugangsdaten. Der Bericht enthält nur feste
Kennungen, Fehlercodes und Zahlen, keine Namen, Pfade, URLs, Titel oder Rohzeilen.
Pflichtfelder, Quellregelzugehörigkeit und Requestabschlüsse werden gegengeprüft.
Bodytransfer und RAM-Spitzen bleiben `nicht_gemessen`. UI-/Geräte- und private Hashprüfungen
bleiben Operatoraufgaben nach [AP F](docs/plans/AP-F.md). Berichte privat unversioniert halten.

### Exit-Codes

Die Prozesscodes sind `0` für vollständig, `1` für Fehler/unvollständig, `2` für
zurückgestellte Löschungen (AP G) und `4` für ungültigen Aufruf, Zugang oder Speicherrechte.
`docker compose run` gibt den Prozessstatus zurück. Der Compose-Client bei `up` hat eine
eigene Exit-Semantik; der angezeigte Containerstatus zeigt den tatsächlichen Jobabschluss.

## Entwicklung

Nur für Entwicklung und Tests, keine Betriebsvoraussetzung:

```sh
uv sync
uv run pytest -q                 # Tests erreichen nur 127.0.0.1
git config core.hooksPath .githooks
```

## Videos

Die Medienverarbeitung lädt erst alle Quellen und kodiert anschließend nacheinander.
Videos werden als normales MP4 mit `faststart` gespeichert: H.264, CRF 27,
Preset `veryslow`, maximal 1280×720 ohne Hochskalieren und mit erhaltenem Seitenverhältnis.
Audio wird nur kopiert, wenn alle ausgegebenen Tonspuren nachweislich AAC sind;
sonst werden sie in AAC mit 128 kbit/s umgewandelt.
YouTube verwendet ausschließlich die gepinnte yt-dlp-Version ohne JS-Runtime,
Konto oder Cookies und sendet jeden Request durch die Request-Policy.

Bestätigte ViMP-Videos werden bei ausschließlich geändertem Zugriffs-Token nach gleicher
Quellversion und lokalem Hash ohne Medienbody oder erneute Kodierung übernommen. Ältere
Bestände können beim Übergang einmaliges Laden/Kodieren erfordern; Details in AP-E §2.4.
Für bestätigte ViMP-Encodes wird außerdem der Originalquellhash gespeichert: Bei gleichen
Quellbytes entfällt nach einem notwendigen vollständigen Neuabruf die Kodierung, der Download bleibt.
Ältere Versionen ohne `quellinhalt_sha256`-Unterstützung können angereicherten State nicht lesen.
Ein Rollback verlangt bei beendetem Lauf kontrolliertes Entfernen ausschließlich dieses optionalen
Feldes; damit geht der zusätzliche Optimierungsnachweis verloren. Kein automatischer Downgrade.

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
