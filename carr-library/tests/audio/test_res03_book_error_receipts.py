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

@pytest.mark.parametrize('reuse', [False, True])
def test_export_rechecks_managed_source_after_destination_validation(library, tmp_path, monkeypatch, reuse):
    """The reviewed destination is not authority for a subsequently changed managed render."""
    s = prepare(library, tmp_path)
    plan = s.plans[0]
    first = s.books.run(plan.id, s.output, approval=s.ready.books[0].fingerprint)
    assert len(first) == 1
    original_target = Path(first[0]['destination'])
    before = {p.name: p.read_bytes() for p in original_target.iterdir()}
    destination = s.output if reuse else tmp_path / 'separate-reviewed-export'
    if not reuse:
        destination.mkdir()
    review = s.books.review(plan, destination)
    before_calls = len(s.engine.calls)
    source_paths, mutations = [], []
    original_source = book_export._source
    original_existing = book_export._existing

    def observe_source(*args, **kwargs):
        directory, receipt = original_source(*args, **kwargs)
        source_paths.append(directory)
        return directory, receipt

    def mutate_after_validation(*args, **kwargs):
        original_existing(*args, **kwargs)
        assert len(source_paths) == 1
        receipt_path = source_paths[0] / 'complete.json'
        receipt = jobs.read_json(receipt_path, limit=16 * 1024**2)
        jobs.atomic_json(receipt_path, {**receipt, 'run_key': '0' * 64})
        mutations.append(receipt_path)

    monkeypatch.setattr(book_export, '_source', observe_source)
    monkeypatch.setattr(book_export, '_existing', mutate_after_validation)
    with pytest.raises(ValueError, match='completed managed audio differs'):
        s.books.run(plan.id, destination, approval=review.fingerprint)
    assert len(mutations) == 1
    assert len(s.engine.calls) == before_calls
    assert {p.name: p.read_bytes() for p in original_target.iterdir()} == before
    if not reuse:
        assert list(destination.iterdir()) == []


@pytest.mark.parametrize('point', ['presence', 'identity', 'remove', 'none'])
@pytest.mark.parametrize('kind', [OSError, InterruptedError, KeyboardInterrupt])
def test_export_stage_cleanup_keeps_primary_failure_and_allows_retry(
        library, tmp_path, monkeypatch, point, kind):
    """A secondary filesystem failure must not mask a copy/Stop outcome."""
    s = prepare(library, tmp_path)
    plan = s.plans[0]
    prior, = s.books.run(plan.id, s.output, approval=s.ready.books[0].fingerprint)
    previous = Path(prior['destination'])
    before = {p.name: p.read_bytes() for p in previous.iterdir()}
    before_calls = len(s.engine.calls)
    destination = tmp_path / 'retry-reviewed-export'
    destination.mkdir()
    review = s.books.review(plan, destination)
    target = destination / book_export.output_name(plan, 1)
    failure = kind('Primary export copy or Stop failure')
    original_copy = book_export.publish_new
    original_present = book_export.optional_present
    original_identity = book_export._directory_identity
    original_remove = book_export.shutil.rmtree
    stage, observed = [], []

    def fail_copy(source, output, **kwargs):
        original_copy(source, output, **kwargs)
        stage.append(Path(output).parent)
        raise failure

    def presence(path):
        if stage and Path(path) == stage[0] and point == 'presence':
            observed.append(point)
            raise OSError('Export volume unavailable during cleanup')
        return original_present(path)

    def identity(path):
        if stage and Path(path) == stage[0] and point == 'identity':
            observed.append(point)
            raise ValueError('Export stage cannot be reviewed during cleanup')
        return original_identity(path)

    def remove(path):
        if stage and Path(path) == stage[0] and point == 'remove':
            observed.append(point)
            raise OSError('Export stage removal unavailable')
        return original_remove(path)

    with monkeypatch.context() as faults:
        faults.setattr(book_export, 'publish_new', fail_copy)
        faults.setattr(book_export, 'optional_present', presence)
        faults.setattr(book_export, '_directory_identity', identity)
        faults.setattr(book_export, 'shutil', SimpleNamespace(rmtree=remove))
        with pytest.raises(kind) as caught:
            s.books.run(plan.id, destination, approval=review.fingerprint)
        assert caught.value is failure
    assert len(stage) == 1
    assert observed == ([] if point == 'none' else [point])
    assert not target.exists() and accepted_book_exports(failure) == {}
    assert stage[0].exists() is (point != 'none')
    assert {p.name: p.read_bytes() for p in previous.iterdir()} == before
    assert len(s.engine.calls) == before_calls

    # A fresh review uses the same retained managed production and publishes
    # a new independent copy; uncertain abandoned stage bytes are not adopted.
    reviewed = s.books.review(plan, destination)
    retried, = s.books.run(plan.id, destination, approval=reviewed.fingerprint)
    assert retried['status'] == 'complete' and retried['retained_completion']
    assert not retried['reused'] and Path(retried['destination']) == target
    assert {p.name: p.read_bytes() for p in target.iterdir()} == before
    assert {p.name: p.read_bytes() for p in previous.iterdir()} == before
    assert len(s.engine.calls) == before_calls
    reviewed = s.books.review(plan, destination)
    repeated, = s.books.run(plan.id, destination, approval=reviewed.fingerprint)
    assert repeated['reused'] and len(s.engine.calls) == before_calls


@pytest.mark.parametrize('point', ['presence', 'identity'])
@pytest.mark.parametrize('kind', [OSError, InterruptedError, KeyboardInterrupt])
def test_second_book_cleanup_failure_preserves_first_receipt_and_retries_without_synthesis(
        library, tmp_path, monkeypatch, point, kind):
    s = prepare(library, tmp_path, books=2)
    first, second = s.plans
    first_target = s.output / book_export.output_name(first, 1)
    second_target = s.output / book_export.output_name(second, 1)
    failure = kind('Primary second-book export failure')
    original_copy = book_export.publish_new
    original_present = book_export.optional_present
    original_identity = book_export._directory_identity
    stage, observed, preserved = [], [], []

    def fail_copy(source, output, **kwargs):
        original_copy(source, output, **kwargs)
        # The first export is already durably accepted when the second copies.
        if first_target.exists() and not stage:
            preserved.append({p.name: p.read_bytes() for p in first_target.iterdir()})
            stage.append(Path(output).parent)
            raise failure

    def presence(path):
        if stage and Path(path) == stage[0] and point == 'presence':
            observed.append(point)
            raise OSError('Second export stage unavailable')
        return original_present(path)

    def identity(path):
        if stage and Path(path) == stage[0] and point == 'identity':
            observed.append(point)
            raise ValueError('Second export stage identity unavailable')
        return original_identity(path)

    with monkeypatch.context() as faults:
        faults.setattr(book_export, 'publish_new', fail_copy)
        faults.setattr(book_export, 'optional_present', presence)
        faults.setattr(book_export, '_directory_identity', identity)
        with pytest.raises(kind) as caught:
            s.batches.run(s.batch.id, s.outputs, approval=s.ready.fingerprint)
        assert caught.value is failure
    assert len(stage) == 1 and observed == [point]
    assert stage[0].exists() and not second_target.exists()
    partial = accepted_book_exports(failure)
    assert partial['accepted_parts'] == 1
    assert partial['accepted_destinations'] == [str(first_target)]
    assert partial['accepted_books'][0]['plan'] == first.id
    assert {p.name: p.read_bytes() for p in first_target.iterdir()} == preserved[0]
    original_calls = tuple(s.engine.calls)
    assert len(original_calls) == 2

    # Reopen the ordinary persisted service; no in-memory engine result is used.
    books, batches, engine = services(library)
    reviewed = batches.review(s.batch, s.outputs)
    result = batches.run(s.batch.id, s.outputs, approval=reviewed.fingerprint)
    assert result['status'] == 'complete' and engine.calls == []
    first_result, second_result = (row['items'][0] for row in result['books'])
    assert first_result['reused'] and first_result['retained_completion']
    assert not second_result['reused'] and second_result['retained_completion']
    assert Path(second_result['destination']) == second_target
    assert (second_target / 'master.wav').stat().st_size > 44
    assert (second_target / 'complete.json').is_file()
    assert {p.name: p.read_bytes() for p in first_target.iterdir()} == preserved[0]
    assert stage[0].exists()  # uncertain abandoned stage is not adopted
    reviewed = batches.review(s.batch, s.outputs)
    again = batches.run(s.batch.id, s.outputs, approval=reviewed.fingerprint)
    assert all(item['reused'] for row in again['books'] for item in row['items'])
    assert engine.calls == []
