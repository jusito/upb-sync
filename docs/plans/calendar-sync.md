# Plan calendar-sync: Termine der Ablage in einen CalDAV-Kalender spiegeln

Status: Entwurf 2026-11-04, Freigabe von Spec und Plan nach D71; Intent-Nachtrag vom Nutzer freigegeben 2026-11-04
(D111) · Spec-Paket: [calendar-sync-spec](calendar-sync-spec.md) · Grundlage: [intent.md](../intent.md) (Nachtrag
Kalender), [decisions.md](../decisions.md) D57, D58–D63 (Kodierdienst als Vorbild), D68, D75, D84, D89, D96–D100
D109–D112, D114, D115 und D117 (Nutzerentscheidungen dieses Pakets), D101–D108, D113 und D116 (Ausformungen dieses Plans), [spec.md](../spec.md) §2, §4.1–§4.3, §5.1, §5.3, §5.5 (neu), §6, §7,
[request-policy.md](../request-policy.md) §1, §2.7 (neu) · setzt [english-contracts](english-contracts.md)
(Paket 2b), [ops-diagnostics](ops-diagnostics.md) (Paket 3) und [readability](readability.md) (Paket 4) voraus.

**Namensstand:** Alle Namen in diesem Plan sind die Namen **nach Paket 4**: `state/events/<key>.json` mit
`{"version": 2, "events": [...]}`, Felder und Werte nach readability §3.5, Termin-IDs nach §3.6, Inventarschlüssel
`course-<id>`, `general-<sem>`, `timetable-<sem>`, Manifest nach readability §4, Sperre `state/.storage.lock`,
Log-Felder und Fehlercodes nach english-contracts §3.5–§3.8. Die Umsetzung beginnt erst, wenn Paket 4 auf `main`
ist; vorher gibt es diese Namen im Code nicht.

## 1. Ziel und Annahmen

**Ziel (D96–D100):** Ein eigener, dauerhaft laufender Compose-Dienst `calendar-sync` hält genau einen Kalender auf
dem DAV-Server des Nutzers (Radicale) deckungsgleich mit den Terminen der Ablage. Dazu gehören PANDA-Fristen und
-Termine, Semester- und Vorlesungszeiten, An- und Abmeldefristen, der PAUL-Stundenplan und die PAUL-Prüfungen. Der
Kalender gehört ganz panda: Was nicht aus der Ablage stammt oder dort nicht mehr steht, löscht der Dienst. Löschen
darf er nur, wenn der Sync den Bestand vollständig gelesen hat (§7). Der Sync bleibt unverändert schnell und
erfährt vom Kalender nichts.

**Nicht in diesem Paket:**

- webcal/ICS-Datei in der Ablage (Intent nennt sie als Alternative; der Nutzer hat CalDAV gewählt);
- Erinnerungen (`VALARM`), Farben je Termin (`COLOR`), Freigabe des Kalenders an das Hauptkonto des Nutzers (macht
  der Operator in Radicale, README-Hinweis in Schritt 10);
- Rückschreiben vom Kalender in die Ablage, Lesen anderer Kalender, `PROPPATCH`;
- Zeitplan des Syncs (AP G) und Löschen in `data/` (AP G);
- `events.md` für `general/` (D91).

**Beobachtung** (Code und Doku auf `main` 0dd6690, gelesen 2026-11-04, ohne `.env`, Logs oder Ablage):

- B1 `events/store.py` schreibt jeden Terminbestand zuerst nach `state/termine/<key>.json` (nach Paket 4
  `state/events/<key>.json`), dann bytegleich nach `data/…/events.json`; `read` liest maßgeblich die State-Kopie.
  Beide gehen durch die Secretprüfung und `links.canonical` (Z. 36–50).
- B2 `events/merge.py` entfernt einen Termin aus dem Bestand nur, wenn **alle** seine Teilquellen ihr Intervall in
  diesem Lauf vollständig gelesen haben (`covers`, Z. 29–33); sonst bleibt er (`kept_ids`). Der Bestand ist damit
  schon das Ergebnis der Vollständigkeitsregel aus spec §5.1/§5.3.
- B3 `merge` lehnt doppelte IDs in einem Bestand ab (Z. 22–24). IDs sind nur je Bestand garantiert eindeutig.
- B4 `cli.py` vermerkt jeden regulären, nicht trockenen Lauf mit `time` und `exit_code` in `state.json` `runs`
  (höchstens 100, `storage/state.py:240–243`); abgebrochene Läufe nicht (D72). Die Quelle steht nicht darin.
- B5 Löschen ganzer Bestände gibt es noch nicht (AP G, readability B10). Ein Bestand verschwindet heute nur bei
  verlorenem `state/` oder durch Eingriff von Hand.
- B6 `net/client.py`: kein Cookie-Jar auf der Platte, keine automatischen Redirects, `retries=0`,
  `trust_env=False` (`net/transport.py`). Regeln in `net/rules.py` sind statisch mit festen Hosts.
- B7 `secret/credentials.py` `load_operator_env` liest aus der eingebundenen `.env` nur die zwei IMT-Zeilen in
  strenger Doublequote-Grammatik und trägt beide Werte ins `SecretRegister` ein (`MIN_LENGTH` 4).
- B8 `tests/helpers/testserver.py`: lokaler Server, Testtransport schreibt `https://<host>` auf
  `http://127.0.0.1:<port>` um und zählt Requests (Δ0).
- B9 Öffentliche Normen (abgerufen 2026-11-04):
  [RFC 6764](https://www.rfc-editor.org/rfc/rfc6764.html) §5–§6: Bootstrapping über `/.well-known/caldav`, dann
  PROPFIND nach `DAV:current-user-principal`, dann nach den Home-Collections; „Clients MUST handle HTTP redirects
  on the ".well-known" URI“. [RFC 5397](https://www.rfc-editor.org/rfc/rfc5397.html): `current-user-principal`
  enthält bei fehlender Anmeldung `DAV:unauthenticated`. [RFC 4791](https://www.rfc-editor.org/rfc/rfc4791.html)
  §4.1: kein `METHOD` in Kalenderobjekten, UID eindeutig je Kalender; §5.3.1: MKCALENDAR nur, wenn an der URL
  nichts existiert; §5.3.2: Anlegen mit `If-None-Match: *`; §5.3.4: Server liefern auf PUT nur dann einen starken
  `ETag`, wenn sie die Daten unverändert gespeichert haben; §6.2.1 `calendar-home-set`; §8.2: Server MÜSSEN ETags
  unterstützen. [RFC 5545](https://www.rfc-editor.org/rfc/rfc5545.html) §3.3.5: eine doppelte Ortszeit meint das
  erste Auftreten, für jede `TZID` ist eine `VTIMEZONE` Pflicht; §3.6.1: `DTEND` ist exklusiv, `DTSTART` als DATE
  ohne `DTEND` dauert einen Tag, als DATE-TIME ohne `DTEND` endet es im selben Zeitpunkt; §3.8.7.2: ohne `METHOD`
  entspricht `DTSTAMP` der letzten Änderung im Kalenderspeicher. [Compose: secrets](https://docs.docker.com/reference/compose-file/secrets/):
  `file` bindet den Dateiinhalt ein; ob `environment` Werte aus `.env` liest, sagt die Seite nicht.

**Vermutung** (Klärung im Live-Check, spec §9 O21):

- V1 Radicale unterstützt PROPFIND mit `Depth: 1` auf Kalendern mit `getetag`, MKCALENDAR und die Anmeldung per
  HTTP Basic; `/` oder `/.well-known/caldav` liefert `current-user-principal`.
- V2 Radicale gibt auf PUT einen `ETag` zurück. Wenn nicht, trägt der nächste Abgleich ihn nach (§6.4).
- V3 Der Nutzer erreicht seinen Radicale über einen DNS-Namen mit öffentlich gültigem TLS-Zertifikat, etwa über
  einen Reverse-Proxy. Der Nutzer hat nur `https` entschieden (D109).
- V4 `state/` liegt für Sync und Dienst auf demselben lokalen Dateisystem (wie Medien-zweistufig V3); nur dann
  wirkt die Ablagesperre.

## 2. Zuschnitt (Dienst)

**Entscheidung (D100, D101):** eigener Compose-Dienst `calendar-sync` aus demselben Image, Einstieg `calendar-sync`,
`restart: unless-stopped`, nach dem Muster des Kodierdienstes (D59).

| Variante | Ergebnis |
|---|---|
| Schritt am Ende jedes Syncs | verworfen: Der Sync bekäme Netz zu einem weiteren Host und die DAV-Zugangsdaten. Ein langsamer oder fehlender DAV-Server würde Exit-Code und Dauer des Syncs bestimmen. Die Ablage wäre nicht mehr consumer-unabhängig. |
| One-shot-Job nach dem Sync | verworfen: Er braucht einen Auslöser von außen (AP G ist offen), und ein Fehler wird erst beim nächsten Sync wiederholt. |
| **Dauerhafter Dienst** | gewählt: eigene Zugangsdaten, eigener Regelsatz der Policy, eigene Logdatei. Ein Ausfall blockiert den Sync nicht, Wiederholungen laufen von selbst. Entspricht der Vermutung des Nutzers („eigener Service könnte es rebouster und einfacher machen“, D100). |

**Was der Dienst liest:** nur `state/state.json` (Abschnitte `manifest.courses`, `manifest.activities`, `runs`) und
die Terminbestände `state/events/<key>.json`. Er liest **nicht** `data/…/events.json` und bindet `data/` nicht ein.

**Begründete Abweichung vom Vorschlag „liest `events.json` aus der Ablage“:**

1. Die State-Kopie ist maßgeblich und bytegleich mit der Ablagekopie (B1); Schema und Version sind dieselben.
2. `data/` wird per Syncthing auf Geräte verteilt und kann dort verändert werden. Erst der nächste Sync setzt die
   Datei zurück (Garantie 4). Eine Löschung im Kalender, die auf einer veränderten Gerätekopie beruht, widerspräche
   „die Quellen gewinnen“.
3. Bestände unter `state/events/` sind über die Quell-ID geschlüsselt (`course-<id>`). `data/`-Pfade wechseln bei
   Umbenennungen (D83); der Dienst müsste sie erst über das Manifest auflösen.
4. Die Consumer-Unabhängigkeit bleibt: `state/` gehört zur Ablage (spec §4), der Dienst schreibt dort nur seinen
   eigenen Dienststand. Weder Sync noch Ablage hängen vom Kalender ab.

**Was der Dienst schreibt:** nur `state/calendar-sync.json` (Dienststand, §8), `state/.calendar-sync.lock` und
`logs/calendar-<UTC>.log`. Nie `state.json`, `data/` oder `submissions/`.

**Netz:** Der Dienst sendet nur Requests nach request-policy §2.7 (K1–K5) an den konfigurierten DAV-Host. Sein
Policy-Client kennt keine andere Regel; der Policy-Client des Syncs kennt K1–K5 nicht (disjunkte Regelsätze,
§9). Requests an PANDA, PAUL, ViMP, Uni-Web oder YouTube sind damit für den Dienst ausgeschlossen, und der Sync
sendet nie an den DAV-Host.

**Dateien und Struktur:**

```
src/panda_sync/calendar/__init__.py   neu, leer
src/panda_sync/calendar/config.py     DAV_SERVER, DAV_USER prüfen; Ursprung und Startpfad
src/panda_sync/calendar/snapshot.py   Schnappschuss unter der Ablagesperre lesen (§8), Digest
src/panda_sync/calendar/ical.py       Termin → VEVENT, VTIMEZONE, Escaping, Faltung, Inhalts-Hash (§5)
src/panda_sync/calendar/dav.py        Discovery, Kalender anlegen/übernehmen, Liste, PUT, DELETE, XML (§4, §6)
src/panda_sync/calendar/reconcile.py  reiner Abgleichsplan aus Soll, Liste und Dienststand (§6, §7)
src/panda_sync/calendar/service.py    Schleife, Signale, Backoff; main() für calendar-sync (§10)
src/panda_sync/secret/credentials.py  §3a: load_env_credentials (IMT, Format env) statt load_operator_env
src/panda_sync/env_checks.py          §3b: je Variable eine Prüffunktion, geteilt von validate-env und den Diensten
scripts/runtime/validate_env.py       §3b: Einstieg validate-env
src/panda_sync/net/rules.py           dav_rules(origin, home): K1–K5 zur Laufzeit gebaut
src/panda_sync/net/policy.py, client.py   Regelsatz je Client; Methoden PROPFIND, MKCALENDAR; Header-Liste K
src/panda_sync/storage/lock.py, state.py  Dienstsperre; Schema calendar-sync.json mit Allowlist; runs[].scope (§7)
src/panda_sync/cli.py                 runs[].scope beim Laufvermerk (§7)
src/panda_sync/output/errors.py, log.py   neue Codes und Werte (§11)
pyproject.toml                        [project.scripts] calendar-sync = "panda_sync.calendar.service:main"
compose.yaml, compose.bind.yaml, template.env, README.md   §3a, §3b, §12
```

**Architekturregeln** (Test `test_architecture.py`): `calendar/` importiert weder `sources/`, `media/`, `deadlines/`
noch den IMT-Lader; `sources/`, `media/` und `cli.py` importieren `calendar/` nicht. Schreiben nur über `storage/`
und `output/log.py` (wie bisher). Keine neue Abhängigkeit: iCalendar wird von Hand serialisiert (§5), XML mit der
Standardbibliothek gelesen (§6.5).

## 3. Konfiguration und Secrets

**Nutzerentscheidung (D96):** `DAV_SERVER=`, `DAV_USER=panda-sync`, `DAV_PASSWORD=` in der `.env`. Weg in den
Container nach D114 (§3a): nur `calendar-sync` bekommt die drei Werte, einzeln über `environment:`.

| Name | Weg in den Container | Secret | Regel |
|---|---|---|---|
| `DAV_SERVER` | `environment:` (`${DAV_SERVER:-}`) | nein | leer zusammen mit `DAV_USER` und `DAV_PASSWORD` = Dienst aus (unten). Sonst `https://<dns-name>[:<port>][/<pfad>/]`: nur `https`, DNS-Name (keine IP, kein `localhost`), Port 1–65535 (Standard 443), keine Zugangsdaten, keine Query, kein Fragment, Pfad normalisiert ohne `..` und `//`; ein fehlendes `/` am Ende wird ergänzt. Der Host darf kein Host aus request-policy §2.1–§2.6 sein und nicht auf `uni-paderborn.de`, `upb.de`, `youtube.com`, `youtu.be` oder `googlevideo.com` enden. |
| `DAV_USER` | `environment:` (`${DAV_USER:-}`) | nein | 1–128 Zeichen aus `[A-Za-z0-9._@-]`. Kein Secret: Der Name ist ein Dienstkonto, steht schon im Pfad des Servers und wäre als Registerwert bei `panda-sync` ein Dauertreffer in jeder Logzeile. |
| `DAV_PASSWORD` | `environment:` (`${DAV_PASSWORD:-}`), nur `calendar-sync` | ja | in der `.env` in der Grammatik wie `IMT_PASS` (spec §6); nicht leer, keine Steuerzeichen, mindestens `MIN_LENGTH` des Registers. Der Dienst liest den Wert einmal, trägt ihn und den Basic-Header-Wert ins `SecretRegister` ein und entfernt ihn danach aus `os.environ`. |

- **Wie D57, D112 und D114:** Nur der Operator pflegt die `.env`; Agenten lesen sie nicht. `DAV_PASSWORD` steht im
  Environment von `calendar-sync` (sichtbar für Docker-Berechtigte, vom Nutzer akzeptiert), aber nie in
  Argumenten, Image, Buildkontext, Logs, `state/` oder Ablage. Kein `env_file`, kein Mount der ganzen `.env`.
- **Dienst aus (D115):** Nutzer: „Missing=disabled, set but incomplete= error“. Haben `DAV_SERVER`, `DAV_USER`
  und `DAV_PASSWORD` alle keinen Wert (leer und fehlend gelten gleich, weil `${VAR:-}` beides als leer übergibt),
  ist der Kalender aus. Der Dienst öffnet dann kein Log, sendet nichts, schreibt eine Zeile `calendar_disabled` auf
  stderr und wartet untätig bis zum Signal (Exit 0); Begründung in §3b. So bleibt `docker compose up -d` für
  Deployments ohne Kalender grün. `template.env` liefert alle drei leer, also ist der Dienst standardmäßig aus.
  Ist mindestens einer gesetzt, sind alle drei Pflicht.
- **Ungültig:** Ist mindestens ein `DAV_*` gesetzt, stoppen ein fehlender Wert, ein ungültiges `DAV_SERVER`, ein
  ungültiges `DAV_USER` oder ein zu kurzes `DAV_PASSWORD` bzw. eines mit Steuerzeichen das Projekt schon in
  `validate-env` (§3b). Der Dienst prüft dieselben Regeln beim
  Start erneut, dazu Verzeichnisse und Argumente: jeder Fehler → Exit 4 vor dem Log, nur stderr, ohne Wert
  (`dav_config_invalid` bzw. `credentials_missing`, `secret_too_short`). `restart: unless-stopped` zeigt das als
  `Restarting` (Medien-zweistufig B10).

## 3a. Zugangsdaten als Umgebungsvariablen (D112, D113, D114; ändert D57)

**Nutzerentscheidungen:**

- D112, in dieser Reihenfolge: „Eine .env, jeder Dienst holt sich über environment nur die für ihn relevanten
  Einträge. Kein env_file: .env import ohne explizite Freigabe“; auf den Vorschlag eines Ordners `secrets/`: „ah,
  scheint mir nicht notwendig. .env reicht“; auf die Erklärung von Variante A (Compose-Secrets je Wert): „ah ok das
  hört sich gut an. Gerne so!“
- D114 (nach Befund F1 der Review-Runde 1): „Plain env vars (Recommended)“. Das ersetzt Variante A. Der Grundsatz aus
  D112 bleibt: eine `.env`, jeder Dienst nur seine Einträge, kein `env_file`.

**Warum nicht Variante A** (Probe des Root am 2026-11-04, Compose v5.6.1 gegen den Host-Daemon, D113): Ein Secret
mit `environment`-Quelle scheitert in einem Dienst mit `read_only: true` mit „`file` is the sole supported option“.
Ohne `read_only` kam ein Wert mit `$` und `"` unverändert an, und eine nicht gesetzte Variable ließ den Lauf mit
„is not set“ scheitern. `read_only` aufzugeben stand nicht zur Wahl.

**Zuschnitt (D113):** eigener erster Schritt dieses Plans (§14 Schritt 1), keine Vorbedingung in einem eigenen
Paket. Gründe:

1. Der Kalenderdienst baut darauf auf. Sein Passwort soll von Anfang an diesen Weg nehmen, nicht erst über den
   Mount der ganzen `.env`.
2. Falls Compose Sonderzeichen nicht bytegenau überträgt, entscheidet der Nutzer über den Rückfall (D57). Diese
   Entscheidung muss vor dem DAV-Zugang fallen. Als Gate am Anfang desselben Pakets kostet sie keinen eigenen
   Spec-, Plan- und Review-Zyklus.
3. Der Schritt hängt nicht von Paket 4 ab. Will der Root ihn früher, kann er ihn unverändert als eigenes Paket
   vorziehen; dann gehört `validate-env` (§3b) mit hinein.

**Vertrag** (Volltext spec §6, Bullet „Zugangsdaten als Umgebungsvariablen“):

| Dienst | Variablen über `environment:` (Ausdruck nach der Regel unter der Tabelle) |
|---|---|
| `validate-env` | alle aus §3b |
| `initialize-storage` | keine; `SYNC_UID`/`SYNC_GID` nur als Argumente wie bisher |
| `sync` | `IMT_USER`, `IMT_PASS`, `PANDA_SOURCE`, `PANDA_COURSE`, `PANDA_DRY_RUN`, `PANDA_VIDEO_MAX_MIB`, `SYNC_UID`, `SYNC_GID`, die zwei alten Auswahlvariablen aus D77 (Namen: english-contracts §3.1, bis D88), fest `PANDA_CREDENTIALS_FORMAT: env` |
| `encode-videos` | `PANDA_VIDEO_MAX_MIB`, `VIDEO_PRESET`, `VIDEO_THREADS` (unverändert, mit ihren Standards) |
| `calendar-sync` | `DAV_SERVER`, `DAV_USER`, `DAV_PASSWORD` |

- **Ausdruck je Variable:** Wer heute einen Compose-Standard hat, behält ihn (`${PANDA_DRY_RUN:-false}`, `${PANDA_VIDEO_MAX_MIB:-2048}`, `${SYNC_UID:-1000}`, `${SYNC_GID:-1000}`, mit Paket 3 `${VIDEO_PRESET:-veryslow}` und `${VIDEO_THREADS:-auto}`); nur Variablen ohne heutigen Standard stehen als `${VAR:-}` (`IMT_*`, `DAV_*`, `PANDA_SOURCE`, `PANDA_COURSE`, die zwei alten Auswahlvariablen aus D77). `validate-env` bekommt jede Variable mit demselben Ausdruck wie der Dienst, der sie nutzt, und prüft so genau den Wert, den der Dienst erhält. Grund: `panda-start`,
  `encode-videos` und der Kodierer lehnen leere Werte für diese Variablen ab (`start_sync.py`, `encoding_service.py`,
  `video.py`); mit Standard bleibt ihr Verhalten und die `.env` des Operators unverändert, und kein Code dort
  ändert sich. Compose bricht in keinem Fall ab, weil jeder Ausdruck einen Ersatzwert hat.
- Das Secret `uni_credentials` (Mount von `./.env`) entfällt, ebenso der Top-Level-Abschnitt `secrets:`.
  `PANDA_CREDENTIALS_FORMAT=env` ersetzt `operator-env` ohne Übergang (D68). `file` mit `PANDA_CREDENTIALS_FILE` für
  den direkten CLI-Aufruf bleibt.
- **Lader** `load_env_credentials(environ)`: liest `IMT_USER` und `IMT_PASS`; leer, `\r`, `\n` und andere
  Steuerzeichen (Unicode-Kategorie Cc sowie U+0085, U+2028, U+2029) sind ungültig → `credentials_missing`, ohne
  Wert. Beide Werte gehen wie bisher ins Register, danach werden sie aus `os.environ` entfernt. `/proc/<pid>/environ`
  behält sie trotzdem (akzeptiert, D114); entfernt wird gegen versehentliches Vererben. `load_operator_env` und seine
  Escape-Auswertung entfallen.
- **Unterprozesse:** `ffmpeg` startet weiter nur mit `PATH` (`net/subprocesses.py`), `yt-dlp` läuft im Prozess ohne
  Unterprozess. `panda-live-check` gibt seinem Kindlauf die Umgebung bewusst weiter, weil der Kindlauf die
  Zugangsdaten braucht; er selbst liest sie nicht.
- **Keine Werte in Ausgaben (Pflicht aus D114):** Kein Code loggt oder schreibt einen Wert aus der Umgebung. Der
  Kalenderdienst loggt `host=dav` statt des Hosts aus `DAV_SERVER` und speichert nur den SHA-256 der Kalender-URL
  (§8). Nachweis: CS19.
- **Grammatik der `.env`:** unverändert für den Operator (doppelte Anführungszeichen, `\\`, `\"`, `$$`). Sie gilt
  jetzt als Eingabe für Compose. Ob Compose sie über `${IMT_PASS:-}` bzw. `${DAV_PASSWORD:-}` genau so auflöst wie der bisherige Lader, belegt die
  Abnahme unten. Erst danach darf `template.env` die Grammatik weiter so erklären.
- **Umstieg für den Operator:** Die `.env` bleibt gleich, nur `compose.yaml` ändert sich; wirksam mit
  `git pull` und `docker compose up -d`. Geprüft am 2026-11-04 (nur Volumes gelesen, keine Werte):
  `/workspace/panda/compose.override.yaml` des Nutzers entspricht `compose.bind.yaml` und setzt nur Volumes für
  `sync` und `encode-videos`. Von D114 ist es **nicht betroffen**. Für den Kalenderdienst fehlt dort aber ein Block
  `calendar-sync` mit `logs` und `state`; ohne ihn arbeitet der Dienst auf leeren benannten Volumes und wartet nach
  KH1. Der Operator ergänzt den Block wie in `compose.bind.yaml` (§12). Ein Override, das `uni_credentials`,
  `secrets` oder `PANDA_CREDENTIALS_FORMAT` setzt, muss diese Einträge entfernen.
- **Kein Übergang:** Kein Lesepfad für das alte Format (D68). Ein altes Image mit neuer Compose-Datei kennt `env`
  nicht, ein neues Image mit alter Compose-Datei kennt `operator-env` nicht; beide enden mit Exit 4 vor Requests.

**Docker-Abnahme als Gate** (durch den Root, also einen Subagenten; synthetische `.env` in einem Wegwerfverzeichnis,
kein Uni-Verkehr). Die Ausgabe nennt nur „gleich“ bzw. „verschieden“, Trefferzahlen und Exit-Codes, nie Werte:

1. `IMT_PASS` und `DAV_PASSWORD` mit synthetischen Werten in der heutigen Grammatik, die `$$`, `\"`, `\\`, `#`,
   `'`, Leerzeichen, `=` und einen Umlaut enthalten; `IMT_USER` mit einem einfachen Wert.
2. Erwartete Bytes = Ergebnis des bisherigen `load_operator_env` auf dieser Datei (vor dessen Entfernen im selben
   Schritt als Testorakel festgehalten).
3. Im Container `sync` bzw. `calendar-sync` ein Python-Einzeiler, der nur vergleicht, ob der SHA-256 von
   `os.environ["IMT_PASS"]` bzw. `os.environ["DAV_PASSWORD"]` (UTF-8) dem Hash der erwarteten Bytes gleicht.
4. Beide Dienste laufen mit `read_only: true`.
5. `.env` ohne jede `DAV_*`-Zeile: `docker compose config --quiet` und `docker compose up -d` brechen nicht ab;
   `validate-env` meldet den Kalender als aus, `sync` und `encode-videos` starten normal.
6. Kein Dienst hat `env_file`, einen Mount von `./.env` oder `secrets` (`docker compose config` strukturiert
   geprüft).
7. `validate-env` mit leerem `IMT_PASS` bzw. `DAV_SERVER=http://…`: Exit 4, eine Zeile nennt die Variable, kein
   abhängiger Dienst startet; der synthetische Wert steht nicht in der Ausgabe (Trefferzahl 0).

Scheitert 3, 4 oder 5, endet der Schritt ohne Merge. Der Root legt dem Nutzer den Rückfall vor: weiter den Mount der
ganzen `.env` nach D57, für das DAV-Passwort dann mit derselben Lade-Grammatik.

## 3b. Prüfung der `.env` vor dem Start: `validate-env` (D115, D116)

**Nutzerentscheidung (D115):** „Schau mal in /workspace/fox dafür, validate-env ist ein gutes Muster dafür.“
**Auslegung des Root** (kein Zitat): Fehlende oder ungültige Einträge stoppen das Projekt in `validate-env` mit einer
Meldung, die die Variable nennt. Geprüft werden Syntax und Vorhandensein, nicht die Erreichbarkeit.

**Vorbild fox** (gelesen 2026-11-04, nur lesend): ein eigener Dienst `validate-env` aus einem eigenen Alpine-Image,
`env_file: .env`, eine Prüfdatei je Variable unter `src/*.sh` mit Hilfsfunktionen (`pass`, `warn`, `error`,
`is_empty`), ein `entrypoint.sh`, das alle Prüfungen ausführt und die Fehler am Ende zusammenfasst; die anderen
Dienste hängen mit `condition: service_completed_successfully` davon ab.

**Abweichungen für panda (D116):**

| fox | panda | Grund |
|---|---|---|
| `env_file: .env` | jede Variable einzeln über `environment:`, mit demselben Ausdruck wie im nutzenden Dienst (§3a) | Nutzerregel „Kein env_file“ (D112); jeder Ausdruck hat einen Ersatzwert, also bricht Compose nie an einer fehlenden Variable ab; geprüft wird der Wert, den der Dienst wirklich erhält |
| eigenes Alpine-Image, `sh` | dasselbe Image, Python, Einstieg `validate-env` | kein zweiter Build; dieselben Prüffunktionen wie in den Diensten, also keine zweite Fassung der Regeln (URL-Regeln von `DAV_SERVER`, Auswahlregeln von `panda-start`); Tests mit pytest; die Laufzeitskripte von panda sind Python (`scripts/runtime/`) |
| Volumes, Docker-Socket, Zertifikate | `network_mode: none`, `read_only`, keine Volumes, kein Socket, keine Secrets | prüft nur Werte, braucht nichts davon |
| Meldung zeigt teils den Wert | Meldung nennt nur Variable und Regel | Pflicht aus D114: keine Werte in Ausgaben |
| Exit 1 | Exit 4 | panda-Vertrag: 4 = nicht startbar vor dem ersten Request (D48) |

**Aufbau:** `src/panda_sync/env_checks.py` hält je Variable eine benannte Prüffunktion in einer Tabelle
(`CHECKS: dict[str, Callable]`), das Gegenstück zu den Dateien `src/<VAR>.sh` in fox.
`scripts/runtime/validate_env.py` (Konsolenskript `validate-env`) führt alle aus, schreibt je Prüfung eine Zeile
`[validate-env] OK <VAR>` bzw. `[validate-env] ERROR <VAR>: <Regel>` auf stderr, wiederholt am Ende alle Fehler und
endet mit 0 oder 4. `panda-start`, `encode-videos` und `calendar-sync` rufen dieselben Funktionen für ihre eigenen
Werte auf (zweite Linie, Exit 4).

| Prüfung | Regel (Kurzfassung, Meldung englisch) |
|---|---|
| `IMT_USER`, `IMT_PASS` | nicht leer, keine Steuerzeichen; `IMT_PASS` mindestens `MIN_LENGTH` |
| `PANDA_SOURCE` | leer, `panda`, `paul` oder `uni-web` |
| `PANDA_COURSE` | leer oder positive Zahl; gesetzt nur mit `PANDA_SOURCE=panda` |
| `PANDA_DRY_RUN` | `true` oder `false` (leer wird über den Compose-Standard zu `false`) |
| `PANDA_VIDEO_MAX_MIB` | positive Zahl (Standard 2048) |
| `VIDEO_PRESET`, `VIDEO_THREADS` | `veryslow`/`medium` bzw. `auto`/`1` (Standards aus Paket 3; solange Paket 3 fehlt, auch leer) |
| `SYNC_UID`, `SYNC_GID` | 1–4294967294 (Standard 1000) |
| die zwei alten Auswahlvariablen aus D77 (Namen: english-contracts §3.1) | leer (sonst Hinweis auf den neuen Namen, D77; entfällt mit D88) |
| `DAV_SERVER`, `DAV_USER`, `DAV_PASSWORD` (D115) | alle drei leer → bestanden, Zeile `OK DAV_*: calendar disabled`; mindestens einer gesetzt → jeder der drei muss gesetzt und nach §3 gültig sein, sonst je Variable eine Fehlerzeile |

- **Abhängigkeiten:** `initialize-storage`, `sync`, `encode-videos` und `calendar-sync` hängen mit
  `condition: service_completed_successfully` von `validate-env` ab. `docker compose run --rm sync` startet ihn mit;
  `panda-live-check --report` mit `--no-deps` nicht (liest keine Zugangsdaten).
- **Wirkung:** Ein Fehler in irgendeiner Variable stoppt das ganze Projekt vor dem ersten Request. Für die
  DAV-Werte heißt Fehler: teilweise gesetzt oder ungültig; nicht gesetzt heißt Kalender aus (D115).
- **„Aus“ bei einem Dauerdienst (D116):** `calendar-sync` beendet sich im Zustand „aus“ nicht, sondern wartet
  untätig (`signal.pause()`) bis SIGTERM oder SIGINT und endet dann mit Exit 0. Vorher schreibt er genau eine Zeile
  `calendar_disabled` auf stderr (`docker compose logs calendar-sync`), öffnet kein Log und sendet nichts. Gründe:
  - Mit `restart: unless-stopped` startet Docker einen Container, der mit Exit 0 endet, sofort neu; ein sofortiges
    Beenden ergäbe eine Neustartschleife mit Backoff und je Versuch eine stderr-Zeile.
  - `restart: on-failure` mit Exit 0 wäre die andere saubere Variante. Dann hätte der Dienst aber als einziger
    Dauerdienst eine eigene Policy, und ein Fehler, der den Prozess mit Exit 0 beendet, bliebe ohne Neustart. Das
    untätige Warten braucht dagegen keine Sonderregel in Compose.
  - Kosten: ein schlafender Python-Prozess ohne Netz- und Dateizugriff. `docker compose ps` zeigt ihn als `running`;
    ob der Kalender läuft, zeigt `docker compose logs calendar-sync`.
  - Wird der Kalender später eingerichtet, erstellt `docker compose up -d` den Container wegen des geänderten
    Environments neu.
- Dauerhaft laufende Dienste, die der Docker-Daemon nach einem Neustart selbst wieder startet, prüfen ihre Werte beim
  Start weiter selbst, weil der Daemon `depends_on` dabei nicht auswertet.

## 4. Discovery und Kalender

**Nutzerentscheidung (D97):** Der Dienstnutzer gehört panda. panda legt einen Standardkalender an oder übernimmt
ihn und räumt ihn auf. Der Nutzer ist „explizit nur ein Service user für diesen sync oder weitere eventuell“.

**Ausformung (D103):**

1. **Principal:** PROPFIND `Depth: 0` (K1) auf die URL aus `DAV_SERVER` mit `current-user-principal`. Kommt dort
   404, 405 oder kein `href` zurück, folgt derselbe Request auf `/.well-known/caldav` desselben Ursprungs. 401 oder
   `DAV:unauthenticated` → `dav_auth_failed` (§10).
2. **Home:** PROPFIND `Depth: 0` (K1) auf den Principal mit `calendar-home-set`. Genau ein `href` auf demselben
   Ursprung; sonst `dav_discovery_failed`.
3. **Kalender-URL:** fest `<home>panda/`. Der Dienst erkennt seinen Kalender am Pfad, nie am Anzeigenamen; der
   Nutzer kann den Anzeigenamen in seinem Client ändern.
4. **Prüfen:** PROPFIND `Depth: 0` (K1) auf die Kalender-URL mit `resourcetype` und
   `supported-calendar-component-set`.
   - 404 → **anlegen:** MKCALENDAR (K2) mit `displayname` `panda`, `supported-calendar-component-set` = `VEVENT`
     und `calendar-timezone` = die Europe/Berlin-`VTIMEZONE` aus §5. Erfolg nur bei 201; sonst
     `dav_calendar_create_failed`. Log `calendar_created`.
   - 207 mit `DAV:collection` und `CALDAV:calendar`, VEVENT erlaubt (fehlende Angabe gilt als erlaubt) →
     **übernehmen**, Log `calendar_adopted` beim ersten Mal je Dienststart. Der Inhalt wird danach vollständig
     abgeglichen (§6).
   - sonst (kein Kalender, Adressbuch, nur VTODO) → `dav_calendar_invalid`. Der Dienst löscht oder ändert die
     Collection nie.
5. **Andere Collections** im Home fasst der Dienst nicht an, er listet das Home nicht einmal. Grund: „oder weitere
   eventuell“ – derselbe Dienstnutzer kann später weiteren Diensten dienen.
6. **Zwischenspeicher:** Die Kalender-URL bleibt für die Lebensdauer des Prozesses im Speicher. Eine neue
   Discovery folgt nach 404 oder einer Umleitung auf der Kalender-URL, nach `dav_auth_failed` und nach jedem
   Neustart. Ändert sich die Kalender-URL gegenüber `calendar-sync.json`, verwirft der Dienst die gemerkten
   Einträge (§8) und gleicht den neuen Kalender von vorn ab.
7. **Keine Eigenschaftenpflege:** kein `PROPPATCH`. `displayname` und Zeitzone setzt nur MKCALENDAR.

## 5. Abbildung Termin → VEVENT

**Soll-Menge (D99):** jeder Termin aus jedem gültigen Bestand `course-<id>`, `general-<sem>` und
`timetable-<sem>`, also PANDA-Fristen und -Termine, Uni-Web-Semester und -Vorlesungszeiten, Regelfristen der An-
und Abmeldung, PAUL-Prüfungen und PAUL-Sitzungen. Ausgenommen sind nur Termine mit `time.kind = unknown`, weil sie
keinen Zeitpunkt haben (Kennzahl `items_skipped`).

**Ressource und UID (D104):** `n = sha256("panda-calendar-v1\0" + <key> + "\0" + <id>)`, davon 32 kleine
Hexziffern. Ressourcenname `<n>.ics`, `UID:<n>@panda-sync`.

- Grund für den Hash: IDs enthalten PAUL-UIDs und bei vorläufigen Prüfungs-IDs Freitext
  (`paul:exam:<LV>:<Bezeichnung>`). Als Pfadsegment wären sie unsicher, der Hash ist fest lang und pfadsicher.
- Grund für den Bestandsschlüssel: IDs sind nur je Bestand eindeutig (B3). Mit dem Schlüssel sind UIDs im Kalender
  eindeutig (RFC 4791 §4.1).
- Stabil, solange ID und Bestand gleich bleiben (Garantie 6). Eine Umschlüsselung nach O5 oder ein Wechsel des
  Bestands ergibt Löschen und Neuanlage.

**Objekt:** genau ein `VCALENDAR` mit `VERSION:2.0`, `PRODID:-//panda-sync//calendar-sync//EN`,
`CALSCALE:GREGORIAN`, ohne `METHOD`, mit der festen `VTIMEZONE` `Europe/Berlin` (EU-Regel: `DAYLIGHT` ab
letztem Sonntag im März 02:00 +0100→+0200, `STANDARD` ab letztem Sonntag im Oktober 03:00 +0200→+0100) und genau
einem `VEVENT`.

| VEVENT | Quelle | Regel |
|---|---|---|
| `UID` | Schlüssel, `id` | oben |
| `DTSTAMP`, `LAST-MODIFIED` | Zeitpunkt des PUT, UTC | gehen nicht in den Inhalts-Hash ein (§6.4) |
| `DTSTART`/`DTEND` bei `time-point` | `time.start`, `time.end` | `;TZID=Europe/Berlin:` mit Ortszeit. `DTEND` nur bei `end` > `start`. Ohne `end` gibt es kein `DTEND`, der Termin ist ein Zeitpunkt (RFC 5545 §3.6.1). Weicht für einen Zeitpunkt der Offset aus `zoneinfo` von der festen `VTIMEZONE` ab (vor 1996), steht er in UTC (`…Z`). |
| `time.ambiguous` | – | Ortszeit mit TZID meint das erste Auftreten (RFC 5545 §3.3.5). Das ist der frühere Offset, den spec §4.3 schon wählt. Dazu ein Hinweis in der Beschreibung. |
| `DTSTART`/`DTEND` bei `date` | `time.start`, `time.end` (inklusive) | `;VALUE=DATE:`; `DTEND` = `end` + 1 Tag, weil exklusiv (RFC 5545 §3.6.1). |
| `SUMMARY` | `title` | Bei Beständen `course-<id>` mit Kurs im Manifest steht davor `<Kursname>: `. Kursname ist das letzte Segment von `manifest.courses.<id>.path` (D93). |
| `CATEGORIES` | Bestand | Kursname, sonst `Kurs <id>`; `general-*` → `Allgemein`; `timetable-*` → `Stundenplan`. Damit kann der Client je Kurs färben. |
| `LOCATION` | `location` | nur wenn gesetzt |
| `URL` | `url`, sonst `manifest.activities.<activity>.url`, sonst `manifest.courses.<course>.url` | nur Links in kanonischer Form nach spec §7.1, sonst keiner |
| `DESCRIPTION` | Felder des Termins und Namen aus dem Manifest | deutsche Beschriftungen (wie D89): `Art: <Typ>`, `Kurs: <Name>`, `Quelle: PANDA \| PAUL \| Uni-Web \| Regel (unverbindlich)`, je `caveats` ein `Vorbehalt: Stichtag unklar \| ID vorläufig`, bei `ambiguous` `Hinweis: Uhrzeit in der Zeitumstellung mehrdeutig`, zuletzt `Link: <URL>` |
| `STATUS` | `binding` | `binding: false` (Regeln) → `TENTATIVE`, sonst keine Angabe |
| `TRANSP` | `time.kind` | `date` → `TRANSPARENT`, damit ganztägige Zeiträume (Vorlesungszeit, Fristphasen) keine Zeit blockieren; sonst keine Angabe (OPAQUE) |

- **Typen deutsch:** `submission` Abgabe, `opens` Öffnet, `closes` Schließt, `cutoff` Letzte Abgabemöglichkeit,
  `start` Beginn, `exam` Prüfung, `course-event` Veranstaltung, `registration` Anmeldung, `deregistration`
  Abmeldung, `lecture-period` Vorlesungszeit, `semester` Semester, `other` Sonstiges, `grading-opens` Bewertung
  öffnet, `grading-closes` Bewertung schließt, `lecture-free` Vorlesungsfrei.
- **Nur secretfreie Felder:** Der Text kommt ausschließlich aus Feldern, die der Sync unter dem Register und mit
  `replace_links`/`canonical` geschrieben hat (`title`, `location`, `url`, Manifest-Namen und -URLs), und aus
  festen Beschriftungen. `raw_text`, `related` und Quell-IDs erscheinen nicht. Zusätzlich prüft der Dienst jeden
  Body vor dem PUT gegen sein Register (DAV-Passwort, §3). Ein Treffer bedeutet: kein PUT, `secret_in_output`.
- **Serialisierung:** TEXT-Escaping (`\\`, `\;`, `\,`, `\n`), CRLF, Faltung nach 75 Oktetten ohne getrenntes
  UTF-8-Zeichen, Body höchstens 64 KiB (sonst `items_skipped`). Deterministisch: Gleicher Termin und gleiches
  Manifest ergeben dieselben Bytes bis auf `DTSTAMP`/`LAST-MODIFIED`.
- **Farbe:** keine `COLOR`-Eigenschaft (RFC 7986). Clients unterstützen sie uneinheitlich, `CATEGORIES` genügt zum
  Färben. Später möglich, ohne Vertrag zu brechen.

## 6. Abgleich

**Nutzerentscheidung (D98):** „Kalender gehört ganz panda“. panda gleicht den ganzen Kalender ab und entfernt
alles Fremde.

### 6.1 Runde

1. Schnappschuss unter der Ablagesperre (§8) → Soll-Menge `{name: (key, body, sha)}`.
2. Kalender sicherstellen (§4).
3. **Liste:** PROPFIND `Depth: 1` (K3) auf die Kalender-URL mit `getetag`, `resourcetype`, `getcontenttype`. Jedes
   Kind muss ein direktes Kind der Kalender-URL auf demselben Ursprung sein. Ein anderes `href` macht die Runde
   ungültig (`dav_response_invalid`), ohne Schreiben. Die Kalender-URL selbst wird übersprungen.
4. **Plan** (rein, `reconcile.py`): Für jeden Namen gilt einer der Fälle aus §6.2.
5. **Schreiben:** erst alle PUTs (Anlegen vor Ändern), dann alle DELETEs, streng nacheinander, nie zwei Requests
   zugleich.
6. Dienststand schreiben (§8), Log `reconcile_end` (§11).

Kein REPORT, kein GET: PROPFIND `Depth: 1` listet jedes Mitglied, auch Nicht-iCalendar-Ressourcen, die eine
`calendar-query` nicht liefern würde. Den Inhalt vergleicht der Dienst über ETag und Inhalts-Hash (§6.4); er muss
ihn deshalb nicht laden.

### 6.2 Fälle

| Soll | im Kalender | Dienststand | Aktion |
|---|---|---|---|
| ja | nein | – | PUT mit `If-None-Match: *` |
| ja | ja | `etag` und `sha` passen | nichts |
| ja | ja | `sha` passt, gemerkter `etag` fehlt | Listen-ETag als eigenen übernehmen, nichts senden (§6.4) |
| ja | ja | sonst (anderer Inhalt, fremd geändert, Dienststand fehlt) | PUT mit `If-Match: <Listen-ETag>` |
| nein | ja | Eintrag vorhanden (eigener, veralteter Termin) | DELETE mit `If-Match: <Listen-ETag>`, nur nach §7 |
| nein | ja | kein Eintrag (fremde Ressource oder verlorener Dienststand) | DELETE mit `If-Match: <Listen-ETag>`, nur nach §7 |
| nein | nein | Eintrag vorhanden | Eintrag aus dem Dienststand entfernen |

- Ein Kind ohne `getetag` in der Liste wird weder überschrieben noch gelöscht (`dav_response_invalid`, Warnung).
  RFC 4791 §8.2 verlangt ETags.
- Collections im Kalender werden nicht gelöscht, nur gemeldet (`dav_calendar_invalid`, Warnung).

### 6.3 Bedingte Requests

- Jeder PUT trägt genau eine Bedingung: `If-None-Match: *` beim Anlegen oder `If-Match` mit dem ETag aus der Liste
  derselben Runde. Jeder DELETE trägt `If-Match`. Nie ein unbedingter Schreibzugriff.
- 412 (Precondition Failed): Jemand hat die Ressource seit der Liste geändert. Der Request zählt nicht als Fehler
  im Sinne von KH4 (§7). Die Runde schreibt weiter, und eine neue Runde folgt sofort (einmal je Runde). Drei Runden
  in Folge mit 412 auf derselben Ressource ergeben `dav_precondition_failed` (Warnung) und Backoff (§10).

### 6.4 ETag und Inhalts-Hash

- `sha` = SHA-256 über den Body ohne die Zeilen `DTSTAMP` und `LAST-MODIFIED`.
- Nach einem erfolgreichen PUT (201 oder 204) merkt sich der Dienst `sha` und den `ETag` der Antwort, wenn er
  stark ist. Fehlt er oder ist er schwach (`W/`), weil der Server die Daten umgeschrieben hat (RFC 4791 §5.3.4),
  merkt er `etag: null`. Die nächste Liste liefert ihn; mit passendem `sha` gilt er als eigener (Tabelle §6.2).
  Restrisiko: Eine fremde Änderung genau zwischen PUT und nächster Liste würde übernommen. Das ist hinnehmbar, weil
  das Konto ein reines Dienstkonto ist (D97).
- ETag-Werte müssen `"…"` oder `W/"…"` aus sichtbarem ASCII sein, höchstens 256 Zeichen; sonst gelten sie als
  fehlend.
- **Verlorener Dienststand:** Jede Soll-Ressource im Kalender wird einmal mit `If-Match` überschrieben.
  Idempotent, kostet je Termin einen PUT.

### 6.5 Protokolldetails

- Bodies der Requests sind feste XML-Vorlagen; nur Pfade werden eingesetzt (XML-escaped).
- Antworten: Statusklasse prüfen, `Content-Type` XML für 207. Antworten mit `<!DOCTYPE` oder `<!ENTITY` werden vor
  dem Parsen abgelehnt (`dav_response_invalid`), danach `xml.etree.ElementTree` mit Namensräumen `DAV:` und
  `urn:ietf:params:xml:ns:caldav`. Größengrenzen: 207 höchstens 8 MiB, sonst 64 KiB (`response_too_large`).
- `href`-Werte: Prozentkodierung auflösen, gegen die Kalender-URL relativieren, Ursprung und Elternpfad exakt
  prüfen. Der Dienst sendet nie an ein `href` außerhalb des Kalenders oder des Ursprungs.

## 7. Vollständigkeit

**Grundsatz (Garantie 5):** Gelöscht wird im Kalender nur, was in einem vollständig gelesenen Bestand fehlt.

**Wie der Dienst das erfährt (D106):** Er braucht keine eigene Bereichsmarke, denn der Bestand selbst trägt die
Entscheidung. Ein Termin verschwindet aus `state/events/<key>.json` nur, wenn der Sync alle Intervalle seiner
Teilquellen in einem Lauf vollständig gelesen hat. Sonst bleibt er im Bestand (B2, spec §5.3). Eine zweite Marke
würde dieselbe Regel doppelt führen und könnte davon abweichen. Offen bleiben die Fälle, in denen ein ganzer
Bestand fehlt, ungültig ist oder einbricht. Dafür gelten die Regeln KH1–KH4 analog zu H1–H4 (spec §7.2):

| Regel | Bedingung | Folge |
|---|---|---|
| KH0 (kein vollständiger Gesamtlauf) | `runs` enthält keinen Lauf mit `exit_code` 0 und `scope: full` (neuer oder verlorener State, bisher nur Pilot-, Einzelquellen- oder unvollständige Läufe) | keine DELETEs in dieser Runde, auch nicht für fremde Ressourcen; PUTs laufen |
| KH1 | `state.json` fehlt, ist ungültig, hat eine andere Version als 2 oder `state/migration.json` existiert | keine Runde (`service_waiting`, `comparison=state_unavailable`, einmal je Zustandswechsel) |
| KH1a | ein Bestand unter `state/events/` ist ungültig (`events_inventory_invalid`) | keine DELETEs in dieser Runde; PUTs der gültigen Bestände laufen; Runde `incomplete` |
| KH2 | eigene Ressourcen zum Löschen ≥ 50 % der eigenen im Kalender und ≥ 3 | alle diese DELETEs zurückgestellt (`calendar_deletion_deferred`, `comparison=kh2`) |
| KH3 | ein Bestand mit gemerkten Einträgen fehlt oder ist leer; oder die Soll-Menge ist leer und der Kalender nicht | DELETEs dieses Bestands bzw. alle DELETEs zurückgestellt (`comparison=kh3`) |
| KH4 | > 10 % der Schreib-Requests der Runde scheitern (mindestens 3; 412 zählt nicht) | Runde endet sofort, keine weiteren PUT/DELETE; Backoff (§10) |

- **Eigene Ressourcen** sind alle Kinder des Kalenders mit einem Namen nach §5 (`<32 kleine hex>.ics`) und alle
  Namen im Dienststand, auch wenn der Dienststand fehlt oder leer ist. Fremd ist nur, was keines davon ist. So
  gelten KH2 und KH3 auch nach Verlust von `state/` oder `calendar-sync.json`.
- **Umfang eines Laufs (neu, Schritt 2; Nutzer: „Yes, add scope (Recommended)“, D117):** Der Sync vermerkt in jedem `runs`-Eintrag zusätzlich `scope`: `full`, wenn
  weder Quelle noch Kurs ausgewählt waren (`PANDA_SOURCE`/`--source` und `PANDA_COURSE`/`--course` leer), sonst
  `partial`. Ein Eintrag ohne `scope` (geschrieben vor diesem Paket) gilt als `partial`. Ein Pilot
  (`--source panda --course <id>`) und ein Einzelquellenlauf sind damit nie `full`; spec §6 („ein Pilot belegt …
  keine Löschfreigabe“) gilt auch für den Kalender. Grund für das neue Feld: `runs` nennt weder Quelle noch Auswahl
  (B4), und Exit 0 allein unterscheidet einen vollständigen Gesamtlauf nicht von einem vollständigen Teillauf.
- **Bestätigung einer Zurückstellung:** Eine zurückgestellte Löschung wird ausgeführt, wenn in `runs` ein Lauf mit
  `exit_code` 0 und `scope: full` steht, der nach dem Zurückstellen endete, und die Bedingung danach weiter besteht.
  Das ist die Entsprechung von „Bestätigt der nächste vollständige Lauf den Bestand“ (spec §7.2).
- **Nach Verlust von `state/`** fehlen Bestände und `runs`. KH0 verhindert dann jedes Löschen, bis ein Gesamtlauf
  alle Quellen vollständig gelesen hat. Ein erster Lauf mit Exit 1, ein Einzelquellenlauf oder ein Pilot löscht
  also keine Termine, deren Quelldaten nicht gelesen wurden (Garantie 5).
- **Fremde Ressourcen** fallen nicht unter KH2, weil sie keine panda-Daten sind. Sie fallen aber unter KH0, KH1,
  KH3 (leere Soll-Menge) und KH4.
- Zurückgestellte Namen stehen mit `since` im Dienststand (§8). Wird ein Name wieder Soll, entfällt sein Eintrag.

## 8. Sperren und Dienststand

- **Dienstsperre** `state/.calendar-sync.lock` (`flock` exklusiv, `O_CLOEXEC`) vom Start bis zum Ende. Eine zweite
  Instanz wartet und meldet einmal `service_waiting`. Reihenfolge immer Dienstsperre → Ablagesperre. Der Sync nimmt
  nur die Ablagesperre, der Kodierdienst seine eigene und dann die Ablagesperre. Es entsteht kein Zyklus.
- **Schnappschuss unter der Ablagesperre** `state/.storage.lock`: Der Dienst nimmt sie nur, um `state.json` und alle
  `state/events/*.json` in den Speicher zu lesen (höchstens 32 MiB, sonst `calendar_snapshot_invalid`). Danach gibt
  er sie sofort frei, **vor** jedem DAV-Request. Gründe:
  - Einzelne Dateien ersetzt der Sync zwar atomar, also gibt es nie eine halb geschriebene Datei. Die Sperre
    sichert aber einen über alle Bestände und `runs` stimmigen Stand: Ein laufender Sync hat Kurs A schon
    geschrieben, Kurs B noch nicht, und `runs` hat diesen Lauf noch nicht vermerkt.
  - Der Sync hält die Sperre für seinen ganzen Lauf. Der Dienst wartet ohne Zeitgrenze (alle 5 s, SIGTERM bricht
    ab) und gleicht danach ab. Das ergibt den Auslöser „nach jedem Sync“ ohne Marke.
  - Ein Sync wartet höchstens die Lesedauer (Millisekunden), nie auf einen DAV-Server.
- Dateinamen in `state/events/`, die nicht dem Schlüsselmuster entsprechen (z. B. `.tmp-*`), werden ignoriert.
- **Dienststand** `state/calendar-sync.json`: Ihn schreibt nur der Dienst unter seiner Dienstsperre, atomar über
  `Storage.write_json`, mit Allowlist. Unbekanntes Feld oder ungültiger Wert → gilt als fehlend (§6.4). Felder:

| Feld | Inhalt |
|---|---|
| `version` | 1 |
| `calendar_sha256` | SHA-256 der Kalender-URL; erkennt einen Wechsel des Kalenders, ohne einen Wert aus der Umgebung zu speichern (D114) |
| `items` | `{name: {key, sha256, etag \| null}}`, `name` = 32 Hex, `key` nach Schlüsselmuster |
| `deferred` | `{name: {since, rule}}`, `rule` ∈ `kh2`, `kh3` |
| `last_round` | `{time, status, digest}`, `status` ∈ `complete`, `incomplete`, `deferred`; `digest` nach unten |

- **Digest:** SHA-256 über die kompakte, schlüsselsortierte JSON-Liste
  `["calendar-input-v1", runs, courses, activities, inventories]`. Dabei ist `runs` die Liste `state.json` `runs`
  (`time`, `exit_code`, `scope`), `courses` die Abbildung `manifest.courses.<id>` → `{path, url}`, `activities`
  die Abbildung `manifest.activities.<id>` → `{url}`, und `inventories` die Liste `[key, sha256 der Dateibytes]`
  aller gelesenen Bestände, sortiert nach `key`. Genau diese Teile bestimmen Soll-Menge und Löschfreigabe. Andere
  Teile von `state.json` (`files`, `parts`, `encoding_jobs`, `encoding_reports` …) gehen nicht ein; eine Übernahme
  des Kodierdienstes löst also keine Netzrunde aus.
- Kein Herzschlag. Der Herzschlag des Kodierdienstes dient dem Sync-Bericht. Den Kalenderdienst liest kein anderer
  Prozess, und der Sync soll vom Consumer nichts wissen. Sichtbar ist der Dienst über sein Log und `docker compose
  ps` (D110: Log reicht).

## 9. Policy (Vertragsänderung, reviewpflichtig)

Volltext in request-policy §1 und §2.7 (neu). Kurzfassung (D108):

| ID | Methode | Ziel | Bedingung |
|---|---|---|---|
| K1 | PROPFIND `Depth: 0` | URL aus `DAV_SERVER`, `/.well-known/caldav`, Principal und Home aus K1-Antworten, Kalender-URL | fester Body (Eigenschaften aus §4) |
| K2 | MKCALENDAR | nur `<home>panda/` | nur nach K1 404 auf genau diese URL in derselben Discovery; fester Body |
| K3 | PROPFIND `Depth: 1` | nur Kalender-URL | fester Body (`getetag`, `resourcetype`, `getcontenttype`) |
| K4 | PUT | `<kalender>/<32 hex>.ics` | `Content-Type: text/calendar; charset=utf-8`; genau eine Bedingung (`If-None-Match: *` oder `If-Match` mit Listen-ETag); Body ≤ 64 KiB |
| K5 | DELETE | direktes Kind der Kalender-URL aus der Liste derselben Runde, nie die Kalender-URL | `If-Match` mit Listen-ETag |

- **Gegenstelle:** nur der Ursprung aus `DAV_SERVER` (Schema `https`, Host exakt, Port). Uni-, ViMP- und
  YouTube-Hosts sind als DAV-Host verboten (§3).
- **TLS-Pflicht:** nur `https`, Zertifikatsprüfung mit den CA des Images, kein Abschalten, kein Proxy aus der
  Umgebung. Grund: HTTP Basic sendet das Passwort bei jedem Request. Ob ein selbstsigniertes Zertifikat oder `http`
  im LAN gibt es nicht (D109).
- **Anmeldung:** `Authorization: Basic` nur an diesen Ursprung, nur über TLS. Keine Cookies: `Set-Cookie` wird
  verworfen, es gibt keinen Cookie-Header.
- **Redirects:** nur in K1, nur auf denselben Ursprung, mit derselben Methode, demselben Body und demselben `Depth`,
  höchstens 5 Sprünge. Das weicht für K1 von §1.6 ab (dort wird 301–303 zu GET), weil RFC 6764 verlangt, dass
  Clients der Umleitung von `/.well-known/caldav` folgen. In K2–K5 wird keiner Umleitung gefolgt; der Request
  scheitert (`redirect_destination_rejected`), und die Discovery wird neu ausgeführt.
- **Header:** nur `Host`, `Authorization`, `Depth` (K1, K3), `Content-Type`, `Content-Length`, `If-Match`,
  `If-None-Match`, `Accept`, `Accept-Encoding: identity`, `User-Agent`.
- **Disjunkt:** Der Sync-Client prüft gegen P/V/A/C/W/Y, der Kalender-Client nur gegen K1–K5. Beide bauen ihren
  Regelsatz beim Start; es gibt keinen gemeinsamen Client. Ein Test belegt, dass jeder Host aus §2.1–§2.6 im
  Kalender-Client und der DAV-Host im Sync-Client abgelehnt wird.
- **Nebenwirkungen:** K2, K4 und K5 schreiben, aber nur auf den DAV-Server des Nutzers. Das ist erlaubt (D98).
  Garantie 1 „nur lesen“ gilt unverändert für alle Quellen (spec §2).

## 10. Fehler, Takt und Exit-Codes

**Takt:** Die Schleife wacht alle 60 s auf und liest den Schnappschuss.

- Eine Runde mit Netz startet, wenn sich der Digest (§8) seit der letzten vollständigen Runde geändert hat (neuer
  Lauf in `runs`, geänderter Bestand, Kursname oder Link im Manifest), wenn die letzte Runde nicht `complete` war und ihr Backoff abgelaufen
  ist, oder spätestens 60 min nach der letzten vollständigen Runde. Die stündliche Runde entdeckt fremde Änderungen
  am Kalender.
- Ohne Anlass sendet der Dienst nichts; die stündliche Runde kostet 2 Requests (K1 Kalender, K3).
- Konstanten fest, keine neue Konfiguration: Takt 60 s, Vollrunde 60 min, Sperrabfrage 5 s, Timeouts wie
  `client.DEFAULT_TIMEOUT`.

| Klasse | Fälle (Code) | Wirkung |
|---|---|---|
| Startfehler | Konfiguration, Zugangsdaten (meist schon in `validate-env` abgefangen, §3b), Verzeichnisse, Argument (`dav_config_invalid`, `credentials_missing`, `secret_too_short`, `directory_*`, `invalid_call`) | Exit 4 vor dem Log, nur stderr; `Restarting` mit Backoff bis 1 min |
| Anmeldung | 401, 403 auf K1, `DAV:unauthenticated` (`dav_auth_failed`) | nächste Runde erst nach 60 min. Grund: Ein `fail2ban` vor Radicale soll das Dienstkonto nicht sperren. Ein Neustart (geänderte `.env`, `up -d`) versucht sofort. |
| Vorübergehend | Netzfehler, Timeout, 5xx, 429, auch ein ungültiges TLS-Zertifikat (`net_error`, `net_timeout`, `dav_status`; Zertifikat erst beim Verbinden prüfbar, D109) | Runde endet; nächster Versuch nach 1, 2, 4 … höchstens 60 min; `Retry-After` bis 60 min beachtet |
| Kalender | `dav_discovery_failed`, `dav_calendar_invalid`, `dav_calendar_create_failed`, `dav_response_invalid`, Umleitung abgelehnt | Runde endet; Backoff wie oben. Der Operator muss meist eingreifen (Rechte, Pfad, Server). |
| Einzelressource | PUT mit 400, 403, 409, 415, 507 (`dav_item_rejected`) | dieser Termin bleibt aus bzw. alt; die Runde läuft weiter; zählt für KH4 |
| Konflikt | 412 (`dav_precondition_failed` erst nach 3 Runden) | §6.3 |
| Schnappschuss | `state.json` nicht verfügbar, Bestand ungültig, zu groß (`calendar_snapshot_invalid`, `events_inventory_invalid`) | §7 KH1 |
| Dienstfehler | unerwartete Ausnahme (`internal_error`) | `service_error`, nächster Takt nach 1, 2, 4 … höchstens 60 min; kein Prozessende |

- **Signale:** SIGTERM und SIGINT setzen ein Flag. Der laufende Request endet regulär oder per Timeout, danach folgt
  kein weiterer. Dann wird der Dienststand geschrieben und der Prozess endet mit Exit 0 (`service_end`), wie der
  Kodierdienst. Kommt nach `stop_grace_period` (10 s) SIGKILL, ist das sicher: Jeder Schreib-Request ist bedingt
  und idempotent, und der nächste Start gleicht von der Liste aus neu ab.
- **Exit-Codes:** 4 nur vor dem Log; 0 nach Signal und im Modus „aus“. Sonst endet der Prozess nicht.
- **Restart-Policy:** `restart: unless-stopped` wie `encode-videos` (D59).

## 11. Logs

- Eine Datei je Dienststart `logs/calendar-<UTC>.log`, eigene `run`-ID, keine `PANDA_RUN_ID`, kein `source`-Feld,
  dieselbe Positivliste (spec §7.3), Kompaktzeile `[panda-sync][…]` auf stderr (`docker compose logs
  calendar-sync`). Das Präfix passt nicht auf das Muster von `panda-live-check`. Im Modus „aus“ entsteht keine
  Datei.
- `service_start` mit `version` und `commit` (D65). Jeder gesendete und abgelehnte Request erzeugt eine Zeile mit
  `rule` (K1–K5), `method`, `host` (fest `dav`), `status`, `duration_ms`, `bytes`. Nie Pfad, `href`, UID, Titel,
  ETag oder Header.
- Positivliste: Das Feld `host` trägt im Kalenderdienst den festen Wert `dav`, nie den Host aus `DAV_SERVER`
  (Pflicht aus D114: keine Werte aus der Umgebung in Ausgaben).
- **Neue Werte für `step`:** `calendar_created`, `calendar_adopted`, `reconcile_end`,
  `calendar_deletion_deferred`; wiederverwendet werden `service_start`, `service_waiting`, `service_error` und
  `service_end`. Nur auf stderr, ohne Log: `calendar_disabled`.
- **Neue Werte für `metric`** (in `reconcile_end`, je eine Zeile mit `value`): `calendar_events` (Soll),
  `items_created`, `items_updated`, `items_deleted`, `items_unchanged`, `items_skipped`, `items_failed`,
  `deletions_deferred`.
- **Neue Werte für `comparison`:** `complete`, `incomplete`, `deferred` (schon vorhanden) für `reconcile_end`;
  `kh2`, `kh3`, `state_unavailable`.
- **Neue Fehlercodes** (Gruppe Kalender, 11): `dav_config_invalid`, `dav_auth_failed`, `dav_discovery_failed`,
  `dav_calendar_invalid`, `dav_calendar_create_failed`, `dav_status`, `dav_precondition_failed`,
  `dav_item_rejected`, `dav_response_invalid`, `calendar_snapshot_invalid`, `calendar_deletion_deferred`.
  Wiederverwendet: `credentials_missing`, `secret_too_short`, `secret_in_output`, `invalid_call`,
  `internal_error`, `directory_*`, `net_timeout`, `net_error`, `response_too_large`,
  `redirect_destination_rejected`, `redirect_limit`, `policy_*`, `events_inventory_invalid`.
- Ein Abgleich ohne Änderung schreibt genau eine `reconcile_end`-Zeile pro Netzrunde. Takte ohne Netz schreiben
  nichts. So wächst die Datei mit Ereignissen und mit höchstens einer Zeile je Stunde.

## 12. Compose

```yaml
  # Spiegelt state/events/ in einen CalDAV-Kalender; nur zum DAV-Host, ohne data/ und submissions/ (D101).
  calendar-sync:
    <<: *runtime
    entrypoint: [calendar-sync]
    restart: unless-stopped
    depends_on:
      validate-env:
        condition: service_completed_successfully
      initialize-storage:
        condition: service_completed_successfully
    user: "${SYNC_UID:-1000}:${SYNC_GID:-1000}"
    environment:
      DAV_SERVER: "${DAV_SERVER:-}"
      DAV_USER: "${DAV_USER:-}"
      DAV_PASSWORD: "${DAV_PASSWORD:-}"
    volumes:
      - type: volume
        source: logs
        target: /srv/panda/logs
      - type: volume
        source: state
        target: /srv/panda/state

  # Prüft jede Variable der .env einzeln vor jedem Start; ohne Netz, Volumes und Secrets (D115, D116).
  validate-env:
    <<: *runtime
    entrypoint: [validate-env]
    network_mode: none
    user: "${SYNC_UID:-1000}:${SYNC_GID:-1000}"
    environment:
      IMT_USER: "${IMT_USER:-}"
      IMT_PASS: "${IMT_PASS:-}"
      PANDA_SOURCE: "${PANDA_SOURCE:-}"
      PANDA_COURSE: "${PANDA_COURSE:-}"
      PANDA_DRY_RUN: "${PANDA_DRY_RUN:-false}"          # gleiche Ausdrücke wie im nutzenden Dienst (§3a)
      PANDA_VIDEO_MAX_MIB: "${PANDA_VIDEO_MAX_MIB:-2048}"
      VIDEO_PRESET: "${VIDEO_PRESET:-veryslow}"         # Standards aus Paket 3
      VIDEO_THREADS: "${VIDEO_THREADS:-auto}"
      SYNC_UID: "${SYNC_UID:-1000}"
      SYNC_GID: "${SYNC_GID:-1000}"
      # dazu die zwei alten Auswahlvariablen aus D77 wie heute im Sync (english-contracts §3.1), bis D88
      DAV_SERVER: "${DAV_SERVER:-}"
      DAV_USER: "${DAV_USER:-}"
      DAV_PASSWORD: "${DAV_PASSWORD:-}"

  sync:                       # nur die Änderungen aus §3a/§3b
    depends_on:               # zusätzlich zu initialize-storage
      validate-env:
        condition: service_completed_successfully
    environment:              # PANDA_CREDENTIALS_FORMAT: operator-env entfällt
      PANDA_CREDENTIALS_FORMAT: env
      IMT_USER: "${IMT_USER:-}"
      IMT_PASS: "${IMT_PASS:-}"
    # secrets: uni_credentials entfällt

  # initialize-storage und encode-videos: depends_on validate-env wie oben.
  # Top-Level secrets: uni_credentials (file: ./.env) entfällt ersatzlos.
```

- Aus dem Anker kommen `read_only`, `cap_drop: ALL`, `no-new-privileges` und `init`. Netz: Standardnetz, weil der
  DAV-Server erreichbar sein muss. Die Grenze ist die Policy (§9), wie beim Sync. Kein `configs`, kein `env_file`,
  kein Mount der `.env`, keine `secrets`, kein `tmpfs`, außer die Docker-Abnahme verlangt ihn. `validate-env` erbt
  `restart: "no"` aus dem Anker und läuft bei jedem `up` und `run` einmal.
- `compose.bind.yaml`: `logs` und `state` zusätzlich in `calendar-sync` binden (`create_host_path: false`). Wer eine
  eigene Override-Kopie nutzt, ergänzt den Block. Das gilt für das Override des Nutzers (§3a, geprüft 2026-11-04).
  Fehlt der Block, arbeitet der Dienst auf leeren benannten Volumes: Er findet keinen State und wartet nach KH1.
- `template.env`: `DAV_SERVER=`, `DAV_USER=` und `DAV_PASSWORD=""`, alle leer = Kalender aus (D115). Der Kommentar
  nennt `panda-sync` als Vorschlag für `DAV_USER`; ein vorbelegtes `DAV_USER` allein wäre „teilweise gesetzt“ und
  würde das Projekt stoppen. Dazu ein Hinweis auf die Grammatik
  der IMT-Werte; der Kopfkommentar sagt, dass Compose diese Werte liest, jeder Dienst nur seine bekommt (D112, D114)
  und `validate-env` jede Variable vor dem Start prüft (D116). Er sagt ausdrücklich: Ein Dollarzeichen im Wert immer
  als `$$` schreiben; ein einzelnes `$` ersetzt Compose still, und kein Prüfschritt bemerkt das (R3).
- README: Einrichtung (Radicale-Konto `panda-sync` anlegen, `DAV_*` setzen, `docker compose up -d`), Freigabe des
  Kalenders `panda-sync/panda/` an das eigene Konto nur lesend in den Radicale-Rechten (Empfehlung: lesend, sonst
  löscht panda eigene Einträge, D98), Status über `docker compose logs calendar-sync`. Abschalten: alle drei
  `DAV_*` leeren (D115); nur `DAV_SERVER` zu leeren lässt die anderen gesetzt und stoppt das Projekt in
  `validate-env`.

## 13. Tests (Pflicht → Test, Test zuerst)

**CalDAV-Mock** `tests/helpers/dav_mock.py` (D51): zustandsbehafteter Server auf dem Muster von
`testserver.py`, über den Testtransport angesprochen. Er setzt `PROPFIND` (Depth 0/1), `MKCALENDAR`, `PUT`
(`If-Match`, `If-None-Match`, 412) und `DELETE` um, dazu Basic-Prüfung, Principal und Home, `/.well-known/caldav`
mit 301 und zählt Requests (Δ0). Schalter für Eigenheiten: kein bzw. schwacher ETag auf PUT, Daten umgeschrieben,
Fremdressourcen, Collection im Kalender, Kind ohne ETag, `href` außerhalb, 401, 5xx, 429 mit `Retry-After`,
Umleitung auf fremden Ursprung, DOCTYPE in der Antwort, langsame Antwort.

| # | Pflicht | Test (Datei) | Erwartung |
|---|---|---|---|
| CS1 | Konfiguration (D96, D102) | `calendar/test_config.py`, `test_env_checks.py` | jede Regel aus §3 positiv und negativ; `http`, IP, Userinfo, Query, Uni-/YouTube-Host → Exit 4 vor dem Log, Δ0, keine Logdatei (zehn Starts); `DAV_PASSWORD` leer, zu kurz oder mit Steuerzeichen → Exit 4 ohne Wert; nach dem Lesen nicht mehr in `os.environ`; der Dienst liest kein `IMT_*` |
| CS2 | Dienst aus (D115, D116) | `calendar/test_service.py`, `calendar/test_service_process.py` | alle drei `DAV_*` leer bzw. fehlend → keine Logdatei, kein Request, genau eine stderr-Zeile `calendar_disabled`; der Prozess läuft nach 5 s noch (endet nicht von selbst) und endet auf SIGTERM bzw. SIGINT mit Exit 0; nur `DAV_USER` gesetzt → kein „aus“, sondern Exit 4 vor dem Log |
| CS3 | Discovery (D103) | `calendar/test_dav.py` | Principal auf `/`; Fallback `/.well-known/caldav` mit 301 auf denselben Ursprung als PROPFIND mit Body; Umleitung auf fremden Ursprung, über 5 Sprünge oder in K2–K5 → nicht gesendet; `unauthenticated` → `dav_auth_failed` |
| CS4 | Kalender anlegen/übernehmen | `test_dav.py` | 404 → genau ein MKCALENDAR auf `<home>panda/` mit VEVENT und VTIMEZONE; vorhandener Kalender → übernommen, kein MKCALENDAR; Adressbuch/Collection ohne Kalendertyp/nur VTODO → `dav_calendar_invalid`, kein Schreiben; andere Collections im Home: 0 Requests |
| CS5 | Abbildung (D104) | `calendar/test_ical.py` | Tabelle §5 je Feld; `date` mit exklusivem `DTEND`; Zeitpunkt ohne `end` ohne `DTEND`; mehrdeutige Ortszeit = früherer Offset; VTIMEZONE-Offsets gleich `zoneinfo` für jede Stunde 2000–2040; vor 1996 → UTC; `unknown` übersprungen; UID stabil und je Bestand verschieden; Escaping, Faltung (UTF-8 nicht getrennt), CRLF; deterministisch bis auf `DTSTAMP`; nicht kanonische URL → keine; synthetische Secrets im Titel → kein PUT |
| CS6 | Abgleich (D98, D105) | `calendar/test_reconcile.py`, `test_service.py` | jede Zeile aus §6.2; fremde Ressource gelöscht; unveränderter Bestand → 0 Schreib-Requests; zweite Runde ohne Änderung → nur 2 Requests nach 60 min (Uhr gepatcht), keiner davor; jeder PUT/DELETE mit genau einer Bedingung; 412 → neue Runde, nach 3 Runden Warnung; fehlender ETag auf PUT → nächste Liste übernimmt ohne PUT; umgeschriebene Daten → kein Dauer-PUT; verlorener Dienststand → je Termin genau ein PUT mit `If-Match`; Kind ohne ETag und Collection werden nie gelöscht; DELETE nie auf die Kalender-URL |
| CS7 | Vollständigkeit (D106) | `test_reconcile.py`, `test_service.py`, `test_cli.py`, `storage/test_state.py` | KH0: leeres `runs`, nur `partial`-Läufe oder `full` mit Exit 1 → 0 DELETE, auch für Fremdes; **Zustandsverlust:** Kalender mit 40 eigenen `<hex>.ics`, `state/` und Dienststand leer, dann Pilot mit Exit 0, PAUL-Einzellauf mit Exit 0 und Gesamtlauf mit Exit 1 → je 0 DELETE; erst Gesamtlauf mit Exit 0 → Löschungen nach KH2/KH3; eigene Namen ohne Dienststandeintrag zählen für KH2; `scope`: Sync schreibt `full` nur ohne Quelle und Kurs, sonst `partial`, Eintrag ohne `scope` = `partial`; KH1a: ungültiger Bestand → PUTs ja, 0 DELETE; KH1: `migration.json` oder State v1 → 0 Requests; KH2: 60 % eigene Löschungen → zurückgestellt, nach neuem `runs`-Eintrag mit Exit 0 und `full` ausgeführt, mit Exit 1 oder `partial` (Pilot) nicht; KH3: Bestand verschwunden bzw. leer bzw. Soll leer → zurückgestellt; KH4: 3 von 20 PUTs scheitern → Runde endet ohne DELETE; Termin aus nicht vollständig gelesenem Intervall bleibt im Bestand (merge) und damit im Kalender |
| CS8 | Sperren | `test_service.py`, `calendar/test_service_process.py` | Schnappschuss nur unter `.storage.lock` (Spion); kein DAV-Request, solange er sie hält; Sync hält die Sperre 20 min → Dienst wartet, sendet nichts, gleicht danach ab; zweite Instanz wartet mit `service_waiting`; Sperr-FDs `O_CLOEXEC` |
| CS9 | Policy (D108) | `net/test_policy_dav.py` | K1–K5 positiv; anderer Host, Port, Schema, Methode, Pfad außerhalb, `..`, unbekannter Header, PUT ohne/mit zwei Bedingungen, Body > 64 KiB, Cookie → abgelehnt, Δ0; jeder Host aus §2.1–§2.6 im Kalender-Client abgelehnt; DAV-Host im Sync-Client abgelehnt; `Authorization` nie ohne TLS; `trust_env=False`, Zertifikatsprüfung an |
| CS10 | Secrets | `calendar/test_channels.py` | synthetisches Passwort und Basic-Wert in keiner Ausgabe (Log, `calendar-sync.json`, stderr), roh, Base64, Hex, URL; Fehlertexte aus httpx nie geloggt |
| CS11 | Fehlerklassen und Takt | `test_service.py` | jede Zeile aus §10; 401 → nächster Versuch nach 60 min; 5xx → 1, 2, 4 … 60 min; `Retry-After` beachtet; unerwartete Ausnahme → `service_error`, Prozess läuft; kein Logwachstum ohne Ereignis |
| CS12 | Signale | `test_service_process.py` | SIGTERM während PUT bzw. Sperrwarten → kein weiterer Request, Dienststand gültig, Exit 0, `service_end` |
| CS13 | Logs | `test_service.py`, `test_live_check.py` | Datei `calendar-<UTC>.log`, nur Positivliste, `host` immer `dav`, keine `log_field_inadmissible`; Logdatei während eines F-Laufs ändert dessen Bericht nicht; spec §7.3 gleich dem Code (EC4) |
| CS14 | Dienststand | `storage/test_state.py` | Schema §8; unbekanntes Feld → fehlend; geänderte Kalender-URL → Einträge verworfen |
| CS15 | Compose-Vertrag | `test_compose_contract.py` | `calendar-sync`: Image wie Sync, `restart: unless-stopped`, read-only, `cap_drop: ALL`, gleicher `user`, Volumes genau `logs` und `state`, Environment genau `DAV_SERVER`, `DAV_USER`, `DAV_PASSWORD`, keine `secrets`, kein `configs`/`env_file`; Sync ohne `DAV_*`; Bind-Override bindet zwei Pfade |
| CS16 | Architektur | `test_architecture.py` | Importregeln aus §2 |
| CS17 | IMT aus der Umgebung (D113, D114) | `secret/test_credentials.py`, `test_start_sync.py` | `env` liest `IMT_USER`/`IMT_PASS`, registriert beide und entfernt sie aus `os.environ`; leer, fehlend, `\r`, `\n`, Steuerzeichen, U+2028 → `credentials_missing` ohne Wert, Δ0; Sonderzeichen (`$`, `"`, `\`, `#`, `'`, Leerzeichen) bleiben bytegleich; `operator-env` → Exit 4 wie jeder unbekannte Wert; `ffmpeg` erhält nur `PATH` (Spion auf `Popen`) |
| CS18 | Compose-Vertrag Umgebung (D112, D114, D116) | `test_compose_contract.py` | kein Dienst mit `env_file`, Mount von `./.env` oder `secrets`; kein Top-Level-`secrets`; Ausdrücke nach §3a: `PANDA_DRY_RUN`, `PANDA_VIDEO_MAX_MIB`, `SYNC_UID`, `SYNC_GID` (und mit Paket 3 `VIDEO_*`) behalten ihren heutigen Standard, alle übrigen `${VAR:-}`; `validate-env` hat für jede Variable genau den Ausdruck des nutzenden Dienstes; `sync` hat `IMT_*` und kein `DAV_*`, `calendar-sync` hat `DAV_*` und kein `IMT_*`, `encode-videos` und `initialize-storage` keins von beiden; `PANDA_CREDENTIALS_FORMAT: env`; `validate-env` mit `network_mode: none`, ohne Volumes, mit jeder Variable aus §3b; `initialize-storage`, `sync`, `encode-videos`, `calendar-sync` hängen mit `service_completed_successfully` von ihm ab |
| CS19 | Keine Werte aus der Umgebung in Ausgaben (Pflicht aus D114) | `test_env_values_never_written.py` | jede Variable aus §3b mit einem unverwechselbaren synthetischen Wert (für Aufzählungen und Zahlen nur, soweit frei wählbar, z. B. Host und Pfad in `DAV_SERVER`, `DAV_USER`, `IMT_USER`, beide Passwörter); jeder Einstieg (`validate-env` gültig und ungültig, `panda-start`→`panda-sync` gegen Mocks, `calendar-sync` gegen `dav_mock`, `encode-videos`, `initialize-storage`, `panda-live-check`) → kein Treffer roh, Base64, Hex, URL-kodiert in `logs/`, `state/`, `data/`, `submissions/`, stdout, stderr |
| CS20 | `validate-env` (D115, D116) | `test_env_checks.py`, `test_validate_env.py` | jede Zeile der Tabelle §3b positiv und negativ; alle Prüfungen laufen auch nach dem ersten Fehler; je Fehler eine Zeile mit dem Variablennamen und eine Wiederholung in der Zusammenfassung; nie der Wert; Exit 0 bzw. 4; alle drei `DAV_*` leer → `OK`, Kalender aus; ein oder zwei gesetzt (auch nur `DAV_SERVER` leer bei gesetztem `DAV_USER`) → je fehlender Variable eine Fehlerzeile, Exit 4; Variablen mit Standard: leerer `.env`-Wert ergibt über den Compose-Ausdruck den Standard und besteht; `panda-start`, `encode-videos`, `calendar-sync` nutzen dieselben Funktionen (Spion) |

**Live** (Operator, eigener Liveauftrag, spec §8, O21): L1 = Radicale-Konto `panda-sync`, `DAV_*` gesetzt, `docker
compose up -d calendar-sync`; das Log zeigt `calendar_created` und `reconcile_end` mit `complete`. Der Kalender
erscheint im Client des Nutzers mit richtigen Zeiten (ganztägig, Zeitumstellung) und Kurskategorien. L2 = ein von
Hand im Kalender angelegter Termin ist nach der nächsten Vollrunde weg. L3 = zweiter Start ohne Änderung, nur K1 und
K3 im Log. L4 = falsches Passwort → `dav_auth_failed`, kein zweiter Versuch innerhalb 60 min.

## 14. Schritte (Test zuerst; je Schritt ein Conventional Commit)

| # | Schritt | Prüfung → erwartet |
|---|---|---|
| 0 | Dieses Doku-Delta (Paket `calendar-sync-spec`) → unabhängiges Review (Codex, sonst D71-Ersatz) → Freigabe nach D71; Intent-Nachtrag freigegeben (D111) | Review ohne high/critical; `git diff --check` sauber |
| 1 | `feat(compose)!: pass credentials as per-service environment and validate the env first` (§3a, §3b, CS17–CS20): Lader `env`, `env_checks.py`, Einstieg `validate-env`, `compose.yaml` ohne `uni_credentials`, `template.env`-Kopf, README-Umstieg; danach **Gate:** Docker-Abnahme §3a durch den Root | `uv run pytest tests/secret tests/test_start_sync.py tests/test_compose_contract.py tests/test_env_checks.py tests/test_validate_env.py tests/test_env_values_never_written.py -q` grün; Abnahme §3a 1–7 bestanden, sonst Stopp und Nutzerfrage |
| 2 | `feat(state): record the scope of every sync run` (CS7 `scope`): `runs[].scope` in `storage/state.py` und `cli.py` | `uv run pytest tests/storage tests/test_cli.py -q` grün |
| 3 | `feat(net): add the DAV rule set K1–K5 as a separate policy` (CS9) | `uv run pytest tests/net -q` grün |
| 4 | `feat(calendar): map events to VEVENT resources` (CS5); `DAV_PASSWORD` aus der Umgebung lesen und entfernen (CS1) | `uv run pytest tests/calendar/test_ical.py -q` grün |
| 5 | `feat(calendar): plan the reconciliation with deletion guards` (CS6 Plan, CS7) | `uv run pytest tests/calendar/test_reconcile.py -q` grün |
| 6 | `feat(storage): add the calendar service lock and state` (CS14) | `uv run pytest tests/storage -q` grün |
| 7 | `feat(calendar): discover and reconcile the CalDAV calendar` (CS3, CS4, CS6, CS10) mit `dav_mock.py` | `uv run pytest tests/calendar -q` grün |
| 8 | `feat(calendar): run calendar-sync as a background service` (CS1, CS2, CS8, CS11–CS13, CS16); Konsolenskript | `uv run pytest tests/calendar tests/test_architecture.py -q` grün |
| 9 | `feat(compose): add the calendar-sync service` (CS15) | `uv run pytest tests/test_compose_contract.py -q` grün |
| 10 | `docs: describe the calendar setup` (README, `template.env`) | Referenzsuche `DAV_` in README und Vorlage → alle drei Namen |
| 11 | Abnahme: volle Suite, Docker-Abnahme durch den Root, unabhängiges Codereview | §16 |

## 15. Risiken

| # | Risiko | Gegenmaßnahme |
|---|---|---|
| R1 | Radicale verhält sich anders als vermutet (V1, V2): kein MKCALENDAR, kein ETag | Mock-Schalter für beide Fälle; MKCALENDAR-Fehler meldet `dav_calendar_create_failed`, und der Operator legt den Kalender von Hand an; fehlender ETag wird nachgetragen (§6.4); O21 |
| R2 | Kein öffentliches Zertifikat (V3) | nur `https` entschieden (D109); dann Reverse-Proxy mit öffentlichem Zertifikat, sonst neue Nutzerentscheidung |
| R3 | Compose überträgt Sonderzeichen aus der `.env` nicht bytegenau in die Umgebung (D114). Bekannter Rest: Ein einzelnes `$` im Wert (z. B. `"pa$wort"`) ersetzt Compose still durch den Wert einer Variable bzw. durch nichts; `validate-env` sieht nur das Ergebnis und kann das nicht erkennen, ein Passwort wäre dann still verkürzt | Gate nach Schritt 1 (§3a); Rückfall D57 nur nach Nutzerentscheidung; `template.env` und README sagen: Dollarzeichen immer als `$$` schreiben; ein falsches Passwort zeigt sich dann als `login_failed` bzw. `dav_auth_failed` |
| R3a | Ein fehlendes `DAV_*` lässt Compose scheitern und bricht Deployments ohne Kalender | jeder Ausdruck mit Ersatzwert (`${VAR:-}` bzw. Standard, §3a), Compose bricht nie ab (Probe: ohne Vorgabe „is not set“, D113); alle `DAV_*` leer = Kalender aus (D115); Abnahme §3a Punkt 5; CS2 |
| R3b | Zugangsdaten im Container-Environment sichtbar (`docker inspect`, `/proc/<pid>/environ`) | vom Nutzer akzeptiert (D114): nur für Docker-Berechtigte, die die `.env` ohnehin lesen; nach dem Lesen aus `os.environ` entfernt; Unterprozesse ohne Umgebung |
| R3c | Ein Tippfehler in einem `DAV_*`-Wert stoppt auch den Sync | so entschieden (D115: „set but incomplete= error“); die Meldung von `validate-env` nennt die Variable |
| R3d | Ein Operator setzt nur `DAV_USER=panda-sync` (wie in D96 vorgeschlagen) ohne die beiden anderen Werte; das stoppt das Projekt | gewollt nach D115; Vorlage liefert alle drei leer; die Meldung nennt die fehlenden Variablen; README-Hinweis |
| R4 | Der Nutzer schreibt eigene Termine in den Kalender und verliert sie | so entschieden (D98); README empfiehlt nur lesende Freigabe |
| R5 | Verlust von `state/` oder des Dienststands | Eigene Ressourcen werden am Namen erkannt; KH0 verhindert jedes Löschen bis zum ersten Gesamtlauf mit Exit 0 und `scope: full`. **Rest:** Dieser erste Lauf baut die Bestände nur aus den Intervallen neu auf, die er selbst liest (ICS-Fenster, Monate ab Semesterbeginn, PAUL ab dem aktuellen Monat, `merge` ohne Altbestand). Ältere Termine fehlen danach im Bestand und werden auch im Kalender gelöscht; begrenzt nur durch KH2 (≥ 50 % und ≥ 3 → Zurückstellung bis zum nächsten Gesamtlauf). Das entspricht dem Verhalten des Bestands selbst, der Kalender spiegelt ihn (CS7) |
| R6 | Fremde Änderung zwischen PUT ohne ETag und nächster Liste wird als eigene übernommen | Dienstkonto (D97); nächste Bestandsänderung überschreibt |
| R7 | Pilot- oder Einzelquellenlauf mit Exit 0 gibt Löschungen frei | `runs[].scope` (Schritt 2); nur `full` mit Exit 0 bestätigt; Einträge ohne `scope` gelten als `partial` |
| R7a | Ältere Sync-Versionen lesen `runs[].scope` nicht (strenger Reader, readability B9); dem Nutzer bei der Entscheidung genannt (D117) | Rückweg mit Feld scheitert geschlossen; Rückbau: Feld entfernen oder Bestand neu aufbauen; keine automatische Herabstufung. Kontext, keine Voraussetzung: Nach der geplanten Umbenennung in „UPB Sync“ mit neuen Volumes (eigenes Paket repo-layout) sehen Builds von vor der Umbenennung den neuen State ohnehin nicht |
| R8 | `fail2ban` sperrt den Server nach Fehlanmeldungen | höchstens ein Anmeldeversuch je 60 min nach 401 |
| R9 | Viele PAUL-Sitzungen (hunderte Einzeltermine je Semester) | einmalige PUTs, danach nur Änderungen; Requests streng nacheinander; im Live-Check messen |
| R10 | Paket 4 ändert Namen oder Pfade noch | Plan nennt den Namensstand; Umsetzung erst nach Paket 4 auf `main`, Abgleich der Namen im Codereview |
| R11 | SIGKILL mitten in der Runde | alle Schreibzugriffe bedingt und idempotent; neue Runde ab der Liste |
| R12 | Dauerfehler bleibt unbemerkt (kein Exit-Code eines Laufs) | Log und `Restarting`; so entschieden (D110) |

## 16. Definition of Done

- `uv run pytest -q` grün ohne Netz; jede Zeile CS1–CS20 hat einen Test; jeder Abgelehnt-Fall mit Δ0.
- Gate nach Schritt 1: Docker-Abnahme §3a Punkte 1–7 bestanden (Ergebnis nur „gleich“/Exit-Codes, in `docs/decisions.md` zu D113 vermerkt).
- Die elf Codes aus spec §5.5 stehen als Gruppe „Kalender“ in der Tabelle von spec §7.3, die Zahl im Titel ist
  angepasst, der Hinweis in §5.5 entfällt; EC4-Test (`tests/test_contract_docs.py`) grün.
- Docker-Abnahme durch den Root (kein Uni-Verkehr, DAV nur gegen einen lokalen Radicale-Container):
  - `docker compose config --quiet` → 0.
  - Ohne `DAV_*` läuft `calendar-sync` untätig ohne Logdatei und startet nicht neu (Startzähler in `docker inspect`
    nach 2 min unverändert); `docker compose stop calendar-sync` → Exit 0. Nur `DAV_USER` gesetzt → `validate-env`
    Exit 4 mit dem Namen der fehlenden Variablen, kein Dienst startet.
  - Mit synthetischer `.env` gegen einen lokalen Radicale hinter TLS (Test-CA nur im Abnahme-Image, nie im
    Release): Kalender angelegt, Termine eines synthetischen Bestands sichtbar, Fremdtermin gelöscht.
  - Der Container ist read-only und nicht-root, ohne `data/` und `submissions/`; Logs und `state/` enthalten das
    synthetische `DAV_PASSWORD` und `DAV_USER` nicht (nur Trefferzahl).
  - Ungültiges `DAV_SERVER` → `validate-env` endet mit Exit 4 und nennt die Variable, kein Dienst startet; mit
    `--no-deps` direkt gestartet → `calendar-sync` in `Restarting`, keine neue Logdatei.
- README und `template.env` aktualisiert; `git diff --check` sauber; Commits über `.githooks/pre-commit` ohne
  `--no-verify`.
- Unabhängiges Codereview (Codex, sonst D71-Ersatz) ohne high/critical.
- Live L1–L4 bleiben Operatoraufgabe; bis dahin ist O21 offen.

## 17. Entschiedene und offene Fragen

| # | Frage aus dem Entwurf | Antwort |
|---|---|---|
| F15 | TLS-Pflicht ohne Ausnahme? | „Nur https (Empfohlen)“ → D109 |
| F16 | Ganze `.env` als Datei-Secret oder Werte einzeln? | Variante A (D112), nach Review-Befund F1 ersetzt durch „Plain env vars (Recommended)“ → D114, D113 (ändert D57) |
| Review F3 | Start bei fehlendem `DAV_*` | „Schau mal in /workspace/fox dafür, validate-env ist ein gutes Muster dafür.“ → D115, D116 |
| Review F3, Nachfrage | Ganzes Projekt oder nur `calendar-sync` stoppen? | „Missing=disabled, set but incomplete= error“ → D115, D116 |
| F17 | Reicht das Log für Dauerfehler? | „Ja, Log reicht (Empfohlen)“ → D110 |

Offen:

- Bedingt: Besteht das Gate aus §3a nicht, entscheidet der Nutzer über den Rückfall auf den Mount der ganzen `.env`
  (D57).
- Entschieden: Fehlende `DAV_*` schalten den Kalender ab, teilweise gesetzte oder ungültige stoppen das Projekt
  (Nutzer: „Missing=disabled, set but incomplete= error“, D115).

## Abschluss

### Auftrag und Basis

- **Auftrag:** Umsetzung dieses Plans durch einen Subagenten (Auftrag des Root 2026-11-05, Handoff freigegeben):
  Schritte 1–10 test zuerst mit Rot/Grün je Schritt, Docker-Gate nach Schritt 1, Abnahme §16 gegen einen lokalen
  Wegwerf-Radicale (Nutzer: „Radicale local, live by you (Recommended)“), nur HTTPS mit Wegwerf-CA, keine echten
  Zugangsdaten, kein Uni-Verkehr; ohne Review-Gate, ohne Merge und ohne `pkg/calendar-sync/done`. Umgesetzt ab
  Plan-Commit 03036e9 (`docs(calendar-sync-spec): specify the CalDAV calendar consumer`), Entscheidungen D96–D117.
- **Basis:** `main` fde5702 (repo-layout und readability gemerged); leichter Tag `pkg/calendar-sync/start` auf
  fde5702, Branch `feat/calendar-sync`, Worktree `.local/agents/worktrees/calendar-sync`.

### Zuordnung der Planpfade und Namen (repo-layout §5.3, §8, §9, §12.2; readability §3, §4)

| Plan | Umsetzung |
|---|---|
| `src/panda_sync/calendar/{config,snapshot,ical,dav,reconcile,service}.py` | Member `services/calendar-sync/` (`upb-sync-calendar-sync`, Import `upb_sync_calendar_sync`), eigenes Image `upb-sync-calendar-sync:local`, Dienstdatei `services/calendar-sync/compose.yaml` |
| `src/panda_sync/env_checks.py` | `packages/core/src/upb_sync_core/env_checks.py` |
| `scripts/runtime/validate_env.py` | `services/util/src/upb_sync_util/validate_env.py`, Konsolenskript `validate-env` im Util-Image (Member bekommt die Abhängigkeit Kern) |
| `secret/credentials.py`, `net/{rules,policy,client}.py`, `storage/{lock,state}.py`, `output/{errors,log}.py` | `packages/core/src/upb_sync_core/…` |
| `cli.py`, `scripts/runtime/start_sync.py` | `services/sync/src/upb_sync/cli.py`, `services/sync/scripts/start_sync.py` |
| `compose.yaml`, `compose.bind.yaml` | `services/{util,sync,encode-videos,calendar-sync}/compose.yaml`, Root-`compose.yaml` (`include:`), `docs/examples/compose.override.yaml` |
| `tests/calendar/test_{config,ical,reconcile,dav,service,service_process,channels}.py` | `services/calendar-sync/tests/…`; Runde von CS6 in `test_round.py`; Hilfen `calendar_fixtures.py` |
| `tests/secret/test_credentials.py` (CS17), `tests/test_env_checks.py`, `tests/net/test_policy_dav.py`, `tests/storage/test_state.py` (CS14) | `packages/core/tests/secret/test_env_credentials.py`, `packages/core/tests/test_env_checks.py`, `packages/core/tests/net/test_policy_dav.py`, `packages/core/tests/storage/test_state.py` und `test_calendar_state.py` |
| `tests/test_validate_env.py`, `tests/test_start_sync.py`, `tests/test_cli.py` | `services/util/tests/…`, `services/sync/tests/…` |
| `tests/helpers/dav_mock.py`, `test_compose_contract.py`, `test_architecture.py`, `test_env_values_never_written.py` | `tests/…` |
| `PANDA_SOURCE`, `PANDA_DRY_RUN`, `PANDA_VIDEO_MAX_MIB`, `PANDA_CREDENTIALS_FORMAT`, `/srv/panda`, `panda-start` | `SYNC_SOURCE`, `SYNC_DRY_RUN`, `VIDEO_MAX_MIB`, `SYNC_CREDENTIALS_FORMAT` (Wert `env`), `/srv/upb-sync`, `upb-sync-start`; `PANDA_COURSE` und die zwei Namen aus D77 bleiben |
| `<home>panda/`, `displayname panda`, `panda-calendar-v1`, `@panda-sync`, `DAV_USER=panda-sync` | `<home>upb-sync/`, `UPB Sync`, `upb-sync-calendar-v1`, `@upb-sync`, Vorschlag `upb-sync` (D147, provisorisch) |

Lesestand nach readability (D101 geprüft): `events/store.write` schreibt jeden Bestand zuerst nach
`state/events/<key>.json` (`{"version": 2, "events": …}`, Schlüssel `course-<id>`, `general-<sem>`,
`timetable-<sem>`), dann bytegleich nach `data/`; `state.json` hat Version 2 mit `manifest.courses.<id>.{path,url}`
und `manifest.activities.<id>.url`; Ablagesperre `state/.storage.lock`, Migration über `state/migration.json`. Der
Schnappschuss liest genau diese Teile mit dem strengen Leser (`events.model.from_json`, neu `state.parse`, aus
`state.load` herausgelöst) und erfüllt D101 unverändert.

### Commits

| Commit | Schritt |
|---|---|
| 7874616 | 1 `feat(compose)!: pass credentials as per-service environment and validate the env first` |
| f562705 | 1 Nachtrag `test(env): name the course check test without an old variable name` (RL8 zählt nur versionierte Dateien; vor dem Commit grün, danach rot) |
| 22823c2 | 2 `feat(state): record the scope of every sync run` |
| f639039 | 3 `feat(net): add the DAV rule set K1–K5 as a separate policy` |
| bdd6a40 | 4 `feat(calendar): map events to VEVENT resources` |
| 0a86b7b | 5 `feat(calendar): plan the reconciliation with deletion guards` |
| edd6b15 | 6 `feat(storage): add the calendar service lock and state` |
| 17d2362 | 7 `feat(calendar): discover and reconcile the CalDAV calendar` |
| 76de8f9 | 8 `feat(calendar): run calendar-sync as a background service` |
| 3c45d37 | 9 `feat(compose): add the calendar-sync service` |
| 6ed8cce | Befund der Radicale-Abnahme `fix(calendar): write one reconcile_end line for a round without change` |
| c828592 | 11 `test(calendar): add the throwaway Docker acceptance with Radicale` |
| 785ee5e | 10 `docs: describe the calendar setup` |
| d105923 | Abschluss (vor Review-Runde 1) |
| 56b8a28 | Review-Runde 1 `fix(calendar): address code review round 1` (F1–F4) |
| 480a71d | Review-Runde 1, Abnahme-Skript `test(calendar): start check C of the Radicale acceptance without containers of check B` |
| dieser Commit | Abschluss mit Review-Runde 1 |

### Rot/Grün je Schritt (beobachtet)

Rot: die neuen bzw. geänderten Tests im Wegwerf-Worktree des Vorgänger-Commits, dessen Quellen vor den
editierbaren Installationen im `PYTHONPATH`.

| Schritt | Rot | Grün |
|---|---|---|
| Basis fde5702 | — | Suite 2652 passed; `check` 0, `check-contracts` 0, `uv lock --offline --check` 0 |
| 1 | Sammelfehler `test_env_credentials`, `test_env_checks`, `test_validate_env` (Module fehlen); 18 failed / 168 passed in `test_compose_contract` (10), `test_env_values_never_written` (2), CS20-Spione in `test_start_sync` und `test_encoder_settings`, `test_cli` (2) | Suite 2762 passed |
| 2 | 5 failed / 200 passed (`test_state` 1, `test_cli` 4) | Suite 2773 passed; EC15-Schnappschuss nur `+ runs[].scope` |
| 3 | Sammelfehler `test_policy_dav` (`DavClient` fehlt) | 77 passed; Suite 2850 passed |
| 4 | `ModuleNotFoundError upb_sync_calendar_sync` (`test_ical`, `test_config`) | 34 passed; Suite 2884 passed |
| 5 | `ModuleNotFoundError …reconcile` | 68 passed (davon 40 Seeds × 100 Zufallslagen); Suite 2952 passed. Mutationsproben je Wächter: KH0 aus 45 failed, KH1a aus 41, KH2-Schwelle 42, Bestätigung immer 25, KH3 „Bestand weg“ aus 2, KH3 „Soll leer“ aus 37 |
| 6 | 22 failed (Funktionen und `lock.CALENDAR` fehlen) | 22 passed; Suite 2974 passed |
| 7 | Sammelfehler `test_dav`, `test_round` (`dav` fehlt) | 144 Kalendertests passed; Suite 3016 passed |
| 8 | 40 failed / 64 passed (`test_service`, `test_service_process`, `test_channels`, CS19-Kalender); der In-Prozess-Test mit SIGTERM ist dort abgewählt, weil er ohne Handler pytest beendet; CS16 besteht schon (Wächter) | 3059 passed + nachgezogener Zähler in `test_project_scripts` |
| 9 | 4 failed / 15 passed (`test_compose_contract`) | Suite 3062 passed |
| Befund 6ed8cce | 1 failed (`test_round_without_change_writes_exactly_one_reconcile_end_line…`) | Suite 3063 passed |
| 10 | — (Doku) | Referenzsuche: `DAV_SERVER`, `DAV_USER`, `DAV_PASSWORD` in README (4/1/2) und Vorlage (je 1); Suite 3063 passed |

Fehlerinjektion (Auftrag: Kill-Punkte statt Einzelfixes): `test_round.py` schneidet eine gemischte Runde (Anlegen,
Ändern, fremdes und veraltetes Löschen, neuer Bestand) an jeder Request-Grenze ab, vor und nach der Wirkung beim
Server; ein neuer Prozess läuft vom gespeicherten Dienststand weiter und erreicht in höchstens drei Runden genau die
Soll-Menge (kein Duplikat, kein verlorenes Soll, nichts Fremdes, jeder Schreibzugriff mit genau einer Bedingung).
Dazu ein Abbruch in `os.replace` beim Speichern des Dienststands und der Planer-Sweep über 4000 Zufallslagen.

### Abnahme

- **Suite** (`PYTHONDONTWRITEBYTECODE=1 uv run --offline --no-sync --no-env-file pytest -q -p no:cacheprovider`) auf
  785ee5e: 3063 passed in 234 s. `scripts/dev/rename_to_english.py check` 0 findings, `check-contracts` 0 findings,
  `uv lock --offline --check` 0, `git diff --check` sauber.
- **Docker-Gate Schritt 1** (`acceptance.py env-gate`) auf 7874616 und erneut auf 785ee5e: je 54 passed, 0 failed.
  Erwartung je Fall = Ergebnis von `load_operator_env` (fde5702) auf der Vorlagen-Grammatik, vor dessen Entfernen
  für alle neun Fälle geprüft (gleich). Ergebnis je Zeichen in `sync` (`IMT_PASS`) und im Empfänger von
  `DAV_PASSWORD` (Schritt 1: `validate-env`, denn `calendar-sync` gab es noch nicht; danach in `calendar-sync`,
  Prüfung G unten), jeweils `read_only`:

  | Fall | `$$` | `\"` | `\\` | `#` | `'` | Leerzeichen | `=` | `ü` | alle zusammen |
  |---|---|---|---|---|---|---|---|---|---|
  | `IMT_PASS` in `sync` | gleich | gleich | gleich | gleich | gleich | gleich | gleich | gleich | gleich |
  | `DAV_PASSWORD` | gleich | gleich | gleich | gleich | gleich | gleich | gleich | gleich | gleich |

  Punkt 5: `config --quiet` 0, `up -d` 0, `validate-env` Exit 0 mit `OK DAV_*: calendar disabled`, `sync` gestartet
  (Exit 1: `uni-web` ohne Netz), `encode-videos` läuft. Punkt 6: 0 Dienste mit `env_file`, `.env`-Mount oder
  `secrets`. Punkt 7: leeres `IMT_PASS` und `DAV_SERVER=http://…` je `up` Exit 1, `validate-env` Exit 4, Zeile nennt
  die Variable, 0 abhängige Dienste gestartet, 0 Treffer des synthetischen Werts.
- **Radicale-Abnahme** (`acceptance.py radicale`) auf 785ee5e: 27 passed, 0 failed (erster Lauf auf 3c45d37: 25/1,
  Befund oben). Radicale 3.9.0 aus PyPI in einem Wegwerf-Image, nur `ssl = True`, Zertifikat für
  `dav.upb-sync.test` von einer zur Laufzeit erzeugten Wegwerf-CA; die CA nur im Trust-Store (`certifi`, den httpx
  mit `trust_env=False` nutzt) eines Wegwerf-Images von `calendar-sync`; internes Compose-Netz nur für diese beiden;
  `sync` mit `network_mode: none`; synthetischer Nutzer und Passwort mit `$ " \ # ' = ü` und Leerzeichen.
  - A `docker compose config --quiet` → 0.
  - B ohne `DAV_*`: genau eine Zeile `calendar_disabled`, nach 2 min Startzähler 0, kein Log, `stop` → Exit 0.
  - C nur `DAV_USER`: `validate-env` Exit 4, Zeilen für `DAV_SERVER` und `DAV_PASSWORD`, kein Dienst gestartet.
  - D `DAV_SERVER=http://…`: `validate-env` Exit 4 nennt die Variable; mit `--no-deps` `Restarting` (7 Neustarts,
    Exit 4), keine Logdatei.
  - E Image ohne Wegwerf-CA: `net_error`, kein Kalender angelegt (TLS-Prüfung greift, kein Abschalten).
  - F mit CA: `calendar_created`, `reconcile_end complete`; 5 von 5 Terminen mit Zeitpunkt als Ressource (der
    `unknown` entfällt); Kalender „UPB Sync“ nur VEVENT; `SUMMARY` mit Kursname, ganztägig mit `VALUE=DATE`,
    `TZID=Europe/Berlin` auch für die mehrdeutige Ortszeit; Dienststand mit 5 Einträgen, 0 ohne ETag (Radicale
    liefert starke ETags, V2); ein von Hand angelegter Fremdtermin ist nach der nächsten Runde weg, eigene bleiben;
    zweiter Start ohne Änderung: nur `K1` und `K3`, genau eine `reconcile_end`-Zeile.
  - G Container read-only, `1000:1000`, nur `/srv/upb-sync/logs` und `/srv/upb-sync/state`; synthetisches
    `DAV_PASSWORD`, `DAV_USER`, Basic-Wert und Host in Logs und Dienststand: 7 Dateien, 0 Treffer (roh, Base64,
    hex, URL); `DAV_PASSWORD` in `calendar-sync` „gleich“ und `read_only`.
- **Geholt:** Radicale 3.9.0 per `pip` im Wegwerf-Build (PyPI; vorher `pip index versions radicale`); Basisimages
  nur per Digest aufgelöst (`python:3.14-slim-trixie`, `ghcr.io/astral-sh/uv:0.13.6`, `docker/dockerfile:1`), Pakete
  der Projekt-Images über den uv-Cache-Mount. Aufgeräumt nach jedem Lauf: 0 Container, Volumes, Netze und Images
  mit Präfix `upbcsaccept`, keine `/tmp/upb-cs-accept-*`; Nutzer-Images und -Volumes nicht berührt.

### Abweichungen vom Plan

- **Policy getrennt statt Parameter:** `policy.check_dav` und `DavClient` sind eigene Funktionen bzw. Klassen neben
  `policy.check` und `PolicyClient`; beide teilen nur Transport und Antwortleser. Die Regelsätze sind so per
  Konstruktion disjunkt (CS9). Der `DavClient` lehnt zusätzlich jeden Pfad ab, den der URL-Parser verändern würde.
- **Dienstordner ab Schritt 4:** RL7 verlangt für jeden versionierten Dienstordner `Dockerfile`, Ignore-Datei und
  `compose.yaml`; sie entstanden mit dem Member in Schritt 4, eingebunden wurde die Dienstdatei erst in Schritt 9.
- **`validate-env` ohne `user:`:** läuft als Image-Nutzer `upb-sync` (1000). Mit `user: "${SYNC_UID…}"` würde ein
  ungültiges `SYNC_UID` den Container schon vor der Meldung scheitern lassen.
- **Gate-Empfänger für `DAV_PASSWORD` in Schritt 1:** `validate-env` (gleicher Ausdruck `${DAV_PASSWORD:-}`);
  in `calendar-sync` selbst geprüft in der Radicale-Abnahme (G).
- **Dienststand:** `items` und `deferred` nach Ressourcenname `<32 hex>.ics` statt 32 Hex; `deferred` kann fremde
  Namen enthalten (KH3 bei leerer Soll-Menge stellt auch Fremdes zurück), geprüft als Pfadsegment ≤ 255 Zeichen.
- **Runde:** jede Runde prüft die gemerkte Kalender-URL mit K1 (so ergeben sich die „2 Requests“ der stündlichen
  Runde) und entdeckt bei 404 neu; KH0/KH1a, Status `deferred` und Form von `reconcile_end` nach D149.
- **`IMT_USER`** mit Mindestlänge in `validate-env` (D148).
- **Tests:** CalDAV-Mock als Handler für `httpx.MockTransport` (im Prozess) und hinter einem lokalen HTTP-Server
  (Prozesstests über `RedirectingTransport`); dafür nimmt `service.main` optional einen Transport (Test-Naht, der
  Konsoleneinstieg ruft `main()` ohne). CS6-Rundenteil in `test_round.py`, CS14 in `test_calendar_state.py`.
- **Plan selbst** (Namen in §3–§13) unverändert; die Zuordnung oben gilt. spec §5.5 und request-policy §2.7 nennen
  `<home>upb-sync/` und `UPB Sync` (D147).

### Provisorische Annahmen des Root (Blocker-Regel 2026-11-04)

- D147 Namen mit Projektbedeutung im Kalender (Empfehlung repo-layout §12.2 umgesetzt).
- D148 `IMT_USER` mit Mindestlänge in `validate-env`.
- D149 Ausformung der Kalenderrunde (KH0/KH1a ohne Eintrag im Dienststand, Status und Backoff, K1 je Runde,
  `reconcile_end`).

### Nutzerentscheidungen

Keine neuen. Live L1–L4 gegen den eigenen Radicale bleiben Operatoraufgabe (README „Kalender (CalDAV)“), O21 bleibt
bis dahin offen; lokal mit Radicale 3.9.0 bestätigt: `current-user-principal` auf `/`, `calendar-home-set`,
MKCALENDAR 201, PROPFIND `Depth: 1` mit `getetag`, starke ETags auf PUT, Basic über TLS.

### Review-Runden

**Runde 1** (Claude-Ersatzreviewer, Skill `lucas-review`, nach D71/D62, weil Codex bis 2026-11-05 15:30 gesperrt war; Urteil „freigabefähig“; Befunde `.local/agents/reviews/calendar-sync-r1.json`), alle behoben in
56b8a28, Tests jeweils zuerst (rot auf d105923: 13 failed / 52 passed in `test_acceptance_harness.py`,
`test_dav.py`, `test_round.py`):

| # | Schwere | Befund | Behebung |
|---|---|---|---|
| F1 | medium | `env-gate` überschrieb Wegwerf-Images nur für vier Dienste; `compose build`, `up -d` und `down --rmi all` bauten und löschten damit den Produktionstag `upb-sync-calendar-sync:local` | `throwaway_overrides` leitet je Dienst mit `build:` (aus `docker compose config`) einen Wegwerf-Tag ab, auch für künftige Dienste; `check_throwaway` bricht vor jedem Build ab, wenn ein gebauter Dienst noch einen Produktionstag hätte. Tests: alle Dienste mit `build:`, Zusatz-Images des Modus `radicale`, Abbruch, neuer Dienst (6 Tests). Folge des Befunds: Die Läufe auf 785ee5e bauten und entfernten `upb-sync-calendar-sync:local`; diesen Tag gab es vor dem Paket nicht (Liste bei Arbeitsbeginn ohne `upb-sync*`), Nutzer-Images waren nicht betroffen |
| F2 | low | MKCALENDAR nach einem 404 hinter einer Umleitung der Kalender-URL möglich | K1 auf `<home>upb-sync/` muss ohne Umleitung antworten, sonst `dav_discovery_failed`; erst ein 404 auf genau dieser URL erlaubt K2. Test mit Umleitung auf einen 404-Pfad: kein MKCALENDAR |
| F3 | low | `isdigit()` vor `int()` in `retry_after` und der Statuszeile | nur ASCII-Ziffern (`[0-9]{1,10}` bzw. `[1-5][0-9]{2}`). Tests mit `²`, `١٢`, `٢٠٠`, `2000` |
| F4 | low | Fremde Namen außerhalb der Pfadregel wurden zum DELETE geplant, von der Policy abgelehnt und lösten ab drei KH4 in jeder Runde aus | `policy.dav_path_valid` (Pfadregel §1.3 allein); solche fremden Ressourcen plant die Runde nicht, sie zählen nicht für KH4; je Runde eine Warnzeile `step=foreign_unremovable` mit `count`. Test: drei solche Namen und ein löschbarer, zwei Runden `complete`, nur der löschbare gelöscht, je Runde eine Warnung mit `count=3` |

Grün: Suite 3085 passed (56b8a28; danach nur Testname und Wortliste geändert), `check` 0, `check-contracts` 0,
`uv lock --offline --check` 0. Abnahme erneut: `env-gate` auf 56b8a28 54 passed, 0 failed; `radicale` auf 56b8a28
26 passed, 1 failed: Prüfung C sah den beendeten Container `initialize-storage` aus Prüfung B; das Skript entfernt
seitdem alle Container von B (480a71d), danach `radicale` auf 480a71d 27 passed, 0 failed. Alle Builds der Läufe
heißen `upbcsaccept<id>-<dienst>:throwaway`; Liste der Images `upb-sync*`/`panda-sync*` vor und nach den Läufen
gleich (`panda-sync:local`, drei `panda-sync:ap-*`), keine Volumes `panda_*`/`upb-sync_*` berührt, danach 0
Container, Volumes, Netze und Images `upbcsaccept*`.

**Runde 2** (Claude-Ersatzreviewer, Skill `lucas-review`, nach D71/D62, weil Codex bis 2026-11-05 15:30 gesperrt
war; Urteil „freigabefähig“): F1–F4 bestätigt behoben. Der Reviewer wiederholte beide Abnahmemodi: `env-gate`
54 passed, 0 failed; `radicale` 27 passed, 0 failed; Liste der Nutzer-Images vor und nach den Läufen unverändert.
Ein Befund:

| # | Schwere | Befund | Behebung |
|---|---|---|---|
| F5 | low | Diese Datei nannte als Reviewer von Runde 1 „Codex“; es war der Claude-Ersatzreviewer nach D71/D62 | Angabe bei Runde 1 berichtigt, Runde 2 mit derselben Angabe (nur Doku) |
