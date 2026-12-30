"""Sentences in English and Hindi for errors and the trace. What people hear comes from words.py."""

from typing import Any

from theek.types import Step
from theek.words import Said, phrase, say


class Refused(Exception):
    """A call that is turned down with a status and a short text, never with a trace of the program."""

    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status, self.code = status, code


ERRORS = {
    "bad_request": ("This request is not complete or not valid.", "यह अनुरोध पूरा या सही नहीं है।"),
    "bad_host": ("This server does not answer under this name.", "यह सर्वर इस नाम से जवाब नहीं देता।"),
    "bad_token": ("This link is not valid any more.", "यह लिंक अब मान्य नहीं है।"),
    "not_yours": ("This link does not open this page.", "इस लिंक से यह पेज नहीं खुलता।"),
    "no_room": ("This room does not exist any more.", "यह कमरा अब नहीं है।"),
    "not_found": ("There is nothing here.", "यहाँ कुछ नहीं है।"),
    "answered": ("Somebody has already answered this step.", "इस सवाल का जवाब पहले ही मिल चुका है।"),
    "not_now": ("This is not possible in the present state of the case.", "इस समय यह नहीं हो सकता।"),
    "too_large": ("This is too large.", "यह बहुत बड़ा है।"),
    "too_fast": ("Too many calls. Please wait a moment.", "बहुत सारे अनुरोध। कृपया थोड़ा रुकें।"),
    "too_many_rooms": ("Ten rooms an hour are the limit. Please try later.", "एक घंटे में दस कमरे ही बन सकते हैं।"),
    "rooms_full": ("All demo rooms are in use. Please try later.", "सभी कमरे भरे हैं। कृपया बाद में आएँ।"),
    "no_voice": ("No speech recogniser is installed here.", "यहाँ आवाज़ पहचानने की सुविधा नहीं है।"),
    "failed": ("Something went wrong on our side.", "हमारी तरफ़ कुछ गड़बड़ हुई।"),
}

TRACE = {
    "opened_stopped": ("{n} batteries stopped charging: {batteries}.", "{n} बैटरियों में करंट रुक गया: {batteries}।"),
    "opened_idle": (
        "{n} sockets have stayed idle for ten minutes while batteries wait.",
        "दस मिनट से {n} सॉकेट खाली हैं, जबकि बैटरियाँ इंतज़ार में हैं।",
    ),
    "opened_partner": ("The partner reports a problem.", "पार्टनर ने समस्या बताई।"),
    "more_stopped": ("More batteries stopped: {batteries}.", "और बैटरियों में करंट रुका: {batteries}।"),
    "neighbours": (
        "{dark} of {n} stations on the same power line are dark.",
        "इसी बिजली लाइन के {n} में से {dark} स्टेशन बंद हैं।",
    ),
    "asked": ("Asked: {say}", "पूछा: {say}"),
    "asked_again": ("No reaction for five minutes. Asked again: {say}", "पाँच मिनट से जवाब नहीं। फिर पूछा: {say}"),
    "no_reaction": ("No reaction after asking twice.", "दो बार पूछने पर भी जवाब नहीं मिला।"),
    "no_reaction_reset": ("No reaction for five minutes. A breaker is asked for only once.",
                          "पाँच मिनट से जवाब नहीं। ब्रेकर के लिए एक ही बार कहा जाता है।"),
    "heard": ("The partner says: {what}.", "पार्टनर ने कहा: {what}।"),
    "moved": ("Current flows after {step}: {batteries}.", "{step} के बाद करंट आया: {batteries}।"),
    "no_change": ("No change of current after {step}.", "{step} के बाद करंट में बदलाव नहीं।"),
    "as_before": ("Battery {battery} draws current as before. That does not show which socket it is in.",
                  "बैटरी {battery} पहले की तरह चार्ज हो रही है। इससे पता नहीं चलता कि वह किस सॉकेट में है।"),
    "aside": ("Battery {battery} is out of use.", "बैटरी {battery} अलग रख दी गई।"),
    "refused": ("Not allowed: {steps}.", "अनुमति नहीं: {steps}।"),
    "withdrawn": ("Withdrawn, not allowed any more: {steps}.", "वापस लिया, अब अनुमति नहीं: {steps}।"),
    "sent": ("Technician sent. Part: {part}.", "तकनीशियन भेजा गया। पुर्ज़ा: {part}।"),
    "lapses": ("The repair did not last {n} times. Somebody with tools must look, and he is not called off.",
               "मरम्मत {n} बार नहीं टिकी। अब तकनीशियन ज़रूर देखेगा।"),
    "cancelled": ("Technician cancelled: the station recovered first.", "स्टेशन पहले ही ठीक हुआ, तकनीशियन को रोका।"),
    "tech_arrived": ("The technician has arrived.", "तकनीशियन पहुँच गया।"),
    "tech_done": ("The technician says it is done. Now the current decides.",
                  "तकनीशियन कहता है कि काम हो गया। अब करंट बताएगा।"),
    "tech_cannot": ("The technician cannot repair it.", "तकनीशियन इसे ठीक नहीं कर सका।"),
    "proven": (
        "Current is measured at every affected socket. Watching for 48 hours.",
        "हर प्रभावित सॉकेट में करंट मापा गया। अब 48 घंटे नज़र रहेगी।",
    ),
    "word_right": ("“Fixed” was said, and the current agrees.", "“ठीक है” कहा गया, और करंट भी यही बताता है।"),
    "word_wrong": ("“Fixed” was said, but the batteries measure no current.",
                   "“ठीक है” कहा गया, पर बैटरियों में करंट नहीं है।"),
    "closed": ("48 hours without a fault. Closed.", "48 घंटे कोई खराबी नहीं। केस बंद।"),
    "reopened": ("The fault is back. The case is open again.", "खराबी फिर आई। केस फिर खुला।"),
    "reopened_partner": ("The partner reports a problem again.", "पार्टनर ने फिर समस्या बताई।"),
    "hazard": ("Danger reported. Everything stops until the control room lifts it.", "ख़तरा। कंट्रोल रूम के कहने तक सब बंद।"),
    "alarm": ("This may have been a danger. Everything waits until he taps an answer.",
              "शायद ख़तरे की बात हुई। बटन दबने तक सब रुका है।"),
    "no_answer": ("Nobody answered the question about danger. Everything stops until the control room lifts it.",
                  "ख़तरे के सवाल का जवाब नहीं आया। कंट्रोल रूम के कहने तक सब बंद।"),
    "hot": ("Battery {battery} is too hot. Everything stops until the control room lifts it.",
            "बैटरी {battery} बहुत गरम है। कंट्रोल रूम के कहने तक सब बंद।"),
    "lifted": ("The control room lifted the danger stop.", "कंट्रोल रूम ने ख़तरे की रोक हटाई।"),
    "human": ("Handed to the control room.", "केस कंट्रोल रूम को दिया गया।"),
    "take_over": ("The control room took the case over.", "कंट्रोल रूम ने केस अपने हाथ में लिया।"),
    "hand_back": ("The control room handed the case back.", "कंट्रोल रूम ने केस वापस दिया।"),
    "retired": ("Socket {socket} is out of service.", "सॉकेट {socket} सेवा से बाहर है।"),
    "failed": ("The agent failed on this case. A person takes over.", "एजेंट यहाँ रुक गया। अब इंसान देखेगा।"),
}

# What the engine answers, and the sentence of words.py that says it.
REPLIES = {
    "alarm": "danger_stop", "repeat": "not_understood", "tap": "say_tap_please",
    "no_current": "still_no_current", "all_well": "case_closed",
    "keep": "driver_keep", "hold": "driver_hold", "redirect": "driver_redirect",
}
STOP = ("danger_stop", "danger_away", "danger_told")
OWN = {
    "noted": Said("शुक्रिया।", "Thank you.", ()),
    "none_free": Said("अभी आपकी पहुँच में भरी बैटरी नहीं है। मिलते ही बताएँगे।",
                      "No full battery is within your range now. We will tell you when one is.", ()),
}

SAID_HI = {"yes": "हाँ", "no": "नहीं", "fixed": "ठीक है", "done": "हो गया", "cannot": "नहीं हो रहा", "shelf": "शेल्फ़ पर"}
PART_HI = {"charger": "चार्जर", "breaker": "ब्रेकर", "plug": "प्लग", "battery": "बैटरी", "unknown": "पता नहीं"}


def trace(key: str, **values: Any) -> tuple[str, str]:
    """English and Hindi. A value may be a pair of its own."""
    en, hi = TRACE[key]
    return tuple(
        text.format(**{k: v[i] if isinstance(v, tuple) else v for k, v in values.items()})
        for i, text in enumerate((en, hi))
    )


def his_word(what: str) -> tuple[str, str]:
    """What he said, for the trace: "no", "fixed", "socket 4"."""
    return what, SAID_HI.get(what, what.replace("socket", "सॉकेट"))


def join(*parts: Said) -> Said:
    return Said(" ".join(p.hi for p in parts), " ".join(p.en for p in parts), tuple(c for p in parts for c in p.clips))


def reply(key: str, **values: str) -> Said:
    """What a person hears or reads for a key of the engine."""
    if key == "danger":
        return join(*(phrase(k) for k in STOP))
    if key in ("checking", "human"):
        return say(Step("VERIFY" if key == "checking" else "HUMAN"))
    return OWN[key] if key in OWN else phrase(REPLIES[key], **values)
