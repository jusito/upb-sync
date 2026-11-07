# Plan calendar-confirmation-spec: Spec-Phase Bestätigung je Bestand, Markierung, Aufgabenliste

Status: Spec-Phase 2026-11-07, Freigabe nach D71 · Umsetzung: [calendar-confirmation](calendar-confirmation.md) ·
Grundlage: [decisions.md](../decisions.md) D310–D315 (Nutzer, entschieden), D316 (provisorisch, Nutzer gefragt),
D317–D324 (provisorisch — Annahme des Root); Code `main` 13b7d76.

## Auftrag

Folgepaket zu F-DEL1 (D293, Plan deletion §15). Problem (Szenario 3): Kurs A enthält dauerhaft ein unbekanntes
Element, jeder Lauf endet mit Exit 1; Kurs B verliert 6 von 10 Terminen. Der Sync stellt je Kandidat zurück und löscht
im nächsten vollständigen Lesen; der Kalender bestätigt aber nur nach einem Gesamtlauf mit Exit 0, veraltete Termine
blieben für immer.

Nutzerentscheidungen (Chat, 2026-11-07, über den Root, wörtlich):

1. „Die Schutzregel versucht clever zu dein obwohl sie synchronisieren soll, aber kann sinnvoll sein. Die Sache ist
   aber, nur wenn klar ist das die Termine korrekt extrahiert wurden sollten sie auch lokal aktualisiert werden. Das
   hört sich also wie dein Vorschlag an.“ (Option b: Bestätigung je Bestand; D310)
2. „Naja, das löschen kann ja auch wichtig sein, weil z.B. Termine ausfallen oder dergleichen. D.h. wenn wir sagen
   "wir sind uns unsicher", klingt das eher nach sync und schauen wir mal. Oder besser, die Kalendereinträge bekommen
   einen Marker das sie zur Löschung vorgesehen sind. Dann könnte die Grace Periode ok sein.“ (D311)
3. „Dann wäre ich für canceld Eigenschaft + Beschreibung bekommt das vor allen anderen Informationen. D.h. Beschreibung
   ist CANCELED restliche Beschreibung.“ (D312)
4. Erweiterung während der Spec-Phase: „Und die Abgaben/Tests haben ja auch von bis, diese also Todo wär auch nett.
   Vorschläge?“ und nach dem Vorschlag des Root: „Deine Empfehlungen sind sinnvoll, lass uns trotzdem weiter
   draften.“ (D313–D315; offen D316 zum Beginn, Nutzer gefragt)

Vorgaben des Root (Auftrag 2026-11-07): Zielbild „der Kalender spiegelt jeden Bestand; ein vollständig gelesener
Bestand wird sofort aktualisiert, ein nicht vollständig gelesener bleibt unverändert; Zurückgestelltes wird markiert
und nach Bestätigung gelöscht; `retired_stores` bleibt“, prüfen, welche der Regeln KH0, KH2, KH3 entfallen können
(einfachste Regelmenge mit gleicher Sicherheit). Lieferung: spec §5.5 und verwiesene Stellen; Plan
`calendar-confirmation.md` mit Test-IDs CC…, Schritten (Test zuerst), Kill- und Fehler-Matrizen, Docker-Abnahme,
Risiken, Definition of Done; Entscheidungen ab D310. Nur Doku; keine Requests an Uni-Systeme; `.env`,
`panda.examples/`, HAR-Dateien und `.local/export/` nicht lesen; Commit auf dem Branch, kein Merge, keine Tags.
Erweiterung des Root während der Arbeit: Aufgabenliste (`VTODO`) in dieselbe Spec und denselben Plan, RFC 5545 zu
`DTSTART`/`DUE` und `STATUS:COMPLETED`/`COMPLETED`/`PERCENT-COMPLETE` prüfen.

Abnahmekriterien der Spec-Phase:

- Jede Kalenderregel (Löschen, Markieren, Aufgaben, Erledigt, Häkchen) hat Bedingung, Folge und Tests; jede
  Vertragsänderung außerhalb der Nutzerentscheidungen ist provisorisch mit Optionen festgehalten.
- Szenario 3 löscht ohne Exit 0; Erstlauf, verlorener State, Pilot und ungültiger Bestand löschen weiter nichts
  Ungeprüftes.
- `git diff --check` sauber; `check-contracts` 0 Befunde; Doku-Tests grün.

## Abschluss

- **Basis-Commit:** 13b7d76 (`main`), Tag `pkg/calendar-confirmation-spec/start`; Branch
  `docs/calendar-confirmation-spec`, Worktree `.local/agents/worktrees/calendar-confirmation-spec`.
- **Belege (Drafter, 2026-11-07):** Code `main` 13b7d76 gelesen: `services/calendar-sync` (`reconcile.py`,
  `snapshot.py`, `ical.py`, `service.py`, `acceptance/acceptance.py`), `services/sync/src/upb_sync/deletion.py` und
  `cli.py`, `packages/core` (`events/merge.py`, `events/panda.py`, `health.py`, `storage/state.py`,
  `storage/manifest.py`), `sources/panda/activities.py` und `writing.py`; Moodle `MOODLE_405_STABLE`
  (`mod/assign/classes/output/renderer.php`, `mod/assign/locallib.php`, nur lesend); RFC 5545 (§3.6.2, §3.8.1.8,
  §3.8.1.11, §3.8.2.1, §3.8.2.3). Befunde im Plan §2 (B1–B12). `main` steht inzwischen bei d61c164 mit D309
  (small-follow-ups); keine Überschneidung mit D310–D324.
- **Ergebnis:** KH0, KH2, KH3 und die Bestätigung über Exit 0 entfallen; KH1 bleibt, KH1a wird auf den ungültigen
  Bestand eingeengt, KH4 gilt je Collection (D318). Der Sync vermerkt bestätigte Bestände in `runs[].stores` (D317) und
  am Aufgabeneintrag `submitted` (D323). Abweichung vom Zielbild des Root: Anlegen und Ändern bleiben unabhängig von der
  Bestätigung (D320, Frage F-CC1).
- **Neue Entscheidungen:** D310–D315 entschieden (Nutzer), D316 provisorisch (Nutzer gefragt), D317–D324
  provisorisch; Statusnotizen an D106, D149, D289, D293, D308. Neue Vertragsänderung request-policy §2.7 (Nachtrag
  Aufgabenliste, reviewpflichtig).
- **Fragen an den Nutzer:** F-CC1 (PUTs unabhängig von der Bestätigung), F-CC2 (ganze Kurse markieren), F-CC3
  (Schreibweise `CANCELED`), F-CC4 (alte, nie abgegebene Aufgaben), D316 (Beginn A/B/C); alle provisorisch mit der
  Empfehlung, Nutzer gefragt 2026-11-07 (Tabelle „Offene Fragen“ in decisions.md, Plan §14).
- **Proben (Drafter, 2026-11-07, auf dem gestagten Entwurf):** `git diff --cached --check` sauber;
  `rename_to_english.py check` und `check-contracts` je 0 Befunde (vorher ebenso); `tests/test_contract_docs.py`,
  `tests/test_english_contracts.py`, `tests/test_repository_layout.py` 26 passed; `tests/test_architecture.py`,
  `tests/test_compose_contract.py`, `tests/test_rename_to_english.py`, `packages/core/tests/test_run.py` 131 passed.
- **Integration:** `main` eb381fc (small-follow-ups, D309) per `git merge --no-ff main` in den Branch; Konflikt am
  Ende der Entscheidungstabelle gelöst (D308 mit Statusnotiz, D309 aus `main`, danach D310–D324).
- **Review-Runden:** Runde 1 ausstehend.
- **Nutzerentscheidungen nach dem Review:** ausstehend.
