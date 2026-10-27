"""policy.pruefe gegen alle Fälle aus Plan §4; Doku-Abgleich; Meta-Test."""

import re
from collections import defaultdict
from pathlib import Path

import pytest

from hilfen.policy_faelle import FAELLE, GESPERRTE_IDS, baue_request, kontext_fuer
from panda_sync.netz import policy
from panda_sync.netz.regeln import REGELN

POLICY_MD = Path(__file__).resolve().parents[2] / "docs" / "request-policy.md"


@pytest.mark.parametrize("fall", FAELLE, ids=str)
def test_fall(fall):
    kontext = kontext_fuer(fall)
    ergebnis = policy.pruefe(
        baue_request(fall), kontext, kurs=fall.kurs, ursprung=fall.ursprung, eingabe_url=fall.url
    )
    if fall.erlaubt:
        assert isinstance(ergebnis, policy.Erlaubt), ergebnis
        assert ergebnis.regel.id == fall.regel
    else:
        assert isinstance(ergebnis, policy.Abgelehnt), ergebnis
        assert ergebnis.fehler == fall.fehler
        assert ergebnis.regel == fall.regel


def test_doku_abgleich_ids():
    text = POLICY_MD.read_text(encoding="utf-8")
    ids_doku = set(re.findall(r"^\| ([PVACWY]\d+) \|", text, flags=re.MULTILINE))
    ids_code = {r.id for r in REGELN}
    assert ids_doku == ids_code
    assert len(ids_doku) == 32


def test_meta_jede_id_erlaubt_und_abgelehnt():
    erlaubt, abgelehnt = defaultdict(int), defaultdict(int)
    for fall in FAELLE:
        if fall.regel:
            (erlaubt if fall.erlaubt else abgelehnt)[fall.regel] += 1
    for regel_id in {r.id for r in REGELN}:
        assert abgelehnt[regel_id] > 0, f"kein Abgelehnt-Fall für {regel_id}"
        if regel_id in GESPERRTE_IDS:
            assert erlaubt[regel_id] == 0
        else:
            assert erlaubt[regel_id] > 0, f"kein Erlaubt-Fall für {regel_id}"


def test_gepruefter_request_nur_aus_policy():
    with pytest.raises(TypeError):
        policy.GepruefterRequest(object(), object())


def test_regel_hat_beleg():
    for regel in REGELN:
        assert regel.beleg.startswith("request-policy.md §"), regel.id


def test_streaming_body_wird_abgelehnt():
    import httpx

    from panda_sync.ausgabe.fehler import Fehler
    from panda_sync.netz.kontext import Kontext

    def strom():
        yield b"username=x"

    request = httpx.Request("POST", "https://panda.uni-paderborn.de/login/index.php", content=strom())
    ergebnis = policy.pruefe(request, Kontext())
    assert isinstance(ergebnis, policy.Abgelehnt)
    assert ergebnis.fehler == Fehler.BODY_UNGUELTIG
