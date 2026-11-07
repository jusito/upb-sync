# Plan deletion-spec: Spec-Phase Löschsteuerung (AP G)

Status: Spec-Phase 2026-11-07, Freigabe nach D71 · Umsetzung: [deletion](deletion.md) · Grundlage:
[decisions.md](../decisions.md) D172, D195, D212 (Nutzer), D280–D293 (provisorisch — Annahme des Root; D281 Teil F-DEL2 und D293 provisorisch, empfohlen, Nutzer nachträglich gefragt 2026-11-07); Code `main`
56490aa.

## Auftrag

Nutzer (Chat, 2026-11-07, wörtlich): „andere prios bitte. Buf packet, AP G, Dauerdienst, eownload passes, dann moodle
Abdeckung“. AP G ist damit Priorität 2.

Nutzerentscheidungen, auf denen das Paket beruht: D172/D212 (Kurse außerhalb des Fensters ohne Rückfrage löschen:
„3. Nein keine abfrage, niemand wird die lesen weil es ein service ist. Einfach entsprechen dlöachen.“), D154 („this
project aims for sync not for backup“), D159 (7) („Temp files können gelöscht werden, weil wir es ja einfach noch mal
syncen können.“), D40 (Reviews und Feedback bleiben bis zur Kurslöschung), D215 (Intent-Nachtrag Semesterfenster).

Vorgaben des Root (Auftrag 2026-11-07):

- Umfang nach D195: Health-Regeln H2–H4, Löschen verschwundener Inhalte in `data/`, Erstlauf-Regeln, Kurse außerhalb des
  Semesterfensters (D172, D212); verträglich mit scheduler (Spec auf `main`) und moodle-coverage (D234, in Review).
- Lieferung: Löschabschnitt in `spec.md`; Plan `deletion.md` mit Test-IDs DEL…, Schritten (Test zuerst),
  Kill-Matrizen für jedes Löschen, Docker-Abnahme, Risiken, Definition of Done; Entscheidungen ab D280, jeweils mit
  Kontext in einfachen Worten, Optionen und Empfehlung, markiert „provisorisch — Annahme des Root, nachträglich zu
  bestätigen“; echte Grundsatzfragen getrennt im Bericht; Intent-Änderung nur als markierter Vorschlag.
- Nur Doku; keine Requests an PANDA, PAUL oder Uni-Seiten; `.env`, `panda.examples/`, HAR-Dateien und
  `.local/export/` nicht lesen; Commit auf dem Branch, kein Merge, keine Tags.

Abnahmekriterien der Spec-Phase:

- Jede Löschart hat Bedingung, Folge, Schutz und Tests; jede Vertragsänderung außerhalb von D172/D212 ist als
  provisorische Annahme mit Optionen festgehalten.
- Verträglich mit D234 (übersprungene Elemente), Exit 2 und dem Zeitplaner; Kalender behandelt bewusst entfernte
  Bestände nicht als fehlend.
- `git diff --check` sauber; `check-contracts` 0 Befunde; Doku-Tests grün.

## Abschluss

- **Basis-Commit:** 56490aa (`main`), Tag `pkg/deletion-spec/start`; Branch `docs/deletion-spec`, Worktree
  `.local/agents/worktrees/deletion-spec`.
- **Belege (Drafter, 2026-11-07):** Code `main` 56490aa gelesen (Plan deletion §2 B1–B13: Speicher-, State-, Manifest-,
  Lauf-, Fenster-, Termin- und Kalendercode); Pläne operator-config §3.4 und Abschluss, scheduler §1 und §5.1,
  user-decisions §1 und §5.3, moodle-coverage §1–§3 und §12; Branches `feat/scheduler` und `feat/moodle-coverage` nur
  auf neue D-Nummern geprüft (D250–D255 belegt; kein Konflikt mit D280–D293).
- **Neue Entscheidungen:** D280–D293, alle provisorisch; D287 setzt die entschiedenen D172/D212 um; D293 nach Runde 1.
  Kein Intent-Nachtrag nötig.
- **Fragen an den Nutzer:** F-DEL1 (Kalender-Bestätigung nach Exit 0 trotz D234) und F-DEL2 (fremde Dateien in
  entfallenden Ordnern). Antworten des Root nach der Blocker-Regel (Auftrag des Root 2026-11-07, Zitat der Regel bei
  D142): F-DEL1 (b) Bestätigung je Bestand als eigenes kleines Paket nach AP G (D293); F-DEL2 (A) fremde Dateien und ihr
  Ordner bleiben (D281). Beide provisorisch, empfohlen, Nutzer nachträglich gefragt 2026-11-07; Plan deletion §15.
- **Proben (Drafter, 2026-11-07, auf dem gestagten Entwurf):** `git diff --cached --check` sauber;
  `rename_to_english.py check` und `check-contracts` je 0 Befunde (vorher 1: ein deutscher Platzhalter für die
  Kennzahl, auf `<area>:<metric>` geändert); `tests/test_contract_docs.py`, `tests/test_english_contracts.py`,
  `tests/test_repository_layout.py` 26 passed. Nach Runde 1, 2, 3 und 4 ebenso (sauber, je 0 Befunde, 26 passed).
- **Review-Runden:**
  - Runde 1 (Codex über den Root, 2026-11-07, auf Commit 7be82b9): nicht freigabefähig, 2 high, 3 medium. Eingearbeitet:
    - DS-R1 (high) Die Bestätigung merkte nur den Bereich; der nächste Gesamtlauf hätte neue Kandidaten ungeprüft
      gelöscht (A–E zurückgestellt, F–J im Folgelauf sofort gelöscht). Jetzt hält `state.deferred` je Bereich die
      Kandidaten (stabile Schlüssel), bestätigt werden nur diese, neue durchlaufen H2, H3, M erneut. D284, spec §5.6
      und §7.2, Plan §4.2, §4.5, §5.2, DEL12 (wechselnde Kandidaten bei gleicher Zahl, Teilüberdeckung), DEL19.
    - DS-R2 (high) Eine teilweise gescheiterte Kurslöschung hatte keinen Wiederaufnahme-Vertrag. Jetzt: jede Löschung
      unabhängig, vergessen wird nur, was gelang; haltende Einträge (Element, Abschnitt, `manifest.courses`,
      `state.courses`) bleiben, bis nichts Eigenes darunter liegt; bestätigte Kandidaten bleiben zurückgestellt bis zum
      Erfolg; der Bestand ist eine eigene Löschung. D290 (3a), spec §5.6, Plan §5.3, §7, DEL22, K6.
    - DS-R3 (medium) Kandidaten nur aus `state.files`; ein Ziel nur als Teil oder Auftragskopie wurde nie fällig. Jetzt
      Vereinigung aus Dateien, Teilzielen und Kopien; nur ein Link dieses Laufs schützt. D282 (1), spec §5.6, Plan
      §3.3, §4.1, DEL3.
    - DS-R4 (medium) Ein gespeichertes `inprogress: true` hätte einen Kurs nach Fensteraustritt oder Verschwinden für
      immer geschützt (Befund: `_course` schreibt `state.courses` nur für abgerufene Kurse). Jetzt `inprogress` und
      Semester nur aus der aktuellen Kursliste; einen nicht mehr gelisteten Kurs schützen nur `unassigned/` und die
      zuletzt festgestellte Rolle. D287 (1), spec §5.4 Nachtrag und §5.6, Plan §5.1, DEL15.
    - DS-R5 (medium) Erstlauf-Vertrag und Live-Check L-DEL1 widersprachen sich. Jetzt einheitlich: auch die Kursliste
      setzt im ersten Gesamtlauf nur ihre Basis; Fensterlöschungen frühestens im zweiten, nach Zurückstellung im
      dritten. D286 (1), (4), spec §5.6, Plan §4.4, DEL14, DEL16, §14 (Harness, L-DEL1 bis L-DEL4).
    - Zusätzlich: Antworten auf F-DEL1 und F-DEL2 eingetragen (D293, D281, spec §5.6, Plan §1, §13, §15).
  - Integration: `main` a4595b9 (known-bugs, u. a. Aufräumen unreferenzierter Rohdateien zu Beginn des Syncs) per Merge
    in den Branch (Merge-Commit f14af59), ohne Konflikt.
  - Runde 2 (Codex über den Root, 2026-11-07, auf Commit e3b0aa3): DS-R1 bis DS-R5 behoben; 2 neue high. Eingearbeitet:
    - DS-R6 (high) Die Terminlöschung kannte nur Teilquellen; `merge` hätte alle fehlenden Termine der freigegebenen
      Abdeckung gelöscht und bestätigte nicht von neuen Kandidaten getrennt (A–E zurückgestellt, C–G fehlen: C–E
      bestätigt, F–G zurückzustellen). Jetzt je Terminbestand ein Bereich `events:<bestand>`; Kandidaten aus einem
      Probelauf von `merge`; `merge` erhält `executable` (löschbare IDs je Bestand) zusätzlich zu Abdeckung und
      Teilquelle, die notwendige Bedingungen bleiben; Ersetzungen sind keine Kandidaten. D282 (7), spec §5.6, Plan §3.5,
      §4.1, §12 Schritt 6, DEL10 (Mischfall, zwei Bestände derselben Teilquelle, Ersetzung).
    - DS-R7 (high) Hauptziel und Kopien eines Kodierauftrags waren vermischt (`copies` hält nur Zusatzziele, Hauptziel
      ist `parts[inputs[0]].target`, Rohdateien sind gemeinsame Eingänge). Jetzt Empfänger = Hauptziel ∪ Kopien; eine
      verschwundene Kopie entfällt allein; verschwindet das Hauptziel, wird die erste verbleibende Kopie Hauptziel
      (Ziel der Eingangsteile, `course`, `cmid` im selben State-Speichern); Rohdateien nur, wenn kein Empfänger bleibt,
      und erst nach dem State-Speichern (Reste räumt die Aufräumung aus known-bugs). Am Code von `encode-videos`
      geprüft: `_takeover` vergleicht nur `source_content_sha256` und `inputs` und liest Hauptziel und Kopien aus dem
      aktuellen State. D282 (1), D290 (1), spec §5.6, Plan §3.3, neu §3.6, §7, DEL3, K1.
  - Runde 3 (Codex über den Root, 2026-11-07, auf Commit 798c6eb): DS-R1 bis DS-R7 behoben; 1 neue high. Eingearbeitet:
    - DS-R8 (high) Der Probelauf von `merge` für Terminkandidaten war unterbestimmt: `FilePlan.new` enthält keine
      HTML-Termine (sie stehen in `FilePlan.html` und kommen erst über `_join_kept_events` dazu), und Ersetzungen sowie
      Umzüge zwischen Beständen entstehen erst in `write_panda`. Aktuelle HTML-Termine wären als verschwunden
      zurückgestellt und später beim echten Verschwinden ohne Schutz bestätigt worden. Am Code geprüft
      (`events/panda.py` Z. 305–310, 424–437, 447–458, 495–522; `sources/uni_web.py` `_write`). Jetzt bilden reine
      Funktionen `resolve_panda` und `resolve_sources` den Zielstand je Bestand samt HTML-Verbindung, Ersetzungen und
      Umzügen; Kandidaten und Schreiben nutzen sie gemeinsam; Kandidat ist nur, was in keinem Bestand mehr steht und
      keine Ersetzung ist; die Löschphase übergibt `executable` für jeden Bestand ausdrücklich, auch leer; `None` bleibt
      das heutige Verhalten. D282 (7), spec §5.6, Plan §3.5, §12 Schritt 6, DEL10 (unveränderte HTML-Termine,
      erstmals verschwindende HTML-Termine, Ersetzung und Umzug).
  - Runde 4 (Codex über den Root, 2026-11-07, auf Commit 85f4598): DS-R1 bis DS-R8 behoben; 1 neue high. Eingearbeitet:
    - DS-R9 (high) Ein reiner Endstand je Bestand verlor die sichere Schreibreihenfolge von `write_panda`: Zieht E von
      A nach B und wird A ohne E gespeichert, bevor B gespeichert ist, fehlt E nach einem Kill oder Schreibfehler in
      beiden Beständen. Jetzt liefert `resolve_panda` je Bestand Zwischenstand `phase_one` (alte Kopien umziehender
      Termine bleiben) und Endstand `final`; der Schreiber schreibt erst alle `phase_one`, Phase 2 (`final`) nur, wenn
      Phase 1 ohne Fehler gelang; Kandidaten nutzen nur `final`; ein gesperrter Zielbestand hält die alte Kopie.
      D282 (7), spec §5.6, Plan §3.5, DEL10 (Fehler in Phase 1, Zielbestand mit vorher gescheitertem Schreiben,
      gesperrter Zielbestand, Kill nach Phase 1), K5 (Kill und `OSError` an jeder Schreibgrenze beider Phasen).
