# Plan paul-session — frische Browser-Anmeldung gegen unsere PAUL-Kette

Paket `paul-session`, Branch `fix/paul-session`, Basis `64c1bae` (Tag `pkg/paul-session/start`).

## Auftrag

- Nutzer: Live-Läufe des Operators am 2026-11-09T11:28Z (Code `27eef92`) und 2026-11-10T16:28Z (Code `64c1bae`):
  A1 302, A2 200, A3 POST 302, A4 302, C1 GET 200, C2 GET 200, danach `paul_login_chain`
  `comparison=c2_session_id_missing` (D480: C2 ohne `#sessionId`, weder Anmeldeformular noch Skript-Weiterleitung).
- Nutzer: neue Aufzeichnung 2026-11-10 im privaten Fenster (Netzwerkfilter „Alle“, Logs behalten, Anmeldung,
  Stundenplan geöffnet, keine Abmeldung); redigierter HAR `paul_fresh_login_2026-11-10` unter `har-redacted/`
  (`scratch/har_redact.py`: 285 Secret-Werte und 44 Namen ersetzt, 0 Resttreffer).
- Root: (1) Browserablauf Schritt für Schritt mit unserer Kette vergleichen (Requests, Reihenfolge, Redirects,
  Cookies und Request-Header nach Namen, C1/C2-URLs und Antwortformen), Abweichung finden; (2) Fix Test zuerst,
  wenn er in der Request-Policy bleibt (gleiche Hosts, Pfade, Methoden; Cookie-Behandlung oder gewöhnliche
  Browser-Header), sonst nur Diagnose mit Optionen; (3) volle Suite, `check-contracts`, `rename_to_english.py check`,
  `generate_locations.py --check`, `git diff --check`.
- Keine Live-Anfragen, kein `docker compose`, kein Lesen von `.env`, `panda.examples/`, `.local/tmp/`,
  `.local/export/` oder HAR außerhalb von `har-redacted/`.

## Befund

Werkzeuge (nur Namen, Formen und Längen, keine Werte): `scratch/paul-session/flow.py`, `cookies.py`, `refs.py`,
`detail.py`, `browser_headers.py`. Die Schwärzung ersetzt Werte durch denselben Platzhalter; verglichen wurden
Struktur, Namen, Reihenfolge und Längen.

Browserablauf (Dokument-Requests, Nummern = HAR-Einträge; alle HTTP/2):

| # | Schritt | Status | Request-Cookies | Set-Cookie | Referer |
|---|---|---|---|---|---|
| 0, 7, 15 | PAUL-Startseite `/`, `STARTPAGE_DISPATCH` anonym (`-N000000000000001`), `EXTERNALPAGES` | 200 | – | – | –, PAUL-Ursprung |
| 41 | A1 | 302 → A2 | – | – | PAUL-Ursprung |
| 42 | A2 | 200 | – | `Antiforgery.Datenlotsen.IdentityServer_…` | PAUL-Ursprung |
| 51 | A3 POST | 302 → A4 (relativ) | Antiforgery | `idsrv.session`, `idsrv` | volle A2-URL |
| 52 | A4 | 302 → C1 | Antiforgery, `idsrv.session`, `idsrv` | `idsrv` | volle A2-URL |
| 53 | C1 `LOGINCHECK` | 200, `refresh: 0; URL=…STARTPAGE_DISPATCH&ARGUMENTS=-N…,-N000434,-N…`, 72 Byte | **keine** | `cnsc` | `https://paul-dsf.uni-paderborn.de/` |
| 54 | C2 `STARTPAGE_DISPATCH` | 200, 2421 Byte `redirect_startpage_dispatch.htm` | `cnsc` | – | `https://paul.uni-paderborn.de/` |
| 59 | C2 `MLSSTART` (`ARGUMENTS=-N…,-N000434,`) | 200 | `cnsc` | – | PAUL-Ursprung |
| 78, 90 | `SCHEDULER` (Stundenplan, für den Sync verboten) | 200 | `cnsc` | – | PAUL-Ursprung |
| 102, 111, 127 | C4 `SCHEDULER_EXPORT`, C5 POST, C7 `filetransfer.exe` | 200 | `cnsc` | – | PAUL-Ursprung |

Beobachtet:

- **`cnsc` bei C1:** Der frische Browser sendet bei C1 kein Cookie, genau wie der Sync. Der Verdacht aus paul-c2
  (der Browser trug `cnsc` schon bei C1) stammte aus einem älteren Profil und ist widerlegt. `cnsc` kommt erst mit
  C1 und geht ab C2 bei jedem PAUL-Request mit; es ist das einzige Cookie an `paul.uni-paderborn.de`. Die Seiten
  #0, #7 und #15 vor A1 setzen keine Cookies; der Vorabruf bringt also keinen Zustand mit.
- **Kette, URLs, Redirects:** Reihenfolge A1→A2→A3→A4→C1→C2→MLSSTART wie bei uns; C1 als Location von A4, C2 aus
  dem `refresh`-Header von C1, MLSSTART aus der Skript-Weiterleitung von C2. C1-Antwort ohne Meta, `refresh: 0`
  (wie Mock-Variante `c1_observed`). Die C2-Seite #54 ist wie in paul-c2 `redirect_startpage_dispatch.htm` mit
  genau einem `#sessionId`, zwei Ersatzlinks und `setTimeout`-Weiterleitung, strukturgleich zu `paul_cal_export`
  #3 und zur Fixture `dispatch.html`. Die anonyme Dispatch-Seite #7 hat dieselbe Vorlage, nur mit Ziel
  `EXTERNALPAGES`.
- **Request-Header (nachgewiesene Abweichung):** Der Browser sendet bei jedem Request `User-Agent` (Firefox 153), `Accept`,
  `Accept-Language` (`en-GB,en;q=0.9`; PAUL antwortet trotzdem deutsch, `lang="de"`), `Accept-Encoding`, `Referer`,
  `Sec-Fetch-Dest/Mode/Site(/User)`, `Upgrade-Insecure-Requests`, `Priority`, `TE`, `Sec-GPC`, `Connection`.
  PAUL antwortet mit `Referrer-Policy: strict-origin`, daher geht an `paul.uni-paderborn.de` als `Referer` nur ein
  Ursprung: bei C1 der von `paul-dsf`, danach immer der von PAUL. Der Sync sendet über `httpx.HTTPTransport`
  ohne `httpx.Client` (`transport.py`) nur `Host` und `Cookie`: geprüft mit `httpx.Request(...).headers.raw` →
  nur `Host` und `Cookie`; die Client-Standardheader (`User-Agent: python-httpx/…`, `Accept: */*`) gibt es ohne
  `httpx.Client` nicht. **Kein `User-Agent`, kein `Accept`, kein `Referer`** ist damit eine nachgewiesene
  Header-Abweichung zwischen dem erfolgreichen Browser-C2 und unserem C2; dass sie der einzige Unterschied ist, ist
  nicht belegt (siehe Ursache).
- **Antwortform unseres C2:** `c2_session_id_missing` ohne Suffix heißt: kein Formular, keine
  `location`-Weiterleitung im Skript. `_page_kind` auf die Browserseiten angewandt: beide Dispatch-Seiten (#7, #54)
  → `_script`, `SCHEDULER`/`SCHEDULER_EXPORT` → `_form`, `MLSSTART` (#59) und die C5-Antwort (#111) → ohne Suffix.
  Unser C2 erhielt also eine Seite ohne Formular und ohne Weiterleitung (Art einer Fehler- oder Startseite im
  PAUL-Rahmen), keine Dispatch-Seite und kein Anmeldeformular [V für den Inhalt].
- Längen aus `headersSize`: Der `cnsc`-Wert hat 20 Zeichen; die `Set-Cookie`-Zeile von C1 ist ganz geschwärzt,
  ihre Attribute sind offline nicht bestimmbar. Der Sync speichert Cookies je Host ohne Attribute; dass PAUL die
  Sitzung bei uns gleich behandelt, ist damit nicht belegt.

Ursache: offen [V]. Die Kette gleicht dem Browser in Requests, Reihenfolge, Redirects, URLs und Cookie-Namen;
nachgewiesen ist eine Header-Abweichung (Navigations-Header). Offline weder belegt noch ausgeschlossen sind:

- **Protokoll:** Der Browser nutzte HTTP/2, der Sync nutzt `httpx.HTTPTransport` ohne HTTP/2.
- **Zeitabstand:** Im HAR liegen rund 51 ms zwischen Ende C1 und Beginn C2; ob PAUL serverseitig eine Wartezeit
  braucht, ist weder belegt noch ausgeschlossen.
- **Wertebeziehungen:** Die Schwärzung bildet das erste und dritte `ARGUMENTS`-Element der `refresh`-URL von C1 und
  `#sessionId` von C2 auf denselben Platzhalter ab; ob sie gleich oder verschieden sind, ist nicht prüfbar.
- **Cookie-Attribute:** Die `Set-Cookie`-Zeile von C1 ist ganz geschwärzt; gleiche Sitzungsbehandlung ist nicht
  belegt.

Vermutung: Am wahrscheinlichsten bewertet PAUL bei `STARTPAGE_DISPATCH` den fehlenden `User-Agent` oder `Referer`.

## Fix

In der Policy (gleiche Hosts, Pfade, Methoden; nur gewöhnliche Browser-Header, die nichts dauerhaft ändern), D520,
provisorisch:

- `packages/core/src/upb_sync_core/net/client.py`: `PAUL_HEADERS` (User-Agent, Accept, Accept-Language wie
  beobachtet); `PolicyClient.send` setzt sie für `paul.uni-paderborn.de` und `paul-dsf.uni-paderborn.de`, an
  `paul.uni-paderborn.de` dazu `Referer`: `https://paul-dsf.uni-paderborn.de/` bei C1 (Herkunft A4), sonst
  `https://paul.uni-paderborn.de/`. Gilt damit auch für C3–C7.
- `packages/core/src/upb_sync_core/net/policy.py`: `Accept-Language` und `Referer` nur für Regeln der PAUL-Hosts;
  `Referer` nur genau einer der beiden Ursprünge (nie Pfad, nie Sitzungsnummer), an andere Nicht-Y-Hosts nie.
- Bewusst weggelassen: `Sec-Fetch-*`, `Upgrade-Insecure-Requests`, `Priority`, `TE`, `Sec-GPC`, `Origin`, HTTP/2,
  `Referer` an `paul-dsf` (A3/A4 trügen die volle A2-URL) und der Vorabruf der Startseite (neuer Request, keine
  Cookies).
- Tests: `tests/fixtures/paul/browser_headers.json` (Herkunft in `herkunft.json`: HAR #41, #53, #54, #59; nur die
  vier Header, keine Secrets, keine Namen); `test_paul_requests_carry_the_browser_headers_paul_session`;
  Policy-Fälle in `tests/helpers/policy_cases.py` (3 erlaubt, 4 abgelehnt).
- Doku: `docs/request-policy.md` §1.8, `docs/spec.md` §3 PAUL, `docs/decisions.md` D520.

Optionen, falls der nächste Live-Lauf weiter `c2_session_id_missing` meldet:

- (A) wie umgesetzt (empfohlen: billig, in der Policy, deckt `User-Agent`, `Accept` und `Referer` in einem Lauf ab).
- (B) zusätzlich `Sec-Fetch-*` und `Upgrade-Insecure-Requests` (Policy-Ergänzung, unbelegt).
- (C) Diagnose: den Vorlagennamen der C2-Seite (Datenlotsen-Kommentar `filename: …htm`) als festen Namen aus einer
  Liste bekannter Vorlagen melden; braucht eine Entscheidung zu D410/D480 (nie Werte der Seite).
- (D) eigener `User-Agent` (z. B. wie `upb-sync-calendar-sync`) statt des Browser-Strings, falls der Nutzer keinen
  Browser-String will; dann ist offen, ob PAUL ihn wie einen Browser behandelt.
- (E) die offenen Kandidaten aus „Ursache“ (HTTP/2, Zeitabstand C1→C2, Wertebeziehungen der `ARGUMENTS`-Elemente zu
  `#sessionId`, Cookie-Attribute von C1) als nächste Diagnoseziele; je eine eigene Entscheidung, nie Werte melden.

## Rot/Grün

- `services/sync/tests/sources/test_paul_login.py::test_paul_requests_carry_the_browser_headers_paul_session`:
  rot (A1 trug nur `host`), danach grün.
- `packages/core/tests/net/test_policy_rules.py::test_case` und `test_client.py::test_case_through_the_client` für
  `C2 mit Browser-Headern`, `C1 mit Referer paul-dsf`, `A1 mit Accept-Language`: je rot, danach grün;
  `C2 Referer mit Pfad`, `C2 Referer fremder Ursprung`, `Referer an PANDA`, `Accept-Language an PANDA` abgelehnt,
  vor und nach der Änderung grün.

## Abschluss

- Auftrag: siehe oben (Nutzerläufe 2026-11-09T11:28Z und 2026-11-10T16:28Z, Aufzeichnung 2026-11-10).
- Basis: `64c1bae` (`pkg/paul-session/start`).
- Entscheidungen: D520, provisorisch als Annahme des Root, nachträglich zu bestätigen.
- Abnahme: Volle Suite mit `.venv` des Worktrees im `PATH`: 5740 passed (1088 s). Ohne Befund:
  `rename_to_english.py check` (nach Aufnahme von `browser`, `came`, `referer` in `english_words.toml`) und
  `check-contracts` (je 0 Befunde), `generate_locations.py --check`, `git diff --check`. Docker-Abnahme entfällt,
  weil Compose und Images unverändert sind; die Wirkung zeigt erst der nächste Live-Lauf des Operators.
  Nach Runde 1 (nur Test und Doku, kein Produktcode): `test_paul_login.py`, `test_paul_source.py`,
  `test_end_to_end_d.py`, `test_policy_rules.py`, `test_client.py`: 934 passed; `check-contracts`,
  `rename_to_english.py check` (je 0 Befunde), `generate_locations.py --check`, `git diff --check main...HEAD` ohne Befund.
- Review-Runden:
  - Runde 1 (Codex, `23fc883`, freigabefähig): PS-R1 [medium] Plan und D520 nannten die Header-Abweichung den
    „einzigen“/„verbleibenden“ Unterschied, obwohl HTTP/2, rund 51 ms zwischen C1 und C2, die durch die Schwärzung
    nicht prüfbaren Wertebeziehungen (erstes/drittes `ARGUMENTS`-Element, `#sessionId`) und die geschwärzten
    Cookie-Attribute offen sind. Behoben: „nachgewiesene Header-Abweichung; Ursache offen“, offene Kandidaten unter
    „Ursache“ und in D520, Option (E). PS-R2 [low] Der Regressionstest endete vor C3–C7 und prüfte keinen folgenden
    Nicht-PAUL-Request. Behoben: Der Test liest jetzt über `read_paul` die ganze Kette (A1–C2, MLSSTART, 2×C3, C4,
    6×(C5, C7)), prüft die Header je Schritt und danach einen Request an `www.uni-paderborn.de` ohne
    `User-Agent`, `Accept`, `Accept-Language` und `Referer`. Mutationsprobe in `client.py` (je zurückgesetzt):
    D520-Block aus → rot bei A1; `User-Agent`/`Accept` auch an andere Hosts → rot beim Uni-Web-Request; `Referer`
    nur mit `provenance` → rot bei C3 (der Test von `23fc883` blieb dabei grün).
- Nutzerentscheidungen: keine neuen.
