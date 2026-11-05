# Plan repo-layout: Aufbau je Dienst, uv-Workspace und Name UPB Sync

Status: Entwurf 2026-11-04, Freigabe nach D71 · Umsetzung direkt nach Paket 3 (ops-diagnostics), vor Paket 4
(readability) und vor der Umsetzung des Kalenders (D123) · Grundlage: [decisions.md](../decisions.md) D120–D125
(Nutzer), D129–D134 (Nutzerantworten zu Env-Variablen, F20, F22, F23 und Intent), D126–D128 (Ausformungen
dieses Plans), D13, D39, D40, D57, D59, D65, D75, D77,
[spec.md](../spec.md) §6, §6.1 · Spec-Phase: [repo-layout-spec](repo-layout-spec.md).

**Namensstand:** Pfade und Namen „alt“ stehen so, wie sie auf `main` 0343f95 heißen (gegenüber 525c2e9 nur Doku:
Spec und Plan calendar-sync, D96–D117). Paket 3 fügt Dateien hinzu (§2 B2); Schritt 0 gleicht die Zuordnung danach
ab.

## 1. Ziel und Abgrenzung

**Ziel:** Im Root liegt nur, was dort üblich ist (D120). Jeder Dienst hat einen Ordner unter `services/` mit
eigenem Image, eigener Compose-Datei und eigenem uv-Member; gemeinsamer Code liegt im Kernpaket
`packages/core/` (D122). `docker compose` aus dem Root bedient alle Dienste wie bisher. Das Projekt heißt
UPB Sync (D124); alles, was das Projekt meint, wird umbenannt, auch Compose-Projekt und Volumes (D125).

**Nicht in diesem Paket:**

- Verhaltensänderungen über das hinaus, was neue Pfade und Namen erzwingen. Request-Policy, Ablage-Layout
  unter `data/`, State-Format, Log-Felder (außer dem Präfix der Kompaktzeile), Fehlercodes und Exit-Codes
  bleiben gleich; einzige neue Prüfung ist die auf ein altes Mount-Ziel `/srv/panda` (D131, neuer Code
  `old_mount_path`);
- die neuen Dienste `validate-env` und `calendar-sync`: Sie kommen mit dem Kalenderpaket und erhalten hier nur
  ihren Platz (§12.2);
- Datenmigration der alten Volumes (D125, D130);
- Name des Repository-Verzeichnisses und des Git-Remotes (nur Hinweis in §10.4);
- `panda.examples/` (Ablage des Nutzers, nicht versioniert) und `.local/`.

## 2. Annahmen

**Beobachtung** (Worktree auf 525c2e9 bzw. 0343f95, Proben in `/tmp/rl-probe/`, 2026-11-04; Docker Compose v5.6.1, uv
0.13.6, Buildx v0.38.1, Docker Engine 29.9.2):

- B1 Suite auf 525c2e9: `PYTHONDONTWRITEBYTECODE=1 uv run --offline --no-sync --no-env-file pytest -q -p
  no:cacheprovider` → 2126 passed in 157 s; `pytest --collect-only -q` → 2126 Tests.
- B2 Paket 3 (`feat/ops-diagnostics`, nur gelesen: `git diff --stat main...feat/ops-diagnostics`, 1fe9500,
  nachgeprüft auf 4a0e9ce) ergänzt unter anderem `scripts/build/read_build_commit.py`,
  `src/panda_sync/media/encoder_settings.py`, `src/panda_sync/media/file_class.py` (importiert von
  `media/download.py` und `media/sync.py`), `src/panda_sync/build_info.py`, `tests/test_build_contract.py`,
  `tests/test_read_build_commit.py`, eine Stage `build-info` im `Dockerfile`, die den ganzen Kontext per
  Bind-Mount liest, und in `.dockerignore` die Zulassung von `.git/HEAD`, `.git/refs/`, `.git/packed-refs`.
- B3 Importgraph (AST über `src/` und `scripts/runtime/`, transitiv ab den Einstiegen): `encode-videos` braucht
  direkt nur `media/encoding_service`, `media/video`, `media/mp4info`, `media/download`, `media/encoding`, `run`,
  `net`, `output`, `secret`, `storage`; über `media/__init__.py` (re-exportiert `media.sync.process`) zieht es
  heute zusätzlich `media/sync`, `vimp`, `youtube`, `folders`, `job`. `net/subprocesses`, `media/video` und
  `media/mp4info` braucht nur der Kodierdienst; `cli`, `deadlines`, `sources`, `media/{job,folders,sync,vimp,
  youtube}` nur der Sync. `events` braucht heute nur der Sync, künftig auch der Kalender. `initialize_storage.py`
  importiert nur die Standardbibliothek und hat eine Funktion `main()`.
- B4 Nur der Kodierdienst startet `ffmpeg` (`net/subprocesses.py`, `media/video.py`); `net/ytdlp.py` setzt
  `ffmpeg_location` auf `/nonexistent`. Das Sync-Image braucht `ffmpeg` also nicht.
- B5 uv-Workspace-Probe (virtueller Root ohne `[project]`, Members `packages/*` und `services/*`, Abhängigkeiten
  wie heute, Build-Backend `uv_build`): `uv lock --offline` löst 20 Pakete ohne Netz auf; `uv sync --offline
  --frozen` installiert alle Members und die Gruppe `dev`. Konsolenskripte der Members laufen. Ein Verzeichnis
  unter `services/` mit Dateien, aber ohne `pyproject.toml` übergeht nur `uv sync --frozen`; `uv lock` und
  `uv sync --locked` brechen ab („Workspace member … is missing a `pyproject.toml`“; Review RL-F1, nachgeprobt
  2026-11-04). Deshalb ist jeder Ordner unter `services/` ein Member (§5.1).
- B6 Pytest-Probe: Root-`[tool.pytest.ini_options]` mit `testpaths = ["tests", "packages/*/tests",
  "services/*/tests"]`, `pythonpath = ["tests"]` und `addopts … -p helpers.plugin`: der bisherige Suite-Befehl
  sammelt alle vier Testordner, gleichnamige Testdateien in mehreren Members stören mit `importlib` nicht, und
  die autouse-Fixture aus dem Plugin wirkt in allen Membern, auch bei `pytest services/sync/tests` aus dem Root
  und beim Aufruf im Member-Ordner (Rootdir bleibt der Repository-Root).
- B7 `uv sync --offline --frozen --no-dev --package upb-sync-encode-videos --no-editable` installiert nur Kern,
  Member und deren Abhängigkeiten (kein `pyyaml`); das gelingt auch in einem Kontext, der nur Root-`pyproject.toml`,
  `uv.lock`, `packages/core/` und den eigenen Dienstordner enthält. `--no-install-workspace` gelingt mit nur den
  `pyproject.toml`-Dateien (Schicht der Abhängigkeiten).
- B8 BuildKit wertet eine `<Dockerfile>.dockerignore` neben dem Dockerfile vor der Root-`.dockerignore` aus,
  auch über `docker compose build` (Probe: Root-Kontext, `services/a/Dockerfile.dockerignore`; zugelassene
  Dateien kommen an, `COPY .env` scheitert mit „not found“). Probe-Image danach entfernt.
- B9 Compose-Probe (Root `compose.yaml` mit `name: upb-sync` und `include:` von drei Dienstdateien, jede mit
  eigenen Deklarationen für `volumes`, `configs`, `secrets`, zwei davon mit `include: ../util/compose.yaml`):
  `docker compose config` gelingt; doppelte gleiche Volume-Deklarationen und das doppelte Einbinden derselben
  Datei erzeugen keinen Konflikt; Volumes heißen `upb-sync_data`, `upb-sync_submissions`, `upb-sync_logs`,
  `upb-sync_state`; Secret `file: ../../.env` und Config `file: ./config/deadline-rules.yaml` lösen relativ zur
  Dienstdatei auf; Buildkontext `../..` ist der Root. Werte aus der Root-`.env` (synthetisch `SYNC_UID=4242`)
  wirken in den eingebundenen Dateien.
- B10 Vergleich alt ↔ neu (normalisiert: Containerpfad, Volume-Präfix): gleiche Dienstnamen, gleiche
  Volume-Schlüssel, je Dienst gleiche Werte für `read_only`, `network_mode`, `cap_drop`, `cap_add`,
  `security_opt`, `user`, `init`, `restart`, `depends_on`, `tmpfs`, `pull_policy`, Volumes, Secrets, Configs.
- B11 Eine Dienstdatei allein (`-f services/sync/compose.yaml`, aus dem Root oder dem Dienstordner): Projektname
  `upb-sync` und Volumes stimmen, aber Compose liest die Root-`.env` dann nicht für die Interpolation
  (`SYNC_UID` fiel auf 1000 zurück). Mit `--env-file .env` (bzw. `../../.env`) stimmt sie. `--project-directory .`
  bricht die relativen Pfade der Dienstdatei.
- B12 Ein Root-`compose.override.yaml` wird mit dem `include:`-Root weiter automatisch geladen; seine relativen
  Bind-Quellen lösen relativ zum Root auf. Mit den Zielen `/srv/panda/…` einer Kopie von `compose.bind.yaml`
  kommen die Binds neben die neuen Volumes unter `/srv/upb-sync/…` (Sync arbeitet dann still auf leeren
  Volumes); mit angepassten Zielen ersetzen sie die Volumes.
- B13 Alte Namen aus den aktuellen Compose-Dateien (Kopie mit `template.env` als `.env` in einem Ordner
  `panda`, `docker compose config`): Projekt `panda` (aus dem Verzeichnisnamen, kein `name:`), Volumes
  `panda_data`, `panda_logs`, `panda_state`, `panda_submissions`, Secret `panda_uni_credentials`, Config
  `panda_deadline_rules`, Image `panda-sync:local`.
- B14 Root-Beobachtung (Plan calendar-sync §3a, 2026-11-04, nur Volume-Angaben gelesen): Das
  `compose.override.yaml` des Nutzers entspricht `compose.bind.yaml` und bindet für `sync` und `encode-videos`
  Hostverzeichnisse unter `.local/export/` ein.
- B15 Tests mit festen Repository-Pfaden: `tests/test_architecture.py` (`src/panda_sync`),
  `test_project_scripts.py` (Root-`pyproject.toml`), `test_compose_contract.py` (`compose.yaml`,
  `compose.bind.yaml`), `test_initialize_storage.py`, `test_start_sync.py`, `test_live_check.py`,
  `sources/panda/test_run_panda.py` (`scripts/runtime/…`), `deadlines/test_calculation.py`,
  `deadlines/test_rule_file.py`, `sources/test_uni_web_source.py`, `sources/test_end_to_end_d.py`
  (`config/deadline-rules.yaml`), `net/test_ytdlp.py` (`uv.lock`), `net/test_policy_rules.py`,
  `test_contract_docs.py` (`docs/`), `sources/panda/test_fixtures_clean.py` (`.githooks/pre-commit`),
  `test_english_contracts.py` und `test_rename_to_english.py` (`scripts/dev/`), nach Paket 3 zusätzlich
  `test_build_contract.py` (`Dockerfile`, `.dockerignore`). Viele weitere lesen Fixtures über
  `Path(__file__).parents[n]`.
- B16 Die Codemod-Tabellen tragen feste Pfade: `english_names.toml` `[scope]` (`src`, `tests`, `scripts`,
  `first_party = ["panda_sync", …]`, `path_prefixes`), `english_contracts.toml` `[scope]` (Python-Ordner, Textliste
  mit `compose.yaml`, `compose.bind.yaml`, `Dockerfile`; `log_reader_files`) und 45 `[[keep]]`-Einträge mit
  `file = "…"`. `test_repository_has_no_old_contract_names` prüft das Repository mit diesen Tabellen.
  `apply` benennt Pfade nur im selben Ordner um (`old path = new basename`), verschiebt also nicht zwischen
  Ordnern.

**Vermutung:**

- V1 Der Compose-Client des Nutzer-Servers ist v5.6.1 oder neuer (spec §6 „geprüfte Basis v5.6.1“).
- V2 Die `.env` des Nutzers setzt weder `COMPOSE_PROJECT_NAME` noch `COMPOSE_FILE` (Vorlage: beide nicht
  gesetzt, `COMPOSE_FILE` nur auskommentiert). Sonst gilt §10.1 Schritt 3.

## 3. Der Root

Im Root liegen nur Dateien, die dort nach Konvention von Git, Docker Compose, uv, Python, Claude/Codex und
dieses Repositories stehen. Als Test geprüft (RL7): die versionierten Einträge der obersten Ebene sind genau
diese Menge.

| Eintrag | Warum im Root |
|---|---|
| `README.md`, `AGENTS.md`, `CLAUDE.md` | Einstieg für Menschen und Agenten |
| `.gitignore`, `.githooks/` | Git; `core.hooksPath` zeigt auf `.githooks` |
| `.claude/` | Claude-Code-Projektordner (Hooks, Skills) |
| `.python-version`, `pyproject.toml`, `uv.lock` | uv-Workspace-Root (virtuell, ein Lockfile, D122) |
| `compose.yaml` | Compose-Standarddatei; nur `name:` und `include:` |
| `template.env` | Vorlage der `.env`, die Compose im Root erwartet (D57) |
| `.dockerignore` | sichere Vorgabe `*` für Builds ohne eigene Ignore-Datei (§6.3) |
| `docs/` | Intent, Spec, Pläne, Entscheidungen; neu `docs/examples/` |
| `packages/` | Kernpaket `core` |
| `services/` | ein Ordner je Image |
| `scripts/` | repositoryweite Automation: `dev/` (Codemods), `build/` (Build-Hilfen für mehrere Images) |
| `tests/` | übergreifende Tests, gemeinsame Testhilfen und Fixtures (§8) |

Lokal und ignoriert, nicht Teil der Liste: `.env`, `compose.override.yaml` (neu in `.gitignore`, §7.4), `.venv/`,
`.local/`, `panda.examples/`.

Wohin der Rest geht:

| Alt | Neu | Grund |
|---|---|---|
| `Dockerfile` | `services/sync/Dockerfile` (`git mv`); neue Dockerfiles für `encode-videos`, `util` | je Dienst ein Image (D121) |
| `config/deadline-rules.yaml` | `services/sync/config/deadline-rules.yaml` | nur der Sync liest sie |
| `scripts/runtime/start_sync.py`, `live_check.py` | `services/sync/scripts/` | laufen nur im Sync-Image |
| `scripts/runtime/initialize_storage.py` | `services/util/src/upb_sync_util/initialize_storage.py` | Member des Util-Image (§5.2) |
| `scripts/build/install_ffmpeg.sh` | `services/encode-videos/scripts/` | nur der Kodierdienst braucht `ffmpeg` |
| `scripts/build/read_build_commit.py` (Paket 3) | bleibt | Build-Kennung (D65) in zwei Images |
| `compose.bind.yaml` | `docs/examples/compose.override.yaml` | Kopiervorlage des Compose-Overrides (§7.4) |
| `src/panda_sync/…` | `packages/core/src/…`, `services/*/src/…` | §5.3 |
| `tests/…` | bleibt oder `packages/core/tests/`, `services/*/tests/` | §8 |

## 4. Zielbaum

```
/  README.md AGENTS.md CLAUDE.md .gitignore .dockerignore .python-version
   pyproject.toml uv.lock compose.yaml template.env
   .githooks/ .claude/ docs/ (examples/compose.override.yaml) scripts/{dev,build}/ tests/
   packages/core/            pyproject.toml  src/upb_sync_core/  tests/
   services/sync/            Dockerfile Dockerfile.dockerignore compose.yaml pyproject.toml
                             src/upb_sync/  scripts/  config/  tests/
   services/encode-videos/   Dockerfile Dockerfile.dockerignore compose.yaml pyproject.toml
                             src/upb_sync_encode_videos/  scripts/  tests/
   services/util/            Dockerfile Dockerfile.dockerignore compose.yaml pyproject.toml
                             src/upb_sync_util/  tests/
```

Mit dem Kalenderpaket kommen `services/calendar-sync/` und in `services/util/` der Dienst `validate-env` dazu
(§12.2).

## 5. uv-Workspace (D122, D126)

### 5.1 Root

```toml
[tool.uv.workspace]
members = ["packages/*", "services/*"]

[dependency-groups]
dev = ["pytest==9.1.1"]

[tool.pytest.ini_options]
testpaths = ["tests", "packages/*/tests", "services/*/tests"]
addopts = "-p no:cacheprovider --import-mode=importlib -p helpers.plugin"
pythonpath = ["tests"]
```

Kein `[project]` im Root (virtueller Workspace, B5). Jeder Ordner unter `packages/` und `services/` ist ein
Member mit `pyproject.toml`, auch `services/util/`; sonst brechen `uv lock` und `uv sync --locked` ab (B5). Die
Alternative `exclude = ["services/util"]` hätte das auch gelöst, aber `initialize-storage` ist Python-Code mit
Tests und `validate-env` braucht später den Kern: Als Member hat das Util-Image denselben Aufbau, dieselbe
Testablage und dieselben Konsolenskripte wie die anderen, und `validate-env` kommt ohne Umbau dazu.

### 5.2 Members

| Member | Ordner | Import | Abhängigkeiten | Konsolenskripte |
|---|---|---|---|---|
| `upb-sync-core` | `packages/core` | `upb_sync_core` | `beautifulsoup4`, `httpx`, `yt-dlp` (Versionen wie heute) | keine |
| `upb-sync` | `services/sync` | `upb_sync` | `upb-sync-core`, `pyyaml` | `upb-sync = "upb_sync.cli:main"` |
| `upb-sync-encode-videos` | `services/encode-videos` | `upb_sync_encode_videos` | `upb-sync-core` | `encode-videos = "upb_sync_encode_videos.encoding_service:main"` |
| `upb-sync-util` | `services/util` | `upb_sync_util` | keine (mit `validate-env` dann `upb-sync-core`) | `initialize-storage = "upb_sync_util.initialize_storage:main"` |

Alle mit `version = "0.1.0"`, `requires-python = "==3.14.*"`, Build-Backend wie heute (`uv_build>=0.13.6,<0.14`),
`[tool.uv.sources] upb-sync-core = { workspace = true }` in den Dienst-Membern. Die Paketversion der
Build-Kennung (D65, Paket 3 `build_info.version()`) liest `upb-sync-core`; alle Members tragen dieselbe Version.

Die Einstiege `upb-sync-start` und `upb-sync-live-check` bleiben Skriptdateien, die das Dockerfile nach
`/usr/local/bin/` kopiert (wie heute `panda-start`, `panda-live-check`). `initialize-storage` wird ein
Konsolenskript des Members `upb-sync-util` (Modul `initialize_storage.py` mit unverändertem `main()`; nur der
Aufrufweg ändert sich, Befehl und Verhalten bleiben).

### 5.3 Zuordnung der Module

Regel (D126): Ein Modul liegt im Member des einzigen Dienstes, der es braucht. Im Kern liegen die Pakete der
Vorgabe D122 (`events`, `net`, `output`, `secret`, `storage`) ganz sowie jedes Modul, das zwei Dienste brauchen.
Der Kern importiert nie aus einem Dienst-Member, ein Dienst-Member nie aus einem anderen (RL2).

| Alt (`src/panda_sync/…`) | Neu |
|---|---|
| `__init__.py` | `packages/core/src/upb_sync_core/__init__.py` |
| `events/`, `net/`, `output/`, `secret/`, `storage/`, `run.py` | `packages/core/src/upb_sync_core/…` |
| `media/download.py`, `media/encoding.py` | `packages/core/src/upb_sync_core/media/`; dazu ein neues `__init__.py` nur mit Docstring |
| `media/__init__.py`, `media/job.py`, `folders.py`, `sync.py`, `vimp.py`, `youtube.py` | `services/sync/src/upb_sync/media/` |
| `cli.py`, `deadlines/`, `sources/` | `services/sync/src/upb_sync/`; dazu ein neues `__init__.py` |
| `media/encoding_service.py`, `video.py`, `mp4info.py` | `services/encode-videos/src/upb_sync_encode_videos/`; dazu ein neues `__init__.py` |
| Paket 3: `build_info.py` | Kern (Sync und Kodierdienst) |
| Paket 3: `media/file_class.py` | `packages/core/src/upb_sync_core/media/` (importiert von `media/download.py` im Kern und `media/sync.py`) |
| Paket 3: `media/encoder_settings.py` | nach der Regel in Schritt 0 (erwartet: Kodierdienst) |

Nur Importe ändern sich; kein Modul wird inhaltlich umgebaut. `media/__init__.py` des Sync re-exportiert
weiter `Kind`, `MediaLink`, `MediaResult`, `process` und `encoding_state` (Letzteres aus dem Kern). Die
Architekturregeln (Netz nur `net/transport.py`, Unterprozesse nur `net/subprocesses.py`, `print` nur `cli.py`,
Schreiben nur `storage/` und `output/log.py`) bleiben und gelten über alle Members.

### 5.4 Prüfung

- `uv lock --offline` erzeugt das neue `uv.lock`; danach `uv lock --offline --check` → 0.
- Im neuen Worktree: `uv sync --offline --frozen` installiert alle Members und `dev` (B5). Fehlt im uv-Cache ein
  Paket, ist das ein Befund mit Optionen an den Root (kein Netzabruf).

## 6. Images (D121, D127)

### 6.1 Übersicht

| Image | Dockerfile | Inhalt | Dienste |
|---|---|---|---|
| `upb-sync:local` | `services/sync/Dockerfile` (aus dem alten `Dockerfile`) | Python, venv mit Kern und `upb-sync`, `upb-sync-start`, `upb-sync-live-check`, Build-Kennung; **ohne `ffmpeg`** (B4) | `sync` |
| `upb-sync-encode-videos:local` | `services/encode-videos/Dockerfile` | Python, venv mit Kern und `upb-sync-encode-videos`, `ffmpeg` in fester Version, Build-Kennung | `encode-videos` |
| `upb-sync-util:local` | `services/util/Dockerfile` | Python, venv mit `upb-sync-util` (`initialize-storage`, nur Standardbibliothek); mit dem Kalenderpaket zusätzlich Kern und `validate-env`; ohne Build-Kennung | `initialize-storage`, später `validate-env` |

Basisimages, Digests, `FFMPEG_VERSION`, uv-Version und Stages bleiben wie heute; Nutzer `upb-sync` mit
UID/GID 1000 (bisher `panda`), `WORKDIR` und `ENV` folgen dem Containerpfad `/srv/upb-sync` (D131).

**Util-Image (D121, D127):** Vorbild fox `init/` (gelesen 2026-11-04): ein Image für mehrere kleine Aufgaben,
damit nicht jede Änderung ein neues Dockerfile braucht. Übernommen wird nur die Idee „ein Image, mehrere
Hilfsjobs“: Einstieg ist je Dienst ein fester Befehl über `entrypoint:` in Compose, kein Dispatcher-Skript (fox
`entrypoint.sh`), weil es nur zwei feste Befehle gibt. Ins Util-Image gehört ein Dienst nur, wenn er netzlos und
One-shot ist und außer Python und Kern nichts braucht. Das trifft auf `initialize-storage` und `validate-env` zu,
nicht auf `sync` (Netz, `pyyaml`, Sources), `encode-videos` (`ffmpeg`, dauerhaft) oder `calendar-sync`
(Netz, dauerhaft). Nebeneffekt: Der root-Job `initialize-storage` läuft nicht mehr im großen Sync-Image.

### 6.2 Aufbau eines Dienst-Dockerfiles (alle drei; `build-info` nur Sync und Kodierdienst)

```
FROM ${UV_IMAGE} AS uv
FROM ${PYTHON_IMAGE} AS dependencies
  RUN --mount=bind pyproject.toml, uv.lock, packages/core/pyproject.toml, services/<d>/pyproject.toml
      uv sync --frozen --no-dev --no-install-workspace --package <member>
FROM dependencies AS builder
  COPY pyproject.toml uv.lock /app/ ; COPY packages/core/ /app/packages/core/ ; COPY services/<d>/ … (pyproject, src)
  uv sync --frozen --no-dev --no-editable --package <member>
FROM ${PYTHON_IMAGE} AS build-info            # Paket 3, unverändert
FROM ${PYTHON_IMAGE} AS runtime               # nur encode-videos: install_ffmpeg.sh
```

`readme` entfällt in den Member-`pyproject.toml`; `README.md` gelangt nicht mehr in den Buildkontext.

### 6.3 Buildkontext und Ignore-Dateien

Kontext ist immer der Repository-Root (`build.context: ../..` in der Dienstdatei), weil die Build-Kennung `.git`
im Kontext braucht (D65) und Kern und Lockfile im Root liegen. Je Dockerfile eine `Dockerfile.dockerignore` im
selben Ordner (B8), Aufbau wie die heutige `.dockerignore`:

```
*
!pyproject.toml
!uv.lock
!packages/core/
!services/<d>/
!scripts/build/read_build_commit.py      # nur Sync und Kodierdienst
!.git/HEAD
!.git/refs/
!.git/packed-refs
**/__pycache__
**/*.env*
**/.env*
```

Die Root-`.dockerignore` enthält nur `*` mit Kommentar; ein Build ohne eigene Ignore-Datei bekommt damit nichts.
`additional_contexts` sind nicht nötig. Die Tests aus Paket 3 (`test_build_contract.py`, OD8) gelten je
Dockerfile mit eigener Ignore-Datei.

## 7. Compose (D120, D127)

### 7.1 Root

```yaml
# UPB Sync: Sync als One-shot-Job, Kodierdienst dauerhaft; je Dienst eine Datei unter services/.
name: upb-sync
include:
  - services/util/compose.yaml
  - services/sync/compose.yaml
  - services/encode-videos/compose.yaml
```

Bedienung unverändert: `docker compose up -d`, `docker compose run --rm sync`, `docker compose up -d
encode-videos`, `docker compose logs …`. Dienstnamen bleiben `initialize-storage`, `sync`, `encode-videos`.

### 7.2 Dienstdateien

- Jede Datei trägt `name: upb-sync`, damit sie auch allein dasselbe Projekt und dieselben Volumes ergibt (B11);
  beim Einbinden wird der Name übergangen (B9).
- Jede Datei deklariert genau die Volumes (`data`, `submissions`, `logs`, `state`), Configs und Secrets, die sie
  nutzt. Gleiche Deklarationen in mehreren Dateien sind konfliktfrei (B9).
- `services/sync/compose.yaml` und `services/encode-videos/compose.yaml` binden `../util/compose.yaml` ein, weil
  beide `depends_on: initialize-storage` haben. Das doppelte Einbinden über den Root ist konfliktfrei (B9).
- Die Sicherheitswerte stehen je Dienst ausgeschrieben (`init`, `restart`, `read_only`, `cap_drop`,
  `security_opt`, `user`, `network_mode`, `cap_add`, `tmpfs`), statt über einen YAML-Anker, der nicht über
  Dateien reicht. Werte gleich wie heute (B10, RL6).
- Secret `uni_credentials: file: ../../.env` (die Root-`.env`, D57); Config `deadline_rules: file:
  ./config/deadline-rules.yaml`. Environment je Dienst unverändert.
- `image:` nach §6.1, `build.context: ../..`, `build.dockerfile: services/<d>/Dockerfile`, `pull_policy: build`.

### 7.3 Eine Dienstdatei allein

**Betrieb nur aus dem Root** (`docker compose …` ohne `-f`). Eine Dienstdatei allein ist für Entwicklung und
Ansicht (`config`, `build`, Fehlersuche an einem Dienst):
`docker compose --env-file .env -f services/<dienst>/compose.yaml <befehl>`. Ohne `--env-file` liest Compose
die Root-`.env` nicht für die Interpolation (B11). Mit `-f` lädt Compose auch das Root-`compose.override.yaml`
nicht (Review RL-F4): Bei einem Deployment mit Bind-Mounts liefe ein so gestarteter Dienst gegen die leeren
benannten Volumes. Wer das Override braucht, gibt es ausdrücklich mit an:
`docker compose --env-file .env -f services/<dienst>/compose.yaml -f compose.override.yaml <befehl>`. Das
README nennt beides mit einer Warnung (RL11). `services/util/compose.yaml` allein startet nur
`initialize-storage`.

### 7.4 Override für Hostbestände

`compose.bind.yaml` wird mit `git mv` zu `docs/examples/compose.override.yaml` (Ziele `/srv/upb-sync/…`, D131). Opt-in: die
Datei als `compose.override.yaml` in den Root kopieren; Compose lädt sie automatisch (B12). Das ersetzt die
auskommentierte `COMPOSE_FILE`-Zeile in `template.env`, die durch einen Kommentar mit diesem Weg ersetzt wird.
`/compose.override.yaml` kommt in `.gitignore`.

## 8. Tests

- **Ort:** Ein Test liegt im Member, dessen Code er prüft, wenn er nur dessen Code und den Kern braucht
  (`packages/core/tests/`, `services/<d>/tests/`). Übergreifend unter `tests/` bleiben: Architektur, Verträge
  (Compose, Build, Doku, Namen), Codemod-Tests, Fixture-Prüfungen und Tests, die Sync und Kodierdienst zusammen
  laufen lassen (z. B. `media/test_two_stage.py`, `test_sync.py`, `test_review_regressions.py`). Die Zuordnung je
  Datei erzeugt Schritt 1 aus den Importen (B3) und hält sie im Abschluss fest.
- **Gemeinsame Hilfen:** `tests/helpers/` bleibt (Import `helpers.…` über `pythonpath`). `tests/conftest.py`
  wird `tests/helpers/plugin.py` (`git mv`) und wirkt über `-p helpers.plugin` in allen Members (B6): Netzsperre
  und Bereinigung der Operator-Variablen gelten damit überall. Fixtures aus Unterordner-`conftest.py`, die nach
  der Aufteilung mehrere Members brauchen, wandern in das Plugin.
- **Fixtures:** Sie ziehen mit ihrem einzigen Verbraucher um; mehrfach genutzte bleiben unter `tests/fixtures/`.
  Pfade werden über eine Konstante in `helpers` gebildet statt über `parents[n]`.
- **Befehl:** unverändert aus dem Root
  `PYTHONDONTWRITEBYTECODE=1 uv run --offline --no-sync --no-env-file pytest -q -p no:cacheprovider`; ein Member
  allein mit Pfad, z. B. `… pytest -q services/sync/tests`.

## 9. Umbenennung UPB Sync (D124, D125, D128)

### 9.1 Entschieden (Projektbedeutung)

| Alt | Neu |
|---|---|
| Compose-Projekt `panda` (Verzeichnisname) | `name: upb-sync` |
| Volumes `panda_data`, `panda_submissions`, `panda_logs`, `panda_state` | `upb-sync_data`, `upb-sync_submissions`, `upb-sync_logs`, `upb-sync_state` |
| Secret/Config `panda_uni_credentials`, `panda_deadline_rules` | `upb-sync_uni_credentials`, `upb-sync_deadline_rules` (von Compose abgeleitet) |
| Image `panda-sync:local` | `upb-sync:local`, `upb-sync-encode-videos:local`, `upb-sync-util:local` |
| Distribution `panda-sync`, Paket `panda_sync` | §5.2 |
| Befehl `panda-sync` | `upb-sync` |
| Befehl `panda-start` | `upb-sync-start` |
| Befehl `panda-live-check` | `upb-sync-live-check` |
| `initialize-storage`, `encode-videos` | bleiben |
| Image-Nutzer und -Gruppe `panda` (1000:1000) | `upb-sync` (1000:1000) |
| Containerpfad `/srv/panda/…` | `/srv/upb-sync/…` (§9.3, D131) |
| Env-Variablen mit Projektpräfix | §9.2 (D129, D133) |
| Kompaktzeile `[panda-sync][…]` (spec §7.3) | `[upb-sync][…]` |
| `/usr/local/share/panda-sync/build-commit` (Paket 3) | `/usr/local/share/upb-sync/build-commit` |
| interne Bezeichner mit Projektbedeutung: `PandaYoutubeDL`, `_panda_logger` | `UpbSyncYoutubeDL`, `_upb_sync_logger` |
| Werte des Log-Felds `location` (`modul:funktion`, aus `__name__` abgeleitet oder als festes Literal im Code, in einfachen und doppelten Anführungszeichen; Schritt 0 und 4a finden alle Literale mit `git grep -nE 'location=.panda_sync\.'`, die Liste entsteht dort, nicht hier) | ändern sich mit den Paketnamen, z. B. `upb_sync.cli:main`, `upb_sync_core.net.client:…`, `upb_sync_encode_videos.encoding_service:…`; Feldname und Format (spec §7.3) bleiben; alte Logs behalten ihre Werte |
| memfd-Name `panda-ffmpeg` (`net/subprocesses.py`) | `upb-sync-ffmpeg` |
| Audit-Ereignis `panda_sync.sperre_probe` (`net/ytdlp.py`, Test-Sonde) | `upb_sync_core.lock_probe`: Präfix folgt dem Paket, „sperre“ nach dem Glossar `english_words.toml` (`sperre = "lock"`) |
| Titel und Prosa mit Projektbedeutung: README `# panda-sync`, AGENTS.md `# panda — …`, Docstrings („panda-sync: one-way mirror …“), `description` | „UPB Sync“ bzw. `upb-sync` |

**Bleibt (System PANDA):** Quellname `panda` (CLI, Log-Feld `source`, `.env`-Wert), Hosts
`panda.uni-paderborn.de`, Regel-IDs, Bereiche `panda:…`, `sources/panda/`, `events/panda.py`, `PandaSource`,
`PandaError`, `Subsource.PANDA_*`, `HOST_PANDA`, `_PANDA_RULES`, `write_panda`, Fixtures `tests/fixtures/panda/`,
`helpers/panda_routes.py`, Prosa über das System. `panda.examples/` und `.local/` sind nicht Teil des Repositories.
Hash-Domänen bleiben (D76). Historische Doku (`decisions.md`, abgeschlossene Pläne) bleibt unverändert.

### 9.2 Env-Variablen (D129, D133)

| Alt | Neu | in `.env` | Grundlage |
|---|---|---|---|
| `PANDA_SOURCE` | `SYNC_SOURCE` | ja | D129 (Nutzer) |
| `PANDA_DRY_RUN` | `SYNC_DRY_RUN` | ja | D129 (Nutzer) |
| `PANDA_VIDEO_MAX_MIB` | `VIDEO_MAX_MIB` (neben `VIDEO_PRESET`, `VIDEO_THREADS`) | ja | D129 (Nutzer) |
| `PANDA_COURSE` | bleibt (PANDA-Kurs-ID, System) | ja | D129 (Nutzer) |
| `PANDA_ROOT` | `SYNC_ROOT` | nein (Dockerfile) | D133 (Nutzer) |
| `PANDA_RUN_ID` | `SYNC_RUN_ID` | nein (`upb-sync-live-check`) | D133 (Nutzer) |
| `PANDA_CREDENTIALS_FILE`, `PANDA_CREDENTIALS_FORMAT` | `SYNC_CREDENTIALS_FILE`, `SYNC_CREDENTIALS_FORMAT` | nein (CLI, Compose) | D133 (Nutzer) |
| die zwei alten Auswahlvariablen aus D77 | bleiben bis D88 | nein | D77 |
| `IMT_USER`, `IMT_PASS`, `SYNC_UID`, `SYNC_GID`, `VIDEO_PRESET`, `VIDEO_THREADS` | bleiben | ja | kein Projektname |

Werte, Standards und Prüfregeln bleiben gleich; `VIDEO_MAX_MIB` erhalten wie bisher Sync und Kodierdienst.
`template.env` nennt nur die neuen Namen. Der Nutzer ändert seine `.env` einmal im Umstieg (§10.1).

**Alte Namen werden weder gelesen noch erkannt (D68, D133):** Compose reicht sie nicht mehr durch, der Code
kennt sie nicht; es gibt keine Prüfung und keinen neuen Exit-Code. Ein in der `.env` verbliebener alter Name ist
wirkungslos, es gilt der Standard des neuen Namens: `PANDA_SOURCE` → alle Quellen (ein Pilot würde Gesamtlauf),
`PANDA_DRY_RUN=true` → schreibender Lauf, `PANDA_VIDEO_MAX_MIB` → 2048. Vom Nutzer so gewählt („Rename yes, no
check“); der Umstieg (§10.1 Schritt 3) und `template.env` nennen die neuen Namen.

**D77 bleibt unverändert:** Die Erkennung der zwei alten Auswahlvariablen aus Paket 2b (Exit 4 `env_renamed`) ist
eine eigene Entscheidung und kein Widerspruch zu D133; sie entfällt wie geplant mit D88 in Paket 4. Nach diesem
Paket ist sie allerdings uneinheitlich: Die älteren Namen aus 2b werden erkannt, die Namen aus D129 nicht. Dieser
Plan entfernt sie nicht; der Root kann den Rückbau nach D88 vorziehen, wenn er die Uneinheitlichkeit nicht will.

Hinweis: Der Nutzer fragte, ob `example.env` oder `.env.example` besser wäre als `template.env`, und nahm die
Empfehlung an, `template.env` zu behalten („kk“; keine Entscheidung, nur Hinweis).

### 9.3 Containerpfad (D131)

`/srv/panda/{data,submissions,logs,state,config}` → `/srv/upb-sync/{…}` in Images (`WORKDIR`, `SYNC_ROOT`,
`initialize-storage`), Compose-Dateien und `docs/examples/compose.override.yaml`. Ein eigenes Override mit alten
Zielen bände still neben die neuen Volumes ein (B12). Deshalb:

- **Prüfung:** `upb-sync` (CLI, damit auch `upb-sync-start` und der Kindlauf von `upb-sync-live-check`) und
  `encode-videos` prüfen beim Start nach dem Einlesen der Argumente (`--help` bleibt verfügbar) und vor
  Ablagesperre, Log und Requests, ob `/srv/panda` im Container existiert.
  Wenn ja: Exit 4 mit neuem Fehlercode `old_mount_path` (Gruppe „Lauf und Aufruf“), eine Zeile auf stderr ohne
  Pfadinhalt; der Kodierdienst erscheint dann als `Restarting` wie bei ungültigen Werten. Die Images legen
  `/srv/panda` nicht an, er entsteht nur durch ein altes Mount-Ziel. `initialize-storage` sieht kein Override
  und prüft nicht.
- **Vorlage und Umstieg:** `docs/examples/compose.override.yaml` nennt die neuen Ziele; §10.1 Schritt 4.
- Der Pfad steht als Konstante im Code, Tests setzen sie auf ein `tmp_path`-Verzeichnis (RL13).
- spec §7.3: `old_mount_path` kommt mit der Umsetzung in den Fehlerkatalog (EC4 vergleicht Katalog und Code).

## 10. Umstieg für den Operator

### 10.1 Reihenfolge (README-Abschnitt „Umstieg auf UPB Sync“)

1. Im alten Stand `docker compose down` (ohne `-v`): stoppt den dauerhaft laufenden alten Kodierdienst des
   Projekts `panda`. Sonst liefen zwei Kodierdienste auf denselben Bind-Verzeichnissen. Nachträglich geht auch
   `docker compose -p panda down`.
2. `git pull`.
3. `.env`: `PANDA_SOURCE` → `SYNC_SOURCE`, `PANDA_DRY_RUN` → `SYNC_DRY_RUN`, `PANDA_VIDEO_MAX_MIB` →
   `VIDEO_MAX_MIB` (D129); `PANDA_COURSE` bleibt. Ein vergessener alter Name wird still ignoriert (D133).
   `COMPOSE_PROJECT_NAME` darf nicht gesetzt sein (V2).
4. Eigenes `compose.override.yaml`: Ziele `/srv/panda/` → `/srv/upb-sync/` (D131), z. B.
   `sed -i 's#/srv/panda/#/srv/upb-sync/#' compose.override.yaml`, oder die Vorlage
   `docs/examples/compose.override.yaml` neu kopieren. Vergessen → `sync` und `encode-videos` enden mit Exit 4
   `old_mount_path`.
5. `docker compose up -d`: baut drei Images, legt `upb-sync_*` an, `initialize-storage` richtet sie ein.
6. Alte Volumes und das alte Image nach §10.3 aufräumen.

### 10.2 Folgen

- Deployment mit Bind-Mounts (Nutzer, B14): `data/`, `submissions/`, `logs/`, `state/` liegen weiter in den
  Hostverzeichnissen; nichts geht verloren, die Kodierwarteschlange bleibt. Die neuen Volumes nutzt nur
  `initialize-storage`. Die alten `panda_*` enthalten dann nur dessen leere Wurzeln.
- Deployment mit benannten Volumes: Die neuen Volumes sind leer, die alten werden nie gelesen (D125). Der nächste
  Sync lädt alles neu, was PANDA, PAUL und Uni-Web noch zeigen. Verloren nach dem Aufräumen: eigene Abgaben unter
  `submissions/` (D13; nach der Bewertung nicht mehr abrufbar, D39), schon exportierte Bewertungen, Feedback und
  Reviews, die PANDA nicht mehr zeigt (D40), Kurse älterer Semester mit Behalten-bis (D4), die
  Kodierwarteschlange samt Rohfassungen (der nächste Sync lädt und reiht neu ein) und alte Logs (ohnehin nicht
  mehr ausgewertet, D78). Das hebt D13 und D40 für den Inhalt der alten Volumes auf: **vom Nutzer akzeptiertes
  Risiko** (D130, „Just delete“); es gibt keine Prüfung und keinen Kopierschritt.
- Syncthing und andere Consumer: unverändert bei Bind-Mounts; bei Volumes zeigen sie den neuen, zunächst leeren
  Stand.

### 10.3 Aufräumbefehle (nur der Nutzer führt sie aus)

Namen aus den aktuellen Compose-Dateien (B13); sie gelten für einen Checkout im Verzeichnis `panda` ohne
`COMPOSE_PROJECT_NAME`. Zuerst ansehen:

```
docker volume ls --filter label=com.docker.compose.project=panda
```

Aufräumen (D130, ohne Prüfung und Kopie):

```
docker volume rm panda_data panda_logs panda_state panda_submissions
docker image rm panda-sync:local
```

Ein Volume unter dem alten Abgabenamen aus der Zeit vor Paket 2b (english-contracts §5) steht in keiner aktuellen
Compose-Datei und deshalb nicht im Befehl; zeigt die Liste es, entscheidet der Nutzer selbst.

### 10.4 Nicht Teil dieses Pakets

Verzeichnisname des Checkouts (`panda`) und Remote-Name bleiben; der Projektname hängt seit `name:` nicht mehr am
Verzeichnis. Eine spätere Umbenennung ändert an Compose nichts.

## 11. Umzug im Repository

- **Verschieben nur mit `git mv`**, Inhalt im selben Commit nur so weit geändert, wie Importe und Pfade es
  verlangen, damit Git jede Datei als Umbenennung erkennt (RL9).
- **Importe:** `panda_sync.<x>` → Ziel nach §5.3. Der Codemod `scripts/dev/rename_to_english.py apply` verschiebt
  nicht zwischen Ordnern (B16). Schritt 1 prüft auf einer Wegwerfkopie, ob `apply` mit einer eigenen Tabelle die
  Importe nach den `git mv` umschreibt; sonst ein kleines, tabellengetriebenes Einmalskript unter `scripts/dev/`
  mit Test. Die Tabelle heißt in beiden Fällen `scripts/dev/workspace_moves.toml` (Ausnahme in RL8). Abnahme in
  beiden Fällen über RL8.
- **Codemod-Tabellen** (B16), im selben Commit wie der Umzug, sonst wird `check-contracts` rot:
  `english_names.toml` `[scope]` (`python`, `module_roots`, `first_party`, `path_prefixes`),
  `english_contracts.toml` `[scope]` (`python`, `text` mit `compose.yaml`, `services/*/compose.yaml`,
  `docs/examples/compose.override.yaml`, `services/*/Dockerfile`; `log_reader_files`) und jedes `[[keep]].file`.
  Die Tabellenschlüssel (alte Namen) bleiben. `english_contracts.toml` `[scope].migration_docs` bekommt
  `docs/plans/repo-layout.md` nicht (keine deutschen Altnamen hier).
- **Namen nach §9 (Schritte 4a–4c) von Hand:** gezielte Änderungen ohne Codemod-Lauf; geprüft allein über RL8.
  Der Codemod wird dafür nicht genutzt und nicht geändert: Seine Env-Konvention (`CONVENTIONS["env"] =
  PANDA_[A-Z0-9_]+`, `rename_to_english.py:728`) lehnt `SYNC_…` und `VIDEO_MAX_MIB` ab (Review RL-F2), und eine
  zweite Konvention lohnt sich für einen einmaligen Umzug nicht. `template.env` nennt nur die neuen Namen.
- **Tests mit Pfaden** (B15): auf die neuen Orte; `test_project_scripts.py` liest alle Member-`pyproject.toml`;
  `test_architecture.py` prüft alle `src/`-Ordner; `net/test_ytdlp.py` liest das Root-`uv.lock`.
- **Doku:** README (Bedienung, Containerpfade, Entwicklung, Umstieg §10), AGENTS.md (Titel, Projektname),
  `template.env` (Kommentare, §7.4), spec §6.1 als Vertrag und mechanisch die Stellen aus spec §6.1
  „Ersetzte Aussagen“.

## 12. Auswirkungen auf andere Pläne

### 12.1 Paket 3 (ops-diagnostics) und Neuabgleich

Paket 3 ist bei Planbeginn noch nicht gemerged. Schritt 0 setzt auf `main` nach dessen Merge auf, bildet die
Zuordnung §5.3 und §8 mit dem Importskript neu und hält Abweichungen (neue Dateien, andere Importe) im Abschluss
fest. Neue Dateien folgen der Regel aus §5.3.

### 12.2 Kalender (calendar-sync, D96–D117, auf `main` seit 0343f95)

[Plan calendar-sync](calendar-sync.md) gelesen 2026-11-04; dieser Plan ändert ihn nicht, die Punkte unten gelten
für dessen Umsetzung nach diesem Paket. Einordnung im neuen Layout:

- `calendar-sync` wird Member `services/calendar-sync/` (`upb-sync-calendar-sync`, Import
  `upb_sync_calendar_sync`) mit eigenem Image, eigener Dienstdatei und den Modulen aus Plan calendar-sync §2
  (`calendar/…`).
- `env_checks.py` gehört in den Kern (geteilt von `validate-env`, Sync, Kodierdienst, Kalender).
- `validate-env` läuft im Util-Image (D127, D132); der Member `upb-sync-util` bekommt dafür die Abhängigkeit
  Kern und das Konsolenskript `validate-env`. D116 „dasselbe Image“ bedeutet dann dieses.
- `scripts/runtime/validate_env.py` → `services/util/…`; Compose-Ergänzungen in die jeweilige Dienstdatei.
- Namen mit Projektbedeutung im Kalenderplan (D128): Kalenderpfad `<home>panda/`, `displayname` `panda`,
  Beispielwert `DAV_USER=panda-sync`, UID-Domäne `panda-calendar-v1`, Prosa „Kalender gehört ganz panda“.
  Empfehlung an den Kalenderplan: vor seiner Umsetzung auf `upb-sync` umstellen (noch nichts live).
- Env-Namen (D129, D133): Plan calendar-sync §3a (Tabelle je Dienst) und §3b (Prüfungen von `validate-env`)
  nennen `PANDA_SOURCE`, `PANDA_DRY_RUN`, `PANDA_VIDEO_MAX_MIB` und `PANDA_CREDENTIALS_FORMAT`; die
  Kalender-Umsetzung nach diesem Paket verwendet `SYNC_SOURCE`, `SYNC_DRY_RUN`, `VIDEO_MAX_MIB`,
  `SYNC_CREDENTIALS_FORMAT` (dort Wert `env` nach D114), `PANDA_COURSE` bleibt. `validate-env` prüft die neuen
  Namen; für die alten aus D129 gibt es keine Prüfung (D133), die zwei aus D77 prüft es wie dort geplant bis D88.
  Der Kalenderplan wird erst mit seiner Umsetzung angepasst.
- Die Override-Ergänzung für `calendar-sync` (Plan calendar-sync §3a) nennt die Ziele `/srv/upb-sync/…` (D131).

### 12.3 Paket 4 (readability)

Paket 4 setzt auf diesen Stand auf. Seine Pfadangaben (`src/panda_sync/…`, `tests/…`) gelten nach §5.3 und §8
übersetzt; Schritt 6 ergänzt dazu einen Hinweis im Kopf von `readability.md`, ohne dessen Tabellen umzuschreiben.
Die Migration aus Paket 4 (D85) betrifft den Bestand in den Bind-Verzeichnissen und ist von §10 unabhängig; bei
einem Deployment mit neuen, leeren Volumes hat sie nichts umzustellen.

## 13. Pflichten → Tests (Test zuerst)

| # | Pflicht | Test bzw. Prüfung | Erwartung |
|---|---|---|---|
| RL1 | Workspace | `test_project_scripts.py`, Befehle §5.4 | jede Member-`pyproject.toml` gefunden; Konsolenskripte = `{upb-sync, encode-videos, initialize-storage}` und importierbar; ein Ordner unter `services/` ohne `pyproject.toml` lässt den Test scheitern; `uv lock --offline --check` und `uv sync --offline --frozen` → 0 |
| RL2 | Importgrenzen | `test_architecture.py` | `upb_sync_core` importiert kein Dienstpaket; `upb_sync` und `upb_sync_encode_videos` importieren einander nicht |
| RL3 | Architekturregeln über alle Members | `test_architecture.py` | bisherige Regeln über `packages/*/src` und `services/*/src`; eine eingeschleuste Verletzung in einem Dienst-Member wird gefunden |
| RL4 | Suite vollständig | Suite-Befehl, `--collect-only -q` | grün; Testzahl = Basis aus Schritt 0 + die neuen Tests, die der Abschluss namentlich auflistet (RL2, RL3, RL7, RL8, RL12, RL13 und geänderte Vertragstests); jeder Basistest erscheint unter gleichem Namen wieder (Abbildung 1:1, nur Datei- und Ordnerpfad anders; Vergleich der Knotennamen ohne Pfad) |
| RL5 | Images | `test_build_contract.py` (je Dockerfile) | jede `Dockerfile.dockerignore` beginnt mit `*`, lässt nur §6.3 zu, endet mit den zwei `.env`-Ausschlüssen; `install_ffmpeg.sh` nur im Dockerfile von `encode-videos`; Build-Info-Regeln aus Paket 3 je Dockerfile von Sync und Kodierdienst; Root-`.dockerignore` = `*` |
| RL6 | Compose | `test_compose_contract.py` | Root: `name: upb-sync`, nur `include:` der drei Dienstdateien; je Dienst Sicherheitswerte wie bisher; Volumes und Ziele; Secret `../../.env`; Config `./config/deadline-rules.yaml`; kein `env_file`; Override-Vorlage unter `docs/examples/` |
| RL7 | Root | neuer Test `tests/test_repository_layout.py` | oberste versionierte Einträge (`git ls-files`, erste Ebene) = Liste §3; je Dienstordner `Dockerfile`, `Dockerfile.dockerignore`, `compose.yaml` |
| RL8 | Namen | `tests/test_repository_layout.py` | Muster `panda_sync`, `panda-sync`, `panda-start`, `panda-live-check`, `panda_data`, `panda_logs`, `panda_state`, `panda_submissions`, `panda-ffmpeg`, `PANDA_SOURCE`, `PANDA_DRY_RUN`, `PANDA_VIDEO_MAX_MIB`, `PANDA_ROOT`, `PANDA_RUN_ID`, `PANDA_CREDENTIALS_FILE`, `PANDA_CREDENTIALS_FORMAT`, `/srv/panda` in allen Dateien aus `git ls-files` → 0 Treffer außer den Ausnahmen in §13.1 |
| RL9 | Verlauf | `git diff -M --name-status <basis>...HEAD` | jede verschobene Datei als `R`, kein `D`/`A`-Paar für dieselbe Datei |
| RL10 | Compose gleichwertig | Vergleich §15 | nur erwartete Unterschiede |
| RL11 | Doku | Schritt 6 | `check-contracts` 0; README, AGENTS.md, `template.env`, spec nach §11; `git diff --check` sauber |
| RL12 | Env-Namen (D129, D133) | `test_start_sync.py`, `media/test_encoding_service.py`, `test_compose_contract.py`, `test_cli.py`, `test_live_check.py` | neue Namen wirken mit denselben Standards und Prüfungen; ein gesetzter alter Name ändert nichts (Standard gilt, kein Exit 4; Zeilen mit alten Namen tragen `rl8: old-env-name`, §13.1); Compose reicht keinen alten Namen aus D129 durch; `template.env` nennt nur neue Namen |
| RL13 | Containerpfad (D131) | `test_cli.py`, `test_start_sync.py`, `media/test_encoding_service.py`, `test_compose_contract.py`, `test_contract_docs.py` | Prüfpfad vorhanden → Exit 4 `old_mount_path` vor Sperre, Log und Requests, beim Kodierdienst vor dem Log; fehlt er → normaler Start; Compose und Override-Vorlage nur mit `/srv/upb-sync/…`; `old_mount_path` im Fehlerkatalog §7.3 |

### 13.1 Ausnahmen von RL8 (mechanisch)

Der Test hält die Ausnahmen als Konstanten; jede Ausnahme ist ein Pfad, ein Markerbereich oder ein Zeilenmarker,
nie Prosa:

1. **Pfade (ganz):** `docs/decisions.md`, `docs/plans/*.md`, `tests/test_english_contracts.py`,
   `tests/test_repository_layout.py`, `scripts/dev/workspace_moves.toml` (Umzugstabelle aus §11) und deren Test,
   falls angelegt.
2. **Markerbereiche:** Zeilen zwischen `<!-- rl8-old-names:begin -->` und `<!-- rl8-old-names:end -->` in
   `docs/spec.md` und `README.md`. In `README.md` nur der Abschnitt „Umstieg auf UPB Sync“ (Schritt 6). In
   `docs/spec.md` §6.1 (gesetzt) und sonst nur historische Aussagen, die den Stand eines früheren Pakets
   beschreiben und nicht umgeschrieben werden; gesetzt ist bisher der Nachtrag „Namen der Außenverträge“ aus
   Paket 2b in §6. Weitere Bereiche nur mit Änderung dieser Liste. Andere Dateien dürfen die Marker nicht tragen
   (der Test prüft das).
3. **Zeilenmarker** (als Kommentar am Zeilenende, in Markdown als `<!-- … -->`):
   - `rl8: old-mount-path`: nur für `/srv/panda`, in Code und Tests der Prüfung aus §9.3 und in der Zeile des
     Fehlerkatalogs von spec §7.3 zu `old_mount_path`, falls sie den Pfad nennt.
   - `rl8: old-env-name`: nur in Testdateien (`tests/`, `packages/*/tests/`, `services/*/tests/`) der Tests zu
     RL12 (`test_start_sync.py`, `test_cli.py`, `test_live_check.py`, `media/test_encoding_service.py`,
     `test_compose_contract.py`) und nur auf Zeilen, deren einzige verbotene Namen solche aus D129/D133 sind
     (`PANDA_SOURCE`, `PANDA_DRY_RUN`, `PANDA_VIDEO_MAX_MIB`, `PANDA_ROOT`, `PANDA_RUN_ID`,
     `PANDA_CREDENTIALS_FILE`, `PANDA_CREDENTIALS_FORMAT`).
   Der Test prüft für beide Marker Ort und Inhalt der Zeile; ein Marker an anderer Stelle oder auf einer Zeile mit
   anderen verbotenen Namen ist selbst ein Befund.
4. **Codemod-Tabellen:** `scripts/dev/english_contracts.toml` und `scripts/dev/english_names.toml` werden mit
   `tomllib` gelesen; geprüft werden nur `[scope]` und die `file`-Werte von `[[keep]]`. Die Abbildungsabschnitte
   (Werte von `english_contracts.toml`, Schlüssel von `english_names.toml`, je mit dem Gegenstück) sind Verlauf
   aus Paket 2 und ausgenommen.

Ein Treffer außerhalb davon lässt den Test scheitern; eine neue Ausnahme braucht eine Änderung dieser Liste.

## 14. Schritte (Test zuerst; je Schritt ein Conventional Commit)

Basis: `main` nach dem Merge von Paket 3; Worktree und Branch `refactor/repo-layout`.

| # | Schritt | Prüfung → erwartet |
|---|---|---|
| 0 | Neuabgleich (§12.1): Basis-Suite (Zahl, Laufzeit), `docker compose config --format json` des Basisstands in einem Wegwerfordner `panda` mit `template.env` als `.env` (Vorher-Bild), Zuordnung §5.3/§8 neu erzeugen | Werte im Abschluss |
| 1 | `refactor!: split the code into a uv workspace` (RL1–RL4, RL9; §5, §8, §11 Tabellen) | Suite grün, Testzahl nach RL4; `uv lock --offline --check` 0 |
| 2 | `build: build one image per service` (RL5; §6) | `pytest -q tests/test_build_contract.py` grün |
| 3 | `feat!: split compose into service files under the project name upb-sync` (RL6, RL7; §7) | `pytest -q tests/test_compose_contract.py tests/test_repository_layout.py` grün; RL10 |
| 4a | `feat!: rename the project to UPB Sync` (RL8; §9.1) | Suite grün; RL8 |
| 4b | `feat!: rename environment variables with the project prefix` (RL12; §9.2) | Suite grün |
| 4c | `feat!: rename the container path to /srv/upb-sync and stop on the old mount path` (RL13; §9.3) | Suite grün |
| 5 | Docker-Abnahme §15 (Subagent, Root nimmt ab) | §15 |
| 6 | `docs: describe the UPB Sync layout and the switch-over` (RL11; §10, §11, §12.3) | `check-contracts` 0; `git diff --check` |
| 7 | Abschluss in diesem Plan, unabhängiges Code-Review (D71), Umstiegshinweis an den Nutzer | §17 |

## 15. Abnahme

- **Suite:** grün mit dem Befehl aus §8; Testzahl = Basis aus Schritt 0 + aufgelistete neue Tests, Basistests
  1:1 (RL4).
- **Compose vorher ↔ nachher (RL10):** `docker compose config --format json` von Basis und Branch, je in einem
  Wegwerfordner unter `/tmp` mit `template.env` als `.env`, nie im Hauptcheckout (dort lägen `.env` und das
  Override des Nutzers). Normalisiert verglichen: Dienstnamen, Volume-Schlüssel, je Dienst `read_only`,
  `network_mode`, `cap_drop`, `cap_add`, `security_opt`, `user`, `init`, `restart`, `depends_on`, `tmpfs`,
  `pull_policy`, Volumes (Typ, Quelle, Ziel), Secrets, Configs, Environment-Schlüssel. Erwartete Unterschiede
  nur: Projektname, Volume-, Secret- und Config-Präfix, `image`, `build`, Einstiege nach §9.1, Env-Namen nach
  §9.2 und der Containerpfad nach §9.3. Zusätzlich je Dienstdatei `docker compose --env-file .env
  -f services/<d>/compose.yaml config --quiet` → 0.
- **Docker** (Subagent auf dem Host-Daemon, eigener Projektname `upb-sync-acceptance` per `-p`, synthetische
  `.env` aus `template.env` ohne Zugangsdaten, kein Request an Uni-Systeme oder YouTube; danach nur dieses
  Projekt mit `down -v` und seine Images entfernen, kein globales Prune):
  1. `docker compose -p upb-sync-acceptance build` → drei Images.
  2. `docker compose -p upb-sync-acceptance run --rm initialize-storage` → Exit 0; die vier Wurzeln
     `0750`, `1000:1000`.
  3. `docker compose -p upb-sync-acceptance up -d encode-videos` → läuft; `docker inspect`: `NetworkMode`
     `none`, `ReadonlyRootfs` true, `CapDrop` `ALL`, keine Secrets, kein Mount von `submissions`; Dienstlog mit
     `service_start` samt `version` und `commit` (aus einem Worktree `unknown`, D65).
  4. `ffmpeg`: im Image `upb-sync-encode-videos:local` vorhanden, in `upb-sync:local` und
     `upb-sync-util:local` nicht (`docker run --rm --entrypoint sh <image> -c 'command -v ffmpeg'`).
  5. `docker run --rm upb-sync:local --help` → Exit 0; `docker compose -p upb-sync-acceptance run --rm sync
     --source panda --course 0` → Exit 4 vor jedem Request.
  6. Kein `.env`, kein `.git` außer der Commit-Datei, kein `README.md` in einem Image (`find` im Container).
  7. Eine Kopie der alten Override-Vorlage mit Zielen `/srv/panda/…` (Quellen auf leere Wegwerfverzeichnisse)
     als zusätzliche `-f`-Datei: `run --rm sync --help` bleibt Exit 0, `run --rm sync --source panda --course 1`
     → Exit 4 `old_mount_path` vor jedem Request; `encode-videos` → `Restarting`, stderr mit `old_mount_path`.

## 16. Risiken

| Risiko | Gegenmaßnahme |
|---|---|
| Zuordnung der Module bricht einen Import zur Laufzeit, den kein Test erreicht | Konsolenskripte importiert (RL1); Docker-Abnahme startet alle Einstiege (§15) |
| Kern zieht Dienstcode an | Importgrenzen als Test (RL2) |
| Netzsperre wirkt in Member-Tests nicht | Plugin statt `conftest.py` (B6); eingeschleuster Netzzugriff in einem Member-Test muss scheitern (Teil RL3) |
| Sicherheitswerte gehen beim Aufteilen von Compose verloren | Vergleich §15, Vertragstest RL6 |
| Build bekommt die `.env` oder fremde Dienstordner | eigene Ignore-Datei je Dockerfile (B8), RL5, §15 Punkt 6 |
| Zwei Kodierdienste nach dem Umstieg | Schritt 1 in §10.1 (`down` im alten Stand) |
| Datenverlust bei benannten Volumes | vom Nutzer akzeptiert (D130); Folgen im README-Umstieg genannt |
| Override mit alten Zielen | Prüfung auf `/srv/panda`, Exit 4 `old_mount_path` (§9.3) |
| Alte `.env`-Namen werden still ignoriert | vom Nutzer gewählt (D133); Umstieg und `template.env` nennen die neuen Namen |
| Paket 3 verschiebt die Basis | Schritt 0 |
| Kalender- und Lesbarkeitsplan nennen alte Pfade | §12 |
| `git log --follow` verliert Verlauf | reine Umbenennungen mit kleinen Änderungen (RL9) |

## 17. Definition of Done

- RL1–RL13 erfüllt; Suite grün ohne Netz; Abnahme §15 durch einen Subagenten,
  vom Root abgenommen.
- README beschreibt Layout, Bedienung, Entwicklung und den Umstieg §10 samt Aufräumbefehlen; AGENTS.md und spec
  nennen UPB Sync.
- Commits nach Conventional Commits über `.githooks/pre-commit`, ohne `--no-verify`; unabhängiges Review (D71)
  ohne Befunde high oder critical.
- Abschluss unten ausgefüllt (Auftrag, Basis-Commit nach Paket 3, Review-Runden, Abnahme, Nutzerentscheidungen).

## 18. Offene Fragen

Keine. F20, F22 und F23 hat der Nutzer am 2026-11-04 beantwortet (D130–D132), die Ausformung zu D129 mit D133.

## Abschluss

### Auftrag und Basis

- **Auftrag:** Umsetzung dieses Plans durch einen Subagenten (Auftrag des Root 2026-11-04): Schritte, RL1–RL13,
  Abnahme §15, Test zuerst, ohne Merge und ohne `pkg/repo-layout/done`. Plan-Commit 336a7f4, nach `main` gemerged
  mit 9750d5c (`pkg/repo-layout-spec/done`); Nutzerentscheidungen D120–D134.
- **Basis:** `main` 5f7baa7 (Paket 3 gemerged); leichter Tag `pkg/repo-layout/start`. Branch
  `refactor/repo-layout`, Worktree `.local/agents/worktrees/repo-layout`. Branch, Worktree und Tag fehlten und hat
  der Subagent angelegt.

### Commits

| Commit | Schritt |
|---|---|
| 4e652b5 | 1 (Teil) `chore(dev)`: Einmalskript `scripts/dev/move_to_workspace.py`, Tabelle `workspace_moves.toml`, Test |
| 0a9fabe | 1 `refactor!: split the code into a uv workspace` |
| 6dfe2a3 | 2 `build: build one image per service` |
| c44d827 | 3 `feat!: split compose into service files under the project name upb-sync` |
| 4f144c3 | 4a `feat!: rename the project to UPB Sync` |
| 76b86d5 | 4b `feat!: rename environment variables with the project prefix` |
| 9fc2b43 | 4c `feat!: rename the container path to /srv/upb-sync and stop on the old mount path` |
| b85891b | 6 `docs: describe the UPB Sync layout and the switch-over` |
| 38d9af4 | RL9-Korrektur: Kommentare im Kodierdienst-Dockerfile, gekürzte Starttests (Umbenennungen über den Paketbereich) |
| d727b66 | `style(tests)`: Leerzeile am Ende von `tests/helpers/plugin.py` |

### Schritt 0: Neuabgleich (5f7baa7, 2026-11-04)

- Suite: `PYTHONDONTWRITEBYTECODE=1 uv run --offline --no-sync --no-env-file pytest -q -p no:cacheprovider` →
  2440 passed in 175 s; `--collect-only -q` → 2440.
- `git grep -nE 'location=.panda_sync\.'`: 15 Literale in `cli.py`, `events/panda.py`, `events/store.py`,
  `media/encoding_service.py`, `net/ytdlp.py`, `sources/paul.py`, `sources/uni_web.py`, `storage/storage.py`. Der
  Umzug in Schritt 1 hat sie mit den Paketnamen umgeschrieben; nach 4a liefert der Befehl außerhalb `docs/plans/`
  keinen Treffer (Exit 1).
- Importgraph (AST, transitiv ab `cli` und `media.encoding_service`) bestätigt B3. Paket 3: `build_info`,
  `media/file_class` → Kern; `media/encoder_settings` → Kodierdienst (nur `encoding_service` importiert es).
- Vorher-Bild Compose (`git archive 5f7baa7` nach `/tmp/…/panda`, `template.env` als `.env`): Projekt `panda`,
  Volumes `panda_*`, Secret `panda_uni_credentials`, Config `panda_deadline_rules`, Image `panda-sync:local`.
- Testzuordnung (§8) aus den Importen samt `helpers` und Unterordner-`conftest.py` (Testdateien ohne die neuen
  `test_net_block.py`): Kern 39, Sync 35, Kodierdienst 5 (`test_encoder_settings`, `test_encoding_service`,
  `test_encoding_service_process`, `test_mp4info`, `test_video`), Util 1 (`test_initialize_storage`); unter `tests/`
  bleiben die 10 Medientests unter `tests/media/` und `sources/panda/test_review_regressions.py`, die Sync und
  Kodierdienst zusammen brauchen, die Fixture-Prüfungen
  (`events/test_fixtures.py`, `sources/panda/test_fixtures_clean.py`, `test_fixtures_anonymous.py`) und die
  Vertrags-, Architektur- und Codemod-Tests. Die Zuordnung je Datei steht in `scripts/dev/workspace_moves.toml`.
  Fixtures bleiben unter `tests/fixtures/`, außer `golden/` (einziger Verbraucher `test_storage_golden.py`) →
  `services/sync/tests/fixtures/golden/`.

### Rot/Grün je Schritt

| Schritt | Rot (Tests zuerst) | Grün (volle Suite) |
|---|---|---|
| 1 | `test_architecture.py` 45 failed; `test_project_scripts.py` Sammelfehler (kein `packages/`); `test_move_to_workspace.py` 4 failed ohne Skript | 2461 passed; `uv lock --offline --check` 0 |
| 2 | `test_build_contract.py` 9 failed | 2466 passed |
| 3 | `test_compose_contract.py` + `test_repository_layout.py` 12 failed | 2473 passed; RL10 siehe unten |
| 4a | RL8-Test 1 failed (60 Fundstellen) | 2475 passed |
| 4b | 6 failed; RL12-Test des Kodierdienstes lief in den Timeout (alter Name noch gelesen, echter Dienst startete) | 2481 passed |
| 4c | 4 failed, 3 errors; RL13-Test des Kodierdienstes 1 failed | 2489 passed (erster Lauf: Katalogzähler 114 → 115 nachgezogen) |
| 6 | — (Doku) | 2489 passed; `check-contracts` 0 findings; `git diff --check` 0 |
| Ende (d727b66) | — | 2488 passed in 174 s (38d9af4 entfernt einen eigenen, doppelten neuen Test) |

### Abnahme

- **Suite (RL4):** 2488 = 2440 (Basis) + 48 neu. Alle 2440 Basistests erscheinen 1:1 wieder (Knotenname ohne Pfad);
  fünf Namen ändern sich nur durch Modul- bzw. Befehlsnamen in Parameter-IDs:
  `test_service_import_rule_detects_violation[…]` (4×, `panda_sync.net`/`panda_sync.secret` →
  `upb_sync_core.…`) und `test_project_script_target_is_importable[panda-sync]` → `[upb-sync]`. Ein Basistest wurde
  nach Code-Review Runde 2 (RL-R9) umbenannt, weil sein Name den alten Befehl trägt:
  `test_cli_signals.py::test_panda_start_ends_with_the_same_code` → `test_upb_sync_start_ends_with_the_same_code`
  (RL4-Namensausnahme). Neu:
  - RL1 `test_project_scripts.py`: `test_root_is_a_virtual_workspace_over_packages_and_services`,
    `test_every_member_directory_has_a_pyproject`, `test_member_directory_without_pyproject_is_reported`,
    `test_console_scripts_of_the_workspace`, `test_project_script_target_is_importable[initialize-storage]`;
  - RL2 `test_architecture.py`: `test_import_boundaries_between_members`,
    `test_inserted_import_across_members_is_reported[…]` (5);
  - RL3 `test_architecture.py`: `test_inserted_violation_is_reported[encoding_service.py-import socket-net]`,
    `[video.py-import subprocess-prozess]`, `[initialize_storage.py-import socket-net]`;
    `services/{sync,encode-videos,util}/tests/test_net_block.py::test_network_block_holds_in_member_tests` (3);
  - RL5 `test_build_contract.py`: `test_dockerignore_admits_only_the_workspace_root_the_core_and_its_own_service`,
    `test_root_dockerignore_admits_nothing`, `test_each_image_installs_only_its_member`,
    `test_only_the_encoding_service_installs_ffmpeg`, `test_util_image_has_no_build_info`;
  - RL6 `test_compose_contract.py`: `test_root_names_the_project_and_includes_only_the_service_files`,
    `test_every_service_file_names_the_project_and_declares_what_it_uses`,
    `test_every_service_builds_its_own_image_from_the_repository_root`, `test_security_values_spelled_out_per_service`,
    `test_override_template_lives_under_docs_examples`;
  - RL7/RL8 `tests/test_repository_layout.py`: `test_root_holds_only_the_conventional_entries`,
    `test_every_service_folder_has_image_ignore_file_and_compose_file`,
    `test_no_old_project_names_outside_the_exceptions`, `test_old_name_and_misplaced_marker_are_reported`;
  - RL12: `test_start_sync.py::test_old_environment_names_change_nothing`,
    `test_cli.py::test_new_environment_names_for_root_run_id_and_credentials`,
    `test_cli.py::test_old_environment_names_change_nothing`,
    `test_encoding_service.py::test_video_max_mib_under_its_new_name_old_name_changes_nothing`,
    `test_compose_contract.py::test_new_environment_names_only_rl12`;
  - RL13: `test_cli.py::test_old_mount_path_stops_before_lock_log_and_requests`,
    `test_help_stays_available_with_old_mount_path`, `test_without_old_mount_path_the_run_starts`;
    `test_start_sync.py::test_old_mount_path_through_the_start_adapter[args0-4]`, `[args1-0]`;
    `test_encoding_service.py::test_old_mount_path_stops_before_the_log`;
    `test_compose_contract.py::test_container_paths_only_below_srv_upb_sync_rl13`;
    `test_contract_docs.py::test_old_mount_path_in_the_catalog_group_run_and_call_rl13`;
  - Umzugsskript (§11) `tests/test_move_to_workspace.py`: 4 Tests.
  Geänderte Vertragstests ohne neuen Namen: alle Tests in `test_build_contract.py` und `test_compose_contract.py`
  lesen je Dienst; `test_encoder_settings_only_for_the_encoding_service_od6` erlaubt dem Sync `VIDEO_MAX_MIB` (D129,
  „erhalten wie bisher Sync und Kodierdienst“), weiter keine Kodier-Settings.
- **RL1 / §5.4:** `uv lock --offline` löst 21 Pakete ohne Netz; `uv lock --offline --check` → 0;
  `uv sync --offline --frozen` → 0 (alle Members, Gruppe `dev`). Kein Netzabruf nötig.
- **RL9:** `git diff -M --name-status 5f7baa7...HEAD` → 164 R, 34 M, 25 A, 1 D. Einziges D/A-Paar:
  `src/panda_sync/__init__.py` → `packages/core/src/upb_sync_core/__init__.py`. Die Datei hat eine Zeile, die §9.1
  umbenennt („panda-sync:“ → „UPB Sync:“); über den ganzen Bereich ist die Ähnlichkeit damit 0 %. In 0a9fabe ist sie
  `R100`, die Zeile ändert erst 4f144c3. Nach Code-Review Runde 1 (Stand 9b2ace4: 163 R, 40 M, 30 A, 2 D) kommt
  `tests/test_start_sync.py` → `services/sync/tests/test_start_sync.py` als zweites D/A-Paar hinzu (Ähnlichkeit 42 %):
  Die neuen RL12/RL13-Tests stehen dort wieder vollständig (RL-R3); Tests werden nicht für die Umbenennungserkennung
  gekürzt. In 0a9fabe ist die Datei `R`.
- **RL10 (Compose vorher ↔ nachher):** `docker compose config --format json` von 5f7baa7 und b85891b (je Wegwerfordner
  mit `template.env` als `.env`), normalisiert verglichen. Unterschiede nur: Projektname `panda` → `upb-sync`,
  Volume-, Secret- und Config-Präfix, `image` (drei Images), `build.dockerfile` je Dienst, Einstieg
  `panda-start` → `upb-sync-start`, Env-Namen nach §9.2, Containerpfade `/srv/panda/…` → `/srv/upb-sync/…`. Dienste,
  Volume-Schlüssel, `read_only`, `network_mode`, `cap_drop`, `cap_add`, `security_opt`, `user`, `init`, `restart`,
  `depends_on`, `tmpfs`, `pull_policy`, Secrets und Configs gleich. Je Dienstdatei
  `docker compose --env-file .env -f services/<d>/compose.yaml config --quiet` → 0 (util, sync, encode-videos).
- **RL11:** `rename_to_english.py check-contracts` → `0 findings`; `git diff --check 5f7baa7` → 0.
- **Docker (§15)** auf b85891b, Host-Daemon (Compose v5.6.1), Build aus `git clone --no-hardlinks` in einem frischen
  `/tmp`-Ordner (`.git` ist ein Verzeichnis), Projekt `-p upb-sync-acceptance`, `.env` = `template.env` ohne
  Zugangsdaten. Jeder Sync-Lauf mit einer zusätzlichen Abnahmedatei `network_mode: none` für `sync`;
  `initialize-storage` und `encode-videos` sind ohnehin netzlos. Kein Request an Uni-Systeme oder YouTube.
  1. `build` → Exit 0; `upb-sync:local` 230 MB, `upb-sync-encode-videos:local` 852 MB, `upb-sync-util:local` 181 MB.
  2. `run --rm initialize-storage` → Exit 0; `750 1000:1000` für `/srv/upb-sync/{data,submissions,logs,state}`;
     `/srv/panda` existiert nicht.
  3. `up -d encode-videos` → `running`; `NetworkMode=none`, `ReadonlyRootfs=true`, `CapDrop=[ALL]`, `User=1000:1000`;
     Mounts nur die Volumes `data`, `logs`, `state` (kein Secret, kein `submissions`); Dienstlog `service_start` mit
     `version` `0.1.0` und `commit` `b85891b5bd35b182f607178b568178f9c0991ea5` (= HEAD des Klons; aus einem echten
     `.git`, deshalb nicht `unknown`).
  4. `command -v ffmpeg`: `upb-sync-encode-videos:local` → `/usr/bin/ffmpeg`; `upb-sync:local` und
     `upb-sync-util:local` → nicht gefunden (Exit 127).
  5. `docker run --rm --network none upb-sync:local --help` → Exit 0 (`usage: upb-sync …`);
     `run --rm sync --source panda --course 0` → Exit 4, `[upb-sync][ERROR] error=invalid_call`, kein Sync-Log.
  6. `find / -xdev` nach `.env*`, `*.env`, `.git`, `README.md`, `HEAD`, `packed-refs`: in keinem der drei Images
     ein Treffer; kein `/app`; `/usr/local/share/upb-sync/build-commit` nur in Sync- und Kodierdienst-Image. Installiert
     sind je Image nur die eigenen Members (Sync: Kern, `upb_sync`, `yaml`; Kodierdienst: Kern,
     `upb_sync_encode_videos`, kein `yaml`; Util: nur `upb_sync_util`).
  7. Kopie der alten Override-Vorlage (5f7baa7) mit Zielen `/srv/panda/…`, Quellen als Wegwerf-Volumes:
     `run --rm sync --help` → Exit 0; `run --rm sync --source panda --course 1` → Exit 4,
     `[upb-sync][ERROR] error=old_mount_path`, kein Sync-Log; `encode-videos` → `Restarting (4)`, `RestartCount=7`,
     Dienstausgabe 7× `[upb-sync][ERROR] error=old_mount_path`.
  Aufgeräumt: `down -v` des Abnahmeprojekts (Container und Volumes inkl. `old_*`), die drei `upb-sync*:local`-Images
  (gab es vorher nicht), der `/tmp`-Ordner; kein Netzwerk übrig; `panda-sync:*`-Images und `panda_*`-Volumes des
  Nutzers unberührt. Nach b85891b ändern 38d9af4 und d727b66 nur Kommentare im Kodierdienst-Dockerfile, Tests und
  eine Leerzeile; die Images sind davon nicht betroffen.

### Abweichungen vom Plan

1. **Umzugswerkzeug (§11):** `rename_to_english.py apply` kann es nicht: `rename_dotted` benennt jedes Segment für
   sich um, `panda_sync` bekäme nur einen neuen Namen für alle Members (gelesen, keine Probe nötig). Deshalb
   `scripts/dev/move_to_workspace.py` mit Test; die Tabelle `workspace_moves.toml` enthält Dateien und Ordner
   (`git mv`), die Modulnamen leitet das Skript aus den Pfaden unter `src/` ab.
2. **`pythonpath`:** listet `tests` und die vier `tests/`-Ordner der Members (§5.1 nannte nur `tests`). Testmodule
   importieren einander (`events.test_model`, `secret.test_channels`, `sources.panda.test_run_panda`, `test_cli`,
   `test_video`); Importe der Form `tests.x.y` wurden auf diese Namen umgestellt.
3. **Gemeinsame Fixtures:** `tests/media/conftest.py` und `tests/sources/panda/conftest.py` wurden zu
   `tests/helpers/media_fixtures.py` und `tests/helpers/panda_fixtures.py` (`git mv`), die das Plugin über
   `pytest_plugins` lädt; so bleiben sie und `conftest.py` → `helpers/plugin.py` als Umbenennung erkennbar (RL9).
4. **Architekturregeln (RL3):** `initialize_storage.py` (vorher außerhalb von `src/`, nie geprüft) darf schreiben und
   `print` nutzen; es legt als root-Job die Ablage-Wurzeln an.
5. **Codemod:** `rename_to_english.py` behandelt in `check-contracts` auch `*/tests/*` als Testdateien (eine Zeile).
   Außer `[scope]` und `[[keep]].file` (§11) wurden in `english_names.toml` die `[[embedded_code]]`-Einträge mit
   Marker `panda_sync` auf neue Pfade und Marker `upb_sync` gesetzt und in `english_contracts.toml` `[error_codes]`
   um `old_mount_path` ergänzt; sonst wäre `check-contracts` bzw. der Tabellentest rot.
6. **Bindestrich im Modulnamen:** Unter `--import-mode=importlib` heißen Testmodule unter
   `services/encode-videos/tests/` z. B. `services.encode-videos.tests.test_encoding_service`; ein Fehlerort aus so
   einem Modul ist kein gültiger `location`-Wert. Ein Test wirft deshalb über
   `helpers.encoding_service.raise_unexpected`. Produktivcode ist nicht betroffen.
7. **Testplugin:** bereinigt zusätzlich `VIDEO_*`-Exporte (bisher deckte `PANDA_` `PANDA_VIDEO_MAX_MIB` ab).
8. **Reihenfolge:** Schritt 6 (Doku) vor der Docker-Abnahme (Schritt 5), damit die Abnahme den Endstand prüft.
9. **Zwischenstände:** Zwischen 0a9fabe und 6dfe2a3 zeigt das Dockerfile auf die alte Struktur, zwischen 6dfe2a3 und
   c44d827 die Compose-Datei auf das alte Dockerfile; die Suite ist in jedem Commit grün.
10. **Docker-Abnahme:** Sync-Läufe zusätzlich mit `network_mode: none`; die Alt-Override-Kopie nutzt Wegwerf-Volumes
    statt Hostverzeichnissen (docker-outside-of-docker, keine Bind-Mounts von Containerpfaden).
11. **RL13 über `upb-sync-start`:** `test_start_sync.py` prüft den Weg über das Startskript mit einem Treiber
    `upb-sync`, der die Konstante setzt; das Startskript selbst prüft nicht, es übergibt an die CLI.
12. **spec:** Der Vorschlag für `DAV_USER` im Kalenderabschnitt §6 heißt jetzt `upb-sync` (D128, RL8).

### Provisorische Annahmen des Subagenten (Blocker-Regel 2026-11-04)

- Util-Image: `Dockerfile.dockerignore` lässt wie die anderen `packages/core/` zu (Vorlage §6.3, Kern kommt mit
  `validate-env`); Image-Nutzer `upb-sync`, Compose setzt `user: "0:0"`. Das Kodierdienst-Image legt
  `/srv/upb-sync/config` nicht an (nur der Sync nutzt die Regeldatei).
- `OLD_MOUNT_PATH` und `old_mount_present()` liegen in `upb_sync_core.run`; die Prüfung steht in der CLI direkt nach
  dem Einlesen der Argumente, im Kodierdienst nach der Argument- und `VIDEO_MAX_MIB`-Prüfung.
- Keine dieser Annahmen ändert einen Vertrag; `docs/decisions.md` bleibt unverändert.

### Integration von `main` (2026-11-05)

- `main` stand inzwischen auf 05bc5e9 (Merge `quiz-submissions-spec`, nur Doku: D140–D145, spec §3.2/§4/§8/§9,
  request-policy P12 und Q, Pläne `quiz-submissions.md` und `quiz-submissions-spec.md`). Merge c2dfeb6
  `chore(repo-layout): merge main into refactor/repo-layout` ohne Konflikte; `git merge-base --is-ancestor main
  HEAD` → 0.
- RL8 nach dem Merge: keine Fundstelle; die neuen Texte in spec, request-policy und intent nennen keinen alten
  Namen und keinen alten Pfad. Der Plan `quiz-submissions.md` verwendet schon die Namen nach repo-layout (sein
  „Namensstand“); kein Folge-Commit nötig.
- Prüfungen auf c2dfeb6: Suite 2488 passed in 173 s; `uv lock --offline --check` → 0; `check-contracts` → 0 findings;
  `git diff --check 5f7baa7 HEAD` → 0. Der Merge ändert weder Dockerfiles noch Compose-Dateien noch Code; keine neue
  Docker-Abnahme.

### Nutzerentscheidungen

D120–D134 (Plan-Kopf); keine neuen.

### Review-Runden

**Code-Review Runde 1** (frischer, rein lesender Claude-Reviewer, Skill `lucas-review`, als Ersatz nach D62/D71,
weil Codex nicht verfügbar war: Nutzungslimit bis 2026-11-05 15:30; Urteil „freigabefähig“, 1 medium, 6 low; Befunde
`.local/agents/reviews/repo-layout-r1.json`). Alle Befunde auf dem Branch behoben:

| Befund | Behebung | Commit | Rot → Grün |
|---|---|---|---|
| RL-R1 (medium) README-Umstieg: wer `compose.bind.yaml` über `COMPOSE_FILE` lud, läuft ohne kopiertes Override still auf leeren Volumes | Schritte 3 und 4 sagen das ausdrücklich, je Fall ein Befehl, dazu eine Prüfung (`"type": "bind"` in `docker compose config`) | ce8a195 | Doku |
| RL-R6 spec §6 nannte `PANDA_*`-Werte des Syncs | „seine `SYNC_*`-Werte, `VIDEO_MAX_MIB` und `PANDA_COURSE`“ | ce8a195 | Doku |
| RL-R5 RL8: offener Beginn-Marker nahm den Rest aus; Groß-/Kleinschreibung | offener, doppelter oder einzelner End-Marker ist ein Befund, die Zeilen danach bleiben geprüft; Vergleich ohne Groß-/Kleinschreibung | 6e0fa99 | 2 neue Tests rot → grün; zwei Treffer nur durch Kleinschreibung bekamen neutrale Namen (`comparison` in `test_log.py`, Hilfsfunktion in `test_storage_golden.py`) |
| RL-R7 ContextVars `panda_ytdlp_*` | `upb_sync_ytdlp_active`, `…_transport`, `…_probe`; RL8 prüft das frühere Präfix `panda_ytdlp` | 6e0fa99 | RL8 rot (3 Fundstellen) → grün |
| RL-R4 Architektur-Erlaubnisse galten für den Dateinamen in jedem Member | Erlaubnisse nennen das Paket (`upb_sync_core/net/transport.py`, `upb_sync/cli.py`, `upb_sync_util/initialize_storage.py`, `upb_sync_core/storage/` …) | bfbd077 | `test_allowances_hold_only_in_their_member` mit Member `upb_sync_other`: 8 failed → passed |
| RL-R2 Member-Tests importierten Testmodule anderer Members | `helpers.secret_scan` (Scanner, `_variants`, `_views`, `_hit`), `helpers.help_words`, `helpers.paths.EVENT_FIXTURES`; Layouttest prüft die Regel | 3a50c50 | Regeltest rot (4 Fundstellen: `test_parts`, `test_initialize_storage`, `test_panda`, `test_end_to_end`) → grün |
| RL-R3 Starttests für die Umbenennungserkennung gekürzt | beide RL12-Tests und der RL13-Test wieder wie in 4b/4c; dreifache Leerzeile in `test_cli.py` entfernt; RL9-Folge oben vermerkt | 7384977 | Tests grün beim ersten Lauf (Abdeckung wiederhergestellt, kein Codefehler) |

**Bewertung zu RL-R7, Regel `panda_` + Bezeichner:** nicht eingeführt. Etwa neun `panda_*`-Bezeichner meinen das
System PANDA (`panda_event`, `panda_cm`, `panda_routes`, `panda_cookie`, `panda_export`, `panda_monate_batch`,
`panda_fixtures`, `_panda_canonical`, …), und neuer Quellcode für PANDA fügt weitere hinzu (z. B. Plan
quiz-submissions). Eine allgemeine Regel bräuchte eine wachsende Positivliste; §13.1 erlaubt Ausnahmen nur als
ausdrückliche Listenänderung. Stattdessen steht das konkrete frühere Präfix `panda_ytdlp` in RL8.

**Zusätzlich (eigener Befund):** `rename_to_english.py check` meldete 43 nicht eingeordnete englische Wörter aus
diesem Paket (auf 5f7baa7: 0). 9b2ace4 nimmt sie in die geprüfte `[english]`-Liste auf; `check` → 0 findings.

**Prüfungen auf 9b2ace4:** Suite 2501 passed in 176 s (2488 + 13 neue Tests dieser Runde; Basistests weiter 1:1:
0 fehlend gegenüber 5f7baa7); `uv lock --offline --check` → 0; `check-contracts` → 0 findings; `check` → 0 findings;
`git diff --check 5f7baa7 HEAD` → 0. Keine Änderung an Dockerfiles, Compose-Dateien oder Image-Inhalt außer dem Namen
der drei ContextVars im Kern (Laufzeitname, ohne Außenwirkung); keine neue Docker-Abnahme.

**Code-Review Runde 2** (frischer, rein lesender Claude-Reviewer, Skill `lucas-review`, Ersatz nach D62/D71 aus
demselben Grund; Urteil „freigabefähig“). RL-R1 bis RL-R7 bestätigt behoben. Neue Befunde:

| Befund | Behebung | Rot → Grün |
|---|---|---|
| RL-R8 (medium) Abschluss nannte Codex als Reviewer von Runde 1 | Runde 1 und 2: frischer Claude-Reviewer (`lucas-review`) als Ersatz nach D62/D71, Codex wegen Nutzungslimit nicht verfügbar | Doku |
| RL-R9 (low) `test_panda_start_ends_with_the_same_code` trug den alten Befehlsnamen | umbenannt in `test_upb_sync_start_ends_with_the_same_code`, als RL4-Namensausnahme unter „Abnahme“ vermerkt | Test grün (reine Umbenennung) |

Prüfungen nach Runde 2: betroffener Test 1 passed; `test_repository_layout.py`, `test_english_contracts.py` grün;
`check-contracts` → 0 findings; `check` → 0 findings; `git diff --check` → 0. Kein Code außer dem Testnamen geändert,
daher keine volle Suite (letzter Volllauf 9b2ace4: 2501 passed).
