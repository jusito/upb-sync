"""Begrenzter ISO-BMFF-Leser; keine externen Programme und keine Medienpayload im RAM."""

import io
import struct
from dataclasses import dataclass
from pathlib import Path

MAX_MOOV = 16 * 1024 * 1024


@dataclass(frozen=True)
class Mp4Info:
    video: bool = False
    audio: bool = False
    aac: bool = False
    duration: float | None = None
    faststart: bool = False


def boxes(f, start, finish):
    pos = start
    while pos < finish:
        if finish - pos < 8:
            raise ValueError
        f.seek(pos)
        groesse, kind = struct.unpack(">I4s", f.read(8))
        head = 8
        if groesse == 1:
            groesse = struct.unpack(">Q", f.read(8))[0]
            head = 16
        elif groesse == 0:
            groesse = finish - pos
        if groesse < head or pos + groesse > finish:
            raise ValueError
        yield kind, pos + head, pos + groesse, pos
        pos += groesse


def _aac_esds(payload):
    # DecoderConfigDescriptor (tag 4) mit variabler Descriptorlänge und OTI 0x40.
    for i, tag in enumerate(payload):
        if tag != 4:
            continue
        n, j = 0, i + 1
        for _ in range(4):
            if j >= len(payload):
                break
            b = payload[j]
            j += 1
            n = (n << 7) | (b & 127)
            if not b & 128:
                if n >= 13 and j + n <= len(payload) and payload[j] == 0x40:
                    return True
                break
    return False


def _moov(payload):
    f = io.BytesIO(payload)
    video = False
    duration = None
    sound_evidence = []
    unclear_track = False

    def handler(start, finish):
        for kind, a, b, _ in boxes(f, start, finish):
            if kind == b"mdia":
                for sub, c, d, _ in boxes(f, a, b):
                    if sub == b"hdlr" and d - c >= 12:
                        f.seek(c + 8)
                        return f.read(4)
        return None

    def through(start, finish, depth=0, sound=None):
        nonlocal video, duration, unclear_track
        if depth > 12:
            raise ValueError
        for kind, a, b, _ in boxes(f, start, finish):
            if kind == b"trak":
                typ = handler(a, b)
                evidence = [] if typ == b"soun" else None
                if typ not in (b"soun", b"vide", b"hint", b"meta", b"text", b"sbtl", b"subt", b"clcp"):
                    unclear_track = True
                through(a, b, depth + 1, evidence)
                if evidence is not None:
                    sound_evidence.append(bool(evidence) and all(evidence))
            elif kind in (b"mdia", b"minf", b"stbl"):
                through(a, b, depth + 1, sound)
            elif kind == b"mvhd":
                f.seek(a)
                d = f.read(min(b - a, 40))
                if d[0] == 0:
                    scale, length = struct.unpack(">II", d[12:20])
                elif d[0] == 1:
                    scale, length = struct.unpack(">IQ", d[20:32])
                else:
                    continue
                if scale:
                    duration = length / scale
            elif kind == b"stsd":
                for codec, c, d, _ in boxes(f, a + 8, b):
                    if codec == b"avc1":
                        video = True
                    if sound is not None:
                        proof = False
                        if codec == b"mp4a" and d - c >= 28:
                            for sub, e, g, _ in boxes(f, c + 28, d):
                                if sub == b"esds":
                                    f.seek(e + 4)
                                    proof |= _aac_esds(f.read(g - e - 4))
                        sound.append(proof)

    through(0, len(payload))
    audio = bool(sound_evidence)
    return video, audio, audio and all(sound_evidence) and not unclear_track, duration


def inspect(quelle) -> Mp4Info:
    if isinstance(quelle, (str, Path)):
        try:
            with open(quelle, "rb") as f:
                return inspect(f)
        except OSError:
            return Mp4Info()
    f = quelle
    before = f.tell()
    try:
        f.seek(0, 2)
        finish = f.tell()
        moov = mdat = None
        result = (False, False, False, None)
        for kind, a, b, pos in boxes(f, 0, finish):
            if kind == b"moov":
                if b - a > MAX_MOOV:
                    return Mp4Info()
                moov = pos
                f.seek(a)
                result = _moov(f.read(b - a))
            elif kind == b"mdat":
                mdat = pos
        return Mp4Info(*result, moov is not None and mdat is not None and moov < mdat)
    except ValueError, IndexError, struct.error, OverflowError, OSError:
        return Mp4Info()
    finally:
        f.seek(before)
