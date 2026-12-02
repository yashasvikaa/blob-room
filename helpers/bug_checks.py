"""What the bug-hunt checks say when they pass or fail.

Each notebook's check(name, test) looks its name up here, ignoring capitals,
so "The welcome line" and "the welcome line" both match.

  passed  printed when the test passes: what now works for the visitor.
  failed  printed when the test fails: the symptom, in plain words.
  hints   a clue printed under a failure, picked by the notebook's LEVEL.
          "easy" points close to the fix; "medium" only nudges.
          A level with no entry (such as "hard") gets no hint.

A check with no entry here still prints a plain PASS or FAIL.
"""

CHECKS = {
    "the welcome line": {
        "passed": "Visitors are greeted properly.",
        "failed": "Python can't read the welcome line, so WELCOME was never set.",
        "hints": {
            "easy": "The sentence has apostrophes in it (you're). The string is wrapped in apostrophes too. "
            "Where does Python think the string ends?",
        },
    },
    "picking a question": {
        "passed": "Each visitor gets a question they haven't seen yet.",
        "failed": "The pick_question function always gives back the same question.",
        "hints": {
            "easy": "The pool list already holds the questions this visitor hasn't had. "
            "Look at the return line: does it use pool at all? (random is already imported.)",
        },
    },
    "the letters": {
        "passed": "The judge now sees the answer the visitor actually picked.",
        "failed": "The option_letter function gives the wrong letter: 0 should be A, 3 should be D.",
        "hints": {
            "easy": 'Python counts from 0, and so does "ABCDEFGH"[...]. Index 0 is already A. Is the + 1 needed?',
            "medium": "Work out option_letter(0) by hand.",
        },
    },
    "reading the reply": {
        "passed": "A chatty or broken reply from the model no longer crashes the page.",
        "failed": "The parse_reply function crashes when the reply isn't clean JSON.",
        "hints": {
            "medium": "The docstring mentions a fallback. When does the function ever use it?",
        },
    },
    "trusting numbers": {
        "passed": "Numbers from the model are kept between 0 and 100.",
        "failed": "The clamp function lets numbers outside 0 to 100 through.",
    },
    "the safety net": {
        "passed": "Visitors stuck for 60 seconds are let through.",
        "failed": "The safety net doesn't trip for a visitor who has been on the page for 61 seconds.",
    },
    "when the call fails": {
        "passed": "A failed model call falls back to the backup reply.",
        "failed": "The ask_model function gives back nothing when the call fails, and the page can't use that.",
    },
}
