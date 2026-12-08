import re
from difflib import SequenceMatcher

# spec §17: confidence thresholds. Kept as module constants — there's no
# settings UI yet (that's FASE 12) so this is the one place to tune them.
CONFIDENCE_HIGH = 90.0
CONFIDENCE_MEDIUM = 70.0

# spec §19: best-effort version tags, checked against both the YouTube title
# and the Spotify candidate's track/album name. Whole words only, so "Alive"
# or "Oliver" aren't read as live versions.
_VERSION_PATTERNS: dict[str, re.Pattern[str]] = {
    version: re.compile(rf"\b(?:{words})\b", re.IGNORECASE)
    for version, words in {
        "live": "live|en vivo",
        "acoustic": "acoustic|acústico|acustico|unplugged",
        "remix": "remix|remixed",
        "remastered": "remaster|remastered|remasterizado",
        "instrumental": "instrumental",
        "karaoke": "karaoke",
        "cover": "cover",
    }.items()
}

# Common bracketed/parenthetical noise added by uploaders (official channels,
# reuploads, lyric/subtitle versions, etc). Matched case-insensitively.
_NOISE_PATTERNS = [
    r"\(official\s*(music\s*)?video\)",
    r"\(official\s*audio\)",
    r"\(official\)",
    r"\(lyrics?\)",
    r"\(lyric\s*video\)",
    r"\(audio\)",
    r"\(hd\)",
    r"\(hq\)",
    r"\(4k\)",
    r"\(visualizer\)",
    r"\(sub\s*(español|espanol|ingles|english)?\)",
    r"\(subtitulado\)",
    r"\(subtitles?\)",
    r"\(letra\)",
    r"\(con\s*letra\)",
    r"\[official\s*(music\s*)?video\]",
    r"\[official\s*audio\]",
    r"\[lyrics?\]",
    r"\[hd\]",
    r"\[sub\s*(español|espanol|ingles|english)?\]",
    r"\[subtitulado\]",
    r"\[letra\]",
    r"official\s*music\s*video",
    r"official\s*video",
    r"official\s*audio",
    r"lyric\s*video",
    # Bare trailing tags (spec §15) — safe to strip because detect_version()
    # below always reads the ORIGINAL title, not this cleaned one, so
    # stripping "Remastered" here doesn't lose the version signal.
    r"\bremastered\b",
    r"\blyrics\b",
    # Spanish equivalents, bare. "con letra" must come before "letra" so the
    # whole phrase goes, not just its tail.
    r"\bcon\s+letra\b",
    r"\bletra\b",
    r"\b4k\b",
    r"\bhd\b",
]

_NOISE_RE = re.compile("|".join(_NOISE_PATTERNS), re.IGNORECASE)

# Separators that typically split "Artist - Track" style titles.
_SEPARATORS = [" - ", " – ", " — ", " | "]

_TOPIC_SUFFIX = " - Topic"
# Splits a collaboration credit into its artists.
_ARTIST_SPLIT_RE = re.compile(r"\s*(?:,|&|\bfeat\.?\s|\bft\.?\s|\s+x\s+)\s*", re.IGNORECASE)
# A "(feat. X)" / "ft. X" tail on a track name.
_FEATURING_RE = re.compile(r"\s*[\(\[]?\b(?:feat|ft)\b\.?\s[^\)\]]*[\)\]]?", re.IGNORECASE)
_SAME_ARTIST = 0.9


def clean_title(raw_title: str) -> str:
    cleaned = _NOISE_RE.sub("", raw_title)
    # Removing a tag can leave its brackets behind: "(Official Video
    # Remastered)" loses both words and used to end as "( )", and
    # "(Remastered 2011)" as "( 2011)". Drop now-empty pairs and the padding
    # inside the ones that still hold something.
    cleaned = re.sub(r"[\(\[]\s*[\)\]]", "", cleaned)
    cleaned = re.sub(r"([\(\[])\s+", r"\1", cleaned)
    cleaned = re.sub(r"\s+([\)\]])", r"\1", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    cleaned = cleaned.strip(" -–—|\t")
    return cleaned.strip()


def guess_artist_track(cleaned_title: str) -> dict:
    for sep in _SEPARATORS:
        if sep in cleaned_title:
            artist, _, track = cleaned_title.partition(sep)
            return {"artist": artist.strip(), "track": track.strip()}
    return {"artist": None, "track": cleaned_title.strip()}


def topic_artist(channel_title: str | None) -> str | None:
    """The artist named by an auto-generated "<Artist> - Topic" channel.

    These are YouTube's own uploads of label releases: the channel names the
    artist and the video title is just the track. Any other channel is
    ignored — reuploaders' names say nothing about the song.
    """
    if not channel_title or not channel_title.endswith(_TOPIC_SUFFIX):
        return None
    artist = channel_title.removesuffix(_TOPIC_SUFFIX).strip()
    return None if artist.lower() in ("", "various artists") else artist


def _guesses(raw_title: str, channel_title: str | None) -> list[dict]:
    """Readings of the title, most likely first."""
    cleaned = clean_title(raw_title)
    artist = topic_artist(channel_title)
    if artist:
        # A dash here belongs to the track name ("Song - 2019 Mix").
        return [{"artist": artist, "track": cleaned}]

    guess = guess_artist_track(cleaned)
    if not guess["artist"]:
        return [guess]
    # Some uploaders write "Track - Artist" instead.
    return [guess, {"artist": guess["track"], "track": guess["artist"]}]


def build_search_queries(raw_title: str, channel_title: str | None = None) -> list[str]:
    """Return candidate Spotify search queries, best guess first.

    Only the video title is trusted (plus the artist of a "- Topic" channel),
    since the same song is commonly reuploaded by non-official channels with
    extra subtitle/lyric noise in the title.
    """
    cleaned = clean_title(raw_title)
    guess, *reversed_guess = _guesses(raw_title, channel_title)

    queries = []
    if guess["artist"]:
        queries.append(f"track:{guess['track']} artist:{guess['artist']}")
        queries.append(f"{guess['artist']} {guess['track']}")
    for other in reversed_guess:
        queries.append(f"track:{other['track']} artist:{other['artist']}")
    queries.append(cleaned)
    if cleaned != raw_title.strip():
        queries.append(raw_title.strip())

    # De-duplicate while preserving order.
    seen = set()
    unique_queries = []
    for q in queries:
        if q not in seen:
            seen.add(q)
            unique_queries.append(q)
    return unique_queries


def detect_version(text: str) -> str | None:
    """Best-effort version tag (live/acoustic/remix/...) — spec §19."""
    for version, pattern in _VERSION_PATTERNS.items():
        if pattern.search(text):
            return version
    return None


def confidence_level(score: float) -> str:
    """Alta/media/baja — spec §17."""
    if score >= CONFIDENCE_HIGH:
        return "alta"
    if score >= CONFIDENCE_MEDIUM:
        return "media"
    return "baja"


def _similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, a.lower().strip(), b.lower().strip()).ratio()


def _artist_similarity(guess: str, candidate_artists: str) -> float:
    """Compares the whole credit, then each collaborator on its own.

    A single collaborator only counts when it is a near-exact hit, so band
    names containing "&" or "," don't earn points from a partial resemblance.
    """
    whole = _similarity(guess, candidate_artists)
    best_single = max(
        _similarity(a, b)
        for a in _ARTIST_SPLIT_RE.split(guess)
        for b in _ARTIST_SPLIT_RE.split(candidate_artists)
    )
    return max(whole, best_single) if best_single >= _SAME_ARTIST else whole


def _title_similarity(guess: str, candidate_name: str) -> float:
    return max(
        _similarity(guess, candidate_name),
        _similarity(_FEATURING_RE.sub("", guess), _FEATURING_RE.sub("", candidate_name)),
    )


def score_candidate(
    video_title: str,
    video_duration_ms: int | None,
    candidate_name: str,
    candidate_artists: str,
    candidate_album: str,
    candidate_duration_ms: int | None,
    channel_title: str | None = None,
) -> float:
    """Confidence score 0-100 for a Spotify candidate against a YouTube
    video title — spec §16: artista 40% + título 40% + duración 10% +
    versión 10%.
    """
    # Whichever reading of the title fits this candidate best.
    artist_score, title_score = max(
        (
            (
                _artist_similarity(guess["artist"], candidate_artists) if guess["artist"] else 0.5,
                _title_similarity(guess["track"], candidate_name),
            )
            for guess in _guesses(video_title, channel_title)
        ),
        key=sum,
    )

    duration_score = 0.5
    if video_duration_ms and candidate_duration_ms:
        diff_ms = abs(video_duration_ms - candidate_duration_ms)
        duration_score = max(0.0, 1 - diff_ms / 15_000)

    video_version = detect_version(video_title)
    candidate_version = detect_version(candidate_name) or detect_version(candidate_album)
    if video_version == candidate_version:
        version_score = 1.0
    elif video_version is None or candidate_version is None:
        version_score = 0.5
    else:
        version_score = 0.0

    total = artist_score * 0.4 + title_score * 0.4 + duration_score * 0.1 + version_score * 0.1
    return round(total * 100, 1)
