# Plan user-decisions-spec: Spec-Phase für die Nutzerentscheidungen vom 2026-11-05

Status: Spec-Phase 2026-11-05, Freigabe nach D71 · Umsetzung: [user-decisions](user-decisions.md) · Grundlage:
[decisions.md](../decisions.md) D153–D159 (neu), bestätigt D146–D149 und D151; Root-Annahmen in D154–D156, D158 und
D159 provisorisch.

## Auftrag

Nutzer (2026-11-05, AskUserQuestion über den Root, sofern nicht anders vermerkt; wörtlich):

- Intent-Nachtrag Paket 5: „Approve (Recommended)“ (D153).
- D145/D150 (Kopien nach `submissions/`): „I dont get it, Submissions should be submitted, this project aims for sync
  not for backup, thats a different story. So submissions should be part of the current repo and can deleted the
  same as other files. Clear to you?“ Folgefrage: „Your own submissions are mirrored only in
  data/<course>/<activity>/my-submission/ (deleted like other files when PANDA drops them). What should happen to the
  separate submissions/ folder (so far: empty folder per assignment, plus the new copies)?“ Antwort: „Remove it
  (Recommended)“, Optionstext „No copies, no submissions/ volume, no extra folders; D13, D33, D145, D150 are
  withdrawn.“ (D154).
- D142 (Neuladen der Reviews): „I dont get that? You can see when it changed, if it doesnt, no need to reload, else
  reload if reasonable?“ Folgefrage: „Reviews: Moodle shows more in a review only at fixed moments (shortly after
  finishing, after the quiz closes) or when the grade changes. Reload a review only when one of these happened since
  the last load, otherwise skip it?“ Antwort: „Only on change (Recommended)“, Optionstext „New attempt, grade
  changed, or a review phase boundary passed; otherwise no request and no teacher-visible log entry.“ (D155).
- D151: „Remove (Recommended)“.
- Lesbarkeit Schritt 7 (Rückbau D77, offener Punkt F-B): „Remove (Recommended)“ (D157).
- D143 (Review-Datei und Medien): „Download media too“, Optionstext „Images/files of the review go into a review-<k>/
  folder.“ (D156).
- Bestätigungen: D146 „Append extra text (Recommended)“; D147 „UPB Sync (Recommended)“; D148, D149 und D152 „Accept
  all (Recommended)“ (D152 kam mit `feat/follow-ups` schon als entschieden auf `main`, 7b627a7).
- Chat, über den Root: „Hört sich nicht so an als ob man Dry run wirklich braucht. Ich meine im Zweifel wenn ohne dry
  run etwas bricht, dann fixt man einen Bug und muss dann neu syncen.“ (D158).
- Chat, über den Root, nach dem Kontext zu memfd (D55), Temp-Datei unter `state/` und dynamischer RAM-Grenze: „Dann
  würde ich sagen ffmpeg darf einfach temp Dateien schreiben“ und „Nur halt außerhalb des sync folders“ (D159).
- Regel des Nutzers 2026-11-04: „Wenn du Blocker hast nimmst du erst mal dein recommended oder simpelste Variante an,
  implementierst das und fragst mich nachher.“ (Grundlage der provisorischen Annahmen).

Lieferung (Auftrag des Root): `decisions.md` (D153–D159 mit Zitaten und Datum, Status der betroffenen Entscheidungen),
`intent.md`, `spec.md`, `request-policy.md`, Umsetzungsplan `user-decisions.md`, diese Datei; alles gestaged, kein
Commit, kein Merge. Nur Doku. Die Passagen, die `feat/follow-ups` ändert (spec §4 `general/events.md`, §5.2
YouTube ohne Medienabruf), bleiben unberührt.

Abnahmekriterien der Spec-Phase:

- Jede Vertragsänderung beruht auf einem der Zitate oben.
- Die Auslöser für das Neuladen sind mit Moodle-Belegen (Datei:Zeile) festgelegt.
- Die Regel P12 → P7 ist eng und mit Belegen zur Nebenwirkungsfreiheit versehen.
- Jede Stelle, die von `submissions/`, dem Dry-run oder dem memfd abhing, ist erfasst.
- Der Plan hat Fehlerinjektion für jedes Löschen, Verschieben und Umbenennen sowie Policy-Tests für P12 → P7.
- Neue Grundsatzfragen sind als „provisorisch — Annahme des Root“ festgehalten.

## Abschluss

- **Basis-Commit:** 7b627a7 (`main` nach dem Merge von follow-ups), Tag `pkg/user-decisions-spec/start` (ursprünglich
  auf 6529f6d, nach der Neuaufsetzung verschoben); Branch `docs/user-decisions-spec`, Worktree
  `.local/agents/worktrees/user-decisions-spec`.
- **Belege (Drafter, 2026-11-05):** Moodle `MOODLE_405_STABLE` c0690bbc765 (Plan user-decisions §2 B1–B5,
  request-policy §3.1 „P7 mit Herkunft P12“); Samples `rwce-exercise01/` (Zeile „Abgeschlossen“) und
  `samples/html/Kurs_ …` (Aktivitätsdaten eines Tests), nur geschwärzte Kopien; Code `main` 7b627a7 (B6, B7, §6a,
  §6b).
- **Proben (Drafter, 2026-11-05, auf dem gestagten Entwurf):** `git diff --cached --check` sauber;
  `check-contracts` 0 Befunde (vorher 17 im Plan wegen alter Namen; umformuliert, statt den Plan in
  `migration_docs` aufzunehmen); `tests/test_contract_docs.py`, `tests/test_repository_layout.py`,
  `tests/test_english_contracts.py`, `packages/core/tests/net/test_policy_rules.py` 331 passed; volle Suite
  (`uv run pytest -q`) 3236 passed. Nach der Neuaufsetzung auf 7b627a7: `git diff --cached --check` sauber,
  `check-contracts` 0 Befunde, dieselben Doku- und Policy-Tests 331 passed, volle Suite 3257 passed.
- **Review-Runden:**
  - Runde 1 (unabhängiger Reviewer über den Root, 2026-11-05): „freigabefähig“, 6 medium und 6 low; F11 und F12 nur
    zur Information. F1–F10 eingearbeitet:
    - F1 P12 → P7 band `question`-Links nicht an die Nutzung: `<qubaid>` = Nutzungs-ID und `<slot>` aus den
      `div.que`-IDs derselben Antwort (`questionattempt.php` Z. 418–420; `question_pluginfile()` verzweigt nach der
      Komponente der Nutzung, `questionlib.php` Z. 1847–1880). D156, request-policy P7 und §3.1, spec §3.2, Plan §5.1,
      UD2.
    - F2 Intent-Nachtrag D154 ohne Freigabestatus: Kopfzeile und Vermerk im Nachtrag ergänzt; der Nutzer hat die
      Änderung am 2026-11-05 freigegeben („Approve“, D154).
    - F3 Bewertungsdigest enthielt Rang, Gewichtung und Beitrag: nur noch `grade`, `range`, Feedback. D155, spec
      §3.2 und §4, Plan §4.2, UD4.
    - F4 Phase gegen Uhrversatz: Zeitbasis `Date` der P12-Antwort bzw. Versatz aus der letzten PANDA-Antwort,
      Marge 5 min ohne `Date`, „Antwortzeit“ definiert, Phase monoton. D155, spec §3.2, Plan §4.1, UD3.
    - F5 `state_full` hätte nach drei Fehlschlägen verworfen und neu geladen: zählt nicht nach D63, verwirft nie
      (provisorische Abweichung), Platz vor dem Löschen der Arbeitsdatei gemessen. D159, spec §5.2, Plan §6b, R11,
      UD21.
    - F6 Rückfragen vorbereitet: Optionen A/B mit Empfehlung je Annahme (Plan §12), samt zweiter Lesart von „sync
      folder“ (D159 a) und Begründung, warum D155 (iii) über den Optionstext hinausgeht.
    - F7 Löschen in `review-<k>/` hätte `rmtree` treffen können: nur reguläre Dateien nach `lstat`
      (`Storage.delete_file`), Plan §5.3, UD7.
    - F8 spec Z. 3 nennt D153–D159; D77 mit Vermerk D157; alte Logs mit `comparison=writing` bzw. `dry_run` im
      F-Bericht festgelegt (D158, spec §7.3, Plan §6a, UD17); Verweise in E14 und E18 berichtigt.
    - F9 Fragetyp-Dateien `qtype_*` bleiben Links (D156 b, provisorisch), Option B mit Liste belegter
      Kern-Fragetypen (Plan §12).
    - F10 UD20 um Großbuchstaben, 9 Hex und `.tmp-0123abcd.pdf` ergänzt; README-Schritt und Plan §6b: eine
      `data/.stignore` des Nutzers bleibt unberührt.
    - Proben nach Runde 1: `git diff --cached --check` sauber, `check-contracts` 0 Befunde, Doku- und Policy-Tests
      331 passed.
  - Runde 2 (unabhängiger Reviewer über den Root, 2026-11-05): „freigabefähig“, F1–F10 behoben. Drei neue Befunde,
    alle low, eingearbeitet:
    - N1 Die Senkung der Phase setzte einen gespeicherten Schließtermin voraus, den der Eintrag nicht hatte: neues
      Feld `close`; Senkung nur bei einem bekannten späteren Termin, dann mit `m = 0`; die Marge allein senkt nie.
      D155, spec §3.2 und §4, Plan §4.1 und §4.2, UD3.
    - N2 Moodle legt die Phase vor der Ausgabe fest (`review.php` Z. 69), `Date` entsteht erst mit ihr: an der
      Grenze `after_close` zusätzlich 60 s Marge, auch mit `Date`. D155, spec §3.2, Plan §4.1, UD3.
    - N3 Der Vermerk zu F2 beschrieb einen Zwischenstand; jetzt der Endstand (freigegeben).
    - Proben nach Runde 2: `git diff --cached --check` sauber, `check-contracts` 0 Befunde, Doku- und Policy-Tests
      331 passed.
  - Runde 3 (unabhängiger Reviewer über den Root, 2026-11-05): „freigabefähig“, N1–N3 behoben. Ein neuer Befund, low,
    eingearbeitet:
    - N4 UD3 und UD4 nannten noch die alte Grenze `close + 60 s`: jetzt `close + 119 s` / `+ 120 s` (mit Date), die
      Fälle ohne Date relativ zu `close + 120 s`, UD4 „Uhr über `close + 120 s`“. Plan und Spec nach weiteren
      Grenzangaben `+ 60 s` zu `after_close` durchsucht: keine weiteren; die übrigen `60 s` meinen die
      Minutengenauigkeit bzw. den Teil der Grenze `close + 60 s + 60 s + m` (Plan §4.1).
    - Proben nach Runde 3: `git diff --cached --check` sauber, `check-contracts` 0 Befunde.
- **Integration von `main` (Drafter, 2026-11-05):** Der gestagte Stand (Baum fddb134 auf 6529f6d) wurde auf 7b627a7
  neu aufgesetzt: Patch des Index gesichert, Branch auf 7b627a7, `git apply --3way --index`. Konflikte nur in
  `docs/decisions.md`: D91 aus `main` (follow-ups) mit eigenem Status von D90 zusammengeführt; D152 aus `main`
  übernommen, danach D153–D159. `intent.md`, `spec.md` (§4 `general/events.md` und §5.2 YouTube aus `main`, eigener
  Absatz zur Kodierausgabe) und `request-policy.md` ohne Konflikt. Plan: Hinweis zu D152 und Konfliktliste in §7
  entfernt; Code-Zeilen gegen 7b627a7 geprüft (`media/download.py` Z. 416–420, 530, 563, 569, 762;
  `sources/panda/__init__.py` Z. 168–216, 237–239; `output/views.py` ohne Zeilenangabe; alle übrigen unverändert).
- **Abnahme:** nur Doku.
- **Intent-Änderung D154:** vom Nutzer freigegeben 2026-11-05 (AskUserQuestion über den Root, Antwort „Approve“);
  Kopfzeile und Nachtrag in `intent.md` sowie D154 nachgetragen.
- **Nutzerentscheidungen:** D153–D159 (2026-11-05), Intent-Änderung D154 freigegeben; Bestätigungen D146–D149, D151, D152. Offen beim Nutzer:
  Bestätigung der provisorischen Annahmen in D154 (5), D155 (i)–(iv), D156 (Lesart, enge Regel), D158 (Lesart) und
  D159 (Ordner, Platzregeln, `.stignore`, Aufräumen in `data/`).
