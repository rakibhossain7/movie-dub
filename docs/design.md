# Movie Dub: Mac app design

## Why
Anyone can download the app from GitHub and add an English dub to a film without Claude Code or Terminal.

## Approaches
- **A. Small app that sets itself up (chosen).** Small download; fetches tools on first opening. Easy to publish and update; first opening needs internet and a wait.
- **B. Everything inside.** No first-run wait; very large file, harder to build, may exceed GitHub's per-file limit.

## What the person sees
One window:
1. **Choose film** button.
2. **Test 10 minutes** (with a "start at" box) or **Whole movie**.
3. Progress bar with a plain-words step ("Part 3 of 15: separating voices").
4. **Stop** button. Finished parts are kept; the same film continues later.
5. When done: **Open film** and **Show in Finder**.

First opening shows "Setting up, one time only" with progress (roughly 1 to 1.5 GB, from this Mac's measured sizes).
**Settings** (change any time) has one choice, used only when a film has no English subtitles:
- **Whisper (default):** free, open source, runs on the Mac, no key. Extra download of about 1 GB the first time it is needed.
- **Google Gemini:** not open source; needs the person's own key (stored in the Keychain) and internet; free tier has daily limits. The film's speech is sent to Google.

The language is Python. Whisper translation quality is untested and gets compared with the film's subtitles before release.

## How it works
- Same dubbing engine as today (`dub.py`), including the voice-matching and sound-placement fixes.
- Window: pywebview (ui.html drawn by macOS WebKit, with blur). About 3 MB, fetched by uv on first run.
- `Movie Dub.app` holds only our code and a launcher. On first opening it downloads `uv` (which brings Python and the libraries), ffmpeg, and the voice and speaker models. All versions are pinned.
- Everything downloaded or produced goes in `~/Library/Application Support/MovieDub`. Nothing is written inside the app.
- Working files are deleted after a successful dub. The dubbed film is saved next to the original.
- The Mac is kept from idle-sleeping while dubbing.
- Opens in VLC if installed, otherwise says VLC is needed.
- Errors show in the window, with a saved log that never contains the key.

## Added after review (Opus)
Claims about other people's Macs come from the review and are untested until built.

- **Needs an Apple-chip Mac with macOS 14 or newer.**
- Launcher is a small compiled arm64 program (a script launcher may ask for Rosetta). Ad-hoc signed, zipped with `ditto`.
- Pin `demucs==4.0.1` (newer needs a newer torch) and lock all library versions.
- Engine: replace Terminal prompts and exits with window messages; set PATH; keep every download and cache under Application Support. Check that long paths don't break the voice library.
- Stop must end all child processes. Save speaker data only when its part finishes, so resuming doesn't count lines twice.
- Check free space on both the app's disk and the film's disk.
- ffmpeg and ffprobe: Martin Riedl's signed arm64 build. Verify checksums for ffmpeg, uv and models. Confirm its licence and that it works with our engine.
- Models are downloaded by the user's Mac, never bundled. Credit the speaker model. The licence of the voice-separation model's weights is unclear: say so in the README.

## Sharing
- GitHub repository with code, README and licence (MIT proposed). A zipped app on the Releases page.
- README covers: first-time "Open Anyway" in System Settings, Apple-chip Macs only, disk and time needed, and that people should only dub films they are allowed to use.
- No films, keys, models or working files in the repository.
- I ask before creating or publishing anything on GitHub.

## Not included
Intel Macs, Android, Apple developer signing, automatic updates, dubbing into other languages.

## How it gets checked
- Built-in self-tests, plus a check that sound sits next to its picture in the output file.
- A full first-run setup into an empty folder on this Mac, then a short clip dubbed through the window.
- Not possible here: a Mac that has never had these tools, or an Intel Mac. Someone else should try it before it is announced.
