from __future__ import annotations
from dataclasses import dataclass, replace, asdict
from typing import Dict, List, Tuple, Any

# Source map (audited against release-162.0.2 / F321-F323 notes)
SRC = {
    "ReadMetadata": "netwerk/cache2/CacheFileMetadata.cpp:206-292",
    "IsBufSizeValid": "netwerk/cache2/CacheFileMetadata.cpp (fixed): bufSize<=kMaxMetadataSize && bufSize>=headerMin && fileSize>=bufSize",
    "ReadInternal": "netwerk/cache2/CacheFileIOManager.cpp:~2070-2142 (PR_Read on IO thread, posts DoneEvent READ)",
    "ReadEvent_Run": "netwerk/cache2/CacheFileIOManager.cpp:298-340 (DoneEvent -> OnFileRead)",
    "OnFileRead": "netwerk/cache2/CacheFileIOManager.cpp:704-716",
    "OnDataRead_old": "CacheFileMetadata.cpp OnDataRead pre-309ff5d00d5e: no shrink guard (size<mBufSize), failed read path weaker",
    "OnDataRead_fixed": "CacheFileMetadata.cpp:773-930 (post-309ff5d00d5e + 628e0b6a28ac): fail => InitEmptyMetadata; shrink => InitEmptyMetadata + NS_ERROR_UNEXPECTED",
    "ParseMetadata": "CacheFileMetadata.cpp:960+ (NormalizeMetadataBuf/ParseMetadata; requires valid populated buffer)",
    "OpenFileInternal_size": "CacheFileIOManager.cpp:1825-1865 (mFileSize from PR_GetFileInfo at open)",
    "WriteInternal_grow": "CacheFileIOManager.cpp:2168-2245 (grows mFileSize only when larger)",
    "TruncateSeekSetEOFInternal": "CacheFileIOManager.cpp:2332-2425 (sets mInvalid then mFileSize=aEOF)",
    "OnDataWritten_truncate": "CacheFile.cpp:2560-2665 (truncate when output differs; post-ready write path)",
    "CacheFile_Truncate_altdata": "CacheFile.cpp:3508-3555 (alt-data only, requires mReady, asserts output state, calls TruncateSeekSetEOF)",
    "DoomFile": "CacheFileIOManager.cpp:360-395 (dispatch OPEN_PRIORITY DoomFileEvent)",
    "DoomFileInternal_activefd": "CacheFileIOManager.cpp:1128-1215 active-fd branch: dispatch DoomFileHelperEvent(CLOSE), no immediate mFileSize=-1",
    "DoomFileInternal_nofd": "CacheFileIOManager.cpp no-fd special branch: sets mInvalid and mFileSize=-1 at OPEN_PRIORITY",
    "OnFileDoomed_mgr": "CacheFileIOManager.cpp:724-750 (CLOSE helper callback: invalid + mFileSize=-1)",
    "CacheIOThread_priorities": "CacheIOThread.h:44-55 (OPEN_PRIORITY=0 < READ=4 < CLOSE=5)",
    "Env_external_truncation": "environment: external filesystem truncation changes F_phys but does NOT call any mFileSize writer in CacheFileIOManager",
}

HEADER_MIN = 16
K_MIN_METADATA_READ = 1024
K_MAX_METADATA_SIZE = 256 * 1024
K_ALIGN = 4096

@dataclass(frozen=True)
class State:
    # handle/file
    H_cached: int
    F_phys: int
    invalid: bool
    doomed: bool
    # lifecycle
    phase: str  # init, read_dispatched, read_done, cb_done
    B: int
    O: int
    read_result: str  # none, ok, fail
    bytes_read: int
    ready: bool
    output_active: bool
    alt_data_ctx: bool
    no_fd_doom_case: bool
    # pending events
    read_done_event_pending: bool
    doom_open_pending: bool
    doom_close_helper_pending: bool
    # outcomes
    metadata_state: str  # none, empty, parsed
    listener_status: str  # none, ok, error_unexpected, other_error
    parser_ran: bool
    guard_triggered: bool
    parsed_with_size_inconsistency: bool = False
    parsed_after_invalidation: bool = False

    def key(self) -> Tuple:
        return (self.H_cached, self.F_phys, self.invalid, self.doomed, self.phase, self.B, self.O,
                self.read_result, self.bytes_read, self.ready, self.output_active, self.alt_data_ctx,
                self.no_fd_doom_case, self.read_done_event_pending, self.doom_open_pending,
                self.doom_close_helper_pending, self.metadata_state, self.listener_status,
                self.parser_ran, self.guard_triggered, self.parsed_with_size_inconsistency, self.parsed_after_invalidation)


def is_buf_size_valid(buf_size: int, file_size: int) -> bool:
    if buf_size > K_MAX_METADATA_SIZE:
        return False
    if buf_size < HEADER_MIN:
        return False
    if file_size < buf_size:
        return False
    return True


def plan_buf_size(file_size: int) -> Tuple[int, int]:
    if file_size == 0:
        return (0, 0)
    if file_size < K_MIN_METADATA_READ:
        offset = 0
    else:
        offset = file_size - K_MIN_METADATA_READ
        offset = (offset // K_ALIGN) * K_ALIGN
    buf_size = file_size - offset
    return (offset, buf_size)


def initial_states() -> List[State]:
    # Finite representative domain: covers zero, below-header, exact header boundary, normal.
    # H_cached==F_phys initially (opened handle reflects file at open).
    sizes = [0, 8, HEADER_MIN, 200]
    states = []
    for sz in sizes:
        states.append(State(
            H_cached=sz, F_phys=sz, invalid=False, doomed=False,
            phase='init', B=0, O=0, read_result='none', bytes_read=0,
            ready=False, output_active=False, alt_data_ctx=False, no_fd_doom_case=False,
            read_done_event_pending=False, doom_open_pending=False, doom_close_helper_pending=False,
            metadata_state='none', listener_status='none', parser_ran=False, guard_triggered=False,
            parsed_with_size_inconsistency=False, parsed_after_invalidation=False,
        ))
    # special no-fd doom case with normal-sized file
    states.append(State(
        H_cached=200, F_phys=200, invalid=False, doomed=False,
        phase='init', B=0, O=0, read_result='none', bytes_read=0,
        ready=False, output_active=False, alt_data_ctx=False, no_fd_doom_case=True,
        read_done_event_pending=False, doom_open_pending=False, doom_close_helper_pending=False,
        metadata_state='none', listener_status='none', parser_ran=False, guard_triggered=False,
        parsed_with_size_inconsistency=False, parsed_after_invalidation=False,
    ))
    return states
