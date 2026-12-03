"""Durable bounded phase observations for the owned native inference worker.

A phase record is diagnostic evidence only. Entered/returned calls never grant
runtime or PCM admission; the parent still requires the complete native result.
"""
from __future__ import annotations

from hashlib import sha256
import json
import math
import os
from pathlib import Path
import time

from prepare_res02_omnivoice_cpu import plain, unique

MAX_BYTES = 65536
MAX_RECORDS = 64
PHASES = frozenset((
    'worker', 'input-admission', 'native-abi', 'native-library-load',
    'native-languages', 'model-initialization', 'reference-extraction',
    'synthesis', 'free-audio', 'free-reference', 'free-context',
    'input-readback', 'output-publication',
))
STATES = frozenset(('ENTER', 'RETURN', 'ERROR'))


def require(value, message):
    if not value:
        raise ValueError(message)


def retain(first, error):
    if first is None:
        return error
    try:
        first.add_note('Phase observation cleanup also failed: ' + repr(error))
    except BaseException:
        pass
    return first


class PhaseJournal:
    """Flush each actual phase boundary before the following native operation."""
    def __init__(self, path, *, clock=time.monotonic):
        self.path = Path(path)
        require(self.path.is_absolute() and self.path.parent == plain(self.path.parent, directory=True),
                'Phase evidence requires a new absolute owned output path.')
        require(not os.path.lexists(self.path), 'Do not replace existing phase evidence.')
        self.clock, self.started, self.stream = clock, clock(), None
        require(type(self.started) in (int, float) and math.isfinite(self.started),
                'Use a finite phase clock.')
        self.count, self.bytes = 0, 0

    def __enter__(self):
        self.stream = self.path.open('xb')
        return self

    def record(self, phase, state):
        require(self.stream is not None and not self.stream.closed, 'Phase journal is not open.')
        require(phase in PHASES and state in STATES, 'Unknown native phase boundary.')
        elapsed = self.clock() - self.started
        require(type(elapsed) in (int, float) and 0 <= elapsed <= 86400 and math.isfinite(elapsed),
                'Invalid phase elapsed time.')
        row = dict(schema=1, sequence=self.count + 1, pid=os.getpid(),
                   phase=phase, state=state, elapsed_seconds=elapsed)
        raw = (json.dumps(row, ensure_ascii=True, sort_keys=True, allow_nan=False) + '\n').encode('ascii')
        require(self.count < MAX_RECORDS and self.bytes + len(raw) <= MAX_BYTES,
                'Native phase evidence exceeds its finite bound.')
        require(self.stream.write(raw) == len(raw), 'Native phase record was only partially written.')
        self.stream.flush()
        os.fsync(self.stream.fileno())
        self.count += 1
        self.bytes += len(raw)

    def __exit__(self, kind, error, trace):
        first = error
        try:
            self.stream.close()
        except BaseException as later:
            first = retain(first, later)
        if error is None and first is not None:
            raise first
        return False


def observe(path):
    """Read exact bytes only after the parent's owned-family call has settled."""
    path = Path(path)
    if not os.path.lexists(path):
        return dict(status='NOT_CREATED', path=path.name, completed=False, records=[])
    path = plain(path)
    before = path.stat()
    require(0 <= before.st_size <= MAX_BYTES, 'Native phase evidence exceeds its byte bound.')
    primary, stream, raw = None, path.open('rb'), None
    try:
        opened = os.fstat(stream.fileno())
        require(os.path.samestat(before, opened), 'Phase evidence changed before opening.')
        raw = stream.read(MAX_BYTES + 1)
        after = os.fstat(stream.fileno())
        final = path.stat()
        require(len(raw) == before.st_size and
                (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) ==
                (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns) ==
                (final.st_dev, final.st_ino, final.st_size, final.st_mtime_ns, final.st_ctime_ns),
                'Phase evidence changed during observation.')
    except BaseException as error:
        primary = error
    finally:
        try:
            stream.close()
        except BaseException as error:
            primary = retain(primary, error)
    if primary is not None:
        raise primary
    pieces = raw.splitlines(keepends=True)
    tail = pieces.pop() if pieces and not pieces[-1].endswith(b'\n') else b''
    require(len(pieces) <= MAX_RECORDS, 'Native phase record count exceeds its bound.')
    rows, pending, seen, last, pid = [], [], set(), -1, None
    for index, piece in enumerate(pieces, 1):
        row = json.loads(piece.decode('ascii'), object_pairs_hook=unique)
        require(type(row) is dict and set(row) ==
                {'schema', 'sequence', 'pid', 'phase', 'state', 'elapsed_seconds'}
                and type(row['schema']) is int and row['schema'] == 1
                and type(row['sequence']) is int and row['sequence'] == index
                and type(row['pid']) is int and 0 < row['pid'] < 2**32
                and type(row['phase']) is str and row['phase'] in PHASES
                and type(row['state']) is str and row['state'] in STATES,
                'Invalid native phase record.')
        elapsed = row['elapsed_seconds']
        require(type(elapsed) in (int, float) and last <= elapsed <= 86400 and math.isfinite(elapsed),
                'Native phase elapsed time moved backwards.')
        if pid is None:
            pid = row['pid']
        require(row['pid'] == pid, 'Native phase process identity changed.')
        phase, state = row['phase'], row['state']
        if state == 'ENTER':
            require(phase not in seen, 'A native phase was entered twice.')
            pending.append(phase)
            seen.add(phase)
        else:
            require(phase in pending, 'A native phase returned without its entry.')
            pending.remove(phase)
        rows.append(row)
        last = elapsed
    completed = bool(rows and not tail and not pending and rows[0]['phase'] == 'worker'
                     and rows[0]['state'] == 'ENTER' and rows[-1]['phase'] == 'worker'
                     and rows[-1]['state'] == 'RETURN'
                     and not any(row['state'] == 'ERROR' for row in rows))
    return dict(status='COMPLETE' if completed else 'INCOMPLETE', path=path.name,
                bytes=len(raw), sha256=sha256(raw).hexdigest(), completed=completed,
                pid=pid, records=rows, entered_without_return=pending,
                incomplete_tail_bytes=len(tail),
                incomplete_tail_sha256=sha256(tail).hexdigest() if tail else None,
                scope='ACTUAL_WORKER_PHASE_BOUNDARIES_ONLY; NOT_RUNTIME_OR_PCM_ADMISSION')
