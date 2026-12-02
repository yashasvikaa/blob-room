"""🔒 The tool loop: tool-calling model steps, the tool registry, and the live trace of the judge's working.

The hard 🔒 Setup cell runs this file after setup.py and inputs.py, *inside the notebook* (not as an import),
so it uses what those define (CONFIG, log) and the notebook can use everything defined here.
"""
# ruff: noqa: F821  (some names come from the notebook)

import inspect
import itertools
import json
import threading
import urllib.error
import urllib.request
from urllib.parse import (  # noqa: F401  (used by the notebook's Launch cell)
    parse_qs,
    urlparse,
)

# The budget for one decision: the tool loop stops when any of these runs out, and tells the judge what's left.
# Fixed by the organisers. A human still has to get through in under 60 seconds, all questions included.
BUDGET = {"calls": 4, "tokens": 12000, "seconds": 20}
MAX_TOKENS_PER_CALL, MAX_SECONDS_PER_CALL = 600, 30


def call_claude_messages(
    system, messages, tools=None, final=False, max_tokens=600, timeout=30
):
    """One step of a conversation that can use tools. Returns the whole reply: content blocks, stop_reason, usage.
    final=True stops the model asking for tools, so it has to answer."""
    url = CONFIG["base_url"].rstrip("/") + "/v1/messages"
    max_tokens = max(1, min(max_tokens, MAX_TOKENS_PER_CALL))
    timeout = min(timeout, MAX_SECONDS_PER_CALL)
    body = {
        "model": CONFIG["model"],
        "max_tokens": max_tokens,
        "system": system,
        "messages": messages,
    }
    if tools:
        body["tools"] = tools
        if final:
            body["tool_choice"] = {"type": "none"}
    headers = {"content-type": "application/json", "anthropic-version": "2023-06-01"}
    if CONFIG["api_key"]:
        headers["x-api-key"] = CONFIG["api_key"]
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(), headers=headers, method="POST"
    )
    spend_check()
    try:
        with urllib.request.urlopen(req, timeout=max(1, timeout)) as r:
            data = json.loads(r.read())
        spend_record(data.get("usage", {}))
        return data
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.read()[:300]!r}") from None


def post_json(url, payload):
    """POST some JSON somewhere, for tools that do something in the world (a Discord webhook, say)."""
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        method="POST",
        headers={"content-type": "application/json", "User-Agent": "chaos-captcha/1.0"},
    )
    with urllib.request.urlopen(req, timeout=8) as r:
        return r.status


# The trace: every step of the loop, shown live under the page (the page polls /trace while it waits).
TRACE, _TRACE_IDS = [], itertools.count()
_TRACE_LOCK = threading.Lock()


def trace(who, kind, text, **extra):
    """One line of the judge's working. kind: turn, call, tool, result, answer, stop, error, budget, page."""
    with _TRACE_LOCK:
        TRACE.append(
            {
                "n": next(_TRACE_IDS),
                "who": who,
                "kind": kind,
                "text": str(text)[:400],
                **extra,
            }
        )
        del TRACE[:-300]


# The tool registry. @tool(...) on a function puts it in TOOLS; the model sees its name, description and parameters.
TOOLS = {}


def tool(description, **params):
    """Registers a function as a tool. Each keyword describes one parameter: a sentence (it's a string),
    or a JSON schema dict. Parameters with no default in the function are required."""

    def register(fn):
        props = {
            name: spec
            if isinstance(spec, dict)
            else {"type": "string", "description": spec}
            for name, spec in params.items()
        }
        required = [
            n
            for n, p in inspect.signature(fn).parameters.items()
            if p.default is p.empty and n in props
        ]
        TOOLS[fn.__name__] = {
            "fn": fn,
            "schema": {
                "name": fn.__name__,
                "description": description,
                "input_schema": {
                    "type": "object",
                    "properties": props,
                    "required": required,
                },
            },
        }
        return fn

    return register


def run_tool(tools, name, args):
    """Runs one tool call from the model. Errors go back to the model as text, never up to the page."""
    if name not in tools:
        return f"error: there is no tool called {name}"
    try:
        result = tools[name]["fn"](**(args or {}))
    except Exception as e:  # noqa: BLE001  (a failing tool is reported to the judge, not raised)
        log(f"tool {name} failed: {e!r}")
        return f"error: {type(e).__name__}: {e}"
    return (result if isinstance(result, str) else json.dumps(result, default=str))[
        :2000
    ]


# Each request runs on its own thread, so this holds which visit (which open page) the current turn is for.
TURN = threading.local()


def send_to_page(actions):
    """Shows page actions to this visitor now, mid-turn. They go out with the trace, which the page polls while it waits."""
    trace(
        "page",
        "page",
        ", ".join(a["do"] for a in actions),
        visit=getattr(TURN, "visit", None),
        actions=actions,
    )


def _rough_tokens(messages):
    size = 0
    for m in messages:
        blocks = (
            m["content"]
            if isinstance(m["content"], list)
            else [{"type": "text", "text": m["content"]}]
        )
        for b in blocks:
            size += 800 if b.get("type") == "image" else len(json.dumps(b))
    return size // 4


def model_step(
    system, messages, tools, final=False, backup=None, max_tokens=600, timeout=30
):
    """One model call inside a loop. If the call fails, the backup reply answers instead:
    a flaky network must never break the page."""
    fallback = backup or '{"line": "The model is unavailable right now."}'
    try:
        return call_claude_messages(
            system,
            messages,
            [t["schema"] for t in tools.values()],
            final,
            max_tokens,
            timeout,
        )
    except Exception as e:  # noqa: BLE001  (the page must never break in front of a visitor)
        log(f"model call failed: {e!r}; using the backup reply instead")
        trace("model", "error", repr(e))
        return {
            "content": [{"type": "text", "text": fallback}],
            "usage": {"input_tokens": 0, "output_tokens": 0},
        }
