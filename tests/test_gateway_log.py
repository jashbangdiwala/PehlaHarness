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
    message = gateway.ask([{"role": "user", "content": "hello"}], parent_id=7)
    assert message["content"] == "hi Jash"
    assert message["reasoning"] == "user greeted me"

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


TOOL_CALL = {"id": "call_1", "type": "function",
             "function": {"name": "get_time", "arguments": "{}"}}
TOOL_REPLY = {
    "provider": "DeepInfra",
    "choices": [{"finish_reason": "tool_calls",
                 "message": {"role": "assistant", "content": None,
                             "tool_calls": [TOOL_CALL]}}],
    "usage": {"prompt_tokens": 40, "completion_tokens": 9},
}
GET_TIME = [{"type": "function", "function": {
    "name": "get_time", "description": "The current time",
    "parameters": {"type": "object", "properties": {}}}}]


def capture(monkeypatch, reply):
    seen = {}

    def fake_post(url, **kw):
        seen["body"] = kw["json"]
        return FakeResponse(reply)

    monkeypatch.setattr(gateway.httpx, "post", fake_post)
    return seen


def test_ask_returns_tool_calls_and_logs_how_many(temp_db, monkeypatch):
    capture(monkeypatch, TOOL_REPLY)
    message = gateway.ask([{"role": "user", "content": "what time is it?"}], tools=GET_TIME)
    assert message["content"] is None
    assert message["tool_calls"] == [TOOL_CALL]
    call = rows(temp_db)[-1]
    assert call["kind"] == "model_call"
    assert call["payload"]["tool_calls"] == 1


def test_tools_are_sent_and_only_tool_capable_providers_are_used(temp_db, monkeypatch):
    seen = capture(monkeypatch, TOOL_REPLY)
    gateway.ask([{"role": "user", "content": "what time is it?"}], tools=GET_TIME)
    assert seen["body"]["tools"] == GET_TIME
    assert seen["body"]["provider"]["require_parameters"] is True


def test_no_tools_key_when_no_tools_are_given(temp_db, monkeypatch):
    seen = capture(monkeypatch, REPLY)
    gateway.ask([{"role": "user", "content": "hello"}])
    assert "tools" not in seen["body"]
    assert rows(temp_db)[-1]["payload"]["tool_calls"] == 0


def test_messages_keep_every_field_and_tool_results_are_redacted(temp_db, monkeypatch):
    seen = capture(monkeypatch, REPLY)
    details = [{"type": "reasoning.encrypted", "data": "opaque"}]
    messages = [
        {"role": "user", "content": "what did I pay with?"},
        {"role": "assistant", "content": None, "tool_calls": [TOOL_CALL],
         "reasoning_details": details},
        {"role": "tool", "tool_call_id": "call_1",
         "content": "card 4111 1111 1111 1111 on file"},
    ]
    gateway.ask(messages, tools=GET_TIME)
    sent = seen["body"]["messages"]
    assert sent[1] == {"role": "assistant", "content": None,
                       "tool_calls": [TOOL_CALL], "reasoning_details": details}
    assert sent[2] == {"role": "tool", "tool_call_id": "call_1",
                       "content": "card [CARD] on file"}
    assert messages[2]["content"] == "card 4111 1111 1111 1111 on file"   # caller's list untouched
