# Plan json-surrogate-check: JSON-Ansicht setzt Surrogat-Paare zusammen

Status: kleines Sicherheitspaket 2026-11-05 · Grundlage: `.local/agents/bugs.md`, Eintrag „JSON view: escaped
surrogate pair hides a non-BMP character“ (gefunden im Paket secret-check-speed, Review-Runde 1, SCS-R2), Regel D95.

## Auftrag

Root (2026-11-05, Auftrag an den Subagenten): Die Secret-Prüfung in
`packages/core/src/upb_sync_core/secret/register.py` übersieht ein Secret mit einem Zeichen außerhalb der BMP
(z. B. Emoji), wenn es nur als JSON-`\u`-Escape mit Surrogat-Paar vorkommt. Reproduziert (Secret `tok` + U+1F600 +
`-abcdef`), alt wie aktuell nicht gefunden:

- `tok\uD83D\uDE00-abcdef` (Paar groß, ASCII literal);
- `tok\uD83D\ude00-abcdef` (gemischt);
- `\u0074ok\ud83d\ude00-abcdef` (ein ASCII-Zeichen ebenfalls escaped);
- alle Zeichen `\u`-escaped, Paar klein oder groß.

Ziel: Die JSON-Ansicht dekodiert Surrogat-Paare in jeder Schreibweise der Hex-Ziffern, sodass diese Formen in
`contains()` und im Stream-Prüfer gefunden werden. Die Änderung ist strikt sicherer: Alles bisher Gefundene wird
weiter gefunden; Spannen und Fenster der Fenstersuche (secret-check-speed) bleiben korrekt; das Ergebnis bleibt
gleich der Vollsuche; ein einzelnes oder ungültiges Surrogat wird deterministisch behandelt und führt nie zum
Absturz. Durchsatz darf nicht spürbar sinken (Root: Median höchstens 10 % schlechter).

Umfang: nur `register.py`, dessen Tests unter `packages/core/tests/secret/` und diese Plandatei; Glossarwörter nur,
falls die Umbenennungsprüfung sie verlangt. Kein Merge, kein Done-Tag.

## Vorgehen

1. `_JSON_ESCAPE` erkennt zuerst ein gültiges Paar `\u` + High-Surrogat (`D800`–`DBFF`) direkt gefolgt von `\u` +
   Low-Surrogat (`DC00`–`DFFF`), Hex-Ziffern in beliebiger Groß-/Kleinschreibung, und dekodiert es zu einem Zeichen
   (UTF-8, 4 Bytes). Alles andere bleibt wie bisher: einzelne oder vertauschte Hälften werden weiter je Hälfte mit
   `surrogatepass` dekodiert (3 Bytes), ungültige Escapes bleiben stehen. Das entspricht `json.loads`, das Paare
   ebenfalls unabhängig von der Schreibweise zusammensetzt und einzelne Hälften stehen lässt.
2. Dieselbe Regex speist `_json_decoded` und `_sites_json`; ein Paar ergibt eine Spanne von 4 Bytes. Die
   Fensterlogik ist von den Varianten und Spannenlängen unabhängig und bleibt unverändert.
3. Zurückhalten am Chunkende (`_open_json`): zusätzlich zu einem unvollständigen Escape wird ein vollständiges
   High-Surrogat-Escape am Ende (mit gerader Zahl vorangehender Backslashes) zurückgehalten, ggf. samt
   angefangenem zweitem Escape, damit ein über die Chunkgrenze geteiltes Paar zusammen dekodiert wird
   (höchstens 11 Bytes, weit unter `MAX_PENDING`).
4. Begründung „strikt sicherer“: Die neue Ansicht unterscheidet sich von der alten nur an gültigen Paaren
   (4 UTF-8-Bytes statt 6 CESU-Bytes `ED A0–AF xx ED B0–BF xx`). Eine Variante, die solche CESU-Bytes berührt,
   enthält `ED` gefolgt von `A0–BF`, endet auf `ED` oder beginnt mit einem Folgebyte; sie ist also kein gültiges
   UTF-8. Jede Variante eines Secrets, das gültiges UTF-8 ist (jedes als `str` übergebene Secret), ist ASCII oder
   gültiges UTF-8; jeder alte Treffer liegt daher ganz außerhalb der Paare und steht unverändert in der neuen
   Ansicht. Grenze siehe Abschluss (Abweichungen).

## Tests (Test zuerst)

- Rot vor der Änderung: die vier reproduzierten Formen in `contains()` (`test_register.py`) und im Stream-Prüfer
  (`test_stream_checker_reference.py`); der bisherige Wächter `test_non_bmp_json_surrogate_pair_is_unchanged` wird
  zum Test „wird gefunden“.
- `_encodings` der Gleichwertigkeitstests erhält Paar-Formen (groß, gemischt, alles escaped, ein ASCII-Zeichen
  escaped); damit laufen jede Teilung (auch mitten im Paar) und der byteweise Strom gegen die Vollsuche mit dem
  neuen Dekodierer (`ReferenceStreamChecker` über `module._VIEWS`).
- Einzelne, vertauschte, abgeschnittene und ungültige Surrogate: deterministisch, kein Absturz, gleiche Dekodierung
  wie bisher.
- Site-Dekodierung gleich View-Dekodierung, auch mit Paar-Bausteinen; Zurückhalten über alle Teilungen.
- Differenzieller Fuzz erweitert: Fragmente mit Paaren und Secrets mit Nicht-BMP-Zeichen; zusätzlich je Runde der
  alte Dekodierer als Referenz: jeder alte Treffer ist ein neuer Treffer.

## Abnahme

- `uv sync --offline --frozen`; Suite `PYTHONDONTWRITEBYTECODE=1 uv run --offline --no-sync --no-env-file pytest -q
  -p no:cacheprovider`; `.venv/bin/python -B scripts/dev/rename_to_english.py check` und `check-contracts`;
  `uv lock --offline --check`.
- Messung vorher und nachher mit `scripts/dev/time_secret_check.py`, je drei Läufe, Median.

## Abschluss

- **Auftrag:** siehe oben (Root 2026-11-05, Handoff freigegeben mit: Schreibweisen wörtlich aus `bugs.md`; zusätzliche
  Ansicht nur falls nötig und markiert; Schwelle 10 % auf den Median; rote Tests in eigenem Commit). Umgesetzt ab
  Plan-Commit `ea4b163`.
- **Basis:** `main` 2b63202 (Tag `pkg/json-surrogate-check/start`), Branch `fix/json-surrogate-check`.
- **Commits:** `ea4b163` Plan · `3928513` rote Tests · `654873c` Fix · `bf55e29` Abschluss · Runde 1:
  `c22e96a` rote Tests JSR-1/JSR-2 · `c7cc3eb` Fix · Abschluss-Nachtrag (dieser Commit).
- **Rot vor dem Fix** (`3928513`, nur `packages/core/tests/secret`): 19 failed, 301 passed. Rot: die fünf Formen in
  `contains()` (`test_json_escaped_surrogate_pair`, fünf Fälle) und im Stream-Prüfer
  (`test_non_bmp_json_surrogate_pair_is_found`, fünf Fälle, jede Teilung und byteweise), die Paar-Formen in
  `test_every_split_of_every_encoding` für `Grüße-ß€` + U+1F600 + `-x` (vier Fälle),
  `test_non_bmp_json_surrogate_pair_of_the_mixed_secret_is_found`, zwei gültige Grenzpaare (D800/DC00, DBFF/DFFF)
  im Determinismus-Test, das Zurückhalten eines geteilten Paars und der Grenzfall unten. Einzelne, vertauschte und
  ungültige Surrogate waren schon vorher deterministisch (Wächter, grün).
- **Grün nach dem Fix** (`654873c`): `packages/core/tests/secret` 320 passed; volle Suite 3491 passed (289 s);
  `rename_to_english.py check` 0 und `check-contracts` 0 Befunde; `uv sync --offline --frozen` und
  `uv lock --offline --check` ohne Fehler.
- **Fuzz** (`test_differential_fuzz`, Seeds 1–8 × 400 Runden = 3200, neu mit Paar-Fragmenten und je Runde dem alten
  JSON-Dekodierer als zweiter Referenz): 0 Abweichungen zwischen Fenstersuche und Vollsuche; 1512 Runden mit
  Treffer, 1150 mit Registerwachstum (510 davon mit Treffer); alter JSON-Dekodierer 1496 Treffer, jeder davon auch
  neu; 16 Treffer nur mit zusammengesetzten Paaren. Dazu `test_site_decoding_with_surrogate_pairs`: 20 000
  Zufallseingaben aus Paar-Bausteinen, Site-Dekodierung gleich View-Dekodierung, jeder gültige UTF-8-Teil der alten
  Dekodierung steht in der neuen, das Zurückhalten ist nie kürzer als vorher.
- **Messung** (`scripts/dev/time_secret_check.py --entries 1000`, je drei Läufe, Median):

  | Messgröße | vorher (2b63202) | nachher (654873c) |
  |---|---|---|
  | Strom Zufallsbytes 64 MB | 45,8 MB/s (46,2 / 45,2 / 45,8) | 45,7 MB/s (45,7 / 46,5 / 45,1) |
  | Strom dichter Text 16 MB | 7,8 MB/s (7,8 / 7,8 / 7,8) | 7,8 MB/s (7,8 / 7,7 / 7,8) |
  | `state.save` 1000 Einträge, erstes Speichern | 454 ms | 450 ms |
  | `state.save`, folgende Speicherungen | 44–49 ms | 43–50 ms |

  Zwischenstand vor der Endfassung: Die Suche nach dem D800–DBFF-Escape am Chunkende lief zunächst über den ganzen
  Chunk; Zufallsbytes fielen auf 41,7 MB/s (−9 %). Jetzt sucht sie nur in den letzten 6 Bytes vor dem offenen Rest.
- **Abweichungen:**
  1. *Grenze von „strikt sicherer“:* Bewiesen und getestet für jedes Secret, dessen Bytes gültiges UTF-8 sind; das
     sind alle als `str` übergebenen Secrets und damit alle Aufrufer in `packages/` und `services/` (Stand 2b63202).
     Seit Runde 1 (JSR-1) erzwungen statt nur beobachtet: `remember()` nimmt nur `str` oder `bytes` und wirft sonst
     `TypeError` (vorher machte `bytes(val)` aus einer Liste oder einer Zahl ein Byte-Secret); der einzige Aufrufer mit
     ungeprüftem JSON-Wert, `sesskey` aus `M.cfg` in `services/sync/src/upb_sync/sources/panda/session.py`, bricht bei
     einem Nicht-String mit `LOGIN_FAILED` ab, bevor er das Register erreicht. Alle übrigen Aufrufer geben `str` aus
     `parse_qs`, `urlsplit`, HTML-Attributen, Cookie-Headern oder der Umgebung weiter; `bytes` übergeben nur Tests.
     Ein als `bytes` übergebenes Secret, das kein gültiges UTF-8 ist und die CESU-8-Bytes eines Surrogats enthält
     (oder mit einem Teil davon beginnt oder endet), traf früher die einzeln dekodierten Hälften eines escapten Paars
     und trifft es jetzt nicht mehr (`test_non_utf8_bytes_secret_on_surrogate_bytes_is_the_boundary`). Die
     freigegebene Alternative, eine zusätzliche Ansicht mit der alten Dekodierung, wurde nicht gebaut: Allein ihre
     Dekodierung kostet auf dichtem Text 0,26–0,40 s je 16 MB bei 2,05 s Gesamtzeit (13–20 %, über der Schwelle). Die
     Entscheidung, ob diese Grenze bleibt, liegt beim Root.
  2. Die Bezeichner der neuen Tests wurden im Fix-Commit umbenannt (z. B. `lone` → `single`, `cesu` →
     `surrogate_bytes`), weil `rename_to_english.py check` diese Wörter nicht kennt; so blieb das Glossar
     unberührt (keine Überschneidung mit `feat/user-decisions`).
  3. Werkzeughinweis für Folgeagenten: Ein `\u`-Escape-Paar im Text eines Werkzeugaufrufs kam als fertiges Zeichen
     in der Datei an (auch einzelne BMP-Escapes); Testdaten deshalb mit verdoppeltem Backslash oder getrennten
     Literalen schreiben und Dateien mit `od -c` prüfen.
- **Review-Runden:**
  - Runde 1 (Codex, vom Root übermittelt 2026-11-06): „freigabefähig“; kein Verlust von str-Treffern (129k
    Dekodierer-Vergleiche, 5k Zufallsfälle, 10k Stresstest mit D800–DBFF-Escapes). Zwei Befunde, beide behoben, Test
    zuerst:
    - JSR-1 (medium): „alle Aufrufer übergeben str“ war nicht garantiert; `cfg["sesskey"]` kam ungeprüft aus JSON,
      `remember()` wandelte Nicht-Strings mit `bytes(val)` um (Codex: Ganzzahlliste mit CESU-8-Bytes, alt Treffer,
      neu keiner). Fix: Typprüfung in `session.py` (bestehender Code `LOGIN_FAILED`, wie die übrigen
      `M.cfg`-Prüfungen dort) und `TypeError` in `remember()` für alles außer `str` und `bytes`. Umfang dafür auf
      `session.py` und `services/sync/tests/sources/panda/test_session.py` erweitert (Auftrag des Roots).
    - JSR-2 (low): `$` passte auch vor einem abschließenden Zeilenumbruch; `_open_json(b"\\uD800\\uDE0\n")` hielt
      12 statt höchstens 11 Bytes zurück. Fix: `\Z` in `_JSON_OPEN` und `_JSON_PAIR_START`. Verhaltensneutral für
      Treffer: Der Fuzz vergleicht je Runde zusätzlich mit dem Zurückhalten per `$` (`RoundOneStreamChecker`), gleiche
      Treffer in allen 3200 Runden; Fragmente enthalten jetzt auch Zeilenumbrüche.
    - Rot (`c22e96a`, `packages/core/tests/secret` und `test_session.py`): 14 failed, 338 passed (6 sesskey-Fälle,
      5 `remember()`-Typen, 3 Zurückhalte-Fälle). Grün (`c7cc3eb`): 352 passed; volle Suite 3509 passed (288 s);
      `rename_to_english.py check` 0, `check-contracts` 0; `uv sync --offline --frozen` und
      `uv lock --offline --check` ohne Fehler.
    - Fuzz nach Runde 1 (Seeds 1–8 × 400, mit Zeilenumbrüchen): 0 Abweichungen; 1525 Runden mit Treffer, 1143 mit
      Wachstum (553 mit Treffer); alter Dekodierer 1502 Treffer, alle auch neu; 23 nur mit zusammengesetzten Paaren.
    - Messung nach Runde 1, alle Stände gleich geladen (Kopie per `PYTHONPATH`, abwechselnd, je vier Läufe, Median):
      Zufallsbytes 2b63202 42,9 · bf55e29 45,8 · c7cc3eb 45,4 MB/s; dichter Text 7,8 · 7,7 · 7,7 MB/s;
      `state.save` 1000 Einträge erstes Speichern 469 · 449 · 458 ms. Derselbe Stand c7cc3eb lief über die
      Editable-Installation des Worktrees in denselben Durchgängen nur mit 33–42 MB/s; die Ursache liegt nicht im
      Code (gleiche Datei), sie wurde nicht weiter untersucht.
  - Runde 2: ausstehend.
- **Nutzerentscheidungen:** keine neuen.
