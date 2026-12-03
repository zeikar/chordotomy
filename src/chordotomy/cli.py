"""Typer CLI for chordotomy."""

from __future__ import annotations

import importlib
import json
import os
import re
import stat
import tempfile
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

import soundfile
import typer

from . import __version__, beats, harmony, model, spans, timeline
from . import evaluate as evaluation
from . import notes as midi_notes
from .features import NoBeatsError
from .stagecache import StageCache


class Dataset(StrEnum):
    TINY_AAM = "tiny-aam"
    GUITARSET = "guitarset"
    LOCAL = "local"


class Engine(StrEnum):
    AUTO = "auto"
    MODEL = "model"
    DSP = "dsp"


app = typer.Typer(no_args_is_help=True, add_completion=False)


def _print_version(value: bool) -> None:
    if value:
        typer.echo(f"chordotomy {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option("--version", callback=_print_version, is_eager=True, help="Show the version."),
    ] = False,
) -> None:
    """Dissect a song's harmony."""


def _parse_key(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        return harmony.parse_key(value)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc


def _parse_source_url(value: str | None) -> str | None:
    if value is None:
        return None
    # urlsplit silently drops tabs and newlines, so whitespace and control characters are
    # refused on the raw value. Anything else, internationalized hosts included, is kept.
    try:
        parts = urlsplit(value)
        host = parts.hostname
        parts.port  # noqa: B018 - raises ValueError on a malformed or out-of-range port
    except ValueError as exc:
        raise typer.BadParameter(f"not an http(s) URL: {value}") from exc
    if (
        parts.scheme not in ("http", "https")
        or not host
        or any(ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value)
    ):
        raise typer.BadParameter(f"not an http(s) URL: {value}")
    return value


def _require_model() -> None:
    if not model.available():
        raise typer.BadParameter(
            "lv-chordia is not installed; install the model extra with `uv sync --extra model`"
        )


def _resolve_engine(value: Engine) -> Engine:
    # available() only looks for lv_chordia, so deciding never imports torch.
    if value is Engine.AUTO:
        return Engine.MODEL if model.available() else Engine.DSP
    if value is Engine.MODEL:
        _require_model()
    return value


EngineOption = Annotated[
    Engine,
    typer.Option(
        "--engine",
        callback=_resolve_engine,
        help="auto: lv-chordia when installed, else the DSP.",
    ),
]


def _announce(engine: Engine) -> None:
    # The model takes seconds to minutes, most of it before any output.
    if engine is Engine.MODEL:
        typer.echo(f"engine: {model.NAME} {model.version()}", err=True)
        # The first run also waits on a download, which would otherwise pass for a hang.
        if not beats.verified():
            typer.echo(
                f"The Beat This! weights (81 MB) are downloaded once, to "
                f"{beats.checkpoint_path()}; `chordotomy fetch-weights` does it ahead of time.",
                err=True,
            )


def _fail(message: str) -> typer.Exit:
    typer.echo(f"error: {message}", err=True)
    return typer.Exit(1)


def _exists(output: Path) -> typer.Exit:
    return _fail(f"{output} exists; pass --force to overwrite")


def _replace(output: Path, data: bytes) -> None:
    # The replacement keeps the existing output's mode, else the mode a plain open would give, as
    # the non-force path. mkstemp creates it 0600, so it stays private until the final chmod.
    if output.exists():
        mode = stat.S_IMODE(output.stat().st_mode)
    else:
        umask = os.umask(0)
        os.umask(umask)
        mode = 0o666 & ~umask
    fd, tmp = tempfile.mkstemp(dir=output.parent, prefix=f".{output.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(tmp, mode)
        os.replace(tmp, output)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _encode(result: dict) -> bytes:
    # UTF-8 characters, not \u escapes, so a numeral's ø or ° and a non-ASCII path read as
    # themselves in the file, whatever the locale. A path that was not UTF-8 to begin with holds a
    # lone surrogate, which UTF-8 cannot encode; backslashreplace writes it as the JSON escape
    # json.dumps would have. Encoded before anything is opened, so a failure leaves no empty file.
    return (json.dumps(result, indent=2, ensure_ascii=False) + "\n").encode(
        "utf-8", "backslashreplace"
    )


def _write(output: Path, data: bytes, force: bool, exists: Callable[[Path], typer.Exit]) -> None:
    """Write `data` to `output`; `exists` words the error for something already there.

    A command's early check of the output is a fast fail; the write must hold up if the output
    appears or becomes a link while the command runs. Exclusive creation refuses anything already
    there, and `notes` and `apply` rely on it alone. --force writes a temp file and swaps it in, so
    the write never follows a symlink or hard link to the recording.
    """
    try:
        if force:
            _replace(output, data)
        else:
            with output.open("xb") as f:
                f.write(data)
    except FileExistsError as exc:
        raise exists(output) from exc
    except (OSError, ValueError) as exc:
        # ValueError: a name from a timeline's source path that no file can have.
        raise _fail(f"{output}: {exc}") from exc


@app.command()
def analyze(
    audio: Annotated[
        Path,
        typer.Argument(exists=True, dir_okay=False, readable=True, help="Audio file (mp3, wav)."),
    ],
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Timeline JSON path (default: AUDIO.chords.json)."),
    ] = None,
    force: Annotated[
        bool, typer.Option("--force", help="Overwrite an existing output file.")
    ] = False,
    key: Annotated[
        str | None,
        typer.Option(
            "--key",
            callback=_parse_key,
            help=(
                "Key as <root>:maj or <root>:min, e.g. A:min or Bb:maj; "
                "overrides the estimated key (candidates are still ranked)."
            ),
        ),
    ] = None,
    source_url: Annotated[
        str | None,
        typer.Option(
            "--source-url",
            callback=_parse_source_url,
            help=(
                "Web page the recording came from, e.g. a YouTube link; "
                "stored in the JSON, never downloaded."
            ),
        ),
    ] = None,
    engine: EngineOption = Engine.AUTO,
) -> None:
    """Analyze AUDIO into a beat-aligned chord-timeline JSON."""
    if output is None:
        output = audio.with_suffix(".chords.json")
    # samefile compares device and inode, so symlinks and hard links to the input are both
    # caught; --force must not truncate the recording into JSON.
    if output.exists() and output.samefile(audio):
        raise _fail(f"{output} is the input file; choose a different --output")
    if output.exists() and not force:
        raise _exists(output)

    try:
        _announce(engine)
        result = timeline.analyze(audio, key=key, engine=engine.value, source_url=source_url)
    except (soundfile.LibsndfileError, NoBeatsError) as exc:
        raise _fail(f"{audio}: {exc}") from exc
    except model.EngineError as exc:
        raise _fail(str(exc)) from exc

    _write(output, _encode(result), force, _exists)
    typer.echo(f"Wrote {output}")


def _choose_another(output: Path) -> typer.Exit:
    return _fail(f"{output} exists; choose another -o path")


# readable=False: Typer would report an unreadable file as a usage error (exit 2), before the
# commands can name it and, for `notes`, before the timeline is checked.
@app.command("notes")
def notes_command(
    midi: Annotated[
        Path,
        typer.Argument(metavar="MIDI", readable=False, help="The recording's transcription."),
    ],
    timeline_path: Annotated[
        Path,
        typer.Argument(
            metavar="TIMELINE", readable=False, help="The analyzer's timeline of the recording."
        ),
    ],
    output: Annotated[
        Path, typer.Option("--output", "-o", readable=False, help="Text file to write.")
    ],
) -> None:
    """Write MIDI's notes on TIMELINE's beats as text; it transcribes nothing."""
    try:
        base = timeline.load_base(timeline_path)
        found = midi_notes.read(midi, base["source"]["duration"])
    except (timeline.TimelineError, midi_notes.MidiError) as exc:
        raise _fail(str(exc)) from exc
    text = midi_notes.dump(found, base["beats"], base["source"]["duration"])
    data = text.encode("utf-8")
    labels = ", ".join(sorted({n.label for n in found}))
    _write(output, data, False, _choose_another)
    lines = text.count("\n")
    typer.echo(
        f"Wrote {output}: {len(base['beats'])} beats, {lines} lines, {len(data) / 1000:.1f} kB; "
        f"instruments: {labels}"
    )


def _read_chords_name(base: dict, timeline_path: Path) -> str:
    # The stem the viewer's save takes (Edit.saveName): the source path's basename without its
    # extension, else the timeline's own file name without .chords.json.
    name = re.split(r"[\\/]", base["source"]["path"])[-1]
    dot = name.rfind(".")
    stem = name[:dot] if dot > 0 else name
    if not stem:
        stem = re.sub(r"(\.edited)?\.chords\.json$", "", timeline_path.name, flags=re.I)
        stem = re.sub(r"\.json$", "", stem, flags=re.I)
    return f"{stem}.read-chords.json"


@app.command()
def apply(
    spans_path: Annotated[
        Path, typer.Argument(metavar="SPANS", readable=False, help="The chord spans file.")
    ],
    timeline_path: Annotated[
        Path,
        typer.Argument(
            metavar="TIMELINE", readable=False, help="The analyzer's timeline whose beats they use."
        ),
    ],
    output: Annotated[
        Path | None,
        typer.Option(
            "--output",
            "-o",
            readable=False,
            help="Timeline JSON path (default: STEM.read-chords.json).",
        ),
    ] = None,
) -> None:
    """Put SPANS on TIMELINE's beats as a chord-reader timeline; reads no audio, calls no model."""
    if output is not None and output.name.lower().endswith(".chords.json"):
        # analyze and the viewer's save use that ending, and extract-chords and evaluate pick files
        # up by it, so a reading there would be taken for an analysis or a reviewed reference.
        raise _fail(
            f"{output.name}: a reading's name must not end in .chords.json, which analyze and "
            "the viewer use; end it in .read-chords.json"
        )
    try:
        base = timeline.load_base(timeline_path)
    except timeline.TimelineError as exc:
        raise _fail(str(exc)) from exc
    if output is None:
        output = timeline_path.with_name(_read_chords_name(base, timeline_path))
    try:
        # Bytes decoded here, not read_text, which would turn a lone CR into a newline; CRLF is a
        # line ending, as an editor on Windows writes it, and nothing else is repaired.
        text = spans_path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    except OSError as exc:
        raise _fail(f"{spans_path}: {exc}") from exc
    except UnicodeDecodeError as exc:
        raise _fail(f"{spans_path}: not UTF-8") from exc
    try:
        result = spans.apply(base, spans.parse(text, len(base["beats"])))
    except spans.SpansError as exc:
        raise _fail(f"{spans_path}: {exc}") from exc
    _write(output, _encode(result), False, _choose_another)
    typer.echo(f"Wrote {output}")


@app.command()
def evaluate(
    dataset: Annotated[Dataset, typer.Argument(help="Dataset to score against.")],
    directory: Annotated[
        Path | None,
        typer.Argument(
            help="For local: the folder of recordings, each with a <name>.chart.txt beside it.",
            exists=True,
            file_okay=False,
        ),
    ] = None,
    limit: Annotated[
        int | None, typer.Option("--limit", min=1, help="Score only the first N tracks.")
    ] = None,
    engine: EngineOption = Engine.AUTO,
    cache: Annotated[
        bool,
        typer.Option(
            "--cache",
            help=(
                "Keep the slow stages (beat activation, beat features, model frames) next to the "
                "datasets and reuse them while their code and inputs are unchanged."
            ),
        ),
    ] = False,
) -> None:
    """Score the analyzer on a public dataset (downloaded on first use) or on charted recordings."""
    if (dataset is Dataset.LOCAL) != (directory is not None):
        raise typer.BadParameter(
            "give a folder for local, and only for local", param_hint="'DIRECTORY'"
        )
    # Check the extra before anything can download.
    for name in ("mir_eval", "pooch"):
        try:
            importlib.import_module(name)
        except ModuleNotFoundError as exc:
            if exc.name != name:
                raise
            raise _fail("the evaluation needs the eval extra: uv sync --extra eval") from exc

    try:
        _announce(engine)
        stages = StageCache(evaluation.cache_dir() / "stages") if cache else None
        evaluation.run(dataset.value, limit, engine.value, stages, directory)
    except evaluation.DatasetError as exc:
        raise _fail(f"{dataset.value}: {exc}") from exc
    except model.EngineError as exc:
        raise _fail(str(exc)) from exc


@app.command(
    "fetch-weights",
    help=(
        "Download and verify the model engine's Beat This! weights (81 MB) "
        "ahead of the first analysis."
    ),
)
def fetch_weights() -> None:
    _require_model()
    cached = beats.verified()
    try:
        path = beats.fetch()
    except model.EngineError as exc:
        raise _fail(str(exc)) from exc
    typer.echo(f"{'Already there and verified' if cached else 'Downloaded (81 MB)'}: {path}")
