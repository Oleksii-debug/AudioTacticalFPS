"""Stop and exact UTF-8 read regressions for the normal Braille export service."""
import builtins
from contextlib import contextmanager
from threading import Event

import pytest

from carr_library.reader import braille_export as module
from carr_library.research.export_file import capture_export_destination


def test_brf_checks_stop_during_full_admission_before_format_error():
    calls = []

    def cancelled():
        calls.append(True)
        return len(calls) >= 3

    with pytest.raises(InterruptedError, match='cancelled'):
        module.format_brf('⠁' * 131072 + 'x', cancelled=cancelled)
    assert len(calls) == 3
    # Retry without Stop must preserve the previous layout rejection.
    with pytest.raises(module.BrailleFormatError, match='only translated'):
        module.format_brf('⠁' * 131072 + 'x')
    assert module.format_brf('⠁\n\n⠃', cells_per_line=3, lines_per_page=2) == 'A\r\n\r\n\fB\r\n'


def test_stop_after_first_source_block_preserves_both_files(tmp_path, monkeypatch):
    private = tmp_path / 'library'
    private.mkdir()
    source = tmp_path / 'Український.txt'
    original = ('ї' * 100000).encode('utf-8')
    source.write_bytes(original)
    target = tmp_path / 'existing.brf'
    target.write_bytes(b'Prior approved work')
    approval = capture_export_destination(target, private_root=private)
    stopped = Event()
    reads = []
    actual_reader = module.verified_reader

    @contextmanager
    def observed_reader(path):
        with actual_reader(path) as stream:
            class ObservedStream:
                def read(self, size):
                    block = stream.read(size)
                    reads.append((size, len(block)))
                    stopped.set()
                    return block
            yield ObservedStream()

    monkeypatch.setattr(module, 'verified_reader', observed_reader)
    monkeypatch.setattr(module, 'translate_text',
                        lambda *a, **k: pytest.fail('must stop before translation'))
    with pytest.raises(InterruptedError, match='cancelled'):
        module.export_reading_file(source, target, private_root=private,
                                   table='uk.utb', output_format='brf',
                                   approval=approval, cancelled=stopped.is_set)
    assert reads == [(65536, 65536)]
    assert source.read_bytes() == original
    assert target.read_bytes() == b'Prior approved work'
    assert set(tmp_path.iterdir()) == {private, source, target}


@pytest.mark.parametrize('extra', [False, True])
def test_multiblock_utf8_bom_and_exact_byte_limit(tmp_path, monkeypatch, extra):
    private = tmp_path / 'library'
    private.mkdir()
    source = tmp_path / 'Книга.txt'
    target = tmp_path / 'Незалежний.brf'
    # The multibyte Ukrainian character crosses the 64 KiB read boundary.
    text = 'A' * 65532 + 'ї'
    admitted = b'\xef\xbb\xbf' + text.encode('utf-8')
    raw = admitted + (b'x' if extra else b'')
    source.write_bytes(raw)
    monkeypatch.setattr(module, 'MAX_INPUT_BYTES', len(admitted))
    calls = []

    def translate(value, table, *, cancelled):
        calls.append((value, table))
        return '⠁'

    monkeypatch.setattr(module, 'translate_text', translate)
    if extra:
        with pytest.raises(ValueError, match='8 MiB'):
            module.export_reading_file(source, target, private_root=private,
                                       table='uk.utb', output_format='brf')
        assert calls == [] and not target.exists()
        assert set(tmp_path.iterdir()) == {private, source}
    else:
        receipt = module.export_reading_file(source, target, private_root=private,
                                             table='uk.utb', output_format='brf')
        assert receipt.path == target
        assert calls == [(text, 'uk.utb')]
        assert target.read_bytes() == b'A\r\n'
    assert source.read_bytes() == raw


@pytest.mark.parametrize('text,error', [
    ('⡀', 'outside six-dot'),
    ('⠁' * 131073, 'selected width'),
    ('⠁' * 131072 + '⡀', 'outside six-dot'),
    ('⠁', None),
], ids=['eight-dot', 'oversized', 'late-eight-dot', 'valid'])
def test_brf_stop_during_six_dot_scan_precedes_layout_settlement(monkeypatch, text, error):
    stopped = Event()
    observed = 0

    def observed_ord(cell):
        nonlocal observed
        observed += 1
        value = builtins.ord(cell)
        if observed == len(text) + 1:
            stopped.set()
        return value

    with monkeypatch.context() as patch:
        patch.setattr(module, 'ord', observed_ord, raising=False)
        with pytest.raises(InterruptedError, match='cancelled'):
            module.format_brf(text, cancelled=stopped.is_set)
    assert stopped.is_set()
    assert len(text) < observed <= len(text) + min(len(text), 65536)
    if error is None:
        assert module.format_brf(text) == 'A\r\n'
    else:
        with pytest.raises(module.BrailleFormatError, match=error):
            module.format_brf(text)
