# UPB Sync

Spiegelt PANDA, PAUL und die Fristen-Seite der Uni Paderborn einseitig in eine lokale Ablage: je Kurs Dateien,
Anweisungen, Termine und Ankündigungen, dazu Vorlesungszeiten und An- und Abmeldephasen. Auf den Uni-Systemen
ändert der Sync nichts. Er läuft mit Docker Compose auf einem eigenen Server.

## 1. Quickstart

Voraussetzungen: Git, Docker mit Compose und ein IMT-Konto.

```sh
git clone <repository-url> upb-sync && cd upb-sync
git config core.hooksPath .githooks   # Commit-Hooks gegen Secrets
cp template.env .env                  # dann IMT_USER und IMT_PASS eintragen, jedes $ als $$
docker compose up -d                  # baut, prüft die .env, synchronisiert sofort und dann täglich 03:00
docker compose logs -f sync           # Fortschritt; Fehler der .env: docker compose logs validate-env
```

- Die Ablage liegt im Volume `upb-sync_data`, Logs in `upb-sync_logs`, der Zustand in `upb-sync_state`. Auf eigene
  Geräte kommt sie per Syncthing, als Hostordner mit `docs/examples/compose.override.yaml`.
- Erst einen Kurs ausprobieren, statt gleich `up -d`: `docker compose up -d encode-videos`, dann
  `docker compose run --rm sync --source panda --course <Kurs-ID aus dem Kurslink>`.
- Alle Optionen erklärt `template.env`; Bedienung, Fehlerbilder und Umstiege stehen in [Betrieb](docs/operations.md).

## 2. Features

- **Quellen:** PANDA (Moodle) mit Dateien, Seitentexten, Aufgaben, Test-Reviews, eigenen Abgaben, Ankündigungen und
  Videos (ViMP, YouTube); PAUL mit Prüfungen und Stundenplan; die Fristen-Seite der Uni-Webseite mit Semester- und
  Vorlesungszeiten und gepflegten Fristen-Regeln.
- **Lesbare Ablage:** `data/<semester>/<kurs>/<abschnitt>/<aktivität>/` mit `instructions.md`, `events.md`/`.json`
  und den Dateien, gültig unter Windows, Android, Linux und Mac. Was die Quelle nicht mehr zeigt, entfällt.
- **Zeitplan:** Dauerdienst mit Cron-Ausdruck (`SYNC_SCHEDULE`), Semesterfenster und Zusatzkursen, Schutz bei
  abgewiesener Anmeldung.
- **Videos:** eigener Kodierdienst, H.264 bis 720p, nacheinander und ohne Netz.
- **Kalender:** optional alle Termine in einen CalDAV-Kalender (z. B. Radicale), Abgaben als Aufgabenliste.
- **Gerätesync:** optional Syncthing, sendet `data/` nur an die eigenen Geräte.
- **Uni-VPN:** optional nur für ViMP-Videos, die nur aus dem Uni-Netz erreichbar sind.

## 3. Notable refs

- [Betrieb](docs/operations.md): Konfiguration, Handläufe, Logs, Fehlerbehebung, Kalender, Syncthing, VPN, Umstiege
- [Intent](docs/intent.md): Ziel und Grenzen des Projekts
- [Spec](docs/spec.md): verbindliches Verhalten
- [Request-Policy](docs/request-policy.md): welche Requests an die Uni-Systeme erlaubt sind
- [Nebenwirkungen](docs/nebenwirkungen.md): was das Lesen auf den Uni-Systemen auslöst
- [Entscheidungen](docs/decisions.md) und [Pläne](docs/plans/): Herkunft jeder Regel
- [AGENTS.md](AGENTS.md): Regeln für Coding-Agenten
