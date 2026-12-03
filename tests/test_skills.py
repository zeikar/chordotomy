import re
from pathlib import Path

import pytest

from chordotomy import __version__, chords
from chordotomy.timeline import SCHEMA_VERSION

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "extract-chords"
READ_CHORDS = ROOT / "skills" / "read-chords"
AGENT = ROOT / "agents" / "chord-reader.md"

# The sdist carries the tests but not the skills, which stay in the repository.
pytestmark = pytest.mark.skipif(not SKILL.is_dir(), reason="no skills/ outside a checkout")


def test_uvx_pins_are_this_release():
    # Outside the plugin the skill runs the release it pins, so the pins move with the version.
    text = (SKILL / "references" / "get-timeline.md").read_text(encoding="utf-8")
    assert re.findall(r"chordotomy(?:\[model\])?==([\w.]+)", text) == [__version__] * 2


def test_skill_is_written_for_this_schema():
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert re.findall(r"written for version (\d+)", skill) == [str(SCHEMA_VERSION)]
    get_timeline = (SKILL / "references" / "get-timeline.md").read_text(encoding="utf-8")
    versions = re.search(r'schema_version"\) not in \(([\d, ]+)\)', get_timeline).group(1)
    assert str(SCHEMA_VERSION) in versions.split(", ")


def test_references_need_no_plugin_root():
    # Claude Code substitutes ${CLAUDE_PLUGIN_ROOT} only in SKILL.md, never in the files it names.
    for skill in (SKILL, READ_CHORDS):
        for path in (skill / "references").glob("*.md"):
            assert "CLAUDE_PLUGIN_ROOT" not in path.read_text(encoding="utf-8"), path.name


def test_read_chords_pins_are_this_release():
    text = (READ_CHORDS / "references" / "commands.md").read_text(encoding="utf-8")
    pins = re.findall(r"chordotomy(?:\[model\])?==([\w.]+)", text)
    assert pins == [__version__] * 3


def test_reading_vocabulary_is_the_decoded_qualities():
    text = (READ_CHORDS / "references" / "reading.md").read_text(encoding="utf-8")
    listed = re.search(r"Quality one of: ([^.]*)\.", text).group(1).split()
    assert listed == chords.DECODED


def test_chord_reader_reads_and_writes_only():
    head = AGENT.read_text(encoding="utf-8").split("---")[1]
    for line in ("name: chord-reader", "tools: Read, Write", "model: opus"):
        assert re.search(rf"^{line}$", head, re.M), line
    assert "chordotomy:chord-reader" in (READ_CHORDS / "SKILL.md").read_text(encoding="utf-8")


def test_read_chords_templates_quote_no_path_in_double_quotes():
    for path in (READ_CHORDS / "SKILL.md", READ_CHORDS / "references" / "commands.md"):
        assert '"<' not in path.read_text(encoding="utf-8"), path.name
