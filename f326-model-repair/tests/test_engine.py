import unittest
from model import State, initial_states, is_buf_size_valid, plan_buf_size
from transitions import enabled_transitions
from explore import explore
from validate import classify_result, validate_trace


class TestRepairInvariants(unittest.TestCase):
    def test_no_minus1_doom_transition(self):
        for s in initial_states():
            for mode in ('old', 'fixed'):
                names = [t[0] for t in enabled_transitions(s, mode)]
                self.assertNotIn('doom_open_run_nofd_set_invalid_minus1', names)
                self.assertNotIn('doom_close_helper_run_set_minus1', names)
                self.assertFalse(any('minus1' in n for n in names))

    def test_doom_open_preserves_size_and_invalid(self):
        s = State(H_cached=200, F_phys=200, invalid=False, doomed=False, fd_open=True,
                  phase='read_dispatched', B=200, O=0, read_result='none', bytes_read=0,
                  ready=False, output_active=False, alt_data_ctx=False, doom_open_pending=True,
                  metadata_state='none', listener_status='none', parser_ran=False, guard_triggered=False)
        name, ns, src, assumption = enabled_transitions(s, 'fixed')[0]
        self.assertEqual(name, 'doom_open_run_close_fd_no_size_write')
        self.assertEqual(ns.H_cached, 200)
        self.assertFalse(ns.invalid)
        self.assertTrue(ns.doomed)
        self.assertFalse(ns.fd_open)

    def test_no_pending_doneevent_window(self):
        s = State(H_cached=200, F_phys=200, invalid=False, doomed=False, fd_open=True,
                  phase='read_dispatched', B=200, O=0, read_result='none', bytes_read=0,
                  ready=False, output_active=False, alt_data_ctx=False, doom_open_pending=False,
                  metadata_state='none', listener_status='none', parser_ran=False, guard_triggered=False)
        for mode in ('old', 'fixed'):
            names = [t[0] for t in enabled_transitions(s, mode)]
            self.assertTrue(any(n.startswith('ondataread_') or n.startswith('read_event_inline_') for n in names))
            self.assertFalse(any('queue_doneevent' in n for n in names))

    def test_short_read_fails_closed(self):
        s = State(H_cached=200, F_phys=8, invalid=False, doomed=False, fd_open=True,
                  phase='read_dispatched', B=200, O=0, read_result='none', bytes_read=0,
                  ready=False, output_active=False, alt_data_ctx=False, doom_open_pending=False,
                  metadata_state='none', listener_status='none', parser_ran=False, guard_triggered=False)
        trans = {t[0]: t for t in enabled_transitions(s, 'fixed')}
        name, ns, src, assumption = trans['read_event_inline_short_or_bounds_fail']
        self.assertFalse(ns.parser_ran)
        self.assertEqual(ns.metadata_state, 'empty')


class TestExplorer(unittest.TestCase):
    def test_source_faithful_no_counterexample_both_modes(self):
        for mode in ('old', 'fixed'):
            r = classify_result(explore(mode, max_depth=20, max_states=50000))
            self.assertEqual(r['status'], 'NO_COUNTEREXAMPLE_WITHIN_EXHAUSTIVE_SCOPE')
            self.assertEqual(r.get('counterexample_count_confirmed', 0), 0)

    def test_sensitivity_hook_rejects_as_source_impossible(self):
        import transitions, explore
        base = transitions.enabled_transitions
        patched = lambda s, mode: base(s, mode, allow_hypothetical_shrink=True)
        transitions.enabled_transitions = patched
        explore.enabled_transitions = patched
        try:
            r = classify_result(explore.explore('old', max_depth=20, max_states=50000))
            self.assertGreater(len(r.get('counterexamples_source_impossible', [])), 0)
            for c in r.get('counterexamples_source_impossible', []):
                self.assertTrue(any('HYPOTHETICAL_' in st['transition'] for st in c['trace']))
        finally:
            transitions.enabled_transitions = base
            explore.enabled_transitions = base

    def test_validate_trace_broken_chain(self):
        bad = [{'transition': 'x', 'source': 's', 'assumption': 'a', 'before': {'a': 1}, 'after': {'a': 2}},
               {'transition': 'y', 'source': 's', 'assumption': 'a', 'before': {'a': 999}, 'after': {'a': 3}}]
        v = validate_trace(bad)
        self.assertFalse(v['valid'])
        self.assertEqual(v['kind'], 'IMPLEMENTATION_MODEL_MISMATCH')


if __name__ == '__main__':
    unittest.main()
