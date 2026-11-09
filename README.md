# UPB Sync

Spiegelt PANDA, PAUL und die Fristen-Seite der Uni-Webseite einseitig in eine lokale Ablage.

## Schnellstart

Docker mit Compose (geprüft mit v5.6.1) und ein Editor genügen.

1. `template.env` im Editor als lokale `.env` kopieren.
2. In `.env` IMT-Benutzername und Passwort eintragen: Einkommentierte Zeilen sind Pflicht, auskommentierte
   zeigen den Standard und werden nur zum Ändern einkommentiert (D173). Ohne Eintrag gelten alle Quellen
   und keine Kursauswahl. Für einen Pilotlauf `SYNC_SOURCE=panda` und die positive numerische
   `PANDA_COURSE` aus dem Kurslink einkommentieren und eintragen.
3. Zuerst nur den Kodierdienst starten, dann den Pilot über `upb-sync-live-check` laufen lassen
   (siehe [F-Bericht](#hilfe-quellauswahl-und-sicherer-f-bericht)):

```sh
docker compose up -d encode-videos
```

Das baut die Images, initialisiert die Daten-Volumes und startet nur `initialize-storage` und
den dauerhaften Kodierdienst `encode-videos`, keinen Sync. Erst nach erfolgreichem Pilot folgt
der Normalbetrieb:

```sh
docker compose up -d
```

Das startet zusätzlich den Sync als Dauerdienst: Er läuft sofort einmal im Umfang der `.env` (bei leerer Quelle
über alle Quellen) und danach zu jedem Termin aus `SYNC_SCHEDULE` (Standard täglich 03:00 Europe/Berlin, siehe
[Zeitplan und Dauerbetrieb](#zeitplan-und-dauerbetrieb)). Ein Lauf von Hand: `docker compose run --rm sync --once`
(liefert den Prozesscode des Laufs). Der erste Build kann Pakete und Basisimages herunterladen; nach einer
Codeaktualisierung baut derselbe Befehl mit Cache neu. Sync, Kodier- und Kalenderdienst laufen dauerhaft;
`docker compose up` im Vordergrund endet deshalb nicht von selbst.
Jeder Lauf schreibt; einen Probelauf ohne Schreiben gibt es nicht mehr (D158). Ein PANDA-Pilot benötigt die
vollständige Kursinventur und den globalen Kalender; die Kurs-ID begrenzt Kursinhalte.

Reale Zugangsdaten nur selbst im Editor pflegen. `.env` und Sicherungen sind ignoriert
und vom Image-Build ausgeschlossen. Compose liest die `.env` und gibt jedem Dienst nur seine
Einträge einzeln als Umgebungsvariable (D114); kein Dienst sieht die ganze Datei. Für die
Zugangsdaten (`IMT_USER`, `IMT_PASS`, `DAV_PASSWORD`) gilt die in der Vorlage erklärte einzeilige
Doublequote-Syntax: `\\` für Backslash, `\"` für Doppelquote, `$$` für Dollar. `#`, einfache
Anführungszeichen, Leerzeichen und `=` bleiben literal. **Jedes Dollarzeichen als `$$` schreiben:**
Ein einzelnes `$` ersetzt Compose still durch den Wert einer Variable oder durch nichts, und kein
Prüfschritt kann das bemerken. Keine weiteren Escapes oder Inline-Kommentare in diesen Zeilen.
Vor jedem Start prüft der One-shot-Dienst `validate-env` jede Variable (ohne Netz, ohne Werte
auszugeben): Fehlende, kurze oder ungültige Werte stoppen das ganze Projekt mit Prozesscode 4 und
einer Zeile `[validate-env] ERROR <VARIABLE>: <Regel>` in `docker compose logs validate-env`; fehlt
`.env`, gelten alle Werte als leer. Die Dienste prüfen ihre Werte beim Start noch einmal.

Verbindlich sind [Spec](docs/spec.md) und [Request-Policy](docs/request-policy.md).
A–E und F-Vorbereitung sind gegen lokale Fixtures/Loopback-Mocks geprüft. Liveabgleich,
Geräteprüfung sowie der größere Lauf bleiben dem konkreten F-Liveauftrag vorbehalten.
Testseiten (`mod/quiz/view.php`, Versuchsseiten) und Workshopseiten bleiben gesperrt; Test-Reviews lädt der Sync
nur über `mod/quiz/review.php` für Versuche aus `core_course_check_updates` (P12, siehe „Test-Reviews und eigene
Abgaben“). Ein Lauf ohne Auswahl löscht, was eine vollständig gelesene Quelle nicht mehr zeigt (siehe
[Löschen](#löschen)); das gilt auch für jeden Lauf des Zeitplans und für `--once` ohne Auswahl.

## Betrieb im Detail

`sync` bleibt nicht-root, mit schreibgeschütztem Root-Dateisystem, ohne Capabilities und
mit `restart: no`. Jeder Sync, auch der F-Kindlauf, hält die Ablagesperre
`state/.storage.lock` vom Start bis zum Ende; ein zweiter Sync wartet höchstens 10 min und endet dann
vor Log und Request mit Prozesscode 4 (`storage_blocked`). Die Sperre wirkt nur, wenn `state/`
für Sync und Kodierdienst auf demselben lokalen Dateisystem liegt (benanntes Volume oder
Bind-Mount desselben Hosts, nicht NFS/SMB).

`encode-videos` läuft aus eigenem Image `upb-sync-encode-videos:local`, dem einzigen mit `ffmpeg`,
nicht-root mit derselben UID/GID wie der Sync, mit
schreibgeschütztem Root-Dateisystem, ohne Capabilities, ohne Netz (`network_mode: none`),
ohne `.env`, Secret und Regeldatei; nur `VIDEO_PRESET` und `VIDEO_THREADS`
kommen einzeln ins Environment (siehe Videos).
Er sieht `data/`, `logs/` und `state/`. Er fragt jede Minute die Warteschlange
ab, kodiert streng nacheinander und nimmt die Ablagesperre nur für eine Übernahme; ein Sync
wartet also höchstens so lange. `restart: unless-stopped` übersteht Daemon-Neustarts und
respektiert ein bewusstes `docker compose stop`. Ein dauerhaft scheiternder Start (etwa
ungültige `VIDEO_PRESET` oder `VIDEO_THREADS`) wird mit Backoff bis 1 min neu versucht und erscheint in
`docker compose ps` als `Restarting`, ohne neue Logdatei je Versuch; der Sync meldet dann
`encoding_service_missing` bzw. `encoding_service_silent`. Status: `docker compose ps`,
`docker compose logs encode-videos` und die Zeile `encoding_state` im Sync-Log.
`docker compose down` stoppt den Dienst; offene Aufträge bleiben in `state/` und werden nach
dem nächsten Start abgearbeitet. Nur der netzlose Job `initialize-storage` (Util-Image
`upb-sync-util:local`) läuft als root: Er setzt
Modus und Eigentümer der drei frischen leeren Volume-Wurzeln, niemals rekursiv.
Bestehende passende Wurzeln bleiben unverändert; falsche Rechte werden gemeldet.
Standard ist UID/GID `1000:1000`; andere Werte über die optionalen `SYNC_UID`/`SYNC_GID` in `.env`,
nur als Zahlen. Keine Host-ID-Abfrage oder Verzeichnisvorbereitung gehört zum normalen Start.
`validate-env` läuft ebenfalls als `SYNC_UID:SYNC_GID`, ohne Netz, mit schreibgeschütztem Root-Dateisystem und
nur dem Volume `logs` für seine Konsolendatei. Beim allerersten Start gehört `logs/` noch root, weil
`initialize-storage` erst nach `validate-env` läuft: Dann schreibt `validate-env` keine Datei, meldet einmal
`[upb-sync][WARN] step=console_unavailable` und endet mit unverändertem Prozesscode; ab dem zweiten Start liegt
`logs/validate-env/console-<datum>.log` vor. Ein unbrauchbarer `SYNC_UID`/`SYNC_GID` (keine Zahl) lässt schon
Docker den Containerstart abbrechen, bevor `validate-env` eine Zeile schreibt. Docker gibt den Wert dabei wieder: in
der Ausgabe von `docker compose up` und in `docker inspect` (`.State.Error`) des nicht gestarteten Containers, nicht in
`docker compose logs`, nicht in den Docker-Events und nie in den Volumes (Docker-Abnahme operator-config, OC-R5). Diese
Ausgabe also nicht weitergeben; die Anwendung speichert den Wert nicht (Rest nach D175 (4)).

### Semesterfenster und Zusatzkurse

Ohne `PANDA_COURSE` ruft der Sync nur PANDA-Kurse des aktuellen Semesters ab (`SYNC_SEMESTERS=1`, D170); mit
`SYNC_SEMESTERS=N` das aktuelle und die N−1 davor, Kurse späterer Semester immer. Das aktuelle Semester bestimmt
das Datum in Europe/Berlin beim Laufstart (Semestergrenzen der Uni-Webseite, sonst Oktober–März und April–September).
Kurse mit `inprogress`, Kurse ohne sichere Zuordnung (`unassigned/`) und die Kurs-IDs aus `SYNC_EXTRA_COURSES`
(kommagetrennt, ohne Leerzeichen, höchstens 50, D171) ruft er immer ab. Für jeden anderen Kurs schreibt er eine Zeile
`step=course_skipped comparison=outside_window` und ruft ihn nicht ab; ein Lauf ohne Auswahl löscht ihn danach samt
Terminbestand und Kalenderterminen (D172, D212, siehe [Löschen](#löschen)). Eine Zusatz-ID, die die vollständige Kursliste nicht enthält,
meldet `step=extra_course error=course_unknown` als Warnung; der Prozesscode bleibt (D214). Ein Pilot mit
`PANDA_COURSE` ruft genau diesen Kurs ab, unabhängig vom Fenster. Ein ungültiger Wert stoppt `validate-env` mit
`[validate-env] ERROR SYNC_SEMESTERS: …` bzw. `SYNC_EXTRA_COURSES`. Hinweis: Bis zu diesem Build rief der Sync jeden
Kurs ab; mit dem Standard 1 aktualisiert er ältere Kurse nicht mehr. Eine Datumsausnahme je Kurs und
`config/kurse.yaml` gibt es nicht mehr (D213); was bleiben soll, gehört in `SYNC_EXTRA_COURSES`.

Zugangsdaten (D114): `sync` bekommt `IMT_USER` und `IMT_PASS` einzeln über `environment:` und liest
sie mit `SYNC_CREDENTIALS_FORMAT=env`; Anführungszeichen und Escapes hat Compose schon aufgelöst. Der
Sync trägt beide Werte in sein Secret-Register ein und entfernt sie danach aus seiner Umgebung;
Unterprozesse (`ffmpeg`) bekommen nur `PATH`. Kein `env_file`, kein Mount der `.env`, keine
Compose-Secrets. Die Werte stehen im Environment des Containers und sind damit für jeden mit
Docker-Zugriff sichtbar (`docker inspect`), der die `.env` ohnehin lesen kann (vom Nutzer akzeptiert).
Der direkte CLI-Weg mit `SYNC_CREDENTIALS_FILE` und den UTF-8-Zeilen `user=…`/`password=…` bleibt
außerhalb von Compose unterstützt.
Rohe Compose-Diagnosen sowie `config --environment` sind keine sicheren Berichte;
keine aufgelösten Konfigurations- oder Umgebungswerte teilen.

| Containerpfad | Inhalt | Speicherung |
|---|---|---|
| `/srv/upb-sync/data/` | gespiegelte Kurse und Termine | benanntes Volume `upb-sync_data` |
| `/srv/upb-sync/logs/` | ein JSONL-Log je Lauf, `encoding-<UTC>.log` je Dienststart, feste Positivliste; je Dienst `<dienst>/console-<datum>.log` (siehe Konsolendateien) | benanntes Volume `upb-sync_logs` |
| `/srv/upb-sync/state/` | Zustand, Terminbestände, Kodierwarteschlange, Rohquellen offener Aufträge (`parts/`), Dienststand `encoding-service.json`, Arbeitsdatei des Kodierdienstes unter `encoding-work/` (siehe Videos), Journal der Temp-Dateien in `data/` unter `temp-journal/` (siehe Lesbare Ablage), Manifest in `state.json`, Platzierungsjournal `placement.json` (nur während Ordner umbenannt werden, siehe „Lesbare Ablage“), Sperrdateien | benanntes Volume `upb-sync_state` |
| `/srv/upb-sync/config/deadline-rules.yaml` | gepflegte Regeln aus `services/sync/config/` im Checkout | readonly Compose-Config |

Die Volumes bleiben beim Beenden, erneuten Starten und Rebuild erhalten. `docker compose down`
erhält sie ebenfalls; `down -v` würde sie löschen. Die Ablage bleibt consumer-unabhängig.

Die erste Zeile jedes Logs nennt die Build-Kennung: `run_start` des Syncs und
`service_start` des Kodierdienstes tragen `version` (Paketversion) und `commit` (Commit des Images,
beim Build aus `.git/HEAD`, `refs/` und `packed-refs` gelesen, ohne git). Ein Build aus einem
Git-Worktree oder ohne lesbare Git-Daten zeigt `commit=unknown`; ungespeicherte Änderungen sind nicht
erkennbar (D65). Der F-Bericht übernimmt beide Werte. Für den Betrieb aus dem Hauptcheckout bauen.

Fehlerdiagnosen erscheinen im JSONL-Log und kompakt auf stderr. `media_start`
nennt die feste Medienart in `comparison`; `ids` enthält die Kurs-ID und, wenn
vorhanden, die cmid. Dieselben IDs tragen die Zeilen des Kodierdienstes (`job_start`,
`ffmpeg`, `job_taken_over`, `job_discarded`, `job_retry`) in dessen Log. ViMP meldet `vimp_embed` und `vimp_playercomm_fetch` vor den Abrufen;
Strukturfehler unterscheiden über `step` fehlende cmid, Embedstatus, Sources-JSON,
Secretregistrierung, Quellenwahl, Medienpfad, Playercomm-Link, Dauer und Playercommstatus
(`vimp_cmid`, `vimp_embed_status`, `vimp_sources`, `vimp_registration`,
`vimp_source_choice`, `vimp_media_path`, `vimp_playercomm`, `vimp_duration`,
`vimp_playercomm_status`). Die Auswahl und die Grenze 720p ohne Upscale bleiben erhalten.
Registrierungsabbrüche unterscheiden `vimp_reg_media_key`, `vimp_reg_token` und
`vimp_reg_query`. Nur am HTTPS-ViMP-Host (auch `:443`, ohne Userinfo) und passenden
Endpunkt werden öffentliche Metadaten ausgenommen: das aus `sources[].src` gelesene
`format` bei `/getMedium/<key>.mp4` unabhängig von Wert und Länge; die Quell-URL
bleibt unverändert. Bei `playercomm` bleiben die Ausnahmen `action=mediaview`,
`context=embeded` und eine dezimale `id`.
Andere nichtleere Querywerte bleiben konservativ geschützt; vorhandene leere oder
zu kurze Keys/Tokens brechen ab. Bereits registrierte Secrets werden nie entfernt.
Die bestehende Request-Policy entscheidet weiterhin, welche Parameter erforderlich sind.
Der Schreibschutz unterscheidet `secret_path`, `secret_json`, `secret_structure`,
`secret_stream`, `secret_stream_completion`, `secret_part_resume`, `secret_part_stream`,
`secret_part_completion` und `secret_file_entry` (Metadaten vor dem Ersetzen).
Bei Stromprüfungen unterscheidet `comparison` einen `variant_finding` vom konservativen
Abbruch über der Grenze (`open_encoding_boundary`); `variant_finding_and_encoding_boundary` meldet beides.
Die Kennungen enthalten keine Secretwerte oder Registrierungsherkunft. Grenzen und
Schreibschutz bleiben unverändert; ohne Grundkennung bleibt die Ursache unbekannt.
`net_head` beziehungsweise `net_body` nennen in `comparison` eine feste HTTPX-Kategorie,
etwa `connect_error`, `read_error`, `remote_protocol_error`, `decoding_error` oder `read_timeout`;
unbekannte Transportfehler werden `transport_error`. Diese zusätzlichen Diagnosezeilen
zählen keine weiteren Requests. Fehlercodes und Exit-Codes bleiben erhalten; URLs,
Quelltexte, Titel, Dateinamen und ursprüngliche Exceptiontexte werden nicht ausgegeben.
Ein abgelehnter Download (`download_reply`) nennt in `comparison` immer die Ursache: `status`,
`redirect`, `login_redirect` (Umleitung auf `/login/`), `encoding`, `html_type`, `moodle_page` oder
`rule`; den HTTP-Status trägt die Requestzeile, `Location` wird nie geloggt. HTML-Dateien aus PANDA
(Endung `.html`, `.htm`, `.xhtml`, etwa `index.html` in einem Ordner) werden übernommen, wenn sie direkt
und ohne Umleitung kommen und keine Merkmale einer Moodle-Login- oder Fehlerseite enthalten (sonst
`moodle_page`, D67, D73). Ein Dateisystemfehler
heißt `os_error` mit einer errno-Klasse (`enospc`, `edquot`, `eacces`, `eperm`, `erofs`, `eio`,
`enoent`, `enametoolong`, `emfile`, sonst `other`, ohne errno `none`). Fehlerzeilen mit bekanntem
Ziel tragen `file_class`, die Klasse der Dateiendung (`pdf`, `html`, `office`, `video` …), nie den
Namen. Gewollte Überspringungen sind keine Fehler: Tests und Workshops loggen `activity_skipped`,
Kurse mit Lehrendenrolle `course_skipped`, jeweils Stufe `info` mit dem Grund in `comparison`
(`blocked_d42`, `blocked_n27`, `role_teaching`) und ohne `error`.
Bei `youtube_version` unterscheidet `step` Kopf- und Stückstatus
(`youtube_first_status`, `youtube_next_status`), Kopffehler (`youtube_first_head`, `youtube_range_head`),
Encoding, Rangestatus/-grenzen, Gesamtgröße, Validator, Redirect-Ziel, Teilzustand und zu
kurzen/langen Body (`youtube_encoding`, `youtube_range_status`, `youtube_range`,
`youtube_total_size`, `youtube_validator`, `youtube_redirect_resource`, `youtube_part_state`,
`youtube_body_too_short`, `youtube_body_too_long`). Es gibt keine Einzelantwort ohne `Range` mehr:
Eine 200-Antwort oder ein fehlendes `Content-Range` verwirft die Spur.

### Zeitplan und Dauerbetrieb

Der Dienst `sync` läuft dauerhaft (`upb-sync-scheduler`, `restart: unless-stopped`) und startet zu jedem Termin aus
`SYNC_SCHEDULE` genau einen Lauf als eigenen Prozess (`upb-sync-start` mit der Auswahl aus der `.env`, D190, D191).
Ein normaler Fehler (Exit 1, z. B. Netz) wartet auf den nächsten Termin.

- **Ausdruck:** Cron mit fünf Feldern Minute, Stunde, Tag, Monat, Wochentag (0 und 7 = Sonntag), Uhrzeit
  Europe/Berlin, genau eine Minute (höchstens ein Lauf je Stunde). Beispiele: `0 3 * * *` täglich 03:00 (Standard),
  `30 5 * * 0` sonntags 05:30, `0 8-18/2 * * 1-5` werktags alle zwei Stunden. In der `.env` mit oder ohne
  Doublequotes, ohne `$`; die Änderung wirkt nach `docker compose up -d`. `validate-env` prüft den Ausdruck und nennt
  nur die Regel. Fällt eine Uhrzeit durch die Umstellung auf Sommerzeit aus (02:00–02:59), entfällt der Termin an
  diesem Tag; bei der Umstellung auf Winterzeit zählt die doppelte Uhrzeit nur einmal.
- **Nachholen:** Beim ersten Start (und nach `--resume`) läuft sofort ein Lauf. War der Dienst über einen oder mehrere
  Termine aus, holt er beim Start genau einen Lauf nach. Termine während eines Laufs entfallen (`slots_skipped`). Ein
  abgebrochener Lauf wird nicht wiederholt.
- **Abgewiesene Anmeldung:** Weist PANDA oder PAUL die Anmeldung ab (`login_refused`, Exit 3; Ursache offen:
  Zugangsdaten, Konto oder eine Störung der Anmeldung), startet der nächste Lauf frühestens 12 h später
  (`comparison=login_backoff`). Die Sperre gilt ab dem Start jedes Laufs und auch für Handläufe. Solange O26 nicht
  live bestätigt ist, besser höchstens täglich laufen lassen: Eine nicht erkannte Abweisung bleibt `login_failed`
  ohne Sperre.
- **Abgebrochener Lauf (D470):** Der Lauf meldet dem Zeitplaner, ob die Anmeldung bei PANDA und PAUL erfolgreich
  war. Bricht ein Lauf danach ab (Strg+C, `docker compose stop`) oder stürzt ab, hebt der Zeitplaner die Sperre nach
  dem Ende des Laufs auf; der nächste Lauf startet sofort. Endet er vor oder während der Anmeldung (auch während
  PAULs Anmeldung nach der von PANDA), sperrt er 3 h, bei einer Abweisung 12 h. Wird der Zeitplaner selbst beendet,
  solange der Lauf noch läuft (etwa `docker kill`), bleiben 3 h, auch nach erfolgreicher Anmeldung. `login_blocked` mit `at=<bis>` nennt das Ende der Sperre; wer früher muss,
  nutzt `--force`.
- **Lauf von Hand:** `docker compose run --rm sync --once` (Auswahl aus der `.env`) oder
  `docker compose run --rm sync --source panda --course 12345` (Argumente wie `upb-sync`). Er wartet auf einen
  laufenden Lauf (`run_lock_wait`) und endet mit dessen Code. Bei Sperre endet er mit Exit 4 `login_blocked`
  (`at=<bis>`), im Halt mit Exit 5. `--force` (`--once --force`, `--force --source …`) läuft trotzdem: eine bewusste
  Ausnahme, die zusätzliche Fehlversuche bei PANDA oder PAUL verursachen kann. Die Schranke von höchstens 7
  Abweisungen bis zum Halt und höchstens 3 je 24 h gilt nur ohne `--force` und ohne Zurücksetzen des Stands
  (`--resume`). Außerhalb des Zeitplanerstands bleiben `upb-sync-live-check` (nur mit Liveauftrag) und ein direkter
  Aufruf mit `--entrypoint upb-sync-start`; diesen nicht für wiederholte Versuche nutzen. Der alte Aufruf
  `docker compose run --rm sync` ohne Argumente startet einen zweiten Zeitplaner und endet bei laufendem Dienst nach
  10 s mit Exit 4 `scheduler_busy`. `--help` und `--source uni-web` laufen ohne Prüfung.
- **Zeilen:** `scheduler_start`, `run_planned` (`at=` nächster Termin in UTC, `comparison=first_start`, `catch_up`,
  `slot` oder `login_backoff`), `sync_run_start`, `sync_run_end` (Exit-Code, Klasse, Dauer), `scheduler_stop`; in
  `docker compose logs sync` und in der Konsolendatei. Der Lauf selbst schreibt wie bisher `logs/<zeitstempel>.log`.
- **Stand:** `state/sync-scheduler.json` (letzter Lauf, Sperre, laufende Folge, Halt). Ist er ungültig, endet der
  Dienst mit Exit 4 `scheduler_state_invalid`; `--resume` setzt ihn zurück.

#### Sync angehalten

Kritische Fehler halten den Dienst an, wenn sie über eine Frist in jedem Lauf auftreten (D193): `login_refused`
(Exit 3) 72 h lang, `run_not_startable` (Exit 4: Verzeichnisse, Migration, Ablagesperre) und `run_crashed` (Kind
abgestürzt, etwa OOM-Kill) je 24 h. Dann zeigt `docker compose ps` den Dienst als `Restarting (5)`, und jeder Neustart
schreibt nur `[upb-sync][ERROR] error=scheduler_halted comparison=<klasse> at=<seit>`, ohne Lauf und ohne Request.
Ein Lauf mit Exit 0, 1 oder 2 beendet jede Folge. Nach Behebung der Ursache (`.env`, Konto, Speicher) oder dem Ende
einer Störung fortsetzen:

```sh
docker compose run --rm sync --resume
```

Das löscht den Zeitplanerstand, nur wenn weder der Dienst noch ein Handlauf läuft (sonst Exit 4 `scheduler_busy`);
spätestens nach 1 min startet Docker den Dienst neu, und er läuft sofort. Die Neustart-Zeilen füllen
`docker compose logs`; dafür die Log-Rotation von Docker nutzen (die Konsolendatei ist begrenzt).

### Konsolendateien

Jeder Dienst schreibt seine geprüfte Konsolenausgabe zusätzlich nach `logs/<dienst>/console-<JJJJ-MM-TT>.log`
(`sync`, `encode-videos`, `calendar-sync`, `validate-env`; Datum UTC, je Zeile ein Zeitstempel), auch Startfehler vor
dem Lauf-Log, `calendar_disabled` und Signale (D175 B, D211). Die Datei erhält nur Zeilen, die schon geprüft auf stderr
gingen, und wächst je Tag höchstens auf 4 MiB (danach einmal `step=console_truncated`); Dateien älter als 14 Tage
entfernt der Dienst in seinem eigenen Ordner. Ist der Ordner nicht beschreibbar oder ein Symlink, meldet der Dienst
einmal `step=console_unavailable` auf stderr und läuft unverändert weiter. `initialize-storage` schreibt keine Datei.
Von jedem Einstieg an schreiben Pythons Fehler-, Warn- und `logging`-Kanäle nur feste Zeilen (`internal_error`,
`python_warning`, `library_log`) mit fester `location`: ein Paar `<modul>:<funktion>` des eigenen Quelltexts, sonst nur
das bekannte erste Segment (`upb_sync_core:exception`, `httpx:log`, `builtins:UserWarning`; bei fremdem Code mit
der Ausnahmeklasse aus einer festen Liste, etwa `httpx:UnicodeEncodeError`, D411) oder `other:exception`,
`other:log`, `other:warning` (D176). Rest: Was fremder Code roh auf stderr schreibt und Dockers eigene Ereignisse
(Neustart, OOM-Kill) stehen nur in `docker compose logs`, nicht in der Konsolendatei.

### Vorhandene Hostbestände weiterverwenden

Vor dem ersten neuen Start die Vorlage `docs/examples/compose.override.yaml` als
`compose.override.yaml` in den Repository-Root kopieren und die bisherige UID/GID übernehmen; Compose
lädt die Datei automatisch, Git ignoriert sie. Das Override bindet nur die drei zuvor aus den Volumes
exportierten Verzeichnisse `.local/export/{data,logs,state}/` in den Sync ein und `data/`,
`logs/` und `state/` derselben Hostpfade in `encode-videos`. Die Ziele liegen unter `/srv/upb-sync/`.

**Migration:** Ein eigenes Override braucht den Block `encode-videos` mit denselben drei Bind-Mounts.
Fehlt er, arbeitet der Dienst auf den benannten Volumes, und der Sync meldet
`encoding_service_missing` (Exit 1).
Fehlende Verzeichnisse werden abgewiesen. Der root-Job sieht diese Bind-Mounts nicht.
Es gibt keine automatische Übernahme, Löschung oder Rechteänderung des Altbestands.
Ohne Opt-in verwendet ein neues Deployment eigene benannte Volumes.

### Hilfe, Quellauswahl und sicherer F-Bericht

Nach vorhandenem Image ohne Secret/Mounts Hilfe lesen:

```sh
docker run --rm upb-sync:local --help
```

Explizite CLI-Argumente ersetzen die Quell-/Kurs-Auswahl aus `.env`.
`SYNC_UID` und `SYNC_GID` werden auch dann und im F-Kindprozess vor Requests geprüft.
Nach konkretem Liveauftrag (Beispiel-ID durch die beauftragte Kurs-ID ersetzen):

```sh
docker compose run --rm --entrypoint upb-sync-live-check sync --source panda --course 12345
docker compose run --rm --entrypoint upb-sync-live-check sync --source paul
docker compose run --rm --entrypoint upb-sync-live-check sync --source uni-web
```

Der Image-Einstieg startet genau ein `upb-sync-start`-Kind, verwirft dessen rohe stdout/stderr
und verwendet die vorhandene strenge Logauswertung. Kein Neustart oder zusätzlicher Login.
Eine frische `SYNC_RUN_ID` korreliert ausschließlich den eigenen Lauf. Alte, fremde,
ungültige oder unvollständige Logs bestätigen keinen Erfolg. Quellfehler-/Signalstatus bleibt;
ein Quellerfolg ohne gültigen Beleg wird 1. Der Pilot schreibt den globalen Monatskalender-
Fortschritt nicht fort, damit ein späterer Gesamtlauf fremde Termine nachliest.

Ein vorhandenes Volume-Log rein offline auswerten, mit vorhandenem Image und ohne Build/Pull:

```sh
docker compose run --rm --no-deps --pull never --entrypoint upb-sync-live-check sync --source panda --course 12345 --report logs/20261028T120000Z.log
```

Die Auswahl und der Logname sind Beispiele. Kein Init, Quelllauf, Transport oder Zugangslader;
die Zugangsdaten im Environment liest er nicht. Der Bericht enthält nur feste
Kennungen, Fehlercodes und Zahlen, keine Namen, Pfade, URLs, Titel oder Rohzeilen.
Pflichtfelder, Quellregelzugehörigkeit und Requestabschlüsse werden gegengeprüft.
Bodytransfer und RAM-Spitzen bleiben `not_measured`. Der Bericht nennt außerdem
`pending_files` und den Kodierstand `encoding` (`open`, `discarded`, `service`); sein
`ffmpeg`-Zähler bleibt 0, weil nur der Kodierdienst kodiert (Belege in dessen Log). Für den
Pilot muss `encode-videos` laufen; Geräteprüfung und zweiter Pilotlauf folgen, wenn keine
Aufträge des Kurses mehr offen sind. UI-/Geräte- und private Hashprüfungen
bleiben Operatoraufgaben nach [AP F](docs/plans/AP-F.md). Berichte privat unversioniert halten.

### Löschen

Das Projekt spiegelt, es sichert nicht (D154). Ein Lauf ohne `--source` und `--course` (`scope: full`) löscht am
Ende, nachdem alle Quellen gelesen und geschrieben haben, was in einem vollständig gelesenen Bereich fehlt (D280); ein
Pilot oder Einzelquellenlauf löscht nie. Ein unvollständiger Bereich (Seite nicht erkannt, Download-Fehler,
übersprungenes Element, Fehlerquote H4) hält nur seine eigenen Löschungen auf.

- **Was entfällt (D282, D283, D287, D288):** verschwundene Dateien samt State-Eintrag (auch unfertige Teile und
  Empfänger offener Kodieraufträge; ein verbleibender Empfänger wird Hauptziel), Aktivitäten, Abschnitte,
  Ankündigungen, Termine (je Terminbestand), Kurse außerhalb des Semesterfensters oder aus der Kursliste
  verschwundene Kurse und der allgemeine Teil älterer Semester ohne Kursordner. `review-<k>.md`, `review-<k>/` und
  `feedback.md` einer verschwundenen Aktivität bleiben bis zur Kurslöschung (D40); `my-submission/` einer nicht
  gelesenen Aufgabe, nicht neu geladene Reviews und `announcements/` bei unvollständigem Forum bleiben unverändert.
- **Schutz:** nie gelöscht werden `unassigned/`, Kurse mit Rolle lehrend oder unklar, laufende Kurse und Kurse im
  Fenster. Gelöscht wird nur Eigenes (Datei mit State-Eintrag, Manifest-Pfad, erzeugte Datei), nur reguläre Dateien,
  nie über einen Symlink, Ordner nur per `rmdir`. Fremde Dateien (Notizen, `.stignore`, Syncthing) bleiben samt
  Ordner; das meldet `step=deletion_skipped comparison=foreign_content` (bzw. `not_regular`). Aufräumen bleibt dem
  Nutzer.
- **Zurückstellen und bestätigen (D284):** H2 (Kennzahl sinkt um ≥ 50 % und ≥ 3), H3 (von > 0 auf 0) und M (Löschungen
  ≥ 50 % und ≥ 3 des eigenen Bestands derselben Art; für Kurse und Semesterteile über alle zusammen, `window`)
  stellen die neuen Kandidaten eines Bereichs zurück: nichts gelöscht, `warning` `step=deletion_deferred` mit
  `comparison` `h2`, `h3`, `mass` oder `window`, Exit 2. Der nächste Lauf ohne Auswahl bestätigt genau diese
  Kandidaten, wenn sie weiter fällig sind (`step=deletion_confirmed`); niemand muss etwas tun (D212). Wer nicht
  warten will, startet den Lauf von Hand: `docker compose run --rm sync --once` (ohne Auswahl in der `.env`).
- **Umstieg (D286 (4)):** Der erste Lauf ohne Auswahl mit diesem Build setzt nur die Basen und löscht nichts, auch
  nicht wegen des Fensters. Ab dem zweiten entfallen liegengebliebene verschwundene Inhalte und die Kurse älterer
  Semester, die der Sync vor D170 abgerufen hat; bei vielen Kursen stellt der Fensterschutz im zweiten Lauf zurück,
  und der dritte löscht. Dasselbe gilt nach einem Verlust von `state/`; alte Dateien ohne Eintrag gelten dann als
  fremd und bleiben.
- **Fehler:** Eine Datei, die sich nicht löschen lässt (Rechte), bleibt samt Eintrag: `error` `step=delete
  error=os_error`, Exit 1, der nächste Lauf versucht es erneut. Dateien gehören `SYNC_UID:SYNC_GID`. Ein harter
  Abbruch mitten im Löschen schadet nicht: Der nächste Lauf leitet dieselben Löschungen neu ab.
- **Kalender (D289, D326):** Jeder Termin, den ein Lauf aus einem Bestand entfernt, hinterlässt einen Tombstone in
  `state/event-tombstones.json` (90 Tage, höchstens 20 000); einen bewusst entfernten Terminbestand trägt der Sync in
  `retired_stores` ein. Der Kalenderdienst löscht genau diese Termine; zurückgestellte markiert er (Abschnitt
  Kalender).
- **Log:** je Bereich und Art `step=deleted` mit `comparison` (`file`, `activity`, `section`, `announcement`,
  `events`, `course`, `semester`) und `count`, ohne Pfade.

### Exit-Codes

Die Prozesscodes sind `0` für vollständig, `1` für Fehler/unvollständig, `2` für
zurückgestellte Löschungen (kein Bereich unvollständig, mindestens einer zurückgestellt, siehe [Löschen](#löschen)),
`3` für eine abgewiesene Anmeldung (`login_refused` oder `password_expired`, vor 1 und 2) und `4` für ungültigen
Aufruf, Zugang, Speicherrechte,
eine länger als 10 min belegte Ablagesperre (`storage_blocked`), eine gescheiterte Umstellung
(`migration_failed`) oder ein altes Mount-Ziel eines Overrides (`old_mount_path`, siehe [Umstieg auf UPB Sync](#umstieg-auf-upb-sync)). `130` bzw. `143`
heißt: Der Lauf wurde mit SIGINT (Strg+C) bzw. SIGTERM (`docker compose stop`) abgebrochen (128 +
Signalnummer, D72). Er schreibt dann `run_aborted` und `run_end` ins Log, räumt Temp-Dateien auf, gibt
die Ablagesperre frei, wird nicht als Lauf vermerkt und löscht nichts; ein zweites Signal während des
Beendens bleibt wirkungslos. `upb-sync-live-check` meldet einen solchen Lauf als unvollständig. Der Meldebereich
`panda:encoding` führt zu `1`, wenn ein noch nicht gemeldeter verworfener Auftrag eines Kurses
dieses PANDA-Laufs vorliegt oder ein Auftrag offen ist und der Kodierdienst fehlt oder still
ist. Offene Aufträge bei laufendem Dienst und Wiederholungsmeldungen ändern den Code nicht.
Der Zeitplaner `upb-sync-scheduler` endet mit `0` nach einem Signal oder `--resume`, `1` bei einem internen Fehler
(auch wenn er seinen Stand nicht schreiben kann; dann startet kein Lauf), `4` bei ungültigem Aufruf oder Ausdruck,
`scheduler_busy`, `scheduler_state_invalid` oder (Handlauf) `login_blocked` und `5` im Halt; ein Handlauf sonst mit
dem Code seines Laufs.
`docker compose run` gibt den Prozessstatus zurück. Der Compose-Client bei `up` hat eine
eigene Exit-Semantik; der angezeigte Containerstatus zeigt den tatsächlichen Jobabschluss.

### Umstieg auf englische Namen

Env-Variablen, CLI-Optionen, Compose-Namen und Containerpfade, Log-Felder und -Werte, F-Bericht,
Fehlercodes und Hilfetexte heißen englisch (D68, D75–D80); die gültigen Namen stehen in
`template.env`, `compose.yaml`, `--help` und spec §7.3. Frühere Namen werden nicht gelesen. Für ein
bestehendes Deployment gilt die Umstiegsliste in
[Plan english-contracts §5](docs/plans/english-contracts.md#5-migration-für-den-operator): Lauf
stoppen, `.env` und eigenes Override anpassen, bauen, nur `initialize-storage` starten, ein benanntes
Abgabe-Volume mit Inhalt kopieren, erst dann `docker compose up -d`. Die Umstiegssperren dafür sind
entfallen (D157): Die zwei alten Auswahlvariablen und ein alter Abgabeordner in der Wurzel wirken nicht mehr und
stoppen keinen Lauf; eine vergessene alte Auswahlvariable macht aus einem Pilot still einen Gesamtlauf (wie
D133). Alte Logs bleiben als
Dateien liegen, der F-Bericht wertet sie nicht mehr aus. Ein Dienststand mit früheren Fehlercodes gilt
als fehlend: Der Kodierdienst beginnt mit neuer Epoche, noch nicht gemeldete Verwerfungen erscheinen
nicht mehr im Sync-Bericht, offene Aufträge bleiben und werden kodiert (D78).

## Umstieg: Zugangsdaten als Umgebungsvariablen

Ab diesem Stand liest Compose die Zugangsdaten aus der `.env` und gibt sie einzeln weiter (D112, D114);
das bisherige Datei-Secret `uni_credentials` (Mount der ganzen `.env`) und der Wert
`SYNC_CREDENTIALS_FORMAT=operator-env` entfallen ohne Übergang (D68). Die `.env` bleibt unverändert,
ihre Grammatik auch. Wirksam mit `git pull` und `docker compose up -d`; neu läuft vorher jedes Mal
`validate-env`. Ein eigenes `compose.override.yaml`, das `uni_credentials`, `secrets` oder
`SYNC_CREDENTIALS_FORMAT` setzt, muss diese Einträge entfernen; die Vorlage
`docs/examples/compose.override.yaml` setzt nur Volumes und ist nicht betroffen. Ein altes Image mit
neuer Compose-Datei oder umgekehrt endet vor jedem Request mit Exit 4 (`credentials_missing`).

## Umstieg auf UPB Sync

Das Projekt heißt UPB Sync (D124); Compose-Projekt, Volumes, Images, Befehle, Env-Variablen und
Containerpfade heißen `upb-sync` (D125, D129, D131). Die neuen Volumes beginnen leer; die alten werden
nie gelesen und nicht migriert. Reihenfolge für ein bestehendes Deployment:

<!-- rl8-old-names:begin -->
1. Im alten Stand `docker compose down` (ohne `-v`). Das stoppt den dauerhaft laufenden alten
   Kodierdienst des Projekts `panda`; sonst liefen zwei Kodierdienste auf denselben
   Bind-Verzeichnissen. Nachträglich geht auch `docker compose -p panda down`.
2. `git pull`.
3. `.env`: `PANDA_SOURCE` → `SYNC_SOURCE`; `PANDA_DRY_RUN` und `PANDA_VIDEO_MAX_MIB` entfallen ersatzlos
   (D158, D159); `PANDA_COURSE` bleibt. Ein vergessener alter Name wird still ignoriert, es gilt der
   Standard des neuen Namens (aus einem Pilot würde ein Gesamtlauf).
   `COMPOSE_PROJECT_NAME` darf nicht gesetzt sein. Eine alte Zeile
   `COMPOSE_FILE=compose.yaml:compose.bind.yaml` entfernen (`compose.bind.yaml` gibt es nicht mehr).
   **Wer sie genutzt hat, muss in Schritt 4 die Vorlage kopieren.** Ohne Override laufen `sync` und
   `encode-videos` still auf den neuen, leeren benannten Volumes statt auf den Hostverzeichnissen.
4. Hostverzeichnisse weiter einbinden:
   - Bisher `compose.bind.yaml` über `COMPOSE_FILE`: `cp docs/examples/compose.override.yaml compose.override.yaml`
     (Ziele schon unter `/srv/upb-sync/`, Quellen wie bisher `.local/export/…`; eigene Änderungen an
     `compose.bind.yaml` übernehmen).
   - Bisher eigenes `compose.override.yaml`: Ziele `/srv/panda/` → `/srv/upb-sync/`, z. B.
     `sed -i 's#/srv/panda/#/srv/upb-sync/#' compose.override.yaml`, oder die Vorlage neu kopieren. Vergessen →
     `sync` und `encode-videos` enden mit Exit 4 `old_mount_path` (der Kodierdienst erscheint als `Restarting`).

   Prüfen: `docker compose config --format json | grep -c '"type": "bind"'` muss bei Hostverzeichnissen
   größer als 0 sein; 0 heißt, das Override fehlt.
5. `docker compose up -d`: baut die drei Images, legt die Volumes `upb-sync_*` an,
   `initialize-storage` richtet sie ein.
6. Alte Volumes und das alte Image aufräumen (nur der Nutzer, ohne Prüfung und Kopie, D130). Die
   Namen gelten für einen Checkout im Verzeichnis `panda` ohne `COMPOSE_PROJECT_NAME`. Zuerst ansehen:

   ```sh
   docker volume ls --filter label=com.docker.compose.project=panda
   ```

   Dann aufräumen:

   ```sh
   docker volume rm panda_data panda_logs panda_state panda_submissions
   docker image rm panda-sync:local
   ```

   Ein Volume unter dem alten Abgabenamen aus der Zeit vor den englischen Namen steht in keiner
   aktuellen Compose-Datei; zeigt die Liste es, entscheidet der Nutzer selbst.
<!-- rl8-old-names:end -->

**Folgen:** Bei Bind-Mounts (Override) bleiben `data/`, `logs/` und `state/` in den
Hostverzeichnissen; nichts geht verloren, die Kodierwarteschlange bleibt. Bei benannten Volumes sind
die neuen Volumes leer; der nächste Sync lädt alles neu, was PANDA, PAUL und Uni-Web noch zeigen.
Mit dem Aufräumen gehen verloren: eigene Abgaben, die nach der Bewertung nicht mehr abrufbar sind
(D39), schon exportierte Bewertungen, Feedback und Reviews, die PANDA nicht mehr zeigt
(D40), die Kodierwarteschlange samt Rohfassungen und alte Logs. Der Nutzer hat dieses Risiko akzeptiert (D130). Syncthing und andere Consumer bleiben bei
Bind-Mounts unverändert; bei Volumes zeigen sie den neuen, zunächst leeren Stand.

## Kalender (CalDAV)

Der dauerhafte Dienst `calendar-sync` spiegelt alle Termine der Ablage (PANDA-Fristen und -Termine, Beginn und
Ende der Vorlesungszeit, An- und Abmeldephasen, PAUL-Stundenplan und -Prüfungen) in genau einen
Kalender auf einem eigenen CalDAV-Server, z. B. Radicale (D96–D117), und Aufgaben, Tests und Workshop-Abgaben
zusätzlich in eine Aufgabenliste daneben (D313). Er liest nur `state/state.json`, `state/events/` und
`state/event-tombstones.json`, nie `data/`, und sendet nur an den Server aus `DAV_SERVER` (request-policy §2.7).
Ohne `DAV_*` ist der Dienst aus und wartet untätig.

- **Löschen nur nach ausdrücklicher Löschung des Syncs (D326, D327):** Entfernt der Sync einen Termin aus einem
  Bestand (Löschung nach „Löschen“ oben, Ersetzung, Umzug), vermerkt er einen Tombstone; genau diese Termine löscht der
  Dienst, dazu die Termine eines bewusst entfernten Bestands (`retired_stores`) und Termine ohne Zeitpunkt. Der
  Exit-Code des Syncs spielt keine Rolle. Fremde Einträge (nicht von UPB Sync angelegt) löscht er in jeder Runde (D98).
- **Reste von Hand löschen (D328):** Eigene Einträge, die der Sync nicht ausdrücklich entfernt hat, bleiben stehen:
  nach Verlust von `state/` oder eines Bestands, nach einem Abbruch mitten im Schreiben, nach einer Kalenderpause über
  90 Tage und für Termine, die vor diesem Update verschwunden sind. Das Log zählt sie (`metric=items_orphaned` bzw.
  `tasks_orphaned`); löschen lassen sie sich im Kalenderprogramm oder auf dem Server.
- **Markierung (D311, D312):** Stellt der Sync die Löschung eines Termins zurück (`deletion_deferred`), trägt der
  Eintrag `STATUS:CANCELLED` (im Programm meist durchgestrichen) und als erste Beschreibungszeile `CANCELED`, bis der
  Sync ihn entfernt oder er wieder auftaucht. Das gilt auch für alle Termine eines zurückgestellten Kurses oder
  Semesterteils.
- **Aufgabenliste „UPB Sync Aufgaben“ (D313–D316):** `<home>upb-sync-tasks/`, nur Aufgaben (`VTODO`), je PANDA-Aufgabe,
  Test und Workshop-Abgabe eine mit Fälligkeit (`DUE`), Beginn (`DTSTART`, dazu die Zeile `Ab: …` in der Beschreibung
  und bis zum Beginn der Präfix `[ab TT.MM.] ` im Titel) und Link. Erledigt (`COMPLETED`) wird eine Aufgabe, sobald
  PANDA die eigene Abgabe als abgegeben zeigt bzw. ein Testversuch beendet ist; Workshops nie automatisch. Ein Häkchen
  oder eine andere Änderung im eigenen Programm bleibt, bis sich die Aufgabe bei uns ändert (Einwegsync); eine
  gelöschte Aufgabe legt die nächste Runde neu an. Die Fristen bleiben zusätzlich als Termine im Kalender.
- **Belegt und frei (D340, D344, D350):** Als belegt gelten nur Termine mit Dauer: PAUL-Stundenplan und -Prüfungen,
  PANDA-Termine und Treffen mit Beginn und Ende. Alles andere ist frei: Fristen (Abgabe, öffnet, schließt, letzte
  Abgabemöglichkeit, Bewertung) stehen als Zeitpunkt ohne Dauer im Kalender, auch wenn die Quelle ein Ende nennt;
  Termine nur mit Datum, auch Prüfungen, sind ganztägig und frei.
- **Semester und Vorlesungszeit (D341):** Das Semester bekommt keinen Eintrag. Die Vorlesungszeit erscheint als zwei
  ganztägige freie Marker „Vorlesungsbeginn“ und „Vorlesungsende“; die Beschreibung nennt den ganzen Zeitraum.
- **An- und Abmeldephasen (D343, D348):** Jede Phase ist ein ganztägiger freier Balken über ihre Tage; hat sie eine
  Uhrzeit, steht sie in der Beschreibung (`Zeitraum: TT.MM.JJJJ hh:mm – TT.MM.JJJJ hh:mm`). Jede Anmeldephase ist
  zusätzlich eine Aufgabe in der Aufgabenliste, fällig am Ende der Phase und nie automatisch erledigt; Abmeldephasen
  nicht.
- **Erinnerungen (D345–D347):** Nur offene Aufgaben erinnern (`VALARM`, nur Anzeige): zum Beginn und zur Halbzeit
  zwischen Beginn und Fälligkeit, die Halbzeit erst ab 2 Tagen Spanne; ohne früheren Beginn 1 Tag vor der Fälligkeit.
  Ein Datum ohne Uhrzeit zählt als 08:00. Erinnerungen in der Vergangenheit werden nie geschrieben, und ihr Verstreichen
  löst keinen Request aus. Termine im Kalender erinnern nicht. Eigene Änderungen an Erinnerungen (Schlummern, Löschen)
  bleiben wie ein Häkchen, bis sich die Aufgabe bei uns ändert.
- **Einmaliges Neuschreiben nach dem Update auf diese Darstellung:** Die erste Runde schreibt jeden Termin mit Uhrzeit,
  jede Phase mit Uhrzeit und jede offene Aufgabe einmal neu (mit `If-Match`), löscht die bisherigen Semester-Einträge
  und den Balken der Vorlesungszeit und legt die Marker und die Anmeldeaufgaben an. Ganztägige Termine, erledigte und
  markierte Aufgaben bleiben ohne Request. Ein Häkchen an einer bei uns offenen Aufgabe wird dabei einmal überschrieben.

### Einrichtung für den Livebetrieb (Operator)

Agenten führen diesen Schritt nicht aus; er braucht echte Zugangsdaten und den eigenen Server.

1. Auf dem eigenen Radicale ein eigenes Dienstkonto anlegen, Vorschlag `upb-sync`, mit eigenem Passwort.
   Der Server muss per `https` mit einem DNS-Namen und einem öffentlich gültigen Zertifikat erreichbar
   sein, etwa hinter einem Reverse-Proxy (D109); `http`, IP-Adressen und eigene CAs lehnt der Dienst ab.
2. In der `.env` (nur selbst im Editor) die drei Werte setzen, z. B.:

   ```sh
   DAV_SERVER=https://dav.example.org/
   DAV_USER=upb-sync
   DAV_PASSWORD="<Passwort in Doublequote-Syntax, jedes $ als $$>"
   ```

   `DAV_SERVER` ist die Basis-URL des Servers (ein Pfad wie `https://dav.example.org/radicale/` ist
   erlaubt). Der Dienst findet Principal und Kalender-Home selbst (`/.well-known/caldav`) und legt den
   Kalender `<home>upb-sync/` mit dem Anzeigenamen „UPB Sync“ an oder übernimmt ihn.
3. Wer Hostverzeichnisse nutzt (`compose.override.yaml`), ergänzt den Block `calendar-sync` mit `logs`
   und `state` aus `docs/examples/compose.override.yaml`; sonst arbeitet der Dienst auf leeren Volumes und
   wartet (`service_waiting`, `comparison=state_unavailable`).
4. Starten bzw. nach einer Änderung der `.env` neu erstellen:

   ```sh
   docker compose up -d calendar-sync
   docker compose logs validate-env calendar-sync
   ```

   Erwartet (Live-Prüfung L1, Plan §13): `calendar_created` und `tasks_created` beim ersten Mal, danach
   `reconcile_end` mit `comparison=complete`. Ist ein Terminbestand oder `state/event-tombstones.json` ungültig,
   meldet das Log `calendar_deletion_deferred` mit `comparison=invalid`; nur dieser Teil bleibt unverändert.
5. Den Kalender `upb-sync/upb-sync/` in den Radicale-Rechten dem eigenen Konto **nur lesend** freigeben
   und im Kalenderprogramm abonnieren. Schreibrechte wären möglich, aber eigene Einträge in diesem
   Kalender löscht der Dienst bei der nächsten Runde (D98). Die Aufgabenliste `upb-sync/upb-sync-tasks/`
   **lesend und schreibend** freigeben, damit Häkchen im eigenen Programm möglich sind; eigene neue Aufgaben in
   dieser Liste löscht der Dienst wie fremde Einträge.
6. Weitere Live-Prüfungen (L2–L4): ein von Hand angelegter Termin ist nach der nächsten Vollrunde
   (spätestens 60 min) weg; ein zweiter Start ohne Änderung zeigt nur Requests `rule=K1` und `rule=K3` (je einmal
   für Kalender und Aufgabenliste); ein falsches Passwort ergibt `dav_auth_failed` und keinen zweiten
   Anmeldeversuch innerhalb von 60 min. L-CC1 und L-CC2 (Plan calendar-confirmation §13): ein zurückgestellter
   Termin erscheint als abgesagt bzw. mit `CANCELED` und verschwindet nach dem nächsten Gesamtlauf; die Aufgabenliste
   zeigt Fälligkeit und Beginn, ein Häkchen bleibt bis zur nächsten Änderung, eine eigene Abgabe macht die Aufgabe
   erledigt.

**Status:** `docker compose logs calendar-sync` (Kompaktzeilen) und `logs/calendar-<UTC>.log` je
Dienststart; eine Netzrunde nach jedem Sync, sonst stündlich. Anmeldefehler pausieren den Dienst 60 min,
Netz- und Serverfehler (auch ein ungültiges Zertifikat, `net_error`) wiederholt er mit Abstand bis
60 min. Ungültige `DAV_*` stoppen über `validate-env` das ganze Projekt mit einer Zeile, die die Variable
nennt; mit `--no-deps` gestartet erscheint der Dienst als `Restarting`.

**Abschalten:** alle drei `DAV_*` leeren und `docker compose up -d`. Nur `DAV_SERVER` zu leeren lässt
die anderen gesetzt und stoppt das Projekt in `validate-env`. Der Kalender auf dem Server bleibt
bestehen.

### Abnahme mit einem Wegwerf-Radicale (Entwicklung)

`services/calendar-sync/acceptance/acceptance.py` prüft einen Commit in Docker, ohne Uni-Verkehr und
ohne echte Zugangsdaten. Es klont den Commit mit `git clone --no-hardlinks` nach `/tmp`, nutzt einen
eigenen Compose-Projektnamen, Wegwerf-Images und -Volumes und räumt alles wieder ab:

```sh
python3 -I services/calendar-sync/acceptance/acceptance.py env-gate --commit HEAD   # Plan §3a, Punkte 1–7
python3 -I services/calendar-sync/acceptance/acceptance.py radicale --commit HEAD   # Plan §16
```

`radicale` erzeugt zur Laufzeit eine Wegwerf-CA, ein Serverzertifikat für `dav.upb-sync.test` und einen
synthetischen Nutzer, baut Radicale (PyPI) mit nur `https` in ein Wegwerf-Image und hängt die CA nur an
den Trust-Store (`certifi`) eines Wegwerf-Images von `calendar-sync` an. Beide teilen ein internes
Compose-Netz ohne Außenverbindung; der Sync läuft mit `network_mode: none`. Der Produktionscode prüft
Zertifikate immer; ohne die CA scheitert die Verbindung (Prüfung E).

## Gerätesync (Syncthing)

Der optionale Dienst `syncthing` sendet `data/` als **Send Only** an die eigenen Geräte (spec §5.7, D390–D400). Er
ist eine eigene Syncthing-Instanz nur für UPB Sync, liest `data/` nur und gehört zu jedem `docker compose up -d`.
Ist `SYNCTHING_DEVICES` leer (Standard), schreiben `syncthing-init` und `syncthing` je eine Zeile
`OK disabled: SYNCTHING_DEVICES is empty` (D426): `syncthing-init` endet mit Exit 0, `syncthing` läuft im Leerlauf
weiter, auch nach jedem Neustart. Keine Schlüssel, keine Konfiguration, keine Marker in `data/`, kein Syncthing-Prozess.
Image, Volume `upb-sync_syncthing` und Netz legt Compose trotzdem an, und die Hostports (`127.0.0.1:8384`, `22000`)
bleiben belegt, solange der Container läuft; ein belegter Port 22000 lässt `up -d` also auch ohne Geräte scheitern.

- **Einschalten:** in der `.env` `SYNCTHING_DEVICES` setzen, dann `docker compose up -d`. `SYNCTHING_DEVICES` ist eine Liste von höchstens 20 Geräte-IDs, kommagetrennt ohne
  Leerzeichen, je Eintrag `ID` oder `name=ID`, z. B. `laptop=AAAAAAA-…,phone=BBBBBBB-…`. `validate-env` prüft Form und
  Prüfzeichen. Eine Änderung der `.env` wirkt erst mit `docker compose up -d` (neu erstellt), nicht mit
  `docker compose restart`. **Ausschalten:** `SYNCTHING_DEVICES` leeren, `docker compose up -d`; Volume und Kopplung
  bleiben für ein späteres Einschalten.
- **Server-ID:** steht bei jedem Start in `docker compose logs syncthing` (`[syncthing] server device ID: …`);
  ebenso `docker compose exec syncthing syncthing device-id`.
- **Auf jedem Gerät:** das Server-Gerät mit dieser ID hinzufügen und die Freigabe `UPB Sync` als **Receive Only**
  annehmen, am besten mit Dateiversionierung „Papierkorb“. Alternativ „Auto Accept“ für das Server-Gerät; dann
  vorher den Standardtyp neuer Ordner auf Receive Only stellen. Pfad auf dem Gerät nach „Lesbare Ablage“ (58 Zeichen
  unter Windows). Lokale Änderungen auf einem Gerät erreichen `data/` nie.
- **Geräte entfernen:** die ID aus `SYNCTHING_DEVICES` streichen, `docker compose up -d`. Der Server löscht jedes Gerät,
  das nicht in der Liste steht; dessen Dateien bleiben auf dem Gerät, es erhält nur nichts mehr.
- **Jeder Start beginnt pausiert (D395):** Der Dienst prüft `data/.stignore`, setzt ein neues GUI-Passwort, startet
  Syncthing pausiert und gleicht dann Ordner (`upb-sync`, Label `UPB Sync`, Pfad, Send Only, Berechtigungen
  ignorieren), Geräte, Freigaben, Nutzungsstatistik und Absturzberichte (beide aus) mit der `.env` ab. Erst danach
  gibt er die Geräte und zuletzt den Ordner frei und startet Syncthing neu als Hauptprozess. Änderungen daran in der
  GUI gehen beim nächsten Start verloren; Discovery, Relays, Bandbreite und Versionierung bleiben, wie sie in der GUI
  gesetzt sind. Jeder Neustart, auch „Restart“ in der GUI oder ein Absturz, läuft über Docker und damit wieder durch
  diesen Ablauf.
- **Neustarts (D426):** `restart: unless-stopped` wie bei den übrigen Diensten. Jedes Ende (Fehler im Start, Absturz,
  „Restart“ in der GUI) und jeder Neustart des Hosts oder des Docker-Daemons startet den Dienst neu, mit leerer Liste
  wieder im Leerlauf. `docker compose stop syncthing` beendet ihn sofort mit Exit 0.
- **GUI:** nur auf dem Server unter `127.0.0.1:8384`; vom Laptop per `ssh -L 8384:127.0.0.1:8384 <server>` und
  `http://127.0.0.1:8384`. Nutzer `upb-sync`, Passwort aus
  `docker compose exec syncthing cat /run/syncthing/gui-password`. Jeder Start des Containers setzt ein neues
  Passwort (D400); ein altes Browser-Login gilt dann nicht mehr. Es liegt nur im `tmpfs` des Containers, nie in der
  `.env`, in einem Volume oder in einer Ausgabe.
- **Ports und Netz (D398):** `22000/tcp` und `22000/udp` auf allen Adressen des Hosts, die GUI nur auf `127.0.0.1`;
  `21027/udp` (lokale Discovery) bleibt zu. Globale Discovery und Relays bleiben an, damit Geräte unterwegs den Server
  finden; in der GUI abschaltbar. Ist 22000 auf dem Host belegt (etwa durch eine eigene Syncthing-Instanz), startet
  `syncthing` nicht, auch bei leerer Liste (der Container belegt die Ports beim Start, bevor er endet); dann in
`compose.override.yaml` einen anderen Hostport setzen:

  ```yaml
  services:
    syncthing:
      ports: !override
        - {target: 8384, published: "8384", host_ip: 127.0.0.1, protocol: tcp}
        - {target: 22000, published: "22001", protocol: tcp}
        - {target: 22000, published: "22001", protocol: udp}
  ```

  Geräte im LAN finden den Server dann über die globale Discovery oder mit der festen Adresse
  `tcp://<server>:22001` (bzw. `:22000`).
- **Marker und `.stignore` (D393):** Beim ersten Einrichten legt `syncthing-init` in `data/` den Ordner `.stfolder` und
  die Datei `.stignore` an, nur wenn sie fehlen. Die erste wirksame Regel von `data/.stignore` muss `(?d).tmp-*`
  bleiben (Leerzeilen und `//`-Kommentare davor sind erlaubt, eigene Regeln danach auch); sonst startet der Dienst
  nicht (`[syncthing] ERROR .stignore: first rule must be (?d).tmp-*`, Exit 4) und gibt nichts frei. In der GUI ist sie
  nicht änderbar, weil `data/` nur lesend eingebunden ist. Nach einer Änderung im Hostverzeichnis den Dienst neu starten
  (`docker compose restart syncthing`); geprüft wird nur beim Start.
- **Marker fehlt:** Syncthing stoppt den Ordner mit „folder marker missing“ und sendet nichts, auch keine Löschungen.
  Erst prüfen, ob `data/` das richtige Volume bzw. der richtige Bind ist. Dann den Marker anlegen, als Dienstnutzer
  (`SYNC_UID:SYNC_GID`, Standard `1000:1000`, D421):
  `docker compose run --rm --no-deps --user 1000:1000 --entrypoint /bin/mkdir syncthing-init -p
  /srv/upb-sync/data/.stfolder`. Bei einem Hostverzeichnis geht auch `mkdir` auf dem Host.
- **Volume `upb-sync_syncthing`:** enthält Schlüssel, `config.xml` (mit API-Schlüssel und bcrypt-Hash des
  GUI-Passworts) und Datenbank. Löschen erzeugt eine neue Server-ID; alle Geräte müssen neu koppeln. Nach einer
  Änderung von `SYNC_UID` passt der Eigentümer des Volumes nicht mehr; der Dienst ändert keine Rechte rekursiv.
- **Logs (D397):** nur `docker compose logs syncthing-init syncthing`, keine Datei unter `logs/`.

**Eigene Syncthing-Instanz statt des Dienstes:** `data/` per Override als Hostverzeichnis einbinden
(`docs/examples/compose.override.yaml`), den Ordner in der eigenen Instanz als Send Only teilen und `.stfolder` sowie
`.stignore` mit der ersten Regel `(?d).tmp-*` selbst anlegen. `SYNCTHING_DEVICES` bleibt dann leer.

## Uni-VPN für ViMP (optional)

ViMP (`videos.uni-paderborn.de`) ist derzeit nur aus dem Uni-Netz erreichbar. Der optionale Dienst `vpn` leitet nur
ViMP durch das Uni-VPN (OpenVPN mit dem Netzwerkzertifikat aus dem Serviceportal); alles andere geht direkt, ohne
Tunnel auch ViMP. Einschalten in der `.env` (Erklärung in `template.env`), dann `docker compose up -d`:

```
COMPOSE_FILE=compose.yaml:services/vpn/compose.yaml
VPN_CERTIFICATE=<Ausgabe von base64 -w0 Network_Certificate.p12>
VPN_CERTIFICATE_PASSWORD="<Importpasswort>"
```

Mit `compose.override.yaml` lautet die erste Zeile `COMPOSE_FILE=compose.yaml:compose.override.yaml:services/vpn/compose.yaml`.
`docker compose ps vpn` zeigt `healthy`, solange der Tunnel steht. `docker compose kill -s HUP vpn` beendet Pause
oder Halt; nach Eingriffen an `vpn` immer `docker compose restart vpn` (startet den Sync mit), nie
`up -d --force-recreate vpn` allein. Ausschalten: `COMPOSE_FILE` entfernen, `docker compose up -d --remove-orphans`.
Einzelheiten und Live-Checks: spec §6.2 und Plan `docs/plans/vpn.md` §9.

## Aufbau des Repositorys

| Ort | Inhalt |
|---|---|
| `compose.yaml` | nur `name: upb-sync` und `include:` der Dienstdateien |
| `packages/core/` | Kernpaket `upb-sync-core` (`upb_sync_core`): Termine, Netz-Policy, Ausgabe, Secrets, Ablage, gemeinsame Medienteile |
| `services/sync/` | Sync (`upb-sync`): Image, Compose-Datei, Quellen, Fristen, Regeldatei `config/deadline-rules.yaml`, Einstiege `upb-sync-start` und `upb-sync-live-check` |
| `services/encode-videos/` | Kodierdienst (`upb-sync-encode-videos`): Image mit `ffmpeg`, Compose-Datei |
| `services/util/` | Util-Image (`upb-sync-util`) für netzlose One-shot-Jobs: `initialize-storage`, `validate-env` |
| `services/calendar-sync/` | Kalenderdienst (`upb-sync-calendar-sync`): Image, Compose-Datei, Abnahme-Skript `acceptance/acceptance.py` |
| `tests/` | übergreifende Tests, gemeinsame Testhilfen (`helpers`) und Fixtures |
| `docs/` | Intent, Spec, Pläne, Entscheidungen; `docs/examples/compose.override.yaml` |

Jeder Ordner unter `services/` hat `Dockerfile`, `Dockerfile.dockerignore` (Buildkontext ist der
Repository-Root; zugelassen sind nur Workspace-Root, Kern und der eigene Dienst), `compose.yaml` und
einen uv-Member mit `src/` und `tests/`.

Betrieb nur aus dem Root (`docker compose …` ohne `-f`). Eine Dienstdatei allein dient Entwicklung und
Ansicht (`config`, `build`, Fehlersuche an einem Dienst):

```sh
docker compose --env-file .env -f services/sync/compose.yaml config --quiet
```

**Achtung:** Ohne `--env-file .env` liest Compose die Root-`.env` dann nicht. Mit `-f` lädt Compose
auch das Root-`compose.override.yaml` nicht; bei Bind-Mounts liefe ein so gestarteter Dienst gegen die
leeren benannten Volumes. Wer das Override braucht, gibt es ausdrücklich mit an:
`docker compose --env-file .env -f services/sync/compose.yaml -f compose.override.yaml …`.

## Entwicklung

Nur für Entwicklung und Tests, keine Betriebsvoraussetzung. Ein uv-Workspace mit einem `uv.lock` im
Root; `uv sync` installiert alle Members:

```sh
uv sync
uv run pytest -q                 # alle Members; Tests erreichen nur 127.0.0.1
uv run pytest -q services/sync/tests   # ein Member allein
git config core.hooksPath .githooks
```

Gemeinsame Testhilfen liegen unter `tests/helpers/` und wirken als Plugin `helpers.plugin` in allen
Members (Netzsperre, Bereinigung der Operator-Variablen).

## Videos

Zweistufig (D58–D63): Der Sync lädt Videos nur unverändert nach `state/parts/`, prüft sie wie
jede Teildatei und speichert dann einen dauerhaften Kodierauftrag; er startet nie `ffmpeg`.
`data/` sieht nur kodierte Fassungen. Eine vorhandene alte Fassung bleibt, bis der Kodierdienst
die neue übernimmt; bis dahin gilt das Ziel als ausstehend, nicht als Fehler.
Videos werden als normales MP4 mit `faststart` gespeichert: H.264, CRF 27,
Preset nach `VIDEO_PRESET`, maximal 1280×720 ohne Hochskalieren und mit erhaltenem Seitenverhältnis.
Audio wird nur kopiert, wenn alle ausgegebenen Tonspuren nachweislich AAC sind;
sonst werden sie in AAC mit 128 kbit/s umgewandelt.
YouTube verwendet ausschließlich die gepinnte yt-dlp-Version ohne JS-Runtime,
Konto oder Cookies und sendet jeden Request durch die Request-Policy.

`encode-videos` kodiert höchstens ein Video zugleich, in eine Arbeitsdatei
`state/encoding-work/ffmpeg-<16 Hex>.mp4` (D159; nie in `data/`, also nie von Syncthing gesehen),
prüft die Ausgabe als MP4 und übernimmt sie unter der Ablagesperre nur, wenn Auftrag und
SHA-256 der Rohquelle noch gelten; sonst verwirft er die Ausgabe. Danach löscht er die
Rohdateien und die Arbeitsdatei. Eine Größengrenze gibt es nicht mehr (`VIDEO_MAX_MIB` ist entfallen und
wirkungslos); begrenzt ist nur der Platz: Vor jedem Start muss `state/` mindestens die Rohdateien des
Auftrags plus 256 MiB frei haben. Auf der Platte liegen dann Rohquelle, Arbeitsdatei, eine temporäre
Zieldatei `.tmp-<8 Hex>` neben dem Ziel in `data/` und gegebenenfalls die alte Datei. Ist zu wenig Platz frei
(auch gemessen, wenn `ffmpeg` scheitert, bevor die Arbeitsdatei weggeht), meldet das Dienstlog
`error=storage_write_error comparison=state_full` (Stufe `warning`, einmal je Abstandsstufe); der Auftrag wartet
mit Abstand 1, 2, 4 … 60 min, zählt nicht als Fehlschlag und wird nie verworfen. Dann Platz in `state/`
schaffen. Arbeitsdateien eines abgebrochenen Laufs (Absturz, `docker kill`, Stromausfall) entfernt der
Dienst bei seinem Start; andere Einträge in `state/encoding-work/` bleiben und werden als
`step=encoding_work_foreign` gezählt. Lange Vorlesungen können mehrere Minuten Kodierzeit brauchen.

Zwei Werte in der `.env` steuern die Kodierung, nur im Kodierdienst (D64): `VIDEO_PRESET`
(`veryslow`, Standard, kleinste Dateien, oder `medium`, deutlich schneller) und `VIDEO_THREADS`
(`auto`, Standard, alle Kerne, oder `1`, mehrfach langsamer, schont den Server). Andere Werte, auch
andere Schreibweisen, beenden den Dienst vor dem Log mit Exit 4 (`Restarting`). Eine Änderung wirkt
nach `docker compose up -d` für offene und neue Aufträge; vorhandene Videos werden nicht neu kodiert.
`service_start` nennt beide Werte. Mit `VIDEO_THREADS=1` und `veryslow` kann ein schwacher Server die
Frist (600 s plus Videodauer) überschreiten; erscheint `ffmpeg_timeout` im Dienstlog, `medium` wählen.

Fehler heilen automatisch (D63): Meldet `ffmpeg` selbst einen Fehler (Exit ≠ 0, Timeout,
ungültige Ausgabe, abgelehnter Aufruf), verwirft der Dienst Auftrag und
Rohdateien; die alte Fassung bleibt, und der nächste Sync lädt das Original neu und reiht es
wieder ein, höchstens ein Versuch je Sync. Unterbrechungen (fremdes Signal, Absturz, Neustart)
versucht er sofort erneut, I/O- und Übernahmefehler mit Abstand bis 60 min; nach drei
Fehlschlägen in Folge wird ebenso verworfen. Ein Stop (`SIGTERM`) beendet `ffmpeg`, der Auftrag
bleibt offen und zählt nicht. Verworfene Aufträge erscheinen einmal im nächsten PANDA-Lauf mit
dem Kurs als `job_discarded` (Exit 1); einen Entsperrbefehl gibt es nicht.

YouTube-Spuren kommen nach einem Kopf-Request `bytes=0-0` in Range-Stücken zu höchstens 10 MiB,
streng nacheinander, je Spur 1 + ⌈Größe / 10 MiB⌉ Requests. Ohne starken `ETag` binden die
signierte Spur-URI des Aufrufs, dasselbe Redirect-Ziel, exakte Bereiche mit der Gesamtgröße der
Extraktion, identity und gleiche Validator-Header die Stücke an eine Version (Annahme, O20).
Weil die signierte URI je Lauf wechselt, lädt ein Lauf YouTube-Videos neu, wenn sich `itag`, `clen` oder
`lmt` der Spur-URL geändert haben oder fehlen; bleiben alle drei gleich und ist die Datei intakt, entfällt
jeder Medienabruf (D152); das Log zeigt dann einmal `youtube_unchanged` (Stufe `info`, nur `ids`). Bei
gleichen Bytes (`source_content_sha256` über alle Spuren) entfällt die Kodierung.

**Rückweg nach D152:** Ein Build vor D152 lehnt einen `state.json` ab, dessen YouTube-Spuren
`content_key` tragen. Für einen Rückweg diese Schlüssel aus `files[].tracks[]` und
`encoding_jobs.*.tracks[]` entfernen oder den State zurücksetzen; der nächste Lauf lädt die Videos dann
einmal voll.

Bestätigte ViMP-Videos werden bei ausschließlich geändertem Zugriffs-Token nach gleicher
Quellversion und lokalem Hash ohne Medienbody oder erneute Kodierung übernommen. Ältere
Bestände können beim Übergang einmaliges Laden/Kodieren erfordern; Details in AP-E §2.4.
Für bestätigte ViMP- und YouTube-Encodes wird außerdem der Originalquellhash gespeichert: Bei
gleichen Quellbytes entfällt nach einem notwendigen vollständigen Neuabruf die Kodierung, der
Download bleibt.

**Migration und Rückweg:** Vollständige Quellcaches aus früher gescheiterten Kodierungen übernimmt
der erste Lauf ohne erneuten Medienbody und reiht sie ein; rohe Altvideos in `data/` bleiben, bis der
Dienst sie ersetzt. Die Umstellung eines Bestands auf das lesbare Layout beschreibt der Abschnitt
„Lesbare Ablage“. Kein automatischer Downgrade.

## Lesbare Ablage

Ein Mensch liest `data/` per Syncthing auf Windows, Android, Linux und Mac (D69). Namen tragen keine
Quell-IDs; die Zuordnung Quell-ID → Pfad steht im Manifest in `state/state.json` (spec §4):

```
data/<semester>/general/events.json  events.md  timetable.json
data/<semester>/<kursname>/instructions.md  events.json  events.md  grades.md
data/<semester>/<kursname>/announcements/<datum> <titel>.md  [<datum> <titel>/<anhänge>]
data/<semester>/<kursname>/NN <abschnitt>/[NN <unterabschnitt>/]NN <aktivität>/
    instructions.md  feedback.md  my-submission/[online-text.md]  review-<k>.md  review-<k>/<dateien>
    <dateien>  <aktivität>.mp4
data/<semester>/<kursname>/NN <abschnitt>/NN <aktivität>.<endung>        (Einzeldatei, D217)
data/unassigned/<kursname>/
```

Jedes Segment ist auf allen vier Plattformen gültig. Pfade sind relativ zu `data/` höchstens 200
(Dateien) bzw. 160 (Ordner) UTF-16-Einheiten lang, ein Ordnersegment höchstens 64; längere Namen kürzt der
Lauf auf Anfang + `~` + 8 Hex. Damit bleiben unter Windows **58 Zeichen für den Pfad des geteilten
Syncthing-Ordners auf dem Gerät** (z. B. `C:\Users\<name>\Syncthing\upb-sync`, 37 Zeichen). Wer statt
`data/` die ganze Wurzel teilt, rechnet `data/` zu diesem Präfix. Den Ordner auf dem Server in Syncthing
als **„Send Only“** einrichten, damit Umbenennungen oder Löschungen auf einem Gerät nicht in die Ablage
zurückwandern; der Dienst `syncthing` tut das selbst („Gerätesync (Syncthing)“). Syncthing sieht jede Umbenennung
als Löschen plus Anlegen; gleiche Blöcke verwendet es wieder, große Dateien werden in der Regel nicht erneut
übertragen.

**Eigene Nummerierung (D174, D210, D216):** Beginnen alle zählenden Elemente eines Ordners (mindestens zwei) mit
einer eigenen Nummer, entfällt das Präfix `NN `: aus `01 03 TLS` wird `03 TLS`. Als Nummer gilt am Anfang des
bereinigten Namens bis zu zwei ASCII-Buchstaben, eine bis drei Ziffern und danach Leerzeichen, `.`, `_`, `-`, `–` oder
das Ende (`03 TLS`, `L1 Intro`, `1. Einführung`, nicht `Lecture 1`, `KW 12`, `Lab1`). Auf Kursebene zählt ein
Abschnitt an erster Stelle ohne eigene Nummer (`General`) nicht mit; Labels zählen nie. Ändert sich das, benennt der
Lauf um wie bei einem neuen Titel, ohne Neudownload. Ohne `NN` sortieren Dateimanager nach Namen (`L10` vor `L2`
möglich); Abkürzungen wie `MP3 Player` gelten auch als Nummer.

**Einzeldateien (D217):** Eine Datei-Aktivität (`resource`) mit genau einer PANDA-Datei und ohne Inhalt für
`instructions.md` (kein Kurstext, kein Termin im Bestand, keine Bewertung) liegt als `NN <aktivität>.<endung>` direkt im
Abschnittsordner, z. B. `02 Lectures/01 Lecture 1 - Introduction.pdf`. Bekommt sie später einen Kurstext, einen Termin
oder eine zweite Datei, wird sie wieder ein Ordner, die Datei darin unter ihrem Quellnamen; beides ist ein Verschieben
ohne Neudownload über das Platzierungsjournal, offene Kodieraufträge folgen. Liegt im alten Ordner noch etwas anderes
als die Datei und `instructions.md` (eigene Datei, frühere Fassung, Rest `.tmp-*`), bleibt die Aktivität ein Ordner
(`step=flatten_deferred`). Eine frühere Fassung entfällt im nächsten Lauf ohne Auswahl wie jede verschwundene Datei;
danach erhält die neue Fassung ihren Namen ohne `~<8 Hex>` und die Aktivität wird eingeklappt (D291). Ordner-Aktivitäten (`folder`) bleiben immer Ordner. Ein Termin, den
erst dieser Lauf bringt, lässt die Datei einen Lauf lang flach; der nächste Lauf klappt sie aus.

**Temp-Dateien und `.stignore` (D159):** Jede Datei entsteht atomar: zuerst als `.tmp-<8 Hex>` im
Zielordner, dann umbenannt. Während des Schreibens ist diese Temp-Datei in `data/` sichtbar. Im
Syncthing-Ordner auf dem Server eine Datei `.stignore` mit der Zeile `(?d).tmp-*` anlegen: Syncthing überträgt
solche Dateien dann nie und darf sie löschen, wenn sie das Löschen eines Ordners blockieren. Der Dienst `syncthing`
legt sie beim ersten Einrichten selbst an und prüft sie bei jedem Start („Gerätesync (Syncthing)“). Die Ablage legt
keine `.stignore` an (consumer-unabhängig); eine `data/.stignore` liest, ändert und löscht kein Dienst des Syncs. Bevor ein Dienst eine `.tmp-<8 Hex>` in `data/` anlegt, trägt er ihren Pfad in ein Journal unter
`state/temp-journal/` ein und entfernt den Eintrag nach dem Umbenennen. Bleibt nach einem harten Abbruch eine solche
Datei liegen, löscht der nächste Sync zu Beginn unter der Ablagesperre die reguläre Datei an jedem eingetragenen Pfad
(`step=temp_cleanup` mit `count`); einen Ordner oder Symlink dort fasst er nicht an und folgt keinem Symlink. Die Inhalte
lädt der Sync bei Bedarf einfach neu. Eine eigene Datei mit genau so einem Namen hat keinen Eintrag und bleibt. Nur wenn
nach einem Abbruch zufällig eine Datei des Nutzers genau an einem eingetragenen, zufällig gewählten Temp-Pfad liegt, wird
sie mit gelöscht; dieses Restrisiko hat der Nutzer angenommen (D159 (7)). Ebenso löscht der Sync zu Beginn unter der
Ablagesperre jede reguläre `state/parts/<16 Hex>.part`, die weder ein Eintrag in `parts` noch ein offener
Kodierauftrag nennt, etwa nach einem harten Abbruch des Kodierdienstes zwischen seinem State-Commit und dem Löschen der
Rohdatei (`step=part_cleanup` mit `count`); ist `state.json` nicht lesbar, bleibt alles liegen.

**Platzierungsjournal `state/placement.json`:** Benennt ein Lauf Kurs-, Abschnitts- oder Aktivitätsordner um
(neuer Titel, neue Reihenfolge, anderer Abschnitt oder Semester) oder wechselt eine Einzeldatei die Form, schreibt er vor
der ersten Umbenennung die Inodes der betroffenen Ordner und Dateien in diese Datei und entfernt sie, sobald `state.json` die neuen Pfade enthält. Sie
bleibt nur nach einem harten Abbruch (z. B. `SIGKILL`, Stromausfall) liegen. Der nächste `upb-sync`-Lauf
stellt dann vor Zugangsdaten, Anmeldung und Quellauswahl jeden Ordner über seinen Inode wieder her, trägt die
Pfade nach (`step=placement_recovered`) und entfernt die Datei, auch wenn nur `--source paul` oder `uni-web` läuft
oder die Anmeldung scheitert. Solange sie besteht, übernimmt `encode-videos` keinen Auftrag und wartet mit
`step=placement_pending`. Scheitert die Wiederherstellung (`error=storage_write_error step=placement_recovery`,
Exit 4), bleibt die Datei liegen und der Kodierdienst wartet weiter: Dann von Hand eingreifen, z. B. Rechte oder
Platz in `state/` prüfen und den Lauf wiederholen; nur wenn `state.json` und `data/` nachweislich übereinstimmen,
die Datei bei gestopptem Dienst löschen.

**Umstellung eines vorhandenen Bestands (D85):** Der erste `upb-sync`-Lauf stellt einen
Bestand mit `state.json` Version 1 (Layout mit ID-Suffixen) vor jeder Anmeldung und jedem Request in einem
Schritt um: nur Umbenennen, kein Neudownload, offene Kodieraufträge bleiben. Vorher sichern:

1. Kodierdienst stoppen und `state/` **zusammen mit** `data/` sichern; die Sicherung ist der einzige
   Rückweg, es gibt keinen automatischen Downgrade.
2. `docker compose up -d`: Der Sync stellt um (Log `step=migration_plan` mit `metric=migration_operations`,
   dann `step=migration_end`) und läuft danach normal weiter. Eine Vorschau ohne Umstellung gibt es nicht
   mehr (D158). Der Kodierdienst wartet bis
   dahin mit `step=migration_pending` und stellt seinen Dienststand selbst um (`service_state_migrated`).

Die Umstellung ist nach jedem Abbruch fortsetzbar (Journal `state/migration.json`). Passt etwas nicht zum
Plan (z. B. ein fremder Eintrag am Ziel), endet jeder Lauf vor jeder Änderung bzw. an derselben Operation
mit Exit 4 `migration_failed` und `count=<Operation>`; das Journal bleibt. Dann den gemeldeten Eintrag
klären (fremde Datei verschieben) und erneut starten; der Lauf setzt fort. Wer stattdessen zurück will,
spielt `state/` und `data/` **gemeinsam** aus derselben Sicherung zurück. Nie nur `state/` auf ein schon
teilweise umbenanntes `data/` zurückspielen: Der alte State fände seine Ordner nicht mehr, und der nächste
Lauf legte Ordner und Dateien doppelt an. Einen alten Abgabe-Wurzelordner liest die Umstellung nicht (D154).

### Abdeckung: was gespiegelt wird und was nicht

Stand des Pakets moodle-coverage (D230–D245, D250–D255, Plan [moodle-coverage](docs/plans/moodle-coverage.md));
alle Ausformungen hat der Nutzer am 2026-11-07 entschieden.

- **Gelesen:** Datei (`resource`) und Link (`url`) immer mit `redirect=1`, also bei jeder Anzeige direkt die Datei bzw.
  nur das Ziel (D241); Ordner, Textseite, ViMP, Aufgabe (mit A1), Buch über die Druckansicht (nur die Kapitel, D243),
  Test-Reviews, das Nachrichtenforum und Labels. Kursseiten jedes Formats; fehlen sichtbare Aktivitäten auf der
  Kursseite (Layout „ein Abschnitt pro Seite“), lädt der Lauf je betroffenem Abschnitt einmal dessen Abschnittsseite
  (D240). Leitet die Kursseite auf eine Aktivität des Kurses um (Format „Einzelaktivität“), gibt es keine
  Kursseitentexte.
- **Eingeschränkte Aktivitäten** („ausgegraut“, D235) erhalten keinen Ordner und keinen Request, nur eine Zeile
  `- <Name> (gesperrt): <Verfügbarkeitstext>` unter ihrem Abschnitt in der Kurs-`instructions.md`. Wird sie
  freigeschaltet, entsteht ihr Ordner an ihrer festen Position. Wird eine bisher sichtbare Aktivität eingeschränkt,
  entfällt ihr Ordner wie der einer verschwundenen Aktivität (Abschnitt „Löschen“, D309).
- **Ohne eigene Seite** (z. B. Ordner „auf Kursseite anzeigen“, D236): kein Request; Text und Dateien kommen von der
  Kursseite, der Dateibaum steht nicht in der Beschreibung.
- **Nicht gespiegelt** (D230, D233, D244): Foren außer dem Nachrichtenforum, Wiki, H5P, Glossar, Datenbank, Lektion,
  SCORM, externe Tools, BigBlueButton, Abstimmung, Feedback, Workshop und unbekannte Module. Keine Requests; ihre
  `instructions.md` trägt den Abschnitt „Hinweis“ mit „<Art>: nicht gespiegelt (nur in PANDA).“, das Log eine Zeile
  `step=activity_unsupported`. Nie abgerufen werden u. a. `mod/wiki/*`, `mod/lesson/*`, `mod/scorm/*`, `mod/lti/*`
  und `h5p/embed.php`.
- **Eingebettet:** ViMP-Iframes aus Kurs- und Abschnittsseite, Textseiten, Büchern und Ankündigungen werden geladen
  (Quell-ID `vimp/k<16 Hex>` aus dem Schlüssel, der Schlüssel selbst nie gespeichert, D237); ein Link auf eine
  ViMP-Seite bleibt „<Beschriftung> (ViMP-Video, nur online)“. YouTube auch als `youtube-nocookie.com/embed/<id>` und
  `youtube.com/shorts/<id>`, immer über `watch?v=<id>` (D231); Vimeo und andere Dienste bleiben Links. Audio wird als
  Datei mit eigenem Namen geladen, nicht kodiert (D239). H5P im Text erscheint als „[H5P-Inhalt – nur in PANDA]“
  (D242). Dateien aus `mod_<x>/intro` und `mod_book/chapter` werden geladen; Dateilinks anderer Komponenten
  bleiben Links und werden je Kurs gezählt (`metric=file_links_not_loaded`, D238).
- **Uni-Links (D232, Option A):** Ein Link auf `www.uni-paderborn.de`, `uni-paderborn.de`, `www.upb.de` oder `upb.de`
  bleibt als Beschriftung mit bloßem Host stehen, z. B. „Vorlesungsverzeichnis (www.uni-paderborn.de)“, ohne Pfad,
  Query und Fragment; das gilt auch für Titel und Namen in Pfaden. Jeder andere Uni-Host außer PANDA bleibt
  „[Link entfernt]“.
- **Robustheit (D234):** Ein Element, das der Lauf nicht erkennt (Aktivitätsseite, Buch, Abschnittsseite, Text der
  Kursseite, Datumszeilen, eingebettetes Medium, Ankündigungsforum), überspringt nur sich selbst: Log `warning`
  `step=element_skipped` mit `comparison=<Klasse>` und `error=<Ursache>`, der Kurs wird mit allem anderen geschrieben,
  sein Bereich ist unvollständig (Exit 1). Der bisherige Stand des Elements bleibt: eine Aktivität behält ihre
  Beschreibung und Form, die Kurs-`instructions.md` bleibt, wenn ein Teil der Kurs- oder Abschnittsseite fehlt, die
  Ankündigungen bleiben, wenn das Forum unbekannt ist. Den ganzen Kurs lassen weiter scheitern: ungültiges
  `get_state`, eine nicht erkannte Kursseite, ein `#module-<id>`, das `get_state` nicht kennt, Secrets (auch ein nicht
  merkbarer ViMP-Schlüssel) und nicht bildbare Pfade.

### Test-Reviews und eigene Abgaben

**Test-Reviews (D140–D143, D155, D156):** Für jeden Test fragt der Lauf die IDs der eigenen Versuche aus
`core_course_check_updates` ab, das er ohnehin aufruft, und lädt ein Review über
`mod/quiz/review.php?attempt=<id>&cmid=<cmid>&showall=1` (Regel P12) nur, wenn es sich geändert haben kann (D155):

- ein neuer Versuch oder ein Versuch, für den noch kein Review geladen ist (etwa offen oder nicht freigegeben);
- eine andere Review-Phase: direkt nach dem Abschluss (die ersten 2 min), später solange der Test offen ist, nach
  dem Schließtermin. Den Schließtermin liest der Lauf aus den Aktivitätsdaten der Kursseite, sonst aus dem
  gespeicherten Terminbestand; ohne Termin gibt es die Phase „nach dem Schließen“ nicht. Die Uhr
  ist die von PANDA (`Date` der Antworten); ohne sie gilt die lokale Uhr mit 5 min Marge. Die Phase sinkt nie,
  außer ein später liegender Schließtermin ist bekannt (z. B. eine Verlängerung);
- eine geänderte Bewertungszeile des Tests (Bewertung, Bereich oder Feedback; Rang, Gewichtung, Prozent und
  Buchstabe zählen nicht);
- eine fehlende oder geänderte `review-<k>.md` oder Datei in `review-<k>/`. Wer ein Review neu laden
  will, löscht `review-<k>.md`.

Sonst schreibt das Log je Versuch `step=quiz_review` mit `comparison=review_unchanged` (Stufe `info`), und die
Dateien bleiben bytegleich; die Metriken `reviews_written` und `reviews_unchanged` zählen je Kurs. Jeder P12-Abruf
erzeugt in PANDA einen Logeintrag „Versuch überprüft“ (`attempt_reviewed`), den Lehrende sehen können; ohne
Änderung gibt es keinen. Der erste Lauf nach dem Update lädt jedes vorhandene Review einmal (die neuen
Vergleichswerte fehlen noch). Ein Test, der umbenannt wird, behält in `review-<k>.md` die Überschrift des letzten
Ladens, bis sich eins der Merkmale oben ändert. Die Testseite, Versuchsseiten und jede Umleitung ruft der Lauf nie
ab. Ein offener Versuch oder ein nicht freigegebenes Review ist kein Fehler: Das Log meldet es als `info` mit
`comparison=attempt_open`, `review_not_allowed` bzw. `redirect`, und ein vorhandenes Review bleibt. Eine unbekannte
Seite meldet `review_unknown` (Kurs unvollständig, Exit 1). `k` richtet sich nach der Reihenfolge der Versuche und
bleibt danach fest.

**Dateien eines Reviews (D156):** Bilder und Dateien, die das Review aus PANDA einbindet (`pluginfile.php` der
Komponente `question` derselben Nutzung und der gezeigten Fragen sowie das Gesamtfeedback `mod_quiz/feedback`),
lädt der Lauf nach `review-<k>/` neben `review-<k>.md` (Regel P7 mit Herkunft P12) und verlinkt sie relativ. Alles
andere bleibt ein Link: YouTube, ViMP, Dateien anderer Kurse oder Aktivitäten und Dateien von Fragetypen
(`qtype_*`). Scheitert ein Download, bleibt der Link kanonisch, der Kurs ist unvollständig und der
nächste Lauf lädt das Review erneut. Lädt der Lauf ein Review neu, entfernt er Dateien in `review-<k>/`, die es nicht
mehr nennt, aber nur solche, die er selbst angelegt hat, und nur, wenn alle genannten Dateien vorliegen. Eigene
Dateien, Unterordner und Symlinks dort bleiben; ein leerer `review-<k>/` entfällt.

**Eigene Abgabe (D144, D154):** `my-submission/` enthält nur die eigenen Dateien der Abgabe und den Online-Text als
`online-text.md`, nie Aufgabenanhänge oder Abgabekommentare. Es gilt dieselbe Regel wie für jede Datei in `data/`:
Das Projekt spiegelt, es sichert nicht. Zeigt die vollständig gelesene Aufgabenseite keinen Online-Text mehr,
entfällt `online-text.md`; nach der Bewertung liest der Lauf die Seite nicht mehr (D39), dann bleibt alles, wie es
ist. Ein Anhang, den eine ältere Version dort ablegte, verschwindet beim nächsten Lauf, der die Aufgabenseite liest
(`step=my_submission_cleanup`, D151). Einen Ordner `submissions/` mit Kopien gibt es nicht mehr; einen vorhandenen
liest und ändert der Sync nicht (Aufräumen siehe unten).

**Rückweg:** `state.json` erhält in `manifest.reviews` die Felder `phase`, `finished`, `close`, `grade` und `sha256`
und verliert die Abschnitte `submissions` und `submission_courses`; ältere Versionen lesen diese Datei nicht mehr.
Zurück geht es nur mit einer Sicherung von `state/` und `data/`.

#### Aufräumen nach dem Update (Operator)

Nur der Nutzer führt das aus; der Sync fasst `submissions/` nie an (D154):

1. `git pull` und `docker compose up -d`. Die neuen Container binden kein `submissions` mehr ein.
2. Eigenes `compose.override.yaml`: den Eintrag mit Ziel `/srv/upb-sync/submissions` entfernen (die Vorlage
   `docs/examples/compose.override.yaml` hat ihn nicht mehr). Vergessen ist wirkungslos, aber unnötig.
3. Ansehen, was es gibt:

   ```sh
   docker volume ls --filter name=submissions
   ```

4. Aufräumen, ohne Prüfung und Kopie; die Inhalte sind höchstens Kopien aus `my-submission/`:

   ```sh
   docker volume rm upb-sync_submissions
   ```

   Das alte Abgabe-Volume des Projekts vor UPB Sync (D130), falls noch vorhanden, entfernt Schritt 6 in
   „Umstieg auf UPB Sync“.

   Meldet Docker „volume is in use“, zeigt `docker ps -a --filter volume=upb-sync_submissions` den alten
   Container; er gehört zum Stand vor dem Update und kann mit `docker rm <id>` weg.
5. Bind-Mounts: Den Hostordner (in der alten Vorlage `./.local/export/abgaben`) löscht der Nutzer selbst, wenn er
   ihn nicht mehr braucht. Über ein Volume unter dem alten Abgabenamen entscheidet er wie bisher selbst (siehe
   „Umstieg auf UPB Sync“).

#### Live-Prüfungen L1′, L2′ und L3 (Operator)

Agenten führen diese Prüfungen nicht aus; sie brauchen echte Zugangsdaten. Kurs-IDs sind Beispiele.

1. **Vorher in PANDA notieren**, im Browser: Zu jedem Test des Kurses die Versuche mit Status, bei einem offenen
   Versuch auch die verbleibende Zeit.
2. **L1′, Kurs mit beendetem Test** (z. B. RWCE 72243), zwei Läufe hintereinander ohne Änderung am Test:

   ```sh
   docker compose run --rm --entrypoint upb-sync-live-check sync --source panda --course 72243
   docker compose run --rm --no-deps --entrypoint sh sync -c \
     'grep -hE "\"rule\": \"P12\"|quiz_review|reviews_written|reviews_unchanged|policy_forbidden|redirect_destination_rejected" \
      /srv/upb-sync/logs/<UTC-Zeitstempel>.log'
   ```

   Erwartet:
   - Erster Lauf nach dem Update: je beendetem Versuch genau eine Zeile mit `"rule": "P12"` und `review-<k>.md` im
     Aktivitätsordner.
   - Zweiter Lauf: keine Zeile mit `"rule": "P12"`, je Versuch `"comparison": "review_unchanged"`; der Bericht
     zählt bei `requests` kein `P12`.
   - Keine Zeile enthält `policy_forbidden` oder `redirect_destination_rejected`.
3. **L2′, Kurs mit abgegebener, noch nicht bewerteter Aufgabe:** derselbe Lauf für diesen Kurs. Erwartet:
   `my-submission/` wie bisher (nur eigene Dateien, `online-text.md` bei Online-Abgabe), kein `submissions/`, keine
   Zeile `submission_copies`.
4. **L3, Test mit Bild in einer Frage:** Erwartet: Die Datei liegt in `review-<k>/`, der Link in `review-<k>.md`
   öffnet sie auf dem Gerät; im Log je Datei eine Zeile mit `"rule": "P7"`.
5. **Danach in PANDA:** Status und verbleibende Zeit jedes Versuchs sind wie notiert. Ein offener Versuch ist
   weiter offen, kein Versuch ist neu dazugekommen oder abgegeben.
6. Danach „Aufräumen nach dem Update“.

Ergebnisse privat und unversioniert halten. Eine Abweichung, etwa ein anderer Seitenaufbau, ist als `review_unknown`
oder `submission_unknown` im Log sichtbar und geht als Befund an den Root.

## PAUL, Uni-Web und Fristen

`--source paul` liest die Prüfungsliste für das aktuelle und angebotene spätere Semester
und exportiert den Stundenplan vom aktuellen Monat bis Semesterende. PAUL-Termine sind
verbindlich. Prüfungen tragen bis zur belegten stabilen Prüfungs-ID den Vorbehalt
`id-provisional`; Kurszuordnung erfolgt ausschließlich über eine eindeutige LV-Nummer im
`shortname` eines Kurses im Manifest (`state/state.json`, gleiches Semester). Stundenplansitzungen enthalten den Ort aus dem ICS. Nicht unterstützte zusätzliche
Zeitzonenübergänge werden als `ics_timezone` abgewiesen; der betroffene Monatsbestand bleibt.
Ungültige Quell-IDs machen nur die betroffene Prüfungsliste beziehungsweise den Monat
unvollständig; gültige andere Semester und Monate werden weiter verarbeitet.

`--source uni-web` liest Semester-/Vorlesungszeiten und prüft die zwei Fristenpanels auf
Textänderungen. Beide Adapter berechnen die gepflegten Regeln vollständig neu, einschließlich
T−2 aus vorhandenen beziehungsweise frisch gelesenen Prüfungen. Regeltermine sind
`binding: false`. Die Startdatei liegt unter
[services/sync/config/deadline-rules.yaml](services/sync/config/deadline-rules.yaml) und muss im laufenden `config/`
vorhanden sein. Fehlende oder ungültige Regeln machen den Bereich unvollständig; der
vorhandene Regelbestand bleibt erhalten.

Die Regeldatei hat `version` (2), `checked` (Datum des tatsächlichen fachlichen Abgleichs) und
`rules`. Jede Regel enthält `id`, `topic`, `scope`, `type`, `title` und `begin`,
optional `end`, `times`, `caveat`, `note` und `faculties`. Datumsformen:

- `day_month: {WS: "15.08.", SS: "15.02."}`, optional `workday: next`
  (Montag bis Freitag ohne NRW-Feiertage).
- `reference: semester.begin|semester.end|lecture-period.begin|<rule>.begin|<rule>.end`,
  optional `days`; ein Regelbezug kann `@next-semester` tragen.
- `date: {WS2026-27: "2026-08-17"}` für ausdrücklich gepflegte Semesterwerte.
- `nth_weekday: {month: 1, weekday: 2, n: 2}`; Wochentage zählen ab Montag = 0.
  `n: -1` bedeutet letzter Wochentag im Monat. Die KW-Sommerfrist ist der letzte Mittwoch
  im Juni, beispielsweise 2028 der 28.06.; sie ist weiterhin unverbindlich.
- `weekday_next_week: {reference: <rule>.begin, weekday: 4}`.
- Eine Datumsform kann unter `WS` und `SS` getrennt angegeben werden, wie beim KW-Fristende.
- `reference: exam-date`, `days: -2` erzeugt je Prüfung mit bekanntem Datum eine
  Abmeldefrist mit `caveat: cutoff-date-unclear`. Für unbekannte Prüfungsdaten entfällt sie.
  Eine Regeldatei der Version 1 ergibt `rules_invalid`.

**Fakultät (D342):** `SYNC_FACULTIES` in der `.env` wählt, welche Regeln in den allgemeinen Teil kommen: `non-kw`
(Standard; alle Regeln außer `scope: faculty-kw`), `kw` (nur `faculty-kw`) oder `non-kw,kw` (beide). Das
optionale Regelfeld `faculties: [non-kw, kw]` ordnet eine Regel ausdrücklich zu; so gelten die LV-Phasen 1 und 2
für beide (D351). Berechnet
werden immer alle Regeln; abgewählte Regeltermine verschwinden im nächsten Gesamtlauf aus Ablage und Kalender. Ein
ungültiger Wert stoppt `validate-env` mit `[validate-env] ERROR SYNC_FACULTIES: …`, ohne den Wert zu nennen.

Ein `times`-Eintrag muss `begin`, `end` und `evidence` enthalten; konkretes Semester gewinnt
vor `WS`/`SS`. Ohne passenden Beleg entsteht ein Datum ohne Uhrzeit. Insbesondere enthalten
Prüfungsphasen für SS 2027 keine ergänzte Uhrzeit. Doppelte IDs, unbekannte Schlüssel und
zyklische Bezüge werden abgewiesen. Fehlt ein Pflichtbezug, bleibt das gesamte Semester
im Regelbereich unverändert.

`rules_check` warnt nach einer beobachteten Textänderung weiter, bis `geprueft` mindestens
den Änderungstag erreicht. Beim ersten Hash gilt der Abrufstag als erstmalige Beobachtung.
Das Datum erst nach tatsächlicher Prüfung fortschreiben. W1-Grenzen liegen in
`state.json` unter `fetches.uni-web.semester_boundaries`, Vorlesungsdaten unter `lecture_periods`;
fehlen Grenzen, nutzt PAUL den gemeinsamen Oktober-/April-Ersatz und warnt. Abdeckung und
Abrufzeiten stehen für PAUL getrennt je Semesterliste und Monat. Die maßgeblichen
Terminbestände unter `state/events/` stellen geänderte oder gelöschte Nutzdateien wieder her;
ungültige Bestandsdateien werden gesperrt.

Unbelegte leere PAUL-Prüfungslisten bleiben unvollständig. A2 ist als rekonstruiertes Fixture
markiert; Mehrfachexport ohne erneutes C4 und weitere offene PAUL-Fakten stehen in
[AP D §6](docs/plans/AP-D.md#6-offene-faktenfragen). Es gab für die Umsetzung keine neuen
Anfragen an reale Uni-Systeme.
