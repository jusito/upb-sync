# Plan calendar-sync-spec: Spec- und Plandelta für den Kalender-Sync

Status: Doku-Paket 2026-11-04, Freigabe nach D71 · Slug `calendar-sync-spec`, Branch `docs/calendar-sync-spec`,
Worktree `.local/agents/worktrees/calendar-sync` (angelegt vor D95 unter diesem Namen) · Umsetzungsplan:
[calendar-sync](calendar-sync.md) · Grundlage: [decisions.md](../decisions.md) D96–D117.

## Auftrag

Nutzer (2026-11-04, über den Hauptagenten):

- „Und lass uns mal die specs für Kalender sync festzurren. Ich schlage folgende Konfig in der .env vor:
  DAV_SERVER= DAV_USER=panda-sync DAV_PASSWORD= Der user erstellt sich einen eigenen Kalender über den er primäre
  Kontrolle hat.“ (D96)
- Wie panda den Kalender findet: „Er nimmt an das der User ihm gehört, insofern leht er einen Standard Kalender an
  oder übernimmt ihn und räumt ihn auf. Der user ist explizit nur ein Service user für diesen sync oder weitere
  eventuell.“ (D97)
- Schutz fremder Termine: „Kalender gehört ganz panda“ (D98).
- Inhalt: PANDA-Fristen und -Termine, Semester und An-/Abmeldefristen, PAUL-Stundenplan, PAUL-Prüfungen (D99).
- Zeitpunkt: „Ich habe da keine starke Meinung, könnte mir vorstellen eigener Service könnte es rebouster und
  einfacher machen.“ (D100)

Antworten auf die Fragen des Entwurfs (2026-11-04):

- F15 TLS: „Nur https (Empfohlen)“ (D109).
- F17 Fehler: „Ja, Log reicht (Empfohlen)“ (D110).
- Intent-Nachtrag „Termine werden zusätzlich in einen eigenen CalDAV-Kalender des Dienstkontos gespiegelt, den
  panda vollständig verwaltet.“: „Freigeben“ (D111).
- F16 `.env`, in dieser Reihenfolge: „Eine .env, jeder Dienst holt sich über environment nur die für ihn relevanten
  Einträge. Kein env_file: .env import ohne explizite Freigabe“; „ah, scheint mir nicht notwendig. .env reicht“;
  „ah ok das hört sich gut an. Gerne so!“ (D112, ändert D57).

Antworten auf Befunde der Review-Runde 1 (2026-11-04):

- F1, Weg der Zugangsdaten: „Plain env vars (Recommended)“ (D114, ersetzt Variante A aus D112).
- F3, Start bei fehlendem `DAV_*`: „Schau mal in /workspace/fox dafür, validate-env ist ein gutes Muster dafür.“
  (D115; Auslegung des Root und Ausformung D116).
- F2/F4, Umfang je Lauf: „Yes, add scope (Recommended)“ (D117).
- Nachfrage zu F3, ob ein fehlender oder ungültiger DAV-Wert das ganze Projekt oder nur `calendar-sync` stoppt:
  „Missing=disabled, set but incomplete= error“ (D115).

**Abnahmekriterien** (Auftrag des Hauptagenten):

- nur Doku geändert, `git diff --cached --check` sauber;
- Umsetzungsplan `docs/plans/calendar-sync.md` mit Ziel und Annahmen, Zuschnitt, Konfiguration und Secrets,
  Discovery, Abbildung, Abgleich, Vollständigkeit, Sperren, Policy, Fehler, Logs, Compose, Tests, Schritten, Risiken
  und Definition of Done;
- `docs/spec.md` und `docs/request-policy.md` angepasst;
- Nutzerentscheidungen mit Zitat, Ausformungen „entschieden (Root nach D71)“;
- Intent-Nachtrag eingetragen.

## Ergebnis

- [calendar-sync.md](calendar-sync.md): Umsetzungsplan mit Schritt 1 „Zugangsdaten als Umgebungsvariablen und
  `validate-env`“ (§3a, §3b, Gate Docker-Abnahme) und Schritt 2 „`runs[].scope`“ vor dem Kalenderdienst.
- `spec.md`: §1, §2 (Garantien 1, 2, 3, 5), §4.1, §5.5 (neu), §6 (Kalenderdienst, Umgebungsvariablen je Dienst statt `.env`-Mount, `validate-env`),
  §7.1, §7.3, §8 (E16, E17, Live Kalender), §9 (O21).
- `request-policy.md`: zwei disjunkte Regelsätze, Ausnahmen in §1, §2.7 (K1–K5).
- `decisions.md`: D96–D117; D57 mit Verweis auf D112 und D114.
- `AGENTS.md`: Ausnahme nach D57 auf DAV-Zugangsdaten und den Weg nach D112/D114 erweitert.
- `intent.md`: freigegebener Nachtrag (D111).

## Abschluss

- **Basis-Commit:** 525c2e9 (Review-Basis). Der Entwurf entstand auf 0dd6690. Der Branch hatte noch keine Commits
  und wurde am 2026-11-04 per Fast-Forward auf `main` 525c2e9 gebracht. Danach kam der Entwurf aus dem Stash zurück;
  Konflikte gab es dabei nur in `decisions.md` und `spec.md`, übernommen wurden beide Seiten. Die eigenen
  Entscheidungen wurden von D94–D106 auf D96–D108 umnummeriert.
- **Review-Runden:**
  - Runde 1 (Urteil „nicht freigabefähig“), Befunde F1–F7:
    - F1 (high): Variante A (Compose-Secrets mit `environment`-Quelle) scheitert mit `read_only`. Root-Probe am
      2026-11-04 mit Compose v5.6.1 gegen den Host-Daemon: Ein solches Secret scheitert in einem Dienst mit
      `read_only: true` („`file` is the sole supported option“); ohne `read_only` kommt ein Wert mit `$` und `"`
      unverändert an; eine nicht gesetzte Variable lässt den Lauf mit „is not set“ scheitern. Behoben nach
      Nutzerentscheidung D114: einzelne Umgebungsvariablen je Dienst (spec §2, §6, §7.1; Plan §3, §3a, §12; D113;
      AGENTS.md); Pflicht „keine Werte aus der Umgebung in Ausgaben“ mit Test CS19.
    - F3 (medium): Fehlende `DAV_*` ließen Compose abbrechen. Behoben nach Nutzerentscheidung D115: jeder Ausdruck
      mit Ersatzwert (seit N2: bestehende Standards, sonst `${VAR:-}`) und Prüfdienst `validate-env` nach dem Muster von fox (D116; spec §6; Plan §3b, §12, R3a,
      CS18, CS20). Nach der Nachfrage (D115): alle `DAV_*` leer = Kalender aus, der Dienst wartet untätig statt
      sich zu beenden (kein Neustart-Loop unter `unless-stopped`, D116, CS2); teilweise gesetzt oder ungültig =
      `validate-env` stoppt das Projekt.
    - F2 (medium): Nach State-Verlust galten alle panda-Ressourcen als fremd. Behoben: Eigene Ressourcen werden am
      Namen erkannt, und `runs[].scope` gibt Löschungen erst nach einem Gesamtlauf mit Exit 0 frei (Plan §7, §8, R5,
      CS7, Schritt 2; spec §5.5; D106); `scope` vom Nutzer freigegeben (D117).
    - F4 (low): Ein Pilotlauf mit Exit 0 bestätigte Löschungen. Behoben über `scope: full` (Plan §7, R7).
    - F5 (low): spec §1 nennt jetzt die State-Kopie als Quelle. Die TLS-Prüfung ist aus den Startfehlern in spec §6
      in einen eigenen Punkt gewandert (Netzfehler der Runde).
    - F6 (low): D98 und D99 als Wiedergabe des Root gekennzeichnet; Basis-Commit hier korrigiert.
    - F7 (low): Digest genau über `runs`, Kursnamen und Links aus dem Manifest und die Bestände definiert (Plan §8,
      §10).
  - Runde 2 (Urteil „freigabefähig“; F1–F7 als behoben bestätigt), neue Befunde N1–N6:
    - N1 (medium): „Kalender aus“ war uneinheitlich (teils leeres `DAV_SERVER`). Behoben: einziger Schalter sind alle
      drei `DAV_*` leer (D115); angeglichen in CS20, README-Hinweis im Plan §12 und spec E16.
    - N2 (medium): `${VAR:-}` für alle hätte bestehende Standards entfernt. Behoben: bestehende Compose-Standards
      bleiben (`PANDA_DRY_RUN`, `PANDA_VIDEO_MAX_MIB`, `SYNC_UID`/`SYNC_GID`, mit Paket 3 `VIDEO_*`), `${VAR:-}` nur
      ohne Standard; `validate-env` mit denselben Ausdrücken; kein Code in `start_sync.py`, `encoding_service.py`,
      `video.py` (Plan §3a, §3b, §12, CS18, CS20; spec §6, E17; D102, D114, D116).
    - N3 (low): AGENTS.md nennt jetzt den Beginn ab Schritt 1 und den Rückfall auf D57.
    - N4 (low): Rest „einzelnes `$`“ in R3, in spec §6 und im Kommentar von `template.env` (Plan §12), mit dem Hinweis
      auf `$$`.
    - N5 (low): DoD nennt CS1–CS20; Abschluss nennt D96–D117; D97 wieder wörtlich mit „leht“, Hinweis in einer Anmerkung.
    - N6 (low): R5 nennt den Rest: Der erste Gesamtlauf nach Zustandsverlust baut die Bestände nur aus den gelesenen
      Intervallen; ältere Termine verlassen Bestand und Kalender, begrenzt nur durch KH2.
- **Abnahme:** nur Doku; `git diff --cached --check`; `tests/test_contract_docs.py`; `check-contracts`; `review_gate prepare`.
- **Nutzerentscheidungen:** D96–D100, D109–D112, D114, D115, D117.
