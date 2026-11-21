# Notizen aus der Spec für die Arbeitspaket-Pläne

Status: draft 2026-10-27 · Herkunft: aus [spec.md](../spec.md) ausgelagert
(Spec-Review 2, Verhältnismäßigkeit). Das sind Umsetzungsdetails, keine
Garantien. Die Pläne unter `docs/plans/<AP>.md` übernehmen die Punkte von
hier und streichen sie dann. Verbindlich bleiben [spec.md](../spec.md) und
[request-policy.md](../request-policy.md). **[V]** = Vermutung.

## 1. Adapter (AP B, C, D, F)

### PANDA

Offline umgesetzt und mit konkreten Testnachweisen in [AP B](AP-B.md) §10 dokumentiert.
Die folgenden Belege bleiben die Herkunft der Parserstruktur; der Live-Abgleich gehört AP F.

- Login: GET `login/index.php` → `logintoken` aus dem Formular → POST mit
  `username`, `password`, `logintoken` → Redirect auf
  `login/index.php?testsession=<id>` → Ziel `/my/` nicht abrufen. Danach
  `my/courses.php` laden und `sesskey` aus `M.cfg` lesen. Cookie
  `MoodleSessionupblms`, Session-Timeout 7200 s.
- Kursliste: `core_course_get_enrolled_courses_by_timeline_classification`.
  Beleg (Eintrag #78 der geschwärzten Kopie
  `.local/agents/har-redacted/announcements_.har`): Felder `id`, `shortname`,
  `fullname`, `idnumber`, `startdate`, `enddate`, `summary`, `viewurl`,
  `visible`, `hidden`, `coursecategory`. Geprüft wurde nur die
  Schlüsselstruktur; keine Werte zitiert.
- Struktur: `core_courseformat_get_state`. Beleg ist Eintrag #59 derselben
  Kopie: `section[]` mit `id`, `number`, `title`, `parentsectionid`,
  `cmlist`, `hassummary`, `visible`; `cm[]` mit `id`, `name`, `module`,
  `modname`, `sectionid`, `url`, `hasdelegatedsection`, `uservisible`.
  - **Den technischen Typ aus `module` lesen** (z. B. `assign`). `modname`
    ist der lokalisierte Anzeigename (beobachtet: „Datei“, „Aufgabe“).
  - `cm.url` zeigt auf `mod/<typ>/view.php?id=<cmid>`, auch bei Ressourcen.
    Eine `pluginfile`-URL steht nicht darin.
  - Unterabschnitte im Beleg: 16 Abschnitte mit `parentsectionid` und 16
    Aktivitäten mit `hasdelegatedsection`.
- Kursseite:
  - Abschnitte `li[data-for="section"]` (`data-id`, `data-number`),
    Aktivitäten `li[data-for="cmitem"]`, Labels `.activity-altcontent`.
  - Termine `[data-region="activity-dates"] > div`: Label `strong`, Wert
    Resttext. Die Labels unterscheiden sich je Sprache und Tempus.
  - Profilzeitzone aus `M.cfg.usertimezone`.
- Ressource: `mod/resource/view.php?id=<cmid>` → 303 auf `pluginfile` (PDF)
  oder 200-HTML mit `<video><source src>` bzw. `a.mediafallbacklink` (MP4).
  `redirect=1` ohne Redirect-Folgen ist ungeprüft (O9).
- Forum: `mod/forum/view.php?id=<cmid>&p=<n>` liefert die Diskussions-IDs,
  bis keine weitere Seite verlinkt ist. Die Beiträge kommen über
  `mod_forum_get_discussion_posts` (AJAX, `ajax => true`). Vorher läuft die
  Präferenzprüfung aus request-policy.md §3.2.
- Kalender: P8 → P9 (`export=Export`) → 303 auf P10 → ICS. Danach
  `core_calendar_get_calendar_monthly_view` je Monat, alle in einem Batch.
  - Join: ICS-`UID` vor dem `@` = Event-`id`.
  - Die Monatsansicht liefert `eventtype`, `modulename`, `instance`, `url`
    (cmid) und `course.id` [V: nur aus Code und Kalender-HTML, nicht im HAR].
- ViMP: `mod/vimp/view.php` → Iframe `media/embed` → `media/playercomm`
  (`action=mediaview`) → `getMedium/<key>.mp4` (206). `getMedium` liefert
  `Last-Modified` und `Content-Range`, aber keinen `ETag`.
- Vorab-Prüfung (request-policy.md §3.4):
  - Nach `core_courseformat_get_state` wählt der Lauf alle `quiz`- und `assign`-cmids
    (Typ aus `module`). Er sendet einen Batch `core_course_check_updates` mit
    `tocheck=[{contextlevel:"module", id:<cmid>, since:0}, …]` und
    `filter=["configuration"]`.
  - Antwort `instances[].updates[]` mit `name` (`grades`, `attempts`, `submissions`,
    `userattempts`, `usergrades`, `usersubmissions`, `configuration`) und `itemids`.
    Ein Eintrag mit `warnings[].warningcode="nonuservisible"` zählt nicht als geprüft.
  - Die Rolle wird vor `course/view.php` entschieden. Zeigt die Kursseite trotzdem
    `form.editmode-switch-form`, bricht der Kurs ab: nichts schreiben, Bestand
    behalten, Log.
  - **Positiver Rollennachweis (Spec-Review 5, request-policy.md §3.4 R):** fehlende
    `user*`-Bereiche beweisen nichts. `core_course_check_updates` gibt Bereiche mit
    `updated=false` nicht aus (`course/externallib.php` Z. 3501), und `assign_check_updates_since`
    kehrt bei getrennten Gruppen ohne gemeinsame Mitglieder vor `usersubmissions`/`usergrades`
    zurück (`mod/assign/lib.php` Z. 1488–1495). Nachweis ist P13
    `grade/report/user/index.php?id=<course>`, einmal je Kurs vor `course/view.php`:
    - Mit `moodle/grade:viewall` (Lehrende, Tutoren mit Bewertungsrecht) rendert Moodle
      Z. 93–198: bei frischer Sitzung den Nullzustand `div.zero-state`
      (`templates/zero_state.mustache` Z. 27), bei fehlenden Studierenden eine Meldung, bei
      getrennten Gruppen den eigenen Bericht mit Nutzernavigation `div.user-navigation`
      (`templates/user_navigation.mustache` Z. 42, `index.php` Z. 193–194), dazu die
      Aktionsleiste mit Nutzerauswahl (`classes/output/action_bar.php` Z. 93–113).
    - Ohne `viewall` rendert Moodle nur den Zweig „Students will see just their own report“
      (Z. 199–209): Tabelle `table.user-grade` (`classes/report/user.php` Z. 1076), keine
      Nutzerauswahl und keine Nutzernavigation.
    - Studierend heißt: `table.user-grade` vorhanden, `div.zero-state` und
      `div.user-navigation` fehlen, dazu weder `user*`-Bereiche noch Bearbeiten-Schalter.
      Jede andere Antwort (Fehler, Zugriff verweigert, z. B. bei `showgrades = 0`,
      `index.php` Z. 61–75) bedeutet „unklar“.
    - Grenze: Eine Rolle ohne `grade:viewall`, ohne Bewertungs- und ohne Bearbeitungsrecht
      sieht wie Studierende aus und gilt als studierend; sie hat dann auch nur deren Sicht.
    - Nebenwirkungen von P13 auch bei Lehrenden: Neuberechnung (D43), Log, `$SESSION`.
- Tests (D36/D37), Belege in `.local/agents/samples/html/` („Exercise 01“, „Exercise 02“,
  „Überprüfung des Testversuchs“) und in der geschwärzten Kopie
  `.local/agents/har-redacted/ueberpruefung.har` (P5 `quiz` → AJAX `get_state` → P12).
  Derzeit wird nichts davon abgerufen (D42, O17); die Struktur gilt für später.
  - Exportumfang je Versuch mit Review-Link (aus spec.md §3.2): ein Abruf mit `showall=1`,
    `review__a<attemptid>.md` mit Fragen, eigenen Antworten, Ergebnis, Punkten, Feedback,
    richtiger Antwort und Medien; YouTube-Embeds über `yt-dlp` (D32).
  - Testseite: `table.quizreviewsummary` (Status, Begonnen, Abgeschlossen, Dauer, Punkte,
    Bewertung), Review-Link `mod/quiz/review.php?attempt=<n>&cmid=<n>`,
    `.noreviewmessage`, Formular an `startattempt.php`, das nie gesendet wird.
  - Review: `showall=1` lädt alle Slots (`review.php` Z. 87–91, 120–123). Die Seite trägt
    dann `allquestionsononepage`. Je Frage `.que.<qtype>` (beobachtet `shortanswer`,
    `multichoice`, `description`), `.info .state`, `.info .grade`, `.qtext`,
    Antwortfelder, `.outcome .feedback`, `.rightanswer`.
  - Felder je Fragetyp nur prüfen, wo sie vorhanden sind: Der Beleg hat 28 Fragenblöcke,
    aber nur 23 Blöcke mit Bewertung und Feedback (`description` hat keine).
  - Medien: nur tatsächlich gefundene, policykonforme `pluginfile`-Links laden. Iframes
    `www.youtube.com/embed/<id>` je Video-ID nur einmal über `yt-dlp` laden (im Beleg
    zwei Iframes desselben Videos) und im Markdown durch einen Link auf die lokale Datei
    ersetzen.
- Assignments (D39, D43, D46, D47), Beleg „Sheet 1“ (unbewertet). Die Aufgabenseite nur bei
  leerem `grades` und positivem Rollennachweis; der leere Abgabedatensatz, den sie anlegt,
  auch bei Gruppenabgabe, ist erlaubt (N-59, N-60).
  - `table.submissionstatustable` bzw. `submissionsummarytable` mit Abgabestatus,
    Bewertungsstatus (`submissionnotgraded`), Verbleibende Zeit, Zuletzt geändert und
    Abgabekommentaren; `.fileuploadsubmission` für die eigene Datei. Ein Datei-Link fehlt
    im Beleg (O13).
  - Die Abgabekommentare lädt der Browser per POST auf `comment/comment_ajax.php`
    (`action=get`, mit `sesskey`). Verboten, also nicht exportiert (D40).
  - Bewertungsübersicht: `grade/report/user/index.php?id=<course>`.
    Feedback-Text kommt aus `grade_grades.feedback` (`format_text`, Spalte nur bei
    `report_user_showfeedback`, O18), Bilder unter `grade/feedback`. PDF-Widgets rendert
    die Übersicht nicht (`grade/report/user/classes/report/user.php` Z. 869–892).
    Zeilenzuordnung über den Link der Zeile auf `mod/assign/view.php?id=<cmid>`.
    Unbekannte Struktur → Bereich unvollständig, vorhandene Exporte bleiben.
- Großer Kurs (Beleg `Kurs_ L.079.05800 …`): 78 `resource`, 24 `vimp`, 18 `assign`,
  4 `forum`, 2 `folder`, 2 `url`, keine neuen Modultypen. Gut als Last- und
  Fixture-Fall für Requestzahl und Laufzeit.

### PAUL

Umsetzung und Offline-Matrix: [AP D](AP-D.md), `panda_sync.sources.paul`. Die offenen
Login-/Exportfakten bleiben AP F; leere unbelegte Prüfungslisten sind unvollständig.

- Login: A1 (feste `authorize`-URL) → 302 auf A2 → Formular mit
  `__RequestVerificationToken` → A3 → A4 → C1 `LOGINCHECK` (setzt `cnsc`,
  `refresh`-Header) → C2 `STARTPAGE_DISPATCH` → JS-Redirect auf `MLSSTART`.
  Die Session-Nummer steht in `ARGUMENTS=-N(\d{15})` oder in `#sessionId`.
- Stundenplan: C4 → C5 mit `month=Y<jjjj>M<mm>` → Link
  `a.img_arrowRight[href*=filetransfer.exe]` → C7.
  - ICS: UTF-16LE ohne BOM, `VTIMEZONE` `CampusNetZeit`, Felder `DTSTART`,
    `DTEND`, `LOCATION`, `UID`, `SUMMARY`.
  - Der Dateiname in `Content-Disposition` ist die Session-Nummer und wird
    nie verwendet.
- Prüfungen: C3, `table.nb.list > tbody`.
  - `tr.tbsubhead.level02` = LV-Nummer und Titel; `tr.tbdata` = Prüfung
    (`td[2]` Bezeichnung, `td[3]` Datum).
  - Semesterwechsel über `-N<Semester-ID>` aus `select#semester`.
- Die Version steht im HTML-Kommentar (`version: 14.10.008`, seit etwa 2026-11-10
  `15.00.007`); weicht sie von den geprüften Versionen (`KNOWN_VERSIONS` in
  `paul_pages.py`, D569) ab, als Warnung melden.
- Datum `k.Terminbuchung` (keine Terminbuchung) bleibt `unknown` mit `raw_text`, ohne
  Warnung; nur ein sonst unlesbares Datum warnt `paul_date_unknown` (D570).

### Uni-Web

- W1: `table.contenttable`. Semesterkopf `<strong>Wintersemester …</strong>`
  bzw. `Vorschau …`; Zeilen `Semester`, `Vorlesungszeit*` und
  `Vorlesungsfreie Zeit (Weihnachten)`; Trennzeichen `–` und `-`.
- W2: Änderungserkennung über den Text der Accordion-Panels 4 und 5. Die
  Panels über den Button-Text finden, nicht über `#c957899`.

## 2. Pfade (AP A)

Übernommen in [AP-A.md](AP-A.md) §2.4 und umgesetzt in `src/panda_sync/storage/paths.py`.

## 3. Downloads und Wiederaufnahme (AP E)

Übernommen in [AP-E.md](AP-E.md) §2.3–2.6 und umgesetzt in `src/panda_sync/media/`,
`src/panda_sync/net/ytdlp.py` und `src/panda_sync/net/subprocesses.py`.

- Wiederaufnahme nur mit starkem `ETag` (kein `W/`) per
  `Range: bytes=<n>-`.
  - Gültig ist nur 206 mit gleichem `ETag` und
    `Content-Range: bytes <n>-<m>/<gesamt>` mit gleichem `<n>` und gleicher
    Gesamtgröße.
  - 200 → Teildatei verwerfen, die Antwort als vollständigen Download nehmen.
  - Jede andere Abweichung oder 416 → ohne `Range` neu beginnen.
- Ohne `ETag` keine Wiederaufnahme (ViMP). Teilzustand und kompletter Quellcache sind zusätzlich
  an eine Quellidentität gebunden; gleiche Validatoren verschiedener Ressourcen genügen nicht.
  Die genaue Digest-Semantik und State-Allowlist stehen in [AP-E.md](AP-E.md) §2.3.
- Am Ende die Größe gegen `Content-Range` prüfen, sofern bekannt; erst dann an
  den Zielort verschieben.
- `If-None-Match`, `If-Range` und `HEAD` sind ungetestet (O8).
- Video: `libx264`, `-crf 27`, `-preset veryslow`. Audio kopieren, wenn es
  alle ausgegebenen Tonspuren nachweislich AAC sind, sonst AAC 128 kbit/s. `ffmpeg` mit `-protocol_whitelist file`; Ausgabe maximal
  1280×720 ohne Hochskalieren (D56), MP4 mit `faststart` über einen geprüften memfd.
- `yt-dlp` als Bibliothek mit eigenem Request-Handler, damit jeder Request
  vor dem Senden geprüft wird. Offline mit der gepinnten Version und synthetischem Replay
  nachgewiesen (S5); echter Verkehr bleibt O12 in F. Keine Cookie-Optionen.

## 4. Log- und State-Schema (AP A)

Übernommen in [AP-A.md](AP-A.md) §2.3 und umgesetzt in `src/panda_sync/output/log.py`
(Positivliste) und `src/panda_sync/storage/state.py`.

## 5. Testfälle (AP A bis E; Fixtures `tests/fixtures/`, lokaler Mock)

| Nr. | Prüft | Eingabe | Erwartung |
|---|---|---|---|
| T-01 | Policy | je Regel ein gültiger und mehrere ungültige Requests (fremder Host, Methode, Pfad, unbekannter, doppelter oder fehlender Parameter, Query-Body-Konflikt, `sesskey` im GET, `mode` oder `o` im Forum, Label-Trick `evilgooglevideo.com`) | gültige erreichen den Mock, ungültige nie |
| T-02 | Redirects | 301/302/303/307/308 auf erlaubte und unerlaubte Ziele, Fremdhost, `refresh`-Header, Kette > 5 | unerlaubtes Ziel nicht abgerufen |
| T-03 | Batch | erlaubte und unerlaubte Funktion gemischt, falsche `args`, doppelter `index` | nicht gesendet |
| T-04 | Präferenzprüfung | `forum_useexperimentalui` 1; `forum_displaymode` 4; beide unkritisch | P6 nur im letzten Fall; sonst Bereich unvollständig, Exit 1 |
| T-05 | Secrets | synthetische Secrets aller Arten, auch in `Content-Disposition`, Fehlerantworten, Timeouts, Ausnahmen, Unterprozess-Ausgaben und als Links in Kurstexten (PANDA mit `sesskey`, ViMP mit `key`, PAUL mit `ARGUMENTS=-N…`) | kein Treffer roh, URL-, Base64-, Hex- oder HTML-kodiert in Logs, State, Ablage (auch Markdown), Temp, stdout/stderr und Dateinamen |
| T-06 | Struktur | Kursseiten-Fixtures (16 Unterabschnitte, verborgener Abschnitt), `get_state` mit lokalisiertem `modname` | Ordnerbaum nach spec.md §4; Typ aus `module` |
| T-07 | Seiten | Ordner, Assignment, Quiz, Forum mit zwei Seiten, Diskussionsbeiträge per AJAX, Ressource 303 und 200, ViMP | vollständige Inhalte; beide Forumseiten gelesen |
| T-08 | YouTube | synthetischer Replay-Mock der festen `yt-dlp`-Version (Watch-Seite, Player-API, `videoplayback`-Spuren aus einem synthetischen Clip); dazu Varianten mit Cookie-Forderung, Umleitung auf Fremdhost, Manifesten und wechselndem Validator; echter Verkehr nach O12 im Live-Check | vollständiger Download eines abspielbaren Videos; alle Requests unter Y1–Y3; Varianten abgelehnt bzw. ohne gemischte Versionen |
| T-09 | Termine; offline umgesetzt in [AP C](AP-C.md) | ICS mit Terminen in 1 und in 300 Tagen; Monatsansichten | jedes ICS-Event mit `typ` und `aktivitaet` angereichert; ein nicht zuordenbares Event bekommt `typ: sonstiges` und `zuordnung: offen` |
| T-10 | Abdeckung; offline umgesetzt in [AP C](AP-C.md) | Lauf am 1.11.; ein Termin am 2.11. wird erst danach angelegt; nächster Lauf am 8.11.; Ausfall von 21 Tagen; Erstlauf | November erneut gelesen, Termin erfasst; nichts außerhalb gelesener Intervalle gelöscht |
| T-11 | Zeit; PANDA-Teil offline umgesetzt in [AP C](AP-C.md), PAUL-Teil in AP D | UTC, `CampusNetZeit`, Profilzeitzone ≠ Berlin, 25.10.2026 02:30, 28.03.2027 02:30, `k.Terminbuchung`, `00:01-23:59` | Ergebnisse nach spec.md §4.3 |
| T-12 | PAUL | `EXAMREGISTRATION`, ICS UTF-16LE mit `LOCATION` | Prüfungen und Sitzungen mit `ort`; IDs nach spec.md §4.2 |
| T-13 | Regeln | Termintabelle, Regeldatei; Phasenbeginn an Samstag und an Feiertag; KW; Prüfung am 09.02.2027 | WS 26/27 ergibt die Beispieldaten; Prüfungsabmeldung als `datum` 2027-02-07 mit `vorbehalt: stichtag-unklar`, ohne Uhrzeit |
| T-14 | Pfade | Umbenennung, Umsortierung, Verschieben, Semesterwechsel, Kollision | verschoben statt neu geladen |
| T-15 | Abgaben | neues Assignment, umbenannter und gelöschter Kurs | Ordner einmal angelegt, nie verändert |
| T-16 | Integrität | zweiter Lauf, neuer `ETag`, lokale Datei geändert oder gelöscht | kein unnötiger Download; Datei wiederhergestellt |
| T-17 | Wiederaufnahme | 206 passend; anderer `ETag`; 200; falsches `Content-Range`; kein `ETag` | nach §3 dieser Datei |
| T-18 | Löschen, Health | Timeout, Login-Seite statt Inhalt, Einbruch um 60 %, Nullbestand erkannt und nicht erkannt, Erstlauf | kein Datenverlust; Exit-Codes nach spec.md §6 |
| T-19 | Semester | Kürzel, `startdate`, fehlendes Datum, `inprogress`-Langzeitkurs (Override und `behalten_bis` entfallen, D213) | Entscheidung nach spec.md §5.4 |
| T-20 | Video | kurzes MP4 | H.264, x264-Parameter CRF 27 und `veryslow`; `ffmpeg` ohne Netzwerk |
| T-21 | Rolle | `check_updates`-Antworten in echter AJAX-Formatierung (leere Bereiche unterdrückt, getrennte Gruppen); Tutor ohne Abgaben und ohne Bearbeiten-Schalter; P13 im Studierenden-, Nullzustands-, Gruppen- und Fehlerzweig; Kursseite mit Bearbeiten-Schalter | nur der Kurs mit positivem Nachweis (`table.user-grade` ohne `zero-state`/`user-navigation`) wird synchronisiert; der Tutor und alle anderen werden übersprungen, gemeldet und nicht gelöscht |
| T-22 | Tests gesperrt | Kurs mit bewertetem, geschlossenem Test | kein Request an `mod/quiz/view.php` oder `review.php`; Test nur mit Kursseitendaten und Terminen; ein vorhandenes Review bleibt |
| T-23 | Review-Parser (für später) | Review-Fixture mit 28 Fragen, YouTube-Iframes | Felder je Fragetyp nur, wo vorhanden (23 mit Bewertung); Video einmal über `yt-dlp`; kein `/embed/`, `log_event`, `pagead`, `GenerateIT`, kein POST, kein `lang` |
| T-24 | Assignments (D39, D43, D46, D47) | Kurs mit Einzel- und Gruppen-Assignments, `grades` leer bzw. gesetzt | `view.php` nur bei leerem `grades`, auch bei Gruppenabgabe; danach nur P13 mit `id`; nie `assignfeedback_*`, `grade/report/overview`, `userview`; vorhandene Exporte bleiben |
| T-24b | Erhalt | vorhandene Exporte (Review, Bewertung, Feedback, Medien); Quelle zeigt sie nicht mehr bzw. Neubewertung; danach Kurslöschung | bleiben bzw. werden überschrieben; Statusaktualisierung entfernt keine erhaltenen Felder; mit dem Kurs gelöscht |
| T-24c | D35 | P2-Antwort mit Seite zum Passwortwechsel bzw. mit Ablaufwarnung | Erkennung direkt in der P2-Antwort, kein Folgerequest, Exit 1, „Passwort abgelaufen“; bei der Warnung läuft der Lauf weiter |
| T-25 | `lang` | Links mit `lang=en` auf Test-, Review- und Kursseiten | nie aufgerufen; Policy lehnt `lang` überall ab |
| T-26 | Regeln aus Policy §3.5 (D44) | Kurs mit `workshop`; P2 mit Fehlschlag | nie P5 `workshop`, Sperre mit Fund-Nummer im Log; nach gescheitertem P2 kein zweiter, Exit 1, `login_failed`; vorhandene Exporte bleiben |
| T-27 | D46-Abgrenzung (S2) | Mock-Antworten, die je einen Merker setzen würden: Menü-Cache-Merker (N-58), Cache, eigener und Gruppen-Abgabedatensatz, leer (N-59, N-60, D47); dagegen `forum_displaymode`, `userview`, Workshop-Phasenwechsel (N-27); dazu D35 | erlaubte Merker führen zu keinem Abbruch und stehen im Log; die verbotenen Fälle werden durch Policy oder Vorab-Prüfung nie ausgelöst; D35 bricht nach P2 ab |

## 6. Risiken (ausgelagert aus der Spec)

| Risiko | Folge | Gegenmaßnahme |
|---|---|---|
| HTML ändert sich durch ein Moodle- oder PAUL-Update | Parser liefern nichts oder Falsches | Health-Check vor dem Löschen, Fixtures je Seitentyp |
| Login ändert sich (MFA, Captcha) | Betrieb ohne Browser bricht | Fehler im Log; dann neue Intent |
| Policy zu weit oder Secrets in der Ausgabe | dauerhafte Änderung bzw. Account-Übernahme | Standard Ablehnen, Positivlisten, S1–S3, Review-Pflicht, Secret-Scan vor dem Commit |
| `yt-dlp`-Update ändert Endpunkte | YouTube-Videos fehlen | feste Version, S5 vor jedem Update |
| Plattenplatz durch Videos | Server voll | Neukodierung (~150 MB je 90 min), Aufbewahrung je Semester |
| ViMP ändert Token oder Ablauf | Videos fehlen | Fehler je Video; der Rest des Laufs läuft weiter |
| Präferenz-Sperre greift beim Nutzer | Ankündigungen fehlen | Exit 1 mit Fehlercode; der Nutzer stellt die Forumsanzeige im Browser um |
| Neuer technischer Merker eines PANDA-Updates | keine Rückfrage nötig (D46), aber unbemerkt | im Log und in `docs/nebenwirkungen.md` notieren; Handlungen und Wirkungen auf andere bleiben verboten |

## 7. Regelmenge der Fristen-Seite (Stand 2026-10-27, Ausgangsstand für `config/deadline-rules.yaml`)

Gepflegte Regeldatei und Berechnung: [AP D](AP-D.md), `config/deadline-rules.yaml` und
`panda_sync.deadlines`; Uhrzeiten ausschließlich mit einem Beleg je Semester/Phase.

| Thema | Geltungsbereich | Inhalt laut Seite |
|---|---|---|
| LV-An- und -Abmeldung, Phasen 1 und 2 | allgemein | WS 15.08. 08:00 – 15.09. 23:59 und 01.10. 08:00 – 31.10. 23:59; SS 15.02. – 15.03. und 01.04. – 30.04.; Beginn an Sa, So oder Feiertag → nächster Werktag |
| LV-Abmeldung nach den Phasen | allgemein / Fakultät KW | bis 31.12. (WS) bzw. 30.06. (SS) / bis Semesterende |
| Prüfungsanmeldung, Phase 1 | allgemein / Fakultät KW | Beispiel WS 26/27: 22.10.26 00:01 – 26.11.26 23:59 / 22.10.26 08:00 – 13.01.27 23:59; KW im SS bis zum letzten Mittwoch im Juni (SS 2028: 28.06.) |
| Prüfungsanmeldung, Phase 2 | einzelne Lehreinheiten (u. a. Informatik, Mathematik) | Beispiel WS 26/27: 01.03.27 00:01 – 12.03.27 23:59 |
| Prüfungsabmeldung | allgemein | „bis zwei Tage vor dem Prüfungstermin“ (Stichtag offen, O11) |

Nicht modelliert: Abweichungen von WiWi und ZfS (nur verlinkt), implizite Prüfungsanmeldung bei
`M.184.*`/`M.IBS.*`, Hinweis für Erstsemester.

## 8. Felder von `termine.json` (aus spec.md §4.1)

Gemeinsames Modell, State-Kopie und Offline-Abgleich: [AP C](AP-C.md),
`panda_sync.events`. B liefert die Rohdaten; D nutzt dasselbe Modell für
PAUL, Uni-Web und Regeln. Der JSON-Leser lehnt unbekannte Felder und
inkonsistente Zeitzonen ab; Löschungen brauchen die Freigabe des Aufrufers.

| Feld | Pflicht | Bedeutung |
|---|---|---|
| `id` | ja | stabil, spec.md §4.2 |
| `quelle`, `herkunft` | ja | `panda`, `paul`, `uni-web`, `regeln`; beitragende Teilquellen, z. B. `panda-ics`, `panda-monatsansicht`, `panda-html` |
| `typ` | ja | z. B. `abgabe`, `oeffnet`, `schliesst`, `cutoff`, `start`, `pruefung`, `veranstaltung`, `anmeldung`, `abmeldung`, `vorlesungszeit`, `semester`, `sonstiges` |
| `titel` | ja | Anzeigetext der Quelle |
| `zeit` | ja | spec.md §4.3 |
| `verbindlich` | ja | `false` nur bei `regeln` |
| `vorbehalt`, `geltungsbereich` | nein | z. B. `stichtag-unklar`, `id-vorlaeufig`; bei Regeln z. B. `allgemein`, `fakultaet-kw` |
| `ort` | nein | Raum oder Ort laut Quelle (PAUL `LOCATION`) |
| `kurs`, `lv_nummer`, `aktivitaet` | nein | `courseid`, PAUL-LV-Nummer, `cmid` |
| `zuordnung` | ja | `sicher` (über IDs) oder `offen` |
| `bezug` | nein | `id` eines verwandten Termins oder einer Regel |
| `url` | nein | nur nach spec.md §7.1 |
| `abgerufen` | ja | letzter Abruf, der den Termin geliefert hat (UTC) |

## 9. Live-Checks für die Umsetzung (aus spec.md §9)

Herkunft der „an die Pläne“-Punkte aus Review 4: D35-Erkennung → T-24c; S6/E6 und
Fragetypen → T-23; Erhalt → T-24b; O13 (unbekannte Struktur unvollständig) → §1
Assignments; O14–O16 → §1 Medien und Kommentare.

Aus Review 5: Rollenfixtures mit echter AJAX-Formatierung (unterdrückte leere Bereiche,
Gruppenfilter) → T-21; D46 mit positiven Cache- bzw. Merker-Beispielen und negativen
Beispielen (wählbare Anzeige-Präferenz, gemeinsamer fachlicher Zustand) → T-27; S2 heißt
„keine unerlaubten Präferenzänderungen“, D35/D45/D46 in der Testmatrix → T-04, T-24c, T-27;
Exporterhaltung, Login-Abbruchregeln und vollständiger YouTube-Download unter der Policy →
T-24b, T-24c, T-26, T-08.

| Nr. | Frage | bis zur Klärung | Klärung |
|---|---|---|---|
| O8 | `ETag` = SHA-1 des Inhalts? `If-None-Match`, `If-Range`? | ungenutzt | Live-Check |
| O9 | Liefert `redirect=1` bei eingebetteten MP4 einen 303? | Datei-URL aus dem HTML | Live-Check |
| O10 | Hat das Login-Formular weitere Felder? | Abbruch mit Fehler, wenn ja | öffentliche Login-Seite als Fixture |
