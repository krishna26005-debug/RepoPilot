from taskboard.http import Request
from taskboard.router import dispatch


def test_route_not_found(store):
    assert dispatch(store, Request("GET", "/nope")).status == 404


def test_route_get_task(store):
    assert dispatch(store, Request("GET", "/tasks/1")).status == 200


def test_method_not_allowed(store):
    assert dispatch(store, Request("PUT", "/tasks")).status == 405
