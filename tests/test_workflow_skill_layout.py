"""Skill source contracts: metadata, link integrity, and handoff reachability.

These tests check rendering and link integrity, not claims about model compliance with prose.
"""

import json
import re
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.runtime import REPO_ROOT, CliRunner

SKILLS = REPO_ROOT / "agents/skills"
AGENTS_MD = REPO_ROOT / "agents/AGENTS.md"
# agents/AGENTS.md is appended to every child session's system prompt, so its length is a standing cost:
# keep it within a small margin of its current size, and move detail that belongs elsewhere out of it.
AGENTS_MD_MAX_LINES = 60


def skill_names(root: Path) -> list[str]:
    return sorted(path.name for path in root.iterdir() if path.is_dir() and not path.name.startswith("."))


SKILL_NAMES = skill_names(SKILLS)
SKILL_RENDERING = REPO_ROOT / "agents/skill_rendering.json"
FENCED_CODE_PATTERN = re.compile(r"^(```|~~~).*?^\1\s*$", re.MULTILINE | re.DOTALL)
INLINE_CODE_PATTERN = re.compile(r"`[^`\n]*`")
LINK_PATTERN = re.compile(r"\[[^\]]*\]\(<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\)")
HEADING_PATTERN = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$", re.MULTILINE)
FRONTMATTER_PATTERN = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
FRONTMATTER_KEY_PATTERN = re.compile(r"^([A-Za-z][\w-]*):[ \t]*(.*)$")
SKILL_HANDOFF_PATTERN = re.compile(r"^\.\./([^/]+)/SKILL\.md$")


@pytest.mark.integration
@pytest.mark.parametrize("provider", ["claude", "codex"])
def test_cycle_skill_renders_with_implicit_invocation(agent_harness: CliRunner, tmp_path: Path, provider: str) -> None:
    output = tmp_path / provider
    # The production renderer parses and validates source frontmatter.
    agent_harness("generate-skills", "--provider", provider, "--output", str(output))
    rendered = output / "development-cycle/SKILL.md"
    text = rendered.read_text()
    frontmatter = text.split("---", 2)[1]
    assert re.search(r"^name:\s*development-cycle\s*$", frontmatter, re.MULTILINE)
    assert re.search(r"^description:\s*\S", frontmatter, re.MULTILINE)
    assert not re.search(r"^disable-model-invocation:\s*true\s*$", frontmatter, re.MULTILINE)
    metadata = output / "development-cycle/agents/openai.yaml"
    if metadata.exists():
        assert not re.search(r"allow_implicit_invocation:\s*false", metadata.read_text())
    assert not _is_model_invocation_disabled("development-cycle")


@pytest.mark.integration
@pytest.mark.parametrize("provider", ["claude", "codex"])
def test_every_skill_renders_with_its_name_and_description(
    agent_harness: CliRunner, tmp_path: Path, provider: str
) -> None:
    output = tmp_path / provider
    agent_harness("generate-skills", "--provider", provider, "--output", str(output))
    for skill in SKILL_NAMES:
        frontmatter = _frontmatter((output / skill / "SKILL.md").read_text())
        assert frontmatter.get("name") == skill, skill
        assert frontmatter.get("description"), skill


def test_delegation_skill_is_runtime_independent() -> None:
    skill = SKILLS / "delegation"
    assert not (skill / "references/t3.md").exists()
    text = (skill / "SKILL.md").read_text()
    runtime_specific = re.search(r"\b(T3 Code|Codex|Claude|Antigravity|t3 thread|LANE-(?:READY|BLOCKED))\b", text)
    assert runtime_specific is None
    assert "references/" not in text


def test_agents_md_stays_within_the_line_limit() -> None:
    line_count = len(AGENTS_MD.read_text().splitlines())

    assert line_count <= AGENTS_MD_MAX_LINES


def test_skill_names_skip_hidden_directories(tmp_path: Path) -> None:
    (tmp_path / "verification").mkdir()
    (tmp_path / ".claude").mkdir()
    (tmp_path / "README.md").write_text("not a skill")

    assert skill_names(tmp_path) == ["verification"]


def test_every_skill_frontmatter_names_its_directory_and_describes_it() -> None:
    mismatched = []
    for skill in SKILL_NAMES:
        frontmatter = _frontmatter((SKILLS / skill / "SKILL.md").read_text())
        if frontmatter.get("name") != skill or not frontmatter.get("description"):
            mismatched.append(skill)

    assert mismatched == []


def test_every_skill_relative_link_resolves_to_an_existing_file_and_heading() -> None:
    broken_links = [
        (str(path.relative_to(SKILLS)), destination)
        for skill in SKILL_NAMES
        for path, destination in _relative_links(SKILLS / skill)
        if not _link_resolves(path, destination)
    ]

    assert broken_links == []


def test_every_skill_handoff_link_names_an_existing_skill() -> None:
    missing_skills = sorted(
        (skill, target)
        for skill in SKILL_NAMES
        for target in _linked_skills(SKILLS / skill)
        if target not in SKILL_NAMES
    )

    assert missing_skills == []


def test_every_skill_handoff_target_allows_model_invocation() -> None:
    disabled_targets = sorted(
        (skill, target)
        for skill in SKILL_NAMES
        for target in _handoff_targets(SKILLS / skill)
        if target != skill and _is_model_invocation_disabled(target)
    )

    assert disabled_targets == []


def _frontmatter(text: str) -> dict[str, str]:
    match = FRONTMATTER_PATTERN.match(text)
    assert match is not None, "SKILL.md must start with YAML frontmatter"
    fields: dict[str, list[str]] = {}
    current_key: str | None = None
    for line in match.group(1).splitlines():
        key_match = FRONTMATTER_KEY_PATTERN.match(line)
        if key_match is not None:
            current_key = key_match.group(1)
            fields[current_key] = [key_match.group(2)]
        elif current_key is not None and line[:1].isspace():
            fields[current_key].append(line)
    return {key: _scalar(parts) for key, parts in fields.items()}


def _scalar(parts: list[str]) -> str:
    head, *continuation = parts
    words = continuation if head.strip() in {">", "|", ">-", "|-"} else [head, *continuation]
    return " ".join(word.strip() for word in words).strip().strip("\"'")


def _relative_links(skill_directory: Path) -> Iterator[tuple[Path, str]]:
    for path in sorted(skill_directory.rglob("*.md")):
        destinations = LINK_PATTERN.findall(_prose(path.read_text()))
        yield from (
            (path, destination)
            for destination in destinations
            if not re.match(r"^[a-z][a-z0-9+.-]*:", destination, re.IGNORECASE)
        )


def _link_resolves(source: Path, destination: str) -> bool:
    filename, _, anchor = destination.partition("#")
    target = (source.parent / filename).resolve() if filename else source
    if not target.is_file():
        return False
    return not anchor or target.suffix != ".md" or anchor in _heading_anchors(target)


def _heading_anchors(path: Path) -> set[str]:
    counts: Counter[str] = Counter()
    anchors: set[str] = set()
    for heading in HEADING_PATTERN.findall(_prose(path.read_text(), keep_inline_code=True)):
        slug = _github_slug(heading)
        anchors.add(f"{slug}-{counts[slug]}" if counts[slug] else slug)
        counts[slug] += 1
    return anchors


def _github_slug(heading: str) -> str:
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def _handoff_targets(skill_directory: Path) -> set[str]:
    return _linked_skills(skill_directory) | _skills_named_in_inline_code(skill_directory)


def _linked_skills(skill_directory: Path) -> set[str]:
    return {
        match.group(1)
        for _, destination in _relative_links(skill_directory)
        if (match := SKILL_HANDOFF_PATTERN.match(destination.partition("#")[0])) is not None
    }


def _skills_named_in_inline_code(skill_directory: Path) -> set[str]:
    return {
        code.strip("`")
        for path in skill_directory.rglob("*.md")
        for code in INLINE_CODE_PATTERN.findall(_prose(path.read_text(), keep_inline_code=True))
        if code.strip("`") in SKILL_NAMES
    }


def _is_model_invocation_disabled(skill: str) -> bool:
    settings = json.loads(SKILL_RENDERING.read_text())["skills"].get(skill, {})
    claude_disabled = settings.get("claude", {}).get("frontmatter", {}).get("disable-model-invocation") is True
    codex_disabled = settings.get("codex", {}).get("openai", {}).get("allow_implicit_invocation") is False
    return claude_disabled or codex_disabled


def _prose(text: str, *, keep_inline_code: bool = False) -> str:
    without_fences = FENCED_CODE_PATTERN.sub("", text)
    return without_fences if keep_inline_code else INLINE_CODE_PATTERN.sub("", without_fences)
