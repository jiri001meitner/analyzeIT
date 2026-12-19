"""Testy společného stahování (`vnejsi_web.py`): schémata, přesměrování, hlavičky."""

from __future__ import annotations

import importlib
import threading
import unittest
import urllib.error
import urllib.request
import wsgiref.simple_server
from typing import Any, override

vnejsi_web = importlib.import_module("vnejsi_web")
SECRET = {"Authorization": "Bearer test", "Cookie": "s=1", "User-Agent": "test-agent"}


class QuietHandler(wsgiref.simple_server.WSGIRequestHandler):
    """Bez výpisu požadavků na stderr."""

    @override
    def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
        """Nic nevypisuje."""


class FetchTest(unittest.TestCase):
    """Stahování: jen HTTPS a HTTP na loopback."""

    def test_loopback(self) -> None:
        """Rozpoznání místní smyčky."""
        for host in ("127.0.0.1", "127.1.2.3", "::1", "localhost"):
            self.assertTrue(vnejsi_web.is_loopback(host), host)
        for other in ("example.org", "10.0.0.1", "", None):
            self.assertFalse(vnejsi_web.is_loopback(other), other)

    def test_forbidden_schemes(self) -> None:
        """`file:`, `ftp:` a nešifrované HTTP mimo loopback se odmítnou bez spojení."""
        for url in ("file:///etc/passwd", "ftp://example.org/x", "http://example.org/"):
            with self.subTest(url=url), self.assertRaises(urllib.error.URLError):
                vnejsi_web.fetch(url, timeout=1)

    def test_plain_http_only_on_request(self) -> None:
        """`plain_http` vymění jen handler HTTP; `file:` a `ftp:` zůstanou zakázané."""
        strict = {type(h) for h in vnejsi_web.opener().handlers}
        plain = {type(h) for h in vnejsi_web.opener(plain_http=True).handlers}
        self.assertIn(vnejsi_web.LoopbackHTTPHandler, strict)
        self.assertNotIn(urllib.request.HTTPHandler, strict)
        self.assertIn(urllib.request.HTTPHandler, plain)
        self.assertNotIn(vnejsi_web.LoopbackHTTPHandler, plain)
        director = vnejsi_web.opener(plain_http=True)
        for url in ("file:///etc/passwd", "ftp://example.org/x"):
            with self.subTest(url=url), self.assertRaises(urllib.error.URLError):
                vnejsi_web.fetch(url, timeout=1, via=director)

    def test_only_own_opener(self) -> None:
        """Cizí opener by obešel pravidla modulu."""
        with self.assertRaises(TypeError):
            vnejsi_web.fetch("https://example.org/", via=urllib.request.build_opener())

    def test_redirect_from_outside_to_loopback_is_refused(self) -> None:
        """Vnější server nesmí přesměrováním sáhnout na místní služby."""
        director = vnejsi_web.opener()
        guard = next(h for h in director.handlers if isinstance(h, vnejsi_web.CallGuard))
        director.call_origin = ("https", "example.org", None)
        with self.assertRaises(urllib.error.URLError):
            guard.http_request(urllib.request.Request("http://127.0.0.1:8080/"))
        director.call_origin = ("http", "127.0.0.1", 1)
        guard.http_request(urllib.request.Request("http://127.0.0.1:8080/"))


class RedirectHeadersTest(unittest.TestCase):
    """Tajné hlavičky jdou jen na původní adresu, ostatní i na cíl přesměrování."""

    def setUp(self) -> None:
        self.seen: list[dict[str, str | None]] = []
        self.method = ""
        server = wsgiref.simple_server.make_server(
            "127.0.0.1", 0, self.app, handler_class=QuietHandler
        )
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_port

    def app(self, environ: dict[str, Any], start_response: Any) -> list[bytes]:
        """Místní server: `/jinam` přesměruje na jiný původ (localhost), `/tady` na týž."""
        targets = {"/jinam": f"http://localhost:{self.port}/cil", "/tady": "/cil"}
        path = environ["PATH_INFO"]
        if path in targets:
            start_response("302 Found", [("Location", targets[path])])
            return [b""]
        keys = {"Authorization": "HTTP_AUTHORIZATION", "Cookie": "HTTP_COOKIE"}
        keys["User-Agent"] = "HTTP_USER_AGENT"
        self.method = environ["REQUEST_METHOD"]
        self.seen.append({name: environ.get(key) for name, key in keys.items()})
        start_response("200 OK", [("Content-Type", "text/plain")])
        return [b"ok"]

    def get(self, path: str) -> dict[str, str | None]:
        """Stáhne cestu se všemi hlavičkami a vrátí, co dorazilo na cíl."""
        url = f"http://127.0.0.1:{self.port}{path}"
        with vnejsi_web.fetch(url, headers=SECRET, timeout=5) as resp:
            resp.read()
        return self.seen[-1]

    def test_other_origin_gets_no_secrets(self) -> None:
        """127.0.0.1 → localhost: jiný původ, bez Authorization a Cookie."""
        seen = self.get("/jinam")
        self.assertEqual(seen, {"Authorization": None, "Cookie": None, "User-Agent": "test-agent"})

    def test_same_origin_keeps_secrets(self) -> None:
        """Přesměrování na týž původ i přímý požadavek nesou všechny hlavičky."""
        expected = {name: SECRET[name] for name in ("Authorization", "Cookie", "User-Agent")}
        self.assertEqual(self.get("/tady"), expected)
        self.assertEqual(self.get("/cil"), expected)

    def test_method(self) -> None:
        """Metoda platí i po přesměrování a jen pro daný opener."""
        url = f"http://127.0.0.1:{self.port}/tady"
        with vnejsi_web.fetch(url, timeout=5, via=vnejsi_web.opener(method="HEAD")):
            self.assertEqual(self.method, "HEAD")
        self.get("/cil")
        self.assertEqual(self.method, "GET")
