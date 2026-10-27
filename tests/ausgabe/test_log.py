"""Log: Positivliste, Secret-Filter als zweite Linie, Ausgabeziele."""

import io
import json
import logging
import secrets
import sys
import threading
import warnings

import pytest

from panda_sync.ausgabe import log as logmod
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.ausgabe.log import Log, LogFeldUnzulaessig
from panda_sync.geheim.register import SecretRegister


@pytest.fixture
def register():
    return SecretRegister()


@pytest.fixture
def stderr():
    return io.StringIO()


def _zeilen(pfad):
    return [json.loads(z) for z in pfad.read_text(encoding="utf-8").splitlines()]


def test_schreibt_json_lines_mit_zeit_und_lauf(tmp_path, register, stderr):
    log = Log.oeffne(tmp_path, register, streng=True, stderr=stderr)
    log.ereignis(regel="P4", methode="GET", host="panda.uni-paderborn.de", ids=[7], status=200)
    log.schliessen()
    (datei,) = tmp_path.iterdir()
    assert datei.name.endswith(".log")
    (zeile,) = _zeilen(datei)
    assert zeile["regel"] == "P4"
    assert zeile["ids"] == [7]
    assert zeile["lauf"] == log.lauf
    assert zeile["zeit"].endswith("Z")
    assert "P4" in stderr.getvalue()


def test_unbekanntes_feld_im_test_ist_fehler(tmp_path, register, stderr):
    log = Log.oeffne(tmp_path, register, streng=True, stderr=stderr)
    with pytest.raises(LogFeldUnzulaessig):
        log.ereignis(nachricht="freier Text")


def test_unbekanntes_feld_im_betrieb_verworfen(tmp_path, register, stderr):
    log = Log.oeffne(tmp_path, register, streng=False, stderr=stderr)
    log.ereignis(regel="P3", nachricht="freier Text")
    log.schliessen()
    zeilen = _zeilen(next(tmp_path.iterdir()))
    assert all("nachricht" not in z for z in zeilen)
    assert any(z.get("fehler") == Fehler.LOG_FELD_UNZULAESSIG for z in zeilen)
    assert any(z.get("regel") == "P3" for z in zeilen)


@pytest.mark.parametrize(
    "felder",
    [
        {"ids": ["7"]},
        {"ids": [True]},
        {"fehler": "irgendwas_freies"},
        {"ort": "freier text"},
        {"host": "evil.example.org"},
        {"regel": "X9"},
        {"status": "200"},
        {"stufe": "laut"},
        {"zeit": "2026-01-01T00:00:00Z"},
    ],
)
def test_ungueltige_werte(tmp_path, register, stderr, felder):
    log = Log.oeffne(tmp_path, register, streng=True, stderr=stderr)
    with pytest.raises(LogFeldUnzulaessig):
        log.ereignis(**felder)


def test_secret_in_zeile_wird_gefiltert(tmp_path, register, stderr):
    geheim = "schritt" + secrets.token_hex(6)
    register.merke(geheim)
    log = Log.oeffne(tmp_path, register, streng=True, stderr=stderr)
    log.ereignis(schritt=geheim)
    log.schliessen()
    inhalt = next(tmp_path.iterdir()).read_text(encoding="utf-8")
    assert geheim not in inhalt
    assert geheim not in stderr.getvalue()
    assert json.loads(inhalt)["fehler"] == Fehler.SECRET_GEFILTERT


def test_bibliothekslogging_wird_gezaehmt(tmp_path, register, stderr):
    geheim = secrets.token_hex(10)
    register.merke(geheim)
    fremd = io.StringIO()
    fremd_handler = logging.StreamHandler(fremd)
    for name in ("httpx", "httpcore", ""):
        logging.getLogger(name).addHandler(fremd_handler)
    log = Log.oeffne(tmp_path, register, streng=True, stderr=stderr)
    try:
        logmod.zaehme_bibliotheken(log)
        logging.getLogger("httpx").warning("token=%s", geheim)
        logging.getLogger("httpcore.connection").error("fehler " + geheim)
    finally:
        logmod.entzaehme_bibliotheken()
        log.schliessen()
    assert fremd.getvalue() == ""
    inhalt = next(tmp_path.iterdir()).read_text(encoding="utf-8")
    assert geheim not in inhalt
    zeilen = _zeilen(next(tmp_path.iterdir()))
    assert {z["ort"] for z in zeilen} == {"httpx:log", "httpcore.connection:log"}
    assert all(z["fehler"] == Fehler.BIBLIOTHEK_LOG for z in zeilen)


def test_fehlerkanaele_loggen_nur_klasse_und_ort(tmp_path, register, stderr):
    geheim = secrets.token_hex(10)
    register.merke(geheim)
    log = Log.oeffne(tmp_path, register, streng=True, stderr=stderr)
    alt = (sys.excepthook, threading.excepthook, warnings.showwarning)
    try:
        logmod.installiere_fehlerkanaele(log)
        try:
            raise ValueError(geheim)
        except ValueError:
            sys.excepthook(*sys.exc_info())
        with warnings.catch_warnings():
            warnings.simplefilter("always")
            warnings.showwarning = logmod._zeige_warnung  # catch_warnings setzt zurück
            warnings.warn(geheim, UserWarning)
    finally:
        sys.excepthook, threading.excepthook, warnings.showwarning = alt
        log.schliessen()
    inhalt = next(tmp_path.iterdir()).read_text(encoding="utf-8")
    assert geheim not in inhalt
    zeilen = _zeilen(next(tmp_path.iterdir()))
    assert zeilen[0]["fehler"] == Fehler.INTERNER_FEHLER
    assert zeilen[0]["ort"].endswith(":test_fehlerkanaele_loggen_nur_klasse_und_ort")
    assert zeilen[1]["fehler"] == Fehler.PYTHON_WARNUNG
    assert zeilen[1]["ort"] == "builtins:UserWarning"
