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
        "tawe jaisa tap raha",  # heat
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


def test_the_body_named_in_words_we_cannot_read_is_asked_about():
    assert kinds("haath ka kuch scene alag hai", "REPLUG:4") == ["hazard"]
    assert kinds("haath ka kuch scene alag hai", None) == ["unknown"]
    assert kinds("plug usi socket par hi laga hai", "REPLUG:4") == ["unknown"]


def test_an_answer_followed_by_but_and_unread_talk_about_the_gear_is_asked_about():
    assert kinds("laga diya lekin plug ka scene alag hai", "REPLUG:4") == ["hazard"]
    assert kinds("laga diya", "REPLUG:4") == ["done"]
    assert kinds("rakh diya par battery kuch alag si lag rahi hai", "MOVE:B-0147:2") == ["hazard"]


@pytest.mark.parametrize(
    "text",
    [
        "plug laga diya par abhi bhi charge nahi ho raha",
        "plug laga diya but still not charging",
        "प्लग लगा दिया पर अभी भी चार्ज नहीं हो रहा",
        "charger band chalu kar diya lekin light nahi aayi",
        "light jal rahi hai charger par",
    ],
)
def test_the_ordinary_reply_that_it_is_still_dead_is_not_a_danger(text):
    assert kinds(text, "REPLUG:4") != ["hazard"]


def test_a_sign_denied_in_words_we_cannot_read_is_a_no():
    claim = understand("no smell no dhua sab mast", "hi", "SMELL_HEAT")[0]
    assert (claim.kind, claim.value) == ("answer", "no")


def test_done_does_not_answer_the_safety_question():
    assert kinds("check kr liya", "SMELL_HEAT") != ["done"]


def test_a_hand_that_was_only_used_to_check_is_not_doubted():
    assert kinds("haath lagake dekha garam nahi hai", "COOL:4") == ["unknown"]


# A sign that is denied is not a danger.
@pytest.mark.parametrize(
    "text",
    [
        "aag lagi nahi",  # a verb between
        "dhua nikla nahi",
        "धुआँ निकला नहीं",
        "dhua nahi ya spark nahi",  # two denials joined by "or"
        "dhua ya koi spark nahi",  # "or" joins the list
        "na dhua nikla na badbu aayi",  # na ... na with a verb
        "none of them is hot",
        "paani nahi piya",  # thirst, not water on the floor
    ],
)
def test_a_denied_sign_is_not_a_danger(text):
    assert kinds(text, "REPLUG:4") != ["hazard"]


@pytest.mark.parametrize(
    "text",
    [
        "abhi possible nahi hai",
        "no place to shift these",
        "piche fasa hua hai",
        "box pe tala hai",
        "main bahar aaya hua hoon",
        "mujhe dar lagta hai",
        "main nahi lagaunga",
        "नहीं छूऊंगा",
        "wait nahi kr skta",
    ],
)
def test_more_ways_to_say_cannot(text):
    assert kinds(text, "MOVE:B-0147:2") == ["cannot"]


@pytest.mark.parametrize("text", ["solve ho gayi", "dikkat khatam", "charging properly ho rahi hai", "wapas on ho gaya"])
def test_more_ways_to_say_it_works_again(text):
    assert kinds(text, "RESET:main") == ["fixed"]


@pytest.mark.parametrize("text", ["I cleared the boxes", "waited ten minutes", "shifted", "did the reset"])
def test_more_ways_to_say_done(text):
    assert kinds(text, "COOL:4") == ["done"]


def test_a_no_word_denied_elsewhere_still_answers():
    claim = understand("down nahi hai upar hai", "hi", "LOOK_BREAKER:main")[0]
    assert (claim.kind, claim.value) == ("answer", "no")


def test_ki_between_the_number_and_the_battery():
    assert understand("barah number ki battery teen me hai", "hi", "WHERE:B-0212")[0].battery == "12"


def test_par_as_on_and_still_dead_after_an_answer_are_not_doubted():
    assert kinds("light jal rahi hai charger par", "LOOK_LAMP:4") == ["answer"]
    assert kinds("charger pe laal light hai par kuch nahi hua", "LOOK_LAMP:4") != ["hazard"]


def test_fear_of_touching_is_a_refusal():
    assert kinds("charger chal raha hai par mujhe dar lagta hai", "RESET:main") == ["cannot"]
