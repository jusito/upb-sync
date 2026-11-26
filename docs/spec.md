# Spec: Uni-Stand lokal spiegeln

Status: freigegeben 2026-10-27 (Codex-Review 6, D41); Betriebsdelta D57 umgesetzt, unabhängige Codeabnahme ausstehend; Delta Medien-zweistufig (D58–D63, [Plan](plans/Medien-zweistufig.md)): vom Nutzer freigegeben 2026-11-03 nach unabhängigem Claude-Review (D62, keine offenen Befunde); Delta Betrieb und Diagnose (D64–D67, D72–D74, [Plan](plans/ops-diagnostics.md)): Entwurf 2026-11-03, Freigabe nach D71; Delta Lesbarkeit der Ablage (D69, D81–D93, [Plan](plans/readability.md)): Entwurf 2026-11-04, Freigabe nach D71; Delta Kalender-Sync (D96–D117, [Plan](plans/calendar-sync.md)): Entwurf 2026-11-04, Freigabe nach D71, Intent-Nachtrag vom Nutzer freigegeben 2026-11-04 (D111); Delta Aufbau und Name UPB Sync (D120–D134, [Plan](plans/repo-layout.md)): Entwurf 2026-11-04, Freigabe nach D71, Intent-Nachtrag vom Nutzer freigegeben 2026-11-04 (D134); Delta Test-Reviews und eigene Abgaben (D140–D145, [Plan](plans/quiz-submissions.md)): Entwurf 2026-11-04, Freigabe nach D71, Intent-Nachtrag vom Nutzer freigegeben 2026-11-05 (D153); Delta Nutzerentscheidungen 2026-11-05 (D153–D159, [Plan](plans/user-decisions.md); ersetzt D142, zieht D145 zurück, ersetzt den Medienteil von D143, entfernt Dry-run und memfd): Entwurf 2026-11-05, Freigabe nach D71, Root-Annahme D154 (5) provisorisch, die Annahmen in D155, D156, D158, D159 und D160 vom Nutzer bestätigt (2026-11-06); Delta Betreiberkonfiguration (D170–D176, [Plan](plans/operator-config.md)): Entwurf 2026-11-05, Freigabe nach D71, D170–D172, D174 und D175 vom Nutzer entschieden 2026-11-06 (D210–D215), Intent-Nachtrag vom Nutzer freigegeben 2026-11-06 (D215); Nachtrag Betreiberkonfiguration 2026-11-06 (D210–D217, [Plan](plans/operator-config-addendum-spec.md)): Entwurf 2026-11-06, Freigabe nach D71, Root-Annahmen in D213 (Wegfall der Semesterüberschreibung), D216 und D217 provisorisch; umgesetzt im Paket operator-config (Abschluss im [Plan](plans/operator-config.md)), Codereview ausstehend; Delta Moodle-Abdeckung (D230–D245, [Plan](plans/moodle-coverage.md)): Entwurf 2026-11-06, Freigabe nach D71, Nutzerentscheidungen D230–D233, Root-Annahmen in D230–D232 (Ausformung) und D234–D245 provisorisch; Delta Zeitplan und Dauerbetrieb des Syncs (D190–D195, [Plan](plans/scheduler.md)): Entwurf 2026-11-06, Freigabe nach D71, Nutzerentscheidungen 2026-11-07 (Standard täglich, Halt nach 72 h, Form, PAUL zählt mit, Sperre 12 h), übrige Root-Annahmen in D190–D195 provisorisch; umgesetzt im Paket scheduler (Abschluss im [Plan](plans/scheduler.md)), Codereview ausstehend; Delta Löschsteuerung AP G (D280–D293, [Plan](plans/deletion.md)): Entwurf 2026-11-07, Freigabe nach D71, Ausformung von D172 und D212 sowie Root-Annahmen in D280–D293 provisorisch, D281 (fremde Dateien bleiben) und D293 (Kalender-Bestätigung je Bestand, Folgepaket) provisorisch, empfohlen, Nutzer nachträglich gefragt 2026-11-07; Delta Kalender-Feinschliff (D340–D351, [Plan](plans/calendar-tweaks.md)): Entwurf 2026-11-08, Freigabe nach D71, D340–D345 vom Nutzer entschieden 2026-11-08, D346–D351 provisorisch (Antworten zu F-CT1–F-CT3 provisorisch, empfohlen, Nutzer gefragt 2026-11-08); Delta Gerätesync (D390–D400, [Plan](plans/device-sync.md)): Entwurf 2026-11-08, Freigabe nach D71, D390, D399 (Anforderung) und D400 (GUI-Passwort je Start) vom Nutzer entschieden 2026-11-08, D391–D398 provisorisch; Delta Optionales Uni-VPN für ViMP (D430–D440, [Plan](plans/vpn.md)): Entwurf 2026-11-08, Freigabe nach D71, D430, D431, D434 und D438 vom Nutzer entschieden 2026-11-08 (D431, D434, D438 als Antwort auf F-VPN1–F-VPN3), D432, D433, D435–D437, D439 und D440 provisorisch; Delta PAUL-Stundenplan als Rückfall (D557–D562, [Plan](plans/paul-timetable-fallback.md)): Entwurf 2026-11-16, Freigabe nach D71, D557 vom Nutzer entschieden 2026-11-16, D558–D562 provisorisch; Delta PAUL-Module (D563–D567, [Plan](plans/paul-modules.md)): Entwurf 2026-11-16, Freigabe nach D71, D563 vom Nutzer entschieden 2026-11-16, D564–D567 provisorisch · Grundlage: [intent.md](intent.md), [decisions.md](decisions.md) D1–D47 · Sicherheitsvertrag:
diese Spec und [request-policy.md](request-policy.md) · Details, Tests, Risiken:
[plans/notes-from-spec.md](plans/notes-from-spec.md) · **[V]** = Vermutung, Klärung in §9.

## 1. Überblick

Ein Container (`sync`) läuft per Docker Compose auf einem eigenen Server. Er startet
zeitgesteuert oder von Hand, auch je Quelle (eigener Adapter), und schreibt den Stand in die Ablage.
Ab dem Nachtrag Zeitplan (2026-11-06, D190–D195, §6) läuft er dauerhaft und startet zu jedem Termin aus
`SYNC_SCHEDULE` einen Lauf als eigenen Prozess.
Daneben läuft dauerhaft der netzlose Kodierdienst (`encode-videos`, D58–D60): Er kodiert die vom Sync
unverändert geladenen Videos nacheinander und legt nur die fertige Fassung in die Ablage (§5.2, §6).
Ebenso dauerhaft läuft der Kalenderdienst (`calendar-sync`, D96–D108, Nachtrag 2026-11-04). Er liest die
Terminbestände der Ablage und gleicht einen Kalender auf dem DAV-Server des Nutzers damit ab (§5.5, §6). Er ist
das einzige Teil, das außerhalb der Ablage schreibt, und nur dorthin.
Optional (mit `SYNCTHING_DEVICES`, Nachtrag 2026-11-08, D390–D400, D426) sendet ein eigener Syncthing-Dienst `data/`
an die Geräte des Nutzers, nur lesend (§5.7).
Optional (Zusatzdatei `services/vpn/compose.yaml` über `COMPOSE_FILE`, Nachtrag 2026-11-08, D430–D440) erreicht der
Sync ViMP durch das Uni-VPN; nur ViMP geht durch den Tunnel, alles andere direkt (§6.2).

| Quelle | Inhalt | Takt |
|---|---|---|
| PANDA (Moodle 4.5) | alle eingeschriebenen Kurse: Struktur, Dateien, Videos (MP4, ViMP, verlinktes YouTube), Anweisungen, Termine, Ankündigungen | nach `SYNC_SCHEDULE`, Standard täglich 03:00 (D190) |
| PAUL (CampusNet) | Stundenplan, eigene Prüfungstermine, eigene Module mit Credits (D563) | nach `SYNC_SCHEDULE`, Standard täglich 03:00 (D190) |
| Uni-Web | Semester- und Vorlesungszeiten; Änderungserkennung der Fristen-Seite | nach `SYNC_SCHEDULE`, Standard täglich 03:00 (D190) |
| Fristen-Regeln | An- und Abmeldephasen als gepflegte Datei `services/sync/config/deadline-rules.yaml` (D21) | je Semester von Hand prüfen |
| Ziel: Kalender (CalDAV, Radicale des Nutzers) | alle Termine der Terminbestände, gelesen aus der maßgeblichen Kopie `state/events/<key>.json` von `events.json`/`timetable.json` (§4.1, §5.5) | nach jedem Sync, sonst stündlich |

## 2. Garantien

1. **Nur lesen.** Verboten sind An- und Abmeldung, Abgaben, Beiträge, Einstellungen und
   Präferenzen. Ansichts-, Log-, Abschluss- und Gelesen-Markierungen durch reines Lesen sind
   erlaubt (D31): Der Lauf setzt „angesehen“ und kann Forenbeiträge als gelesen markieren.
   Wo eine Seite Präferenzen oder mehr schreiben könnte, gilt eine belegte Sperr- oder
   Vorab-Prüfung (request-policy.md §3.2, §3.4; hier §3.2). Erlaubt ist auch Moodles
   Neuberechnung der Endnoten beim Lesen (D43). Einzige Ausnahme (D35): Beim Login mit
   abgelaufenem Passwort setzt Moodle `auth_forcepasswordchange`; der Lauf bricht sofort ab
   und meldet „Passwort abgelaufen“ (request-policy.md §3.3). Die Funde der
   Nebenwirkungsprüfung sind entschieden (D44, request-policy.md §3.5): Workshop-Seiten nie,
   höchstens ein Login-Versuch je Lauf. Rein technische Merker und Zwischenspeicher, die die
   Systeme beim normalen Ansehen selbst setzen, sind ohne Einzelrückfrage erlaubt (D46, z. B.
   Boost-Union-Menü-Merker, D45); verboten bleibt, was einer Handlung des Nutzers entspricht
   oder andere Personen betrifft. Leere technische Datensätze ohne Inhalt, etwa ein leerer
   Abgabedatensatz einer Gruppe, gelten als technisch (D47). Solche Funde stehen nur im Log und in der Fundtabelle.
   „Nur lesen“ gilt für alle Quellen. Das einzige System, auf das panda schreibt, ist der Kalender auf dem
   DAV-Server des Nutzers, den der Kalenderdienst anlegt oder übernimmt und ganz abgleicht (D98, §5.5). Mit dem
   Gerätesync (§5.7, D390) sendet zudem der Syncthing-Dienst `data/` an die Geräte in `SYNCTHING_DEVICES`; er spricht
   nie mit einem Uni-System.
2. **Eine Netzwerkgrenze.** Jeder Request, auch aus `yt-dlp`, wird vor dem Senden gegen
   [request-policy.md](request-policy.md) geprüft; Standard ist Ablehnen. Die Policy ist Teil
   des Sicherheitsvertrags, jede Änderung ist reviewpflichtig. `ffmpeg` hat kein Netzwerk;
   ein Unterprozess, dessen Requests sich nicht prüfen lassen, läuft nicht. Sync und Kalenderdienst haben
   disjunkte Regelsätze (request-policy.md §2.7, D108): Der Kalenderdienst sendet nur K1–K6 an den
   konfigurierten DAV-Host, nie an PANDA, PAUL, ViMP, Uni-Web oder YouTube; der Sync sendet nie an den DAV-Host.
   Mit dem optionalen VPN (§6.2, D437) ändern sich die Regelsätze nicht; bei stehendem Tunnel laufen Verbindungen zu den bekannten ViMP-IPv4-Zieladressen durch ihn, sonst direkt (D440). Der Dienst `vpn`
   sendet keine HTTP-Requests und spricht nur OpenVPN mit `vpn.uni-paderborn.de` (UDP 1194).
3. **Secrets** erscheinen nie in Logs, `state/`, Ablage, versionierten Dateien, Fehlermeldungen,
   Dateinamen oder Anwendungskonsolenausgabe, auch nicht kodiert (§7.1). Einzige lokale
   Eingabeausnahme ist die vom Operator gepflegte ignorierte `.env` (§6, D57; Weg in die Container ab D112/D114). Secrets sind: Passwörter, Cookies,
   `sesskey`, `logintoken`, OIDC-Werte, `__RequestVerificationToken`, Export-`authtoken`,
   ViMP-Schlüssel und -Tokens, PAUL-Session-Nummer, `filetransfer.exe`-Links, `DAV_PASSWORD` und der daraus
   gebildete Basic-Wert, ab dem Gerätesync das GUI-Passwort und der API-Schlüssel von Syncthing (D396, D400), ab dem optionalen VPN `VPN_CERTIFICATE` und `VPN_CERTIFICATE_PASSWORD` (D434) (D102; `DAV_SERVER` und `DAV_USER` sind keine Secrets). Ab D114 stehen IMT- und
   DAV-Zugangsdaten als Umgebungsvariablen im jeweiligen Container und sind damit für Docker-Berechtigte über
   `docker inspect` und `/proc/<pid>/environ` sichtbar; das hat der Nutzer akzeptiert. Die Anwendung loggt und
   schreibt keine Werte aus der Umgebung.
4. **Einweg:** Die Quellen gewinnen; lokale Änderungen in `data/` werden zurückgesetzt. Ausgenommen
   sind exportierte Bewertungsdaten, die die Quelle nicht mehr zeigt (§3.2, D40); die eigene Abgabe in
   `my-submission/` ist nicht ausgenommen (Nachtrag 2026-11-05, D154).
   Bei Videos geschieht das zeitversetzt über den Kodierdienst (Vertragsänderung D58, §5.2).
5. **Kein Datenverlust durch unvollständiges Lesen:** Gelöscht wird nur, was in einem
   vollständig gelesenen Bestand fehlt (§5.1). Das gilt auch für den Kalender (§5.5, D106). Regeln je Art,
   Schutz und Bestätigung: §5.6 (Nachtrag 2026-11-07, D280–D292).
6. **Stabile Identität:** Ordner, Dateien und Termine werden über Quell-IDs erkannt, nie über
   Namen, Titel oder Zeitpunkte. Namen in der Ablage tragen keine IDs; die Zuordnung Quell-ID → Pfad
   steht im Manifest unter `state/` (§4, Nachtrag Paket 4). Nur ohne State (Erstlauf, verlorener State)
   gilt der deterministische Name aus §4 als Zuordnung; Dateien ohne State-Eintrag werden dann neu geladen.

## 3. Quellen

- **PANDA:** Login per Moodle-Formular. Kursliste, Struktur und Forenbeiträge kommen per AJAX,
  Texte aus Kurs- und Aktivitätsseiten (§3.2), Dateien aus `pluginfile.php`, Termine aus
  Kalenderexport und Monatsansicht (§5.3). Die Export-URL wird nie gespeichert.
- **PAUL:** OIDC-Login über `paul-dsf`, jeder Lauf frisch, ohne „angemeldet bleiben“.
  Alle PAUL-Requests tragen die Navigations-Header des beobachteten Browsers (`User-Agent`, `Accept`,
  `Accept-Language`, an `paul.uni-paderborn.de` `Referer` nur als Ursprung; request-policy.md §1.8, D520).
  Stundenplan als ICS-Export je Monat; ist der Export eines Monats unbrauchbar, liest der Sync diesen Monat aus der
  Monatsansicht des Stundenplans (C8, C9; D557–D562, Plan [paul-timetable-fallback](plans/paul-timetable-fallback.md)).
  Prüfungen aus `EXAMREGISTRATION` (D44; An- und
  Abmeldelinks nie). Module aus der Modulübersicht `MYMODULES` (Standardansicht, laufendes Semester) und je Modul den
  Moduldetails `MODULEDETAILS` (C10, C11; D563–D567, Plan [paul-modules](plans/paul-modules.md)). `COURSEDETAILS` ist gesperrt, bis O6 geklärt ist; bis dahin gelten für
  LV-Fristen nur die Regeln.
- **YouTube (D32):** nur einzelne Videos, deren Link in PANDA steht; nur lesend, ohne
  Login, Konto und Cookies. Erlaubt sind nur YouTube-Hosts, dazu die Medienserver unter
  `googlevideo.com` (request-policy.md §2.6).
- **Uni-Web:** Semester- und Vorlesungszeiten aus der Termintabelle. Ändert sich die
  Fristen-Seite, steht die Warnung „Regeln prüfen“ im Log.

### 3.1 Fristen-Regeln

Jede Regel hat `id`, Geltungsbereich, Thema und Berechnung. Möglich sind: fester Tag und
Monat; Abstand zu einem Bezugsdatum (Semester- oder Vorlesungsbeginn, Prüfungstermin, andere
Regel); „nächster Werktag“ mit NRW-Feiertagen; feste Daten je Semester. Das Ergebnis ist ein
`zeitpunkt`, wenn die Seite eine Uhrzeit nennt, sonst ein `datum` (§4.3).

Themen sind LV-An- und -Abmeldung, Prüfungsan- und -abmeldung. Sie gelten allgemein, für die
Fakultät KW oder für einzelne Lehreinheiten; die Daten (Stand 2026-10-27) stehen in den
Notizen §7. Abweichungen von WiWi und ZfS sind nicht modelliert.

- **Prüfungsabmeldung bis O11:** Je PAUL-Prüfung mit bekanntem Datum T gilt `datum` T−2
  mit `vorbehalt: stichtag-unklar`, ohne Uhrzeit. Ohne Prüfungsdatum keine Frist.
- **Regel gegen PAUL:** Regeltermine sind `binding: false`. Ein PAUL-Termin zu
  demselben Thema und derselben LV ist maßgeblich und verweist über `bezug` auf die
  Regel. Die Regel bleibt als allgemeiner Termin bestehen. Für Prüfungsfristen gibt es
  keine PAUL-Quelle (D24).
- Berechnet werden das aktuelle Semester und, falls Uni-Web es schon nennt, das nächste.
- **Fakultätsauswahl (Nachtrag 2026-11-08, D342, D349, D351; gilt ab der Umsetzung des [Plans
  calendar-tweaks](plans/calendar-tweaks.md)):** `SYNC_FACULTIES` (§6) wählt `non-kw`, `kw` oder beide. Eine Regel mit
  `scope: faculty-kw` gehört zu `kw`, jede andere (`general`, `teaching-units`) zu `non-kw`. Ein optionales Feld
  `faculties` einer Regel (nicht leere Liste aus `non-kw` und `kw`, ohne Wiederholung) ersetzt diese Zuordnung; die
  Regeldatei bleibt Version 2. `lv-phase-1` und `lv-phase-2` tragen `faculties: [non-kw, kw]`, weil die allgemeinen
  LV-Phasen auch für KW gelten (D351, provisorisch, empfohlen, Nutzer gefragt 2026-11-08). Eine Regel gehört zur Auswahl, wenn eine ihrer
  Fakultäten gewählt ist. Der Lauf berechnet
  weiter alle Regeln (Bezüge zwischen Regeln bleiben gültig) und schreibt nur die Regeltermine der gewählten
  Fakultäten in `general-<sem>`. Ein abgewählter Regeltermin verschwindet wie jeder Termin nach §5.6 (Tombstone,
  Kalender §5.5). Standard `non-kw`; Uni-Web-, PAUL- und PANDA-Termine sind nicht betroffen.

### 3.2 Rolle, Tests und Assignments (D36–D47)

Vorab-Prüfungen laufen über `core_course_check_updates` (AJAX, lesend) und für die Rolle über
die Bewertungsübersicht (Belege in request-policy.md §3.4). Was nicht vor dem Abruf feststeht, wird nicht abgerufen. Vorhandene
Exporte bleiben dann (D40).

- **Rolle (D38):** Synchronisiert werden nur Kurse mit **positiv nachgewiesener**
  Studierendensicht (Weg und Beleg: request-policy.md §3.4 R, Notizen §1). Fehlende
  Lehrenden-Merkmale beweisen nichts. Lehrende oder Tutor ist, wer für ein `quiz` oder
  `assign` die Bereiche `userattempts`, `usergrades` oder `usersubmissions` erhält oder den
  Bearbeiten-Schalter sieht. Ohne positiven Nachweis ist die Rolle unklar. Lehrenden- und
  unklare Kurse werden übersprungen, im Log gemeldet und nie gelöscht.
- **Tests (Nachtrag 2026-11-04, Paket 5: D70, D140–D143; ersetzt D37 und D42 für Reviews):** Die Testseite
  `mod/quiz/view.php` und jede Versuchsseite werden nie abgerufen. Das Review eines eigenen Versuchs lädt der Lauf
  direkt mit `mod/quiz/review.php?attempt=<id>&cmid=<cmid>&showall=1` (P12), auch vor dem Schließtermin. Die
  Versuchs-IDs liefert `core_course_check_updates` desselben Laufs im Bereich `attempts` des Tests, gebunden je
  Test: Eine Warnung zu einem Test überspringt nur diesen (`info`); ein Test ohne Eintrag in der Antwort hat keine
  Versuche (`info`); nur eine ungültige Antwort macht den Kurs unvollständig. Einen Versuchsstatus braucht der Lauf nicht. Ist der Versuch noch offen oder das Review nicht freigegeben, antwortet
  PANDA mit einer Umleitung bzw. im Popup-Modus mit einer Schließseite. Der Umleitung folgt der Lauf nie: kein Review, kein Fehler, vorhandene Reviews bleiben (D40);
  das Log nennt den Grund als Stufe `info` (`attempt_open`, `review_not_allowed`, `redirect`); eine Umleitung auf
  die Login-Seite bleibt `session_lost`. Eine 200-Antwort
  ohne erkennbares Review macht den Kurs unvollständig (`review_unknown`). Je Versuch entsteht `review-<k>.md` im Aktivitätsordner des
  Tests (D143, §4): Zusammenfassung und je Frage Text, eigene Antwort, Punkte, Feedback und richtige Antwort,
  soweit die Seite sie zeigt. Belege: request-policy.md §2.1 P12, §3.1, §3.4 Q.
  **Neu laden nur bei Änderung (Nachtrag 2026-11-05, D155; ersetzt D142):** Was das Review zeigt, hängt von der
  Phase ab (`quiz_attempt_state()`): bis 2 min nach dem Ende des Versuchs (`immediately_after`), danach bis zum
  Schließtermin (`later_while_open`), danach (`after_close`), jeweils mit dem für den Nutzer geltenden
  Schließtermin samt Overrides. Ein P12 geht für einen Versuch nur raus, wenn (a) er keinen Eintrag in
  `manifest.reviews` hat, (b) die Phase jetzt eine andere ist als die gespeicherte, (c) sich in der Bewertungszeile des
  Tests aus P13 dieses Laufs Bewertung, Bereich oder Feedback geändert haben (Digest; Rang, Gewichtung und Beitrag
  zur Kurssumme zählen nicht) oder (d) `review-<k>.md` oder eine Datei in
  `review-<k>/` fehlt oder vom gespeicherten SHA-256 abweicht. Sonst kein Request und damit kein
  `attempt_reviewed`; das Log zählt den Versuch als unverändert (`info`, `comparison=review_unchanged`).
  Grundlagen ohne Request: Schließtermin aus den Aktivitätsdaten der Kursseite dieses Laufs (enthält Overrides);
  fehlt er dort, der Termin `closes` des Tests aus `events.json` (Overrides ungeklärt, O19, O22), sonst kein
  Schließtermin. Ende des Versuchs aus der Zeile „Abgeschlossen“ des zuletzt geladenen Reviews (Profilzeitzone
  Berlin wie §4.3). Zeitbasis ist Moodles Uhr: Antwortzeit ist der Header `Date` der P12-Antwort, die Zeit jetzt die
  lokale Zeit plus den Versatz aus der letzten PANDA-Antwort des Laufs mit `Date`; ohne `Date` gilt die lokale Uhr mit
  einer Marge von 5 min zugunsten der früheren Phase. Die Phase gilt beim Laden als `after_close`, wenn die
  Antwortzeit mindestens 120 s (plus Marge) nach dem angezeigten Schließtermin liegt (60 s Minutengenauigkeit, 60 s,
  weil Moodle die Phase vor der Ausgabe festlegt, `review.php` Z. 69, der `Date`-Header aber erst mit ihr entsteht), als `immediately_after`, wenn
  sie weniger als 180 s (plus Marge) nach der angezeigten Endminute liegt oder das Ende beim ersten Laden unlesbar
  ist, sonst als `later_while_open`. Für die Phase jetzt gelten dieselben Grenzen, ein unlesbares Ende zählt dort
  nicht (Minutengenauigkeit der Anzeige; D155 Annahme ii). Die Phase ist monoton: Der Eintrag speichert den benutzten
  Schließtermin; die Phase sinkt nur, wenn ein in diesem Lauf bekannter Schließtermin später liegt als der gespeicherte
  (dann ohne Marge berechnet, Änderung). Ein fehlender Termin oder die Marge allein senken sie nie. Ein Versuch ohne geladenes Review
  (offen, nicht freigegeben) bleibt neu; seine Umleitung erzeugt keinen Logeintrag in Moodle.
  **Medien (Nachtrag 2026-11-05, D156; ersetzt „nur Links“ aus D143):** Bilder und Dateien des Reviews aus
  `pluginfile.php` lädt der Lauf nach `review-<k>/` (§4), nur über P7 mit der engen Herkunftsregel aus
  request-policy.md §2.1 P7 (Komponente `question` bzw. `mod_quiz/feedback`, gebunden an den Versuch; bei `question`
  nur die Nutzungs-ID und die Slots, die dieselbe Antwort in ihren `div.que`-IDs zeigt). Andere Links, auch Dateien
  von Fragetypen `qtype_*` (D156 b), bleiben Links nach §7.1; YouTube und ViMP starten aus Reviews nie (kein `yt-dlp`, kein V1).
- **Assignments (D39, D43, D47, D461):** `mod/assign/view.php` nur, solange die Bewertungsübersicht (P13) die
  Aufgabe ohne Note zeigt (request-policy.md §3.4 A1); ein `assign_grades`-Datensatz (P11 `grades`, z. B. der
  Platzhalter des PDF-Feedbacks nach der Abgabe) schließt sie nicht aus. Rendert die Seite dann veröffentlichte
  PDF-Anmerkungen ohne Note, darf Moodle Stempeldateien kopieren (hingenommen, D461). Sie legt dabei einen leeren
  Abgabedatensatz an, auch den der Gruppe (erlaubt, D46/D47). Erfasst werden Aufgabe, Anhänge
  und eigene Abgabe (`my-submission/`). Die eigene Abgabe kommt nur aus den Plugin-Feldern der Abgabetabelle,
  Dateien und Online-Text (`my-submission/online-text.md`) jeweils aus der Vollfassung, die schon auf derselben
  Seite steht; Aufgabenanhänge und Abgabekommentare gehören nicht dazu (Nachtrag 2026-11-04, D144). Eine Datei in
  `my-submission/`, die aus keinem Abgabe-Plugin stammt (ein Aufgabenanhang, den ein Build vor D144 dort ablegte),
  entfernt der nächste Lauf, der die Aufgabenseite vollständig liest, vor seinen Downloads aus `data/` (Garantien 4
  und 5; D151). Danach kommen Bewertung und Feedback-Text nur aus der
  Bewertungsübersicht `grade/report/user/index.php?id=<course>` (Bewertung im Manifest, sichtbar in
  `instructions.md` und `grades.md`; Feedback in `feedback.md`, §4), die veraltete Endnoten neu berechnen darf (D43). Kein korrigiertes PDF,
  keine Feedback-Dateien. **Nur Spiegel (Nachtrag 2026-11-05, D154; Vertragsänderung, ersetzt die Sicherung aus
  D145):** Die eigene Abgabe liegt nur in `my-submission/` und folgt den Regeln jeder Datei in `data/` (Garantien 4
  und 5, §5.1, §5.4); eine Kopie außerhalb von `data/` gibt es nicht.
- **Erhalt (D40):** Exportierte Reviews, Bewertungen und Feedback bleiben
  bis zur Kurslöschung nach §5.4, auch wenn PANDA sie nicht mehr zeigt. Eine geänderte
  Quelle überschreibt den Export. Abgabekommentare werden nicht exportiert. Eigene Abgaben fallen nicht unter D40
  (D154).
- **Nebenwirkungen (D44–D46, request-policy.md §3.5):** Workshops werden nicht abgerufen,
  weil der Abruf den Kurs für alle ändern kann; ihre Anleitung und Dateien fehlen.

### 3.3 Moodle-Abdeckung (Nachtrag 2026-11-06, D230–D245; Vertragsänderung)

Grundlage: Recherche `moodle-coverage` (Moodle 4.5, Code `MOODLE_405_STABLE`), Nutzerentscheidungen D230–D233
(„Approved all suggestions“, 2026-11-07), sonst Annahmen des Root (D234–D245, provisorisch). Umsetzung: [Plan
moodle-coverage](plans/moodle-coverage.md).

- **Kursseite und Formate (D235, D236, D240):** Die Kursseite gilt für jedes Format (`body#page-course-view-<format>`).
  Jedes `#module-<id>` auf Kurs- und Abschnittsseiten muss ein cm aus `get_state` sein, auch ein eingeschränktes
  (`uservisible: false`); sonst `structure_deviation`. Fehlen sichtbare cms auf der Kursseite (Layout „ein Abschnitt
  pro Seite“, Fremdformate), lädt der Lauf je betroffenem Abschnitt einmal `course/section.php?id=<sectionid>` und
  nimmt Texte und Datumszeilen von dort. Leitet die Kursseite auf eine Aktivität des Kurses um (Format
  „Einzelaktivität“), gibt es keine Kursseitentexte; der Rollennachweis bleibt P13. Eingeschränkte Aktivitäten erhalten
  keinen Ordner und keine Requests, sondern eine Zeile `- <Name> (gesperrt): <Verfügbarkeitstext>` in der
  Kurs-`instructions.md`. Ein cm ohne eigene Seite (kein `url` in `get_state`, z. B. Ordner „auf Kursseite anzeigen“)
  erhält kein P5; Inhalt und Dateien kommen aus der Kurs- bzw. Abschnittsseite.
- **Aktivitäten:** Gelesen werden `resource`, `folder`, `page`, `url`, `vimp`, `assign` (mit A1), `book` (D243, über
  die Druckansicht, nur die Kapitel, als Beschreibung in `instructions.md`), Test-Reviews (§3.2), das Nachrichtenforum
  und Labels. `resource` und `url` immer mit `redirect=1`, damit jede Anzeige (eingebettet, Frame, Popup) direkt zum Ziel
  führt (D241). Jede andere Aktivität, auch Foren anderer Art (D230) und Wikis (D233), wird nicht abgerufen; ihre
  `instructions.md` trägt den Abschnitt „Hinweis“ mit „<Art>: nicht gespiegelt (nur in PANDA).“ (D244), das Log eine
  Zeile `info` mit `step=activity_unsupported`.
- **Eingebettete Inhalte (D231, D237–D239, D242):** ViMP-Iframes aus Kurs- und Abschnittsseite, Aktivitätsseiten und
  Ankündigungen werden geladen (Quell-ID `vimp/k<16 hex>` aus dem Schlüssel, §5.2); Links auf ViMP-Seiten bleiben
  Beschriftung mit „(ViMP-Video, nur online)“. YouTube auch als `youtube-nocookie.com/embed/<id>` und
  `youtube.com/shorts/<id>`, immer über `watch?v=<id>`; Vimeo und andere Dienste bleiben Links. Audio
  (`<audio>` bzw. Audioendung außerhalb von `<video>`) wird als Datei geladen, nicht kodiert. Dateien aus
  `mod_<x>/intro` und `mod_book/chapter` sind erlaubt; Links auf andere, nicht erlaubte Komponenten bleiben Links ohne
  Download und ohne Fehler (`metric=file_links_not_loaded`). H5P im Text erscheint als „[H5P-Inhalt – nur in PANDA]“.
- **Nie abgerufen** (Nebenwirkung oder Daten Dritter, request-policy §2.1): Wiki-Seiten (Aufrufzähler), Lektionen
  (starten einen Versuch), SCORM-Player, externe Tools (LTI), Chats, `h5p/embed.php`, Seiten mit `action` und `sesskey`.

## 4. Ablage

**Nachtrag 2026-11-04 (Paket 4, D69, D81–D93):** Dieser Abschnitt beschreibt das Layout seit der Umsetzung
von Paket 4. Alte Namen (Layout mit ID-Suffixen) und die Zuordnung alt → neu stehen nur im
[Plan readability](plans/readability.md) §3. Namen in Ablage und `state/` sind englisch (D68),
Beschriftungen in erzeugten Markdown-Dateien deutsch (D89).

```
data/<semester>/                            z. B. WS2026-27, SS2027
  general/events.json  events.md  timetable.json   Semester, Regeln, PAUL-Prüfungen (Lesefassung D91); PAUL-Sitzungen
  general/modules.md                        PAUL-Module und geschätzter Aufwand des laufenden Semesters (D566)
  <kursname>/
    instructions.md  events.json  events.md  grades.md
    announcements/<datum> <titel>.md  [<datum> <titel>/<anhänge>]
    NN <abschnitt>/[NN <unterabschnitt>/]
      NN <aktivität>/  [instructions.md]  <dateien>  [<aktivität>.mp4]
      NN <aktivität>.<endung>               Aktivität mit genau einer Datei, ohne Anweisungen (D217)
        [review-<k>.md  [review-<k>/<dateien>] …]  [feedback.md  my-submission/[online-text.md]]
data/unassigned/<kursname>/                 ohne sichere Semesterzuordnung (§5.4)
logs/  state/                               state/state.json mit Manifest
```

- **Namen** (D81, D83): ohne Quell-ID. Kurse heißen nach ihrem Namen ohne LV-Nummer am Anfang und ohne Sprachzusatz wie
  „(in English)“ am Ende, ersatzweise nach dem Kurznamen (D93); Abschnitte und Aktivitäten `NN <titel>`
  (`NN` = Position), Ankündigungen `<datum> <titel>.md` mit gleichnamigem Anhangordner (Datum der ersten Nachricht, Europe/Berlin), ViMP- und
  YouTube-Videos nach ihrer Aktivität (sonst Abschnitt bzw. Ankündigung) mit Endung `.mp4`. Jedes Segment ist
  auf Windows, Android, Linux und Mac gültig: `<`, `>`, `:`, `"`, `|`, `?`, `*`, `/`, `\` ersetzt oder
  entfernt, keine Windows-reservierten Namen (CON, PRN, AUX, NUL, COM1–9, LPT1–9 und Varianten), kein Punkt oder
  Leerzeichen am Ende, NFC, höchstens 120 Byte. **Pfadlänge (D90):** relativ zu `data/`,
  gezählt in UTF-16-Einheiten, ist jeder Dateipfad höchstens 200, jeder Ordnerpfad höchstens 160 und jedes
  Ordnersegment höchstens 64 Einheiten lang; so bleiben unter Windows (259 je Datei, 247 je Ordner) 58 Einheiten
  für den Syncthing-Ordner auf dem Gerät. Längere Namen kürzt der Lauf von oben nach unten auf Anfang + `~` +
  8 Hex von SHA-256 über den vollen Namen + Endung, mit einer Reserve je tieferer PANDA-Ebene; das Ergebnis hängt
  nur vom eigenen Namen und vom Elternpfad ab. `review-<k>/` nutzt die Reserve für `my-submission/` (D156). Geschwister sind auch ohne Unterscheidung von Groß- und
  Kleinschreibung eindeutig: gleichnamige Elemente mit Quell-ID erhalten ` (2)` … in Reihenfolge der ID, Pfade
  anderer Manifest-Einträge gelten als belegt und werden nie übernommen, gleichnamige
  Downloads das bestehende Quellhash-Suffix `~<8 hex>`. Adapterdateinamen und `announcements/` bleiben im
  Zielordner reserviert. PAUL-Dateinamen kommen nie aus der Quelle. Regeln im Detail: Plan readability §5.
  **Eigene Nummerierung (Nachtrag 2026-11-05, D174; entschieden 2026-11-06, D210; Erkennung erweitert, D216,
  provisorisch):** Elemente, die im selben Elternordner einen Ordner `NN <name>` oder eine flache Datei
  `NN <name>.<endung>` (D217) erhielten (Abschnitte auf Kursebene; Unterabschnitte und Aktivitäten in einem
  Abschnitt), bilden eine Gruppe. Nummeriert ist ein Element, wenn sein bereinigter Name ohne Endung auf
  `\A(?:[A-Za-z]{1,2})?[0-9]{1,3}(?:[ ._\-–]|\Z)` passt (`re.ASCII`: höchstens zwei ASCII-Buchstaben unmittelbar vor
  einer bis drei ASCII-Ziffern, danach Trenner oder Ende; ja: `L1 Intro`, `00 Intro`, `03 TLS`, `W2-Übung`; nein:
  `Lecture 1`, `TLS`, `General`, `ABC1`, `KW 12`; Liste in D216). Auf Kursebene zählt der erste Abschnitt
  (Position 1, Moodles Abschnitt 0) nicht mit, wenn er nicht nummeriert ist. Gibt es mindestens zwei zählende
  Elemente und sind alle nummeriert, heißen alle Elemente der Gruppe ohne `NN ` nur nach ihrem bereinigten Namen
  (flache Dateien mit Endung); sonst gilt `NN <name>`. Kollisionen und Kürzen wie oben. Die Regel
  gilt jeden Lauf neu; ein Wechsel verschiebt die Ordner der Gruppe über das Manifest wie jede Umbenennung (unten).
- **Einzeldatei-Aktivitäten (Nachtrag 2026-11-06, D217, provisorisch):** Eine Aktivität der Art `resource` mit genau
  einem Medienlink in diesem Lauf, der eine PANDA-Datei ist (`pluginfile`, Datei oder Video), und ohne Anweisungen
  (ihre `instructions.md` wäre nach „Lesbare Dateien“ leer, mit den Terminen des gültigen Bestands beim Lesen der
  Kursseite) erhält keinen Ordner, sondern liegt als Datei im Abschnittsordner: Basisname wie ihr Ordner (`NN <name>`
  bzw. ohne `NN` nach der eigenen Nummerierung), dazu die Endung der vorhandenen Datei dieser Quelle, sonst die der
  Quelldatei, bei einem Video `.mp4`. Beispiel:
  `02 Lectures/01 Lecture 1 - Introduction.pdf`. `folder` und alle anderen Arten bleiben Ordner. Eindeutig ist der
  volle Name samt Endung; Zähler ` (2)` vor der Endung; Adapterdateinamen sind im Abschnittsordner belegt; Länge und
  Kürzen wie für Dateien (D90). Bekommt die Aktivität eine zweite Datei oder Anweisungen, wird sie wieder ein Ordner
  (Ausklappen); fallen sie weg, wird sie wieder flach (Einklappen). Beide Wechsel verschieben über Manifest und
  Platzierungsjournal, ohne Neudownload; Teile und Kodieraufträge folgen. Einklappen entfernt danach eine
  `instructions.md` und den leeren Ordner; enthält der Ordner noch anderes, bleibt die Aktivität in diesem Lauf ein
  Ordner (`step=flatten_deferred`), und nichts wird gelöscht. Ausklappen bestimmt den inneren Dateinamen vor dem
  ersten Verschieben so, dass jeder Zwischenpfad die Grenzen aus D90 einhält. Die Medienverarbeitung findet eine
  flache Datei über Abschnittsordner, Quellpfad und Aktivität; zwei flache Aktivitäten mit derselben Quelle haben je
  eine eigene Datei. Legt erst der Download den endgültigen Namen fest (Video → `.mp4`, Kollision), wird dieser
  verbindlich in den Aktivitätseintrag übernommen. Die Entscheidung fällt jeden Lauf neu.
- **Manifest** (D82): Abschnitt `manifest` in `state/state.json`. Er ordnet jede Kurs-, Abschnitts-,
  Aktivitäts- und Ankündigungs-ID ihrem Pfad zu und hält Kurs- und Aktivitätsdaten (Name, Art,
  Link, Abgabestatus) sowie jede Zeile der Bewertungsübersicht mit Werten und Feedback, geschlüsselt über ihre
  Posten-ID ohne Nutzer-ID; nichts davon liegt als Maschinendatei in der Ablage. Ein
  Ordner wird über das Manifest gefunden; bei neuem Namen, neuer Reihenfolge (`NN`), anderem Abschnitt oder
  Semester wird er in `data/` verschoben, nicht neu geladen, und alle Pfade in `state/` werden nachgetragen.
  Eine flache Einzeldatei (D217) hält im Aktivitätseintrag ihren tatsächlichen Dateipfad und `file: true`; sie wird
  wie ein Ordner über das Manifest gefunden und verschoben.
  Videos werden über Ordner und Quellpfad gefunden und bei neuem Namen umbenannt; offene Kodieraufträge folgen.
  Unterabschnitte liegen im Elternabschnitt an der Stelle ihrer Aktivität. Ohne State gilt Garantie 6.
  **Reviews (Nachtrag 2026-11-04, D143):** `manifest.reviews.<attemptid>` hält Kurs, cmid, die Nummer `k` und den
  Pfad von `review-<k>.md`. `k` ist beim ersten Schreiben die Position der Versuchs-ID unter den Versuchs-IDs
  des Tests (aufsteigend, ab 1, sonst die nächste freie Nummer) und ändert sich danach nicht. Die Datei liegt im
  Aktivitätsordner und zieht mit ihm um; ein Eintrag verschwindet nur mit dem Kurs (D40). `review-<k>.md` ist im
  Aktivitätsordner, `online-text.md` in `my-submission/` reserviert; der Name `review__a<attemptid>.md` entfällt.
  **Nachtrag 2026-11-05 (D155, D156):** Der Eintrag hält zusätzlich `phase` (Phase beim letzten Laden),
  `finished` (Ende des Versuchs, UTC, nur wenn lesbar), `close` (beim Laden benutzter Schließtermin, UTC, nur wenn
  bekannt), `grade` (SHA-256 über Bewertung, Bereich und Feedback der
  P13-Zeile des Tests, `null` ohne Zeile) und `sha256` (der geschriebenen `review-<k>.md`). Ein Eintrag ohne diese Felder
  gilt als geändert und wird einmal neu geladen. Neben `review-<k>.md` liegt bei Bedarf der Ordner `review-<k>/`
  mit den Dateien des Reviews (reserviert im Aktivitätsordner); er zieht mit dem Aktivitätsordner um. Seine Dateien
  stehen wie jeder Download in `state/` (SHA-256, Validatoren). Ein neu geladenes Review ersetzt den Inhalt: Dateien,
  die es nicht mehr nennt, entfallen samt State-Eintrag, aber nur, wenn alle seine Dateien in diesem Lauf bestätigt
  sind (Garantie 5); ein leerer Ordner entfällt. Ohne neues Laden bleibt der Ordner unverändert.
- **Lesbare Dateien** (D86): `data/` enthält keine Maschinendateien außer `events.json` und `timetable.json`.
  Eine Aktivität hat höchstens eine `instructions.md` (Titel, Art, Link „In PANDA öffnen“, Fristen aus
  `events.json`, Bewertung, Abgabestatus, Beschreibung ohne PANDA-Bedienelemente wie Abschlussbedingungen). Der
  Kurs hat `instructions.md` (Kursname, Link, Abschnittstexte und Labels), `events.md` (alle Termine aus
  `events.json` als Tabelle; ebenso `general/events.md` ohne Spalte „Aktivität“, D91) und `grades.md` (Bewertungsübersicht P13 als Tabelle, ohne Menütext; jede nicht mehr
  angezeigte Zeile, auch Kategorien, manuelle und berechnete Aspekte, bleibt samt Feedback nach D40). Keine leeren Markdown-Dateien: Leer ist, was nach Entfernen von
  Leerraum und Überschriften nichts enthält; der erzeugte Rahmen (Titel, Art, Link) zählt nicht. Wird eine
  erzeugte Datei leer, entfernt sie ein vollständiger Lauf des Kurses; `feedback.md` bleibt nach D40. Eine
  Zeile, die nur „[Link entfernt]“ enthielte, entfällt (§7.1 bleibt sonst gleich).
  **Nachtrag 2026-11-06 (D235, D243, D244):** Die Kurs-`instructions.md` nennt eingeschränkte Aktivitäten unter
  ihrem Abschnitt (`- <Name> (gesperrt): <Verfügbarkeitstext>`). Die Beschreibung eines Buchs sind seine Kapitel. Eine
  nicht gespiegelte Aktivität hat immer eine `instructions.md` mit dem Abschnitt „Hinweis“; er zählt als Inhalt.
  **Nachtrag 2026-11-16 (D563–D567, provisorisch bis auf D563; Plan [paul-modules](plans/paul-modules.md)):**
  `general/modules.md` des laufenden Semesters schreibt die Quelle PAUL aus Modulübersicht und Moduldetails (C10,
  C11) und den PANDA-Kursen des Semesters im Manifest. Je Kurs: LV-Nummer(n) aus dem Kurznamen, Modul (eindeutig,
  „ohne Modul“ oder „mehrdeutig“), Rolle im Modul (Kurselement, Pflicht/Wahl), Modul-Credits, Dauer und geschätzter
  Wochenaufwand. Rechnung je Modul: Credits × 30 h (Allgemeine Bestimmungen EIM, AM 31.24, § 6 Abs. 2) ÷ Dauer ÷
  Vorlesungswochen; Vorlesungswochen = Montage bis Freitage der Uni-Web-Vorlesungszeit ohne die der vorlesungsfreien
  Zeit innerhalb der Vorlesungszeit, ÷ 5; fehlt eine gültige Vorlesungszeit, fehlt in einem Wintersemester die
  vorlesungsfreie Zeit (Weihnachten) oder ist das Ergebnis ≤ 0, steht der Wochenwert „unbekannt“. Nur Module mit eindeutig zugeordnetem PANDA-Kurs des Semesters bilden die „Teilsumme der
  eindeutig zugeordneten Module“; Kurse ohne oder mit mehrdeutigem Modul und alle übrigen Module stehen einzeln unter
  „Nicht in der Teilsumme“. Die Datei erklärt die Schätzung selbst, hat keinen Zeitstempel und ändert sich nur mit
  ihren Eingaben. Ist der Bereich `paul:modules` unvollständig, bleibt sie unverändert; sonst wird sie immer
  geschrieben, auch ohne PANDA-Kurs des Semesters im Manifest (dann mit Hinweis und allen Modulen unter „Nicht in der
  Teilsumme“). Ein voller Lauf liest PANDA vor PAUL und hat damit die Kurse desselben Laufs. Andere Semester berührt der Lauf nicht; die Semesterlöschung (D288) entfernt sie mit
  `general/`. Keine Maschinendatei, kein State-Abschnitt; Personen (Modulverantwortliche, Lehrende, Name der
  angemeldeten Person) werden nie ausgewertet, gespeichert oder geloggt.
- **Keine Abgabeordner (Nachtrag 2026-11-05, D154; Vertragsänderung, ersetzt D33, D87, D145, D150):** Es gibt
  kein `submissions/`, keine Abgabeordner und keine Kopien. Einen vorhandenen Ordner `submissions/` unter der
  Wurzel liest, ändert und löscht der Lauf nicht; aufräumen kann ihn nur der Nutzer ([Plan
  user-decisions](plans/user-decisions.md) §3.4).
- **Umstellung (D85):** Der erste schreibende Lauf der neuen Version stellt einen Bestand mit State-Version 1 vor
  jedem Request in einem Schritt um: Umbenennen und Verschieben in `data/` und `state/`, Umschreiben der Schlüssel,
  Aufbau des Manifests aus den alten Adapterdateien und Suffixen (Abgabeordner seit D154 nicht mehr). Kein
  Neudownload, SHA-256 und Kodieraufträge bleiben gültig. Ein Journal in `state/` macht die Umstellung
  idempotent und nach Abbruch fortsetzbar. Jeder nicht fortsetzbare Fall endet
  mit Exit 4 (`migration_failed`) vor jedem Request; eine Vorschau per `--dry-run` (`migration_pending`) gibt es
  seit D158 nicht mehr. Neue Dateien tragen Version 2 (`events.json` und `timetable.json` seit D573 Version 3);
  ältere Versionen lesen sie nicht und scheitern vor jedem Schreiben. Kein automatischer Downgrade. Ablauf:
  Plan readability §8.

### 4.1 `events.json` (auch `timetable.json`)

`{"version": 3, "events": [...]}`. Pflichtfelder je Termin: `id` (§4.2), `source` (`panda`, `paul`, `uni-web`,
`rules`), `subsources` (beitragende Teilquellen, z. B. `panda-ics`, `panda-month-view`, `panda-html`,
`panda-assignment-page`, `paul-ics` (PAUL-Sitzungen eines Monats aus dem ICS-Export oder der Monatsansicht, D561),
`paul-exams`, `uni-web`, `rules`), `type` (`submission`, `opens`,
`closes`, `cutoff`, `start`, `exam`, `course-event`, `registration`, `deregistration`, `lecture-period`,
`semester`, `other`, `grading-opens`, `grading-closes`, `lecture-free`), `title` (Anzeigetext, kein Schlüssel),
`time` (§4.3), `binding` (`false` nur bei `rules`), `attribution` (`safe` über IDs oder `open`) und `fetched`
(UTC). Optional sind `caveats` (`cutoff-date-unclear`, `id-provisional`), `scope` (bei Regeln `general`,
`faculty-kw`, `teaching-units`), `location` (Raum laut Quelle, z. B. PAUL `LOCATION`), `course`,
`paul_course_number`, `activity`, `related` und `url` (nur nach §7.1). Unbekannte Felder und andere Versionen als 3
und 2 werden abgelehnt. `events.json` ist die Schnittstelle für den Kalender; `events.md` ist nur eine Lesefassung.
Der Kalenderdienst liest die bytegleiche, maßgebliche Kopie `state/events/<key>.json`, nicht die Datei in `data/`
(§5.5, D101).
Das ganze Schema steht in den Notizen §8 (Namen nach Plan readability §3.5).

**Nachtrag 2026-11-23 (D572, provisorisch; Plan field-fixes-6):** Namen sind Klartext. PANDA liefert sie als HTML
(Moodle `format_string()`, genau eine Ebene): Terminnamen im ICS-Export (`SUMMARY`, Kurszuordnung über `CATEGORIES`)
und in der Monatsansicht, Aktivitäts- und Abschnittsnamen aus `get_state`, Kurz- und Langname aus der Kursliste. Der
Sync dekodiert sie dort, wo sie ankommen, genau einmal (im ICS nach der RFC-5545-Entmaskierung); ein Name, der danach
nur Leerraum wäre, bleibt unverändert. `title`, die Namen im Manifest und alle Ausgaben zeigen daher `&`, nie `&amp;`.
Formatbedingte Maskierung bleibt: RFC 5545 im Kalender, in Markdown-Zellen `\|` und in Zellen und Überschriften `\<`.
Ordnernamen ändern sich nicht. PAUL, Uni-Web und Regeln liefern schon Klartext und bleiben unverändert.
Ebenso der Betreff der Ankündigungen (D574): Titel im Manifest und Überschrift jedes Beitrags sind Klartext, der
Dateiname bleibt.
**Bestand (D573, provisorisch):** Geschrieben wird nur Version 3. Version 2 hält die Titel der Termine mit `source`
`panda` noch als HTML; der gemeinsame Leser (Sync, Löschphase, Kalenderdienst) dekodiert sie beim Lesen genau einmal,
andere Quellen und Felder bleiben. So korrigiert der nächste Lauf auch behaltene Termine (außerhalb des ICS-Fensters,
Titel aus dem Bestand) mit gleichen IDs und ohne Tombstones; der Kalender aktualisiert dieselben Ressourcen per PUT
mit `If-Match`. Ältere Builds lehnen Version 3 ab (Sync `events_inventory_invalid`, im Kalenderdienst ein ungültiger
Bestand, §5.5).

### 4.2 Termin-Identität

| Herkunft | `id` | bis zur Klärung |
|---|---|---|
| PANDA-Kalender (ICS, Monatsansicht) | `panda:event:<eventid>` | – |
| PANDA-Aktivitätsdaten (HTML) | `panda:cm:<cmid>:<type>` | – |
| PAUL-Sitzung | `paul:session:<jjjjmmtt>T<hhmm>-<h>[~<n>]` (D560): lokaler Beginn auf die Minute, `<h>` = erste 16 Hex von SHA-256 über den normalisierten Titel (NFC, Leerraum zu einem Leerzeichen, getrimmt), gleich für ICS-Export und Monatsansicht; Gruppen nach dem Schlüssel ohne Suffix, verschiedene Titel in einer Gruppe → Monat unvollständig (`paul_session_id_collision`), gleiche Titel → `~2`, `~3` … nach genauem Beginn, Ende, Ort (ohne Ort zuerst; Zuordnung zwischen solchen Geschwistern nicht stabil). Die Form `[0-9]{8}T…` ist reserviert und wird streng geprüft; Alt-IDs `paul:session:<UID>` bleiben lesbar, werden nicht mehr erzeugt | ein Monat ersetzt den Monat als Ganzes |
| PAUL-Prüfung | `paul:exam:<prüfungs-id>` | `paul:exam:<LV-Nummer>:<Bezeichnung>` mit `caveats: [id-provisional]`, später einmalige Umschlüsselung (O5) |
| Uni-Web, Regel | `uni-web:<semester>:<zeile>`, `rules:<semester>:<regel-id>[:<prüfungs-id>]` | – |

- ICS und Monatsansicht mit gleicher Event-ID sind ein Termin. `type` und `activity`
  kommen aus den Metadaten der Monatsansicht, nie aus dem Anzeigetext; ohne sie gilt
  `other` mit `attribution: open`. Ein HTML-Datum mit gleicher `cmid` und gleichem `type`
  geht im Event auf; weichen die Zeiten ab, gilt das Event, und das Log warnt.
- Kurs ↔ PAUL-LV ist nur bei einem eindeutigen Treffer der LV-Nummer im Kurznamen eines Kurses im Manifest
  `safe` [V, O7]. Termine werden nie über Titel zugeordnet.
- Die Umstellung (§4) bildet alte IDs einmalig und eindeutig auf diese Formen ab (Plan readability §3.6).

### 4.3 Zeitmodell

| `kind` | Felder | Bedeutung |
|---|---|---|
| `time-point` | `start`, optional `end`: ISO 8601 mit Offset, Europe/Berlin | exakte Zeit |
| `date` | `start`, `end`: `YYYY-MM-DD`, `end` inklusive | ganze Tage |
| `unknown` | kein `start`, `raw_text` Pflicht | z. B. `k.Terminbuchung` |

- Uhrzeiten werden nie ergänzt. `raw_text` hält den Anzeigetext der Quelle.
- UTC (PANDA-ICS) wird mit dem Offset des Zeitpunkts umgerechnet. `CampusNetZeit` gilt als
  Europe/Berlin, wenn die `VTIMEZONE` dessen Regeln beschreibt, sonst Fehler. HTML-Zeiten
  gelten nur bei der Profilzeitzone Berlin, sonst `unknown` und Fehler.
- Zeitumstellung: Eine doppelte Ortszeit bekommt den früheren Offset und `ambiguous: true`,
  eine nicht existierende wird `unknown`. PAUL `00:01-23:59` bleibt wie angegeben (O11).

## 5. Synchronisierung

### 5.1 Vollständigkeit und Löschen

- **Bereiche** sind: die Kursliste, jeder Kurs, jede Termin-Teilquelle in ihrem gelesenen
  Intervall, jeder PAUL-Monat, die Prüfungsliste eines Semesters und die Uni-Web-Tabelle.
- **Vollständig gelesen** ist ein Bereich, wenn alle seine Requests erfolgreich waren, jede
  Seite als ihr Typ erkannt wurde, alle Seiten einer Liste gelesen sind und weder H1 noch
  H4 greift (§7.2).
- Gelöscht wird nur in vollständig gelesenen Bereichen, ohne Zurückstellung nach H2/H3,
  und erst, wenn alle Bereiche gelesen sind (Nachtrag 2026-11-07, D280: in der Löschphase am Laufende, je Bereich, nur
  in Läufen mit `scope: full`; Ausformung und Schutzregel M in §5.6). Sonst bleibt der Bestand. Einen Dry-run gibt es nicht (D158).
- **Robustheit (Nachtrag 2026-11-06, D234, provisorisch):** Ein Element, das der Lauf nicht erkennt (Aktivitätsseite
  samt Dateien, Text der Kurs- oder Abschnittsseite, Datumszeilen einer Aktivität, eingebettetes Medium,
  Ankündigungsforum, Test-Review, Datei), überspringt nur sich selbst: keine Folge-Requests, sein bisheriger Stand in
  `data/` bleibt, eine erzeugte Datei, in die es eingeht, wird in diesem Lauf weder geschrieben noch entfernt (bei
  einer Aktivitäts-`instructions.md` bleibt nur die Beschreibung, wie bei A1). Log je Element `warning`,
  `step=element_skipped`, `error=<Ursache>`, `comparison=<Elementklasse>`. Der Kurs wird mit allen anderen Elementen
  geschrieben, sein Bereich ist unvollständig (Exit 1, kein Löschen); ein übersprungenes Ankündigungsforum macht nur
  `panda:announcements:<id>` unvollständig. Absichtlich nicht gespiegelte Inhalte (§3.3) sind kein solches Element.
  Der ganze Kurs scheitert nur, wenn `get_state` ungültig ist, die Kursseite nicht erkannt wird (außer
  Einzelaktivität) oder ein `#module-<id>` zeigt, das `get_state` nicht kennt, wenn ein Secret im Spiel ist (Schlüssel
  nicht merkbar, Secret in Text, Pfad oder Manifestwert) oder wenn Namen und Pfade des Kurses nicht bildbar sind.
- **Eigene Abgabe (Nachtrag 2026-11-05, D154):** `my-submission/` hat keine eigene Regel. Ihr Bestand ist die
  Abgabetabelle der Aufgabenseite; vollständig gelesen ist er nur, wenn der Lauf diese Seite vollständig gelesen
  hat. Wird die Seite nicht gelesen (nach der Bewertung, A1, D39), bleibt `my-submission/` unverändert; das Log
  nennt den Grund mit `step=assignment_skipped` (Stufe `info`, D460). Nach der Abgabe, aber vor der Bewertung wird
  sie gelesen, auch wenn P11 schon einen `grades`-Datensatz meldet (D461).
  `online-text.md` ist eine erzeugte Datei (§4 Lesbare Dateien): Zeigt die vollständig gelesene Seite keinen
  Online-Text, entfällt sie.
- **Ausstehende Videos (Nachtrag 2026-11-03, D58):** Ein Ziel mit offenem
  Kodierauftrag gilt für Löschen und H2/H3 als vorhanden; die alte Fassung bleibt bis zur Übernahme.
  Ein Link, der einen Auftrag erzeugt oder bestätigt, ist erfolgreich gelesen; offene Aufträge machen
  keinen Bereich unvollständig. Verworfene Aufträge (D63) und ein fehlender Kodierdienst wirken nur über den
  Meldebereich `panda:encoding` (§6). Er ist kein Lesebereich: Er bestimmt Exit-Code und Bericht, hält
  aber kein Löschen auf.
  **Nachtrag 2026-11-10 (D530, provisorisch):** Ein Video mit offenem Auftrag (oder wartendem vollständigem Rohteil)
  wird nicht erneut geladen, solange seine Quelle unverändert ist, ob der Kodierdienst läuft oder nicht. ViMP: gleiche
  Version nach §5.2 im V3-Kopf (starker `ETag`, sonst Größe und `Last-Modified`) bei gleichem Quellpfad und Ziel, ohne
  Body; die wechselnde Zahl in der V3-Query zählt dafür nicht. YouTube: gleiches `itag`, `clen` und `lmt` je Spur
  (D152) bei intakten Rohteilen, ohne Y3-Request. Eine geänderte Version lädt voll und wechselt den Auftrag (§7.1).

### 5.2 Änderungen und Integrität

- **Geändert** ist eine Quelle, wenn ihr `ETag` sich ändert oder, ohne `ETag`, ihre Größe
  oder `Last-Modified`. Dann wird ohne Verlauf ersetzt. Ohne jede Versionsangabe lädt der
  Lauf jedes Mal und ersetzt nur bei geändertem Inhalt.
- Jeder Lauf prüft jede Datei in `data/` per SHA-256 gegen `state/` und stellt geänderte
  oder gelöschte Dateien aus der Quelle wieder her; Videos über einen Kodierauftrag, also erst nach
  dessen Übernahme (D58).
  **Nachtrag 2026-11-05 (D181, provisorisch):** Jede Datei wird je Lauf einmal gelesen und gehasht, im Start-Scan
  vor dem ersten Netzabruf. Spätere Abgleiche im selben Lauf übernehmen das Ergebnis, solange `lstat` (Gerät,
  Inode, Größe, `mtime`, `ctime`) gleich ist und `ctime` beim Lesen mindestens 2 s zurücklag; sonst wird neu gelesen.
- Ein Download setzt nie Teile verschiedener Quellversionen zusammen. Die Datei wird erst
  sichtbar, wenn sie vollständig und geprüft ist. Validatoren gelten nur innerhalb derselben
  Quellressource; Teilzustand und Quellcache dürfen bei einem Quellenwechsel nicht weiterverwendet werden.
- **ViMP-Inhaltsidentität (Nachtrag 2026-10-28):** Beim freigegebenen
  V3-Abruf für `vimp/m<cmid>` gilt allein ein anderer eindeutiger Auth-`token`-Wert nicht als
  Inhaltswechsel. Kurs, cmid, Origin, Medienkey/Pfad, `format` und alle anderen Queryunterschiede
  bleiben gebunden (AP-E §2.4, Nachtrag); gesendete URL, Policy und Secretschutz bleiben gleich.
  Überspringen verlangt weiterhin passende Quellvalidatoren, lokalen SHA-256 und Kodiernachweis.
  Alte URI-Digests dürfen nur über die aktuelle vollständige URI zugeordnet werden; sonst ist
  gegebenenfalls einmaliges Laden/Kodieren nötig, auch bei gleicher Größe und `Last-Modified`.
  **Nachtrag 2026-11-10 (D530, entschieden):** Die V3-Adresse bindet nur noch den Abruf, nicht mehr den Abgleich.
  Ein Video mit gleichem Quellpfad und Ziel gilt nach dem V3-Kopf ohne Body als unverändert, wenn die Version
  die Quelle benennt (starker `ETag` oder Größe und `Last-Modified`) und `ETag`, Größe und `Last-Modified` alle gleich
  sind: eine intakte kodierte Datei, ein offener Auftrag oder genau ein wartendes Rohteil (§5.1). Ein gleicher `ETag`
  überstimmt nie eine andere Größe oder ein anderes `Last-Modified`. Medienkey, `format`, die je Abruf wechselnde Zahl und Kurs der Adresse zählen
  dafür nicht; das ersetzt für den Abgleich die Bindung oben, cmid bleibt über den Quellpfad gebunden, Origin und
  Policy gelten für den Abruf unverändert. Restrisiko (Nutzer akzeptiert): neuer Inhalt bei gleicher Größe und gleichem `Last-Modified` bleibt
  unerkannt bis zur nächsten Versionsänderung. Ohne benennende Version lädt der Lauf weiter jedes Mal.
- **ViMP-Kodierausgabe bei identischen Quellbytes (Nachtrag 2026-10-28):** Nach vollständigem,
  geprüftem V3-Neuabruf oder bewiesenem Quellcache darf eine intakte bestätigte Kodierausgabe
  bei gleichem Originalquell-SHA-256 erhalten bleiben, auch nach einem URI-/Validatorwechsel.
  Dafür trägt der Dateieintrag optional `source_content_sha256`; ohne diesen Nachweis keine neue
  Bytevergleichsausnahme. Nach dem Quellenlesen den lokalen Encoded-SHA-256 erneut prüfen.
  Aktuelle Quellenbindung/Validatoren erst nach allen Guards bestätigen, Zielbytes/mtime erhalten.
  Ressourcenidentitäten und deren Cachegrenzen bleiben streng; ein notwendiger Medienbody bleibt
  ein Download. Legacy-/Reader-/Rollbackgrenzen und Commitreihenfolge: AP-E §2.4, Quellinhaltshash.
- **ViMP aus Texten (Nachtrag 2026-11-06, D237, provisorisch):** Ein ViMP-Video, das nicht die ViMP-Aktivität selbst
  ist (Iframe in Kurs-, Abschnitts- oder Aktivitätsseite oder Ankündigung), hat die Quell-ID `vimp/k<16 hex>`: die
  ersten 16 Hexziffern von SHA-256 über `vimp-key-v1`, ein Nullbyte und den Wert von `key`. Für sie gelten dieselben
  Regeln wie für `vimp/m<cmid>` (Inhaltsidentität, Kodierausgabe oben). Der Schlüssel selbst steht nie in `state/`.
- **Y3-Redirects (Nachtrag 2026-10-28):** Nur nach dem gebundenen
  Redirectnachweis aus request-policy.md §2.6 folgen. Bei Redirects bindet die Quellidentität
  ursprüngliche und terminale URI einschließlich Query; ein Terminalwechsel erlaubt auch bei gleichem
  ETag kein Zusammensetzen von Teilen. Der Einantwort-Fallback verwirft zuvor alle Probe-Bytes
  (Fallback ersetzt durch den YouTube-Stückabruf, Nachtrag 2026-11-03).
- **YouTube-Stückabruf (Nachtrag 2026-11-03, D61; Vertragsänderung):** Jede Spur kommt nach einem
  Kopf-Request `bytes=0-0` in Range-Stücken zu höchstens 10 MiB, streng nacheinander; nie sind zwei
  Y3-Antworten zugleich offen. Der Einantwort-Fallback entfällt. Ohne starken `ETag` gelten Stücke als
  dieselbe Quellversion, wenn alle an dieselbe signierte Spur-URI desselben `yt-dlp`-Aufrufs gehen, auf
  demselben Redirect-Ziel enden, `Content-Range` exakt den angefragten Bereich mit der `filesize` der
  Extraktion als Gesamtgröße nennt, `Content-Encoding` identity ist und `ETag` und `Last-Modified` des
  Kopfs gleich bleiben; sonst wird die Spur verworfen. Das ersetzt für Y3 die Bindung über einen starken
  `ETag` durch die Bindung an die signierte URI; dass diese im Aufruf dieselben Bytes liefert, ist eine
  Annahme (O20). Requests je Spur: 1 + ⌈Größe / 10 MiB⌉ statt bisher 2 ohne starken `ETag`, nur an
  `*.googlevideo.com`.
  Spuren werden weiter nicht über Läufe fortgesetzt.
- **YouTube-Quellinhalt (Nachtrag 2026-11-03, D61):** Wie ViMP trägt ein bestätigtes YouTube-Video
  `source_content_sha256`, gebildet über alle Spuren. Ergibt ein Neuabruf dieselben Rohbytes, entfällt die
  Kodierung; der Medienabruf bleibt, weil die signierte URI in der Identität steht.
- **YouTube ohne Medienabruf (Nachtrag 2026-11-05, D152; Vertragsänderung):** Jede Spur eines
  bestätigten Videos trägt `content_key`, SHA-256 über Quellpfad, `itag`, `clen` und `lmt` der signierten
  Spur-URL (nur der Digest wird gespeichert). Liefert ein späterer `yt-dlp`-Aufruf je Spur dieselbe
  `format_id` und denselben `content_key` und ist die Zieldatei intakt, gilt das Video ohne Y3-Request als
  unverändert und loggt einmal `step=youtube_unchanged` (`info`, nur `ids`). Fehlt einer der drei Werte, kommt er mehrfach vor oder weicht er ab, gilt der Stückabruf
  oben unverändert. Annahme: gleiche drei Werte heißen gleiche Bytes (ohne offizielle Doku, F10).
- Videos werden als H.264 gespeichert, CRF 27, Preset nach `VIDEO_PRESET` (Standard `veryslow`, D64), Audio AAC (D12, D20),
  maximal 1280×720 ohne Hochskalieren, mit erhaltenem Seitenverhältnis und geraden Encodermaßen
  (Nutzer: „720p als Zielgrenze“, 2026-10-27, D56), im Container
  MP4 mit `faststart`. Kodiert wird nur im Kodierdienst (D58). **Nachtrag 2026-11-05 (D159; Vertragsänderung zu
  D55):** `ffmpeg` schreibt in eine temporäre Datei unter `state/`, nie unter `data/` (Nutzer: „Nur halt außerhalb
  des sync folders“); es erhält wie bisher nur einen offenen Dateideskriptor. Eine Größengrenze gibt es nicht mehr,
  die Zeitgrenze bleibt. Der Inhalt wird als MP4 geprüft; die Registerprüfung dieser Ausgabe entfällt
  (Vertragsänderung D58, §7.1). Erst die Übernahme berührt `data/`, auf demselben Weg wie jeder Download aus
  `state/parts/`: Kopie in eine verborgene Datei `.tmp-<8 hex>` im Zielordner, `fsync`, Umbenennen auf den
  Zielnamen. Kein Umbenennen von `state/` nach `data/` (eigene Volumes). Die temporäre Datei unter `state/`
  entfällt nach jedem Auftrag; Reste nach Absturz oder Signal entfernt der Dienst beim Start. Voller Platz unter
  `state/` ist ein I/O-Fehler mit Abstand (`storage_write_error`, `comparison=state_full`), kein Kodierfehler; abweichend
  von D63 zählt er nicht zu den drei Fehlschlägen und verwirft nie (D159). Befund: Während des Kopierens
  liegt die verborgene Datei `.tmp-<8 hex>` sichtbar in `data/`; das gilt für jede Datei, die der Sync oder der
  Kodierdienst nach `data/` schreibt. Das Betriebshandbuch `docs/operations.md` empfiehlt deshalb im Syncthing-Ordner die `.stignore`-Zeile
  `(?d).tmp-*` (mit dem Gerätesync legt `syncthing-init` sie beim ersten Einrichten an, §5.7, D393); Reste `.tmp-<8 hex>` eines abgebrochenen Schreibens (Kill, Stromausfall) löscht der Sync zu Beginn
  jedes Laufs unter der Ablagesperre, nur an Pfaden, die das Journal `state/temp-journal/` vor dem Anlegen eingetragen
  hat, und nur reguläre Dateien (kein Ordner, kein Symlink); eine Datei ohne Eintrag bleibt (D159 (3), (7)).
  Die Integrität wird an der kodierten Datei geprüft, Änderungen an der Quellversion
  erkannt. Ein unveränderter Quellvalidator ersetzt keinen fehlenden Kodiernachweis, auch wenn eine
  vorhandene rohe Datei erst später als Video erkannt wird. Audio wird nur kopiert, wenn alle ausgegebenen Tonspuren nachweislich AAC sind;
  andernfalls werden sie in AAC mit 128 kbit/s umgewandelt.
- **Zweistufige Medienverarbeitung (Nachtrag 2026-11-03, D58–D60):** Der Sync lädt jedes neue oder
  geänderte Video nur unverändert nach `state/parts/`, geprüft wie jede Teildatei, und speichert erst
  danach einen dauerhaften Kodierauftrag; er startet nie `ffmpeg`. `data/` erhält nie eine Rohfassung;
  eine vorhandene alte Fassung bleibt, bis der Kodierdienst die neue übernimmt. Der Dienst kodiert
  höchstens ein Video zugleich. Er übernimmt nur, wenn Auftrag und SHA-256 der Rohquelle unter der
  Ablagesperre noch gelten, sonst verwirft er die Ausgabe. Rohdateien eines gespeicherten Auftrags werden
  weder verändert noch gelöscht, solange er auf sie verweist. Kodierung nach allen Downloads im Lauf
  (bisher AP-E E-5) entfällt. Nach einem Kodierfehler verwirft der Dienst Auftrag und Rohdateien; die alte
  Fassung bleibt, und der nächste Sync lädt das Original neu (D63). State, Sperren, Fehlerklassen:
  [Plan Medien-zweistufig](plans/Medien-zweistufig.md) §4–§7.
  **Audio (Nachtrag 2026-11-06, D239, provisorisch):** Eingebettetes Audio (`<audio>`, oder Audioendung nach der
  Moodle-Gruppe `audio` außerhalb von `<video>`) ist kein Video: Es wird als normale Datei unverändert geladen, ohne
  Kodierauftrag.
- **Kodier-Settings (Nachtrag 2026-11-03, D64; Vertragsänderung zu D12):** `VIDEO_PRESET` (`veryslow` oder
  `medium`) wählt das x264-Preset, `VIDEO_THREADS` (`auto` oder `1`) die Threads; `1` begrenzt Dekoder,
  Filter und Encoder auf je einen Thread. Ohne Wert gelten `veryslow` und `auto`, also der bisherige
  Aufruf. Der Kodierdienst liest beide beim Start; sie gelten für jede danach begonnene Kodierung.
  Der Kodiernachweis (`encoded`, `source_content_sha256`) enthält keine Kodiereinstellung: Ein Wechsel kodiert
  vorhandene Videos nicht neu, der Quellinhalt-Skip (E2, E8) bleibt unverändert. Offene Aufträge und ein
  durch den Neustart abgebrochener Versuch werden mit dem neuen Wert kodiert. Die Ablage kann daher
  Videos beider Presets enthalten. CRF, 720p-Grenze, Audioregel und `faststart` bleiben fest.

### 5.3 Termine: Abdeckung

- `state/` führt je Teilquelle getrennt die **Abrufzeit** und das **abgedeckte
  Ereignisintervall**. Das PANDA-ICS (`preset_what=all` bis O1) deckt −5 bis +365 Tage ab.
- Die PANDA-Monatsansicht liest jeder Lauf ab dem Monat der letzten erfolgreichen
  Abrufzeit (Erstlauf: Beginn des aktuellen Semesters) bis zum Monat am Ende des
  ICS-Fensters, etwa 13 Monate in einem Batch. So werden angebrochene Monate erneut
  gelesen, und jedes ICS-Event bekommt seine Metadaten.
- PANDA-HTML deckt alle Aktivitätsdaten der Kursseite ab, ohne Zeitfenster.
- Ein Termin wird nur gelöscht, wenn sein Zeitpunkt in einem Intervall liegt, das dieser
  Lauf vollständig gelesen hat, und keine Teilquelle ihn dort liefert. Fällt er nur aus
  dem ICS-Fenster, wird er nicht gelöscht.
- PAUL: Jeder Lauf exportiert die Monate vom aktuellen bis zum Semesterende, und jeder
  ersetzt den lokalen Monat; vergangene Monate bleiben bis zur Semesterlöschung. Prüfungen
  kommen für das aktuelle und jedes angebotene spätere Semester.
- Semestergrenzen kommen aus Uni-Web, sonst gilt WS = Oktober bis März, SS = April bis September.

### 5.4 Semester und Aufbewahrung

**Zuordnung** in dieser Reihenfolge (eine Datei `config/kurse.yaml` gibt es nicht, D213): Semesterkürzel im
Kurznamen (beobachtet `.WS2627`; Form für das SS offen, O7) → `startdate` in einem bekannten
Semester. Ohne Treffer kommt der Kurs nach `unassigned/`. Die Zuordnung wird jeden Lauf neu
bestimmt; ändert sie sich, wird der Ordner verschoben.

**Entscheidung je Kurs.** Die erste zutreffende Zeile gilt; sie gilt auch für `my-submission/` (D154).

| # | Bedingung | Ergebnis |
|---|---|---|
| 1 | Kursliste dieses Laufs unvollständig | nichts löschen; bekannte Kurse wie bisher |
| 1a | Lehrenden- oder Tutorrolle, oder Rolle unklar (§3.2) | nicht synchronisieren, nicht löschen; Meldung im Log |
| 2 | entfällt (Nachtrag 2026-11-06, D213: keine Ausnahme je Kurs per Datum; Nummern der Zeilen bleiben) | — |
| 3 | in der Kursliste als `inprogress` | synchronisieren, nicht löschen |
| 4 | in der Kursliste, Semester im Fenster (D170) oder später, oder Zusatzkurs (D171) | synchronisieren |
| 5 | in `unassigned/` | synchronisieren, solange er in der Kursliste steht; nie automatisch löschen |
| 6 | sicher einem Semester vor dem Fenster zugeordnet und kein Zusatzkurs, oder aus der Kursliste verschwunden | nicht mehr abrufen; in `data/` löschen, ohne Rückfrage (D172, D212) |

Nachtrag 2026-11-07 (D287, D288, provisorisch): Zeile 6 löscht nur ein Lauf mit `scope: full` nach vollständiger
Kursliste mit Basis, mit dem Fensterschutz aus §5.6; `inprogress` gilt nur aus der Kursliste dieses Laufs; mit dem letzten Kurs eines Semesters vor dem Fenster entfällt auch dessen
allgemeiner Teil. Zeile 5 gilt auch für einen Kurs, der aus der Kursliste verschwindet.

### 5.5 Kalender (Nachtrag 2026-11-04, D96–D108; Vertragsänderung zu Garantie 1 und 2)

Gilt ab der Umsetzung des [Plans calendar-sync](plans/calendar-sync.md). Namen nach Paket 4.

- **Ziel und Inhalt (D98, D99):** genau ein Kalender `<calendar-home-set>upb-sync/` (Name nach D128, D147) auf dem DAV-Server aus
  `DAV_SERVER`. Er enthält je Termin aller gültigen Bestände `course-<id>`, `general-<sem>` und `timetable-<sem>`
  eine Ressource mit einem `VEVENT` (ab der Umsetzung des Plans calendar-tweaks null bis zwei, Nachtrag
  „Darstellung je Art“ unten). Termine mit `time.kind = unknown` entfallen. Der Kalender gehört ganz panda:
  Jede andere Ressource darin wird gelöscht, nur nach den Regeln unten. Andere Collections des Kontos bleiben
  unberührt. Ab der Umsetzung des Plans calendar-confirmation kommt die Aufgabenliste `upb-sync-tasks/` hinzu
  (Nachtrag „Aufgabenliste“ unten); für sie gilt dasselbe.
- **Finden (D103):** `current-user-principal` auf `DAV_SERVER`, ersatzweise `/.well-known/caldav`, dann
  `calendar-home-set` (RFC 6764, 5397, 4791). Fehlt der Kalender, legt MKCALENDAR ihn an; ist er ein Kalender, wird
  er übernommen. Sonst endet die Runde mit Fehler, ohne Schreiben.
- **Abbildung (D104):** Ressourcenname und UID aus `sha256` über Bestandsschlüssel und Termin-ID (stabil nach
  Garantie 6). `time-point` mit `TZID=Europe/Berlin` und fester `VTIMEZONE`; eine mehrdeutige Ortszeit meint wie in
  §4.3 das erste Auftreten (RFC 5545 §3.3.5). `date` ganztägig mit `DTEND` = `end` + 1 Tag. Text nur aus `title`,
  `location`, `url` und Namen und Links aus dem Manifest, also aus Feldern, die der Sync unter dem Register und mit
  der Linkregel aus §7.1 geschrieben hat, dazu feste deutsche Beschriftungen. Links nur kanonisch nach §7.1. Ab der
  Umsetzung des Plans calendar-tweaks gelten für `DTEND`, `TRANSP` und Ganztägigkeit die Regeln des Nachtrags
  „Darstellung je Art“ unten.
- **Abgleich (D105):** Liste per PROPFIND `Depth: 1` mit `getetag`; Anlegen mit `If-None-Match: *`, Ändern und
  Löschen nur mit `If-Match` des Listen-ETags; 412 führt zu einer neuen Runde. Gleicher Inhalt → kein Request.
- **Vollständigkeit (D106; die Unterpunkte zu Exit 0, Zurückstellung und Bestätigung gelten nur bis zur Umsetzung
  des [Plans calendar-confirmation](plans/calendar-confirmation.md), danach gilt „Löschen nach Tombstones“ unten):**
  Ein Termin verschwindet aus einem Bestand nur nach vollständigem Lesen seiner
  Intervalle (§5.3). Der Dienst übernimmt diese Entscheidung und braucht keine eigene Bereichsmarke. Zusätzlich
  gilt:
  - Eigene Ressourcen erkennt er am Namen (`<32 hex>.ics`), auch ohne seinen Dienststand.
  - Der Sync vermerkt in `runs` je Lauf den Umfang `scope` (D117): `full` ohne Quellen- und Kursauswahl, sonst `partial`;
    ein Eintrag ohne `scope` gilt als `partial`.
  - Ohne Lauf mit Exit 0 und `scope: full` in `runs` löscht er nichts (Erstlauf, verlorener State, nur Pilot- oder
    Einzelquellenläufe). Ein Pilot gibt also auch im Kalender keine Löschung frei (§6).
  - Ist `state.json` nicht verfügbar oder in Umstellung, gibt es keine Runde.
  - Ist ein Bestand ungültig, löscht er nichts.
  - Bricht der eigene Bestand um ≥ 50 % und ≥ 3 ein, fehlt ein Bestand oder ist er leer, oder ist die Soll-Menge
    leer, wird die Löschung zurückgestellt (wie H2/H3). Ausgeführt wird sie erst, wenn danach ein Lauf mit Exit 0 und
    `scope: full` in `runs` steht und die Bedingung weiter besteht.
  - Scheitern > 10 % der Schreib-Requests einer Runde (mindestens 3), endet die Runde (wie H4).
- **Stand:** Der Schnappschuss (`state.json` und `state/events/*.json`) wird nur unter der Ablagesperre gelesen. Die
  Sperre wird vor jedem DAV-Request freigegeben; ein Sync wartet also nie auf den DAV-Server. Der Dienst schreibt
  nur `state/calendar-sync.json` (Allowlist, eigene Sperre `state/.calendar-sync.lock`), nie `state.json` oder
  `data/`.
- **Fehlercodes (D107):** elf Codes der Gruppe „Kalender“ in §7.3.
- **Bewusst entfernte Bestände (Nachtrag 2026-11-07, D289, provisorisch; gilt ab der Umsetzung des [Plans
  deletion](plans/deletion.md)):** Fehlt ein Bestand, dessen Schlüssel in `state.json` unter `retired_stores` steht
  (§5.6), löscht der Dienst dessen eigene Ressourcen ohne Zurückstellung wegen des fehlenden Bestands; sie zählen nicht
  für den Einbruch um ≥ 50 %. Die Regel „ohne Lauf mit Exit 0 und `scope: full` keine Löschung“, die Regeln zu
  ungültigem Bestand und Schreibfehlern sowie `If-Match` gelten unverändert. Fehlt das Feld, ist es leer. Ab der
  Umsetzung des Plans calendar-confirmation gilt die Löschung ohne Zurückstellung unverändert, die übrigen Regeln
  ersetzt „Löschen nach Tombstones“.
- **Löschen nach Tombstones (Nachtrag 2026-11-07, D310, D311 entschieden, D326, D327, D328 provisorisch nach der
  Entscheidung des Root in Review-Runde 3; gilt ab der Umsetzung des [Plans
  calendar-confirmation](plans/calendar-confirmation.md); ersetzt die Regeln zu Exit 0, Einbruch, fehlendem und leerem
  Bestand oben):** Nutzer: „nur wenn klar ist das die Termine korrekt extrahiert wurden sollten sie auch lokal
  aktualisiert werden“ und „soll synchronisieren, nicht clever sein“ (über Root). Der Kalender leitet Löschungen nicht
  mehr aus dem Unterschied zwischen Kalender und Bestand ab; er führt die Löschungen aus, die der Sync ausdrücklich
  vorgenommen hat.
  - **Tombstones:** Entfernt der Sync eine Termin-ID aus einem Bestand, gleich aus welchem Grund (Löschung nach §5.6,
    Ersetzung `panda:cm:…` → `panda:event:…`, Umzug in einen anderen Bestand, Ersatz eines PAUL-Monats), vermerkt er
    in `state/event-tombstones.json` einen Tombstone (Bestand, ID, UTC-Zeitpunkt, Aktivität, Typ). Reihenfolge je
    Schreiben eines Bestands (Review-Runde 4, CCS-R5): erst die Tombstones der IDs entfernen, die er wieder schreibt,
    bzw. alle Tombstones des Bestands verwerfen, wenn es keine gültige State-Kopie als Vorgänger gibt (Neuaufbau nach
    Verlust, Pilot auf leerem State, neuer Bestand); dann die Bestandsdateien; dann die neuen Tombstones. Ein Abbruch
    hinterlässt so höchstens einen fehlenden, nie einen veralteten Tombstone. Nach 90 Tagen entfallen Tombstones,
    höchstens 20 000. Alle regulären Schreibwege laufen über einen Schreiber; die einmalige Umstellung Version 1 → 2
    schreibt Bestände ohne Tombstones und entfernt vorher eine vorhandene Tombstone-Datei. `events.json` ändert sich
    nicht.
  - **Löschen:** Der Dienst löscht eine eigene Ressource nur, (1) wenn ein Tombstone sie nennt (Name aus Bestand und
    ID bzw. cmid berechnet, D104), der Bestand vorhanden und gültig ist und die ID nicht (wieder) in ihm steht; (2) wenn
    ihr Bestand fehlt und in `retired_stores` steht (D289); (3) wenn ihr Termin noch im Bestand steht, aber keine
    Ressource mehr ergibt (z. B. Zeitpunkt `unknown`; nur Termine). Fremde Ressourcen löscht er wie bisher (D98;
    Frage F-CC5). Jede andere eigene Ressource, die nicht Soll ist, bleibt stehen und wird nur gezählt
    (`items_orphaned`); das gilt nach Verlust von `state/` oder eines Bestands, nach einem teilweisen Neuaufbau, nach
    Verlust des Dienststands für bewusst entfernte Bestände und für Termine, die der Sync vor dem Update entfernt hat.
    Der Operator kann solche Reste von Hand löschen. Ein ungültiger Bestand bleibt unverändert (die Runde ist
    unvollständig), andere Bestände laufen weiter; eine ungültige Tombstone-Datei setzt nur (1) aus. Der Exit-Code
    spielt keine Rolle.
  - Anlegen und Ändern laufen für jeden gültigen Bestand in jeder Runde.
  - Es entfallen: die eigene Zurückstellung bei einem Einbruch um ≥ 50 % (der Sync schützt jeden Bestand mit M, H2,
    H3, §5.6), die Zurückstellung bei fehlendem oder leerem Bestand und leerer Soll-Menge, die Bestätigung über einen
    späteren Lauf mit Exit 0 und jedes Löschen eigener Ressourcen ohne Tombstone. Unverändert: kein Abgleich ohne verfügbares `state.json`, `If-Match`, Ende der Runde bei
    > 10 % Schreibfehlern (jetzt je Collection, mindestens 3).
- **Markierung zurückgestellter Löschungen (Nachtrag 2026-11-07, D311, D312 entschieden, D319 provisorisch; gilt ab
  der Umsetzung des Plans calendar-confirmation):** Nutzer: „die Kalendereinträge bekommen einen Marker das sie zur
  Löschung vorgesehen sind. Dann könnte die Grace Periode ok sein.“ Ein Termin, dessen Löschung der Sync zurückstellt
  (`state.deferred`: Kandidat `event:<bestand>:<id>`, oder `course:<id>` bzw. `semester:<sem>` für alle Termine der
  Bestände dieses Kurses bzw. Semesterteils), trägt `STATUS:CANCELLED` (RFC 5545 §3.8.1.11, ersetzt ein
  `TENTATIVE`), und seine Beschreibung beginnt mit der Zeile `CANCELED`, gefolgt von der übrigen Beschreibung. Sonst
  ändert sich nichts. Entfernt der Sync den Termin, löscht der Kalender ihn nach seinem Tombstone; taucht er wieder auf
  und verwirft der Sync die Zurückstellung, entfällt die Markierung.
- **Aufgabenliste (Nachtrag 2026-11-07, D313–D315 entschieden, D316 provisorisch und Nutzer gefragt, D322–D324
  provisorisch; gilt ab der Umsetzung des Plans calendar-confirmation; Vertragsänderung zu request-policy §2.7):**
  Nutzer: „Und die Abgaben/Tests haben ja auch von bis, diese also Todo wär auch nett.“
  - Zweite Collection `<calendar-home-set>upb-sync-tasks/`, Anzeigename „UPB Sync Aufgaben“, nur `VTODO`; Finden,
    Anlegen und Übernehmen wie beim Kalender. Der Kalender bleibt unverändert, alle Termine bleiben dort.
  - Eine Aufgabe ergibt sich allein aus dem Terminbestand und lebt so lange wie ihr Fälligkeitstermin, auch wenn die
    Löschphase den Aktivitätseintrag des Manifests schon entfernt hat (Review-Runde 1, CCS-R2); das Modul steht in der
    `url` des Termins (`/mod/<modul>/view.php?id=<cmid>`), das Manifest liefert nur Aktivitätsname und `submitted`.
  - Je Aktivität `assign`, `quiz` oder `workshop` (Abgabephase) eines Kursbestands eine Aufgabe: `DUE` aus dem Termin
    `submission` (Aufgabe, Workshop) bzw. `closes` (Test; Aufgabe ohne `submission`), Beginn aus `opens`; bei mehreren
    Terminen eines Typs der früheste. `DTSTART` nur bei gleichem Werttyp und früher als `DUE` (RFC 5545 §3.8.2.3);
    der Beginn steht zusätzlich als Zeile `Ab: TT.MM.JJJJ hh:mm` in der Beschreibung (nach einer `CANCELED`-Zeile) und
    im Entwurf bis zum Beginn als Präfix `[ab TT.MM.] ` im Titel (D316). Ohne Fälligkeit mit Zeitpunkt keine Aufgabe.
    Titel `<Kursname>: <Aktivitätsname>` aus dem Manifest, ohne Eintrag mit dem Titel des Fälligkeitstermins.
    Ressourcenname und UID aus `sha256` über eigene Domäne,
    Bestand und cmid.
  - Erledigt (`STATUS:COMPLETED`, `COMPLETED` in UTC, `PERCENT-COMPLETE:100`): Aufgabe, sobald die gelesene
    Aufgabenseite die eigene Abgabe als abgegeben zeigt (Statuszelle mit der Moodle-Klasse `submissionstatussubmitted`;
    der Sync merkt den Zeitpunkt als `submitted` am Aktivitätseintrag des Manifests, solange die Seite das zeigt oder
    nicht gelesen wird); Test, sobald `manifest.reviews` einen beendeten Versuch hat (frühester `finished`). Workshops
    nie automatisch. Sonst `NEEDS-ACTION`; markiert `CANCELLED`.
  - Änderungen des Nutzers an einer Aufgabe (z. B. Häkchen) bleiben, bis sich die Aufgabe bei uns ändert; dann wird sie
    mit `If-Match` überschrieben (Einwegsync). Eine gelöschte Aufgabe legt die nächste Runde neu an; eigene Aufgaben des
    Nutzers in dieser Liste werden wie fremde Ressourcen gelöscht.
  - **Nachtrag 2026-11-26 (D592; Plan [keep-checkmarks](plans/keep-checkmarks.md)):** Nutzer: „Häkchen sollte bleiben“.
    Ein Häkchen des Nutzers (`STATUS:COMPLETED` auf dem Server) bleibt auch dann, wenn der Dienst die Aufgabe mit neuem
    Inhalt überschreibt (Erinnerungen, Titel, Daten; auch Nacharbeiten); der Rest der Aufgabe wird wie oben
    überschrieben. Hat sich unser Inhalt geändert und weicht der ETag von dem ab, den wir zuletzt geschrieben haben,
    liest der Dienst vor dem PUT die Fassung des Servers (K6, ein `GET` auf die eigene Aufgabe; sonst kein zusätzlicher
    Request) und schreibt die neue Fassung ebenfalls erledigt (`COMPLETED` des Servers, sonst die Zeit des Laufs,
    `PERCENT-COMPLETE:100`, keine Erinnerungen). Das übernommene Häkchen merkt der Eintrag der Aufgabe in
    `calendar-sync.json` als optionales `completed`, damit es auch die nächste Änderung übersteht. „Erledigt“ ergibt
    sich, wenn der Nutzer oder die Regel aus D314 und D323 es sagt; hakt der Nutzer ab, gilt die offene Fassung.
    Löschungen bleiben unverändert. Das ändert die Hinweise zu D314, D345 und D589 unten: Ein Häkchen geht beim Update
    nicht mehr verloren (Details provisorisch, D592).
  - Löschen nach Tombstones und Markierung gelten unverändert; eine Aufgabe gehört zum Bestand ihres Kurses, ist
    markiert, wenn ihr Fälligkeitstermin markiert ist, und wird nur gelöscht, wenn ein Tombstone einen
    Fälligkeitstermin (`submission`, `closes`) ihrer Aktivität nennt, sie nicht mehr ableitbar ist und kein
    Fälligkeitstermin dieser Aktivität mehr im Bestand steht, auch keiner ohne Zeitpunkt (Code-Review Runde 1,
    CCI-R1), oder mit ihrem Bestand nach `retired_stores`. Fehlt ihr Fälligkeitstermin ohne Tombstone (etwa nach einem Teilneuaufbau), bleibt
    sie (Review-Runde 4, CCS-R5, CCS-R6).
  - Anmeldephasen als Aufgaben und Erinnerungen: ab der Umsetzung des Plans calendar-tweaks (Nachträge unten);
    Abmeldephasen werden keine Aufgaben (D343).
- **Darstellung je Art (Nachtrag 2026-11-08, D340, D341, D343, D344 entschieden, D350 provisorisch; gilt ab der
  Umsetzung des [Plans calendar-tweaks](plans/calendar-tweaks.md); ändert D104 für `DTEND` und `TRANSP`):** Nutzer:
  „Wir sollten noch die VEVENT und VTODO Eigenschaften und überlappungen tweaken. Semester braucht man vermutlich nie
  als eigenständigen Eintrag, Vorlesungszeit unklar, außerdem sind alle diese generischen Einträge mit "beschäftigt"
  eingetragen.“ Belegt (`OPAQUE`) ist nur ein echter Termin mit Dauer; alles andere ist frei (`TRANSPARENT`). Jedes
  `VEVENT` trägt `TRANSP` ausdrücklich (RFC 5545 §3.8.2.7, Standard wäre `OPAQUE`).

  | `type` und `time` | Ressourcen | `DTSTART`, `DTEND` | `TRANSP` |
  |---|---|---|---|
  | `course-event`, `exam`, `start`, `other` als `time-point` mit `end` nach `start` | eine | wie bisher (D104) | `OPAQUE` |
  | dieselben als `time-point` ohne Dauer (kein `end` oder `end` = `start`) | eine | nur `DTSTART` (Zeitpunkt) | `TRANSPARENT` |
  | `submission`, `opens`, `closes`, `cutoff`, `grading-opens`, `grading-closes` als `time-point` | eine | nur `DTSTART`; ein `end` der Quelle entfällt (Zeitpunkt ohne Dauer, RFC 5545 §3.6.1; D344) | `TRANSPARENT` |
  | `registration`, `deregistration` (jede Quelle) | eine | ganztägiger Balken: `DTSTART;VALUE=DATE` = Tag von `start`, `DTEND;VALUE=DATE` = Tag von `end` (ohne `end`: von `start`) + 1, Tage in Europe/Berlin; nie ein Zeitblock (D343) | `TRANSPARENT` |
  | `lecture-period` | zwei: „Vorlesungsbeginn“ und „Vorlesungsende“ | je ganztägig, ein Tag: Tag von `start` bzw. von `end` (D341) | `TRANSPARENT` |
  | `semester` | keine (D341) | — | — |
  | jede andere Art als `date` (`lecture-free`, `other` aus Uni-Web, `exam` ohne Uhrzeit, Fristen ohne Uhrzeit) | eine | ganztägig wie bisher | `TRANSPARENT` |

  - Phase mit Uhrzeit: Die Beschreibung erhält nach `Art:` die Zeile `Zeitraum: TT.MM.JJJJ hh:mm – TT.MM.JJJJ hh:mm`
    (Ortszeit; ohne `end` nur `Ab: TT.MM.JJJJ hh:mm`), damit die Uhrzeit des Bestands sichtbar bleibt. Ein Bestand
    ändert sich nicht; `events.json` behält `time` unverändert.
  - Marker der Vorlesungszeit: `SUMMARY` fest `Vorlesungsbeginn` bzw. `Vorlesungsende`; Beschreibung `Art:
    Vorlesungszeit`, `Zeitraum: TT.MM.JJJJ – TT.MM.JJJJ`, `Quelle: …`. Name und UID je Marker aus
    `sha256("upb-sync-calendar-v1\0" + <key> + "\0" + <id> + "\0" + "begin" | "end")`, 32 Hexziffern. Beide sind
    markiert, wenn der Termin markiert ist.
  - Alle übrigen Eigenschaften (`SUMMARY`, `CATEGORIES`, `STATUS`, Markierung, Beschreibung) bleiben nach D104 und
    D312. `VEVENT` tragen keine Erinnerungen (D345).
  - **Namen eines Termins und Löschen:** Ein Termin hat drei mögliche Namen: `n(key, id)` und die beiden Marker-Namen.
    Ein Tombstone (D1) gibt alle drei frei. D3 gilt je Name: Was ein Termin des Bestands in dieser Runde nicht ergibt
    (Semester; der bisherige Einzelname einer Vorlesungszeit; ein Termin ohne Zeitpunkt), ist freigegeben. Ein Termin
    `semester` zählt nicht als `items_skipped`.
  - **Übergang (Review-Runde 1, CTS-R3):** Neu geschrieben wird nur, was sich im Vergleichsinhalt ändert: jeder
    Termin als `time-point` (bisher ohne `TRANSP`) und jede Phase mit Uhrzeit, je einmal mit `If-Match`. Ganztägige
    Termine außer Semester und Vorlesungszeit bleiben bytegleich (`TRANSP:TRANSPARENT` trugen sie schon) und ohne
    Request. Semester-Einträge und der bisherige Balken der Vorlesungszeit werden nach D3 gelöscht, die Marker
    angelegt.
- **Anmeldephasen als Aufgaben (Nachtrag 2026-11-08, D343 entschieden, D348 provisorisch; gilt ab der Umsetzung des
  Plans calendar-tweaks):** Nutzer: „Anmeldephase ist Aufgabe, ja, Abmeldung nicht.“
  - Je Termin `type = registration` mit Zeitpunkt (`time.kind` ≠ `unknown`) in einem Bestand `general-<sem>` eine
    Aufgabe in der Aufgabenliste, gleich aus welcher Quelle. `deregistration` ergibt nie eine Aufgabe. Der Termin bleibt
    zusätzlich als freier Balken im Kalender.
  - Name und UID aus `sha256("upb-sync-tasks-v1\0" + <key> + "\0" + <id>)`; eine Termin-ID enthält immer `:`, eine
    cmid nie, die Namen sind also von denen der PANDA-Aufgaben getrennt.
  - `DUE` = Ende der Phase (`end`, ohne `end` `start`) mit `TZID` bzw. `VALUE=DATE` wie bei PANDA-Aufgaben; Beginn =
    `start` mit denselben Regeln (`DTSTART` nur bei gleichem Werttyp und früher als `DUE`, Zeile `Ab: …`, Präfix vor dem
    Beginn nach D316). `SUMMARY` = `title`; `CATEGORIES` `Allgemein`; Beschreibung `CANCELED` (nur markiert), `Ab: …`,
    `Art: Anmeldung`, `Quelle: …` wie bei Terminen, je Vorbehalt eine Zeile, `Link: …` (nur kanonisch).
  - `STATUS` `CANCELLED` (Termin markiert, D319) oder `NEEDS-ACTION`; nie automatisch erledigt (keine Quelle). Das
    Häkchen des Nutzers bleibt nach D314 bis zur nächsten Änderung bei uns.
  - Löschen: (1) ein Tombstone nennt `(key, id)`, der Bestand ist gültig und hält die ID nicht mehr; (2) der Bestand
    fehlt und steht in `retired_stores`; (3) der Termin steht im Bestand, ergibt aber keine Aufgabe mehr (Zeitpunkt
    `unknown`, anderer `type`). Sonst bleibt sie (D8).
  - Die Fakultätsauswahl (§3.1) wirkt über den Bestand: eine abgewählte Regel verschwindet mit ihrem Tombstone.
- **Erinnerungen in der Aufgabenliste (Nachtrag 2026-11-08, D345 entschieden, D346, D347 provisorisch; gilt ab der
  Umsetzung des Plans calendar-tweaks; die Zeitpunkte ersetzt der Nachtrag 2026-11-26 unten, D589):** Nutzer: „können wir Benachrichtigungen im Kalender eigentlich sinnvoll
  nutzen? Z.b. Erinnerung am Anfang und zur Halbzeit?“, „Naja Halbzeit können wir ja auch berechnen. Überschreiben ist
  ok.“ und „Kein Audio, kein Email bitte. ok deine Vorschläge finde ich passend.“
  - Nur Aufgaben (`VTODO`) mit `STATUS:NEEDS-ACTION` tragen `VALARM` (RFC 5545 §3.6.6); Termine, erledigte und markierte
    Aufgaben nie.
  - Zeitpunkte: Beginn S = Zeitpunkt des Beginns, bei `date` 08:00 Europe/Berlin dieses Tages; Fälligkeit F = Zeitpunkt
    von `DUE`, bei `date` 08:00 Europe/Berlin des Fälligkeitstags. Mit Beginn S < F: Erinnerung bei S und zur Halbzeit
    H = S + (F − S)/2, abgerundet auf die Minute, die Halbzeit nur bei F − S ≥ 2 Tagen. Ohne Beginn (oder S ≥ F): eine
    Erinnerung bei F − 24 h.
  - Form je Erinnerung: `BEGIN:VALARM`, `ACTION:DISPLAY`, `TRIGGER;VALUE=DATE-TIME:<UTC>` (absolut, UTC nach RFC 5545
    §3.8.6.3), `DESCRIPTION:<Titel>` (`SUMMARY` ohne Präfix nach D316), `END:VALARM`; zeitlich geordnet nach den
    übrigen Eigenschaften. Kein `AUDIO`, kein `EMAIL`, kein `REPEAT`/`DURATION`, keine Erweiterungen nach RFC 9074
    (`UID`, `ACKNOWLEDGED`, `RELATED-TO`, `PROXIMITY`).
  - **Optionen und Abwägung (D345–D347):** RFC 5545 erlaubt `VALARM` in `VEVENT` und `VTODO` mit `ACTION` `DISPLAY`
    (Pflicht `DESCRIPTION`), `AUDIO` oder `EMAIL` und einem `TRIGGER` als Abstand (`RELATED=START` Standard, oder
    `RELATED=END`, in `VTODO` mit `DUE`) oder als fester Zeitpunkt in UTC; `REPEAT` mit `DURATION` wiederholt.
    Erinnerungen an Terminen meldeten jede Frist doppelt (Aufgabe und Termin, D344) und jede Vorlesung; nur Aufgaben
    (entschieden). `AUDIO` und `EMAIL` entfallen (entschieden; Radicale versendet keine Mails). Fester Zeitpunkt statt
    Abstand: eine Form für Zeitpunkt und Datum, keine Fehldeutung durch Programme ohne `RELATED`; ein Abstand folgte
    nur einer vom Nutzer verschobenen Fälligkeit, die der Einwegsync ohnehin überschreibt (D346, provisorisch).
    Verstrichene Erinnerungen nicht per PUT entfernen, sondern nur beim nächsten Schreiben weglassen: sonst ein PUT je
    Erinnerung genau zur Meldezeit, der jedes Mal das Häkchen überschreibt (D347, provisorisch). Grenzen: Programme
    unterstützen Erinnerungen in Aufgaben verschieden (Android über DAVx5 je nach Aufgaben-App, aCalendar+ nicht
    geprüft); Live-Prüfung L-CT2.
  - **Keine Erinnerung in der Vergangenheit:** Ein Body enthält nur Erinnerungen, deren Zeitpunkt nach dem Bilden des
    Bodys liegt. Verglichen wird (Inhalts-Hash) die Fassung mit allen Erinnerungen der Regel, unabhängig von der Uhr:
    Das Verstreichen einer Erinnerung allein ist keine Änderung und löst keinen PUT aus; der Digest eines Takts ändert
    sich dadurch nicht.
  - Änderungen des Nutzers an Erinnerungen (Schlummern, Löschen, eigene) bleiben wie ein Häkchen, bis sich die Aufgabe
    bei uns ändert; dann überschreibt der PUT sie (D345, wie D314).
  - Mit dem Update erhält jede offene Aufgabe Erinnerungen, ihr Vergleichsinhalt ändert sich also einmal: ein Häkchen
    des Nutzers an einer bei uns offenen Aufgabe bleibt dabei (D592; vorher D314: einmal überschrieben). Erledigte und markierte
    Aufgaben tragen keine Erinnerungen und bleiben ohne Request.
- **Optionen über die `.env` (Nachtrag 2026-11-26, D586–D591; Plan [env-options](plans/env-options.md)):** Nutzer: „Ich
  möchte über die .env Konfigurationsoptionen anbieten. D.h. z.B. genau diese Termine an/aus, Fristen nur Start / Ende /
  beide / aus, Videos an/aus, auch wieder mit default werten auskommentiert.“ Keine neuen Fehlercodes und Felder; ein
  ungültiger Wert endet wie jeder andere `.env`-Wert in `validate-env` mit Exit 4 (`<VARIABLE>: must be …`, ohne
  Wert) und beim Start des Dienstes als `dav_config_invalid` (Kalender) bzw. `invalid_call` (Sync). Leer gilt als
  Standard (`${NAME:-Standard}`); jede Variable steht in `template.env` auskommentiert mit ihrem Standard.
  - **Kalender-Schalter** (nur `calendar-sync` und `validate-env` erhalten sie, einzeln über `environment:`, D114):
    `CALENDAR_SESSIONS` (`on`/`off`, Standard `on`): die Sitzungen des PAUL-Stundenplans (Speicher `timetable-<sem>`,
    Quelle `paul`, Subquelle `paul-ics`) als `VEVENT`. `CALENDAR_DEADLINES` (`both`/`start`/`end`/`off`, Standard
    `both`): nur die `VEVENT` der PANDA-Aktivitätstermine (Kurs-Speicher, Quelle `panda`); Start-Seite `opens`, `start`,
    `grading-opens` (öffnet, beginnt, Anmeldebeginn), End-Seite `submission`, `closes`, `cutoff`, `grading-closes`
    (fällig, schließt, Stichtag), so wie `events.panda` die Typen aus Moodle-Ereignissen und Datumszeilen bildet (D588).
    Anmeldephasen, Prüfungen, allgemeine Termine, Sitzungen und alle Aufgaben bleiben davon unberührt.
    `CALENDAR_TASKS` (`on`/`off`, Standard `on`): die Aufgaben aus Abgaben, Tests, Workshops und Anmeldephasen.
    `CALENDAR_REVIEW_TASKS` (`on`/`off`, Standard `on`): die Nacharbeiten-Aufgaben. `CALENDAR_REMINDER_DAYS` (0 bis 30,
    Standard 1). Keine Variable für Prüfungen.
  - **Die Ablage bleibt vollständig:** Die Schalter wirken nur im Kalenderdienst. Ausschalten entfernt die betroffenen
    Einträge beim nächsten Abgleich; das ist eine ausdrückliche Absicht und keine „Orphan“-Regel (D8): Der Dienst
    gibt die Namen der abgeschalteten Klasse frei, die er aus dem Bestand ableitet, bei Sitzungen, Aufgaben und
    Nacharbeiten zusätzlich die in `calendar-sync.json` gemerkten. Einschalten legt sie wieder an (D591).
  - **Nacharbeiten-Aufgaben (D587):** Nutzer: „Ich möchte gerne für Vorlesungen und Übungen eine Aufgabe bekommen, s.d.
    ich antippen kann ob ich die schon aufgearbeitet habe.“ und „Termin wäre vermutlich zu feingranular, eher
    Kurswoche“. Je Stundenplan-Speicher, PAUL-Kurs (Titel der Sitzungen) und ISO-Kalenderwoche (Europe/Berlin, nach dem
    Beginn der Sitzung) mit mindestens einer nicht abgesagten Sitzung eine `VTODO` „Nacharbeiten: ‹Kurs› (KW ‹n›)“ in
    „UPB Sync Aufgaben“: ganztägig, `DTSTART` der Montag, `DUE` der Sonntag der Woche, `CATEGORIES:Stundenplan`,
    Beschreibung nur `Art: Nacharbeiten`, `Kurs:`, `Woche: KW n (TT.MM.–TT.MM.JJJJ)`, `Quelle: PAUL`; weder Raum noch
    Uhrzeit, kein Präfix nach D316, keine Erinnerung. Der Inhalt hängt nur an Kurs und Woche, so dass das Häkchen des
    Nutzers (D314) bei Raum- oder Zeitänderungen bleibt. Abgesagt ist eine Sitzung mit dem Ort „Termin entfällt“
    (ICS-Export und Monatsansicht). Alle Wochen im Bestand zählen rückwirkend. Der Ressourcenname folgt aus
    Speicher, Titel und Woche. Eine Woche ohne zählende Sitzung entfernt die Aufgabe, solange ihr Speicher vorhanden und
    gültig ist; fehlt oder ist er ungültig, bleibt sie. Das Zustandsschema von `calendar-sync.json` erlaubt dafür
    `timetable-<sem>` als Schlüssel der Aufgaben.
  - **Erinnerungen (D589, ersetzt die Zeitpunkte von D345 und D347):** Nutzer: „Reminders sollten tage sein vor der man
    eine Benachrichtigung möchte, 0 ist dann off? Exams nicht, reminders und tasks ja“. `CALENDAR_REMINDER_DAYS` = N:
    genau eine Erinnerung N Tage vor der Fälligkeit F einer offenen Aufgabe; bei einem Datum ohne Uhrzeit 08:00
    Europe/Berlin am Tag F − N, bei einem Zeitpunkt F − N × 24 h; 0 = keine. Beginn und Halbzeit lösen keine
    Erinnerung mehr aus. Form, „keine Erinnerung in der Vergangenheit“ und der Vergleichs-Hash bleiben wie oben; ein
    anderer Wert ändert den Hash und schreibt die offenen Aufgaben beim nächsten Abgleich einmal neu (ein Häkchen an
    einer bei uns offenen Aufgabe bleibt dabei, D592; vorher D314). Nacharbeiten-Aufgaben erinnern nie.
  - **`SYNC_VIDEOS` (D590, Sync, nicht Kalender):** `on`/`off`, Standard `on`, nur `sync` und `validate-env`. `off`:
    der Sync lädt keine Videos (Videoelemente, ViMP, YouTube, Dateien mit der Endung `mp4`, `m4v`, `mov`, `mkv`,
    `webm`, `avi`); die Links bleiben wie bei anderen nicht geladenen Medien in der Ablage. Bereits geladene Videos
    (Datei oder offener Kodierauftrag) bleiben und zählen im Lauf als gesehen, so dass keine Löschphase sie als
    entfallen behandelt. Ein Typ, den erst die Antwort zeigt (Dateiname ohne Videoendung), lädt wie bisher. Der
    Kodierdienst ändert sich nicht.

### 5.6 Löschsteuerung (Nachtrag 2026-11-07, D280–D293; AP G; Vertragsänderung zu §5.1, §5.4, §7.2)

Gilt ab der Umsetzung des [Plans deletion](plans/deletion.md). Bis dahin löscht der Sync in `data/` nichts, was eine
Quelle entfernt hat (D195). Leitsatz: Das Projekt spiegelt, es sichert nicht (D154); gelöscht wird nur, was in einem
vollständig gelesenen Bestand fehlt (Garantie 5), und nur Eigenes.

- **Wann (D280):** Nur ein Lauf mit `scope: full` löscht; ein Pilot oder Einzelquellenlauf nie (§6). Die Löschphase
  folgt nach Lesen und Schreiben aller Quellen, vor dem Vermerk in `runs`, unter der Ablagesperre. Gelöscht wird je
  Bereich: Ein unvollständiger Bereich (H1, H4, Download-Fehler, übersprungenes Element nach D234) hält nur seine
  eigenen Löschungen auf. Ein Signal vor der Löschphase beendet den Lauf ohne Löschen (D72); ab ihrem Beginn wird es
  wie im regulären Laufabschluss ignoriert.
- **Nur Eigenes (D281):** Eigen sind Dateien mit Eintrag in `state.files`, Pfade von Manifest-Einträgen, erzeugte
  Dateien mit reserviertem Adapternamen in Ordnern des Manifests oder des allgemeinen Teils eines Semesters und die
  Terminbestände samt Kopie in `data/`. Alles andere (Dateien des Nutzers, `.stignore`, Dateien von Syncthing) liest,
  ändert und löscht die Löschphase nie; ein Ordner mit solchem Inhalt bleibt (provisorisch, empfohlen, Nutzer
  nachträglich gefragt 2026-11-07, F-DEL2). Gelöscht wird nur eine reguläre Datei, nie über einen Symlink; Ordner
  entfallen nur per `rmdir`, wenn sie leer sind. Was so stehen bleibt, meldet eine Zeile `step=deletion_skipped`.
- **Verschwunden (D282, D283):**

  | Art | verschwunden, wenn … | es entfallen |
  |---|---|---|
  | Datei (Download, Video, Datei aus Text, Anhang, Review-Datei, eigene Abgabe) | ein Ziel aus `state.files`, Teilen oder Empfängern offener Kodieraufträge, das kein Link des vollständig gelesenen Kurses bestätigt, neu lädt, als Teil fortsetzt oder als Auftrag erzeugt bzw. bestätigt; ein offener Teil oder Auftrag allein schützt nicht | Datei (falls vorhanden), Eintrag, Teil eines unfertigen Downloads; bei einem Kodierauftrag nur dieser Empfänger (Hauptziel oder Kopie), ein verbleibender Empfänger wird Hauptziel, Rohdateien erst, wenn kein Empfänger bleibt |
  | Aktivität | `get_state` des vollständig gelesenen Kurses sie nicht mehr nennt | eigener Inhalt von Ordner bzw. flacher Datei, Eintrag; `review-<k>.md`, `review-<k>/` und `feedback.md` bleiben samt Eintrag bis zur Kurslöschung (D40) |
  | Abschnitt, Unterabschnitt | `get_state` ihn nicht mehr nennt | Eintrag; Ordner, wenn leer |
  | Ankündigung | das vollständig gelesene Nachrichtenforum sie nicht mehr zeigt | `.md`, Anhangordner, Eintrag |
  | Termin | §5.3 (Intervall vollständig gelesen, keine Teilquelle liefert ihn), die Teilquelle ist vollständig gelesen, und der Schutz des Bestands gibt genau diesen Termin frei (bestätigt oder neu freigegeben); Kandidaten ergeben sich aus derselben vollständigen Terminverarbeitung wie das Schreiben (Termine aus Kursseiten, Ersetzungen, Umzüge zwischen Beständen); Ersetzungen einer ID durch eine andere desselben Termins und Umzüge sind keine Löschung; ein Umzug schreibt wie heute erst den Zielbestand und entfernt die alte Kopie erst danach | Termin im Bestand und in `events.json`/`timetable.json` |
  | Kurs | §5.4 Zeile 6, Kursliste vollständig und mit Basis (D287); `inprogress` und Semester nur aus der Kursliste dieses Laufs; einen nicht mehr gelisteten Kurs schützen nur `unassigned/` und die zuletzt festgestellte Rolle lehrend oder unklar | eigener Inhalt des Kursordners samt D40-Inhalt, alle Einträge des Kurses in Manifest und `state/`, Bestand `course-<id>` |
  | allgemeiner Teil eines Semesters | Semester vor dem Fenster und kein Kursordner dieses Semesters mehr (D288) | `data/<sem>/general/`, Bestände `general-<sem>` und `timetable-<sem>`; `data/<sem>/`, wenn leer |

  Unverändert bleiben absichtlich nicht gelesene Teilbestände: `my-submission/` einer Aufgabe, deren Seite der Lauf nicht
  liest (D39), ein nicht neu geladenes Review (D155), `announcements/` bei unvollständigem
  `panda:announcements:<id>`; Zeilen der Bewertungsübersicht bleiben nach D40. `unassigned/` und Kurse der Zeilen 1a, 3,
  4 und 5 von §5.4 werden nie gelöscht.

  Eine bisher sichtbare Aktivität, die PANDA einschränkt (`uservisible: false`, D235), gilt als verschwunden, obwohl
  `get_state` sie weiter nennt; ihr Ordner entfällt wie in der Zeile Aktivität (D309).
- **Ältere Fassungen (D291):** Eine Datei, die unter neuem Quellpfad ersetzt wurde, ist eine verschwundene Datei. Im
  nächsten Lauf erhält die neue Fassung ihren Namen ohne `~<8 hex>` (Umbenennen über das Manifest, ohne Neudownload),
  und eine dann einklappbare Aktivität wird eingeklappt (D217). Ein `~<8 hex>` aus dem Kürzen (D90) bleibt.
- **Schutz (D284, D287):** H2 und H3 wie §7.2 je Kennzahl gegen die Basis; dazu **M**: Erreichen die neuen
  Löschkandidaten eines Bereichs ≥ 50 % und ≥ 3 seines eigenen lokalen Bestands derselben Art, wird zurückgestellt. Für
  Kurse und Semesterteile (Fensterschutz) gilt M über alle vorhandenen Kurse mit Ordner und allgemeinen Teile zusammen.
  Zurückgestellt heißt: die neuen Kandidaten nicht löschen, Bereich `deferred`, die Kandidaten selbst (stabile
  Schlüssel je Datei, Element, Termin, Kurs oder Semester) mit Regel und Zeitpunkt in `state.deferred`, Basis
  unverändert, Exit 2, wenn kein Bereich unvollständig ist. Ein späterer Lauf mit `scope: full`, der den Bereich
  vollständig liest, bestätigt nur diese Kandidaten, soweit sie weiter fällig sind, auch wenn H2, H3 oder M weiter
  zutreffen; neue Kandidaten durchlaufen den Schutz erneut, nicht mehr fällige entfallen. Niemand wird gefragt (D212).
- **Erstlauf (D286):** Ein Bereich ohne Basis löscht nichts und setzt nur die Basis; das gilt auch für die Kursliste.
  Nach dem Umstieg oder einem State-Verlust löscht also der erste Gesamtlauf nichts, auch nicht wegen des Fensters; der
  zweite löscht oder stellt zurück, der dritte bestätigt.
- **Abbruch und Fehler (D290):** Erst wird gelöscht, dann speichert ein State-Speichern das Vergessen; Rohdateien
  unter `state/parts/` entfallen erst danach (Reste nach einem Kill räumt der nächste Start auf). Nach einem Kill
  leitet der nächste Gesamtlauf dieselben Löschungen neu ab; eine fehlende Datei gilt als gelöscht. Jede Löschung ist
  unabhängig; vergessen wird nur, was gelang. `OSError` beim Löschen: Datei und Eintrag bleiben samt der Einträge, die
  sie halten (Element, Abschnitt, Kurs in Manifest und `state.courses`), `os_error` mit `step=delete`, Bereich
  unvollständig; ein bestätigter Kandidat bleibt in `state.deferred`, bis seine Löschung gelang. Ein teilweise
  gelöschter Kurs bleibt so im Manifest und ist im nächsten Gesamtlauf wieder fällig.
- **Kalender (D289):** Der Sync trägt jeden Bestand, den er bewusst entfernt, mit Zeitpunkt in `retired_stores` ein
  (höchstens 500, ohne neue State-Version) und entfernt den Schlüssel, sobald er den Bestand wieder schreibt; §5.5.
  Statt einer Bestätigung nach einem Lauf mit Exit 0 (D293, D310) führt der Kalender die Löschungen des Syncs aus:
  Jedes Entfernen einer Termin-ID aus einem Bestand hinterlässt einen Tombstone (§5.5 „Löschen nach Tombstones“,
  D326); zurückgestellte Termine markiert der Kalender (D311).
- **Temp-Dateien:** unverändert nach D159 (Aufräumen nur journalisierter `.tmp-<8 hex>` zu Beginn jedes Laufs).
- **Log und Exit (D292):** `step=deleted` je Bereich und Art mit `count`; `step=deletion_deferred` (`warning`,
  `error=deletion_deferred`, `comparison` `h2`, `h3`, `mass` oder `window`); `step=deletion_confirmed`;
  `step=deletion_skipped`. Exit 2 nach §6; der Zeitplaner wertet 2 als `ok` (D193).

### 5.7 Gerätesync mit Syncthing (Nachtrag 2026-11-08, D390–D400; Plan [device-sync](plans/device-sync.md))

Nutzer (2026-11-08): „Und wir brauchen jetzt noch eine Möglichkeit zum synchronisieren. Vorschläge?“, „Also mit
Endgeräten“; Antworten im Wortlaut bei D390 und D399. Gilt ab der Umsetzung des Plans device-sync.

- **Zweck (D390):** Ein eigener, nur für UPB Sync bestimmter Syncthing-Dienst sendet `data/` an die Geräte des
  Nutzers. Die Ablage bleibt consumer-unabhängig; Syncthing liest sie nur. Einzige Ausnahme sind die zwei
  Markerdateien beim ersten Einrichten (unten, D393).
- **Ein- und ausschalten (D391, D426):** Beide Dienste gehören ohne Compose-Profil zu jedem `docker compose up -d`.
  Eingeschaltet wird mit einer nicht leeren `SYNCTHING_DEVICES` in der `.env`. Ist sie leer oder nicht gesetzt
  (Standard), schreiben beide Skripte gleich nach der Argumentprüfung genau eine Zeile
  (`[syncthing-init] OK disabled: SYNCTHING_DEVICES is empty` bzw. `[syncthing] OK disabled: SYNCTHING_DEVICES is
  empty`): keine Marker in `data/`, keine Prüfung der `.stignore`, kein GUI-Passwort, kein Aufruf von `syncthing`, also
  weder Schlüssel noch `config.xml`. `syncthing-init` endet dann mit Exit 0 (One-shot, `restart: "no"`). `syncthing`
  wartet im Leerlauf (kein Syncthing-Prozess) und endet auf TERM oder INT (`docker stop`) sofort mit Exit 0; mit
  `restart: unless-stopped` wie die übrigen dauerhaften Dienste kommt er nach jedem Neustart, auch des Hosts oder des
  Docker-Daemons, wieder im Leerlauf. Image, Volume `upb-sync_syncthing` und Netz `upb-sync_syncthing` legt Compose
  auch dann an, und die Hostports bleiben belegt, solange der Container läuft. Kein anderer Dienst hängt von
  `syncthing-init` oder `syncthing` ab. Nutzer (Review vor dem Merge, 2026-11-09): „Kein Profil dafür, wenn in der
  .env SYNCTHING_DEVICES= leer ist => kann er ja mit exit 0 exiten, ansonten startet er.“; danach (2026-11-09, Wahl
  unter drei Optionen): „Leerlauf statt Exit (Recommended)“.
- **Image (D391):** Beide Dienste stehen in `services/syncthing/compose.yaml`, eingebunden in die Root-`compose.yaml`.
  Sie laufen aus dem Image `upb-sync-syncthing:local`, gebaut aus `services/syncthing/Dockerfile`
  (`pull_policy: build` wie die übrigen Dienste). Basis ist das offizielle Image
  `syncthing/syncthing:2.1.7@sha256:2b71da7c0d0a91a6ae5285ad079226fecc0a365d08b27720e1f7037b018f7546` (Digest des
  Multi-Arch-Index, gelesen 2026-11-08). Dazu kommen per `COPY` nur drei kleine POSIX-sh-Skripte und die
  `.stignore`-Vorlage, kein `RUN`. Das Image setzt `ENTRYPOINT ["start_syncthing.sh"]` und ein leeres `CMD`; der
  Entrypoint des Basisimages mit seinem festen `/bin/syncthing` wirkt nicht mehr. Beide Dienste setzen `entrypoint:`
  ausdrücklich (D391). Kein uv-Member: Ausnahme zu „jeder Dienstordner hat `pyproject.toml`“ (§6.1, D120), wie
  D132.
- **Dienste (D391, D392):**
  - `syncthing-init` (One-shot, `network_mode: none`) mit `entrypoint: [/bin/entrypoint.sh,
    initialize_syncthing.sh]`. Das Skript des Basisimages läuft als root nur so weit, dass es die Wurzel des Volumes
    `syncthing` nicht rekursiv auf `SYNC_UID`/`SYNC_GID` setzt (`PUID`/`PGID`). Dann wechselt es per `su-exec`, und
    `initialize_syncthing.sh` läuft als dieser Nutzer und legt beim ersten Einrichten die Marker an (D393).
    Capabilities nur `CHOWN`, `SETUID` und `SETGID`.
  - `syncthing` (dauerhaft, `restart: unless-stopped`, D426) mit `entrypoint: [start_syncthing.sh]`, als
    `SYNC_UID`/`SYNC_GID`. Ablauf jedes Starts unten („Freigabe nur nach Abgleich“). `hostname: upb-sync` gibt den
    Gerätenamen vor. Einziger beschreibbarer Ort außerhalb des Volumes ist ein `tmpfs` unter `/run/syncthing`
    (Eigentümer `SYNC_UID`/`SYNC_GID`, Modus 0700) für das GUI-Passwort (D400).
  - Beide: `read_only: true`, `cap_drop: [ALL]`, `no-new-privileges`, `init: true`, keine Secrets, kein `env_file`,
    kein Socket. Beide hängen von `validate-env` ab, `syncthing-init` auch von `initialize-storage`, `syncthing` von
    `syncthing-init`. Keiner sieht `logs/` oder `state/`.
- **Einbindungen (D392):** `data/` liegt in `syncthing` unter `/srv/upb-sync/data` mit `read_only: true` (Volume `data`
  bzw. derselbe Bind des Overrides). Schreibend sieht es nur `syncthing-init`, und nur für die Marker. Das Volume
  `syncthing` liegt unter `/var/syncthing`, dem dokumentierten `HOME` und `VOLUME` des Images. Es enthält Schlüssel,
  `config.xml` mit API-Schlüssel und bcrypt-Hash des GUI-Passworts sowie die Datenbank. Ausnahme zu „Containerpfade
  nur unter `/srv/upb-sync/`“ (§6.1). Gehört es einem anderen Nutzer (`SYNC_UID` geändert), scheitert `syncthing`.
  Keine rekursive Rechteänderung (`docs/operations.md`).
- **Freigabe nur nach Abgleich (D395):** Jeder Start von `syncthing` läuft durch `start_syncthing.sh`, und nichts wird
  gesendet, bevor die Konfiguration vollständig abgeglichen und die Ignorierregeln geprüft sind:
  1. Prüfen: `data/.stignore` wirksam (unten, sonst Exit 4).
  2. Neues GUI-Passwort erzeugen und setzen (D396, D400).
  3. Syncthing vorläufig im Hintergrund starten: `serve --paused --no-restart --no-upgrade`, GUI nur auf
     `127.0.0.1` im Container. `--paused` pausiert vor jeder Verbindung alle Geräte und Ordner. Bereit ist die Instanz,
     sobald `syncthing cli show system` antwortet (höchstens 60 s).
  4. Abgleich über die offizielle CLI (`syncthing cli config …`, Adresse und API-Schlüssel aus `config.xml`), Ordner
     und Geräte bleiben dabei pausiert (neue Geräte legt er pausiert an; Probe P2: ohne `--paused` wäre ein neues
     Gerät sofort frei): Ordner, Geräte, Freigaben und Optionen wie unten.
  5. Freigabe: erst die Geräte der Liste, zuletzt den Ordner auf „nicht pausiert“ setzen. Danach die vorläufige
     Instanz beenden.
  6. `exec syncthing serve --no-restart --no-upgrade` als Hauptprozess.
  Jeder Fehler in 3–6 beendet die vorläufige Instanz (TERM, nach 10 s KILL), das Skript endet mit Exit 4
  (Konfiguration) bzw. 1 (Syncthing), und `restart: unless-stopped` startet neu (`Restarting`); kein Fehler führt zu
  Schritt 6. Ein Fehler **vor** der Freigabe des Ordners lässt ihn pausiert, und nichts wurde gesendet. Scheitert die
  Freigabe des Ordners selbst, oder scheitert **nach** ihr das Beenden der vorläufigen Instanz oder das `exec`, kann
  die vorläufige Instanz bis zu ihrem Ende gesendet haben, aber nur an die in Schritt 4 abgeglichenen Geräte und nur
  mit der in Schritt 1 geprüften `.stignore` (Codex-Review Runde 2, DSS-R6). `--no-restart` sorgt dafür, dass auch
  jeder Neustart von Syncthing selbst (Absturz, „Restart“ in der GUI) den Container beendet und durch Docker wieder
  über dieses Skript läuft. Vertrag: Daten fließen nur aus einer Instanz, deren Start Schritt 1–4 vollständig
  bestanden hat, und nur an die dabei abgeglichenen Geräte. Das gilt für `docker compose up -d`, für jeden Neustart
  durch Docker und für jeden Neustart von Syncthing.
- **Ordner (D395):** Ordner-ID `upb-sync`, Label `UPB Sync`, Pfad `/srv/upb-sync/data`, Typ **Send Only**,
  `ignorePerms` an, `markerName` `.stfolder` (Standard), sonst die Standardwerte von Syncthing. Was auf einem Gerät
  geändert wird, erreicht `data/` nie. Der Ordnertyp sorgt dafür, der schreibgeschützte Mount ist die harte Grenze.
  Der Abgleich setzt Typ, Pfad, Label und `ignorePerms` bei jedem Start wieder; andere Ordner legt er nicht an.
- **Marker und `.stignore` (D393):** Syncthing verlangt im Ordner `data/` den Marker `.stfolder`. Die Ignorierregeln
  liest es nur aus `data/.stignore`; auf den schreibgeschützten Mount kann es beides nicht schreiben. Nur wenn das
  Volume `syncthing` noch keine `config/config.xml` hat (erstes Einrichten), legt `syncthing-init` an:
  - `data/.stfolder` als leeren Ordner, wenn er fehlt;
  - `data/.stignore` als Kopie der Vorlage `services/syncthing/config/stignore` (im Image), wenn sie fehlt.
  Fremde Dateien überschreibt es nie. Später schreibt kein Dienst nach `data/`. Bei **jedem** Start prüft
  `start_syncthing.sh` vor der Freigabe: `data/.stignore` ist eine reguläre Datei (kein Symlink), und ihre erste
  wirksame Zeile ist genau `(?d).tmp-*`. Leerzeilen und `//`-Kommentare zählen nicht als wirksam, ein `\r` am
  Zeilenende wird entfernt. Weil bei Syncthing das erste passende Muster entscheidet, kann keine spätere Zeile
  (auch kein `!`-Muster oder `#include`) das Muster für `.tmp-*` aufheben. Was nicht passt (Datei fehlt, andere
  erste Zeile, `#include` oder Negation davor), blockiert die Freigabe: Exit 4 mit der festen Zeile
  `[syncthing] ERROR .stignore: first rule must be (?d).tmp-*`, der Ordner bleibt pausiert. Weitere eigene Zeilen
  nach dieser bleiben erlaubt. Ändert der Operator die Datei während des Betriebs im Hostverzeichnis, wirkt das in
  Syncthing sofort, geprüft wird erst beim nächsten Start (`docs/operations.md`: danach neu starten; Restrisiko R3 im Plan). Fehlt
  der Marker später (etwa ein neues, leeres `data`-Volume), stoppt Syncthing den Ordner mit „folder marker missing“
  und sendet keine Löschungen. Der Operator legt ihn dann nach Prüfung von Hand an, als Dienstnutzer (`docs/operations.md`, D421).
  `(?d).tmp-*` deckt alle
  internen Namen in `data/` ab: `.tmp-<8 hex>` (D159) und `.tmp-move-…` (D217). Für den Sync sind beide Dateien
  fremd: Er liest, ändert und löscht sie nicht (D281).
- **Geräte (D394):** `SYNCTHING_DEVICES` (Standard leer) ist eine Liste von höchstens 20 Einträgen, kommagetrennt ohne
  Leerzeichen, jeder `<id>` oder `<name>=<id>`. `<id>` ist die Geräte-ID in der Form, die Syncthing anzeigt: 8 Gruppen
  zu je 7 Zeichen aus `A–Z` und `2–7`, mit `-` getrennt, mit gültigen Prüfzeichen. `<name>` folgt
  `[A-Za-z0-9][A-Za-z0-9._-]{0,31}`. IDs und Namen kommen je höchstens einmal vor. Beispiel:
  `SYNCTHING_DEVICES=laptop=AAAAAAA-…,phone=BBBBBBB-…`. Geräte-IDs sind öffentliche Kennungen, keine Secrets (D394,
  provisorisch): Sie dürfen in Konsolenzeilen stehen und kommen nicht ins Register. Abgleich bei jedem Start (Schritt
  4): Die Geräteliste des Servers ist genau diese Liste. Fehlende Geräte werden mit Adresse `dynamic` angelegt (Name,
  falls angegeben), der Ordner `upb-sync` wird genau mit ihnen geteilt, und jedes andere Gerät wird gelöscht. Damit
  endet auch seine Freigabe. Auf dem Gerät bleiben seine Dateien, es erhält nur nichts mehr. Steht die eigene ID in
  der Liste, endet der Start mit Exit 4 vor jeder Änderung. Leer heißt: Gerätesync aus (oben, D426); Konfiguration und
  Geräte im Volume bleiben unverändert, aber keine Instanz läuft (Leerlauf).
- **Auf den Geräten (`docs/operations.md`, D394):** Der Nutzer fügt die Geräte-ID des Servers hinzu. Der Start gibt sie in einer
  Zeile aus (`docker compose logs syncthing`), und `docker compose exec syncthing syncthing device-id` zeigt sie
  ebenfalls. Danach nimmt er die Freigabe `UPB Sync` an, empfohlen als **Receive Only** mit Dateiversionierung
  („Papierkorb“). Alternativ übernimmt „Auto Accept“ für das Server-Gerät die Freigabe; dann sollte der Standardtyp
  neuer Ordner auf dem Gerät vorher Receive Only sein. Pfadpräfix auf dem Gerät nach D90 (58 Einheiten).
- **GUI und Secrets (D396, D400):** Die GUI läuft im Container auf `0.0.0.0:8384` (Image-Standard, ab Schritt 6)
  und auf dem Host nur auf `127.0.0.1:8384` (Zugriff vom Laptop per SSH-Tunnel). Nutzer `upb-sync`. Nutzer
  (2026-11-08): „Lass die syncthing Datei doch einfach in einem Volume, oder im nicht persistenten Teil und wird neu
  generiert bei neuem container. Ist doch egal.“ Deshalb gibt es keine Variable, keine Datei auf dem Host und keinen
  Eintrag in der `.env`. Bei jedem Start erzeugt `start_syncthing.sh` ein neues Zufallspasswort: 32 Zeichen aus
  `A–Z a–z 0–9`, aus `/dev/urandom`. Es gibt das Passwort nur über stdin an `syncthing generate --gui-user=upb-sync
  --gui-password=-`, bevor irgendeine Instanz startet. Dann legt es den Wert in `/run/syncthing/gui-password` ab,
  einem `tmpfs` (nicht persistent, Modus 0700 des Ordners, Datei 0600, Eigentümer der Dienstnutzer), atomar über
  eine Temp-Datei im selben Ordner. Der Wert ist nur eine Shellvariable, nicht exportiert. Er steht nie in Argumenten,
  Umgebung, Logs, Image oder Volumes; Syncthing speichert nur den bcrypt-Hash im Volume `syncthing`. Der Operator
  liest ihn bei Bedarf mit `docker compose exec syncthing cat /run/syncthing/gui-password`. Jeder Start des
  Containers (neu erstellt oder neu gestartet) leert den `tmpfs` und setzt ein neues Passwort; ein altes gilt dann
  nicht mehr. Scheitert das Erzeugen oder Ablegen, endet der Start mit Exit 1 vor jeder Instanz. Es ist ein Secret
  nach Garantie 3. Den API-Schlüssel erzeugt Syncthing; er bleibt in `config.xml` im Volume, nie in Argumenten oder
  Ausgaben.

- **Netz (D398):** eigenes Netz `syncthing`, getrennt von Sync und Kalenderdienst. Veröffentlicht werden `22000/tcp`
  und `22000/udp` auf allen Adressen des Hosts (direkte Verbindungen, TCP und QUIC) und die GUI nur auf `127.0.0.1`.
  `21027/udp` (lokale Discovery) bleibt zu, weil Broadcasts das Docker-Bridge-Netz nicht verlassen. Geräte im LAN
  finden den Server über die globale Discovery oder eine feste Adresse `tcp://<server>:22000`. Globale Discovery,
  Relays und NAT-Traversal bleiben auf dem Standard von Syncthing (an), damit Geräte außerhalb des LANs den Server
  erreichen. Der Abgleich setzt Nutzungsstatistik (`urAccepted=-1`) und Absturzberichte aus. Syncthing liegt
  außerhalb der Netzwerkgrenze von Garantie 2 (Sync und Kalenderdienst). Es spricht nie mit Uni-Systemen, kennt
  weder `IMT_*` noch `DAV_*` und sieht weder `state/` noch `logs/`.
- **Logs (D397):** Die Syncthing-Dienste schreiben nur auf stdout/stderr (`docker compose logs syncthing`); es gibt
  keine Konsolendatei unter `logs/` (Abweichung von D175, das für die eigenen Python-Dienste gilt). Die Skripte geben
  nur feste Zeilen aus, Geräte-IDs und Zähler, nie einen anderen Wert aus der Umgebung.
- **Prüfung der `.env` (D394):** `validate-env` prüft immer `SYNCTHING_DEVICES` (leer gültig, sonst die Regeln
  oben). Ein Fehler stoppt das ganze Projekt wie jeder andere. Die Vorlage nennt `# SYNCTHING_DEVICES=`
  auskommentiert mit leerem Standard (D426: kein `COMPOSE_PROFILES`).

- **Vorhandene Syncthing-Instanz statt des Dienstes:** Absatz in `docs/operations.md`. `data/` per Override als Hostverzeichnis
  einbinden (`docs/examples/compose.override.yaml`), den Ordner in der eigenen Instanz als Send Only teilen,
  `.stfolder` und `.stignore` selbst anlegen. Der Dienst bleibt dann aus.
- **Abnahme (D399):** zwei Syncthing-Instanzen im Wegwerfklon (Plan §8), ohne globale Discovery, Relays und Netz
  außerhalb des Testnetzes; kein Sync-Dienst mit Netz.

## 6. Betrieb

<!-- rl8-old-names:begin -->
- **Namen der Außenverträge (Nachtrag 2026-11-04, D68, D75–D80; Paket 2b):** Env-Variablen,
  CLI-Optionen, Compose-Namen und Containerpfade, Log-Felder und -Werte, F-Bericht, Fehlercodes und
  Hilfetexte heißen englisch; Zuordnung und Umstieg in [Plan english-contracts](plans/english-contracts.md)
  §3 und §5. Namen: `PANDA_SOURCE`, `PANDA_COURSE`,
  `PANDA_RUN_ID`, `PANDA_CREDENTIALS_FILE`, `PANDA_CREDENTIALS_FORMAT` (`file` \| `operator-env`);
  `--source`, `--course`, `--report`; Secret `uni_credentials`, Config `deadline_rules` aus `config/deadline-rules.yaml`,
  Dienstlog `logs/encoding-<UTC>.log`; Zugangsdatei mit `user=…`/`password=…`. Unverändert bleiben
  `IMT_USER`, `IMT_PASS`, `PANDA_DRY_RUN`, `PANDA_VIDEO_MAX_MIB`, `PANDA_ROOT`, `SYNC_UID`, `SYNC_GID`,
  `VIDEO_PRESET`, `VIDEO_THREADS`, Quellnamen, Regel-IDs, Dienste und Einstiege. Namen unter
  `state/`, Ablage-Inhalte und Terminbestände sind seit Paket 4 englisch (D76, D84).
  **Kein Übergang:** Alte Namen werden nicht gelesen und seit D157 (Nachtrag 2026-11-05, ersetzt die Sperren aus
  D77) auch nicht mehr erkannt: Alte Auswahlvariablen in der `.env` und ein alter Abgabe-Wurzelordner wirken nicht;
  alte CLI-Optionen und eine Zugangsdatei mit den alten
  Zeilennamen scheitern mit Exit 4 wie jeder ungültige Aufruf. Die alten Namen stehen nur im Plan (§3,
  §4.2) und in `decisions.md`. Alte Logs bleiben unverändert und werden vom F-Bericht nicht ausgewertet;
  ein Dienststand mit alten Fehlercodes wird neu angelegt (D78). Der Umstieg des Operators (`.env`, eigenes
  Override, Aufrufe, Reihenfolge beim Start) steht im Plan §5; `docs/operations.md` verweist darauf.
<!-- rl8-old-names:end -->
- Standardstart (D57, D59): `template.env` mit dem Editor als lokale ignorierte `.env` kopieren,
  dort konfigurieren, dann `docker compose up -d`. Voraussetzungen sind Docker mit Compose
  (geprüfte Basis v5.6.1) und ein Editor. Build und Speicherinitialisierung laufen über
  Compose; uv, Python, Hostskripte und ein separater Build sind keine Betriebsvoraussetzung.
  Der Sync läuft dauerhaft nach dem Zeitplan (Nachtrag Zeitplan unten, D190–D195); ein Handlauf ist
  `docker compose run --rm sync --once`. Weil die Dienste dauerhaft laufen, endet `docker compose up` im Vordergrund
  nicht von selbst (D59).
- **Kodierdienst (Nachtrag 2026-11-03, D58–D60):** eigener Compose-Dienst `encode-videos` aus eigenem
  Image `upb-sync-encode-videos:local` (§6.1) mit Einstieg `encode-videos` und `restart: unless-stopped`. Er läuft mit `network_mode: none`,
  nicht-root mit der UID/GID des Syncs, mit schreibgeschütztem Root-Dateisystem und ohne Capabilities;
  ohne Secret, `.env`-Mount, `env_file` und Regeldatei. Nur `VIDEO_PRESET` und
  `VIDEO_THREADS` kommen einzeln ins Environment (D64; `VIDEO_MAX_MIB` entfällt mit D159); der Sync erhält die beiden `VIDEO_*`-Werte nicht. Er sieht `data/`, `logs/` und `state/`. Er fragt in festem Takt ab, kodiert
  streng nacheinander und schreibt `state.json` nur unter der Ablagesperre `state/.storage.lock`; eine zweite
  Instanz wartet. SIGTERM durch Stop beendet `ffmpeg`, der Auftrag bleibt offen und zählt nicht. Fehler
  nach D63: Meldet `ffmpeg` selbst einen Fehler (Exit ≠ 0 bei genug freiem Platz, Timeout, MP4-Prüfung,
  abgelehnter Aufruf; `video_too_large` entfällt mit D159), verwirft der Dienst Auftrag und Rohdateien, die alte Endfassung bleibt, und der
  nächste Sync lädt das Original neu und reiht wieder ein (höchstens ein Versuch je Sync). Unterbrechungen
  (fremdes Signal/OOM, Absturz, Stromausfall, Neustart) versucht er sofort erneut, nach drei Fehlschlägen
  in Folge wie zuvor. I/O- und Übernahmefehler wiederholt er mit Abstand bis 60 min, nach drei
  Fehlschlägen ebenso. Es gibt keine Sperre und keinen Entsperrbefehl. Ein dauerhaft scheiternder Start erscheint
  als `Restarting` (Neustart mit Backoff bis 1 min), ohne neue Logdatei je Versuch
  ([Plan](plans/Medien-zweistufig.md) §5–§6, §9).
- **Kalenderdienst (Nachtrag 2026-11-04, D101–D108):**
  - **Compose:** eigener Dienst `calendar-sync` aus eigenem Image (§6.1) mit Einstieg `calendar-sync` und
    `restart: unless-stopped`. Er läuft nicht-root mit der UID/GID des Syncs, schreibgeschützt und ohne
    Capabilities, im Standardnetz; die Netzgrenze ist die Policy (§2 Garantie 2).
  - **Einbindungen:** Er sieht nur `logs/` und `state/`, nie `data/`. Ins Environment kommen
    nur `DAV_SERVER`, `DAV_USER` und `DAV_PASSWORD` (Weg nach dem Bullet „Zugangsdaten als Umgebungsvariablen“
    unten). Der Sync erhält kein `DAV_*`, der Dienst weder Regeldatei noch `IMT_*`.
  - **Aus (D115):** Der Kalender ist aus, wenn keine der drei Variablen `DAV_SERVER`, `DAV_USER`, `DAV_PASSWORD` einen Wert hat (leer und fehlend gelten gleich, weil Compose `${VAR:-}` beides als leer übergibt). Ist mindestens eine gesetzt, müssen alle drei gesetzt und gültig sein (D115). Ist der Kalender aus, schreibt der Dienst eine Zeile `calendar_disabled`
    auf stderr, öffnet kein Log, sendet nichts und wartet bis zum Signal (Exit 0). Er beendet sich nicht von selbst,
    damit `restart: unless-stopped` ihn nicht in einer Schleife neu startet (Begründung: Plan §3b).
  - **Startfehler:** Ungültige Werte (nicht `https`, IP-Adresse, Zugangsdaten, Query oder Fragment in der URL,
    Uni-, ViMP- oder YouTube-Host, leerer oder ungültiger `DAV_USER`, fehlendes oder zu kurzes Passwort) stoppen
    das Projekt schon in `validate-env` (unten). Der Dienst prüft sie beim Start erneut, dazu beschreibbare
    Verzeichnisse und Argumente; jeder Fehler beendet ihn vor dem Log mit Exit 4 (`Restarting`).
  - **TLS (D109):** nur `https` mit Prüfung gegen die CA des Images. Ob das Zertifikat öffentlich gültig ist, zeigt
    sich erst beim Verbinden; ein ungültiges Zertifikat ist ein Netzfehler der Runde (`net_error`, Wiederholung mit
    Abstand), kein Startfehler.
  - **Takt:** Er prüft jede Minute den Stand und gleicht nach jeder Änderung ab, sonst stündlich.
  - **Fehler:** Anmeldefehler pausieren ihn 60 min, Netz- und Serverfehler wiederholt er mit Abstand bis 60 min.
  - **Ende:** SIGTERM beendet ihn nach dem laufenden Request mit Exit 0. Sonst endet er nicht.
  - **Log:** eigene Datei `logs/calendar-<UTC>.log`.
  - Details: [Plan calendar-sync](plans/calendar-sync.md) §3, §10, §12.
- **Zeitplan und Dauerbetrieb des Syncs (Nachtrag 2026-11-06, D190–D195; Standard, Halt nach 72 h, Form und
  PAUL-Zählung entschieden 2026-11-07, sonst provisorisch; ändert D59 im Teil
  One-shot-Job):** umgesetzt im Paket scheduler ([Plan](plans/scheduler.md), Abschluss dort).
  - **Compose:** `sync` läuft dauerhaft mit dem Einstieg `upb-sync-scheduler` und `restart: unless-stopped`. Rechte,
    Volumes, Netz und Environment bleiben, dazu `SYNC_SCHEDULE` (`${SYNC_SCHEDULE:-0 3 * * *}`, nur an `sync` und
    `validate-env`). Kodier- und Kalenderdienst bleiben unverändert.
  - **Ausdruck (D190):** genau fünf Felder Minute, Stunde, Tag, Monat, Wochentag (0–7, 0 und 7 = Sonntag), getrennt
    durch Leerzeichen oder Tabs; je Feld Listen aus `*`, Zahlen und Bereichen `a-b`, `*` und Bereiche mit Schritt `/n`;
    keine Namen, Makros, `?`, `L`, `W`, `#` oder Sekunden; höchstens 120 Zeichen. Genau ein Minutenwert, also
    höchstens ein Lauf je Stunde. Tag und Wochentag nach Vixie-Cron: Sind beide eingeschränkt (keines beginnt mit
    `*`), genügt eines. Uhrzeit Europe/Berlin: Eine Uhrzeit, die durch die Umstellung auf Sommerzeit ausfällt,
    entfällt an diesem Tag; eine doppelte Uhrzeit bei der Umstellung auf Winterzeit zählt nur beim ersten Mal. Ein
    Ausdruck, der an keinem Kalendertag zutrifft, ist ungültig. Kein Zufallsversatz. Standard `0 3 * * *`
    (täglich 03:00, Nutzer 2026-11-07). `validate-env` prüft den Ausdruck mit derselben Funktion wie der Dienst; der Dienst prüft ihn
    beim Start erneut (Exit 4 `invalid_call` vor jedem Lauf).
  - **Lauf (D191):** Je Termin startet der Zeitplaner genau einen Kindprozess `upb-sync-start` ohne Argumente mit
    frischer `SYNC_RUN_ID`, sonst der unveränderten Umgebung des Dienstes, und wartet auf dessen Ende. Außer stdin,
    stdout und stderr erbt das Kind nur das Schreibende einer Pipe für seine Anmeldemeldungen; ihre Nummer steht in
    `SYNC_LOGIN_FD` (D470). Lauflog, `runs`,
    Exit-Codes, Konsolenzeilen und Ablagesperre gelten wie für einen One-shot-Lauf. Jeder Lauf über
    `upb-sync-scheduler`, automatisch oder von Hand, hält die Laufsperre `state/.sync-run.lock` von vor der Prüfung
    und dem Vorab-Vermerk bis nach dem Speichern seines Ergebnisses; Läufe laufen damit nacheinander und speichern
    ihre Ergebnisse in der Reihenfolge ihrer Starts. Wer warten muss, schreibt `run_lock_wait` und wartet ohne
    Zeitgrenze (Abbruch per Signal ohne Änderung des Stands); `--force` übergeht die Laufsperre nie; `--resume` nimmt
    sie ebenfalls und löscht nie einen Stand mit offener Reservierung. Jeder Lauf trägt
    eine fortlaufende Nummer; ein Ergebnis, das älter ist als das zuletzt gespeicherte, wird verworfen
    (`result_stale`). Nur ein Zeitplaner je Ablage: Sperre `state/.sync-scheduler.lock`; ist sie nach 10 s noch
    belegt, endet ein zweiter mit Exit 4 `scheduler_busy`. Reihenfolge: Dienstsperre → Laufsperre → Standsperre →
    (im Kind) Ablagesperre; keine wird an das Kind vererbt.
  - **Verpasste Termine (D192):** Je Lauf vermerkt der Zeitplaner vor dem Start des Kindes Start und Termin (`slot`:
    der geplante Termin, beim ersten Start und beim Nachholen der Startzeitpunkt), danach das Ende. Bezug ist der
    spätere von Termin und Ende (ohne Ende: von Termin und Start); der nächste Lauf gehört immer zu einem Termin nach
    diesem Bezug, kein Termin läuft zweimal, auch wenn die Uhr während eines Laufs zurückspringt. Termine während
    eines Laufs entfallen (Zeile `slots_skipped`). Beim Start des Zeitplaners läuft genau ein Lauf sofort, wenn es
    keinen Zeitplanerstand gibt (erster Start, nach `--resume`) oder wenn der erste Termin nach dem Bezug schon
    vorbei ist; sonst wartet er auf den nächsten Termin. Mehrere verpasste Termine ergeben einen Lauf. Abgebrochene
    oder durch einen Absturz des Zeitplaners unterbrochene Läufe werden nicht wiederholt. Er vergleicht die Wanduhr
    mindestens jede Minute mit dem nächsten Termin.
  - **Klassen (D193):** `ok` (Exit 0, 2) und `error` (Exit 1, auch ein übersprungenes Element nach D234) sind normal:
    Zeile, Warten auf den nächsten Termin.
    Kritisch sind `login_refused` (Exit 3), `run_not_startable` (Exit 4) und `run_crashed` (Kind durch ein
    Signal beendet, das nicht vom Zeitplaner kam, oder Exit-Code außerhalb von 0–4, 130 und 143). `aborted`
    (weitergegebenes Signal, 130, 143) und ein Lauf ohne gespeichertes Ergebnis („unbekannt“, D193 (3)) ändern die
    Folge nicht. Ein Lauf einer anderen bestätigten Klasse beendet eine laufende Folge.
  - **Halt (D193):** Endet ein Lauf mit einer kritischen Klasse, waren alle Läufe mit bestätigtem Ergebnis seit dem
    ersten dieser Folge von derselben Klasse, sind es mindestens zwei und liegen zwischen dem Start des ersten und dem
    des letzten mindestens 72 h (`login_refused`; „nach 72 h anhalten“ entschieden vom Nutzer
    2026-11-07, D193) bzw. 24 h (`run_not_startable`, `run_crashed`), hält der Zeitplaner an:
    Halt im Zeitplanerstand, Zeile `level=error`, `error=scheduler_halted`, `comparison=<klasse>`, `at=<seit>`,
    Exit 5. Docker startet ihn neu (`Restarting`); jeder Start im Halt schreibt nur diese Zeile und endet mit 5, ohne
    Lauf und ohne Request. Fortsetzen nach Behebung der Ursache: `docker compose run --rm sync --resume` löscht den
    Zeitplanerstand, nur wenn weder der Dienst noch ein Handlauf läuft (es nimmt Dienst- und Laufsperre, sonst nach
    10 s Exit 4 `scheduler_busy`); der nächste Start läuft sofort.
  - **Abgewiesene Anmeldung (D194):** Antwortet PANDA auf P2 mit einer Umleitung auf `/login/index.php` ohne
    `testsession` oder PAUL auf A3 mit Status 200 und erneut dem Anmeldeformular, bricht der Lauf mit `login_refused`
    ab: Die Quelle hat abgewiesen, die Ursache bleibt offen (Zugangsdaten, Konto oder Störung der Anmeldung; Moodle
    meldet alle gleich). N-18 und D35 bleiben: kein zweiter Versuch, PAUL meldet sich nach einer Abweisung bei PANDA
    nicht an. Netz-, Statusfehler und unbekannte Seiten bei der Anmeldung bleiben `login_failed`. Ein Lauf mit
    `login_refused` oder `password_expired` endet mit Exit 3.
  - **Anmeldesperre (D193, D194, D470):** Unmittelbar vor jedem automatischen Lauf prüft der Zeitplaner in einem
    Schritt unter der Standsperre Halt und Sperre und vermerkt den Lauf ohne Ergebnis samt Sperre bis mindestens
    Start + 3 h; gilt schon eine Sperre (etwa von einem Handlauf, nachdem er den Termin geplant hatte), startet er
    nicht und plant neu. Während des Laufs meldet das Kind über die Pipe in `SYNC_LOGIN_FD` je Quelle (PANDA, PAUL)
    eine Zeile `attempt <quelle>` unmittelbar vor dem Request mit den Zugangsdaten (P2 bzw. A3), `accepted
    <quelle>`, sobald die Quelle sie angenommen hat (PANDA: Ende der Anmeldung mit gültigem `sesskey`; PAUL: A3 mit
    302 auf das gebundene A4-Ziel), und `refused <quelle>` bei `login_refused` oder `password_expired`; nur feste
    Wörter, ohne Variable schreibt es nichts. Daraus folgt der Stand der Anmeldung: abgewiesen, sobald eine Quelle
    abgewiesen hat; angemeldet, wenn mindestens eine Quelle angenommen hat und kein Versuch offen ist; sonst offen
    (vor oder während der Anmeldung). Er liest die Pipe mindestens jede Sekunde und nach dem Ende des Kindes bis zu
    ihrem Ende, vor dem Ergebnis; was das Kind geschrieben hat, bleibt auch nach dessen Absturz lesbar. Liest er
    während des Laufs eine Abweisung, vermerkt er sofort unter der Standsperre die Sperre bis mindestens Start + 12 h.
    Senken darf er sie erst nach dem Ende des Kindes (Codex-Review Runde 1, LB-R1): Solange das Kind läuft, kann es
    einen weiteren Request mit Zugangsdaten senden (PAULs A3 nach PANDAs Anmeldung), und davor muss eine Sperre von
    mindestens Start + 3 h dauerhaft vermerkt sein; die Vorab-Sperre bleibt also bis zum Ende stehen. Nach dem Ende
    vermerkt er den Stand sofort: angemeldet hebt die Sperre auf, abgewiesen setzt sie auf mindestens Start + 12 h,
    offen lässt die Vorab-Sperre; zu einer Laufnummer, die der Stand nicht vergeben oder schon angewendet hat, ändert
    er nichts. Ein Ergebnis `ok`, `error` oder `run_not_startable` hebt die Sperre auf; Exit 3 bestätigt mindestens
    Start + 12 h; ein abgebrochener oder abgestürzter Lauf (`aborted`, `run_crashed`) setzt sie nach dem Stand der
    Anmeldung (Nutzer 2026-11-09: nach erfolgreicher Anmeldung aufheben, vor oder während der Anmeldung 3 h,
    Abweisung 12 h). Ein unterbrochener Lauf behält die zuletzt vermerkte Sperre: stirbt der Zeitplaner, während das
    Kind läuft, mindestens 3 h, auch nach erfolgreicher Anmeldung, und 12 h nach einer gelesenen Abweisung. Solange
    sie gilt, entfallen Termine (`slots_skipped`, `comparison=login_backoff`), auch das Nachholen wartet. Eine gemeldete
    Abweisung bleibt damit auch dann 12 h gesperrt, wenn der Zeitplaner zwischen dem Ende des Kindes und dem Speichern
    des Ergebnisses beendet wird; ein solcher Lauf zählt aber nicht zur Folge (Ergebnis unbekannt).
  - **Signale:** SIGTERM oder SIGINT beim Warten beenden den Zeitplaner mit Exit 0. Während eines Laufs gibt er das
    erste Signal einmal an das Kind weiter (D72: Exit 143 bzw. 130, kein Vermerk in `runs`, nichts gelöscht),
    vermerkt dessen Ende als `aborted` und endet mit 0; weitere Signale ignoriert er.
  - **Handlauf (D191 (7)):** `docker compose run --rm sync --once` startet genau einen Lauf mit der Auswahl aus der
    `.env`; `docker compose run --rm sync --source … [--course …]` reicht die Argumente an `upb-sync-start` weiter;
    beide enden mit dem Code des Laufs. Sie laufen über den Zeitplanerstand: Bei geltender Anmeldesperre lehnen sie mit
    Exit 4 `login_blocked` (`at=<bis>`) ab, im Halt mit Exit 5 `scheduler_halted`, jeweils ohne Request, außer mit
    `--force` (`--once --force` bzw. `--force --source …`). Sie setzen die Sperre vorab, vermerken den Stand der
    Anmeldung und ihr Ergebnis in Sperre und Folge wie ein geplanter Lauf, nicht aber Termine; eine Anmeldung in einem
    Lauf mit `--force` hebt auch eine ältere Sperre auf wie ein Ergebnis `ok`; Exit 4 eines Handlaufs (meist ein Aufruffehler)
    zählt nicht. `--force` hebt einen Halt nicht auf (dafür `--resume`). Ohne Anmeldung (`--help`, `--source
    uni-web`) gibt es keine Prüfung und keinen Vermerk. `upb-sync-live-check` und ein direkter Aufruf über
    `--entrypoint upb-sync-start` bleiben außerhalb des Zeitplanerstands. Die Schranke der Fehlversuche (höchstens 7
    bis zum Halt, höchstens 3 je 24 h) gilt nur für Läufe ohne `--force`, ohne Zurücksetzen des Stands und mit
    bestätigten Ergebnissen; `--force` ist eine bewusste Ausnahme des Operators und kann zusätzliche Fehlversuche
    verursachen (`docs/operations.md` und Hilfetext sagen das).
  - **Exit-Codes von `upb-sync-scheduler`:** `0` nach Signal oder `--resume`; `1` interner Fehler, auch ein
    Zeitplanerstand, der sich nicht schreiben lässt (dann startet kein Lauf); `4` nicht startbar (ungültiger Aufruf
    oder Ausdruck, Verzeichnisse, `scheduler_busy`, `scheduler_state_invalid`, beim Handlauf `login_blocked`); `5`
    angehalten (`scheduler_halted`). Ein Handlauf endet sonst mit dem Code des Laufs.
  - **Zeitplanerstand:** `state/sync-scheduler.json`, nur von `upb-sync-scheduler` (Dienst und Handlauf) atomar
    geschrieben, jede Änderung als Lesen, Ändern, Schreiben unter der kurzen Sperre `state/.sync-scheduler-state.lock`
    (die Dienstsperre `state/.sync-scheduler.lock` hält nur der Dienst), mit
    Allowlist: Version, Laufnummern (nächste, zuletzt gespeicherte), letzter Lauf (Nummer, Start, Termin, Ende,
    Exit-Code, Klasse), Anmeldesperre (Zeitpunkt), laufende
    Folge einer kritischen Klasse (Klasse, Start des ersten und des letzten Laufs, Zahl), Halt (Klasse, seit). Zeiten
    in UTC. Ungültig → Exit 4 `scheduler_state_invalid` ohne Lauf (er kann einen Halt oder eine Sperre tragen);
    `--resume` löscht ihn.
  - **Ausgaben:** nur Kompaktzeilen auf stderr, damit nach D175 auch in `logs/sync/console-<JJJJ-MM-TT>.log`: Start
    (Version, Commit), nächster Termin, Laufstart, Laufende (Exit-Code, Klasse, Dauer), übersprungene Termine, Halt,
    Fortsetzen, Ende. Zeilen zu einem Lauf tragen dessen Lauf-ID. Kein eigenes Dienstlog. Die Positivliste wächst um
    `at` (UTC-Zeitpunkt `JJJJ-MM-TTThh:mm:ssZ`), der Fehlerkatalog um `login_refused`, `login_blocked`,
    `scheduler_halted`, `scheduler_busy` und `scheduler_state_invalid` (§7.3).
  - **Zugangsdaten (D191, Prüfung gegen D57 und D114):** Der Zeitplaner meldet sich nirgends an. `IMT_USER` und
    `IMT_PASS` bleiben in seiner Umgebung und gehen nur an das Kind `upb-sync-start`, nie in Argumente, Logs,
    State oder Konsole; er trägt beide in sein Register ein und startet keinen anderen Unterprozess. Die
    Sichtbarkeit bleibt die von D114 akzeptierte.
  - **Löschen (D195):** Die Löschsteuerung (H2–H4, verschwundene Inhalte, D172, D212) bleibt ein eigenes Paket (§5.6,
    [Plan deletion](plans/deletion.md)); bis dahin
    löscht auch der zeitgesteuerte Sync in `data/` nichts.
- **Pilot vor Gesamtstart:** Für den Pilot nur `docker compose up -d encode-videos` starten; der
  Gesamtstart `docker compose up -d` startet auch den Sync im Umfang der `.env` und folgt erst nach
  erfolgreichem Pilot (§8 Live).
- Jeder `upb-sync`-Lauf (auch der F-Kindlauf) hält die Ablagesperre exklusiv vom Start
  bis zum Ende; ein zweiter Sync läuft nie parallel. Der Kodierdienst nimmt sie nur für eine Übernahme
  und hält einen Sync höchstens so lange auf.
- Die Vorlage enthält `IMT_USER`, `IMT_PASS`, `SYNC_SOURCE` (leer = alle; `PANDA_COURSE`
  entfällt mit D500), `VIDEO_PRESET` (Standard `veryslow`), `VIDEO_THREADS`
  (Standard `auto`) und die optionalen `SYNC_UID`/`SYNC_GID`
  (Standard `1000:1000`), ab dem Kalender-Nachtrag (D96) auch `DAV_SERVER=`, `DAV_USER=` und `DAV_PASSWORD=""`
  (alle leer = Kalender aus; der Kommentar nennt `upb-sync` als Vorschlag für `DAV_USER`), ab dem Nachtrag Zeitplan
  auch `SYNC_SCHEDULE` (auskommentiert mit Standard `0 3 * * *`, D173, D190), ab dem Plan calendar-tweaks auch
  `SYNC_FACULTIES` (auskommentiert mit Standard `non-kw`, D342), ab dem Plan device-sync auch
  `SYNCTHING_DEVICES` (auskommentiert, leer; §5.7, D394, D426). Kurswahl erfordert `panda` und eine positive numerische ID.
  `VIDEO_PRESET` und `VIDEO_THREADS` erhält nur der Kodierdienst im Environment und prüft sie beim
  Start: leer oder fehlend gilt der Standard; jeder andere als die genannten Werte (exakt, klein geschrieben) beendet ihn vor dem Log mit
  Exit 4, ohne den Wert auszugeben (`Restarting`). Eine Änderung wirkt mit
  dem nächsten `docker compose up -d`, das den Dienst neu erstellt.
  Ungültige Auswahl- oder Identitätswerte werden im Compose-Startadapter
  vor Requests abgewiesen. `SYNC_DRY_RUN`, `--dry-run` (D158) und `VIDEO_MAX_MIB` samt Speichergrenze (D159)
  entfallen (Nachtrag 2026-11-05). Explizite CLI-Argumente ersetzen die Auswahl aus `.env`;
  der direkte Aufruf ist `upb-sync [--source panda|paul|uni-web] [--course <courseid>]`.
  `docker compose run --rm sync [Argumente]` nutzt denselben CLI-Pfad.
  Der gezielte PANDA-Pilot verwendet `--source panda --course <courseid>`: genau eine positive
  numerische ID, nur mit expliziter PANDA-Quelle. Erst nach vollständiger Kursinventur wird
  ausgewählt, vor Rollen-, Inhalts- und Medienabrufen. Unbekannte ID oder unvollständige
  Inventur → Exit 1 ohne Kursabruf; ungültiger Aufruf → Exit 4 vor Requests.
  Ohne Auswahl bleibt der Gesamtlauf erhalten. Kursinventur und Kalender bleiben global;
  die vollständige eindeutige Kurznamenzuordnung verhindert fremde Kursausgaben. Echte
  allgemeine Termine bleiben möglich. Ein Pilot belegt nur die ausgewählten Kursbereiche,
  keine Vollständigkeit aller Kurse und keine Löschfreigabe. Der globale Monatskalender-
  Abrufstand bleibt im ausgewählten Pilot unverändert, damit spätere Gesamtläufe fremde
  Kurstermine nachlesen.
- **Semesterfenster und Zusatzkurse (Nachtrag 2026-11-05, D170–D172; entschieden 2026-11-06, D212, D214, D215):**
  - `SYNC_SEMESTERS` (Standard `1`, ganze Zahl 1–99): Das Fenster umfasst das aktuelle Semester (`semester_of` beim
    Laufstart, Datum Europe/Berlin, Grenzen wie §5.3) und die N−1 Semester unmittelbar davor in der Folge
    … SS2026 < WS2026-27 < SS2027 …. `1` ist D11.
  - `SYNC_EXTRA_COURSES` (Standard leer): kommagetrennte positive PANDA-Kurs-IDs ohne Leerzeichen, höchstens 50,
    ohne Wiederholung. Jeder dieser Kurse wird zusätzlich abgerufen, unabhängig von seinem Semester, und liegt unter
    seinem eigenen Semester (§5.4 Zuordnung).
  - Ein Lauf ohne Kursauswahl ruft nach §5.4 ab: Kurse im Fenster oder später, `inprogress`, `unassigned/` und
    Zusatzkurse. Jeden anderen Kurs ruft er nicht ab; dazu je Kurs eine Zeile `info`, `step=course_skipped`,
    `comparison=outside_window`. Seine Termine aus ICS und Monatsansicht verwirft der Lauf wie die eines
    ausgeschlossenen Kurses; sein Terminbestand bleibt unverändert. Bis zur Löschsteuerung (AP G, §5.6) bleibt auch sein
    Ordner unverändert; danach gilt §5.4 Zeile 6 (D172): Löschen ohne Rückfrage (D212).
  - Eine Zusatz-ID, die nicht in der vollständig gelesenen Kursliste steht, ergibt je ID eine Zeile `warning`,
    `error=course_unknown`, `step=extra_course`, `ids=[<id>]`; kein Bereich, Exit-Code und Löschfreigaben bleiben.
  - `--course` wählt genau einen Kurs, unabhängig von Fenster und Zusatzkursen (`PANDA_COURSE` entfällt mit D500);
    beide sind dann wirkungslos. Mit `SYNC_SOURCE=paul` oder `uni-web` sind beide wirkungslos, kein Fehler. Der Umfang `scope`
    (D117) hängt nur von Quellen- und Kursauswahl ab.
  - `upb-sync` liest beide Werte selbst aus seiner Umgebung, auch bei expliziten CLI-Argumenten; ungültig → Exit 4
    (`invalid_call`) vor Requests. Compose gibt sie nur dem Sync und `validate-env` (`${SYNC_SEMESTERS:-1}`,
    `${SYNC_EXTRA_COURSES:-}`); `validate-env` prüft beide.
- **Fakultätsauswahl der Fristen-Regeln (Nachtrag 2026-11-08, D342 entschieden, D349 provisorisch; gilt ab der
  Umsetzung des [Plans calendar-tweaks](plans/calendar-tweaks.md)):** Nutzer: „Evt sollten wir non-kw,kw als option
  anbieten, default non-kw, mehre Einträge erlaubt mit Separator“.
  - `SYNC_FACULTIES` (Standard `non-kw`): die Werte `non-kw` und `kw`, kommagetrennt ohne Leerzeichen, jeder höchstens
    einmal, Reihenfolge gleichgültig (`non-kw`, `kw`, `non-kw,kw`, `kw,non-kw`). Leer gilt der Standard (Compose
    `${SYNC_FACULTIES:-non-kw}`). Wirkung: §3.1 „Fakultätsauswahl“.
  - `upb-sync` liest den Wert selbst aus seiner Umgebung, auch bei expliziten CLI-Argumenten; ungültig → Exit 4
    (`invalid_call`) vor Requests. Compose gibt ihn nur dem Sync und `validate-env`; `validate-env` prüft ihn und meldet
    einen Fehler nur mit dem Namen (`[validate-env] ERROR SYNC_FACULTIES: …`, D116), nie mit dem Wert.
  - Vorlage: auskommentiert `# SYNC_FACULTIES=non-kw` mit Erklärung darüber (D173); `env_checks.DEFAULTS` gleich.
    Ein Wechsel wirkt nach `docker compose up -d` ab dem nächsten Lauf, der Regeln berechnet; Löschen nach §5.6.
- **Aufbau der Vorlage (Nachtrag 2026-11-05, D173):** In `template.env` stehen genau die Variablen, die eine
  Compose-Datei interpoliert. Pflicht sind die, bei denen `validate-env` das Projekt stoppt, wenn sie in der `.env` fehlen (heute `IMT_USER`,
  `IMT_PASS`); sie stehen einkommentiert und leer (`IMT_USER=""`). Jede andere steht auskommentiert mit ihrem
  Compose-Standard (`# SYNC_SEMESTERS=1`, `# VIDEO_PRESET=veryslow`, `# SYNC_SOURCE=`, `# DAV_PASSWORD=""`), darüber
  eine Erklärung. Die drei `DAV_*` sind optional; zum Einschalten werden alle drei einkommentiert und gesetzt. Ein
  Test hält Compose-Ausdrücke, die Standards in `env_checks.DEFAULTS` (die `validate-env` und die Dienste für eine fehlende Variable verwenden) und Vorlage als Zeichenketten gleich. Bestehende `.env` bleiben gültig.
- **Zugangsdaten als Umgebungsvariablen (Nachtrag 2026-11-04, D112, D113, D114; ändert D57).** Gilt ab Schritt 1
  des [Plans calendar-sync](plans/calendar-sync.md) (§3a). Bis dahin wird die ganze `.env` als Datei-Secret
  `uni_credentials` eingebunden, und der Lader liest die zwei IMT-Zeilen in der unten genannten Grammatik (D57).
  - **Eine `.env`:** Der Operator pflegt weiter nur die `.env`; ihr Inhalt und die Grammatik der Werte bleiben
    gleich. `IMT_USER`, `IMT_PASS` und `DAV_PASSWORD` stehen einzeilig in doppelten Anführungszeichen: `\\`
    bedeutet Backslash, `\"` ein doppeltes Anführungszeichen und `$$` ein Dollarzeichen; `#` und einfache
    Anführungszeichen bleiben literal. Die Vorlage erklärt diese Grammatik. Kein `env_file`: Die `.env` geht nie als
    Ganzes in einen Container, außer der Nutzer gibt das ausdrücklich frei.
  - **Jeder Dienst nur seine Einträge** (D114), einzeln über `environment:`. Variablen mit heutigem Compose-Standard
    behalten ihn (`${SYNC_UID:-1000}`, `${SYNC_GID:-1000}`,
    mit Paket 3 `${VIDEO_PRESET:-veryslow}`, `${VIDEO_THREADS:-auto}`); alle übrigen stehen als `${VAR:-}`. Jeder
    Ausdruck hat einen Ersatzwert, Compose bricht also nie an einer fehlenden Variable ab. Zuordnung: der Sync `IMT_USER`, `IMT_PASS`, seine `SYNC_*`-Werte, der Kodierdienst
    `VIDEO_*`, der Kalenderdienst `DAV_SERVER`, `DAV_USER`, `DAV_PASSWORD`, `validate-env`
    alle geprüften Werte, die Initialisierung nur `SYNC_UID`/`SYNC_GID` als Argumente. Keine Compose-Secrets mit
    `environment`-Quelle: Sie scheitern mit `read_only: true` (Probe des Root, D113). `read_only` bleibt.
  - **Sichtbarkeit:** Die Werte stehen im Environment des Containers, also in `docker inspect` und
    `/proc/<pid>/environ`. Das sieht nur, wer Docker-Zugriff hat und die `.env` ohnehin lesen kann (vom Nutzer
    akzeptiert, D114). Nicht in Argumenten, Buildkontext oder Image.
  - **Lader:** Der Sync liest mit `SYNC_CREDENTIALS_FORMAT=env` (ersetzt `operator-env` ohne Übergang, D68)
    `IMT_USER` und `IMT_PASS` aus seiner Umgebung, trägt beide ins Register ein und entfernt sie danach aus
    `os.environ`. Leere Werte und Steuerzeichen werden vor Requests abgewiesen (`credentials_missing`).
    Anführungszeichen und Escapes wertet der Lader nicht mehr aus, das tut Compose beim Lesen der `.env`.
    Unterprozesse erhalten nie die Umgebung des Laufs (`ffmpeg` nur `PATH`). Im Dauerbetrieb (D191) hält der
    Zeitplaner `upb-sync-scheduler` beide Werte unverändert in seiner Umgebung und gibt sie nur an das Kind
    `upb-sync-start` weiter, das sie wie beschrieben lädt und entfernt. Der direkte CLI-Weg mit
    `SYNC_CREDENTIALS_FILE` und `user=…`/`password=…` bleibt unterstützt.
  - **Keine Werte in Ausgaben:** Die Anwendung loggt und schreibt keinen Wert aus der Umgebung, weder in Logs,
    `state/`, Ablage noch Konsolenausgabe; Logzeilen tragen nur feste Werte (z. B. `host=dav` im Kalenderdienst).
  - **Nachweis:** Dass Compose Werte mit Sonderzeichen (`$$`, `\"`, `\\`, `#`, `'`, Leerzeichen, Umlaut) über
    `${IMT_PASS:-}` bzw. `${DAV_PASSWORD:-}` bytegenau so in die Umgebung bringt, wie der bisherige Lader sie liest, belegt die Docker-Abnahme von
    Schritt 1 mit einem synthetischen Passwort. Scheitert der Nachweis, bleibt der Mount nach D57, und die Frage geht
    an den Nutzer.
  - **Einzelnes `$`:** Compose ersetzt ein einzelnes `$` in einem Wert still (Variable oder leer). Kein Prüfschritt
    kann das erkennen; die Vorlage verlangt deshalb `$$` für jedes Dollarzeichen (Plan calendar-sync R3).
  - **Umstieg:** Die `.env` bleibt unverändert; nur `compose.yaml` ändert sich, wirksam mit dem nächsten
    `docker compose up -d`. Overrides, die nur Volumes setzen (wie die Vorlage `docs/examples/compose.override.yaml`), sind nicht betroffen. Ein
    eigenes Override, das `uni_credentials` oder `SYNC_CREDENTIALS_FORMAT` setzt, muss diese Einträge entfernen.
  - Der Operator schützt seine `.env` und deren Sicherungen; Agenten prüfen keine echten Werte. Fehlt die `.env`,
    gelten alle Werte als leer, und `validate-env` stoppt das Projekt. Aufgelöste Compose-Ausgaben
    (`docker compose config`, `docker inspect`) und rohe Compose-Diagnosen sind keine freigegebenen Berichte.
- **Prüfung der `.env` vor jedem Start (Nachtrag 2026-11-04, D115, D116):** Der One-shot-Dienst `validate-env`
  läuft aus dem Util-Image `upb-sync-util:local` (§6.1) mit `network_mode: none`, `read_only`, ohne Volumes, Socket
  und Secrets. Er bekommt jede
  geprüfte Variable einzeln über `environment:`, mit demselben Ausdruck wie der nutzende Dienst (also auch mit dessen
  Standard); er prüft so den Wert, den der Dienst erhält. Kein `env_file`.
  - Je Variable gibt es eine benannte Prüfung auf Vorhandensein und Syntax, nicht auf Erreichbarkeit. Geprüft
    werden `IMT_USER`, `IMT_PASS`, `SYNC_SOURCE`,
    `VIDEO_PRESET`, `VIDEO_THREADS`, `SYNC_UID`, `SYNC_GID`, `DAV_SERVER`, `DAV_USER` und `DAV_PASSWORD`, ab dem
    Nachtrag Zeitplan auch `SYNC_SCHEDULE` (D190), ab dem Plan calendar-tweaks auch `SYNC_FACULTIES` (D342), ab dem Plan
    device-sync auch `SYNCTHING_DEVICES` (leer gültig; §5.7, D394) (die zwei alten
    Auswahlvariablen aus D77 entfallen mit D157, `SYNC_DRY_RUN` mit D158, `VIDEO_MAX_MIB` mit D159, `PANDA_COURSE` mit D500). Für die drei DAV-Werte gilt: alle
    leer → Kalender aus, Prüfung bestanden; mindestens einer gesetzt → jeder fehlende oder ungültige ist ein Fehler
    mit seinem Namen (Nutzer: „Missing=disabled, set but incomplete= error“, D115).
  - Alle Prüfungen laufen. Danach gibt der Dienst eine Zusammenfassung aus: je Fehler eine englische Zeile
    `[validate-env] ERROR <VARIABLE>: <Regel>` auf stderr, nie mit dem Wert. Bei einem Fehler endet er mit Exit 4.
  - `initialize-storage`, `sync`, `encode-videos` und `calendar-sync` hängen mit
    `condition: service_completed_successfully` von ihm ab. Ein Fehler stoppt also das ganze Projekt vor dem
    ersten Request, mit einer Meldung, die die Variable nennt.
  - Die Dienste prüfen ihre Werte beim Start weiter selbst, mit denselben Prüffunktionen (zweite Linie, Exit 4).
  - Details: [Plan calendar-sync](plans/calendar-sync.md) §3b.
- `data/`, `logs/` und `state/` bleiben unter ihren bisherigen Containerpfaden
  persistent und consumer-unabhängig, standardmäßig in drei benannten Volumes (Volume `submissions` entfällt,
  D154; Aufräumen nur durch den Nutzer nach [Plan user-decisions](plans/user-decisions.md) §3.4). Nur der
  netzlose Initialisierungsjob läuft als root und richtet frische, leere Wurzeln (Volumes, im Opt-in unten die
  Hostordner) mit Modus `0750` für die Runtime-UID/GID ein; keine rekursive Rechteänderung. Der Sync bleibt
  nicht-root mit schreibgeschütztem Root-Dateisystem und ohne Capabilities. Falsche Rechte
  werden vor Requests gemeldet. Bis zur Umsetzung von D114 muss die UID/GID auch das nur gelesene Datei-Secret
  `.env` lesen können; bei restriktiver `.env` eines anderen Hostnutzers sind die beiden Werte anzupassen. Danach
  liest kein Container mehr die `.env`.
  `services/sync/config/deadline-rules.yaml` kommt als schreibgeschützte Compose-Config aus dem Checkout.
- **Hostordner statt Volumes (Opt-in; Nachtrag 2026-11-23, D580–D583, Plan [host-folders](plans/host-folders.md), Ort nach D583 `.local/export`;
  ersetzt `create_host_path: false` und „der root-Job sieht sie nicht“):** Die Vorlage
  `docs/examples/compose.override.yaml` bindet `./.local/export/data`, `./.local/export/logs` und `./.local/export/state` statt der drei
  Volumes ein: in Sync, Kodierdienst und `initialize-storage` alle drei, im Kalenderdienst `logs/` und `state/`, in
  `validate-env` nur `logs/`, in `syncthing-init` und (nur lesend) `syncthing` nur `data/`. Der Operator kopiert sie
  als `compose.override.yaml` in den Repository-Root (Compose lädt sie automatisch) oder nennt sie direkt in
  `COMPOSE_FILE=compose.yaml:docs/examples/compose.override.yaml`; relative Quellen gelten in beiden Fällen gegen den
  Root (D432).
  - Jeder Bind hat `create_host_path: true`: Einen fehlenden Ordner legt Docker beim ersten `docker compose up -d`
    als root mit Modus 0755 an; auf einem frischen Klon entstehen auch `.local/` und `.local/export/` als root
    (0755, Abhilfe `docs/operations.md`). Ein eigener Init-Dienst könnte das
    nicht vorher tun, weil Compose alle Container anlegt, bevor es einen startet (Proben im Plan).
  - Der root-Job sieht im Opt-in die drei Hostwurzeln und behandelt sie wie Volume-Wurzeln: Eine leere, root-eigene
    Wurzel erhält Modus 0750 und dann `SYNC_UID:SYNC_GID`. Eine Wurzel, die schon `SYNC_UID:SYNC_GID` mit genau 0750
    gehört, prüft er nur und lässt sie samt Inhalt unverändert. Alles andere (anderer Eigentümer oder Modus, belegt
    und root-eigen) stoppt das Projekt mit `directory_not_writable` (Exit 4). Ein Symlink als Hostquelle bleibt
    unerkannt: Der Daemon löst ihn auf, der Job sieht im Container nur das Ziel und behandelt es wie eine Wurzel (nicht
    abgesichert). Nichts rekursiv, kein
    Umeignen von Inhalt, keine neue Capability, kein neuer Dienst. Er läuft bei jedem `up`; die Bedingung gilt also
    dauerhaft.
  - Vorhandene Bestände werden weiter weder importiert noch umgeownt: Ein Wechsel von den Volumes zu Hostordnern
    beginnt leer, und der nächste Sync lädt neu. Bei schon eingerichtetem
    Gerätesync legt der Operator die Marker in `.local/export/data/` erst nach dem Neuladen an (sonst meldete Syncthing die fehlenden Dateien
    als gelöscht, vgl. „folder marker missing“ in §5.7).
  - Grenzen: Ein falscher Pfad (anderer Checkout, andere Pfadsicht des Docker-Daemons) legt still einen leeren Baum
    an, statt abzubrechen. `SYNC_UID`/`SYNC_GID` sind am besten die IDs des Hostnutzers; sonst kann er sie nur als Mitglied der Gruppe `SYNC_GID` lesen (rootful Docker; unter rootless Docker oder
    userns-remap gehören sie einer Sub-UID).
  - Wer eine eigene Kopie des Overrides nutzt, ergänzt den Kodierdienst ebenso; fehlt er dort, meldet der Sync
    `encoding_service_missing`.

  Ohne dieses Opt-in verwenden neue Deployments benannte Volumes. Ein weiterer `up` bzw. ein Rebuild verwendet
  dieselben Volumes bzw. Ordner; kein Löschen mit `down -v`.
- Exit-Codes: `0` = alle Bereiche vollständig; `1` = Fehler oder ein Bereich
  unvollständig; `2` = vollständig, aber Löschungen nach H2/H3 zurückgestellt (ab AP G auch nach M und dem Fensterschutz, §5.6, D292); ab dem Nachtrag Zeitplan `3` =
  Anmeldung abgewiesen (`login_refused` oder `password_expired`, D194), vor 1 und 2.
  `4` = Lauf nicht startbar, bevor ein Request rausgeht: ungültiger Aufruf, fehlende oder
  zu kurze Zugangsdaten, nicht vorbereitete oder nicht beschreibbare Verzeichnisse (D48),
  ab dem Nachtrag 2026-11-03 auch eine länger als 10 min belegte Ablagesperre (`storage_blocked`;
  Vertragsänderung: Exit 4 nach 10 min Sperrwartezeit), ab Paket
  repo-layout auch ein altes Mount-Ziel im Container (`old_mount_path`, D131, §6.1); die Fälle `env_renamed` und
  `directory_renamed` aus D77 entfallen mit D157.
  `130` bzw. `143` = Lauf durch SIGINT bzw. SIGTERM abgebrochen (128 + Signalnummer, D72): Der Sync
  beendet sich geordnet, schreibt `run_aborted` und `run_end` ins Log, vermerkt den Lauf nicht in
  `state/` und löscht nichts. Kommt das Signal vor dem Öffnen des Logs (Verzeichnisprüfung, Warten auf die
  Ablagesperre), steht die Zeile nur auf stderr. Weitere Signale während des Beendens werden ignoriert,
  ebenso ein Signal nach Beginn des regulären Laufabschlusses (Vermerk und `run_end`).
  Dies sind Prozesscodes; der Compose-Client bei `up` hat eine eigene Exit-Semantik.
  Der Bereich `panda:encoding` ist unvollständig (Exit 1), wenn ein noch nicht gemeldeter verworfener
  Auftrag eines Kurses dieses Laufs vorliegt (D63, mit Kurs/cmid im Bericht; Gemeldet-Marke je Kurs in
  `state.json`, die nur PANDA-Läufe für ihre ausgewerteten Kurse setzen), oder bei offenem
  Auftrag ohne aktiven Kodierdienst (`encoding_service_missing`, `encoding_service_silent`). Derselbe Lauf hat das
  Original schon neu eingereiht; gelingt die Kodierung, endet der nächste Lauf wieder mit 0. Offene
  Aufträge bei aktivem Dienst und Wiederholungsmeldungen ändern den Exit-Code nicht.
- **Build-Kennung (Nachtrag 2026-11-03, D65):** Die Images von Sync und Kodierdienst tragen die Paketversion
  und den Commit des Builds. Ihre `Dockerfile.dockerignore` lässt aus `.git/` nur `HEAD`, `refs/` und
  `packed-refs` zu; eine eigene Build-Stage liest daraus ohne git-Binary den Commit und gibt nur ihn an das
  Runtime-Image weiter, nie Ref-Namen oder `.git`-Dateien. Ist er nicht ermittelbar (Worktree mit `.git` als Datei, fehlender oder
  ungültiger Ref), steht dort `unknown`; der Build scheitert daran nie. Ungespeicherte Änderungen sind nicht
  erkennbar (akzeptiert). `run_start` und `service_start` loggen `version` und `commit`; der F-Bericht
  übernimmt beide aus `run_start`.
- Der F-Einstieg läuft im Image: `docker compose run --rm --entrypoint upb-sync-live-check sync
  --source panda --course <courseid>`. Er startet genau einen Quelllauf als Kindprozess über
  `upb-sync-start` mit expliziten CLI-Argumenten und dessen früher RAM-Prüfung, ohne Docker im
  Container. PAUL und Uni-Web laufen jeweils mit `--source paul` bzw.
  `--source uni-web`, ohne Kursargument. Kein automatischer Neustart oder weiterer Login.
  Für `--report <logdatei>` ein vorhandenes Image voraussetzen und zusätzlich
  `--no-deps --pull never` verwenden: ausschließlich vorhandenes Volume-Log auswerten,
  ohne Build, Pull, Initialisierung, Quelllauf oder Zugangsladung. Die durchgereichten
  Umgebungswerte allein laden keine Zugangsdaten. Hilfe im gebauten Image ist auch ohne `.env` und Mounts
  über `docker run --rm upb-sync:local --help` verfügbar. Host-uv/Python entfällt.
  Ein konkreter Liveauftrag und die Secretbereitstellung durch den Operator bleiben nötig.
- Der Bericht enthält nur feste Quellen-/Bereichstypen, Zustände/Fehlercodes, numerische
  IDs und Zähler: Requests je Regel, alle Ablehnungen (auch ohne Regel), erfolgreiche
  ffmpeg-Aufrufe/-Dauern und tatsächlich bestätigte Mediendateien. Seit D58 nennt er zusätzlich
  ausstehende Videos je Kurs und den Kodierstand (offen, verworfen, Dienst); sein ffmpeg-Zähler bleibt
  dann 0, weil `ffmpeg` nur im Kodierdienst läuft (Belege im Dienstlog, §7.1). Wandzeit stammt aus
  den Logzeitstempeln; Bodytransfer und RAM-Spitze bleiben ohne Messung `not_measured`.
  Bereichsabschlüsse nutzen die vorhandene typisierte Log-Positivliste; Namen werden vor
  dem Loggen klassifiziert. Der Einstieg korreliert ein neues Log mit der ausschließlich
  für diesen Container erzeugten `SYNC_RUN_ID` (16 kleine Hexziffern, ungeprüft → Exit 4).
  Pflichtfelder/Quellregelzugehörigkeit und ein fester Abschluss mit tatsächlichen
  Request-/Ablehnungszahlen sichern den Gegenabgleich. `chain_ended` und
  `destination_read_only` sind geprüfte Nicht-Requests. Fehlende/ungültige Belege bleiben
  unvollständig; rohe externe Ausgabe wird verworfen.
  Quellfehler-/Signalstatus bleibt erhalten, fehlender Beleg macht Quellerfolg zu Exit 1.
  Der Bericht darf an Agenten gehen und bleibt lokal unversioniert. UI-/Geräteabnahme und
  private Hash-/Reparaturproben werden weiterhin durch den Operator nach AP F geführt.

### 6.1 Aufbau, Images und Name UPB Sync (Nachtrag 2026-11-04, D120–D134; Paket repo-layout)

<!-- rl8-old-names:begin -->

Gilt ab der Umsetzung des [Plans repo-layout](plans/repo-layout.md), direkt nach Paket 3 und vor Paket 4 und der
Umsetzung des Kalenders (D123). Bis dahin gilt §6 unverändert.

- **Name (D124, D125, D128):** Das Projekt heißt UPB Sync; PANDA bleibt der Name des Quellsystems. Was das
  Projekt meint, heißt `upb-sync`: Compose-Projekt (`name: upb-sync`, nicht mehr der Verzeichnisname), Volumes
  `upb-sync_data`, `upb-sync_logs`, `upb-sync_state` (`upb-sync_submissions` entfällt mit D154), Befehle `upb-sync` (bisher
  `panda-sync`), `upb-sync-start` (bisher `panda-start`), `upb-sync-live-check` (bisher `panda-live-check`),
  Image-Nutzer `upb-sync` mit UID/GID 1000, Kompaktzeile `[upb-sync][INFO|WARN|ERROR]` (§7.3), Containerpfade
  `/srv/upb-sync/{data,logs,state,config}` statt `/srv/panda/…` (D131; `submissions` entfällt mit D154). Dienstnamen
  `initialize-storage`, `sync`, `encode-videos` und die Befehle `initialize-storage`, `encode-videos` bleiben.
  Quellname `panda`, Hosts, Regel-IDs und Bereiche `panda:…` bleiben (System). Einordnung je Vorkommen:
  Plan §9.1.
- **Env-Variablen (D129, D133):** `SYNC_SOURCE` (bisher `PANDA_SOURCE`), `SYNC_DRY_RUN` (bisher `PANDA_DRY_RUN`; entfällt mit D158),
  `VIDEO_MAX_MIB` (bisher `PANDA_VIDEO_MAX_MIB`; entfällt mit D159), `SYNC_ROOT`, `SYNC_RUN_ID`, `SYNC_CREDENTIALS_FILE`,
  `SYNC_CREDENTIALS_FORMAT` (bisher mit `PANDA_`); `PANDA_COURSE` bleibt (PANDA-Kurs-ID; entfällt mit D500). Werte, Standards und
  Prüfungen bleiben. Alte Namen werden weder gelesen noch erkannt (D133): Ein verbliebener alter Name in der
  `.env` ist wirkungslos, es gilt der Standard des neuen Namens. Die Erkennung der zwei alten Auswahlvariablen
  aus D77 entfällt mit D157.
- **Altes Mount-Ziel (D131):** Existiert `/srv/panda` im Container (nur durch ein Override mit altem Ziel),
  enden `upb-sync` (auch über `upb-sync-start` und den Live-Check) und `encode-videos` nach dem Einlesen der
  Argumente und vor Ablagesperre, Log und Requests mit Exit 4 und dem Fehlercode `old_mount_path` (erweitert
  D48); `--help` bleibt verfügbar.
- **Repository (D120, D126):** Im Root liegen nur die Einträge aus Plan §3 (ein Test prüft die Liste). Jeder
  Dienst bzw. jedes Image hat einen Ordner unter `services/` mit `Dockerfile`, `Dockerfile.dockerignore`,
  `compose.yaml` und einem uv-Member (`pyproject.toml`, `src/`, `tests/`). Gemeinsamer Code liegt im Member `packages/core/` (`upb-sync-core`, D122). Ausnahme ab dem Plan device-sync:
  `services/syncthing/` baut nur auf dem offiziellen Syncthing-Image auf und hat kein uv-Member (§5.7, D391); die
  Root-`pyproject.toml` nimmt es per `exclude` aus dem Workspace aus. Ein `uv.lock` im
  virtuellen Workspace-Root. Entwicklung: `uv sync` und der Suite-Befehl bleiben gleich und laufen aus dem Root
  über alle Members.
- **Images (D121, D127, D132):** je Dienst ein Image: `upb-sync:local` (Sync, ohne `ffmpeg`),
  `upb-sync-encode-videos:local` (Kodierdienst, einziges Image mit `ffmpeg`) und das Util-Image
  `upb-sync-util:local` für netzlose One-shot-Hilfsjobs ohne eigene Abhängigkeiten (`initialize-storage`, mit
  dem Kalender `validate-env`). Buildkontext ist der Repository-Root; je Dockerfile lässt eine eigene
  `Dockerfile.dockerignore` nur Root-`pyproject.toml`, `uv.lock`, `packages/core/`, den eigenen Dienstordner und
  für die Build-Kennung (§6, D65) `.git/HEAD`, `refs/`, `packed-refs` zu; `.env`-Dateien nie. Die
  Root-`.dockerignore` schließt alles aus.
- **Compose (D120, D127):** `docker compose` aus dem Root bedient alle Dienste wie bisher; die Root-`compose.yaml`
  enthält nur `name: upb-sync` und `include:` der Dienstdateien. Jede Dienstdatei deklariert die Volumes,
  Configs und Secrets, die sie nutzt, und setzt dieselben Sicherheitswerte wie bisher (`read_only`,
  `network_mode`, `cap_drop`, `cap_add`, `security_opt`, `user`, `init`, `restart`, `tmpfs`). Betrieb nur aus
  dem Root. Eine Dienstdatei allein dient Entwicklung und Ansicht: `docker compose --env-file .env -f
  services/<dienst>/compose.yaml …`; ohne `--env-file` liest Compose die Root-`.env` nicht, und mit `-f` lädt es
  das Root-`compose.override.yaml` nicht. Bei Bind-Mounts liefe ein so gestarteter Dienst gegen die leeren
  benannten Volumes; das Override gehört dann in die Root-Zeile `COMPOSE_FILE` (Dienstdateien und Vorlage allein ergeben kein vollständiges Compose-Projekt). Hostordner: `docs/examples/compose.override.yaml` als `compose.override.yaml`
  in den Root kopieren (ersetzt `compose.bind.yaml` und die `COMPOSE_FILE`-Zeile) oder, seit dem Nachtrag
  2026-11-23 (§6, D582), direkt in `COMPOSE_FILE` nennen; `compose.override.yaml` ist
  ignoriert. Die Regeldatei liegt unter `services/sync/config/deadline-rules.yaml`.
- **Umstieg (D125):** Die neuen Volumes beginnen leer; die alten `panda_*` werden nie gelesen und nicht
  migriert. Bei Bind-Mounts (Override) bleibt der Bestand in den Hostverzeichnissen. Bei benannten Volumes lädt
  der nächste Sync alles neu, was die Quellen noch zeigen. Eigene Abgaben (D13, D39), nicht mehr angezeigte
  Bewertungen und Reviews (D40) und die Kodierwarteschlange in den alten Volumes gehen mit dem Aufräumen
  verloren; der Nutzer hat das Löschen ohne Prüfung und Kopie gewählt (D130, akzeptiertes Risiko, D13 und D40
  gelten für diesen Löschschritt nicht). Reihenfolge (alten Stand mit `docker compose down` stoppen, `.env` nach
  D129, Override-Ziele nach D131, `docker compose up -d`) und der Aufräumbefehl `docker volume rm panda_data
  panda_logs panda_state panda_submissions`, den nur der Nutzer ausführt, stehen im Plan §10; `docs/operations.md` verweist darauf.
- **Ersetzte Aussagen** (die Umsetzung passt sie an, Plan §11): §6 Kodierdienst „aus demselben Image“,
  §6 Kalender „eigener Dienst `calendar-sync` aus demselben Image“ (wird eigenes Image, Plan §12.2) und
  `validate-env` „aus demselben Image“ (wird das Util-Image); §6 `compose.bind.yaml` und `COMPOSE_FILE`-Opt-in;
  `config/deadline-rules.yaml` aus dem Checkout (§1, §3.1, §6); `panda-sync`, `panda-start`,
  `panda-live-check`, `panda-sync:local`, die Env-Namen nach D129/D133 und `/srv/panda` in §6, §7.3, §8 und
  §9 (O12);
  Präfix der Kompaktzeile und `old_mount_path` im Fehlerkatalog (Gruppe „Lauf und Aufruf“) in §7.3; Exit 4
  um `old_mount_path` in §6.
<!-- rl8-old-names:end -->

### 6.2 Optionales Uni-VPN für ViMP (Nachtrag 2026-11-08, D430–D440; Plan [vpn](plans/vpn.md))

Anlass: ViMP (`videos.uni-paderborn.de`) ist derzeit nur aus dem Uni-Netz erreichbar; der Server bekommt auf TCP 443
„Connection refused“, PANDA geht (D430). Nutzer (2026-11-08): „… wir sollten sie nur optional einbauen (extra
compose.yml die ich in die .env mit reinpacke) …“; Wortlaut bei D430. Gilt ab der Umsetzung des Plans vpn. Ohne
Zusatzdatei gilt alles Übrige dieser Spec unverändert.

- **Zweck und Umfang (D431, D440; nur ViMP vom Nutzer entschieden 2026-11-08, F-VPN3):** Ein Dienst `vpn` hält eine OpenVPN-Verbindung zum Uni-VPN. Steht der Tunnel,
  laufen Verbindungen zu den bekannten IPv4-Adressen von `videos.uni-paderborn.de` durch ihn. PANDA, PAUL, Uni-Web
  und YouTube gehen weiter direkt. Tunnelrouten gibt es nur für die aufgelösten ViMP-Zieladressen; ein anderer Name,
  der auf dieselbe Adresse auflöst, ginge ebenfalls durch den Tunnel (Routing kennt nur Adressen, D437). Steht er nicht, oder ist eine Adresse
  noch nicht bekannt, geht auch ViMP direkt wie ohne VPN. Der Sync teilt dafür den Netz-Namespace von `vpn` (`network_mode: service:vpn`). Am Sync ändert
  sich kein Code: Request-Policy, Client, TLS und DNS bleiben gleich.
- **Kein anderer Dienst im Tunnel (D431):** Nur `sync` hängt an `vpn`, auch für `docker compose exec sync …` und
  `docker compose run sync …`, etwa den Live-Check. `encode-videos`, `validate-env` und `initialize-storage` bleiben
  ohne Netz. `calendar-sync` und die Syncthing-Dienste behalten ihr eigenes Netz.
- **Ein- und ausschalten (D432):** Die Zusatzdatei `services/vpn/compose.yaml` steht nicht im `include:` der
  Root-`compose.yaml`. Eingeschaltet wird sie mit `COMPOSE_FILE=compose.yaml:services/vpn/compose.yaml` in der
  `.env`. Mit Hostordnern (§6, Nachtrag 2026-11-23, D582) kommen beide Vorlagen in die Zeile, weil Compose das
  Override bei gesetztem `COMPOSE_FILE` nicht mehr selbst lädt, die VPN-Vorlage ans Ende (D510): direkt
  `COMPOSE_FILE=compose.yaml:docs/examples/compose.override.yaml:services/vpn/compose.yaml:docs/examples/compose.vpn.override.yaml`,
  mit Kopien im Root `COMPOSE_FILE=compose.yaml:compose.override.yaml:services/vpn/compose.yaml:compose.vpn.override.yaml`.
  Fehlt die VPN-Vorlage, binden `vpn-init` und `vpn` weiter das Volume `logs`, das im Opt-in niemand einrichtet; die
  Zeilen von `vpn` landen dann nicht in `./.local/export/logs/vpn/`, und in einem nie eingerichteten Volume meldet `vpn-init`
  `vpn_log_unavailable` (bestmöglich, `vpn` läuft weiter und schreibt nach `docker compose logs vpn`).
  Die Datei definiert `vpn` und den One-shot `vpn-init` (D510) und ergänzt am Dienst `sync` nur
  `network_mode: service:vpn` und `depends_on: {vpn: {condition: service_started, restart: true}}`. Der Sync
  startet also auch ohne stehenden Tunnel. Allein ist sie nicht nutzbar (Ausnahme zu §6.1 „Eine Dienstdatei
  allein“); ihre Pfade gelten relativ zum Repository-Root. Ausschalten: `services/vpn/compose.yaml` und die VPN-Vorlage aus der Zeile streichen (mit Hostordnern direkt bleibt
  `compose.yaml:docs/examples/compose.override.yaml`, mit Kopie die Zeile entfernen), dann `docker compose up -d
  --remove-orphans`. Die Vorlage nennt `# COMPOSE_FILE=` auskommentiert mit leerem Standard.
- **Image und Rechte (D433):** `upb-sync-vpn:local` aus `services/vpn/Dockerfile`. Basis ist `alpine:3.22` mit
  Digest; dazu kommen `openvpn`, `iproute2` und `openssl` mit festen Versionen, vier POSIX-sh-Skripte
  (`start_vpn.sh`, `report_vpn_state.sh`, `log_vpn_event.sh`, `prepare_vpn_logs.sh`) und `config/upb-vpn.ovpn`. Es gibt kein uv-Member (Ausnahme zu §6.1 wie
  Syncthing). Der Dienst läuft so:
  - als root im Container, aber mit `cap_drop: [ALL]` und genau `cap_add: [NET_ADMIN]`;
  - mit `devices: [/dev/net/tun]`, `read_only: true`, `no-new-privileges`, `init: true` und
    `restart: unless-stopped`;
  - mit `tmpfs` unter `/run/vpn` (0700), dem Volume `logs` und der Zusatzgruppe `SYNC_GID` (`group_add`, D510),
    ohne weitere Volumes, Ports oder Socket.

  `vpn-init` aus demselben Image läuft vorher als `SYNC_UID:SYNC_GID` ohne Netz und Capabilities und legt nur
  `logs/vpn/` mit 2770 an (D510).

  Ohne `/dev/net/tun` auf dem Host scheitert sein Start mit einer Docker-Meldung.
- **Konfiguration (D431, D437):** `config/upb-vpn.ovpn` ist die Universitätsdatei „Config Version 4.2“ vom
  2025-12-03 (Server `vpn.uni-paderborn.de`, UDP 1194, eingebettete CA). Sie weicht nur in diesen Punkten ab, und ein
  Test prüft genau diese Liste:
  - `redirect-gateway` und `pkcs12` auskommentiert (so nennt die Universitätsdatei selbst den Split-Tunnel);
  - `verb 1` statt `verb 3`, dazu am Ende `route-nopull`, `connect-retry 60 600` und `connect-retry-max 3`.

  Die Hostrouten übergibt `start_vpn.sh` je aufgelöster Adresse als `--route <ip> 255.255.255.255 vpn_gateway`,
  dazu immer `--providers legacy default` (auch eine `.p12` mit RC2, Probe P9), `--tmp-dir /run/vpn` und den Hook
  mit Pfad (D491). Vom Server gesendete Routen und DNS-Server gelten nicht (Probe P3: OpenVPN verwirft sie mit
  „option … cannot be used in this context“). `/etc/resolv.conf` bleibt Dockers Resolver, sodass Sync
  und `vpn` dieselben Adressen sehen.
- **Zugangsdaten (D434):** Das Uni-VPN nutzt das Netzwerkzertifikat aus dem Serviceportal (PKCS#12) und dessen
  Importpasswort, nicht `IMT_USER`/`IMT_PASS`. In der `.env` stehen dafür `VPN_CERTIFICATE` und
  `VPN_CERTIFICATE_PASSWORD` (Doublequote-Syntax wie `IMT_PASS`).
  - **Eingabeformen (D511):** `VPN_CERTIFICATE` ist immer das Base64 der Datei: eine PKCS#12-Datei (`.p12`/`.pfx`,
    modern oder Legacy) oder eine PEM-Datei mit Zertifikat und privatem Schlüssel (weitere Zertifikate erlaubt).
    Leerraum und Zeilenumbrüche im Wert zählen nicht; Compose liest einen umbrochenen Wert aber nur in Doublequotes
    und behält ohne Quotes still nur die erste Zeile. Ein PEM-Schlüssel ist mit dem Passwort verschlüsselt oder
    unverschlüsselt; dann darf `VPN_CERTIFICATE_PASSWORD` leer bleiben. Eine `.p12` braucht ihr Importpasswort.
  - Nur `vpn` und `validate-env` erhalten diese Werte, einzeln über `environment:`. `vpn` erhält keine
    IMT-Zugangsdaten, und der Sync erhält keinen VPN-Wert.
  - `start_vpn.sh` schreibt als Erstes, bevor es einen Kindprozess startet, beide Werte nur mit Shell-Builtins nach
    `/run/vpn` (0600, Passwort nach `/run/vpn/certificate-password`) und entfernt sie aus seiner Umgebung. Erst
    danach entfernt `tr` den Leerraum aus der Datei, und das Skript dekodiert und prüft. Eine PEM-Datei wird zur `.p12` mit frischem Zufallspasswort (D511); OpenVPN
    bekommt immer `/run/vpn/certificate.p12` und `/run/vpn/certificate-password`. An `openssl` (mit `-legacy`) und
    `openvpn` gehen die Werte nur als Dateipfad (`-passin file:`, `--askpass`), nie als Argument.
  - Grenze wie D114: Werte aus `environment:` bleiben in `docker inspect` von `vpn` und `validate-env` sichtbar. Das
    `unset` hält sie nur aus der Umgebung der Kindprozesse (`openssl`, `openvpn`, Hooks, Log-Helfer, `tr`).
  - Das erweitert die Ausnahme D57 um genau diese zwei Werte; vom Nutzer so entschieden (2026-11-08, „VPN, ja sollte erst mal passen.“, F-VPN1).
    AGENTS.md wird in der Umsetzung entsprechend ergänzt (Wortlaut im Plan vpn §12).
- **Prüfung der `.env` (D434, D116, D512):** `validate-env` prüft immer beide Werte. Sind beide leer, ist das gültig
  (VPN nicht eingerichtet). Ein Passwort ohne Zertifikat ist ein Fehler, ebenso ein Zertifikat ohne Passwort, außer
  bei einer PEM-Datei mit unverschlüsseltem Schlüssel.
  - `VPN_CERTIFICATE` ist ohne Leerraum Standard-Base64 von 1 bis 65 536 Bytes. Dekodiert ist es eine DER-Folge mit
    Version 3 (PKCS#12), deren Länge zum Kopf passt, oder PEM mit Zertifikat und privatem Schlüssel.
  - `VPN_CERTIFICATE_PASSWORD` folgt der Regel von `IMT_PASS` und muss den MAC einer `.p12` bestätigen
    (RFC 7292, ohne Entschlüsselung). Ohne MAC, mit PBMAC1, mit mehr als 1 000 000 MAC-Iterationen oder bei einer
    Struktur, die nicht RFC 7292 entspricht, trifft `validate-env` dazu keine Aussage; dann entscheidet `vpn`.
  - Meldungen nennen nur den Namen, die Regel und am Ende in Klammern die Klasse aus der Vorprüfung von `vpn`
    (`credentials_missing`, `certificate_not_base64`, `certificate_truncated`, `certificate_format_unknown`,
    `certificate_key_missing`, `certificate_password_wrong`). Ablauf, ein fehlender Schlüssel in einer `.p12`, das
    Passwort eines PEM-Schlüssels und die Zugehörigkeit von Zertifikat und Schlüssel prüft nur `vpn`: Sie brauchen
    Entschlüsselung bzw. die Uhr, und ein später abgelaufenes Zertifikat soll nicht das ganze Projekt stoppen. Sind
    beide leer, obwohl die Zusatzdatei aktiv ist, hält `vpn` mit `credentials_missing`.
- **Verbindung und Fehlerbild (D435, D440):**
  - **Routen:** Je Runde löst `start_vpn.sh` die IPv4-Adressen von `videos.uni-paderborn.de` neu auf und übergibt
    sie OpenVPN als Hostrouten (bestmöglich, keine Garantie). Durch den Tunnel geht ViMP nur über IPv4; ein
    IPv6-Weg (AAAA) ginge direkt.
  - **Ohne Tunnel direkt (D440):** Steht der Tunnel nicht, etwa beim Start, nach einem Abbruch oder im Halt, oder
    hat ViMP eine noch unbekannte Adresse, geht der Sync direkt wie ohne VPN. Es gibt keine Sperre des Direktwegs
    und kein Versprechen dazu. ViMP-Inhalte sind öffentlich. Solange die Uni den Direktweg abweist, zeigt sich das
    wie heute als `connect_error` bzw. D373 (`host_unreachable`), und alle übrigen Quellen laufen weiter. Ist die
    Sperre aufgehoben, ist der Direktweg der gewünschte.
  - **Lebensdauer:** Der Dienst endet nur auf SIGTERM oder SIGINT, nie wegen eines VPN-Fehlers, weil der Sync mit
    ihm sein Netz verlöre. Der Healthcheck ist nur bei stehendem Tunnel gesund (`docker compose ps`).
  - **Runden:** Eine Runde ist ein OpenVPN-Prozess. Wegen `auth-nocache` der Universitätsdatei endet OpenVPN bei
    jedem eigenen Neustart (nach `ping-restart` oder einem gescheiterten Versuch, Probe P8, D491); eine Runde ist
    damit ein Verbindungsversuch, `connect-retry-max 3` bleibt die obere Grenze. Nach einem Tunnelverlust folgt
    sofort die nächste Runde. Endet eine Runde ohne Aufbau, wartet der Dienst 15 min. Jede weitere Pause ist doppelt
    so lang, höchstens 6 h. Ein Aufbau setzt das zurück.
  - **Frist und Halt:** Der Anker ist der Start bzw. ein HUP, danach jeder tatsächliche Tunnelverlust. Den Zeitpunkt
    schreibt der Hook `report_vpn_state.sh down`. Steht der Tunnel 72 h lang nicht, hält der Dienst
    (`vpn_halted reason=no_connection`). Der Überwacher prüft das alle 10 s, in Runden wie in Pausen; einen noch
    intern wiederholenden `openvpn` beendet er.
  - **Wiederaufnahme:** `docker compose kill -s HUP vpn` beendet eine Pause oder einen Halt sofort. Die Werte stehen
    sichtbar in `command:` (`--first-pause 900 --max-pause 21600 --give-up-after 259200 videos.uni-paderborn.de`).
  - **Vorprüfung ohne Netz (D491, D512):** Beim Start einmal die Form, vor jeder Runde Öffnen und Ablauf. Jeder
    Fehler führt zum sofortigen Halt mit genau einem Grund, ohne Paket an den VPN-Server: `credentials_missing`,
    `certificate_not_base64`, `certificate_truncated`, `certificate_format_unknown`, `certificate_password_wrong`,
    `certificate_key_missing`, `certificate_expired`. Nach HUP gilt derselbe Grund, solange die Werte gleich
    bleiben; neue Werte brauchen `docker compose up -d`.
  - **IMT-Sperre:** Das VPN nutzt das IMT-Passwort nicht. Seine Fehlversuche berühren `login_refused` und die
    Sperre aus §6 (D194) nicht [V, O29].
- **Dauerbetrieb (D438):** Der Tunnel steht dauerhaft, damit geplante, nachgeholte und Handläufe ViMP erreichen. Er
  trägt nur ViMP-Verkehr und Keepalives. Vom Nutzer so entschieden (2026-11-08, F-VPN2). Ob eine Verbindung je
  Person die VPN-Sitzung auf den Geräten des Nutzers verdrängt, zeigt der Live-Check L-VPN4 (O29).
- **Logs (D436, D510):** Eigene Zeilen stehen in `docker compose logs vpn` und mit UTC-Zeit in
  `logs/vpn/console-<JJJJ-MM-TT>.log` (höchstens 4 MiB je Tag, Schlusszeile `vpn_log_truncated`, 14 Tage, Datei
  0640); OpenVPNs eigene Ausgabe nur in `docker compose logs vpn`.
  - Eigene Zeilen sind fest: `[upb-sync-vpn][INFO|WARN|ERROR] <ereignis>`. Ereignisse sind `vpn_starting`,
    `vpn_connected routes=<n>`, `vpn_disconnected`, `vpn_round_failed pause=<s>`, `vpn_retry_requested`,
    `vpn_halted reason=<grund>`, `vpn_log_unavailable`, `vpn_log_truncated` und `vpn_invalid_call`. Sie enthalten
    keine Adressen und keine Werte aus der Umgebung; `log_vpn_event.sh` nimmt nur Kleinbuchstaben, Ziffern, `_`,
    `=` und einzelne Leerzeichen an.
  - OpenVPN läuft mit `verb 1`. Seine Zeilen nennen Version, Hinweise, Adresse und CN des Servers, die Namen
    verworfener Push-Optionen und die Tunneladresse, aber keine gesendeten Optionswerte, keinen Inhaber des
    Client-Zertifikats und kein Secret (Probe P6, D491).
- **Netzgrenze (D437):** Der Sync sendet weiterhin nur nach request-policy.md §2.1–§2.6. Neu ist nur der Netzweg von
  V1–V3. `vpn` sendet keine HTTP-Requests; es spricht nur OpenVPN mit `vpn.uni-paderborn.de` (UDP 1194). Der
  VPN-Login ist eine Sitzung ohne persistierende Änderung (AGENTS.md „Daten und Sicherheit“).
- **Betrieb (D492):** Das Netzwerkzertifikat entsteht im Serviceportal (Benutzerverwaltung → Netzwerk Einstellungen
  → Neues Zertifikat erstellen, Version 2). Den Wert für `VPN_CERTIFICATE` ergibt `base64 -w0 <datei>` (Linux),
  `base64 -i <datei>` (macOS) oder `[Convert]::ToBase64String([IO.File]::ReadAllBytes((Resolve-Path <datei>)))`
  (Windows PowerShell), jeweils einzeilig (D511). Jede Änderung der `.env` wirkt erst nach `docker compose up -d`.
  - Zustand: `docker compose ps vpn` (`healthy` nur bei stehendem Tunnel) und `docker compose logs vpn`. Ob ViMP
    antwortet: `docker compose exec sync python -c "import httpx;
    print(httpx.head('https://videos.uni-paderborn.de/', timeout=10).status_code)"` (L-VPN2).
  - `docker compose kill -s HUP vpn` beendet Pause und Halt. Nach jedem Eingriff an `vpn` ist
    `docker compose restart vpn` der Weg: Er startet `sync` mit neu. `docker compose up -d --force-recreate vpn`
    allein lässt `sync` ohne Netz, bis ein weiteres `docker compose up -d` ihn neu erstellt; ein Neustart des
    Containers `vpn` durch die Engine (`docker restart`, Absturz) ebenso, bis `docker compose restart vpn` (Probe P4).
  - Ein abgelaufenes Zertifikat führt zum Halt `certificate_expired`; ein neues Zertifikat braucht eine neue
    `.env`-Zeile und `docker compose up -d`. Erlaubt das Uni-VPN eine Verbindung je Person, verdrängen sich Server
    und Laptop (L-VPN4).
  - Nicht Teil: andere Dienste im Tunnel, DNS der Uni, IPv6 durch den Tunnel.
- **Abnahme (D439, D490):** Die Docker-Abnahme läuft im Wegwerfklon gegen einen eigenen OpenVPN-Server als Mock, im
  internen Testnetz und ohne Uni-Kontakt (Plan §8, E24). Der Docker-Host der Agenten hat kein `/dev/net/tun`; der
  Mock-Server und das Testimage laufen deshalb mit `dev null` (D490). Routen durch `tun0` und ViMP durch den Tunnel
  zeigt erst der Live-Check des Nutzers mit dem echten Uni-VPN (L-VPN2, L-VPN3, O29).

## 7. Secrets, Logs und Health

### 7.1 Secret-Vertrag

- Vom Lauf geladene Auth-Daten bleiben im Speicher; die lokale Operator-Eingabe nach §6
  (ab D114 die Umgebungsvariablen, die Compose aus der `.env` füllt) wird nur gelesen. Jeder Dienst sieht nur
  seine eigenen Einträge, und kein Wert aus der Umgebung erscheint in Logs, `state/`, Ablage oder Konsolenausgabe. Es gibt keinen Cookie-Jar auf der Platte,
  keinen HTTP-Cache und keine Secrets in Argumenten von Unterprozessen.
- Logs (je Lauf `logs/<zeitstempel>.log`, JSON Lines, jeder gesendete und abgelehnte
  Request mit Regel-ID), `state/` und Konsolenausgabe enthalten nur Felder einer festen
  Positivliste (Notizen §4; Namen in §7.3). Für Fehler gibt es dort `location`, die Code-Stelle. Der Kodierdienst
  schreibt je Dienststart `logs/encoding-<zeitstempel>.log` mit derselben Positivliste; Warteschlange
  `encoding_jobs` und Dienststand `state/encoding-service.json` haben eigene Allowlists ([Plan
  Medien-zweistufig](plans/Medien-zweistufig.md) §4, §6.4). Der Kalenderdienst schreibt je Dienststart
  `logs/calendar-<zeitstempel>.log` mit derselben Positivliste; sein Dienststand `state/calendar-sync.json` hat eine
  eigene Allowlist ([Plan calendar-sync](plans/calendar-sync.md) §8, §11). Sein Register enthält `DAV_PASSWORD` und
  den Basic-Wert; jeder Body vor einem PUT läuft zusätzlich durch dieses Register. Requestzeilen nennen Regel,
  Methode, Host, Status und Dauer, nie Pfad, `href`, UID, Titel, ETag oder Header.
- Nie darin: URLs mit Query, Header, Bodies, Antworttexte, rohe Fehlertexte von
  Bibliotheken, Ausgaben von Unterprozessen.
- **Diagnose (Nachtrag 2026-11-03, D66, D72, D74):** Die Positivliste wächst nur um Felder mit festen
  Wertemengen: `version`, `commit` (40 oder 64 kleine Hex oder `unknown`), `video_preset`, `video_threads`
  und `file_class`; dazu `page` (D540, unten). `download_reply` trägt in `comparison` immer eine Ursachenklasse (`status`,
  `redirect`, `login_redirect`, `encoding`, `html_type`, `moodle_page`, `rule`); den HTTP-Status trägt
  die Requestzeile desselben Requests, `Location` wird nie geloggt. Ein `OSError` ergibt `os_error` mit
  errno-Klasse in `comparison`, nie mehr den Fallback `download_reply`. Jede Fehlerzeile eines Medienlinks
  mit bekanntem Ziel trägt `file_class`, eine Klasse der Dateiendung, nie den Namen. Absichtliche
  Überspringungen (Tests nach D42, Workshops nach D44, Kurse mit belegter Lehrendenrolle nach D54) stehen als
  Stufe `info` ohne `error`, der Grund steht in `comparison`. Ein Abbruch per Signal schreibt `run_aborted`
  (Stufe `warning`, `error=run_aborted`, `comparison=sigterm|sigint`) und `run_end` mit 143 bzw. 130.
  `paul_login_chain` nennt in `comparison` die gescheiterte Prüfung der Anmeldekette mit festem Namen
  (`<step>_reply|_status|_encoding`, `a4_query`, `c1_refresh` mit Seitenart `c1_refresh_form`/`c1_refresh_script` (D452), `c1_session`, `c2_session_id_` mit gescheiterter Prüfung `missing` (Seitenart `_form`/`_script` wie D452), `multiple`, `third`, `anonymous` oder `other` (D480), `c2_redirect`
  oder die Klasse einer erwarteten Ausnahme wie `policy_rejected`, `net_error`; D410).
  Scheitert eine Prüfung an der gelesenen C1- oder C2-Seite, steht davor eine Zeile `step=paul_page` (Stufe `info`,
  `source=paul`, dasselbe `comparison`) mit dem Feld `page` (D540): Größenklasse, Inhaltstyp (`html`, `text`, `xml`,
  `json`, `other`, `none`), Vorlagen aus `filename:`-Kommentaren, Body-Klasse und Titel aus festen Listen bekannter
  PAUL-Seiten, bekannte Element-IDs, referenzierte `PRGNAME`s und Formularziele (nur Pfad) aus festen Listen, sonst
  `other` bzw. die Anzahl `other_ids`; Merker (`location_script`, `password_input`, `session_first`, `session_third`,
  `session_anonymous` und Textmerker `expired_text`, `denied_text`, `maintenance_text`, `error_text`,
  `not_logged_in_text`) sowie die Anzahl von Formularen, Skripten, iframes und Meta-Refresh. Nie Seitentext, Werte,
  Query oder Sitzungsnummer.
  Werte und Listen: [Plan ops-diagnostics](plans/ops-diagnostics.md) §4.
- **Konsolendatei (Nachtrag 2026-11-05, D175, D176; entschieden 2026-11-06, D211):** Jede Zeile, die `sync`
  (`upb-sync-start`, `upb-sync`, ab dem Nachtrag Zeitplan auch `upb-sync-scheduler`), `encode-videos`, `calendar-sync` oder `validate-env` auf stderr ausgibt, steht nach
  derselben Prüfung (Positivliste, Register) mit UTC-Zeitstempel auch in `logs/<dienst>/console-<JJJJ-MM-TT>.log`
  (UTC-Datum; Anhängen, eine Schreiboperation je Zeile). Es gibt keine ungeprüfte Kopie der Prozessausgabe.
  Höchstens 4 MiB je Datei, dann eine Zeile `step=console_truncated` und bis Tagesende keine weitere; Konsolendateien
  älter als 14 Tage entfernt der Dienst nur in seinem Ordner und nur nach exaktem Namensmuster. Scheitert das
  Schreiben, bleibt die stderr-Ausgabe, `step=console_unavailable` geht nur auf stderr, Exit-Code und Ablauf
  bleiben. `validate-env` erhält dafür das Volume `logs` (einzige Ausnahme zu „ohne Volumes“, §6), läuft mit
  `SYNC_UID`/`SYNC_GID` wie die Dienste und prüft ihre Zeilen zusätzlich gegen `IMT_USER`, `IMT_PASS` und
  `DAV_PASSWORD`; sie schreibt nur, wenn sie nicht als root läuft und `logs/` ihr gehört, sonst gilt der Fehlerfall
  (so beim ersten Start vor der Initialisierung eines frischen Volumes oder Hostordners). `initialize-storage` schreibt keine Konsolendatei. Jeder Einstieg ersetzt als ersten Schritt
  `sys.excepthook`, `threading.excepthook`, `sys.unraisablehook` und `warnings.showwarning` durch Kanäle mit nur
  `internal_error` bzw. `python_warning` und `location` und gibt dem Root-Logger von `logging` einen Handler, der nur
  `library_log` mit `location` schreibt (`lastResort` aus); beim Wiederherstellen kehrt er zu diesen zurück (D176).
  `location` kommt in diesen Kanälen nur aus einer geschlossenen Menge (feste Liste bekannter Logger, eingebauter
  Warnungsklassen und Paketwurzeln, aus Ausnahmen in Hook-Kanälen nur `<wurzel>:exception`, bei einer fremden
  Wurzel `<wurzel>:<Klasse>`, wenn die genaue Klasse in einer festen Liste steht (z. B. `httpx:DecodingError`,
  D411); an Fangstellen
  `modul:funktion` nur aus einer statischen, gegen den Quellbaum geprüften Liste; sonst `other:log`,
  `other:warning`, `other:exception`), nie aus durchgereichten
  Namen. Zugesagt ist: Die Konsolendatei enthält nur geprüfte Zeilen der Anwendung. Rohe Schreibwege auf stderr, die
  diese Kanäle umgehen (eigene `StreamHandler` fremder Bibliotheken, `print` auf stderr, `traceback.print_exc()`,
  `os.write(2, …)`, `faulthandler`, C-Code), Ausgaben vor dem ersten eigenen Code, harte Interpreterabstürze, `tini`
  und Docker-Ereignisse können nur in Dockers rohem stderr (`docker logs`) stehen; im eigenen Code verbietet ein
  Architekturtest solche Wege außerhalb der Ausgabe-Module.
- **Jeder ausgegebene Link** (JSON und Markdown): Links auf `*.uni-paderborn.de` und `*.upb.de`
  werden nur kanonisch neu gebildet, nämlich PANDA `course/view.php?id=<n>`,
  `mod/<typ>/view.php?id=<n>`, `mod/forum/discuss.php?d=<n>`, `pluginfile.php/…` ohne Query
  oder ein relativer Pfad zur geladenen Datei. Alle anderen Links dorthin, auch PAUL und ViMP,
  werden zu „[Link entfernt]“. Links auf andere Hosts bleiben, außer sie enthalten ein Secret.
  **Nachtrag 2026-11-06 (D232; Vertragsänderung, Ausformung A provisorisch bis Frage 13):** Ein Link auf einen
  öffentlichen Uni-Webserver aus der festen Liste in D232 (zunächst `www.uni-paderborn.de`, `uni-paderborn.de`,
  `www.upb.de`, `upb.de`) mit Schema `http` oder `https` und ohne Zugangsdaten wird zu Text aus Beschriftung und
  bloßem Host, z. B. „Vorlesungsverzeichnis (www.uni-paderborn.de)“, ohne Link; Pfad, Query und Fragment erscheinen in
  keiner Ausgabe. Jeder andere Uni-Host außer kanonischem PANDA, auch PAUL und ViMP, bleibt „[Link entfernt]“. Ein Link auf
  eine ViMP-Seite bleibt Beschriftung mit dem Zusatz „(ViMP-Video, nur online)“ (D237). Ein H5P-Iframe
  (`/h5p/embed.php`) wird zu „[H5P-Inhalt – nur in PANDA]“ (D242). **Optional (D245):** Links und Bilder, deren
  Datei in diesem Lauf bestätigt oder intakt ist, zeigen relativ auf die lokale Kopie, Bilder als `![alt](pfad)`.
- **Kodierdienst (Nachtrag 2026-11-03; Vertragsänderung D58):** Der Dienst kennt kein Laufsecret, hat
  kein Netz und ein leeres `SecretRegister`. Für seine Ausgaben entfallen deshalb die Registerprüfung der
  kodierten Datei vor `data/`, die des neuen Dateieintrags und die zweite Linie für sein Log und seinen
  Dienststand. Secretfrei bleiben sie, weil jedes Rohbyte beim Download und bei jeder
  Cache-Wiederverwendung unter dem vollständigen Register des Laufs geprüft wird (Pflicht, ein Treffer
  verhindert den Auftrag), der Dienst nur diese Rohdateien, Felder aus `state/` und eigene Zahlen und
  Hashes verarbeitet, `ffmpeg` ohne Netz und Secretzugang nur Bitströme und Containerdaten umsetzt und
  Log und State nur Felder der Positivliste annehmen. Restrisiko: ein Secret in Quellmetadaten in einer
  vom Prüfer nicht erkannten Kodierung, das `ffmpeg` in eine erkannte umsetzt; vom Nutzer am 2026-11-03
  bewusst akzeptiert, die Härtung `-map_metadata -1` abgelehnt.
- **Übernahme einer Teildatei (Nachtrag 2026-11-05, D180, provisorisch):** Eine normale Datei aus `state/parts/`
  geht ohne zweite Registerprüfung nach `data/`, wenn derselbe Prozess sie beim Download oder bei der
  Wiederverwendung geprüft hat und das Register seither nicht gewachsen ist. Dann gelangt ein Block der Teildatei erst
  in die temporäre Datei unter `data/`, wenn Länge und SHA-256 zu den geprüften Bytes passen und das Register noch
  unverändert ist; vor dem Umbenennen gilt dieselbe Bedingung. Prüfung und Schreiben bzw. Umbenennen laufen je unter
  der Sperre des Registers, sodass kein neues Secret dazwischen gelernt wird. Bei jeder Abweichung wird die temporäre Datei gelöscht
  und mit voller Prüfung kopiert. So erreicht kein Byte `data/`, das nicht unter dem beim Schreiben geltenden Register
  geprüft wurde.

### 7.2 Health-Check

Er läuft vor dem Löschen und vergleicht je Quelle mit deren letztem erfolgreichen Lauf.
Kennzahlen: Kurse; je Kurs Abschnitte, Aktivitäten, Dateien, Ankündigungen; Termine je
Teilquelle; PAUL-Prüfungen und Sitzungen je Monat; Uni-Web-Zeilen.

| Regel | Bedingung | Folge |
|---|---|---|
| H1 | Seite nicht als ihr Typ erkannt, Login- oder Fehlerseite, ungültiges ICS | Bereich unvollständig; Exit 1 |
| H2 | Kennzahl sinkt um ≥ 50 % und um ≥ 3 | Löschungen im Bereich zurückgestellt; Exit 2 |
| H3 | Kennzahl fällt von > 0 auf 0 | wie H2 |
| H4 | > 10 % der Requests einer Quelle scheitern (mindestens 3) | alle Bereiche der Quelle unvollständig; Exit 1 |
| M | Löschungen eines Bereichs ≥ 50 % und ≥ 3 seines eigenen lokalen Bestands derselben Art (Nachtrag 2026-11-07, D284; Fensterschutz D287) | wie H2 |

- Bestätigt der nächste vollständige Lauf den Bestand, wird die zurückgestellte Löschung
  ausgeführt. **Legitimer Nullbestand:** Die Seite ist als ihr Typ erkannt und ausdrücklich
  leer. Das ist kein H1-Fall; der Übergang von > 0 auf 0 fällt aber unter H3.
- **Nachtrag 2026-11-07 (D284–D286, provisorisch):** Basis je Kennzahl ist der Wert des letzten Laufs, in dem der Bereich
  vollständig war und nichts zurückgestellt wurde (`state.health`); zurückgestellte Löschkandidaten stehen je Bereich in
  `state.deferred`; bestätigen kann nur ein Lauf mit `scope: full`, und nur diese Kandidaten (§5.6). H4 zählt Netzfehler und Status 429 oder ≥ 500 gesendeter Requests;
  Code `request_failure_rate`. Ein Bereich ohne Basis löscht nichts; unter dem Mindestbestand ist er unvollständig
  (`course_list_incomplete` bzw. `uniweb_table_unknown`, je `comparison=minimum`).
- **Erstlauf:** Es gelten nur H1, H4 und ein Mindestbestand (PANDA ≥ 1 Kurs, Uni-Web
  ≥ 1 Semesterzeile). Der Erstlauf löscht nichts.
- **Ausstehende Videos (D58):** Ziele offener Kodieraufträge zählen bei der Kennzahl
  Dateien als vorhanden; ein offener Auftrag löst weder H2 noch H3 aus (§5.1).
- **H1 bei Dateien aus P7 (Nachtrag 2026-11-03, D67, D73; Vertragsänderung):** Eine HTML-Antwort aus
  `pluginfile.php` ist nicht mehr per se eine Login- oder Fehlerseite. Login- und Fehlerseiten erkennt der
  Lauf an der Umleitung (nie gefolgt; auf `/login/` → `login_redirect`), am Status (≠ 200/206 →
  `status`; Moodle 4.5 sendet Fehlerseiten mit 404, 403 oder 407) und am Inhalt. HTML wird nur als Datei
  übernommen, wenn alle Bedingungen gelten: direkte P7-Antwort 200/206 ohne Umleitung, `Content-Encoding`
  identity, Dateiendung `.html`, `.htm` oder `.xhtml` (Schreibweise egal), und die vollständig geladene
  Datei enthält kein Merkmal einer Moodle-Seite (Liste im Plan §4.4). Die Inhaltsprüfung gilt für jede P7-Datei mit dieser
  Endung, auch ohne HTML-Content-Type. Sonst: Datei nicht sichtbar, alte Datei und State-Eintrag
  unverändert, Kursbereich unvollständig (H1), `download_reply` mit `html_type` bzw. `moodle_page`.
  HTML aus V3, Y3 oder nach einer Umleitung bleibt immer abgelehnt. Request-Policy (P7 unverändert, keine
  Umleitung gefolgt) und Secretprüfung (jedes Byte durch den Prüfer des Laufregisters) bleiben gleich;
  heruntergeladene HTML-Dateien werden wie PDFs nicht umgeschrieben (die Linkregel aus §7.1 gilt für
  erzeugtes JSON und Markdown). Restrisiko: eine Moodle-Seite ohne jedes Merkmal mit HTML-Endung würde als
  Datei gespeichert.

### 7.3 Namensverträge (Nachtrag 2026-11-04, D68, D75–D79; Paket 2b)

Ein Test vergleicht die erste Spalte der Positivliste, die Stufen,
die Codes des Fehlerkatalogs und die Schlüssel des F-Berichts mit dem Code ([Plan
english-contracts](plans/english-contracts.md) EC4); Paket 3 ergänzt seine Felder und Codes hier.

**Positivliste** (Reihenfolge in JSON und Kompaktzeile):

| Feld | Wert |
|---|---|
| `time` | UTC-Zeitstempel |
| `run` | 16 kleine Hexziffern |
| `level` | Stufe (unten) |
| `source` | `panda`, `paul`, `uni-web` |
| `step` | Bezeichner `[a-z][a-z0-9_]{0,39}` |
| `rule` | Regel-ID der Request-Policy |
| `method` | HTTP-Methode |
| `host` | bekannter Host der Policy; im Kalenderdienst der feste Wert `dav` (D107, D114) |
| `ids` | höchstens 50 nichtnegative Ganzzahlen |
| `status` | HTTP-Status 100–599 |
| `duration_ms` | nichtnegative Ganzzahl |
| `bytes` | nichtnegative Ganzzahl |
| `error` | Code aus dem Fehlerkatalog |
| `location` | `modul:funktion` |
| `metric` | Bezeichner |
| `value` | Zahl |
| `comparison` | Bezeichner |
| `count` | nichtnegative Ganzzahl |
| `at` | UTC-Zeitpunkt `JJJJ-MM-TTThh:mm:ssZ` (Zeitplaner, D191) |
| `version` | Paketversion `[0-9A-Za-z][0-9A-Za-z.+!-]{0,39}` oder `unknown` (D65) |
| `commit` | 40 oder 64 kleine Hexziffern oder `unknown` (D65) |
| `video_preset` | `veryslow`, `medium` (Kodierdienst, D64) |
| `video_threads` | `auto`, `1` (Kodierdienst, D64) |
| `file_class` | Klasse der Dateiendung: `pdf`, `html`, `text`, `office`, `image`, `video`, `audio`, `archive`, `code`, `none`, `other` (D74) |
| `page` | wertfreier Fingerabdruck einer nicht erkannten PAUL-Seite C1/C2: Objekt mit festen Schlüsseln, nur Namen aus festen Listen und Anzahlen 0–999 (D540, `upb_sync_core.output.paul_page`) |

**Stufen:** `info`, `warning`, `error`. Kompaktzeile auf stderr:
`[upb-sync][INFO|WARN|ERROR] field=value …` ohne `time`, `run` und `level`.

**Fehlerkatalog** (134 Codes):

| Gruppe | Codes |
|---|---|
| Lauf und Aufruf | `credentials_missing`, `invalid_call`, `not_implemented`, `internal_error`, `directory_missing`, `directory_not_writable`, `directory_not_readable`, `run_halted`, `run_aborted`, `login_failed`, `login_refused`, `password_expired`, `forum_preference`, `old_mount_path`, `login_blocked`, `scheduler_halted`, `scheduler_busy`, `scheduler_state_invalid` |
| Log und Secrets | `secret_filtered`, `secret_in_output`, `secret_too_short`, `log_field_inadmissible`, `library_log`, `python_warning` |
| Policy, allgemeine Regeln | `policy_url`, `policy_schema`, `policy_port`, `policy_host`, `policy_method`, `policy_path`, `policy_no_rule`, `policy_forbidden`, `parameter_unknown`, `parameter_duplicate`, `parameter_missing`, `parameter_value`, `parameter_conflict`, `sesskey_inadmissible`, `lang_inadmissible`, `body_invalid`, `batch_invalid`, `header_inadmissible` |
| Policy, Bedingungen | `only_as_redirect`, `role_missing`, `course_attribution`, `a1_missing`, `origin_missing`, `login_limit`, `paul_session`, `ytdlp_call_missing`, `blocked_d42`, `blocked_n27`, `blocked_o6` |
| Umleitungen | `redirect_destination_rejected`, `redirect_limit` |
| Netz | `net_timeout`, `net_error`, `response_too_large`, `request_failure_rate` |
| Ablage | `path_invalid`, `migration_failed`, `deletion_deferred` |
| Termine | `ics_invalid`, `month_view_unknown`, `timezone_unknown`, `date_unreadable`, `event_label_unknown`, `event_time_deviation`, `event_ambiguous`, `events_inventory_invalid` |
| PAUL, Uni-Web, Fristen | `paul_login_form`, `paul_login_chain`, `paul_page_unknown`, `paul_version`, `paul_month_missing`, `paul_date_unknown`, `paul_exams_unknown`, `paul_exam_id_collision`, `paul_month_view_unknown`, `paul_session_id_collision`, `paul_modules_unknown`, `ics_timezone`, `uniweb_table_unknown`, `deadlines_page_unknown`, `rules_check`, `rules_invalid`, `rules_missing`, `rule_reference_missing`, `semester_boundaries_fallback` |
| PANDA | `login_form_unknown`, `password_expiring`, `session_lost`, `page_unrecognized`, `report_incomplete`, `course_unknown`, `course_list_incomplete`, `structure_deviation`, `role_teaching`, `role_unclear`, `grade_unknown`, `submission_unknown`, `announcements_unknown`, `review_unknown` |
| Medien und Unterprozesse | `download_incomplete`, `download_reply`, `os_error`, `vimp_structure`, `youtube_extraction`, `youtube_no_format`, `youtube_version`, `lock_missing`, `subprocess_blocked`, `ffmpeg_error`, `ffmpeg_timeout`, `subprocess_rejected` |
| Zweistufige Medien | `storage_blocked`, `storage_write_error`, `raw_source_changed`, `encoding_crash`, `job_discarded`, `job_retry`, `encoding_service_missing`, `encoding_service_silent` |
| Kalender | `dav_config_invalid`, `dav_auth_failed`, `dav_discovery_failed`, `dav_calendar_invalid`, `dav_calendar_create_failed`, `dav_status`, `dav_precondition_failed`, `dav_item_rejected`, `dav_response_invalid`, `calendar_snapshot_invalid`, `calendar_deletion_deferred` |

**Nachtrag 2026-11-05 (D154, D157–D159):** Mit der Umsetzung des [Plans user-decisions](plans/user-decisions.md)
entfallen `submissions_protected` und `migration_pending` (Gruppe „Ablage“, D154, D158), `env_renamed` und
`directory_renamed` (Gruppe „Lauf und Aufruf“, D157) sowie `video_too_large` (Gruppe „Medien und Unterprozesse“,
D159); im F-Bericht unten entfällt `mode` mit seinen Werten (D158). Alte Logs: Ein `run_start` mit `comparison=writing`
nimmt der F-Bericht an und ignoriert das Feld; mit `comparison=dry_run` ist er `complete: false`
(`log_field_inadmissible`). Katalog und F-Bericht ändern sich im
Umsetzungsschritt, weil EC4 sie gegen den Code prüft.

**Nachtrag 2026-11-06 (D234, D238, D244):** Keine neuen Fehlercodes. Neue Werte in vorhandenen Feldern:
`step=element_skipped` (Stufe `warning`, `error` aus dem Katalog, `comparison` ∈ `activity_page`, `course_page_text`,
`section_page`, `activity_dates`, `embedded_media`, `announcements`, `book`), `step=activity_unsupported` (Stufe `info`,
`comparison` = Modulname aus fester Liste oder `other`) und `metric=file_links_not_loaded`.

**Nachtrag 2026-11-16 (D557–D562, provisorisch; PAUL-Stundenplan als Rückfall):** Neue Codes
`paul_month_view_unknown` (Monatsansicht oder ihr Einstieg nicht erkannt, Kette abgebrochen) und
`paul_session_id_collision` (zwei Titel mit demselben Schlüssel, D560), Gruppe „PAUL, Uni-Web, Fristen“. Neue Werte in
vorhandenen Feldern: `step=paul_sessions` (`info`, `source=paul`, `ids=[<jjjjmm>]`, `comparison` ∈ `ics`, `month_view`,
`none`, bei `month_view` und `none` `error` = Fehler des ICS-Wegs), `step=paul_month_view` (`warning`, `error`, `count`).
Regel-IDs C8 und C9 im Feld `rule`.

**Nachtrag 2026-11-16 (D563–D567, provisorisch bis auf D563; PAUL-Module):** Neuer Code `paul_modules_unknown`
(Modulübersicht oder Moduldetails nicht erkannt, leere Liste, mehr als 60 Module), Gruppe „PAUL, Uni-Web, Fristen“.
Neue Werte in vorhandenen Feldern: `step=paul_modules` (`source=paul`; `info` mit `count` = Zahl der Module, bei
Abbruch `warning` mit `error` und `count` = bis dahin gelesene Moduldetails), `metric=paul_modules`, Bereich
`paul:modules` (Bereichstyp `modules` im Pilotbericht, für PAUL erwartet). Regel-IDs C10 und C11 im Feld `rule`.
Keine Modul- oder Kursnamen, Nummern, Personen, Links, Sitzungs- oder Semester-IDs im Log.

**Nachtrag 2026-11-07 (D285, D292, provisorisch; Löschsteuerung AP G):** Neue Codes `deletion_deferred` (Gruppe
„Ablage“) und `request_failure_rate` (Gruppe „Netz“); Tabelle und Zahl im Titel ändern sich im Umsetzungsschritt,
weil EC4 sie gegen den Code prüft. Neue Werte in vorhandenen Feldern: `step=deleted` (`info`, `comparison` ∈ `file`,
`activity`, `section`, `announcement`, `events`, `course`, `semester`, `count`), `step=deletion_deferred` (`warning`,
`error=deletion_deferred`, `comparison` ∈ `h2`, `h3`, `mass`, `window`, `metric`, `value`, `count`),
`step=deletion_confirmed` (`info`, dieselben Felder ohne `error`), `step=deletion_skipped` (`info`, `comparison` ∈
`foreign_content`, `not_regular`), `step=delete` (mit `os_error`), `metric=failed_requests`, `comparison=minimum`.
Im F-Bericht kann ein Bereich den Status `deferred` haben.

**Nachtrag 2026-11-07 (D321, D327, provisorisch; Plan calendar-confirmation §7):** Keine neuen Fehlercodes und Felder.
Neue Werte im Kalenderdienst: `comparison=invalid` für `calendar_deletion_deferred` (statt `kh0`, `kh1a`, `kh2`,
`kh3`); `step=tasks_created`, `step=tasks_adopted`; `metric` ∈ `items_marked`, `items_orphaned`, `tasks_events`,
`tasks_created`, `tasks_updated`, `tasks_deleted`, `tasks_unchanged`, `tasks_skipped`, `tasks_failed`,
`tasks_kept_by_user`, `tasks_marked`, `tasks_completed`, `tasks_orphaned` (`deletions_deferred` entfällt). Im Sync:
`events_inventory_invalid` auch mit `comparison=tombstones`.

**Nachtrag 2026-11-09 (D460, provisorisch; Plan field-fixes-4):** Keine neuen Fehlercodes und Felder. Neuer Wert
`step=assignment_skipped` (Stufe `info`, ohne `error`, `ids=[Kurs, cmid]`) für eine Aufgabe, die A1 nicht erfüllt;
`comparison` nennt den ersten gescheiterten Teil: `grade_row_missing` (keine P13-Zeile), `graded` (P13 zeigt eine
Note), `updates_unknown` (P11 ungültig, mit Warnung oder ohne die Instanz). Nachtrag D461 (entschieden): `grade_record`
(Bereich `grades`) entfällt, weil der Bereich A1 nicht mehr ausschließt.

**Nachtrag 2026-11-21 (D568–D571, provisorisch; Plan field-fixes-5):** Keine neuen Fehlercodes und Felder.
`event_label_unknown` aus den PANDA-Datumszeilen steht je unbekannter Zeile einmal im Log, Stufe `warning`, mit
`ids=[Kurs, cmid]` und `comparison` = Modulname aus der festen Liste `KNOWN_MODULES` (D244), sonst `other`; der Labeltext nie. Bekannt sind alle
`activitydate:*`-Labels von Moodle 4.5 (Kern, Englisch und deutsches Sprachpaket), beim Workshop auch die
Vergangenheitsform nach Ablauf eines Datums (D568). PAUL: `paul_version` nur bei einer Version außerhalb der geprüften
(`14.10.008`, `15.00.007`; D569); `paul_date_unknown` nicht mehr für `k.Terminbuchung` (keine Terminbuchung), das als
`unknown` mit `raw_text` bleibt (D570).

**F-Bericht** (JSON auf stdout von `upb-sync-live-check`): `source`, `ids`, `complete`, `areas` (je `type`,
`ids`, `status`, optional `error`), `requests`, `rejected`, `ffmpeg` (`succeeded`, `duration_ms`),
`confirmed_files`, `pending_files` (je `ids`, `count`), `resources` (`body_transfer`, `ram_peak`, ohne
Messung `not_measured`), `errors`, dazu je nach Log `exit_code`,
`wall_time_ms`, `run`, `version` und `commit` (aus der Startzeile des Laufs, D65) und bei PANDA `encoding` (`open`, `discarded`, `service`). Ungültiger Aufruf:
`{"complete": false, "errors": [...]}`.

## 8. Abnahme

Offline gegen Fixtures und lokalen Mock (D28, D29); die Testfälle stehen in den Notizen §5.

| Nr. | Garantie bzw. Ergebnis | nachgewiesen, wenn |
|---|---|---|
| S1 | nur Requests nach Policy | jede Regel positiv und negativ geprüft, auch Redirects, Batches, Parameterkonflikte |
| S2 | keine unerlaubten Präferenzänderungen | die Sperrbedingung blockiert P6 in beiden kritischen Fällen; `mode`, `o`, `userview` und `discuss.php` werden nie gesendet; nur D35- und D45/D46-Merker entstehen |
| S3 | keine Secrets | synthetische Secrets erscheinen in keinem Ausgabekanal, auch nicht kodiert und nicht in Markdown-Links, auch nicht über den Kodierdienst (Log, `state/`, Ablage) |
| S4 | kein Datenverlust | Timeout, Login-Seite, Einbruch und unvollständige Kursliste löschen nichts |
| S5 | YouTube unter Policy | synthetischer Replay-Mock der festen `yt-dlp`-Version: vollständiger Download, alle Requests in Y1–Y3; Cookie-, Fremdhost- und Manifest-Varianten abgelehnt; echter Verkehr nach O12 |
| S6 | Tests und Assignments nur lesend | `quiz/view.php` nie (D42, D70); `review.php` nur als GET mit `attempt` aus `attempts` desselben Laufs, `cmid` und `showall=1`, nur bei Rolle „studierend“, und keiner Umleitung daraus wird gefolgt (D141); aus einer P12-Antwort nur P7 auf `question`/`mod_quiz/feedback` desselben Versuchs, nie andere P7-Pfade, V1 oder `yt-dlp` (D156); `assign/view.php` nur ohne Note in der Bewertungsübersicht (A1, D461) und nur bei positivem Rollennachweis; Bewertungsübersicht nur mit `id`; Sperren aus request-policy.md §3.5 greifen; nie `startattempt.php`, `attempt.php`, `processattempt.php`, `summary.php`, POST auf `review.php` oder `lang`; YouTube-Embed nur über `yt-dlp` |
| S7 | nur Studierendensicht | Kurs mit `user*`-Bereichen, Bearbeiten-Schalter oder ohne positiven Nachweis (auch Tutor ohne Abgaben) wird übersprungen und nie gelöscht |
| E1 | vollständige Kurse | Struktur, Unterabschnitte, Dateien, Anweisungen und alle Ankündigungsseiten |
| E2 | Änderungen und Pfade | zweiter Lauf lädt nichts Unverändertes; lokale Abweichungen wiederhergestellt; Umbenennen verschiebt, auch beim Wechsel zwischen Aktivitätsordner und Einzeldatei (D217); bytegleiche ViMP- und YouTube-Quellen erzeugen keinen Kodierauftrag |
| E3 | vollständige Termine | jeder PANDA-Termin mit Typ und Aktivität oder `attribution: open`; nachträglich angelegter Termin im angebrochenen Monat erfasst |
| E4 | Zeit, PAUL, Regeln | Fälle aus §4.3 inkl. Zeitumstellung; Stundenplan mit `ort`; Beispieldaten (Notizen §7); Prüfungsabmeldung als `datum` mit Vorbehalt |
| E5 | Aufbewahrung, Videos | Entscheidung nach §5.4 (ohne `behalten_bis`, D213); H.264, CRF 27, `veryslow` als Standard; MP4 mit `faststart`, Dauer, Keyframes und synchronem Ton (`ffprobe` an einer synthetischen Datei von 120 s), kodiert vom Kodierdienst |
| E6 | Tests und Assignments | Bewertung und Feedback-Text aus der Übersicht; Aufgabe, Anhänge und eigene Abgabe vor der Bewertung erfasst, danach keine Aufgabenseite mehr; vorhandene Exporte bleiben bis zur Kurslöschung, auch bei Neubewertung und Verschwinden |
| E18 | Test-Reviews und eigene Abgaben (D140–D144, D151, D154–D156) | je beendetem Versuch `review-<k>.md` mit Zusammenfassung und Fragen; Umleitung auf `attempt.php` oder `view.php` → kein Folge-Request, kein Fehler, vorhandenes Review bleibt; unbekannte Seite → `review_unknown`, Kurs unvollständig; Nummer `k` stabil über Läufe; P12 nur für neue Versuche, nach einem Phasenwechsel, bei geänderter P13-Zeile oder fehlender bzw. geänderter lokaler Review-Datei, sonst kein P12; Dateien aus `question`/`mod_quiz/feedback` in `review-<k>/`, Links darauf relativ, andere Links und YouTube nur als Link; Dateien eines ersetzten Reviews entfallen nur nach vollständigem Laden; eigene Abgabe nur aus den Plugin-Feldern, Aufgabenanhang nie in `my-submission/`; Online-Text vollständig auch über 140 Zeichen, mehr als 5 Dateien vollständig; kein `submissions/`, keine Kopie, `my-submission/` ohne Sonderschutz ([Plan](plans/quiz-submissions.md) §8, QS1–QS14; [Plan](plans/user-decisions.md) §8, UD1–UD12, UD15, UD16) |
| E19 | Ohne Dry-run, Kodierausgabe außerhalb von `data/` (D158, D159) | kein `--dry-run`, kein `SYNC_DRY_RUN`, kein `VIDEO_MAX_MIB` in CLI, Compose, Vorlage und `validate-env`; Umstellung und Wiederaufnahme der Platzierung laufen im ersten Lauf; `ffmpeg` schreibt nur unter `state/`, `data/` sieht höchstens `.tmp-<8 hex>` im Zielordner und dann die geprüfte Datei; Kill an jedem Punkt von Kodieren, Prüfen, Kopieren und Umbenennen → `data/` hat die alte oder die neue Fassung, nie eine halbe, Reste unter `state/` entfernt der nächste Start; voller Platz unter `state/` → `storage_write_error` mit Abstand, keine Verwerfung ([Plan](plans/user-decisions.md) §8, UD17–UD22) |
| E7 | Zweistufige Medien (D58–D60) | Sync startet kein `ffmpeg`; `data/` erhält keine Rohfassung, die alte Fassung bleibt bis zur Übernahme; Aufträge überdauern Läufe und Neustarts; Übernahme nur unter der Ablagesperre mit unverändertem Auftrag und Rohquell-SHA-256, sonst verworfen; höchstens ein `ffmpeg`; SIGTERM lässt den Auftrag offen; Kodierfehler sofort verworfen und vom nächsten Sync neu geladen, Unterbrechungen sofort und I/O-Fehler mit Abstand wiederholt, je nach drei Fehlschlägen verworfen (D63); alte Endfassung bleibt dabei; Pilot nur mit `up -d encode-videos`; Kodierstand im Log, Exit 1 nach verworfenem Auftrag oder bei fehlendem Dienst ([Plan](plans/Medien-zweistufig.md) §11, M1–M19) |
| E8 | YouTube-Stückabruf (D61) | ohne starken `ETag` vollständige Spur aus Range-Stücken ≤ 10 MiB; abweichender Bereich, Gesamtgröße, Redirect-Ziel, `ETag`/`Last-Modified` oder Encoding verwirft die Spur ohne Mischung; nie zwei offene Y3-Antworten; Folgelauf mit gleichen Bytes kodiert nicht neu ([Plan](plans/Medien-zweistufig.md) §11, M20–M23) |
| E9 | Kodier-Settings (D64) | `medium` bzw. `1` erscheinen im ffmpeg-Aufruf und im x264-Kennsatz der Ausgabe; ohne Werte ist der Aufruf unverändert; ungültige Werte → Exit 4 vor dem Log; Wechsel kodiert vorhandene Videos nicht neu; `service_start` nennt beide; nur `encode-videos` erhält sie ([Plan](plans/ops-diagnostics.md) §6, OD1–OD6) |
| E10 | Build-Kennung (D65) | Commit aus losem Ref, `packed-refs` und losgelöstem `HEAD` gelesen; Worktree, fehlender oder ungültiger Ref → `unknown`, Build läuft; Runtime-Image ohne `.git`; `run_start` und `service_start` mit `version` und `commit` (OD5, OD7–OD10) |
| E11 | Diagnose im Log (D66, D74) | jede `download_reply`-Zeile mit Ursachenklasse; `OSError` → `os_error` mit errno-Klasse; `file_class` statt Name, auch bei Secret im Namen; Tests, Workshops und Lehrendenkurse ohne `error` (OD11–OD13, OD16) |
| E12 | HTML aus P7 (D67, D73) | `index.html` aus einem Ordner bytegleich übernommen; Login-Umleitung, Fehlerstatus, Moodle-Merkmale, falsche Endung, HTML aus V3/Y3 → abgelehnt, alte Datei bleibt, Bereich unvollständig (OD14, OD15) |
| E13 | Abbruch per Signal (D72) | SIGTERM bzw. SIGINT → Exit 143 bzw. 130, `run_aborted` und genau ein `run_end`; keine `.tmp-*`, Ablagesperre frei, `state/` gültig, kein Lauf-Vermerk; F-Bericht unvollständig mit `run_aborted` (OD17) |
| E14 | Englische Außenverträge (D68, D75–D80) | `check-contracts` meldet keinen alten Namen; Positivliste, Stufen, Fehlerkatalog und F-Bericht-Schlüssel aus §7.3 gleich dem Code; alte Auswahlvariablen und ein alter Abgabe-Wurzelordner wirken nicht (D157, [Plan](plans/user-decisions.md) §8, UD14); alte CLI-Optionen und alte Zeilen der Zugangsdatei → Exit 4 (alte Namen: Plan §3, §4.2); altes Log → F-Bericht unvollständig; `state.json` aus dbfee4f lädt unverändert; Ablage-Pfade und Terminwerte gegenüber dbfee4f unverändert; Hilfe englisch ([Plan](plans/english-contracts.md) §7, EC1–EC15) |
| E15 | Lesbare Ablage (D69, D81–D93) | jedes Segment unter `data/` plattformsicher, ohne Quell-ID, Pfade ≤ 200 bzw. Ordner ≤ 160 UTF-16-Einheiten und ohne Dubletten nach Groß-/Kleinschreibung; keine Maschinendatei außer `events.json` und `timetable.json`, keine leere Markdown-Datei; `instructions.md`, `events.md` und `grades.md` ohne PANDA-Bedienelemente und Menütext; Umbenennen in PANDA verschiebt ohne Download, Videos und offene Aufträge folgen; synthetischer Altbestand wird in einem Schritt umgestellt, ohne Download, mit gleichen SHA-256, idempotent und nach Abbruch fortsetzbar ([Plan](plans/readability.md) §10, RD1–RD29; der Fall `--dry-run` entfällt mit D158) |
| E16 | Kalender (D96–D108) | gegen einen lokalen CalDAV-Mock: Kalender angelegt bzw. übernommen, andere Collections unberührt; jeder Termin außer `unknown` genau eine Ressource mit stabiler UID; Zeitpunkte, Ganztägiges und Zeitumstellung nach §5.5; fremde und veraltete Ressourcen gelöscht, nie ohne `If-Match`; keine Löschung bei Erstlauf, verlorenem State, ungültigem Bestand oder Einbruch, auch nicht nach Pilot- oder Einzelquellenlauf, ausgeführt erst nach Gesamtlauf mit Exit 0 und `scope: full`; unveränderter Stand → kein Schreib-Request; Schnappschuss nur unter der Ablagesperre, kein DAV-Request unter ihr; K1–K5 positiv und negativ, Uni-Hosts im Kalender-Client und DAV-Host im Sync-Client abgelehnt; `DAV_PASSWORD` in keinem Ausgabekanal; alle drei `DAV_*` leer → kein Log, kein Request, Dienst wartet untätig; teilweise gesetzt → `validate-env` Exit 4 ([Plan](plans/calendar-sync.md) §13, CS1–CS16); ab der Umsetzung des Plans calendar-confirmation gelten für Löschen und Zurückstellen E22 statt „Einbruch“ und „Exit 0“ |
| E17 | Zugangsdaten als Umgebungsvariablen und `validate-env` (D112–D116) | Sync liest `IMT_USER`/`IMT_PASS` aus der Umgebung und entfernt sie danach, leere Werte und Steuerzeichen → Exit 4 vor Requests; synthetische Werte aller Umgebungsvariablen erscheinen in keinem Log, keinem `state/`, keiner Ablage und keiner Konsolenausgabe eines Einstiegs, auch nicht kodiert; Compose-Vertrag: kein `env_file`, kein `.env`-Mount, keine Secrets, jeder Dienst nur seine Variablen, bestehende Compose-Standards bleiben, sonst `${VAR:-}`; `validate-env` mit denselben Ausdrücken, alle Dienste hängen von `validate-env` ab; `validate-env`: jede Variable mit eigener Prüfung, Meldung nennt die Variable, nie den Wert, Exit 4; Docker-Abnahme: synthetisches Passwort mit Sonderzeichen bytegleich zum bisherigen Lader, `read_only` bleibt, `.env` ohne `DAV_*` → Compose bricht nicht ab, Kalender aus ([Plan](plans/calendar-sync.md) §3a, §3b, CS17–CS20) |
| E20 | Moodle-Abdeckung (D230–D245) | synthetische Seiten nach Moodle-4.5-Vorlagen: eingeschränkte Aktivität → Zeile „gesperrt“, kein Ordner, kein Request; Ordner „auf Kursseite“ → kein P5, Dateien aus der Kursseite; Layout „ein Abschnitt pro Seite“ → je fehlendem Abschnitt ein `course/section.php`; Einzelaktivität → kein Folge-Request; Fremdformat-Kennung akzeptiert; unbekannte Aktivitätsseite, ViMP-Iframe mit unbekannten Parametern (auch neben einem gültigen Bild im selben Text, das geladen wird) und unbekannte Ankündigungsseite → nur dieses Element übersprungen, alter Stand bleibt, Kurs geschrieben und unvollständig; fremdes `#module-<id>` → Kurs scheitert; ViMP-Iframe in Label, Abschnittstext, Textseite (zwei je Seite) und Ankündigung → je ein Video mit `vimp/k…`, kein Schlüssel in `state/` oder Log; `youtube-nocookie`- und Shorts-Link → `yt-dlp` nur mit `watch?v=`; Audio ohne Kodierauftrag; `mod_<x>/intro` und `mod_book/chapter` geladen, `user`/`contentbank` nur Link; `resource`/`url` eingebettet oder im Frame → mit `redirect=1` gespiegelt; Buch → Kapitel ohne Kopfzeile des Druckenden, kein `book/view.php`; Forum anderer Art, Wiki, H5P → Hinweis, Wiki und `h5p/embed.php` nie angefragt; Links auf Hosts der Uni-Hostliste → nur Beschriftung und bloßer Host, kein Pfadsegment, keine Query und kein Fragment in irgendeiner Ausgabe; andere Uni-Hosts, ViMP und PAUL entfernt ([Plan](plans/moodle-coverage.md) §10, MC1–MC32) |
| E21 | Löschsteuerung (D280–D292) | synthetischer Bestand und Mock-Quellen: verschwundene Datei, Aktivität, Abschnitt, Ankündigung, Termin und ältere Fassung entfallen nur in vollständigen Bereichen von Gesamtläufen; Pilot, Einzelquelle, übersprungenes Element, H4 und unvollständige Kursliste löschen nichts; fremde Dateien, Symlinks und `.stignore` bleiben bytegleich; D40-Inhalt bleibt bis zur Kurslöschung; Einbruch und Massenlöschung → Exit 2, Bestätigung im nächsten Gesamtlauf; Kurs außerhalb des Fensters samt Bestand und Kalenderterminen entfernt; Kill an jedem Punkt jedes Löschens → zwei Folgeläufe = Lauf ohne Kill ([Plan](plans/deletion.md) §9, §10) |
| E22 | Löschen nach Tombstones, Markierung, Aufgabenliste (D310–D316, D319, D321–D324, D326–D328) | gegen den CalDAV-Mock und End-to-End mit Mock-Quellen: Kurs A dauerhaft mit übersprungenem Element (Exit 1), Kurs B verliert 6 von 10 Terminen → nach Lauf 1 sind die 6 im Kalender mit `STATUS:CANCELLED` und erster Beschreibungszeile `CANCELED` markiert, nach Lauf 2 nach ihren Tombstones gelöscht, ohne Lauf mit Exit 0; kommen sie zurück, entfällt die Markierung; jedes Entfernen einer ID aus einem Bestand (Löschung, Ersetzung, Umzug, PAUL-Monat) hinterlässt einen Tombstone, ein Neuaufbau keinen und verwirft alte; eine Aufgabe entfällt nur nach dem Tombstone eines Fälligkeitstermins; ohne Tombstone wird keine eigene Ressource gelöscht, auch nicht nach Verlust von `state/`, eines Bestands oder des Dienststands, bei teilweisem Neuaufbau oder dauerhaft fehlender Teilquelle; ein ungültiger Bestand hält nur sich selbst an; Aufgabenliste `upb-sync-tasks/` nur mit `VTODO`, je Aufgabe, Test und Workshop-Abgabephase eine Aufgabe mit `DUE`, Beginn als `DTSTART` (nur gleicher Werttyp und früher) und Zeile `Ab: …`; erledigt nach eigener Abgabe (`submissionstatussubmitted`) bzw. beendetem Versuch; eine verschwundene Aktivität mit zurückgestelltem Fälligkeitstermin bleibt als markierte Aufgabe bis zum Tombstone; Häkchen des Nutzers bleibt bis zur nächsten eigenen Änderung; Kill an jedem Schreibpunkt von Bestand, Tombstone-Datei und Runde → nie eine Löschung ohne vorheriges Entfernen ([Plan](plans/calendar-confirmation.md) §8–§10, CC1–CC25) |
| E23 | Gerätesync (D390–D400) | Wegwerfklon mit zwei Syncthing-Instanzen im internen Testnetz, ohne globale Discovery und Relays, ohne Sync-Dienst mit Netz: mit leerer `SYNCTHING_DEVICES` endet `syncthing-init` mit Exit 0, `syncthing` läuft im Leerlauf (auch nach `docker restart`, `docker stop` sofort mit Exit 0), beide legen nichts in `data/` oder im Volume an, die übrigen Dienste starten (D426); mit Geräten Ordner `upb-sync` Send Only, GUI nur an `127.0.0.1`, `data/` nur lesend eingebunden; Dateien kommen beim Testgerät an, `.tmp-*` nie, auch während eines echten Schreibens des Syncs; Ersetzen und Löschen (AP G) durch den Sync mit synthetischen Quellen kommen an, fremde Dateien bleiben; Änderung auf dem Testgerät erreicht `data/` nicht; unwirksame `.stignore`, Fehler und Abbrüche vor oder während des Abgleichs und automatische Neustarts geben nichts frei; nach Entfernen der ID ist das Gerät gelöscht; leeres `data`-Volume → Ordnerfehler, keine Löschung beim Testgerät; GUI-Passwort in keiner Ausgabe ([Plan](plans/device-sync.md) §8) |
| E24 | Optionales Uni-VPN (D430–D440, D490–D492) | Wegwerfklon mit eigenem OpenVPN-Server als Mock im internen Testnetz, ohne tun-Gerät mit `dev null` (D490): ohne Zusatzdatei unverändertes `docker compose config`; mit ihr nur `sync` im Namespace von `vpn`, Rechte nur `NET_ADMIN` und `/dev/net/tun` (auf einem Host ohne das Gerät scheitert der Start mit der Docker-Meldung); vom Server gesendete Routen, `redirect-gateway` und DNS verworfen, genau eine Hostroute je ViMP-Adresse im Aufruf; Mock-PANDA direkt aus dem Sync; Routen durch `tun0` nur live (L-VPN2, L-VPN3); Marker und Healthstatus getrennt geprüft; Pausen, Frist ab Tunnelverlust, Halt und HUP; falsches Passwort, abgelaufenes Zertifikat und fehlende Werte halten ohne Paket an den Server; synthetische VPN-Werte in keiner Ausgabe, keinem Argument und keiner Prozessumgebung von `openvpn` (Plan vpn §8) |

**Live** (Nutzer, `upb-sync-live-check` im Image; Mocks beweisen keine Nebenwirkungsfreiheit fremder
Endpunkte): Zuerst wird genau ein ausdrücklich benannter PANDA-Kurs mit je einem Video
jeder vorhandenen Quelle gegen die Oberfläche geprüft; fehlende Quellen bleiben offen.
Diese Videos spielen auf den eigenen Geräten mit Daueranzeige, Springen vor und zurück und
synchronem Ton. Voraussetzung ist ein laufender Kodierdienst, gestartet nur mit
`docker compose up -d encode-videos`, nie mit dem Gesamtstart. Seit D58 lädt der Pilot Videos nur und reiht sie ein; der laufende Kodierdienst
kodiert sie danach (Beleg: `ffmpeg` und `job_taken_over` im Dienstlog). Geräteprüfung und
zweiter Pilotlauf folgen erst, wenn keine Aufträge des Kurses mehr offen sind; der zweite Lauf erzeugt
keinen neuen Auftrag, auch für YouTube nicht. O20 wird im selben Pilot geprüft.
Ein bewusst gestarteter zweiter Pilotlauf prüft unveränderte Inhalte und
Integrität; PAUL und Uni-Web werden getrennt abgeglichen. Erst nach erfolgreichem Pilot und
im Umfang des konkreten Liveauftrags folgt der größere Lauf über alle eingeschriebenen Kurse.
Die vollständige Endabnahme bleibt erforderlich; ein Pilot ersetzt sie nicht. Der Bericht
enthält kein Secret und beantwortet zusammen mit dem Operatorabgleich die Live-Checks aus §9.

**Live Kalender** (Operator, Nachtrag 2026-11-04): `docker compose up -d calendar-sync` gegen den eigenen Radicale
mit Dienstkonto. Prüfung im Client: Termine mit richtigen Zeiten und Kurskategorien; ein von Hand angelegter
Termin ist nach der nächsten Vollrunde weg; ein zweiter Start ohne Änderung schreibt nichts; ein falsches Passwort
ergibt `dav_auth_failed` und keinen zweiten Versuch innerhalb von 60 min (Plan calendar-sync §13 L1–L4, O21).
Ab der Umsetzung des Plans calendar-confirmation zusätzlich: Ein zurückgestellter Termin erscheint als abgesagt bzw.
mit `CANCELED` und verschwindet nach dem nächsten Gesamtlauf; die Aufgabenliste zeigt in aCalendar+ die Fälligkeit und
den Beginn in Beschreibung bzw. Titel, ein Häkchen bleibt bis zur nächsten Änderung bei uns (Plan calendar-confirmation
§13 L-CC1, L-CC2).

## 9. Offene Punkte

Offene Faktenfragen; Live-Checks, die nur die Umsetzung betreffen (O8–O10), stehen in den Notizen §9.

| Nr. | Frage | bis zur Klärung | Klärung |
|---|---|---|---|
| O1 | Liefert `preset_what=all` mehr als `courses`? | `all` | Live-Check: Zahlen je Kategorie |
| O2 | Ist die Monatsansicht vollständig? Zoom und Grouptool fehlen im ICS | Vereinigung aller Teilquellen | Live-Check gegen einen Kurs |
| O3 | Code von `mod/vimp`; braucht `getMedium` vorher `playercomm`? | P5 `vimp` nur mit `id`; V2 wird gesendet (D44) | Live-Check ohne V2 |
| O4 | ~~Ist die PAUL-ICS-`UID` stabil?~~ entfallen: die ID hängt seit D560 nicht mehr an der UID | – | – |
| O5 | stabile Prüfungs-ID im PAUL-Link | vorläufige ID (§4.2) | geschwärzte Kopie analysieren bzw. Live-Check |
| O6 | Zugang zu `COURSEDETAILS` eigener LVs | gesperrt; nur Regeln | Live-Check bzw. neue geschwärzte Aufzeichnung |
| O7 | LV-Nummer im Kurznamen; Semesterkürzel im SS | `attribution: open`; Zuordnung über `startdate` | Live-Check: Listen abgleichen |
| O11 | Prüfungsabmeldung: Stichtag, Uhrzeit; Bedeutung von `00:01-23:59` | §3.1, §4.3 | Prüfungsordnung bzw. ZIM; Nutzer |
| O12 | Welche Requests macht die feste `yt-dlp`-Version gegen das echte YouTube? | nur Y1–Y3, sonst Ablehnung; S5 offline gegen einen synthetischen Replay-Mock | Live-Check (`upb-sync-live-check` im Image): Das Log zeigt jeden gesendeten und abgelehnten Request mit Regel-ID; erfüllt, wenn ein Video vollständig geladen ist und kein Request abgelehnt wurde. Ein `yt-dlp`-Update wiederholt den Check |
| O13 | Wie sieht die eigene Abgabedatei auf der Assignment-Seite aus (Beleg „Sheet 1“ ohne Datei-Link)? | Datei nach Moodle-Standard (`assignsubmission_file`); unbekannte Struktur → Bereich unvollständig, Exporte bleiben | gespeicherte Seite eines eingereichten, unbewerteten Assignments |
| O15 | Begrenzt PANDA Reviews zeitlich? [V] | letzter Export bleibt (D40) | Testeinstellungen bzw. Live-Beobachtung |
| O16 | Liegen Fragen- und Feedbackbilder unter `question` bzw. `grade`? | nur tatsächlich gefundene, policykonforme Links laden; aus Reviews nur `question` und `mod_quiz/feedback` (D156), alles andere bleibt Link | Review bzw. Bewertungsübersicht mit Bild als Fixture |
| O17 | Gibt es eine lesende Quelle für „kein offener Versuch“ ohne Testseite? `check_updates` liefert nur Versuchs-IDs | Testseiten nicht abrufen | geklärt (Paket 5, D70, D141): nicht nötig; `review.php` leitet bei offenem Versuch nur um, und der Umleitung folgt der Lauf nie |
| O18 | Zeigt die Bewertungsübersicht auf PANDA die Spalte Feedback (`report_user_showfeedback`)? | Feedback-Text fehlt, wenn nicht | Live-Check |
| O19 | Enthält das ICS Schließtermine aus Nutzer- und Gruppen-Overrides? | für Termine wie bisher; für Reviews nur Ersatz, wenn die Kursseite keinen Schließtermin zeigt (D155 Annahme i) | Live-Check |
| O20 | Behebt der Stückabruf den YouTube-Abbruch, und liefert googlevideo ohne starken `ETag` stabile Stücke? [V] | Stückabruf mit Bindung nach §5.2, kein Einantwort-Fallback | Live-Check im Pilot mit einem verlinkten YouTube-Video: vollständig geladen, kein `net_body`-Fehler, keine Ablehnung, kein `youtube_validator`, Y3-Zahl passend zu 1 + ⌈Größe / 10 MiB⌉ je Spur; sonst F9 |
| O21 | Unterstützt der Radicale des Nutzers MKCALENDAR, PROPFIND `Depth: 1` mit `getetag`, Basic über TLS und `current-user-principal` auf `/` oder `/.well-known/caldav`, und liefert er auf PUT einen starken `ETag`? [V] Ab calendar-confirmation auch: legt er eine Collection nur mit `VTODO` an, und wie zeigt der Client des Nutzers `STATUS:CANCELLED` und `VTODO` mit `DTSTART`? | Mock mit beiden Varianten; fehlender ETag wird aus der nächsten Liste übernommen, fehlendes MKCALENDAR meldet `dav_calendar_create_failed` | Live Kalender (§8); nur `https` nach D109 |
| O22 | Zeigt PANDA auf jeder Kursseite die Aktivitätsdaten (`showactivitydates`, `course/format/classes/output/local/content/cm.php` Z. 222–233)? Nur sie enthalten den Schließtermin eines Tests mit Overrides [V] | Ersatz aus `events.json` (O19), sonst kein Schließtermin; ein verpasster Phasenwechsel lässt das Review auf dem Stand vor Testende (D155 Annahme i) | Live-Check: Kursseiten der eingeschriebenen Kurse mit Test |
| O23 | Liefern Fremdformate wie Tiles oder Grid auf PANDA eine Kursseite `page-course-view-<format>` mit `#module-<id>` bzw. eine Abschnittsseite `course/section.php`? [V] | Kursseite für jedes Format; fehlende cms über Abschnittsseiten, sonst fehlen nur deren Kursseitenteile (D234, D240) | Live-Beobachtung, sobald ein solcher Kurs vorkommt; bisher nur `format-topics` beobachtet |
| O24 | Welche Form haben Links auf ViMP-Videoseiten in PANDA-Texten, und welche Parameter trägt ein `atto_vimp`-Iframe? [V] | Links nur Beschriftung; Iframe mit Parametern außerhalb von V1 → nur dieses Medium übersprungen (D237) | geschwärzte Kopie einer Seite mit ViMP im Text |
| O25 | Ist das Druckwerkzeug für Bücher (`booktool_print`) auf PANDA aktiv? [V] | Druckansicht; sonst nur dieses Buch übersprungen (D243) | Live-Check an einem Kurs mit Buch |
| O26 | Antwortet PANDA (Moodle 4.5) auf einen abgewiesenen Login-POST (P2) mit einer Umleitung auf `/login/index.php` ohne `testsession`, und PAUL auf ein abgewiesenes A3 mit Status 200 und erneut dem Anmeldeformular? [V] (D194; Beleg nur Moodle-Quelltext `login/index.php` Z. 286–295, 375–385; die Ursache der Abweisung ist aus der Antwort nicht bestimmbar) | so erkannt (`login_refused`, Exit 3, Sperre 12 h, Halt nach 72 h); jede andere Antwort bleibt `login_failed` (Exit 1, kein Halt) | Live-Check L-SCH1 des Nutzers mit absichtlich falschem Passwort (je Quelle ein Fehlversuch, erlaubt nach D44) |
| O27 | Sperrt das IMT ein Konto zentral nach gescheiterten Anmeldungen, und mit welcher Schwelle und welchem Zeitfenster? [V] (D194) | höchstens ein Versuch je Lauf, nach einer Abweisung 12 h Sperre, Halt nach 72 h (höchstens 7 Fehlversuche, 2 bis 3 je 24 h, für Läufe ohne `--force` und ohne `--resume`) | Auskunft IMT bzw. Nutzer |
| O28 | Zeigen die Syncthing-Apps auf Android (Syncthing-Fork), iOS (Möbius Sync) und dem Laptop die Freigabe des Servers an, nehmen sie als Receive Only an und erreichen den Server ohne `21027/udp` über globale Discovery bzw. feste Adresse? [V] (D394, D398) | Standard von Syncthing; feste Adresse `tcp://<server>:22000` auf dem Gerät | Live-Checks L-DS1–L-DS4 des Nutzers ([Plan](plans/device-sync.md) §9) |
| O29 | Erreicht der Server ViMP durch das Uni-VPN über die öffentlich aufgelöste Adresse von `videos.uni-paderborn.de`; liest OpenVPN 2.6 mit OpenSSL 3 das Netzwerkzertifikat (Version 2) ohne Legacy-Provider; erlaubt das Uni-VPN eine Dauerverbindung eines Servers und mehrere Verbindungen je Person; berühren gescheiterte VPN-Anmeldungen die IMT-Sperre? [V] (D434, D435, D437, D438, D440) | nur ViMP durch den Tunnel, ohne Tunnel direkt, Dauerverbindung, Halt nach 72 h ohne Tunnel; Zertifikatsfehler halten sofort | Live-Checks L-VPN1–L-VPN7 des Nutzers (Plan vpn §9, D492); Auskunft IMT bzw. Nutzungsbedingungen des VPN |
| O30 | Liefert die Monatsansicht (C9) im Live-Lauf dieselben Sitzungen wie PAUL im Browser, auch an sehr vollen Tagen (Auslassung ohne Hinweis)? (D559) | Rückfall mit struktureller Eins-zu-eins-Prüfung; jeder erkannte Überlauf- oder Fremdeintrag macht den Monat unvollständig | L-TT1: erster Lauf mit Rückfall, die Logzeilen `paul_sessions` zeigen `month_view` für die Monate mit kaputtem ICS und die Sitzungen gleichen PAULs Monatsansicht im Browser; L-TT2: für die Woche mit dem vollsten Tag ist die Zahl der Sitzungen je Tag in `timetable.json` gleich der Zahl der Termine je Tag in PAULs Wochenansicht im Browser; bei Abweichung Rückfall per Folgepaket abschalten oder auf Wochenseiten umstellen |
| O31 | Ordnet `general/modules.md` im ersten Live-Lauf jeden PANDA-Kurs des laufenden Semesters dem Modul zu, das PAUL im Browser zeigt, mit gleichen Credits und gleicher Dauer? (D565) | Zuordnung über die LV-Nummer im Kurznamen und die Kurs-Tabelle der Moduldetails; alles Unklare unter „Nicht in der Teilsumme“ | L-MOD3 (Plan [paul-modules](plans/paul-modules.md)): Log `paul_modules` mit `count` = Zeilen im Browser, C11 so oft wie Zeilen, Bereich vollständig, Zuordnung wie im Browser |
