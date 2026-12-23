"""The public deployment serves the web app and the API from one address."""

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.database import Database
from backend.app.site import create_site


def test_pages_and_api_share_one_address(tmp_path):
    web = tmp_path / "dist"
    web.mkdir()
    for name in ("index", "plan", "profile", "+not-found"):
        (web / f"{name}.html").write_text(f"page:{name}", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")
    site = create_site(Settings(database_url=f"sqlite:///{tmp_path / 's.sqlite3'}"), web)
    with TestClient(site) as client:
        assert client.get("/").text == "page:index"
        assert client.get("/plan?id=1").text == "page:plan"
        assert client.get("/profile").text == "page:profile"      # the page, not the API
        assert client.get("/api/health").json() == {"status": "ok"}
        assert client.get("/api/profile").status_code == 401
        token = client.post("/api/sessions").json()["accessToken"]
        assert client.get("/api/profile", headers={"Authorization": f"Bearer {token}"}).status_code == 404
        missing = client.get("/nothing")
        assert missing.status_code == 404 and missing.text == "page:+not-found"
        assert "secret" not in client.get("/%2e%2e/secret.txt").text


def test_hosted_postgres_addresses_are_accepted():
    for url in ("postgres://u:p@host/db", "postgresql://u:p@host/db?sslmode=require"):
        database = Database(url)
        assert database.engine.dialect.name == "postgresql" and database.engine.dialect.driver == "psycopg"
