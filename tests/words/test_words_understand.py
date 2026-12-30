import pytest

from theek.types import Claim, Step
from theek.words import from_tap, understand


def kinds(text, step=None):
    return [(c.kind, c.value if c.kind == "answer" else None) for c in understand(text, "hi", step)]


@pytest.mark.parametrize("text", [
    "धुआँ निकल रहा है", "धुआं आ रहा है", "बदबू आ रही है", "प्लग से चिंगारी निकली", "आग लग गई", "बैटरी फूल गई है",
    "बैटरी फूली हुई है", "यहाँ पानी भर गया", "मुझे करंट लग गया", "करंट मार रहा है", "चार्जर बहुत गरम है", "तार जल गया",
    "कुछ जल रहा है", "जलने की महक है", "शॉक लगा", "खतरा है", "बैटरी फट गई",
    "dhuan aa raha hai", "dhua nikal raha", "badboo aa rahi hai", "chingari nikli", "aag lag gayi", "battery phool gayi",
    "paani aa gaya", "current laga mujhe", "bahut garam ho gaya", "plug jal gaya", "jhatka laga", "wire pighal gaya",
    "there is smoke", "something smells burnt", "it is sparking", "the battery is swollen", "water on the floor",
    "I got a shock", "the charger is very hot", "it caught fire", "sir charger से smoke आ रहा है", "socket garam hai",
    "short circuit ho gaya", "शॉर्ट सर्किट", "सॉकेट काला हो गया", "बू आ रही है", "battery ful gayi hai", "स्मोक निकल रहा है",
    "तेज़ाब निकल रहा", "लड़के को करंट", "बैटरी गुब्बारे जैसी हो गई", "paani band nahi ho raha", "धुआं बंद नहीं हो रहा", "हो गया पर धुआं है",
])
def test_danger_words(text):
    for step in (None, "SMELL_HEAT", "REPLUG:4", "LOOK_LAMP:2"):
        assert [c.kind for c in understand(text, "hi", step)] == ["hazard"], (text, step)


@pytest.mark.parametrize("text", [
    "नहीं, धुआं है", "nahi dhuan hai", "no there is smoke", "no, smoke!", "koi dhuan nahi lekin paani hai",
    "धुआं नहीं, आग है", "badbu hai dhuan nahi", "not only smoke",
])
def test_a_denial_does_not_hide_a_danger(text):
    assert kinds(text, "SMELL_HEAT") == [("hazard", None)]


@pytest.mark.parametrize("text", [
    "कोई धुआं नहीं है", "नहीं, कोई धुआं या बदबू नहीं", "धुआं वगैरह नहीं है", "koi dhuan nahi hai", "garam nahi hai",
    "no smoke", "there is no smoke or smell", "not hot at all", "nahi", "नहीं, सब ठीक", "सब ठीक है",
])
def test_plain_denial_answers_smell_heat_with_no(text):
    assert kinds(text, "SMELL_HEAT") == [("answer", "no")]


@pytest.mark.parametrize("text,kind", [
    ("did it no spark nothing", "done"), ("लगा दिया, कोई चिंगारी विंगारी नहीं हुई", "done"), ("kar diya, koi spark nahi hua", "done"),
    ("रख दी अलग, अब गरम नहीं लग रही", "done"), ("koi dhuan nahi hai", "unknown"),
])
def test_a_clear_denial_is_no_alarm_at_a_step(text, kind):
    assert [c.kind for c in understand(text, "hi", "REPLUG:4")] == [kind]


def test_current_alone_is_not_danger():
    for text in ("करंट नहीं आ रहा", "current nahi aa raha", "no current yet"):
        assert kinds(text, "REPLUG:4") == [("unknown", None)], text


@pytest.mark.parametrize("text,step", [
    ("बत्ती जल रही है", "LOOK_LAMP:4"), ("हाँ जल रही है", "LOOK_LIGHTS"), ("light jal rahi hai", "LOOK_LIGHTS"),
    ("haan", "LOOK_LAMP:4"), ("the lamp is on", "LOOK_LAMP:4"), ("chota wala lamp jal gaya", "LOOK_LAMP:4"),
    ("haan light aa gayi", "LOOK_LIGHTS"), ("बत्ती आ गई", "LOOK_LIGHTS"),
])
def test_a_lit_lamp_is_not_a_fire(text, step):
    assert kinds(text, step) == [("answer", "yes")]


@pytest.mark.parametrize("step", ["LOOK_LAMP:4", "LOOK_LIGHTS"])
def test_a_burnt_charger_is_not_a_lit_lamp(step):
    """Hindi has one word for both. Without a word for the lamp it is a danger, and he is asked back by a tap."""
    for text in ("charger jal gaya", "sab jal gaya", "switch jal gaya", "jal gaya", "charger jal raha hai",
                 "चार्जर जल गया", "तीन नंबर चार्जर जल गया है", "चार्जर जल चुका है"):
        assert kinds(text, step) == [("hazard", None)], text


@pytest.mark.parametrize("text,step,value", [
    ("बत्ती नहीं जल रही", "LOOK_LAMP:4", "no"), ("light chali gayi", "LOOK_LIGHTS", "no"),
    ("लीवर नीचे है", "LOOK_BREAKER:main", "yes"), ("upar hi hai", "LOOK_BREAKER:main", "no"),
    ("जी नहीं", "LOOK_LAMP:1", "no"),
])
def test_answers(text, step, value):
    assert kinds(text, step) == [("answer", value)]


@pytest.mark.parametrize("text,kind", [
    ("theek hai", "fixed"), ("ठीक हो गया", "fixed"), ("अब चार्ज हो रहा है", "fixed"), ("it is working now", "fixed"),
    ("हो गया", "done"), ("laga diya", "done"), ("done", "done"),
    ("मुझसे नहीं होगा", "cannot"), ("प्लग निकल नहीं रहा", "cannot"), ("nahi ho pa raha", "cannot"), ("I can't", "cannot"),
    ("theek hai karta hoon", "unknown"), ("ठीक नहीं हुआ", "unknown"), ("charge nahi ho raha", "unknown"),
    ("battery full ho gayi", "done"), ("sahi ho gaya", "fixed"),
    ("पता नहीं", "unknown"), ("kal aana", "unknown"), ("", "unknown"),
])
def test_action_step(text, kind):
    assert [c.kind for c in understand(text, "hi", "REPLUG:4")] == [kind]


def test_never_guesses_at_smell_heat():
    for text in ("पता नहीं", "haan sab theek hai", "क्या बोला"):
        assert kinds(text, "SMELL_HEAT") == [("unknown", None)], text
    assert kinds("हाँ", "SMELL_HEAT") == [("hazard", None)]


@pytest.mark.parametrize("text,socket,battery", [
    ("चार नंबर में है", 4, None), ("chaar number", 4, None), ("socket 11", 11, None), ("७", 7, None),
    ("battery 47 socket number 4 mein hai", 4, "47"), ("बैटरी सैंतालीस, दो नंबर सॉकेट", 2, "47"), ("number twelve", None, None),
])
def test_where(text, socket, battery):
    claim = understand(text, "hi", "WHERE:B-0147")[0]
    if socket is None:
        assert claim.kind == "unknown"
    else:
        assert (claim.kind, claim.socket, claim.battery) == ("where", socket, battery)


def test_a_socket_that_does_not_exist_is_unknown():
    assert understand("socket 15", "en", "WHERE:B-0147")[0].kind == "unknown"


def test_taps():
    assert from_tap("yes", Step("SMELL_HEAT")).kind == "hazard"
    assert from_tap("hazard").kind == "hazard"
    assert from_tap("yes", "LOOK_LAMP:1") == Claim("answer", "yes")
    assert from_tap("4", "WHERE:B-0147").socket == 4
    assert from_tap("13").kind == "unknown"


def test_a_lit_lamp_named_outside_the_lamp_steps_is_not_a_fire():
    for text in ("लाल बत्ती जल रही है", "light jal rahi hai"):
        assert kinds(text, "REPLUG:4") == [("unknown", None)], text
    assert kinds("लाइट के पास कुछ जल रहा है", "REPLUG:4") == [("hazard", None)]


ENGLISH = ["bloated", "scorched", "charred", "steaming", "flooded", "burning", "melted", "swelling", "smoking"]


@pytest.mark.parametrize("text", ENGLISH + ["bang", "emergency", "धुआं", "स्मोक", "स्मेल आ रही", "बदबू", "दुर्गंध", "गन्ध",
    "चिन्गारी", "चिंगारियां", "ब्लास्ट", "हीट", "ओवरहीट", "फायर", "बैटरी फूलने लगी", "फूलकर", "फूलती", "फुली हुई", "जलकर",
    "जलने", "फटकर", "पिघलने लगा", "करन्ट लगा", "करन्ट मार रहा", "डेंजर"])
def test_every_class_of_danger_word(text):
    assert kinds(text) == [("hazard", None)]


@pytest.mark.parametrize("text", [
    "बैटरी फुल है", "battery full ho gayi", "फटाफट कर दिया", "fatafat kar diya", "जल्दी आओ", "jaldi aao", "करंट आ रहा है",
])
def test_everyday_words_that_look_like_danger(text):
    assert understand(text, "hi", "REPLUG:4")[0].kind != "hazard"


@pytest.mark.parametrize("text", ["ठीक नहीं है", "theek nahi hai", "abhi dekha nahi", "sab theek nahi", "nahi dekh sakta abhi"])
def test_smell_heat_is_cleared_only_by_a_plain_no(text):
    assert understand(text, "hi", "SMELL_HEAT")[0].kind != "answer"


@pytest.mark.parametrize("text,step", [("upar nahi hai", "LOOK_BREAKER:main"), ("band nahi hai", "LOOK_LAMP:1")])
def test_a_denied_no_is_asked_again(text, step):
    assert kinds(text, step) == [("unknown", None)]


def test_a_no_before_the_no_word_is_still_no():
    assert kinds("नहीं, ऊपर है", "LOOK_BREAKER:main") == [("answer", "no")]
    assert kinds("nahi band hai", "LOOK_LAMP:1") == [("answer", "no")]


@pytest.mark.parametrize("text,value", [("हाँ", "yes"), ("haan ji", "yes"), ("no", "no"), ("नहीं जी", "no")])
def test_a_bare_answer_without_an_open_step(text, value):
    assert kinds(text) == [("answer", value)]


def test_not_knowing_is_not_a_no():
    for text in ("पता नहीं", "not sure", "maloom nahi"):
        assert kinds(text, "LOOK_LAMP:1") == [("unknown", None)], text


@pytest.mark.parametrize("text", ["अभी नहीं किया", "nahi ho gaya", "not done", "abhi fixed nahi"])
def test_a_denied_done_or_fixed_is_neither(text):
    assert kinds(text, "REPLUG:4") == [("unknown", None)]


@pytest.mark.parametrize("text", [
    "no smoke no smell nothing", "na dhuan na badbu", "koi smell ya smoke nahi", "not hot and no water",
    "ठंडा है, गरम नहीं", "nothing like that", "sab normal", "smell bhi nahi heat bhi nahi", "check kar liya, no swelling",
    "nothing is burnt",
])
def test_smell_heat_natural_noes(text):
    assert kinds(text, "SMELL_HEAT") == [("answer", "no")]


@pytest.mark.parametrize("text", [
    "no smoke but it is hot", "no smoke water on the floor", "arre dekho na dhuan", "smoke nahi heat hai",
    "na dhuan na badbu par paani hai", "koi dhuan nahi aag lagi hai", "it started smoking badly",
    "garam chai gir gayi socket par", "water bottle fell on the rack", "delhi mein charger se garmi aa rahi hai",
])
def test_one_danger_without_its_own_denial_is_a_danger(text):
    for step in (None, "SMELL_HEAT", "REPLUG:4"):
        assert understand(text, "hi", step)[0].kind == "hazard", step


@pytest.mark.parametrize("text", [
    "paani pee ke aata hoon phir karta hoon", "water bottle chahiye kya", "छोटू, दो चाय लाना गरम वाली",
    "bhai aaj garmi bahut hai delhi me", "sir smoking yahan allowed nahi hai",
])
def test_shop_talk_is_no_alarm(text):
    assert understand(text, "hi", "REPLUG:4")[0].kind != "hazard"


@pytest.mark.parametrize("text", [
    "निकाल के वापस ठूँस दिया है", "off karke on kr diya", "switched it off and switched it on again",
    "restart maar diya", "i have pushed the main lever back up",
])
def test_everyday_done(text):
    assert kinds(text, "REPLUG:4") == [("done", None)]


@pytest.mark.parametrize("text", [
    "plug atak gaya hai nikal hi nahi raha", "switch tuta hua hai", "baad mein karunga", "rukja yaar gahak khada h",
    "i am not touching that", "abhi nahi rakhunga", "दो नंबर खाली ही नहीं है", "abhi nahi ja sakta",
])
def test_everyday_cannot(text):
    assert understand(text, "hi", "MOVE:B-0147:2")[0].kind == "cannot"


@pytest.mark.parametrize("text,step", [
    ("yes brother your change is twenty rupees", "SMELL_HEAT"), ("no sir we do not repair punctures here", "LOOK_LIGHTS"),
    ("haan bolo bhaiya kitni battery chahiye", "LOOK_LAMP:4"), ("nahi nahi udhaar nahi milega", "LOOK_BREAKER:main"),
])
def test_a_yes_or_no_before_other_talk_is_not_an_answer(text, step):
    assert kinds(text, step) == [("unknown", None)]


@pytest.mark.parametrize("text,socket", [
    ("das pe lagi hai", 10), ("पाँचवें खाने में", 5), ("paanchve mein", 5), ("pehle wale", 1), ("आठ में है", 8),
    ("in the third one", 3), ("36 number wali das pe lagi hai", 10),
])
def test_places(text, socket):
    claim = understand(text, "hi", "WHERE:B-0136")[0]
    assert (claim.kind, claim.socket) == ("where", socket)


@pytest.mark.parametrize("text", ["battery saintalis", "battery chaar saat", "battery four seven", "battery 47", "बैटरी चार सात"])
def test_a_battery_said_whole_or_digit_by_digit(text):
    claim = understand(text + " socket 2", "hi", "WHERE:B-0147")[0]
    assert (claim.socket, claim.battery) == (2, "47")


@pytest.mark.parametrize("text", ["no burning smell", "jalne ki badbu nahi hai"])
def test_a_burning_smell_is_one_thing_to_deny(text):
    assert kinds(text, "SMELL_HEAT") == [("answer", "no")]


def test_working_fine_answers_the_question_that_was_asked():
    assert kinds("yes room lights are working fine", "LOOK_LIGHTS") == [("answer", "yes")]
