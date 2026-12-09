"""Cancellation at the final measured dialogue lookup, independent of source hashing."""
from types import SimpleNamespace

import pytest

from carr_library.audio.publishing import PublicationService


class Rows:
    def __init__(self, count, stop_at=None, duplicate=False):
        self.count = count
        self.stop_at = stop_at
        self.duplicate = duplicate
        self.stopped = False
        self.visited = 0

    def __iter__(self):
        for index in range(self.count):
            if index == self.stop_at:
                self.stopped = True
            self.visited += 1
            yield {'event_id': 'selected' if index == 0 or (
                self.duplicate and index == self.count - 1) else str(index),
                'start_frame': index * 100, 'end_frame': index * 100 + 80}
        if self.stop_at == self.count:
            self.stopped = True


def lookup(rows, line_id='selected'):
    receipt = {'sha256': 'a' * 64}
    info = SimpleNamespace(rate=8000)
    def source(run_key, check, progress):
        return None, {'lines': rows}, {'master.wav': ('master.wav', receipt)}, None, info
    service = SimpleNamespace(expected_plan_sha256='b' * 64, _source=source)
    def check():
        if rows.stopped:
            raise InterruptedError('stop dialogue preparation')
    return PublicationService._reviewed_dialogue_range(service, 'run', line_id, check)


@pytest.mark.parametrize('count', [1, 24, 4096])
@pytest.mark.parametrize('position', ['first', 'middle', 'last', 'exhausted'])
def test_lookup_stops_after_source_review(count, position):
    stop_at = {'first': 0, 'middle': count // 2, 'last': count - 1,
               'exhausted': count}[position]
    rows = Rows(count, stop_at)
    with pytest.raises(InterruptedError, match='stop dialogue preparation'):
        lookup(rows)
    assert rows.visited == min(stop_at + 1, count)


@pytest.mark.parametrize('count', [1, 24, 4096])
def test_uncancelled_exact_measured_range(count):
    rows = Rows(count)
    path, receipt, info, start, end = lookup(rows)
    assert (path, receipt['sha256'], info.rate, start, end) == (
        'master.wav', 'a' * 64, 8000, 0, 80)
    assert rows.visited == count


@pytest.mark.parametrize('count', [2, 24, 4096])
def test_uncancelled_duplicate_or_missing_remains_invalid(count):
    for rows, selected in ((Rows(count, duplicate=True), 'selected'), (Rows(count), 'missing')):
        with pytest.raises(ValueError, match='exact spoken line'):
            lookup(rows, selected)
        assert rows.visited == count
