"""Synthetic same-size archive edits with all identity timestamps held fixed."""
import zipfile
from types import SimpleNamespace

import pytest

from tests.assistant.test_res09_archive_pair_cli import audit, args_for, pair


def stable_metadata(monkeypatch, paths):
    for path in paths:
        with zipfile.ZipFile(path, 'a') as archive:
            archive.comment = b'A'
    original_identity = audit.identity
    monkeypatch.setattr(audit, 'identity', lambda info: original_identity(info)[:4] + (0, 0))
    monkeypatch.setattr(audit, '_native_metadata', SimpleNamespace(
        identity_timestamp_ns=lambda info: 0, stream_change_time=lambda stream: 1))


def edit_comment(path):
    data = path.read_bytes()
    assert data.endswith(b'A')
    path.write_bytes(data[:-1] + b'B')
    assert path.stat().st_size == len(data)
    with zipfile.ZipFile(path) as archive:
        assert archive.comment == b'B'
        assert archive.testzip() is None


@pytest.mark.parametrize('which', (0, 1))
@pytest.mark.parametrize('stage', ('en-uk', 'uk-en'))
@pytest.mark.parametrize('pinned', (False, True))
def test_pair_rejects_content_change_despite_stable_metadata(tmp_path, monkeypatch, capsys, which, stage, pinned):
    paths = pair(tmp_path)
    stable_metadata(monkeypatch, paths)
    args = args_for(paths, pinned)
    original = audit.inspect_archive

    def inspect(path, direction, pin):
        row = original(path, direction, pin)
        if direction == stage:
            edit_comment(paths[which])
        return row

    monkeypatch.setattr(audit, 'inspect_archive', inspect)
    with pytest.raises(SystemExit) as exc:
        audit.main(args)
    assert exc.value.code == 2
    captured = capsys.readouterr()
    assert not captured.out
    assert 'qualification failed' in captured.err


@pytest.mark.parametrize('which', (0, 1))
@pytest.mark.parametrize('pinned', (False, True))
def test_pair_rechecks_content_after_report_serialization(tmp_path, monkeypatch, capsys, which, pinned):
    paths = pair(tmp_path)
    stable_metadata(monkeypatch, paths)
    args = args_for(paths, pinned)
    original = audit.json.dumps

    def dumps(value, *a, **kw):
        result = original(value, *a, **kw)
        if isinstance(value, dict) and value.get('schema') == 'res09-argos-archive-evidence/1':
            edit_comment(paths[which])
        return result

    monkeypatch.setattr(audit.json, 'dumps', dumps)
    with pytest.raises(SystemExit) as exc:
        audit.main(args)
    assert exc.value.code == 2
    assert not capsys.readouterr().out
