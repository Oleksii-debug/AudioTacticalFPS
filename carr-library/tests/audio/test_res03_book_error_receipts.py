"""Keep actual acknowledged Book exports when later work or native cleanup fails."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.audio import book_audio, book_batch, book_export, jobs
from carr_library.audio.book_audio import accepted_book_exports
from tests.audio.test_book_plans import library, make_plan
from tests.audio.test_book_batch import services


def prepare(library, tmp_path, *, chapters=False, books=1):
    service, batches, engine = services(library)
    plans = [make_plan(library, **({'mode': 'sentences'} if chapters else {}))]
    if books > 1:
        plans.append(make_plan(library, item=library[3]))
    if books > 2:
        third = library[0].add_text(library[1], 'Third', 'Third synthetic book.', language='en')
        plans.append(make_plan(library, item=third))
    selection = book_batch.select_books(tuple(plans))
    output = tmp_path / 'confirmed-exports'
    output.mkdir()
    outputs = (output,) * len(plans)
    review = batches.review(selection, outputs, plans=tuple(plans))
    ready = batches.prepare(selection, outputs, plans=tuple(plans), approval=review.fingerprint)
    return SimpleNamespace(books=service, batches=batches, engine=engine, plans=plans,
                           batch=selection, output=output, outputs=outputs, ready=ready)


def observe_exports(monkeypatch):
    accepted = []
    original = book_audio.export_part
    def export(plan, index, *args, **kwargs):
        result = original(plan, index, *args, **kwargs)
        accepted.append((plan.id, index, result))
        return result
    monkeypatch.setattr(book_audio, 'export_part', export)
    return accepted


def fail_native_lock(monkeypatch, path, error, *, admitted=lambda: True, entry=False):
    """Use the real native lock and close its real descriptor exactly once."""
    native_open, native_close = jobs.os.open, jobs.os.close
    selected, fired = set(), []
    def open_file(value, *args, **kwargs):
        chosen = Path(value) == path
        if chosen and entry and admitted() and not fired:
            fired.append(True)
            raise error
        descriptor = native_open(value, *args, **kwargs)
        if chosen:
            selected.add(descriptor)
        return descriptor
    def close_file(descriptor):
        chosen = descriptor in selected
        selected.discard(descriptor)
        native_close(descriptor)
        if chosen and not entry and admitted() and not fired:
            fired.append(True)
            raise error
    monkeypatch.setattr(jobs.os, 'open', open_file)
    monkeypatch.setattr(jobs.os, 'close', close_file)
    return fired


def assert_accepted(error, expected):
    summary = accepted_book_exports(error)
    assert summary['accepted_parts'] == len(expected)
    assert [(book['plan'], item['index']) for book in summary['accepted_books']
            for item in book['items']] == expected
    assert len(set(summary['accepted_destinations'])) == len(expected)
    for book in summary['accepted_books']:
        for item in book['items']:
            assert item['status'] == 'complete'
            target = Path(item['destination'])
            assert (target / 'complete.json').is_file()
            assert (target / 'master.wav').stat().st_size > 44
    return summary


@pytest.mark.parametrize('retained', [False, True])
@pytest.mark.parametrize('kind', [OSError, KeyboardInterrupt, SystemExit])
def test_native_part_lock_failure_keeps_actual_fresh_or_retained_export(library, tmp_path, monkeypatch, retained, kind):
    s = prepare(library, tmp_path)
    plan = s.plans[0]
    if retained:
        first = s.books.run(plan.id, s.output, approval=s.ready.books[0].fingerprint)
        assert len(first) == 1
    before_calls = len(s.engine.calls)
    accepted = observe_exports(monkeypatch)
    _, _, audio = s.books.managed.paths(plan.job_id(1))
    failure = kind('Injected native part-lock cleanup failure')
    fired = fail_native_lock(monkeypatch, audio / '.render.lock', failure,
                             admitted=lambda: bool(accepted))
    with pytest.raises(kind) as caught:
        s.books.run(plan.id, s.output, approval=s.ready.books[0].fingerprint)
    assert caught.value is failure and fired == [True]
    summary = assert_accepted(failure, [(plan.id, 1)])
    item = summary['accepted_books'][0]['items'][0]
    assert item['retained_completion'] is retained and item['reused'] is retained
    assert len(s.engine.calls) == before_calls + (0 if retained else 1)
    # Reporting is a copied snapshot, not an alias of exporter/caller data.
    destination = item['destination']
    accepted[0][2]['destination'] = 'changed exporter result'
    item['destination'] = 'changed reporting copy'
    assert accepted_book_exports(failure)['accepted_destinations'] == [destination]


def test_later_part_lock_failure_keeps_both_parts_without_starting_third(library, tmp_path, monkeypatch):
    s = prepare(library, tmp_path, chapters=True)
    plan = s.plans[0]
    assert len(plan.parts) >= 3
    accepted = observe_exports(monkeypatch)
    _, _, audio = s.books.managed.paths(plan.job_id(2))
    failure = OSError('Second part lock cleanup failed')
    fail_native_lock(monkeypatch, audio / '.render.lock', failure,
                     admitted=lambda: any(index == 2 for _, index, _ in accepted))
    with pytest.raises(OSError) as caught:
        s.books.run(plan.id, s.output, approval=s.ready.books[0].fingerprint)
    assert caught.value is failure
    assert_accepted(failure, [(plan.id, 1), (plan.id, 2)])
    assert len(s.engine.calls) == 2
    assert [index for _, index, _ in accepted] == [1, 2]


def test_later_book_failure_keeps_earlier_book_and_current_partial_book(library, tmp_path, monkeypatch):
    s = prepare(library, tmp_path, books=3)
    accepted = observe_exports(monkeypatch)
    _, _, audio = s.books.managed.paths(s.plans[1].job_id(1))
    failure = OSError('Second book lock cleanup failed')
    fail_native_lock(monkeypatch, audio / '.render.lock', failure,
                     admitted=lambda: any(plan == s.plans[1].id for plan, _, _ in accepted))
    with pytest.raises(OSError) as caught:
        s.batches.run(s.batch.id, s.outputs, approval=s.ready.fingerprint)
    assert caught.value is failure
    assert_accepted(failure, [(s.plans[0].id, 1), (s.plans[1].id, 1)])
    assert len(s.engine.calls) == 2 and len(accepted) == 2


@pytest.mark.parametrize('kind', [OSError, KeyboardInterrupt])
def test_outer_batch_lock_failure_retains_all_exports_and_original_failure(library, tmp_path, monkeypatch, kind):
    s = prepare(library, tmp_path, books=2)
    accepted = observe_exports(monkeypatch)
    failure = kind('Batch native lock cleanup failed')
    lock = library[0].root / 'runtime' / 'book-batches' / s.batch.id / '.render.lock'
    fired = fail_native_lock(monkeypatch, lock, failure, admitted=lambda: len(accepted) == 2)
    with pytest.raises(kind) as caught:
        s.batches.run(s.batch.id, s.outputs, approval=s.ready.fingerprint)
    assert caught.value is failure and fired == [True]
    assert_accepted(failure, [(plan.id, 1) for plan in s.plans])
    assert len(s.engine.calls) == 2


@pytest.mark.parametrize('point', ['lock-entry', 'before-export'])
def test_failure_before_first_export_has_no_false_receipt(library, tmp_path, monkeypatch, point):
    s = prepare(library, tmp_path)
    failure = OSError('No export was acknowledged')
    if point == 'lock-entry':
        _, _, audio = s.books.managed.paths(s.plans[0].job_id(1))
        fail_native_lock(monkeypatch, audio / '.render.lock', failure, entry=True)
    else:
        def fail(*args, **kwargs):
            raise failure
        monkeypatch.setattr(book_audio, 'export_part', fail)
    with pytest.raises(OSError) as caught:
        s.batches.run(s.batch.id, s.outputs, approval=s.ready.fingerprint)
    assert caught.value is failure
    assert not hasattr(failure, 'book_audio_receipts')
    assert accepted_book_exports(failure) == {} and list(s.output.iterdir()) == []


def test_later_part_preexport_failure_retains_only_earlier_acknowledgement(library, tmp_path, monkeypatch):
    s = prepare(library, tmp_path, chapters=True)
    plan = s.plans[0]
    original = book_audio.export_part
    failure = ValueError('Second part source was revoked before export')
    def export(selected, index, *args, **kwargs):
        if index == 2:
            raise failure
        return original(selected, index, *args, **kwargs)
    monkeypatch.setattr(book_audio, 'export_part', export)
    with pytest.raises(ValueError) as caught:
        s.batches.run(s.batch.id, s.outputs, approval=s.ready.fingerprint)
    assert caught.value is failure
    assert_accepted(failure, [(plan.id, 1)])
    assert len(list(s.output.iterdir())) == 1


@pytest.mark.parametrize('point', ['before-export', 'book-preflight', 'batch-preflight', 'batch-loop'])
def test_reused_error_does_not_carry_previous_invocation_receipts(library, tmp_path, monkeypatch, point):
    s = prepare(library, tmp_path)
    plan = s.plans[0]
    failure = OSError('Repeated caller failure')
    _, _, audio = s.books.managed.paths(plan.job_id(1))
    with monkeypatch.context() as first:
        accepted = observe_exports(first)
        fail_native_lock(first, audio / '.render.lock', failure, admitted=lambda: bool(accepted))
        with pytest.raises(OSError) as caught:
            s.books.run(plan.id, s.output, approval=s.ready.books[0].fingerprint)
        assert caught.value is failure
        assert_accepted(failure, [(plan.id, 1)])
    destination = tmp_path / 'new-reviewed-output'
    destination.mkdir()
    reviewed = s.books.review(plan, destination)
    def fail(*args, **kwargs):
        raise failure
    if point == 'before-export':
        monkeypatch.setattr(book_audio, 'export_part', fail)
    native_lock_entered = []
    if point == 'batch-loop':
        native_open = jobs.os.open
        lock = library[0].root / 'runtime' / 'book-batches' / s.batch.id / '.render.lock'
        def open_file(path, *args, **kwargs):
            descriptor = native_open(path, *args, **kwargs)
            if Path(path) == lock:
                native_lock_entered.append(True)
            return descriptor
        monkeypatch.setattr(jobs.os, 'open', open_file)
    def cancelled():
        if native_lock_entered:
            raise failure
        return False
    before_calls = len(s.engine.calls)
    with pytest.raises(OSError) as caught:
        if point in ('batch-preflight', 'batch-loop'):
            reviewed_batch = s.batches.review(s.batch, (destination,), plans=tuple(s.plans))
            s.batches.run(s.batch.id, (destination,), approval=reviewed_batch.fingerprint,
                          guard=fail if point == 'batch-preflight' else lambda: None,
                          cancelled=cancelled)
        else:
            s.books.run(plan.id, destination, approval=reviewed.fingerprint,
                        guard=fail if point == 'book-preflight' else lambda: None)
    assert caught.value is failure and not hasattr(failure, 'book_audio_receipts')
    assert len(s.engine.calls) == before_calls and list(destination.iterdir()) == []


@pytest.mark.parametrize('failed_part', [1, 2])
def test_visible_durability_unconfirmed_part_is_never_an_acknowledged_receipt(library, tmp_path, monkeypatch, failed_part):
    s = prepare(library, tmp_path, chapters=True)
    plan = s.plans[0]
    target = s.output / book_export.output_name(plan, failed_part)
    original = book_export.publish_noreplace
    def publish(source, destination, **kwargs):
        original(source, destination, **kwargs)
        if Path(destination) == target:
            raise OSError('Injected post-move durability acknowledgement failure')
    monkeypatch.setattr(book_export, 'publish_noreplace', publish)
    with pytest.raises(book_export.BookExportPublished) as caught:
        s.batches.run(s.batch.id, s.outputs, approval=s.ready.fingerprint)
    assert caught.value.destination == target and (target / 'complete.json').is_file()
    if failed_part == 1:
        assert not hasattr(caught.value, 'book_audio_receipts')
    else:
        assert_accepted(caught.value, [(plan.id, 1)])
        assert str(target) not in accepted_book_exports(caught.value)['accepted_destinations']


def fail_export_reservation(monkeypatch, operation_id, error):
    """Raise only after the real matching export lease has positively released."""
    from carr_library.operations.broker import ResourceLease
    original, fired = ResourceLease.release, []

    def release(lease):
        original(lease)
        if lease.operation_id == operation_id and not fired:
            assert lease._released and not lease._lock.held
            fired.append(lease.id)
            raise error

    monkeypatch.setattr(ResourceLease, 'release', release)
    return fired


@pytest.mark.parametrize('kind', [KeyboardInterrupt, SystemExit])
@pytest.mark.parametrize('where', ['first-part', 'later-part', 'later-book'])
def test_export_lease_signal_keeps_current_confirmed_receipt_and_same_error(library, tmp_path,
                                                                         monkeypatch, kind, where):
    from carr_library.operations import ResourceBroker
    s = prepare(library, tmp_path, chapters=where != 'later-book',
                books=3 if where == 'later-book' else 1)
    selected = s.plans[1] if where == 'later-book' else s.plans[0]
    index = 2 if where == 'later-part' else 1
    if where != 'later-book':
        assert len(selected.parts) >= 3
    failure = kind('Confirmed export lease cleanup signal')
    fired = fail_export_reservation(monkeypatch, 'studio-export:' + selected.job_id(index), failure)
    original, holders = book_audio.export_part, []

    def export(*args, **kwargs):
        holders.append(kwargs.get('_acknowledgement'))
        return original(*args, **kwargs)

    monkeypatch.setattr(book_audio, 'export_part', export)
    with pytest.raises(kind) as caught:
        if where == 'later-book':
            s.batches.run(s.batch.id, s.outputs, approval=s.ready.fingerprint)
        else:
            s.books.run(selected.id, s.output, approval=s.ready.books[0].fingerprint)
    assert caught.value is failure and len(fired) == 1
    if where == 'later-book':
        expected = [(s.plans[0].id, 1), (s.plans[1].id, 1)]
    else:
        expected = [(selected.id, part) for part in range(1, index + 1)]
    summary = assert_accepted(failure, expected)
    assert len(s.engine.calls) == len(expected)
    assert len(holders) == len(expected) and len({id(holder) for holder in holders}) == len(holders)
    assert all(type(holder) is book_export._ExportAcknowledgement for holder in holders)
    assert all(holder.snapshot() is not None for holder in holders)
    assert not hasattr(failure, 'book_export_receipt')
    assert all(not item['retained_completion'] and not item['reused']
               for book in summary['accepted_books'] for item in book['items'])
    assert ResourceBroker.for_app(library[0].root).snapshot()['leases'] == []


@pytest.mark.parametrize('kind', [KeyboardInterrupt, SystemExit])
@pytest.mark.parametrize('point', ['book-preflight', 'before-export', 'later-book'])
def test_old_direct_export_signal_receipt_cannot_acknowledge_another_invocation(
        library, tmp_path, monkeypatch, kind, point):
    from carr_library.operations import ResourceBroker
    s = prepare(library, tmp_path, books=3 if point == 'later-book' else 1)
    plan = s.plans[0]
    first = s.books.run(plan.id, s.output, approval=s.ready.books[0].fingerprint)
    assert len(first) == 1
    previous = tmp_path / 'previous-confirmed-output'
    previous.mkdir()
    parent, identity = book_export.output_parent(previous, library[0].root)
    _, _, audio = s.books.managed.paths(plan.job_id(1))
    failure = kind('Reused prior direct-export signal')

    # Seed the legacy public attribute through the real producer and actual
    # lease close, without a private Book invocation holder.
    with monkeypatch.context() as initial:
        fired = fail_export_reservation(initial, 'studio-export:' + plan.job_id(1), failure)
        with pytest.raises(kind) as caught:
            book_export.export_part(plan, 1, first[0], audio, parent, identity,
                broker=ResourceBroker.for_app(library[0].root),
                source_guard=lambda: s.books._validate(plan, lambda: False, lambda: None))
        assert caught.value is failure and len(fired) == 1
    prior = dict(failure.book_export_receipt)
    assert prior['status'] == 'complete'
    assert (Path(prior['destination']) / 'complete.json').is_file()
    assert ResourceBroker.for_app(library[0].root).snapshot()['leases'] == []
    before_calls = len(s.engine.calls)
    previous_files = {path.relative_to(parent).as_posix(): jobs.sha256_file(path)
                      for path in parent.rglob('*') if path.is_file()}

    def fail(*args, **kwargs):
        raise failure

    original = book_audio.export_part
    if point == 'before-export':
        monkeypatch.setattr(book_audio, 'export_part', fail)
    elif point == 'later-book':
        def export(current, index, *args, **kwargs):
            if current.id == s.plans[1].id:
                raise failure
            return original(current, index, *args, **kwargs)
        monkeypatch.setattr(book_audio, 'export_part', export)

    with pytest.raises(kind) as caught:
        if point == 'later-book':
            outputs = (parent,) * len(s.plans)
            review = s.batches.review(s.batch, outputs, plans=tuple(s.plans))
            s.batches.run(s.batch.id, outputs, approval=review.fingerprint)
        else:
            review = s.books.review(plan, parent)
            s.books.run(plan.id, parent, approval=review.fingerprint,
                        guard=fail if point == 'book-preflight' else lambda: None)
    assert caught.value is failure and not hasattr(failure, 'book_export_receipt')
    if point == 'later-book':
        summary = assert_accepted(failure, [(plan.id, 1)])
        assert summary['accepted_destinations'] == [prior['destination']]
        assert summary['accepted_books'][0]['items'][0]['reused'] is True
        assert len(s.engine.calls) == before_calls + 1
    else:
        assert accepted_book_exports(failure) == {}
        assert len(s.engine.calls) == before_calls
    assert {path.relative_to(parent).as_posix(): jobs.sha256_file(path)
            for path in parent.rglob('*') if path.is_file()} == previous_files
    assert ResourceBroker.for_app(library[0].root).snapshot()['leases'] == []


@pytest.mark.parametrize('state', ['used-empty', 'prefilled', 'foreign'])
def test_export_acknowledgement_holder_is_private_empty_and_single_use(state):
    holder = object() if state == 'foreign' else book_export._ExportAcknowledgement()

    def forbidden():
        pytest.fail('Invalid receipt ownership reached source or cancellation work.')

    arguments = dict(broker=None, cancelled=forbidden, source_guard=forbidden,
                     _acknowledgement=holder)
    if state == 'used-empty':
        # This actual first producer entry fails before any path or source IO,
        # but the same holder must not be recycled by the caller afterward.
        with pytest.raises(TypeError):
            book_export.export_part(None, 1, None, None, None, None, **arguments)
        assert holder.snapshot() is None
    elif state == 'prefilled':
        holder._receipt = {'status': 'complete', 'destination': 'old untrusted receipt'}
    expected = TypeError if state == 'foreign' else ValueError
    message = 'invalid type' if state == 'foreign' else 'fresh acknowledgement'
    with pytest.raises(expected, match=message):
        book_export.export_part(None, 1, None, None, None, None, **arguments)
