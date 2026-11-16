# Plan paul-modules — Credits, Modul und geschätzter Wochenaufwand je Kurs aus PAUL

Paket `paul-modules`, Branch `feat/paul-modules`, Basis `08d292f` (Tag `pkg/paul-modules/start`). Status: **Umgesetzt; L-MOD3 Runde 3 bestanden; Codereview Runde 1 freigabefähig, Befunde low behoben.**

## Auftrag

- Nutzer (Chat, 2026-11-16, über den Root): „Können wir zuverlässig herausfinden wie viel ECTS die Kurse geben? Dann
  könnten wir das nutzen um einzuschätzen wie viel Zeit wir für die Kurse einplanen können.“
- Nutzer (2026-11-16, Auswahl, nachdem der Root die PAUL-Seiten gezeigt hatte): „Credits + Aufwand je Kurs
  (Recommended)“ — je Kurs Credits, Modul und geschätzter Wochenaufwand in der Ablage (z. B. in einer Kursübersicht),
  berechnet als Credits × Stunden je Credit ÷ Dauer in Semestern ÷ Vorlesungswochen, dazu eine Semesterübersicht mit
  der Summe.
- Root (2026-11-16): Beleg `samples/live-2026-11-16/paul-modules/` (redigiert). Offene Punkte mit Belegen klären:
  Stunden je Credit (amtlich, sonst 30 h als Annahme, nur im Code änderbar), mehrsemestrige Module, Module mit
  mehreren Kursen, Wahlkurse, Module ohne PANDA-Kurs, PANDA-Kurse ohne Modul („unbekannt“), Nebenfach, Abschluss- und
  Projektmodule, Ort in der Ablage, Abrufzeitpunkt und Grenzen (1 MYMODULES + ≤ N MODULEDETAILS über Links desselben
  Laufs), Nebenwirkungen. Erst Plan samt Vertragsentwurf, Commit, dann **Halt bis zum Review**.

## Befund

Material: `samples/live-2026-11-16/paul-modules/` (`mymodules.html`, `moduledetails_0..2.html`, redigiert; Werte von
`-N`/`-A` und Personennamen ersetzt), zum Vergleich die Menüs in `samples/live-2026-11-16/paul/*.html` und
`samples/live-2026-11-08/paul/*.html`. Werkzeuge: `grep`/`sed` und kleine Auswertungen außerhalb des Repos.

### Stunden je Credit (amtlich)

- Allgemeine Bestimmungen für die Bachelorstudiengänge der Fakultät EIM, AM.Uni.PB 31.24 vom 24.05.2024, § 6 Abs. 2:
  „Ein LP entspricht einer Arbeitsbelastung von durchschnittlich 30 Stunden. Ein Semester umfasst in der Regel 30 LP
  und somit einen Arbeitsaufwand von 900 Stunden.“
  (<https://digital.ub.uni-paderborn.de/hs/download/pdf/7542240?originalFilename=true>, Informatik B.Sc. V5, verlinkt
  auf <https://cs.uni-paderborn.de/studium/pruefungsangelegenheiten>; abgerufen 2026-11-16)
- Prüfungsordnung Bachelor Informatik (V4), AM.Uni.PB 43.17 vom 16.06.2017, § 5 Abs. 3: „Ein LP entspricht einem
  Arbeitsaufwand von durchschnittlich 30 Stunden.“
  (<https://digital.ub.uni-paderborn.de/hs/download/pdf/2471111?originalFilename=true>, abgerufen 2026-11-16). Der
  PAUL-Kontext im Material lautet „Informatik Bachelor v4“.
- Gleicher Wortlaut in den AB Maschinenbau/WiIng/CIW, AM 39.25 vom 20.05.2025. Keine der Ordnungen sagt etwas zu
  Vorlesungswochen oder zur Verteilung mehrsemestriger Module.
- Folge: **30 h je Credit** ist belegt (Konstante im Code, keine Konfiguration).

### Modulübersicht `MYMODULES` (Vorlage `mymodules.htm`, Menü `000458`)

- Menülink „Modulübersicht“ `-N<Sitzung>,-N000458,` steht im Menü jeder angemeldeten Seite (2026-11-08: Startseite,
  C3, C4; 2026-11-16: Stundenplan, Monat, Moduldetails). Gleiche Form wie der Menülink von C3.
- Überschrift `h1` „Module von <Name>“ — **Name der angemeldeten Person**; wird nie gelesen, gespeichert oder geloggt.
- Formular `semesterchange` (POST „Aktualisieren“, `ARGUMENTS=sessionno,menuno,semester`) mit `select#semester`:
  `<Alle>` (Wert 999), dann SS 2027, **WS 2026/27 (ausgewählt)**, SS 2026 … WS 2012/13. Der `onchange` baut
  `reloadpage.createUrlAndReload(…,'MYMODULES',<Sitzung>,'000458','-N'+Wert)`, also vermutlich GET mit `-N<Semester-ID>` [V]; der Root beobachtete live den POST-Weg (L-MOD2).
- Tabelle `table.nb.list`: Kopf genau „Nr.“, „Name“, „Modulverantwortliche“, „Credits“ (davor eine leere
  Logo-Spalte). Je Zeile `td.rw-mod-no` (z. B. `M.079.4067`, `A.079.2910`), `td.rw-mod-name` mit **einem**
  `MODULEDETAILS`-Link (`ARGUMENTS=-N<Sitzung>,-N000458,-N<…>,-A<…>`, beide Werte im Material ersetzt),
  `td.rw-mod-prof` (Personen; nicht gelesen), `td.rw-mod-credits` („ 6,0“, „15,0“).
- **Live-Check L-MOD1 (Root, 2026-11-16):** `ARGUMENTS` der `MODULEDETAILS`-Links =
  `-N<15 Ziffern>,-N<6 Ziffern>,-N<15 Ziffern>,-A<428 Zeichen>`; der `-A`-Wert besteht nur aus Buchstaben, Ziffern und
  `-` (undurchsichtiger Blob, Länge in der ersten Zeile 428, Schwankung erwartet). Er überschreitet die allgemeine
  Grenze von 40 Zeichen je Element (`PAUL_ARGUMENTS`, `net/rules.py:90`).
- **16 Zeilen für „WS 2026/27“ mit zusammen 129 Credits** (u. a. Bachelor-Abschlussarbeit 15, Project Group 20,
  Analysis, Lineare Algebra, Nebenfach-Module B1 10 und A1 8). Das ist kein Semesterumfang (Regel: 30 LP).
- **Live-Check L-MOD2 (Root, 2026-11-16):** Ohne Wahl ist „WS 2026/27“ vorausgewählt (16 Zeilen). Zeilen und
  Credit-Summen je Semesterwahl: `<Alle>` 31 / 253, SS 2027 16 / 129, WS 2026/27 16 / 129, SS 2026 14 / 117. Die
  Semesterwahl ist ein POST-Formular. Folgerung: Die Liste hängt nur teilweise vom Semester ab; laufende und
  angemeldete Module erscheinen in mehreren Semestern. **Die Summe der Liste ist keine Semesterlast**; welche Module
  ein Semester belasten, muss aus anderer Quelle kommen (Design: PANDA-Kurse des Semesters).
- Andere Links der Seite: nur Menü (u. a. `REGISTRATION`, `MYREGISTRATIONS`, `EXAMREGISTRATION`, `ACTION`,
  `LOGOUT`), Fuß (`EXTERNALPAGES`), Sprache (`CHANGELANGUAGE`). Keine An- oder Abmeldelinks im Inhalt.

### Moduldetails `MODULEDETAILS` (Vorlage `moduledetails.htm`)

- `h1` = `<Modulnummer>&nbsp;<Modulname>`; Text „Sie sind angemeldet!“; Link „Schließen“ zurück auf `MYMODULES` mit
  `-N<…>` (Semester; nie gefolgt).
- Kopfblock mit `<b>Label: </b>` und Wert bis `<br />`: „Kontext“ (Studiengang „Informatik Bachelor v4“ in
  `span.breadcrumb-study`, Pfad als `span[title]` in `nav.breadcrumb`, z. B. „Hauptfach › Abschlussarbeit“ oder
  „Nebenfach/Studium Generale › Nebenfach › Psychologie für Informatik Bachelor v4 › Pflichtmodul“), „Modulverantwortliche“
  (`span#dozenten`, Personen; nicht gelesen), „Anzeige im Stundenplan“ (`A.079.3910`, `B1`, `A1`), **„Dauer“** (1, 2,
  4), **„Anzahl Wahlkurse“** (0, 1), **„Credits“** (15,0; 10,0; 8,0 — gleich der Zeile in `MYMODULES`).
- Tabellen „Anmeldefristen WS 2026/27“ und „… SS 2027“ (Phase, Block, Anmeldung von | bis, Ende Abmeldung). Nicht Teil
  dieses Pakets (die Fristen-Regeln decken die allgemeinen Phasen ab).
- Tabelle „Kurse“ (fehlt bei der Abschlussarbeit): Kopfzeile Nummer, Name, Pflicht, Semester, Credits. Je
  **Kurselement** eine Zeile `tr.tbsubhead` mit `td.rw-detail-courseno` (`K.052.40501`), `rw-detail-name`,
  `rw-detail-mandatory` („Ja“/„Nein“), `rw-detail-credits` („2,0“, „0,0“); darunter null oder mehr Zeilen `tr.tbdata` mit
  der **Lehrveranstaltung**: Linktext `L.052.12010`, Titel, Semester („WS 2026/27“, „SS 2026“), alle drei als
  `COURSEDETAILS`-Links (gesperrt, C6; nie gefolgt).
  - B1 (Dauer 2, 1 Wahlkurs, 10 Credits): K-Credits 2 (Pflicht) + 2 / 2 (zwei Wahl-Elemente, „Nein“) + 4 (Pflicht) —
    die K-Credits ergeben nicht die Modul-Credits (2 + 2 + 4 = 8 ≠ 10). A1 (Dauer 4): 2 + 4 + 2 = 8 = Modul.
  - Unter einem Kurselement stehen auch zwei Lehrveranstaltungen (A1.II: zwei Übungen, beide „SS 2026“), oder keine.
    Ob die Liste das Angebot oder die eigene Belegung zeigt, ist offen [V].
- Tabellen „Leistungen“ und „Modulabschlussprüfungen“ (Prüfungsart, Gewichtung, Termine „k.Terminbuchung“, Lehrende als
  Personen) — nicht Teil dieses Pakets.
- Formular `moduleform` (POST) ohne Felder und ohne Schaltfläche im Inhalt; wird nie abgeschickt. Die Notiz nennt den
  Link „Abmelden“, auf der Seite gibt es ihn nicht (geprüft: im Inhalt nur `MYMODULES` und `COURSEDETAILS`).
- Informatik-Modul (`moduledetails_rwce.html`, vom Root nachgereicht): M.079.4067 Real World Crypto Engineering,
  Kontext „Computer Science Master v1 › Focus Area › Security“, Dauer 1, Wahlkurse 0, Credits 6,0; Kurs-Tabelle mit
  einem Kurselement `K.079.40671` (Pflicht „Ja“, **Credits „0,0“**) und darunter `L.079.05704` „Real World Crypto
  Engineering(in English)“, „WS 2026/27“ — gleiche Struktur wie die Nebenfach-Seiten; die LV-Nummer ist die des
  PANDA-Kurznamens. Folgerung: Kurselement-Credits sind nicht verlässlich (hier 0,0 bei 6 Modul-Credits, bei B1 Summe
  ≠ Modul); sie werden weder gerechnet noch angezeigt.
- Die Kontexte eines Kontos umfassen mehrere Studiengänge (hier „Informatik Bachelor v4“ und „Computer Science Master
  v1“).

### PANDA ↔ PAUL

- PANDA-Kurznamen beginnen mit der LV-Nummer (`L.079.05704 Real World Crypto Engineering`); heute ordnet `_courses`
  (`paul.py`) Prüfungen über die LV-Nummer im Kurznamen zu (spec §4.2, [V, O7]). Die Modulseiten nennen LV-Nummern nur
  in der Kurs-Tabelle der Moduldetails; `MYMODULES` nennt nur Modulnummern. Eine Zuordnung Kurs → Modul braucht also
  die Detailseite jedes Moduls.

### Vorlesungswochen

- Uni-Web liefert je Semester „Vorlesungszeit“ und für das WS „Vorlesungsfreie Zeit (Weihnachten)“
  (`uni_web_pages.read_events`, Merker `lecture-period`, `lecture-free-christmas`; im Fixture
  `tests/fixtures/uniweb/termine.html`: WS 2026/27 12.10.2026–05.02.2027, Weihnachten 23.12.2026–06.01.2027; SS 2027
  05.04.2027–16.07.2027). Im State steht nur die Vorlesungszeit, `fetches['uni-web']['lecture_periods'][<sem>]` =
  `{begin, end}` (`uni_web.py:142`); die Weihnachtspause steht nur als Termin `uni-web:<sem>:lecture-free-christmas`
  im Bestand `general-<sem>` (`uni_web.py:147-150`).
- Reihenfolge im Lauf: PANDA, PAUL, Uni-Web (`cli.py:39`). PAUL sieht also das Manifest dieses Laufs und die
  Uni-Web-Daten des Vorlaufs.

### Ablage heute (Code)

- `general/` liegt außerhalb des Manifests. `events.md` schreibt `store.write` über `storage.put(path, text|None)`
  (`events/store.py:86-89`, `storage.py:433-443`): atomar, nur bei geänderten Bytes, `None` entfernt die Datei.
- Die Semesterlöschung kennt in `general/` nur `events.json`, `events.md`, `timetable.json` (`deletion.py:546-547`);
  alles andere gilt als `foreign_content` und hält den Ordner.
- Kursordnername = letztes Segment von `manifest.courses[<id>].path` (`paths.course_name`, LV-Nummer am Anfang
  entfernt); `shortname` steht im Manifest.

### Nebenwirkungen (Ansehen von MYMODULES und MODULEDETAILS)

- CampusNet ist Closed Source; kein Code, keine Doku. Beide Seiten sind reine Ansichten; ihre Formulare werden nie
  abgeschickt, `COURSEDETAILS` und „Schließen“ nie aufgerufen. Der Menülink „Modulübersicht“ ist auf allen Seiten
  beider Tage gleich (`-N<Sitzung>,-N000458,`), auch nach dem Besuch von Modulseiten am 2026-11-16 — keine sichtbar
  gespeicherte Semesterwahl (der Sync sendet ohnehin keine). Bewertung wie N-61/N-62: Ansehen, Grundlast nach A1; ein
  etwa gemerkter Zustand wäre ein technischer Merker nach D46 [V].

## Design

### Abruf (D564)

1. Nach den Sitzungen, im selben PAUL-Lauf, nur wenn die Anmeldung gelang: **C10** GET `MYMODULES`, `ARGUMENTS` genau
   `-N<eigene>,-N000458,` (gleich gebaut wie C3 und gleich dem Menülink „Modulübersicht“), einmal je Lauf. Keine
   Semesterwahl, kein POST.
2. Die Seite wird strukturell geprüft (unten). Das ausgewählte Semester muss das aktuelle Semester des Laufs sein
   (Name aus `semester_head`), sonst unbekannt. Andere Semester werden nicht gewählt (Semesterwahl wäre ein POST, und
   die Listen überschneiden sich weitgehend, L-MOD2).
3. **C11** GET `MODULEDETAILS` je Zeile, `ARGUMENTS` unverändert aus dem Namenslink dieser Zeile der C10-Seite
   desselben Laufs (Herkunft registriert wie C7, `context.remember_link`, `Origin(rule='C10')`), Form
   genau `-N<eigene>,-N000458,-N<15 Ziffern>,-A<Blob>` mit Blob `[A-Za-z0-9-]{16,2048}` (L-MOD1: 428 beobachtet;
   Obergrenze großzügig, aber endlich). **Enge Ausnahme** zur allgemeinen Grenze von 40 Zeichen je Element
   (`PAUL_ARGUMENTS`, `net/rules.py:90`): nur für C11, nur dieses vierte Element, nur diese Zeichenklasse, nur mit
   registrierter Herkunft aus der C10-Seite desselben Laufs; jede andere PAUL-Regel behält die 40 Zeichen.
   **Secret-Register (Review PM-R2):** Für jede Zeile kommen beim Lesen der C10-Seite, vor dem ersten C11, drei Werte
   einzeln ins Register (`environment.register.remember`): der ganze Link, das dritte `-N`-Element (15 Ziffern,
   vermutlich eine Personen- oder Studierendennummer wie `-N<Ziffern>` in C8 [V]) und **der `-A`-Blob selbst** (ohne
   `-A`). Nur der Link allein schützt den Blob nicht (Codex-Nachstellung: isolierter Blob nicht erkannt). Das Register
   erkennt jeden Wert auch kodiert (Prozent-, HTML-, JSON-, Base64-Sicht, `secret/register.py`). Mindestlänge: Der Blob
   muss mindestens 16 Zeichen haben (Regel und Parser, `[A-Za-z0-9-]{16,2048}`), damit `SecretTooShort` (unter 4 Byte,
   `register.py:29-35`) nicht eintreten kann; ein kürzerer Blob oder ein anderes drittes Element macht die C10-Seite
   unbekannt (`paul_modules_unknown`), bevor ein Wert registriert oder ein C11 gesendet wird. Keiner der Werte erscheint
   in Log oder Datei.
   Jede Zeile genau einmal, in Tabellenfolge. Umsetzung wie C8/C9 (`net/rules.py:491-498`): `PaulSession(menu='000458')`,
   `FromOrigin({'C10'})` und genaue `ARGUMENTS`-Form; C10 mit genauer Form `-N\d{15},-N000458,`, damit das sonst
   erlaubte Zusatzelement `-N<Ziffern>` (`net/policy.py:22`) nicht greift.
4. **Obergrenze:** höchstens 60 C11 je Lauf. Hat die C10-Seite mehr Zeilen, wird kein C11 gesendet und der Bereich ist
   unvollständig (`paul_modules_unknown`).
5. **Alles oder nichts:** Scheitert C10 oder eine C11-Seite (Status, Vorlage, Struktur, Credits ≠ Zeile, Modulnummer ≠
   Zeile), endet der Abruf; keine weiteren C11, Bereich `paul:modules` unvollständig, die vorhandene Übersicht bleibt
   unverändert. Netzfehler ebenso, mit `NET_ERROR`-Behandlung wie bei C3.
6. Takt: Standard ein Lauf täglich (spec §1, D190); 1 + N Requests (Material: 17) je Lauf. Kein Zwischenspeicher.

### Strukturprüfung

- **C10 (Review PM-R1: vollständige Klassifikation):** Vorlage `mymodules.htm` (wie `page`); `select#semester` mit
  genau einer gewählten Option (`<Alle>` wird übergangen), Name = aktuelles Semester. Die Modultabelle ist genau eine
  `table` im Inhaltsbereich, die einen `MODULEDETAILS`-Link oder den Kopf enthält; sonst unbekannt. In ihr wird jedes
  Element klassifiziert, nichts übersprungen:
  - genau ein `thead` mit genau einer Zeile `tr.tbsubhead` und genau den Kopfzellen (leere Logo-Zelle, „Nr.“, „Name“,
    „Modulverantwortliche“, „Credits“), genau ein `tbody`; sonst kein Kind der Tabelle außer Leerraum und Kommentaren;
  - im `tbody` nur Zeilen mit Klasse genau `tbdata` (Leerraum in `class` egal) und sonst nur Leerraum und Kommentare;
    jede andere Zeilenklasse, ein Element, das keine Zeile ist, oder Text → unbekannt;
  - jede Zeile genau fünf `td` mit den `headers`/Klassen der Beobachtung (`rw-mod-logo` leer, `rw-mod-no`,
    `rw-mod-name`, `rw-mod-prof`, `rw-mod-credits`); Nummer `[A-Z]\.[0-9]{3}\.[0-9]{4}`, eindeutig; im Namensfeld
    genau ein Link, dessen URL die C11-Form erfüllt, und kein weiterer Text außerhalb des Links; Credits
    `[0-9]{1,3},[0-9]` (Dezimal, nie `float`); die Zelle `rw-mod-prof` wird nur auf ihre Existenz geprüft, ihr Inhalt
    nie gelesen;
  - seitenweit: Zahl der `MODULEDETAILS`-Links im Inhaltsbereich = Zahl der Zeilen (kein Link außerhalb der Tabelle).
  - **Leere Liste:** Eine Tabelle ohne Zeile gilt als unbekannt (`paul_modules_unknown`), die vorhandene Datei bleibt.
    Begründung: Ein angemeldetes Konto ohne ein einziges Modul im laufenden Semester ist unplausibel (Material: 16
    Zeilen, L-MOD2: 14–31 je Semester), eine geänderte Darstellung dagegen möglich; konservativ ist „unvollständig“.
  - `h1` (Name der Person) wird nicht gelesen.
- **C11:** Vorlage `moduledetails.htm`; `h1` beginnt mit der Modulnummer der Zeile; Labels „Dauer“ (Ganzzahl 1–8),
  „Anzahl Wahlkurse“ (Ganzzahl ≥ 0), „Credits“ (gleich der Zeile) je genau einmal; Kontext: Text von
  `span.breadcrumb-study` und die `span[title]` des Brotkrumenpfads ohne das letzte Element (die Modulzeile).
  Tabelle „Kurse“ optional; wenn vorhanden: Kopf genau wie oben; Zeilen nur `tr.tbsubhead` (Kurselement: `K.` +
  Nummer, Name, „Ja“/„Nein“, Credits `[0-9]{1,3},[0-9]` oder leer; Logo- und letzte Zelle leer, Semesterzelle leer
  oder `[0-9]{1,2}`, PMC-1) und darunter `tr.tbdata` (LV: Linktext
  `L\.[0-9]{3}\.[0-9]{5,6}` (sechsstellig: L-MOD3), Titel, Semester nach `semester_head` oder leer; letzte Zelle leer oder
  genau der Link „Verbundene Veranstaltungen“ auf `COURSEOFFERINGCLUSTER`, L-MOD3). Eine LV-Zeile vor dem ersten Kurselement,
  eine unbekannte Zeilenklasse oder Zellzahl → unbekannt.

### Zuordnung und Rechnung (D565)

Nur für das **aktuelle Semester** `S` (das auf der C10-Seite ausgewählte). PANDA-Kurse späterer Semester bekommen
keine Übersicht; ein Folgepaket kann das ergänzen, falls nötig (die Moduldetails selbst hängen nicht vom Semester ab,
aber nur für `S` ist die gelesene Liste die von PAUL gezeigte).

- **Kurse:** jeder Manifest-Kurs mit `semester == S`. LV-Nummern = alle Treffer `L\.[0-9]{3}\.[0-9]{5,6}` im Kurznamen.
  Module des Kurses = alle Module, deren Kurs-Tabelle eine dieser LV-Nummern nennt (das Semester der LV-Zeile zählt
  nicht, weil offen ist, ob es Angebot oder Belegung ist).
  - kein Treffer (keine LV-Nummer oder kein Modul nennt sie) → Modul „unbekannt“;
  - genau ein Modul → zugeordnet; Rolle = Kurselement (`K.`-Nummer, Name, Pflicht „Ja“/„Nein“), ohne dessen Credits;
  - mehrere Module (dieselbe LV in zwei eigenen Modulen, z. B. Nebenfach und Studium Generale) → „mehrdeutig“, alle
    Kandidaten genannt.
- **Module des Semesters** = Module mit mindestens einem eindeutig zugeordneten PANDA-Kurs aus `S`. Nur sie gehen in
  die Teilsumme. Begründung: Die PAUL-Liste umfasst auch laufende Module aus mehreren Semestern (Befund, 129 Credits, L-MOD2); die
  PANDA-Einschreibung ist der einzige Beleg „läuft in diesem Semester“.
- **Rechnung je Modul:** `h_sem = Credits × 30 ÷ Dauer`, `h_woche = h_sem ÷ W(S)`. Dezimalrechnung, Anzeige auf eine
  Nachkommastelle, deutsches Komma.
  - **Mehrsemestrige Module (Dauer > 1):** gleichmäßig verteilt (Nutzerformel). Grenze: Wie viel davon tatsächlich in
    `S` fällt, sagt PAUL nicht.
  - **Mehrere PANDA-Kurse eines Moduls:** das Modul zählt einmal; jede Kurszeile zeigt den Modulwert mit dem Hinweis
    „Modulwert, geteilt mit „<anderer Kurs>““. Die Kurselement-Credits werden weder gerechnet noch gezeigt (Befund: 0,0 bei
    RWCE, Summe ≠ Modul bei B1).
  - **Wahlkurse:** „Anzahl Wahlkurse“ und Pflicht/Wahl nur angezeigt; die Rechnung nutzt die Modul-Credits.
  - **Abschluss- und Projektmodule:** keine Sonderregel. Ohne PANDA-Kurs in `S` stehen sie unter „Nicht in der
    Teilsumme“ (bekannte Grenze: eine laufende Abschlussarbeit fehlt in der Teilsumme).
- **Teilsumme (Review PM-R3):** Die Zahl heißt in der Datei überall „Teilsumme der eindeutig zugeordneten Module“,
  direkt an der Zahl, nie nur „Summe“. Daneben stehen die Anzahlen der nicht enthaltenen Kurse („ohne Modul“,
  „mehrdeutig“) und Module („ohne PANDA-Kurs in diesem Semester“); alle drei werden unter „Nicht in der Teilsumme“
  einzeln aufgeführt (Kurs mit Grund bzw. Kandidaten, Modul mit Credits und Dauer). Ein Modul, das nur über einen
  mehrdeutigen Kurs erreicht wird, steht dort als Kandidat und unter „Module ohne PANDA-Kurs“, nicht in der
  Teilsumme. Die Erklärung der Schätzung (Formel, Quelle der 30 h, gleichmäßige Verteilung über die Dauer, geteilter
  Modulwert, Prüfungsvorbereitung) steht in der Datei selbst. Leere Unterabschnitte entfallen.
  - **Nebenfach:** Kontext wird angezeigt (Studiengang und Pfad), keine Sonderregel.
- **Vorlesungswochen `W(S)` (Review PM-R4):** `V` = Vorlesungszeit von `S` (`fetches['uni-web']['lecture_periods'][S]`,
  `begin`–`end` inklusive), `P` = vorlesungsfreie Zeit (Termin `uni-web:<S>:lecture-free-christmas` im Bestand
  `general-<S>`, Tage inklusive; fehlt er, ist `P` leer). `L` = Montage bis Freitage in `V`; `F` = Montage bis Freitage
  in `P ∩ V` (nur Arbeitstage **innerhalb** der Vorlesungszeit werden abgezogen; Tage von `P` außerhalb von `V` zählen
  nicht). `W(S) = (|L| − |F|) ÷ 5`. Feiertage zählen mit. Stand = letzter Uni-Web-Lauf (Reihenfolge oben). Fixture:
  WS 2026/27 → (85 − 11) ÷ 5 = **14,8**; SS 2027 → 75 ÷ 5 = **15,0**.
  - **„unbekannt“** statt `h_woche` (und statt der Wochenzahl im Kopf), wenn die Vorlesungszeit von `S` fehlt (z. B.
    noch nicht veröffentlicht), `end < begin` ist, in einem Wintersemester `P` unbekannt ist (Codereview PMC-2) oder
    `W(S) ≤ 0` (z. B. `P` deckt `V` ganz ab, `V` ohne Werktag).
    `h_sem` bleibt in jedem Fall; die Teilsumme zeigt dann nur Stunden im Semester. Kein Fehler, kein unvollständiger
    Bereich (die Moduldaten sind vollständig).
- Stunden je Credit: Konstante `HOURS_PER_CREDIT = 30` (Beleg oben), nur im Code änderbar.

### Ablage (D566)

- Neue Lesedatei **`data/<semester>/general/modules.md`** für das aktuelle Semester `S` aus der Zuordnung oben (Beschriftung deutsch,
  D89; Name englisch, D68). Keine Maschinendatei (D86): die Moduldaten stehen nur in dieser Datei und werden jeden Lauf
  neu aus PAUL gelesen. Grund für `general/` statt Kursordner: eine Datei der Quelle PAUL, kein Schreiben in die von
  PANDA verwalteten Kursordner, Kurs- und Semesterteil in einer Datei.
- Aufbau (Beispiel mit erfundenen Werten):

  ```markdown
  # Module und Aufwand – WS 2026/27

  Quelle: PAUL „Modulübersicht“ und Moduldetails, Kurse aus PANDA.

  ## Teilsumme der eindeutig zugeordneten Module

  **Teilsumme der eindeutig zugeordneten Module: 42,6 h je Vorlesungswoche** (630 h im Semester, 4 Module).
  Nicht enthalten: 1 Kurs ohne Modul, 1 Kurs mit mehrdeutigem Modul, 12 Module ohne eindeutig zugeordneten PANDA-Kurs in diesem Semester
  (Listen unten). Zusätzlicher Aufwand aus diesen Einträgen ist nicht berücksichtigt; ob und in welcher Höhe er
  dieses Semester anfällt, ist unbekannt.

  ## So ist geschätzt

  - Je Modul: Credits × 30 h (Allgemeine Bestimmungen EIM, § 6 Abs. 2) ÷ Dauer in Semestern ÷ 14,8 Vorlesungswochen
    (Uni-Web: Werktage der Vorlesungszeit ohne vorlesungsfreie Zeit, ÷ 5).
  - Module über mehrere Semester: gleichmäßig auf die Dauer verteilt; PAUL sagt nicht, wie viel in dieses Semester
    fällt.
  - Mehrere Kurse eines Moduls teilen sich einen Modulwert; er steht bei jedem dieser Kurse und zählt in der Teilsumme
    einmal.
  - Prüfungsvorbereitung steckt in den Credits, wird aber auf die Vorlesungswochen verteilt.

  ## Kurse

  | Kurs | LV | Modul | Rolle im Modul | Credits | Dauer | h je Woche |
  |---|---|---|---|---|---|---|
  | Real World Crypto Engineering | L.079.05704 | M.079.4067 Real World Crypto Engineering | K.079.40671, Pflicht | 6,0 | 1 | 12,2 |
  | Einführung in die Psychologie | L.052.12010 | M.052.4050 B1 – … | K.052.40501, Pflicht | 10,0 | 2 | 10,1 (Modulwert, geteilt mit „…“) |

  ## Module in der Teilsumme

  | Modul | Kontext | Credits | Dauer | Wahlkurse | h im Semester | h je Woche |

  ## Nicht in der Teilsumme

  ### Kurse ohne Modul
  | Kurs | LV | Grund |
  | Mathe-Vorkurs | – | keine LV-Nummer im Kurznamen |

  ### Kurse mit mehrdeutigem Modul
  | Kurs | LV | mögliche Module |

  ### Module ohne eindeutig zugeordneten PANDA-Kurs in diesem Semester
  | Modul | Kontext | Credits | Dauer |
  ```

- Kursname = Name des Kursordners (D93); keine Links, keine Personen, keine PAUL-URLs, **kein Zeitstempel** (sonst
  änderte sich die Datei jeden Lauf und Gerätesync übertrüge sie täglich). Zeilen sortiert (Kurse nach Name, Module
  nach Nummer), damit gleiche Eingaben gleiche Bytes ergeben.
- Schreiben in der Schreibphase von PAUL über `storage.put` wie `events.md` (atomar, nur bei geänderten Bytes; Fehler
  → Bereich `paul:write` wie heute). Ist `paul:modules` unvollständig, wird keine `modules.md` angefasst. Bei
  vollständiger Lesung: `modules.md` des aktuellen Semesters immer schreiben, auch ohne PANDA-Kurs des Semesters
  (dann mit Hinweis und allen Modulen unter „Nicht in der Teilsumme“; L-MOD3 Runde 2, vorher `put(None)`). Andere Semester bleiben unberührt (eine frühere Datei bleibt als letzter
  Stand, bis die Semesterlöschung den Ordner entfernt).
- `deletion.py`: `modules.md` kommt in die Liste der bekannten Dateien von `general/` (`deletion.py:546-547`), damit
  die Semesterlöschung den Ordner weiter entfernt. Kein State-Abschnitt, kein Manifest-Eintrag, kein Abruf-Eintrag in
  `state.fetches` (in der Umsetzung entfallen: `_write` übernimmt Abruf-Einträge nur für vollständige Teilquellen,
  und für Module gibt es keine; die Diagnose leisten Log und Bereich).

### Bereich, Log, Fehler (D567)

- Bereich `paul:modules` (vollständig/unvollständig); im Pilotbericht Bereichstyp `modules`, für PAUL erwartet (sonst
  meldete `log_areas` den unbekannten Namen als `log_field_inadmissible`). Kennzahl `paul_modules` (Zahl der Module).
- Neuer Fehlercode `paul_modules_unknown` (Gruppe „PAUL, Uni-Web, Fristen“): C10/C11 nicht erkannt, Obergrenze,
  Zuordnungsfehler.
- Log: eine Zeile `info`, `source=paul`, `step=paul_modules`, `count` (Module), bei Abbruch `warning` mit `error`.
  Keine Modul- oder Kursnamen, Nummern, Personen, Links, Sitzungs- oder Semester-IDs.

### Bekannte Grenzen

- Die Teilsumme kennt nur Module mit eindeutig zugeordnetem PANDA-Kurs im Semester; Module ohne PANDA-Kurs (Abschlussarbeit, Projekt ohne
  PANDA-Raum) fehlen darin.
- Mehrsemestrige Module sind gleichmäßig verteilt; die Kurselement-Credits werden nicht verwendet.
- Nur das aktuelle Semester; Kurse eines schon eingeschriebenen Folgesemesters erscheinen erst, wenn es das aktuelle ist.
- Prüfungsvorbereitung in der vorlesungsfreien Zeit steckt in den Credits, wird aber auf die Vorlesungswochen
  verteilt; der Wochenwert liegt damit eher zu hoch.
- Die `MYMODULES`-Liste hängt nur teilweise vom Semester ab (L-MOD2); der Sync liest nur die Standardansicht.

## Vertragsänderungen (Entwurf, mit diesem Plan zu prüfen; Einarbeitung nach Freigabe)

1. **`request-policy.md` §2.4** — zwei neue Zeilen; „Nicht erlaubt“ ergänzt; Statuszeile mit Delta:

   | ID | Methode | `PRGNAME` | Menü-ID | weitere Parameter |
   |---|---|---|---|---|
   | C10 | GET | `MYMODULES` | `000458` | `ARGUMENTS` genau `-N<eigene>,-N000458,`; höchstens einmal je Lauf; kein `-N<Semester-ID>`, kein POST des Formulars `semesterchange` |
   | C11 | GET | `MODULEDETAILS` | `000458` | `ARGUMENTS` unverändert aus einem Modul-Link der C10-Seite desselben Laufs, genau `-N<eigene>,-N000458,-N<15 Ziffern>,-A<[A-Za-z0-9-]{16,2048}>`; einzige Ausnahme zur Grenze von 40 Zeichen je Element (nur dieses `-A`-Element von C11); je Link höchstens einmal, höchstens 60 je Lauf (D564) |

   Nicht erlaubt (neu): `MYMODULES` außer C10 (Semesterwahl, Link „Schließen“, POST), `MODULEDETAILS` außer C11, das
   Formular `moduleform`; `COURSEDETAILS` bleibt gesperrt (C6).
   §3.1: Zeile „C10, C11 PAUL-Modulübersicht und Moduldetails“ — Ansehen, Grundlast A1; keine sichtbar gespeicherte
   Semesterwahl (N-63, N-64); ein etwa gemerkter Zustand wäre technischer Merker nach D46 [V] — erlaubt.
2. **`nebenwirkungen.md`**: N-63 (C10 `MYMODULES`) und N-64 (C11 `MODULEDETAILS`) mit dem Befund oben.
3. **`spec.md`**: §1 Tabelle (PAUL: „eigene Module mit Credits“), §3 PAUL (Modulübersicht und Moduldetails, D563–D567);
   §4 Ablage (`general/modules.md` im Baum, Abschnitt „Lesbare Dateien“: Inhalt und Regeln); Fehlerkatalog
   `paul_modules_unknown` (Zahl im Titel); Log-Nachtrag `step=paul_modules`, Regel-IDs C10, C11; §9 neue offene
   Punkt L-MOD3 (Abnahme im ersten Lauf).
4. **`decisions.md`** (nächste freie Nummer D563):
   - D563 Je PANDA-Kurs Modul, Credits und geschätzter Wochenaufwand, dazu eine Semesterübersicht mit Summe; Formel
     Credits × Stunden je Credit ÷ Dauer ÷ Vorlesungswochen — **entschieden** (Nutzer, Chat 2026-11-16, beide Zitate
     oben).
   - D564 Abruf: C10 einmal je Lauf, vollständig klassifiziert (unbekannte Zeilen und leere Liste → unvollständig), Standardansicht ohne Semesterwahl (kein POST), nur das aktuelle Semester; C11 je
     Zeile über unveränderte Links mit enger Ausnahme für den `-A`-Blob (`[A-Za-z0-9-]{16,2048}`, nur C11, Blob einzeln im Secret-Register), Obergrenze
     60, alles oder nichts — provisorisch.
   - D565 Zuordnung über LV-Nummer im Kurznamen und Kurs-Tabelle der Moduldetails; Teilsumme nur über Module mit eindeutig
     zugeordnetem PANDA-Kurs des Semesters; Kurselement-Credits ungenutzt; 30 h je Credit (AB EIM 2024 § 6 Abs. 2); Vorlesungswochen = Werktage der
     Vorlesungszeit ohne die Werktage der vorlesungsfreien Zeit innerhalb der Vorlesungszeit ÷ 5, „unbekannt“ bei
     fehlender Vorlesungszeit oder `W ≤ 0`; mehrsemestrig gleichmäßig; Datei nennt „Teilsumme der eindeutig
     zugeordneten Module“ und listet alles Ausgeschlossene — provisorisch.
   - D566 Ablage `general/modules.md` des aktuellen Semesters, keine Maschinendatei, kein Zeitstempel, unverändert bei
     unvollständiger Lesung, in der Dateiliste der Semesterlöschung — provisorisch.
   - D567 Bereich `paul:modules`, Fehlercode `paul_modules_unknown`, Logzeile `paul_modules` — provisorisch.

## Tests (Test zuerst)

Fixtures synthetisch nach der beobachteten Struktur (erfundene Nummern, Titel, Kontexte; keine Personen), keine echten
Seiten im Repo.

1. Parser C10: Zeilen mit Nummer, Name, Link, Credits; ausgewähltes Semester ≠ aktuelles → unbekannt; fremde
   Vorlage, anderer Tabellenkopf, Zeile ohne oder mit zwei Links, Link in falscher Form, Text neben dem Link, doppelte
   Nummer, Credits „6.0“/„sechs“ → unbekannt; `h1`-Name und Spalte „Modulverantwortliche“ landen in keinem
   Ergebnisfeld (Lecktest). **PM-R1:** leere Tabelle → unbekannt; eine Zeile mit unbekannter Klasse (z. B.
   `tbdata2`, `tbsubhead`) zwischen gültigen Zeilen → unbekannt; nur Zeilen unbekannter Klasse → unbekannt; Zeile mit
   vier oder sechs Zellen, Element oder Text im `tbody` außerhalb einer Zeile, zweites `tbody`, `MODULEDETAILS`-Link
   außerhalb der Tabelle → unbekannt; jeweils Ende-zu-Ende: vorhandene `modules.md` bleibt byte-gleich, Bereich
   unvollständig, kein C11 gesendet.
2. Parser C11: Abschlussarbeit ohne Kurs-Tabelle; Nebenfach mit Wahl-Elementen, Element ohne LV, Element mit zwei
   LVs; Dauer/Credits/Wahlkurse fehlen oder doppelt → unbekannt; Credits ≠ Zeile → unbekannt; Modulnummer ≠ Zeile →
   unbekannt; LV-Zeile vor erstem Element, fremde Zeilenklasse, andere Zellzahl → unbekannt; Kontext ohne letztes
   Element.
3. Abruf mit Fake-Client: C10 + je Zeile ein C11 in Tabellenfolge; Obergrenze 60 (61 Zeilen → kein C11, unvollständig);
   C11-Fehler in der Mitte → keine weiteren Requests, Bereich unvollständig, Datei unverändert; Netzfehler; C10 erst
   nach erfolgreicher Anmeldung; kein C10/C11 bei fehlender Anmeldung.
4. Zuordnung: eindeutig, „unbekannt“ (keine LV-Nummer; LV in keinem Modul), „mehrdeutig“ (zwei Module), zwei
   PANDA-Kurse eines Moduls (einmal in der Teilsumme), Modul ohne PANDA-Kurs (unter „Nicht in der Teilsumme“), Modul
   nur über einen mehrdeutigen Kurs erreichbar (nicht in der Teilsumme, als Kandidat gelistet), Kurs eines anderen
   Semesters zählt nicht.
5. Rechnung: 6 Credits, Dauer 1, 14,8 Wochen → 12,2; 10 Credits, Dauer 2 → 150 h, 10,1; Dauer 4; Wochenzahl aus
   Fixture-Daten (WS mit Weihnachten 14,8, SS 15,0); Rundung und Komma; Teilsumme. **PM-R4/PM-R6, gerechnet**
   (gültige Vorlesungszeit, `W > 0`): vorlesungsfreie Zeit teils vor bzw. nach der Vorlesungszeit → nur die Werktage
   von `P ∩ V` abgezogen; ganz außerhalb → nichts abgezogen; Termin der vorlesungsfreien Zeit fehlt (`P = ∅`) → nichts
   abgezogen. **„unbekannt“** (`h_woche` und Wochenzahl, `h_sem` bleibt, Bereich vollständig): Vorlesungszeit fehlt,
   `end < begin`, `P` deckt die Vorlesungszeit ganz ab (`W = 0`), Vorlesungszeit nur Samstag–Sonntag (`W = 0`).
6. Ablage: `general/modules.md` des aktuellen Semesters mit Kursen; PANDA-Kurse des Folgesemesters ohne Datei; byte-gleich bei gleichen Eingaben (kein Neuschreiben, kein
   Zeitstempel); unvollständig → unverändert; aktuelles Semester ohne Kurse → Datei mit Hinweis und allen Modulen
   (L-MOD3 Runde 2), Kurse ohne jeden Treffer → Datei mit allen Kursen „ohne Modul“; andere Semester
   unberührt; Semesterlöschung entfernt `general/` samt `modules.md` (kein `foreign_content`); `|` und Zeilenumbrüche
   in Modul- und Kursnamen werden in der Tabelle maskiert; Secret-Prüfung wie bei `events.md`. **PM-R3:** die Zahl
   steht nur als „Teilsumme der eindeutig zugeordneten Module“ (kein „Summe“ allein); Anzahlen und Listen der Kurse
   ohne Modul, mehrdeutigen Kurse und Module ohne PANDA-Kurs; Erklärungsabschnitt mit Formel, 30-h-Quelle,
   Verteilung über die Dauer und geteiltem Modulwert; leere Unterabschnitte entfallen.
7. Policy: C10 nur genau `-N<eigene>,-N000458,`; abgelehnt mit `-N<Semester-ID>`, `-N999`, POST `semesterchange`,
   fremder Sitzung. C11 nur mit registrierter Herkunft aus C10 desselben Laufs und genau der Form; abgelehnt:
   konstruierte `ARGUMENTS`, Link „Schließen“, `COURSEDETAILS`, POST `moduleform`, Herkunft aus einem Vorlauf;
   `-A` mit 2049 Zeichen, mit `_`, `%`, `=` oder `,`; drittes Element nicht 15 Ziffern. Ein 428-Zeichen-Blob passiert
   nur in C11; dieselbe Elementlänge in C3, C8 oder C9 bleibt abgelehnt (Ausnahme wirkt nicht über C11 hinaus).
8. Log: Zeile `paul_modules` mit `count`; Lecktest mit erfundenen Werten für Name, Personen, Modul- und LV-Nummern,
   Sitzung und `-A`-Wert in jeder Position; Feldnamen im Log-Prüfer.
   **PM-R2:** nach dem Lesen der C10-Seite erkennt das Register den **isolierten** Blob (ohne `-A`, ohne Link), das
   dritte `-N`-Element und den Link: im Klartext, prozentkodiert, HTML-maskiert, als JSON-String und in Base64, je in
   einer Logzeile (ersetzt durch `error=secret_filtered`, `output/log.py`) und einer Ablagedatei (Schreiben scheitert
   mit `SecretInOutput`). Blob mit 15 Zeichen, mit `_` oder mit 2049 Zeichen → C10-Seite unbekannt, kein `remember`,
   kein C11, kein `SecretTooShort`.
9. Volle Suite, `check-contracts`, `rename_to_english.py check`, `generate_locations.py --check`,
   `git diff --check main...HEAD`; Docker-Abnahme nur bei Änderung an Image, Compose oder Abhängigkeiten (nicht
   geplant).

## Live-Checks für den Root

- **L-MOD1** erledigt (Root, 2026-11-16): Form `-N<15>,-N<6>,-N<15>,-A<428, [A-Za-z0-9-]>`; Informatik-Detailseite
  `moduledetails_rwce.html` (Befund oben).
- **L-MOD2** erledigt (Root, 2026-11-16): Zeilen/Credits je Semesterwahl 31/253 (`<Alle>`), 16/129 (SS 2027, WS
  2026/27), 14/117 (SS 2026); Standard „WS 2026/27“; Semesterwahl per POST (Befund oben).
- **L-MOD3** (nach der Umsetzung): erster Lauf; Log `paul_modules` mit `count` = Zeilen im Browser, C11 so oft wie
  Zeilen, Bereich vollständig; `general/modules.md` nennt für jeden PANDA-Kurs des WS 2026/27 das Modul wie im Browser,
  Credits und Dauer gleich der Detailseite; Länge der beobachteten `-A`-Blobs unter der Obergrenze (nur Maximum
  wertfrei notiert).
  - **Runde 1** (Root, 2026-11-16, auf `2c71399`, `--source uni-web`, dann `--source paul`): **nicht bestanden.** C10
    200, C11 200 × 11, dann `paul_modules_unknown` (`step=paul_modules`, `count=10`), Bereich `modules` unvollständig,
    keine `modules.md`; nach dem ersten Fehler kein weiteres C11 (alles oder nichts wie geplant). Der Root ließ die
    Parser über alle 16 Live-Detailseiten laufen: 13 gelesen, 3 abgelehnt; redigierte Kopien
    `samples/live-2026-11-16/paul-modules/fail_10_M.079.4201.html`, `fail_13_M.105.9611.html`,
    `fail_15_M.105.9621.html`.
    Ursachen (Befund des Subagenten an den Kopien):
    - M.079.4201 Project Group (20 CP, 31 LV-Zeilen): LV-Nummern mit **sechs** Ziffern nach dem zweiten Punkt
      (`L.079.070402` …; 30 von 41 LV-Nummern im Material), abgelehnt von `L\.[0-9]{3}\.[0-9]{5}`.
    - M.105.9611 Analysis für Informatiker, M.105.9621 Stochastik für Informatiker: die letzte Zelle jeder LV-Zeile
      (je 2) trägt den Link „Verbundene Veranstaltungen“ (`class="img img_arrowRight pageElementRight"`, `PRGNAME=
      COURSEOFFERINGCLUSTER`); die Prüfung verlangte eine leere Zelle. Außerdem steht in der Semesterzelle des
      Kurselements „1“ (wurde schon nicht gelesen) und der Brotkrumenpfad endet mit einer anderen Modulnummer
      (`M.105.9710 | …`; wird nicht mit der Zeile verglichen).
    Bewertung: beides legitime Darstellungen derselben Seite, keine Auslassung und kein Überlauf. Änderung (Test
    zuerst): LV-Nummer `L\.[0-9]{3}\.[0-9]{5,6}` in Parser und Zuordnung (sieben oder vier Ziffern bleiben
    unbekannt bzw. kein Treffer); letzte Zelle leer oder genau ein Link ohne Kindelemente mit Text „Verbundene
    Veranstaltungen“ und `PRGNAME=COURSEOFFERINGCLUSTER`, sonst nichts (anderes Ziel, anderer Text, Zusatztext, zwei
    Links, der Link in einer anderen Zelle → unbekannt). Der Link wird nie aufgerufen; keine Regel erlaubt
    `COURSEOFFERINGCLUSTER` (Standard Ablehnen), die Policy bleibt unverändert. Alle übrigen Prüfungen unverändert
    streng. Gegenprobe: alle 7 im Repo-Umfeld vorhandenen Live-Seiten (3 abgelehnte, 4 frühere) werden gelesen.
    Neue Fixture `moduledetails_lmod3.html` (beide Formen, minimiert, Herkunft). Hinweis außerhalb des Pakets: der
    Kursordnername (`paths.course_name`) entfernt nur fünfstellige LV-Nummern am Anfang; ein PANDA-Kurs mit
    sechsstelliger Nummer behält sie im Ordnernamen (unverändert, nicht Teil dieses Pakets).
  - **Runde 2** (Root, 2026-11-16, auf `6af0705`, `--source uni-web`, dann `--source paul`): C10 200, C11 200 × 16,
    `paul_modules count=16`, Kennzahl 16, Bereich `modules` vollständig — aber **keine `modules.md`**. Ursache: so
    entworfen (D566 alt): Ohne PANDA-Kurs des laufenden Semesters im Manifest gab `overview` `None` zurück, und
    `storage.put(None)` legte keine Datei an bzw. entfernte eine. Ein PAUL-Lauf ohne PANDA-Daten (die Probe des Root)
    fand keinen Kurs. Ein vollständiger Bereich ohne Datei ist verwirrend (Root). Änderung (Test zuerst): Ist
    `paul:modules` vollständig, wird die Datei immer geschrieben; ohne PANDA-Kurs mit dem Hinweis „Keine PANDA-Kurse
    dieses Semesters im Bestand (PANDA noch nicht gelesen oder in keinem Kurs dieses Semesters eingeschrieben)“ und
    allen Modulen unter „Nicht in der Teilsumme“. Bedingungen jetzt: geschrieben genau dann, wenn C10 und alle C11
    erkannt sind (Bereich vollständig) und der Schreibschritt gelingt; nur für das auf der C10-Seite gewählte, laufende
    Semester; unverändert bei unvollständigem Bereich. (a) Ein geplanter voller Lauf liest die Quellen in der Folge
    PANDA, PAUL, Uni-Web (`cli.py:39`); PAUL sieht das Manifest desselben Laufs und schreibt die Datei mit den
    Zuordnungen. Grenze: Im allerersten Lauf ohne Uni-Web-Vorlauf fehlt die Vorlesungszeit, der Wochenwert steht dann
    „unbekannt“ bis zum nächsten Lauf. (b) Gibt es PANDA-Kurse, aber keiner passt, wurde die Datei schon bisher
    geschrieben (alle Kurse „ohne Modul“, alle Module unter „Nicht in der Teilsumme“); jetzt mit Test belegt. Tests:
    `test_without_panda_courses_all_modules_are_listed`, `test_without_panda_courses_the_file_lists_all_modules`,
    `test_unmatched_courses_write_the_file`; der CLI-Lauf `--source paul` in `test_end_to_end_d.py`
    prüft die Datei und dass weder Blob noch drittes Element in einer Datei unter `data/`, `state/` oder `logs/` steht.
  - **Runde 3** (Root, 2026-11-16, auf `a27a615`, mit dem PANDA-Manifest des Operators): **bestanden.** C10 + 16 C11,
    Bereich vollständig, `modules.md` geschrieben: Teilsumme 36,5 h je Vorlesungswoche über 3 Module (darunter Key
    Skills, geteilt von zwei Seminaren), 14,8 Vorlesungswochen; 1 Kurs ohne Modul; 13 Module ohne eindeutig
    zugeordneten PANDA-Kurs.

## Offene Punkte für das Review

- Summe nur über Module mit PANDA-Kurs: Die PAUL-Liste des Semesters umfasst 129 Credits und überschneidet sich mit
  anderen Semestern (L-MOD2); sie taugt nicht als Semesterlast.
- Kurselement-Credits als feinerer Kursanteil: verworfen (0,0 bei RWCE, Summe ≠ Modul bei B1).
- Obergrenze des `-A`-Blobs 2048: gut viermal das Beobachtete; ein längerer Blob macht den Bereich unvollständig
  (`paul_modules_unknown`), statt die Policy zu weiten.

## Review-Runden

- **Runde 1** (Codex, Plan auf `9ed8dc9`): nicht freigabefähig.
  - PM-R1 [high] C10 prüfte nur `tr.tbdata`; eine leere Tabelle galt als gültig, unbekannte Zeilenklassen wurden
    übersprungen — eine gekürzte oder leere Übersicht wäre als vollständig geschrieben worden. → Strukturprüfung C10:
    jedes Element der Modultabelle klassifiziert, unbekannte Zeilen/Elemente/Text → unbekannt, Linkzahl seitenweit =
    Zeilenzahl; leere Liste konservativ unvollständig; Tests 1 (unbekannte Zeile zwischen gültigen, nur unbekannte
    Zeilen, Datei unverändert).
  - PM-R2 [medium] Registrieren des ganzen C11-Links und des dritten `-N` schützt den isolierten `-A`-Blob nicht
    (nachgestellt mit `SecretRegister`). → Blob einzeln registriert, vor dem ersten C11; Mindestlänge 16 in Regel und
    Parser, damit `SecretTooShort` nicht eintritt; Lecktests 8 (isoliert und kodiert).
  - PM-R3 [medium] „Summe“ überzeichnet; sie ist eine Teilsumme. → Bezeichnung „Teilsumme der eindeutig zugeordneten
    Module“ direkt an der Zahl; Anzahlen und Listen der ausgeschlossenen Kurse und Module; Erklärung von
    Dauer-Verteilung und geteiltem Modulwert in der Datei; Tests 6.
  - PM-R4 [medium] `W(S) ≤ 0` und Schnitt der Weihnachtspause mit der Vorlesungszeit undefiniert. → nur Werktage von
    `P ∩ V` abgezogen; `W ≤ 0`, `end < begin` oder fehlende Vorlesungszeit → Wochenwert „unbekannt“, `h_sem` bleibt;
    Tests 5.
- **Runde 2** (Codex, Plan auf `8cb9e81`): freigabefähig; PM-R1, PM-R2 erledigt, PM-R3, PM-R4 im Kern. Vor der
  Umsetzung im Plan geklärt:
  - PM-R5 [medium] „Die tatsächliche Last liegt um deren Anteil höher.“ ist unbelegt (ausgeschlossene Module können
    früher oder ruhend sein, mehrdeutige Kandidaten denselben Kurs meinen; die Teilsumme ist keine Untergrenze). → Satz
    ersetzt: „Zusätzlicher Aufwand aus diesen Einträgen ist nicht berücksichtigt; ob und in welcher Höhe er dieses
    Semester anfällt, ist unbekannt.“
  - PM-R6 [medium] Tests 5 erwarteten „unbekannt“ auch in Fällen, die das Design rechnet. → getrennt: gültige
    Vorlesungszeit mit `W > 0` wird gerechnet (Schnitt bzw. `P = ∅`), nur fehlende/verkehrte Vorlesungszeit oder
    `W ≤ 0` ergibt „unbekannt“.
  - Danach GO des Root für die Umsetzung (2026-11-16).
- **Codereview Runde 1** (frischer, rein lesender Claude-Reviewer nach D71, weil Codex nicht verfügbar war:
  Nutzungslimit, Probe des Root 2026-11-16 19:22 UTC; auf `a27a615`): freigabefähig, vier Befunde low. Behoben (Test
  zuerst):
  - PMC-1 [low] `_course_table`, Zeile Kurselement: Zellen 0, 4 und 6 ungeprüft. → Logozelle und letzte Zelle leer
    (kein Text, kein Element), Semesterzelle leer oder `[0-9]{1,2}` (beobachtet „1“, L-MOD3) ohne Element; sonst
    unbekannt. Tests: 6 Gegenfälle, „1“ und „12“ gültig; alle 7 Live-Kopien weiter gelesen.
  - PMC-2 [low] Fehlt die Weihnachtspause (Bestand `general-<S>` fehlt oder unlesbar) bei bekannter Vorlesungszeit,
    wurde nicht abgezogen (Wert rund 12 % zu niedrig), die Datei sagte trotzdem „ohne vorlesungsfreie Zeit“. →
    konservativ: Wintersemester ohne bekannte vorlesungsfreie Zeit → Wochenwert „unbekannt“ (`semester_weeks`),
    Sommersemester unverändert; Hinweistext „unbekannt: Vorlesungszeit oder vorlesungsfreie Zeit von Uni-Web fehlt“.
    Tests: Einheit und Ende-zu-Ende (Bestand gelöscht).
  - PMC-3 [low] `write_paul` schrieb `modules.md` auch nach gescheitertem `_write`; `paul:write` konnte doppelt
    erscheinen. → kein `modules.md` nach gescheitertem `_write`, `paul:write` genau einmal. Test mit erzwungenem
    `OSError` beim Bestandsschreiben.
  - PMC-4 [low] „Personen werden nie gelesen“ ungenau (`_labels` las „Modulverantwortliche“ in den Speicher). →
    `_labels` übernimmt das Label nicht mehr; Spec und Code-Kommentar: „nie ausgewertet, gespeichert oder geloggt“.
    Test: `_labels` ohne den Schlüssel.

## Abschluss

- **Auftrag:** Nutzer 2026-11-16 (beide Zitate oben, D563); Root-Auftrag 2026-11-16 (Plan, Vertragsentwurf, Halt bis
  zum Review); Live-Ergebnisse L-MOD1, L-MOD2 des Root (2026-11-16); GO des Root nach Plan-Review Runde 2
  (2026-11-16). Umgesetzt ab Plan-Commit `0686b47` (Stand nach Runde 2 mit PM-R5, PM-R6).
- **Basis:** `08d292f` (Tag `pkg/paul-modules/start`).
- **Plan-Reviews:** Runde 1 (Codex, `9ed8dc9`) nicht freigabefähig (PM-R1 high, PM-R2–R4 medium), eingearbeitet in
  `8cb9e81`; Runde 2 (Codex, `8cb9e81`) freigabefähig, PM-R5/PM-R6 vor der Umsetzung geklärt (`0686b47`).
  Codereview: Runde 1 und 2 (Claude-Reviewer nach D71), freigabefähig.
- **Umsetzung (Test zuerst, je Schritt rot, dann grün):**
  - `paul_pages.py`: `module_list` (C10, jedes Element der Modultabelle klassifiziert, leere Liste unbekannt,
    Linkform mit Blob 16–2048, Linkzahl seitenweit = Zeilen), `module_details` (C11, Kopfblock, Kontext, Kurs-Tabelle,
    `COURSEDETAILS`-Links = 3 × LV-Zeilen); Personen nie gelesen.
  - `paul_modules.py` (neu, rein): `lecture_weeks` (Schnitt `P ∩ V`, `None` bei ungültig oder ≤ 0), `overview`
    (Zuordnung, Teilsumme, Erklärung, Listen „Nicht in der Teilsumme“), `HOURS_PER_CREDIT = 30`.
  - `paul.py`: `_read_modules` (C10, Secrets registrieren, Obergrenze 60, C11 je Zeile, alles oder nichts, Logzeile
    `paul_modules`), `ModulesRaw`, `PaulRaw.modules`, `PaulPlan.modules`, Bereich `paul:modules`, Kennzahl, Schreiben
    über `storage.put` in `write_paul`.
  - `net/rules.py`: C10 (`PAUL_C10_ARGUMENTS`, `PaulSession`, `AtMostOnce`), C11 (`PAUL_C11_ARGUMENTS`, `FromOrigin`
    C10, `PaulSession`). `output/errors.py`: `paul_modules_unknown`. `output/pilot_report.py`: Bereichstyp `modules`.
    `deletion.py`: `modules.md` in der Semesterlöschung.
  - Verträge: request-policy Status, §2.4 C10/C11 samt Ausnahme, „Nicht erlaubt“, §3.1; nebenwirkungen N-63, N-64;
    spec Status, §1, §3, §4 (Baum, Nachtrag „Lesbare Dateien“), Fehlerkatalog (134), Log-Nachtrag, O31 (L-MOD3);
    decisions D563 (entschieden) bis D567.
  - Fixtures `mymodules.html`, `moduledetails.html` (Struktur der redigierten Live-Seiten, minimiert, byte-gleich mit
    `helpers.paul_mock.modules_page`/`module_details_page`; drittes Element als Platzhalter, weil der Pre-Commit-Hook
    15-stellige Nummern sperrt), Herkunft in `herkunft.json`; Mock-Routen `MYMODULES`, `MODULEDETAILS`.
  - Tests: `test_paul_modules_pages.py` (51), `test_paul_modules_overview.py` (16), `test_paul_modules_flow.py` (11),
    Policy-Fälle C10/C11 samt Gegenproben C3/C9 mit langem Blob, Pilotbericht `paul:modules`, Semesterlöschung mit
    `modules.md`; angepasst: erwartete Request-Folgen in `test_paul_login.py` und `test_end_to_end_d.py` (+ C10, 2 × C11),
    Regelzahl 36 in `test_policy_rules.py`.
  - Gegenprobe ohne Repo-Spur: Die Parser lesen die vier redigierten Live-Seiten (Platzhalter im Speicher ersetzt):
    16 Zeilen, 129 Credits; Dauer/Wahlkurse/Kontext/LV-Nummern wie im Befund.
  - Repo-Pflege: `english_contracts.toml` (Fehlercode), `english_words.toml` (neue englische Wörter), `locations.py`
    neu erzeugt.
- **Abnahme** (worktree-eigene `.venv`, alles im Vordergrund, 2026-11-16):
  - `packages/core/tests`: 3340 passed (2 Warnungen wie zuvor).
  - `tests` + `calendar-sync`, `encode-videos`, `syncthing`, `util`, `vpn`: 1330 passed.
  - `services/sync/tests/sources`: 837 passed.
  - übrige `services/sync/tests`: 734 passed, 3 failed in `test_live_check.py`
    (`test_new_log_must_prove_exactly_own_run[eigen-0]`, `test_present_old_log_no_confirmation_of_new_run`,
    `test_new_service_log_file_changes_the_f_report_not`, jeweils `report_incomplete` mit `--source panda`); dieselben
    drei sind im Plan paul-timetable-fallback als vorbestehend auf `main` dokumentiert; dieses Paket ändert am
    PANDA-Teil des Pilotberichts nichts.
  - Ohne Befund: `rename_to_english.py check` (0), `check-contracts` (0), `generate_locations.py --check`,
    `git diff --check main...HEAD`.
  - Docker-Abnahme: keine (keine Änderung an Image, Compose oder Abhängigkeiten).
- **Nutzerentscheidungen:** D563 (entschieden 2026-11-16). D564–D567 provisorisch (Root-Annahmen).
- **L-MOD3 Runde 1** (Root, auf `2c71399`): nicht bestanden, Ursachen und Änderung im Abschnitt „Live-Checks“; neue
  Tests in `test_paul_modules_pages.py` (sechsstellige LV-Nummern, Link „Verbundene Veranstaltungen“, 7 strenge
  Gegenfälle, Fixture) und `test_paul_modules_overview.py` (sechsstellige LV-Nummer im Kurznamen).
  Abnahme nach der Änderung (alles im Vordergrund): `packages/core/tests` 3340 passed; `tests` + übrige Dienste 1330
  passed; `services/sync/tests/sources` 848 passed; übrige `services/sync/tests` 734 passed, 3 failed (dieselben drei
  vorbestehenden `test_live_check.py`-Fälle wie oben). Ohne Befund: `rename_to_english.py check` (0, fünf neue
  englische Wörter), `check-contracts` (0), `generate_locations.py --check` (nach `--write` für `_cluster_cell`),
  `git diff --check main...HEAD`.
- **L-MOD3 Runde 2** (Root, auf `6af0705`): Bereich vollständig, aber keine Datei (ohne PANDA-Kurs so entworfen);
  geändert: Datei immer bei vollständigem Bereich (Abschnitt „Live-Checks“). Golden-Snapshot
  `storage-readability.json` um `WS2026-27/general/modules.md` ergänzt (`GOLDEN_WRITE=1`; einzige Änderung).
  Abnahme (alles im Vordergrund): `packages/core/tests` 3340 passed; `tests` + übrige Dienste 1330 passed;
  `services/sync/tests/sources` 850 passed; übrige `services/sync/tests` 734 passed, 3 failed (dieselben drei
  vorbestehenden `test_live_check.py`-Fälle). Ohne Befund: `rename_to_english.py check` (0, ein neues Wort),
  `check-contracts` (0), `generate_locations.py --check`, `git diff --check main...HEAD`.
- **L-MOD3 Runde 3** (Root, auf `a27a615`): bestanden (Abschnitt „Live-Checks“).
- **Codereview Runde 1** (Claude-Reviewer nach D71, Codex nicht verfügbar; auf `a27a615`): freigabefähig, PMC-1 bis
  PMC-4 [low] behoben (Abschnitt „Review-Runden“); D71 mit Datum und Grund des Ausweichwegs ergänzt. Abnahme (alles
  im Vordergrund): `packages/core/tests` 3340 passed; `tests` + übrige Dienste 1330 passed;
  `services/sync/tests/sources` 862 passed; übrige `services/sync/tests` 734 passed, 3 failed (dieselben drei
  vorbestehenden `test_live_check.py`-Fälle). Ohne Befund: `rename_to_english.py check` (0, drei neue englische
  Wörter), `check-contracts` (0), `generate_locations.py --check` (nach `--write` für `semester_weeks`),
  `git diff --check main...HEAD`.
- **Codereview Runde 2** (Claude-Reviewer nach D71, `5daed9d1`; auf `3f71fd9`): PMC-1 bis PMC-4 geschlossen, keine neuen
  Befunde, freigabefähig. Live-Re-Check des Root auf `3f71fd9` (2026-11-16, mit Manifest des Operators): C10 + 16 C11,
  Bereich vollständig, Teilsumme unverändert 36,5 h je Vorlesungswoche.
