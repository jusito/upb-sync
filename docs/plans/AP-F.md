# Plan AP F: Live-Pilot und Abnahme

Nachtrag D58–D61 (Entwurf 2026-11-03): [Medien-zweistufig](Medien-zweistufig.md) ersetzt in §4 „Erst alle
Downloads, dann nacheinander kodieren“ samt Plattenannahme und in §6 den ffmpeg-Beleg aus dem Sync-Lauf:
Kodierung und ffmpeg-Belege kommen aus dem Kodierdienst (§6.4, §7.3, Live L1–L3 dort; spec §8 Live, O20).

Status: **Offline-Vorbereitung F-1/F-1a/F-2 umgesetzt, 2026-10-28; unabhängiges Review und F-3-Imageprüfung durch Root ausstehend, kein Liveauftrag erteilt.** Grundlage:
[Intent](../intent.md), [Spec](../spec.md) §2–§9, [Request-Policy](../request-policy.md),
[Entscheidungen](../decisions.md) D28, D38–D56, [Nebenwirkungen](../nebenwirkungen.md),
[AP A](AP-A.md), [AP B](AP-B.md), [AP C](AP-C.md), [AP D](AP-D.md), [AP E](AP-E.md)
und [offene Umsetzungsfragen](notes-from-spec.md#9-live-checks-für-die-umsetzung).

## 1. Verbraucherziel und Grenze

Als Student will ich die lokalen Dateien, Anweisungen, Ankündigungen und Termine mit
meiner tatsächlichen Uni-Sicht vergleichen und die gespeicherten Vorlesungsvideos auf meinen
Geräten nutzen können. F soll die durch Fixtures offen gebliebenen Verträge am echten System
prüfen und einen belegbaren Abnahmestand liefern, bevor der regelmäßige Gesamtsync aus G folgt.

Zuerst läuft **ein gezielt ausgewählter PANDA-Kurs**, danach dessen Wiederholungs- und
Integritätsprüfung. PAUL und Uni-Web werden getrennt geprüft. Ein größerer PANDA-Lauf folgt
nur nach erfolgreichem Pilot und im Umfang des konkreten Liveauftrags. Alle Prüfungen bleiben
lesend nach der bestehenden Policy; D41, D55 und D56 stehen fest. Aus diesem Plan folgt weder
eine Liveberechtigung noch eine erneute Genehmigung bereits entschiedener Nebenwirkungen.

**Jetzt erlaubt:** lokale Vertragsprüfung, Planreview und später separat beauftragte
Offline-Vorbereitung. **Erst nach konkretem F-Liveauftrag:** Nutzer/Operator stellt ein bereits
lokal gepflegte Operator-`.env` bereit (D57) und führt die beschriebene Sequenz aus (D28).
Der Auftrag kann die Sequenz einschließlich Wiederholung, gezielter lokaler Reparaturprobe und
anschließendem größeren Lauf gemeinsam umfassen; keine Einzelrückfrage je erlaubtem Request.
Keine Passwörter, Cookie-Werte, Tokens oder Sessionwerte an Agenten oder in Berichte geben.

F baut keine neue Konfigurationsplattform, keinen Scheduler, keinen Health- oder Löschcontroller.
Aufbewahrung, H2–H4, Erstlauf-Löschsteuerung und Zeitplan bleiben G. Die Adapter übergeben bis G
`loeschen=frozenset()`: Erfolg in F beweist deshalb keine Lösch-/Aufbewahrungsabnahme aus E5.
Quiz-/Reviewseiten und Workshopseiten bleiben gesperrt; fehlende Inhalte daraus gelten als
bekannte Vertragsgrenze, nicht als Anlass zum Öffnen dieser Seiten.

## 2. Offline festgestellter Stand und Vorbereitungslücken

Die Umsetzung basiert auf dem integrierten A–E-Stand **ece8b6fb48337e9831b0895bce758ebaccf2e5bd**.
Die B-Reviewfixes sind dort gemergt; die folgenden Verträge wurden daran erneut gelesen.
Image-ID und abschließenden F-3-Nachweis dokumentiert Root separat; hier wird kein Livebeleg behauptet.

| Beobachtet im lokalen Artefakt | Bedeutung für F |
|---|---|
| `src/panda_sync/cli.py`: `--source {panda,paul,uni-web}`, `--dry-run`, jetzt `--course <courseid>` nur mit `--source panda` | Pilot vor Kursabrufen; ohne Auswahl weiterhin alle gewählten Adapter/Kurse. |
| `sources/panda/__init__.py`: `PandaQuelle(kurs_optionen=None, grenzen=(), jetzt=None, kurs=None)`; Auswahl erst nach vollständiger Inventur | `kurs_optionen` steuert Zuordnung, nicht Auswahl. `config/kurse.yaml`-Parser gehört G. |
| B liest `allincludinghidden` und `inprogress`, dann kursweise Rolle/Inhalte; Kalender P8–P10 und P11 mit `courseid=1` | Auch ein Inhalts-Pilot benötigt die gesamte Kursliste und den globalen Kalender. Diesen tatsächlichen Remoteumfang nennen. |
| C `events/panda.py`: `PandaZiele.kurse` begrenzt Kursziele; vollständige Kurznamenzuordnung erkennt ausgeschlossene Kurse; allgemeine Termine bleiben möglich | Beim Filtern die vollständige Kurznamenzuordnung erhalten. Bekannte fremde Kurstermine dürfen nicht als allgemeine Termine ausweichen. Mehrdeutige/unzuordenbare ICS-Kategorien können weiterhin allgemeine Termine liefern. |
| `compose.yaml`, `secret/credentials.py`: lokale `.env` als readonly Datei-Secret mit zwei streng quotierten IMT-Werten (D57) | Operator pflegt nur selbst die Eingabe; für Runtime-UID/GID lesbar. Keine Werte an Agenten. Legacy-Dateiformat bleibt im direkten CLI-Weg. |
| `initialize-storage`, Compose: vier benannte Volumes, Runtime-UID/GID; Altbestand nur per `compose.bind.yaml` opt-in | Kein Hostprep. Eigener leerer F-Bestand; Init sieht alte Bind-Verzeichnisse nicht und ändert deren Rechte nicht. |
| `scripts/runtime/live_check.py` im Image → `panda-start` → CLI; Auswertung `output/pilot_report.py` | Genau ein Kind, frühe RAM-Prüfung auch bei expliziten Argumenten, rohe Ausgabe verworfen. Offlinebericht mit vorhandenem Image und `--no-deps --pull never`; kein Host-Python. |
| `output/log.py`: feste typisierte Positivliste plus `SecretRegister`; Netzlog enthält Regel-ID, Status, Dauer, keine URLs/Bodies. CLI klassifiziert die zurückgegebenen `Bereich`-Objekte in feste Logkennungen vor der Exitberechnung. | Nur dieser Pfad darf Livebelege liefern. Neue Bereichsabschlüsse und deren Anzahl erlauben den begrenzten F-2a-Nachweis; frühere Logs ohne diese Ereignisse bleiben unvollständig. Logs beweisen keine unbekannten Servernebenwirkungen und zeigen nicht den vollständigen HTTP-Inhalt. |
| `media/sync.py`, `download.py`: Dry-run sendet Requests, plant Downloads/Kodierungen; `subprocesses.py` loggt erfolgreiche ffmpeg-Dauer | `--dry-run` ist ein echter lesender Netzlauf mit Login und Logs, kein Offline-Modus und kein vollständiger Mediennachweis. Bodytransfer- und RAM-Spitzen sind nicht vollständig geloggt. |
| `pyproject.toml`: `yt-dlp==2026.10.26`; E nutzt Policy-Handler, keine JS-Runtime | O12 muss genau zur tatsächlich verwendeten Version/Image-ID gehören. Kein direkter yt-dlp-CLI-Aufruf als Ausweichweg. |

**Annahmen:** Der Operator kann im ausgewählten Kurs Studierendensicht nachweisen und die
PANDA-Profilzeitzone ist bereits Europe/Berlin. Der Kurs enthält möglichst repräsentative
Dateien, Seitentext, Ankündigungen, ein unbewertetes Assignment sowie Medien.
**Unbekannt:** tatsächliches Markup, vollständiges Medienangebot, Quellvalidatoren, Dauer,
Speicherbedarf und Geräteverhalten. Nichts davon ist hier live geprüft. Wenn ein Kurs nicht
alle Medienquellen enthält, beginnt F trotzdem mit genau diesem Pilot; fehlende Quellen
brauchen später einen weiteren ausdrücklich benannten Kurs, keine beliebige Suche im Konto.

## 3. Offline-Vorbereitung vor Live

F-1/F-1a/F-2 sind im getrennt beauftragten Offline-Worktree test-first umgesetzt.
Unabhängiges Codex-Review und Integration nach AGENTS.md liegen bei Root; F-3 prüft Root am
konkreten Image. Bestehende A–E-Grenzen bleiben erhalten. Sämtliche Live-Schritte bleiben offen.

| Schritt | Konkretes Ergebnis | Verifikation / Abbruchkriterium |
|---|---|---|
| F-0: A–E-Stand festhalten | B-Reviewfixes und Merge sind abgeschlossen; tatsächlichen Commit, Image-ID und Pins notieren. Öffentliche B/C/D/E-Aufrufe mit §2 abgleichen. | Gesamte Offline-Suite und vorhandener Runtime-Smoke auf integriertem Stand grün. Offene B-Befunde oder abweichender ungeprüfter Vertrag → noch kein Live. Dieser Entwurf behauptet keinen solchen Testlauf. |
| F-1: sicherer Kurs-Pilot | **Implementiertes CLI-Argument** `--course <courseid>`, ausschließlich zusammen mit `--source panda`; eine positive Kurs-ID, keine Titelsuche. CLI übergibt die Auswahl schmal an `PandaQuelle`. Ohne Argument bleibt der vorhandene Gesamtlauf unverändert. Filter unmittelbar nach vollständig gelesener Kursliste und **vor** `_kurs`, Rollen-/P13-, Inhalts- und Medienabrufen anwenden. | `tests/test_cli.py` und B-Ende-zu-Ende-Test zuerst rot: ungültiger Wert/fehlende PANDA-Quelle → Exit 4, Δ0 Requests; unbekannte ID oder unvollständige Kursliste → Exit 1, kein Kursabruf. Zwei Kurse im Mock: nur gewählte ID erhält kursbezogene Requests/Schreibzugriffe, ungewählter Bestand bleibt bytegleich. |
| F-1a: Kalender-/Stategrenze erhalten | Nur gewählten Kurs an C/E übergeben; vollständige, eindeutige Kurznamenzuordnung aller Kurse für C beibehalten. Die Auswahl darf keine Vollständigkeit aller Kurse oder spätere Löschfreigabe vortäuschen. Globale Kalender-Requests und echte allgemeine Termine bleiben im Pilot. Der globale Monatskalender-Abrufstand wird im ausgewählten Pilot nicht fortgeschrieben; spätere Gesamtläufe müssen fremde Kurstermine nachlesen. | Mock mit gewähltem, ungewähltem und allgemeinem Event: nur gewähltes Kursziel und erlaubter Allgemeinbestand; keine fremden Kursdateien, keine Löschung, keine Rollenänderung ungewählter Kurse. Wiederholung und Dry-run: `data/`, `submissions/`, `state/` im Dry-run bytegleich; Logs sind erlaubt. |
| F-2: vorhandenen Spec-Auftrag konkretisieren | `panda-live-check` als direkt aufrufbarer Image-Einstieg (D57): **genau ein** ausgewählter Quelllauf pro Aufruf; PANDA-Pilot verlangt die Kurs-ID. Bestehenden Compose-/CLI-Weg nutzen, Exitstatus bewahren, keine Wiederholschleife, kein zweiter Login. Berichtsbildung fachlich darunter im Paket, damit Positivlisten/Secretwege wiederverwendet werden. Vorhandene produktive Adapter verwenden, keine zweite Login-/Transportimplementierung. | Python-Syntax, `--help` ohne Secret/Netz; Mock-/CLI-Tests für Erfolg, Exit 1/4, Signal/Timeout und A3-Fehler: genau ein Prozesslauf, kein Neustart. Kein `set -x`, kein `tee` oder persistierender Mitschnitt roher Docker-/Bibliotheksausgabe; rohe externe Fehlermeldungen verwerfen, nur feste Fehlercodes ausgeben. |
| F-2a: begrenzter Bericht | Nur Zahlen, feste Struktur-/Prüfkennungen und Fehlercodes; Quellen, Laufbezug, Bereichsvollständigkeit, Requests je Regel, Ablehnungszahl, erfolgreiche ffmpeg-Aufrufe/-Dauern und geprüfte Bestandszahlen. Für Bereichsvollständigkeit im bestehenden CLI-Abschluss die vorhandenen `Bereich`-Ergebnisse als feste Kennungen über `Log.ereignis` ausgeben (Quelle, bekannter Bereichstyp, Zustand, numerische Kurs-ID); vorhandene Felder/Prüfer nutzen, keine ungeprüften Bereichsnamen oder neue Freitextfelder. Keine Behauptung einer Vollbereichsliste aus früheren Logs ohne Abschlussereignisse. Kein Weiterreichen von Titeln, Pfaden mit Kursnamen, Links oder Quelltexten. UI-Ergebnisse lokal als bestanden/abweichend/nicht beobachtbar erfassen. Auswahl der lokalen Hash-/Reparaturprobe über IDs und geprüfte Zielpfade, nie über ungeprüfte Quellpfade; Hashwerte nur privat zur Gleichheitsprüfung, im Bericht nur Resultat/Zähler. Bericht bleibt ignoriert. | Synthetische Secret-/Namenswerte in jedem Eingabekanal: kein Treffer in Bericht, stderr, Dateinamen oder Temp. Unbekannte Logfelder/ungültige Zeilen oder fehlende erwartete Bereichskennungen → Bericht unvollständig, nie Rohzeile ausgeben. Mock mit gemischt vollständigen/unvollständigen Bereichen muss den Unterschied trotz gleicher Gesamt-Exitcodes erhalten. Reine Berichtsauswertung vorhandener Logs startet weder Netzlauf noch Secret-Lader. |
| F-3: Laufzeitweg ohne Live absichern | Aktuelles Image lokal bereitstellen; Docker-Build nur als gesonderte Paket-/Imagebeschaffung, kein Uni-/YouTube-Test. Laufzeit-Smoke mit `/dev/null` als Secret und `--network none`. | `--help` → 0; PANDA/PAUL ohne Secret → 4 vor Requests; Compose-Konfiguration `--quiet` → 0, keine Konfiguration/Umgebung ausgeben. Image hat ffmpeg, keine JS-Runtime. Bei fehlenden lokalen Buildabhängigkeiten nicht als Offline-Nachweis ausgeben. |

**Spec-Auswirkung:** F-1 ergänzt den öffentlichen Aufruf aus Spec §6 um die optionale,
quellengebundene Kursauswahl und beschreibt die eingeschränkte Vollständigkeit. F-1a benennt
die verbleibenden globalen Kalenderabrufe; D3 „alle Kurse“ bleibt der Normalbetrieb. §8 bekommt
die Reihenfolge Pilot vor größerem Lauf, nicht eine abgeschwächte Endabnahme. F-2 erfüllt den
schon verlangten Skriptvertrag. Diese engen Ergänzungen sind im getrennten Auftrag sichtbar
zu reviewen; D41 regelt das weitere Vorgehen. **Keine Request-Policy-Erweiterung nötig.**
D57 ersetzt den Hostskriptpfad durch den Image-Einstieg; keine zusätzliche Betriebsplattform.

Der Bericht korreliert genau ein neu entstandenes Log mit einer frischen `PANDA_RUN_ID`
(16 kleine Hexziffern) und Auswahl; vorhandene/fremde Logs bestätigen den Lauf nicht.
`--report logs/<zeitstempel>.log` mit `--no-deps --pull never` und vorhandenem Image wertet nur die Datei aus, ohne Build/Pull oder Secret-/Netzweg.
Wandzeit kommt aus den Logzeitstempeln, Bestandszahlen betreffen tatsächlich bestätigte
Mediendateien. UI-Ergebnisse und private Hash-/Reparaturproben bleiben Operatornachweise;
keine zusätzliche Mess-/Telemetrieplattform. Der Bericht darf lokal unter `.local/` gespeichert werden.
Requestereignisse benötigen ihre Pflichtfelder und eine zur Quelle passende Regel. Ein
festes `net_completion`-Ereignis aus dem vorhandenen Logweg gleicht tatsächliche gesendete
und abgelehnte Requestzahlen ab. `chain_ended` und `destination_read_only` sind reguläre
geprüfte Nicht-Requests und zählen nicht mit. Fehlender/inkonsistenter Abschluss bleibt unvollständig.
Fehler-/Signalstatus bleibt erhalten; Quellerfolg ohne gültigen Bericht wird Exit 1.

## 4. Operatorinputs und Kosten vor dem F-Auftrag

Der konkrete Auftrag benennt Checkout/Image, **eine numerische Pilot-Kurs-ID**, zulässige
Quellen und den Umfang der anschließenden größeren Prüfung. Dazu kommen Geräte/Player für die
Abnahme, ein Zeitfenster, freier Plattenplatz und verfügbarer RAM sowie bei Bedarf weitere
Kurs-IDs für bislang fehlende Medienquellen. Diese Angaben enthalten keine Zugangsdaten.

Der Operator pflegt selbst seine ignorierte lokale `.env` nach der Vorlage (D57).
Die Runtime-UID/GID muss diese readonly Eingabe lesen können. Keine echten Werte durch
Agenten prüfen, kopieren oder anzeigen. Compose initialisiert neue benannte Volumes;
Altbestände nur ausdrücklich mit `compose.bind.yaml` weiterverwenden, ohne Rechtekorrektur.
Nur die gepflegte `config/deadline-rules.yaml` wird verwendet; kein erfundener
`kurse.yaml`-Pilotfilter. Bestehender Zustand wird vorher lokal gesichert; Backups enthalten
Kursinhalte und bleiben privat und unversioniert.

Kostenannahmen vorab durch tatsächliche Pilotwerte ersetzen:

- Kursliste und PANDA-Kalender sind global; ungefähr 13 Monatsansichten sind **eine
  Planung aus dem bisherigen Vertrag**, keine gemessene Requestzahl. Erstlauf beginnt am
  Semesteranfang. PAUL exportiert jeden angebotenen Zielmonat bis Semesterende und liest
  aktuelle/spätere Prüfungssemester, also mehr als die eine UI-Stichprobe.
- Der Pilot verarbeitet alle erlaubten Medien des gewählten Kurses. Es existiert kein
  Medienmengenlimit. Umfang anhand der UI vor dem Lauf einschätzen; zu großer Kurs → kleineren
  Pilot wählen, nicht auf einen ungeprüften Download-Schalter vertrauen. Jeder zusätzliche
  Dry-run verursacht erneut Login-/Seiten-/Metadatenrequests.
- Erst **alle Downloads**, dann nacheinander kodieren; maximal ein ffmpeg, x264 darf alle Kerne
  nutzen. `veryslow` kann lange dauern. Frühere D20-/E-Schätzungen sind keine Messung dieses
  Servers und keine Speicher-/Laufzeitgarantie für 720p.
- Platte benötigt die Summe der heruntergeladenen Quellen/Spuren in `state/teile/`, geprüfte
  Zieldateien, temporäre Zielkopie und ggf. alte Dateien. Da die Quellen vor der Kodierung
  gesammelt werden, genügt nicht bloß Platz für ein einzelnes Video. Vor und nach dem Pilot
  Gesamtbelegung und Spitzen soweit tatsächlich gemessen notieren, ohne Dateinamen auszugeben.
- `PANDA_VIDEO_MAX_MIB=2048` bleibt die **2-GiB-memfd-Ausgabegrenze je Video**, kein
  Container-RAM-Limit. RAM braucht zusätzlich Encoder und Prozessreserve. Swap ist nach D55
  Betriebsfrage. Zu wenig Platz/RAM oder `video_too_large` → unvollständig, Bestand erhalten,
  Ursache klären; Grenze nicht still erhöhen.

Der Bericht nennt Wandzeit, vorhandene Dauern erfolgreicher ffmpeg-Aufrufe, Bestandsgrößen und nur tatsächlich
beobachtete Ressourcenwerte mit Messmethode. Das bestehende Netzlog misst Requestdauer bis
Antwortkopf, nicht vollständige Downloadbytes/-zeit. Fehlende Bytezähler oder RAM-Spitzen
heißen **nicht gemessen**, nie „0“; hierfür keinen ungeprüften Proxy/Trace einsetzen.

## 5. Spätere Live-Sequenz: Schritt → Verifikation → Stop

Die folgenden Schritte werden **jetzt nicht ausgeführt**. Der implementierte PANDA-Aufruf ist
`docker compose run --rm sync --source panda --course <courseid>`, der kontrollierte Einstieg
`docker compose run --rm --entrypoint panda-live-check sync --source panda --course <courseid>`. Unabhängiges Review, F-3 und ein
konkreter Liveauftrag stehen vor seiner Liveverwendung. Weitere Quellaufrufe sind
`docker compose run --rm sync --source paul` und `… --source uni-web`.
Der Live-Check-Einstieg führt diese Läufe kontrolliert aus; ein Aufruf darf sie nicht zusätzlich
automatisch wiederholen. Ein Dry-run vor dem schreibenden Lauf ist optional, falls er eine
konkrete offene Frage zu geplanten Änderungen beantwortet; er zählt als eigener Live-Lauf.

| Schritt | Verifikation / Erfolg | Stop und Bestandsschutz |
|---|---|---|
| F-4: Uni-Web einzeln | W1/W2 nach Policy, Semester-/Vorlesungszeiten gegen die beiden freigegebenen Seiten prüfen. `allgemein/termine.json`, Vorlesungsfrei-Zeilen, State-Grenzen und Regeltermine passen. `verbindlich:false` bei Regeln; `geprueft` nur nach tatsächlichem fachlichen Vergleich fortschreiben. | Unbekannte Tabelle, fehlender Pflichtbezug, ungültige Regel oder `rules_check` ungeklärt → keine volle Fristenabnahme. Keine beliebige Linknavigation durch den Bot. Bestehende Termine bleiben. |
| F-5: PANDA-Pilot | Genau ein P2; vollständige Kursliste inkl. dashboardversteckter Kurse. Gewählter Kurs hat positiven Rollennachweis und nur danach Inhalt. Numerische IDs, Zahl der Abschnitte/Unterabschnitte/Aktivitäten, erlaubte Dateien, sichtbare Beschreibungen, Seitentexte und alle Ankündigungsseiten mit UI abgleichen. Kurs-/Aktivitäts-ID-Suffixe und Semesterpfad stimmen. | Loginfehler, Timeout beim Login, Passwortwechsel, Sitzungsverlust, unbekannte Struktur oder Policyablehnung → keine Erweiterung des Umfangs. Kein zweites P2, kein automatischer Neustart. Unklare Rolle → Exit 1; belegte Lehrendenrolle wird übersprungen (D54), ist aber kein erfolgreicher Studierenden-Pilot. |
| F-5a: Rolle/A1 und Erhalt | Policy R/A1 aus tatsächlichem B-Vertrag: vor Rolle nur get_state/check_updates und P13; Assignment nur ohne grades-Datensatz und ohne Bewertung in P13. Bereits bewertetes Assignment: Bewertung/Feedback aus Übersicht; keine Aufgabenseite. Vorhandene Exporte gemäß D40 erhalten; `submissions/` nur leere neue Ordner. | Keine künstliche Abgabe, Bewertung, Rollen- oder Präferenzänderung erzeugen. Fehlende Gegenfälle nicht live simulieren; Offlinebelege referenzieren und live „nicht beobachtet“ eintragen. Kein Quiz-/Review-/Workshopabruf, keine Abgabekommentare. |
| F-6: PANDA-Termine | ICS, Monatsansicht und sichtbare Kurs-/zulässige Assignmentdaten mit der UI vergleichen: gleicher Termin einmal; Quell-ID stabil, Typ/cmid aus Metadaten oder offen. UTC→Berlin mit Offset des Ereignisses, ganztägig ohne ergänzte Uhrzeit. Profilzeitzone muss passen; bei Abweichung keinen Profilwechsel durch den Bot. Aktuelles und ggf. künftiges Semester prüfen. | Fehlendes Datum/Metadaten, widersprüchliche Zeit oder unbekannte Zeitzone ausdrücklich erfassen. Nicht als vollständig abnehmen. Nachträgliche Termine im angebrochenen Monat nur bei natürlich vorhandener Änderung prüfen; keine Remote-Erzeugung. |
| F-7: Medien nach Quelle | Je eine tatsächlich im erlaubten Kurs verlinkte direkte PANDA-MP4, ViMP und YouTube vollständig speichern; nicht nur Link/Dateiexistenz prüfen. MP4 H.264/AAC, CRF 27/veryslow aus bestehendem Encodervertrag, Ausgabe ≤1280×720, gerade Maße, Seitenverhältnis und kein Upscale; faststart, Dauer und Ton prüfen (§6). | Fehlende Quelle bleibt offen; gegebenenfalls weiterer benannter Kurs nach dem Pilot. Kein beliebiger YouTube-Testlink. ViMP weiterhin V1→V2→V3; O3-Variante ohne V2 ist kein regulärer Pilot und wird nicht beiläufig eingebaut. |
| F-8: PAUL einzeln | Genau ein A3, `RememberLogin=false`; reguläre Kette, aktuelle/spätere Prüfungslisten und alle Zielmonate. UI-Stichprobe je Semester/Monat gegen `allgemein/termine.json` und `stundenplan.json`: Datum, Raum, unbekannte Zeiten, LV-Zuordnung nur eindeutig; Regeln unverbindlich und T−2 als Datum mit Vorbehalt. | **A3-Fehler oder Timeout: sofort Exit 1, kein neuer Login im selben oder automatisch neu gestarteten Lauf.** Operator klärt Ursache vor einem bewussten neuen Auftrag/Aufruf. Keine An-/Abmeldung, EXAMDETAILS, COURSEDETAILS oder anderen gesperrten Ziele. Leeres ungeklärtes Prüfungssemester bleibt unvollständig, nicht „erfolgreich leer“. |
| F-9: unveränderte Wiederholung | Derselbe Pilot und PAUL nochmals bewusst starten, nur nach erfolgreichem ersten Loginlauf. Vorher/nachher private SHA-256-Manifeste über Nutzdaten, bestätigte Medien und Abgaben vergleichen, keine Inhalte im Bericht. Gleiches Medium + gleiche Quellidentität/Validator + intakte Datei → keine Neukodierung, gleicher Medienhash. PAUL-O4: IDs/UIDs desselben Monats vergleichen, nur Gleichheit/Anzahlen berichten. | Neue signierte URI zählt konservativ als neue Quelle und darf erneut laden; keine pauschale Zusage „0 Downloads“. Ohne Validatoren Wiederabruf erlaubt, Ersatz nur bei Inhaltsänderung. Termin-`abgerufen` und Laufstate dürfen sich ändern; nicht den gesamten Baum als bytegleich fordern. Unerklärte neue Kodierung oder Identitätswechsel → Befund, keine Skalierung. |
| F-10: gezielte lokale Integritätsprobe | Im eigens dafür genutzten Pilotbestand eine bekannte gespiegelte Datei lokal verändern und eine andere löschen; mindestens eine Medienprobe sowie eine `data/…/termine.json` mit gültiger State-Kopie. Nach erneutem autorisiertem Pilotlauf: wiederhergestellt, Medienhash entspricht State, Termindatei entspricht maßgeblichem Bestand, `integrity_restored` wo vorgesehen. `submissions/` vor/nach identisch. | Nur `data/`, nie `state/`, `submissions/` oder Remotezustand absichtlich ändern. Quelländerung zwischen Läufen → Vergleich neu bewerten, nicht alten Hash erzwingen. Fehler/Abbruch erhält die letzte gültige Datei; keine vollständige Transaktionsgarantie über den gesamten Lauf behaupten. |
| F-11: größere Lesestichprobe und Übergabe | Nach erfolgreichen F-5–F-10 und innerhalb des Liveauftrags: PANDA ohne Kursfilter. Nach Spec §8 alle eingeschriebenen Kurse inventarisieren; Rollenfilter erklären übersprungene Kurse. Falsche/fehlende Kurszuordnung und Medienkosten anhand Pilotwerten prüfen. Ergebnis bleibt ohne Löschfreigabe. | Ist nur der Pilot beauftragt, endet F hier mit überprüfbarem Zwischenstand; größere Abnahme bleibt offen. Ungeklärte Pilotabweichung → kein größerer Lauf. Automatischer Regelbetrieb, Löschungen und Aufbewahrung bleiben G. |

**UI-Abgleich:** Der Nutzer vergleicht in seiner normalen Oberfläche und meldet nur
Prüfkennungen, Anzahlen und Abweichungsarten. Kein Browser-Scraping mit seiner Session,
keine HAR-Aufzeichnung, keine ungeschwärzten Screenshots/Seiten-/Header-/Bodydumps.
Unbekanntes Markup wird zunächst als feste Fehlerkennung behandelt. Falls ein neues Fixture
nötig ist, separat nach dem bestehenden Redaktions-/Prüfverfahren vorbereiten; F erfindet
keinen Rohdumpweg. UI-Navigation zu gesperrten oder fachlich schreibenden Seiten wird für
den Nachweis nicht verlangt. Der erfolgreiche Lauf und die Offline-Requesttests stützen
A1/Rolle; das knappe Live-Log allein beweist deren vollständige Requestparameter nicht.

## 6. Verpflichtende YouTube- und Geräteabnahme

**O12 / S5 bleibt Pflicht:** gepinnte Version/Image notieren; ein aus PANDA stammendes
Einzelvideo über den produktiven B→E→PolicyClient-Weg vollständig laden und kodieren.
Das zugehörige JSONL-Log enthält jeden gesendeten und abgelehnten Request; im erfolgreichen
Nachweis nur Y1–Y3 für YouTube, **keine Ablehnung**, keine Lücke/Filterfehlermeldung.
Y1/Y2/Y3-Zählungen und ffmpeg-Erfolg mit dem bestätigten Medium zusammen belegen; ein
Watch-/Playeraufruf oder Dry-run reicht nicht. Berichtsauswertung muss auch Ablehnungen
ohne Regel-ID erfassen, nicht nur Y-Zeilen zählen. Kein Konto, Cookie, Authorization,
Browser-Cookieimport, Plugin, JS-Runtime oder direkter Netzwerkweg außerhalb der Policy.

Fehlen Formate oder verlangt YouTube Consent/Fremdhost/JS: Bereich unvollständig,
O12 **nicht erfüllt**. Keine Umgehung und kein Versionsupdate während des Nachweises.
Notwendige Änderung mit konkretem Befund separat reviewen; bei Versionswechsel S5/O12 neu.
Dies öffnet D32/D55/D56 nicht erneut, sondern hält deren Abnahmebedingung ein.

**Geräteabnahme / D55:** Der Nutzer benennt die relevanten Geräte/Player und prüft je ein
Video **jeder vorhandenen Quelle** auf jedem vorgesehenen Gerät: Daueranzeige plausibel,
Start, Sprung etwa in die Mitte und nahe ans Ende, zurück zum Anfang, synchroner Ton an
mehreren Stellen, verständlicher Ton und lesbarer Folientext. Ergebnis je Quelle/Gerät als
bestanden/abweichend/offen. Ein fehlendes Quellvideo oder Gerät bleibt offen.
Lokale technische Medienprüfung nur mit ausgewählten Feldern (Codec, Maße, Dauer,
Spurzeiten, moov-vor-mdat), keine Tags-/Metadaten-Komplettausgabe. E hat die synthetische
120-s-/Keyframeprüfung; sie ersetzt diese echte Abnahme nicht.

## 7. Offene Fakten und erlaubter Klärungsumfang

| Frage | F-Beleg oder bewusste Grenze |
|---|---|
| O1/O2 | Zahlen aus all-Export/Monatsansicht und sichtbare Kalenderkategorien des Pilotkurses vergleichen; kein zusätzlicher ungeprüfter `courses`-Export. Noch fehlende Kategorien offen lassen. |
| O3 | Regulären ViMP-Pfad belegen. Notwendigkeit von V2 bleibt ohne gesonderten, policykonformen Vergleich unbekannt; V2 bleibt eingeschaltet. |
| O4/O5/O7 | Zwei PAUL-Exporte, vorläufige Prüfungs-ID und eindeutige LV-/Semesterzuordnung gegen UI prüfen. Keine Session-/Exportlinks für O5 ausgeben. Bei fehlender stabiler ID bleibt `id-vorlaeufig`; SS-Kürzel nur bei tatsächlicher Beobachtung bestätigen. |
| O6/O17/O19 | COURSEDETAILS und Testseiten bleiben gesperrt. Kein F-Aufruf zur Ermittlung eines offenen Versuchs; Overrides nur aus erlaubten Kalender-/Kursdaten beobachten. Keine stillschweigende Policyerweiterung. |
| O8/O9/O10 | Vorhandenes Download-/resource-/Loginverhalten beobachten. Kein HEAD/If-Range/If-None-Match und kein zusätzliches Formularfeld erlauben. O8-Hashgleichheit ist keine Voraussetzung der bestehenden ETag-Strategie. |
| O11 | Rechts-/Stichtagsfrage bleibt beim Nutzer bzw. belastbarer Auskunft; F ergänzt keine Uhrzeit und deutet `00:01–23:59` nicht um. |
| O13/O15/O16/O18 | Eigene Abgabedatei nur aus erlaubter unbewerteter Seite; Feedback/Bilder nur aus erlaubter Übersicht. Fehlende Feedbackspalte oder Reviewfrist kann ungeklärt bleiben; D40 gilt. Testreview dafür nicht abrufen. |
| O-D1/O-D2 | Echtes A2-Formular durch regulären Login validieren, Mehrfachexport C5/C7 ohne erneutes C4 beobachten. Formularabweichung scheitert vor A3; Exportabweichung blockiert betroffenen Monat, kein neuer Login. |
| O-D3/O-D4/O-D5/O-D6 | Echte Leerliste, Monatskürzel, Prüfungen im ICS und Bedeutung einer Zeile „Anmelden“ nur bei ohnehin vorliegender UI beobachten. Ohne Beleg bleibt Leerliste unvollständig; unbekannte Zeit offen; eine ICS-Sitzung nicht heuristisch zur Prüfung umdeuten. O-D6 ist fachliche Nutzerklärung, kein Klick auf „Anmelden“. |

Nicht jede Faktenfrage muss durch eine neue Liveprobe geschlossen werden. Der Bericht trennt
**Beobachtung** (Lauf/Quelle/Methode und Ergebnis), **Annahme** (Grundlage und verbleibendes
Risiko) und **unbekannt/nicht beobachtet** (fehlender Beleg, geltender Fallback).
Neue erlaubte technische Merker nach D46 nur dokumentieren; eine neue fachliche Handlung
oder Wirkung für andere Personen bleibt nach dem vorhandenen Sicherheitsvertrag gesperrt.

## 8. Abnahmebericht und Definition of Done

Der ignorierte Arbeitsstand führt je F-Schritt Status, nächsten Schritt, Quelle des Auftrags,
Commit/Image/Pins, Laufbezug, beobachtete Ergebnisse und offene Fakten. Ein an Agenten
weitergebbarer Bericht enthält ausschließlich die in F-2a geprüfte Zusammenfassung;
Kursinhalte und echte Namen bleiben im privaten Bestand, nie in Git. Fachliches dauerhaftes
Wissen wird nach Review in die führenden Dokumente übernommen, lokale Notizen dann verdichtet.

F ist **vollständig abgenommen**, wenn:

- der integrierte A–E-Stand und die kleine Offline-Vorbereitung geprüft sind;
- ein konkreter Liveauftrag vorliegt und die verlangten Läufe ohne Loginwiederholung oder
  unerlaubten Request abgeschlossen sind; Exit 0 allein genügt nicht;
- Pilotstruktur, erlaubte Inhalte, Rolle/A1, D40, Termine/Zeitzone sowie PAUL/Uni-Web mit
  der UI übereinstimmen oder als explizite Vertragsgrenzen belegt sind;
- O12 mit echtem vollständigem Download ohne Ablehnung **und** die Geräteabnahme für jede
  verlangte Medienquelle bestanden sind;
- Wiederholung/Integrität erfolgreich sind und der größere, nach Spec §8 verlangte
  Kursbestand geprüft ist; begrenzter Pilot allein wird als Zwischenstand bezeichnet;
- verbleibende Fakten samt Fallback und gemessene Kosten klar benannt sind. Ungeklärte
  Fragen mit sicherem vereinbartem Fallback dürfen offen bleiben; fehlendes O12,
  Geräteabnahme, unbekannte Rolle/Struktur oder nicht vollständig gelesene PAUL-Bereiche
  werden nicht als Vollabnahme ausgegeben.

Exit 1 bedeutet Fehler/unvollständig, Exit 4 einen nicht gestarteten Lauf. Exit 2 ist für
G-Löschzurückstellung reserviert und kein erwartetes F-Erfolgskriterium. Ein gestoppter
Lauf wird mit Fehlercode und Stand berichtet; erfolgreiche andere Teilbereiche können
bereits aktualisiert sein. Kein automatischer Wiederanlauf zur „Reparatur“ der Abnahme.

**Prüfung dieses Entwurfs:** lokale Vertragsinventur und `git diff --check`; anschließend
unabhängiges Planreview durch Root. Dieser Entwurf enthält keine Laufzeit-, Live-,
O12- oder Geräteabnahmebehauptung und ändert ausschließlich diese Plandatei.
