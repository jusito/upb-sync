# Compose-only — Betriebsoberfläche (D57)

Nachtrag D58–D60 (Entwurf 2026-11-03): [Medien-zweistufig](Medien-zweistufig.md) §9 ersetzt den Start mit
`docker compose up` als endenden Job (§2.1; jetzt `up -d` mit dauerhaftem Dienst `encode-videos`), das
Override nur für den Sync (§2.8) und den ffmpeg-Beleg im F-Bericht (§2.9).

Status: Phase 2 umgesetzt und geprüft; unabhängige Codeabnahme durch Root ausstehend.
Quelle: Nutzerkorrektur 2026-10-28 nach 9101ae0: fox als Bedienvorbild, `.env` soll genügen.
Ziel: Als Operator konfiguriere ich eine lokale Datei und starte mit `docker compose up`.
Fachlogik und consumer-unabhängige Ablage bleiben erhalten; keine Livefreigabe.

## 1. Inventar und Grenze

| Element / Beleg | Beobachtete Rolle und Consumer | Stand | Entscheidung |
|---|---|---|---|
| `README.md`, `compose.yaml`, `prepare_host_dirs.sh` | Hostvorbereitung für vier Bind-Mounts | known | ändern: Compose initialisiert benannte Volumes; altes Skript entfernen |
| `Dockerfile`, `.dockerignore` | gepinnte Runtime, `USER panda`, kein uv im Betriebsimage | known | behalten; nur benannte Runtime-Einstiege und Config-Zielverzeichnis ergänzen |
| `cli.py`, `tests/test_cli.py` | Auswahl, Vorprüfung, Prozesscodes 0/1/4; ohne Auswahl alle Quellen | known | behalten; kleiner Startadapter für nichtgeheime `.env`-Auswahl |
| `secret/credentials.py`, `tests/secret/test_credentials.py` | Legacy-Datei `benutzer`/`passwort`, SecretRegister | known | eng erweitern: Operator-`.env` lesen, Legacy-Modus erhalten |
| `scripts/live_check.py`, `output/pilot_report.py` | Docker-Kindprozess versus strenge fachliche Logauswertung | mixed | F-Einstieg ins Image verlagern; direkt eine CLI starten, Reporter wiederverwenden |
| `config/deadline-rules.yaml` | versionierte fachliche Eingabe für D | known | behalten, schmale readonly Compose-Config |
| vier Ausgabepfade, `tests/test_prepare_host_dirs.py` | persistenter Stand und nutzereigene Abgaben | known | Volumes initialisieren; Opt-in für alte Bind-Verzeichnisse, keine Migration |

Geprüfte lokale Basis: Compose v5.6.1. `secrets.content` scheitert schon an der Schema-Prüfung.
`secrets.environment` besteht Config-Prüfung, scheitert aber laut isolierter Root-Laufzeitprobe
am readonly Service: „file is the sole supported option“. Daher keine dieser Varianten.
Gewählt: `secrets.file: ./.env`, readonly nach `/run/secrets/uni_credentials`; keine Secretkopie.
[Secretquellen](https://docs.docker.com/reference/compose-file/secrets/) und
[Servicevertrag](https://docs.docker.com/reference/compose-file/services/) sind Primärquellen.

## 2. Konkreter Vertrag

1. `template.env` → `.env` im Editor kopieren; Werte eintragen; `docker compose up`.
   Nur Docker/Compose und Editor sind Hostvoraussetzung. Keine Pflicht für uv/Python/sh,
   Hostverzeichnisvorbereitung oder gesondertes Buildkommando. Fehlende `.env` ist Startfehler.
2. Vorlage: `IMT_USER=""`, `IMT_PASS=""`, `PANDA_SOURCE=` (alle), `PANDA_COURSE=` (keine Auswahl),
   `PANDA_DRY_RUN=false`, `PANDA_VIDEO_MAX_MIB=2048`; optionale `SYNC_UID=1000`, `SYNC_GID=1000`.
   Standard bleibt schreibender Gesamtlauf; Kurswahl nur mit Quelle panda. `true`/`false` strikt.
   Speichergrenze positive Ganzzahl; UID/GID gültig und nicht root. Kein benötigtes `id`-Kommando.
3. Nur IMT-Werte: einzeilig doppelt quotiert; `\\` → Backslash, `\"` → Doppelquote,
   `$$` → Dollar; einfache Quote, `#`, Gleichheitszeichen und Unicode literal. Kein Sourcing,
   keine Variablenauflösung; andere Escapes/einzelne `$`, CR/LF und doppelte/fehlende IMT-Keys
   scheitern geschlossen. Kommentare separat, keine alternative IMT-Zuweisungssyntax.
   Alle übrigen Konfigurationszeilen bleiben für den Zugangslader uninterpretiert.
4. Compose gibt nur nichtgeheime Auswahlwerte einzeln im Environment weiter, nie `env_file`.
   Fester nichtgeheimer `PANDA_CREDENTIALS_FORMAT=operator-env` wählt den neuen Lademodus;
   ohne ihn bleibt das vorhandene Dateiformat mit `PANDA_CREDENTIALS_FILE` unverändert.
   Beide Werte werden unverändert im bestehenden SecretRegister registriert; kein neuer Ausgabekanal.
5. Runtime-Einstieg `panda-start` in `scripts/runtime/start_sync.py`: Speichergrenze immer
   vor Requests validieren, auch mit expliziten Argumenten und im F-Kindprozess (CO-P1).
   Ohne Argumente Auswahl aus nichtgeheimen Variablen übernehmen; explizite Argumente ersetzen
   diese Auswahl. Danach `panda-sync` per exec starten; ungültige Werte → 4, keine Rohwerte.
   Eigentliche CLI, Policy, Loginbegrenzung, Kalender-/Pilotregeln und Medienpfad bleiben.
6. Vier benannte Volumes an `/srv/panda/{data,submissions,logs,state}`. Ein netzloser root-Job
   `initialize-storage` ruft `scripts/runtime/initialize_storage.py --uid … --gid …` auf.
   Nur frische leere, root-eigene Volume-Wurzeln mit 0750/Runtime-UID/GID initialisieren;
   passende Bestände nur prüfen, abweichende belegte Bestände ablehnen. Kein rekursiver Chown.
   Root-Job: readonly Rootfs, `cap_drop: ALL`, nur CHOWN, keine Secrets/Hostdaten/Socket.
   `sync` wartet mit `service_completed_successfully`, bleibt nicht-root, readonly, cap_drop ALL,
   no-new-privileges, init/Signalweg und `restart: no`. Regeldatei separat über Compose-Config.
   Restriktive Operator-`.env` muss für gewählte UID/GID lesbar sein; Defaults sind 1000:1000.
7. Build an beiden nutzenden Services ausdrücklich deklarieren, gemeinsames lokales Runtime-Image,
   `pull_policy: build`: frisches `up` baut automatisch; weiteres `up` baut mit Cache aus aktuellem
   Checkout und startet genau einen neuen Lauf. Kein impliziter Pull eines fremden lokalen Tags.
   Prozesscodes bleiben; `up`-Clientstatus ist kein Versprechen identischer Quellcodes.
8. Altbestand vor erstem neuen `up`: `COMPOSE_FILE=compose.yaml:compose.bind.yaml` in `.env`.
   Override ersetzt nur die vier Sync-Mounts durch bestehende Bind-Pfade (`create_host_path: false`).
   Initialisierungsjob sieht weiterhin nur eigene Volumes, nie Altbestände. Passende UID/GID setzen.
   Keine automatische Übernahme, Rechtekorrektur oder Löschung; kein neuer Import-/Exportdienst.
   Ohne Opt-in entsteht ein eigener Volume-Bestand. Rebuild/Update behalten Volumes; kein `down -v`.
9. F-Einstieg nach `scripts/runtime/live_check.py` verschieben, als `panda-live-check` ins Image.
   Supervisor startet genau ein Kind über `panda-start` mit expliziten CLI-Argumenten statt Docker;
   dessen exec erhält die Ein-Kind-Grenze und die frühe RAM-Prüfung. Rohe Kind-Ausgabe verwerfen,
   Signal-/Fehlerstatus und frisches Log wie bisher prüfen; keine zweite Berichtslogik (CO-P1).
   Start: `docker compose run --rm --entrypoint panda-live-check sync --source panda --course ID`.
   Offlinebericht setzt ein vorhandenes Image voraus: zusätzlich `--no-deps --pull never`
   und `--report logs/DATEI`; kein Build/Pull trotz normalem `pull_policy: build` (CO-P2).
   Nur Log lesen, kein Zugangslader, Transport oder Init. Hilfe ohne `.env`:
   `docker run --rm panda-sync:local --help`.
   Compose liest Operator-Eingaben vor dem Container: rohe Compose-Diagnose/Environment-Ausgabe
   ist kein freigegebener Bericht; Prüfungen verwenden quiet oder synthetische Assertions.

## 3. Änderung und alle betroffenen Aufrufer

Reihenfolge: Regressionstests → drei Runtime-Einstiege/Lader → deklarative Compose-/Image-Anbindung
→ alte Hostwege entfernen → Bedien-/Altbestandsdoku → konkrete Docker-Abnahme.
`README.md`, `docs/spec.md`, `docs/plans/AP-F.md` erhalten aktuelle Betriebsbefehle;
AP A/E bleiben historische Pläne mit kurzem Verweis auf D57 statt nachträglichem Neuschreiben.
`scripts/live_check.sh` und der alte `.py`-Pfad entfallen; kein paralleler Hostrunner.
`tests/test_live_check.py` zieht mit; `_quelllauf`-Anbindung in
`tests/sources/panda/test_run_panda.py` aktualisieren. Hostprep-Test durch Storage-Tests ersetzen.
`Dockerfile` kopiert explizit die drei Runtime-Skripte, setzt am Ende weiter `USER panda`;
`.dockerignore` erlaubt nur nötige Dateien und schließt `.env` samt Backups weiter aus.
`.gitignore` ignoriert lokale Env-Dateien/Sicherungen mit Ausnahme der synthetischen Vorlage.
Kein Repo-Mount und keine Abschwächung der vorhandenen Architekturprüfung für Fachmodule.

## 4. Verifikation und offene Belege

| Schritt → Prüfung (zuerst rot, dann grün) | Erwarteter Beleg |
|---|---|
| Lader/Startadapter → fokussierte pytest-Fälle | fehlende/kurze/duplizierte IMT-Werte, falsche Syntax/Interpolation/CRLF, source/course/Boolean/RAM/UID ungültig → 4 vor Requests; Legacy weiter grün |
| CO-P1 → ungültige RAM-Grenze über F und `panda-start` mit expliziten CLI-Argumenten | beide → 4 vor erstem Request/Transport; F erhält Fehlerstatus, keine zweite Berichtsschicht |
| CO-P2 → vorhandenes Image, Offlinebericht mit `--no-deps --pull never`, Build und Netz gesperrt | Bericht ohne Build/Pull/Request; normales `up` baut weiterhin automatisch |
| Quoting → synthetische Compose-Auflösung plus echter gemounteter Lader | `$`, `#`, beide Quotes, Slash vor Quote/Schlussquote, doppelte Slashes, Unicode/Leerzeichen exakt; keine Werte ausgeben |
| Storage → frische/zweite Initialisierung, falsche Owner, Symlink, belegter Bestand | nur vier Volume-Wurzeln betroffen; 0750/UID/GID, zweite Initialisierung ohne Mutation, kein Rekursiv-Chown |
| Frischer Checkout + Vorlage → synthetische `.env`, nur `docker compose up` unter Netzsperre | automatischer Build und Init ohne Hosttool/Hostpfade; CLI gestartet, erwarteter Offline-Quellfehler statt Infrastrukturfehler |
| readonly Secret/Config → Docker-Smoke als 1000 und abweichende nicht-root UID | Dateiinhalt exakt lesbar, kein Schreiben; Werte fehlen in Container-Env/Args/Image/Logs/State; falsche Secretrechte vor Requests |
| Zweiter Start/Update → denselben Zustand behalten | Daten, Abgaben und State erhalten; ein Lauf pro Start; Regeldatei readonly; kein Scheduler/Health-/Löschumfang hinzugefügt |
| Alter Stand 9101ae0 → synthetische Bind-Daten → Kandidat mit Opt-in | Datei-/Abgabeninhalt und bestehende IDs erhalten; Init verändert alte Rechte/Inhalte nicht; fehlender Bind-Pfad bricht ab |
| F-Weg → bestehende Erfolgs-/R1–R6-/Signal-/Timeout-Gegenproben im Image | genau ein Kind; kein Zusatzlogin; alte/fremde/unvollständige Belege kein Erfolg; Offlinebericht ohne Secret-/Transportimport |
| Abschluss → Compose config --quiet, Image-/Kontextprobe, Referenzsuche, Suite | 0; `.env` und Sicherungen fehlen im Buildkontext/Image; keine aktiven Hostprerequisiten; gesamte Offline-Suite grün |

Phase-1-Beleg: Configproben v5.6.1 und neun synthetische Quote-Roundtrips grün;
Singlequote-only sowie content/environment-Secrets wurden anhand konkreter Gegenbelege verworfen.
Phase 2 (2026-10-28): `uv run --offline --frozen pytest -q --tb=short` → 1524 passed (71,40 s).
Isolierte Docker-Abnahme → 14 Hauptszenarien + 3 Zusatzszenarien grün: Fresh-default aus Vorlage
ohne Rechtehilfe, Wiederholung/Update, Altstand9101ae0→Bind, Quote-Mounts, UID/Rechte, CO-P1/CO-P2,
Kontext/Image, fehlende.env und echte Image-TERM/INT (143/130, genau ein Kind).
Runtime ohne Netz: Quellfehler1 erwartet; kein Livebeleg. Builds durften Registry/Pakete beziehen.
Private0600 mit passender UID1001 positiv/fremder UID negativ;0640-Gruppenfixture separat.
Python-Syntax/Diffchecks grün; historischer Dockerfile-Stylechecker lokal nicht vorhanden.
Root prüft den eingefrorenen Code unabhängig; keine Uni-/YouTube-Anfragen oder echten Credentials.
