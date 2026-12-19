"""Stahování z webu: jediné místo pro celý projekt.

Kanonicky v linuxadm; do projektů ho `rozvoz.py` kopíruje se strážcem
(používá ho kontrola verzí `versions.py`).

- `fetch` zná jen HTTPS a HTTP na loopback, takže `file:`, `ftp:` ani cizí
  `http:` neprojdou (ruff S310); `opener(plain_http=True)` povolí HTTP jen
  pro obsah ověřovaný podpisem.
- Přesměrování z vnější adresy na loopback se odmítne (útok na místní služby).
- Hlavičky `Authorization`, `Cookie` a `Proxy-Authorization` z volání jdou
  jen na původní adresu (schéma, host, port), ne na cíl přesměrování jinam.
"""

from __future__ import annotations

import ipaddress
import urllib.error
import urllib.parse
import urllib.request
from typing import TYPE_CHECKING, Any, override

if TYPE_CHECKING:
    # Jen pro kontrolu typů. Za běhu stačí Python 3.12 (`typing.override`),
    # jaký mají i hosty VPN (Ubuntu 24.04 a 26.04), kde běží truth.py.
    from collections.abc import Iterable, Mapping

DEFAULT_TIMEOUT = 30.0
LOOPBACK_NAMES = frozenset({"localhost", "localhost.localdomain"})


def is_loopback(host: str | None) -> bool:
    """Je host místní smyčka (127.0.0.0/8, ::1, localhost)?"""
    if not host:
        return False
    if host.lower() in LOOPBACK_NAMES:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


SECRET_HEADERS = frozenset({"authorization", "cookie", "proxy-authorization"})


def _origin(url: str) -> tuple[str, str | None, int | None]:
    parts = urllib.parse.urlsplit(url)
    return parts.scheme, parts.hostname, parts.port


class LoopbackHTTPHandler(urllib.request.HTTPHandler):
    """HTTP jen na místní smyčku; jinam (i přesměrováním) jen HTTPS."""

    @override
    def http_open(self, req: urllib.request.Request) -> Any:
        if not is_loopback(urllib.parse.urlsplit(req.full_url).hostname):
            raise urllib.error.URLError(f"nešifrované HTTP mimo loopback: {req.full_url}")
        return super().http_open(req)


class Opener(urllib.request.OpenerDirector):
    """Opener z `opener()`; nese hlavičky a adresu právě probíhajícího `fetch`."""

    call_origin: tuple[str, str | None, int | None] | None = None
    call_headers: Mapping[str, str] = {}
    method: str | None = None


class CallGuard(urllib.request.BaseHandler):
    """Pravidla volání `fetch` pro každý požadavek včetně přesměrovaných."""

    handler_order = 100

    def __init__(self, director: Opener) -> None:
        self.director = director

    def http_request(self, req: urllib.request.Request) -> urllib.request.Request:
        """Loopback jen z loopbacku; tajné hlavičky jen na původní adresu."""
        origin = self.director.call_origin
        start = origin[1] if origin else None
        if is_loopback(_origin(req.full_url)[1]) and not is_loopback(start):
            raise urllib.error.URLError(f"přesměrování z vnější adresy na loopback: {req.full_url}")
        if self.director.method:
            req.method = self.director.method
        same = _origin(req.full_url) == origin
        for name, value in self.director.call_headers.items():
            if same or name.lower() not in SECRET_HEADERS:
                req.add_unredirected_header(name, value)
        return req

    https_request = http_request


def opener(
    *handlers: urllib.request.BaseHandler, plain_http: bool = False, method: str | None = None
) -> Opener:
    """Opener jen pro HTTPS a místní HTTP; `handlers` přidají např. cookies.

    `plain_http=True` povolí nešifrované HTTP i mimo loopback, a to jen pro
    obsah, jehož pravost volající ověří podpisem (např. trusted listy EU
    a certifikáty z AIA v roli `eu_lotl_trust`). Jiná schémata ani tak ne.
    `method` (např. `HEAD`) platí pro všechna volání s tímto openerem.
    """
    director = Opener()
    director.method = method
    director.addheaders = []
    http = urllib.request.HTTPHandler() if plain_http else LoopbackHTTPHandler()
    base: Iterable[urllib.request.BaseHandler] = (
        urllib.request.UnknownHandler(),
        http,
        urllib.request.HTTPSHandler(),
        urllib.request.HTTPDefaultErrorHandler(),
        urllib.request.HTTPRedirectHandler(),
        urllib.request.HTTPErrorProcessor(),
        CallGuard(director),
    )
    for handler in (*base, *handlers):
        director.add_handler(handler)
    return director


def fetch(
    url: str,
    *,
    data: bytes | None = None,
    headers: Mapping[str, str] | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    via: Opener | None = None,
) -> Any:
    """Otevře URL (s `data` metodou POST) a vrátí odpověď jako `urlopen`.

    Odpověď je kontextový manažer. Chyby jako u `urlopen`: `HTTPError`,
    `URLError` (i pro zakázané schéma), `TimeoutError`. `via` je opener
    z `opener()` (např. s cookies); hlavičky platí jen pro toto volání.
    """
    director = via or opener()
    if not isinstance(director, Opener):
        raise TypeError("via: jen opener z vnejsi.opener()")
    previous = director.call_origin, director.call_headers
    director.call_origin, director.call_headers = _origin(url), dict(headers or {})
    try:
        return director.open(url, data, timeout=timeout)
    finally:
        director.call_origin, director.call_headers = previous
