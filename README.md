# vuscarB — executable bounded counterexample search engine

Named **vuscarB**. Bounded, deterministic explicit-state model checker for the Firefox 162.0.2 Cache2 metadata patch (Bug 2079409 / CVE-2026-147025).

## Layout
- `f324-model-checker/` — **immutable F324 baseline**. Do not modify. See `f325-validation/F324-IMMUTABLE-SHA256.txt` for recorded SHA-256 hashes of every file (`results.json` = `211d1cb7588b2ee902f6dadf4656c381d0081097a372dc645bb0e8a4ebb31d3e`).
- `f325-validation/` — all F325 counterexample-validation work, separate from F324. Validated results in `results-f325.json`, report in `F325-COUNTEREXAMPLE-VALIDATION.md`.

## Run F324 baseline (immutable)
```bash
cd f324-model-checker
PYTHONPATH=. python3 run.py --out results.json
PYTHONPATH=. python3 -m unittest discover -s tests -p 'test_*.py' -v
```

## Run F325 validation (reads F324 read-only, writes only in f325-validation/)
```bash
cd f325-validation
python3 f325_validation.py
python3 f325_report.py
```

## F324 baseline result
- 13/13 engine tests pass.
- Old counterfactual model: 2 confirmed counterexamples in-model.
- Fixed model: 0 counterexamples within explored scope (107 states, 17 transition rules, finite domains `{0,8,16,200}`).
- Patch effect observed. No Z3/TLA+ (pure Python BFS). Not a whole-Firefox proof.

## F325 headline result
Both F324 old-model counterexamples are `SOURCE_IMPOSSIBLE_TRANSITION` (+ `EVENT_ORDER_INVALID`): they depend on an invented `no-FD doom -> mFileSize=-1` branch and on a schedulable window between `PR_Read` completion and `OnDataRead`, neither of which exists in Firefox 162.0.2. `OnDataRead` runs inline inside `ReadEvent::InlineRun`; `DoomFileInternal` never writes `-1`; `MOZ_ASSERT(size != -1)` guards both `ReadMetadata` and `OnDataRead`. No dynamic exploitation, build, or fuzzing performed.
