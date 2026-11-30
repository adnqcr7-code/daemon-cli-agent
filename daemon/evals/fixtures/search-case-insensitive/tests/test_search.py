from src.search import search


def test_search_ignores_case():
    assert search(["Apple", "banana"], "APPLE") == ["Apple"]


def test_search_no_match():
    assert search(["Apple"], "pear") == []
