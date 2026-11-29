import re, time, httpx, keyring
from config import MAX_TOKENS, MODEL
from core.events import log

PATTERNS = [
    (re.compile(r"\b(?:\d[ -]?){13,19}\b"), "[CARD]"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"), "[KEY]"),
    # add your own: national ID formats, account numbers, etc.
]

def redact(text):
    for pat, tag in PATTERNS:
        text = pat.sub(tag, text)
    return text

def ask(messages, parent_id=None):
    """Send messages to the model and return its text.

    Logs three kinds of event, all with the same parent:
    model_request before the call (the exact body sent, after redaction),
    then model_call with the raw reply, or model_error if the call failed.
    """
    safe = [{"role": m["role"], "content": redact(m["content"])} for m in messages]
    body = {"model": MODEL, "messages": safe, "max_tokens": MAX_TOKENS,
            "provider": {"data_collection": "deny", "allow_fallbacks": False}}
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
                       "message": choice["message"]}, parent_id=parent_id)
    return choice["message"]["content"]
