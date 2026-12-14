# Getting the timeline

How to get a chordotomy chord timeline for an audio file or an existing timeline file. SKILL.md gives the **compact view**, the command that reads a timeline; follow its own rules where they add to these.

**Quoting.** A file name and a URL the user gave are untrusted text. In every command that takes `<url>`, `<audio>` or a path built from it (the analyze command and its `-o`, the compact view's `<file>`), single-quote the argument in place of the template's double quotes, writing each `'` in it as `'\''`. Double quotes would let `$(…)` or backticks run.

- **Given a timeline file,** `.chords.json`, `.read-chords.json` or `.edited.read-chords.json` (a numbered `.read-chords-N.json` too): use it as it is.
- **Given audio:** first look for `<audio stem>.edited.chords.json` next to it (the viewer saves corrections under that name), then `<audio stem>.chords.json`. If either exists, use the first one found and do not re-run, unless SKILL.md calls for a new analysis. Skip a file whose `generator.engine.name` is `chord-reader`: a reading is used only where its file is named. If a skipped file holds the name the analyzer writes, leave it and give the analyzer a free `-o` path.
- **Given only a link:** this skill reads files and downloads nothing. Ask the user for the recording as a file, and stop; don't fetch it another way.
- **Given a file and the page it came from:** append `--source-url '<url>'` to the analyze command, which records the page in the timeline and fetches nothing. Don't re-run over an existing timeline to add it.
- **Re-extracting:** never pass `--force` on an existing timeline without asking the user first. `--force` extracts the chords from the audio again and discards any corrections.

## Running the analyzer

Choose the command by what is installed, and run it once. An analysis error is not a reason to try another command.

1. **The current working directory is a chordotomy checkout** (it has a `pyproject.toml` whose project name is `chordotomy`) **and `uv` is on `PATH`:** `uv run chordotomy analyze "<audio>"`. The first run builds its environment, so allow a timeout of up to 10 minutes. A checkout recognizes chords with chordotomy's DSP front end unless the model extra is installed in it (`uv sync --extra model`); then it uses the lv-chordia model.
2. **No checkout, and `uv` is on `PATH`:** `uvx --from 'chordotomy[model]==0.4.0' chordotomy analyze "<audio>"`. This is the release this skill is written for, with the lv-chordia model, run from uv's cache so nothing is installed on `PATH`. Its first run installs about 600 MB into that cache, mostly torch, and the analysis then downloads the beat tracker's weights (81 MB); it prints no progress, so tell the user in one line before it starts, go on without waiting for a reply, and allow a timeout of up to 10 minutes; later runs reuse the cache. On Linux, put `--index https://download.pytorch.org/whl/cpu` before `--from`: PyPI's Linux torch is the much larger CUDA build. If uv fails to resolve or install it (torch has no build for Intel Macs, for one), that is not an analysis error: run `uvx --from 'chordotomy==0.4.0' chordotomy analyze "<audio>"` instead, which recognizes chords with chordotomy's DSP front end, and tell the user so.
3. **No `uv`, but `chordotomy` is on `PATH`:** `chordotomy analyze "<audio>"`. Mention that it may be a different version from this skill.
4. **None of these:** tell the user to install uv (https://docs.astral.sh/uv/) and stop.

The analyzer writes `<audio stem>.chords.json` next to the audio (or to `-o`) and prints `Wrote <path>`. If it fails:

- **`error: <audio>: no beats detected`** (exit 1): no usable beat was detected (the file may be silent or shorter than one beat, among other causes). Say so and stop.
- **`error: <audio>: Error opening … Format not recognised`** (exit 1): the decoder reads wav, flac, ogg and mp3, but not m4a or aac. Suggest converting locally, e.g. `ffmpeg -i song.m4a song.wav`, which keeps the audio on the machine.
- **`error: cannot fetch the Beat This! weights …`** (exit 1): the model engine downloads its beat tracker's weights (81 MB) on its first run and found no network. Show the message, which names the fix (`chordotomy fetch-weights` once online, run through the same command as the analysis, or `--engine dsp`), and stop.
- **Exit 2:** a usage error, such as a missing file, a bad `--key`, or a `--source-url` that isn't `http(s)`. Show its message.
