# Betrieb

Handbuch für den Operator: Einrichtung, Bedienung, Logs, Fehlerbehebung und Umstiege. Verbindlich sind
[Spec](spec.md) und [Request-Policy](request-policy.md); hier steht, wie man das Verhalten bedient. Alle Befehle laufen
im Repository-Root (`docker compose …` ohne `-f`).

## Dienste und Speicher

| Dienst | Aufgabe | Lebensdauer |
|---|---|---|
| `validate-env` | prüft jede Variable der `.env` vor jedem Start, ohne Netz und ohne Werte auszugeben | One-shot |
| `initialize-storage` | setzt Modus und Eigentümer frischer, leerer Wurzeln (Volumes oder Hostordner, nie rekursiv), einziger root-Job | One-shot |
| `sync` | Zeitplaner `upb-sync-scheduler`, startet je Termin einen Lauf `upb-sync` | dauerhaft |
| `encode-videos` | kodiert Videos aus der Warteschlange, einziges Image mit `ffmpeg`, ohne Netz | dauerhaft |
| `calendar-sync` | spiegelt Termine in einen CalDAV-Kalender; ohne `DAV_*` untätig | dauerhaft |
| `syncthing-init`, `syncthing` | Gerätesync; ohne `SYNCTHING_DEVICES` im Leerlauf | One-shot, dauerhaft |
| `vpn` | Uni-VPN nur für ViMP, nur mit `services/vpn/compose.yaml` in `COMPOSE_FILE` | dauerhaft |

Alle Dienste laufen mit schreibgeschütztem Root-Dateisystem, die Python-Dienste und `syncthing` nicht-root als
`SYNC_UID:SYNC_GID` (Standard `1000:1000`) ohne Capabilities. Ausnahmen: `initialize-storage` und `syncthing-init`
laufen als root mit wenigen Capabilities und ohne Netz, `vpn` mit `NET_ADMIN` und `/dev/net/tun`. Dauerhafte Dienste
haben `restart: unless-stopped`. `docker compose up` im Vordergrund endet
deshalb nicht von selbst. Fällt ein Start dauerhaft aus (etwa ungültige `VIDEO_PRESET`), zeigt `docker compose ps`
den Dienst als `Restarting`.

| Containerpfad | Inhalt | Volume |
|---|---|---|
| `/srv/upb-sync/data/` | die Ablage (siehe [Ablage](#ablage)) | `upb-sync_data` |
| `/srv/upb-sync/logs/` | ein JSONL-Log je Lauf, `encoding-<UTC>.log` und `calendar-<UTC>.log` je Dienststart, `<dienst>/console-<datum>.log` | `upb-sync_logs` |
| `/srv/upb-sync/state/` | Manifest `state.json`, Terminbestände `events/`, Tombstones, Kodierwarteschlange samt Rohquellen `parts/` und `encoding-work/`, Journale (`temp-journal/`, `placement.json`, `migration.json`), Zeitplanerstand `sync-scheduler.json`, Sperrdateien | `upb-sync_state` |
| `/srv/upb-sync/config/deadline-rules.yaml` | Fristen-Regeln aus `services/sync/config/` | readonly Compose-Config |

Volumes überstehen Neustart, Rebuild und `docker compose down`; `down -v` löscht sie. Die Ablagesperre
`state/.storage.lock` wirkt nur, wenn `state/` für Sync und Kodierdienst auf demselben lokalen Dateisystem liegt
(Volume oder Bind-Mount desselben Hosts, nicht NFS/SMB).

**Hostordner statt Volumes (D580–D583):** `docs/examples/compose.override.yaml` bindet `./.local/export/data`,
`./.local/export/logs` und `./.local/export/state` in Sync, Kodierdienst, Kalenderdienst und `initialize-storage` ein, `logs/` in
`validate-env` und `data/` lesend in Syncthing. Einschalten auf einem von zwei Wegen:

- als Kopie: `cp docs/examples/compose.override.yaml compose.override.yaml` (Git ignoriert sie, Compose lädt sie
  automatisch); nach einer Änderung der Vorlage neu kopieren;
- direkt in der `.env`: `COMPOSE_FILE=compose.yaml:docs/examples/compose.override.yaml` (mit VPN siehe
  [Uni-VPN für ViMP](#uni-vpn-für-vimp)). Ein `compose.override.yaml` im Root lädt Compose dann nicht mehr; eigene
  Ergänzungen (etwa Ports) als letzten Eintrag in die Zeile setzen.

Das erste `docker compose up -d` legt fehlende Ordner an: Docker als root mit Modus 0755, dann gibt
`initialize-storage` sie `SYNC_UID:SYNC_GID` mit Modus 0750. Bedingungen.
Auf einem frischen Klon ohne `.local/` legt Docker beim ersten Start auch `.local/` und `.local/export/` als root an
(0755); die drei Ablageordner gehören danach dem Nutzer. Vermeiden lässt sich das mit `mkdir -p .local/export` vor dem
ersten Start oder einmal `sudo chown $USER: .local .local/export` danach (nicht rekursiv). Bedingungen:

- `SYNC_UID`/`SYNC_GID` am besten gleich den IDs des Hostnutzers (`id -u`, `id -g`); sonst laufen die Dienste, aber der
  Hostnutzer kann die Ordner nur als Mitglied der Gruppe `SYNC_GID` lesen (0750), nie darin schreiben oder löschen.
  Das gilt für rootful Docker; unter rootless Docker oder userns-remap gehören die Ordner einer Sub-UID, Zugriff dann
  nur über `sudo`.
- Ein Symlink als `./.local/export/data`, `logs` oder `state` ist nicht abgesichert: Docker löst ihn auf, und der Job prüft nur
  das Ziel (es wird wie eine Wurzel eingerichtet oder geprüft). Keine Symlinks verwenden.
- Vorhandene Ordner müssen genau `SYNC_UID:SYNC_GID` gehören und Modus 0750 haben (geprüft werden nur die drei
  Wurzeln, bei jedem `up`). Sonst stoppt `initialize-storage` das Projekt mit Exit 4 und `directory_not_writable` (siehe
  [Fehlerbehebung](#fehlerbehebung)); Modus oder Gruppe also später nicht ändern.
- Ein Tippfehler im Pfad oder ein Start aus einem anderen Checkout legt still neue, leere Ordner an, statt
  abzubrechen. Nach dem ersten Start prüfen: `ls -ld .local/export/*` zeigt drei Ordner `drwxr-x---` mit
  `SYNC_UID:SYNC_GID`.
- Ein Wechsel von den Volumes beginnt leer, ohne Import; der nächste Sync lädt alles neu, die Volumes bleiben
  unberührt. Ist der Gerätesync schon eingerichtet (`SYNCTHING_DEVICES` gesetzt, Volume `upb-sync_syncthing` mit
  Konfiguration), legt `syncthing-init` keine Marker an, und `syncthing` endet mit Exit 4
  (`.stignore: first rule must be (?d).tmp-*`), bis `data/.stignore` da ist. Die Marker erst anlegen, wenn Sync und
  Kodierdienst `data/` wieder gefüllt haben (sonst meldet Syncthing den Geräten die fehlenden Dateien als gelöscht),
  als `SYNC_UID` im Root: `cp services/syncthing/config/stignore .local/export/data/.stignore` (erste Regel `(?d).tmp-*`) und
  `mkdir -m 0750 .local/export/data/.stfolder`, dann `docker compose restart syncthing`.

Ein eigenes Override braucht dieselben Blöcke für `encode-videos`, `calendar-sync` und `initialize-storage`; fehlen
die ersten beiden, arbeiten diese Dienste auf leeren Volumes (`encoding_service_missing` im Sync, `service_waiting` mit
`comparison=state_unavailable` im Kalenderdienst), ohne `initialize-storage` bleiben neu angelegte Ordner root-eigen
(`directory_not_writable` in den Diensten). Prüfen:
`docker compose config --format json | grep -c '"type": "bind"'` ist mit Override größer als 0.

## Konfiguration (`.env`)

`template.env` erklärt jede Variable. Einkommentierte Zeilen sind Pflicht (`IMT_USER`, `IMT_PASS`), auskommentierte
zeigen den Standard und werden nur zum Ändern einkommentiert (D173). Echte Werte nur selbst im Editor pflegen; `.env`
und Sicherungen sind ignoriert und vom Image-Build ausgeschlossen.

- **Syntax der Zugangsdaten** (`IMT_USER`, `IMT_PASS`, `DAV_PASSWORD`, `VPN_CERTIFICATE_PASSWORD`): einzeilig in
  Doublequotes, `\\` für Backslash, `\"` für Doppelquote, `$$` für Dollar; `#`, `'`, Leerzeichen und `=` bleiben
  literal. **Jedes `$` als `$$` schreiben:** Ein einzelnes `$` ersetzt Compose still, kein Prüfschritt merkt das.
- **Weitergabe (D112, D114):** Compose gibt jedem Dienst nur seine Einträge einzeln über `environment:`; kein
  `env_file`, kein Mount der `.env`. Die Werte sind für Docker-Berechtigte in `docker inspect` sichtbar (akzeptiert).
  Ausgaben von `docker compose config` und `config --environment` nie teilen. Außerhalb von Compose liest `upb-sync`
  die Zugangsdaten auch aus `SYNC_CREDENTIALS_FILE` (UTF-8-Zeilen `user=…`/`password=…`).
- **Prüfung:** Vor jedem Start prüft `validate-env` jede Variable. Ein Fehler stoppt das ganze Projekt mit Exit 4 und
  der Zeile `[validate-env] ERROR <VARIABLE>: <Regel>` in `docker compose logs validate-env`, ohne Wert. Fehlt `.env`,
  gelten alle Werte als leer. Variablen, die Compose keinem Dienst gibt (alte oder unbekannte Namen), erreichen keinen
  Container und werden weder geprüft noch gemeldet. Die Dienste prüfen ihre Werte beim Start noch einmal.
- **Änderungen** wirken nach `docker compose up -d` (Container neu erstellt), nicht nach `docker compose restart`.
- **`SYNC_UID`/`SYNC_GID`:** nur Zahlen. Ein unbrauchbarer Wert lässt schon Docker den Start abbrechen, bevor
  `validate-env` eine Zeile schreibt; Docker gibt den Wert dabei in der Ausgabe von `up` und in `docker inspect` wieder
  (D175 (4)). Diese Ausgabe nicht weitergeben.

### Semesterfenster und Zusatzkurse

Der Sync ruft nur PANDA-Kurse des aktuellen Semesters ab (`SYNC_SEMESTERS=1`, D170); mit `SYNC_SEMESTERS=N` das
aktuelle und die N−1 davor, spätere Semester immer. Immer abgerufen werden Kurse mit `inprogress`, Kurse ohne sichere
Zuordnung (`unassigned/`) und die IDs aus `SYNC_EXTRA_COURSES` (kommagetrennt, höchstens 50, D171). Jeder andere Kurs
meldet `step=course_skipped comparison=outside_window`; ein Lauf ohne Auswahl löscht ihn danach (D172, D212). Eine
Zusatz-ID, die PANDA nicht kennt, ergibt nur `step=extra_course error=course_unknown` als Warnung (D214). `--course`
wählt genau einen Kurs, unabhängig vom Fenster. Was bleiben soll, gehört in `SYNC_EXTRA_COURSES`.

## Zeitplan und Handläufe

`sync` startet zu jedem Termin aus `SYNC_SCHEDULE` genau einen Lauf mit der Auswahl aus der `.env` (D190, D191).

- **Ausdruck:** Cron mit fünf Feldern, Uhrzeit Europe/Berlin, genau eine Minute (höchstens ein Lauf je Stunde).
  Beispiele: `0 3 * * *` täglich 03:00 (Standard), `30 5 * * 0` sonntags 05:30, `0 8-18/2 * * 1-5` werktags alle zwei
  Stunden. In der `.env` ohne `$`. Fällt eine Uhrzeit in die ausfallende Stunde der Sommerzeit, entfällt der Termin.
- **Nachholen:** Beim ersten Start (und nach `--resume`) läuft sofort ein Lauf; verpasste Termine holt er einmal nach.
  Termine während eines Laufs entfallen (`slots_skipped`); ein abgebrochener Lauf wird nicht wiederholt.
- **Abgewiesene Anmeldung:** Weist PANDA oder PAUL die Anmeldung ab (`login_refused`, Exit 3), startet der nächste
  Lauf frühestens 12 h später (`comparison=login_backoff`). Endet ein Lauf vor oder während der Anmeldung (Abbruch,
  Absturz, `docker kill` des Zeitplaners), sperrt er 3 h; nach erfolgreicher Anmeldung hebt der Zeitplaner die Sperre
  auf (D470). `login_blocked` mit `at=<bis>` nennt das Ende der Sperre. Solange O26 nicht live bestätigt ist, besser
  höchstens täglich laufen lassen.
- **Lauf von Hand:** `docker compose run --rm sync --once` (Auswahl aus der `.env`) oder mit Argumenten wie
  `upb-sync`, etwa `docker compose run --rm sync --source panda --course 12345`. Er wartet auf einen laufenden Lauf
  (`run_lock_wait`) und endet mit dessen Code; bei Sperre mit Exit 4 `login_blocked`, im Halt mit Exit 5. `--force`
  läuft trotzdem und kann zusätzliche Fehlversuche bei PANDA oder PAUL verursachen. `docker compose run --rm sync`
  ohne Argumente startet einen zweiten Zeitplaner und endet bei laufendem Dienst mit Exit 4 `scheduler_busy`.
- **Hilfe:** `docker run --rm upb-sync:local --help`. Explizite Argumente ersetzen die Auswahl aus der `.env`;
  `SYNC_SEMESTERS`, `SYNC_EXTRA_COURSES`, `SYNC_FACULTIES`, `SYNC_UID` und `SYNC_GID` gelten weiter.
- **Zeilen:** `scheduler_start`, `run_planned` (`at=` nächster Termin in UTC), `sync_run_start`, `sync_run_end`
  (Exit-Code, Klasse, Dauer), `scheduler_stop` in `docker compose logs sync`. Stand: `state/sync-scheduler.json`; ist
  er ungültig, endet der Dienst mit Exit 4 `scheduler_state_invalid`.

**Sync angehalten (D193):** Tritt derselbe kritische Fehler über eine Frist in jedem Lauf auf (`login_refused` 72 h,
`run_not_startable` oder `run_crashed` je 24 h), hält der Dienst an: `docker compose ps` zeigt `Restarting (5)`, jeder
Neustart schreibt nur `error=scheduler_halted comparison=<klasse> at=<seit>`, ohne Request. Nach Behebung der
Ursache `docker compose run --rm sync --resume`; das setzt den Zeitplanerstand zurück, wenn weder Dienst noch
Handlauf läuft, und der Dienst läuft spätestens nach 1 min wieder.

### Pilot und F-Bericht

`upb-sync-live-check` startet genau einen Lauf und wertet nur dessen Log streng aus; der Bericht enthält nur feste
Kennungen, Fehlercodes und Zahlen. Für einen Pilot muss `encode-videos` laufen. Reihenfolge beim ersten Start
(Spec, Pilot vor Gesamtstart): nur `docker compose up -d encode-videos`, dann der Pilot für einen Kurs, erst nach
erfolgreichem Pilot `docker compose up -d`; das startet auch den Sync im Umfang der `.env`.

```sh
docker compose run --rm --entrypoint upb-sync-live-check sync --source panda --course 12345
docker compose run --rm --entrypoint upb-sync-live-check sync --source paul
docker compose run --rm --no-deps --pull never --entrypoint upb-sync-live-check sync --source panda --course 12345 \
  --report logs/20261028T120000Z.log   # vorhandenes Log offline auswerten
```

Ein Pilot schreibt den globalen Monatskalender-Fortschritt nicht fort und löscht nie. Berichte privat und
unversioniert halten; UI-, Geräte- und Hashprüfungen bleiben Operatoraufgaben nach [AP F](plans/AP-F.md).

## Löschen

Das Projekt spiegelt, es sichert nicht (D154). Nur ein Lauf ohne `--source` und `--course` (`scope: full`, also jeder
Termin des Zeitplans und `--once` ohne Auswahl) löscht am Ende, was ein vollständig gelesener Bereich nicht mehr zeigt
(D280); ein unvollständiger Bereich hält nur seine eigenen Löschungen auf. Regeln: spec §5.6.

- **Geschützt:** `unassigned/`, Kurse mit Rolle lehrend oder unklar, laufende Kurse, Kurse im Fenster. Gelöscht wird
  nur Eigenes (State-Eintrag, Manifest-Pfad, erzeugte Datei), nie über einen Symlink. Fremde Dateien (Notizen,
  `.stignore`) bleiben samt Ordner (`step=deletion_skipped comparison=foreign_content`).
- **Zurückgestellt (D284):** Sinkt eine Kennzahl stark (H2, H3) oder träfe die Löschung viel des eigenen Bestands (M,
  `window`), löscht der Lauf nichts davon, meldet `step=deletion_deferred` und endet mit Exit 2. Der nächste Lauf ohne
  Auswahl bestätigt die Kandidaten, wenn sie weiter fällig sind (`step=deletion_confirmed`). Wer nicht warten will:
  `docker compose run --rm sync --once` ohne Auswahl in der `.env`.
- **Fehler:** Eine nicht löschbare Datei bleibt samt Eintrag (`step=delete error=os_error`, Exit 1) und wird im
  nächsten Lauf erneut versucht.
- **Log:** je Bereich und Art `step=deleted` mit `comparison` und `count`, ohne Pfade. Entfernte Termine hinterlassen
  Tombstones in `state/event-tombstones.json`, die der Kalenderdienst auswertet.

## Exit-Codes

| Code | Bedeutung |
|---|---|
| `0` | vollständig |
| `1` | Fehler oder unvollständig, auch ein verworfener oder ohne Kodierdienst wartender Videoauftrag (`panda:encoding`) |
| `2` | Löschungen zurückgestellt, sonst vollständig |
| `3` | Anmeldung abgewiesen (`login_refused`, `password_expired`), vor 1 und 2 |
| `4` | ungültiger Aufruf oder Zugang, Speicherrechte, Ablagesperre länger als 10 min belegt (`storage_blocked`), `migration_failed`, `old_mount_path`; beim Zeitplaner auch `scheduler_busy`, `scheduler_state_invalid`, `login_blocked` |
| `5` | Zeitplaner angehalten |
| `130`, `143` | abgebrochen mit SIGINT bzw. SIGTERM (D72): `run_aborted`, Temp-Dateien weg, Sperre frei, nichts gelöscht |

`docker compose run` gibt den Prozesscode zurück; bei `up` zeigt der Containerstatus den Jobabschluss.

## Logs und Diagnose

- **Wo:** `docker compose logs <dienst>` (kompakt), `logs/<zeitstempel>.log` je Lauf (JSONL), `encoding-<UTC>.log` und
  `calendar-<UTC>.log` je Dienststart. Syncthing loggt nur nach `docker compose logs syncthing-init syncthing` (D397).
- **Konsolendateien (D175, D211, D510):** `sync`, `encode-videos`, `calendar-sync`, `validate-env` und `vpn`
  schreiben ihre geprüfte Konsolenausgabe zusätzlich nach `logs/<dienst>/console-<JJJJ-MM-TT>.log`, höchstens 4 MiB
  je Tag (`step=console_truncated`, bei `vpn` `vpn_log_truncated`), 14 Tage aufbewahrt. Ist der Ordner nicht
  beschreibbar, meldet der Dienst einmal `step=console_unavailable` (bei `vpn` `vpn_log_unavailable`) und läuft
  weiter (beim allerersten Start von `validate-env` normal). Was fremder Code roh auf stderr schreibt (bei `vpn` auch
  OpenVPN) und Dockers eigene Ereignisse (Neustart, OOM-Kill) stehen nur in `docker compose logs`.
- **Build-Kennung (D65):** `run_start` und `service_start` tragen `version` und `commit`. Ein Build aus einem
  Git-Worktree zeigt `commit=unknown`; für den Betrieb aus dem Hauptcheckout bauen.
- **Kennungen statt Texte:** URLs, Titel, Dateinamen und Exceptiontexte erscheinen nie; Fehlerzeilen tragen feste
  Codes, `ids` (Kurs-ID, cmid) und `file_class` (Klasse der Endung). Beispiele: `download_reply` nennt in
  `comparison` `status`, `redirect`, `login_redirect`, `encoding`, `html_type`, `moodle_page` oder `rule`;
  `net_head`/`net_body` eine HTTPX-Kategorie (`connect_error`, `read_timeout`, …); `os_error` eine errno-Klasse
  (`enospc`, `eacces`, …). ViMP- und YouTube-Strukturfehler unterscheiden `step=vimp_*` bzw. `youtube_*`, der
  Schreibschutz `secret_*`. Gewollte Überspringungen sind `info` ohne `error`: `activity_skipped` (Tests, Workshops),
  `course_skipped` (Lehrendenrolle, außerhalb des Fensters), `activity_unsupported`.

## Videos

Der Sync lädt Videos unverändert nach `state/parts/` und reiht einen Kodierauftrag ein; nur `encode-videos` kodiert
(D58–D63): MP4 mit `faststart`, H.264 CRF 27, höchstens 1280×720 ohne Hochskalieren, Audio AAC. `data/` sieht nur
kodierte Fassungen; eine alte Fassung bleibt bis zur Übernahme. Status: `docker compose ps`,
`docker compose logs encode-videos`, Zeile `encoding_state` im Sync-Log. Lange Vorlesungen brauchen Minuten.

- **Einstellungen (D64):** `VIDEO_PRESET` (`veryslow` Standard, `medium` deutlich schneller) und `VIDEO_THREADS`
  (`auto` Standard, `1` schont den Server). Andere Werte beenden den Dienst mit Exit 4 (`Restarting`). Ein Wechsel wirkt
  nach `up -d` für offene Aufträge; vorhandene Videos werden nicht neu kodiert. Meldet das Dienstlog `ffmpeg_timeout`,
  `medium` wählen.
- **Videos aus (D590):** `SYNC_VIDEOS=off` in der `.env`, dann `docker compose up -d`: der Sync lädt keine Videos
  (Videoelemente, ViMP, YouTube, Dateien mit Endung `mp4`, `m4v`, `mov`, `mkv`, `webm`, `avi`); die Links bleiben wie
  bei anderen nicht geladenen Medien. Schon geladene Videos bleiben erhalten und gelten nie als entfallen. Ein Video mit
  anderem Dateinamen (Typ erst in der Antwort erkennbar) lädt weiter. Der Kodierdienst ändert sich nicht.
- **Platz:** Vor jedem Auftrag braucht `state/` die Rohdateien plus 256 MiB frei; sonst wartet der Auftrag mit
  `error=storage_write_error comparison=state_full` (Abstand bis 60 min, nie verworfen). Dann Platz in `state/`
  schaffen.
- **Fehler (D63):** Scheitert `ffmpeg` selbst oder dreimal in Folge, verwirft der Dienst den Auftrag; der nächste Sync
  lädt das Original neu (`job_discarded`, Exit 1). Unterbrechungen werden wiederholt; ein Stop lässt den Auftrag offen.
- **YouTube** nutzt das gepinnte yt-dlp ohne Konto und Cookies, lädt in Range-Stücken und lädt nur neu, wenn sich
  `itag`, `clen` oder `lmt` geändert haben (D152, `youtube_unchanged`). ViMP braucht das Uni-Netz (siehe
  [Uni-VPN](#uni-vpn-für-vimp)).

## Ablage

Layout, Namen und Grenzen: spec §4. Kurzform:

```
data/<semester>/general/events.json  events.md  timetable.json
data/<semester>/<kurs>/instructions.md  events.json  events.md  grades.md  announcements/
data/<semester>/<kurs>/NN <abschnitt>/NN <aktivität>/  instructions.md  feedback.md  my-submission/  review-<k>.md
data/<semester>/<kurs>/NN <abschnitt>/NN <aktivität>.<endung>        (Einzeldatei, D217)
data/unassigned/<kurs>/
```

- **Pfadlänge (D69, D90):** Pfade relativ zu `data/` höchstens 200 (Dateien) bzw. 160 (Ordner) UTF-16-Einheiten.
  Unter Windows bleiben damit **58 Zeichen für den Pfad des geteilten Syncthing-Ordners auf dem Gerät** (z. B.
  `C:\Users\<name>\Syncthing\upb-sync`). Wer statt `data/` die ganze Wurzel teilt, rechnet `data/` dazu.
- **Eigene Nummerierung (D174, D210, D216):** Tragen alle Elemente eines Ordners eine eigene Nummer, entfällt das
  Präfix `NN `. Einzeldatei-Aktivitäten werden bei Bedarf wieder zum Ordner, ohne Neudownload.
- **Temp-Dateien (D159):** Jede Datei entsteht als `.tmp-<8 Hex>` und wird umbenannt. Für Syncthing im geteilten
  Ordner `.stignore` mit der ersten Regel `(?d).tmp-*` (der Dienst `syncthing` legt sie selbst an). Reste nach einem
  harten Abbruch löscht der nächste Sync (`step=temp_cleanup`), ebenso verwaiste `state/parts/*.part`.
- **Platzierungsjournal `state/placement.json`:** liegt nur nach einem harten Abbruch während Umbenennungen; der
  nächste Lauf stellt die Ordner wieder her (`step=placement_recovered`). Bis dahin wartet `encode-videos`
  (`placement_pending`). Scheitert das (`step=placement_recovery`, Exit 4), Rechte und Platz in `state/` prüfen und den
  Lauf wiederholen; die Datei nur bei gestopptem Dienst löschen, wenn `state.json` und `data/` nachweislich passen.
- **Sicherung:** `state/` und `data/` immer gemeinsam sichern und gemeinsam zurückspielen; es gibt keinen
  automatischen Downgrade.

### Was aus PANDA gespiegelt wird

Abdeckung: spec §3.3 (D230–D245). Gelesen werden Datei, Link, Ordner, Textseite, Buch, Aufgabe, ViMP, YouTube,
Test-Reviews, Nachrichtenforum und Labels. Nicht gespiegelt (Hinweis in `instructions.md`, `activity_unsupported`):
andere Foren, Wiki, H5P, Glossar, Datenbank, Lektion, SCORM, externe Tools, BigBlueButton, Abstimmung, Feedback,
Workshop. Eingeschränkte Aktivitäten erscheinen nur als Zeile in der Kurs-`instructions.md` (D235). Ein unbekanntes
Element überspringt nur sich selbst (`step=element_skipped`, Exit 1, D234).

- **Test-Reviews (D140–D143, D155, D156):** geladen über `mod/quiz/review.php` (P12) nur, wenn sich ein Review
  geändert haben kann. Jeder Abruf erzeugt in PANDA den für Lehrende sichtbaren Logeintrag „Versuch überprüft“. Neu
  laden: `review-<k>.md` löschen. Testseiten und Versuchsseiten ruft der Sync nie ab.
- **Eigene Abgabe (D144, D154):** `my-submission/` enthält nur eigene Dateien und `online-text.md`; nach der Bewertung
  liest der Sync die Aufgabenseite nicht mehr (D39).
- **Live-Prüfungen L1′, L2′, L3** (Operator, nicht durch Agenten): vorher in PANDA Status und Restzeit jedes Versuchs
  notieren. L1′: Kurs mit beendetem Test zweimal mit `upb-sync-live-check --source panda --course <id>`; der erste Lauf
  hat je Versuch eine Zeile `"rule": "P12"` und `review-<k>.md`, der zweite keine, nur `review_unchanged`; nie
  `policy_forbidden` oder `redirect_destination_rejected`. L2′: Kurs mit abgegebener, unbewerteter Aufgabe zeigt
  `my-submission/` wie bisher, kein `submissions/`. L3: Bild einer Testfrage liegt in `review-<k>/` (`"rule": "P7"`).
  Danach in PANDA: kein Versuch neu, abgegeben oder verändert. Abweichungen (`review_unknown`, `submission_unknown`)
  gehen als Befund an den Root.

## Fristen-Regeln und Fakultät

PAUL liefert Prüfungen und Stundenplan; von der Uni-Webseite liest der Sync Semester- und Vorlesungszeiten und prüft
die zwei Fristenpanels auf Textänderungen (`rules_check`). Die An- und Abmeldefristen berechnet der Sync aus
[services/sync/config/deadline-rules.yaml](../services/sync/config/deadline-rules.yaml) (spec §3.1; Regeltermine sind
`binding: false`). Fehlende oder ungültige Regeln machen den Bereich unvollständig; der alte Bestand bleibt.

- **Pflege:** `version: 2`, `checked` (Datum des fachlichen Abgleichs; erst nach tatsächlicher Prüfung fortschreiben,
  sonst warnt `rules_check` weiter), `rules` mit `id`, `topic`, `scope`, `type`, `title`, `begin`, optional `end`,
  `times`, `caveat`, `note`, `faculties`. Datumsformen: `day_month` (optional `workday: next`), `reference`
  (`semester.begin`, `lecture-period.begin`, `<rule>.end`, optional `days`, `@next-semester`), `date` je Semester,
  `nth_weekday`, `weekday_next_week`, jeweils auch getrennt unter `WS` und `SS`; `reference: exam-date` mit `days: -2`
  erzeugt je Prüfung eine Abmeldefrist. Ein `times`-Eintrag braucht `begin`, `end` und `evidence`.
- **Fakultät (D342):** `SYNC_FACULTIES` wählt `non-kw` (Standard), `kw` oder `non-kw,kw`; abgewählte Regeltermine
  verschwinden im nächsten Gesamtlauf aus Ablage und Kalender.

## Kalender (CalDAV)

`calendar-sync` spiegelt alle Termine der Ablage in genau einen Kalender „UPB Sync“ auf dem eigenen CalDAV-Server und
Aufgaben, Tests und Workshop-Abgaben zusätzlich in die Aufgabenliste „UPB Sync Aufgaben“ (D96–D117, D313). Er liest
nur `state/` und sendet nur an `DAV_SERVER` (request-policy §2.7). Darstellung, Erinnerungen und Löschregeln: spec
§5.5.

1. Auf dem eigenen Radicale ein Dienstkonto anlegen, Vorschlag `upb-sync`. Der Server muss per `https` mit DNS-Namen
   und öffentlich gültigem Zertifikat erreichbar sein (D109).
2. In der `.env` `DAV_SERVER` (Basis-URL, z. B. `https://dav.example.org/`), `DAV_USER` und `DAV_PASSWORD` setzen.
3. `docker compose up -d calendar-sync`, dann `docker compose logs validate-env calendar-sync`: erwartet
   `calendar_created` und `tasks_created`, danach `reconcile_end` mit `comparison=complete`.
4. Den Kalender `upb-sync/upb-sync/` dem eigenen Konto **nur lesend** freigeben (eigene Einträge darin löscht der
   Dienst, D98), die Aufgabenliste `upb-sync/upb-sync-tasks/` **lesend und schreibend** (Häkchen bleiben, bis sich die
   Aufgabe ändert).

- **Status:** eine Runde nach jedem Sync, sonst stündlich. Anmeldefehler pausieren 60 min (`dav_auth_failed`),
  Netzfehler (auch Zertifikat, `net_error`) wiederholt er mit Abstand bis 60 min.
- **Löschen (D326–D328):** Der Dienst löscht nur Termine, die der Sync ausdrücklich entfernt hat, und fremde Einträge.
  Eigene Reste (etwa nach Verlust von `state/`) zählt das Log als `items_orphaned` bzw. `tasks_orphaned`; sie lassen
  sich im Kalenderprogramm löschen. Zurückgestellte Löschungen erscheinen als abgesagt mit `CANCELED` (D311).
- **Schalter (D586–D591):** Sechs auskommentierte Zeilen der `.env` wählen, was der Dienst zeigt; sie wirken nur im
  Kalender, die Ablage bleibt vollständig, Änderungen nach `docker compose up -d`. `CALENDAR_SESSIONS` (Stundenplan
  als Kalendereinträge), `CALENDAR_DEADLINES` (`both` Standard, `start`: nur öffnet/beginnt, `end`: nur
  schließt/fällig/Abgabeschluss, `off`; nur PANDA-Aktivitäten), `CALENDAR_TASKS` (Aufgaben aus Abgaben, Tests,
  Workshops, Anmeldephasen), `CALENDAR_REVIEW_TASKS` (je Kurs und Kalenderwoche „Nacharbeiten: Kurs (KW n)“ zum
  Abhaken), jeweils `on` (Standard) oder `off`; `CALENDAR_REMINDER_DAYS` (0 bis 30, Standard 1): eine Erinnerung so
  viele Tage vor der Fälligkeit offener Aufgaben, 0 = keine. Ausschalten entfernt die Einträge beim nächsten Abgleich,
  Einschalten legt sie wieder an. Ein anderer Wert für die Erinnerungstage schreibt offene Aufgaben einmal neu; ein
  Häkchen an einer bei uns offenen Aufgabe geht dabei verloren. Videos: siehe [Videos](#videos).
- **Abschalten:** alle drei `DAV_*` leeren, `docker compose up -d`. Nur einen zu leeren stoppt das Projekt in
  `validate-env`. Der Kalender auf dem Server bleibt.
- **Live-Prüfungen** (Operator, nicht durch Agenten): L1–L4 nach Plan [calendar-sync](plans/calendar-sync.md) §13 und
  L-CC1/L-CC2 nach Plan [calendar-confirmation](plans/calendar-confirmation.md): Handeintrag nach spätestens 60 min
  weg, zweiter Start ohne Änderung nur `rule=K1`/`K3`, falsches Passwort ergibt einen Anmeldeversuch je 60 min.

## Gerätesync (Syncthing)

Der Dienst `syncthing` sendet `data/` als **Send Only** an die eigenen Geräte (spec §5.7, D390–D400). Er gehört zu
jedem `docker compose up -d`; mit leerem `SYNCTHING_DEVICES` meldet er `OK disabled` und wartet im Leerlauf (D426),
belegt aber die Hostports `127.0.0.1:8384` und `22000`.

- **Einschalten:** `SYNCTHING_DEVICES` setzen (höchstens 20, `ID` oder `name=ID`, kommagetrennt), `docker compose up
  -d`. Geräte entfernen: ID streichen, `up -d`; das Gerät behält seine Dateien, erhält aber nichts mehr.
- **Auf jedem Gerät:** die Server-ID (`docker compose logs syncthing` oder `docker compose exec syncthing syncthing
  device-id`) hinzufügen und die Freigabe `UPB Sync` als **Receive Only** annehmen, am besten mit Versionierung
  „Papierkorb“. Pfad auf dem Gerät höchstens 58 Zeichen unter Windows (siehe [Ablage](#ablage)).
- **GUI:** nur auf dem Server unter `127.0.0.1:8384`, vom Laptop per `ssh -L 8384:127.0.0.1:8384 <server>`. Nutzer
  `upb-sync`, Passwort aus `docker compose exec syncthing cat /run/syncthing/gui-password`; jeder Start setzt ein neues
  (D400). Ordner-, Geräte- und Freigabeeinstellungen gleicht jeder Start mit der `.env` ab (D395); Discovery, Relays,
  Bandbreite und Versionierung bleiben, wie in der GUI gesetzt.
- **Port 22000 belegt** (etwa durch eine eigene Instanz): in `compose.override.yaml` andere Hostports setzen:

  ```yaml
  services:
    syncthing:
      ports: !override
        - {target: 8384, published: "8384", host_ip: 127.0.0.1, protocol: tcp}
        - {target: 22000, published: "22001", protocol: tcp}
        - {target: 22000, published: "22001", protocol: udp}
  ```

- **`.stignore` (D393):** Die erste wirksame Regel von `data/.stignore` muss `(?d).tmp-*` bleiben, sonst startet der
  Dienst nicht (Exit 4). Geprüft wird nur beim Start; nach einer Änderung `docker compose restart syncthing`.
- **„folder marker missing“:** Syncthing sendet dann nichts, auch keine Löschungen. Erst prüfen, ob `data/` das
  richtige Volume ist, dann als Dienstnutzer anlegen (D421): `docker compose run --rm --no-deps --user 1000:1000
  --entrypoint /bin/mkdir syncthing-init -p /srv/upb-sync/data/.stfolder`.
- **Volume `upb-sync_syncthing`:** Schlüssel, `config.xml` und Datenbank. Löschen erzeugt eine neue Server-ID (alle
  Geräte neu koppeln). Nach einer Änderung von `SYNC_UID` passt der Eigentümer nicht mehr; der Dienst ändert keine
  Rechte rekursiv.
- **Eigene Syncthing-Instanz statt des Dienstes:** `data/` per Override als Hostverzeichnis einbinden, als Send Only
  teilen, `.stfolder` und `.stignore` mit erster Regel `(?d).tmp-*` selbst anlegen; `SYNCTHING_DEVICES` bleibt leer.

## Uni-VPN für ViMP

ViMP (`videos.uni-paderborn.de`) ist nur aus dem Uni-Netz erreichbar. Der optionale Dienst `vpn` leitet nur ViMP durch
das Uni-VPN (OpenVPN mit dem Netzwerkzertifikat aus dem Serviceportal); alles andere geht direkt (spec §6.2, D430–D440,
D492, D510–D512). Einschalten in der `.env`, dann `docker compose up -d` (mit Hostordnern stattdessen die Zeilen
unter „Logs“, sonst laufen die Dienste still auf den Volumes):

```
COMPOSE_FILE=compose.yaml:services/vpn/compose.yaml
VPN_CERTIFICATE=<Base64 der Zertifikatsdatei, eine Zeile>
VPN_CERTIFICATE_PASSWORD="<Importpasswort>"
```

**Zertifikat (D511):** `VPN_CERTIFICATE` ist immer das Base64 der Datei, nie ihr Inhalt selbst (eine `.p12` ist binär
und passt nicht in die `.env`). Erlaubt sind die `.p12`/`.pfx` aus dem Serviceportal (auch Legacy) und eine PEM-Datei
mit Zertifikat und privatem Schlüssel. Einzeilig erzeugen:

| System | Befehl |
|---|---|
| Linux | `base64 -w0 Network_Certificate.p12` |
| macOS | `base64 -i Network_Certificate.p12` |
| Windows PowerShell | `[Convert]::ToBase64String([IO.File]::ReadAllBytes((Resolve-Path .\Network_Certificate.p12)))` |

Zeilenumbrüche und Leerzeichen im Wert stören nicht, aber nur in Doublequotes (`VPN_CERTIFICATE="…"`); ohne Quotes
behält Compose still nur die erste Zeile (`certificate_truncated`). `VPN_CERTIFICATE_PASSWORD` ist das Importpasswort
der `.p12` bzw. das Passwort des PEM-Schlüssels, jedes `$` als `$$`; bei unverschlüsseltem PEM-Schlüssel leer lassen.

**Logs (D510):** Die eigenen Zeilen von `vpn` stehen in `docker compose logs vpn` und in
`logs/vpn/console-<JJJJ-MM-TT>.log`; OpenVPNs eigene Meldungen nur in `docker compose logs vpn`. Den Ordner legt der
One-shot `vpn-init` als `SYNC_UID` an. Mit Hostordnern gehört `docs/examples/compose.vpn.override.yaml` ans Ende,
direkt:
`COMPOSE_FILE=compose.yaml:docs/examples/compose.override.yaml:services/vpn/compose.yaml:docs/examples/compose.vpn.override.yaml`,
oder mit Kopien beider Vorlagen im Root:
`COMPOSE_FILE=compose.yaml:compose.override.yaml:services/vpn/compose.yaml:compose.vpn.override.yaml`.
Ohne die VPN-Vorlage landen die Zeilen von `vpn` nicht in `./.local/export/logs/vpn/`: `vpn-init` und `vpn` binden dann das Volume
`logs`, das mit Hostordnern niemand einrichtet, und `vpn-init` meldet meist `vpn_log_unavailable` (D582).
`docker compose ps vpn` zeigt `healthy`, solange der Tunnel steht. `docker compose kill -s HUP vpn` beendet Pause oder
Halt. Nach Eingriffen an `vpn` immer `docker compose restart vpn` (startet den Sync mit), nie
`up -d --force-recreate vpn` allein. Ausschalten: `services/vpn/compose.yaml` und die VPN-Vorlage aus `COMPOSE_FILE` streichen; mit Hostordnern direkt bleibt
`COMPOSE_FILE=compose.yaml:docs/examples/compose.override.yaml`, mit Kopie die Zeile entfernen (sonst fallen die Dienste
auf die Volumes zurück). Dann `docker compose up -d --remove-orphans`.
Live-Checks: Plan [vpn](plans/vpn.md) §9.

## Fehlerbehebung

| Meldung oder Bild | Ursache und Abhilfe |
|---|---|
| `[validate-env] ERROR <VARIABLE>: …` | Wert in der `.env` korrigieren, `docker compose up -d` |
| `encoding_service_missing` / `encoding_service_silent` | `encode-videos` läuft nicht oder startet nicht: `docker compose ps`, `docker compose logs encode-videos`; bei eigenem Override den Block `encode-videos` ergänzen |
| `storage_blocked` (Exit 4) | Ablagesperre länger als 10 min belegt: läuft ein zweiter Sync? `state/` auf lokalem Dateisystem? |
| `login_refused`, `login_blocked`, `Restarting (5)` | Zugangsdaten oder Konto prüfen, dann `docker compose run --rm sync --resume` |
| `scheduler_busy` | ein Zeitplaner läuft schon; für einen Handlauf `--once` oder Argumente angeben |
| `migration_failed` (Exit 4) mit `count=<Operation>` | gemeldeten Eintrag klären (fremde Datei am Ziel verschieben), erneut starten; der Lauf setzt fort |
| `step=placement_recovery` (Exit 4) | siehe [Ablage](#ablage), Platzierungsjournal |
| `comparison=state_full` | Platz in `state/` schaffen; der Auftrag wartet |
| `ffmpeg_timeout` | `VIDEO_PRESET=medium` wählen (mit `VIDEO_THREADS=auto`) |
| `old_mount_path` (Exit 4) | eigenes Override zielt noch auf das alte Mount-Ziel; Ziele auf `/srv/upb-sync/` ändern |
| `credentials_missing` | Image und Compose-Datei passen nicht zusammen: `git pull`, `docker compose up -d`. Bei `vpn`: `VPN_CERTIFICATE` leer oder Passwort leer bei `.p12` bzw. verschlüsseltem Schlüssel |
| `vpn_halted reason=certificate_password_wrong` oder `[validate-env] … (certificate_password_wrong)` | Passwort öffnet `.p12` bzw. Schlüssel nicht. Meist ein einzelnes `$`, das Compose still ersetzt: jedes `$` als `$$`, in Doublequotes; dann `docker compose up -d` |
| `certificate_not_base64` | Wert ist nicht das Base64 der Datei (etwa der Dateiinhalt selbst): Befehl aus [Uni-VPN für ViMP](#uni-vpn-für-vimp) |
| `certificate_truncated` | Wert abgeschnitten, meist umbrochen ohne Doublequotes: einzeilig erzeugen oder in `"…"` setzen |
| `certificate_format_unknown` | weder `.p12`/`.pfx` noch PEM mit Zertifikat (etwa eine `.cer`/`.der`): die `.p12` aus dem Serviceportal nehmen |
| `certificate_key_missing` | Datei ohne privaten Schlüssel oder ohne das Zertifikat dazu: `.p12` neu exportieren bzw. PEM mit Schlüssel |
| `certificate_expired` | neues Zertifikat im Serviceportal, neuer Wert, `docker compose up -d` |
| `vpn_log_unavailable` | `logs/vpn/` fehlt oder ist nicht schreibbar (etwa Hostordner oder eigenes Override ohne `compose.vpn.override.yaml`): `docker compose logs vpn-init`; `vpn` läuft weiter |
| `up -d` bricht ab, weil `initialize-storage` mit Exit 4 endet; `docker compose logs initialize-storage` zeigt `directory_not_writable` | eine Wurzel `data/`, `logs/` oder `state/` gehört nicht genau `SYNC_UID:SYNC_GID` mit Modus 0750, ist root-eigen und belegt. Mit Hostordnern: `ls -ld .local/export/*`, dann `chmod 0750` bzw. `chown <SYNC_UID>:<SYNC_GID>` an der Wurzel (siehe [Dienste und Speicher](#dienste-und-speicher)), `docker compose up -d` |
| `up -d` scheitert an Port 22000 | siehe [Gerätesync](#gerätesync-syncthing) |
| Dienst `Restarting` ohne Logzeile | ungültige `VIDEO_*` bzw. `DAV_*` bei Start mit `--no-deps`: `.env` prüfen |

## Umstiege

- **`PANDA_COURSE` entfällt (D500, 2026-11-09):** Ein Kurs wird nur noch mit `--course` gewählt, etwa
  `docker compose run --rm sync --source panda --course <id>`. Compose gibt `PANDA_COURSE` keinem Dienst mehr; ein
  alter Eintrag in der `.env` erreicht keinen Container, `validate-env` prüft und nennt ihn nicht, und nichts bricht
  ab. Die Zeile kann weg. Achtung: Wer `SYNC_SOURCE=panda` mit `PANDA_COURSE` als Dauerbetrieb eingestellt hatte,
  bekommt jetzt PANDA-Läufe über alle Kurse des Fensters (ohne Löschen); für den Normalbetrieb `SYNC_SOURCE` leeren.
- **Ältere Stände:** Alte Variablennamen werden still ignoriert, es gilt der Standard des neuen Namens (D133, D157);
  `VIDEO_MAX_MIB`, `SYNC_DRY_RUN` und einen Probelauf gibt es nicht mehr (D158, D159). Englische Namen: Plan
  [english-contracts](plans/english-contracts.md) §5. Zugangsdaten als Umgebungsvariablen statt Datei-Secret (D112,
  D114): Einträge `uni_credentials`, `secrets` und `SYNC_CREDENTIALS_FORMAT` aus einem eigenen Override entfernen.
  Umbenennung zu UPB Sync mit neuen Volumes und Aufräumen der alten: Plan [repo-layout](plans/repo-layout.md) §10.
  Umstellung eines Bestands mit `state.json` Version 1 auf die lesbare Ablage (D85): vorher `state/` und `data/`
  gemeinsam sichern; der erste Lauf stellt um, nach Abbruch fortsetzbar (Plan [readability](plans/readability.md)).
- **Abgabekopien `submissions/` (D154):** Der Sync bindet sie nicht mehr ein und fasst sie nie an. Eintrag mit Ziel
  `/srv/upb-sync/submissions` aus einem eigenen Override entfernen; das Volume räumt nur der Nutzer selbst ab
  (`docker volume ls --filter name=submissions`, dann `docker volume rm upb-sync_submissions`).

## Aufbau und Entwicklung

| Ort | Inhalt |
|---|---|
| `compose.yaml` | nur `name: upb-sync` und `include:` der Dienstdateien |
| `packages/core/` | Kernpaket `upb_sync_core`: Termine, Netz-Policy, Ausgabe, Secrets, Ablage, Medien |
| `services/<dienst>/` | je Dienst `Dockerfile`, `Dockerfile.dockerignore`, `compose.yaml`; Python-Dienste als uv-Member mit `src/` und `tests/` |
| `tests/` | übergreifende Tests, Testhilfen (`helpers`), Fixtures |
| `docs/` | Intent, Spec, Pläne, Entscheidungen, Override-Vorlage |

```sh
uv sync
uv run pytest -q                      # alle Members; Tests erreichen nur 127.0.0.1
git config core.hooksPath .githooks
```

Eine Dienstdatei allein dient nur Entwicklung und Ansicht, mit ausdrücklicher `.env` (und Override, falls nötig):
`docker compose --env-file .env -f services/sync/compose.yaml config --quiet`. Die Docker-Abnahme des Kalenders ohne
Uni-Verkehr: `python3 -I services/calendar-sync/acceptance/acceptance.py radicale --commit HEAD` (klont nach `/tmp`,
Wegwerf-Radicale, räumt ab).
