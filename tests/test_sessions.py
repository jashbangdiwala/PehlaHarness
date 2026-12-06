import importlib
import sqlite3
import time

import keyring
import pytest

from agents.ea import agent
from core import events, sessions

MIN = 60


@pytest.fixture
def temp_db(monkeypatch, tmp_path):
    """Point the event log at an empty database in a temp folder."""
    conn = sqlite3.connect(tmp_path / "test.db")
    events.create_table(conn)
    monkeypatch.setattr(events, "db", conn)
    return conn


@pytest.fixture
def prompt(monkeypatch, tmp_path):
    path = tmp_path / "system.md"
    path.write_text("You are a test assistant.")
    monkeypatch.setattr(agent, "PROMPT_PATH", path)
    return path


@pytest.fixture
def sent(monkeypatch):
    """Replace the model with a fake that records every request."""
    calls = []

    def fake_ask(messages, parent_id=None):
        calls.append(messages)
        return {"role": "assistant", "content": f"reply {len(calls)}"}

    monkeypatch.setattr(agent, "ask", fake_ask)
    return calls


def starts(conn):
    return [r for (r,) in conn.execute(
        "SELECT json_extract(payload, '$.reason') FROM events "
        "WHERE kind = 'session_start' ORDER BY id")]


# ---------- core/sessions.py on its own ----------

def test_first_call_starts_a_session_with_the_text_it_is_given(temp_db):
    t0 = time.time()
    start = sessions.current("ea", t0, lambda now: "hello start")
    assert start["kind"] == "session_start"
    assert start["payload"] == {"text": "hello start", "reason": "first"}
    assert starts(temp_db) == ["first"]


def test_start_text_is_built_only_when_a_session_starts(temp_db):
    built = []

    def build(now):
        built.append(now)
        return "start"

    t0 = time.time()
    sessions.current("ea", t0, build)
    sessions.current("ea", t0 + 5 * MIN, build)
    assert built == [t0]


def test_turns_skip_a_message_that_got_no_reply(temp_db):
    start = sessions.current("ea", time.time(), lambda now: "s")
    m1 = events.log("message", {"text": "before"}, domain="ea")
    events.log("reply", {"text": "ok"}, domain="ea", parent_id=m1)
    events.log("message", {"text": "model call failed"}, domain="ea")
    m3 = events.log("message", {"text": "after"}, domain="ea")
    events.log("reply", {"text": "ok again"}, domain="ea", parent_id=m3)
    assert [m["content"] for m in sessions.turns("ea", start["id"])] == [
        "before", "ok", "after", "ok again"]


# ---------- through the EA agent ----------

def test_session_joins_within_idle_window_and_restarts_after(temp_db, prompt, sent):
    t0 = time.time()
    agent.respond("one", now=t0)
    agent.respond("two", now=t0 + 5 * MIN)
    assert starts(temp_db) == ["first"]
    agent.respond("three", now=t0 + 5 * MIN + 61 * MIN)
    assert starts(temp_db) == ["first", "idle"]


def test_new_session_starts_one_even_seconds_after_the_last_message(temp_db, prompt, sent):
    t0 = time.time()
    agent.respond("one", now=t0)
    confirmation = agent.new_session(now=t0 + 2)
    assert isinstance(confirmation, str) and "\n" not in confirmation
    assert starts(temp_db) == ["first", "new"]
    agent.respond("two", now=t0 + 3)
    assert [m["content"] for m in sent[-1][1:]] == ["two"]


def test_start_text_is_prompt_plus_name_model_and_date(temp_db, prompt, sent):
    now = time.mktime((2026, 11, 22, 10, 0, 0, 0, 0, -1))   # a Sunday, local time
    agent.respond("hi", now=now)
    system = sent[0][0]
    assert system["role"] == "system"
    lines = system["content"].split("\n")
    assert lines[0] == "You are a test assistant."
    assert len(lines) == 2
    for part in (agent.NAME, agent.MODEL, "2026-11-22", "Sunday"):
        assert part in lines[1]


def test_second_request_begins_with_the_whole_first_request(temp_db, prompt, sent):
    t0 = time.time()
    agent.respond("my name is Jash", now=t0)
    agent.respond("what's my name?", now=t0 + MIN)
    first, second = sent
    assert second[:len(first)] == first
    assert second[len(first):] == [{"role": "assistant", "content": "reply 1"},
                                   {"role": "user", "content": "what's my name?"}]


def test_editing_the_prompt_mid_session_waits_for_the_next_session(temp_db, prompt, sent):
    t0 = time.time()
    agent.respond("one", now=t0)
    prompt.write_text("You are an edited assistant.")
    agent.respond("two", now=t0 + MIN)
    assert sent[1][0] == sent[0][0]
    agent.respond("three", now=t0 + MIN + 61 * MIN)
    assert sent[2][0]["content"].startswith("You are an edited assistant.")


def test_earlier_sessions_and_other_domains_are_not_sent(temp_db, prompt, sent):
    t0 = time.time()
    agent.respond("old session", now=t0)
    agent.new_session(now=t0 + 1)
    sessions.current("other", t0 + 1, lambda now: "other start")
    mid = events.log("message", {"text": "not mine"}, domain="other")
    events.log("reply", {"text": "no"}, domain="other", parent_id=mid)
    agent.respond("this session", now=t0 + 2)
    assert [m["content"] for m in sent[-1][1:]] == ["this session"]


def test_slash_new_does_not_reach_the_model(temp_db, prompt, monkeypatch):
    monkeypatch.setattr(keyring, "get_password", lambda *a: "fake-token")
    telegram = importlib.import_module("channels.telegram")
    out = []
    monkeypatch.setattr(telegram, "ALLOWED", 42)
    monkeypatch.setattr(telegram, "send", lambda chat_id, text: out.append(text))

    def no_model(*a, **kw):
        raise AssertionError("gateway was called")

    monkeypatch.setattr(agent, "ask", no_model)
    telegram.handle({"message": {"text": "/new", "from": {"id": 42}, "chat": {"id": 7}}})
    assert len(out) == 1 and out[0]
    assert starts(temp_db) == ["new"]
