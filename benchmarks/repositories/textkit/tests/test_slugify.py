from textkit.slugify import slugify


def test_basic():
    assert slugify("Hello World") == "hello-world"


def test_accents():
    assert slugify("Café Déjà") == "cafe-deja"


def test_max_length():
    assert len(slugify("a" * 80)) == 50
