# Plan pending-video-refetch — ausstehende Videos nicht erneut laden

Paket `pending-video-refetch`, Branch `fix/pending-video-refetch`, Basis `3e9420c` (Tag `pkg/pending-video-refetch/start`).

## Auftrag

- Nutzer (Chat, 2026-11-10): „scheint so als werden Videos noch mal heruntergeladen?“
- Root, aus Log und State des Operators: `encode-videos` endete 2026-11-10T16:13Z (`step=service_end`) und lief danach
  nicht. Lauf 16:28Z (Code `64c1bae`, VPN aktiv) lud 17 ViMP-Videos (V1/V2/V3) und legte 17 `encoding_jobs` mit 17
  vollständigen Rohteilen an (0,7–1,8 GB, zusammen 18 GB); `metric=encoding_pending value=12` für Kurs 54827. Lauf
  18:21Z (Code `9e7d750`) lud dieselben Videos erneut: je cmid `media_start comparison=vimp`, `vimp_embed`,
  `vimp_playercomm_fetch`, V1 200, V2 200, V3 206, etwa eine Minute je Video, ein neuer `.part` wuchs (z. B. Kurs 54827,
  cmid 2768891, mit offenem Auftrag).
- Ziel (Root): Ein Video mit unveränderter Quelle und offenem Auftrag (oder wartendem vollständigem Rohteil) wird in
  späteren Läufen nicht erneut geladen, ob der Kodierdienst läuft oder nicht. Eine geänderte Quelle erkennt der Lauf
  weiter, nur mit dem, was V1/V2/V3-Kopf ohnehin liefern; keine neue Requestart. D58–D63 bleiben gewahrt. Zusätzlich zu
  prüfen: Wird ein fehlender Kodierdienst klar gemeldet (`panda:encoding`, §6)? Hat YouTube dasselbe Problem?
- Root-Antwort auf Rückfrage (Formen aus state.json, keine Werte): In allen 17 ViMP-Aufträgen ist `version.etag`
  leer und `version.last_modified` gesetzt (HTTP-Datum, 29 Zeichen). Bei 16 liegt es klar vor `since` (2022 bis Anfang
  November 2026), bei einem am Downloadtag.
- Schritt 2 (Root, nach Nutzerentscheidung): Rückfrage „Soll dieselbe Regel auch für fertige Videos gelten? Dann gilt
  ein Video als unverändert, wenn Quelle und Ziel gleich sind und Größe und ‚Last-Modified‘ (bzw. ETag) stimmen.“,
  Optionstext „Kein erneuter Download, solange Größe und Last-Modified gleich bleiben. Restrisiko: Ändert ViMP den
  Inhalt bei gleicher Größe und gleichem Datum, merkt der Sync das nicht.“ Nutzer (Chat, 2026-11-10): „Ja, auch fertige
  (Recommended)“. Auftrag: D530 auch für bestätigte, kodierte ViMP-Dateien (AP-E, spec §5.2), Test zuerst (rot:
  zweiter Lauf lädt eine kodierte Datei voll, wenn nur Zahl/Token wechseln; Wächter: geänderte Größe,
  `Last-Modified`, `ETag` und keine benennende Version laden weiter); YouTube prüfen (D152 `content_key`).

## Befund

- Unterschied zwischen den Codeständen `64c1bae` und `9e7d750`: nur PAUL-Header (`net/client.py`, `net/policy.py`),
  nichts an Medien. Die Wiederholung liegt also im Medienpfad selbst.
- Testprobe auf der Basis: Bleibt die V3-Adresse gleich, lädt der zweite Lauf mit offenem Auftrag 0 Bytes
  (`job_match` greift). Die Wiederholung braucht also eine veränderte Adresse oder Version.
- `Loader.load` (`packages/core/src/upb_sync_core/media/download.py`, Basis Z. 267–285 `job_match`) erkennt einen offenen
  Auftrag nur bei gleicher `source_identity` und exakt gleicher Version. Für ViMP bildet `_vimp_identity` die Identität
  über die ganze V3-Query, ohne nur den `token`-Wert. Die Zahl in der Query (request-policy V3: „beobachtet: `format`,
  `token`, eine Zahl“) bleibt gebunden (AP-E, Nachtrag Quellinhaltshash: „Numerische Queryfelder bleiben … identitäts­
  bestimmend“). Da die Validatoren stabil sind (Root-Antwort), wechselt mit großer Wahrscheinlichkeit die Zahl je Abruf
  der Einbettung [Annahme, nicht live belegt]. Folge: `job_match` verfehlt, `_part_key` schließt die Rohteile offener
  Aufträge aus (`referenced()`), der Body kommt voll in den Schlüssel `#2`. Dann findet `encoding.enqueue` denselben
  Inhalt, verwirft das neue Rohteil und behält Auftrag und `since`; der nächste Lauf beginnt von vorn.
- Wartendes Rohteil ohne Auftrag (Fehler zwischen Download und `enqueue`): `_part_state` verwirft `before` bei anderer
  Identität, der Body kommt erneut.
- YouTube: `load_youtube` überspringt nur bei bestätigtem, intaktem Eintrag (F10, D152). Bei offenem Auftrag laufen
  Kopf und alle Stücke erneut, weil die Spur-URLs je `yt-dlp`-Aufruf neu signiert sind (die `source_identity` je Spur
  bindet die URL) und `_part_key` die Rohteile offener Aufträge nie als Cache nimmt. Reproduziert im Test.
- Fehlender Kodierdienst: `encoding_state` (`packages/core/src/upb_sync_core/media/encoding.py`) meldet bei offenen
  Aufträgen und nicht aktivem Dienst `panda:encoding` unvollständig, mit `encoding_service_missing` (kein Dienststand)
  bzw. `encoding_service_silent` (Herzschlag älter als 15 min, so beim Operator nach `service_end`), Exit 1. Die
  Zeile `step=encoding_state … comparison=service_silent` steht im Log; operations.md nennt die Abhilfe
  (`docker compose ps`, `docker compose logs encode-videos`). Abgedeckt durch `test_run_panda.py`
  (`encoding_service_missing`/`_silent`). Keine Änderung nötig.

## Fix Schritt 1: offene Aufträge und wartende Rohteile (D530 (1)–(4), provisorisch)

- `download.py`: `validated(version)` (starker `ETag`, sonst Größe und `Last-Modified`). `job_match(…, any_identity=)`
  nimmt bei ViMP statt der Identität eine gleiche, benennende Version. `_part_key`/`_part_state` finden bei ViMP genau
  ein vollständiges, unreferenziertes Rohteil desselben Ziels und Quellpfads auch unter anderer Identität. Der
  bestehende Cachepfad verlangt dann weiter gleiche Version, Länge, Gesamtgröße und SHA-256. Ein solches Rohteil
  übernimmt die aktuelle Identität (wie die Legacy-Migration). Gilt nur bei wohlgeformter V3-Adresse mit genau einem
  `token` (`_vimp_identity` nicht `None`).
- `encoding.py`: `open_youtube_job` (F10 für offene Aufträge: gleiche `format_id` und `content_key` je Spur, gleiche
  Spurzahl, intakte Rohteile). `media/sync.py`: Treffer → `check_job` (Secretprüfung lesend), ausstehend, kein Y3.
- Geändert bleibt, was §5.2 ändert (Größe, `Last-Modified`, `ETag`; bei YouTube `itag`, `clen`, `lmt`). Ohne
  benennende Version lädt der Lauf wie bisher jedes Mal. Kein neues State-Feld, keine neue Requestart.
- Bewusste Vertragsänderung an zwei bestehenden Tests (gekennzeichnet mit D530):
  `test_source_cache_needs_unique_resource_binding[token-source]`, `test_legacy_cache_requires_uri_length_hash_and_version[uri]`
  und der zweite Schritt von `test_changed_format_empty_value_or_unknown_value_stays_bound`. Dort dient jetzt ein
  vollständiges wartendes Rohteil mit gleicher Version trotz anderer Adresse als Cache. Bestätigte Dateien bleiben
  streng gebunden (`unchanged` weiter falsch); das ändert Schritt 2.
- Doku: spec §5.1 (Nachtrag D530), §5.2 (Verweis), decisions D530.

## Fix Schritt 2: fertige Videos (D530 (5), entschieden)

- `download.py`, Unverändert-Abgleich in `Loader.load`: Bei wohlgeformter V3-Adresse (`_vimp_identity` nicht `None`)
  genügen intakte Zieldatei, gleicher Quellpfad und eine benennende Version (starker `ETag` oder Größe und
  `Last-Modified`), bei der `ETag`, Größe und `Last-Modified` alle gleich sind (nach Review Runde 1, PVR-R1; mit
  Adressbindung bleibt `same_version`); die `source_identity` zählt nicht. Der Eintrag wird dabei nicht neu
  geschrieben (kein State-Schreiben je Lauf).
- YouTube: keine Änderung. F10 (D152) vergleicht bestätigte Dateien schon über `content_key` (`itag`, `clen`, `lmt`)
  statt über die signierte URL; ohne diese drei Werte bleibt es beim Kopf-Request mit Bindung an die Spur-URL (D61).
- Bestehende Tests, die den Query-Wechsel nur als Hebel für einen vollen Neuabruf mit gleichen Bytes nutzten
  (Bytevergleich, Cacheprüfung, Secretschutz, Adapterstand, Aufräumfehler), wechseln jetzt zusätzlich `Last-Modified`
  (`LM2`, `LM3`). Vertragstests der alten Adressbindung sind umgestellt und umbenannt:
  `test_address_differences_load_again_only_with_another_source_path` (Key, Pfad, `format`, leere Form, unbekannte,
  zusätzliche Felder, Reihenfolge, Kurs: unverändert ohne Body; andere cmid: lädt),
  `test_changed_format_or_query_value_with_the_same_version_stays_unchanged` (danach lädt anderes `Last-Modified`),
  `test_legacy_metadata_alone_allow_no_takeover[token_geaendert|digest_fehlt]` (jetzt unverändert),
  `test_real_encode_then_two_bound_address_change_and_validator` (Adresswechsel allein lädt nichts, mit neuem
  `Last-Modified` Bytevergleich wie bisher).
- Doku: spec §5.2 (Nachtrag D530, entschieden), decisions D530 (5).

## Abschluss

- Basis: `3e9420c`.
- Rot (vor dem Fix, `tests/media/test_vimp_source_content.py`): `test_open_job_is_not_fetched_again_when_only_the_v3_query_changes`
  (beide Fälle) und `test_waiting_complete_raw_file_without_job_is_not_fetched_again`: 3 failed (282 371 Body-Bytes
  statt 0). Grün schon vorher als Wächter: `test_open_job_with_changed_validator_is_fetched_again[size|last_modified]`,
  `test_open_job_without_validator_is_fetched_again`. YouTube `services/sync/tests/media/test_youtube.py::test_open_job_with_same_itag_clen_lmt_sends_no_y3`:
  vor dem Fix 1 failed (gleiches `lmt`, andere Signatur), 1 passed (anderes `lmt` lädt). Nach dem Fix alle grün.
- Rot Schritt 2 (vor dem Fix): `test_encoded_file_is_not_fetched_again_when_only_the_v3_query_changes[number|number_and_token]`
  2 failed (282 371 Body-Bytes statt 0); Wächter `test_encoded_file_with_changed_or_missing_validator_is_fetched_again`
  `[size|last_modified|etag|no_validator]` 4 passed. Nach dem Fix alle grün.
- Abnahme Schritt 1 (Worktree-venv, `uv sync --offline --all-packages`, `.venv/bin` auf PATH), Stand `3ca15ef`:
  - Erster Gesamtlauf `pytest -q`, parallel zu einem zweiten Testlauf: 5880 passed, 1 failed
    (`tests/test_vpn_scripts.py::test_hup_after_a_credential_halt_checks_again_vpn8`, Shellskript-Test ohne Bezug
    zum Diff; die Datei allein danach 5 × 108 passed).
  - Wiederholung ohne Parallellast in Teilen (je Lauf unter 10 min): `packages/core/tests` 3152,
    `services/calendar-sync/tests` 391, `services/encode-videos/tests` 135, `services/util/tests` 44,
    `services/sync/tests` 1410, `tests` ohne Syncthing/VPN 586, `tests/test_syncthing_scripts.py` 55,
    `tests/test_vpn_scripts.py` 108: zusammen 5881 passed, 0 failed.
  - `rename_to_english.py check` und `check-contracts` je 0 Befunde, `generate_locations.py --check` 0 (zwei neue
    Orte eingetragen), `git diff --check main...HEAD` ohne Befund. Docker-Abnahme entfällt (Compose und Images
    unverändert).
- Abnahme Schritt 2: volle Suite im Vordergrund ohne Parallellast in Teilen: `packages/core/tests` 3152,
  `services/calendar-sync/tests` 391, `services/encode-videos/tests` 135, `services/util/tests` 44,
  `services/sync/tests` 1410, `tests` ohne Syncthing/VPN 592, `tests/test_syncthing_scripts.py` 55,
  `tests/test_vpn_scripts.py` 108: zusammen 5887 passed, 0 failed. `rename_to_english.py check` und `check-contracts`
  je 0 Befunde, `generate_locations.py --check` 0, `git diff --check main...HEAD` ohne Befund. Docker-Abnahme entfällt.
- Review-Runde 1 (Codex, auf `23a3b60`): nicht freigabefähig, drei Befunde, alle behoben:
  - PVR-R1 [high] `download.py`, Unverändert-Abgleich: Ohne Adressbindung genügte `same_version` ein gleicher starker
    `ETag`, auch bei anderer Größe und anderem `Last-Modified` (anderer Medienkey oder anderes `format` derselben
    cmid). Behoben: Ohne Bindung müssen `ETag`, Größe und `Last-Modified` alle gleich sein, dazu eine benennende
    Version. Rot→grün: `test_equal_strong_etag_does_not_override_another_size_or_date[size|last_modified ×
    key|format]` vorher 4 failed (0 statt voller Body-Bytes).
  - PVR-R2 [medium] `download.py`, `_part_key`/`_part_state`: Bei zwei wartenden Rohteilen fiel die Wahl auf den
    Standardschlüssel, und `_part_state` behielt dessen Cache trotz fremder Identität. Behoben: Eine fremde Identität
    gilt nur, wenn genau dieser Schlüssel das einzige wartende Rohteil ist (`_waiting`); sonst voller Abruf.
    Rot→grün: `test_two_waiting_raw_files_of_foreign_identities_give_no_cache` vorher 1 failed.
  - PVR-R3 [low] `docs/decisions.md` D530 (4): Die Zusage einer strengen Prüfung nach der Übernahme widersprach (5).
    Behoben: als ersetzt durch (5) gekennzeichnet; spec §5.2 und D530 (5) nennen die Regel „alle drei gleich“.
  - Abnahme nach Runde 1: volle Suite im Vordergrund ohne Parallellast in Teilen: `packages/core/tests` 3152,
    `services/calendar-sync/tests` 391, `services/encode-videos/tests` 135, `services/util/tests` 44,
    `services/sync/tests` 1410, `tests` ohne Syncthing/VPN 597, `tests/test_syncthing_scripts.py` 55,
    `tests/test_vpn_scripts.py` 108: zusammen 5892 passed, 0 failed. Im ersten Durchlauf von `tests` scheiterten
    2 Tests an Testname und `locations.py`. Behoben durch Umbenennung (`contradicting` → `another`) und
    `generate_locations.py --write` (neuer Ort `_waiting`); danach `tests` 597 und `packages/core/tests` 3152 erneut
    grün. `rename_to_english.py check` und `check-contracts` je 0 Befunde, `generate_locations.py --check` 0,
    `git diff --check main...HEAD` ohne Befund. Docker-Abnahme entfällt.
- Review-Runde 2 (Codex `c0fc8ada`, auf `f66881c`): PVR-R1 bis PVR-R3 geschlossen, keine neuen Befunde, freigabefähig.
- Nutzerentscheidungen: D530 (5) entschieden (Nutzer 2026-11-10: „Ja, auch fertige (Recommended)“); D530 (1)–(4)
  provisorisch (Annahme des Root, Ausformung des Umsetzers).
