# F324 Cache2 Automated Counterexample Search Engine

Executable bounded model checker for the Firefox 162.0.2 Cache2 metadata patch (Bug 2079409 / CVE-2026-147025).

## What this is
- A deterministic explicit-state explorer over a source-mapped transition model.
- A differential checker (`old` pre-patch vs `fixed` patched) for selected safety properties.
- A CEGAR-style validation loop that rejects traces whose transitions are not source-justified.
- Emits machine-readable JSON results and counterexample traces.

## Tooling inspection (this environment)
- Python: available (`python3` / WSL Python 3.14).
- Z3 Python bindings: **not installed**.
- Z3 binary: **not found**.
- TLA+/TLC (`tla2tools.jar`): **not found**.
- Apalache: **not found**.

No large toolchain was installed. The engine uses pure Python bounded explicit-state search + constraint evaluation. This is exhaustive only within the modeled finite scope.

## Scope / honesty
- Model is source-mapped to audited Firefox 162.0.2 code (see `model.py` `SRC` map and F321/F322 docs).
- It is **not** a whole-Firefox proof, not a Z3 bit-precise proof, and not TLA+ temporal proof.
- A `NO_COUNTEREXAMPLE_WITHIN_EXHAUSTIVE_SCOPE` result means no counterexample in this bounded model only.
- No Firefox source modified. No builds. No fuzzing. No dynamic exploitation.

## Run
From WSL:

```bash
cd /home/sentinel-lab-app/security-lab/projects/firefox/f324-model-checker
python3 run.py --out results.json
python3 -m unittest discover -s tests -p 'test_*.py' -v
```

From Windows PowerShell:

```powershell
wsl.exe -d Ubuntu -- bash -lc "cd /home/sentinel-lab-app/security-lab/projects/firefox/f324-model-checker && python3 run.py --out results.json"
wsl.exe -d Ubuntu -- bash -lc "cd /home/sentinel-lab-app/security-lab/projects/firefox/f324-model-checker && python3 -m unittest discover -s tests -p 'test_*.py' -v"
```

## Outputs
- `results.json` (default): machine-readable summary + traces.
- Exit code 0 when engine executed and self-tests/validation logic completed (results may still contain counterexamples by classification).

## Result categories
- `COUNTEREXAMPLE_CONFIRMED_IN_MODEL`
- `NO_COUNTEREXAMPLE_WITHIN_EXHAUSTIVE_SCOPE`
- `SPURIOUS_COUNTEREXAMPLE_REJECTED`
- `MODEL_INCOMPLETE`
- `IMPLEMENTATION_MODEL_MISMATCH`
- `SEARCH_BOUND_REACHED`
