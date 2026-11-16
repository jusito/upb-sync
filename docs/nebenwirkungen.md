# Plan: Serverseitige Nebenwirkungen beim Lesen

Stand: 2026-10-27 · Status: abgeschlossen für die Spec-Freigabe; neue Funde nach D46 hier ergänzen · Herkunft: Spec-Reviews 1–4 (Codex), Spec-Subagent,
Prüfung durch den Orchestrator, Entscheidungen des Nutzers (`docs/decisions.md`).

## Warum diese Datei

Regel des Nutzers (AGENTS.md, D25): Auf PANDA, PAUL usw. ändert der Bot nichts dauerhaft,
außer der Nutzer bestätigt die konkrete Änderung ausdrücklich zweimal. Moodle schreibt aber
auch beim reinen Lesen manches selbst: Logs, Markierungen, Caches, Neuberechnungen. Jede dieser
Nebenwirkungen wurde bisher einzeln zum Blocker. Hier stehen alle Funde mit Beleg, Entscheidung
und Grund, damit jeder Agent den Stand ohne Chatverlauf übernehmen kann.

Grundsatz bis zur Entscheidung: Ein Abruf mit unentschiedener Nebenwirkung wird **nicht**
ausgeführt; vorhandene lokale Exporte bleiben erhalten (D40). Die konkreten Sperren stehen in
`docs/request-policy.md` §3.5.

## Gesamtprüfung 2026-10-27 (Subagent)

- **Umfang:** jeder Abruf, den `docs/request-policy.md` erlaubt: 45 Abrufe (P1–P13 mit 8
  P5-Typen und 7 AJAX-Funktionen, V1–V3, A1–A4, C1–C5, C7, W1, W2, Y1–Y3), dazu vier
  Querschnittszeilen (N-11 bis N-14). Moodle-Beleg: flacher Klon `MOODLE_405_STABLE`, Stand
  `cae172ee` vom 2026-10-21 (4.5.15+), Zeilen aus diesem Stand. PAUL und ViMP: Recherche und
  geschwärzte Kopien unter `/workspace/panda/.local/agents/har-redacted/`, nur Struktur, keine Werte.
- **Einordnung:** „gedeckt“ heißt D31 (Moodle-interne Ansichts-, Log-, Abschluss-,
  Gelesen-Markierungen), D32, D35, D39, D42, D43 oder AGENTS.md/D25 (Login und Exportformulare
  ausdrücklich erlaubt). „Unbelegt“ heißt: kein Code verfügbar; solche Funde gingen an den
  Nutzer, außer der Abruf gehört zu Login oder Export.
- **Annahme A1:** Die Grundlast jedes Requests (Zugriffsprotokoll, Sitzung mit Ablauf,
  Caches) gilt nicht als dauerhafte Änderung (N-11). Erlaubt nach D44.
- **Entschieden (D44, doppelt bestätigt):** erlaubt N-13, N-14, N-17, N-18 (höchstens ein
  Login-Versuch je Lauf), N-28, N-31, N-45–N-47, N-51 (An- und Abmeldelinks bleiben
  verboten); gesperrt N-27 (Workshop-Seiten).
- **Boost-Union-Prüfung (D44-Auftrag):** N-58, Smart-Menü-Präferenz, erlaubt nach D45.
- **Spec-Review 5 (Codex):** N-25 korrigiert, N-59 (eigener Abgabedatensatz, erlaubt nach D46)
  und N-60 (Gruppendatensatz) ergänzt; N-60 erlaubt nach D47 (leere technische Datensätze).
- **Grundregel D46 (AGENTS.md):** Rein technische Merker und Zwischenspeicher, die PANDA, PAUL
  oder ViMP beim normalen Ansehen einer Seite selbst setzen, sind ohne Einzelrückfrage
  erlaubt. Verboten bleibt, was einer Handlung des Nutzers entspricht oder andere Personen
  betrifft (z. B. N-27). Künftige Funde dieser Art werden nur hier und im Log notiert.

## Funde und Entscheidungen

| # | Abruf | Nebenwirkung (Beleg) | Entscheidung | Grund |
|---|---|---|---|---|
| N-1 | `mod/*/view.php`, Seiten lesen | Ansicht-Event im Log, Abschluss „angesehen“ (`*_view()`, `set_module_viewed`) | erlaubt (D31) | Entsteht beim normalen Lesen im Browser genauso; keine Handlung des Nutzers |
| N-2 | Forum lesen | Beiträge „gelesen“ (Read-Tracking) | erlaubt (D31) | wie N-1 |
| N-3 | `mod/forum/discuss.php` | kann die Präferenz `forum_displaymode` speichern (`discuss.php`, Review 2) | gesperrt; Beiträge per AJAX `mod_forum_get_discussion_posts` | D31 deckt keine Präferenzen; es gibt einen belegten Weg ohne Nebenwirkung |
| N-4 | `mod/forum/view.php` (Diskussionsliste) | Präferenzen nur unter Bedingungen | nur nach lesender Vorprüfung der Präferenzen per AJAX | Spec-Subagent, Policy §3.2 |
| N-5 | PANDA-Login bei abgelaufenem Passwort | Moodle setzt `auth_forcepasswordchange` (`login/index.php` Z. 266). Korrektur 2026-10-27: zweiter Auslöser ist ein Passwort, das die aktuelle Richtlinie verletzt (`passwordpolicycheckonlogin`, `lib/moodlelib.php` Z. 3966–3981); gleiche Präferenz, gleiche Passwortwechsel-Seite | erlaubt, danach sofortiger Abbruch mit Meldung (D35); der zweite Auslöser gilt als derselbe Fall (Annahme, gleiche Wirkung und Reaktion) | Login ist ausdrücklich erlaubt; die Markierung ist Folge eines ohnehin abgelaufenen bzw. ungültigen Passworts |
| N-6 | `mod/quiz/view.php` | gibt einen offenen, abgelaufenen Versuch ab (autosubmit) (`view.php` Z. 84–89, `quiz_attempt::process_finish`) | Tests nur, wenn bewertet und nicht mehr abgebbar (D37). Da „kein offener Versuch“ nicht ohne Testseite belegbar ist: **keine Testseiten** (D42) | Eine Abgabe ist eine Handlung im Namen des Nutzers; der Nutzer wählte die strenge Variante |
| N-7 | `mod/quiz/review.php` bei Vorschauen Lehrender | Review kann Ergebnisse speichern | entfällt (D38: nur Studierendensicht; D42) | — |
| N-8 | `mod/assign/view.php` mit PDF-Feedback | kopiert Stempelbilder in einen Dateibereich (`assignfeedback_editpdf`, `get_widget`) | nach einer Bewertung keine Aufgabenseite mehr; Bewertung und Feedback-Text aus der Bewertungsübersicht (D39) | Erst nach Bewertung möglich; Nutzer wählte B (Verzicht auf korrigiertes PDF und Feedback-Dateien) |
| N-9 | Bewertungsübersicht `grade/report/user/index.php` und `mod/assign/view.php` | berechnen Endnoten neu und speichern sie, wenn der Kurs `needsupdate` trägt (`grade/report/user/index.php` Z. 88; `lib/gradelib.php` Z. 489 f. in `grade_get_grades()`, Z. 479; geprüft vom Orchestrator, Zeilen korrigiert 2026-10-27) | **erlaubt, doppelt bestätigt (D43)**; Grenze aus N-8/D39 bleibt (nach Bewertung keine Aufgabenseite) | Moodle bringt nur sein eigenes Rechenergebnis auf den aktuellen Stand; jeder Notenleser (auch Lehrende) löst es aus. Ohne Erlaubnis fehlen Aufgabentexte, Anhänge, Abgaben und Bewertungen |
| N-10 | `core_course_check_updates` (AJAX) | ohne Filter berechnet der Bereich `gradeitems` neu | nur mit `filter=["configuration"]` bzw. belegten Bereichen | Spec-Subagent, Policy §3.4 |
| N-11 | Grundlast jedes Requests an jeden Host | HTTP-Zugriffsprotokoll; Sitzung mit Ablauf (Moodle `sessions`, PAUL `cnsc`, ViMP-Cookie); Moodle-Caches (MUC), z. B. `course_modinfo` bei Cache-Fehlschlag (`lib/modinfolib.php` Z. 823) | erlaubt (D44, Annahme A1) | Entsteht bei jedem Request, auch beim ausdrücklich erlaubten Login (AGENTS.md); Sitzungen verfallen, Caches sind verwerfbare Kopien ohne fachlichen Zustand |
| N-12 | jeder angemeldete PANDA-Request (`require_login`, auch AJAX über `validate_context`) | `user_accesstime_log()` schreibt `user.lastaccess`, `user.lastip` und `user_lastaccess` (`lib/datalib.php` Z. 1596 ff.; Aufrufe `lib/moodlelib.php` Z. 2437, 2672, 2810; `lib/external/classes/external_api.php` Z. 521) | gedeckt (D31) | Zugriffsprotokoll wie das Log; entsteht beim Lesen im Browser genauso |
| N-13 | Seitenaufbau und Textformatierung auf PANDA mit Nicht-Kern-Plugins: Theme `theme_boost_union`, Filter `filter_cssselector`, `filter_zlw` (Belege `samples/html/`), ggf. Event-Beobachter | **unbelegt**: Code nicht geprüft (Version auf PANDA unbekannt, `filter_zlw` nicht öffentlich auffindbar). **Boost-Union-Prüfung 2026-10-27** (öffentlicher Code, Zweig `MOODLE_405_STABLE`, v4.5-r51, Commit `1189b1f`): Schreibstellen beim Seitenaufbau sind nur MUC-Caches (`flavours/flavourslib.php` Z. 156–225, `classes/smartmenu.php` Z. 728, 1126, `smartmenus/menulib.php` Z. 610–617; A1) und die Präferenz aus N-58. Alle übrigen Schreibstellen liegen in Admin-Einstellungen (`settings*.php`, `set_mobilecss_url`, Snippet-Upload), Event-Beobachtern für Kohorten- und Rollenänderungen (`classes/eventobservers.php` Z. 79, 107) oder hinter `core_user_set_user_preferences` (Infobanner, `lib.php` Z. 1179–1189; verboten). Filter `filter_cssselector`, `filter_zlw` bleiben unbelegt | erlaubt (D44); Smart-Menü-Präferenz: N-58 | Gleiche Wirkung wie im Browser. Ohne Abruf fehlte der ganze PANDA-Teil |
| N-14 | Folgen des Abschlusses „angesehen“ (P5, P6) | `set_module_viewed()` → `internal_set_data()` löst `course_module_completion_updated` aus (`lib/completionlib.php` Z. 781–801, 1300–1311). Beobachter: Badge-Vergabe `$badge->issue()` (`badges/classes/observer.php` Z. 34–61), Kompetenz-Belege bis „abgeschlossen“ (`competency/classes/api.php` Z. 4651–4692), später Kursabschluss per Cron | erlaubt (D44) | Folge der nach D31 erlaubten Markierung; wie im Browser |
| N-15 | P1 GET `login/index.php` | nur Sitzungsdaten (`$SESSION->wantsurl`, Login-Token in der Sitzung; `login/index.php` Z. 43–68, 308–325) | keine Nebenwirkung | nur N-11 |
| N-16 | P2 POST `login/index.php`, Erfolg | Sitzung (`login_user`, `lib/moodlelib.php` Z. 4107), `lastlogin`/`currentlogin`/`lastip` (`update_user_login_times()`, Z. 2966 ff.), Event `user_loggedin`, Hash-Aktualisierung `update_internal_user_password()` (Z. 4012), Profilabgleich bei extern synchronisierter Anmeldung (Z. 4016), `login_unlock_account()` (Z. 4063; `lib/authlib.php` Z. 1089–1091), einmalig `core_message_migrate_data` (Z. 4178); Abgleich der Einschreibungen durch Einschreibe-Plugins (`enrol_check_plugins()`, `lib/classes/session/manager.php` Z. 640) | gedeckt (AGENTS.md/D25: Login erlaubt; Policy §3.1) | Gewöhnliche Buchführung jedes Logins; welches Auth-Plugin PANDA nutzt, ist unbelegt, die Folgen bleiben Teil des Logins |
| N-17 | P2 Login, neue IP | Benachrichtigung „Neue Anmeldung“: Ad-hoc-Task mit Nachricht bzw. Mail an den Nutzer, wenn die IP von der letzten Anmeldung abweicht und das Cookie `MOODLEID1_` fehlt (`lib/moodlelib.php` Z. 4135–4169). Der Lauf hält keine Cookies zwischen Läufen (spec.md §7.1), das Cookie fehlt also immer | erlaubt (D44) | Nachricht an den Nutzer selbst; der Nutzer kann sie in PANDA abschalten |
| N-18 | P2 Login, gescheitert | `login_attempt_failed()`: Präferenz `login_failed_count_since_success`, bei gesetzter Sperrschwelle `login_failed_count`, `login_failed_last` und ab der Schwelle Kontosperre mit Mail (`lib/authlib.php` Z. 967–1060; Aufruf `lib/moodlelib.php` Z. 4074) | erlaubt (D44) mit Regel: höchstens 1 Login-Versuch je Lauf, kein Wiederholen | Vor dem Senden nicht erkennbar; die Regel verhindert gehäufte Fehlversuche und damit die Sperre |
| N-19 | P3 `my/courses.php` | Event `mycourses_viewed` (Z. 106–109); öffentliche Seite `my_get_page(null, MY_PAGE_PUBLIC, …)` ohne Nutzerkopie (Z. 46) | gedeckt (D31) | nur Log |
| N-20 | P4 `course/view.php?id` | `course_view()`: Event `course_viewed` und N-12 (`course/lib.php` Z. 3372–3384). `course_create_sections_if_missing($course, 0)` (Z. 331) schreibt nur, wenn Abschnitt 0 fehlt. Schreibendes nur mit `edit`, `marker`, `switchrole`, `hide`, `show` und `sesskey` (Z. 81–97, 175–223), alle verboten. Abschnitts-Präferenzen nur über AJAX-`stateactions` (`course/format/classes/stateactions.php` Z. 876–945), nicht erlaubt | gedeckt (D31) | nur Log und Zugriffszeit; Abschnitt 0 legt Moodle bei der Kursanlage an |
| N-21 | P5 `mod/resource/view.php` | `resource_view()`: Event und Abschluss (`mod/resource/lib.php` Z. 521–538); 303 nur auf eine vorhandene Datei (`view.php` Z. 68–95) | gedeckt (D31); Folgen N-14 | wie N-1 |
| N-22 | P5 `mod/folder/view.php` | Event und Abschluss (`view.php` Z. 52–64) | gedeckt (D31); Folgen N-14 | wie N-1 |
| N-23 | P5 `mod/page/view.php` | `page_view()` (`mod/page/lib.php` Z. 504–521) | gedeckt (D31); Folgen N-14 | wie N-1 |
| N-24 | P5 `mod/url/view.php` | `url_view()` (`mod/url/lib.php` Z. 347–364) | gedeckt (D31); Folgen N-14 | wie N-1 |
| N-25 | P5 `mod/assign/view.php` | Abschluss (`view.php` Z. 48), Event `submission_status_viewed` (`locallib.php` Z. 6015); Neuberechnung N-9, PDF-Feedback N-8. Korrektur nach Spec-Review 5: `get_assign_feedback_status_renderable()` (Z. 5643 → 5494) ruft `get_user_grade($userid, false)` auf, und das legt trotz `false` beim Versuch `-1` einen Abgabedatensatz an (N-59, N-60) | gedeckt (D31, D39, D43); Abgabedatensatz: N-59 (D46) und N-60 (D47) erlaubt; Folgen N-14 | Die frühere Aussage „nur lesend“ war falsch |
| N-26 | P5 `mod/quiz/view.php` | N-6 | gedeckt (D42): nicht abgerufen | — |
| N-27 | P5 `mod/workshop/view.php` | Jeder Betrachter löst nach Abgabeschluss den automatischen Phasenwechsel aus (`switch_phase()`, `$DB->set_field('workshop', …)`, `view.php` Z. 61–69) und über das Event die geplante Zuteilung der Begutachtungen (`allocation/scheduled/classes/observer.php`, `workshop_viewed`) | gesperrt (D44) | Statusänderung für den ganzen Kurs. Workshop-Seiten werden nie abgerufen; Anleitung und Dateien von Workshops fehlen (im großen Kursbeleg keine) |
| N-28 | P5 `mod/vimp/view.php` | **unbelegt**: Drittanbieter-Plugin, Code nur über das ViMP-Kundenportal; laut Hersteller gibt es eine Abschlussbedingung „Video angesehen“ | erlaubt (D44) | wie im Browser; P5 `vimp` nur mit `id` |
| N-29 | P6 `mod/forum/view.php` | N-2, N-4 (`view.php` Z. 101, 138, 177, 240, 254) | gedeckt (D31) mit Präferenzprüfung (Policy §3.2) | — |
| N-30 | P7 `pluginfile.php`, Komponenten `course`, `mod_folder`, `mod_label` (Intro über `file_pluginfile`), `mod_assign`, `mod_quiz`, `mod_forum`, `mod_workshop`, `question`, `grade`, `assignsubmission_file`, `assignsubmission_onlinetext` | keine gefunden: `file_pluginfile()` (`lib/filelib.php` Z. 4448–5385) und die Callbacks (`folder_pluginfile`, `assign_pluginfile`, `quiz_pluginfile`, `quiz_question_pluginfile` nur `create_from_usage_id`, `forum_pluginfile`, `workshop_pluginfile`, `assignsubmission_*_pluginfile`, `question_pluginfile` in `lib/questionlib.php` Z. 1760–1885) lesen nur; die einzige Schreibstelle betrifft `user`-Bilder (Z. 4810), nicht erlaubt | keine Nebenwirkung | nur N-11, N-12 |
| N-31 | P7 `mod_resource`, `mod_page`, Datei fehlt | Altdaten-Migration: Bei fehlender Datei und aktivem `legacyfiles` kopiert Moodle die Datei aus den Kurs-Altdateien und speichert `legacyfileslast` (`mod/resource/lib.php` Z. 398–407, `mod/page/lib.php` Z. 366–375, `resourcelib_try_file_migration()`) | erlaubt (D44) | Moodle ergänzt nur eine fehlende Kopie aus eigenen Altdateien; nur in aus Moodle 1.9 übernommenen Kursen |
| N-32 | P8 GET `calendar/export.php` | keine gefunden: nur Formular und Seitenblöcke (`export.php` Z. 112–193) | keine Nebenwirkung | nur N-11, N-12 |
| N-33 | P9 POST `calendar/export.php` | `calendar_get_export_token()` berechnet SHA-1 aus Nutzer-ID, Passwort-Hash und Salt und speichert nichts (`calendar/lib.php` Z. 4016–4020; `export.php` Z. 162–178) | gedeckt (AGENTS.md/D25: Exportformular) | kein Token wird erzeugt oder gespeichert |
| N-34 | P10 GET `calendar/export_execute.php` | keine gefunden: `NO_MOODLE_COOKIES`, Token-Prüfung, `set_user()` nur im Speicher (Z. 25, 51–59); Termine über `calendar_get_legacy_events()` (`calendar/lib.php` Z. 3381 ff.); Modul-Callbacks lesen nur (`mod_assign_core_calendar_provide_event_action`, `mod/assign/lib.php` Z. 1562 ff., mit `get_user_submission(…, false)`; `mod_quiz_…`, `mod/quiz/lib.php` Z. 1956 ff.) | keine Nebenwirkung | auch keine Zugriffszeit, weil ohne Sitzung |
| N-35 | P11 `lib/ajax/service.php` (Rahmen) | `validate_context()` → `require_login` (N-12) | gedeckt (D31) | — |
| N-36 | `core_course_get_enrolled_courses_by_timeline_classification` | keine gefunden: Typ `read` (`lib/db/services.php` Z. 728), liest Favoriten und filtert (`course/externallib.php` Z. 3950 ff.). Ergänzung D53, 2026-10-28: `allincludinghidden` ist im Zweig `MOODLE_405_STABLE` ausdrücklich akzeptiert; der Filter `course_filter_courses_by_timeline_classification` (`course/lib.php`) liest die Dashboard-Ausblendungspräferenz nur (Belege: request-policy.md §2.1) | keine Nebenwirkung, auch mit `allincludinghidden` | D53: ausgeblendete Kurse weiter erfassen |
| N-37 | `core_courseformat_get_state` | keine gefunden: Typ `read` (Z. 587–590), `course/format/classes/external/get_state.php` und `output/local/state/*` ohne Schreibstelle; nur Modinfo-Cache (N-11) | keine Nebenwirkung | — |
| N-38 | `core_calendar_get_calendar_monthly_view` | keine gefunden: Typ `read` (Z. 202), `calendar/externallib.php` Z. 1027 ff. → `calendar_get_view()` (`calendar/lib.php` Z. 3445–3602) ohne Schreibstelle; die Filter-Präferenz `calendar_savedflt` setzt nur `calendar_set_event_type_display()`, das keiner dieser Wege aufruft | keine Nebenwirkung | — |
| N-39 | `core_calendar_get_calendar_upcoming_view` | keine gefunden: Typ `read` (Z. 222), `calendar/externallib.php` Z. 1249 ff., derselbe Weg | keine Nebenwirkung | — |
| N-40 | `mod_forum_get_discussion_posts` | keine gefunden: Typ `read` (`mod/forum/db/services.php` Z. 40–46), `mod/forum/externallib.php` Z. 193–263 baut nur den Export und markiert nichts als gelesen | keine Nebenwirkung | — |
| N-41 | `core_user_get_user_preferences` | keine gefunden: Typ `read` (`lib/db/services.php` Z. 1999), `user/externallib.php` Z. 1618 ff. | keine Nebenwirkung | — |
| N-42 | `core_course_check_updates` | N-10; mit `filter=["configuration"]` kein `grade_get_grades()` (`course/lib.php` Z. 4276–4381, Bereich Z. 4326–4328) | gedeckt (D43); Filter bleibt | Der Filter schadet nicht und hält die Antwort klein |
| N-43 | P12 `mod/quiz/review.php` | N-7 | gedeckt (D42): nicht abgerufen | — |
| N-44 | P13 `grade/report/user/index.php?id` | N-9; Log `grade_report_viewed`; `userview` würde `gradereport_user_view_user` setzen (Z. 37–41), verboten; sonst nur `$SESSION` (Z. 117–177) | gedeckt (D43, D31) | — |
| N-45 | V1 ViMP `media/embed` | **unbelegt**: ViMP-Code nicht verfügbar; die Antwort setzt ein ViMP-Cookie (geschwärzte Kopie `/workspace/panda/.local/agents/har-redacted/aswe_lecture1_video.har`, Eintrag 37) | erlaubt (D44) | ViMP-Aufrufzähler und Cookie erlaubt; wie im Browser |
| N-46 | V2 ViMP `media/playercomm?action=mediaview` | **unbelegt**, wahrscheinlich ein Aufrufzähler: Die Embed-Seite sendet ihn beim Laden ohne Auswertung (`jQuery.get` in `$(document).ready`), die Antwort ist nur `<mediainfo>` mit einem Zeichen (dieselbe Kopie, Einträge 37 und 78) | erlaubt (D44) | ViMP-Aufrufzähler und Cookie erlaubt; wie im Browser |
| N-47 | V3 ViMP `getMedium/<key>.mp4` | **unbelegt**: Download-Statistik möglich, Code nicht verfügbar (dieselbe Kopie, Eintrag 79) | erlaubt (D44) | ViMP-Aufrufzähler und Cookie erlaubt; wie im Browser |
| N-48 | A1–A4 PAUL-Login `paul-dsf` (IdentityServer) | **unbelegt** im Detail: IdP-Sitzung, kurzlebiger Autorisierungscode; `RememberLogin=false` verhindert die dauerhafte Anmeldung (`research/paul-und-fristen.md`, Login-Ablauf) | gedeckt (AGENTS.md/D25: Login) | Login ist ausdrücklich erlaubt |
| N-49 | C1 `LOGINCHECK` | setzt `cnsc` (Sitzung), sonst unbelegt (`/workspace/panda/.local/agents/har-redacted/paul_cal_export.har`, Eintrag 1) | gedeckt (AGENTS.md/D25: Login) | Teil des Logins |
| N-50 | C2 `STARTPAGE_DISPATCH`, `MLSSTART` | unbelegt; Startseite nach dem Login, kein Cookie (dieselbe Kopie, Einträge 3 und 7) | gedeckt (AGENTS.md/D25: Login) | Ziel der Login-Weiterleitung |
| N-51 | C3 `EXAMREGISTRATION` | **unbelegt**: CampusNet-Code nicht verfügbar; GET ohne gesetztes Cookie (`/workspace/panda/.local/agents/har-redacted/pruefungsanmeldungen.har`, Eintrag 3); die Seite trägt An- und Abmeldelinks, die nie aufgerufen werden | erlaubt (D44) | Lesende Listenseite. Die An- und Abmeldelinks (`REGEXAM`, `EXAMUNREG`) bleiben verboten |
| N-52 | C4 `SCHEDULER_EXPORT` | unbelegt; Formularseite (`/workspace/panda/.local/agents/har-redacted/paul_cal_export.har`, Eintrag 58) | gedeckt (AGENTS.md/D25: Exportformular) | — |
| N-53 | C5 `SCHEDULER_EXPORT_START` | [V] temporäre Exportdatei auf dem Server, Link je POST (dieselbe Kopie, Eintrag 67) | gedeckt (AGENTS.md/D25: Exportformular) | — |
| N-54 | C7 `filetransfer.exe` | unbelegt, ob die Datei danach gelöscht wird (dieselbe Kopie, Eintrag 83) | gedeckt (AGENTS.md/D25: Teil des Exports) | — |
| N-55 | W1 `www.uni-paderborn.de/zv/3-3/studienorganisation/termine/` | keine gefunden: anonymer GET ohne Cookies und Parameter | keine Nebenwirkung | nur N-11; ohne Identität kein nutzerbezogener Zustand |
| N-56 | W2 `…/studium/paul-info/fristen-und-termine` | wie N-55 | keine Nebenwirkung | wie N-55 |
| N-57 | Y1–Y3 YouTube über `yt-dlp` | keine Markierung „gesehen“: `mark_watched()` sendet Statistik-Pings nur mit der Option `mark_watched` **und** Login oder Cookies (`yt_dlp/extractor/common.py` Z. 3943–3947, Stand `master`; für die feste Version neu prüfen), beides verboten | gedeckt (D32) | ohne Konto kein nutzerbezogener Zustand |
| N-58 | jede PANDA-HTML-Seite nach dem Login mit Hauptnavigation (P3, P4, P5, P6, P8, P13) | Boost-Union-Smart-Menüs (auf PANDA belegt: `theme-boost-union-smartmenu-carousel` in der Navigation aller zwölf Seiten unter `samples/html/`): `primary::export_for_template()` → `smartmenu::build_smartmenu()` → `clear_user_cachepreferencemenu()` setzt bei jedem Seitenaufbau `set_user_preference('theme_boost_union_menu_purgesessioncache', false)` (`classes/output/navigation/primary.php` Z. 116, `classes/smartmenu.php` Z. 1112–1170, `smartmenus/menulib.php` Z. 670–683). Moodle schreibt nur, wenn die Präferenz fehlt oder einen anderen Wert hat (`lib/moodlelib.php` Z. 1532–1552): einmalig beim ersten Seitenaufbau des Kontos und danach nur, wenn ein Beobachter sie wegen geänderter Kohorten oder Rollen auf `true` gesetzt hat | erlaubt (D45; Kategorie D46) | Rein technischer Merker zum Leeren eines Caches, den PANDA beim Ansehen selbst setzt; keine Handlung des Nutzers, betrifft niemand anderen |
| N-59 | P5 `mod/assign/view.php`, Einzelabgabe | `get_user_grade()` (`mod/assign/locallib.php` Z. 3958) ruft bei `$attemptnumber < 0` (Z. 3968–3973) `get_user_submission($userid, true)` auf; fehlt der Datensatz, legt Z. 3853–3887 einen leeren eigenen `assign_submission` mit Status `new` an (Z. 3859, Insert Z. 3887). Kein `assign_grades`, weil `$create = false` | erlaubt (D46) | Technischer Datensatz des Nutzers selbst; entsteht beim normalen Öffnen der Seite im Browser genauso; keine Abgabe |
| N-60 | P5 `mod/assign/view.php`, Gruppenabgabe (`teamsubmission`) | Derselbe Pfad ruft `get_group_submission($userid, 0, true)` auf (Z. 3970–3971); fehlt der Gruppendatensatz, legt Z. 3240–3274 `assign_submission` mit `userid = 0`, `groupid` der Gruppe und Status `new` an | erlaubt (D47) | Leerer technischer Datensatz ohne Inhalt; gilt nach D47 als technisch, auch wenn er der Gruppe gehört. Eine Vorab-Prüfung auf Gruppenabgabe entfällt (sie wäre ohnehin nicht belegbar gewesen: `teamsubmission` liefern nur `mod_assign_get_assignments` ohne `ajax` und Funktionen mit Bewertungsrecht) |
| N-61 | C8 `SCHEDULER` Wochenansicht (Nachtrag 2026-11-16, D559) | **unbelegt**: CampusNet-Code nicht verfügbar. Beobachtung an redigierten Kopien: Der Menülink „Stundenplan“ (Standardansicht volle Woche, `-N0`) ist am 2026-11-08 ohne Besuch, am 2026-11-10 vor dem Besuch (`/workspace/panda/.local/agents/har-redacted/paul_fresh_login_2026-11-10_pseudo.har`, Eintrag 59) und danach (Einträge 78, 90) sowie am 2026-11-16 auf Wochen- und Monatsseite (`samples/live-2026-11-16/paul/`) gleich: keine sichtbar gespeicherte Ansichtswahl. Die Seite trägt das Formular `weekform` (POST „Aktualisieren“), das nie abgeschickt wird | erlaubt (Ansehen, A1; ein etwa gemerkter Ansichtsstand wäre technischer Merker nach D46) | nur der Menülink der C4-Seite, einmal je Lauf, als Einstieg in C9 |
| N-62 | C9 `MONTH` Monatsansicht (Nachtrag 2026-11-16, D559) | **unbelegt** wie N-61; die Seite hat kein Formular; Links auf `COURSEPREP` je Termin werden nie aufgerufen | erlaubt (wie N-61) | nur „Monat“ der C8-Seite und Vor/Zurück der C9-Seiten |

## Nächste Schritte

1. ~~Zweite Bestätigung zu N-9~~: erledigt 2026-10-27 (D43).
2. ~~Gesamtprüfung~~: erledigt 2026-10-27 (N-11 bis N-57), entschieden in D44; Spec und
   Policy sind nachgezogen (Policy §3.5, spec.md §2, §3.2, §9).
3. ~~Nutzerentscheidung zu N-58~~: erledigt (D45), dazu Grundregel D46; Spec und Policy
   nachgezogen.
4. Codex-Review von Spec und Policy, bei „freigabefähig“ Freigabe nach D41.

## Abschluss

Wenn Spec und Policy freigegeben sind, gehen die Entscheidungen samt Gründen nach
`docs/request-policy.md` (Abschnitt Nebenwirkungen). Diese Datei wird dann gelöscht.
