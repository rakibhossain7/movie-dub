# /// script
# requires-python = "==3.11.*"
# dependencies = ["pywebview==6.2.1"]
# [tool.uv]
# exclude-newer = "2026-12-24T00:00:00Z"
# ///
"""The Movie Dub window. The dubbing itself is dub.py, run as a separate process."""
import hashlib, json, os, queue, re, signal, subprocess, sys, threading, time, zipfile
from pathlib import Path
import keystore

HERE = Path(__file__).parent
WINDOWS = sys.platform == "win32"
EXE = ".exe" if WINDOWS else ""
DATA = Path(os.environ.get("MOVIEDUB_HOME") or
            (Path(os.environ["LOCALAPPDATA"]) / "MovieDub" if WINDOWS
             else Path.home() / "Library/Application Support/MovieDub"))
UV = os.environ.get("UV") or "uv"
# name -> (address, expected SHA-256, programs inside)
if WINDOWS:
    UV = str(HERE / "uv.exe") if (HERE / "uv.exe").exists() else UV
    FFMPEG = {"ffmpeg.zip": ("https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip",
                             "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd",
                             ("ffmpeg.exe", "ffprobe.exe"))}
else:
    BASE = "https://ffmpeg.martin-riedl.de/download/macos/arm64/1795207104_9.1/"
    FFMPEG = {f"{name}.zip": (BASE + f"{name}.zip", digest, (name,)) for name, digest in (
        ("ffmpeg", "1f66e9a690a7f1c9e60b012379f8869c11818d1797f45b21dbb2f2564ba61ae1"),
        ("ffprobe", "6ef2df5f575042923a28537ab37adf936f28bf3e7b85de23a1447ed447ec1dbd"))}
# no console window flashing up for each tool
QUIET = {"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS else {}

def windows_env():
    """What mac/launch.sh sets on a Mac: everything downloaded stays in DATA."""
    for name, folder in (("UV_CACHE_DIR", "uv/cache"), ("UV_PYTHON_INSTALL_DIR", "uv/python"),
                         ("UV_TOOL_DIR", "uv/tools"), ("TORCH_HOME", "torch"), ("HF_HOME", "huggingface")):
        os.environ.setdefault(name, str(DATA / folder))
    os.environ.update(UV_PYTHON_PREFERENCE="only-managed", PYTHONUTF8="1",
                      PATH=str(DATA / "bin") + os.pathsep + os.environ["PATH"])

def stay_awake(on):
    """Windows only; a Mac uses caffeinate. Applies to the calling thread."""
    import ctypes
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if on else 0x80000000)

def settings():
    try:
        return json.loads((DATA / "settings.json").read_text())
    except (OSError, ValueError):
        return {"translator": "whisper"}

def save_key(key):
    if not re.fullmatch(r"[\w.\-]+", key):
        raise ValueError("That does not look like a Gemini key.")
    keystore.save(key, DATA)

def redact(text):
    return re.sub(r"AIza[\w-]+|AQ\.[\w-]+", "[key]", text)

def verified(path, digest):
    return bool(digest) and hashlib.sha256(path.read_bytes()).hexdigest() == digest

def friendly(line):
    """(message to show or None, percent or None) for one line of engine output."""
    m = re.match(r"At minute (\d+) of (\d+)", line)
    if m:
        done, total = int(m[1]), max(int(m[2]), 1)
        return f"Dubbing: minute {done} of {total}", 100 * done / total
    if line.startswith(("  Separating", "  Working out", "  Making", "  Translating", "Listening", "Joining",
                        "Getting", "Downloading", "Using ")):
        return line.strip(), None
    return None, None

TILES = ("LENGTH", "SPOKEN IN", "SUBTITLES", "TIME NEEDED")
LANGUAGES = {"kor": "Korean", "jpn": "Japanese", "hin": "Hindi", "ben": "Bengali", "chi": "Chinese", "zho": "Chinese",
             "spa": "Spanish", "fre": "French", "fra": "French", "eng": "English", "und": "Unknown"}
STEPS = ("Read the film", "Dub", "Save")

def step_of(line):
    """Which of STEPS a line of engine output belongs to, or None."""
    if line.startswith("Joining"):
        return 2
    if line.startswith(("At minute", "  Separating", "  Working out", "  Making", "  Translating")):
        return 1
    if line.startswith(("Listening", "Using ")):
        return 0
    return None

def clock(seconds):
    m = max(int(round(seconds / 60)), 1)
    return f"{m // 60} h {m % 60:02} min" if m >= 60 else f"{m} min"

def describe(info, size, sidecar):
    """The four TILES values and one sentence about a chosen film, from ffprobe's answer."""
    streams = info.get("streams", [])
    seconds = float(info.get("format", {}).get("duration", 0))
    spoken = [x.get("tags", {}).get("language", "und") for x in streams if x.get("codec_type") == "audio"]
    english = sidecar or any(x.get("codec_type") == "subtitle" and x.get("tags", {}).get("language") == "eng"
                             and x.get("codec_name") not in ("hdmv_pgs_subtitle", "dvd_subtitle") for x in streams)
    # shortcut: rates measured on one 8 GB M1; learn them per Mac if the guess is often far off
    values = (clock(seconds), LANGUAGES.get(spoken[0], spoken[0]) if spoken else "No sound",
              "English" if english else "No English", "≈ " + clock(seconds * (1.1 if english else 3.3)))
    note = ("Uses the film's English subtitles." if english
            else "No English subtitles, so it translates first. That takes longer.")
    return values, f"{note}  {size / 1e9:.1f} GB"

NO_VLC = "Install the free VLC player from videolan.org to watch the film."

def find_vlc():
    """Where VLC is installed, or None."""
    if WINDOWS:
        places = [Path(os.environ[v]) / "VideoLAN/VLC/vlc.exe"
                  for v in ("ProgramFiles", "ProgramFiles(x86)") if v in os.environ]
    else:
        places = [Path("/Applications/VLC.app"), Path.home() / "Applications/VLC.app"]
    return next((p for p in places if p.exists()), None)

class App:
    """What the window can ask for. ui.html reads state() a few times a second and draws it."""
    # names start with _ so pywebview does not expose them to the page
    def __init__(self):
        self._window, self._movie, self._result, self._proc, self._stopped = None, None, None, None, False
        self._running, self._status, self._percent, self._step = False, "", None, None
        self._began = self._first = self._took = None
        self._values, self._note = None, ""

    def state(self):
        screen = "work" if self._running or self._result else "ready" if self._movie else "start"
        timing = f"Took {clock(self._took)}" if self._took else ""
        if self._running and self._began:
            timing = f"Running for {clock(time.time() - self._began)}"
            if self._first and self._percent is not None:
                when, percent = self._first
                if self._percent > percent:  # pace since the first part, so resumed parts do not flatter it
                    left = (time.time() - when) * (100 - self._percent) / (self._percent - percent)
                    timing += f"  ·  about {clock(left)} left"
        status = self._status or (NO_VLC if screen == "ready" and not find_vlc() else "")  # say it before the long wait
        return {"screen": screen, "done": bool(self._result) and not self._running,
                "name": Path(self._movie).name if self._movie else "", "tiles": self._values, "note": self._note,
                "status": status, "percent": self._percent, "step": self._step, "timing": timing}

    def choose(self):
        if self._running:
            return
        import webview
        picked = self._window.create_file_dialog(webview.FileDialog.OPEN)
        if picked:
            self._pick(str(picked[0]))

    def _pick(self, path):
        self._movie, self._result, self._status = path, None, ""
        self._percent = self._step = self._took = None
        self._values, self._note = None, "Reading the film…"
        def target():
            try:
                out = subprocess.run([str(DATA / "bin" / f"ffprobe{EXE}"), "-v", "error", "-show_streams",
                                      "-show_format", "-of", "json", path], capture_output=True, encoding="utf-8",
                                     check=True, **QUIET).stdout
                film = Path(path)
                found = describe(json.loads(out), film.stat().st_size, film.with_suffix(".srt").exists())
            except (OSError, ValueError, subprocess.CalledProcessError):
                found = (None, "Could not read this file's details.")
            if path == self._movie:
                self._values, self._note = found
        threading.Thread(target=target, daemon=True).start()

    def _spawn(self, args, log):
        env = {**os.environ, "PYTHONUNBUFFERED": "1", "MOVIEDUB_APP": "1", "MOVIEDUB_HOME": str(DATA),
               "DUB_TRANSLATOR": settings()["translator"]}
        command = [UV, "run", "--script", str(HERE / "dub.py"), *args]
        if WINDOWS:
            stay_awake(True)
        try:
            self._proc = subprocess.Popen(command if WINDOWS else ["caffeinate", "-i", *command], env=env,
                                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                          encoding="utf-8", errors="replace", start_new_session=True, **QUIET)
            last = ""
            for line in self._proc.stdout:  # text mode also splits progress bars at \r
                line = redact(line.rstrip())
                log.write(line + "\n")
                if line.startswith("RESULT: "):
                    self._result = line[8:]
                elif line:
                    last = line
                    self._progress(line)
            return self._proc.wait(), last
        finally:
            if WINDOWS:
                stay_awake(False)

    def _progress(self, line):
        message, percent = friendly(line)
        step = step_of(line)
        if step is not None:
            self._step = step
        if percent is not None:
            self._percent = percent
            self._first = self._first or (time.time(), percent)
        if message:
            self._status = message

    def _work(self, job, finished):
        """Run job(log) off the window's thread and report back."""
        def target():
            DATA.mkdir(parents=True, exist_ok=True)
            with open(DATA / "app.log", "w", buffering=1, encoding="utf-8") as log:
                try:
                    code, last = job(log)
                except Exception as e:
                    code, last = 1, redact(str(e))
                    log.write(last + "\n")
            self._finish(code, last, finished)
        self._stopped, self._running = False, True
        threading.Thread(target=target, daemon=True).start()

    def _finish(self, code, last, finished):
        self._proc = None
        if self._stopped:
            self._status = "Stopped. Finished parts are kept; run the same film again to continue."
        elif code:
            self._status = f"Something went wrong: {last}\nDetails are in {DATA / 'app.log'}"
        elif finished == "setup":
            (DATA / "ready").write_text("ok")
            self._status = "Setup done."
        else:
            self._percent, self._step, self._took = 100, len(STEPS), time.time() - self._began
            self._status = "Your dubbed film is saved next to the original."
        if code or self._stopped:
            self._result = None
        self._running = False

    def _setup(self):
        self._status = "Setting up, one time only. This downloads a few large files…"
        def job(log):
            tools = DATA / "bin"
            tools.mkdir(exist_ok=True)
            for name, (url, digest, programs) in FFMPEG.items():
                self._progress(f"Downloading {name[:-4]}")
                z = tools / name
                subprocess.run(["curl", "-fsSL", "-o", str(z), url], check=True, **QUIET)
                if not verified(z, digest):
                    z.unlink()
                    raise RuntimeError(f"The {name[:-4]} download does not match its expected contents.")
                with zipfile.ZipFile(z) as archive:
                    for member in archive.namelist():
                        program = member.rsplit("/", 1)[-1]
                        if program in programs:
                            (tools / program).write_bytes(archive.read(member))
                            (tools / program).chmod(0o755)
                z.unlink()
            return self._spawn(["--setup"], log)
        self._work(job, "setup")

    def back(self):
        """From a finished run to the Ready screen, for example from the test to the whole film."""
        if not self._running:
            self._result, self._status = None, ""

    def dub(self, mode, start):
        start = start.strip() or "0"
        if self._running or not self._movie:
            return
        if mode not in ("test", "full") or not re.fullmatch(r"(\d+:){0,2}\d+", start):
            self._status = "Start time should look like 00:12:00."
            return
        if not (DATA / "ready").exists():  # setup failed or was stopped: run it again first
            self._setup()
            return
        self._result = self._percent = self._first = self._took = None
        self._began, self._step, self._status = time.time(), 0, "Starting…"
        self._work(lambda log: self._spawn([self._movie, mode, start], log), "dub")

    def stop(self):
        if self._proc and self._proc.poll() is None:
            self._stopped = True
            if WINDOWS:  # /T: the engine and everything it started
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(self._proc.pid)], capture_output=True, **QUIET)
            else:
                os.killpg(self._proc.pid, signal.SIGTERM)  # the engine and everything it started

    def play(self):
        vlc = find_vlc()
        if not vlc:
            self._status = NO_VLC
        elif self._result:
            if WINDOWS:
                subprocess.Popen([str(vlc), self._result])
            else:
                subprocess.run(["open", "-a", "VLC", self._result])

    def reveal(self):
        if self._result:
            subprocess.run(["explorer", "/select,", os.path.normpath(self._result)] if WINDOWS
                           else ["open", "-R", self._result])

    def translator(self):
        return settings()["translator"]

    def save(self, translator, key):
        """Returns a message to show, or an empty string when saved."""
        try:
            if key.strip():
                save_key(key.strip())
        except ValueError as e:
            return str(e)
        except (OSError, subprocess.CalledProcessError):
            return "Could not save the key."
        DATA.mkdir(parents=True, exist_ok=True)
        (DATA / "settings.json").write_text(json.dumps({"translator": "gemini" if translator == "gemini" else "whisper"}))
        return ""

def main():
    if WINDOWS:
        windows_env()
        if sys.stderr is None:  # started from the shortcut: keep errors somewhere
            DATA.mkdir(parents=True, exist_ok=True)
            sys.stdout = sys.stderr = open(DATA / "launch.log", "w", buffering=1, encoding="utf-8")
    import webview
    if not WINDOWS:
        from AppKit import NSApplication, NSImage
        icon = HERE / "AppIcon.icns"
        if icon.exists():  # the window belongs to Python, so the Dock needs telling
            NSApplication.sharedApplication().setApplicationIconImage_(
                NSImage.alloc().initWithContentsOfFile_(str(icon)))
    app = App()
    app._window = webview.create_window("Movie Dub", str(HERE / "ui.html"), js_api=app, width=640,
                                        height=580 if WINDOWS else 540,  # Windows counts the title bar
                                        resizable=False, transparent=not WINDOWS, vibrancy=not WINDOWS)
    app._window.events.closing += app.stop
    if not (DATA / "ready").exists():
        app._setup()
    webview.start()

def selftest():
    assert friendly("At minute 15 of 74") == ("Dubbing: minute 15 of 74", 100 * 15 / 74)
    assert friendly("  Making 4 English lines") == ("Making 4 English lines", None)
    assert friendly("  0%|    | 0.0/10") == (None, None)
    assert redact("key AIzaSyAbc_123 bad") == "key [key] bad"
    assert not verified(Path(__file__), "") and not verified(Path(__file__), "0" * 64)
    assert step_of("At minute 0 of 74") == 1 and step_of("Joining and saving the movie") == 2 and step_of("x") is None
    assert clock(10) == "1 min" and clock(5040) == "1 h 24 min"
    film = {"format": {"duration": "600"}, "streams": [{"codec_type": "audio", "tags": {"language": "kor"}}]}
    values, note = describe(film, 2e9, False)
    assert values == ("10 min", "Korean", "No English", "≈ 33 min") and note.endswith("2.0 GB"), values
    assert describe(film, 2e9, True)[0][2:] == ("English", "≈ 11 min")
    a = App()
    assert a.state()["screen"] == "start"
    a._movie = "/x/film.mp4"
    assert a.state()["screen"] == "ready" and a.state()["name"] == "film.mp4"
    a._running, a._began = True, time.time()
    a._progress("At minute 15 of 74")
    assert a.state()["screen"] == "work" and a.state()["step"] == 1 and round(a.state()["percent"]) == 20
    a._finish(1, "boom", "dub")
    assert a.state()["screen"] == "ready" and "boom" in a.state()["status"]
    a._result, a._began = "/x/out.mkv", time.time()
    a._finish(0, "", "dub")
    assert a.state()["done"] and a.state()["percent"] == 100
    a.back()
    assert a.state()["screen"] == "ready"
    global DATA, find_vlc
    real, find_vlc = find_vlc, lambda: None
    a._status = ""
    assert a.state()["screen"] == "ready" and a.state()["status"] == NO_VLC
    find_vlc = lambda: Path("vlc")
    assert a.state()["status"] == ""
    find_vlc = real
    DATA, ran = Path("/nonexistent"), []
    a._setup = lambda: ran.append(1)
    a.dub("full", "0")
    assert ran and not a._running, "a missing setup runs again before dubbing"
    if WINDOWS:
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            keystore.save("AIzaTest-key.1", folder)
            assert keystore.load(folder) == "AIzaTest-key.1" and keystore.load(folder + "/none") == ""
            assert b"AIzaTest" not in (Path(folder) / "gemini.key").read_bytes()
    print("selftest ok")

if __name__ == "__main__":
    selftest() if "--selftest" in sys.argv else main()
