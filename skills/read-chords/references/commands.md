# Commands for read-chords

SKILL.md gives the **plugin root**, or says there is none. Every command here runs through the chordotomy chosen below.

**Quoting.** A file name the user gave is untrusted text. Every argument that is or is built from a path the user gave (the MIDI, the audio, the timeline, `-o`, the temporary files) goes in single quotes, with each `'` in it written as `'\''`. Never use double quotes: they would let `$(…)` or backticks run. The templates below show `'<…>'` for that. Every path given to `notes`, `apply` or the copy is absolute, since a path starting with `-` is read as an option even when quoted. `analyze` is the exception below.

## Choose the command

Choose once, and use it for `analyze`, `notes` and `apply`. `uv` must be on `PATH` for the first three. Take the first that applies:

1. **There is a plugin root:** `uv run --project '<plugin root>' chordotomy`.
2. **A checkout:** `uv run --project '<checkout>' chordotomy`, where the checkout is the current working directory or the directory two levels above this skill's own directory, whichever has a `pyproject.toml` whose project name is `chordotomy`.
3. **`uv` only:** `uvx --from 'chordotomy[model]==0.3.1' chordotomy`. On Linux put `--index https://download.pytorch.org/whl/cpu` before `--from`: PyPI's Linux torch is the much larger CUDA build. The first command run with this pin, whichever it is, installs about 600 MB, so tell the user in one line, go on without waiting, and allow up to 10 minutes. If uv cannot install it, use `uvx --from 'chordotomy==0.3.1' chordotomy` from then on, and tell the user; that is not a run error.
4. **`chordotomy` is on `PATH`:** `chordotomy`.
5. **None:** tell the user to install uv (https://docs.astral.sh/uv/) and stop.

## Check it has precision mode

Run this before anything else, with no exceptions, and with `<chordotomy>` the command chosen. The first `uv run` builds its environment, so allow a timeout of up to 10 minutes.

```bash
<chordotomy> notes --help
```

On the `uvx` branch use the bare pin, so it installs no torch: `uvx --from 'chordotomy==0.3.1' chordotomy notes --help`.

If it fails with `No such command 'notes'.`, the chordotomy it would run predates precision mode. Tell the user that precision mode runs from the Claude Code plugin or a checkout until a release carries it, and stop: no analysis, no reader. Any other failure is shown to the user, and the run stops.

## The MIDI

The MIDI is the one the user names. The transcription is theirs to make: chordotomy installs and runs no transcriber. It reads a type 0 or type 1 MIDI file in ticks per quarter note. [pianoize](https://github.com/zeikar/pianoize) is one way: `pianoize setup` once, then `pianoize prepare song.mp3 -o DIR`, and `DIR/transcription.mid` is the file, tsumugi's own.

## The base timeline

The MIDI must have been transcribed from the very audio file the base analyzed, untrimmed. Nothing can check that. A mismatch, such as another take or an edit, puts another recording's chords on this one's beats. Never pair them by a file's name or folder.

- The user names a `.chords.json`: that is the base.
- The user names the recording: its base is `<audio stem>.edited.chords.json` beside it when that exists (the viewer saves corrections under that name, a key included), else `<audio stem>.chords.json`. Skip a file whose `generator.engine.name` is `chord-reader`: a reading is never a base, so leave it in place, and if it holds the name `analyze` would write, give `analyze` a free `-o` path. If `notes` refuses an edited file as an older schema, tell the user to open and save it in the viewer, which keeps its key, and use the `.chords.json` only if they say so. When neither exists, make it from the recording's folder with `<chordotomy> analyze './<file name>'`, with a timeout of up to 10 minutes: the path is recorded in the timeline, which may be shared, and an absolute one would carry the home directory. It prints `Wrote <path>`. If it fails, show the error and stop.
- Only a MIDI was given: ask which timeline or recording it was transcribed from, and wait.

**The engine.** The reading was measured on beats from the model engine. Before making a base, tell the user which engine its beats will come from. The plugin root and a checkout have the DSP engine unless `uv sync --extra model` was run there, and then the lv-chordia model. The `uvx` branch has the model. `chordotomy` on `PATH` may have either, and may be a different version from this skill. A base the user names keeps the engine it has.

## The scratch directory and the destination

Make one scratch directory and use it for everything:

```bash
mktemp -d
```

It prints its path, `<scratch>`. Copy the base to `'<scratch>/base.json'`, and make `'<scratch>/reader'`, where the reader's files go. Give the copy to both `notes` and `apply`, so a base regenerated while the reader works cannot move the chords to another beat grid.

The destination goes beside the ORIGINAL base: `<stem>.read-chords.json` when that is free, else the first free `<stem>.read-chords-N.json` (N from 2). `<stem>` is the base's file name without `.edited.chords.json`, `.chords.json` or `.json`, whichever it ends with. Always pass it as `-o`: `apply` only creates files and refuses to replace one.

## The notes

```bash
<chordotomy> notes '<midi>' '<scratch>/base.json' -o '<scratch>/reader/notes.txt'
```

It prints one line, for example:

```
Wrote <scratch>/reader/notes.txt: 189 beats, 516 lines, 17.2 kB; instruments: acoustic_guitar, brass, electric_bass, sax
```

The beat count, the line count and the kB are what SKILL.md uses. A failure prints `error: …` and exits 1: show it and stop.

## Apply the spans

```bash
<chordotomy> apply '<spans>' '<scratch>/base.json' -o '<destination>'
```

It prints `Wrote <destination>`. A spans file it refuses prints:

```
error: <spans>: line 1: expected 'start_beat end_beat chord'
```

The shape is `error: <spans>: line N: <reason>`. Any other `error: …` has no `line N:`.
