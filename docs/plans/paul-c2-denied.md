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
- Root, dritte Runde (Live-Probe des Operators 2026-11-11T22:03Z auf `8025890`): `paul_chain` = HTTP/1.1 bei C1 und
  C2, eine `Set-Cookie`-Zeile `cnsc` (`httponly`, `secure`, keine Löschung), `cnsc` gespeichert und als einziges Cookie
  bei C2 gesendet, Verbindung wiederverwendet, Abstand unter 10 ms; vier `paul_c2_attempt` nach 0/250/1000/2000 ms alle
  `anonymous`; dann `c2_session_id_missing`. Nutzer (Chat, 2026-11-11, Auswahl „Beides testen (Recommended)“): HTTP/2 nur
  für die PAUL-Hosts und die übrigen Navigations-Header, mit wertfreier Diagnose, dann Live-Probe; die C2-Wiederholungen
  entfallen. Auftrag: (1) Wiederholung entfernen, `paul_chain` behalten; (2) `httpx[http2]` (PyPI nur für `uv lock`/`uv
  sync`), HTTP/2 nur an PAUL-Hosts, Policy-Vertrag und Tests für HTTP/2 prüfen, Docker-Image über `uv.lock`; (3) übrige
  Navigations-Header nur an PAUL-Hosts, Werte je Schritt wie beobachtet, `Accept-Encoding` nur entpackbare Verfahren,
  §1.8 eng erweitern; (4) Entscheidungen, Spec, Policy, Plan; (5) Suite und Prüfungen inklusive `uv lock --check`.
- Root, vierte Runde (2026-11-15): nach der Live-Probe auf `52d8173` die Kette vor C1 vergleichen (Befund Runde 4);
  dann Nutzerentscheidung „Erst (1), dann (2) (Recommended)“: (1) A3 an das geprüfte Formularziel mit Query `ReturnUrl`
  wie der Browser, enge Policy-Änderung (Query-`ReturnUrl` nur bei A3, gleich Body und A2, Ausnahme von §1.4),
  `RememberLogin=false` bleibt; Diagnose, ob `idsrv` aus A3 `Expires`/`Max-Age` trägt; Suite und Prüfungen.
- Root, fünfte Runde (2026-11-15, nach der Live-Probe auf `ab4ffa7`): `RememberLogin` ruht (Nutzer: „remember login
  sollte eigentlich nicht gebraucht werden“); die Seite der anonymen C2-Antwort bereinigt als lokale Diagnosedatei
  schreiben (`logs/paul/c2-anonymous-<run id>.html`, 0600, höchstens eine je Lauf, die 5 neuesten), nie mit eigener
  Sitzung; eine Info-Zeile ohne Inhalt; Tests zu Bereinigung, keiner Datei bei Erfolg und anderen Fehlern, Rotation und
  Rechten; Nutzerfrage zum Abmelden bei Abbruch im Plan festhalten, nicht umsetzen.
- Root, sechste Runde (2026-11-15): Ursache live gefunden (siehe „Ursache“); Cookies nach RFC 6265 §5.2 lesen, Test zuerst;
  die spekulativen Änderungen der Runden 2–5 zurücknehmen; D550–D555 zurückziehen, neue Entscheidung; Plan als
  Untersuchungsprotokoll behalten.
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

## Live-Proben

- 2026-11-11T22:03Z auf `8025890` (Runde 2, Wiederholung und Diagnose): siehe Auftrag, dritte Runde. Damit gilt:
  Zeitabstand ausgeschlossen (Hypothese 1); Cookies wie im Browser (Hypothese 2 für diese Antwort ausgeschlossen: eine
  Zeile ohne Löschung, gespeichert, gesendet); C2 lief über dieselbe HTTP/1.1-Verbindung wie C1 (kein Knotenwechsel
  durch neue Verbindung). Offen bleiben HTTP/2 und die nicht gesendeten Navigations-Header (Hypothesen 3 und 4).

- 2026-11-15T09:48Z auf `52d8173` (Runde 3, HTTP/2 und Navigations-Header): `chain` mit `http/2` bei C1 und C2,
  `cnsc` gesetzt (`httponly`, `secure`) und als einziges Cookie bei C2 gesendet, Verbindung wiederverwendet, Abstand unter
  10 ms; C2 wieder die anonyme Verweigerungsseite (gleicher Fingerabdruck). HTTP/2 und die Navigations-Header sind damit
  ausgeschlossen.

- 2026-11-15T11:19Z auf `ab4ffa7` (Runde 4, A3 an das Formularziel): C2 wieder die anonyme Verweigerungsseite,
  `chain.a3_idsrv=session`, übrige `chain`-Felder wie zuvor. Das Formularziel ist damit ausgeschlossen.

## Befund Runde 4: Kette vor C1 (entschieden: D553)

Auftrag (Root, 2026-11-15): die Kette vor C1 im pseudonymisierten Mitschnitt mit unserer vergleichen (Weg zu A1,
A1-Parameter und Tokens, A4-`Location`, C1), ebenso `paul_cal_export`; eine nötige Policy-Änderung beschreiben und auf
die Entscheidung warten.

- **Weg zu A1:** Der Browser lädt `/` (#0, statisches `index.htm`, Version 15.00.004, `Last-Modified` 2025-11-13, kein
  `Set-Cookie`), folgt dessen Meta-Refresh auf `STARTPAGE_DISPATCH&ARGUMENTS=-N<S1>` (#7) und der Skript-Weiterleitung
  auf `EXTERNALPAGES` (#15); keine dieser Antworten setzt ein Cookie. `index.htm` ist UTF-16 und deshalb ungeschwärzt:
  Meta-Refresh und deutscher Sprachlink tragen `000000000000001`, der englische `000000000000002`; S1 ist also die
  bekannte anonyme Nummer, unsere Konstante stimmt.
- **A1 (#41):** genau `client_id=ClassicWeb`, `scope=openid DSF email`, `response_mode=query`, `response_type=code`,
  `redirect_uri=…LOGINCHECK&ARGUMENTS=-N<S1>,ids_mode&ids_mode=Y`; kein `state`, `nonce`, `code_challenge`, `prompt`.
  Gleich unserem `LOGIN_START`. Tokens von #0/#7/#15 (S2–S39 nur auf #15) kommen später nirgends vor, außer S1 und S248
  (`APPNAME`-Wert, von der Schwärzung erfasst).
- **A2–A4, C1:** `ReturnUrl` und `redirect_uri` tragen nur S1/S248; A4 (#52) leitet auf
  `LOGINCHECK&ARGUMENTS=-N<S1>,ids_mode&ids_mode=Y&code=<S45>&scope=openid DSF email&session_state=<S46>`, C1 (#53)
  fordert genau diese URL an (gleiche Namen, S45, S46), ohne Cookie. httpx kodiert die Ziel-URL wie ein Browser
  (lokal geprüft: `+`, `/`, `=`, `%2B` bleiben, Leerzeichen → `%20`).
- **Einziger Unterschied im Request-Inhalt: A3 `RememberLogin`.** Im A2-Formular (#42, ebenso Fixture `login.html` aus
  der Kopie vom 2026-11-08) ist die Checkbox „Stay logged in“ vorausgewählt (`checked="checked"`, `value="true"`), dazu
  das Hidden-Feld `RememberLogin=false`. Der Browser sendet daher `RememberLogin` zweimal (#51: Checkbox, dann
  Hidden-Feld; Werte geschwärzt), ASP.NET bindet den ersten Wert: angemeldet bleiben. Beleg: `idsrv` aus #51 kommt mit
  `expires` und `max-age=2628288` (rund 30 Tage), also dauerhaft. Der Sync sendet einmal `RememberLogin=false`
  (Policy §2.3 A3, Spec §3 „ohne angemeldet bleiben“). Auch `paul_cal_export` (alte Schwärzung, nur Struktur) passt
  dazu: A1 (#0) trug schon `idsrv`, `idsrv.session`, `idsrv.tenant` aus einer dauerhaften Anmeldung, A1 leitete ohne
  Formular direkt auf C1, C2 gelang. Beide erfolgreichen Browserläufe hatten also eine dauerhafte IdP-Anmeldung.
- Übrige, bewusst nicht gesendete Unterschiede: `Referer` an `paul-dsf` (volle A2-URL), `Origin` bei A3 und C5,
  `Sec-GPC`, `Priority`, `TE`.
- Wie `RememberLogin` die Annahme der PAUL-Sitzung beeinflussen sollte, ist offline nicht zu sehen [V]: C1 trägt keine
  IdP-Cookies; denkbar ist ein serverseitiger Abgleich von CampusNet mit der IdP-Sitzung (`session_state`).
- Schwärzungslücke (an den Root gemeldet, ohne Inhalte): UTF-16-Bodies umgehen `har_redact.py`; im Mitschnitt #0
  (nur öffentliche Konstanten) und #127 (ICS, `text/calendar`, nicht gelesen).

- **Zweiter A3-Unterschied (unabhängige Codex-Analyse desselben Mitschnitts, über den Root, 2026-11-15; hier
  nachgeprüft):** Das A2-Formular hat `action=""` und `method="post"`; der Browser postet A3 (#51) an genau die A2-URL
  (#42) samt Query `ReturnUrl` (URL von #51 gleich der von #42; Firefox nennt als Query-Parameter nur `ReturnUrl`, die
  Anzeige in `url` ist einmal dekodiert). Die versteckte `ReturnUrl` des Formulars trägt dieselben Tokens (S248, S1) wie
  die Query. A3 sendet `Origin: https://paul-dsf.uni-paderborn.de` und als `Referer` die volle A2-URL. Unser `_form`
  löst das Ziel auf und prüft es, `log_in` postete aber an den nackten Pfad `/IdentityServer/Account/Login`; die
  Policy lehnte Namen in Query und Body ab (§1.4).
- Nutzerentscheidung (Chat, 2026-11-15, über den Root, Auswahl „Erst (1), dann (2) (Recommended)“): zuerst nur (1) A3 an
  das Formularziel mit Query `ReturnUrl`, `RememberLogin=false` bleibt; dann Live-Probe; (2) `RememberLogin=true` nur
  nach eigener Bestätigung (D553).

Ursprünglicher Vorschlag (2), zurückgestellt: A3 sendet `RememberLogin=true` genau einmal (ASP.NET
bindet denselben Wert wie bei Checkbox plus Hidden-Feld; zweimal senden bräuchte eine Ausnahme von §1.4). Änderungen:
`docs/request-policy.md` §2.3 A3 (`RememberLogin=true`), `rules.py` A3 `Fixed("true")`, `paul_login.py`, Spec §3. Wirkung:
IdentityServer setzt `idsrv` dauerhaft (rund 30 Tage); der Sync hält Cookies nur im Speicher und verwirft sie am
Laufende, serverseitig bleibt je Lauf eine dauerhafte IdP-Anmeldung bestehen (wie beim Browser mit der
Voreinstellung; `LOGOUT` ist verboten). Diagnose dazu wertfrei: ob `idsrv` aus A3 `expires`/`max-age` trägt.

## Fix

Runde 1 (Diagnose, `011e020`, `f98fc20`): kein Produktcode.

Runde 2 (`8025890`, `c38eafc`; D550): begrenzte Wiederholung von C2 nur bei erkannter anonymer Antwort (höchstens
dreimal nach 0,25 s, 1 s, 2 s; eingespeister Schläfer) und die Diagnosezeile `paul_chain`. Die Wiederholung hat die
Live-Probe widerlegt und Runde 3 wieder entfernt.

Runde 3 (D550 bis D552):

- **Wiederholung entfernt** (`services/sync/src/upb_sync/sources/paul_login.py`): C2 geht einmal, die Prüfungen wie auf
  `main`; geblieben sind `CLOCK` (Abstand C1→C2) und `_log_chain` (eine Zeile `step=paul_chain` je Anmeldung mit
  C2-Antwort, Stufe `info`; Feld `chain`, Prüfer `paul_chain.valid`).
- **HTTP/2 nur für PAUL** (`packages/core/src/upb_sync_core/net/transport.py`): eigener
  `httpx.HTTPTransport(retries=0, trust_env=False, http2=True)` für `paul.uni-paderborn.de` und `paul-dsf`; die Wahl
  trifft `Transport.send` nach dem Host des schon geprüften `CheckedRequest`, alle anderen Hosts nehmen den bisherigen
  HTTP/1.1-Transport. httpcore verhandelt per ALPN und fällt auf HTTP/1.1 zurück. Abhängigkeit
  `packages/core/pyproject.toml`: `h2==4.4.1`, `httpx[http2]==0.28.1`; `uv.lock` mit `h2` 4.4.1, `hpack` 4.2.0,
  `hyperframe` 6.1.0. Die Images installieren aus `uv.lock` (`uv sync --frozen`), keine Dockerfile-Änderung.
- **Policy-Vertrag unter HTTP/2:** geprüft wird das `httpx.Request` vor dem Senden, unabhängig vom Protokoll; Namen ohne
  Rücksicht auf die Schreibweise (`{k.lower() …}` in `_check_header`). Der Client führt seine Standard-Header jetzt
  ohne Rücksicht auf die Schreibweise mit denen des Aufrufers zusammen (vorher ergab ein klein geschriebener
  Aufrufer-Header ein Duplikat, das die Policy ablehnte; gefunden durch den neuen Policy-Fall mit kleinen Namen).
- **Navigations-Header** (`client.py` `PAUL_HEADERS`, `_navigation`): wie im Mitschnitt je Schritt
  (#41 A1, #42 A2, #51 A3, #52 A4, #53 C1, #54 C2, #59 MLSSTART, #102 C4, #111 C5, #127 C7): `Sec-Fetch-Dest:
  document`, `Sec-Fetch-Mode: navigate`, `Upgrade-Insecure-Requests: 1` immer; `Sec-Fetch-Site: same-site` bei A1 (ohne
  Herkunft, GET an `paul-dsf`), A2 (Herkunft A1) und C1 (Herkunft A4), sonst `same-origin`; `Sec-Fetch-User: ?1` außer
  bei Herkunft `refresh` oder `js` (C2, MLSSTART). `Accept-Encoding: gzip, deflate` statt `gzip, deflate, br, zstd`:
  httpx 0.28.1 entpackt `br` nur mit `brotli`/`brotlicffi`, `zstd` nur mit `zstandard`; keins ist installiert
  (`compression.zstd` von Python 3.14 nutzt httpx 0.28.1 nicht). Weggelassen: `Sec-GPC`, `Priority`, `TE`, `Origin`
  (C3 kommt im Mitschnitt nicht vor; als Navigation des Nutzers wie C4 behandelt [Annahme]).
- **Policy** (`policy.py`, `docs/request-policy.md` §1.8): die fünf Header nur an PAUL-Hosts, je höchstens einmal, nur
  mit den beobachteten Werten.
- Tests: `test_client.py` (Standard-Transport: HTTP/2 nur im PAUL-Transport; PAUL-Requests nehmen ihn, PANDA nicht;
  `Accept-Encoding` nur mit Decodern von httpx), `tests/helpers/policy_cases.py` (3 erlaubt, darunter kleine Namen;
  13 abgelehnt: falsche Werte, `Sec-GPC`, jeder der fünf Header an PANDA), `test_paul_login.py` (Header je Schritt
  über die ganze Kette, Uni-Web ohne sie; gzip-Antwort von C2 wird gelesen; C2 einmal nach der anonymen Seite;
  `paul_chain` einmal; Lecktest unverändert), `test_ytdlp.py` (Laufzeitabhängigkeiten um `h2`, `hpack`, `hyperframe`
  erweitert; yt-dlp nutzt sie nicht als Handler).
- Doku: `docs/spec.md` §3 PAUL und §7, `docs/request-policy.md` §1.8, `docs/decisions.md` D550 (angepasst), D551, D552.

Auswertung der nächsten Live-Probe:

- `chain.c1_http`/`c2_http` = `http/2` und die Anmeldung läuft durch → HTTP/2 oder die Header waren nötig (welches von
  beiden, zeigt erst ein Gegenlauf mit nur einem davon).
- `http/2` und weiter `c2_session_id_missing` mit dem anonymen Fingerabdruck → beide Kandidaten ausgeschlossen.
- `http/1.1` → PAUL hat HTTP/2 abgelehnt; dann wirken nur die Header.
- Optional ohne Code (Nutzer): nach einer normalen Browser-Anmeldung die C2-URL in einem privaten Fenster (ohne
  `cnsc`) öffnen; zeigt PAUL dieselbe anonyme Verweigerungsseite, ist die Seitendeutung bestätigt. Ein zulässiger GET
  (§2.4 C2), ändert nichts.

Runde 4 (D553, D554):

- `paul_login.py`: `_form` gibt die Felder und das aufgelöste Formularziel zurück (`urljoin(a2.url, action)`, bei
  `action=""` die A2-URL samt Query); A3 geht dorthin. Body unverändert, auch `RememberLogin=false`.
- Policy (`rules.py`, `policy.py`, `context.py`, `client.py`; `docs/request-policy.md` §1.4, §2.3): A2 bindet seine
  Query-`ReturnUrl` (`binds_return`, Client ruft `context.bind_a2_return`); A3 verlangt genau die Query `ReturnUrl`
  (`query`-Schema), gleich der Body-`ReturnUrl` (`query_and_body`, sonst `parameter_value`) und gleich der gebundenen
  A2-`ReturnUrl` (Bedingung `BoundReturnUrl`, sonst `origin_missing`). Jeder andere Name in Query und Body bleibt
  `parameter_conflict`. A4-Bindung unverändert.
- Diagnose: `chain.a3_idsrv` aus den Fakten der A3-Antwort (`persistent` mit `Expires`/`Max-Age`, `session`,
  `deletion`, `none`, `unknown`).
- Tests: `policy_cases.py` (A3-Fälle an `A3_URL`; neu abgelehnt: ohne Query-`ReturnUrl` → `parameter_missing`, ungleich
  Body → `parameter_value`, nicht von A2 → `origin_missing`, weiterer Query-Parameter → `parameter_unknown`, `CancelUrl`
  in Query und Body → `parameter_conflict`, C5 mit Name in Query und Body → `parameter_conflict`);
  `test_transitions.py` (A4-Bindung über das neue A3-Ziel); `test_paul_login.py` (A3-Pfad gleich A2-Pfad, Query und Body
  mit derselben `ReturnUrl`, `RememberLogin=false`; `a3_idsrv` für dauerhaft, Sitzung, keins, ohne Wert im Log);
  `test_paul_chain.py` (`a3_idsrv`-Klassen, Prüfer). `paul_mock.py`: `a3_cookies`.
- Doku: Spec §3 PAUL und §7, Request-Policy §1.4 und §2.3, D553, D554.

Auswertung der Live-Probe nach Runde 4: Anmeldung läuft durch → das Formularziel war die Ursache. Weiter
`c2_session_id_missing` mit dem anonymen Fingerabdruck → (2) zur Bestätigung; `chain.a3_idsrv` zeigt dann `session`
(erwartet bei `RememberLogin=false`).

Runde 5 (D555):

- `packages/core/src/upb_sync_core/output/paul_diagnosis.py` (neu): `scrub` und `keep_anonymous_page` (Laufkennung
  nur `[0-9a-f]{16}`, Ordner `logs/paul` 0700 ohne Symlink, Datei mit `O_EXCL`/`O_NOFOLLOW` und 0600, Prüfung durch das
  Secret-Register vor dem Schreiben, Rotation auf die 5 neuesten `c2-anonymous-*.html` nach Änderungszeit).
- `paul_login.py`: `_keep` an den beiden Fehlstellen der `#sessionId`-Prüfung von C2; schreibt nur bei Merker
  `session_anonymous` ohne `session_first` und `session_third` und loggt dann `step=paul_page_saved`
  (`comparison=c2_anonymous`). Der Dateiname folgt aus dem Feld `run` der Zeile (die Positivliste kennt kein freies
  Namensfeld).
- Tests: `packages/core/tests/output/test_paul_diagnosis.py` (erfundene Sitzungsnummern und Tokens in Link, Text,
  Skript-Literal, verstecktem Feld, `#sessionId`, Attributen, Query und tokenartigen Feldern verschwinden; Text,
  Struktur, anonyme Nummern und Menü-ID bleiben; eine Datei je Lauf, 0600/0700; Rotation; falsche Laufkennung;
  Symlink-Ordner; Register-Treffer); `test_paul_login.py` (Datei bei anonymer Seite, bereinigt, ohne Cookie, Sitzung,
  `code`, `session_state`; Info-Zeile vor `paul_page`; Seitentext nicht im Log; keine Datei nach Erfolg, bei anderer
  Seite, bei Seite mit eigener Sitzung oder drittem Element).
- `tests/test_architecture.py`: `output/paul_diagnosis.py` darf schreiben (wie `console.py` unter `logs/`); sonst
  meldete die Architekturprüfung die Schreibzugriffe.
- Doku: Spec §7 (Diagnosedatei), D555.

Später, nicht umgesetzt (Nutzerfrage 2026-11-15): Abmelden auch bei Abbruch, damit eine dauerhafte IdP-Anmeldung
(Option `RememberLogin=true`) nicht bestehen bleibt. Bräuchte eine Policy-Änderung: IdentityServer-End-Session
(`/IdentityServer/connect/endsession`, ggf. mit `id_token_hint`, den der Sync nicht hat) und/oder PAUL `LOGOUT`
(§2.4 heute verboten). Nur nach bestem Bemühen: im `finally` der Quelle und beim Signal-Abbruch (SIGTERM/SIGINT),
nie bei `kill -9`, Absturz oder Netzausfall; ein gescheitertes Abmelden darf den Lauf nicht verändern.

Runde 6 (D556, Fix der Ursache):

- `packages/core/src/upb_sync_core/net/client.py` `_take_over_cookies`: Name und Wert werden einzeln um Leerraum
  (Leerzeichen, Tab) gekürzt, ebenso Attributnamen und -werte bei der Löscherkennung (`Max-Age = 0`); das
  Secret-Register, die Löschung und der PHP-Platzhalter (D371) sehen den gekürzten Wert.
- Tests: `test_client.py` (`cnsc =v`, `cnsc= v`, ` cnsc = v ;HttpOnly`, Tabs → Cookie-Header genau `cnsc=v`, Wert im
  Register; Löschungen mit Leerraum; PHP-Platzhalter mit Leerraum kein Secret und nicht gespeichert);
  `test_paul_login.py` (C1 mit `cnsc =<Wert>; HttpOnly; secure` wie live → C2 sendet genau `cnsc=<Wert>`);
  `paul_mock.py`: Format der `Set-Cookie`-Zeile von C1 einstellbar (`c1_set_cookie`).
- Zurückgenommen (Stand von `main` wiederhergestellt): `h2`/`httpx[http2]` in `pyproject.toml` und `uv.lock`, der
  HTTP/2-Transport für PAUL, die zusätzlichen Navigations-Header und der §1.8-Nachtrag, das A3-Formularziel samt
  §1.4-Ausnahme und A2-Bindung, die Diagnose `chain` (Modul `paul_chain`, Logfeld, `Reply.facts`), die C2-Wiederholung,
  die Diagnosedatei (`paul_diagnosis`, Freigabe in `test_architecture.py`), die Fixture `denied.html` und alle
  zugehörigen Tests, Spec- und Policy-Einträge, Wortlisten und Vertragsnamen.

## Rot/Grün

Runde 2:

- `packages/core/tests/output/test_paul_chain.py`: rot (Modul fehlt), danach 82 passed. `test_client.py` Fakten und
  Verbindungswiederverwendung (Keep-Alive-Server): rot (`Reply` ohne `facts`), danach grün. Login-Tests: rot (Fixture
  ersetzte das fehlende `SLEEP`), danach grün. Mutationsproben: Grenze um eins, `session_first` ignoriert (erst nach
  Ergänzung des Lecktests rot), rohe Cookie-Namen → je rot.

Runde 3:

- Rot vor der Umsetzung (11): Policy-Fälle `C2 mit Navigations-Headern`, `… klein geschrieben`, `A1 same-site vom
  Nutzer` (je Policy und Client), `test_default_transport_offers_http2_only_to_paul`,
  `test_paul_requests_take_the_http2_transport`, `test_c2_once_after_the_anonymous_page`,
  `test_paul_requests_carry_the_navigation_headers`, `test_chain_line_once_per_login`. Danach zusätzlich rot und
  behoben: `test_ytdlp.py::test_runtime_dependencies_without_foreign_handler` (neue Abhängigkeiten, Liste erweitert) und
  der Client-Fall mit kleinen Namen (Duplikat, Zusammenführung behoben).
- Schon vorher grün (Wächter): die 13 Ablehnungsfälle, `test_gzip_answers_are_read`,
  `test_paul_accept_encoding_only_what_httpx_decodes`, Lecktest.
- Mutationsproben (je zurückgesetzt, je rot): `Sec-Fetch-User` auch bei `refresh`/`js`; A1 nicht `same-site`; alle
  Requests über den Basis-Transport; PAUL-Transport ohne `http2`; Policy erlaubt `cross-site`.
- Danach `packages/core/tests/net`, `packages/core/tests/output`, `test_paul_login.py`, `test_paul_source.py`,
  `test_end_to_end_d.py`: 1746 passed.

Runde 4:

- Rot vor der Umsetzung: alle Fälle der `net`-Fixture (Kontext ohne `bind_a2_return`), die neuen Policy-Fälle,
  `test_a3_posts_to_the_form_target_with_the_query_return_url`, `test_chain_says_whether_idsrv_from_a3_is_persistent`,
  `test_a3_idsrv`, `test_checker_rejects_other_a3_idsrv`. Danach zusätzlich angepasst: `test_transitions.py` (A3 an den
  nackten Pfad wird jetzt abgelehnt) und die Erwartung in `test_chain_line_once_per_login` (`a3_idsrv`). Reihenfolge in
  der Policy: fehlende Query-`ReturnUrl` meldet `parameter_missing` vor der Gleichheitsprüfung.
- Mutationsproben (je zurückgesetzt, je rot): ohne `BoundReturnUrl`; ohne Gleichheit Query/Body; A3 wieder an den
  nackten Pfad.
- Danach `packages/core/tests/net`, `packages/core/tests/output`, `test_paul_login.py`, `test_paul_source.py`,
  `test_end_to_end_d.py`: 1770 passed.

Runde 5:

- Rot vor der Umsetzung: `test_paul_diagnosis.py` (Modul fehlt), `test_anonymous_c2_page_is_kept_scrubbed`. Schon vorher
  grün (Wächter): keine Datei nach Erfolg und bei anderen Seiten. Danach angepasst: die Prüfung „Seitentext nicht im
  Log“ liest nur `*.log` und stderr (die Hilfsfunktion `_log_text` liest rekursiv auch die Diagnosedatei).
- Volle Suite zuerst mit 1 Fehler: `tests/test_architecture.py::test_architecture_respected` (Schreibzugriff außerhalb
  der erlaubten Module); behoben durch die enge Freigabe oben.
- Mutationsproben (je zurückgesetzt, je rot): `session_third` nicht beachtet; versteckte Felder nicht bereinigt;
  ohne Register-Prüfung; Rotation behält eine Datei zu viel.
- Danach `packages/core/tests/output`, `packages/core/tests/net`, `test_paul_login.py`, `test_paul_source.py`,
  `test_end_to_end_d.py`: 1786 passed.

Runde 6 (D556):

- Rot vor dem Fix (7): `test_set_cookie_name_and_value_are_trimmed` (4 Varianten mit Leerraum), `test_deletion_with_
  whitespace_removes_the_cookie` (2 Varianten), `test_c2_sends_cnsc_without_the_space_of_c1`. Vorher grün und
  nachgeschärft: `test_php_deletion_placeholder_with_whitespace_is_no_secret` bestand zunächst aus falschem Grund
  (registrierter Wert mit Leerzeichen); jetzt prüft er auch, dass kein Cookie gespeichert und gesendet wird (rot vor dem
  Fix).
- Mutationsproben (je zurückgesetzt, je rot): Wert nicht getrimmt; Name nicht getrimmt; Attribute nicht getrimmt.
- Danach `packages/core/tests/net`, `test_paul_login.py`: 1202 passed.

## Abschluss

- Auftrag: siehe oben (Nutzerlauf 2026-11-11T21:04Z; Runde 2 nach dem Diagnosebericht; Runde 3 nach der Live-Probe
  2026-11-11T22:03Z und der Nutzerentscheidung D551).
- Basis: `10e8b2e` (`pkg/paul-c2-denied/start`).
- Entscheidungen: D550 (Diagnose, Probe der Wiederholung und deren Entfernung; provisorisch), D551 (Nutzer: HTTP/2 und
  Navigations-Header erproben; entschieden 2026-11-11), D552 (Umsetzung; provisorisch), D553 (Nutzer: A3 an das
  Formularziel, `RememberLogin` erst nach eigener Bestätigung; entschieden 2026-11-15), D554 (Umsetzung; provisorisch),
  D555 (Diagnosedatei der anonymen C2-Seite; provisorisch); D550–D555 am 2026-11-15 zurückgezogen, überholt durch D556
  (Ursache `cnsc =`, Cookies nach RFC 6265 §5.2; entschieden technisch). Alle provisorischen als Annahme
  des Root, nachträglich zu bestätigen.
- Abnahme:
  - Runde 1 (nur Doku): volle Suite 5998 passed in vier Teilen.
  - Runde 2 auf `8025890`/`c38eafc`: volle Suite in vier Teilen (`packages/core/tests` 3329, `tests` + übrige Dienste
    1330 nach Ergänzung des Kopfkommentars der Fixture `denied.html`, `services/sync/tests/sources` 699, übrige
    `services/sync/tests` 734).
  - Runde 3 auf `6f574a2`: volle Suite mit `.venv` des Worktrees (nach `uv sync --all-packages` mit `h2`) in vier Teilen
    im Vordergrund: `packages/core/tests` 3364, `tests` + `calendar-sync` + `encode-videos` + `util` 1330,
    `services/sync/tests/sources` 694, übrige `services/sync/tests` 734: 6122 passed, 0 failed (2 Warnungen
    `MarkupResemblesLocatorWarning` wie in paul-c2-fingerprint). Ohne Befund: `rename_to_english.py check` und
    `check-contracts` (je 0 Befunde), `generate_locations.py --check`, `uv lock --check`, `git diff --check main...HEAD`.
  - Runde 4 auf `277c512`: volle Suite in vier Teilen im Vordergrund: `packages/core/tests` 3384, `tests` + übrige
    Dienste 1330, `services/sync/tests/sources` 698, übrige `services/sync/tests` 734: 6146 passed, 0 failed (2 Warnungen
    wie zuvor). Ohne Befund: `rename_to_english.py check`, `check-contracts`, `generate_locations.py --check`,
    `uv lock --check`, `git diff --check main...HEAD`.
  - Runde 5 auf `17a8f6e` plus Freigabe in `test_architecture.py`: volle Suite in vier Teilen im Vordergrund:
    `packages/core/tests` 3395, `tests` + übrige Dienste 1330 (nach der Freigabe erneut), `services/sync/tests/sources`
    703, übrige `services/sync/tests` 734: 6162 passed, 0 failed (2 Warnungen wie zuvor). Ohne Befund:
    `rename_to_english.py check`, `check-contracts`, `generate_locations.py --check`, `git diff --check main...HEAD`.
  - Runde 6 auf `29cce11` (Fix, Rücknahmen; venv ohne `h2` neu synchronisiert): volle Suite in vier Teilen im
    Vordergrund: `packages/core/tests` 3254, `tests` + übrige Dienste 1330, `services/sync/tests/sources` 690, übrige
    `services/sync/tests` 734: 6008 passed, 0 failed (5998 auf `main` plus 10 neue Tests; 2 Warnungen wie zuvor). Ohne
    Befund: `rename_to_english.py check`, `check-contracts`, `generate_locations.py --check`, `uv lock --check`,
    `git diff --check main...HEAD`. Gegenüber `main` geändert: nur `client.py` (Trimmen), Tests, `paul_mock.py`,
    `english_words.toml`, Plan und Entscheidungen. Docker-Abnahme entfällt (Dockerfiles, Compose, `uv.lock` wie `main`);
    die Live-Prüfung macht der Root.
  - (Historisch, Runde 3, durch Runde 6 zurückgenommen: Die Images installierten damals `h2`, `hpack`, `hyperframe`
    aus `uv.lock`. Seit Runde 6 ist `uv.lock` wieder wie `main`.)
- Live-Prüfung (Root, 2026-11-15, Devcontainer, Zugangsdaten des Nutzers mit dessen Erlaubnis): echter Sync auf fb41f47
  meldet sich an, C2 liefert die Dispatch-Seite, C3–C7 werden gelesen.
- Review-Runden: Runde 1 (Codex `9f14559f`, auf fb41f47, Netto-Diff): freigabefähig, ein Befund low (überholte
  h2-Aussage in diesem Abschnitt), hier korrigiert.
- Nutzerentscheidungen: 2026-11-11 (über den Root) keine feste Pause vor C2 („random delay hört sich nicht robust an“);
  2026-11-11 (Chat, Auswahl) „Beides testen (Recommended)“: HTTP/2 nur für die PAUL-Hosts und die übrigen
  Navigations-Header, Wiederholungen entfallen (D551); 2026-11-15 (Chat, Auswahl) „Erst (1), dann (2) (Recommended)“:
  A3 an das Formularziel, `RememberLogin=true` nur nach eigener Bestätigung (D553); 2026-11-15 (über den Root)
  `RememberLogin` ruht („remember login sollte eigentlich nicht gebraucht werden“), Frage nach Abmelden bei Abbruch
  festgehalten (Fix, Runde 5).

## Ursache

Gefunden und live belegt durch den Root am 2026-11-15 (Nutzer erlaubte dafür die Verwendung seiner Zugangsdaten;
4 Anmeldungen, alle erfolgreich):

- PAULs C1 (`LOGINCHECK`) antwortet `Set-Cookie: cnsc =<Wert>; HttpOnly; secure` — mit Leerzeichen vor `=`.
- `PolicyClient._take_over_cookies` las `pair.strip().partition("=")` und speicherte den Namen `cnsc ` (mit
  Leerzeichen); C2 sendete `Cookie: cnsc =<Wert>`. PAUL erkannte das Cookie nicht, behandelte C2 anonym und lieferte
  `access_denied.htm` (der anonyme Rahmen mit Verweigerungstext aus dem Fingerabdruck vom 2026-11-11).
- Belege: (a) der echte Sync aus dem Devcontainer zeigt die Ablehnung; (b) ein eigenständiger httpx-Client mit
  RFC-6265-Cookie-Speicher und genau unserer Kette (feste A1, keine Startseiten, kein `Referer`/`Origin` an `paul-dsf`,
  `RememberLogin=false`) erreicht die Dispatch-Seite; (c) derselbe Client, der bei C2 das rohe Paar mit Leerzeichen
  sendet, erhält `access_denied.htm`.
- Unerheblich: Startseiten, `Referer`/`Origin`, `RememberLogin`, HTTP/2, Zeitabstand C1→C2, A3-Formularziel.
- Warum die Untersuchung es nicht früher fand: Die Diagnose `chain` (Runde 2) klassifizierte Cookie-Namen nach
  `strip()` (`cnsc ` wurde `cnsc`), und die Schwärzung der Mitschnitte normalisierte den Namen ebenso; der Byte-Abgleich
  von `headersSize` (Runde 1) lag um ein Zeichen daneben, was als Unschärfe der Annahmen gedeutet wurde. Lehre: Diagnose-
  und Schwärzungswerkzeuge dürfen genau die Bytes nicht normalisieren, um die es geht.
- Fix und Rücknahmen: Runde 6 unter „Fix“; Entscheidung D556, D550–D555 zurückgezogen.
