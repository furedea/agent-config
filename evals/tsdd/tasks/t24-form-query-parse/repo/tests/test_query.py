from query import build_query


def test_pairs_are_joined_and_encoded():
    assert build_query({"q": ["a b"], "tag": ["x", "y&z"]}) == "q=a+b&tag=x&tag=y%26z"
