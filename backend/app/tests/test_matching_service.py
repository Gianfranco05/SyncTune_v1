import pytest

from app.services import matching_service as m


class TestCleanTitleAndGuess:
    def test_strips_official_video_parens(self):
        cleaned = m.clean_title("The Weeknd - Blinding Lights (Official Video)")
        assert cleaned == "The Weeknd - Blinding Lights"

    def test_strips_official_video_brackets(self):
        cleaned = m.clean_title("Daft Punk - Get Lucky [Official Video]")
        assert cleaned == "Daft Punk - Get Lucky"

    def test_strips_bare_remastered(self):
        cleaned = m.clean_title("Queen - Bohemian Rhapsody Remastered")
        assert cleaned == "Queen - Bohemian Rhapsody"

    def test_strips_bare_lyrics(self):
        cleaned = m.clean_title("Imagine Dragons - Believer Lyrics")
        assert cleaned == "Imagine Dragons - Believer"

    def test_tag_that_empties_its_brackets_leaves_no_dangling_pair(self):
        # Regression: "(Official Video Remastered)" lost both words and used
        # to end as "Queen - Bohemian Rhapsody ( )".
        cleaned = m.clean_title("Queen - Bohemian Rhapsody (Official Video Remastered)")
        assert cleaned == "Queen - Bohemian Rhapsody"

    def test_bracket_padding_left_by_a_removed_tag_is_tidied(self):
        assert m.clean_title("Queen - Bohemian Rhapsody (Remastered 2011)") == "Queen - Bohemian Rhapsody (2011)"

    def test_empty_square_brackets_are_dropped_too(self):
        assert m.clean_title("Artist - Song [Official Video HD]") == "Artist - Song"

    def test_strips_bare_letra(self):
        # Regression: only "(letra)" / "[letra]" were handled, not the bare word.
        assert m.clean_title("Soda Stereo - De Musica Ligera letra") == "Soda Stereo - De Musica Ligera"

    def test_strips_bare_con_letra_as_a_whole_phrase(self):
        assert m.clean_title("Soda Stereo - De Musica Ligera con letra") == "Soda Stereo - De Musica Ligera"

    def test_letra_inside_a_longer_word_is_left_alone(self):
        assert m.clean_title("Artist - Letras Perdidas") == "Artist - Letras Perdidas"

    def test_guess_artist_track_splits_on_dash(self):
        guess = m.guess_artist_track("The Weeknd - Blinding Lights")
        assert guess == {"artist": "The Weeknd", "track": "Blinding Lights"}

    def test_guess_artist_track_no_separator_is_ambiguous(self):
        # No " - " style separator: we can't tell artist from track, so the
        # whole cleaned string becomes the track guess (spec §15: ambiguous
        # cases shouldn't crash or invent an artist).
        guess = m.guess_artist_track("Bohemian Rhapsody")
        assert guess == {"artist": None, "track": "Bohemian Rhapsody"}

    def test_extra_whitespace_is_collapsed(self):
        cleaned = m.clean_title("Queen  -   Bohemian   Rhapsody (Official Video)")
        assert cleaned == "Queen - Bohemian Rhapsody"


class TestBuildSearchQueries:
    def test_includes_field_scoped_and_plain_queries(self):
        queries = m.build_search_queries("The Weeknd - Blinding Lights (Official Video)")
        assert "track:Blinding Lights artist:The Weeknd" in queries
        assert "The Weeknd Blinding Lights" in queries

    def test_no_duplicate_queries(self):
        queries = m.build_search_queries("Bohemian Rhapsody")
        assert len(queries) == len(set(queries))


class TestDetectVersion:
    def test_detects_live(self):
        assert m.detect_version("Queen - Bohemian Rhapsody (Live at Wembley)") == "live"

    def test_detects_remastered(self):
        assert m.detect_version("Queen - Bohemian Rhapsody Remastered") == "remastered"

    def test_no_version_tag_returns_none(self):
        assert m.detect_version("The Weeknd - Blinding Lights") is None


class TestConfidenceLevel:
    def test_high(self):
        assert m.confidence_level(95) == "alta"

    def test_medium(self):
        assert m.confidence_level(75) == "media"

    def test_low(self):
        assert m.confidence_level(40) == "baja"

    def test_boundaries_are_inclusive(self):
        assert m.confidence_level(m.CONFIDENCE_HIGH) == "alta"
        assert m.confidence_level(m.CONFIDENCE_MEDIUM) == "media"


class TestScoreCandidate:
    def test_exact_match_scores_higher_than_unrelated_song(self):
        video_title = "The Weeknd - Blinding Lights (Official Video)"
        exact = m.score_candidate(
            video_title=video_title,
            video_duration_ms=200_040,
            candidate_name="Blinding Lights",
            candidate_artists="The Weeknd",
            candidate_album="After Hours",
            candidate_duration_ms=200_040,
        )
        unrelated = m.score_candidate(
            video_title=video_title,
            video_duration_ms=200_040,
            candidate_name="Save Your Tears",
            candidate_artists="The Weeknd",
            candidate_album="After Hours",
            candidate_duration_ms=215_000,
        )
        assert exact > unrelated
        assert m.confidence_level(exact) == "alta"

    def test_live_video_scores_live_candidate_over_studio_candidate(self):
        video_title = "Queen - Bohemian Rhapsody (Live at Wembley)"
        live_candidate = m.score_candidate(
            video_title=video_title,
            video_duration_ms=None,
            candidate_name="Bohemian Rhapsody - Live at Wembley Stadium",
            candidate_artists="Queen",
            candidate_album="Live Magic",
            candidate_duration_ms=None,
        )
        studio_candidate = m.score_candidate(
            video_title=video_title,
            video_duration_ms=None,
            candidate_name="Bohemian Rhapsody",
            candidate_artists="Queen",
            candidate_album="A Night at the Opera",
            candidate_duration_ms=None,
        )
        assert live_candidate > studio_candidate


def _score(video_title, name, artists, channel=None):
    return m.score_candidate(
        video_title=video_title,
        video_duration_ms=200_000,
        candidate_name=name,
        candidate_artists=artists,
        candidate_album="Album",
        candidate_duration_ms=200_000,
        channel_title=channel,
    )


class TestTopicChannel:
    def test_topic_channel_supplies_the_artist(self):
        assert _score("Blinding Lights", "Blinding Lights", "The Weeknd", "The Weeknd - Topic") >= m.CONFIDENCE_HIGH

    def test_dash_inside_a_topic_title_is_not_an_artist_separator(self):
        score = _score("Here Comes the Sun - 2019 Mix", "Here Comes The Sun - 2019 Mix", "The Beatles", "The Beatles - Topic")
        assert score >= m.CONFIDENCE_HIGH

    def test_topic_artist_goes_into_the_search_query(self):
        queries = m.build_search_queries("Blinding Lights", "The Weeknd - Topic")
        assert queries[0] == "track:Blinding Lights artist:The Weeknd"

    def test_ordinary_channels_are_still_not_trusted(self):
        assert m.build_search_queries("Blinding Lights", "MusicaLetras HD") == m.build_search_queries("Blinding Lights")

    def test_various_artists_topic_channel_is_ignored(self):
        assert m.build_search_queries("Song", "Various Artists - Topic") == m.build_search_queries("Song")


class TestCollaborations:
    def test_one_artist_in_title_many_on_spotify(self):
        assert _score("Dua Lipa - Levitating", "Levitating", "Dua Lipa, DaBaby") >= m.CONFIDENCE_HIGH

    def test_featuring_in_the_title(self):
        score = _score("Dua Lipa ft. DaBaby - Levitating", "Levitating (feat. DaBaby)", "Dua Lipa, DaBaby")
        assert score >= m.CONFIDENCE_HIGH

    def test_band_name_with_ampersand_still_matches_whole(self):
        assert _score("Simon & Garfunkel - The Boxer", "The Boxer", "Simon & Garfunkel") >= m.CONFIDENCE_HIGH

    def test_a_different_artist_is_still_penalised(self):
        assert _score("Dua Lipa - Levitating", "Levitating", "Karaoke Kings, DaBeat") < m.CONFIDENCE_MEDIUM + 5


class TestReversedOrder:
    def test_track_dash_artist_scores_as_a_match(self):
        assert _score("Levitating - Dua Lipa", "Levitating", "Dua Lipa") >= m.CONFIDENCE_HIGH

    def test_reversed_field_query_is_offered(self):
        assert "track:Levitating artist:Dua Lipa" in m.build_search_queries("Levitating - Dua Lipa")


class TestVersionKeywordsMatchWholeWords:
    @pytest.mark.parametrize("title", ["Pearl Jam - Alive", "Oliver Tree - Hurt", "Deliverance", "Undercover Martyn"])
    def test_keyword_inside_another_word_is_not_a_version(self, title):
        assert m.detect_version(title) is None

    @pytest.mark.parametrize(
        "title,version",
        [
            ("Song (Live)", "live"),
            ("Cancion en vivo", "live"),
            ("Song - Remastered 2011", "remastered"),
            ("Song (2011 Remaster)", "remastered"),
            ("Song (Remixed)", "remix"),
            ("Song [Acústico]", "acoustic"),
        ],
    )
    def test_real_version_tags_are_still_detected(self, title, version):
        assert m.detect_version(title) == version
