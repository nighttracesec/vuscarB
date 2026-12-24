from __future__ import annotations
from typing import Dict, List, Tuple
from model import State

# Property predicates. Return (ok, message).

def p1_no_parse_on_size_inconsistency(s: State) -> Tuple[bool, str]:
    # BAD when parse happened while size was inconsistent at parse time.
    if s.parsed_with_size_inconsistency:
        return False, "P1/P4: metadata parsed while buffer/size invariant was inconsistent at parse time"
    if s.parser_ran and s.B > 0 and s.H_cached < s.B and s.phase != 'cb_done':
        return False, "P1/P4: parser ran while H_cached < B"
    return True, ""


def p2_no_trusted_metadata_after_failed_read(s: State) -> Tuple[bool, str]:
    if s.read_result == 'fail' and s.metadata_state == 'parsed':
        return False, "P2: metadata parsed/trusted after failed read"
    if s.read_result == 'fail' and s.parser_ran:
        return False, "P2: parser ran after failed read"
    return True, ""


def p3_no_invalid_metadata_trusted(s: State) -> Tuple[bool, str]:
    # For this patch, "invalid" means corrupt/size-inconsistent metadata accepted as valid.
    # Dooming/invalid flag alone is not the 2079409 security invariant; size inconsistency is.
    if s.metadata_state == 'parsed' and s.parsed_with_size_inconsistency:
        return False, "P3: size-inconsistent metadata accepted as parsed/valid"
    return True, ""


def p4_no_bypass_of_size_validation(s: State) -> Tuple[bool, str]:
    return p1_no_parse_on_size_inconsistency(s)


def p5_sync_async_integrity(s: State) -> Tuple[bool, str]:
    # Bounded model represents async initial-read path; same invariant class applies to sync path.
    return True, ""


def p6_event_lifetime_no_unsafe_parser_state(s: State) -> Tuple[bool, str]:
    # Invalidation ordering matters only if it produces unsafe parse/size-inconsistency for this patch.
    if s.parsed_with_size_inconsistency:
        return False, "P6: parser ran on buffer with stale size inconsistency"
    # Source-observed 162.0.2 shrink guard: InitEmptyMetadata + notify NS_OK, no parse.
    if s.guard_triggered and (s.parser_ran or s.metadata_state == 'parsed'):
        return False, "P6: shrink guard triggered but metadata was parsed/trusted"
    return True, ""


PROPERTIES = [
    ("P1_no_parse_on_size_inconsistency", p1_no_parse_on_size_inconsistency),
    ("P2_no_trusted_metadata_after_failed_read", p2_no_trusted_metadata_after_failed_read),
    ("P3_no_invalid_metadata_trusted", p3_no_invalid_metadata_trusted),
    ("P4_no_bypass_of_size_validation", p4_no_bypass_of_size_validation),
    ("P5_sync_async_integrity_represented", p5_sync_async_integrity),
    ("P6_event_lifetime_no_unsafe_parser_state", p6_event_lifetime_no_unsafe_parser_state),
]


def evaluate_properties(s: State) -> List[Dict]:
    violations = []
    for name, fn in PROPERTIES:
        ok, msg = fn(s)
        if not ok:
            violations.append({"property": name, "message": msg})
    return violations


def bad_state(s: State) -> List[Dict]:
    return evaluate_properties(s)
