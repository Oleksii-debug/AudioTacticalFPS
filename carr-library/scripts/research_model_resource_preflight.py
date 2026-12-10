"""Fixed, zero-inference host and original LFS-pointer gate for one resource.

No weights, native runtime, process settings, or application installation are
changed here. The workflow retains its existing acquisition and model bounds.
"""
from __future__ import annotations

import argparse
import ctypes
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import time
import urllib.request


ROOT = Path(__file__).resolve().parents[1]
MODEL = 'qwen3-30b-a3b-instruct-2507-iq3_xxs'
REPOSITORY = 'bartowski/Qwen_Qwen3-30B-A3B-Instruct-2507-GGUF'
REVISION = 'a6bad56889e1d450f4d60417f2eb664a3388ed07'
FILENAME = 'Qwen_Qwen3-30B-A3B-Instruct-2507-IQ3_XXS.gguf'
WEIGHT_BYTES = 12216983552
WEIGHT_SHA256 = '292daa2b66aec59d075532d0bcf05010bf4a3b012a4216c28dc021b73d1e9ab4'
POINTER_URL = 'https://huggingface.co/' + REPOSITORY + '/raw/' + REVISION + '/' + FILENAME
POINTER = ('version https://git-lfs.github.com/spec/v1\n'
           'oid sha256:' + WEIGHT_SHA256 + '\nsize ' + str(WEIGHT_BYTES) + '\n').encode('ascii')
KV_BYTES = 402653184
WORKSPACE_BYTES = 2 * 1024**3
MEMORY_REQUIRED = WEIGHT_BYTES + KV_BYTES + WORKSPACE_BYTES
DISK_MARGIN = 1024**3
RUNTIME_ARCHIVE_BYTES = {'linux': 13113111, 'win32': 14374025}
RESOURCE = dict(model=MODEL, repository=REPOSITORY, revision=REVISION,
    filename=FILENAME, bytes=WEIGHT_BYTES, sha256=WEIGHT_SHA256,
    pointer_url=POINTER_URL, pointer_sha256=sha256(POINTER).hexdigest())
POLICY = dict(schema='res11-fixed-research-resource-fit-policy/1',
    resource=RESOURCE, kv_bytes=KV_BYTES, workspace_reserve_bytes=WORKSPACE_BYTES,
    required_available_memory_bytes=MEMORY_REQUIRED,
    disk_auxiliary_reserve_bytes=DISK_MARGIN,
    runtime_archive_bytes=RUNTIME_ARCHIVE_BYTES,
    linux_commit_hard_gate='overcommit_memory == 2',
    cgroup='all_visible_v2_ancestors; unavailable_is_failure',
    windows_memory='GlobalMemoryStatusEx: ullAvailPhys and ullAvailPageFile',
    metadata_maximum_bytes=2048, metadata_requests=1, retries=0,
    host_settings_changed=False, inference_calls=0)
SCHEMA = 'res11-fixed-research-resource-fit/1'


class PreflightError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise PreflightError(message)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      indent=2, allow_nan=False) + '\n'


def read_bytes(path, maximum=65536):
    with Path(path).open('rb') as stream:
        raw = stream.read(maximum + 1)
    require(0 < len(raw) <= maximum, 'A resource counter is empty or exceeds its bound.')
    return raw


def read_text(path):
    return read_bytes(path).decode('ascii', errors='strict')


def integer(value):
    require(type(value) is str and re.fullmatch(r'[0-9]+\n?', value) is not None,
            'A required resource counter is not a nonnegative integer.')
    return int(value.strip())


def parse_meminfo(raw):
    values = {}
    for line in raw.splitlines():
        if ':' not in line:
            continue
        name, value = line.split(':', 1)
        if name in ('MemAvailable', 'MemTotal', 'CommitLimit', 'Committed_AS'):
            require(name not in values and re.fullmatch(r'\s*[0-9]+ kB', value) is not None,
                    'A required memory counter is duplicated or has unknown units.')
            values[name] = int(value.split()[0]) * 1024
    require(set(values) == {'MemAvailable', 'MemTotal', 'CommitLimit', 'Committed_AS'},
            'A required physical or commit memory counter is unavailable.')
    require(values['MemTotal'] > 0 and values['MemAvailable'] <= values['MemTotal'],
            'Physical memory counters are inconsistent.')
    return values


def mount_field(value):
    require(re.search(r'\\(?!040|011|012|134)', value) is None,
            'Unknown cgroup mount escape.')
    return re.sub(r'\\(040|011|012|134)', lambda m: chr(int(m[1], 8)), value)


def cgroup_paths(membership_raw, mountinfo_raw):
    memberships = [line[3:] for line in membership_raw.splitlines() if line.startswith('0::')]
    require(len(memberships) == 1, 'The unified cgroup membership is unavailable or ambiguous.')
    group = PurePosixPath(memberships[0])
    require(group.is_absolute() and '..' not in group.parts
            and str(group) == memberships[0], 'The cgroup membership path is invalid.')
    mounts = []
    for line in mountinfo_raw.splitlines():
        before, separator, after = line.partition(' - ')
        if separator and after.split()[0] == 'cgroup2':
            fields = before.split()
            require(len(fields) >= 6, 'The cgroup mount record is incomplete.')
            mounts.append((mount_field(fields[3]), mount_field(fields[4])))
    require(len(mounts) == 1 and mounts[0][0] == '/',
            'The complete visible cgroup hierarchy is unavailable.')
    root = PurePosixPath(mounts[0][1])
    require(root.is_absolute() and '..' not in root.parts, 'The cgroup mount path is invalid.')
    current = root.joinpath(*group.parts[1:])
    paths = []
    for _ in range(65):
        paths.append(str(current))
        if current == root:
            return paths
        current = current.parent
    raise PreflightError('The cgroup hierarchy exceeds its finite inspection bound.')


def cgroup_snapshot(reader=read_text):
    membership_raw = reader('/proc/self/cgroup')
    mountinfo_raw = reader('/proc/self/mountinfo')
    paths = cgroup_paths(membership_raw, mountinfo_raw)
    root = paths[-1]
    controllers_raw = reader(root + '/cgroup.controllers')
    require('memory' in controllers_raw.split(), 'The root memory controller is unavailable.')
    entries = []
    for current in paths:
        values = {}
        for name in ('memory.max', 'memory.current'):
            try:
                values[name] = reader(current + '/' + name)
            except FileNotFoundError:
                values[name] = None
        # The kernel deliberately has no memory controller files at its global
        # root. Both absent, the complete "/" mount, and an available memory
        # controller distinguish that case from a missing child observation.
        if values['memory.max'] is None or values['memory.current'] is None:
            require(current == root and all(value is None for value in values.values()),
                    'A cgroup memory limit or usage counter is unavailable.')
            entries.append(dict(path=current, kind='GLOBAL_ROOT_WITHOUT_MEMORY_FILES',
                                maximum_raw=None, current_raw=None))
        else:
            entries.append(dict(path=current, kind='OBSERVED',
                maximum_raw=values['memory.max'], current_raw=values['memory.current']))
    return dict(version=2, membership_raw=membership_raw, mountinfo_raw=mountinfo_raw,
                controllers_raw=controllers_raw, root=root, entries=entries)


def cgroup_remaining(snapshot):
    require(type(snapshot) is dict and snapshot.get('version') == 2,
            'Only an observed unified cgroup hierarchy is supported.')
    require('memory' in snapshot.get('controllers_raw', '').split(),
            'The cgroup memory controller is not established.')
    paths = cgroup_paths(snapshot['membership_raw'], snapshot['mountinfo_raw'])
    entries = snapshot.get('entries')
    require(type(entries) is list and 1 <= len(entries) <= 65
            and snapshot.get('root') == paths[-1]
            and [row['path'] for row in entries] == paths,
            'The cgroup ancestor chain is incomplete.')
    available = []
    for index, row in enumerate(entries):
        if row.get('kind') == 'GLOBAL_ROOT_WITHOUT_MEMORY_FILES':
            require(index == len(entries) - 1 and row.get('maximum_raw') is None
                    and row.get('current_raw') is None,
                    'An unavailable child counter cannot mean unlimited memory.')
        else:
            require(row.get('kind') == 'OBSERVED', 'Unknown cgroup counter state.')
            used = integer(row['current_raw'])
            maximum_raw = row['maximum_raw']
            if maximum_raw in ('max', 'max\n'):
                continue
            maximum = integer(maximum_raw)
            available.append(maximum - used)
    return dict(state='FINITE' if available else 'KNOWN_UNLIMITED',
                remaining_bytes=min(available) if available else None)


def windows_snapshot():
    class MemoryStatus(ctypes.Structure):
        _fields_ = [('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong)] + [
            (name, ctypes.c_ulonglong) for name in ('ullTotalPhys', 'ullAvailPhys',
            'ullTotalPageFile', 'ullAvailPageFile', 'ullTotalVirtual',
            'ullAvailVirtual', 'ullAvailExtendedVirtual')]
    status = MemoryStatus()
    status.dwLength = ctypes.sizeof(status)
    function = ctypes.WinDLL('kernel32', use_last_error=True).GlobalMemoryStatusEx
    function.argtypes = [ctypes.POINTER(MemoryStatus)]
    function.restype = ctypes.c_int
    require(function(ctypes.byref(status)) != 0, 'GlobalMemoryStatusEx did not return memory counters.')
    return {name: int(getattr(status, name)) for name, _ in MemoryStatus._fields_}


def host_snapshot(destination):
    platform = sys.platform
    require(platform in RUNTIME_ARCHIVE_BYTES, 'This resource gate supports Linux or Windows only.')
    disk = shutil.disk_usage(destination)
    result = dict(platform=platform, observed_at=datetime.now(timezone.utc).isoformat(),
                  disk=dict(path=str(Path(destination).resolve()), free_bytes=disk.free,
                            total_bytes=disk.total, used_bytes=disk.used))
    if platform == 'linux':
        result.update(meminfo_raw=read_text('/proc/meminfo'),
            overcommit_memory_raw=read_text('/proc/sys/vm/overcommit_memory'),
            cgroup=cgroup_snapshot())
    else:
        result['memory_status_ex'] = windows_snapshot()
    return result


def assess_host(snapshot, *, acquired=False):
    require(type(acquired) is bool, 'Unknown resource acquisition phase.')
    platform = snapshot['platform']
    require(platform in RUNTIME_ARCHIVE_BYTES, 'Unsupported host platform.')
    disk = snapshot['disk']
    require(all(type(disk.get(key)) is int and disk[key] >= 0
                for key in ('free_bytes', 'total_bytes', 'used_bytes'))
            and disk['total_bytes'] > 0 and disk['free_bytes'] + disk['used_bytes'] <= disk['total_bytes'],
            'Available disk counters are missing or invalid.')
    required_disk = DISK_MARGIN + (0 if acquired else WEIGHT_BYTES + RUNTIME_ARCHIVE_BYTES[platform])
    if platform == 'linux':
        memory = parse_meminfo(snapshot['meminfo_raw'])
        mode = integer(snapshot['overcommit_memory_raw'])
        require(mode in (0, 1, 2), 'Linux overcommit mode is unknown.')
        physical = memory['MemAvailable']
        commit = memory['CommitLimit'] - memory['Committed_AS']
        cgroup = cgroup_remaining(snapshot['cgroup'])
        required_commit = mode == 2
    else:
        memory = snapshot['memory_status_ex']
        names = ('ullTotalPhys', 'ullAvailPhys', 'ullTotalPageFile', 'ullAvailPageFile')
        require(all(type(memory.get(name)) is int and memory[name] >= 0 for name in names)
                and memory['ullTotalPhys'] > 0 and memory['ullTotalPageFile'] > 0
                and memory['ullAvailPhys'] <= memory['ullTotalPhys']
                and memory['ullAvailPageFile'] <= memory['ullTotalPageFile'],
                'Available Windows physical or commit counters are invalid.')
        physical, commit = memory['ullAvailPhys'], memory['ullAvailPageFile']
        required_commit, mode = True, None
        cgroup = dict(state='NOT_APPLICABLE_WINDOWS', remaining_bytes=None)
    checks = dict(physical_headroom=physical >= MEMORY_REQUIRED,
        commit_headroom=(not required_commit or commit >= MEMORY_REQUIRED),
        cgroup_headroom=(cgroup['state'] in ('KNOWN_UNLIMITED', 'NOT_APPLICABLE_WINDOWS')
            or cgroup['remaining_bytes'] >= MEMORY_REQUIRED),
        disk_headroom=disk['free_bytes'] >= required_disk)
    return dict(status='PASS' if all(checks.values()) else 'FAIL', checks=checks,
        physical_available_bytes=physical, commit_available_bytes=commit,
        commit_hard_gate=required_commit, overcommit_memory=mode, cgroup=cgroup,
        required_available_memory_bytes=MEMORY_REQUIRED, required_disk_bytes=required_disk)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, stream, code, message, headers, newurl):
        raise PreflightError('The fixed metadata pointer redirected; no alternate target was fetched.')


def fetch_pointer(path):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    request = urllib.request.Request(POINTER_URL, headers={
        'Accept-Encoding': 'identity', 'User-Agent': 'RES11-fixed-resource-metadata/1'})
    deadline = time.monotonic() + 30
    with opener.open(request, timeout=15) as response, Path(path).open('xb') as output:
        require(response.status == 200 and response.geturl() == POINTER_URL,
                'The frozen metadata pointer did not return its original URL.')
        count = 0
        while True:
            require(time.monotonic() < deadline, 'The metadata pointer exceeded its30-second allowance.')
            block = response.read1(min(512, 2049 - count))
            if not block:
                break
            output.write(block)
            output.flush()
            count += len(block)
            require(count <= 2048, 'The metadata body exceeds the pointer-only bound.')
    pointer = read_bytes(path, 2048)
    require(pointer == POINTER, 'The frozen LFS pointer differs from the one selected resource.')
    return pointer


def verify_receipt(value, pointer, *, source, campaign_sha256, cohort, phase):
    require(value.get('schema') == SCHEMA and value.get('status') == 'PASS',
            'The resource preflight did not pass.')
    require(value.get('source_commit') == source and value.get('campaign_sha256') == campaign_sha256
            and value.get('cohort') == cohort and value.get('phase') == phase,
            'The resource preflight belongs to another source, campaign, cohort or phase.')
    require(value.get('policy') == POLICY and value.get('resource') == RESOURCE,
            'The fixed resource-fit policy changed.')
    require(pointer == POINTER and value.get('pointer_sha256') == sha256(pointer).hexdigest()
            and value.get('pointer_bytes') == len(pointer),
            'The retained original LFS pointer changed.')
    require(all(type(value.get(key)) is int for key in
                ('inference_calls', 'weight_downloads', 'metadata_requests', 'retries'))
            and value.get('inference_calls') == 0 and value.get('weight_downloads') == 0
            and value.get('metadata_requests') == (1 if phase == 'before-acquisition' else 0)
            and value.get('retries') == 0 and value.get('host_settings_changed') is False,
            'The resource preflight performed an unapproved action.')
    require(phase in ('before-acquisition', 'before-load'), 'Unknown resource preflight phase.')
    assessed = assess_host(value['host'], acquired=phase == 'before-load')
    require(assessed == value.get('assessment') and assessed['status'] == 'PASS',
            'The original host counters do not pass the fixed fit gate.')
    return assessed


def run(args):
    require(re.fullmatch('[0-9a-f]{40}', args.source_commit) is not None
            and re.fullmatch('[0-9a-f]{64}', args.campaign_sha256) is not None,
            'Resource preflight source or campaign identity is invalid.')
    output, destination = Path(args.output), Path(args.destination)
    require(output.is_dir() and destination.is_dir(), 'Prepared evidence and resource directories are required.')
    name = 'resource-preflight.json' if args.phase == 'before-acquisition' else 'resource-preflight-before-load.json'
    path = output / name
    require(not path.exists(), 'The first resource preflight cannot be replaced.')
    value = dict(schema=SCHEMA, status='STARTED', source_commit=args.source_commit,
        campaign_sha256=args.campaign_sha256, cohort=args.cohort, phase=args.phase,
        policy=POLICY, resource=RESOURCE, inference_calls=0, weight_downloads=0,
        metadata_requests=0, retries=0, host_settings_changed=False)
    with (output / (name + '.started')).open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(canonical(value))
    try:
        source = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, check=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10).stdout.decode('ascii').strip()
        require(source == args.source_commit, 'The checked-out source differs from the preflight identity.')
        value['host'] = host_snapshot(destination)
        value['assessment'] = assess_host(value['host'], acquired=args.phase == 'before-load')
        require(value['assessment']['status'] == 'PASS', 'Available host resources do not fit the fixed candidate.')
        pointer_path = output / 'resource-lfs-pointer.txt'
        if args.phase == 'before-acquisition':
            value['metadata_requests'] = 1
            pointer = fetch_pointer(pointer_path)
        else:
            original = json.loads(read_bytes(output / 'resource-preflight.json').decode('utf-8'))
            pointer = read_bytes(pointer_path, 2048)
            verify_receipt(original, pointer, source=args.source_commit,
                campaign_sha256=args.campaign_sha256, cohort=args.cohort, phase='before-acquisition')
        value.update(status='PASS', pointer_sha256=sha256(pointer).hexdigest(), pointer_bytes=len(pointer))
    except Exception as error:
        value.update(status='FAIL', error_type=type(error).__name__,
                     error=str(error) if isinstance(error, PreflightError) else 'A required observation was unavailable.')
    with path.open('x', encoding='utf-8', newline='\n') as stream:
        stream.write(canonical(value))
    print(canonical(value), end='', flush=True)
    return 0 if value['status'] == 'PASS' else 2


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--campaign-sha256', required=True)
    parser.add_argument('--cohort', required=True, choices=['regression-v' + str(n) for n in range(1, 10)])
    parser.add_argument('--destination', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--phase', choices=['before-acquisition', 'before-load'], required=True)
    return run(parser.parse_args(argv))


if __name__ == '__main__':
    raise SystemExit(main())
