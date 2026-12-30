"""Render and check the voice clips in web/public/voice/.

    PY=~/.claude/brag-scaled-venv/bin/python        # has kokoro-onnx, faster-whisper, pyyaml; ffmpeg on PATH
    $PY tools/make_voice.py                         # render every clip of words.clip_texts(), then measure
    HF_HUB_OFFLINE=1 $PY tools/make_voice.py --check            # speech back to text with whisper small
    HF_HUB_OFFLINE=1 $PY tools/make_voice.py --check --model base

The model files are read from ~/.cache/brag-scaled/kokoro. Nothing is downloaded.
AAC in MP4 (.m4a), mono, 24 kHz, because Chrome and Safari play it (not yet tried in a browser here).
"""

import argparse
import difflib
import json
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from theek import words  # noqa: E402

OUT = ROOT / "web" / "public" / "voice"
VOICES = {"hi": ("hf_alpha", "hi"), "en": ("af_heart", "en-us")}
SPEED = 0.95
SR = 24000
TARGET_LUFS = -19.0  # the usual figure for mono speech


def ffmpeg(*args: str, data: bytes | None = None) -> subprocess.CompletedProcess:
    exe = shutil.which("ffmpeg") or sys.exit("ffmpeg not found")
    return subprocess.run([exe, "-hide_banner", "-nostats", *args], input=data, capture_output=True, check=True)  # noqa: S603


def decode(path: Path, rate: int = SR) -> np.ndarray:
    return np.frombuffer(ffmpeg("-i", str(path), "-f", "f32le", "-ac", "1", "-ar", str(rate), "-").stdout, np.float32)


def loudness(audio: np.ndarray) -> tuple[float, float]:
    """(integrated LUFS, true peak dBTP) by ffmpeg's ebur128."""
    log = ffmpeg("-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", "-af", "ebur128=peak=true", "-f", "null", "-",
                 data=audio.astype(np.float32).tobytes()).stderr.decode()
    summary = log[log.rindex("Summary:") :]
    return float(re.search(r"I:\s+(\S+) LUFS", summary)[1]), float(re.search(r"Peak:\s+(\S+) dBFS", summary)[1])


def trim(audio: np.ndarray) -> np.ndarray:
    """Cut the model's silence; keep 20 ms before and 100 ms after, so joined clips have a small breath."""
    loud = np.flatnonzero(np.abs(audio) > 0.01)
    audio = audio[max(0, loud[0] - SR // 50) : loud[-1] + 1]
    return np.concatenate([audio, np.zeros(SR // 10, np.float32)])


def render() -> None:
    from kokoro_onnx import Kokoro

    models = Path.home() / ".cache" / "brag-scaled" / "kokoro"
    tts = Kokoro(str(models / "kokoro-v1.0.onnx"), str(models / "voices-v1.0.bin"))
    texts = words.clip_texts()
    for lang, (voice, code) in VOICES.items():
        audio = {}
        for name, text in texts[lang].items():
            samples, rate = tts.create(text, voice=voice, speed=SPEED, lang=code)
            assert rate == SR
            audio[name] = trim(samples)
        # One gain for the whole voice, measured on all of it: a clip of one second has no stable loudness.
        gain = TARGET_LUFS - loudness(np.concatenate(list(audio.values())))[0]
        folder = OUT / lang
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("*.m4a"):
            if old.stem not in audio:
                old.unlink()
        for name, samples in audio.items():
            ffmpeg("-y", "-f", "f32le", "-ar", str(SR), "-ac", "1", "-i", "-", "-af",
                   f"volume={gain:.2f}dB,alimiter=limit=0.75:level=false", "-c:a", "aac", "-b:a", "40k",
                   "-fflags", "+bitexact", "-flags:a", "+bitexact", "-map_metadata", "-1", "-movflags", "+faststart",
                   str(folder / f"{name}.m4a"), data=samples.tobytes())
        print(f"{lang}: {len(audio)} clips, voice {voice}, gain {gain:+.2f} dB")
    (OUT / "manifest.json").write_text(json.dumps(texts, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    measure()


def measure() -> None:
    size = 0
    for lang in VOICES:
        files = sorted((OUT / lang).glob("*.m4a"))
        size += sum(f.stat().st_size for f in files)
        clips = [decode(f) for f in files]
        lufs, peak = loudness(np.concatenate(clips))
        long = [loudness(c)[0] for c in clips if len(c) >= 2 * SR]
        print(f"{lang}: decoded, all clips {lufs:.1f} LUFS, true peak {peak:.1f} dBTP; "
              f"{len(long)} clips of 2 s or more: {min(long):.1f} to {max(long):.1f} LUFS")
    print(f"total {size / 1e6:.2f} MB")


# ---------------------------------------------------------------- the check
# Fixed before the first full run. Both sides are normalised; pass at PASS similarity or better, and every
# number in the sentence must be heard as the same number.
PASS = 0.80


def norm(text: str, lang: str) -> str:
    """Spelling differences that sound the same are removed; digits become words; no spaces."""
    text = unicodedata.normalize("NFD", text.lower()).replace("\u093c", "").replace("\u0901", "\u0902")
    spoken = words.HI_NUMBERS if lang == "hi" else None

    def say(m: re.Match) -> str:
        n = int(m[0])
        if n == 101:
            return " एक सौ एक " if lang == "hi" else " one zero one "
        if n > 99:
            return m[0]
        if spoken:
            return f" {spoken[n]} "
        ones = words._ONES
        return f" {ones[n] if n < 20 else words._TENS[n // 10 - 2] + (' ' + ones[n % 10] if n % 10 else '')} "

    text = re.sub(r"\d+", say, text)
    text = unicodedata.normalize("NFD", text).replace("\u093c", "").replace("\u0901", "\u0902")
    if lang == "hi":
        text = re.sub(r"[ङञणनम]\u094d", "\u0902", text)  # करन्ट, करंट
        text = text.translate(str.maketrans("ीूऊईै ॉ", "िुउइे ो"))
    return "".join(c for c in text if unicodedata.category(c)[0] in "LM")


def numbers_in(text: str) -> list[int]:
    """Every number heard, in the order heard."""
    tokens = re.findall(r"\d+|[\u0900-\u0963\u0971-\u097f]+|[a-z]+", words._norm(text))
    return [int(t) if t.isdigit() else words.NUMBERS[t] for t in tokens if t.isdigit() or t in words.NUMBERS]


def score(said: str, heard: str, lang: str) -> float:
    return difflib.SequenceMatcher(None, norm(said, lang), norm(heard, lang), autojunk=False).ratio()


def passes(name: str, said: str, heard: str, lang: str) -> bool:
    """The rule: similar enough, and a socket, battery or row label names its own number."""
    return score(said, heard, lang) >= PASS and (not re.match(r"[sb]\d|row\d", name) or _same_number(name, heard))


def check(model: str, langs: list[str], prefix: str = "") -> None:
    from faster_whisper import WhisperModel

    whisper = WhisperModel(model, device="cpu", compute_type="int8", local_files_only=True, cpu_threads=8)
    manifest = json.loads((OUT / "manifest.json").read_text(encoding="utf-8"))
    texts = {lang: {n: t for n, t in clips.items() if re.match(prefix, n)} for lang, clips in manifest.items()}

    def hear(audio: np.ndarray, lang: str) -> str:
        audio = np.concatenate([np.zeros(8000, np.float32), audio, np.zeros(8000, np.float32)])
        parts, _ = whisper.transcribe(audio, language=lang, beam_size=5, condition_on_previous_text=False)
        return "".join(p.text for p in parts).strip()

    for lang in langs:
        heard = {name: hear(decode(OUT / lang / f"{name}.m4a", 16000), lang) for name in texts[lang]}
        labels = {n for n in heard if n in words._labels()}
        bad = [(n, round(score(t, heard[n], lang), 2), t, heard[n]) for n, t in texts[lang].items()
               if not passes(n, t, heard[n], lang)]
        sentences = [n for n in texts[lang] if n not in labels]
        print(f"\n== {lang}, whisper {model}: {len(texts[lang]) - len(bad)}/{len(texts[lang])} clips come back "
              f"(sentences {len(sentences) - sum(b[0] in sentences for b in bad)}/{len(sentences)})")
        for row in bad:
            print("  ", *row, sep=" | ")
        # A failed socket or battery label once more, as it is played: with a sentence after it.
        numbered = [name for name, *_ in bad if re.match(r"[sb]\d", name)]
        lost = []
        for name in numbered:
            after = "look_lamp" if name[0] == "s" else "where"
            joined = hear(np.concatenate([decode(OUT / lang / f"{n}.m4a", 16000) for n in (name, after)]), lang)
            if not _same_number(name, joined):
                lost.append((name, texts[lang][name], joined))
        back = len(numbered) - len(lost)
        print(f"   in a sentence the number comes back for {back} of {len(numbered)} of those; not for:")
        for row in lost:
            print("  ", *row, sep=" | ")
        # Positive control: a clip checked against the next clip's text must fail.
        names = list(texts[lang])
        pairs = zip(names, names[1:] + names[:1], strict=True)
        fooled = [n for n, m in pairs if passes(m, texts[lang][m], heard[n], lang)]
        print(f"   control: {len(fooled)} of {len(names)} clips also pass against the next clip's text {fooled}")


def _same_number(name: str, heard: str) -> bool:
    """The label's number is heard, whole ("47") or, for a battery, digit by digit ("4 7", "चार सात")."""
    want = int(re.sub(r"\D", "", name))
    got = numbers_in(heard)
    if not name.startswith("b"):
        return want in got
    pair = [want // 10, want % 10]
    alone = want < 10 and got[-1:] == [want]  # "zero seven" heard as "7"
    return alone or (want > 9 and want in got) or any(got[k : k + 2] == pair for k in range(len(got) - 1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--measure", action="store_true")
    ap.add_argument("--lang", choices=["hi", "en"], help="check one language only")
    ap.add_argument("--only", default="", help="check clips whose name matches this pattern, for example b\\d")
    ap.add_argument("--model", default="small", choices=["small", "base"])
    a = ap.parse_args()
    check(a.model, [a.lang] if a.lang else list(VOICES), a.only) if a.check else measure() if a.measure else render()
