"""Paired archive admission, simulated native freshness, and final report boundary."""
import os
from types import SimpleNamespace

import pytest

from tests.assistant.test_res09_archive_pair_cli import audit, args_for, pair


@pytest.mark.parametrize('which', (0, 1))
@pytest.mark.parametrize('pinned', (False, True))
def test_restored_mtime_rejected_with_windows_stat_semantics(tmp_path, monkeypatch, capsys, which, pinned):
    paths = pair(tmp_path)
    args = args_for(paths, pinned)
    path = paths[which]
    before = path.stat()
    stamps = {p.stat().st_ino: 1 for p in paths}
    native = SimpleNamespace(identity_timestamp_ns=lambda info: info.st_ctime_ns,
                             stream_change_time=lambda stream: stamps[os.fstat(stream.fileno()).st_ino])
    monkeypatch.setattr(audit, '_native_metadata', native, raising=False)
    original_identity = audit.identity
    monkeypatch.setattr(audit, 'identity', lambda info: original_identity(info)[:-1] + (0,))
    original = audit.inspect_archive

    def inspect(p, direction, pin):
        result = original(p, direction, pin)
        if p == path:
            data = path.read_bytes()
            path.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
            assert path.stat().st_mtime_ns == before.st_mtime_ns
            stamps[before.st_ino] += 1
        return result

    monkeypatch.setattr(audit, 'inspect_archive', inspect)
    with pytest.raises(SystemExit) as exc:
        audit.main(args)
    assert exc.value.code == 2
    captured = capsys.readouterr()
    assert not captured.out
    assert 'qualification failed' in captured.err


@pytest.mark.parametrize('which', (0, 1))
def test_archive_changed_during_report_serialization(tmp_path, monkeypatch, capsys, which):
    paths = pair(tmp_path)
    args = args_for(paths, True)
    original = audit.json.dumps

    def dumps(value, *a, **kw):
        result = original(value, *a, **kw)
        if isinstance(value, dict) and value.get('schema') == 'res09-argos-archive-evidence/1':
            path = paths[which]
            before = path.stat()
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 2_000_000_000))
        return result

    monkeypatch.setattr(audit.json, 'dumps', dumps)
    with pytest.raises(SystemExit) as exc:
        audit.main(args)
    assert exc.value.code == 2
    assert not capsys.readouterr().out


@pytest.mark.parametrize('kind', ('same_path', 'hardlink'))
def test_distinct_archive_rejection_precedes_inspection(tmp_path, monkeypatch, capsys, kind):
    paths = pair(tmp_path)
    if kind == 'same_path':
        paths[1] = paths[0]
    else:
        paths[1].unlink()
        try:
            os.link(paths[0], paths[1])
        except OSError:
            pytest.skip('Creating hard links is not permitted.')
    monkeypatch.setattr(audit, 'inspect_archive', lambda *args: pytest.fail('Archive inspection started.'))
    with pytest.raises(SystemExit) as exc:
        audit.main(args_for(paths, False))
    assert exc.value.code == 2
    assert not capsys.readouterr().out


@pytest.mark.parametrize('kind', ('failure', 'changing'))
def test_native_snapshot_is_fail_closed(tmp_path, monkeypatch, capsys, kind):
    paths = pair(tmp_path)
    calls = []

    def change_time(stream):
        if kind == 'failure':
            raise OSError('Native metadata unavailable')
        calls.append(stream.fileno())
        return len(calls)

    native = SimpleNamespace(identity_timestamp_ns=lambda info: info.st_ctime_ns,
                             stream_change_time=change_time)
    monkeypatch.setattr(audit, '_native_metadata', native, raising=False)
    with pytest.raises(SystemExit) as exc:
        audit.main(args_for(paths, False))
    assert exc.value.code == 2
    assert not capsys.readouterr().out


def test_invalid_second_path_rejected_before_touching_first(tmp_path, monkeypatch, capsys):
    paths = pair(tmp_path)
    paths[1] = '//host/share/model.argosmodel'
    monkeypatch.setattr(audit, 'selected_stat', lambda *args: pytest.fail('Archive selection started.'))
    with pytest.raises(SystemExit) as exc:
        audit.main(args_for(paths, False))
    assert exc.value.code == 2
    assert not capsys.readouterr().out


def test_identity_uses_shared_path_handle_timestamp(monkeypatch):
    native = SimpleNamespace(identity_timestamp_ns=lambda info: info.st_birthtime_ns)
    monkeypatch.setattr(audit, '_native_metadata', native, raising=False)
    common = dict(st_dev=1, st_ino=2, st_mode=3, st_size=4, st_mtime_ns=5, st_birthtime_ns=6)
    assert audit.identity(SimpleNamespace(**common, st_ctime_ns=6)) == audit.identity(
        SimpleNamespace(**common, st_ctime_ns=7))
