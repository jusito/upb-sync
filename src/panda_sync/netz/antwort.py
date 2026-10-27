"""Antwort eines gesendeten Requests (Kontextmanager) und Netzfehler ohne URL."""

from collections.abc import Iterator

import httpx

from panda_sync.netz.kontext import Ursprung

STANDARD_CHUNK = 64 * 1024


class NetzFehler(Exception):
    """Timeout oder Netzfehler. Trägt nur die Art, keine URL und keinen Originaltext."""

    def __init__(self, art: str) -> None:
        super().__init__(art)
        self.art = art


class AntwortZurueckgehalten(Exception):
    """Antwort gesendet, aber nicht freigegeben; der Lauf ist abgebrochen. Trägt nur den Fehlercode."""

    def __init__(self, fehler) -> None:
        super().__init__(fehler.value)
        self.fehler = fehler


class AntwortZuGross(Exception):
    """Mehr Bytes als `max_bytes`."""


def _lies(iterator_fabrik) -> Iterator[bytes]:
    art = None
    iterator = iterator_fabrik()
    while True:
        try:
            teil = next(iterator)
        except StopIteration:
            return
        except httpx.TimeoutException:
            art = "timeout"
        except httpx.TransportError:
            art = "netz"
        if art is not None:
            break
        yield teil
    raise NetzFehler(art)


class Antwort:
    def __init__(self, response: httpx.Response, *, methode: str, url: str, regel: str, kette: str,
                 ursprung: Ursprung | None, ziel_nur_lesen: bool = False) -> None:
        self._response = response
        self.methode = methode
        self.url = url
        self.regel = regel
        self.kette = kette
        self.ursprung = ursprung
        self.sprung = ursprung.sprung if ursprung is not None else 0
        self.ziel_nur_lesen = ziel_nur_lesen
        # Set-Cookie hat der Client schon übernommen; hier nur lesend und ohne Cookies
        self._kopf = httpx.Headers(
            [(k, v) for k, v in response.headers.multi_items() if k.lower() != "set-cookie"]
        )

    @property
    def status(self) -> int:
        return self._response.status_code

    @property
    def kopf(self) -> httpx.Headers:
        return httpx.Headers(self._kopf)

    def strom(self, chunk: int = STANDARD_CHUNK) -> Iterator[bytes]:
        """Für Downloads: Bytes in Stücken, ohne alles im Speicher zu halten."""
        yield from _lies(lambda: self._response.iter_bytes(chunk_size=chunk))

    def inhalt(self, max_bytes: int) -> bytes:
        """Für kleine Seiten: ganzer Inhalt, höchstens `max_bytes`."""
        teile, laenge = [], 0
        for teil in self.strom():
            laenge += len(teil)
            if laenge > max_bytes:
                self.close()
                raise AntwortZuGross
            teile.append(teil)
        return b"".join(teile)

    def close(self) -> None:
        self._response.close()

    @property
    def geschlossen(self) -> bool:
        return self._response.is_closed

    def __enter__(self) -> "Antwort":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
