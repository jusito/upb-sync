"""Einzige Stelle mit Netzzugriff. Nimmt nur `GepruefterRequest` an.

`httpx.HTTPTransport` direkt, ohne `httpx.Client`: kein Cookie-Jar, keine
automatischen Redirects, keine Retries (`retries=0`, N-18), kein Proxy und keine
TLS-Einstellungen aus der Umgebung (`trust_env=False`).
"""

import httpx

from panda_sync.netz.policy import GepruefterRequest


class Transport:
    def __init__(self, basis: httpx.BaseTransport | None = None) -> None:
        self._basis = basis if basis is not None else httpx.HTTPTransport(retries=0, trust_env=False)

    def sende(self, gepruefter_request: GepruefterRequest) -> httpx.Response:
        if type(gepruefter_request) is not GepruefterRequest:
            raise TypeError("Transport nimmt nur GepruefterRequest an")
        return self._basis.handle_request(gepruefter_request.anfrage())

    def schliessen(self) -> None:
        self._basis.close()
