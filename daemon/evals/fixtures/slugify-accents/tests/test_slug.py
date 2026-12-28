from src.slug import slugify


def test_accents_are_transliterated():
    assert slugify("Café au lait") == "cafe-au-lait"


def test_plain_text():
    assert slugify("Hello World") == "hello-world"
