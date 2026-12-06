import time
from datetime import datetime
from pathlib import Path

from config import MODEL
from core.events import log
from core.gateway import ask
from core.sessions import current, turns

PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "system.md"
DOMAIN = "ea"
NAME = "ea"


def start_text(now):
    """The text every request in a session begins with. Built once per session."""
    day = datetime.fromtimestamp(now).strftime("%A %Y-%m-%d")
    return (PROMPT_PATH.read_text().strip() + "\n"
            + f"You are {NAME}, running on {MODEL}. This session started on {day}.")


def respond(text, now=None):
    now = time.time() if now is None else now
    start = current(DOMAIN, now, start_text)   # before logging, so this message is not "newest"
    past = turns(DOMAIN, start["id"])
    mid = log("message", {"text": text}, domain=DOMAIN)
    reply = ask([{"role": "system", "content": start["payload"]["text"]}, *past,
                 {"role": "user", "content": text}], parent_id=mid)["content"]
    log("reply", {"text": reply}, domain=DOMAIN, parent_id=mid)
    return reply


def new_session(now=None):
    now = time.time() if now is None else now
    current(DOMAIN, now, start_text, new=True)
    return "New session started. Earlier messages are forgotten."
