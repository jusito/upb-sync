# Plan keep-checkmarks: das Häkchen des Nutzers bleibt beim Aktualisieren einer Aufgabe

Status: Paket 2026-11-26 · Branch `feat/keep-checkmarks` · Basis `main` 4e39162 (`pkg/keep-checkmarks/start`) ·
Entscheidung D592 · Spec §5.5 (Nachtrag 2026-11-26 bei den Aufgaben) · request-policy §2.7 (K6).

## Auftrag

Nutzer (Chat, 2026-11-26), wörtlich: „Häkchen sollte bleiben“. Anlass: calendar-sync überschrieb ein vom Nutzer
gesetztes Häkchen an einer Aufgabe (VTODO), sobald sich unser Inhalt änderte (D314 (4), zuletzt D591: eine Änderung von
`CALENDAR_REMINDER_DAYS` schrieb alle offenen Aufgaben neu).

Abnahmekriterien (Hauptagent): Test zuerst (rot, dann grün): Nutzer-Häkchen und geänderter Inhalt → geschriebene
Fassung erledigt; ETag gleich → kein Lesen; unser „erledigt“ bleibt; Löschung unverändert. Aufwand klein halten.

## Änderung

- Regel (D592): Hat sich der Inhalt einer offenen Aufgabe geändert und weicht ihr ETag von dem ab, den wir zuletzt
  geschrieben haben (oder wir kennen keinen), liest der Dienst die Fassung des Servers (K6) und schreibt die neue
  Fassung erledigt, wenn die gelesene `STATUS:COMPLETED` hat (`COMPLETED` des Servers, sonst die Zeit des Laufs).
  Gleicher ETag: kein Lesen. Unser „erledigt“ oder „abgesagt“ bleibt; Löschungen unverändert.
- `net/rules.py`, `net/policy.py`: K6 = `GET` auf `<auf><32 hex>.ics` aus dem letzten K3 der Aufgabenliste, ohne
  Bedingung, `Content-Type`, `Depth` und Body. Die Methode `GET` bleibt für die Quellen-Regeln wie bisher.
- `reconcile.py`: `Put.read_first` und `Put.completed` (nur Aufgabenliste, nur offener Inhalt).
- `tasks.py`: `checkmark` (liest die Fassung des Servers), `with_checkmark` (macht den offenen Körper erledigt, ohne
  Erinnerungen).
- `dav.py`, `service.py`: `get`; der Dienst liest vor dem PUT. 404 beim Lesen: weiter schreiben; anderer Status: nicht
  überschreiben, als fehlgeschlagen zählen (KH4).
- `storage/state.py`: ein Aufgaben-Eintrag darf `completed` tragen (Annahme, damit das Häkchen auch die zweite
  Änderung übersteht, ohne bei gleichem ETag zu lesen; Version 2 bleibt, alte Dateien bleiben gültig).
- Testhelfer `tests/helpers/dav_mock.py`: `GET`. `scripts/dev/english_words.toml`: fünf englische Wörter.

## Tests (Test zuerst)

`services/calendar-sync/tests/test_reconcile.py` (Lesen nur bei fremdem ETag, nie beim Kalender, nie bei erledigtem
Inhalt; gespeichertes Häkchen ohne Lesen), `test_tasks.py` (Zeit des Servers, Faltung, Fallback, Körper),
`test_service.py` (volle Läufe gegen den Mock: ein Lesen, dann PUT; zweite Änderung ohne Lesen; Abhaken durch den
Nutzer; Lesen mit 404 und 403), `packages/core/tests/net/test_policy_dav.py` (K6 erlaubt und abgelehnt),
`packages/core/tests/storage/test_calendar_state.py` (`completed`).

## Review-Runden

- **Codex-Review Runde 1** (auf `10b3cd3`): nicht freigabefähig, zwei Befunde.
  - KC-R1 (high) `tasks.py`: Ungültige GET-Antworten (leerer Body, HTML) galten als „offen“; bei HTTP 200 schrieb der
    Dienst danach `NEEDS-ACTION` und konnte das Häkchen löschen. Behandelt: `tasks.checkmark` wirft `ValueError`, wenn
    die Antwort kein Kalender mit `VTODO` ist (`BEGIN:`/`END:` von `VCALENDAR` und `VTODO`); der Dienst schreibt diese
    Aufgabe dann nicht und zählt es wie andere Lesefehler als fehlgeschlagen (`_rejected`, KH4). Rot (ohne Fix):
    `test_checkmark_of_something_that_is_no_task_is_an_error_kc_r1` (5 Fälle) und
    `test_unreadable_server_version_is_never_overwritten_kc_r1` (3 Fälle, HTTP 200 mit kaputtem Body); grün mit dem Fix.
  - KC-R2 (medium) `reconcile.py`: Nach einem PUT ohne starken Antwort-ETag übernahm der Lauf den ETag der Liste
    ungeprüft und behielt `completed`; hatte der Nutzer das Häkchen zurückgenommen, erschien es bei der nächsten
    Änderung wieder. Behandelt: Mit gespeichertem `completed` und unbekanntem ETag wird der ETag nicht übernommen
    (gezählt als unverändert, nichts gesendet); `ours` bleibt falsch, der nächste Inhaltswechsel liest erneut. Ohne
    `completed` bleibt die Übernahme wie bisher. Rot (ohne Fix):
    `test_unknown_server_version_is_not_taken_over_with_a_stored_checkmark_kc_r2` und
    `test_removed_checkmark_does_not_come_back_after_a_put_without_an_etag_kc_r2` (Mock mit `put_etag="none"`); grün
    mit dem Fix. Die zehn roten Tests der Runde wurden vor dem Fix einzeln beobachtet (10 failed, 226 passed).
  - Abnahme der Runde: `services/calendar-sync/tests`, `packages/core/tests/net` und `packages/core/tests/storage`
    zusammen 2256 bestanden; `rename_to_english.py check` 0 Befunde (zwei Wörter in `english_words.toml`),
    `generate_locations.py --check` sauber, `git diff --check main...HEAD` sauber.

## Abschluss

- Auftrag und Basis: siehe oben (Basis `4e39162`).
- Rot (Test zuerst, ohne Code): 35 Tests der neuen und geänderten Fälle schlugen fehl (`test_reconcile`,
  `test_tasks`, `test_service`, `test_policy_dav`, `test_calendar_state`); der geänderte Test
  `test_user_change_kept_until_ours_changes_deleted_task_created_again_cc20` erwartet nun das bleibende Häkchen statt
  `NEEDS-ACTION`.
- Grün: `services/calendar-sync/tests` und `packages/core/tests` zusammen 4033 bestanden; `tests/` 766 bestanden.
  `rename_to_english.py check` und `check-contracts` 0 Befunde, `generate_locations.py --check` sauber,
  `git diff --check main...HEAD` sauber. Docker-Abnahme: keine.
- Nutzerentscheidung: D592 (Zitat oben). Offen, vom Root zu bestätigen: Lesen auch ohne bekannten ETag, 404 beim
  Lesen, Feld `completed` im Dienststand.
