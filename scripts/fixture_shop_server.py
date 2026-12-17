"""Local Shopify-like fixture server: / and /de path-prefix storefronts."""
from __future__ import annotations

import json
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

FIX = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "shopify"


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        path = self.path.split("?")[0]
        mapping = {
            "/products.json": FIX / "us" / "products.json",
            "/products/delta-fixture.js": FIX / "us" / "products" / "delta-fixture.js",
            "/de/products.json": FIX / "de" / "products.json",
            "/de/products/river-fixture.js": FIX / "de" / "products" / "river-fixture.js",
            "/collections/all/products.json": FIX / "us" / "products.json",
            "/de/collections/all/products.json": FIX / "de" / "products.json",
        }
        # strip query already; allow limit/page ignored
        target = mapping.get(path)
        if not target or not target.exists():
            self.send_error(404)
            return
        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def start_server(host: str = "127.0.0.1", port: int = 8768) -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer((host, port), Handler)
    t = Thread(target=httpd.serve_forever, name="fixture-shop", daemon=True)
    t.start()
    return httpd
