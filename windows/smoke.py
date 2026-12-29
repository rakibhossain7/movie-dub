"""End to end on Windows, without the window: real setup, a real dub of a made-up clip, then Stop."""
import json, os, re, subprocess, sys, tempfile, time
from pathlib import Path

sys.path.insert(0, str(Path(sys.argv[1]).resolve()))  # the installed app folder
import app as movie_dub

movie_dub.windows_env()
DATA = movie_dub.DATA

def wait(a, limit):
    end, shown = time.time() + limit, ""
    while a._running:
        if a._status != shown:
            shown = a._status
            print(shown.encode("ascii", "replace").decode(), flush=True)
        assert time.time() < end, "timed out: " + (DATA / "app.log").read_text(encoding="utf-8")[-3000:]
        time.sleep(2)

def log():
    return (DATA / "app.log").read_text(encoding="utf-8", errors="replace")[-4000:].encode("ascii", "replace").decode()

a = movie_dub.App()
a._setup()
wait(a, 2400)
assert (DATA / "ready").exists(), log()

folder = Path(tempfile.mkdtemp())
speech, film = folder / "speech.wav", folder / "test \u00fc \ud55c film.mkv"
say = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
       f"$s.SetOutputToWaveFile('{speech}'); "
       "$s.Speak('Good morning. The train to the city leaves at nine. Please bring your ticket with you. "
       "I will wait for you near the old bridge.'); $s.Dispose()")
subprocess.run(["powershell", "-NoProfile", "-Command", say], check=True)
subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=320x240:r=10", "-i", str(speech),
                "-shortest", "-c:v", "mpeg4", "-c:a", "aac", str(film)], check=True)

a._pick(str(film))
while a._values is None and a._note.startswith("Reading"):
    time.sleep(0.5)
assert a._values, a._note
a.dub("test", "0")
wait(a, 2400)
assert a._result, a._status + "\n" + log()
text = (DATA / "app.log").read_text(encoding="utf-8")  # a silent voice failure still saves a film
assert re.search(r"Making [1-9]", text) and "No voice for one line" not in text, log()
info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-of", "json", "-show_streams", a._result],
                                 capture_output=True, encoding="utf-8", check=True).stdout)
sound = [s["tags"].get("language") for s in info["streams"] if s["codec_type"] == "audio"]
assert len(sound) == 2 and sound[0] == "eng", sound
print("dubbed", sound, flush=True)

a.dub("full", "0")
time.sleep(20)
assert a._running, "finished before Stop could be tried: " + a._status
a.stop()
wait(a, 30)  # only ends if the whole process tree died and closed its pipe
assert a._status.startswith("Stopped"), a._status
print("stop ok\nsmoke ok")
