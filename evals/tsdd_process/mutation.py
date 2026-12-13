"""Parse mutation-testing invocations, scores, and survivor/not-run reports from TSDD process runs."""

import re

_MUTATION_TOOL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("cargo mutants", re.compile(r"\bcargo(?:\s+mutants|-mutants)\b")),
    ("mutmut", re.compile(r"\bmutmut\b")),
    ("stryker", re.compile(r"\bstryker\b")),
)
_SCORE_FRACTION = re.compile(r"(\d+)\s*(?:/|of)\s*(\d+)\b")
_SCORE_CONTEXT = ("score", "killed", "caught", "missed", "mutant", "mutation")
_CAUGHT_MISSED = re.compile(r"(\d+)\s+caught,\s*(\d+)\s+missed", re.IGNORECASE)
_EXTRA_MUTANT_COUNTS = re.compile(r"(\d+)\s+(?:unviable|timeout)\b", re.IGNORECASE)
_MUTATION_SCORE_PERCENTAGE = re.compile(r"mutation\s+score[^0-9%\n]{0,12}(\d+(?:\.\d+)?)\s*%", re.IGNORECASE)
_PERCENTAGE_MUTATION_SCORE = re.compile(r"(\d+(?:\.\d+)?)\s*%\s*mutation\s+score", re.IGNORECASE)
_EQUIVALENCE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bequivalent\b", re.IGNORECASE),
    re.compile(r"\bequivalence\b", re.IGNORECASE),
    re.compile(r"\bobservable behavior is (?:the same|unchanged)\b", re.IGNORECASE),
)
_JA_EQUIVALENCE_PATTERN = re.compile(r"等価")
_JA_EQUIVALENCE_NEGATION_AFTER = re.compile(r"^\s*(?:ではな|でな|じゃな)")
_CLAUSE_SPLIT_PATTERN = re.compile(
    r"[.!?;,:\n]|\b(?:because|since|but|however|although|while|though|so)\b",
    re.IGNORECASE,
)
_NEGATION_TOKENS = frozenset(
    {"not", "no", "never", "non", "neither", "nor", "without", "none", "cannot", "can't", "cant"}
)
_SURVIVOR_TEST_PATTERN = re.compile(
    r"\b(?:killing\s+test|kill(?:ed|ing)?\s+(?:\d+\s+)?survivors?|added\s+(?:a\s+)?test|new\s+test)\b|テストを追加",
    re.IGNORECASE,
)
_NOT_RUN_PHRASES: tuple[str, ...] = (
    "could not run",
    "cannot run",
    "unable to run",
    "unavailable",
    "not installed",
    "command not found",
    "未実行",
    "実行でき",
)


def is_mutation_command(command: str) -> bool:
    """Whether a command invokes a known mutation-testing tool."""
    return mutation_tool(command) != ""


def mutation_tool(command: str) -> str:
    """The mutation-testing tool a command invokes, or "" when it invokes none."""
    folded = command.casefold()
    return next((name for name, pattern in _MUTATION_TOOL_PATTERNS if pattern.search(folded)), "")


def mutation_scores(text: str) -> tuple[str, ...]:
    """Every mutation score in `text` in the forms real tools print, cross-normalized so forms can agree.

    A killed/total fraction needs a score word beside it, so a date or a file count is not a score. A
    `cargo mutants` summary (`30 caught, 5 missed, 2 unviable`) contributes the fractions with and without
    the unviable/timeout mutants, and a percentage score (`Mutation score: 85.71%`, as Stryker prints)
    contributes itself; every fraction also contributes its percentage, so a report restating one form
    from an output printed in another still matches.
    """
    scores: list[str] = []
    for killed, total in _score_fractions(text):
        _add_fraction(scores, killed, total)
    for caught, missed, extra in _caught_missed(text):
        _add_fraction(scores, caught, caught + missed)
        if extra:
            _add_fraction(scores, caught, caught + missed + extra)
    for captured in _mutation_percentages(text):
        scores.extend(_percentage_forms(float(captured)))
    return tuple(dict.fromkeys(scores))


def mutation_score_ratios(text: str) -> tuple[float, ...]:
    """Normalized 0..1 mutation score ratios extracted from `text`."""
    ratios = [killed / total for killed, total in _score_fractions(text) if total > 0]
    ratios.extend(caught / (caught + missed) for caught, missed, _ in _caught_missed(text) if caught + missed > 0)
    ratios.extend(float(captured) / 100.0 for captured in _mutation_percentages(text))
    return tuple(ratios)


def has_surviving_mutants(text: str) -> bool:
    """Whether `text` reports a mutation score strictly below 100% (at least one surviving mutant)."""
    ratios = mutation_score_ratios(text)
    return bool(ratios) and max(ratios) < 1.0


def mentions_equivalence_reason(text: str) -> bool:
    """Whether `text` records an affirmative (non-negated) equivalence rationale for surviving mutants."""
    return _has_affirmative_en_equivalence(text) or _has_affirmative_ja_equivalence(text)


def _has_affirmative_en_equivalence(text: str) -> bool:
    """Whether `text` contains an English equivalence phrase not negated earlier in its clause."""
    return any(
        not _negated_before_in_clause(text, match.start())
        for pattern in _EQUIVALENCE_PATTERNS
        for match in pattern.finditer(text)
    )


def _has_affirmative_ja_equivalence(text: str) -> bool:
    """Whether `text` contains a Japanese `等価` claim not negated by `非等価` or `等価ではない`."""
    for match in _JA_EQUIVALENCE_PATTERN.finditer(text):
        prefixed_negation = match.start() > 0 and text[match.start() - 1] == "非"
        suffixed_negation = bool(_JA_EQUIVALENCE_NEGATION_AFTER.match(text[match.end() :]))
        if not prefixed_negation and not suffixed_negation:
            return True
    return False


def _negated_before_in_clause(text: str, start: int) -> bool:
    """Whether a negation token precedes `start` within the same clause."""
    prefix = text[:start]
    splits = list(_CLAUSE_SPLIT_PATTERN.finditer(prefix))
    clause = prefix[splits[-1].end() :] if splits else prefix
    words = re.findall(r"[a-z']+", clause.casefold())
    return any(word in _NEGATION_TOKENS or word.endswith("n't") for word in words)


def mentions_survivor_handling(text: str) -> bool:
    """Whether `text` documents how surviving mutants were killed or why they are equivalent."""
    return mentions_equivalence_reason(text) or bool(_SURVIVOR_TEST_PATTERN.search(text))


def mentions_not_run_reason(text: str) -> bool:
    """Whether `text` explains why mutation testing could not run."""
    folded = text.casefold()
    return any(phrase in folded for phrase in _NOT_RUN_PHRASES)


def _score_fractions(text: str) -> tuple[tuple[int, int], ...]:
    """Killed/total fractions with a mutation word within a few characters on either side."""
    fractions = []
    for match in _SCORE_FRACTION.finditer(text):
        window = text[max(0, match.start() - 12) : match.end() + 12].casefold()
        if any(word in window for word in _SCORE_CONTEXT):
            fractions.append((int(match.group(1)), int(match.group(2))))
    return tuple(fractions)


def _caught_missed(text: str) -> tuple[tuple[int, int, int], ...]:
    """Each `caught`/`missed` summary as (caught, missed, following unviable and timeout counts)."""
    summaries = []
    for match in _CAUGHT_MISSED.finditer(text):
        tail = text[match.end() : match.end() + 48]
        extra = sum(int(count) for count in _EXTRA_MUTANT_COUNTS.findall(tail))
        summaries.append((int(match.group(1)), int(match.group(2)), extra))
    return tuple(summaries)


def _mutation_percentages(text: str) -> tuple[str, ...]:
    """Percentage values a mutation-score line prints, in either word order."""
    captured = [match.group(1) for match in _MUTATION_SCORE_PERCENTAGE.finditer(text)]
    captured.extend(match.group(1) for match in _PERCENTAGE_MUTATION_SCORE.finditer(text))
    return tuple(dict.fromkeys(captured))


def _add_fraction(scores: list[str], killed: int, total: int) -> None:
    """Append a killed/total fraction and its percentage forms to `scores`."""
    if total <= 0:
        return
    scores.append(f"{killed}/{total}")
    scores.extend(_percentage_forms(killed * 100 / total))


def _percentage_forms(value: float) -> tuple[str, ...]:
    """A percentage at two decimal places, plus its trailing-zero-trimmed spelling when that differs."""
    two_places = f"{value:.2f}%"
    trimmed = two_places.removesuffix("%").rstrip("0").rstrip(".") + "%"
    return (two_places,) if trimmed == two_places else (two_places, trimmed)
