"""Alle Netzabrufe zuerst; rechenintensive Kodierung einmal nach dem letzten Kurs."""

from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from panda_sync.ablage.ablage import SecretInAusgabe, PfadUngueltig
from panda_sync.ablage.state import lade
from panda_sync.ausgabe.fehler import Fehler
from panda_sync.medien.auftrag import Art, MedienErgebnis
from panda_sync.medien.download import Download, Lader, MedienFehler, lies
from panda_sync.medien.ordner import rohziel, reserviere
from panda_sync.medien.video import kodiere
from panda_sync.medien.vimp import bereite_vor
from panda_sync.medien.youtube import extrahiere
from panda_sync.netz.antwort import NetzFehler, AntwortZuGross, AntwortZurueckgehalten
from panda_sync.netz.client import PolicyAbgelehnt
from panda_sync.netz.kontext import YtDlpAbgelehnt, video_id
from panda_sync.netz.unterprozess import FfmpegFehler, UnterprozessAbgelehnt
from panda_sync.netz.ytdlp import YtdlpSperre


@dataclass
class _Video:
    kurs: int
    ziel: Path
    downloads: list[Download]
    dauer: float | None = None
    audio: str | None = None
    spuren: list[dict] = field(default_factory=list)
    cmid: int | None = None
    kopien: list[tuple[int, Path, int | None]] = field(default_factory=list)


class _Lauf:
    def __init__(self, u):
        self.lader = Lader(u.client, u.ablage, lade(u.ablage))
        # Vollständige lokale Integritätsaufnahme vor dem ersten Netzabruf.
        for eintrag in self.lader.state.dateien:
            self.lader.intakt(u.ablage.wurzel / eintrag.lokaler_pfad, eintrag)
        self.videos = []
        self.youtube = {}
        self._indexiere(u)

    def _indexiere(self, u):
        self.belegt = {}
        self.ziele = {}
        for eintrag in self.lader.state.dateien:
            ziel = u.ablage.wurzel / eintrag.lokaler_pfad
            u.ablage._teile(ziel, ("data",))
            self.belegt[ziel] = eintrag.quellpfad
            if eintrag.quellpfad.startswith("/pluginfile.php/"):
                self.ziele[(ziel.parent, eintrag.quellpfad)] = ziel
        for teil in self.lader.state.teile.values():
            if teil.get("ziel") and teil.get("quellpfad"):
                ziel = u.ablage.wurzel / teil["ziel"]
                u.ablage._teile(ziel, ("data",))
                self.belegt.setdefault(ziel, teil["quellpfad"])
                if teil["quellpfad"].startswith("/pluginfile.php/"):
                    self.ziele[(ziel.parent, teil["quellpfad"])] = ziel
        # Noch nicht geschriebene Kopierziele sind ausschließlich in der Queue bekannt.
        for video in self.videos:
            for ziel in (video.ziel, *(p for _, p, _ in video.kopien)):
                self.belegt[ziel] = video.downloads[0].quellpfad


def _lauf(u):
    if not hasattr(u, "_medien_lauf"):
        u._medien_lauf = _Lauf(u)
    elif not u.dry_run:
        # B kann zwischen zwei Batches Kurse verschoben und deren Statepfade aktualisiert haben.
        u._medien_lauf.lader.state = lade(u.ablage)
        u._medien_lauf._indexiere(u)
    return u._medien_lauf


def _fehler(exc):
    if hasattr(exc, "fehler"):
        return exc.fehler
    if isinstance(exc, SecretInAusgabe):
        return Fehler.SECRET_IN_AUSGABE
    if isinstance(exc, NetzFehler):
        return Fehler.NETZ_TIMEOUT if exc.art == "timeout" else Fehler.NETZ_FEHLER
    if isinstance(exc, AntwortZuGross):
        return Fehler.ANTWORT_ZU_GROSS
    if isinstance(exc, PfadUngueltig):
        return Fehler.PFAD_UNGUELTIG
    if isinstance(exc, UnterprozessAbgelehnt):
        return Fehler.UNTERPROZESS_ABGELEHNT
    if isinstance(exc, YtDlpAbgelehnt):
        return Fehler.YTDLP_AUFRUF_FEHLT
    return Fehler.DOWNLOAD_ANTWORT


_ERWARTET = (
    MedienFehler,
    PolicyAbgelehnt,
    NetzFehler,
    AntwortZuGross,
    AntwortZurueckgehalten,
    SecretInAusgabe,
    PfadUngueltig,
    FfmpegFehler,
    UnterprozessAbgelehnt,
    YtDlpAbgelehnt,
    YtdlpSperre,
    OSError,
)


def _ids(kurs, cmid):
    return [i for i in (kurs, cmid) if type(i) is int and i >= 0]


def _protokolliere_fehler(u, exc, schritt, kurs, cmid):
    u.log.ereignis(stufe="fehler", fehler=_fehler(exc),
                   schritt=getattr(exc, "schritt", None) or schritt, ids=_ids(kurs, cmid),
                   vergleich=exc.vergleich if isinstance(exc, SecretInAusgabe) else None)


def _kopiere(lauf, u, quelle, ziel):
    if u.dry_run:
        u.ablage.geplant.append(("kopiere", ziel))
        return
    eintrag = lauf.lader.eintrag(quelle)
    r = Download(
        None,
        "",
        eintrag.quellpfad,
        {k: getattr(eintrag, k) for k in ("etag", "groesse", "last_modified")},
        quellidentitaet=eintrag.quellidentitaet,
    )
    u.ablage.schreibe_strom(
        ziel,
        lies(quelle),
        vor_ersetzen=lambda temp: lauf.lader.pruefe_eintrag(r, ziel, temp, kodiert=True, spuren=eintrag.spuren),
    )
    lauf.lader.trage_ein(r, ziel, kodiert=True, spuren=eintrag.spuren)


def verarbeite(links, umgebung) -> MedienErgebnis:
    u = umgebung
    lauf = _lauf(u)
    lader = lauf.lader
    dateien = set()
    fehler = []
    gesehen = set()
    for link in links:
        if link in gesehen:
            continue
        gesehen.add(link)
        schritt = "medien_vorbereitung"
        u.log.ereignis(schritt="medien_start", vergleich=link.art.value, ids=_ids(link.kurs, link.cmid))
        try:
            if link.art == Art.YOUTUBE:
                vid = video_id(link.url)
                ziel = reserviere(link.ordner / f"youtube__{vid}.mp4", f"youtube/{vid}", lauf.belegt)
                u.ablage._teile(ziel, ("data",))
                # Auch lokale Duplikate brauchen Rolle und PANDA-Herkunft im aktuellen Kurs.
                aufruf = u.kontext.starte_ytdlp(link.url, link.kurs)
                try:
                    if vid in lauf.youtube:
                        vorher = lauf.youtube[vid]
                        if isinstance(vorher, _Video):
                            vorher.kopien.append((link.kurs, ziel, link.cmid))
                        else:
                            _kopiere(lauf, u, vorher, ziel)
                            dateien.add(ziel)
                        continue
                    info, spuren = extrahiere(link, u, aufruf)
                    schritt = "medien_download"
                    downloads, versionen, unveraendert = lader.lade_youtube(spuren, link.kurs, ziel, f"youtube/{vid}")
                finally:
                    u.kontext.beende_ytdlp(aufruf)
                if unveraendert:
                    dateien.add(ziel)
                    lauf.youtube[vid] = ziel
                elif u.dry_run:
                    u.ablage.geplant.append(("kodiere", ziel))
                else:
                    audio = next((s.get("acodec", "") for s in reversed(spuren) if s.get("acodec") != "none"), "")
                    video = _Video(
                        link.kurs,
                        ziel,
                        downloads,
                        info.get("duration"),
                        "copy" if audio.startswith("mp4a") else "aac",
                        versionen,
                        cmid=link.cmid,
                    )
                    lauf.videos.append(video)
                    lauf.youtube[vid] = video
                continue
            dauer = None
            waehle_ziel = None
            if link.art == Art.VIMP:
                url, dauer = bereite_vor(link, u)
                quellpfad = f"vimp/m{link.cmid}"
                ziel = reserviere(link.ordner / "video.mp4", quellpfad, lauf.belegt)
            else:
                url = link.url
                original = rohziel(url, link.ordner)
                quellpfad = urlsplit(url).path
                bekannt = lauf.ziele.get((original.parent, quellpfad))

                def waehle_ziel(ist_video):
                    kandidat = original.with_suffix(".mp4") if ist_video or link.art == Art.VIDEO else original
                    if bekannt is not None and bekannt.suffix == kandidat.suffix:
                        kandidat = bekannt
                    endziel = reserviere(kandidat, quellpfad, lauf.belegt)
                    lauf.ziele[(original.parent, quellpfad)] = endziel
                    return endziel

                ziel = waehle_ziel(True) if link.art == Art.VIDEO else bekannt or original
            u.ablage._teile(ziel, ("data",))
            schritt = "medien_download"
            r = lader.lade(
                url, link.kurs, ziel, quellpfad=quellpfad, wiederaufnahme=link.art != Art.VIMP, ziel_waehlen=waehle_ziel
            )
            ziel = r.ziel
            video = r.video or link.art in (Art.VIDEO, Art.VIMP)
            if r.unveraendert and video and not lader.eintrag(ziel).kodiert:
                lader._bereite_neukodierung_vor(r, ziel)
            if r.unveraendert:
                dateien.add(ziel)
            elif video:
                if u.dry_run:
                    u.ablage.geplant.append(("kodiere", ziel))
                else:
                    lauf.videos.append(_Video(link.kurs, ziel, [r], dauer, cmid=link.cmid))
            else:
                schritt = "medien_bestaetigung"
                lader.bestaetige(r, ziel)
                dateien.add(ziel)
        except _ERWARTET as exc:
            code = _fehler(exc)
            fehler.append(code)
            _protokolliere_fehler(u, exc, schritt, link.kurs, link.cmid)
    return MedienErgebnis(not fehler, frozenset(dateien), tuple(fehler))


def kodiere_ausstehende(umgebung) -> dict[int, MedienErgebnis]:
    u = umgebung
    lauf = _lauf(u)
    ergebnisse = {}

    def merke(kurs, ziel=None, fehler=None):
        dateien, codes = ergebnisse.setdefault(kurs, (set(), []))
        if ziel is not None:
            dateien.add(ziel)
        if fehler is not None:
            codes.append(fehler)

    videos, lauf.videos = lauf.videos, []
    for v in videos:
        schritt = "medien_kodierung"
        try:
            lauf.lader.pruefe_quellinhalt(v.downloads[0])
            u.log.ereignis(schritt=schritt, ids=_ids(v.kurs, v.cmid))
            kodiere(
                v.downloads[0].teil,
                v.ziel,
                u.ablage,
                u.register,
                u.log,
                audio_eingabe=v.downloads[1].teil if len(v.downloads) == 2 else None,
                audio=v.audio,
                dauer=v.dauer,
                vor_ersetzen=lambda temp: lauf.lader.pruefe_eintrag(
                    v.downloads[0], v.ziel, temp, kodiert=True, spuren=v.spuren
                ),
            )
            schritt = "medien_bestaetigung"
            lauf.lader.trage_ein(v.downloads[0], v.ziel, kodiert=True, spuren=v.spuren)
            for r in v.downloads:
                lauf.lader.entferne(r)
            merke(v.kurs, v.ziel)
            for kurs, ziel, cmid in v.kopien:
                try:
                    _kopiere(lauf, u, v.ziel, ziel)
                    merke(kurs, ziel)
                except _ERWARTET as exc:
                    code = _fehler(exc)
                    merke(kurs, fehler=code)
                    _protokolliere_fehler(u, exc, "medien_kopie", kurs, cmid)
            if v.spuren:
                lauf.youtube[v.downloads[0].quellpfad.removeprefix("youtube/")] = v.ziel
        except _ERWARTET as exc:
            code = _fehler(exc)
            _protokolliere_fehler(u, exc, schritt, v.kurs, v.cmid)
            merke(v.kurs, fehler=code)
            for kurs, _, _ in v.kopien:
                merke(kurs, fehler=code)
    return {k: MedienErgebnis(not f, frozenset(d), tuple(f)) for k, (d, f) in ergebnisse.items()}
