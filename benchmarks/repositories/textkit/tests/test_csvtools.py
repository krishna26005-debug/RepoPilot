from textkit.csvtools import parse_csv, parse_row


def test_simple_row():
    assert parse_row("a,b,c") == ["a", "b", "c"]


def test_quoted_comma():
    assert parse_row('"a,b",c') == ["a,b", "c"]


def test_parse_csv_skips_blank():
    assert parse_csv("a,b\n\nc,d") == [["a", "b"], ["c", "d"]]
