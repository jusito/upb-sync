# Plan AP E: Downloads und Videos

Betriebsnachtrag D57: Host-Setup und alte F-Einstiege sind durch [Compose-only](Compose-only.md) ersetzt; folgende ursprüngliche Planung bleibt historisch.

Nachtrag D58–D61 (Entwurf 2026-11-03): [Medien-zweistufig](Medien-zweistufig.md) ersetzt E-5, die Warteschlange im Lauf und `kodiere_ausstehende` (§2.2), die Teilebindung nur über starken `ETag` samt Einantwort-Fallback (§2.5), Ablauf, Secretprüfung der Ausgabe und Parallelität der Kodierung im Lauf (§2.6) sowie die zugehörigen Risiken in §5.

Status: Entwurf 2026-10-27, abgeglichen mit AP-B nach D50–D52 · Grundlage: [spec.md](../spec.md) §2, §5.2, §8 (S5, E2, E5),
[request-policy.md](../request-policy.md) §1.6, §1.8, §1.9, §2.1 P7, §2.2, §2.6 (Sicherheitsvertrag),
[notes-from-spec.md](notes-from-spec.md) §3, §5 (T-05, T-08, T-16, T-17, T-20), [decisions.md](../decisions.md)
D12, D20, D26, D32, D44 · baut auf dem Code von AP A auf (`src/panda_sync/`, Stand `main`).

## 1. Ziel und Abgrenzung

**Ziel:** Aus den Links, die B liefert, entstehen vollständige, geprüfte Dateien in `data/`:
Dateien und Ordnerinhalte über `pluginfile` (P7), ViMP-Videos (V1 → V2 → V3) und YouTube-Videos
über eine fest gepinnte `yt-dlp`-Version (Y1–Y3), Videos neu kodiert mit `ffmpeg` (D12/D20). Alles
offline gegen den lokalen Testserver aus A und synthetische Medien.

**Nicht in E:** Parser für PANDA-Seiten, also das Finden der Links, Ordnerseiten, Rolle und Herkunft
(B); Login, Kursliste und Live-Lauf (F); Löschen nicht mehr verlinkter Dateien, Health H1–H4 und
Aufbewahrung (G). E meldet nur, welche Dateien dieser Lauf bestätigt hat, und ob der Bereich vollständig ist.

**Annahmen** (im Review bestätigen):
- E-1 B merkt jeden Link vor der Übergabe mit `kontext.merke_link(url, Herkunft(regel, kurs))` und hat
  die Rolle gesetzt. E prüft die Rolle nicht selbst. Das tun `Kontext` und `policy` (§1.12, Kursbindung).
- E-2 S5 wird in E offline mit einem **synthetischen Replay-Mock** der gepinnten Version nachgewiesen.
  Den echten Verkehr (O12) belegt der Live-Check in F über das Log, das jeden gesendeten und jeden
  abgelehnten Request mit Regel-ID enthält (§1.10). Das braucht eine kleine Spec-Änderung (§7). Eine echte
  Aufzeichnung nimmt nur der Nutzer auf, nie ein Agent.
- E-3 YouTube ohne JS-Runtime, also mit dem Client `visionos` (§2.5). Fehlen live brauchbare Formate,
  ist eine JS-Runtime eine Policy-Änderung und braucht eine Nutzerentscheidung (F9, §5).
- E-4 (Nutzer, 2026-10-27: „720p als Zielgrenze“, D56): gespeicherte Videos maximal 1280×720,
  ohne Upscale, Seitenverhältnis erhalten, gerade Encodermaße. Bekannte Quellen bis 720p bevorzugen;
  YouTube bei Bedarf bis 1080p. ViMP behält bei unbekannter Default-Auflösung den `selected`-Fallback
  (Root-Auslegung der Zielgrenze, keine weitere Nutzervorgabe und keine Garantie zur Quellhöhe).
- E-5 Downloads laufen nacheinander, immer nur ein `ffmpeg`. Die automatische Threadwahl garantiert keine
  volle Kernauslastung (§2.6). Kodiert
  wird erst nach allen Downloads des Laufs (`kodiere_ausstehende`, §2.2). Sonst läuft die PANDA-Sitzung
  (7200 s ohne Request) während `veryslow` ab (Hinweis aus AP-B §Schnittstellen).
- E-9 E wird in Welle 1 vor B umgesetzt (D52). Kein E-Test importiert B-Code: Die Tests erzeugen
  `MedienLink` direkt und merken die Herkunft selbst mit `kontext.merke_link`, so wie B es später tut.
- E-6 Videos sind Links mit `art=VIDEO` von B oder Antworten mit `Content-Type: video/*`. Neue oder
  geänderte Quellen werden als `.mp4` kodiert; geprüfte Wiederverwendung ist in §2.3/§2.4 geregelt.
- E-7 Die ursprünglichen E-State-Erweiterungen blieben bei Version 1. Der Nachtrag zum
  ViMP-Quellinhaltshash (§2.4) beschreibt die Reader-/Rollbackgrenze für vorhandene Bestände.
- E-8 Scheitert eine Datei, wird der Bereich ihres Kurses unvollständig (Exit 1). Die übrigen Dateien
  laufen weiter; die alte lokale Datei bleibt.

## 2. Dateien und Struktur

```
src/panda_sync/medien/
  __init__.py  exportiert Art, MedienLink, MedienErgebnis, verarbeite, kodiere_ausstehende (D50)
  auftrag.py   MedienLink, Art, MedienErgebnis (Schnittstelle zu B, §2.2)
  download.py  Lader: Kopf prüfen, Version vergleichen, Wiederaufnahme, Teildatei, Größe prüfen
  ordner.py    Zielname aus der P7-URL (Unterordner bei mod_folder), Bereinigung, Kollision
  mp4info.py   ISO-BMFF-Boxen lesen: Audio-Codec (mp4a/OTI 0x40 = AAC), Dauer, Videospur; ohne ffprobe
  video.py     Neukodierung über FfmpegAufruf, Ausgabe in memfd, dann durch den StromPruefer; Timeout, Erhalt
  vimp.py      V1-Antwort lesen → V2 → V3; Secrets registrieren
  youtube.py   starte_ytdlp → Extraktion → Formatwahl → Y3 über download.py → beende_ytdlp
  sync.py      verarbeite (Downloads je Kurs), kodiere_ausstehende (am Ende); Integritätsprüfung
src/panda_sync/netz/ytdlp.py   PolicyRH, PandaYoutubeDL (nur dieser Handler), Audit-Hook als Zusatzschutz
tests/hilfen/medien_routen.py  eigene Routen (D51): Range, ETag-Varianten, Abbruch, ViMP, YouTube-Replay
Änderungen an A: netz/unterprozess.py, ablage/ablage.py, ablage/state.py, ausgabe/fehler.py,
  tests/test_architektur.py, pyproject.toml, uv.lock, Dockerfile, compose.yaml (`PANDA_VIDEO_MAX_MIB`); tests/hilfen/testserver.py nur
  generisch (Route als Funktion der Anfrage, `abbruch_nach` Bytes), nach D51 nur, wenn E zuerst merged
tests/medien/  test_download.py test_ordner.py test_mp4info.py test_video.py test_vimp.py
               test_youtube.py test_sync.py test_kanaele_e.py; tests/netz/test_ytdlp.py
tests/fixtures/vimp/embed.html  tests/fixtures/youtube/{watch.html,player.json}  (synthetisch, D29)
```

**Begründung:** `yt_dlp` wird nur in `netz/ytdlp.py` importiert. Dort liegt auch die einzige Brücke zum
`PolicyClient`. Der Architekturtest prüft das, ebenso `sys.addaudithook` nur dort. Medien kommen
nie aus dem Repo; Testclips erzeugt eine Session-Fixture mit `ffmpeg -f lavfi`.

### 2.1 Versionen

| Was | Version | Grund |
|---|---|---|
| `yt-dlp` | `==2026.10.26` (Tag-Commit `f264a6c`), ohne Extras | aktuelle Stable; ohne `[default]` fehlen `requests`, `curl_cffi`, `websockets` und `yt-dlp-ejs`, also keine weiteren Handler und keine Löser-Skripte. `requires-python >=3.11`, 3.14 ist gelistet |
| `ffmpeg` | Debian-trixie-Paket, Version als sichtbares `ARG FFMPEG_VERSION` im Dockerfile | `libx264` und AAC-Encoder enthalten; nur im Runtime-Image |

Ein Update von `yt-dlp` braucht einen neuen Nachweis S5 und einen neuen Live-Check O12 (Policy §2.6).

### 2.2 Schnittstelle zu B

```python
class Art(StrEnum): DATEI, VIDEO, VIMP, YOUTUBE
@dataclass(frozen=True)
class MedienLink:
    art: Art
    url: str          # absolut, wie in der Antwort: P7-URL, V1-Embed-URL (Iframe aus P5 vimp), YouTube-Link
    kurs: int         # courseid; Rolle studierend gesetzt (E-1)
    ordner: Path      # Zielordner unter data/, schon über ablage.platziere bestimmt (Aktivität oder Abschnitt)
    cmid: int | None = None   # Pflicht bei VIMP (Dateiname, State-Schlüssel)
@dataclass(frozen=True)
class MedienErgebnis:
    vollstaendig: bool             # alle Links dieses Kurses erfolgreich (für spec §5.1)
    dateien: frozenset[Path]       # lokale Pfade, die dieser Lauf bestätigt hat (G löscht den Rest)
    fehler: tuple[Fehler, ...]
def verarbeite(links: Iterable[MedienLink], umgebung: Umgebung) -> MedienErgebnis   # sync.py, je Kurs
def kodiere_ausstehende(umgebung: Umgebung) -> dict[int, MedienErgebnis]            # sync.py, einmal am Ende
```

Die Typen gehören zu E (`panda_sync.medien`, D50); B erzeugt sie und importiert sie aus `panda_sync.medien`,
so wie AP-B §Schnittstellen es annimmt (`Art`, `MedienLink`, `MedienErgebnis`, `medien.sync.verarbeite`).
`verarbeite` lädt nur: P7, V1–V3 und Y1–Y3, solange die Sitzung lebt. Videos landen als vollständige
Teildatei in einer Warteschlange im Lauf. `kodiere_ausstehende` ruft der PANDA-Adapter nach dem letzten Kurs
auf. Es kodiert alles und liefert je Kurs ein zweites Ergebnis mit den Videodateien. Der Kursbereich ist nur
vollständig, wenn beide Ergebnisse es sind. Diesen zweiten Aufruf nennt AP-B noch nicht (Nachtrag dort, durch
den Orchestrator). Einen `MedienLink` mit `ordner` = `eigene_abgabe/` (AP-B, O13) behandelt E wie jede
`DATEI`. ViMP-`key` und -`token` der Embed-URL registriert B schon; E registriert zusätzlich die Werte aus
der V1-Antwort (§2.4).

B garantiert die Herkunft: P7 aus der Antwort, in der der Link stand. V1 kommt mit Regel `P5` (Iframe der
`vimp`-Seite), YouTube mit einer PANDA-Regel (`starte_ytdlp` verlangt `P1`–`P13`). Ordnerseiten liefert B
als einzelne P7-Links. Den Unterordner leitet E aus dem Pfad nach `mod_folder/content/<rev>/` ab, also
nicht über `download_folder.php` (verboten). `VIDEO` setzt B bei `<video><source>` bzw.
`a.mediafallbacklink`. Embeds `/embed/<id>` schreibt `kontext.starte_ytdlp` schon zu `watch?v=` um.

### 2.3 Datei-Downloads (P7, Notizen §3)

- **Ein Request, Kopf zuerst:** Ein GET mit `Accept-Encoding: identity` und `Range: bytes=<n>-`
  (`n` = 0 oder die Länge der Teildatei). Status, `ETag`, `Content-Range`, `Content-Length` und
  `Last-Modified` werden gelesen, bevor ein Byte geschrieben wird. Ist die Version gleich dem State-Eintrag
  des lokalen Pfads und stimmt der SHA-256 der lokalen Datei, wird die Antwort geschlossen
  (`unveraendert`, kein Body). Kein `HEAD`, kein `If-None-Match`, kein `If-Range` (O8).
- **Version (spec §5.2):** starker `ETag`; ohne ihn Größe (Gesamtgröße aus `Content-Range`, sonst
  `Content-Length`) plus `Last-Modified`; ohne beides immer laden und nur bei anderem SHA-256 ersetzen.
  Die Revision im Pfad ist kein Merkmal, denn Moodle ignoriert sie (research `panda-har.md` §4).
- **Wiederaufnahme** nur mit starkem `ETag` (kein `W/`). Gültig ist nur 206 mit gleichem `ETag` und
  `Content-Range: bytes <n>-<m>/<gesamt>` mit gleichem `n` und gleichem `gesamt`. Bei 200 wird die
  Teildatei verworfen und die Antwort als ganzer Download genommen. Bei 416 oder jeder anderen
  Abweichung: Antwort schließen, ohne Teildatei neu beginnen (höchstens einmal je Datei und Lauf).
  Ohne `ETag` wird nie fortgesetzt (ViMP).
- **Teildatei** `state/teile/<sha256(lokaler Pfad)[:16]>.teil` über die Ablage, je Chunk durch den
  `StromPruefer`; geschrieben wird nur, was `freigeben()` geprüft zurückgibt (A). **Beim Anhängen** baut
  ein frischer `StromPruefer` seinen Dekoderzustand vollständig neu auf. Dazu läuft die ganze vorhandene
  Teildatei noch einmal durch ihn, ohne Ausgabe; erst danach kommen die neuen Bytes. Ein Rest von „längstem
  Secret − 1“ Byte reicht nicht, denn offene Kodierungen (Hex, Prozent, HTML, JSON) sind länger. Findet der
  Prüfer schon in der Teildatei ein Secret, wird sie gelöscht. State `teile[schluessel]` bindet außerdem
  `quellidentitaet`, `quellpfad` und den endgültigen lokalen
  `ziel`-Pfad. Vor **Resume und vollständigem Quellcache** muss die Quellidentität übereinstimmen;
  derselbe ETag/Größenwert einer anderen Ressource genügt nicht. Am Ende muss die Länge gleich
  `gesamt` sein (sofern bekannt); sonst bleibt der Bereich unvollständig (`download_unvollstaendig`).
- **Sichtbar** wird die Datei nur vollständig und geprüft: `ablage.schreibe_strom(ziel, lies(teil))`
  (Temp im Zielordner, `fsync`, `os.replace`), danach `DateiEintrag` mit SHA-256 und Löschen der
  Teildatei. `state/` und `data/` sind getrennte Mounts, `os.rename` wäre dort `EXDEV`; deshalb wird kopiert.
- **Erhalt:** Bei Netzfehler, Timeout, Statusfehler, `Content-Encoding` ≠ identity, Login-Umleitung
  (3xx auf `/login/`, nie gefolgt) oder HTML statt Datei bleiben die alte Datei und ihr State-Eintrag
  unverändert. Die Teildatei bleibt nur bei starkem `ETag`.
- **Name:** letztes Pfadsegment, prozentdekodiert, `pfade.bereinige`; bei `mod_folder` Unterordner aus dem
  Pfad. Erst die endgültige Endung wählen (Videos `.mp4`), dann dieses Ziel kollisionsfrei reservieren:
  `pfade.kollision(name, quellpfad)`. Bei MIME-erkannten Videos fällt diese Wahl nach dem Kopf, vor
  jedem Body-Schreiben. Queue, Teilschlüssel und State verwenden genau dieses Ziel, auch im Folgelauf.
  Alle vorhandenen State-Ziele sind belegt; zusätzlich bleiben die Adapterdateinamen `kurs.json`,
  `aktivitaet.json`, `termine.json`, `stundenplan.json`, `anweisungen.md`, `anweisung.md`, `bewertung.json`,
  `feedback.md` und `review__a<attemptid>.md` im jeweiligen Zielordner vor der ersten Anlage reserviert.
  Gleichnamige Downloads erhalten das bestehende `~<8 Hex>`-Suffix. Normale Namen bleiben unverändert.
  Nie `Content-Disposition` (Secret-Kanal T-05).
- **Integrität (Garantie 4):** Vor den Downloads prüft `sync.py` jede Datei aus `state.dateien` per
  SHA-256. Ist sie geändert oder fehlt sie, wird der Link dieses Laufs ohne Versionsvergleich neu geladen
  (Videos: neu kodiert), Log `integritaet_wiederhergestellt`.

#### Quellidentität und State-Allowlist

`quellidentitaet` ist ausschließlich ein 64-stelliger SHA-256-Hexdigest. Grundlage ist die kompakte
ASCII-JSON-Liste `[normalisiere(request_uri)]`; `normalisiere` aus dem Kontext entfernt Fragmente
und übernimmt dieselbe URI-Normalisierung wie der Request. **Die gesamte Query ist Teil des
Digest-Eingangs** (enge ViMP-Ausnahme im Nachtrag §2.4), denn etwa zwei `videoplayback`-Ressourcen
können denselben Origin/Pfad, aber unterschiedliche Query-IDs haben. Bei YouTube folgen zusätzlich `youtube/<videoid>` und `format_id`
in der Liste. URI/Querywerte bleiben im Speicher und werden nicht als State- oder Dateinamensfeld
abgelegt. Eine geänderte signierte URI zählt konservativ als andere Ressource: ohne belegte
Äquivalenz kann dann auch bei gleichem Validator erneut geladen werden.

- `DateiEintrag.quellidentitaet` bindet den bestätigten Datei-Validator; pro YouTube-Spur trägt auch
  `spuren[]` einen eigenen Digest. Fehlender Digest bei einem älteren Eintrag erlaubt keine Wiederverwendung.
- Optionaler ViMP-Originalquellhash am `DateiEintrag`: `quellinhalt_sha256` im Nachtrag §2.4.
- `State.teile` erlaubt nur `quellidentitaet`, `quellpfad`, `ziel`, `etag`, `gesamt`, `laenge`,
  `vollstaendig`, `version`, `sha256`, `format_id`. `quellpfad` bleibt queryfrei (ViMP: `vimp/m<cmid>`).
  `version` erlaubt nur `etag`, `groesse`, `last_modified`.
- `DateiEintrag.spuren[]` erlaubt nur `format_id`, `groesse`, `last_modified`, `etag`, `quellidentitaet`.
  Ein Digest-Feld nimmt nur SHA-256-Hexwerte an, kein URI-Feld oder Rohquery. Die Allowlist wird beim
  Lesen und Schreiben geprüft; Legacy-Teilfelder ohne Digest werden nicht fortgesetzt oder als Cache vertraut.

### 2.4 ViMP (V1 → V2 → V3, D26, D44)

- V1 = Embed-URL unverändert senden, mit `kurs`. Cookies von `videos.` hält der `PolicyClient` je Host;
  PANDA-Cookies gehen nie dorthin (§1.8, schon in A).
- Aus der V1-Antwort (höchstens 2 MiB): JSON `sources[]` mit `src`, `label`, `selected` (JS-Escapes `\/`
  dekodieren); `src` mit Pfad `/getMedium/<key>.mp4`; `jQuery.get('/media/playercomm?…')`; `videoDuration`
  (Sekunden). `key`, `token` und nichtöffentliche Query-Werte kommen **vor** jeder weiteren Verwendung ins
  `SecretRegister`. Fehlt ein Teil, ist der Bereich unvollständig (`vimp_struktur`).
- **Vertragsdelta: Format aus der Playerseite (Nutzerauftrag 2026-10-28).** `sources[].src` liefert
  die Quell-URL einschließlich Querywerten; sie wird nach dem bestehenden JSON-/HTML-Dekodieren
  und Auflösen relativer Links unverändert genutzt. Nur an `https://videos.uni-paderborn.de`
  (auch `:443`, ohne Userinfo), Pfad `/getMedium/<key>.mp4`, ist das Queryfeld `format` ein
  öffentliches Metadatum, unabhängig von Wert und Länge. Keine Formatwerteliste oder zusätzliche
  Nutzerwahl. Die bestehenden öffentlichen V2-Metadaten bleiben `action=mediaview`,
  `context=embeded` und die dezimale `id` am passenden `playercomm`-Endpunkt.
  `key`, `token`, unbekannte Queryfelder und andere Authorities/Pfade bleiben konservativ
  geschützt, auch bei gleichem Wert wie `format`. Bereits registrierte gleiche Bytes werden
  nicht freigegeben; globale Secretprüfung, Request-Policy und 720p-Auswahl bleiben unverändert.
- `merke_link(v2, Herkunft("V1", kurs))`, `merke_link(v3, Herkunft("V1", kurs))`; V2 senden (Antwort
  verwerfen), dann V3 über `download.py` (ohne `ETag`: Version = Größe + `Last-Modified`, keine Wiederaufnahme).
- Datei `<ordner>/video.mp4`, State-Schlüssel `vimp/m<cmid>`: Die Medien-URL enthält den Key und ist ein
  Secret, deshalb kommt sie nie in `quellpfad`.

#### Nachtrag: ViMP-Inhaltsidentität bei Auth-token-Wechsel (umgesetzt 2026-10-28)

Ziel: Ein bestätigtes ViMP-Video bleibt bei ausschließlich geändertem Auth-`token` ohne
Medienbody und Encoder bestätigt. Synthetische produktive Proben belegen den bisherigen
Token-only Cachemiss; die im Nutzerlauf wechselnde URI-Komponente ist unbekannt.

- **Geltung:** ausschließlich GET auf HTTPS-`videos.uni-paderborn.de` ohne Userinfo, Port
  implizit oder explizit 443, passender V3-Pfad `/getMedium/<key>.mp4`, Kurs und exakter
  `quellpfad` `vimp/m<cmid>`. Vor Übernahme/Persistenz muss der produktive Client den Abruf
  tatsächlich als V3 mit studierender Rolle und passender V1/V2-Herkunft freigegeben haben.
  Kein bloßer URL-/Quellpfad-Hinweis umgeht diese Prüfung; andere Quellen behalten ihre Identität.
- **Canonicalform:** kompakte ASCII-JSON-Liste
  `["vimp-inhalt-v1", kurs, "vimp/m<cmid>", bereinigte_uri]`, danach SHA-256.
  `bereinigte_uri` verwendet die bestehende Requestnormalisierung (Host/Standardport wie Policy,
  kein Fragment); nur der Wert genau eines eindeutig benannten, nichtleeren `token=`-Felds
  wird leer repräsentiert. Feldposition und `token=` bleiben erhalten. Alle anderen Rawqueryteile
  bleiben bytegetreu einschließlich Reihenfolge, Trennzeichen und Unterschied `format`/`format=`;
  keine Dekodierung, Sortierung oder Entfernung anderer Felder. Medienkey/Pfad und jeder
  `format`-Wert bleiben Bestandteil; unbekannte Queryfelder bekommen keine Ausnahme.
  Fehlendes/leeres Token, doppelte Querynamen oder mehrdeutige Tokenformen (kodierter Name,
  abweichende Großschreibung) erhalten keine Ausnahme: bisherige vollständige URI-Identität
  und bestehende Fehler-/Policy-/Secretguards gelten weiter. Keine neuen Pflichtparameter.
- **Schutz:** Gesendete URI und Registrierung aller Keys/Tokens/sonstigen Secrets unverändert.
  Gleiche Inhaltsidentität allein genügt nie: aktueller Quellvalidator und lokaler SHA-256 müssen
  passen, ein Video benötigt `kodiert: true`; defekte/fehlende Dateien oder geänderte Versionen
  neu laden/kodieren. ViMP bleibt ohne Teilresume; P7 und YouTube bleiben unverändert.
- **State/Migration:** vorhandenes Feld `quellidentitaet` bleibt 64-stelliger Digest; keine
  Schemaerweiterung, Rohwerte oder zusätzlichen Identitätshashes in State/Logs/Dateinamen.
  Nur im Speicher zusätzlich den bisherigen Digest der aktuellen ganzen URI berechnen.
  Bei anwendbarer Ausnahme darf ein Legacy-Dateieintrag nur mit diesem URI-Nachweis, Ziel/Quellpfad,
  Validator, lokalem Hash und Kodiernachweis ohne Body lazy auf die neue Identität wechseln.
  Vollständige Legacy-Quellcaches dürfen nur mit demselben URI-Nachweis, Ziel/Quellpfad, Version,
  vollständiger Länge, SHA-256 und erneuter Secretprüfung übernommen werden. Das beweist noch
  keine Bindung einer älteren kodierten Datei: ohne passenden Dateinachweis bleibt Kodierung nötig.
  Nicht umkehrbare alte Digests werden nie allein über cmid/Größe/Last-Modified umgedeutet.
  Bei regenerierter URI ohne passenden Nachweis gegebenenfalls einmal neu laden/kodieren; für
  vorhandene Nutzerdateien ist Wiederverwendung nicht zugesichert. Fehlende Digests bleiben unbewiesen.
  Updates nur nach allen Guards, im `dry-run` keine Persistenz. Inkrementelles Zusammenführen
  mit aktuellem B/C-State und Video-/Kopierqueue erhalten; kein globaler State-Umbau.
- **Teilzuordnung:** Lookup berücksichtigt neue Identität sowie ausschließlich bewiesene Legacy-
  Kandidaten. Zielbindung, eindeutiger Treffer und R1/R6-Kollisionsschutz bleiben zwingend;
  kein fremder Teil wird übernommen, überschrieben oder gelöscht, kein mehrdeutiger Treffer gewählt.

Umgesetzt nach Plan-/Policyfreigabe, jeweils Test zuerst → kleinster Fix → Prüfung:

| Schritt | Konkrete Verifikation (nur synthetisch, produktiver Client/Lader) |
|---|---|
| Identitätsbildung an ViMP-Grenze, keine globale Normalisierung | Zwei echte Folgeläufe mit nur Tokenwechsel: jeweils V3-Kopf, 0 Medienbodybytes, 0 Encoderstarts; unveränderte Zieldatei/mtime. Defaultport und explizites 443 gleich, von Policy erlaubte Hostform gleich. |
| Ressourcen-/Policygrenzen erhalten | Key/Pfad, cmid/Kurs, `format` einschließlich leerer Formen, andere/zusätzliche unbekannte Querywerte/Reihenfolge verändern Identität oder werden abgelehnt; doppelte/kodierte Tokenformen ohne Ausnahme. Fremdhost/Port/Userinfo sowie fehlende/falsche Rolle/Herkunft: Transportdelta 0. |
| Bestandsschutz und Legacy-Übergang | Legacy-Match der aktuellen vollen URI: Dateiskip mit lazy Upgrade, nächster Tokenwechsel ebenfalls Skip; passender vollständiger Quellcache spart Body, aber ersetzt fehlenden Kodiernachweis nicht. URI-Mismatch, fehlender Digest, Validatoränderung, lokaler/Cache-Hashschaden, unvollständiger/mehrdeutiger Teil: keine falsche Wiederverwendung; bei Fehler alte Ziele erhalten. |
| Integration ohne Nebenänderung | R1-Quellenwechsel und R6-belegter fremder Standardschlüssel bleiben geschützt; Kursbewegungen über mehrere Batches, Encoderfehler/Retry im Folgelauf, Kopierqueue und fremder State erhalten. `dry-run` bytegleich ohne Persistenz; P7-/YouTube-Folgeläufe und volle Offline-Suite grün; synthetische Secrets in URLs/Metadaten/Fehlertexten bleiben aus allen Ausgabekanälen, keine neuen Identitätslogs. |

Kosten/offen: Legacy kann einmalige Neuverarbeitung erfordern; private Wechselkomponente und
realer CPU-/Netzengpass bleiben unbekannt. Keine Parallelitäts-, Preset- oder Qualitätsänderung.
Die enge Ausnahme beruht auf der fachlichen Annahme, dass `token` ausschließlich den Zugriff
steuert; Key/Pfad, `format` und alle übrigen Queryunterschiede bleiben gebunden. Die öffentliche
Vendor-FAQ zu URL-Signing behandelt HLS und belegt diese Rolle am konkreten `getMedium`-MP4-
Endpunkt nicht. Dessen genaue Serversemantik und der private URI-Wechsel sind nicht live verifiziert.
Die produktiven Mehrlauf-/Migrations- und Schutzregressionen stehen in
`tests/medien/test_vimp_identitaet.py`; `download.py` nutzt das bestehende Digestfeld.

#### Nachtrag: ViMP-Quellinhaltshash spart bytegleiche Neukodierung (umgesetzt 2026-10-28)

Ziel: Nach notwendigem vollständigem Quellenlesen gleiche Rohbytes erkennen und eine gültige
Kodierausgabe erhalten. Das ist ein Encoder-Skip, kein zusätzlicher HTTP-Cachehit. Numerische
Queryfelder bleiben wie alle übrigen unbekannten Felder identitätsbestimmend; keine weitere
Queryausnahme oder Annahme über deren private Rotation/Serversemantik.

- **Kleines Schemadelta:** optional `DateiEintrag.quellinhalt_sha256: str | None = None`,
  nur für `kodiert: true` und `quellpfad` `vimp/m<cmid>`. Wert ausschließlich 64-stelliger
  kleingeschriebener SHA-256 der vollständigen Originalquelle dieses Encodes, nicht der Ausgabe
  oder URI; fehlend/`None` heißt unbekannt, dann beim Schreiben das Feld weglassen. Ungültige
  Werte beim Lesen und vor dem Schreiben ablehnen; übrige Allowlist bleibt strikt. `sha256` bleibt Encoded-Hash,
  `quellidentitaet` bindet weiterhin die Adresse; `teile`/`spuren` unverändert. Keine Rohwerte,
  zusätzlichen URI-Hashes oder neuen Hashlogs. Ein vorhandener Quellcache-SHA liefert den Eingabedigest.
- **Kompatibilität:** `version: 1` bleibt; neuer Reader liest alte States ohne Zusatzfeld. Alte
  Reader lehnen Einträge mit dem unbekannten Zusatzfeld ab, auch bei gleicher Versionsnummer;
  keine behauptete Rückwärtskompatibilität. Rückkehr zur alten Anwendung verlangt bei gestopptem
  Lauf kontrolliertes Entfernen ausschließlich dieses optionalen Nachweises; dabei geht der
  Optimierungsnachweis verloren. Kein automatischer Downgrade oder Ableiten aus Encoded-Hash/Metadaten.
  Altbestände ohne Quellhash behalten den bestehenden URI-/Validator-Skip, erhalten aber keinen
  neuen Bytevergleichsskip und keinen nachträglich geratenen Quellhash; einmaliges Kodieren kann
  erforderlich sein. Für die sechs vorhandenen Nutzerdateien wird keine Wiederverwendung zugesichert.
- **Geltung/Guards:** nur gleicher Zielpfad und `vimp/m<cmid>`, bestätigter `kodiert: true`-Bestand
  mit gültigem Quellinhaltshash, aktuell echter V3-Freigabe für Kurs/Rolle und V1/V2-Herkunft.
  Adresse/Version wechseln weiterhin über eine neue geprüfte Antwort; keine fremden Teilbytes.
  Erst vollständigen Frischdownload abschließen oder einen eindeutig ziel-/ressourcengebundenen
  vollständigen Cache mit allen bisherigen Länge-/Version-/Hash-/Secretguards erneut prüfen.
  Danach aktuelle vollständige Quellenbytes gegen deren bestätigten Digest und den gespeicherten
  Originalquellhash vergleichen; lokale Encoded-Bytes nach dem gegebenenfalls langen Quellenlesen
  erneut gegen den alten `sha256` prüfen. Nur wenn alle Nachweise passen, Encoder auslassen.
  Geänderte Quelle, fehlender Quellhash/Encode-Nachweis oder beschädigter lokaler Bestand führen
  weiter zur Kodierung, sofern die Quelle gültig ist; defekter Cache wird nicht als gültige Quelle
  benutzt. Kein neuer Bytevergleichsskip allein aus Validatoren/Größe/cmid. P7/YouTube bleiben unverändert.
- **Nachweis beim echten Encoding:** Quellhash nur von der vollständig geprüften, dem Auftrag
  zugeordneten Rohquelle erfassen. Vor Encoderstart und im vorhandenen `vor_ersetzen`-Rückruf
  muss die Quelle weiter denselben Hash haben; neuen Dateieintrag samt Quellhash dort vorprüfen.
  Änderung/Secret-/Validierungsfehler vor Replace: alte Ausgabe erhalten, keinen neuen Nachweis
  auf sie übertragen. Nach Erfolg genau den geprüften Eingabedigest speichern, nicht später aus
  einem anderen/veränderten Teil ableiten. Datei- und State-Replace sind keine gemeinsame Transaktion.
- **Commit/Cleanup:** beim Bytevergleichsskip Zielbytes/mtime unverändert lassen; aktuelle
  Quellidentität/Validatoren und Quellinhaltshash zusammen mit dem bestehenden Encoded-Hash
  als geprüften Dateieintrag inkrementell in den aktuellen B/C-State committen. Erst danach
  ausschließlich den zugehörigen Teil/Teilnachweis entfernen. Fehler vor State-Replace erhalten
  den alten Eintrag; Fehler danach können bereits den gültigen neuen Eintrag hinterlassen. Aus
  fehlgeschlagenem Commit keine Cleanupfreigabe ableiten; gültige Quelle erhalten. Bei echter Kodierung
  nach Ausgabe-Replace, aber vor erfolgreichem Statecommit bleibt der neue Nachweis unbestätigt;
  Quellcache erhalten und lokale Integrität im Folgelauf erneut prüfen. Cleanupfehler erzeugen
  keine falsche Zuordnung. R1/R6, andere Stateeinträge, Kursbewegungen und Video-/Kopierqueue
  erhalten. `dry-run` liest keinen neuen Body für diesen Nachweis und persistiert nichts.

Umgesetzt nach Planfreigabe: Test zuerst → kleinster Fix → gezielte und volle Offline-Suite:

| Schritt | Konkrete produktive Zwei-/Mehrlaufabnahme (nur synthetisch/Loopback/Mock) |
|---|---|
| Optionalen Quellhash validieren und beim erfolgreichen ViMP-Encoding speichern | Neuer Reader liest Legacy ohne Feld und roundtrippt gültigen Hash; falscher Typ/Länge/Hex/Quelltyp/fehlender Kodiernachweis sowie sonstige neue Felder abgelehnt. Fehlenden Wert weglassen; alter Reader akzeptiert alte Form und lehnt angereicherten Eintrag ab. |
| Bytevergleich nach geprüftem Neuabruf | Erstlauf erzeugt echten Encode/Sourcehash. Zweiter und dritter Lauf ändern numerischen Querynamen/-wert, andere gebundene Query oder Validator bei gleichen Bytes: vollständige Bodies gezählt, Encoderstarts 0, Zielbytes/mtime gleich, aktuelle Metadaten gespeichert. Token-only-Folgelauf behält 0 Body/0 Encoder. |
| Positive Cache-/Negativ- und Racegrenzen | Gültiger vollständiger Cache spart Body und nach Hashgleichheit Encoder; Legacy ohne Sourcehash, geänderte Quellbytes, gleichlange lokale/Cachekorruption, falscher Pfad/Ziel/Kurs/Origin, fehlender Kodiernachweis, Teil-/Längen-/Versionfehler/mehrdeutiger oder fremder Cache geben keinen falschen Skip. Lokale Datei während Bodylesen ändern: erneuter Hash verhindert Skip; Quelle vor Encoder/vor Replace ändern: kein falscher Originalhash an alter Ausgabe. |
| Bestandsschutz/Integration | Fehler vor Replace/vor Statecommit/nach Commit beim Cleanup injizieren, jeweils keine Falschbindung/kein fremder Verlust. B/C-State und bewegte Ziele/Queues über Batches erhalten; dry-run bytegleich, Legacy-/R1/R6-/P7-/YouTube-Regressionsfälle und volle Suite grün. Synthetische Secrets über Chunkgrenzen/Metadaten/Fehlertexte nie in Ausgabekanälen, zusätzliche Hashwerte nicht geloggt; Request-/Body-/Encoderzähler wahrheitsgemäß. |

Kosten: ein optionaler Digest pro bestätigtem ViMP-Encode, zusätzliche vollständige Hashprüfung
und erneut lokale Integritätsprüfung; unveränderte URI-Wechsel können weiter volle Netzbytes
und Secretprüfung kosten. Kein Durchsatzversprechen oder Parallelitäts-/Preset-/Qualitätswechsel.
Die produktiven Mehrlauf-, Mutations- und Fehlerpositionsproben stehen in
`tests/medien/test_vimp_quellinhalt.py`, die Schemafälle in `tests/ablage/test_state.py`.

### 2.5 YouTube: Strategie für `yt-dlp` unter der Policy (D32, Policy §1.9, §2.6)

| Option | Prüfung vor dem Senden? | Urteil |
|---|---|---|
| **eigener Request-Handler im Prozess** | ja: Der Handler bekommt jeden `Request` fertig (Methode, URL, Header, Body) und gibt ihn an `PolicyClient.senden` | **gewählt** |
| `--proxy` auf einen lokalen, policy-prüfenden Forward-Proxy | bei HTTPS sieht ein Proxy nur `CONNECT host:443`; Pfad, Query und Body nur mit TLS-Aufbruch (eigene CA, Zertifikatsprüfung in yt-dlp verbiegen) | verworfen: zweiter Netzweg, Herkunft und Aufrufbindung müssten nachgebaut werden |
| Proxy im eigenen Client | wie oben, nur im Prozess | verworfen, aus demselben Grund |
| `yt-dlp` als CLI-Unterprozess | nur über einen Proxy | verworfen; A: `yt-dlp` läuft nie als Unterprozess |

**Beleg am Code** (`yt-dlp` 2026.10.26, `git checkout 2026.10.26`):
- Jeder HTTP-Request der Bibliothek geht über `YoutubeDL.urlopen` → `self._request_director.send(req)`
  (`YoutubeDL.py` Z. 4300). Den Director baut `build_request_director(handlers, preferences)` (Z. 4343) als
  `cached_property _request_director` (Z. 4379). Auch der eingebaute Downloader nutzt `ydl.urlopen`
  (`downloader/http.py` Z. 119, 153). → `PandaYoutubeDL(YoutubeDL)` überschreibt `build_request_director`
  und legt **nur** `PolicyRH` an. Urllib, Requests, curl_cffi und Websockets gibt es dann nicht.
- `PolicyRH(RequestHandler)`: `_SUPPORTED_URL_SCHEMES = ("https",)`, keine Proxy-Schemata, keine Features
  (`networking/common.py` Z. 219–221). `_send` (Z. 362) ruft `client.senden(methode, url, headers=…,
  content=request.data)`. Weiterleitungen gehen Schritt für Schritt über `client.redirect` (§1.6, höchstens
  5), 4xx/5xx werden zu `HTTPError`, Ablehnung und `NetzFehler` zu `RequestError` ohne URL. Antwort als
  `Response(fp, url, headers, status)` (Z. 512 ff.), ohne `Content-Encoding` (httpx dekodiert).
- **Cookies:** Der Extraktor legt `SOCS` und `PREF` nur in seinen eigenen Cookie-Jar (`extractor/youtube/
  _base.py` Z. 681, 692). Einen `Cookie`-Header bilden nur die Handler aus diesem Jar; `PolicyRH` liest ihn
  nie. Ein ausdrücklicher `Cookie`- oder `Authorization`-Header lehnt die Policy ab (A, `_pruefe_header`).
- **Netz außerhalb des Directors** gibt es nur über Unterprozesse: JS-Runtimes (`jsc/_builtin/deno.py`
  Z. 37 ff., `node.py`, `bun.py`, `quickjs.py`; Standard `js_runtimes={'deno': {}}`, `YoutubeDL.py` Z. 740),
  ffmpeg-Prüfung in `_default_format_spec` (Z. 2321) und externe Downloader. Mit `js_runtimes={}` wählt
  der Extraktor `_DEFAULT_JSLESS_CLIENTS = ('visionos',)` (`_video.py` Z. 144, 2975–2999, „deprecated, some
  formats may be missing“; `visionos` hat `REQUIRE_JS_PLAYER: False`, `_base.py` Z. 309).
- **Feste Parameter** (keine Konfiguration): `js_runtimes={}`, `remote_components=[]`,
  `extractor_args={"youtube": {"player_client": ["visionos"]}}`, `allowed_extractors=["youtube"]`,
  `noplaylist=True`, `cookiefile=None`, `cookiesfrombrowser=None`, `username=password=None`,
  `usenetrc=False`, `mark_watched=False` (N-57), `cachedir=False` (sonst `Cache` unter `~`, Z. 657),
  `check_formats=False`, `ffmpeg_location="/nonexistent"`, `format` ausdrücklich (kein
  `_default_format_spec`), keine Postprozessoren, `logger=` der verwerfende Adapter aus A, `quiet`,
  `noprogress`, `socket_timeout=60`. Plugins aus: `YTDLP_NO_PLUGINS=1` vor dem Import (`plugins.py`
  Z. 197; `load_all_plugins()` in `__init__`, Z. 662). Danach `log.zaehme_bibliotheken()`.
- **Garantie 2 über die erreichbaren Netzpfade** der festen Konfiguration (Beleg am Code der Version):

  | Pfad in `yt-dlp` | in E erreichbar? | Beleg / Maßnahme |
  |---|---|---|
  | `urlopen` → Director → Handler | nur `PolicyRH` | Z. 4300, 4343, 4379; Test: `handlers.keys() == {"Policy"}` |
  | Handler `_requests`, `_websockets`, `_curlcffi` | nein: werden nur importiert, wenn das Paket da ist | `networking/__init__.py` Z. 15–40 (`try: import … except ImportError`); ohne Extras nicht installiert. Test: `find_spec` für `requests`, `urllib3`, `websockets`, `curl_cffi` ist `None`; Lock-Test: Laufzeit-Abhängigkeiten genau `httpx` (mit `httpcore`, `h11`, `anyio`, `idna`, `certifi`, `typing-extensions`) und `yt-dlp` |
  | `_urllib` (stdlib) | importiert, aber nicht instanziiert | Director-Override; der Handler existiert nicht |
  | `socks.py` | nein: nur über Proxys eines Handlers | `PolicyRH` hat keine Proxy-Schemata, `proxy=""` |
  | `utils._utils.find_available_port` | nur `bind`, kein `connect`, kein Aufrufer im Extraktionspfad | `_utils.py` Z. 4597–4603 |
  | `cookies.py`, `compat/_legacy.py` | nur Objekte bzw. Aliase, kein Senden | `urllib.request.Request` nur zum Cookie-Abgleich (Z. 1407, 1416) |
  | JS-Runtimes, ffmpeg-Prüfung, externe Downloader, `bidi_workaround`, Updater | nein | `js_runtimes={}`, keine Postprozessoren, ausdrückliches `format`, `ffmpeg_location="/nonexistent"`, Download nicht über yt-dlp, `bidi_workaround=False`, `yt_dlp.update` wird nie aufgerufen; im Image gibt es keine JS-Runtime (Schritt 13) |
  | `downloader/websocket.py` (asyncio) | nein | wir laden nicht über yt-dlp; ohne `websockets` kein Handler |

  Native Netz-Bibliotheken gibt es im Venv nicht (Lock-Test oben); `httpx` nutzt nur unser `Transport`.
- **Zusatzschutz Audit-Hook** (keine Garantie, er lässt sich z. B. über `ctypes` oder C-Erweiterungen
  umgehen): `sys.addaudithook`, einmal installiert. Er wirft, solange ein Aufruf offen ist, bei
  `subprocess.Popen`, `os.posix_spawn`, `os.exec*`, `os.system`, `os.fork`, `socket.connect` und
  `socket.getaddrinfo`, außer innerhalb von `PolicyRH._send` → `Transport` (Kontextvariable). **Prüfung
  der Registrierung:** Nach dem Installieren löst `sys.audit("panda_sync.sperre_probe")` ein Ereignis
  aus. Sieht der Hook es nicht, läuft in diesem Lauf kein yt-dlp-Aufruf (`sperre_fehlt`, YouTube-Bereiche
  unvollständig, Exit 1).
- **Betriebssystem-Grenze** (nicht in E, Option für G): yt-dlp in einem eigenen Prozess ohne Netz
  (Netz-Namespace bzw. Compose-Dienst mit `network_mode: none`). Die Requests gingen dann über eine Pipe an
  den `PolicyClient` im Hauptprozess. Das schließt auch Umgehungen in nativem Code aus (§5).
- **Ablauf:** `aufruf = kontext.starte_ytdlp(link.url, kurs)` → `extract_info(aufruf.start_url,
  download=False)` mit `format="bv*[protocol=https][height<=720]+ba[protocol=https]/b[protocol=https][height<=720]/bv*[protocol=https][height<=1080]+ba[protocol=https]/b[protocol=https][height<=1080]"`
  und `extractor_args.youtube.skip=["hls","dash"]` (`_video.py` Z. 3619: Manifeste werden dann nicht
  abgerufen). Live- und geplante Streams (`live_status` ∉ {`not_live`, `was_live`, `None`}) → `youtube_kein_format`.
  Nur wenn `info["id"] == aufruf.video` und kein Playlist-Ergebnis: Je gewählter Spur muss die URL Host
  `*.googlevideo.com` und Pfad `/videoplayback` haben. Dann `merke_link(url, Herkunft("Y2" bzw. "Y1",
  aufruf=aufruf.id, video=aufruf.video))` (Y2, wenn der Handler in diesem Aufruf eine Y2-Antwort hatte).
  Die Medien lädt `download.py` über Y3, ohne Cookies und ohne Wiederaufnahme partieller Spuren über Läufe. Vollständige,
  geprüfte Spuren bleiben bei Encoderfehler erhalten und können nach erneuter Versionsprüfung wiederverwendet werden.
  `finally: beende_ytdlp(aufruf)`. Ohne passendes Format: `youtube_kein_format`.
- **Versionsbindung der Stücke** (je Spur; RFC 9110 §15.3.7.3): Teile werden **nur** zusammengesetzt,
  wenn alle denselben **starken `ETag`** (ohne `W/`) tragen. Gleiche Größe, `format_id` und
  `Last-Modified` beweisen keine gleichen Bytes. Ein Datumsvalidator wird nicht verwendet, denn RFC 9110
  §8.8.2.2 setzt dafür zusätzlich verlässliche Uhren voraus. Mit starkem `ETag` sind Range-Stücke zu
  10 MiB erlaubt, wie yt-dlp (`_video.py` Z. 3228, 3612). Das erste Stück muss dann 206 mit
  `Content-Range: bytes 0-<e>/<gesamt>` und `gesamt == filesize` (`clen`) sein. Jedes Folgestück muss
  genau den angefragten Bereich `<a>-<b>` liefern, mit demselben `gesamt` und demselben starken `ETag`;
  sonst wird die Spur verworfen (`youtube_version`). **Ohne starken `ETag`** (keiner, `W/`, kein
  `Content-Range`) gilt der Fallback: Der Lauf schließt das erste Stück und lädt die Spur in **einer**
  Antwort ohne `Range`. Die Länge muss `filesize` sein, sonst Abbruch. Die P7-Wiederaufnahme (§2.3)
  verlangt ebenfalls einen starken `ETag`.
- **Warum nicht der yt-dlp-Downloader:** Er schreibt `.part`-Dateien selbst und am Ablage-Vertrag vorbei
  (Secret-Prüfung, Temp-Namen). Zwei Spuren müsste er mit seinem eigenen ffmpeg zusammenführen.
  `download.py` prüft dagegen Größe und Version wie bei P7 und V3.
- **Version (spec §5.2):** je Spur `{format_id, groesse, last_modified, etag, quellidentitaet}` im neuen Feld
  `DateiEintrag.spuren`, nicht als Summe. So fallen auch gegenläufige Größenänderungen der Spuren auf.
  Stimmen alle Spuren mit dem Kopf des ersten Stücks überein, wird die Antwort geschlossen und nicht
  geladen. Die Extraktion (Y1/Y2) läuft trotzdem in jedem Lauf.
- Datei `<ordner>/youtube__<videoid>.mp4`, State-Schlüssel `youtube/<videoid>`; dieselbe Video-ID wird
  im Lauf einmal geladen und für weitere Ordner lokal kopiert.
- **Synthetischer Replay-Mock (S5, T-08 in der Fassung von §7):** Der Testserver aus A bedient `GET www.youtube.com/watch`
  (`fixtures/youtube/watch.html` mit `ytcfg` und `ytInitialPlayerResponse`), `POST
  /youtubei/v1/player` (`player.json`: `playabilityStatus OK`, `videoDetails.videoId`,
  `streamingData.adaptiveFormats` mit direkten `url` auf `rr1---sn-test.googlevideo.com/videoplayback`,
  `contentLength`, `mimeType`, dazu `hlsManifestUrl` und `dashManifestUrl` auf eine Mock-Route) und
  `/videoplayback` mit Range aus den synthetischen Spuren (H.264 und AAC). Welche Felder die gepinnte
  Version braucht, ergibt sich beim Bauen des Mocks; jeder Request landet in der Aufzeichnung des
  Testservers. Die Manifest-Routen dürfen nie getroffen werden.

#### Nachtrag Y3-Redirects — Umsetzung 2026-10-28

Vertrag und Plan wurden unabhängig geprüft und vom Root vor der Implementierung freigegeben.
Ziel ist ein vollständiger Medienabruf bei zulässigen CDN-Redirects ohne zusätzliche Hostfreigaben.
Istprobe auf `b2e8b88`: Ein synthetisches Y3-302 ergibt nach einem Request
`youtube_version`/`youtube_erststatus`, ohne Teildatei. Der naive `client.redirect`-Versuch
scheitert danach mit `herkunft_fehlt` und Transportdelta 0: Y3 verlangt direkte Y1/Y2-Herkunft.

- **Ein Sprung, ein Nachweis:** Den vorhandenen `PolicyClient.redirect`/`_folge` verwenden.
  Der Client hält für eigene freigegebene Y3-Antworten einen privaten unveränderlichen Nachweis
  mit tatsächlicher Request-URI, Status/Location, Aufruf/Video/Kurs, Range/Encoding und Kette/Sprungzahl.
  Nur daraus entsteht ein einmaliger Nachweis für genau das aufgelöste nächste Ziel;
  die Y3-Policy akzeptiert ihn alternativ zur unveränderten direkten Y1/Y2-Herkunft.
  Der Kurs stammt aus dem aktiven Aufruf; ein abweichender Aufruferkurs erlaubt keinen Redirect.
  Keine erfundenen `merke_link`-Einträge und kein pauschales Hinzufügen von Y3 zu `AusHerkunft`.
  Fremde/manuell konstruierte Antworten, veränderte Bindungen, falscher Kurs und alte Aufrufe
  legitimieren keinen Request. Nachweise gelten nur im selben Client/aktiven Aufruf und werden
  bei Verbrauch, Antwortschluss oder Aufrufende ungültig. Mutable Antwortfelder sind kein Beleg.
- **Ziel und Request:** Nur echte Location-Redirects 301/302/303/307/308, höchstens fünf je
  ursprünglichem GET. Vor dem Transport vollständig prüfen und auf Regel Y3 beschränken;
  keine anderen Y-Regeln, Hosts oder Pfade. Nur GET ohne Body, den tatsächlich angefragten
  Range und Encoding-Kontext erhalten (im Lader `identity`); sonstige Header nicht weiterreichen.
  Eine fehlende/ungültige Location oder Ablehnung beendet den Abruf, ohne Retry/Login.
- **Lader und Cleanup:** Eine kleine gemeinsame Y3-Abruffunktion in `download.py` für Erst-GET,
  bestehenden Einantwort-Fallback und Folgeranges; jeder logische GET beginnt an der ursprünglichen
  Spur-URI. Zwischenantworten ohne Bodyverbrauch schließen, die finale Antwort bleibt beim Lader.
  Bei jedem Fehler alle geöffneten Antworten schließen; keine Redirectbodies persistieren,
  keine partiellen YouTube-Spuren über Läufe fortsetzen, alte Zieldateien erhalten.
- **Version und Identität:** Nur finale 200/206 prüfen und deren Bytes verwenden. Bei Redirects
  ursprüngliche plus terminale normalisierte URI mit Video/Format in den vorhandenen Digest binden;
  direkte Abrufe behalten ihre bisherige Digestform, keine neuen Statefelder/rohen URIs.
  Eine geänderte signierte Ziel-URI erzwingt damit konservativ Neuabruf statt Cachewiederverwendung.
  Alle Teile einer Spur müssen dieselbe terminale URI und denselben starken ETag haben;
  gleiche Größe/ETag bei anderem Ziel reichen nicht. Der Fallback ohne starken Validator verwirft
  die Probe vollständig und bindet erst die einzige Vollantwort an ihre terminale Ressource.
- **Diagnose und offene Reste:** Feste Redirect-Unterstufen für Location, Herkunft, Ziel, Limit
  und Ressourcenwechsel im vorhandenen `schritt`; Mediencode `youtube_version`, Exit 1 und
  tatsächliche Request-/F-Zählung erhalten. Keine Location-/Querywerte, daraus gewonnenen Hashes/Längen oder
  Originalexceptions ausgeben. ViMP übernimmt Formatwerte dynamisch aus der Playerseite (§2.4);
  der redigierte komplexe Beleg beweist keinen Wert. Keine neue Format-Whitelist und keine
  Lockerung des Schreibfilters für die vier ungeklärten `secret_teil_strom`-Abbrüche.

Abnahmematrix der Umsetzung, jeweils Test zuerst → Implementierung → gezielte Prüfung:

| Gegenfall/Positivfall | Nachweis |
|---|---|
| 302 sowie 301/303/307/308; relative/absolute Location, erlaubter CDN-Wechsel | erfolgreicher erster Range; exakt fünf Sprünge erlaubt, sechster Δ0 |
| Fremdhost, falscher Pfad/Schema/Port, Userinfo, fehlende/kaputte Location | Zieltransport Δ0; jede Antwort geschlossen |
| Gefälschte/fremde/veränderte Antwort, verbrauchter Nachweis, alter Aufruf, falsches Video/Kurs | keine Herkunftsfreigabe, Δ0; vorhandene direkte Herkunftsnegativfälle bleiben grün |
| Redirect in Erst-GET, Fallback und Folgerange; Cookie/Authorization/sonstige Header | identischer Range/identity-Kontext, keine Credentialweitergabe, keine Extraprobes |
| Wechsel von Validator, Range, Größe oder terminaler URI; Cache aus anderem Terminal | Abbruch ohne gemischte Bytes; Bestand erhalten; Fallback liefert nur seine Vollantwort |
| Synthetische Secrets/Privattexte in URLs/Headern/Exceptions; produktiver F-Bericht | keine Sensitivwerte in Kanälen/Exceptionketten; tatsächliche Requestzählung unverändert korrekt |

Abschluss Phase 2: volle Offlinesuite in eigener venv, Rootgegenproben, unabhängige Codereview,
neuer eingefrorener Subject/Patch; Gate und Merge liegen beim Root. Kein Agent-Live-/Dockerlauf.
Die Offline-Nachweise liegen in `tests/netz/test_y3_redirects.py` und
`tests/medien/test_youtube_redirects.py`: einschließlich produktivem PANDA-Kurslauf mit
CDN-Redirect, Kodierung und strengem F-Bericht; beschädigte Requestbelege bleiben ungültig.
Auch Fehler beim Schließen einer Zwischenantwort schließen das neue Ziel ohne rohe HTTPX-Exceptiontexte.

### 2.6 Neukodierung (D12, D20)

- **Enge Erweiterung des ffmpeg-Vertrags aus A** (reviewpflichtig, Garantie 2 und 3):
  - `audio_eingabe` (optional, zweite lokale Eingabe für YouTube) durchläuft dieselben Prüfungen wie
    `eingabe`, in `aufruf` und direkt vor dem Start in `fuehre_aus`: lokal, unter einer Wurzel, kein
    Protokoll, kein `%`, kein Secret, verschieden von der anderen Eingabe. `-protocol_whitelist file` steht
    vor **jedem** `-i`; Abbildung `-map 0:v:0 -map 1:a:0`.
  - **Ausgabe nur in den eigenen memfd** (Nutzerentscheidung: normales MP4 mit `faststart`): `ausgabe`
    entfällt als Parameter. `ffmpeg_strom` legt selbst `fd = os.memfd_create("panda-ffmpeg",
    MFD_CLOEXEC)` an und übergibt ihn mit `pass_fds=(fd,)` (sonst `close_fds`). Das Modul setzt fest
    `-movflags +faststart -f mp4 -y /dev/fd/<fd>`. Erlaubt ist als Ausgabe **genau** dieser Pfad des
    eigenen memfd; `_pruefe` lehnt jede andere Ausgabe ab, auch ein anderes `/dev/fd/<n>`. Der memfd ist
    seekbar, deshalb funktioniert `faststart`. Geprüft mit ffmpeg 5.1 auf diesem Host: Exit 0,
    Boxreihenfolge `ftyp`, `moov`, `free`, `mdat`. Nichts geht vor der Prüfung auf die Platte.
  - **Obergrenze:** `PANDA_VIDEO_MAX_MIB` (Standard 2048, sichtbar in `compose.yaml` unter `environment`).
    Für 90 min sind nach D20 etwa 150 MB zu erwarten. Der Wartekreis prüft `os.fstat(fd).st_size` alle
    0,5 s und zwingend nochmals nach erfolgreichem Exit 0. Wird die Grenze überschritten, wird ffmpeg
    beendet, und dieses Video bricht mit `video_zu_gross` ab; der Lauf geht weiter (E-8). Der memfd zählt als Arbeitsspeicher des Containers (§5).
  - `with ffmpeg_strom(a, …, timeout=…, max_bytes=…) as stuecke:` ist ein Context Manager. Er wartet mit
    `proc.wait(timeout=0,5)` in einer Schleife gegen eine feste Frist (`monotonic`). So greift der Timeout
    auch, wenn ffmpeg schweigt; es gibt kein blockierendes Lesen. stdout und stderr bleiben `DEVNULL`.
    Erst nach Exit 0 liefert `stuecke` den Inhalt ab Offset 0 in 64-KiB-Stücken. Bei Exit ≠ 0, Timeout
    oder Grenze wirft er. `__exit__` garantiert in **jedem** Fall (Ende, Timeout, Grenze, Secret-Treffer,
    Schreibfehler, `KeyboardInterrupt`): `kill()`, falls noch aktiv; `wait()`; `os.close(fd)`. Es bleiben
    kein Kindprozess, kein Zombie und kein offener memfd zurück. `os.memfd_create` gibt es nur in
    `netz/unterprozess.py` (Architekturtest).
  - Sonst gelten die festen Argumente: `libx264`, `-crf 27`, `-preset veryslow`, Audio `copy` oder
    `aac -b:a 128k`, feste Skalierung auf maximal 1280×720 ohne Upscale unter Erhalt des Seitenverhältnisses
    und mit geraden Maßen (D56). Die alte Datei-Ausgabe von A entfällt, weil sie am `StromPruefer` vorbeischreibt.
- **Audio kopieren** nur, wenn jede tatsächlich ausgegebene Tonspur nachweislich AAC ist:
  `mp4info` prüft jede Tonspur und jeden Sample-Description-Eintrag auf `mp4a` mit
  `esds`-ObjectType `0x40`. AAC+MP3, eine unbekannte Spur oder ein fehlender Nachweis führt zu
  AAC 128 kbit/s für die ausgegebenen Tonspuren. Ein einzelner AAC-Treffer genügt nicht. Bei getrennten
  YouTube-Eingaben wird auch die lokale Audioeingabe geprüft; Extraktor-Metadaten allein erzwingen
  keine Kopie. Ohne Tonspur bleibt `0:a?` optional. Die memfd-Ausgabe wird erneut auf AAC geprüft.
- **Quelle merken:** `DateiEintrag` bekommt `etag`, `groesse` und `last_modified` der **Quelle**, aber
  `sha256` der **kodierten** Datei und `kodiert: true`. Die Integritätsprüfung läuft an der kodierten
  Datei; eine geänderte Quellversion führt zu neuem Laden und Kodieren.
- **Ablauf:** Teildatei (Quelle, vollständig) → `with ffmpeg_strom(…) as s:` → `mp4info` prüft am memfd,
  dass eine `avc1`-Spur vorhanden ist und `moov` vor `mdat` steht → `ablage.schreibe_strom(ziel, s)`. So
  geht jedes Byte von ffmpeg erst durch den `StromPruefer` und dann in die Temp-Datei (A: Temp im
  Zielordner, `fsync`, `os.replace`, SHA-256 beim Schreiben). Danach werden Teildatei und
  `teile`-Eintrag gelöscht. Bei Fehler, Exit ≠ 0, Timeout oder Secret löscht die Ablage die Temp-Datei;
  die alte Datei bleibt, die vollständige Teildatei auch. Der nächste
  Lauf kodiert dann ohne neuen Download, wenn die Version gleich ist.
- **Klassifikationswechsel:** Ein gleicher Quellvalidator ersetzt keinen Kodiernachweis. Wird eine
  bereits lokal bestätigte rohe Datei später als Video klassifiziert (`Art.VIDEO` oder `video/*`),
  zählt sie erst nach erfolgreicher Kodierung als bestätigtes Video. Die SHA-/versionsgeprüfte lokale
  Datei wird ohne neue Netzbytes über den `StromPruefer` in die Kodierquelle kopiert; Kodierung bleibt
  wie sonst bis `kodiere_ausstehende` zurückgestellt. Ein vorhandener alter Teilnachweis wird vor dem
  Überschreiben ungültig gemacht. Bereits `kodiert: true` und unveränderte Dateien bleiben ohne
  erneuten Download oder Kodierung bestätigt.
- **Dauer und Timeout:** Gemessen auf diesem Host (16 Kerne) an der D20-Probe (1280×800, 25 fps): 30 s
  Quelle in 2,9 s mit allen Kernen, in 14,2 s mit 1 Thread. Ein Video von 89 min braucht also etwa
  9 min bzw. 42 min. Timeout = 600 s + 1,0 × Dauer. Die Dauer kommt aus `mvhd` (`mp4info`), ViMP
  `videoDuration` bzw. yt-dlp `duration`; ohne Dauer gilt 4 h. Bei Timeout beendet `ffmpeg_strom` den
  Prozess (`kill`, `wait`) und schließt den memfd, Fehler `ffmpeg_timeout`.
- **MP4-Abnahme:** In E technisch mit `ffprobe` (nur im Test) an einer längeren synthetischen Datei: 120 s
  `testsrc2` mit eingeblendetem Zeitstempel und einem Ton-Piep je 10 s. Geprüft werden: `moov` vor `mdat`
  (`faststart`); Dauer im Format vorhanden und ±0,5 s der Quelle; Keyframes ab 0 s und höchstens 10 s
  auseinander; Start und Dauer von Video- und Tonspur ±0,1 s gleich; `ffmpeg -ss 60` liefert ein Bild bei
  60 ± 1 s. In F nimmt der Nutzer ab, auf den eigenen Geräten und mit je einem Video jeder Quelle:
  Daueranzeige, Springen vor und zurück, Ton synchron.
- **Parallelität:** keine; weiterhin ein `ffmpeg` mit automatischer Threadwahl ohne Vollauslastungsgarantie.
  `Kontext` und `PolicyClient` sind nicht threadsicher. Alle Downloads liegen vor allen Kodierungen (E-5),
  denn ffmpeg braucht keine Sitzung. Erstlauf großer Kurs (24 ViMP à ~90 min, Notizen §1): ~3,6 h Kodierung auf 16 Kernen, dazu
  ~9 GB Download; Folgeläufe nur Geändertes. Platz: Quelle in `state/teile/` + Temp in `data/` + alte Datei.

## 3. Schritte (Test zuerst; je Schritt ein Conventional Commit im Worktree)

| # | Schritt (zuerst Test rot, dann Code) | Prüfung → erwartet |
|---|---|---|
| 1 | `yt-dlp==2026.10.26` in `pyproject.toml`, `uv lock`; Architekturtest: `yt_dlp` und `sys.addaudithook` nur in `netz/ytdlp.py`; Fehlercodes in `fehler.py` | `uv run python -c "import yt_dlp.version as v; print(v.__version__)"` → `2026.10.26`; `uv run pytest tests/test_architektur.py -q` → grün, ein `import yt_dlp` in `medien/sync.py` (Testkopie) wird gemeldet |
| 2 | `tests/hilfen/medien_routen.py` (D51): Range (206/416, `Content-Range`), ETag-Varianten, Abbruch mitten im Body, chunked ohne Länge; in `testserver.py` nur die generische Funktionsroute. Session-Fixture `clip` (3 s, 320×200, AAC; Varianten MP3, ohne Ton, getrennte H.264- und AAC-Spur) | `uv run pytest tests/hilfen tests/netz -q` → grün (A-Tests unverändert); Clip < 300 KB, nur in `tmp_path` |
| 3 | Ablage/State: Teildateien unter `state/teile/` mit Neuaufbau des Prüfers beim Anhängen, Rückruf vor `os.replace`, `DateiEintrag.kodiert`/`spuren`, `State.teile` | `uv run pytest tests/ablage -q` → grün; Secret roh, Hex, Prozent und HTML über die Grenze Teildatei/Anhang verteilt → `secret_in_ausgabe`, kein Ziel; ein Beobachter-Thread scannt `data/` und `state/` (auch `.tmp-*`, `.teil`) während des Schreibens → nie ein Treffer |
| 4 | `download.py` (T-16, T-17): Kopf zuerst, Version, Wiederaufnahme, Größe, Erhalt | `uv run pytest tests/medien/test_download.py -q` → grün; zweiter Lauf: je Datei genau 1 Request, 0 Body-Bytes geschrieben |
| 5 | `ordner.py`: Name, Unterordner aus `mod_folder`, Kollision, Prozentkodierung, `..`, Secret im Namen | `uv run pytest tests/medien/test_ordner.py -q` → grün |
| 6 | `mp4info.py`: AAC, MP3, ohne Ton, `moov` am Ende, kaputte Box | `uv run pytest tests/medien/test_mp4info.py -q` → grün; kaputt → „unbekannt“, keine Ausnahme |
| 7 | `unterprozess.py` (`audio_eingabe` mit denselben Prüfungen, Ausgabe nur `/dev/fd/<n>` des eigenen memfd, Obergrenze, Context Manager `ffmpeg_strom`) und `video.py` mit echtem `ffmpeg` (T-20, E5) | `uv run pytest tests/medien/test_video.py tests/netz/test_unterprozess.py -q` → grün; zweite Eingabe als URL, mit `%`, außerhalb der Wurzel oder nachträglich verändert → abgelehnt, auch direkt vor dem Start; andere Ausgabe (Datei, `pipe:1`, fremdes `/dev/fd/<n>`) → abgelehnt; Fake-ffmpeg schreibt ein Secret in den memfd → nie auf der Platte (Beobachter-Thread), `secret_in_ausgabe`; Schreibfehler (`OSError`) in `schreibe_strom`; schweigender Fake (schläft ohne Ausgabe) → `ffmpeg_timeout` zur Frist; Fake wächst über eine kleine Grenze (`max_bytes` = 100 KiB) → `video_zu_gross`, das nächste Video läuft; danach in allen Fällen kein Kindprozess (`os.kill(pid, 0)` → `ProcessLookupError`), kein `memfd:panda-ffmpeg` mehr unter `/proc/self/fd` und keine `.tmp-*`; MP4-Abnahme (120-s-Clip): `faststart`, Dauer, Keyframes, A/V-Sync, Sprung nach §2.6; Ausgabe `h264`/`aac` (ffprobe im Test), Bytes enthalten `crf=27.0`, `subme=10`, `me=umh`, `ref=16`; AAC-Spur bitgleich kopiert (MD5 über `-c copy -f md5`), MP3 → AAC |
| 8 | `vimp.py` gegen `fixtures/vimp/embed.html` (synthetisch, Struktur wie Eintrag 37 der geschwärzten Kopie `/workspace/panda/.local/agents/har-redacted/aswe_lecture1_video.har`) | `uv run pytest tests/medien/test_vimp.py -q` → grün; Reihenfolge V1, V2, V3; kein PANDA-Cookie an `videos.` |
| 9 | `netz/ytdlp.py`: `PolicyRH`, `PandaYoutubeDL`, feste Parameter, Netzpfad-Tabelle als Tests, Audit-Hook mit Registrierungsprobe (Unit, ohne YouTube-Mock) | `uv run pytest tests/netz/test_ytdlp.py -q` → grün; Director genau `{"Policy"}`; `find_spec` für `requests`, `urllib3`, `websockets`, `curl_cffi` → `None`; Abhängigkeiten aus `uv.lock` = erwartete Menge; `Popen` und `socket.connect` aus dem Aufruf → gesperrt, Δ0; Probe ohne Hook (gepatcht) → kein Aufruf, `sperre_fehlt` |
| 10 | `youtube.py` + synthetischer Replay-Mock (S5, T-08 nach §7) samt Varianten, Manifest-Routen und Versionsbindung | `uv run pytest tests/medien/test_youtube.py -q` → grün; vollständige, abspielbare MP4 (ffprobe), jede Aufzeichnung des Servers ∈ Y1–Y3 laut Log, Manifest-Routen 0 Treffer, 0 Audit-Ereignisse `subprocess.Popen` |
| 11 | `sync.py`: `verarbeite`, `kodiere_ausstehende`, Integritätsprüfung, `--dry-run`, Fehler je Datei (E2, E-8); `MedienLink`s im Test direkt gebaut (E-9) | `uv run pytest tests/medien/test_sync.py -q` → grün; `verarbeite` startet kein ffmpeg, alle Kodierungen erst in `kodiere_ausstehende`; `grep -rn "quellen.panda" tests/medien tests/netz/test_ytdlp.py` → leer |
| 12 | Secret-Kanäle E (T-05 Teil E): ViMP-`key`/`token`, Cookies, yt-dlp-Logger und -Warnungen, Fehlerpfade, ffmpeg-Ausgabe | `uv run pytest tests/medien/test_kanaele_e.py -q` → kein Treffer (roh, URL, Base64, Hex, HTML, JSON) in `logs/`, `state/`, `data/`, Namen, stdout, stderr |
| 13 | Dockerfile: `ffmpeg` (`ARG FFMPEG_VERSION`, `--no-install-recommends`) im Runtime-Image; README: Videos, Dauer, Platz | `docker compose build` → 0; `docker compose run --rm --entrypoint /usr/bin/which sync ffmpeg` → Pfad; `… which sync deno node bun qjs` → Exit 1, leer; `check_dockerfile_style.sh Dockerfile` → `ok` |
| 14 | Gesamtlauf | `uv run pytest -q` → grün, ohne Netz; Laufzeit der Medientests < 60 s |

## 4. Abbildung Spec und Policy → Tests

Δ0 wie in AP A §4: Transportzähler und Requestliste des Testservers sind nach dem Fall unverändert.

| Garantie / Regel | Testfall (E) | Erwartung |
|---|---|---|
| §5.2 Änderung (T-16) | zweiter Lauf gleicher `ETag`; neuer `ETag`; ohne `ETag` gleiche/andere Größe bzw. `Last-Modified`; ohne jede Angabe | 1 Request, kein Body / neu geladen / wie Größe+LM / immer geladen, ersetzt nur bei anderem SHA-256 |
| §5.2 Integrität, Garantie 4 | lokale Datei verändert, gelöscht; kodiertes Video verändert | wiederhergestellt, neuer SHA-256 im State, Log `integritaet_wiederhergestellt` |
| Notizen §3 Wiederaufnahme (T-17) | 206 passend; anderer `ETag`; `W/`-ETag; 200; `Content-Range` mit anderem Start bzw. Gesamt; 416; kein `ETag` | fortgesetzt / neu / neu / ganz genommen / neu / neu / keine Wiederaufnahme; nie zwei Versionen in einer Datei |
| §5.2 „erst sichtbar, wenn vollständig“ | Abbruch nach 60 %; Länge < `gesamt`; Timeout | Ziel fehlt bzw. alte Datei bytegleich; nur `.teil` in `state/teile/`; keine `.tmp-*` in `data/` |
| Erhalt bei Teilfehlern (E-8) | Kurs mit 3 Dateien, eine liefert 500 | 2 neu, alte dritte bleibt; `vollstaendig=False`, Exit 1 |
| P7, Kursbindung, §1.12 | Link ohne Herkunft; Herkunft aus Kurs mit Rolle `lehrend`; `assignfeedback_editpdf` | abgelehnt, Δ0 (Policy aus A, hier mit dem Lader) |
| P7 Ordner | `mod_folder/content/3/a/b/x.pdf`, zwei gleiche Namen, `%2e%2e` | `<ordner>/a/b/x.pdf`, `~<8 Hex>`, abgelehnt |
| H1 Vorstufe | 303 auf `/login/index.php`; 200 `text/html` statt PDF | nicht gefolgt, unvollständig, Datei unverändert |
| V1–V3, D26, D44 | Embed aus P5; V2/V3 aus V1; V3 ohne V1-Herkunft; Embed ohne `sources`; fremder Host in `src` | V1→V2→V3 / Δ0 / `vimp_struktur` / Δ0 |
| §1.8 Cookies | `Set-Cookie` von `videos.` und `panda.` | ViMP-Cookie nur an `videos.`, PANDA-Cookie nie dort; an Y-Hosts nie ein Cookie |
| S5, Y1–Y3 (T-08 nach §7) | synthetischer Replay-Mock: Watch-Seite, Player-API, zwei `videoplayback`-Spuren | vollständige MP4; jeder Request im Log mit `Y1`/`Y2`/`Y3`; kein abgelehnter Request |
| S5 Cookie-Variante | Mock setzt `Set-Cookie` und antwortet 403 ohne Cookie; Extraktor setzt `SOCS`/`PREF`; Handler-Request mit `Cookie`- bzw. `Authorization`-Header | kein Request mit `Cookie` erreicht den Server; Header-Fall abgelehnt (Δ0); Bereich unvollständig, keine Datei |
| S5 Manifeste | Player-Antwort mit `hlsManifestUrl`/`dashManifestUrl`, sonst nur Manifest-Formate; Live-Stream | Manifeste nie abgerufen (`skip`); ohne `https`-Format bzw. live: `youtube_kein_format`, keine Datei |
| Y3 Versionsbindung | starker `ETag` wechselt nach dem ersten Stück; Folgestück mit anderem Bereich bzw. anderem `gesamt`; `gesamt` ≠ `filesize`; **anderer Inhalt bei gleicher Größe und gleichem `Last-Modified`** ohne `ETag` (auch mit `Date` ≥ `Last-Modified` + 1 s) bzw. mit `W/`-ETag; erstes Stück ohne `Content-Range`; zweiter Lauf: Video +1 KiB, Audio −1 KiB | verworfen (`youtube_version`), keine Datei / verworfen / verworfen / Fallback mit einer Antwort: Die Datei entspricht genau einer Version, nie einer Mischung / Fallback, Länge falsch → Abbruch / Größenänderung erkannt, neu geladen |
| S5 Fremdhost-Varianten | Format-URL auf `evilgooglevideo.com`, `rr1.googlevideo.com.evil.example`, `i.ytimg.com`; 302 der Watch-Seite auf `consent.youtube.com` bzw. `www.google.com/sorry`; `/youtubei/v1/log_event`, `/embed/…` | alle Δ0, `youtube_extraktion` bzw. `youtube_kein_format`, keine Datei |
| Y3 Aufrufbindung | `info["id"]` ≠ Aufruf-Video; Medien-URL nach `beende_ytdlp`; Link aus Kurs ohne Rolle studierend | nichts gemerkt bzw. Δ0 bzw. `starte_ytdlp` abgelehnt |
| §1.9, Garantie 2 | yt-dlp-Pfad ruft `Popen(["deno", …])`, `socket.create_connection`; `js_runtimes` im Parametersatz | gesperrt (`unterprozess_gesperrt`), Δ0; Parameter sind fest `{}` |
| D32, N-57 | Parametersatz | `cookiefile`, `cookiesfrombrowser`, `username`, `password` leer; `mark_watched=False` |
| D12/D20, E5 (T-20) | AAC-Clip, MP3-Clip, ohne Ton, getrennte Spuren | H.264 mit `crf=27.0`, `veryslow`-Merkmale; AAC kopiert bzw. AAC 128k |
| §5.2 Video-Version | Quelle unverändert; neuer `ETag`; kodierte Datei lokal verändert | kein Download, keine Kodierung / neu / neu kodiert |
| ffmpeg Erhalt | Fake-ffmpeg mit Exit 1 nach Teilausgabe; Timeout (Dauer 1 s, Fake schläft) | Temp gelöscht, alte Datei bleibt, Teildatei bleibt, `ffmpeg_fehler` bzw. `ffmpeg_timeout` |
| Garantie 3 beim Schreiben | Secret in der Quelle bzw. in der ffmpeg-Ausgabe (memfd); Resume mit Hex-Secret über die Grenze | Beobachter-Thread sieht nie einen Treffer auf der Platte; Ziel fehlt, `secret_in_ausgabe`; memfd geschlossen |
| Obergrenze memfd | Ausgabe größer als `PANDA_VIDEO_MAX_MIB` | `video_zu_gross` für dieses Video, Prozess beendet, memfd zu, alte Datei bleibt, Lauf geht weiter (Exit 1) |
| Garantie 3, S3 (T-05 Teil E) | synthetische ViMP-`key`/`token`, Cookie-Werte, yt-dlp-Warnung mit URL, Ausnahme mit URL | in keinem Kanal; State-Schlüssel `vimp/m<cmid>` |
| §5.1 `--dry-run` | Lauf mit neuen und geänderten Dateien | Requests nach Policy, aber nichts in `data/` und `state/`; geplante Operationen gemeldet |

## 5. Was schiefgehen kann

| Risiko | Gegenmaßnahme |
|---|---|
| Ohne JS-Runtime fehlen live Formate oder YouTube sperrt `visionos` (E-3) | Fehler je Video, Rest läuft; Live-Check F. Ausweg nur nach Nutzerentscheidung F9: `deno` ohne `--allow-net` (yt-dlp setzt `--no-remote`, `--cached-only`, `--no-npm`, `deno.py` Z. 37 ff.); das ändert Policy §1.9 und die Netzpfad-Tabelle, reviewpflichtig |
| Live leitet YouTube auf `consent.youtube.com` um, weil kein `SOCS`-Cookie gesendet wird | Policy lehnt ab (gewollt); Video fehlt, Fehler im Log; O12 klärt im Live-Check |
| `googlevideo` leitet auf einen anderen `*.googlevideo.com`-Host um | Ziel hat keine Herkunft → abgelehnt. Belegt der Live-Check das, kommt ein Herkunftseintrag aus der Y3-Antwort hinzu (Änderung an `regeln.py`, reviewpflichtig) |
| Synthetischer Mock weicht vom echten Verkehr ab (E-2) | Felder aus dem Parser der gepinnten Version; der Live-Check im Log zeigt jede Ablehnung mit Regel-ID; ein yt-dlp-Update braucht einen neuen Nachweis |
| Lange Kodierung sprengt das Lauffenster; wenige Kerne | Timeout aus der Dauer; Kodierung ohne neuen Download im nächsten Lauf; Dauer im Log; G entscheidet über den Zeitplan |
| Platte voll durch Teildateien und Temp | Teildatei nach Erfolg löschen; verwaiste Teildateien räumt G auf (nur `state/teile/`) |
| `StromPruefer` bremst große Videos | Durchsatz im Test messen (Ziel ≥ 50 MB/s); sonst Prüfung in größeren Chunks, nicht abschalten |
| Audit-Hook wird umgangen (`ctypes`, native Erweiterung) oder ist nicht registriert | Er ist nur Zusatzschutz. Die Garantie stützt sich auf die Netzpfad-Tabelle (§2.5) und den Lock-Test; die Registrierungsprobe sperrt yt-dlp im Lauf. Rest-Risiko native Umgehung: Option für G, yt-dlp in einem Prozess bzw. Dienst ohne Netz (`network_mode: none`), Requests über eine Pipe an den `PolicyClient` |
| memfd belegt Arbeitsspeicher (bis zur Obergrenze, typisch ~150 MB) | höchstens ein ffmpeg zugleich (E-5); Obergrenze konfigurierbar; der Container braucht RAM ≥ Grenze plus Reserve; ein `mem_limit` in `compose.yaml` legt G fest |
| MP4 spielt auf einem Gerät schlecht | technische Abnahme in E (§2.6, Schritt 7); Nutzer-Abnahme in F auf den eigenen Geräten |
| googlevideo liefert keinen starken `ETag` | Fallback mit einer Antwort je Spur (langsamer bei Drosselung, aber nie gemischte Versionen); Dauer im Log; der Live-Check F zeigt, welcher Weg gilt |
| ViMP ändert Embed-Struktur oder Token | `vimp_struktur`, Bereich unvollständig, alte Datei bleibt (Notizen §6) |
| `Content-Encoding` verfälscht Offsets bei Range | `Accept-Encoding: identity`; andere Kodierung → Fehler, keine Wiederaufnahme |

## 6. Definition of Done

- `uv run pytest -q` grün, ohne Netz und ohne B-Code (D52, E-9). Jede Zeile aus §4 hat einen Test, jeder Abgelehnt-Fall auch durch den
  produktiven `PolicyClient` mit Δ0.
- S5 offline erfüllt: vollständiger Download gegen den synthetischen Replay-Mock, alle Requests in Y1–Y3,
  Cookie-, Fremdhost- und Manifest-Varianten abgelehnt; der Director enthält nur `PolicyRH`; 0 Unterprozesse aus `yt-dlp`.
- E5: H.264 mit CRF 27 und `veryslow`, AAC kopiert bzw. neu kodiert; MP4-Abnahme in E bestanden
  (`faststart`, Dauer, Keyframes, A/V-Sync, Sprung); nach jedem Abbruch kein Kindprozess und kein offener
  memfd; Timeout bei schweigendem Prozess; Obergrenze greift je Video; E2 (Downloadteil): zweiter Lauf lädt
  nichts Unverändertes, lokale Abweichungen werden wiederhergestellt.
- Image: `docker compose build` fehlerfrei, `ffmpeg` vorhanden, keine JS-Runtime; `check_dockerfile_style.sh`
  → `ok`. Commits nach Conventional Commits durch `.githooks/pre-commit`, ohne `--no-verify`.
- In `notes-from-spec.md` ist §3 auf diesen Plan verwiesen. Der Orchestrator trägt O12 (Prüfweg: Log im
  Live-Lauf) und, falls nötig, F9 (JS-Runtime) ein. `.local/agents/plan.md` ist aktualisiert.

## 7. Vorgeschlagene Spec-Änderung (S5, O12)

**Status: übernommen in spec.md am 2026-10-27 (D55).** Die Zeile T-08 ist in `notes-from-spec.md` übernommen.
Ersetzt wurde fragmentiertes MP4 durch normales MP4 mit `faststart` über einen memfd (Nutzer, 2026-10-27).
D55 in `decisions.md` muss der Orchestrator noch angleichen. Vorschlag für den zweiten Satz: „Videos
werden als MP4 mit `faststart` geschrieben. `ffmpeg` schreibt dabei in einen memfd (Obergrenze
`PANDA_VIDEO_MAX_MIB`, Standard 2048), dessen Inhalt vor dem Schreiben auf die Platte geprüft wird.“

Zweck: S5 wird in E offline nachgewiesen; den echten Verkehr der festen Version prüft der Live-Check in F.
Dazu kommen der Container (normales MP4 mit `faststart`, Ausgabe über einen memfd durch den
`StromPruefer`, §2.6) und seine Abnahme.
Bisher verlangt O12 eine Aufzeichnung für den Replay-Mock, die ein Agent nicht erstellen darf. Der
Vorschlag ist klein und ändert keine Policy-Regel. Review und Eintrag macht der Orchestrator.

`docs/spec.md` §8, Zeile S5, alt:
> | S5 | YouTube unter Policy | Replay-Mock der festen `yt-dlp`-Version: vollständiger Download, alle Requests in Y1–Y3; Cookie- und Fremdhost-Varianten abgelehnt |

neu:
> | S5 | YouTube unter Policy | synthetischer Replay-Mock der festen `yt-dlp`-Version: vollständiger Download, alle Requests in Y1–Y3; Cookie-, Fremdhost- und Manifest-Varianten abgelehnt; echter Verkehr nach O12 |

`docs/spec.md` §9, Zeile O12, alt:
> | O12 | Welche Requests macht die feste `yt-dlp`-Version? | nur Y1–Y3, sonst Ablehnung | Aufzeichnung für den Replay-Mock (S5) |

neu:
> | O12 | Welche Requests macht die feste `yt-dlp`-Version gegen das echte YouTube? | nur Y1–Y3, sonst Ablehnung; S5 offline gegen einen synthetischen Replay-Mock | Live-Check (`scripts/live_check.sh`): Das Log zeigt jeden gesendeten und abgelehnten Request mit Regel-ID; erfüllt, wenn ein Video vollständig geladen ist und kein Request abgelehnt wurde. Ein `yt-dlp`-Update wiederholt den Check |

`docs/spec.md` §5.2, alt:
> - Videos werden als H.264 gespeichert, CRF 27, Preset `veryslow`, Audio AAC (D12, D20).

neu:
> - Videos werden als H.264 gespeichert, CRF 27, Preset `veryslow`, Audio AAC (D12, D20), im Container
>   MP4 mit `faststart`. `ffmpeg` schreibt in eine Datei im Arbeitsspeicher (Obergrenze konfigurierbar,
>   Standard 2 GiB); ihr Inhalt wird vor dem Schreiben auf die Platte geprüft (§7.1).

`docs/spec.md` §8, Zeile E5, alt:
> | E5 | Aufbewahrung, Videos | Entscheidung nach §5.4, auch bei verschwundenem Kurs mit `behalten_bis`; H.264, CRF 27, `veryslow` |

neu:
> | E5 | Aufbewahrung, Videos | Entscheidung nach §5.4, auch bei verschwundenem Kurs mit `behalten_bis`; H.264, CRF 27, `veryslow`; MP4 mit `faststart`, Dauer, Keyframes und synchronem Ton (`ffprobe` an einer synthetischen Datei von 120 s) |

`docs/spec.md` §8, Absatz **Live**, alt:
> Endpunkte): Ein Lauf legt alle Kurse an, ein Kurs wird mit je einem Video jeder Quelle gegen die
> Oberfläche geprüft;

neu:
> Endpunkte): Ein Lauf legt alle Kurse an, ein Kurs wird mit je einem Video jeder Quelle gegen die
> Oberfläche geprüft; diese Videos spielen auf den eigenen Geräten mit Daueranzeige, Springen vor und
> zurück und synchronem Ton;

`docs/plans/notes-from-spec.md` §5, Zeile T-08, alt:
> | T-08 | YouTube | Replay-Mock aus einer Aufzeichnung der festen `yt-dlp`-Version für ein kurzes öffentliches Video; dazu Varianten mit Cookie-Forderung und Umleitung auf Fremdhost | vollständiger Download eines abspielbaren Videos; alle Requests unter Y1–Y3; Varianten abgelehnt |

neu:
> | T-08 | YouTube | synthetischer Replay-Mock der festen `yt-dlp`-Version (Watch-Seite, Player-API, `videoplayback`-Spuren aus einem synthetischen Clip); dazu Varianten mit Cookie-Forderung, Umleitung auf Fremdhost, Manifesten und wechselndem Validator; echter Verkehr nach O12 im Live-Check | vollständiger Download eines abspielbaren Videos; alle Requests unter Y1–Y3; Varianten abgelehnt bzw. ohne gemischte Versionen |

### Von B beauftragte Bestandsschutzkorrektur APB-R5 (2026-10-28)

Das unabhängige B-Erstreview reproduzierte erneuten Download und Kodierung, wenn B erst
nach dem ersten Medienbatch den zweiten Kurs umbenannte. E aktualisiert deshalb vor weiteren
Batches den persistierten Bestand und seine Pfadindizes, ohne Video-/Kopierqueue zu ersetzen.
Nach Encoderfehler bleiben vorhandene Teile und YouTube-Spuren über den privaten eindeutigen
Lookup aus gespeichertem Zielpfad und Quellidentität erreichbar; deren opake Schlüssel bleiben
stabil. Format-, Validator-, Hash-, Pfad- und Secretguards bleiben erforderlich, fremde Quellen,
andere Ziele und mehrdeutige Treffer werden nicht übernommen.

Der Orchestrator hat den Scope ausdrücklich auf `medien/sync.py`, den privaten Teil-Lookup
in `medien/download.py` und zugehörige Regressionen begrenzt. Öffentliche APIs, Stateformat
und A bleiben unverändert. Produktive Drei-Lauf-Proben in
`tests/quellen/panda/test_review_regressionen.py` prüfen beide Kurse, Queue und Teil-Cleanup,
Bytes/mtime sowie getrennte Request-/Body-/Kodierzähler auch nach Encoderfehler; die gezielten
Ressourcen-/Validator-/Guard-Gegenfälle stehen in `tests/medien/test_download.py`.

Die ergänzende B-Re-Reviewkorrektur APB-R6 sperrt im selben privaten Lookup den
Standardschlüssel, wenn dieser nach einer Bewegung einem anderen Ziel gehört.
Der alte Zielpfad kann so weder dessen Teil übernehmen noch löschen (Δ0); am
verschobenen Ziel bleibt der Teil fortsetzbar. Ein Quellenwechsel am gleichen Ziel
bleibt erlaubt. Die produktive Loopbackregression steht in
`test_teilfallback_bewahrt_verschobenen_fremden_bestand`; API und Stateformat bleiben gleich.
