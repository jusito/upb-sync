# Plan field-fixes — Befunde aus den Nutzerläufen vom 2026-11-08

Paket `field-fixes`, Branch `fix/field-fixes`, Basis `97c2e47` (Tag `pkg/field-fixes/start`).

## Auftrag

- Nutzer (2026-11-08): „Schau dir mal die aktuellen logs und Ausgaben an … Und gibt es sonst noch Auffälligkeiten?“
- Root, erster Auftrag: Lauf 20261108T094919Z (Commit f9eff6d). Die Kurse 71335 und 71763 sind komplett
  `internal_error`, jeweils direkt nach `media_start … file` und P7 GET 206. Die Zeile hat keine `location`.
  Aufgaben: Ursache auf dem Fortsetzungspfad finden, Fortsetzen korrekt machen oder neu laden, `location` ergänzen,
  Kursgrenze nach D234 prüfen.
- Root, Erweiterung A: Lauf 20261108T171449Z (Commit 97c2e47) mit acht Zeilen `secret_filtered` in der Löschphase,
  ohne `step`, `source` oder `location`; sechs alte Kurse wurden tatsächlich gelöscht. Dazu die Frage, warum keine
  M-Zurückstellung kam.
- Root, Erweiterung B: Im selben Lauf endeten alle zwölf V1-Requests an `videos.uni-paderborn.de` nach 1–2 ms mit
  `connect_error`. Frage: Fehler auf unserer Seite? Dazu ein hostweiter Abbruch, falls noch keiner existiert.
- Grenzen: keine Requests an Uni-Systeme, kein Merge, keine Tags; Test zuerst.

## 1. `internal_error` nach P7 206 (Kurse 71335, 71763)

### Befund

- **Eine 206 ist kein Zeichen für eine Fortsetzung.** Jeder P7-Abruf sendet `Range: bytes=<start>-`, auch ohne
  Teildatei `bytes=0-` (`packages/core/src/upb_sync_core/net/client.py:125-127` und `media/download.py:395` auf der Basis). Moodle
  antwortet auf jeden Range-Kopf mit 206 (`public/lib/filelib.php` Z. 2248–2275, Clone MOODLE_405_STABLE).
  `bugs.md` vom 2026-11-03 zeigt dasselbe Muster („2 ms nach P7 206“) bei einer gewöhnlichen Datei.
- **Der Fortsetzungspfad ist korrekt.** Geprüft wurden die Einträge in `parts`: Seit 7688da5 haben sie dieselbe Form
  (`source_identity`, `source_path`, `target`, `etag`, `total`, `length`), eine Migration fehlt also nicht. Sonden mit
  Binärinhalt, einem gemerkten Secret, offenen Kodierungen an der Schnittstelle und neu geladenem Stand liefen über
  `Loader`, `media.process` und `PandaSource` mit Ordner- und flachem Layout und mit Faltung zwischen den Läufen.
  Alle blieben grün. Hash und Nachweis decken die ganze Datei ab (`r.checked.length == len(payload)`).
- **Die Fehlerklasse lässt sich eingrenzen.** Die Kurszeile (`sources/panda/__init__.py:190`) entsteht nur für eine
  Ausnahme aus `_EXPECTED` der Quelle ohne eigenen Fehlercode. Eine Zeile der Medienschleife fehlt, also stammt die
  Ausnahme nicht aus deren `_EXPECTED`. Damit bleibt ein `ValueError` (auch `UnicodeError`), der in
  `media.process` nach dem P7-Kopf entsteht. Alternativ ist es ein `ValueError` oder `OSError` danach in
  `write_reviews` oder `_reading`, falls dieser Download der letzte des Kurses war. Typische Quellen sind die
  Schemaprüfungen beim Speichern des Stands (`storage/state.py` `_check`, `manifest.check`). Das Log nennt keinen
  Ort. Deshalb lässt sich die genaue Stelle aus diesem Lauf nicht mehr bestimmen. Der nächste Lauf nennt sie
  (Abschnitt Fix).

### Fix

- `sources/panda/__init__.py`: neue Hilfe `_log_error`; jede Fehlerzeile der Quelle mit `internal_error` trägt
  `location=location_of(exc)` (D176). Das betrifft Login, Kursliste, Kurs, Aktivitätstexte und Kalender.
- `media/sync.py`: `ValueError` gehört zu `_EXPECTED` der Medienschleife (D370, provisorisch). Ein interner Fehler
  einer Datei überspringt nur diese Datei. Die Zeile hat `error=internal_error`, `step`, `ids=[Kurs, cmid]` und
  `location`. Der Kurs wird geschrieben und ist unvollständig.
- Kursgrenze (Aufgabe 4): D234 (1) nennt die Datei als Element. (2) regelt aber nur unerkannte Antworten, Policy und
  Netz, keinen Programmfehler. Weil das nicht eindeutig gedeckt ist, steht die Regel als D370 provisorisch in
  `docs/decisions.md`. Gewählt ist die einfachste sichere Variante: Die Medienschleife fängt dieselbe Klasse wie die
  Kursgrenze.

### Rot/Grün

| Test | Rot (vor dem Fix) | Grün |
|---|---|---|
| `services/sync/tests/sources/panda/test_field_fixes.py::test_internal_error_of_a_course_names_its_location` | `KeyError: 'location'` | 655cc62 + f4affa0 |
| `…::test_internal_error_in_one_file_skips_only_that_file_d370` | `assert (0 == 1)`, keine Datei bestätigt, der ganze Kurs fiel aus | f4affa0 |
| `packages/core/tests/media/test_download.py::test_field_resume_from_an_earlier_run_with_secrets_and_open_encodings` | grün vom ersten Lauf an. Beleg, dass Fortsetzen samt Nachweis funktioniert und eine frische Anfrage `bytes=0-` sendet | — |

## 2. Erweiterung A: `secret_filtered` in der Löschphase

### Befund

- Moodle löscht bei jeder Anmeldung das Cookie `MOODLEID1_` (`public/lib/sessionlib.php` `set_moodle_cookie`,
  Z. 133: `setcookie($cookiename, '', time() - HOURSECS, …)`). PHP sendet dafür
  `MOODLEID1_=deleted; expires=…1970…; Max-Age=0`.
- `client._take_over_cookies` hat jeden Cookie-Wert gemerkt, also auch `deleted`. Ab da trifft das Register jede
  Logzeile `step=deleted` (D292 (2), D287 (5)). Bei sechs gelöschten Kursen und zwei Semesterteilen sind das acht
  Zeilen; das passt zu den acht beobachteten. Der zweite Lauf hat nichts gelöscht und daher keine solche Zeile.
  Nebenbefund: Auch jeder Text und jede Datei mit dem Wort „deleted“ wäre als `secret_in_output` abgewiesen worden.
- Die Ersatzzeile trug nur `level` und `error`. Eine Diagnose war so nicht möglich.

### Fix

- D371 (provisorisch): Der Wert eines löschenden Set-Cookie (`Max-Age=0`/`-1`) wird nicht gemerkt, wenn er genau
  `deleted` ist. Jeder andere Wert bleibt ein Secret.
- D372 (provisorisch): `secret_filtered` trägt `comparison=<Feldname>` des ersten Feldes, dessen Wert allein trifft.
  Das ist ein fester Name, nie ein Wert. Trifft das Register auch den Namen, fehlt das Feld. `step` und `location`
  sind nicht dabei: `step` war hier selbst der Treffer, und der Aufrufort ist in `_write` unbekannt.

### Keine M-Zurückstellung — vertragsgemäß

D287 (3) zählt für den Fensterschutz alle Einheiten: Kurse mit Ordner im Manifest und gespeicherter Rolle `student`
außerhalb von `unassigned/`, dazu den allgemeinen Teil jedes Semesters (`deletion._course_list_area`,
`health._mass` mit `_group` „unit“). Zurückgestellt wird erst ab ≥ 50 % und ≥ 3 aller Einheiten, auch der im Fenster.
Acht Löschungen (sechs Kurse, zwei Semesterteile) liegen damit unter der Hälfte, wenn es mindestens 17 Einheiten
gibt. Bei 14 gelisteten Kursen plus Semesterteilen ist das plausibel. Die Kurse 64577 und 66902 liegen außerhalb des
Fensters, sind aber nicht fällig, wenn einer dieser Schutzgründe gilt (D287 (1), D301):

- PANDA führt sie als `inprogress` (Zeile 3).
- Ihre gespeicherte Rolle ist nicht `student` (lehrend, unklar oder fehlend).
- Sie liegen unter `unassigned/` oder haben keinen Ordner im Manifest.

Welcher Grund zutrifft, steht nur im Stand des Nutzers; dieses Paket liest ihn nicht. Eine Codeänderung ist nicht
nötig.

### Rot/Grün

| Test | Rot | Grün |
|---|---|---|
| `packages/core/tests/net/test_client.py::test_php_deletion_placeholder_is_no_secret_d371` | rot (Register trifft `deleted`) | 5eb0e9b |
| `…::test_other_cookie_values_stay_secrets_d371` (2 Fälle) | grün (Schutz für alle übrigen Werte) | 5eb0e9b |
| `packages/core/tests/output/test_log.py::test_filtered_line_names_the_matching_field_d372` (3 Fälle) | rot (`KeyError: 'comparison'`) | 5eb0e9b |
| `…::test_filtered_line_omits_a_field_name_the_register_matches_d372` | grün | 5eb0e9b |

## 3. Erweiterung B: ViMP `connect_error`

### Befund

- Unsere Seite: Der Transport nutzt `httpx.HTTPTransport(retries=0, trust_env=False)` und gilt für alle Hosts gleich
  (kein Proxy, keine Umgebung). V1 ist `https://videos.uni-paderborn.de/media/embed` (`net/rules.py:443`). Die
  Policy hat den Request durchgelassen, sonst gäbe es eine Ablehnung statt `net_head connect_error`. Schema, Host und
  Port stammen aus der Regel. Seit moodle-coverage kommen nur weitere V1-Quellen hinzu (Texte), aber kein anderer
  Weg zum Netz.
- Der Fehler ist alt: Am 2026-10-30 endeten bereits alle zwölf V1-Abrufe mit `connect_error` nach etwa 33 ms. Am
  28. und 29.10. lief ViMP mit demselben Transportcode (`bugs.md`).
- Bewertung: Ein `connect_error` nach 1–2 ms ist eine sofortige Ablehnung oder eine fehlgeschlagene Namensauflösung
  am Server des Nutzers. Das ist eine **äußere Netzursache**, etwa ViMP nur im Uni-Netz oder per VPN erreichbar, eine
  Firewall- bzw. IPv6-Route oder DNS. Ein Codefehler ist das nicht; der Transport bleibt unverändert. Prüfen kann es
  nur der Operator auf dem Server, etwa mit einer Namensauflösung und einem TCP-Verbindungsversuch auf Port 443 aus
  dem Sync-Container. Agenten senden keine Requests an Uni-Systeme.

### Fix: hostweiter Abbruch (D373, provisorisch)

Bisher gab es keinen. Neu sendet der Client nach drei `connect_error` in Folge an denselben Host in diesem Lauf
nichts mehr an ihn. Jeder weitere Request endet ohne Senden als `NetError`; die Zeile ist `step=net_skipped`,
`comparison=host_unreachable`, `ids=[Kurs]`. Eine Antwort des Hosts setzt die Zählung zurück. Zeitüberschreitungen
zählen nicht, und ein übersprungener Request zählt weder für N-18 noch für H4. Drei statt eins, damit ein einzelner
Aussetzer von PANDA nicht den Rest des Laufs kostet.

| Test | Rot | Grün |
|---|---|---|
| `packages/core/tests/net/test_client.py::test_connect_error_skips_further_requests_to_the_host_d373[ConnectError]` | rot (alle Requests gesendet) | 9d550fb |
| `…[ConnectTimeout]`, `…::test_a_reply_between_connect_errors_resets_the_count_d373` | grün (Grenzen) | 9d550fb |

## Abschluss

- Basis: `97c2e47` (`pkg/field-fixes/start`).
- Commits: 655cc62 und f4affa0 (Teil 1), acb927b und 5eb0e9b (A), 73f3f7f und 9d550fb (B), danach Wortliste und dieser
  Plan.
- Entscheidungen: D370, D371, D372 und D373, alle provisorisch als Annahme des Root, nachträglich zu bestätigen.
- Abnahme: Volle Suite (`.venv/bin` im `PATH`, auf 9d550fb): 5366 passed (940 s). Auf 39795f9 erneut die
  Doku- und Vertragstests (`test_rename_to_english`, `test_contract_docs`, `test_english_contracts`, `test_locations`,
  `test_repository_layout`): 50 passed. Ebenfalls auf 39795f9 sauber bzw. ohne Befund: `rename_to_english.py check`
  und `check-contracts` mit 0 Befunden, `generate_locations.py --check`, `uv lock --offline --check` und
  `git diff --check`. Docker-Abnahme entfällt, weil Compose und Images unverändert sind.
- Review-Runden:
  - Runde 1 (Codex, auf a85b81c): nicht freigabefähig, ein Befund high und einer medium.
    - FF-R1 (high, `output/log.py`): `comparison` wurde nach der Secret-Prüfung angehängt und ungeprüft geschrieben. Mit
      `deleted` und `comparison=step` im Register stand das zweite Secret in der Kompaktzeile. Fix d89be7d: Die
      Ersatzzeile mit `comparison` wird in JSON- und Kompaktform erneut geprüft; ein Treffer lässt das Feld weg. Test
      70920e9 `test_filtered_line_is_checked_again_with_its_field_name_ff_r1` (zwei Fälle mit zwei Secrets): rot, weil
      `comparison` enthalten war; danach grün.
    - FF-R2 (medium, `output/log.py`): `_matching_field` prüfte die Kompaktform samt gemeinsamem Präfix
      `[upb-sync][INFO]`, sodass ein Treffer im Präfix bei `time` landete. Fix d89be7d: Feldtreffer nur über JSON und
      den eigenen Kompaktteil `<name>=<value>`; `time`, `run` und `level` nur über JSON. Test
      `test_a_hit_in_the_shared_prefix_names_no_field_ff_r2`: rot (`comparison=time`), danach grün. D372 ist
      entsprechend ergänzt.
  - Runde 2: ausstehend.
- Nutzerentscheidungen: keine neuen; D370 bis D373 warten auf Bestätigung.
