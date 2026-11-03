# Plan AP B: PANDA-Parser und Adapterlogik

Nachtrag D58–D60 (Entwurf 2026-11-03): [Medien-zweistufig](Medien-zweistufig.md) §7 ersetzt den Aufruf von
`kodiere_ausstehende` nach dem letzten Kurs und die Vereinigung beider Medienergebnisse (§3 Schritt 7, §4
Schritt 13, §6, §7, §8, §10) durch `kodierstand`, `MedienErgebnis.ausstehend` und den Bereich `panda:kodierung`.

Status: offline umgesetzt 2026-10-28, Code-Review ausstehend · Grundlage: [spec.md](../spec.md), [request-policy.md](../request-policy.md)
(Sicherheitsvertrag), [notes-from-spec.md](notes-from-spec.md) §1 PANDA und §5, [decisions.md](../decisions.md),
[nebenwirkungen.md](../nebenwirkungen.md), umgesetzter Code von AP A (`src/panda_sync/`, Stand `3f7f263`),
abgestimmt mit [AP-C.md](AP-C.md) §2.1/§2.2 und [AP-E.md](AP-E.md) §2.2; Entscheidungen D49–D54.

## 1. Ziel und Abgrenzung

**Ziel:** `PandaQuelle` liest offline gegen einen lokalen Mock mit Fixtures einen vollständigen
PANDA-Lauf: Login (P1–P3, D35), Kursliste mit Semester, Rollennachweis (D38), Struktur, Aktivitätsseiten,
Bewertungen (D39/D40), Ankündigungen. Daraus schreibt sie `kurs.json`, `anweisungen.md`,
`aktivitaet.json`, `anweisung.md`, `bewertung.json`, `feedback.md` und `ankuendigungen/*.md`.
Datei- und Videolinks gehen an E. Für C führt B die Kalender-Requests aus und übergibt die Rohdaten.

**Nicht in B:**
- Downloads, `pluginfile`-Abrufe (P7), ViMP V1–V3, `yt-dlp`, `ffmpeg` (E)
- ICS- und Monatsansicht-Parser, Label-Tabelle, Zeitmodell, `termine.json`, Semester-Ersatzregel (C)
- Semestergrenzen aus Uni-Web, Parser für `config/kurse.yaml` (D, G)
- Aufbewahrungstabelle §5.4 Zeilen 1–6, Löschen, Health H2–H4 (G); Live-Lauf (F)

`netz/` ändert B nur in Schritt 4a (D53, Policy zuerst). Umsetzung in Welle 2 nach C und E auf deren gemergtem
Code (D52). **Annahmen** (im Review bestätigen; B-1 und B-3 sind entschieden):
- B-1 HTML-Parser `beautifulsoup4` (reines Python, Backend `html.parser`), mit `==` gepinnt, `uv.lock` mit Hashes;
  gemeinsam mit D (D50). Wer von B und D zuerst merged, trägt ihn ein.
- B-2 Exportiert werden nur Foren mit Body-Klasse `forumtype-news` (D15, belegt in `Announcements _ PANDA.html`).
  Ob ein Forum dazugehört, zeigt erst P6 Seite 0. Für alle anderen Foren gibt es nur `aktivitaet.json`.
- B-3 Rolle (D54): Ist `lehrend` belegt (`user*`-Bereich, `zero-state`/`user-navigation`, Bearbeiten-Schalter,
  `editmode`), wird der Kurs übersprungen und gemeldet (`schritt=kurs_uebersprungen`, `fehler=rolle_lehrend`,
  `ids=[k]`). Er liefert keinen Bereich, also gilt Exit 0. Nur `unklar` ergibt den Bereich `panda:kurs:<k>`
  `unvollstaendig` mit `rolle_unklar` (Exit 1). Geschrieben wird in beiden Fällen nichts. Die Rolle steht in
  `state.kurse`, damit G §5.4 Zeile 1a anwendet und nie löscht.
- B-4 A1 gilt nur, wenn **beides** zutrifft: `check_updates` liefert für die cmid keinen Bereich `grades` und
  keine Warnung, **und** die P13-Zeile zeigt keine Bewertung. Das ist die strengere Lesart von D39 und Policy §3.4.
- B-5 Ein Kurs wird erst geschrieben, wenn alle seine Seiten erkannt sind. Scheitert eine Seite, bleibt der
  Bestand ganz unverändert, keine Teilschreibvorgänge (Garantie 5).
- B-6 Medien in Labels und Abschnittstexten kommen in den Abschnittsordner, Anhänge von Ankündigungen nach
  `ankuendigungen/<datum>__d<id>/` (spec.md §4 lässt das offen).
- B-7 Auch Testzeilen der Bewertungsübersicht ergeben `bewertung.json`. Das braucht keinen weiteren Request und
  keine Testseite (D42).
- B-8 Zusätzliches Lehrenden-Signal: `course.editmode == true` in `get_state`. Es macht den Ausschluss nur strenger.

## 2. Dateien

```
src/panda_sync/quellen/panda/       ersetzt quellen/panda.py; Import `quellen.panda.PandaQuelle` bleibt
  __init__.py      PandaQuelle.synchronisiere: Ablauf je Lauf und Kurs, Bereiche, Aufruf von C und E
  sitzung.py       P1/P2/P3, D35, N-18, sesskey aus M.cfg; ajax(aufrufe, kurs) als P11-Batch; kalender_ics() P8→P9→P10
  kursliste.py     Timeline `allincludinghidden` (D53) und `inprogress` mit Paging → KursEintrag, Vollständigkeit
  semester.py      §5.4 Zuordnung: Override → Kürzel `.WS2627` → `panda_sync.termine.semester.semester_von` (C, D49)
  rolle.py         check_updates + P13 + Bearbeiten-Schalter → Rolle (§3.4 R), A1 je cmid
  struktur.py      get_state → Baum (sectionlist, cmlist, delegatesectionid), Abgleich mit der Kursseite
  seiten.py        Seitenerkennung (body#id, course-/cmid-Klasse, Login-Seite), Kursseite: Labels, Zusammenfassungen, activity-dates
  aktivitaeten.py  resource, folder, page, url, vimp, assign; quiz und workshop nur Metadaten
  bewertungen.py   table.user-grade → Zeilen je cmid; Erhalt nach D40
  ankuendigungen.py Präferenzprüfung (§3.2), P6 mit Paging, mod_forum_get_discussion_posts
  schreiben.py     Pfade nach spec.md §4, JSON und Markdown über Ablage; nur geänderte Bytes schreiben
src/panda_sync/ausgabe/markdown.py  HTML → Markdown, jeder Link über links.kanonisch (spec.md §7.1)
src/panda_sync/ausgabe/fehler.py    + B-Codes (eigener Block, §6)
tests/hilfen/panda_routen.py        eigene Routen (D51): Fixtures je Pfad, AJAX nach `methodname`, Platzhalter →
                                    Laufzeit-Secrets; nutzt die Funktionsrouten, die C bzw. E in `testserver.py`
                                    gemergt haben; `testserver.py` ändert B nicht
tests/quellen/panda/test_*.py       je Modul; test_fixtures_sauber.py; test_lauf_panda.py (Ende-zu-Ende)
tests/fixtures/panda/{html,ajax,http}/  herkunft.json (Quelle oder „synthetisch“ je Datei)
```

Die Architekturtests aus A gelten unverändert: kein Netz außerhalb von `transport.py`, Schreiben nur über
`Ablage`, kein `print`. HTML-Antworten werden mit `inhalt(8 MiB)` gelesen, AJAX mit `inhalt(16 MiB)`.

## 3. Ablauf je Lauf (Policy §1.12, §3.2, §3.4)

1. **Login:** P1 liest `form#login`. Erlaubt sind nur die Felder `username`, `password`, `logintoken` und
   `anchor`, sonst Abbruch `login_formular_unbekannt` (O10). Danach genau ein P2. Bei 303 folgt
   `redirect` → P1 `testsession` → `KetteBeendet("P2")`. Ist die P2-Antwort 200, wird sie ohne Folgerequest
   eingeordnet: Seite „Passwort abgelaufen“ → `kontext.abbrechen(passwort_abgelaufen)`; Ablaufwarnung →
   Warnung `passwort_laeuft_ab`, der Lauf geht weiter; Loginformular mit Fehler oder unbekannte Seite →
   `abbrechen(login_fehlgeschlagen)`. Die Seiten werden über Struktur und die Moodle-Strings `auth_passwordisexpired` bzw.
   `auth_passwordwillexpire` (de/en) erkannt. P3 liefert `M.cfg.sesskey` und `usertimezone`. `logintoken` und
   `sesskey` kommen sofort ins `SecretRegister`.
2. **Kursliste:** P11 Timeline `allincludinghidden` (D53, auch im Dashboard verborgene Kurse) und `inprogress` mit `limit=50`, `offset` aus `nextoffset`, bis eine Seite
   leer ist. Erreicht die Liste 20 Seiten, ohne dass eine leer war, oder schreitet `nextoffset` nicht über
   `offset` hinaus, ist `panda:kursliste` ausdrücklich `kursliste_unvollstaendig`. G löscht dann nach §5.4 Zeile 1
   nichts. Gesendet werden nur die Policy-`args`, nicht die `customfield*`-Felder des Browsers.
3. **Je Kurs, vor der Rolle:**
   - P11 `get_state`, dann `ordne_cm_zu(cmid, kurs, module)` für alle cms. IDs kommen als Strings und werden zu int.
   - Gibt es `quiz` oder `assign`: P11 `check_updates` mit `filter=["configuration"]`. Ein Bereich `user*` heißt
     `lehrend`.
   - Einmal P13. Studierend nur bei `table.user-grade` ohne `div.zero-state` und ohne `div.user-navigation`, ohne
     `user*`, ohne `editmode`, mit `body#page-grade-report-user-index` und `course-<k>`. `zero-state` oder
     `user-navigation` heißt `lehrend`, jede andere Antwort `unklar`. Danach `setze_rolle`; `lehrend` und `unklar`
     nach B-3.
4. **Nur bei „studierend“:**
   - P4: Zeigt die Seite `form.editmode-switch-form`, wird `setze_rolle(lehrend)` gesetzt und der Kurs wie in B-3
     übersprungen, ohne zu schreiben.
   - Die cms der Kursseite müssen gleich den sichtbaren cms aus `get_state` sein, sonst `struktur_abweichung`.
   - P5 je Typ nach §4 Schritt 7 und 8. Workshop und Quiz werden nie angefragt; die Sperre steht mit
     `gesperrt_n27` bzw. `gesperrt_d42` im Log.
   - Je Assignment mit A1 (B-4): `setze_a1` → P5 `assign`. Danach `ablage.abgabeordner` (D33).
5. **Ankündigungen:** Vor dem ersten P6 des Laufs ein Batch `core_user_get_user_preferences` für beide Namen,
   dann `setze_praeferenzen`. Ist das nicht ok, gibt es kein P6, alle Ankündigungsbereiche sind unvollständig
   (`forum_praeferenz`). Sonst P6 `p=0,1,…` bis kein Link auf die nächste Seite mehr da ist. Die Beiträge kommen
   über `mod_forum_get_discussion_posts` mit `kurs=k`, bis zu 50 Diskussionen je Batch.
6. **Termine (für C):** `sitzung.kalender_ics()` (P8 → P9 → `redirect` P10) und ein P11-Batch
   `core_calendar_get_calendar_monthly_view` (`courseid=1`) für die Monate aus `termine.monate_zu_lesen(…)`.
   `monate_zu_lesen(letzter_abruf, semesterbeginn, jetzt)` bekommt `letzter_abruf` aus
   `state.abrufe["panda-monatsansicht"]["abgerufen"]`. Daraus `PandaTermineRoh` mit `KursTermineRoh` je
   studierendem Kurs. Übergeben wird in zwei Schritten, damit G zwischen Lesen und Schreiben prüfen kann
   (alles `panda_sync.termine.panda`, AP-C §2.2):
   - `plan = bereite_panda_vor(umgebung, roh, PandaZiele(kurse, kurzname, grenzen), jetzt=…)`; schreibt nichts.
   - `schreibe_panda(umgebung, plan, state, vollstaendig=plan.vollstaendig, loeschen=frozenset())`. Die
     Löschfreigabe bleibt leer (∅), bis G sie nach H2/H3 und Erstlauf erteilt. B selbst gibt nie Löschungen frei.
   - Die Bereiche aus `schreibe_panda` gibt B mit seinen eigenen zurück.

   Je Kurs:
   - `daten`: die `activity-dates`-Zeilen der Kursseite (`seite=kurs`) **und** der in diesem Lauf gelesenen
     Aufgabenseiten (`seite=aufgabe`: Öffnet, Fällig, Cut-off; D49).
   - `cmids`: alle cms der vollständig gelesenen Kursseite.
   - `aufgabenseiten`: nur die Assignment-cmids, deren P5-Seite dieser Lauf vollständig gelesen und erkannt hat;
     auch dann, wenn die Seite keine Datumszeile hat.

   Nach der Bewertung (kein A1, keine Aufgabenseite, D39) fehlt die cmid in `aufgabenseiten`, also behält C die
   Termine, die nur von der Aufgabenseite stammen (AP-C C-8). Ist die Seite weiter vollständig gelesen, aber ohne
   Datum, steht die cmid in `aufgabenseiten` ohne `daten`, und C darf diese Termine löschen. Scheitert die Seite,
   fehlt die cmid ebenfalls (Bestand bleibt).
7. **Abschluss:**
   - Schreiben nach §2 (B-5), `state.kurse` aktualisieren.
   - Kennzahlen als Logereignis (`kennzahl`, `wert`, `ids=[k]`) für G.
   - `panda_sync.medien.sync.verarbeite(links, umgebung)` (E) je Kurs aufrufen, solange die Sitzung lebt (nur
     Downloads).
   - **Einmal nach dem letzten Kurs**, wenn alle Downloads fertig sind und keine PANDA-Requests mehr anstehen
     (auch die Termine aus Schritt 6 sind gelesen): `panda_sync.medien.sync.kodiere_ausstehende(umgebung)
     → dict[int, MedienErgebnis]`. So läuft die Sitzung (7200 s ohne Request) nicht während `veryslow` ab.
   - Ist `vollstaendig` aus `verarbeite` **oder** aus `kodiere_ausstehende` für einen Kurs falsch, wird
     `panda:kurs:<k>` unvollständig (AP-E E-8). Die Bereiche werden erst danach zurückgegeben.
   - Für G: Die bestätigten Dateien eines Kurses sind die Vereinigung von `MedienErgebnis.dateien` aus beiden
     Ergebnissen. B gibt sie je Kurs weiter (an der Stelle, die AP-E für G vorsieht), nicht nur eines davon.
   - Bereiche: `panda:kursliste`, `panda:kurs:<k>`, `panda:bewertungen:<k>`, `panda:ankuendigungen:<k>`, dazu die
     Bereiche von C.
   - Sitzungsverlust (303 auf `login/index.php`, `body#page-login-index`, AJAX `servicerequireslogin` oder
     `invalidsesskey`) → `sitzung_verloren`, Abbruch. Kein zweites P2 (N-18).

## 4. Schritte (Test zuerst; je Schritt ein Conventional Commit im Worktree)

Vorher: `git config core.hooksPath` → `.githooks`; Branch auf `main` mit den gemergten APs C und E (D52). Der
Hook findet die Denylist auch im Worktree (`41ffa71`).

| # | Schritt (zuerst Test rot, dann Code) | Prüfung → erwartet |
|---|---|---|
| 0 | Denylist füllen (§5.2), Kanarienprobe im Worktree. Vorgezogen am 2026-10-27 erledigt (13 Namen, 37 Zeilen); in B nur neu laufen lassen, falls neue Rohdaten dazukommen | Kanarienprobe aus §5.2 → Hook Exit 1, „denylisted name“; danach ist die Probedatei weder gestaged noch vorhanden |
| 1 | Fixtures erzeugen (§5.1); `test_fixtures_sauber.py`: Manifest vollständig, Größen, keine Secret-Muster des Hooks, kein `user/profile.php?id=`, kein `mailto:`, kein `[REDACTED]`, kein `<script>` außer dem reduzierten `M.cfg` | `uv run pytest tests/quellen/panda/test_fixtures_sauber.py -q` → grün; Namens- und ID-Scan aus §5.1 → keine Ausgabe; `git add tests/fixtures && .githooks/pre-commit` → Exit 0 |
| 2 | `panda_routen.py` (D51), B-Codes in `fehler.py`, `seiten.py` (Erkennung) | `uv run pytest tests/quellen/panda/test_seiten.py tests/hilfen -q` → grün: Login-Seite statt Kursseite, fremde `course-<id>`, falscher `body#id` → `seite_unerkannt` |
| 3 | `sitzung.py`: Login, D35, N-18, O10, sesskey, `ajax()`, `kalender_ics()` | `uv run pytest tests/quellen/panda/test_sitzung.py -q` → grün; Fälle T-24c, T-26 (Login) und O10 aus §7; die Export-URL steht in keinem Rückgabewert |
| 4a | Policy-Ergänzung D53, **vor** jedem Code, der sie nutzt: `docs/request-policy.md` §2.1 P11 erlaubt bei der Timeline zusätzlich `allincludinghidden` (lesend wie `all`; in `MOODLE_405_STABLE` prüfen, `COURSE_TIMELINE_ALLINCLUDINGHIDDEN` in `course/lib.php` [V]); Codex-Review über Paseo (Plan-Modus). Erst danach `netz/regeln.py` und ein Fall in `tests/hilfen/policy_faelle.py` | Review „freigabefähig“; `uv run pytest tests/netz -q` → grün, Doku-Abgleich grün; `allincludinghidden` erlaubt, `hidden` weiter abgelehnt |
| 4 | `kursliste.py`, `semester.py` (nach 4a) | `uv run pytest tests/quellen/panda/test_kursliste.py tests/quellen/panda/test_semester.py -q` → grün; Paging über 2 Seiten; Abbruch auf Seite 2, 20 volle Seiten ohne Ende und `nextoffset` = `offset` → jeweils `kursliste_unvollstaendig` |
| 5 | `rolle.py` (T-21, S7) | `uv run pytest tests/quellen/panda/test_rolle.py -q` → grün; Requestfolge je Kurs: nur P11 und P13 vor `setze_rolle` |
| 6 | `struktur.py`, Kursseite, Pfade (T-06, T-14 Teil B) | `uv run pytest tests/quellen/panda/test_struktur.py -q` → grün; 16 Unterabschnitte an der Stelle ihrer cm, verborgener Abschnitt fehlt, Typ aus `module` trotz `modname` „Datei“ |
| 7 | `aktivitaeten.py` ohne assign: resource (303 und 200 mit Video), folder (Unterordner), page, url (303 und 200), label, vimp, YouTube in Texten; `MedienLink`s für E | `uv run pytest tests/quellen/panda/test_aktivitaeten.py -q` → grün; jeder Link hat eine Herkunft, mit der P7 bzw. V1 bzw. `starte_ytdlp` im Mock erlaubt ist; dieselbe URL ohne Übergabe → `herkunft_fehlt`, Δ0 |
| 8 | assign und `bewertungen.py` (D39, D40, D43, D47; T-24, T-24b, O13) | `uv run pytest tests/quellen/panda/test_assign.py tests/quellen/panda/test_bewertungen.py -q` → grün |
| 9 | quiz und workshop gesperrt, `lang` (T-22, T-25, T-26 Workshop) | `uv run pytest tests/quellen/panda/test_sperren.py -q` → grün; der Server sieht nie `mod/quiz/`, `mod/workshop/`, `review.php`, `lang=` |
| 10 | `ankuendigungen.py` (T-04, T-07 Forum, S2) | `uv run pytest tests/quellen/panda/test_ankuendigungen.py -q` → grün |
| 11 | `markdown.py`, `schreiben.py`: `kurs.json`, `anweisungen.md`, `aktivitaet.json`, `anweisung.md`, Links nach §7.1 | `uv run pytest tests/ausgabe/test_markdown.py tests/quellen/panda/test_schreiben.py -q` → grün |
| 12 | Termin-Rohdaten für C: `KursTermineRoh` mit `seite`, `cmids`, `aufgabenseiten` (D49, AP-C C-8), Monats-Batch, `bereite_panda_vor` und `schreibe_panda` | `uv run pytest tests/quellen/panda/test_termine_roh.py -q` → grün; Fälle der Zeile „D49, C-8“ in §7; `vollstaendig=False` bei unerkannter Kursseite; Fake von C zeichnet auf: erst `bereite_panda_vor`, dann genau ein `schreibe_panda` mit `vollstaendig = plan.vollstaendig` und `loeschen = ∅` |
| 13 | `PandaQuelle` Ende-zu-Ende mit vier Kursen (studierend mit Unterabschnitten, studierend mit Labels/Workshop/Assign, Tutor mit `zero-state`, unklar) | `uv run pytest tests/quellen/panda/test_lauf_panda.py -q` → grün; Exit 1 nur wegen des unklaren Kurses, ohne ihn Exit 0; `kodiere_ausstehende` genau einmal, nach dem letzten PANDA-Request (Requestliste des Servers) und nach allen `verarbeite`-Aufrufen; ein `vollstaendig=False` daraus macht genau diesen Kursbereich unvollständig; die bestätigten Dateien je Kurs sind die Vereinigung aus `verarbeite` und `kodiere_ausstehende`; zweiter Lauf: kein Byte und keine mtime geändert; `--dry-run` schreibt nichts |
| 14 | Gesamtlauf und Doku: `notes-from-spec.md` §1 PANDA auf diesen Plan verweisen, `.local/agents/plan.md` | `uv run pytest -q` → grün; `git log --format=%s main..` → nur Conventional Commits |

## 5. Testdaten

### 5.1 Fixtures aus den Rohdaten (D29)

Quellen sind nur `/workspace/panda/.local/agents/samples/html/` und die geschwärzten HAR-Kopien unter
`/workspace/panda/.local/agents/har-redacted/`; die Kopien werden unten über ihren Dateistamm genannt. Rohe
HAR-Dateien werden nie geöffnet. Das Werkzeug `/workspace/panda/.local/agents/scratch/panda_fixtures.py` bleibt
lokal, weil es die Namens- und ID-Zuordnung kennt. Es läuft aus `/tmp` mit `python3 -I` und schreibt zuerst nach
`/workspace/panda/.local/agents/fixtures.neu/`. Erst nach der Prüfung wird nach `tests/fixtures/panda/` kopiert.

1. **Auswählen:** aus den HAR-Kopien nur Antwortkörper je Eintrag. Request-Header, Cookies und Query-Werte
   werden nicht gelesen. Die Belege:

   | Fixture | Quelle |
   |---|---|
   | `get_state` | `announcements_` #59, #149; `aswe_lecture1_video` #18 |
   | Timeline | `announcements_` #78 |
   | `my/courses.php` | `announcements_` #62 |
   | Ressource 303 und 200 | `pdf_und_video` #0 und #2 |
   | ViMP-Seite | `aswe_lecture1_video` #24 |
   | Assignment | `assignments` #0 und `L.079.05705.WS2627_ Sheet 1 _ PANDA.html` |
   | Forum Seite 0 | `Announcements _ PANDA.html` |

   Dazu die drei Kursseiten (05704, 05705, 08000) und den Ordner „Tutorial 02 Materials“.
2. **Verkleinern:** Behalten werden der `body`-Tag, `#region-main`, `form.editmode-switch-form` (falls vorhanden)
   und ein auf `wwwroot`, `sesskey`, `usertimezone` reduziertes `M.cfg`. Alles andere fällt weg (`head`, Skripte,
   Styles, Navigation, Drawer, Kursindex, Messaging, Footer, SVG, `data:`-URIs). Listen werden auf Vertreter je
   Modultyp gekürzt, die 16 Unterabschnitte bleiben. JSON behält die gelesenen Schlüssel und je Objekt einen
   unbekannten (Robustheit). Ziel: je Datei ≤ 64 KiB, `tests/fixtures/panda/` ≤ 1 MiB.
3. **Anonymisieren:**
   - Personennamen (Liste aus §5.2) werden zu `Person 01`…, der eigene Name zu `Studi Beispiel`.
   - Nutzer-IDs werden verfremdet, ebenso Kurs-, Abschnitts-, cm-, Kontext- und Diskussions-IDs. Die Zuordnung ist
     über alle Dateien gleich und liegt nur in `.local/agents/scratch/fixture-ids.json`. Wo dieselben Kurse in
     `tests/fixtures/termine/` vorkommen, nutzt C dieselbe Zuordnung.
   - Profilbilder (`/user/icon/`) und E-Mail-Adressen werden entfernt. Dateinamen mit Personennamen werden
     umbenannt.
   - Freitext in Beiträgen, Labels, Zusammenfassungen und `summary` wird durch neutralen Text ersetzt; Tags, Links
     und `pluginfile`-Pfade bleiben.
   - LV-Kurznamen (`L.079.05704.WS2627`) bleiben, weil sie öffentlich sind und für §5.4 gebraucht werden.
4. **Secrets:** `[REDACTED]` und jeder Wert von `sesskey`, `logintoken`, `authtoken` sowie ViMP-`key` und
   -`token` werden zu `<SESSKEY>`, `<LOGINTOKEN>`, `<AUTHTOKEN>`, `<VIMP_KEY>`, `<VIMP_TOKEN>`; der Hook lässt
   `<[A-Z_]+>` zu. `panda_routen.py` setzt dafür zur Laufzeit `secrets.token_hex`-Werte ein, und die Tests prüfen
   damit S3.
5. **Synthetisch** (keine Rohdaten vorhanden), von Hand nach Moodle-Templates, Quelle je Datei in
   `herkunft.json`, Tag `[V]`: P13 in vier Zweigen (studierend, `zero-state`, Gruppen mit `user-navigation`,
   Fehler bzw. `showgrades=0`); `check_updates` auch ohne Bereiche und mit Gruppenfilter; Präferenzen
   (3 Varianten); Forum Seite 1, Nicht-News-Forum, `mod_forum_get_discussion_posts`; Login-Formular, P2-Fehler,
   P2 abgelaufen, P2 Warnung; `mod/page`; `mod/url` mit 303 und 200; Kursseite mit Bearbeiten-Schalter;
   Assignment mit eigener Datei (O13) und bewertet; AJAX-Fehler `servicerequireslogin`. Die Antworten auf P9/P10 und die Monatsansicht nimmt B aus `tests/fixtures/termine/` (C), statt eigene zu
   bauen.
6. **Prüfen**, bevor kopiert wird:
   - `grep -v '^#' /workspace/panda/.local/agents/commit-denylist.txt | grep . > /tmp/namen.txt`
   - `grep -rliF -f /tmp/namen.txt <ziel>` und dasselbe mit `eigener-name.txt` (§5.2) → keine Ausgabe.
   - Das Werkzeug meldet jede Original-ID, die noch als ganze Zahl vorkommt, und jedes verbliebene Hook-Muster
     (Soll: 0).
   - Dann `test_fixtures_sauber.py` und der Hook (Schritt 1).

### 5.2 Denylist für den Pre-Commit-Hook

`/workspace/panda/.local/agents/scratch/namen_sammeln.py` (lokal, `python3 -I`, aus `/tmp`) liest dieselben
beiden Verzeichnisse, also auch die HAR-Kopien von PAUL und des Kalenders, damit die Liste für C, D und E gilt.
Es sammelt Namen aus Stellen mit Personenbezug:
- Text von Links auf `user/view.php` und `user/profile.php`, `alt` und `title` von `img.userpicture`
- `[data-region="author-name"]` und die Autorzellen der Diskussionsliste
- in JSON die Schlüssel `fullname`, `userfullname`, `authorfullname`
- in ICS `ORGANIZER;CN=` und Namen in `DESCRIPTION`
- PAUL: Spalten mit Lehrenden, Begrüßung

Den eigenen Namen erkennt es am Nutzermenü (`.usermenu .usertext`). Es schreibt ihn nach
`.local/agents/scratch/eigener-name.txt` und nimmt ihn nicht in die Denylist auf (er steht legitim in
`docs/intent.md`). Die Kandidaten mit Fundstelle und Anzahl gehen nach `scratch/namen-kandidaten.txt`. Der Agent
prüft sie von Hand: Nicht-Namen streichen; Nachnamen mit mindestens 5 Zeichen, die kein gewöhnliches Wort sind,
einzeln aufnehmen. Danach schreibt er `/workspace/panda/.local/agents/commit-denylist.txt`:
- Kopfkommentar, je Zeile ein Name
- Varianten „Vorname Nachname“, „Nachname, Vorname“ und die ASCII-Umschrift (ä→ae, ß→ss)
- dazu jede HTML- oder JSON-kodierte Form, die in den Rohdaten tatsächlich vorkommt (der Hook vergleicht nur
  Teilstrings ohne Groß- und Kleinschreibung)

C, D und E ergänzen die Liste nur, sie legen keine eigene an. Namen erscheinen nie in Berichten, Commits oder Logs.

Kanarienprobe im Worktree:
```
grep -v '^#' .local/agents/commit-denylist.txt | grep . | head -n1 > kanarie.txt
git add kanarie.txt; .githooks/pre-commit; echo $?
git rm -q --cached kanarie.txt; rm kanarie.txt
```
Erwartet ist Exit 1.

## 6. Schnittstellen zu C, D und E (nichts doppelt bauen)

B baut keine eigenen Übergabetypen und importiert den gemergten Code aus Welle 1 (D52):
- `panda_sync.termine.panda`: `AktivitaetsDatum(cmid, modul, seite, aktivitaet_name, label, wert)` mit
  `seite` ∈ `kurs`, `aufgabe`; `KursTermineRoh(kurs, vollstaendig, cmids, aufgabenseiten, profilzeitzone, daten,
  abgerufen)`,
  `PandaTermineRoh(ics, ics_abgerufen, monate, monate_abgerufen, kurse)`, `monate_zu_lesen`, `PandaZiele`,
  `bereite_panda_vor(umgebung, roh, ziele, *, jetzt) → PandaPlan`, `schreibe_panda(umgebung, plan, state, *,
  vollstaendig, loeschen=∅) → list[Bereich]` (AP-C §2.2)
- `panda_sync.termine.semester`: `Semestergrenze`, `semester_von` (AP-C §2.1, D49)
- `panda_sync.medien.auftrag`: `Art` (`DATEI`, `VIDEO`, `VIMP`, `YOUTUBE`),
  `MedienLink(art, url, kurs, ordner, cmid)`, `MedienErgebnis`; `panda_sync.medien.sync.verarbeite` und
  `kodiere_ausstehende(umgebung) → dict[int, MedienErgebnis]` (AP-E §2.2, D50)

Dieser Abschnitt folgt AP-C §2.2 nach dem Re-Review (Vorbereitung und Schreiben getrennt, 2026-10-27). Weichen die gemergten
Signaturen davon ab, gilt der Code; die Abweichung steht im Abschnitt „Abweichungen“.

| AP | B liefert | Zuständigkeit, klären |
|---|---|---|
| C | Alle PANDA-Requests (AP-C C-1): `kalender_ics()` mit den Bytes der P10-Antwort, Monats-Batch über `ajax()`, `AktivitaetsDatum` je `activity-dates`-Zeile der Kursseite und der Aufgabenseiten (Öffnet, Cut-off; D49), `profilzeitzone` roh, `vollstaendig` je Kurs | Typen, Zusammenführung und `semester_von` gehören C (D49); B baut nichts davon nach. Die Zeilen der Aufgabenseite tragen dieselbe cmid; Abgleich und Vorrang regelt C |
| D | `kurs.json` (`id`, `shortname`) für die Zuordnung von LV-Nummern (AP-D); die Semester-Zuordnung ruft `semester_von` von C mit den Uni-Web-Grenzen von D auf | D liefert die Grenzen, G den Parser für `config/kurse.yaml`. `beautifulsoup4` ist der gemeinsame Parser (D50). B und D laufen parallel in Welle 2; wer später merged, rebased auf `pyproject.toml`/`uv.lock` |
| E | `MedienLink`s je Kurs (Rolle gesetzt, AP-E E-1), `ordner` schon über `platziere` bestimmt. `DATEI` und `VIDEO` (`<video><source>`, `a.mediafallbacklink`): Link für P7 gemerkt, Ordnerdateien einzeln; die eigene Abgabe ist ein normales `DATEI` mit `ordner` `eigene_abgabe/`. `VIMP`: Embed-URL mit Herkunft `P5`, `key` und `token` stehen im Register. `YOUTUBE`: Link mit PANDA-Regel gemerkt | E leitet Dateinamen und Unterordner aus der P7-URL ab, lädt, kodiert neu und schreibt `state.dateien`. Offen an G: `eigene_abgabe/` (D40) erkennt G am Pfad, nicht an einem Feld. Routen legt B in `tests/hilfen/panda_routen.py` an (D51) und nutzt die gemergten Testserver-Erweiterungen von E. B ruft `kodiere_ausstehende(umgebung)` einmal nach dem letzten Kurs auf und rechnet das Ergebnis je Kurs ein (§3 Schritt 7) |
| alle | neue Codes in `fehler.py` in einem eigenen Block je AP; Denylist nur ergänzen (§5.2) | B rebased auf C, E und den früher gemergten Teil von Welle 2 (D52) |

## 7. Abbildung Spec und Policy → Tests

Δ0 heißt wie in AP A: Transport- und Serverzähler unverändert. „Server sieht nie X“ wird über `Testserver.anfragen`
geprüft.

| Garantie / Regel | Testfall (B) | Erwartung |
|---|---|---|
| §1.12, S7, D38 (T-21) | vier Kurse aus Schritt 13; `check_updates` mit unterdrückten Bereichen und Gruppenfilter; P13 in vier Zweigen; Kursseite mit Bearbeiten-Schalter; `editmode=true` | nur der positiv nachgewiesene Kurs wird geschrieben; vor `setze_rolle` gehen je Kurs nur P11 (`get_state`, `check_updates`) und ein P13 raus. Belegt `lehrend` (auch Bearbeiten-Schalter, `editmode`): übersprungen, Log `kurs_uebersprungen`/`rolle_lehrend`, kein Bereich, Exit 0 (D54). `unklar`: Bereich unvollständig, Exit 1. Beide: nichts geschrieben, nichts gelöscht, Rolle in `state.kurse` |
| D53, §5.4 Zeile 6 | Kurs, der nur in `allincludinghidden` steht (im Dashboard verborgen) | in der Kursliste und synchronisiert; `classification=all` wird nie gesendet |
| S2, Policy §3.2 (T-04) | Präferenzen (1, x), (0, 4), (0, 1) | P6 nur bei (0, 1); sonst `forum_praeferenz`, Exit 1; der Server sieht nie `mode`, `o`, `discuss.php` |
| E1 Ankündigungen (T-07) | News-Forum mit 2 Seiten, Nicht-News-Forum, 3 Diskussionen | beide Seiten gelesen, je Diskussion `<datum>__d<id>.md`; das Nicht-News-Forum hat nur `aktivitaet.json` |
| S6, D42 (T-22) | Kurs mit bewertetem, geschlossenem Test | Server sieht nie `mod/quiz/view.php`, `review.php`; Test nur mit `aktivitaet.json` und Terminrohdaten; ein vorhandenes `review__a*.md` bleibt |
| S6, D44/N-27 (T-26) | Kurs mit `workshop` | nie P5 `workshop`; Log `gesperrt_n27` mit cmid |
| S6, D39/D43/D47 (T-24) | Einzel- und Gruppen-Assignment, `grades` leer bzw. gesetzt, P13-Zeile mit Bewertung bei leerem `grades` | `assign/view.php` nur bei A1 (B-4), auch bei Gruppe; sonst nur P13; nie `action=`, `comment_ajax.php`, `userview`, `assignfeedback_*` |
| E6, D40 (T-24b) | vorhandene `bewertung.json`, `feedback.md`, `eigene_abgabe/`; Quelle zeigt sie nicht mehr bzw. bewertet neu | bleiben bzw. werden überschrieben; eine Statusänderung in `aktivitaet.json` entfernt keine Felder des Erhalts |
| O13 | Assignment mit `.fileuploadsubmission`-Link bzw. unbekannter Struktur | `MedienLink(art=DATEI)` mit `ordner` = `…/eigene_abgabe/` (E behandelt ihn wie jede Datei); unbekannt → `abgabe_unbekannt`, Bestand bleibt |
| D33 (T-15 Teil B) | neues Assignment, zweiter Lauf | Abgabeordner genau einmal angelegt |
| D35 (T-24c) | P2 mit „abgelaufen“, mit Warnung | abgelaufen: kein Folgerequest, Δ0 danach, Exit 1, `passwort_abgelaufen`; Warnung: Lauf geht weiter |
| N-18 (T-26 Login) | P2 → Loginformular mit Fehler; P2-Timeout | kein zweites P2, `login_fehlgeschlagen`, Exit 1, vorhandene Exporte unverändert |
| O10, Policy P2 | Formular mit `rememberusername` | kein P2, `login_formular_unbekannt` |
| §1.11 (T-25) | Kurs- und Assignmentseiten mit `…&lang=en`-Links | Server sieht nie `lang` |
| H1, S4 Teil B (T-18) | Timeout bei P5, Login-Seite statt Kursseite, falsche `course-<id>`, Kursliste bricht auf Seite 2 ab, Sitzung verloren | Bereich `unvollstaendig`, der Kurs bleibt Byte für Byte unverändert (B-5), keine Löschung |
| E1 Struktur (T-06), Garantie 6 (T-14 Teil B) | 16 Unterabschnitte, verborgener Abschnitt, lokalisierter `modname`; zweiter Lauf mit umbenanntem Abschnitt und umsortierter Aktivität | Baum nach spec.md §4; verschoben über `platziere`, nicht neu angelegt; Labels nur in `anweisungen.md` |
| E1 Seiten (T-07) | resource 303 und 200 (`<video><source>`, `a.mediafallbacklink`), folder mit Unterordner, page mit Bild, url 303 und 200, vimp, YouTube-Iframe im Label | erwartete `MedienLink`s je `art`; nie `download_folder.php`; url-Ziel nur gelesen (`ZielNurGelesen`) |
| Übergabe E, Policy P7/V1/Y | jede übergebene URL gegen den produktiven Client | P7/V1 erlaubt bzw. `starte_ytdlp` ok; fremde URL ohne Übergabe → `herkunft_fehlt`, Δ0 |
| Übergabe E, Sitzung | Fake-`medien.sync` zeichnet Aufrufe auf; zwei Kurse; `kodiere_ausstehende` liefert für Kurs 2 `vollstaendig=False` | Reihenfolge: alle PANDA-Requests und `verarbeite` je Kurs, dann genau ein `kodiere_ausstehende`, danach kein Request mehr; nur `panda:kurs:2` unvollständig; bestätigte Dateien = Vereinigung beider `dateien` |
| D49, AP-C C-8 | Lauf 1: Aufgabenseite mit Öffnet und Cut-off; Lauf 2: bewertet (keine Aufgabenseite); Lauf 3: Aufgabenseite gelesen, aber ohne Datum; Lauf 4: Aufgabenseite scheitert | 1: `daten` mit `seite=aufgabe`, cmid in `aufgabenseiten`; 2 und 4: cmid nicht in `aufgabenseiten`, keine Zeile `aufgabe` (C behält); 3: cmid in `aufgabenseiten` ohne Zeile (C darf löschen); `cmids` = alle cms der Kursseite |
| Übergabe C, spec.md §3, Garantie 5 | Kalenderkette und Monats-Batch im Mock; Fake von C | ICS-Bytes und `monate` gefüllt; `schreibe_panda` immer mit `loeschen = ∅` (Freigabe erst durch G); kein Aufruf ohne vorheriges `bereite_panda_vor`; Export-URL und `authtoken` in keinem Rückgabewert, Log, State oder Ablage; P10 nur als Redirect von P9 |
| S3, §7.1 (T-05 Teil B) | Laufzeit-Secrets in `M.cfg`, Loginformular, ViMP-Iframe; Kurstexte mit PANDA-Link mit `sesskey`, ViMP-Link mit `key`, PAUL-Link mit `ARGUMENTS` | kein Secret (alle Kodierungen) in `data/`, `logs/`, `state/`, stderr; Links kanonisch bzw. „[Link entfernt]“ |
| §5.4 Zuordnung (T-19 Teil B) | Override, `.WS2627`, nur `startdate`, ohne Datum, `inprogress`-Langzeitkurs | `WS2026-27` bzw. Semester aus `semester_von` bzw. `unzugeordnet`; `inprogress` steht in `state.kurse` |
| D46 (T-27 Teil B) | Mock-Antworten von P5 `assign`, die einen leeren Abgabedatensatz anlegen würden, und Menü-Cache-Merker | kein Abbruch; verbotene Fälle (`forum_displaymode`, `userview`, Workshop) werden nie ausgelöst |
| Policy §1.10 | Ende-zu-Ende-Lauf | jede Logzeile eines Requests hat `regel` ∈ {P1–P6, P8–P11, P13}; kein abgelehnter Request im regulären Lauf |

## 8. Risiken

| Risiko | Gegenmaßnahme |
|---|---|
| Synthetische Fixtures (P13, `check_updates`, Forenbeiträge, Login, page, url) weichen von PANDA ab | Tag `[V]` in `herkunft.json`; unbekannte Struktur führt zu `unvollstaendig` (H1); Abgleich im Live-Lauf F |
| Echte Namen gelangen in Fixtures (Alt-Texte, Dateinamen, kodierte Formen, JSON, ICS) | §5.1 Schritt 3 und 6, Denylist mit Varianten, Hook; Namen nie in Berichten |
| Policy-Ergänzung D53 nicht freigegeben, oder `allincludinghidden` fehlt in `MOODLE_405_STABLE` [V] | Schritt 4 wartet auf 4a; fehlt die Klassifikation, Meldung an den Orchestrator statt Rückfall auf `all` |
| Das Loginformular hat ein zusätzliches Feld (`rememberusername`) | fail closed nach der Policy, Live-Check O10 in F |
| Moodle-Version weicht ab (5.x statt 4.5): `get_state`-Felder, Template-Klassen | Felder nur aus den Belegen; fehlende Pflichtfelder → `struktur_abweichung` |
| A1 aus zwei Quellen widerspricht sich | strengere Lesart (B-4): keine Aufgabenseite |
| Lange Läufe, Sitzungsablauf | `sitzung_verloren` → Abbruch ohne zweites P2; Kodierung erst nach dem letzten PANDA-Request (`kodiere_ausstehende`, §3 Schritt 7) |
| Gemergte Signaturen von C oder E weichen von §6 ab; Konflikte mit D (`fehler.py`, `pyproject.toml`) | Code von `main` gilt, Abweichung notieren; eigene Blöcke, eigene Routendatei (D51), Rebase (D52) |

## 9. Definition of Done

- `uv run pytest -q` ist grün, ohne Netz. Alle Tests aus §7 sind vorhanden, die Architekturtests aus A grün.
- Fixtures: `test_fixtures_sauber.py` grün; Namens-, Eigenname- und ID-Scan aus §5.1 Schritt 6 ohne Treffer;
  `herkunft.json` deckt jede Datei ab; höchstens 1 MiB.
- Die Denylist ist befüllt (ohne den Namen des Nutzers), die Kanarienprobe ist im Worktree bestanden.
- Die Policy-Ergänzung D53 ist per Codex-Review freigegeben und vor dem Code, der sie nutzt, committet (Schritt 4a).
- Jeder Commit läuft durch `.githooks/pre-commit` ohne `--no-verify` und folgt Conventional Commits
  (`test(fixtures):`, `feat(panda):`, `test(panda):`, `docs:`) mit der Attributionszeile aus der Sitzung.
- In `notes-from-spec.md` §1 PANDA ist auf diesen Plan verwiesen, und `.local/agents/plan.md` ist aktualisiert.
  Abweichungen stehen unter „Abweichungen bei der Umsetzung“ in dieser Datei.

## 10. Abweichungen bei der Umsetzung und Nachweise

- D53 wurde separat unabhängig reviewt und als `086ca1b` vor jedem Adaptercode committet.
  Der Orchestrator beauftragte anschließend einen vollständigen gestagten Snapshot; die
  schrittweisen Implementierungscommits aus §4 entfallen in dieser Übergabe.
- `beautifulsoup4==4.15.0` verwendet `html.parser`; der Pin ist mit D abgestimmt.
  Die Runtime-Positivliste ergänzt ausschließlich `beautifulsoup4` und `soupsieve`.
- Getrennte gespeicherte Kurs-HTML- und `get_state`-Snapshots sind nicht deckungsgleich:
  35 gegenüber 33 und 24 gegenüber 22 Aktivitäten, im ersten Paar auch eine zusätzliche HTML-Aktivität.
  Die unveränderte strenge Regel lehnt beide Paare ab. Die separat bezeichneten
  `*_rekonstruiert.html` sind synthetisch und dienen nur dem positiven Parsernachweis.
  `herkunft.json` hält Herkunft, Beobachtung und `[V]` fest; der Live-Abgleich bleibt F.
  Weitere synthetische Varianten entstehen ausdrücklich in `tests/hilfen/panda_routen.py`
  und in den Tests. Das P3-Fixture bewahrt die rohe Profilzeitzone `Europa/Berlin`.
- Der gemeinsame ID-Abgleich nutzt vorhandene `kurse`, `cmids` und `lv_nummern` aus der
  ignorierten Map; zusätzliche Abschnitte, Kontexte und Diskussionen wurden in zwei mit D
  abgestimmten exklusiven Schreibblöcken ergänzt. Die Originalzuordnung bleibt lokal.
- `PandaQuelle` nimmt für G optional `kurs_optionen` (Kurs-ID → Optionen, hier nur `semester`)
  und die gemergten `Semestergrenze`-Werte an. `jetzt` erlaubt den reproduzierbaren Offline-Lauf.
  `bestaetigte_dateien` enthält nach dem Lauf je Kurs die Vereinigung der bestätigten
  Pfade aus `verarbeite` und `kodiere_ausstehende` für G. Löschfreigaben bleiben leer.
  Die C-Zielpfade enthalten nur erfolgreich gelesene Studierendenkurse; die eindeutige
  Kurzname→Kurs-ID-Tabelle enthält dagegen alle gelesenen Kurse. So kann C auch ein nur
  über ICS-Kategorie erkanntes Lehrendenereignis verwerfen, statt es als allgemeinen Termin abzulegen.
- **C-Schnittstellenkorrektur, ausdrücklich vom Orchestrator freigegeben:** Der erste
  identische Zweitlauf änderte ausschließlich die mtime bytegleicher C-Termindateien.
  `termine.speicher.schreibe` vergleicht deshalb die endgültigen kanonisierten JSON-Bytes
  für State und Nutzdatei und schreibt nur Abweichendes. Vor jedem möglichen No-op wirken
  Modell-, Secret-, Pfad-, Symlink- und Namensprüfungen. Lokale Änderungen und fehlende
  Nutzdateien werden weiterhin repariert; State bleibt vor Data. A und öffentliche C-Signaturen
  bleiben unverändert. Gegenproben stehen in `tests/termine/test_speicher.py`.
- Die Architektur-Gegenproben verwenden nach der vorgesehenen Paketumstellung
  `quellen/panda/__init__.py`. Der frühere CLI-Stublauf prüft jetzt einen kontrollierten
  Loginfehler ohne echten Netzwerkzugriff. `testserver.py` bleibt unverändert.

Die folgenden Tests bilden jede Zeile aus §7 ab. Alle Pfade beginnen bei `tests/`;
die Prüfung läuft offline gegen den produktiven PolicyClient und den vorhandenen Loopback-Server.
Ohne genanntes Verzeichnis liegen die Testdateien unter `tests/quellen/panda/`.

| Zeile aus §7 | Konkreter Nachweis |
|---|---|
| D38 / vier Rollenfälle | `quellen/panda/test_rolle.py`; `test_lauf_panda.py::test_vier_kurse_positive_rolle_und_kein_lehrenden_exitfehler`, `::test_bearbeiten_schalter_nach_rolle_ueberspringt`, `::test_ics_lehrendenkurs_auch_ohne_monatsmetadaten_nirgends_exportieren` |
| D53 / verborgene Dashboard-Kurse | `test_kursliste.py::test_paging_auch_dashboard_verborge_kurse`; E2E prüft, dass `all` nie gesendet wird |
| S2 / Präferenzen | `test_ankuendigungen.py::test_praeferenz_vor_erstem_p6`, `::test_fehlgeschlagene_praeferenz_niemals_als_vorpruefung_wiederverwenden`, `::test_unbekannte_praeferenzstruktur_stoppt_vor_forum` |
| News-Paging / Nicht-News | `test_ankuendigungen.py::test_news_paging_drei_diskussionen_anhaenge_und_batch`, `::test_nicht_news_nur_metadaten_und_praeferenz_einmal_pro_lauf` |
| D42 / Quiz | `test_sperren.py::test_quiz_workshop_nur_metadaten_und_keine_lang_requests`; `test_lauf_panda.py::test_d40_bewertung_feedback_eigene_datei_review_bewahren_und_aktualisieren` |
| N-27 / Workshop | `test_sperren.py::test_quiz_workshop_nur_metadaten_und_keine_lang_requests` |
| D39/D43/D47 / strenges A1 | `test_rolle.py::test_positive_rolle_und_strenges_a1`; `test_assign.py::test_assign_eigene_dateien_und_daten`; `test_sperren.py::test_kein_assign_bei_widerspruch_der_zwei_a1_quellen` |
| D40 / Erhalt und Update | `test_lauf_panda.py::test_d40_bewertung_feedback_eigene_datei_review_bewahren_und_aktualisieren` |
| O13 / eigene Abgabe und unbekannte Struktur | `test_assign.py`; `test_aktivitaeten.py::test_redigierte_aktivitaetsfixtures_produktiv_parsen` |
| D33 / Abgabeordner nur einmal | `test_schreiben.py::test_schreiben_stabile_ids_labels_und_idempotenz` |
| D35 / Passwortablauf und Warnung | `test_sitzung.py::test_p2_abbruch_ohne_folgerequest`, `::test_p2_warnung_geht_weiter` |
| N-18 / kein zweites P2 | `test_sitzung.py::test_login_einmal_und_secrets`, `::test_login_timeout_kein_retry`, `::test_p2_abbruch_ohne_folgerequest` |
| O10 / unbekanntes Formular | `test_sitzung.py::test_unbekanntes_login_feld_stoppt_vor_p2` |
| Kein `lang` | `test_sperren.py::test_quiz_workshop_nur_metadaten_und_keine_lang_requests` (Kurs und Aufgabe); `test_aktivitaeten.py::test_youtube_im_label_und_keine_lang_links` |
| H1/S4 / Lesefehler, Sitzung, Listenabbruch | `test_lauf_panda.py::test_fehlgeschlagene_seite_kurs_unveraendert`; `test_sitzung.py::test_ajax_sitzungsverlust`, `::test_sitzung_verloren_redirect_nicht_verfolgt`; `test_sperren.py::test_kursliste_abbruch_keine_stille_vollstaendigkeit` |
| Struktur / stabile ID | `test_struktur.py`; `test_schreiben.py::test_schreiben_stabile_ids_labels_und_idempotenz` (Umbenennung, Reihenfolge, Erhalt und verschobene Medien-Statepfade) |
| Aktivitätsseiten und Medien | `test_aktivitaeten.py` (200/303, Ordner-Unterpfade, Bild, ViMP und YouTube); `test_assign.py` |
| Produktive P7/V1/Y-Herkunft und Δ0 | `test_aktivitaeten.py::test_seiten_und_medienherkunft`, `::test_youtube_im_label_und_keine_lang_links`; `netz/test_client.py` |
| E-Abschluss und bestätigte Dateien | `test_lauf_panda.py::test_vier_kurse_positive_rolle_und_kein_lehrenden_exitfehler`, `::test_kodierfehler_nur_betroffener_kurs` |
| D49/C-8 / vier Aufgabenzustände | `test_termine_roh.py::test_vier_assignment_zustaende_und_zweistufiges_c_gate` |
| C-Kalenderkette / zweistufige Übergabe / ∅ | `test_sitzung.py::test_kalender_nur_redirect_exporttoken_nicht_zurueckgegeben`; `test_termine_roh.py`; `test_lauf_panda.py::test_einfacher_lauf_produktives_ce_und_integritaet` |
| S3 / Secrets und kanonische Links | `test_lauf_panda.py::test_secrets_aus_allem_ausgegebenen_entfernt`; `ausgabe/test_markdown.py`; `test_sitzung.py::test_unbekanntes_exporttoken_stoppt_vor_p10` |
| Semester / laufender Langzeitkurs | `test_semester.py::test_prioritaet_override_kuerzel_startdatum`; vier Kurse im E2E mit `state.kurse.inprogress` |
| D46 / technische Zustände ohne verbotene Handlung | Einzel-/Gruppen-Assignment in `test_assign.py`; Request-Negativliste in `test_sperren.py`; Client-Cookie-/Präferenzgrenzen in `netz/test_client.py` |
| Policy-IDs im regulären Lauf | `test_lauf_panda.py::test_einfacher_lauf_produktives_ce_und_integritaet` |

Zusätzlich sichern `test_lauf_panda.py::test_zweiter_lauf_kein_byte_und_keine_mtime_geaendert`
und die C-Speicherregression die Idempotenz. Fixture-Manifest, Größen, Script-Reduktion und
Hook-Muster prüft `test_fixtures_sauber.py`; Namen, Eigenname und Original-IDs werden vor
dem Freeze lokal gegen die vollständige gemeinsame Map/Denylist geprüft.

### Reviewkorrekturen APB-R1–R6

Das unabhängige Erstreview `b1a04daf` war nicht mergebar. Alle fünf Medium-Befunde
wurden auf dem gebundenen Originalstand zuerst rot reproduziert und gezielt korrigiert:

| Befund | Korrektur / Gegenprobe |
|---|---|
| APB-R1 | Nach sämtlichen Ordnerbewegungen wird jeder Ausgabepfad vor Lesen oder No-op erneut durch die Ablage geprüft. Ein übernommener bytegleicher externer Symlink wird vor dem Lesen abgelehnt; normale Bewegung und unveränderter Dateiinhalt bleiben erlaubt. `test_review_regressionen.py::test_r1_verschobene_ausgabe_vor_noop_erneut_pruefen` |
| APB-R2 | Nullable fehlende Präferenzen bleiben fehlend: Experimental-UI aus, Displaymodus nach dem belegten Site-Default aus Policy §3.2. Explizite Experimental-UI bzw. Displaymodus `4` sperren P6 weiter; keine Präferenzsetter. `::test_r2_fehlende_praeferenzen_im_vollpfad` |
| APB-R3 | Bereits aus P4 gelesene Beschreibungen aller Aktivitäten stehen mit Aktivitätsüberschrift in den Abschnittsanweisungen. Ihre Medien gehören in den Aktivitätsordner, Label-Medien weiter in den Abschnitt. P5-Detailanweisungen bleiben unabhängig erhalten, auch nach einer Bewertung; Quiz-/Review-Seiten bleiben gesperrt. `::test_r3_p4_beschreibungen_aller_aktivitaeten_ohne_detailverlust` |
| APB-R4 | Ein zulässiges YouTube-Einzelvideo hinter P5-URL-Redirect erhält einen Medienauftrag mit P5-Herkunft. Externe Nichtvideos und reine Playlistseiten bleiben nur Linkdaten. Ein explizites `watch?v=…&list=…` bleibt nach bestehendem E-Vertrag ein kanonisiertes Einzelvideo mit `noplaylist=True`. `::test_r4_url_redirect_videoauftrag_oder_nur_linkdaten`, `::test_r4_youtube_redirect_mit_produktivem_e_exportiert_video` |
| APB-R5 | E aktualisiert den persistierten Bestand und seine Pfadindizes zwischen Batches; die laufende Video-/Kopierqueue bleibt erhalten. Teile und YouTube-Spuren werden nach einer Bewegung eindeutig über gespeichertes Ziel **und** Quellidentität wiedergefunden. Bestehende opake Teilkeys bleiben erhalten; Format-, Validator-, Hash-, Pfad- und Secretprüfungen gelten weiter. `::test_r5_zweiter_kurs_bewegt_nach_erstem_e_aufruf_keine_neuladung`, `::test_r5_youtube_spuren_nach_encoderfehler_und_kursbewegung_erhalten`; E-Guardfälle in `medien/test_download.py::test_bewegter_teil_bleibt_eindeutig_ressourcengebunden_und_geprueft` |

R5 erweitert den vom Orchestrator ausdrücklich freigegebenen Scope eng auf
`medien/sync.py` und den privaten Teil-Lookup in `medien/download.py`, auch für
YouTube-Spuren nach Encoderfehler. Öffentliche B/C/E-Signaturen, Stateformat, A und
D bleiben unverändert. Die produktiven Mehrlaufproben bewegen den zweiten Kurs erst
nach dem ersten E-Aufruf und prüfen Inhalte, Pfade, State, Teil-Cleanup, Queue sowie
getrennte Request-, gelesene Body- und Kodierzähler. Bestehender unveränderter Bestand
behält Bytes und mtime; ein normaler unveränderter Kontrolllauf kodiert nicht erneut.

Der unabhängige Re-Review bestätigte R1–R5 und fand APB-R6: Nach A→B-Bewegung
konnte ein neuer Auftrag an A den weiterhin B gehörenden Standardschlüssel übernehmen
oder dessen Teil löschen. Der private Lookup lehnt nun einen anderweitig zielgebundenen
Fallback vor Netzwerkzugriff ab. Normale Quellenwechsel am gleichen Ziel bleiben erlaubt.
`medien/test_download.py::test_teilfallback_bewahrt_verschobenen_fremden_bestand` prüft
beide Quellvarianten, Δ0 bei Ablehnung, unveränderte Teile/State/Nutzdatei und anschließend
erfolgreiche Wiederaufnahme an B; die dritte Variante prüft den legitimen Quellenwechsel.
Keine API-, Schema- oder Konfigurationsänderung; eng vom Orchestrator autorisiert.
