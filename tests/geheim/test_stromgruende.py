"""Feste Stromdiagnosen unterscheiden Musterfund, Kodierungsgrenze und beides."""

import pytest

from panda_sync.geheim.register import MAX_AUSSTEHEND, SecretImStrom, SecretRegister


GEHEIM = b"synthetic-stream-reason-secret"
GRENZE = b"&#x" + b"0" * (MAX_AUSSTEHEND - 3)


def _register():
    register = SecretRegister()
    register.merke(GEHEIM)
    return register


@pytest.mark.parametrize(("daten", "vergleich", "muster"), [
    (GEHEIM, "variantenfund", True),
    (GRENZE + b"0", "offene_kodierung_grenze", False),
    (GEHEIM + b" " + GRENZE + b"0", "variantenfund_und_kodierung_grenze", True),
], ids=["muster", "grenze", "beide"])
def test_unterschiedliche_payloads_unterscheiden_alle_gruende(daten, vergleich, muster):
    register = _register()
    assert register.enthaelt(daten) is muster
    assert register.strompruefer().pruefe(daten) is True
    with pytest.raises(SecretImStrom) as info:
        register.strompruefer().freigeben(daten)
    assert info.value.vergleich == vergleich
    assert info.value.args == ()
    assert GEHEIM.decode() not in repr(info.value)


def test_exakte_grenze_wird_unveraendert_freigegeben():
    register = _register()
    assert not register.enthaelt(GRENZE)
    pruefer = register.strompruefer()
    assert pruefer.freigeben(GRENZE) == b""
    assert pruefer.abschliessen() == GRENZE


def test_kodierungsgrenze_ueber_chunks_ohne_musterfund():
    register = _register()
    assert not register.enthaelt(GRENZE + b"0")
    pruefer = register.strompruefer()
    assert pruefer.freigeben(GRENZE) == b""
    with pytest.raises(SecretImStrom) as info:
        pruefer.freigeben(b"0")
    assert info.value.vergleich == "offene_kodierung_grenze"


def test_leeres_register_blockiert_auch_uebergrenze_nicht():
    pruefer = SecretRegister().strompruefer()
    daten = GEHEIM + b" " + GRENZE + b"0"
    assert pruefer.pruefe(daten) is False
    assert pruefer.ende() is False
    assert pruefer.freigeben(daten) + pruefer.abschliessen() == daten


def test_abschluss_behaelt_boolean_api_und_meldet_variantenfund():
    register = _register()
    daten = b"".join(b"&#%d;" % z for z in GEHEIM)[:-1]
    pruefer = register.strompruefer()
    assert pruefer.pruefe(daten) is False
    assert pruefer.ende() is True
    pruefer = register.strompruefer()
    pruefer.freigeben(daten)
    with pytest.raises(SecretImStrom) as info:
        pruefer.abschliessen()
    assert info.value.vergleich == "variantenfund"
    assert info.value.args == ()


@pytest.mark.parametrize("vergleich", [None, "synthetic-private-diagnostic-text"])
def test_legacy_und_unbekannte_diagnose_tragen_keinen_freitext(vergleich):
    exc = SecretImStrom() if vergleich is None else SecretImStrom(vergleich=vergleich)
    assert exc.vergleich is None
    assert exc.args == ()
    assert "synthetic-private" not in repr(exc)
