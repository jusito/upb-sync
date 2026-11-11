# Plan paul-c2-fingerprint — was liefert C2 wirklich?

Paket `paul-c2-fingerprint`, Branch `fix/paul-c2-fingerprint`, Basis `ee7cf05` (Tag `pkg/paul-c2-fingerprint/start`).

## Auftrag

- Nutzer: Live-Läufe des Operators am 2026-11-09T11:28Z, 2026-11-10T16:28Z und 2026-11-10T22:04Z (Code `ee7cf05`, schon
  mit Browser-Headern nach D520): A1 302, A2 200, A3 POST 302, A4 302, C1 GET 200, C2 GET 200, dann `paul_login_chain`
  `comparison=c2_session_id_missing` (D480: kein `#sessionId`, weder Formular noch Skript-Weiterleitung).
- Root: (1) wertfreier Fingerabdruck einer nicht erkannten C2-Seite (und C1, wenn billig) als eine Logzeile mit festen
  Feldern; Feldnamen registrieren; Tests belegen, dass Namen, Sitzungswerte und Query nie erscheinen; Entscheidung
  D540 provisorisch. (2) Offene Kandidaten offline prüfen (C2-URL gegen Browser, `refresh`-Varianten und
  Entitäten, `cnsc`-Weitergabe, HTTP/2); nur belegte Fehler beheben, Test zuerst. (3) Volle Suite,
  `check-contracts`, `rename_to_english.py check`, `generate_locations.py --check`, `git diff --check main...HEAD`.
- Keine Live-Anfragen, kein `docker compose`, kein Lesen von `.env`, `panda.examples/`, `.local/tmp/`,
  `.local/export/` oder HAR außerhalb von `har-redacted/`.

## Befund

Werkzeuge (nur Strukturen, keine Werte): `scratch/paul-c2-fingerprint/survey.py` (Vorlagen, IDs, Titel, Formularziele,
Anzahlen), `programs.py` (referenzierte `PRGNAME`s, Wortzählungen), `apply.py` (der neue Fingerabdruck auf alle
Seiten). Material: redigierte HARs `paul_fresh_login_2026-11-10`, `paul_cal_export`, `pruefungsanmeldungen`; Seiten
unter `samples/live-2026-11-08/paul/`.

Beobachtet:

- Jede CampusNet-Seite nennt ihre Datenlotsen-Vorlage im Kommentar `filename: <name>.htm`, die Body-Klasse folgt ihr:
  `redirect_startpage_dispatch` (Body `redirect`), `currentevents` (MLSSTART), `external_pages` (anonyme Startseite),
  `week`, `month`, `scheduler_export`, `download_printed_files`, `exam_registration`, jeweils mit `head`/`foot`.
  Titel: `Universität Paderborn`, beim IdentityServer `CampusNet Login`.
- Die referenzierten `PRGNAME`s trennen die Seitenarten: angemeldete Seiten verlinken `LOGOUT`, die anonyme Startseite
  `LOSTPASS` und `CREATEACCOUNT`, die Dispatch-Seite nur `MLSSTART` (angemeldet) bzw. `EXTERNALPAGES` (anonym, #7).
- `_page_kind` auf die Browserseiten: die anonyme Startseite `EXTERNALPAGES` (#15) hätte `_script` (sie enthält
  `location.href`), MLSSTART (#59) und die C5-Antwort (#111) kein Suffix. Unser `c2_session_id_missing` ohne Suffix
  passt also nicht zur anonymen Startseite und nicht zur Dispatch-Seite; wohl aber zu einer MLSSTART-artigen Seite oder
  einer unbekannten Seite ohne Formular und Skript-Weiterleitung [V].
- Text „Wartungsarbeiten“ steht als Hinweis auf der anonymen Startseite (für einen späteren Tag als die Läufe).

Offline geprüft, keine Abweichung (Tests `test_c2_request_as_in_the_browser_paul_c2_fingerprint`, vor jeder
Code-Änderung grün):

- **C2-URL:** Der Sync sendet das Ziel aus `refresh` von C1 byteweise wie der Browser (#53 → #54):
  `/scripts/mgrqispi.dll?APPNAME=CampusNet&PRGNAME=STARTPAGE_DISPATCH&ARGUMENTS=-N<s>,-N000434,-N<t>`, Kommas wörtlich,
  Reihenfolge unverändert. Erstes Element = eigene Sitzung (wie Policy §2.4); welches Element `#sessionId` entspricht,
  bleibt wegen der Schwärzung offen (D480).
- **`refresh`-Varianten:** `0; URL=`, `0;URL=`, `0; url=`, Anführungszeichen, Leerzeichen um `;` und `=` ergeben
  dieselbe URL. Entitäten: Im Header gibt es keine (beobachtet: wörtliches `&`); ein Meta-Refresh wird von
  BeautifulSoup entschlüsselt (Fixture `logincheck.html` mit `&amp;`, grün). Da der Live-Lauf `c1_session` bestand, wurde
  `ARGUMENTS` richtig gelesen.
- **`cnsc`:** Der Cookie-Speicher hält Cookies je exaktem Host ohne Attribute; `cnsc` aus C1 geht bei C2 als einziges
  Cookie mit, bei C1 keins — wie im Browser (#53 ohne, #54 mit `Cookie`). Fehlende `Path`/`Domain`-Prüfung macht die
  Menge höchstens größer, für C2 am selben Host gleich.
- **HTTP/2:** `h2` (und `hpack`, `hyperframe`) stehen nicht im `uv.lock`; offline nicht prüfbar und nicht ohne neue
  Abhängigkeit umsetzbar. PAUL antwortet als IIS 10 mit ISAPI-DLL; ein protokollabhängiges Seitenergebnis ist
  unwahrscheinlich, aber nicht ausgeschlossen [V].
- **Zeitabstand C1→C2** (rund 51 ms im Browser): offline nicht prüfbar.

Ursache: weiter offen [V]; kein offline belegbarer Fehler.

## Fix

Nur Diagnose, kein neuer Request, keine Policy-Änderung (D540, provisorisch):

- `packages/core/src/upb_sync_core/output/paul_page.py` (neu): `fingerprint(text, content_type, session=, third=)`
  und `valid(page)`. Schlüssel in fester Reihenfolge: `size` (`empty`, `below_1k` … `below_256k`, `larger`), `type`
  (`html`, `text`, `xml`, `json`, `other`, `none`), `templates`, `body`, `title` (`upb`, `campusnet_login`, `other`,
  `none`), `ids` (bekannte IDs), `other_ids` (Anzahl), `programs` (`PRGNAME`s), `actions` (Formularziel-Pfade, `self`
  für leer), `markers`, `forms`, `scripts`, `iframes`, `refresh_metas`. Listen sortiert, jeder Name aus einer festen
  Liste aus dem Befund, sonst `other`; Anzahlen auf 999 begrenzt. Merker: `location_script`, `password_input`,
  `session_first`, `session_third`, `session_anonymous` (nur ob die Nummer vorkommt) und die unbelegten Textmerker
  `expired_text`, `denied_text`, `maintenance_text`, `error_text`, `not_logged_in_text`.
- `packages/core/src/upb_sync_core/output/log.py`: neues Feld `page` mit Prüfer `paul_page.valid`; Kompaktzeile als
  JSON wie `ids`.
- `services/sync/src/upb_sync/sources/paul_login.py`: `PaulLoginError` trägt `page`; jede gescheiterte Prüfung an der
  gelesenen C1-Seite (`c1_refresh*`, `c1_session`) und C2-Seite (`c2_session_id_*`, `c2_redirect`) baut über
  `_unrecognised` den Fingerabdruck. `paul.py`: `PaulSource.sync` loggt ihn vor der Fehlerzeile als
  `step=paul_page`, `source=paul`, gleiches `comparison`, Stufe `info`.
- Tests: `packages/core/tests/output/test_paul_page.py` (beobachtete Formen, Größen, Typen, Merker, Leckprobe mit
  erfundenem Namen, Sitzungsnummern und Query in Titel, IDs, Body-Klasse, Vorlage, `PRGNAME`, Formularzielen; der
  Log-Prüfer lehnt alles außerhalb der Listen ab); `services/sync/tests/sources/test_paul_login.py` (C2 unbekannt,
  Dispatch mit drittem Element, C1 unbekannt, Fehler vor C1 ohne `page`, C2-Request wie im Browser mit fünf
  `refresh`-Varianten). `tests/helpers/paul_mock.py`: Format des `refresh`-Headers überschreibbar (`c1_refresh`).
- Doku: `docs/spec.md` §7 (Diagnose, Positivliste), `docs/decisions.md` D540, `scripts/dev/english_contracts.toml`
  (`page`).

Optionen nach dem nächsten Live-Lauf:

- `templates`/`body` bekannt (z. B. `currentevents`) → PAUL antwortet auf `STARTPAGE_DISPATCH` direkt mit der
  Startseite; dann die Sitzungsnummer dort prüfen statt in `#sessionId` (Parsing-Änderung, in der Policy).
- `programs` mit `LOSTPASS`/`CREATEACCOUNT` oder Merker `not_logged_in_text`/`expired_text` → Sitzung nicht angenommen;
  dann HTTP/2 (neue Abhängigkeit `h2`) oder Zeitabstand als nächste Kandidaten.
- nur `other` → Option D540 (B): unbekannte Vorlagennamen im Klartext (Entscheidung nötig).

## Rot/Grün

- `test_paul_page.py`: rot (Modul fehlt), danach 41 passed.
- `test_unrecognised_c2_page_logs_a_value_free_fingerprint_paul_c2_fingerprint`,
  `test_observed_dispatch_with_another_session_logs_its_fingerprint_paul_c2_fingerprint`,
  `test_unrecognised_c1_page_logs_its_fingerprint_paul_c2_fingerprint`: rot (keine `paul_page`-Zeile), danach grün.
- `test_c2_request_as_in_the_browser_paul_c2_fingerprint` (5 Varianten) und
  `test_failure_before_c1_logs_no_page_paul_c2_fingerprint`: vor und nach der Änderung grün (Gegenprobe, kein Defekt).

## Abschluss

- Auftrag: siehe oben (Nutzerläufe 2026-11-09T11:28Z, 2026-11-10T16:28Z, 2026-11-10T22:04Z).
- Basis: `ee7cf05` (`pkg/paul-c2-fingerprint/start`).
- Entscheidungen: D540, provisorisch als Annahme des Root, nachträglich zu bestätigen.
- Abnahme: Volle Suite mit `.venv` des Worktrees im `PATH` auf `d3c4542`: 5942 passed (1212 s). Ohne Befund:
  `rename_to_english.py check` (nach Aufnahme von `actions`, `dispatch`, `personal`, `unrecognised` in
  `english_words.toml`) und `check-contracts` (je 0 Befunde), `generate_locations.py --check`,
  `git diff --check main...HEAD`. Docker-Abnahme entfällt, weil Compose und Images unverändert sind; die Wirkung zeigt
  erst der nächste Live-Lauf des Operators (Zeile `step=paul_page`).
  Nach Runde 1 auf `62d96f1`: volle Suite 5998 passed (1255 s; 2 Warnungen `MarkupResemblesLocatorWarning` von
  BeautifulSoup aus den Zufallsfragmenten des Fuzz-Tests); `rename_to_english.py check` (nach Umbenennung zweier
  Testnamen) und `check-contracts` je 0 Befunde, `generate_locations.py --check`, `git diff --check main...HEAD` ohne
  Befund.
- Review-Runden:
  - Runde 1 (Codex, `51da4f8`, freigabefähig): PCF-R1 [medium] Ein fehlerhaftes Formularziel wie
    `https://[invalid/` ließ `urlsplit` einen `ValueError` werfen; `_unrecognised` scheiterte, und der äußere Fang
    ersetzte die gescheiterte Prüfung durch `comparison=value_error` ohne `page`. Behoben: `_action` stuft ungültige
    Ziele als `other` ein; einsame Surrogate werden vor dem Parsen ersetzt (BeautifulSoup scheiterte daran);
    `_unrecognised` fängt jeden Fehler des Fingerabdrucks und behält dann `comparison` ohne `page`. Tests (zuerst rot):
    `test_malformed_form_target_is_other` (6 Ziele), `test_fingerprint_never_raises_on_malformed_input` (3000
    zufällige Fragmente, Startwert 540), `test_malformed_c2_page_keeps_its_comparison_and_page_paul_c2_fingerprint`
    (2), `test_failing_fingerprint_keeps_the_comparison_paul_c2_fingerprint`. PCF-R2 [low] Der Log-Prüfer warf
    `TypeError` bei falschem Typ einzelner Werte (`size=[]`, ebenso `type`, `body`, `title`). Behoben: erst `str`
    prüfen, dann die Liste; Tests `test_checker_rejects_wrong_single_value_types` (20, zuerst rot) und
    `test_checker_rejects_wrong_list_items` (25). Zusätzlich auf Wunsch des Root:
    `test_passed_login_logs_no_page_paul_c2_fingerprint` (ganze Kette bis C3, keine `paul_page`- und keine
    `paul_login_chain`-Zeile; vor und nach der Änderung grün).
  - Runde 2 (Codex `a882c711`, `7bae0fc`): PCF-R1 und PCF-R2 geschlossen, keine neuen Befunde, freigabefähig.
- Nutzerentscheidungen: keine neuen.
