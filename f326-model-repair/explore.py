from __future__ import annotations
from dataclasses import asdict
from typing import Dict, Any, List
from collections import deque
from model import initial_states
from transitions import enabled_transitions
from properties import bad_state


def explore(mode: str, max_depth: int = 20, max_states: int = 50000) -> Dict[str, Any]:
    if mode not in ('old', 'fixed'):
        raise ValueError(mode)
    visited = set()
    q = deque()
    for s in initial_states():
        q.append((s, [], 0))
    explored = 0
    counterexamples = []
    transitions_seen = set()

    while q:
        s, trace, depth = q.popleft()
        k = (s.key(), depth <= max_depth)  # depth not in state key; visited by state only
        sk = s.key()
        if sk in visited:
            continue
        visited.add(sk)
        explored += 1
        if explored > max_states:
            return {
                'mode': mode,
                'status': 'SEARCH_BOUND_REACHED',
                'explored_states': explored,
                'visited_states': len(visited),
                'max_depth': max_depth,
                'counterexamples': counterexamples,
                'transitions_seen': sorted(transitions_seen),
            }

        violations = bad_state(s)
        if violations:
            counterexamples.append({
                'classification': 'COUNTEREXAMPLE_CANDIDATE',
                'mode': mode,
                'depth': depth,
                'violations': violations,
                'final_state': asdict(s),
                'trace': trace,
            })
            # continue searching for more; bounded

        if depth >= max_depth:
            continue

        for name, ns, src, assumption in enabled_transitions(s, mode):
            transitions_seen.add(name)
            ntrace = trace + [{
                'step': len(trace) + 1,
                'transition': name,
                'source': src,
                'assumption': assumption,
                'before': asdict(s),
                'after': asdict(ns),
            }]
            if ns.key() not in visited:
                q.append((ns, ntrace, depth + 1))

    status = 'NO_COUNTEREXAMPLE_WITHIN_EXHAUSTIVE_SCOPE' if not counterexamples else 'COUNTEREXAMPLE_CONFIRMED_IN_MODEL'
    # CEGAR-style note: candidates still need source validation by validate_trace().
    if counterexamples:
        status = 'COUNTEREXAMPLE_CANDIDATE_FOUND'
    return {
        'mode': mode,
        'status': status,
        'explored_states': explored,
        'visited_states': len(visited),
        'max_depth': max_depth,
        'counterexamples': counterexamples,
        'transitions_seen': sorted(transitions_seen),
    }
