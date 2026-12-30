"""Signs a person notices, and the rules that keep them from being lost."""

import pytest

from theek.words import understand


def kinds(text, step):
    return [c.kind for c in understand(text, "hi", step)]


# No open step here, so only the sign itself can make these a danger.
@pytest.mark.parametrize(
    "text",
    [
        "yeh to tumbe jaisa lag raha hai",  # shape
        "rang badal gaya hai uska",  # colour
        "seeti jaisi aa rahi",  # sound
        "अंदर कुछ लाल लाल दिख रहा है",  # light
        "ankhon me mirchi lag rahi",  # eyes
        "bhaap si uth rahi",  # air
        "उंगलियां सुन्न पड़ गईं",  # hand
        "upar se boond boond gir rahi",  # water
        "nangi wire dikh rahi",  # wire
        "battery ka pet bahar aa gaya",  # shape, second list
        "sir ghoom raha hai",  # breath, second list
        "tawa jaisa garam",  # heat
        "kuch sulag raha",  # melting
    ],
)
def test_a_sign_is_a_danger(text):
    assert kinds(text, None) == ["hazard"]


@pytest.mark.parametrize("text", ["socket wet ho gaya", "current went through my hand"])
def test_a_word_is_not_an_echo_because_it_ends_like_the_one_before(text):
    assert kinds(text, "REPLUG:4") == ["hazard"]


@pytest.mark.parametrize(
    "text",
    ["spark hua aur dhua nahi nikla", "dhua nikla smell nahi aayi", "aag lagi thi koi dhua nahi", "there was a spark but no smoke"],
)
def test_denying_one_sign_does_not_deny_the_other(text):
    assert kinds(text, "SMELL_HEAT") == ["hazard"]


def test_the_gear_named_in_words_we_cannot_read_is_asked_about():
    assert kinds("plug ka kuch scene alag hai", "REPLUG:4") == ["hazard"]
    assert kinds("plug ka kuch scene alag hai", None) == ["unknown"]


def test_an_answer_followed_by_but_and_unread_talk_about_the_gear_is_asked_about():
    assert kinds("laga diya lekin plug ka scene alag hai", "REPLUG:4") == ["hazard"]
    assert kinds("laga diya", "REPLUG:4") == ["done"]


def test_a_sign_denied_in_words_we_cannot_read_is_a_no():
    claim = understand("no smell no dhua sab mast", "hi", "SMELL_HEAT")[0]
    assert (claim.kind, claim.value) == ("answer", "no")


def test_done_does_not_answer_the_safety_question():
    assert kinds("check kr liya", "SMELL_HEAT") != ["done"]


def test_a_hand_that_was_only_used_to_check_is_not_doubted():
    assert kinds("haath lagake dekha garam nahi hai", "COOL:4") == ["unknown"]
