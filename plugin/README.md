# chordotomy for Claude Code

Get a song's chords and have its harmony explained. The plugin runs [chordotomy](https://github.com/zeikar/chordotomy), a local chord analyzer, on a recording or a YouTube link, writes out the key and the chords on a timeline, and explains the secondary dominants, borrowed chords, key changes and bass lines when you ask.

## Install

```text
/plugin marketplace add zeikar/chordotomy
/plugin install chordotomy@chordotomy
```

You need [uv](https://docs.astral.sh/uv/) and python3. A YouTube link also needs [ffmpeg](https://ffmpeg.org/download.html). The first run installs the analyzer into uv's cache, about 600 MB, and downloads an 81 MB beat-tracking model, so it can take several minutes. On an Intel Mac, which the model has no build for, a simpler built-in recognizer is used instead.

## Try it

- "Get the chords of song.mp3"
- "Explain the harmony of this recording: song.wav"
- "What key is this song in? <YouTube link>"

## Precision mode

Ask for precision mode when you have a MIDI transcription of the same recording: "Read the chords of song.mp3 from song.mid, in precision mode". An agent reads the chords from the transcribed notes, which costs tens of thousands of tokens a song. The plugin makes no transcription itself.

## Your data

The recording stays on your machine. Claude receives the chord timeline as text and, in precision mode only, the transcribed notes, the melody included. The plugin has no server and collects nothing. It goes online to install the analyzer and, for a link, yt-dlp, to download the analyzer's models, and to fetch the audio of a link you give it. The timeline and any downloaded audio are saved in your own folders.

## Limits and help

Chords are extracted automatically and can be wrong, so check them by ear. The [viewer](https://zeikar.dev/chordotomy/) plays a recording with its chords and lets you correct them. Report a problem at https://github.com/zeikar/chordotomy/issues.
