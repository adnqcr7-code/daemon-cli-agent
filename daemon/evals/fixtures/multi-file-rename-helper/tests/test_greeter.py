from src.greeter import greet
from src.names import clean_name


def test_clean_name_title_cases():
    assert clean_name("  ada lovelace ") == "Ada Lovelace"


def test_greet_uses_clean_name():
    assert greet("ada") == "Hello, Ada!"
