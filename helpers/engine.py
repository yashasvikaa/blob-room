"""🔒 The engine: the loop that asks the judge and moves the page along.

Used by the easy and medium notebooks. Easy also calls use_easy_judge() for its locked judge;
medium and hard leave that out, because participants write the judge themselves.

The notebook's 🔒 engine cell runs this file *inside the notebook* (not as an import), so it can use everything
the notebook defines above it: QUESTIONS, NEEDED, WELCOME, pick_question, the action helpers and so on.
Re-run that cell after editing this file.
"""
# ruff: noqa: F821  (the names come from the notebook, not from imports)


def next_question(memory):
    """The model's question if the notebook has a generate_question that manages one, otherwise the next from the bank.
    Everyone starts on the bank's first question; after that pick_question chooses.
    Medium has generate_question in an optional ✏️ cell; easy has none."""
    generate = globals().get("generate_question")
    index = pick_question(memory, len(QUESTIONS)) if memory.get("asked") else 0
    return (generate and generate(memory)) or QUESTIONS[index]


KIND_HINTS = {
    "choice": "Choose the correct answer, then press verify.",
    "text": "Type your answer, then press verify.",
    "draw": "Draw it, then press verify.",
    "slider": "Set the sliders, then press verify.",
}


def show(q):
    """The page action for one question: everything in it except q, options and input goes along as extras."""
    extra = {k: v for k, v in q.items() if k not in ("q", "options", "input", "kind")}
    return question(q["q"], q.get("options", []), input_of(q), **extra)


def ask_the_question(memory):
    """Gets the next question and tells the page about it. The page remembers the whole question as current_q."""
    q = next_question(memory)
    bank_index = next((i for i, b in enumerate(QUESTIONS) if b is q), None)
    asked = memory.get("asked", []) + ([bank_index] if bank_index is not None else [])
    return [
        remember("current_q", q),
        remember("asked", asked),
        remember("asked_texts", memory.get("asked_texts", []) + [q["q"]]),
        hint(KIND_HINTS.get(input_of(q), "")),
        show(q),
        clear(),
    ]


def judge_title():
    """The line at the top of the CAPTCHA: who is judging, if the notebook names its judge (easy does)."""
    name, traits = globals().get("JUDGE_NAME"), globals().get("JUDGE_TRAITS")
    if not name:
        return "Verify you are human"
    return f"Judge: {name}" + (f" · {traits}" if traits else "")


def play_turn(raw):
    """One trip round the loop. The page calls this on start, on every Verify, and once at 60 seconds."""
    signal = read_signal(raw)
    if signal["event"] == "start":
        return [
            face("\U0001f610"),
            title(judge_title()),
            say(WELCOME),
            progress(0, f"0 of {NEEDED} correct"),
        ] + ask_the_question(signal["memory"])
    if signal["event"] == "tick":
        return (
            [say("Fine. You've worn me down."), unlock("VERIFIED")]
            if safety_net_tripped(signal)
            else []
        )
    if not has_answer(signal):  # no model call for an empty answer
        return [say("Answer first."), shake()]
    return consequence(decide(signal, get_intel(signal)), signal)


def use_easy_judge():
    """Easy only: installs the locked judge (get_intel, decide, consequence).
    Medium and hard don't call this: participants write those three in ✏️ cells."""
    global get_intel, decide, consequence

    def get_intel(signal):
        return {}

    def decide(signal, intel):
        """The decision: the judge, in persona, decides which answer is correct and whether they picked it."""
        q = signal["memory"]["current_q"]
        chosen = signal["choice"]
        options = "\n".join(
            f"{option_letter(i)}. {text}" for i, text in enumerate(q["options"])
        )
        prompt = f"""A visitor is answering one of your verification questions.
Question: {q["q"]}
Options:
{options}
They chose {option_letter(chosen)}. They took {signal["first_click_ms"]} ms to click anything and changed their mind {signal["changes"]} times.
Extra facts: {json.dumps(intel)}

According to who you are, exactly one option is the correct one. Which? Did they pick it?
Say one short line to them in character.
Reply ONLY with JSON like {{"correct": "B", "passed": false, "line": "..."}}"""
        fallback = {"correct": "?", "passed": False, "line": "Hm."}
        return parse_reply(
            ask_model(prompt, backup=backup_judgement(q, signal)), fallback
        )

    def consequence(decision, signal):
        """The consequence: a stamp, a line, the score, and either the next question or the way through."""
        memory = signal["memory"]
        right = memory.get("right", 0) + (1 if decision.get("passed") else 0)
        pct = clamp(100 * right / NEEDED, 0, 100)  # never use a number raw
        actions = [
            say(decision.get("line") or "..."),
            remember("right", right),
            progress(pct, f"{right} of {NEEDED} correct"),
        ]
        if right >= NEEDED:
            return actions + [
                stamp("VERIFIED", "green"),
                face("\U0001f642"),
                unlock("VERIFIED"),
            ]
        if decision.get("passed"):
            return (
                actions
                + [stamp("CORRECT", "blue"), face("\U0001f610")]
                + ask_the_question(memory)
            )
        return (
            actions
            + [stamp("WRONG", "red"), shake(), face("\U0001f928")]
            + ask_the_question(memory)
        )
