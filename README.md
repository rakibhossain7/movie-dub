# Movie Dub

Adds an English dub track to a film on your Mac. Music and sound effects are kept, and the original sound stays
as a second track.

**Early version. Tested on one Mac only.**

## You need
- A Mac with an Apple chip (M1 or newer) and macOS 14 or newer
- Internet for the first setup (about 1.5 GB; 3 GB more if you use Whisper)
- Free space of at least the film's size plus 3 GB
- The free [VLC](https://www.videolan.org/) player

## Install
1. Download `MovieDub.zip` from the Releases page and open it.
2. Move **Movie Dub** to Applications.
3. Open it. macOS will block it, because it is not signed with a paid Apple developer account.
4. Go to **System Settings > Privacy & Security**, scroll down and click **Open Anyway**.

## Use
Choose a film, press **Test 10 minutes**, listen, then press **Whole movie**. A 74-minute film with subtitles took
about 85 minutes on the test Mac. Keep it plugged in with the lid open.

English subtitles (inside the film, or an `.srt` with the same name beside it) give the best result. Without them,
choose in **Settings**:
- **Whisper** (default): free, open source, runs on your Mac.
- **Google Gemini**: needs your own key; the film's speech is sent to Google; free use has daily limits.

Voices are matched by the sound of each speaker. Some will be wrong.

## Use it lawfully
Only dub films you are allowed to use. Do not share dubbed copies of films you do not own the rights to.

## What it downloads
Nothing below is included here; your Mac downloads it from its makers, under their own licences.

| Part | Job |
|---|---|
| [Kokoro](https://github.com/thewh1teagle/kokoro-onnx) | English voices (uses eSpeak NG, GPL) |
| [Demucs](https://github.com/adefossez/demucs) | separates speech. The licence of its trained model is **unclear** |
| [WeSpeaker](https://github.com/wenet-e2e/wespeaker) via [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | tells speakers apart (credit: WeSpeaker authors) |
| [mlx-whisper](https://github.com/ml-explore/mlx-examples) | optional translation |
| [FFmpeg](https://ffmpeg.org) build by [Martin Riedl](https://ffmpeg.martin-riedl.de) | reads and writes video |

The app includes [uv](https://github.com/astral-sh/uv) (MIT / Apache-2.0). The MIT licence here covers this
project's own code only.

## Licence
[MIT](LICENSE) for this project's code. See [THIRD_PARTY.md](THIRD_PARTY.md) for what ships with the app.

## Remove it
Delete the app and the folder `~/Library/Application Support/MovieDub`.

## Build it yourself
`sh mac/build.sh`
