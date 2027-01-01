<img src="docs/logo.png" alt="" width="96">

# Movie Dub

**English voices for your films.** Free and open source.

Adds an English dub track to a film on your Mac. Music and sound effects are kept, and the original sound stays
as a second track.

**[Download for Mac](https://github.com/rakibhossain7/movie-dub/releases/latest)** (Apple chip, macOS 14 or newer)

[<img src="docs/promo.jpg" alt="Watch the 54 second Movie Dub promo video" width="480">](docs/promo.mp4)

*Click to watch the 54 second video.*

<img src="docs/screenshot.png" alt="Movie Dub with a film chosen, showing its length, language, subtitles and time needed" width="480">

*The app's window, with a made-up film.*

**Early version.** The released app passed a basic automated test on a fresh macOS 15 cloud machine (first setup,
dubbing with and without subtitles, Stop). Apart from that it has been used on one Mac only.

**Windows: untested on a real PC.** It is checked only on GitHub's Windows servers; nobody has
tried it on a real computer yet. There is no Windows download yet; see [Windows](#windows).

## Why I made it
I wanted to watch a Korean series, but I found no dub in a language I wanted to listen to, and I don't enjoy reading
subtitles all the way through. So I tried to solve it.

## You need
- A Mac with an Apple chip (M1 or newer) and macOS 14 or newer
- Internet for the first setup (about 1.5 GB; 1 GB more if you use Whisper)
- About 2.5 GB of disk for the setup (3.5 GB with Whisper), plus free space of at least the film's size plus 3 GB
- The free [VLC](https://www.videolan.org/) player

## Install
1. Download `MovieDub.zip` from the Releases page and open it.
2. Move **Movie Dub** to Applications.
3. Open it. macOS will block it, because it is not signed with a paid Apple developer account.
4. Go to **System Settings > Privacy & Security**, scroll down and click **Open Anyway**.

## Use
Choose a film, press **Try 10 minutes**, listen, then press **Dub this film**. A 74-minute film with subtitles took
about 85 minutes on the test Mac. Keep it plugged in with the lid open.

English subtitles (inside the film, or an `.srt` with the same name beside it) give the best result. Without them,
choose in **Settings**:
- **Whisper** (default): free, open source, runs on your Mac.
- **Google Gemini**: needs your own key; the film's speech is sent to Google; free use has daily limits.

Voices are matched by the sound of each speaker, and a small model decides man or woman. Some will be wrong.

## Windows
Untested on a real PC. Needs 64-bit Windows 10 or 11, the same internet and disk space as above (Whisper is 3 GB
here, not 1), [VLC](https://www.videolan.org/), Microsoft's WebView2 (already on most PCs) and the
[Visual C++ Redistributable](https://aka.ms/vs/17/release/vc_redist.x64.exe). It runs on the processor, not the
graphics card, so expect it to be slow, above all without subtitles.

1. In a copy of this code, run `powershell -ExecutionPolicy Bypass -File windows\build.ps1`.
2. Unzip `dist\MovieDub-Windows.zip` and double-click **Install Movie Dub.cmd**. If Windows warns you, choose
   **More info**, then **Run anyway**.
3. Open **Movie Dub** from the Desktop or the Start menu.

It installs to `%LOCALAPPDATA%\Programs\MovieDub` and keeps downloads in `%LOCALAPPDATA%\MovieDub`. To remove it,
delete both folders and the two shortcuts.
The `uv` tool also keeps a small cache in `%LOCALAPPDATA%\uv` and `%APPDATA%\uv`.

## Use it lawfully
Only dub films you are allowed to use. Do not share dubbed copies of films you do not own the rights to.

## What it downloads
Your Mac downloads these from their makers, under their own licences. The one exception: the man/woman
classifier's model code is included here (see [THIRD_PARTY.md](THIRD_PARTY.md)); only its weights are downloaded.

| Part | Job |
|---|---|
| [pywebview](https://github.com/r0x0r/pywebview) and [PyObjC](https://github.com/ronaldoussoren/pyobjc) | draw the window (BSD / MIT) |
| [voice-gender-classifier](https://github.com/JaesungHuh/voice-gender-classifier) | tells a man from a woman (MIT, 62 MB) |
| [Kokoro](https://github.com/thewh1teagle/kokoro-onnx) | English voices (uses eSpeak NG, GPL) |
| [Demucs](https://github.com/adefossez/demucs) | separates speech. The licence of its trained model is **unclear** |
| [WeSpeaker](https://github.com/wenet-e2e/wespeaker) via [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | tells speakers apart (credit: WeSpeaker authors) |
| [mlx-whisper](https://github.com/ml-explore/mlx-examples) (Mac) or [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (Windows) | optional translation |
| [FFmpeg](https://ffmpeg.org) build by [Martin Riedl](https://ffmpeg.martin-riedl.de) (Mac) or [Gyan Doshi](https://www.gyan.dev/ffmpeg/builds/) (Windows) | reads and writes video |

The app includes [uv](https://github.com/astral-sh/uv) (MIT / Apache-2.0). The MIT licence here covers this
project's own code only.

## Thanks
[VLC](https://www.videolan.org/) by VideoLAN, and the makers of every part listed above. Movie Dub is a personal
project, not connected with or endorsed by any of them.

## Feedback
Tried it? [Open an issue](https://github.com/rakibhossain7/movie-dub/issues) and say what worked and what did not.

## Licence
[MIT](LICENSE) for this project's code. See [THIRD_PARTY.md](THIRD_PARTY.md) for what ships with the app.

## Remove it
Delete the app and the folder `~/Library/Application Support/MovieDub`.

## Build it yourself
`sh mac/build.sh`
