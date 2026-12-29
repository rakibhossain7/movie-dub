# /// script
# requires-python = ">=3.11,<3.13"
# dependencies = ["mlx-whisper; sys_platform == 'darwin'", "faster-whisper; sys_platform == 'win32'"]
# [tool.uv]
# exclude-newer = "2026-12-24T00:00:00Z"
# ///
"""whisper_lines.py audio.wav out.json [language]: English lines with times, made on this Mac."""
import json, os, sys, wave

def clean(segments, duration):
    """Drop what Whisper invents: lines past the end of the audio and back-to-back repeats."""
    lines, last = [], None
    for s in segments:
        text = s["text"].strip()
        key = text.casefold().strip(" .,!?")
        if s["end"] > s["start"] and s["start"] < duration and any(c.isalnum() for c in text):
            if key != last:
                lines.append({"start": s["start"], "end": min(s["end"], duration), "english": text})
            last = key
    return lines

def listen_windows(audio, language):
    import numpy as np
    from faster_whisper import WhisperModel
    # dub.py hands over 16 kHz mono; reading it here avoids faster-whisper's decoder, which newer PyAV breaks
    with wave.open(audio) as w:
        sound = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    # shortcut: CPU only, so it runs on any PC; add CUDA if someone with a GPU finds it too slow
    model = WhisperModel("large-v3", device="cpu", compute_type="int8")
    found, _ = model.transcribe(sound, task="translate", language=language or None, beam_size=1,
                                condition_on_previous_text=False)
    return [{"start": s.start, "end": s.end, "text": s.text} for s in found]

def listen_mac(audio, language):
    import mlx_whisper
    from huggingface_hub import snapshot_download
    # the repo holds the same 1 GB of weights twice; fetch one copy
    model = snapshot_download("mlx-community/whisper-large-v3-mlx-4bit", ignore_patterns=["model.safetensors"])
    found = mlx_whisper.transcribe(audio, path_or_hf_repo=model, task="translate",
                                   condition_on_previous_text=False, **({"language": language} if language else {}))
    return found["segments"]

def main():
    audio, out, language = sys.argv[1], sys.argv[2], (sys.argv[3:] or [""])[0]
    segments = (listen_windows if sys.platform == "win32" else listen_mac)(audio, language)
    with wave.open(audio) as w:
        duration = w.getnframes() / w.getframerate()
    with open(out + ".tmp", "w", encoding="utf-8") as f:
        json.dump(clean(segments, duration), f, ensure_ascii=False)
    os.replace(out + ".tmp", out)

if __name__ == "__main__":
    main()
