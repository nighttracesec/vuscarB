from __future__ import annotations
from dataclasses import replace
from typing import List, Tuple
from model import State, SRC, is_buf_size_valid, plan_buf_size, HEADER_MIN, K_MIN_METADATA_READ, K_MAX_METADATA_SIZE

# Transition = (name, new_state, source_ref, assumptions)

def enabled_transitions(s: State, mode: str) -> List[Tuple[str, State, str, str]]:
    out: List[Tuple[str, State, str, str]] = []
    assert mode in ('old', 'fixed')

    # T1 Plan/read metadata (ReadMetadata). Only before ready/output lifecycle; initial read.
    if s.phase == 'init' and not s.ready and not s.invalid and not s.doomed:
        offset, b = plan_buf_size(s.H_cached)
        if s.H_cached == 0:
            out.append(('plan_readmeta_size0_empty', replace(s, phase='cb_done', B=0, O=0,
                        metadata_state='empty', listener_status='ok'),
                        SRC['ReadMetadata'], 'size==0 => InitEmptyMetadata, notify ok'))
        else:
            # Fixed added IsBufSizeValid; old had partial checks (max/min) but not fileSize<bufSize relation.
            # For planned b from same H_cached, plan makes b<=H_cached; mismatch case is modeled separately.
            old_reject = (b > K_MAX_METADATA_SIZE or b < HEADER_MIN)
            fixed_reject = (not is_buf_size_valid(b, s.H_cached))
            if mode == 'fixed' and fixed_reject:
                out.append(('plan_readmeta_invalid_buf_fixed_reject', replace(s, phase='cb_done', B=b, O=offset,
                            metadata_state='empty', listener_status='ok'),
                            SRC['IsBufSizeValid'], 'fixed: invalid buf size => empty metadata'))
            elif mode == 'old' and old_reject:
                out.append(('plan_readmeta_invalid_buf_old_reject', replace(s, phase='cb_done', B=b, O=offset,
                            metadata_state='empty', listener_status='ok'),
                            'CacheFileMetadata.cpp pre-309: max/min checks only', 'old: reject only min/max'))
            else:
                out.append(('plan_readmeta_dispatch_read', replace(s, phase='read_dispatched', B=b, O=offset),
                            SRC['ReadMetadata'] + ';' + SRC['ReadInternal'],
                            'ReadMetadata plans B/O from H_cached and dispatches CacheFileIOManager::Read'))

    # T2 ReadInternal completes successfully: PR_Read returns B bytes, DoneEvent queued at READ.
    if s.phase == 'read_dispatched' and not s.invalid and not s.doomed and not s.read_done_event_pending:
        # Source-faithful precondition: ReadInternal validates offset/count against file/handle; success means B bytes read.
        if s.O + s.B <= s.H_cached and s.H_cached >= 0 and s.O >= 0 and s.B > 0:
            out.append(('readinternal_ok_queue_doneevent', replace(s, phase='read_done', read_result='ok',
                        bytes_read=s.B, read_done_event_pending=True),
                        SRC['ReadInternal'] + ';' + SRC['ReadEvent_Run'],
                        'PR_Read read B bytes; posts DoneEvent(status=NS_OK) on READ priority'))
        # Bounds fail path (e.g. inconsistent/corrupt size) -> failed result queued.
        if s.B > 0 and (s.O + s.B > s.H_cached):
            out.append(('readinternal_bounds_fail_queue_doneevent', replace(s, phase='read_done', read_result='fail',
                        bytes_read=0, read_done_event_pending=True),
                        SRC['ReadInternal'],
                        'offset+count exceeds cached size/bounds => read fails'))

    # T3 ReadInternal fails (I/O error/short read) even if bounds were ok.
    if s.phase == 'read_dispatched' and not s.invalid and not s.doomed and not s.read_done_event_pending and s.B > 0 and s.O + s.B <= s.H_cached:
        out.append(('readinternal_io_fail_queue_doneevent', replace(s, phase='read_done', read_result='fail',
                    bytes_read=0, read_done_event_pending=True),
                    SRC['ReadInternal'], 'I/O failure or short read => DoneEvent with failure'))

    # T4 DoomFile dispatches OPEN_PRIORITY event.
    if s.phase in ('init', 'read_dispatched', 'read_done') and not s.doom_open_pending and not s.doomed and not s.invalid:
        out.append(('doomfile_dispatch_open_priority', replace(s, doom_open_pending=True),
                    SRC['DoomFile'], 'CacheFileIOManager::DoomFile dispatches DoomFileEvent at OPEN_PRIORITY'))

    # T5 OPEN_PRIORITY doom event runs. Must run before READ/CLOSE events (priority 0).
    if s.doom_open_pending:
        if s.no_fd_doom_case:
            # Special no-fd branch: no active file descriptor/handle path; sets invalid and mFileSize=-1 now.
            out.append(('doom_open_run_nofd_set_invalid_minus1', replace(s, doom_open_pending=False, doomed=True,
                        invalid=True, H_cached=-1),
                        SRC['DoomFileInternal_nofd'],
                        'no-fd doom special case: sets invalid and mFileSize=-1 at OPEN_PRIORITY (no CLOSE helper)'))
        else:
            # Active fd: marks invalid and dispatches CLOSE helper; does NOT set mFileSize=-1 now.
            out.append(('doom_open_run_activefd_queue_close_helper', replace(s, doom_open_pending=False,
                        doom_close_helper_pending=True, invalid=True),
                        SRC['DoomFileInternal_activefd'],
                        'active-fd doom: sets invalid, dispatches DoomFileHelperEvent(CLOSE); mFileSize unchanged now'))

    # T6 READ DoneEvent callback runs. READ priority (4) runs before CLOSE (5), but after OPEN_PRIORITY (0).
    if s.read_done_event_pending and not s.doom_open_pending:
        ns = replace(s, read_done_event_pending=False)
        name, ns2, src, assumption = on_data_read_transition(ns, mode)
        out.append((name, ns2, src, assumption))

    # T7 CLOSE doom helper runs only when no higher-priority READ pending and no OPEN pending.
    if s.doom_close_helper_pending and not s.read_done_event_pending and not s.doom_open_pending:
        out.append(('doom_close_helper_run_set_minus1', replace(s, doom_close_helper_pending=False,
                    doomed=True, invalid=True, H_cached=-1),
                    SRC['OnFileDoomed_mgr'],
                    'CLOSE helper runs after READ callback; marks invalid and sets mFileSize=-1'))

    # T8 Normal truncation producers (only post-ready/write lifecycle, not initial metadata read).
    if s.ready and s.output_active and not s.doomed and not s.invalid and s.phase == 'cb_done':
        # shrink truncate from OnDataWritten
        for new_size in [0, 8, 40]:
            if new_size < s.H_cached and s.H_cached > 0:
                out.append((f'truncate_ondatawritten_to_{new_size}', replace(s, H_cached=new_size, F_phys=new_size, invalid=True),
                            SRC['OnDataWritten_truncate'] + ';' + SRC['TruncateSeekSetEOFInternal'],
                            'post-ready output truncate via OnDataWritten -> TruncateSeekSetEOFInternal (sets invalid+mFileSize)'))
        # alt-data truncate path
        if s.alt_data_ctx:
            for new_size in [0, 8, 40]:
                if new_size <= s.H_cached:
                    out.append((f'truncate_altdata_to_{new_size}', replace(s, H_cached=new_size, F_phys=new_size, invalid=True),
                                SRC['CacheFile_Truncate_altdata'] + ';' + SRC['TruncateSeekSetEOFInternal'],
                                'alt-data CacheFile::Truncate requires mReady/output; calls TruncateSeekSetEOFInternal'))

    # T9 External file truncation (environment) - changes physical file only, not H_cached.
    # Modeled as possible only before read is consumed from disk in this abstraction? We allow before dispatch/read completion.
    if s.phase in ('init', 'read_dispatched') and s.F_phys == s.H_cached and s.H_cached > HEADER_MIN:
        out.append(('env_external_truncate_file_only', replace(s, F_phys=8),
                    SRC['Env_external_truncation'],
                    'external truncation changes file size on disk but no CacheFileIOManager mFileSize writer runs'))

    # T10 Open/stat refresh NOT modeled as happening during initial read; mFileSize is cached.
    # No transition mutates H_cached except real writers/open/nofd-doom/close-helper.

    return out


def on_data_read_transition(s: State, mode: str) -> Tuple[str, State, str, str]:
    # OnDataRead runs with callback result. H_cached is whatever handle currently has.
    if s.read_result == 'fail':
        if mode == 'fixed':
            return ('ondataread_fail_fixed_safe', replace(s, phase='cb_done', metadata_state='empty',
                        listener_status='ok', parser_ran=False, guard_triggered=False),
                        SRC['OnDataRead_fixed'],
                        'fixed: NS_FAILED(aResult) => InitEmptyMetadata + notify ok (safe fail-closed)')
        else:
            return ('ondataread_fail_old_weaker', replace(s, phase='cb_done', metadata_state='empty',
                        listener_status='other_error', parser_ran=False, guard_triggered=False),
                        SRC['OnDataRead_old'],
                        'old: failed read path was weaker (pre-309 patch changed this to InitEmptyMetadata)')

    # success
    if s.read_result != 'ok':
        return ('ondataread_invalid_state', replace(s, phase='cb_done', metadata_state='empty', listener_status='other_error'),
                'model invariant', 'unexpected read_result')

    size_inconsistent = (s.B > 0 and (s.H_cached < 0 or s.H_cached < s.B))
    invalidated = (s.invalid or s.doomed or s.H_cached == -1)
    if mode == 'fixed':
        # fixed checks size < mBufSize after read success (source-observed 162.0.2)
        if size_inconsistent:
            return ('ondataread_fixed_shrink_guard', replace(s, phase='cb_done', metadata_state='empty',
                        listener_status='ok', parser_ran=False, guard_triggered=True),
                        SRC['OnDataRead_fixed'],
                        'fixed/source-observed (162.0.2): size < mBufSize (or invalidated -1) => InitEmptyMetadata + notify NS_OK, no parse (guard triggered)')
        # no shrink; parse path (simplified: valid buffer => parsed)
        return ('ondataread_fixed_parse', replace(s, phase='cb_done', metadata_state='parsed',
                    listener_status='ok', parser_ran=True, guard_triggered=False,
                    parsed_with_size_inconsistency=size_inconsistent, parsed_after_invalidation=invalidated),
                    SRC['ParseMetadata'],
                    'fixed: no shrink detected and buffer present => parse metadata')
    else:
        # old: no shrink guard; if read succeeded it proceeds to parse/trust buffer
        if size_inconsistent:
            return ('ondataread_old_shrink_no_guard_parse', replace(s, phase='cb_done', metadata_state='parsed',
                        listener_status='ok', parser_ran=True, guard_triggered=False,
                        parsed_with_size_inconsistency=True, parsed_after_invalidation=invalidated),
                        SRC['OnDataRead_old'],
                        'old: no shrink guard; successful read but stale/larger B may be parsed (unsafe state)')
        return ('ondataread_old_parse', replace(s, phase='cb_done', metadata_state='parsed',
                    listener_status='ok', parser_ran=True, guard_triggered=False,
                    parsed_with_size_inconsistency=False, parsed_after_invalidation=invalidated),
                    SRC['ParseMetadata'],
                    'old: read ok and no size inconsistency observed => parse')
