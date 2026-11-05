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
