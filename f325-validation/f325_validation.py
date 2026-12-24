"""F325 validation harness. Reads immutable F324 from ../f324-model-checker; writes only here."""
from __future__ import annotations
import os
import sys
import json
import hashlib

F324_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'f324-model-checker'))
HERE = os.path.dirname(__file__)
sys.path.insert(0, F324_DIR)

import transitions
import explore as explorer
import validate
from model import initial_states, HEADER_MIN, K_MIN_METADATA_READ, K_MAX_METADATA_SIZE, K_ALIGN

BASE_ENABLED = transitions.enabled_transitions
BASE_ONDATA = transitions.on_data_read_transition

ORIG_SIGS = {
    'T1_depth5_F200': ('doom_open_run_nofd_set_invalid_minus1', 5, 200),
    'T2_depth6_F8': ('doom_open_run_nofd_set_invalid_minus1', 6, 8),
}


def sha256(path):
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def _sig(c):
    tr = c['trace']
    return (tr[-2]['transition'] if len(tr) >= 2 else '', c['depth'], c['final_state']['F_phys'])


def run_mutation(name, filt=None, ondata_override=None, modes=('old', 'fixed')):
    transitions.on_data_read_transition = ondata_override or BASE_ONDATA
    base_filter = filt or (lambda s, n, ns: True)

    def patched(s, mode):
        return [(n, ns, src, assume) for n, ns, src, assume in BASE_ENABLED(s, mode)
                if base_filter(s, n, ns)]

    transitions.enabled_transitions = patched
    explorer.enabled_transitions = patched
    res = {}
    for mode in modes:
        r = validate.classify_result(explorer.explore(mode, max_depth=20, max_states=50000))
        conf = r.get('counterexamples_confirmed', [])
        res[mode] = {
            'status': r['status'],
            'explored_states': r.get('explored_states'),
            'confirmed': len(conf),
            'signatures': [_sig(c) for c in conf],
            'properties': sorted({v['property'] for c in conf for v in c['violations']}),
        }
    transitions.enabled_transitions = BASE_ENABLED
    explorer.enabled_transitions = BASE_ENABLED
    transitions.on_data_read_transition = BASE_ONDATA
    old_sigs = set(res['old']['signatures'])
    res['original_traces_present'] = {k: v in old_sigs for k, v in ORIG_SIGS.items()}
    res['mutation'] = name
    return res


def fixed_without_guard(s, mode):
    if mode != 'fixed':
        return BASE_ONDATA(s, mode)
    return BASE_ONDATA(s, 'old')


def main():
    out = {}
    out['A_disable_nofd_doom'] = run_mutation(
        'A_disable_nofd_doom',
        filt=lambda s, n, ns: n != 'doom_open_run_nofd_set_invalid_minus1')
    out['B_no_doom_during_pending_callback'] = run_mutation(
        'B_no_doom_during_pending_callback',
        filt=lambda s, n, ns: not (n == 'doomfile_dispatch_open_priority' and (s.read_done_event_pending or s.phase == 'read_dispatched')))
    out['C_cancel_callback_on_doom'] = run_mutation(
        'C_cancel_callback_on_doom',
        filt=lambda s, n, ns: not (n.startswith('ondataread_') and (s.invalid or s.doomed or s.H_cached == -1)))
    out['D_nofd_doom_requires_successful_read'] = run_mutation(
        'D_nofd_doom_requires_successful_read',
        filt=lambda s, n, ns: not (n == 'doom_open_run_nofd_set_invalid_minus1' and s.read_result != 'ok'))
    out['E_callback_requires_original_handle'] = run_mutation(
        'E_callback_requires_original_handle',
        filt=lambda s, n, ns: not (n.startswith('ondataread_') and s.H_cached == -1))
    out['F_remove_patched_shrink_guard'] = run_mutation(
        'F_remove_patched_shrink_guard',
        ondata_override=fixed_without_guard)

    st = initial_states()
    old = validate.classify_result(explorer.explore('old', 20, 50000))
    fixed = validate.classify_result(explorer.explore('fixed', 20, 50000))
    all_trans = sorted(set(old['transitions_seen']) | set(fixed['transitions_seen']))
    out['scope_audit'] = {
        'numeric_constants': {
            'HEADER_MIN': HEADER_MIN,
            'K_MIN_METADATA_READ': K_MIN_METADATA_READ,
            'K_MAX_METADATA_SIZE': K_MAX_METADATA_SIZE,
            'K_ALIGN': K_ALIGN,
        },
        'variable_domains': {
            'H_cached': 'integers reachable from initial sizes {0,8,16,200} plus -1 (invalidation) and truncate targets {0,8,40}',
            'F_phys': 'initial size or 8 (external truncation) or truncate targets {0,8,40}',
            'B': 'plan_buf_size(H_cached) => 0 for H=0, else H - (H//4096)*4096; values {0,16,200}',
            'O': '(offset//4096)*4096; values {0}',
            'phase': '{init, read_dispatched, read_done, cb_done}',
            'read_result': '{none, ok, fail}',
            'booleans': 'invalid, doomed, ready, output_active, alt_data_ctx, no_fd_doom_case, read_done_event_pending, doom_open_pending, doom_close_helper_pending, parser_ran, guard_triggered, parsed_with_size_inconsistency, parsed_after_invalidation',
            'metadata_state': '{none, empty, parsed}',
            'listener_status': '{none, ok, other_error}',
        },
        'initial_states': [{'H_cached': s.H_cached, 'F_phys': s.F_phys, 'no_fd_doom_case': s.no_fd_doom_case} for s in st],
        'explored_states_old': old['explored_states'],
        'explored_states_fixed': fixed['explored_states'],
        'distinct_transition_names': len(all_trans),
        'transition_names': all_trans,
        'max_depth_config': 20,
        'max_states_config': 50000,
        'max_trace_depth_observed': max([c['depth'] for c in old['counterexamples_confirmed']] or [0]),
        'state_dedup': 'visited set keyed on State.key() (full tuple of all fields); depth excluded from key; BFS first-shortest-trace',
        'pruning': 'no transition pruning; max_depth and max_states guards; ns.key() in visited suppresses enqueue',
        'all_enabled_transitions_examined': True,
    }
    out['f324_baseline'] = {
        'dir': F324_DIR,
        'results_json_sha256': sha256(os.path.join(F324_DIR, 'results.json')),
        'manifest': 'F324-IMMUTABLE-SHA256.txt',
    }
    return out


if __name__ == '__main__':
    out = main()
    with open(os.path.join(HERE, 'f325_validation_results.json'), 'w') as f:
        json.dump(out, f, indent=2)
    for k, v in out.items():
        if k in ('scope_audit', 'f324_baseline'):
            continue
        print(k, '| old', v['old']['status'], v['old']['confirmed'],
              '| fixed', v['fixed']['status'], v['fixed']['confirmed'],
              '| orig_present', v['original_traces_present'])
    sa = out['scope_audit']
    print('SCOPE', sa['explored_states_old'], sa['explored_states_fixed'], sa['distinct_transition_names'])
    print('F324 results.json sha256', out['f324_baseline']['results_json_sha256'])
