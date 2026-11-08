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
  (Layout), §8 (E23), §9 (O28); Plan [device-sync](device-sync.md) mit DS1–DS11, Docker-Abnahme A0–A14,
  Live-Checks L-DS1–L-DS5 (Stand nach Review-Runde 1); D390–D400; F-DS1–F-DS4.
- **Abweichungen vom Auftrag (Drafter):**
  - Image: ein dünnes eigenes Image auf dem gepinnten offiziellen Image (nur `COPY` der Skripte und der
    `.stignore`-Vorlage) statt des offiziellen Images mit Skripten als Compose-Configs. Grund: Datei-Configs sind
    Bind-Mounts. In der Docker-outside-of-Docker-Umgebung sieht der Host-Daemon die Klonpfade nicht (Plan B11, R8),
    und Skripte im Image sind unveränderlich. Optionen in D391.
  - `template.env` und README sind in dieser Phase nicht geändert. Grund wie bei calendar-tweaks-spec:
    `tests/test_template_env.py` verlangt Gleichheit von Vorlage, Compose und `env_checks.DEFAULTS`; ein
    README-Abschnitt zu einem Dienst, den es noch nicht gibt, wäre falsch. Wortlaut im Plan §12.
  - Neue Grenze gefunden: Das GUI-Passwort in der `.env` erweitert die Ausnahme in AGENTS.md (D57) um ein drittes
    Secret. Deshalb F-DS4 an den Nutzer; entschieden mit D400 (Passwort je Start im `tmpfs`, keine Änderung an
    AGENTS.md).
- **Nutzerentscheidung F-DS4 (2026-11-08, über den Root, wörtlich):** zuerst „Generiere für syncthing einfach ein pw
  und pack es in eine Datei, die im compose.yml konfiguriert ist als env.“, am selben Tag ersetzt durch „Lass die
  syncthing Datei doch einfach in einem Volume, oder im nicht persistenten Teil und wird neu generiert bei neuem
  container. Ist doch egal.“ Umgesetzt als D400 (nicht persistente Variante):
  - `start_syncthing.sh` erzeugt bei jedem Start ein neues Passwort (32 Zeichen aus `/dev/urandom`) und setzt es über
    stdin, bevor eine Instanz startet.
  - Ablage in `/run/syncthing/gui-password` auf einem `tmpfs` (0600, Dienstnutzer); Lesen mit
    `docker compose exec syncthing cat /run/syncthing/gui-password`.
  - Es gibt keine Variable, keine Hostdatei, kein `env_file` und keinen Eintrag in der `.env`. `validate-env` prüft
    nichts dazu, und AGENTS.md ändert sich nicht.
  - Eine Zwischenfassung mit erzeugter Hostdatei über `env_file` wurde nicht committet.
  - Geändert: spec §2 (Garantie 3), §5.7, §6; D396 neu gefasst; Plan §1, §3.2, §5.2, §6 (Schritte 2–4), §8 (A13,
    A14), §10 (DS2, DS3, DS4, DS6), §11 (Schritt 0 P9, Schritt 1), §12, §13 (R15), §15.
- **F-DS1 bis F-DS3:** Empfehlungen übernommen, provisorisch, empfohlen, Nutzer gefragt 2026-11-08, keine
  Gegenstimme (D394, D398).
- **Entscheidungen:** D390 (Syncthing, eigener Dienst, IDs in der `.env`, automatische Konfiguration), D399 (Abnahme
  mit zwei Instanzen) und D400 (GUI-Passwort je Start) entschieden (Nutzer 2026-11-08); D391–D398 provisorisch; Geräte-IDs keine Secrets
  (D394) provisorisch.
- **Fragen an den Nutzer:** F-DS1 (Port 22000, anderer Host), F-DS2 (globale Discovery und Relays), F-DS3 (entfernte
  Geräte löschen): Empfehlungen übernommen, keine Gegenstimme; F-DS4 entschieden (D400). Lesart von „1. Die Antwort ist "Ja!"“ (D390) prüft der Root.
- **Proben (Drafter, 2026-11-08, auf dem gestagten Entwurf):** `git diff --cached --check` sauber;
  `rename_to_english.py check` und `check-contracts` je 0 Befunde (zuvor ein Befund „alter Vertragsname“ im Plan §5.3,
  behoben); `tests/test_contract_docs.py`, `tests/test_english_contracts.py`, `tests/test_repository_layout.py`,
  `tests/test_template_env.py`, `tests/test_compose_contract.py`, `tests/test_architecture.py`,
  `tests/test_rename_to_english.py`, `packages/core/tests/test_run.py`,
  `packages/core/tests/output/test_pilot_report.py` 222 passed.
- **Review-Runden:**
  - **Runde 1 (Codex, 2026-11-08, auf 8e4ef56):** Urteil nicht freigabefähig; zwei Befunde high, drei medium, alle
    eingearbeitet:
    - DSS-R1 (high): Der Entrypoint des Basisimages `["/bin/entrypoint.sh", "/bin/syncthing"]` hätte ein
      Compose-`command:` zum Argument von `/bin/syncthing` gemacht. Jetzt setzt das Image `ENTRYPOINT
      ["start_syncthing.sh"]` und `CMD []`, und beide Dienste setzen `entrypoint:` ausdrücklich ohne `command:`
      (`syncthing-init`: `[/bin/entrypoint.sh, initialize_syncthing.sh]` nur für den Wechsel von root). Plan B12,
      §3.1, §3.2, Probe P5 auf genau diese Compose-Kombination, A1 (Prozessbaum), DS4, DS5; spec §5.7; D391.
    - DSS-R2 (high): Der One-shot `syncthing-config` lief erst, nachdem Syncthing die alte Freigabe schon bediente,
      und ein Neustart von `syncthing` startete ihn nicht neu. Der One-shot entfällt. Jeder Start von `syncthing`
      läuft durch `start_syncthing.sh`: Prüfungen, Passwort, vorläufige Instanz mit `--paused` (B13), Abgleich
      (Löschen vor Anlegen), Freigabe (Geräte, zuletzt Ordner), Ende der vorläufigen Instanz, `exec serve
      --no-restart`. Jeder Fehler beendet die vorläufige Instanz ohne `exec` (Fehler vor der Freigabe lassen den
      Ordner pausiert; Fehler bei und nach der Freigabe siehe DSS-R6 in Runde 2). `--no-restart` leitet auch
      Neustarts von Syncthing über Docker durch das Skript. Neustart-Vertrag als Tabelle im Plan §6; DS6 mit
      Fehlerinjektion an jedem Aufruf; A10 (Fehler vor und während des Entfernens), A11 (automatische Neustarts);
      R10, R11; spec §5.7 „Freigabe nur nach Abgleich“; D395 neu gefasst, D392, D394, D396, D397 angepasst.
    - DSS-R3 (medium): Eine vorhandene `.stignore` ohne `(?d).tmp-*` ergab nur eine Warnung. Jetzt prüft jeder Start
      vor der Freigabe, dass `data/.stignore` eine reguläre Datei ist und ihre erste wirksame Zeile genau
      `(?d).tmp-*` ist. Bei Syncthing entscheidet das erste passende Muster (B14), also hebt keine spätere Zeile das
      Muster auf, auch kein `!` oder `#include`. Sonst Exit 4, Ordner pausiert, Datei unverändert. Plan §4.2, DS9,
      A3 mit fünf Fällen und dem Nachweis, dass nichts übertragen wird; R3; spec §5.7; D393 (2).
    - DSS-R4 (medium): A0 startete das ganze Projekt samt Sync. Jetzt erzeugt A0 nur per `docker compose create`
      (nichts gestartet); die Abnahme startet nie `sync`, Kodier- oder Kalenderdienst. Die übrigen Container laufen
      ohne Netz oder im internen Testnetz, und die Produktionskonfiguration wird statisch gegen
      `pkg/device-sync/start` verglichen (Plan §8 „Netzgrenze“, „Produktionskonfiguration“).
    - DSS-R5 (medium): Es fehlten Ersetzen und Löschen auf dem Server. Neu ist A8: echte Läufe des Syncs ohne Netz
      mit synthetischen Quellen und Test-Transport (B15), langsames Ersetzen von `f1.pdf` über den echten Schreibweg
      (`.tmp-*` nie bei B), Löschen von `f2.pdf` durch AP G. Bei B gelten die neuen Bytes und die Löschung; die
      fremde Datei in `data/` und eine lokale Datei bei B bleiben.
    Proben danach (gestagter Stand): `git diff --cached --check` sauber, `check` und `check-contracts` je 0
    Befunde, dieselben Tests 222 passed.
  - **Runde 2 (Codex, 2026-11-08, auf ae5f8a3):** Urteil freigabefähig. DSS-R1 bis DSS-R5 gelöst; Codex bestätigt
    am Quelltext v2.1.7, dass `setPauseState` vor `syncthing.New`/`app.Start` läuft. Ein Befund medium, eingearbeitet:
    - DSS-R6: DS6 verlangte für einen Fehler an jedem Aufruf nach `serve --paused`, dass der Ordner nie freigegeben
      wurde. Das Beenden der vorläufigen Instanz liegt aber nach der Freigabe; eine richtige Umsetzung hätte DS6
      bei scheiterndem `operations shutdown` verfehlt, und der Satz „Jeder Fehler endet vor der Freigabe“ war in
      diesem Fall falsch. Jetzt unterscheidet Plan §6 Fehler vor, während und nach der Freigabe (Tabelle). Jeder
      Fehler beendet die vorläufige Instanz (TERM, nach 10 s KILL) und das Skript ohne `exec`. Nach einer
      Freigabe sendet die Instanz bis zu ihrem Ende nur an die abgeglichenen Geräte mit der geprüften
      `.stignore`. `exec` folgt nur auf ein bestätigtes Ende der vorläufigen Instanz. DS6 prüft die drei Zeitpunkte
      getrennt und in jedem Lauf die Reihenfolge der Freigabe. Ebenso angepasst: spec §5.7 „Freigabe nur nach
      Abgleich“, D395, Runde-1-Eintrag zu DSS-R2 oben.
    Proben danach (gestagter Stand): `git diff --cached --check` sauber, `check` und `check-contracts` je 0
    Befunde, dieselben Tests 222 passed.
  - **Runde 3 (Codex, 2026-11-08, auf 6427b43, Baum bb6f216):** Urteil freigabefähig; keine neuen Befunde. DSS-R6
    gelöst, DSS-R1 bis DSS-R5 bleiben gelöst (Angaben des Root).
  - **Runde 4 (Codex, 2026-11-08, auf cf144ba):** Urteil freigabefähig; zwei Befunde medium, eingearbeitet:
    - DSS-R7: Der Ausweichweg `mode=1777` für `/run/syncthing`, falls Probe P9 scheitert, widersprach spec §5.7, DS4
      und A13 (Ordner 0700, im Besitz des Dienstnutzers). Der Ausweichweg ist gestrichen. Scheitert P9, stoppt die
      Umsetzung vor Schritt 1, und eine andere Lösung braucht eine eigene Entscheidung (Plan §3.2, Schritt 0).
    - DSS-R8: A13 meldete sich mit `curl -u` an; Nutzer und Passwort standen damit in der Argumentliste. Jetzt geht
      die Zeile `user = "upb-sync:<password>"` nur über stdin an `curl --config -` im Hilfscontainer, und der Harness
      gibt den Wert nur per `input=` weiter. Die Prüfung, dass der Wert in keinem Argument und keiner Umgebung
      steht, umfasst jetzt auch die Hilfscontainer (`docker inspect`, `/proc` aller eigenen Prozesse, während
      `curl` läuft) und jede Argumentliste und Umgebung, die der Harness selbst übergibt (Plan A13).
    Proben danach (gestagter Stand): `git diff --cached --check` sauber, `check` und `check-contracts` je 0
    Befunde, dieselben Tests 222 passed.
  - **Runde 5 (Codex, 2026-11-08, auf d5cd2ad):** Urteil freigabefähig; keine offenen Befunde, DSS-R1 bis DSS-R8
    gelöst (Angaben des Root).
  - Weitere Runden: ausstehend.
- **Integration von `main` (Auftrag des Root, 2026-11-08):** `main` 4a68280 per `git merge --no-ff main` in
  `docs/device-sync-spec` (Merge-Commit 73b7fa1). Ein Konflikt in `docs/decisions.md`: Die Zeilen D370–D373 und D380 aus
  `main` (field-fixes, live-samples) und D390–D400 dieses Pakets stehen jetzt nach Nummer geordnet nacheinander,
  ohne inhaltliche Änderung und ohne doppelte Nummer. D410 und folgende bleiben für field-fixes-2 frei. Proben nach
  der Integration (gestagter Stand): `git diff --cached --check` sauber, `check` und `check-contracts` je 0 Befunde,
  dieselben Tests 222 passed.
