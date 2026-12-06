"""The tool contract.

A tool is four things: a name, a plain-English description, a JSON schema for
its arguments, and a Python function. The first three are sent to the model,
which reads them like documentation. The function never leaves this machine.
"""

REGISTRY = {}


def register(name, description, parameters, fn):
    """Add a tool. `parameters` is the JSON schema of its arguments."""
    if name in REGISTRY:
        raise ValueError(f"tool {name!r} is already registered")
    REGISTRY[name] = {"name": name, "description": description,
                      "parameters": parameters, "fn": fn}


def get(name):
    """The tool with this name, or None."""
    return REGISTRY.get(name)


def export():
    """Every tool in the format OpenRouter expects, sorted by name.

    The list is sent on every call, so it is part of what the provider caches:
    the same tools must always come out in the same order.
    """
    return [{"type": "function",
             "function": {"name": t["name"], "description": t["description"],
                          "parameters": t["parameters"]}}
            for t in sorted(REGISTRY.values(), key=lambda t: t["name"])]
