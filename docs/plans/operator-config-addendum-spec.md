# Plan operator-config-addendum-spec: Nutzerantworten zur Betreiberkonfiguration, Nummerierung und Einzeldateien

Status: Spec-Phase 2026-11-06, Freigabe nach D71 · Umsetzung: [operator-config](operator-config.md) (§3.2, §5, §5a) ·
Grundlage: [decisions.md](../decisions.md) D210–D217 (neu), Statusänderungen in D4, D11, D170–D176; Root-Annahmen in
D213 (Wegfall der Semesterüberschreibung), D216 und D217 provisorisch.

## Auftrag

Nutzer (Chat, 2026-11-06, über den Root; wörtlich) auf die Rückfragen zu
[operator-config-spec](operator-config-spec.md) und zwei neue Wünsche:

1. „1. Ok“ — Nummerierung B je Ordner mit Ausnahme Abschnitt 0 und Mindestzahl 2 (D174 → D210).
2. „2. Vorschlag akzeptiert.“ — Konsolendatei B, nur geprüfte Zeilen der Anwendung, 4 MiB, 14 Tage (D175, D176 →
   D211).
3. „3. Nein keine abfrage, niemand wird die lesen weil es ein service ist. Einfach entsprechen dlöachen.“ — Kurse
   außerhalb des Fensters nach den normalen Regeln löschen, ohne Bestätigung (D172 A → D212).
4. „Datum ausnahme kann entfallen“ — `config/kurse.yaml`, `behalten_bis` und die Ausnahme je Kurs per Datum
   entfallen (D213).
5. „5. Warnung“ — unbekannte Zusatz-ID nur Warnung (D171 → D214).
6. „Ja korrekt erfasst.“ — Intent-Nachtrag: „Synchronisiert und behalten werden die letzten `SYNC_SEMESTERS`
   Semester (Standard 1) und die Kurse aus `SYNC_EXTRA_COURSES`; Kurse außerhalb davon werden wie andere Inhalte
   gelöscht.“ ersetzt „Behalten wird das aktuelle Semester; Ausnahme je Kurs per Datum.“ (D215).
7. „data/WS2025-26/Machine Learning for Biometrics/* hat übrigens auch ein eigenes Format L1, L2, L3, evt sollten
   wir den Regex \w\d+ oder ähnlich anpassen für den Anfang“ — Erkennung mit Buchstabenpräfix (D216).
8. „A!“ auf den Vorschlag des Root: Eine Aktivität mit genau einer Datei und ohne Anweisungen wird selbst zur Datei
   im Abschnittsordner, benannt nach der Aktivität plus Endung, z. B. `02 Lectures/01 Lecture 1 - Introduction.pdf`
   statt `02 Lectures/01 Lecture 1 - Introduction/Lecture 01 - Introduction.pdf`; löst auch `slides.pdf`; Nachteil,
   dem Nutzer genannt: Bei zweiter Datei oder Anweisungen wandert die Datei in einen Ordner (D217).
9. Regel des Nutzers 2026-11-04 (Zitat bei D142): Bei Blockern die empfohlene oder einfachste Variante annehmen und
   nachträglich fragen; hier „provisorisch — Annahme des Root, nachträglich zu bestätigen“.

Vorgaben des Root (Auftrag 2026-11-06, Handoff freigegeben):

- Lieferung gestaged, kein Commit: `decisions.md` ab D210 (D160–D209 reserviert oder vergeben), Status von
  D170–D176 nachgetragen; Delta in `spec.md` und `intent.md`; Nachtrag im Umsetzungsplan `operator-config.md` mit
  Tests; diese Datei. Nur Doku.
- Zu 4: `config/kurse.yaml`, `behalten_bis` und die Datumsausnahme aus der Spec entfernen (§5.4 Zeile 2 und jede
  weitere Stelle).
- Zu 7: Ausdruck genau, mit Positiv- und Negativbeispielen; gewöhnliche Wörter dürfen nicht treffen („KW 12“
  entscheiden und dokumentieren); Wunsch des Nutzers plus Ausformung des Root.
- Zu 8: zulässige Arten, Bedeutung von „ohne Anweisungen“ mit D86, Name mit `NN` und D174, D90 und Kollisionen,
  Wechsel in beide Richtungen über das Platzierungsjournal mit Kill-Punkten, Manifest, Kodierdienst, Consumer.
- Tests im Plan: Positiv- und Negativfälle der Erkennung; Wechsel mit Kill-Punkten.
- Keine Requests an PANDA, PAUL oder Uni-Seiten; `.env`, `panda.examples/`, HAR-Dateien und `.local/export/` nicht
  lesen.

Abnahmekriterien der Spec-Phase:

- Jede Vertragsänderung beruht auf einem der Zitate oben oder ist als „provisorisch — Annahme des Root“ markiert.
- Der Ausdruck aus D216 ist gegen die genannten Beispiele geprüft.
- Der Plan enthält Tests für die Erkennung (OC8, OC9) und für Ein- und Ausklappen mit Kill-Punkten (OC17–OC24).
- `git diff --cached --check` sauber; `check-contracts` 0 Befunde; Doku-Tests grün.

## Abschluss

- **Basis-Commit:** 7688da5 (`main`), leichter Tag `pkg/operator-config-addendum-spec/start`; Branch
  `docs/operator-config-addendum-spec`, Worktree `.local/agents/worktrees/operator-config-addendum-spec`.
- **Belege (Drafter, 2026-11-06):** Code `main` 7688da5: `sources/panda/writing.py` (`paths_for`, `place`,
  `_current`, `_Journal`, `recover_placement`, `write_course`, `_entries`), `sources/panda/activities.py`
  (`read_activity`, `media_links`), `media/sync.py` (`process`, `_follow`), `media/folders.py` (`raw_destination`,
  `reserve`, `RESERVED_NAMES`), `storage/manifest.py` (`check`, `carry`), `output/views.py` (`activity_instructions`,
  `_join`), `calendar-sync` `snapshot.py`, `sources/panda/semester.py` (`attribution`), `sources/panda/__init__.py`
  (`course_options`). Ausdruck aus D216 mit `python3 -I` gegen alle Beispiele aus D216 und Plan OC8 geprüft
  (Ergebnis wie dort angegeben, auch die Fehltreffer `MP3 Player`, `H2 Database`, `S3 Bucket`).
- **Proben (Drafter, 2026-11-06, auf dem gestagten Entwurf):** `git diff --cached --check` sauber;
  `check-contracts` (`scripts/dev/rename_to_english.py check-contracts`) 0 Befunde; `tests/test_contract_docs.py`,
  `tests/test_repository_layout.py`, `tests/test_english_contracts.py` 26 passed; Spaltenzahl aller geänderten
  Tabellenzeilen geprüft. Nach Runde 1: `git diff --cached --check` sauber, `check-contracts` 0 Befunde, dieselben
  Doku-Tests 26 passed, Spaltenzahl geprüft.
- **Review-Runden:**
  - Runde 1 (Codex über den Root, 2026-11-06, `.local/agents/reviews/operator-config-addendum-spec-r1.json`; Stand
    des ersten Berichts, Indexbaum `90ce3ff`): nicht freigabefähig, 2 high, 1 medium. Ohne Befund: Zitate, Ausdruck
    aus D216 (32 Beispiele), Verbindung D212 zu AP G, Schemaerweiterung `file: true`. Eingearbeitet:
    - OCAS-R1 (high) Zwei flache Aktivitäten eines Abschnitts mit derselben `pluginfile`-Quelle teilten den
      Medienschlüssel `(ordner, quellpfad)`; `_follow` verschob die erste Datei auf das Ziel der zweiten, `carry`
      zog ihren Manifest-Pfad mit (Probe: `ValueError: manifest path twice`). Jetzt Schlüssel
      `(ordner, quellpfad, besitzer)` mit der cmid für flache Dateien, aus dem Manifest abgeleitet; `reserve` vergibt
      keinen Manifest-Pfad eines anderen Elements. D217 (5a), spec §4, Plan §5a.3, OC23.
    - OCAS-R2 (high) Der Manifest-Pfad kam aus der Endung der Quelle; legte erst der Download `.mp4` oder
      `~<8 hex>` fest, blieb das Manifest falsch (`01 Lecture.bin` gegen Auftragsziel `01 Lecture.mp4`), und ein
      späteres Ausklappen fand die Datei nicht. Jetzt Bindung des endgültigen Pfads an den Aktivitätseintrag im selben
      State-Speichern wie Teil, Auftrag oder Datei; die Endung späterer Läufe kommt aus dem gebundenen Pfad. D217 (4),
      (5), spec §4, Plan §5a.2, §5a.3, OC18.
    - OCAS-R3 (medium) Ausklappen verschob die Datei unter ihrem flachen Namen in `.tmp-move-m<cmid>` und den
      Wunschordner und kürzte erst danach (Probe: 188 → 203 → 234 Einheiten bei Grenze 200). Jetzt wird der innere
      Name vor dem ersten Verschieben mit dem Budget des längeren Elternpfads bestimmt und im Journal festgehalten;
      bei Wiederaufnahme mit längerem Wunschordner zuerst Umbenennung in `temp`; Grenzprüfung vor jedem `move`. D217
      (6), spec §4, Plan §5a.4, OC24.
- **Abnahme:** _offen_ (Doku-Paket: Proben oben, Review-Gate nach D71).
- **Nutzerentscheidungen:** D210–D215 entschieden (2026-11-06); D216 und D217 im Wunsch entschieden, Ausformung
  provisorisch; Wegfall der Semesterüberschreibung (D213) provisorisch.
- **Offen beim Nutzer (vom Root am 2026-11-06 gefragt, Antwort ausstehend):**
  1. `config/kurse.yaml` fällt ganz weg, also auch die Möglichkeit, einen Kurs von Hand einem Semester zuzuordnen.
     Einverstanden, oder soll nur die Datumsausnahme wegfallen? (D213)
  2. „KW 12“ (Buchstaben, Leerzeichen, Zahl) und „Lab1“ (drei Buchstaben) gelten nicht als eigene Nummer. Passt das?
     (D216)
  3. Nur Datei-Aktivitäten werden zu einer einzelnen Datei; Ordner-Aktivitäten mit nur einer Datei bleiben Ordner,
     weil sie oft wachsen. Passt das? (D217 (1))
  4. Ersetzt die Lehrperson eine Datei durch eine neue Fassung, bleibt die alte im Ordner liegen, bis die
     Löschsteuerung (AP G) gebaut ist; bis dahin wird die Aktivität nicht zur Einzeldatei, und eine schon flache
     Aktivität erhält die neue Fassung mit Zusatz `~<8 hex>`. Ist das so in Ordnung? (D217 (6), Plan R13)
