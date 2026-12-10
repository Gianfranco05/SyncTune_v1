"""429 handling in spotify_service (fake Spotify, fake sleep) and the error
the API returns once retries are exhausted."""

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.errors import SpotifyRateLimitError
from app.core.security import get_valid_access_token
from app.main import app
from app.services import spotify_service

_RealAsyncClient = httpx.AsyncClient


@pytest.fixture
def sleeps(monkeypatch) -> list[float]:
    waits: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr(spotify_service, "_sleep", fake_sleep)
    return waits


def _fake_spotify(monkeypatch, responses: list[httpx.Response]) -> list[httpx.Request]:
    """Answers with `responses` in order, repeating the last one."""
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        template = responses[min(len(requests), len(responses)) - 1]
        return httpx.Response(template.status_code, headers=template.headers, content=template.content)

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kwargs: _RealAsyncClient(transport=httpx.MockTransport(handler), **kwargs),
    )
    return requests


def _limited(retry_after: str | None = None) -> httpx.Response:
    headers = {} if retry_after is None else {"Retry-After": retry_after}
    return httpx.Response(429, headers=headers)


_PLAYLISTS = httpx.Response(200, json={"items": [{"id": "p1", "name": "First"}], "next": None})


@pytest.mark.anyio
class TestRetry:
    async def test_waits_what_retry_after_says_and_succeeds(self, monkeypatch, sleeps):
        requests = _fake_spotify(monkeypatch, [_limited("3"), _limited("5"), _PLAYLISTS])

        playlists = await spotify_service.get_user_playlists("token")

        assert [p["id"] for p in playlists] == ["p1"]
        assert len(requests) == 3
        assert sleeps == [3, 5]

    @pytest.mark.parametrize("header", [None, "soon", "-5"])
    async def test_missing_or_unreadable_header_uses_the_default_wait(self, monkeypatch, sleeps, header):
        _fake_spotify(monkeypatch, [_limited(header), _PLAYLISTS])

        await spotify_service.get_user_playlists("token")

        assert sleeps == [spotify_service._DEFAULT_RETRY_WAIT_SECONDS]

    async def test_gives_up_after_the_maximum_attempts(self, monkeypatch, sleeps):
        requests = _fake_spotify(monkeypatch, [_limited("2")])

        with pytest.raises(SpotifyRateLimitError) as exc_info:
            await spotify_service.search_tracks("token", "x")

        assert exc_info.value.retry_after == 2
        assert len(requests) == 3
        assert sleeps == [2, 2]

    async def test_a_very_large_retry_after_fails_without_waiting(self, monkeypatch, sleeps):
        requests = _fake_spotify(monkeypatch, [_limited("3600")])

        with pytest.raises(SpotifyRateLimitError):
            await spotify_service.get_user_playlists("token")

        assert len(requests) == 1
        assert sleeps == []

    async def test_a_rate_limited_write_is_resent_with_the_same_body(self, monkeypatch, sleeps):
        requests = _fake_spotify(monkeypatch, [_limited("1"), httpx.Response(201, json={})])

        await spotify_service.add_tracks_to_playlist("token", "pl", ["spotify:track:a"])

        assert [r.method for r in requests] == ["POST", "POST"]
        assert requests[0].content == requests[1].content

    async def test_only_the_rejected_batch_is_resent(self, monkeypatch, sleeps):
        ok = httpx.Response(201, json={})
        requests = _fake_spotify(monkeypatch, [ok, _limited("1"), ok])
        uris = [f"spotify:track:{i}" for i in range(150)]

        await spotify_service.add_tracks_to_playlist("token", "pl", uris)

        assert len(requests) == 3
        assert requests[0].content != requests[1].content
        assert requests[1].content == requests[2].content

    @pytest.mark.parametrize("status", [500, 502, 503])
    async def test_other_errors_on_writes_are_not_retried(self, monkeypatch, sleeps, status):
        requests = _fake_spotify(monkeypatch, [httpx.Response(status)])

        with pytest.raises(httpx.HTTPStatusError):
            await spotify_service.create_playlist("token", "New")

        assert len(requests) == 1
        assert sleeps == []


class TestApiError:
    @pytest.fixture
    def client(self):
        app.dependency_overrides[get_valid_access_token] = lambda: "token"
        try:
            yield TestClient(app)
        finally:
            app.dependency_overrides.clear()

    def test_exhausted_retries_return_a_429_in_spanish(self, monkeypatch, sleeps, client):
        _fake_spotify(monkeypatch, [_limited("2")])

        response = client.get("/api/spotify/playlists")

        assert response.status_code == 429
        assert response.headers["Retry-After"] == "2"
        assert response.json() == {
            "detail": "Spotify está limitando las solicitudes por ahora. Esperá un momento y probá de nuevo."
        }

    def test_a_long_wait_is_told_to_the_user(self, monkeypatch, sleeps, client):
        _fake_spotify(monkeypatch, [_limited("600")])

        response = client.get("/api/spotify/playlists")

        assert response.status_code == 429
        assert "en unos 10 minutos" in response.json()["detail"]
