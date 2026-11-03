# Plan Medien-zweistufig: Original laden, getrennt kodieren, YouTube in Stücken

Status: 2026-11-03, vom Nutzer freigegeben 2026-11-03 nach unabhängigem Claude-Review (D62, keine offenen Befunde). Review nach D62: MZ-1 bis MZ-9 und N-1 bis N-5
eingearbeitet; Fehlerbehandlung nach D63 (verwerfen und neu laden statt sperren), N-6 bis N-9 · Grundlage: [intent.md](../intent.md) (Nachtrag 2026-11-03), [spec.md](../spec.md)
§1, §2, §5.1, §5.2, §6–§9, [request-policy.md](../request-policy.md) §1.6, §1.9, §2.6 (unverändert),
[decisions.md](../decisions.md) D12, D20, D48, D55–D63 · baut auf `main` 131b068 auf · ersetzt Teile von
[AP-E](AP-E.md), [AP-B](AP-B.md), [AP-F](AP-F.md) und [Compose-only](Compose-only.md) (§15).

## 1. Ziel und Abgrenzung

**Ziel (D58–D61):** Der Sync lädt Videos nur unverändert nach `state/teile/`, speichert dauerhafte
Kodieraufträge und startet nie `ffmpeg`; er bleibt schnell. Der Kodierdienst `encode-videos` kodiert die
Aufträge streng nacheinander nach dem unveränderten D12-Vertrag (mit D20, D56) und übernimmt die fertige
Fassung atomar nach `data/`. `data/` sieht nur kodierte Fassungen. YouTube-Spuren kommen in Range-Stücken
zu höchstens 10 MiB; bytegleiche YouTube-Quellen werden nicht erneut kodiert.

**Nicht in diesem Paket:** Zeitplan, Löschen, Health, Aufräumen verwaister Teile und Aufträge (G);
JS-Runtime (F9); YouTube-Abruf über URL-Parameter überspringen (F10, Nutzer: vorerst nein); Verwerfen von
Quellmetadaten (vom Nutzer abgelehnt, §8);
Liveabrufe (Operator, AP F). `request-policy.md` bleibt unverändert: Y3 erlaubt `Range` auf den
Medien-URLs des Aufrufs; neu sind nur Ladertakt und Versionsbindung (spec §5.2, §10).

## 2. Annahmen

**Beobachtung** (Code auf 131b068; Nutzerlogs nach Auswertung des Root vom 2026-11-03):

- B1 Lauf 29.10.: 3 h 15 min, davon 2 h 23 min `ffmpeg` für 12 ViMP-Videos. Lauf 30.10. ohne `ffmpeg`:
  12,4 min, davon 11,7 min ein hängender YouTube-Body.
- B2 `lade_youtube` (download.py:502 ff.) öffnet je Spur zuerst ein Range-Stück und hält diese Antworten
  offen, bis die erste Spur geladen ist. Ohne starken `ETag` ersetzt es das Stück durch eine Antwort ohne
  `Range` (Z. 519 ff.). Nutzerlog: je Spur Y3 206, dann 200; `read_error` ~11,7–11,9 min nach dem letzten
  Y3, in drei Läufen; ein vollständiger Spur-Teilcache mit 22.128.697 Bytes.
- B3 Die YouTube-Quellidentität bindet die ganze signierte URI (`_quellidentitaet`, download.py:71;
  AP-E §2.3). Ein Folgelauf lädt dasselbe Video deshalb neu und kodiert es heute neu.
- B4 Rohbytes laufen beim Schreiben nach `state/teile/` durch den `StromPruefer` des Laufregisters
  (`Ablage.schreibe_teil`, ablage.py:151 ff.). Ein wiederverwendeter vollständiger Quellcache läuft erneut
  hindurch (download.py:315, 604).
- B5 `state.json` hat `version: 1`; `lade` lehnt unbekannte Top-Level- und Eintragsfelder ab
  (state.py:96 ff.). Alte Reader scheitern also geschlossen, nicht still.
- B6 B bewegt Ordner und schreibt `dateien[].lokaler_pfad` und `teile[].ziel` nach (schreiben.py:46 ff.);
  Teilschlüssel bleiben dabei stabil (AP-E, APB-R5).
- B7 `panda-live-check` erkennt neue Logs nur am Namen `<UTC>.log` und verlangt genau eines
  (live_check.py:47, 104).
- B8 G ist nicht umgesetzt. `MedienErgebnis.dateien` nutzt B nur als `bestaetigte_dateien`: gezählt
  (cli.py:172) und im F-Bericht genau einmal je Pilotkurs verlangt (pilotbericht.py).
- B9 yt-dlp 2026.10.26 lädt YouTube selbst in 10-MiB-Stücken (`extractor/youtube/_video.py` Z. 3228,
  3612) und prüft dabei nur `Content-Range`, keinen Validator (`downloader/http.py` Z. 119–137).
  `filesize` stammt aus `contentLength` der Player-Antwort (`_video.py` Z. 3448).
- B10 `restart: unless-stopped` startet auch einen schnell endenden Container immer neu: Backoff ab 100 ms,
  je Neustart verdoppelt, höchstens 1 min; erst ein Lauf von mindestens 10 s setzt den Backoff zurück
  (moby `restartmanager`, v27.5.1, Beleg aus dem Review vom 2026-11-03). Ein dauerhaft scheiternder Start
  zeigt sich in `docker compose ps` als `Restarting`. Die Doku-Aussage, eine Policy greife erst nach 10 s
  ([Start containers automatically](https://docs.docker.com/engine/containers/start-containers-automatically/),
  abgerufen 2026-11-03), beschreibt nur diesen Rücksetzpunkt. `network_mode: none` schaltet jedes
  Containernetz ab; `stop_grace_period` ist
  standardmäßig 10 s ([Compose: services](https://docs.docker.com/reference/compose-file/services/),
  abgerufen 2026-11-03). `flock` gilt je offener Dateibeschreibung und wird über NFS/SMB nur emuliert
  ([flock(2)](https://man7.org/linux/man-pages/man2/flock.2.html), abgerufen 2026-11-03).

**Vermutung:**

- V1 Ursache des YouTube-Abbruchs: Drosselung oder Kappung einer langen Einzelantwort, oder die lange
  ungelesen offene Antwort der zweiten Spur verfällt. Beides entfällt mit Stücken und strikt
  nacheinander gelesenen Antworten. Klärung: O20.
- V2 Unter derselben signierten Spur-URI liefert googlevideo innerhalb eines Aufrufs dieselben Bytes.
  Das ist die Grundlage der Bindung ohne starken `ETag` (D61, §10). Akzeptierter Verlust: Der bisher
  geprüfte Fall „anderer Inhalt bei gleicher Größe und gleichem `Last-Modified`“ ohne starken `ETag`
  (AP-E.md:600) ist innerhalb einer URI nicht mehr erkennbar; er wäre ein Verstoß gegen V2.
- V3 `state/` liegt für Sync und Dienst auf demselben lokalen Dateisystem (benanntes Volume oder
  Bind-Mount desselben Hosts). Nur dann wirkt die Sperre zwischen den Containern.
- V4 Eine Übernahme dauert Sekunden (Rohdatei hashen, ~150 MB schreiben); 10 min Wartegrenze des Syncs
  reichen.

## 3. Dateien und Struktur

```
src/panda_sync/ablage/sperre.py        neu: Ablagesperre state/.sperre, Dienstsperre state/.kodierdienst.sperre
src/panda_sync/ablage/state.py         State.kodierung und kodiermeldungen samt Allowlist; quellinhalt_sha256 auch für youtube/<id>;
                                       Dienststand state/kodierdienst.json lesen/schreiben
src/panda_sync/medien/kodierung.py     neu: Auftrag bauen, einreihen, umstellen; Quellinhalt; kodierstand
src/panda_sync/medien/kodierdienst.py  neu: Dienstschleife, Übernahme, Signale; main() für encode-videos (ohne Argumente)
src/panda_sync/medien/video.py         kodiere_strom: geprüfte Ausgabe im memfd statt Schreiben
src/panda_sync/netz/unterprozess.py    ffmpeg_strom: optionaler Fortschrittsrückruf je Poll eines lebenden Prozesses
src/panda_sync/medien/sync.py          reiht ein statt zu kodieren; kein Import von video/ffmpeg_strom
src/panda_sync/medien/download.py      lade_youtube nach §10; Rohdatei-Invariante (§4.4)
src/panda_sync/medien/auftrag.py       MedienErgebnis.ausstehend: frozenset[Path] = frozenset()
src/panda_sync/medien/__init__.py      exportiert kodierstand statt kodiere_ausstehende
src/panda_sync/quellen/panda/__init__.py  kodierstand statt kodiere_ausstehende; ausstehende_dateien; panda:kodierung
src/panda_sync/quellen/panda/schreiben.py _verschiebe bewegt auch kodierung[*].kopien[*].ziel
src/panda_sync/cli.py                  Ablagesperre je Lauf; Log kodierung_ausstehend je Kurs
src/panda_sync/ausgabe/fehler.py       neue Codes (§6.3, §7.3); log.py: Dateipräfix; pilotbericht.py: Kodierstand
pyproject.toml                         [project.scripts] encode-videos = "panda_sync.medien.kodierdienst:main"
compose.yaml, compose.bind.yaml        Dienst encode-videos (§9); Dockerfile: nur Kommentar der Runtime-Stage
README.md, template.env                Betrieb, Migration (§9)
```

**Begründung:** Die Architekturtests bleiben unverändert gültig: Schreiben nur in `ablage/` und
`ausgabe/log.py` (deshalb `sperre.py` und der Dienststand dort), Prozesse nur in `netz/unterprozess.py`.
Neue Regel: `medien/kodierdienst.py` und `medien/kodierung.py` importieren `netz.transport`, `netz.client`,
`netz.ytdlp` und `geheim.zugang` nicht direkt. Transitiv lädt `medien/__init__.py` weiter `medien.sync`;
die Netzgrenze des Dienstes ist deshalb `network_mode: none`, nicht die Importliste. Keine neue
Konfiguration; Takte und Grenzen sind feste
Konstanten (Abfrage 60 s, Herzschlag alle 60 s, still ab 15 min, Sperrwartezeit des Syncs 10 min,
Versuchsabstand 1–60 min, 3 Fehlschläge je Auftrag, 3 Übernahmeversuche je Ausgabe, höchstens
1000 ungemeldete Verwerfungen im Dienststand, Stück 10 MiB).

## 4. State

### 4.1 Warteschlange `kodierung` in `state.json`

Optionales Top-Level-Feld; fehlt, wenn leer. Schlüssel ist der Teilschlüssel der ersten Eingabe
(16 Hex). Jeder Auftrag hat nur diese Felder; Lesen und Schreiben prüfen sie wie `teile`:

| Feld | Inhalt |
|---|---|
| `eingaben` | 1 oder 2 verschiedene Teilschlüssel; vollständige `teile`-Einträge mit gleichem `ziel` (YouTube: Video, dann Ton) |
| `quellinhalt_sha256` | 64 Hex nach §4.2 |
| `quellpfad`, `version`, `quellidentitaet`, `spuren` | wie der spätere `DateiEintrag` und mit dessen Allowlists (AP-E §2.3); ohne Query und Rohwerte |
| `audio`, `dauer` | `copy`/`aac` und Sekunden aus Metadaten (ViMP `videoDuration`, yt-dlp `duration`), sonst `null`; der Dienst prüft Ton weiter per `mp4info` |
| `kurs`, `cmid` | numerische IDs für Log, Bericht und Bereich |
| `kopien` | Liste `{ziel, kurs, cmid}` weiterer Ziele derselben YouTube-Quelle; `ziel` relativ unter `data/` |
| `seit` | UTC-Zeitpunkt der ersten Einreihung dieses Quellinhalts |

Das Hauptziel steht nicht im Auftrag: Es ist `teile[eingaben[0]].ziel`, das B bei Ordnerbewegungen schon
mitführt (B6). Für Kopien gibt es keinen Teilschlüssel; ihre Pfade führt B ebenso mit (§7.2). Querverweise
(Teil, Datei, Hash) prüft der Reader nicht, damit ein kaputter Auftrag keinen Lauf blockiert; Sync und
Dienst behandeln ungültige Aufträge selbst (§6.3, §7.1). Keine URL, kein Header, kein Secret.

### 4.2 Quellinhalt

- ViMP und direkte Videos: SHA-256 der einen Rohdatei (gleich `teile[…].sha256`).
- YouTube: SHA-256 der kompakten ASCII-JSON-Liste `["youtube-quellinhalt-v1", [<sha256 Spur 0>, …]]`
  in Spurreihenfolge.
- `DateiEintrag.quellinhalt_sha256` gilt künftig für `vimp/m<cmid>` **und** `youtube/<videoid>`, nur mit
  `kodiert: true`. Direkte Videos erhalten das Feld nicht (unverändert).

### 4.3 Dienststand `state/kodierdienst.json`

Schreibt nur der laufende Dienst unter der Dienstsperre, atomar über `Ablage`, ohne Ablagesperre; der
Sync liest ihn nur. Felder: `version` (1), `epoche` (Zufallswert, neu bei jeder Neuanlage der Datei),
`naechste_nr`, `herzschlag`, `versuch` (`{auftrag, quellinhalt_sha256, beginn, abbruch}` oder `null`, nur
der laufende Versuch), `fehlschlaege` (Abbildung `{auftrag: {quellinhalt_sha256, seit, anzahl}}`, je
Auftrag), `verworfen` (Liste `{nr, auftrag, kurs, cmid, fehler, zeit}`) und `wiederholungen`
(Abbildung `{auftrag: {nr, kurs, cmid, fehler, anzahl, zuletzt}}`, ein Eintrag je Auftrag). `nr` ist
fortlaufend über beide; `kurs` ist der Hauptkurs des Auftrags. Beide ersetzen den einzelnen
`letzter_fehler`: Zwischen zwei Syncs können mehrere Aufträge verworfen werden, ein einzelnes Feld würde
frühere überschreiben. Zeiten in UTC, `fehler` aus dem Katalog. Unbekanntes Feld → ungültig; der Sync
wertet ungültig wie fehlend, der Dienst beginnt dann neu.

- **Meldungen ohne Verdrängen (N-9):** Eine Wiederholung aktualisiert den Eintrag ihres Auftrags
  (`anzahl` + 1, `zuletzt`, neue `nr`) statt anzufügen; Übernahme, Verwerfen oder ein verschwundener
  Auftrag entfernen ihn. So wächst `wiederholungen` nur mit der Zahl offener Aufträge und kann `verworfen`
  nicht verdrängen. Ein `verworfen`-Eintrag fällt heraus, sobald die Marke seines Kurses ihn abdeckt
  (§4.3a; der Dienst liest sie aus seinem Snapshot von `state.json`). Ungemeldete fallen erst über 1000
  Einträgen heraus, älteste zuerst, mit Logzeile `dienst_fehler`. Grund: Der Dienst liest den Snapshot
  ohnehin in jedem Takt; die Regel braucht keinen zweiten Schreiber, und 1000 ungemeldete Verwerfungen
  deuten schon auf wochenlang fehlende PANDA-Läufe hin.
- **Zähler je Auftrag (N-1):** `fehlschlaege` zählt aufeinanderfolgende Fehlschläge desselben Auftrags mit
  demselben Quellinhalt; Versuche anderer Aufträge dazwischen setzen ihn nicht zurück. Anderer Quellinhalt
  beginnt bei 1; Übernahme, Verwerfen (§6.3) und ein beim Snapshot nicht mehr vorhandener Auftrag
  entfernen den Eintrag. Er gilt nur für Unterbrechungen sowie I/O- und Übernahmefehler (D63). Grund für den Dienststand statt des Auftrags: einziger Schreiber ist der Dienst unter der
  Dienstsperre, also kein Warten auf die Ablagesperre bei jedem Fehlschlag und auch kein Warten bei der
  Absturzzählung beim Start, während ein Sync die Ablagesperre hält.
- **Wer setzt zurück:** nur der Dienst, bei Übernahme und beim Verwerfen, jeweils nach dem State-Commit
  (§6.3). Der Neuabruf des Syncs kann dieselbe Auftrags-ID und denselben Quellinhalt ergeben
  (Teilschlüssel K0, §4.4). Ein Zähler gilt deshalb nur, solange auch `seit` des Auftrags gleich ist; ein
  neu eingereihter Auftrag hat ein neues `seit` und erbt keinen alten Zähler, auch wenn ein Absturz das
  Entfernen verhindert hat. Einen zweiten Schreiber von `kodierdienst.json` gibt es nicht.
- **Ein Stand im Speicher (N-2):** Hauptschleife und Herzschlag-Thread ändern nur ein gemeinsames
  Stand-Objekt unter einem `threading.Lock`. Geschrieben wird nur über dessen Methode `speichere()`, die
  Abbild und Schreiben unter demselben Lock ausführt; kein Thread schreibt die Datei an ihr vorbei.

### 4.3a Gemeldet-Marke in `state.json` (N-6)

- Optionales Top-Level-Feld `kodiermeldungen`: Abbildung `{kurs: {epoche, nr}}`, je Kurs die höchste schon
  gemeldete Meldungsnummer des Dienststands mit dessen Epoche. Es fehlt, solange keine Meldung gemeldet
  wurde; Allowlist und Rollbackgrenze wie `kodierung` (§4.5).
- Nur ein PANDA-Lauf schreibt sie, unter der Ablagesperre, die er ohnehin hält, und nur für Kurse, die
  er in diesem Lauf ausgewertet hat. PAUL- und Uni-Web-Läufe fassen sie nicht an; ein Pilot setzt nur die
  Marke seines Kurses, Meldungen anderer Kurse bleiben ungemeldet. `--dry-run` meldet, schreibt aber keine
  Marke.
- Gezählt wird je Kurs jede Meldung mit `nr` über der Marke; bei anderer `epoche` (Dienststand neu angelegt)
  jede Meldung des Kurses. Damit ist das Fenster unabhängig von Lauf-Endzeiten: Eine Verwerfung zwischen
  Auswertung und Laufende hat eine höhere `nr` und kommt im nächsten PANDA-Lauf mit diesem Kurs.
- Gemeldet ist eine Wiederholung, wenn ihre aktuelle `nr` die Marke nicht übersteigt; eine neue Wiederholung desselben
  Auftrags bekommt eine höhere `nr` und wird wieder gemeldet. Zum Herausfallen von `verworfen` siehe §4.3.

### 4.4 Rohdatei-Invariante

- Eine Rohdatei, auf die ein gespeicherter Auftrag verweist, wird weder verändert noch überschrieben noch
  gelöscht. Den Verweis löst nur die Übernahme oder das Verwerfen nach Kodierfehler (Dienst, D63), die
  Umstellung oder das Verwerfen nach Secret-Treffer (Sync), jeweils in einem State-Commit; gelöscht wird
  danach.
- **Teilschlüssel beim Neuabruf (heute `schluessel` = `sha256(rel. ziel)[:16]`, YouTube mit `.spur<n>`;
  `_teilkey` wirft bei mehr als einem Treffer; `lade` löscht den Teil im gewählten Schlüssel,
  download.py:158–188, 321–322):**
  1. Gibt es einen offenen Auftrag für das Ziel und passen dessen vollständige Eingaben zu Identität,
     Version und SHA-256, ist das ein Cachetreffer: kein Abruf, Auftrag bleibt (nur lesende Secretprüfung).
  2. Sonst übergeht die Suche in `_teilkey` alle Schlüssel, auf die ein Auftrag verweist; mehr als ein
     übriger Treffer bleibt ein Fehler wie bisher.
  3. Ohne übrigen Treffer ist der Schlüssel der erste unreferenzierte von K0 = bisheriger Standardschlüssel
     und K1 = `sha256(rel. ziel [+ ".spur<n>"] + "#2")[:16]`. Je Ziel gibt es höchstens einen Auftrag, also
     ist einer frei; die Schlüssel wechseln sich ab.
  4. `loesche_teil` und Wiederaufnahme wirken nur auf diesen unreferenzierten Schlüssel.
- Ein Neuabruf für ein Ziel mit offenem Auftrag schreibt so in eigene Teilschlüssel. Erst nach vollständigem,
  geprüftem Abruf entscheidet der Sync: gleicher Quellinhalt → neue Rohdateien verwerfen, Auftrag bleibt
  (samt `seit`); anderer Quellinhalt → Auftrag in einem Commit auf die neuen Eingaben umstellen (neue ID),
  alte Rohdateien danach löschen. Ein abgebrochener Neuabruf ändert den
  Auftrag nicht.
- Eine vollständige Teildatei wird nie zum Schreiben geöffnet. Die erneute Secretprüfung eines Caches
  liest nur (heute `schreibe_teil(…, anhaengen=True)`, B4); neue Bytes kommen nur in eine neue Datei
  (heute `wb` in `schreibe_teil`, ablage.py:169, auch über `_bereite_neukodierung_vor`, download.py:393).
- **Secret-Treffer bei dieser Prüfung** einer Rohdatei eines offenen Auftrags (heute löscht
  `schreibe_teil` die Datei sofort): Die Prüfung löscht nichts. Der Sync entfernt Auftrag und Eingabe-`teile`
  in einem State-Commit und löscht die Rohdateien erst danach; der Link endet mit `secret_in_ausgabe`
  (`schritt=secret_teil_resume`), der Kursbereich wird unvollständig wie bisher. Kodiert der Dienst
  gerade, verwirft er bei der Übernahme (`auftrag_geaendert`).

### 4.5 Reader-, Rollbackgrenze und Migration

- `version` bleibt 1. Der neue Reader liest States ohne `kodierung` und ohne YouTube-Quellhash unverändert.
- Der Reader von 131b068 lehnt `kodierung`, `kodiermeldungen` und `quellinhalt_sha256` an YouTube-Einträgen
  ab (B5); `kodiermeldungen` entfernt der Operator beim Rückweg mit. Ein
  Rollback mit offenen Aufträgen scheitert geschlossen. Rückweg: Dienst stoppen, Aufträge abarbeiten lassen
  oder kontrolliert entfernen, YouTube-Quellhashes entfernen (der Nachweis geht verloren), alte Version
  starten. Sie kodiert vorhandene vollständige ViMP-Caches wieder im Lauf. Kein automatischer Downgrade.
- Migration ohne eigenen Schritt: Vollständige Caches aus fehlgeschlagenen Kodierungen übernimmt der erste
  neue Lauf, sobald er den Link verarbeitet, über die bestehende Cacheprüfung samt Secretprüfung, und reiht
  sie ein. Nicht mehr verlinkte bleiben verwaist (G). Rohe Altvideos in `data/` (Klassifikationswechsel)
  bleiben, bis der Dienst sie ersetzt. `kodierdienst.json` und die Sperrdateien ignoriert alter Code.

## 5. Sperren und Übernahme

- **Ablagesperre** `state/.sperre` (`flock` exklusiv): Jeder `panda-sync`-Lauf, jede Quelle, auch
  `--dry-run` und der F-Kindlauf, nimmt sie nach der Verzeichnisprüfung und vor Log, Zugangslader und
  erstem Request, und hält sie bis zum Ende. Belegt: jede Sekunde erneut, höchstens 10 min; dann Exit 4
  `ablage_gesperrt` ohne Request (Δ0). Damit laufen nie zwei Syncs zugleich.
- **Dienst:** Er wählt ohne Sperre aus einem Snapshot von `state.json` (atomar ersetzt). So kodiert er auch
  während eines langen Syncs; eine Auswahl unter der Sperre ließe ihn während jedes Syncs ruhen. Die
  Prüfung bei der Übernahme sichert die Korrektheit. `state.json` schreibt er nur unter der
  Ablagesperre: Übernahme und Verwerfen. Er wartet auf sie ohne Zeitgrenze (alle 5 s; SIGTERM bricht
  ab); der Herzschlag läuft dabei weiter (§6.1), und Warten zählt nicht als Fehlschlag. Er hält sie nur
  für einen Commit und kodiert nie unter ihr. Ein Sync wartet also
  höchstens eine Übernahme.
- **Dienstsperre** `state/.kodierdienst.sperre`: hält der Dienst vom Start bis zum Ende. Eine zweite
  Instanz (`--scale`, `compose run`) wartet und meldet einmal `dienst_wartet` (D60). Reihenfolge immer
  Dienstsperre → Ablagesperre; der Sync nimmt nur die Ablagesperre, also keine Verklemmung. Alle
  Sperr-Deskriptoren mit `O_CLOEXEC`; `ffmpeg` erbt keinen.
- **Übernahme** unter der Ablagesperre:
  1. `state.json` neu lesen. Ein Auftrag mit derselben ID, demselben `quellinhalt_sha256` und denselben
     `eingaben` muss bestehen. Sonst Ausgabe verwerfen (`auftrag_geaendert`).
  2. Alle Eingaben erneut hashen; das Ergebnis muss `quellinhalt_sha256` sein, sonst Ausgabe verwerfen
     und Fehlschlag `rohquelle_geaendert` (§6.3).
  3. Ziel ist das aktuelle `teile[eingaben[0]].ziel`, Kopien sind die aktuellen `kopien`. Es gelten die
     Pfadregeln der Ablage. Ein vorhandener `DateiEintrag` am Ziel muss denselben `quellpfad` haben, sonst
     `ziel_belegt`: ein transienter Übernahmefehler nach §6.3, wie ein Schreibfehler.
  4. Ausgabe über `Ablage.schreibe_strom` (Temp im Zielordner, `fsync`, `os.replace`). `vor_ersetzen` baut
     den `DateiEintrag`: SHA-256 der Temp-Datei, `kodiert: true`, `version`, `spuren` und
     `quellidentitaet` aus dem aktuellen Auftrag, `quellinhalt_sha256` für ViMP und YouTube.
  5. Kopien aus der neuen Datei schreiben (gleiche Einträge, eigener Pfad und Hash). Schlägt eine fehl:
     Warnung; die Hauptübernahme gilt, die Kopie holt der nächste Sync über `_kopiere` nach.
  6. Ein State-Commit: Einträge eintragen, Auftrag und Eingabe-`teile` entfernen. Danach Rohdateien löschen.
  7. Sperre freigeben, `auftrag_uebernommen` loggen.

  Absturz zwischen 4 und 6: Datei neu, State alt. Der nächste Sync meldet `integritaet_abweichung`, der
  Auftrag besteht noch, der Dienst übernimmt erneut. Datei- und State-Replace bleiben wie bisher keine
  gemeinsame Transaktion.

## 6. Kodierdienst

### 6.1 Start und Schleife

- `encode-videos` ohne Argumente prüft `PANDA_VIDEO_MAX_MIB` und `data/`, `logs/`, `state/` (schreibbar),
  sonst Exit 4 **vor dem Öffnen des Logs**, nur auf stderr. So legt kein Neustart nach einem Startfehler
  eine Logdatei an. `restart: unless-stopped` startet den Dienst trotzdem immer wieder, mit Backoff bis
  1 min (B10); `Restarting` in `docker compose ps` ist dann der erwartete Zustand, und der Sync meldet
  `kodierdienst_fehlt` bzw. `kodierdienst_still`. Jedes Argument → Exit 4.
- Log öffnen, Fehler- und Bibliothekskanäle wie in `cli.py` zähmen, Dienstsperre nehmen, Dienststand lesen.
  Ein offener `versuch` ohne `abbruch` zählt als Unterbrechung `kodierung_absturz` (§6.3).
- Herzschlag (N-2): Ab der Dienstsperre schreibt ein eigener Thread alle 60 s über das Stand-Objekt
  (§4.3). Er schreibt als `herzschlag` aber nicht die Uhrzeit, sondern den letzten **Fortschritt** der
  Hauptschleife. Fortschritt melden: jeder Takt der Schleife, jeder Wartezyklus auf die Ablagesperre
  (5 s), jeder Abstandswarteschritt und jeder Poll eines noch lebenden `ffmpeg` (Rückruf aus
  `ffmpeg_strom`, alle 0,5 s). Hängt die Hauptschleife, altert der Herzschlag, und der Sync meldet nach
  15 min `kodierdienst_still`. Ein lebendes, aber stehendes `ffmpeg` gilt bis zur Frist (600 s + Dauer) als
  Fortschritt; die Frist beendet es dann. Diese Regel ist einfach und braucht keinen Thread-Wächter.
- Nach dem Start endet der Prozess nur auf Signal. Eine unerwartete Ausnahme in der Schleife ist ein
  Dienstfehler (§6.3), kein Prozessende; Neustarts häufen also keine Logdateien an.
- Schleife im Takt von 60 s: Snapshot lesen → ältesten berechtigten Auftrag wählen (`seit`, dann ID):
  nicht im Wiederholungsabstand, Eingaben laut Snapshot vollständig. Ein unterbrochener Auftrag hat
  keinen Abstand und kommt sofort wieder dran. Kein Auftrag →
  warten. Ein Takt ohne Ereignis schreibt keine Logzeile.
- Vor `ffmpeg`: Größe und SHA-256 der Eingaben gegen Auftrag und `teile`, Zielbelegung wie §5 Schritt 3;
  Abweichung ist ein Fehlschlag ohne Kodierung. Dann `versuch` setzen, `auftrag_start` loggen.
- `video.kodiere_strom` kodiert mit den festen Argumenten, der Audioregel per `mp4info`, der Frist
  600 s + Dauer (ohne Dauer 4 h) und der memfd-Grenze. Er liefert die MP4-geprüfte Ausgabe im memfd.
  Danach Übernahme (§5), dann `versuch` löschen und den `fehlschlaege`-Eintrag des Auftrags entfernen.
- Streng seriell: Der nächste Auftrag beginnt erst nach Übernahme oder Verwerfen; nie zwei memfd-Ausgaben.

### 6.2 Signale

SIGTERM und SIGINT beenden `ffmpeg` (`kill`, `wait`), schließen den memfd, hinterlassen keine Temp-Datei,
setzen `versuch.abbruch` und enden mit Exit 0 (`dienst_ende`). Der Auftrag bleibt unverändert offen; das
zählt nicht als Fehlschlag. Kommt das Signal beim Warten auf die Ablagesperre, wird die fertige Ausgabe
verworfen. `stop_grace_period` von 10 s (B10) genügt, weil der Dienst dabei nichts zu Ende schreibt.

### 6.3 Fehlerklassen (D63)

| Klasse | Fälle (Code) | Wirkung |
|---|---|---|
| kein Fehlschlag | SIGTERM (Stop); Auftrag bei der Übernahme geändert oder entfernt (`auftrag_verworfen`, `vergleich=auftrag_geaendert`); Warten auf die Ablagesperre | Ausgabe verworfen bzw. weiter gehalten; Zähler unverändert |
| Dienstfehler | `state.json` unlesbar, unerwartete Ausnahme (`interner_fehler`) | nicht auftragsbezogen; nächster Takt nach 1, 2, 4, … höchstens 60 min; kein Zähler |
| Kodierfehler (Fall 1) | `ffmpeg` mit Exit ≠ 0 ohne Signal bei unveränderten Eingaben (`ffmpeg_fehler`); `ffmpeg_timeout`; `video_zu_gross`; MP4-Prüfung der Ausgabe (`ffmpeg_fehler`); abgelehnter Aufruf (`unterprozess_abgelehnt`) | sofort **verwerfen** (unten) |
| Unterbrechung (Fall 2) | `ffmpeg` durch fremdes Signal beendet, z. B. OOM (`ffmpeg_fehler`, `vergleich=signal`); Dienst endet ohne `abbruch`, z. B. Absturz, Stromausfall, Neustart (`kodierung_absturz`) | `fehlschlaege[auftrag]` + 1; sofort erneut, ohne Abstand; beim 3. Fehlschlag in Folge **verwerfen** |
| I/O- und Übernahmefehler | `OSError` beim Schreiben, z. B. ENOSPC, EIO (`ablage_schreibfehler`) und Ziel fremd belegt (`pfad_ungueltig`, `vergleich=ziel_belegt`): Ausgabe bleibt im memfd, höchstens 3 Übernahmeversuche im Abstand 1 und 2 min, danach memfd verwerfen und ein Fehlschlag; Rohdatei fehlt oder Größe/SHA-256 weicht ab, vor oder nach `ffmpeg` (`rohquelle_geaendert`); Ziel schon vor `ffmpeg` fremd belegt | `fehlschlaege[auftrag]` + 1; nächster Versuch nach 1, 2, 4, … höchstens 60 min; beim 3. Fehlschlag in Folge **verwerfen** |

**Verwerfen** (D63), in dieser Reihenfolge:
1. Unter der Ablagesperre `state.json` neu lesen; nur wenn der Auftrag mit derselben ID, demselben
   Quellinhalt und demselben `seit` noch besteht: Auftrag und Eingabe-`teile` in einem State-Commit
   entfernen. Besteht er nicht mehr, endet das Verwerfen ohne Meldung (`auftrag_geaendert`).
2. Erst danach Dienststand: Eintrag `{nr, auftrag, kurs, cmid, fehler, zeit}` an `verworfen` anfügen,
   `wiederholungen`-, `fehlschlaege`-Eintrag und `versuch` entfernen, in einem atomaren Schreiben über das Stand-Objekt.
3. Danach die Rohdateien löschen; Logzeile `auftrag_verworfen` mit `fehler`, `vergleich=neu_laden`.
Eine vorhandene alte Endfassung in `data/` und ihr `DateiEintrag` bleiben. Der nächste Sync findet weder
Auftrag noch Cache, lädt das Original neu und reiht wieder ein. So wird automatisch neu versucht, höchstens
einmal je Sync und mit frischem Download.

- **Atomizität und Reihenfolge (N-7):** Dienststand und `state.json` bleiben zwei Dateien. Die Meldung
  kommt erst nach dem Commit, damit keine falsche Exit-1-Meldung entsteht: Eine Meldung steht nur, wenn
  der Auftrag wirklich verworfen ist. Absturz nach 1, vor 2: Der Auftrag ist weg, die Meldung fehlt. Das
  ist hinnehmbar, weil der Sync ohnehin neu lädt und ein dauerhafter Fehler beim nächsten Versuch wieder
  gemeldet wird; der offene `versuch` gilt beim Neustart einem nicht mehr vorhandenen Auftrag und wird
  verworfen. Ein stehengebliebener Zähler passt wegen `seit` zu keinem neu eingereihten Auftrag (§4.3).
  Absturz nach 2, vor 3: Rohdateien ohne `teile`-Eintrag; der nächste Neuabruf löscht den freien
  Schlüssel vor dem Schreiben (§4.4), sonst räumt G sie auf.
- Ein `ffmpeg`-Fehler bei geänderten Eingaben ist `rohquelle_geaendert`, kein Kodierfehler.
- Ein festes Kodierfehler-Ergebnis kostet einen Download und eine Kodierung je Sync; das ist die vom Nutzer
  gewählte automatische Wiederholung. Sichtbar bleibt es über Dienstlog, Meldung und Sync-Bericht (§7.3).
- Secret-Treffer gibt es im Dienst nicht (leeres Register, §8). Ein Treffer beim Download verhindert den
  Auftrag und bleibt ein Fehler des Sync-Laufs (`secret_teil_*`, Kursbereich unvollständig, wie bisher).
- Keine heiße Schleife: Mindestabstand ist der Takt, außer bei Unterbrechungen, die nach drei Versuchen
  verworfen werden; I/O-Abstände wachsen bis 60 min; ein memfd bleibt höchstens für 3 Übernahmeversuche
  (rund 3 min) gebunden. Unbegrenzt ist nur das Warten auf die Ablagesperre, also die Dauer eines Syncs.
- Die frühere Konstante `KODIERVERTRAG` entfällt: Sie diente nur als Bedingung zum Aufheben einer Sperre.

### 6.4 Log

- Eine Datei je Dienststart, `logs/kodierung-<UTC-Zeitstempel>.log` (`Log.oeffne` mit Präfix), eigene
  `lauf`-ID, keine `PANDA_LAUF_ID`, kein `quelle`-Feld; dieselbe Positivliste, Kompaktzeile auf stderr
  (`docker compose logs encode-videos`).
- `schritt`: `dienst_start`, `dienst_wartet`, `auftrag_start`, `ffmpeg`
  (wie bisher, `exit_code`, `dauer_ms`), `auftrag_uebernommen`, `auftrag_verworfen`
  (`vergleich=auftrag_geaendert` ohne Fehler, `vergleich=neu_laden` mit `fehler` nach D63),
  `auftrag_wiederholung` (Unterbrechung, I/O- und Übernahmefehler, mit `fehler`, `anzahl` = Fehlschläge),
  `dienst_fehler`, `dienst_ende`;
  `ids` = [Kurs, cmid].
- Der Name passt nicht auf das Muster von `panda-live-check` (B7); dessen Logzählung und
  `PANDA_LAUF_ID`-Korrelation bleiben unberührt. Die Datei wächst nur mit Ereignissen, nicht mit der Zeit.

## 7. Sync-Seite

### 7.1 Einreihen

- ViMP, direkte Videos (`Art.VIDEO`, `video/*`) und Klassifikationswechsel laufen wie bisher bis zum
  vollständigen, geprüften Teil; statt `lauf.videos` speichert der Sync den Auftrag (§4.1). Bytegleicher
  ViMP-Bestand bleibt ohne Auftrag (AP-E §2.4). Tokenneutrale Identität, Cache-Wiederverwendung und
  Klassifikationswechsel (rohe Datei über den `StromPruefer` nach `state/teile/`) bleiben.
- YouTube: Abruf nach §10. Bestätigter, intakter Eintrag mit gleichem Quellinhalt → kein Auftrag,
  Spurdaten aktualisieren, Ziel bestätigt (Bytes und mtime unverändert). Offener Auftrag mit gleichem
  Quellinhalt → er bleibt. Sonst neuer oder umgestellter Auftrag (§4.4).
- Duplikat derselben Video-ID: Ist die Quelle kodiert, kopiert der Sync wie bisher (`_kopiere`). Ist sie
  offen, kommt das Ziel ohne Doppel in `kopien`, außer dort liegt schon ein intakter Eintrag mit gleichem
  Quellinhalt.
- Belegte Namen (`reserviere`) umfassen Ziele und Kopien aller Aufträge.
- Ein Auftrag mit ungültigen Eingaben (Teil, Datei oder Hash fehlt) gilt beim nächsten Verarbeiten seines
  Links als Cache-Fehlschlag: Neuabruf und Umstellung nach §4.4.
- `--dry-run` plant `download`/`kodiere` wie bisher und schreibt weder Rohdateien noch Aufträge.
- `medien/sync.py`, `medien/kodierung.py` und `quellen/` importieren weder `medien.video` noch
  `netz.unterprozess`. `kodiere_ausstehende` und `lauf.videos` entfallen.

### 7.2 Ausstehend und Kursbereiche

- `MedienErgebnis.ausstehend` (neu, Standard leer): Ziele und Kopien dieses Kurses mit offenem
  Auftrag. `dateien` bleibt „von diesem Lauf bestätigt“; ein ausstehendes Ziel steht nur in
  `ausstehend`.
- Ein Link, der einen Auftrag erzeugt oder bestätigt, gilt als erfolgreich; der Kursbereich bleibt
  vollständig.
- B führt `ausstehende_dateien[kurs]`; `cli.py` loggt je Kurs `kennzahl=kodierung_ausstehend` mit der
  Anzahl, wie `bestaetigte_dateien`.
- G-Vertrag (spec §5.1, §7.2): `dateien ∪ ausstehend` ist vor Löschung geschützt und zählt für die Kennzahl
  Dateien. Rohdateien und `teile` offener Aufträge räumt G nie als verwaist ab.
- B `_verschiebe` aktualisiert zusätzlich `kodierung[*].kopien[*].ziel`.

### 7.3 Kodierstand, Exit-Code und Bericht

- An der Stelle von `kodiere_ausstehende` (nach dem Kalender) wertet `medien.kodierstand` Warteschlange,
  Dienststand und Gemeldet-Marke aus, auch im `--dry-run`, und setzt danach die Marke der ausgewerteten
  Kurse (§4.3a; im `--dry-run` nicht).
- Logzeile `schritt=kodierung_stand`, `kennzahl=auftraege`, `wert` = offene Aufträge (gesamt), `anzahl` =
  ungemeldete verworfene Aufträge der ausgewerteten Kurse, `vergleich` = `dienst_aktiv` (Herzschlag
  höchstens 15 min alt), `dienst_still` (älter) oder `dienst_fehlt` (fehlt oder ungültig). Jede ungemeldete
  Meldung dieser Kurse ergibt eine Zeile mit `ids` = [Kurs, cmid] und `fehler`: `auftrag_verworfen`
  (Stufe Fehler) bzw. `auftrag_wiederholung` (Stufe Warnung).
- Bereich `panda:kodierung` für die Kurse dieses Laufs: unvollständig mit dem Code der ersten ungemeldeten
  verworfenen Meldung (Hauptkurs des Auftrags); sonst unvollständig mit `kodierdienst_fehlt` bzw.
  `kodierdienst_still`, wenn ein Auftrag offen und der Dienst nicht aktiv ist; sonst vollständig. Exit 1
  folgt aus `exit_code`.
- **Begründung der Exit-Code-Wirkung (D63):** Ein verworfener Auftrag ist ein echter Kodierfehler; heute
  endet jeder Lauf mit Kodierfehler mit Exit 1. Derselbe Sync hat das Original schon neu geladen und
  wieder eingereiht. Gelingt der neue Versuch, entsteht keine neue Meldung, und der folgende Lauf endet
  wieder mit 0. Ein dauerhafter Fehler erscheint so in jedem Lauf, ohne dass eine Sperre aufzuheben ist.
  Wiederholungsmeldungen allein ändern den Exit-Code nicht, weil sie noch heilen können. Ein fehlender
  Dienst würde Videos still nie liefern, etwa bei einem Override ohne Dienst. Offene Aufträge bei aktivem
  Dienst sind der Normalfall und ändern nichts.
- `panda:kodierung` ist ein Meldebereich, kein Lesebereich: G wertet ihn nicht für das Löschen. Anders als
  heute macht ein Kodierfehler den Kursbereich nicht mehr unvollständig; das Ziel schützt `ausstehend`.
- F-Bericht: `_MUSTER` und erwartete PANDA-Typen um `kodierung` erweitern; neue Felder `kodierung`
  `{offen, verworfen, dienst}` (genau eine Standzeile) und `ausstehende_dateien` (wie `bestaetigte_dateien`).
  `ffmpeg` bleibt im Sync-Bericht 0; ffmpeg-Belege stehen im Dienstlog.

## 8. Secrets: Vertragsänderung

- **Entfällt:** Der Dienst hat kein Laufregister. Damit entfallen für seine Ausgaben (a) die
  `StromPruefer`-Prüfung der kodierten Datei vor `data/`, bisher `schreibe_strom` im Lauf, (b) die
  Registerprüfung des neuen `DateiEintrag` (`secret_dateieintrag`) und (c) die zweite Linie für Dienstlog und
  Dienststand. Die Pfadprüfungen der Ablage bleiben.
- **Warum Ablage, State und Logs trotzdem secretfrei bleiben:** (1) Jedes Rohbyte wurde beim Download unter
  dem vollständigen Register des Laufs geprüft, bei jeder Cache-Wiederverwendung erneut (B4); ein Treffer
  verhindert den Auftrag. (2) Der Dienst liest nur diese Rohdateien, Felder aus `state/` (vom Sync unter
  dem Register geschrieben) und eigene Zahlen und Hashes. (3) `ffmpeg` läuft ohne Netz und ohne Zugang zu Secrets und
  setzt nur Bitströme und Containerdaten der Eingaben um. (4) Log und State nehmen weiter nur Felder der
  Positivliste an.
- **Bleibt Pflicht:** Rohbytes nur über `schreibe_teil` mit dem vollständigen Laufregister; erneute Prüfung
  bei Cache-Wiederverwendung (künftig nur lesend, §4.4); Klassifikationswechsel kopiert über den Prüfer.
- **Netz:** Der Dienst läuft mit `network_mode: none` und ruft weder Transport, Client, yt-dlp noch
  Zugangslader auf (Architekturtest auf direkte Importe, §3). Garantie 2 hält damit stärker als bisher;
  `ffmpeg` lief bisher im Container mit dem Zugangs-Secret.
- **Restrisiko:** Ein Secret steht in Metadaten der Quelle in einer Kodierung, die der Prüfer nicht erkennt,
  und `ffmpeg` setzt es in eine erkannte um. Vom Nutzer am 2026-11-03 bewusst akzeptiert (Vertragsänderung
  D58, spec §7.1). Die Härtung `-map_metadata -1 -map_chapters -1` hat der Nutzer abgelehnt; der feste
  ffmpeg-Vertrag bleibt unverändert.

## 9. Compose, Betrieb und Migration

```yaml
  encode-videos:
    <<: *runtime
    entrypoint: [encode-videos]
    restart: unless-stopped
    network_mode: none
    depends_on:
      initialize-storage:
        condition: service_completed_successfully
    user: "${SYNC_UID:-1000}:${SYNC_GID:-1000}"
    environment:
      PANDA_VIDEO_MAX_MIB: "${PANDA_VIDEO_MAX_MIB:-2048}"
    volumes:                # data, logs, state; nie abgaben
      - type: volume
        source: data
        target: /srv/panda/data
      - type: volume
        source: logs
        target: /srv/panda/logs
      - type: volume
        source: state
        target: /srv/panda/state
```

- Aus dem Anker kommen `read_only`, `cap_drop: ALL`, `no-new-privileges`, `init` und das gemeinsame Image
  (`pull_policy: build`). Kein `secrets`, kein `configs`, kein `env_file`; nur `PANDA_VIDEO_MAX_MIB` kommt
  einzeln ins Environment. `tmpfs` nur, wenn die Docker-Abnahme ihn verlangt. `restart: unless-stopped`
  übersteht Daemon-Neustarts und respektiert ein bewusstes `stop`. Ein dauerhaft scheiternder Start wird
  mit Backoff bis 1 min immer wieder versucht (B10); `Restarting` ist dann der erwartete Zustand, ohne neue
  Logdatei je Versuch (Exit 4 vor dem Log, §6.1).
- `compose.bind.yaml` bindet `data`, `logs` und `state` mit `create_host_path: false` zusätzlich in
  `encode-videos` (Kommentarzeile anpassen). `compose.yaml`: Kopfkommentar „One-shot-Job“ auf Sync plus
  Dienst ändern; Dockerfile: Kommentar der Runtime-Stage ebenso, sonst keine neue Anweisung. Der Einstieg
  kommt als Konsolenskript mit dem Paket ins venv.
- **Pilot zuerst (AP-F, spec §8 Live):** Vor dem ersten Gesamtlauf startet der Operator nur den Dienst:
  `docker compose up -d encode-videos` (startet `initialize-storage` und `encode-videos`, nicht den Sync).
  Der Pilot läuft danach über `panda-live-check` mit `--quelle panda --kurs <ID>`. Ein Gesamtstart mit
  `docker compose up -d` würde den One-shot-Sync im Umfang der `.env` mitstarten, bei leerer Quelle über
  alle Quellen, und folgt deshalb erst nach erfolgreichem Pilot.
- **Bedienung (README, Schritt 10):** Pilotreihenfolge wie oben. Danach Normalbetrieb mit
  `docker compose up -d` (D59). Weitere Läufe mit `docker compose run --rm sync` (Prozesscode direkt) oder
  erneut `up -d`. Kodierfehler heilt der nächste Sync selbst durch Neuabruf (D63). `docker compose up` im
  Vordergrund endet nicht mehr von selbst. Status: `docker compose ps`, `docker compose logs encode-videos`,
  `kodierung_stand` im Sync-Log. `docker compose down` stoppt den Dienst; offene Aufträge bleiben.
  Videos-Abschnitt und YouTube-Satz zum Einantwort-Fallback neu fassen; `template.env`: Speichergrenze
  gilt im Kodierdienst.
- **Migrationshinweis für Operatoren:** Wer `compose.bind.yaml` über `COMPOSE_FILE` nutzt, braucht nichts
  weiter. Wer eine eigene Kopie nutzt (etwa als `compose.override.yaml`), ergänzt den Block
  `encode-videos` mit denselben drei Bind-Mounts vor dem ersten `up -d`. Fehlt er, arbeitet der Dienst auf
  den benannten Volumes; der Sync meldet `kodierdienst_fehlt` (Exit 1). Rückweg: §4.5.

## 10. YouTube-Stückabruf und Quellinhalt

- **Kopfrunde:** Je Spur nacheinander ein Y3-GET mit `Range: bytes=0-0` und `Accept-Encoding: identity`.
  Verlangt: 206, `Content-Range: bytes 0-0/<gesamt>` mit `gesamt` = `filesize`, `Content-Encoding`
  identity. Daraus Version (`ETag`, `Last-Modified`, Größe) und Quellidentität samt Redirect-Ziel wie
  bisher. Antwort vollständig lesen und schließen, bevor die nächste öffnet. Alle Spuren unverändert und
  Ziel intakt → unverändert ohne Medienbody (wie bisher).
- **Stücke:** Je Spur, streng nacheinander, Bereiche `[a, min(a + 10 MiB, gesamt) − 1]` ab 0. Jedes
  Stück: 206, `Content-Range` exakt der angefragte Bereich mit demselben `gesamt`, identity, dasselbe
  Redirect-Ziel wie der Kopf, `ETag` und `Last-Modified` gleich denen des Kopfs (auch gleich fehlend),
  Bodylänge exakt. Sonst `youtube_version` mit dem bestehenden `schritt`, Teil löschen, Bereich
  unvollständig, alte Zieldatei bleibt.
- **Kein Einantwort-Fallback mehr:** Eine 200-Antwort oder ein fehlendes `Content-Range` ist
  `youtube_rangestatus` bzw. `youtube_range`. `youtube_fallbackstatus` und `youtube_fallbackkopf` entfallen.
  Nie zwei offene Y3-Antworten zugleich. Keine Wiederaufnahme über Läufe (unverändert).
- **Requests:** je Spur 1 + ⌈Größe / 10 MiB⌉ (plus Redirects) statt bisher 2 ohne starken `ETag`;
  Beispiel: die beobachtete Spur von 22 MB braucht 4. Das betrifft nur `*.googlevideo.com`, nicht die
  Uni-Systeme; Bytes und Aufrufe von Y1/Y2 bleiben gleich. Die Zahl steht im F-Bericht als Y3-Requests.
  Policy: unverändert, denn Y3 erlaubt `Range` auf den Medien-URLs des laufenden Aufrufs, Redirects nach
  dem Y3-Nachtrag (request-policy §2.6).
- **Versionsbindung ohne starken `ETag` (Vertragsänderung D61):** Statt des starken `ETag` bindet die
  signierte Spur-URI desselben `yt-dlp`-Aufrufs: alle Stücke an dieselbe URI und dasselbe Redirect-Ziel,
  Gesamtgröße gleich `filesize`, exakte Bereiche, identity, gleiche Validator-Header. Dass die URI in diesem
  Fenster dieselben Bytes liefert, ist eine Annahme (V2). yt-dlp verfährt ebenso (B9). Mit starkem `ETag`
  bleibt dessen Gleichheit zusätzlich Pflicht. Garantie „nie Teile verschiedener Quellversionen“ (spec §5.2)
  gilt damit auf dieser Beweisgrundlage; Klärung O20.
- **Quellinhalt (D61):** Nach vollständigem Abruf aller Spuren der Quellinhalt nach §4.2, Abgleich nach
  §7.1. Bytegleich → keine Kodierung; der Medienabruf bleibt, weil die signierte URI in der Identität
  steht (B3). Abruf über `itag`/`clen`/`lmt` überspringen: offene Frage F10, Empfehlung vorerst nein.

## 11. Pflichten → Tests (Test zuerst)

Δ0 wie in AP A §4. Fake-ffmpeg = Skript im `PATH`, das Starts und Gleichzeitigkeit zählt; sonst echtes
`ffmpeg` mit den Session-Clips aus `tests/medien/conftest.py`.

| # | Pflicht | Test (Datei) | Erwartung |
|---|---|---|---|
| M1 | Sync startet nie `ffmpeg` (D58, D60) | `medien/test_zweistufig.py`: ViMP, direktes Video, YouTube, Klassifikationswechsel; `test_architektur.py` | 0 Fake-ffmpeg-Starts im Sync; kein Import von `medien.video`/`netz.unterprozess` in `medien/sync.py`, `medien/kodierung.py`, `quellen/` |
| M2 | `data/` erhält keine Rohfassung; alte Fassung bleibt | `test_zweistufig.py` mit Beobachter-Thread über `data/` | kein Rohbyte-Hash und kein neues Video in `data/` vor der Übernahme; alte Datei bytegleich, mtime gleich, bis der Dienst ersetzt |
| M3 | Auftrag erst nach vollständigen, geprüften Eingaben; Schema | `ablage/test_state.py`, `test_zweistufig.py` | Abbruch im Download → kein Auftrag; unbekannte Felder, falsche Typen, Query im `quellpfad`, Pfad außerhalb `data/` abgelehnt; Dienststand mit unbekanntem Feld ungültig; synthetische Secrets in URLs nie in `state/` |
| M4 | Rohdatei-Invariante | `medien/test_kodierung.py` | Neuabruf bei offenem Auftrag: Abbruch → Auftrag und Rohdateien unverändert; gleicher Inhalt → Auftrags-ID, Rohdateien, `seit` gleich; anderer → ein Commit, neue ID, alte Rohdateien danach weg; Auftrag mit fehlender Eingabe → beim nächsten Verarbeiten Neuabruf und Umstellung; Schlüsselwahl: Auftrag auf K0 → Neuabruf in K1 und umgekehrt, `loesche_teil` nie auf einem referenzierten Schlüssel, zwei unreferenzierte Treffer → Fehler wie bisher; offener Auftrag mit passendem Cache → kein Abruf; Cache-Prüfung öffnet nie zum Schreiben (Spion auf `open`/`os.open`: kein Schreibmodus); Secret-Treffer bei dieser Prüfung → Datei bleibt bis zum Commit, Auftrag und `teile` in einem Commit entfernt, Rohdatei danach gelöscht, `secret_in_ausgabe`, Kursbereich unvollständig |
| M5 | Ausstehend zählt nicht als Fehler | `test_zweistufig.py`, `quellen/panda/test_lauf_panda.py` | Kursbereich vollständig; `ausstehend` enthält Ziel und Kopien, `dateien` nicht; Log `kodierung_ausstehend` je Kurs; Exit 0 bei aktivem Dienst |
| M6 | Kodierstand, Bereich, Exit-Code, Bericht | `test_lauf_panda.py`, `test_cli.py`, `ausgabe/test_pilotbericht.py` | Standzeile mit Gesamtzahlen; verworfene Meldung im Fenster → `panda:kodierung` unvollständig mit Code und Zeile `auftrag_verworfen` mit Kurs/cmid, Exit 1; derselbe Lauf reiht neu ein; nächster Lauf ohne neue Meldung → Exit 0; Wiederholungsmeldung allein → Warnung, Exit 0; Gemeldet-Marke: Verwerfung zwischen Auswertung und Laufende → im nächsten PANDA-Lauf gemeldet (Exit 1), nicht verloren; PAUL- bzw. Uni-Web-Lauf dazwischen → Marke unverändert, Meldung kommt im nächsten PANDA-Lauf; Pilot von Kurs X dazwischen → meldet nur X, Meldung von Kurs Y kommt im nächsten Lauf mit Y; schon gemeldete Meldung → nicht erneut; Dauerstörung: 5000 Wiederholungen eines Auftrags plus eine ungemeldete Verwerfung → `wiederholungen` hat einen Eintrag (`anzahl` 5000), die Verwerfung bleibt und wird gemeldet; von der Marke abgedeckte Verwerfungen fallen beim nächsten Takt heraus; 1001 ungemeldete Verwerfungen → älteste fällt heraus, `dienst_fehler` geloggt; neue `epoche` → alle Meldungen des Kurses neu; `--dry-run` meldet, Marke bytegleich; offen + Herzschlag fehlt, ungültig oder älter 15 min → `kodierdienst_fehlt`/`_still`, Exit 1; keine offenen → vollständig ohne Dienst; Pilot zählt nur eigene Aufträge; Bericht mit `kodierung` und `ausstehende_dateien`, Bereichstyp `kodierung` gültig, fehlende oder doppelte Standzeile → `bericht_unvollstaendig` |
| M7 | Ablagesperre | `ablage/test_sperre.py`, `test_cli.py`, `medien/test_kodierdienst.py` | zweiter Sync, auch `--dry-run`, wartet bis 10 min (Uhr gepatcht), dann Exit 4 `ablage_gesperrt` vor Log und Request (Δ0); Dienst schreibt `state.json` nie ohne Sperre (Spion); Sync wartet nur die Dauer einer Übernahme; Sync hält die Sperre 20 min (Uhr gepatcht), der Dienst wartet mit fertiger Ausgabe: Herzschlag laut gepatchter Uhr nie älter als ein Takt plus 5 s (65 s), Stand danach `dienst_aktiv` |
| M8 | Übernahme prüft und ist atomar | `test_kodierdienst.py` | Auftrag entfernt/geändert, Rohdatei geändert/fehlend während der Kodierung → verworfen, Ziel unverändert; Kurs während der Kodierung umbenannt → neues Ziel; fremder Eintrag am Ziel → nichts geschrieben; Erfolg: Eintrag wie §5, Auftrag und `teile` weg, Rohdateien nach dem Commit weg; Fehler vor/nach Replace ohne fremden Verlust |
| M9 | Kopien | `test_kodierdienst.py`, `quellen/panda/test_schreiben.py` | YouTube in zwei Kursen: eine Kodierung, zwei Dateien mit Einträgen; Bewegung des Kopienkurses vor der Übernahme → Kopie am neuen Ort; fehlgeschlagene Kopie → Hauptziel gilt, nächster Sync kopiert; neue Datei gleichen Namens im Ordner eines offenen Ziels erhält `~<8 Hex>` |
| M10 | Streng seriell | `medien/test_kodierdienst_prozess.py` | zwei Dienstprozesse: höchstens ein Fake-ffmpeg zugleich, zweiter meldet `dienst_wartet`; Sperr-FDs nicht im Kind; nach SIGKILL des Dienstes ist die Ablagesperre frei |
| M11 | Start, Takt, Herzschlag | `test_kodierdienst.py` | ungültige `PANDA_VIDEO_MAX_MIB`, nicht schreibbares Verzeichnis oder unbekanntes Argument → Exit 4 vor dem Log: zehn Starts hintereinander legen keine Logdatei an; unerwartete Ausnahme in der Schleife → `dienst_fehler`, Prozess läuft weiter; leere Warteschlange: kein Logwachstum über N Takte; Herzschlag alle 60 s in jedem Zustand (Auswahl, Fake-Kodierung, Warten auf die Ablagesperre); hängende Hauptschleife (gepatcht blockiert) → `herzschlag` altert, Stand nach 15 min (Uhr gepatcht) `dienst_still`; Herzschlag-Thread und Hauptschleife schreiben gleichzeitig (Barriere) → Datei stets gültig, nur über `speichere()` geschrieben (Spion) |
| M12 | SIGTERM | `test_kodierdienst_prozess.py` | während ffmpeg und beim Warten auf die Sperre: Kind beendet, kein memfd, keine `.tmp-*`, Auftrag gleich, `abbruch` gesetzt, Exit 0, kein Versuch gezählt |
| M13 | Fehlerklassen und Verwerfen (D63) | `test_kodierdienst.py`, `medien/test_zweistufig.py` | Exit ≠ 0 ohne Signal bei unveränderten Eingaben, Timeout, `video_zu_gross`, MP4-Fehler, abgelehnter Aufruf → sofort verworfen: Meldung `verworfen` mit Kurs/cmid im Dienststand, Auftrag und `teile` in einem Commit weg, Rohdateien danach weg, alte Endfassung und ihr Eintrag bytegleich; nächster Sync lädt das Original neu (Body gezählt) und reiht ein, höchstens ein Versuch je Sync; fremdes Signal (Fake beendet sich per SIGKILL) bzw. offener `versuch` beim Start → sofort neuer Versuch ohne Abstand, beim 3. in Folge verworfen; ENOSPC bzw. `ziel_belegt` bei der Übernahme: höchstens 3 Übernahmeversuche mit derselben Ausgabe (ein ffmpeg-Start) im Abstand 1 und 2 min, danach memfd geschlossen und ein Fehlschlag; fehlende Rohdatei → Abstände wachsen bis 60 min (Uhr gepatcht), beim 3. Fehlschlag verworfen; Aufträge A und B: A scheitert, B wird dazwischen übernommen, A scheitert noch zweimal → A nach dem 3. verworfen, B unberührt; Erfolg oder neuer Quellinhalt setzt den Zähler zurück; SIGTERM zählt nicht; Meldung erst nach dem Commit: Auftrag zwischen Entscheidung und Commit geändert → keine Meldung; Absturz nach Schritt 1 bzw. 2 des Verwerfens (injiziert) → Auftrag weg ohne Meldung (kein Exit 1) bzw. freie Rohdatei; neu eingereihter Auftrag mit gleicher ID und gleichem Quellinhalt, aber neuem `seit` erbt keinen Zähler; Exit ≠ 0 bei geänderter Eingabe → `rohquelle_geaendert`; unlesbarer State → Dienstfehler ohne Zähler; `kodierdienst.json` schreibt nur `speichere()` (Spion) |
| M14 | Dienstlog | `test_kodierdienst.py`, `test_live_check.py` | Datei `kodierung-<UTC>.log`, nur Positivliste, keine `log_feld_unzulaessig`; neue Dienstlogdatei während des F-Laufs ändert dessen Bericht nicht |
| M15 | Secrets und Netz des Dienstes | `medien/test_kanaele_e.py`, `test_architektur.py` | Sync mit synthetischen Secrets in URLs, Headern und Fehlern, dann Dienst: kein Treffer (roh, URL, Base64, Hex, HTML, JSON) in `logs/`, `state/`, `data/`, Namen, stderr; Dienstmodule ohne direkte Netz-, yt-dlp- und Zugangsimporte; Dienst-`main` lädt keine Zugangsdatei |
| M16 | Compose-Vertrag | `test_compose_contract.py` | `encode-videos`: Image wie Sync, `restart: unless-stopped`, `network_mode: none`, read-only, `cap_drop: ALL`, gleicher `user`, nur `PANDA_VIDEO_MAX_MIB`, Volumes genau data/logs/state, kein `secrets`/`configs`/`env_file`; `compose.bind.yaml`: Dienste `sync` und `encode-videos`, Dienst nur drei Binds |
| M17 | `--dry-run` | `test_zweistufig.py` | keine Rohdatei, kein Auftrag, `state/` bytegleich (Sperrdatei im Test vorab angelegt); geplante `download`/`kodiere`; Standzeile gelesen |
| M18 | Bestehende Pfade | bestehende Tests angepasst: `test_vimp_identitaet.py`, `test_vimp_quellinhalt.py`, `test_review_regressionen.py`, `test_sync.py`; ersetzt: `test_youtube_ranges.py:93` `test_ohne_starken_validator_eine_antwort_nie_versionsmischung` und `test_youtube_redirects.py:66` `test_einantwortfallback_verwirft_probe_auch_bei_neuem_terminal` (siehe M21) | Tokenwechsel: 0 Body, 0 Aufträge; bytegleicher ViMP-Neuabruf: 0 Aufträge; Klassifikationswechsel: Auftrag, rohe Datei bleibt bis zur Übernahme; direkte Videos und Integritätswiederherstellung über Auftrag und Dienst |
| M19 | Reader-, Rollbackgrenze, Migration | `ablage/test_state.py`, `medien/test_migration.py`, Migrationsprobe (§14) | neuer Reader liest State im Format von 131b068 unverändert; vollständiger Cache nach Encoderfehler in diesem Format → erster neuer Lauf reiht ein ohne ViMP-Body, Dienst kodiert; in der Probe lehnt der Reader von 131b068 `kodierung` und YouTube-Quellhash ab und liest State ohne beides |
| M20 | YouTube-Kopfrunde | `medien/test_youtube_ranges.py` | je Spur genau ein `bytes=0-0`; Server zählt nie zwei offene Y3-Antworten; unverändert → 0 Medienbodies |
| M21 | YouTube-Stücke | `test_youtube_ranges.py`, `test_youtube_redirects.py` | ersetzt die beiden Einantwort-Tests aus M18 durch Stück- und fail-closed-Fälle; der Fall „anderer Inhalt bei gleicher Größe und gleichem `Last-Modified`“ ohne `ETag` (AP-E.md:600) entfällt als akzeptierter Verlust unter V2; ohne `ETag` vollständig in 1 + ⌈n/10 MiB⌉ Requests je Spur; Server kappt Antworten über 10 MiB → trotzdem vollständig; abweichendes `gesamt`, Bereich, Ziel, `ETag`/`Last-Modified`, Encoding, 200, 416 → `youtube_version`, nie gemischte Bytes, keine Teildatei, alte Datei bleibt |
| M22 | YouTube-Quellinhalt | `medien/test_youtube_quellinhalt.py` | Folgelauf mit neuer signierter URI, gleichen Bytes: Bodies geladen, 0 Aufträge, Ziel bytegleich, mtime gleich; geänderte Bytes → Auftrag; offener Auftrag + gleicher Inhalt → Auftrag unverändert; `quellinhalt_sha256` an `youtube/<id>` erlaubt, an direkten Videos abgelehnt |
| M23 | Policy unverändert | `netz/test_y3_redirects.py`, `medien/test_youtube.py` | alle Stück-Requests Regel Y3, Herkunft im Aufruf; bisherige Negativfälle Δ0 |
| M24 | geprüfte Kodierausgabe | `medien/test_video.py` | `kodiere_strom` liefert geprüften memfd, schreibt nichts; Fortschrittsrückruf je Poll eines lebenden Prozesses; bestehende E5-Prüfungen (CRF 27, `veryslow`, 720p, AAC, `faststart`) grün |
| M25 | Doku und Betrieb | Schritt 10, Abnahme | README/Vorlage nennen Pilotstart `up -d encode-videos`, danach `up -d`, Dienst, automatische Wiederholung nach D63, `Restarting`, Migration; `git diff --check` sauber |

**Live** (Operator, eigener Liveauftrag): Voraussetzung L0 = nur `docker compose up -d encode-videos`, kein Gesamtstart vor erfolgreichem Pilot (§9). L1 = O20 mit einem verlinkten YouTube-Video: vollständig, kein
`netz_body`-Fehler, keine Ablehnung, Y3-Zahl passt zu §10. L2 = O12 und Geräteabnahme nach AP-F §6, mit
ffmpeg-Beleg aus dem Dienstlog. L3 = zweiter Pilotlauf nach leerer Warteschlange: keine neuen Aufträge,
auch nicht für YouTube.

## 12. Schritte (Test zuerst; je Schritt ein Conventional Commit im Worktree)

| # | Schritt | Prüfung → erwartet |
|---|---|---|
| 0 | Dieses Doku-Delta → unabhängiger Claude-Review (D62) → Nutzerfreigabe von Intent/Spec über den Root; `docs: define two-stage media encoding and chunked YouTube download` | Review ohne Blocker und Major; `git diff --check` sauber |
| 1 | `feat(ablage): add storage locks and encode queue schema` (M3, M7, M19) | `uv run pytest tests/ablage -q` grün |
| 2 | `feat(cli): hold the storage lock for every sync run` (M7) | `uv run pytest tests/test_cli.py -q` grün |
| 3 | `refactor(medien): return the checked encode stream` (M24) | `uv run pytest tests/medien/test_video.py -q` grün |
| 4 | `feat(medien): add the serial video encoding service` (M8–M14, M15 Dienst); Konsolenskript; Aufträge im Test direkt im State angelegt | `uv run pytest tests/medien/test_kodierdienst.py tests/medien/test_kodierdienst_prozess.py -q` grün |
| 5 | `feat(medien): queue videos instead of encoding in the sync` (M1–M6, M9 Sync, M17, M18); B-Adapter, `_verschiebe`, `cli.py` | `uv run pytest tests/medien tests/quellen/panda -q` grün |
| 6 | `fix(medien): download YouTube tracks in bounded range chunks` (M20, M21, M23) | `uv run pytest tests/medien/test_youtube_ranges.py tests/medien/test_youtube_redirects.py tests/netz -q` grün |
| 7 | `feat(medien): skip re-encoding byte-identical YouTube sources` (M22) | `uv run pytest tests/medien/test_youtube_quellinhalt.py -q` grün |
| 8 | `feat(ausgabe): report the encode queue state` (M6 Bericht, M14) | `uv run pytest tests/ausgabe tests/test_live_check.py -q` grün |
| 9 | `feat(compose): run the video encoder as a background service` (M16) | `uv run pytest tests/test_compose_contract.py -q` grün |
| 10 | `docs: describe two-stage operation and migration` (M25) | Referenzsuche nach `kodiere_ausstehende`, „Fallback“, `docker compose up` ohne `-d` in README → nur gewollte Treffer |
| 11 | Abnahme: volle Suite, Migrationsprobe (M19), Docker-Abnahme durch den Root, unabhängiger Claude-Review des Codes (D62) | §14 |

## 13. Risiken

| Risiko | Gegenmaßnahme |
|---|---|
| `state/` auf NFS/SMB oder getrennten Dateisystemen: Sperre unwirksam (V3) | Betriebsannahme in README; Bind-Override nutzt dieselben Hostpfade |
| Eigene Override-Kopie ohne Dienst | Migrationshinweis; Herzschlag fehlt → `kodierdienst_fehlt`, Exit 1 |
| CPU: `veryslow` auf allen Kernen bremst den gleichzeitigen Sync (Prüfer, Python) | hingenommen; Sync ist netzlastig; Priorität zu senken wäre eine spätere Entscheidung |
| RAM: Ausgabe bleibt bis zur Übernahme im memfd (höchstens `PANDA_VIDEO_MAX_MIB`), auch während eines langen Syncs | Grenze wie bisher; nur ein memfd zugleich |
| Platte: Rohdateien offener Aufträge plus Neuabruf; YouTube lädt jeden Lauf neu | Rohdateien nach Übernahme gelöscht; F10 später; Belegung im Pilot messen |
| Bindung ohne starken `ETag` trifft V2 nicht | Gesamtgröße, Bereiche, Ziel, Validator-Header; O20; sonst Nutzerentscheidung |
| `Last-Modified` schwankt zwischen Stücken gleicher Bytes → Fehlabbruch | fail-closed gewollt; O20 zeigt es als `youtube_validator`; dann Regel neu bewerten |
| Ursache des Abbruchs liegt woanders (V1) | O20; danach F9 (JS-Runtime) als nächster Schritt |
| Rollback mit offenen Aufträgen | alter Reader scheitert geschlossen; Rückweg §4.5 |
| Verwaiste Aufträge (Link entfernt) werden noch kodiert und abgelegt | wie verwaiste Dateien bis G; G räumt mit auf |
| Restrisiko Secret in Quellmetadaten (§8) | vom Nutzer akzeptiert (2026-11-03); Härtung abgelehnt |
| Absturz- oder Timeoutschleife durch eine Eingabe | Unterbrechung nach 3 Fehlschlägen, Timeout sofort verworfen; danach höchstens ein Versuch je Sync (D63) |
| Dauerhafter Kodierfehler kostet je Sync einen Download und eine Kodierung | vom Nutzer gewählt (D63); sichtbar als Exit 1 und `auftrag_verworfen` |
| Gesamtstart vor dem Pilot startet den Sync über alle Quellen | Pilot nur mit `up -d encode-videos` (§9, L0); Docker-Abnahme prüft es |
| Dauerhafter Startfehler | `Restarting` mit Backoff bis 1 min, keine Logdatei je Versuch, Sync meldet `kodierdienst_fehlt`/`_still` |

## 14. Definition of Done

- `uv run pytest -q` grün, ohne Netz; jede Zeile M1–M25 hat einen Test; jeder Abgelehnt-Fall mit Δ0.
- Migrationsprobe nach `structure-project-automation` (migration-testing): Ausgangsstand 131b068 in
  temporärem detached Worktree, synthetischer State mit vollständigem Cache nach Encoderfehler, Kandidat
  übernimmt ihn (M19); Rollbackgrenze mit dem alten Reader belegt.
- Docker-Abnahme durch den Root (kein Uni-/YouTube-Verkehr): `docker compose config --quiet` → 0;
  `up -d` mit synthetischer `.env` unter Netzsperre startet `encode-videos` read-only, nicht-root, ohne Netz
  und ohne Secret; Herzschlag entsteht; `docker compose stop encode-videos` → Exit 0, Auftrag offen; ein
  synthetischer Auftrag wird im Container kodiert und übernommen; Bind-Override bindet beide Dienste.
  `docker compose up -d encode-videos` startet nur `initialize-storage` und `encode-videos`; `docker compose
  ps -a` zeigt keinen Sync-Container. Ungültige `PANDA_VIDEO_MAX_MIB` → `Restarting`, keine neue Logdatei.
  `docker compose run --rm encode-videos irgendwas` → Exit 4 ohne Logdatei.
- README und `template.env` aktualisiert; `git diff --check` sauber; Commits nach Conventional Commits über
  `.githooks/pre-commit`, ohne `--no-verify`.
- Unabhängiger Claude-Review (D62) ohne Blocker und Major.
- Live L1–L3 bleiben Operatoraufgabe; bis dahin ist O20 offen.

## 15. Ersetzte Aussagen

- [AP-E](AP-E.md): E-5 (Kodierung nach allen Downloads im Lauf), §2.2 (`kodiere_ausstehende`, Warteschlange
  im Lauf, zweites Ergebnis je Kurs), §2.5 (Teile nur mit starkem `ETag`, Einantwort-Fallback), §2.6 (Ablauf
  im Lauf, Secretprüfung der Kodierausgabe, Parallelität, Platz), §5 (Risiken zum Lauffenster und zum
  fehlenden starken `ETag`).
- [AP-B](AP-B.md): `kodiere_ausstehende` nach dem letzten Kurs und die Vereinigung beider Ergebnisse
  (§3 Schritt 7, §4 Schritt 13, §6–§8, §10); ersetzt durch `kodierstand`, `ausstehend` und den Bereich
  `panda:kodierung` (§7).
- [AP-F](AP-F.md): §4 „Erst alle Downloads, dann nacheinander kodieren“ und Quellen „vor der Kodierung
  gesammelt“; §6 ffmpeg-Beleg im Lauf; ersetzt durch §6.4, §7.3 und Live L1–L3.
- [Compose-only](Compose-only.md): §2.1 Start mit `docker compose up` und endender Job, §2.8 Override nur
  im Sync, §2.9 ffmpeg im F-Bericht; ersetzt durch §9 und §7.3.
- `README.md` (Schnellstart, Betrieb, Hostbestände, Videos, Fallback-Satz) folgt in Schritt 10.
