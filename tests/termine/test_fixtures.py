import json
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "termine"


def test_fixtures_sind_vollstaendig_und_synthetisch():
    ics = (FIXTURES / "panda_export.ics").read_bytes()
    assert ics.count(b"BEGIN:VEVENT") == 9
    assert b"\r\n " in ics
    assert b"9000001@panda.uni-paderborn.de" in ics
    batch = json.loads((FIXTURES / "panda_monate_batch.json").read_text())
    assert len(batch) == 2
    assert all(x["error"] is False and "weeks" in x["data"] for x in batch)
    rows = json.loads((FIXTURES / "aktivitaetsdaten.json").read_text())["daten"]
    assert len(rows) >= 18
    assert {x["seite"] for x in rows} == {"kurs", "aufgabe"}
    assert (FIXTURES / "sommerzeit.ics").is_file()
    assert (FIXTURES / "ganztags.ics").is_file()
    assert (FIXTURES / "bestand_ungueltig.json").is_file()
