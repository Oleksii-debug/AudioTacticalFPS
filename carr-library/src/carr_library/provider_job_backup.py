"""Typed full-backup component for provider plans, history and retained outputs.

No profiles, vault references, keys or live budget ledger are exported. Saved
root/ledger identities remain historical and are never rebound on restore.
"""
from contextlib import contextmanager, ExitStack
from hashlib import sha256
from pathlib import Path
import re

from .provider_history import (DIRECTORY, HISTORY, MAX_HISTORY_BYTES, MAX_OPERATIONS,
    MAX_RESULT_BYTES, capture_ledger_states, result_names, validate_history)
from .provider_jobs import MAX_JOBS, MAX_PLAN_BYTES, MAX_STATE_BYTES, validate_plan, validate_state
from .security._files import BusyError, directory, file_info, locked, read_bytes, snapshot_reader

MAX_FILES = MAX_JOBS * 2 + MAX_OPERATIONS * 2 + 1
MAX_SNAPSHOT_BYTES = 8 * 1024**3
_PLAN = re.compile(r'([0-9a-f]{32})\.plan\.json')
_STATE = re.compile(r'([0-9a-f]{32})\.state\.json')
_RESULT = re.compile(r'response-[0-9a-f]{64}\.(?:raw|result)')
_TRANSIENT = re.compile(r'\.(?:jobs\.lock|history\.lock|provider-(?:plan|progress|history|result)-[A-Za-z0-9_-]+)')


def is_state_path(value):
    if type(value) is not str or not value.startswith(DIRECTORY + '/'):
        return False
    name = value[len(DIRECTORY) + 1:]
    return bool(name == HISTORY or _PLAN.fullmatch(name) or _STATE.fullmatch(name) or _RESULT.fullmatch(name))


def state_limit(value):
    if not is_state_path(value):
        raise ValueError('Unsupported provider-history backup path.')
    name = value.rsplit('/', 1)[-1]
    if name == HISTORY:
        return MAX_HISTORY_BYTES
    if _PLAN.fullmatch(name):
        return MAX_PLAN_BYTES
    if _STATE.fullmatch(name):
        return MAX_STATE_BYTES
    return MAX_RESULT_BYTES


def allows_empty(value):
    return is_state_path(value) and value.endswith('.result')


def state_paths(root, *, cancelled=lambda: False):
    if cancelled():
        raise InterruptedError('Provider history backup cancelled.')
    folder = Path(root) / DIRECTORY
    try:
        folder.lstat()
    except FileNotFoundError:
        if cancelled():
            raise InterruptedError('Provider history backup cancelled.')
        return ()
    directory(folder)
    paths, size, plans = [], 0, 0
    for count, path in enumerate(folder.iterdir(), 1):
        if cancelled():
            raise InterruptedError('Provider history backup cancelled.')
        if count > MAX_FILES + 128:
            raise ValueError('Provider history exceeds its directory-entry budget.')
        info = file_info(path)
        if cancelled():
            raise InterruptedError('Provider history backup cancelled.')
        if _TRANSIENT.fullmatch(path.name):
            continue
        relative = path.relative_to(root).as_posix()
        if (not is_state_path(relative) or info.st_size > state_limit(relative)
                or not info.st_size and not allows_empty(relative)):
            raise ValueError('Unexpected or oversized provider-history state.')
        paths.append(path)
        size += info.st_size
        plans += bool(_PLAN.fullmatch(path.name))
        if len(paths) > MAX_FILES or size > MAX_SNAPSHOT_BYTES or plans > MAX_JOBS:
            raise ValueError('Provider history exceeds its snapshot budget.')
    if cancelled():
        raise InterruptedError('Provider history backup cancelled.')
    return tuple(sorted(paths))


@contextmanager
def snapshot_guard(root, *, cancelled=lambda: False):
    folder = Path(root) / DIRECTORY
    try:
        folder.lstat()
    except FileNotFoundError:
        yield
        return
    if cancelled():
        raise InterruptedError('Provider history backup cancelled.')
    with ExitStack() as stack:
        try:
            stack.enter_context(locked(directory(folder), '.jobs.lock'))
            stack.enter_context(locked(folder, '.history.lock'))
        except BusyError:
            raise RuntimeError('A provider job or history update is active. Retry the backup when it is idle.') from None
        capture_ledger_states(root, cancelled=cancelled)
        yield


def _check_verification(cancelled, message='Provider plan verification cancelled.'):
    if cancelled():
        raise InterruptedError(message)


def _digest_file(path, *, cancelled):
    def check():
        _check_verification(cancelled, 'Provider result verification cancelled.')
    check()
    before = file_info(path)
    check()
    digest, size = sha256(), 0
    with snapshot_reader(path, before) as stream:
        while True:
            check()
            block = stream.read(1024 * 1024)
            check()
            if not block:
                break
            size += len(block)
            if size > MAX_RESULT_BYTES:
                raise ValueError('Provider result exceeds its byte budget.')
            digest.update(block)
    check()
    return digest.hexdigest(), size


def validate_state_tree(db, root, *, cancelled=lambda: False):
    def check():
        _check_verification(cancelled)

    def checked_read(path, maximum):
        check()
        raw = read_bytes(path, maximum)
        check()
        return raw

    check()
    paths = {path.name: path for path in state_paths(root, cancelled=cancelled)}
    check()
    plans, states = {}, {}
    for name, path in paths.items():
        check()
        match = _PLAN.fullmatch(name)
        if match:
            plans[match[1]] = validate_plan(checked_read(path, MAX_PLAN_BYTES), expected_id=match[1])
            check()
    for name, path in paths.items():
        check()
        match = _STATE.fullmatch(name)
        if match:
            if match[1] not in plans:
                raise ValueError('Provider progress has no matching reviewed plan.')
            states[match[1]] = validate_state(checked_read(path, MAX_STATE_BYTES), plans[match[1]])
            check()
    # A plan published just before a preparation crash may have no state yet.
    # Retain those exact reviewed bytes, without manufacturing approval/state.
    history = (validate_history(checked_read(paths[HISTORY], MAX_HISTORY_BYTES))['operations']
               if HISTORY in paths else [])
    check()
    operations = {row['context']['operation']: row for row in history}
    expected_results = set()
    for row in history:
        check()
        context, receipt = row['context'], row['receipt']
        if context['plan'] is not None:
            plan = plans.get(context['plan'])
            if plan is None or not any(step['operation'] == context['operation']
                                       and step['request_hash'] == context['request_hash'] for step in plan['steps']):
                raise ValueError('Provider history has no matching reviewed plan step.')
        names = result_names(context['operation'])
        expected_results.update(names)
        if receipt is not None:
            for name, prefix in zip(names, ('raw', 'artifact')):
                check()
                if name not in paths:
                    raise ValueError('A retained provider result is missing or differs from its receipt.')
                actual = _digest_file(paths[name], cancelled=cancelled)
                check()
                if actual != (receipt[prefix + '_sha256'], receipt[prefix + '_size']):
                    raise ValueError('A retained provider result is missing or differs from its receipt.')
    for name in paths:
        check()
        if _RESULT.fullmatch(name) and name not in expected_results:
            raise ValueError('A retained provider result has no original review history.')
    for state in states.values():
        check()
        for completed in state['completed']:
            check()
            row = operations.get(completed['operation'])
            if row is None or row['receipt'] is None or any(
                    completed[key] != row['receipt'][key] for key in ('raw_sha256', 'artifact_sha256')):
                raise ValueError('Provider progress differs from its retained completion receipts.')
    check()
