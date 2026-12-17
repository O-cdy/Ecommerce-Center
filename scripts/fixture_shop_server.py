"""Local Shopify-like fixture server: / and /de path-prefix storefronts + meta.json + multi-page catalog."""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlparse

FIX = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "shopify"


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _bulk_us_products(n: int = 60) -> list[dict]:
    base = _load(FIX / "us" / "products.json")["products"]
    out = list(base)
    for i in range(2, n + 1):
        out.append(
            {
                "id": 1000 + i,
                "handle": f"delta-fixture-{i}",
                "title": f"DELTA Fixture {i}",
                "vendor": "EcoFlow",
                "product_type": "Portable",
                "tags": ["ess"],
                "featured_image": "https://cdn.example/fixture.jpg",
                "variants": [
                    {
                        "id": 10000 + i,
                        "sku": f"FIX-{i}",
                        "price": f"{800 + i}.00",
                        "compare_at_price": f"{900 + i}.00",
                        "available": True,
                        "option1": "Standard",
                    }
                ],
            }
        )
    return out


BULK_US = _bulk_us_products(60)
DE_PRODUCTS = _load(FIX / "de" / "products.json")["products"]
US_JS = (FIX / "us" / "products" / "delta-fixture.js").read_bytes()
DE_JS = (FIX / "de" / "products" / "river-fixture.js").read_bytes()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send_json(self, payload: dict | list, status: int = 200):
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_bytes(self, data: bytes, content_type: str = "application/json", status: int = 200):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        limit = int((qs.get("limit") or ["250"])[0])
        page = int((qs.get("page") or ["1"])[0])

        if path in ("/meta.json",):
            return self._send_json({"currency": "USD", "country": "US", "domain": "127.0.0.1"})
        if path in ("/de/meta.json",):
            return self._send_json({"currency": "EUR", "country": "DE", "domain": "127.0.0.1"})

        if path in ("/products.json", "/collections/all/products.json"):
            start = (page - 1) * limit
            chunk = BULK_US[start : start + limit]
            return self._send_json({"products": chunk})
        if path in ("/de/products.json", "/de/collections/all/products.json"):
            start = (page - 1) * limit
            chunk = DE_PRODUCTS[start : start + limit]
            return self._send_json({"products": chunk})

        if path == "/products/delta-fixture.js":
            return self._send_bytes(US_JS)
        if path.startswith("/products/delta-fixture-") and path.endswith(".js"):
            # Synthetic .js for bulk handles: cents = decimal*100
            handle = path[len("/products/") : -3]
            idx = int(handle.split("-")[-1])
            price_cents = (800 + idx) * 100
            payload = {
                "id": 1000 + idx,
                "handle": handle,
                "title": f"DELTA Fixture {idx}",
                "variants": [{"id": 10000 + idx, "sku": f"FIX-{idx}", "price": price_cents, "available": True}],
            }
            return self._send_json(payload)
        if path == "/de/products/river-fixture.js":
            return self._send_bytes(DE_JS)

        self.send_error(404)


def start_server(host: str = "127.0.0.1", port: int = 8768) -> ThreadingHTTPServer:
    httpd = ThreadingHTTPServer((host, port), Handler)
    t = Thread(target=httpd.serve_forever, name="fixture-shop", daemon=True)
    t.start()
    return httpd
