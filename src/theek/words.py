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
        # A shop says "zero seven" for battery 07, not "seven". The whole number came back from speech
        # recognition far more often than digit by digit ("chaar saat"): 60 of 100 against 31.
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
    # What a person notices, beyond the words above. Latin spellings drop vowels ("fhul", "jhtka", "grm").
    # changed shape: a swelling cell
    r"(?:ph|fh)(?:oo|uu|u)l\S*", r"fhoo?l\S*", r"उभ(?:र|ार)\S*", r"ubh(?:a|aa)?r\S*", r"तुंब\S*", r"तूंब\S*",
    r"tumb[ae]\S*",
    r"(?:पेट|pet) (?:\S+ )?(?:निकल|फूल|nikal|phool)\S*", r"(?:मोटा|मोटी|गोल|टेढ़ा|टेढ़ी) (?:\S+ )?(?:हो|हु)\S*",
    r"(?:mota|moti|gol|tedh?[aie]) (?:\S+ )?(?:ho|hu)\S*", r"पिचक\S*", r"pichak\S*",
    r"(?:shape|शेप|आकार) (?:\S+ )?(?:बिगड़|खराब|बदल|bigad|kharab|badal|chang)\S*", r"(?:out of|changed|losing) shape",
    r"(?:पहले जैसा|pehle jaisa) (?:\S+ )?(?:नहीं|nahi|nhi)", r"not (?:flat|straight)", r"warp\S*", r"bent", r"split\S*",
    r"like a (?:balloon|ball|drum|pot)", r"(?:ढक्कन|dhakkan) (?:उठ|खुल|uth|khul)\S*", r"बाहर (?:को )?निकल आ\S*",
    r"bahar (?:ko )?nikal aa?y\S*", r"दरार\S*", r"daraa?r\S*",
    # changed colour
    r"(?:काला|काली|kaala|kala) (?:काला|काली|kaala|kala|निशान|धब्ब\S*|nishaan?|dhabb?a)",
    r"(?:भूरा|भूरी|पीला) (?:पड़|हो)\S*",
    r"(?:bhoora|bhura|peela|pila) (?:pad|ho)\S*", r"brown\S*", r"blacken\S*", r"turn(?:ed|ing) (?:black|brown|yellow)",
    r"(?:black|brown|burn) (?:mark|spot|patch)\S*", r"discolou?r\S*", r"(?:रंग|rang) (?:बदल|उड़|badal|ud)\S*",
    r"colou?r (?:has )?chang\S*", r"कालिख", r"kalikh", r"soot",
    # sound
    r"चटक\S*", r"चट चट", r"chata?k", r"chat chat", r"तड़ ?तड़\S*", r"tad ?tad\S*", r"पटाख\S*", r"patakh\S*", r"फुस\S*",
    r"(?:ph|f)us+", r"सीटी", r"seeti", r"s{3,}", r"hiss\S*", r"siz+l\S*", r"crackl\S*", r"buzz\S*", r"popp(?:ed|ing)",
    r"pop (?:sound|noise)",
    r"(?:ajeeb|अजीब|weird|strange|funny) (?:\S+ )?(?:आवाज\S*|awaa?z|aawaz|sound|noise|mehak|महक)",
    r"(?:अंदर से|andar se|from inside) (?:\S+ ){0,3}(?:आवाज\S*|awaa?z|aawaz|sound|noise)",
    r"(?:sound|noise) (?:\S+ ){0,2}(?:from inside|inside)",
    # light where there should be none. A lamp that glows is an answer; something glowing inside is not.
    r"(?:अंदर|andar|inside|behind|पीछे|peeche) (?:\S+ ){0,4}(?:चमक|लाल|नारंगी|orange|chamak|glow|red|la+l)\S*",
    r"(?:orange|नारंगी) (?:\S+ ){0,3}(?:चमक|chamak|glow|light)\S*", r"(?:लाल लाल|la+l la+l)",
    r"(?:something|कुछ|kuch) (?:\S+ ){0,3}(?:चमक|chamak|glow|flash)\S*", r"flash(?:es|ed|ing)?", r"अंगार\S*",
    r"angaa?r\S*",
    r"embers?",
    # eyes, throat, breath
    r"(?:आंख\S*|aa?nkh\S*|eyes?) (?:\S+ ){0,3}(?:जल|चुभ|पानी|jal|chubh|pa+ni|burn|sting|water|itch)\S*", r"मिर्च\S*",
    r"mirch\S*", r"sting\S*", r"irritat\S*", r"खांस\S*", r"khaa?ns\S*", r"cough\S*",
    r"(?:गला|गले|gala|gale) (?:\S+ )?(?:खराब|जल|खिच|बैठ|kharab|jal|khich|baith)\S*", r"throat",
    r"(?:सांस|saa?ns) (?:\S+ )?(?:नहीं|लेने|फूल|रुक|nahi|nhi|lene|phool|ruk)\S*", r"breath\S*", r"chok(?:e|ed|ing)",
    r"suffocat\S*", r"(?:दम|da?um|dam) (?:घुट|ghut)\S*", r"चक्कर\S*", r"chakkar aa\S*", r"(?:उल्टी|ulti) (?:आ|aa)\S*",
    r"dizz\S*", r"nause\S*", r"(?:नाक|naak) (?:में|me|mein)",
    # air
    r"भाप\S*", r"bhaa?[fp]\S*", r"vapou?r\S*", r"haz[ey]", r"धुंध\S*", r"dhundhla\S*", r"mist", r"fog\S*",
    # in the hand
    r"jh?a?t+a?k(?:a|e|aa)\S*", r"झनझन\S*", r"झुनझुन\S*", r"सनसन\S*", r"jh[au]njh[au]n\S*", r"sansan\S*", r"tingl\S*",
    r"numb", r"सुन्न", r"sunn", r"zapp?\S*", r"(?:बिजली|bijli) (?:लगी|मार\S*|maar\S*)",
    r"(?:हाथ|haa?th) (?:\S+ )?(?:चिपक|chipak)\S*",
    r"(?:हाथ|haa?th|hand) (?:नहीं|nahi|nhi) (?:लगा|रख|laga|rakh) (?:पा|pa)\S*",
    r"(?:छुआ|chhua|chua) (?:नहीं|nahi) (?:जा|ja)\S*",
    r"too \S+ to touch", r"grm\S*", r"आंच", r"aanch", r"भट्ट\S*", r"bhatt?i", r"oven", r"furnace", r"तंदूर", r"tandoor",
    r"उबल\S*", r"ubal\S*", r"scald\S*", r"सिक रह\S*", r"sik (?:rah|rha)\S*", r"(?:सेक|सेंक) (?:लग|आ)\S*",
    r"se[nk]+ (?:lag|aa)\S*",
    r"cook(?:ed|ing)",
    # melting, burning out
    r"गल (?:गय|रह)\S*", r"gal (?:gay|gya|rah)\S*", r"चिपचिप\S*", r"chip ?chip\S*", r"sticky", r"gooey", r"नरम",
    r"naram",
    r"soft(?:ened|ening)?", r"सुलग\S*", r"sulag\S*", r"smou?lder\S*", r"धधक\S*", r"भभक\S*", r"bhabhak\S*", r"फुंक\S*",
    r"phunk\S*", r"funk (?:gay|gya)\S*", r"राख", r"raakh", r"ash(?:es)?",
    # water and other liquid, from anywhere
    r"टपक\S*", r"tapa?k\S*", r"टप टप", r"tap tap", r"बूंद\S*", r"boond\S*", r"drip\S*", r"drops? (?:\S+ )?from",
    r"damp",
    r"moist\S*", r"soak\S*", r"puddle\S*", r"seep\S*", r"liquid", r"लिक्विड", r"सीलन", r"se+lan", r"नमी", r"nami",
    r"रिसाव", r"बह रह\S*", r"beh rah\S*", r"(?:छत से|chh?at se|from the (?:ceiling|roof))",
    r"(?:chai|chaay|चाय|juice|जूस|coffee|कॉफी|drink) (?:\S+ )?(?:गिर|gir|spill)\S*",
    # bare or damaged wire
    r"(?:तार|taa?r|wires?) (?:\S+ )?(?:कट\S*|खुल\S*|नंग\S*|छिल\S*|kat[ae]?|khul[ae]|nang[ae]|chhil\S*|cut|exposed|"
    r"naked)",
    r"(?:नंगा|नंगी|nang[ai]|bare|exposed) (?:तार|taa?r|wire)\S*",
    # more of the same signs
    r"(?:pet|पेट) (?:\S+ )?(?:bahar|बाहर)", r"भं?न+", r"bhann?",
    r"(?:kuch|कुछ|something) (?:\S+ )?(?:chamk|चमक|flash)\S*",
    r"(?:गले|gale|gala|गला) (?:\S+ )?(?:खराश|kharash)", r"(?:सिर|sar|sir) (?:घूम|भारी|दर्द|ghoom|bhaari|bhari|dard)\S*",
    r"(?:छत|chh?at|ceiling|roof) (?:\S+ )?(?:चू|chu|chuu|leak)\S*",
    r"(?:current|करंट) (?:\S+ )?(?:mehsoos|महसूस|through)",
    r"(?:wire|taa?r|तार|cable) (?:\S+ ){0,2}(?:उतर|utar|kaat|काट|कुतर|kutar)\S*",
    r"(?:gas|गैस) (?:\S+ )?(?:nikal|निकल|leak)\S*",
    r"(?:white|safed|सफेद) (?:\S+ )?(?:gas|गैस|fumes?)",
    # said outright
    r"डेंजर", r"खतर\S*", r"khat(?:a)?r\S*", r"danger\S*", r"emergency", r"बचाओ", r"bachao",
)))
_LIT = _words(r"जल(?:ता|ती| रह\S*)?|ja+l(?:ta|ti| rah\S*| rhi| rha)?")
# Without a word for the lamp only "is burning" can mean it: "charger jal gaya" is a burnt charger.
_LIT_NOW = re.compile(_LIT.pattern + r"(?! (?:ga|gya|gyi|chuk|गय|गई|गए|चुक))")
_LAMP = r"(?:बत्ती|लाइट|लैंप|bat+i|light|lamp|indicator)"
_THING = _words(
    r"कुछ|सब|प्लग|तार|बैटरी|सॉकेट|चार्जर|स्विच|बोर्ड|रैक|मशीन|kuch|sab|plug|ta+r|wire|battery|socket|charger|switch|board|"
    r"rack|machine"
)

_NOT = r"(?:नहीं|नही|nahi|nahin|nahee|nai|nhi)"
# Words that stand between a danger and its "nahi", and may follow it: "garam nahi lag rahi".
_BETWEEN = (r"(?:भी|तो|वगैरह|जैसा|वैसा|कुछ|कहीं|कोई|हुई|हुआ|लगी|निकला|वाली|वाला|बात|दिक्कत|"
            r"problem|bhi|to|vagera|vagairah|jaisa|waisa|kuch|kahin|koi|hui|hua|lagi|nikla|wali|wala|baat|dikkat)")
_TAIL = (r"(?:है|हे|हैं|हो|आ|रहा|रही|हुआ|हुई|लग|लगा|लगी|निकला|निकली|मिला|दिख|laga|lagi|nikla|nikli|mila|कुछ|जी|भाई|"
         r"h|hai|he|hain|ho|aa|raha|rahi|rha|rhi|hua|hui|lag|dikh|"
         r"kuch|ji|sir|bhai|there|coming|anywhere|here|at all)")
# "koi dhuan ya badbu nahi hai", and lists of them: "smell bhi nahi heat bhi nahi".
_DENIED_HI = _words(
    rf"(?:कोई |koi )?§(?: (?:(?:या|और|ना|ya|aur|or|and|na|nor) )?(?:कोई |koi )?§)*(?: {_BETWEEN})*"
    rf" (?:{_NOT}|not)(?: {_TAIL})*(?=$| (?:(?:या|और|aur|or|ya) )?(?:कोई |koi )?§| no | na | not )"
)
# The denial comes first: "no smoke no smell", "not hot and no water", "na dhuan na badbu".
_NEGATOR = (r"(?:no|not|nothing|without|nor|neither|नो|नाट|none of (?:them|these|it) (?:is|are))"
            r"(?: (?:any|a|is|was|sign of|even|koi|कोई))?")
_AND = rf"(?:(?:or|and|ya|aur|या|और) (?:{_NEGATOR} )?|{_NEGATOR} )"  # a list needs a joining word
_DENIED_EN = _words(rf"{_NEGATOR} §(?: {_AND}§)*(?: (?:here|sir|at all|anywhere))*")

# "na dhuan na badbu". Only as a pair: a single "na" is also the tag of "dekho na dhuan".
_NA = r"(?:na|ना) (?:(?:koi|कोई|kuch|कुछ) )?§(?: (?:निकला|निकली|हुआ|लगा|आ रहा|nikla|hua|laga|aa raha))?"
_DENIED_NA = _words(rf"{_NA}(?: (?:(?:aur|ya|और|या) )?{_NA})+")

# "burning smell", "jalne ki badbu": one thing, so one denial covers it.
_BURNT_SMELL = _words(
    r"(?:burn\S*|ja+l\S*|जल(?:ने|ा|ी)?)(?: (?:ki|की|jaisi|जैसी))?(?= (?:smell\S*|स्मेल\S*|बदबू\S*|महक\S*|bad ?bu\S*))"
)

# Everyday talk with a danger word in it and no danger. Not stripped when something fell or spilled.
_HARMLESS = _words(
    r"(?:paani|pani|पानी) (?:pee|pi|peene|peeke|पी|पीने|पीकर)\S*(?: ke| के)?|water bottles?|"
    r"(?:paani|pani|पानी) (?:ki|की) (?:bottle|botal|बोतल)\S*|"
    r"(?:paani|pani|पानी) (?:भी |bhi )?(?:नहीं |nahi |nhi )?(?:पिया|piya)|"
    r"(?:garam|गरम|गर्म) (?:chai|chaay|चाय|khana|खाना|samosa|समोसा)|"
    r"(?:chai|chaay|चाय) (?:\S+ )?(?:garam|गरम|गर्म)(?: (?:wali|वाली))?|smoking (?:\S+ )?(?:allowed|mana|मना)"
)
_SPILL = _words(r"gir\S*|गिर\S*|spill\S*|fell|dropped")
# The weather, not the rack.
_WEATHER = _words(r"delhi|दिल्ली|mausam|मौसम|weather")
_HEAT_TALK = _words(r"garmi|गरमी|गर्मी|heat")
_EQUIPMENT = _words(r"charger|चार्जर|battery|batri|बैटरी|socket|सॉकेट|rack|रैक|plug|प्लग|wire|तार")


_BODY = r"haa?th|हाथ|hands?|ungli\S*|उंगली\S*|उंगलि\S*|fingers?|aa?nkh\S*|आंख\S*|eyes?|chh?at|छत"
_GEAR = _words(rf"battery|बैटरी|dabb[ae]|डिब्ब\S*|डब्ब\S*|charger|चार्जर|plug|प्लग|taa?r|तार|"
              rf"wire|rack|रैक|floor|फर्श|farsh|{_BODY}")
_BODY = _words(_BODY)
_BUT = _words(r"par|पर|but|lekin|लेकिन|magar|मगर|pr")


def _clauses(text: str) -> list[str]:
    parts = re.split(r"[,.!?;:।॥\n]+|(?<!\S)(?:but|लेकिन|मगर|lekin|magar)(?!\S)", text)
    return [c for p in parts if (c := " ".join(re.sub(r"[-_/()\"“”…|]+", " ", p).split()))]


def _without_echoes(clause: str) -> str:
    """Hindi doubles a word with a v: "chingari vingari". The echo says nothing new."""
    out: list[str] = []
    for word in clause.split():
        if not (out and word[0] in "vwव" and len(word) >= max(2, len(out[-1]) - 1) and out[-1].endswith(word[1:])):
            out.append(word)
    return " ".join(out)


def _danger(clauses: list[str], step: str) -> tuple[bool, list[str]]:
    """(danger heard, the clauses without the dangers that were plainly denied).

    Every danger word needs its own denial or a shared list: one left over is a danger. For SMELL_HEAT a denial is
    the answer, so "nahi" stays; anywhere else it is aside talk ("kar diya, no spark") and goes.
    """
    left = "nahi" if step == "SMELL_HEAT" else ""
    rest = []
    for clause in clauses:
        clause = _without_echoes(clause)
        if not _SPILL.search(clause):
            clause = _HARMLESS.sub("", clause)
            if _WEATHER.search(clause) and not _EQUIPMENT.search(clause):
                clause = _HEAT_TALK.sub("", clause)
        # "the lamp is burning" in Hindi is jal rahi: a lit lamp, not a fire.
        clause = re.sub(rf"(?<!\S)({_LAMP}(?: तो| भी| नहीं| to| bhi| nahi)?) (?:{_LIT.pattern})", r"\1 lit", clause)
        if step in ("LOOK_LAMP", "LOOK_LIGHTS") and not _THING.search(clause):
            clause = _LIT_NOW.sub("lit", clause)
        looked = " ".join(_LOOKED.sub("", clause).split())  # "garam nahi hai haath rakh ke dekha"
        marked = DANGER.sub("§", " ".join(_BURNT_SMELL.sub("", looked).split()))
        marked = _DENIED_HI.sub(left, _DENIED_EN.sub(left, _DENIED_NA.sub(left, marked)))
        if "§" in marked:
            return True, []
        if marked := " ".join(marked.split()) or ("" if looked == clause else clause):
            rest.append(marked)
    return False, rest


_UNSURE = _words(
    rf"pata {_NOT}|{_NOT} pata|पता नहीं|नहीं पता|मालूम नहीं|नहीं मालूम|maloo?m {_NOT}|समझ नहीं\S*|samajh {_NOT}\S*|"
    r"dont know|do not know|didnt understand|did not understand|dont understand|not sure|no idea|matlab|मतलब|"
    r"kaun ?sa|कौन ?सा|शायद|shayad|maybe"
)
_WORKING = r"(?:charg\S*|चार्ज\S*|light|लाइट|बत्ती|chalu|चालू|start\S*|current|करंट|hua|हुआ|aa?ya|आया)"
_STILL_DEAD = _words(rf"{_WORKING} (?:\S+ )?(?:{_NOT}|not)|(?:{_NOT}|not) (?:\S+ )?{_WORKING}")
_REFUSAL = _words(r"cannot|cant|can not|unable|not able|मुझसे|mujhse|डर (?:लग|रह)\S*|dar (?:lag|rah)\S*|scared")
_CANNOT = _words(
    r"cannot|cant|can not|unable|not able|wont|will not|not possible|impossible|not coming out|possible (?:नहीं|"
    r"nahi|nhi)|"
    r"no (?:place|space|room) (?:to|for)|(?:जगह|jagah) (?:नहीं|nahi|nhi)|(?:फंस|फस|fas|phas|fans)(?:ा|ी|a|i) \S+|"
    rf"{_NOT} \S*(?:ऊंग[ाी]|skt\S*)|{_NOT} \S+ (?:सकत\S*|sakt\S*|skt\S*)|"
    r"(?:not|am not) (?:touching|doing|going to|moving|pulling)|scared|afraid|stuck|jammed|occupied|not empty|"
    r"मुझसे नहीं\S*(?: \S+)?|mujhse nahi\S*(?: \S+)?|डर (?:लग|रह)\S*|dar (?:lag|rah)\S*|"
    r"(?:अटक|फंस|जाम)(?: (?:गय|हो|रह)\S*)|(?:atak|phans|fas|jam) (?:gay|gya|gai|ho|rah)\S*|"
    r"टूट\S*|to+t[ae] (?:hu\S*|gay\S*)|tu+t(?:a|i|e)(?: \S+)?|broken|"
    rf"(?:निकल|खुल|लग|उठ|हिल|nikal|khul|lag|uth|hil)(?: ही| hi)? {_NOT} (?:रह|पा|सक|rah|rha|pa|sak)\S*|"
    rf"{_NOT} (?:कर|हो|लग|निकल|खुल|उठ|मिल|हिल|kar|ho|lag|nikal|khul|uth|mil|hil) ?(?:सक|पा|रह|sak|pa|rah)\S*|"
    rf"{_NOT} (?:\S+ )?(?:सकत\S*|सकूं\S*|sakt\S*|paung\S*|पाऊंग\S*)|{_NOT} \S*(?:ूंग[ाी]|ung[ai])|"
    rf"{_NOT} (?:होगा|होगी|होता|लगेगा|लगता|लग रहा|निकलेगा|निकलता|निकल रहा|hoga|hogi|hota|lagega|lagta|nikalega|"
    rf"nikalta)|"
    rf"(?:खाली|khali)(?: ही| hi)? {_NOT}|(?:time|टाइम|फुर्सत|fursat) (?:नहीं|nahi)"
)
# Not now: said only if nothing was done.
_LATER = _words(
    r"(?:बाद|baad) (?:में|मे|me|mein) \S+|फिर (?:कर|देख)\S*|phir (?:kar|dekh)\S*|later|after (?:some|a) (?:time|while)|"
    r"रुक (?:जा|ज़रा)\S*|रुकजा|ruk ?ja|गाहक|ग्राहक|gahak|grahak|customers?|ताला|ta+la|locked|चाबी|cha+bi|"
    r"बाहर (?:आया|गया|हूं)\S*|bahar (?:aaya|aya|gaya|hoon|hu)|not at the (?:shop|station)|i am (?:out|away)"
)
# "theek nahi ho raha" is a complaint about the station, not a refusal of the step.
_STATE = _words(r"ठीक|चालू|चार्ज\S*|करंट|theek|thik|teek|chalu|charg\S*|current|work\S*|fixed")
# Said outright, even when a question was asked.
_FIXED_SAID = _words(
    r"(?:ठीक|चालू|शुरू) (?:हो )?(?:गय|चुक)\S*|(?:theek|thik|teek|chalu|shuru|start) (?:ho )?(?:gay|gya|gyi|gai|"
    r"chuk)\S*|"
    r"हो (?:गया|गई|गयी) (?:ठीक|सही)|ho (?:gaya|gya|gayi|gyi) (?:theek|thik|sahi)|"
    r"(?:सही|sahi) (?:हो|ho) (?:गय|gay|gya)\S*|(?:चार्ज|charge) (?:हो|ho) \S+|"
    r"चार्जिंग (?:हो रह\S*|शुरू\S*|चालू\S*)|charging (?:ho rah\S*|now|shuru\S*|start\S*|again)|started charging|"
    r"is charging|fixed|resolved|solved|works now|working perfectly|back on|solve (?:हो|ho) \S+|"
    r"(?:दिक्कत|dikkat|problem) (?:खत्म|khatam)|"
    r"(?:बैटरी|battery|batteries) (?:\S+ )?(?:भर|bhar) (?:रह|rah|rh)\S*|"
    r"वापस (?:\S+ )?(?:on|चालू|ऑन) हो\S*|wapas (?:\S+ )?(?:on|chalu) ho\S*"
)
# "light chalu hai" answers a question; after a step it says the fault is gone.
_FIXED_SURE = _words(
    r"(?:ठीक|चालू|शुरू) हो रह\S*|(?:theek|thik|chalu|shuru|start) ho (?:rah|rha|rhi)\S*|(?:अब|ab) (?:सही|"
    r"sahi) (?:है|hai)|"
    r"working (?:now|again|fine)"
)
_FIXED = _words(
    r"(?:सब )?ठीक (?:है|हे|हैं)|(?:sab )?(?:theek|thik|teek) (?:hai|he|h|hain)|"
    r"(?:सब |sab )?(?:ठीक |theek |thik )?(?:चल (?:गय|रह|पड़)\S*|chal (?:gay|gya|raha|rahi|rha|rhi|pad)\S*)|"
    r"(?:all|everything|everything is) (?:good|ok|okay|fine)|"
    r"its (?:ok|okay|fine|working)|it is (?:ok|okay|fine|working)|working"
)
_WILL = _words(r"करता|करती|करते|करूंगा|करूंगी|करेंगे|karta|karti|karte|karunga|karungi|karenge|ill|i will|let me|wait")
# A verb and "diya" or "liya" is a thing done: "thoons diya", "restart maar diya", "kr diya".
_DONE = _words(
    r"हो (?:गय|चुक)\S*|ho (?:gay|gya|gyi|gai|chuk)\S*|\S+ (?:दिया|दिए|दिये|दी|लिया|लिए|लिये|चुका|चुकी)|"
    r"\S+ (?:diya|diye|dia|liya|liye|lia|chuka|chuke|di|li)(?: (?:hai|h|hain))?|किया|kiya|done|finished|did it|i did|"
    r"(?:i |ive |i have )?(?:switched|pushed|plugged|pulled|moved|removed|reseated|restarted|flipped|turned|put|"
    r"pressed|lifted|inserted|changed|kept|reset|placed|took)(?: (?:it|the|that|them))(?: \S+)*|"
    r"(?:switched|pushed|plugged|pulled) (?:off|on|in|out|back)(?: \S+)*|"
    r"(?:i )?(?:cleared|waited|shifted|swapped|replaced|reconnected)(?: \S+)*|did the \S+(?: \S+)*"
)
_NEG = _words(rf"{_NOT}|न|ना|na|no|nope|not|नो|isnt|arent|doesnt")
_YES = _words(r"हां|हा|जी|हम्म|बिल्कुल|यस|haa*n?|han|hanji|haanji|ji|hmm+|bilkul|yes|yeah|yep|yup|sahi|सही")
_A_YES = r"(?:हां|हा|जी|यस|बिल्कुल|सही|है|haa*n?|han|hanji|haanji|ji|yes|yeah|yep|yup|bilkul|sahi|hai)"
_PLAIN_YES = _words(rf"{_A_YES}(?: {_A_YES})*")
_SOMETHING = _words(r"कुछ है|kuch hai|something")
_LEADING_NO = re.compile(rf"^(?:जी |ji )?(?:{_NOT}|no|nope) ")
# What an answer to each question talks about. A bare yes or no before other talk is not an answer.
_SMALL = (r"(?:हां|हा|जी|यस|बिल्कुल|सही|है|हैं|नहीं|नही|भी|तो|सब|कुछ|अभी|यहां|भाई|भैया|सर|मैडम|यार|अरे|दिख|रह\S*|आ|"
          r"हो|अब|haa*n?|han|"
          r"hanji|haanji|ji|yes|yeah|yep|yup|bilkul|sahi|hai|hain|h|nahi|nahin|nhi|na|no|nope|not|bhi|to|sab|kuch|abhi|"
          r"yahan|bhai|bhaiya|sir|madam|yaar|arre|dikh|rah\S*|rh\S|aa|ho|ab|it|its|is|are|they|the|there|hmm+)")
_TOPIC = {
    "LOOK_LIGHTS": r"लाइट\S*|बत्ती|बिजली|बल्ब|पंखा|पावर|light\S*|batti|bijli|bulb|pankha|fan|power|current|करंट|tubelight",
    "LOOK_LAMP": r"लाइट|बत्ती|लैंप|चार्जर|light|batti|lamp|charger|indicator|green|red|हरी|लाल|hari|laal",
    "LOOK_BREAKER": r"लीवर|स्विच|ब्रेकर|lever|switch|breaker|mcb|trip\S*|main|मेन",
}
_ABOUT = {k: _words(v) for k, v in _TOPIC.items()}
_SMALL_TALK = _words(_SMALL)
# Talk across the counter. It takes the "yes" of "yes brother your change is twenty rupees".
_COUNTER = _words(r"rupees?|rupay\S*|rupaye|रुपय\S*|रुपए|change|udhaar|udhar|उधार|puncture|पंक्चर|kitni battery|कितनी बैटरी")


def _on_topic(clauses: list[str], step: str) -> bool:
    topic = _ABOUT.get(step)
    return all((topic and topic.search(c)) or not _SMALL_TALK.sub("", c).strip() for c in clauses)


_ON = _words(r"lit|glow\S*|on|चालू|chalu|चल रह\S*|chal rah\S*|working|आ रही|aa rahi")
_OFF = _words(r"बंद|band|off|गय\S*|गई|गइ|चली गय\S*|चली गई|gayi|gai|gyi|gone|dark|अंधेरा|andhera|बुझ\S*|bujh\S*|dead")
_CAME = _words(r"(?:aa?|आ|lit) (?:ga\S*|gyi|gya|गय\S*|गई|गइ)")  # "light aa gayi": it came, it did not go
_DOWN = _words(r"नीचे|neeche|niche|down|गिर\S*|gir\S*|tripped|ट्रिप\S*|off|बंद|band")
_UP = _words(r"ऊपर|upar|uppar|oopar|up|on|चालू|chalu")

_NUM = rf"(?:\d+|{'|'.join(sorted((re.escape(w) for w in NUMBERS), key=len, reverse=True))})"
_UNIT = rf"(?:\d|{'|'.join(sorted((re.escape(w) for w, n in NUMBERS.items() if n < 10), key=len, reverse=True))})"
_NOWORD = r"(?:number|nambar|numbar|no|नंबर|नम्बर)"
_NO = rf"(?:{_NOWORD} )?"
_SOCK = r"(?:socket|soket|slot|सॉकेट|साकेट)"
_BATT = r"(?:battery|batri|बैटरी)"
# A battery number is said whole ("saintalis") or digit by digit ("chaar saat", "four seven").
_CODE = rf"(?:{_UNIT} {_UNIT}|{_NUM})"
_BATTERY = _words(rf"{_BATT} {_NO}(?P<a>{_CODE})|(?P<b>{_CODE}) "
                   rf"(?:{_NOWORD} )?(?:(?:wali|wala|वाली|वाला) )?{_BATT}")
_ORDINAL_WORDS = (
    "पहले दूसरे तीसरे चौथे पांचवें छठे सातवें आठवें नौवें दसवें ग्यारहवें बारहवें",
    "pehle doosre teesre chauthe paanchve chhathe saatve aathve nauve dasve gyarahve barahve",
    "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth",
    "pehla dusre tisre chautha panchve chhate satve athve nave dasven gyarve barve",
    "पहला दूसरा तीसरा चौथा पांचवे छठा सातवे आठवे नौवे दसवे ग्यारहवे बारहवे",
)
ORDINALS = {_norm(w): n for words in _ORDINAL_WORDS for n, w in enumerate(words.split(), 1)}
_ORD = rf"(?:{'|'.join(sorted((re.escape(w) for w in ORDINALS), key=len, reverse=True))}|\d+(?:st|nd|rd|th))"
_PLACE = r"(?:khane|khaane|खाने|jagah|जगह|wale|wali|wala|वाले|वाली|वाला|one)"
_SOCKET = _words(rf"{_SOCK} {_NO}(?P<a>{_NUM})|(?P<b>{_NUM}) (?:{_NOWORD}(?: {_SOCK})?|{_SOCK})")
# Only when a place was asked for: "das pe", "aath mein", "paanchve khane mein", "pehle wale".
_AT = _words(
    rf"(?P<c>{_ORD}|{_NUM})(?: {_PLACE})? (?:में|मे|पे|पर|mein|me|pe|par)|(?P<d>{_ORD})(?: (?:{_PLACE}|{_SOCK}))?|"
    rf"(?:in|into|at|on) (?:{_SOCK} )?(?:{_NO})?(?P<e>{_NUM})"
)
_BARE = re.compile(rf"(?P<a>{_NUM})(?: (?:{_NOWORD}|में|पे|पर|वाले|वाला|mein|me|pe|wale|wala|है|hai|जी|ji))*")


def _number(word: str) -> int:
    if word in ORDINALS:
        return ORDINALS[word]
    if word in NUMBERS:
        return NUMBERS[word]
    if " " in word:
        first, second = word.split()
        return 10 * _number(first) + _number(second)
    return int(re.match(r"\d+", word)[0])


def _asked_battery(said: str, code: str) -> tuple[bool, str]:
    """(named, rest): the battery the question was about, in any of the ways it is said, taken out of the sentence."""
    number = int(re.sub(r"\D", "", code)[-2:] or -1)
    for found in re.finditer(rf"(?<!\S)({_CODE})(?: {_NOWORD})?(?: (?:wali|wala|वाली|वाला))?(?!\S)", said):
        if _number(found[1]) % 100 == number:
            rest = said[: found.start()] + said[found.end() :]
            # "chaar number" for battery 04 may be the socket: take it out only if a number is left over.
            if re.search(r"wali|wala|वाली|वाला", found[0]) or re.search(rf"(?<!\S)(?:{_ORD}|{_NUM})(?!\S)", rest):
                return True, rest
    return False, said


_QUESTIONS = ("SMELL_HEAT", "LOOK_LIGHTS", "LOOK_BREAKER", "LOOK_LAMP")
_TOLD_WHERE = "WHERE"


_NO_WORD = rf"(?:{_NOT}|ना|na|no|nope|nothing|none)"
_FILL = (r"(?:कुछ|कोई|भी|तो|जी|सर|भाई|भैया|मैडम|यार|बिलकुल|बिल्कुल|ऐसा|वैसा|जैसा|सब|अभी|यहां|है|हे|हैं|दिख|रहा|kuch|koi|bhi|to|"
         r"ji|sir|bhai|bhaiya|madam|yaar|bilkul|aisa|waisa|jaisa|sab|abhi|yahan|h|hai|hain|dikh|"
         r"raha|at all|like that|such|"
         r"there|here|anywhere|is|it)")
_OK_WORD = (r"(?:ठीक|सही|ठंडा|ठंडी|नार्मल|बढ़िया|theek|thik|teek|sahi|thanda|thandi|normal|badhiya|badiya|fine|ok|okay|"
            r"good|cold|cool|safe|all clear)")
# Said to show that he looked. Not when a "nahi" follows: "check nahi kiya".
_LOOKED = _words(
    rf"(?:(?:check(?:ed)?|चेक|dekh|देख)(?: kar| कर)?(?: liya| लिया)?|haath (?:laga|rakh) ?(?:ke|kar) dekha|"
    rf"हाथ (?:लगा|रख) ?(?:के|कर) देखा|checked|"
    rf"properly|honestly|sach (?:me|mein)|bol (?:raha|rahi) (?:hoon|hu))(?! {_NOT})"
)
_PLAIN_NO = _words(rf"(?:{_FILL} )*{_NO_WORD}(?: (?:{_FILL}|{_NO_WORD}))*")
_ALL = r"(?:सब|sab|all|everything|everything is|its)"
_ALL_OK = _words(rf"(?:(?:{_NO_WORD}|{_FILL}) )*(?:{_ALL} )?{_OK_WORD}(?: (?:{_FILL}|{_OK_WORD}))*")


def _all_clear(clauses: list[str]) -> bool:
    """Every part is a plain "no", "all fine" or "I looked". "theek nahi hai" and "abhi dekha nahi" are none."""
    rest = [c for clause in clauses if (c := " ".join(_LOOKED.sub("", clause).split()))]
    return bool(rest) and all(_PLAIN_NO.fullmatch(c) or _ALL_OK.fullmatch(c) for c in rest)


def _doubt(text: str, claim: Claim | None, lang: str, open_step: str | Step | None) -> bool:
    """An open step and words we cannot read about his body, or after "but" about the gear: ask about danger."""
    text = _LOOKED.sub("", text)
    if not open_step:
        return False
    if not claim:
        return bool(_BODY.search(text))
    tail = _BUT.split(text)
    if len(tail) == 1 or not tail[-1].strip() or not _GEAR.search(text) or _STILL_DEAD.search(tail[-1]):
        return False  # "par" is also "on", and "but it is still not charging" is the ordinary reply
    return understand(tail[-1], lang, open_step)[0].kind in ("unknown", "hazard")


def _answer(clauses: list[str], step: str) -> Claim | None:
    """Yes or no to a question step, or to a question nobody named."""
    text = " ".join(clauses)
    yes, neg = bool(_YES.search(text)), bool(_NEG.search(text))
    if step == "SMELL_HEAT":
        if _all_clear(clauses):  # only this lets a hand near the charger
            return Claim("answer", "no")
        something = _SOMETHING.search(text) or (yes and not _FIXED.search(text) and not _COUNTER.search(text))
        return Claim("hazard", "yes") if something and not neg else None
    if not step:
        if all(_PLAIN_NO.fullmatch(c) for c in clauses):
            return Claim("answer", "no")
        return Claim("answer", "yes") if all(_PLAIN_YES.fullmatch(c) for c in clauses) else None
    # "upar" is the no of a breaker, "band" the no of a lamp. "upar nahi hai" denies the no: ask again.
    yes_word, no_word = (_DOWN, _UP) if step == "LOOK_BREAKER" else (_ON, _OFF)
    text = _CAME.sub("lit", text)
    on, off = bool(yes_word.search(text)), bool(no_word.search(text))
    if not (on or off) and not _on_topic(clauses, step):
        return None
    if neg:
        denied_no = re.search(rf"(?:{no_word.pattern}) (?:\S+ )?{_NOT}(?!\S)", _LEADING_NO.sub("", text))
        return None if denied_no else Claim("answer", "no")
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
    named, rest = False, said
    asked = str(open_step or "").split(":")
    if step in (_TOLD_WHERE, "MOVE") and len(asked) > 1:
        named, rest = _asked_battery(rest, asked[1])
        if named:
            battery = f"{int(re.sub(chr(92) + 'D', '', asked[1])[-2:]):02}"
    # after the asked battery has been read, "battery teen me" is socket three, not battery three
    if not named and (found := _BATTERY.search(rest)):
        battery = f"{_number(found['a'] or found['b']) % 100:02}"
        rest = rest[: found.start()] + " " + rest[found.end() :]
    found = _SOCKET.search(rest)
    if step in (_TOLD_WHERE, "MOVE"):
        found = found or _AT.search(rest) or _BARE.fullmatch(" ".join(rest.split()))
    if found:
        socket = _number(next(v for v in found.groupdict().values() if v))
        if not 1 <= socket <= 12:
            return unknown

    claim = None
    neg = bool(_NEG.search(said))
    refusal = _REFUSAL.search(said)
    if _CANNOT.search(said) and not (_STATE.search(said) and step not in _QUESTIONS and not refusal):
        claim = Claim("cannot")
    elif _FIXED_SAID.search(said) and not neg:
        claim = Claim("fixed")
    elif step in _QUESTIONS and (claim := _answer(clauses, step)):
        pass
    elif step == "SMELL_HEAT" and neg and DANGER.search(_norm(text)):
        claim = Claim("answer", "no")
    elif _FIXED_SURE.search(said) and not neg:
        claim = Claim("fixed")
    elif (  # "done" is no answer to the safety question
        step != "SMELL_HEAT"
        and not neg
        and _DONE.search(_LOOKED.sub("", said))
        and not (step == _TOLD_WHERE and socket)
    ):
        claim = Claim("done")
    elif _LATER.search(said):
        claim = Claim("cannot")
    elif step in _QUESTIONS:
        claim = None
    elif _FIXED.search(said) and not neg and not _WILL.search(said):
        claim = Claim("fixed")
    elif not step:
        claim = _answer(clauses, step)

    if claim and _doubt(_norm(text), claim, lang, open_step):
        return [Claim("hazard", text)]
    if claim:
        return [Claim(claim.kind, claim.value, socket, battery, claim.confidence)]
    if socket is not None:
        return [Claim("where", None, socket, battery)]
    return [Claim("hazard", text)] if _doubt(_norm(text), None, lang, open_step) else unknown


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
