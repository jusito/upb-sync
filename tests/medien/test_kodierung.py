"""Rohdatei-Invariante und Teilschlüssel beim Neuabruf (Plan Medien-zweistufig §4.4; M4)."""

import builtins
import hashlib
import io
import os
import secrets
from dataclasses import replace
from urllib.parse import urlsplit

import pytest

from hilfen.medien_routen import range_route
from hilfen.policy_faelle import P7_URL
from panda_sync.ablage import state as zustand
from panda_sync.ablage.ablage import Ablage
from panda_sync.ablage.state import lade, speichere
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.medien import Art, MedienLink, verarbeite
from panda_sync.medien.download import Lader, MedienFehler, _quellidentitaet
from panda_sync.netz.antwort import Antwort
from panda_sync.quellen.basis import Umgebung

REL = "data/kurs/Blatt 1.mp4"
K0 = hashlib.sha256(REL.encode()).hexdigest()[:16]
K1 = hashlib.sha256((REL + "#2").encode()).hexdigest()[:16]


@pytest.fixture
def umgebung(netz, tmp_path, monkeypatch):
    u = Umgebung(netz.client, netz.kontext, Ablage(tmp_path, netz.register, netz.log), netz.log, netz.register, False)
    original = Ablage.loesche_teil
    referenziert = []

    def spion(self, pfad):
        jobs = lade(self).kodierung if (self.wurzel / "state/state.json").exists() else {}
        if pfad.stem in {e for a in jobs.values() for e in a["eingaben"]}:
            referenziert.append(pfad.stem)
        return original(self, pfad)

    monkeypatch.setattr(Ablage, "loesche_teil", spion)
    yield u
    assert referenziert == [], "loesche_teil auf einem referenzierten Schlüssel"


def route(netz, daten, **kw):
    u = urlsplit(P7_URL)
    netz.server.routen[("GET", u.hostname, u.path)] = range_route(daten, **kw)


def link(u):
    return MedienLink(Art.VIDEO, P7_URL, 1, u.ablage.wurzel / "data/kurs")


def lauf(u):
    return verarbeite([link(u)], replace(u))


def auftrag(u):
    (k, a), = lade(u.ablage).kodierung.items()
    return k, a


def teil(u, k):
    return u.ablage.wurzel / "state/teile" / f"{k}.teil"


def teildateien(u):
    return sorted(p.stem for p in (u.ablage.wurzel / "state/teile").glob("*.teil"))


def body_zaehler(monkeypatch):
    gelesen = []
    strom = Antwort.strom

    def zaehle(self, *a, **kw):
        for chunk in strom(self, *a, **kw):
            gelesen.append(len(chunk))
            yield chunk

    monkeypatch.setattr(Antwort, "strom", zaehle)
    return gelesen


@pytest.fixture
def mit_auftrag(netz, umgebung):
    route(netz, b"erste fassung " * 100)
    assert lauf(umgebung).vollstaendig
    k, a = auftrag(umgebung)
    assert k == K0 and teildateien(umgebung) == [K0]
    return k, a, teil(umgebung, k).read_bytes(), teil(umgebung, k).stat().st_mtime_ns


def test_abgebrochener_neuabruf_aendert_auftrag_nicht(netz, umgebung, mit_auftrag):
    k, a, roh, mtime = mit_auftrag
    route(netz, b"zweite fassung " * 100, etag='"v2"', abbruch_nach=50)
    assert not lauf(umgebung).vollstaendig
    assert auftrag(umgebung) == (k, a)
    assert teil(umgebung, k).read_bytes() == roh and teil(umgebung, k).stat().st_mtime_ns == mtime


def test_gleicher_inhalt_auftrag_bleibt_samt_seit(netz, umgebung, mit_auftrag, monkeypatch):
    k, a, roh, mtime = mit_auftrag
    gelesen = body_zaehler(monkeypatch)
    route(netz, b"erste fassung " * 100, etag='"v2"')  # neue Version, gleiche Bytes
    r = lauf(umgebung)
    assert r.vollstaendig and r.ausstehend == {umgebung.ablage.wurzel / REL}
    assert sum(gelesen) == len(roh)  # neu geladen ...
    assert auftrag(umgebung) == (k, a)  # ... aber Auftrag, ID und seit bleiben
    assert teildateien(umgebung) == [K0] and teil(umgebung, k).stat().st_mtime_ns == mtime
    assert set(lade(umgebung.ablage).teile) == {K0}


def test_anderer_inhalt_ein_commit_neue_id_alte_rohdatei_danach_weg(netz, umgebung, mit_auftrag, monkeypatch):
    k, a, roh, _ = mit_auftrag
    commits = []
    original = zustand.speichere

    def spion(ablage, s):
        commits.append((set(s.kodierung), set(s.teile), teil(umgebung, K0).exists()))
        return original(ablage, s)

    monkeypatch.setattr(zustand, "speichere", spion)
    route(netz, b"zweite fassung " * 100, etag='"v2"')
    assert lauf(umgebung).vollstaendig
    neu_k, neu_a = auftrag(umgebung)
    assert neu_k == K1 and neu_a["quellinhalt_sha256"] != a["quellinhalt_sha256"]
    umstellung = [c for c in commits if K1 in c[0]]
    assert umstellung[0] == ({K1}, {K1}, True)  # alter Auftrag und alte teile im selben Commit weg
    assert teildateien(umgebung) == [K1]
    # Und umgekehrt: Auftrag auf K1 → der nächste Neuabruf schreibt nach K0.
    route(netz, b"dritte fassung " * 100, etag='"v3"')
    assert lauf(umgebung).vollstaendig
    assert auftrag(umgebung)[0] == K0 and teildateien(umgebung) == [K0]


def test_fehlende_eingabe_neuabruf_und_umstellung(netz, umgebung, mit_auftrag, monkeypatch):
    k, a, roh, _ = mit_auftrag
    teil(umgebung, k).unlink()
    gelesen = body_zaehler(monkeypatch)
    r = lauf(umgebung)
    assert r.vollstaendig and sum(gelesen) == len(roh)
    neu_k, neu_a = auftrag(umgebung)
    assert neu_k == K1 and neu_a["quellinhalt_sha256"] == a["quellinhalt_sha256"]
    assert teildateien(umgebung) == [K1]


def test_offener_auftrag_mit_passendem_cache_kein_abruf_nur_lesend(netz, umgebung, mit_auftrag, monkeypatch):
    k, a, roh, mtime = mit_auftrag
    gelesen = body_zaehler(monkeypatch)
    schreibend = []
    original_open, original_os_open = builtins.open, os.open

    def spion_open(datei, modus="r", *args, **kwargs):
        if str(datei).endswith(".teil") and any(z in modus for z in "wax+"):
            schreibend.append(("open", modus))
        return original_open(datei, modus, *args, **kwargs)

    def spion_os_open(pfad, flags, *args, **kwargs):
        if str(pfad).endswith(".teil") and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC):
            schreibend.append(("os.open", flags))
        return original_os_open(pfad, flags, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", spion_open)
    monkeypatch.setattr(io, "open", spion_open)
    monkeypatch.setattr(os, "open", spion_os_open)
    r = lauf(umgebung)
    assert r.vollstaendig and r.ausstehend == {umgebung.ablage.wurzel / REL}
    assert sum(gelesen) == 0 and schreibend == []
    assert auftrag(umgebung) == (k, a) and teil(umgebung, k).stat().st_mtime_ns == mtime


def test_secret_bei_cachepruefung_auftrag_und_teile_in_einem_commit_dann_loeschen(netz, umgebung, monkeypatch):
    geheim = "SyntheticGeheim" + secrets.token_hex(8)
    route(netz, b"anfang " * 50 + geheim.encode() + b" ende")
    assert lauf(umgebung).vollstaendig
    k, _ = auftrag(umgebung)
    netz.register.merke(geheim)  # erst später bekannt: Prüfung bei der Wiederverwendung
    commits = []
    original = zustand.speichere

    def spion(ablage, s):
        commits.append((dict(s.kodierung), set(s.teile), teil(umgebung, k).exists()))
        return original(ablage, s)

    monkeypatch.setattr(zustand, "speichere", spion)
    r = lauf(umgebung)
    assert not r.vollstaendig and r.fehler == (Fehler.SECRET_IN_AUSGABE,) and not r.ausstehend
    assert commits == [({}, set(), True)]
    assert lade(umgebung.ablage).kodierung == {} and teildateien(umgebung) == []
    assert any(z.get("fehler") == "secret_in_ausgabe" and z.get("schritt") == "secret_teil_resume"
               for z in netz.logzeilen())


def test_zwei_unreferenzierte_treffer_bleiben_fehler(netz, umgebung):
    route(netz, b"daten")
    ident = _quellidentitaet(P7_URL)
    s = lade(umgebung.ablage)
    for k in ("a" * 16, "b" * 16):
        s.teile[k] = {"quellidentitaet": ident, "quellpfad": urlsplit(P7_URL).path, "ziel": REL}
    speichere(umgebung.ablage, s)
    l = Lader(netz.client, umgebung.ablage, lade(umgebung.ablage))
    with pytest.raises(MedienFehler) as fehler:
        l.lade(P7_URL, 1, umgebung.ablage.wurzel / REL, ziel_waehlen=None)
    assert fehler.value.fehler == Fehler.DOWNLOAD_UNVOLLSTAENDIG
    # Ein referenzierter Schlüssel zählt nicht als Treffer.
    s = lade(umgebung.ablage)
    s.kodierung["a" * 16] = {
        "eingaben": ["a" * 16], "quellinhalt_sha256": "1" * 64, "quellpfad": urlsplit(P7_URL).path,
        "version": {"etag": None, "groesse": 1, "last_modified": None}, "quellidentitaet": ident, "spuren": [],
        "audio": None, "dauer": None, "kurs": 1, "cmid": None, "kopien": [], "seit": "2026-11-03T09:00:00.000000Z"}
    speichere(umgebung.ablage, s)
    l = Lader(netz.client, umgebung.ablage, lade(umgebung.ablage))
    r = l.lade(P7_URL, 1, umgebung.ablage.wurzel / REL)
    assert r.schluessel == "b" * 16
