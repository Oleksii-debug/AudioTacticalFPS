"""Book exports declare one independently validated provenance sidecar."""
import json
from hashlib import sha256
from pathlib import Path

import pytest
from carr_library.audio import production
from carr_library.audio.jobs import RenderCancelled, atomic_json
from tests.audio.test_res04_completed_output_set import make_output, change, ARTIFACTS

RATES = (8000, 44100, 96000)
BOOK = 'book-source.json'


def expected_provenance():
    return {'schema': 'carr-book-part-export/1', 'quotation_authority': False,
            'reference': {'index': 1, 'title': 'Розділ 1'}}


def verify(directory, plan, provenance, cancelled=lambda: False):
    return production._verified_output(directory, 'test-run', cancelled,
                                       plan=plan, book_source=provenance)


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('chapters', [1, 3])
def test_exact_book_sidecar_is_accepted_only_for_book_export(tmp_path, rate, chapters):
    plan, receipt = make_output(tmp_path, rate, chapters=chapters)
    provenance = expected_provenance()
    atomic_json(tmp_path / BOOK, provenance)
    before = {p.name: sha256(p.read_bytes()).digest() for p in tmp_path.iterdir()}
    assert production._verified_output(tmp_path, 'test-run', lambda: False, plan=plan) is None
    assert verify(tmp_path, plan, provenance) == receipt
    assert {p.name: sha256(p.read_bytes()).digest() for p in tmp_path.iterdir()} == before


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('mode', ['missing', 'wrong', 'type-confusion', 'duplicate', 'oversized',
                                  'extra-file', 'extra-dir', 'receipt-collision', 'malformed', 'link'])
def test_book_export_inventory_still_rejects_bad_sidecars(tmp_path, rate, mode):
    plan, receipt = make_output(tmp_path, rate)
    provenance = expected_provenance()
    sidecar = tmp_path / BOOK
    if mode != 'missing':
        atomic_json(sidecar, provenance)
    if mode == 'wrong':
        atomic_json(sidecar, {**provenance, 'reference': {'index': 2}})
    elif mode == 'type-confusion':
        atomic_json(sidecar, {**provenance, 'quotation_authority': 0})
    elif mode == 'duplicate':
        sidecar.write_text('{"schema":"wrong",' + json.dumps(provenance)[1:], encoding='utf-8')
    elif mode == 'oversized':
        sidecar.write_bytes(b' ' * (4 * 1024**2 + 1))
    elif mode == 'extra-file':
        (tmp_path / 'unlisted.wav').write_bytes(b'extra')
    elif mode == 'extra-dir':
        (tmp_path / 'unlisted').mkdir()
    elif mode == 'receipt-collision':
        data = sidecar.read_bytes()
        receipt['files'].append(dict(name=BOOK, size=len(data), sha256=sha256(data).hexdigest()))
        atomic_json(tmp_path / 'complete.json', receipt)
    elif mode == 'malformed':
        sidecar.write_bytes(b'{')
    elif mode == 'link':
        external = tmp_path.parent / (tmp_path.name + '-external.json')
        atomic_json(external, provenance)
        sidecar.unlink()
        try:
            sidecar.symlink_to(external)
        except OSError:
            pytest.skip('Symbolic links unavailable on this host')
    assert verify(tmp_path, plan, provenance) is None


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('mode', ['replace', 'overwrite'])
@pytest.mark.parametrize('phase', ['last-hash', 'inventory'])
def test_book_sidecar_mutation_during_output_verification_is_rejected(tmp_path, monkeypatch, rate, mode, phase):
    plan, _ = make_output(tmp_path, rate)
    provenance = expected_provenance()
    sidecar = tmp_path / BOOK
    atomic_json(sidecar, provenance)
    changed = False
    if phase == 'last-hash':
        original = production.sha256_file
        def mutate(path, **kwargs):
            nonlocal changed
            value = original(path, **kwargs)
            if path.name == ARTIFACTS[-1]:
                change(sidecar, mode)
                changed = True
            return value
        monkeypatch.setattr(production, 'sha256_file', mutate)
    else:
        original = production.os.scandir
        class Scan:
            def __init__(self, path):
                self.scan = original(path)
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                self.scan.close()
            def __iter__(self):
                return self
            def __next__(self):
                nonlocal changed
                entry = next(self.scan)
                if not changed:
                    change(sidecar, mode)
                    changed = True
                return entry
        def scan(path):
            return Scan(path) if Path(path) == tmp_path else original(path)
        monkeypatch.setattr(production.os, 'scandir', scan)
    try:
        result = verify(tmp_path, plan, provenance)
    except RuntimeError as exc:
        assert 'changed' in str(exc).lower()
        result = None
    assert changed
    assert result is None


@pytest.mark.parametrize('rate', RATES)
def test_book_sidecar_validation_does_not_swallow_cancellation(tmp_path, monkeypatch, rate):
    plan, _ = make_output(tmp_path, rate)
    provenance = expected_provenance()
    atomic_json(tmp_path / BOOK, provenance)
    stopped = False
    original = production._read_json
    def read(path, *args, **kwargs):
        nonlocal stopped
        value = original(path, *args, **kwargs)
        if path.name == BOOK:
            stopped = True
        return value
    monkeypatch.setattr(production, '_read_json', read)
    with pytest.raises(RenderCancelled):
        verify(tmp_path, plan, provenance, lambda: stopped)
    assert stopped


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('formatting', ['compact', 'pretty', 'ascii'])
def test_actual_book_export_reuse_calls_strict_provenance_verifier(tmp_path, rate, formatting):
    from carr_library.audio import book_export
    target = tmp_path / 'export'; target.mkdir()
    plan, receipt = make_output(target, rate)
    provenance = expected_provenance()
    options = {'compact': {'separators': (',', ':')}, 'pretty': {'indent': 2},
               'ascii': {'ensure_ascii': True, 'indent': 4}}[formatting]
    (target / BOOK).write_text(json.dumps(provenance, **options), encoding='utf-8')
    before = {p.name: sha256(p.read_bytes()).digest() for p in target.iterdir()}
    book_export._existing(target, receipt, provenance, lambda: False, project=plan)
    assert {p.name: sha256(p.read_bytes()).digest() for p in target.iterdir()} == before


@pytest.mark.parametrize('rate', RATES)
def test_actual_book_export_stop_after_validation_does_not_sync(tmp_path, monkeypatch, rate):
    from carr_library.audio import book_export
    target = tmp_path / 'export'; target.mkdir()
    plan, receipt = make_output(target, rate)
    provenance = expected_provenance()
    atomic_json(target / BOOK, provenance)
    stopped, synced = [], []
    original = book_export._verified_output
    def verify_then_stop(*args, **kwargs):
        result = original(*args, **kwargs)
        stopped.append(True)
        return result
    monkeypatch.setattr(book_export, '_verified_output', verify_then_stop)
    monkeypatch.setattr(book_export, '_sync_directory', synced.append)
    with pytest.raises(InterruptedError):
        book_export._existing(target, receipt, provenance, lambda: bool(stopped), project=plan)
    assert stopped and not synced
