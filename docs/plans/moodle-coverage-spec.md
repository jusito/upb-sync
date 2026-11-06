# Plan moodle-coverage-spec: Spec-Phase Moodle-Abdeckung

Status: Spec-Phase 2026-11-06, Freigabe nach D71 · Umsetzung: [moodle-coverage](moodle-coverage.md) · Grundlage:
[decisions.md](../decisions.md) D230–D233 (Nutzer 2026-11-07), D234–D245 (provisorisch — Annahme des Root);
Recherche `.local/agents/research/moodle-coverage.md` (Moodle `MOODLE_405_STABLE` c0690bbc765, UPB Sync `main` 0e80fad).

## Auftrag

Nutzer (Chat, 2026-11-06, wörtlich): „Wir sprechen ja schon über support für verschiedene Panda / moodle Elemente wie
Videos, eingebettete Bilder, Texte usw. Falls nicht schon geschehen schaue dir bitte an was Moodle dabei grundsätzlich
unterstützt, damit wir Elemente nicht "übersehen" nur weil meine Kurse das nich als Beispiel hat.“

Nutzer (Chat, 2026-11-07, wörtlich): „Approved all suggestions“. Die Vorschläge des Root waren: (1) andere Forentypen
nicht spiegeln, Hinweis und PANDA-Link in `instructions.md` („Forum: nicht gespiegelt“); (2) `youtube-nocookie` und
YouTube Shorts über den vorhandenen YouTube-Weg laden, Vimeo und andere externe Videodienste als Link; (3) externe Links
ohne Query oder Fragment (z. B. öffentliche Uni-Seiten) behalten statt „[Link entfernt]“, Links mit Session, Token oder
`sesskey` bleiben entfernt; (4) Wiki-Seiten nicht abrufen, weil jede Ansicht einen gemeinsamen Zähler erhöht; Hinweis
und Link.

Regel des Nutzers 2026-11-04 (Zitat bei D142): Bei Blockern die empfohlene oder einfachste Variante annehmen und
nachträglich fragen.

Vorgaben des Root (Auftrag 2026-11-06, Handoff freigegeben):

- Umfang: P1-Lücken der Recherche (eingeschränkte Aktivitäten; Ordner auf der Kursseite; ViMP in Texten und
  ViMP-Links; fehlende `pluginfile`-Komponenten; Audio als Video; Kursformate; URL oder Datei eingebettet bzw. im Frame
  einschließlich `?embed=1`), P2 (H5P-Platzhalter; Bücher über `tool/print/index.php`, Nebenwirkung prüfen), P3
  optional (lokale Links), die Nutzerentscheidungen 1–4.
- Je Lücke Verhalten, Policy-Änderung mit Moodle-Beleg der Nebenwirkung und Tests; Fixtures synthetisch nach dem
  Moodle-Renderer, nie echte Seiten.
- Allgemeine Robustheitsregel: Ein unbekanntes Element überspringt nur sich selbst, wird mit festem Code geloggt und
  lässt nie den ganzen Kurs scheitern; Ausnahmen benennen, wo ein voller Fehler der Sicherheit dient.
- Vertragspunkte außerhalb der Nutzerentscheidungen: empfohlene oder einfachste Option, markiert „provisorisch —
  Annahme des Root, nachträglich zu bestätigen“, mit Optionen und Erklärung in einfachen Worten.
- Überschneidungen mit user-decisions, operator-config (Nummerierung, Abflachen nach „A!“ 2026-11-06, Regex L1) und
  download-passes (zuletzt) benennen; Plan gegen den Stand nach user-decisions und operator-config.
- Lieferung gestaged, kein Commit: `decisions.md` ab D230, Delta in `spec.md` und `request-policy.md`, Umsetzungsplan
  `moodle-coverage.md` mit Tests, diese Datei. Nur Doku; keine Requests an PANDA, PAUL oder Uni-Seiten; `.env`,
  `panda.examples/`, HAR-Dateien und `.local/export/` nicht lesen.

Abnahmekriterien der Spec-Phase:

- Jede Lücke aus dem Umfang hat Verhalten, Policy-Delta mit Beleg (Moodle-Datei und Zeile) und Tests im Plan.
- Jede Vertragsänderung außerhalb von D230–D233 ist als provisorische Annahme des Root mit Optionen festgehalten.
- Die Nebenwirkung der Buch-Druckansicht ist am Moodle-Code geprüft.
- `git diff --cached --check` sauber; `check-contracts` und `check` 0 Befunde; Doku-Tests grün.

## Abschluss

- **Basis-Commit:** 58971c6 (`main`), leichter Tag `pkg/moodle-coverage-spec/start`; Branch
  `docs/moodle-coverage-spec`, Worktree `.local/agents/worktrees/moodle-coverage-spec`. Verlauf der Basis: Der Auftrag
  nannte 0e80fad. (1) Während des Entwurfs wurde user-decisions nach `main` gemergt (7688da5); der Branch hatte noch
  keine Commits und wurde vorgespult, der Tag auf 7688da5 versetzt (Drafter, 2026-11-06). (2) Nach Runde 1 wurde
  operator-config-addendum-spec gemergt (58971c6, D210–D217). Auf Anweisung des Root (2026-11-06) wurde der gestagte
  Stand (Indexbaum `55ca16ec8443`) als Patch gesichert, der Branch auf 58971c6 vorgespult und der Patch mit
  `git apply --3way --index` neu angewendet; der Tag steht auf 58971c6. Konflikte: `decisions.md` (D210–D217 von
  `main` und D230–D245 beide behalten, die zwei Bereichsvermerke zu einem zusammengeführt) und die Statuszeile von
  `spec.md` (beide Deltas behalten); `request-policy.md` und die übrigen Spec-Abschnitte ohne Konflikt. Danach die
  Überschneidungen mit operator-config im Plan (§12, §3.3, MC1) gegen den gemergten Text geprüft: Abflachen nur für
  `resource`, Nummerierung mit Buchstabenpräfix, Medienschlüssel mit Besitzer. Der Code ist von 7688da5 bis 58971c6
  unverändert, die Befunde in Plan §2 gelten weiter.
- **Belege (Drafter, 2026-11-06):** Moodle `git -C /workspace/moodle show origin/MOODLE_405_STABLE:<pfad>` (c0690bbc765),
  Zeilen in D234–D245 und request-policy §3.1. Buch-Druckansicht: `mod/book/tool/print/index.php` ganz gelesen, `grep`
  nach `book_printed`/`chapter_printed` über den Baum (keine eigenen Beobachter), kein `book_view()` und kein
  Abschluss. UPB Sync `main` 7688da5 gelesen (Plan §2 B1–B13); Pläne operator-config, download-passes, user-decisions
  nur gelesen.
- **Proben (Drafter, 2026-11-06, auf dem gestagten Entwurf):** `git diff --cached --check` sauber;
  `rename_to_english.py check` und `check-contracts` je 0 Befunde; `tests/test_contract_docs.py`,
  `tests/test_repository_layout.py`, `tests/test_english_contracts.py` und
  `packages/core/tests/net/test_policy_rules.py` 376 passed (32 Policy-IDs unverändert); `.githooks/pre-commit` auf
  dem Index Exit 0. Nach der Umnummerierung (D230–D245), nach Runde 1, nach der Neuanwendung auf 58971c6,
  nach Runde 2 und nach Runde 3 ebenso (sauber, je 0 Befunde, 376 passed, Exit 0).
- **Review-Runden:**
  - Runde 1 (Codex über den Root, 2026-11-06, `.local/agents/reviews/moodle-coverage-spec-r1.json`, auf Indexbaum
    `30082097f111`): nicht freigabefähig, 1 high, 2 medium; Request-Sicherheit der neuen Pfade P4, P5 und der
    Umleitungen ohne Befund. Eingearbeitet:
    - MC-R1 (high) D232 behielt beliebige Pfade auf Uni-Hosts ohne Query und Fragment; ein nicht registrierter
      Freigabeschlüssel im Pfad (z. B. `/s/<token>`, `/index.php/s/<token>`) wäre gespeichert worden, gegen die
      Bedingung des Nutzers. Damals (in Runde 2 ersetzt, siehe unten) streng: feste Liste öffentlicher Uni-Webserver, Schlüsselfilter für Pfadsegmente
      (Freigabemarker, lange Buchstaben-Ziffern-Folgen, Base64-artige), sonst „[Link entfernt]“; als provisorische
      Ausformung mit Optionen A–C, bis der Nutzer Frage 13 beantwortet. D232, spec §7.1, §8 E20, Plan §7.1, MC28, MC29, R6.
    - MC-R2 (medium) Die Buch-Druckansicht hat `body#page-mod-book-print` (URL `/mod/book/print.php`,
      `mod/book/tool/print/index.php` Z. 55; `lib/pagelib.php` Z. 1518–1519, 2028–2036; `print.css` Z. 4), nicht
      `page-mod-book-tool-print-index`. Erkennung und Fixture in Plan §5.4, §9 berichtigt (am Moodle-Code nachgeprüft).
    - MC-R3 (medium) Die Fehlergrenze für eingebettete Medien umfasste einen ganzen Text; ein schlechter Knoten nahm
      alle Links des Textes mit. Jetzt je Medienknoten in `media_links`; ein nicht merkbares Secret lässt weiter den
      ganzen Kurs scheitern. Plan §3.1, §3.4, MC23 (gemischter Fall: gültiges Bild neben nicht erkennbarem
      ViMP-Iframe), spec §8 E20.
  - Runde 2 (Codex über den Root, 2026-11-06, auf Indexbaum `731d8b774feb`): MC-R2 und MC-R3 behoben; MC-R1 weiter high.
    Hostliste plus Heuristik beweist nicht, dass ein Pfad öffentlich ist; Codex fand durchrutschende Pfade (`/S/…`,
    `/Share/…`, `/%53hare/…`, 15-stellige, reine Ziffern- oder Kleinbuchstaben-Schlüssel, base64url mit `-`), und die
    Heuristik entfernte harmlose Pfade. Eingearbeitet nach Vorgabe des Root: Heuristik gestrichen; D232 Option A als
    vorläufiger Standard bis zur Antwort auf Frage 13: Für Links auf Hosts der Uni-Hostliste bleiben nur Beschriftung
    und bloßer Host als Text („Vorlesungsverzeichnis (www.uni-paderborn.de)“), nie Pfad, Query oder Fragment; alle
    anderen Uni-Hosts außer PANDA „[Link entfernt]“. Optionen B (volle Pfade, nur nach ausdrücklicher Zustimmung zum
    Restrisiko) und C (alle entfernen wie bisher); Preis von A in einfachen Worten in D232. D232, spec §7.1, §8 E20,
    Plan §1, §7.1, §11 Schritt 10, MC28 (Runde-2-Pfade und harmlose Pfade: kein Pfadsegment in der Ausgabe), MC29, R6.
  - Runde 3 (Codex über den Root, 2026-11-06, auf Indexbaum `96fd903287a6`): freigabefähig; MC-R1 bis MC-R3 behoben;
    1 medium. Eingearbeitet:
    - MC-R4 (medium) MC28 und MC29 deckten die Textkanäle nicht ausdrücklich ab. Codex zeigte am heutigen Matcher
      (`output/links.py` Z. 20): `HTTPS://…` bleibt unverändert, `https://www.upb.de/download/(ProbeToken)` wird zu
      `www.upb.de(ProbeToken)`; eine Änderung nur in `canonical()` erfüllt den Vertrag also nicht. Jetzt: Plan §7.1
      verlangt einen Matcher ohne Rücksicht auf die Schreibweise des Schemas, mit Klammern innerhalb der URL und
      Abtrennung nur von Satzzeichen am Ende bzw. einer umschließenden Klammer; MC28 prüft Linkbeschriftung,
      Fließtext und Autolink, Bild-`alt`, Markdown-Verweisziel, Bild-`src` über den Host-Marker und negativ das
      `title`-Attribut, jeweils mit `HTTPS://` und Klammer- bzw. Satzzeichenformen; MC29 dieselben Fälle über alle
      Schreibwege.
- **Nummern:** Zuerst als D200–D215 entworfen; auf Hinweis des Root (2026-11-06, Kollision mit dem parallelen Paket
  operator-config-addendum-spec, D210–D217) in gleicher Reihenfolge auf D230–D245 verschoben.
- **Nutzerentscheidungen:** D230–D233 entschieden (2026-11-07); Ausformungen in D230–D232 und D234–D245 provisorisch,
  nachträglich beim Nutzer zu bestätigen.
