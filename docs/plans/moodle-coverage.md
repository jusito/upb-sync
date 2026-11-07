# Plan moodle-coverage: Moodle-Elemente nicht übersehen

Status: Entwurf 2026-11-06, Freigabe nach D71 · Spec-Phase: [moodle-coverage-spec](moodle-coverage-spec.md) · Grundlage:
[decisions.md](../decisions.md) D230–D233 (Nutzer 2026-11-07), D234–D245 (provisorisch — Annahme des Root);
[spec.md](../spec.md) §3.3, §4, §5.1, §5.2, §7.1, §7.3, §8 E20, §9 O23–O25; [request-policy.md](../request-policy.md)
§2.1 P4, P5, P7, „Nicht erlaubt“, §2.2 V1, §2.6 Y1, §3.1; Recherche `.local/agents/research/moodle-coverage.md`
(Moodle `MOODLE_405_STABLE` c0690bbc765) · Basis des Plans: `main` 58971c6 (nach user-decisions und dem Nachtrag operator-config; Code seit 7688da5 unverändert). Umsetzung erst nach
operator-config (Stand `main` 58971c6 mit Nachtrag D210–D217: Nummerierung mit Buchstabenpräfix, Abflachen nur für
`resource`); download-passes folgt danach (§12).

## 1. Ziel und Abgrenzung

Nutzer (2026-11-06): „Falls nicht schon geschehen schaue dir bitte an was Moodle dabei grundsätzlich unterstützt,
damit wir Elemente nicht "übersehen" nur weil meine Kurse das nich als Beispiel hat.“ Ziel: Moodle-Elemente, die in
den Beispielkursen fehlen, sollen weder still verschwinden noch den ganzen Kurs scheitern lassen.

Im Umfang:

1. Robustheitsregel: Ein unbekanntes Element überspringt nur sich selbst (D234, §3).
2. P1 der Recherche: eingeschränkte Aktivitäten (D235), Aktivitäten ohne eigene Seite (D236), Kursformate und
   Abschnittsseiten (D240), Datei und Link eingebettet oder im Frame (D241), ViMP in Texten (D237), weitere
   `pluginfile`-Komponenten (D238), Audio (D239).
3. P2: H5P-Platzhalter (D242), Bücher über die Druckansicht (D243), Hinweis für nicht gespiegelte Aktivitäten
   (D244) mit Foren anderer Art (D230) und Wiki (D233).
4. Nutzerentscheidungen D231 (YouTube-Varianten) und D232 (Uni-Links; Ausformung A: Beschriftung und bloßer Host, bis Frage 13).
5. Optional als letzter Schritt: lokale Links auf geladene Medien (D245).

Nicht im Umfang (bleibt wie bisher, für spätere Pakete in der Recherche §3–§6): Spiegeln allgemeiner Foren, Glossar,
Datenbank, IMS-Pakete; Vimeo-Downloads; Verfügbarkeitstexte eingeschränkter Abschnitte; Block „Text“
(`block_html`); Kursbeschreibung aus der Kursliste; Beschreibung auf der Aktivitätsseite von `page`, `folder`, `url`;
„Arbeitsanweisungen“ von Aufgaben; Iframe-Beschriftung „Video“ für andere Iframes; `<object>`/`<embed>`; MathJax;
YouTube `/live/`; kanonische Links auf `course/section.php`; Löschen verschwundener Elemente (AP G).

Neue Regel-IDs: keine. P4 und P5 erhalten je eine zweite Zeile mit eigener Bedingung (wie P1 und P7 heute);
`test_docs_reconciliation_ids` bleibt bei 32 IDs. Neue Fehlercodes: keine (spec §7.3, Nachtrag 2026-11-06).

## 2. Befunde (Code `main` 7688da5, bis 58971c6 unverändert)

| # | Befund | Stelle |
|---|---|---|
| B1 | Jede `PandaError` aus `read_activity`, `read_forum` oder `media_links` (in `write_course`) verlässt `_course`; der Kurs wird nicht geschrieben, alle drei Bereiche sind unvollständig | `sources/panda/__init__.py` Z. 113–123, 202–227 |
| B2 | Vorbild für den Übersprung: unbekanntes Review → nur dieser Test, Kurs geschrieben, aber unvollständig (F3) | `__init__.py` Z. 214–221, 243 |
| B3 | Kursseite nur `page-course-view-topics|section|weeks`; sonst `page_unrecognized` | `sources/panda/pages.py` Z. 20–24 |
| B4 | `check_course_page` verlangt Gleichheit der `#module-<id>` mit den sichtbaren cmids | `structure.py` Z. 114–117; sichtbar nur mit `uservisible` Z. 95 |
| B5 | Typauswahl: alles außer `resource, folder, page, url, vimp, assign` → `ActivityPage(None)` ohne Log; jede Umleitung außer bei `resource`/`url` → `page_unrecognized` | `activities.py` Z. 93–116 |
| B6 | ViMP-Iframe außerhalb von P5 → `page_unrecognized`; Quell-ID `vimp/m<cmid>` | `activities.py` Z. 59–70; `media/sync.py` Z. 72, 250 |
| B7 | `source`/`video`/`mediafallbacklink` → immer `Kind.VIDEO`; `audio[src]` nicht erkannt | `activities.py` Z. 43, 58 |
| B8 | Nicht-News-Forum: P6 Seite 0, dann `()` ohne Spur | `announcements.py` Z. 52–54 |
| B9 | Uni-Hosts außer kanonischem PANDA → „[Link entfernt]“; Iframe ohne `alt` und mit entferntem Link verschwindet | `output/links.py` Z. 70–73; `output/markdown.py` Z. 38–47 |
| B10 | YouTube nur `watch`, `/embed/`, `youtu.be` auf `HOSTS_YOUTUBE` | `net/context.py` Z. 82–100 |
| B11 | P7-Komponenten feste Liste; V1 nur Herkunft P5 | `net/rules.py` Z. 339–342, 388–393, 413–417 |
| B12 | `keep_description` hält die Beschreibung, wenn die Seite nicht gelesen wurde (A1); Vorlage für D234 | `writing.py` Z. 435, 683–686 |
| B13 | Löschen verschwundener Elemente ist nicht umgesetzt (AP G); ein übersprungenes Element verliert also nur Aktualität, keine Dateien | Plan readability §1 (B10) |

## 3. Robustheitsregel (D234)

### 3.1 Elementgrenzen

`_course` (`sources/panda/__init__.py`) erhält eine kleine Sammelstelle `Skips` (je Kurs): `skip(element, cause, cmid)`
schreibt die Logzeile nach §3.2 und merkt die erste Ursache. Gefangen wird an genau diesen Grenzen, jeweils nur
`_ELEMENT_ERRORS` = (`PandaError` außer den Ausnahmen in §3.4, `PolicyRejected`, `NetError`, `ResponseTooLarge`):

| Grenze | Klasse (`comparison`) | Folge |
|---|---|---|
| `read_activity` je Aktivität (auch Buch) | `activity_page` bzw. `book` | `pages[a.id]` fehlt mit Merker `skipped`; Beschreibung bleibt (`keep_description`), Status aus dem Manifest |
| Abschnittsseite (§4.3) | `section_page` | Kursseitenteile dieses Abschnitts fehlen; Kurs-`instructions.md` wird nicht neu geschrieben |
| Kursseitenteil eines sichtbaren cm ohne `#module-<id>` (§4.3 Schritt 4) | `course_page_text` | wie Zeile davor |
| `date_lines` je Aktivität | `activity_dates` | Datumszeilen dieser Aktivität fehlen; `CourseEventsRaw.complete=False` (kein Löschen von Kursterminen) |
| je Medienknoten in `media_links` (`a`, `img`, `source`, `video`, `audio`, `iframe` in Kurs-, Abschnitts-, Aktivitätsseite, Ankündigung) | `embedded_media` | nur dieser Knoten liefert keinen Link; alle anderen Knoten desselben Textes und der Text selbst bleiben (Befund MC-R3) |
| `read_forum` (Nachrichtenforum) | `announcements` | `panda:announcements:<id>` unvollständig; Ankündigungen unverändert (§3.3) |

Downloads und Reviews behalten ihre eigene Behandlung (`media.process` je Link, `review_unknown` je Test).

### 3.2 Log

Je übersprungenes Element: `level=warning`, `source=panda`, `step=element_skipped`, `error=<Ursache>` (Code aus dem
Katalog, z. B. `page_unrecognized`, `vimp_structure`, `policy_*`, `net_timeout`), `ids=[Kurs, cmid]` (ohne cmid nur
Kurs), `comparison=<Klasse>` aus der Tabelle in §3.1. Die Menge der Klassen ist eine Konstante neben dem Code und steht in
spec §7.3 (Nachtrag 2026-11-06).

### 3.3 Ausgabe bei Übersprung

- **Aktivität:** Ordner, Manifest-Eintrag (Name, Pfad, Art) und Termine werden aktualisiert; die
  `instructions.md` bekommt `keep_description=True` (B12). Dateien, Videos und `my-submission/` bleiben unverändert;
  `drop_not_own_files` erhält die Aktivität nicht in `read` (nur vollständig gelesene Aufgabenseiten).
- **Kurs-`instructions.md`:** Ist ein Teil der Kurs- oder Abschnittsseite übersprungen, schreibt der Lauf sie nicht
  neu (alte Fassung bleibt) und entfernt sie nicht.
- **Ankündigungen:** `read_forum` liefert bei Übersprung `None` statt eines Tupels. `write_course` behandelt `None` als
  „unbekannt“: kein `announcement_stems`, kein `_place_announcements`, keine Manifest-Änderung unter `announcements`,
  keine Ankündigungsdatei geschrieben oder entfernt. `()` heißt weiterhin „keine Ankündigungen“.
- **Abflachen (operator-config, D217, nur `resource`):** Eine übersprungene Aktivität behält in diesem Lauf ihre Form
  (Ordner oder flache Datei); die Entscheidung trifft nur ein vollständiger Lauf der Aktivität (§12).

### 3.4 Ausnahmen (ganzer Kurs, wie heute)

`structure_of` (`structure_deviation`), Kursseite nicht erkannt bzw. Umleitung außer Einzelaktivität
(`page_unrecognized`), fremdes `#module-<id>` auf Kurs- oder Abschnittsseite (`structure_deviation`), Secrets
(`SecretTooShort` beim Merken eines ViMP-Schlüssels oder -Tokens bleibt `page_unrecognized` auf Kursebene;
`SecretInOutput`), `PathInvalid` der Kurspfade, `session_lost` und jede Laufabbruch-Ursache aus `Session.abort`. Die
Grenzen in §3.1 fangen diese Fälle nicht: `media_links` wirft für `SecretTooShort` eine eigene Ausnahme
`SecretUnmemorable(PandaError)`, die an keiner Elementgrenze gefangen wird, auch nicht an der Knotengrenze in
`media_links`: `media_links` fängt je Knoten nur `_ELEMENT_ERRORS`, merkt die übersprungenen Knoten (Ursache) und gibt sie
mit den Links zurück; der Aufrufer loggt sie nach §3.2.

### 3.5 Bereich und Exit-Code

Nach dem Schreiben: `panda:course:<id>` ist unvollständig mit der ersten Ursache aus `Skips`, sonst wie heute
(Download-Ergebnis, `review_error`). Ein Übersprung nur in `read_forum` setzt allein `panda:announcements:<id>`.
Absichtlich nicht gespiegelte Inhalte (§5.3) erzeugen keinen Eintrag in `Skips`.

## 4. Kursseite, Formate, eingeschränkte Aktivitäten

### 4.1 Erkennen (D240)

- `pages.read(..., 'course')`: erlaubt ist `body#page-course-view-<f>` mit `<f>` `[a-z][a-z0-9_]{0,39}`, aber nicht
  `section-…` (Abschnittsseite); dazu `#region-main` und Klasse `course-<id>`. Neuer Typ `'section'`:
  `body#page-course-view-section-<f>` mit demselben `<f>` wie die Kursseite des Laufs, Klasse `course-<id>`.
- `Session.page` meldet eine 3xx-Antwort von P4 an den Aufrufer zurück (statt `page_unrecognized`), ohne dem Ziel zu
  folgen; `check_redirect` (Login → `session_lost`) läuft wie bisher zuerst.

### 4.2 Struktur und eingeschränkte Aktivitäten (D235, D236)

- `structure_of` liefert zusätzlich `all_cmids` (alle `cmlist`-Einträge sichtbarer Abschnitte, auch
  `uservisible: false`), `restricted` (Tupel aus cmid, Name, Abschnitt, Position für `uservisible: false` in sichtbaren
  Abschnitten), je `Activity` das Feld `has_url` (`url` vorhanden und Zeichenkette) und je `Topic` die Abschnitts-ID
  (schon `id`). `url`-Werte selbst werden nicht gespeichert.
- `check_course_page(structure, *soups)`: Jedes `#module-<id>` aller übergebenen Seiten ∈ `all_cmids`, sonst
  `structure_deviation`. Rückgabe: die sichtbaren cmids ohne Element auf der Kursseite.
- Eingeschränkte cm: In `write_course` hängt der Lauf je Abschnitt nach den Texten die Zeilen
  `- <Name> (gesperrt): <Text>` bzw. `- <Name> (gesperrt)` an; `<Text>` = Text von
  `#module-<id> [data-region="availabilityinfo"]` (`cm/availability.mustache` Z. 39) durch `markdown()` (also §7.1).
  Kein `media_links` für eingeschränkte cms, kein Ordner, kein Manifest-Eintrag.

### 4.3 Abschnittsseiten (D240)

1. Fehlende = sichtbare cms ohne `#module-<id>` auf der Kursseite (Rückgabe aus §4.2).
2. Je Abschnitt (über `Activity.topic`) mit fehlenden cms genau ein GET `course/section.php?id=<topic.id>` (zweite
   Zeile P4), in Abschnittsreihenfolge.
3. Die Seite muss §4.1 Typ `'section'` erfüllen; `check_course_page` prüft auch sie (fremdes cm → Kurs scheitert).
   Abschnittstext (`.summarytext, .summary` im Element des Abschnitts), Labels, Aktivitätstexte und Datumszeilen der cms
   dieses Abschnitts nimmt `write_course` bzw. `_course` dann von dieser Seite (eine Zuordnung cmid → Seite).
4. Bleibt ein sichtbares cm ohne Element (Seite übersprungen oder Fremdformat), fehlen nur seine Kursseitenteile
   (`course_page_text`, §3.1). Die Aktivität selbst wird weiter über P5 gelesen.

### 4.4 Einzelaktivität (D240)

P4 antwortet mit 3xx, Ziel nach `urljoin` genau `https://panda.uni-paderborn.de/mod/<m>/view.php?id=<cmid>` (Query nur
`id`), `<cmid>` sichtbar in `get_state` mit `module == <m>`: Der Kurs läuft ohne Kursseite weiter (`page = None`):
keine Kursseitentexte, kein Abschnittstext, keine Datumszeilen aus der Kursseite, keine Prüfung des Bearbeiten-Schalters;
der Rollennachweis P13 lag schon vor. Kurs-`instructions.md` enthält nur Kopf und Link (und wird nach D86 nicht
geschrieben). Jedes andere Ziel → Kurs scheitert (`page_unrecognized`).

## 5. Aktivitäten

### 5.1 Datei und Link mit `redirect=1` (D241)

`read_activity` sendet für `resource` und `url` immer `…/view.php?id=<cmid>&redirect=1`. Erwartet wird 3xx; der
vorhandene Umleitungszweig bleibt (Datei bzw. `DestinationReadOnly`). Eine 200-Antwort (z. B. Datei fehlt,
`resource_print_filenotfound`) → `page_unrecognized` → nur diese Aktivität übersprungen (§3).

### 5.2 Ohne eigene Seite (D236)

`_course`: Aktivitäten mit `has_url == False` erhalten kein `read_activity`. Ihr Inhalt kommt wie bei Labels aus
`.activity-altcontent` (schon heute in `write_course` für die Links in den Aktivitätsordner). Für die
Beschreibung entfernt `views.clean_description` zusätzlich `.foldertree` und `.navitem` (Formular-Knöpfe des Ordners).

### 5.3 Nicht gespiegelte Aktivitäten, Foren, Wiki (D230, D233, D244)

- Konstante `MIRRORED = {resource, folder, page, url, vimp, assign, quiz, book, label, subsection, forum}`; `forum`
  zählt nur als Nachrichtenforum. Für jede andere Aktivität: kein Request, `ActivityPage(None, unsupported=True)`,
  Log `info` `activity_unsupported` mit `comparison` aus `KNOWN_MODULES` (Moodle-4.5-Module: `assign, bigbluebuttonbn,
  book, chat, choice, data, feedback, folder, forum, glossary, h5pactivity, imscp, label, lesson, lti, page, quiz,
  resource, scorm, subsection, survey, url, wiki, workshop`; PANDA: `vimp, zoom, grouptool`), sonst `other`.
- `read_forum` gibt ein Ergebnis mit `news: bool` zurück; bei `news == False` wird das Forum wie oben behandelt
  (Hinweistext „Forum: nicht gespiegelt (nur in PANDA).“). `quiz` und `workshop` behalten ihre bisherigen Logzeilen
  (D42, D44); `workshop` erhält zusätzlich den Hinweis.
- `views.activity_instructions(..., note=None)`: Abschnitt `## Hinweis\n\n<note>` vor der Beschreibung. Texte:
  `Forum: nicht gespiegelt (nur in PANDA).`, `Wiki: nicht gespiegelt (nur in PANDA).`, sonst
  `<MODULES.get(m, m)>: nicht gespiegelt (nur in PANDA).`; `MODULES` erhält deutsche Namen für die Liste oben (z. B.
  `wiki` „Wiki“, `h5pactivity` „H5P“, `book` „Buch“, `glossary` „Glossar“, `lesson` „Lektion“, `lti` „Externes Tool“).

### 5.4 Buch (D243)

- `read_activity` für `book`: GET `/mod/book/tool/print/index.php?id=<cmid>` (zweite Zeile P5). Erkannt mit
  `body#page-mod-book-print` (die Seite setzt ihre URL auf `/mod/book/print.php`, `mod/book/tool/print/index.php` Z. 55;
  Seitentyp aus dem Skriptpfad, `lib/pagelib.php` Z. 1518–1519, 2028–2036; ebenso `print.css` Z. 4; Befund MC-R2),
  Klasse `course-<id>` und `cmid-<cmid>` wie
  `pages.read`, mindestens einem `div.book_chapter` oder einem leeren Buch (`div.book` ohne Kapitel).
- Inhalt: nur die `div.book_chapter` in Reihenfolge (`renderer.php` Z. 192); Kopf (`.book_info` mit Name des
  Druckenden und Datum), Inhaltsverzeichnis und Druck-Link entfallen. Ergebnis wie `page` in `PAGE_DESCRIPTIONS`.
- `media_links` mit `rule='P5'` über dem Kapitel-HTML: `mod_book/chapter`-Dateien, Videos, ViMP, YouTube.

## 6. Eingebettete Inhalte

### 6.1 ViMP (D237)

- `media_links`: ViMP-Iframe `/media/embed` für `rule` ∈ {P4, P5, P11}; P12 nie (Reviews rufen `media_links` nicht
  mit P12 für V1 auf; die Policy setzt es zusätzlich durch). Schlüssel und Token werden wie heute zuerst gemerkt.
- `MediaLink` erhält `source: str | None`; `media_links` setzt `vimp/m<cmid>` nur, wenn der Aufrufer
  `vimp_activity=True` übergibt (P5 einer `vimp`-Aktivität), sonst `vimp/k` + `sha256(b"vimp-key-v1\0" + key)[:16]`
  (genau ein `key`, sonst `vimp_structure` → Element übersprungen). `media/sync.py` (`_video_names`, VIMP-Zweig) nutzt
  `link.source` statt `vimp/m{cmid}`.
- ViMP-Links (`a[href]` auf `videos.uni-paderborn.de`, kein `/media/embed`): kein `MediaLink`;
  `markdown()` rendert die Beschriftung plus „ (ViMP-Video, nur online)“.

### 6.2 YouTube (D231)

`context.video_id` erkennt zusätzlich `youtube-nocookie.com`/`www.youtube-nocookie.com` mit `/embed/<id>` und
`youtube.com`/`www.`/`m.` mit `/shorts/<id>`. Die Startadresse für `yt-dlp` bildet eine Funktion `watch_url(id)` (wie
heute für Embeds); `HOSTS_YOUTUBE` bleibt unverändert, `youtube-nocookie.com` ist kein Policy-Host.

### 6.3 Audio (D239)

`media_links`: Selektor zusätzlich `audio[src]`. Art: `FILE`, wenn der Knoten `audio` ist oder einen Vorfahren `audio`
hat, oder wenn er keinen Vorfahren `video` hat und die Endung des Pfads in `AUDIO_EXTENSIONS` liegt (Liste aus D239);
sonst wie heute. Die Liste steht als Konstante neben `classify` (`file_class=audio`).

### 6.4 Komponenten (D238)

`rules.py`: P7-Pfadmuster bleibt; zulässig ist `komponente` ∈ `_P7_COMPONENTS` ∪ {`mod_book` nur mit `bereich ==
chapter`} ∪ {`mod_<x>` nur mit `bereich == intro`}. Eine öffentliche Funktion `rules.p7_component_allowed(path)` nutzt
dieselben Daten; `media_links` gibt einen `pluginfile`-Link nur weiter, wenn sie wahr ist, sonst zählt es ihn. `_course`
loggt je Kurs `metric=file_links_not_loaded` mit der Summe (nur wenn > 0). Die zweite P7-Zeile (P12, `FromReview`)
bleibt unverändert.

### 6.5 H5P (D242)

`markdown()`: Ein `iframe` mit Pfad `/h5p/embed.php` auf dem PANDA-Host wird zu „[H5P-Inhalt – nur in PANDA]“, unabhängig
von `alt`. `media_links` ignoriert ihn wie heute.

## 7. Links

### 7.1 Uni-Links (D232)

`links` erhält `PUBLIC_UNI_HOSTS` (Konstante: `www.uni-paderborn.de`, `uni-paderborn.de`, `www.upb.de`, `upb.de`) und
`public_host(url) -> str | None`: der Host in Kleinbuchstaben ohne Port, wenn `_is_uni(host)`, der Host in der Liste
steht, `scheme` `http`/`https` ist und `username`/`password` fehlen; sonst `None`. Kein Pfadfilter, keine Heuristik
(D232 Option A, Befund MC-R1 Runde 2).

- `canonical(url)`: PANDA unverändert (`_panda_canonical`); bei `public_host(url)` ein Marker, der nur den Host trägt;
  jeder andere Uni-Host `REMOVED`; andere Hosts unverändert.
- `markdown()`: Für `a` mit Marker gibt der Renderer Text aus, `<Beschriftung> (<host>)`, ohne Beschriftung `<host>`;
  für `img`/`iframe`/`video`/`source` mit Marker die Beschriftung bzw. `alt` und `(<host>)`. Kein Markdown-Link.
- `replace_links()` (nackte URL im Text, Titel, Namen): ersetzt eine solche URL durch den bloßen Host. **URL-Erkennung
  (Befund MC-R4):** Der Matcher `_URL_IN_TEXT` (`output/links.py` Z. 20) erkennt das Schema ohne Rücksicht auf
  Groß- und Kleinschreibung (`HTTPS://…` wie `https://…`) und endet heute an `(`; ein Rest wie `(ProbeToken)` bliebe
  stehen (`https://www.upb.de/download/(ProbeToken)` → `www.upb.de(ProbeToken)`). Neu: Eine URL reicht bis zum nächsten
  Leerraum oder `<`, `>`, `"`, `'`, `` ` ``; Klammern innerhalb gehören dazu. Abgetrennt werden nur Satzzeichen am Ende
  (`.,;:!?`) und eine schließende Klammer `)` bzw. `]`, wenn die URL unmittelbar nach der passenden öffnenden Klammer
  beginnt (Klammer um die URL, auch Markdown `](…)` und `<…>`). Für einen Host der Liste fällt alles nach dem Host
  bis zu diesem Ende weg. Dieselbe Regel gilt für jeden Textkanal: Beschriftung, Fließtext und Autolink, `alt`,
  Markdown-Verweisziel (`[ref]: URL`) und Titel bzw. Namen; HTML-Attribute wie `title` gibt `markdown()` gar nicht aus.
- Die Beschriftung selbst geht wie jeder Text durch `replace_links`; steht in ihr die URL, bleibt auch dort nur der
  Host. Für Option B (nach Zustimmung des Nutzers) würde nur `canonical` die volle URL ohne Query und Fragment
  zurückgeben; die Tests von MC28 kehren dann ihre Pfaderwartung um.

### 7.2 Lokale Links (D245, optional, letzter Schritt)

`write_course` gibt die Markdown-Entwürfe zurück, statt sie vor den Downloads zu schreiben; nach `media.process`
bildet `_local_links(state, result.files, drafts)` je Entwurf die Zuordnung kanonische URL → relativer Pfad (aus
`state.files` per Quellpfad und Zielordner, damit Umbenennen und Abflachen stimmen) und rendert mit
`markdown(html, register, local=…)` (Mechanismus aus user-decisions §5.2). Bilder mit lokaler Datei als
`![alt](pfad)`. Videos nur, wenn die Zieldatei bestätigt ist (nicht `pending`). Aktivitäts-`instructions.md` (nach den
Terminen geschrieben) nutzt dieselbe Zuordnung. Die Secret-Prüfung aller Texte vor dem ersten Ordnerumzug bleibt; die
gerenderten Endfassungen prüft `put` wie bisher über das Register.

## 8. Policy im Code (`net/rules.py`, `net/context.py`)

| Änderung | Bedingung |
|---|---|
| `Rule("P4", P, "GET", "/course/section.php", …, query=schema(id=INT))` | `CourseSection("id")` (neu: Abschnitts-ID aus `get_state` desselben Kurses und Laufs, im `Context` gemerkt wie die cmids), `_STUDENT`, `redirect_final=True` |
| P4 `/course/view.php` | `redirect_final=True` (3xx wird nie verfolgt) |
| `_p5("url", query=schema(id=INT, redirect=optional(Fixed("1"))), destination_read_only=True)` | wie bisher |
| `Rule("P5", P, "GET", "/mod/book/tool/print/index.php", …, query=schema(id=INT))` | `CourseCm("id")` mit Modultyp `book`, `_STUDENT` |
| P7 erste Zeile | `path_values` durch `p7_component_allowed` ersetzt (§6.4) |
| V1 | `FromOrigin(frozenset({"P4", "P5", "P11"}), course_bound=True)` |
| `context._PANDA_RULES` | unverändert (P1–P13 ohne P12); neue Zeilen tragen bestehende IDs |

`Context.set_structure(course, cmids, sections)` merkt Abschnitts-IDs neben den cmids (heute `_cm`, `_cm_type`).

## 9. Fixtures

Alle neuen Fixtures sind synthetisch, gebaut nach den Moodle-4.5-Vorlagen und Renderern (Commit c0690bbc765), mit
erfundenen Namen und Zahlen; keine echte Seite, keine Kopie aus `.local/agents/samples/` oder `har-redacted/`. Jede Datei
steht in `tests/fixtures/panda/herkunft.json` mit `"synthetisch": true` und `"quelle": "Moodle 4.5 <Vorlage>, synthetisch"`.

| Fixture | Vorlage(n) |
|---|---|
| `ajax/state_abdeckung.json` | `core_courseformat\output\local\state\{course,section,cm}` (Felder wie `export_for_template`): eingeschränktes cm, Ordner ohne `url`, Label, Textseite, Buch, Wiki, H5P, Forum (allgemein), Drittanbieter `foo_bar`, `sectionurl` je Abschnitt |
| `html/kurs_abdeckung.html` | `course/format/templates/local/content*.mustache`, `content/section/cmitem.mustache`, `content/cm/availability.mustache`, `mod/folder/templates/folder.mustache`; Label mit ViMP-Iframe, H5P-Iframe (`filter/displayh5p` Z. 77, 239), Audio (`media/player/videojs`) |
| `html/kurs_einzelseite.html`, `html/abschnitt_2.html`, `html/abschnitt_3.html` | wie oben, Layout „ein Abschnitt pro Seite“ (`content/section.php` Z. 218–236, `cmsummary`); Abschnittsseite `course/section.php` (Body-Klasse `single-section-page`) |
| `html/kurs_tiles.html` | Body `page-course-view-tiles` mit Standard-`cmitem` [V, O23] |
| `http/kurs_einzelaktivitaet.json` | 303 nach `course/format/singleactivity/lib.php` Z. 489 |
| `http/resource_redirect_download.json`, `http/url_redirect.json` | 303 nach `mod/resource/view.php` Z. 95 (mit und ohne `forcedownload=1`), `mod/url/view.php` Z. 93 |
| `html/book_print.html` | `mod/book/tool/print/templates/print_book.mustache`, `renderer.php` Z. 185–206, Body `id="page-mod-book-print"` (Seitentyp nach `index.php` Z. 55, `lib/pagelib.php` Z. 2028–2036); Kopf mit synthetischem Namen „Erika Druckerin“ als Spürwert |
| `html/page_zwei_vimp.html`, `ajax/forum_posts_vimp.json`, `html/forum_allgemein.html` | `mod_page` Inhalt mit zwei `atto_vimp`-Iframes [V, O24]; P11-Antwort wie `forum_posts`; Forum mit `forumtype-general` |

## 10. Tests (Pflicht → Test, Test zuerst)

| ID | Pflicht | Datei | Fall |
|---|---|---|---|
| MC1 | Aktivität übersprungen (D234) | `services/sync/tests/sources/panda/test_run_panda.py` | `page` mit unbekannter Form → `element_skipped`/`activity_page`/`page_unrecognized`; andere Aktivitäten aktualisiert; alte Beschreibung bleibt, Termine neu; Kurs geschrieben, Bereich unvollständig, Exit 1; flache `resource` (D217), deren P5 in diesem Lauf scheitert → bleibt flach, keine Verschiebung, Eintrag `file` unverändert |
| MC2 | Request-Fehler eines Elements | wie MC1 | Timeout bzw. Policy-Ablehnung bei P5 → nur diese Aktivität; kein Folge-Request |
| MC3 | Ankündigungen übersprungen | `test_run_panda.py`, `test_announcements.py` | unbekannte Forenseite → nur `panda:announcements` unvollständig; Ankündigungsdateien und Manifest unverändert; Kursbereich vollständig |
| MC4 | Ausnahmen (§3.4) | `test_run_panda.py` | ungültiges `get_state`, fremdes `#module-<id>`, nicht merkbarer ViMP-Schlüssel, Secret im Labeltext → Kurs nicht geschrieben (wie heute) |
| MC5 | Datumszeilen | `test_run_panda.py`, `test_events_raw.py` | unlesbare `.activity-dates` einer Aktivität → `activity_dates`; Kurstermine unvollständig, keine Terminlöschung; Rest geschrieben |
| MC6 | Eingeschränkte Aktivität (D235) | `test_structure.py`, `test_writing.py`, `test_run_panda.py` | `uservisible:false` + `#module-<id>` → kein `structure_deviation`; Zeile „(gesperrt): <Text>“; kein Ordner, kein P5, kein P7 ihrer Beschreibung |
| MC7 | Gesperrt ohne Text, Freischalten | wie MC6 | ohne Verfügbarkeitstext nur „(gesperrt)“; Folgelauf mit `uservisible:true` → Ordner mit Position aus `cmlist` |
| MC8 | Ordner auf der Kursseite (D236) | `test_run_panda.py`, `test_views.py` | cm ohne `url` → kein P5; Dateien aus `.foldertree` im Aktivitätsordner; Beschreibung ohne Baum und Knöpfe; kein Request an `download_folder.php` |
| MC9 | Formatkennung (D240) | `test_pages.py` | `page-course-view-tiles` akzeptiert; `page-course-view-section-topics` als Kursseite abgelehnt; `page-site-index` → Kurs scheitert |
| MC10 | Ein Abschnitt pro Seite | `test_run_panda.py` (Mock zählt Requests) | genau ein `course/section.php` je Abschnitt mit fehlenden cms, keiner für vollständige; Texte, Labels und Datumszeilen von dort |
| MC11 | Abschnittsseite übersprungen | wie MC10 | 3xx bzw. unbekannte Seite → `section_page`; Aktivitäten trotzdem gelesen; Kurs-`instructions.md` unverändert; Login-Ziel → `session_lost` |
| MC12 | Fremdes cm auf Abschnittsseite | wie MC10 | `structure_deviation`, Kurs nicht geschrieben |
| MC13 | Einzelaktivität | `test_run_panda.py` | P4 303 auf `/mod/forum/view.php?id=<cmid>` → kein Folge-Request auf das Ziel, Kurs geschrieben; anderes Ziel → Kurs scheitert; Login → `session_lost` |
| MC14 | Policy P4 Abschnittsseite | `packages/core/tests/net/test_policy_rules.py`, `tests/helpers/policy_cases.py` | erlaubt: Abschnitts-ID aus `get_state`, Rolle studierend; abgelehnt: fremde ID, anderer Kurs, ohne Rolle, `edit`, `sesskey`, zusätzliche Parameter |
| MC15 | `redirect=1` (D241) | `test_activities.py`, Policy-Fälle | `resource`/`url` immer mit `redirect=1`; 303 auf `pluginfile` mit/ohne `forcedownload=1` → Datei; `url` 303 → Ziel nur gelesen; Policy: `url` mit `redirect=1` erlaubt, `redirect=2`/`forceview` abgelehnt; 200-Antwort → nur Aktivität übersprungen |
| MC16 | Buch (D243) | `test_activities.py`, `test_run_panda.py`, Policy-Fälle | Druckansicht → Kapitel in `instructions.md`, Spürwert „Erika Druckerin“ und Druckdatum nirgends in der Ablage; Kapitelbild über `mod_book/chapter` geladen; nie `mod/book/view.php`; Policy lehnt `chapterid` und cm anderen Typs ab; unbekannte Seite → `book` übersprungen |
| MC17 | Hinweis (D244) | `test_run_panda.py`, `test_views.py` | Wiki, H5P, Lektion, SCORM, LTI, Glossar, `foo_bar` → `instructions.md` mit Hinweis; null Requests dafür; `activity_unsupported` mit Modulname bzw. `other`; Bereich vollständig |
| MC18 | Forum anderer Art (D230) | `test_announcements.py`, `test_run_panda.py` | P6 nur Seite 0, kein P11; Hinweis „Forum: nicht gespiegelt“; Nachrichtenforum unverändert |
| MC19 | ViMP im Label (D237) | `tests/media/test_vimp.py`, `test_run_panda.py` | Iframe im Label → Video im Abschnittsordner, Quell-ID `vimp/k…`, V1 mit Herkunft P4 erlaubt |
| MC20 | ViMP in Abschnittstext, Textseite, Ankündigung | wie MC19 | zwei Iframes auf einer Textseite → zwei Videos mit Zähler; Ankündigung (P11) → Video im Ankündigungsordner; Herkunft P12 → V1 abgelehnt (Regression UD2) |
| MC21 | ViMP-Schlüssel geheim | `tests/media/test_vimp_identity.py`, `services/sync/tests/secret/test_channels.py` | Schlüssel und Token nicht in `state/`, Log, Ablage; Digest stabil über Läufe; gleicher Schlüssel zweimal = eine Quelle, zwei Ziele; `vimp/m<cmid>` der Aktivität unverändert |
| MC22 | ViMP-Link | `test_markdown.py`, `test_activities.py` | `/video/<titel>/<schlüssel>` → kein Request, Beschriftung mit „(ViMP-Video, nur online)“ |
| MC23 | ViMP mit unbekanntem Parameter, gemischter Text | `test_run_panda.py`, `test_activities.py` | V1 abgelehnt → Download-Fehler nur dieses Mediums, Kurs geschrieben, unvollständig. Gemischt (Befund MC-R3): ein Label mit gültigem Bild (`mod_label/intro`) und einem nicht erkennbaren ViMP-Iframe (zwei `key`) → Bild geladen und verlinkt, nur der Iframe-Knoten `element_skipped`/`embedded_media`/`vimp_structure`; derselbe Text mit nicht merkbarem Schlüssel (zu kurz) → ganzer Kurs scheitert |
| MC24 | YouTube-Formen (D231) | `packages/core/tests/net/test_context.py`, `services/sync/tests/media/test_youtube.py` | `youtube-nocookie` (mit/ohne `www.`), `shorts` (ohne/`www.`/`m.`) → `video_id`; `yt-dlp`-Start nur mit `watch?v=`; Request an `youtube-nocookie.com` abgelehnt; `/live/` und Vimeo bleiben Links |
| MC25 | Audio (D239) | `test_activities.py`, `tests/media/test_sync.py` | `<audio><source .mp3>`, `audio[src]`, `mediafallbacklink` `.m4a` → Datei, Originalname, kein Kodierauftrag; `<video><source .mp4>` → Video; `<video><source .mp3>` → Video (Grenze) |
| MC26 | Komponenten (D238) | `test_policy_rules.py`, `test_activities.py`, `test_run_panda.py` | `mod_url/intro`, `mod_vimp/intro`, `mod_book/chapter` erlaubt; `mod_book/intro` erlaubt; `mod_book/<anderes>` abgelehnt; `user/icon`, `contentbank`, `block_html` → kein Download, `file_links_not_loaded`, kein Fehler; UD1/UD2 grün |
| MC27 | H5P (D242) | `test_markdown.py`, Policy-Fälle | Iframe `h5p/embed.php` → „[H5P-Inhalt – nur in PANDA]“, auch mit `alt`; Policy lehnt `h5p/embed.php` ab |
| MC28 | Uni-Links (D232, Option A) | `packages/core/tests/output/test_links.py`, `test_markdown.py` | `[Vorlesungsverzeichnis](https://www.uni-paderborn.de/studium/vorlesungsverzeichnis)` → `Vorlesungsverzeichnis (www.uni-paderborn.de)`; ohne Beschriftung → `www.uni-paderborn.de`; nackte URL im Text → Host; `http://WWW.UPB.DE:80/a` → `www.upb.de`; für jeden Pfad aus der Runde-2-Liste (`/s/<k>`, `/S/<k>`, `/Share/<k>`, `/%53hare/<k>`, `/index.php/s/<k>`, 15-stelliger Schlüssel, nur Ziffern, nur Kleinbuchstaben, base64url mit `-`) und für harmlose Pfade (`/studium/fristen-und-termine`) erscheint kein Pfadsegment, keine Query und kein Fragment in der Ausgabe; Zugangsdaten → entfernt; andere Uni-Hosts (`cs.uni-paderborn.de`, `nextcloud.uni-paderborn.de`), `videos.uni-paderborn.de`, PAUL → „[Link entfernt]“; Fremdhost unverändert; PANDA kanonisch unverändert; Textkanäle (Befund MC-R4), je mit `https://` und `HTTPS://` sowie mit Klammer- und Satzzeichenformen (`https://www.upb.de/download/(ProbeToken)`, `(https://www.upb.de/a/T)`, `https://www.upb.de/a/T.`, `…/T,`, `<https://www.upb.de/a/T>`): (a) Linkbeschriftung, die selbst die URL enthält; (b) Fließtext und Autolink; (c) Bild-`alt`; (d) Markdown-Verweisziel `[x]: URL` im Text; (e) Bild-`src` über den Host-Marker → `alt (www.upb.de)`; erwartet jeweils nur `www.upb.de`, umgebende Satzzeichen bzw. Klammern bleiben, `ProbeToken`, `T` und jedes Pfadsegment fehlen; (f) negativ: `title`-Attribut von `a` und `img` mit solcher URL erscheint nicht in der Ausgabe |
| MC29 | Secrets in neuen Kanälen (S3) | `services/sync/tests/secret/test_channels.py` | synthetische Secrets in Verfügbarkeitstext, Buchkapitel, Hinweis-Kontext, Uni-Link-Pfad → in keinem Ausgabekanal; nicht registrierte Freigabeschlüssel im Pfad von Links auf Hosts der Uni-Hostliste (`/index.php/s/<token>`, `/S/<token>`, `/%53hare/<token>`, 15 Zeichen, nur Ziffern) in Label, Textseite, Buchkapitel und Ankündigung → kein Pfadsegment davon in einer Datei unter `data/`, in `state/` oder Log; die Ausgabe enthält nur Beschriftung und Host (Befund MC-R1); dieselben Textkanäle (a)–(f) aus MC28 mit `HTTPS://` und `(…)`-Formen über die Schreibwege von Kurs-`instructions.md`, Aktivitäts-`instructions.md`, Ankündigung, Buch und `review-<k>.md` und über Namen (Aktivitäts- und Abschnittstitel) in Pfaden und Manifest |
| MC30 | Policy-Abgleich | `test_policy_rules.py` | 32 IDs; jede neue Zeile mit Erlaubt- und Abgelehnt-Fall; `mod/wiki/view.php`, `mod/lesson/view.php`, `mod/scorm/player.php`, `mod/lti/launch.php`, `h5p/embed.php`, `mod/book/view.php`, `course/mod.php` abgelehnt |
| MC31 | Golden-Snapshot | `services/sync/tests/test_storage_golden.py` | `storage-readability.json` neu mit Kurs `kurs_abdeckung` (gesperrt, Hinweis, Buch, Audio) |
| MC32 | Lokale Links (D245, optional) | `test_writing.py`, `test_markdown.py` | bestätigtes Bild → `![alt](rel)`; umbenannte bzw. abgeflachte Datei → Pfad aus `state/`; offenes Video, gescheiterter Download → PANDA-Link |

## 11. Schritte (Test zuerst; je Schritt ein Conventional Commit)

| # | Commit | Prüfung |
|---|---|---|
| 0 | `docs(moodle-coverage): …` Plan-Commit | — |
| 1 | `feat(net): …` Policy-Zeilen und Herkünfte (§8; MC14, Policy-Teile von MC15, MC16, MC26, MC27, MC30) | `uv run pytest packages/core/tests/net -q` grün |
| 2 | `feat(panda): skip only an unknown element` (§3; MC1–MC5) | `uv run pytest services/sync/tests/sources/panda -q` grün |
| 3 | `feat(panda): restricted activities, pages without view link, course formats` (§4, §5.2; MC6–MC13) | wie Schritt 2 |
| 4 | `feat(panda): open files and links with redirect=1` (§5.1; MC15) | wie Schritt 2 |
| 5 | `feat(panda): note activities that are not mirrored` (§5.3; MC17, MC18) | wie Schritt 2, `packages/core/tests/output` |
| 6 | `feat(panda): read books from the print view` (§5.4; MC16) | wie Schritt 2 |
| 7 | `feat(media): ViMP videos from texts` (§6.1; MC19–MC23) | `uv run pytest tests/media services/sync/tests -q` grün |
| 8 | `feat(media): YouTube nocookie and shorts, audio as file` (§6.2, §6.3; MC24, MC25) | wie Schritt 7 |
| 9 | `feat(panda): load files of more components, count the others` (§6.4; MC26) | wie Schritt 7 |
| 10 | `feat(output): show public university links by host only, mark H5P and ViMP links` (§6.5, §7.1; MC22, MC27, MC28) | `uv run pytest packages/core/tests/output -q` grün |
| 11 | `test: …` Secret-Kanäle und Golden-Snapshot (MC29, MC31) | volle Suite grün |
| 12 | `docs: …` README (Abdeckung, nicht gespiegelte Inhalte), Abschluss | `check`, `check-contracts` 0 Befunde |
| 13 | optional `feat(output): link downloaded media locally` (§7.2; MC32) | volle Suite grün |

## 12. Überschneidungen

- **user-decisions (auf `main` seit 7688da5):** Die P12-Zeile von P7 (`FromReview`) und `NO_ORIGIN_RULES = {"P12"}`
  bleiben; V1 nennt seine Herkünfte ausdrücklich ohne P12, der `yt-dlp`-Start nutzt weiter `_PANDA_RULES` ohne P12.
  `review-<k>.md` geht durch `markdown()`: H5P-Platzhalter, ViMP-Beschriftung und D232 gelten dort auch, ohne neue
  Requests. D245 nutzt den `local`-Mechanismus aus user-decisions §5.2. D234 verallgemeinert das F3-Muster
  (`review_unknown`).
- **operator-config (vorher umzusetzen; Stand nach dem Nachtrag auf `main` 58971c6, D210–D217, Plan operator-config
  §5, §5a):**
  - *Nummerierung (D174, D210, D216):* Die Erkennung lässt jetzt bis zu zwei Buchstaben vor der Nummer zu
    (`\A(?:[A-Za-z]{1,2})?[0-9]{1,3}(?:[ ._\-–]|\Z)`, z. B. `L1`), und die Gruppe umfasst Ordner und flache Dateien.
    Eingeschränkte cms (D235) erhalten weder Ordner noch Datei und zählen in keiner Gruppe; Positionen kommen weiter
    aus `cmlist`. Aktivitäten mit Hinweis (D244) und Bücher sind Ordner wie bisher und zählen normal.
  - *Abflachen (D217):* nur `resource` mit genau einem Datei- oder Videolink und ohne Anweisungen; `folder`, Buch und
    jede andere Art bleiben Ordner, auch ein Ordner auf der Kursseite mit einer Datei (D236). Folgen: Mit `redirect=1`
    (D241) liefert jede Datei-Aktivität genau einen Umleitungslink, auch bei Anzeige „eingebettet“ oder „im Frame“,
    und wird damit öfter flach; eine Audiodatei (D239) wird flach mit ihrer eigenen Endung statt `.mp4`. Eine in
    diesem Lauf übersprungene `resource` (D234) hat keinen Link: `writing.single_files` muss sie wie „Form behalten“
    behandeln (weder Ein- noch Ausklappen, kein Verschieben, Eintrag `file` unverändert), sonst würde ein Lesefehler
    die Datei ausklappen. Dafür erhält `single_files` die Menge der übersprungenen cmids aus `Skips` (§3.1); Test in
    MC1 (übersprungene flache `resource` bleibt flach, keine Verschiebung).
  - *Medienidentität (OCAS-R1):* Der Schlüssel von `run.destinations` ist `(ordner, quellpfad, besitzer)`, `MediaLink`
    hat `name`. Dieses Paket fügt `MediaLink.source` (ViMP-Quell-ID, §6.1) hinzu, ohne `name` oder `besitzer` zu
    ändern: ViMP- und YouTube-Videos laufen weiter über `_video_names` ohne `name`, also mit `besitzer = None`; eine
    flache `resource` kann kein ViMP- oder YouTube-Link sein. Audio als Datei nutzt den normalen Weg mit `name`,
    falls flach.
  - *Lokale Links (D245):* Pfade kommen aus `state/` bzw. dem Aktivitätseintrag mit `file: true` und folgen damit
    jedem Ein- und Ausklappen.
- **download-passes (danach):** Berührt `media/download.py`, `storage.py` und `reserve()`; dieses Paket ändert
  `media/sync.py` (`_video_names`, VIMP-Quell-ID, Audio) und `media/job.py` (`MediaLink.source`). Kein Vertrag
  überschneidet sich; download-passes integriert diesen Stand.
- **scheduler-spec (parallel):** D234 hält Exit 1 für unvollständige Kurse; ein unbekanntes Element ist nie ein
  „kritischer Fehler“, der den Dienst anhalten soll.

## 13. Risiken

| # | Risiko | Gegenmaßnahme |
|---|---|---|
| R1 | Die Teilmengenprüfung schwächt den Seitenabgleich | fremde IDs scheitern weiter (MC4, MC12); fehlende cms verlieren nur Kursseitenteile |
| R2 | Abschnittsseiten erzeugen je Abschnitt ein Ereignis `section_viewed` | nur bei fehlenden cms, höchstens einmal je Abschnitt (MC10); D31 |
| R3 | Einzelaktivität ohne Bearbeiten-Schalter | Rollennachweis P13 bleibt Pflicht (§3.4 R) |
| R4 | Übersprung verdeckt systematischen Bruch (z. B. PANDA-Update) | `warning` je Element, Exit 1, F-Bericht unvollständig |
| R5 | Digest eines ViMP-Schlüssels in `state/` | 64 Bit von SHA-256 mit Kennung; Schlüssel nie gespeichert (MC21) |
| R6 | Schlüssel im Pfad eines Uni-Links (D232) | Option A speichert nie einen Pfad (MC28, MC29); Preis: Link zeigt nicht mehr auf die genaue Seite; Option B nur nach ausdrücklicher Zustimmung (Frage 13) |
| R7 | Tiles/Grid, `atto_vimp`-Parameter und Druckwerkzeug unbelegt | O23–O25; Übersprung statt Kursausfall |
| R8 | `redirect=1` bei `url` mit Benutzervariablen im Ziel (`url_get_full_url`) | unverändert gegenüber heute (das Ziel wird nur gelesen, Links gehen durch §7.1) |

## 14. Definition of Done

- MC1–MC31 grün (MC32, wenn Schritt 13 umgesetzt), volle Suite grün; `rename_to_english.py check` und
  `check-contracts` 0 Befunde; `uv lock --offline --check` grün; `test_contract_docs.py` grün (keine neuen Codes).
- Image `sync` baut; Suite im Image grün (Docker-Abnahme nach dem Muster der vorigen Pakete).
- Keine Requests an PANDA, PAUL oder Uni-Seiten in Tests; nur synthetische Fixtures mit Eintrag in `herkunft.json`.
- Live (Nutzer, nach Merge): Pilot an einem Kurs mit ViMP im Text und, falls vorhanden, Buch, eingeschränkter Aktivität
  und Ordner auf der Kursseite; O23–O25 beobachten.

## 15. Root-Annahmen und offene Fragen

Nutzer (2026-11-07): „Deine Vorschläge passen so.“ Das gilt für alle Vorschläge dieses Pakets: D230–D245 mit allen
Ausformungen (D232 mit Ausformung A, Frage 13 beantwortet; D245 bleibt einem späteren Paket überlassen, D254) und die
Umsetzungsentscheidungen D250–D255 (D255 mit der Ausnahme für Ordner mit Dateibaum auf der Kursseite) sind entschieden,
ebenso aus operator-config D216 („KW 12“, „Lab1“ ohne eigene Nummerierung) und D217 (Abflachen nur für `resource`, eine
ältere Fassung im Ordner verhindert das Abflachen bis AP G). Keine Ausformung dieses Pakets ist mehr provisorisch.
Offene Fakten: O23 (Fremdformate), O24 (ViMP-Links, `atto_vimp`-Parameter), O25 (Druckwerkzeug).

## Abschluss

- **Auftrag:** Root an den Umsetzungs-Subagenten (2026-11-07): Paket `moodle-coverage` nach diesem Plan (MC1–MC32,
  Schritte §11, Definition of Done §14), Test zuerst, je Schritt ein Conventional Commit; Nutzerentscheidungen
  2026-11-07 („Approved all suggestions“): Foren nicht spiegeln, nur Hinweis (D230); `youtube-nocookie` und Shorts
  laden, Vimeo bleibt Link (D231); externe Links ohne Query (D232, hier Ausformung A: nur Host); Wiki nur Hinweis
  (D233). Alle übrigen Ausformungen D234–D245 provisorisch nach diesem Plan. Keine Requests an PANDA, PAUL oder
  Uni-Seiten; nur synthetische Fixtures mit Eintrag in `herkunft.json`; kein Merge, keine Tags. Umgesetzt ab dem
  Planstand auf `main` (Plan-Commit der Spec-Phase, Schritt 0 entfällt).
- **Basis:** `56490aa` (`main`, nach operator-config), Tag `pkg/moodle-coverage/start`; Branch `feat/moodle-coverage`.
- **Commits** (je Schritt einer; Rot = die neuen Tests vor der Umsetzung):

  | Schritt | Commit | Rot (Test zuerst) | Grün |
  |---|---|---|---|
  | 1 §8 | `5115988` feat(net) | `packages/core/tests/net`: 414 failed, 149 passed, 486 errors (`base()` braucht `Context.set_structure`, neue Fälle) | 1049 passed |
  | 2 §3 | `4dace2d` feat(panda) | MC1–MC5: 6 failed, 4 passed (MC4 als Regressionswächter grün) | `services/sync/tests`, `tests/sources`, `tests/media` 1100 passed nach Anpassung von vier alten Tests (s. u.) |
  | 3 §4, §5.2 | `968b979` feat(panda) | MC6–MC13 und Fixture-Vertrag: 24 failed, 3 passed | dieselben Pfade 1126 passed; `packages/core/tests/output`, `net` 1222 passed |
  | 4 §5.1 | `a3ee2f5` feat(panda) | `test_activities.py`: 5 failed, 13 passed | 18 passed; Sync-Pfade und Kern-`net` 2178 passed |
  | 5 §5.3 | `036c756` feat(panda) | `test_announcements.py` Sammelfehler (`Forum` fehlt), Views 1 failed, Lauf MC17 1 failed | 16 passed; Sync-Pfade und Kern-`output` 1306 passed |
  | 6 §5.4 | `5ecfce7` feat(panda) | MC16: 7 failed, 4 passed | 11 passed; Sync-Pfade 1139 passed |
  | 7 §6.1 | `7c2560e` feat(media) | MC19–MC23: 10 failed, 2 passed | 11 passed; `services/sync/tests`, `tests`, Kern `storage`/`media` 1989 passed; `tests/test_locations.py` 2 failed (neue Funktionen seit Schritt 1) → `generate_locations.py --write`, 3 passed |
  | 8 §6.2, §6.3 | `ff8ff48` feat(media) | MC24, MC25: 21 failed, 5 passed | 26 passed; `services/sync/tests`, `tests`, `packages/core/tests` 3869 passed, 1 failed (Tabelle der Log-Dateiklassen: `audio` dort unverändert gelassen, `AUDIO_EXTENSIONS` getrennt) → grün |
  | 9 §6.4 | `bc775f2` feat(panda) | MC26: 2 failed | 2 passed; 3872 passed (wie Schritt 8) |
  | 10 §6.5, §7.1 | `475358f` feat(output) | `test_links.py`, `test_markdown.py`: 74 failed, 34 passed | 108 passed; volle Suite 4319 passed, 1 failed (RD16: leerer ViMP-Link) → D251 (1), Kern-`output` 263 passed |
  | 11 MC29, MC31 | `7482a7b` test | MC29 Freigabeschlüssel: 1 failed (Namen in Pfaden, Abschnittsüberschriften), drei Secret-Fälle grün als Wächter; Golden 1 failed | volle Suite 4324 passed in 698 s; Golden mit `GOLDEN_WRITE=1` neu geschrieben (nur Kurs 980013 = `kurs_abdeckung`) |
  | 12 Doku | `1eaa3db` docs | — | siehe Abnahme |
  | 13 (optional, D245) | — | nicht umgesetzt (D254), MC32 entfällt | — |

- **Abnahme (Suite):** worktree-eigene `.venv` (`uv sync --offline --frozen`), PATH mit `.venv/bin`. Basis `56490aa`:
  4038 passed in 694 s. Auf `1eaa3db`: **4324 passed in 702 s**. `rename_to_english.py check` 0 Befunde (neue Wörter
  in `english_words.toml`, `alt` als Variable heißt `caption`), `check-contracts` 0, `generate_locations.py --check` 0
  (in Schritt 7 neu geschrieben), `uv lock --offline --check` ohne Änderung, Doku-, Englisch- und Layout-Tests
  (`test_contract_docs.py` u. a.) 49 passed; keine neuen Fehlercodes, 32 Regel-IDs.
- **Abnahme (Docker):** Wegwerf-Harness `.local/agents/scratch/moodle-coverage/docker_acceptance.py` (nicht
  versioniert; Muster operator-config: `git clone --no-hardlinks` in `/tmp`, Projekt `upbmcaccept<hex>`, Wegwerf-Tags
  mit Abbruch bei Produktions-Tag oder Bind-Mount, nur projekteigene Volumes, `sync` mit `network_mode: none`,
  synthetische `.env` aus der Vorlage) auf `1eaa3db`, Projekt `upbmcaccept1467a18a`: **18 passed, 0 failed**, danach
  0 Volumes und 0 Images des Projekts. Beobachtet: alle Images bauen; im `sync`-Image (`--network none`,
  `--read-only`) laufen die neuen reinen Funktionen auf synthetischen Eingaben (P7-Komponenten, zweite P4-Zeile,
  V1-Herkünfte, YouTube-Formen, Uni-Link nur Host, H5P-Platzhalter, ViMP-Seite, Audio als Datei, ViMP-Quell-ID,
  Hinweis, eingeschränktes cm, Teilmengenprüfung, Tiles-Format, Elementklassen); im `encode-videos`-Image nimmt der
  State `vimp/k<16 hex>` mit Quellhash an; `upb-sync --help` Exit 0; `initialize-storage` Exit 0; `sync` ohne Netz
  Exit 1 (Netzfehler erwartet), kein Exit 4, kein `internal_error`. Abweichung von §14: Das Image enthält keine Tests;
  statt „Suite im Image“ prüft die Abnahme die neuen Funktionen im Image.
- **Angepasste vorhandene Tests (Verhaltensänderung nach D234/D240/D241):** `test_failed_page_course_unchanged` nur
  noch `login`/`struktur` (Timeout und Seite eines fremden Kurses überspringen jetzt nur die Aktivität, eigener Test);
  `test_skipped_activity_keeps_its_form_moodle_coverage` (Signatur von `flatten`); `test_events_raw` Phase 3 (Aufgabe
  übersprungen, Kurstermine vollständig) und unbekannte Kursseite (Kurs geschrieben, Termine unvollständig);
  `test_r2_missing_preferences_in_full_path` (D253 (1)); Abgleich der echten Kursseiten-Samples liefert fehlende cms
  statt Fehler; `resource`/`url`-Seiten mit 200 sind unbekannt (MC15). Test-Szenarien ergänzen `url` in `get_state`
  (`with_view_urls`), weil die geschwärzten Samples und älteren Szenarien es nicht hatten; `coverage_course` sendet
  `state_abdeckung.json` unverändert.
- **Abweichungen und Ausformungen (D250–D254; entschieden, Nutzer 2026-11-07: „Deine Vorschläge passen so.“):**
  - D250: Eine schließende Klammer am URL-Ende wird auch abgetrennt, wenn die URL weniger öffnende als schließende
    enthält (sonst gingen PANDA-Links in „(siehe URL)“ verloren).
  - D251: ViMP-Link ohne Beschriftung entfällt (RD16); Verfügbarkeitstext nur in voller Fassung (`.collapsed-content`
    entfällt), einzeilig; im Format „Einzelaktivität“ bleiben die Zeilen „(gesperrt)“; Buch-Druckansicht erkannt an
    `div.book` (Layout `embedded` ohne `#region-main`).
  - D252: Abschnitts-, Aktivitäts- und Ankündigungstitel in Pfaden, Abschnittsüberschriften und Videonamen gehen durch
    `replace_links` (MC29); ein Titel mit URL benennt seinen Ordner einmal um.
  - D253: ungültige Forenpräferenz überspringt nur die Ankündigungen; `section_page` mit `ids=[Kurs]`;
    `course_page_text` nur für cms geladener Abschnittsseiten; fehlende Datumszeilen aus Abschnittsseiten machen die
    Kurstermine unvollständig; ViMP aus Abschnittstexten ohne cmid.
  - D254: Schritt 13 (D245) nicht umgesetzt.
  - Weitere: `Context.set_structure` ersetzt in `check_role` die Schleife über `assign_cm` und merkt die sichtbaren
    Abschnitte; `Rule.path_values` entfällt (einziger Nutzer war P7), dafür `path_check`; `CourseCm` hat ein optionales
    `module`. MC21 (ViMP-Schlüssel geheim, Digest stabil, gleicher Schlüssel in zwei Ordnern) steht in
    `tests/media/test_vimp.py` statt in `test_vimp_identity.py`/`test_channels.py`; MC29 in
    `services/sync/tests/secret/test_channels.py` als Lauf im Prozess. Der Standardname „Video“ eines `<source>` in
    `<audio>` bleibt (nur Beschriftung, kein Verhalten).
- **Annahmen:** O23–O25 offen (Fremdformate, `atto_vimp`-Parameter, Druckwerkzeug); die Fixtures dafür sind
  synthetisch nach den Moodle-4.5-Vorlagen. Live-Pilot nach dem Merge durch den Nutzer (§14), Prüfliste: Feld `url` in
  `core_courseformat_get_state` vorhanden (D255; fehlt es, meldet jede Aktivität mit eigener Seite `element_skipped`
  mit `structure_deviation`); ein Kurs mit ViMP im Text und, falls vorhanden, Buch, eingeschränkter Aktivität und
  Ordner auf der Kursseite; O23–O25 beobachten.
- **Review-Runde 1** (2026-11-07, Codex im Nutzungslimit bis 13:30, Probe des Root 12:06 UTC; daher nach D71 ein frischer
  Claude-Reviewer, Stand in `decisions.md` D71): Urteil freigabefähig, fünf Befunde, alle Test zuerst behoben:

  | Befund | Commit | Rot | Grün |
  |---|---|---|---|
  | MCR-R1 (mittel) eine URL direkt gefolgt von einer Uni-URL galt als eine fremde URL; der Pfad (Freigabeschlüssel) blieb, die Kommaform schon auf `main` | `ea95346` fix(output) | `test_links.py` 5 failed (Klammer, Markdown, Komma, Query, angehängt), MC29 1 failed | Matcher endet vor eingebettetem `http(s)://`; Kern-`output` und `test_channels.py` 272 passed |
  | MCR-R2 (mittel) fehlendes `url` in `get_state` hätte jede Aktivität still ohne P5 gelassen | `82e6edf` fix(panda), D255 | neuer Lauf-Test 1 failed (Exit 0 statt 1) | übersprungenes Element mit `structure_deviation`, Forum über `announcements`; Ordner mit Dateibaum auf der Kursseite bleibt D236; MC13 angepasst (Ordner ohne Kursseite übersprungen); Quellen-Tests 569 passed |
  | MCR-R3 (niedrig) Komponentenmuster P7 enger als der Vertrag (`mod_h5pactivity/intro` nie geladen) | `91bc84a` fix(net) | 7 failed (Policy-Fälle, `p7_component_allowed`) | Muster wie request-policy §2.1 P7; `net` und `test_activities.py` 1106 passed |
  | MCR-R4 (niedrig) Forum mit gescheitertem P6 verlor seine `instructions.md` samt Hinweis | `a6e4710` fix(panda) | neuer Lauf-Test 1 failed (Datei entfernt) | Forum unter den übersprungenen Aktivitäten, ein vorhandener Hinweis bleibt; 4 passed |
  | MCR-R5 (niedrig) Aufräumen eigener Code | `c1034fb` refactor(panda) | `test_pages.py` 1 failed (Abschnittsseite ohne Format) | unerreichbare Typprüfung entfernt, `REDIRECT_STATUS` des Clients statt Kopie; volle Suite 4341 passed in 701 s |

  Danach: `rename_to_english.py check` 0 (Wörter `embedded`, `mcr` in die Wortliste), `check-contracts` 0,
  `generate_locations.py --check` 0, `uv lock --offline --check` ohne Änderung, Doku-, Englisch-, Layout- und
  Ortstests 49 passed. Keine neue Docker-Abnahme (keine Compose- oder Docker-Datei geändert; der neue Code läuft in denselben
  Images wie in der Abnahme oben).
- **Integration von `main`** (Auftrag des Root 2026-11-07, vor Codex-Runde 2): `main` `5683317` (known-bugs,
  deletion-spec, scheduler, deletion AP G, download-passes) in `fb2d039` „chore(moodle-coverage): integrate main“
  (`--no-ff`, Trailer `Package: moodle-coverage`). Konflikte: `decisions.md` (D234–D255 dieses Branches, D260–D308 von
  `main`; keine doppelte Nummer), `locations.py` (neu erzeugt), Wortliste (beide Listen), angehängte Tests in
  `test_client.py`, `test_context.py`, `test_run_panda.py`, `tests/media/test_sync.py` (beide behalten) und
  `sources/panda/__init__.py`: Der Kursbereich trägt die erste Ursache eines übersprungenen Elements (D234) und
  speist `CourseReading.complete`; die Löschphase entscheidet nur vollständige Bereiche, also löscht ein Bereich mit
  übersprungenem Element nichts (auch nicht nach D255 oder bei einem Forum mit gescheitertem P6, MCR-R4);
  `CourseReading.announcements` ist `None`, wenn das Nachrichtenforum übersprungen ist, sein Ordner bleibt geschützt;
  übersprungene Aktivitäten stehen in `kept`. Ein Ordner auf der Kursseite (D236) gilt als gelesen (Eintrag in
  `pages`), nicht als `kept`, damit seine verschwundenen Dateien wie bei jedem gelesenen Ordner fällig werden (Test in
  MC8, vorher rot). Neuer Test `test_skipped_element_never_counts_as_vanished_moodle_coverage`
  (`services/sync/tests/test_deletion_run.py`, unbekannte Seite und fehlendes `url`): drei volle Läufe mit Löschphase,
  eine wirklich verschwundene Aktivität und alle Dateien bleiben, kein `deleted`; ohne die D234-Ursache im Bereich
  (Mutation) rot. Abnahme: volle Suite **5006 passed in 851 s**; `rename_to_english.py check` 0, `check-contracts` 0,
  `generate_locations.py --check` 0, `uv lock --offline --check` ohne Änderung, Doku-, Englisch-, Layout- und
  Ortstests 49 passed. Docker (Harness wie oben, angepasst: `sync` ist seit dem scheduler-Paket ein Dauerdienst, die
  Abnahme startet einen Lauf mit `docker compose run --rm --no-deps sync --once`; ein erster Versuch
  `upbmcaccept17d130c4` hing an `up sync` und wurde nach Stopp seines Containers aufgeräumt) auf `fb2d039`, Projekt
  `upbmcaccept82ae0983`: **18 passed, 0 failed**, `sync --once` ohne Netz Exit 1, danach 0 Volumes und 0 Images des
  Projekts.
- **Review-Runde 2** (Codex, 2026-11-07, auf dem integrierten Stand): Urteil freigabefähig, MCR-R1 bis MCR-R5
  erledigt; ein neuer Befund, behoben Test zuerst:

  | Befund | Commit | Rot | Grün |
  |---|---|---|---|
  | MCR-R6 (mittel) `urljoin` außerhalb der Fehlerbehandlung: ein nicht auflösbarer Link (`https://[kaputt`) vor einem gültigen Bild brach `media_links()` und `markdown()` mit `ValueError` ab, der ganze Kurs scheiterte | `7324889` fix(panda) | 6 failed (`test_activities.py`, `test_markdown.py`: `ValueError: Invalid IPv6 URL`) | Auflösung innerhalb der Knotengrenze, Knoten als `embedded_media`/`page_unrecognized` übersprungen, das Bild daneben geladen; in `markdown()` ein entfernter Link mit Beschriftung; 6 passed, volle Suite 5012 passed in 848 s |

  Danach: `rename_to_english.py check` 0, `check-contracts` 0, `generate_locations.py --check` 0, Doku-Tests grün.

  Nachtrag (Auftrag des Root nach Runde 2): dieselbe Fehlerklasse an drei älteren Stellen, Test zuerst behoben in
  `2c54d4a` fix(panda). Rot: 8 failed (Forenliste und Seitenleiste, P5-Umleitung `resource`/`url`, Review-Datei und
  -Umleitung, Lauf). Grün: ein nicht auflösbarer Link in der Liste oder Seitenleiste des Nachrichtenforums macht das
  Forum unbekannt (`announcements_unknown`), nur die Ankündigungen werden übersprungen (D234, `announcements=None`);
  ein nicht auflösbares `Location` von P5 überspringt nur diese Aktivität; im Test-Review ist ein solcher Link keine
  Datei und ein entfernter Link, eine solche Review-Umleitung beendet den Abruf (F3 unverändert); die Prüfung auf
  verlorene Sitzung übergeht ein nicht auflösbares Ziel. 11 passed, volle Suite 5020 passed in 851 s.
- **Weitere Review-Runden:** ausstehend.
