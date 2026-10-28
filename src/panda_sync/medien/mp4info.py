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
    dauer: float | None = None
    faststart: bool = False


def boxen(f, start, ende):
    pos = start
    while pos < ende:
        if ende - pos < 8:
            raise ValueError
        f.seek(pos)
        groesse, art = struct.unpack(">I4s", f.read(8))
        kopf = 8
        if groesse == 1:
            groesse = struct.unpack(">Q", f.read(8))[0]
            kopf = 16
        elif groesse == 0:
            groesse = ende - pos
        if groesse < kopf or pos + groesse > ende:
            raise ValueError
        yield art, pos + kopf, pos + groesse, pos
        pos += groesse


def _aac_esds(daten):
    # DecoderConfigDescriptor (tag 4) mit variabler Descriptorlänge und OTI 0x40.
    for i, tag in enumerate(daten):
        if tag != 4:
            continue
        n, j = 0, i + 1
        for _ in range(4):
            if j >= len(daten):
                break
            b = daten[j]
            j += 1
            n = (n << 7) | (b & 127)
            if not b & 128:
                if n >= 13 and j + n <= len(daten) and daten[j] == 0x40:
                    return True
                break
    return False


def _moov(daten):
    f = io.BytesIO(daten)
    video = False
    dauer = None
    ton_belege = []
    unklare_spur = False

    def handler(start, ende):
        for art, a, b, _ in boxen(f, start, ende):
            if art == b"mdia":
                for sub, c, d, _ in boxen(f, a, b):
                    if sub == b"hdlr" and d - c >= 12:
                        f.seek(c + 8)
                        return f.read(4)
        return None

    def durch(start, ende, tiefe=0, ton=None):
        nonlocal video, dauer, unklare_spur
        if tiefe > 12:
            raise ValueError
        for art, a, b, _ in boxen(f, start, ende):
            if art == b"trak":
                typ = handler(a, b)
                belege = [] if typ == b"soun" else None
                if typ not in (b"soun", b"vide", b"hint", b"meta", b"text", b"sbtl", b"subt", b"clcp"):
                    unklare_spur = True
                durch(a, b, tiefe + 1, belege)
                if belege is not None:
                    ton_belege.append(bool(belege) and all(belege))
            elif art in (b"mdia", b"minf", b"stbl"):
                durch(a, b, tiefe + 1, ton)
            elif art == b"mvhd":
                f.seek(a)
                d = f.read(min(b - a, 40))
                if d[0] == 0:
                    skala, laenge = struct.unpack(">II", d[12:20])
                elif d[0] == 1:
                    skala, laenge = struct.unpack(">IQ", d[20:32])
                else:
                    continue
                if skala:
                    dauer = laenge / skala
            elif art == b"stsd":
                for codec, c, d, _ in boxen(f, a + 8, b):
                    if codec == b"avc1":
                        video = True
                    if ton is not None:
                        nachweis = False
                        if codec == b"mp4a" and d - c >= 28:
                            for sub, e, g, _ in boxen(f, c + 28, d):
                                if sub == b"esds":
                                    f.seek(e + 4)
                                    nachweis |= _aac_esds(f.read(g - e - 4))
                        ton.append(nachweis)

    durch(0, len(daten))
    audio = bool(ton_belege)
    return video, audio, audio and all(ton_belege) and not unklare_spur, dauer


def untersuche(quelle) -> Mp4Info:
    if isinstance(quelle, (str, Path)):
        try:
            with open(quelle, "rb") as f:
                return untersuche(f)
        except OSError:
            return Mp4Info()
    f = quelle
    vorher = f.tell()
    try:
        f.seek(0, 2)
        ende = f.tell()
        moov = mdat = None
        ergebnis = (False, False, False, None)
        for art, a, b, pos in boxen(f, 0, ende):
            if art == b"moov":
                if b - a > MAX_MOOV:
                    return Mp4Info()
                moov = pos
                f.seek(a)
                ergebnis = _moov(f.read(b - a))
            elif art == b"mdat":
                mdat = pos
        return Mp4Info(*ergebnis, moov is not None and mdat is not None and moov < mdat)
    except ValueError, IndexError, struct.error, OverflowError, OSError:
        return Mp4Info()
    finally:
        f.seek(vorher)
