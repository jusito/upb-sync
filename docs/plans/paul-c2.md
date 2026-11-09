# Plan paul-c2 — Nutzerlauf vom 2026-11-09 auf 74a789d

Paket `paul-c2`, Branch `fix/paul-c2`, Basis `74a789d` (Tag `pkg/paul-c2/start`).

## Auftrag

- Nutzer: Live-Lauf des Operators am 2026-11-09T09:12Z auf Code `74a789d`.
- Beobachtung (Root, nur Fakten): PAUL-Requests A1 302, A2 200, A3 POST 302, A4 302, C1 GET 200, C2 GET 200;
  danach `error=paul_login_chain`, `comparison=c2_session_id`, `location=upb_sync.sources.paul:sync`. Vor
  field-fixes-3 (D451, D452) scheiterte die Kette schon an `c1_refresh`; die Anmeldung selbst läuft jetzt durch.
- Root: (1) aus dem redigierten Material diagnostizieren, warum die C2-Antwort nicht die erwartete
  Sitzungsnummer liefert; (2) Fix Test zuerst, wenn er in der Request-Policy bleibt (nur Parsing oder ein schon
  erlaubter GET), sonst Optionen mit Empfehlung; (3) die Fehlermeldung nennt die gescheiterte C2-Prüfung, wenn das
  billig ist (wie D452); (4) volle Suite, `check-contracts`, `rename_to_english.py check`,
  `generate_locations.py --check`, `git diff --check`.
- Keine Live-Anfragen, kein Lesen von `.env`, `panda.examples/`, rohen HAR-Dateien oder `.local/export/`.
  Paralleles Paket `fix/login-backoff` ändert A3 in `paul_login.py`; dieses Paket bleibt davon weg.

## Befund

Material: redigierte HARs `paul_login_2026-11-08` (31 Einträge, nur CSS, keine Anmeldekette), `paul_cal_export`
(#0 A1, #1 C1, #3 C2 `STARTPAGE_DISPATCH`, #7 C2 `MLSSTART`), `pruefungsanmeldungen`; redigierte Seiten unter
`samples/live-2026-11-08/paul/` (Login, MLSSTART, Prüfungsanmeldung, Terminexport, Startseite; keine davon ist
`STARTPAGE_DISPATCH`).

Beobachtet:

- C1 (#1): 200, Header `refresh: 0; URL=/scripts/mgrqispi.dll?APPNAME=CampusNet&PRGNAME=STARTPAGE_DISPATCH&
  ARGUMENTS=-N…,-N000434,-N…`, 72 Byte Body ohne Meta, ein `Set-Cookie` (`cnsc`). Der Browser schickte `cnsc`
  schon bei C1 mit (aus einem früheren Besuch), der Sync nicht.
- C2 (#3): 200, `redirect_startpage_dispatch.htm` Version 14.10.008, kein `Set-Cookie`; Request mit `cnsc`.
  Genau ein `<div id="sessionId" style="display: none;">…</div>`, zwei Ersatzlinks und eine Skript-Weiterleitung
  `window.setTimeout(function() { window.location.href = '…MLSSTART&ARGUMENTS=-N…,-N000434,'; }, 500);` mit
  einfachen Anführungszeichen.
- Unsere Erwartung (`paul_login.py`): genau ein `#sessionId`, Text gleich dem ersten `-N`-Element der
  C1-Weiterleitung; danach ein `window.location.href = '…'`. Gegenprobe: Die Seite #3 mit einer beliebigen
  15-stelligen Zahl für alle geschwärzten Stellen besteht beide Prüfungen (Skript außerhalb des Repos auf der
  redigierten Kopie; jetzt als Fixture-Test `test_login_with_observed_c1_and_c2_paul_c2`, schon vor der
  Code-Änderung grün). Die Erfolgsform der Seite passt also; der Lauf erhielt eine andere Antwort.
- Die Schwärzung ersetzt jede `-N`-Zahl ab 12 Ziffern und jeden gesammelten Secret-Wert durch denselben Platzhalter.
  Bytebilanz von #3 (`content.size` 2421 gegen 2401 Byte redigiert, 4 Platzhalter): alle vier ersetzten Werte,
  auch `#sessionId`, sind 15 Zeichen lang. Ob `#sessionId` gleich dem ersten oder dem dritten `-N`-Element von C1
  ist, lässt sich daraus nicht entscheiden; beide sind 15 Zeichen.
- Requests: Der Sync baut die C2-URL wie der Browser (Kommas in `ARGUMENTS` wörtlich, `httpx` geprüft), trägt
  `cnsc` aus C1 über den Cookie-Speicher je Host weiter und sendet keine Browser-Header (`User-Agent`, `Referer`,
  `Accept-Language`, `Sec-Fetch-*`). Die Antwort wird nicht verändert (keine Maskierung in `Reply.content`).

Ursache: offline nicht entscheidbar [V]. Mögliche Antworten, die zu `c2_session_id` führen:

1. Seite ohne `#sessionId` (CampusNet-Fehler- oder Anmeldeseite, z. B. weil Sitzung oder `cnsc` nicht angenommen
   werden, oder eine andere Weiterleitungsseite).
2. `#sessionId` mit anderem Wert: drittes Element der C1-Weiterleitung, anonyme Sitzung `000000000000001`
   (Konstante aus A1/LOGINCHECK) oder ein anderer Wert.
3. Mehrere `#sessionId`.

Weil der Befund keine Ursache belegt, gibt es keinen belegten Fix. Den Abgleich zu lockern (z. B. das dritte
Element als Sitzungsnummer anzunehmen) wäre geraten und schwächt die Bindung der Sitzung.

## Fix

Nur Diagnose, kein neuer Request, keine Policy-Änderung (D480, provisorisch):

- `services/sync/src/upb_sync/sources/paul_login.py:67-71`: `_c1_kind` heißt `_page_kind(soup,text,check)` und
  hängt die Seitenart an den übergebenen Prüfnamen; C1 unverändert `c1_refresh[_form|_script]` (D452).
- `paul_login.py:127,131-137`: C2 nennt in `comparison` die gescheiterte Prüfung mit festem Namen:
  `c2_session_id_missing` mit Seitenart `_form`/`_script`, `c2_session_id_multiple`, `c2_session_id_third`
  (Wert = drittes Element der C1-Weiterleitung), `c2_session_id_anonymous` (`000000000000001`),
  `c2_session_id_other`. Nie ein Wert der Seite. Der A3-Teil bleibt unberührt.
- `tests/fixtures/paul/dispatch.html`: aus #3 minimiert, jetzt mit Ersatzlinks und der beobachteten
  `setTimeout`-Weiterleitung; Herkunft in `tests/fixtures/paul/herkunft.json`. Keine Namen, keine Werte.
- `tests/helpers/paul_mock.py`: C2-Body überschreibbar (`c2_body`), `session_wrong` nimmt auch einen Wert.
- `docs/spec.md` (Liste der `comparison`-Namen), `docs/decisions.md` D480,
  `packages/core/src/upb_sync_core/output/locations.py` (generiert).

Optionen, falls der nächste Lauf die Ursache zeigt:

- (A) wie umgesetzt, nur Diagnose (empfohlen: zeigt die Ursache, die Prüfung bleibt streng).
- (B) `c2_session_id_third`: drittes Element als Sitzungsnummer annehmen (reine Parsing-Änderung, in der Policy).
- (C) `c2_session_id_missing_form` oder `_anonymous`: CampusNet nimmt die Sitzung nicht an; mögliche Abhilfen sind
  Browser-Header (`User-Agent` und `Accept` lässt die Header-Prüfung der Policy schon zu, `Referer`,
  `Accept-Language` und `Sec-Fetch-*` nicht) oder `cnsc` vor A1 über einen PAUL-Startseitenabruf (neuer Request,
  D451 Option B). Beides ist unbelegt; der Startseitenabruf braucht eine Policy-Entscheidung.

## Rot/Grün

- `services/sync/tests/sources/test_paul_login.py::test_c2_names_the_failed_session_id_check_paul_c2`
  (8 Varianten): rot, alle mit `comparison=c2_session_id`; danach grün.
- `test_chain_error_names_the_failed_check_field_fixes_2[session_wrong]`: Erwartung `c2_session_id` →
  `c2_session_id_other`; rot, danach grün.
- `test_login_with_observed_c1_and_c2_paul_c2` (beobachtete C1- und C2-Form, MLSSTART mit eigener Sitzung): vor
  und nach der Änderung grün; belegt, dass die Erfolgsform der Browserseite die Prüfung besteht.
- Übrige PAUL-Login-Tests mit der neuen Fixture grün (34 passed).

## Abschluss

- Auftrag: siehe oben (Nutzerlauf 2026-11-09T09:12Z, Beobachtung des Root).
- Basis: `74a789d` (`pkg/paul-c2/start`).
- Entscheidungen: D480, provisorisch als Annahme des Root, nachträglich zu bestätigen.
- Abnahme: Volle Suite mit `.venv` des Worktrees im `PATH`: 5414 passed (960 s); nach der Umbenennung einer
  Testkonstante (Wortprüfung) `test_paul_login.py` und `tests/test_contract_docs.py` erneut: 40 passed. Ohne Befund:
  `rename_to_english.py check` und `check-contracts` (je 0 Befunde), `generate_locations.py --check`,
  `git diff --check`. Docker-Abnahme entfällt, weil Compose und Images unverändert sind.
- Review-Runden: Runde 1 (Codex `b15e5117`, auf `99c961b`): keine Befunde, freigabefähig.
- Nutzerentscheidungen: keine neuen.
