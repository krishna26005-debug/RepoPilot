from taskboard.handlers import create_task, delete_task, get_task, list_tasks


def test_get_existing_task(store):
    resp = get_task(store, 1)
    assert resp.status == 200
    assert resp.body["title"] == "Write docs"


def test_create_task(store):
    resp = create_task(store, {"title": "New", "priority": 4})
    assert resp.status == 201
    assert resp.body["id"] == 4


def test_create_task_missing_title(store):
    assert create_task(store, {"priority": 2}).status == 422


def test_list_all(store):
    resp = list_tasks(store, {})
    assert resp.status == 200
    assert resp.body["total"] == 3


def test_delete(store):
    assert delete_task(store, 2).status == 204
    assert delete_task(store, 2).status == 404
