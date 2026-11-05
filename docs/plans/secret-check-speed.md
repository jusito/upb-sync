# Plan secret-check-speed: schnellere Secret-Prüfung ohne Verhaltenswechsel

Status: kleines Code-Paket 2026-11-05 · Grundlage: Recherche `.local/agents/research/download-performance.md`
(Paket 1, Vorschläge A und C), Regel D95 (Pakete nachvollziehbar halten).

## Auftrag

Nutzer (2026-11-04, AskUserQuestion zu den Folgepaketen): Freigabe „Download performance“. Ausgangsbeobachtung des
Nutzers: Während eines Syncs ist ein CPU-Kern voll ausgelastet (htop, `.local/agents/bugs.md`, 2026-11-03).

Zuschnitt (Root, nach der Recherche): Paket 1 `secret-check-speed` = A + C, nur
`packages/core/src/upb_sync_core/secret/register.py` und dessen Tests, kein Vertragswechsel. Dazu ein
Messskript `scripts/dev/bench_secret_check.py` auf synthetischen Daten. Nicht im Umfang: Download-Durchgänge,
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
- Messung vorher und nachher mit `scripts/dev/bench_secret_check.py` (synthetisch, ohne Netz): MB/s von
  `release` bei 12 Secrets auf Zufallsbytes und dichtem Text, Speicherstände über `state.save` bei 100, 1000 und
  5000 Einträgen.

## Abschluss

(folgt)
