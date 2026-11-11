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
- Root, zweite Runde (nach dem Diagnosebericht auf `f98fc20`): die empfohlene Live-Probe umsetzen, Test zuerst, kein
  neuer Request-Typ, keine Policy-Änderung: (1) Pause vor C2, nur im Code einstellbar, Tests ohne echtes Warten;
  (2) wertfreie Diagnosezeilen zu C1/C2 (Anzahl `Set-Cookie`, Namen aus fester Liste, Attributnamen, `cnsc`
  gespeichert/gelöscht, bei C2 gesendete Cookie-Namen, Verbindungswiederverwendung, Abstand C1→C2 als Klasse,
  HTTP-Version), Feldnamen im Log-Prüfer; (3) Entscheidungszeile ab D550, Spec, Plan; (4) Lecktests mit erfundenen Werten
  in jeder Position, volle Suite und Prüfungen.
- Planänderung zu (1) (Nutzer, 2026-11-11, über den Root): „random delay hört sich nicht robust an“. Statt fester Pause:
  C2 sofort wie bisher; nur wenn die Antwort als anonyme/verweigernde Seite erkannt wird (Merker `session_anonymous`
  ohne eigene Sitzung, über die Fingerabdruck-Logik), C2 mit derselben URL und denselben Cookies begrenzt mit steigenden
  Wartezeiten wiederholen, Abbruch an der ersten Dispatch-Seite; je Versuch wertfrei loggen. Policy §2.4 prüfen; falls
  nötig, enge Änderung als provisorisch.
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

Runde 1 (Diagnose, `011e020`, `f98fc20`): kein Produktcode. Runde 2 (Probe nach dem Auftrag des Root), D550, provisorisch:

- **C2 begrenzt erneut** (`services/sync/src/upb_sync/sources/paul_login.py`): C2 geht wie bisher sofort. `_outcome`
  ordnet jede C2-Antwort ein: `dispatch` (genau ein `#sessionId` gleich der eigenen Sitzung), `anonymous` (D540-Merker
  `session_anonymous` ohne `session_first`: der beobachtete anonyme Rahmen, ebenso die anonyme Dispatch-Seite #7),
  sonst `other`. Nur bei `anonymous` geht dieselbe C2-URL (Ziel aus C1, Herkunft C1, also dieselbe Prüfung wie beim
  ersten C2) mit denselben Cookies erneut, nach `C2_WAITS = (0.25, 1.0, 2.0)` Sekunden, höchstens dreimal; danach die
  bisherigen Prüfungen und Fehlernamen an der letzten Antwort. Kein anderer Request dazwischen, keine Anmeldedaten.
  Wahl der Wartezeiten: 0,25 s deckt den beobachteten Browserabstand (51–194 ms) mit Rand, 1 s die Dauer von C1
  (0,7–1,4 s, also die Arbeitszeit von PAUL), 2 s einen langsameren Server; zusammen höchstens 3,25 s und vier C2.
  `SLEEP` und `CLOCK` sind Modulattribute, die Tests ersetzen sie (Fixture `paul_mock`, kein echtes Warten).
- **Policy:** unverändert. §2.4 C2 ist ein lesender GET ohne Anzahl- oder Herkunftsgrenze (`rules.py` `_paul("C2", …)`
  mit nur `PaulSession`); jede Wiederholung durchläuft die volle Prüfung nach §1. Die Grenze von drei Wiederholungen
  steht im Code, in Spec §3 und in D550.
- **Diagnose:** `packages/core/src/upb_sync_core/output/paul_chain.py` (neu): `set_cookie_facts`, `http_class`,
  `gap_class`, `chain`, `valid`, `ReplyFacts`. `PolicyClient.send` hängt an jede `Reply` `facts`: Namensklassen,
  Attributnamen und Löschung je `Set-Cookie`-Zeile, Namensklassen im Speicher danach und der gesendeten Cookies,
  HTTP-Versionsklasse und das Verbindungsobjekt von httpcore (`network_stream`, nur Identitätsvergleich; im Test mit
  Keep-Alive-Server belegt). `paul_login` schreibt je Anmeldung mit C2-Antwort eine Zeile `step=paul_chain` (Feld
  `chain`, C1 und erstes C2) und je Versuch `step=paul_c2_attempt` (`count`, `metric=wait_ms`, `value`, `comparison`).
  Immer Stufe `info`: eine billige, wertfreie Zeile je Lauf; erst der Vergleich mit einem erfolgreichen Lauf zeigt eine
  Abweichung. Das Feld `chain` prüft `paul_chain.valid` im Log-Prüfer (`log.py`); Kompaktzeile als JSON wie `page`.
- Tests: `packages/core/tests/output/test_paul_chain.py` (beobachtete Zeilen, Löschung, Namen und Attribute aus der
  Liste, Klassen, Grenzen, Lecktest, Prüfer lehnt jede andere Form ab); `test_client.py` (Fakten ohne Werte;
  Wiederverwendung der Verbindung mit HTTP/1.1-Keep-Alive-Server); `test_paul_login.py` (kein Warten bei Dispatch,
  1–3 Wiederholungen mit Reihenfolge und gleicher URL, Grenze, keine Wiederholung bei anderen Seiten und bei Seiten mit
  eigener Sitzung, anonyme Dispatch-Seite, `paul_chain` einmal, Lecktest über Logdatei und stderr mit erfundenen
  Cookie-Werten, -Namen, Pfaden, Domains, Sitzungsnummern und Query). Fixture `tests/fixtures/paul/denied.html`
  (synthetisch nach dem Live-Fingerabdruck, gleiche `templates`, `body`, `ids`, `programs`, `markers`).
- Doku: `docs/spec.md` §3 PAUL und §7 (Diagnose, Feld `chain`), `docs/decisions.md` D550,
  `scripts/dev/english_contracts.toml` (`chain`), `scripts/dev/english_words.toml`,
  `packages/core/src/upb_sync_core/output/locations.py` (generiert).

Auswertung des nächsten Live-Laufs:

- Zeilen `paul_c2_attempt` mit `anonymous` und danach `dispatch` → Zeitabstand bestätigt; der Wert von `value` beim
  Erfolg zeigt die nötige Wartezeit.
- Alle vier `anonymous` → Zeitabstand ausgeschlossen; dann entscheidet `chain`: `cnsc_stored=false` oder
  `cnsc_deletion=true` oder `c2_cookies` ohne `cnsc` → Cookie-Behandlung; sonst `connection_reused`/`c1_http` →
  Verbindung oder Protokoll (nächster Schritt `h2`, eigene Entscheidung).
- Optional ohne Code (Nutzer): nach einer normalen Browser-Anmeldung die C2-URL in einem privaten Fenster (ohne
  `cnsc`) öffnen; zeigt PAUL dieselbe anonyme Verweigerungsseite, ist die Seitendeutung bestätigt. Ein zulässiger GET
  (§2.4 C2), ändert nichts.

## Rot/Grün

- `packages/core/tests/output/test_paul_chain.py`: rot (Modul fehlt, Sammelfehler), danach 82 passed.
- `test_client.py::test_reply_facts_name_cookies_without_values_paul_c2_denied`,
  `::test_reply_facts_see_a_reused_connection_paul_c2_denied`: rot (`Reply` ohne `facts`), danach grün.
- `test_paul_login.py` `*_paul_c2_denied` (10): rot (Fixture ersetzt `paul_login.SLEEP`, das fehlte), danach grün.
- Mutationsproben (je zurückgesetzt): Grenze um eins erhöht → rot (`test_c2_attempts_are_bounded`); `session_first`
  nicht beachtet → zuerst grün, daher der Lecktest um die Prüfung „eigene Sitzung auf der Seite → keine Wiederholung“
  ergänzt, dann rot; rohe statt klassifizierter Cookie-Namen beim Senden → rot (Client- und Login-Tests).
- Übrige Tests von `test_paul_login.py`, `test_paul_source.py`, `test_end_to_end_d.py`, `packages/core/tests/net`,
  `packages/core/tests/output`: 1716 passed.

## Abschluss

- Auftrag: siehe oben (Nutzerlauf 2026-11-11T21:04Z, Beobachtung des Root).
- Basis: `10e8b2e` (`pkg/paul-c2-denied/start`).
- Entscheidungen: Runde 1 keine; Runde 2 D550, provisorisch als Annahme des Root, nachträglich zu bestätigen.
- Abnahme (nur Doku geändert): volle Suite mit `.venv` des Worktrees im `PATH` in vier Teilen im Vordergrund
  (`packages/core/tests` 3245, `tests` + `calendar-sync` + `encode-videos` + `util` 1330, `services/sync/tests/sources`
  689, übrige `services/sync/tests` 734): 5998 passed, 0 failed (2 Warnungen wie in paul-c2-fingerprint). Ohne Befund:
  `rename_to_english.py check` und `check-contracts` (je 0 Befunde), `generate_locations.py --check`,
  `git diff --check main...HEAD`. Docker-Abnahme entfällt (Compose und Images unverändert).
- Review-Runden: ausstehend.
- Nutzerentscheidungen: 2026-11-11 (über den Root) keine feste Pause vor C2 („random delay hört sich nicht robust an“);
  stattdessen begrenzte Wiederholung nur bei erkannter Ablehnung (D550).
