from __future__ import annotations
from dataclasses import dataclass
from typing import List, Tuple

# F326 source map: audited directly against release-162.0.2 (b9752a64...).
# Corrections vs F324 (falsified in F325):
#   - Removed "IsBufSizeValid" (does not exist in 162.0.2).
#   - Removed "NS_ERROR_UNEXPECTED" shrink notification (162.0.2 returns NS_OK).
#   - Removed "DoomFileInternal_nofd" / "OnFileDoomed_mgr" (-1 writers; do not exist).
#   - ReadEvent::InlineRun calls OnDataRead inline inside the READ event (no pending DoneEvent window).
SRC = {
    "ReadMetadata": "netwerk/cache2/CacheFileMetadata.cpp:206-285 (ReadMetadata: int64_t size = mHandle->FileSize(); MOZ_ASSERT(size != -1);)",
    "Read": "netwerk/cache2/CacheFileIOManager.cpp:2023-2069 (Read -> dispatch ReadEvent at READ/READ_PRIORITY)",
    "ReadEvent_InlineRun": "netwerk/cache2/CacheFileIOManager.cpp:721-800 (InlineRun: ReadInternal then cb->OnDataRead(mHandle,mBuf,rv) inline; OnComplete:786)",
    "ReadInternal": "netwerk/cache2/CacheFileIOManager.cpp:2070-2145 (MOZ_ASSERT(aOffset+aCount<=mFileSize):2105; PR_Read short read != aCount -> NS_ERROR_FAILURE:2113-2116)",
    "OnDataRead_old": "CacheFileMetadata.cpp OnDataRead pre-628e0b6a28ac counterfactual: no size<mBufSize shrink guard",
    "OnDataRead_fixed": "CacheFileMetadata.cpp:773-850 (post-628e0b6a28ac: NS_FAILED => InitEmptyMetadata; size<mBufSize => InitEmptyMetadata + mListener.swap + NS_OK, no parse)",
    "MOZ_ASSERT_size_ne_minus1": "CacheFileMetadata.cpp:214 (ReadMetadata) and :831 (OnDataRead)",
    "InitEmptyMetadata": "CacheFileMetadata.cpp:997 -> CacheFileHandle::SetInvalid() (CacheFileIOManager.h:77)",
    "ParseMetadata": "CacheFileMetadata.cpp NormalizeMetadataBuf/ParseMetadata (requires populated buffer)",
    "OpenFileInternal_size": "CacheFileIOManager.cpp:1825-1967 (mFileSize from PR_GetFileInfo at open/stat)",
    "WriteInternal_invalid": "CacheFileIOManager.cpp:2364 (mInvalid=true; post-ready write path)",
    "TruncateSeekSetEOFInternal": "CacheFileIOManager.cpp:2998,3010 (mInvalid=true then mFileSize=aEOF; post-ready write path)",
    "DoomFile": "CacheFileIOManager.cpp:2465-2487 (dispatch DoomFileEvent at OPEN_PRIORITY)",
    "DoomFileInternal": "CacheFileIOManager.cpp:2489-2590 (mIsDoomed=true; MaybeReleaseNSPRHandleInternal(aHandle,true); GetDoomedFile+MoveToNative; CacheIndex::RemoveEntry; CacheStorageService::CacheFileDoomed; NEVER sets mFileSize=-1 or mInvalid)",
    "MaybeReleaseNSPRHandleInternal": "CacheFileIOManager.cpp:2700-2776 (mFD=nullptr; PR_Close(fd):2768)",
    "CacheIOThread_priorities": "CacheIOThread.h:44-55 (OPEN_PRIORITY=0 < READ_PRIORITY < READ=4 < CLOSE=5)",
    "Env_external_truncation": "environment: external filesystem truncation changes F_phys only; no CacheFileIOManager mFileSize writer runs",
}

HEADER_MIN = 16
K_MIN_METADATA_READ = 1024
K_MAX_METADATA_SIZE = 256 * 1024
K_ALIGN = 4096


@dataclass(frozen=True)
class State:
    H_cached: int
    F_phys: int
    invalid: bool
    doomed: bool
    fd_open: bool
    phase: str  # init, read_dispatched, cb_done
    B: int
    O: int
    read_result: str  # none, ok, fail
    bytes_read: int
    ready: bool
    output_active: bool
    alt_data_ctx: bool
    doom_open_pending: bool
    metadata_state: str  # none, empty, parsed
    listener_status: str  # none, ok, other_error
    parser_ran: bool
    guard_triggered: bool
    parsed_with_size_inconsistency: bool = False
    parsed_after_invalidation: bool = False

    def key(self) -> Tuple:
        return (self.H_cached, self.F_phys, self.invalid, self.doomed, self.fd_open, self.phase,
                self.B, self.O, self.read_result, self.bytes_read, self.ready, self.output_active,
                self.alt_data_ctx, self.doom_open_pending, self.metadata_state, self.listener_status,
                self.parser_ran, self.guard_triggered, self.parsed_with_size_inconsistency,
                self.parsed_after_invalidation)


def is_buf_size_valid(buf_size: int, file_size: int) -> bool:
    return (buf_size <= K_MAX_METADATA_SIZE and buf_size >= HEADER_MIN and file_size >= buf_size)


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
    sizes = [0, 8, HEADER_MIN, 200]
    out = []
    for sz in sizes:
        out.append(State(
            H_cached=sz, F_phys=sz, invalid=False, doomed=False, fd_open=True,
            phase='init', B=0, O=0, read_result='none', bytes_read=0,
            ready=False, output_active=False, alt_data_ctx=False, doom_open_pending=False,
            metadata_state='none', listener_status='none', parser_ran=False, guard_triggered=False,
        ))
    return out
