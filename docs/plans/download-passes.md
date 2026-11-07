# Plan download-passes: weniger Durchgänge je Download, gleiche Secret-Zusage

Status: Entwurf 2026-11-05, Freigabe von Spec und Plan nach D71; Root-Annahmen in D180–D182 provisorisch, nachträglich
beim Nutzer zu bestätigen · Spec-Paket: [download-passes-spec](download-passes-spec.md) · Grundlage:
[decisions.md](../decisions.md) D180–D182; [spec.md](../spec.md) §5.2, §7.1; Recherche
`.local/agents/research/download-performance.md` (Paket 2: F, B, E, D, G) · setzt [user-decisions](user-decisions.md)
und [operator-config](operator-config.md) voraus (beide noch nicht auf `main`).

**Namensstand und Reihenfolge:** Code und Tests auf `main` 2013a1c. Die Umsetzung beginnt erst, wenn
`feat/user-decisions` und das Umsetzungspaket operator-config auf `main` sind. Dieser Plan beschreibt den Stand danach:
kein Dry-run (D158), keine `submissions/` (D154), Arbeitsdatei des Kodierdiensts unter `state/encoding-work/` (D159),
Aufräumen von `.tmp-<8 hex>` unter `data/` zu Beginn jedes Laufs (Plan user-decisions §6b), Kill-Helfer
`tests/helpers/kills.py`. Zeilenangaben gelten für 2013a1c und sind nach den Merges neu zu suchen. Überschneidungen: §8.

## 1. Ziel und Abgrenzung

Nutzer (2026-11-04, AskUserQuestion): Freigabe „Download performance“. Anlass: Während eines Syncs ist ein CPU-Kern
voll ausgelastet (htop, `.local/agents/bugs.md`, 2026-11-03). Paket 1 `secret-check-speed` (A, C) ist auf `main`.

Dieses Paket spart Durchgänge über dieselben Bytes, ohne die Secret-Zusage zu schwächen:

1. **F:** SHA-256 beim Schreiben bilden, statt die Datei danach neu zu lesen.
2. **B (D180):** keine zweite Registerprüfung beim Übernehmen nach `data/`, wenn das Register seit der Prüfung
   unverändert ist und die Teildatei blockweise nachweislich dieselben Bytes enthält.
3. **E (D181):** ein Integritäts-Hash je Datei und Lauf; der Start-Scan bleibt.
4. **D:** Index für `reserve()`: Kollisionsprüfung O(1) statt O(N) je Link.
5. **G (D182):** zwei statt drei Speicherstände je neuer normaler Datei.

Nicht im Umfang: Prüfer und Memo (`register.py`, Paket 1), C-Mehrmustersuche, fsync, Chunkgrößen, YouTube-Stückgröße,
Kodierdienst außer der Signatur von `before_replace` (§4), Umbenennen der Teildatei nach `data/` (eigene Volumes,
`EXDEV`), neue Logzeilen oder Logfelder.

**Harte Grenze (Auftrag des Root):** Kein Byte, das nicht unter dem beim Schreiben geltenden Register geprüft wurde,
erreicht `data/`, `state/` oder die Logs. Das gilt auch für temporäre Dateien (D55).

## 2. Befunde

Messungen des Drafters (2026-11-05, Dev-Container mit 16 Kernen, warmer Cache, synthetische Daten, 12 Secrets mit
71 Varianten aus `scripts/dev/time_secret_check.py`, Wegwerfskript außerhalb des Repos, `main` 2013a1c):

| Messung | Wert |
|---|---|
| Datei 256 MB: `write_part` | 40,3 MB/s |
| Datei 256 MB: `confirm` (Kopie nach `data/` mit zweiter Prüfung) | 37,7 MB/s |
| Datei 256 MB: zusammen | **19,5 MB/s, 51 CPU-s/GB** |
| Prüfer über die Dateibytes je neuer Datei | 2 (`write_part`, `write_stream` in `confirm`) |
| volle SHA-256-Lesedurchgänge über die Datei je neuer Datei (Ziel neu) | 3 (Teildatei, Temp, Ziel) |
| 20 neue Dateien zu 100 KB bei 1000 / 5000 Einträgen | **167 / 728 ms je Datei**, 3 Speicherstände je Datei |
| `reserve()` bei 1000 / 5000 belegten Pfaden | **7,4 / 35,3 ms je Link** |
| `time_secret_check.py --mb 64 --entries 1000` | Zufallsbytes 44,3 MB/s; dichter Text 7,6 MB/s; `state.save` 43–50 ms |

Code (`main` 2013a1c):

- **B1** `media/download.py` `confirm` Z. 560–573: `sha256(destination) != sha256(r.part)`, dann
  `write_stream(destination, read(r.part), before_replace=…check_entry…)`, danach `enter` und `remove`.
- **B2** `storage/storage.py` `write_stream` Z. 125–162: frischer `StreamChecker`, nur freigegebene Bytes in
  `.tmp-<8 hex>`, `fsync`, `before_replace(temp)`, `os.replace`, `fsync` des Ordners. `write_part` Z. 164–198:
  Prüfer, beim Anhängen erst die vorhandene Teildatei ohne Ausgabe durch den Prüfer; Rückgabe nur die Länge.
  `check_part` Z. 200–217: liest und prüft, Rückgabe nichts.
- **B3** SHA-256 nach dem Schreiben: `download.py` Z. 469 (`sha256(part)` nach `write_part`), Z. 538
  (`_prepare_reencoding`), Z. 568 (Vergleich in `confirm`), Z. 580 (`check_entry`: `sha256(temp)`), Z. 601 (`enter`:
  `sha256(destination)`), Z. 812 (YouTube-Spur); `encode-videos` `encoding_service.py` Z. 428 (`sha256(temp)` im
  `before_replace` der Übernahme, Z. 435 und 447).
- **B4** `register.py`: `remember` ersetzt `_variants` durch eine neue Menge (Z. 398–402), nie an Ort und Stelle;
  `StreamChecker.__init__` hält die Menge seiner Anlage (`self._variants`, Z. 266). Wächst das Register mitten im
  Strom, prüft der Prüfer ab dann voll; früher freigegebene Bytes sind nur unter der alten Menge geprüft.
- **B5** Start-Scan `media/sync.py` `_Run.__init__` Z. 27–29: `intact()` für jeden Eintrag in `state.files`, Ergebnis
  verworfen. `_index` Z. 33–54 wiederholt `_parts` für dieselben Einträge. `intact` (`download.py` Z. 279–281) hasht
  bei jedem Aufruf neu; Aufrufer: Start-Scan, `load` Z. 346 und 396, `load_youtube` Z. 707 und 738,
  `_check_vimp_inventory` Z. 522, `media/encoding.py` Z. 93 und 165. Herkunft und Zweck: D181.
- **B6** `media/folders.py` `_taken` Z. 58–64 läuft über das ganze `occupied`; `reserve` Z. 82–94 ruft es zweimal.
  `occupied` ändern: `reserve` (Z. 93), `_Run._index` (Neuaufbau je Batch), `_follow` (`media/sync.py` Z. 106–107).
- **B7** Speicherstände je neuer normaler Datei: `load` Z. 488 (`_save(part_key)`), `enter` Z. 607 (`_save(file)`),
  `remove` Z. 615 (`_save(part_key)`). Jeder `_save` lädt `state.json` neu, prüft und schreibt ihn ganz.

## 3. B: Übernahme ohne zweite Prüfung, nur mit Nachweis (D180)

### 3.1 Nachweis

- Neuer Typ in `storage/storage.py`, z. B. `PartProof` (`__slots__`): `storage` (die erzeugende `Storage`), `path`
  (Teildatei), `length`, `sha256` (hex, über alle freigegebenen Bytes), `blocks` (Tupel aus `(Länge, SHA-256-Digest)`),
  `checker` (der `StreamChecker`, der die Bytes freigegeben hat). `__repr__` fest: `PartProof(<length> bytes)`. Kein
  `__eq__` über Inhalte, kein `asdict`, nicht JSON-serialisierbar.
- Nur `Storage` erzeugt ihn (Architekturtest), in zwei Methoden:
  - `write_part(path, chunks, *, append=False) -> PartProof` (bisher `int`). Digest und Blöcke laufen über **jedes
    vom Prüfer freigegebene Byte**: beim Anhängen auch über die Bytes, die der Prüfer aus der vorhandenen Teildatei
    freigibt, dann über jede Freigabe aus dem Strom (das volle `free`, auch der Teil, der wegen `pending` nicht
    geschrieben wird) und über `finalize()`. Die Folge der Freigaben ist damit genau der Inhalt der Teildatei.
  - `check_part(path) -> PartProof` (bisher `None`), ebenso über die Freigaben beim Lesen.
- Blockgrenzen nur an Freigabegrenzen: Freigaben werden gesammelt, bis mindestens 1 MiB erreicht ist; dann endet ein
  Block. Der Rest bildet den letzten Block. Leere Freigaben ändern nichts.
- `StreamChecker` erhält `unchanged() -> bool`: `self._register._variants is self._variants` (das Register ist seit
  der Anlage nicht gewachsen), und den Kontextmanager `held()`: Er nimmt die Sperre des Registers (`_lock`, dieselbe,
  unter der `remember()` die Menge ersetzt) und liefert `unchanged()` unter dieser Sperre; beim Verlassen gibt er sie
  frei. Solange sie gehalten ist, kann kein neues Secret dazukommen; `remember()` wartet. Die Menge selbst verlässt
  `register.py` nicht.
- `Download` (`download.py`) erhält das Feld `checked: PartProof | None = field(default=None, repr=False)`. Es steht nie
  in `state.parts`, im Log oder in einer Ausnahme.

### 3.2 Übernahme

`Storage.copy_part(destination, proof, *, before_replace) -> str` (SHA-256 der geschriebenen Datei):

1. Prüfungen wie heute: `_parts(destination, (DATA,))`, `_parts(proof.path, (STATE,))` mit der Form von
   `state/parts/<16 hex>.part`, `_check_names` für Pfad und Temp-Namen.
2. Schnellweg nur, wenn `proof.storage is self` und `proof.checker.unchanged()`. Sonst Schritt 6.
3. Teildatei mit `O_RDONLY | O_NOFOLLOW | O_CLOEXEC` öffnen, `.tmp-<8 hex>` im Zielordner exklusiv anlegen. Für jeden
   Block: genau `Länge` Bytes in den Speicher lesen, SHA-256 bilden, mit dem Block vergleichen (ohne Sperre). Dann
   `with proof.checker.held() as unchanged:` und darin nur: bei `unchanged` falsch Abbruch (Schritt 6), sonst genau
   dieser eine Block per `os.write` (bis alle Bytes geschrieben sind). Nach dem letzten Block muss ein weiteres Lesen
   leer sein.
4. `fsync` (ohne Sperre), `before_replace(temp, proof.sha256)` (ohne Sperre; `check_entry` ruft `contains_structure`),
   dann `with proof.checker.held() as unchanged:` und darin nur: bei `unchanged` falsch Abbruch (Schritt 6), sonst
   `os.replace(temp, destination)`. Danach `fsync` des Ordners ohne Sperre.
5. Rückgabe `proof.sha256`.
6. **Rückfall:** Jede Abweichung in 2–4 (anderer Block, zu kurz, zu lang, `OSError` beim Öffnen oder Lesen der
   Teildatei, Register gewachsen) löscht die Temp-Datei und ruft `write_stream(destination, read(proof.path),
   before_replace=before_replace)` auf, also genau den heutigen Weg. Ausnahmen aus `before_replace`, `fsync` oder dem
   Schreiben nach `data/` werden nicht abgefangen, sondern wie heute weitergereicht (Temp-Datei gelöscht).

**Sperre (Codex-Review Runde 1, DP-R1):** Ohne Sperre könnte `remember()` zwischen `unchanged()` und dem Schreiben bzw.
`os.replace` laufen; dann würden Bytes unter einem Register dauerhaft, gegen das sie nicht geprüft sind (von Codex mit
dem echten `SecretRegister` und `StreamChecker` nachgestellt). Deshalb sind Prüfung und Schreiben eines Blocks und
Prüfung und Umbenennen je ein Abschnitt unter der Sperre des Registers. Gehalten wird sie nur für die Identitätsprüfung
plus genau einen `os.write` eines Blocks (etwa 1 MiB in den Seitencache) bzw. ein `os.replace`; nie über Lesen, Hashen,
`fsync`, `before_replace` oder Netz. Vertretbar, weil (a) der Sync keine eigenen Threads startet (Befund: im Sync-Code
erzeugt nur `register.py` eine Sperre, `remember()` läuft im Hauptthread), die Sperre also im Normalfall nie umkämpft
ist und nur gegen künftige oder fremde Threads schützt; (b) ein wartendes `remember()` höchstens einen Blockschreib-
oder Umbenennungsaufruf lang wartet; (c) `contains()` die Sperre nur nicht blockierend nimmt (Memo), also nie wartet
und nie blockiert. Im Abschnitt darf nichts `remember()` aufrufen (die Sperre ist nicht wiedereintrittsfähig); ein
Test hält fest, dass dort nur `os.write` bzw. `os.replace` laufen (DP6).

`Loader.confirm` (nicht kodiert): mit `r.checked` → `copy_part`, sonst wie heute `write_stream`. `load` setzt
`r.checked` aus `write_part`; der Cache-Weg über `_check_cache` setzt es aus `check_part`. Die Bedingung „gleiche Bytes
nicht neu schreiben“ vergleicht den Digest des Ziels (E-Merker, §5) mit `r.checked.sha256`.

### 3.3 Warum das die Zusage hält

- Jedes Byte, das der Schnellweg in die Temp-Datei schreibt, liegt in einem Block, dessen Länge und SHA-256 einem Block
  der Freigabefolge gleichen; die Blöcke werden in Reihenfolge ab Offset 0 geprüft. Der geschriebene Inhalt ist also
  ein Präfix der Freigabefolge, das an einer Freigabegrenze endet. Genau solche Präfixe schreibt `write_stream` heute in
  seine Temp-Datei.
- Der Prüfer hat diese Folge unter der Variantenmenge seiner Anlage freigegeben. Weil Identitätsprüfung und Schreiben
  jedes Blocks und Identitätsprüfung und Umbenennen je unter der Sperre des Registers laufen, ist diese Menge in dem
  Augenblick, in dem ein Byte geschrieben oder die Datei sichtbar wird, die aktuelle; `remember()` kann nicht
  dazwischen. Wächst das Register nach einem Block, scheitert die Prüfung beim nächsten Block oder beim Umbenennen, und
  die Temp-Datei wird gelöscht.
- Wächst das Register zwischen Download und Übernahme oder währenddessen, gilt der heutige Weg mit einem frischen
  Prüfer. Das ist strenger als heute, wo bei Wachstum während `write_stream` die schon geschriebenen Bytes bleiben.
- `state/` und Logs: Der Dateieintrag mit dem Digest läuft wie heute vor dem Umbenennen durch `contains_structure`
  (`check_entry`) und beim Speichern durch `write_json`. Der Nachweis wird nie geschrieben; neue Logzeilen gibt es
  nicht.
- Restannahmen: Kollisionsresistenz von SHA-256; ein Prozess ohne fremden Code, der den Nachweis fälscht (wie beim
  Register selbst).

## 4. F: SHA-256 beim Schreiben

- `write_stream(...) -> str`: SHA-256 der in die Temp-Datei geschriebenen Bytes; `before_replace(temp, sha256)`
  erhält ihn (Signatur mit zwei Argumenten).
- Aufrufer von `before_replace` (alle anpassen): `Loader.confirm` → `check_entry(r, destination, temp, sha256, …)`
  statt `sha256(temp)`; `media/sync.py` `_copy`; `encode-videos` `encoding_service.py` Übernahme und Kopien (heute
  Z. 428, 435, 447; nach user-decisions an neuer Stelle): Eintrag mit dem übergebenen Digest statt `sha256(temp)`.
- `enter(r, destination, *, sha256, encoded=False, tracks=None)`: der Digest kommt vom Schreiben (`copy_part`,
  `write_stream`) oder, wenn `confirm` gleiche Bytes nicht neu schreibt, vom Vergleich; kein `sha256(destination)` mehr.
- `load`, `_prepare_reencoding`, `load_youtube`: `state.parts[key]["sha256"] = proof.sha256` statt `sha256(part)`.
- Bleiben (sie prüfen eine vorhandene Datei, nicht eine gerade geschriebene): `job_match`, Cache-Prüfung in `load` und
  `load_youtube` (Z. 444, 792), `check_source_content` (Z. 512), `encoding.py` Z. 51, `encoding_service.py` Z. 314.

## 5. E: ein Integritäts-Hash je Datei und Lauf (D181)

- `Loader.file_sha256(path) -> str` mit Merker `self._digests: dict[Path, tuple[stat_key, str]]`;
  `stat_key = (st_dev, st_ino, st_size, st_mtime_ns, st_ctime_ns)` aus `os.lstat`.
- Treffer: `lstat` jetzt gleich dem gemerkten `stat_key` → gemerkter Digest.
- Sonst: `t0 = time.time_ns()`, `lstat` vorher, lesen und hashen, `lstat` nachher. Gemerkt wird nur, wenn vorher und
  nachher gleich sind und `st_ctime_ns <= t0 - 2_000_000_000`.
- `intact(destination, entry)` nutzt `file_sha256`; `_parts` und `is_file()` wie heute davor.
- Start-Scan in `_Run.__init__` bleibt unverändert (Abbruchverhalten D181 (c)); er füllt nun den Merker.
- Der Merker lebt im `Loader` des Laufs (`_Run` legt ihn einmal je Lauf an); nach dem Neuladen des State zwischen
  Batches bleibt er, weil er an `lstat` gebunden ist, nicht an den State.

## 6. D: Index für `reserve()`

- `media/folders.py`: Klasse `Occupied(collections.abc.MutableMapping[Path, str])` mit `_paths: dict[Path, str]` und
  `_folded: dict[tuple[Path, str], dict[Path, str]]` (Schlüssel `(p.parent, paths.fold(p.name))`). `__setitem__`,
  `__delitem__` pflegen beide; `pop`, `setdefault`, `update` laufen über `MutableMapping` und damit über diese beiden.
  `same_name(destination) -> Mapping[Path, str]`.
- `_taken(destination, source_path, occupied)`: erste Bedingung wie heute; die zweite nur über
  `occupied.same_name(destination)` statt über alle Einträge. Semantik von §5.3, D81, D90 unverändert.
- `_Run._index` baut `Occupied()`; `_follow` und `reserve` bleiben im Wortlaut (Mapping-Operationen). Tests, die heute
  ein `dict` übergeben, übergeben `Occupied()`.
- Der bisherige `_taken` bleibt als Orakel in den Tests (DP14).

## 7. G: zwei Speicherstände je neuer Datei (D182)

- `confirm` (nicht kodiert): nach `copy_part` bzw. `write_stream` oder dem Erkennen gleicher Bytes: Teildatei löschen
  (`delete_part`), `state.parts.pop(key)`, **ein** `_save(part_key=key, file=entry)`, danach `integrity_restored` wie
  heute. Den Eintrag baut eine neue reine Funktion `Loader._file_entry(r, destination, *, sha256, encoded=False,
  tracks=None) -> FileEntry` ohne Speichern.
- `enter` behält seine Wirkung samt `_save(file=…)` (Codex-Review Runde 1, DP-R2): `_copy` (`media/sync.py`, auch auf
  `feat/user-decisions`) speichert seinen Eintrag nur über `loader.enter(…)`. `enter` nutzt intern `_file_entry`.
  `remove` bleibt für `_check_vimp_inventory`. Kodierdienst unverändert.
- Absturzverhalten (D182), zwischen Löschen der Teildatei und Speicherstand (Codex-Review Runde 1, DP-R3):
  - **Erster Download** (kein alter Dateieintrag): Die neue Datei liegt in `data/`, der State hat keinen Dateieintrag,
    aber einen Teileintrag ohne Teildatei. Der nächste Lauf lädt den Body neu (der Cache-Weg scheitert an der fehlenden
    Teildatei), erkennt in `confirm` gleiche Bytes und schreibt nur den Eintrag; keine Meldung `integrity_deviation`,
    weil `load` sie nur bei einem alten Eintrag schreibt (`download.py` Z. 346–348).
  - **Ersetzen** (alter Eintrag mit anderem SHA-256): Die neue Datei liegt in `data/`, der State hat den alten Eintrag.
    Der nächste Lauf meldet `integrity_deviation`, lädt neu, erkennt gleiche Bytes, trägt ein und meldet
    `integrity_restored`.
  - Kill-Matrix DP8.
- G ist ein eigener, letzter Schritt und kann entfallen, ohne die anderen zu berühren.

## 8. Überschneidungen

| Paket | gemeinsame Stellen | Folge für dieses Paket |
|---|---|---|
| user-decisions (Branch `feat/user-decisions`, Plan §5.3, §6a, §6b) | `storage.py` (Dry-run, `submissions/`, `delete_file`, `remove_empty_folder`, `open_work_file`, Aufräumen von `.tmp-[0-9a-f]{8}`); `download.py` (Dry-run-Zweige in `load`, `_prepare_reencoding`, `confirm`, `load_youtube`; neuer Parameter `review=` in `load`); `media/sync.py` (Dry-run, `_follow`, `_copy`); `media/folders.py` (`_REVIEW` auch für Ordner `review-<k>`); `encoding_service.py` (Arbeitsdatei, Übernahme über `write_stream`) | Plan gilt ohne Dry-run-Zweige. `copy_part` nutzt denselben Temp-Namen `.tmp-<8 hex>`, den das Aufräumen am Laufanfang entfernt; Reste nach Kill sind damit abgedeckt (DP8). Die Signatur von `before_replace` ändert sich an der Übernahme des Kodierdiensts nach dessen neuem Stand. `_REVIEW` bleibt unberührt. Kill-Helfer `tests/helpers/kills.py` kommt von dort. |
| operator-config (Plan §5, §6) | `sources/panda/writing.py` (Nummerierung D174, Umbenennen über `state/placement.json`); `output/log.py` und Einstiege (D175, D176) | Umbenennungen zwischen Batches: `_index` baut `Occupied` neu; der E-Merker verfehlt umbenannte Dateien (neuer Pfad, neue `ctime`) und liest neu, OC10 („0 Downloads, SHA-256 gleich“) bleibt. Keine neuen Log-Felder oder Werte, also keine Änderung an Positivliste oder Konsolendatei. |
| secret-check-speed (auf `main`) | `register.py` | B stützt sich auf „Menge nie an Ort und Stelle ändern“; DP10 hält das als Test fest. Sonst keine Änderung an `register.py` außer `StreamChecker.unchanged()`. |

## 9. Tests (Test zuerst)

Alte Implementierungen bleiben als Orakel in den Tests (alte `sha256`-Aufrufe, alter `_taken`, `intact` ohne Merker).
Zufallstests mit festen Seeds, deterministisch, in der Suite.

| # | Gegenstand | Ort | Prüft |
|---|---|---|---|
| DP1 | F: Digest gleich Dateiinhalt | `packages/core/tests/storage/test_storage.py` | `write_part`: `proof.sha256 == sha256(Datei)` und Summe der Blocklängen = Dateigröße bei neu, Anhängen (vorhandene Teildatei endet auf `%2`, `&am`, `\u00`, damit der Prüfer beim Neuaufbau zurückhält), leerem Strom, Freigabe erst in `finalize`; Zufallsteilungen (Chunk 1 B bis 64 KiB). `write_stream`: Rückgabe = Digest an `before_replace` = `sha256(Ziel)`. Abbruch mitten im Strom → kein Nachweis. |
| DP2 | F: differenziell | `packages/core/tests/media/test_download.py` | Für alle bestehenden Download-Szenarien: `state.parts[*].sha256`, `FileEntry.sha256` und `source_content_sha256` gleich den mit `sha256(Pfad)` nachgerechneten Werten. |
| DP3 | B: ein Prüfer über die Dateibytes | `test_download.py` | Spion auf `SecretRegister.stream_checker`: neue normale Datei → genau ein Prüfer, der Dateibytes sieht (Speicherstände gesondert gezählt); Bytes in `data/` gleich Quelle. Rot vor B (2). |
| DP4 | B: Register wächst vor `confirm`, Secret in der Datei | `test_download.py` | `remember(secret)` zwischen `load` und `confirm` → `secret_in_output` wie heute, keine Datei und keine Temp-Datei in `data/`; Verhalten gleich dem heutigen (Vergleich mit erzwungenem alten Weg). |
| DP5 | B: Register wächst, Secret nicht in der Datei | `test_download.py` | voller Weg (Spion: zweiter Prüfer), Ergebnis bytegleich, Eintrag gleich. |
| DP6 | B: Register wächst während der Kopie | `packages/core/tests/storage/test_copy_part.py` | (a) Hook nach Block k ruft `remember`: Schnellweg bricht beim nächsten Block ab, Temp-Datei weg, voller Weg; mit Secret in Block > k → `secret_in_output`, `data/` ohne neue Datei. (b) Wettlauf nach erfolgreichem Blockvergleich, vor dem Schreiben (Codex-Review Runde 1, DP-R1): ein zweiter Thread ruft `remember` (Secret in einem späteren Block bzw. nicht in der Datei), gesteuert über Events in beiden Reihenfolgen. Erwartet: Kommt `remember` vor dem Abschnitt unter der Sperre, sieht der Abschnitt `unchanged` falsch → kein Schreiben, voller Rückfall; kommt der Abschnitt zuerst, wartet `remember` (Thread nachweislich blockiert, bis `os.write` zurück ist) und der nächste Abschnitt fällt zurück. (c) Dasselbe vor `os.replace`: entweder voller Rückfall (Secret → `secret_in_output`, nichts sichtbar) oder Umbenennen vor `remember` und Ergebnis bytegleich mit dem alten Weg. (d) Je Fall mit Kill (`tests/helpers/kills.py`) vor und nach dem `os.write` bzw. `os.replace`, wie DP8: danach in `data/` die alte (bzw. keine) Datei, höchstens mit einem geprüften Präfix in `.tmp-<8 hex>`, oder nach erfolgreichem `os.replace` die neue vollständige Datei ohne Temp-Datei (Codex-Review Runde 2, DP-R4). Schreibspion auf Dateien unter `data/`: jedes Schreiben ist ein Präfix der Freigabefolge an einer Freigabegrenze, und beim Schreiben war die Menge des Prüfers die aktuelle. Spion im Abschnitt unter der Sperre: nur `os.write` bzw. `os.replace`, kein `remember`, `contains`, `fsync` oder Lesen. |
| DP7 | B: Fehlerinjektion an der Teildatei | `test_copy_part.py` | Zwischen `write_part` und `copy_part`: Byte in Block 0, mittlerem und letztem Block kippen; anhängen; kürzen; durch eine Datei mit Register-Secret ersetzen (neue Inode); durch Symlink ersetzen. Je Fall: Schreibspion zeigt, dass kein Byte des geänderten Bereichs über den Schnellweg in `data/` geschrieben wurde; Rückfall voll geprüft; Secret → `secret_in_output`, nichts in `data/`; ohne Secret → Ergebnis wie heute. |
| DP8 | B, G: Kill-Matrix | `test_copy_part.py`, `test_download.py` | `tests/helpers/kills.py` über jeden schreibenden Schritt von `confirm` (Schnellweg und Rückfall, mit G), getrennt für **ersten Download** und **Ersetzen** einer vorhandenen Fassung: nach jedem Kill liegt in `data/` die alte (bzw. keine) oder die neue vollständige Datei und höchstens eine `.tmp-<8 hex>`, deren Inhalt ein Präfix der Freigabefolge ist; `state.json` alt oder neu. Danach ein Lauf (mit Aufräumen aus user-decisions): richtige Datei, kein `.tmp-*`, keine Teildatei ohne Eintrag, Dateieintrag mit richtigem SHA-256. Kill zwischen Löschen der Teildatei und Speicherstand (G, Codex-Review Runde 1, DP-R3): erster Download → nächster Lauf lädt den Body neu, schreibt die Datei nicht neu, trägt ein, **keine** Meldung `integrity_deviation`; Ersetzen → nächster Lauf meldet `integrity_deviation` und `integrity_restored`. `error=ENOSPC` und `EIO` an jedem Punkt: Fehler wie heute, nichts Ungeprüftes in `data/`. |
| DP9 | B: Wiederverwendung | `test_download.py` | Vollständige Teildatei aus einem früheren Lauf: `check_part` prüft einmal, `confirm` prüft nicht erneut (Spion); mit Register-Secret in der Teildatei wie heute gelöscht und `secret_in_output`. |
| DP10 | B: Nachweis bleibt intern | `test_copy_part.py`, Architekturtest | `repr(proof)` und `repr(Download)` ohne Inhalt und ohne Variante; `json.dumps(proof)` → `TypeError`; `state.save` mit Nachweis in `parts` scheitert an der Allowlist; Nachweis einer anderen `Storage` → voller Weg; nur `storage.py` konstruiert `PartProof` (AST); `remember` ersetzt `_variants`, statt sie zu ändern (Identität vor und nach). |
| DP11 | E: ein Hash je Datei | `services/sync/tests/media/test_sync.py` (oder neu `test_integrity_cache.py`) | Spion auf den Hash: Lauf mit N unveränderten Dateien, `ctime` älter als 2 s (Uhr im Test um 3 s vorgestellt) → je Datei genau ein Lesedurchgang über Start-Scan, `load`, `load_youtube` und `encoding.py`. Rot vor E (2 Durchgänge). |
| DP12 | E: differenziell | wie DP11 | Zufallsfolgen zwischen Scan und Abgleich: Inhalt gleicher Größe ändern und `mtime` per `os.utime` zurücksetzen, ersetzen (neue Inode), umbenennen, kürzen, `chmod`, nichts tun → `intact` mit Merker = `intact` ohne Merker bei jedem Aufruf. „racy“: `ctime` jünger als 2 s → kein Merker, zweiter Aufruf liest neu. `lstat` vor und nach dem Lesen verschieden (Datei während des Lesens geändert) → kein Merker. |
| DP13 | E: Start-Scan unverändert | `test_sync.py` | `PathInvalid` (Symlink im Pfad) und `OSError` (`EACCES`, injiziertes `EIO`) bei einer Datei eines anderen Kurses brechen wie heute vor dem ersten Request ab (Request-Zähler 0). |
| DP14 | D: differenziell | `services/sync/tests/media/test_folders.py` | Zufallsfolgen aus `reserve` (Namen mit Groß-/Kleinschreibung, NFC/NFD, reservierten Namen, `review-<n>`, `online-text.md` in `my-submission`, überlangen Namen), `_follow`-Umzügen (`pop` + Setzen), `setdefault` und Neuaufbau über mehrere Ordner: gleiche Ergebnisse und gleiche `PathInvalid` wie altes `dict` mit altem `_taken`; Inhalt von `Occupied` gleich dem `dict`. Bestehende Tests grün. |
| DP15 | D: keine Vollsuche | `test_folders.py` | `_taken` ruft `items()` des ganzen `Occupied` nicht auf (Spion). |
| DP16 | G: Speicherstände | `test_download.py` | Spion auf `Loader._save`: neue normale Datei → 2 (bisher 3); `state.json` nach `confirm` gleich dem alten Weg (Dateieintrag gleich, Teileintrag weg, Teildatei weg). |
| DP18 | G: `_copy` speichert weiter (Codex-Review Runde 1, DP-R2) | `services/sync/tests/media/test_sync.py` | Zweiter Link auf dasselbe YouTube-Video in einem anderen Ordner (`_copy`): nach dem Aufruf `state.json` neu laden → Eintrag für das Kopieziel mit `encoded`, `tracks`, `source_identity` und SHA-256 der Kopie vorhanden; ebenso nach einem Neustart des Loaders. Rot, wenn `enter` nicht mehr speichert. |
| DP17 | Zusammen, Ende zu Ende | `packages/core/tests/media/test_download.py` mit `tests/helpers/testserver.py` | Neue normale P7-Datei: 1 Prüfer über die Dateibytes, 0 volle Lesedurchgänge zum Hashen außer der Kopie selbst, 2 Speicherstände; HTML aus P7 wie heute (`moodle_page` liest einmal). |

## 10. Messskript und Abnahmezahlen

Neues Skript `scripts/dev/time_download_passes.py` (Aufbau wie `time_secret_check.py`: synthetisch, feste Seeds,
kein Netz, Register aus `synthetic_register`; Aufruf `uv run --offline --no-sync --no-env-file python -B
scripts/dev/time_download_passes.py`). Es misst über die öffentlichen Wege `Storage` und `Loader` (ohne Netz:
`write_part` mit einem Byte-Iterator, dann `confirm`):

1. Datei 256 MB Zufallsbytes: MB/s und CPU-s/GB für `write_part`, `confirm` und zusammen; Zahl der Prüfer über
   Dateibytes und der vollen SHA-256-Lesedurchgänge (Zähler).
2. 20 neue Dateien zu 100 KB bei 1000 und 5000 Einträgen: ms je Datei, Speicherstände je Datei.
3. Start-Scan plus Abgleich über 8 Dateien zu 32 MB: gehashte Bytes je Byte der Ablage.
4. `reserve()` bei 1000 und 5000 belegten Pfaden in 40 Ordnern: ms je Link.

Vorher (Basis nach den beiden Merges, im selben Container gemessen) und nachher in den Abschluss. Abnahme:

| Messung | Basis 2013a1c (Drafter) | Ziel |
|---|---|---|
| Datei 256 MB zusammen | 19,5 MB/s, 51 CPU-s/GB | ≥ 30 MB/s und ≥ 1,5 × Basis; ≤ 32 CPU-s/GB |
| Prüfer über Dateibytes je neuer Datei | 2 | 1 (exakt, auch als Test DP3) |
| volle SHA-256-Lesedurchgänge je neuer Datei | 3 | 0 (exakt, DP17) |
| 20 kleine Dateien, 1000 / 5000 Einträge | 167 / 728 ms | ≤ 0,75 × Basis (mit G); 2 Speicherstände (exakt, DP16) |
| gehashte Bytes je Byte der Ablage und Lauf | 2,0 | 1,0 (exakt, DP11) |
| `reserve()` bei 5000 | 35,3 ms | ≤ 0,1 ms je Link |
| `time_secret_check.py` | siehe §2 | unverändert (± 10 %), Kontrolle, dass der Prüfer nicht berührt ist |

## 11. Schritte (Test zuerst; je Schritt ein Conventional Commit)

| # | Commit | Prüfung |
|---|---|---|
| 0 | `docs(download-passes): …` Plan-Commit | — |
| 1 | `test(download-passes): …` Messskript und Basiswerte | Skript läuft; Basiswerte im Abschluss |
| 2 | `test(storage): …` DP1, DP2, DP3, DP10 (rot: Rückgabetypen, ein Prüfer) | `pytest` zeigt die erwarteten Fehlschläge, sonst grün |
| 3 | `perf(storage): hash while writing` (F, §4) inkl. Kodierdienst-Signatur | DP1, DP2 grün; Suite grün |
| 4 | `test(storage): …` DP4–DP9 | rot, wo der Schnellweg fehlt |
| 5 | `perf(storage)!: skip the second check of a proven part` (B, §3) | DP3–DP10 grün; Suite grün |
| 6 | `test(media): …` DP11–DP13 | DP11 rot |
| 7 | `perf(media): hash each file once per run` (E, §5) | DP11–DP13 grün |
| 8 | `test(media): …` DP14, DP15 | DP15 rot |
| 9 | `perf(media): index occupied paths` (D, §6) | DP14, DP15 grün |
| 10 | `test(media): …` DP16, DP18, DP8 mit G | DP16 rot; DP18 als Wächter grün |
| 11 | `perf(media): one state save for entry and part removal` (G, §7) | DP8, DP16, DP17, DP18 grün |
| 12 | `docs: …` Docstring `storage.py` (Schreibweg-Vertrag nach D180), README falls nötig, Abschluss | `check`, `check-contracts` 0 Befunde |

Nach jedem Schritt: Suite `PYTHONDONTWRITEBYTECODE=1 uv run --offline --no-sync --no-env-file pytest -q -p
no:cacheprovider`; `.venv/bin/python -B scripts/dev/rename_to_english.py check` (neue Wörter wie `proof`, `racy` ins
Glossar `scripts/dev/english_words.toml`, falls verlangt) und `check-contracts`; `uv lock --offline --check`.

## 12. Risiken

| # | Risiko | Gegenmaßnahme |
|---|---|---|
| R1 | Schnellweg schreibt ungeprüfte Bytes nach `data/` | Blockprüfung vor jedem Schreiben; Identitätsprüfung und Schreiben bzw. Umbenennen je unter der Sperre des Registers (§3.2, DP-R1); DP6–DP8 mit Schreibspion und Wettlauf |
| R2 | Digest über Freigaben weicht beim Anhängen vom Dateiinhalt ab | DP1 mit zurückgehaltenen Kodierungen am Dateiende; DP2 differenziell |
| R3 | Merker übersieht eine Änderung im selben Lauf | „racy“-Regel, `lstat` vor und nach dem Lesen; Restgrenze in D181 benannt; DP12 |
| R4 | `Occupied` und Index laufen auseinander | alle Änderungen über `__setitem__`/`__delitem__`; DP14 mit Umzügen und Neuaufbau |
| R5 | G: Absturzfenster lädt einmal neu; G entzieht `_copy` den Speicherstand | D182, §7 (`enter` speichert weiter, eigene reine Funktion für G); DP8, DP18 |
| R6 | Konflikte mit user-decisions und operator-config | Start erst nach beiden Merges (§8), Zeilen neu suchen |
| R7 | Nachweis gelangt in State oder Log | feste `repr`, nicht serialisierbar, Architekturtest (DP10) |
| R8 | `remember()` wartet auf die Sperre | Abschnitt nur `os.write` eines Blocks bzw. `os.replace`; ohne eigene Threads im Sync nie umkämpft (§3.2); DP6 |

## 13. Definition of Done

- DP1–DP18 grün, Suite grün, `check` und `check-contracts` 0 Befunde, `uv lock --offline --check` ok.
- Abnahmezahlen aus §10 erreicht und mit Basis im Abschluss belegt.
- Docstring von `storage.py` beschreibt den Schreibweg nach D180; spec §5.2 und §7.1 (Nachträge D180, D181) passen zum
  Code.
- Keine neue Logzeile, kein neues Log- oder State-Feld.
- Docker-Abnahme durch einen Subagenten: Build, `docker compose run --rm sync --help`, ein Lauf gegen die
  Test-Fixtures, falls das Compose-Setup der beiden Vorpakete das ohne echte Zugangsdaten erlaubt; sonst begründet
  entfallen (nur Bibliothekscode geändert).

## 14. Root-Annahmen und offene Fragen

| Frage | Annahme (provisorisch) | Alternative | Grund |
|---|---|---|---|
| D180 zweite Prüfung | A: nur mit blockweisem Nachweis und unverändertem Register | B: zweimal prüfen | halbe Prüfzeit für normale Dateien bei gleicher Zusage |
| D181 Start-Scan | A: bleibt, Ergebnis gemerkt | B: ohne Hash | A behält das heutige Abbruchverhalten |
| D182 Speicherstände | A: zwei je neuer Datei | B: später | ein Drittel der Speicherkosten, Absturz nur mit einem Neudownload |
| Blockgröße | mindestens 1 MiB an Freigabegrenzen | feste Blöcke | Präfix endet nur an Freigabegrenzen (§3.3); 1 GB ≈ 1000 Digests |
| Abstand der „racy“-Regel | 2 s | 1 s | deckt grobe Zeitstempel (z. B. FAT, SMB) ab |

## Abschluss

**Auftrag:** Root an den Umsetzungs-Subagenten (2026-11-07): Paket `download-passes` test-first nach §11 umsetzen;
Plan, D180–D182 (vom Nutzer bestätigt: „I approve your suggestions.“) und Recherche
`.local/agents/research/download-performance.md` sind führend; §8 gegen `main` 470f097 abgleichen (inzwischen gemergt:
user-decisions, operator-config, known-bugs, scheduler). Priorität des Nutzers (2026-11-07): „andere prios bitte. Buf
packet, AP G, Dauerdienst, eownload passes, dann moodle Abdeckung“ (Rang 4). Abnahmekriterien §10 und §13.

**Basis:** `main` 470f097 (Tag `pkg/download-passes/start`), Branch `perf/download-passes`, Worktree
`.local/agents/worktrees/download-passes`.

### Schritte, rot/grün

| # | Commit | rot vor dem Schritt | grün nach dem Schritt |
|---|---|---|---|
| 1 | e56efae Messskript | — | Skript läuft, Basiswerte unten |
| 2 | a4fab5c DP1, DP2, DP3, DP10 | 19 failed, 164 passed (DP1: `int` statt Nachweis; DP10: `repr`, `copy_part` fehlt; DP3: 2 Prüfer); DP2-Orakel grün auf der Basis | — |
| 3 | eff1e9c F | — | DP1, DP2 grün; Speicher-/Medien-Tests 4 failed (nur DP3 und die drei `copy_part`-Fälle von DP10), 1180 passed |
| 4 | de7d8c9 DP4–DP9 | 25 failed (DP6–DP8, DP9 Wiederverwendung), 3 passed (DP4, DP5, DP9 mit Secret: Wächter) | — |
| 5 | 877bcd4 B | — | DP3–DP10 grün; volle Suite 4474 passed (793 s) |
| 6 | 6aeccf8 DP11–DP13 | DP11: 2 Durchgänge je Datei (P7), 3 (YouTube über `load_youtube` und `confirm_byte_identical`); DP12, DP13 grün | — |
| 7 | ff010d1 E | — | DP11–DP13 grün; Speicher-/Medien-Tests 3333 passed |
| 8 | 9b12df9 DP14, DP15 | DP15: `Occupied` fehlt; DP14 grün (beide Seiten noch `dict`) | — |
| 9 | 26f26ff D | — | DP14, DP15 grün; Ordner-, Medien- und Quellen-Tests 860 passed |
| 10 | fb20726 DP16, DP8 mit G, DP17, DP18 | DP16: 3 Speicherstände; DP8: Fenster zwischen Löschen der Teildatei und Speicherstand nie getroffen (sonst grün); DP17: 3 Speicherstände; DP18 grün (Wächter) | — |
| 11 | 0e515c5 G | — | DP8, DP16, DP17, DP18 grün; Speicher-/Medien-Tests 3382 passed |
| 12 | 8e55bda Docstring `storage.py`; dieser Abschluss | — | `check`, `check-contracts` 0 Befunde |

### Messungen (`scripts/dev/time_download_passes.py`, gleicher Dev-Container, 16 Kerne, warmer Cache, 12 Secrets mit 71 Varianten)

Basis: Code von 470f097 als `git archive` mit dem Skript aus e56efae; nachher: 0e515c5. Rohausgaben unter
`.local/agents/scratch/download-passes/`.

| Messung | Basis 470f097 | nachher | Ziel §10 | erfüllt |
|---|---|---|---|---|
| Datei 256 MB `load` (mit `write_part`) | 39,7 MB/s, 24,5 CPU-s/GB | 40,1 MB/s, 24,8 CPU-s/GB | — | — |
| Datei 256 MB `confirm` | 37,6 MB/s, 25,7 CPU-s/GB | 422,7 MB/s, 2,1 CPU-s/GB | — | — |
| Datei 256 MB zusammen | 19,3 MB/s, 50,2 CPU-s/GB | 36,6 MB/s (1,90 ×), 26,9 CPU-s/GB | ≥ 30 MB/s und ≥ 1,5 ×; ≤ 32 CPU-s/GB | ja |
| Prüfer über die Dateibytes je neuer Datei | 2 | 1 | 1 | ja |
| volle SHA-256-Lesedurchgänge je neuer Datei | 3 | 0 | 0 | ja |
| 20 Dateien zu 100 KB bei 1000 Einträgen | 162 ms, 3 Speicherstände | 110 ms (0,68 ×), 2 | ≤ 0,75 ×; 2 | ja |
| 20 Dateien zu 100 KB bei 5000 Einträgen | 725 ms, 3 Speicherstände | 468 ms (0,65 ×), 2 | ≤ 0,75 ×; 2 | ja |
| Start-Scan und Abgleich, 8 × 32 MB: gehashte Bytes je Byte | 2,00 | 1,00 | 1,0 | ja |
| `reserve()` bei 1000 / 5000 belegten Pfaden | 7,15 / 32,99 ms je Link | 0,058 / 0,058 ms | ≤ 0,1 ms bei 5000 | ja |
| `time_secret_check.py --mb 64 --entries 1000` (Kontrolle) | 43,1 MB/s; dichter Text 7,7 MB/s; `state.save` 42–43 ms | 43,8 MB/s; 7,7 MB/s; 41–43 ms | ± 10 % | ja |

Das Skript misst ohne Netz über `Loader.load` und `Loader.confirm` mit einem prozessinternen Ersatz für den Client
(200, Kopf, Body in 64-KiB-Stücken); `load` enthält `write_part`, den Teileintrag und dessen Speicherstand. `reserve()`
läuft über `_reserve` des Medienlaufs, also samt `_view`.

### Abgleich von §8 mit `main` 470f097

| Annahme des Plans | Stand auf `main` | gewählte Variante |
|---|---|---|
| user-decisions räumt `.tmp-<8 hex>` unter `data/` am Laufanfang auf | Aufräumen nur über das Journal `state/temp-journal/` (Codex-Review UD-R1, D159 (7)): nur journalisierte Pfade werden gelöscht | `copy_part` journalisiert seine Temp-Datei wie `write_stream` vor dem Anlegen und entfernt den Eintrag nach dem Umbenennen bzw. beim Rückfall; DP8 prüft die Reste nach Kill über `remove_temp_leftovers` |
| Kill-Helfer `tests/helpers/kills.py` | vorhanden; `os.write`, `os.open`, `os.replace`, `Path.unlink` sind Punkte | DP8 nutzt ihn für `copy_part` und `confirm`, Schnellweg und Rückfall |
| Kodierdienst übernimmt über `write_stream` | `_takeover` in `encoding_service.py`, `before_replace=entry(path)` | `build(temp, written)` nimmt den Digest; sonst unverändert |
| operator-config: Umbenennen zwischen Batches, `_index` baut neu | zusätzlich `held` (Manifestpfade) und `_view`, das je Link `dict(run.occupied)` kopiert und `held` darüberlegt (Codex-Review OCR-R6): ebenfalls O(N) je Link | `held` ist auch ein `Occupied`; `_view` liefert eine Überlagerung `_View` ohne Kopie (`get`, `same_name`, Setzen geht nach `occupied`). Semantik wie vorher, DP14 vergleicht mit dem alten `_view` als Orakel |
| known-bugs | `remove_part_leftovers` am Syncanfang löscht Teildateien ohne Eintrag | passt zu G: vor dem Löschen der Teildatei bleibt Teildatei mit Eintrag (nächster Lauf übernimmt aus dem Cache), danach Eintrag ohne Teildatei (nächster Lauf lädt neu); DP8 läuft mit diesem Aufräumen |
| scheduler | keine gemeinsamen Stellen | — |
| deletion (AP G, in Review auf `feat/deletion`) | nicht auf `main` | nicht berührt; mögliche Konflikte beim Integrieren in `storage.py`, `download.py` (`confirm`, `enter`) und `media/sync.py` |

### Abweichungen vom Planwortlaut (keine Vertragsänderung, daher keine neue D-Nummer)

1. **Pfadprüfung der Teildatei in `copy_part`:** §3.2 Schritt 1 nennt `_parts(proof.path, (STATE,))`; das würde eine
   durch einen Symlink ersetzte Teildatei mit `PathInvalid` abweisen, DP7 verlangt dort den vollen Rückfall mit dem
   Ergebnis von heute. Umgesetzt: `_parts` für den Ordner `state/parts`, Name `<16 hex>.part`; die Datei selbst wird mit
   `O_NOFOLLOW` geöffnet, ein Symlink ist eine Abweichung und nimmt `write_stream` (liest wie bisher `read(r.part)`).
2. **`check_entry(r, destination, sha256, …)`** ohne `temp` (§4 nannte `temp, sha256`); `temp` wurde nur für
   `sha256(temp)` gebraucht.
3. **`confirm(…, encoded=True)`** behält `enter` und `remove` (drei Speicherstände); es gibt keinen Aufrufer, G gilt nach
   §7 nur für nicht kodierte Dateien.
4. **`load_youtube`:** nur `sha256` aus dem Nachweis, `length` weiter aus `stat` (wie bisher).
5. **Testorte:** DP11–DP13 in `tests/media/test_integrity_cache.py` (`test_sync.py` liegt unter `tests/media/`), DP18 in
   `tests/media/test_sync.py`, das AST-Kriterium von DP10 in `test_copy_part.py`. DP2 ist ein Orakel auf
   `Loader._save` (`tests/helpers/hash_oracle.py`), eingehängt in alle Download-Testmodule: Jeder gespeicherte Teil- und
   Dateieintrag trägt den SHA-256 eines frischen Lesens. DP6 (d) (Kill vor und nach `os.write`/`os.replace`) deckt die
   Kill-Matrix DP8 über jeden Punkt von `copy_part` ab.
6. **DP12:** Die Uhr des Merkers läuft im Test 3 s vor; vor jeder Änderung wartet der Test 20 ms, damit die grobe
   `ctime` des Dateisystems weiterläuft. Ohne diese Pause erzeugt der Test Änderungen, die im echten Lauf die
   „racy“-Regel ausschließt (Änderung im selben Zeitstempel-Takt wie ein schon gemerkter Stand).
7. **Messskript:** misst `load` statt `write_part` allein (Begründung oben); Abschnitt 1 wie verlangt.

### Annahmen

- Der Sync startet keine eigenen Threads (§3.2); die Sperre ist im Normalfall nie umkämpft. DP6 prüft mit einem zweiten
  Thread, dass `remember()` während des Abschnitts wartet und danach der nächste Abschnitt zurückfällt.
- D180–D182 gelten wie vom Nutzer bestätigt; keine neue Grundsatzfrage, keine neue D-Nummer.

### Abnahme

- **Suite:** `PYTHONDONTWRITEBYTECODE=1 uv run --offline --no-sync --no-env-file pytest -q -p no:cacheprovider` mit
  `.venv/bin` des Worktrees auf `PATH` (`uv sync --offline --frozen` im Worktree): auf 8e55bda **4538 passed** in
  807 s. Basis 470f097: 4424 passed in 780 s; nach Schritt 5: 4474 passed. Zwischen den Schritten liefen die
  betroffenen Teilsuiten (Tabelle oben).
- **Prüfungen:** `rename_to_english.py check` 0 Befunde, `check-contracts` 0 Befunde, `generate_locations.py --check`
  ok, `uv lock --offline --check` ok; Doku-Tests (`tests/test_contract_docs.py`, `tests/test_english_contracts.py`) in
  der Suite.
- **Docker:** Wegwerf-Abnahme auf 8e55bda (Code-Stand gleich der Spitze) mit
  `.local/agents/scratch/download-passes/docker_acceptance.py`: frischer Klon in `/tmp`, Projekt `upbdpaccept<hex>`,
  Wegwerf-Tags für jedes gebaute Image, nur eigene Volumes, kein Bind-Mount, `sync` mit `network_mode: none`, synthetische
  `.env` aus `template.env`. 7 passed, 0 failed: Build aller Images; `docker compose run --rm sync --help` Exit 0;
  `initialize-storage` Exit 0; im `sync`-Image (Netz aus, Projekt-Volumes) synthetische Übernahme: Nachweis gleich den
  Bytes (4 Blöcke), Schnellweg ohne zweiten Prüfer, nach Registerwachstum voller Rückfall, gelerntes Secret →
  `secret_in_output` ohne sichtbare Datei, `Loader` mit 2 Speicherständen und ohne Teildatei; Kodierdienst importiert
  in seinem Image; danach keine Projekt-Volumes oder -Images. Ein Lauf gegen die Test-Fixtures entfällt: ohne Netz und
  echte Zugangsdaten scheitert der Login; die geänderten Wege sind Bibliothekscode und laufen in der synthetischen
  Übernahme im Image. Erster Lauf des Skripts: 6 passed, 1 failed, ein Fehler der Prüfung selbst (sie zählte die
  Teildatei des eigenen vorigen Schritts mit); korrigiert und wiederholt.
- Keine neue Logzeile, kein neues Log- oder State-Feld; spec §5.2 und §7.1 (Nachträge D180, D181) passen zum Code.

### Review-Runden

ausstehend.
