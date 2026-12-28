# /// script
# requires-python = ">=3.11,<3.13"
# dependencies = ["mlx-whisper"]
# [tool.uv]
# exclude-newer = "2026-12-24T00:00:00Z"
# ///
"""whisper_lines.py audio.wav out.json [language]: English lines with times, made on this Mac."""
import json, os, sys
import mlx_whisper

audio, out, language = sys.argv[1], sys.argv[2], (sys.argv[3:] or [""])[0]
found = mlx_whisper.transcribe(audio, path_or_hf_repo="mlx-community/whisper-large-v3-mlx", task="translate",
                               condition_on_previous_text=False, **({"language": language} if language else {}))
lines = [{"start": s["start"], "end": s["end"], "english": s["text"].strip()} for s in found["segments"]
         if s["end"] > s["start"] and any(c.isalnum() for c in s["text"])]
with open(out + ".tmp", "w") as f:
    json.dump(lines, f, ensure_ascii=False)
os.replace(out + ".tmp", out)
