"""Kopfprüfung, Versionsvergleich und geprüfte Teildateien für P7/V3/Y3."""

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from urllib.parse import unquote_to_bytes, urlsplit

from panda_sync.ablage.ablage import Ablage, PfadUngueltig, SecretInAusgabe
from panda_sync.ablage.state import DateiEintrag, State, lade, speichere
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.netz.kontext import normalisiere
from panda_sync.netz.antwort import Antwort, NetzFehler
from panda_sync.netz.regeln import HOST_VIMP

_RANGE = re.compile(r"bytes ([0-9]+)-([0-9]+)/([0-9]+)")
_ETAG = re.compile(r'"[\x21\x23-\x7e\x80-\xff]*"')


class MedienFehler(Exception):
    def __init__(self, fehler: Fehler, *, schritt: str | None = None):
        self.fehler = fehler
        self.schritt = schritt
        super().__init__(fehler.value)


def lies(pfad: Path):
    with open(pfad, "rb") as datei:
        while teil := datei.read(65536):
            yield teil


def sha256(pfad: Path) -> str:
    h = hashlib.sha256()
    for chunk in lies(pfad):
        h.update(chunk)
    return h.hexdigest()


def stark(etag: str | None) -> bool:
    return isinstance(etag, str) and _ETAG.fullmatch(etag) is not None


def kopf(antwort):
    k = antwort.kopf
    if antwort.status not in (200, 206) or k.get("content-encoding", "identity").lower() != "identity":
        raise MedienFehler(Fehler.DOWNLOAD_ANTWORT)
    if k.get("content-type", "").split(";", 1)[0].strip().lower() in ("text/html", "application/xhtml+xml"):
        raise MedienFehler(Fehler.DOWNLOAD_ANTWORT)
    bereich = None
    if antwort.status == 206:
        m = _RANGE.fullmatch(k.get("content-range", ""))
        if not m:
            raise MedienFehler(Fehler.DOWNLOAD_UNVOLLSTAENDIG)
        bereich = tuple(map(int, m.groups()))
        if not 0 <= bereich[0] <= bereich[1] < bereich[2]:
            raise MedienFehler(Fehler.DOWNLOAD_UNVOLLSTAENDIG)
    try:
        laenge = int(k["content-length"]) if "content-length" in k else None
        if laenge is not None and laenge < 0:
            raise ValueError
    except ValueError:
        raise MedienFehler(Fehler.DOWNLOAD_UNVOLLSTAENDIG) from None
    if bereich and laenge is not None and laenge != bereich[1] - bereich[0] + 1:
        raise MedienFehler(Fehler.DOWNLOAD_UNVOLLSTAENDIG)
    groesse = bereich[2] if bereich else laenge
    return {"etag": k.get("etag"), "groesse": groesse, "last_modified": k.get("last-modified")}, bereich


def _quellidentitaet(url: str, *bindung: str) -> str:
    """Nur ein Digest verlässt den Speicher; unterschiedliche Request-URIs sind verschiedene Ressourcen."""
    kanonisch = json.dumps([normalisiere(url), *bindung], ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(kanonisch.encode("ascii")).hexdigest()


def _vimp_ressource(url: str, kurs: int, quellpfad: str | None):
    u = urlsplit(normalisiere(url))
    if (type(kurs) is not int or kurs <= 0 or quellpfad is None
            or re.fullmatch(r"vimp/m[1-9][0-9]*", quellpfad) is None
            or u.scheme != "https" or u.netloc != HOST_VIMP
            or re.fullmatch(r"/getMedium/[A-Za-z0-9._~%-]{1,200}\.mp4", u.path) is None):
        return None
    return u


def _vimp_identitaet(url: str, kurs: int, quellpfad: str | None) -> str | None:
    """Enge Inhaltsannahme: nur der eindeutige Auth-token-Wert ist nicht inhaltsbestimmend."""
    u = _vimp_ressource(url, kurs, quellpfad)
    if u is None:
        return None
    felder = u.query.split("&")
    namen = set()
    token = None
    for i, feld in enumerate(felder):
        name, gleich, wert = feld.partition("=")
        dekodiert = unquote_to_bytes(name).lower()
        if dekodiert in namen or (dekodiert == b"token" and name != "token"):
            return None
        namen.add(dekodiert)
        if name == "token":
            if not gleich or not wert:
                return None
            token = i
    if token is None:
        return None
    felder[token] = "token="
    bereinigt = u._replace(query="&".join(felder)).geturl()
    kanonisch = json.dumps(["vimp-inhalt-v1", kurs, quellpfad, bereinigt],
                          ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(kanonisch.encode("ascii")).hexdigest()


def gleiche_version(a, b) -> bool:
    if stark(a.etag) and stark(b["etag"]):
        return a.etag == b["etag"]
    return (
        a.groesse is not None
        and a.last_modified is not None
        and a.groesse == b["groesse"]
        and a.last_modified == b["last_modified"]
    )


@dataclass
class Download:
    teil: Path | None
    schluessel: str
    quellpfad: str
    version: dict
    unveraendert: bool = False
    video: bool = False
    integritaet_defekt: bool = False
    quellidentitaet: str | None = None
    ziel: Path | None = None
    vimp: bool = False
    quellinhalt_sha256: str | None = None
    auftrag: str | None = None  # Cachetreffer: offener Kodierauftrag für dieses Ziel (Plan Medien-zweistufig §4.4)
    _kodiernachweis: DateiEintrag | None = field(default=None, init=False, repr=False)


class Lader:
    def __init__(self, client, ablage: Ablage, state: State):
        self.client, self.ablage, self.state = client, ablage, state

    def _speichere(self, *, teil_key=None, datei=None):
        # B/C können zwischen Download und Kodierung denselben State weitergeschrieben haben.
        aktuell = lade(self.ablage) if (self.ablage.wurzel / "state/state.json").exists() else self.state
        if teil_key is not None:
            if teil_key in self.state.teile:
                aktuell.teile[teil_key] = self.state.teile[teil_key]
            else:
                aktuell.teile.pop(teil_key, None)
        if datei is not None:
            aktuell.dateien = [e for e in aktuell.dateien if e.lokaler_pfad != datei.lokaler_pfad] + [datei]
        speichere(self.ablage, aktuell)
        self.state = aktuell

    def schluessel(self, ziel: Path, *, zweit: bool = False) -> str:
        """K0 = sha256(rel. ziel)[:16]; K1 mit Suffix `#2` für den Neuabruf neben einem offenen Auftrag."""
        rel = str(ziel.relative_to(self.ablage.wurzel)) + ("#2" if zweit else "")
        return hashlib.sha256(rel.encode()).hexdigest()[:16]

    def referenziert(self) -> set[str]:
        """Teilschlüssel, auf die ein gespeicherter Kodierauftrag verweist; sie bleiben unberührt (§4.4)."""
        return {e for a in self.state.kodierung.values() for e in a["eingaben"]}

    def offener_auftrag(self, ziel: Path):
        rel = str(ziel.relative_to(self.ablage.wurzel))
        for k, a in self.state.kodierung.items():
            if (self.state.teile.get(a["eingaben"][0]) or {}).get("ziel") == rel:
                return k, a
        return None

    def auftragstreffer(self, ziel: Path, quellpfad: str, identitaeten, version) -> tuple[str, str] | None:
        """Offener Auftrag, dessen vollständige Eingabe zu Identität, Version und SHA-256 passt: kein Abruf."""
        offen = self.offener_auftrag(ziel)
        if offen is None or len(offen[1]["eingaben"]) != 1 or offen[1]["quellpfad"] != quellpfad:
            return None
        k, a = offen
        e = a["eingaben"][0]
        t = self.state.teile.get(e) or {}
        teil = self.ablage.wurzel / "state" / "teile" / f"{e}.teil"
        try:
            gueltig = (t.get("vollstaendig") is True and t.get("quellpfad") == quellpfad
                       and t.get("quellidentitaet") in identitaeten and t.get("version") == version
                       and not teil.is_symlink() and teil.is_file() and teil.stat().st_size == t.get("laenge")
                       and sha256(teil) == t.get("sha256"))
        except OSError:
            gueltig = False
        return (k, e) if gueltig else None

    def _pruefe_cache(self, teil: Path) -> None:
        """Erneute Secretprüfung eines unreferenzierten Quellcaches, nur lesend; ein Treffer löscht ihn (wie bisher)."""
        try:
            self.ablage.pruefe_teil(teil)
        except SecretInAusgabe:
            self.ablage.loesche_teil(teil)
            raise

    def eintrag(self, ziel: Path):
        rel = str(ziel.relative_to(self.ablage.wurzel))
        return next((e for e in self.state.dateien if e.lokaler_pfad == rel), None)

    def intakt(self, ziel: Path, eintrag) -> bool:
        self.ablage._teile(ziel, ("data",))
        return bool(eintrag and ziel.is_file() and sha256(ziel) == eintrag.sha256)

    def _teilkey(self, ziel: Path, identitaet: str, key: str, *, legacy=None, quellpfad=None, zweit=None):
        # Nach einem B-Ordnerwechsel darf der alte, ressourcengebundene Teil weiterleben.
        rel = str(ziel.relative_to(self.ablage.wurzel))
        identitaeten = (identitaet,) if legacy is None else (identitaet, legacy)
        belegt = self.referenziert()  # Rohdateien offener Aufträge sind kein Cache und kein Schreibziel
        passend = [k for k,v in self.state.teile.items()
                   if k not in belegt and v.get("ziel") == rel and v.get("quellidentitaet") in identitaeten
                   and (quellpfad is None or v.get("quellpfad") == quellpfad)]
        if len(passend) > 1:
            raise MedienFehler(Fehler.DOWNLOAD_UNVOLLSTAENDIG)
        if passend:
            key = passend[0]
            if not isinstance(key,str) or not re.fullmatch(r"[0-9a-f]{16}",key):
                raise PfadUngueltig
            return key
        frei = [k for k in (key, zweit) if k is not None and k not in belegt]
        if not frei:
            raise MedienFehler(Fehler.DOWNLOAD_UNVOLLSTAENDIG)
        key = frei[0]
        if key in self.state.teile and (
            self.state.teile[key].get("ziel") != rel
            or (quellpfad is not None and self.state.teile[key].get("quellpfad") != quellpfad)
        ):
            # Der alte Standardschlüssel kann nach einer Bewegung einem anderen Ziel gehören.
            raise MedienFehler(Fehler.DOWNLOAD_UNVOLLSTAENDIG)
        return key

    def _teilzustand(self, ziel: Path, identitaet: str, *, legacy=None, quellpfad=None):
        key = self._teilkey(ziel, identitaet, self.schluessel(ziel), legacy=legacy, quellpfad=quellpfad,
                            zweit=self.schluessel(ziel, zweit=True))
        teil = self.ablage.wurzel / "state" / "teile" / f"{key}.teil"
        teile = self.ablage._teile(teil, ("state",))
        self.ablage._pruefe_namen(*teile)
        vorher = self.state.teile.get(key, {})
        identitaeten = (identitaet,) if legacy is None else (identitaet, legacy)
        if (vorher.get("quellidentitaet") not in identitaeten
                or (quellpfad is not None and vorher.get("quellpfad") != quellpfad)):
            vorher = {}
        start = (
            teil.stat().st_size if teil.exists() and not vorher.get("vollstaendig") and stark(vorher.get("etag")) else 0
        )
        return key, teil, vorher, start

    def lade(
        self,
        url: str,
        kurs: int,
        ziel: Path,
        *,
        quellpfad: str | None = None,
        wiederaufnahme: bool = True,
        ziel_waehlen=None,
    ) -> Download:
        uri_identitaet = _quellidentitaet(url)
        ist_vimp = _vimp_ressource(url, kurs, quellpfad) is not None
        vimp = _vimp_identitaet(url, kurs, quellpfad)
        identitaet = vimp or uri_identitaet
        legacy = uri_identitaet if vimp is not None else None
        bindung = {"legacy": legacy, "quellpfad": quellpfad} if ist_vimp else {}
        key, teil, vorher, start = self._teilzustand(ziel, identitaet, **bindung)
        if not wiederaufnahme or ist_vimp:
            start = 0
        alt = self.eintrag(ziel)
        intakt = self.intakt(ziel, alt)
        if alt and not intakt:
            self.ablage._log.ereignis(schritt="integritaet_abweichung")
        for versuch in range(2):
            with self.client.senden(
                "GET", url, kurs=kurs, headers={"Accept-Encoding": "identity"}, range=(start, None)
            ) as antwort:
                if ist_vimp and antwort.regel != "V3":
                    raise MedienFehler(Fehler.DOWNLOAD_ANTWORT)
                try:
                    version, bereich = kopf(antwort) if antwort.status != 416 else ({}, None)
                except MedienFehler as exc:
                    if start and versuch == 0 and exc.fehler == Fehler.DOWNLOAD_UNVOLLSTAENDIG:
                        start = 0
                        self.ablage.loesche_teil(teil)
                        self.state.teile.pop(key, None)
                        continue
                    raise
                if start and antwort.status == 200:
                    start = 0
                elif start and (
                    antwort.status != 206
                    or version["etag"] != vorher.get("etag")
                    or not stark(version["etag"])
                    or bereich[0] != start
                    or bereich[2] != vorher.get("gesamt")
                ):
                    start = 0
                    self.ablage.loesche_teil(teil)
                    self.state.teile.pop(key, None)
                    if versuch == 0:
                        continue
                    raise MedienFehler(Fehler.DOWNLOAD_UNVOLLSTAENDIG)
                if antwort.status == 416 or (bereich and bereich[0] != start):
                    raise MedienFehler(Fehler.DOWNLOAD_UNVOLLSTAENDIG)
                ist_video = antwort.kopf.get("content-type", "").lower().startswith("video/")
                if ziel_waehlen is not None:
                    endziel = ziel_waehlen(ist_video)
                    self.ablage._teile(endziel, ("data",))
                    if endziel != ziel:
                        if start:
                            # Der Typwechsel hat auch den lokalen Teilschlüssel geändert.
                            antwort.close()
                            return self.lade(url, kurs, endziel, quellpfad=quellpfad, wiederaufnahme=wiederaufnahme)
                        ziel = endziel
                        key, teil, vorher, _ = self._teilzustand(ziel, identitaet, **bindung)
                        alt = self.eintrag(ziel)
                        intakt = self.intakt(ziel, alt)
                r = Download(
                    teil,
                    key,
                    quellpfad or urlsplit(url).path,
                    version,
                    video=ist_video,
                    integritaet_defekt=bool(alt and not intakt),
                    quellidentitaet=identitaet,
                    ziel=ziel,
                    vimp=ist_vimp and antwort.regel == "V3",
                )
                if (
                    intakt
                    and alt.quellpfad == r.quellpfad
                    and (alt.quellidentitaet == identitaet
                         or (legacy is not None and alt.quellidentitaet == legacy))
                    and gleiche_version(alt, version)
                ):
                    if (legacy is not None and alt.quellidentitaet == legacy and alt.kodiert
                            and not self.ablage.dry_run):
                        self._speichere(datei=replace(alt, quellidentitaet=identitaet))
                    r.unveraendert = True
                    return r
                if self.ablage.dry_run:
                    self.ablage.geplant.append(("download", ziel))
                    return r
                identitaeten = (identitaet,) if legacy is None else (identitaet, legacy)
                treffer = self.auftragstreffer(ziel, r.quellpfad, identitaeten, version)
                if treffer is not None:
                    # Offener Auftrag mit passender Rohdatei: kein Body; der Aufrufer prüft nur lesend.
                    r.auftrag, r.schluessel = treffer
                    r.teil = self.ablage.wurzel / "state" / "teile" / f"{r.schluessel}.teil"
                    return r
                # Vollständige, unreferenzierte Videoquelle weiterverwenden (z. B. aus einem Lauf vor D58).
                if (
                    vorher.get("vollstaendig")
                    and teil.exists()
                    and (not ist_vimp or (
                        vorher.get("laenge") == teil.stat().st_size
                        and vorher.get("gesamt") == version["groesse"]
                        and (version["groesse"] is None or teil.stat().st_size == version["groesse"])
                    ))
                    and (
                        stark(version["etag"])
                        or (version["groesse"] is not None and version["last_modified"] is not None)
                    )
                    and vorher.get("version") == version
                    and sha256(teil) == vorher.get("sha256")
                ):
                    self._pruefe_cache(teil)
                    if legacy is not None and vorher.get("quellidentitaet") == legacy:
                        self.state.teile[key] = {**vorher, "quellidentitaet": identitaet}
                        self._speichere(teil_key=key)
                    self._pruefe_vimp_bestand(r, alt)
                    return r
                if not start:
                    self.ablage.loesche_teil(teil)
                try:
                    laenge = self.ablage.schreibe_teil(teil, antwort.strom(), anhaengen=bool(start))
                    if version["groesse"] is not None and laenge != version["groesse"]:
                        raise MedienFehler(Fehler.DOWNLOAD_UNVOLLSTAENDIG)
                    self.state.teile[key] = {
                        "quellidentitaet": identitaet,
                        "quellpfad": r.quellpfad,
                        "ziel": str(ziel.relative_to(self.ablage.wurzel)),
                        "etag": version["etag"],
                        "gesamt": version["groesse"],
                        "laenge": laenge,
                        "vollstaendig": True,
                        "version": version,
                        "sha256": sha256(teil),
                    }
                except BaseException:
                    if teil.exists() and stark(version["etag"]):
                        self.state.teile[key] = {
                            "quellidentitaet": identitaet,
                            "quellpfad": r.quellpfad,
                            "ziel": str(ziel.relative_to(self.ablage.wurzel)),
                            "etag": version["etag"],
                            "gesamt": version["groesse"],
                            "laenge": teil.stat().st_size,
                        }
                    else:
                        self.ablage.loesche_teil(teil)
                        self.state.teile.pop(key, None)
                    self._speichere(teil_key=key)
                    raise
                self._speichere(teil_key=key)
                self._pruefe_vimp_bestand(r, alt)
                return r
        raise MedienFehler(Fehler.DOWNLOAD_UNVOLLSTAENDIG)

    def pruefe_quellinhalt(self, r: Download):
        """Vor Encoder und Replace denselben vollständigen, auftragsgebundenen Input verlangen."""
        if not r.vimp:
            return None
        vorher = self.state.teile.get(r.schluessel, {})
        if (r.teil is None or r.ziel is None or r.quellinhalt_sha256 is None
                or r.teil != self.ablage.wurzel / "state/teile" / f"{r.schluessel}.teil"
                or vorher.get("vollstaendig") is not True
                or vorher.get("quellidentitaet") != r.quellidentitaet
                or vorher.get("quellpfad") != r.quellpfad
                or vorher.get("ziel") != str(r.ziel.relative_to(self.ablage.wurzel))
                or vorher.get("version") != r.version
                or vorher.get("gesamt") != r.version["groesse"]
                or vorher.get("sha256") != r.quellinhalt_sha256):
            raise MedienFehler(Fehler.DOWNLOAD_UNVOLLSTAENDIG)
        teile = self.ablage._teile(r.teil, ("state",))
        self.ablage._pruefe_namen(*teile)
        if (r.teil.stat().st_size != vorher.get("laenge")
                or (r.version["groesse"] is not None and r.teil.stat().st_size != r.version["groesse"])
                or sha256(r.teil) != r.quellinhalt_sha256):
            raise MedienFehler(Fehler.DOWNLOAD_UNVOLLSTAENDIG)
        return r.quellinhalt_sha256

    def _pruefe_vimp_bestand(self, r: Download, alt):
        if not r.vimp:
            return
        r.quellinhalt_sha256 = self.state.teile[r.schluessel]["sha256"]
        self.pruefe_quellinhalt(r)
        if (alt and alt.kodiert is True and alt.quellpfad == r.quellpfad
                and alt.quellinhalt_sha256 == r.quellinhalt_sha256 and self.intakt(r.ziel, alt)):
            # Nach dem Quellenlesen erneut geprüft; alte Encoded-Bytes niemals neu "bestätigen".
            self._speichere(datei=replace(alt, **r.version, quellidentitaet=r.quellidentitaet))
            self.entferne(r)
            r.unveraendert = True

    def _bereite_neukodierung_vor(self, r: Download, ziel: Path):
        """Ein bestätigter, noch roher lokaler Bestand ist die Quelle für die nötige Kodierung."""
        if not self.ablage.dry_run:
            roh_hash = self.eintrag(ziel).sha256 if r.vimp else None
            if r.schluessel in self.state.teile:
                # Vor Überschreiben darf kein älterer Cache-Nachweis die neuen Bytes beschreiben.
                self.state.teile.pop(r.schluessel)
                self._speichere(teil_key=r.schluessel)
            try:
                laenge = self.ablage.schreibe_teil(r.teil, lies(ziel))
                kopie_hash = sha256(r.teil)
                if r.vimp and kopie_hash != roh_hash:
                    raise MedienFehler(Fehler.DOWNLOAD_UNVOLLSTAENDIG)
            except BaseException:
                self.ablage.loesche_teil(r.teil)
                raise
            self.state.teile[r.schluessel] = {
                "quellidentitaet": r.quellidentitaet,
                "quellpfad": r.quellpfad,
                "ziel": str(ziel.relative_to(self.ablage.wurzel)),
                "etag": r.version["etag"],
                "gesamt": r.version["groesse"],
                "laenge": laenge,
                "vollstaendig": True,
                "version": r.version,
                "sha256": kopie_hash,
            }
            self._speichere(teil_key=r.schluessel)
            if r.vimp:
                r.quellinhalt_sha256 = self.state.teile[r.schluessel]["sha256"]
        r.unveraendert = False

    def bestaetige(self, r: Download, ziel: Path, *, kodiert: bool = False, spuren=None):
        if r.unveraendert:
            return
        if self.ablage.dry_run:
            self.ablage.geplant.append(("schreibe", ziel))
            return
        if not kodiert:
            # Identische Bytes ohne Validator nicht erneut ersetzen.
            if not ziel.exists() or sha256(ziel) != sha256(r.teil):
                self.ablage.schreibe_strom(
                    ziel, lies(r.teil), vor_ersetzen=lambda temp: self.pruefe_eintrag(r, ziel, temp)
                )
        self.trage_ein(r, ziel, kodiert=kodiert, spuren=spuren)
        self.entferne(r)

    def pruefe_eintrag(self, r: Download, ziel: Path, temp: Path, *, kodiert=False, spuren=None):
        quellhash = self.pruefe_quellinhalt(r) if kodiert else None
        e = DateiEintrag(
            r.quellpfad,
            **r.version,
            sha256=sha256(temp),
            lokaler_pfad=str(ziel.relative_to(self.ablage.wurzel)),
            kodiert=kodiert,
            spuren=spuren or [],
            quellidentitaet=r.quellidentitaet,
            quellinhalt_sha256=quellhash,
        )
        if self.ablage._register.enthaelt_struktur(asdict(e)):
            self.ablage._secret_gefunden("secret_dateieintrag")
        if r.vimp and kodiert:
            r._kodiernachweis = e

    def trage_ein(self, r: Download, ziel: Path, *, kodiert=False, spuren=None):
        e = r._kodiernachweis if r.vimp and kodiert else None
        if e is not None:
            if e.lokaler_pfad != str(ziel.relative_to(self.ablage.wurzel)):
                raise MedienFehler(Fehler.DOWNLOAD_UNVOLLSTAENDIG)
        else:
            e = DateiEintrag(
                r.quellpfad,
                **r.version,
                sha256=sha256(ziel),
                lokaler_pfad=str(ziel.relative_to(self.ablage.wurzel)),
                kodiert=kodiert,
                spuren=spuren or [],
                quellidentitaet=r.quellidentitaet,
            )
        self._speichere(datei=e)
        if r.integritaet_defekt:
            self.ablage._log.ereignis(schritt="integritaet_wiederhergestellt")

    def entferne(self, r: Download):
        if r.teil is not None:
            self.ablage.loesche_teil(r.teil)
        self.state.teile.pop(r.schluessel, None)
        self._speichere(teil_key=r.schluessel)

    def _youtube_antwort(self, url, kurs, *, range=None):
        a = self.client.senden("GET", url, kurs=kurs, headers={"Accept-Encoding": "identity"}, range=range)
        try:
            while a.status in (301, 302, 303, 307, 308):
                alt, a = a, None
                try:
                    ergebnis = self.client.redirect(alt, kurs=kurs)
                    if isinstance(ergebnis, Antwort):
                        a = ergebnis
                finally:
                    alt.close()
                if a is None:
                    raise MedienFehler(Fehler.YOUTUBE_VERSION,
                                       schritt=ergebnis.schritt or "youtube_redirect_ziel")
            return a
        except BaseException:
            if a is not None:
                a.close()
            raise

    def lade_youtube(self, spuren: list[dict], kurs: int, ziel: Path, quellpfad: str):
        """Y3: mehrere Antworten nur mit starkem identischem ETag; sonst genau eine Antwort."""
        antworten = []
        versionen = []
        schritt = "youtube_erstkopf"
        try:
            for spur in spuren:
                groesse = spur.get("filesize")
                if not isinstance(groesse, int) or groesse <= 0:
                    raise MedienFehler(Fehler.YOUTUBE_KEIN_FORMAT)
                ende = min(groesse, 10 * 1024 * 1024) - 1
                a = self._youtube_antwort(spur["url"], kurs, range=(0, ende))
                antworten.append(a)
                if a.status not in (200, 206):
                    raise MedienFehler(Fehler.YOUTUBE_VERSION, schritt="youtube_erststatus")
                if a.kopf.get("content-encoding", "identity") != "identity":
                    raise MedienFehler(Fehler.YOUTUBE_VERSION, schritt="youtube_encoding")
                if not stark(a.kopf.get("etag")) or not a.kopf.get("content-range"):
                    a.close()
                    a = self._youtube_antwort(spur["url"], kurs)
                    antworten[-1] = a
                    if a.status != 200:
                        raise MedienFehler(Fehler.YOUTUBE_VERSION, schritt="youtube_fallbackstatus")
                    schritt = "youtube_fallbackkopf"
                    v, bereich = kopf(a)
                    if v["groesse"] is not None and v["groesse"] != groesse:
                        raise MedienFehler(Fehler.YOUTUBE_VERSION, schritt="youtube_gesamtgroesse")
                    v["groesse"] = groesse
                else:
                    schritt = "youtube_erstkopf"
                    v, bereich = kopf(a)
                    if a.status != 206:
                        raise MedienFehler(Fehler.YOUTUBE_VERSION, schritt="youtube_rangestatus")
                    if bereich[2] != groesse:
                        raise MedienFehler(Fehler.YOUTUBE_VERSION, schritt="youtube_gesamtgroesse")
                    if bereich[:2] != (0, ende):
                        raise MedienFehler(Fehler.YOUTUBE_VERSION, schritt="youtube_range")
                bindung = [quellpfad, str(spur["format_id"])]
                if a._request_sprung:
                    bindung.append(normalisiere(a._request_uri))
                versionen.append(
                    {
                        "format_id": str(spur["format_id"]),
                        "quellidentitaet": _quellidentitaet(spur["url"], *bindung),
                        **v,
                    }
                )
            alt = self.eintrag(ziel)
            intakt = self.intakt(ziel, alt)

            def gleich(a, b):
                if (
                    a.get("format_id") != b["format_id"]
                    or a.get("groesse") != b["groesse"]
                    or a.get("quellidentitaet") != b["quellidentitaet"]
                ):
                    return False
                if stark(a.get("etag")) and stark(b["etag"]):
                    return a["etag"] == b["etag"]
                return (
                    a.get("last_modified") is not None
                    and a["last_modified"] == b["last_modified"]
                    and a.get("groesse") == b["groesse"]
                )

            if (
                intakt
                and alt.quellpfad == quellpfad
                and len(alt.spuren) == len(versionen)
                and all(gleich(a, b) for a, b in zip(alt.spuren, versionen))
            ):
                return [], versionen, True
            if self.ablage.dry_run:
                self.ablage.geplant.append(("download", ziel))
                return [], versionen, False
            downloads = []
            for nr, (spur, erste, v) in enumerate(zip(spuren, antworten, versionen)):
                schritt = "youtube_teilzustand"
                spurziel = ziel.with_name(ziel.name + f".spur{nr}")
                key = self._teilkey(ziel, v["quellidentitaet"], self.schluessel(spurziel),
                                    zweit=self.schluessel(spurziel, zweit=True))
                teil = self.ablage.wurzel / "state" / "teile" / f"{key}.teil"
                teile = self.ablage._teile(teil, ("state",))
                self.ablage._pruefe_namen(*teile)
                r = Download(
                    teil,
                    key,
                    quellpfad,
                    {k: v[k] for k in ("etag", "groesse", "last_modified")},
                    video=True,
                    integritaet_defekt=bool(alt and not intakt),
                    quellidentitaet=v["quellidentitaet"],
                    ziel=ziel,
                )
                vorher = self.state.teile.get(key, {})
                if (
                    vorher.get("vollstaendig")
                    and vorher.get("quellidentitaet") == v["quellidentitaet"]
                    and teil.exists()
                    and vorher.get("format_id") == v["format_id"]
                    and vorher.get("version") == r.version
                    and (stark(v["etag"]) or v["last_modified"] is not None)
                    and sha256(teil) == vorher.get("sha256")
                ):
                    self._pruefe_cache(teil)
                    downloads.append(r)
                    continue
                self.ablage.loesche_teil(teil)

                def chunks():
                    nonlocal schritt
                    a = erste
                    terminal = normalisiere(erste._request_uri)
                    start = 0
                    try:
                        while True:
                            if normalisiere(a._request_uri) != terminal:
                                self.ablage._log.ereignis(schritt="youtube_redirect_ressource", ids=[kurs])
                                raise MedienFehler(Fehler.YOUTUBE_VERSION, schritt="youtube_redirect_ressource")
                            ende = min(start + 10 * 1024 * 1024, v["groesse"]) - 1
                            if a.status == 206:
                                if a.kopf.get("content-encoding", "identity").lower() != "identity":
                                    raise MedienFehler(Fehler.YOUTUBE_VERSION, schritt="youtube_encoding")
                                schritt = "youtube_rangekopf"
                                k, b = kopf(a)
                                if b[2] != v["groesse"]:
                                    raise MedienFehler(Fehler.YOUTUBE_VERSION, schritt="youtube_gesamtgroesse")
                                if b[:2] != (start, ende):
                                    raise MedienFehler(Fehler.YOUTUBE_VERSION, schritt="youtube_range")
                                if k["etag"] != v["etag"] or not stark(k["etag"]):
                                    raise MedienFehler(Fehler.YOUTUBE_VERSION, schritt="youtube_validator")
                                erwartet = ende - start + 1
                            else:
                                erwartet = v["groesse"]
                            anzahl = 0
                            for chunk in a.strom():
                                anzahl += len(chunk)
                                if anzahl > erwartet:
                                    raise MedienFehler(Fehler.YOUTUBE_VERSION, schritt="youtube_body_zu_lang")
                                yield chunk
                            if anzahl != erwartet:
                                raise MedienFehler(Fehler.YOUTUBE_VERSION, schritt="youtube_body_zu_kurz")
                            if a.status == 200 or ende + 1 == v["groesse"]:
                                break
                            a.close()
                            start = ende + 1
                            a = self._youtube_antwort(
                                spur["url"], kurs,
                                range=(start, min(start + 10 * 1024 * 1024, v["groesse"]) - 1),
                            )
                            if a.status != 206:
                                raise MedienFehler(Fehler.YOUTUBE_VERSION, schritt="youtube_folgestatus")
                    finally:
                        a.close()

                try:
                    self.ablage.schreibe_teil(teil, chunks())
                except BaseException:
                    self.ablage.loesche_teil(teil)
                    raise
                downloads.append(r)
                self.state.teile[key] = {
                    "quellidentitaet": v["quellidentitaet"],
                    "quellpfad": quellpfad,
                    "ziel": str(ziel.relative_to(self.ablage.wurzel)),
                    "format_id": v["format_id"],
                    "vollstaendig": True,
                    "laenge": teil.stat().st_size,
                    "version": r.version,
                    "sha256": sha256(teil),
                }
                self._speichere(teil_key=key)
            return downloads, versionen, False
        except MedienFehler as exc:
            if exc.fehler == Fehler.YOUTUBE_KEIN_FORMAT:
                raise
            schritt = exc.schritt or schritt
        finally:
            schliessfehler = None
            for a in antworten:
                try:
                    a.close()
                except NetzFehler as exc:
                    if schliessfehler is None:
                        schliessfehler = exc.art
            if schliessfehler is not None:
                raise NetzFehler(schliessfehler)
        raise MedienFehler(Fehler.YOUTUBE_VERSION, schritt=schritt)
