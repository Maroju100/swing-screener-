# Research lab (working core of the agentic research system)

Deterministic core, model at the edges, human gates. Nothing here can place an order.

| File | Role |
| --- | --- |
| `harness.py` | Tester's tool: replays a pre-registered setup over the fixed windows (rising, choppy, falling 2026, and 2008-2025). |
| `skeptic.py` | Tries to break each result: market types, doubled costs, 2008-2025 out-of-sample, block bootstrap, deflated Sharpe counting every trial. |
| `run_lab.py` | Orchestrator: one idempotent tick of the ladder; writes `state.json` and `ledger.json`. |
| `researcher_agent.py` | Claude API agent that writes new pre-registrations (needs API credentials; validated tools, fixed pass rules, max 3 per run). |
| `prereg/*.json` | Pre-registrations. Must be committed to git before a tick will test them. |

```
python3 lab/run_lab.py            # one tick
python3 lab/run_lab.py --status   # ladder and ledger
```

## Practice exercises (do these by hand)

1. `exercises/01_survivorship.md`: implement `survivorship.py`; 8 tests in `tests/test_survivorship.py` (all fail until you do).
2. `exercises/02_break_the_skeptic.md`: write tests that try to fool the skeptic.

`python3 -m unittest discover -s lab/tests -t . -v`
