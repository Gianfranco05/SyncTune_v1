"""Reopening, confirming and discarding a pending review."""

import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.security import get_current_user_id, get_valid_access_token
from app.main import app
from app.models import SyncItemStatus, SyncStatus, User
from app.services import spotify_service, sync_service, youtube_service


def _make_user(db) -> int:
    user = User()
    db.add(user)
    db.flush()
    return user.id


def _video(n: int) -> dict:
    return {"video_id": f"yt{n}", "title": f"Song {n}", "channel_title": "Channel", "duration_ms": 1000}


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


def _confirm_body(track_id: str = "t1") -> dict:
    return {
        "track_id": track_id,
        "track_uri": f"spotify:track:{track_id}",
        "track_name": "Name",
        "track_artists": "Artist",
        "playlist_id": "p1",
        "playlist_name": "Gym",
    }


@pytest.fixture
def added(monkeypatch) -> list:
    """Fakes the Spotify writes and records what would have been added."""
    calls: list = []

    async def no_tracks(*args):
        return set()

    async def add(access_token, playlist_id, uris):
        calls.append(uris)

    monkeypatch.setattr(spotify_service, "get_playlist_track_ids", no_tracks)
    monkeypatch.setattr(spotify_service, "add_tracks_to_playlist", add)
    return calls


@pytest.fixture
def user_id(db) -> int:
    return _make_user(db)


@pytest.fixture
def client(db, user_id):
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user_id] = lambda: user_id
    app.dependency_overrides[get_valid_access_token] = lambda: "token"
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


class TestReopen:
    def test_returns_what_was_stored_at_preview_time(self, db, client, user_id):
        sync, item_ids = sync_service.create_pending_playlist_sync(
            db,
            user_id,
            "Gym Mix",
            [
                {"video": _video(0), "candidates": [_candidate("t0")]},
                {"video": _video(1), "candidates": []},
            ],
        )

        response = client.get(f"/api/sync/{sync.id}/review")

        assert response.status_code == 200
        body = response.json()
        assert body["source_name"] == "Gym Mix"
        assert body["needs_search"] is False
        assert [i["item_id"] for i in body["items"]] == item_ids
        assert body["items"][0]["video"] == _video(0)
        assert body["items"][0]["candidates"][0]["id"] == "t0"
        assert body["items"][1]["candidates"] == []

    def test_old_row_without_candidates_can_be_searched_again(self, db, client, user_id, monkeypatch):
        sync = sync_service.create_pending_sync(db, user_id, _video(0))
        searches = []

        async def fake_bulk(video_ids):
            return []  # e.g. the video is private by now

        async def fake_match(access_token, video, limit):
            searches.append((video["title"], limit))
            return [_candidate("t0")]

        monkeypatch.setattr(youtube_service, "fetch_videos_bulk", fake_bulk)
        monkeypatch.setattr(sync_service, "_match_candidates", fake_match)

        assert client.get(f"/api/sync/{sync.id}/review").json()["needs_search"] is True

        body = client.post(f"/api/sync/{sync.id}/rematch").json()
        assert body["needs_search"] is False
        assert body["items"][0]["candidates"][0]["id"] == "t0"

        # Stored: neither reopening nor asking again searches a second time.
        client.post(f"/api/sync/{sync.id}/rematch")
        assert client.get(f"/api/sync/{sync.id}/review").json()["needs_search"] is False
        assert searches == [("Song 0", 5)]


class TestOwnership:
    @pytest.mark.parametrize(
        "method,suffix,body",
        [
            ("get", "/review", None),
            ("post", "/rematch", None),
            ("post", "/discard", None),
            ("post", "/confirm", _confirm_body()),
            ("post", "/playlist/confirm", {"playlist_id": "p", "playlist_name": "n", "selections": []}),
        ],
    )
    def test_another_users_sync_is_a_404(self, db, client, added, method, suffix, body):
        other = sync_service.create_pending_sync(db, _make_user(db), _video(0), [_candidate("t0")])

        response = client.request(method, f"/api/sync/{other.id}{suffix}", json=body)

        assert response.status_code == 404
        assert other.status == SyncStatus.review
        assert added == []


class TestConfirmAndDiscard:
    def test_confirming_twice_imports_once(self, db, client, user_id, added):
        sync = sync_service.create_pending_sync(db, user_id, _video(0), [_candidate("t1")])

        assert client.post(f"/api/sync/{sync.id}/confirm", json=_confirm_body()).status_code == 200
        assert client.post(f"/api/sync/{sync.id}/confirm", json=_confirm_body()).status_code == 409
        assert client.get(f"/api/sync/{sync.id}/review").status_code == 409
        assert client.post(f"/api/sync/{sync.id}/discard").status_code == 409
        assert added == [["spotify:track:t1"]]

    def test_confirm_already_in_flight_is_rejected(self, db, client, user_id, added):
        sync = sync_service.create_pending_sync(db, user_id, _video(0), [_candidate("t1")])
        sync_service.confirming.add(sync.id)
        try:
            assert client.post(f"/api/sync/{sync.id}/confirm", json=_confirm_body()).status_code == 409
            assert client.post(f"/api/sync/{sync.id}/discard").status_code == 409
        finally:
            sync_service.confirming.discard(sync.id)
        assert added == []

    def test_discarded_review_cannot_be_confirmed(self, db, client, user_id, added):
        sync = sync_service.create_pending_sync(db, user_id, _video(0), [_candidate("t1")])

        response = client.post(f"/api/sync/{sync.id}/discard")

        assert response.status_code == 200
        assert response.json()["status"] == "cancelled"
        assert client.post(f"/api/sync/{sync.id}/confirm", json=_confirm_body()).status_code == 409
        assert added == []


class TestDraft:
    """Choices made while reviewing survive leaving the page."""

    @pytest.fixture
    def sync(self, db, user_id):
        items = [{"video": _video(n), "candidates": [_candidate(f"t{n}")]} for n in (1, 2, 3)]
        sync, _ = sync_service.create_pending_playlist_sync(db, user_id, "Mix", items)
        return sync

    def _drafts(self, client, sync) -> list:
        return [i["draft"] for i in client.get(f"/api/sync/{sync.id}/review").json()["items"]]

    def test_reopening_gives_back_what_was_chosen(self, client, sync):
        first, second, _ = sorted(i.id for i in sync.items)
        manual = {**_candidate("other"), "manual": True}
        response = client.put(
            f"/api/sync/{sync.id}/draft",
            json={"items": [{"item_id": first, "track": manual}, {"item_id": second, "track": None}]},
        )
        assert response.status_code == 200

        chosen, skipped, untouched = self._drafts(client, sync)
        assert (chosen["track"]["id"], chosen["track"]["manual"]) == ("other", True)
        assert skipped == {"track": None}
        assert untouched is None

    def test_items_of_another_review_are_ignored(self, db, client, user_id, sync):
        other = sync_service.create_pending_sync(db, user_id, _video(9), [_candidate("t9")])
        client.put(f"/api/sync/{sync.id}/draft", json={"items": [{"item_id": other.items[0].id, "track": None}]})
        assert self._drafts(client, other) == [None]

    def test_only_the_owner_and_only_while_pending(self, db, client, sync):
        foreign = sync_service.create_pending_sync(db, _make_user(db), _video(9), [])
        assert client.put(f"/api/sync/{foreign.id}/draft", json={"items": []}).status_code == 404
        client.post(f"/api/sync/{sync.id}/discard")
        assert client.put(f"/api/sync/{sync.id}/draft", json={"items": []}).status_code == 409


class TestNotFound:
    def _import(self, db, user_id, *songs):
        """songs: (video number, candidates, final status)"""
        items = [{"video": _video(n), "candidates": candidates} for n, candidates, _ in songs]
        sync, _ = sync_service.create_pending_playlist_sync(db, user_id, "Mix", items)
        for item, (_, _, status) in zip(sorted(sync.items, key=lambda i: i.id), songs):
            item.status = status
        sync.status = SyncStatus.completed
        db.commit()

    def _titles(self, client) -> list[str]:
        return [s["title"] for s in client.get("/api/sync/not-found").json()]

    def test_lists_only_songs_without_any_match(self, db, client, user_id):
        self._import(
            db,
            user_id,
            (1, [], SyncItemStatus.skipped),
            (2, [_candidate("t2")], SyncItemStatus.skipped),  # ignored by choice
            (3, None, SyncItemStatus.skipped),  # too old to know
            (4, [], SyncItemStatus.imported),  # found by hand
        )
        self._import(db, _make_user(db), (5, [], SyncItemStatus.skipped))
        assert self._titles(client) == ["Song 1"]

    def test_once_per_video_and_gone_once_imported(self, db, client, user_id):
        self._import(db, user_id, (1, [], SyncItemStatus.skipped), (2, [], SyncItemStatus.skipped))
        self._import(db, user_id, (1, [], SyncItemStatus.skipped), (2, [], SyncItemStatus.duplicate))
        assert self._titles(client) == ["Song 1"]

    def test_pending_reviews_do_not_count(self, db, client, user_id):
        sync_service.create_pending_sync(db, user_id, _video(1), [])
        assert self._titles(client) == []
