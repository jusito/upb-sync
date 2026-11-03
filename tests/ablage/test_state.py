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
    ('vimp/m0',True), ('youtube/AbCdEfGhIj0',False), ('youtube/kurz',True), ('/pluginfile.php/55/a.mp4',True)])
def test_quellinhalt_nur_fuer_bestaetigten_vimp_encode(umgebung, quellpfad, kodiert):
    _, _, ablage = umgebung
    e = state.DateiEintrag(quellpfad, None, 3, None, '0'*64, 'data/video.mp4', kodiert=kodiert)
    e.quellinhalt_sha256 = '1'*64
    with pytest.raises(ValueError): state.speichere(ablage, state.State(dateien=[e]))


# Medien-zweistufig (Plan §4, M3, M19)

ZEIT = "2026-11-03T10:00:00.000000Z"


def auftrag(**aenderung):
    a = {
        "eingaben": ["a" * 16],
        "quellinhalt_sha256": "1" * 64,
        "quellpfad": "vimp/m106",
        "version": {"etag": None, "groesse": 3, "last_modified": "Mon, 26 Oct 2026 12:00:00 GMT"},
        "quellidentitaet": "2" * 64,
        "spuren": [],
        "audio": None,
        "dauer": 3.5,
        "kurs": 980011,
        "cmid": 106,
        "kopien": [],
        "seit": ZEIT,
    }
    a.update(aenderung)
    return a


def test_youtube_quellinhalt_erlaubt(umgebung):
    _, _, ablage = umgebung
    e = state.DateiEintrag('youtube/AbCdEfGhIj0', None, 3, None, '0'*64, 'data/v.mp4', kodiert=True,
                           quellinhalt_sha256='1'*64)
    state.speichere(ablage, state.State(dateien=[e]))
    assert state.lade(ablage).dateien[0] == e


def test_warteschlange_roundtrip_und_leer_ohne_feld(umgebung):
    wurzel, _, ablage = umgebung
    yt = auftrag(eingaben=["b" * 16, "c" * 16], quellpfad="youtube/AbCdEfGhIj0", audio="copy", dauer=None,
                 cmid=None, spuren=[{"format_id": "137", "groesse": 3, "etag": None, "last_modified": None,
                                     "quellidentitaet": "3" * 64}],
                 kopien=[{"ziel": "data/kurs2/youtube__AbCdEfGhIj0.mp4", "kurs": 2, "cmid": 7}])
    s = state.State(kodierung={"a" * 16: auftrag(), "b" * 16: yt},
                    kodiermeldungen={"980011": {"epoche": "e" * 32, "nr": 4}})
    state.speichere(ablage, s)
    assert state.lade(ablage) == s
    state.speichere(ablage, state.State())
    roh = json.loads((wurzel / "state/state.json").read_text())
    assert "kodierung" not in roh and "kodiermeldungen" not in roh


@pytest.mark.parametrize("aenderung", [
    {"fremd": 1},
    {"eingaben": []},
    {"eingaben": ["a" * 16, "a" * 16]},
    {"eingaben": ["a" * 16, "b" * 16, "c" * 16]},
    {"eingaben": ["b" * 16]},  # Schlüssel ist die erste Eingabe
    {"eingaben": ["A" * 16]},
    {"quellinhalt_sha256": "x"},
    {"quellpfad": "/video.mp4?token=syntheticsecret"},
    {"quellpfad": "/video.mp4#frag"},
    {"version": {"etag": None, "groesse": 3}},
    {"version": {"etag": None, "groesse": "3", "last_modified": None}},
    {"version": {"etag": None, "groesse": 3, "last_modified": None, "url": "https://x/?t=1"}},
    {"quellidentitaet": "https://example.org/video?token=syntheticsecret"},
    {"spuren": [{"url": "https://example.org/?t=1"}]},
    {"audio": "mp3"},
    {"dauer": "3"},
    {"dauer": -1},
    {"dauer": True},
    {"kurs": 0},
    {"kurs": "980011"},
    {"cmid": True},
    {"kopien": [{"ziel": "abgaben/x.mp4", "kurs": 1, "cmid": None}]},
    {"kopien": [{"ziel": "data/../state/x.mp4", "kurs": 1, "cmid": None}]},
    {"kopien": [{"ziel": "/data/x.mp4", "kurs": 1, "cmid": None}]},
    {"kopien": [{"ziel": "data/x.mp4", "kurs": 1}]},
    {"kopien": [{"ziel": "data/x.mp4", "kurs": 1, "cmid": None, "url": "u"}]},
    {"seit": "gestern"},
    {"seit": None},
])
@pytest.mark.parametrize("kanal", ["lesen", "schreiben"])
def test_auftrag_schema_streng(umgebung, aenderung, kanal):
    wurzel, _, ablage = umgebung
    a = auftrag(**aenderung)
    statepfad = wurzel / "state/state.json"
    if kanal == "schreiben":
        with pytest.raises(ValueError):
            state.speichere(ablage, state.State(kodierung={"a" * 16: a}))
        assert not statepfad.exists()
    else:
        statepfad.write_text(json.dumps({"version": 1, "kodierung": {"a" * 16: a}}))
        vorher = statepfad.read_bytes()
        with pytest.raises(ValueError):
            state.lade(ablage)
        assert statepfad.read_bytes() == vorher


def test_fehlendes_auftragsfeld_abgelehnt(umgebung):
    _, _, ablage = umgebung
    a = auftrag()
    del a["kopien"]
    with pytest.raises(ValueError):
        state.speichere(ablage, state.State(kodierung={"a" * 16: a}))


@pytest.mark.parametrize("meldungen", [
    {"x": {"epoche": "e" * 32, "nr": 1}},
    {"0": {"epoche": "e" * 32, "nr": 1}},
    {"1": {"epoche": "kurz", "nr": 1}},
    {"1": {"epoche": "e" * 32, "nr": -1}},
    {"1": {"epoche": "e" * 32, "nr": 1, "fremd": 1}},
    [],
])
def test_gemeldet_marke_schema(umgebung, meldungen):
    _, _, ablage = umgebung
    with pytest.raises(ValueError):
        state.speichere(ablage, state.State(kodiermeldungen=meldungen))


def test_synthetische_secrets_im_auftrag_nie_in_state(umgebung):
    wurzel, register, ablage = umgebung
    geheim = secrets.token_hex(10)
    register.merke(geheim)
    a = auftrag(kopien=[{"ziel": f"data/{geheim}.mp4", "kurs": 1, "cmid": None}])
    with pytest.raises(SecretInAusgabe):
        state.speichere(ablage, state.State(kodierung={"a" * 16: a}))
    assert not (wurzel / "state/state.json").exists()


def test_reader_liest_state_von_131b068_unveraendert(umgebung):
    """M19: Format des alten Writers (ohne kodierung, ohne YouTube-Quellhash) bleibt bytegleich."""
    wurzel, _, ablage = umgebung
    alt = {
        "version": 1,
        "abrufe": {"panda-monatsansicht": {"abgerufen": "2026-10-27T00:00:00+00:00"}},
        "dateien": [
            {"etag": None, "groesse": 3, "kodiert": True, "last_modified": "Mon, 26 Oct 2026 12:00:00 GMT",
             "lokaler_pfad": "data/kurs/video.mp4", "quellidentitaet": "2" * 64, "quellinhalt_sha256": "1" * 64,
             "quellpfad": "vimp/m106", "sha256": "0" * 64, "spuren": []},
            {"etag": None, "groesse": 3, "kodiert": True, "last_modified": None,
             "lokaler_pfad": "data/kurs/youtube__AbCdEfGhIj0.mp4", "quellidentitaet": None,
             "quellpfad": "youtube/AbCdEfGhIj0", "sha256": "0" * 64,
             "spuren": [{"etag": None, "format_id": "137", "groesse": 3, "last_modified": None,
                         "quellidentitaet": "3" * 64}]},
        ],
        "health": {},
        "kurse": {"980011": {"semester": "WS2026-27"}},
        "laeufe": [{"exit_code": 1, "zeit": "2026-10-30T10:00:00Z"}],
        "teile": {"a" * 16: {"etag": None, "gesamt": 3, "laenge": 3, "quellidentitaet": "2" * 64,
                             "quellpfad": "vimp/m106", "sha256": "1" * 64, "vollstaendig": True,
                             "version": {"etag": None, "groesse": 3, "last_modified": None},
                             "ziel": "data/kurs/video.mp4"}},
        "zurueckgestellt": [],
    }
    pfad = wurzel / "state/state.json"
    pfad.write_text(json.dumps(alt, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    vorher = pfad.read_bytes()
    geladen = state.lade(ablage)
    assert geladen.kodierung == {} and geladen.kodiermeldungen == {}
    state.speichere(ablage, geladen)
    assert pfad.read_bytes() == vorher


# Dienststand state/kodierdienst.json (Plan §4.3)

def dienststand(**aenderung):
    d = {
        "version": 1,
        "epoche": "e" * 32,
        "naechste_nr": 3,
        "herzschlag": ZEIT,
        "versuch": {"auftrag": "a" * 16, "quellinhalt_sha256": "1" * 64, "beginn": ZEIT, "abbruch": None},
        "fehlschlaege": {"a" * 16: {"quellinhalt_sha256": "1" * 64, "seit": ZEIT, "anzahl": 1}},
        "verworfen": [{"nr": 1, "auftrag": "b" * 16, "kurs": 980011, "cmid": None, "fehler": "ffmpeg_fehler",
                       "zeit": ZEIT}],
        "wiederholungen": {"a" * 16: {"nr": 2, "kurs": 980011, "cmid": 106, "fehler": "kodierung_absturz",
                                      "anzahl": 1, "zuletzt": ZEIT}},
    }
    d.update(aenderung)
    return d


def test_dienststand_roundtrip_und_fehlend(umgebung):
    wurzel, _, ablage = umgebung
    assert state.lade_dienststand(ablage) is None
    d = dienststand()
    state.speichere_dienststand(ablage, d)
    assert state.lade_dienststand(ablage) == d
    assert (wurzel / "state/kodierdienst.json").is_file()
    neu = state.neuer_dienststand()
    assert neu["epoche"] != state.neuer_dienststand()["epoche"]
    state.speichere_dienststand(ablage, neu)
    assert state.lade_dienststand(ablage) == neu


@pytest.mark.parametrize("aenderung", [
    {"fremd": 1},
    {"version": 2},
    {"epoche": "x"},
    {"naechste_nr": 0},
    {"herzschlag": "jetzt"},
    {"versuch": {"auftrag": "a" * 16}},
    {"fehlschlaege": {"a" * 16: {"quellinhalt_sha256": "1" * 64, "seit": ZEIT, "anzahl": 0}}},
    {"verworfen": [{"nr": 1, "auftrag": "b" * 16, "kurs": 1, "cmid": None, "fehler": "freitext", "zeit": ZEIT}]},
    {"verworfen": [{"nr": 1, "auftrag": "b" * 16, "kurs": 1, "cmid": None, "fehler": "ffmpeg_fehler",
                    "zeit": ZEIT, "text": "x"}]},
    {"wiederholungen": {"zz": {}}},
])
def test_dienststand_unbekanntes_feld_ungueltig(umgebung, aenderung):
    wurzel, _, ablage = umgebung
    d = dienststand(**aenderung)
    with pytest.raises(ValueError):
        state.speichere_dienststand(ablage, d)
    assert not (wurzel / "state/kodierdienst.json").exists()
    (wurzel / "state/kodierdienst.json").write_text(json.dumps(d))
    assert state.lade_dienststand(ablage) is None
    (wurzel / "state/kodierdienst.json").write_text("{kaputt")
    assert state.lade_dienststand(ablage) is None
