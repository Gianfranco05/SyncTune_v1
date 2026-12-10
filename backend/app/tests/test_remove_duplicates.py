"""Removing duplicates. Spotify is faked: a playlist is a list of raw items,
and removing a URI takes out every occurrence, as the real API does."""

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.security import get_valid_access_token
from app.main import app
from app.services import dedupe_service, spotify_service


def _uri(track_id: str) -> str:
    return f"spotify:track:{track_id}"


def _raw(track_id: str, name: str, duration: int = 200_000, **extra) -> dict:
    return {
        "id": track_id,
        "uri": _uri(track_id),
        "name": name,
        "artists": [{"name": "Artist"}],
        "album": {"name": "Album", "images": []},
        "external_urls": {"spotify": f"https://open.spotify.com/track/{track_id}"},
        "duration_ms": duration,
        **extra,
    }


def _http_error(status: int) -> httpx.HTTPStatusError:
    request = httpx.Request("POST", "https://example.test")
    return httpx.HTTPStatusError("boom", request=request, response=httpx.Response(status, request=request))


class FakePlaylist:
    def __init__(self):
        # None is a local file: it takes a position but is never listed.
        self.items: list[dict | None] = []
        self.owner = "me"
        self.calls: list[tuple] = []
        self.add_failures = 0
        self.remove_error: Exception | None = None

    def uris(self) -> list[str | None]:
        return [t and t["uri"] for t in self.items]


@pytest.fixture
def playlist(monkeypatch) -> FakePlaylist:
    fake = FakePlaylist()

    async def me(token):
        return {"id": "me"}

    async def owner(token, playlist_id):
        return fake.owner

    async def info(token, playlist_id):
        return {"id": playlist_id, "name": "Gym"}

    async def entries(token, playlist_id):
        return [
            {"uri": t["uri"], "added_at": None, "position": i, "track": t}
            for i, t in enumerate(fake.items)
            if t is not None
        ]

    async def remove(token, playlist_id, uris, on_batch_removed=None):
        fake.calls.append(("remove", list(uris)))
        if isinstance(fake.remove_error, httpx.TransportError):
            fake.items = [t for t in fake.items if not t or t["uri"] not in uris]
        if fake.remove_error:
            raise fake.remove_error
        fake.items = [t for t in fake.items if not t or t["uri"] not in uris]
        if on_batch_removed:
            on_batch_removed(list(uris))

    removed_tracks: dict[str, dict] = {}

    async def insert(token, playlist_id, uri, position):
        fake.calls.append(("add", uri, position))
        if fake.add_failures:
            fake.add_failures -= 1
            raise _http_error(500)
        fake.items.insert(len(fake.items) if position is None else position, removed_tracks[uri])

    async def remember_then_remove(token, playlist_id, uris, on_batch_removed=None):
        removed_tracks.update({t["uri"]: t for t in fake.items if t})
        await remove(token, playlist_id, uris, on_batch_removed)

    async def no_sleep(seconds):
        pass

    monkeypatch.setattr(spotify_service, "get_current_user", me)
    monkeypatch.setattr(spotify_service, "get_playlist_owner_id", owner)
    monkeypatch.setattr(spotify_service, "get_playlist", info)
    monkeypatch.setattr(spotify_service, "get_playlist_entries", entries)
    monkeypatch.setattr(spotify_service, "remove_tracks_from_playlist", remember_then_remove)
    monkeypatch.setattr(spotify_service, "insert_track_in_playlist", insert)
    monkeypatch.setattr(dedupe_service, "_sleep", no_sleep)
    return fake


@pytest.fixture
def client():
    app.dependency_overrides[get_valid_access_token] = lambda: "token"
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def _remove(client, *groups):
    body = {"groups": [{"versions": [{"uri": _uri(i), "copies": c, "keep": k} for i, c, k in g]} for g in groups]}
    return client.post("/api/playlists/p1/duplicates/remove", json=body)


A, B, C = _raw("a", "Alpha Song"), _raw("b", "Bravo Tune"), _raw("c", "Charlie")


class TestListing:
    def test_lists_versions_with_copies_and_leaves_unavailable_ones_out(self, client, playlist):
        live = _raw("a2", "Alpha Song", duration=260_000)
        gone = _raw("x", "Bravo Tune", is_playable=False)
        playlist.items = [A, None, live, A, B, gone]

        body = client.get("/api/playlists/p1/duplicates").json()

        (group,) = body["groups"]
        assert [(v["id"], v["copies"]) for v in group["versions"]] == [("a", 2), ("a2", 1)]
        assert group["same_recording"] is False

    def test_nothing_is_offered_for_someone_elses_playlist(self, client, playlist):
        playlist.owner = "other"
        playlist.items = [A, A]

        body = client.get("/api/playlists/p1/duplicates").json()

        assert body["can_modify"] is False and body["groups"] == []
        assert _remove(client, [("a", 2, True)]).status_code == 403
        assert playlist.calls == []


class TestRemoving:
    def test_leaves_one_copy_where_the_first_was(self, client, playlist):
        playlist.items = [None, B, A, C, A, B, A]

        body = _remove(client, [("a", 3, True)], [("b", 2, True)]).json()

        assert playlist.uris() == [None, _uri("b"), _uri("a"), _uri("c")]
        assert body["removed_count"] == 3 and not body["stopped"] and body["needs_readd"] == []
        # One song out at a time: removed, put back, then the next.
        assert [c[0] for c in playlist.calls] == ["remove", "add", "remove", "add"]

    def test_removes_the_other_version_the_user_chose(self, client, playlist):
        playlist.items = [A, _raw("a2", "Alpha Song"), C]

        body = _remove(client, [("a", 1, False), ("a2", 1, True)]).json()

        assert playlist.uris() == [_uri("a2"), _uri("c")]
        assert body["removed_count"] == 1

    def test_skips_a_group_that_changed_since_it_was_shown(self, client, playlist):
        playlist.items = [A, A, A, B, B]

        body = _remove(client, [("a", 2, True)], [("b", 2, True)]).json()

        assert playlist.uris() == [_uri("a")] * 3 + [_uri("b")]
        assert body["skipped"] == [{"name": "Alpha Song", "reason": dedupe_service.SKIPPED_CHANGED}]

    def test_does_not_remove_a_version_when_the_kept_one_is_gone(self, client, playlist):
        playlist.items = [A]

        body = _remove(client, [("a", 1, False), ("a2", 1, True)]).json()

        assert playlist.calls == [] and body["removed_count"] == 0

    def test_refuses_to_remove_songs_that_are_not_the_same(self, client, playlist):
        playlist.items = [A, C]

        _remove(client, [("a", 1, True), ("c", 1, False)])

        assert playlist.calls == []

    def test_every_group_must_keep_a_version(self, client, playlist):
        playlist.items = [A, A]

        assert _remove(client, [("a", 2, False)]).status_code == 422
        assert playlist.calls == []


class TestFailures:
    def test_retries_the_add_and_appends_as_a_last_resort(self, client, playlist):
        playlist.items = [A, C, A]
        playlist.add_failures = 2

        body = _remove(client, [("a", 2, True)]).json()

        assert [c[2] for c in playlist.calls if c[0] == "add"] == [0, 0, None]
        assert playlist.uris() == [_uri("c"), _uri("a")]
        assert body["needs_readd"] == []

    def test_reports_a_song_it_could_not_put_back_and_stops(self, client, playlist):
        playlist.items = [A, A, B, B, C, _raw("c2", "Charlie")]
        playlist.add_failures = 3

        body = _remove(client, [("a", 2, True)], [("b", 2, True)], [("c", 1, True), ("c2", 1, False)]).json()

        assert body["stopped"]
        assert [(t["name"], t["external_url"]) for t in body["needs_readd"]] == [
            ("Alpha Song", "https://open.spotify.com/track/a")
        ]
        # Nothing else was touched.
        assert playlist.uris() == [_uri("b"), _uri("b"), _uri("c"), _uri("c2")]

    def test_a_lost_response_on_removal_still_puts_the_song_back(self, client, playlist):
        playlist.items = [A, A]
        playlist.remove_error = httpx.ReadTimeout("timeout")

        body = _remove(client, [("a", 2, True)]).json()

        assert body["stopped"] and body["needs_readd"] == []
        assert playlist.uris() == [_uri("a")]

    def test_a_rejected_removal_changes_nothing(self, client, playlist):
        playlist.items = [A, A]
        playlist.remove_error = _http_error(403)

        body = _remove(client, [("a", 2, True)]).json()

        assert body["stopped"] and body["removed_count"] == 0
        assert [c[0] for c in playlist.calls] == ["remove"]


@pytest.mark.anyio
async def test_insert_sends_the_position(monkeypatch):
    sent = []

    async def send(client, method, url, **kwargs):
        sent.append((method, url, kwargs["json"]))
        return httpx.Response(201, request=httpx.Request(method, url))

    monkeypatch.setattr(spotify_service, "_send", send)

    await spotify_service.insert_track_in_playlist("token", "p1", _uri("a"), 0)
    await spotify_service.insert_track_in_playlist("token", "p1", _uri("a"), None)

    url = f"{spotify_service.API_BASE}/playlists/p1/items"
    assert sent == [
        ("POST", url, {"uris": [_uri("a")], "position": 0}),
        ("POST", url, {"uris": [_uri("a")]}),
    ]


@pytest.mark.anyio
async def test_entry_positions_count_skipped_items(monkeypatch):
    items = [{"track": None}, {"track": {"id": None}}, {"added_at": None, "track": _raw("a", "Alpha")}]

    async def send(client, method, url, **kwargs):
        return httpx.Response(200, json={"items": items, "next": None}, request=httpx.Request(method, url))

    monkeypatch.setattr(spotify_service, "_send", send)

    (entry,) = await spotify_service.get_playlist_entries("token", "p1")

    assert entry["position"] == 2
