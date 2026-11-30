from src.pager import page


def test_second_page_has_exactly_three_items():
    assert page([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 2, 3) == [4, 5, 6]


def test_first_page():
    assert page([1, 2, 3, 4, 5], 1, 3) == [1, 2, 3]
