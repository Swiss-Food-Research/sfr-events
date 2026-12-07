"""The monday client waits and asks again when monday does not answer, and gives up after five tries."""
import pytest
import requests

from sync import monday


class _Ok:
    status_code = 200

    def raise_for_status(self):
        pass

    def json(self):
        return {"data": {"me": {"id": 1}}}


def test_timeout_is_retried(monkeypatch):
    calls = []

    def post(*a, **k):
        calls.append(1)
        if len(calls) < 3:
            raise requests.ReadTimeout("monday too slow")
        return _Ok()

    monkeypatch.setattr(monday.requests, "post", post)
    monkeypatch.setattr(monday.time, "sleep", lambda s: None)
    assert monday.Monday("t").gql("query { me { id } }") == {"me": {"id": 1}}
    assert len(calls) == 3


def test_gives_up_after_five_timeouts(monkeypatch):
    calls = []

    def post(*a, **k):
        calls.append(1)
        raise requests.ConnectionError("no route")

    monkeypatch.setattr(monday.requests, "post", post)
    monkeypatch.setattr(monday.time, "sleep", lambda s: None)
    with pytest.raises(requests.ConnectionError):
        monday.Monday("t").gql("query { me { id } }")
    assert len(calls) == 5
