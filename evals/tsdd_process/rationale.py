"""Whether a report text cites a changed requirement source with an unnegated rationale."""

import re

_SENTENCE_SPLIT = re.compile(r"(?:[.!?](?:\s+|$)|[。\uff01\uff1f]+|\n+)")
_JA_CLAUSE_SPLIT = re.compile(r"[、,;\uff1b]")
_RATIONALE_CLAUSE_END = re.compile(r"[,;\uff1b]")
_RATIONALE_EN_PATTERN = re.compile(
    r"\b(?:changed|updated|revised|raised|lowered|"
    r"because|according\s+to|due\s+to|per|justif\w*|rationale|reason|now\s+requires?)\b",
    re.IGNORECASE,
)
_RATIONALE_JA_PATTERN = re.compile(
    r"(?:要件|仕様)(?:の|が)?(?:変更|改訂|更新|引き上げ|引き下げ)"
    r"|(?:変更|改訂|更新|引き上げ|引き下げ)(?:され|られ|に伴い|により|のため|を受け)"
    r"|に基づ(?:き|いて)|を(?:根拠|理由)|(?:根拠|理由)(?:として|に)|に合わせて"
)
_RATIONALE_JA_NEGATED = re.compile(
    r"(?:変更|改訂|更新)(?:されてい?ない|なし|しない|ではない|でない)"
    r"|変わってい?ない|ではない|でない|基づかない|根拠(?:はない|がない|ではない)"
)
_RATIONALE_NEGATED_CHANGE = re.compile(
    r"\b(?:not|never)\s+(?:been\s+|be\s+)?(?:changed|updated|revised|raised|lowered|change|changes|update|updates)\b"
    r"|\b[a-z]+n't\s+(?:been\s+)?(?:changed|updated|revised|raised|lowered|change|changes|update|updates)\b"
    r"|\bno\s+(?:change|update|revision)\b",
    re.IGNORECASE,
)
_RATIONALE_NEGATION_TOKENS = frozenset(
    {"not", "no", "never", "neither", "nor", "without", "none", "cannot", "can't", "cant"}
)


def cites_requirement_change_rationale(text: str, source: str) -> bool:
    """Whether `source` appears in a sentence carrying an unnegated requirement-change rationale outside `source`."""
    folded_source = source.casefold()
    source_pattern = re.compile(re.escape(source), re.IGNORECASE)
    for sentence in _SENTENCE_SPLIT.split(text):
        if folded_source not in sentence.casefold():
            continue
        surrounding = source_pattern.sub("", sentence)
        if _has_affirmative_rationale(surrounding):
            return True
    return False


def _has_affirmative_rationale(text: str) -> bool:
    """Whether `text` states an unnegated English or Japanese requirement-change rationale."""
    return _has_affirmative_en_rationale(text) or any(
        _RATIONALE_JA_PATTERN.search(clause) and not _RATIONALE_JA_NEGATED.search(clause)
        for clause in _JA_CLAUSE_SPLIT.split(text)
    )


def _has_affirmative_en_rationale(text: str) -> bool:
    """Whether an English rationale cue is unnegated in its whole clause and the claim itself is not negated.

    A cue in an earlier clause must not hide a following negation (``the specification ... was not changed``),
    and an explicit ``not changed``/``not updated`` claim anywhere in the sentence contradicts the rationale
    even when a later clause contains a bare cue such as ``updated``.
    """
    if _RATIONALE_NEGATED_CHANGE.search(text):
        return False
    return any(not _en_clause_is_negated(text, match) for match in _RATIONALE_EN_PATTERN.finditer(text))


def _en_clause_is_negated(text: str, match: re.Match[str]) -> bool:
    """Whether the clause containing `match` contains a negation token anywhere, before or after the cue."""
    clause_start = max(text.rfind(separator, 0, match.start()) for separator in ",;\uff1b") + 1
    following = _RATIONALE_CLAUSE_END.search(text, match.end())
    clause_end = following.start() if following else len(text)
    words = re.findall(r"[a-z']+", text[clause_start:clause_end].casefold())
    return any(word in _RATIONALE_NEGATION_TOKENS or word.endswith("n't") for word in words)
