"""State-Schema (Notizen §4) über den Schreibweg der Ablage."""

import io
import json
import secrets

import pytest

from panda_sync.ablage import state
from panda_sync.ablage.ablage import Ablage, SecretInAusgabe
from panda_sync.ausgabe.log import Log
from panda_sync.geheim.register import SecretRegister


@pytest.fixture
def umgebung(tmp_path):
    for name in ("data", "abgaben", "state", "logs"):
        (tmp_path / name).mkdir()
    register = SecretRegister()
    log = Log.oeffne(tmp_path / "logs", register, streng=True, stderr=io.StringIO())
    yield tmp_path, register, Ablage(tmp_path, register, log)
    log.schliessen()


def test_leerer_state(umgebung):
    wurzel, _, ablage = umgebung
    s = state.lade(ablage)
    assert s.laeufe == [] and s.dateien == []


def test_lauf_vermerken_und_laden(umgebung):
    wurzel, _, ablage = umgebung
    state.vermerke_lauf(ablage, exit_code=1, zeit="2026-10-27T10:00:00Z")
    state.vermerke_lauf(ablage, exit_code=0, zeit="2026-10-28T10:00:00Z")
    s = state.lade(ablage)
    assert [(l.zeit, l.exit_code) for l in s.laeufe] == [("2026-10-27T10:00:00Z", 1), ("2026-10-28T10:00:00Z", 0)]
    roh = json.loads((wurzel / "state" / "state.json").read_text(encoding="utf-8"))
    assert set(roh) == {"version", "dateien", "teile", "kurse", "abrufe", "health", "zurueckgestellt", "laeufe"}


def test_datei_eintrag_ohne_query(umgebung):
    with pytest.raises(ValueError):
        state.DateiEintrag(quellpfad="/pluginfile.php/1/a.pdf?token=x", etag=None, groesse=1,
                           last_modified=None, sha256="0" * 64, lokaler_pfad="data/a.pdf")


def test_unbekanntes_feld_beim_laden(umgebung):
    wurzel, _, ablage = umgebung
    (wurzel / "state" / "state.json").write_text(json.dumps({"version": 1, "fremd": 1}), encoding="utf-8")
    with pytest.raises(ValueError):
        state.lade(ablage)


def test_secret_im_state_wird_nicht_geschrieben(umgebung):
    wurzel, register, ablage = umgebung
    geheim = secrets.token_hex(10)
    register.merke(geheim)
    s = state.lade(ablage)
    s.dateien.append(state.DateiEintrag(quellpfad=f"/pluginfile.php/1/{geheim}.pdf", etag=None, groesse=1,
                                        last_modified=None, sha256="0" * 64, lokaler_pfad="data/a.pdf"))
    with pytest.raises(SecretInAusgabe):
        state.speichere(ablage, s)
    assert not (wurzel / "state" / "state.json").exists()


def test_secret_mit_anfuehrungszeichen_und_backslash_im_state(umgebung):
    wurzel, register, ablage = umgebung
    geheim = 'x"' + secrets.token_urlsafe(8) + '\\y'
    register.merke(geheim)
    s = state.lade(ablage)
    s.kurse["1"] = {"semester": geheim}
    with pytest.raises(SecretInAusgabe):
        state.speichere(ablage, s)
    assert not (wurzel / "state" / "state.json").exists()



@pytest.mark.parametrize("teil",[
    {"quellidentitaet":"https://example.org/video?token=syntheticsecret"},
    {"url":"https://example.org/video?token=syntheticsecret"},
    {"quellpfad":"/video?token=syntheticsecret"},
])
def test_teil_allowlist_nimmt_keine_uri_oder_query_auf(umgebung,teil):
    wurzel,_,ablage=umgebung
    with pytest.raises(ValueError):state.speichere(ablage,state.State(teile={"test":teil}))
    assert not (wurzel/"state/state.json").exists()


def test_quellidentitaet_ist_nur_digest_und_roundtrip(umgebung):
    _,_,ablage=umgebung
    eintrag=state.DateiEintrag("vimp/m106",None,3,None,"0"*64,"data/video.mp4",quellidentitaet="1"*64)
    s=state.State(dateien=[eintrag],teile={"test":{"quellidentitaet":"2"*64,"quellpfad":"vimp/m106","ziel":"data/video.mp4"}})
    state.speichere(ablage,s);geladen=state.lade(ablage)
    assert geladen.dateien[0].quellidentitaet=="1"*64 and geladen.teile["test"]["quellidentitaet"]=="2"*64
    with pytest.raises(ValueError):state.DateiEintrag("vimp/m106",None,3,None,"0"*64,"data/video.mp4",quellidentitaet="uri?secret")



def test_auch_nachtraeglich_geaenderter_digest_wird_nicht_geschrieben(umgebung):
    wurzel,_,ablage=umgebung
    e=state.DateiEintrag("vimp/m106",None,3,None,"0"*64,"data/video.mp4")
    e.quellidentitaet="https://example.org/video?token=syntheticsecret"
    with pytest.raises(ValueError):state.speichere(ablage,state.State(dateien=[e]))
    assert not (wurzel/"state/state.json").exists()


def test_optional_vimp_quellinhalt_legacy_und_roundtrip(umgebung):
    wurzel, _, ablage = umgebung
    e = state.DateiEintrag('vimp/m106', None, 3, None, '0'*64, 'data/video.mp4', kodiert=True)
    state.speichere(ablage, state.State(dateien=[e]))
    roh = json.loads((wurzel/'state/state.json').read_text())
    assert 'quellinhalt_sha256' not in roh['dateien'][0]
    assert state.lade(ablage).dateien[0].quellinhalt_sha256 is None
    e.quellinhalt_sha256 = '1'*64
    state.speichere(ablage, state.State(dateien=[e]))
    assert state.lade(ablage).dateien[0] == e
    assert json.loads((wurzel/'state/state.json').read_text())['version'] == 1


@pytest.mark.parametrize('wert', ['', 'a'*63, 'a'*65, 'G'*64, 'A'*64, 123, False, [], 'uri?secret'])
@pytest.mark.parametrize('kanal', ['lesen', 'schreiben'])
def test_quellinhalt_ist_ausschliesslich_optional_sha256(umgebung, wert, kanal):
    wurzel, _, ablage = umgebung
    e = state.DateiEintrag('vimp/m106', None, 3, None, '0'*64, 'data/video.mp4', kodiert=True)
    if kanal == 'schreiben':
        e.quellinhalt_sha256 = wert
        with pytest.raises(ValueError): state.speichere(ablage, state.State(dateien=[e]))
        assert not (wurzel/'state/state.json').exists()
    else:
        from dataclasses import asdict
        daten = asdict(e)
        daten['quellinhalt_sha256'] = wert
        (wurzel/'state/state.json').write_text(json.dumps({'version':1,'dateien':[daten]}))
        with pytest.raises(ValueError): state.lade(ablage)


@pytest.mark.parametrize('quellpfad,kodiert', [('vimp/m106',False), ('vimp/m106',1),
    ('vimp/m0',True), ('youtube/AbCdEfGhIj0',True), ('/pluginfile.php/55/a.mp4',True)])
def test_quellinhalt_nur_fuer_bestaetigten_vimp_encode(umgebung, quellpfad, kodiert):
    _, _, ablage = umgebung
    e = state.DateiEintrag(quellpfad, None, 3, None, '0'*64, 'data/video.mp4', kodiert=kodiert)
    e.quellinhalt_sha256 = '1'*64
    with pytest.raises(ValueError): state.speichere(ablage, state.State(dateien=[e]))
