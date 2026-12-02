"""🔒 Setup: imports, the model call, the action menu and the bug-check harness.

Every notebook's 🔒 Setup cell runs this file *inside the notebook* (not as an import), so the
functions here can use what the notebook defines (CONFIG, PERSONA, option_letter, ...) and the
notebook can use everything defined here. Re-run the Setup cell after editing this file.

This is the part every level shares. Medium and hard also run inputs.py (text, drawing and
slider answers), and hard runs tool_loop.py on top (the tool registry, the trace and the model loop).

Some helpers are bugs for participants to fix, in some notebooks but not others. A notebook gets
working versions of the ones that aren't its bugs by naming them:
    use_working("WELCOME", "pick_question", "clamp")
See WORKING at the bottom for what can be named.
"""
# ruff: noqa: F821  (some names come from the notebook)

import json
import random
import re  # noqa: F401  (for the notebook's own cells)
import threading
import time
import urllib.error
import urllib.request
import webbrowser  # noqa: F401  (used by the notebook's Launch cell)
from http.server import (  # noqa: F401  (used by the Launch cell)
    BaseHTTPRequestHandler,
    ThreadingHTTPServer,
)

LOG = []


def log(message):
    """Keeps a note of what happened. The last line shows under the page."""
    LOG.append(f"{time.strftime('%H:%M:%S')}  {message}")
    del LOG[:-200]


def fetch_json(url, headers=None):
    """GET a URL and return the parsed JSON, for anyone who wants outside facts in their prompt."""
    req = urllib.request.Request(
        url, headers={"User-Agent": "chaos-captcha/1.0", **(headers or {})}
    )
    with urllib.request.urlopen(req, timeout=8) as r:
        return json.loads(r.read())


# Spending limits for every model call this notebook makes, whatever the cells above ask for.
# A loop that goes wrong gets the backup reply instead of running up a bill.
SPEND_LIMITS = {"calls_per_minute": 40, "tokens_per_session": 1_000_000}
_SPEND = globals().get("_SPEND") or {
    "tokens": 0,
    "calls": [],
}  # survives re-running Setup
_SPEND_LOCK = (
    globals().get("_SPEND_LOCK") or threading.Lock()
)  # the page server answers several requests at once


def spend_check():
    """Raises before a model call that would go over the spending limits. Call it just before each request."""
    with _SPEND_LOCK:
        now = time.time()
        _SPEND["calls"] = [t for t in _SPEND["calls"] if now - t < 60]
        if len(_SPEND["calls"]) >= SPEND_LIMITS["calls_per_minute"]:
            raise RuntimeError(
                "spending limit: too many model calls this minute, try again shortly"
            )
        if _SPEND["tokens"] >= SPEND_LIMITS["tokens_per_session"]:
            raise RuntimeError(
                "spending limit: this notebook has used its tokens, ask an organiser"
            )
        _SPEND["calls"].append(now)


def spend_record(usage):
    """Adds a reply's tokens to the running total."""
    with _SPEND_LOCK:
        _SPEND["tokens"] += int(usage.get("input_tokens", 0)) + int(
            usage.get("output_tokens", 0)
        )


JSON_RULES = "Always reply with a single JSON object and nothing else: no words before or after it, no code fences."


def call_claude(prompt):
    """One call to the model. PERSONA and JSON_RULES go in as the system prompt.
    prompt is text, or a list of content blocks when there's a picture (see with_image in inputs.py)."""
    url = CONFIG["base_url"].rstrip("/") + "/v1/messages"
    body = {
        "model": CONFIG["model"],
        "max_tokens": 300,
        "system": PERSONA + "\n\n" + JSON_RULES,
        "messages": [{"role": "user", "content": prompt}],
    }
    headers = {"content-type": "application/json", "anthropic-version": "2023-06-01"}
    if CONFIG["api_key"]:
        headers["x-api-key"] = CONFIG["api_key"]
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(), headers=headers, method="POST"
    )
    spend_check()
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.loads(r.read())
    spend_record(data.get("usage", {}))
    return "".join(
        block.get("text", "")
        for block in data.get("content", [])
        if block.get("type") == "text"
    )


def read_signal(raw):
    """Turns the JSON the page sends into a tidy dict. The easy page only ever sends choice answers;
    the medium and hard pages also send text, draw and slider ones."""
    which = raw.get("input") or raw.get("kind") or "choice"
    # fmt: off
    return {
        "event": raw.get("event", "submit"),          # start, submit, tick
        "input": which,                                # which input was on screen: choice, text, draw, slider
        "kind": which,                                 # the same, under its older name
        "choice": raw.get("choice"),                   # choice: index of the answer they picked, or None
        "choice_text": raw.get("choice_text"),         # choice: the text of that answer
        "changes": int(raw.get("changes", 0)),         # choice: how many times they changed their mind
        "text": str(raw.get("text") or ""),            # text: what they typed
        "keys": [int(k) for k in raw.get("keys") or []][:300],  # text: ms between keystrokes
        "backspaces": int(raw.get("backspaces", 0)),   # text: how many times they pressed backspace
        "image": raw.get("image"),                     # draw: the picture as a data URL, or None
        "sliders": dict(raw.get("sliders") or {}),     # slider: {label: value}
        "first_click_ms": raw.get("first_click_ms"),   # how long before they clicked anything
        "answer_ms": int(raw.get("answer_ms", 0)),     # how long the question was on screen
        "seconds": float(raw.get("seconds", 0)),       # time since the page opened
        "attempts": int(raw.get("attempts", 0)),       # how many times they pressed Verify
        "mouse_speed": int(raw.get("mouse_speed", 0)), # pixels per second, recent average
        "memory": dict(raw.get("memory", {})),         # things you asked the page to remember
    }
    # fmt: on


def has_answer(signal):
    """False if they pressed Verify without answering, so there's nothing to send the model."""
    which = signal["input"]
    if which == "choice":
        return signal["choice"] is not None
    if which == "text":
        return bool(signal["text"].strip())
    if which == "draw":
        return bool(signal["image"])
    return True


# fmt: off
# The action menu. Python returns a list of these and the page carries them out, in order.
# inputs.py adds pin() and unpin(), which only the medium and hard pages understand.
def question(text, options=(), input="choice", **extra):  # a new question. input: choice, text, draw, slider
    return {"do": "question", "text": text, "options": list(options), "kind": extra.pop("kind", input), **extra}
def say(text):                       return {"do": "say", "text": str(text)}           # the model's line, under the answers
def hint(text):                      return {"do": "hint", "text": text}               # the small line under the question
def title(text):                     return {"do": "title", "text": text}             # the small line above it
def face(emoji):                     return {"do": "face", "emoji": emoji}             # the face in the header
def stamp(text, ink="red", stay=False): return {"do": "stamp", "text": text, "ink": ink, "stay": stay}  # red, blue or green; fades unless stay
def progress(percent, text=""):      return {"do": "progress", "percent": percent, "text": text}  # the bar under the header
def clear():                         return {"do": "clear"}                            # empties the answer
def unlock(text="VERIFIED"):         return {"do": "unlock", "text": text}             # they are through; text = the stamp
def lock():                          return {"do": "lock"}
def look(paper=None, ink=None, desk=None, blue=None, font=None):
    return {"do": "look", "paper": paper, "ink": ink, "desk": desk, "blue": blue, "font": font}  # recolour the page
def shake():                         return {"do": "shake"}
def remember(key, value):            return {"do": "remember", "key": key, "value": value}  # comes back in signal["memory"]
def reset():                         return {"do": "reset"}                            # reloads the page
# fmt: on


def input_of(q):
    """Which input a question uses: its "input" (or older "kind"), choice if it has neither."""
    return q.get("input", q.get("kind", "choice"))


def backup_judgement(q, signal):
    """The verdict used only if the model call fails. No personality at all: the longest option wins, three or more
    typed words pass, any drawing passes, sliders always pass."""
    kind = input_of(q)
    if kind == "choice":
        passed = signal["choice"] == max(
            range(len(q["options"])), key=lambda i: len(q["options"][i])
        )
    elif kind == "text":
        passed = len(signal["text"].split()) >= 3
    else:
        passed = kind == "slider" or bool(signal["image"])
    return json.dumps(
        {
            "passed": passed,
            "line": "The judge is away from the desk. Rules are rules.",
        }
    )


try:
    # pass/fail messages and hints, in helpers/bug_checks.py
    from bug_checks import CHECKS
except ImportError:
    CHECKS = {}
    print("helpers/bug_checks.py not found: the checks will only say PASS or FAIL.")

BUGS = {}


def check(name, test):
    """Runs one test. Prints PASS or FAIL, what it means and any hint for this level, and records the result."""
    log_size = len(LOG)
    try:
        ok = bool(test())
        error = ""
    except Exception as e:  # noqa: BLE001  (a broken helper must show as FAIL, whatever it raises)
        ok = False
        error = f"{type(e).__name__}: {e}"
    del LOG[
        log_size:
    ]  # tests feed the code bad input on purpose; keep that out of the log
    BUGS[name] = ok
    says = CHECKS.get(name.lower(), {})
    print(("\u2705 PASS  " if ok else "\u274c FAIL  ") + name)
    if ok:
        if says.get("passed"):
            print("   " + says["passed"])
        return
    if says.get("failed"):
        print("   " + says["failed"])
    if error:
        print(f"   Python says: {error}")
    hint = says.get("hints", {}).get(LEVEL)
    if hint:
        print("   \U0001f4a1 Hint: " + hint)


def describe_actions(actions):
    """The page actions as readable lines, for printing in a dry run: what the visitor would see, in order."""
    lines = []
    for a in actions:
        do = a.get("do")
        if do == "say":
            lines.append(f"Judge says:     {a['text']}")
        elif do == "stamp":
            lines.append(f"Stamp:          {a['text']} ({a.get('ink', 'red')})")
        elif do == "progress":
            lines.append(f"Progress bar:   {a.get('text') or ''} ({a['percent']:.0f}%)")
        elif do == "face":
            lines.append(f"Face:           {a['emoji']}")
        elif do == "question":
            lines.append(f"Next question:  {a['text']}  [{a.get('kind', 'choice')}]")
            lines += [
                f"                {option_letter(i)}. {o}"
                for i, o in enumerate(a.get("options", []))
            ]
        elif do in ("hint", "title", "pin"):
            lines.append(f"{do.capitalize() + ':':<16}{a['text']}")
        elif do == "unlock":
            lines.append(
                f"Unlocked:       {a.get('text', 'VERIFIED')} (they're through)"
            )
        elif do == "remember":
            value = (
                a["value"]["q"]
                if isinstance(a["value"], dict) and "q" in a["value"]
                else a["value"]
            )
            lines.append(f"Remembers:      {a['key']} = {value}")
        elif do in ("shake", "clear", "lock", "unpin", "reset"):
            lines.append(f"{do.capitalize()}")
        else:
            lines.append(
                f"{do}: {json.dumps({k: v for k, v in a.items() if k != 'do'})}"
            )
    return "\n".join(lines)


def _check_fallback():
    """The test for "when the call fails": pretends the network is down and checks ask_model still hands back text."""
    saved_call = call_claude

    def broken_call(prompt):
        raise RuntimeError("pretend the network is down")

    try:
        globals()["call_claude"] = broken_call
        return isinstance(ask_model("hello", backup='{"line": "x"}'), str)
    finally:
        globals()["call_claude"] = saved_call


def stop_server(quiet=False, unless_just_launched=False):
    """Stops this notebook's CAPTCHA server and frees its port. Safe to run when nothing is running.

    The server runs on a background thread, so interrupting the kernel or closing the browser tab
    doesn't stop it; this does, and so does restarting or shutting down the kernel.

    unless_just_launched: leave a server that started in the last few seconds alone. The ⏹️ Stop cell
    sits right after ▶️ Launch, so Run All would otherwise start the page and stop it straight away."""
    server = globals().get("SERVER")
    if server is None:
        if not quiet:
            print("No CAPTCHA server is running in this notebook.")
        return
    started = getattr(server, "started_at", 0)
    if unless_just_launched and time.time() - started < 5:
        print(
            "Left running: ▶️ Launch only just started it (this looks like Run All). Run this cell again to stop it."
        )
        server.started_at = 0  # so running this cell again does stop it
        return
    port = server.server_address[1]
    server.shutdown()
    server.server_close()
    globals()["SERVER"] = None
    if not quiet:
        print(f"Stopped. Port {port} is free. Run ▶️ Launch to start it again.")


def _working_versions():
    """Working versions of every helper that is a bug in at least one notebook."""
    WELCOME = "Prove you're human. Two right answers and you're in."
    SAFETY_NET_SECONDS = 60

    def pick_question(memory, n):
        """The index of the next question out of n: one they haven't had yet, or any if they've had them all."""
        asked = memory.get("asked", [])
        pool = [i for i in range(n) if i not in asked] or list(range(n))
        return random.choice(pool)

    def option_letter(i):
        """0 -> A, 1 -> B, and so on. The judge sees letters, not indexes."""
        return "ABCDEFGH"[i]

    def parse_reply(text, fallback):
        """Pulls the JSON object out of a model reply. Anything missing is filled in from fallback.
        If the reply isn't usable JSON at all, you get the fallback back, and a note in the log."""
        try:
            start, end = text.index("{"), text.rindex("}") + 1
            data = json.loads(text[start:end])
            if not isinstance(data, dict):
                raise TypeError("not an object")
            return {**fallback, **data}
        except (ValueError, TypeError, AttributeError) as e:
            log(f"model reply wasn't usable JSON ({e}); using the fallback")
            return dict(fallback)

    def clamp(value, low=0, high=100):
        """Forces a number into a range the page can cope with."""
        try:
            value = float(value)
        except (TypeError, ValueError):
            value = low
        return int(max(low, min(high, value)))

    def safety_net_tripped(signal):
        """True once the visitor has been on the page long enough that we let them through regardless."""
        return signal["seconds"] >= SAFETY_NET_SECONDS

    def ask_model(prompt, backup=None):
        """Asks the model. If the call fails, the page must never break in front of a visitor:
        it uses the backup reply you pass in instead."""
        try:
            return call_claude(prompt)
        except Exception as e:  # noqa: BLE001  (the page must never break in front of a visitor)
            log(f"model call failed: {e!r}; using the backup reply instead")
            return backup or '{"line": "The model is unavailable right now."}'

    return dict(locals())


WORKING = _working_versions()


def use_working(*names):
    """Installs working versions of the named helpers, for a notebook where they aren't bugs to fix."""
    for name in names:
        if name not in WORKING:
            raise NameError(
                f"setup.py has no working version of {name!r}. It has: {', '.join(WORKING)}"
            )
        globals()[name] = WORKING[name]
