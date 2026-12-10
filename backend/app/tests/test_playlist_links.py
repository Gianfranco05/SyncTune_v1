"""Linked playlists: bringing only what was added since last time."""

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.security import get_current_user_id, get_valid_access_token, get_valid_youtube_access_token
from app.main import app
from app.models import PlaylistLink, Sync, User
from app.services import spotify_service, sync_service, youtube_service


def _make_user(db) -> int:
    user = User()
    db.add(user)
    db.flush()
    return user.id


def _candidate(track_id: str) -> dict:
    return {
        "id": track_id,
        "uri": f"spotify:track:{track_id}",
        "name": "Name",
        "artists": "Artist",
        "album": "Album",
        "album_image": None,
        "external_url": "x",
        "duration_ms": 1000,
        "confidence": 95.0,
        "confidence_level": "alta",
    }


class World:
    """The faked YouTube playlist and Spotify account."""

    def __init__(self):
        self.videos = ["v1", "v2"]
        self.gone: set[str] = set()  # private/deleted videos
        self.youtube_exists = True
        self.playlists = [{"id": "p1", "name": "Gym"}]
        self.in_destination: set[str] = set()
        self.searched: list[str] = []
        self.added: list[str] = []


@pytest.fixture
def world(monkeypatch) -> World:
    world = World()

    async def title(playlist_id, token):
        if not world.youtube_exists:
            raise youtube_service.PlaylistNotFoundError(playlist_id)
        return "Mix"

    async def video_ids(playlist_id, token, max_items=200):
        return list(world.videos)

    async def bulk(ids):
        return [
            {"video_id": i, "title": i, "channel_title": "c", "duration_ms": 1000} for i in ids if i not in world.gone
        ]

    async def match(token, video, limit):
        world.searched.append(video["video_id"])
        return [] if video["video_id"].startswith("nf") else [_candidate(f"t-{video['video_id']}")]

    async def user_playlists(token):
        return world.playlists

    async def track_ids(token, playlist_id):
        return set(world.in_destination)

    async def add(token, playlist_id, uris):
        world.added.extend(uris)

    monkeypatch.setattr(youtube_service, "fetch_playlist_title", title)
    monkeypatch.setattr(youtube_service, "fetch_playlist_video_ids", video_ids)
    monkeypatch.setattr(youtube_service, "fetch_videos_bulk", bulk)
    monkeypatch.setattr(sync_service, "_match_candidates", match)
    monkeypatch.setattr(spotify_service, "get_user_playlists", user_playlists)
    monkeypatch.setattr(spotify_service, "get_playlist_track_ids", track_ids)
    monkeypatch.setattr(spotify_service, "add_tracks_to_playlist", add)
    return world


@pytest.fixture
def user_id(db) -> int:
    return _make_user(db)


@pytest.fixture
def client(db, user_id):
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user_id] = lambda: user_id
    app.dependency_overrides[get_valid_access_token] = lambda: "token"
    app.dependency_overrides[get_valid_youtube_access_token] = lambda: "yt-token"
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def _preview(client) -> dict:
    response = client.post("/api/sync/playlist/preview", json={"youtube_url": "https://youtube.com/playlist?list=PL1"})
    assert response.status_code == 200
    return response.json()


def _confirm(client, sync_id: int, skip: tuple[str, ...] = (), playlist_id: str = "p1"):
    review = client.get(f"/api/sync/{sync_id}/review").json()
    selections = []
    for item in review["items"]:
        video_id = item["video"]["video_id"]
        if video_id in skip or not item["candidates"]:
            selections.append({"item_id": item["item_id"], "skip": True})
        else:
            track = item["candidates"][0]
            selections.append({"item_id": item["item_id"], "track_id": track["id"], "track_uri": track["uri"]})
    response = client.post(
        f"/api/sync/{sync_id}/playlist/confirm",
        json={"playlist_id": playlist_id, "playlist_name": "Gym", "selections": selections},
    )
    assert response.status_code == 200


def _link_id(client) -> int:
    [link] = client.get("/api/links").json()
    return link["id"]


def _check(client) -> dict:
    response = client.post(f"/api/links/{_link_id(client)}/check")
    assert response.status_code == 200, response.json()
    return response.json()


def _import(client, **kwargs):
    _confirm(client, _preview(client)["sync_id"], **kwargs)


def _videos_of(client, sync_id: int) -> list[str]:
    return [i["video"]["video_id"] for i in client.get(f"/api/sync/{sync_id}/review").json()["items"]]


class TestLink:
    def test_confirming_a_playlist_import_creates_one_link(self, client, world):
        sync_id = _preview(client)["sync_id"]
        assert client.get("/api/links").json() == []

        _confirm(client, sync_id)
        _import(client)

        [link] = client.get("/api/links").json()
        assert (link["youtube_playlist_id"], link["youtube_name"]) == ("PL1", "Mix")
        assert (link["destination_playlist_id"], link["destination_name"]) == ("p1", "Gym")
        assert link["last_synced_at"]

    def test_removing_it_keeps_history_and_spotify(self, db, client, user_id, world):
        _import(client)
        added = list(world.added)

        assert client.delete(f"/api/links/{_link_id(client)}").status_code == 200

        assert client.get("/api/links").json() == []
        assert len(client.get("/api/sync/history").json()) == 1
        assert world.added == added

    @pytest.mark.parametrize("method,suffix", [("delete", ""), ("post", "/check")])
    def test_another_users_link_is_a_404(self, db, client, world, method, suffix):
        link = PlaylistLink(
            user_id=_make_user(db),
            youtube_playlist_id="PL1",
            youtube_name="Mix",
            destination_playlist_id="p1",
            destination_name="Gym",
        )
        db.add(link)
        db.commit()

        assert client.request(method, f"/api/links/{link.id}{suffix}").status_code == 404
        assert client.get("/api/links").json() == []
        assert db.get(PlaylistLink, link.id) is not None


class TestCheck:
    def test_analyzes_only_the_new_videos_and_writes_nothing(self, client, world):
        _import(client)
        world.videos += ["v3"]
        world.searched.clear()
        world.added.clear()

        result = _check(client)

        assert (result["new_count"], result["remaining_count"]) == (1, 0)
        assert world.searched == ["v3"]
        assert world.added == []
        review = client.get(f"/api/sync/{result['sync_id']}/review").json()
        assert review["from_playlist"] is True
        assert review["destination_playlist_id"] == "p1"

    def test_skipped_not_found_and_duplicates_do_not_come_back(self, client, world):
        world.videos = ["v1", "v2", "nf1"]
        world.in_destination = {"t-v1"}
        _import(client, skip=("v2",))
        world.searched.clear()
        world.videos.remove("v2")
        world.videos.append("v2")  # moved inside the YouTube playlist

        result = _check(client)

        assert result["sync_id"] is None
        assert result["new_count"] == 0
        assert world.searched == []

    def test_pending_review_is_not_analyzed_twice_and_discarding_frees_it(self, client, world):
        _import(client)
        world.videos += ["v3"]
        first = _check(client)
        world.searched.clear()

        again = _check(client)

        assert again["sync_id"] is None
        assert (again["pending_count"], again["pending_sync_id"]) == (1, first["sync_id"])
        assert world.searched == []

        client.post(f"/api/sync/{first['sync_id']}/discard")
        assert _videos_of(client, _check(client)["sync_id"]) == ["v3"]

    def test_pending_full_import_blocks_its_videos(self, client, world):
        _import(client)
        world.videos += ["v3"]
        full = _preview(client)

        result = _check(client)

        assert result["sync_id"] is None
        assert result["pending_sync_id"] == full["sync_id"]

    def test_undone_import_is_new_again(self, db, client, world):
        _import(client, skip=("v2",))
        sync = db.query(Sync).filter(Sync.source_playlist_id == "PL1").one()
        for item in sync.items:
            if item.status.value == "imported":
                item.removed_at = datetime.now(timezone.utc)
        sync.undone_at = datetime.now(timezone.utc)
        db.commit()

        assert _videos_of(client, _check(client)["sync_id"]) == ["v1"]

    def test_duplicate_removed_by_a_later_undo_is_new_again(self, db, client, world):
        _import(client)
        world.in_destination = {"t-v1", "t-v2"}
        _import(client)  # everything "already there"
        first = db.query(Sync).filter(Sync.source_playlist_id == "PL1").order_by(Sync.id).first()
        for item in first.items:
            item.removed_at = datetime(2999, 1, 1, tzinfo=timezone.utc)
        db.commit()

        assert _videos_of(client, _check(client)["sync_id"]) == ["v1", "v2"]

    def test_import_into_another_destination_does_not_count(self, db, client, user_id, world):
        _import(client)
        link = PlaylistLink(
            user_id=user_id,
            youtube_playlist_id="PL1",
            youtube_name="Mix",
            destination_playlist_id="p2",
            destination_name="Otra",
        )
        db.add(link)
        db.commit()
        world.playlists.append({"id": "p2", "name": "Otra"})

        assert client.post(f"/api/links/{link.id}/check").json()["new_count"] == 2

    def test_batches_of_50_and_unavailable_videos(self, client, world):
        _import(client)
        world.videos += [f"n{i}" for i in range(60)] + ["private"]
        world.gone = {"private"}

        first = _check(client)
        assert (first["new_count"], first["remaining_count"], first["unavailable_count"]) == (50, 10, 1)
        _confirm(client, first["sync_id"])

        second = _check(client)
        assert (second["new_count"], second["remaining_count"]) == (10, 0)

    def test_confirming_a_single_new_song_refreshes_the_link(self, db, client, world):
        _import(client)
        world.videos += ["v3"]
        sync_id = _check(client)["sync_id"]
        body = {
            "track_id": "t-v3",
            "track_uri": "spotify:track:t-v3",
            "track_name": "n",
            "track_artists": "a",
            "playlist_id": "p1",
            "playlist_name": "Gym 2",
        }

        assert client.post(f"/api/sync/{sync_id}/confirm", json=body).status_code == 200

        assert client.get("/api/links").json()[0]["destination_name"] == "Gym 2"
        assert _check(client)["sync_id"] is None

    def test_songs_removed_from_youtube_are_left_alone(self, client, world):
        _import(client)
        world.videos = []
        world.added.clear()

        result = _check(client)

        assert result == {
            "sync_id": None,
            "new_count": 0,
            "remaining_count": 0,
            "pending_count": 0,
            "pending_sync_id": None,
            "unavailable_count": 0,
        }
        assert world.added == []

    def test_youtube_playlist_gone(self, client, world):
        _import(client)
        world.youtube_exists = False

        response = client.post(f"/api/links/{_link_id(client)}/check")

        assert response.status_code == 404
        assert "YouTube" in response.json()["detail"]

    def test_destination_gone(self, client, world):
        _import(client)
        world.playlists = []
        world.searched.clear()

        response = client.post(f"/api/links/{_link_id(client)}/check")

        assert response.status_code == 409
        assert "Spotify" in response.json()["detail"]
        assert world.searched == []
