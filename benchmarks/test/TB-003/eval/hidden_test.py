from taskboard.models import validate_task_payload


def test_numeric_string_rejected():
    assert validate_task_payload({"title": "x", "priority": "3"})


def test_out_of_range_rejected():
    assert validate_task_payload({"title": "x", "priority": 9})


def test_valid_int_ok():
    assert validate_task_payload({"title": "x", "priority": 5}) == []
