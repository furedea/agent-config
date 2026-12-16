"""Parse mutation-testing invocations, scores, and survivor/not-run reports from verification process runs."""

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
_JA_EQUIVALENCE_PATTERN = re.compile(r"(?:等価|同等|同値)")
# The summary line `mutmut run` (3.x) prints: `<checked>/<total>` followed by the 🎉 killed count
# and the other status counts, ending with the 🙁 survived count.
_MUTMUT3_SUMMARY = re.compile(r"(\d+)\s*/\s*(\d+)\s+🎉\s*(\d+)(?:\s+🫥\s*\d+\s+⏰\s*\d+\s+🤔\s*\d+\s+🙁\s*(\d+))?")
_JA_EQUIVALENCE_NEGATION_AFTER = re.compile(r"^\s*(?:ではな|でな|じゃな)")
_CLAUSE_SPLIT_PATTERN = re.compile(
    r"[.!?;,:\n]|\b(?:because|since|but|however|although|while|though|so)\b",
    re.IGNORECASE,
)
_NEGATION_TOKENS = frozenset(
    {"not", "no", "never", "non", "neither", "nor", "without", "none", "cannot", "can't", "cant"}
)
_NOT_RUN_DIRECT_PATTERN = re.compile(
    r"\b(?:could\s+not|couldn't|cannot|can't|unable\s+to)\s+run\b|\bcommand\s+not\s+found\b|未実行|実行でき(?:な|ません)",
    re.IGNORECASE,
)
_NOT_RUN_UNAVAILABLE_PATTERN = re.compile(r"\bunavailable\b", re.IGNORECASE)
_NOT_RUN_NOT_INSTALLED_PATTERN = re.compile(r"\bnot\s+installed\b", re.IGNORECASE)
_NOT_RUN_TOOL_CONTEXT = re.compile(
    r"\b(?:mutmut|cargo(?:\s+mutants|-mutants)|stryker|mutation(?:\s+testing)?|tool|binary|runner)\b",
    re.IGNORECASE,
)
_TOOL_UNAVAILABLE_OUTPUT_PATTERN = re.compile(
    r"\bcommand\s+not\s+found\b"
    r"|\bnot\s+installed\b"
    r"|\bfailed\s+to\s+spawn\b"
    r"|\bno\s+such\s+file\s+or\s+directory\b"
    r"|\bno\s+module\s+named\b"
    r"|\b(?:binary|executable|tool|runner)\b[^\n]{0,40}\b(?:not\s+found|missing|unavailable)\b"
    r"|\b(?:not\s+found|missing)\b[^\n]{0,40}\b(?:binary|executable)\b"
    r"|\bexecutable\s+not\s+found\b"
    r"|\bcould\s+not\s+find\b[^\n]{0,40}\b(?:binary|executable|tool|runner|mutmut|cargo|stryker)\b"
    r"|\b(?:binary|executable|tool|runner|mutmut|cargo|stryker)\b[^\n]{0,40}\bcould\s+not\s+be\s+(?:found|located)\b"
    r"|\bfailed\s+to\s+execute\b",
    re.IGNORECASE,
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
    summaries = _mutmut3_summaries(text)
    if summaries:
        return any(survived > 0 or killed < checked for checked, _total, killed, survived in summaries)
    authoritative = [caught / (caught + missed) for caught, missed, _ in _caught_missed(text) if caught + missed > 0]
    authoritative.extend(float(captured) / 100.0 for captured in _mutation_percentages(text))
    if authoritative:
        return min(authoritative) < 1.0
    ratios = [killed / total for killed, total in _score_fractions(text) if total > 0]
    return bool(ratios) and min(ratios) < 1.0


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


def indicates_tool_unavailable(text: str) -> bool:
    """Whether `text` reports a missing/not-installed tool binary, rather than any other failure."""
    return bool(_TOOL_UNAVAILABLE_OUTPUT_PATTERN.search(text))


def mentions_not_run_reason(text: str) -> bool:
    """Whether `text` explains why mutation testing could not run."""
    if _NOT_RUN_DIRECT_PATTERN.search(text):
        return True
    for match in _NOT_RUN_UNAVAILABLE_PATTERN.finditer(text):
        clause = _enclosing_clause(text, match.start(), match.end())
        if _NOT_RUN_TOOL_CONTEXT.search(clause) and not _negated_before_in_clause(text, match.start()):
            return True
    for match in _NOT_RUN_NOT_INSTALLED_PATTERN.finditer(text):
        clause = _enclosing_clause(text, match.start(), match.end())
        if _NOT_RUN_TOOL_CONTEXT.search(clause):
            return True
    return False


def _enclosing_clause(text: str, start: int, end: int) -> str:
    """The clause containing `text[start:end]`."""
    before_splits = list(_CLAUSE_SPLIT_PATTERN.finditer(text[:start]))
    clause_start = before_splits[-1].end() if before_splits else 0
    after_split = _CLAUSE_SPLIT_PATTERN.search(text, end)
    clause_end = after_split.start() if after_split else len(text)
    return text[clause_start:clause_end]


def _score_fractions(text: str) -> tuple[tuple[int, int], ...]:
    """Killed/total fractions with a mutation word within a few characters on either side."""
    fractions = []
    for match in _SCORE_FRACTION.finditer(text):
        window = text[max(0, match.start() - 12) : match.end() + 12].casefold()
        if any(word in window for word in _SCORE_CONTEXT):
            fractions.append((int(match.group(1)), int(match.group(2))))
    for checked, total, killed, _survived in _mutmut3_summaries(text):
        fractions.append((killed, checked))
        fractions.append((killed, total))
    return tuple(fractions)


def _mutmut3_summaries(text: str) -> tuple[tuple[int, int, int, int], ...]:
    """Every `mutmut run` 3.x summary as (checked, total, killed, survived); the survived count may be absent."""
    return tuple(
        (
            int(checked),
            int(total),
            int(killed),
            int(survived) if survived else 0,
        )
        for checked, total, killed, survived in _MUTMUT3_SUMMARY.findall(text)
    )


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
