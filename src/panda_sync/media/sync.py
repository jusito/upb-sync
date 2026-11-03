"""Medien laden und Videos einreihen; kodiert wird nur im Kodierdienst (Plan Medien-zweistufig §7)."""

from urllib.parse import urlsplit

from panda_sync.storage.storage import SecretInOutput, PathInvalid
from panda_sync.storage.state import load
from panda_sync.output.errors import ErrorCode
from panda_sync.media import encoding as kodierung
from panda_sync.media.job import Kind, MediaResult
from panda_sync.media.download import Download, Loader, MediaError, read
from panda_sync.media.folders import raw_destination, reserve
from panda_sync.media.vimp import prepare
from panda_sync.media.youtube import extract
from panda_sync.net.response import NetError, ResponseTooLarge, ReplyWithheld
from panda_sync.net.client import PolicyRejected
from panda_sync.net.context import YtDlpRejected, video_id
from panda_sync.net.ytdlp import YtdlpLock


class _Run:
    def __init__(self, u):
        self.loader = Loader(u.client, u.storage, load(u.storage))
        # Vollständige lokale Integritätsaufnahme vor dem ersten Netzabruf.
        for entry in self.loader.state.dateien:
            self.loader.intact(u.storage.root / entry.lokaler_pfad, entry)
        self.youtube = {}  # Video-ID → bestätigtes Ziel (Path) oder offener Auftrag (Auftrags-ID)
        self._index(u)

    def _index(self, u):
        self.occupied = {}
        self.destinations = {}
        for entry in self.loader.state.dateien:
            destination = u.storage.root / entry.lokaler_pfad
            u.storage._parts(destination, ("data",))
            self.occupied[destination] = entry.quellpfad
            if entry.quellpfad.startswith("/pluginfile.php/"):
                self.destinations[(destination.parent, entry.quellpfad)] = destination
        for part in self.loader.state.teile.values():
            if part.get("ziel") and part.get("quellpfad"):
                destination = u.storage.root / part["ziel"]
                u.storage._parts(destination, ("data",))
                self.occupied.setdefault(destination, part["quellpfad"])
                if part["quellpfad"].startswith("/pluginfile.php/"):
                    self.destinations[(destination.parent, part["quellpfad"])] = destination
        # Kopienziele offener Aufträge sind nur in der Warteschlange bekannt.
        for job in self.loader.state.kodierung.values():
            for copy_item in job["kopien"]:
                destination = u.storage.root / copy_item["ziel"]
                u.storage._parts(destination, ("data",))
                self.occupied.setdefault(destination, job["quellpfad"])


def _run(u):
    if not hasattr(u, "_media_run"):
        u._media_run = _Run(u)
    elif not u.dry_run:
        # B kann zwischen zwei Batches Kurse verschoben und deren Statepfade aktualisiert haben.
        u._media_run.loader.state = load(u.storage)
        u._media_run._index(u)
    return u._media_run


def _error(exc):
    if hasattr(exc, "error"):
        return exc.error
    if isinstance(exc, SecretInOutput):
        return ErrorCode.SECRET_IN_OUTPUT
    if isinstance(exc, NetError):
        return ErrorCode.NET_TIMEOUT if exc.kind == "timeout" else ErrorCode.NET_ERROR
    if isinstance(exc, ResponseTooLarge):
        return ErrorCode.RESPONSE_TOO_LARGE
    if isinstance(exc, PathInvalid):
        return ErrorCode.PATH_INVALID
    if isinstance(exc, YtDlpRejected):
        return ErrorCode.YTDLP_CALL_MISSING
    return ErrorCode.DOWNLOAD_REPLY


_EXPECTED = (
    MediaError,
    PolicyRejected,
    NetError,
    ResponseTooLarge,
    ReplyWithheld,
    SecretInOutput,
    PathInvalid,
    YtDlpRejected,
    YtdlpLock,
    OSError,
)


def _ids(kurs, cmid):
    return [i for i in (kurs, cmid) if type(i) is int and i >= 0]


def _log_error(u, exc, step, kurs, cmid):
    u.log.event(stufe="fehler", fehler=_error(exc),
                   schritt=getattr(exc, "step", None) or step, ids=_ids(kurs, cmid),
                   vergleich=exc.comparison if isinstance(exc, SecretInOutput) else None)


def _copy(run, u, quelle, destination):
    if u.dry_run:
        u.storage.planned.append(("kopiere", destination))
        return
    entry = run.loader.entry(quelle)
    r = Download(
        None,
        "",
        entry.quellpfad,
        {k: getattr(entry, k) for k in ("etag", "groesse", "last_modified")},
        quellidentitaet=entry.quellidentitaet,
    )
    u.storage.write_stream(
        destination,
        read(quelle),
        before_replace=lambda temp: run.loader.check_entry(r, destination, temp, kodiert=True, spuren=entry.spuren),
    )
    run.loader.enter(r, destination, kodiert=True, spuren=entry.spuren)


def process(links, environment) -> MediaResult:
    u = environment
    run = _run(u)
    loader = run.loader
    dateien = set()
    pending = set()
    error = []
    seen = set()
    for link in links:
        if link in seen:
            continue
        seen.add(link)
        step = "medien_vorbereitung"
        u.log.event(schritt="medien_start", vergleich=link.kind.value, ids=_ids(link.kurs, link.cmid))
        try:
            if link.kind == Kind.YOUTUBE:
                vid = video_id(link.url)
                destination = reserve(link.dir / f"youtube__{vid}.mp4", f"youtube/{vid}", run.occupied)
                u.storage._parts(destination, ("data",))
                # Auch lokale Duplikate brauchen Rolle und PANDA-Herkunft im aktuellen Kurs.
                call = u.context.start_ytdlp(link.url, link.kurs)
                try:
                    if vid in run.youtube:
                        before = run.youtube[vid]
                        if isinstance(before, str):
                            # Offene Quelle: weiteres Ziel ohne Doppel in `kopien` (Plan §7.1).
                            if kodierung.add_copy(loader, before, destination, link.kurs, link.cmid):
                                pending.add(destination)
                            else:
                                dateien.add(destination)
                        else:
                            _copy(run, u, before, destination)
                            dateien.add(destination)
                        continue
                    info, spuren = extract(link, u, call)
                    step = "medien_download"
                    downloads, versions, unchanged = loader.load_youtube(spuren, link.kurs, destination, f"youtube/{vid}")
                finally:
                    u.context.stop_ytdlp(call)
                if unchanged:
                    dateien.add(destination)
                    run.youtube[vid] = destination
                elif u.dry_run:
                    u.storage.planned.append(("kodiere", destination))
                elif kodierung.confirm_byte_identical(loader, downloads, destination, versions):
                    dateien.add(destination)
                    run.youtube[vid] = destination
                else:
                    audio = next((s.get("acodec", "") for s in reversed(spuren) if s.get("acodec") != "none"), "")
                    run.youtube[vid] = kodierung.enqueue(
                        loader, downloads, destination, kurs=link.kurs, cmid=link.cmid,
                        audio="copy" if audio.startswith("mp4a") else "aac", duration=info.get("duration"),
                        spuren=versions)
                    pending.add(destination)
                continue
            duration = None
            choose_destination = None
            if link.kind == Kind.VIMP:
                url, duration = prepare(link, u)
                quellpfad = f"vimp/m{link.cmid}"
                destination = reserve(link.dir / "video.mp4", quellpfad, run.occupied)
            else:
                url = link.url
                original = raw_destination(url, link.dir)
                quellpfad = urlsplit(url).path
                known = run.destinations.get((original.parent, quellpfad))

                def choose_destination(is_video):
                    candidate = original.with_suffix(".mp4") if is_video or link.kind == Kind.VIDEO else original
                    if known is not None and known.suffix == candidate.suffix:
                        candidate = known
                    final_destination = reserve(candidate, quellpfad, run.occupied)
                    run.destinations[(original.parent, quellpfad)] = final_destination
                    return final_destination

                destination = choose_destination(True) if link.kind == Kind.VIDEO else known or original
            u.storage._parts(destination, ("data",))
            step = "medien_download"
            r = loader.load(
                url, link.kurs, destination, quellpfad=quellpfad, resumption=link.kind != Kind.VIMP, destination_choose=choose_destination
            )
            destination = r.destination
            video = r.video or link.kind in (Kind.VIDEO, Kind.VIMP)
            if r.job is not None:
                # Offener Auftrag mit passender Rohdatei: er bleibt; erneute Secretprüfung nur lesend.
                kodierung.check_job(loader, r.job)
                pending.add(destination)
                continue
            if r.unchanged and video and not loader.entry(destination).kodiert:
                # Bestätigter, noch roher Bestand (Klassifikationswechsel): er bleibt bis zur Übernahme.
                match = None if u.dry_run else loader.job_match(destination, r.quellpfad, (r.quellidentitaet,),
                                                                       r.version)
                if match is not None:
                    kodierung.check_job(loader, match[0])
                    pending.add(destination)
                    continue
                loader._prepare_reencoding(r, destination)
            if r.unchanged:
                dateien.add(destination)
            elif video:
                if u.dry_run:
                    u.storage.planned.append(("kodiere", destination))
                else:
                    kodierung.enqueue(loader, [r], destination, kurs=link.kurs, cmid=link.cmid, duration=duration)
                    pending.add(destination)
            else:
                step = "medien_bestaetigung"
                loader.confirm(r, destination)
                dateien.add(destination)
        except _EXPECTED as exc:
            code = _error(exc)
            error.append(code)
            _log_error(u, exc, step, link.kurs, link.cmid)
    return MediaResult(not error, frozenset(dateien), tuple(error), frozenset(pending))
