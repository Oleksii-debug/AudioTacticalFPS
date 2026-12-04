"""Synthetic archives and actual filesystem receipts; no model inference."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import zipfile

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import res09_argos_installed_evidence as audit
import res09_argos_archive_evidence as archive_audit
from res09_argos_archive_evidence import CANDIDATES, inspect_archive
sys.path.pop(0)


ASSETS = ('metadata.json', 'model/model.bin', 'model/config.json',
          'model/shared_vocabulary.json', 'sentencepiece.model',
          'README.md', 'LICENSE', 'minisbd/model.onnx')


def package(tmp_path, direction, compression=zipfile.ZIP_DEFLATED):
    source, target, version, runtime = CANDIDATES[direction]
    files = {name: (direction + ':' + name).encode() for name in ASSETS}
    files['metadata.json'] = json.dumps(dict(from_code=source, to_code=target,
        package_version=version, argos_version=runtime)).encode()
    root = tmp_path / direction
    archive = tmp_path / (direction + '.argosmodel')
    with zipfile.ZipFile(archive, 'w', compression=compression) as z:
        for name, value in files.items():
            z.writestr(direction + '/' + name, value)
    for name, value in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value)
    return archive, root, files


@pytest.mark.parametrize('direction', CANDIDATES)
@pytest.mark.parametrize('compression', (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED))
@pytest.mark.parametrize('pinned', (False, True))
def test_exact_tree(tmp_path, direction, compression, pinned):
    archive, root, files = package(tmp_path, direction, compression)
    pin = hashlib.sha256(archive.read_bytes()).hexdigest() if pinned else None
    (root / 'empty').mkdir()
    before = audit.scan(root)
    report, _ = audit.verify_tree(root, inspect_archive(archive, direction, pin))
    assert report['status'] == 'SELECTED_TREE_MATCH'
    assert report['files'] == len(files)
    assert report['bytes'] == sum(map(len, files.values()))
    assert report['archive_identity'] == ('PIN_MATCH' if pinned else 'MEASURED_UNPINNED')
    assert audit.scan(root) == before
    assert {row['path']: row['sha256'] for row in report['member_evidence']} == {
        k: hashlib.sha256(v).hexdigest() for k, v in files.items()}


@pytest.mark.parametrize('direction', CANDIDATES)
def test_exact_tree_with_windows_directory_entry_metadata(tmp_path, monkeypatch, direction):
    archive, root, files = package(tmp_path, direction)
    original_scandir = os.scandir

    @contextmanager
    def windows_scandir(folder):
        with original_scandir(folder) as entries:
            wrapped = []
            for entry in entries:
                actual = entry.stat(follow_symlinks=False)
                fields = {name: getattr(actual, name) for name in dir(actual)
                          if name.startswith('st_')}
                # Windows DirEntry.stat omits these identities even though
                # lstat/fstat expose them for the same unchanged files.
                fields.update(st_dev=0, st_ino=0, st_nlink=0)
                cached = SimpleNamespace(**fields)
                wrapped.append(SimpleNamespace(path=entry.path,
                    stat=lambda *, follow_symlinks=True, value=cached: value))
            yield wrapped

    monkeypatch.setattr(audit.os, 'scandir', windows_scandir)
    report, (_, nodes) = audit.verify_tree(root, inspect_archive(archive, direction))
    assert report['status'] == 'SELECTED_TREE_MATCH'
    assert report['files'] == len(files)
    assert nodes == {path: audit.identity(path.lstat()) for path in nodes}


@pytest.mark.parametrize('direction', CANDIDATES)
@pytest.mark.parametrize('asset', ASSETS)
@pytest.mark.parametrize('mutation', ('missing', 'append', 'truncate', 'same_size', 'rename', 'directory'))
def test_changed_asset(tmp_path, direction, asset, mutation):
    archive, root, files = package(tmp_path, direction)
    expected = inspect_archive(archive, direction)
    path = root / asset
    value = files[asset]
    if mutation == 'missing':
        path.unlink()
    elif mutation == 'append':
        path.write_bytes(value + b'!')
    elif mutation == 'truncate':
        path.write_bytes(value[:-1])
    elif mutation == 'same_size':
        path.write_bytes(bytes([value[0] ^ 1]) + value[1:])
    elif mutation == 'rename':
        path.rename(path.with_name(path.name + '.old'))
    else:
        path.unlink()
        path.mkdir()
    with pytest.raises(ValueError):
        audit.verify_tree(root, expected)


@pytest.mark.parametrize('direction', CANDIDATES)
@pytest.mark.parametrize('asset', ASSETS)
def test_linked_asset(tmp_path, direction, asset):
    archive, root, files = package(tmp_path, direction)
    target = tmp_path / 'outside'
    target.write_bytes(files[asset])
    path = root / asset
    path.unlink()
    try:
        path.symlink_to(target)
    except OSError:
        pytest.skip('Creating symbolic links is not permitted.')
    with pytest.raises(ValueError, match='Linked'):
        audit.verify_tree(root, inspect_archive(archive, direction))


@pytest.mark.parametrize('direction', CANDIDATES)
@pytest.mark.parametrize('name', ('stale.bin', 'model/old.bin', 'LICENSE.old', 'README.MD',
                                  'model/CON.txt', 'model/LPT¹', 'model/extra.', 'model/extra '))
def test_extra_file(tmp_path, direction, name):
    archive, root, _ = package(tmp_path, direction)
    path = root / name
    if path.exists():
        pytest.skip('Filesystem aliases this name.')
    try:
        path.write_bytes(b'extra')
    except OSError:
        pytest.skip('Filesystem rejects this name.')
    with pytest.raises(ValueError):
        audit.verify_tree(root, inspect_archive(archive, direction))


@pytest.mark.parametrize('direction', CANDIDATES)
@pytest.mark.parametrize('kind', ('root', 'ancestor', 'subdirectory'))
def test_linked_directory(tmp_path, direction, kind):
    archive, root, _ = package(tmp_path, direction)
    try:
        if kind == 'root':
            link = tmp_path / 'alias'
            link.symlink_to(root, target_is_directory=True)
            root = link
        elif kind == 'ancestor':
            link = tmp_path / 'alias'
            link.symlink_to(tmp_path, target_is_directory=True)
            root = link / direction
        else:
            (root / 'alias').symlink_to(root / 'model', target_is_directory=True)
    except OSError:
        pytest.skip('Creating symbolic links is not permitted.')
    with pytest.raises(ValueError, match='Linked'):
        audit.verify_tree(root, inspect_archive(archive, direction))


@pytest.mark.parametrize('direction', CANDIDATES)
@pytest.mark.parametrize('asset', ASSETS)
def test_file_changed_after_hash(tmp_path, monkeypatch, direction, asset):
    archive, root, files = package(tmp_path, direction)
    expected = inspect_archive(archive, direction)
    original = audit.verify_member
    def mutate(path, row, before):
        original(path, row, before)
        if path == root / asset:
            path.write_bytes(files[asset] + b'!')
    monkeypatch.setattr(audit, 'verify_member', mutate)
    with pytest.raises(ValueError, match='tree changed'):
        audit.verify_tree(root, expected)


@pytest.mark.parametrize('direction', CANDIDATES)
@pytest.mark.parametrize('asset', ASSETS)
def test_file_replaced_before_open(tmp_path, monkeypatch, direction, asset):
    archive, root, files = package(tmp_path, direction)
    expected = inspect_archive(archive, direction)
    original = audit.selected_stat
    def replace(path):
        info = original(path)
        if path == root / asset:
            other = path.with_name(path.name + '.tmp')
            other.write_bytes(files[asset])
            os.replace(other, path)
        return info
    monkeypatch.setattr(audit, 'selected_stat', replace)
    with pytest.raises(ValueError, match='changed before hashing'):
        audit.verify_tree(root, expected)


@pytest.mark.parametrize('direction', CANDIDATES)
def test_tree_limit(tmp_path, monkeypatch, direction):
    archive, root, _ = package(tmp_path, direction)
    expected = inspect_archive(archive, direction)
    monkeypatch.setattr(audit, 'MAX_FILES', 3)
    with pytest.raises(ValueError, match='entry limit'):
        audit.verify_tree(root, expected)


@pytest.mark.parametrize('direction', CANDIDATES)
@pytest.mark.parametrize('mutation', ('extra', 'remove', 'replace_root'))
def test_tree_changed_after_last_hash(tmp_path, monkeypatch, direction, mutation):
    archive, root, _ = package(tmp_path, direction)
    expected = inspect_archive(archive, direction)
    original = audit.verify_member
    def mutate(path, row, before):
        original(path, row, before)
        if row['path'] == sorted(ASSETS)[-1]:
            if mutation == 'extra':
                (root / 'unexpected').write_bytes(b'!')
            elif mutation == 'remove':
                path.unlink()
            else:
                root.rename(root.with_name('old'))
                root.mkdir()
    monkeypatch.setattr(audit, 'verify_member', mutate)
    with pytest.raises(ValueError, match='tree changed'):
        audit.verify_tree(root, expected)


def pair(tmp_path):
    en, er, _ = package(tmp_path, 'en-uk')
    uk, ur, _ = package(tmp_path, 'uk-en')
    return en, uk, er, ur


def test_two_directions(tmp_path):
    report = audit.run(*pair(tmp_path))
    assert [row['direction'] for row in report['packages']] == ['en-uk', 'uk-en']
    assert report['runtime_discovery'] == 'NOT_RUN'
    assert report['server_loaded_weights'] == 'NOT_ATTESTED'
    assert report['inference'] == 'NOT_RUN'
    assert report['distribution'] == 'NOT_CLEARED'
    assert report['rights'] == 'REVIEW_REQUIRED'


@pytest.mark.parametrize('kind', ('same', 'nested', 'reverse_nested', 'swapped', 'bad_en_pin', 'bad_uk_pin'))
def test_invalid_pair(tmp_path, kind):
    en, uk, er, ur = pair(tmp_path)
    args = [en, uk, er, ur, None, None]
    if kind == 'same':
        args[3] = er
    elif kind == 'nested':
        args[3] = er / 'model'
    elif kind == 'reverse_nested':
        args[2] = ur / 'model'
    elif kind == 'swapped':
        args[2:4] = [ur, er]
    elif kind == 'bad_en_pin':
        args[4] = '0' * 64
    else:
        args[5] = '0' * 64
    with pytest.raises(ValueError):
        audit.run(*args)


@pytest.mark.parametrize('kind', ('archive', 'second_tree'))
def test_combined_snapshot(tmp_path, monkeypatch, kind):
    en, uk, er, ur = pair(tmp_path)
    if kind == 'archive':
        original = audit.inspect_archive
        def mutate(path, direction, pin):
            report = original(path, direction, pin)
            if direction == 'uk-en':
                er.rename(er.with_name('old'))
                er.mkdir()
            return report
        monkeypatch.setattr(audit, 'inspect_archive', mutate)
    else:
        original = audit.verify_tree
        def mutate(root, archive, **kwargs):
            result = original(root, archive, **kwargs)
            if root == ur:
                (er / 'model/model.bin').write_bytes(b'new')
            return result
        monkeypatch.setattr(audit, 'verify_tree', mutate)
    with pytest.raises(ValueError, match='changed'):
        audit.run(en, uk, er, ur)


@pytest.mark.parametrize('value', ('//host/share', r'\\host\share', '../model', 'a/../b'))
def test_local_root(value):
    with pytest.raises(ValueError, match='explicit local'):
        audit.local_root(value)


@pytest.mark.parametrize('fail', (False, True))
def test_cli_atomic_report(tmp_path, fail):
    en, uk, er, ur = pair(tmp_path)
    if fail:
        (ur / 'model/model.bin').write_bytes(b'bad')
    result = subprocess.run([sys.executable, str(SCRIPTS / 'res09_argos_installed_evidence.py'),
        '--en-uk', str(en), '--uk-en', str(uk), '--en-uk-installed', str(er),
        '--uk-en-installed', str(ur)], capture_output=True, text=True, timeout=30)
    if fail:
        assert result.returncode == 2 and not result.stdout
        assert 'qualification failed' in result.stderr
    else:
        assert result.returncode == 0 and not result.stderr
        assert len(json.loads(result.stdout)['packages']) == 2


@pytest.mark.parametrize('direction', CANDIDATES)
def test_fifo(tmp_path, direction):
    if not hasattr(os, 'mkfifo'):
        pytest.skip('FIFO not available on this platform.')
    archive, root, _ = package(tmp_path, direction)
    path = root / 'model/model.bin'
    path.unlink()
    os.mkfifo(path)
    with pytest.raises(ValueError, match='non-regular'):
        audit.verify_tree(root, inspect_archive(archive, direction))


@pytest.mark.parametrize('direction', CANDIDATES)
def test_directory_case_alias(tmp_path, direction):
    archive, root, _ = package(tmp_path, direction)
    if (root / 'MODEL').exists():
        pytest.skip('Case-insensitive filesystem.')
    (root / 'MODEL').mkdir()
    with pytest.raises(ValueError, match='Case-colliding'):
        audit.verify_tree(root, inspect_archive(archive, direction))


@pytest.mark.parametrize('direction', CANDIDATES)
def test_mutation_during_hash(tmp_path, monkeypatch, direction):
    # Exercise every member with a same-size write after its first digest,
    # including the final member. Simulate coalesced Windows timestamps on
    # every host instead of depending on filesystem timing.
    for index, asset in enumerate(ASSETS):
        folder = tmp_path / str(index)
        folder.mkdir()
        archive, root, files = package(folder, direction)
        expected = inspect_archive(archive, direction)
        original = audit.file_digest
        path = root / asset
        changed = False
        with monkeypatch.context() as patch:
            blind_write_timestamps(patch)
            def mutate(stream, maximum):
                nonlocal changed
                result = original(stream, maximum)
                if Path(stream.name) == path and not changed:
                    rewrite_same_size(path)
                    changed = True
                return result
            patch.setattr(audit, 'file_digest', mutate)
            with pytest.raises(ValueError, match='digest or identity'):
                audit.verify_tree(root, expected)
        assert changed, asset
        assert path.read_bytes() != files[asset]


@pytest.mark.parametrize('direction', CANDIDATES)
@pytest.mark.parametrize('mutate_after_digest', (False, True))
def test_held_native_change_time_with_blind_stat(
        tmp_path, monkeypatch, direction, mutate_after_digest):
    archive, root, files = package(tmp_path, direction)
    expected = inspect_archive(archive, direction)
    target = root / 'model/model.bin'
    before = target.stat()
    original_identity, original_digest = audit.identity, audit.file_digest
    baseline = original_identity(before)
    changed, observations = False, []

    def blind_identity(info):
        value = original_identity(info)
        return baseline if value[:2] == baseline[:2] else value

    def native_change_time(stream):
        assert not stream.closed
        if Path(stream.name) == target:
            observations.append((id(stream), stream.fileno()))
            return 101 if changed else 100
        return 100

    def digest_then_write(stream, maximum):
        nonlocal changed
        result = original_digest(stream, maximum)
        if mutate_after_digest and Path(stream.name) == target:
            value = files['model/model.bin']
            target.write_bytes(bytes([value[0] ^ 1]) + value[1:])
            os.utime(target, ns=(before.st_atime_ns, before.st_mtime_ns))
            changed = True
        return result

    monkeypatch.setattr(audit, 'identity', blind_identity)
    monkeypatch.setattr(archive_audit._native_metadata, 'stream_change_time', native_change_time)
    monkeypatch.setattr(audit, 'file_digest', digest_then_write)
    if mutate_after_digest:
        with pytest.raises(ValueError, match='digest or identity'):
            audit.verify_tree(root, expected)
    else:
        report, _ = audit.verify_tree(root, expected)
        assert report['status'] == 'SELECTED_TREE_MATCH'
    # A rejected first read stops immediately. Successful standalone audits
    # re-open every member for a second content-verification round.
    assert len(observations) == (2 if mutate_after_digest else 4)
    for before_read, after_read in zip(observations[::2], observations[1::2]):
        assert before_read == after_read
    assert changed == mutate_after_digest
    assert audit.identity(target.stat()) == baseline
    assert target.read_bytes() == (
        bytes([files['model/model.bin'][0] ^ 1]) + files['model/model.bin'][1:]
        if mutate_after_digest else files['model/model.bin'])


@pytest.mark.parametrize('direction', CANDIDATES)
@pytest.mark.parametrize('mutate_after_digest', (False, True))
def test_member_content_rechecked_when_all_metadata_is_blind(
        tmp_path, monkeypatch, direction, mutate_after_digest):
    archive, root, files = package(tmp_path, direction)
    expected = inspect_archive(archive, direction)
    target = root / 'model/model.bin'
    before = target.stat()
    original_identity, original_digest = audit.identity, audit.file_digest
    baseline = original_identity(before)
    changed = False

    def blind_identity(info):
        value = original_identity(info)
        return baseline if value[:2] == baseline[:2] else value

    def digest_then_write(stream, maximum):
        nonlocal changed
        result = original_digest(stream, maximum)
        if mutate_after_digest and not changed and Path(stream.name) == target:
            value = files['model/model.bin']
            target.write_bytes(bytes([value[0] ^ 1]) + value[1:])
            os.utime(target, ns=(before.st_atime_ns, before.st_mtime_ns))
            changed = True
        return result

    monkeypatch.setattr(audit, 'identity', blind_identity)
    monkeypatch.setattr(
        archive_audit._native_metadata, 'stream_change_time', lambda stream: 100)
    monkeypatch.setattr(audit, 'file_digest', digest_then_write)
    if mutate_after_digest:
        with pytest.raises(ValueError, match='digest or identity'):
            audit.verify_tree(root, expected)
    else:
        report, _ = audit.verify_tree(root, expected)
        assert report['status'] == 'SELECTED_TREE_MATCH'
    assert changed == mutate_after_digest
    assert audit.identity(target.stat()) == baseline
    assert target.read_bytes() == (
        bytes([files['model/model.bin'][0] ^ 1]) + files['model/model.bin'][1:]
        if mutate_after_digest else files['model/model.bin'])

@pytest.mark.parametrize('direction', CANDIDATES)
def test_invalid_unicode_directory(tmp_path, direction):
    if os.name == 'nt':
        pytest.skip('POSIX byte-name test.')
    archive, root, _ = package(tmp_path, direction)
    os.mkdir(os.fsencode(root) + b'/\xff')
    with pytest.raises(UnicodeError):
        audit.verify_tree(root, inspect_archive(archive, direction))


def test_two_valid_pins(tmp_path):
    en, uk, er, ur = pair(tmp_path)
    pins = [hashlib.sha256(path.read_bytes()).hexdigest() for path in (en, uk)]
    report = audit.run(en, uk, er, ur, *pins)
    assert [row['archive_sha256'] for row in report['packages']] == pins
    assert all(row['archive_identity'] == 'PIN_MATCH' for row in report['packages'])
    assert all(row['reviewed_index_commit'] == 'ff90de60728f7c1338ff6b75974e4c89b2442d22'
               for row in report['packages'])


@pytest.mark.parametrize('which', (0, 1))
@pytest.mark.parametrize('stage', ('first_archive', 'second_archive', 'first_tree', 'second_tree'))
@pytest.mark.parametrize('mutation', ('replace', 'modify', 'remove', 'link',
    'replace_different', 'truncate', 'directory', 'fifo', 'mtime', 'chmod',
    'restore_mtime', 'valid_zip_rewrite', 'hardlink'))
@pytest.mark.parametrize('pinned', (False, True))
def test_archive_changes_before_combined_report(tmp_path, monkeypatch, which, stage, mutation, pinned):
    en, uk, er, ur = pair(tmp_path)
    archives = (en, uk)
    pins = [hashlib.sha256(p.read_bytes()).hexdigest() if pinned else None for p in archives]
    path = archives[which]
    def mutate():
        data = path.read_bytes()
        changed = data[:-1] + bytes([data[-1] ^ 1])
        if mutation in ('replace', 'replace_different'):
            other = path.with_suffix('.replacement')
            other.write_bytes(data if mutation == 'replace' else changed)
            os.replace(other, path)
        elif mutation == 'modify':
            path.write_bytes(changed)
        elif mutation == 'remove':
            path.unlink()
        elif mutation == 'truncate':
            path.write_bytes(data[:len(data) // 2])
        elif mutation == 'directory':
            path.unlink()
            path.mkdir()
        elif mutation == 'fifo':
            if not hasattr(os, 'mkfifo'):
                pytest.skip('FIFO not available on this platform.')
            path.unlink()
            os.mkfifo(path)
        elif mutation == 'mtime':
            info = path.stat()
            os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns + 2_000_000_000))
        elif mutation == 'chmod':
            before = path.stat()
            path.chmod(before.st_mode ^ 0o100)
            if audit.identity(path.stat()) == audit.identity(before):
                pytest.skip('Filesystem does not expose the requested mode change.')
        elif mutation == 'restore_mtime':
            info = path.stat()
            path.write_bytes(changed)
            os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
        elif mutation == 'valid_zip_rewrite':
            with zipfile.ZipFile(path, 'a') as z:
                z.comment = b'changed archive identity, same package members'
        elif mutation == 'hardlink':
            other = path.with_suffix('.hardlink-target')
            other.write_bytes(data)
            path.unlink()
            try:
                os.link(other, path)
            except OSError:
                pytest.skip('Creating hard links is not permitted.')
        else:
            other = path.with_suffix('.alias-target')
            path.rename(other)
            try:
                path.symlink_to(other)
            except OSError:
                pytest.skip('Creating symbolic links is not permitted.')
    original_archive, original_tree = audit.inspect_archive, audit.verify_tree
    def inspect(path, direction, pin):
        result = original_archive(path, direction, pin)
        if stage == ('first_archive' if direction == 'en-uk' else 'second_archive'):
            mutate()
        return result
    def verify(root, archive, **kwargs):
        result = original_tree(root, archive, **kwargs)
        if stage == ('first_tree' if root == er else 'second_tree'):
            mutate()
        return result
    monkeypatch.setattr(audit, 'inspect_archive', inspect)
    monkeypatch.setattr(audit, 'verify_tree', verify)
    with pytest.raises((OSError, ValueError, zipfile.BadZipFile)):
        audit.run(en, uk, er, ur, *pins)


@pytest.mark.parametrize('which', (0, 1))
@pytest.mark.parametrize('stage', ('first_archive', 'second_archive', 'first_tree', 'second_tree'))
@pytest.mark.parametrize('pinned', (False, True))
def test_restored_mtime_rejected_with_windows_stat_semantics(tmp_path, monkeypatch,
                                                          which, stage, pinned):
    # CPython 3.11 Windows stat exposes creation time as ctime. Keep that
    # metadata stable while a separate native query observes the real write.
    original_identity = audit.identity
    creation_times = {}
    def windows_identity(info):
        value = original_identity(info)
        created = creation_times.setdefault(value[:2], value[-1])
        return (*value[:-1], created)
    native_query = archive_audit._native_metadata.stream_change_time
    def change_time(stream):
        return (native_query(stream) if os.name == 'nt'
                else os.fstat(stream.fileno()).st_ctime_ns)
    monkeypatch.setattr(audit, 'identity', windows_identity)
    monkeypatch.setattr(archive_audit, 'identity', windows_identity)
    monkeypatch.setattr(archive_audit._native_metadata, 'stream_change_time', change_time)
    # Reuse the unchanged real archive mutation and all pin/stage assertions.
    test_archive_changes_before_combined_report(tmp_path, monkeypatch, which,
                                               stage, 'restore_mtime', pinned)


def blind_write_timestamps(monkeypatch):
    """Model coalesced native timestamps plus creation-time stat semantics."""
    real_identity = audit.identity
    initial = {}
    def stable_identity(info):
        value = real_identity(info)
        return (*value[:-1], initial.setdefault(value[:2], value[-1]))
    monkeypatch.setattr(audit, 'identity', stable_identity)
    monkeypatch.setattr(archive_audit, 'identity', stable_identity)
    monkeypatch.setattr(archive_audit._native_metadata, 'stream_change_time', lambda stream: 0)
    # The pre-fix implementation owns a separate native metadata module.
    if hasattr(audit, '_native_metadata'):
        monkeypatch.setattr(audit._native_metadata, 'stream_change_time', lambda stream: 0)


def rewrite_same_size(path):
    before = path.stat()
    data = path.read_bytes()
    path.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert path.stat().st_size == before.st_size
    assert path.stat().st_mtime_ns == before.st_mtime_ns


@pytest.mark.parametrize('which', (0, 1))
@pytest.mark.parametrize('stage', ('first_tree', 'second_tree'))
@pytest.mark.parametrize('kind', ('archive', 'installed_model', 'installed_tokenizer'))
@pytest.mark.parametrize('pinned', (False, True))
def test_pair_content_after_tree_when_metadata_is_blind(tmp_path, monkeypatch, which, stage, kind, pinned):
    en, uk, er, ur = pair(tmp_path)
    archives, roots = (en, uk), (er, ur)
    # Use a valid same-size ZIP comment change, independent of member CRC.
    for path in archives:
        with zipfile.ZipFile(path, 'a') as z:
            z.comment = b'fixed-size-comment'
    pins = [hashlib.sha256(p.read_bytes()).hexdigest() if pinned else None for p in archives]
    path = (archives[which] if kind == 'archive' else roots[which] /
            ('model/model.bin' if kind == 'installed_model' else 'sentencepiece.model'))
    blind_write_timestamps(monkeypatch)
    original = audit.verify_tree
    def mutate(root, archive, **kwargs):
        result = original(root, archive, **kwargs)
        if root == (er if stage == 'first_tree' else ur):
            rewrite_same_size(path)
        return result
    monkeypatch.setattr(audit, 'verify_tree', mutate)
    with pytest.raises(ValueError, match='changed|digest'):
        audit.run(en, uk, er, ur, *pins)


@pytest.mark.parametrize('which', (0, 1))
def test_unpinned_receipt_must_match_preinspection_selection(tmp_path, monkeypatch, which):
    en, uk, er, ur = pair(tmp_path)
    path = (en, uk)[which]
    with zipfile.ZipFile(path, 'a') as z:
        z.comment = b'fixed-size-comment'
    blind_write_timestamps(monkeypatch)
    original = audit.inspect_archive
    def mutate(selected, direction, pin):
        if selected == path:
            rewrite_same_size(path)
        return original(selected, direction, pin)
    monkeypatch.setattr(audit, 'inspect_archive', mutate)
    with pytest.raises(ValueError, match='Archive bytes changed since pair selection'):
        audit.run(en, uk, er, ur)


@pytest.mark.parametrize('pinned', (False, True))
def test_unchanged_pair_with_blind_metadata(tmp_path, monkeypatch, pinned):
    en, uk, er, ur = pair(tmp_path)
    pins = [hashlib.sha256(p.read_bytes()).hexdigest() if pinned else None for p in (en, uk)]
    blind_write_timestamps(monkeypatch)
    report = audit.run(en, uk, er, ur, *pins)
    assert [row['archive_sha256'] for row in report['packages']] == [
        hashlib.sha256(path.read_bytes()).hexdigest() for path in (en, uk)]
    assert report['inference'] == 'NOT_RUN'
