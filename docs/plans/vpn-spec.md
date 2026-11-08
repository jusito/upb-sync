# Plan vpn-spec: Spec-Phase optionales Uni-VPN für ViMP

Status: Spec-Phase 2026-11-08, Freigabe nach D71 · Umsetzung: [vpn](vpn.md) · Grundlage:
[decisions.md](../decisions.md) D430 (Nutzer, entschieden 2026-11-08), D431–D439 (provisorisch); Code `main` d4f5613.

## Auftrag

Befund des Root: ViMP (`videos.uni-paderborn.de`) ist nur aus dem Uni-Netz erreichbar. PANDA-Ankündigung (Wortlaut
laut Auftrag des Root): „videos made available through the video portal are currently accessible only within the
university network. Access from outside the network is not currently possible. It is still unclear how long this
restriction will remain in place.“ Der Sync-Server liegt außerhalb dieses Netzes: Auf TCP 443 kommt „Connection
refused“, PANDA geht. D373 fragt den Host nach 3 Verbindungsfehlern nicht mehr an.

Nutzer (Chat, 2026-11-08, über den Root, wörtlich): „Wir haben eine Lösung in /workspace/aswe-ws2627 . Allerdings, wir
sollten sie nur optional einbauen (extra compose.yml die ich in die .env mit reinpacke) Und der approach dort ist nur
einzelne url durch die VPN zu tunneln, evt brauchen wir das hier nicht sondern machen damit alles. Müsste man sich im
Detail anschauen was sinnvoll ist.“

Vorgaben des Root (Auftrag 2026-11-08):

- Die Referenzlösung nur lesend analysieren: keine `.env`, keine Zugangsdaten, Zertifikate oder HAR-Dateien, keine
  Secrets übernehmen. Das Ergebnis kommt als Recherchenotiz `.local/agents/research/vpn-aswe.md` mit Belegen
  (Datei:Zeile).
- Die Varianten (a) Split-Tunnel nur ViMP und (b) aller Sync-Verkehr durch das VPN abwägen. Kriterien:
  Request-Policy und Hosts, Verhalten bei VPN-Ausfall (kein stiller Rückfall, D373), Last und Policy des Uni-VPN,
  IMT-Sperre (`login_refused`), Einfachheit, welche Dienste es brauchen, DNS im Tunnel. Dazu eine Empfehlung.
- Optional einbinden über eine eigene Compose-Datei und einen Schalter in der `.env` (`COMPOSE_FILE` oder
  `COMPOSE_PROFILES`, der einfachere Weg). Ohne Schalter ändert sich nichts.
- Zugangsdaten klären: Falls es die IMT-Zugangsdaten sind, nur an den VPN-Dienst über `environment:`. Alles andere
  (zweiter Faktor, Zertifikat, Gruppe) geht als Frage an den Nutzer. Die App loggt keine Werte.
- Sicherheit: Capabilities minimal und begründet; keine anderen Dienste im Tunnel; Backoff bei gescheitertem
  VPN-Login, keine Endlosschleife.
- Lieferumfang: ein neuer spec-Abschnitt, Plan `vpn.md` (VPN-Tests, Schritte, Docker-Abnahme ohne echtes VPN,
  Risiken, Live-Checks, DoD), Entscheidungen ab D430 und diese Datei.
- Grenzen: nur Doku, kein Produktcode; keine Verbindung zum Uni-VPN oder zu anderen Uni-Systemen; Commit auf dem
  Branch, kein Merge, keine Tags; Doku-Tests und `check-contracts`.

Abnahmekriterien der Spec-Phase:

- Jede Regel (Umfang, Schalter, Rechte, Zugangsdaten, Fehlerbild, Wiederholung, Logs, Netz) hat Bedingung, Folge und
  Tests.
- Jede Ausformung außerhalb der Nutzerentscheidung ist provisorisch und mit Optionen festgehalten.
- `git diff --check` ist sauber, `check-contracts` meldet 0 Befunde, die Doku-Tests sind grün.

## Abschluss

- **Basis-Commit:** d4f5613 (`main`), Tag `pkg/vpn-spec/start`; Branch `docs/vpn-spec`, Worktree
  `.local/agents/worktrees/vpn-spec`.
- **Belege (Drafter, 2026-11-08):**
  - Referenz `/workspace/aswe-ws2627` 229be28, nur gelesen: `compose.yml`, `vpn/Dockerfile`, `vpn/.dockerignore`,
    `vpn/start_vpn.sh`, `vpn/upb_linux_udp_full.ovpn` (Zertifikatsblock nicht ausgegeben), `README.md`,
    `AGENTS.md`, `.devcontainer/runtime/entrypoint.sh`, `docs/ssh-socks-proxy.md`, Commit 80498ff.
  - Code `main` d4f5613: `compose.yaml`, alle Dienst-Compose-Dateien, `template.env`, `net/transport.py`,
    `net/client.py`, `net/response.py`, `net/rules.py`, `env_checks.py`, `validate_env.py`,
    `tests/test_template_env.py`, `tests/test_compose_contract.py`.
  - Keine Verbindung zu Uni-Systemen, kein Image gezogen. Befunde im Plan §2 (B1–B14), Notiz
    `.local/agents/research/vpn-aswe.md`.
- **Kernbefund:** Das Uni-VPN ist OpenVPN mit einem Netzwerkzertifikat (PKCS#12 plus Importpasswort), nicht mit den
  IMT-Zugangsdaten. Die Referenz tunnelt im VPN-Container alles und wählt den einen Host per `socat`-Weiterleitung
  und `/etc/hosts`. Das passt nicht zum Sync: Er läuft ohne root und `read_only`, und D373 griffe nicht.
- **Ergebnis:**
  - spec §6.2 (neu), Nachträge in §1, §2 (Garantie 2 und 3), §8 (E24) und §9 (O29).
  - request-policy.md: Nachtrag VPN (nur Netzweg, Regeln unverändert).
  - Plan [vpn](vpn.md) mit VPN1–VPN11, Docker-Abnahme A0–A13 und Live-Checks L-VPN1–L-VPN6.
  - D430–D439, Fragen F-VPN1–F-VPN3.
- **Empfehlung:** Variante (a2): Der Sync teilt den Netz-Namespace des Dienstes `vpn`; nur Hostrouten für ViMP
  laufen in den Tunnel, mit `unreachable`-Routen als Sperre ohne Tunnel. Eingeschaltet wird über `COMPOSE_FILE`.
  Profile scheiden aus, weil sie `network_mode` des Syncs nicht setzen können.
- **Abweichungen vom Auftrag (Drafter):**
  - request-policy.md erhält einen kurzen Nachtrag. Grund: Garantie 2 verweist auf diese Datei, und der neue Netzweg
    samt OpenVPN-Gegenstelle gehört in den Sicherheitsvertrag. Die Regeln selbst ändern sich nicht.
  - `template.env`, README und AGENTS.md sind in dieser Phase nicht geändert. Grund: Der Wortlaut steht im Plan §12.
    Die AGENTS.md-Änderung hängt an F-VPN1, und die Vorlagentests verlangen Gleichheit mit Compose und
    `env_checks`.
  - Neue Grenze gefunden: Die VPN-Zugangsdaten sind nicht die IMT-Zugangsdaten. Sie in die `.env` zu legen, erweitert
    D57. Deshalb geht F-VPN1 an den Nutzer und blockiert die Umsetzung.
- **Entscheidungen:** D430 entschieden (Nutzer 2026-11-08); D431–D439 provisorisch.
- **Fragen an den Nutzer:** F-VPN1 (Zertifikat und Passwort in der `.env`), F-VPN2 (eine Verbindung je Person;
  Dauerverbindung oder Zeitfenster), F-VPN3 (nur ViMP oder alles).
- **Proben (Drafter, 2026-11-08, auf dem gestagten Entwurf):**
  - `git diff --cached --check` ist sauber; `rename_to_english.py check` und `check-contracts` melden je 0 Befunde.
  - `tests/test_contract_docs.py`, `tests/test_english_contracts.py`, `tests/test_repository_layout.py`,
    `tests/test_template_env.py`, `tests/test_compose_contract.py`, `tests/test_architecture.py` und
    `tests/test_rename_to_english.py`: 168 passed.
  - `packages/core/tests/test_run.py` und `packages/core/tests/output/test_pilot_report.py`: 54 passed.
  - Die übrigen Tests, die Doku lesen (`storage/test_paths.py`, `net/test_policy_rules.py`,
    `secret/test_channels.py`, `output/test_links.py`): 593 passed.
  - Vorher, auf d4f5613: gleiche Doku-Tests 168 passed, beide Prüfungen 0.
- **Review-Runden:** ausstehend.
