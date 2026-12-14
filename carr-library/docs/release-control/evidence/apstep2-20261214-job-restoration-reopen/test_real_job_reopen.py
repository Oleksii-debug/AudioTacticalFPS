"""Synthetic persisted payload through actual run_job methods and real executor."""
from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep

import pytest
from test_res13_job_control_state import frame, setup


def consume(queued):
    deadline = monotonic() + 5
    while not queued and monotonic() < deadline:
        sleep(.005)
    assert queued, 'No terminal callback was delivered'
    queued.pop(0)()


@pytest.mark.parametrize('boundary', ['control', 'menu'])
@pytest.mark.parametrize('outcome', ['success', 'failure'])
def test_worker_save_reopen_without_nested_write(frame, tmp_path, boundary, outcome):
    value, queued, _, _, done, failed = frame
    menus, enabled = setup(value, 15, False)
    path = tmp_path / 'нотатка.txt'
    initial = 'Попередні дані\n'.encode('utf-8')
    saved = 'Збережені нові дані\n'.encode('utf-8')
    unwanted = 'Помилковий вкладений запис\n'.encode('utf-8')
    path.write_bytes(initial)
    attempts, nested_writes = [], []
    primary = OSError('Synthetic service refusal before publication')
    bar = value.menu_bar
    old_enable, old_menu = value.choice.Enable, bar.EnableTop

    def write(payload):
        path.write_bytes(payload)
        return path

    def original():
        if outcome == 'failure':
            raise primary
        return write(saved)

    def nested():
        nested_writes.append(True)
        return write(unwanted)

    def reenter():
        if attempts:
            return
        attempts.append(value.run_job('Nested', nested))

    def control_enable():
        old_enable()
        reenter()

    def menu_enable(index, state):
        old_menu(index, state)
        if state:
            reenter()

    with ThreadPoolExecutor(max_workers=1) as executor:
        value.executor = executor
        if boundary == 'control':
            value.choice.Enable = control_enable
        else:
            bar.EnableTop = menu_enable
        value.run_job('Save', original, done.append, failed.append)
        consume(queued)
        # Let a wrongly admitted nested operation finish, rather than only
        # detecting the incorrect UI flag. This is the second worker's future.
        if attempts and attempts[0] is not None:
            attempts[0].result(timeout=5)
            consume(queued)
        # Fresh open of bytes on disk, independent of the returned path.
        with path.open('rb') as reopened:
            assert reopened.read() == (saved if outcome == 'success' else initial)
        assert attempts == [None] and not nested_writes
        assert done == ([path] if outcome == 'success' else [])
        assert failed == ([] if outcome == 'success' else [primary])
        assert bar.enabled == dict(zip(menus, enabled))
        assert not value.working and not value.busy
        value.choice.Enable, bar.EnableTop = old_enable, old_menu
        value.run_job('Retry', lambda: write(saved), done.append, failed.append)
        consume(queued)
        with path.open('rb') as reopened:
            assert reopened.read() == saved
        assert done == ([path, path] if outcome == 'success' else [path])
        assert bar.enabled == dict(zip(menus, enabled))
        assert not value.working and not value.busy and value._job_control_state is None
