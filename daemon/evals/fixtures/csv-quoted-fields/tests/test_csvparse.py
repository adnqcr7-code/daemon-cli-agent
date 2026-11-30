from src.csvparse import parse_line


def test_quoted_comma_stays_in_one_field():
    assert parse_line('"a,b",c') == ["a,b", "c"]


def test_plain_fields():
    assert parse_line("a,b,c") == ["a", "b", "c"]
