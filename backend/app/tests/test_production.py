"""What changes when the app is published (docs/DEPLOY.md)."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.middleware.sessions import SessionMiddleware

from app.core.config import Settings
from app.core.frontend import mount_frontend
from app.core.security_headers import SecurityHeadersMiddleware
from app.main import app

BASE = {
    "spotify_client_id": "x",
    "spotify_client_secret": "x",
    "spotify_redirect_uri": "x",
    "youtube_api_key": "x",
    "secret_key": "k" * 32,
    "frontend_origin": "https://synctune.example",
    "database_url": "x",
}


def _settings(**overrides) -> Settings:
    return Settings(_env_file=None, **{**BASE, **overrides})


class TestSettings:
    def test_accepts_a_safe_configuration(self):
        assert _settings(production=True).production

    @pytest.mark.parametrize("unsafe", [{"secret_key": "short"}, {"frontend_origin": "http://synctune.example"}])
    def test_refuses_to_start_unsafe_only_in_production(self, unsafe):
        assert _settings(production=False, **unsafe)
        with pytest.raises(ValidationError):
            _settings(production=True, **unsafe)

    def test_allowed_ids(self):
        assert _settings(allowed_spotify_ids=" ana, beto ,").allowed_spotify_id_set == {"ana", "beto"}
        assert _settings(allowed_spotify_ids="").allowed_spotify_id_set == set()


class TestFrontend:
    @pytest.fixture
    def client(self, tmp_path):
        (tmp_path / "secret.txt").write_text("secret")
        dist = tmp_path / "dist"
        (dist / "assets").mkdir(parents=True)
        (dist / "index.html").write_text("<p>app</p>")
        (dist / "assets" / "a-1.js").write_text("js")
        test_app = FastAPI()
        test_app.add_middleware(SecurityHeadersMiddleware)
        mount_frontend(test_app, str(dist))
        return TestClient(test_app)

    @pytest.mark.parametrize("path", ["/", "/history", "/history/3"])
    def test_app_routes_get_the_page_without_caching_it(self, client, path):
        response = client.get(path)
        assert "app" in response.text
        assert response.headers["cache-control"] == "no-cache"

    def test_hashed_files_are_cached(self, client):
        response = client.get("/assets/a-1.js")
        assert response.text == "js"
        assert "immutable" in response.headers["cache-control"]

    @pytest.mark.parametrize("path", ["/api/nope", "/assets/old.js"])
    def test_missing_api_and_assets_are_404(self, client, path):
        assert client.get(path).status_code == 404

    @pytest.mark.parametrize("path", ["/..%2Fsecret.txt", "/assets/..%2F..%2Fsecret.txt", "/%2e%2e/secret.txt"])
    def test_never_leaves_the_folder(self, client, path):
        assert "secret" not in client.get(path).text

    def test_sends_security_headers(self, client):
        headers = client.get("/").headers
        assert headers["x-frame-options"] == "DENY"
        assert "frame-ancestors 'none'" in headers["content-security-policy"]


def test_health_needs_no_session():
    assert TestClient(app).get("/api/health").json() == {"ok": True}


def test_session_middleware_is_https_only_exactly_in_production():
    from app.core.config import settings

    [session] = [m for m in app.user_middleware if m.cls is SessionMiddleware]
    assert session.kwargs["https_only"] is settings.production
