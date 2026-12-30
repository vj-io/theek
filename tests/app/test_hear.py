"""POST /hear with recordings as browsers make them. Needs the extra `voice`, its model on this computer, and ffmpeg."""

import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from server import Table, running

from theek import api

pytest.importorskip("faster_whisper")
CLIPS = Path(__file__).parents[2] / "web/public/voice"
CHROME = ["-c:a", "libopus", "-b:a", "32k", "-f", "webm"]
SAFARI = ["-c:a", "aac", "-movflags", "frag_keyframe+empty_moov", "-f", "mp4"]


@pytest.fixture(scope="module")
def table():
    if not shutil.which("ffmpeg") or api._recogniser() is None:
        pytest.skip("no ffmpeg or no model on this computer")
    with running() as (http, app):
        http.timeout = 120
        yield Table(http, app)


def recording(clip, form, *more):
    """Written to a pipe, so without a length in its header, as a browser does it."""
    command = ["ffmpeg", "-v", "error", *more, "-i", str(CLIPS / clip), "-ac", "1", "-ar", "48000", *form, "pipe:1"]
    return subprocess.run(command, capture_output=True, check=True).stdout


def hear(table, audio, **params):
    head = {"Authorization": f"Bearer {table.tokens['partner']}"}
    return table.http.post("/api/hear", content=audio, headers=head, params=params)


@pytest.mark.parametrize("form", [CHROME, SAFARI], ids=["webm opus", "mp4 aac"])
def test_a_recording_becomes_text_in_the_language_of_the_page(table, form):
    hindi = hear(table, recording("hi/replug.m4a", form), lang="hi").json()
    assert hindi["lang"] == "hi" and "प्लग" in hindi["text"]
    assert not any("\u0600" <= c <= "\u06ff" for c in hindi["text"])  # not in Urdu script
    english = hear(table, recording("en/replug.m4a", form), lang="en").json()
    assert english["lang"] == "en" and "plug" in english["text"].lower()


def test_what_is_no_short_recording_is_refused(table):
    assert hear(table, b"").status_code == 400
    assert hear(table, b"RIFF not audio at all").status_code == 400
    assert hear(table, recording("en/replug.m4a", CHROME, "-stream_loop", "9"), lang="en").status_code == 413
    assert hear(table, recording("en/replug.m4a", CHROME), lang="ur").status_code == 400


def test_two_at_once_wait_for_each_other_and_the_model_is_loaded_once(table):
    audio = recording("en/replug.m4a", CHROME)
    with ThreadPoolExecutor(2) as two:
        assert [r.status_code for r in two.map(lambda _: hear(table, audio, lang="en"), range(2))] == [200, 200]
    assert api._recogniser.cache_info().misses == 1
