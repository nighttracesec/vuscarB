from __future__ import annotations
from typing import Dict, Any, List

# CEGAR structural guard for the F326 source-faithful model.
IMPOSSIBLE_REASONS = {
    'truncate_ondatawritten_to_0': 'requires ready+output_active post-write lifecycle; not initial metadata read',
    'truncate_ondatawritten_to_8': 'requires ready+output_active post-write lifecycle; not initial metadata read',
    'truncate_ondatawritten_to_40': 'requires ready+output_active post-write lifecycle; not initial metadata read',
    'truncate_altdata_to_0': 'requires ready+alt_data_ctx+output; alt-data truncate is a different lifecycle path',
    'truncate_altdata_to_8': 'requires ready+alt_data_ctx+output; alt-data truncate is a different lifecycle path',
    'truncate_altdata_to_40': 'requires ready+alt_data_ctx+output; alt-data truncate is a different lifecycle path',
}

FORBIDDEN_ALWAYS = {
    'magic_size_change_without_writer': 'no writer/mutation modeled',
}

H_WRITERS = {
    'doom_open_run_close_fd_no_size_write',  # must NOT write H_cached; checked below
}


def validate_trace(trace: List[Dict[str, Any]]) -> Dict[str, Any]:
    for i, step in enumerate(trace):
        name = step['transition']
        if name in FORBIDDEN_ALWAYS:
            return {'valid': False, 'kind': 'IMPLEMENTATION_MODEL_MISMATCH', 'reason': FORBIDDEN_ALWAYS[name], 'step': i+1, 'transition': name}
        if i > 0 and step['before'] != trace[i-1]['after']:
            return {'valid': False, 'kind': 'IMPLEMENTATION_MODEL_MISMATCH', 'reason': 'broken trace chain (before != previous after)', 'step': i+1}
        if not step.get('source'):
            return {'valid': False, 'kind': 'MODEL_INCOMPLETE', 'reason': 'missing source reference', 'step': i+1}
        if name in IMPOSSIBLE_REASONS:
            before = step['before']
            if not (before.get('ready') and before.get('output_active')):
                return {'valid': False, 'kind': 'SPURIOUS_COUNTEREXAMPLE_REJECTED', 'reason': IMPOSSIBLE_REASONS[name], 'step': i+1, 'transition': name}
        if name.startswith('HYPOTHETICAL_'):
            return {'valid': False, 'kind': 'SOURCE_IMPOSSIBLE_TRANSITION', 'reason': 'unsourced sensitivity hook; not present in 162.0.2', 'step': i+1, 'transition': name}

    for i, step in enumerate(trace):
        b = step['before']; a = step['after']; name = step['transition']
        if b['H_cached'] != a['H_cached']:
            if not name.startswith('truncate_') and name.startswith('HYPOTHETICAL_') is False:
                return {'valid': False, 'kind': 'IMPLEMENTATION_MODEL_MISMATCH', 'reason': f'H_cached changed by non-writer transition {name}', 'step': i+1}
        if name == 'doom_open_run_close_fd_no_size_write':
            if b['H_cached'] != a['H_cached'] or b['invalid'] != a['invalid']:
                return {'valid': False, 'kind': 'SOURCE_IMPOSSIBLE_TRANSITION', 'reason': 'DoomFileInternal must not mutate H_cached or mInvalid', 'step': i+1}
    return {'valid': True, 'kind': 'VALID', 'reason': ''}


def classify_result(explore_result: Dict[str, Any]) -> Dict[str, Any]:
    res = dict(explore_result)
    cex = res.get('counterexamples', [])
    if res.get('status') == 'SEARCH_BOUND_REACHED':
        return res
    if not cex:
        res['status'] = 'NO_COUNTEREXAMPLE_WITHIN_EXHAUSTIVE_SCOPE'
        return res
    confirmed, spurious, mismatches, incomplete, impossible = [], [], [], [], []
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
            elif v['kind'] == 'SOURCE_IMPOSSIBLE_TRANSITION':
                impossible.append(item2)
            else:
                mismatches.append(item2)
    res['counterexamples_confirmed'] = confirmed
    res['counterexamples_spurious'] = spurious
    res['counterexamples_mismatch'] = mismatches
    res['counterexamples_incomplete'] = incomplete
    res['counterexamples_source_impossible'] = impossible
    if confirmed:
        res['status'] = 'COUNTEREXAMPLE_CONFIRMED_IN_MODEL'
    elif impossible:
        res['status'] = 'SOURCE_IMPOSSIBLE_TRANSITION'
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
