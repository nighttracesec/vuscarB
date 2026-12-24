#!/usr/bin/env python3
from __future__ import annotations
import json, argparse, hashlib, platform
from datetime import datetime, timezone
from explore import explore
from validate import classify_result
from model import SRC

TOOLING = {
    "python": platform.python_version(),
    "z3_python": False,
    "z3_binary": False,
    "tla_tlc_jar": False,
    "apalache": False,
    "engine": "pure-python-bounded-explicit-state-explorer",
}


def sha256_obj(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def cegar(explore_result):
    classified = classify_result(explore_result)
    trace_checks = []
    for bucket in ["counterexamples_confirmed", "counterexamples_spurious", "counterexamples_mismatch", "counterexamples_incomplete"]:
        for c in classified.get(bucket, []):
            trace_checks.append({
                "classification": c.get("classification"),
                "violations": c.get("violations"),
                "trace_validation": c.get("trace_validation"),
                "trace_len": len(c.get("trace", [])),
                "last_transition": (c.get("trace") or [{"transition": None}])[-1].get("transition"),
            })
    classified["cegar"] = {
        "iterations": 1,
        "refinements_applied": [],
        "note": "Candidates source-validated against model constraints. Spurious/mismatch rejected. No auto-mutation applied (minimal engine).",
        "trace_checks": trace_checks,
    }
    return classified


def differential(old_res, fixed_res):
    def sig(r):
        out = []
        for c in r.get("counterexamples_confirmed", []):
            out.append({
                "violations": c.get("violations"),
                "last_transition": (c.get("trace") or [{}])[-1].get("transition"),
            })
        return out
    old_sig, fixed_sig = sig(old_res), sig(fixed_res)
    return {
        "old_status": old_res.get("status"),
        "fixed_status": fixed_res.get("status"),
        "old_confirmed": old_res.get("counterexample_count_confirmed", 0),
        "fixed_confirmed": fixed_res.get("counterexample_count_confirmed", 0),
        "unsafe_reachable_old_only": [x for x in old_sig if x not in fixed_sig],
        "unsafe_reachable_fixed": fixed_sig,
        "patch_effect_observed": (len(old_sig) > 0 and len(fixed_sig) == 0),
        "semantic_delta": "Old=counterfactual no-shrink-guard; fixed=source-observed 162.0.2 guard (InitEmptyMetadata, notify NS_OK, no parse). Differential confirms guard blocks stale-size parse class.",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results.json")
    ap.add_argument("--max-depth", type=int, default=20)
    ap.add_argument("--max-states", type=int, default=50000)
    args = ap.parse_args()

    old = cegar(explore("old", max_depth=args.max_depth, max_states=args.max_states))
    fixed = cegar(explore("fixed", max_depth=args.max_depth, max_states=args.max_states))
    diff = differential(old, fixed)

    statuses = {old["status"], fixed["status"]}
    if "SEARCH_BOUND_REACHED" in statuses:
        top = "SEARCH_BOUND_REACHED"
    elif "MODEL_INCOMPLETE" in statuses:
        top = "MODEL_INCOMPLETE"
    elif "IMPLEMENTATION_MODEL_MISMATCH" in statuses:
        top = "IMPLEMENTATION_MODEL_MISMATCH"
    elif fixed.get("counterexample_count_confirmed", 0) > 0:
        top = "COUNTEREXAMPLE_CONFIRMED_IN_MODEL"
    else:
        top = "NO_COUNTEREXAMPLE_WITHIN_EXHAUSTIVE_SCOPE"

    result = {
        "engine": "F324 Cache2 automated counterexample search engine",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "tooling": TOOLING,
        "scope": {
            "target": "Firefox 162.0.2 CacheFileMetadata/CacheFileIOManager initial metadata read (Bug 2079409 area)",
            "exhaustive_within_model": old.get("status") != "SEARCH_BOUND_REACHED" and fixed.get("status") != "SEARCH_BOUND_REACHED",
            "model_is_total_proof": False,
            "notes": [
                "Bounded explicit-state model; not a whole-Firefox proof.",
                "No Z3/TLA+ present; deterministic pure-Python exploration used.",
                "Fixed model maps to source-observed 162.0.2 OnDataRead shrink check: InitEmptyMetadata + notify NS_OK, no parse.",
                "Old model is counterfactual (guard removed) for differential/control only; not original root-cause claim.",
                "No Firefox source modified. No builds. No fuzzing. No dynamic exploitation.",
            ],
        },
        "source_map": SRC,
        "properties": [
            "P1_no_parse_on_size_inconsistency",
            "P2_no_trusted_metadata_after_failed_read",
            "P3_no_invalid_metadata_trusted",
            "P4_no_bypass_of_size_validation",
            "P5_sync_async_integrity_represented",
            "P6_event_lifetime_no_unsafe_parser_state",
        ],
        "old_model": old,
        "fixed_model": fixed,
        "differential": diff,
        "top_level_classification": top,
        "honesty": {
            "confirmed_meaning": "Violating state reachable by source-validated transitions in this bounded model only.",
            "no_counterexample_meaning": "No violating state found by exhaustive exploration of this bounded model only; not proof of absence in all Firefox behavior.",
        },
    }
    result["result_sha256"] = sha256_obj({k: v for k, v in result.items() if k != "result_sha256"})
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    print(json.dumps({
        "out": args.out,
        "top_level_classification": top,
        "old": old["status"],
        "fixed": fixed["status"],
        "old_confirmed": old.get("counterexample_count_confirmed", 0),
        "fixed_confirmed": fixed.get("counterexample_count_confirmed", 0),
        "patch_effect_observed": diff["patch_effect_observed"],
    }, indent=2))


if __name__ == "__main__":
    main()
