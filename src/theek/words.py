"""What Theek says and what it understands. Rules only, no model, no network.

Speaking: say(step) and phrase(key) give the Hindi and English text and the clip names. A clip is
web/public/voice/{hi,en}/{name}.m4a. A sentence starts with its labels (socket, battery, switch), each a
clip of its own, so joins fall on a pause. clip_texts() lists every clip for tools/make_voice.py.

Listening: understand(text, lang, open_step) and from_tap(tap, open_step) give claims. Danger wins over
everything and prefers a false alarm to a miss. What no rule reads is "unknown"; it never guesses.
"""

import re
import unicodedata
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from string import Formatter

import yaml

from theek.types import Claim, Step

HERE = Path(__file__).parent

# ---------------------------------------------------------------- numbers, one table for both directions

HI_NUMBERS = (
    "ज़ीरो एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस "
    "बीस इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस "
    "छत्तीस सैंतीस अड़तीस उनतालीस चालीस इकतालीस बयालीस तैंतालीस चवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस "
    "उनचास पचास इक्यावन बावन तिरेपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ साठ इकसठ बासठ तिरेसठ चौंसठ पैंसठ "
    "छियासठ सड़सठ अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उनासी "
    "अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी नब्बे इक्यानवे बानवे तिरानवे चौरानवे "
    "पंचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे"
).split()
_LATIN = (
    "zero ek do teen char paanch chhe saat aath nau das gyarah barah terah chaudah pandrah solah satrah atharah "
    "unnis bees ikkis bais teis chaubis pachis chhabbis sattais atthais untees tees ikattis battis taintis chauntis "
    "paintis chhattis saintis adtis untalis chalis iktalis bayalis taintalis chavalis paintalis chhiyalis saintalis "
    "adtalis unchas pachas ikyavan bavan tirpan chauvan pachpan chhappan sattavan atthavan unsath saath iksath "
    "basath tirsath chaunsath painsath chhiyasath sadsath adsath unhattar sattar ikhattar bahattar tihattar "
    "chauhattar pachhattar chhihattar satattar athattar unasi assi ikyasi bayasi tirasi chaurasi pachasi chhiyasi "
    "sattasi atthasi navasi nabbe ikyanve banve tiranve chauranve pachanve chhiyanve sattanve atthanve ninyanve"
).split()
_ONES = "zero one two three four five six seven eight nine ten eleven twelve".split()
_ONES += "thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()


def _plain(text: str) -> str:
    """No nukta, chandrabindu and half nasals as anusvara: करन्ट and करंट are one word."""
    text = unicodedata.normalize("NFD", text).replace("\u093c", "").replace("\u0901", "\u0902")
    return re.sub("[ङञणनम]\u094d", "\u0902", text)


def _norm(text: str) -> str:
    """Lower case, one spelling (_plain), ASCII digits, apostrophes gone."""
    text = _plain(text.lower()).replace("'", "").replace("’", "").replace("\u200c", "").replace("\u200d", "")
    return "".join(str(unicodedata.digit(c)) if c.isdigit() else c for c in text)


NUMBERS = {_norm(w): n for words in (HI_NUMBERS, _LATIN, _ONES) for n, w in enumerate(words)}
NUMBERS |= {"ik": 1, "chaar": 4, "paach": 5, "panch": 5, "che": 6, "chay": 6, "chah": 6, "cheh": 6, "छे": 6,
            "छः": 6, "sat": 7, "ath": 8, "no.": 9, "dus": 10, "gyara": 11, "bara": 12, "baarah": 12, "पांच": 5}
NUMBERS |= {t: 10 * (i + 2) for i, t in enumerate(_TENS)}
NUMBERS |= {f"{t} {u}": 10 * (i + 2) + n for i, t in enumerate(_TENS) for n, u in enumerate(_ONES[1:10], 1)}

# ---------------------------------------------------------------- speaking


@dataclass(frozen=True, slots=True)
class Said:
    hi: str
    en: str
    clips: tuple[str, ...]


@cache
def catalogue() -> dict:
    return yaml.safe_load((HERE / "catalogue.yaml").read_text(encoding="utf-8"))["steps"]


@cache
def phrases() -> dict:
    return yaml.safe_load((HERE / "phrases.yaml").read_text(encoding="utf-8"))


def _labels() -> dict[str, tuple[str, str]]:
    """Clip name to (Hindi, English) for every label a sentence can start with."""
    out = {f"s{n:02}": (f"{HI_NUMBERS[n]} नंबर वाला सॉकेट", f"Socket {n}") for n in range(1, 13)}
    for n in range(100):
        # A shop says "zero seven" for battery 07, not "seven".
        hi = HI_NUMBERS[n] if n > 9 else f"{HI_NUMBERS[0]} {HI_NUMBERS[n]}"
        out[f"b{n:02}"] = (f"{hi} नंबर बैटरी", f"Battery {n}" if n > 9 else f"Battery zero {_ONES[n]}")
    out["main"] = ("मेन वाला स्विच", "Main switch")
    out["row"] = ("लाइन वाला स्विच", "Row switch")
    for n in (1, 2, 3):
        out[f"row{n}"] = (f"{HI_NUMBERS[n]} नंबर लाइन का स्विच", f"Row {n} switch")
    return out


def _label(slot: str, value: str | None) -> tuple[str, str, str | None]:
    """(Hindi, English, clip name or None) for one placeholder. No clip: the text still shows."""
    value = "" if value is None else str(value)
    name = None
    if slot == "socket" and value.isdigit():
        name = f"s{int(value):02}"
    elif slot == "battery" and (digits := re.sub(r"\D", "", value)):
        name = f"b{int(digits[-2:]):02}"  # people say the last two digits
    elif slot == "breaker":
        name = "main" if value == "main" else f"row{value}" if value in ("1", "2", "3") else "row"
    if name in (labels := _labels()):
        return (*labels[name], name)
    return value, value, None


def _sentence(template: str) -> str:
    return template.rsplit("}", 1)[-1].lstrip(":, ")


def _speak(clip: str, hi: str, en: str, values: dict[str, str]) -> Said:
    slots = [f for _, f, _, _ in Formatter().parse(hi) if f]
    labels = {s: _label(s, values.get(s)) for s in slots}
    clips = [labels[s][2] for s in slots if labels[s][2]]
    texts = [t.format(**{s: labels[s][i] for s in slots}) for i, t in enumerate((hi, en))]
    texts = [t[:1].upper() + t[1:] for t in texts]
    return Said(texts[0], texts[1], (*clips, clip))


def say(step: Step) -> Said:
    """The sentence for one step. Its answer buttons are catalogue()[step.action]["tap"]."""
    row = catalogue()[step.action]
    slots = [f for _, f, _, _ in Formatter().parse(row["say_hi"]) if f]
    args = step.args
    if slots == ["breaker"]:  # "main", "row", "row:2" or a row number: the last part says it
        args = args[-1:]
    return _speak(step.action.lower(), row["say_hi"], row["say_en"], dict(zip(slots, args, strict=False)))


def phrase(key: str, **values: str) -> Said:
    """One sentence from phrases.yaml, for example phrase("driver_keep", station="Station 4")."""
    row = phrases()["say"][key]
    return _speak(key, row["hi"], row["en"], values)


def clip_texts() -> dict[str, dict[str, str]]:
    """Every clip there must be: {"hi": {name: text}, "en": {name: text}}."""
    out = {}
    for i, lang in enumerate(("hi", "en")):
        clips = {name: texts[i] for name, texts in _labels().items()}
        clips |= {a.lower(): _sentence(r[f"say_{lang}"]) for a, r in catalogue().items()}
        clips |= {k: _sentence(r[lang]) for k, r in phrases()["say"].items()}
        out[lang] = {name: text[:1].upper() + text[1:] for name, text in clips.items()}
    return out


# ---------------------------------------------------------------- listening


def _words(pattern: str) -> re.Pattern:
    """A pattern that must start and end on word borders. \\b does not work with Devanagari vowel signs."""
    return re.compile(rf"(?<!\S)(?:{_plain(pattern)})(?!\S)")


# Stems with their endings. A false alarm is the permitted mistake, so a stem takes the rest of the word.
DANGER = _words("|".join((
    # smoke, fire, spark
    r"ध[ुू]ं?[आएव]\S*", r"dh(?:u|oo)(?:a|aa|an|aan|wa|waa|wan|va|van|en|ein|e)n?", r"स्मोक\S*", r"smok\S*", r"fumes?",
    r"steam\S*", r"आग", r"aa*g", r"agg", r"फायर\S*", r"fire\S*", r"फ्लेम\S*", r"flam\S*", r"लपट\S*", r"lapat\S*",
    r"शोल\S*", r"चिं?न?गार\S*", r"chin?ga+r\S*", r"(?:स्|स)?पार्क\S*", r"spark\S*", r"sizzl\S*", r"crackl\S*",
    # smell
    r"बदबू\S*", r"बद बू", r"बू", r"boo", r"bad ?b(?:u|oo)\S*", r"महक\S*", r"m[ae]h[ae]k\S*", r"(?:दुर्)?गंध\S*",
    r"(?:dur)?gandh\S*", r"स्मेल\S*", r"smell\S*", r"stink\S*", r"odou?r\S*",
    # swelling, bursting. "फुल" and "full" alone mean a charged battery and are not here.
    r"फूल\S*", r"फुल(?:ा|ी|े|ने|कर|त)\S*", r"ph(?:oo|u)l(?:a|i|e|ke|ne|kar|ta|ti)?", r"phool\S*",
    r"f(?:oo|u)l(?:a|i|e|ne|kar|ta|ti)\S*", r"(?:ph|f)(?:oo|u)l (?:gay|gai|rah|lag)\S*", r"सूज\S*", r"s(?:oo|u)j\S*",
    r"गुब्बार\S*", r"gubba?a?r\S*", r"स्वेल\S*", r"swell\S*", r"swollen", r"bulg\S*", r"bloat\S*", r"puff(?:ed|y|ing)",
    r"deform\S*", r"expand(?:ed|ing)", r"(?!फटाफट)फट(?:[ा-ौ]\S*|न\S*|कर\S*|त\S*)?",
    r"(?!p?h?atafat|fatafat)ph?at+(?:a|i|e|ne|kar|ta|ti)?\S*", r"ph?at ?(?:gay|raha|rahi)\S*", r"धमाक\S*",
    r"dhamak\S*", r"ब्लास्ट\S*", r"blast\S*", r"burst\S*", r"explo\S*", r"crack\S*", r"बूम", r"boom", r"bang",
    # water, acid
    r"पानी\S*", r"pa+ni\S*", r"भीग\S*", r"bh(?:ee|i)g\S*", r"गील\S*", r"g(?:ee|i)l[aei]\S*", r"वाटर", r"water\S*",
    r"wet", r"flood\S*", r"leak\S*", r"लीक\S*", r"रिस रह\S*", r"ris rah\S*", r"तेज़ाब\S*", r"एसिड", r"acid\S*",
    r"tez(?:a|aa)b\S*",
    # shock, short circuit. "current" alone is the everyday word and is not danger.
    r"शॉक\S*", r"शाक", r"shock\S*", r"झटक\S*", r"jhat[a]?k\S*", r"electrocut\S*",
    r"(?:करंट|करेंट|current|karant|karent) (?:\S+ )?(?:लग|मार)\S*",
    r"(?:current|karant|karent) (?:\S+ )?(?:lag(?:a|i|e|ta|ti)?|ma+r\S*)",
    r"(?:करंट|current) (?:\S+ ){0,3}(?:बॉडी|हाथ|body|haa?th)\S*", r"(?:को|ko) (?:करंट|current)",
    r"(?:शॉर्ट|शार्ट|short|shot) ?(?:सर्किट|circuit)\S*",
    # heat, burning, melting, black marks
    r"गरम\S*", r"गर्म\S*", r"ga+ra+m\S*", r"garm\S*", r"तप (?:रह|गय)\S*", r"तपत\S*", r"tap (?:rah|gay)\S*",
    r"हॉट", r"hot", r"हीट\S*", r"ओवर ?हीट\S*", r"heat\S*", r"over ?heat\S*", r"warm\S*", r"boil\S*",
    r"पिघल\S*", r"pigh(?:al|l)\S*", r"मेल्ट\S*", r"melt\S*", r"जल(?:[ा-ौ]\S*|न\S*|कर\S*|त\S*)?",
    r"जल (?:गय|रह|चुक)\S*", r"झुलस\S*", r"ja+l(?:a|i|e|ta|ti|te|n\w*|kar\w*)?",
    r"ja+l (?:gay|gai|gya|gyi|rah|rhi|rha)\S*",
    r"jhulas\S*", r"बर्न\S*", r"burn\S*", r"scorch\S*", r"charr?ed", r"blister\S*", r"काल[ाीे] (?:पड़|हो|हु)\S*",
    r"kaa?l[aie] (?:pad|ho|hu)\S*",
    # said outright
    r"डेंजर", r"खतर\S*", r"khat(?:a)?r\S*", r"danger\S*", r"emergency", r"बचाओ", r"bachao",
)))
_LIT = _words(r"जल(?:ता|ती| रह\S*)?|ja+l(?:ta|ti| rah\S*| rhi| rha)?")
_LAMP = r"(?:बत्ती|लाइट|लैंप|bat+i|light|lamp|indicator)"
_THING = _words(r"कुछ|प्लग|तार|बैटरी|सॉकेट|kuch|plug|ta+r|wire|battery|socket")

_NOT = r"(?:नहीं|नही|nahi|nahin|nahee|nai)"
# "koi dhuan ya badbu nahi hai". Only words of "there is none" may follow the denial.
_DENIED_HI = _words(
    rf"(?:कोई |koi )?§(?: (?:या|और|ना|ya|aur|or|and|na)(?: कोई| koi)? §)*(?: (?:भी|तो|वगैरह|bhi|to|vagera|vagairah))*"
    rf" {_NOT}(?: (?:है|हे|हैं|हो|आ|रहा|रही|दिख|कुछ|जी|भाई|hai|he|hain|ho|aa|raha|rahi|dikh|kuch|ji|sir|bhai))*(?=$)"
)
_DENIED_EN = _words(
    r"(?:no|not|without|नो)(?: any| a)? §(?: (?:or|and|no|not)(?: any| a)? §)*(?: (?:here|sir|at all|anywhere))*(?=$)"
)


def _clauses(text: str) -> list[str]:
    parts = re.split(r"[,.!?;:।॥\n]+|(?<!\S)(?:but|लेकिन|मगर|lekin|magar)(?!\S)", text)
    return [c for p in parts if (c := " ".join(re.sub(r"[-_/()\"“”…|]+", " ", p).split()))]


def _danger(clauses: list[str], step: str) -> tuple[bool, list[str]]:
    """(danger heard, the clauses without the dangers that were plainly denied).

    A denial counts only as the answer to SMELL_HEAT. Anywhere else a danger word is a danger.
    """
    rest = []
    for clause in clauses:
        # "the lamp is burning" in Hindi is jal rahi: a lit lamp, not a fire.
        clause = re.sub(rf"(?<!\S)({_LAMP}(?: तो| भी| नहीं| to| bhi| nahi)?) (?:{_LIT.pattern})", r"\1 lit", clause)
        if step in ("LOOK_LAMP", "LOOK_LIGHTS") and not _THING.search(clause):
            clause = _LIT.sub("lit", clause)
        marked = DANGER.sub("§", clause)
        if "§" in marked:
            if step != "SMELL_HEAT":
                return True, []
            for denied in (_DENIED_HI, _DENIED_EN):
                found = denied.search(marked)
                if found and "§" not in marked[: found.start()]:
                    marked = marked[: found.start()] + "nahi"
                    break
            if "§" in marked:
                return True, []
        rest.append(marked)
    return False, rest


_UNSURE = _words(rf"pata {_NOT}|{_NOT} pata|पता नहीं|नहीं पता|मालूम नहीं|नहीं मालूम|maloo?m {_NOT}|समझ नहीं\S*|"
                 rf"samajh {_NOT}\S*|dont know|do not know|not sure|no idea|शायद|shayad|maybe")
_CANNOT = _words(
    r"cannot|cant|can not|unable|not able|wont|will not|not possible|impossible|not coming out|"
    r"मुझसे नहीं\S*(?: \S+)?|mujhse nahi\S*(?: \S+)?|"
    rf"(?:निकल|खुल|लग|उठ|हिल|nikal|khul|lag|uth|hil) {_NOT} (?:रह|पा|सक|rah|pa|sak)\S*|"
    rf"{_NOT} (?:कर|हो|लग|निकल|खुल|उठ|मिल|हिल|kar|ho|lag|nikal|khul|uth|mil|hil) ?(?:सक|पा|रह|sak|pa|rah)\S*|"
    rf"{_NOT} (?:होगा|होता|लगेगा|लगता|लग रहा|निकलेगा|निकलता|निकल रहा|करूंगा|करूंगी|कर सकत\S*|hoga|hota|lagega|lagta|"
    r"nikalega|nikalta|karunga|karungi)|(?:time|टाइम|फुर्सत|fursat) (?:नहीं|nahi)"
)
# "theek nahi ho raha" is a complaint about the station, not a refusal of the step.
_STATE = _words(r"ठीक|चालू|चार्ज\S*|करंट|theek|thik|teek|chalu|charg\S*|current|work\S*|fixed")
_FIXED_SURE = _words(
    r"(?:ठीक|चालू|शुरू) (?:हो )?(?:गय|चुक)\S*|(?:theek|thik|teek|chalu|shuru|start) (?:ho )?(?:gay|gya|gyi|gai|chuk)\S*|"
    r"(?:ठीक|चालू|शुरू) हो रह\S*|(?:सही|sahi) (?:हो|ho) (?:गय|gay|gya)\S*|(?:अब|ab) (?:सही|sahi) (?:है|hai)|"
    r"(?:theek|thik|chalu|shuru|start) ho (?:rah|rha|rhi)\S*|(?:चार्ज|charge) (?:हो|ho) \S+|"
    r"चार्जिंग (?:हो रह\S*|शुरू\S*|चालू\S*)|charging (?:ho rah\S*|now|shuru\S*|start\S*|again)|started charging|"
    r"is charging|fixed|resolved|solved|working (?:now|again|fine)|works now|back on"
)
_FIXED = _words(
    r"(?:सब )?ठीक (?:है|हे|हैं)|(?:sab )?(?:theek|thik|teek) (?:hai|he|h|hain)|"
    r"चल (?:गय|रह|पड़)\S*|chal (?:gay|gya|raha|rahi|pad)\S*|its (?:ok|okay|fine|working)|it is (?:ok|okay|fine|working)|"
    r"(?:all|everything|everything is) (?:good|ok|okay|fine)|working"
)
_WILL = _words(r"करता|करती|करते|करूंगा|करूंगी|करेंगे|karta|karti|karte|karunga|karungi|karenge|ill|i will|let me|wait")
_DONE = _words(
    r"हो (?:गय|चुक)\S*|ho (?:gay|gya|gyi|gai|chuk)\S*|"
    r"(?:कर|लगा|निकाल|दबा|बदल|उठा|रख|डाल|हटा)(?: कर)? (?:दिय|दी|लिय|ली|चुक)\S*|"
    r"(?:kar|laga|nikal|daba|badal|utha|rakh|dal|hata)(?: kar)? (?:diy|di|dia|liy|li|lia|chuk)\S*|"
    r"किया|kiya|done|finished|"
    r"did it|i did|plugged (?:it )?(?:in|back)\S*|(?:moved|pushed|reset|removed|changed|kept) it"
)
_NEG = _words(rf"{_NOT}|न|ना|na|no|nope|not|नो|isnt|arent|doesnt")
_YES = _words(r"हां|हा|जी|हम्म|बिल्कुल|यस|haa*n?|han|hanji|haanji|ji|hmm+|bilkul|yes|yeah|yep|yup|sahi|सही")
_A_YES = r"(?:हां|हा|जी|यस|बिल्कुल|सही|है|haa*n?|han|hanji|haanji|ji|yes|yeah|yep|yup|bilkul|sahi|hai)"
_PLAIN_YES = _words(rf"{_A_YES}(?: {_A_YES})*")
_SOMETHING = _words(r"कुछ है|kuch hai|something")
_LEADING_NO = re.compile(rf"^(?:जी |ji )?(?:{_NOT}|no|nope) ")
_ON = _words(r"lit|on|चालू|chalu|चल रह\S*|chal rah\S*|working|आ रही|aa rahi")
_OFF = _words(r"बंद|band|off|गय\S*|चली गय\S*|gayi|gai|gone|dark|अंधेरा|andhera|बुझ\S*|bujh\S*|dead")
_DOWN = _words(r"नीचे|neeche|niche|down|गिर\S*|gir\S*|tripped|ट्रिप\S*|off|बंद|band")
_UP = _words(r"ऊपर|upar|uppar|oopar|up|on|चालू|chalu")

_NUM = rf"(?:\d+|{'|'.join(sorted((re.escape(w) for w in NUMBERS), key=len, reverse=True))})"
_NOWORD = r"(?:number|nambar|numbar|no|नंबर|नम्बर)"
_NO = rf"(?:{_NOWORD} )?"
_SOCK = r"(?:socket|soket|सॉकेट|साकेट)"
_BATT = r"(?:battery|batri|बैटरी)"
_BATTERY = _words(rf"{_BATT} {_NO}(?P<a>{_NUM})|(?P<b>{_NUM}) (?:{_NOWORD} )?(?:wali |वाली )?{_BATT}")
_SOCKET = _words(rf"{_SOCK} {_NO}(?P<a>{_NUM})|(?P<b>{_NUM}) (?:{_NOWORD}(?: {_SOCK})?|{_SOCK})")
_BARE = re.compile(rf"(?P<a>{_NUM})(?: (?:{_NOWORD}|में|पे|पर|वाले|वाला|mein|me|pe|wale|wala|है|hai|जी|ji))*")

_QUESTIONS = ("SMELL_HEAT", "LOOK_LIGHTS", "LOOK_BREAKER", "LOOK_LAMP")
_TOLD_WHERE = "WHERE"


_NO_WORD = rf"(?:{_NOT}|ना|na|no|nope|nothing|none)"
_FILL = (r"(?:कुछ|कोई|भी|तो|जी|सर|भाई|बिलकुल|बिल्कुल|ऐसा|अभी|यहां|है|हे|हैं|दिख|रहा|kuch|koi|bhi|to|ji|sir|bhai|bilkul|aisa|"
         r"abhi|yahan|hai|hain|dikh|raha|at all|there|here|is|it)")
_OK_WORD = r"(?:ठीक|सही|theek|thik|teek|sahi|fine|ok|okay|good)"
_PLAIN_NO = _words(rf"(?:{_FILL} )*{_NO_WORD}(?: (?:{_FILL}|{_NO_WORD}))*")
_ALL = r"(?:सब|sab|all|everything|everything is|its)"
_ALL_OK = _words(rf"(?:(?:{_NO_WORD}|{_FILL}) )*(?:{_ALL} )?{_OK_WORD}(?: {_FILL})*")


def _all_clear(clauses: list[str]) -> bool:
    """Every part is a plain "no" or "all fine". "theek nahi hai" and "abhi dekha nahi" are neither."""
    return all(_PLAIN_NO.fullmatch(c) or _ALL_OK.fullmatch(c) for c in clauses)


def _value(match: re.Match) -> int:
    word = match["a"] or match.groupdict().get("b")
    return int(word) if word.isdigit() else NUMBERS[word]


def _answer(clauses: list[str], step: str) -> Claim | None:
    """Yes or no to a question step, or to a question nobody named."""
    text = " ".join(clauses)
    yes, neg = bool(_YES.search(text)), bool(_NEG.search(text))
    if step == "SMELL_HEAT":
        if _all_clear(clauses):  # only this lets a hand near the charger
            return Claim("answer", "no")
        something = _SOMETHING.search(text) or (yes and not _FIXED.search(text))
        return Claim("hazard", "yes") if something and not neg else None
    if not step:
        if all(_PLAIN_NO.fullmatch(c) for c in clauses):
            return Claim("answer", "no")
        return Claim("answer", "yes") if all(_PLAIN_YES.fullmatch(c) for c in clauses) else None
    # "upar" is the no of a breaker, "band" the no of a lamp. "upar nahi hai" denies the no: ask again.
    yes_word, no_word = (_DOWN, _UP) if step == "LOOK_BREAKER" else (_ON, _OFF)
    on, off = bool(yes_word.search(text)), bool(no_word.search(text))
    if neg:
        inner = bool(_NEG.search(_LEADING_NO.sub("", text)))
        return None if off and inner else Claim("answer", "no")
    if on or off:
        return None if on and off else Claim("answer", "yes" if on else "no")
    return Claim("answer", "yes") if yes else None


def understand(text: str, lang: str = "hi", open_step: str | Step | None = None) -> list[Claim]:
    """What somebody said, as claims. `lang` is not needed: the rules read all four forms at once."""
    step = str(open_step or "").split(":")[0]
    clauses = _clauses(_norm(text))
    danger, clauses = _danger(clauses, step)
    if danger:
        return [Claim("hazard", text)]
    said = " ".join(clauses)
    unknown = [Claim("unknown", text)]
    if not said or _UNSURE.search(said):
        return unknown

    battery = socket = None
    rest = said
    if found := _BATTERY.search(rest):
        battery = f"{_value(found) % 100:02}"
        rest = rest[: found.start()] + " " + rest[found.end() :]
    if found := _SOCKET.search(rest) or (step == _TOLD_WHERE and _BARE.fullmatch(rest.strip())):
        socket = _value(found)
        if not 1 <= socket <= 12:
            return unknown

    claim = None
    neg = bool(_NEG.search(said))
    if _CANNOT.search(said) and not (_STATE.search(said) and step not in _QUESTIONS and not _words(
            r"cannot|cant|can not|unable|not able|मुझसे|mujhse").search(said)):
        claim = Claim("cannot")
    elif _FIXED_SURE.search(said) and not neg:
        claim = Claim("fixed")
    elif _DONE.search(said) and not neg:
        claim = Claim("done")
    elif step in _QUESTIONS:
        claim = _answer(clauses, step)
    elif _FIXED.search(said) and not neg and not _WILL.search(said):
        claim = Claim("fixed")
    elif not step:
        claim = _answer(clauses, step)

    if claim:
        return [Claim(claim.kind, claim.value, socket, battery, claim.confidence)]
    if socket is not None:
        return [Claim("where", None, socket, battery)]
    return unknown


def from_tap(tap: str, open_step: str | Step | None = None) -> Claim:
    """A button as a claim. A socket number is the answer to WHERE; "yes" to SMELL_HEAT is danger."""
    step = str(open_step or "").split(":")[0]
    if tap == "hazard" or (step == "SMELL_HEAT" and tap == "yes"):
        return Claim("hazard", tap)
    if tap in ("yes", "no"):
        return Claim("answer", tap)
    if tap in ("done", "cannot", "fixed"):
        return Claim(tap)
    if tap.isdigit() and 1 <= int(tap) <= 12:
        return Claim("where", None, int(tap))
    return Claim("unknown", tap)
