from __future__ import annotations
from typing import Dict, Any, List

# Minimal source-validation rules (CEGAR guard): reject traces that rely on transitions
# we know are impossible in the audited 162.0.2 source model.

IMPOSSIBLE_REASONS = {
    # No normal truncation writer runs during initial metadata read before ready/output.
    'truncate_ondatawritten_to_0': 'requires ready+output_active post-write lifecycle; not initial metadata read',
    'truncate_ondatawritten_to_8': 'requires ready+output_active post-write lifecycle; not initial metadata read',
    'truncate_ondatawritten_to_40': 'requires ready+output_active post-write lifecycle; not initial metadata read',
    'truncate_altdata_to_0': 'requires ready+alt_data_ctx+output; alt-data truncate is a different lifecycle path',
    'truncate_altdata_to_8': 'requires ready+alt_data_ctx+output; alt-data truncate is a different lifecycle path',
    'truncate_altdata_to_40': 'requires ready+alt_data_ctx+output; alt-data truncate is a different lifecycle path',
}

# Source-confirmed impossible transitions (if they ever appear, it's a model bug)
FORBIDDEN_ALWAYS = {
    'magic_size_change_without_writer': 'no writer/mutation modeled',
}


def validate_trace(trace: List[Dict[str, Any]]) -> Dict[str, Any]:
    # Check structural consistency and forbidden transitions.
    for i, step in enumerate(trace):
        name = step['transition']
        if name in FORBIDDEN_ALWAYS:
            return {'valid': False, 'kind': 'IMPLEMENTATION_MODEL_MISMATCH', 'reason': FORBIDDEN_ALWAYS[name], 'step': i+1, 'transition': name}
        # ensure before/after chain
        if i > 0:
            if step['before'] != trace[i-1]['after']:
                return {'valid': False, 'kind': 'IMPLEMENTATION_MODEL_MISMATCH', 'reason': 'broken trace chain (before != previous after)', 'step': i+1}
        # source ref must exist
        if not step.get('source'):
            return {'valid': False, 'kind': 'MODEL_INCOMPLETE', 'reason': 'missing source reference', 'step': i+1}
        # reject known-impossible-in-context transitions if they somehow occur (shouldn't be enabled)
        # but keep as spurious guard.
        if name in IMPOSSIBLE_REASONS:
            # only spurious if context actually impossible; our model already gates them, so flag as mismatch.
            before = step['before']
            if not (before.get('ready') and before.get('output_active')):
                return {'valid': False, 'kind': 'SPURIOUS_COUNTEREXAMPLE_REJECTED', 'reason': IMPOSSIBLE_REASONS[name], 'step': i+1, 'transition': name}

    # domain-specific sanity: H_cached only changes by allowed writers
    allowed_h_writers = {
        'doom_open_run_nofd_set_invalid_minus1',
        'doom_close_helper_run_set_minus1',
    }
    # also truncation transitions allowed when enabled
    for i, step in enumerate(trace):
        b = step['before']; a = step['after']; name = step['transition']
        if b['H_cached'] != a['H_cached']:
            if name not in allowed_h_writers and not name.startswith('truncate_'):
                return {'valid': False, 'kind': 'IMPLEMENTATION_MODEL_MISMATCH', 'reason': f'H_cached changed by non-writer transition {name}', 'step': i+1}
        # mFileSize (-1/size) must not be set by read path
        if name.startswith('readinternal') or name.startswith('ondataread') or name.startswith('plan_readmeta'):
            if b['H_cached'] != a['H_cached'] or b['invalid'] != a['invalid'] and name.startswith('readinternal'):
                # readinternal doesn't mutate handle metadata
                if b['H_cached'] != a['H_cached']:
                    return {'valid': False, 'kind': 'IMPLEMENTATION_MODEL_MISMATCH', 'reason': 'read path mutated H_cached', 'step': i+1}

    return {'valid': True, 'kind': 'VALID', 'reason': ''}


def classify_result(explore_result: Dict[str, Any]) -> Dict[str, Any]:
    res = dict(explore_result)
    cex = res.get('counterexamples', [])
    if res.get('status') == 'SEARCH_BOUND_REACHED':
        return res
    if not cex:
        res['status'] = 'NO_COUNTEREXAMPLE_WITHIN_EXHAUSTIVE_SCOPE'
        return res

    confirmed = []
    spurious = []
    mismatches = []
    incomplete = []
    for item in cex:
        v = validate_trace(item.get('trace', []))
        item2 = dict(item)
        item2['trace_validation'] = v
        if v['valid']:
            item2['classification'] = 'COUNTEREXAMPLE_CONFIRMED_IN_MODEL'
            confirmed.append(item2)
        else:
            item2['classification'] = v['kind']
            if v['kind'] == 'SPURIOUS_COUNTEREXAMPLE_REJECTED':
                spurious.append(item2)
            elif v['kind'] == 'MODEL_INCOMPLETE':
                incomplete.append(item2)
            else:
                mismatches.append(item2)

    res['counterexamples_confirmed'] = confirmed
    res['counterexamples_spurious'] = spurious
    res['counterexamples_mismatch'] = mismatches
    res['counterexamples_incomplete'] = incomplete
    if confirmed:
        res['status'] = 'COUNTEREXAMPLE_CONFIRMED_IN_MODEL'
    elif spurious:
        res['status'] = 'SPURIOUS_COUNTEREXAMPLE_REJECTED'
    elif incomplete:
        res['status'] = 'MODEL_INCOMPLETE'
    elif mismatches:
        res['status'] = 'IMPLEMENTATION_MODEL_MISMATCH'
    else:
        res['status'] = 'NO_COUNTEREXAMPLE_WITHIN_EXHAUSTIVE_SCOPE'
    res['counterexample_count_raw'] = len(cex)
    res['counterexample_count_confirmed'] = len(confirmed)
    return res
