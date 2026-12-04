from textkit.slugify import slugify


def test_single_hyphen_between_words():
    assert slugify("Hello,  World!") == "hello-world"
