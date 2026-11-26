# Request-Policy

Status: freigegeben 2026-10-27 (Codex-Review 6, D41); Delta Kalender-Sync (§1, §2.7, D108): Entwurf 2026-11-04,
Freigabe nach D71; Delta Test-Reviews (P12, §3.1, §3.4; D70, D141): Entwurf 2026-11-04, Freigabe nach D71; Delta Review-Medien (P7, P12, §3.1; D156): Entwurf 2026-11-05, Freigabe nach D71, enge Regel vom Nutzer bestätigt (2026-11-06); Delta Moodle-Abdeckung (P4, P5, P7, V1, Y1, §2.1 „Nicht erlaubt“, §3.1; D231, D236–D241, D243): Entwurf 2026-11-06, Freigabe nach D71, Ausformungen provisorisch; Delta optionales Uni-VPN (Nachtrag oben; D437): Entwurf 2026-11-08, Freigabe nach D71; Delta PAUL-Stundenplan als Rückfall (§2.4 C8, C9, §3.1; D557–D559): Entwurf 2026-11-16, Freigabe nach D71, Plan [paul-timetable-fallback](plans/paul-timetable-fallback.md); Delta PAUL-Module (§2.4 C10, C11, §3.1; D563–D564): Entwurf 2026-11-16, Freigabe nach D71, Plan [paul-modules](plans/paul-modules.md) · Teil des Sicherheitsvertrags aus
[spec.md](spec.md) §2 und §7. Jede Änderung dieser Datei ist reviewpflichtig
wie eine Spec-Änderung. Beleg für Moodle: Code `MOODLE_405_STABLE`.
**[V]** = Vermutung; Klärung in spec.md §9.

Standard ist Ablehnen. Der Client prüft jeden Request vor dem Senden gegen
diese Datei; was keine Regel erlaubt, geht nicht raus.

**Nachtrag 2026-11-04 (Kalender-Sync, D96–D108; Vertragsänderung, reviewpflichtig):** Diese Datei hat zwei
disjunkte Regelsätze. Der Sync prüft nur gegen §2.1–§2.6, der Kalenderdienst `calendar-sync` nur gegen §2.7
(K1–K6). Jeder Prozess baut seinen Regelsatz beim Start; es gibt keinen gemeinsamen Client. Der Kalenderdienst
kann damit keine Quelle erreichen, und der Sync erreicht den DAV-Host nicht. Wo §1 für K1–K6 abweicht, steht es
bei der Regel.

**Nachtrag 2026-11-08 (optionales Uni-VPN, D430–D440, spec §6.2; Vertragsänderung, reviewpflichtig):** Mit der
Zusatzdatei `services/vpn/compose.yaml` hat der Dienst `vpn` einen OpenVPN-Tunnel, dessen Netz-Namespace der Sync
teilt. Bei stehendem Tunnel laufen Verbindungen zu den bekannten ViMP-IPv4-Zieladressen durch ihn, also die Requests
V1–V3 an `videos.uni-paderborn.de`. Sonst gehen sie direkt (D440): wenn der Tunnel nicht steht, eine Adresse noch
unbekannt ist oder es eine IPv6-Adresse ist. Tunnelrouten gibt es nur für diese aufgelösten Zieladressen. Ein
Request an einen anderen Host derselben Adresse ginge bei stehendem Tunnel ebenfalls durch ihn, weil Routing nur
Adressen kennt (D437). Alle übrigen Requests gehen direkt. Regeln, Hosts und Prüfungen dieser Datei ändern sich nicht. Der Dienst `vpn` sendet keine HTTP-Requests und keinen Request nach §2; er spricht nur OpenVPN mit
`vpn.uni-paderborn.de`, UDP 1194 (einziger `remote` seiner Konfiguration), mit dem Netzwerkzertifikat des Nutzers.
Die VPN-Anmeldung ist eine Sitzung ohne persistierende Änderung; ob sie eine VPN-Sitzung des Nutzers auf seinen
Geräten verdrängt, ist offen (D437, O29; Live-Check L-VPN4).

## 1. Allgemeine Regeln

1. Nur `https`, Port 443, Host exakt wie in §2, keine IP-Adressen, keine
   Zugangsdaten in der URL. Kein Fallback auf `*.upb.de`. Ein Platzhalter
   `*.<domain>` passt nur auf ganze DNS-Labels vor `.<domain>`. Für K1–K6 sind Host und Port die aus
   `DAV_SERVER` (§2.7); auch dort nur `https`, keine IP-Adresse, keine Zugangsdaten in der URL.
2. Nur GET und POST; für K1–K6 nur PROPFIND, MKCALENDAR, GET (nur K6), PUT und DELETE (§2.7).
3. Pfad exakt nach Normalisierung; kein `..`, kein `//`. Prozentkodierung
   nur im Dateinamensteil von `pluginfile.php` und `getMedium`.
4. **Parameter:** Jeder Name ist für seine Regel ausdrücklich erlaubt, kommt
   höchstens einmal vor und hat einen gültigen Wert (Typ oder Aufzählung).
   Unbekannte oder doppelte Namen und fehlende Pflichtnamen → ablehnen. Ein
   Name in Query **und** Body → ablehnen (Moodle liest beide). Ausnahme nur
   für Y1–Y3 (§2.6).
5. **`sesskey`** nur im Body von P9 und in der Query von P11. Jeder andere
   Request mit `sesskey` → ablehnen.
6. **Redirects** folgt der Client nie automatisch. Jedes Ziel (`Location`,
   PAUL-`refresh`-Header, JS-Weiterleitung) ist ein neuer Request und wird
   vollständig geprüft. 301, 302 und 303 → GET ohne Body; 307 und 308 →
   gleiche Methode und Body, also nur, wenn die Regel das erlaubt. Höchstens
   5 Sprünge. Ein unerlaubtes Ziel wird nicht abgerufen. Ob der Schritt dann
   scheitert, regelt die Regel. Wo eine Regel es sagt, wird das Ziel nur als
   Datum gelesen. Ausnahme K1 (§2.7): Umleitung nur auf denselben Ursprung, mit derselben Methode, demselben
   Body und demselben `Depth` (RFC 6764); K2–K5 folgen nie.
7. **AJAX-Batches:** Jedes Element wird einzeln geprüft (`index` eindeutig
   ab 0, `methodname` erlaubt, `args` nach Schema). Ein unzulässiges Element
   → der ganze Request wird nicht gesendet. `info` = die `methodname`s,
   kommagetrennt in Reihenfolge.
8. **Cookies** gehen nur an den Host, der sie gesetzt hat. An Y-Hosts gehen
   keine Cookies und kein `Authorization`-Header. An den DAV-Host gehen keine Cookies; `Set-Cookie` wird
   verworfen. `Authorization: Basic` geht nur in K1–K6 und nur an den Ursprung aus `DAV_SERVER`.
   **Header (Nachtrag 2026-11-10, D520):** An andere als Y- und DAV-Hosts gehen nur `Host`, `Accept`,
   `Accept-Encoding`, `Connection`, `User-Agent`, `Content-Length`, `Content-Type`, `Cookie` und, wo die Regel es
   erlaubt, `Range`. An die PAUL-Hosts (§2.3, §2.4) zusätzlich `Accept-Language` und `Referer`, `Referer` nur genau
   `https://paul.uni-paderborn.de/` oder `https://paul-dsf.uni-paderborn.de/` (Ursprung wie unter PAULs
   `Referrer-Policy: strict-origin`, nie Pfad oder Sitzungsnummer). Der Sync sendet an beide PAUL-Hosts
   `User-Agent`, `Accept` und `Accept-Language` wie der beobachtete Browser, an `paul.uni-paderborn.de` dazu
   `Referer`: bei C1 der Ursprung von `paul-dsf`, sonst der von PAUL. Header ändern nichts dauerhaft.
9. **Unterprozesse:** `ffmpeg` ohne Netzwerk. `yt-dlp` nur für Y1–Y3; jeder
   seiner Requests wird vor dem Senden gegen diese Datei geprüft. Andere
   Unterprozesse mit Netzwerkzugriff gibt es nicht. Der Kalenderdienst startet keine Unterprozesse.
10. Jeder gesendete und jeder abgelehnte Request wird mit seiner Regel-ID
    protokolliert.
11. **`lang`** steht in keinem Request, weder in der Query noch im Body.
    Links mit `lang` (z. B. `…&lang=en`) werden nie aufgerufen.
12. **Rolle (D38):** In einem Kurs sind vor der Rollenprüfung (§3.4 R) nur P11
    `core_courseformat_get_state` und `core_course_check_updates` sowie P13 als
    Rollennachweis erlaubt. P4–P7 und P12 sind nur in Kursen mit positiv nachgewiesener
    Rolle „studierend“ erlaubt.

## 2. Regeln

### 2.1 PANDA (`panda.uni-paderborn.de`)

| ID | Methode | Pfad | Parameter |
|---|---|---|---|
| P1 | GET | `/login/index.php` | keine, oder `testsession` (int) als Redirect-Ziel |
| P2 | POST | `/login/index.php` | Body: `username`, `password`, `logintoken`, optional `anchor` (leer). Hat das Formular andere Felder, bricht der Login mit Fehler ab. Das Redirect-Ziel `/my/` wird nicht abgerufen und beendet die Kette |
| P3 | GET | `/my/courses.php` | keine |
| P4 | GET | `/course/view.php` | `id` (int). **Nachtrag 2026-11-06 (D240):** Einer 3xx-Antwort folgt der Lauf nie (abweichend von §1.6 wird das Ziel weder abgerufen noch als Request geprüft). Ziel genau `/mod/<typ>/view.php?id=<cmid>` mit `<cmid>` eines sichtbaren cm desselben Kurses aus `core_courseformat_get_state` (Format „Einzelaktivität“, `course/format/singleactivity/lib.php` Z. 489): Kursseite fehlt, kein Fehler; Ziel `/login/index.php`: `session_lost`; jedes andere Ziel: Kursseite nicht erkannt |
| P4 | GET | `/course/section.php` | **Nachtrag 2026-11-06 (D240):** genau `id` (int) = die ID eines Abschnitts desselben Kurses aus `core_courseformat_get_state` desselben Laufs, nur für einen sichtbaren Abschnitt, dessen sichtbare cms auf der P4-Kursseite fehlen; höchstens einmal je Abschnitt und Lauf. Nie `edit`, `sesskey` oder andere Parameter. Einer 3xx-Antwort folgt der Lauf nie (Ziel Login: `session_lost`, sonst nur dieser Abschnitt übersprungen). Wie P4 nur in Kursen mit Rolle „studierend“ |
| P5 | GET | `/mod/<typ>/view.php` mit `<typ>` ∈ `resource`, `folder`, `page`, `url`, `assign`, `quiz`, `workshop`, `vimp` | `id` (int); nur bei `resource` und `url` zusätzlich `redirect=1` (`url` seit dem Nachtrag 2026-11-06, D241: Der Lauf sendet beide immer mit `redirect=1`, dann leitet Moodle Studierende bei jeder Anzeige direkt zum Ziel um). Bei `url` wird das externe Ziel nur gelesen. Alle P5-Abrufe nur in Kursen mit Rolle „studierend“ (§3.4). `assign` nur, wenn §3.4 A1 im selben Lauf erfüllt ist (D39, D461; Abgabedatensatz N-59/N-60 erlaubt nach D46/D47; Neuberechnung erlaubt nach D43). `quiz` nie (D42, D70; Reviews nur über P12), `workshop` nie (D44). `vimp` nur mit `id` |
| P5 | GET | `/mod/book/tool/print/index.php` | **Nachtrag 2026-11-06 (D243):** genau `id` (int), cmid eines sichtbaren cm vom Typ `book` desselben Kurses; nie `chapterid`. Nur in Kursen mit Rolle „studierend“. Druckansicht des ganzen Buchs: nur Ereignis `book_printed`, kein „angesehen“ (§3.1) |
| P6 | GET | `/mod/forum/view.php` | `id` (int), optional `p` (int ≥ 0, Seitennummer). Nie `mode`, `o`, `s`, `f`, `page`, `search`, `showall`. Nur nach bestandener Präferenzprüfung (§3.2) |
| P7 | GET | `/pluginfile.php/<ctx>/<komponente>/<bereich>/…` | `<ctx>` int; `<komponente>` ∈ `course`, `mod_resource`, `mod_folder`, `mod_page`, `mod_label`, `mod_assign`, `mod_quiz`, `mod_forum`, `mod_workshop`, `question`, `grade`, `assignsubmission_file`, `assignsubmission_onlinetext`; **Nachtrag 2026-11-06 (D238):** dazu `mod_book` nur mit `<bereich>` = `chapter` und für jede Aktivitätskomponente `mod_<x>` (`<x>` `[a-z][a-z0-9_]{0,30}`) der Bereich `intro`. Ein Link auf eine andere Komponente wird nicht als Download weitergegeben (er bleibt Link, spec §7.1). Die letzten vier stammen aus dem Moodle-Standard und sind auf PANDA nicht beobachtet (O13, O16); geladen wird nur, was als Link in einer erlaubten Antwort steht. Nie `assignfeedback_*` (D39). Optional `forcedownload=1`; Header `Range` erlaubt. **Herkunft P12 (Nachtrag 2026-11-05, D156; Vertragsänderung):** Eine P12-Antwort ist Herkunft nur für einen Link, der in genau dieser Antwort steht, und nur für die Pfade `/pluginfile.php/<ctx>/question/<bereich>/<qubaid>/<slot>/<rest>` mit `<bereich>` ≠ `export` und `<qubaid>`, `<slot>` int (damit nie `preview`) oder `/pluginfile.php/<ctx>/mod_quiz/feedback/<id>/<rest>` mit `<id>` int; Query leer oder genau `forcedownload=1`. Die Herkunft ist an Kurs, `cmid` und `attempt` dieser Antwort gebunden und gilt nur im selben Lauf; der Abruf trägt dieselbe Bindung, sonst `origin_missing`. Bei `question` muss `<qubaid>` gleich der Nutzungs-ID und `<slot>` einer der Slots sein, die dieselbe Antwort in den IDs ihrer `div.que` zeigt (`question-<usageid>-<slot>`, `question/engine/questionattempt.php` Z. 418–420); zeigt sie mehrere Nutzungs-IDs, ist sie für keinen `question`-Link Herkunft. Dateien von Fragetypen (`qtype_*`) sind nicht erlaubt (D156 b). Für jeden anderen P7-Pfad gilt eine P12-Antwort nicht als Herkunft |
| P8 | GET | `/calendar/export.php` | keine |
| P9 | POST | `/calendar/export.php` | Body: `sesskey`, `_qf__core_calendar_export_form=1`, `events[exportevents]=all`, `period[timeperiod]=custom`, `export=Export` |
| P10 | GET | `/calendar/export_execute.php` | `userid` (int), `authtoken` (40 Hex), `preset_what=all`, `preset_time=custom`; nur als Redirect-Ziel von P9 im selben Lauf |
| P11 | POST | `/lib/ajax/service.php` | Query: `sesskey`, `info`. Body: JSON-Batch mit Funktionen aus der Tabelle unten |
| P12 | GET | `/mod/quiz/review.php` | **Nachtrag 2026-11-04 (D70, D141; ersetzt „derzeit nie“ nach D42):** genau `attempt` (int), `cmid` (int) und `showall=1`. Nur in Kursen mit Rolle „studierend“ (§1.12) und nur, wenn §3.4 Q gilt: `attempt` steht im Bereich `attempts` der P11-Antwort `core_course_check_updates` desselben Laufs für genau das `quiz` mit dieser `cmid` im selben Kurs. Kein P5 `quiz` vorher. Nie `page`, `lang`, `savingflags`, `sesskey`; nie POST. **Umleitungen (abweichend von §1.6):** Eine 3xx-Antwort beendet den Abruf; ihr Ziel wird weder abgerufen noch als Request geprüft. Ziel `/mod/quiz/attempt.php` (Versuch offen), `/mod/quiz/view.php` (Review nicht freigegeben) oder jedes andere Ziel außer der Login-Seite heißt „kein Review“, kein Fehler; Ziel `/login/index.php` heißt `session_lost` wie bei jeder Seite. Das Log nennt nur die Klasse (§3.4 Q), nie `Location`. **Herkunft nur eng (Nachtrag 2026-11-05, D156; ersetzt „keine Herkunft“):** Links in P12-Antworten sind Herkunft nur für P7 nach der Bedingung „Herkunft P12“ in P7; für andere P7-Pfade, V1 und einen `yt-dlp`-Aufruf (Y1–Y3) sind sie nie Herkunft. Die Regeln setzen das durch (P12 zählt nicht zu den allgemeinen Herkunftsregeln von P7 und nicht zu denen des `yt-dlp`-Starts), nicht erst der Aufrufer |
| P13 | GET | `/grade/report/user/index.php` | genau `id` (int, Kurs-ID); nie `userid`, `userview`, `group`. Die Neuberechnung ist erlaubt (D43). Einmal je Kurs auch vor der Rollenprüfung als Nachweis R (§3.4) |

| Funktion (P11) | erlaubte `args` |
|---|---|
| `core_course_get_enrolled_courses_by_timeline_classification` | `classification` ∈ `allincludinghidden`, `all`, `inprogress`, `future`, `past`; `limit`, `offset` (int ≥ 0); optional `sort` ∈ `fullname`, `shortname` |
| `core_courseformat_get_state` | `courseid` (int) |
| `core_calendar_get_calendar_monthly_view` | `year`, `month`, `day` (int); `courseid` (int); `includenavigation=false`; `mini=false` |
| `core_calendar_get_calendar_upcoming_view` | `courseid` (int) |
| `mod_forum_get_discussion_posts` | `discussionid` (int); `sortby=created`; `sortdirection=ASC`; `includeinlineattachments` (bool) |
| `core_user_get_user_preferences` | `name` ∈ `forum_displaymode`, `forum_useexperimentalui`; kein `userid` |
| `core_course_check_updates` | `courseid` (int); `tocheck` = Liste aus `{contextlevel: "module", id: <cmid>, since: 0}` für `quiz` und `assign`; `filter` = genau `["configuration"]`. Ohne diesen Filter würde der Bereich `gradeitems` `grade_get_grades()` aufrufen, und das kann neu berechnen (§3.4) |

**D53:** `allincludinghidden` liest auch eingeschriebene Kurse, die der Nutzer im Dashboard
ausgeblendet hat. Diese Präferenz wird nur gelesen, nicht geändert (N-36). Beleg am
2026-10-28: `MOODLE_405_STABLE`, [`COURSE_TIMELINE_ALLINCLUDINGHIDDEN` und
`course_filter_courses_by_timeline_classification`](https://github.com/moodle/moodle/blob/MOODLE_405_STABLE/course/lib.php),
[`get_enrolled_courses_by_timeline_classification`](https://github.com/moodle/moodle/blob/MOODLE_405_STABLE/course/externallib.php).
Die Klassifikation `hidden` bleibt unerlaubt; die Rollenprüfung nach §1.12 bleibt erforderlich.

Nicht erlaubt sind alle anderen Funktionen, ausdrücklich auch
`core_user_update_user_preferences`, `core_user_set_user_preferences`, alle
`core_completion_*`, schreibende `mod_forum_*`, `core_calendar_get_action_events_by_*`,
`core_course_get_updates_since` und alle `gradereport_*`-Funktionen (die lesenden
berechnen ebenfalls neu, §3.4). Nicht erlaubt sind auch
`mod/forum/discuss.php` (Beiträge kommen per AJAX), `login/logout.php`,
`mod/folder/download_folder.php`, `comment/comment_ajax.php` (lädt der
Browser auf Assignment-Seiten per POST) und jeder andere Pfad. Für Tests
ausdrücklich verboten: `mod/quiz/startattempt.php` (Formular auf der Testseite),
`mod/quiz/attempt.php`, `mod/quiz/processattempt.php`, `mod/quiz/summary.php`,
POST auf `mod/quiz/review.php` (Formular für Fragen-Markierungen) und
`question/toggleflag.php`. Für Assignments sind Aufrufe mit `action` verboten,
auch der Link zu den Abgabekommentaren (`action=…&nonjscomment=1`). Für Bewertungen
verboten: `grade/report/overview/index.php` (berechnet alle Kurse neu), `grade/report/index.php`,
`grade/report/grader/…` und P13 mit anderen Parametern als `id`.
**Nachtrag 2026-11-06 (Moodle-Abdeckung, D233, D242, D244):** Ausdrücklich nie, auch nicht als Umleitungsziel:
`mod/wiki/*` (jede Seitenansicht erhöht den gemeinsamen Zähler `pageviews`, `mod/wiki/locallib.php` Z. 584–589;
`view.php` kann auf `create.php` umleiten), `mod/lesson/view.php` (legt `lesson_timer` an), `mod/scorm/view.php` und
`player.php` (Versuche), `mod/lti/*` (überträgt Nutzerdaten an Dritte), `mod/chat/*`, `h5p/embed.php` (setzt
Inhalt beim ersten Ansehen ein, `h5p/classes/api.php` Z. 355–420), `mod/book/view.php`, `course/mod.php` und jede
P5-Seite einer Aktivität ohne `url` in `core_courseformat_get_state` (D236). Belege: Recherche `moodle-coverage` §7.

### 2.2 ViMP (`videos.uni-paderborn.de`)


| ID | Methode | Pfad | Parameter |
|---|---|---|---|
| V1 | GET | `/media/embed` | unverändert aus dem Iframe einer Antwort von P4, P5 oder P11 desselben Kurses und Laufs (Nachtrag 2026-11-06, D237; vorher nur P5 `vimp`); nie aus P12 (D156); Namen ⊆ `key`, `width`, `height`, `autoplay`, `controls`, `autolightsoff`, `loop`, `chapters`, `playlist`, `related`, `responsive`, `t`, `token` |
| V2 | GET | `/media/playercomm` | `action=mediaview`, `context=embeded`, `id`, `token`; Werte aus der V1-Antwort |
| V3 | GET | `/getMedium/<key>.mp4` | unverändert aus der V1/V2-Antwort (beobachtet: `format`, `token`, eine Zahl); `Range` erlaubt |

### 2.3 PAUL-Login (`paul-dsf.uni-paderborn.de`)

| ID | Methode | Pfad | Parameter |
|---|---|---|---|
| A1 | GET | `/IdentityServer/connect/authorize` | fest: `client_id=ClassicWeb`, `scope=openid DSF email`, `response_mode=query`, `response_type=code`, `redirect_uri` = LOGINCHECK-URL aus C1, einfach kodiert wie im Browser (Komma in `ARGUMENTS` wörtlich, D451) |
| A2 | GET | `/IdentityServer/Account/Login` | `ReturnUrl`, beginnt mit `/IdentityServer/connect/authorize/callback?` |
| A3 | POST | `/IdentityServer/Account/Login` | Body: `ReturnUrl`, `CancelUrl` (leer wie im beobachteten Formular oder beginnt mit `/IdentityServer/connect/authorize/callback?`, D380), `Username`, `Password`, `RememberLogin=false` (genau einmal), `button=login`, `__RequestVerificationToken` |
| A4 | GET | `/IdentityServer/connect/authorize/callback` | unverändert aus `ReturnUrl` |

### 2.4 PAUL (`paul.uni-paderborn.de`)

Pfad `/scripts/mgrqispi.dll`, immer `APPNAME=CampusNet`. Das erste
`ARGUMENTS`-Element ist die eigene Session-Nummer `-N<15 Ziffern>`, das
zweite die Menü-ID. Weitere Elemente stammen nur aus Links oder
Weiterleitungen zuvor erlaubt geladener PAUL-Seiten oder haben die Form
`-A<dd.mm.yyyy>`, `-AN`, `-AP` oder `-N<Semester-ID>`. Jedes weitere Element hat höchstens 40 Zeichen; einzige
Ausnahme ist das `-A`-Element von C11 (D564).

| ID | Methode | `PRGNAME` | Menü-ID | weitere Parameter |
|---|---|---|---|---|
| C1 | GET | `LOGINCHECK` | – | `ARGUMENTS=-N000000000000001,ids_mode`, `ids_mode=Y`, `code`, `scope`, `session_state`; nur als Redirect-Ziel von A4 |
| C2 | GET | `STARTPAGE_DISPATCH`, `MLSSTART` | `000434` | – |
| C3 | GET | `EXAMREGISTRATION` | `000534` | optional `-N<Semester-ID>` (D44); Links zur An- und Abmeldung nie |
| C4 | GET | `SCHEDULER_EXPORT` | `000441` | – |
| C5 | POST | `SCHEDULER_EXPORT_START` | `000441` | Body genau: `APPNAME`, `PRGNAME`, `ARGUMENTS=sessionno,menuid,date`, `sessionno`, `menuid=000441`, `month=Y<jjjj>M<mm>`, `week=0`, `date` = `month` |
| C6 | – | `COURSEDETAILS` | – | **gesperrt**, bis O6 geklärt und die Regel hier ergänzt ist |
| C7 | GET | Pfad `/scripts/filetransfer.exe` | – | Query unverändert aus dem Link der C5-Antwort desselben Laufs |
| C8 | GET | `SCHEDULER` | `000440` | `ARGUMENTS` genau `-N<eigene>,-N000440,-A,-A,-N1,-N<4–15 Ziffern>,-N0`, unverändert aus dem Menülink „Stundenplan“ der C4-Seite desselben Laufs (Wochenansicht, nur als Einstieg in C9). Der Sync sendet C8 höchstens einmal je Lauf und nur, wenn ein Monat nach D558 den Rückfall braucht |
| C9 | GET | `MONTH` | `000440` | `ARGUMENTS` unverändert aus einem Link einer C8- oder C9-Seite desselben Laufs, genau `-N<eigene>,-N000440,-A01.<mm>.<jjjj>,-A,-N<4–15 Ziffern>` (Link „Monat“) oder `-N<eigene>,-N000440,-A<tt.mm.jjjj>,-AN` bzw. `-AP`, `-N<4–15 Ziffern>` (Vor/Zurück). Der Sync folgt nur „Monat“ der C8-Seite und Vor/Zurück der C9-Seiten, verlangt dasselbe `-N<Ziffern>` wie in C8 und sendet höchstens Fenstermonate + 1 je Lauf (D559) |
| C10 | GET | `MYMODULES` | `000458` | `ARGUMENTS` genau `-N<eigene>,-N000458,` (Form des Menülinks „Modulübersicht“); höchstens einmal je Lauf; keine Semesterwahl (`-N<Semester-ID>`, `-N999`), kein POST des Formulars `semesterchange` (D564) |
| C11 | GET | `MODULEDETAILS` | `000458` | `ARGUMENTS` unverändert aus einem Modul-Link der C10-Seite desselben Laufs, genau `-N<eigene>,-N000458,-N<15 Ziffern>,-A<16–2048 Zeichen aus [A-Za-z0-9-]>`; das `-A`-Element ist die einzige Ausnahme zur Grenze von 40 Zeichen je Element und gilt nur für C11. Je Link höchstens einmal, höchstens 60 je Lauf; Link, drittes Element und `-A`-Wert sind Secrets des Laufs (D564) |

Nicht erlaubt: `REGEXAM`, `EXAMUNREG`, `EXAMDETAILS` (D24), `ACTION`
(undurchsichtiger Blob), `COURSEPREP`, `SCHEDULER` und `MONTH` außer C8/C9 (Tages-, Arbeitswochen- und andere
Wochenansichten, das Formular `weekform` der Wochenseite), `SCHEDULERPRINT`, `MYMODULES` außer C10 (Semesterwahl, Link
„Schließen“ der Moduldetails, POST `semesterchange`), `MODULEDETAILS` außer C11, das Formular `moduleform`,
`EXTERNALPAGES`, `LOGOUT` und jeder andere `PRGNAME`.

### 2.5 Uni-Web (`www.uni-paderborn.de`)

| ID | Methode | Pfad | Parameter |
|---|---|---|---|
| W1 | GET | `/zv/3-3/studienorganisation/termine/` | keine |
| W2 | GET | `/studium/paul-info/fristen-und-termine` | keine |

### 2.6 YouTube (D32; nur über `yt-dlp`)

| ID | Methode | Host | Pfad | Bedingung |
|---|---|---|---|---|
| Y1 | GET | `www.youtube.com`, `youtube.com`, `m.youtube.com`, `youtu.be` | beliebig, außer `/embed/…`, `/iframe_api`, `/s/_/ytembeds/…`, `/generate_204` | Start-URL ist ein Einzelvideo-Link aus PANDA. Ein Embed (`/embed/<id>`, z. B. in einem Test-Review) wird zu `https://www.youtube.com/watch?v=<id>` umgeschrieben. **Nachtrag 2026-11-06 (D231):** ebenso `https://{www.,}youtube-nocookie.com/embed/<id>` und `https://{www.,m.,}youtube.com/shorts/<id>`; `youtube-nocookie.com` selbst wird nie angefragt, `yt-dlp` erhält nur die `watch`-URL |
| Y2 | POST | `www.youtube.com` | `/youtubei/v1/player` | JSON-Body ohne Anmeldedaten |
| Y3 | GET | `*.googlevideo.com` (Medieninfrastruktur von YouTube; Labelgrenze nach Regel 1) | `/videoplayback` | nur Medien-URLs aus dem Abruf des ausgewählten Videos im selben `yt-dlp`-Aufruf; `Range` erlaubt |

- **Y3-Redirect-Nachtrag (Planfreigabe und Umsetzung 2026-10-28):**
  Zusätzlich zur direkten Y1/Y2-Herkunft darf ausschließlich der Client aus einer eigenen,
  tatsächlich freigegebenen Y3-Redirectantwort deren exaktes aufgelöstes `Location`-Ziel ableiten.
  Ein kurzlebiger Nachweis bindet Antwort, Ziel, Kette/Sprungzahl, aktiven Aufruf, Video und Kurs;
  er ersetzt keinen allgemeinen Herkunftseintrag. Jeder Sprung bleibt ein vollständiger Y3-GET
  nach §1.1–§1.6/§1.8, maximal fünf, nur auf den unveränderten Y3-Hosts/Pfad.
  Angefragter `Range` und Encoding-Kontext (im Lader `identity`) bleiben erhalten; keine Cookies/Authorization.
  Fehlender, fremder, verbrauchter oder nicht mehr passender Nachweis → kein Zielrequest.
- Für Y1–Y3 gilt Regel 4 nicht, weil `yt-dlp` die Parameter selbst bildet.
  Stattdessen gilt: kein `Cookie`, kein `Authorization`, keine Cookie-Datei,
  keine Browser-Cookies, kein Konto.
- Jeder Request an einen anderen Host oder ein anderer POST wird abgelehnt.
  Andere Google-Domains sind nicht freigegeben. Ausdrücklich abgelehnt wird der
  Verkehr des Browser-Embeds, wie ihn die geschwärzte Kopie
  `.local/agents/har-redacted/ueberpruefung.har` zeigt: `/youtubei/v1/log_event`,
  `/youtubei/v1/embedded_player`, `/youtubei/v1/navigation/resolve_url`,
  `googleads.g.doubleclick.net` (`/pagead/…`), `jnn-pa.googleapis.com`
  (`GenerateIT`) und `yt3.ggpht.com`.
- Die `yt-dlp`-Version ist fest. Ihr aufgezeichneter Verkehr muss vollständig
  unter Y1–Y3 fallen (Abnahme spec.md §8, S5). Ein Update braucht einen neuen
  Nachweis.

### 2.7 DAV-Server des Nutzers (nur Kalenderdienst; Nachtrag 2026-11-04, D108)

Host, Port und Startpfad stammen aus `DAV_SERVER` (spec §6, Plan calendar-sync §3). Erlaubt ist nur `https` mit
DNS-Namen. Der Host darf kein Host aus §2.1–§2.6 sein und nicht auf `uni-paderborn.de`, `upb.de`,
`youtube.com`, `youtu.be` oder `googlevideo.com` enden; sonst startet der Dienst nicht (Exit 4). Zertifikate
werden immer geprüft (CA des Images), ohne Proxy oder TLS-Einstellungen aus der Umgebung; kein `http`, keine
eigene CA (Nutzer: „Nur https (Empfohlen)“, D109). `<home>` ist das
`calendar-home-set` aus K1, `<kal>` = `<home>upb-sync/` (Name nach D128, D147). Alle Ziele liegen auf demselben Ursprung; ein `href` auf
einen anderen Ursprung wird nie angefragt.

| ID | Methode | Pfad | Bedingung |
|---|---|---|---|
| K1 | PROPFIND, `Depth: 0` | Startpfad aus `DAV_SERVER`, `/.well-known/caldav`, Principal und `<home>` aus K1-Antworten, `<kal>` | fester Body: `current-user-principal`, `calendar-home-set`, `resourcetype`, `supported-calendar-component-set`, `displayname`. Umleitung nach §1.6 (Ausnahme K1), höchstens 5 |
| K2 | MKCALENDAR | nur `<kal>` | nur, wenn K1 auf genau `<kal>` in derselben Discovery 404 ergab; fester Body: `displayname` `UPB Sync` (D147), `supported-calendar-component-set` VEVENT, `calendar-timezone` Europe/Berlin |
| K3 | PROPFIND, `Depth: 1` | nur `<kal>` | fester Body: `getetag`, `resourcetype`, `getcontenttype` |
| K4 | PUT | `<kal><32 kleine hex>.ics` | `Content-Type: text/calendar; charset=utf-8`; genau eine Bedingung: `If-None-Match: *` oder `If-Match` mit dem ETag dieser Ressource aus dem letzten K3; Body ≤ 64 KiB, ein `VCALENDAR` ohne `METHOD` |
| K5 | DELETE | direktes Kind von `<kal>` aus dem letzten K3, nie `<kal>` selbst, keine Collection | `If-Match` mit dem ETag aus diesem K3 |
| K6 | GET | `<auf><32 kleine hex>.ics` aus dem letzten K3 von `<auf>` (nur Aufgabenliste, D592), keine Collection, mit ETag | keine Bedingung, kein `Content-Type`, kein `Depth`, kein Body; ohne Umleitung; Antwort höchstens 64 KiB. Liest nur die Fassung einer eigenen Aufgabe vor dem Überschreiben (Häkchen des Nutzers, [keep-checkmarks](plans/keep-checkmarks.md)) |

- Header nur `Host`, `Authorization` (Basic), `Depth` (K1, K3), `Content-Type`, `Content-Length`, `If-Match`,
  `If-None-Match`, `Accept`, `Accept-Encoding: identity`, `User-Agent`. Kein Cookie, keine Query.
- Pfad nach Normalisierung ohne `..` und `//`; Prozentkodierung nur, wie sie der Server im `href` geliefert hat.
- Antworten: 207 höchstens 8 MiB, sonst 64 KiB; Antworten mit `<!DOCTYPE` oder `<!ENTITY` werden nicht geparst.
- **Nebenwirkungen:** K6 liest nur, ohne Wirkung auf dem Server. K2, K4 und K5 schreiben, aber nur in den Kalender `<kal>` auf dem Server des Nutzers. Das
  ist erlaubt (D98). Garantie 1 „nur lesen“ für die Quellen bleibt unberührt. Der Dienst setzt keine
  Eigenschaften (`PROPPATCH`) und fasst andere Collections nicht an.
- **Aufgabenliste (Nachtrag 2026-11-07, D313 entschieden, D324 provisorisch; gilt ab der Umsetzung des Plans
  [calendar-confirmation](plans/calendar-confirmation.md) §6.6):** `<auf>` = `<home>upb-sync-tasks/` ist eine zweite
  Collection mit denselben Regeln: K1 auch auf `<auf>`; K2 auch auf `<auf>`, nur nach K1 404 auf genau `<auf>`, fester
  Body mit `displayname` `UPB Sync Aufgaben`, `supported-calendar-component-set` nur `VTODO`, `calendar-timezone`
  Europe/Berlin; K3 auf `<kal>` oder `<auf>`; K4 auf `<kal><32 kleine hex>.ics` (genau ein `VEVENT`) oder
  `<auf><32 kleine hex>.ics` (genau ein `VTODO`); K5 auf ein direktes Kind von `<kal>` bzw. `<auf>` aus dem letzten K3
  derselben Collection. Keine neue Methode, kein neuer Header; andere Collections bleiben unberührt. K2, K4 und K5
  schreiben damit auch in `<auf>` (D98).

## 3. Nebenwirkungen erlaubter Abrufe

Geprüft wurden alle Regeln aus §2 (Gesamtprüfung 2026-10-27, Tabelle mit Belegen in
`docs/nebenwirkungen.md`, N-1 bis N-57). Die Grundlast jedes Requests
(Zugriffsprotokoll, Sitzung mit Ablauf, Caches) gilt als nicht dauerhaft (Annahme A1, erlaubt
nach D44). Zugriffszeiten (`user_accesstime_log()`) gehören zu D31. K1–K5 (§2.7) betreffen keine Quelle;
ihre Schreibwirkung auf den DAV-Server des Nutzers ist dort geregelt.

**Kategorie technische Merker (D46, AGENTS.md):** Rein technische Merker und Zwischenspeicher,
die PANDA, PAUL oder ViMP beim normalen Ansehen einer Seite selbst setzen, sind ohne
Einzelrückfrage erlaubt, auch als Präferenz (Beispiel N-58). Nicht dazu gehört, was einer
Handlung des Nutzers entspricht (Abgabe, An- und Abmeldung, Beitrag, Einstellung, vom Nutzer
wählbare Anzeige-Präferenz wie `forum_displaymode`) oder andere Personen betrifft (z. B.
Workshop-Phasenwechsel, N-27); das bleibt verboten. Neue Funde dieser Kategorie werden nur in
`docs/nebenwirkungen.md` und im Log notiert, nicht in dieser Datei. Leere technische
Datensätze ohne Inhalt gelten als technisch, auch wenn sie einer Gruppe gehören (D47, z. B.
`assign_submission` mit Status `new`).

### 3.1 Markierungen (D31)

| Abruf | Nebenwirkung | Status |
|---|---|---|
| P2 Login | Anmeldeprotokoll, `lastlogin`/`lastip`, ggf. Hash- und Profilabgleich (`lib/moodlelib.php` Z. 2966 ff., 4012–4016) | erlaubt (AGENTS.md: Login); Benachrichtigung „Neue Anmeldung“ und Fehlversuchszähler erlaubt (D44), Regel in §3.5 |
| P2 Login, Passwort abgelaufen oder gegen die Richtlinie | `set_user_preference('auth_forcepasswordchange', 1)` (`login/index.php` Z. 266; `lib/moodlelib.php` Z. 3966–3981) | erlaubt als Ausnahme nach D35, danach Abbruch (§3.3) |
| P3 `my/courses.php` | Log (`my/courses.php` Z. 109) | erlaubt |
| P4 `course/view.php` | Log `course_viewed` (`course_view()`) | erlaubt |
| P4 `course/section.php` (Nachtrag 2026-11-06, D240) | `require_login()` (Zugriffszeit nach D31), Lesen, Ausgabe; danach `course_section_view()`: Ereignis `section_viewed` und `user_accesstime_log()` (`course/section.php` Z. 84, 231; `course/lib.php` Z. 4831–4840). `$PAGE->set_cacheable(false)` (Z. 79). Den Bearbeitungsmodus schaltet die Seite nur mit `edit` und `sesskey` (Z. 124–134), beides nie gesendet. Ohne Abschnitt bzw. bei nicht verfügbarem Abschnitt Fehlerseite bzw. Umleitung mit Sitzungsmeldung (Z. 101), Grundlast nach A1. Keine Präferenz | erlaubt (D31, A1) |
| P4 mit Umleitung (Einzelaktivität, D240) | `course/format/singleactivity/lib.php` Z. 436–489: Umleitung auf die Aktivität; für Lehrende auch auf Bearbeitungsseiten mit `sesskey` (Z. 476–478), denen der Lauf nie folgt | erlaubt; Ziel nie abgerufen |
| P5 `resource`, `folder`, `page`, `url`, `quiz`, `assign`, `workshop` | Log `course_module_viewed` und Abschluss „angesehen“ (`*_view()` bzw. `set_module_viewed()`) | erlaubt, auch die Folgen des Abschlusses (Badges, Kompetenzen, Kursabschluss; D44); `workshop` nie (D44) |
| P5 `resource`, `url` mit `redirect=1` (Nachtrag 2026-11-06, D241) | wie ohne: `resource_view()` bzw. `url_view()` vor der Umleitung (`mod/resource/view.php` Z. 58, 90–95; `mod/url/view.php` Z. 52, 72–93); die Seite mit Einbettung oder Frame wird nicht erzeugt | erlaubt |
| P5 Buch-Druckansicht `mod/book/tool/print/index.php` (Nachtrag 2026-11-06, D243) | `require_course_login()` (Zugriffszeit nach D31), Rechteprüfungen, Lesen; Ereignis `book_printed` (Z. 39–43, 87–91). Kein `book_view()`, kein Abschluss „angesehen“; keine eigenen Beobachter für `book_printed`, nur `tool_log` und `tool_monitor` wie für jedes Ereignis. Keine Präferenz | erlaubt (D31, A1) |
| P6 `forum/view.php` | Log und „angesehen“ (`forum_view()`); bei Typ „single“ oder „blog“ mit Tracking werden Beiträge als gelesen markiert | erlaubt |
| P5 `vimp`, V1–V3 (Nachtrag 2026-11-06, D237: V1 auch aus P4 und P11) | Drittanbieter-Code, nicht verfügbar; V2 ist wahrscheinlich ein Aufrufzähler, V1 setzt ein Cookie; aus Texten dieselben Wirkungen je Video | erlaubt (D44) |
| P7 `pluginfile.php` (Nachtrag 2026-11-06, D238: auch `mod_<x>/intro` und `mod_book/chapter`) | keine Events, kein Abschluss. `mod_<x>/intro` beantwortet `file_pluginfile()` selbst: `require_course_login()`, Sichtbarkeitsprüfung, `send_stored_file()` (`lib/filelib.php` Z. 5268–5306); `mod_book/chapter`: `book_pluginfile()` mit Anmeldung, Rechte- und Kapitelprüfung, Senden (`mod/book/lib.php` Z. 415–503). Ausnahme: fehlende Datei in `mod_resource`/`mod_page` mit aktiven Altdateien → Migration schreibt Datei und Datensatz (`mod/resource/lib.php` Z. 398–407, `mod/page/lib.php` Z. 366–375) | erlaubt (D44) |
| P5 `quiz/view.php` | bei offenem Versuch mit abgelaufener Zeit `handle_if_time_expired()` (`view.php` Z. 84–89): `process_finish()` gibt den Versuch ab und speichert die Bewertung, `process_abandon()` gibt ihn auf (`quiz_attempt.php` ab Z. 1616) | **keine Markierung**; darum keine Testseiten (D42) |
| P5 `assign/view.php` | Die Studierendensicht ruft `grade_get_grades()` auf (`view_student_summary()` → `get_assign_feedback_status_renderable()`, `locallib.php` Z. 5643 und 5497). Bei `needsupdate` folgt `grade_regrade_final_grades()` (`lib/gradelib.php` Z. 489 f.) | erlaubt (D43, doppelt bestätigt) |
| P5 `assign/view.php`, Abgabedatensatz | `get_user_grade($userid, false)` legt beim Versuch `-1` einen leeren `assign_submission` (Status `new`) an: eigenen bei Einzelabgabe, den der Gruppe bei `teamsubmission` (`locallib.php` Z. 3958–3973, 3240–3274, 3853–3887) | erlaubt: Einzelabgabe D46 (N-59), Gruppenabgabe D47 (N-60) |
| P5 `assign/view.php` mit PDF-Feedback | `assignfeedback_editpdf` `view()` → `get_widget(…, true)` kann Stempeldateien dauerhaft kopieren (`feedback/editpdf/locallib.php` Z. 95–136, 360–384), nur bei veröffentlichten Anmerkungen (Z. 375); der Platzhalter nach einer Abgabe (`grade = -1`, ohne Anmerkungen, §3.4 A1) löst es nicht aus | **keine Markierung**; ohne Note in P13 hingenommen (Nachtrag 2026-11-09, D461, doppelt bestätigt: wie beim Öffnen durch den Nutzer), mit Note gesperrt durch A1 (§3.4, D39) |
| P13 Bewertungsübersicht | Log `grade_report_viewed` (`report/user.php` Z. 1192–1201); `grade_regrade_final_grades_if_required()` (`grade/report/user/index.php` Z. 88) berechnet veraltete Endnoten neu und speichert sie; `userview` würde eine Präferenz setzen (Z. 37–41) | erlaubt (D43); `userview` verboten |
| P12 `quiz/review.php` (GET; Nachtrag 2026-11-04, D141) | Beendeter Versuch: Log `attempt_reviewed` (`fire_attempt_reviewed_event()`, Z. 139; `classes/quiz_attempt.php` Z. 2338–2352). Flags speichert die Seite nur mit `savingflags` und `sesskey` (Z. 93–99), beides verboten. `update_questions_to_new_version_if_changed()` läuft nur bei der eigenen Vorschau von Lehrenden (Z. 102–104). Offener Versuch (`is_finished()` nur für `finished` und `abandoned`, `quiz_attempt.php` Z. 550–552): vor der Umleitung (Z. 73–75) laufen nur Lesen und Anmeldeprüfung (Z. 51–67: `quiz_attempt::create()` liest, Z. 149–161; `require_login()` mit Zugriffszeit nach D31; `setup_attempt_page()` setzt nur Seitenlayout, `access_manager.php` Z. 449–453, `accessrule/seb/rule.php` Z. 466–471, `accessrule/securewindow/rule.php` Z. 61–73). `handle_if_time_expired()` ruft `review.php` nie auf; das tun nur `view.php` (Z. 89) und `summary.php` (Z. 79), die nie abgerufen werden. Review nicht freigegeben: `back_to_view_page()` leitet mit einer Meldung um bzw. gibt im Popup-Modus eine Schließseite aus (`access_manager.php` Z. 528–536; Schließseite `classes/output/renderer.php` Z. 694–713). Die Meldung legt Moodle als Benachrichtigung in der Sitzung ab, die die nächste Seite anzeigt (`lib/weblib.php` Z. 2184–2190): ein Sitzungseintrag, Grundlast nach A1. Moodle leitet mit 303 um (`lib/weblib.php` Z. 2219). Das Ereignis `attempt_reviewed` hat keinen eigenen Beobachter; wie jedes Ereignis erreichen es die Platzhalter-Beobachter `tool_log` (speichert den Logeintrag, `admin/tool/log/db/events.php` Z. 28–34) und `tool_monitor` (prüft Ereignisregeln, `admin/tool/monitor/db/events.php` Z. 33–34), genau wie die schon erlaubten `course_module_viewed`-Ereignisse aus P5. Keine Präferenz | erlaubt; Logeintrag, Sitzungsbenachrichtigung und Ereignisverarbeitung sind technische Schreibvorgänge bzw. Markierungen nach D31 und A1 (D44, D46) |
| P7 mit Herkunft P12 (Nachtrag 2026-11-05, D156) | `pluginfile.php` → `file_pluginfile()` (`lib/filelib.php` Z. 4448); Komponente `question` → `question_pluginfile()` (Z. 5194–5196). Mit `<qubaid>` (Ganzzahl) liest `question_pluginfile()` die Komponente der Nutzung und ruft `quiz_question_pluginfile()` auf (`lib/questionlib.php` Z. 1847–1872). Diese liest den Versuch über `quiz_attempt::create_from_usage_id()` (`classes/quiz_attempt.php` Z. 149–160, 179–181, nur Lesen, auch der Overrides), ruft `require_login()` (Zugriffszeit nach D31) und bei beendetem Versuch `check_review_capability()` (Z. 701–727, nur Rechteprüfung) auf, prüft mit `check_file_access()` (Z. 1496–1512) die Review-Optionen und die Frage (`question/engine/questionusage.php` Z. 524–528, `questionattempt.php` Z. 958–961) und sendet die Datei mit `send_stored_file()` (`mod/quiz/lib.php` Z. 1790–1824). Kein Ereignis (anders als `review.php` kein `attempt_reviewed`), keine Präferenz, kein Schreiben in die Datenbank, kein `handle_if_time_expired()`. Der Zweig für einen offenen eigenen Versuch (Z. 1797–1803) prüft nur ein Recht; er ist nicht erreichbar, weil die Links nur aus einem gelesenen Review stammen (Versuch beendet, `review.php` Z. 72–75). Ausgeschlossen: Bereich `export` (`lib/questionlib.php` Z. 1764–1820, Fragenexport für Lehrende) und `preview` (Z. 1827–1845). `mod_quiz/feedback` → `quiz_pluginfile()` (`mod/quiz/lib.php` Z. 1740–1771): `require_login()`, zwei Lesezugriffe, `send_stored_file()`. Ohne Parameter `preview` entsteht keine Vorschaudatei. Der Beleg gilt nur für eine Nutzung mit Komponente `mod_quiz`: `question_pluginfile()` liest die Komponente der Nutzung und verzweigt danach (`lib/questionlib.php` Z. 1847–1880); deshalb die Bindung an die Nutzungs-ID des gelesenen Reviews (P7) | erlaubt (D31, A1, D156) |
| P9, P10 Export | Token wird aus vorhandenen Werten berechnet, nicht gespeichert | erlaubt (AGENTS.md: Exportformulare) |
| P11 alle sieben Funktionen | keine Events, kein Schreiben; `core_course_check_updates` nur mit `filter=["configuration"]` (§3.4) | erlaubt |
| A1–A4, C1, C2 PAUL-Login | Sitzung (`idsrv*`, `cnsc`); Einzelheiten unbelegt | erlaubt (AGENTS.md: Login) |
| C4, C5, C7 PAUL-Export | [V] temporäre Exportdatei auf dem Server | erlaubt (Exportformular) |
| C8, C9 PAUL-Stundenplan (Wochen-, Monatsansicht; Nachtrag 2026-11-16, D559) | Ansehen wie im Browser, Grundlast nach A1; keine sichtbar gespeicherte Ansichtswahl (Menülink vor und nach dem Besuch gleich, `docs/nebenwirkungen.md` N-61, N-62); ein etwa gemerkter Ansichtsstand wäre ein technischer Merker nach D46 [V] | erlaubt |
| C10, C11 PAUL-Modulübersicht und Moduldetails (Nachtrag 2026-11-16, D564) | Ansehen wie im Browser, Grundlast nach A1; beide Formulare (`semesterchange`, `moduleform`) werden nie abgeschickt, `COURSEDETAILS` und „Schließen“ nie aufgerufen; Menülink „Modulübersicht“ vor und nach Besuchen gleich, keine sichtbar gespeicherte Semesterwahl (`docs/nebenwirkungen.md` N-63, N-64); ein etwa gemerkter Zustand wäre ein technischer Merker nach D46 [V] | erlaubt |
| W1, W2, Y1–Y3 | anonym, ohne Cookies; `yt-dlp` markiert nur mit Option und Konto als gesehen | erlaubt (D32 für Y) |

### 3.2 Präferenzen

Präferenzen sind nicht von D31 gedeckt und bleiben verboten, außer technischen Merkern nach
D46 (§3) und dem Login mit abgelaufenem Passwort nach D35 (§3.3); ein gescheiterter Login schreibt
Fehlversuchszähler (erlaubt nach D44, Regel in §3.5). Die Smart-Menü-Präferenz von Boost
Union ist ein technischer Merker (D45, D46).

- Geprüft wurden alle Seiten aus P1–P10 und P12 sowie die P11-Funktionen auf
  `set_user_preference`. `mod/quiz/view.php` und `mod/quiz/review.php`
  schreiben keine. Ohne verbotene Parameter schreibt nur
  `mod/forum/view.php` eine Präferenz: `forum_displaymode` wird angeglichen,
  wenn die gespeicherte Anzeige nicht zur Einstellung
  `forum_useexperimentalui` passt (Z. 82–102). Mit `o` schreibt die Seite
  zusätzlich `forum_discussionlistsortorder` (Z. 176–178); `o` ist gesperrt.
  `discuss.php` hat denselben Randfall und ist deshalb ganz gesperrt.
- **Sperrbedingung für P6:** Vor dem ersten P6 eines Laufs liest der Lauf
  `forum_displaymode` und `forum_useexperimentalui` mit
  `core_user_get_user_preferences`. P6 ist nur erlaubt, wenn
  `forum_useexperimentalui` fehlt oder falsch ist **und**
  `forum_displaymode` ≠ `4` (`FORUM_MODE_NESTED_V2`) ist.
  Begründung im Code: Nur in diesem Fall stimmt die angezeigte Ansicht mit
  der gespeicherten überein. Der Site-Standard kann nicht `4` sein, weil
  `forum_get_layout_modes()` ohne Experimental-UI `4` nicht anbietet
  (`mod/forum/settings.php` Z. 29–30).
- Ist die Bedingung nicht erfüllt, ruft der Lauf kein P6 ab. Ankündigungen
  gelten dann als unvollständiger Bereich: Der bisherige Bestand bleibt,
  Exit-Code 1, Fehlercode `forum_preference`. Der Nutzer kann das beheben,
  indem er im Browser die Forumsanzeige umstellt.
- Für `mod/vimp/view.php` ist der Code des Drittanbieters nicht verfügbar
  (O3). P5 `vimp` ist erlaubt (D44), nur mit `id`.

### 3.3 Ausnahme nach D35: Login mit abgelaufenem Passwort

- Ist das Passwort abgelaufen und verwaltet Moodle den Passwortwechsel selbst,
  setzt `login/index.php` beim Login-POST die Präferenz
  `auth_forcepasswordchange`. Das geschieht in der Antwort auf P2 und lässt
  sich vorher nicht erkennen. Nach dem Passwortwechsel setzt Moodle die
  Präferenz zurück.
- Der Nutzer erlaubt diesen Login trotzdem (D35, 2026-10-27).
- Zeigt die Antwort die Seite zum Passwortwechsel, bricht der Lauf sofort ab.
  Er sendet keine weiteren Requests, schreibt „Passwort abgelaufen“
  (Fehlercode `password_expired`) ins Log und endet mit Exit 3 (Anmeldung abgewiesen, D194; vorher 1).
- Eine bloße Ablaufwarnung (Passwort noch gültig) schreibt keine Präferenz.
  Sie steht als Warnung im Log, der Lauf geht weiter.

### 3.4 Vorab-Prüfungen für Tests, Assignments und Rolle (D37–D39, D46)

Quelle ist P11 `core_course_check_updates` mit `since: 0` und
`filter=["configuration"]`. Der Aufruf schreibt nichts: `course_check_updates()`
prüft nur `uservisible` und ruft `<mod>_check_updates_since()` auf
(`course/lib.php`). Für `quiz` und `assign` liest das nur Datensätze des
Nutzers (`mod/quiz/lib.php`, `mod/assign/lib.php`, `*_check_updates_since`). Den positiven
Rollennachweis liefert P13 (Prüfung R).

| Prüfung | Bedingung | Beleg |
|---|---|---|
| R (Rolle) | **Positiver Nachweis nötig.** Fehlende `user*`-Bereiche beweisen nichts, weil Moodle Bereiche mit `updated=false` nicht ausgibt und der Assignment-Callback bei getrennten Gruppen vorher zurückkehren kann (`course/externallib.php` Z. 3501; `mod/assign/lib.php` Z. 1488–1495). Lehrende oder Tutor ist der Kurs, wenn für ein `quiz` oder `assign` `userattempts`, `usergrades` oder `usersubmissions` zurückkommt oder die Kursseite `form.editmode-switch-form` zeigt (`core_renderer::edit_switch()`). Studierend ist er nur, wenn P13 den Studierendenzweig rendert: Tabelle `table.user-grade` ohne `div.zero-state` und ohne `div.user-navigation`. Diese beiden rendert Moodle nur im Zweig mit `moodle/grade:viewall` (`grade/report/user/index.php` Z. 93–198, Studierendenzweig Z. 199–209). Sonst: unklar | Code; Weg und Grenzen in den Notizen §1 |
| A1 (Assignment; Nachtrag 2026-11-09, D461, ersetzt „Der Bereich `grades` ist leer“) | Rolle studierend (R); die P11-Antwort ist gültig, ohne Warnung und enthält die Instanz; P13 zeigt die Zeile der Aufgabe ohne Note („–“, D39). Der Bereich `grades` zählt nicht: `assignfeedback_editpdf` legt nach jeder Abgabe per Ad-hoc-Aufgabe `convert_submission` einen `assign_grades`-Platzhalter an (`grade = -1`; `feedback/editpdf/classes/task/convert_submission.php` Z. 102, `classes/document_services.php` Z. 284, `locallib.php` Z. 4009). Mit Datensatz liest die Studierendensicht `get_user_grade($user->id, false)` (`locallib.php` Z. 5494) und ruft `editpdf::view(stdClass $grade)` auf; bei veröffentlichten Anmerkungen kopiert `get_widget()` fehlende Stempeldateien (`feedback/editpdf/locallib.php` Z. 371–382). Das nimmt der Nutzer ohne Note hin (D461, doppelt bestätigt); mit Note keine Seite | Code; Nutzerentscheidung D461 |
| Q (Test-Review, Nachtrag 2026-11-04, D141; ersetzt Q1–Q3) | P12 nur für eine Versuchs-ID aus dem Bereich `attempts` dieses `quiz` in einer gültigen P11-Antwort desselben Laufs. Die Bindung gilt je Instanz: Ein `quiz`, zu dem die Antwort eine Warnung trägt (z. B. `nonuservisible`, `course/lib.php` Z. 3828–3835), erhält kein P12 und einen `info`-Eintrag mit `comparison=attempts_skipped`; die übrigen Tests des Kurses sind davon nicht betroffen. Fehlt ein angefragter Test sowohl in `instances` als auch in `warnings`, hat er keinen geänderten Bereich und damit keine Versuche (Moodle lässt Instanzen ohne Änderung weg, `course/externallib.php` Z. 3515): kein P12, `info` mit `comparison=attempts_none`, kein Fehler. Ist die Antwort ungültig, gibt es im Kurs kein P12, und er ist unvollständig (`review_unknown`, `comparison=attempts_unknown`). Der Bereich enthält jeden Versuch des Nutzers in jedem Zustand (`quiz_attempts` mit `userid` = Nutzer, `timemodified > since`) und kommt unabhängig vom Filter, weil `quiz_check_updates_since()` nur die Standardbereiche über `course_check_module_updates_since()` filtert (`mod/quiz/lib.php` Z. 1864–1897; Ausgabe nur der Bereiche mit `updated`, `course/externallib.php` Z. 3498–3513). Einen Status braucht P12 nicht: Bei offenem Versuch leitet `review.php` nur um (§3.1). Klassen im Log (`comparison`, Stufe `info`): `attempt_open` (Ziel `/mod/quiz/attempt.php`), `review_not_allowed` (Ziel `/mod/quiz/view.php` oder 200 mit der Schließseite des Popup-Modus: `body#page-mod-quiz-review` ohne `table.quizreviewsummary`, mit dem Aufruf `M.mod_quiz.secure_window.close`), `redirect` (jedes andere Ziel außer der Login-Seite; Ziel `/login/index.php` bleibt wie überall `session_lost`) | Code |

Ist eine Prüfung nicht möglich, wird nichts abgerufen, und vorhandene Exporte
bleiben (D40). Grenzt eine Rolle den Kurs aus, wird er übersprungen und im Log
gemeldet.

### 3.5 Entschiedene Funde (D44, D45)

Die Gesamtprüfung (2026-10-27) hat neue Wirkungen gefunden; der Nutzer hat sie in D44
und D45 entschieden (doppelt bestätigt). Vorhandene Exporte bleiben in jedem Fall (D40).

| Fund | Wirkung | Regel |
|---|---|---|
| N-13 | Theme Boost Union und Filter beim Seitenaufbau (Caches) | erlaubt |
| N-14 | Abschluss „angesehen“ löst Badges, Kompetenz-Belege, Kursabschluss aus | erlaubt |
| N-17 | P2: Benachrichtigung „Neue Anmeldung“ bei neuer IP | erlaubt |
| N-18 | P2 gescheitert: Fehlversuchszähler, ggf. Kontosperre | erlaubt mit Regel: höchstens ein P2 je Lauf, kein Wiederholen; nach einem Fehlschlag Abbruch mit `login_refused` (Exit 3), wenn die Quelle die Anmeldung beantwortet und abgewiesen hat (PANDA: P2 leitet auf `/login/index.php` ohne `testsession` um, die Umleitung wird nicht verfolgt; PAUL: A3 antwortet mit 200 und erneut dem Anmeldeformular), sonst `login_failed` (Exit 1); der Zeitplaner versucht es frühestens 12 h später erneut (D194) |
| N-27 | P5 `workshop`: Phasenwechsel und Zuteilung für den Kurs | **gesperrt**: kein P5 `workshop` |
| N-28, N-45–N-47 | P5 `vimp`, V1–V3: Aufrufzähler, Cookie | erlaubt |
| N-31 | P7 bei fehlender Datei: Nachkopie der Altdateien | erlaubt |
| N-51 | C3 `EXAMREGISTRATION` | erlaubt; An- und Abmeldelinks bleiben verboten (§2.4) |
| N-58 | Boost-Union-Smart-Menüs setzen bei jedem angemeldeten Seitenaufbau `theme_boost_union_menu_purgesessioncache` (`classes/smartmenu.php` Z. 1112–1170, `smartmenus/menulib.php` Z. 670–683); geschrieben wird nur bei fehlendem oder anderem Wert | erlaubt (D45; technischer Merker nach D46) |
