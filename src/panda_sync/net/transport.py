"""Einzige Stelle mit Netzzugriff. Nimmt nur `GepruefterRequest` an.

`httpx.HTTPTransport` direkt, ohne `httpx.Client`: kein Cookie-Jar, keine
automatischen Redirects, keine Retries (`retries=0`, N-18), kein Proxy und keine
TLS-Einstellungen aus der Umgebung (`trust_env=False`).
"""

import httpx

from panda_sync.net.policy import CheckedRequest


class Transport:
    def __init__(self, base: httpx.BaseTransport | None = None) -> None:
        self._base = base if base is not None else httpx.HTTPTransport(retries=0, trust_env=False)

    def send(self, checked_request: CheckedRequest) -> httpx.Response:
        if type(checked_request) is not CheckedRequest:
            raise TypeError("Transport nimmt nur GepruefterRequest an")
        return self._base.handle_request(checked_request.request())

    def close(self) -> None:
        self._base.close()
