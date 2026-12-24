"""Generate F325-COUNTEREXAMPLE-VALIDATION.md and results-f325.json from immutable F324 output."""
from __future__ import annotations
import json
import copy
import os

HERE = os.path.dirname(__file__)
F324_DIR = os.path.abspath(os.path.join(HERE, '..', 'f324-model-checker'))
FROZEN = json.load(open(os.path.join(F324_DIR, 'results.json')))
MUT = json.load(open(os.path.join(HERE, 'f325_validation_results.json')))
CEX = FROZEN['old_model']['counterexamples_confirmed']

SRC_AUDIT = {'T1': 'SOURCE_IMPOSSIBLE_TRANSITION', 'T2': 'SOURCE_IMPOSSIBLE_TRANSITION'}
REASONS = {
    'T1': [
        'EVENT_ORDER_INVALID: OnDataRead is called synchronously inside ReadEvent::InlineRun (CacheFileIOManager.cpp:770, 783); there is no pending DoneEvent that survives while an OPEN_PRIORITY doom event runs.',
        'SOURCE_IMPOSSIBLE_TRANSITION: DoomFileInternal (CacheFileIOManager.cpp:2489-2590) never sets mFileSize=-1 and never sets mInvalid; it sets mIsDoomed=true, moves the file to the doomed dir, and calls MaybeReleaseNSPRHandleInternal(aHandle, true).',
        'SOURCE_IMPOSSIBLE_TRANSITION: mFileSize=-1 exists only in CacheFileHandle constructors (CacheFileIOManager.cpp:184, 209); no runtime writer sets -1.',
        'SOURCE_IMPOSSIBLE_TRANSITION: MOZ_ASSERT(size != -1) at OnDataRead (CacheFileMetadata.cpp:831) and ReadMetadata (CacheFileMetadata.cpp:214); with size=-1 and mBufSize>0, the shrink condition size < int64_t(mBufSize) is always true, so the failed/shrink path (InitEmptyMetadata) runs, never the parser.',
    ],
    'T2': [
        'SOURCE_IMPOSSIBLE_TRANSITION: readinternal_ok_queue_doneevent with F_phys=8 and B=200 contradicts ReadInternal: PR_Read returns bytesRead=8 != aCount=200 => NS_ERROR_FAILURE (CacheFileIOManager.cpp:2113-2116); MOZ_ASSERT(aOffset + aCount <= aHandle->mFileSize) at 2105; OnDataRead then takes NS_FAILED(aResult) path (InitEmptyMetadata, no parse).',
        'SOURCE_IMPOSSIBLE_TRANSITION + EVENT_ORDER_INVALID: same no-FD doom / -1 / pending-callback artifacts as T1.',
    ],
}

FIELDS = ['H_cached', 'F_phys', 'invalid', 'doomed', 'phase', 'B', 'O',
          'read_result', 'bytes_read', 'ready', 'output_active', 'alt_data_ctx',
          'no_fd_doom_case', 'read_done_event_pending', 'doom_open_pending',
          'doom_close_helper_pending', 'metadata_state', 'listener_status',
          'parser_ran', 'guard_triggered', 'parsed_with_size_inconsistency',
          'parsed_after_invalidation']


def state_str(d):
    return ', '.join(f'{k}={d[k]}' for k in FIELDS if d[k] not in (False, 0, 'none', ''))


def trace_section(idx, c):
    tag = f'T{idx+1}'
    lines = []
    lines.append(f'### {tag} — depth {c["depth"]}, final F_phys={c["final_state"]["F_phys"]}')
    lines.append('')
    lines.append('**Exact initial state**')
    lines.append('```text')
    lines.append(state_str(c['trace'][0]['before']))
    lines.append('```')
    lines.append('')
    lines.append('**Every transition in execution order (before -> after, source, assumption)**')
    for st in c['trace']:
        lines.append(f'Step {st["step"]}: `{st["transition"]}`')
        lines.append(f'- source: `{st["source"]}`')
        lines.append(f'- assumption: `{st["assumption"]}`')
        lines.append(f'- before: `{state_str(st["before"])}`')
        lines.append(f'- after:  `{state_str(st["after"])}`')
        lines.append('')
    lines.append('**Violated invariants**')
    for v in c['violations']:
        lines.append(f'- `{v["property"]}`: {v["message"]}')
    lines.append('')
    lines.append('**Why the fixed model blocks this trace**')
    lines.append('`628e0b6a28ac` adds in `OnDataRead()` after `int64_t size = mHandle->FileSize(); MOZ_ASSERT(size != -1);`:')
    lines.append('```cpp')
    lines.append('if (size < int64_t(mBufSize)) {')
    lines.append('  LOG(("CacheFileMetadata::OnDataRead() - File shrank during metadata read, "')
    lines.append('       "creating empty metadata. ..."));')
    lines.append('  InitEmptyMetadata();')
    lines.append('  mListener.swap(listener);')
    lines.append('  return NS_OK;')
    lines.append('}')
    lines.append('```')
    lines.append('With `size = -1` and `mBufSize = 200`, `-1 < 200` is true, so `InitEmptyMetadata()` + `notify NS_OK` runs and the parser is never reached. In the frozen fixed run, `ondataread_fixed_shrink_guard` replaces `ondataread_old_shrink_no_guard_parse` and produces 0 confirmed counterexamples.')
    lines.append('')
    lines.append('**Source-validation classification**: `' + SRC_AUDIT[tag] + '`')
    for r in REASONS[tag]:
        lines.append(f'- {r}')
    lines.append('')
    return '\n'.join(lines)


def mutation_table():
    labels = {
        'A_disable_nofd_doom': 'A: disable `doom_open_run_nofd_set_invalid_minus1`',
        'B_no_doom_during_pending_callback': 'B: no Doom dispatch during pending callback / `read_dispatched`',
        'C_cancel_callback_on_doom': 'C: cancel `OnDataRead` callback when invalid/doomed/-1',
        'D_nofd_doom_requires_successful_read': 'D: require successful `PR_Read` before no-FD Doom',
        'E_callback_requires_original_handle': 'E: callback requires original handle (`H_cached != -1`)',
        'F_remove_patched_shrink_guard': 'F: remove patched shrink guard in fixed model',
    }
    lines = ['| Mutation | Old status | Old CEX | Fixed status | Fixed CEX | T1 present | T2 present |',
             '|---|---|---:|---|---:|---|---|']
    for k, v in MUT.items():
        if k == 'scope_audit' or k == 'f324_baseline':
            continue
        lines.append(f'| {labels[k]} | `{v["old"]["status"]}` | {v["old"]["confirmed"]} | `{v["fixed"]["status"]}` | {v["fixed"]["confirmed"]} | {v["original_traces_present"]["T1_depth5_F200"]} | {v["original_traces_present"]["T2_depth6_F8"]} |')
    return '\n'.join(lines)


def build():
    sa = MUT['scope_audit']
    frozen_sha = MUT['f324_baseline']['results_json_sha256']
    md = []
    md.append('# F325 — COUNTEREXAMPLE VALIDATION / MODEL FALSIFICATION')
    md.append('')
    md.append('Tool: **vuscarB**. F324 baseline preserved immutable at `projects/firefox/f324-model-checker/` (`results.json` SHA-256 `' + frozen_sha + '`; full manifest `F324-IMMUTABLE-SHA256.txt`). All F325 work lives in `projects/firefox/f325-validation/`.')
    md.append('')
    md.append('Objective: prove or falsify the two F324 old-model counterexamples against Firefox 162.0.2 source. No F324 source file, test or result was modified. No Firefox source modified, no build, no fuzz, no dynamic/production testing.')
    md.append('')
    md.append('**Headline result**: both traces are artifacts of the abstraction (`SOURCE_IMPOSSIBLE_TRANSITION` + `EVENT_ORDER_INVALID`). The critical `no-FD doom -> mFileSize=-1 -> pending OnDataRead -> parse` chain does not exist in 162.0.2. No residual valid path in the patched implementation, no confirmed historical reproduction of CVE-2026-147025 from these traces, and an unresolved limitation remains: the historical pre-patch shrink path was not reconstructed from pre-`628e0b6a28ac` source.')
    md.append('')
    md.append('## 1. Exact traces (not summarized)')
    md.append('')
    md.append('The two traces share the same core: `plan_readmeta_dispatch_read -> readinternal_ok_queue_doneevent -> doomfile_dispatch_open_priority -> doom_open_run_nofd_set_invalid_minus1 -> ondataread_old_shrink_no_guard_parse`. T2 inserts `env_external_truncate_file_only` and reorders doom dispatch before `PR_Read`; they are minor variants of the same underlying `stale-size + no-FD doom + metadata parse` path, not independent bug classes.')
    md.append('')
    for i, c in enumerate(CEX):
        md.append(trace_section(i, c))
    md.append('## 2. Audit of the no-FD doom transition')
    md.append('')
    md.append('The transition `doom_open_run_nofd_set_invalid_minus1` (and `SRC["DoomFileInternal_nofd"]`) has **no corresponding source branch** in `release-162.0.2/netwerk/cache2/CacheFileIOManager.cpp`.')
    md.append('')
    md.append('Exact source evidence:')
    md.append('- `CacheFileIOManager::DoomFile` (`2465-2487`): checks `aHandle->IsClosed()`, dispatches `DoomFileEvent` at `CacheIOThread::OPEN_PRIORITY`.')
    md.append('- `DoomFileEvent::Run` (`857-888`) -> `DoomFileInternal(mHandle)`.')
    md.append('- `DoomFileInternal` (`2489-2590`): early return if `IsDoomed()`; optional pinning-deferral switch; if `mFileExists` calls `MaybeReleaseNSPRHandleInternal(aHandle, true)`, `GetDoomedFile`, `mFile->MoveToNative(...)`; `CacheIndex::RemoveEntry`; `aHandle->mIsDoomed = true`; `CacheStorageService::CacheFileDoomed`. It **never assigns `mFileSize = -1` and never assigns `mInvalid = true`**.')
    md.append('- `grep -n "mFileSize" CacheFileIOManager.cpp`: `-1` appears only in the two `CacheFileHandle` constructors (`184`, `209`). Runtime writers are `1813/1864/1869` and `1939/1964/1967` (open/stat), `2407/2429/2433` (`WriteInternal`), `3010` (`TruncateSeekSetEOFInternal`), `4103` (close/clear). None is a doom path.')
    md.append('- `mInvalid = true` appears only at `WriteInternal:2364`, `TruncateSeekSetEOFInternal:2998`, and via `CacheFileHandle::SetInvalid()` (`CacheFileIOManager.h:77`) called only from `CacheFileMetadata::InitEmptyMetadata()` (`CacheFileMetadata.cpp:997`).')
    md.append('')
    md.append('Critical condition chain:')
    md.append('')
    md.append('| Condition | Source verdict |')
    md.append('|---|---|')
    md.append('| `ReadMetadata()` captures size | YES (`CacheFileMetadata.cpp:213`, `int64_t size = mHandle->FileSize(); MOZ_ASSERT(size != -1);`) |')
    md.append('| `PR_Read` succeeds | Possible in isolation (`ReadInternal:2113-2116`), but fails if doom already closed `mFD` or external truncation made `bytesRead != aCount` |')
    md.append('| DoneEvent pending | **NO** — `ReadEvent::InlineRun` calls `cb->OnDataRead(mHandle, mBuf, rv)` synchronously inside the READ event (`CacheFileIOManager.cpp:770`, `783`, `OnComplete:786`); no separate pending callback spans an OPEN_PRIORITY doom |')
    md.append('| No-FD Doom branch executes | **NO** — no such branch in `DoomFileInternal`; doom always runs `MaybeReleaseNSPRHandleInternal(aHandle, true)` when `mFileExists` |')
    md.append('| Same handle has `mFileSize = -1` | **NO** — never set at runtime; `MOZ_ASSERT(size != -1)` in `ReadMetadata:214` and `OnDataRead:831` |')
    md.append('| Callback remains valid / same handle | Handle object lifetime is preserved by `RefPtr<CacheFileHandle> mHandle` in `ReadEvent` (`738`, `786`), so this alone is not `CALLBACK_LIFETIME_INVALID`, but its `mFD` is closed by doom (`PR_Close(fd)` at `MaybeReleaseNSPRHandleInternal:2768`) |')
    md.append('| `OnDataRead` callback result stays `NS_SUCCEEDED` | **NO** if doom ran before `ReadInternal`: `mFD = nullptr` -> `OpenNSPRHandle` on moved/gone file -> `NS_ERROR_NOT_AVAILABLE` / failure -> `NS_FAILED(aResult)` -> `InitEmptyMetadata` (`OnDataRead:793-802`) |')
    md.append('| Parser reached without patch | **NO** for `-1`: `size < int64_t(mBufSize)` is true for `size=-1, mBufSize>0`; in patched 162.0.2 it triggers `InitEmptyMetadata` + `NS_OK` (`833-843`) |')
    md.append('')
    md.append('Exact source-level reason of impossibility: the model invented both the `mFileSize=-1` doom effect and a schedulable window between `PR_Read` completion and `OnDataRead`. In the real code `OnDataRead` is the inline continuation of `ReadEvent`, and doom never writes `-1`.')
    md.append('')
    md.append('## 3. Event scheduling validation')
    md.append('')
    md.append('Real priorities (`CacheIOThread.h:44-55`): `OPEN_PRIORITY=0 < READ_PRIORITY < READ=4 < CLOSE=5`. `Read()` dispatches `ReadEvent` at `READ_PRIORITY` if `aHandle->IsPriority()` else `READ` (`CacheFileIOManager.cpp:2063-2064`); `DoomFile()` dispatches `DoomFileEvent` at `OPEN_PRIORITY` (`2482`).')
    md.append('')
    md.append('T1 queue-state reconstruction vs model:')
    md.append('')
    md.append('| Step | Model queues (pending) | Source reality |')
    md.append('|---|---|---|')
    md.append('| 1 `plan_readmeta_dispatch_read` | READ queued | `ReadEvent` queued at READ/READ_PRIORITY (`2063`) |')
    md.append('| 2 `readinternal_ok_queue_doneevent` | READ callback pending (`read_done_event_pending=True`) | `ReadEvent::InlineRun` runs `ReadInternal` **and immediately calls `OnDataRead`** (`744`, `770`); no callback remains pending |')
    md.append('| 3 `doomfile_dispatch_open_priority` | OPEN queued while READ callback pending | OPEN_PRIORITY=0 can preempt a *queued* READ event, but cannot interpose into an already-running `ReadEvent::InlineRun` |')
    md.append('| 4 `doom_open_run_nofd_set_invalid_minus1` | `H_cached=-1`, `invalid=True` | `DoomFileInternal` sets `mIsDoomed=true`, closes `mFD` via `MaybeReleaseNSPRHandleInternal`, does not touch `mFileSize` |')
    md.append('| 5 `ondataread_old_shrink_no_guard_parse` | callback runs after `-1` | Cannot happen: callback already ran inline at step 2 with valid `size`; if doom ran first, `ReadInternal` fails and `OnDataRead` takes the failed path |')
    md.append('')
    md.append('T2 differs only by dispatching Doom at `phase=init` and injecting `env_external_truncate_file_only` (`F_phys: 200 -> 8`) before `PR_Read`. With `B=200`, `PR_Read` returns `8 != 200` => `NS_ERROR_FAILURE` (`2115-2116`), so `OnDataRead` receives a failed result and never parses. Both traces are `EVENT_ORDER_INVALID`.')
    md.append('')
    md.append('## 4. Adversarial model mutation')
    md.append('')
    md.append('Harness: `f325-validation/f325_validation.py` monkeypatches `enabled_transitions` / `on_data_read_transition` on the immutable F324 engine in memory only; results in `f325_validation_results.json`. F324 files on disk untouched.')
    md.append('')
    md.append(mutation_table())
    md.append('')
    md.append('Interpretation:')
    md.append('- **A, C, E** eliminate both traces -> the entire counterexample set depends on the invented `no-FD -> -1` transition and on allowing `OnDataRead` to run after `H_cached=-1`.')
    md.append('- **B** does *not* eliminate them because Doom may still be dispatched at `phase=init` and its OPEN_PRIORITY event executes after READ completes; this exposes a second hidden abstraction (dispatch-time vs run-time ordering).')
    md.append('- **D** does *not* eliminate them because in both traces `read_result == "ok"` when the no-FD doom transition fires; requiring a prior successful read is not the missing constraint.')
    md.append('- **F** makes the fixed model behave exactly like the old model (2 confirmed), confirming the whole differential effect observed in F324 is attributable to the `628e0b6a28ac` shrink guard, not to any other modeled transition.')
    md.append('')
    md.append('## 5. Audit of "exhaustive"')
    md.append('')
    md.append('Exact finite state space of frozen F324 (both modes):')
    md.append(f'- Numeric constants: `HEADER_MIN={sa["numeric_constants"]["HEADER_MIN"]}`, `K_MIN_METADATA_READ={sa["numeric_constants"]["K_MIN_METADATA_READ"]}`, `K_MAX_METADATA_SIZE={sa["numeric_constants"]["K_MAX_METADATA_SIZE"]}`, `K_ALIGN={sa["numeric_constants"]["K_ALIGN"]}`.')
    md.append(f'- Initial states ({len(sa["initial_states"])}): ' + '; '.join(f'(H_cached={s["H_cached"]}, F_phys={s["F_phys"]}, no_fd_doom_case={s["no_fd_doom_case"]})' for s in sa['initial_states']) + '.')
    md.append('- Variable domains:')
    for k, val in sa['variable_domains'].items():
        md.append(f'  - `{k}`: {val}')
    md.append(f'- Unique states explored: **{sa["explored_states_old"]}** (old), **{sa["explored_states_fixed"]}** (fixed).')
    md.append(f'- Distinct transition names exercised: **{sa["distinct_transition_names"]}**.')
    md.append(f'- Max depth config: **{sa["max_depth_config"]}**; max states config: **{sa["max_states_config"]}**; max trace depth observed: **{sa["max_trace_depth_observed"]}**.')
    md.append(f'- State deduplication: {sa["state_dedup"]}.')
    md.append(f'- Pruning: {sa["pruning"]}.')
    md.append(f'- All enabled transitions examined: **{sa["all_enabled_transitions_examined"]}** within these finite domains.')
    md.append('')
    md.append('Transition names: ' + ', '.join(f'`{t}`' for t in sa['transition_names']) + '.')
    md.append('')
    md.append('"Exhaustive" here means **exhaustive BFS over those 107 reachable abstract states and 17 transition rules only** — not exhaustive over Firefox, C++ integer semantics, or real event interleavings. Numeric domains are representative finite constants (`{0, 8, 16, 200}`), not symbolic SMT domains.')
    md.append('')
    md.append('## 6. Differential correctness')
    md.append('')
    md.append('Actual historical patches in `F27-CODEX-PACKAGE/`:')
    md.append('- `309ff5d00d5e.patch` — `CacheStorageService.cpp`, +6 lines: adds `entry->DeferOrBypassRemovalOnPinStatus(false)` in `ClearBaseDomain` and `ClearOriginInternal`. **Not represented in F324 at all** (F324 models `CacheFileMetadata`/`CacheFileIOManager`, not `CacheStorageService`).')
    md.append('- `628e0b6a28ac.patch` — `CacheFileMetadata.cpp`, +12 lines: adds the `if (size < int64_t(mBufSize))` shrink guard in `OnDataRead`, calling `InitEmptyMetadata()`, `mListener.swap(listener)`, `return NS_OK`. **Represented in `T_FIXED`** (with correct `NS_OK`, not `NS_ERROR_UNEXPECTED`).')
    md.append('')
    md.append('Therefore:')
    md.append('- `T_FIXED` corresponds to post-`628e0b6a28ac` `OnDataRead` (plus an invented no-FD `-1` doom branch that does not exist in source).')
    md.append('- `T_OLD` is a **counterfactual control** with the `628e0b6a28ac` guard removed; it is consistent with the pre-patch absence of that guard, but it is **not a reconstruction of the full historical pre-patch implementation** and omits `309ff5d00d5e` entirely.')
    md.append('- Stale source-map entries in frozen F324 (`IsBufSizeValid`, `NS_ERROR_UNEXPECTED`) are inaccurate for 162.0.2 and must be corrected in F326+.')
    md.append('- **The two old-model counterexamples do NOT reproduce CVE-2026-147025**: their causal mechanism (`no-FD doom sets mFileSize=-1 while callback pending`) is not present in 162.0.2 or in the historical patch diff.')
    md.append('')
    md.append('## 7. Final classifications')
    md.append('')
    md.append('| Trace | Classification | Basis |')
    md.append('|---|---|---|')
    md.append('| T1 (depth 5, F_phys=200) | `SOURCE_IMPOSSIBLE_TRANSITION` (also `EVENT_ORDER_INVALID`) | invented no-FD `-1` doom; inline `OnDataRead`; `MOZ_ASSERT(size != -1)` + shrink guard |')
    md.append('| T2 (depth 6, F_phys=8) | `SOURCE_IMPOSSIBLE_TRANSITION` (also `EVENT_ORDER_INVALID`) | `PR_Read` short read => `NS_ERROR_FAILURE`, plus same no-FD/pending-callback artifacts |')
    md.append('')
    md.append('Overall result:')
    md.append('- **Valid residual path in the patched implementation**: NONE established (frozen fixed model: 0; source audit found no valid path in these traces).')
    md.append('- **Historical path blocked by the patch**: NOT RECONSTRUCTED — the real pre-`628e0b6a28ac` shrink path needs actual pre-patch source and real `mFileSize` shrink producers (`WriteInternal`/`TruncateSeekSetEOFInternal` post-ready lifecycle), which F324 does not model as reachable during initial metadata read.')
    md.append('- **Counterexample produced only by the abstract model**: BOTH T1 and T2.')
    md.append('- **Unresolved model limitation**: `MODEL_ASSUMPTION_UNPROVEN` / `HISTORICAL_BEHAVIOR_NOT_RECONSTRUCTED` for the real historical shrink-during-read trigger; plus `309ff5d00d5e` (pin-status deferral) not modeled; no SMT/TLA+; representative finite numeric domains only.')
    md.append('')
    md.append('## Verifiable-result format (F324 invariant to preserve)')
    md.append('')
    md.append('Each result must present: (1) exact initial state; (2) ordered transitions; (3) invariants violated; (4) `SOURCE_VALIDATION_PENDING` or final source-validation status; (5) explicit source checks — does each transition exist, is the same object retained, does the callback survive, is the order possible. If any check fails, reject the counterexample and refine the model. T1/T2 fail checks 1 (`no-FD -1` doom), 3 (pending inline callback), and 4 (inline event ordering), so both are rejected.')
    md.append('')
    md.append('Machine-readable validation: `results-f325.json` (`source_validation_status` added per trace; immutable F324 `results.json` preserved unchanged).')
    md.append('')

    with open(os.path.join(HERE, 'F325-COUNTEREXAMPLE-VALIDATION.md'), 'w') as f:
        f.write('\n'.join(md))

    out = copy.deepcopy(FROZEN)
    out['tool_name'] = 'vuscarB'
    out['f325_validation'] = {
        'status': 'BOTH_F324_COUNTEREXAMPLES_REJECTED_AS_MODEL_ARTIFACTS',
        'f324_baseline_unchanged': True,
        'f324_results_json_sha256': frozen_sha,
        'patch_diffs_reviewed': ['F27-CODEX-PACKAGE/309ff5d00d5e.patch', 'F27-CODEX-PACKAGE/628e0b6a28ac.patch'],
        'source_files_reviewed': [
            'netwerk/cache2/CacheFileIOManager.cpp:184,209,770,783,786,2023-2069,2070-2145,2364,2465-2590,2700-2776,2998,3010',
            'netwerk/cache2/CacheFileIOManager.h:64-77,145',
            'netwerk/cache2/CacheFileMetadata.cpp:206-285,773-850,997',
            'netwerk/cache2/CacheIOThread.h:44-55',
        ],
        'mutations': {k: v for k, v in MUT.items() if k not in ('scope_audit', 'f324_baseline')},
        'scope_audit': sa,
    }
    for i, c in enumerate(out['old_model']['counterexamples_confirmed']):
        tag = f'T{i+1}'
        c['source_validation_status'] = SRC_AUDIT[tag]
        c['source_validation_reasons'] = REASONS[tag]
    with open(os.path.join(HERE, 'results-f325.json'), 'w') as f:
        json.dump(out, f, indent=2)


if __name__ == '__main__':
    build()
    print('WROTE F325-COUNTEREXAMPLE-VALIDATION.md and results-f325.json')
