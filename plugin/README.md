# chordotomy for Claude Code

Get a song's chords and have its harmony explained. The plugin runs [chordotomy](https://github.com/zeikar/chordotomy), a local chord analyzer, on an audio file, writes out the key and the chords on a timeline, and explains the secondary dominants, borrowed chords, key changes and bass lines when you ask.

## Install

```text
/plugin marketplace add zeikar/chordotomy
/plugin install chordotomy@chordotomy
```

The plugin ships no program of its own. Its skills have Claude run the chordotomy release it names from PyPI, through `uvx`, as shell commands under your Claude Code permissions.

You need [uv](https://docs.astral.sh/uv/) and python3. The analyzer reads wav, flac, ogg and mp3 files. The first run installs the analyzer into uv's cache, about 600 MB, and downloads an 81 MB beat-tracking model, so it can take several minutes. On an Intel Mac, which the model has no build for, a simpler built-in recognizer is used instead.

## Try it

- "Get the chords of song.mp3"
- "Explain the harmony of this recording: song.wav"
- "What key is demo.flac in, and does it change?"

## Precision mode

Ask for precision mode when you have a MIDI transcription of the same recording: "Read the chords of song.mp3 from song.mid, in precision mode". An agent reads the chords from the transcribed notes, which costs tens of thousands of tokens a song. The plugin makes no transcription itself.

## Privacy policy

The plugin has no server, no account and no telemetry. Its author receives nothing from your use of it.

- **Your recording** is analyzed on your machine and is never uploaded.
- **What Claude reads:** the chord timeline as text, with the recording's file name and path, and in precision mode the transcribed notes, the melody included. Anthropic handles that text like the rest of your conversation, under [its privacy policy](https://www.anthropic.com/legal/privacy).
- **Network:** uv downloads the analyzer and its packages from PyPI (on Linux, PyTorch from pytorch.org; and Python itself from GitHub if you have no recent version), and the analyzer downloads its beat-tracking model from the model authors' server at Johannes Kepler University Linz. Those servers see an ordinary download request, with your IP address and nothing about your music. The plugin downloads no music: a link is not enough, so give it a file.
- **What is kept, all on your machine, until you delete it:** the timeline, saved next to the recording; precision mode's working files, in a temporary folder; and the analyzer and its model, in uv's cache and `~/.cache/chordotomy`.

Questions and security reports: https://github.com/zeikar/chordotomy/issues.

## Limits and help

Chords are extracted automatically and can be wrong, so check them by ear. The [viewer](https://zeikar.dev/chordotomy/) plays a recording with its chords and lets you correct them. Report a problem at https://github.com/zeikar/chordotomy/issues.
