"""Unicode Braille export with the installed Windows Liblouis runtime."""
import ctypes
from contextlib import contextmanager
from io import StringIO
import os
from pathlib import Path
import re
from threading import Lock

from ..audio.jobs import checked_directory, regular_file, verified_reader
from ..research.export_file import capture_export_destination, write_export
from .narration import protect_original_path

TABLES = (
    ('uk.utb', 'Українська'),
    ('en-ueb-g1.ctb', 'English, Unified English Braille, uncontracted'),
    ('en-ueb-g2.ctb', 'English, Unified English Braille, contracted'),
    ('sk-g1.ctb', 'Slovenčina'),
)
MAX_INPUT_BYTES = 8 * 1024**2
MAX_LINE_CHARACTERS = 65536
MAX_OUTPUT_CHARACTERS = 10 * 1024**2
_UNICODE_DOTS = 4 | 64  # Liblouis dotsIO | ucBrl.
_TRANSLATOR = Lock()  # Table loading and the native cache are process-wide.


def _installed_runtime():
    if os.name != 'nt':
        raise ValueError('This Braille exporter requires the installed Windows Liblouis runtime.')
    shell = ctypes.WinDLL('shell32.dll', winmode=0x0800)
    folder = shell.SHGetFolderPathW
    folder.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_wchar_p]
    folder.restype = ctypes.c_long
    path = ctypes.create_unicode_buffer(260)
    if folder(None, 0x0026, None, 0, path) != 0:  # Windows Program Files known folder.
        raise ValueError('Windows could not identify its Program Files folder.')
    try:
        root = checked_directory(Path(path.value) / 'NVDA')
        binary = root / 'liblouis.dll'
        regular_file(binary)
        return binary, checked_directory(root / 'louis' / 'tables')
    except (OSError, ValueError) as exc:
        raise ValueError('The installed NVDA Liblouis runtime and tables could not be found.') from exc


class _Liblouis:
    def __init__(self, binary, table):
        # Use the installed DLL load directory and System32 for its dependencies.
        self.library = ctypes.WinDLL(str(binary), winmode=0x0900)
        self.library.lou_charSize.argtypes = []
        self.library.lou_charSize.restype = ctypes.c_int
        self.library.lou_free.argtypes, self.library.lou_free.restype = [], None
        self.width = self.library.lou_charSize()
        if self.width not in (2, 4):
            raise ValueError('The installed Liblouis uses an unsupported Unicode width.')
        self.unit = ctypes.c_uint16 if self.width == 2 else ctypes.c_uint32
        self.codec = f'utf-{self.width * 8}-le'
        pointer = ctypes.POINTER(self.unit)
        length = ctypes.POINTER(ctypes.c_int)
        self.translate = self.library.lou_translateString
        self.translate.argtypes = [ctypes.c_char_p, pointer, length, pointer, length,
                                   ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
        self.translate.restype = ctypes.c_int
        self.table = str(table).encode('utf-8')

    def line(self, text, number):
        if not text:
            return ''
        if len(text) > MAX_LINE_CHARACTERS:
            raise ValueError(f'Input line {number} exceeds the Braille translator line limit.')
        data = text.encode(self.codec)
        length = len(data) // self.width
        count = ctypes.c_int(length)
        raw = (self.unit * length).from_buffer_copy(data)
        capacity = max(256, length * 12)
        cells = (self.unit * capacity)()
        used = ctypes.c_int(capacity)
        result = self.translate(self.table, raw, ctypes.byref(count), cells, ctypes.byref(used),
                                None, None, _UNICODE_DOTS)
        if result != 1 or count.value != length or not 0 < used.value <= capacity:
            raise ValueError(f'Liblouis could not translate the complete input line {number}.')
        output = ctypes.string_at(cells, used.value * self.width).decode(self.codec)
        if any(not 0x2800 <= ord(cell) <= 0x28ff for cell in output):
            raise ValueError(f'Liblouis returned an invalid Braille cell on line {number}.')
        return output


def _check_cancelled(cancelled):
    if not callable(cancelled):
        raise ValueError('A Braille cancellation callback is required.')
    if cancelled():
        raise InterruptedError('Braille export cancelled.')


def _check_table(table):
    if type(table) is not str or table not in dict(TABLES):
        raise ValueError('Choose an available Braille translation table.')


@contextmanager
def _translator_lock(cancelled):
    # Do not keep a cancelled job waiting indefinitely behind a native call.
    _check_cancelled(cancelled)
    while not _TRANSLATOR.acquire(timeout=0.05):
        _check_cancelled(cancelled)
    try:
        _check_cancelled(cancelled)
        yield
    finally:
        _TRANSLATOR.release()


# Match the retained reader's splitlines() boundaries without materializing
# a list of potentially millions of empty lines. CRLF counts as one break.
_LINE_BREAK = re.compile(r'\r\n|[\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029]')


def _logical_lines(text):
    start = 0
    for boundary in _LINE_BREAK.finditer(text):
        yield text[start:boundary.start()], True
        start = boundary.end()
    if start < len(text):
        yield text[start:], False


def translate_text(text, table, *, cancelled=lambda: False):
    """Translate logical lines to Braille cells using one explicitly selected table."""
    _check_cancelled(cancelled)
    _check_table(table)
    if (type(text) is not str or not 0 < len(text) <= MAX_INPUT_BYTES or '\x00' in text):
        raise ValueError('Choose nonempty UTF-8 text of at most 8 MiB for Braille export.')
    try:
        size = len(text.encode('utf-8'))
    except UnicodeError as exc:
        raise ValueError('Braille export requires valid Unicode text.') from exc
    if size > MAX_INPUT_BYTES:
        raise ValueError('Choose nonempty UTF-8 text of at most 8 MiB for Braille export.')
    _check_cancelled(cancelled)
    binary, table_root = _installed_runtime()
    _check_cancelled(cancelled)
    selected_table = table_root / table
    regular_file(selected_table)
    with _translator_lock(cancelled):
        translator = _Liblouis(binary, selected_table)
        try:
            with StringIO() as output:
                for number, (line, terminated) in enumerate(_logical_lines(text), 1):
                    _check_cancelled(cancelled)
                    translated = translator.line(line, number)
                    _check_cancelled(cancelled)
                    output.write(translated)
                    if terminated:
                        output.write('\n')
                    if output.tell() > MAX_OUTPUT_CHARACTERS:
                        raise ValueError('Braille export exceeded its output size limit.')
                result = output.getvalue()
        finally:
            translator.library.lou_free()
        _check_cancelled(cancelled)
        return result


def export_reading_file(source, destination, *, table, private_root, approval=None, cancelled=lambda: False):
    """Read the exact selected text and publish an independent UTF-8 Braille file."""
    _check_cancelled(cancelled)
    _check_table(table)
    source = Path(source).absolute()
    protect_original_path(str(source), destination)
    new_only = approval is None
    if new_only:
        approval = capture_export_destination(destination, private_root=private_root, cancelled=cancelled)
    _check_cancelled(cancelled)
    with verified_reader(source) as stream:
        raw = stream.read(MAX_INPUT_BYTES + 1)
    _check_cancelled(cancelled)
    if len(raw) > MAX_INPUT_BYTES:
        raise ValueError('Choose a UTF-8 text file of at most 8 MiB.')
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeError as exc:
        raise ValueError('Braille export requires a valid UTF-8 text file.') from exc
    braille = translate_text(text, table, cancelled=cancelled)
    _check_cancelled(cancelled)
    return write_export(destination, braille, private_root=private_root, approval=approval,
                        require_absent=new_only, cancelled=cancelled)
