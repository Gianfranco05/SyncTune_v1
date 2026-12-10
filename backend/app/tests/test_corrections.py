"""Remembering the track a user chose over the app's suggestion."""

import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.security import get_current_user_id, get_valid_access_token, get_valid_youtube_access_token
from app.main import app
from app.models import TrackCorrection, User
from app.services import spotify_service, sync_service

URL = "https://youtu.be/xxxxxxxxxxx"


def _make_user(db) -> int:
    user = User()
    db.add(user)
    db.flush()
    return user.id


def _video(n: int = 0) -> dict:
    return {"video_id": f"yt{n}", "title": f"Song {n}", "channel_title": "Channel", "duration_ms": 1000}


def _candidate(track_id: str, confidence: float = 95.0) -> dict:
    return {
        "id": track_id,
        "uri": f"spotify:track:{track_id}",
        "name": f"Name {track_id}",
        "artists": "Artist",
        "album": "Album",
        "album_image": None,
        "external_url": "x",
        "duration_ms": 1000,
        "confidence": confidence,
        "confidence_level": "alta",
    }


def _choice(track_id: str) -> dict:
    return {
        "track_id": track_id,
        "track_uri": f"spotify:track:{track_id}",
        "track_name": f"Name {track_id}",
        "track_artists": "Artist",
    }


@pytest.fixture(autouse=True)
def fake_externals(monkeypatch):
    """Every video matches t1 (best) and t2."""

    async def analyze_video(access_token, url):
        return {"video": _video(), "candidates": [_candidate("t1"), _candidate("t2", 60.0)]}

    async def analyze_playlist(*args, **kwargs):
        items = [{"video": _video(n), "candidates": [_candidate("t1"), _candidate("t2", 60.0)]} for n in (0, 1)]
        return {"playlist_id": "PL1", "title": "Mix", "total_video_count": 2, "offset": 0, "next_offset": None, "items": items}

    async def no_tracks(*args):
        return set()

    async def add(*args):
        return None

    monkeypatch.setattr(sync_service, "analyze_youtube_video", analyze_video)
    monkeypatch.setattr(sync_service, "analyze_youtube_playlist", analyze_playlist)
    monkeypatch.setattr(spotify_service, "get_playlist_track_ids", no_tracks)
    monkeypatch.setattr(spotify_service, "add_tracks_to_playlist", add)


@pytest.fixture
def user(db) -> dict:
    return {"id": _make_user(db)}


@pytest.fixture
def client(db, user):
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user_id] = lambda: user["id"]
    app.dependency_overrides[get_valid_access_token] = lambda: "token"
    app.dependency_overrides[get_valid_youtube_access_token] = lambda: "token"
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


def _preview(client) -> dict:
    return client.post("/api/sync/preview", json={"youtube_url": URL}).json()


def _confirm(client, sync_id: int, track_id: str) -> None:
    body = {**_choice(track_id), "playlist_id": "p1", "playlist_name": "Gym"}
    assert client.post(f"/api/sync/{sync_id}/confirm", json=body).status_code == 200


def _choose(client, track_id: str) -> None:
    _confirm(client, _preview(client)["sync_id"], track_id)


def _offered(client) -> list[tuple[str, bool]]:
    return [(c["id"], c["remembered"]) for c in _preview(client)["candidates"]]


def test_confirming_the_suggestion_remembers_nothing(db, client):
    _choose(client, "t1")

    assert db.query(TrackCorrection).count() == 0


def test_correction_is_offered_first_and_a_later_choice_overwrites_it(db, client):
    _choose(client, "t2")
    assert _offered(client) == [("t2", True), ("t1", False)]

    # Keeping it changes nothing; going back to the algorithm's top overwrites.
    _choose(client, "t2")
    assert _offered(client) == [("t2", True), ("t1", False)]
    _choose(client, "t1")
    assert _offered(client) == [("t1", True), ("t2", False)]
    assert db.query(TrackCorrection).count() == 1


def test_track_the_search_never_finds_is_offered_without_a_score(client):
    _choose(client, "manual")

    first = _preview(client)["candidates"][0]

    assert (first["id"], first["remembered"], first["confidence"]) == ("manual", True, 0.0)
    assert first["name"] == "Name manual"


def test_corrections_are_per_user(db, client, user):
    _choose(client, "t2")

    user["id"] = _make_user(db)

    assert _offered(client) == [("t1", False), ("t2", False)]


def test_playlist_remembers_corrections_and_ignores_skips(db, client):
    def preview() -> dict:
        return client.post("/api/sync/playlist/preview", json={"youtube_url": URL}).json()

    def confirm(batch: dict, *selections: dict) -> None:
        body = {
            "playlist_id": "p1",
            "playlist_name": "Gym",
            "selections": [{"item_id": i["item_id"], **s} for i, s in zip(batch["items"], selections)],
        }
        assert client.post(f"/api/sync/{batch['sync_id']}/playlist/confirm", json=body).status_code == 200

    def offered() -> list[str]:
        return [i["candidates"][0]["id"] for i in preview()["items"]]

    confirm(preview(), _choice("t2"), {"skip": True})
    assert offered() == ["t2", "t1"]
    assert db.query(TrackCorrection).count() == 1

    confirm(preview(), {"skip": True}, {"skip": True})
    assert offered() == ["t2", "t1"]


def test_reopened_review_offers_a_later_correction(client):
    old = _preview(client)["sync_id"]
    _choose(client, "t2")

    candidates = client.get(f"/api/sync/{old}/review").json()["items"][0]["candidates"]
    assert (candidates[0]["id"], candidates[0]["remembered"]) == ("t2", True)

    rematched = client.post(f"/api/sync/{old}/rematch").json()["items"][0]["candidates"]
    assert [c["id"] for c in rematched] == ["t2", "t1"]

    # Choosing the other one from the reopened review overwrites.
    _confirm(client, old, "t1")
    assert _offered(client)[0] == ("t1", True)


def test_failed_confirm_remembers_nothing(db, client, monkeypatch):
    async def boom(*args):
        raise RuntimeError("spotify down")

    monkeypatch.setattr(spotify_service, "add_tracks_to_playlist", boom)
    sync_id = _preview(client)["sync_id"]

    with pytest.raises(RuntimeError):
        _confirm(client, sync_id, "t2")

    assert db.query(TrackCorrection).count() == 0
