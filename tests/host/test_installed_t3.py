"""The installed T3 Code exposes exactly the tools agents/t3_tools.json classifies, at the version it names."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest
from tests.t3_policy import POLICY, classified_tools

pytestmark = pytest.mark.host
TOOL_NAME_PATTERN = re.compile(r"^\t([a-z][a-z0-9_]*): tool\(\[", re.MULTILINE)
NOT_INSTALLED = "T3 Code is not installed here; compare agents/t3_tools.json by hand when upgrading T3"
TOOL_DEFINITION_PATTERN = re.compile(r'^const \w+ = make\$\d+\("([a-z][a-z0-9_]*)", \{', re.MULTILINE)
TOOLS_TABLE_START = "const T3_MCP_TOOLS = {"
TOOLS_TABLE_END = "const T3_MCP_TOOL_NAMES"


def installed_t3_tool_names() -> set[str]:
    """Collect tool names from the installed T3 Code bundle; fail when `t3` is there but unreadable.

    The presentation table lists every tool T3 labels, and the server's own definitions list the tools it
    registers; their union catches a tool that appears in only one of them.
    """
    executable = shutil.which("t3")
    assert executable is not None
    completions = Path(executable).resolve().parents[1] / "share/zsh/site-functions/_t3"
    dist = completions.resolve().parents[3] / "libexec/t3code/apps/server/dist"
    sources = [bundle.read_text() for bundle in dist.glob("*.mjs")]
    tables = [source for source in sources if TOOLS_TABLE_START in source]
    definitions = [bundle.read_text() for bundle in dist.glob("server-*.mjs")]
    assert tables and definitions, "the T3 Code bundle layout changed; update installed_t3_tool_names"
    defined = {name for source in definitions for name in TOOL_DEFINITION_PATTERN.findall(source)}
    assert defined, "the T3 Code tool definitions changed shape; update TOOL_DEFINITION_PATTERN"
    table = tables[0].split(TOOLS_TABLE_START, 1)[1].split(TOOLS_TABLE_END, 1)[0]
    return set(TOOL_NAME_PATTERN.findall(table)) | defined


def test_every_tool_the_installed_t3_exposes_is_classified() -> None:
    if shutil.which("t3") is None:
        pytest.skip(NOT_INSTALLED)
    installed = installed_t3_tool_names()
    classified = set(classified_tools())
    assert (installed - classified, classified - installed) == (set(), set())


def test_the_installed_t3_is_the_version_the_classification_was_made_for() -> None:
    if shutil.which("t3") is None:
        pytest.skip(NOT_INSTALLED)
    output = subprocess.run(["t3", "--version"], check=True, capture_output=True, text=True, timeout=30).stdout
    assert output.strip().removeprefix("t3 v") == POLICY["t3_version"], "reclassify the tools, then update t3_version"
