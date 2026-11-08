# Plan device-sync-spec: Spec-Phase Gerätesync mit Syncthing

Status: Spec-Phase 2026-11-08, Freigabe nach D71 · Umsetzung: [device-sync](device-sync.md) · Grundlage:
[decisions.md](../decisions.md) D390 und D399 (Nutzer, entschieden 2026-11-08), D391–D398 (provisorisch); Code `main`
97c2e47.

## Auftrag

Nutzer (Chat, 2026-11-08, über den Root, wörtlich): „Und wir brauchen jetzt noch eine Möglichkeit zum synchronisieren.
Vorschläge?“ Der Root schlug Syncthing als Send-Only-Compose-Dienst (empfohlen), eine schreibgeschützte
WebDAV-Freigabe, rclone in eine Cloud oder Paperless vor. Nutzer: „Also mit Endgeräten“. Der Root übernahm Syncthing
nach der Blocker-Regel provisorisch und stellte zwei Rückfragen.

Antworten des Nutzers während der Spec-Phase (2026-11-08, über den Root, wörtlich):

- „1. Die Antwort ist "Ja!" 2. Ja war auch meine erste Wahl, wollte nur wissen ob du noch andere Ideen hast. Nutze ich
  auch schon. Dann extra Dienst und in der .env werden syncthing "ids" konfiguriert mit denen geteilt wird, wäre so
  meine naive Idee. Du hast in deiner Umgebung auch schon funktionierende Skripte um syncthing zu "bedienen" evt
  hilfreich.“ (D390, D394, D395)
- „Könnte anderer Host sein, dann musst du selber testen. Evt mit zwei syncthing instanzen via docker.“ (D399)

Vorgaben des Root (Auftrag 2026-11-08, ergänzt nach beiden Antworten):

- Neuer Dienst unter `services/syncthing/` mit eigener `compose.yaml`, in die Root-`compose.yaml` eingebunden;
  offizielles Image mit Digest; optional über ein Compose-Profil.
- `data/` nur lesend; Konfiguration und Index in eigenem Volume; Ordner Send Only.
- Klären: Marker `.stfolder`, `.stignore` mit `(?d).tmp-*` (wer legt sie an), `ignorePerms`.
- GUI und API nur auf `127.0.0.1`; Ports 22000 und Discovery entscheiden; GUI-Passwort aus der `.env` nur für diesen
  Dienst; dieselbe UID/GID, `read_only`, `cap_drop`, `no-new-privileges`.
- Konsolenlogs nach D175 prüfen, sonst Abweichung nennen; Erstkonfiguration ohne GUI-Schritt.
- Geräte-IDs in der `.env` (Format passend zu `SYNC_FACULTIES`/`SYNC_EXTRA_COURSES`), Abgleich bei jedem Start,
  entfernte Geräte entziehen. Geräte-IDs sind keine Secrets (provisorisch); GUI-Passwort und API-Schlüssel schon.
- Bedienung der Geräte im README; Alternative mit vorhandener Instanz.
- `validate-env` prüft die neuen Variablen.
- Docker-Abnahme in sich geschlossen mit zwei Instanzen im Wegwerfklon, ohne globale Discovery, Relays und Netz
  außerhalb des Testnetzes.
- Lieferumfang: spec-Abschnitt, Plan `device-sync.md` (DS-Tests, Schritte, Docker-Abnahme, Risiken, DoD, Live-Checks),
  Entscheidungen ab D390, diese Datei.
- Grenzen: nur Doku; keine externen Images ziehen oder starten (Digest nur per Manifest); `.env`, `panda.examples/`,
  HAR-Dateien und `.local/export/` nicht lesen; Commit auf dem Branch, kein Merge, keine Tags; Doku-Tests und
  `check-contracts`.

Abnahmekriterien der Spec-Phase:

- Jede Regel (Dienste, Rechte, Marker, Geräte, Abgleich, Passwort, Logs, Netz) hat Bedingung, Folge und Tests; jede
  Ausformung außerhalb der Nutzerentscheidungen ist provisorisch mit Optionen festgehalten.
- `git diff --check` sauber; `check-contracts` 0 Befunde; Doku-Tests grün.

## Abschluss

- **Basis-Commit:** 97c2e47 (`main`), Tag `pkg/device-sync-spec/start`; Branch `docs/device-sync-spec`, Worktree
  `.local/agents/worktrees/device-sync-spec`.
- **Belege (Drafter, 2026-11-08):** Code `main` 97c2e47 gelesen: Compose-Dateien aller Dienste,
  `docs/examples/compose.override.yaml`, `template.env`, `services/util/src/upb_sync_util/*.py`,
  `packages/core/src/upb_sync_core/env_checks.py`, `tests/test_compose_contract.py`, `tests/test_template_env.py`,
  `tests/test_repository_layout.py`, `services/calendar-sync/acceptance/acceptance.py`; Syncthing-Quelltext Tag v2.1.7
  (`Dockerfile`, `script/docker-entrypoint.sh`, `cmd/syncthing/main.go`, `cmd/syncthing/generate/generate.go`,
  `cmd/syncthing/cli/main.go`, `client.go`, `lib/config/folderconfiguration.go`, `config.go`,
  `guiconfiguration.go`, `lib/syncthing/utils.go`) von raw.githubusercontent.com; Digest per
  `docker buildx imagetools inspect syncthing/syncthing:2.1.7` (nur Manifest, kein Pull, kein Container). Befunde im
  Plan §2 (B1–B11); Notiz `.local/agents/research/syncthing-device-sync.md`.
- **Ergebnis:** spec §5.7 (neu), Nachträge in §1, §2 (Garantien 1 und 3), §5.2, §6 (Vorlage, `validate-env`), §6.1
  (Layout), §8 (E23), §9 (O28); Plan [device-sync](device-sync.md) mit DS1–DS10, Docker-Abnahme A0–A12,
  Live-Checks L-DS1–L-DS5; D390–D399; F-DS1–F-DS4.
- **Abweichungen vom Auftrag (Drafter):**
  - Image: ein dünnes eigenes Image auf dem gepinnten offiziellen Image (nur `COPY` der Skripte und der
    `.stignore`-Vorlage) statt des offiziellen Images mit Skripten als Compose-Configs. Grund: Datei-Configs sind
    Bind-Mounts. In der Docker-outside-of-Docker-Umgebung sieht der Host-Daemon die Klonpfade nicht (Plan B11, R8),
    und Skripte im Image sind unveränderlich. Optionen in D391.
  - `template.env` und README sind in dieser Phase nicht geändert. Grund wie bei calendar-tweaks-spec:
    `tests/test_template_env.py` verlangt Gleichheit von Vorlage, Compose und `env_checks.DEFAULTS`; ein
    README-Abschnitt zu einem Dienst, den es noch nicht gibt, wäre falsch. Wortlaut im Plan §12.
  - Neue Grenze gefunden: Das GUI-Passwort in der `.env` erweitert die Ausnahme in AGENTS.md (D57) um ein drittes
    Secret. Deshalb F-DS4 an den Nutzer; Ausweichweg in D396.
- **Entscheidungen:** D390 (Syncthing, eigener Dienst, IDs in der `.env`, automatische Konfiguration) und D399
  (Abnahme mit zwei Instanzen) entschieden (Nutzer 2026-11-08); D391–D398 provisorisch; Geräte-IDs keine Secrets
  (D394) provisorisch.
- **Fragen an den Nutzer:** F-DS1 (Port 22000, anderer Host), F-DS2 (globale Discovery und Relays), F-DS3 (entfernte
  Geräte löschen), F-DS4 (GUI-Passwort in der `.env`). Lesart von „1. Die Antwort ist "Ja!"“ (D390) prüft der Root.
- **Proben (Drafter, 2026-11-08, auf dem gestagten Entwurf):** `git diff --cached --check` sauber;
  `rename_to_english.py check` und `check-contracts` je 0 Befunde (zuvor ein Befund „alter Vertragsname“ im Plan §5.3,
  behoben); `tests/test_contract_docs.py`, `tests/test_english_contracts.py`, `tests/test_repository_layout.py`,
  `tests/test_template_env.py`, `tests/test_compose_contract.py`, `tests/test_architecture.py`,
  `tests/test_rename_to_english.py`, `packages/core/tests/test_run.py`,
  `packages/core/tests/output/test_pilot_report.py` 222 passed.
- **Review-Runden:** ausstehend.
