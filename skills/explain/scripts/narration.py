"""Offline Kokoro, browser speech, and explicitly selected ElevenLabs narration."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.error import HTTPError
from urllib.request import Request, urlopen

HOME = Path(os.environ.get("CODELM_HOME", "~/.config/codelm")).expanduser().resolve()
CONFIG = HOME / "config.json"
REV = "1939ad2a8e416c0acfeecc08a694d14ef25f2231"
ASSETS = HOME / "models" / REV
ORIGIN = f"https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX/resolve/{REV}"
VOICES = """
af_alloy af_aoede af_bella af_heart af_jessica af_kore af_nicole af_nova af_river af_sarah af_sky
am_adam am_echo am_eric am_fenrir am_liam am_michael am_onyx am_puck am_santa
bf_alice bf_emma bf_isabella bf_lily bm_daniel bm_fable bm_george bm_lewis
""".split()
DEFAULTS = {"kokoro": "am_michael", "system": "auto", "elevenlabs": ""}
RATE = 24000
SPEED = 1.2
PAUSE = 0.22  # Longest silence kept inside a line, in seconds.


def settings(provider=None, voice=None, speed=None, save=False):
    config = json.loads(CONFIG.read_text(encoding="utf8")) if CONFIG.is_file() else {}
    if not isinstance(config, dict):
        raise ValueError("Expected a CodeLM config object")
    provider = provider or config.get("provider", "kokoro")
    if not isinstance(provider, str) or provider not in DEFAULTS:
        raise ValueError("Choose kokoro, system or elevenlabs")
    profile = config.get(provider, {})
    if not isinstance(profile, dict):
        raise ValueError("Expected a voice profile")
    voice = (profile.get("voice", DEFAULTS[provider]) if voice is None else voice)
    if not isinstance(voice, str):
        raise ValueError("Expected a voice name or ID")
    voice = voice.strip()
    if provider == "kokoro":
        voice = voice.lower()
        voice = next((v for v in VOICES if v[3:] == voice), voice)
        if voice not in VOICES:
            raise ValueError("Unknown English Kokoro voice. Run --list-voices")
    if provider == "elevenlabs" and not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", voice):
        raise ValueError("Specify an ElevenLabs voice ID with --voice")
    if not voice or len(voice) > 160:
        raise ValueError("Provide a voice name or auto")
    speed = profile.get("speed", SPEED) if speed is None else speed
    if type(speed) not in (float, int) or not 0.7 <= speed <= 1.2:
        raise ValueError("Set speed between 0.7 and 1.2")
    result = dict(provider=provider, voice=voice, speed=speed)
    if save:
        HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
        config["provider"] = provider
        config[provider] = dict(voice=voice, speed=speed)
        with tempfile.NamedTemporaryFile(mode="w", dir=HOME, delete=False,
                                         encoding="utf8") as tmp:
            json.dump(config, tmp, indent=2)
            tmp.write("\n")
        os.replace(tmp.name, CONFIG)
    return result


def asset(name, digest=None):
    path = ASSETS / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        print(f"Downloading {name} ...", file=sys.stderr)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
            try:
                with urlopen(f"{ORIGIN}/{name}", timeout=120) as response:
                    shutil.copyfileobj(response, out)
                out.close()
                if digest and file_hash(Path(out.name)) != digest:
                    raise ValueError(f"Incomplete or invalid download of {name}")
                os.replace(out.name, path)
            finally:
                Path(out.name).unlink(missing_ok=True)
    elif digest and file_hash(path) != digest:
        raise ValueError(f"Invalid cached asset. Remove {path} and run again")
    return path


def file_hash(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def tighten(audio, voiced):
    """Trim the ends and shorten long silences between phrases."""
    import numpy as np
    keep = int(PAUSE*RATE/2)
    breaks = np.flatnonzero(np.diff(voiced) > 2*keep)
    starts = [max(0, voiced[0]-720), *(voiced[breaks+1]-keep)]
    ends = [*(voiced[breaks]+keep), voiced[-1]+1440]
    return np.concatenate([audio[a:b] for a, b in zip(starts, ends)])


def kokoro(profile):
    import numpy as np
    import onnxruntime as ort
    ort.disable_telemetry_events()
    from kokoro_onnx.tokenizer import Tokenizer

    model = asset("onnx/model.onnx", "8fbea51ea711f2af382e88c833d9e288c6dc82ce5e98421ea61c058ce21a34cb")
    vocab = asset("tokenizer.json", "77a02c8e164413299b4b4c403b14f8e0e1c1b727db4d46a09d6327b861060a34")
    name = profile["voice"]
    style = np.fromfile(asset(f"voices/{name}.bin"), dtype="<f4").reshape(-1, 256)
    if len(style) < 510 or not np.isfinite(style).all():
        raise ValueError("Incomplete Kokoro voice file")
    tokenizer = Tokenizer(vocab=json.loads(vocab.read_text(encoding="utf8"))["model"]["vocab"])
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = min(5, os.cpu_count() or 1)
    session = ort.InferenceSession(str(model), opts, providers=["CPUExecutionProvider"])

    def synthesize(text):
        phonemes = tokenizer.phonemize(text, lang="en-gb" if name[0] == "b" else "en-us")
        ids = tokenizer.tokenize(phonemes)
        if not 1 <= len(ids) <= 510:
            raise ValueError("Use one or two short English sentences per beat")
        audio = session.run(None, {
            "input_ids": np.array([[0, *ids, 0]], dtype=np.int64),
            "style": style[[len(ids)-1]],
            "speed": np.array([profile["speed"]], dtype=np.float32),
        })[0].reshape(-1)
        voiced = np.flatnonzero(abs(audio) > .003)
        if not voiced.size or not np.isfinite(audio).all():
            raise ValueError("Kokoro returned silent or invalid audio")
        audio = tighten(audio, voiced)
        size = min(len(audio)//2, 180)
        audio[:size] *= np.linspace(0, 1, size)
        audio[-size:] *= np.linspace(1, 0, size)
        return (audio.clip(-1, 1)*32767).astype("<i2").tobytes()

    return synthesize


def elevenlabs(profile):
    key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if not key:
        raise ValueError("Set ELEVENLABS_API_KEY in the environment to use ElevenLabs")
    url = "https://api.elevenlabs.io/v1/text-to-speech/" + profile["voice"] + "?output_format=pcm_24000"

    def synthesize(text):
        payload = {"text": text, "model_id": "eleven_multilingual_v2",
                   "voice_settings": {"stability": 0.5, "similarity_boost": 0.75, "speed": profile["speed"]}}
        request = Request(url, data=json.dumps(payload).encode(), headers={
            "Content-Type": "application/json", "xi-api-key": key})
        try:
            with urlopen(request, timeout=90) as response:
                if "json" in response.headers.get("Content-Type", ""):
                    raise ValueError("Expected audio from ElevenLabs")
                pcm = response.read()
        except HTTPError as exc:
            raise ValueError(f"ElevenLabs HTTP {exc.code}. Check key, voice, quota and PCM access") from None
        if len(pcm) < 480 or len(pcm) % 2 or not any(pcm):
            raise ValueError("Invalid PCM response from ElevenLabs")
        return pcm

    return synthesize


def ffmpeg():
    """The system FFmpeg, or the copy that comes with the Kokoro runtime."""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    found = [p for pattern in ("lib/python*/site-packages", "Lib/site-packages")
             for p in HOME.glob(f"runtime/*/{pattern}/imageio_ffmpeg/binaries/ffmpeg*")]
    return str(found[0]) if found else None


def encode(pcm):
    exe = ffmpeg()
    if not exe:
        import io
        import wave
        buf = io.BytesIO()
        with wave.open(buf, "wb") as stream:
            stream.setparams((1, 2, RATE, 0, "NONE", ""))
            stream.writeframes(pcm)
        return "audio/wav", buf.getvalue()
    cmd = [exe, "-loglevel", "error", "-f", "s16le", "-ar", str(RATE), "-ac", "1",
           "-i", "pipe:0", "-af", "highpass=f=55,loudnorm=I=-17:TP=-2:LRA=9",
           "-ar", str(RATE), "-codec:a", "libmp3lame", "-b:a", "96k"]
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "speech.mp3"
        subprocess.run(cmd+[str(path)], input=pcm, check=True)
        return "audio/mpeg", path.read_bytes()


def narration(story, profile):
    provider = profile["provider"]
    if provider == "system":
        return profile
    if provider == "kokoro":
        synth = kokoro(profile)
    elif provider == "elevenlabs":
        synth = elevenlabs(profile)
    else:
        raise ValueError("Unsupported provider")
    audio = bytearray()
    times = [0]
    clips = {}
    for scene in story["scenes"]:
        for beat in scene["beats"]:
            text = beat.get("spoken", beat["say"])
            if text not in clips:
                print(f"Recording cue {len(times)} with {provider}", file=sys.stderr)
                clips[text] = synth(text)
            audio.extend(bytes(1200*2))
            audio.extend(clips[text])
            audio.extend(bytes(6000*2 if beat is scene["beats"][-1] else 2400*2))
            # A stage that changes the picture stays long enough to be seen.
            short = int((times[-1]+beat.get("hold", 0))*RATE)*2 - len(audio)
            audio.extend(bytes(max(0, short)))
            times.append(len(audio)/(2*RATE))
    mime, encoded = encode(audio)
    return dict(provider=provider, times=times,
                src=f"data:{mime};base64,"+base64.b64encode(encoded).decode("ascii"))
