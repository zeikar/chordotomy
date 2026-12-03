import pytest

from chordotomy import __version__, chords, spans, timeline

# C F G C, four beats each: I IV V I.
CFGC = [(0, 4, "C:maj", "C"), (4, 8, "F:maj", "F"), (8, 12, "G:maj", "G"), (12, 16, "C:maj", "C")]


def test_parse_reads_chords_and_no_chord():
    text = "0 4 C:maj/E\n4 6 N\n6 8 G:7/F#\n"
    assert spans.parse(text, 8) == [
        (0, 4, "C:maj", "E"),
        (4, 6, "N", None),
        (6, 8, "G:7", "F#"),
    ]


def test_parse_takes_a_file_without_the_trailing_newline():
    assert spans.parse("0 2 C:maj/C", 2) == [(0, 2, "C:maj", "C")]


def test_parse_takes_every_quality_of_the_vocabulary():
    text = "".join(f"{i} {i + 1} C:{q}/C\n" for i, q in enumerate(chords.DECODED))
    assert len(spans.parse(text, len(chords.DECODED))) == len(chords.DECODED)


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("", 1),
        ("\n", 1),
        ("0 2 C:maj/C\n\n2 4 G:maj/G\n", 2),
        ("0 2 C:maj/C\n2 4 G:maj/G\n\n", 3),
        ("0 4\n", 1),
        ("0 4 C:maj/C extra\n", 1),
        ("0  4 C:maj/C\n", 1),
        ("0 4 C:maj/C \n", 1),
        ("-1 4 C:maj/C\n", 1),
        ("+0 4 C:maj/C\n", 1),
        ("0 4.0 C:maj/C\n", 1),
        ("0 x C:maj/C\n", 1),
        ("0 ٤ C:maj/C\n", 1),
        ("1 4 C:maj/C\n", 1),
        ("0 2 C:maj/C\n3 4 G:maj/G\n", 2),
        ("0 3 C:maj/C\n2 4 G:maj/G\n", 2),
        ("0 2 C:maj/C\n2 2 G:maj/G\n2 4 G:maj/G\n", 2),
        ("0 0 C:maj/C\n0 4 G:maj/G\n", 1),
        ("00 04 C:maj/C\n", 1),
        ("0 04 C:maj/C\n", 1),
        ("0 " + "9" * 5000 + " C:maj/C\n", 1),
        ("0 2 C:maj/C\n2 1 G:maj/G\n", 2),
        ("0 2 C:maj/C\n2 3 G:maj/G\n", 2),
        ("0 2 C:maj/C\n2 5 G:maj/G\n", 2),
        ("0 4 C:maj(9)/C\n", 1),
        ("0 4 C:min(9)/C\n", 1),
        ("0 4 C:nope/C\n", 1),
        ("0 4 Db:maj/Db\n", 1),
        ("0 4 H:maj/C\n", 1),
        ("0 4 C:maj/Db\n", 1),
        ("0 4 C:maj/H\n", 1),
        ("0 4 C:maj/\n", 1),
        ("0 4 C:maj\n", 1),
        ("0 4 C/C\n", 1),
        ("0 4 C:maj/C/C\n", 1),
        ("0 4 N/C\n", 1),
        ("0 4 N/\n", 1),
        ("0 4 n\n", 1),
    ],
)
def test_parse_refuses_with_the_line(text, line):
    with pytest.raises(spans.SpansError) as raised:
        spans.parse(text, 4)
    assert raised.value.line == line


def test_the_error_names_the_line():
    with pytest.raises(spans.SpansError, match="line 2:"):
        spans.parse("0 2 C:maj/C\n2 4 C:maj\n", 4)


def apply(base_timeline, chords_=CFGC, **kwargs):
    base = base_timeline([("C:maj", 16)], **kwargs)
    return base, spans.apply(base, chords_)


def test_the_timeline_keeps_analyzes_keys_in_order(base_timeline):
    base, result = apply(base_timeline)
    assert list(result) == [
        "schema_version",
        "generator",
        "source",
        "global_key",
        "key_regions",
        "beats",
        "segments",
    ]
    assert result["schema_version"] == timeline.SCHEMA_VERSION
    assert result["generator"] == {
        "name": "chordotomy",
        "version": __version__,
        "engine": {"name": "chord-reader", "version": __version__},
        "base_engine": {"name": "lv-chordia", "version": "1.0"},
    }
    assert result["source"] == base["source"]
    assert result["beats"] == base["beats"]


def test_one_segment_a_span_on_the_bases_beats(base_timeline):
    base, result = apply(base_timeline)
    segment = result["segments"][1]
    assert list(segment) == [
        "start_beat",
        "end_beat",
        "start_time",
        "end_time",
        "chord",
        "candidates",
        "bass",
        "inversion",
        "numeral",
        "role",
        "function",
        "target",
        "edited",
    ]
    assert (segment["start_beat"], segment["end_beat"]) == (4, 8)
    assert (segment["start_time"], segment["end_time"]) == (2.0, 4.0)
    assert (segment["chord"], segment["bass"], segment["inversion"]) == ("F:maj", "F", "root")
    assert [s["end_time"] for s in result["segments"]][-1] == base["source"]["duration"]
    assert len(result["segments"]) == 4
    assert not any(s["edited"] for s in result["segments"])


def test_inversion_reads_the_written_bass(base_timeline):
    spans_ = [(0, 4, "C:maj", "E"), (4, 8, "C:maj", "C#"), (8, 16, "N", None)]
    _, result = apply(base_timeline, spans_)
    first, second, rest = result["segments"]
    assert first["inversion"] == "first"
    assert second["inversion"] == "non_chord"
    assert (rest["bass"], rest["inversion"], rest["numeral"]) == (None, None, None)


def test_the_harmony_is_estimated_from_the_spans(base_timeline):
    _, result = apply(base_timeline)
    assert [s["numeral"] for s in result["segments"]] == ["I", "IV", "V", "I"]
    assert result["global_key"]["label"] == "C:maj"
    assert result["global_key"]["source"] == "estimated"
    assert [r["label"] for r in result["key_regions"]] == ["C:maj"]


def test_a_key_the_base_was_given_stays(base_timeline):
    spans_ = [(0, 4, "D:7", "D"), (4, 8, "G:maj", "G")]
    base = base_timeline([("C:maj", 8)], key=("C:maj", "given"))
    result = spans.apply(base, spans_)
    first = result["segments"][0]
    assert (first["numeral"], first["target"]) == ("V7/V", "V")
    assert result["global_key"]["label"] == "C:maj"
    assert result["global_key"]["source"] == "given"
    assert len(result["key_regions"]) == 1
    # Estimated, the same two chords read as G major's V7 I.
    free = spans.apply(base_timeline([("C:maj", 8)]), spans_)
    assert free["global_key"]["label"] == "G:maj"
    assert free["segments"][0]["numeral"] == "V7"


def test_a_base_without_a_key_gives_an_estimated_one(base_timeline):
    _, result = apply(base_timeline, key=None)
    assert result["global_key"]["source"] == "estimated"
    assert result["global_key"]["label"] == "C:maj"


def test_twins_are_not_respelled(base_timeline):
    spans_ = [(0, 4, "E:dim7", "E"), (4, 8, "D:min", "D")]
    probe = [
        {"chord": "E:dim7", "bass": "E", "bass_heard": False, "candidates": []},
        {"chord": "D:min", "bass": "D", "bass_heard": True, "candidates": []},
    ]
    assert chords.resolve_twins(probe)[0]["chord"] == "C#:dim7"
    base = base_timeline([("C:maj", 8)])
    result = spans.apply(base, spans_)
    assert result["segments"][0]["chord"] == "E:dim7"


def candidates_of(base_timeline, base_spans, written, start, end, edit=None):
    base = base_timeline(base_spans)
    if edit:
        edit(base)
    total = base["segments"][-1]["end_beat"]
    parts = [(0, start, "C:maj", "C")] if start else []
    parts.append((start, end, *written))
    if end < total:
        parts.append((end, total, "C:maj", "C"))
    result = spans.apply(base, parts)
    return next(s for s in result["segments"] if s["start_beat"] == start)["candidates"]


def test_candidates_lead_with_the_written_chord_then_the_analyzers(base_timeline):
    got = candidates_of(base_timeline, [("G:maj", 4)], ("F:maj", "F"), 0, 4)
    assert got == ["F:maj", "G:maj", "A:min"]


def test_a_span_over_two_segments_ranks_by_beats_covered(base_timeline):
    base_spans = [("G:maj", 2), ("F:maj", 4), ("C:maj", 2)]
    # Beats 1 to 6: one beat of G, four of F, none of C, which starts at 6.
    got = candidates_of(base_timeline, base_spans, ("D:7", "D"), 1, 6)
    assert got == ["D:7", "F:maj", "G:maj"]


def test_a_long_segment_barely_overlapped_ranks_below_a_short_one_fully_covered(base_timeline):
    # G is 10 beats long and the span takes 1 of them; F, 2 beats, is covered whole; A is cut at
    # the span's end after 1 beat. Without the clip at either end G or A would count its length.
    base_spans = [("G:maj", 10), ("F:maj", 2), ("A:min", 10)]
    got = candidates_of(base_timeline, base_spans, ("D:7", "D"), 9, 13)
    assert got == ["D:7", "F:maj", "G:maj"]


def test_a_neighbour_that_only_touches_the_span_is_not_offered(base_timeline):
    base_spans = [("G:maj", 2), ("F:maj", 2), ("C:maj", 2)]
    got = candidates_of(base_timeline, base_spans, ("D:7", "D"), 2, 4)
    assert got == ["D:7", "F:maj", "A:min"]


def test_a_label_in_two_segments_is_summed(base_timeline):
    # F comes first with 1 beat; G has 1 + 1 over two segments and wins only when they are summed.
    base_spans = [("F:maj", 1), ("G:maj", 1), ("G:maj", 1)]
    got = candidates_of(base_timeline, base_spans, ("D:7", "D"), 0, 3)
    assert got == ["D:7", "G:maj", "F:maj"]


def test_a_tie_in_beats_covered_goes_to_the_earlier(base_timeline):
    base_spans = [("G:maj", 2), ("F:maj", 2)]
    got = candidates_of(base_timeline, base_spans, ("D:7", "D"), 0, 4)
    assert got == ["D:7", "G:maj", "F:maj"]


def test_the_rest_of_the_overlapped_candidates_follow_in_order(base_timeline):
    base = base_timeline([("G:maj", 2), ("F:maj", 2)])
    base["segments"][0]["candidates"] = ["G:maj", "E:maj", "B:maj"]
    base["segments"][1]["candidates"] = ["F:maj", "C#:maj", "D#:maj"]
    result = spans.apply(base, [(0, 4, "G:maj", "G")])
    assert result["segments"][0]["candidates"] == ["G:maj", "F:maj", "E:maj"]


def test_the_written_chord_is_not_repeated(base_timeline):
    got = candidates_of(base_timeline, [("G:maj", 4)], ("A:min", "A"), 0, 4)
    assert got == ["A:min", "G:maj", "D:min"]
    assert len(set(got)) == 3


def test_a_corrected_base_segment_offers_its_first_candidate_not_the_correction(base_timeline):
    def correct(base):
        base["segments"][0]["chord"] = "B:7"
        base["segments"][0]["edited"] = True

    got = candidates_of(base_timeline, [("G:maj", 4)], ("F:maj", "F"), 0, 4, edit=correct)
    assert "B:7" not in got
    assert got[1] == "G:maj"


def test_the_candidates_are_always_three_distinct_labels(base_timeline):
    base_spans = [("G:maj", 1), ("F:maj", 1), ("A:min", 1), ("D:min", 1)]
    base = base_timeline(base_spans)
    for written in ("G:maj", "A:min", "C:maj", "N"):
        result = spans.apply(base, [(0, 4, written, None if written == "N" else "C")])
        got = result["segments"][0]["candidates"]
        assert len(got) == len(set(got)) == 3
        assert got[0] == written


def test_harmony_runs_on_chord_runs_not_spans(base_timeline):
    # The look-ahead reads the next chord, not the next span: a split run would see itself.
    spans_ = [(0, 4, "C#:dim7", "C#"), (4, 8, "C#:dim7", "E"), (8, 12, "D:min", "D")]
    base = base_timeline([("C:maj", 12)], key=("C:maj", "given"))
    first, second, _ = spans.apply(base, spans_)["segments"]
    assert first["numeral"] == second["numeral"] == "vii°7/ii"


def test_the_source_is_the_bases_whole(base_timeline):
    base = base_timeline([("C:maj", 4)])
    assert base["source"]["url"] is not None
    assert spans.apply(base, [(0, 4, "C:maj", "C")])["source"] == base["source"]


def test_a_base_of_an_older_schema_comes_out_as_the_current_one(base_timeline):
    base = base_timeline([("C:maj", 4)])
    base["schema_version"] = 11
    assert spans.apply(base, [(0, 4, "C:maj", "C")])["schema_version"] == timeline.SCHEMA_VERSION
