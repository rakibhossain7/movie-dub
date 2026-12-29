"""Dub a made-up clip with an installed Movie Dub.app, without the window.
Usage: smoke.py <Resources folder> srt|whisper"""
import json, re, subprocess, sys, tempfile, time
from pathlib import Path

sys.path.insert(0, sys.argv[1])
import app as movie_dub

DATA = movie_dub.DATA
TEXT = "Good morning. The train to the city leaves at nine. Please bring your ticket with you. I will wait near the old bridge. We can have some tea when we arrive, and then walk home together before it gets dark."

def log():
    return (DATA / "app.log").read_text(errors="replace")[-5000:]

def wait(a, limit):
    end = time.time() + limit
    while a._running:
        assert time.time() < end, "timed out\n" + log()
        time.sleep(2)

folder = Path(tempfile.mkdtemp())
speech, film = folder / "speech.aiff", folder / "test \u00fc \ud55c film.mkv"
subprocess.run(["say", "-o", str(speech), TEXT], check=True)
subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=320x240:r=10", "-i", str(speech),
                "-shortest", "-c:v", "mpeg4", "-c:a", "aac", str(film)], check=True)
if sys.argv[2] == "srt":
    film.with_suffix(".srt").write_text("1\n00:00:00,200 --> 00:00:03,000\nGood morning, my friend.\n")

a = movie_dub.App()
a._pick(str(film))
while a._values is None and a._note.startswith("Reading"):
    time.sleep(0.5)
assert a._values, a._note
a.dub("test", "0")
wait(a, 2400)
assert a._result, a._status + "\n" + log()
assert re.search(r"Making [1-9]", log()) and "No voice for one line" not in log(), log()
info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-of", "json", "-show_streams", a._result],
                                 capture_output=True, text=True, check=True).stdout)
sound = [s["tags"].get("language") for s in info["streams"] if s["codec_type"] == "audio"]
assert len(sound) == 2 and sound[0] == "eng", sound
print("dubbed", sys.argv[2], sound, flush=True)

a.dub("full", "0")
time.sleep(5)
if a._running:
    a.stop()
    wait(a, 30)
    assert a._status.startswith("Stopped"), a._status
    print("stop ok")
