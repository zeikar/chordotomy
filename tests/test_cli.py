import importlib.metadata
import importlib.util
import json
import os
import subprocess
import sys

import numpy as np
import pytest
import soundfile
from conftest import librosa_activation, usage_text
from typer.testing import CliRunner

import chordotomy.beats
import chordotomy.model
import chordotomy.timeline
from chordotomy import __version__
from chordotomy.cli import app
from chordotomy.features import SR

# Bound at import, before conftest's dsp_engine replaces chordotomy.model.available in each test.
REAL_AVAILABLE = chordotomy.model.available
ENGINE_FAILURE = (
    "lv_chordia cannot be imported (No module named 'audioop'); install the model extra with "
    "`uv sync --extra model`, or pass --engine dsp"
)


@pytest.fixture
def clip(synth, tmp_path):
    path = tmp_path / "clip.wav"
    soundfile.write(path, synth([("C:maj", 8)]), SR)
    return path


def test_version() -> None:
    result = CliRunner().invoke(app, ["--version"])

    assert result.exit_code == 0
    assert result.stdout.strip() == f"chordotomy {__version__}"


def test_analyze_writes_the_timeline(clip, tmp_path) -> None:
    out = tmp_path / "out.json"

    result = CliRunner().invoke(app, ["analyze", str(clip), "-o", str(out)])

    assert result.exit_code == 0
    assert result.stdout.count("Wrote") == 1
    data = json.loads(out.read_text())
    assert data["schema_version"] == 12
    assert data["source"]["path"] == str(clip)
    assert data["source"]["url"] is None


def test_key_overrides_the_estimate(clip, tmp_path) -> None:
    out = tmp_path / "out.json"

    result = CliRunner().invoke(app, ["analyze", str(clip), "-o", str(out), "--key", "A:min"])

    assert result.exit_code == 0
    data = json.loads(out.read_text())
    assert data["global_key"]["label"] == "A:min"
    assert data["global_key"]["source"] == "given"
    assert data["global_key"]["candidates"][0] == "C:maj"
    assert data["key_regions"] == [
        {"start_beat": 0, "end_beat": len(data["beats"]), "label": "A:min"}
    ]
    assert {s["numeral"] for s in data["segments"]} == {"III"}


def test_flat_key_is_spelled_with_sharps(clip, tmp_path) -> None:
    out = tmp_path / "out.json"

    result = CliRunner().invoke(app, ["analyze", str(clip), "-o", str(out), "--key", "Bb:maj"])

    assert result.exit_code == 0
    data = json.loads(out.read_text())
    assert data["global_key"]["label"] == "A#:maj"
    assert {s["numeral"] for s in data["segments"]} == {"V/V"}
    assert {s["role"] for s in data["segments"]} == {"secondary_dominant"}


def test_bad_key_is_a_usage_error(clip, tmp_path) -> None:
    out = tmp_path / "out.json"

    result = CliRunner().invoke(app, ["analyze", str(clip), "-o", str(out), "--key", "Cm"])

    assert result.exit_code == 2
    assert "--key" in usage_text(result.stderr)
    assert "not a key" in usage_text(result.stderr)
    assert not out.exists()


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://youtu.be/dQw4w9WgXcQ",
        "HTTPS://Example.com/x",
        "http://localhost/x",
        "https://1.2.3.4/",
        "https://user:pw@example.com:8443/a?b=c#d",
        "https://bücher.example/",
        "https://[::1]:8080/x",
    ],
)
def test_source_url_is_recorded(clip, tmp_path, url) -> None:
    out = tmp_path / "out.json"

    result = CliRunner().invoke(app, ["analyze", str(clip), "-o", str(out), "--source-url", url])

    assert result.exit_code == 0
    data = json.loads(out.read_text())
    assert data["source"]["url"] == url
    assert data["schema_version"] == 12


@pytest.mark.parametrize(
    "url",
    [
        "youtube.com/watch?v=x",
        "ftp://host/song.mp3",
        "javascript:alert(1)",
        "file:///tmp/song.mp3",
        "https://",
        "https://:80/a",
        "https://user@/a",
        "https://[::1x]/",
        "https://example.com:99999/",
        "https://example.com:abc/",
        "https://bad host.example/a",
        "https://example.com/a b",
        " https://example.com/x",
        "https://example.com/\t",
    ],
)
def test_source_url_must_be_http(clip, tmp_path, url) -> None:
    out = tmp_path / "out.json"

    result = CliRunner().invoke(app, ["analyze", str(clip), "-o", str(out), "--source-url", url])

    assert result.exit_code == 2
    assert "--source-url" in usage_text(result.stderr)
    assert not out.exists()


def test_default_output_is_not_overwritten_without_force(clip, tmp_path) -> None:
    runner = CliRunner()
    out = tmp_path / "clip.chords.json"

    assert runner.invoke(app, ["analyze", str(clip)]).exit_code == 0
    assert out.exists()
    mode = out.stat().st_mode

    out.write_text("hand-corrected")
    result = runner.invoke(app, ["analyze", str(clip)])
    assert result.exit_code == 1
    assert "--force" in result.stderr
    assert out.read_text() == "hand-corrected"

    assert runner.invoke(app, ["analyze", str(clip), "--force"]).exit_code == 0
    json.loads(out.read_text())
    # The forced write goes through a temp file; it must not end up with different permissions.
    assert out.stat().st_mode == mode


def test_file_appearing_during_analysis_is_not_overwritten(clip, tmp_path, monkeypatch) -> None:
    out = tmp_path / "out.json"

    def stub(path, key=None, engine=None, source_url=None):
        out.write_text("sentinel")
        return {"schema_version": 1}

    monkeypatch.setattr(chordotomy.timeline, "analyze", stub)
    runner = CliRunner()

    result = runner.invoke(app, ["analyze", str(clip), "-o", str(out)])
    assert result.exit_code == 1
    assert "--force" in result.stderr
    assert out.read_text() == "sentinel"

    assert runner.invoke(app, ["analyze", str(clip), "-o", str(out), "--force"]).exit_code == 0
    assert json.loads(out.read_text()) == {"schema_version": 1}


@pytest.mark.parametrize("force", [False, True])
def test_timeline_is_written_as_utf8(clip, tmp_path, monkeypatch, force) -> None:
    out = tmp_path / "out.json"
    data = {
        "source": {"path": "노래.wav"},
        "segments": [{"numeral": "viiø7/V"}, {"numeral": "vii°7/ii"}],
    }
    monkeypatch.setattr(
        chordotomy.timeline, "analyze", lambda path, key=None, engine=None, source_url=None: data
    )

    args = ["analyze", str(clip), "-o", str(out)] + (["--force"] if force else [])
    result = CliRunner().invoke(app, args)

    assert result.exit_code == 0
    raw = out.read_bytes()
    for text in ("노래.wav", "viiø7/V", "vii°7/ii"):
        assert text.encode("utf-8") in raw
    assert b"\\u" not in raw
    assert json.loads(out.read_text(encoding="utf-8")) == data


@pytest.mark.parametrize("force", [False, True])
def test_an_undecodable_path_is_written_as_an_escape(clip, tmp_path, monkeypatch, force) -> None:
    # A filename that is not UTF-8 decodes with a surrogate on Linux, and UTF-8 cannot encode it.
    out = tmp_path / "out.json"
    data = {"source": {"path": "caf\udce9.wav"}}
    monkeypatch.setattr(
        chordotomy.timeline, "analyze", lambda path, key=None, engine=None, source_url=None: data
    )

    args = ["analyze", str(clip), "-o", str(out)] + (["--force"] if force else [])
    result = CliRunner().invoke(app, args)

    assert result.exit_code == 0
    assert b'"caf\\udce9.wav"' in out.read_bytes()
    assert json.loads(out.read_text(encoding="utf-8")) == data


def test_undecodable_audio_is_an_error(tmp_path) -> None:
    bad = tmp_path / "bad.wav"
    bad.write_text("not audio")

    result = CliRunner().invoke(app, ["analyze", str(bad)])

    assert result.exit_code == 1
    assert "bad.wav" in result.stderr


def test_missing_input_is_a_usage_error(tmp_path) -> None:
    result = CliRunner().invoke(app, ["analyze", str(tmp_path / "missing.wav")])

    assert result.exit_code == 2
    assert "does not exist" in result.stderr


def test_silent_audio_reports_no_beats(tmp_path) -> None:
    silent = tmp_path / "silent.wav"
    soundfile.write(silent, np.zeros(4 * SR, dtype=np.float32), SR)

    result = CliRunner().invoke(app, ["analyze", str(silent)])

    assert result.exit_code == 1
    assert "no beats" in result.stderr


def test_unwritable_output_is_an_error(clip, tmp_path) -> None:
    out = tmp_path / "no_such_dir" / "out.json"

    result = CliRunner().invoke(app, ["analyze", str(clip), "-o", str(out)])

    assert result.exit_code == 1
    assert "error:" in result.stderr
    assert "no_such_dir" in result.stderr


@pytest.mark.parametrize("force", [False, True])
def test_output_may_not_be_the_input(clip, force) -> None:
    before = clip.read_bytes()

    args = ["analyze", str(clip), "-o", str(clip)] + (["--force"] if force else [])
    result = CliRunner().invoke(app, args)

    assert result.exit_code == 1
    assert "input file" in result.stderr
    assert clip.read_bytes() == before


def test_output_may_not_be_a_symlink_to_the_input(clip, tmp_path) -> None:
    before = clip.read_bytes()
    link = tmp_path / "link.json"
    link.symlink_to(clip)

    result = CliRunner().invoke(app, ["analyze", str(clip), "-o", str(link), "--force"])

    assert result.exit_code == 1
    assert "input file" in result.stderr
    assert clip.read_bytes() == before


def test_output_may_not_be_a_hard_link_to_the_input(clip, tmp_path) -> None:
    before = clip.read_bytes()
    link = tmp_path / "hard.json"
    os.link(clip, link)

    result = CliRunner().invoke(app, ["analyze", str(clip), "-o", str(link), "--force"])

    assert result.exit_code == 1
    assert "input file" in result.stderr
    assert clip.read_bytes() == before


def test_forced_write_does_not_follow_a_link_made_during_analysis(
    clip, tmp_path, monkeypatch
) -> None:
    before = clip.read_bytes()
    out = tmp_path / "out.json"

    def stub(path, key=None, engine=None, source_url=None):
        os.link(clip, out)
        return {"schema_version": 1}

    monkeypatch.setattr(chordotomy.timeline, "analyze", stub)

    result = CliRunner().invoke(app, ["analyze", str(clip), "-o", str(out), "--force"])

    assert result.exit_code == 0
    assert clip.read_bytes() == before
    assert json.loads(out.read_text()) == {"schema_version": 1}
    assert [p.name for p in tmp_path.iterdir()].count("out.json") == 1
    assert not list(tmp_path.glob("*.tmp"))


def test_unwritable_forced_output_is_an_error(clip, tmp_path) -> None:
    out = tmp_path / "no_such_dir" / "out.json"

    result = CliRunner().invoke(app, ["analyze", str(clip), "-o", str(out), "--force"])

    assert result.exit_code == 1
    assert "error:" in result.stderr
    assert "no_such_dir" in result.stderr


def test_forced_write_keeps_the_existing_mode(clip, tmp_path) -> None:
    out = tmp_path / "out.json"
    out.write_text("old")
    out.chmod(0o600)

    result = CliRunner().invoke(app, ["analyze", str(clip), "-o", str(out), "--force"])

    assert result.exit_code == 0
    assert out.stat().st_mode & 0o777 == 0o600
    assert json.loads(out.read_text())["schema_version"] == 12


@pytest.mark.parametrize("args", [[], ["--engine", "dsp"]], ids=["default", "dsp"])
def test_without_the_model_the_dsp_writes_the_chords(clip, tmp_path, args) -> None:
    out = tmp_path / "out.json"

    result = CliRunner().invoke(app, ["analyze", str(clip), "-o", str(out), *args])

    assert result.exit_code == 0
    assert "engine:" not in result.stderr
    assert json.loads(out.read_text())["generator"]["engine"] == {
        "name": "dsp",
        "version": __version__,
    }


def test_the_model_engine_without_the_extra_is_a_usage_error(clip, tmp_path, monkeypatch):
    # The real check, on an interpreter where lv_chordia cannot be found.
    monkeypatch.setattr(chordotomy.model, "available", REAL_AVAILABLE)
    monkeypatch.setitem(sys.modules, "lv_chordia", None)
    out = tmp_path / "out.json"

    result = CliRunner().invoke(app, ["analyze", str(clip), "-o", str(out), "--engine", "model"])

    assert result.exit_code == 2
    assert "--engine" in usage_text(result.stderr)
    assert "uv sync --extra model" in usage_text(result.stderr)
    assert not out.exists()


def test_the_default_is_the_model_when_it_is_installed(clip, tmp_path, monkeypatch) -> None:
    out = tmp_path / "out.json"
    engines = []

    def stub(path, key=None, engine=None, source_url=None):
        engines.append(engine)
        return {"schema_version": 6}

    monkeypatch.setattr(chordotomy.model, "available", lambda: True)
    monkeypatch.setattr(chordotomy.model, "version", lambda: "9.9.9")
    monkeypatch.setattr(chordotomy.timeline, "analyze", stub)

    result = CliRunner().invoke(app, ["analyze", str(clip), "-o", str(out)])

    assert result.exit_code == 0
    assert engines == ["model"]
    # A model run takes seconds to minutes; it says so before it starts.
    assert "engine: lv-chordia 9.9.9" in result.stderr


@pytest.mark.parametrize("cached", [False, True])
def test_the_model_engine_says_when_it_downloads_the_beat_weights(
    clip, tmp_path, monkeypatch, cached
) -> None:
    monkeypatch.setattr(chordotomy.model, "available", lambda: True)
    monkeypatch.setattr(chordotomy.model, "version", lambda: "9.9.9")
    monkeypatch.setattr(chordotomy.beats, "verified", lambda: cached)
    monkeypatch.setattr(
        chordotomy.timeline, "analyze", lambda path, key=None, engine=None, source_url=None: {}
    )
    args = ["analyze", str(clip), "-o", str(tmp_path / "out.json"), "--engine", "model"]

    result = CliRunner().invoke(app, args)

    assert result.exit_code == 0
    assert ("fetch-weights" in result.stderr) is not cached
    assert (str(chordotomy.beats.checkpoint_path()) in result.stderr) is not cached


def test_a_broken_model_is_an_error_not_a_fallback(clip, tmp_path, monkeypatch) -> None:
    out = tmp_path / "out.json"

    def broken(y):
        raise chordotomy.model.EngineError(ENGINE_FAILURE)

    monkeypatch.setattr(chordotomy.model, "available", lambda: True)
    monkeypatch.setattr(chordotomy.model, "version", lambda: "9.9.9")
    monkeypatch.setattr(chordotomy.model, "recognize", broken)
    monkeypatch.setattr(chordotomy.beats, "activation", librosa_activation)

    result = CliRunner().invoke(app, ["analyze", str(clip), "-o", str(out), "--engine", "model"])

    assert result.exit_code == 1
    assert f"error: {ENGINE_FAILURE}" in result.stderr
    assert "Traceback" not in result.output
    assert not out.exists()


@pytest.fixture
def no_torch(monkeypatch):
    # Block the imports instead of faking the modules: libraries legitimately probe sys.modules
    # (scipy.stats touches torch.Tensor if torch is there), so a stand-in fails for the wrong
    # reason depending on what an earlier test already imported. Absent from sys.modules plus a
    # finder that raises means any real import by the code under test fails the test.
    blocked = ("torch", "lv_chordia", "beat_this", "torchaudio")

    class Blocker:
        def find_spec(self, name, path=None, target=None):
            if name.split(".")[0] in blocked:
                raise ImportError(f"{name} imported by a path that needs no model")

    for name in list(sys.modules):
        if name.split(".")[0] in blocked:
            monkeypatch.delitem(sys.modules, name)
    monkeypatch.setattr(sys, "meta_path", [Blocker(), *sys.meta_path])


def test_the_dsp_engine_touches_no_torch(clip, tmp_path, no_torch) -> None:
    out = tmp_path / "out.json"

    result = CliRunner().invoke(app, ["analyze", str(clip), "-o", str(out), "--engine", "dsp"])

    assert result.exit_code == 0, result.output
    assert json.loads(out.read_text())["generator"]["engine"]["name"] == "dsp"


def test_importing_the_cli_touches_no_librosa() -> None:
    # A fresh interpreter with stand-ins for librosa, torch, lv_chordia, beat_this and torchaudio
    # whose every attribute raises, so none of them (nor numba) is really loaded, and an eager
    # note_to_midi or cq_to_chroma, or any torch use, at import would fail.
    code = (
        "import sys, types\n"
        "class Fake(types.ModuleType):\n"
        "    def __getattr__(self, name):\n"
        "        raise AssertionError(f'{self.__name__}.{name} used at import')\n"
        "for name in ('librosa', 'torch', 'lv_chordia', 'beat_this', 'torchaudio'):\n"
        "    sys.modules[name] = Fake(name)\n"
        "import chordotomy.cli\n"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)

    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("command", ["analyze", "evaluate"])
def test_a_missing_package_version_is_an_error_not_a_traceback(
    clip, tmp_path, monkeypatch, command
) -> None:
    def missing(name):
        raise importlib.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(chordotomy.model, "available", lambda: True)
    monkeypatch.setattr(importlib.metadata, "version", missing)
    if command == "evaluate" and not all(
        importlib.util.find_spec(name) for name in ("mir_eval", "pooch")
    ):
        pytest.skip("the eval extra is not installed")
    args = [command, str(clip) if command == "analyze" else "tiny-aam", "--engine", "model"]

    result = CliRunner().invoke(app, args)

    assert result.exit_code == 1
    assert "error:" in result.stderr
    assert "uv sync --extra model" in result.stderr
    assert "Traceback" not in result.output


def test_fetch_weights_without_the_extra_is_a_usage_error() -> None:
    result = CliRunner().invoke(app, ["fetch-weights"])

    assert result.exit_code == 2
    assert "uv sync --extra model" in usage_text(result.output)


def test_fetch_weights_prints_the_path(monkeypatch, tmp_path) -> None:
    path = tmp_path / "beat_this-final0.ckpt"
    monkeypatch.setattr(chordotomy.model, "available", lambda: True)
    monkeypatch.setattr(chordotomy.beats, "verified", lambda: False)
    monkeypatch.setattr(chordotomy.beats, "fetch", lambda: path)

    result = CliRunner().invoke(app, ["fetch-weights"])

    assert result.exit_code == 0
    assert str(path) in result.stdout


def test_fetch_weights_failure_is_an_error_not_a_traceback(monkeypatch) -> None:
    def offline():
        raise chordotomy.model.EngineError("cannot fetch the weights; pass --engine dsp")

    monkeypatch.setattr(chordotomy.model, "available", lambda: True)
    monkeypatch.setattr(chordotomy.beats, "verified", lambda: False)
    monkeypatch.setattr(chordotomy.beats, "fetch", offline)

    result = CliRunner().invoke(app, ["fetch-weights"])

    assert result.exit_code == 1
    assert result.stderr.count("error:") == 1
    assert "Traceback" not in result.output


@pytest.fixture
def base_file(base_timeline, tmp_path):
    path = tmp_path / "song.chords.json"
    path.write_text(json.dumps(base_timeline([("C:maj", 4), ("G:maj", 4)])), encoding="utf-8")
    return path


@pytest.fixture
def midi(midi_file):
    return midi_file([("piano", 0, [(0, 480, 60, 80), (960, 1440, 64, 70)]), (None, 1, [])])


@pytest.fixture
def spans_file(tmp_path):
    path = tmp_path / "read.txt"
    path.write_bytes(b"0 4 C:maj/C\n4 8 G:7/B\n")
    return path


def _run(*args):
    return CliRunner().invoke(app, [str(a) for a in args])


def _tree(path):
    return sorted((p.name, p.read_bytes()) for p in path.iterdir() if p.is_file())


def test_notes_writes_the_dump(midi, base_file, tmp_path) -> None:
    out = tmp_path / "notes.txt"

    result = _run("notes", midi, base_file, "-o", out)

    assert result.exit_code == 0, result.output
    text = out.read_text(encoding="utf-8")
    assert text.startswith("=== beat 0  0:00.00\nI piano  ")
    assert f"Wrote {out}: 8 beats, {text.count(chr(10))} lines, " in result.output
    assert "kB; instruments: piano" in result.output


def test_notes_needs_an_output(midi, base_file) -> None:
    assert _run("notes", midi, base_file).exit_code == 2


def test_notes_does_not_overwrite_and_does_not_mention_force(midi, base_file, tmp_path) -> None:
    out = tmp_path / "notes.txt"
    out.write_text("mine")

    result = _run("notes", midi, base_file, "-o", out)

    assert result.exit_code == 1
    assert "choose another -o path" in result.output
    assert "--force" not in result.output
    assert out.read_text() == "mine"


def test_notes_reports_a_bad_timeline_before_opening_the_midi(base_file, tmp_path) -> None:
    base_file.write_text("[]")
    out = tmp_path / "notes.txt"

    result = _run("notes", tmp_path / "missing.mid", base_file, "-o", out)

    assert result.exit_code == 1
    assert result.output.startswith(f"error: {base_file}: ")
    assert "Traceback" not in result.output and not out.exists()


def test_notes_reports_a_bad_midi(base_file, tmp_path) -> None:
    bad = tmp_path / "bad.mid"
    bad.write_bytes(b"not midi")
    out = tmp_path / "notes.txt"

    result = _run("notes", bad, base_file, "-o", out)

    assert result.exit_code == 1
    assert result.output.startswith(f"error: {bad}: ")
    assert not out.exists()


def test_apply_writes_beside_the_timeline_named_for_the_recording(
    spans_file, base_file, tmp_path
) -> None:
    result = _run("apply", spans_file, base_file)

    out = tmp_path / "song.read-chords.json"
    assert result.exit_code == 0, result.output
    assert result.output == f"Wrote {out}\n"
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["generator"]["engine"]["name"] == "chord-reader"
    assert [s["chord"] for s in data["segments"]] == ["C:maj", "G:7"]


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/music/dir/take 2.final.mp3", "take 2.final.read-chords.json"),
        ("C:\\music\\song.wav", "song.read-chords.json"),
        ("noext", "noext.read-chords.json"),
        ("/music/.hidden", ".hidden.read-chords.json"),
        ("/music/", "song.read-chords.json"),
    ],
)
def test_apply_names_the_output_as_the_viewer_names_a_save(
    spans_file, base_file, tmp_path, path, expected
) -> None:
    _with_source_path(base_file, path)

    result = _run("apply", spans_file, base_file)

    assert result.exit_code == 0, result.output
    assert (tmp_path / expected).exists()


def test_apply_output_overrides(spans_file, base_file, tmp_path) -> None:
    out = tmp_path / "mine.json"

    assert _run("apply", spans_file, base_file, "-o", out).exit_code == 0
    assert out.exists() and not (tmp_path / "song.read-chords.json").exists()


@pytest.mark.parametrize("target", ["spans", "default", "recording"])
def test_apply_never_overwrites(spans_file, base_file, tmp_path, target) -> None:
    recording = tmp_path / "rec.wav"
    recording.write_bytes(b"audio")
    default = tmp_path / "song.read-chords.json"
    default.write_bytes(b"mine")
    paths = {"spans": spans_file, "default": default, "recording": recording}
    before = _tree(tmp_path)

    result = _run("apply", spans_file, base_file, "-o", paths[target])

    assert result.exit_code == 1
    assert "choose another -o path" in result.output
    assert "--force" not in result.output
    assert _tree(tmp_path) == before


@pytest.mark.parametrize(
    "name",
    ["song.chords.json", "song.edited.chords.json", "Song.Edited.CHORDS.JSON", "x.chords.json"],
)
def test_apply_refuses_an_output_named_like_an_analysis(
    spans_file, base_file, tmp_path, name
) -> None:
    before = _tree(tmp_path)

    result = _run("apply", spans_file, base_file, "-o", tmp_path / "new" / name)

    assert result.exit_code == 1
    assert name in result.output and ".read-chords.json" in result.output
    assert _tree(tmp_path) == before


@pytest.mark.parametrize("name", ["song.read-chords.json", "song.read-chords-2.json"])
def test_apply_accepts_other_output_names(spans_file, base_file, tmp_path, name) -> None:
    assert _run("apply", spans_file, base_file, "-o", tmp_path / name).exit_code == 0
    assert (tmp_path / name).exists()


def test_apply_has_no_force_option(spans_file, base_file) -> None:
    assert _run("apply", spans_file, base_file, "--force").exit_code == 2


def test_apply_writes_utf8(spans_file, base_file, tmp_path) -> None:
    spans_file.write_text("0 8 B:dim7/B\n")

    assert _run("apply", spans_file, base_file).exit_code == 0

    raw = (tmp_path / "song.read-chords.json").read_bytes()
    assert "ø".encode() in raw or "°".encode() in raw
    assert b"\\u00" not in raw


@pytest.mark.parametrize("kind", ["symlink", "directory", "missing parent"])
def test_apply_write_errors_are_errors(spans_file, base_file, tmp_path, kind) -> None:
    if kind == "symlink":
        out = tmp_path / "link.json"
        out.symlink_to(tmp_path / "nowhere")
    elif kind == "directory":
        out = tmp_path / "dir"
        out.mkdir()
    else:
        out = tmp_path / "no" / "such" / "out.json"

    result = _run("apply", spans_file, base_file, "-o", out)

    assert result.exit_code == 1
    assert result.output.startswith("error: ")
    assert "Traceback" not in result.output


def test_apply_reports_a_spans_error_with_its_line(spans_file, base_file, tmp_path) -> None:
    spans_file.write_text("0 4 C:maj/C\n5 8 G:7/B\n")

    result = _run("apply", spans_file, base_file)

    assert result.exit_code == 1
    assert result.output == (f"error: {spans_file}: line 2: starts at beat 5, expected 4\n")
    assert not (tmp_path / "song.read-chords.json").exists()


def test_apply_takes_crlf_spans(spans_file, base_file, tmp_path) -> None:
    lf = spans_file.read_bytes()
    spans_file.write_bytes(lf.replace(b"\n", b"\r\n"))

    result = _run("apply", spans_file, base_file)

    assert result.exit_code == 0, result.output
    assert (tmp_path / "song.read-chords.json").exists()


def test_apply_still_refuses_a_lone_cr(spans_file, base_file, tmp_path) -> None:
    spans_file.write_bytes(spans_file.read_bytes().replace(b"\n", b"\r"))

    result = _run("apply", spans_file, base_file)

    assert result.exit_code == 1
    assert f"error: {spans_file}: line 1: " in result.output
    assert not (tmp_path / "song.read-chords.json").exists()


@pytest.mark.parametrize("problem", ["unreadable", "not utf-8", "bad timeline"])
def test_apply_reports_a_bad_file_without_a_line(spans_file, base_file, tmp_path, problem) -> None:
    if problem == "unreadable":
        spans_file.unlink()
        culprit = spans_file
    elif problem == "not utf-8":
        spans_file.write_bytes(b"\xff\xfe")
        culprit = spans_file
    else:
        base_file.write_text("{}")
        culprit = base_file

    result = _run("apply", spans_file, base_file)

    assert result.exit_code == 1
    assert result.output.startswith(f"error: {culprit}: ")
    assert "line " not in result.output and "Traceback" not in result.output
    assert not (tmp_path / "song.read-chords.json").exists()


def test_notes_and_apply_touch_no_torch(midi, base_file, spans_file, tmp_path, no_torch) -> None:
    assert _run("notes", midi, base_file, "-o", tmp_path / "n.txt").exit_code == 0
    assert _run("apply", spans_file, base_file).exit_code == 0


def _with_source_path(base_file, path):
    data = json.loads(base_file.read_text())
    data["source"]["path"] = path
    base_file.write_text(json.dumps(data))


@pytest.mark.parametrize("path", ["/music/" + "x" * 300 + ".wav", "/music/a\x00b.wav"])
def test_apply_with_a_source_path_no_file_can_be_named_is_an_error(
    spans_file, base_file, tmp_path, path
) -> None:
    _with_source_path(base_file, path)
    before = _tree(tmp_path)

    result = _run("apply", spans_file, base_file)

    assert result.exit_code == 1
    assert result.output.startswith("error: ")
    assert "Traceback" not in result.output
    assert _tree(tmp_path) == before


def test_a_source_path_that_is_not_utf8_never_ends_in_a_traceback(
    spans_file, base_file, monkeypatch
) -> None:
    # A lone surrogate is a file name Linux takes and macOS refuses, so the command may write or
    # fail; either way it must print, and the name it prints has the surrogate in it.
    _with_source_path(base_file, "/music/a\udc80b.wav")

    result = _run("apply", spans_file, base_file)

    assert result.exception is None or isinstance(result.exception, SystemExit)
    assert result.output.startswith(("Wrote ", "error: "))
    assert r"a\udc80b.read-chords.json" in result.output

    monkeypatch.setattr("chordotomy.cli._write", lambda *args, **kwargs: None)
    result = _run("apply", spans_file, base_file)
    assert result.exit_code == 0, result.output
    assert result.output.endswith("a\\udc80b.read-chords.json\n")


def test_apply_with_an_output_name_too_long_is_an_error(spans_file, base_file, tmp_path) -> None:
    before = _tree(tmp_path)

    result = _run("apply", spans_file, base_file, "-o", tmp_path / ("y" * 300))

    assert result.exit_code == 1
    assert result.output.startswith("error: ")
    assert _tree(tmp_path) == before


@pytest.fixture
def unprivileged():
    if os.geteuid() == 0:
        pytest.skip("root reads a file with no permissions")


def test_an_unreadable_timeline_is_an_error_not_a_usage_error(
    unprivileged, midi, spans_file, base_file, tmp_path
) -> None:
    base_file.chmod(0)
    for args in (
        ("apply", spans_file, base_file),
        ("notes", midi, base_file, "-o", tmp_path / "n"),
    ):
        result = _run(*args)
        assert result.exit_code == 1, result.output
        assert result.output.startswith(f"error: {base_file}: ")
    assert sorted(p.name for p in tmp_path.iterdir() if p.suffix == ".json") == ["song.chords.json"]


def test_an_unreadable_spans_file_is_an_error(
    unprivileged, spans_file, base_file, tmp_path
) -> None:
    spans_file.chmod(0)

    result = _run("apply", spans_file, base_file)

    assert result.exit_code == 1
    assert result.output.startswith(f"error: {spans_file}: ")
    assert not (tmp_path / "song.read-chords.json").exists()


def test_an_unreadable_midi_is_an_error(unprivileged, midi, base_file, tmp_path) -> None:
    midi.chmod(0)

    result = _run("notes", midi, base_file, "-o", tmp_path / "n.txt")

    assert result.exit_code == 1
    assert result.output.startswith(f"error: {midi}: ")
    assert not (tmp_path / "n.txt").exists()


@pytest.mark.parametrize("command", ["notes", "apply"])
def test_an_existing_unreadable_output_says_to_choose_another(
    unprivileged, command, midi, spans_file, base_file, tmp_path
) -> None:
    out = tmp_path / "out"
    out.write_text("mine")
    out.chmod(0)
    first = midi if command == "notes" else spans_file

    result = _run(command, first, base_file, "-o", out)

    assert result.exit_code == 1
    assert "choose another -o path" in result.output
    out.chmod(0o600)
    assert out.read_text() == "mine"


def test_notes_refuses_the_midi_of_another_recording(base_file, midi_file, tmp_path) -> None:
    late = midi_file([("piano", 0, [(0, 480, 60, 80), (480 * 20, 480 * 21, 62, 80)])])
    out = tmp_path / "n.txt"

    result = _run("notes", late, base_file, "-o", out)

    assert result.exit_code == 1
    assert "starts after the recording's end" in result.output
    assert not out.exists()


def test_notes_summary_line(base_file, midi_file, tmp_path) -> None:
    many = [(i * 20, i * 20 + 10, 40 + i % 40, 60 + i % 30) for i in range(200)]
    path = midi_file([("strings", 0, many), ("piano", 1, many)])
    out = tmp_path / "n.txt"

    result = _run("notes", path, base_file, "-o", out)

    data = out.read_bytes()
    assert 3000 < len(data) < 10000
    kb = f"{len(data) / 1000:.1f}"
    assert kb != f"{len(data) / 1024:.1f}"
    lines = data.count(b"\n")
    assert result.output == (
        f"Wrote {out}: 8 beats, {lines} lines, {kb} kB; instruments: piano, strings\n"
    )


@pytest.mark.parametrize(
    ("timeline_name", "expected"),
    [
        ("song.edited.chords.json", "song.read-chords.json"),
        ("SONG.CHORDS.JSON", "SONG.read-chords.json"),
        ("song.json", "song.read-chords.json"),
        ("SONG.JSON", "SONG.read-chords.json"),
        ("song.chords.json", "song.read-chords.json"),
    ],
)
def test_apply_names_the_output_from_the_timeline_when_the_source_path_has_no_stem(
    spans_file, base_file, tmp_path, timeline_name, expected
) -> None:
    _with_source_path(base_file, "")
    renamed = base_file.rename(tmp_path / timeline_name)

    result = _run("apply", spans_file, renamed)

    assert result.exit_code == 0, result.output
    assert (tmp_path / expected).exists()
