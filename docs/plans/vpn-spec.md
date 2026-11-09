# Plan vpn-spec: Spec-Phase optionales Uni-VPN für ViMP

Status: Spec-Phase 2026-11-08, Freigabe nach D71 · Umsetzung: [vpn](vpn.md) · Grundlage:
[decisions.md](../decisions.md) D430, D431, D434, D438 (Nutzer, entschieden 2026-11-08), D432, D433, D435–D437, D439, D440 (provisorisch; D440
Entscheidung des Root nach Codex-Review Runde 1); Code `main` d4f5613.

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
  - D430–D440 (D440 nach Review-Runde 1), Fragen F-VPN1–F-VPN3.
- **Empfehlung:** Variante (a2): Der Sync teilt den Netz-Namespace des Dienstes `vpn`; nur Hostrouten für ViMP
  laufen in den Tunnel. Ohne Tunnel geht ViMP direkt wie ohne VPN (D440, seit Review-Runde 1; der erste Entwurf
  sperrte den Direktweg mit `unreachable`-Routen). Eingeschaltet wird über `COMPOSE_FILE`.
  Profile scheiden aus, weil sie `network_mode` des Syncs nicht setzen können.
- **Abweichungen vom Auftrag (Drafter):**
  - request-policy.md erhält einen kurzen Nachtrag. Grund: Garantie 2 verweist auf diese Datei, und der neue Netzweg
    samt OpenVPN-Gegenstelle gehört in den Sicherheitsvertrag. Die Regeln selbst ändern sich nicht.
  - `template.env`, README und AGENTS.md sind in dieser Phase nicht geändert. Grund: Der Wortlaut steht im Plan §12.
    AGENTS.md ändert sich zusammen mit der Umsetzung (Schritt 1, nach F-VPN1 (A)), und die Vorlagentests verlangen
    Gleichheit mit Compose und `env_checks`.
  - Neue Grenze gefunden: Die VPN-Zugangsdaten sind nicht die IMT-Zugangsdaten. Sie in die `.env` zu legen, erweitert
    D57. Deshalb ging F-VPN1 an den Nutzer; inzwischen entschieden (siehe unten).
- **Nutzerentscheidung F-VPN1 bis F-VPN3 (2026-11-08, über den Root, wörtlich):** „VPN, ja sollte erst mal passen.“ Gelesen als Annahme der
  Empfehlungen:
  - F-VPN1 (A): Zertifikat als Base64 und Importpasswort in der `.env`, nur an `vpn` und `validate-env`;
    Sichtbarkeit in `docker inspect` als bekannte Grenze. Das erweitert D57 um genau diese zwei Werte; der
    AGENTS.md-Wortlaut steht im Plan vpn §12 und wird in Umsetzungsschritt 1 eingepflegt.
  - F-VPN2 (A): Dauerverbindung.
  - F-VPN3: nur ViMP durch den Tunnel.
  - Festgehalten in D431, D434, D438 (jetzt entschieden), F-VPN1–F-VPN3, spec §6.2, Plan (Kopf, §4, §11, §12,
    §13 (R1), §14, §15) und im request-policy-Nachtrag.
- **Entscheidungen:** D430, D431, D434, D438 entschieden (Nutzer 2026-11-08); D432, D433, D435–D437, D439
  provisorisch; D440 provisorisch (Entscheidung des Root 2026-11-08 nach Review-Runde 1).
- **Fragen an den Nutzer:** F-VPN1 (Zertifikat und Passwort in der `.env`), F-VPN2 (eine Verbindung je Person;
  Dauerverbindung oder Zeitfenster) und F-VPN3 (nur ViMP oder alles) sind entschieden (2026-11-08, siehe oben).
  Offen bleiben nur Fakten (O29, Live-Checks).
- **Proben (Drafter, 2026-11-08, auf dem gestagten Entwurf):**
  - `git diff --cached --check` ist sauber; `rename_to_english.py check` und `check-contracts` melden je 0 Befunde.
  - `tests/test_contract_docs.py`, `tests/test_english_contracts.py`, `tests/test_repository_layout.py`,
    `tests/test_template_env.py`, `tests/test_compose_contract.py`, `tests/test_architecture.py` und
    `tests/test_rename_to_english.py`: 168 passed.
  - `packages/core/tests/test_run.py` und `packages/core/tests/output/test_pilot_report.py`: 54 passed.
  - Die übrigen Tests, die Doku lesen (`storage/test_paths.py`, `net/test_policy_rules.py`,
    `secret/test_channels.py`, `output/test_links.py`): 593 passed.
  - Vorher, auf d4f5613: gleiche Doku-Tests 168 passed, beide Prüfungen 0.
  - Nach Runde 1 und der Nutzerentscheidung (gestagt, 2026-11-08): `git diff --cached --check` sauber; `check` und
    `check-contracts` je 0; alle oben genannten Tests zusammen 815 passed.
  - Nach Runde 2 (gestagt, 2026-11-08): `git diff --cached --check` sauber; `check` und `check-contracts` je 0;
    dieselben Tests 815 passed.
- **Review-Runden:**
  - **Runde 1 (Codex, 2026-11-08, auf 45adb9c; eingearbeitet zusammen mit der Nutzerentscheidung oben):** Urteil: nicht freigabefähig. Es gab zwei Befunde high und zwei
    medium; alle sind eingearbeitet.
    - **VPS-R1 (high), Startfenster:** Die `unreachable`-Routen entstehen erst im Container `vpn`. Ein Sync, der vorher
      oder in der Lücke zwischen Auflösung und Route startet, geht direkt; das Versprechen „kein stiller Rückfall“
      hält dann nicht.
    - **VPS-R2 (high), DNS und IPv6:** Neue oder andere DNS-Antworten und AAAA-Adressen umgehen die Sperrrouten.
    - **Lösung für VPS-R1 und VPS-R2:** geänderter Vertrag nach Entscheidung des Root (D440, provisorisch). Das
      Versprechen entfällt, und es gibt keine `unreachable`-Routen mehr.
      - Steht der Tunnel, gehen die bekannten ViMP-Adressen durch ihn (Hostrouten, je Runde bestmöglich neu
        aufgelöst).
      - Steht er nicht, oder ist eine Adresse unbekannt, geht der Sync direkt wie ohne VPN. Ein Fehler zeigt sich
        dann wie heute als `connect_error` bzw. D373.
      - Kein anderer Host geht durch den Tunnel (`route-nopull`, nur Hostrouten).
      - Durch den Tunnel geht ViMP nur über IPv4; ein AAAA-Weg geht direkt.
      - **Begründung:** Eine verlässliche Sperre bräuchte eine Sperre vor dem Syncstart, erzwungenes DNS und eine
        IPv6-Behandlung; das ist viel Aufwand für wenig Nutzen. ViMP-Inhalte sind öffentlich, ein Direktweg ist kein
        Sicherheitsproblem. Heute wird er nur abgewiesen, und nach Aufhebung der Sperre ist er der gewünschte Weg.
        Damit ist kein Fenster mehr ein Vertragsbruch.
      - **Geändert:** spec §6.2 („Zweck und Umfang“, „Verbindung und Fehlerbild“), E24, O29; D431, D435, D437, D440
        (neu); Plan §1, §3.1, §5.2, §5.3, §7, §8 (A3), §10 (VPN7), §11 (P3), §13 (R5, R7).
    - **VPS-R3 (medium):** Die 72-h-Frist war an das Ende eines OpenVPN-Prozesses gebunden („beginnt die 72 h neu ab
      jetzt“, Plan §5.2). Ein OpenVPN, der nach einem Abbruch lange intern wiederholt, hätte die Frist verschoben
      oder umgangen.
      - **Lösung:** Der Hook `report_vpn_state.sh down` (`--route-pre-down`) schreibt den tatsächlichen
        Verlustzeitpunkt nach `/run/vpn/lost-at`. Anker sind Start, HUP und jeder Verlust.
      - Der Überwacher prüft die Frist alle 10 s, in Runden wie in Pausen, über Prozessgrenzen hinweg, und beendet
        einen noch intern wiederholenden `openvpn`. Die eigenen Wiederholungen von OpenVPN bleiben über
        `connect-retry-max` begrenzt.
      - P8 und A5 decken den Fall „zuvor verbunden, danach erfolglose interne Wiederverbindungen“ ab.
      - **Geändert:** D435, spec §6.2, Plan §5.2 (Schritte und Zustandstabelle), §8 (A5, zweite Testfassung),
        §10 (VPN8, VPN9), §11 (P8).
    - **VPS-R4 (medium):** A3 verlangte `unhealthy` nach 20 s, der Healthcheck prüft aber nur alle 60 s.
      - **Lösung:** Marker und Zeilen werden getrennt vom Healthstatus geprüft. Die Grenzen für den Healthstatus
        folgen aus den Parametern des Produkt-Healthchecks: `healthy` ≤ `interval + timeout + 5 s` = 70 s nach dem
        Marker, `unhealthy` ≤ `retries × interval + timeout + 10 s` = 195 s nach seinem Entfernen.
      - `--retries=3` steht jetzt ausdrücklich im `HEALTHCHECK`.
      - **Geändert:** Plan §3.2, §8 (Zeitgrenzen, A2, A3).
    - **Hinweis Codex (ohne Nummer):** Werte aus `environment:` bleiben in `docker inspect` von `vpn` und
      `validate-env` sichtbar; `unset` ändert daran nichts.
      - **Lösung:** Die Grenze steht ausdrücklich in F-VPN1, D434, spec §6.2 und Plan §4 und A9. Option (B)
        (Compose-Secret-Dateien) nennt diesen Vorteil.
  - **Runde 2 (Codex, 2026-11-08, auf 6cf4457):** Urteil: freigabefähig. VPS-R1 bis VPS-R4 sind geschlossen. Zwei
    Befunde medium zum Wortlaut sind offen geblieben, beide eingearbeitet:
    - **VPS-R5 (medium):** „Kein anderer Host geht durch den Tunnel“ folgt nicht aus IP-Routing.
      - **Lösung:** Der Vertrag sagt nur noch, was das Routing leistet. Tunnelrouten gibt es nur für die aufgelösten
        ViMP-IPv4-Zieladressen; jeder andere Name mit derselben Adresse geht bei stehendem Tunnel ebenfalls durch
        ihn.
      - Probe P3 prüft das mit einem zweiten Namen (`vimp-alias.test`) auf dieselbe Zieladresse.
      - **Geändert:** spec §2 (Garantie 2), §6.2 („Zweck und Umfang“); D437, D440 (3); Plan §1 (2), §11 (P3).
    - **VPS-R6 (medium):** Der request-policy-Nachtrag beschrieb den Tunnel ohne die Grenzen aus D440.
      - **Lösung:** Er spricht jetzt von den bekannten ViMP-IPv4-Zieladressen bei stehendem Tunnel, sonst direkt nach
        D440 (Tunnel unten, Adresse unbekannt, IPv6). Die Adressgrenze aus VPS-R5 und der Bereich D430–D440 stehen
        darin.
      - **Geändert:** request-policy.md, Nachtrag VPN.
  - **Runde 3 (Codex, 2026-11-08, auf f8b8ca9):** Urteil: freigabefähig. VPS-R1 bis VPS-R6 sind geschlossen, es
    gibt keine neuen Befunde.
- **Integration von `main` (2026-11-08, Drafter):** `git merge --no-ff main` mit `main` 0fe65a2 (field-fixes-2,
  D410–D412), Merge-Commit `chore(vpn-spec): integrate main`.
  - Konflikt nur in `docs/decisions.md`: D410–D412 aus `main` und D430–D440 dieses Pakets standen an derselben Stelle.
    Gelöst in Zahlenfolge, beide Blöcke unverändert. `docs/spec.md` wurde ohne Konflikt zusammengeführt.
  - Nachgezogen: Plan vpn, Kopf und B7 (Zeilenangabe `net/response.py:12-28`; field-fixes-2 ergänzt dort
    `decoding_error`, die Klasse `connect_error` und D373 bleiben unverändert).
  - Proben auf dem gestagten Merge: `git diff --cached --check` sauber; ganze Suite `uv run pytest -q` 5389 passed;
    `check-contracts` und `check` je 0 Befunde.
