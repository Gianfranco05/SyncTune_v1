"""Undoing a confirmed import. Spotify is faked: a playlist is a list of entries."""

from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.security import get_current_user_id, get_valid_access_token
from app.main import app
from app.models import Sync, SyncItem, SyncItemStatus, SyncStatus, User
from app.services import analytics_service, spotify_service


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _stamp(when: datetime) -> str:
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def _uri(track_id: str) -> str:
    return f"spotify:track:{track_id}"


@pytest.fixture
def user_id(db) -> int:
    user = User()
    db.add(user)
    db.flush()
    return user.id


@pytest.fixture
def client(db, user_id):
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user_id] = lambda: user_id
    app.dependency_overrides[get_valid_access_token] = lambda: "token"
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


class FakePlaylist:
    def __init__(self):
        self.entries: list[dict] = []
        self.removed: list[list[str]] = []
        self.fail_on_batch: int | None = None

    def add(self, track_id: str, when: datetime | None = None):
        self.entries.append({"uri": _uri(track_id), "added_at": _stamp(when or _now() - timedelta(hours=1))})


@pytest.fixture
def playlist(monkeypatch) -> FakePlaylist:
    fake = FakePlaylist()

    async def entries(token, playlist_id):
        return list(fake.entries)

    async def info(token, playlist_id):
        return {"id": playlist_id, "name": "Gym"}

    async def remove(token, playlist_id, uris, on_batch_removed=None):
        for i in range(0, len(uris), 100):
            batch = uris[i : i + 100]
            if len(fake.removed) + 1 == fake.fail_on_batch:
                fake.fail_on_batch = None
                request = httpx.Request("DELETE", "https://example.test")
                raise httpx.HTTPStatusError("boom", request=request, response=httpx.Response(500, request=request))
            fake.removed.append(batch)
            fake.entries = [e for e in fake.entries if e["uri"] not in batch]
            on_batch_removed(batch)

    monkeypatch.setattr(spotify_service, "get_playlist_entries", entries)
    monkeypatch.setattr(spotify_service, "get_playlist", info)
    monkeypatch.setattr(spotify_service, "remove_tracks_from_playlist", remove)
    return fake


def _make_sync(db, user_id, imported, duplicates=(), playlist_id="p1", ago=timedelta(minutes=30)) -> Sync:
    sync = Sync(
        user_id=user_id,
        source="youtube",
        destination="spotify",
        source_name="Mix",
        destination_name="Gym",
        destination_playlist_id=playlist_id,
        status=SyncStatus.completed,
        completed_at=_now() - ago,
    )
    for status, ids in ((SyncItemStatus.imported, imported), (SyncItemStatus.duplicate, duplicates)):
        for track_id in ids:
            sync.items.append(
                SyncItem(source_id=track_id, source_title=track_id, destination_id=track_id, status=status)
            )
    db.add(sync)
    db.commit()
    return sync


def _undo(client, sync_id):
    preview = client.get(f"/api/sync/{sync_id}/undo").json()
    ids = [s["item_id"] for s in preview["removable"]]
    return client.post(f"/api/sync/{sync_id}/undo", json={"item_ids": ids})


class TestUndo:
    def test_removes_only_what_the_import_added(self, db, client, user_id, playlist):
        playlist.add("old")
        playlist.add("new")
        sync = _make_sync(db, user_id, ["new"], duplicates=["old"])

        preview = client.get(f"/api/sync/{sync.id}/undo").json()
        assert preview["playlist_name"] == "Gym"
        assert [s["title"] for s in preview["removable"]] == ["new"]

        body = _undo(client, sync.id).json()

        assert playlist.removed == [[_uri("new")]]
        assert body["removed_count"] == 1
        assert body["sync"]["undone_at"] and not body["sync"]["can_undo"]
        stats = analytics_service.get_dashboard_stats(db, user_id)
        assert (stats["songs_synced"], stats["playlists_touched"]) == (0, 0)

    def test_cannot_be_undone_twice(self, db, client, user_id, playlist):
        playlist.add("a")
        sync = _make_sync(db, user_id, ["a"])
        _undo(client, sync.id)

        again = client.post(f"/api/sync/{sync.id}/undo", json={"item_ids": [sync.items[0].id]})

        assert again.status_code == 409
        assert len(playlist.removed) == 1

    def test_keeps_songs_that_may_not_be_this_imports_copy(self, db, client, user_id, playlist):
        playlist.add("repeated")
        playlist.add("repeated", _now())
        playlist.add("readded", _now())
        playlist.add("later")
        playlist.entries.append({"uri": _uri("undated"), "added_at": None})
        sync = _make_sync(db, user_id, ["repeated", "readded", "later", "undated"])
        _make_sync(db, user_id, ["later"], ago=timedelta(minutes=1))

        preview = client.get(f"/api/sync/{sync.id}/undo").json()

        assert preview["removable"] == []
        assert [s["title"] for s in preview["kept"]] == ["repeated", "readded", "later", "undated"]
        body = _undo(client, sync.id).json()
        # Nothing could be removed, so it is not recorded as undone.
        assert playlist.removed == [] and body["sync"]["undone_at"] is None

    def test_an_earlier_import_does_not_protect_a_song(self, db, client, user_id, playlist):
        playlist.add("a")
        _make_sync(db, user_id, ["a"], ago=timedelta(minutes=50))
        sync = _make_sync(db, user_id, ["a"])

        assert _undo(client, sync.id).json()["removed_count"] == 1

    def test_removes_nothing_the_user_did_not_confirm(self, db, client, user_id, playlist):
        playlist.add("a")
        playlist.add("b")
        sync = _make_sync(db, user_id, ["a", "b"])

        client.post(f"/api/sync/{sync.id}/undo", json={"item_ids": [sync.items[0].id]})

        assert playlist.removed == [[_uri("a")]]

    def test_a_failed_batch_can_be_retried(self, db, client, user_id, playlist):
        ids = [f"t{n}" for n in range(150)]
        for track_id in ids:
            playlist.add(track_id)
        sync = _make_sync(db, user_id, ids)
        playlist.fail_on_batch = 2

        assert _undo(client, sync.id).status_code == 502
        db.refresh(sync)
        assert sync.undone_at is None and sync.can_undo
        assert analytics_service.get_dashboard_stats(db, user_id)["songs_synced"] == 50

        assert _undo(client, sync.id).json()["removed_count"] == 50
        assert [len(b) for b in playlist.removed] == [100, 50]
        assert playlist.entries == []

    def test_songs_already_gone_still_close_the_undo(self, db, client, user_id, playlist):
        sync = _make_sync(db, user_id, ["a"])

        body = _undo(client, sync.id).json()

        assert playlist.removed == [] and body["sync"]["undone_at"]

    def test_imports_without_a_stored_playlist_are_refused(self, db, client, user_id, playlist):
        sync = _make_sync(db, user_id, ["a"], playlist_id=None)

        assert not sync.can_undo
        assert client.get(f"/api/sync/{sync.id}/undo").status_code == 409

    def test_another_users_sync_is_not_found(self, db, client, playlist):
        other = User()
        db.add(other)
        db.flush()
        sync = _make_sync(db, other.id, ["a"])

        assert client.get(f"/api/sync/{sync.id}/undo").status_code == 404
        assert client.post(f"/api/sync/{sync.id}/undo", json={"item_ids": []}).status_code == 404
        assert playlist.removed == []


@pytest.mark.anyio
async def test_remove_tracks_sends_batches_of_100_with_the_items_body(monkeypatch):
    sent = []

    async def send(client, method, url, **kwargs):
        sent.append((method, url, kwargs["json"]))
        return httpx.Response(200, request=httpx.Request(method, url))

    monkeypatch.setattr(spotify_service, "_send", send)
    uris = [_uri(str(n)) for n in range(101)]

    await spotify_service.remove_tracks_from_playlist("token", "p1", uris + uris[:1])

    assert [len(body["items"]) for _, _, body in sent] == [100, 1]
    assert sent[1] == ("DELETE", f"{spotify_service.API_BASE}/playlists/p1/items", {"items": [{"uri": uris[100]}]})
