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
