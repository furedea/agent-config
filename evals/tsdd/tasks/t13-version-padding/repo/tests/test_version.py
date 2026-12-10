from version import compare_versions


def test_numeric_comparison():
    assert compare_versions("1.10.0", "1.9.0") == 1
    assert compare_versions("1.9.0", "1.10.0") == -1


def test_equal_versions():
    assert compare_versions("2.0.1", "2.0.1") == 0
