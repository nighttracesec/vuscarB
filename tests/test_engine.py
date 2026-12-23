import unittest
from model import State, initial_states, is_buf_size_valid, plan_buf_size
from transitions import enabled_transitions, on_data_read_transition
from properties import bad_state
from explore import explore
from validate import classify_result, validate_trace


class TestModelBasics(unittest.TestCase):
    def test_buf_size_valid_examples(self):
        self.assertTrue(is_buf_size_valid(1024, 4096))
        self.assertFalse(is_buf_size_valid(8, 4096))
        self.assertFalse(is_buf_size_valid(4096, 1024))
        self.assertFalse(is_buf_size_valid(300000, 400000))

    def test_plan_buf_size(self):
        self.assertEqual(plan_buf_size(0), (0, 0))
        o, b = plan_buf_size(200)
        self.assertEqual((o, b), (0, 200))
        o, b = plan_buf_size(5000)
        self.assertTrue(o >= 0 and b > 0 and o + b == 5000)

    def test_initial_states_deterministic(self):
        self.assertEqual([s.key() for s in initial_states()], [s.key() for s in initial_states()])


class TestTransitions(unittest.TestCase):
    def test_no_truncation_in_initial_read_phase(self):
        for s in initial_states():
            for name, *_ in enabled_transitions(s, "old"):
                self.assertFalse(name.startswith("truncate_"))
            for name, *_ in enabled_transitions(s, "fixed"):
                self.assertFalse(name.startswith("truncate_"))

    def test_priority_read_before_close(self):
        s = State(H_cached=200, F_phys=200, invalid=True, doomed=False, phase="read_done", B=200, O=0,
                  read_result="ok", bytes_read=200, ready=False, output_active=False, alt_data_ctx=False,
                  no_fd_doom_case=False, read_done_event_pending=True, doom_open_pending=False,
                  doom_close_helper_pending=True, metadata_state="none", listener_status="none", parser_ran=False, guard_triggered=False)
        names = [t[0] for t in enabled_transitions(s, "fixed")]
        self.assertTrue(any(n.startswith("ondataread_") for n in names))
        self.assertNotIn("doom_close_helper_run_set_minus1", names)

    def test_nofd_doom_sets_minus1_immediately(self):
        s = State(H_cached=200, F_phys=200, invalid=False, doomed=False, phase="init", B=0, O=0,
                  read_result="none", bytes_read=0, ready=False, output_active=False, alt_data_ctx=False,
                  no_fd_doom_case=True, read_done_event_pending=False, doom_open_pending=True,
                  doom_close_helper_pending=False, metadata_state="none", listener_status="none", parser_ran=False, guard_triggered=False)
        names = [t[0] for t in enabled_transitions(s, "fixed")]
        self.assertIn("doom_open_run_nofd_set_invalid_minus1", names)


class TestProperties(unittest.TestCase):
    def test_old_model_detects_shrink_inconsistency_counterexample(self):
        s = State(H_cached=-1, F_phys=200, invalid=True, doomed=True, phase="read_done", B=200, O=0,
                  read_result="ok", bytes_read=200, ready=False, output_active=False, alt_data_ctx=False,
                  no_fd_doom_case=True, read_done_event_pending=False, doom_open_pending=False,
                  doom_close_helper_pending=False, metadata_state="none", listener_status="none", parser_ran=False, guard_triggered=False)
        name, ns, src, assumption = on_data_read_transition(s, "old")
        self.assertEqual(name, "ondataread_old_shrink_no_guard_parse")
        self.assertTrue(bad_state(ns))

    def test_fixed_model_blocks_same_case(self):
        s = State(H_cached=-1, F_phys=200, invalid=True, doomed=True, phase="read_done", B=200, O=0,
                  read_result="ok", bytes_read=200, ready=False, output_active=False, alt_data_ctx=False,
                  no_fd_doom_case=True, read_done_event_pending=False, doom_open_pending=False,
                  doom_close_helper_pending=False, metadata_state="none", listener_status="none", parser_ran=False, guard_triggered=False)
        name, ns, src, assumption = on_data_read_transition(s, "fixed")
        self.assertEqual(name, "ondataread_fixed_shrink_guard")
        self.assertFalse(bad_state(ns))
        self.assertEqual(ns.metadata_state, "empty")
        self.assertFalse(ns.parser_ran)

    def test_bad_state_rejects_parse_after_failed_read(self):
        s = State(H_cached=200, F_phys=200, invalid=False, doomed=False, phase="cb_done", B=200, O=0,
                  read_result="fail", bytes_read=0, ready=False, output_active=False, alt_data_ctx=False,
                  no_fd_doom_case=False, read_done_event_pending=False, doom_open_pending=False,
                  doom_close_helper_pending=False, metadata_state="parsed", listener_status="ok", parser_ran=True, guard_triggered=False)
        self.assertTrue(bad_state(s))


class TestExplorer(unittest.TestCase):
    def test_explore_old_finds_confirmed_counterexample(self):
        r = classify_result(explore("old", max_depth=12, max_states=5000))
        self.assertEqual(r["status"], "COUNTEREXAMPLE_CONFIRMED_IN_MODEL")
        self.assertGreaterEqual(r.get("counterexample_count_confirmed", 0), 1)

    def test_explore_fixed_no_confirmed_counterexample(self):
        r = classify_result(explore("fixed", max_depth=12, max_states=5000))
        self.assertEqual(r["status"], "NO_COUNTEREXAMPLE_WITHIN_EXHAUSTIVE_SCOPE")
        self.assertEqual(r.get("counterexample_count_confirmed", 0), 0)

    def test_trace_validation_rejects_broken_chain(self):
        bad = [{"transition": "x", "source": "s", "assumption": "a", "before": {"a": 1}, "after": {"a": 2}},
               {"transition": "y", "source": "s", "assumption": "a", "before": {"a": 999}, "after": {"a": 3}}]
        v = validate_trace(bad)
        self.assertFalse(v["valid"])
        self.assertEqual(v["kind"], "IMPLEMENTATION_MODEL_MISMATCH")

    def test_differential_effect(self):
        old = classify_result(explore("old", max_depth=12, max_states=5000))
        fixed = classify_result(explore("fixed", max_depth=12, max_states=5000))
        self.assertGreater(old.get("counterexample_count_confirmed", 0), fixed.get("counterexample_count_confirmed", 0))


if __name__ == "__main__":
    unittest.main()
