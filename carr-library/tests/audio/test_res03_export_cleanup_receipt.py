"""Keep a durable part receipt when resource cleanup raises a control signal."""
from contextlib import contextmanager
from pathlib import Path

import pytest

from carr_library.audio import book_audio, book_export
from tests.audio.test_res03_book_error_receipts import prepare, assert_accepted
from tests.audio.test_book_plans import library


def interrupt_cleanup(monkeypatch, job_id, failure):
    original = book_audio.export_part

    def export(plan, index, *args, **kwargs):
        broker = kwargs['broker']

        class Proxy:
            @contextmanager
            def reserve(self, request, *, operation_id, **options):
                with broker.reserve(request, operation_id=operation_id, **options) as lease:
                    yield lease
                if operation_id == 'studio-export:' + job_id:
                    raise failure

        return original(plan, index, *args, **{**kwargs, 'broker': Proxy()})

    monkeypatch.setattr(book_audio, 'export_part', export)


@pytest.mark.parametrize('retained', [False, True])
@pytest.mark.parametrize('kind', [KeyboardInterrupt, SystemExit, GeneratorExit])
@pytest.mark.parametrize('failed_part', [1, 2])
def test_control_after_publication_keeps_current_and_earlier_parts(
        library, tmp_path, monkeypatch, retained, kind, failed_part):
    s = prepare(library, tmp_path, chapters=True)
    plan = s.plans[0]
    assert len(plan.parts) >= 3
    output = s.output
    if retained:
        first = s.books.run(plan.id, output, approval=s.ready.books[0].fingerprint)
        assert len(first) == len(plan.parts)
        output = tmp_path / 'new-export'
        output.mkdir()
    review = s.books.review(plan, output)
    before = len(s.engine.calls)
    failure = kind('Injected export resource cleanup control signal')
    interrupt_cleanup(monkeypatch, plan.job_id(failed_part), failure)
    with pytest.raises(kind) as caught:
        s.books.run(plan.id, output, approval=review.fingerprint)
    assert caught.value is failure
    summary = assert_accepted(failure, [(plan.id, i) for i in range(1, failed_part + 1)])
    items = summary['accepted_books'][0]['items']
    assert all(item['retained_completion'] is retained and not item['reused'] for item in items)
    assert len(s.engine.calls) == before + (0 if retained else failed_part)
    assert len(list(output.iterdir())) == failed_part


def test_batch_keeps_earlier_book_and_current_accepted_cleanup_part(library, tmp_path, monkeypatch):
    s = prepare(library, tmp_path, books=3)
    failure = KeyboardInterrupt('Second book export cleanup stopped')
    interrupt_cleanup(monkeypatch, s.plans[1].job_id(1), failure)
    with pytest.raises(KeyboardInterrupt) as caught:
        s.batches.run(s.batch.id, s.outputs, approval=s.ready.fingerprint)
    assert caught.value is failure
    assert_accepted(failure, [(s.plans[0].id, 1), (s.plans[1].id, 1)])
    assert len(s.engine.calls) == 2


@pytest.mark.parametrize('phase', ['early', 'visible'])
def test_repeated_control_signal_cannot_reuse_old_export_receipt(library, tmp_path, monkeypatch, phase):
    s = prepare(library, tmp_path)
    plan = s.plans[0]
    failure = KeyboardInterrupt('Repeated control signal')
    with monkeypatch.context() as first:
        interrupt_cleanup(first, plan.job_id(1), failure)
        with pytest.raises(KeyboardInterrupt):
            s.books.run(plan.id, s.output, approval=s.ready.books[0].fingerprint)
        assert_accepted(failure, [(plan.id, 1)])
    output = tmp_path / 'second-export'
    output.mkdir()
    review = s.books.review(plan, output)
    target = output / book_export.output_name(plan, 1)
    if phase == 'early':
        def fail(*args, **kwargs):
            raise failure
        monkeypatch.setattr(book_audio, 'export_part', fail)
    else:
        original = book_export.publish_noreplace
        def publish(source, destination, **kwargs):
            original(source, destination, **kwargs)
            if Path(destination) == target:
                raise failure
        monkeypatch.setattr(book_export, 'publish_noreplace', publish)
    with pytest.raises(KeyboardInterrupt) as caught:
        s.books.run(plan.id, output, approval=review.fingerprint)
    assert caught.value is failure
    assert book_audio.accepted_book_exports(failure) == {}
    assert target.exists() is (phase == 'visible')
