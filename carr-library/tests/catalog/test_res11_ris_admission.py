"""RIS entrypoint regressions: real local files and actual RIS parser."""
import hashlib
import os
from pathlib import Path

import pytest

from carr_library.catalog import ris_apply, ris_preview

DATA = ('\ufeffTY  - BOOK\r\nTI  - Історія Žiliny\r\nAU  - Автор А\r\n'
        'A1  - Ľudovít Štúr\r\nLA  - uk\r\nET  - 2\r\nVL  - IV\r\n'
        'L1  - ../../never-open.pdf\r\nER  -\r\n').encode('utf-8')


def test_unicode_local_ris_preserves_bytes_and_order(tmp_path):
    path = tmp_path / 'Бібліографія Žilina.ris'
    path.write_bytes(DATA)
    hint, = ris_apply.read_ris_file(path)
    assert hint.batch_sha256 == hashlib.sha256(DATA).hexdigest()
    assert hint.titles == ('Історія Žiliny',)
    assert hint.authors == ('Автор А', 'Ľudovít Štúr')
    assert (hint.languages, hint.editions, hint.volumes) == (('uk',), ('2',), ('IV',))
    assert hint.metadata_verified is False and 'never-open' not in repr(hint)
    assert path.read_bytes() == DATA


@pytest.mark.parametrize('kind', ['leaf', 'parent'])
def test_links_are_rejected(tmp_path, kind):
    real = tmp_path / 'real'
    real.mkdir()
    path = real / 'reference.ris'
    path.write_bytes(DATA)
    link = tmp_path / 'link'
    link.symlink_to(path if kind == 'leaf' else real, target_is_directory=kind == 'parent')
    with pytest.raises(ValueError):
        ris_apply.read_ris_file(link if kind == 'leaf' else link / path.name)


@pytest.mark.parametrize('name', ['NUL.ris', 'COM1.ris', 'reference:stream.ris', 'bad?.ris'])
def test_nonportable_device_or_stream_name(tmp_path, name, monkeypatch):
    path = tmp_path / name
    # POSIX can store these names; Windows must never attempt to create a
    # device/stream fixture. Both platforms must reject before touching it.
    if os.name != 'nt':
        path.write_bytes(DATA)
    def forbidden(*args, **kwargs):
        pytest.fail('A nonportable filename reached filesystem admission')
    monkeypatch.setattr(Path, 'lstat', forbidden)
    monkeypatch.setattr(os, 'open', forbidden)
    with pytest.raises(ValueError, match=r'Windows devices(?: or|,) alternate streams'):
        ris_apply.read_ris_file(path)


def test_budget_refusal_before_open(tmp_path, monkeypatch):
    path = tmp_path / 'oversize.ris'
    path.write_bytes(DATA)
    monkeypatch.setattr(ris_apply, 'MAX_BYTES', len(DATA) - 1)
    opened = []
    real_open = os.open

    def opening(name, *args, **kwargs):
        if Path(name) == path:
            opened.append(name)
        return real_open(name, *args, **kwargs)

    monkeypatch.setattr(os, 'open', opening)
    with pytest.raises(ValueError):
        ris_apply.read_ris_file(path)
    assert not opened


def test_replacement_between_admission_and_open(tmp_path, monkeypatch):
    path = tmp_path / 'source.ris'
    replacement = tmp_path / 'replacement.ris'
    path.write_bytes(DATA)
    replacement.write_bytes(DATA.replace(b'IV', b'IX'))
    real_open = os.open
    calls = []

    def opening(name, *args, **kwargs):
        if Path(name) == path and not calls:
            calls.append(name)
            os.replace(replacement, path)
        return real_open(name, *args, **kwargs)

    monkeypatch.setattr(os, 'open', opening)
    with pytest.raises(ValueError, match='changed'):
        ris_apply.read_ris_file(path)
    assert len(calls) == 1
    assert path.read_bytes() == DATA.replace(b'IV', b'IX')


class ReadProbe:
    def __init__(self, stream, callback):
        self.stream, self.callback = stream, callback

    def __enter__(self):
        self.stream.__enter__()
        return self

    def __exit__(self, *args):
        return self.stream.__exit__(*args)

    def fileno(self):
        return self.stream.fileno()

    def read(self, size):
        data = self.stream.read(size)
        self.callback(size)
        return data


def wrap_reads(monkeypatch, callback):
    real_fdopen = os.fdopen
    monkeypatch.setattr(os, 'fdopen', lambda *args, **kwargs:
                        ReadProbe(real_fdopen(*args, **kwargs), callback))


def test_actual_read_bound_is_admitted_size_plus_one(tmp_path, monkeypatch):
    path = tmp_path / 'bounded.ris'
    path.write_bytes(DATA)
    sizes = []
    wrap_reads(monkeypatch, sizes.append)
    assert ris_apply.read_ris_file(path)[0].volumes == ('IV',)
    assert sizes == [len(DATA) + 1]


@pytest.mark.parametrize('mutation', ['replace', 'same-size-write', 'grow', 'truncate'])
def test_mutation_after_read_is_not_published(tmp_path, monkeypatch, mutation):
    path = tmp_path / 'changed.ris'
    replacement = tmp_path / 'replacement.ris'
    path.write_bytes(DATA)
    altered = DATA.replace(b'IV', b'IX')
    replacement.write_bytes(altered)
    original_mtime = path.stat().st_mtime_ns

    replacement_blocked = []

    def changed(size):
        if mutation == 'replace':
            try:
                os.replace(replacement, path)
            except PermissionError as exc:
                # Windows may deny deletion while the selected input handle is
                # open. A real share violation is a safe, distinct outcome.
                if os.name != 'nt' or getattr(exc, 'winerror', None) not in (5, 32, 33):
                    raise
                replacement_blocked.append(True)
        elif mutation == 'same-size-write':
            path.write_bytes(altered)
            os.utime(path, ns=(path.stat().st_atime_ns, original_mtime))
        elif mutation == 'grow':
            path.write_bytes(DATA + b'\n')
        else:
            path.write_bytes(DATA[:-1])

    wrap_reads(monkeypatch, changed)
    try:
        result = ris_apply.read_ris_file(path)
    except ValueError as exc:
        assert not replacement_blocked and 'changed' in str(exc)
    else:
        # Never accept a mutation that actually happened. Only the native
        # refusal of the replacement itself permits the original result.
        assert mutation == 'replace' and replacement_blocked == [True]
        assert path.read_bytes() == DATA and replacement.read_bytes() == altered
        assert result[0].batch_sha256 == hashlib.sha256(DATA).hexdigest()


def test_cancel_after_read_before_parser(tmp_path, monkeypatch):
    path = tmp_path / 'cancel.ris'
    path.write_bytes(DATA)
    cancelled = []
    wrap_reads(monkeypatch, lambda size: cancelled.append(True))
    monkeypatch.setattr(ris_apply, 'preview_ris', lambda data: pytest.fail('parser ran after cancellation'))
    with pytest.raises(TimeoutError, match='cancelled'):
        ris_apply.read_ris_file(path, cancelled=lambda: bool(cancelled))
    assert path.read_bytes() == DATA


def test_cancel_after_parser_before_result(tmp_path, monkeypatch):
    path = tmp_path / 'cancel.ris'
    path.write_bytes(DATA)
    cancelled = []
    real_preview = ris_apply.preview_ris

    def preview(data, **kwargs):
        result = real_preview(data, **kwargs)
        cancelled.append(True)
        return result

    monkeypatch.setattr(ris_apply, 'preview_ris', preview)
    with pytest.raises(TimeoutError, match='cancelled'):
        ris_apply.read_ris_file(path, cancelled=lambda: bool(cancelled))


@pytest.mark.parametrize('character', ['\x7f', '\x80', '\x85', '\x9f', '\u2028', '\u2029'])
@pytest.mark.parametrize('tag', ['TI', 'AU', 'DO', 'N1', 'L1'])
def test_ambiguous_control_or_line_separator_in_any_record_field(tag, character):
    data = f'TY  - BOOK\n{tag}  - before{character}after\nER  -\n'.encode()
    with pytest.raises(ValueError, match='control character'):
        ris_preview.preview_ris(data)


@pytest.mark.parametrize('newline', ['\n', '\r\n', '\r'])
def test_valid_unicode_and_line_framing_remain_supported(newline):
    data = newline.join(('TY  - BOOK', 'TI  - Café — Україна', 'AU  - Ľudovít Štúr',
                         'TI  - Друге видання', 'ER  -', '')).encode()
    hint, = ris_preview.preview_ris(data)
    assert hint.titles == ('Café — Україна', 'Друге видання')
    assert hint.authors == ('Ľudovít Štúr',)
    assert hint.batch_sha256 == hashlib.sha256(data).hexdigest()


def test_bad_second_record_fails_batch():
    with pytest.raises(ValueError, match='control character'):
        ris_preview.preview_ris(DATA + b'TY  - BOOK\nTI  - A\x7fB\nER  -\n')


@pytest.mark.parametrize('character', ['\x80', '\x85', '\x9f'])
@pytest.mark.parametrize('position', ['title', 'author', 'unknown-key', 'ignored-value'])
def test_csl_c1_controls_rejected_even_in_ignored_metadata(character, position):
    import json
    from carr_library.catalog.reference_exchange import preview_references
    row = {'id': 'fixture', 'type': 'book', 'title': 'Valid'}
    value = 'before' + character + 'after'
    if position == 'title':
        row['title'] = value
    elif position == 'author':
        row['author'] = [{'literal': value}]
    elif position == 'unknown-key':
        row[value] = 'ignored'
    else:
        row['custom'] = {'note': value}
    data = json.dumps([row]).encode()
    with pytest.raises(ValueError, match='unsupported characters'):
        preview_references(data, format='csl-json')


def test_ris_and_csl_preview_agree_on_supported_metadata():
    import json
    from carr_library.catalog.reference_exchange import preview_references
    csl = json.dumps([{'id': 'foreign-id', 'type': 'book', 'title': 'Історія Žiliny',
                       'author': [{'literal': 'Автор А'}, {'literal': 'Ľudovít Štúr'}],
                       'language': 'uk', 'edition': 2, 'volume': 'IV',
                       'abstract': 'First\nSecond\tline', 'URL': 'https://invalid.example/'}],
                     ensure_ascii=False).encode()
    a, = preview_references(DATA, format='ris')
    b, = preview_references(csl, format='csl-json')
    fields = ('titles', 'authors', 'languages', 'editions', 'volumes')
    assert tuple(getattr(a, field) for field in fields) == tuple(getattr(b, field) for field in fields)
    assert a.batch_sha256 != b.batch_sha256 and not a.metadata_verified and not b.metadata_verified
    assert 'L1' in a.unsupported_fields and 'URL' in b.unsupported_fields
    assert 'invalid.example' not in repr(b) and 'foreign-id' not in repr(b)


@pytest.mark.parametrize('character', ['\x7f', '\x80', '\x85', '\x9f'])
@pytest.mark.parametrize('component', ['leaf', 'ancestor'])
def test_local_metadata_path_rejects_c1_before_io(tmp_path, character, component, monkeypatch):
    from carr_library.research import bibliography_file
    path = (tmp_path / ('ref' + character + '.ris') if component == 'leaf'
            else tmp_path / ('dir' + character) / 'ref.ris')

    def forbidden(*args, **kwargs):
        pytest.fail('An ambiguous filename reached filesystem admission')

    monkeypatch.setattr(Path, 'lstat', forbidden)
    monkeypatch.setattr(os, 'open', forbidden)
    with pytest.raises(ValueError, match=r'Windows devices(?: or|,) alternate streams'):
        bibliography_file._local_path(path, 'RIS')


@pytest.mark.parametrize('component', ['leaf', 'ancestor'])
def test_native_backslash_component_is_not_a_portable_alias(tmp_path, component, monkeypatch):
    from carr_library.research import bibliography_file
    if os.name == 'nt':
        # The separator is ordinary native syntax, not a literal name.
        folder = tmp_path / 'a'
        folder.mkdir()
        path = folder / 'ref.ris'
        assert bibliography_file._local_path(path, 'RIS') == path
        return
    path = (tmp_path / 'a\\ref.ris' if component == 'leaf'
            else tmp_path / 'a\\b' / 'ref.ris')

    def forbidden(*args, **kwargs):
        pytest.fail('An ambiguous filename reached filesystem admission')

    monkeypatch.setattr(Path, 'lstat', forbidden)
    monkeypatch.setattr(os, 'open', forbidden)
    with pytest.raises(ValueError, match=r'Windows devices(?: or|,) alternate streams'):
        bibliography_file._local_path(path, 'RIS')


@pytest.mark.parametrize('raw', [r'\Users\study.ris', '/Users/study.ris'])
def test_windows_root_without_drive_refused_before_native_call(raw, monkeypatch):
    from types import SimpleNamespace
    from carr_library.research import bibliography_file
    # Simulate the Windows admission policy without mutating global os.name.
    monkeypatch.setattr(bibliography_file, 'os', SimpleNamespace(name='nt', fspath=os.fspath))

    def forbidden(*args, **kwargs):
        pytest.fail('A drive-relative path reached filesystem admission')

    monkeypatch.setattr(Path, 'lstat', forbidden)
    with pytest.raises(ValueError, match=r'Windows devices(?: or|,) alternate streams'):
        bibliography_file._local_path(raw, 'RIS')


@pytest.mark.parametrize('raw', [r'\\server\share\study.ris',
                                r'/\server/share/study.ris',
                                r'\/server/share/study.ris',
                                r'\??\C:\study.ris'])
def test_network_and_device_spellings_refused_before_io(raw, monkeypatch):
    from carr_library.research import bibliography_file

    def forbidden(*args, **kwargs):
        pytest.fail('A network path reached filesystem admission')

    monkeypatch.setattr(Path, 'lstat', forbidden)
    monkeypatch.setattr(os, 'open', forbidden)
    with pytest.raises(ValueError, match=r'network or device path|Windows devices(?: or|,) alternate streams'):
        bibliography_file._local_path(raw, 'RIS')


@pytest.mark.parametrize('name', ['Бібліографія Žilina.ris', 'Café.ris', '研究.ris', 'study (2).ris'])
def test_local_metadata_valid_unicode_names_remain_admitted(tmp_path, name):
    from carr_library.research import bibliography_file
    path = tmp_path / name
    assert bibliography_file._local_path(path, 'RIS') == path
