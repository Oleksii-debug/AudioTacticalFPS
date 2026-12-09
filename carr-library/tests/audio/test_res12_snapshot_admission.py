import hashlib
import io
import json
import zipfile

import pytest
from carr_library.audio import backup
from carr_library.audio.jobs import RenderCancelled


def make_archive(*, changes=None, alias=None, compression=zipfile.ZIP_STORED):
    payloads = {'studio/project.json': b'{}', 'audio/assets/Голос.wav': b'pcm'}
    manifest = dict(kind='audio-studio-snapshot', version=1, project_id='1' * 32,
                    files=[dict(path=name, size=len(data), sha256=hashlib.sha256(data).hexdigest())
                           for name, data in payloads.items()], total_bytes=5,
                    include_cache=True, include_audio=True, limitations=['local'])
    manifest.update(changes or {})
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', compression=compression) as archive:
        for name, data in payloads.items():
            archive.writestr(name + ('X' if alias == name else ''), data)
        archive.writestr('manifest.json' + ('X' if alias == 'manifest.json' else ''), json.dumps(manifest))
    raw = buffer.getvalue()
    if alias:
        raw = raw.replace(alias.encode() + b'X', alias.encode() + b'\x00')
    return zipfile.ZipFile(io.BytesIO(raw))


@pytest.mark.parametrize('compression', [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
def test_valid_unicode(compression):
    with make_archive(compression=compression) as archive:
        manifest, records = backup._archive_manifest(archive, byte_budget=5, file_budget=2)
        assert manifest['total_bytes'] == 5
        assert set(records) == {'studio/project.json', 'audio/assets/Голос.wav'}
        for name, record in records.items():
            assert hashlib.sha256(archive.read(name)).hexdigest() == record['sha256']


@pytest.mark.parametrize('alias', ['manifest.json', 'studio/project.json', 'audio/assets/Голос.wav'])
def test_raw_name_alias(alias):
    with make_archive(alias=alias) as archive:
        assert archive.getinfo(alias).orig_filename != archive.getinfo(alias).filename
        with pytest.raises(ValueError, match='ambiguous'):
            backup._archive_manifest(archive, byte_budget=5, file_budget=2)


@pytest.mark.parametrize('changes', [dict(project_id='x'), dict(project_id=None),
                                    dict(project_id='A' * 32), dict(limitations=None),
                                    dict(limitations={}), dict(limitations=[42])])
def test_invalid_manifest_metadata(changes):
    with make_archive(changes=changes) as archive:
        with pytest.raises(ValueError, match='manifest'):
            backup._archive_manifest(archive, byte_budget=5, file_budget=2)


@pytest.mark.parametrize('stop_at', [1, 2, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13])
def test_cancellation_at_admission_boundaries(stop_at):
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls >= stop_at
    with make_archive() as archive:
        with pytest.raises(RenderCancelled):
            backup._archive_manifest(archive, byte_budget=5, file_budget=2, cancelled=cancelled)
    assert calls == stop_at


def test_cancelled_before_archive_access(monkeypatch):
    with make_archive() as archive:
        def unexpected():
            pytest.fail('Archive inventory accessed after cancellation')
        monkeypatch.setattr(archive, 'infolist', unexpected)
        with pytest.raises(RenderCancelled):
            backup._archive_manifest(archive, byte_budget=5, file_budget=2, cancelled=lambda: True)


def test_reject_declared_budget_before_record_validation(monkeypatch):
    with make_archive(changes=dict(total_bytes=6)) as archive:
        def unexpected(_):
            pytest.fail('Record processed despite already excessive declared total')
        monkeypatch.setattr(backup, '_member', unexpected)
        with pytest.raises(ValueError, match='budget'):
            backup._archive_manifest(archive, byte_budget=5, file_budget=2)


def test_reject_underdeclared_total_before_next_record(monkeypatch):
    calls = []
    original = backup._member
    def observe(name):
        calls.append(name)
        return original(name)
    monkeypatch.setattr(backup, '_member', observe)
    with make_archive(changes=dict(total_bytes=1)) as archive:
        with pytest.raises(ValueError, match='budget'):
            backup._archive_manifest(archive, byte_budget=5, file_budget=2)
    assert calls == ['studio/project.json']
