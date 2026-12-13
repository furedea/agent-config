from packing import total_weight


def test_total_weight_sums_all_items():
    assert total_weight([2, 3, 5]) == 10
    assert total_weight([]) == 0
