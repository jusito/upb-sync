"""The only place with network access. Accepts only `CheckedRequest`.

`httpx.HTTPTransport` directly, without `httpx.Client`: no cookie jar, no
automatic redirects, no retries (`retries=0`, N-18), no proxy and no
TLS settings from the environment (`trust_env=False`).
"""

import httpx

from upb_sync_core.net.policy import CheckedRequest


class Transport:
    def __init__(self, base: httpx.BaseTransport | None = None) -> None:
        self._base = base if base is not None else httpx.HTTPTransport(retries=0, trust_env=False)

    def send(self, checked_request: CheckedRequest) -> httpx.Response:
        if type(checked_request) is not CheckedRequest:
            raise TypeError("Transport nimmt nur GepruefterRequest an")
        return self._base.handle_request(checked_request.request())

    def close(self) -> None:
        self._base.close()
