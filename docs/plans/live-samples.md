# Paket live-samples: gespeicherte Seiten schwärzen, zwei Live-Fehler beheben

## Auftrag

Nutzer, 2026-11-08: „Ich habe dir für Paul in .local/tmp ein paar Dinge abgelegt, login, nach login,
terminexport. + 72242 (Seminar) und Arbeits und Organisationspsychologie auch.“

Auftrag des Root (Subagent, 2026-11-08):

1. Die gespeicherten Seiten ohne Lesen der Rohinhalte schwärzen (PANDA mit `html_redact.py`, PAUL mit einer
   neuen PAUL-fähigen Variante), Leak-Scan 0 Treffer, Originale löschen.
2. Live-Fehler `paul_login_form` (A1 302, A2 200, dann Fehler) testgetrieben beheben; „after login“ und
   „terminexport“ gegen die Erwartungen der C-Regeln prüfen.
3. Kurs 72242 (`role_unclear`): Ursache finden; beheben nur, wenn die Seite klar eine Studierendenrolle zeigt
   und die Prüfung das Muster verfehlt.
4. Kurs 71335 auf Auffälligkeiten prüfen (`internal_error` behandelt das Paket field-fixes).

Grenzen: keine eigenen Live-Requests, kein Merge, keine Tags.

Basis: `main` 97c2e47 (`pkg/live-samples/start`), Branch `fix/live-samples`.

## Schritt 1: Schwärzung

- Werkzeuge (ignoriert, `.local/agents/scratch/`): `paul_html_redact.py` (Positivliste: Struktur bleibt,
  jeder nicht als harmlos bekannte Wert wird Platzhalter; Session-Nummern, `ARGUMENTS`, Filetransfer-Schlüssel
  samt Parametername (B3), OIDC/SAML-Werte, CSRF- und versteckte Felder, Cookies in Skripten, lange Tokens,
  E-Mail, 7–11-stellige Zahlen, eigener Name und Denylist; Modus `--names-only` für Moodle-Seiten nach
  `html_redact.py`: Namen und E-Mail-Adressen, Moodle-IDs bleiben) und `html_leakscan.py` (unabhängige Detektoren, gibt nur maskierte Kontexte aus).
- Ablage: `.local/agents/samples/live-2026-11-08/` (`paul/`, `panda/`); `_files/`-Ordner nicht kopiert.
- Gesammelte Secret-Werte (verschieden, je Datei erstmals): Login 18, PAUL-Startseite 130, „after login“ 372
  (+32 Namenstreffer), „terminexport“ 23 (+1 Namenstreffer); PANDA je Datei 1 (`sesskey`) und 4/4/7 Namenstreffer.
  Resttreffer 0. Leak-Scan, Stand nach Runde 1 (LS-R1): alle Detektoren (Namen, Session-Werte, Cookies,
  Zahlen ab 12 und 7–11 Stellen, E-Mail, Tokens, Formular- und Query-Werte, Schlüsselwörter) laufen auf allen
  7 Kopien und den 4 geänderten PAUL-Fixtures (`login.html`, `dispatch.html`, `mlsstart.html`, `herkunft.json`):
  0 Treffer. Auf den 3 Moodle-Seiten legt der Scan dabei Treffer nur in festgelegten Moodle-Strukturkontexten
  beiseite und zählt sie (474, 451, 821): Moodle-IDs in IDs, `data-*` und sicheren Query-Schlüsseln,
  Zeitstempel in YUI-IDs, Pfade, Element-IDs aus Namen und Zahl, `uniqid()`-IDs mit Zeitstempel 2025–2028,
  Radio-Werte bis 3 Zeichen, `data-state`. Vor Runde 1 lief auf den Moodle-Seiten nur der Teil Namen, Session
  und Cookies; dabei blieben 2 E-Mail-Adressen in der Kopie von 71335 unentdeckt (jetzt `[EMAIL]`).
  Unabhängige E-Mail-Zählung über alle 7 Kopien: 0. Strukturabgleich vor dem Löschen (nur Wahrheitswerte):
  Formulare, Feldnamen, Optionen und Template-Kommentare gleich; einzige geänderte Formularwerte
  `sessionno`, `ReturnUrl`-Query und `__RequestVerificationToken`.
- Originale in `.local/tmp` (HTML und `_files/`) gelöscht; erst danach die Kopien gelesen.

## Schritt 2: PAUL

### Befund `paul_login_form`

Das A2-Formular war nie beobachtet (O-D1, Fixture „rekonstruiert, nicht beobachtet“). Die Kopie zeigt drei
Abweichungen, jede allein löst `paul_login_form` aus:

1. `action=""`: Das Formular sendet an die eigene Seiten-URL; `urljoin(DSF, "")` ergab nur den Host.
2. `CancelUrl` ist leer; erwartet war das Callback-Präfix.
3. `RememberLogin` kommt zweimal (Kontrollkästchen `true`, vorausgewählt, plus verstecktes `false`).

Daneben ein Link „Login with BundID“ (`/IdentityServer/External/Challenge`) ohne Formular; er stört nicht.

Folgefehler, den der Live-Lauf noch nicht erreicht hat: `#sessionId` steht auf `STARTPAGE_DISPATCH`
(redigierter HAR `paul_cal_export` Antwort #3), nicht auf `MLSSTART` (`currentevents.htm`, HAR Antwort #7 und
Kopie „after login“). Die Prüfung auf `MLSSTART` hätte nach dem Formular-Fix `paul_login_chain` ergeben.

### Fix (D380, provisorisch)

- `paul_login._form`: `action` gegen die URL der A2- bzw. A3-Antwort auflösen, Host und Pfad prüfen;
  `RememberLogin` einmal oder als Paar; `CancelUrl` leer oder mit Callback-Präfix.
- A3 sendet `CancelUrl` leer wie der Browser; `RememberLogin=false` genau einmal; POST weiter ohne Query.
- Policy: Regel A3 erlaubt `CancelUrl` leer (`rules.py`, request-policy.md §2.3).
- `#sessionId`-Gleichheit auf der Dispatch-Seite; `MLSSTART` wird nur geladen (Status 200).
- Fixtures: `login.html` aus der Kopie (minimiert, Platzhalter), `dispatch.html` mit `#sessionId`,
  `mlsstart.html` als `currentevents.htm` ohne `#sessionId`, neues `tests/fixtures/paul/herkunft.json`.

### „terminexport“ und „after login“

- `export_form` liest die Kopie ohne Fehler: 12 Monate 2026-11 bis 2027-10, keine Warnung; feste Felder,
  `week`-Auswahl mit Option `0`, Ziel `mgrqispi.dll` wie erwartet. Kein Änderungsbedarf.
- „after login“: `currentevents.htm`, Version 14.10.008, Menü-IDs 000434 und 000441 wie in C2/C4;
  einzige Abweichung ist das fehlende `#sessionId` (siehe oben).

### Rot/Grün

| Test | Rot (vor dem Fix) | Grün |
|---|---|---|
| `test_paul_login.py` (Kette, Zählerprüfungen, A3-Abweisung) | 12 failed, Ursache `paul_login_form` | passed |
| `test_end_to_end_d.py`, `test_paul_source.py` (PAUL-Läufe) | 11 failed | passed |
| `test_policy_rules.py::A3 CancelUrl leer` | failed | passed |
| `test_fixtures_anonymous.py` (Manifest, beobachtetes Login) | – | passed |

Basis ohne Teständerungen: 470 passed. Angepasst: Fall „other target“ ersetzt jetzt `action=""`, weil das
beobachtete Formular keine feste `action` trägt.

## Schritt 3: Kurs 72242 (`role_unclear`)

Die Kursseite zeigt keine Rolle ausdrücklich: kein `form.editmode-switch-form` (keine Bearbeitungsrechte),
Navigation „Kurs“, „Bewertungen“ (`/grade/report/index.php?id=72242`), „Mehr“; Aktivitäten: 1 Forum,
2 Dateien (PDF, MP4), 1 Textseite, 2 Textfelder (eines mit `iframe`), 2 Aufgaben, **2 Workshops**.

Wahrscheinliche Ursache (Vermutung, Code und Moodle-Quelltext, nicht beobachtet): Ein Workshop hat zwei
Bewertungsaspekte (`workshop_grade_item_update`, `itemnumber` 0 und 1, `mod/workshop/lib.php`, Moodle 4.5), beide
verlinken auf dieselbe `/mod/workshop/view.php?id=<cmid>` (`grade_helper::get_activity_link`, `grade/lib.php`).
`read_grade_rows` wirft bei einer doppelten cmid `grade_unknown`; `check_role` fängt den `PandaError` und lässt
die Rolle `unclear`. Nicht behoben: Die Kursseite zeigt keine Studierendenrolle eindeutig, die P13-Seite von 72242
liegt nicht vor, und der Fix berührt das Notenmodell (Zeilen je cmid). Nötiger Beleg: gespeicherte Seite
„Bewertungen“ (Übersicht für Teilnehmer/in) von 72242. Die mitgelieferte Übersicht gehört zu Kurs 72243
(L.079.05704), zeigt `table.user-grade` mit 2 Tests und keine Workshops.

## Schritt 4: Kurs 71335

Unauffällig: 12 Aktivitäten (1 Forum, 1 Link, 7 PDF-Dateien, 3 Aufgaben mit Terminen), keine Einschränkungen,
keine verborgenen Abschnitte, kein Video, kein `iframe`. Drei Dateien zeigen kein Typ-Badge, sind aber PDF.
`internal_error` bleibt beim Paket field-fixes.

## Abschluss

- Basis-Commit: 97c2e47.
- Entscheidungen: D380 (provisorisch — Annahme des Root, nachträglich zu bestätigen).
- Abnahme (`.venv/bin` im `PATH`, Worktree-eigene `.venv`): volle Suite 5357 passed (937 s);
  `rename_to_english.py check` 0 Befunde, `check-contracts` 0 Befunde (neuer `keep`-Eintrag für den
  Manifest-Schlüssel `quelle` in `tests/test_fixtures_anonymous.py`), `generate_locations.py --check` sauber,
  `git diff --check` sauber; Doku- und Vertragstests (`test_contract_docs`, `test_english_contracts`,
  `test_rename_to_english`, `test_repository_layout`, `test_locations`, `test_policy_rules`) 468 passed.
  Commits über `.githooks/pre-commit`. Kein Docker-Gate (keine Image- oder Compose-Änderung).
- Live-Bestätigung (Operator): ein regulärer PAUL-Lauf; Erwartung A1–A4, C1, C2 ×2, dann C3/C4.
- Review-Runden:

| Runde | Prüfer, Stand | Befunde | Behandlung |
|---|---|---|---|
| 1 | Codex, d46b3e3 | LS-R1 (medium): `html_leakscan.py` beendete den Scan von Moodle-Seiten vor den Detektoren für E-Mail, Zahlen und Tokens; 2 E-Mail-Adressen in der PANDA-Kopie von 71335; die Aussage „Leak-Scan 0“ war zu weit | Scanner prüft Moodle-Seiten mit allen Detektoren (Strukturkontexte gezählt), Adressen in der Kopie geschwärzt (`--names-only` schwärzt jetzt auch E-Mail), Scan über 11 Dateien 0 Treffer, Aussage oben eingegrenzt. Kein Fixture betroffen: aus den PANDA-Kopien ist keines abgeleitet, die PAUL-Fixtures enthielten keine Adresse. Urteil sonst freigabefähig |
