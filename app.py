# /// script
# requires-python = "==3.11.*"
# ///
"""The Movie Dub window. The dubbing itself is dub.py, run as a separate process."""
import hashlib, json, os, queue, re, signal, subprocess, threading, zipfile
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

HERE = Path(__file__).parent
DATA = Path(os.environ.get("MOVIEDUB_HOME") or Path.home() / "Library/Application Support/MovieDub")
UV = os.environ.get("UV") or "uv"
BASE = "https://ffmpeg.martin-riedl.de/download/macos/arm64/1795207104_9.1/"
SHA256 = {"ffmpeg": "1f66e9a690a7f1c9e60b012379f8869c11818d1797f45b21dbb2f2564ba61ae1",
          "ffprobe": "6ef2df5f575042923a28537ab37adf936f28bf3e7b85de23a1447ed447ec1dbd"}

def settings():
    try:
        return json.loads((DATA / "settings.json").read_text())
    except (OSError, ValueError):
        return {"translator": "whisper"}

def save_key(key):
    if not re.fullmatch(r"[\w.\-]+", key):
        raise ValueError("That does not look like a Gemini key.")
    # through stdin, so the key never appears in the process list
    subprocess.run(["security", "-i"], input=f'add-generic-password -U -s movie-dub -a gemini -w "{key}"\n',
                   text=True, capture_output=True, check=True)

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

class App:
    def __init__(self, root):
        self.root, self.movie, self.result, self.proc, self.stopped = root, None, None, None, False
        self.events = queue.Queue()
        root.title("Movie Dub")
        root.resizable(False, False)
        f = ttk.Frame(root, padding=20)
        f.grid()
        self.choose = ttk.Button(f, text="Choose film…", command=self.pick)
        self.choose.grid(row=0, column=0, sticky="w")
        ttk.Button(f, text="Settings…", command=self.edit_settings).grid(row=0, column=2, sticky="e")
        self.name = ttk.Label(f, text="No film chosen", wraplength=420)
        self.name.grid(row=1, column=0, columnspan=3, sticky="w", pady=(8, 12))
        self.test = ttk.Button(f, text="Test 10 minutes", command=lambda: self.dub("test"))
        self.test.grid(row=2, column=0, sticky="w")
        at = ttk.Frame(f)
        at.grid(row=2, column=1)
        ttk.Label(at, text="start at").grid(row=0, column=0, padx=4)
        self.start = ttk.Entry(at, width=9)
        self.start.insert(0, "00:10:00")
        self.start.grid(row=0, column=1)
        self.full = ttk.Button(f, text="Whole movie", command=lambda: self.dub("full"))
        self.full.grid(row=2, column=2, sticky="e")
        self.bar = ttk.Progressbar(f, length=420, maximum=100)
        self.bar.grid(row=3, column=0, columnspan=3, pady=12)
        self.status = ttk.Label(f, text="", wraplength=420)
        self.status.grid(row=4, column=0, columnspan=3, sticky="w")
        self.stop_button = ttk.Button(f, text="Stop", command=self.stop, state="disabled")
        self.stop_button.grid(row=5, column=0, sticky="w", pady=(12, 0))
        self.open = ttk.Button(f, text="Open film", command=self.open_film, state="disabled")
        self.open.grid(row=5, column=1, pady=(12, 0))
        self.show = ttk.Button(f, text="Show in Finder", state="disabled",
                               command=lambda: subprocess.run(["open", "-R", self.result]))
        self.show.grid(row=5, column=2, sticky="e", pady=(12, 0))
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(100, self.poll)
        if (DATA / "ready").exists():
            self.idle("Ready.")
        else:
            self.run_setup()

    def busy(self, message):
        for b in (self.choose, self.test, self.full, self.open, self.show):
            b["state"] = "disabled"
        self.stop_button["state"] = "normal"
        self.status["text"] = message

    def idle(self, message):
        self.choose["state"] = "normal"
        self.test["state"] = self.full["state"] = "normal" if self.movie else "disabled"
        self.stop_button["state"] = "disabled"
        self.open["state"] = self.show["state"] = "normal" if self.result else "disabled"
        self.bar.stop()
        self.bar["mode"] = "determinate"
        self.status["text"] = message

    def pick(self):
        path = filedialog.askopenfilename(title="Choose a film to dub")
        if path:
            self.movie, self.result = path, None
            self.name["text"] = Path(path).name
            self.bar["value"] = 0
            self.idle("Ready.")

    def spawn(self, args, log):
        env = {**os.environ, "PYTHONUNBUFFERED": "1", "MOVIEDUB_APP": "1", "MOVIEDUB_HOME": str(DATA),
               "DUB_TRANSLATOR": settings()["translator"]}
        self.proc = subprocess.Popen(["caffeinate", "-i", UV, "run", "--script", str(HERE / "dub.py"), *args],
                                     env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, text=True, errors="replace", start_new_session=True)
        last = ""
        for line in self.proc.stdout:  # text mode also splits progress bars at \r
            line = redact(line.rstrip())
            log.write(line + "\n")
            if line.startswith("RESULT: "):
                self.events.put(("result", line[8:]))
            elif line:
                last = line
                self.events.put(("line", line))
        return self.proc.wait(), last

    def work(self, job, finished):
        """Run job(log) off the window's thread and report back."""
        def target():
            DATA.mkdir(parents=True, exist_ok=True)
            with open(DATA / "app.log", "w", buffering=1) as log:
                try:
                    code, last = job(log)
                except Exception as e:
                    code, last = 1, redact(str(e))
                    log.write(last + "\n")
            self.events.put(("done", (code, last, finished)))
        self.stopped = False
        self.bar["mode"] = "indeterminate"
        self.bar.start()
        threading.Thread(target=target, daemon=True).start()

    def run_setup(self):
        self.busy("Setting up, one time only. This downloads a few large files…")
        def job(log):
            tools = DATA / "bin"
            tools.mkdir(exist_ok=True)
            for name, digest in SHA256.items():
                self.events.put(("line", f"Downloading {name}"))
                z = tools / f"{name}.zip"
                subprocess.run(["curl", "-fsSL", "-o", str(z), BASE + z.name], check=True)
                if not verified(z, digest):
                    z.unlink()
                    raise RuntimeError(f"The {name} download does not match its expected contents.")
                with zipfile.ZipFile(z) as archive:
                    archive.extract(name, tools)
                (tools / name).chmod(0o755)
                z.unlink()
            return self.spawn(["--setup"], log)
        self.work(job, "setup")

    def dub(self, mode):
        start = self.start.get().strip() or "0"
        if not re.fullmatch(r"(\d+:){0,2}\d+", start):
            messagebox.showerror("Movie Dub", "Start time should look like 00:12:00.")
            return
        self.result = None
        self.busy("Starting…")
        self.work(lambda log: self.spawn([self.movie, mode, start], log), "dub")

    def poll(self):
        while not self.events.empty():
            kind, value = self.events.get()
            if kind == "result":
                self.result = value
            elif kind == "line":
                message, percent = friendly(value)
                if percent is not None:
                    self.bar.stop()
                    self.bar["mode"] = "determinate"
                    self.bar["value"] = percent
                if message:
                    self.status["text"] = message
            else:
                self.finish(*value)
        self.root.after(100, self.poll)

    def finish(self, code, last, finished):
        self.proc = None
        if self.stopped:
            self.idle("Stopped. Finished parts are kept; run the same film again to continue.")
        elif code:
            self.idle(f"Something went wrong: {last}\nDetails are in {DATA / 'app.log'}")
        elif finished == "setup":
            (DATA / "ready").write_text("ok")
            self.idle("Setup done. Choose a film.")
        else:
            self.bar["value"] = 100
            self.idle("Done. Your dubbed film is saved next to the original.")

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.stopped = True
            os.killpg(self.proc.pid, signal.SIGTERM)  # the engine and everything it started

    def close(self):
        self.stop()
        self.root.destroy()

    def open_film(self):
        if Path("/Applications/VLC.app").exists():
            subprocess.run(["open", "-a", "VLC", self.result])
        else:
            messagebox.showinfo("Movie Dub", "Install the free VLC player from videolan.org to watch the film.")

    def edit_settings(self):
        w = tk.Toplevel(self.root, padx=20, pady=20)
        w.title("Settings")
        choice = tk.StringVar(value=settings()["translator"])
        ttk.Label(w, text="For films without English subtitles, translate with:").grid(sticky="w")
        ttk.Radiobutton(w, text="Whisper: free, on this Mac (about 3 GB the first time)", variable=choice,
                        value="whisper").grid(sticky="w")
        ttk.Radiobutton(w, text="Google Gemini: your own key; the film's speech is sent to Google", variable=choice,
                        value="gemini").grid(sticky="w")
        ttk.Label(w, text="Gemini key (leave empty to keep the saved one):").grid(sticky="w", pady=(10, 0))
        key = ttk.Entry(w, show="•", width=48)
        key.grid(sticky="w")
        def save():
            try:
                if key.get().strip():
                    save_key(key.get().strip())
            except (ValueError, subprocess.CalledProcessError) as e:
                messagebox.showerror("Movie Dub", str(e) if isinstance(e, ValueError) else "Could not save the key.")
                return
            DATA.mkdir(parents=True, exist_ok=True)
            (DATA / "settings.json").write_text(json.dumps({"translator": choice.get()}))
            w.destroy()
        ttk.Button(w, text="Save", command=save).grid(sticky="e", pady=(12, 0))

def selftest():
    assert friendly("At minute 15 of 74") == ("Dubbing: minute 15 of 74", 100 * 15 / 74)
    assert friendly("  Making 4 English lines") == ("Making 4 English lines", None)
    assert friendly("  0%|    | 0.0/10") == (None, None)
    assert redact("key AIzaSyAbc_123 bad") == "key [key] bad"
    assert not verified(Path(__file__), "") and not verified(Path(__file__), "0" * 64)
    print("selftest ok")

if __name__ == "__main__":
    import sys
    if "--selftest" in sys.argv:
        selftest()
    else:
        root = tk.Tk()
        App(root)
        root.mainloop()
