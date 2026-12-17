from __future__ import annotations

from storage.db import connect, init_db
from storage.repository import Repository


def test_patch_project_and_delete_site(tmp_path):
    conn = connect(tmp_path / "p.sqlite3")
    init_db(conn)
    repo = Repository(conn)
    repo.upsert_project("p1", "Old", enabled=True, base_currency="USD", fx_mode="system")
    updated = repo.update_project("p1", name="New", enabled=False, fx_mode="manual", base_currency="EUR")
    assert updated["name"] == "New"
    assert updated["enabled"] == 0
    assert updated["fx_mode"] == "manual"
    assert updated["base_currency"] == "EUR"
    sid = repo.upsert_site(
        site_id=None, project_id="p1", brand="B", base_url="https://a.example.com", enabled=False
    )
    assert repo.get_site(sid)
    assert repo.delete_site(sid) is True
    assert repo.get_site(sid) is None
    conn.close()
