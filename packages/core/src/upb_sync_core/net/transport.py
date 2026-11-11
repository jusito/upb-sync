"""The only place with network access. Accepts only `CheckedRequest`.

`httpx.HTTPTransport` directly, without `httpx.Client`: no cookie jar, no
automatic redirects, no retries (`retries=0`, N-18), no proxy and no
TLS settings from the environment (`trust_env=False`). D552: the PAUL hosts
get their own transport that offers HTTP/2 by ALPN and falls back to
HTTP/1.1; every other host stays on HTTP/1.1. The policy check is the same.
"""

import httpx

from upb_sync_core.net import rules
from upb_sync_core.net.policy import CheckedRequest

_HOSTS_PAUL = (rules.HOST_PAUL, rules.HOST_PAUL_DSF)


class Transport:
    def __init__(self, base: httpx.BaseTransport | None = None, *, paul: httpx.BaseTransport | None = None) -> None:
        self._base = base if base is not None else httpx.HTTPTransport(retries=0, trust_env=False)
        if paul is None:  # a given base (tests) also serves PAUL unless a PAUL transport is given
            paul = base if base is not None else httpx.HTTPTransport(retries=0, trust_env=False, http2=True)
        self._paul = paul

    def send(self, checked_request: CheckedRequest) -> httpx.Response:
        if type(checked_request) is not CheckedRequest:
            raise TypeError("transport accepts only a CheckedRequest")
        base = self._paul if checked_request.host in _HOSTS_PAUL else self._base
        return base.handle_request(checked_request.request())

    def close(self) -> None:
        self._base.close()
        if self._paul is not self._base:
            self._paul.close()
