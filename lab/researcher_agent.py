#!/usr/bin/env python3
"""Researcher agent: Claude proposes ideas and writes pre-registrations. It cannot run tests,
see results before registering, loosen pass rules or touch any account.

The model's only write is `write_prereg`, which this code validates: the setup must exist in the
harness registry, and the pass block is fixed here, not chosen by the model. Results only appear
later, from run_lab.py.

Needs credentials for the Claude API (`ant auth login`, or ANTHROPIC_API_KEY). Not run in CI.
Run:  python3 lab/researcher_agent.py "Look for setups that might hold up in falling markets"
"""
import json, os, re, sys

import anthropic

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import harness as H  # noqa: E402

FIXED_PASS = {"min_windows_positive": 2, "max_loss_in_any": -5.0, "dsr_min": 0.95}
MAX_NEW_PER_RUN = 3

SYSTEM = """You are the researcher in a trading research lab. You propose setups to test.
You can only register setups that exist in the harness registry, and you never see results
before registering. Read the trial ledger first so you don't re-propose something already tested.
For each idea, state the hypothesis in one sentence: why it might work, and in which market type.
Register at most 3 ideas, then stop and summarize what you registered and why."""

TOOLS = [
    {"name": "list_registry", "description": "Names of the setups the harness can replay.",
     "strict": True, "input_schema": {"type": "object", "additionalProperties": False, "properties": {}}},
    {"name": "read_ledger", "description": "Every past trial: setup, outcome, skeptic score.",
     "strict": True, "input_schema": {"type": "object", "additionalProperties": False, "properties": {}}},
    {"name": "write_prereg", "description": "Register one idea for testing. Rules are fixed once written.",
     "strict": True, "input_schema": {"type": "object", "additionalProperties": False,
        "required": ["id", "setup", "hypothesis"],
        "properties": {"id": {"type": "string", "description": "lower-case slug, e.g. qqq-ibs-falling"},
                       "setup": {"type": "string", "description": "exact name from list_registry"},
                       "hypothesis": {"type": "string"}}}},
]


def execute(name, args, written):
    if name == "list_registry":
        return json.dumps(H.registry())
    if name == "read_ledger":
        p = os.path.join(HERE, "ledger.json")
        if not os.path.exists(p):
            return "[]"
        return json.dumps([{k: t[k] for k in ("id", "setup", "outcome")} | {"skeptic": t["skeptic"]["score"]}
                           for t in json.load(open(p))["trials"]])
    if name == "write_prereg":
        if len(written) >= MAX_NEW_PER_RUN:
            raise ValueError("limit of 3 new ideas per run reached")
        if args["setup"] not in H.registry():
            raise ValueError(f"{args['setup']!r} is not in the registry")
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,40}", args["id"]):
            raise ValueError("id must be a lower-case slug")
        path = os.path.join(HERE, "prereg", f"{args['id']}.json")
        if os.path.exists(path):
            raise ValueError("that id already exists; pre-registrations are never overwritten")
        json.dump({"id": args["id"], "setup": args["setup"], "hypothesis": args["hypothesis"],
                   "cost_bps": 5.0, "windows": list(H.WINDOWS), "pass": FIXED_PASS,
                   "author": "researcher_agent"}, open(path, "w"), indent=1)
        written.append(path)
        return f"registered {args['id']}; commit it to git before the next lab tick"
    raise ValueError(f"unknown tool {name}")


def main(task):
    client = anthropic.Anthropic()
    messages = [{"role": "user", "content": task}]
    written = []
    for _ in range(20):                                   # hard cap on loop iterations
        r = client.messages.create(model="claude-opus-5-5", max_tokens=16000, system=SYSTEM,
                                   tools=TOOLS, messages=messages,
                                   thinking={"type": "adaptive"}, output_config={"effort": "high"})
        if r.stop_reason == "end_turn":
            print(next((b.text for b in r.content if b.type == "text"), ""))
            break
        if r.stop_reason not in ("tool_use", "pause_turn"):
            print(f"stopped: {r.stop_reason}"); break
        messages.append({"role": "assistant", "content": r.content})
        if r.stop_reason == "pause_turn":
            continue
        results = []
        for b in r.content:
            if b.type == "tool_use":
                try:
                    results.append({"type": "tool_result", "tool_use_id": b.id, "content": execute(b.name, b.input, written)})
                except Exception as e:
                    results.append({"type": "tool_result", "tool_use_id": b.id, "content": str(e), "is_error": True})
        messages.append({"role": "user", "content": results})
    print("new pre-registrations:", written or "none")


if __name__ == "__main__":
    main(" ".join(sys.argv[1:]) or "Propose up to 3 setups worth testing next.")
