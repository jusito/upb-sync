# Plan operator-config-spec: Spec-Phase für Betreiberkonfiguration, Nummerierung und Konsolenlogs

Status: Spec-Phase 2026-11-05, Freigabe nach D71 · Umsetzung: [operator-config](operator-config.md) · Grundlage:
[decisions.md](../decisions.md) D170–D176 (neu); Root-Annahmen in D170–D172, D174 und D175 provisorisch.

## Auftrag

Nutzer (Chat, 2026-11-05, über den Root; wörtlich):

1. „Und ich möchte im .env noch eine Variable für Anzahl synchronisierter Semester, aktuell 1. Und eine Variable mit
   der man zusätzliche extra Kurse wählen kann, z.B. synchronisierte Semester 1 + ein Modul von einem anderen
   Semester.“ Vorschlag des Root im Chat: `SYNC_SEMESTERS=1` und `SYNC_EXTRA_COURSES=` (Liste von PANDA-Kurs-IDs)
   (D170–D172).
2. „Außerdem in der template.env sollte klar werden welche man wirklich konfigurieren muss und welche nicht. D.h.
   einkommentiert -> wichtig um gesetzt zu werden, auskommentiert + default = optional mit Standardwart zur Erkennen
   und Erklärung was man hier setzen kann.“ (D173)
3. „Manche Module haben eine eigene Nummerierung z.B. Real World Crypto Engineerung, diese ist umgekehrt d.h. unten
   ist 00 und dann 01. Wie gehen wir am besten damit um? Regex auf den Namen und beim match keinen prefix?
   Vorschläge?“ Der Root schlug A (je Name), B (je Ordner, empfohlen) und C (Umkehrung erkennen, abgeraten) vor; der
   Nutzer hat nicht geantwortet (D174).
4. „Und ich habe es gerade mal laufen lassen, ich würde mir wünschen das die logs wirklich die docker logs enthalten
   oder dieselben infos, stattdessen musste ich sie explizit exportieren was ich wünsche was automatisch passiert. In
   welcher form auch immer in den reguläten logs ordner.“ Kontext: eigenes Skript des Nutzers mit
   `docker compose logs <dienst>` je Dienst nach `.local/export/docker_logs/<dienst>.log`. Vorschlag des Root im
   Chat (nicht bestätigt): Startwrapper je Dienst, der stdout und stderr nach `logs/<dienst>/console-<datum>.log`
   kopiert, mit Größengrenze und Rotation (D175, D176).
5. Regel des Nutzers 2026-11-04: „Wenn du Blocker hast nimmst du erst mal dein recommended oder simpelste Variante
   an, implementierst das und fragst mich nachher.“ (Grundlage der provisorischen Annahmen; Zitat bei D142)

Vorgaben des Root (Auftrag 2026-11-05 und Antwort auf den Handoff-Check):

- Lieferung gestaged, kein Commit: `decisions.md` ab D170 (D160–D169 für ein paralleles Paket frei), Delta in
  `spec.md`, Umsetzungsplan `operator-config.md` mit Tests, diese Datei. Nur Doku.
- Plan gegen den Stand nach `feat/user-decisions` (entfernt `SYNC_DRY_RUN`, `VIDEO_MAX_MIB`, `submissions/`, ändert
  `template.env` und Compose); dieselben Spec-Passagen möglichst nicht ändern.
- Zu 1: Zählung der Semester, Bestand herausfallender Kurse, Zusammenspiel mit `PANDA_COURSE` und Kalender,
  Prüfung in `validate-env`, unbekannte oder nicht zugängliche IDs. Herausfallende Kurse: provisorisch mit Optionen;
  Empfehlung nach D154 („das Projekt spiegelt, es sichert nicht“) normale Löschregeln, Hinweis, dass AP G nicht
  umgesetzt ist. Namen und Semantik sind Root-Annahmen, der Wunsch ist der des Nutzers.
- Zu 2: Regel und Test, dass jede von Compose übergebene Variable in der richtigen Form in der Vorlage steht.
- Zu 3: B provisorisch mit A, B, C; Regex genau; Kollisionen, Umbenennen über das Platzierungsjournal, Stabilität.
- Zu 4: provisorisch mit Optionen (A Wrapper, B Anwendung); Secrets in Logs sind ausgeschlossen: Ist ein ungefiltertes
  Kopieren unsicher, „A mit Filter“ oder B empfehlen und kennzeichnen. Schreibgeschützte Container, Volume `logs`,
  Init-Container.
- Systematische Tests: Umbenennen über das Journal mit Kill-Punkten, Secret-Prüfung der Konsolenlogs.
- Keine Requests an PANDA, PAUL oder Uni-Seiten; `.env`, `panda.examples/`, HAR-Dateien und `.local/export/` nicht
  lesen.

Abnahmekriterien der Spec-Phase:

- Jede Vertragsänderung beruht auf einem der Zitate oben oder ist als „provisorisch — Annahme des Root“ markiert.
- Die Analyse der stderr-Kanäle ist mit Code-Stellen belegt; die Empfehlung schließt ungeprüfte Ausgabe in `logs/` aus.
- Der Plan enthält Kill-Punkt-Tests für das Umbenennen beim Wechsel der Nummerierung und Secret-Tests für die
  Konsolendatei.
- `git diff --cached --check` sauber; `check-contracts` 0 Befunde; Doku-Tests grün.

## Abschluss

- **Basis-Commit:** 080a7c9 (`main`), leichter Tag `pkg/operator-config-spec/start`; Branch
  `docs/operator-config-spec`, Worktree `.local/agents/worktrees/operator-config-spec`.
- **Belege (Drafter, 2026-11-05):** Code `main` 080a7c9 (Plan operator-config §2 B1–B9); geschwärzte Kopie
  `samples/rwce-exercise04/Kurs_ L.079.05704 Real World Crypto Engineering(in English) _ PANDA.html` (Abschnittstitel,
  D174); Stand von `feat/user-decisions` 6dc9586 und `docs/plans/user-decisions.md` (nur gelesen).
- **Proben (Drafter, 2026-11-05, auf dem gestagten Entwurf):** `git diff --cached --check` sauber; `check-contracts` 0
  Befunde (vorher 2 wegen alter D77-Namen im Plan, umformuliert); `tests/test_contract_docs.py`,
  `tests/test_repository_layout.py`, `tests/test_english_contracts.py` 26 passed; volle Suite (`uv run pytest -q`)
  3435 passed. Nach Runde 1: `git diff --cached --check` sauber, `check-contracts` 0 Befunde, dieselben Doku-Tests
  26 passed. Nach Runde 2: `git diff --cached --check` sauber, `check-contracts` 0 Befunde, dieselben Doku-Tests
  26 passed. Nach Runde 3, Runde 4 und Runde 5 ebenso (0 Befunde, 26 passed).
- **Review-Runden:**
  - Runde 1 (Codex über den Root, 2026-11-05, `.local/agents/reviews/operator-config-spec-r1.json`, auf Indexbaum
    `0cb3248`): nicht freigabefähig, 1 high, 2 medium; Semesterfenster, D172, Regex und Ausnahmen, Kill-Punkte des
    Journals und D95 ohne Befund. Eingearbeitet:
    - OC-R1 (high) D176 schützte `logging` vor und nach einem Lauf nicht: Ohne Root-Handler legt `logging.warning`
      selbst einen `StreamHandler` an; Codex reproduzierte `WARNING:root:SYNTHETIC_TOKEN…` trotz ersetzter Kanäle und
      `lastResort=None`. Jetzt: Wächter-Handler am Root-Logger ab dem ersten Schritt, Rückkehr zu ihm am Laufende
      statt leerem Root-Logger. D176, spec §7.1, Plan §6.3, OC15.
    - OC-R2 (medium) Vorlagentest verglich Prüfergebnisse statt Standardwerte: Jetzt Vergleich der Zeichenketten
      Vorlage = Compose = `env_checks.DEFAULTS` und gleiches Leseergebnis der Dienste; Selbsttest mit abweichendem,
      aber gültigem Standard. D173, spec §6, Plan §4, OC7.
    - OC-R3 (medium) `validate-env` lief als 1000 und konnte mit anderem `SYNC_UID` nie schreiben: Jetzt `user:` wie
      die Dienste, Schreiben nur ohne root und bei eigenem `logs/`; Fehlerfall vor der ersten Initialisierung bleibt;
      Docker-Abnahme mit `SYNC_UID=1234`, `0`, `abc`. D175 (4), spec §7.1, Plan §6.2, R7, §10, OC16.
  - Runde 2 (Codex über den Root, 2026-11-05, auf Indexbaum `4d53e8f`): OC-R1 bis OC-R3 behoben; nicht
    freigabefähig, 1 high, 1 medium, dazu Umfang von D176. Eingearbeitet:
    - OC-R4 (high) Metadaten der Wächterkanäle (leeres Register) konnten ein Secret in die Konsolendatei tragen:
      `_location_from_logger_name` bereinigt nur Zeichen; Probe `location=httpx.SYNTHETIC_LOGGER_SECRET:log`. Jetzt
      `location` nur aus geschlossener Menge (bekannte Logger, eingebaute Warnungsklassen, geprüfte eigene Module,
      sonst `other:…`), für Wächter- und Laufkanäle. D176, spec §7.1, Plan §6.3, OC15.
    - OC-R5 (medium) R7 behauptete ohne Beleg, Dockers Fehler nenne nur die UID: Behauptung entfernt; Rest genau
      beschrieben (nur Dockers Ausgabe beim Operator, nichts gespeichert, Fehlkonfiguration nötig), README-Hinweis
      „nur Zahlen“, Optionen (a)–(c) mit Empfehlung (a), Docker-Abnahme mit synthetischem Markerwert. D175 (4), Plan R7,
      §10.
    - Umfang D176: Rohe Schreibwege (`StreamHandler` fremder Bibliotheken, `print` auf stderr,
      `traceback.print_exc()`, `os.write(2, …)`, `faulthandler`, C-Code) umgehen die Kanäle. Zusage auf „Konsolendatei
      nur mit geprüften Zeilen“ begrenzt, Rest in `docker logs` dokumentiert; Architekturtest gegen rohe
      stderr-Wege im eigenen Code. D176, spec §7.1, Plan §1, §6.3.
  - Runde 3 (Codex über den Root, 2026-11-05, auf Indexbaum `7e2615e`): OC-R1 bis OC-R3 und OC-R5 behoben; OC-R4
    weiter offen mit einer reproduzierten Lücke: Die Modulprüfung fragte nur, ob der genannte Modulname in
    `sys.modules` steht, nicht, ob der Frame dessen Globals benutzt; `exec("def SYNTHETIC_EXCEPTION_SECRET(): …",
    {"__name__": "upb_sync_core.output.log"})` ergab `location=upb_sync_core.output.log:SYNTHETIC_EXCEPTION_SECRET`.
    Eingearbeitet: Hook-Kanäle geben nie einen Funktionsnamen aus, nur `<modul>:exception`; validiert ist ein Modul nur
    bei `frame.f_globals is vars(sys.modules[name])` und segmentgenauer eigener Wurzel; Fangstellen behalten den
    Funktionsnamen nur bei `__code__`-Identität. D176, spec §7.1, Plan §6.3, OC15 (Reproduktion als Test).
  - Runde 4 (Codex über den Root, 2026-11-05, auf Indexbaum `f30fd73`): OC-R4 weiter offen: ein unter eigenem
    Paketnamen in `sys.modules` eingesetztes Modul (`upb_sync_core.SYNTHETIC_MODULE_SECRET`, Funktion per `exec` in
    dessen Globals) bestand jede Identitätsprüfung und ergab `…SYNTHETIC_MODULE_SECRET:exception` bzw. `…:fail`.
    Eingearbeitet, statisch statt zur Laufzeit: Hook-Kanäle geben nur `<erstes Segment>:exception` aus der festen
    Liste bzw. `other:exception` aus; Fangstellen geben `modul:funktion` nur aus, wenn das Paar in
    `KNOWN_LOCATIONS` steht (versioniertes `frozenset`, per AST aus dem Quellbaum erzeugt, Drift-Test). Die festen
    `location=`-Literale bleiben. D176, spec §7.1, Plan §6.3, OC15 (Reproduktion als Test).
  - Runde 5 (Codex über den Root, 2026-11-05, auf Indexbaum `1429e5d`): freigabefähig; OC-R1 bis OC-R5 behoben,
    Ausgabemenge geschlossen bestätigt (10 000 Namensproben; modellierter AST-Sammler: 967 Paare aus 91 Dateien).
    Ein Befund low:
    - OC-R6 (low) Gegenprobe in OC15 erwartete im Hook-Kanal noch `<modul>:exception`; nach §6.3 gilt dort
      `<erstes Segment>:exception`, an der Fangstelle das gelistete `modul:funktion`. Erwartung korrigiert; OC15 auf
      weitere Erwartungen mit vollem Modulpfad im Hook-Kanal durchgesehen, keine weitere gefunden. Plan OC15.
- **Abnahme:** _offen_
- **Nutzerentscheidungen:** D173 (Regel) entschieden; D170–D172, D174, D175 provisorisch, dem Nutzer nachträglich
  vorzulegen; _Antworten offen_.
