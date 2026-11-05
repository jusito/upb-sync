# Plan secret-check-speed: schnellere Secret-Prüfung ohne Verhaltenswechsel

Status: kleines Code-Paket 2026-11-05 · Grundlage: Recherche `.local/agents/research/download-performance.md`
(Paket 1, Vorschläge A und C), Regel D95 (Pakete nachvollziehbar halten).

## Auftrag

Nutzer (2026-11-04, AskUserQuestion zu den Folgepaketen): Freigabe „Download performance“. Ausgangsbeobachtung des
Nutzers: Während eines Syncs ist ein CPU-Kern voll ausgelastet (htop, `.local/agents/bugs.md`, 2026-11-03).

Zuschnitt (Root, nach der Recherche): Paket 1 `secret-check-speed` = A + C, nur
`packages/core/src/upb_sync_core/secret/register.py` und dessen Tests, kein Vertragswechsel. Dazu ein
Messskript `scripts/dev/time_secret_check.py` auf synthetischen Daten. Nicht im Umfang: Download-Durchgänge,
Ablage-Verträge, `reserve()`, Integritäts-Scan (späteres Paket `download-passes`, braucht erst eine Entscheidung).

## Vorgehen

1. **C zuerst: Memo für `SecretRegister.contains`.** Ergebnis je geprüftem Byte-String merken. Jeder Eintrag trägt
   den Registerstand (`_count`), unter dem er berechnet wurde; nach `remember` mit neuen Varianten gilt er nicht
   mehr. Der Stand wird erst nach dem Erweitern der Varianten erhöht, damit kein Eintrag mit altem Ergebnis unter
   neuem Stand entsteht. Größe begrenzt (Einträge und Bytes der Schlüssel); bei Überlauf wird der Cache geleert.
2. **A: schneller `StreamChecker` mit gleichen Ergebnissen.** Eine dekodierte Ansicht unterscheidet sich vom
   Rohstrom nur an Stellen, die ihr Dekodierer geändert hat. Ein Treffer, der keine solche Stelle berührt, besteht
   aus Rohbytes, die die raw-Ansicht im selben oder einem früheren Aufruf gesehen und gemeldet hat. Daher sucht jede
   dekodierte Ansicht nur in Fenstern ± (längste Variante − 1) um geänderte Stellen, plus den noch „schmutzigen“
   Anfang des Überhangs aus dem vorigen Aufruf. percent_plus sucht nur Varianten mit Leerzeichen vollständig (sonst
   identisch mit percent). html dekodiert nur Segmente ab `&#<Ziffer>`, `&#x<hex>` oder `&<2 Buchstaben>`.
   Rückfall auf die bisherige Vollsuche:
   - je Aufruf bei dichten Auslösern (mehr als 1/128 der Bytes);
   - dauerhaft, sobald das Register seit dem Anlegen des Prüfers gewachsen ist (jede neue Variante, nicht nur
     längere; Abweichung vom Prototyp, siehe Abschluss);
   - dauerhaft nach dem ersten positiven Ergebnis, damit auch ein Weiterprüfen nach einem Treffer dieselben
     Ergebnisse liefert.
   Bytes, Zurückhalten, Überhang, Rückgaben und Ausnahmegründe bleiben identisch.
3. Der bisherige `StreamChecker` und das bisherige `contains` bleiben als Referenz (Orakel) in den Tests.

## Tests (Test zuerst)

- C: zweiter Aufruf mit gleichem Inhalt dekodiert nicht erneut (rot vor C); nach `remember` eines im Inhalt
  stehenden Secrets wird es erkannt, auch über `contains_structure`; Größenbegrenzung; Property-Test gegen das
  Referenz-`contains` bei wachsendem Register.
- A: differenzieller Fuzz-Test (feste Seeds, deterministisch, in der Suite) gegen den Referenzprüfer: gleiche Folge
  von `release`-Rückgaben, `finalize`, Ausnahmen und `comparison`, sowie gleiche `check`/`finish`-Folgen.
  Gezielte Fälle: Chunkgrenzen (jede Teilung), alle Kodierungsvarianten des Registers, überlappende Secrets,
  Unicode, dichter Text, Register wächst mitten im Strom (kürzere und längere Variante, die im Strom steht).
  Dekodier-Bausteine: zusammengesetzte Fenster-Dekodierung gleich der vollen Dekodierung je Ansicht; alle Namen in
  `html.entities.html5` beginnen mit zwei ASCII-Buchstaben.
- Gleichwertigkeitstests für A sind gegen den alten Prüfer per Konstruktion grün; sie gelten als Schutz (Wächter),
  nicht als rot/grün-Nachweis.

## Abnahme

- Prüfungen: `uv sync --offline --frozen`; Suite
  `PYTHONDONTWRITEBYTECODE=1 uv run --offline --no-sync --no-env-file pytest -q -p no:cacheprovider`;
  `.venv/bin/python -B scripts/dev/rename_to_english.py check` und `check-contracts`; `uv lock --offline --check`.
- Messung vorher und nachher mit `scripts/dev/time_secret_check.py` (synthetisch, ohne Netz): MB/s von
  `release` bei 12 Secrets auf Zufallsbytes und dichtem Text, Speicherstände über `state.save` bei 100, 1000 und
  5000 Einträgen.

## Abschluss

- **Basis-Commit:** 6529f6d (`main`), leichter Tag `pkg/secret-check-speed/start`. Umgesetzt ab Plan-Commit e9122b7.
- **Commits:**
  - e9122b7 `docs`: dieser Plan.
  - 16a2b64 `test`: Memo-Tests (rot) und Messskript.
  - 159f3bb `perf`: Memo für `contains` (C).
  - 7fa44d2 `test`: alter Prüfer als Orakel, Fuzz, gezielte Fälle (rot).
  - 9570abf `perf`: schneller Prüfer (A).
  - dbf2b72 `chore`: Namen nach Glossar.
  - Dazu dieser Abschluss (817a7d2).
- **Integration von `main`:**
  - Auftrag des Root: `main` war auf 7b627a7 (follow-ups) weitergerückt.
  - Merge `main` → Branch (7240963, `--no-ff`) ohne Konflikt. In `scripts/dev/english_words.toml` stehen beide
    Ergänzungen: `"clen", "lmt"` von follow-ups in der Mitte der Liste, die 35 Wörter dieses Pakets am Ende.
  - Prüfungen auf 7240963 (Baum 978ed05):
    - `uv sync --offline --frozen` ok;
    - Suite 3378 passed;
    - `rename_to_english.py check` und `check-contracts` je 0 Befunde;
    - `uv lock --offline --check` ok.
  - Zweite Integration (Auftrag des Root): Merge `main` 6ef1512 (user-decisions-spec, nur Doku) → 12748fc ohne Konflikt,
    Baum f1b0866; Suite 3405 passed, `check`/`check-contracts` je 0 Befunde, `uv sync`/`uv lock --check` ok.
- **Rot/Grün:**
  - C: `test_contains_memo.py` gegen das Register von `main` ergab 4 failed (Memo-Treffer, Strukturprüfung, gleiches
    Secret erneut, Größenbegrenzung) und 2 Wächter passed (Invalidierung, Property-Test). Nach 159f3bb grün.
  - A: `test_stream_checker_reference.py` gegen das Register nach C ergab 5 failed (Fensterdekodierer je Ansicht ×4,
    html dekodiert nur Entity-Segmente) und 110 Gleichwertigkeits-Wächter passed. Nach 9570abf grün.
- **Mutationsprobe** (Abnahme der Tests, nicht in der Suite): Gebrochene Varianten des schnellen Prüfers und wie
  viele Tests sie fangen:
  - Wachstumsregel des Prototyps (nur bei längerer Variante zurückfallen): 2 failed.
  - Ohne Rand: 8 failed.
  - Rand − 1: 1 failed.
  - Ohne Änderungs-Präfix: 2 failed.
  - Präfix − 1: 1 failed.
  - Ohne Vollsuche nach einem Treffer: 1 failed.
  - Fenster nie durchsucht: 46 failed.
  - percent_plus sucht nichts: 1 failed.
  - html-Kandidat ohne `&#<Ziffer>`: 22 failed.
  - Ohne Dicht-Zweig: 0 failed. Das ist erwartet, weil die Fenstersuche auch ohne ihn exakt ist; der Zweig spart
    nur Zeit.
- **Fuzz** (in der Suite, Seeds 1–8 × 400 Runden): 3200 Runden. Je Runde werden die `release`/`finalize`-Folge
  samt Ausnahme und `comparison` sowie die `check`/`finish`-Folge mit Grund verglichen (auch nach einem Treffer).
  1518 Runden mit Treffer, 1164 mit Register-Wachstum mitten im Strom (521 davon mit Treffer). 0 Abweichungen.
- **Abnahme:**
  - `uv sync --offline --frozen` ok.
  - Suite: 3357 passed (vorher 3236; +121 neue Tests).
  - `rename_to_english.py check` und `check-contracts`: je 0 Befunde.
  - `uv lock --offline --check` ok.
  - Baum dbf2b72: 41e6a2c.
  - Kein Docker-Gate: nur Bibliothekscode, kein Compose-Pfad geändert.
- **Messung** (`scripts/dev/time_secret_check.py`):
  - Aufbau: synthetisch, Seed 20261105, 12 Secrets, 71 Varianten, längste 80 Bytes; Dev-Container, Python 3.14.
  - Vorher mit dem `register.py` von 6529f6d, nachher mit dbf2b72, gleiches Skript.

  | Messung | vorher | nachher |
  |---|---|---|
  | `release`, Zufallsbytes 64 MB, Chunks 64 KiB | 10,3 MB/s | 44,7 MB/s |
  | `release`, dichter Text 16 MB | 7,3 MB/s | 7,4 MB/s (Dicht-Rückfall) |
  | `release` ohne Secrets | 17 729 MB/s | 15 489 MB/s (Rauschen) |
  | `state.save` 100 Einträge: erster / folgende | 123 / 123–125 ms | 51 / 6–7 ms |
  | `state.save` 1000 Einträge: erster / folgende | 1188 / 1169–1184 ms | 405 / 43–45 ms |
  | `state.save` 5000 Einträge: erster / folgende | 5860 / 5799–5929 ms | 1872 / 203–210 ms |

  „Folgende“ heißt: Je Speicherstand kommt ein neuer Eintrag hinzu, wie im Sync. Nach jedem Register-Wachstum ist
  der nächste Speicherstand kalt, also wie „erster“.
- **Abweichungen vom Prototyp und vom Auftrag:**
  1. Rückfall auf die Vollsuche bei *jedem* Register-Wachstum, nicht nur bei einer längeren Variante.
     - Grund: Eine neue, nicht längere Variante kann wörtlich im Überhang einer Ansicht oder in einem
       zurückgehaltenen `&name`-Kandidaten stehen, den die raw-Ansicht schon hinter sich hat.
     - Belegt durch `test_shorter_secret_learned_mid_stream_*`; die Prototyp-Regel fällt dort durch (siehe
       Mutationsprobe).
     - Kosten: Nur Ströme, in denen das Register wächst (Y3-Stücke mit neuem Cookie), laufen danach mit alter
       Geschwindigkeit.
  2. Dauerhafte Vollsuche nach dem ersten Treffer. Ohne sie wichen `check`-Folgen nach einem Treffer ab; `release`
     bricht dort ohnehin ab.
  3. percent_plus ohne mitgeführte Spannen der percent-Ansicht: Nur Varianten mit Leerzeichen werden voll gesucht,
     alle anderen deckt die percent-Ansicht im selben Aufruf ab. raw wird explizit voll gesucht.
  4. Memo mit Registerstand je Eintrag statt Leeren in `remember`. Seit Review-Runde 3 ist dieser Stand die
     Variantenmenge selbst (Identität), nicht mehr der Zähler; siehe SCS-R7. Seit Runde 4 hält der Eintrag die
     Menge nur schwach, und `remember()` leert das Memo beim Wachstum; siehe SCS-R9.
  5. Außerhalb des Zuschnitts „nur `register.py` und Tests“:
     - `scripts/dev/time_secret_check.py` (Messskript, vom Root zugelassen);
     - 47 englische Wörter in `scripts/dev/english_words.toml` (35, Review-Runde 1 sechs, Runde 3 sechs weitere), weil `rename_to_english.py check` jedes neue
       englische Wort ohne Glossar-Eintrag meldet (bisherige Praxis der Code-Pakete). Der Branch
       `feat/follow-ups` hängt dort womöglich auch an; ein Konflikt wäre eine Listenzeile.
  6. Kein Caller geändert, kein Vertrag geändert.
- **Befund außerhalb des Umfangs:** Ein Secret mit Nicht-BMP-Zeichen, das nur als `\u`-escaped JSON mit Surrogat-Paar
  im Strom steht, findet schon `main` nicht. Unverändert und als Test festgehalten
  (`test_non_bmp_json_surrogate_pair_is_unchanged`); Notiz in `.local/agents/bugs.md`.
- **Review-Runden:**
  - **Runde 1** (Codex nach D71, Auftrag des Root): „freigabefähig“, 5 Befunde low. Der Reviewer hat 20 000
    Fuzz-Seeds und rund 90 000 Randproben gegen den alten Prüfer laufen lassen: 0 Abweichungen. Behoben in 8f1a346:
    - **SCS-R1:** Die Fenstersuche setzt voraus, dass das Register während eines Aufrufs nicht wächst. Wächst es
      zwischen zwei Ansichten (`remember()` aus einem anderen Thread), durchsucht der Aufruf jetzt alle seine Ansichten
      erneut mit den aktuellen Varianten und bleibt danach bei der Vollsuche. Die Vorbedingung steht im Docstring.
      - Test `test_growth_between_views_is_caught_at_least_like_before` (4 Kodierungen × 6 Einstiegsstellen): Der
        schnelle Prüfer gibt nichts frei und meldet `variant_finding` im selben Aufruf.
      - Der alte Prüfer gibt bei später Einstiegsstelle mindestens so viel frei, weil seine früheren Ansichten noch
        mit den alten Varianten gesucht haben. „Gleich wie vorher“ gilt daher nur, wenn das Wachstum vor dem Aufruf
        liegt. Sonst ist das Ergebnis mindestens so streng wie vorher (fail closed); das ist eine Abweichung vom
        Wortlaut des Befunds.
    - **SCS-R2:** Die Lücke bei Nicht-BMP-Zeichen in JSON ist breiter: Paar in Großbuchstaben, gemischtes Paar und
      ein einzelnes escaptes ASCII-Zeichen werden ebenfalls nicht gefunden, alt wie neu, `contains` wie Strom. Das ist
      selbst nachgeprüft. Die Notiz in `.local/agents/bugs.md` ist erweitert und als eigenes künftiges Paket
      markiert. Hier keine Änderung.
    - **SCS-R3:** Payloads über 1/32 von `MEMO_BYTES` (1 MiB) werden geprüft, aber weder gemerkt noch leeren sie das
      Memo. Memo-Schreiben und `remember()` teilen ein Lock (Test `test_oversized_payload_keeps_the_memo`).
    - **SCS-R4** (bestand schon vor dem Paket): `remember()` ersetzt die Variantenmenge, statt sie zu verändern. Leser
      iterieren über ihre eigene Referenz und lesen sie nach dem Registerstand; ein Ergebnis gilt so für einen
      Variantenstand mindestens so neu wie der gelesene Stand (fail closed). Tests:
      `test_contains_while_the_register_grows` (deterministisch) und
      `test_contains_under_concurrent_remember_stress` (30 Runden, 3 Leser, 1 Schreiber, Umschaltintervall 1 µs).
    - **SCS-R5:** `_VIEWS` besteht aus benannten Einträgen (`_View`: `search`, `sites`, `trigger`). `_search`
      verzweigt nach der Suchart statt nach Indizes; `_SITES` und `_TRIGGERS` entfallen. Der Orakel-Prüfer in den
      Tests liest `withhold` und `decode` über die Feldnamen.
    - **Rot vor dem Fix:** 12 failed (übergroße Payload; `contains` bei wachsendem Register mit
      `RuntimeError: Set changed size during iteration`; Stresstest mit 262 RuntimeErrors; Wachstum zwischen
      Ansichten ×9). Die ersten Fassungen der R1-Tests verglichen nur den Endgrund und waren deshalb grün (der Fund
      kam erst in `finalize`, nach der Freigabe); sie prüfen jetzt auch die freigegebenen Bytes.
    - **Grün nach dem Fix:**
      - Mutationsprobe: ohne die erneute Suche fallen 9 Tests.
      - Die Werkzeuge des Reviewers (`diff_fuzz.py`, `edge_probe.py`) liefen gegen eine Kopie des neuen Moduls in
        einem eigenen Verzeichnis: 5000 Seeds und 65 928 Randproben, 0 Abweichungen.
      - Messung nach dem Fix: 46,4 MB/s Zufallsbytes, dichter Text 7,9 MB/s, `state.save` 1000 Einträge 417 / 42–47 ms;
        also keine Verschlechterung.
    - **Abnahme auf 8f1a346** (Baum a32f7b3):
      - Suite 3405 passed;
      - `rename_to_english.py check` und `check-contracts` je 0 Befunde;
      - `uv sync --offline --frozen` und `uv lock --offline --check` ok.
  - **Runde 2** (Codex nach D71): „freigabefähig“. Der Reviewer hat SCS-R1 bis R5 als behoben bestätigt (12 000
    Fuzz-Seeds, 66 000 Randproben, 0 Memo-Race-Fehler). Ein neuer Befund low, behoben in 1713fcb:
    - **SCS-R6:** `remember()` ersetzt die Variantenmenge, bevor es den Zähler erhöht. Endet ein Aufruf
      dazwischen, übersah die zählerbasierte Prüfung das Wachstum, und der Aufruf gab Daten frei.
      - Fix: Der Prüfer behält die Menge, mit der er angelegt wurde, sucht im Fenstermodus mit ihr und vergleicht
        am Anfang und am Ende jedes Aufrufs per Identität (`is not`). Die Menge wird beim Wachstum ersetzt, nie
        verändert; ihr Wechsel zeigt das Wachstum also schon vor dem Zähler. Der Zähler dient nur noch dem Memo.
      - Der Docstring behauptet nur, was der Code garantiert: Vollsuche ab einem Aufruf mit anderer Menge, erneute
        Suche bei Wechsel bis zum Ende des Aufrufs, ein späterer Wechsel zählt als Wachstum vor dem nächsten Aufruf.
    - **Rot vor dem Fix:** 10 failed.
      - Wachstum zwischen Ansichten mit pausiertem `remember()`, Zähler erst nach dem Aufruf: ×9, neue Variante
        `paused_remember` des R1-Tests.
      - Menge zwischen zwei Aufrufen ersetzt, Zähler noch nicht nachgezogen:
        `test_set_changed_between_calls_without_count_is_caught_like_before`.
    - **Grün nach dem Fix:**
      - 259 Secret-Tests passed.
      - `midcall2.py` des Reviewers gegen eine Kopie des neuen Moduls: alle fünf Einstiegsstellen melden
        `variant_finding`, wie der alte Prüfer.
      - `diff_fuzz.py` mit 6000 Seeds und `edge_probe.py` mit 65 928 Proben: 0 Abweichungen.
    - **Abnahme auf 1713fcb** (Baum 3909768):
      - Suite 3430 passed;
      - `rename_to_english.py check` und `check-contracts` je 0 Befunde;
      - `uv sync --offline --frozen` und `uv lock --offline --check` ok.
  - **Runde 3** (Codex, wieder verfügbar, prüft nach D71): „nicht freigabefähig“, zwei Befunde high, beide in
    `contains()`. Der StreamChecker bestand die Proben des Reviewers (5000 Differenzfälle, 48 Wachstumsabläufe,
    0 schwächer). Befunde in `.local/agents/reviews/secret-check-speed-r3-codex.json`, behoben in 3866e4f:
    - **SCS-R7 (high):** Das Memo prüfte Einträge nur über `_count`. `remember()` veröffentlicht die neue Menge
      aber vor dem Zähler. Ein dazwischen pausierter Schreiber ließ `contains()` ein gemerktes False liefern, wo
      das alte `contains()` True liefert.
      - Fix: Jeder Memo-Eintrag hält die Variantenmenge, unter der er berechnet wurde (starke Referenz). Ein
        Treffer gilt nur, solange `self._variants is` diese Menge ist.
      - `_count` dient nur noch `len(register)`. Das ist öffentliche API auf `main` und in `test_register.py`
        geprüft, bleibt also.
    - **SCS-R8 (high):** `contains()` fror die Menge vor `_views()` ein. Lernte ein anderer Thread währenddessen ein
      enthaltenes Secret, lieferte es False, das alte True.
      - Fix: Nach der Prüfung vergleicht `contains()` die Menge per Identität. Hat sie gewechselt, prüft es mit der
        neuen erneut, bis sie stabil ist; ein True gilt sofort, weil spätere Mengen frühere enthalten. Das gilt
        auch für übergroße Payloads.
      - Gemerkt wird nur ein Ergebnis zu einer Menge, die während der Prüfung gleich blieb.
      - Der Test `test_contains_while_the_register_grows` verlangt jetzt strikt True.
    - **Dabei gefunden:** Der neue Test mit pausiertem Schreiber zeigte, dass `contains()` beim Merken auf das Lock
      des pausierten `remember()` wartete. Leser nehmen das Lock jetzt nicht blockierend und lassen das Merken
      aus, wenn ein Schreiber es hält.
    - **Rot vor dem Fix:** 4 failed, je `assert False is True`:
      - strikte Fassung von `test_contains_while_the_register_grows`;
      - `test_cached_negative_is_not_used_while_remember_is_paused` (echter Schreiber-Thread, per `sys.settrace`
        vor `self._count += 1` angehalten; die Zeile wird aus dem Quelltext ermittelt);
      - `test_secret_learned_during_decoding_is_found[memo|oversized]` (Schreiber-Thread schließt `remember()`
        ab, während `_views()` wartet).
    - **Grün nach dem Fix:** 262 Secret-Tests passed.
      - Proben des Reviewers gegen den Branch, die R7-Probe mit angepasster Zeilennummer: neu und alt jeweils
        True; 48 Wachstumsabläufe: nicht schwächer.
      - Eigene Wiederholung gegen eine Kopie des Moduls: `diff_fuzz.py` 6000 Seeds und `edge_probe.py` 65 928
        Proben, je 0 Abweichungen; `memo_race.py` 300 Runden, 0 veraltet, 0 RuntimeErrors; `midcall2.py` alle fünf
        Einstiegsstellen `variant_finding`.
      - Messung: 44,9 MB/s Zufallsbytes, `state.save` 1000 Einträge 461 / 42–45 ms; unverändert.
    - **Abnahme auf 3866e4f** (Baum b10cba4):
      - Suite 3433 passed;
      - `rename_to_english.py check` und `check-contracts` je 0 Befunde;
      - `uv sync --offline --frozen` und `uv lock --offline --check` ok.
    - Der Suite-Lauf von Codex scheiterte in seiner Sandbox an gesperrten lokalen Sockets (PermissionError); das
      liegt an der Umgebung, nicht am Code. Die Suite oben lief lokal.
  - **Runde 4** (Codex nach D71): „freigabefähig“. SCS-R7 und R8 sind bestätigt behoben. Ein neuer Befund medium,
    behoben in 3c86c17:
    - **SCS-R9 (medium):** Jeder Memo-Eintrag hielt die ganze Variantenmenge. Nach Register-Wachstum hielten
      unberührte Einträge die alten Mengen am Leben; die Grenzen für Einträge und Bytes zählen diese Tabellen nicht.
      Probe des Reviewers: 600 abwechselnde `remember`/`contains`-Aufrufe ergeben 600 gehaltene Mengen, rund
      48,9 MB, gegenüber 131 KB für die aktuelle Menge; das Wachstum ist quadratisch.
    - **Fix:**
      - Ein Eintrag hält nur noch eine schwache Referenz auf seine Menge (`weakref.ref`).
      - Gültig ist ein Eintrag nur, solange `ref() is self._variants` gilt. Eine tote Referenz zeigt nie auf eine
        spätere Menge.
      - `remember()` leert beim Veröffentlichen einer neuen Menge unter dem Lock das Memo und setzt die
        Byte-Zählung zurück.
      - Gespeichert wird nur, wenn die Menge unter dem Lock noch die aktuelle ist.
      - Wiederholte Prüfung (R8), Identitätsvergleich (R7) und nicht blockierendes Lock bleiben.
    - **Abweichung vom vorgeschlagenen Weg:** Der Vorschlag war ein Generations-Token, das zusammen mit der Menge
      atomar veröffentlicht wird. Umgesetzt ist eine schwache Referenz auf die Menge als Token. Garantien wie
      vorgeschlagen: kein alter Eintrag zählt, nichts Altes bleibt erhalten. `_variants` bleibt ein einfaches
      Attribut, das StreamChecker und Tests unverändert nutzen.
    - **Rot vor dem Fix:** 2 failed.
      - `test_repeated_growth_keeps_no_old_variant_sets`: 300 alte Mengen lebendig statt 1.
      - `test_growth_removes_the_memo_entries`: Memo nach Wachstum nicht leer.
    - **Grün nach dem Fix:** 264 Secret-Tests passed. Alle Proben liefen gegen den Stand von 3c86c17:
      - Probe des Reviewers `/tmp/upb_secret_r4_extra.py`: eine erreichbare Menge mit 80 Bytes statt 600 Mengen.
        Eigene Gegenprobe mit 600 Wechseln: 1 Eintrag, 1 erreichbare Menge.
      - Proben der Runde 3: R7-Probe mit angepasster Zeilennummer neu und alt jeweils True; Wachstum beim
        Dekodieren True; 48 Wachstumsabläufe nicht schwächer.
      - `diff_fuzz.py` 6000 Seeds und `edge_probe.py` 65 928 Proben je 0 Abweichungen; `memo_race.py` 300 Runden,
        0 veraltet, 0 RuntimeErrors; `midcall2.py` 5/5 `variant_finding`.
      - Messung: 43,8 MB/s Zufallsbytes, `state.save` 1000 Einträge 453 / 43–48 ms; unverändert.
    - **Abnahme auf 3c86c17** (Baum 81259e2):
      - Suite 3435 passed;
      - `rename_to_english.py check` und `check-contracts` je 0 Befunde;
      - `uv sync --offline --frozen` und `uv lock --offline --check` ok.
  - Runde 5: ausstehend.
- **Nutzerentscheidungen:** keine neuen. Grundlage ist die Freigabe „Download performance“ vom 2026-11-04.
