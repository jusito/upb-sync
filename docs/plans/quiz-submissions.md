# Plan quiz-submissions: Test-Reviews und eigene Abgaben spiegeln (Paket 5)

Status: Entwurf 2026-11-04, Freigabe von Spec und Plan nach D71; D142, D143 und D145 provisorisch (Root-Annahmen,
nachträglich beim Nutzer zu bestätigen); Intent-Nachtrag wartet auf den Nutzer · Spec-Paket:
[quiz-submissions-spec](quiz-submissions-spec.md) · Grundlage: [intent.md](../intent.md) (Nachtrag Test-Reviews
und eigene Abgaben), [decisions.md](../decisions.md) D13, D33, D36–D40, D42, D46, D47, D68, D69, D70 und D140
(Nutzerentscheidungen), D141–D145 (Ausformungen und Annahmen dieses Plans), [spec.md](../spec.md) §3.2, §4, §7.1,
§7.3, §8 (S6, E18), §9, [request-policy.md](../request-policy.md) §2.1 P12, §3.1, §3.4 Q · setzt
[repo-layout](repo-layout.md) und [readability](readability.md) (Paket 4) voraus; unabhängig von
[calendar-sync](calendar-sync.md).

**Namensstand:** Alle Namen sind die Namen **nach repo-layout und Paket 4**. Code liegt in
`packages/core/src/upb_sync_core/` (Kern: `net/`, `output/`, `storage/`) und
`services/sync/src/upb_sync/` (u. a. `sources/panda/`); Tests nach repo-layout §8 im Member des geprüften Codes,
übergreifende unter `tests/`. Ablage und State wie readability §3–§7: Manifest in `state/state.json`
(`manifest.activities`, `manifest.submissions`), `my-submission/`, `instructions.md`, `grades.md`. Wo Paket 4
einen Modulnamen offenlässt (z. B. die Datei, die `instructions.md` rendert; Plan readability nennt
`output/views.py`), gilt der Name auf `main` zum Start dieser Umsetzung.

## 1. Ziel und Abgrenzung

**Ziel:** Der Nutzer liest auf seinen Geräten (Syncthing) zu jedem beendeten eigenen Testversuch das Review mit
seinen Antworten, Punkten, Feedback und, soweit PANDA sie zeigt, den richtigen Antworten (D140). Zu jedem
Assignment liegt seine eigene Abgabe vollständig in `my-submission/`, auch Online-Text und mehr als fünf Dateien,
und eine Kopie davon bleibt in `submissions/` auch nach der Kurslöschung (D13, D145). Kein Request ändert etwas auf
PANDA; ein laufender Versuch wird nie geöffnet (D70).

**Nicht in diesem Paket:**

- `grades.md` und die Bewertung in `instructions.md`: Paket 4 (D69 Punkt 6, readability §6.2, §6.5);
- Medien aus Reviews (Bilder, Dateien, Videos): nur Links (D143);
- Abgabekommentare, Feedback-Dateien, korrigierte PDFs (D39, D40);
- eine Liste der Versuche in der `instructions.md` des Tests;
- Änderungen an P11, P5 `assign` oder P7; neue Regel-IDs gibt es nicht (32 bleiben, `test_policy_rules.py`).

## 2. Annahmen

**Beobachtung** (Moodle-Code `MOODLE_405_STABLE` c0690bbc765, gelesen 2026-11-04 mit `git show`; Samples unter
`.local/agents/samples/`, nur geschwärzte Kopien; Code auf `main` 5f7baa7, nach Paket 3):

- B1 `mod/quiz/review.php`: Parameter `attempt`, `page`, `showall`, `cmid` (Z. 37–40). Bei eigenem, nicht beendetem
  Versuch `redirect($attemptobj->attempt_url())` (Z. 73–75), ohne `handle_if_time_expired()`; ist das Review nicht
  freigegeben, `back_to_view_page()` (Z. 77–79), also Umleitung auf `view.php` oder im Popup-Modus eine
  Schließseite (`classes/access_manager.php` Z. 528–536). Flags nur mit `savingflags` und `sesskey` (Z. 93–99).
  Am Ende das Ereignis `attempt_reviewed` (Z. 139). `redirect()` sendet 303 (`lib/weblib.php` Z. 2219).
- B2 `quiz_check_updates_since()` (`mod/quiz/lib.php` Z. 1864–1902) füllt `attempts` mit den IDs aller Versuche
  des Nutzers (`timemodified > since`), unabhängig vom Filter; der Filter wirkt nur in
  `course_check_module_updates_since()` (Z. 1868). Die Ausgabe enthält nur Bereiche mit `updated`
  (`course/externallib.php` Z. 3498–3513).
- B3 Was das Review zeigt, hängt vom Zeitpunkt ab (`quiz_attempt_state()`, `mod/quiz/locallib.php` Z. 1135–1145).
- B4 Review-Sample (`rwce-exercise01/…Überprüfung des Testversuchs…html`): `body#page-mod-quiz-review`,
  `table.quizreviewsummary` (Status, Begonnen, Abgeschlossen, Dauer, Punkte, Bewertung), 28 `div.que`, davon 5
  `description` ohne Bewertung, 12 `shortanswer`, 11 `multichoice`; je Frage `.info .qno`, `.info .state`,
  `.info .grade`, `.qtext`, `.answer` bzw. `.ablock` (Checkboxen `disabled`, gewählte mit `checked`; Textfeld
  `readonly` mit `value`), `.outcome .feedback`, `.rightanswer`. Alle Fragen stehen in einem `form` (POST an
  `review.php`) mit versteckten Feldern; zwei YouTube-Iframes. Die Versuchsnummer steht nicht auf der Seite.
- B5 Assignment (`mod/assign`): Die Abgabetabelle rendert je Plugin `.summary_<subtype>_<type>_<sid>` und bei
  Bedarf die Vollfassung in `.hidefull.full_<subtype>_<type>_<sid>` auf derselben Seite
  (`classes/output/renderer.php` Z. 1052–1121, Tabelle Z. 847–866). Online-Text in der Kurzfassung: 140 Zeichen
  (`locallib.php` Z. 3584–3586); Dateien: bis 5 in der Kurzfassung, sonst nur die Zahl
  (`submission/file/locallib.php` Z. 30, 370–381). Dateibäume tragen `div.fileuploadsubmission`, auch die
  Aufgabenanhänge (`renderer.php` Z. 1398; `locallib.php` Z. 5983 in `view_submission_page()`).
- B6 Sample „Sheet 1“ (`samples/html/…Sheet 1…html`, unbewertet, ohne Abgabe): Der einzige
  `.fileuploadsubmission` ist der Aufgabenanhang in `#intro.activity-description`; der Kommentarkasten heißt
  `summary_assignsubmission_comments_<sid>`. Der Code nimmt das erste `.fileuploadsubmission` des Hauptbereichs als
  eigene Abgabe (`sources/panda/activities.py` Z. 111–114 auf 5f7baa7); die Fixture `assign.html` hat dieselbe
  Struktur.
- B7 Ist P12 nicht mehr gesperrt, stünde es in `ALLOWED_REPLY_RULES` (`net/rules.py` Z. 447) und wäre damit Herkunft
  für P7; `start_ytdlp` akzeptiert jede Herkunft aus P1–P13 (`net/context.py` Z. 74, 206). Beides schließt §3 per
  Regel aus (D143).

**Vermutung** (offen, im Live-Check zu prüfen):

- V1 PANDA rendert Reviews und Abgabetabelle mit Theme Boost Union wie Moodle-Standard (Sample B4 bestätigt es für
  Reviews; für eine abgegebene Aufgabe gibt es kein Sample, O13).
- V2 Andere Fragetypen als die drei beobachteten haben dieselben Rahmenklassen (`.que`, `.qtext`, `.formulation`).

## 3. Request und Policy (D141; request-policy.md §2.1 P12, §3.1, §3.4 Q)

- `net/rules.py`: P12 ohne `blocked`; Bedingungen `_STUDENT`, Kursbindung und neue Bedingung
  `FromAttempts`: `attempt` und `cmid` stehen als Paar im Kontext, den die P11-Antwort desselben Laufs für diesen
  Kurs gefüllt hat. Ablehnung sonst mit `origin_missing`. Query-Schema bleibt `attempt`, `cmid`, `showall=1`.
- `net/context.py`: `remember_attempts(kurs, cmid, ids)` je Instanz aus einer gültigen P11-Antwort; eine Instanz
  mit Warnung wird nicht eingetragen (§4.1).
- **Keine Herkunft (QS-R3):** P12 zählt nicht als Herkunft. `net/rules.py`: `ALLOWED_REPLY_RULES` ohne P12 (eigene
  Konstante der ausgeschlossenen Regeln), damit P7 (`FromOrigin(None)`) keinen Link aus einer P12-Antwort lädt;
  `net/context.py`: `_PANDA_RULES` (Herkunft für `start_ytdlp`) ohne P12; V1 verlangt schon P5. Der Review-Pfad
  ruft `media_links` ohnehin nicht auf, die Regel greift aber unabhängig davon.
- 3xx auf P12: Der Client gibt die Antwort an den Aufrufer zurück und stellt keinen Folge-Request; der Aufrufer
  klassifiziert nur den Pfad des Ziels (`/mod/quiz/attempt.php` → `attempt_open`, `/mod/quiz/view.php` →
  `review_not_allowed`, `/login/index.php` → wie heute `session_lost`, sonst `redirect`) und loggt `level=info`, `step=quiz_review`, `ids=[cmid, attempt]`,
  `comparison=<klasse>`, nie `Location`.
- `blocked_d42` bleibt für P5 `quiz`; `BLOCKED_IDS` in `tests/helpers/policy_cases.py` ohne P12.

## 4. Reviews

### 4.1 Ablauf je Kurs

1. `role.py` liest aus der vorhandenen P11-Antwort zusätzlich `attempts.itemids` je `quiz`-cmid und legt sie je
   Instanz im Kontext ab (Kursbindung). Je angefragtem Test gilt genau ein Fall:
   - in `instances`: IDs eintragen (ohne Bereich `attempts`: keine Versuche, nichts zu tun);
   - in `warnings` (`item=module`, `itemid` = cmid, z. B. `nonuservisible`, `course/lib.php` Z. 3828–3835): kein
     P12 für diesen Test, `info` mit `comparison=attempts_skipped`; die übrigen Tests sind nicht betroffen;
   - weder noch: Der Test hat keinen geänderten Bereich und damit keine Versuche, weil Moodle Instanzen ohne
     Änderung weglässt (`course/externallib.php` Z. 3515); kein P12, `info` mit `comparison=attempts_none`, kein
     Fehler.
   Ist die Antwort ungültig (kein JSON-Objekt, Typfehler, doppelte oder fremde `id`): kein P12 im Kurs,
   `error=review_unknown` mit `comparison=attempts_unknown`, Kurs unvollständig. Die
   heutige A1-Logik für `assign` (Warnung → kein A1 im Kurs) bleibt unverändert.
2. Nur bei Rolle „studierend“: je Test, je Versuchs-ID aufsteigend, ein GET P12. Jeder Lauf lädt jedes Review
   (D142).
3. Antwort 200 mit `body#page-mod-quiz-review`, `table.quizreviewsummary` und mindestens einem `div.que` →
   Review lesen (§4.2). 3xx → §3. 200 mit der Schließseite des Popup-Modus (`body#page-mod-quiz-review` ohne
   `table.quizreviewsummary`, im Seitenskript der Aufruf `M.mod_quiz.secure_window.close`;
   `access_manager.php` Z. 530–532, `classes/output/renderer.php` Z. 694–713) → `review_not_allowed` (`info`,
   kein Fehler), vorhandenes Review bleibt. Alles andere (200 ohne diese Merkmale, z. B. Meta-Refresh-Seite, 4xx,
   5xx) → `review_unknown`, Kurs unvollständig (Exit 1), vorhandene Reviews bleiben. Login-Seite → wie heute
   `session_lost`. Netzfehler und `response_too_large` wie bei jeder Seite.

### 4.2 Lesen und Darstellen (D143)

Neues Modul `services/sync/src/upb_sync/sources/panda/reviews.py`: `read_review(soup) -> Review` mit
`summary` (Zeilen der Tabelle als Paare) und `questions` (je `div.que` in Reihenfolge: `number` aus `.qno` oder
leer, `state`, `grade`, `text`, `answer`, `feedback`, `right_answer`). Vor dem Lesen entfernt es `input[type=hidden]`,
`.questionflag`, `script`, `style`, `.accesshide`, `.sr-only`. Die Antwort wird vor der Markdown-Umwandlung in
Text übersetzt, weil `markdown()` `form` und `input` entfernt:

- Checkbox und Radio: `☑ <beschriftung>` bzw. `☐ <beschriftung>`, je Option eine Zeile;
- Textfeld: `value` als Code-Span; `textarea`: Inhalt als Codeblock; `select`: gewählte Option;
- unbekannte Formen: Text von `.formulation` ohne `.qtext` (Fallback, V2).

Die Darstellung liegt beim Renderer von Paket 4 (deutsche Beschriftungen, D89):

```markdown
# <Testname> – Versuch <k>

Test · [In PANDA öffnen](https://panda.uni-paderborn.de/mod/quiz/view.php?id=<cmid>)

## Zusammenfassung

- Status: Beendet
- Begonnen: …
- Bewertung: …

## Frage 1 · Richtig · Erreichte Punkte 5,00 von 5,00

<Fragetext>

**Antwort:**

☐ Confidentiality
☑ Integrity

**Feedback:** …

**Richtige Antwort:** …
```

- Fragen ohne Nummer (`description`) werden `## Information` ohne Status und Punkte.
- Jeder Link nach spec §7.1 (`markdown()` und `links.canonical`); der Review-Link selbst würde zu „[Link entfernt]“
  und erscheint nicht; „In PANDA öffnen“ zeigt auf die Testseite (kanonisch).
- Schreiben wie `instructions.md`: nur bei geändertem Inhalt (bytegleich → keine Schreiboperation), Secretprüfung
  wie jede erzeugte Datei; die Leer-Regel (D86) greift nicht, weil die Zusammenfassung Inhalt ist.

### 4.3 Name und Manifest

- `manifest.reviews.<attemptid>` = `{"course", "cmid", "number", "path"}`; Schema-Erweiterung in
  `storage/manifest.py` (Paket 4), State-Version bleibt 2.
- `number` beim ersten Schreiben: Position der ID unter den Versuchs-IDs des Tests in diesem Lauf (aufsteigend, ab
  1); ist sie für diesen Test im Manifest schon belegt, die nächste freie. Danach unverändert.
- Pfad: `<aktivitätsordner>/review-<number>.md`. Reserviert im Aktivitätsordner (readability §5.3): `review-<n>.md`
  für jedes `n` statt `review__a<n>.md`; in `my-submission/`: `online-text.md`.
- Umzug des Aktivitätsordners (readability §5.5, RD5) trägt `reviews.*.path` mit nach.
- Erhalt (D40): Ein Review, dessen Versuch fehlt oder das umgeleitet wird, bleibt; Einträge und Dateien
  verschwinden nur mit dem Kurs (spec §5.4).

## 5. Eigene Abgabe (D144) und Sicherung (D145)

### 5.1 Lesen

`activities.py` liest die eigene Abgabe nur innerhalb von `.submissionstatustable`:

- Dateien: Links in `[class*="summary_assignsubmission_file_"]` und `[class*="full_assignsubmission_file_"]`,
  dedupliziert; Ziel `my-submission/`.
- Online-Text: `[class*="full_assignsubmission_onlinetext_"]`, sonst `[class*="summary_assignsubmission_onlinetext_"]`;
  ohne `.expandsummaryicon`-Links. Text → `my-submission/online-text.md` (Überschrift „Online-Text – <Aktivität>“);
  eingebettete `pluginfile`-Links (`assignsubmission_onlinetext`) über `media_links` nach `my-submission/`.
- `summary_assignsubmission_comments_*` und andere Plugins: nie.
- `submission_unknown` wie heute nur für die Datei-Felder: Ein Datei-Feld mit Links, aus denen kein erlaubter
  `pluginfile`-Link wird. Der Online-Text darf beliebige Links enthalten; externe Links bleiben Links nach spec
  §7.1, nur eingebettete `pluginfile`-Dateien werden geladen. Keine Abgabe → kein `my-submission/`, kein
  `online-text.md`.

### 5.2 Kopie nach `submissions/`

Nach dem Schreiben eines vollständig gelesenen Kurses, je `assign` mit Eintrag `manifest.submissions.<cmid>`:
für jede bestätigte Datei in `my-submission/` (SHA-256 aus `state/`) und für `online-text.md`:

1. Kandidaten `<name>`, `<stamm> (2)<endung>`, `(3)` … (Namen nach D81, gekürzt nach D90).
2. Existiert ein Kandidat als Datei mit gleichem SHA-256 → fertig. Existiert er (Datei mit anderem Inhalt oder
   Nicht-Datei) → nächster Kandidat. Fehlt er → kopieren: `.tmp-copy-*` im Zielordner schreiben, `fsync`,
   `renameat2(RENAME_NOREPLACE)`; scheitert das mit `EEXIST`, nächster Kandidat. Löscht der Nutzer eine Kopie,
   entsteht sie im nächsten Lauf neu (Kosten von D145 A).
3. Neue Methode `Storage.add_submission_copy(folder, name, source)` ist der einzige Schreibweg in
   `submissions/` neben `submission_dir`; jede andere Schreib-, Umbenenn- oder Löschoperation dort bleibt
   `submissions_protected`. Übrig gebliebene `.tmp-copy-*` entfernt der nächste Lauf: nur reguläre Dateien mit
   genau diesem Präfix in Abgabeordnern aus `manifest.submissions`, die einzige Löschung unter `submissions/`
   (spec §4).

Kein State-Eintrag je Kopie: Ob kopiert ist, entscheidet der Inhalt der Platte (einfachste Form, D145).

## 6. Log und Fehlercodes

- Neuer Code `review_unknown` (Gruppe „PANDA“); spec §7.3 bekommt ihn in Schritt 7, Zahl im Titel +1 (EC4).
- Neue `comparison`-Werte nach dem Muster von Paket 3 (Plan ops-diagnostics §4.3, §4.5: absichtliche
  Überspringungen als `info` ohne `error`, Grund in `comparison`; Werte erfüllen das Bezeichnermuster, eine feste
  Werteliste gibt es nicht): `attempt_open`, `review_not_allowed`, `redirect`, `attempts_skipped`, `attempts_none`,
  `attempts_unknown`.
- Der Eintrag für P5 `quiz` aus Paket 3 bleibt (`step=activity_skipped`, `comparison=blocked_d42`, ops-diagnostics
  §4.5): Die Testseite wird weiter nie abgerufen; Reviews loggen getrennt unter `step=quiz_review`.
- `step`-Werte `quiz_review`, `submission_copy`; `metric=reviews_written`, `metric=submission_copies` je Kurs.

## 7. Fixtures

- `quiz_review.html`: aus der Struktur von B4 (Klassen, Formular, versteckte Felder, Iframe), alle Texte,
  Antworten, Punkte, IDs und Kursdaten erfunden, mit je einer Frage `multichoice` (zwei gewählt),
  `shortanswer`, `description`, einer unbekannten Form und einem synthetischen `sesskey`; < 64 KiB, Eintrag in
  `herkunft.json` (Fixture-Vertrag `test_fixtures_clean.py`). Keine echten Antworten oder Kursinhalte im Repo (D29).
- `assign_submitted.html`: nach `renderer.php` (B5) gebaut, weil kein Sample existiert (O13): Aufgabenanhang im
  Intro, 6 eigene Dateien (Kurzfassung nur Zahl, Vollfassung verborgen), Online-Text > 140 Zeichen mit einem
  eingebetteten Bild, Kommentarkasten.

## 8. Tests (Pflicht → Test, Test zuerst)

| # | Pflicht | Ort | Nachweis |
|---|---|---|---|
| QS1 | P12 erlaubt | `net/test_policy_rules.py`, `helpers/policy_cases.py` | `attempt` aus P11 desselben Laufs, gleicher Kurs und `cmid`, Rolle „studierend“, genau drei Parameter → erlaubt |
| QS2 | P12 abgelehnt | wie QS1 | ID nicht aus P11, andere `cmid`, anderer Kurs, vor der Rolle, ohne `showall`, mit `page`, `sesskey`, `savingflags`, `lang`, doppeltem `attempt`, POST → abgelehnt mit passendem Code; P5 `quiz` weiter `blocked_d42`; `attempt.php`, `startattempt.php`, `summary.php`, `processattempt.php` → `policy_no_rule`; ein `pluginfile`-Link, dessen einzige Herkunft eine P12-Antwort ist → P7 abgelehnt (`origin_missing`); `start_ytdlp` für ein YouTube-Video, dessen einzige Herkunft P12 ist → abgelehnt |
| QS3 | Umleitung ist Ende | `sources/panda/test_reviews.py` (Mock) | 303 auf `attempt.php`, auf `view.php` und auf einen anderen Pfad → genau ein Request an den Mock, `info` mit `attempt_open`/`review_not_allowed`/`redirect`, kein `error`, kein `Location` im Log, vorhandenes Review bytegleich, Exit 0; 303 auf `/login/index.php` → `session_lost` wie bei jeder Seite, kein Folge-Request; 200 mit Popup-Schließseite → `review_not_allowed`, kein Fehler |
| QS4 | Versuchs-IDs je Instanz | `sources/panda/test_role.py`, `sources/panda/test_run_panda.py` | `attempts.itemids` je cmid im Kontext; zwei Tests, einer mit Warnung `nonuservisible` → nur dieser ohne P12 (`attempts_skipped`, `info`), der andere mit Reviews, Kurs vollständig; Test fehlt in `instances` und `warnings` → kein P12 (`attempts_none`, `info`), Kurs vollständig; Antwort kaputt → kein P12 im Kurs, `review_unknown`/`attempts_unknown`, Kurs unvollständig |
| QS5 | Review-Inhalt | `sources/panda/test_reviews.py`, Renderer-Test aus Paket 4 | aus `quiz_review.html`: Zusammenfassung, Fragen in Reihenfolge, `☑`/`☐`, Textantwort, Feedback, richtige Antwort, `description` als „Information“, Fallback; kein `sesskey`, kein Formularfeld, YouTube als Link, kein P7- und kein Y-Request |
| QS6 | unbekannte Antwort | `sources/panda/test_reviews.py` | 200 ohne Merkmale, Meta-Refresh-Seite, 403, 500 → `review_unknown`, Kurs unvollständig, Exit 1, vorhandene Reviews bleiben; Login-Seite → `session_lost` |
| QS7 | Nummer und Manifest | `sources/panda/test_writing.py`, `storage/test_manifest.py` | drei Versuche → `review-1.md` … `review-3.md`; zweiter Lauf ohne Versuch 1 → Namen gleich, `review-1.md` bleibt; neuer Versuch → nächste freie Nummer; Umbenennung des Tests verschiebt die Reviews ohne Request zusätzlich zu P12; Schema mit `reviews`, unbekannte Schlüssel → `ValueError` |
| QS8 | jeder Lauf neu | `sources/panda/test_run_panda.py` | zweiter Lauf: je Versuch ein P12; geänderter Inhalt überschreibt, gleicher Inhalt → mtime gleich |
| QS9 | Erhalt | `sources/panda/test_run_panda.py` | Versuch fehlt in P11 oder Umleitung → Datei bleibt; Kurslöschung nach §5.4 → Reviews weg, `manifest.reviews` des Kurses weg |
| QS10 | eigene Abgabe | `sources/panda/test_assign.py` | Sample-Struktur „Sheet 1“: Aufgabenanhang nie unter `my-submission/` (Regression B6); `assign_submitted.html`: 6 Dateien, `online-text.md` vollständig > 140 Zeichen, Bild nach `my-submission/`, kein Kommentar; Online-Text nur mit externen Links → `online-text.md` mit den Links, kein `submission_unknown`; Datei-Feld mit einem Link, der kein erlaubter `pluginfile`-Link ist → `submission_unknown`; ohne Abgabe kein `my-submission/` |
| QS11 | Sicherung | `storage/test_storage.py`, `sources/panda/test_writing.py` | Kopie angelegt; gleicher SHA → keine Operation; Nutzerdatei gleichen Namens mit anderem Inhalt bleibt bytegleich, Kopie als `(2)`; `RENAME_NOREPLACE`-Konflikt → nächster Name; ohne Manifest-Eintrag keine Kopie; Kurslöschung → Kopien bleiben; jede andere Operation in `submissions/` → `submissions_protected`; Abbruch nach `.tmp-copy-*` → nächster Lauf räumt nur diese auf |
| QS12 | Namen und Pfade | `storage/test_paths.py`, `test_storage_golden.py` | `review-<n>.md` und `online-text.md` reserviert; Pfadgrenzen D90; Snapshot mit Review und Abgabe |
| QS13 | Verträge | `tests/test_contract_docs.py`, `output/test_log.py` | `review_unknown` im Katalog von spec §7.3; neue `comparison`-Werte erfüllen das Bezeichnermuster der Positivliste; `check-contracts` 0 |
| QS14 | Secrets | `sources/panda/test_reviews.py`, `secret`-Tests | synthetisches Secret in Review-Seite (Formularfeld, Link-Query, Text) erscheint in keiner Ausgabe (Ablage, Log, `state/`), auch nicht kodiert |

## 9. Schritte (Test zuerst; je Schritt ein Conventional Commit)

| # | Schritt | Prüfung → erwartet |
|---|---|---|
| 0 | Dieses Doku-Delta (Paket `quiz-submissions-spec`) → unabhängiges Review (Codex, sonst D71-Ersatz) → Freigabe nach D71. Die Umsetzung startet mit den provisorischen Annahmen D142, D143 und D145; der Root legt sie dem Nutzer nachträglich zur Bestätigung vor (Nutzer 2026-11-04, Zitat bei D142) und nennt sie im Abschluss; der Intent-Nachtrag wartet auf die Freigabe des Nutzers | Review ohne high/critical; `git diff --check` sauber |
| 1 | `feat(net): allow quiz reviews for attempts from check_updates` (§3; QS1, QS2) | `uv run pytest packages/core/tests/net $(git ls-files '*/test_policy_rules.py') -q` grün; der Ausdruck nimmt den Doku-Abgleich der Policy mit, wo repo-layout ihn auch ablegt (B15) |
| 2 | `feat(panda): collect attempt ids from check_updates` (§4.1 Punkt 1; QS4) | `uv run pytest services/sync/tests/sources/panda/test_role.py -q` grün |
| 3 | `feat(panda): read quiz reviews without following redirects` (§4.1, §4.2; QS3, QS5, QS6, QS14) | `uv run pytest services/sync/tests/sources/panda -q` grün |
| 4 | `feat(storage): write numbered review files and record them in the manifest` (§4.3; QS7–QS9, QS12) | `uv run pytest services/sync/tests packages/core/tests/storage -q` grün |
| 5 | `fix(panda): read the own submission only from the submission plugins` (§5.1; QS10) | `uv run pytest services/sync/tests/sources/panda/test_assign.py -q` grün |
| 6 | `feat(storage): copy own submissions into submissions/ without overwriting` (§5.2; QS11) | `uv run pytest packages/core/tests/storage services/sync/tests -q` grün |
| 7 | `docs: list review_unknown and describe reviews and submission copies` (spec §7.3 Katalog, Hinweis in §3.2 entfällt, README Ablage; QS13) | `uv run pytest tests/test_contract_docs.py -q` grün; `check-contracts` 0 |
| 8 | Abnahme: volle Suite, Docker-Abnahme, unabhängiges Codereview (D71) | §11 |

## 10. Risiken

| # | Risiko | Gegenmaßnahme |
|---|---|---|
| R1 | Eine Umleitung würde doch verfolgt und `attempt.php` öffnet bzw. beendet einen Versuch | P12-Antworten verlassen den Client nie als Folge-Request; QS3 zählt die Requests am Mock; `attempt.php`, `summary.php`, `processattempt.php` haben keine Regel (QS2) |
| R2 | Moodle-Seite mit 200 statt 303 (Debug-Anzeige, Popup-Modus) | nichts wird ausgeführt oder verfolgt; Popup-Schließseite → `review_not_allowed`, kein Fehler (§4.1, QS3); andere Seiten → `review_unknown` (QS6) |
| R3 | PANDA-Struktur weicht ab (V1, V2; kein Sample einer abgegebenen Aufgabe, O13) | Merkmalsprüfung mit Fehlercode statt stiller Teilausgabe; Fallback je Frage; Live-Check L1/L2 |
| R4 | Neuabruf zeigt später weniger (Review-Optionen nach Testende enger) und überschreibt | D40 („eine geänderte Quelle überschreibt den Export“); nur eine Umleitung lässt die Datei unverändert |
| R5 | Requestzahl je Lauf wächst mit den Versuchen; jeder Abruf schreibt ein `attempt_reviewed` ins Moodle-Log, das Lehrende sehen | ein Request je Versuch und Lauf, streng nacheinander; im Live-Check zählen; als Kosten in D142 genannt, Alternative B/C dort |
| R6 | Nummer `k` weicht von Moodles „Versuch k“ ab, wenn Lehrende Versuche löschen | Name bleibt stabil (Manifest); Inhalt nennt Beginn und Ende |
| R7 | Kopien in `submissions/` vermehren sich, wenn der Nutzer dort Dateien ändert | gewollt nach D145 (nie überschreiben); README-Hinweis |
| R8 | Ältere Builds lehnen `manifest.reviews` ab (strenger Leser, readability B9) | wie calendar-sync R7a: Rückweg nur mit Sicherung; kein automatisches Herabstufen |

## 11. Definition of Done

- `uv run pytest -q` grün ohne Netz; jede Zeile QS1–QS14 hat einen Test.
- `review_unknown` in spec §7.3 (EC4), Hinweis in spec §3.2 entfernt; `check-contracts` 0.
- Docker-Abnahme durch einen Subagenten, Root nimmt ab, ohne Uni-Verkehr (`network_mode: none`): Image baut;
  `upb-sync --dry-run` auf leerer Wurzel endet wie vorher; Testlauf gegen den Mock im Image ist nicht nötig.
- Live-Check durch den Nutzer (Anleitung im Abschluss): L1 Kurs mit beendetem Test (z. B. RWCE 72243): je Versuch
  `review-<k>.md`, im Log je Versuch genau ein P12 und kein Request an `attempt.php`/`view.php` des Tests; ein
  offener Versuch erscheint als `attempt_open`. L2 Kurs mit unbewerteter, abgegebener Aufgabe: `my-submission/`
  ohne Aufgabenanhang, Kopie in `submissions/`. Auf PANDA danach: Versuchsstatus unverändert.
- Unabhängiges Codereview (D71) ohne high/critical.

## 12. Entschiedene und offene Fragen

- Entschieden: D140, D141, D144. Provisorisch (Root-Annahme, Nutzer bestätigt nachträglich): D142 (jeder Lauf),
  D143 (Name `review-<k>.md`, nur Links), D145 (Kopie nach `submissions/`).
- Offen: Intent-Nachtrag (Nutzerfreigabe); O13 (Struktur einer abgegebenen Aufgabe auf PANDA), O15, O16.

## Abschluss

### Auftrag

Umsetzung von Paket 5 `quiz-submissions` durch einen Subagenten im Auftrag des Root (2026-11-05). Grundlage war dieser
Plan auf dem Stand von Plan-Commit `3005b74` (`docs(quiz-submissions-spec): align with ops-diagnostics on main`).
Umgesetzt wurden die Schritte 1–7 und die Abnahmeteile von Schritt 8 (Suite, Prüfwerkzeuge, Docker), jeweils test
zuerst. Die Annahmen D142, D143 und D145 wurden wie spezifiziert umgesetzt. Ausdrückliche Vorgaben des Root:

- kein Request an PANDA, PAUL oder Uni-Seiten;
- nur synthetische Fixtures;
- systematische Fehlerinjektion beim Kopieren nach `submissions/`;
- README mit den Live-Prüfungen L1/L2 als Anleitung für den Operator, ausgeführt werden sie nicht;
- kein Merge, kein Done-Tag.

### Basis und Commits

- **Basis:** `89eac42` auf `main` (enthält repo-layout, readability und calendar-sync); Tag `pkg/quiz-submissions/start`.
- **Branch:** `feat/quiz-submissions`, Worktree `.local/agents/worktrees/quiz-submissions`.

| Commit | Schritt | Rot → Grün (beobachtet) |
|---|---|---|
| `5169f79` feat(net): allow quiz reviews for attempts from check_updates | 1 (QS1, QS2) | rot: `packages/core/tests/net` 310 failed, 395 errors (`remember_attempts` fehlt) → grün: Netz- und Policy-Tests 853 passed |
| `741b5b2` feat(panda): collect attempt ids from check_updates | 2 (QS4) | rot: `test_role.py` 8 failed, 12 passed → grün: 20 passed; `sources/panda` 158 passed |
| `d7715f6` feat(panda): read quiz reviews without following redirects | 3 (QS3, QS5, QS6, QS14) | rot: `test_reviews.py` Sammelfehler (Modul `reviews` fehlt) → grün: 20 passed; mit Fixture-, Vertrags- und Output-Tests 173 passed |
| `8a2cd61` feat(storage): write numbered review files and record them in the manifest | 4 (QS3, QS6–QS9, QS12) | rot: `test_manifest.py` 23 failed; Lauftests 8 failed, 1 passed → grün: 32 bzw. 10 passed; Sync, Storage, Kalender, Medien, Quellen 1361 passed |
| `d9b5af5` fix(panda): read the own submission only from the submission plugins | 5 (QS10, D144) | rot: `test_assign.py` 5 failed, 4 passed (Aufgabenanhang landet in `my-submission/`) → grün: 9 passed; Lauftests 2 passed |
| `1246684` feat(storage): copy own submissions into submissions/ without overwriting | 6 (QS11, QS12) | rot: `test_submission_copy.py` Sammelfehler (`SourceChanged` fehlt); Lauftest rot bei abgeschaltetem Kopierschritt → grün: 13 + 12 + 1 passed; Storage und Sync 930 passed |
| `cab2b83` docs: describe reviews and submission copies with the live checks L1 and L2 | 7 (QS13) | Logtest grün beim ersten Lauf, weil die Werte schon aus Schritt 3–6 stammen; Vertragstests 64 passed |

Dieser Abschluss steht im nächsten Commit auf dem Branch.

### Abnahme (beobachtet)

- **Suite:** `uv sync --offline --frozen`, dann `PYTHONDONTWRITEBYTECODE=1 uv run --offline --no-sync --no-env-file
  pytest -q -p no:cacheprovider` auf `cab2b83`: **3226 passed** in 237 s. Basis `89eac42` zum Vergleich: 3085
  passed.
- **Prüfwerkzeuge:** `rename_to_english.py check` 0 findings, `check-contracts` 0 findings,
  `uv lock --offline --check` Exit 0, `git diff --check` sauber.
- **Fehlerinjektion beim Kopieren** (`services/sync/tests/sources/panda/test_submission_copies.py`):
  - Kill-Punkte sind alle schreibenden Dateioperationen des Kopierschritts: `create`, `write`, `fsync`, `rename`,
    `unlink`.
  - Ein Kill bricht vor der Operation ab; jede spätere Operation erreicht die Platte nicht mehr. Bei `write` gibt
    es zusätzlich einen Kill mitten im Schreiben, mit halbem Puffer.
  - Nach jedem Kill wird der sichtbare Zustand geprüft: Vorhandenes ist unverändert, jede neue sichtbare Datei ist
    eine vollständige Kopie.
  - Danach folgt ein sauberer Lauf, dessen Ergebnis exakt dem Referenzlauf ohne Kill gleichen muss: kein Verlust,
    kein Überschreiben, keine Dublette außer nach der ` (2)`-Regel, kein Rest `.tmp-copy-*`.

  | Szenario | Operationen | Kill-Fälle (davon mitten im Schreiben) | Ergebnis |
  |---|---|---|---|
  | leerer Abgabeordner, 2 MiB-Datei, Bild, `online-text.md` | 17 | 22 (5) | alle gleich Referenz |
  | Nutzerdateien gleichen Namens bzw. nach Casefolding gleich, gleicher Inhalt, Ordner mit Kandidatennamen | 11 | 14 (3) | alle gleich Referenz |
  | eigener Rest `.tmp-copy-<16 hex>`, Nutzerdatei `.tmp-copy-notes.txt`, Ordner mit Restnamen | 7 | 8 (1) | alle gleich Referenz; nur der eigene Rest wird gelöscht |
  | zwei Kills nacheinander (erster Lauf an jedem Punkt, dann Wiederholung an jedem Punkt), Szenario 2 | 11 × jeweils alle | > 11 Paare | alle gleich Referenz |
  | echtes `SIGKILL` eines Kindprozesses: mitten im Schreiben, vor dem Umbenennen, nach dem Umbenennen | – | 3 | Wiederholung gleich Referenz |

  Zusätzlich prüft der Test die Reihenfolge der Operationen: vor jedem `rename` ein `fsync` der Datei, danach ein
  `fsync` des Ordners. Ob die Matrix wirkt, zeigen Mutationsproben gegen den Code; jede Mutation lässt Tests
  scheitern:

  | Mutation | Ergebnis |
  |---|---|
  | M1: Kopie direkt unter dem Zielnamen, ohne Temp-Datei | 11 failed |
  | M2: kein Aufräumen der Reste | 7 failed |
  | M3: `os.replace` statt `RENAME_NOREPLACE` | 7 failed |
  | M4: kein `fsync` vor dem Umbenennen | 3 failed, erst mit der Reihenfolgeprüfung |
  | M5: Inhaltsgleichheit nicht geprüft | 12 failed |
- **Docker-Abnahme (§11):** Wegwerf-Klon in `/tmp` über den Harness `services/calendar-sync/acceptance/acceptance.py`
  (`Project`): eigenes Compose-Projekt `upbcsaccept<hex>`, Wegwerf-Tags `<projekt>-<dienst>:throwaway` für jeden
  gebauten Dienst, Wegwerf-Volumes, `network_mode: none` für `sync`, synthetische `.env` ohne echte Zugangsdaten.
  Je Lauf mit `docker compose build` und danach `--pull never`. Ergebnis, beobachtet:
  - Basis `89eac42` und `cab2b83` bauen beide (Exit 0).
  - `SYNC_SOURCE=panda SYNC_DRY_RUN=true docker compose run --rm sync` endet auf leerer Wurzel in beiden Fällen
    gleich:
    - Exit 1;
    - eine Requestzeile (`rule=P1`, `error=net_error`, `net_head comparison=connect_error`), dann
      `login_failed`;
    - gleiche Zusammenfassung der Logzeilen nach (level, error, step, comparison, rule);
    - gleicher Baum unter `data/`, `submissions/` und `state/` (nur die eigene Sperrdatei).
  - Im Image von `cab2b83`:
    - `upb_sync.sources.panda.reviews` ist importierbar und `Storage.add_submission_copy` vorhanden
      (`True quiz_review`);
    - P12 hat `blocked=None`, `NO_ORIGIN_RULES == ['P12']`.
  - Aufgeräumt: `down -v --rmi all` des Projekts. Danach 0 Container, Netze und Volumes des Projekts, 0
    Wegwerf-Images und kein `/tmp`-Ordner des Harness. Keine Produktions-Tags (`upb-sync*:local`,
    `panda-sync*`) gebaut oder entfernt; kein Compose-Aufruf in `/workspace/panda`.

### Anpassungen an den Code auf `main`

- **Modulnamen:** Der Plan stimmte mit `main` überein. Der Fehler aus D144 lag in
  `services/sync/src/upb_sync/sources/panda/activities.py`.
- **Renderer:** Der Renderer von Paket 4 ist `packages/core/src/upb_sync_core/output/views.py` und bekommt
  `review_md` und `online_text_md`. Die Umwandlung nach Markdown mit Register übernimmt
  `sources/panda/reviews.py:render_review`.
- **Manifest:** Das Manifest prüft die Abschnitte streng (`set(manifest) == SECTIONS`). `reviews` kam als
  `LATER_SECTIONS` dazu: Eine `state.json` ohne diesen Abschnitt liest sich als leer, die State-Version bleibt 2.
  `paths()` und `carry()` berücksichtigen `reviews`; das Paar (cmid, Nummer) ist eindeutig, der Dateiname muss
  `review-<number>.md` sein.
- **Reservierte Namen:** `media/folders.py` hielt `review__a<n>.md` als reservierten Namen. Jetzt sind
  `review-<n>.md` in jedem Ordner reserviert und `online-text.md` in `my-submission/`. Die Tests dafür liegen bei
  diesem Modul in `media/test_folders.py`, nicht in `storage/test_paths.py`.
- **`add_submission_copy`:** Die Signatur ist `add_submission_copy(folder, name, source, sha256) -> Path | None`.
  Den bestätigten SHA-256 gibt der Aufrufer mit. Weichen die Quellbytes beim Kopieren davon ab, gibt es keine Kopie
  (`SourceChanged`, im Log `warning` mit `step=submission_copy comparison=source_changed`).
- **`remove_copy_leftovers`:** Die Methode ist der einzige Löschweg unter `submissions/`. Sie löscht nur reguläre
  Dateien, deren Name genau dem eigenen Muster `.tmp-copy-<16 hex>` entspricht. Das ist enger als das Muster
  `.tmp-copy-*` der Spec; eine Nutzerdatei `.tmp-copy-notes.txt` bleibt.
- **Kopierschritt:** `writing.copy_submissions` läuft in `PandaSource._course` nach `media.process`, also nach der
  Bestätigung der Downloads, und liest dafür `state.json` neu. Kennzahl `metric=submission_copies` je Kurs mit
  Aufgaben.
- **Fehlercode:** `review_unknown` kam schon in Schritt 3 zusammen mit seinem Code in den Katalog von spec §7.3,
  mit Zählung 129, und in `scripts/dev/english_contracts.toml`. Der Katalogtest EC4 verlangt Code und Katalog im
  selben Commit. Der Hinweis in spec §3.2 entfiel im selben Commit; Schritt 7 betraf damit nur noch die README.
- **Testorte:** Die Kopiertests liegen in eigenen Dateien: `packages/core/tests/storage/test_submission_copy.py`
  und `services/sync/tests/sources/panda/test_submission_copies.py`. Die Lauftests zu Reviews und Abgaben liegen
  in `test_run_panda.py`.
- **Golden-Snapshot:** `services/sync/tests/fixtures/golden/storage-readability.json` wurde mit `GOLDEN_WRITE=1`
  neu geschrieben, mit Review und abgegebener Aufgabe (QS12). Die Termine des Snapshots bleiben gleich: Die
  Aufgabenseite übernimmt die Daten des Szenarios.

### Abweichungen vom Plan

- **QS2, verbotene Testpfade:** Der Plan erwartet `policy_no_rule` für `attempt.php`, `startattempt.php`,
  `summary.php` und `processattempt.php`. Der Code meldet wie bisher `policy_forbidden`, weil die Pfade in
  `FORBIDDEN_PATHS` stehen (request-policy §2.1, „ausdrücklich verboten“). Neu getestet sind auch die Varianten
  mit `cmid`.
- **QS2, POST auf `review.php`:** Ein POST ergibt jetzt `policy_method` statt `blocked_d42`.
- **QS9 und QS11, Kurslöschung:** Die Kurslöschung nach §5.4 (Zeile 6) gibt es auf `main` nicht. Deshalb ist
  „Reviews und `manifest.reviews` des Kurses weg“ nicht testbar. Die Einträge tragen `course`, eine spätere
  Löschung kann sie wie die übrigen Abschnitte entfernen. „Kopien bleiben“ ist getestet: `Storage.delete` des
  Kursordners in `data/` lässt jede Kopie unverändert.
- **§4.1, ungültige P11-Antwort:** Der Kurs wird ohne Reviews trotzdem geschrieben und ist unvollständig
  (`review_unknown`). Er wird nicht wie bei einer unbekannten Seite ganz übersprungen; das ist die einfachste
  Variante ohne Verlust der übrigen Inhalte.
- **§4.1, unbekannte Review-Seite:** Seit Review-Runde 1 (F3) überspringt sie nur die Reviews ihres Tests
  (`error=review_unknown`, `ids=[cmid, attempt]`). Der Kurs wird trotzdem geschrieben und endet unvollständig
  (Exit 1), wie bei einer ungültigen P11-Antwort; vorhandene Reviews des Tests bleiben. Vorher brach die Seite wie
  jede unbekannte Aktivitätsseite den ganzen Kurs vor dem Schreiben ab.
- **Logwerte:**
  - `attempts_none` meldet auch einen Test, der in `instances` steht, aber keinen Bereich `attempts` hat (`info`).
  - `metric=reviews_written` zählt die in diesem Lauf gelesenen Reviews, nicht die geänderten Dateien.
- **§4.2, Darstellung (D143):**
  - Die Werte der Zusammenfassung laufen einzeilig durch `markdown()`, Fettdruck bleibt.
  - „Antwort“, „Feedback“ und „Richtige Antwort“ stehen als Absatz unter einer fetten Zeile. Das Beispiel im Plan
    zeigt Feedback und richtige Antwort auf derselben Zeile wie die Beschriftung.
  - Mehrere Antwortzeilen sind Listenpunkte (`- ☑ …`), ein Codeblock steht für sich (Review-Runde 1, F7).
  - Der manuelle Kommentar der Lehrenden (`div.comment`) steht als Block „Kommentar“, ohne Moodles eigenes Präfix
    „Kommentar:“ und ohne den Kommentarlink für Lehrende (Review-Runde 1, F1).
  - Informationstexte (`description`) haben keine Antwort.
  - Formularfelder eingebetteter Videoplayer (`video-js`, `vjs-*`, `mediaplugin*`) gelten nicht als Antwort.
    Gefunden mit dem geschwärzten Sample, das nur lokal gelesen und nicht versioniert wurde.
  - Ein leeres Textfeld erscheint als „(leer)“.
- **Schutz im Client (über §3 hinaus):** `PolicyClient.redirect` und `destination` lehnen eine P12-Antwort ab, ohne
  Request und ohne Prüfung des Ziels (`Rule.redirect_final`). Damit folgt auch ein falscher Aufrufer keiner
  Umleitung.
- **QS13:** Der Logtest war nicht zuerst rot (siehe Commit-Tabelle).

### Root-Annahmen und Nutzerentscheidungen

- **Umgesetzte provisorische Annahmen:** D142 (jeder Lauf), D143 (`review-<k>.md`, Medien nur als Link) und D145
  (Kopie nach `submissions/`), wie spezifiziert. Der Root legt sie dem Nutzer nachträglich vor.
- **Neu D150 (provisorisch):** Kandidatennamen in `submissions/` vergleicht der Lauf nach NFC und Casefolding, wie
  die Geschwisterregel D81/§4.
- **Neu D151 (provisorisch, Review-Runden 1 und 2):** Dateien in `my-submission/`, die aus keinem Abgabe-Plugin
  stammen, entfernt ein Lauf, der die Aufgabenseite vollständig liest, vor seinen Downloads aus `data/` und
  `state/`.
- **Nutzerentscheidungen:** In diesem Paket wurden keine neuen eingeholt.

### Review-Runden

**Runde 1** (Codereview auf `429223a`, Befunde in `.local/agents/reviews/quiz-submissions-r1.json`): Urteil
„freigabefähig“, 4 × medium, 4 × low. Alle acht Befunde sind auf dem Branch behoben, jeweils test zuerst:

| Befund | Inhalt | Behebung | Rot → Grün (beobachtet) |
|---|---|---|---|
| F1 (medium) | manueller Kommentar `div.comment` nicht gelesen | `0f08777`: Block „Kommentar“ je Frage, Fixture `quiz_review.html` mit Kommentar und Kommentarlink | `test_reviews.py` 2 failed, 20 passed → 22 passed |
| F2 (medium) | `copy_submissions` wählte Quellen nur nach dem Ordner | `4678e6a`: nur Einträge aus `assignsubmission_file`/`assignsubmission_onlinetext` plus `online-text.md`. Ein Lauf, der die Aufgabenseite vollständig liest, entfernt eine Datei aus keinem Abgabe-Plugin aus `my-submission/` in `data/` und aus `state/` (Garantien 4 und 5); kodierte oder von Teilen bzw. Aufträgen genannte Dateien bleiben; Log `step=my_submission_cleanup` | `test_submission_copies.py` 3 failed, 12 passed → 15 passed; Lauftest mit einem alten, falsch zugeordneten Anhang grün, rot bei abgeschaltetem `read` |
| F3 (medium) | ein `review_unknown` brach den ganzen Kurs ab | `d5ac50d`: nur der Test wird übersprungen, Kurs geschrieben und unvollständig, Log `ids=[cmid, attempt]` | neuer Lauftest 1 failed → `test_run_panda` und `test_reviews` 71 passed |
| F4 (medium, Prozess) | D145/D150 provisorisch, aber nicht umkehrbar | `a56632c`: Hinweis bei L2 (erste Kopien, nicht umkehrbar, erst nach Bestätigung; gilt für jeden PANDA-Lauf mit abgegebener Aufgabe), bei L1 der Logeintrag `attempt_reviewed` je Versuch und Lauf (D142) | Doku |
| F5 (low) | README Z. 53: Review-Seiten gesperrt | `a56632c`: P12 und die weiter gesperrten Seiten genannt | Doku |
| F6 (low) | D150 fehlte in spec §4 und README | `a56632c`: Regel in spec §4 (Abgabeordner) und im README-Text zu D145 | Doku |
| F7 (low) | Antwortoptionen nur mit einfachem Zeilenumbruch | `0f08777`: Listenpunkte, Codeblock eigenständig, eine Zeile bleibt schlicht | neuer Test rot → grün (siehe F1) |
| F8 (low) | fremde Instanz ohne Versuchsdaten galt als gültig | `76f63b7`: jede Instanz-ID muss angefragt sein, sonst `attempts_unknown` | `test_role.py` 1 failed, 20 passed → 21 passed |

Nach Runde 1, beobachtet auf `a56632c`:
- volle Suite: 3233 passed in 239 s;
- `rename_to_english.py check` 0 findings, `check-contracts` 0 findings;
- `uv lock --offline --check` Exit 0, `git diff --check` sauber.

Die Docker-Abnahme lief auf `cab2b83` und wurde nicht
wiederholt; die Änderungen der Runde betreffen nur Python-Code und Doku, nicht Dockerfile, Compose oder
Abhängigkeiten.

**Runde 2** (Codereview auf `0b9d396`): Urteil „freigabefähig“. F1–F3 und F5–F8 sind behoben. F4 übernimmt der
Root, weil der Nutzer D145 und D150 nachträglich bestätigt. Neue Befunde, alle test zuerst behoben:

| Befund | Inhalt | Behebung | Rot → Grün (beobachtet) |
|---|---|---|---|
| F9 (medium) | `select_one('.content > .comment, .comment')` traf einen hervorgehobenen Codekommentar (`span.token.comment`) im Fragetext, der Kommentar der Lehrenden ging verloren | `a74a529`: nur `.content > .comment` | neuer Test mit Codekommentar 1 failed → `test_reviews.py` 22 passed |
| F10 (low) | die Bereinigung von `my-submission/` lief nach `media.process`; eine eigene Datei mit dem Namen eines alten Anhangs bekam erst ein Kollisionssuffix, beide Namen landeten dauerhaft in `submissions/` | `508a602`: `drop_not_own_files` läuft vor den Downloads; `copy_submissions` löscht nichts mehr | neuer Lauftest 1 failed (Kollisionsname) → grün; `sources/panda` 218 passed |
| F11 (low) | die neue Löschung in `data/my-submission/` war keine Entscheidung | `2e0e7a9`: D151 (provisorisch, Optionen, Grund: Garantien 4 und 5), Verweis in spec §3.2 und README | Doku |

Zusatz zu F10: ein Test bricht die Bereinigung an jedem Löschen und am Speichern des Stands ab, auch zwischen dem
Löschen und dem Speichern (3 Kill-Punkte). Danach erreicht ein neuer Prozess mit dem gespeicherten Stand den
Referenzzustand; vor dem Abbruch entsteht keine Kopie.

Nach Runde 2, beobachtet auf `2e0e7a9`:
- volle Suite: 3236 passed in 241 s;
- `rename_to_english.py check` 0 findings, `check-contracts` 0 findings;
- `uv lock --offline --check` Exit 0, `git diff --check` sauber.

Die Docker-Abnahme von `cab2b83` wurde nicht wiederholt; auch Runde 2 ändert nur Python-Code und Doku.

Weitere Runden: ausstehend.
