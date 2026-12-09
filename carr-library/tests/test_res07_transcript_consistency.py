"""The receipt must not certify mutually inconsistent transcript formats."""
from hashlib import sha256

import pytest
from scripts import supplied_asr_v43_bridge as bridge
from tests.test_res07_worker_metadata import job
from tests.test_res07_bridge_run import job_fixture


@pytest.mark.parametrize('text,segments', [
    ('Привіт world', ['Привіт earth']),
    ('Привіт world', ['world Привіт']),
    ('Привіт world', ['Привіт']),
    ('Привіт world', ['Привіт world extra']),
    ('Привіт world!', ['Привіт world?']),
    ('Привіт World', ['Привіт world']),
    ('Привіт world', ['Привiт world']),
    ('', ['invented']),
    ('invented', []),
    ('first second', ['first', 'different']),
])
def test_conflicting_worker_text_is_rejected(job, text, segments):
    job.meta['text'] = text
    job.meta['segments'] = [dict(start=0, end=1, text=s) for s in segments]
    with pytest.raises(ValueError, match='ordered segments'):
        job.run()


@pytest.mark.parametrize('text,segments', [
    ('Привіт world', ['Привіт', 'world']),
    ('\tПривіт\nworld\u00a0!', [' Привіт ', '\r\nworld !']),
    ('   ', []),
    ('', ['', ' \t']),
    ('Їжак і п’ять. Hello!', ['Їжак і п’ять.', 'Hello!']),
])
def test_only_whitespace_and_segment_boundaries_may_differ(job, text, segments):
    job.meta['text'] = text
    job.meta['segments'] = [dict(start=0, end=1, text=s) for s in segments]
    assert job.target in job.run()


def test_inconsistent_four_formats_cannot_publish_completion(job_fixture, monkeypatch):
    root, worker, _ = job_fixture
    text = worker.read_text(encoding='utf-8')
    changed = text.replace('text=text, segments=segments', 'text=text + " changed", segments=segments')
    changed = changed.replace("('txt', text + '\\n')", "('txt', meta['text'] + '\\n')")
    assert changed != text and "('txt', meta['text']" in changed
    worker.write_text(changed, encoding='utf-8')
    monkeypatch.setattr(bridge, 'PREPARED_SHA256', sha256(worker.read_bytes()).hexdigest())
    with pytest.raises(ValueError, match='ordered segments'):
        bridge.run(root)
    assert not (root / 'logs/completion-v1.json').exists()
    assert not list((root / 'results').iterdir())


def test_cancellation_inside_long_segment_text():
    text = 'word ' * 5000
    calls = 0

    def stop():
        nonlocal calls
        calls += 1
        if calls == 5:
            raise InterruptedError('stop')

    with pytest.raises(InterruptedError, match='stop'):
        bridge.verify_segment_text(text, [{'text': text}], stop)
    assert calls == 5
