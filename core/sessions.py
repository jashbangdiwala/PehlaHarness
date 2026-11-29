"""Sessions: one conversation per domain.

A session begins with a session_start event whose payload holds the start text
exactly as it will be sent. After that a session only grows: its turns are the
message and reply events logged after its session_start and before the next one.
Keeping the beginning fixed is what lets the provider cache it.
"""
from config import SESSION_IDLE_MINUTES
from core import events


def current(domain, now, start_text, new=False):
    """The session_start event of this domain's current session.

    Starts a session when the domain has none, when its newest event is older
    than SESSION_IDLE_MINUTES at `now`, or when `new` is true. `start_text` is
    called with `now` only when a session starts; its result is stored as is.
    """
    start = events.latest(domain, "session_start")
    if new:
        reason = "new"
    elif start is None:
        reason = "first"
    elif now - events.latest(domain)["ts"] > SESSION_IDLE_MINUTES * 60:
        reason = "idle"
    else:
        return start
    payload = {"text": start_text(now), "reason": reason}
    events.log("session_start", payload, domain=domain)
    return events.latest(domain, "session_start")


def turns(domain, start_id):
    """The session's answered turns as user/assistant messages, oldest first.

    A message that never got a reply (for example, the model call failed) is skipped.
    """
    out, messages = [], {}
    for e in events.after(domain, start_id, ("message", "reply", "session_start")):
        if e["kind"] == "session_start":
            break
        if e["kind"] == "message":
            messages[e["id"]] = e
        elif e["parent_id"] in messages:
            out.append({"role": "user", "content": messages[e["parent_id"]]["payload"]["text"]})
            out.append({"role": "assistant", "content": e["payload"]["text"]})
    return out
