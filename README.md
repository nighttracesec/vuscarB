<p align="center">
  <img src="assets/logo.png" alt="vuscarB logo" width="320" />
</p>

# vuscarB

**Bounded counterexample search for complex code and system behavior.**

vuscarB is a small, local-first toolkit (engine + reusable agent skills) for turning difficult code paths or behavioral claims into an explicit mathematical/checkable model, then testing relations and searching for counterexamples.

Instead of only "running more tests", vuscarB frames a question as:
- **state** (what can vary),
- **transitions/relations** (what the code or spec allows),
- **property** (what must hold),
- and a **bounded search** for a concrete counterexample.

When a property fails inside the modeled scope, the result is a trace you can inspect. When no counterexample is found, the result is scoped to the model and bounds that were actually explored.

## What it is for

- Refuting incorrect invariants with concrete counterexamples.
- Making security-relevant logic testable from math/relations (authorization rules, state machines, parsers, protocol/metadata transitions, validation gaps).
- Producing reproducible, machine-readable evidence (`results.json`, traces, validation checks).
- Giving AI agents a disciplined workflow: model -> check -> validate trace -> report limits.

## Repository layout

This repository currently contains case-study modules built with the same pattern:

| Module | Purpose |
|---|---|
| [`f324-model-checker/`](f324-model-checker/) | Bounded explicit-state differential model checking case study (state/transition/property + counterexample traces). |
| [`f325-validation/`](f325-validation/) | Validation harness for claimed fixes / differential checks. |
| [`f326-model-repair/`](f326-model-repair/) | Model-repair style follow-up: encode the candidate fix and re-check the property. |

The included F324-F326 modules are **case studies** of the method applied to a real-world metadata/state-machine bug class. They are not the only intended use of vuscarB.

## How the method works

1. **Extract the claim.** Example: "this transition can never produce an invalid state."
2. **Model the minimal state.** Keep only variables that affect the property.
3. **Encode transitions.** Deterministic/state-mapped rules (pure Python in these modules).
4. **State properties.** Safety/invariant relations to prove or refute within bounds.
5. **Search.** Exhaustive within the declared finite scope (or explicitly bounded).
6. **Validate witnesses.** Reject spurious traces that are not justified by the model/source mapping.
7. **Report honestly.** A "no counterexample" result is scoped, not a whole-system proof.

## Quick start (case study module)

Requirements: Python 3.10+ (no third-party packages required for the included modules).

```bash
cd f324-model-checker
python3 run.py --out results.json
python3 -m unittest discover -s tests -p 'test_*.py' -v
```

Inspect `results.json` for the machine-readable summary and any counterexample trace.

## Result categories

Modules emit explicit outcomes such as:

- `COUNTEREXAMPLE_CONFIRMED_IN_MODEL`
- `NO_COUNTEREXAMPLE_WITHIN_EXHAUSTIVE_SCOPE`
- `SPURIOUS_COUNTEREXAMPLE_REJECTED`
- `MODEL_INCOMPLETE`
- `IMPLEMENTATION_MODEL_MISMATCH`
- `SEARCH_BOUND_REACHED`

## Limits (read this)

- A bounded model is **not** a full proof of the real system.
- Results depend on the model, properties, and bounds.
- No counterexample in-scope means "none found in this model/scope".
- These modules are for local analysis/verification workflows; they do not exploit targets.

## Status

Active research/tooling prototype. The interface and module layout may evolve as new case studies are added.

## License

No license file is currently declared in this repository. Add a license before external reuse/distribution expectations.
