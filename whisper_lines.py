# /// script
# requires-python = ">=3.11,<3.13"
# dependencies = ["mlx-whisper"]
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

def main():
    import mlx_whisper
    from huggingface_hub import snapshot_download
    audio, out, language = sys.argv[1], sys.argv[2], (sys.argv[3:] or [""])[0]
    # the repo holds the same 1 GB of weights twice; fetch one copy
    model = snapshot_download("mlx-community/whisper-large-v3-mlx-4bit", ignore_patterns=["model.safetensors"])
    found = mlx_whisper.transcribe(audio, path_or_hf_repo=model, task="translate",
                                   condition_on_previous_text=False, **({"language": language} if language else {}))
    with wave.open(audio) as w:
        duration = w.getnframes() / w.getframerate()
    with open(out + ".tmp", "w") as f:
        json.dump(clean(found["segments"], duration), f, ensure_ascii=False)
    os.replace(out + ".tmp", out)

if __name__ == "__main__":
    main()
