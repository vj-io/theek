"""Sentences in English and Hindi: errors, the trace, and phrases.yaml for what a partner or driver hears."""

from functools import cache
from importlib.resources import files
from typing import Any

import yaml


class Refused(Exception):
    """A call that is turned down with a status and a short text, never with a trace of the program."""

    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status, self.code = status, code


ERRORS = {
    "bad_request": ("This request is not complete or not valid.", "यह अनुरोध पूरा या सही नहीं है।"),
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
    "heard": ("The partner says: {what}.", "पार्टनर ने कहा: {what}।"),
    "moved": ("Current flows after {step}: {batteries}.", "{step} के बाद करंट आया: {batteries}।"),
    "no_change": ("No change of current after {step}.", "{step} के बाद करंट में बदलाव नहीं।"),
    "aside": ("Battery {battery} is out of use.", "बैटरी {battery} अलग रख दी गई।"),
    "refused": ("Not allowed: {steps}.", "अनुमति नहीं: {steps}।"),
    "withdrawn": ("Withdrawn, not allowed any more: {steps}.", "वापस लिया, अब अनुमति नहीं: {steps}।"),
    "sent": ("Technician sent. Part: {part}.", "तकनीशियन भेजा गया। पुर्ज़ा: {part}।"),
    "cancelled": ("Technician cancelled: the station recovered first.", "स्टेशन पहले ही ठीक हुआ, तकनीशियन को रोका।"),
    "tech_arrived": ("The technician has arrived.", "तकनीशियन पहुँच गया।"),
    "tech_done": ("The technician says it is done. Now the current decides.", "तकनीशियन का काम पूरा। अब करंट बताएगा।"),
    "tech_cannot": ("The technician cannot repair it.", "तकनीशियन इसे ठीक नहीं कर सका।"),
    "proven": (
        "Current is measured at every affected socket. Watching for 48 hours.",
        "हर प्रभावित सॉकेट में करंट मापा गया। अब 48 घंटे नज़र रहेगी।",
    ),
    "closed": ("48 hours without a fault. Closed.", "48 घंटे कोई खराबी नहीं। केस बंद।"),
    "reopened": ("The fault is back. The case is open again.", "खराबी फिर आई। केस फिर खुला।"),
    "reopened_partner": ("The partner reports a problem again.", "पार्टनर ने फिर समस्या बताई।"),
    "hazard": ("Danger reported. Everything stops until the control room lifts it.", "ख़तरा। कंट्रोल रूम के कहने तक सब बंद।"),
    "lifted": ("The control room lifted the danger stop.", "कंट्रोल रूम ने ख़तरे की रोक हटाई।"),
    "human": ("Handed to the control room.", "केस कंट्रोल रूम को दिया गया।"),
    "take_over": ("The control room took the case over.", "कंट्रोल रूम ने केस अपने हाथ में लिया।"),
    "hand_back": ("The control room handed the case back.", "कंट्रोल रूम ने केस वापस दिया।"),
    "retired": ("Socket {socket} is out of service.", "सॉकेट {socket} सेवा से बाहर है।"),
    "failed": ("The agent failed on this case. A person takes over.", "एजेंट यहाँ रुक गया। अब इंसान देखेगा।"),
}

# Used until phrases.yaml has the same key.
PHRASES = {
    "danger": ("Stop. Do not touch anything. Step away and keep people away. We are calling you.",
               "रुकिए। कुछ मत छुइए। दूर हट जाइए और लोगों को दूर रखिए। हम फ़ोन कर रहे हैं।"),
    "repeat": ("I did not understand. Please tap an answer.", "मैं समझ नहीं पाया। कृपया बटन दबाइए।"),
    "no_current": ("Thank you. The batteries do not show current yet. Let us look once more.",
                   "शुक्रिया। बैटरियों में अभी करंट नहीं दिख रहा। एक बार और देखते हैं।"),
    "checking": ("Thank you. I am looking at the batteries.", "शुक्रिया। मैं बैटरियों को देख रहा हूँ।"),
    "all_well": ("The batteries are charging. All is well.", "बैटरियाँ चार्ज हो रही हैं। सब ठीक है।"),
    "noted": ("Thank you.", "शुक्रिया।"),
    "human": ("The control room will call you.", "कंट्रोल रूम आपको फ़ोन करेगा।"),
    "keep": ("Please come. {name} has full batteries.", "आइए। {name} पर भरी बैटरियाँ हैं।"),
    "hold": ("Please come. A pair is held for you at {name}.", "आइए। {name} पर आपकी बैटरियाँ रखी हैं।"),
    "redirect": ("Please go to {name}. A pair is held for you there.", "कृपया {name} जाइए। वहाँ आपकी बैटरियाँ रखी हैं।"),
    "none_free": ("No full battery within your range right now. We will tell you as soon as one is.",
                  "अभी आपकी पहुँच में भरी बैटरी नहीं है। मिलते ही बताएँगे।"),
}

PART_HI = {"charger": "चार्जर", "breaker": "ब्रेकर", "plug": "प्लग", "battery": "बैटरी", "unknown": "पता नहीं"}


@cache
def _yaml(name: str) -> dict[str, Any]:
    path = files("theek").joinpath(name)
    return yaml.safe_load(path.read_text("utf-8")) or {} if path.is_file() else {}


def catalogue() -> dict[str, dict[str, Any]]:
    return _yaml("catalogue.yaml")["steps"]


def trace(key: str, **values: Any) -> tuple[str, str]:
    """English and Hindi. A value may be a pair of its own."""
    en, hi = TRACE[key]
    return tuple(
        text.format(**{k: v[i] if isinstance(v, tuple) else v for k, v in values.items()})
        for i, text in enumerate((en, hi))
    )


def phrase(key: str, **values: Any) -> tuple[str, str]:
    said = _yaml("phrases.yaml").get(key) or dict(zip(("say_en", "say_hi"), PHRASES[key], strict=True))
    return said["say_en"].format(**values), said["say_hi"].format(**values)
