"""Synthetic retained-output admission; not a Whisper inference test."""
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.audio import jobs
from carr_library.transcription_exports import export_results


@pytest.fixture
def retained(tmp_path):
    root = tmp_path / 'library'
    job = root / 'transcription-jobs' / ('a' * 32)
    results = job / 'results'
    (results / 'Українська').mkdir(parents=True)
    contents = {
        'txt': 'Вітаю. Hello!\n',
        'srt': '1\n00:00:00,000 --> 00:00:01,000\nВітаю. Hello!\n\n',
        'vtt': 'WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nВітаю. Hello!\n',
        'json': '{"segments":[{"start":0,"end":1,"text":"Вітаю. Hello!"}]}\n',
    }
    rows = []
    for fmt, text in contents.items():
        relative = 'Українська/clip.' + fmt
        raw = text.encode('utf-8')
        (results / relative).write_bytes(raw)
        rows.append(dict(path=relative, format=fmt, bytes=len(raw),
                         sha256=hashlib.sha256(raw).hexdigest()))
    summary = dict(outputs=rows, results_root=str(results), protocol='synthetic',
                   run_id='test-run', completion_sha256='1'*64, job_config_sha256='2'*64,
                   runtime_manifest_sha256='3'*64, model_sha256='4'*64)
    def completed(identity, *, cancelled):
        assert identity == job.name
        if cancelled():
            raise InterruptedError('Fixture stopped')
        return summary
    return SimpleNamespace(library_root=root, _job=lambda identity: job,
                           completed=completed), job.name, summary


@pytest.mark.parametrize('formats', [None, ('txt',), ('vtt', 'json')])
def test_exact_tree_and_selected_bytes(retained, tmp_path, formats):
    service, identity, summary = retained
    target = tmp_path / 'published'
    result = export_results(service, identity, target, formats=formats)
    selected = [r for r in summary['outputs'] if formats is None or r['format'] in formats]
    assert result['status'] == 'complete' and result['files'] == len(selected)
    expected = {'transcription-export.json'} | {'files/' + r['path'] for r in selected}
    assert {p.relative_to(target).as_posix() for p in target.rglob('*') if p.is_file()} == expected
    receipt = json.loads((target / 'transcription-export.json').read_text(encoding='utf-8'))
    assert receipt['outputs'] == selected and receipt['runtime_current_verified'] is False
    for row in selected:
        source = Path(summary['results_root']) / row['path']
        copied = target / 'files' / row['path']
        assert source.read_bytes() == copied.read_bytes()
        assert source.stat().st_nlink == copied.stat().st_nlink == 1


@pytest.mark.parametrize('kind', ['root-file', 'nested-file', 'empty-dir', 'missing',
                                  'renamed', 'file-as-dir', 'hardlink', 'symlink',
                                  'payload-rewrite', 'payload-replace', 'receipt-rewrite'])
def test_foreign_or_missing_entry_after_final_flush_is_never_published(
        retained, tmp_path, monkeypatch, kind):
    service, identity, summary = retained
    target = tmp_path / 'refused'
    sentinel = tmp_path / 'outside.txt'
    sentinel.write_bytes(b'outside data')
    original_sync, original_publish = jobs._sync_directory, jobs.publish_noreplace
    final_move, injected = [False], [False]

    def mutate(path):
        original_sync(path)
        path = Path(path)
        if not final_move[0] or not path.name.startswith('.transcription-export-') or injected[0]:
            return
        payload = path / 'files' / summary['outputs'][0]['path']
        if kind == 'root-file':
            (path / 'private.txt').write_bytes(b'not declared')
        elif kind == 'nested-file':
            (payload.parent / 'extra.txt').write_bytes(b'not declared')
        elif kind == 'empty-dir':
            (payload.parent / 'unexpected-directory').mkdir()
        elif kind == 'missing':
            payload.unlink()
        elif kind == 'renamed':
            payload.rename(payload.with_name('different.txt'))
        elif kind == 'file-as-dir':
            payload.unlink()
            payload.mkdir()
        elif kind == 'hardlink':
            payload.unlink()
            os.link(sentinel, payload)
        elif kind == 'payload-rewrite':
            previous = payload.stat()
            payload.write_bytes(b'X' * previous.st_size)
            if os.name != 'nt':
                os.utime(payload, ns=(previous.st_atime_ns, previous.st_mtime_ns))
        elif kind == 'payload-replace':
            replacement = payload.with_name('replacement')
            replacement.write_bytes(payload.read_bytes())
            os.replace(replacement, payload)
        elif kind == 'receipt-rewrite':
            receipt = path / 'transcription-export.json'
            raw = receipt.read_bytes()
            replaced = raw.replace(b'test-run', b'fake-run')
            assert len(replaced) == len(raw) and replaced != raw
            receipt.write_bytes(replaced)
        elif kind == 'symlink':
            payload.unlink()
            try:
                payload.symlink_to(sentinel)
            except OSError:
                pytest.skip('Symbolic-link creation is not permitted on this host')
        injected[0] = True

    def publish(source, destination, **kwargs):
        final_move[0] = Path(destination) == target
        try:
            return original_publish(source, destination, **kwargs)
        finally:
            final_move[0] = False

    monkeypatch.setattr(jobs, '_sync_directory', mutate)
    monkeypatch.setattr(jobs, 'publish_noreplace', publish)
    with pytest.raises(ValueError):
        export_results(service, identity, target)
    assert injected[0] and not target.exists()
    assert not list(tmp_path.glob('.transcription-export-*'))
    assert sentinel.read_bytes() == b'outside data' and sentinel.stat().st_nlink == 1
    for row in summary['outputs']:
        assert hashlib.sha256((Path(summary['results_root']) / row['path']).read_bytes()).hexdigest() == row['sha256']


def test_unlisted_entry_added_during_completion_recheck(retained, tmp_path, monkeypatch):
    service, identity, _ = retained
    completed, calls = service.completed, []
    def recheck(*args, **kwargs):
        result = completed(*args, **kwargs)
        calls.append(True)
        if len(calls) == 2:
            stage, = tmp_path.glob('.transcription-export-*')
            (stage / 'private.txt').write_bytes(b'not declared')
        return result
    monkeypatch.setattr(service, 'completed', recheck)
    with pytest.raises(ValueError, match='unexpected entry'):
        export_results(service, identity, tmp_path / 'refused')
    assert len(calls) == 2 and not (tmp_path / 'refused').exists()
    assert not list(tmp_path.glob('.transcription-export-*'))
