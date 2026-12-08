from unittest.mock import patch


def test_healthz(client):
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.text == "ok"


def test_readyz_without_database(client, no_db):
    r = client.get("/readyz")
    assert r.status_code == 200
    assert r.json()["database"] == "not configured"


def test_readyz_database_down(client, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://user@db.invalid:5432/x")
    with patch("app.db.ping", return_value=False):
        r = client.get("/readyz")
    assert r.status_code == 503


def test_home_page_without_database(client, no_db):
    r = client.get("/")
    assert r.status_code == 200
    assert "not configured" in r.text
