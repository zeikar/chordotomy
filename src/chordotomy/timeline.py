"""Assemble, encode and load the chord-timeline JSON, the project's public seam (schema v12)."""

from __future__ import annotations

import json
import math
from itertools import groupby
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import numpy as np

from . import __version__, beats, harmony, model
from .chords import (
    CANDIDATES,
    QUALITIES,
    ROOTS,
    beat_basses,
    inversion,
    match,
    no_chord,
    pick_bass,
    resolve_twins,
    segment,
    smooth,
)
from .features import SR, beat_features, load_audio

if TYPE_CHECKING:
    from .stagecache import StageCache

SCHEMA_VERSION = 12
# The engine name of a timeline apply writes; load_base refuses one as a base.
CHORD_READER = "chord-reader"
# Schema 11 lacks only generator.base_engine, which `apply` writes itself.
BASE_SCHEMAS = (11, SCHEMA_VERSION)


class TimelineError(ValueError):
    """A base timeline `apply` or `notes` cannot take; the message names the file."""


def _finite(text: str) -> float:
    # NaN, Infinity and 1e999 (inf) parse, but json.dumps would write them back as invalid JSON.
    value = float(text)
    if not math.isfinite(value):
        raise ValueError(text)
    return value


def _number(value: object) -> bool:
    """An int or float, and not a bool, that a float can hold."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _text(value: object) -> bool:
    return isinstance(value, str)


def _label(value: object) -> bool:
    if not _text(value):
        return False
    root, _, quality = value.partition(":")
    return value == "N" or (root in ROOTS and quality in QUALITIES)


def is_reading(data: object) -> bool:
    """Whether a timeline is an agent's reading, `apply`'s; False for any shape that has no engine,
    as a schema 4 or 5 file has none."""
    try:
        return data["generator"]["engine"]["name"] == CHORD_READER
    except (KeyError, TypeError):
        return False


def load_base(path: Path) -> dict:
    """The analyzer's timeline at `path`, checked for everything `apply` reads from it.

    Raises TimelineError naming the file for anything else; what passes lets `apply` promise
    three distinct candidates in every segment.
    """

    def refuse(reason: str) -> TimelineError:
        return TimelineError(f"{path}: {reason}")

    try:
        data = json.loads(
            path.read_bytes().decode("utf-8"),
            parse_constant=_finite,
            parse_float=_finite,
        )
    except OSError as exc:
        raise refuse(str(exc)) from exc
    except UnicodeDecodeError as exc:
        raise refuse("not UTF-8") from exc
    except (ValueError, RecursionError) as exc:
        raise refuse("not JSON") from exc
    if not isinstance(data, dict):
        raise refuse("not a chordotomy timeline: the JSON is not an object")
    version = data.get("schema_version")
    if type(version) is not int or version not in BASE_SCHEMAS:
        raise refuse(
            f"schema version {version!r}, expected {BASE_SCHEMAS[0]} or {SCHEMA_VERSION}; "
            "run `chordotomy analyze` again"
        )
    generator = data.get("generator")
    engine = generator.get("engine") if isinstance(generator, dict) else None
    if not (
        isinstance(engine, dict) and _text(engine.get("name")) and _text(engine.get("version"))
    ):
        raise refuse("the generator has a missing or invalid engine")
    if is_reading(data):
        raise refuse("a chord-reader timeline; give the analyzer's timeline it was made from")
    source = data.get("source")
    if not isinstance(source, dict):
        raise refuse("no source")
    if not _text(source.get("path")):
        raise refuse("the source has a missing or invalid path")
    if "url" not in source or not (source["url"] is None or _text(source["url"])):
        raise refuse("the source has a missing or invalid url")
    duration = source.get("duration")
    if not _number(duration):
        raise refuse("the source has a missing or invalid duration")
    beats = data.get("beats")
    if not (isinstance(beats, list) and beats and all(_number(t) for t in beats)):
        raise refuse("the beats are not a non-empty list of times")
    if any(b <= a for a, b in zip(beats, beats[1:], strict=False)):
        raise refuse("the beats are not in ascending order")
    if duration <= beats[-1]:
        raise refuse("the source duration is not after the last beat")
    key = data.get("global_key")
    if "global_key" not in data or not (
        key is None
        or (
            isinstance(key, dict)
            and key.get("label") in harmony.KEYS
            and key.get("source") in ("estimated", "given")
        )
    ):
        raise refuse("the global key has a missing or invalid label or source")
    segments = data.get("segments")
    if not isinstance(segments, list) or not segments:
        raise refuse("no segments")
    at = 0
    for number, seg in enumerate(segments, 1):
        start = seg.get("start_beat") if isinstance(seg, dict) else None
        end = seg.get("end_beat") if isinstance(seg, dict) else None
        if (
            not (type(start) is int and type(end) is int)
            or start != at
            or not at < end <= len(beats)
        ):
            raise refuse(f"segment {number} does not follow the one before it within the beats")
        at = end
        labels = seg.get("candidates")
        if not (
            isinstance(labels, list)
            and len(labels) == CANDIDATES
            and all(_label(label) for label in labels)
            and len(set(labels)) == CANDIDATES
        ):
            raise refuse(
                f"segment {number} does not have three distinct candidates of the vocabulary"
            )
    if at != len(beats):
        raise refuse("the segments stop short of the last beat")
    return data


def chord_runs(segments: list[dict]) -> list[list[dict]]:
    """Group consecutive segments with one chord into runs.

    Harmony runs on chord runs, not segments: the key weights and the secondary-dominant
    look-ahead are defined on chords, and a bass change does not end a chord.
    """
    return [list(run) for _, run in groupby(segments, key=lambda s: s["chord"])]


def progression(runs: list[list[dict]]) -> list[tuple[str, int]]:
    """Each run's chord and its length in beats, the input of `harmony.analyze`."""
    return [(run[0]["chord"], run[-1]["end_beat"] - run[0]["start_beat"]) for run in runs]


def given_key(timeline: dict) -> str | None:
    """The key the user fixed, `--key`'s or the viewer's; None when the key is estimated or null."""
    key = timeline["global_key"]
    return key["label"] if key is not None and key["source"] == "given" else None


def run_harmony(segments: list[dict], key: str | None) -> tuple[dict | None, list, list[dict]]:
    """`harmony.analyze` over the segments' chord runs: the key, the regions, and an analysis for
    each segment."""
    runs = chord_runs(segments)
    key_info, regions, run_analyses = harmony.analyze(progression(runs), key)
    analyses = [a for run, a in zip(runs, run_analyses, strict=True) for _ in run]
    return key_info, regions, analyses


def assemble(
    segments: list[dict],
    beat_times: list[float],
    source: dict,
    engine: dict,
    key: str | None,
    base_engine: dict | None = None,
) -> dict:
    """The timeline of `segments`, each a dict with start_beat, end_beat, chord, candidates and
    bass, in the document's field order. key is the given key, or None to estimate it."""
    key_info, regions, analyses = run_harmony(segments, key)
    duration = source["duration"]
    return {
        "schema_version": SCHEMA_VERSION,
        "generator": {
            "name": "chordotomy",
            "version": __version__,
            "engine": engine,
            "base_engine": base_engine,
        },
        "source": source,
        "global_key": key_info,
        "key_regions": regions,
        "beats": beat_times,
        "segments": [
            {
                "start_beat": s["start_beat"],
                "end_beat": s["end_beat"],
                "start_time": beat_times[s["start_beat"]],
                "end_time": (
                    duration if s["end_beat"] == len(beat_times) else beat_times[s["end_beat"]]
                ),
                "chord": s["chord"],
                "candidates": s["candidates"],
                "bass": s["bass"],
                "inversion": inversion(s["chord"], s["bass"]),
                **a,
                # The viewer sets this when the user changes a chord; `candidates` then stays
                # what the analyzer heard.
                "edited": False,
            }
            for s, a in zip(segments, analyses, strict=True)
        ],
    }


def encode(timeline: dict) -> bytes:
    """The timeline file's bytes."""
    # UTF-8 characters, not \u escapes, so a numeral's ø or ° and a non-ASCII path read as
    # themselves in the file, whatever the locale. A path that was not UTF-8 to begin with holds a
    # lone surrogate, which UTF-8 cannot encode; backslashreplace writes it as the JSON escape
    # json.dumps would have.
    return (json.dumps(timeline, indent=2, ensure_ascii=False) + "\n").encode(
        "utf-8", "backslashreplace"
    )


def analyze(
    path: Path,
    key: str | None = None,
    engine: Literal["dsp", "model"] = "dsp",
    *,
    source_url: str | None = None,
    cache: StageCache | None = None,
) -> dict:
    """Analyze an audio file into a chord-timeline dict of plain, JSON-serialisable types.

    engine picks the chord recognizer and the envelope the beats are tracked on: the DSP's
    templates on librosa's onset strength, or the lv-chordia model on Beat This!'s activation,
    whose weights are downloaded on first use. Raises NoBeatsError on audio without beats, and
    EngineError when the model engine cannot run. source_url is the web page the recording came
    from; it is recorded in the timeline as given and never fetched. cache, for evaluation, keeps
    the slow stages (the activation, the beat features and the model's frames) across runs; the
    result is the same with or without it.
    """
    if engine not in ("dsp", "model"):
        raise ValueError(f"unknown engine {engine!r}; expected 'dsp' or 'model'")

    def stage(run, *args, **kwargs):
        return run(*args, **kwargs) if cache is None else cache.run(run, *args, **kwargs)

    y = load_audio(path)
    # Before lv-chordia: audio without beats fails here, at Beat This!'s gate or in the tracker,
    # without loading its nets.
    envelope = stage(beats.activation, y) if engine == "model" else None
    f = stage(beat_features, y, onset_envelope=envelope)
    if engine == "model":
        # The model replaces the per-beat chord states and scores and judges the bass. Its beats
        # come from Beat This!'s activation through the DSP's tracker and octave check; the cut
        # rule, the twin resolution and the harmony are the same rules as the DSP's. The DSP's N
        # gate is not applied: the model labels N itself.
        frame_states, frame_scores, frame_bass = stage(model.recognize, y)
        boundaries = [*f.frames, len(frame_states)]
        states = model.beat_states(frame_states, boundaries)
        scores = model.beat_scores(frame_scores, boundaries)
        head = model.beat_scores(frame_bass.T, boundaries)
        basses, inferred = model.beat_bass(head, states, [pick_bass(c) for c in f.cqt.T])
        recognizer = {"name": model.NAME, "version": model.version()}
    else:
        scores = match(f.treble, f.bass)
        forced = no_chord(f.level, f.onset, f.flatness, f.harmonic)
        states = smooth(scores, forced, np.diff(f.times))
        basses, inferred = beat_basses(states, f.cqt)
        recognizer = {"name": "dsp", "version": __version__}
    segments = resolve_twins(segment(states, scores, basses, inferred))

    duration = round(len(y) / SR, 3)
    # Rounded once, so segment times equal list entries exactly.
    beat_times = [round(float(t), 3) for t in f.times]
    source = {"path": str(path), "duration": duration, "url": source_url}
    return assemble(segments, beat_times, source, recognizer, key)
