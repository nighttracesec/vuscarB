# F325 — COUNTEREXAMPLE VALIDATION / MODEL FALSIFICATION

Tool: **vuscarB**. F324 baseline preserved immutable at `projects/firefox/f324-model-checker/` (`results.json` SHA-256 `211d1cb7588b2ee902f6dadf4656c381d0081097a372dc645bb0e8a4ebb31d3e`; full manifest `F324-IMMUTABLE-SHA256.txt`). All F325 work lives in `projects/firefox/f325-validation/`.

Objective: prove or falsify the two F324 old-model counterexamples against Firefox 162.0.2 source. No F324 source file, test or result was modified. No Firefox source modified, no build, no fuzz, no dynamic/production testing.

**Headline result**: both traces are artifacts of the abstraction (`SOURCE_IMPOSSIBLE_TRANSITION` + `EVENT_ORDER_INVALID`). The critical `no-FD doom -> mFileSize=-1 -> pending OnDataRead -> parse` chain does not exist in 162.0.2. No residual valid path in the patched implementation, no confirmed historical reproduction of CVE-2026-147025 from these traces, and an unresolved limitation remains: the historical pre-patch shrink path was not reconstructed from pre-`628e0b6a28ac` source.

## 1. Exact traces (not summarized)

The two traces share the same core: `plan_readmeta_dispatch_read -> readinternal_ok_queue_doneevent -> doomfile_dispatch_open_priority -> doom_open_run_nofd_set_invalid_minus1 -> ondataread_old_shrink_no_guard_parse`. T2 inserts `env_external_truncate_file_only` and reorders doom dispatch before `PR_Read`; they are minor variants of the same underlying `stale-size + no-FD doom + metadata parse` path, not independent bug classes.

### T1 — depth 5, final F_phys=200

**Exact initial state**
```text
H_cached=200, F_phys=200, phase=init, no_fd_doom_case=True
```

**Every transition in execution order (before -> after, source, assumption)**
Step 1: `plan_readmeta_dispatch_read`
- source: `netwerk/cache2/CacheFileMetadata.cpp:206-292;netwerk/cache2/CacheFileIOManager.cpp:~2070-2142 (PR_Read on IO thread, posts DoneEvent READ)`
- assumption: `ReadMetadata plans B/O from H_cached and dispatches CacheFileIOManager::Read`
- before: `H_cached=200, F_phys=200, phase=init, no_fd_doom_case=True`
- after:  `H_cached=200, F_phys=200, phase=read_dispatched, B=200, no_fd_doom_case=True`

Step 2: `readinternal_ok_queue_doneevent`
- source: `netwerk/cache2/CacheFileIOManager.cpp:~2070-2142 (PR_Read on IO thread, posts DoneEvent READ);netwerk/cache2/CacheFileIOManager.cpp:298-340 (DoneEvent -> OnFileRead)`
- assumption: `PR_Read read B bytes; posts DoneEvent(status=NS_OK) on READ priority`
- before: `H_cached=200, F_phys=200, phase=read_dispatched, B=200, no_fd_doom_case=True`
- after:  `H_cached=200, F_phys=200, phase=read_done, B=200, read_result=ok, bytes_read=200, no_fd_doom_case=True, read_done_event_pending=True`

Step 3: `doomfile_dispatch_open_priority`
- source: `CacheFileIOManager.cpp:360-395 (dispatch OPEN_PRIORITY DoomFileEvent)`
- assumption: `CacheFileIOManager::DoomFile dispatches DoomFileEvent at OPEN_PRIORITY`
- before: `H_cached=200, F_phys=200, phase=read_done, B=200, read_result=ok, bytes_read=200, no_fd_doom_case=True, read_done_event_pending=True`
- after:  `H_cached=200, F_phys=200, phase=read_done, B=200, read_result=ok, bytes_read=200, no_fd_doom_case=True, read_done_event_pending=True, doom_open_pending=True`

Step 4: `doom_open_run_nofd_set_invalid_minus1`
- source: `CacheFileIOManager.cpp no-fd special branch: sets mInvalid and mFileSize=-1 at OPEN_PRIORITY`
- assumption: `no-fd doom special case: sets invalid and mFileSize=-1 at OPEN_PRIORITY (no CLOSE helper)`
- before: `H_cached=200, F_phys=200, phase=read_done, B=200, read_result=ok, bytes_read=200, no_fd_doom_case=True, read_done_event_pending=True, doom_open_pending=True`
- after:  `H_cached=-1, F_phys=200, invalid=True, doomed=True, phase=read_done, B=200, read_result=ok, bytes_read=200, no_fd_doom_case=True, read_done_event_pending=True`

Step 5: `ondataread_old_shrink_no_guard_parse`
- source: `CacheFileMetadata.cpp OnDataRead pre-309ff5d00d5e: no shrink guard (size<mBufSize), failed read path weaker`
- assumption: `old: no shrink guard; successful read but stale/larger B may be parsed (unsafe state)`
- before: `H_cached=-1, F_phys=200, invalid=True, doomed=True, phase=read_done, B=200, read_result=ok, bytes_read=200, no_fd_doom_case=True, read_done_event_pending=True`
- after:  `H_cached=-1, F_phys=200, invalid=True, doomed=True, phase=cb_done, B=200, read_result=ok, bytes_read=200, no_fd_doom_case=True, metadata_state=parsed, listener_status=ok, parser_ran=True, parsed_with_size_inconsistency=True, parsed_after_invalidation=True`

**Violated invariants**
- `P1_no_parse_on_size_inconsistency`: P1/P4: metadata parsed while buffer/size invariant was inconsistent at parse time
- `P3_no_invalid_metadata_trusted`: P3: size-inconsistent metadata accepted as parsed/valid
- `P4_no_bypass_of_size_validation`: P1/P4: metadata parsed while buffer/size invariant was inconsistent at parse time
- `P6_event_lifetime_no_unsafe_parser_state`: P6: parser ran on buffer with stale size inconsistency

**Why the fixed model blocks this trace**
`628e0b6a28ac` adds in `OnDataRead()` after `int64_t size = mHandle->FileSize(); MOZ_ASSERT(size != -1);`:
```cpp
if (size < int64_t(mBufSize)) {
  LOG(("CacheFileMetadata::OnDataRead() - File shrank during metadata read, "
       "creating empty metadata. ..."));
  InitEmptyMetadata();
  mListener.swap(listener);
  return NS_OK;
}
```
With `size = -1` and `mBufSize = 200`, `-1 < 200` is true, so `InitEmptyMetadata()` + `notify NS_OK` runs and the parser is never reached. In the frozen fixed run, `ondataread_fixed_shrink_guard` replaces `ondataread_old_shrink_no_guard_parse` and produces 0 confirmed counterexamples.

**Source-validation classification**: `SOURCE_IMPOSSIBLE_TRANSITION`
- EVENT_ORDER_INVALID: OnDataRead is called synchronously inside ReadEvent::InlineRun (CacheFileIOManager.cpp:770, 783); there is no pending DoneEvent that survives while an OPEN_PRIORITY doom event runs.
- SOURCE_IMPOSSIBLE_TRANSITION: DoomFileInternal (CacheFileIOManager.cpp:2489-2590) never sets mFileSize=-1 and never sets mInvalid; it sets mIsDoomed=true, moves the file to the doomed dir, and calls MaybeReleaseNSPRHandleInternal(aHandle, true).
- SOURCE_IMPOSSIBLE_TRANSITION: mFileSize=-1 exists only in CacheFileHandle constructors (CacheFileIOManager.cpp:184, 209); no runtime writer sets -1.
- SOURCE_IMPOSSIBLE_TRANSITION: MOZ_ASSERT(size != -1) at OnDataRead (CacheFileMetadata.cpp:831) and ReadMetadata (CacheFileMetadata.cpp:214); with size=-1 and mBufSize>0, the shrink condition size < int64_t(mBufSize) is always true, so the failed/shrink path (InitEmptyMetadata) runs, never the parser.

### T2 — depth 6, final F_phys=8

**Exact initial state**
```text
H_cached=200, F_phys=200, phase=init, no_fd_doom_case=True
```

**Every transition in execution order (before -> after, source, assumption)**
Step 1: `plan_readmeta_dispatch_read`
- source: `netwerk/cache2/CacheFileMetadata.cpp:206-292;netwerk/cache2/CacheFileIOManager.cpp:~2070-2142 (PR_Read on IO thread, posts DoneEvent READ)`
- assumption: `ReadMetadata plans B/O from H_cached and dispatches CacheFileIOManager::Read`
- before: `H_cached=200, F_phys=200, phase=init, no_fd_doom_case=True`
- after:  `H_cached=200, F_phys=200, phase=read_dispatched, B=200, no_fd_doom_case=True`

Step 2: `doomfile_dispatch_open_priority`
- source: `CacheFileIOManager.cpp:360-395 (dispatch OPEN_PRIORITY DoomFileEvent)`
- assumption: `CacheFileIOManager::DoomFile dispatches DoomFileEvent at OPEN_PRIORITY`
- before: `H_cached=200, F_phys=200, phase=read_dispatched, B=200, no_fd_doom_case=True`
- after:  `H_cached=200, F_phys=200, phase=read_dispatched, B=200, no_fd_doom_case=True, doom_open_pending=True`

Step 3: `env_external_truncate_file_only`
- source: `environment: external filesystem truncation changes F_phys but does NOT call any mFileSize writer in CacheFileIOManager`
- assumption: `external truncation changes file size on disk but no CacheFileIOManager mFileSize writer runs`
- before: `H_cached=200, F_phys=200, phase=read_dispatched, B=200, no_fd_doom_case=True, doom_open_pending=True`
- after:  `H_cached=200, F_phys=8, phase=read_dispatched, B=200, no_fd_doom_case=True, doom_open_pending=True`

Step 4: `readinternal_ok_queue_doneevent`
- source: `netwerk/cache2/CacheFileIOManager.cpp:~2070-2142 (PR_Read on IO thread, posts DoneEvent READ);netwerk/cache2/CacheFileIOManager.cpp:298-340 (DoneEvent -> OnFileRead)`
- assumption: `PR_Read read B bytes; posts DoneEvent(status=NS_OK) on READ priority`
- before: `H_cached=200, F_phys=8, phase=read_dispatched, B=200, no_fd_doom_case=True, doom_open_pending=True`
- after:  `H_cached=200, F_phys=8, phase=read_done, B=200, read_result=ok, bytes_read=200, no_fd_doom_case=True, read_done_event_pending=True, doom_open_pending=True`

Step 5: `doom_open_run_nofd_set_invalid_minus1`
- source: `CacheFileIOManager.cpp no-fd special branch: sets mInvalid and mFileSize=-1 at OPEN_PRIORITY`
- assumption: `no-fd doom special case: sets invalid and mFileSize=-1 at OPEN_PRIORITY (no CLOSE helper)`
- before: `H_cached=200, F_phys=8, phase=read_done, B=200, read_result=ok, bytes_read=200, no_fd_doom_case=True, read_done_event_pending=True, doom_open_pending=True`
- after:  `H_cached=-1, F_phys=8, invalid=True, doomed=True, phase=read_done, B=200, read_result=ok, bytes_read=200, no_fd_doom_case=True, read_done_event_pending=True`

Step 6: `ondataread_old_shrink_no_guard_parse`
- source: `CacheFileMetadata.cpp OnDataRead pre-309ff5d00d5e: no shrink guard (size<mBufSize), failed read path weaker`
- assumption: `old: no shrink guard; successful read but stale/larger B may be parsed (unsafe state)`
- before: `H_cached=-1, F_phys=8, invalid=True, doomed=True, phase=read_done, B=200, read_result=ok, bytes_read=200, no_fd_doom_case=True, read_done_event_pending=True`
- after:  `H_cached=-1, F_phys=8, invalid=True, doomed=True, phase=cb_done, B=200, read_result=ok, bytes_read=200, no_fd_doom_case=True, metadata_state=parsed, listener_status=ok, parser_ran=True, parsed_with_size_inconsistency=True, parsed_after_invalidation=True`

**Violated invariants**
- `P1_no_parse_on_size_inconsistency`: P1/P4: metadata parsed while buffer/size invariant was inconsistent at parse time
- `P3_no_invalid_metadata_trusted`: P3: size-inconsistent metadata accepted as parsed/valid
- `P4_no_bypass_of_size_validation`: P1/P4: metadata parsed while buffer/size invariant was inconsistent at parse time
- `P6_event_lifetime_no_unsafe_parser_state`: P6: parser ran on buffer with stale size inconsistency

**Why the fixed model blocks this trace**
`628e0b6a28ac` adds in `OnDataRead()` after `int64_t size = mHandle->FileSize(); MOZ_ASSERT(size != -1);`:
```cpp
if (size < int64_t(mBufSize)) {
  LOG(("CacheFileMetadata::OnDataRead() - File shrank during metadata read, "
       "creating empty metadata. ..."));
  InitEmptyMetadata();
  mListener.swap(listener);
  return NS_OK;
}
```
With `size = -1` and `mBufSize = 200`, `-1 < 200` is true, so `InitEmptyMetadata()` + `notify NS_OK` runs and the parser is never reached. In the frozen fixed run, `ondataread_fixed_shrink_guard` replaces `ondataread_old_shrink_no_guard_parse` and produces 0 confirmed counterexamples.

**Source-validation classification**: `SOURCE_IMPOSSIBLE_TRANSITION`
- SOURCE_IMPOSSIBLE_TRANSITION: readinternal_ok_queue_doneevent with F_phys=8 and B=200 contradicts ReadInternal: PR_Read returns bytesRead=8 != aCount=200 => NS_ERROR_FAILURE (CacheFileIOManager.cpp:2113-2116); MOZ_ASSERT(aOffset + aCount <= aHandle->mFileSize) at 2105; OnDataRead then takes NS_FAILED(aResult) path (InitEmptyMetadata, no parse).
- SOURCE_IMPOSSIBLE_TRANSITION + EVENT_ORDER_INVALID: same no-FD doom / -1 / pending-callback artifacts as T1.

## 2. Audit of the no-FD doom transition

The transition `doom_open_run_nofd_set_invalid_minus1` (and `SRC["DoomFileInternal_nofd"]`) has **no corresponding source branch** in `release-162.0.2/netwerk/cache2/CacheFileIOManager.cpp`.

Exact source evidence:
- `CacheFileIOManager::DoomFile` (`2465-2487`): checks `aHandle->IsClosed()`, dispatches `DoomFileEvent` at `CacheIOThread::OPEN_PRIORITY`.
- `DoomFileEvent::Run` (`857-888`) -> `DoomFileInternal(mHandle)`.
- `DoomFileInternal` (`2489-2590`): early return if `IsDoomed()`; optional pinning-deferral switch; if `mFileExists` calls `MaybeReleaseNSPRHandleInternal(aHandle, true)`, `GetDoomedFile`, `mFile->MoveToNative(...)`; `CacheIndex::RemoveEntry`; `aHandle->mIsDoomed = true`; `CacheStorageService::CacheFileDoomed`. It **never assigns `mFileSize = -1` and never assigns `mInvalid = true`**.
- `grep -n "mFileSize" CacheFileIOManager.cpp`: `-1` appears only in the two `CacheFileHandle` constructors (`184`, `209`). Runtime writers are `1813/1864/1869` and `1939/1964/1967` (open/stat), `2407/2429/2433` (`WriteInternal`), `3010` (`TruncateSeekSetEOFInternal`), `4103` (close/clear). None is a doom path.
- `mInvalid = true` appears only at `WriteInternal:2364`, `TruncateSeekSetEOFInternal:2998`, and via `CacheFileHandle::SetInvalid()` (`CacheFileIOManager.h:77`) called only from `CacheFileMetadata::InitEmptyMetadata()` (`CacheFileMetadata.cpp:997`).

Critical condition chain:

| Condition | Source verdict |
|---|---|
| `ReadMetadata()` captures size | YES (`CacheFileMetadata.cpp:213`, `int64_t size = mHandle->FileSize(); MOZ_ASSERT(size != -1);`) |
| `PR_Read` succeeds | Possible in isolation (`ReadInternal:2113-2116`), but fails if doom already closed `mFD` or external truncation made `bytesRead != aCount` |
| DoneEvent pending | **NO** — `ReadEvent::InlineRun` calls `cb->OnDataRead(mHandle, mBuf, rv)` synchronously inside the READ event (`CacheFileIOManager.cpp:770`, `783`, `OnComplete:786`); no separate pending callback spans an OPEN_PRIORITY doom |
| No-FD Doom branch executes | **NO** — no such branch in `DoomFileInternal`; doom always runs `MaybeReleaseNSPRHandleInternal(aHandle, true)` when `mFileExists` |
| Same handle has `mFileSize = -1` | **NO** — never set at runtime; `MOZ_ASSERT(size != -1)` in `ReadMetadata:214` and `OnDataRead:831` |
| Callback remains valid / same handle | Handle object lifetime is preserved by `RefPtr<CacheFileHandle> mHandle` in `ReadEvent` (`738`, `786`), so this alone is not `CALLBACK_LIFETIME_INVALID`, but its `mFD` is closed by doom (`PR_Close(fd)` at `MaybeReleaseNSPRHandleInternal:2768`) |
| `OnDataRead` callback result stays `NS_SUCCEEDED` | **NO** if doom ran before `ReadInternal`: `mFD = nullptr` -> `OpenNSPRHandle` on moved/gone file -> `NS_ERROR_NOT_AVAILABLE` / failure -> `NS_FAILED(aResult)` -> `InitEmptyMetadata` (`OnDataRead:793-802`) |
| Parser reached without patch | **NO** for `-1`: `size < int64_t(mBufSize)` is true for `size=-1, mBufSize>0`; in patched 162.0.2 it triggers `InitEmptyMetadata` + `NS_OK` (`833-843`) |

Exact source-level reason of impossibility: the model invented both the `mFileSize=-1` doom effect and a schedulable window between `PR_Read` completion and `OnDataRead`. In the real code `OnDataRead` is the inline continuation of `ReadEvent`, and doom never writes `-1`.

## 3. Event scheduling validation

Real priorities (`CacheIOThread.h:44-55`): `OPEN_PRIORITY=0 < READ_PRIORITY < READ=4 < CLOSE=5`. `Read()` dispatches `ReadEvent` at `READ_PRIORITY` if `aHandle->IsPriority()` else `READ` (`CacheFileIOManager.cpp:2063-2064`); `DoomFile()` dispatches `DoomFileEvent` at `OPEN_PRIORITY` (`2482`).

T1 queue-state reconstruction vs model:

| Step | Model queues (pending) | Source reality |
|---|---|---|
| 1 `plan_readmeta_dispatch_read` | READ queued | `ReadEvent` queued at READ/READ_PRIORITY (`2063`) |
| 2 `readinternal_ok_queue_doneevent` | READ callback pending (`read_done_event_pending=True`) | `ReadEvent::InlineRun` runs `ReadInternal` **and immediately calls `OnDataRead`** (`744`, `770`); no callback remains pending |
| 3 `doomfile_dispatch_open_priority` | OPEN queued while READ callback pending | OPEN_PRIORITY=0 can preempt a *queued* READ event, but cannot interpose into an already-running `ReadEvent::InlineRun` |
| 4 `doom_open_run_nofd_set_invalid_minus1` | `H_cached=-1`, `invalid=True` | `DoomFileInternal` sets `mIsDoomed=true`, closes `mFD` via `MaybeReleaseNSPRHandleInternal`, does not touch `mFileSize` |
| 5 `ondataread_old_shrink_no_guard_parse` | callback runs after `-1` | Cannot happen: callback already ran inline at step 2 with valid `size`; if doom ran first, `ReadInternal` fails and `OnDataRead` takes the failed path |

T2 differs only by dispatching Doom at `phase=init` and injecting `env_external_truncate_file_only` (`F_phys: 200 -> 8`) before `PR_Read`. With `B=200`, `PR_Read` returns `8 != 200` => `NS_ERROR_FAILURE` (`2115-2116`), so `OnDataRead` receives a failed result and never parses. Both traces are `EVENT_ORDER_INVALID`.

## 4. Adversarial model mutation

Harness: `f325-validation/f325_validation.py` monkeypatches `enabled_transitions` / `on_data_read_transition` on the immutable F324 engine in memory only; results in `f325_validation_results.json`. F324 files on disk untouched.

| Mutation | Old status | Old CEX | Fixed status | Fixed CEX | T1 present | T2 present |
|---|---|---:|---|---:|---|---|
| A: disable `doom_open_run_nofd_set_invalid_minus1` | `NO_COUNTEREXAMPLE_WITHIN_EXHAUSTIVE_SCOPE` | 0 | `NO_COUNTEREXAMPLE_WITHIN_EXHAUSTIVE_SCOPE` | 0 | False | False |
| B: no Doom dispatch during pending callback / `read_dispatched` | `COUNTEREXAMPLE_CONFIRMED_IN_MODEL` | 2 | `NO_COUNTEREXAMPLE_WITHIN_EXHAUSTIVE_SCOPE` | 0 | True | True |
| C: cancel `OnDataRead` callback when invalid/doomed/-1 | `NO_COUNTEREXAMPLE_WITHIN_EXHAUSTIVE_SCOPE` | 0 | `NO_COUNTEREXAMPLE_WITHIN_EXHAUSTIVE_SCOPE` | 0 | False | False |
| D: require successful `PR_Read` before no-FD Doom | `COUNTEREXAMPLE_CONFIRMED_IN_MODEL` | 2 | `NO_COUNTEREXAMPLE_WITHIN_EXHAUSTIVE_SCOPE` | 0 | True | True |
| E: callback requires original handle (`H_cached != -1`) | `NO_COUNTEREXAMPLE_WITHIN_EXHAUSTIVE_SCOPE` | 0 | `NO_COUNTEREXAMPLE_WITHIN_EXHAUSTIVE_SCOPE` | 0 | False | False |
| F: remove patched shrink guard in fixed model | `COUNTEREXAMPLE_CONFIRMED_IN_MODEL` | 2 | `COUNTEREXAMPLE_CONFIRMED_IN_MODEL` | 2 | True | True |

Interpretation:
- **A, C, E** eliminate both traces -> the entire counterexample set depends on the invented `no-FD -> -1` transition and on allowing `OnDataRead` to run after `H_cached=-1`.
- **B** does *not* eliminate them because Doom may still be dispatched at `phase=init` and its OPEN_PRIORITY event executes after READ completes; this exposes a second hidden abstraction (dispatch-time vs run-time ordering).
- **D** does *not* eliminate them because in both traces `read_result == "ok"` when the no-FD doom transition fires; requiring a prior successful read is not the missing constraint.
- **F** makes the fixed model behave exactly like the old model (2 confirmed), confirming the whole differential effect observed in F324 is attributable to the `628e0b6a28ac` shrink guard, not to any other modeled transition.

## 5. Audit of "exhaustive"

Exact finite state space of frozen F324 (both modes):
- Numeric constants: `HEADER_MIN=16`, `K_MIN_METADATA_READ=1024`, `K_MAX_METADATA_SIZE=262144`, `K_ALIGN=4096`.
- Initial states (5): (H_cached=0, F_phys=0, no_fd_doom_case=False); (H_cached=8, F_phys=8, no_fd_doom_case=False); (H_cached=16, F_phys=16, no_fd_doom_case=False); (H_cached=200, F_phys=200, no_fd_doom_case=False); (H_cached=200, F_phys=200, no_fd_doom_case=True).
- Variable domains:
  - `H_cached`: integers reachable from initial sizes {0,8,16,200} plus -1 (invalidation) and truncate targets {0,8,40}
  - `F_phys`: initial size or 8 (external truncation) or truncate targets {0,8,40}
  - `B`: plan_buf_size(H_cached) => 0 for H=0, else H - (H//4096)*4096; values {0,16,200}
  - `O`: (offset//4096)*4096; values {0}
  - `phase`: {init, read_dispatched, read_done, cb_done}
  - `read_result`: {none, ok, fail}
  - `booleans`: invalid, doomed, ready, output_active, alt_data_ctx, no_fd_doom_case, read_done_event_pending, doom_open_pending, doom_close_helper_pending, parser_ran, guard_triggered, parsed_with_size_inconsistency, parsed_after_invalidation
  - `metadata_state`: {none, empty, parsed}
  - `listener_status`: {none, ok, other_error}
- Unique states explored: **107** (old), **107** (fixed).
- Distinct transition names exercised: **17**.
- Max depth config: **20**; max states config: **50000**; max trace depth observed: **6**.
- State deduplication: visited set keyed on State.key() (full tuple of all fields); depth excluded from key; BFS first-shortest-trace.
- Pruning: no transition pruning; max_depth and max_states guards; ns.key() in visited suppresses enqueue.
- All enabled transitions examined: **True** within these finite domains.

Transition names: `doom_close_helper_run_set_minus1`, `doom_open_run_activefd_queue_close_helper`, `doom_open_run_nofd_set_invalid_minus1`, `doomfile_dispatch_open_priority`, `env_external_truncate_file_only`, `ondataread_fail_fixed_safe`, `ondataread_fail_old_weaker`, `ondataread_fixed_parse`, `ondataread_fixed_shrink_guard`, `ondataread_old_parse`, `ondataread_old_shrink_no_guard_parse`, `plan_readmeta_dispatch_read`, `plan_readmeta_invalid_buf_fixed_reject`, `plan_readmeta_invalid_buf_old_reject`, `plan_readmeta_size0_empty`, `readinternal_io_fail_queue_doneevent`, `readinternal_ok_queue_doneevent`.

"Exhaustive" here means **exhaustive BFS over those 107 reachable abstract states and 17 transition rules only** — not exhaustive over Firefox, C++ integer semantics, or real event interleavings. Numeric domains are representative finite constants (`{0, 8, 16, 200}`), not symbolic SMT domains.

## 6. Differential correctness

Actual historical patches in `F27-CODEX-PACKAGE/`:
- `309ff5d00d5e.patch` — `CacheStorageService.cpp`, +6 lines: adds `entry->DeferOrBypassRemovalOnPinStatus(false)` in `ClearBaseDomain` and `ClearOriginInternal`. **Not represented in F324 at all** (F324 models `CacheFileMetadata`/`CacheFileIOManager`, not `CacheStorageService`).
- `628e0b6a28ac.patch` — `CacheFileMetadata.cpp`, +12 lines: adds the `if (size < int64_t(mBufSize))` shrink guard in `OnDataRead`, calling `InitEmptyMetadata()`, `mListener.swap(listener)`, `return NS_OK`. **Represented in `T_FIXED`** (with correct `NS_OK`, not `NS_ERROR_UNEXPECTED`).

Therefore:
- `T_FIXED` corresponds to post-`628e0b6a28ac` `OnDataRead` (plus an invented no-FD `-1` doom branch that does not exist in source).
- `T_OLD` is a **counterfactual control** with the `628e0b6a28ac` guard removed; it is consistent with the pre-patch absence of that guard, but it is **not a reconstruction of the full historical pre-patch implementation** and omits `309ff5d00d5e` entirely.
- Stale source-map entries in frozen F324 (`IsBufSizeValid`, `NS_ERROR_UNEXPECTED`) are inaccurate for 162.0.2 and must be corrected in F326+.
- **The two old-model counterexamples do NOT reproduce CVE-2026-147025**: their causal mechanism (`no-FD doom sets mFileSize=-1 while callback pending`) is not present in 162.0.2 or in the historical patch diff.

## 7. Final classifications

| Trace | Classification | Basis |
|---|---|---|
| T1 (depth 5, F_phys=200) | `SOURCE_IMPOSSIBLE_TRANSITION` (also `EVENT_ORDER_INVALID`) | invented no-FD `-1` doom; inline `OnDataRead`; `MOZ_ASSERT(size != -1)` + shrink guard |
| T2 (depth 6, F_phys=8) | `SOURCE_IMPOSSIBLE_TRANSITION` (also `EVENT_ORDER_INVALID`) | `PR_Read` short read => `NS_ERROR_FAILURE`, plus same no-FD/pending-callback artifacts |

Overall result:
- **Valid residual path in the patched implementation**: NONE established (frozen fixed model: 0; source audit found no valid path in these traces).
- **Historical path blocked by the patch**: NOT RECONSTRUCTED — the real pre-`628e0b6a28ac` shrink path needs actual pre-patch source and real `mFileSize` shrink producers (`WriteInternal`/`TruncateSeekSetEOFInternal` post-ready lifecycle), which F324 does not model as reachable during initial metadata read.
- **Counterexample produced only by the abstract model**: BOTH T1 and T2.
- **Unresolved model limitation**: `MODEL_ASSUMPTION_UNPROVEN` / `HISTORICAL_BEHAVIOR_NOT_RECONSTRUCTED` for the real historical shrink-during-read trigger; plus `309ff5d00d5e` (pin-status deferral) not modeled; no SMT/TLA+; representative finite numeric domains only.

## Verifiable-result format (F324 invariant to preserve)

Each result must present: (1) exact initial state; (2) ordered transitions; (3) invariants violated; (4) `SOURCE_VALIDATION_PENDING` or final source-validation status; (5) explicit source checks — does each transition exist, is the same object retained, does the callback survive, is the order possible. If any check fails, reject the counterexample and refine the model. T1/T2 fail checks 1 (`no-FD -1` doom), 3 (pending inline callback), and 4 (inline event ordering), so both are rejected.

Machine-readable validation: `results-f325.json` (`source_validation_status` added per trace; immutable F324 `results.json` preserved unchanged).
