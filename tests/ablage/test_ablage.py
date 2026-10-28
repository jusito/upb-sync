"""Ablage: einziger Schreibweg (Plan §2.3, §2.4; T-14, T-15 Teil A)."""

import hashlib
import io
import json
import os
import secrets

import pytest

from panda_sync.ablage.ablage import Ablage, AbgabenGeschuetzt, PfadUngueltig, SecretInAusgabe
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.ausgabe.log import Log
from panda_sync.geheim.register import MAX_AUSSTEHEND, SecretImStrom, SecretRegister


@pytest.fixture
def register():
    return SecretRegister()


@pytest.fixture
def wurzel(tmp_path):
    for name in ("data", "abgaben", "state", "logs"):
        (tmp_path / name).mkdir()
    return tmp_path


@pytest.fixture
def log(wurzel, register):
    log = Log.oeffne(wurzel / "logs", register, streng=True, stderr=io.StringIO())
    yield log
    log.schliessen()


@pytest.fixture
def ablage(wurzel, register, log):
    return Ablage(wurzel, register, log)


def _baum(pfad):
    h = hashlib.sha256()
    for wurzel, ordner, dateien in sorted(os.walk(pfad)):
        ordner.sort()
        h.update(os.path.relpath(wurzel, pfad).encode())
        for d in sorted(dateien):
            h.update(d.encode())
            h.update((os.path.join(wurzel, d) and open(os.path.join(wurzel, d), "rb").read()))
    return h.hexdigest()


def _keine_temp(wurzel):
    return not any(n.startswith(".tmp-") for _, _, d in os.walk(wurzel) for n in d)


def test_schreibe_atomar(ablage, wurzel):
    ziel = wurzel / "data" / "WS2026-27" / "Kurs__7" / "kurs.json"
    ablage.schreibe(ziel, b"{}")
    assert ziel.read_bytes() == b"{}"
    ablage.schreibe(ziel, "neu")
    assert ziel.read_text(encoding="utf-8") == "neu"
    assert _keine_temp(wurzel)


def test_schreibe_strom(ablage, wurzel):
    ziel = wurzel / "data" / "x" / "video.mp4"
    ablage.schreibe_strom(ziel, iter([b"a" * 10, b"b" * 10]))
    assert ziel.read_bytes() == b"a" * 10 + b"b" * 10


def test_secret_im_inhalt(ablage, wurzel, register):
    geheim = secrets.token_hex(10)
    register.merke(geheim)
    ziel = wurzel / "data" / "k" / "anweisung.md"
    with pytest.raises(SecretInAusgabe):
        ablage.schreibe(ziel, f"Text {geheim} Ende")
    assert not ziel.exists()
    assert _keine_temp(wurzel)


def test_secret_im_pfad_vor_dem_ersten_byte(ablage, wurzel, register):
    geheim = secrets.token_hex(10)
    register.merke(geheim)
    with pytest.raises(SecretInAusgabe):
        ablage.schreibe(wurzel / "data" / f"Ordner {geheim}" / "a.txt", b"x")
    with pytest.raises(SecretInAusgabe):
        ablage.schreibe(wurzel / "data" / "k" / f"{geheim}.pdf", b"x")
    assert list((wurzel / "data").iterdir()) == []


def test_secret_ueber_chunkgrenze(ablage, wurzel, register):
    geheim = secrets.token_hex(16).encode()
    register.merke(geheim)
    ziel = wurzel / "data" / "k" / "datei.bin"
    teile = [b"x" * 100 + geheim[:7], geheim[7:] + b"y" * 100]
    with pytest.raises(SecretInAusgabe):
        ablage.schreibe_strom(ziel, iter(teile))
    assert not ziel.exists()
    assert _keine_temp(wurzel)


def test_abbruch_mitten_im_strom(ablage, wurzel):
    def strom():
        yield b"a" * 1000
        raise RuntimeError("Abbruch")

    ziel = wurzel / "data" / "k" / "datei.bin"
    with pytest.raises(RuntimeError):
        ablage.schreibe_strom(ziel, strom())
    assert not ziel.exists()
    assert _keine_temp(wurzel)


def test_secret_meldet_fehler_im_log(ablage, wurzel, register):
    geheim = secrets.token_hex(10)
    register.merke(geheim)
    with pytest.raises(SecretInAusgabe):
        ablage.schreibe(wurzel / "data" / "a.txt", geheim)
    inhalt = next((wurzel / "logs").iterdir()).read_text(encoding="utf-8")
    assert Fehler.SECRET_IN_AUSGABE in inhalt
    assert geheim not in inhalt


@pytest.mark.parametrize("ziel", ["logs/x.txt", "anderes/x.txt", "data/../x.txt", "data/./a/../../x.txt"])
def test_nur_unter_data_und_state(ablage, wurzel, ziel):
    with pytest.raises(PfadUngueltig):
        ablage.schreibe(wurzel / ziel, b"x")


def test_symlink_in_wurzel_abgelehnt(wurzel, register, log, tmp_path_factory):
    fremd = tmp_path_factory.mktemp("fremd")
    (wurzel / "data").rmdir()
    (wurzel / "data").symlink_to(fremd)
    with pytest.raises(PfadUngueltig):
        Ablage(wurzel, register, log).schreibe(wurzel / "data" / "a.txt", b"x")
    assert list(fremd.iterdir()) == []


def test_symlink_im_pfad_abgelehnt(ablage, wurzel, tmp_path_factory):
    fremd = tmp_path_factory.mktemp("fremd")
    (wurzel / "data" / "link").symlink_to(fremd)
    with pytest.raises(PfadUngueltig):
        ablage.schreibe(wurzel / "data" / "link" / "a.txt", b"x")
    with pytest.raises(PfadUngueltig):
        ablage.loesche(wurzel / "data" / "link" / "a.txt")
    assert list(fremd.iterdir()) == []


def test_loesche_nur_in_data(ablage, wurzel):
    ziel = wurzel / "data" / "k" / "a.txt"
    ablage.schreibe(ziel, b"x")
    ablage.loesche(wurzel / "data" / "k")
    assert not (wurzel / "data" / "k").exists()
    (wurzel / "state" / "s.json").write_text("{}")
    with pytest.raises(PfadUngueltig):
        ablage.loesche(wurzel / "state" / "s.json")


def test_finde_und_platziere_umbenennen_umsortieren_verschieben(ablage, wurzel):
    data = wurzel / "data"
    alt = ablage.platziere(data / "WS2026-27" / "Kurs__7" / "01_Alt__s3" / "02_Blatt__m42", "__m42")
    ablage.schreibe(alt / "blatt.pdf", b"pdf")
    inode = (alt / "blatt.pdf").stat().st_ino
    # umbenennen und umsortieren
    neu = data / "WS2026-27" / "Kurs__7" / "01_Alt__s3" / "05_Blatt neu__m42"
    assert ablage.finde("__m42", data) == alt
    assert ablage.platziere(neu, "__m42") == neu
    assert not alt.exists()
    # in anderen Abschnitt und anderes Semester verschieben
    weiter = data / "SS2027" / "Kurs neu__7" / "02_Anderer__s9" / "01_Blatt neu__m42"
    assert ablage.platziere(weiter, "__m42") == weiter
    assert (weiter / "blatt.pdf").stat().st_ino == inode
    assert (weiter / "blatt.pdf").read_bytes() == b"pdf"
    assert ablage.finde("__m42", data) == weiter
    assert ablage.finde("__m4", data) is None


def test_platziere_nicht_ausserhalb_data(ablage, wurzel):
    with pytest.raises(AbgabenGeschuetzt):
        ablage.platziere(wurzel / "abgaben" / "x__m1", "__m1")
    with pytest.raises(PfadUngueltig):
        ablage.platziere(wurzel / "state" / "x__m1", "__m1")


def test_abgabeordner_und_schutz(ablage, wurzel):
    abgaben = wurzel / "abgaben"
    ordner = ablage.abgabeordner("WS2026-27", "Analysis", 7, "Blatt 1", 42)
    assert ordner == abgaben / "WS2026-27" / "Analysis__7" / "Blatt 1__m42"
    assert ordner.is_dir()
    (ordner / "meine_loesung.pdf").write_bytes(b"eigene Arbeit")  # vom Nutzer
    vorher = _baum(abgaben)
    # zweimal, Kurs umbenannt, anderes Semester: nichts Neues
    assert ablage.abgabeordner("WS2026-27", "Analysis", 7, "Blatt 1", 42) == ordner
    assert ablage.abgabeordner("WS2026-27", "Analysis neu", 7, "Blatt eins", 42) == ordner
    assert ablage.abgabeordner("SS2027", "Analysis", 7, "Blatt 1", 42) == ordner
    for versuch in (
        lambda: ablage.schreibe(ordner / "meine_loesung.pdf", b"x"),
        lambda: ablage.schreibe(ordner / "neu.txt", b"x"),
        lambda: ablage.schreibe_strom(ordner / "neu.bin", iter([b"x"])),
        lambda: ablage.loesche(ordner / "meine_loesung.pdf"),
        lambda: ablage.loesche(ordner),
        lambda: ablage.platziere(abgaben / "WS2026-27" / "Analysis__7" / "Umbenannt__m42", "__m42"),
    ):
        with pytest.raises(AbgabenGeschuetzt):
            versuch()
    assert _baum(abgaben) == vorher
    # neuer Abgabeordner im umbenannten Kurs landet im vorhandenen Kursordner
    zweiter = ablage.abgabeordner("WS2026-27", "Analysis neu", 7, "Blatt 2", 43)
    assert zweiter == abgaben / "WS2026-27" / "Analysis__7" / "Blatt 2__m43"


def test_dry_run_schreibt_nichts(wurzel, register, log):
    ablage = Ablage(wurzel, register, log, dry_run=True)
    ablage.schreibe(wurzel / "data" / "k" / "a.txt", b"x")
    ablage.schreibe_strom(wurzel / "data" / "k" / "b.bin", iter([b"x"]))
    ablage.platziere(wurzel / "data" / "k__m1", "__m1")
    ablage.abgabeordner("WS2026-27", "K", 7, "A", 1)
    (wurzel / "data" / "alt").mkdir()
    ablage.loesche(wurzel / "data" / "alt")
    assert [o for o, _ in ablage.geplant] == ["schreibe", "schreibe", "platziere", "abgabeordner", "loesche"]
    assert sorted(p.name for p in (wurzel / "data").iterdir()) == ["alt"]
    assert list((wurzel / "abgaben").iterdir()) == []


def test_schreibe_json_prueft_werte_vor_der_serialisierung(ablage, wurzel, register):
    geheim = 'x"' + secrets.token_urlsafe(8) + '\\y'
    register.merke(geheim)
    ziel = wurzel / "data" / "k" / "kurs.json"
    with pytest.raises(SecretInAusgabe):
        ablage.schreibe_json(ziel, {"titel": geheim})
    with pytest.raises(SecretInAusgabe):
        ablage.schreibe(ziel, json.dumps({"titel": geheim}))
    assert not ziel.exists()
    ablage.schreibe_json(ziel, {"titel": "frei", "ids": [1, 2]})
    assert json.loads(ziel.read_text(encoding="utf-8")) == {"titel": "frei", "ids": [1, 2]}


def test_strom_mit_html_entitaeten_ueber_chunkgrenze(ablage, wurzel, register):
    geheim = secrets.token_urlsafe(18)  # 24 Byte, kodiert 216 Byte
    register.merke(geheim)
    kodiert = "".join(f"&#{ord(z):07d};" for z in geheim).encode()
    ziel = wurzel / "data" / "k" / "seite.html"
    with pytest.raises(SecretInAusgabe):
        ablage.schreibe_strom(ziel, iter([b"<p>" + kodiert[:100], kodiert[100:] + b"</p>"]))
    assert not ziel.exists()
    assert _keine_temp(wurzel)


def test_temp_datei_enthaelt_vor_dem_naechsten_chunk_kein_secret(ablage, wurzel, register):
    geheim = secrets.token_urlsafe(18)
    register.merke(geheim)
    kodiert = "".join(f"&#{ord(z)};" for z in geheim)[:-1]  # letzte Entität ohne Semikolon: noch offen
    ordner = wurzel / "data" / "k"
    gesehen = []

    def strom():
        yield b"<p>" + b"f" * 70000 + kodiert.encode()  # > Schreibpuffer: Freigegebenes liegt sofort auf der Platte
        for temp in ordner.glob(".tmp-*"):
            gesehen.append(temp.read_bytes())
        yield b"x</p>"

    with pytest.raises(SecretInAusgabe):
        ablage.schreibe_strom(ordner / "seite.html", strom())
    assert gesehen, "Temp-Datei vor dem zweiten Chunk nicht gesehen"
    assert not any(register.enthaelt(inhalt) for inhalt in gesehen)
    assert not (ordner / "seite.html").exists()
    assert _keine_temp(wurzel)


def test_strom_mit_voll_prozentkodiertem_secret_ueber_chunkgrenze(ablage, wurzel, register):
    geheim = secrets.token_urlsafe(12)
    register.merke(geheim)
    kodiert = "".join(f"%{b:02x}" for b in geheim.encode()).encode()
    teile = [b"x" * 50 + kodiert[:20], kodiert[20:] + b"y" * 50]
    with pytest.raises(SecretInAusgabe):
        ablage.schreibe_strom(wurzel / "data" / "k" / "datei.bin", iter(teile))


@pytest.mark.parametrize("modus", ["strom", "teil", "resume"])
@pytest.mark.parametrize(("art", "vergleich"), [
    ("muster", "variantenfund"),
    ("grenze", "offene_kodierung_grenze"),
    ("beide", "variantenfund_und_kodierung_grenze"),
])
def test_stromgruende_erhalten_altbestand_und_raeumen_auf(ablage, wurzel, register, log, modus, art, vergleich):
    # Hexzeichen erlauben den gleichzeitigen Fund erst nach dem ersten Resume-Chunk.
    geheim = b"deadbeefcafebabe"
    register.merke(geheim)
    grenze = b"&#x" + b"0" * (MAX_AUSSTEHEND - 3)
    daten = {"muster": geheim, "grenze": grenze + b"0", "beide": grenze + geheim}[art]
    assert register.enthaelt(daten) is (art != "grenze")
    ziel = wurzel / ("data/privater-dateiname.bin" if modus == "strom" else "state/teile/privater-dateiname.teil")
    ziel.parent.mkdir(parents=True, exist_ok=True)
    if modus == "strom":
        ablage.schreibe(ziel, b"alt")
    elif modus == "resume":
        ziel.write_bytes(daten)  # Synthetischer ungepruefter Altbestand.
    with pytest.raises(SecretInAusgabe) as info:
        if modus == "strom":
            ablage.schreibe_strom(ziel, [daten])
        else:
            ablage.schreibe_teil(ziel, [] if modus == "resume" else [daten], anhaengen=modus == "resume")
    assert info.value.vergleich == vergleich
    assert info.value.args == ()
    assert info.value.schritt == {"strom": "secret_strom", "teil": "secret_teil_strom", "resume": "secret_teil_resume"}[modus]
    zeile = json.loads(next((wurzel / "logs").iterdir()).read_text().splitlines()[-1])
    assert zeile["vergleich"] == vergleich
    assert zeile["fehler"] == "secret_in_ausgabe"
    kanaele = json.dumps(zeile) + log._stderr.getvalue()
    assert geheim.decode() not in kanaele and "privater-dateiname" not in kanaele
    assert _keine_temp(wurzel)
    if modus == "strom":
        assert ziel.read_bytes() == b"alt"
    else:
        assert not ziel.exists()


@pytest.mark.parametrize("modus", ["strom", "abschluss", "teil", "teilabschluss", "resume"])
def test_legacy_stromexception_ohne_diagnose_bleibt_sicher(ablage, wurzel, register, log, monkeypatch, modus):
    class LegacyPruefer:
        def freigeben(self, chunk):
            if modus in ("abschluss", "teilabschluss"):
                return chunk
            raise SecretImStrom

        def abschliessen(self):
            raise SecretImStrom

    monkeypatch.setattr(register, "strompruefer", LegacyPruefer)
    teil = modus in ("teil", "teilabschluss", "resume")
    ziel = wurzel / ("state/teile/x.teil" if teil else "data/alt.bin")
    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel.write_bytes(b"alt")
    with pytest.raises(SecretInAusgabe) as info:
        if teil:
            ablage.schreibe_teil(ziel, [b"neu"], anhaengen=modus == "resume")
        else:
            ablage.schreibe_strom(ziel, [b"neu"])
    assert info.value.vergleich is None
    assert info.value.args == ()
    zeile = json.loads(next((wurzel / "logs").iterdir()).read_text().splitlines()[-1])
    assert "vergleich" not in zeile
    assert "vergleich=" not in log._stderr.getvalue()
    assert _keine_temp(wurzel)
    if teil:
        assert not ziel.exists()
    else:
        assert ziel.read_bytes() == b"alt"


@pytest.mark.parametrize("vergleich", [None, "synthetic-private-diagnostic-text"])
def test_legacy_ausgabeexception_und_unbekannte_diagnose(vergleich):
    exc = SecretInAusgabe() if vergleich is None else SecretInAusgabe(vergleich=vergleich)
    assert exc.vergleich is None
    assert exc.args == ()
    assert "synthetic-private" not in repr(exc)
