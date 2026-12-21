"""Login redirects and token renewal, with the providers faked."""

from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core import security
from app.core.config import settings
from app.core.crypto import encrypt
from app.core.database import get_db
from app.main import app
from app.models import Connection, Provider
from app.services import spotify_service, youtube_service


def _status_error(code: int) -> httpx.HTTPStatusError:
    request = httpx.Request("POST", "https://example.test/token")
    return httpx.HTTPStatusError("x", request=request, response=httpx.Response(code, request=request))


async def _renew_failing_with(monkeypatch, provider: Provider, error: Exception) -> HTTPException:
    async def refresh(token):
        raise error

    monkeypatch.setitem(security._REFRESH_FUNCS, provider, refresh)
    connection = Connection(
        user_id=1,
        provider=provider,
        access_token=encrypt("a"),
        refresh_token=encrypt("r"),
        expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
    )
    dependency = security._access_token_dependency(lambda: connection)
    with pytest.raises(HTTPException) as raised:
        await dependency(connection=connection, db=None)
    return raised.value


@pytest.mark.anyio
class TestTokenRenewal:
    @pytest.mark.parametrize("code", [400, 401])
    async def test_asks_to_reconnect_when_the_permission_was_rejected(self, monkeypatch, code):
        error = await _renew_failing_with(monkeypatch, Provider.youtube, _status_error(code))
        assert error.status_code == 401
        assert "Reconectá" in error.detail

    @pytest.mark.parametrize("failure", [_status_error(429), _status_error(503), httpx.ConnectTimeout("x")])
    async def test_a_passing_failure_does_not_ask_to_reconnect(self, monkeypatch, failure):
        error = await _renew_failing_with(monkeypatch, Provider.spotify, failure)
        assert error.status_code == 503
        assert "Reconectá" not in error.detail


def _error_code(response, param: str) -> str:
    assert response.status_code == 307
    assert response.headers["location"].startswith(settings.frontend_origin)
    return parse_qs(urlparse(response.headers["location"]).query)[param][0]


class TestOauthErrors:
    @pytest.mark.parametrize("provider", ["spotify", "youtube"])
    @pytest.mark.parametrize(
        "sent,expected", [("access_denied", "access_denied"), ("x%26next%3Devil", "oauth_failed")]
    )
    def test_only_known_codes_reach_the_redirect(self, provider, sent, expected):
        response = TestClient(app).get(f"/api/{provider}/callback?error={sent}", follow_redirects=False)
        assert _error_code(response, f"{provider}_error") == expected
        assert "evil" not in response.headers["location"]


class TestAllowedAccounts:
    @pytest.fixture
    def login(self, db, monkeypatch):
        async def tokens(code):
            return {"access_token": "a", "refresh_token": "r", "expires_in": 3600}

        async def profile(token):
            return {"id": "test-ana", "display_name": "Ana"}

        monkeypatch.setattr(spotify_service, "exchange_code_for_tokens", tokens)
        monkeypatch.setattr(spotify_service, "get_current_user", profile)
        monkeypatch.setattr(db, "commit", db.flush)
        app.dependency_overrides[get_db] = lambda: db

        def _login(allowed: str):
            monkeypatch.setattr(settings, "allowed_spotify_ids", allowed)
            client = TestClient(app, base_url="https://testserver")
            start = client.get("/api/spotify/login", follow_redirects=False)
            state = parse_qs(urlparse(start.headers["location"]).query)["state"][0]
            response = client.get(f"/api/spotify/callback?code=c&state={state}", follow_redirects=False)
            return client, response

        yield _login
        app.dependency_overrides.clear()

    @pytest.mark.parametrize("allowed", ["", "test-ana,other"])
    def test_lets_in(self, login, allowed):
        client, response = login(allowed)
        assert response.headers["location"] == settings.frontend_origin
        assert client.get("/api/spotify/me").json()["authenticated"] is True

    def test_turns_away_an_account_not_on_the_list(self, login):
        client, response = login("other")
        assert _error_code(response, "spotify_error") == "not_allowed"
        assert client.get("/api/spotify/me").json()["authenticated"] is False


def test_an_unreachable_provider_gives_a_plain_message(monkeypatch):
    async def timeout(*args):
        raise httpx.ReadTimeout("x")

    app.dependency_overrides[security.get_valid_access_token] = lambda: "token"
    monkeypatch.setattr(spotify_service, "get_user_playlists", timeout)
    try:
        response = TestClient(app).get("/api/spotify/playlists")
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 502
    assert "No pudimos comunicarnos" in response.json()["detail"]


@pytest.mark.parametrize(
    "body,reconnect",
    [
        ({"error": {"errors": [{"reason": "quotaExceeded"}]}}, False),
        ({"error": {"errors": [{"reason": "forbidden"}]}}, True),
        ({"error": {"status": 403}}, True),
        ([], True),
    ],
)
def test_running_out_of_youtube_quota_does_not_ask_to_reconnect(monkeypatch, body, reconnect):
    async def forbidden(*args):
        request = httpx.Request("GET", "https://example.test")
        raise httpx.HTTPStatusError("x", request=request, response=httpx.Response(403, json=body, request=request))

    app.dependency_overrides[security.get_valid_youtube_access_token] = lambda: "token"
    monkeypatch.setattr(youtube_service, "fetch_my_playlists", forbidden)
    try:
        detail = TestClient(app).get("/api/youtube/playlists").json()["detail"]
    finally:
        app.dependency_overrides.clear()
    assert ("Reconectá" in detail) is reconnect
