from pydantic import BaseModel, Field, model_validator


class PlaylistTrack(BaseModel):
    id: str
    uri: str
    name: str
    artists: str
    album: str
    album_image: str | None
    external_url: str
    duration_ms: int


class PlaylistCompareResponse(BaseModel):
    playlist_a_name: str
    playlist_b_name: str
    common: list[PlaylistTrack]
    only_a: list[PlaylistTrack]
    only_b: list[PlaylistTrack]


class DuplicateGroup(BaseModel):
    tracks: list[PlaylistTrack]


class PlaylistHealthResponse(BaseModel):
    playlist_name: str
    total_tracks: int
    duplicate_groups: list[DuplicateGroup]
    duplicate_track_count: int


class DuplicateVersion(PlaylistTrack):
    copies: int


class RemovableGroup(BaseModel):
    versions: list[DuplicateVersion]
    # Same title, artists and length: safe to preselect keeping just one.
    same_recording: bool


class DuplicatesResponse(BaseModel):
    playlist_name: str
    # False for playlists the user does not own; `groups` is then empty.
    can_modify: bool
    groups: list[RemovableGroup]


class ConfirmedVersion(BaseModel):
    uri: str
    # How many copies the confirmation showed.
    copies: int = Field(ge=1)
    keep: bool


class ConfirmedGroup(BaseModel):
    versions: list[ConfirmedVersion] = Field(min_length=1)

    @model_validator(mode="after")
    def _keeps_one(self):
        # A song is never removed altogether.
        if not any(v.keep for v in self.versions):
            raise ValueError("Cada grupo tiene que conservar al menos una versión.")
        return self


class RemoveDuplicatesRequest(BaseModel):
    groups: list[ConfirmedGroup] = Field(min_length=1)

    @model_validator(mode="after")
    def _no_repeated_uris(self):
        uris = [v.uri for g in self.groups for v in g.versions]
        if len(uris) != len(set(uris)):
            raise ValueError("Hay canciones repetidas en el pedido.")
        return self


class SkippedGroup(BaseModel):
    name: str
    reason: str


class RemoveDuplicatesResponse(BaseModel):
    playlist_name: str
    removed_count: int
    # Removed and could not be added back: the user has to add them again.
    needs_readd: list[PlaylistTrack]
    skipped: list[SkippedGroup]
    # Something failed and the rest was left as it was.
    stopped: bool


class MergePreviewRequest(BaseModel):
    source_playlist_ids: list[str]
    dedupe: bool = True


class MergePreviewResponse(BaseModel):
    tracks_to_add: int
    duplicates_removed: int
    sample: list[PlaylistTrack]


class MergeConfirmRequest(BaseModel):
    source_playlist_ids: list[str]
    dedupe: bool = True
    destination_playlist_id: str | None = None
    new_playlist_name: str | None = None


class MergeConfirmResponse(BaseModel):
    playlist_id: str
    playlist_name: str
    added_count: int
