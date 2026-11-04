# Plan repo-layout-spec: Spec-Phase für Aufbau je Dienst und Name UPB Sync

Status: Spec-Phase 2026-11-04, Freigabe nach D71 · Umsetzung: [repo-layout](repo-layout.md) · Grundlage:
[decisions.md](../decisions.md) D120–D134; keine offenen Fragen.

## Auftrag

Nutzer (2026-11-04, über Root):

- „Und ich würde gerne die Ordnerstruktur hier neu ordnen. Im root soll nur das liegen was da Standardmäßig ist.
  jeder service hat seinen eigenen Unterordner, inklusive Dockerfile, compose.yml usw. Es ist aber auch compose
  aus dem root nutzbar.“
- Zu Images: „One per service usually, in some cases it might be reasonable to share it but not right now I
  guess. See /workspace/fox/init as example. We used it as a util image for various tasks, maybe 1-2 to often
  but the idea fits imho. Else its tedious to always create new Dockerfiles for a single change.“
- Gemeinsamer Code: „uv workspace + core (Recommended)“.
- Zeitpunkt: „After pkg 3, before 4 (Recommended)“.
- Name: „Und mittlerweile heißt es nicht mehr panda sync unser Projekt sonder eher UPB Sync, da wir ja auch Paul
  usw anbinden.“
- Umfang und Volumes: „Rename completely, and give me a command to cleanup the old ones.“
- Env-Variablen: „Rename as proposed (Recommended)“ (Vorschlag in D129); weitere Variablen: „Rename yes, no
  check“ (D133).
- Alte Volumes (F20): „Just delete“ (D130).
- Containerpfad (F22): „Rename + guard (Recommended)“ (D131).
- Util-Ordner (F23): „services/util/ (Recommended)“ (D132).
- Intent-Nachtrag: „Approve“ (D134).
- Hinweis ohne Entscheidung: `template.env` behält seinen Namen („kk“).

Lieferung (Auftrag des Root): Intent-Zeile (vom Nutzer freigegeben, D134), Entscheidungen ab D120 mit
wörtlichen Zitaten, Spec-Delta, Umsetzungsplan `repo-layout.md`, diese Datei; alles gestaged, kein Commit.

Abnahmekriterien der Spec-Phase: Root-Liste, Images samt Util-Image, Compose mit `include:` und Volume-Namen,
uv-Workspace offline, Tests, Umzug und Auswirkungen auf offene Pläne, Umbenennung und Umstieg sind mit Proben
belegt entschieden oder als offene Frage mit Empfehlung gestellt; Abnahmekriterien der Umsetzung stehen im Plan
§13–§15.

## Abschluss

- **Basis-Commit:** 0343f95 (`main` nach dem Merge von calendar-sync-spec, D96–D117). Begonnen auf 525c2e9;
  nach dem Merge von calendar-sync-spec hat der Drafter die ungecommittete Arbeit auf 0343f95 umgesetzt (Konflikt
  nur in `docs/decisions.md`, beide Tabellenteile behalten) und `pkg/repo-layout-spec/start` von 525c2e9 auf
  0343f95 versetzt; vom Root am 2026-11-04 angenommen. Entscheidungen ab D120, weil calendar-sync D96–D117
  belegt.
- **Proben (Drafter, 2026-11-04):** Plan repo-layout §2 B1–B13; Suite auf 525c2e9: 2126 passed.
- **Review-Runden:**
  - Runde 1 (unabhängiger Reviewer, Befunde in `.local/agents/reviews/repo-layout-spec-r1.json`): „freigabefähig“,
    4 medium, 4 low; alle eingearbeitet:
    - RL-F1 (medium) `services/util/` ohne `pyproject.toml` bricht `uv lock` und `uv sync --locked` (B5 war
      falsch, nur `--frozen` geprüft): nachgeprobt, B5 korrigiert; `services/util/` wird Member `upb-sync-util`
      mit `initialize-storage` als Konsolenskript (Plan §5.1, §5.2; `exclude` verworfen, Begründung §5.1); D126.
    - RL-F2 (medium) Codemod-Konvention `PANDA_[A-Z0-9_]+` (`rename_to_english.py:728`) lehnt die neuen Env-Namen
      ab: Namen nach §9 von Hand, Prüfung nur über RL8, Codemod unverändert (Plan §11).
    - RL-F3 (medium) RL8 verbot alte Namen auch dort, wo sie absichtlich stehen: Ausnahmen mechanisch als Pfade,
      Markerbereiche (`<!-- rl8-old-names:begin/end -->`, in spec §6.1 gesetzt), Zeilenmarker und
      `tomllib`-Abschnitte (Plan §13.1).
    - RL-F4 (medium) Eine Dienstdatei allein lädt das Root-Override nicht: Betrieb nur aus dem Root; Warnung und
      ausdrückliches `-f compose.override.yaml` in Plan §7.3, spec §6.1 und README (RL11).
    - RL-F5 (low) Testzahl: Basis plus namentlich aufgelistete neue Tests, Basistests 1:1 (RL4, §15).
    - RL-F6 (low) `media/file_class.py` aus Paket 3 fehlte: in den Kern (B2, §5.3).
    - RL-F7 (low) `location`-Werte, memfd-Name `panda-ffmpeg`, Audit-Ereignis `panda_sync.sperre_probe` in §9.1
      eingeordnet (`location`-Werte ändern sich mit den Paketnamen, Feld bleibt; `upb-sync-ffmpeg`;
      `upb_sync_core.lock_probe`).
    - RL-F8 (low) Lücke D118–D119 ohne Erklärung: Hinweis in `decisions.md`.
  - Runde 2 (unabhängiger Reviewer): „freigabefähig“; RL-F1 bis RL-F8 gelöst. Neue Befunde, beide eingearbeitet:
    - RL-N1 (medium) RL8 widersprach RL12, dessen Tests die alten Env-Namen als Literale brauchen: Zeilenmarker
      `rl8: old-env-name`, nur in den RL12-Testdateien und nur auf Zeilen mit Namen aus D129/D133; der Test
      prüft Ort und Inhalt (Plan §13.1 Punkt 3, RL12).
    - RL-N2 (low) spec.md hatte außerhalb von §6.1 weitere Zeilen mit verbotenen Namen: §13.1 Punkt 2 erlaubt in
      spec.md weitere Markerbereiche nur für historische Aussagen; der 2b-Nachtrag „Namen der Außenverträge“ in
      §6 ist markiert; §9 O12 steht in „Ersetzte Aussagen“; die Katalogzeile zu `old_mount_path` darf `/srv/panda`
      mit `rl8: old-mount-path` nennen; die festen `location`-Literale in §9.1 vollständig aufgezählt; Hinweis zu
      D118–D119 historisch gefasst.
  - Runde 3 (unabhängiger Reviewer): „freigabefähig“; RL-F1 bis RL-F8, RL-N1 und RL-N2 behoben. Neuer Befund:
    - RL-N3 (low) Die Liste der festen `location`-Literale in Plan §9.1 hieß vollständig, ihr fehlten aber 7 von
      15 (`events/panda.py`, `media/encoding_service.py`, `sources/uni_web.py`), und das Suchmuster
      `location="panda_sync.` fand keine Literale in einfachen Anführungszeichen. Behoben: keine Liste mehr in
      §9.1, Verweis auf die Suche `git grep -nE 'location=.panda_sync\.'` in Schritt 0 und 4a, unabhängig von
      der Art der Anführungszeichen (auf 0343f95: 15 Treffer).
- **Abnahme:** offen (Doku: `git diff --check`, Suite).
- **Nutzerentscheidungen:** D120–D125, D129–D134 (F20, F22, F23 damit geschlossen); Ausformungen D126–D128
  (Freigabe nach D71).
