# Spec: words and voice (`src/theek/words.py`, `src/theek/catalogue.yaml`, `web/public/voice/`)

## Speaking
Every sentence the partner hears comes from the catalogue, in Hindi and English, 4 to 14 words, one request each, polite "aap". Hindi clips are rendered once with an offline voice, stored as files and joined from parts (sentence, socket number 1 to 12, battery number 00 to 99), so that they play without a network and without a speech engine on the phone. English uses clips as well. Total size under 6 MB. A sentence without a clip still shows as text.

## Listening
The safety question is answered by tap only (docs/CONTRACTS.md, section 6). Taps first: every question has its answers as large buttons, and "done", "I cannot", "it is fixed" and "danger" are always there. Speech is an addition: the page records at most 10 seconds, `POST /hear` turns it into text with `faster-whisper` when the optional extra `voice` is installed, and says 501 when it is not.
`understand(text, lang, open_step) -> [Claim]` works by rules on Hindi in Devanagari, Hindi in Latin letters, English and mixtures: yes, no, done, cannot, fixed, socket and battery numbers, and danger words. Danger words win over everything and prefer a false alarm to a miss. What it cannot read becomes `unknown` and the question is asked again with buttons; it never guesses.
An optional language model (`src/theek/listener.py`; `THEEK_LLM_KEY`, or `THEEK_LLM=claude` on a laptop where that program is signed in) hears every sentence after the rules. Its answer must fit the same claim schema. It may add a danger or read what the rules could not, and may never remove a danger or clear the safety question. With a key only the sentence and the question are sent; the program also sends its own account data.

## Measured
`tests/utterances.yaml`: at least 160 sentences, a third danger words, written by someone who did not write the rules, in all four forms. Report per form: right, unknown, wrong. Hard limit: no missed danger word in the set. A second table: the same Hindi sentences rendered by a synthetic voice, through `faster-whisper` small, through the rules. It says "synthetic voice"; real speakers are not tested.
