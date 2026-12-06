import pytest

from core import tools

SCHEMA = {"type": "object",
          "properties": {"description": {"type": "string"},
                         "meal": {"type": "string", "enum": ["breakfast", "lunch", "dinner", "snack"]}},
          "required": ["description"]}


@pytest.fixture(autouse=True)
def empty_registry(monkeypatch):
    monkeypatch.setattr(tools, "REGISTRY", {})


def log_food(description, meal=None):
    return f"saved {description}"


def test_a_tool_exports_in_the_openai_format():
    tools.register("log_food", "Save something the user ate", SCHEMA, log_food)
    assert tools.export() == [{
        "type": "function",
        "function": {"name": "log_food",
                     "description": "Save something the user ate",
                     "parameters": SCHEMA},
    }]


def test_export_is_sorted_by_name_whichever_was_registered_first():
    tools.register("zebra", "z", SCHEMA, log_food)
    tools.register("apple", "a", SCHEMA, log_food)
    first = [t["function"]["name"] for t in tools.export()]
    tools.REGISTRY.clear()
    tools.register("apple", "a", SCHEMA, log_food)
    tools.register("zebra", "z", SCHEMA, log_food)
    second = [t["function"]["name"] for t in tools.export()]
    assert first == second == ["apple", "zebra"]


def test_get_returns_the_tool_with_its_function():
    tools.register("log_food", "Save something the user ate", SCHEMA, log_food)
    t = tools.get("log_food")
    assert t["name"] == "log_food"
    assert t["fn"]("dal") == "saved dal"
    assert tools.get("nope") is None


def test_registering_a_name_twice_is_an_error():
    tools.register("log_food", "a", SCHEMA, log_food)
    with pytest.raises(ValueError):
        tools.register("log_food", "b", SCHEMA, log_food)
