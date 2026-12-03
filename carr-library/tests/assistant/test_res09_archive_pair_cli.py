"""Standalone archive-report regression: no inference or actual model weights."""
import hashlib
import os
import sys
from pathlib import Path
import json
import zipfile

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import res09_argos_archive_evidence as audit
sys.path.pop(0)


def make_archive(path, direction):
    source, target, version, runtime = audit.CANDIDATES[direction]
    with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr('metadata.json', json.dumps(dict(from_code=source, to_code=target,
                  package_version=version, argos_version=runtime)))
        z.writestr('model/model.bin', b'synthetic weight')
        z.writestr('sentencepiece.model', b'synthetic tokenizer')
    return path


def pair(tmp_path):
    return [make_archive(tmp_path / (d + '.argosmodel'), d) for d in audit.CANDIDATES]


def args_for(paths, pinned):
    args = ['--en-uk', str(paths[0]), '--uk-en', str(paths[1])]
    if pinned:
        for direction, path in zip(audit.CANDIDATES, paths):
            args += ['--' + direction + '-sha256', hashlib.sha256(path.read_bytes()).hexdigest()]
    return args


@pytest.mark.parametrize('which', (0, 1))
@pytest.mark.parametrize('stage', ('en-uk', 'uk-en'))
@pytest.mark.parametrize('mutation', ('replace_same', 'modify', 'remove', 'directory', 'rewrite_zip', 'mtime'))
@pytest.mark.parametrize('pinned', (False, True))
def test_standalone_pair_must_not_publish_stale_archive(tmp_path, monkeypatch, capsys, which, stage, mutation, pinned):
    paths = pair(tmp_path)
    args = args_for(paths, pinned)
    path = paths[which]
    original = audit.inspect_archive
    def inspect(p, direction, pin):
        result = original(p, direction, pin)
        if direction == stage:
            if mutation == 'replace_same':
                replacement = path.with_suffix('.replacement')
                replacement.write_bytes(path.read_bytes())
                os.replace(replacement, path)
            elif mutation == 'modify':
                data = path.read_bytes()
                path.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
            elif mutation == 'remove':
                path.unlink()
            elif mutation == 'directory':
                path.unlink()
                path.mkdir()
            elif mutation == 'rewrite_zip':
                with zipfile.ZipFile(path, 'a') as z:
                    z.comment = b'changed during paired audit'
            else:
                before = path.stat()
                os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 2_000_000_000))
        return result
    monkeypatch.setattr(audit, 'inspect_archive', inspect)
    with pytest.raises(SystemExit) as exc:
        audit.main(args)
    assert exc.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == ''
    assert 'qualification failed' in captured.err


@pytest.mark.parametrize('pinned', (False, True))
def test_standalone_pair_success(tmp_path, capsys, pinned):
    paths = pair(tmp_path)
    assert audit.main(args_for(paths, pinned)) == 0
    result = json.loads(capsys.readouterr().out)
    assert [row['direction'] for row in result['packages']] == list(audit.CANDIDATES)
    assert [row['archive_sha256'] for row in result['packages']] == [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths]
    assert all(row['inference'] == 'NOT_RUN' for row in result['packages'])
    assert all(row['archive_identity'] == ('PIN_MATCH' if pinned else 'MEASURED_UNPINNED') for row in result['packages'])


@pytest.mark.parametrize('kind', ('same_path', 'hardlink', 'parent_alias', 'network'))
def test_standalone_pair_selection(tmp_path, capsys, kind):
    paths = pair(tmp_path)
    if kind == 'same_path':
        paths[1] = paths[0]
    elif kind == 'hardlink':
        paths[1].unlink()
        try:
            os.link(paths[0], paths[1])
        except OSError:
            pytest.skip('Creating hard links is not permitted.')
    elif kind == 'parent_alias':
        (tmp_path / 'alias').mkdir()
        paths[1] = tmp_path / 'alias' / '..' / paths[1].name
    else:
        paths[1] = '//host/share/model.argosmodel'
    with pytest.raises(SystemExit) as exc:
        audit.main(args_for(paths, False))
    assert exc.value.code == 2
    captured = capsys.readouterr()
    assert not captured.out
    assert 'qualification failed' in captured.err
