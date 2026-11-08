# Plan field-fixes-2 — Befunde aus dem Nutzerlauf vom 2026-11-08 auf 4a68280

Paket `field-fixes-2`, Branch `fix/field-fixes-2`, Basis `4a68280` (Tag `pkg/field-fixes-2/start`).

## Auftrag

- Nutzer (2026-11-08): „neuer sync laufne grlassen, siehe im git root composelg + Bewertungsseite in tmp abgelegt“
- Root: drei Live-Fehler des Laufs auf 4a68280, je Punkt Test zuerst:
  1. `internal_error` mit `location=httpx:exception` beim Download von vier PDFs in Kurs 71335 und einem in
     Kurs 71763, jeweils nach P7 206 (Range `bytes=0-`); alle anderen Dateien derselben Kurse luden.
  2. PAUL: A1–A4 und C1 (200), dann `paul_login_chain` ohne weiteren Request.
  3. Kurs 72242 (Seminar System Security) `role_unclear`; Bewertungsseite gespeichert. Erst schwärzen, dann
     Hypothese prüfen: zwei Bewertungsposten je Workshop mit derselben cmid.
- Keine Live-Anfragen, kein Lesen von `.env`, `panda.examples/`, rohen HAR-Dateien oder `.local/export/`.

## 1. PDF-Download endet in `internal_error` (`httpx:exception`)

### Befund

- `location=httpx:exception` heißt: innerster Rahmen in HTTPX, Klasse nicht aus der eigenen Liste. Weil die Zeile
  `step=media_download` mit `file_class` trägt, fing sie der Dateifang nach D370, also ein `ValueError`.
- Geprüft, welche HTTPX-Ausnahmen beim Streamen eines GET entstehen und welche nicht abgebildet sind
  (HTTPX 0.28.1, httpcore 1.0.9; lokaler Socket-Server, `Reply` und `head()` wie im Download):
  gekürzter Body, kaputter oder abgeschnittener Chunk, Verbindungsabbruch, doppelte `Content-Length`,
  `Transfer-Encoding: gzip` und kaputte Kopfzeile ergeben `TransportError` und damit `NetError` (abgebildet).
  `Content-Encoding: gzip` mit Nicht-gzip-Body wirft beim Lesen `httpx.DecodingError` (kein `TransportError`,
  nicht abgebildet); im Download verhindert das `head()`, das jede andere Kodierung als `identity` vorher mit
  `download_reply`/`encoding` ablehnt, und Downloads senden schon `Accept-Encoding: identity`.
  `TooManyRedirects` entsteht nicht (kein folgender Client), `InvalidURL` fängt der Client vor dem Senden.
- Ursache (reproduziert): Moodle sendet den Dateinamen roh in UTF-8 in `Content-Disposition`
  (`lib/filelib.php` `send_file`, `filename="…"`). `Reply.__init__` baute die Kopfzeilen aus
  `response.headers.multi_items()` (dekodierter Text) neu; `httpx.Headers` kodiert Text nur als ASCII und wirft
  `UnicodeEncodeError` (`httpx/_models.py` `_normalize_header_value`). Das passt zum Muster: nur Dateien mit
  Umlaut o. Ä. im Namen, die Requestzeile mit 206 steht schon im Log.

### Fix

- `packages/core/src/upb_sync_core/net/response.py`: `Reply` übernimmt die rohen Kopfzeilen-Bytes (ohne
  `Set-Cookie`). `httpx.DecodingError` beim Lesen ist ein Netzfehler (`net_body`, `comparison=decoding_error`).
- `packages/core/src/upb_sync_core/output/errors.py`: In fremdem Code nennt `location` die genaue Klasse aus
  einer festen Liste (`httpx:UnicodeEncodeError`, `httpx:DecodingError`), sonst wie bisher `:exception` (D411).
- Integrität unverändert: SHA-256 beim Schreiben, Nachweis nach D180.

### Rot/Grün

- `services/sync/tests/sources/panda/test_field_fixes_2.py::test_pdf_with_non_ascii_file_name_in_content_disposition_loads`:
  rot mit `[('media_download', 'httpx:exception')]`, danach grün.
- `packages/core/tests/net/test_reply_headers.py`: rohe Kopfzeile bleibt (rot: `UnicodeEncodeError`),
  `DecodingError` ist `NetError` mit `decoding_error` (rot: `httpx.DecodingError`), danach grün.
- `packages/core/tests/output/test_errors.py`: zwei neue Tests für die Klassennamen, rot ohne den Fix; der
  Eigenschaftstest lässt `<wurzel>:<Klasse>` aus der Liste zu.

## 2. PAUL `paul_login_chain` nach C1

### Befund

- Nach C1 liest `log_in` den `refresh`-Header oder genau ein Meta-Refresh, verlangt `ARGUMENTS=-N<15 Ziffern>`
  und lädt dann C2. Ein Policy- oder Netzfehler bei C2 hätte eine eigene Logzeile; der Auszug zeigt keine.
- Die Live-Kopien (`samples/live-2026-11-08/paul/`) enthalten keine C1-Antwort (Login, Startseite, „after login“
  = `currentevents.htm`, Terminexport). Die einzige beobachtete C1-Antwort ist der redigierte HAR
  `paul_cal_export` #1: Status 200, Header `refresh: 0; URL=…STARTPAGE_DISPATCH&ARGUMENTS=-N<nr>,-N000434,-N<nr>`,
  72 Byte Body ohne Meta.
- Diese Form besteht die heutigen Prüfungen: neuer Mock-Modus `c1_observed`, Test
  `test_login_with_observed_c1_reply_field_fixes_2` war sofort grün (A1–A4, C1, C2 ×2). Die Live-Antwort weicht
  also vom HAR ab. Unterschied mit Gewicht [V]: Im HAR schickte der Browser bei C1 schon ein Cookie `cnsc`
  aus einem früheren PAUL-Besuch, der Sync kommt ohne `cnsc` an `LOGINCHECK`. Weitere Möglichkeiten [V]:
  andere Länge der Sitzungsnummer, Weiterleitung per JS statt `refresh`, Fehlerseite.
- Ursache damit nicht belegbar ohne Live-Probe (ausgeschlossen).

### Fix

- Keine Policy-Änderung, keine gelockerte Prüfung ohne Beleg. Stattdessen nennt `paul_login_chain` die
  gescheiterte Prüfung mit festem `comparison` (D410): `services/sync/src/upb_sync/sources/paul_login.py`
  (`PaulLoginError.comparison`, je Prüfstelle ein fester Name), `paul.py` loggt das Feld.
- Nächster Live-Lauf zeigt z. B. `comparison=c1_refresh` oder `c1_session`; dann gezielt nachbessern.

### Rot/Grün

- `services/sync/tests/sources/test_paul_login.py::test_chain_error_names_the_failed_check_field_fixes_2`
  (`c1_refresh`, `c2_session_id`, `c1_session`, `c2_reply`) und
  `test_paul_source_logs_the_comparison_field_fixes_2`: rot (`AttributeError: comparison`, `KeyError`), danach grün.

## 3. Kurs 72242 `role_unclear`

### Schwärzung

- `html_redact.py` (1 Secret, 0 Rest), danach `paul_html_redact.py --names-only` (0 neue Secrets, 7 Namenstreffer,
  0 Rest), `html_leakscan.py`: 0 Treffer. Ergebnis in `.local/agents/samples/live-2026-11-08/panda/`; Original und
  `_files/` gelöscht.

### Befund

- Hypothese bestätigt: Die Seite hat 15 benannte Zeilen; die Workshops 3507677 (Final Paper / Reviews,
  Einreichung und Beurteilung) und 3507678 (Presentation Slides, Einreichung und Beurteilung) stehen je zweimal
  mit derselben cmid und eigenen Posten-IDs. `read_grade_rows` warf beim zweiten Vorkommen `grade_unknown`,
  `check_role` fing das, Rolle `unclear`.

### Fix

- `services/sync/src/upb_sync/sources/panda/grades.py`: keine Doppelprüfung der cmid mehr; mehrere Aktivitäten in
  einer Namenszelle bleiben `grade_unknown`.
- `role.py`: `grades` ordnet jeder cmid ihre Zeilen zu; A1 nur, wenn jede Zeile der Aufgabe unbewertet ist.
- Format unverändert (D82: `grade_items` je `item-<Posten-ID>`), keine Migration. `instructions.md` der Aktivität
  zeigt bei mehreren bewerteten Posten je Posten eine Zeile (`views.activity_instructions` nimmt die Liste,
  `writing.write_activity_texts` sammelt je cmid in Tabellenreihenfolge). D412.

### Rot/Grün

- `test_grades.py::test_two_grade_items_of_one_activity_are_both_read` (rot: `grade_unknown`),
  `test_two_activities_in_one_name_cell_stay_unknown` (grün, Schutz bleibt),
  `test_role.py::test_workshop_with_two_grade_items_is_student_field_fixes_2` (rot: `unclear`),
  `test_writing.py::test_two_grade_items_of_one_workshop_are_both_stored_and_shown_field_fixes_2` (rot: nur eine
  Bewertung), danach grün.
- Gegenprobe mit der redigierten Live-Seite: vorher `grade_unknown`, nachher 15 Zeilen, 6 mit cmid.

## Abschluss

- Basis: `4a68280` (`pkg/field-fixes-2/start`).
- Entscheidungen: D410, D411, D412, alle provisorisch als Annahme des Root, nachträglich zu bestätigen.
- Abnahme: Volle Suite mit `.venv` des Worktrees im `PATH`: 5389 passed (944 s). Ohne Befund:
  `rename_to_english.py check` und `check-contracts` (je 0 Befunde), `generate_locations.py --check`,
  `git diff --check`. Docker-Abnahme entfällt, weil Compose und Images unverändert sind.
- Review-Runden: ausstehend.
- Nutzerentscheidungen: keine neuen.
