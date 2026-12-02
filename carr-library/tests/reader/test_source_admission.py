"""Reader and batch narration: validate budgets and chapter selection before I/O."""
import math

import pytest

from carr_library.reader import book_source as source


@pytest.mark.parametrize('timeout', [10**400, -(10**400), 10**1000, -(10**1000),
    float('inf'), float('-inf'), float('nan'), True, False, None, '60', 0,
    -.001, .000999, 3600.001, 3601, [], {}], ids=[
    'huge-positive', 'huge-negative', 'larger-positive', 'larger-negative',
    'infinity', 'negative-infinity', 'nan', 'true', 'false', 'none', 'string',
    'zero', 'negative', 'below-min', 'above-max', 'integer-above', 'list', 'dict'])
def test_invalid_budget_rejected_before_io(timeout):
    with pytest.raises(ValueError, match='finite source-reading budget'):
        source.capture_sources(None, [dict(workspace='w', edition='e')], timeout=timeout)


@pytest.mark.parametrize('timeout', [.001, .002, 1, 60.0, 3600, 3600.0])
def test_valid_budget_has_bounded_remaining_time(monkeypatch, timeout):
    monkeypatch.setattr(source, 'monotonic_ns', lambda: 0)
    budget = source._Budget(lambda: False, lambda: None, timeout)
    assert budget.deadline == int(timeout * 1_000_000_000)
    assert math.isclose(budget.remaining(), min(60, timeout), abs_tol=1e-9)


@pytest.mark.parametrize('first,last', [(1, True), (1, 1.0), (2, 2.0),
    (0, None), (-1, None), (0, False), (0, 0), (1, False), (1, 2),
    (1, '1'), (True, None), (1.0, None), (None, None), (2, []), (2, {})])
def test_invalid_chapter_ordinal_rejected_before_capture(monkeypatch, first, last):
    def forbidden(*args, **kwargs):
        pytest.fail('Invalid chapter reached source capture')
    monkeypatch.setattr(source, '_capture', forbidden)
    with pytest.raises(ValueError, match='one exact reading-order ordinal'):
        source.capture_sources(None, [dict(workspace='w', edition='e', kind='chapter',
                                           first=first, last=last)])


@pytest.mark.parametrize('first,last', [(1, None), (1, 1), (2, None), (2, 2), (100, 100)])
def test_valid_chapter_passes_exact_ordinal_and_revalidates(monkeypatch, first, last):
    calls = []
    def capture(library, workspace, edition, **kwargs):
        calls.append(('capture', kwargs['chapter'], kwargs['first'], kwargs['last']))
        return dict(text='Київ. London.', title='Title', source_anchor=dict(workspace=workspace,
            edition=edition, revision='r', positions=[dict(ordinal=kwargs['chapter'])]))
    def revalidate(library, captured, budget):
        calls.append(('revalidate', captured['source_anchor']['positions'][0]['ordinal']))
    monkeypatch.setattr(source, '_capture', capture)
    monkeypatch.setattr(source, '_validate_current', revalidate)
    result, = source.capture_sources(None, [dict(workspace='w', edition='e', kind='chapter',
                                                 first=first, last=last)])
    assert result['text'] == 'Київ. London.'
    assert calls == [('capture', first, None, None), ('revalidate', first)]


@pytest.mark.parametrize('stage', ['before-guard', 'after-guard', 'deadline-before', 'deadline-after'])
def test_budget_checks_cancel_and_deadline_on_both_sides_of_guard(monkeypatch, stage):
    clock, cancelled, calls = [0], [stage == 'before-guard'], []
    monkeypatch.setattr(source, 'monotonic_ns', lambda: clock[0])
    def guard():
        calls.append('guard')
        if stage == 'after-guard':
            cancelled[0] = True
        if stage == 'deadline-after':
            clock[0] = 1_000_000
    budget = source._Budget(lambda: cancelled[0], guard, .001)
    if stage == 'deadline-before':
        clock[0] = 1_000_000
    with pytest.raises(InterruptedError if 'guard' in stage else TimeoutError):
        budget.check()
    assert calls == (['guard'] if stage in ('after-guard', 'deadline-after') else [])


@pytest.mark.parametrize('first,last', [(None, 1), (1, None), (True, 1), (1, True), (1.0, 1), (1, 1.0)])
def test_invalid_range_types_remain_rejected_before_capture(monkeypatch, first, last):
    monkeypatch.setattr(source, '_capture', lambda *args, **kwargs: pytest.fail('unexpected capture'))
    with pytest.raises(ValueError, match='explicit first and last ordinals'):
        source.capture_sources(None, [dict(workspace='w', edition='e', kind='range', first=first, last=last)])


def test_cancelled_selection_does_not_capture(monkeypatch):
    monkeypatch.setattr(source, '_capture', lambda *args, **kwargs: pytest.fail('unexpected capture'))
    with pytest.raises(InterruptedError):
        source.capture_sources(None, [dict(workspace='w', edition='e', kind='chapter', first=1)],
                               cancelled=lambda: True)
