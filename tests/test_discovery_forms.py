from __future__ import annotations

from discovery.root_domain import discover_sites, normalize_base_url


HTML = """
<html><head>
<link rel="alternate" hreflang="en-US" href="https://us.ecoflow.com/" />
<link rel="alternate" hreflang="de-DE" href="https://www.ecoflow.com/de" />
<link rel="alternate" hreflang="en-GB" href="https://www.ecoflow.com/uk" />
<link rel="alternate" hreflang="ja-JP" href="https://jp.ecoflow.com/" />
</head>
<body><a href="/fr">FR</a></body></html>
"""


def test_normalize_keeps_path_prefix():
    assert normalize_base_url("https://www.example.com/de/") == "https://www.example.com/de"
    assert normalize_base_url("www.example.com/us") == "https://www.example.com/us"


def test_discover_subdomain_and_path():
    cands = discover_sites("ecoflow.com", brand="EcoFlow", html=HTML)
    urls = {c.url for c in cands}
    assert "https://us.ecoflow.com" in urls
    assert "https://www.ecoflow.com/de" in urls
    assert "https://www.ecoflow.com/uk" in urls
    assert "https://jp.ecoflow.com" in urls
    forms = {c.url: c.form for c in cands}
    assert forms["https://us.ecoflow.com"] == "子域名"
    assert forms["https://www.ecoflow.com/de"] == "子路径"
    de = next(c for c in cands if c.url.endswith("/de"))
    assert de.region == "DE"
    assert de.currency == "EUR"
