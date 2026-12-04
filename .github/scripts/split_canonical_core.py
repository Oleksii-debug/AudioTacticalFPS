#!/usr/bin/env python3
"""Split the receiver-admitted original archive into bounded download segments.

This Linux control step never downloads, unpacks, builds or executes the payload.
It reuses the receiver's exact profile and qualified held-file admission. The
first-party handoff and original archive remain unchanged.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import signal
import stat
import sys
import time


HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location('_canonical_core_transport_receiver',
                                             HERE / 'receive_canonical_core.py')
receiver = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(receiver)

PART_BYTES = 400 * 1024 * 1024
MAX_PARTS = 6
TOTAL_SECONDS = 3 * 60
PART_PREFIX = 'canonical-core-artifact.zip.part'
MANIFEST = 'download-parts.json'
require = receiver.require


def _directory_identity(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_uid)


def _owned_work(work):
    require(sys.platform == 'linux', 'The download splitter requires the Linux receiver job.')
    require(os.environ.get('GITHUB_REPOSITORY') == receiver.REPOSITORY,
            'The selected public receiver repository is required.')
    run, attempt = os.environ.get('GITHUB_RUN_ID', ''), os.environ.get('GITHUB_RUN_ATTEMPT', '')
    require(re.fullmatch('[1-9][0-9]*', run) and re.fullmatch('[1-9][0-9]*', attempt),
            'The exact receiver run and attempt are required.')
    parent = Path(os.environ['RUNNER_TEMP']).resolve(strict=True)
    require(work.is_absolute() and work == work.resolve(strict=True)
            and work.parent == parent and work.name == 'resonance-current-core-' + run + '-' + attempt,
            'Use the existing owned directory of this exact receiver attempt.')
    before = work.lstat()
    require(stat.S_ISDIR(before.st_mode) and before.st_uid == os.getuid()
            and stat.S_IMODE(before.st_mode) & 0o077 == 0,
            'The receiver work directory must remain private and owned.')
    return before


def _admit_receipt(report, selected):
    expected = selected['artifact']
    require(report.get('schema') == 'resonance.canonical-core-receiver/1'
            and report.get('status') == 'EXACT_CURRENT_CORE_TRANSFER_VERIFIED'
            and report.get('phase') == 'complete'
            and type(report.get('process_exit')) is int and report['process_exit'] == 0,
            'The existing receiver did not complete successfully.')
    require(report.get('source_commit') == receiver.SOURCE == selected['source_commit']
            and report.get('source_tree') == receiver.TREE == selected['source_tree']
            and report.get('product_tree') == receiver.PRODUCT_TREE == selected['product_tree']
            and report.get('producer_run_id') == receiver.PRODUCER_RUN == selected['producer']['run_id']
            and report.get('core_manifest_sha256') == selected['core_manifest_sha256']
            and report.get('artifact') == expected
            and report.get('reused_source_blobs') == receiver.REUSED,
            'The receiver receipt differs from the exact selected source, CORE or artifact pins.')
    download = report.get('download')
    require(type(download) is dict and set(download) == {'bytes', 'sha256'}
            and type(download['bytes']) is int
            and download == {'bytes': expected['bytes'], 'sha256': expected['sha256']},
            'The original receiver download is not the selected complete artifact.')
    control = os.environ.get('GITHUB_SHA', '')
    require(re.fullmatch('[0-9a-f]{40}', control)
            and report.get('receiver_control_commit') == control,
            'The receipt belongs to a different receiver control commit.')
    gates = report.get('current_execution_gates')
    require(type(gates) is dict and set(gates) == {'producer', 'completion'},
            'Both original current-source execution gates are required.')
    for role, gate in gates.items():
        chosen = selected[role]
        require(type(gate) is dict and gate.get('status') == 'PASS'
                and gate.get('run_status') == 'completed' and gate.get('conclusion') == 'success'
                and type(gate.get('run_id')) is int and gate['run_id'] == chosen['run_id']
                and type(gate.get('run_attempt')) is int and gate['run_attempt'] == chosen['run_attempt']
                and gate.get('source_commit') == receiver.SOURCE
                and gate.get('workflow_path') == chosen['path']
                and gate.get('workflow_blob') == selected['source_pins'][chosen['path']],
                'A receiver execution gate differs from its admitted exact source/run/attempt.')


def _check_directories(work, work_fd, output_fd):
    require(_directory_identity(work.lstat()) == _directory_identity(os.fstat(work_fd)),
            'The receiver work directory changed while splitting.')
    current = os.stat('transport', dir_fd=work_fd, follow_symlinks=False)
    require(_directory_identity(current) == _directory_identity(os.fstat(output_fd)),
            'The owned transport directory changed while splitting.')


def split(work):
    selected = receiver.profile()  # Unbound M/artifact refuses before any output or transport load.
    _unused_transport, offline = receiver.reused_sources()
    before = _owned_work(work)
    expected = selected['artifact']
    count = (expected['bytes'] + PART_BYTES - 1) // PART_BYTES
    require(1 <= count <= MAX_PARTS, 'The original archive exceeds the fixed six-part transport.')
    deadline = time.monotonic() + TOTAL_SECONDS

    def within_deadline():
        if time.monotonic() >= deadline:
            raise TimeoutError('The bounded original-byte transport deadline expired.')

    work_fd = os.open(work, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    output_fd = None
    try:
        require(_directory_identity(os.fstat(work_fd)) == _directory_identity(before),
                'The receiver directory changed while opening.')
        with contextlib.ExitStack() as held:
            report_stream, report_size = held.enter_context(
                offline.held_file(work / 'evidence/receiver.json', 8 * receiver.CHUNK))
            raw_report = report_stream.read(8 * receiver.CHUNK + 1)
            require(len(raw_report) == report_size, 'The receiver receipt changed size.')
            _admit_receipt(receiver.decode(raw_report), selected)
            source, size = held.enter_context(
                offline.held_file(work / 'canonical-core-artifact.zip', receiver.MAX_ARCHIVE))
            require(size == expected['bytes'], 'The admitted original archive size changed.')
            input_stamps = [('canonical-core-artifact.zip', offline.file_stamp(os.fstat(source.fileno()))),
                            ('evidence/receiver.json', offline.file_stamp(os.fstat(report_stream.fileno())))]
            within_deadline()
            # dir_fd and O_EXCL keep all writes inside our newly created directory;
            # pre-existing directories, files and symlinks are never reused or removed.
            os.mkdir('transport', mode=0o700, dir_fd=work_fd)
            output_fd = os.open('transport', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=work_fd)
            _check_directories(work, work_fd, output_fd)
            parts, total, whole = [], 0, hashlib.sha256()
            for index in range(1, count + 1):
                name = PART_PREFIX + str(index)
                target_size = min(PART_BYTES, size - total)
                fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                             0o600, dir_fd=output_fd)
                part_hash, written = hashlib.sha256(), 0
                with os.fdopen(fd, 'wb') as destination:
                    while written < target_size:
                        within_deadline()
                        block = source.read(min(receiver.CHUNK, target_size - written))
                        require(block, 'The admitted original archive was truncated while splitting.')
                        require(destination.write(block) == len(block), 'A transport part write was incomplete.')
                        part_hash.update(block)
                        whole.update(block)
                        written += len(block)
                        total += len(block)
                    destination.flush()
                    os.fsync(destination.fileno())
                parts.append({'name': name, 'bytes': written, 'sha256': part_hash.hexdigest()})
            require(not source.read(1) and total == size and whole.hexdigest() == expected['sha256'],
                    'Original bytes changed while preparing the download parts.')
            # Read back actual stored parts, not just the input buffers, while the
            # qualified original/receipt readers still guard their file identities.
            stamps = []
            for part in parts:
                within_deadline()
                path = work / 'transport' / part['name']
                stream, size = held.enter_context(offline.held_file(path, PART_BYTES))
                value, consumed = hashlib.sha256(), 0
                while block := stream.read(receiver.CHUNK):
                    within_deadline()
                    value.update(block)
                    consumed += len(block)
                require(consumed == size == part['bytes'] and value.hexdigest() == part['sha256'],
                        'A stored transport part differs from the admitted original bytes.')
                stamps.append((part['name'], offline.file_stamp(os.fstat(stream.fileno()))))
            _check_directories(work, work_fd, output_fd)
        # All held-file exit guards must succeed before publishing the success
        # manifest. The original, receipt and first-party handoff are never edited.
        within_deadline()
        _check_directories(work, work_fd, output_fd)
        for name, stamp in stamps:
            require(offline.file_stamp(os.stat(name, dir_fd=output_fd, follow_symlinks=False)) == stamp,
                    'A completed transport part changed before publication.')
        manifest = {
            'schema': 'resonance-original-core-download/1', 'status': 'EXACT_ORIGINAL_BYTES',
            'source_commit': receiver.SOURCE, 'source_tree': receiver.TREE,
            'product_tree': receiver.PRODUCT_TREE, 'producer_run_id': receiver.PRODUCER_RUN,
            'producer_run_attempt': selected['producer']['run_attempt'],
            'core_manifest_sha256': selected['core_manifest_sha256'],
            'receiver_receipt_sha256': receiver.digest(raw_report),
            'original': expected, 'part_limit_bytes': PART_BYTES, 'part_count': count, 'parts': parts,
            'reassembly': 'Concatenate the ordered parts as canonical-core-artifact.zip; verify original bytes and SHA256.',
            'new_build': False, 'installer_executed': False, 'application_execution': 'NOT_RUN',
            'whole_product_readiness': 'NOT_ESTABLISHED_BY_CORE_ARTIFACT_VERIFICATION',
        }
        raw = (json.dumps(manifest, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False) + '\n').encode()
        pending = '.download-parts.pending'
        fd = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=output_fd)
        with os.fdopen(fd, 'wb') as destination:
            require(destination.write(raw) == len(raw), 'Transport manifest write was incomplete.')
            destination.flush()
            os.fsync(destination.fileno())
        # A flush is still an external filesystem boundary: recheck the original,
        # receipt, stored segments and the complete pending manifest afterwards.
        with offline.held_file(work / 'transport' / pending, 64 * 1024) as (stream, size):
            require(size == len(raw) and stream.read(64 * 1024 + 1) == raw,
                    'The prepared transport manifest changed before publication.')
            pending_stamp = offline.file_stamp(os.fstat(stream.fileno()))
        within_deadline()
        _check_directories(work, work_fd, output_fd)
        for name, stamp in input_stamps:
            require(offline.file_stamp(os.stat(name, dir_fd=work_fd, follow_symlinks=False)) == stamp,
                    'The receiver input changed before transport publication.')
        for name, stamp in stamps + [(pending, pending_stamp)]:
            require(offline.file_stamp(os.stat(name, dir_fd=output_fd, follow_symlinks=False)) == stamp,
                    'A prepared transport file changed before publication.')
        # Publish without replacing a foreign manifest. Keep the owned pending
        # record as evidence; there is no fallible cleanup after this commit point.
        os.link(pending, MANIFEST, src_dir_fd=output_fd, dst_dir_fd=output_fd, follow_symlinks=False)
        return manifest
    finally:
        if output_fd is not None:
            os.close(output_fd)
        os.close(work_fd)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work', type=Path, required=True)
    args = parser.parse_args(argv)
    require(sys.platform == 'linux' and sys.version_info[:2] == (3, 11)
            and sys.flags.isolated and sys.dont_write_bytecode,
            'Use isolated Linux CPython 3.11 for the bounded read-only transport.')

    def timeout(_signal, _frame):
        raise TimeoutError('The bounded original-byte transport deadline expired.')

    previous = signal.signal(signal.SIGALRM, timeout)
    signal.alarm(TOTAL_SECONDS)
    try:
        print(json.dumps(split(args.work), sort_keys=True), flush=True)
        return 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(json.dumps({'status': 'REFUSED', 'error_type': type(error).__name__,
                          'error': str(error)[:1000]}, sort_keys=True), file=sys.stderr)
        return 124 if isinstance(error, TimeoutError) else 2
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


if __name__ == '__main__':
    raise SystemExit(main())
