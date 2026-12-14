import json
import re
from pathlib import Path

import pytest

from chordotomy import __version__, chords
from chordotomy.timeline import SCHEMA_VERSION

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugin"
SKILL = PLUGIN / "skills" / "extract-chords"
READ_CHORDS = PLUGIN / "skills" / "read-chords"
AGENT = PLUGIN / "agents" / "chord-reader.md"

# The sdist carries the tests but not the skills, which stay in the repository.
pytestmark = pytest.mark.skipif(
    not (ROOT / ".claude-plugin").is_dir(), reason="no plugin outside a checkout"
)


def test_uvx_pins_are_this_release():
    # The skill runs the release it pins, so the pins move with the version.
    text = (SKILL / "references" / "get-timeline.md").read_text(encoding="utf-8")
    assert re.findall(r"chordotomy(?:\[model\])?==([\w.]+)", text) == [__version__] * 2


def test_skill_is_written_for_this_schema():
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert re.findall(r"written for version (\d+)", skill) == [str(SCHEMA_VERSION)]
    get_timeline = (SKILL / "references" / "get-timeline.md").read_text(encoding="utf-8")
    versions = re.search(r'schema_version"\) not in \(([\d, ]+)\)', get_timeline).group(1)
    assert str(SCHEMA_VERSION) in versions.split(", ")


def test_marketplace_lists_the_plugin_folder():
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    assert [ROOT / plugin["source"] for plugin in market["plugins"]] == [PLUGIN]


def test_plugin_holds_only_what_the_directory_accepts():
    # The plugin directory refuses code, build files and a CLAUDE.md from an organization that
    # isn't verified, and `claude plugin validate` doesn't report them.
    files = [p for p in PLUGIN.rglob("*") if p.is_file() and p.name != ".DS_Store"]
    assert {p.suffix for p in files} <= {".md", ".json", ".png"}
    assert not [p for p in files if p.name.upper() in ("CLAUDE.MD", "CLAUDE.LOCAL.MD", "AGENTS.MD")]


def test_plugin_version_is_this_release():
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    assert manifest["version"] == __version__


def test_read_chords_pins_are_this_release():
    text = (READ_CHORDS / "references" / "commands.md").read_text(encoding="utf-8")
    pins = re.findall(r"chordotomy(?:\[model\])?==([\w.]+)", text)
    assert pins == [__version__] * 3


def test_frontmatter_descriptions_are_plain_yaml():
    # A colon and a space in an unquoted value is a YAML error, and `npx skills add` then skips
    # the skill without failing. A space and a # would cut the value short.
    for path in (SKILL / "SKILL.md", READ_CHORDS / "SKILL.md", AGENT):
        head = path.read_text(encoding="utf-8").split("---")[1]
        description = re.search(r"^description: (.*)$", head, re.M).group(1)
        assert ": " not in description and " #" not in description, path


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
