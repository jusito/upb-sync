# Paket field-fixes-6: `&amp;` in Terminen, `COMPOSE_FILE` in der Vorlage

## Auftrag

- Nutzer (Chat, 2026-11-23): „Also es gibt Termine mit `&amp;` , schau dir das mal bitte an.“
- Nutzer (Chat, 2026-11-23): „COMPOSE_FILE= sollte auskommentiert + hinweis auf die examples in die template.env.“
- Nutzer (Chat, 2026-11-23), Arbeitsweise: „Bitte arbeite dann autonom, Bei Entscheidungen versucht du erst meinen
  intent zu erraten, dann setzt du es um und gibst mir am Ende einen Fragenkatalog damit wir sehen können ob du korrekt
  geraten hast.“
- Root (Auftrag an den Subagenten, 2026-11-23, mit Diagnosen aus Quellen- und Ausgabensicht):
  1. Kein Termintext (Titel, Ort, Beschreibung, Kurs/Kategorie) zeigt in einer Ausgabe HTML-Zeichenreferenzen, wo der
     Leser Klartext erwartet; Ursache an der richtigen Grenze beheben, eine gemeinsame Hilfsfunktion; mehrfach nur bei
     Beleg; formatbedingte Maskierung bleibt; der nächste Lauf korrigiert gespeicherte Termine und Kalendereinträge
     ohne Dubletten.
  2. `template.env`: eigener Abschnitt mit genau einem `# COMPOSE_FILE=` und knappen Hinweisen auf `docs/examples/`
     (Annahme des Root, provisorisch); `docs/examples/compose*.yaml` unverändert; nichts über das Anlegen der
     Hostordner.
  - Root-Entscheidungen zum Handoff-Check: Bestand über die Versionsnummer der Terminablage statt eines Markers (E4),
    Zurücksetzen eines Häkchens in Kauf genommen (E5), Forum-Betreff mitnehmen (E6), `<` in Markdown-Zellen und
    -Überschriften per Backslash (E7), Linktext und `clean_description` testen und dokumentieren; PAUL, Uni-Web und
    Regeln unverändert; freigegeben `docker compose --env-file <synthetisch> config --quiet`.
- Abnahmekriterien: Test zuerst (rot, dann grün) je Fix; Entscheidungen provisorisch (Root-Annahme); Spec-Nachtrag nur
  bei Vertragsänderung; volle Suite (aufgeteilt, Vordergrund), `check-contracts`, `rename_to_english.py check`,
  `generate_locations.py --check`, `git diff --check main...HEAD`.
- Keine Requests an PANDA, PAUL oder Uni-Webseiten. Moodle 4.5 nur lesend (`origin/MOODLE_405_STABLE`); Belege aus
  geschwärzten Proben stammen aus den Diagnosen des Root.

Basis: `main` 0e5d0c8 (Tag `pkg/field-fixes-6/start`), Branch `fix/field-fixes-6`.

## §1 Namen aus PANDA als Klartext (D572)

### Befund

- [B] Moodle gibt Namen über `format_string()` aus: `&` wird `&amp;`, außer vor einer Referenz
  (`replace_ampersands_not_followed_by_entity`), mit `formatstringstriptags=1` (Standard) `<`/`>` als `&lt;`/`&gt;`;
  genau eine Ebene. Wege: ICS-Export `SUMMARY` und `CATEGORIES` (`calendar/export_execute.php:240`, `:272`; bennu
  maskiert danach nur `\`, `,`, `;`), Monatsansicht `name`, `get_state` (cm `name`, Abschnittstitel), Kursliste
  (`shortname`, `fullname`), Forum `subject` (Exporter, `PARAM_TEXT`).
- [B] Geschwärzte Proben: `SUMMARY:Research &amp\; Writing Skills beginnt` (4 von 22 VEVENTs eines ICS-Exports),
  `get_state` mit `Q&amp;A Forum` und Abschnitt `00 Intro &amp; Intro Crypto`. Im Termin- und Namensweg nie mehr als
  eine Ebene; `&amp;amp;` nur in HTML-Attributen, die der Sync nicht liest.
- Ursache: kein PANDA-Leser dekodierte (`ics.Property.text` hebt nur RFC 5545 auf). Der Name ging so in
  `events.json`, Manifest, `events.md`, `instructions.md` und Kalender (VEVENT `SUMMARY:<Kurs>: Research &amp\; …`,
  VTODO mit dem Manifestnamen). Kein Ausgabeschritt maskiert selbst. Ordnernamen waren richtig, weil
  `paths.safe_name` selbst dekodiert.
- [B] PAUL, Uni-Web und Regeln: BeautifulSoup dekodiert die HTML-Wege, Regeln kommen aus YAML; keine Referenz in den
  Proben. [V] Ob der PAUL-ICS-Export maskiert, ist offen (keine Probe mit `&`); Sitzungs-IDs hängen am Titel (D560).
  Unverändert.
- [B] `build_ics` und `build_month` lesen weder Ort noch Beschreibung (ICS `LOCATION` wäre roh, nicht dekodieren);
  die VEVENT-Beschreibung besteht aus festen Labels, dem Kursnamen aus dem Pfad und der URL.

### Fix

- Eine Hilfsfunktion `upb_sync_core.moodle_text.plain_text`: genau eine Ebene `html.unescape`. Ergäbe das nur
  Leerraum (`&nbsp;`), bleibt der Text; sonst scheiterte der Titel am Modell und mit ihm der ganze Export.
- Eingesetzt, wo ein Name ankommt: `build_ics` (`SUMMARY`, `CATEGORIES`, jeweils nach der RFC-5545-Entmaskierung),
  `build_month` (`name`), `structure_of` (Aktivität, gesperrte Aktivität, Abschnittstitel), `read_courses`
  (`shortname`, `fullname`). `shortname` und `CATEGORIES` nur gemeinsam, sonst landeten Termine eines Kurses mit `&`
  im Kurznamen im Store `general-*`.
- Einmal, nicht bis zum Fixpunkt: Moodle maskiert vorhandene Referenzen nicht erneut, die Proben zeigen nie mehr als
  eine Ebene, und ein geschriebenes `&lt;` bleibt wie im Browser. Reihenfolge RFC 5545, dann HTML (andersherum würde
  aus `&amp\;` der Text `&;`).
- Markdown (E7): `<` bekommt einen Backslash (`views.markdown_text`) in Tabellenzellen (`views._cell`, damit auch in
  `grades.md`) und in den Namensüberschriften (`events.md`, `instructions.md` von Kurs und Aktivität, `grades.md`,
  `online-text.md`, `review-<k>.md`), damit die gerenderte Ansicht bleibt; `&` bleibt.
- Nicht geändert: Pfade (Test: gleiche Ordnernamen), `ics.Property.text` (PAUL nutzt ihn), `Event`, `store.write`.

### Folgen ohne eigenen Code (4d)

- Linktext einer URL-Aktivität: `[Slides & Code](…)` statt `[Slides &amp; Code](…)`; `escape(activity.name)` in
  `activities.py` maskiert jetzt genau einmal.
- `views.clean_description` entfernt eine Beschreibungsüberschrift gleich dem Namen jetzt auch mit `&` (B7).
- Offen: `<` im Linktext und in der Zeile einer gesperrten Aktivität (`- <Name> (gesperrt)`) geht roh in Markdown,
  wie jeder HTML-Text über `markdown()` (vorbestehend); E7 nennt nur Zellen und Überschriften.

### Tests

- `packages/core/tests/test_moodle_text.py`: eine Ebene, Leerraum bleibt, gleiche Ordnernamen (`safe_name`,
  `course_name`).
- `packages/core/tests/events/test_panda.py`: `test_ics_title_and_category_are_plain_text_field_fixes_6`,
  `test_month_view_name_is_plain_text_field_fixes_6`; Wächter
  `test_name_of_whitespace_only_keeps_its_text_field_fixes_6` (vor und nach dem Fix grün).
- `packages/core/tests/output/test_views.py`: `test_names_in_cells_and_headings_stay_visible_field_fixes_6`;
  Charakterisierung `test_heading_equal_to_the_name_is_removed_field_fixes_6`.
- `services/sync/tests/sources/panda/test_field_fixes_6.py`: `structure_of`, `read_courses`; höchste Ebene ohne Netz
  `test_run_writes_plain_names_and_keeps_folders` (Manifest, `events.json`, `events.md`, `instructions.md`; die
  ICS-Kategorie mit `&` findet den Kurs; Ordner wie aus dem HTML-Namen); Folgen
  `test_link_text_and_description_heading_follow_the_plain_name_field_fixes_6`.

## §2 Bestand einmal korrigieren (D573)

### Befund

- Ein Fix nur an der Grenze korrigiert nur, was PANDA neu liefert. `merge` behält nicht gelieferte Termine
  unverändert (`events/merge.py:40-48`, etwa außerhalb des ICS-Fensters von −4 bis +364 Tagen), und `join` übernimmt
  zu einem HTML-Datum den Titel eines behaltenen Termins (`events/panda.py:309`). Der Kalender bildet den ganzen
  Bestand ab.
- Dekodieren bei jedem Lesen oder Schreiben (`Event`, `store.write`) dekodierte jeden Lauf erneut, bis zum Fixpunkt
  und auch Klartextquellen. Root E4: Versionsnummer der Terminablage statt eines Markers.

### Fix

- `events/model.py`: `VERSION = 3`. `from_json` liest 3 unverändert und 2 mit genau einmal dekodierten Titeln der
  Termine mit `source` `panda` (`HTML_TITLES = 2`); andere Quellen und Felder bleiben (PANDA-Termine haben kein
  `location`, `raw_text` kommt über BeautifulSoup, die URL baut der Sync). Geschrieben wird nur 3. Alle Leser gehen
  durch diese Funktion: Sync (`store.read`, Vorgänger für Tombstones), Löschphase, Kalenderdienst (`snapshot.read`).
- `storage/migration.py` `events_v2`: liest das Ergebnis als Version 2, dessen Felder es hat, statt als aktuelle
  Version; so dekodiert auch ein Bestand der Version 1 einmal. Sonst keine Änderung an der Umstellung.
- Ein Store, den kein Lauf schreibt, bleibt Version 2 und wird bei jedem Lesen gleich dekodiert; ohne Drift, weil die
  Datei sich nicht ändert.
- Manifestnamen (E4: nur, wenn nicht ohnehin neu geschrieben): [B] `write_course` schreibt `courses`, `sections`,
  `activities` und `announcements` eines Kurses bei jedem erfolgreichen Kurslauf neu (`writing.py:1023-1025`), also
  in jedem vollen Lauf für jeden synchronisierten Kurs (spec §5.4 Zeilen 3–5), in einem Teillauf `--course` nur für
  diesen. Nicht neu geschrieben: Kurse mit Lehr- oder unklarer Rolle (`panda/__init__.py:262-269`, `:276-282`; Zeile
  1a), Kurse vor dem Fenster bis zu ihrer Löschung (Zeile 6, etwa zurückgestellt durch den Fensterschutz) und ein
  gescheiterter Kurslauf bis zum nächsten erfolgreichen. Deren Bestand bleibt ohnehin unverändert; eine Korrektur
  bräuchte einen Marker oder eine neue State-Version (die Umstellung prüft `status.VERSION`). Folge: die Aufgabe eines
  solchen Kurses behält `&amp;` im Namen, bis er wieder gelesen oder gelöscht wird.
- Kalender: Name und UID einer Ressource hängen an Store-Schlüssel und Termin-ID (`ical.item_name`), nicht am Titel;
  daher PUT mit `If-Match`, kein DELETE, keine Dublette. VEVENTs folgen der ersten Runde, die den Bestand liest, die
  Aufgabe dem neu geschriebenen Manifestnamen. E5: das einmalige Neuschreiben einer Aufgabe mit `&` im Namen setzt
  ein gesetztes Häkchen zurück (D314, `reconcile.py:99-102`); Reconcile-Semantik unverändert.
- Rücknahme: eigener Commit. Nach einem Lauf mit Version 3 lehnt ein Build mit `VERSION = 2` die Stores ab (Sync
  `events_inventory_invalid`, im Kalenderdienst ein ungültiger Bestand); eine Rücknahme braucht dann einen Leser für 3.

### Tests

- `packages/core/tests/events/test_model.py`: `test_version_2_panda_titles_decoded_once_field_fixes_6` (nur
  `panda`-Titel, eine Ebene, `&nbsp;` bleibt, Version 3 unverändert gelesen); angepasst
  `test_version_2_with_english_keys_and_version_1_rejected` (geschrieben 3; abgelehnt 1 und 4).
- `packages/core/tests/events/test_end_to_end.py` `test_stored_html_titles_decoded_once_without_new_ids_field_fixes_6`:
  Store Version 2 mit Termin im ICS-Fenster, außerhalb davon und mit HTML-Datum verbunden, dazu ein allgemeiner Store
  mit PANDA- und Uni-Web-Termin → gleiche IDs, Klartext, Uni-Web unverändert, Version 3, keine Tombstones; ein zweiter
  Lauf ändert kein Byte.
- `packages/core/tests/storage/test_migration.py`: `test_old_panda_titles_are_decoded_once_field_fixes_6`;
  `test_migration_probe` erwartet Version 3.
- `services/sync/tests/sources/panda/test_field_fixes_6.py` `test_next_run_decodes_a_store_of_version_2_field_fixes_6`:
  höchste Ebene ohne Netz, Store und Manifest wie vor dem Fix (Version 2, HTML, ein behaltener Termin außerhalb des
  ICS-Fensters) → nächster Lauf mit Klartext, gleichen IDs, ohne Tombstones, Manifest Klartext; der dritte Lauf ändert
  kein Byte in `data/` und `state/events/`.
- `services/calendar-sync/tests/test_round.py` `test_stored_html_titles_updated_in_place_field_fixes_6`: Kalender mit
  dem Stand vor dem Fix (`&amp\;`), Runde auf denselben Dateien → 2 PUT mit `If-Match`, nichts neu, nichts gelöscht,
  gleiche Namen, Uni-Web unverändert; nach Version 3 und Manifest im Klartext 1 PUT der Aufgabe, danach kein Schreiben.

## §3 Betreff der Ankündigungen (D574)

- Befund [B]: `subject` kommt über `format_string()`; `announcements.py` maskierte es für die Überschrift noch einmal
  (`&amp;amp;` im HTML, `&amp;` in der Ankündigung). Der Titel ging unverändert ins Manifest.
- Fix: `plain_text` für den Titel; Überschrift `escape(markdown_text(plain_text(subject)))`, `<` mit Backslash wie
  §1. Der Dateiname bleibt (`safe_name`).
- Test: `test_forum_subject_is_plain_text_field_fixes_6`.
- Offen: `author.fullname` ist ebenfalls `PARAM_TEXT` und wird ebenso doppelt maskiert (Name mit `&` selten).

## §4 `template.env`: zusätzliche Compose-Dateien (D575)

- Befund: `# COMPOSE_FILE=` war auskommentiert, stand aber nur im VPN-Abschnitt (VPN3); der Hinweis auf
  `docs/examples/compose.override.yaml` stand unter `SYNC_UID`/`SYNC_GID`, `docs/examples/compose.vpn.override.yaml`
  fehlte.
- Fix: Abschnitt „Optional: zusätzliche Compose-Dateien“ nach `SYNC_UID`/`SYNC_GID` mit der einzigen Zeile
  `# COMPOSE_FILE=` und direkt darüber: Vorlagen in `docs/examples/`; leer lädt Compose `compose.yaml` und, falls im
  Root vorhanden, `compose.override.yaml`, gesetzt nicht mehr selbst; `compose.override.yaml` = Hostordner statt
  Volumes; die drei Zeilen für das Uni-VPN in der Reihenfolge der Kopfkommentare von `services/vpn/compose.yaml` und
  `docs/examples/compose.vpn.override.yaml`. Der VPN-Abschnitt verweist darauf. Nichts zum Anlegen der Hostordner.
- Nicht geändert: `docs/examples/compose*.yaml`, Compose-Dateien, `README.md`, `docs/operations.md`, `docs/spec.md`
  (kein Widerspruch; spec §6.2 „Die Vorlage nennt `# COMPOSE_FILE=` auskommentiert mit leerem Standard“ gilt weiter).
- Test: `test_compose_file_section_field_fixes_6` (Abschnitt, Reihenfolge aus den Kopfkommentaren, jede Vorlage genau
  einmal, automatisches Laden nur ohne `COMPOSE_FILE`, VPN-Abschnitt nur mit Verweis, kein Hinweis mehr unter
  `SYNC_UID`, Zeilen höchstens 120 Zeichen); VPN3 und die OC7-Regel unverändert grün.
- Compose (freigegeben, synthetische Kopie der Vorlage unter `.local/agents/scratch/`): `config --quiet` Exit 0 mit
  7 Diensten ohne `vpn`; mit `COMPOSE_FILE=compose.yaml:services/vpn/compose.yaml` Exit 0, dazu `vpn` und `vpn-init`
  (Dienstliste über `config --services`).

## Doku

`docs/decisions.md` D572–D575; `docs/spec.md` Nachtrag 2026-11-23 in §4.1 (Klartext, Version 3, Betreff) und ein
Satz in §4 „Umstellung“ zur Version von `events.json`.

## Abschluss

- **Auftrag:** oben (Nutzerzitate 2026-11-23, Root-Auftrag mit Diagnosen und Entscheidungen E4–E7).
- **Basis:** `main` 0e5d0c8.
- **Commits:** b5e0155 (Grenze, D572), 67cf077 (Bestand, D573), fa15f99 (Betreff, D574), f3d153c (Vorlage, D575),
  32c58d8 (Test der Folgen §1), danach dieser Plan.
- **Rot (vor dem jeweiligen Fix):**
  - §1: `test_moodle_text.py` `ModuleNotFoundError: No module named 'upb_sync_core.moodle_text'`; sonst 6 failed,
    2 passed (Wächter und Charakterisierung), z. B. `('Research &a...eginnt', None) == ('Research & ...innt', 980001)`,
    `'Q&amp;A Foru...t; ist fällig' == 'Q&A Forum <P...t> ist fällig'`, `'# Termine – Kurs <K> & Co' == '# Termine –
    Kurs \\<K> & Co'`, `['00 Intro &a...Intro Crypto'] == ['00 Intro & Intro Crypto']`.
  - §1 Folgen (mit `structure.py` der Basis): Datei mit `# Slides &amp; Code` und `[Slides &amp; Code](…)`.
  - §2: 4 failed: Version 2 statt 3; Titel nicht dekodiert (Modell, Store-Lauf); Kalender `[0, 0, 0] == [2, 0, 0]`
    (`items_updated`). Migration allein (nur `migration.py` der Basis): Titel nicht dekodiert. Sync-Ebene (Modell und
    Migration von b5e0155): `{'panda:event:9000150': 'Alt &amp; vergangen'} != {… 'Alt & vergangen'}`; die neu
    gelieferten Titel sind schon durch §1 Klartext.
  - §3: `'Q&amp;A: Ter...t;Pflicht&gt;' == 'Q&A: Termine...ten <Pflicht>'`.
  - §4: 1 failed, 29 passed (der Block über `# COMPOSE_FILE=` begann mit dem VPN-Titel).
- **Abnahme (alles im Vordergrund, auf 32c58d8; dieser Plan ändert keinen Code):** `packages/core/tests` 3439 passed
  (2 Warnungen wie zuvor); `services/sync/tests/sources` 873 passed; übrige `services/sync/tests` 737 passed; `tests` +
  `calendar-sync`, `encode-videos`, `util` 1332 passed (Basis 0e5d0c8: 3415, 867, 737, 1330). Ohne Befund:
  `rename_to_english.py check` (0), `check-contracts` (0), `generate_locations.py --check` (nach `--write` für
  `moodle_text` und `markdown_text`), `git diff --check main...HEAD`.
- **Docker-Abnahme:** keine; kein Image, keine Compose-Datei, kein Dockerfile und keine Abhängigkeit geändert,
  `template.env` nur in Kommentaren. Die Compose-Konfiguration ist mit synthetischer env-Datei geprüft (§4).
- **Review-Runden:**
  - Runde 1 (Codex, freigabefähig, zwei Befunde medium), beide Test zuerst behoben:
    - FF6-R1: gesperrte Namen (`_restricted_line`) und der Linktext einer URL-Aktivität (`activities.py`) schrieben
      den dekodierten Namen unmaskiert (`<Pflicht>` verschwindet im Renderer). Rot: `'- <Pflicht> & &lt;b&gt;
      (gesperrt)' != '- \<Pflicht> & \&lt;b\&gt; (gesperrt)'` und `[Slides & Code <neu>](…)` statt `\<neu>`. Fix:
      beide Namen laufen durch `markdown_text`. Grün.
    - FF6-R2: `markdown_text` maskierte nur `<`; ein wörtliches `&lt;b&gt;` wurde vom Renderer erneut dekodiert.
      Rot: `'Tags: &lt;b&gt; …' != 'Tags: \&lt;b\&gt; …'`. Fix: `&` vor einem Zeichenreferenzmuster
      (`&name;`, `&#N;`, `&#xH;`) bekommt einen Backslash (CommonMark: `\&` bleibt wörtlich); Klartext `A & B`
      unverändert. Kein Markdown-Renderer im Repo: getestet wird die Quelle nach der CommonMark-Regel. Grün.
    - Suite nach der Runde: `packages/core/tests` + `services/sync/tests/sources` 4313 passed, 1 failed (mein neuer Test
      baute `course_instructions` ohne Abschnitt); danach behoben, `test_views.py` + `test_field_fixes_6.py` 26 passed.
      `rename_to_english.py check` und `check-contracts` 0 Befunde, `generate_locations.py --check` ohne Abweichung,
      `git diff --check main...HEAD` sauber.
  - Runde 2 (Codex: FF6-R1 geschlossen; FF6-R2 Rest, medium, und `git diff --check`), Test zuerst behoben:
    - FF6-R2 Rest: `markdown_text` maskierte vorhandene Backslashes nicht; `\&lt;b&gt;` ergab `\\&lt;b\&gt;`, die
      ersten beiden Backslashes heben sich auf (CommonMark), `&lt;` wird wieder dekodiert. Rot:
      `'\\&lt;b\&gt;' == '\\\&lt;b\&gt;'` (AssertionError in `test_views.py`). Fix: Backslash vor ASCII-Satzzeichen
      wird zuerst verdoppelt; andere Backslashes und Klartext unverändert. Grün.
    - `git diff --check`: überzählige Leerzeile am Ende von `test_field_fixes_6.py` entfernt.
    - Prüfung: `packages/core/tests/output` + `test_field_fixes_6.py` 403 passed, `rename_to_english.py check` und
      `git diff --check main...HEAD` ohne Befund.
- **Nutzerentscheidungen:** keine neuen; D572–D575 provisorisch (Root-Annahmen nach der Regel des Nutzers vom
  2026-11-23). Offen für den Fragenkatalog: wo `&amp;` sichtbar war (Kalender-App, Markdown-Quelltext, Gerät);
  Version 3 mit einmaligem Zurücksetzen von Häkchen; Aufgaben nicht synchronisierter Kurse behalten `&amp;`;
  `<` in Linktexten und gesperrten Zeilen; Autorname der Ankündigungen; ob mit `COMPOSE_FILE=` die eigene `.env`
  gemeint war (dort ist die Zeile womöglich nicht auskommentiert; nicht gelesen).

## Integration von main 67fb82b

- Merge `main` (Paket host-folders, D580–D582) in `fix/field-fixes-6`, kein Rebase; Merge-Commit 55cb174.
- Konflikte: (1) `template.env`: Struktur von field-fixes-6 (ein Abschnitt, genau ein `# COMPOSE_FILE=`, Hinweise auf
  `docs/examples/`) mit den Aussagen von host-folders (Ort `./data`, `./logs`, `./state`, Anlegen beim ersten Start,
  VPN-Kombinationen direkt über `docs/examples/…` und mit Kopien im Root); der VPN-Abschnitt verweist nur darauf.
  (2) `docs/decisions.md`: D572–D575 und D580–D582 behalten, D575 an den neuen Abschnitt angepasst (nennt nun Ort und
  Anlegen). `docs/spec.md`, `docs/operations.md`, `README.md` ließen sich ohne Konflikt zusammenführen.
- Tests: `tests/test_template_env.py::test_compose_file_section_field_fixes_6` prüft jetzt beide Verträge (Zeilen
  direkt und mit Kopien, Ort und Anlegen der Hostordner); zuvor rot nach dem Merge (Erwartung nur Kopien).
- Ergebnis: `tests/test_template_env.py` + `tests/test_compose_contract.py` 76 passed; `tests/` komplett 764 passed
  (ein erster Lauf als Hintergrundjob: 2 Fehler in `test_term_and_int_*[2-130]`, weil Hintergrundjobs SIGINT
  ignorieren; einzeln und im Vordergrundlauf grün); `rename_to_english.py check` und `check-contracts` 0 Befunde;
  `generate_locations.py --check` ohne Abweichung; `git diff --check main...HEAD` sauber;
  `git merge-base --is-ancestor main HEAD` gilt.
