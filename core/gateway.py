import re, time, httpx, keyring
from config import MAX_TOKENS, MODEL
from core.events import log

PATTERNS = [
    (re.compile(r"\b\d(?:[ -]?\d){12,18}\b"), "[CARD]"),   # separators only between digits
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"), "[KEY]"),
    # add your own: national ID formats, account numbers, etc.
]

def redact(text):
    for pat, tag in PATTERNS:
        text = pat.sub(tag, text)
    return text

def redact_message(m):
    """A copy of one message with its text redacted and every other field kept.

    Fields such as tool_calls, tool_call_id and reasoning_details go out as they
    came in: a reasoning model needs its own reasoning back with the tool results.
    """
    out = dict(m)
    if isinstance(out.get("content"), str):
        out["content"] = redact(out["content"])
    return out

def ask(messages, parent_id=None, tools=None):
    """Send messages (and tools, if any) to the model and return its message.

    The message is a dict with content and, when the model asked for tools,
    tool_calls. Logs three kinds of event, all with the same parent:
    model_request before the call (the exact body sent, after redaction),
    then model_call with the raw reply, or model_error if the call failed.
    """
    body = {"model": MODEL, "messages": [redact_message(m) for m in messages],
            "max_tokens": MAX_TOKENS,
            # require_parameters: only providers that support every field sent
            # (tools included). Without it a provider may drop the tools silently.
            "provider": {"data_collection": "deny", "allow_fallbacks": False,
                         "require_parameters": True}}
    if tools:
        body["tools"] = tools
    req_id = log("model_request", body, parent_id=parent_id)
    key = keyring.get_password("ea", "openrouter")
    t = time.time()
    try:
        r = httpx.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json=body, timeout=60)
        r.raise_for_status()
        data = r.json()
    except Exception as e:
        log("model_error", {"request_id": req_id, "secs": round(time.time() - t, 2),
                            "err": repr(e).replace(key or "\0", "***")},
            parent_id=parent_id)
        raise
    choice = data["choices"][0]
    log("model_call", {"model": MODEL, "secs": round(time.time() - t, 2),
                       "usage": data.get("usage"), "request_id": req_id,
                       "provider": data.get("provider"),
                       "finish_reason": choice.get("finish_reason"),
                       "tool_calls": len(choice["message"].get("tool_calls") or []),
                       "message": choice["message"]}, parent_id=parent_id)
    return choice["message"]
