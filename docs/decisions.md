# Entscheidungen

Herkunft aller Einträge: Nutzer, 2026-10-27, sofern nicht anders vermerkt.

| # | Entscheidung | Status |
|---|---|---|
| D1 | Einwegsynchronisierung: PANDA ist die Quelle, lokal wird ihr Stand gespiegelt | entschieden |
| D2 | Änderungen in PANDA überschreiben den lokalen Stand, ohne Verlauf | entschieden |
| D3 | Erfasst werden alle eingeschriebenen Kurse, lokal nach Semester getrennt | entschieden |
| D4 | Aufbewahrung: Kurse der letzten 6 Monate; ältere werden lokal gelöscht. Pro Kurs ist ein Behalten bis Datum `YYYY-MM-DD` möglich | entschieden; was „letzte 6 Monate“ misst, ist offen (F1) |
| D5 | Videos immer mitnehmen, auch solche auf YouTube; als MP4 neu kodiert mit CRF ~27 und ffmpeg-Preset `veryslow` | entschieden; Codec offen (F2) |
| D6 | Laufzeit: Docker und Docker Compose auf dem Server | entschieden |
| D7 | Login: Uni-Zugangsdaten (IMT), Anmeldefeld direkt auf PANDA, keine SSO-Weiterleitung | Beobachtung des Nutzers; Token-Weg folgt aus `research/moodle-api.md` |
| D8 | Abgaben später; die Ablage sieht schon Abgabeordner je Assignment vor | entschieden (D33) |
| D9 | Host ist `panda.uni-paderborn.de` (409 Treffer in `panda.examples/*.html`) | beobachtet (Agent) |
| D10 | `panda.examples/` wird nicht versioniert, weil die Seiten `sesskey`, Name und Nutzer-ID enthalten | entschieden (Agent, folgt aus AGENTS.md) |
| D11 | „Letzte 6 Monate“ meint das aktuelle Semester: es wird behalten, ältere Semester werden gelöscht, außer bei Behalten bis Datum (D4) | entschieden (F1) |
| D12 | Video: x264, CRF 27, preset `veryslow`; Inhalt sind Folien mit Ton, der Ton soll brauchbar bleiben | entschieden (F2); Qualität an einer Beispielvorlesung zu prüfen |
| D13 | Abgaben bleiben erhalten, auch wenn ihr Kurs gelöscht wird | entschieden (F3) |
| D14 | Login: Zugangsdaten werden beim Start (Secret) übergeben; danach Session-Cookie + `sesskey` für die JS-API (`lib/ajax/service.php`); geht die Session verloren, erneut anmelden bzw. neu starten | entschieden (F4); Einschränkung: nur Funktionen mit `ajax => true`, also kein `core_course_get_contents` (`research/moodle-api.md`) |
| D15 | Forum-Ankündigungen („Announcements“) gehören dazu | entschieden (F5) |
| D16 | Mehrere Quellen: PANDA, PAUL (`paul.uni-paderborn.de`) und die Uni-Webseite `https://www.uni-paderborn.de/studium/paul-info/fristen-und-termine`; dazu ein allgemeiner Teil mit Vorlesungszeiten sowie An- und Abmeldephasen (Vorlesungen, Prüfungen; teils unterschiedliche Fristen) | entschieden (Nutzer 2026-10-27) |
| D17 | `*.upb.de` und `*.uni-paderborn.de` leiten aufeinander weiter; kanonisch ist `*.uni-paderborn.de` | Hinweis des Nutzers |
| D18 | HAR-Dateien in `panda.examples/` enthalten Secrets, die der Nutzer nicht sicher zurückziehen kann. Analysiert werden nur geschwärzte Kopien unter `.local/agents/har-redacted/` (`scratch/har_redact.py`, `scratch/har_scan.py`) | entschieden (Orchestrator) |
| D19 | Der PAUL-`filetransfer.exe`-Schlüssel ist am 2026-10-27 versehentlich ungeschwärzt im Chat gelandet (Orchestrator). Laut Nutzer ist die PAUL-Session invalidiert; ob der Link an die Session gebunden ist, klärt `research/paul-und-fristen.md` | Nutzer 2026-10-27; Restrisiko nur, falls der Link dauerhaft gilt |
| D20 | Video-Test bestätigt D12: 3-min-Ausschnitt Lecture 1 (Quelle H.264 1280×800, 1,35 Mbit/s) → x264 CRF 27 veryslow: Video 95 kbit/s (Faktor 14), PSNR 45,3 dB, Folientext optisch gleich; `-tune stillimage` ohne Vorteil; Audio AAC 129 kbit/s wird kopiert. Ein Video von 89 min wird so ~150 MB statt 968 MB | entschieden (F6), Proben in `samples/video/` |
| D21 | Regeln der Fristen-Seite als gepflegte Datei im Repo, einmal je Semester prüfen; Abweichung zu PAUL-Daten: PAUL gilt | entschieden (F7) |
| D22 | PAUL-Stundenplan gehört dazu; Abruf mindestens jeden Sonntag | entschieden (F8) |
| D23 | Git mit Conventional Commits; `panda.examples/` gelöscht, Auszüge geschwärzt unter `har-redacted/` und `samples/` | entschieden (Nutzer 2026-10-27) |
| D24 | Fristen der Prüfungsan- und -abmeldung gibt es nur auf der Fristen-und-Termine-Webseite (Regeln, D21); `EXAMDETAILS` wird nicht gebraucht. PAUL liefert die Prüfungstermine (`EXAMREGISTRATION`) | Nutzer 2026-10-27 |
| D25 | Der Bot macht keine persistierenden Änderungen (An- oder Abmeldung, Abgaben, Beiträge, Einstellungen), außer der Nutzer hat die konkrete Änderung ausdrücklich zweimal bestätigt (AGENTS.md) | entschieden (Nutzer 2026-10-27) |
| D26 | ViMP-Ablauf laut `har-redacted/aswe_lecture1_video.har`: `mod/vimp/view.php` → `videos.uni-paderborn.de/media/embed?key=…` → `media/playercomm?token=…` → `getMedium/<key>.mp4?format&token` (206); eigene Cookies auf `videos.` | beobachtet, Detailanalyse beim Video-Schritt |
| D27 | Vorgehen nach dem AI-native-SDLC-Ansatz (Artikel vom Nutzer, 2026-10-27): Übergaben als Dateien in Git `docs/intent.md` → `docs/spec.md` → `docs/plans/<AP>.md` → Code+Tests (Test zuerst) → Review-Befund → Merge. Der Nutzer gibt Intent und Spec frei und entscheidet über Risiko und Betrieb; Skills als weiche, Hooks als harte Grenzen | provisorisch, wartet auf Freigabe des Zuschnitts |
| D28 | Tests: Fixtures (anonymisiert, versioniert) und Mocks (lokaler HTTP-Server); Live-Tests führt der Nutzer aus, über ein Skript mit geschwärztem Bericht | entschieden (Nutzer 2026-10-27) |
| D29 | Anonymisierte, verkleinerte Fixtures unter `tests/fixtures/` werden committet; die geschwärzten Rohdaten in `.local/` nicht | entschieden (Nutzer 2026-10-27) |
| D30 | Orchestrierung A → B–E parallel → F → G freigegeben | entschieden (Nutzer 2026-10-27), Start nach Intent/Spec |
| D31 | Moodle-interne Ansichts-, Log-, Abschluss- und Gelesen-Markierungen durch reines Lesen gelten nicht als dauerhafte Änderung (Variante A); aktive Handlungen bleiben verboten | entschieden (Nutzer 2026-10-27, Spec-Review 1 Befund 1) |
| D32 | YouTube über yt-dlp erlaubt: nur Lesezugriff ohne Login und ohne Cookies, auch POST an die Player-API, nur YouTube-Hosts | entschieden (Nutzer 2026-10-27, Befund 13) |
| D33 | D8 bestätigt: leere Abgabeordner je Assignment werden jetzt schon angelegt | entschieden (Nutzer 2026-10-27) |
| D34 | Rollen: Hauptagent orchestriert, implementiert nicht; Reviews durch Codex `gpt-6.1-sol` high | entschieden (Nutzer 2026-10-27, AGENTS.md) |
| D35 | Login bei PANDA erlaubt, auch wenn Moodle bei abgelaufenem Passwort dabei `auth_forcepasswordchange` setzt; der Lauf bricht danach sofort ab und meldet „Passwort abgelaufen“ (Variante A) | entschieden (Nutzer 2026-10-27, Spec-Review 3) |
| D36 | Bewertete Übungen und Tests mit exportieren (Bewertung, Feedback, Review der Abgabe bzw. des Versuchs), soweit PANDA sie anzeigt; erledigte, aber unbewertete sind nicht mehr einsehbar | Anforderung Nutzer 2026-10-27, Spec-Ergänzung folgt |
| D37 | Tests: Nur Übersichten von Tests, die bewertet sind und nicht mehr abgegeben werden können, werden angesehen und exportiert (inkl. Review). „Abgelaufen“ reicht nicht, manche Versuche bleiben danach offen. Unbewertete oder noch abgebbare Tests: kein Abruf von `mod/quiz/view.php` | entschieden (Nutzer 2026-10-27, Review 4 Blocker 1) |
| D38 | Nur die Sicht von Studierenden: Kurse mit Lehrenden- oder Tutorrolle werden nicht synchronisiert | entschieden (Nutzer 2026-10-27) |
| D39 | Assignments (Variante B): Die Aufgabenseite wird nur abgerufen, solange die Bewertungsübersicht keine Bewertung zeigt. Danach kommen Bewertung und Feedback-Text nur aus der Bewertungsübersicht. Kein korrigiertes PDF, keine Feedback-Dateien; die eigene Abgabe nur, wenn sie vor der Bewertung erfasst wurde | entschieden (Nutzer 2026-10-27, Review 4 Blocker 2) |
| D40 | Schon exportierte Reviews, Bewertungen und Feedback bleiben lokal, auch wenn PANDA sie später nicht mehr zeigt, bis zur Löschung des Kurses nach §5.4. Abgabekommentare werden vorerst nicht exportiert (O14) | entschieden (Nutzer 2026-10-27, „ok“) |
| D41 | Spec-Freigabe: Urteilt das Codex-Review „freigabefähig“ (ohne Blocker und Major), gilt die Spec als freigegeben, und der jeweils nächste Schritt (Plan AP A, Planreview, Umsetzung über Subagenten) startet ohne erneute Rückfrage | entschieden (Nutzer 2026-10-27) |
| D42 | Tests (E2, Variante C): Keine Testseiten (`quiz/view.php`, `review.php`) abrufen, bis es einen belegten Weg für „kein offener Versuch“ ohne Testseite gibt; Termine der Tests bleiben | entschieden (Nutzer 2026-10-27) |
| D43 | E1: Moodle-Neuberechnung der Endnoten beim Lesen (Bewertungsübersicht, Aufgabenseite) erlauben (Variante A) | entschieden, doppelt bestätigt (Nutzer 2026-10-27: „1A“, dann „Bestätigt“) |
| D44 | Gesamtprüfung Nebenwirkungen (`docs/nebenwirkungen.md`), alles nach Empfehlung: erlaubt sind A1 (Log, Sitzung, Caches), N-13 (Theme und Filter auf PANDA; Boost Union zusätzlich am öffentlichen Code prüfen), N-14 (Folgen von „angesehen“: Badges, Kompetenzen, Kursabschluss), N-17 (Mail „Neue Anmeldung“), N-18 (Fehlversuchszähler; höchstens 1 Login-Versuch je Lauf, kein Wiederholen), N-28/N-45–N-47 (ViMP-Aufrufe inkl. Aufrufzähler und Cookie), N-31 (Altdateien-Nachkopie bei pluginfile), N-51 (PAUL `EXAMREGISTRATION`). Gesperrt: N-27 (Workshop-Seiten) | entschieden, doppelt bestätigt (Nutzer 2026-10-27: „Alles nach Empfehlung“, dann „Bestätigt.“) |
| D45 | N-58: Boost Union darf die technische Präferenz `theme_boost_union_menu_purgesessioncache` setzen (Menü-Cache-Merker) | entschieden, doppelt bestätigt (Nutzer 2026-10-27: „erlauben“, dann „Bestätigt inkl Regel“) |
| D46 | Regel des Nutzers (Änderung von AGENTS.md): Rein technische Merker und Zwischenspeicher, die PANDA, PAUL oder ViMP beim normalen Ansehen einer Seite selbst setzen, sind erlaubt, ohne Einzelrückfrage. Verboten bleibt alles, was einer Handlung des Nutzers entspricht oder andere Personen betrifft. Funde werden in `docs/nebenwirkungen.md` und im Log festgehalten | entschieden (Nutzer 2026-10-27) |
| D47 | N-60: Leere technische Datensätze ohne Inhalt, z. B. `assign_submission` mit Status `new` bei Gruppenaufgaben, gelten als technisch, auch wenn sie der Gruppe gehören. Aufgabenseiten wieder erlaubt (D39 bleibt: nach Bewertung keine Aufgabenseite) | entschieden, doppelt bestätigt (Nutzer 2026-10-27: „A“, dann „Bestätigt.“) |
| D48 | Exit-Code `4`: Lauf nicht startbar, bevor ein Request rausgeht (ungültiger Aufruf, fehlende oder zu kurze Zugangsdaten, nicht vorbereitete oder nicht beschreibbare Verzeichnisse). `argparse`-Fehler mappen auf 4, weil `2` „Löschungen zurückgestellt“ bedeutet | entschieden (Orchestrator 2026-10-27, Plan AP A, Codex-Plan- und Codereview) |
| D49 | Schnittstellen B–E: `semester_von`, Terminmodell und Zusammenführung gehören zu C (`panda_sync.termine`); D und B nutzen sie und bauen nichts nach. C ergänzt den Typ `vorlesungsfrei` (Wunsch von D). B übergibt an C auch die Activity Dates der Aufgabenseiten (Öffnet, Cut-off) | entschieden (Orchestrator 2026-10-27, Abgleich der Pläne) |
| D50 | Medien-Typen `MedienLink`/`MedienErgebnis` gehören zu E (`panda_sync.medien`); B erzeugt sie. HTML-Parser für B und D ist `beautifulsoup4`, kein zweiter Parser | entschieden (Orchestrator 2026-10-27) |
| D51 | Testserver-Routen: jedes AP legt seine Routen in einer eigenen Datei unter `tests/hilfen/` an, damit es keine gemeinsamen Konfliktdateien gibt. Gemeinsame Hilfen erweitert nur, wer zuerst merged; die anderen rebasen | entschieden (Orchestrator 2026-10-27) |
| D52 | Umsetzungsreihenfolge: Welle 1 C ∥ E, Welle 2 B ∥ D (nach C und E). Jede Welle merged nacheinander, die späteren Branches werden rebased | entschieden (Orchestrator 2026-10-27) |
| D53 | Kursliste mit der Klassifikation `allincludinghidden`, damit im Dashboard verborgene Kurse nicht fälschlich als verschwunden gelöscht werden. Policy-Ergänzung, reviewpflichtig (Codex) | entschieden (Orchestrator 2026-10-27, Risiko aus Plan B) |
| D54 | Rolle: Ein Kurs mit **belegter** Lehrenden- oder Tutorrolle wird übersprungen und gemeldet, das ist kein Fehler (Exit 0). Nur eine **unklare** Rolle macht den Kurs unvollständig (Exit 1) | entschieden (Orchestrator 2026-10-27, folgt aus D38) |
| D55 | Abnahme YouTube: E prüft offline gegen einen synthetischen Replay-Mock (inkl. Manifest-Varianten); der Nachweis mit echtem Verkehr (O12) ist Pflicht im Live-Check von F (Log mit Regel-ID je Request). Videos werden als normales MP4 (`+faststart`) geschrieben: ffmpeg schreibt in eine Speicherdatei (memfd, Obergrenze z. B. 2 GiB), danach geprüft auf die Platte (Nutzer 2026-10-27: Vorlesungen ≤ 90 min, ~150 MB); E prüft mit `ffprobe`, F mit einer Abnahme auf den Geräten des Nutzers. Die Secret-Garantie „nichts Ungeprüftes auf die Platte“ meint Schreibzugriffe der Anwendung (Ablage, Logs, `state/`, Temp-Dateien); Auslagern von Arbeitsspeicher (Swap) durch das Betriebssystem ist eine Betriebsfrage auf dem Server | entschieden (Orchestrator 2026-10-27 nach D41, Codex: übernehmbar; Nutzer informiert) |

## Offene Fragen

Keine offen; neue hier mit F9 ff. eintragen.
