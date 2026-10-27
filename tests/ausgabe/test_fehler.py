"""Fehlerkatalog und Code-Stelle."""

from panda_sync.ausgabe.fehler import Fehler, ort_von


def _wirft():
    raise RuntimeError("beliebiger Text")


def test_katalog_enthaelt_vertragscodes():
    for code in (
        "zugang_fehlt",
        "nicht_umgesetzt",
        "lauf_abgebrochen",
        "login_fehlgeschlagen",
        "passwort_abgelaufen",
        "forum_praeferenz",
        "secret_gefiltert",
        "secret_in_ausgabe",
        "redirect_ziel_abgelehnt",
        "redirect_limit",
    ):
        assert Fehler(code) == code


def test_ort_ist_modul_und_funktion_der_letzten_stelle():
    try:
        _wirft()
    except RuntimeError as exc:
        assert ort_von(exc) == f"{__name__}:_wirft"


def test_ort_ohne_traceback():
    assert ort_von(RuntimeError()) == "unbekannt:unbekannt"
