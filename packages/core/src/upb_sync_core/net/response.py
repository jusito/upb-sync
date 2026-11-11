"""Reply of a sent request (context manager) and network errors without a URL."""

from collections.abc import Iterator

import httpx

from upb_sync_core.net.context import Provenance

DEFAULT_CHUNK = 64 * 1024

# Fixed categories instead of class name or original text of foreign exceptions.
_NET_CLASSES = (
    (httpx.ConnectTimeout, "connect_timeout"), (httpx.ReadTimeout, "read_timeout"),
    (httpx.WriteTimeout, "write_timeout"), (httpx.PoolTimeout, "pool_timeout"),
    (httpx.TimeoutException, "timeout"),
    (httpx.ConnectError, "connect_error"), (httpx.ReadError, "read_error"),
    (httpx.WriteError, "write_error"), (httpx.CloseError, "close_error"),
    (httpx.RemoteProtocolError, "remote_protocol_error"),
    (httpx.LocalProtocolError, "local_protocol_error"),
    (httpx.ProxyError, "proxy_error"), (httpx.UnsupportedProtocol, "unsupported_protocol"),
    (httpx.DecodingError, "decoding_error"),  # a body that does not match its Content-Encoding (field-fixes-2 §1)
)
# Every httpx error a body read can raise; `TooManyRedirects` needs a client that follows redirects (none here).
_READ_ERRORS = (httpx.TransportError, httpx.DecodingError)


def net_class(exc):
    return next((name for type, name in _NET_CLASSES if isinstance(exc, type)), "transport_error")


class NetError(Exception):
    """Timeout or network error. Carries only the kind, no URL and no original text."""

    def __init__(self, kind: str) -> None:
        super().__init__(kind)
        self.kind = kind


class ReplyWithheld(Exception):
    """Reply sent but not released; the run is aborted. Carries only the error code."""

    def __init__(self, error) -> None:
        super().__init__(error.value)
        self.error = error


class ResponseTooLarge(Exception):
    """More bytes than `max_bytes`."""


def _read(iterator_factory, diagnosis=None) -> Iterator[bytes]:
    kind = None
    iterator = iterator_factory()
    while True:
        try:
            part = next(iterator)
        except StopIteration:
            return
        except httpx.TimeoutException as exc:
            kind = "timeout"
            klass = net_class(exc)
        except _READ_ERRORS as exc:
            kind = "net"
            klass = net_class(exc)
        if kind is not None:
            break
        yield part
    if diagnosis is not None:
        diagnosis(klass)
    raise NetError(kind)


class Reply:
    def __init__(self, response: httpx.Response, *, method: str, url: str, rule: str, chain: str,
                 provenance: Provenance | None, destination_read_only: bool = False, diagnosis=None,
                 _y3=False, _on_close=None, facts=None) -> None:
        self._response = response
        self.facts = facts  # D550: value-free cookie and connection facts (`upb_sync_core.output.paul_chain`)
        self.method = method
        self.url = url
        self.rule = rule
        self.chain = chain
        self.provenance = provenance
        self.hop = provenance.hop if provenance is not None else 0
        # Request facts for the resource binding, independent of public metadata.
        self._request_uri, self._request_hop = url, self.hop
        self.destination_read_only = destination_read_only
        self._diagnosis = diagnosis
        self._y3 = _y3
        self._on_close = _on_close
        # The client has already taken over Set-Cookie; here only read-only and without cookies. The raw bytes
        # stay: decoded text with a non-ASCII value (Moodle's UTF-8 file name) cannot be encoded as ASCII again.
        self._head = httpx.Headers(
            [(k, v) for k, v in response.headers.raw if k.lower() != b"set-cookie"]
        )

    @property
    def status(self) -> int:
        return self._response.status_code

    @property
    def head(self) -> httpx.Headers:
        return httpx.Headers(self._head)

    def stream(self, chunk: int = DEFAULT_CHUNK) -> Iterator[bytes]:
        """For downloads: bytes in chunks, without holding everything in memory."""
        yield from _read(lambda: self._response.iter_bytes(chunk_size=chunk), self._diagnosis)

    def content(self, max_bytes: int) -> bytes:
        """For small pages: the whole content, at most `max_bytes`."""
        parts, length = [], 0
        for part in self.stream():
            length += len(part)
            if length > max_bytes:
                self.close()
                raise ResponseTooLarge
            parts.append(part)
        return b"".join(parts)

    def close(self) -> None:
        kind = None
        try:
            self._response.close()
        except httpx.TransportError as exc:
            kind = "timeout" if isinstance(exc, httpx.TimeoutException) else "net"
            klass = net_class(exc)
        finally:
            if self._on_close is not None:
                self._on_close(self)
                self._on_close = None
        if kind is not None:
            if self._diagnosis is not None:
                self._diagnosis(klass)
            raise NetError(kind)

    @property
    def closed(self) -> bool:
        return self._response.is_closed

    def __enter__(self) -> "Antwort":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
