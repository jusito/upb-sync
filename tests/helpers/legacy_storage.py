"""Synthetic storage in the old format (layout with ID suffixes, state version 1) for the migration tests.

Plan readability RD12: course with section and subsection, activities, `video.mp4` with an entry,
`youtube__<id>.mp4`, an open job with a copy, an incomplete part, announcements with an attachment folder,
`bewertung.json` with menu text, `feedback.md`, `eigene_abgabe/`, names with `:`, `?` and a dot at the end,
a path over 200 units, `allgemein/`, `unzugeordnet/`, `state/termine/`, `kodierdienst.json` and old
submission folders. Everything is invented; IDs follow the fixture ranges.
"""

import hashlib
import json
from pathlib import Path

SEM = "WS2026-27"
COURSE = f"data/{SEM}/L.999.00001.WS2627__980011"
SECTION = f"{COURSE}/01_Einführung: Teil 1__s9700001"
SUBSECTION = f"{SECTION}/03_Vertiefung?__s9700002"
ACTIVITY = f"{SECTION}/01_Blatt 1.__m9900001"
VIMP = f"{SECTION}/02_Vorlesung 1__m9900002"
LONG = f"{SUBSECTION}/01_{'Sehr lange Aktivität ' * 5}__m9900003"
NEWS = f"{COURSE}/ankuendigungen"
OTHER = "data/unzugeordnet/Langzeitkurs__980013"
TIME = "2026-11-03T09:00:00.000000Z"
YOUTUBE_ID = "AbCdEfGhIj0"


def sha(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _event(id, kind="sonstiges", **extra):
    return {"id": id, "quelle": "panda", "herkunft": ["panda-ics"], "typ": kind, "titel": "Synthetischer Termin",
            "zeit": {"art": "zeitpunkt", "start": "2026-11-10T23:59:00+01:00"}, "verbindlich": True,
            "zuordnung": "sicher", "abgerufen": "2026-10-20T10:00:00Z", **extra}


def _write(root: Path, rel: str, payload) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(payload, (dict, list)):
        payload = json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True)
    path.write_bytes(payload if isinstance(payload, bytes) else payload.encode())
    return path


def build(root: Path) -> dict:
    """Creates the old tree under `root`; returns the expectations the tests need."""
    for name in ("data", "submissions", "state", "logs"):
        (root / name).mkdir(parents=True, exist_ok=True)
    files, parts, jobs = [], {}, {}

    def entry(rel, payload, source, **extra):
        _write(root, rel, payload)
        files.append({"quellpfad": source, "etag": None, "groesse": len(payload), "last_modified": None,
                      "sha256": sha(payload), "lokaler_pfad": rel, "kodiert": False, "spuren": [],
                      "quellidentitaet": None, **extra})

    _write(root, f"{COURSE}/kurs.json", {"id": 980011, "shortname": "L.999.00001.WS2627",
                                         "fullname": "L.999.00001 Beispielkurs(in English)", "semester": SEM,
                                         "rolle": "studierend", "url": "https://panda.uni-paderborn.de/course/view.php?id=980011"})
    _write(root, f"{COURSE}/anweisungen.md", "# Beispielkurs\n")
    _write(root, f"{COURSE}/termine.json", {"version": 1, "termine": [
        _event("panda:cm:9900001:abgabe", "abgabe", kurs=980011, aktivitaet=9900001)]})
    _write(root, f"{SECTION}/anweisungen.md", "# Einführung\n\nAbschnittstext\n")
    _write(root, f"{SUBSECTION}/anweisungen.md", "# Vertiefung\n")  # empty → deleted
    _write(root, f"{ACTIVITY}/aktivitaet.json", {"id": 9900001, "name": "Blatt 1.", "module": "assign",
                                                 "url": "https://panda.uni-paderborn.de/mod/assign/view.php?id=9900001",
                                                 "status": {"Abgabestatus": "Keine Abgabe"}})
    _write(root, f"{ACTIVITY}/anweisung.md", "Aufgabentext\n")
    _write(root, f"{ACTIVITY}/bewertung.json", {"cmid": 9900001, "grade": "8,50 Aktionen Bewertungsanalyse",
                                                "range": "0–10", "percentage": "- Aktionen Bewertungsanalyse"})
    _write(root, f"{ACTIVITY}/feedback.md", "Gut gemacht\n")
    entry(f"{ACTIVITY}/Blatt: 1?.pdf", b"pdf-inhalt", "/pluginfile.php/960001/mod_assign/intro/0/Blatt%3A%201%3F.pdf")
    entry(f"{ACTIVITY}/eigene_abgabe/loesung.pdf", b"eigene-abgabe", "/pluginfile.php/960001/assignsubmission_file/submission_files/1/loesung.pdf")
    _write(root, f"{VIMP}/aktivitaet.json", {"id": 9900002, "name": "Vorlesung 1", "module": "vimp",
                                             "url": "https://panda.uni-paderborn.de/mod/vimp/view.php?id=9900002"})
    entry(f"{VIMP}/video.mp4", b"vimp-video", "vimp/m9900002", kodiert=True, quellidentitaet="2" * 64,
          quellinhalt_sha256="1" * 64)
    # an open YouTube job in the ViMP activity with a copy in the other course; the copy target is not encoded yet
    part_key = "a" * 16
    target = f"{VIMP}/youtube__{YOUTUBE_ID}.mp4"
    copy_target = f"{OTHER}/01_Abschnitt__s9700010/youtube__{YOUTUBE_ID}.mp4"
    _write(root, f"state/teile/{part_key}.teil", b"rohes-video")
    parts[part_key] = {"quellidentitaet": "3" * 64, "quellpfad": f"youtube/{YOUTUBE_ID}", "ziel": target,
                       "etag": None, "gesamt": 11, "laenge": 11, "vollstaendig": True, "sha256": sha(b"rohes-video"),
                       "format_id": "137", "version": {"groesse": 11, "last_modified": None, "etag": None}}
    parts["b" * 16] = {"quellidentitaet": None, "quellpfad": "/pluginfile.php/960001/mod_resource/content/0/gross.pdf",
                       "ziel": f"{ACTIVITY}/gross.pdf", "etag": '"e"', "gesamt": 100, "laenge": 40,
                       "vollstaendig": False}
    _write(root, f"state/teile/{'b' * 16}.teil", b"x" * 40)
    jobs[part_key] = {"eingaben": [part_key], "quellinhalt_sha256": "4" * 64, "quellpfad": f"youtube/{YOUTUBE_ID}",
                      "version": {"groesse": 11, "last_modified": None, "etag": None}, "quellidentitaet": "3" * 64,
                      "spuren": [], "audio": "copy", "dauer": 3.0, "kurs": 980011, "cmid": 9900002,
                      "kopien": [{"ziel": copy_target, "kurs": 980013, "cmid": None}], "seit": TIME}
    _write(root, f"{LONG}/aktivitaet.json", {"id": 9900003, "name": "Sehr lange Aktivität " * 5, "module": "resource",
                                             "url": "https://panda.uni-paderborn.de/mod/resource/view.php?id=9900003"})
    entry(f"{LONG}/{'Unterlagen mit sehr langem Dateinamen ' * 2}.pdf", b"lang",
          "/pluginfile.php/960001/mod_resource/content/0/lang.pdf")
    _write(root, f"{NEWS}/2026-10-21__d950001.md", "## Klausur: Termin?\n\nPerson 01\n\nNachricht\n")
    entry(f"{NEWS}/2026-10-21__d950001/anhang.pdf", b"anhang", "/pluginfile.php/960001/mod_forum/attachment/1/anhang.pdf")
    _write(root, f"data/{SEM}/allgemein/termine.json", {"version": 1, "termine": [
        {**_event("regeln:WS2026-27:lv-phase-1", quelle="regeln", herkunft=["regeln"]), "verbindlich": False,
         "zuordnung": "offen", "geltungsbereich": "allgemein"}]})
    _write(root, f"data/{SEM}/allgemein/stundenplan.json", {"version": 1, "termine": [
        {**_event("paul:sitzung:999000000000001", quelle="paul", herkunft=["paul-ics"]), "zuordnung": "offen"}]})
    _write(root, f"{OTHER}/kurs.json", {"id": 980013, "shortname": "Langzeitkurs", "fullname": "Zweiter Kurs",
                                        "semester": "unzugeordnet", "rolle": "studierend",
                                        "url": "https://panda.uni-paderborn.de/course/view.php?id=980013"})
    _write(root, f"{OTHER}/anweisungen.md", "# Zweiter Kurs\n")
    _write(root, f"{OTHER}/termine.json", {"version": 1, "termine": []})
    _write(root, f"{OTHER}/01_Abschnitt__s9700010/anweisungen.md", "# Abschnitt\n")
    _write(root, f"{OTHER}/01_Abschnitt__s9700010/01_Aktivität 1__m9900045/aktivitaet.json",
           {"id": 9900045, "name": "Aktivität 1", "module": "page",
            "url": "https://panda.uni-paderborn.de/mod/page/view.php?id=9900045"})
    _write(root, f"{OTHER}/01_Abschnitt__s9700010/01_Aktivität 1__m9900045/anweisung.md", "Seitentext\n")
    _write(root, "data/eigene-notiz.txt", "vom Nutzer")  # unknown entry: stays
    _write(root, "state/termine/kurs-980011.json", {"version": 1, "termine": [
        _event("panda:cm:9900001:abgabe", "abgabe", kurs=980011, aktivitaet=9900001)]})
    _write(root, f"state/termine/allgemein-{SEM}.json", {"version": 1, "termine": []})
    _write(root, "state/kodierdienst.json", {"version": 1, "epoche": "e" * 32, "naechste_nr": 2, "herzschlag": None,
                                             "versuch": None, "fehlschlaege": {}, "verworfen": [],
                                             "wiederholungen": {}})
    _write(root, f"submissions/{SEM}/L.999.00001.WS2627__980011/Blatt 1.__m9900001/eigene.pdf", b"meins")
    state = {"version": 1, "dateien": files, "teile": parts, "kodierung": jobs,
             "kodiermeldungen": {"980011": {"epoche": "e" * 32, "nr": 1}},
             "kurse": {"980011": {"semester": SEM, "shortname": "L.999.00001.WS2627", "inprogress": True,
                                  "rolle": "studierend", "pfad": COURSE},
                       "980013": {"semester": "unzugeordnet", "shortname": "Langzeitkurs", "inprogress": True,
                                  "rolle": "studierend", "pfad": OTHER}},
             "abrufe": {"panda-ics": {"abgerufen": "2026-10-20T10:00:00+00:00", "von": "2026-09-01T00:00:00+00:00",
                                      "bis": "2027-04-01T00:00:00+00:00"},
                        "panda-monatsansicht": {"abgerufen": "2026-10-20T10:00:00+00:00",
                                                "von": "2026-10-01T00:00:00+00:00", "bis": "2026-11-01T00:00:00+00:00"},
                        "panda-html:980011": {"abgerufen": "2026-10-20T10:00:00+00:00"},
                        "paul-ics:2026-10": {"abgerufen": "2026-10-20T10:00:00Z", "von": "2026-09-30T22:00:00Z",
                                             "bis": "2026-10-31T23:00:00Z"},
                        "paul-pruefungen:WS2026-27": {"abgerufen": "2026-10-20T10:00:00Z"},
                        "regeln": {"abgerufen": "2026-10-20T10:00:00Z"},
                        "uni-web": {"abgerufen": "2026-10-20T10:00:00Z", "semestergrenzen": [
                            {"name": "WS2026-27", "beginn": "2026-10-01", "ende": "2027-03-31"}],
                                    "vorlesungszeiten": {"WS2026-27": {"beginn": "2026-10-12", "ende": "2027-02-05"}}},
                        "uni-web-fristen": {"abgerufen": "2026-10-20T10:00:00Z", "sha256": "5" * 64,
                                            "geaendert": "2026-10-20T10:00:00Z"}},
             "health": {}, "zurueckgestellt": [], "laeufe": [{"zeit": "2026-10-20T10:00:00Z", "exit_code": 0}]}
    _write(root, "state/state.json", state)
    return {"state": state, "youtube_target": target, "copy_target": copy_target, "part_key": part_key}


def snapshot(root: Path) -> dict:
    """Relative path → (inode, SHA-256) of every file; folders → None."""
    result = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        result[rel] = (path.stat().st_ino, sha(path.read_bytes())) if path.is_file() else None
    return result
