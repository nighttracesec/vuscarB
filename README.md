# vuscarB — F324 Cache2 Automated Counterexample Search Engine

Executable bounded model checker for the Firefox 162.0.2 Cache2 metadata patch (Bug 2079409 / CVE-2026-147025).

The tool is named **vuscarB**. It explores a source-mapped state model, applies enabled transitions, checks security properties, and searches for counterexamples with verifiable, source-validated traces.

## What this is
- A deterministic explicit-state explorer (BFS) over a source-mapped transition model.
- A differential checker (`old` counterfactual control vs `fixed` patched) for selected safety properties.
- A CEGAR-style validation loop that checks trace validity and rejects traces whose transitions are not source-justified.
- Emits machine-readable JSON results and counterexample traces.

## Tooling inspection (this environment)
- Python: available (`python3` / WSL Python 3.14).
- Z3 Python bindings: **not installed**.
- Z3 binary: **not found**.
- TLA+/TLC (`tla2tools.jar`): **not found**.
- Apalache: **not found**.

No large toolchain was installed. The engine uses pure Python bounded explicit-state search + constraint evaluation. It is exhaustive only within the modeled finite scope.

## Scope / honesty
- Model is source-mapped to audited Firefox 162.0.2 code (see `model.py` `SRC` map and `F325-COUNTEREXAMPLE-VALIDATION.md`).
- `T_FIXED` maps to the `628e0b6a28ac` shrink guard in `CacheFileMetadata::OnDataRead` (`size < int64_t(mBufSize)` => `InitEmptyMetadata` + `NS_OK`, no parse).
- `T_OLD` is a counterfactual control with that guard removed; it is **not** a reconstruction of the full historical pre-patch implementation. `309ff5d00d5e` (`CacheStorageService.cpp` pin-status deferral) is not modeled.
- Some `SRC` labels in the frozen baseline (`results.json`, SHA-256 `211d1cb7...`) contain stale entries (`IsBufSizeValid`, `NS_ERROR_UNEXPECTED`); see `F325-COUNTEREXAMPLE-VALIDATION.md` section 6.
- It is **not** a whole-Firefox proof, not a Z3 bit-precise proof, and not a TLA+ temporal proof.
- `NO_COUNTEREXAMPLE_WITHIN_EXHAUSTIVE_SCOPE` means no counterexample in this bounded model only.
- No Firefox source modified. No builds. No fuzzing. No dynamic exploitation.

## Run
From WSL:

```bash
cd /home/sentinel-lab-app/security-lab/projects/firefox/f324-model-checker
PYTHONPATH=. python3 run.py --out results.json
PYTHONPATH=. python3 -m unittest discover -s tests -p 'test_*.py' -v
PYTHONPATH=. python3 f325_validation.py
PYTHONPATH=. python3 f325_report.py
```

From Windows PowerShell:

```powershell
wsl.exe -d Ubuntu -- bash -lc "cd /home/sentinel-lab-app/security-lab/projects/firefox/f324-model-checker && PYTHONPATH=. python3 run.py --out results.json"
wsl.exe -d Ubuntu -- bash -lc "cd /home/sentinel-lab-app/security-lab/projects/firefox/f324-model-checker && PYTHONPATH=. python3 -m unittest discover -s tests -p 'test_*.py' -v"
```

## Outputs
- `results.json`: frozen F324 baseline (machine-readable summary + 2 old-model traces, 0 fixed-model counterexamples; SHA-256 `211d1cb7588b2ee902f6dadf4656c381d0081097a372dc645bb0e8a4ebb31d3e`).
- `results_f325.json`: F325 source-validation status added per trace + mutation and scope audits (`tool_name: vuscarB`).
- `f325_validation_results.json`: mutation A-F outcomes and exact finite-state scope audit.
- `F325-COUNTEREXAMPLE-VALIDATION.md`: full validation report.
- Exit code 0 when engine executed; results may still contain counterexamples by classification.

## F325 headline result
Both F324 old-model counterexamples are `SOURCE_IMPOSSIBLE_TRANSITION` (+ `EVENT_ORDER_INVALID`): they depend on an invented `no-FD doom -> mFileSize=-1` branch and on a schedulable window between `PR_Read` completion and `OnDataRead`, neither of which exists in Firefox 162.0.2. `OnDataRead` runs inline inside `ReadEvent::InlineRun`; `DoomFileInternal` never writes `-1`; `MOZ_ASSERT(size != -1)` guards both `ReadMetadata` and `OnDataRead`. Fixed model: 0 confirmed; 13/13 engine tests pass.

## Result categories
- `COUNTEREXAMPLE_CONFIRMED_IN_MODEL`
- `NO_COUNTEREXAMPLE_WITHIN_EXHAUSTIVE_SCOPE`
- `SPURIOUS_COUNTEREXAMPLE_REJECTED`
- `MODEL_INCOMPLETE`
- `IMPLEMENTATION_MODEL_MISMATCH`
- `SEARCH_BOUND_REACHED`

Source-validation statuses added in F325:
- `SOURCE_VALIDATED_REACHABLE`
- `SOURCE_IMPOSSIBLE_TRANSITION`
- `CALLBACK_LIFETIME_INVALID`
- `EVENT_ORDER_INVALID`
- `MODEL_ASSUMPTION_UNPROVEN`
- `HISTORICAL_BEHAVIOR_NOT_RECONSTRUCTED`
