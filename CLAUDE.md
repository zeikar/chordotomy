# CLAUDE.md

Project-specific instructions for chordotomy. The global ~/.claude/CLAUDE.md still applies; this only adds project rules.

## Documentation map

- [README.md](README.md): what it does, what it won't do, roadmap, dev commands
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): pipeline, and links to the documents below
- [docs/recognition.md](docs/recognition.md): how the audio becomes beats, chords and a bass, in both engines
- [docs/harmony.md](docs/harmony.md): key, key regions, numerals, roles and functions from the chord runs
- [docs/timeline-json.md](docs/timeline-json.md): the chord-timeline JSON, its fields and schema versions
- [docs/install.md](docs/install.md): installing, the model engine's size, speed, weights and training data
- [docs/viewer.md](docs/viewer.md): using the viewer, and how its editing works
- [docs/evaluation.md](docs/evaluation.md): scoring on real audio and on charted recordings, the current rows, other chord recognizers, the chords an agent reads from a transcription
- [docs/evaluation-history.md](docs/evaluation-history.md): rows of every earlier stage, the sweeps behind the constants
- [docs/decisions.md](docs/decisions.md): design decisions and their reasons
- CLAUDE.md (this file): rules to follow while working

## Rules

The reasons are in [docs/decisions.md](docs/decisions.md).

- **Stay an analyzer.** Staff notation, melody → MIDI, section detection, and model training are out. Changing that takes an explicit decision from the user, not a drive-by feature.
- Chord correction and manual entry (chords the analyzer missed, on an analyzed beat grid) are core features. Don't treat them as polish.
- **No GPL/AGPL dependencies.** Essentia and Chordino are out. Check the license before adding a dependency, including the terms on any pretrained weights.
- **The `model` extra is optional.** The default install, `chordotomy --version` and the DSP path never import torch or lv_chordia. The default suite runs without them, model tests skip without the extra, and the engine runs on the CPU.
- Show chord candidates as a ranked list. Don't show percentages unless a calibrated model produced them.
- **Never call an LLM from the analyzer or the CLI.** An agent's reading of a transcription (precision mode, the `read-chords` skill) enters only as a spans file that `chordotomy apply` validates.
- **A transcription is an input only.** chordotomy installs no transcriber and writes no MIDI; the user brings the MIDI.
- Audio never leaves the machine. No upload service. Precision mode does send the transcribed notes, the melody included, to the model as text, and the skill, the README and docs/decisions.md say so.
- Tests synthesize their audio. Never commit recordings, nor charts typed from chord sites; both stay in the gitignored `work/`.
- The version lives only in `pyproject.toml`; code reads it through `importlib.metadata`. like-surgeon kept a second copy in `__init__.py`, and the two drifted. The exceptions are `plugin/.claude-plugin/plugin.json` and the skills' `uvx` pin, in `plugin/skills/extract-chords/references/get-timeline.md` and `plugin/skills/read-chords/references/commands.md`, which `tests/test_skills.py` holds equal to it, so a release bumps all four. Installs read the plugin from `main`, so push a bump there only when its PyPI release follows at once; until it does, the pin installs nothing.
- **`plugin/` holds only Markdown, JSON and images.** The plugin directory refuses code, build files and a `CLAUDE.md` in it. `tests/test_skills.py` checks that; `claude plugin validate plugin --profile directory` checks some of the rest, but not that.
- Once the chord-timeline JSON has a schema, document it in docs/timeline-json.md and treat changes to it as breaking. The `extract-chords` skill reads it too, so a schema change updates `plugin/skills/extract-chords/` (the version check and field list in its SKILL.md, and the schema check in `references/get-timeline.md`'s `source.url` snippet). `chordotomy apply` writes it as well, so a change also reaches `spans.py` and `timeline.load_base` (`BASE_SCHEMAS`); the `read-chords` skill holds no schema number.
