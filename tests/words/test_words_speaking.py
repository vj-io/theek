import json
from pathlib import Path
from string import Formatter

import pytest

from theek import words
from theek.types import Step

ROOT = Path(__file__).parents[2]
VOICE = ROOT / "web" / "public" / "voice"


def sentences():
    for action, row in words.catalogue().items():
        yield action, row["say_hi"], row["say_en"]
    for key, row in words.phrases()["say"].items():
        yield key, row["hi"], row["en"]


@pytest.mark.parametrize("name,hi,en", list(sentences()))
def test_every_sentence_is_4_to_14_words_in_both_languages(name, hi, en):
    for text in (hi, en):
        assert 4 <= len(words._sentence(text).split()) <= 14, text
    slots = [[f for _, f, _, _ in Formatter().parse(t) if f] for t in (hi, en)]
    assert slots[0] == slots[1]
    assert hi.count("{") == 0 or hi.startswith("{"), "labels lead, so clips join on a pause"


@pytest.mark.parametrize("action", list(words.catalogue()))
def test_a_step_as_spoken_with_its_longest_labels_is_at_most_14_words(action):
    slots = [f for _, f, _, _ in Formatter().parse(words.catalogue()[action]["say_hi"]) if f]
    worst = {"battery": "B-0107", "socket": "12", "breaker": "3"}
    said = words.say(Step(action, tuple(worst[s] for s in slots)))
    for text in (said.hi, said.en):
        assert 4 <= len(text.split()) <= 14, text


def test_say_joins_labels_and_sentence():
    said = words.say(Step("MOVE", ("B-0147", "4")))
    assert said.clips == ("b47", "s04", "move")
    assert said.hi.startswith("बैटरी चार सात, चार नंबर वाला सॉकेट:")
    assert said.en.startswith("Battery four seven, Socket 4:")
    assert words.say(Step("RESET", ("main",))).clips == ("main", "reset")
    assert words.say(Step("RESET", ("row", "2"))).clips == ("row2", "reset")
    assert words.say(Step("LOOK_BREAKER", ("row",))).clips == ("row", "look_breaker")
    assert words.say(Step("SET_ASIDE", ("B-0107",))).clips == ("b07", "set_aside")
    assert words.say(Step("DISPATCH", ("charger",))).clips == ("dispatch",)
    redirect = words.phrase("driver_redirect", station="Station 4")
    assert redirect.clips == ("driver_redirect",) and redirect.hi.startswith("Station 4:")


def test_every_clip_that_can_be_asked_for_exists_and_matches_its_sentence():
    texts = words.clip_texts()
    # A changed sentence that was not rendered again fails here.
    assert json.loads((VOICE / "manifest.json").read_text(encoding="utf-8")) == texts
    for lang, clips in texts.items():
        assert {p.stem for p in (VOICE / lang).glob("*.m4a")} == set(clips)
    asked = [words.say(Step(a, args)) for a in words.catalogue() for args in (("B-0100", "12"), ("row", "3"))]
    asked += [words.phrase(k, station="x") for k in words.phrases()["say"]]
    assert {c for s in asked for c in s.clips} <= set(texts["hi"])


def test_clips_are_under_6_mb():
    files = list(VOICE.rglob("*.m4a"))
    assert files and sum(p.stat().st_size for p in files) < 6_000_000
