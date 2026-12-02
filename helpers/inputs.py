"""🔒 Answers that aren't multiple choice: typed text (with keystroke timing), drawings and sliders.

The medium and hard 🔒 Setup cells run this file after setup.py, *inside the notebook* (not as an import),
so it uses what setup.py and the notebook define (option_letter, the action menu) and the notebook can use
everything defined here. The easy page only has multiple choice, so easy doesn't run it.
"""
# ruff: noqa: F821  (some names come from the notebook)

import json


# fmt: off
# More of the action menu, for the medium and hard pages.
def pin(text):                       return {"do": "pin", "text": str(text)}           # a locked line above the answer
def unpin():                         return {"do": "unpin"}                            # removes every pinned line
# fmt: on


def with_image(text, data_url):
    """A prompt with a picture attached, in the shape the model expects. Without a picture it's just the text."""
    if not data_url:
        return text
    head, _, data = data_url.partition(",")
    media_type = head.split(";")[0].replace("data:", "") or "image/png"
    return [
        {
            "type": "image",
            "source": {"type": "base64", "media_type": media_type, "data": data},
        },
        {"type": "text", "text": text},
    ]


def rhythm(signal):
    """Keystroke timing in one line: how fast, how steady, how many corrections."""
    gaps = sorted(g for g in signal["keys"] if 0 < g < 5000)
    if len(gaps) < 3:
        return "too few keystrokes to tell"
    median, spread = (
        gaps[len(gaps) // 2],
        gaps[int(len(gaps) * 0.9)] - gaps[int(len(gaps) * 0.1)],
    )
    return f"{len(gaps) + 1} keystrokes, median gap {median} ms, spread {spread} ms, {signal['backspaces']} backspaces"


def describe_answer(q, signal):
    """The visitor's answer in words for the prompt, plus the picture if there is one: (text, image or None)."""
    kind = input_of(q)
    if kind == "choice":
        options = "\n".join(
            f"{option_letter(i)}. {text}" for i, text in enumerate(q["options"])
        )
        return (
            f"Options:\n{options}\nThey chose {option_letter(signal['choice'])} "
            f"and changed their mind {signal['changes']} times."
        ), None
    if kind == "text":
        return (
            f"They typed: {json.dumps(signal['text'])}\nHow they typed it: {rhythm(signal)}",
            None,
        )
    if kind == "slider":
        return "They set the sliders to: " + ", ".join(
            f"{k} = {v}" for k, v in signal["sliders"].items()
        ), None
    return "Their drawing is attached.", signal["image"]
