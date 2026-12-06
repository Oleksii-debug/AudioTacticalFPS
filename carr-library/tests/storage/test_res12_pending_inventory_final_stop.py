"""Late Stop dispatch must not authorize stale pending import discovery."""
import pytest

from carr_library import pending_backup as pending


def _last_probe(operation, action, *, stop=False):
    # Count the real callbacks for this fixture without relying on scan order.
    total = 0

    def count():
        nonlocal total
        total += 1
        return False

    operation(count)
    seen = 0

    def callback():
        nonlocal seen
        seen += 1
        if seen == total:
            action()
            return stop
        return False

    return callback


@pytest.mark.parametrize('name', ['imports.sqlite', 'import-requests'])
@pytest.mark.parametrize('present', [False, True])
def test_roots_do_not_return_stale_presence(tmp_path, name, present):
    path = tmp_path / name

    def add():
        if name == 'imports.sqlite':
            path.write_bytes(b'journal')
        else:
            path.mkdir()

    def remove():
        if name == 'imports.sqlite':
            path.unlink()
        else:
            path.rmdir()

    if present:
        add()
    operation = lambda probe: pending.pending_roots(tmp_path, cancelled=probe)
    callback = _last_probe(operation, remove if present else add)
    with pytest.raises(ValueError, match='roots changed'):
        operation(callback)
    assert path.exists() is not present


def test_roots_unchanged_and_final_stop(tmp_path):
    (tmp_path / 'imports.sqlite').write_bytes(b'journal')
    (tmp_path / 'import-batches').mkdir()
    operation = lambda probe: pending.pending_roots(tmp_path, cancelled=probe)
    assert operation(lambda: False) == ('imports.sqlite', 'import-batches')
    with pytest.raises(InterruptedError):
        operation(_last_probe(operation, lambda: None, stop=True))


@pytest.fixture
def records(tmp_path):
    requests = tmp_path / 'import-requests'
    reviews = requests / 'reviews'
    batches = tmp_path / 'import-batches'
    reviews.mkdir(parents=True)
    batches.mkdir()
    request = requests / ('a' * 32 + '.json')
    review = reviews / ('b' * 32 + '.json')
    batch = batches / ('c' * 32 + '.json')
    for path in (request, review, batch):
        path.write_bytes(b'original')
    return request, review, batch


@pytest.mark.parametrize('change', ['add-request', 'add-review', 'add-batch',
                                    'remove-request', 'remove-review', 'remove-batch',
                                    'replace-request', 'edit-batch', 'unknown-file'])
def test_inventory_does_not_return_stale_records(tmp_path, records, change):
    request, review, batch = records

    def mutate():
        if change.startswith('add-'):
            parent = {'add-request': request.parent, 'add-review': review.parent,
                      'add-batch': batch.parent}[change]
            (parent / ('d' * 32 + '.json')).write_bytes(b'new')
        elif change.startswith('remove-'):
            {'remove-request': request, 'remove-review': review,
             'remove-batch': batch}[change].unlink()
        elif change == 'replace-request':
            replacement = tmp_path / 'replacement'
            replacement.write_bytes(b'original')
            replacement.replace(request)
        elif change == 'edit-batch':
            batch.write_bytes(b'edited, different length')
        else:
            (review.parent / 'unexpected.txt').write_bytes(b'unknown')

    operation = lambda probe: pending._inventory(tmp_path, cancelled=probe)
    with pytest.raises(ValueError, match='changed|Unrecognized'):
        operation(_last_probe(operation, mutate))


def test_inventory_stable_and_transient_stage(tmp_path, records):
    request, review, batch = records
    operation = lambda probe: pending._inventory(tmp_path, cancelled=probe)
    before = operation(lambda: False)
    assert set(before) == {path.relative_to(tmp_path).as_posix() for path in records}
    transient = request.parent / ('e' * 32 + '.tmp')
    assert operation(_last_probe(operation, lambda: transient.write_bytes(b'stage'))) == before
    assert transient.read_bytes() == b'stage'


def test_inventory_stop_has_priority_over_conflict(tmp_path, records):
    operation = lambda probe: pending._inventory(tmp_path, cancelled=probe)
    with pytest.raises(InterruptedError):
        operation(_last_probe(operation, records[0].unlink, stop=True))
    assert not records[0].exists()
