"""Exact book-part admission and preflight cancellation regression cases."""
from dataclasses import replace
from hashlib import sha256

import pytest

from carr_library.audio import book_plan as module
from carr_library.audio.book_plan import BookPart, BookPlan, SplitOptions, encode
from carr_library.audio.models import Role


@pytest.fixture
def source(monkeypatch):
    value = {'text': 'АБВГ', 'title': 'Книга', 'warnings': [],
             'source_anchor': {'positions': []}, 'source_metadata': {}, 'source_topic': None}
    # Source authenticity is tested separately by the existing library tests.
    monkeypatch.setattr(module, 'source_context', lambda *args: True)
    monkeypatch.setattr(module, 'capture_source', lambda *args, **kwargs: value)
    return value


@pytest.fixture
def plan(source):
    return BookPlan('a' * 32, encode(source).decode('utf-8'), SplitOptions(mode='characters', characters=2),
                    Role('Narrator', voice='fixture:uk', language='uk'),
                    (BookPart(0, 2, 'First'), BookPart(2, 4, 'Second')))


@pytest.mark.parametrize('rate', [8000.0, 16000.0, 22050.0, 24000.0, 44100.0, 48000.0, 96000.0])
def test_exact_sample_rate_type(plan, rate):
    with pytest.raises(ValueError, match='sample rate'):
        replace(plan, sample_rate=rate)


@pytest.mark.parametrize('rate', [8000, 16000, 22050, 24000, 44100, 48000, 96000])
def test_supported_integer_rate(plan, rate):
    assert replace(plan, sample_rate=rate).sample_rate == rate


@pytest.mark.parametrize('index', [0, -1, -2, True, False, 1.0, 3, '1', None])
def test_provenance_rejects_noncanonical_part_index(plan, index):
    with pytest.raises(ValueError, match='part'):
        plan.provenance(index)


@pytest.mark.parametrize('index', [1, 2])
def test_provenance_matches_exact_reference(plan, index):
    provenance = plan.provenance(index)
    reference = plan.reference(index)
    part = provenance['part']
    assert part == {key: reference[key] for key in ('index', 'start', 'end', 'text_sha256')}
    selected = plan.source['text'][part['start']:part['end']]
    assert part['text_sha256'] == sha256(selected.encode('utf-8')).hexdigest()
    assert provenance['plan_sha256'] == reference['plan_sha256']


@pytest.mark.parametrize('mode', ['document', 'regex'])
@pytest.mark.parametrize('pattern', ['\ud800', 'text\udfff'])
def test_non_utf8_pattern_rejected_at_admission(mode, pattern):
    with pytest.raises(ValueError):
        SplitOptions(mode=mode, pattern=pattern)


@pytest.mark.parametrize('pattern', ['', '[А-Я]+', 'діалог 😀'])
def test_valid_unicode_pattern(pattern):
    assert SplitOptions(pattern=pattern).pattern == pattern


@pytest.mark.parametrize('stop_at', [1, 2, 3, 4, 5])
def test_split_can_stop_during_or_after_label_build(source, stop_at):
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= stop_at
    with pytest.raises(InterruptedError, match='split'):
        module.split_parts(source, SplitOptions(mode='characters', characters=2), cancelled=cancelled)


@pytest.mark.parametrize('stop_after', [1, 2])
def test_preflight_stops_without_returning_review(source, monkeypatch, stop_after):
    calls = []
    def project(self, index):
        calls.append(index)
    monkeypatch.setattr(BookPlan, 'project', project)
    with pytest.raises(InterruptedError, match='stopped'):
        module.capture_plan(None, None, None, options=SplitOptions(mode='characters', characters=2),
                            role=Role('Narrator'), cancelled=lambda: len(calls) >= stop_after)
    assert calls == list(range(1, stop_after + 1))


@pytest.mark.parametrize('revoke_after', [1, 2])
def test_preflight_rechecks_source_guard_before_return(source, monkeypatch, revoke_after):
    calls = []
    def project(self, index):
        calls.append(index)
    def guard():
        if len(calls) >= revoke_after:
            raise ValueError('Source authorization revoked')
    monkeypatch.setattr(BookPlan, 'project', project)
    with pytest.raises(ValueError, match='revoked'):
        module.capture_plan(None, None, None, options=SplitOptions(mode='characters', characters=2),
                            role=Role('Narrator'), guard=guard)
    assert calls == list(range(1, revoke_after + 1))


def test_successful_preflight_checks_every_part_and_preserves_source(source, monkeypatch):
    calls = []
    monkeypatch.setattr(BookPlan, 'project', lambda self, index: calls.append(index))
    plan = module.capture_plan(None, None, None, options=SplitOptions(mode='characters', characters=2),
                               role=Role('Narrator'))
    assert calls == [1, 2]
    assert ''.join(plan.source['text'][p.start:p.end] for p in plan.parts) == source['text']
