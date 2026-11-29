import json
import sqlite3

import pytest

from core import events
from tests.test_imports import ROOT, imported_modules
from viewer import server


@pytest.fixture
def db_path(monkeypatch, tmp_path):
    path = tmp_path / "test.db"
    conn = sqlite3.connect(path)
    events.create_table(conn)
    conn.execute("CREATE TABLE ea_food(id INTEGER PRIMARY KEY, item TEXT)")
    conn.execute("INSERT INTO ea_food(item) VALUES ('dal'), ('rice')")
    conn.commit()
    monkeypatch.setattr(events, "db", conn)
    return path


def test_events_after_returns_only_newer_events_oldest_first(db_path):
    for text in ("a", "b", "c"):
        events.log("message", {"text": text}, domain="ea")
    out = server.events_after(server.connect(db_path), after=1)
    assert [e["id"] for e in out] == [2, 3]
    assert out[0]["payload"] == {"text": "b"}


def test_tables_lists_every_table_with_counts_and_newest_rows(db_path):
    found = {t["name"]: t for t in server.tables(server.connect(db_path))}
    assert set(found) == {"events", "ea_food"}
    food = found["ea_food"]
    assert food["count"] == 2
    assert food["columns"] == ["id", "item"]
    assert food["rows"][0] == [2, "rice"]


def test_viewer_cannot_write_to_the_database(db_path):
    with pytest.raises(sqlite3.OperationalError):
        server.connect(db_path).execute("DELETE FROM ea_food")


def test_status_reports_config_and_agent_prompts():
    status = server.status()
    assert status["model"] == server.config.MODEL
    assert status["context_window"] == server.config.CONTEXT_WINDOW
    assert status["session_idle_minutes"] == server.config.SESSION_IDLE_MINUTES
    assert "history_turns" not in status
    assert "agents/ea/prompts/system.md" in status["prompts"]


def test_routes(db_path):
    events.log("message", {"text": "a"}, domain="ea")
    code, ctype, body = server.route("/api/events?after=0", db_path)
    assert code == 200 and ctype.startswith("application/json")
    assert json.loads(body)[0]["payload"] == {"text": "a"}
    assert server.route("/", db_path)[0] == 200
    assert server.route("/../config.py", db_path)[0] == 404
    assert server.route("/api/nope", db_path)[0] == 404


def test_viewer_imports_only_config_and_the_standard_library():
    offenders = []
    for path in sorted((ROOT / "viewer").rglob("*.py")):
        for mod in imported_modules(path):
            if mod.split(".")[0] in ("core", "agents", "channels"):
                offenders.append(f"{path.relative_to(ROOT)} imports {mod}")
    assert not offenders, "\n".join(offenders)
