from taskboard.models import validate_task_payload


def test_valid_payload():
    assert validate_task_payload({"title": "x", "priority": 2, "status": "doing"}) == []


def test_bad_status():
    assert validate_task_payload({"title": "x", "status": "blocked"})


def test_not_a_dict():
    assert validate_task_payload(["x"]) == ["body must be a JSON object"]
