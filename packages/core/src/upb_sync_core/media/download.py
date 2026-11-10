"""Head check, version comparison and checked part files for P7/V3/Y3."""

import hashlib
import json
import os
import re
import time
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from urllib.parse import parse_qs, unquote_to_bytes, urljoin, urlsplit

from upb_sync_core.storage.storage import PartProof, Storage, PathInvalid, SecretInOutput
from upb_sync_core.media.file_class import extension
from upb_sync_core.storage.state import FileEntry, State, load, save
from upb_sync_core.output.errors import ErrorCode
from upb_sync_core.net.context import normalize
from upb_sync_core.net.response import Reply, NetError
from upb_sync_core.net.rules import HOST_PANDA, HOST_VIMP

_RANGE = re.compile(r"bytes ([0-9]+)-([0-9]+)/([0-9]+)")
PIECE = 10 * 1024 * 1024  # YouTube range piece (plan Medien-zweistufig §10)
_ETAG = re.compile(r'"[\x21\x23-\x7e\x80-\xff]*"')
HTML_EXTENSIONS = ("html", "htm", "xhtml")
# Features of a Moodle page in an HTML file (plan ops-diagnostics §4.4, D73); ASCII, without case. `M.cfg =` only
# as an assignment, at most 64 whitespace characters before `=`.
_MOODLE_PAGE = re.compile(rb'(?<![a-z0-9_$.])m\.cfg\s{0,64}=|sesskey|logintoken|page-login-index|data-rel="fatalerror"')
_OVERLAP = 128  # longer than the longest possible finding plus the lookbehind character
_RACY_NS = 2_000_000_000  # a digest is remembered only for a file changed at least 2 s before the read (D181)


def _close(reply, *, report: bool = False) -> None:
    """Always closes; a close error is reported only without a previous error and without an exception chain."""
    try:
        reply.close()
        return
    except NetError as exc:
        kind = exc.kind
    if report:
        raise NetError(kind)


class MediaError(Exception):
    """`comparison` is a fixed cause class (plan ops-diagnostics §4.3), never a source value."""

    def __init__(self, error: ErrorCode, *, step: str | None = None, comparison: str | None = None):
        self.error = error
        self.step = step
        self.comparison = comparison
        super().__init__(error.value)


def read(path: Path):
    with open(path, "rb") as file:
        while part := file.read(65536):
            yield part


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    for chunk in read(path):
        h.update(chunk)
    return h.hexdigest()


def _stat_key(status: os.stat_result) -> tuple:
    return status.st_dev, status.st_ino, status.st_size, status.st_mtime_ns, status.st_ctime_ns


def strong(etag: str | None) -> bool:
    return isinstance(etag, str) and _ETAG.fullmatch(etag) is not None


def _login_redirect(reply) -> bool:
    """`Location` resolved against the request URL points to PANDA below `/login/`; only compared, never logged."""
    try:
        u = urlsplit(urljoin(reply.url, reply.head.get("location", "")))
        return u.hostname == HOST_PANDA and u.path.startswith("/login/")
    except ValueError:
        return False


def moodle_page(path: Path) -> bool:
    """Whole file in chunks with an overlap, so a feature across a chunk boundary is found as well."""
    rest = b""
    for chunk in read(path):
        window = rest + chunk.lower()
        # From the second window on, its first byte is only lookbehind context for the `M.cfg` assignment.
        if _MOODLE_PAGE.search(window, 1 if rest else 0):
            return True
        rest = window[-(_OVERLAP + 1):]
    return False


def head(reply, *, allow_html: bool = False):
    k = reply.head
    if 300 <= reply.status < 400:  # never followed (P7)
        if "location" in k and _login_redirect(reply):
            raise MediaError(ErrorCode.DOWNLOAD_REPLY, comparison="login_redirect")
        raise MediaError(ErrorCode.DOWNLOAD_REPLY, comparison="redirect")
    if reply.status not in (200, 206):
        raise MediaError(ErrorCode.DOWNLOAD_REPLY, comparison="status")
    if k.get("content-encoding", "identity").lower() != "identity":
        raise MediaError(ErrorCode.DOWNLOAD_REPLY, comparison="encoding")
    if (k.get("content-type", "").split(";", 1)[0].strip().lower() in ("text/html", "application/xhtml+xml")
            and not allow_html):
        raise MediaError(ErrorCode.DOWNLOAD_REPLY, comparison="html_type")
    area = None
    if reply.status == 206:
        m = _RANGE.fullmatch(k.get("content-range", ""))
        if not m:
            raise MediaError(ErrorCode.DOWNLOAD_INCOMPLETE)
        area = tuple(map(int, m.groups()))
        if not 0 <= area[0] <= area[1] < area[2]:
            raise MediaError(ErrorCode.DOWNLOAD_INCOMPLETE)
    try:
        length = int(k["content-length"]) if "content-length" in k else None
        if length is not None and length < 0:
            raise ValueError
    except ValueError:
        raise MediaError(ErrorCode.DOWNLOAD_INCOMPLETE) from None
    if area and length is not None and length != area[1] - area[0] + 1:
        raise MediaError(ErrorCode.DOWNLOAD_INCOMPLETE)
    size = area[2] if area else length
    return {"etag": k.get("etag"), "size": size, "last_modified": k.get("last-modified")}, area


def _source_identity(url: str, *binding: str) -> str:
    """Only a digest leaves memory; different request URIs are different resources."""
    canonical = json.dumps([normalize(url), *binding], ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def _content_key(url: str, source_path: str) -> str | None:
    """F10 (D152): digest over format number, length and change time of the signed track URL; None unless
    `itag`, `clen` and `lmt` occur exactly once and only with digits."""
    query = parse_qs(urlsplit(url).query, keep_blank_values=True)
    values = [query.get(name, []) for name in ("itag", "clen", "lmt")]
    if any(len(v) != 1 or re.fullmatch(r"[0-9]{1,32}", v[0]) is None for v in values):
        return None
    canonical = json.dumps(["youtube-url-v1", source_path, *(v[0] for v in values)], ensure_ascii=True,
                           separators=(",", ":"))
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def _vimp_resource(url: str, course: int, source_path: str | None):
    u = urlsplit(normalize(url))
    if (type(course) is not int or course <= 0 or source_path is None
            or re.fullmatch(r"vimp/(?:m[1-9][0-9]*|k[0-9a-f]{16})", source_path) is None
            or u.scheme != "https" or u.netloc != HOST_VIMP
            or re.fullmatch(r"/getMedium/[A-Za-z0-9._~%-]{1,200}\.mp4", u.path) is None):
        return None
    return u


def _vimp_identity(url: str, course: int, source_path: str | None) -> str | None:
    """Narrow content assumption: only the unique auth token value does not determine content."""
    u = _vimp_resource(url, course, source_path)
    if u is None:
        return None
    fields = u.query.split("&")
    names = set()
    token = None
    for i, field in enumerate(fields):
        name, equal, val = field.partition("=")
        decoded = unquote_to_bytes(name).lower()
        if decoded in names or (decoded == b"token" and name != "token"):
            return None
        names.add(decoded)
        if name == "token":
            if not equal or not val:
                return None
            token = i
    if token is None:
        return None
    fields[token] = "token="
    cleaned = u._replace(query="&".join(fields)).geturl()
    canonical = json.dumps(["vimp-inhalt-v1", course, source_path, cleaned],
                          ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def validated(version: dict) -> bool:
    """A version that names the source (spec §5.2): a strong `ETag`, or size and `Last-Modified`."""
    return strong(version.get("etag")) or (version.get("size") is not None and version.get("last_modified") is not None)


def same_version(a, b) -> bool:
    if strong(a.etag) and strong(b["etag"]):
        return a.etag == b["etag"]
    return (
        a.size is not None
        and a.last_modified is not None
        and a.size == b["size"]
        and a.last_modified == b["last_modified"]
    )


@dataclass
class Download:
    part: Path | None
    entry_key: str
    source_path: str
    version: dict
    unchanged: bool = False
    video: bool = False
    integrity_defective: bool = False
    source_identity: str | None = None
    destination: Path | None = None
    vimp: bool = False
    source_content_sha256: str | None = None
    job: str | None = None  # Cache hit: open encoding job for this target (plan Medien-zweistufig §4.4)
    _encoding_proof: FileEntry | None = field(default=None, init=False, repr=False)
    # what the checker released into the part, only in memory: never in state, log or an exception (D180)
    checked: PartProof | None = field(default=None, repr=False)


class Loader:
    def __init__(self, client, storage: Storage, state: State):
        self.client, self.storage, self.state = client, storage, state
        # cmid → final path of a single-file activity, written with the next save (plan operator-config §5a.3)
        self.bindings: dict[str, str] = {}
        # path → (lstat key, SHA-256): one integrity hash per file and run (plan download-passes §5, D181)
        self._digests: dict[Path, tuple[tuple, str]] = {}

    def apply_bindings(self, state: State) -> None:
        """OCAS-R2: the activity entry holds the final path in the same save that first uses it."""
        for cmid, rel in self.bindings.items():
            entry = state.manifest["activities"].get(cmid)
            if entry is not None:
                entry["path"] = rel

    def saved(self, state: State) -> None:
        """After a save of `state` that applied the bindings."""
        self.state = state
        self.bindings.clear()

    def _save(self, *, part_key=None, file=None):
        # B/C may have written further to the same state between download and encoding.
        current = load(self.storage) if (self.storage.root / "state/state.json").exists() else self.state
        self.apply_bindings(current)
        if part_key is not None:
            if part_key in self.state.parts:
                current.parts[part_key] = self.state.parts[part_key]
            else:
                current.parts.pop(part_key, None)
        if file is not None:
            current.files = [e for e in current.files if e.local_path != file.local_path] + [file]
        save(self.storage, current)
        self.saved(current)

    def entry_key(self, destination: Path, *, second: bool = False) -> str:
        """K0 = sha256(rel. target)[:16]; K1 with suffix `#2` for the refetch next to an open job."""
        rel = str(destination.relative_to(self.storage.root)) + ("#2" if second else "")
        return hashlib.sha256(rel.encode()).hexdigest()[:16]

    def referenced(self) -> set[str]:
        """Part keys referenced by a stored encoding job; they stay untouched (§4.4)."""
        return {e for a in self.state.encoding_jobs.values() for e in a["inputs"]}

    def open_job(self, destination: Path, *, copies: bool = False):
        """Open job with this main target; with `kopien` also one that holds the target as a copy."""
        rel = str(destination.relative_to(self.storage.root))
        for k, a in self.state.encoding_jobs.items():
            if (self.state.parts.get(a["inputs"][0]) or {}).get("target") == rel:
                return k, a
        if copies:
            for k, a in self.state.encoding_jobs.items():
                if any(copy_item["target"] == rel for copy_item in a["copies"]):
                    return k, a
        return None

    def job_match(self, destination: Path, source_path: str, identities, version, *,
                  any_identity: bool = False) -> tuple[str, str] | None:
        """Open job whose complete input matches identity, version and SHA-256: no fetch. With `any_identity` (ViMP,
        D530) a validated, equal version stands in for the identity, whose V3 query rotates."""
        open = self.open_job(destination)
        if open is None or len(open[1]["inputs"]) != 1 or open[1]["source_path"] != source_path:
            return None
        k, a = open
        e = a["inputs"][0]
        t = self.state.parts.get(e) or {}
        part = self.storage.root / "state" / "parts" / f"{e}.part"
        try:
            valid = (t.get("complete") is True and t.get("source_path") == source_path
                       and (t.get("source_identity") in identities or (any_identity and validated(version)))
                       and t.get("version") == version
                       and not part.is_symlink() and part.is_file() and part.stat().st_size == t.get("length")
                       and sha256(part) == t.get("sha256"))
        except OSError:
            valid = False
        return (k, e) if valid else None

    def _check_cache(self, part: Path) -> PartProof:
        """Repeated secret check of an unreferenced source cache, read-only; a hit deletes it (as before)."""
        try:
            return self.storage.check_part(part)
        except SecretInOutput:
            self.storage.delete_part(part)
            raise

    def _reject_moodle_page(self, part: Path, key: str) -> None:
        """Before `confirm` makes it visible: a hit deletes the part and its state entry (D73)."""
        if moodle_page(part):
            self.storage.delete_part(part)
            self.state.parts.pop(key, None)
            self._save(part_key=key)
            raise MediaError(ErrorCode.DOWNLOAD_REPLY, comparison="moodle_page")

    def entry(self, destination: Path):
        rel = str(destination.relative_to(self.storage.root))
        return next((e for e in self.state.files if e.local_path == rel), None)

    def intact(self, destination: Path, entry) -> bool:
        self.storage._parts(destination, ("data",))
        return bool(entry and destination.is_file() and self.file_sha256(destination) == entry.sha256)

    def file_sha256(self, path: Path) -> str:
        """SHA-256 of a stored file, read once per run while `lstat` stays the same (D181). Remembered only when
        `lstat` before and after the read agree and the change time lies at least 2 s before the read began, so a
        change in the same clock tick is never hidden (the "racy" rule of git)."""
        key = _stat_key(os.lstat(path))
        known = self._digests.get(path)
        if known is not None and known[0] == key:
            return known[1]
        start = time.time_ns()
        digest = sha256(path)
        if _stat_key(os.lstat(path)) == key and key[4] <= start - _RACY_NS:
            self._digests[path] = (key, digest)
        else:
            self._digests.pop(path, None)
        return digest

    def _part_key(self, destination: Path, identity: str, key: str, *, legacy=None, source_path=None, second=None,
                  any_identity=False):
        # After a folder change by B, the old resource-bound part may live on.
        rel = str(destination.relative_to(self.storage.root))
        identities = (identity,) if legacy is None else (identity, legacy)
        occupied = self.referenced()  # Raw files of open jobs are neither a cache nor a write target
        matching = [k for k,v in self.state.parts.items()
                   if k not in occupied and v.get("target") == rel and v.get("source_identity") in identities
                   and (source_path is None or v.get("source_path") == source_path)]
        if len(matching) > 1:
            raise MediaError(ErrorCode.DOWNLOAD_INCOMPLETE)
        if not matching and any_identity:
            # D530: a single complete, unreferenced raw file of this source and target waits as source cache; the
            # caller uses it only with an equal, validated version.
            waiting = self._waiting(rel, source_path)
            matching = waiting if len(waiting) == 1 else []
        if matching:
            key = matching[0]
            if not isinstance(key,str) or not re.fullmatch(r"[0-9a-f]{16}",key):
                raise PathInvalid
            return key
        free = [k for k in (key, second) if k is not None and k not in occupied]
        if not free:
            raise MediaError(ErrorCode.DOWNLOAD_INCOMPLETE)
        key = free[0]
        if key in self.state.parts and (
            self.state.parts[key].get("target") != rel
            or (source_path is not None and self.state.parts[key].get("source_path") != source_path)
        ):
            # After a move, the old default key may belong to another target.
            raise MediaError(ErrorCode.DOWNLOAD_INCOMPLETE)
        return key

    def _waiting(self, rel: str, source_path: str | None) -> list[str]:
        """Complete, unreferenced raw files of this target and source path, whatever their identity (D530)."""
        occupied = self.referenced()
        return [k for k, v in self.state.parts.items()
                if k not in occupied and v.get("target") == rel and v.get("source_path") == source_path
                and v.get("complete") is True]

    def _part_state(self, destination: Path, identity: str, *, legacy=None, source_path=None, any_identity=False):
        key = self._part_key(destination, identity, self.entry_key(destination), legacy=legacy, source_path=source_path,
                            second=self.entry_key(destination, second=True), any_identity=any_identity)
        part = self.storage.root / "state" / "parts" / f"{key}.part"
        parts = self.storage._parts(part, ("state",))
        self.storage._check_names(*parts)
        before = self.state.parts.get(key, {})
        identities = (identity,) if legacy is None else (identity, legacy)
        # A foreign identity only for the single waiting raw file; with two or more none is a cache (PVR-R2).
        foreign = any_identity and self._waiting(str(destination.relative_to(self.storage.root)), source_path) == [key]
        if ((before.get("source_identity") not in identities and not foreign)
                or (source_path is not None and before.get("source_path") != source_path)):
            before = {}
        start = (
            part.stat().st_size if part.exists() and not before.get("complete") and strong(before.get("etag")) else 0
        )
        return key, part, before, start

    def load(
        self,
        url: str,
        course: int,
        destination: Path,
        *,
        source_path: str | None = None,
        resumption: bool = True,
        destination_choose=None,
        review: tuple[int, int] | None = None,
    ) -> Download:
        uri_identity = _source_identity(url)
        is_vimp = _vimp_resource(url, course, source_path) is not None
        vimp = _vimp_identity(url, course, source_path)
        identity = vimp or uri_identity
        legacy = uri_identity if vimp is not None else None
        # D530: only a well-formed V3 address with a unique token loosens the identity of waiting raw files.
        binding = {"legacy": legacy, "source_path": source_path, "any_identity": vimp is not None} if is_vimp else {}
        key, part, before, start = self._part_state(destination, identity, **binding)
        if not resumption or is_vimp:
            start = 0
        old = self.entry(destination)
        intact = self.intact(destination, old)
        if old and not intact:
            self.storage._log.event(step="integrity_deviation")
        html_source = extension(source_path or urlsplit(url).path) in HTML_EXTENSIONS
        for attempt in range(2):
            with self.client.send(
                "GET", url, course=course, headers={"Accept-Encoding": "identity"}, range=(start, None), review=review
            ) as reply:
                if is_vimp and reply.rule != "V3":
                    raise MediaError(ErrorCode.DOWNLOAD_REPLY, comparison="rule")
                # HTML only directly from P7 for an HTML file, always checked for Moodle pages (§4.4, D73).
                html_p7 = html_source and reply.rule == "P7"
                try:
                    version, area = head(reply, allow_html=html_p7) if reply.status != 416 else ({}, None)
                except MediaError as exc:
                    if start and attempt == 0 and exc.error == ErrorCode.DOWNLOAD_INCOMPLETE:
                        start = 0
                        self.storage.delete_part(part)
                        self.state.parts.pop(key, None)
                        continue
                    raise
                if start and reply.status == 200:
                    start = 0
                elif start and (
                    reply.status != 206
                    or version["etag"] != before.get("etag")
                    or not strong(version["etag"])
                    or area[0] != start
                    or area[2] != before.get("total")
                ):
                    start = 0
                    self.storage.delete_part(part)
                    self.state.parts.pop(key, None)
                    if attempt == 0:
                        continue
                    raise MediaError(ErrorCode.DOWNLOAD_INCOMPLETE)
                if reply.status == 416 or (area and area[0] != start):
                    raise MediaError(ErrorCode.DOWNLOAD_INCOMPLETE)
                is_video = reply.head.get("content-type", "").lower().startswith("video/")
                if destination_choose is not None:
                    final_destination = destination_choose(is_video)
                    self.storage._parts(final_destination, ("data",))
                    if final_destination != destination:
                        if start:
                            # The type change has also changed the local part key.
                            reply.close()
                            return self.load(url, course, final_destination, source_path=source_path,
                                             resumption=resumption, review=review)
                        destination = final_destination
                        key, part, before, _ = self._part_state(destination, identity, **binding)
                        old = self.entry(destination)
                        intact = self.intact(destination, old)
                r = Download(
                    part,
                    key,
                    source_path or urlsplit(url).path,
                    version,
                    video=is_video,
                    integrity_defective=bool(old and not intact),
                    source_identity=identity,
                    destination=destination,
                    vimp=is_vimp and reply.rule == "V3",
                )
                bound = old is not None and (old.source_identity == identity
                                             or (legacy is not None and old.source_identity == legacy))
                if (
                    intact
                    and old.source_path == r.source_path
                    and ((bound and same_version(old, version))
                         # D530: the V3 query rotates; without the address binding all validators must agree
                         # (an equal `ETag` never overrides another size or `Last-Modified`, PVR-R1)
                         or (vimp is not None and validated(version)
                             and (old.etag, old.size, old.last_modified)
                             == (version["etag"], version["size"], version["last_modified"])))
                ):
                    if legacy is not None and old.source_identity == legacy and old.encoded:
                        self._save(file=replace(old, source_identity=identity))
                    r.unchanged = True
                    return r
                identities = (identity,) if legacy is None else (identity, legacy)
                match = self.job_match(destination, r.source_path, identities, version, any_identity=vimp is not None)
                if match is not None:
                    # Open job with a matching raw file: no body; the caller checks read-only.
                    r.job, r.entry_key = match
                    r.part = self.storage.root / "state" / "parts" / f"{r.entry_key}.part"
                    return r
                # Reuse a complete, unreferenced video source (e.g. from a run before D58).
                if (
                    before.get("complete")
                    and part.exists()
                    and (not is_vimp or (
                        before.get("length") == part.stat().st_size
                        and before.get("total") == version["size"]
                        and (version["size"] is None or part.stat().st_size == version["size"])
                    ))
                    and (
                        strong(version["etag"])
                        or (version["size"] is not None and version["last_modified"] is not None)
                    )
                    and before.get("version") == version
                    and sha256(part) == before.get("sha256")
                ):
                    r.checked = self._check_cache(part)
                    if html_p7:
                        self._reject_moodle_page(part, key)
                    if before.get("source_identity") != identity:  # legacy digest or rotated V3 query (D530)
                        self.state.parts[key] = {**before, "source_identity": identity}
                        self._save(part_key=key)
                    self._check_vimp_inventory(r, old)
                    return r
                if not start:
                    self.storage.delete_part(part)
                try:
                    proof = self.storage.write_part(part, reply.stream(), append=bool(start))
                    length = proof.length
                    if version["size"] is not None and length != version["size"]:
                        raise MediaError(ErrorCode.DOWNLOAD_INCOMPLETE)
                    self.state.parts[key] = {
                        "source_identity": identity,
                        "source_path": r.source_path,
                        "target": str(destination.relative_to(self.storage.root)),
                        "etag": version["etag"],
                        "total": version["size"],
                        "length": length,
                        "complete": True,
                        "version": version,
                        "sha256": proof.sha256,
                    }
                except BaseException:
                    if part.exists() and strong(version["etag"]):
                        self.state.parts[key] = {
                            "source_identity": identity,
                            "source_path": r.source_path,
                            "target": str(destination.relative_to(self.storage.root)),
                            "etag": version["etag"],
                            "total": version["size"],
                            "length": part.stat().st_size,
                        }
                    else:
                        self.storage.delete_part(part)
                        self.state.parts.pop(key, None)
                    self._save(part_key=key)
                    raise
                if html_p7:
                    self._reject_moodle_page(part, key)
                self._save(part_key=key)
                r.checked = proof
                self._check_vimp_inventory(r, old)
                return r
        raise MediaError(ErrorCode.DOWNLOAD_INCOMPLETE)

    def check_source_content(self, r: Download):
        """Require the same complete, job-bound input before encoder and replace."""
        if not r.vimp:
            return None
        before = self.state.parts.get(r.entry_key, {})
        if (r.part is None or r.destination is None or r.source_content_sha256 is None
                or r.part != self.storage.root / "state/parts" / f"{r.entry_key}.part"
                or before.get("complete") is not True
                or before.get("source_identity") != r.source_identity
                or before.get("source_path") != r.source_path
                or before.get("target") != str(r.destination.relative_to(self.storage.root))
                or before.get("version") != r.version
                or before.get("total") != r.version["size"]
                or before.get("sha256") != r.source_content_sha256):
            raise MediaError(ErrorCode.DOWNLOAD_INCOMPLETE)
        parts = self.storage._parts(r.part, ("state",))
        self.storage._check_names(*parts)
        if (r.part.stat().st_size != before.get("length")
                or (r.version["size"] is not None and r.part.stat().st_size != r.version["size"])
                or sha256(r.part) != r.source_content_sha256):
            raise MediaError(ErrorCode.DOWNLOAD_INCOMPLETE)
        return r.source_content_sha256

    def _check_vimp_inventory(self, r: Download, old):
        if not r.vimp:
            return
        r.source_content_sha256 = self.state.parts[r.entry_key]["sha256"]
        self.check_source_content(r)
        if (old and old.encoded is True and old.source_path == r.source_path
                and old.source_content_sha256 == r.source_content_sha256 and self.intact(r.destination, old)):
            # Checked again after reading the source; never "confirm" old encoded bytes again.
            self._save(file=replace(old, **r.version, source_identity=r.source_identity))
            self.remove(r)
            r.unchanged = True

    def _prepare_reencoding(self, r: Download, destination: Path):
        """A confirmed, still raw local inventory is the source for the required encoding."""
        raw_hash = self.entry(destination).sha256 if r.vimp else None
        if r.entry_key in self.state.parts:
            # Before overwriting, no older cache proof may describe the new bytes.
            self.state.parts.pop(r.entry_key)
            self._save(part_key=r.entry_key)
        try:
            proof = self.storage.write_part(r.part, read(destination))
            length, copy_hash = proof.length, proof.sha256
            if r.vimp and copy_hash != raw_hash:
                raise MediaError(ErrorCode.DOWNLOAD_INCOMPLETE)
        except BaseException:
            self.storage.delete_part(r.part)
            raise
        self.state.parts[r.entry_key] = {
            "source_identity": r.source_identity,
            "source_path": r.source_path,
            "target": str(destination.relative_to(self.storage.root)),
            "etag": r.version["etag"],
            "total": r.version["size"],
            "length": length,
            "complete": True,
            "version": r.version,
            "sha256": copy_hash,
        }
        self._save(part_key=r.entry_key)
        if r.vimp:
            r.source_content_sha256 = self.state.parts[r.entry_key]["sha256"]
        r.unchanged = False

    def confirm(self, r: Download, destination: Path, *, encoded: bool = False, tracks=None):
        if r.unchanged:
            return
        if encoded:
            self.enter(r, destination, sha256=sha256(destination), encoded=True, tracks=tracks)
            self.remove(r)
            return
        # Do not replace identical bytes without a validator again.
        digest = r.checked.sha256 if r.checked is not None else sha256(r.part)
        if not destination.exists() or self.file_sha256(destination) != digest:
            def entry(temp, written):
                self.check_entry(r, destination, written)

            if r.checked is not None:
                digest = self.storage.copy_part(destination, r.checked, before_replace=entry)
            else:
                digest = self.storage.write_stream(destination, read(r.part), before_replace=entry)
        # D182: the file is in data/; delete the part, then one save with the entry and without the part entry. A
        # kill between both loads the body again in the next run.
        e = self._file_entry(r, destination, sha256=digest, tracks=tracks)
        if r.part is not None:
            self.storage.delete_part(r.part)
        self.state.parts.pop(r.entry_key, None)
        self._save(part_key=r.entry_key, file=e)
        if r.integrity_defective:
            self.storage._log.event(step="integrity_restored")

    def check_entry(self, r: Download, destination: Path, sha256: str, *, encoded=False, tracks=None):
        """The file entry for `sha256`, the digest of the bytes about to replace `destination`, before the rename."""
        source_hash = self.check_source_content(r) if encoded else None
        e = FileEntry(
            r.source_path,
            **r.version,
            sha256=sha256,
            local_path=str(destination.relative_to(self.storage.root)),
            encoded=encoded,
            tracks=tracks or [],
            source_identity=r.source_identity,
            source_content_sha256=source_hash,
        )
        if self.storage._register.contains_structure(asdict(e)):
            self.storage._secret_found("secret_file_entry")
        if r.vimp and encoded:
            r._encoding_proof = e

    def enter(self, r: Download, destination: Path, *, sha256: str, encoded=False, tracks=None):
        """`sha256` comes from writing `destination` (or from the comparison that found the same bytes)."""
        self._save(file=self._file_entry(r, destination, sha256=sha256, encoded=encoded, tracks=tracks))
        if r.integrity_defective:
            self.storage._log.event(step="integrity_restored")

    def _file_entry(self, r: Download, destination: Path, *, sha256: str, encoded=False, tracks=None) -> FileEntry:
        """The entry of `destination`, without saving it."""
        e = r._encoding_proof if r.vimp and encoded else None
        if e is not None:
            if e.local_path != str(destination.relative_to(self.storage.root)):
                raise MediaError(ErrorCode.DOWNLOAD_INCOMPLETE)
            return e
        return FileEntry(
            r.source_path,
            **r.version,
            sha256=sha256,
            local_path=str(destination.relative_to(self.storage.root)),
            encoded=encoded,
            tracks=tracks or [],
            source_identity=r.source_identity,
        )

    def remove(self, r: Download):
        if r.part is not None:
            self.storage.delete_part(r.part)
        self.state.parts.pop(r.entry_key, None)
        self._save(part_key=r.entry_key)

    def _youtube_reply(self, url, course, *, range=None):
        a = self.client.send("GET", url, course=course, headers={"Accept-Encoding": "identity"}, range=range)
        try:
            while a.status in (301, 302, 303, 307, 308):
                old, a = a, None
                try:
                    result = self.client.redirect(old, course=course)
                    if isinstance(result, Reply):
                        a = result
                finally:
                    old.close()
                if a is None:
                    raise MediaError(ErrorCode.YOUTUBE_VERSION,
                                       step=result.step or "youtube_redirect_destination")
            return a
        except BaseException:
            if a is not None:
                a.close()
            raise

    def _check_piece(self, a, start: int, finish: int, total: int, related: dict | None = None) -> dict:
        """206, exact `Content-Range` with `gesamt`, identity and the same validators as the head (§10)."""
        first = related is None
        if a.status != 206:
            raise MediaError(ErrorCode.YOUTUBE_VERSION, step="youtube_range_status" if a.status == 200
                               else "youtube_first_status" if first else "youtube_next_status")
        if a.head.get("content-encoding", "identity").lower() != "identity":
            raise MediaError(ErrorCode.YOUTUBE_VERSION, step="youtube_encoding")
        if not a.head.get("content-range"):
            raise MediaError(ErrorCode.YOUTUBE_VERSION, step="youtube_range")
        try:
            v, area = head(a)
        except MediaError as exc:
            if exc.comparison == "html_type":  # HTML from Y3 is html_type like from V3 (plan ops-diagnostics §5)
                raise
            raise MediaError(ErrorCode.YOUTUBE_VERSION, step="youtube_first_head" if first else "youtube_range_head") from None
        if area[2] != total:
            raise MediaError(ErrorCode.YOUTUBE_VERSION, step="youtube_total_size")
        if area[:2] != (start, finish):
            raise MediaError(ErrorCode.YOUTUBE_VERSION, step="youtube_range")
        if not first and (v["etag"], v["last_modified"]) != (related["etag"], related["last_modified"]):
            raise MediaError(ErrorCode.YOUTUBE_VERSION, step="youtube_validator")
        return v

    @staticmethod
    def _exact_body(a, expected: int):
        count = 0
        for chunk in a.stream():
            count += len(chunk)
            if count > expected:
                raise MediaError(ErrorCode.YOUTUBE_VERSION, step="youtube_body_too_long")
            yield chunk
        if count != expected:
            raise MediaError(ErrorCode.YOUTUBE_VERSION, step="youtube_body_too_short")

    def _pieces(self, url: str, course: int, v: dict, terminal: str):
        """Range pieces of at most 10 MiB, strictly one after another; never two open Y3 replies."""
        start = 0
        while start < v["size"]:
            finish = min(start + PIECE, v["size"]) - 1
            a = self._youtube_reply(url, course, range=(start, finish))
            try:
                if normalize(a._request_uri) != terminal:
                    self.storage._log.event(step="youtube_redirect_resource", ids=[course])
                    raise MediaError(ErrorCode.YOUTUBE_VERSION, step="youtube_redirect_resource")
                self._check_piece(a, start, finish, v["size"], v)
                yield from self._exact_body(a, finish - start + 1)
            except BaseException:
                _close(a)  # the first error stays authoritative
                raise
            _close(a, report=True)
            start = finish + 1

    def load_youtube(self, tracks: list[dict], course: int, destination: Path, source_path: str):
        """Y3 (plan Medien-zweistufig §10): head round `bytes=0-0` per track, then pieces ≤ 10 MiB.

        Without a strong `ETag`, the signed track URI of the call, the same redirect target, exact ranges
        with the `filesize` as total size, identity and the same validator headers bind the pieces to one version (D61).
        """
        versions, destinations = [], []
        step = "youtube_first_head"
        old = self.entry(destination)
        keys = [_content_key(track["url"], source_path) for track in tracks]
        if (
            None not in keys
            and old is not None
            and old.source_path == source_path
            and len(old.tracks) == len(tracks)
            and all(a.get("format_id") == str(t["format_id"]) and a.get("content_key") == k
                    for a, t, k in zip(old.tracks, tracks, keys))
            and self.intact(destination, old)
        ):
            # F10 (D152): same itag, clen and lmt, target intact → unchanged without any Y3 request.
            self.storage._log.event(level="info", step="youtube_unchanged", ids=[course])
            return [], [dict(a) for a in old.tracks], True
        try:
            for track in tracks:
                size = track.get("filesize")
                if not isinstance(size, int) or size <= 0:
                    raise MediaError(ErrorCode.YOUTUBE_NO_FORMAT)
                a = self._youtube_reply(track["url"], course, range=(0, 0))
                try:
                    v = self._check_piece(a, 0, 0, size)
                    for _ in self._exact_body(a, 1):
                        pass
                    binding = [source_path, str(track["format_id"])]
                    if a._request_hop:
                        binding.append(normalize(a._request_uri))
                    destinations.append(normalize(a._request_uri))
                except BaseException:
                    _close(a)
                    raise
                _close(a, report=True)  # completely read and closed before the next one opens
                versions.append(
                    {
                        "format_id": str(track["format_id"]),
                        "source_identity": _source_identity(track["url"], *binding),
                        **v,
                        **({"content_key": keys[len(versions)]} if keys[len(versions)] else {}),
                    }
                )
            intact = self.intact(destination, old)

            def equal(a, b):
                if (
                    a.get("format_id") != b["format_id"]
                    or a.get("size") != b["size"]
                    or a.get("source_identity") != b["source_identity"]
                ):
                    return False
                if strong(a.get("etag")) and strong(b["etag"]):
                    return a["etag"] == b["etag"]
                return (
                    a.get("last_modified") is not None
                    and a["last_modified"] == b["last_modified"]
                    and a.get("size") == b["size"]
                )

            if (
                intact
                and old.source_path == source_path
                and len(old.tracks) == len(versions)
                and all(equal(a, b) for a, b in zip(old.tracks, versions))
            ):
                return [], versions, True
            downloads = []
            for nr, (track, v, terminal) in enumerate(zip(tracks, versions, destinations)):
                step = "youtube_part_state"
                track_destination = destination.with_name(destination.name + f".track{nr}")
                key = self._part_key(destination, v["source_identity"], self.entry_key(track_destination),
                                    second=self.entry_key(track_destination, second=True))
                part = self.storage.root / "state" / "parts" / f"{key}.part"
                parts = self.storage._parts(part, ("state",))
                self.storage._check_names(*parts)
                r = Download(
                    part,
                    key,
                    source_path,
                    {k: v[k] for k in ("etag", "size", "last_modified")},
                    video=True,
                    integrity_defective=bool(old and not intact),
                    source_identity=v["source_identity"],
                    destination=destination,
                )
                before = self.state.parts.get(key, {})
                if (
                    before.get("complete")
                    and before.get("source_identity") == v["source_identity"]
                    and part.exists()
                    and before.get("format_id") == v["format_id"]
                    and before.get("version") == r.version
                    and (strong(v["etag"]) or v["last_modified"] is not None)
                    and sha256(part) == before.get("sha256")
                ):
                    self._check_cache(part)
                    downloads.append(r)
                    continue
                self.storage.delete_part(part)
                try:
                    proof = self.storage.write_part(part, self._pieces(track["url"], course, v, terminal))
                except BaseException:
                    self.storage.delete_part(part)
                    raise
                downloads.append(r)
                self.state.parts[key] = {
                    "source_identity": v["source_identity"],
                    "source_path": source_path,
                    "target": str(destination.relative_to(self.storage.root)),
                    "format_id": v["format_id"],
                    "complete": True,
                    "length": part.stat().st_size,
                    "version": r.version,
                    "sha256": proof.sha256,
                }
                self._save(part_key=key)
            return downloads, versions, False
        except MediaError as exc:
            if exc.error == ErrorCode.YOUTUBE_NO_FORMAT or exc.comparison == "html_type":
                raise
            step = exc.step or step
        raise MediaError(ErrorCode.YOUTUBE_VERSION, step=step)
