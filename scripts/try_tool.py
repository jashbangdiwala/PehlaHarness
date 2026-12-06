"""One live model call offering a fake get_time tool. Costs a fraction of a cent.

Run from the repo root:  python scripts/try_tool.py

Prints the raw assistant message. Expect empty content and a tool_calls entry
for get_time: the model only asks. Nothing runs, because there is no loop yet.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # so `core` imports

from core import gateway, tools

tools.register("get_time", "The current local date and time.",
               {"type": "object", "properties": {}}, lambda: "not run")

message = gateway.ask([{"role": "user", "content": "what time is it?"}],
                      tools=tools.export())
print(json.dumps(message, indent=2, ensure_ascii=False))
