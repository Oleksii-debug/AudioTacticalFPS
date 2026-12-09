"""Exercise actual book export orchestration with real files and injected failures."""
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import shutil
from types import SimpleNamespace

import pytest
from carr_library.audio import book_export as export
from carr_library.audio import jobs


@pytest.fixture
def setup_export(tmp_path, monkeypatch):
    root = tmp_path / 'private'
    parent = tmp_path / 'output'
    source = root / 'renders' / ('a' * 64)
    source.mkdir(parents=True)
    parent.mkdir()
    payload = b'test audio bytes\x00\x01'
    (source / 'master.wav').write_bytes(payload)
    receipt = {'run_key': 'a' * 64, 'plan_sha256': 'b' * 64,
               'source_sha256': 'c' * 64,
               'files': [{'name': 'master.wav', 'size': len(payload)}]}
    (source / 'complete.json').write_text(json.dumps(receipt))
    project = SimpleNamespace(title='Test', source_sha256='c' * 64,
                              to_dict=lambda: {'test': True})
    plan = SimpleNamespace(project=lambda index: project,
                           job_id=lambda index: 'd' * 32,
                           reference=lambda index: {'index': index},
                           provenance=lambda index: {'test': True})
    monkeypatch.setattr(export, 'digest', lambda value: 'b' * 64)
    monkeypatch.setattr(export, 'checked_directory', lambda path: Path(path).resolve(strict=True))
    monkeypatch.setattr(export, 'regular_file', lambda path: Path(path).stat())
    monkeypatch.setattr(export, 'file_identity', lambda info: (info.st_dev, info.st_ino))
    monkeypatch.setattr(export, 'read_json', lambda path, **kw: json.loads(Path(path).read_text()))
    monkeypatch.setattr(export, 'optional_present', lambda path: Path(path).exists())
    monkeypatch.setattr(export, '_sync_directory', lambda path: None)
    monkeypatch.setattr(export, 'encode', lambda value: json.dumps(value, sort_keys=True).encode())
    def verify(path, run_key, cancelled, **kw):
        if cancelled():
            raise InterruptedError('cancelled')
        if (path / 'master.wav').read_bytes() != payload:
            return None
        return json.loads((path / 'complete.json').read_text())
    monkeypatch.setattr(export, '_verified_output', verify)
    def copy(src, dest, *, cancelled, expected_identity):
        if cancelled():
            raise InterruptedError('cancelled')
        shutil.copyfile(src, dest)
    monkeypatch.setattr(export, 'publish_new', copy)
    monkeypatch.setattr(jobs, 'atomic_json', lambda path, value: path.write_text(json.dumps(value)))
    def move(src, dest, *, cancelled):
        if cancelled():
            raise InterruptedError('cancelled')
        assert not dest.exists()
        src.rename(dest)
    monkeypatch.setattr(export, 'publish_noreplace', move)
    monkeypatch.setattr(export, 'ResourceRequest', lambda **kw: kw)
    lease = SimpleNamespace(checkpoint=lambda: None)
    @contextmanager
    def reserve(*args, **kwargs):
        yield lease
    broker = SimpleNamespace(reserve=reserve)
    _, identity = export._directory_identity(parent)
    target = parent / export.output_name(plan, 1)
    def run():
        return export.export_part(plan, 1, {'run_key': 'a' * 64}, root,
                                  parent, identity, broker=broker)
    def assert_visible():
        assert (target / 'master.wav').read_bytes() == payload
        assert json.loads((target / 'complete.json').read_text()) == receipt
        assert json.loads((target / 'book-source.json').read_text())['quotation_authority'] is False
        assert not list(parent.glob('.book-export-*'))
    return SimpleNamespace(run=run, target=target, parent=parent, broker=broker,
                           lease=lease, move=move, assert_visible=assert_visible)


@pytest.mark.parametrize('kind', [KeyboardInterrupt, SystemExit, GeneratorExit])
@pytest.mark.parametrize('phase', ['before_move', 'after_move', 'after_ack'])
def test_control_signal_preserves_identity(setup_export, monkeypatch, kind, phase):
    case = setup_export
    error = kind('injected control signal')
    if phase == 'after_ack':
        @contextmanager
        def reserve(*args, **kwargs):
            yield case.lease
            raise error
        case.broker.reserve = reserve
    else:
        def move(src, dest, *, cancelled):
            if phase == 'after_move':
                case.move(src, dest, cancelled=cancelled)
            raise error
        monkeypatch.setattr(export, 'publish_noreplace', move)
    with pytest.raises(kind) as captured:
        case.run()
    assert captured.value is error
    if phase == 'before_move':
        assert not case.target.exists()
        assert not list(case.parent.glob('.book-export-*'))
        assert not hasattr(error, 'book_export_receipt')
        assert not hasattr(error, 'book_export_destination')
    elif phase == 'after_move':
        case.assert_visible()
        assert error.book_export_destination == case.target
        assert not hasattr(error, 'book_export_receipt')
    else:
        case.assert_visible()
        assert error.book_export_receipt['status'] == 'complete'
        assert error.book_export_receipt['destination'] == str(case.target)
        assert error.book_export_receipt['reused'] is False
    if phase != 'before_move':
        # A retry checks the existing receipt and does not replace the output.
        original = (case.target / 'master.wav').stat().st_mtime_ns
        assert case.run()['reused'] is True
        assert (case.target / 'master.wav').stat().st_mtime_ns == original


@pytest.mark.parametrize('phase', ['before_move', 'after_move', 'after_ack'])
def test_ordinary_failure_retains_existing_semantics(setup_export, monkeypatch, phase):
    case = setup_export
    error = OSError('injected ordinary failure')
    if phase == 'after_ack':
        @contextmanager
        def reserve(*args, **kwargs):
            yield case.lease
            raise error
        case.broker.reserve = reserve
        receipt = case.run()
        assert receipt['status'] == 'complete'
        assert receipt['cleanup_warning']
        case.assert_visible()
    else:
        def move(src, dest, *, cancelled):
            if phase == 'after_move':
                case.move(src, dest, cancelled=cancelled)
            raise error
        monkeypatch.setattr(export, 'publish_noreplace', move)
        with pytest.raises(OSError) as captured:
            case.run()
        if phase == 'before_move':
            assert captured.value is error
            assert not case.target.exists()
            assert not list(case.parent.glob('.book-export-*'))
        else:
            assert isinstance(captured.value, export.BookExportPublished)
            assert captured.value.destination == case.target
            case.assert_visible()
