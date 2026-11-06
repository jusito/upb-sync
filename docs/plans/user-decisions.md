# Plan user-decisions: Nutzerentscheidungen vom 2026-11-05 umsetzen

Status: Entwurf 2026-11-05, Freigabe von Spec und Plan nach D71; Root-Annahmen in D155 (i)–(iv), D156 (Lesart, enge
Regel), D158 (Lesart), D159 (Ordner, Platzregeln, `.stignore`, Aufräumen in `data/`) und D160 vom Nutzer bestätigt
(2026-11-06: „I approve your suggestions.“); D159 (7) vom Nutzer entschieden (2026-11-06,
Löschen); D154 (5) provisorisch ·
Spec-Paket:
[user-decisions-spec](user-decisions-spec.md) · Grundlage: [decisions.md](../decisions.md) D153–D159
(Nutzerentscheidungen 2026-11-05 mit Zitaten), bestätigt D146–D149 und D151; [intent.md](../intent.md) (Nachtrag
Paket 5 freigegeben, Randbedingung „Eigene Abgaben“ ersetzt); [spec.md](../spec.md) §2, §3.2, §4, §5.1, §5.2, §5.4,
§5.5, §6, §6.1, §7.3, §8, §9; [request-policy.md](../request-policy.md) §2.1 P7, P12, §3.1 · setzt
[quiz-submissions](quiz-submissions.md) (Paket 5, auf `main` seit 6529f6d) und [follow-ups](follow-ups.md) (auf `main`
seit 7b627a7) voraus.

**Namensstand:** Code und Tests auf `main` 7b627a7 (nach Paket 5 und follow-ups). Code liegt in `packages/core/src/upb_sync_core/`
und `services/<dienst>/src/`, Tests im Member des geprüften Codes, übergreifende unter `tests/`.

## 1. Ziel und Abgrenzung

**Ziel:** Die Entscheidungen des Nutzers vom 2026-11-05 gelten im Code:

1. Es gibt kein `submissions/` mehr. Die eigene Abgabe liegt nur in `my-submission/` und folgt den Regeln jeder
   Datei in `data/` (D154).
2. Ein Review wird nur neu geladen, wenn sich etwas geändert haben kann: neuer Versuch, andere Review-Phase,
   geänderte Bewertung, fehlende oder veränderte lokale Datei (D155). Sonst kein P12 und damit kein
   `attempt_reviewed` im Moodle-Log.
3. Bilder und Dateien eines Reviews aus `pluginfile.php` liegen in `review-<k>/` neben `review-<k>.md`, über eine
   enge Herkunftsregel P12 → P7 (D156).
4. Die Umstiegssperren aus D77 entfallen (D157, Plan readability §9).
5. Es gibt keinen Dry-run mehr (D158).
6. `ffmpeg` schreibt in eine Arbeitsdatei unter `state/` statt in einen memfd; ohne Größengrenze, nie in `data/`
   (D159).

**Nicht in diesem Paket:**

- Löschen verschwundener Downloads in `data/` allgemein, Kurslöschung nach spec §5.4 und die Health-Regeln H2/H3:
  Sie sind für ganz `data/` noch nicht umgesetzt (README: „Health-, Löschsteuerung und Zeitplan folgen in AP G“).
  `my-submission/` erhält dafür keine eigene Regel; Dateien darin folgen mit AP G wie jede andere Datei (D154).
  Umgesetzt wird hier nur, was heute für alle Dateien schon gilt: erzeugte Dateien nach der Leer-Regel (D86) und
  D151.
- YouTube und ViMP aus Reviews (bleiben Links, D156), Dateien anderer Komponenten aus Reviews (bleiben Links).
- Aufräumen der Volumes und Hostordner: nur der Nutzer, nach §3.4.
- Neue Regel-IDs: keine. P7 erhält eine zweite Zeile mit eigener Bedingung (wie P1 heute); die Zahl der IDs bleibt.

## 2. Annahmen

**Beobachtung** (Moodle `MOODLE_405_STABLE` c0690bbc765, gelesen 2026-11-05 mit
`git -C /workspace/moodle show origin/MOODLE_405_STABLE:<pfad>`; Samples nur geschwärzt unter
`.local/agents/samples/`; Code auf `main` 7b627a7):

- B1 Phase: `quiz_attempt_state()` (`mod/quiz/locallib.php` Z. 1135–1145): `DURING` bei offenem Versuch;
  `AFTER_CLOSE`, wenn `timeclose` gesetzt und erreicht ist; `IMMEDIATELY_AFTER` bis `timefinish` +
  `IMMEDIATELY_AFTER_PERIOD` (2 min, `classes/quiz_attempt.php` Z. 69); sonst `LATER_WHILE_OPEN`.
  `quiz_get_review_options()` wählt danach, was das Review zeigt (`locallib.php` Z. 1156–1157). Ein Test ohne
  `timeclose` erreicht `AFTER_CLOSE` nie (Z. 1138).
- B2 Overrides: Für das Review gilt `timeclose` nach `quiz_update_effective_access()` (`classes/quiz_attempt.php`
  Z. 157–158; `mod/quiz/lib.php` Z. 237 ff.). Die Kursseite zeigt denselben effektiven Termin:
  `mod_quiz_cm_info_dynamic()` überschreibt `customdata['timeclose']` mit Nutzer- bzw. Gruppen-Override nach
  derselben Regel (`mod/quiz/lib.php` Z. 2084–2131), `mod_quiz\dates` gibt ihn als „Schließt“/„Geschlossen“ aus
  (`classes/dates.php` Z. 59–66), die Kursseite rendert die Daten nur bei `showactivitydates`
  (`course/format/classes/output/local/content/cm.php` Z. 222–233). Sample `samples/html/Kurs_ L.079.05704 …`:
  Test mit „Geöffnet: … Schließt: Montag, 2. November 2026, 23:59“; der Lauf liest diese Zeilen schon
  (`date_lines`, `events/panda.py` `_html_time`, `build_activity_data`).
- B3 Ende des Versuchs: Das Review nennt `timefinish` als „Abgeschlossen“, nur bei Zustand `finished`
  (`classes/output/attempt_summary_information.php` Z. 252–254, `userdate()`). Sample `rwce-exercise01`:
  „Abgeschlossen Samstag, 24. Oktober 2026, 19:13“; dieses Format liest `_html_time` schon. Ein aufgegebener
  Versuch hat keine Zeile; seine Phase ist nie `IMMEDIATELY_AFTER` (B1, `timefinish` = 0).
- B4 Umleitungen schreiben kein Moodle-Log: `review.php` leitet bei offenem bzw. nicht freigegebenem Review vor dem
  Ereignis um (Z. 72–79), `attempt_reviewed` folgt erst nach der Ausgabe (Z. 139).
- B5 `pluginfile.php` für Reviews: `file_pluginfile()` (`lib/filelib.php` Z. 4448) → Komponente `question`
  (Z. 5194–5196) → `question_pluginfile()` (`lib/questionlib.php` Z. 1847–1872) → `quiz_question_pluginfile()`
  (`mod/quiz/lib.php` Z. 1790–1824): lesen, `require_login()`, `check_review_capability()` (Z. 701–727),
  `check_file_access()` (Z. 1496–1512), `send_stored_file()`; kein Ereignis, kein Schreiben. `mod_quiz/feedback`:
  `quiz_pluginfile()` (`mod/quiz/lib.php` Z. 1740–1771). Ausgeschlossen: `question/export` (Z. 1764–1820) und
  `preview` (Z. 1827–1845). Volle Belegkette: request-policy §3.1, Zeile „P7 mit Herkunft P12“.
- B6 Code `main` 7b627a7:
  - Die Herkunft entscheidet `FromOrigin` über `ALLOWED_REPLY_RULES` ohne `NO_ORIGIN_RULES = {"P12"}`
    (`net/rules.py` Z. 455–457, P7 Z. 377–381); der `yt-dlp`-Start nutzt `_PANDA_RULES` ohne P12
    (`net/context.py` Z. 74, 214). `media_links()` merkt Herkunft nur als `Origin(rule, course)`
    (`sources/panda/activities.py` Z. 40–80).
  - Reviews: `quiz_reviews()` lädt jeden Versuch (`sources/panda/reviews.py` Z. 58), `write_course()` schreibt
    `review-<k>.md` vor den Downloads (`sources/panda/writing.py` Z. 594–604). Kursseite, P13-Zeilen (`role.rows`)
    und Aktivitätsdaten liegen vor den Reviews vor (`sources/panda/__init__.py` Z. 168–216).
  - `submissions/`:
    - `storage/storage.py`: `SUBMISSIONS`, `SubmissionsProtected`, `SourceChanged`, `submission_dir`,
      `add_submission_copy`, `remove_copy_leftovers`;
    - `storage/manifest.py`: Abschnitte `submissions`, `submission_courses`;
    - `storage/migration.py` `_submissions`, `storage/paths.py` (Kommentare), `output/errors.py`
      `SUBMISSIONS_PROTECTED`;
    - `sources/panda/writing.py` `_submissions`, `copy_submissions`; `sources/panda/__init__.py` Z. 237–239;
    - `cli.py` `WRITABLE`, `OLD_SUBMISSIONS`;
    - `services/util/src/upb_sync_util/initialize_storage.py` `PATHS`;
    - Compose von `sync` und `util`, Kommentare in `encode-videos` und `calendar-sync`;
      `docs/examples/compose.override.yaml`;
    - Tests (Liste in §3.1).
  - Eigene Abgabe: `online-text.md` wird nie entfernt (`writing.py` Z. 583, Kommentar „never removed (D40)“);
    D151 `drop_not_own_files` (Z. 405–428).
  - Löschen verschwundener Downloads gibt es in `data/` nicht (nur `put(…, None)`, D151 und Migration).
- B7 D77-Sperren: `services/sync/scripts/start_sync.py` (`RENAMED_ENV`), `cli.py` (`OLD_SUBMISSIONS`,
  `check_submissions`), `env_checks.py` Z. 204–205, Compose `sync` Z. 36–38 und `util` Z. 36–37, `errors.py`
  Z. 138–139, `scripts/dev/english_contracts.toml` (Codes Z. 329–330, `[[keep]]`-Einträge), Tests in
  `test_start_sync.py`, `test_cli.py`, `test_env_checks.py`, `test_validate_env.py`, `test_compose_contract.py`,
  `test_env_values_never_written.py`.

**Vermutung** (offen, im Live-Check zu prüfen):

- V1 PANDA zeigt auf jeder Kursseite die Aktivitätsdaten (`showactivitydates`, spec O22). Sonst gilt Annahme (i)
  aus D155.
- V2 Bilder in Fragen liegen unter `question/questiontext` bzw. `question/answer…` (spec O16); das Sample zeigt
  keines.
- V3 Ein Nutzer-Deployment hat in `upb-sync_submissions` höchstens Kopien aus Live-Check L2 (README sagt, L2 legt
  sie zum ersten Mal an).

## 3. `submissions/` entfernen (D154)

### 3.1 Code und Tests

- **Storage** (`storage/storage.py`, `storage/__init__.py`): `SUBMISSIONS`, `SubmissionsProtected`,
  `SourceChanged`, `submission_dir`, `_submission_folder`, `add_submission_copy`, `remove_copy_leftovers` und
  `_COPY_LEFTOVER` entfallen. `_parts()` erlaubt nur noch `data` und `state`; ein Pfad unter `<wurzel>/submissions`
  ist damit `PathInvalid` wie jeder andere fremde Pfad. Docstrings ohne `submissions/`.
- **Fehlercode:** `ErrorCode.SUBMISSIONS_PROTECTED` entfällt (spec §7.3 Nachtrag; Katalog in Schritt 7).
- **Schreiben** (`sources/panda/writing.py`, `sources/panda/__init__.py`): `_submissions`, `copy_submissions`, der
  Aufruf mit `metric=submission_copies` und `step=submission_copy` entfallen.
- **CLI** (`cli.py`): `WRITABLE = ("data", "logs", "state")`; Hilfetext ohne `submissions/`.
- **Pfade** (`storage/paths.py`, `sources/panda/writing.py` Z. 51): Kommentare „relativ zu `data/`“.
- **Init** (`services/util/src/upb_sync_util/initialize_storage.py`): `PATHS` = `data`, `logs`, `state`; Epilog
  ohne `submissions`.
- **Compose:** `services/sync/compose.yaml` und `services/util/compose.yaml` ohne Mount und ohne Volume
  `submissions`; Kommentare in `services/encode-videos/compose.yaml` und `services/calendar-sync/compose.yaml` ohne
  `submissions/`; `docs/examples/compose.override.yaml` ohne den Bind `./.local/export/abgaben` →
  `/srv/upb-sync/submissions`.
- **Codemod-Tabellen:** Einträge zu `submissions`, `SubmissionsProtected`, `submission_copy`, `submission_courses`,
  `add_submission_copy`, `remove_copy_leftovers` in `scripts/dev/english_names.toml`, `english_words.toml` und
  `english_contracts.toml` nur entfernen, soweit `check-contracts` sie sonst als verwaist meldet. Die Zuordnung der
  alten Namen (alter Abgabe-Wurzelordner → `submissions`, Plan english-contracts §4.2) bleibt für die Prüfung alter
  Bestände (`tests/test_english_contracts.py`).
- **Tests anpassen oder entfernen:**
  - entfernen: `packages/core/tests/storage/test_submission_copy.py`,
    `services/sync/tests/sources/panda/test_submission_copies.py`;
  - anpassen:
    - Storage und Manifest: `packages/core/tests/storage/test_storage.py`, `test_manifest.py`, `test_migration.py`,
      `test_state.py`;
    - Sync und Quellen: `services/sync/tests/test_cli.py`, `test_cli_signals.py`, `test_storage_golden.py` mit
      `fixtures/golden/storage-readability.json`, `sources/panda/test_writing.py`, `test_run_panda.py`,
      `test_assign.py`, `test_placement_kills.py`, `test_reviews.py`, `sources/test_end_to_end_d.py`,
      `media/test_folders.py`, `media/test_youtube_redirects.py`, `secret/test_channels.py`;
    - Dienste und Werkzeuge: `services/util/tests/test_initialize_storage.py`,
      `services/calendar-sync/tests/calendar_fixtures.py`, `services/calendar-sync/acceptance/acceptance.py`,
      `packages/core/tests/output/test_log.py`;
    - übergreifend: `tests/test_compose_contract.py`, `tests/test_repository_layout.py`,
      `tests/test_env_values_never_written.py`, `tests/helpers/legacy_storage.py`, `tests/helpers/portable.py`,
      `tests/helpers/panda_fixtures.py`, `tests/helpers/panda_routes.py`,
      `tests/fixtures/legacy/storage-dbfee4f.json` (nur soweit ein Test den neuen Stand prüft; der Altbestand darf
      den alten Abgabe-Wurzelordner behalten, die Migration fasst ihn nicht an).
  - Maßstab ist jede Fundstelle von `git grep -n -i 'submissions' -- ':!docs'` außer `assignsubmission`,
    `usersubmissions` und Workshop-Texten; am Ende von Schritt 4 bleibt keine andere übrig (UD12).

### 3.2 State

- `storage/manifest.py`: `SECTIONS` ohne `submissions` und `submission_courses`; neu `RETIRED_SECTIONS =
  ("submissions", "submission_courses")`. `complete()` entfernt sie beim Lesen, `check()` bleibt streng.
  State-Version bleibt 2. Der nächste Speichervorgang schreibt `state.json` ohne sie (atomar wie bisher).
- Ein älterer Build liest den neuen State nicht („manifest sections“, vor jedem Schreiben). Rückweg nur mit
  Sicherung von `state/` und `data/` (wie R8 in quiz-submissions); kein automatisches Herabstufen.
- `storage/migration.py`: `_submissions` und der Import von `SUBMISSIONS` entfallen. Die Umstellung von State-Version
  1 liest, verschiebt und löscht im alten Abgabe-Wurzelordner bzw. unter `submissions/` nichts mehr.

### 3.3 Eigene Abgabe ohne Sonderschutz

- `online-text.md`: Liest der Lauf die Aufgabenseite vollständig (`page.assignment_page`) und zeigt sie keinen
  Online-Text, entfällt eine vorhandene `my-submission/online-text.md` über `put(…, None)` wie jede leer gewordene
  erzeugte Datei (D86). Wird die Seite nicht gelesen (A1, nach der Bewertung), bleibt sie. Der Kommentar „never
  removed (D40)“ entfällt.
- Dateien in `my-submission/`: unverändert (Downloads, SHA-Prüfung, D151). Verschwindet eine Datei aus der
  Abgabetabelle, bleibt sie bis AP G wie jeder verschwundene Download; dann gelten für sie dieselben Regeln
  (Garantie 5, H2/H3, §5.4). Kein Code nennt `my-submission/` als geschützt.
- `my-submission/` bleibt in `media/folders.py` reserviert (Name), in `storage/paths.py` bleibt die Reserve
  `SUBMISSION_RESERVE` (auch für `review-<k>/`, §5.2).

### 3.4 Umstieg und Aufräumen durch den Nutzer

Der Sync fasst einen vorhandenen Ordner `submissions/` nie an. Ein eigenes Override, das noch
`/srv/upb-sync/submissions` einbindet, bleibt wirkungslos (D154 (5), provisorisch). Das README (Schritt 7) erhält
diesen Abschnitt; nur der Nutzer führt ihn aus:

1. `git pull` und `docker compose up -d`. Die neuen Container binden kein `submissions` mehr ein.
2. Eigenes `compose.override.yaml`: den Eintrag mit Ziel `/srv/upb-sync/submissions` entfernen (die Vorlage
   `docs/examples/compose.override.yaml` hat ihn nicht mehr).
3. Ansehen, was es gibt:

   ```sh
   docker volume ls --filter name=submissions
   ```

4. Aufräumen (ohne Prüfung und Kopie; die Inhalte sind höchstens Kopien aus `my-submission/`, D154):

   ```sh
   docker volume rm upb-sync_submissions
   docker volume rm panda_submissions   # nur falls aus D130 noch vorhanden
   ```

   Meldet Docker „volume is in use“, zeigt `docker ps -a --filter volume=upb-sync_submissions` den alten Container;
   er gehört zum Stand vor dem Update und kann mit `docker rm <id>` weg.
5. Bind-Mounts: Den Hostordner (in der alten Vorlage `./.local/export/abgaben`) löscht der Nutzer selbst, wenn er ihn
   nicht mehr braucht. Ein Volume unter dem alten Abgabenamen aus der Zeit vor den englischen Namen entscheidet der
   Nutzer wie bisher selbst (README „Umstieg auf UPB Sync“).

## 4. Reviews nur bei Änderung (D155)

### 4.1 Phase

Neues Modul `services/sync/src/upb_sync/sources/panda/review_phase.py` (reine Funktionen, ohne I/O):

- `close_time(cmid, payload, events) -> datetime | None`: der Termin `closes` dieses Tests aus den
  Aktivitätsdaten der Kursseite dieses Laufs (`payload` aus `date_lines`, gelesen mit `_html_time`); fehlt er, der
  Termin `panda:event:*` bzw. `panda:cm:<cmid>:closes` mit `type=closes` und `activity=<cmid>` aus dem gültigen
  Terminbestand `state/events/course-<id>.json` (Annahme i, O19); sonst `None`. Ein Termin vom Typ `date` oder
  `unknown` zählt nicht.
- `finished_time(review) -> datetime | None`: Zeile „Abgeschlossen“/„Completed“ der Zusammenfassung, gelesen mit
  `_html_time`, nur bei Profilzeitzone Berlin (wie spec §4.3); sonst `None`.
- **Zeitbasis (Review-Runde 1, F4):** Moodle bestimmt die Phase mit seiner eigenen Uhr (`time()`), der Lauf darf
  also nicht der Uhr des Servers vertrauen, auf dem er läuft.
  - **Antwortzeit** ist der Header `Date` der P12-Antwort 200 (RFC 9110, Sekundengenauigkeit, UTC), wenn er genau
    einmal vorkommt und lesbar ist. Sonst ist sie die lokale UTC-Zeit beim Empfang der Header und gilt als „ohne
    Date“.
  - **Serverzeit jetzt** ist die lokale Zeit plus Versatz. Den Versatz liefert die letzte PANDA-Antwort dieses Laufs
    mit lesbarem `Date` vor dem Entscheid: `Date` minus lokale Empfangszeit. P4, P11 und P13 kommen im Kurs vorher.
    Ohne solche Antwort gilt die lokale Zeit, ebenfalls „ohne Date“.
  - Die Marge `m` ist 0 s mit Date und 300 s ohne Date.
- `phase_at(t, close, finished, first_load, m) -> str` (im Zweifel die frühere Phase):
  - `after_close`, wenn `close` gesetzt ist und `t ≥ close + 60 s + 60 s + m`;
  - sonst `immediately_after`, wenn `finished` gesetzt ist und `t < finished + 180 s + m`, oder wenn `finished`
    fehlt und `first_load` gilt (Annahme ii);
  - sonst `later_while_open`.

  Gründe:
  - Die Anzeige hat Minutengenauigkeit; `finished` liegt in `[min, min + 60 s)`, also endet das Fenster von 2 min
    spätestens bei `min + 180 s`.
  - `close` kann bis zu 59 s nach der angezeigten Minute liegen.
  - Die Marge deckt einen Uhrversatz bis 5 min ab, wenn kein `Date` vorliegt.
  - Die zweiten 60 s an der Grenze `after_close` gelten auch mit `Date` (Review-Runde 2, N2): Moodle legt die Phase
    in `get_display_options()` fest (`review.php` Z. 69), bevor es die Seite ausgibt (ab Z. 136); der `Date`-Header
    entsteht erst mit der Ausgabe und kann also später liegen. Kosten: höchstens ein zusätzliches Neuladen.
- **Gespeicherte Phase:** `phase_at(Antwortzeit, close, finished, first_load=<kein Eintrag vorher>, m)`.
- **Phase jetzt:** `phase_at(Serverzeit jetzt, close, eintrag.finished, first_load=False, m)`.
- **Monoton (F4, Review-Runde 2, N1):** Die Reihenfolge ist `immediately_after` < `later_while_open` <
  `after_close`. Der Eintrag speichert den beim Laden benutzten Schließtermin `close` (§4.2).
  - Liegt die berechnete Phase jetzt unter der gespeicherten, gilt die gespeicherte, außer in diesem Lauf ist ein
    Schließtermin bekannt, der später liegt als das gespeicherte `close` (z. B. ein neuer Override). Ein fehlender
    Termin, ein gleicher Termin oder die Marge allein senken die Phase also nie und lösen kein P12 aus.
  - Liegt ein solcher späterer Termin vor, wird die Phase jetzt mit ihm und `m = 0` berechnet; liegt sie unter der
    gespeicherten, zählt das als Änderung.

### 4.2 State

`manifest.reviews.<attemptid>` (Schema in `storage/manifest.py`, State-Version bleibt 2):

| Schlüssel | Wert | Pflicht |
|---|---|---|
| `course`, `cmid`, `number`, `path` | wie bisher | ja |
| `phase` | `immediately_after`, `later_while_open`, `after_close` | nein (fehlt bei Einträgen aus Paket 5) |
| `finished` | UTC-Zeitstempel `YYYY-MM-DDTHH:MM:00Z` oder fehlt | nein |
| `close` | beim Laden benutzter Schließtermin, UTC-Zeitstempel `YYYY-MM-DDTHH:MM:00Z`, oder fehlt (kein Termin bekannt) | nein (N1) |
| `grade` | 64 kleine Hex (SHA-256) oder `null` | nein |
| `sha256` | 64 kleine Hex, SHA-256 der geschriebenen `review-<k>.md` | nein |

- `grade` = SHA-256 über `json.dumps({"grade": …, "range": …, "feedback": …}, sort_keys=True, ensure_ascii=False)`
  der P13-Zeile `cm-<cmid>` dieses Laufs (Spalten `grade` und `range` aus `values`, dazu `feedback`; fehlende als
  `null`), `null` ohne Zeile. Rang, Gewichtung, Beitrag zur Kurssumme, Prozent und Buchstabe zählen nicht: Sie ändern
  sich mit anderen Teilnehmenden oder anderen Posten, nicht mit dem Review (Review-Runde 1, F3). Keine Werte im
  Klartext, damit der Digest keine neue Datenquelle wird.
- Unbekannte Schlüssel → `ValueError` wie bisher. Ein Eintrag ohne `phase`, `grade` oder `sha256` gilt als geändert
  (einmaliges Neuladen nach dem Update, R3).

### 4.3 Ablauf je Test

`quiz_reviews(session, course, cmid, role, state, payload, events, now)` entscheidet vor jedem P12:

1. Versuch ohne Eintrag in `manifest.reviews` → P12 (neu; auch offene und nicht freigegebene, Annahme iv).
2. Sonst P12, wenn eine Bedingung gilt:
   - Phase jetzt ≠ `phase` des Eintrags (fehlendes `phase` zählt als anders);
   - `grade` dieses Laufs ≠ `grade` des Eintrags;
   - `review-<k>.md` fehlt, ist keine reguläre Datei oder hat einen anderen SHA-256 als `sha256`;
   - eine Datei mit State-Eintrag unter `review-<k>/` fehlt oder hat einen anderen SHA-256 (Annahme iii).
3. Sonst kein P12: `level=info`, `step=quiz_review`, `ids=[cmid, attempt]`, `comparison=review_unchanged`; der
   vorhandene Inhalt bleibt bytegleich.
4. Nach einem gelesenen Review: `phase` = gespeicherte Phase nach §4.1 (Antwortzeit, Marge),
   `finished`, `grade` und `sha256` (nach dem Schreiben) in den Eintrag. Umleitung oder Schließseite: Eintrag
   unverändert (D40), kein neuer Eintrag.
5. Ist P13 im Kurs ungültig, gibt es keine Rollenfreigabe und damit kein P12 (wie heute); ist nur die Zeile des Tests
   leer, gilt `grade = null`.

Metrik je Kurs: `metric=reviews_written` (wie bisher, nur neu geladene) und neu `metric=reviews_unchanged`.

## 5. Review-Medien (D156)

### 5.1 Policy (request-policy §2.1 P7, P12)

- `net/rules.py`: zweite Zeile `Rule("P7", …)` mit Pfadmuster
  `/pluginfile\.php/(?P<ctx>[0-9]{1,18})/question/(?P<bereich>[a-z_]{1,40})/(?P<qubaid>[0-9]{1,18})/(?P<slot>[0-9]{1,9})/(?P<rest>.+)`
  (Bereich ≠ `export`) bzw. `/pluginfile\.php/(?P<ctx>[0-9]{1,18})/mod_quiz/feedback/(?P<id>[0-9]{1,18})/(?P<rest>.+)`,
  Query wie P7 (`forcedownload=1` optional), `range=True`, Bedingungen `_STUDENT` und neu
  `FromReview()`. Evidenz `request-policy.md §2.1 P7 (Herkunft P12, D156)`.
- `FromReview`: Die URL steht als Link in der P12-Antwort desselben Laufs, deren Kurs, `cmid` und `attempt` der
  Request im Kontext trägt; sonst `origin_missing`. **Nutzung und Slot (Review-Runde 1, F1):** Beim Lesen der
  Antwort merkt der Lauf aus den `id`-Attributen der `div.que` (`question-<usageid>-<slot>`, Moodle
  `question/engine/questionattempt.php` Z. 418–420, `renderer.php` Z. 75; Sample `id="question-5485013-1"`) genau
  eine Nutzungs-ID und die Menge der gezeigten Slots. Zeigt eine Antwort mehrere verschiedene Nutzungs-IDs, ist sie für
  keinen `question`-Link Herkunft; die Links bleiben Links, ohne Fehler. Ein `question`-Link ist nur
  erlaubt, wenn sein `<qubaid>` gleich dieser Nutzungs-ID und sein `<slot>` einer der gezeigten Slots ist; sonst
  `origin_missing`. Grund: `question_pluginfile()` verzweigt nach der Komponente der Nutzung (`lib/questionlib.php`
  Z. 1847–1880); der Beleg der Nebenwirkungsfreiheit gilt nur für die Quiz-Nutzung dieses Versuchs. `NO_ORIGIN_RULES` bleibt `{"P12"}`, also bleiben die
  allgemeine P7-Zeile, V1 und der `yt-dlp`-Start für P12 gesperrt.
- `net/context.py`: `remember_review_link(url, course, cmid, attempt)` getrennt von `remember_link`; Herkunft gilt nur
  im laufenden Lauf (Kontext wird je Lauf neu gebaut).
- `media/`: `MediaLink` erhält optional `attempt`; der Loader setzt die Bindung in den Request-Kontext. Ein Link,
  den keine Zeile erlaubt, wird nicht geladen und bleibt ein kanonischer Link (§5.2), ohne Fehler im Kurs.

### 5.2 Ablage und Links

- Lesen: `reviews.py` sammelt in `.que` und der Zusammenfassung `img[src]`, `a[href]`, `source[src]`,
  `video[src]` auf `pluginfile.php` mit den Mustern aus §5.1, nach `urljoin` mit dem Review-URL; alles andere bleibt
  Link nach spec §7.1. Iframes (YouTube, ViMP) bleiben Links.
- Ziel: `<aktivitätsordner>/review-<k>/`, Dateiname aus dem Quellpfad wie jeder P7-Download (D83, `~<8 hex>` bei
  Kollision), Bereinigung D81, Kürzung D90. `review-<k>` belegt höchstens 14 Einheiten (bis `k` = 999999) und nutzt
  die Reserve `SUBMISSION_RESERVE`; `storage/paths.py` und `media/folders.py` reservieren `review-<n>/` im
  Aktivitätsordner.
- Reihenfolge im Kurs: `write_course()` schreibt `review-<k>.md` erst nach `media.process()` dieses Kurses. Ein
  Link zeigt relativ (`review-<k>/<datei>`, URL-kodiert für Leerzeichen und Sonderzeichen) auf eine in diesem Lauf
  bestätigte oder unverändert intakte Datei, sonst kanonisch auf `pluginfile.php` ohne Query (spec §7.1).
- Secrets: Jede Datei läuft wie jeder P7-Download durch das Register; Namen und Pfade vor dem Schreiben auch.

### 5.3 Ersetzen und Löschen

- Ein neu geladenes Review ersetzt den Export (D40 „eine geänderte Quelle überschreibt den Export“): Nach
  `media.process()` entfallen Dateien unter `review-<k>/`, die einen State-Eintrag haben und vom neuen Review nicht
  mehr genannt werden, samt State-Eintrag, aber nur, wenn jede vom neuen Review genannte Datei in diesem Lauf
  bestätigt oder unverändert intakt ist (Garantie 5). Sonst bleibt der Ordner, und der Kurs ist unvollständig wie bei
  jedem gescheiterten Download.
- Dateien ohne State-Eintrag (vom Nutzer abgelegt), Symlinks und Unterordner fasst der Lauf nicht an; ein Symlink
  wird nie verfolgt. Ein leerer `review-<k>/` entfällt (`rmdir`, nur wenn leer); ein nicht leerer bleibt.
- **Nur reguläre Dateien (Review-Runde 1, F7):** Vor dem Löschen prüft `lstat` den Pfad eines State-Eintrags. Nur
  eine reguläre Datei wird entfernt (`unlink`). Liegt dort ein Ordner, ein Symlink oder etwas anderes, bleibt es
  unberührt; der State-Eintrag entfällt, Log `level=warning`, `step=review_files`, `comparison=not_regular`. Nie
  `rmtree` an einem verfolgten Namen. Dafür erhält `Storage` eine Methode `delete_file(path)`, die nur reguläre
  Dateien löscht; `Storage.delete` (mit `rmtree`) wird hier nicht benutzt.
- Löschen über `Storage.delete_file`; State-Eintrag erst nach dem Löschen
  entfernen, sodass ein Abbruch höchstens einen State-Eintrag ohne Datei hinterlässt. Diesen erkennt Bedingung (d)
  im nächsten Lauf (lädt neu und räumt auf).
- Umzug: `review-<k>/` liegt im Aktivitätsordner und zieht mit ihm um (bestehender Journal-Weg); Pfade in
  `state.files` werden wie bei jeder Datei nachgetragen.
- Kurslöschung: mit dem Kurs (AP G, spec §5.4).

## 6. Rückbau der Umstiegssperren (D157)

Nach Plan readability §9 und RD26, erweitert um die Stellen aus calendar-sync:

- `services/sync/compose.yaml` Z. 36–38 und `services/util/compose.yaml` Z. 36–37: Durchreichung von
  den zwei alten Auswahlvariablen aus D77 (Namen im Plan english-contracts §3.1) entfällt;
- `services/sync/scripts/start_sync.py`: `RENAMED_ENV` und die Prüfung entfallen;
- `packages/core/src/upb_sync_core/env_checks.py` Z. 204–205: beide Prüfungen entfallen (`validate-env`);
- `cli.py`: `OLD_SUBMISSIONS` und `check_submissions` entfallen;
- `output/errors.py`: `ENV_RENAMED`, `DIRECTORY_RENAMED` entfallen;
- `scripts/dev/english_contracts.toml`: Codes Z. 329–330 und die `[[keep]]`-Einträge für beide Variablen
  entfallen; die Zuordnung alt → neu in `[env]` bleibt, falls `check-contracts` sie für alte Texte braucht;
- Tests: EC5 (Sperrteil), EC9, die Fälle in `test_start_sync.py`, `test_cli.py` (Z. 398–411), `test_env_checks.py`,
  `services/util/tests/test_validate_env.py`, `tests/test_compose_contract.py` (Z. 132, 190),
  `tests/test_env_values_never_written.py`.

Danach wirken beide Namen nicht (wie D133); `docker compose config` enthält sie nicht mehr.

## 6a. Kein Dry-run (D158)

Lesart des Root (provisorisch): Die Funktion entfällt ganz. Betroffen sind (Code `main` 7b627a7):

- **Eingänge:** `cli.py` (`--dry-run` Z. 86, Hilfetext Z. 56, `run_start` mit `comparison=dry_run|writing` Z. 222,
  `migration.run(…, dry_run=…)` Z. 226, Bedingung der Platzierungswiederaufnahme Z. 231, `Storage(…, dry_run=…)`
  Z. 250, `Environment(…, dry_run, …)` Z. 255, Z. 275); `services/sync/scripts/start_sync.py` (`SYNC_DRY_RUN`);
  `services/sync/scripts/live_check.py` (`--dry-run` Z. 51, 68–69, Prüfung Z. 97); `env_checks.py`
  (`SYNC_DRY_RUN`); Compose `sync` und `util`; `template.env` Z. 16.
- **Kern:** `storage/storage.py` (`dry_run`, `planned` in jeder Schreibmethode), `storage/migration.py` (`run(…,
  dry_run)` Z. 801–829 und `ErrorCode.MIGRATION_PENDING`), `media/download.py` (Z. 416–420, 530, 563, 762),
  `media/encoding.py` Z. 210, `events/panda.py` Z. 529, `output/pilot_report.py` Z. 162 (`mode`).
- **Quellen:** `sources/base.py`, `sources/panda/__init__.py`, `sources/panda/writing.py`, `sources/paul.py`,
  `sources/uni_web.py`, `media/sync.py`.
- **Folgen für andere Teile:**
  - Die Umstellung nach D85 läuft beim ersten Lauf; ohne Vorschau gibt es nur noch `migration_failed`.
  - Eine abgebrochene Platzierung wird bei jedem Lauf wieder aufgenommen (heute nur bei schreibenden Läufen).
  - Der F-Bericht verliert `mode` (`dry_run` \| `writing`); `run_start` trägt kein `comparison` mehr; der
    Live-Check verliert `--dry-run`. Alte Logs (Review-Runde 1, F8): Ein `run_start` mit `comparison=writing`
    akzeptiert der F-Bericht und ignoriert das Feld. Mit `comparison=dry_run` ist der Bericht `complete: false`
    mit dem Fehler `log_field_inadmissible`, weil ein solcher Lauf nichts geschrieben hat. Pilot und Bericht hängen sonst nicht am Dry-run (§11, Live-Ablauf in spec §8).
  - Der Kodierdienst hat keinen Dry-run. Sein Warten auf eine Umstellung (`step=migration_pending`,
    `encoding_service.py` Z. 224) bleibt: Es hängt am Journal der Umstellung, nicht am Dry-run.
  - Tests mit Dry-run entfallen oder prüfen den schreibenden Lauf: `test_storage.py`, `test_migration.py`,
    `test_store.py`, `test_end_to_end.py` (events), `test_cli.py`, `test_cli_signals.py`, `test_live_check.py`,
    `test_start_sync.py`, `test_run_panda.py`, `test_writing.py`, `test_end_to_end_d.py`, `test_uni_web_source.py`,
    `media/test_youtube_redirects.py`, `tests/media/test_sync.py`, `test_two_stage.py`, `test_vimp_identity.py`,
    `test_vimp_source_content.py`, `test_env_checks.py`, `test_validate_env.py`, `test_compose_contract.py`,
    `test_env_values_never_written.py`, `test_contract_docs.py`, `test_repository_layout.py`,
    `services/calendar-sync/acceptance/acceptance.py`; Codemod-Tabellen `english_*.toml` nur, soweit
    `check-contracts` es verlangt.

## 6b. Arbeitsdatei für `ffmpeg` unter `state/` (D159)

**Heute** (7b627a7): `ffmpeg_stream()` legt einen memfd an (`net/subprocesses.py` Z. 177), gibt ihn `ffmpeg` als
Ausgabe (nur der Deskriptor, `pass_fds`), bricht bei mehr als `VIDEO_MAX_MIB` ab (`video_too_large`, Z. 192–206),
prüft die MP4 (`encode-videos` `video.py`) und übergibt den Strom an die Übernahme. Die Übernahme schreibt mit
`Storage.write_stream()` (`encoding_service.py` Z. 435, 447): Kopie in `.tmp-<8 hex>` im Zielordner unter `data/`,
`fsync`, `os.replace`, `fsync` des Ordners (`storage/storage.py` Z. 125–162). Downloads nutzen denselben Weg aus
`state/parts/` (`media/download.py` Z. 569, `media/sync.py` Z. 181). `data/` und `state/` sind eigene Volumes; ein
Umbenennen zwischen ihnen wäre `EXDEV` und wird nirgends versucht.

**Neu:**

- `Storage.open_work_file() -> (Path, int)`: legt `state/encoding-work/` bei Bedarf an (kein Symlink) und öffnet
  `ffmpeg-<16 hex>.mp4` mit `O_RDWR | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC`, Modus 0600.
  `Storage.remove_work_file(path)` löscht genau diese Datei. `Storage.remove_work_leftovers() -> int` löscht nur
  reguläre Dateien mit genau diesem Namensmuster in `state/encoding-work/`. Andere Einträge und Symlinks bleiben und
  werden gezählt (`step=encoding_work_foreign`, `count`).
- `net/subprocesses.py`: `ffmpeg_stream(a, log, register, roots, *, work_fd, timeout, progress)`, ohne
  `memfd_create` und ohne `max_bytes`. `ffmpeg` erhält wie bisher nur den Deskriptor. Vor dem Start wird die Datei
  auf Länge 0 gesetzt; danach wie bisher Zeitgrenze, Exit-Code und MP4-Prüfung. `FfmpegStream` bleibt.
- `encode-videos` `video.py`: `VIDEO_MAX_MIB` entfällt. `encoding_service.py`:
  - beim Start nach der Dienstsperre `remove_work_leftovers()` (Reste nach Absturz, Kill, Stromausfall);
  - je Auftrag `open_work_file()` und im `finally` `remove_work_file()` nach Übernahme, Fehler oder Signal;
  - die Prüfung von `VIDEO_MAX_MIB` (Z. 570) entfällt.

  Es läuft immer nur ein Dienst (Dienstsperre), also gehört jede Datei in `state/encoding-work/` beim Start einem
  beendeten Lauf.
- **Platz (provisorisch, Abweichung von D63; Review-Runde 1, F5):**
  - Vor dem Start von `ffmpeg` muss `state/` laut `os.statvfs` mindestens die Summe der Rohdateien des Auftrags
    plus 256 MiB frei haben. Sonst folgt `storage_write_error` mit `comparison=state_full`, ohne Start.
  - Endet `ffmpeg` mit Exit ≠ 0, misst der Dienst den freien Platz, bevor er die Arbeitsdatei kürzt oder löscht.
    Sind es weniger als 256 MiB, ist das ebenfalls `state_full`, nicht `ffmpeg_error`.
  - `state_full` zählt nicht zu den drei Fehlschlägen aus D63 und verwirft nie. Der Dienst wartet mit Abstand
    (1, 2, 4 … 60 min) und versucht es erneut; Auftrag und Rohdateien bleiben. Grund: Ein Verwerfen löst einen
    Neudownload in dasselbe volle `state/` aus.
  - Das Log meldet jeden Fall (`level=warning`, `error=storage_write_error`, `comparison=state_full`), höchstens
    einmal je Abstandsstufe.
  - Voller Platz unter `data/` bei der Übernahme ist schon heute `storage_write_error` mit Abstand
    (`encoding_service.py` Z. 437, 451, 461).
- **Reste in `data/` (Befund, provisorisch):** Ein SIGKILL oder Stromausfall während `write_stream()` lässt
  `.tmp-<8 hex>` im Zielordner liegen; heute entfernt das niemand, für Downloads wie für die Kodierausgabe. Neu: Der
  Sync entfernt zu Beginn jedes Laufs unter der Ablagesperre jede reguläre Datei mit genau dem Namen
  `.tmp-[0-9a-f]{8}` unter `data/`, ohne Symlinks zu folgen. Jeder Schreiber nach `data/` hält dabei die Ablagesperre
  (Sync den ganzen Lauf, Kodierdienst die Übernahme), also gehört keine solche Datei einem laufenden Schreiber.
  Log: `step=temp_cleanup` mit `count`.
- **Syncthing (Befund, provisorisch):** Während des Kopierens ist `.tmp-<8 hex>` in `data/` sichtbar. Das README
  empfiehlt im Syncthing-Ordner eine `.stignore` mit `(?d).tmp-*`: Syncthing überträgt solche Dateien dann nie und
  darf sie löschen, wenn sie das Löschen eines Ordners blockieren. Die Ablage selbst legt keine `.stignore` an
  (consumer-unabhängig). Eine vom Nutzer angelegte `data/.stignore` liest, ändert und löscht kein Dienst (Review-Runde
  1, F10); sie ist kein Manifest-Eintrag und passt nicht auf das Aufräummuster.
- **Entfällt:** `VIDEO_MAX_MIB` in Compose (`sync` Z. 40, `encode-videos` Z. 33, `util`), `template.env` Z. 19,
  `env_checks.py` Z. 72–73 und 199, `start_sync.py` Z. 15; `ErrorCode.VIDEO_TOO_LARGE`. Ein Dienststand
  `state/encoding-service.json` mit `video_too_large` in einer gemeldeten Verwerfung gilt nach D78 als fehlend:
  neue Epoche, offene Aufträge bleiben.
- **Tests anpassen oder entfernen:**
  - `packages/core/tests/media/test_memfd.py` wird `test_work_file.py`; dazu `packages/core/tests/net/test_subprocesses.py`;
  - `services/encode-videos/tests/test_encoding_service.py` (Z. 413–415, 702, 1118–1123) und `test_encoder_settings.py`;
  - `services/sync/tests/test_start_sync.py`, `test_live_check.py` (Z. 191–199), `sources/panda/test_run_panda.py` (Z. 520–523);
  - `packages/core/tests/test_env_checks.py`, `services/util/tests/test_validate_env.py`;
  - `tests/test_compose_contract.py`, `tests/test_env_values_never_written.py`;
  - `services/calendar-sync/acceptance/acceptance.py`.

## 7. Bestätigungen

- D146, D147, D148, D149 und D151 sind entschieden (decisions.md, Zitate 2026-11-05); am Code ändert sich nichts.
- `feat/follow-ups` ist auf `main` (7b627a7) und die Basis dieses Plans; D152 steht dort schon als entschieden.
  Alle Code-Zeilenangaben gelten für 7b627a7.

## 8. Tests (Pflicht → Test, Test zuerst)

Fehlerinjektion für jedes Löschen und Verschieben: das Kill-Punkt-Modell aus
`services/sync/tests/sources/panda/test_placement_kills.py` und `test_submission_copies.py` (vor dem Entfernen von
dort übernehmen). Jede mutierende Dateioperation (anlegen, schreiben, `fsync`, umbenennen, löschen) ist ein Kill-Punkt.
Nach jedem Kill wird der sichtbare Stand geprüft; ein sauberer Folgelauf muss genau den Stand eines Laufs ohne Kill
erreichen. Dazu je Phase ein echter SIGKILL. `OSError`-Injektion (EACCES, ENOSPC, EIO) an denselben Stellen.

| # | Pflicht | Ort | Nachweis |
|---|---|---|---|
| UD1 | P7 aus P12 erlaubt | `packages/core/tests/net/test_policy_rules.py`, `tests/helpers/policy_cases.py` | Link aus der P12-Antwort von Versuch A, Request mit Bindung (Kurs, cmid, A): `question/questiontext/<qubaid>/<slot>/<qid>/bild.png`, `question/answerfeedback/…`, `question/response_attachments/…`, `mod_quiz/feedback/<id>/x.pdf`, je mit und ohne `forcedownload=1`, mit `Range` → erlaubt, Regel P7, Evidenz „Herkunft P12“ |
| UD2 | P7 aus P12 abgelehnt | wie UD1 | gleiche URL mit Bindung an Versuch B, anderen `cmid`, anderen Kurs, ohne Bindung → `origin_missing`; URL nicht in der Antwort; `question/export/…`, `question/<bereich>/preview/…`, nicht numerisches `qubaid` oder `slot`, `qtype_ddimageortext/…`, `mod_resource/…`, `course/…` aus P12 → abgelehnt; Query `preview=thumb`, `time=1`, `forcedownload=0`, doppeltes `forcedownload` → abgelehnt; `assignfeedback_*` → abgelehnt; V1-Embed und YouTube-Link aus P12 → V1 abgelehnt, `start_ytdlp` abgelehnt; neuer Lauf (neuer Kontext) ohne P12 → abgelehnt; allgemeine P7-Zeile mit Herkunft nur P12 → weiter abgelehnt (QS2 bleibt grün); Rolle nicht „studierend“ → abgelehnt; `question`-Link mit anderem `<qubaid>` als die Nutzungs-ID der `div.que` derselben Antwort bzw. mit einem `<slot>`, der dort nicht gezeigt wird → `origin_missing` (F1); Antwort mit zwei verschiedenen Nutzungs-IDs → kein `question`-Link erlaubt; `qtype_ddimageortext/…` aus P12 mit passender Nutzung und Slot → abgelehnt, solange D156 (b) Option A gilt (F9) |
| UD3 | Phase | `services/sync/tests/sources/panda/test_review_phase.py` | `phase_at` an allen Grenzen: `close + 119 s` / `+ 120 s` (mit Date); `finished + 179 s` / `+ 180 s`; `finished` fehlt mit `first_load` wahr bzw. falsch; `close` fehlt → nie `after_close`; `close` aus der Kursseite schlägt den Termin aus `events.json` (Override später bzw. früher); nur `events.json` → dessen Termin; `date`/`unknown` → kein Termin; Profilzeitzone nicht Berlin → `finished` fehlt; „Abgeschlossen“ deutsch und „Completed“; Uhrversatz (F4): lokale Uhr 10 min vor bzw. nach dem `Date` der Antwort → gespeicherte Phase nach `Date`, gleiches Ergebnis wie ohne Versatz; ohne `Date` und 4 min nach `close + 120 s` → `later_while_open` gespeichert (Marge), nach 6 min → `after_close`; doppelter oder unlesbarer `Date` → „ohne Date“; Monotonie: gespeichert `after_close`, Schließtermin fehlt in diesem Lauf → Phase jetzt `after_close`, kein P12; gleicher Schließtermin, aber ohne `Date` (Marge 5 min) knapp nach der Grenze → keine Senkung, kein P12 (N1: die Marge allein senkt nie); bekannter Schließtermin später als das gespeicherte `close` → Phase jetzt mit `m = 0` `later_while_open`, ein P12; früherer Schließtermin → keine Senkung; Render-Verzug (N2): `Date` = `close + 119 s` → `later_while_open` gespeichert, `Date` = `close + 120 s` → `after_close`, dazu höchstens ein zusätzliches P12 im Folgelauf |
| UD4 | Neu laden nur bei Änderung | `sources/panda/test_reviews.py`, `test_run_panda.py` (Mock zählt Requests) | zweiter Lauf ohne Änderung → 0 P12, `review_unchanged` je Versuch, Dateien und mtime gleich; je Auslöser genau ein P12 für genau diesen Versuch: neuer Versuch, Phasenwechsel (Uhr über `close + 120 s`, über `finished + 180 s`), geänderte P13-Zeile (Wert, Feedback, Zeile neu, Zeile weg), `review-<k>.md` gelöscht bzw. geändert, Datei in `review-<k>/` gelöscht bzw. geändert, Eintrag ohne neue Felder; Umleitung → Eintrag bleibt, nächster Lauf fragt wieder an; nie ein P12 für einen unveränderten Versuch eines anderen Tests; Änderung nur in Rang, Gewichtung, Beitrag zur Kurssumme, Prozent oder Buchstabe der P13-Zeile → 0 P12 (F3); Änderung in `grade`, `range` oder Feedback → ein P12 |
| UD5 | State-Schema | `packages/core/tests/storage/test_manifest.py` | neue Felder gültig; falsche Phase, `grade` nicht hex, `finished` ohne `Z`, unbekannter Schlüssel → `ValueError`; Eintrag aus Paket 5 ohne Felder → gültig |
| UD6 | Medien und Links | `sources/panda/test_reviews.py`, `test_writing.py`, `storage/test_paths.py` | Fixture `quiz_review_media.html` (synthetisch: Bild in `.qtext`, Datei in `.feedback`, Bild aus `mod_resource`, YouTube-Iframe, Gesamtfeedback mit `mod_quiz/feedback`): zwei Dateien in `review-1/`, relative Links darauf, `mod_resource` und YouTube als kanonische Links; gescheiterter Download → kanonischer Link, Kurs unvollständig; gleichnamige Dateien → `~<8 hex>`; `k` = 999999 mit schlimmstem Pfad aus readability §5.6 → Datei ≤ 200, Ordner ≤ 160; `review-<n>/` reserviert |
| UD7 | Ersetzen mit Fehlerinjektion | `sources/panda/test_review_media_kills.py` | neues Review ohne Datei X → X und State-Eintrag weg; ein Download scheitert → nichts gelöscht; Kill an jedem Punkt von Download, Löschen und State-Speichern → sichtbarer Stand gültig, Folgelauf = Lauf ohne Kill; `OSError` beim Löschen → Fehler, State-Eintrag bleibt, Folgelauf räumt auf; Nutzerdatei ohne State-Eintrag, Symlink und Unterordner in `review-<k>/` bleiben bytegleich, Symlink-Ziel unberührt; leerer Ordner entfällt; am Pfad eines State-Eintrags liegt statt der Datei ein Ordner mit Inhalt bzw. ein Symlink auf einen Ordner außerhalb → beide samt Inhalt bytegleich, Ziel unberührt, State-Eintrag entfällt, Warnung `not_regular`, kein `rmtree` (F7) |
| UD8 | Umzug | `sources/panda/test_placement_kills.py` | Test umbenannt → Aktivitätsordner samt `review-<k>.md` und `review-<k>/` verschoben, `state.files` und `manifest.reviews` nachgetragen, kein P7; Kill an jedem Punkt des Umzugs → Journal setzt fort |
| UD9 | Kein `submissions/` | `tests/test_compose_contract.py`, `services/util/tests/test_initialize_storage.py`, `services/sync/tests/test_cli.py`, `sources/panda/test_run_panda.py` | kein Dienst und keine Vorlage mit Volume oder Ziel `submissions`; `PATHS` = drei Wurzeln; `WRITABLE` ohne `submissions`; Wurzel mit `submissions/` (Dateien, schreibgeschützter Ordner, Symlink darin) → voller Lauf, Baum unter `submissions/` bytegleich mit gleichen mtimes, kein Zugriff (Storage-Spion), Exit wie ohne den Ordner; Wurzel ohne `submissions/` → kein Fehler |
| UD10 | State-Umstieg | `storage/test_state.py`, `test_manifest.py`, `test_migration.py` | `state.json` mit `submissions`/`submission_courses` lädt; nach dem Speichern ohne sie; Kill beim Speichern → alter oder neuer State gültig; Umstellung von Version 1 (`legacy_storage.py`) mit altem Abgabe-Wurzelordner → dessen Baum unverändert, Manifest ohne die Abschnitte |
| UD11 | Eigene Abgabe ohne Sonderschutz | `sources/panda/test_assign.py`, `test_writing.py` | gelesene Seite ohne Online-Text → `online-text.md` entfällt; Seite nicht gelesen (A1) → bleibt; `OSError` beim Entfernen → Fehler, nächster Lauf entfernt; D151 unverändert (bisherige Fälle grün); keine Kopie irgendwohin |
| UD12 | Kein Schreibweg nach `submissions/` | `storage/test_storage.py`, Architekturtest | `put`, `move`, `create_folder`, `delete` mit Pfad unter `<wurzel>/submissions` → `PathInvalid`; `Storage` hat keine Methode `submission_dir`, `add_submission_copy`, `remove_copy_leftovers`; `git grep` nach §3.1 ohne Rest |
| UD13 | Verträge | `tests/test_contract_docs.py`, `packages/core/tests/output/test_log.py`, `check-contracts` | Katalog ohne `submissions_protected`, `env_renamed`, `directory_renamed`, `migration_pending`, `video_too_large`, Zahl im Titel −5; F-Bericht ohne `mode`, `dry_run`, `writing`; `review_unchanged` und `reviews_unchanged` erfüllen die Bezeichnermuster; `check-contracts` 0 |
| UD14 | Rückbau D77 | `services/sync/tests/test_start_sync.py`, `test_cli.py`, `tests/test_compose_contract.py`, `services/util/tests/test_validate_env.py` | gesetzte alte Auswahlvariablen aus D77 → normaler Start, `validate-env` besteht; Wurzel mit altem Abgabe-Wurzelordner → normaler Lauf, Ordner unberührt; Compose ohne beide Variablen |
| UD15 | Secrets | `sources/panda/test_reviews.py`, `secret`-Tests | synthetisches Secret im Dateinamen, in der Query und im Inhalt einer Review-Datei sowie in der P13-Zeile → in keiner Ausgabe (Ablage, Log, `state/`, auch nicht als Digest-Eingabe im Log), Download verworfen |
| UD16 | Golden | `services/sync/tests/test_storage_golden.py` | Snapshot ohne `submissions/`, mit `review-1/` und den neuen Manifest-Feldern |
| UD17 | Kein Dry-run | `services/sync/tests/test_cli.py`, `test_live_check.py`, `test_start_sync.py`, `tests/test_compose_contract.py`, `packages/core/tests/storage/test_migration.py` | `--dry-run` bei `upb-sync` und `upb-sync-live-check` → Exit 4 als unbekannte Option; `SYNC_DRY_RUN` nirgends in Compose, Vorlage und `validate-env`, gesetzt in der Umgebung wirkungslos; Bestand mit State-Version 1 → erster Lauf stellt um, Kill an jedem Punkt → Folgelauf setzt fort (bestehende Fälle); Platzierungsjournal → jeder Lauf nimmt es wieder auf; F-Bericht ohne `mode`, `run_start` ohne `comparison`; `Storage` ohne `dry_run` und `planned`; altes Log mit `run_start` `comparison=writing` → Bericht wie ohne das Feld, mit `comparison=dry_run` → `complete: false`, `log_field_inadmissible` (F8) |
| UD18 | Arbeitsdatei mit Fehlerinjektion | `packages/core/tests/media/test_work_file.py`, `services/encode-videos/tests/test_encoding_service.py` | Kill-Punkte: Anlegen der Arbeitsdatei, während `ffmpeg` schreibt (Ersatz-`ffmpeg`, der halb schreibt und hängt), nach dem Exit, während der MP4-Prüfung, während der Kopie nach `.tmp-<8 hex>` in `data/`, nach `fsync`, nach `os.replace`, nach dem State-Commit, vor dem Löschen der Rohdateien und der Arbeitsdatei. Nach jedem Kill: unter dem Zielnamen in `data/` die alte oder die neue vollständige Fassung, nie eine halbe; Auftrag offen oder erledigt wie bei einem Lauf ohne Kill; nach dem Neustart des Dienstes kein `ffmpeg-*.mp4` unter `state/encoding-work/`, nach dem nächsten Sync kein `.tmp-<8 hex>` in `data/`; je Phase ein echter SIGKILL |
| UD19 | Nie in `data/` | wie UD18, dazu ein Dateisystem-Spion | `ffmpeg` und die Prüfung öffnen nur Dateien unter `state/encoding-work/` und die Eingaben; in `data/` entstehen nur `.tmp-<8 hex>` im Zielordner und die Zieldatei; kein `rename` von `state/` nach `data/`; `data/` und `state/` auf zwei getrennten `tmpfs`-Einhängepunkten bzw. Docker-Volumes (Docker-Abnahme) |
| UD20 | Aufräumen | `packages/core/tests/storage/test_storage.py`, `services/sync/tests/test_cli.py` | Reste `ffmpeg-<16 hex>.mp4` werden beim Dienststart entfernt; fremde Datei, Symlink (Ziel unberührt) und Unterordner in `state/encoding-work/` bleiben und werden gezählt; `.tmp-<8 hex>` als reguläre Datei in `data/` entfernt der Sync unter der Sperre; `.tmp-<8 hex>` als Symlink oder Ordner, `.tmp-move-1`, `.tmp-abc` und `x.tmp-0123abcd` bleiben; `OSError` beim Entfernen → Warnung, Lauf geht weiter; `.tmp-0123ABCD` (Großbuchstaben), `.tmp-0123abcde` (9 Hex), `.tmp-0123abcd.pdf` und `.tmp-0123abcd/` bleiben; `data/.stignore` des Nutzers bleibt bytegleich (F10) |
| UD21 | Voller Platz | `services/encode-videos/tests/test_encoding_service.py` | `statvfs` zu klein vor dem Start → kein `ffmpeg`, `storage_write_error` mit `comparison=state_full`, Abstand 1, 2, 4 … 60 min, Rohdateien bleiben; zehnmal in Folge `state_full` → nie verworfen, kein Neudownload, Fehlschlagzähler nach D63 unverändert (F5); `ffmpeg` scheitert bei knappem Platz → Platz wird vor dem Kürzen und Löschen der Arbeitsdatei gemessen (Spion auf die Reihenfolge), `state_full` statt `ffmpeg_error`; `ffmpeg` scheitert bei genug Platz → `ffmpeg_error`, Verwerfen nach D63; ENOSPC bei der Übernahme → `storage_write_error` wie bisher, alte Fassung bleibt, keine `.tmp-<8 hex>` |
| UD22 | Ohne Größengrenze | `packages/core/tests/net/test_subprocesses.py`, `test_env_checks.py`, `test_validate_env.py` | Ausgabe über 2 GiB (Sparse-Datei des Ersatz-`ffmpeg`) → kein Abbruch; `VIDEO_MAX_MIB` gesetzt → wirkungslos, `validate-env` prüft es nicht; `video_too_large` nicht im Katalog; Dienststand mit `video_too_large` → neue Epoche, offene Aufträge bleiben |

## 9. Schritte (Test zuerst; je Schritt ein Conventional Commit)

| # | Schritt | Prüfung → erwartet |
|---|---|---|
| 0 | Dieses Doku-Delta (Paket `user-decisions-spec`) → unabhängiges Review (Codex, sonst D71-Ersatz) → Freigabe nach D71. Die Umsetzung startet mit den provisorischen Annahmen; der Root legt sie dem Nutzer nachträglich vor | Review ohne high/critical; `git diff --check` sauber |
| 1 | `feat(net): allow files of a quiz review as P7 from that review` (§5.1; UD1, UD2) | `uv run pytest packages/core/tests/net $(git ls-files '*/test_policy_rules.py') -q` grün |
| 2 | `feat(panda): reload a quiz review only after a change` (§4; UD3–UD5) | `uv run pytest services/sync/tests/sources/panda packages/core/tests/storage -q` grün |
| 3 | `feat(panda): download the files of a quiz review into review-<k>/` (§5.2, §5.3; UD6–UD8, UD15) | wie Schritt 2, dazu `services/sync/tests/media` |
| 4 | `refactor(storage)!: remove submissions/ and the submission copies` (§3.1, §3.2; UD9, UD10, UD12, UD16) | `uv run pytest -q` grün; `git grep` nach §3.1 ohne Rest |
| 5 | `fix(panda): treat the own submission like every other file` (§3.3; UD11) | `uv run pytest services/sync/tests/sources/panda -q` grün |
| 6 | `revert: remove the switch-over guards of D77` (§6; UD14) | `uv run pytest services/sync/tests/test_start_sync.py services/sync/tests/test_cli.py tests/test_compose_contract.py services/util/tests -q` grün |
| 7 | `refactor!: remove the dry run` (§6a; UD17) | `uv run pytest -q` grün; `git grep -n -i 'dry.run\|dry_run\|DRY_RUN\|planned' -- ':!docs'` nur in Altdaten der Umstiegstests |
| 8 | `feat(encode-videos)!: let ffmpeg write a work file below state/` (§6b; UD18–UD22) | `uv run pytest services/encode-videos packages/core/tests/net packages/core/tests/media packages/core/tests/storage -q` grün |
| 9 | `docs: drop submissions/, the D77 guards, the dry run and VIDEO_MAX_MIB; describe review reloads, review files and the encoder work file` (spec §7.3 Katalog und F-Bericht; README: Ablage, Betrieb, „Umstieg auf englische Namen“ ohne `env_renamed`/`directory_renamed`, „Umstieg auf UPB Sync“, „Test-Reviews und eigene Abgaben“ mit D155/D156 statt D142/D145, Live-Checks L2/L3, Aufräumen nach §3.4, Kodierdienst ohne memfd und `VIDEO_MAX_MIB`, Umstellung ohne `--dry-run`, Syncthing-Abschnitt mit `.stignore` `(?d).tmp-*` und dem Satz, dass eine vom Nutzer angelegte `data/.stignore` unberührt bleibt (F10); `template.env`; UD13) | `uv run pytest tests/test_contract_docs.py tests/test_repository_layout.py -q` grün; `check-contracts` 0 |
| 10 | Abnahme: volle Suite, Docker-Abnahme, unabhängiges Codereview (D71) | §11 |

## 10. Risiken

| # | Risiko | Gegenmaßnahme |
|---|---|---|
| R1 | Ein Phasenwechsel wird verpasst (Kursseite ohne Aktivitätsdaten und ICS ohne Override; Lehrende ändern Review-Optionen ohne Phasenwechsel) und das Review bleibt auf dem Stand vor Testende | Annahme (i) offen gelegt (O19, O22); Bewertungsänderung lädt ohnehin neu; der Nutzer kann neu laden, indem er `review-<k>.md` löscht (Bedingung d); Live-Check L3 |
| R2 | Ein gelöschtes oder bearbeitetes Review löst bei jedem Lauf einen P12 aus, falls der Nutzer die Datei immer wieder ändert | gewollt nach Garantie 4; je Versuch höchstens ein P12 je Lauf |
| R3 | Erster Lauf nach dem Update lädt jedes vorhandene Review einmal (Einträge ohne neue Felder): je Versuch ein `attempt_reviewed` | einmalig; im Abschluss und im README genannt |
| R4 | P7 aus P12 lädt eine Datei mit Nebenwirkung | nur `question` (ohne `export`, `preview`) und `mod_quiz/feedback`, Belegkette request-policy §3.1; UD2 |
| R5 | Löschen in `review-<k>/` trifft Nutzerdateien | nur Dateien mit State-Eintrag; Symlinks nie verfolgt; UD7 |
| R6 | Ältere Builds lesen den State nach Schritt 4 nicht mehr | wie quiz-submissions R8: Rückweg nur mit Sicherung |
| R7 | Ein Operator vergisst §3.4, das Volume `upb-sync_submissions` bleibt liegen | wirkungslos, nur Platz; README-Hinweis |
| R8 | Eine vergessene alte Auswahlvariable aus D77 macht aus einem Pilot einen Gesamtlauf | vom Nutzer mit D157 entschieden; README nennt es wie bei D133 |
| R9 | `online-text.md` verschwindet, weil der Parser den Online-Text nicht erkennt | nur bei vollständig gelesener Seite; ein nicht erkanntes Datei-Feld bleibt `submission_unknown` (Bereich unvollständig, nichts entfällt) |
| R10 | Ohne Dry-run fehlt eine Vorschau vor einer Umstellung oder einem riskanten Lauf | vom Nutzer so entschieden (D158); Journal und Wiederaufnahme bleiben; Rückweg über Sicherung von `state/` und `data/` |
| R11 | Die Arbeitsdatei füllt `state/` bei einem sehr großen Video | Platzregel vor dem Start; `state_full` wartet mit Abstand, zählt nicht zu D63 und verwirft nie, also kein Neudownload in dasselbe volle `state/` (F5, UD21); Messung vor dem Löschen der Arbeitsdatei |
| R12 | Syncthing überträgt eine halbe `.tmp-<8 hex>` aus `data/` | `.stignore`-Empfehlung (provisorisch); Aufräumen alter Reste durch den Sync; das betrifft heute schon jede Datei |
| R13 | Das Aufräumen in `data/` trifft eine Datei des Nutzers mit genau dem Namen `.tmp-<8 hex>` | enges Muster, nur reguläre Dateien; im README genannt |

## 11. Definition of Done

- `uv run pytest -q` grün ohne Netz; jede Zeile UD1–UD22 hat einen Test; QS1–QS14 bis auf die entfernten Teile von
  QS11 und die in UD4 ersetzten Teile von QS8 weiter grün.
- spec §7.3 Katalog nach UD13; `check-contracts` 0; `git grep` nach §3.1 ohne Rest.
- Docker-Abnahme durch einen Subagenten, Root nimmt ab, ohne Uni-Verkehr (`network_mode: none`): drei Images bauen;
  `docker compose config` ohne `submissions`, die alten Auswahlvariablen aus D77, `SYNC_DRY_RUN` und `VIDEO_MAX_MIB`;
  `initialize-storage` mit drei frischen Volumes Exit 0; `docker run --rm upb-sync:local --help` ohne `--dry-run`;
  Wurzel mit `submissions/` und altem Abgabe-Wurzelordner → beide unberührt; `encode-videos` mit schreibgeschütztem Root-Dateisystem
  und getrennten Volumes `data` und `state` kodiert einen synthetischen Auftrag (120 s): Arbeitsdatei nur unter
  `state/encoding-work/`, Übernahme nach `data/`, danach keine Reste; `docker kill` während der Kodierung und während
  der Übernahme → nach dem Neustart keine Reste unter `state/encoding-work/`, nach dem nächsten Sync keine
  `.tmp-<8 hex>` in `data/`.
- Live-Check durch den Nutzer (Anleitung im Abschluss und im README):
  - L1′: Zweiter Lauf ohne Änderung am Test → im Log kein P12, je Versuch `review_unchanged`.
  - L2′: Aufgabe mit Abgabe → `my-submission/` wie bisher, kein `submissions/`.
  - L3: Test mit Bild in einer Frage → Datei in `review-<k>/`, Link in `review-<k>.md` öffnet sie auf dem Gerät.
  - Danach §3.4.
- Unabhängiges Codereview (D71) ohne high/critical.

## 12. Entschiedene und offene Fragen

- Entschieden (Nutzer 2026-11-05): D153–D159 im Grundsatz; D146–D149, D151; D152 auf `main` schon entschieden.
- Root-Annahmen. Je Annahme die Optionen für die Rückfrage; die Empfehlung ist zugleich die umgesetzte Annahme
  (Review-Runde 1, F6). **Bestätigt** (Nutzer 2026-11-06: „I approve your suggestions.“): Option A für D155 (i)–(iv),
  D156 (a), (b), D158 und D159 (a)–(d), dazu D160; D159 (d) in der Fassung nach Code-Review Runde 1 (UD-R1: nur
  journalisierte eigene Temp-Dateien). D159 (7) entschied der Nutzer nach Code-Review Runde 3 (2026-11-06): Reste
  löschen, keine Quarantäne. **Weiter provisorisch:** D154 (5).

| Annahme | Option A (empfohlen, umgesetzt; außer D154 (5) bestätigt 2026-11-06) | Option B | Grund für A |
|---|---|---|---|
| D154 (5) altes Mount-Ziel `/srv/upb-sync/submissions` | wirkungslos, kein Fehler | Exit 4 wie `old_mount_path`, bis der Eintrag aus dem Override entfernt ist | nichts liest oder schreibt dort; ein Abbruch würde nur den Sync stoppen |
| D155 (i) Schließtermin fehlt auf der Kursseite | Termin `closes` aus `events.json` (ICS/Monatsansicht), sonst kein Schließtermin | dann jeden Lauf neu laden, bis ein Termin bekannt ist | B kostet je Versuch und Lauf ein `attempt_reviewed`, das der Nutzer gerade vermeiden will |
| D155 (ii) „Abgeschlossen“ unlesbar | erstes Laden zählt als „direkt danach“, der nächste Lauf lädt einmal nach | nie nachladen, Fenster von 2 min ignorieren | ein Request je Versuch und nur einmal; wöchentliche Läufe treffen das Fenster kaum |
| D155 (iii) lokale Review-Datei fehlt oder ist geändert | neu laden | nicht neu laden, die Datei bleibt weg bzw. geändert | geht über den Optionstext hinaus (dort nur neuer Versuch, Bewertung, Phase). Gerechtfertigt durch Garantie 4 (lokale Änderungen in `data/` werden zurückgesetzt) und durch den Nutzer selbst: Er löst den Request aus, ohne Änderung keiner |
| D155 (iv) Versuch ohne geladenes Review (offen, nicht freigegeben) | jeden Lauf anfragen | erst nach einem Phasenwechsel wieder anfragen | Umleitungen schreiben kein Moodle-Log (`review.php` Z. 72–79 vor Z. 139); ein offener Versuch kann jederzeit enden |
| D156 (a) Lesart „Medien“ | nur PANDA-Dateien aus `pluginfile.php`; YouTube und ViMP bleiben Links | auch YouTube über `yt-dlp` (P12 als Herkunft für Y1) | keine neue Herkunft für `yt-dlp`; YouTube ist im Review nur eingebettet |
| D156 (b) Fragetyp-Dateien `qtype_*` (z. B. Drag-and-drop-Bilder) (F9) | bleiben Links | zusätzlich eine feste Liste von Kern-Fragetypen unter derselben Bindung an Nutzung und Slot: `qtype_ddimageortext`, `qtype_ddmarker`, `qtype_ddwtos`, `qtype_essay`, `qtype_gapselect`, `qtype_match`, `qtype_multichoice`; deren `*_pluginfile()` ruft nur `question_pluginfile()` auf (z. B. `question/type/ddimageortext/lib.php` Z. 40–44) | engste Regel; jede Komponente ist eigener Code und erweitert P7. B ist belegt und kann ohne neue Recherche folgen, wenn der Nutzer Drag-and-drop-Bilder lokal braucht |
| D158 Lesart „Dry-run“ | ganz entfernen (CLI, Env, Storage, Migration, F-Bericht `mode`) | nur `SYNC_DRY_RUN` entfernen, `--dry-run` für Entwickler behalten | ein halber Dry-run hält alle Zweige am Leben, die der Nutzer nicht braucht |
| D159 (a) Ort der Arbeitsdatei, Lesart „sync folder“ | `state/encoding-work/` (nicht gespiegelt, auf dem Volume `state`) | außerhalb der ganzen Ablage, z. B. ein `tmpfs` im Container | B liegt im RAM und braucht wieder eine Größengrenze, also das, was der Nutzer abschaffen wollte; A ist nur durch den Platz auf dem Volume begrenzt; Reste nach einem Absturz räumt der Start auf |
| D159 (b) voller Platz | `state_full` mit Abstand, ohne Zählen nach D63, nie verwerfen (Abweichung von D63) | wie jeder I/O-Fehler nach D63, nach drei Fehlschlägen verwerfen | B lädt das Original neu in dasselbe volle `state/` (F5) |
| D159 (c) sichtbare `.tmp-<8 hex>` in `data/` | README empfiehlt `.stignore` `(?d).tmp-*` | Temp-Datei außerhalb von `data/` und Kopie per Umbenennen | B ist zwischen den Volumes `data` und `state` nicht atomar (`EXDEV`) |
| D159 (d) Reste `.tmp-<8 hex>` in `data/` | der Sync löscht sie unter der Ablagesperre, nur reguläre Dateien an Pfaden mit Journal-Eintrag (UD-R1; D159 (7), vom Nutzer entschieden 2026-11-06) | liegen lassen, Nutzer räumt auf | sonst wandern halbe Dateien dauerhaft über Syncthing |

- Offen: O16, O19, O22 (Live-Check).

## Abschluss

### Auftrag

Nutzerentscheidungen vom 2026-11-05 (D153–D159, Zitate in decisions.md) nach diesem Plan, Schritte 1–10, Tests
UD1–UD22; provisorische Annahmen nach §12 jeweils Option A. Umgesetzt ab Plan-Commit `82fcfca` (Spec-Paket
`user-decisions-spec`, gemergt in `6ef1512`). Auftrag des Root: Test zuerst mit Rot/Grün je Schritt, systematische
Fehlerinjektion an jedem Kill-Punkt jedes Löschens und Verschiebens (Review-Medienordner, Arbeitsdatei und Übernahme
nach `data/`, Aufräumen der `.tmp-`), Policy-Tests für P12 → P7, Docker-Abnahme nach dem Muster des Kalender-Harness.

### Basis und Commits

Basis `6ef1512` (`pkg/user-decisions/start`, leichter Tag), Branch `feat/user-decisions`.

| Commit | Schritt | Inhalt |
|---|---|---|
| `057a385` | 1 | `feat(net)`: P7 aus P12 (`FromReview`, zweite P7-Zeile), UD1, UD2 |
| `91c72f0` | 2 | `feat(panda)`: Review nur bei Änderung (`review_phase.py`, Manifest-Felder), UD3–UD5 |
| `33c893a` | 3 | `feat(panda)`: Review-Dateien in `review-<k>/`, UD6–UD8, UD15, Kill-Matrix |
| `918ee6d` | 4 | `refactor(storage)!`: `submissions/` entfernt, UD9, UD10, UD12, UD16 |
| `6dc9586` | 5 | `fix(panda)`: `online-text.md` wie jede erzeugte Datei, UD11 |
| `d85b150` | 6 | `revert`: Umstiegssperren aus D77 entfernt, UD14 |
| `b204350` | 7 | `refactor!`: kein Dry-run, UD17 |
| `80a868b` | 8 | `feat(encode-videos)!`: Arbeitsdatei unter `state/`, UD18–UD22, Kill-Matrix |
| `a3901ff` | 9 | `docs`: README, D160, Logwerte (UD13) |
| (dieser) | 10 | `docs(user-decisions)`: Abschluss |

### Abnahme (beobachtet)

Rot wurde je Schritt vor der Umsetzung gemessen (Schritte 2 und 3 zusätzlich mit den neuen Tests gegen den
Code des Vorschritts in einem Wegwerf-Worktree).

| Schritt | Rot | Grün |
|---|---|---|
| Basis | – | Suite 3257 passed (262 s) |
| 1 | `packages/core/tests/net`: 689 failed, 253 passed (`check()` kennt `review` nicht) | net + Policy: 943 passed |
| 2 | Phase: Sammelfehler (Modul fehlt); `test_run_panda.py`, `test_manifest.py`: 26 failed, 87 passed | panda, storage, net, contract docs: 1543 passed |
| 3 | 11 failed, 6 errors, 178 passed (Leser, Ablage, Kill-Datei) | Kill-Datei 10 passed (437 s); Bereich 2309 passed |
| 4 | UD9/UD10/UD12: 5 failed, 1 passed; Vollauf mit Abgabeordner: 1 failed | Suite ohne Review-Kill-Datei 3409 passed |
| 5 | UD11: 2 failed, 1 passed | panda: 283 passed |
| 6 | UD14: 7 failed | Suite ohne Review-Kill-Datei 3407 passed |
| 7 | UD17: 8 failed | Suite ohne Review-Kill-Datei 3393 passed |
| 8 | UD18–UD22 und Aufräumen: 19 failed, 5 passed | Suite ohne Review-Kill-Datei 3408 passed; Kodier-Kill-Datei 4 passed |
| 9 | Logwerte sofort grün (Prüfer kennt das Muster) | contract docs, layout, log: 73 passed |

Endstand auf `a3901ff`: volle Suite **3419 passed in 801 s** (mit beiden Kill-Matrizen). `rename_to_english.py
check` 0 Befunde, `check-contracts` 0 Befunde, `uv lock --offline --check` ohne Änderung, `git diff --check` sauber.
Die Suite ist um rund 9 min länger; davon tragen die Review-Kill-Matrix gut 7 min und die Kodier-Matrix wenige
Sekunden. Den größten Teil der Laufzeit kostet `SecretRegister.contains` (Profil), das Paket `secret-check-speed`
verkürzt sie.

**Fehlerinjektion** (`tests/helpers/kills.py`): Jede mutierende Dateioperation des Moduls
`upb_sync_core.storage.storage` (anlegen/öffnen zum Schreiben, `write`, `fsync`, `ftruncate`, `os.replace`,
`RENAME_NOREPLACE`, `unlink` auch über `Path.unlink`, `mkdir`, `rmdir`, `rmtree`) ist ein nummerierter Punkt. Ein Kill
lässt danach nichts mehr auf die Platte (auch keine Aufräumpfade); `torn` schreibt die Hälfte; `OSError` wirkt einmal.

| Bereich | Punkte | Fälle | Prüfung nach dem Fall | Ergebnis |
|---|---|---|---|---|
| Review-Medien (UD7): Download, Ersetzen, Löschen in `review-1/`, State-Speichern, `rmdir` | 134 (44 write, 40 fsync, 22 create, 18 rename, 9 unlink, 1 rmdir) | Kill an jedem Punkt, torn an jedem `write`, `OSError` EACCES/ENOSPC/EIO an jedem Punkt: 580 | jede Datei in `review-1/` eine vollständige alte oder neue Fassung, `review-1.md` alt oder neu (nach Fehler vollständig mit kanonischem Link); nach Aufräumen der `.tmp-` und einem sauberen Lauf exakt der Stand ohne Kill (`data/` ohne `.tmp-`, Manifest-Eintrag, Dateieinträge) | 0 Befunde |
| Review-Medien, echter SIGKILL | 2 Phasen | vor `os.replace` einer Review-Datei, nach dem Löschen einer entfallenen | nach Aufräumen und zwei Läufen = Referenz | grün |
| Umzug mit `review-<k>.md` und `review-<k>/` (UD8) | je Szenario alle Umbenennungen, Saves, Journal | 7 Szenarien | nach zwei Läufen = Lauf ohne Kill | grün |
| Kodierauftrag (UD18): Arbeitsdatei, Dienststand, Kopie nach `.tmp-` neben dem Ziel, `fsync`, `os.replace`, State-Commit, Löschen von Rohdatei und Arbeitsdatei | 32 (12 write, 8 fsync, 5 create, 4 rename, 2 unlink, 1 mkdir) | Kill, torn, `OSError` ×3: 140 | Ziel alt oder neu vollständig, nie halb; Neustart: keine `ffmpeg-*.mp4`; Auftrag fertig wie ohne Kill; danach keine `.tmp-` in `data/` | 0 Befunde; an 2 Punkten (nach dem Commit: `fsync`, `unlink` der Rohdatei) bleibt eine unreferenzierte Rohdatei, siehe unten |
| Kodierauftrag, echter SIGKILL | 3 Phasen | während `ffmpeg` schreibt (Ersatz schreibt halb und hängt), während der Kopie, nach `os.replace` | Neustart und nächster Sync = Referenz | grün |
| Aufräumen `.tmp-<8 hex>` (UD20) und Arbeitsreste | Einzelfälle | Muster, Symlink, Ordner, Großbuchstaben, 9 Hex, Endung, `.stignore`, `OSError` | nur reguläre Dateien mit genau dem Muster | grün |

### Docker-Abnahme

Auf `a3901ff` mit einem Wegwerf-Harness (`.local/agents/scratch/user-decisions/docker_acceptance.py`, nicht
versioniert): `git clone --no-hardlinks` in `/tmp`, eigenes Compose-Projekt `upbudaccept<hex>`, Wegwerf-Tags für
jedes gebaute Image (Abbruch, falls ein Dienst ein Produktions-Tag nutzen würde), nur projekteigene Volumes, kein
Bind-Mount, `sync` mit `network_mode: none`, synthetische `.env` und Eingaben. Ergebnis: **32 passed, 0 failed**
(Lauf `upbudaccept56436512`); danach 0 Container, 0 Volumes, 0 Images des Projekts übrig.

- Build aller fünf Dienst-Images mit Wegwerf-Tags: Exit 0.
- `docker compose config`: 0 Treffer für `submissions`, die zwei alten Auswahlvariablen aus D77, `SYNC_DRY_RUN`,
  `VIDEO_MAX_MIB`; Volumes genau `data`, `logs`, `state`.
- `initialize-storage` mit drei frischen Volumes: Exit 0, genau drei Volumes.
- `docker run --rm <sync-Image> --help`: Exit 0, ohne `--dry-run` und ohne `submissions`.
- Wurzel mit `submissions/` und altem Abgabe-Wurzelordner (je Dateien, schreibgeschützter Ordner, Symlink; zwei
  zusätzliche Projekt-Volumes): Sync-Lauf Exit 1 (Netz gesperrt, erwartet), kein Exit 4; alle 12 Einträge mit Namen,
  Modus, mtime und Bytes unverändert.
- `encode-videos` (Root-Dateisystem schreibgeschützt, getrennte Volumes `data` und `state`) kodiert einen
  synthetischen 120-s-Auftrag: die Deskriptoren des laufenden `ffmpeg` unter der Wurzel zeigen nur auf
  `state/encoding-work/ffmpeg-*.mp4` und die Rohdatei, nie auf `data/`; Übernahme nach `data/` (≈ 25 MB); danach keine
  Arbeitsdatei und keine `.tmp-` mehr.
- `docker kill` während `ffmpeg` schreibt: die Arbeitsdatei bleibt liegen; nach `up -d` ist sie weg, der Auftrag wird
  fertig.
- `docker kill` während der Übernahme (Testhaken im echten Dienstcode pausiert nach dem ersten Stück in
  `.tmp-<8 hex>`): nach dem Neustart ist der Auftrag fertig, keine Arbeitsdatei; die `.tmp-` liegt bis zum nächsten
  Sync in `data/`; der nächste Sync entfernt sie (`step=temp_cleanup`, `count` 1), 0 Netzantworten.

Ein erster Lauf (`upbudaccept197bc0fd`) hatte 4 FAIL durch Fehler im Harness (Sonde in einem fremden Container sah
die Prozesse von `encode-videos` nicht; falsche erwartete Eintragszahl 10 statt 12); nach der Korrektur der zweite
Lauf wie oben.

### Abweichungen und Ausformungen

- **D160 (Root-Annahme, vom Nutzer bestätigt 2026-11-06):** Ein neu geladenes Review erhält `sha256` erst, wenn alle genannten Dateien
  bestätigt sind und `review-<k>/` aufgeräumt ist; bis dahin gilt es als geändert, und der nächste Lauf lädt es neu
  (ein weiterer `attempt_reviewed` je Lauf, solange ein Download scheitert). Sonst würde eine gescheiterte Datei nie
  nachgeholt. Deckt auch Abbruch und Fehler zwischen Schreiben und Aufräumen ab.
- **Symlink am Pfad eines Review-Dateieintrags (UD7, F7):** Der Plan erwartet „Eintrag entfällt, `not_regular`“. Ein
  Symlink an einem verfolgten Pfad stoppt aber schon vorher alle Downloads des Kurses (bestehende Regel: Symlinks
  in verfolgten Pfaden sind `path_invalid`, `media/sync.py` `_index`). Folge: Nichts wird verfolgt oder gelöscht,
  Ziel unberührt, der Eintrag bleibt, der Kurs ist unvollständig, bis der Nutzer den Link entfernt. Für einen
  Ordner am Pfad gilt die Planregel (Eintrag entfällt, `not_regular`). Der Test hält beides fest.
- **Umbenannter Test:** Ein Review wird nicht neu geladen, nur weil der Test umbenannt wurde (kein Auslöser nach
  D155); die Überschrift von `review-<k>.md` behält den Namen des letzten Ladens. README nennt das.
- **`state_full` nach `ffmpeg`:** gilt für jedes `ffmpeg_error` bei weniger als 256 MiB frei, auch für eine
  ungültige Ausgabe mit Exit 0 (gleicher Fehlercode, eine abgeschnittene Ausgabe bei vollem Platz ist dort
  wahrscheinlich). Plan: „Exit ≠ 0“.
- **`temp_cleanup`** wird nur bei `count > 0` geloggt. **`state_full`** loggt als `step=job_retry`.
- **Katalog und F-Bericht in spec §7.3** änderten sich in den Schritten 4, 6, 7 und 8 statt in Schritt 9, weil EC4
  sie gegen den Code prüft. Zahl im Titel 129 → 124.
- **Tests in eigenen Dateien:** Kill-Matrizen in `test_review_media_kills.py` (wie geplant) und
  `services/encode-videos/tests/test_work_file_kills.py` (Plan: in `test_encoding_service.py`); `test_memfd.py` ist
  durch `packages/core/tests/media/test_work_file.py` ersetzt. Der Test-Server setzt `Date` jetzt über
  `Testserver.date` (eigene Route gewinnt); `PandaScenario` kennt `activity_dates`, `grade_cells` und `feedback`; der
  Ersatz-`ffmpeg` kennt den Modus `halb` und `running()`.
- **Golden** `storage-readability.json` mit `GOLDEN_WRITE=1` neu geschrieben (UD16): `submissions` weg,
  `review-1/skizze.png` und die Review-Felder dazu, sonst unverändert.
- **`english_words.toml`:** neue englische Wörter in einer eigenen Zeile am Ende der Liste (Konflikt mit
  `perf/secret-check-speed` löst der Root bei der Integration).
- **Gefundene Fehler außerhalb des Pakets** (in `.local/agents/bugs.md`): (1) „Schließt:“ auf der Kursseite wird nie
  erkannt (`casefold()` macht aus ß ss; `review_phase` liest das Label deshalb mit `lower()`, die Integrationstests
  nutzen „Geschlossen:“); (2) eine Rohdatei bleibt unreferenziert liegen, wenn der Kodierdienst nach dem
  State-Commit und vor dem Löschen der Rohdatei stirbt (besteht seit Medien-zweistufig; die Matrix prüft, dass es nur
  diese zwei Punkte sind).

### Annahmen und Bestätigung

D155 (i)–(iv), D156 (a) und (b), D158 (Lesart), D159 (a)–(d) jeweils Option A aus §12 und D160: vom Nutzer bestätigt
(2026-11-06, Zitat: „I approve your suggestions.“; gezeigt waren die Vorschläge, sie wie umgesetzt zu behalten, D159
(d) in der Fassung nach UD-R1). decisions.md D155, D156, D158, D159 und D160 stehen auf „entschieden (Nutzer
2026-11-06)“, spec, request-policy, README und §12 sind nachgezogen. D157 war schon entschieden. Weiter provisorisch:
D154 (5) (altes Mount-Ziel `/srv/upb-sync/submissions` wirkungslos statt Exit 4) und, neu nach Code-Review
Runde 2, D159 (7) als Quarantäne; der Nutzer entschied es nach Runde 3 anders (2026-11-06, löschen, siehe
Review-Runden).

### Nutzerentscheidungen

D153–D159 (2026-11-05). Keine neue Rückfrage während der Umsetzung.

### Live-Check und Aufräumen durch den Nutzer

L1′, L2′, L3 und das Aufräumen der Volumes `upb-sync_submissions` (und des alten Abgabe-Volumes aus D130) stehen im
README („Test-Reviews und eigene Abgaben“, „Aufräumen nach dem Update“). Der erste Lauf nach dem Update lädt jedes
vorhandene Review einmal (R3).

### Integration von `main`

`main` 2b63202 per `git merge --no-ff` in den Branch (`d40a89f`, `chore(user-decisions): merge main into
feat/user-decisions`): `secret-check-speed` (080a7c9: `register.py`, Tests, `english_words.toml`),
`operator-config-spec` (2013a1c, nur Doku, D170–D176) und `download-passes-spec` (2b63202, nur Doku, D180–D182).
Konflikte: `scripts/dev/english_words.toml` (beide Wortlisten behalten, das doppelte „margin“ einmal) und
`docs/decisions.md` (D160 vor D170–D176 und D180–D182, D160 einmalig); `docs/spec.md` ohne Konflikt. `main` änderte
keine Compose- oder Docker-Datei, daher keine neue Docker-Abnahme. Nach der Integration (Baum von `d40a89f`): volle
Suite **3597 passed in 584 s** (vorher 3419 in 801 s; die schnellere Secret-Prüfung verkürzt vor allem die
Kill-Matrizen), `rename_to_english.py check` 0 Befunde, `check-contracts` 0 Befunde, `uv lock --offline --check` ohne
Änderung. `git merge-base --is-ancestor main feat/user-decisions` gilt.

### Review-Runden

**Runde 1 (Codex, 2026-11-06): „nicht freigabefähig“**, Befunde in `.local/agents/reviews/user-decisions-r1.json`
(Request-Sicherheit, Regel P12 → P7 und Secret-Schutz als tragfähig beurteilt). Alle drei Befunde test-first
behoben:

| Befund | Schwere | Rot (vor der Änderung) | Behebung | Grün |
|---|---|---|---|---|
| UD-R1: Aufräumen löscht jede `.tmp-<8 hex>` in `data/` nur nach dem Namen, auch eine Datei des Nutzers (Codex: `removed=1`) | high | `test_storage.py` `-k 'ud_r1 or ud20'`: 6 failed | Journal `state/temp-journal/`: je Temp-Datei in `data/` ein Eintrag mit Temp- und Zielpfad (vor dem Anlegen, `O_EXCL`, `fsync` von Datei und Ordner), danach Gerät und Inode; Eintrag weg nach Umbenennen bzw. Abbruch. Das Aufräumen entfernt nur die eingetragene Temp-Datei mit dem eingetragenen Inode, solange das Ziel diesen Inode nicht trägt (sonst ist die Umbenennung geschehen und der Eintrag nur veraltet), ohne Inode-Zeile nur eine leere Datei (Kill zwischen Anlegen und Inode-Eintrag), sonst nichts; ein Name ohne Eintrag wird nie berührt. Zusätzlich: `write_stream` wählt einen freien Namen und entfernt im Fehlerfall nur eine selbst angelegte Temp-Datei (vorher hätte `open(…, "xb")` mit `FileExistsError` eine gleichnamige Datei des Nutzers gelöscht). D159 (7), spec §5.2, README nachgetragen | 43 passed |
| UD-R2: Speichern nach dem Neuladen nutzt `phase_at()` statt der monotonen Regel; `after_close` fällt zurück, ein bekannter Schließtermin geht verloren | medium | `test_review_phase.py`, `test_run_panda.py` `-k ud_r2`: 2 failed (`ImportError`, `KeyError: 'close'`) | `review_phase.stored_phase()`: dieselbe Regel wie `current_phase()`; fehlt der Termin in diesem Lauf, bleibt der gespeicherte | 140 passed (panda Phase, Lauf, Reviews) |
| UD-R3: `ENOSPC` beim Öffnen der Arbeitsdatei nach der Versuchsmarke und außerhalb der Fehlerbehandlung; der nächste Tick zählt `encoding_crash` nach D63 | medium | `test_encoding_service.py` `-k ud_r3`: 2 failed (`OSError` aus `tick`) | Arbeitsdatei vor der Versuchsmarke öffnen; ein Fehler ist wie `state_full` (Abstand, keine D63-Zählung, nie verwerfen), `comparison=state_full` bei ENOSPC/EDQUOT, sonst `work_file` | 2 passed (drei Fehlschläge und ein Neustart verwerfen nicht) |

**Fehlerinjektion nach Runde 1:** Das Injektionsmodell zählt jetzt auch `os.ftruncate` in `ffmpeg_stream` und die
Journalschritte. Review-Medien: 158 Punkte (50 write, 49 fsync, 28 create, 18 rename, 12 unlink, 1 rmdir), 682 Fälle;
Kodierauftrag: 41 Punkte (14 write, 11 fsync, 7 create, 4 rename, 3 unlink, 1 mkdir, 1 truncate), 178 Fälle; neu ein
Schreibvorgang nach `data/` für sich (alle Punkte, torn, EACCES/ENOSPC/EIO) mit einer gleichnamigen Datei des
Nutzers daneben: danach alte oder neue Fassung, kein Rest, kein Journal-Eintrag, Nutzerdatei bytegleich. Alle ohne
Befund; die beiden bekannten Punkte der unreferenzierten Rohdatei (bugs.md) bleiben. **Grenze des Modells:** Die
Schreibzugriffe des `ffmpeg`-Kindprozesses sind keine einzelnen Punkte (dafür der echte SIGKILL während `ffmpeg`
schreibt), `shutil.rmtree` ist ein Punkt (die Review-Medien benutzen es nie, `delete_file` löscht nur reguläre
Dateien).

**Nach Runde 1** (Commits `67f76f9` fix, `9468991` docs) wurde `main` 0e80fad (`json-surrogate-check`: `register.py`,
Secret-Tests, `sources/panda/session.py`) per `git merge --no-ff` integriert (`6a86e50`, ohne Konflikt; `session.py`
mit `note_reply` sauber zusammengeführt). Auf dem Baum von `6a86e50`: volle Suite **3678 passed in 668 s** (parallel zur
Docker-Abnahme gelaufen), `rename_to_english.py check` 0, `check-contracts` 0, `uv lock --offline --check` ohne
Änderung. Weil UD-R1 das Schreiben nach `data/` im Image ändert, lief die Docker-Abnahme erneut (Harness wie oben,
Projekt `upbudacceptb8451f5c`): **32 passed, 0 failed**, darunter Kill während der Übernahme → der nächste Sync
entfernt die journalisierte `.tmp-` (`temp_cleanup` count 1); danach keine Projektreste.
`git merge-base --is-ancestor main feat/user-decisions` gilt.

**Runde 2 (Codex, 2026-11-06): „nicht freigabefähig“**, Befunde in `.local/agents/reviews/user-decisions-r2.json`;
UD-R2 und UD-R3 als behoben bestätigt. Behoben test-first in `7f80e97` (Code) und `3b5e96d` (Doku):

| Befund | Schwere | Rot (vor der Änderung) | Behebung | Grün |
|---|---|---|---|---|
| UD-R1 (weiter offen): Gerät und Inode sind kein Eigentumsnachweis; Codex legte an einem eingetragenen Pfad eine Nutzerdatei an, das Dateisystem vergab den Inode neu, das Aufräumen löschte sie; ebenso eine leere Nutzerdatei ohne Inode-Zeile | high | `test_storage.py` `-k 'ud_r1 or ud_r5 or ud20'`: 15 failed, 3 passed (u. a. Codex-Repro, leere Datei, EXDEV-Kopie, Quarantäne-Kill-Matrix) | Kein Löschen mehr: Was an einem eingetragenen Pfad liegt, verschiebt der Sync nach `state/temp-quarantine/` (Umbenennen; zwischen den Volumes Kopie, `fsync`, dann Löschen der Quelle, `comparison=copied`), mit Notiz `<name>.path`; Warnung `temp_quarantine` mit `count`; aus der Quarantäne löscht kein Dienst. Journal-Einträge sind nur noch eine Zeile (Temp-Pfad). D159 (7) mit Optionen (a) Quarantäne (umgesetzt), (b) Löschen mit Inode-Nachweis (verworfen), (c) nie aufräumen, als provisorische Root-Annahme; README nennt das Restrisiko und wie der Operator die Quarantäne ansieht, zurückholt und leert. 128-Bit-Namen: nicht umgesetzt (die Quarantäne zerstört nichts; das Format `.tmp-<8 hex>` steht in spec, README und `.stignore`-Empfehlung) | `test_storage.py` 55 passed |
| UD-R4: Versuchsmarke, ihr Speichern und `job_start` vor dem schützenden `try/finally`; ENOSPC beim Speichern ließ Arbeitsdatei und Deskriptor zurück | medium | `test_encoding_service.py` `-k ud_r4`: 1 failed (Arbeitsdatei bleibt) | Marke, Speichern und Logzeile innerhalb des `try/finally`, das die Arbeitsdatei immer schließt und entfernt | `services/encode-videos/tests` 125 passed |
| UD-R5: Ziffern von Gerät und Inode ohne Längengrenze außerhalb der Fehlerbehandlung (5000 Ziffern → `ValueError`) | medium | in der UD-R1-Rotzahl enthalten (8 Fälle `test_invalid_journal_entries_touch_no_file_ud_r5`) | Eintrag begrenzt (8192 Bytes) und streng gelesen (genau eine Zeile UTF-8, Pfad unter `data/` mit Namen `.tmp-<8 hex>`); ein zerrissener, kaputter oder fremder Eintrag fasst keine Datei an und geht mit Warnung `comparison=journal_invalid` | wie UD-R1 |

**Fehlerinjektion nach Runde 2:** Review-Medien 149 Punkte (47 write, 46 fsync, 25 create, 18 rename, 12 unlink, 1
rmdir), 643 Fälle; Kodierauftrag 38 Punkte (13 write, 10 fsync, 6 create, 4 rename, 3 unlink, 1 mkdir, 1 truncate), 165
Fälle; ein Schreibvorgang nach `data/` mit Nutzerdatei daneben 11 Punkte, 47 Fälle (in der Quarantäne nur Bytes des
eigenen Schreibens); das Verschieben in die Quarantäne selbst 7 Punkte (Umbenennen) bzw. 12 Punkte (EXDEV-Kopie), 28
bzw. 48 Fälle (nach einem zweiten Aufräumen kein Rest in `data/`, kein Eintrag, die Bytes mindestens einmal vollständig in
der Quarantäne, Nutzerdatei unberührt). Alle ohne Befund.

**Abnahme nach Runde 2** (Baum von `7f80e97`, Doku `3b5e96d`): volle Suite **3691 passed in 650 s**,
`rename_to_english.py check` 0, `check-contracts` 0, `uv lock --offline --check` ohne Änderung. Docker-Abnahme erneut,
weil sich das Aufräumen geändert hat (Projekt `upbudacceptdcebc5da`, Commit `3b5e96d`): **33 passed, 0 failed**, neu
geprüft: Warnung `temp_quarantine` count 1 mit `comparison=copied` (getrennte Volumes `data` und `state`), die
verschobene Datei samt Notiz liegt in der Quarantäne, das Journal ist leer; danach keine Projektreste.

**Runde 3 (Codex, 2026-11-06):** UD-R1 bis UD-R5 als behoben bestätigt; zwei neue Verlustwege in der Quarantäne:
UD-R6 (medium, `os.rename` in die Quarantäne ersetzt eine vorhandene Datei ohne Notiz) und UD-R7 (high, auf dem
EXDEV-Weg wird nach der Kopie der Quellpfad gelöscht; hat ein fremder Schreiber die Datei dazwischen ersetzt, geht die
neue Datei verloren), dazu unbegrenzt wachsende Teilkopien. Eine test-first begonnene Behebung (Übernahme per Umbenennen
in `data/` auf einen eingetragenen Namen, `rename_noreplace`, `.partial`) war grün (Suite 3695 passed), wurde aber nicht
committet und verworfen, weil der Nutzer die Richtung änderte.

**Nutzerentscheidung D159 (7) (2026-11-06):** „Ich verstehe das Problem nicht? Temp files können gelöscht werden, weil
wir es ja einfach noch mal syncen können.“ Damit entfällt die Quarantäne: Zu Beginn jedes Laufs löscht der Sync die
reguläre Datei an jedem eingetragenen Pfad, nie einen Ordner, nie über einen Symlink; was keinen Eintrag hat, bleibt.
Behalten: das Journal (nur eingetragene Pfade), das begrenzte und strenge Lesen der Einträge (UD-R5) und der Schutz der
Arbeitsdatei (UD-R4). UD-R6 und UD-R7 sind gegenstandslos, weil es kein Umbenennen in die Quarantäne und keine
EXDEV-Kopie mehr gibt. Restrisiko, vom Nutzer angenommen: Liegt nach einem Abbruch genau an einem eingetragenen, zufällig
gewählten Temp-Pfad eine Datei des Nutzers, wird sie mitgelöscht (eigener Test
`test_user_file_at_exactly_a_journaled_path_is_deleted_accepted_residual_d159_7`). decisions.md D159 (7) mit Zitat,
Optionen (a) Quarantäne (vom Nutzer verworfen) und (b) Löschen (gewählt) und Status „entschieden (Nutzer 2026-11-06)“;
README, spec §5.2 und §12 nachgezogen, die Quarantäne-Abschnitte entfernt.

| Schritt | Rot (vor der Änderung, Baum `f107745` mit Quarantäne) | Grün |
|---|---|---|
| Aufräumen löscht statt verschiebt (`a4a20b6`) | `test_storage.py`: 20 failed, 37 passed (Methode `remove_temp_leftovers`, Löschen, nur reguläre Dateien, Symlink-Ordner, UD-R5-Fälle mit neuer Logzeile, Kill-Matrizen) | `test_storage.py`, `test_cli.py`, Kodier-Kill-Datei: 141 passed |

**Fehlerinjektion nach Runde 3:** Schreibvorgang nach `data/` mit Nutzerdatei daneben 11 Punkte, 47 Fälle; das Aufräumen
selbst 2 Punkte (Löschen der Datei, Löschen des Eintrags), Kill und EACCES/ENOSPC/EIO, 8 Fälle; Review-Medien 149 Punkte,
643 Fälle; Kodierauftrag 38 Punkte, 165 Fälle. Alle ohne Befund.

**Abnahme nach Runde 3** (Baum von `e6b93f0`): volle Suite **3693 passed in 609 s**, `rename_to_english.py check` 0,
`check-contracts` 0, `uv lock --offline --check` ohne Änderung. Docker-Abnahme (Projekt `upbudaccept0c49c91f`, Commit
`e6b93f0`): **33 passed, 0 failed**; Kill während der Übernahme → der nächste Sync löscht die eingetragene `.tmp-`
(`temp_cleanup` count 1), Journal leer, keine Quarantäne; danach keine Projektreste.

Runde 4: ausstehend.
