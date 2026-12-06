"""What the score means, and what survives a bad reading.

The model's own words are not asserted here (they change run to run, and a test that
pinned them would only break). What is asserted is everything that is true if and only
if the app scores a reading correctly: the entropy, the tiers, the strip, and how a
reading with holes in it is counted.
"""

import pytest

from reading import (
    LANES,
    MAX_POSTED_ITEMS,
    ReadingFailed,
    _lane_text,
    diversity_of,
    lane_emoji,
    lane_label,
    posted_reading,
    score_reading,
    tier_for,
)


def test_one_lane_is_zero_diversity():
    assert diversity_of({"fitness_sport": 8}) == 0


def test_two_lanes_split_evenly_is_narrow_against_the_whole_taxonomy():
    score = diversity_of({"fitness_sport": 4, "music": 4})
    assert 20 <= score <= 30, score


def test_every_lane_split_evenly_is_a_hundred():
    assert diversity_of({key: 3 for key, _, _ in LANES}) == 100


def test_more_lanes_beats_fewer_at_the_same_size():
    assert diversity_of({"fitness_sport": 5, "music": 5}) > diversity_of({"fitness_sport": 9, "music": 1})


def test_empty_reading_scores_zero_rather_than_dividing_by_zero():
    assert diversity_of({}) == 0


def test_a_lopsided_reading_is_called_a_monoculture_whatever_the_arithmetic():
    name, note = tier_for(28, dominant_share=0.8)
    assert name == "Monoculture"
    assert note


def test_a_spread_reading_is_named_by_its_score():
    assert tier_for(0, 0.0)[0] == "Monoculture"
    assert tier_for(22, 0.4)[0] == "Narrow"
    assert tier_for(45, 0.3)[0] == "Settling in"
    assert tier_for(65, 0.2)[0] == "Mixed diet"
    assert tier_for(95, 0.1)[0] == "Forager"


def test_a_reading_names_every_item_it_was_sent():
    result = score_reading(
        {
            "frames": [
                {"n": 1, "lane": "fitness_sport", "what": "gym"},
                {"n": 2, "lane": "food_cooking", "what": "noodles"},
            ],
            "headline": "Same two things",
            "summary": "A gym and a bowl of noodles, alternating.",
            "unseen": ["art_design", "news_politics"],
        },
        2,
    )
    assert result["frames_read"] == 2
    assert [lane["key"] for lane in result["lanes"]] == ["fitness_sport", "food_cooking"]
    assert result["dominant_share"] == 0.5


def test_an_item_the_reading_skipped_is_counted_as_unreadable_not_dropped():
    result = score_reading({"frames": [{"n": 1, "lane": "fitness_sport", "what": "gym"}], "headline": "One of three"}, 3)
    assert result["frames_read"] == 3
    assert {lane["key"]: lane["frames"] for lane in result["lanes"]} == {"fitness_sport": 1, "unreadable": 2}


def test_an_invented_lane_is_counted_as_unreadable():
    result = score_reading({"frames": [{"n": 1, "lane": "aquarium_enjoyers", "what": "fish"}]}, 1)
    assert result["lanes"][0]["key"] == "unreadable"
    assert result["diversity"] == 0


def test_a_reading_with_no_words_still_gets_a_headline_from_the_counts():
    result = score_reading({"frames": [{"n": 1, "lane": "music"}, {"n": 2, "lane": "music"}]}, 2)
    assert "music" in result["headline"].lower()


def test_the_strip_is_one_square_per_item_in_order():
    result = score_reading(
        {
            "frames": [
                {"n": 1, "lane": "fitness_sport"},
                {"n": 2, "lane": "hustle_money"},
                {"n": 3, "lane": "fitness_sport"},
            ]
        },
        3,
    )
    assert "".join(read["emoji"] for read in result["reads"]) == "🏋️💼🏋️"
    assert [read["lane"] for read in result["reads"]] == ["fitness_sport", "hustle_money", "fitness_sport"]


def test_unseen_lanes_read_as_labels_whether_the_reading_sent_keys_or_labels():
    result = score_reading(
        {
            "frames": [{"n": 1, "lane": "music"}],
            "unseen": ["comedy_memes", "Comedy & memes", "  art_design "],
        },
        1,
    )
    assert result["unseen"] == ["Comedy & memes", "Comedy & memes", "Art & design"]


def test_a_reading_naming_more_than_five_unseen_lanes_is_trimmed():
    result = score_reading(
        {
            "frames": [{"n": 1, "lane": "music"}],
            "unseen": ["music", "gaming", "news_politics", "travel_outdoors", "art_design", "home_diy"],
        },
        1,
    )
    assert len(result["unseen"]) == 5


def test_an_unreadable_item_has_a_square_of_its_own():
    assert lane_label("unreadable") == "Unreadable"
    assert lane_emoji("unreadable") == "⬜"
    assert lane_emoji("music") == "🎵"


def test_lane_text_passes_through_something_it_does_not_know():
    assert _lane_text("Underwater basket weaving") == "Underwater basket weaving"


def test_a_posted_reading_is_scored_from_items_and_defaults_to_chats():
    reading, source = posted_reading(
        {
            "items": [{"n": 1, "lane": "tech_ai", "what": "debugging"}, {"n": 2, "lane": "food_cooking"}],
            "headline": "Half a terminal",
        }
    )
    assert source == "chats"
    result = score_reading(reading, 2)
    assert result["frames_read"] == 2
    assert [lane["key"] for lane in result["lanes"]] == ["food_cooking", "tech_ai"]


def test_a_posted_reading_keeps_a_source_it_was_given():
    reading, source = posted_reading({"source": "feed", "items": [{"n": 1, "lane": "music"}]})
    assert source == "feed"
    assert reading["frames"][0]["lane"] == "music"


def test_a_posted_reading_with_no_items_is_refused_with_a_reason():
    with pytest.raises(ReadingFailed):
        posted_reading({"items": []})
    with pytest.raises(ReadingFailed):
        posted_reading(["not", "an", "object"])


def test_a_posted_reading_that_is_too_large_is_refused():
    too_many = {"items": [{"n": index, "lane": "music"} for index in range(MAX_POSTED_ITEMS + 1)]}
    with pytest.raises(ReadingFailed):
        posted_reading(too_many)
