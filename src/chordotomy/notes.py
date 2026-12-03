"""A transcription MIDI as per-beat text for the agent that reads its chords.

Only note, tempo and track-name events are read; a marker, lyric, text or key-signature event
never reaches the dump, because the dump is what an agent reads and free text in a file could
steer it. A track name picks a label only when it is exactly one of `INSTRUMENTS`, and `drums`
never does: only channel 10 is percussion here, and a track so named may hold pitched notes.
"""

import bisect
import itertools
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import mido

# tsumugi's instrument classes at a700b8c: the labels its transcriptions use.
INSTRUMENTS = frozenset(
    {
        "accordion_family",
        "acoustic_bass",
        "acoustic_guitar",
        "brass",
        "choir",
        "chromatic_percussion",
        "distorted_guitar",
        "drums",
        "electric_bass",
        "electric_guitar_clean",
        "electric_guitar_muted",
        "electric_piano",
        "ethnic",
        "flute_pipe",
        "guitar_harmonics",
        "harmonica",
        "orchestra_hit",
        "orchestral_harp",
        "orchestral_woodwind",
        "organ",
        "percussive_fx",
        "piano",
        "pizzicato_strings",
        "plucked_keyboard",
        "sax",
        "slap_bass",
        "sound_fx",
        "strings",
        "synth_bass",
        "synth_fx",
        "synth_lead",
        "synth_pad",
        "timpani",
        "melody",
        "vocal_harmony",
        "wind_chimes",
    }
)

PITCH_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
DRUM_CHANNEL = 9  # channel 10, as mido counts from 0
DEFAULT_TEMPO = 500000  # microseconds per quarter note, MIDI's default of 120 BPM


class MidiError(Exception):
    pass


@dataclass(frozen=True)
class Note:
    start: float
    end: float
    pitch: int
    velocity: int
    label: str


def read(path: Path, duration: float) -> list[Note]:
    """The pitched notes of a type 0 or 1 MIDI, in seconds, ordered by onset, end, pitch, velocity.

    A note starting after `duration` is refused: the file is probably another recording's.
    """
    try:
        midi = mido.MidiFile(path)
    except Exception as e:  # mido raises whatever the malformed bytes trip over
        reason = f" ({e})" if str(e) else ""
        raise MidiError(f"{path}: not a MIDI file mido can read{reason}") from e
    if midi.type not in (0, 1) or midi.ticks_per_beat <= 0:
        raise MidiError(
            f"{path}: not a type 0 or 1 file in ticks per quarter note, so it has no tempo map "
            "to read; export it again as type 1 with a tempo map"
        )
    seconds = _seconds(midi)

    notes = []
    for index, track in enumerate(midi.tracks):
        found = _track_notes(track)
        channels = {channel for channel, *_ in found}
        name = track.name  # mido scans the track for it each time
        single = name if name in INSTRUMENTS and name != "drums" else f"track {index}"
        for channel, pitch, on, end, velocity in found:
            label = f"track {index} channel {channel + 1}" if len(channels) > 1 else single
            notes.append(Note(seconds(on), seconds(end), pitch, velocity, label))
    if not notes:
        raise MidiError(f"{path}: no pitched note with an end, outside the drums")
    if max(n.start for n in notes) > duration:
        raise MidiError(
            f"{path}: a note starts after the recording's end; is this its transcription?"
        )
    return sorted(notes, key=lambda n: (n.start, n.end, n.pitch, n.velocity))


def _track_notes(track: mido.MidiTrack) -> list[tuple[int, int, int, int, int]]:
    """A track's pitched notes as (channel, pitch, on, end, velocity) in ticks.

    Note-ons and note-offs pair first in, first out per channel and pitch. The sustain pedal (CC
    64, 64 or more is down) is read in event order and only from this track's own events: a
    note-off under a down pedal leaves the note sounding to that channel's next pedal-up, or the
    track's last event; a new note-on of the same pitch ends it at its onset.
    """
    found = []
    held: dict[tuple[int, int], list[tuple[int, int]]] = {}
    sustained: dict[tuple[int, int], list[tuple[int, int]]] = {}
    down: set[int] = set()
    tick = 0
    for tick, msg in _with_ticks(track):
        if msg.type == "control_change" and msg.control == 64 and msg.channel != DRUM_CHANNEL:
            if msg.value >= 64:
                down.add(msg.channel)
                continue
            down.discard(msg.channel)
            for key in [k for k in sustained if k[0] == msg.channel]:
                found += [(*key, on, tick, velocity) for on, velocity in sustained.pop(key)]
        elif msg.type in ("note_on", "note_off") and msg.channel != DRUM_CHANNEL:
            key = (msg.channel, msg.note)
            if msg.type == "note_on" and msg.velocity > 0:
                found += [(*key, on, tick, velocity) for on, velocity in sustained.pop(key, [])]
                held.setdefault(key, []).append((tick, msg.velocity))
            elif held.get(key):
                on, velocity = held[key].pop(0)
                if msg.channel in down:
                    sustained.setdefault(key, []).append((on, velocity))
                else:
                    found.append((*key, on, tick, velocity))
    for key, pending in sustained.items():
        found += [(*key, on, tick, velocity) for on, velocity in pending]
    return found


def _seconds(midi: mido.MidiFile) -> Callable[[int], float]:
    """Ticks to seconds through the tempo events of every track, merged."""
    # A stable sort by tick: of two tempos on one tick the later in the file wins.
    changes = sorted(
        (
            (tick, msg.tempo)
            for track in midi.tracks
            for tick, msg in _with_ticks(track)
            if msg.type == "set_tempo"
        ),
        key=lambda change: change[0],
    )
    if not changes or changes[0][0] > 0:
        changes.insert(0, (0, DEFAULT_TEMPO))
    ticks = [tick for tick, _ in changes]
    starts = [0.0]
    for (a, tempo), (b, _) in itertools.pairwise(changes):
        starts.append(starts[-1] + (b - a) * tempo / 1e6 / midi.ticks_per_beat)

    def seconds(tick: int) -> float:
        i = bisect.bisect_right(ticks, tick) - 1
        return starts[i] + (tick - ticks[i]) * changes[i][1] / 1e6 / midi.ticks_per_beat

    return seconds


def _with_ticks(track: mido.MidiTrack) -> Iterator[tuple[int, mido.Message]]:
    tick = 0
    for msg in track:
        tick += msg.time
        yield tick, msg


def dump(notes: list[Note], beats: list[float], duration: float) -> str:
    """One header per beat, then one `I` line per label with a note starting in it.

    A note belongs to the last beat at or before its onset: the first for a note before the
    grid, the last for one after it. A beat lasts to the next one, the last to `duration`.
    """
    edges = [*beats, duration]

    def locate(t: float) -> tuple[int, float]:
        i = max(0, bisect.bisect_right(beats, t) - 1)
        return i, (t - edges[i]) / (edges[i + 1] - edges[i])

    rows: list[dict[str, list[str]]] = [{} for _ in beats]
    for note in notes:
        i, pos = locate(note.start)
        j, end = locate(note.end)
        name = f"{PITCH_NAMES[note.pitch % 12]}{note.pitch // 12 - 1}"
        text = f"{pos:.2f}:{name}({j + end - i - pos:.1f},{note.velocity})"
        rows[i].setdefault(note.label, []).append(text)

    lines = []
    for i, beat in enumerate(beats):
        lines.append(f"=== beat {i}  {int(beat // 60)}:{beat % 60:05.2f}\n")
        for label in sorted(rows[i]):
            lines.append(f"I {label}  " + "  ".join(rows[i][label]) + "\n")
    return "".join(lines)
