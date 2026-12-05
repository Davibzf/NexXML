"""Fluxo real do Playwright contra uma cópia local e simplificada do portal.

Roda só quando NEXXML_E2E_CHROMIUM aponta para um Chromium instalado.
"""

from __future__ import annotations

import contextlib
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

from nexxml import portal
from nexxml.portal import JobOptions, PortalDownloader, target_path
from nexxml.state import DOWNLOADED, PENDING, REJECTED, StateStore

from helpers import make_key, nfce_xml

CHROMIUM = os.environ.get("NEXXML_E2E_CHROMIUM")
pytestmark = pytest.mark.skipif(not CHROMIUM, reason="defina NEXXML_E2E_CHROMIUM para rodar o teste com navegador")

FORM = """<!doctype html><html><body>
<form id="frmDownloadXmlDfe" method="post" action="/consulta">
<input id="ChaveAcessoDfe" name="chave" maxlength="54"><button type="submit">Consultar</button></form></body></html>"""


def make_server(behaviour: dict[str, str]):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def _send(self, body: bytes, content_type="text/html; charset=utf-8", extra=None):
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            for key, value in (extra or {}).items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            url = urlparse(self.path)
            if url.path == "/xml":
                key = parse_qs(url.query)["chave"][0]
                self._send(nfce_xml(key), "application/xml", {"Content-Disposition": f'attachment; filename="xmlDfe-{key}.xml"'})
            else:
                self._send(FORM.encode())

        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            key = parse_qs(self.rfile.read(length).decode()).get("chave", [""])[0]
            mode = behaviour.get(key, "ok")
            if mode == "ip":
                body = "<p>IP não autorizado a realizar múltiplas consultas.</p>"
            elif mode == "cert":
                body = "<p>O CNPJ base do Certificado Digital não corresponde aos envolvidos.</p>"
            else:
                body = f'<p>Documento encontrado.</p><a id="btnExportar" href="/xml?chave={key}">Download XML</a>'
            self._send(f"<!doctype html><html><body>{body}</body></html>".encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def chromium_factory(options, log):
    from playwright.sync_api import sync_playwright

    @contextlib.contextmanager
    def factory(_options, _log):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=CHROMIUM, headless=True)
            context = browser.new_context(accept_downloads=True)
            try:
                yield context.new_page()
            finally:
                context.close()
                browser.close()

    return factory(options, log)


def test_real_browser_flow(tmp_path, monkeypatch):
    ok_key, cert_key, ip_key = make_key(1), make_key(2), make_key(3)
    server = make_server({cert_key: "cert", ip_key: "ip"})
    monkeypatch.setattr(portal, "PORTAL_URL", f"http://127.0.0.1:{server.server_port}/")
    events = []
    store = StateStore(tmp_path)
    options = JobOptions(tmp_path, normal_wait_seconds=0, ip_wait_seconds=1, query_retries=2)
    downloader = PortalDownloader([ok_key, cert_key, ip_key], options, store, events.append, chromium_factory)
    try:
        downloader.run()
    finally:
        server.shutdown()

    assert store.get(ok_key).status == DOWNLOADED
    assert target_path(tmp_path, ok_key).read_bytes() == nfce_xml(ok_key)
    assert store.get(cert_key).status == REJECTED
    assert store.get(ip_key).status == PENDING
    assert events[-1].kind == "finished"
