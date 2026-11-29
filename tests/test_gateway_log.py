import json
import sqlite3

import httpx
import pytest

from core import events, gateway

KEY = "sk-thisisthesecretkey1234"


@pytest.fixture
def temp_db(monkeypatch, tmp_path):
    conn = sqlite3.connect(tmp_path / "test.db")
    events.create_table(conn)
    monkeypatch.setattr(events, "db", conn)
    monkeypatch.setattr(gateway.keyring, "get_password", lambda *a: KEY)
    return conn


def rows(conn):
    out = []
    for id_, kind, payload, parent in conn.execute(
            "SELECT id, kind, payload, parent_id FROM events ORDER BY id"):
        out.append({"id": id_, "kind": kind, "payload": json.loads(payload),
                    "parent_id": parent})
    return out


class FakeResponse:
    def __init__(self, data, status=200):
        self.data, self.status = data, status

    def raise_for_status(self):
        if self.status >= 400:
            req = httpx.Request("POST", "https://example.invalid")
            raise httpx.HTTPStatusError("boom", request=req,
                                        response=httpx.Response(self.status, request=req))

    def json(self):
        return self.data


REPLY = {
    "provider": "DeepInfra",
    "choices": [{"finish_reason": "stop",
                 "message": {"role": "assistant", "content": "hi Jash",
                             "reasoning": "user greeted me"}}],
    "usage": {"prompt_tokens": 12, "completion_tokens": 3},
}


def test_request_is_logged_before_the_call_and_redacted(temp_db, monkeypatch):
    seen = {}

    def fake_post(url, **kw):
        seen["kinds_at_call_time"] = [r["kind"] for r in rows(temp_db)]
        return FakeResponse(REPLY)

    monkeypatch.setattr(gateway.httpx, "post", fake_post)
    gateway.ask([{"role": "user", "content": "card 4111 1111 1111 1111"}], parent_id=7)

    assert seen["kinds_at_call_time"] == ["model_request"]
    req = rows(temp_db)[0]
    assert req["parent_id"] == 7
    assert req["payload"]["messages"] == [{"role": "user", "content": "card [CARD]"}]
    assert req["payload"]["model"] == gateway.MODEL


def test_response_keeps_raw_message_and_points_at_its_request(temp_db, monkeypatch):
    monkeypatch.setattr(gateway.httpx, "post", lambda url, **kw: FakeResponse(REPLY))
    assert gateway.ask([{"role": "user", "content": "hello"}], parent_id=7) == "hi Jash"

    req, call = rows(temp_db)
    assert call["kind"] == "model_call"
    assert call["parent_id"] == 7
    assert call["payload"]["request_id"] == req["id"]
    assert call["payload"]["message"]["reasoning"] == "user greeted me"
    assert call["payload"]["finish_reason"] == "stop"
    assert call["payload"]["provider"] == "DeepInfra"
    assert call["payload"]["usage"]["prompt_tokens"] == 12


def test_failed_call_is_logged_with_its_parent_and_reraised(temp_db, monkeypatch):
    monkeypatch.setattr(gateway.httpx, "post", lambda url, **kw: FakeResponse({}, 500))
    with pytest.raises(httpx.HTTPStatusError):
        gateway.ask([{"role": "user", "content": "hello"}], parent_id=7)

    req, err = rows(temp_db)
    assert err["kind"] == "model_error"
    assert err["parent_id"] == 7
    assert err["payload"]["request_id"] == req["id"]


def test_key_is_never_written_to_the_log(temp_db, monkeypatch):
    monkeypatch.setattr(gateway.httpx, "post", lambda url, **kw: FakeResponse({}, 500))
    with pytest.raises(httpx.HTTPStatusError):
        gateway.ask([{"role": "user", "content": "hello"}])
    monkeypatch.setattr(gateway.httpx, "post", lambda url, **kw: FakeResponse(REPLY))
    gateway.ask([{"role": "user", "content": "hello"}])

    dump = " ".join(p for (p,) in temp_db.execute("SELECT payload FROM events"))
    assert KEY not in dump
