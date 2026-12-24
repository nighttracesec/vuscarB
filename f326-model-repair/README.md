# F326 — Source-faithful model repair & re-exploration (vuscarB)

Authorization: user approved repairing the model to remove the F325-falsified transitions and re-exploring. F324 baseline (`f324-model-checker/`) and F325 validation (`f325-validation/`) are untouched; their SHA-256 manifests are preserved here (`F325-BASELINE-SHA256.txt`, and `f325-validation/F324-IMMUTABLE-SHA256.txt`).

## Repairs applied vs F324
1. Removed `doom_open_run_nofd_set_invalid_minus1` and `doom_close_helper_run_set_minus1` (the invented `-1` writers). `DoomFileInternal` (`CacheFileIOManager.cpp:2489-2590`) sets `mIsDoomed=true`, closes `mFD` via `MaybeReleaseNSPRHandleInternal`, moves the file, removes the index entry, calls `CacheStorageService::CacheFileDoomed` — it never writes `mFileSize=-1` or `mInvalid`. Replaced with `doom_open_run_close_fd_no_size_write` (validator asserts `H_cached` and `invalid` unchanged).
2. Removed the schedulable `read_done_event_pending` / `DoneEvent` window. `ReadEvent::InlineRun` (`CacheFileIOManager.cpp:721-800`) calls `ReadInternal` and immediately `cb->OnDataRead(mHandle,mBuf,rv)` inline; modeled as atomic `read_event_inline_*` transitions. OPEN_PRIORITY=0 doom can still preempt a *queued* READ event, closing `mFD` before `PR_Read`, which then fails closed via `InitEmptyMetadata` (no parse).
3. Removed `no_fd_doom_case` initial state and the `-1` value from doom effects.
4. Enforced `PR_Read` short-read/bounds failure against both `F_phys` and `H_cached` (`MOZ_ASSERT(aOffset+aCount<=mFileSize)` at `2105`, `bytesRead != aCount -> NS_ERROR_FAILURE` at `2113-2116`).
5. Corrected `SRC`: removed `IsBufSizeValid` and `NS_ERROR_UNEXPECTED`; added exact 162.0.2 line refs for `ReadMetadata`, `OnDataRead`, `ReadEvent::InlineRun`, `DoomFileInternal`, `MaybeReleaseNSPRHandleInternal`, `MOZ_ASSERT(size != -1)`, `InitEmptyMetadata`.

## Result (source-faithful initial-read model)
- `old` (counterfactual no-shrink-guard control): **0 confirmed**, `NO_COUNTEREXAMPLE_WITHIN_EXHAUSTIVE_SCOPE`.
- `fixed` (source-observed 162.0.2): **0 confirmed**, `NO_COUNTEREXAMPLE_WITHIN_EXHAUSTIVE_SCOPE`.
- `patch_effect_observed: false` — 36 unique states, 10 transition names per mode.
- Reason: no real `mFileSize` shrink writer runs during initial metadata read before `ready`/`output_active` (`WriteInternal:2364` and `TruncateSeekSetEOFInternal:2998,3010` are post-ready), and `DoomFileInternal` never writes `-1`. Therefore the `628e0b6a28ac` shrink guard (`size < int64_t(mBufSize)`) is unreachable in the source-faithful initial-read scope, and both F324 counterexamples collapse.

## Sensitivity (explicitly UNSOURCED, rejected by validator)
Hook `HYPOTHETICAL_post_read_shrink_*` asserts an interleaving where `mHandle->FileSize()` shrinks after `PR_Read` succeeded but before inline `OnDataRead` reads `size` — a window that does not exist in 162.0.2. With the hook enabled:
- `old`: 18 candidate bad states, **all** classified `SOURCE_IMPOSSIBLE_TRANSITION` (0 confirmed).
- `fixed`: 0 candidates (the `628e0b6a28ac` guard blocks them even under the unsourced hypothesis).
This isolates the conditional guard effect while keeping the source-faithful result honest: the old-model differential in F324 depended entirely on an unsourced transition.

## Honest limitations
- `HISTORICAL_BEHAVIOR_NOT_RECONSTRUCTED`: the real CVE-2026-147025 trigger (if any) is not reproduced by this bounded initial-read model; it may require a post-ready/interleaved `mFileSize` writer with a real callback window not present here.
- `309ff5d00d5e` (`CacheStorageService` pin-status deferral) still not modeled.
- Pure-Python bounded explicit-state (no Z3/TLA+); finite representative numeric domains `{0,8,16,200}`. Not a whole-Firefox proof. No builds, fuzzing, or dynamic exploitation.

## Commands
```bash
PYTHONPATH=. python3 -m unittest discover -s tests -p 'test_*.py' -v   # 7/7 OK
PYTHONPATH=. python3 run.py --out results-f326.json                    # results-f326.json
```
