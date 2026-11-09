# Plan field-fixes-3 — Nutzerlauf vom 2026-11-08 auf 0fe65a2

Paket `field-fixes-3`, Branch `fix/field-fixes-3`, Basis `0fe65a2` (Tag `pkg/field-fixes-3/start`).

## Auftrag

- Nutzer (2026-11-08): „har mitschnitt und paar saves geschickt.“
- Root: zuerst die Dateien in `.local/tmp/` schwärzen, dann zwei Live-Fehler des Laufs auf 0fe65a2 je Punkt
  Test zuerst beheben:
  1. PAUL: A1–A4, C1 (200), dann `paul_login_chain` mit `comparison=c1_refresh`. Weitere Kette (C2, MLSSTART,
     Terminexport, Prüfungsliste) gegen den HAR prüfen.
  2. Kurs 72242, Aktivität 3507679 „Camera-Ready Paper“ (assign): `element_skipped` mit
     `error=submission_unknown`, `comparison=activity_page`.
- Keine Live-Anfragen, kein Lesen von `.env` oder rohen HAR-Dateien; nur eigene Abgaben (D154, D40).

## 1. Schwärzung

- HAR (PAUL-Mitschnitt): `scratch/har_redact.py` erweitert, weil es Login-Formularfelder nur bei wenigen
  Namen schwärzte: jeder nicht leere POST-Wert wird geschwärzt (Login-Felder ab 4 Zeichen auch überall sonst),
  OIDC-/SAML-/Sitzungswerte in URLs und Bodies (auch URL-kodiert), Formularfelder mit Token-, Nutzer- und
  Passwortnamen, `document.cookie`, generierte Cookie-Namensendungen, eigene und gesperrte Namen. Die Ausgabe
  zeigt keine Werte, Kontexte oder Längen mehr. Ergebnis: 7 gesammelte Secret-Werte, 0 Rest, 0 Namenstreffer.
  `paul_leakscan.py`: 0 Treffer (CORS-Liste von Kopfzeilennamen ausgenommen, alte HARs sonst unverändert).
  `html_leakscan.py`: 0 Treffer (neuer HAR-Modus legt nur belegte Struktur beiseite: Firefox-Build im
  User-Agent, HSTS `max-age`, `_securityState`, Versionshashes statischer CSS-Dateien, öffentlicher
  Login-Start; 145 Stellen, Anzahl wird ausgegeben). Ablage unter `.local/agents/har-redacted/` als
  `paul_login_2026-11-08`.
- Befund HAR: 31 Einträge, alle CSS (Exportfilter des Browsers); keine Dokumente, keine Anmeldekette.
- Aufgabenseite (PANDA): `html_redact.py` (2 Secrets, 0 Rest; neu: `useridlistid`), dann
  `paul_html_redact.py --names-only` (4 Namenstreffer, 0 Rest), `html_leakscan.py` 0 Treffer (Moodle-IDs der
  Kommentarlinks neu als Struktur). Ablage `samples/live-2026-11-08/panda/`.
- Bewertungsseite: geschwärzt identisch mit der vorhandenen Kopie (gleicher SHA-256), keine neue Kopie.
- PAUL-Seite (Prüfungsanmeldung, `exam_registration.htm`): `paul_html_redact.py` (203 Secret-Werte, 2
  Namenstreffer, 0 Rest), `html_leakscan.py` 0 Treffer. Ablage
  `samples/live-2026-11-08/paul/Universität Paderborn examregistration.html` (der Name „Universität
  Paderborn.html“ war schon durch die Startseite belegt).
- Originale und `_files/`-Ordner in `.local/tmp/` gelöscht.

## 2. PAUL `paul_login_chain` mit `comparison=c1_refresh`

### Befund

- Der neue HAR zeigt keine C1-Antwort (nur CSS). Die einzige beobachtete Kette bleibt der redigierte HAR
  `paul_cal_export` (#0 A1, #1 C1 mit `refresh`-Header, 72 Byte ohne Meta).
- Abgleich A1 Browser gegen Sync: Im Browser steht in `redirect_uri` nach einmaligem Dekodieren
  `…&ARGUMENTS=-N000000000000001,ids_mode&ids_mode=Y` (wörtliches Komma). `LOGIN_START` baute die innere URL
  mit `urlencode` und kodierte sie danach noch einmal; das Komma kam als `%252C` an, IdentityServer leitete an
  `…ARGUMENTS=-N000000000000001%2Cids_mode…` weiter. Die Policy dekodiert vor dem Vergleich (A1 `_is_logincheck`,
  C1 `Fixed`) und ließ beides durch; die Testattrappe antwortete auf A4 mit einer festen URL und konnte die
  Abweichung nicht zeigen.
- Ursache damit wahrscheinlich, aber ohne Live-Probe nicht bewiesen [V]: CampusNet liest `ARGUMENTS` ohne
  `ids_mode` oder der Token-Tausch scheitert an der abweichenden `redirect_uri`; beides ergäbe eine Seite mit
  200 ohne Weiterleitung, also `c1_refresh`. Weitere Möglichkeit [V] wie in field-fixes-2: fehlendes `cnsc` vor
  LOGINCHECK; dafür wäre ein neuer Request nötig, ohne Beleg nicht umgesetzt (D451 Option B).
- Weitere Kette: C2, MLSSTART und Terminexport sind im neuen HAR nicht enthalten, also nichts Neues zu
  vergleichen. Die neue Prüfungsanmeldungsseite parst mit `exams` wie die Fixture (7 Prüfungen, 30 Semester,
  Warnung `paul_date_unknown` für „k.Terminbuchung“), sobald die geschwärzten Semester-IDs durch Zahlen ersetzt
  sind; Struktur unverändert, keine Änderung nötig.

### Fix

- `services/sync/src/upb_sync/sources/paul_login.py:15-16`: `LOGINCHECK` als fertige URL, `LOGIN_START` kodiert
  sie genau einmal (D451).
- `services/sync/src/upb_sync/sources/paul_login.py:67-71,118`: ohne `refresh` nennt `comparison` die Seitenart
  `c1_refresh_form`, `c1_refresh_script` oder wie bisher `c1_refresh` (D452).
- `tests/helpers/paul_mock.py`: A4 leitet wie IdentityServer an die bei A1 empfangene `redirect_uri` weiter;
  C1-Variante mit eigenem Body.
- `docs/request-policy.md` (A1), `docs/spec.md` (Liste der `comparison`-Namen),
  `packages/core/src/upb_sync_core/output/locations.py` (generiert).

### Rot/Grün

- `services/sync/tests/sources/test_paul_login.py::test_a1_redirect_uri_as_observed_field_fixes_3`: rot
  (`…ARGUMENTS=-N000000000000001%2Cids_mode…` statt wörtlichem Komma), danach grün.
- `test_c1_without_redirect_names_the_page_kind_field_fixes_3`: rot für Formular und Skript (`c1_refresh`),
  grün für die leere Seite; danach alle drei grün.
- Alle übrigen PAUL-Tests laufen mit der neuen Attrappe grün.

## 3. Kurs 72242, Aktivität 3507679 `submission_unknown`

### Befund

- Die Aufgabe öffnet am 15. 1. 2027. Moodle 4.5 zeigt die Beschreibung erst ab „Abgabebeginn“, wenn
  „Beschreibung immer anzeigen“ aus ist (`mod/assign/locallib.php` `show_intro`, `classes/output/renderer.php`
  `render_assign_header`). Die Seite hat dann keine `.activity-description`, nur den Kopf mit „Öffnet:“/„Fällig:“
  und die Statustabelle (keine Abgabe, Kommentarkasten). `read_activity` verlangte die Beschreibung und warf
  `submission_unknown`. Keine Teamabgabe, kein anderes Plugin, keine andere Sprache.

### Fix

- `services/sync/src/upb_sync/sources/panda/activities.py:218-221`: fehlt die Beschreibung und steht im
  Aktivitätskopf mindestens ein Termin, gilt sie als leer; sonst bleibt `submission_unknown` (D450). Status,
  Termine und eigene Abgabe wie bisher; Kommentare werden nicht gelesen.
- Fixture `tests/fixtures/panda/html/assign_before_opening.html` aus der redigierten Seite (minimiert, IDs nach
  `scratch/fixture-ids.json`), Eintrag in `tests/fixtures/panda/herkunft.json`.

### Rot/Grün

- `services/sync/tests/sources/panda/test_field_fixes_3.py::test_assignment_with_hidden_description_is_read`:
  rot (`submission_unknown`), danach grün.
- `test_missing_description_without_activity_dates_stays_unknown` (ohne Termine, ohne Kopf) und
  `test_status_table_without_description_and_header_is_unknown`: vorher und nachher grün (Schutz bleibt).

## Abschluss

- Basis: `0fe65a2` (`pkg/field-fixes-3/start`).
- Entscheidungen: D450, D451, D452, alle provisorisch als Annahme des Root, nachträglich zu bestätigen.
- Abnahme: Volle Suite mit `.venv` des Worktrees im `PATH`: 5397 passed (940 s). Ohne Befund:
  `rename_to_english.py check` und `check-contracts` (je 0 Befunde), `generate_locations.py --check`,
  Doku-Tests (`tests/test_contract_docs.py` in der Suite), `git diff --check`. Docker-Abnahme entfällt, weil
  Compose und Images unverändert sind.
- Review-Runden: Runde 1 (Codex `afcfef16`, Code-Review auf `f54bb91`): keine Befunde, freigabefähig.
  Offen laut Review: ob die Kodierungsabweichung den Live-Loginfehler verursacht hat, klärt erst ein Live-Lauf.
- Nutzerentscheidungen: keine neuen.
