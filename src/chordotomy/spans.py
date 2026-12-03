"""Chord spans on a timeline's beats: a chord-reader's chords made into a timeline.

An agent reads the chords off a transcription MIDI and writes them as spans, one a line,
`start_beat end_beat chord` with the end exclusive and the chord `N` or `<root>:<quality>/<bass>`.
`parse` takes that file as it is and refuses what it cannot take as written; `apply` puts the
spans on the beats of an analyzed timeline and runs the harmony over them.
"""

from __future__ import annotations

from collections import Counter

from . import __version__, harmony, timeline
from .chords import CANDIDATES, DECODED, ROOTS, inversion

ENGINE = timeline.CHORD_READER


class SpansError(ValueError):
    """A spans file line the grammar refuses; `line` is its 1-based number."""

    def __init__(self, line: int, message: str):
        super().__init__(f"line {line}: {message}")
        self.line = line


def _chord(field: str, line: int) -> tuple[str, str | None]:
    if field == "N":
        return "N", None
    label, _, bass = field.partition("/")
    root, _, quality = label.partition(":")
    if root not in ROOTS or quality not in DECODED:
        raise SpansError(line, f"{field[:20]!r} is not a chord of the vocabulary, sharps only")
    if bass not in ROOTS:
        raise SpansError(line, f"{field[:20]!r} needs a bass after '/', a sharp-spelled note")
    return label, bass


def _beat(field: str, line: int) -> int:
    # str.isdigit and int() take unicode digits and signs, and int() raises on thousands of digits;
    # the grammar takes one spelling a beat: plain digits, no leading zero, a bounded length (no
    # file has beats past 10**9, and the last span's end is checked against the beats anyway).
    plain = field.isascii() and field.isdigit() and len(field) <= 9
    if not plain or (len(field) > 1 and field[0] == "0"):
        raise SpansError(line, f"{field[:20]!r} is not a plain non-negative integer beat")
    return int(field)


def parse(text: str, n_beats: int) -> list[tuple[int, int, str, str | None]]:
    """The spans of a file as (start, end, chord, bass), covering beats 0 to n_beats with no gap.

    Raises SpansError, with the line, on anything the grammar does not allow; nothing is repaired.
    """
    lines = text.removesuffix("\n").split("\n")
    spans = []
    expected = 0
    for number, line in enumerate(lines, 1):
        fields = line.split(" ")
        if len(fields) != 3:
            raise SpansError(number, "expected 'start_beat end_beat chord'")
        start, end = _beat(fields[0], number), _beat(fields[1], number)
        if start != expected:
            raise SpansError(
                number,
                f"starts at beat {start}, expected {expected}"
                + (" (the first span starts at 0)" if number == 1 else ""),
            )
        if end <= start:
            raise SpansError(number, f"ends at beat {end}, not after its start {start}")
        chord, bass = _chord(fields[2], number)
        spans.append((start, end, chord, bass))
        expected = end
    if expected != n_beats:
        raise SpansError(len(lines), f"the last span ends at beat {expected}, expected {n_beats}")
    return spans


def _candidates(chord: str, start: int, end: int, base_segments: list[dict]) -> list[str]:
    """The written chord, then the analyzer's reading of the span.

    The analyzer's label for a base segment is its `candidates[0]`: the viewer and chart.align
    change `chord` and keep `candidates`, so `chord` may be a user's correction.
    """
    overlapped = [
        (s, min(end, s["end_beat"]) - max(start, s["start_beat"]))
        for s in base_segments
        if s["start_beat"] < end and s["end_beat"] > start
    ]
    covered = Counter()
    for s, beats in overlapped:
        covered[s["candidates"][0]] += beats
    # most_common is stable, so a tie in beats covered goes to the label seen first.
    ranked = [label for label, _ in covered.most_common()]
    rest = [label for s, _ in overlapped for label in s["candidates"]]
    labels = list(dict.fromkeys([chord, *ranked, *rest]))
    return labels[:CANDIDATES]


def apply(base: dict, spans: list[tuple[int, int, str, str | None]]) -> dict:
    """A timeline of the spans on the base's beats, source and duration.

    The key is estimated from the spans unless the base's was given, which stays. Chords are
    written as read: twins are not respelled, since the reader chose the spelling.
    """
    runs = timeline.chord_runs(
        [{"chord": chord, "start_beat": s, "end_beat": e} for s, e, chord, _ in spans]
    )
    key = base["global_key"]
    given = key["label"] if key is not None and key["source"] == "given" else None
    key_info, regions, run_analyses = harmony.analyze(timeline.progression(runs), given)
    analyses = [a for run, a in zip(runs, run_analyses, strict=True) for _ in run]

    beats = base["beats"]
    duration = base["source"]["duration"]
    return {
        "schema_version": timeline.SCHEMA_VERSION,
        "generator": {
            "name": "chordotomy",
            "version": __version__,
            "engine": {"name": ENGINE, "version": __version__},
            "base_engine": base["generator"]["engine"],
        },
        "source": base["source"],
        "global_key": key_info,
        "key_regions": regions,
        "beats": beats,
        "segments": [
            {
                "start_beat": start,
                "end_beat": end,
                "start_time": beats[start],
                "end_time": duration if end == len(beats) else beats[end],
                "chord": chord,
                "candidates": _candidates(chord, start, end, base["segments"]),
                "bass": bass,
                "inversion": inversion(chord, bass),
                **a,
                "edited": False,
            }
            for (start, end, chord, bass), a in zip(spans, analyses, strict=True)
        ],
    }
