import hashlib
import io
import tarfile

import pytest

import extract_res05_soundfont as module


def ar_member(name, content):
    header = (f'{name + "/":16}{0:12}{0:6}{0:6}{"100644":8}{len(content):10}`\n').encode('ascii')
    return header + content + (b'\n' if len(content) % 2 else b'')


def ar_archive(*members):
    return b'!<arch>\n' + b''.join(ar_member(name, content) for name, content in members)


def tar_payload(entries):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode='w:xz') as archive:
        for name, data, kind in entries:
            info = tarfile.TarInfo(name)
            info.type = kind
            if kind == tarfile.REGTYPE:
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
            else:
                info.linkname = 'elsewhere'
                archive.addfile(info)
    return stream.getvalue()


@pytest.fixture
def assets(monkeypatch):
    data = {name: b'fixture-' + name.encode() for name in module.ASSETS}
    monkeypatch.setattr(module, 'ASSETS', {name: (len(value), hashlib.sha256(value).hexdigest()) for name, value in data.items()})
    return data


def test_odd_ar_padding_and_exact_payload():
    assert module.data_member(ar_archive(('debian-binary', b'abc'), ('data.tar.xz', b'payload'))) == b'payload'


@pytest.mark.parametrize('bad', [b'bad', ar_archive(('other', b'a')), ar_archive(('data.tar.xz', b'a'), ('data.tar.xz', b'b')), ar_archive(('data.tar.xz', b'a'))[:-1], ar_archive(('data.tar.xz', b'a'))[:-1] + b'x'])
def test_invalid_ar_rejected(bad):
    with pytest.raises(ValueError):
        module.data_member(bad)


def test_selected_members_only(assets):
    entries = [('./' + name, data, tarfile.REGTYPE) for name, data in assets.items()]
    entries.append(('../../foreign', b'ignored', tarfile.REGTYPE))
    assert module.reviewed_files(tar_payload(entries)) == assets


@pytest.mark.parametrize('problem', ['missing', 'duplicate', 'symlink', 'wrong_hash', 'wrong_size'])
def test_invalid_reviewed_asset_rejected(assets, problem):
    entries = [(name, data, tarfile.REGTYPE) for name, data in assets.items()]
    name, data, kind = entries[0]
    if problem == 'missing':
        entries.pop(0)
    elif problem == 'duplicate':
        entries.append(('./' + name, data, kind))
    elif problem == 'symlink':
        entries[0] = (name, data, tarfile.SYMTYPE)
    elif problem == 'wrong_hash':
        entries[0] = (name, b'x' * len(data), kind)
    else:
        entries[0] = (name, data + b'x', kind)
    with pytest.raises(ValueError):
        module.reviewed_files(tar_payload(entries))
