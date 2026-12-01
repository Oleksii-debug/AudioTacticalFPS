"""Import timeout admission and ordinary PDF review input identity."""
import io
import json
from hashlib import sha256
from pathlib import Path
import socket
import sys
from types import SimpleNamespace

import pytest
from pypdf import PdfWriter
from carr_library.ingest import worker


@pytest.mark.parametrize('timeout', [10**400, -(10**400), float('nan'), float('inf'), -float('inf'), True, '1', 0.09, 7201], ids=['huge-positive','huge-negative','nan','inf','negative-inf','bool','string','small','large'])
def test_invalid_parent_timeout(timeout):
    with pytest.raises(ValueError, match='Import timeout'):
        worker._run_request(None, None, None, None, None, cancelled=lambda: False,
                            timeout=timeout, request_id='0'*32, new=True)


def _main(monkeypatch, capsys, message):
    # Restore native socket methods changed by the actual child entry point;
    # avoid irreversibly changing pytest's process-wide resource ceilings.
    for obj, name in [(socket, 'create_connection'), (socket, 'getaddrinfo'),
                      (socket.socket, 'connect'), (socket.socket, 'connect_ex')]:
        monkeypatch.setattr(obj, name, getattr(obj, name))
    monkeypatch.setattr(worker, '_resource_limits', lambda timeout: None)
    monkeypatch.setattr(sys, 'stdin', SimpleNamespace(buffer=io.BytesIO(json.dumps(message).encode())))
    status = worker.main()
    return status, json.loads(capsys.readouterr().out)


@pytest.mark.parametrize('timeout', [10**400, -(10**400), float('nan'), float('inf'), -float('inf'), True, '1', 0.09, 601], ids=['huge-positive','huge-negative','nan','inf','negative-inf','bool','string','small','large'])
def test_invalid_child_timeout(monkeypatch, capsys, timeout):
    status, reply = _main(monkeypatch, capsys, dict(action='render', source='missing.pdf', sha256='0'*64, physical=1, timeout=timeout))
    assert status == 2
    assert reply['error'] == 'ValueError: Invalid import worker timeout.'


def _pdf(path, width=100):
    w = PdfWriter()
    w.add_blank_page(width=width, height=120)
    w.write(path)
    return path.read_bytes()


def _message(path, data):
    return dict(action='render', source=str(path), sha256=sha256(data).hexdigest(), physical=1, timeout=30)


def test_pdf_render_does_not_use_unbounded_read(tmp_path, monkeypatch, capsys):
    source = tmp_path / 'ґанок-ľ.pdf'
    data = _pdf(source)
    old_read = Path.read_bytes
    def reject(self):
        if self == source:
            raise AssertionError('unbounded read of the review source')
        return old_read(self)
    monkeypatch.setattr(Path, 'read_bytes', reject)
    status, reply = _main(monkeypatch, capsys, _message(source, data))
    assert status == 0, reply
    assert len(reply['result']['fingerprint']) == 64
    assert old_read(source) == data


def test_pdf_render_rejects_replaced_admitted_inode(tmp_path, monkeypatch, capsys):
    source = tmp_path / 'source.pdf'
    alternate = tmp_path / 'alternate.pdf'
    _pdf(source, 100)
    expected = _pdf(alternate, 200)
    old_lstat = Path.lstat
    replaced = False
    def replace_after_stat(self, *args, **kwargs):
        nonlocal replaced
        info = old_lstat(self, *args, **kwargs)
        if self == source and not replaced:
            replaced = True
            alternate.replace(source)
        return info
    monkeypatch.setattr(Path, 'lstat', replace_after_stat)
    status, reply = _main(monkeypatch, capsys, _message(source, expected))
    assert replaced
    assert status == 2, reply
    assert 'changed' in reply['error']
    assert source.read_bytes() == expected


def test_pdf_render_rejects_linked_parent(tmp_path, monkeypatch, capsys):
    real = tmp_path / 'real'
    real.mkdir()
    data = _pdf(real / 'source.pdf')
    link = tmp_path / 'alias'
    try:
        link.symlink_to(real, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip('directory symlinks unavailable')
    status, reply = _main(monkeypatch, capsys, _message(link / 'source.pdf', data))
    assert status == 2, reply
    assert (real / 'source.pdf').read_bytes() == data


def test_real_pdf_positive_and_wrong_digest(tmp_path, monkeypatch, capsys):
    source = tmp_path / 'document.pdf'
    data = _pdf(source)
    first_status, first = _main(monkeypatch, capsys, _message(source, data))
    assert first_status == 0, first
    second_status, second = _main(monkeypatch, capsys, _message(source, data))
    assert second_status == 0 and second == first
    bad = _message(source, data + b'altered')
    status, reply = _main(monkeypatch, capsys, bad)
    assert status == 2 and 'digest changed' in reply['error']
    assert source.read_bytes() == data
