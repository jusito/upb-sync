# Plan host-folders: Hostordner `./data`, `./logs`, `./state` entstehen beim ersten Start

Status: kleines Paket 2026-11-23 · Branch `feat/host-folders` · Basis `main` 0e5d0c8 (`pkg/host-folders/start`).

## Auftrag

- Nutzer (Chat, 2026-11-23): „Und wenn man docs/examples/compose.override.yaml zusätzlich einbindet schlägt es fehl
  weil ordner fehlen in .local, können wir die automatisch anlegen, hast du da Vorschläge?“
- Nutzer (Chat, 2026-11-23): „Bitte arbeite dann autonom, Bei Entscheidungen versucht du erst meinen intent zu
  erraten, dann setzt du es um und gibst mir am Ende einen Fragenkatalog damit wir sehen können ob du korrekt geraten
  hast.“
- Root (Auftrag an den Umsetzer, 2026-11-23; Entscheidung E8, provisorisch, Annahme des Root, nachträglich zu
  bestätigen): Die Opt-in-Vorlagen für Hostordner funktionieren auf einem frischen Klon mit `docker compose up -d`,
  als Kopie im Root oder direkt per `COMPOSE_FILE`, mit und ohne VPN, ohne Ordner von Hand anzulegen. Umsetzung „A+D“:
  1. Ort `./data`, `./logs`, `./state` im Repository-Root statt `./.local/export/{data,logs,state}`.
  2. Alle Binds beider Vorlagen mit `bind.create_host_path: true`.
  3. `initialize-storage` bekommt in `docs/examples/compose.override.yaml` dieselben drei Binds (gleiche Ziele, sie
     ersetzen dort die Volumes); kein Code, keine neuen Dienste, keine neuen Capabilities.
  4. `services/*/compose.yaml` und die Root-`compose.yaml` bleiben unverändert.
- Abnahmekriterien (Root): Test zuerst (rot, dann grün); Spec-Nachtrag, `docs/operations.md`, `README.md`,
  `template.env`, D580 ff.; volle Suite (aufgeteilt, Vordergrund), `check-contracts`, `rename_to_english.py check`,
  `generate_locations.py --check`, `git diff --check main...HEAD`; `docker compose --env-file <synthetisch> config
  --quiet` ohne Opt-in, mit Kopie, direkt und mit VPN. Keine Requests an Uni-Systeme; kein `up`/`run`/`build` in der
  Rolle des Umsetzers, die Docker-Abnahme macht ein eigener Agent.

## Befund

- Die Vorlage band `./.local/export/{data,logs,state}` in Langform mit `create_host_path: false` (seit 01d2c8d, ohne
  D-Eintrag). `.local/` ist ignoriert, fehlt also in jedem frischen Klon. Ein fehlender Bind-Pfad bricht ab, bevor ein
  Container entsteht (so gewollt seit AP-A Code-Review 1 und Compose-only §2 Punkt 8). Betroffen sind auch
  abgeschaltete Dienste, weil sie trotzdem binden (`calendar-sync` ohne DAV, die Syncthing-Dienste ohne Geräte).
- `initialize-storage` (`services/util/src/upb_sync_util/initialize_storage.py`) verlangt drei Mountpunkte und
  behandelt jede Wurzel gleich: gehört sie schon `SYNC_UID:SYNC_GID`, muss der Modus genau 0750 sein, sonst Fehler;
  sonst nur root-eigen (0:0) und leer, dann `chmod 0750` und `chown`; nie rekursiv, legt nichts an. Jeder Fehler endet
  mit genau `{"level":"error","error":"directory_not_writable","step":"initialize_storage"}` und Exit 4. Er läuft als
  root nur mit `CHOWN`, ohne Netz.
- Die Dienste prüfen beim Start nur „Verzeichnis, beschreibbar“; `syncthing-init` verlangt bei der Ersteinrichtung ein
  `data/`, das `SYNC_UID` gehört; `vpn` schreibt über die Gruppe `SYNC_GID` nach `logs/vpn/` (D510).
- **Probe** (Root-Recherche 2026-11-23, Wegwerfprojekt auf dem Daemon des Devcontainers, Compose v5.8.0, Engine
  29.10.0, rootful ohne userns-remap; aufgeräumt):

  | Probe | Aufbau | Ergebnis |
  |---|---|---|
  | Q0 | Pfadsicht | Der Daemon sieht `/workspace/…` wie der Devcontainer (Nonce in beide Richtungen) |
  | Q1 | Langform, `create_host_path: false`, Quelle fehlt | `up -d` Exit 1 beim Anlegen: `bind source path does not exist: <Pfad>`; kein Container, kein Ordner |
  | Q2 | One-shot legt die Quelle des nächsten Dienstes an (`service_completed_successfully`) | Compose legt alle Container an, bevor es einen startet: Lauf 1 scheitert, bevor der One-shot läuft; jeder weitere `up` ebenso |
  | Q3 | Langform, `create_host_path: true`, Blatt und Kette fehlen | Docker legt alles als root:root 0755 an (Legacy-Binds: `Binds=[…]`, `Mounts=null`); ein Blatt im Ordner des Nutzers entfernt er mit `rmdir`, eine Kette nicht |
  | Q4 | root nur mit `CHOWN` (wie `initialize-storage`) im root-eigenen Ordner | `chmod` und `chown` gelingen, solange root Eigentümer ist; danach weder `chmod` noch `mkdir` |
  | Q5 | dasselbe im Ordner eines anderen Nutzers | kein `mkdir`, kein `chmod`; `chown` der Wurzel gelingt, wirkt aber nicht rekursiv |
  | Q6 | Kurzform `- <pfad>:/x`, Quelle fehlt | wie Q3 |

  Die Probe gilt für diesen Daemon; wie Docker auf dem Server läuft (rootful, rootless, userns-remap), ist offen.

## Design

1. **Ort (D580):** Quellen `./data`, `./logs`, `./state`. Der Root gehört dem Nutzer und existiert immer; Docker legt
   deshalb nur die drei Blätter an, keine root-eigenen Elternordner. `.gitignore` deckt `/data/`, `/logs/`, `/state/`
   seit AP-A (geprüft, unverändert); alle Buildkontexte sind Allowlists mit `*` (`.dockerignore`,
   `services/*/Dockerfile.dockerignore`, geprüft, unverändert).
2. **Anlegen (D581 (1)):** Jeder Bind in `docs/examples/compose.override.yaml` und
   `docs/examples/compose.vpn.override.yaml` hat `bind: {create_host_path: true}`.
3. **Einrichten (D581 (2)):** `initialize-storage` erhält im Override dieselben drei Binds wie `sync`. Compose führt
   `volumes` nach dem Ziel zusammen, die Binds ersetzen dort also die Volumes; sonst ändert das Override nichts am
   Dienst (Benutzer, Capabilities, Befehl, Netz). Ablauf eines ersten Starts:
   - Compose legt alle Container an; Legacy-Binds werden dabei nicht geprüft (Q1, Q3).
   - `validate-env` startet zuerst (ohne `depends_on`); Docker legt `./logs` als root an. `validate-env` schreibt
     keine Konsolendatei, weil `logs/` ihm nicht gehört (D175 (4)); `logs/` bleibt leer.
   - `initialize-storage` startet danach; Docker legt `./data` und `./state` an; der Job gibt alle drei leeren,
     root-eigenen Wurzeln 0750 und `SYNC_UID:SYNC_GID`.
   - Alle übrigen Dienste warten auf ihn (direkt oder über `syncthing-init` bzw. `vpn-init`).

   Dass Docker die Quelle erst beim Start eines Containers anlegt, ist Fachwissen (moby `MountPoint.Setup`) und gehört
   in die Docker-Abnahme, ebenso `os.path.ismount` für Binds.
4. **Einbinden (D582):** als Kopie `compose.override.yaml` im Root oder direkt
   `COMPOSE_FILE=compose.yaml:docs/examples/compose.override.yaml`; relative Quellen gelten gegen die erste
   Compose-Datei, den Root (D432). Mit VPN:
   `COMPOSE_FILE=compose.yaml:docs/examples/compose.override.yaml:services/vpn/compose.yaml:docs/examples/compose.vpn.override.yaml`.
   Beide Vorlagenköpfe nennen die Wege.
5. **Folge für VPN (D582 (3)):** Im Opt-in richtet niemand das Volume `logs` ein. Ohne VPN-Vorlage binden `vpn-init`
   und `vpn` weiter dieses Volume; in einem nie eingerichteten Volume meldet `vpn-init` `vpn_log_unavailable`
   (bestmöglich, `vpn` läuft weiter). Die bisher dokumentierte Zeile „mit `compose.override.yaml`, ohne Hostlogs für
   `vpn`“ entfällt in `docs/operations.md`, `template.env` und spec §6.2.

Unverändert: Python-Code, Dockerfiles, `.gitignore`, `.dockerignore`, `services/*/compose.yaml`, Root-`compose.yaml`.

## Verworfene Alternativen

- **(A) wie hier, Ort `.local/export`:** Docker legte `.local/` und `.local/export/` root-eigen an (Q3); der Nutzer
  könnte dort nichts anlegen und den Klon nur mit sudo löschen.
- **(B) eigener One-shot legt die Ordner an:** mit `create_host_path: false` nicht machbar, Compose legt alle Container
  an, bevor es einen startet, und der Daemon prüft die Quellen dabei (Q1, Q2); mit `true` legt ohnehin Docker an.
  Ein beschreibbarer Elternordner fehlt außerdem (der Root enthält die `.env`).
- **(C) einmal `mkdir -m 0750 data logs state` von Hand, nur Doku:** laute Fehler bei falschem Pfad, aber nicht
  automatisch, wie gewünscht; ein Handgriff auf jedem neuen Server.
- **(E) benannte Volumes mit `driver_opts` als Bind:** Der local-Treiber legt den Pfad nicht an [F].
- **Versionierte Platzhalter (`data/.gitkeep` usw.):** eine fremde Datei in der Ablage, die Syncthing verteilt;
  Modus nach umask statt 0750.
- **Eigener Init-Dienst nur für die Hostwurzeln:** behielte das Volume `logs` für `vpn` eingerichtet, wäre aber ein
  zweiter root-Job.
- **Kein Opt-in auf dem Server (Volumes und Syncthing):** löst das Problem ohne Änderung, nur wenn kein direkter
  Hostzugriff gebraucht wird; als Frage an den Nutzer.

## Vertragsänderungen

- spec §6, Speicher: „frische Volume-Wurzeln“ → frische, leere Wurzeln (Volumes, im Opt-in die Hostordner).
- spec §6, Opt-in: Bullet „Hostordner statt Volumes (Nachtrag 2026-11-23)“ ersetzt `create_host_path: false` und „der
  root-Job sieht sie nicht“: Ort, automatisches Anlegen, der root-Job sieht im Opt-in die drei Hostwurzeln, richtet nur
  leere root-eigene ein, prüft vorhandene nur, nichts rekursiv; kein Import, Umzug durch den Operator; Grenzen.
- Plan Compose-only §2 Punkt 6 („Root-Job … keine … Hostdaten“: im Opt-in sieht er die drei Hostwurzeln) und die Abnahme
  Compose-only.md:109 („fehlender Bind-Pfad bricht ab“: er wird angelegt); Nachtrag in D581.
- spec §6.1 (Compose): Hostordner als Kopie oder direkt in `COMPOSE_FILE`; der Hinweis „Override mit `-f`“ entfällt.
- spec §6.2 (VPN): beide Vorlagen in `COMPOSE_FILE`, ohne VPN-Vorlage `vpn_log_unavailable`.
- spec §7.1 (Konsolendatei): Beispiel „vor der Initialisierung eines frischen Volumes oder Hostordners“.
- spec §6, Opt-in, und `docs/operations.md`: bei schon eingerichtetem Gerätesync die Syncthing-Marker in `data/` erst
  nach dem Neuladen anlegen (sonst meldete Syncthing den Geräten die fehlenden Dateien als gelöscht; Schutz wie
  „folder marker missing“, §5.7, D421).
- `docs/operations.md`: Dienstetabelle, Abschnitt „Hostordner statt Volumes“ (Wege, Bedingungen, Wechsel von den
  Volumes samt Syncthing-Markern, Umzug aus `.local/export/`), VPN-Logs, zwei neue Zeilen in der Fehlerbehebung
  (`directory_not_writable` von `initialize-storage`, `bind source path does not exist` einer alten Kopie), Umstieg.
- `README.md`, `template.env` (Hostordner, VPN-Zeile), `docs/decisions.md` D580–D582.
- Nicht geändert: die historischen Pläne (AP-A, Compose-only, repo-layout); Docstring und EPILOG von
  `initialize_storage.py` sowie der Kopf von `services/util/compose.yaml` sprechen von Volume-Wurzeln (nur Wortlaut,
  keine Codeänderung nach Auftrag); `AGENTS.md` (siehe „Zu bestätigen“).

## Tests

`tests/test_compose_contract.py`:

- HF1 `test_bind_opt_in_binds_the_host_folders_of_the_root_hf1` (ersetzt
  `test_bind_opt_in_touches_no_initializer_mounts`): Dienste des Overrides samt `initialize-storage`; jeder Bind beider
  Vorlagen hat genau `bind: {create_host_path: true}` und die Quelle `./data`, `./logs` bzw. `./state` zu seinem Ziel.
- HF2 `test_initialize_storage_prepares_the_host_folders_only_in_the_opt_in_hf2`: im Projekt bindet
  `initialize-storage` weiter die Volumes `data`, `logs`, `state`; im Override genau `{volumes: <die Binds von sync>}`.
- HF3 `test_templates_only_replace_mounts_hf3`: beide Vorlagen haben nur `services`, jeder Block nur `volumes`
  (keine Capability, kein Benutzer, kein Befehl). Wächter: schon vor der Änderung grün.
- HF4 `test_templates_name_both_ways_to_switch_them_on_hf4`: die Köpfe nennen Kopie und direkte `COMPOSE_FILE`-Zeile.
- Angepasst auf `create_host_path is True`: CS15 (Kalenderdienst), OC16 (`validate-env`; Docstring: `initialize-storage`
  behält im Projekt Benutzer und Volumes), DS4 (Syncthing, `data` in `syncthing` weiter nur lesend). Der Test D510
  (VPN-Vorlage bindet dieselben Logs wie das Haupt-Override) bleibt unverändert.
- Die Haupt-Compose-Dateien sichern die vorhandenen Tests (nur Volumes im Projekt, `initialize-storage` als 0:0 mit
  genau `CHOWN`, `vpn-init` und `vpn` mit dem Volume `logs`).

## Docker-Abnahme (Plan; folgt durch Abnahme-Agent)

Ohne Requests an Uni-Systeme: gestartet werden nur Dienste ohne Netz (`validate-env`, `initialize-storage`,
`vpn-init`, `syncthing-init`, `encode-videos`), nie `sync`, `calendar-sync`, `syncthing` oder `vpn`.

- Aufbau: Wegwerfklon des Branch-Kopfs unter `/workspace/panda/.local/agents/scratch/` (nicht `/tmp`: der Daemon
  muss die Bind-Quellen sehen, Q0), eigener Projektname, Images mit Wegwerf-Tags, synthetische `.env` mit
  `IMT_USER`/`IMT_PASS` und `SYNC_UID=SYNC_GID=` der UID/GID des Devcontainer-Nutzers.
- HA1 frischer Klon, Kopie als `compose.override.yaml`: `docker compose create` legt alle Container ohne Fehler an;
  `docker compose up initialize-storage` endet mit 0; danach `data`, `logs`, `state` je `SYNC_UID:SYNC_GID`, Modus 0750,
  leer; Eigentümer und Modus des Roots unverändert, kein `.local/export`.
- HA2 zweiter `up initialize-storage`: Exit 0, nichts geändert (idempotent).
- HA3 frischer Klon, direkt `COMPOSE_FILE=compose.yaml:docs/examples/compose.override.yaml`: wie HA1; `docker inspect`
  zeigt die Quellen `<klon>/data` usw. (gegen den Root, nicht `docs/examples/`).
- HA4 mit VPN (direkte Zeile mit beiden Vorlagen): `docker compose up vpn-init` endet mit 0; `logs/vpn` 2770
  `SYNC_UID:SYNC_GID`.
- HA5 Negativfälle: vorhandene Wurzel `SYNC_UID:SYNC_GID` mit 0755, eine fremde und eine root-eigene belegte Wurzel →
  `initialize-storage` Exit 4 mit genau der festen Zeile; die fehlerhafte und alle späteren Wurzeln bleiben unverändert
  (frühere werden vor dem Fehler schon eingerichtet, kein Rollback).
- HA6 Dienste ohne Netz auf den eingerichteten Ordnern: `encode-videos` läuft (kein Exit 4); `syncthing-init` mit
  synthetischer Geräte-ID legt `data/.stfolder` und `data/.stignore` als `SYNC_UID` an.
- HA7 ohne Opt-in: die aufgelöste Konfiguration (synthetische `.env`) gleicht der von `pkg/host-folders/start`.
- Aufräumen: nur das Wegwerfprojekt (`down -v`, Wegwerf-Images), Klon entfernen; kein globales `prune`.

## Zu bestätigen (Fragenkatalog, Annahmen des Root)

1. Ort: Hostordner im Root (`./data`, `./logs`, `./state`) statt `.local/export/` (D580)?
2. Automatik statt Abbruch: Ein falscher Pfad legt still neue, leere Ordner an (D581)?
3. Server: Läuft Docker rootful, und sind `SYNC_UID`/`SYNC_GID` deine Login-IDs (D581 (3))?
4. VPN mit Hostordnern nur zusammen mit der VPN-Vorlage; die Zeile ohne sie entfällt (D582 (3))?
5. Bestand: Lief der Server bisher mit Volumes oder mit `.local/export/`; Umzug oder neu laden?
6. Leseverbot für Agenten: `AGENTS.md` nennt `./data`, `./logs` und `./state` nicht; ergänzen (nur mit dir)?

## Abschluss

- **Auftrag:** oben (Nutzerzitate und Root-Auftrag E8, 2026-11-23).
- **Basis:** `main` 0e5d0c8 (`pkg/host-folders/start`).
- **Umsetzung:** ff3a693 (Vorlagen und Tests); Doku, Entscheidungen und dieser Plan im folgenden Commit.
- **Rot (Tests zuerst, gegen die Vorlagen der Basis):** `tests/test_compose_contract.py` 6 failed, 40 passed: HF1
  (Dienstmenge ohne `initialize-storage`), HF2 (`KeyError: 'initialize-storage'`), HF4 (Kopf ohne `COMPOSE_FILE`-Zeile),
  CS15, OC16 und DS4 (`create_host_path` false). HF3 grün (Wächter).
- **Grün (nach den Vorlagen):** `tests/test_compose_contract.py` 46 passed; mit `test_template_env.py` und
  `test_architecture.py` 152 passed.
- **Abnahme** (worktree-eigene `.venv` aus `uv sync --offline --frozen`, alles im Vordergrund, 2026-11-23):
  - `packages/core/tests`: 3415 passed (2 Warnungen wie zuvor).
  - `services/sync/tests/sources`: 867 passed.
  - übrige `services/sync/tests`: 737 passed.
  - `tests` + `services/calendar-sync/tests`, `services/encode-videos/tests`, `services/util/tests` (die Tests von
    Syncthing und VPN liegen in `tests`): 1333 passed (drei neue Tests).
  - Ohne Befund: `rename_to_english.py check` (0), `check-contracts` (0), `generate_locations.py --check`,
    `git diff --check main...HEAD`.
  - `docker compose --env-file <synthetisch> config --quiet` im Worktree, je Exit 0: ohne Opt-in; Kopie als
    `compose.override.yaml` (danach entfernt); direkt `COMPOSE_FILE=compose.yaml:docs/examples/compose.override.yaml`;
    mit VPN direkt (`…:services/vpn/compose.yaml:docs/examples/compose.vpn.override.yaml`); mit VPN und Kopien beider
    Vorlagen (danach entfernt). Gegenprobe: `COMPOSE_FILE` aus der `--env-file` wirkt (eine fehlende Datei darin endet
    mit Exit 1).
- **Docker-Abnahme** (Belege `.local/agents/scratch/host-folders/accept-run1/`, `bin/` und `out/`): S1–S4 im frischen
  Klon bestanden. Aufbau: zusätzlich zur Vorlage eine Abnahme-Zusatzdatei `accept.yaml` (nur lokal, nicht im
  Repository), die für `sync`, `calendar-sync` und `syncthing` `network_mode: none` setzt (bei `syncthing` zusätzlich
  `networks` und `ports` zurückgesetzt). Gestartet liefen `sync`, `calendar-sync`, `encode-videos` und `syncthing`
  (laut `s1`–`s3-obs.txt` je `network_mode none`, keine Ports), dazu die One-shots; es waren keine Requests an
  Uni-Systeme möglich. S1 Kopie als `compose.override.yaml` (Container angelegt, `initialize-storage` Exit 0, `data`,
  `logs`, `state` je `SYNC_UID:SYNC_GID` mit 0750, kein `.local/export`), S2 zweiter Start: Eigentümer und Modus der
  Wurzeln unverändert; der Gesamtbaum ist **nicht** gleich, denn die Dienste schreiben bei jedem Start Dateien
  (`s2-before-tree.txt` gegen `s2-after-tree.txt`: zusätzlich `logs/validate-env/*`, anderer Inode für
  `state/encoding-service.json`). S3 direkter `COMPOSE_FILE`-Weg wie S1, S4 mit VPN-Vorlage (`validate-env`,
  `initialize-storage`, `vpn-init` Exit 0). S5–S8 nicht in Docker ausgeführt (Root-Entscheidung wegen Kosten); abgedeckt
  durch `services/util/tests/test_initialize_storage.py` und Probe Q3. HA5–HA7 sind damit **nicht in Docker
  abgenommen**.
- **Review-Runde 1** (Codex `gpt-6.1-sol`: freigabefähig; dazu interne Prüfung):
  - HF-R1 (Codex, medium): Zusage „Host-Symlinks werden abgelehnt“ falsch, `lstat` sieht im Container nur das Ziel →
    behoben: spec §6 und `operations.md` nennen Symlinks als nicht abgesichert; keine Codeänderung.
  - IV-K-F1 (medium): VPN ein/aus passt nicht zum direkten `COMPOSE_FILE`-Weg → behoben (Ein- und Ausschalten mit
    Hostordnern in `operations.md` und spec §6.2).
  - IV-K-F2: wie HF-R1. IV-D-F1 (Umzug, `mv -T`), IV-D-F2 (Root-Override bei `COMPOSE_FILE`), IV-D-F4/IV-K-F4 (Gruppe
    `SYNC_GID`, rootless) → in `operations.md`/spec behoben. IV-D-F5/IV-K-F3 (Compose-only §2 Punkt 6) → D581 und
    Vertragsänderungen ergänzt. IV-K-F7 (HA5-Erwartung) → Wortlaut angepasst. IV-K-F8 (§6.1) → Hinweis ersetzt.
  - Zurückgestellt: IV-D-F3 und IV-K-F5 (schärfere Assertions in `test_compose_contract.py`/`test_template_env.py`:
    nur Testhärtung, kein Fehlverhalten), IV-K-F6 (Kopfzeile der VPN-Vorlage: Fall steht schon in der Fehlerbehebung).
- **Review-Runde 2** (Codex `gpt-6.1-sol`): HF-R1 und interne Befunde geschlossen; HF-R2 neu (medium, Doku: Beschreibung
  der Docker-Abnahme ungenau: „Vorher-/Nachher-Baum gleich“, fehlende Zusatzdatei und Dienste) → behoben: Aufbau,
  gestartete Dienste, `network_mode none` und Idempotenz (Wurzeln unverändert, Gesamtbaum nicht gleich) korrekt
  beschrieben; keine Codeänderung.
- **Nutzerentscheidungen:** keine neuen; D580–D582 provisorisch (Annahmen des Root, nachträglich zu bestätigen).
