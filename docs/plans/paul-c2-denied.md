# Plan paul-c2-denied — C2 liefert die anonyme Seite mit Zugriffsverweigerung

Paket `paul-c2-denied`, Branch `fix/paul-c2-denied`, Basis `10e8b2e` (Tag `pkg/paul-c2-denied/start`).

## Auftrag

- Nutzer: Live-Lauf des Operators am 2026-11-11T21:04Z auf Code `10e8b2e`, `--source paul`: A1 302, A2 200, A3 POST 302,
  A4 302, C1 200, C2 200, dann die D540-Zeile `step=paul_page comparison=c2_session_id_missing` mit
  `page={"size":"below_64k","type":"html","templates":["foot","head","other"],"body":"other","title":"upb",
  "ids":["cn_loginForm","forgotPassword_btn","logIn_btn","pageContainer","pageContent","pageFoot"],"other_ids":87,
  "programs":["ACTION","CHANGELANGUAGE","CREATEACCOUNT","EXTERNALPAGES","LOSTPASS"],"actions":[],
  "markers":["denied_text","session_anonymous"],"forms":0,"scripts":9,"iframes":0,"refresh_metas":0}`.
- Root: (1) Seite bestimmen (Abgleich mit den redigierten Seiten) und was PAUL damit meint; (2) Ursache offline suchen:
  Cookie-Behandlung (`Set-Cookie`-Parsing, Attribute, mehrere Zeilen, `Domain`/`Path` nach RFC 6265, Cookies aus
  A3/A4), Sitzungselement aus C1, HTTP/2, Zeitabstand; Cookie-Namen je Request/Antwort im Mitschnitt vergleichen;
  (3) nur Belegtes beheben, Test zuerst, in der Request-Policy; sonst Hypothesen nach Rang und die billigste
  Live-Probe in der Policy; (4) volle Suite, `check-contracts`, `rename_to_english.py check`,
  `generate_locations.py --check`, `git diff --check main...HEAD`.
- Keine Live-Anfragen, kein `docker compose`, kein Lesen von `.env`, `panda.examples/`, `.local/tmp/`,
  `.local/export/` oder HAR außerhalb von `har-redacted/`.

## Befund

Werkzeuge (nur Strukturen, Namen, Längen, keine Werte): `scratch/paul-c2-fingerprint/apply.py` (D540-Fingerabdruck auf
alle redigierten PAUL-Seiten), kleine Auswertungen außerhalb des Repos für Cookie-Namen, `headersSize` und Zeiten je
HAR-Eintrag. Material: redigierte HARs `paul_fresh_login_2026-11-10` (HTTP/2), `paul_cal_export`,
`pruefungsanmeldungen`, Seiten unter `samples/live-2026-11-08/paul/`.

### Welche Seite

Fingerabdrücke der bekannten Seiten gegen die Live-Seite (nur abweichende Felder):

| Seite | `templates` | `body` | bekannte IDs zusätzlich | `programs` | `markers` | `scripts` |
|---|---|---|---|---|---|---|
| Live-C2 | `foot`, `head`, `other` | `other` | – | `ACTION`, `CHANGELANGUAGE`, `CREATEACCOUNT`, `EXTERNALPAGES`, `LOSTPASS` | `denied_text`, `session_anonymous` | 9 |
| anonyme Startseite `EXTERNALPAGES` (#15, `Universität Paderborn.html`) | `external_pages`, `foot`, `head` | `external_pages` | `external-page-container`, `important-notes` | dieselben fünf | `location_script`, `maintenance_text` | 10 |
| Dispatch angemeldet (#54) / anonym (#7) | `redirect_startpage_dispatch` | `redirect` | `logo`, `sessionId`, `wrapper` (statt Rahmen-IDs) | `MLSSTART` / `EXTERNALPAGES` | `location_script` | 3 |
| angemeldete Seiten (MLSSTART #59, `week`, `month`, `scheduler_export` …) | Inhalt + `foot`, `head` | Inhalt | – | mit `LOGOUT`, ohne `LOSTPASS`/`CREATEACCOUNT` | – | 9–11 |

- Die Live-Seite ist der **anonyme PAUL-Rahmen** (`head.htm`/`foot.htm` des nicht angemeldeten Layouts: Anmeldekasten
  `cn_loginForm`, `logIn_btn`, `forgotPassword_btn`, Links `LOSTPASS`, `CREATEACCOUNT`, kein `LOGOUT`) um eine
  **Inhaltsvorlage, die in keinem Mitschnitt vorkommt** (`other`, Body-Klasse `other`, keine Startseiten-Inhalte
  `external-page-container`/`important-notes`, keine Skript-Weiterleitung).
- `session_anonymous`: Die Seite enthält die anonyme Sitzungsnummer `000000000000001` (in den Rahmenlinks); weder
  `session_first` noch `session_third`: Unsere Sitzungsnummer aus C1 steht nirgends auf der Seite.
- `denied_text`: Muster `verweigert|denied|keine Berechtigung|nicht berechtigt` (Groß/klein egal) auf dem sichtbaren
  Text (`get_text`; BeautifulSoup 4.15 lässt Skriptinhalte aus, geprüft). Keine der redigierten PAUL-Seiten trägt
  diesen Merker, auch der anonyme Rahmen (#15) nicht: Der Treffer stammt also aus dem unbekannten Inhaltsteil.
  Welches der vier Teilmuster traf, sagt der Merker nicht.
- `session_anonymous` ist auf den redigierten Seiten nicht prüfbar (die Schwärzung ersetzt jede `-N`-Zahl ab 12 Ziffern).

Deutung [V, nicht belegt]: PAUL hat die Anfrage `STARTPAGE_DISPATCH` mit unserer Sitzungsnummer nicht als angemeldet
angenommen, sie anonym (Sitzung `000000000000001`) behandelt und statt der Dispatch-Seite eine Fehlerseite
„Zugriff verweigert“ im anonymen Rahmen geliefert. Das ist die Antwort von CampusNet auf eine Sitzungsnummer, die zum
Zeitpunkt von C2 nicht (oder nicht mit diesem `cnsc`) gilt. Den genauen Vorlagennamen und Text zeigt das Material
nicht.

### Cookies: Browser gegen Sync

Browser (`paul_fresh_login_2026-11-10`, Cookie-Namen je Request/Antwort; Werte und `Set-Cookie`-Zeilen sind ganz
geschwärzt, die HAR-Liste `cookies` trägt keine Attribute):

| # | Schritt | Request-Cookies | `Set-Cookie` (Anzahl, Namen) |
|---|---|---|---|
| 41 | A1 | – | – |
| 42 | A2 | – | 1: `Antiforgery.Datenlotsen.IdentityServer_…` |
| 51 | A3 | Antiforgery | 2: `idsrv.session`, `idsrv` |
| 52 | A4 | Antiforgery, `idsrv.session`, `idsrv` | 1: `idsrv` |
| 53 | C1 | **keine** | **1: `cnsc`** |
| 54 | C2 | **nur `cnsc`** | – |
| 59 | MLSSTART | nur `cnsc` | – |

`paul_cal_export` (#1 C1, #3 C2) zeigt dasselbe: genau eine `Set-Cookie`-Zeile `cnsc` bei C1, bei C2 nur `cnsc`.

- **Domain:** Der Browser sendet an `paul.uni-paderborn.de` außer `cnsc` kein Cookie, also auch keins von `paul-dsf`
  mit `Domain=.uni-paderborn.de`. Ein Cookie, das der Browser über die Elterndomain hielte und wir verwürfen, gibt es
  in der Kette nicht.
- **Pseudonymisierter Mitschnitt** (Root, 2026-11-11: `.local/agents/har-redacted/paul_fresh_login_2026-11-10_pseudo.har`,
  gleicher Wert → gleiches Token, Semantik `scratch/REDACTION.md`; nur Tokens und Attributnamen gelesen):
  - C1 (#53): genau `Set-Cookie: cnsc=<S48, hex, 32–63 Zeichen>; HttpOnly; secure` — **ohne `Path`, ohne `Domain`**,
    also Host-Cookie mit Standardpfad `/scripts` (RFC 6265 §5.1.4). C2 (#54), MLSSTART (#59) und alle späteren
    PAUL-Requests senden genau `cnsc=<S48>`: **das von C1 gesetzte Cookie**, kein früheres, kein anderes.
  - `paul-dsf`: Antiforgery (`path=/IdentityServer; secure; samesite=strict; httponly`), `idsrv.session`
    (`path=/IdentityServer; secure; samesite=none`), `idsrv` (A3 und A4, `path=/; expires; max-age; secure;
    samesite=lax; httponly`) — alle **ohne `Domain`**, also nur an `paul-dsf`. Kein Cookie aus A3, A4 oder C1 geht
    im Browser an C2 außer `cnsc`; der Sync sendet dieselbe Menge.
  - `ARGUMENTS` der C1-Weiterleitung: `-N<S49>,-N000434,-N<S50>`; C2-URL im Browser identisch. `#sessionId` der
    Dispatch-Seite #54 = **S49, das erste Element** (wie `paul_login.py` prüft); die Skript-Weiterleitung nach
    MLSSTART trägt `-N<S49>,-N000434,`. MLSSTART (#59) hat kein `#sessionId`; alle Links tragen S49 als erstes
    Element, S50 erscheint dort nur als späteres Element der `SCHEDULER`-Links.
  - Die anonymen Seiten #7 (`#sessionId` = S1) und #15 tragen S1, dasselbe Token wie das erste Element in A1
    (`LOGINCHECK`-Rücksprung mit der festen Nummer `000000000000001`): S1 ist die anonyme Sitzung, auf die auch der
    Merker `session_anonymous` der Live-Seite prüft.
  - Damit gleicht die Kette des Browsers in allen bisher verdeckten Beziehungen unserer Erwartung; die Live-Antwort
    enthält weder unser erstes noch unser drittes Element (Merker `session_first`/`session_third` fehlen): PAUL hat
    die Sitzung verworfen.
  - Die Länge des `cnsc`-Werts (32–63 hex) widerlegt die Angabe „20 Zeichen“ aus paul-session. Die Attribute
    `; HttpOnly; secure` ändern für einen Host-Cookie am selben Host nichts an der Menge, die an C2 geht.
- **Unser Cookie-Speicher** (`packages/core/src/upb_sync_core/net/client.py:211-233`): je exaktem Host, Name→Wert,
  Attribute nur für `Max-Age=0|-1`. Abweichungen von RFC 6265 §5.2–5.4: `Expires` in der Vergangenheit löscht nicht;
  andere negative `Max-Age` löschen nicht; `Path` wird ignoriert (gleiche Namen mit verschiedenen Pfaden fallen
  zusammen, eine Löschzeile mit anderem Pfad löscht unseren Wert); `Domain` wird ignoriert (Cookies für die
  Elterndomain gingen nicht an Nachbarhosts); Leerraum um Name und Wert wird nur außen am Paar entfernt. Keine dieser
  Abweichungen greift bei der beobachteten C1-Antwort (eine Zeile, ein Host-Cookie, kein Löschen) [Beobachtung].
  `headers.get_list("set-cookie")` trennt nicht an Kommas (httpx 0.28.1), `Expires` mit Komma bleibt heil.
- **Probe im Mock** (temporärer Test, nicht eingecheckt; `log_in` mit `c1_observed`): Request-Cookies je Schritt
  A1–A4 keine, C1 keine, C2 `cnsc` mit dem Wert aus C1, MLSSTART ebenso — wie der Browser.

### Weitere Kandidaten

- **Sitzungselement aus C1:** Die C2-URL ist das `refresh`-Ziel unverändert (paul-c2-fingerprint, byteweise wie der
  Browser); das erste Element wird nur für die Prüfung und die Policy gelesen, nicht für die URL. Die Wahl erstes
  gegen drittes Element kann die Antwort von PAUL nicht ändern.
- **C1-URL:** Ziel aus der A4-`Location` wie im Browser (#52 → #53); `httpx` kodiert die Leerzeichen in `scope` als
  `%20`, wie es ein Browser auf der Leitung tut. C1 hat im Live-Lauf eine gültige Sitzung geliefert (`c1_session`
  bestanden).
- **Verbindung:** Lokal geprüft (`httpx.HTTPTransport`, HTTP/1.1-Server mit Keep-Alive): Nach dem vollständigen Lesen
  von C1 geht C2 über dieselbe TCP-Verbindung; unser `_text(c1)` liest C1 ganz, bevor C2 gesendet wird. Ob IIS die
  Verbindung nach C1 schließt (dann neue Verbindung, bei Lastverteilung je Verbindung eventuell anderer Knoten;
  die Antworten tragen einen zweiten `server`-Header mit kurzem Knotenwert), ist offline nicht prüfbar.
- **HTTP/2:** Der Browser nutzt HTTP/2 auf einer Verbindung für alle PAUL-Requests; `h2` fehlt im `uv.lock`.
- **Zeitabstand:** Browser: C1 dauerte 1378 ms bzw. 661 ms, C2 begann 51 ms bzw. 194 ms nach dem Ende von C1
  (`paul_fresh_login_2026-11-10` #53/#54, `paul_cal_export` #1/#3). Der Sync sendet C2 ohne Pause, sobald die
  72 Byte von C1 gelesen und geprüft sind (Millisekunden). Offline nicht prüfbar.
- **Übrige Header:** `Sec-Fetch-*`, `Upgrade-Insecure-Requests`, `Accept-Encoding`, `Priority`, `TE`, `Sec-GPC` sendet
  der Sync nicht (D520 bewusst weggelassen).

Ursache: offline nicht belegbar [V]. Kein nachweisbarer Fehler im Sync; die Cookie-Weitergabe ist für die beobachtete
C1-Antwort gleichwertig zum Browser.

Hypothesen nach Rang (Einschätzung, nicht belegt):

1. **Zeitabstand C1→C2:** PAUL hat die bei C1 angelegte Sitzung noch nicht gültig, wenn C2 Millisekunden später kommt
   (der Browser lässt 51–194 ms Abstand). Passt zu „anonym + verweigert“ und zu vier gleichen Fehlläufen.
2. **Andere C1-Antwort als beim Browser:** PAUL schickt dem Sync bei C1 andere oder zusätzliche `Set-Cookie`-Zeilen
   (z. B. eine Löschzeile mit `Expires` in der Vergangenheit oder anderem `Path`), die unser Speicher anders als ein
   Browser behandelt; im Live-Log nicht sichtbar, weil es keine Cookie-Diagnose gibt. Beim Browser kam genau eine
   Zeile ohne `Path`/`Domain`; für diese ist unser Speicher gleichwertig.
3. **Knoten/Protokoll:** C2 landet auf einem anderen PAUL-Knoten (neue Verbindung nach C1) oder PAUL verhält sich
   unter HTTP/1.1 anders als unter HTTP/2.
4. **Fehlende Navigations-Header** (`Sec-Fetch-*`, `Upgrade-Insecure-Requests`): für CampusNet unwahrscheinlich.

## Fix

Kein Produktcode geändert: Für keine Hypothese gibt es einen offline belegten Fehler. Keine Entscheidungszeile, weil
keine Regel geändert wurde.

Billigste nächste Live-Probe (ein Lauf des Operators, kein neuer Request, keine Policy-Änderung), als Folgepaket:

- (A) **Pause vor C2** (z. B. 1 s, fest) und im selben Lauf eine **wertfreie Cookie- und Verbindungsdiagnose** an
  der `paul_page`-Zeile bzw. einer eigenen Zeile: bei C1 Anzahl der `Set-Cookie`-Zeilen, Namen aus fester Liste
  (`cnsc`, sonst `other`), Attributnamen aus fester Liste (`path`, `domain`, `expires`, `max-age`, `secure`,
  `httponly`, `samesite`, sonst `other`), ob `cnsc` gespeichert wurde; bei C2 die gesendeten Cookie-Namen; ob C2
  dieselbe Verbindung wie C1 nutzte; gemessener Abstand C1→C2 als Größenklasse. Nie Werte. Empfohlen: deckt
  Hypothesen 1–3 in einem Lauf ab; gelingt der Lauf, war es mit großer Wahrscheinlichkeit der Abstand, scheitert er,
  zeigt die Diagnose, ob Cookies oder Verbindung abweichen.
- (B) nur die Pause (kleinster Eingriff, sagt bei Misserfolg nichts über Cookies).
- (C) nur die Diagnose (ändert kein Verhalten, braucht sicher einen weiteren Lauf).
- (D) HTTP/2 über `h2` (neue Abhängigkeit, eigene Entscheidung), erst wenn (A) Hypothesen 1 und 2 ausschließt.
- Ohne Code, optional: Der Operator öffnet nach einer normalen Browser-Anmeldung die C2-URL in einem privaten Fenster
  (ohne `cnsc`). Zeigt PAUL dort dieselbe anonyme Verweigerungsseite, ist die Seitendeutung bestätigt (Sitzung ohne
  passendes `cnsc`); ein zulässiger GET (§2.4 C2), ändert nichts.

## Rot/Grün

Entfällt (kein Produktcode). Probe im Mock: siehe Befund, Cookies.

## Abschluss

- Auftrag: siehe oben (Nutzerlauf 2026-11-11T21:04Z, Beobachtung des Root).
- Basis: `10e8b2e` (`pkg/paul-c2-denied/start`).
- Entscheidungen: keine neuen.
- Abnahme (nur Doku geändert): volle Suite mit `.venv` des Worktrees im `PATH` in vier Teilen im Vordergrund
  (`packages/core/tests` 3245, `tests` + `calendar-sync` + `encode-videos` + `util` 1330, `services/sync/tests/sources`
  689, übrige `services/sync/tests` 734): 5998 passed, 0 failed (2 Warnungen wie in paul-c2-fingerprint). Ohne Befund:
  `rename_to_english.py check` und `check-contracts` (je 0 Befunde), `generate_locations.py --check`,
  `git diff --check main...HEAD`. Docker-Abnahme entfällt (Compose und Images unverändert).
- Review-Runden: ausstehend.
- Nutzerentscheidungen: keine neuen.
