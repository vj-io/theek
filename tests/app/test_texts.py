import re

import pytest
from feeder import Shop, honest

from theek.texts import his_word


@pytest.mark.parametrize("what", ["yes", "no", "fixed", "done", "cannot", "shelf", "socket 12"])
def test_no_english_word_stands_in_the_hindi_trace(what):
    assert not re.search("[a-z]", his_word(what)[1])


def test_the_trace_says_in_hindi_what_he_said():
    shop = Shop().run(4)
    shop.dead = {(shop.site.station.id, 2)}
    shop.run(4)
    while shop.step.step.action not in ("REPLUG", "POWER_CYCLE"):
        shop.say(honest(shop.step.step))
        shop.run()
    heard = [x["text_hi"] for x in shop.case.trace if x["kind"] == "heard"]
    assert heard and not any(re.search("[a-z]", x) for x in heard), heard
