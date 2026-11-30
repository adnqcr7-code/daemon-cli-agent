from src.validate import is_valid_email


def test_domain_without_tld_is_invalid():
    assert is_valid_email("a@b") is False


def test_normal_address_is_valid():
    assert is_valid_email("a@b.com") is True


def test_missing_at_is_invalid():
    assert is_valid_email("ab.com") is False
