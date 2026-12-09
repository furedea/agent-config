from titles import title_case


def test_each_word_is_capitalized():
    assert title_case("hello world") == "Hello World"
