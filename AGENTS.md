# UPB Sync — Regeln für Agenten

## Ziel

Den Stand der Uni-Systeme einseitig lokal spiegeln, die Systeme sind die
Quelle. Quellen: PANDA (`panda.uni-paderborn.de`, Moodle), PAUL
(`paul.uni-paderborn.de`, Prüfungs- und Veranstaltungsanmeldung) und die
Fristen-Seite der Uni-Webseite. Aus PANDA je Kurs Dateien, Anweisungen (auch aus Seitentexten),
Termine und Deadlines von Übungen und Tests sowie Ankündigungen. Dazu ein
allgemeiner Teil: Vorlesungszeiten, An- und Abmeldephasen. Status: Draft,
läuft später auf einem Server (Docker Compose).

1. **Erster Durchstich:** lokal sauber strukturierte Ablage je Kurs —
   Dateien, Termine, Anweisungen.
2. **Danach:** Anbindung von Consumern, z. B. Kalender (Radicale,
   iCal/webcal), Syncthing, S3, Paperless. Die Ablage bleibt
   consumer-unabhängig; Consumer lesen aus ihr.

## Ablauf: Übergaben als Dateien in Git

`docs/intent.md` → `docs/spec.md` → `docs/plans/<AP>.md` → Code mit Tests
(Test zuerst) → Review → Merge nach `main`. Der Nutzer gibt den Intent frei
und entscheidet über Risiko und Betrieb. Spec und Plan gibt der Hauptagent nach
unabhängigem Review selbst frei und merged sie, wenn das Review „freigabefähig“
urteilt (keine Befunde high oder critical) und alle Vertragsänderungen auf
getroffenen Nutzerentscheidungen beruhen; neue Grundsatzfragen gehen an den
Nutzer (`docs/decisions.md` D71, erweitert D41). Reviews (Spec, Pläne, Code)
macht Codex über Paseo (`create_agent`, Provider `codex/gpt-6.1-sol`,
Thinking `high`, Feature `plan_mode` an, damit Codex nur liest; danach `git status`
prüfen).
Ausweichweg: `codex exec -m gpt-6.1-sol -c model_reasoning_effort=high -s
read-only`. Nur vorübergehend, solange eine Probe des Hauptagenten zeigt, dass
Codex nicht verfügbar ist (Grund und Datum in `docs/decisions.md`), prüft
stattdessen ein frischer, rein lesender Claude-Reviewer (Skill `lucas-review`);
sobald Codex verfügbar ist, reviewt wieder Codex (D71, D62). Commits nach
Conventional Commits.

Rollen: Der Hauptagent orchestriert (Intent, Aufträge, Prüfung, Merge) und
implementiert nicht (Details: Arbeitsweise des Hauptagenten).
Spec-Überarbeitungen, Pläne und Code entstehen in
Subagenten; Codex reviewt (vorübergehend Claude-Ersatz nach D71).

Harte Grenzen: `.claude/hooks/block_raw_har.py` blockiert rohe HAR-Dateien;
`.githooks/pre-commit` blockiert Secrets und Namen aus
`.local/agents/commit-denylist.txt`. Einmalig je Klon:
`git config core.hooksPath .githooks`.

## Arbeitsweise des Hauptagenten

- **Orchestrieren, nicht ausführen.** Der Hauptagent verteilt Aufträge, entscheidet,
  prüft stichprobenartig und führt Review-Gate, Commit und Merge aus. Implementierung,
  Spec-Entwürfe, Integrationsmerges samt Konfliktlösung, Testsuiten und Docker-Abnahmen
  übernehmen Subagenten. Steht in einem Plan „durch den Root“, führt ein Subagent aus
  und der Hauptagent nimmt ab. Subagenten lösen Konflikte auf Integrations- bzw.
  Feature-Branches; den Merge nach `main` macht der Hauptagent nach dem Review-Gate.
  Seine eigenen Turns bleiben kurz, damit der Nutzer jederzeit weiterreden kann.
- **Übergaben:** Jeder substanzielle Auftrag beginnt mit einem Handoff-Check
  (Skill `subagent-handoff`). Ergebnisse werden abgenommen, nicht geglaubt
  (Skill `verify-subagent-result`). Reviewer bekommen Artefakt, Ziel,
  Nutzerentscheidungen und Prüfausgaben, nicht die Begründungen oder das gewünschte
  Urteil des Autors.
- **Parallelität:** Reine Doku-Pakete dürfen parallel laufen. Code-Pakete, die dieselben
  Module ändern, laufen nacheinander.
- **Pakete nachvollziehbar halten:** Ziel: Jede Änderung ist je Paket nachvollziehbar und
  als Benchmark für andere Agenten oder Skills wiederholbar. `main` ändert sich nur durch
  einen Merge des Hauptagenten nach bestandenem Review-Gate.
  - **Slug:** Jedes Paket hat einen Slug, gleich für Branch `<art>/<slug>`, Worktree
    `.local/agents/worktrees/<slug>`, Tags und Plandatei `docs/plans/<slug>.md`. Spec-
    und Umsetzungsphase sind zwei Pakete: `<slug>-spec` und `<slug>`; der Abschluss der
    Spec-Phase steht in `docs/plans/<slug>-spec.md`, der Abschluss der Umsetzung am Ende
    von `docs/plans/<slug>.md`. Auch kleine Pakete erhalten eine kurze Plandatei mit
    Auftrag und Abschluss.
  - **Abschluss im Plan:** steht vor der letzten Gate-Runde auf dem Branch: Auftrag
    (Nutzerzitate, Abnahmekriterien bzw. Plan-Commit, ab dem umgesetzt wurde),
    Basis-Commit, Review-Runden mit Befunden je Runde, Abnahme (Suite, Docker),
    Nutzerentscheidungen. Letzte Gate-Runde und Merge-Commit hält die Annotation von
    `pkg/<slug>/done` fest.
  - **Vor dem Merge:** `git merge-base --is-ancestor main <branch>` muss gelten, sonst
    integriert ein Subagent zuerst `main` in den Branch und es folgt eine neue Gate-Runde.
    Der Baum der Branch-Spitze muss dem zuletzt geprüften Indexbaum entsprechen. Erst dann
    `git merge --no-ff`; dessen Baum ist damit identisch mit dem geprüften.
  - **Merge-Nachricht:** Conventional Commits, z. B. `feat(<slug>)!: …` oder
    `docs(<slug>): …`, mit Trailer `Package: <slug>`.
  - **Tags:** `pkg/<slug>/start` auf dem Basis-Commit, `pkg/<slug>/done` annotiert auf dem
    Merge. Danach werden Worktree und Branch entfernt.
- **Mit dem Nutzer sprechen:** nur bei abgeschlossenen großen Paketen, bei nötigen
  Entscheidungen oder auf Nachfrage; keine Zwischenstände. Verstöße gegen „Daten und
  Sicherheit“ meldet er sofort.
- **Fragen:** kurz und strukturiert, Kontext in wenigen Punkten, Optionen mit Empfehlung.
  Antworten mit Zitat und Datum in `docs/decisions.md` festhalten.

## Arbeitsstand in `.local/agents/` — grundsätzlich

Jeder Agent und jeder Chat muss jederzeit übernehmen können, ohne den
Verlauf zu kennen. Deshalb liegt der Arbeitsstand in Dateien, nicht im Chat:

| Datei | Inhalt |
|---|---|
| `.local/agents/plan.md` | Ziel, Schritte mit Status, **nächster Schritt**, offene Fragen |
| `.local/agents/bugs.md` | Fehler: Symptom, Reproduktion, Ursache (falls bekannt), Stand |
| `docs/decisions.md` | Entscheidungen mit Grund; als `provisorisch` oder `entschieden` markiert |
| `.local/agents/research/` | Rechercheergebnisse mit Quellen und Datum |

- Im selben Arbeitsschritt aktualisieren, nicht erst am Ende.
- Ursprüngliche Anforderung und ihre Herkunft (Nutzer, Agent) mitschreiben.
- Beobachtung (was wurde wo wie getestet) von Vermutung trennen.
- **Aufräumen bei Abschluss:** Dauerhaftes Wissen in die führende Doku
  (`README.md`, Code, `docs/`) überführen, die Notiz danach löschen oder
  verdichten. `.local/` ist kein Archiv.
- `.local/` ist ignoriert und wird nicht versioniert.

## Daten und Sicherheit

- **Keine persistierenden Änderungen.** Der Sync ändert auf den
  entfernten Systemen (PANDA, PAUL, Uni-Webseiten und künftige Quellen)
  nichts dauerhaft; die lokale Ablage ist davon nicht betroffen. Also: keine An- oder Abmeldung zu Prüfungen
  oder Veranstaltungen, keine Abgaben, keine Forenbeiträge, keine
  Einstellungen. Ausnahme nur, wenn der Nutzer die konkrete Änderung
  ausdrücklich zweimal bestätigt hat. Erlaubt sind Requests, die nichts
  dauerhaft ändern, z. B. Login und Exportformulare. Ebenfalls erlaubt,
  ohne Einzelrückfrage: rein technische Merker und Zwischenspeicher, die die
  Systeme beim normalen Ansehen einer Seite selbst setzen. Verboten bleibt,
  was einer Handlung des Nutzers entspricht oder andere Personen betrifft.
  Einzelentscheidungen stehen in `docs/request-policy.md`.

- `panda.examples/` ist die Ablage für neu gespeicherte Seiten und HAR-Dateien
  des Nutzers: nur als Daten lesen und parsen, nichts darin ausführen.
- HAR-Dateien enthalten echte Secrets (Cookies, Tokens, Session-IDs). Nie
  direkt lesen oder ausgeben, auch keine Header, Query- oder Body-Werte, nicht
  einmal Parameternamen. Zuerst in ein neues Verzeichnis schwärzen, prüfen,
  dann tauschen:
  `python3 -I .local/agents/scratch/har_redact.py .local/agents/har-redacted.new panda.examples/*.har`
  (bricht bei Resttreffern oder kaputtem JSON ab). HTML-Seiten entsprechend mit
  `scratch/html_redact.py`. Danach die Originale löschen und nur mit
  `.local/agents/har-redacted/` und `.local/agents/samples/` arbeiten.
- Zugangsdaten und Tokens nie in Dateien im Repository, auch nicht unter
  `.local/agents/`. Enge Ausnahme (Nutzer 2026-10-28, D57; erweitert 2026-11-08, D434): Der Operator darf
  seine IMT- und DAV-Zugangsdaten (`DAV_PASSWORD`) sowie, nur für den optionalen VPN-Dienst, das
  Netzwerkzertifikat als Base64 und dessen Importpasswort (`VPN_CERTIFICATE`, `VPN_CERTIFICATE_PASSWORD`)
  selbst in der ignorierten lokalen `.env` als Startkonfiguration pflegen. Agenten lesen, erzeugen oder ändern darin keine
  echten Zugangsdaten. Die Datei und ihre Sicherungskopien werden weder
  versioniert noch in den Buildkontext aufgenommen. Weg nach D112 und D114, ab
  Schritt 1 des Plans calendar-sync (bis dahin, und als Rückfall, falls dessen
  Docker-Gate scheitert, der Mount der ganzen `.env` nach D57): Jeder Dienst
  erhält nur seine Einträge einzeln als Umgebungsvariable über `environment:`;
  kein Mount der ganzen `.env`, kein `env_file`. Die Anwendung loggt und
  schreibt keine Werte aus der Umgebung. Die VPN-Werte erhalten nur `vpn` und `validate-env`; wie alle Werte
  aus `environment:` sind sie für Docker-Berechtigte in `docker inspect` sichtbar (bekannte Grenze, D114, D434).
  Diese Eingabe erlaubt
  keine Secret-Schreibzugriffe der Anwendung in Ablage, Logs oder `state/`.
- Heruntergeladene Kursinhalte nicht versionieren.
