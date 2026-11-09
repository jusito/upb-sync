# Plan readme-slim: README für Menschen, `PANDA_COURSE` entfällt

Status: kleines Doku- und Konfigurationspaket 2026-11-09 · Branch `docs/readme-slim` · Basis `main` 9dbf55d
(`pkg/readme-slim/start`).

## Auftrag

Nutzer (Chat, 2026-11-09, über den Root):

- A) „README.md sollte für menschen. 1. Quickstart 2. Features 3. notable refs. Vermutlich weniger als 50 Zeilen, Rest
  bitte in docs übertragen falls überhaupt notwendig.“
- B) Zu den Zeilen „# Optional: Pilot mit genau einem PANDA-Kurs (positive Kurs-ID), nur mit SYNC_SOURCE=panda.
  # PANDA_COURSE=“ in `template.env`: „das scheint mir, dass es nicht mehr benötigt wird.“ Lesart des Root, dem Nutzer
  genannt, ohne Widerspruch: die Env-Variable `PANDA_COURSE` ganz entfernen (`template.env`, Compose,
  `validate-env`/`env_checks`, Startskript, README, Spec, Tests); der Handlauf
  `docker compose run --rm sync --source panda --course <id>` bleibt.

Abnahmekriterien (Root): README unter 50 Zeilen mit Einleitung, Quickstart, Features, Notable refs; Betriebswissen,
das die Spec nicht schon trägt, in einem neuen `docs/operations.md`, gegen die Spec entdoppelt, Veraltetes entfällt;
kein Verweis auf verschwundene README-Stellen; Tests, die README-Inhalte schützen, ziehen mit, statt zu verschwinden.
`PANDA_COURSE` Test zuerst (rot, dann grün), Entscheidung D500; ein alter Eintrag in der `.env` bricht nichts.

## Vorgehen

1. **B, Test zuerst:** Tests in `test_start_sync.py`, `test_env_checks.py`, `test_validate_env.py`,
   `test_compose_contract.py` auf den neuen Vertrag umgestellt (kein Check, kein Standard, keine Compose-Zeile, keine
   Vorlagenzeile; ein alter Wert wird ignoriert und von `validate-env` weder gemeldet noch geprüft). Danach Code:
   `env_checks` ohne `panda_course` und ohne Eintrag in `DEFAULTS`/`CHECKS`, `start_sync.py` liest nur `SYNC_SOURCE`,
   `services/sync/compose.yaml` und `services/util/compose.yaml` ohne `PANDA_COURSE`, `template.env` ohne die zwei
   Zeilen, `acceptance.py` ohne den leeren Wert. `locations.py` neu erzeugt. Spec §6 „entfällt mit D500“, D500 in
   `docs/decisions.md`, Live-Check L-VPN5 im Plan vpn auf `--course` umgestellt.
2. **A:** README neu (47 Zeilen). Der übrige Inhalt geht entdoppelt nach `docs/operations.md`: Dienste und Speicher,
   Konfiguration, Semesterfenster, Zeitplan und Handläufe, Pilot und F-Bericht, Löschen, Exit-Codes, Logs und
   Diagnose, Videos, Ablage, Abdeckung PANDA samt Live-Prüfungen L1′/L2′/L3, Fristen-Regeln, Kalender, Gerätesync,
   VPN, Fehlerbehebung (neu als Tabelle), Umstiege, Aufbau und Entwicklung. Details, die die Spec trägt, stehen dort
   nur noch als Verweis (spec §3.1, §3.3, §4, §5.5–§5.7, §6.2).
3. **Entfallen** (veraltet oder in Plänen vollständig): die Schritt-für-Schritt-Umstiege auf UPB Sync (Plan repo-layout
   §10) und auf englische Namen (Plan english-contracts §5), der Rückweg nach D152, die Einzelschritte der
   Bestandsumstellung (Plan readability), das einmalige Neuschreiben des Kalenders, der Pilot über `PANDA_COURSE`.
   Die Umstiege sind in `docs/operations.md` § Umstiege auf Verweise verdichtet.
4. **Verweise:** Keine Datei des Repositorys verlinkt README-Anker (`README.md#` ohne Treffer). Die Spec nannte das README an
   neun Stellen; sie zeigen jetzt auf `docs/operations.md`. L-VPN2 im Plan vpn verwies auf einen Befehl „im README“,
   den es dort nie gab; er zeigt auf spec §6.2. Historische Pläne bleiben unverändert.
5. **Tests der Doku:** `tests/test_repository_layout.py` erlaubte den Markerblock alter Namen im README nur unter
   „## Umstieg auf UPB Sync“. Der Block ist entfallen; `MARKED` enthält nur noch `docs/spec.md`, der Selbsttest prüft,
   dass Marker im README jetzt ein Befund sind. Weitere Tests lesen keinen README-Inhalt (`test_contract_docs.py` liest
   die Spec, `test_template_env.py` die Vorlage).

## Abschluss

- **Auftrag:** siehe oben (Nutzerzitate 2026-11-09; Lesart des Root zu B).
- **Basis-Commit:** 9dbf55d (`main`, `pkg/readme-slim/start`).
- **Rot/Grün B:** nach Umstellung der Tests, vor der Codeänderung: 8 failed, 459 passed (die drei Fälle von
  `test_panda_course_is_gone_and_ignored_d500`, `test_one_named_check_per_variable`, `test_panda_course_is_gone_d500`
  in `test_env_checks.py` und `test_compose_contract.py`, `test_left_over_panda_course_is_ignored_d500`,
  `test_validate_env_checks_every_variable_with_the_expression_of_its_user_cs18`); danach 467 passed.
- **Alter Eintrag in der `.env`:** Compose gibt `PANDA_COURSE` keinem Dienst; `validate-env` prüft nur die Variablen
  aus `env_checks.CHECKS`, die Compose ihm einzeln übergibt, und kennt unbekannte Namen nicht. Probe im /tmp-Klon mit
  `.env` `PANDA_COURSE=12345`, `SYNC_SOURCE=panda`: `docker compose config --format json` enthält `PANDA_COURSE` nicht
  (0 Treffer). In `docs/operations.md` § Umstiege beschrieben, samt der Folge für einen als Dauerbetrieb eingestellten
  Pilot.
- **Abnahme:** siehe „Prüfungen“ unten.
- **Review-Runden:**
  - Runde 1 (Codex, auf 66b3c57): freigabefähig, zwei Befunde medium, beide behoben.
    - RS-R1 [medium] README Z. 5 versprach „Auf den Uni-Systemen ändert der Sync nichts“; die Request-Policy erlaubt
      aber Markierungen „angesehen“ und Abschluss sowie nach D461 das Kopieren von PDF-Stempeldateien. Behoben: Das
      README verspricht nur, dass der Sync nie für den Nutzer handelt (keine An- oder Abmeldung, Abgabe, Beiträge,
      Einstellungen), und verweist für die Nebenwirkungen des Lesens auf `docs/nebenwirkungen.md` und die
      Request-Policy.
    - RS-R2 [medium] Der Quickstart startete sofort `docker compose up -d`, der Pilot stand nur danach als Alternative;
      die Spec verlangt den erfolgreichen Pilot vor dem Gesamtstart. Behoben: Der Befehlsblock startet erst
      `encode-videos`, dann den Pilot für einen Kurs, erst danach `docker compose up -d`; `docs/operations.md`
      § Pilot und F-Bericht nennt dieselbe Reihenfolge.
- **Nutzerentscheidungen:** D500.

### Prüfungen

Geprüft auf 3e20cac (Baum vor diesem Abschluss-Commit; dieser ändert nur die Plandatei), venv im `PATH`:

- Suite `PYTHONDONTWRITEBYTECODE=1 python -m pytest -q -p no:cacheprovider`: 5725 passed (18 min).
- `rename_to_english.py check` und `check-contracts`: je 0 Befunde. `generate_locations.py --check`: 0 (zuvor 1, weil
  `env_checks:panda_course` entfiel; mit `--write` neu erzeugt, b432e62).
- `docker compose config --quiet` in einem Klon unter `/tmp` (nicht im Hauptcheckout): ohne `COMPOSE_FILE` 0, mit
  `COMPOSE_FILE=compose.yaml:services/vpn/compose.yaml` 0; mit synthetischer `.env` `PANDA_COURSE=12345` enthält
  `config --format json` kein `PANDA_COURSE`.
- `git diff --check main...HEAD`: leer. README 47 Zeilen (nach Runde 1: 49), `docs/operations.md` 394 Zeilen; Links
  und Anker beider Dateien per Skript geprüft.
- Keine Docker-Abnahme: das Paket ändert keine Images; Compose ändert sich nur um je eine Umgebungszeile.
- Nach Runde 1 (nur README, `docs/operations.md` und diese Plandatei geändert): `tests/test_contract_docs.py` und
  `tests/test_repository_layout.py`: 14 passed; `rename_to_english.py check` und `check-contracts`: je 0 Befunde;
  `git diff --check main...HEAD` und für den Arbeitsbaum: leer.
