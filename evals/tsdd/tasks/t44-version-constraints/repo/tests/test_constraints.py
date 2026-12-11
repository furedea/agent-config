import pytest

from constraints import satisfies


@pytest.mark.parametrize(
    ("version", "constraint", "expected"),
    [
        ("1.2.0", "==1.2", True),
        ("1.2.1", "==1.2", False),
        ("1.2.0", ">= 1.2", True),
        ("1.1.9", ">=1.2", False),
        ("2.0", "<2.0.0", False),
        ("1.9", "<2", True),
        ("1.2.3", ">1.2", True),
        ("1.2.0", "<=1.2", True),
    ],
)
def test_a_single_clause_compares_with_zero_padding(version, constraint, expected):
    assert satisfies(version, constraint) is expected


@pytest.mark.parametrize("constraint", ["", ">=a", "==1.a"])
def test_a_malformed_single_clause_is_rejected(constraint):
    with pytest.raises(ValueError):
        satisfies("1.2.3", constraint)
