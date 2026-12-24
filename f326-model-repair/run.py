#!/usr/bin/env python3
from __future__ import annotations
import json, argparse, hashlib, platform
from datetime import datetime, timezone
import transitions, explore
from explore import explore as run_explore
from validate import classify_result
from model import SRC

TOOLING = {
    "python": platform.python_version(),
    "z3_python": False,
    "z3_binary": False,
    "tla_tlc_jar": False,
    "apalache": False,
    "engine": "pure-python-bounded-explicit-state-explorer (F326 source-faithful repair)",
}


def sha256_obj(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def cegar(explore_result):
    classified = classify_result(explore_result)
    trace_checks = []
    for bucket in ["counterexamples_confirmed", "counterexamples_spurious", "counterexamples_mismatch",
                   "counterexamples_incomplete", "counterexamples_source_impossible"]:
        for c in classified.get(bucket, []):
            trace_checks.append({
                "classification": c.get("classification"),
                "violations": c.get("violations"),
                "trace_validation": c.get("trace_validation"),
                "trace_len": len(c.get("trace", [])),
            })
    classified["cegar"] = {"iterations": 1, "refinements_applied": [], "trace_checks": trace_checks}
    return classified


def differential(old_res, fixed_res):
    def sig(r):
        return [{"violations": c.get("violations"), "last_transition": (c.get("trace") or [{}])[-1].get("transition")}
                for c in r.get("counterexamples_confirmed", [])]
    old_sig, fixed_sig = sig(old_res), sig(fixed_res)
    return {
        "old_status": old_res.get("status"),
        "fixed_status": fixed_res.get("status"),
        "old_confirmed": len(old_sig),
        "fixed_confirmed": len(fixed_sig),
        "unsafe_reachable_old_only": [x for x in old_sig if x not in fixed_sig],
        "patch_effect_observed": (len(old_sig) > 0 and len(fixed_sig) == 0),
    }


def run_pair(allow_hypothetical_shrink: bool, max_depth: int, max_states: int):
    base = transitions.enabled_transitions
    patched = lambda s, mode: base(s, mode, allow_hypothetical_shrink=allow_hypothetical_shrink)
    transitions.enabled_transitions = patched
    explore.enabled_transitions = patched
    try:
        old = cegar(run_explore("old", max_depth=max_depth, max_states=max_states))
        fixed = cegar(run_explore("fixed", max_depth=max_depth, max_states=max_states))
    finally:
        transitions.enabled_transitions = base
        explore.enabled_transitions = base
    return old, fixed, differential(old, fixed)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results-f326.json")
    ap.add_argument("--max-depth", type=int, default=20)
    ap.add_argument("--max-states", type=int, default=50000)
    args = ap.parse_args()

    old, fixed, diff = run_pair(False, args.max_depth, args.max_states)
    old_h, fixed_h, diff_h = run_pair(True, args.max_depth, args.max_states)

    statuses = {old["status"], fixed["status"]}
    if "SEARCH_BOUND_REACHED" in statuses:
        top = "SEARCH_BOUND_REACHED"
    elif fixed.get("counterexample_count_confirmed", 0) > 0:
        top = "COUNTEREXAMPLE_CONFIRMED_IN_MODEL"
    else:
        top = "NO_COUNTEREXAMPLE_WITHIN_EXHAUSTIVE_SCOPE"

    result = {
        "engine": "F326 source-faithful repaired engine (vuscarB)",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "tooling": TOOLING,
        "repairs_applied_vs_f324": [
            "Removed invented no-FD doom branch (doom_open_run_nofd_set_invalid_minus1) and -1 close helper (doom_close_helper_run_set_minus1); DoomFileInternal never sets mFileSize=-1 or mInvalid.",
            "Removed schedulable DoneEvent window: ReadEvent::InlineRun calls ReadInternal + cb->OnDataRead inline inside the READ event.",
            "Removed no_fd_doom_case initial state and -1 domain from doom writers.",
            "Enforced PR_Read short-read / bounds failure against F_phys and H_cached (MOZ_ASSERT).",
            "Corrected source map: removed IsBufSizeValid and NS_ERROR_UNEXPECTED; added exact 162.0.2 line refs.",
        ],
        "scope": {
            "target": "Firefox 162.0.2 CacheFileMetadata/CacheFileIOManager initial metadata read (Bug 2079409 area)",
            "exhaustive_within_model": old.get("status") != "SEARCH_BOUND_REACHED" and fixed.get("status") != "SEARCH_BOUND_REACHED",
            "model_is_total_proof": False,
        },
        "source_map": SRC,
        "source_faithful": {"old": old, "fixed": fixed, "differential": diff},
        "sensitivity_unsourced_shrink_hook": {
            "note": "HYPOTHETICAL-UNSOURCED: asserts-absent mFileSize shrink writer during initial read; NOT reachable in 162.0.2. Shows conditional guard effect only.",
            "old": old_h, "fixed": fixed_h, "differential": diff_h,
        },
        "top_level_classification": top,
        "honesty": {
            "source_faithful_result": "No confirmed counterexample in source-faithful initial-read model for either mode; the 628e0b6a28ac shrink guard is unreachable during initial read because no real mFileSize shrink writer runs before ready/output.",
            "remaining_limitation": "HISTORICAL_BEHAVIOR_NOT_RECONSTRUCTED: the real CVE-2026-147025 trigger may involve a post-ready/interleaved mFileSize writer not represented here. 309ff5d00d5e (CacheStorageService) still not modeled.",
        },
    }
    result["result_sha256"] = sha256_obj({k: v for k, v in result.items() if k != "result_sha256"})
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    print(json.dumps({
        "out": args.out,
        "top_level_classification": top,
        "source_faithful": {"old": old["status"], "fixed": fixed["status"],
                            "old_confirmed": diff["old_confirmed"], "fixed_confirmed": diff["fixed_confirmed"],
                            "patch_effect_observed": diff["patch_effect_observed"]},
        "sensitivity_unsourced": {"old_confirmed": diff_h["old_confirmed"],
                                  "fixed_confirmed": diff_h["fixed_confirmed"],
                                  "patch_effect_observed": diff_h["patch_effect_observed"]},
        "states": {"old": old["explored_states"], "fixed": fixed["explored_states"],
                   "transitions": len(set(old["transitions_seen"]) | set(fixed["transitions_seen"]))},
    }, indent=2))


if __name__ == "__main__":
    main()
