from __future__ import annotations
from dataclasses import replace
from typing import List, Tuple
from model import State, SRC, is_buf_size_valid, plan_buf_size, HEADER_MIN, K_MAX_METADATA_SIZE


def enabled_transitions(s: State, mode: str, allow_hypothetical_shrink: bool = False) -> List[Tuple[str, State, str, str]]:
    out: List[Tuple[str, State, str, str]] = []
    assert mode in ('old', 'fixed')

    if s.phase == 'init' and not s.ready and not s.invalid and not s.doomed:
        offset, b = plan_buf_size(s.H_cached)
        if s.H_cached == 0:
            out.append(('plan_readmeta_size0_empty', replace(s, phase='cb_done', B=0, O=0,
                        invalid=True, metadata_state='empty', listener_status='ok'),
                        SRC['ReadMetadata'] + ';' + SRC['InitEmptyMetadata'],
                        'size==0 => InitEmptyMetadata + notify NS_OK'))
        else:
            reject = not is_buf_size_valid(b, s.H_cached)
            if reject:
                out.append(('plan_readmeta_invalid_buf', replace(s, phase='cb_done', B=b, O=offset,
                            invalid=True, metadata_state='empty', listener_status='ok'),
                            SRC['ReadMetadata'], 'invalid planned buf => empty metadata'))
            else:
                out.append(('plan_readmeta_dispatch_read', replace(s, phase='read_dispatched', B=b, O=offset),
                            SRC['ReadMetadata'] + ';' + SRC['Read'],
                            'ReadMetadata plans B/O from H_cached and dispatches ReadEvent at READ/READ_PRIORITY'))

    # DoomFile dispatches OPEN_PRIORITY=0; can be queued while READ (4) is queued.
    if s.phase in ('init', 'read_dispatched') and not s.doom_open_pending and not s.doomed and not s.invalid:
        out.append(('doomfile_dispatch_open_priority', replace(s, doom_open_pending=True),
                    SRC['DoomFile'] + ';' + SRC['CacheIOThread_priorities'],
                    'DoomFile dispatches DoomFileEvent at OPEN_PRIORITY=0'))

    # OPEN_PRIORITY doom event runs BEFORE queued READ event (0 < 4).
    # Source-faithful: mIsDoomed=true, mFD closed, file moved; H_cached and mInvalid UNCHANGED.
    if s.doom_open_pending:
        out.append(('doom_open_run_close_fd_no_size_write', replace(s, doom_open_pending=False,
                    doomed=True, fd_open=False),
                    SRC['DoomFileInternal'] + ';' + SRC['MaybeReleaseNSPRHandleInternal'],
                    'DoomFileInternal: mIsDoomed=true, PR_Close(mFD), mFD=nullptr, MoveToNative; NO mFileSize=-1, NO mInvalid write'))

    # READ event runs atomically: ReadInternal + inline cb->OnDataRead (no DoneEvent window).
    # Blocked while a higher-priority OPEN_PRIORITY doom event is pending.
    if s.phase == 'read_dispatched' and not s.doom_open_pending:
        out.extend(read_event_inline(s, mode))

    # Post-ready real size-shrink writers (TruncateSeekSetEOFInternal sets mInvalid then mFileSize=aEOF).
    # Never feed OnDataRead (which runs only for initial metadata read).
    if s.ready and s.output_active and not s.doomed and not s.invalid and s.phase == 'cb_done':
        for new_size in [0, 8, 40]:
            if new_size < s.H_cached and s.H_cached > 0:
                out.append((f'truncate_ondatawritten_to_{new_size}', replace(s, H_cached=new_size,
                            F_phys=new_size, invalid=True),
                            SRC['TruncateSeekSetEOFInternal'],
                            'post-ready OnDataWritten -> TruncateSeekSetEOFInternal (mInvalid=true, mFileSize=aEOF)'))
        if s.alt_data_ctx:
            for new_size in [0, 8, 40]:
                if new_size <= s.H_cached:
                    out.append((f'truncate_altdata_to_{new_size}', replace(s, H_cached=new_size,
                                F_phys=new_size, invalid=True),
                                SRC['TruncateSeekSetEOFInternal'],
                                'alt-data CacheFile::Truncate -> TruncateSeekSetEOFInternal'))

    # External truncation changes physical file only; no CacheFileIOManager writer touches mFileSize.
    if s.phase == 'init' and s.F_phys == s.H_cached and s.H_cached > HEADER_MIN:
        out.append(('env_external_truncate_file_only', replace(s, F_phys=8),
                    SRC['Env_external_truncation'],
                    'external truncation changes F_phys on disk only; H_cached unchanged'))

    # HYPOTHETICAL sensitivity hook: shrink of mHandle->FileSize() AFTER PR_Read succeeded but
    # BEFORE OnDataRead reads size. Source-faithful runs MUST keep this False (the inline
    # ReadEvent::InlineRun makes this window nonexistent in 162.0.2). Used only to show the
    # conditional guard effect IF such an interleaving existed (validator rejects as SOURCE_IMPOSSIBLE_TRANSITION).
    if allow_hypothetical_shrink and s.phase == 'read_dispatched' and s.B > 0 and not s.invalid and not s.doomed and s.fd_open:
        for new_size in [0, 8]:
            if new_size < s.B:
                if mode == 'fixed':
                    ns = replace(s, phase='cb_done', H_cached=new_size, read_result='ok', bytes_read=s.B,
                                 metadata_state='empty', listener_status='ok', parser_ran=False,
                                 guard_triggered=True, invalid=True)
                    label = 'ondataread_fixed_shrink_guard'
                else:
                    ns = replace(s, phase='cb_done', H_cached=new_size, read_result='ok', bytes_read=s.B,
                                 metadata_state='parsed', listener_status='ok', parser_ran=True,
                                 guard_triggered=False, parsed_with_size_inconsistency=True)
                    label = 'ondataread_old_shrink_no_guard_parse'
                out.append((f'HYPOTHETICAL_post_read_shrink_{new_size}_{label}', ns,
                            'HYPOTHETICAL-UNSOURCED: no 162.0.2 window between PR_Read and inline OnDataRead',
                            'sensitivity only: assumes absent post-PR_Read mFileSize shrink interleaving'))

    return out


def read_event_inline(s: State, mode: str) -> List[Tuple[str, State, str, str]]:
    # Source: ReadEvent::InlineRun calls ReadInternal and immediately cb->OnDataRead(mHandle,mBuf,rv).
    base = SRC['ReadEvent_InlineRun'] + ';' + SRC['ReadInternal']

    # Doom already ran first: mFD closed, file moved -> OpenNSPRHandle fails -> rv failure -> OnDataRead fail path.
    if not s.fd_open:
        return [('read_event_inline_fd_closed_fail', replace(s, phase='cb_done', read_result='fail',
                 bytes_read=0, metadata_state='empty', listener_status='ok', parser_ran=False,
                 guard_triggered=False, invalid=True),
                 base + ';' + SRC['OnDataRead_fixed'],
                 'mFD closed by doom before read -> PR_Read/open fails -> NS_FAILED(aResult) => InitEmptyMetadata + notify NS_OK, no parse')]

    # MOZ_ASSERT(aOffset + aCount <= mFileSize) / bounds check.
    if s.B > 0 and (s.O + s.B > s.H_cached or s.O + s.B > s.F_phys):
        return [('read_event_inline_short_or_bounds_fail', replace(s, phase='cb_done', read_result='fail',
                 bytes_read=0, metadata_state='empty', listener_status='ok', parser_ran=False,
                 guard_triggered=False, invalid=True),
                 base + ';' + SRC['OnDataRead_fixed'],
                 'PR_Read returns bytesRead != aCount (short read / bounds fail) -> NS_ERROR_FAILURE -> InitEmptyMetadata + NS_OK, no parse')]

    # Success: PR_Read returned B bytes; inline OnDataRead with size=s.H_cached (MOZ_ASSERT(size != -1)).
    size_inconsistent = (s.B > 0 and (s.H_cached < 0 or s.H_cached < s.B))
    invalidated = (s.invalid or s.doomed)
    if mode == 'fixed':
        if size_inconsistent:
            return [('ondataread_fixed_shrink_guard', replace(s, phase='cb_done', read_result='ok',
                     bytes_read=s.B, metadata_state='empty', listener_status='ok', parser_ran=False,
                     guard_triggered=True, invalid=True),
                     SRC['OnDataRead_fixed'] + ';' + SRC['MOZ_ASSERT_size_ne_minus1'],
                     'source-observed 162.0.2: size < mBufSize => InitEmptyMetadata + NS_OK, no parse')]
        return [('ondataread_fixed_parse', replace(s, phase='cb_done', read_result='ok',
                 bytes_read=s.B, metadata_state='parsed', listener_status='ok', parser_ran=True,
                 guard_triggered=False, parsed_with_size_inconsistency=False,
                 parsed_after_invalidation=invalidated),
                 SRC['ParseMetadata'],
                 'no shrink and buffer present => parse metadata')]
    else:
        # Counterfactual control (pre-628e0b6a28ac): no shrink guard.
        return [('ondataread_old_parse' if not size_inconsistent else 'ondataread_old_shrink_no_guard_parse',
                 replace(s, phase='cb_done', read_result='ok', bytes_read=s.B,
                         metadata_state='parsed', listener_status='ok', parser_ran=True,
                         guard_triggered=False, parsed_with_size_inconsistency=size_inconsistent,
                         parsed_after_invalidation=invalidated),
                 SRC['OnDataRead_old'],
                 'counterfactual no-shrink-guard control: successful read proceeds to parse (unsafe if size_inconsistent)')]


def on_data_read_transition(s: State, mode: str) -> Tuple[str, State, str, str]:
    return read_event_inline(s, mode)[0]
