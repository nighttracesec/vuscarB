# vuscarB — executable bounded counterexample search engine

Named **vuscarB**. Bounded, deterministic explicit-state model checker for the Firefox 162.0.2 Cache2 metadata patch (Bug 2079409 / CVE-2026-147025).

## Layout
- `f324-model-checker/` — **immutable F324 baseline**. Do not modify (`results.json` SHA-256 `211d1cb7588b2ee902f6dadf4656c381d0081097a372dc645bb0e8a4ebb31d3e`; manifest `f325-validation/F324-IMMUTABLE-SHA256.txt`).
- `f325-validation/` — isolated F325 validation; `results-f325.json`, `F325-COUNTEREXAMPLE-VALIDATION.md`. Both F324 counterexamples rejected as `SOURCE_IMPOSSIBLE_TRANSITION` + `EVENT_ORDER_INVALID`.
- `f326-model-repair/` — authorized source-faithful model repair & re-exploration; `results-f326.json`, `README.md`. Removes the invented `-1` doom and pending-inline-callback window; both modes now 0 confirmed (36 states, 10 transitions).

## Commands
```bash
cd f324-model-checker && PYTHONPATH=. python3 run.py --out results.json
cd f325-validation && python3 f325_validation.py && python3 f325_report.py
cd f326-model-repair && PYTHONPATH=. python3 run.py --out results-f326.json
```

`.gitattributes` `* -text` preserves exact LF hashes across platforms.
