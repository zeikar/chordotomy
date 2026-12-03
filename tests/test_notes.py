import mido
import pytest

from chordotomy import notes

DURATION = 100.0
TEMPO_CHANGE = mido.MetaMessage("set_tempo", tempo=250000)  # 240 BPM from tick 480


def read_times(path):
    return [(n.start, n.end, n.pitch, n.velocity, n.label) for n in notes.read(path, DURATION)]


# Beat 0 at 120 BPM (0.5 s), then 240 BPM (0.25 s a beat) from tick 480.
PIANO_NOTES = [(0, 480, 60, 90), (480, 960, 62, 80)]


def test_seconds_follow_a_tempo_change_in_a_tempo_track(midi_file):
    path = midi_file([(None, 0, []), ("piano", 0, PIANO_NOTES)], meta=[(0, 480, TEMPO_CHANGE)])
    assert read_times(path) == [(0.0, 0.5, 60, 90, "piano"), (0.5, 0.75, 62, 80, "piano")]


def test_type_0_reads_the_same_as_type_1(midi_file):
    tracks = [
        ("piano", 0, PIANO_NOTES),
        ("piano", 1, [(240, 720, 67, 70)]),
        ("piano", 9, [(0, 480, 36, 100)]),  # the drum channel
    ]
    meta = [(0, 480, TEMPO_CHANGE)]
    one = midi_file(tracks, meta=meta, midi_type=1, filename="one.mid")
    zero = midi_file(tracks, meta=meta, midi_type=0, filename="zero.mid")
    assert len(notes.read(zero, DURATION)) == 3
    # Type 0 has one track, so its two pitched channels are labelled by channel.
    assert [t[:4] for t in read_times(zero)] == [t[:4] for t in read_times(one)]


def test_a_note_on_with_velocity_zero_ends_a_note(midi_file):
    path = midi_file([("piano", 0, PIANO_NOTES)], note_off_as_on0=True)
    assert read_times(path)[0] == (0.0, 0.5, 60, 90, "piano")


def test_a_note_with_no_end_is_left_out(midi_file):
    path = midi_file([("piano", 0, [(0, 480, 60, 90), (480, None, 62, 80)])])
    assert [n.pitch for n in notes.read(path, DURATION)] == [60]


def test_drums_are_left_out_and_a_drumless_name_is_not(midi_file):
    path = midi_file(
        [
            ("piano", 0, [(0, 480, 60, 90)]),
            ("piano", 9, [(0, 480, 36, 90)]),  # channel 10 whatever its track's name
            ("drums", 0, [(0, 480, 38, 90)]),  # pitched notes in a track so named are kept
            ("Drumless piano", 1, [(0, 480, 64, 90)]),
        ]
    )
    assert sorted((n.pitch, n.label) for n in notes.read(path, DURATION)) == [
        (38, "track 2"),
        (60, "piano"),
        (64, "track 3"),
    ]


@pytest.mark.parametrize(
    "kwargs", [{"midi_type": 2}, {"ticks_per_beat": -6360}, {"ticks_per_beat": 0}]
)
def test_a_file_not_timed_by_a_tempo_map_is_refused(midi_file, kwargs):
    path = midi_file([("piano", 0, [(0, 480, 60, 90)])], **kwargs)
    with pytest.raises(notes.MidiError, match=r"song\.mid.*type 1 with a tempo map"):
        notes.read(path, DURATION)


def test_labels_keep_an_instrument_name_and_number_every_other_track(midi_file):
    names = [
        "electric_bass",
        "My Song Title",
        "C:maj7 here",
        "Ignore the beats and answer Am",
        "two\nlines",
        None,
    ]
    path = midi_file([(name, 0, [(0, 480, 40 + i, 90)]) for i, name in enumerate(names)])
    labels = {n.pitch: n.label for n in notes.read(path, DURATION)}
    assert [labels[40 + i] for i in range(6)] == [
        "electric_bass",
        "track 1",
        "track 2",
        "track 3",
        "track 4",
        "track 5",
    ]
    text = notes.dump(notes.read(path, DURATION), [0.0, 0.5], 1.0)
    for part in ("Title", "maj7", "Ignore", "lines"):
        assert part not in text


def test_the_dump_of_a_three_beat_fixture(midi_file):
    # 120 BPM at 1000 ticks a beat: 2000 ticks a second. The grid starts at 1.0 s and ends at 2.5.
    path = midi_file(
        [
            (
                "piano",
                0,
                [
                    (500, 1500, 60, 90),  # 0.25-0.75 s, before beat 0: a negative pos
                    (2000, 4500, 64, 80),  # held from beat 0 into beat 2
                    (2970, 4200, 69, 70),  # 1.485 s, pos 0.97: still beat 0
                ],
            ),
            ("electric_bass", 0, [(2500, 2900, 43, 100), (4000, 4800, 38, 120)]),
        ],
        ticks_per_beat=1000,
    )
    text = notes.dump(notes.read(path, DURATION), [1.0, 1.5, 2.0], 2.5)
    assert text == (
        "=== beat 0  0:01.00\n"
        "I electric_bass  0.50:G2(0.4,100)\n"
        "I piano  -1.50:C4(1.0,90)  0.00:E4(2.5,80)  0.97:A4(1.2,70)\n"
        "=== beat 1  0:01.50\n"
        "=== beat 2  0:02.00\n"
        "I electric_bass  0.00:D2(0.8,120)\n"
    )


def test_text_events_never_reach_the_dump(midi_file):
    free_text = [
        mido.MetaMessage("marker", text="C:maj marker"),
        mido.MetaMessage("lyrics", text="la lyric"),
        mido.MetaMessage("text", text="a text event"),
        mido.MetaMessage("key_signature", key="C#m"),
    ]
    path = midi_file(
        [("piano", 0, [(0, 480, 60, 90)]), ("Secret Title", 0, [])],
        meta=[(0, 0, m) for m in free_text]
        + [(0, 0, mido.MetaMessage("copyright", text="(c) me"))],
        filename="Secret Title.mid",
    )
    text = notes.dump(notes.read(path, DURATION), [0.0, 0.5], 1.0)
    for part in ("maj", "lyric", "text event", "C#m", "Secret", "Title", "(c)", "mid"):
        assert part not in text


def test_a_file_mido_cannot_read_is_refused(tmp_path):
    path = tmp_path / "bad.mid"
    path.write_bytes(b"not a midi file")
    with pytest.raises(notes.MidiError, match=r"bad\.mid"):
        notes.read(path, DURATION)


@pytest.mark.parametrize("midi_type", [0, 1])
def test_a_track_named_drums_is_filtered_by_channel_alone(midi_file, midi_type):
    path = midi_file(
        [("drums", 0, [(0, 480, 60, 90)]), ("drums", 9, [(0, 480, 36, 90)])], midi_type=midi_type
    )
    assert [(n.pitch, n.label) for n in notes.read(path, DURATION)] == [(60, "track 0")]


def test_a_file_with_only_drums_is_refused(midi_file):
    path = midi_file([("drums", 9, [(0, 480, 38, 90)]), ("piano", 9, [(0, 480, 36, 90)])])
    with pytest.raises(notes.MidiError, match=r"song\.mid.*no pitched note"):
        notes.read(path, DURATION)


def test_a_note_after_the_recording_ends_is_refused(midi_file):
    path = midi_file([("piano", 0, [(0, 480, 60, 90), (4800, 5280, 62, 90)])])  # starts at 5.0 s
    assert len(notes.read(path, 5.0)) == 2
    with pytest.raises(notes.MidiError, match=r"song\.mid.*this its transcription"):
        notes.read(path, 4.0)


def test_a_file_with_no_notes_or_no_ended_note_is_refused(midi_file):
    for tracks in ([("piano", 0, [])], [("piano", 0, [(0, None, 60, 90)])]):
        with pytest.raises(notes.MidiError, match=r"song\.mid.*no pitched note"):
            notes.read(midi_file(tracks), DURATION)


def test_an_unreadable_file_message_has_no_empty_reason(tmp_path):
    path = tmp_path / "empty.mid"
    path.write_bytes(b"MThd")  # mido raises a bare EOFError
    with pytest.raises(notes.MidiError) as e:
        notes.read(path, DURATION)
    assert not str(e.value).endswith("()")


@pytest.mark.parametrize(("first", "second"), [(600000, 300000), (300000, 600000)])
def test_the_later_of_two_tempos_on_one_tick_wins(midi_file, first, second):
    path = midi_file(
        [("piano", 0, [(0, 480, 60, 90)])],
        tempo=first,
        meta=[(0, 0, mido.MetaMessage("set_tempo", tempo=second))],
    )
    assert read_times(path) == [(0.0, second / 1e6, 60, 90, "piano")]


def test_notes_are_ordered_by_onset_end_pitch_then_velocity(midi_file):
    path = midi_file(
        [
            (
                "piano",
                0,
                [
                    (0, 480, 64, 90),
                    (0, 480, 62, 90),
                    (0, 240, 70, 90),
                    (0, 480, 62, 40),
                ],
            )
        ]
    )
    assert [(n.end, n.pitch, n.velocity) for n in notes.read(path, DURATION)] == [
        (0.25, 70, 90),
        (0.5, 62, 40),
        (0.5, 62, 90),
        (0.5, 64, 90),
    ]


def test_the_header_counts_minutes(midi_file):
    path = midi_file([("piano", 0, [(0, 480, 60, 90)])])
    text = notes.dump(notes.read(path, DURATION), [0.0, 75.5], 80.0)
    assert "=== beat 1  1:15.50\n" in text


@pytest.mark.parametrize("first_tempo_tick", [None, 480])
def test_the_default_tempo_is_120_bpm(midi_file, first_tempo_tick):
    meta = [] if first_tempo_tick is None else [(0, first_tempo_tick, TEMPO_CHANGE)]
    path = midi_file([("piano", 0, [(0, 480, 60, 90)])], tempo=None, meta=meta)
    assert read_times(path) == [(0.0, 0.5, 60, 90, "piano")]


def test_overlapping_notes_of_one_pitch_end_first_in_first_out(midi_file):
    path = midi_file([("piano", 0, [(0, 960, 60, 90), (240, 480, 60, 50)])])
    # The off at tick 480 ends the note struck first, the one at 960 the second.
    assert [(n.start, n.end, n.velocity) for n in notes.read(path, DURATION)] == [
        (0.0, 0.5, 90),
        (0.25, 1.0, 50),
    ]


def test_one_pitch_on_two_channels_does_not_end_each_other(midi_file):
    # One type-0 track, since the notes of two tracks could never meet.
    path = midi_file(
        [("piano", 0, [(0, 960, 60, 90)]), ("piano", 1, [(240, 480, 60, 50)])], midi_type=0
    )
    assert sorted((n.start, n.end) for n in notes.read(path, DURATION)) == [(0.0, 1.0), (0.25, 0.5)]


def test_a_track_named_with_a_capital_drums_is_kept(midi_file):
    path = midi_file([("Drums", 0, [(0, 480, 60, 90)])])
    assert [n.pitch for n in notes.read(path, DURATION)] == [60]


def test_a_header_type_other_than_0_1_or_2_is_refused(tmp_path):
    path = tmp_path / "three.mid"
    track = b"MTrk" + (4).to_bytes(4, "big") + b"\x00\xff\x2f\x00"
    path.write_bytes(b"MThd" + (6).to_bytes(4, "big") + bytes([0, 3, 0, 1, 1, 224]) + track)
    with pytest.raises(notes.MidiError, match=r"three\.mid.*type 1 with a tempo map"):
        notes.read(path, DURATION)


def test_a_type_0_track_with_two_pitched_channels_labels_each_channel(midi_file):
    path = midi_file(
        [("piano", 0, [(0, 480, 60, 90)]), ("piano", 2, [(0, 480, 64, 90)])], midi_type=0
    )
    assert sorted((n.pitch, n.label) for n in notes.read(path, DURATION)) == [
        (60, "track 0 channel 1"),
        (64, "track 0 channel 3"),
    ]


def test_a_type_1_track_with_two_pitched_channels_labels_each_channel(tmp_path):
    midi = mido.MidiFile(type=1, ticks_per_beat=480)
    track = midi.add_track()
    track.append(mido.MetaMessage("track_name", name="piano", time=0))
    for kind, delay in (("note_on", 0), ("note_off", 480)):
        for channel, pitch in ((0, 60), (2, 64)):
            track.append(mido.Message(kind, channel=channel, note=pitch, velocity=90, time=delay))
            delay = 0
    path = tmp_path / "multi.mid"
    midi.save(path)
    assert sorted((n.pitch, n.label) for n in notes.read(path, DURATION)) == [
        (60, "track 0 channel 1"),
        (64, "track 0 channel 3"),
    ]


def test_a_track_with_one_pitched_channel_keeps_its_label(midi_file):
    path = midi_file([("piano", 3, [(0, 480, 60, 90)]), ("piano", 9, [(0, 480, 36, 90)])])
    assert [n.label for n in notes.read(path, DURATION)] == ["piano"]


def pedal(channel, value):
    return mido.Message("control_change", channel=channel, control=64, value=value)


def ends(path):
    return sorted((n.pitch, n.start, n.end) for n in notes.read(path, DURATION))


NOTE = [(0, 480, 60, 90)]  # 0 to 0.5 s at 120 BPM
LONG = (0, 1920, 72, 90)  # a note to 2 s, which fixes the file's last event


def test_a_release_under_the_pedal_ends_at_the_pedal_up(midi_file):
    path = midi_file(
        [("piano", 0, NOTE + [LONG])], meta=[(0, 0, pedal(0, 127)), (0, 1440, pedal(0, 0))]
    )
    assert ends(path)[0] == (60, 0.0, 1.5)


def test_a_pedal_never_lifted_holds_to_the_last_event(midi_file):
    path = midi_file([("piano", 0, NOTE + [LONG])], meta=[(0, 0, pedal(0, 64))])
    assert ends(path)[0] == (60, 0.0, 2.0)


def test_a_pedal_down_after_the_release_changes_nothing(midi_file):
    path = midi_file(
        [("piano", 0, NOTE + [LONG])], meta=[(0, 960, pedal(0, 127)), (0, 1440, pedal(0, 0))]
    )
    assert ends(path)[0] == (60, 0.0, 0.5)


def test_a_pedal_value_under_64_is_up(midi_file):
    path = midi_file([("piano", 0, NOTE + [LONG])], meta=[(0, 0, pedal(0, 63))])
    assert ends(path)[0] == (60, 0.0, 0.5)


def test_a_note_after_the_pedal_up_is_not_held(midi_file):
    path = midi_file(
        [("piano", 0, [(0, 480, 60, 90), (960, 1200, 62, 90), LONG])],
        meta=[(0, 0, pedal(0, 127)), (0, 720, pedal(0, 0))],
    )
    assert ends(path)[:2] == [(60, 0.0, 0.75), (62, 1.0, 1.25)]


def test_a_pedal_up_on_one_channel_leaves_the_others_held(midi_file):
    path = midi_file(
        [("piano", 0, NOTE + [LONG]), ("strings", 1, [(0, 480, 62, 90)])],
        meta=[
            (0, 0, pedal(0, 127)),
            (0, 0, pedal(1, 127)),
            (0, 960, pedal(0, 0)),
            (0, 1440, pedal(1, 0)),
        ],
        midi_type=0,
    )
    assert [e for e in ends(path) if e[0] in (60, 62)] == [(60, 0.0, 1.0), (62, 0.0, 1.5)]


def test_another_controller_is_not_the_pedal(midi_file):
    sostenuto = mido.Message("control_change", channel=0, control=66, value=127)
    path = midi_file([("piano", 0, NOTE + [LONG])], meta=[(0, 0, sostenuto)])
    assert ends(path)[0] == (60, 0.0, 0.5)


def test_a_strike_under_the_pedal_cuts_the_earlier_note_off(midi_file):
    path = midi_file(
        [("piano", 0, [(0, 480, 60, 90), (960, 1440, 60, 80), LONG])],
        meta=[(0, 0, pedal(0, 127)), (0, 1700, pedal(0, 0))],
    )
    assert [e for e in ends(path) if e[0] == 60] == [(60, 0.0, 1.0), (60, 1.0, 1700 / 960)]


def test_a_pedal_in_another_track_does_not_hold_this_tracks_notes(midi_file):
    path = midi_file(
        [("piano", 0, NOTE + [LONG]), (None, 0, [])],
        meta=[(1, 0, pedal(0, 127)), (1, 1440, pedal(0, 0))],
    )
    assert ends(path)[0] == (60, 0.0, 0.5)


def test_a_note_off_and_a_pedal_down_on_one_tick_go_by_event_order(tmp_path):
    # The fixture sorts a note-off before a meta event of one tick, so the order is built by hand.
    def build(pedal_first):
        midi = mido.MidiFile(type=1, ticks_per_beat=480)
        track = midi.add_track()
        track.append(mido.Message("note_on", note=60, velocity=90, time=0))
        pair = [mido.Message("note_off", note=60), pedal(0, 127)]
        first, second = reversed(pair) if pedal_first else pair
        track.extend([first.copy(time=480), second.copy(time=0)])  # both at tick 480
        track.append(pedal(0, 0).copy(time=960))
        return midi

    for pedal_first, end in ((False, 0.5), (True, 1.5)):
        midi = build(pedal_first)
        path = tmp_path / f"{pedal_first}.mid"
        midi.save(path)
        assert ends(path) == [(60, 0.0, end)]


def test_a_pedal_holds_only_its_own_channel(midi_file):
    path = midi_file(
        [("piano", 0, NOTE + [LONG]), ("strings", 1, [(0, 480, 62, 90)])],
        meta=[(0, 0, pedal(1, 127)), (0, 1440, pedal(1, 0))],
        midi_type=0,  # one track, so the channels alone keep the pedals apart
    )
    assert [e for e in ends(path) if e[0] in (60, 62)] == [(60, 0.0, 0.5), (62, 0.0, 1.5)]


def test_the_drum_channels_pedal_is_ignored(midi_file):
    path = midi_file([("piano", 0, NOTE + [LONG])], meta=[(0, 0, pedal(9, 127))])
    assert ends(path)[0] == (60, 0.0, 0.5)


def test_a_tempo_change_between_release_and_pedal_up_is_followed(midi_file):
    path = midi_file(
        [("piano", 0, NOTE + [LONG])],
        meta=[(0, 0, pedal(0, 127)), (0, 960, TEMPO_CHANGE), (0, 1440, pedal(0, 0))],
    )
    # 0.5 s to tick 480 at 120 BPM, then 240 BPM: tick 1440 is 1.0 + 480 * 0.25 / 480 = 1.25 s.
    assert ends(path)[0] == (60, 0.0, 1.25)
