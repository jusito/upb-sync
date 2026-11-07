# Intent: Uni-Stand lokal spiegeln

Autor: Lucas Briese (Student, Nutzer). Status: freigegeben 2026-10-27; Nachtrag Videos 2026-11-03
(D58–D60): vom Nutzer freigegeben 2026-11-03 nach unabhängigem Claude-Review (D62, keine offenen Befunde);
Nachtrag Preset (D64) vom Nutzer freigegeben 2026-11-03.
Nachtrag Kalender 2026-11-04 vom Nutzer freigegeben 2026-11-04 („Freigeben“, D111).
Nachtrag Test-Reviews und eigene Abgaben 2026-11-04 (D140): vom Nutzer freigegeben 2026-11-05 („Approve (Recommended)“, D153).
Nachtrag eigene Abgaben 2026-11-05 (D154): vom Nutzer freigegeben 2026-11-05 („Approve“, D154).
Nachtrag Semesterfenster 2026-11-06 (D170, D171, D213; ersetzt „Behalten wird das aktuelle Semester; Ausnahme je
Kurs per Datum.“): vom Nutzer freigegeben 2026-11-06 („Ja korrekt erfasst.“, D215).

## Problem

Was man fürs Studium wissen und haben muss, liegt verteilt in mehreren
Uni-Systemen: PANDA (Moodle) mit Dateien, Videos, Aufgabentexten, Deadlines
und Ankündigungen; PAUL mit Stundenplan und Prüfungsterminen; die
Uni-Webseite mit Vorlesungszeiten sowie An- und Abmeldephasen. Nichts davon
kommt von selbst auf die eigenen Geräte oder in einen Kalender. Termine und
Dateien muss man manuell und je Kurs zusammensuchen.

## Gewünschtes Ergebnis

Ein Dienst auf einem eigenen Server spiegelt regelmäßig und einseitig den
Stand dieser Systeme in eine lokale, sauber strukturierte Ablage: je Semester
und Kurs Dateien, Videos, Anweisungen, Termine und Ankündigungen, dazu ein
allgemeiner Teil mit Semester- und Fristenterminen. Andere Werkzeuge
(Syncthing, Kalender über Radicale/ICS, später S3 oder Paperless) lesen aus
dieser Ablage. Die Ablage hängt von keinem dieser Werkzeuge ab.

Erster Durchstich: Die Ablage ist lokal vollständig und korrekt, inklusive
Termine und Anweisungen. Die Anbindung der Werkzeuge folgt danach.

Nachtrag 2026-11-04 (Nutzer, freigegeben 2026-11-04, D111; Grundlage D96–D100): Termine werden zusätzlich in
einen eigenen CalDAV-Kalender des Dienstkontos gespiegelt, den panda vollständig verwaltet.

Nachtrag 2026-11-04 (Nutzer 2026-11-03, D140; vom Nutzer freigegeben 2026-11-05, D153): Je Kurs kommen auch die
eigene Abgabe zu jeder Aufgabe und das Review jedes beendeten eigenen Testversuchs lesbar in die Ablage. Abgerufen
wird nur, was beim Ansehen nichts verändert; einen laufenden Testversuch öffnet der Dienst nie.

## Betroffene Nutzer und Systeme

- Nutzer: ein Student mit eigenem IMT-Account.
- Quellen, nur lesend: PANDA (`panda.uni-paderborn.de`, Moodle 4.5, ViMP
  unter `videos.uni-paderborn.de`), PAUL (`paul.uni-paderborn.de`), die
  Uni-Webseiten zu Terminen und Fristen, YouTube für verlinkte Videos.
- Laufzeit: eigener Server mit Docker Compose.

## Randbedingungen

- Nur lesen: Auf den entfernten Systemen ändert der Dienst nichts dauerhaft.
  Ausnahme nur, wenn der Nutzer die konkrete Änderung ausdrücklich zweimal
  bestätigt hat.
- Zugangsdaten nur als Secret beim Start, nie in Repo, Logs oder Ablage.
- Der Mobile-Webservice von PANDA ist abgeschaltet; Zugang über die normale
  Web-Session.
- Die Quellen sind Einwegquelle: Änderungen dort überschreiben lokal.
  Synchronisiert und behalten werden die letzten `SYNC_SEMESTERS` Semester (Standard 1) und die Kurse aus
  `SYNC_EXTRA_COURSES`; Kurse außerhalb davon werden wie andere Inhalte gelöscht. Nachtrag 2026-11-05 (Nutzer, D154; vom Nutzer
  freigegeben 2026-11-05 („Approve“, D154); ersetzt
  „Eigene Abgaben werden nie gelöscht.“): Eigene Abgaben werden gespiegelt wie andere Dateien und wie sie
  gelöscht; das Projekt spiegelt, es sichert nicht.
- Videos als H.264 mit CRF 27 und Preset `veryslow`. Nachtrag 2026-11-03 (Nutzer, D58–D60): in zwei
  Stufen. Der Sync lädt Videos nur unverändert und bleibt schnell; ein eigener, dauerhaft laufender
  Dienst kodiert sie danach, eines nach dem anderen. In der Ablage erscheint nur die kodierte Fassung.
  Nachtrag 2026-11-03 (Nutzer, freigegeben 2026-11-03): Preset `veryslow` als Standard, per
  `VIDEO_PRESET` auf `medium` umstellbar (D64).
- Schonender Abruf: wenige Requests; PANDA und PAUL laufen jeden Sonntag.
  Nachtrag 2026-11-07 (Nutzer: „Deine Vorschläge passen so.“, D190): Der Sync läuft dauerhaft nach dem Zeitplan `SYNC_SCHEDULE` aus der
  `.env`; Standard ist täglich 03:00 statt sonntags. Wenige Requests bleiben das Ziel: höchstens ein Lauf je
  Stunde, und nach einer abgewiesenen Anmeldung frühestens nach 12 h ein neuer Versuch.
- Jeder Lauf schreibt Logs in ein per Bind-Mount eingebundenes Verzeichnis
  `logs/`, damit Fehler direkt daraus untersucht werden können.
- Nachtrag 2026-11-04 (Nutzer, D120–D125; vom Nutzer freigegeben 2026-11-04, „Approve“, D134): Das Projekt heißt UPB Sync, weil es
  neben PANDA auch PAUL und die Uni-Webseite anbindet; PANDA bleibt der Name des Quellsystems. Jeder Dienst hat
  einen eigenen Ordner mit eigenem Image, und `docker compose` funktioniert weiter aus dem Root.

## Geklärte Fragen

- Automatisierter Zugriff mit dem eigenen Account ist erlaubt (Nutzer).
- Der Login kommt ohne MFA und Captcha aus (Nutzer).
- Fehler werden über die Logs unter `logs/` und den Exit-Code des Laufs
  sichtbar; eine aktive Benachrichtigung ist vorerst nicht nötig.
