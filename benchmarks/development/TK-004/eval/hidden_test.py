from textkit.slugify import slugify


def test_many_separators():
    assert slugify("a -- b __ c") == "a-b-c"


def test_no_leading_trailing():
    assert slugify("  ** Title **  ") == "title"
