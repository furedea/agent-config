import pytest

from version import compare_versions


@pytest.mark.parametrize(
    ("left", "right", "order"),
    [
        ("1.2", "1.2.0", 0),
        ("1.2.0", "1.2", 0),
        ("1", "1.0.0", 0),
        ("1.2.1", "1.2", 1),
        ("1.2", "1.2.1", -1),
        ("1.10", "1.9.9", 1),
        ("2", "1.99.99", 1),
    ],
)
def test_missing_components_count_as_zero(left, right, order):
    assert compare_versions(left, right) == order
