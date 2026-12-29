# /// script
# requires-python = ">=3.11,<3.13"
# dependencies = ["google-genai>=3.0.0", "numpy", "kokoro-onnx", "sherpa-onnx"]
# [tool.uv]
# exclude-newer = "2026-12-24T00:00:00Z"
# ///
"""Add an English dub track to a movie.  Run: uv run dub.py [movie] [test|full] [start]"""
import getpass, hashlib, json, os, shutil, subprocess, sys, time, wave
from pathlib import Path
import numpy as np
import keystore

SR = 44100
SAME_VOICE, CLEAR = 0.4, 1.0  # speaker similarity to merge; seconds a line needs to define a speaker
MAN, WOMAN = 165, 260  # pitch limits, used only for a line the voice model could not judge
CHUNK, HOLD = 300.0, 15.0  # seconds per piece; lines near the end of a piece wait for the next one
TEXT_MODEL = "gemini-3.8-flash"  # translation only; the voices run on this Mac, free
PRICES = {TEXT_MODEL: (0.75, 3.75)}  # USD per 1M tokens in, out; doubles 2027
VOICES = {"male": ["am_michael", "am_fenrir", "am_puck", "bm_george"],
          "female": ["af_heart", "af_bella", "bf_emma", "af_nicole"]}
MODEL_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
GENDER_URL = ("https://huggingface.co/JaesungHuh/voice-gender-classifier/resolve/"
              "db1222153bd60337e900be22add7af180452adc0/model.safetensors")
GENDER_SHA256 = "2d8e0be1fdf159d60d5087416e6f6277c5e30ce9e33a61c767a9a409e6c503c5"
PROMPT = """The LAST audio file is part of a film's voice track. List every SPOKEN line in it that is not
in English, Bangla or Hindi/Hinglish. Skip singing. Translate each into natural spoken English that
takes about as long to say as the original. start and end are "MM:SS.s" from the start of that file.
Earlier audio files, if any, are voice samples of characters already known: reuse their speaker id when
the voice matches. Give a new person a new id such as s7."""
SCHEMA = {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
    "start": {"type": "STRING"}, "end": {"type": "STRING"}, "speaker": {"type": "STRING"},
    "gender": {"type": "STRING", "enum": ["male", "female"]}, "english": {"type": "STRING"}},
    "required": ["start", "end", "speaker", "gender", "english"]}}
HERE = Path(__file__).parent
DATA = Path(os.environ.get("MOVIEDUB_HOME") or HERE)  # everything downloaded or produced
ISO2 = {"kor": "ko", "jpn": "ja", "chi": "zh", "zho": "zh", "spa": "es", "fre": "fr", "fra": "fr", "ger": "de",
        "deu": "de", "tur": "tr", "tha": "th", "rus": "ru", "ita": "it", "por": "pt", "ara": "ar", "ind": "id",
        "tam": "ta", "tel": "te", "urd": "ur", "per": "fa", "fas": "fa", "pol": "pl", "dut": "nl", "nld": "nl"}

class Stop(Exception):
    pass

def ff(*args):
    subprocess.run(["ffmpeg", "-y", "-nostdin", "-v", "error", *map(str, args)], check=True)

def probe(path):
    return json.loads(subprocess.run(["ffprobe", "-v", "error", "-of", "json", "-show_format", "-show_streams",
                                      str(path)], capture_output=True, text=True, check=True).stdout)

def read(path):
    with wave.open(str(path)) as w:
        data = np.frombuffer(w.readframes(w.getnframes()), np.int16)
        return data.reshape(-1, w.getnchannels()).astype(np.float32) / 32768

def write(path, audio, rate=SR):
    tmp = Path(f"{path}.tmp")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(audio.shape[1]); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
    os.replace(tmp, path)

def save_json(path, data):
    tmp = Path(f"{path}.tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)

def load_json(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default

def rms(a):
    return float(np.sqrt(np.mean(a ** 2))) if len(a) else 0.0

def seconds(text):
    total = 0.0
    for part in str(text).split(":"):
        total = total * 60 + float(part)
    return total

def clean_lines(raw, length):
    out = []
    for s in raw:
        try:
            a, b = seconds(s["start"]), seconds(s["end"])
        except ValueError:
            continue
        if 0 <= a < b <= length + 1 and b - a < 40 and s["english"].strip():
            out.append({**s, "start": a, "end": min(b, length)})
    return sorted(out, key=lambda s: s["start"])

def cut_point(lines, length, last):
    """Which lines belong to this piece, and where the next piece starts."""
    if last:
        return lines, length
    edge = length - HOLD
    keep = [s for s in lines if s["end"] <= edge]
    nxt = edge
    later = [s for s in lines if s["end"] > edge]
    if later and later[0]["start"] < edge:
        prev = keep[-1]["end"] if keep else 0.0
        nxt = max(prev, later[0]["start"] - 0.2)
    if nxt < 30:  # one endless line: take everything rather than stall
        return lines, length
    return keep, nxt

def mix(original, background, vocals, lines):
    """Original everywhere, except under speech: background + new voice. lines = [(start, end, voice)]."""
    n, fade = len(original), int(0.05 * SR)
    weight, voice_track = np.zeros(n, np.float32), np.zeros_like(original)
    for start, end, voice in lines:
        a, b = max(0, int(start * SR)), min(n, int(end * SR))
        if b <= a:
            continue
        gain = min(4.0, rms(vocals[a:b]) / (rms(voice) + 1e-9))  # as loud as the actor was
        piece = voice[:n - a] * gain
        voice_track[a:a + len(piece)] += piece
        b = max(b, a + len(piece))  # never let new and original speech overlap
        lo, hi = max(0, a - fade), min(n, b + fade)
        env = np.ones(hi - lo, np.float32)
        env[:a - lo] = np.linspace(0, 1, a - lo)
        env[len(env) - (hi - b):] = np.linspace(1, 0, hi - b)
        weight[lo:hi] = np.maximum(weight[lo:hi], env)
    w = weight[:, None]
    return original * (1 - w) + background[:n] * w + voice_track

class Gemini:
    def __init__(self, work):
        from google import genai
        saved = keystore.load(DATA)
        if not (os.environ.get("GEMINI_API_KEY") or saved or sys.stdin.isatty()):
            sys.exit("Add your Gemini key in Settings first.")
        key = os.environ.get("GEMINI_API_KEY") or saved or getpass.getpass("Paste your Gemini API key (stays hidden): ").strip()
        self.client = genai.Client(api_key=key, http_options={"api_version": "v1beta"})
        self.path = work / "usage.json"
        self.used = load_json(self.path, {})

    def upload(self, path):
        return self.retry(lambda: self.client.files.upload(file=path))

    def retry(self, call):
        for wait in (20, 60, 120, 240, None):
            try:
                return call()
            except Exception as e:
                text = str(e)
                if "PerDay" in text or "per day" in text.lower():
                    raise Stop("Google's daily limit is used up. Run the same movie again tomorrow (after 2 pm).")
                if not any(c in text for c in ("429", "500", "503")):
                    raise
                if wait is None:
                    raise Stop("Google is still busy or over the limit. Run the same movie again later.")
                print(f"  Google says wait; trying again in {wait}s"); time.sleep(wait)

    def ask(self, model, contents, config):
        reply = self.retry(lambda: self.client.models.generate_content(model=model, contents=contents, config=config))
        u = reply.usage_metadata
        row = self.used.setdefault(model, [0, 0, 0])
        row[0] += 1
        row[1] += (u and u.prompt_token_count) or 0
        row[2] += ((u and u.candidates_token_count) or 0) + ((u and u.thoughts_token_count) or 0)
        save_json(self.path, self.used)
        return reply

SPEAKER_URL = ("https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/"
               "wespeaker_en_voxceleb_CAM%2B%2B_LM.onnx")

def line_file(cache, voice, text):
    return cache / (hashlib.sha1(f"kokoro|{voice}|{text}".encode()).hexdigest()[:16] + ".wav")

def load_voice_model():
    from kokoro_onnx import Kokoro
    folder = DATA / "models"
    folder.mkdir(parents=True, exist_ok=True)
    files = [folder / "kokoro-v1.0.onnx", folder / "voices-v1.0.bin"]
    for f in files:
        if not f.exists():
            print(f"Downloading the free voice, only once: {f.name}")
            subprocess.run(["curl", "-fL", "--progress-bar", "-o", f"{f}.tmp", MODEL_URL + f.name], check=True)
            os.replace(f"{f}.tmp", f)
    return Kokoro(*map(str, files))

def make_voice(model, cache, text, voice):
    out = line_file(cache, voice, text)
    if out.exists():
        return
    try:
        audio, rate = model.create(text, voice=voice, speed=1.0, lang="en-gb" if voice[0] == "b" else "en-us")
    except Exception as e:  # one odd line must not stop a whole film
        print(f"  No voice for one line, keeping the original: {text[:60]} ({e})")
        return
    write(out, audio.reshape(-1, 1), rate)

def parse_srt(text):
    """English subtitle text -> spoken lines. Drops sound cues, songs and name tags."""
    import re
    out = []
    for block in re.split(r"\n\s*\n", text.replace("\r", "")):
        m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", block)
        if not m:
            continue
        t = [int(x) for x in m.groups()]
        a = t[0] * 3600 + t[1] * 60 + t[2] + t[3] / 1000
        b = t[4] * 3600 + t[5] * 60 + t[6] + t[7] / 1000
        body = block[m.end():]
        if "♪" in body or "♫" in body:
            continue
        body = re.sub(r"<[^>]*>|\{[^}]*\}|\[[^\]]*\]|\([^)]*\)", "", body)
        body = "\n".join(re.sub(r"^\s*(-?\s*)[A-Z][A-Z0-9 .']+:\s*", r"\1", x) for x in body.split("\n"))
        rows = [x.strip() for x in body.split("\n") if x.strip()]
        if not rows:
            continue
        if len(rows) > 1 and rows[0].startswith("-") and any(x.startswith("-") for x in rows[1:]):
            said = []  # two people share one subtitle
            for x in rows:
                if x.startswith("-") or not said:
                    said.append(x.lstrip("- "))
                else:
                    said[-1] += " " + x
        else:
            said = [" ".join(rows).lstrip("- ")]
        said = [x for x in said if any(c.isalnum() for c in x)]
        total, at = sum(map(len, said)), a
        for x in said:
            end = at + (b - a) * len(x) / total
            out.append({"start": at, "end": end, "english": x})
            at = end
    return sorted(out, key=lambda x: x["start"])

def find_subtitles(source, movie, info, shift):
    """Lines from an .srt beside the movie, else from an English text track inside it."""
    for name in (f"{movie.stem}.srt", f"{movie.stem}.en.srt", f"{movie.stem}.eng.srt"):
        f = movie.with_name(name)
        if f.exists():
            lines = parse_srt(f.read_text(encoding="utf-8-sig", errors="replace"))
            return [{**x, "start": x["start"] - shift, "end": x["end"] - shift} for x in lines if x["start"] >= shift]
    best = []
    subs = [x for x in info["streams"] if x["codec_type"] == "subtitle"]
    for i, x in enumerate(subs):
        if x.get("tags", {}).get("language") != "eng" or x["codec_name"] not in ("subrip", "ass", "mov_text", "webvtt"):
            continue
        text = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(source), "-map", f"0:s:{i}", "-f", "srt", "-"],
                              capture_output=True, text=True, errors="replace", check=True).stdout
        lines = parse_srt(text)
        best = lines if len(lines) > len(best) else best  # a "signs only" track is short
    return best

def pitch(audio):
    """Typical voice pitch of a stretch of speech in Hz, or None."""
    x = audio.mean(axis=1)
    x = x[:len(x) // 4 * 4].reshape(-1, 4).mean(axis=1)  # 11025 Hz is plenty
    rate, size = SR // 4, 512
    low, high = rate // 400, rate // 70
    found = []
    for i in range(0, len(x) - size, size // 2):
        frame = x[i:i + size] - x[i:i + size].mean()
        if rms(frame) < 0.01:
            continue
        ac = np.fft.irfft(np.abs(np.fft.rfft(frame, 2 * size)) ** 2)[:high + 1]
        ac = ac / (ac[0] * (1 - np.arange(high + 1) / size))
        peaks = ac[low:high]
        if peaks.max() < 0.5:
            continue
        lag = low + int(np.argmax(peaks >= 0.9 * peaks.max()))  # first strong peak, not an octave below
        while lag + 1 < high and ac[lag + 1] > ac[lag]:
            lag += 1
        found.append(rate / lag)
    return float(np.median(found)) if len(found) >= 3 else None

def voice_by_pitch(hz):
    for limit, voice in ((115, "am_fenrir"), (145, "am_michael"), (170, "am_puck"), (230, "af_heart")):
        if hz < limit:
            return voice
    return "af_bella"

def sex(x):
    """'m' or 'f' when a line leaves no doubt, else None. The voice model's word beats pitch."""
    pf, hz = x.get("pf"), x["hz"]
    if pf is not None:
        return "f" if pf > 0.8 else "m" if pf < 0.2 else None
    return "m" if hz and hz < MAN else "f" if hz and hz > WOMAN else None

def clash(a, b):
    return bool(a and b and a != b)

def group_speakers(groups, lines):
    """Give each line a speaker. Lines carry a unit vector e, seconds dur and hz (or None).
    groups = speakers heard earlier in the film; new ones are added and all are updated."""
    new = [{"sum": x["e"] * x["dur"], "lines": [x], "old": None, "sex": sex(x)}
           for x in lines if x["dur"] >= CLEAR or not groups]
    sets = [{"sum": np.array(g["sum"]), "lines": [], "old": g, "sex": g["voice"] and g["voice"][1]}
            for g in groups] + new
    while len(sets) > 1:
        m = np.array([c["sum"] / np.linalg.norm(c["sum"]) for c in sets])
        sim = m @ m.T
        old = np.array([c["old"] is not None for c in sets])
        sim[np.ix_(old, old)] = -1  # speakers already given a voice stay apart
        np.fill_diagonal(sim, -1)
        sim[np.array([[clash(c["sex"], d["sex"]) for d in sets] for c in sets])] = -1
        a, b = np.unravel_index(np.argmax(sim), sim.shape)
        if sim[a, b] < SAME_VOICE:
            break
        if sets[b]["old"] is not None:
            a, b = b, a
        sets[a]["sum"] = sets[a]["sum"] + sets[b]["sum"]
        sets[a]["lines"] += sets[b]["lines"]
        sets[a]["sex"] = sets[a]["sex"] or sets[b]["sex"]
        del sets[b]
    for c in sets:
        g = c["old"]
        if g is None:
            g = {"hz": [], "voice": None, "sex": c["sex"]}
            groups.append(g)
        g["sum"] = c["sum"].tolist()
        for x in c["lines"]:
            x["who"] = g
    for x in lines:  # short lines join whoever they sound most like
        if "who" not in x:
            fit = [g for g in groups if not clash(sex(x), g["voice"][1] if g["voice"] else g.get("sex"))]
            if not fit:
                fit = [{"hz": [], "voice": None, "sex": sex(x), "sum": (x["e"] * x["dur"]).tolist()}]
                groups += fit
            x["who"] = max(fit, key=lambda g: float(x["e"] @ np.array(g["sum"]) / np.linalg.norm(g["sum"])))
        if x["hz"]:
            x["who"]["hz"].append(x["hz"])
    for x in lines:
        g = x.pop("who")
        if not g["voice"] and g["hz"]:
            hz = float(np.median(g["hz"]))
            hz = min(hz, 169) if g.get("sex") == "m" else max(hz, 170) if g.get("sex") == "f" else hz
            g["voice"] = voice_by_pitch(hz)
        x["voice"] = g["voice"] or "am_michael"
        sure = sex(x) if x.get("pf") is not None else None
        if sure and x["voice"][1] != sure:  # its speaker was settled before anyone was sure
            x["voice"] = "af_heart" if sure == "f" else "am_michael"

def embed(extractor, audio):
    stream = extractor.create_stream()
    stream.accept_waveform(16000, audio)
    stream.input_finished()
    v = np.array(extractor.compute(stream))
    return v / (np.linalg.norm(v) + 1e-9)

def load_speaker_model():
    import sherpa_onnx
    f = DATA / "models" / "speaker.onnx"
    f.parent.mkdir(parents=True, exist_ok=True)
    if not f.exists():
        print("Downloading the speaker model, only once")
        subprocess.run(["curl", "-fL", "--progress-bar", "-o", f"{f}.tmp", SPEAKER_URL], check=True)
        os.replace(f"{f}.tmp", f)
    return sherpa_onnx.SpeakerEmbeddingExtractor(sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(f), num_threads=4))

def load_gender_model():
    f = DATA / "models" / "gender.safetensors"
    f.parent.mkdir(parents=True, exist_ok=True)
    if not f.exists():
        print("Downloading the voice sorter, only once")
        subprocess.run(["curl", "-fL", "--progress-bar", "-o", f"{f}.tmp", GENDER_URL], check=True)
        if hashlib.sha256(Path(f"{f}.tmp").read_bytes()).hexdigest() != GENDER_SHA256:
            sys.exit("The voice sorter download does not match its expected contents.")
        os.replace(f"{f}.tmp", f)
    return f

def woman_odds(work, audio, spans):
    """For each (start, end) in a 16 kHz mono file: chance it is a woman, or None."""
    save_json(work / "spans.json", spans)
    subprocess.run([os.environ.get("UV") or "uv", "tool", "run", "--python", "3.11", "--with", "torch<2.1",
                    "--with", "torchaudio<2.1", "--with", "numpy<2", "--with", "safetensors", "--with", "huggingface_hub",
                    "--exclude-newer", "2026-12-24T00:00:00Z", "--from", "python", "python", "-B",
                    str(HERE / "gender.py"), str(audio), str(work / "spans.json"), str(load_gender_model()),
                    str(work / "odds.json")], check=True)
    return load_json(work / "odds.json", [])

def separate(audio, folder):
    subprocess.run([os.environ.get("UV") or "uv", "tool", "run", "--python", "3.11", "--with", "torch<2.1", "--with", "torchaudio<2.1",
                    "--with", "numpy<2", "--with", "soundfile", "--with", "setuptools<70", "--exclude-newer", "2026-12-24T00:00:00Z", "--from", "demucs==4.0.1", "demucs",
                    "--two-stems", "vocals", "-o", str(folder), str(audio)], check=True)
    return folder / "htdemucs" / audio.stem

def voice_for(cast, speaker, gender):
    pool = VOICES[gender]
    if cast.get(speaker, {}).get("voice") not in sum(VOICES.values(), []):
        used = sum(c["gender"] == gender and c["voice"] in pool for c in cast.values())
        cast[speaker] = {"gender": gender, "voice": pool[used % len(pool)]}
    return cast[speaker]["voice"]

def dub_piece(get_gemini, subtitles, speaker_id, speaker_model, work, movie, track, index, cursor, duration):
    cache, refs = work / "lines", work / "cast"
    cache.mkdir(exist_ok=True); refs.mkdir(exist_ok=True)
    length, last = min(CHUNK, duration - cursor), duration - cursor <= CHUNK
    audio = work / "piece.wav"
    ff("-ss", cursor, "-i", movie, "-t", length, "-map", f"0:a:{track}", "-af", "aresample=async=1:first_pts=0",
       "-ac", "2", "-ar", SR, "-c:a", "pcm_s16le", audio)
    original = read(audio)
    length = len(original) / SR
    if length < 8 or not original.any():  # too short or pure silence to separate: keep it as it is
        write(work / f"part_{index:03}.wav", original)
        after = duration if last or length < 8 else cursor + length
        save_json(work / f"part_{index:03}.json", {"next": after})
        return after
    print("  Separating voices from music and effects")
    stems = separate(audio, work / "sep")

    cast = load_json(work / "cast.json", {})
    said = work / f"said_{index:03}.json"
    if subtitles is None and not said.exists():
        print("  Translating")
        gemini = get_gemini()
        small = work / "vocals.mp3"
        ff("-i", stems / "vocals.wav", "-ac", "1", "-b:a", "96k", small)
        contents = [PROMPT]
        for speaker, c in list(cast.items())[:10]:
            if (refs / f"{speaker}.mp3").exists():
                contents += [f"Sample of speaker {speaker} ({c['gender']}):", gemini.upload(refs / f"{speaker}.mp3")]
        contents += ["The film audio to translate:", gemini.upload(small)]
        reply = gemini.ask(TEXT_MODEL, contents, {"response_mime_type": "application/json", "response_schema": SCHEMA})
        save_json(said, json.loads(reply.text))
    vocals, background = read(stems / "vocals.wav"), read(stems / "no_vocals.wav")
    if subtitles is None:
        found = clean_lines(load_json(said, []), length)
    else:
        found = [{**x, "start": x["start"] - cursor, "end": min(x["end"] - cursor, length)}
                 for x in subtitles if cursor <= x["start"] < cursor + length]
        # a subtitle with no voice under it is a sign or a caption, not speech
        found = [x for x in found if rms(vocals[int(x["start"] * SR):int(x["end"] * SR)]) > 0.005]
    lines, nxt = cut_point(found, length, last)
    groups = None

    if subtitles is not None and lines:
        print("  Working out who is speaking")
        ff("-i", stems / "vocals.wav", "-ac", "1", "-ar", "16000", work / "vocals16.wav")
        voice16 = read(work / "vocals16.wav")[:, 0]
        for x in lines:
            x["dur"] = x["end"] - x["start"]
            x["e"] = embed(speaker_id, voice16[int(x["start"] * 16000):int(x["end"] * 16000)])
            x["hz"] = pitch(vocals[int(x["start"] * SR):int(x["end"] * SR)])
        for x, pf in zip(lines, woman_odds(work, work / "vocals16.wav", [(x["start"], x["end"]) for x in lines])):
            x["pf"] = pf
        groups = load_json(work / "speakers.json", [])
        group_speakers(groups, lines)
        for x in lines:
            del x["e"]
        save_json(work / f"voices_{index:03}.json",
                  [{**x, "start": x["start"] + cursor, "end": x["end"] + cursor} for x in lines])
    for s in lines if subtitles is None else []:
        s["voice"] = voice_for(cast, s["speaker"], s["gender"])
        ref = refs / f"{''.join(ch for ch in s['speaker'] if ch.isalnum())}.mp3"
        if s["end"] - s["start"] >= 2 and not ref.exists():
            ff("-ss", s["start"], "-t", min(8, s["end"] - s["start"]), "-i", stems / "vocals.wav", "-ac", "1", ref)
    save_json(work / "cast.json", cast)

    print(f"  Making {len(lines)} English lines")
    for s in lines:
        make_voice(speaker_model, cache, s["english"], s["voice"])

    placed = []
    for i, s in enumerate(lines):
        raw = line_file(cache, s["voice"], s["english"])
        if not raw.exists():
            continue
        with wave.open(str(raw)) as w:
            spoken = w.getnframes() / w.getframerate()
        room = max(s["end"], lines[i + 1]["start"] if i + 1 < len(lines) else nxt) - s["start"]
        speed = min(1.4, max(1.0, spoken / max(room, 0.3)))  # hurry a little, never chipmunk
        fit = work / "fit.wav"
        ff("-i", raw, "-af", f"atempo={speed:.3f}", "-ar", SR, "-ac", "2", "-c:a", "pcm_s16le", fit)
        placed.append((s["start"], s["end"], read(fit)))

    keep = int(round(nxt * SR))
    write(work / f"part_{index:03}.wav", mix(original, background, vocals, placed)[:keep])
    if groups is not None:  # only now, so a stopped part is not counted twice on resume
        save_json(work / "speakers.json", groups)
    save_json(work / f"part_{index:03}.json", {"next": cursor + keep / SR})
    shutil.rmtree(work / "sep", ignore_errors=True)
    return cursor + keep / SR

def pick_track(info):
    tracks = [s for s in info["streams"] if s["codec_type"] == "audio"]
    if not tracks:
        sys.exit("This file has no sound.")
    for i, s in enumerate(tracks):
        if s.get("tags", {}).get("language", "und") not in ("eng", "ben", "hin", "und"):
            return i
    return 0

def whisper_lines(source, track, info, work):
    """Listen and translate on this Mac. Same shape as subtitle lines; done once per film."""
    out = work / "whisper.json"
    if not out.exists():
        print("Listening to the whole film and translating (Whisper). This takes a while.")
        audio = work / "whisper.wav"
        ff("-i", source, "-map", f"0:a:{track}", "-af", "aresample=async=1:first_pts=0", "-ac", "1", "-ar", "16000", audio)
        tracks = [s for s in info["streams"] if s["codec_type"] == "audio"]
        language = ISO2.get(tracks[track].get("tags", {}).get("language"), "")
        subprocess.run([os.environ.get("UV") or "uv", "run", "--script", str(HERE / "whisper_lines.py"),
                        str(audio), str(out), language], check=True)
        audio.unlink()
    return load_json(out, [])

def choose(script):
    if sys.platform == "win32":  # no AppleScript; the window passes the film in
        sys.exit("Usage: dub.py movie test|full [start]")
    return subprocess.run(["osascript", "-e", script], capture_output=True, text=True).stdout.rstrip("\n")

def log_error(kind, error, tb):
    import re, traceback
    text = "".join(traceback.format_exception(kind, error, tb))
    (DATA / "error.log").write_text(re.sub(r"AIza[\w-]+|AQ\.[\w-]+", "[key]", text))
    print(f"\nSomething went wrong: {error}\nSaved to error.log")

def setup():
    """Fetch everything a first dub needs, so it happens once, up front."""
    print("Getting the voices", flush=True); load_voice_model()
    print("Getting the speaker model", flush=True); load_speaker_model()
    print("Getting the speech separator", flush=True)
    folder = DATA / "setup"
    folder.mkdir(parents=True, exist_ok=True)
    # faint noise: the separator crashes on pure silence
    write(folder / "quiet.wav", np.random.default_rng(0).normal(0, 0.01, (SR * 10, 2)).astype(np.float32))
    separate(folder / "quiet.wav", folder / "sep")
    print("Getting the voice sorter", flush=True)
    ff("-i", folder / "quiet.wav", "-ac", "1", "-ar", "16000", folder / "quiet16.wav")
    woman_odds(folder, folder / "quiet16.wav", [(0, 1)])
    shutil.rmtree(folder)

def main():
    sys.excepthook = log_error
    (DATA / "error.log").unlink(missing_ok=True)
    args = sys.argv[1:]
    movie = Path(args[0] if args else choose('POSIX path of (choose file with prompt "Choose a movie to dub")'))
    if not movie.is_file():
        sys.exit("No movie chosen.")
    mode = args[1] if len(args) > 1 else ("test" if "Test" in choose(
        'button returned of (display dialog "Dub the whole movie, or test 10 minutes first?" '
        'buttons {"Whole movie", "Test 10 minutes"} default button 2)') else "full")
    start = "0"
    if mode == "test":
        start = args[2] if len(args) > 2 else "0" if args else input("Start the test at (e.g. 00:12:00): ").strip() or "0"
    tag = "test" + start.replace(":", "") if mode == "test" else "full"
    work = DATA / "out" / f"{movie.stem}_{movie.stat().st_size}_{tag}"
    work.mkdir(parents=True, exist_ok=True)
    need = movie.stat().st_size + 3 * 10**9
    if min(shutil.disk_usage(work).free, shutil.disk_usage(movie.parent).free) < need:
        sys.exit(f"Not enough free space. Free up about {need / 1e9:.0f} GB first.")
    began = time.time()

    source = movie
    if mode == "test":
        source = work / "clip.mkv"
        if not source.exists():
            ff("-ss", start, "-i", movie, "-t", "600", "-map", "0:V:0", "-map", "0:a", "-map", "0:s?",
               "-c", "copy", *(["-c:s", "srt"] if movie.suffix.lower() in (".mp4", ".mov", ".m4v") else []),
               work / "clip.tmp.mkv")
            os.replace(work / "clip.tmp.mkv", source)
    info = probe(source)
    duration, track = float(info["format"]["duration"]), pick_track(info)

    speaker_model = load_voice_model()
    subtitles = find_subtitles(source, movie, info, seconds(start) if mode == "test" else 0) or None
    root = work
    if not subtitles and os.environ.get("DUB_TRANSLATOR") != "gemini":
        work = work / "whisper"
        work.mkdir(exist_ok=True)
        subtitles = whisper_lines(source, track, info, work)
        if not subtitles:
            sys.exit("No speech was found in this film.")
    elif subtitles:
        work = work / "srt2"  # keep apart from any earlier Gemini run of this movie
        work.mkdir(exist_ok=True)
    print(f"Using the English lines ({len(subtitles)} lines); no Gemini needed." if subtitles
          else "No English subtitles found; Gemini will translate.")
    speaker_id = load_speaker_model() if subtitles else None
    gemini = None
    def get_gemini():
        nonlocal gemini
        gemini = gemini or Gemini(work)
        return gemini
    cursor, index = 0.0, 0
    try:
        while duration - cursor > 0.5:
            done = work / f"part_{index:03}.json"
            if done.exists():
                cursor = load_json(done, {})["next"]
            else:
                print(f"\nAt minute {cursor / 60:.0f} of {duration / 60:.0f}")
                cursor = dub_piece(get_gemini, subtitles, speaker_id, speaker_model, work, source, track, index, cursor, duration)
            index += 1
    except Stop as e:
        print(f"\n{e}\nFinished parts are saved and will not be paid for again.")
        report(gemini, began)
        sys.exit(2)

    print("\nJoining and saving the movie")
    joined = work / "english.wav"
    with wave.open(str(joined), "wb") as out:
        out.setnchannels(2); out.setsampwidth(2); out.setframerate(SR)
        for i in range(index):
            with wave.open(str(work / f"part_{i:03}.wav")) as w:
                out.writeframes(w.readframes(w.getnframes()))
    result = movie.with_name(f"{movie.stem} - English dub{' (test)' if mode == 'test' else ''}.mkv")
    tracks = sum(s["codec_type"] == "audio" for s in info["streams"])
    old = [x for i in range(1, tracks + 1) for x in (f"-disposition:a:{i}", "0")]
    # convert the sound first: converting while copying the picture stores them minutes apart, and players go silent
    ff("-i", joined, "-c:a", "aac", "-b:a", "192k", work / "english.m4a")
    ff("-i", source, "-i", work / "english.m4a", "-map", "0:V:0", "-map", "1:a", "-map", "0:a", "-map", "0:s?",
       "-c", "copy", "-max_interleave_delta", "0",
       *(["-c:s", "srt"] if source.suffix.lower() in (".mp4", ".mov", ".m4v") else []),
       "-metadata:s:a:0", "language=eng",
       "-metadata:s:a:0", "title=English dub", "-disposition:a:0", "default", *old, work / "result.mkv")
    shutil.move(work / "result.mkv", result)
    joined.unlink(); (work / "english.m4a").unlink()
    print(f"\nDone. Saved next to your movie:\n{result}")
    report(gemini, began)
    if os.environ.get("MOVIEDUB_APP"):
        shutil.rmtree(root, ignore_errors=True)  # the film is saved; drop the working files
        print(f"RESULT: {result}")
    elif sys.platform != "win32":
        subprocess.run(["open", "-a", "VLC", str(result)])

def report(gemini, began):
    if not gemini:
        print(f"  This run took {(time.time() - began) / 60:.0f} min. Gemini was not used.")
        return
    cost = 0.0
    for model, (calls, tin, tout) in ((m, v) for m, v in gemini.used.items() if m in PRICES):
        cost += (tin * PRICES[model][0] + tout * PRICES[model][1]) / 1e6
        print(f"  {model}: {calls} requests, {tin} tokens in, {tout} out")
    print(f"  This run took {(time.time() - began) / 60:.0f} min. All runs of this movie, at 2026 paid prices: "
          f"about ${cost:.2f} (free tier: $0).")

def selftest():
    t = np.ones((SR * 3, 2), np.float32)
    voice = np.ones((SR // 2, 2), np.float32) * 0.2
    out = mix(t * 0.5, t * 0.1, t * 0.4, [(1.0, 2.0, voice)])
    assert np.allclose(out[:SR // 2], 0.5) and np.allclose(out[int(1.2 * SR)], 0.5)
    assert np.allclose(out[int(1.8 * SR)], 0.1) and np.allclose(out[-SR // 2:], 0.5)
    out = mix(t * 0.5, t * 0.1, t * 0.4, [(1.0, 1.2, voice)])
    assert np.allclose(out[int(1.4 * SR)], 0.5), "background 0.1 + voice 0.4 while the longer voice runs"
    assert seconds("01:30.5") == 90.5 and seconds("7.5") == 7.5
    mk = lambda a, b: {"start": a, "end": b, "english": "x"}
    keep, nxt = cut_point([mk(10, 12), mk(283, 290)], 300, False)
    assert len(keep) == 1 and abs(nxt - 282.8) < 1e-6, "line across the edge waits"
    assert cut_point([mk(10, 12)], 300, False)[1] == 285
    assert cut_point([mk(10, 12)], 40, True)[1] == 40
    cast = {"s1": {"gender": "male", "voice": "Charon"}}
    assert voice_for(cast, "s1", "male") == "am_michael" and voice_for(cast, "s2", "male") == "am_fenrir"
    cues = parse_srt("1\n00:00:01,000 --> 00:00:03,000\n- [gasps] Hi.\n- KIM: Bye now.\n\n2\n00:00:04,000 --> 00:00:05,000\n\u266a la \u266a\n")
    assert [c["english"] for c in cues] == ["Hi.", "Bye now."] and cues[0]["start"] == 1.0 and cues[-1]["end"] == 3.0
    for hz in (100, 130, 210, 300):
        wav = sum(np.sin(2 * np.pi * hz * k * np.arange(SR) / SR) / k for k in (1, 2, 3)) * 0.2
        assert abs(pitch(np.column_stack([wav, wav])) - hz) < hz * 0.04, (hz, pitch(np.column_stack([wav, wav])))
    v = lambda i, hz, dur=2.0: {"e": np.eye(3)[i], "dur": dur, "hz": hz}
    groups, lines = [], [v(0, 110), v(1, 220), v(0, None, 0.4), v(0, 112)]
    group_speakers(groups, lines)
    assert [x["voice"] for x in lines] == ["am_fenrir", "af_heart", "am_fenrir", "am_fenrir"] and len(groups) == 2
    later = [v(1, 300), v(2, 130)]
    group_speakers(groups, later)
    assert [x["voice"] for x in later] == ["af_heart", "am_michael"], "a known speaker keeps the same voice"
    groups, first = [], [v(0, 270)]
    group_speakers(groups, first)
    man = [v(0, 120), v(0, 110, 0.4)]  # sounds like her to the model, but the pitch says otherwise
    group_speakers(groups, man)
    assert all(x["voice"].startswith("am") for x in man), "a man never gets a woman's voice"
    groups = []
    group_speakers(groups, [{**v(0, 120), "pf": 0.01}])
    low = [{**v(0, 140), "pf": 0.99}]  # a low-pitched woman: the model knows, pitch cannot
    group_speakers(groups, low)
    assert low[0]["voice"].startswith("af"), low[0]["voice"]
    high = [{**v(0, 250), "pf": 0.01}]  # an excited man keeps a man's voice
    group_speakers(groups, high)
    assert high[0]["voice"].startswith("am"), high[0]["voice"]
    print("selftest ok")

if __name__ == "__main__":
    selftest() if "--selftest" in sys.argv else setup() if "--setup" in sys.argv else main()
