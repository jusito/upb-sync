# Plan calendar-confirmation-spec: Spec-Phase Löschen nach Tombstones, Markierung, Aufgabenliste

Status: Spec-Phase 2026-11-07, Freigabe nach D71 · Umsetzung: [calendar-confirmation](calendar-confirmation.md) ·
Grundlage: [decisions.md](../decisions.md) D310–D315 (Nutzer, entschieden), D316 (provisorisch, Nutzer gefragt),
D319, D321–D324, D326–D328 (provisorisch — Annahme bzw. Entscheidung des Root); D317, D318, D320, D325 in Runde 3
ersetzt; Code `main` 13b7d76.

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
- **Ergebnis (Stand Runde 3):** Der Kalender leitet Löschungen nicht mehr per Diff ab. Der Sync hinterlässt für jede aus
  einem Bestand entfernte Termin-ID einen Tombstone (D326); der Kalender löscht nur nach Tombstones, `retired_stores`,
  nicht mehr darstellbaren Terminen und fremden Ressourcen (D327); alles andere bleibt als Rest (D328). KH0, KH2, KH3
  und die Bestätigung über Exit 0 entfallen; KH1 bleibt, KH1a wird auf den ungültigen Bestand eingeengt, KH4 gilt je
  Collection. Markierung zurückgestellter Termine (D311, D319) und Aufgabenliste (D313–D316, D322–D324) wie zuvor;
  der Sync merkt am Aufgabeneintrag `submitted` (D323).
- **Entscheidungen:** D310–D315 entschieden (Nutzer), D316 provisorisch (Nutzer gefragt), D319, D321–D324 und
  D326–D328 provisorisch; D317, D318, D320, D325 in Runde 3 ersetzt bzw. gegenstandslos; Statusnotizen an D106, D149,
  D289, D293, D308, D310, D311, D315. Vertragsänderung request-policy §2.7: nur der Nachtrag Aufgabenliste
  (reviewpflichtig); K6 aus Runde 2 wieder entfernt.
- **Fragen an den Nutzer:** D316 (Beginn A/B/C), F-CC2 (ganze Kurse markieren), F-CC3 (Schreibweise `CANCELED`),
  F-CC4 (alte, nie abgegebene Aufgaben), alle provisorisch mit der Empfehlung, Nutzer gefragt 2026-11-07; F-CC1
  gegenstandslos seit Runde 3; neu F-CC5 (fremde Ressourcen weiter löschen nach D98 oder nie); dazu die Information,
  dass D310 seit Runde 3 über Tombstones umgesetzt wird (Tabelle „Offene Fragen“ in decisions.md, Plan §14).
- **Proben (Drafter, 2026-11-07, auf dem gestagten Entwurf):** `git diff --cached --check` sauber;
  `rename_to_english.py check` und `check-contracts` je 0 Befunde (vorher ebenso); `tests/test_contract_docs.py`,
  `tests/test_english_contracts.py`, `tests/test_repository_layout.py` 26 passed; `tests/test_architecture.py`,
  `tests/test_compose_contract.py`, `tests/test_rename_to_english.py`, `packages/core/tests/test_run.py` 131 passed. Nach der
  Integration von `main` und nach den Runden 1 bis 4: sauber, je 0 Befunde, dieselben Tests samt
  `packages/core/tests/output/test_pilot_report.py` 203 passed.
- **Integration:** `main` eb381fc (small-follow-ups, D309) per `git merge --no-ff main` in den Branch; Konflikt am
  Ende der Entscheidungstabelle gelöst (D308 mit Statusnotiz, D309 aus `main`, danach D310–D324).
- **Review-Runden:**
  - Runde 1 (Codex über den Root, 2026-11-07, auf Commit 6446fa0): nicht freigabefähig, 2 high. Eingearbeitet:
    - CCS-R1 (high) L6 umging den Schutz fehlender oder nicht bestätigter Bestände, wenn der Dienststand verloren war:
      Eigene Ressourcen ohne Zuordnung wären gelöscht worden, sobald irgendein Bestand bestätigt war (Dienststand und
      Bestand A verloren, Quelle von A fällt aus, B bestätigt → Ressourcen von A gelöscht). Jetzt: Zuordnung zuerst
      aus dem Dienststand, sonst durch Nachrechnen des Namens aus Schlüssel und ID bzw. cmid jedes vorhandenen gültigen
      Bestands; L6 nur noch für fremde Ressourcen; neue Regel L7 für eigene, nicht zuordenbare Ressourcen: zusätzlich
      darf kein bekannter Bestand fehlen (Kurs in `manifest.courses`, Basis, Zurückstellung, vorhandene Datei, ohne
      `retired_stores`). Abweichung vom Vorschlag des Root (jeder bekannte Bestand bestätigt): Bestände älterer
      Semester, die kein Lauf mehr liest, hielten das Löschen sonst monatelang auf; vorhandene Bestände verlieren
      Termine nur in einer geschützten Löschphase oder durch Neuaufbau. Rest R5 (Verlust von ganz `state/` und
      dauerhaft ausfallende Quelle). Plan §4.1–§4.3, R5, CC4, CC10 (gemischter Verlust), CC11; spec §5.5, E22; D318
      (L7, Optionen D und E).
    - CCS-R2 (high) Aufgaben konnten vor der Bestätigung ihres Fälligkeitstermins verschwinden: Die Löschphase entfernt
      den Aktivitätseintrag (`deletion.py:298`) auch bei zurückgestellter Terminlöschung, und die Aufgabe hing am
      Manifest. Jetzt ergibt sich eine Aufgabe allein aus dem Terminbestand (Modul aus der Termin-`url`
      `/mod/<modul>/view.php?id=<cmid>`), lebt so lange wie ihr Fälligkeitstermin und folgt dessen Markierung und
      Bestätigung; das Manifest liefert nur Aktivitätsname (sonst Titel des Termins) und `submitted` (sonst offen).
      Plan §6.1–§6.3, §7, CC3, CC18 (Aktivität entfernt, Termin zurückgestellt → Aufgabe bleibt markiert; erst die
      bestätigte Terminlöschung → DELETE); spec §5.5, E22; D322 (Optionen C und D).
  - Runde 2 (Codex über den Root, 2026-11-07, auf Commit 126ddac): CCS-R2 behoben; CCS-R1 bleibt high. Eingearbeitet:
    - CCS-R1 (high, Restfall) Dienststand und Bestand A verloren, A noch bekannt; ein Pilot oder Einzelquellenlauf baut
      A wegen einer ausfallenden Teilquelle nur teilweise neu auf; ein künftiger Termin X dieser Teilquelle fehlt in A,
      ist nicht nachrechenbar, und weil kein bekannter Bestand mehr fehlt, hätte L7 X nach der Bestätigung von B
      gelöscht. Die Begründung „beim Neuaufbau fehlen nur alte Termine“ hielt bei ausfallender Teilquelle nicht.
      Jetzt (Vorschlag des Root, ausgeformt): (1) Jede Ressource trägt `X-UPB-SYNC-STORE:<bestand>`; ohne Dienststand
      liest der Dienst die Eigenschaft der eigenen Löschkandidaten per REPORT `calendar-multiget` (neue Regel K6,
      höchstens 100 `href` je Request, nur nach Verlust) und merkt sie in `items`. Damit fällt jede eigene Ressource
      unter L1–L5 ihres eigenen Bestands; L7 betrifft nur noch Altbestand ohne Eigenschaft und löscht nie. Nachrechnen
      und „bekannte Bestände“ aus Runde 1 entfallen. (2) Zusätzlich gilt ein Bestand nur als bestätigt, wenn alle
      seine Teilquellen in diesem Lauf vollständig gelesen sind (D317); sonst würde ein teilweise neu aufgebauter
      Bestand nach dem zweiten Gesamtlauf bestätigt und X dann über L1 gelöscht, obwohl die Teilquelle weiter ausfällt.
      Folge für Szenario 3: Kurs A bleibt bestätigt, solange sein übersprungenes Element nicht seine Datumszeilen oder
      Kursseite betrifft. Die Eigenschaft geht in den Inhalts-Hash ein (einmaliger PUT je Soll-Ressource nach dem
      Update); kein Digest-Sonderweg nötig. Plan §2 B13, §3.1, §4.1–§4.3, §5.2, §6.2, §6.6, §7 (K6), CC1, CC4, CC10
      (Übergang fehlt → teilweise neu, nicht bestätigt → bestätigt, beide Collections), CC11, CC25 (Altbestand),
      CC26 (K6), KF8, KF9, KK6, Docker H8, R5, R5a; spec §5.5, §7.3, E22; request-policy §2.7 K6; D317, D318, D325
      (neu).
  - Runde 3 (Codex über den Root, 2026-11-07, auf Commit 31a204e): nicht freigabefähig; CCS-R2 bleibt behoben.
    Befunde:
    - CCS-R1 (high, weiter offen) Eine Bestätigung aus einem Gesamtlauf vor dem Verlust galt nach einem teilweisen
      Neuaufbau per Pilot weiter; X (per K6 richtig zugeordnet) wäre nach L1 gelöscht worden, bevor ein neuer
      Gesamtlauf die fehlende Teilquelle bemerkt.
    - CCS-R3 (high, neu) D317 „vollständig gelesen“ hätte bei dauerhaft ausfallender Teilquelle (z. B. Monatsansicht)
      jedes reguläre Löschen in intakten Beständen gesperrt, für alle Kursbestände.
    - CCS-R4 (medium, neu) Ein Altbestand ohne `X-UPB-SYNC-STORE` hätte in jeder Runde K6 ausgelöst (kein negatives
      Gedächtnis aus Name und ETag).
    Entscheidung des Root (2026-11-07): Der Kalender leitet Löschungen nicht mehr per Diff ab, er führt die
    ausdrücklichen Löschungen des Syncs aus („soll synchronisieren, nicht clever sein“). Eingearbeitet: Tombstones in
    `state/event-tombstones.json` aus `events/store.write` für jedes Entfernen einer ID, Reihenfolge Bestand vor
    Tombstone, Bereinigen nach 90 Tagen (D326); Löschregeln D1–D8 (D327): Tombstone, `retired_stores`, nicht mehr
    darstellbar, fremd; alles andere bleibt als Rest mit Kennzahl `items_orphaned`; Übergang ohne alte Logik (D328).
    Damit entfallen `runs[].stores` (D317), L1–L7 (D318), K6 und `X-UPB-SYNC-STORE` (D325) und F-CC1 (D320). Fremde
    Ressourcen werden nach D98 weiter gelöscht; die Empfehlung des Root (nie löschen) geht als F-CC5 an den Nutzer,
    weil D98 eine Nutzerentscheidung ist. Plan neu gefasst (§1–§4, §5.3, §6.3, §6.4, §7–§14; Tests CC1–CC25,
    Kill-Matrix Sync KS1–KS6 mit Abbruch zwischen Bestands- und Tombstone-Datei, Docker H1–H8); spec §5.5, §5.6,
    §7.3, E22; request-policy §2.7 (K6 entfernt); D326–D328 neu, D317, D318, D320, D325 ersetzt.
  - Runde 4 (Codex über den Root, 2026-11-07, auf Commit 2631915): CCS-R1 bis CCS-R4 behoben; 2 neue high. Eingearbeitet
    nach dem Vorschlag des Root, geprüft und übernommen:
    - CCS-R5 (high) Tombstones eines verlorenen Bestands wirkten nach dem Neuaufbau weiter: (A) Tombstone des
      Öffnungstermins O mit `activity=c` löschte über D1t die Aufgabe, obwohl der Fälligkeitstermin D nie entfernt
      wurde und nur im Teilneuaufbau fehlte; (B) ID X wieder geschrieben, Abbruch vor dem Entfernen ihres alten
      Tombstones, später Verlust und Teilneuaufbau ohne X → X gelöscht. Jetzt: Schreibreihenfolge je Bestand (1) erst
      Tombstones wieder geschriebener IDs entfernen bzw. ohne gültige State-Kopie als Vorgänger alle Tombstones des
      Bestands verwerfen, (2) Bestandsdateien, (3) neue Tombstones; ein Abbruch hinterlässt nur fehlende, nie veraltete
      Tombstones. D1t löscht eine Aufgabe nur nach dem Tombstone eines Fälligkeitstermins (`type` `submission` bzw.
      `closes`, Tombstone trägt jetzt `type`); geprüft über den Typ statt über eine gemerkte ID, damit kein Dienststand
      nötig ist. Geltungsbereich des einzigen Schreibers auf die regulären Wege begrenzt; die Umstellung Version 1 → 2
      ist ausdrücklich genannt (keine Tombstones, vorher eine vorhandene Datei entfernen). Plan §3.1, §3.2, §4.2 D1t,
      §4.3, §5.3, CC1, CC3, CC6, CC26 (neu), KS1–KS3 (KS1a, KS2a neu, je Zeile zusätzlich Verlust und Teilneuaufbau),
      Docker H2; spec §5.5, E22; D326, D327.
    - CCS-R6 (high) D3 löschte eine Aufgabe ohne Tombstone, wenn ein Pilot nach Verlust nur den Öffnungstermin lieferte.
      Jetzt gilt D3 nur für Termine; eine nicht ableitbare Aufgabe ohne Tombstone eines Fälligkeitstermins bleibt (D8).
      Plan §4.2 D3, D8, §4.3, CC18; spec §5.5; D327.
  - Runde 5 ausstehend.
- **Nutzerentscheidungen nach dem Review:** ausstehend.
