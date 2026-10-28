"""Antwort eines gesendeten Requests (Kontextmanager) und Netzfehler ohne URL."""

from collections.abc import Iterator

import httpx

from panda_sync.netz.kontext import Ursprung

STANDARD_CHUNK = 64 * 1024

# Feste Kategorien statt Klassenname oder Originaltext fremder Exceptions.
_NETZKLASSEN = (
    (httpx.ConnectTimeout, "connect_timeout"), (httpx.ReadTimeout, "read_timeout"),
    (httpx.WriteTimeout, "write_timeout"), (httpx.PoolTimeout, "pool_timeout"),
    (httpx.TimeoutException, "timeout"),
    (httpx.ConnectError, "connect_error"), (httpx.ReadError, "read_error"),
    (httpx.WriteError, "write_error"), (httpx.CloseError, "close_error"),
    (httpx.RemoteProtocolError, "remote_protocol_error"),
    (httpx.LocalProtocolError, "local_protocol_error"),
    (httpx.ProxyError, "proxy_error"), (httpx.UnsupportedProtocol, "unsupported_protocol"),
)


def netzklasse(exc):
    return next((name for typ, name in _NETZKLASSEN if isinstance(exc, typ)), "transport_error")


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


def _lies(iterator_fabrik, diagnose=None) -> Iterator[bytes]:
    art = None
    iterator = iterator_fabrik()
    while True:
        try:
            teil = next(iterator)
        except StopIteration:
            return
        except httpx.TimeoutException as exc:
            art = "timeout"
            klasse = netzklasse(exc)
        except httpx.TransportError as exc:
            art = "netz"
            klasse = netzklasse(exc)
        if art is not None:
            break
        yield teil
    if diagnose is not None:
        diagnose(klasse)
    raise NetzFehler(art)


class Antwort:
    def __init__(self, response: httpx.Response, *, methode: str, url: str, regel: str, kette: str,
                 ursprung: Ursprung | None, ziel_nur_lesen: bool = False, diagnose=None,
                 _y3=False, _beim_schliessen=None) -> None:
        self._response = response
        self.methode = methode
        self.url = url
        self.regel = regel
        self.kette = kette
        self.ursprung = ursprung
        self.sprung = ursprung.sprung if ursprung is not None else 0
        # Requestfakten für die Ressourcenbindung, unabhängig von öffentlichen Metadaten.
        self._request_uri, self._request_sprung = url, self.sprung
        self.ziel_nur_lesen = ziel_nur_lesen
        self._diagnose = diagnose
        self._y3 = _y3
        self._beim_schliessen = _beim_schliessen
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
        yield from _lies(lambda: self._response.iter_bytes(chunk_size=chunk), self._diagnose)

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
        art = None
        try:
            self._response.close()
        except httpx.TransportError as exc:
            art = "timeout" if isinstance(exc, httpx.TimeoutException) else "netz"
            klasse = netzklasse(exc)
        finally:
            if self._beim_schliessen is not None:
                self._beim_schliessen(self)
                self._beim_schliessen = None
        if art is not None:
            if self._diagnose is not None:
                self._diagnose(klasse)
            raise NetzFehler(art)

    @property
    def geschlossen(self) -> bool:
        return self._response.is_closed

    def __enter__(self) -> "Antwort":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
