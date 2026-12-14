"""Unicode Braille and six-dot BRF export with the Windows Liblouis runtime."""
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
BRF_CELLS_PER_LINE = 40
BRF_LINES_PER_PAGE = 25
# North American Braille ASCII, indexed by Unicode's six-dot cell value.
# The native gate compares all 64 entries with the original NVDA distribution's
# Liblouis en-us-brf.dis, independently of this formatter.
# https://github.com/liblouis/liblouis/blob/master/tables/en-us-brf.dis
_BRF_ASCII = (
    " A1B'K2L@CIF/MSP\"E3H9O6R^DJG>NTQ"
    ",*5<-U8V.%[$+X!&;:4\\0Z7(_?W]#Y)="
)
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
        except BaseException as error:
            try:
                translator.library.lou_free()
            except BaseException:
                error.add_note('Braille runtime cleanup also failed; release could not be confirmed.')
            raise
        else:
            translator.library.lou_free()
        _check_cancelled(cancelled)
        return result


class BrailleFormatError(ValueError):
    """A formatter refusal whose owned explanation can be localized by the UI."""

    def __init__(self, message, **values):
        self.message, self.values = message, values
        super().__init__(message.format(**values))


def validate_brf_layout(cells_per_line, lines_per_page):
    """Validate explicit page dimensions; no inferred printer or display."""
    if type(cells_per_line) is not int or not 1 <= cells_per_line <= 255:
        raise BrailleFormatError('BRF cells per line must be an integer from 1 to 255.')
    if type(lines_per_page) is not int or not 1 <= lines_per_page <= 100:
        raise BrailleFormatError('BRF lines per page must be an integer from 1 to 100.')
    return cells_per_line, lines_per_page


def format_brf(braille, *, cells_per_line=BRF_CELLS_PER_LINE,
               lines_per_page=BRF_LINES_PER_PAGE, cancelled=lambda: False):
    """Preserve translated logical lines in explicit six-dot BRF pages.

    Each line ends in CRLF; FF separates pages after the chosen line count.
    Blank lines and cells are retained. There is no padding, wrapping, inferred
    heading, page number or hyphenation. An oversized line or an eight-dot cell
    is refused before publication, rather than truncated or silently replaced.
    """
    _check_cancelled(cancelled)
    validate_brf_layout(cells_per_line, lines_per_page)
    if type(braille) is not str or not 0 < len(braille) <= MAX_OUTPUT_CHARACTERS:
        raise BrailleFormatError('BRF requires bounded nonempty translated Braille cells.')
    # Poll Stop during the complete admission scan, not only after reaching
    # the first logical line. Keep the existing layout error for active jobs.
    for offset in range(0, len(braille), 65536):
        _check_cancelled(cancelled)
        invalid = any(cell != '\n' and not 0x2800 <= ord(cell) <= 0x28ff
                      for cell in braille[offset:offset + 65536])
        _check_cancelled(cancelled)
        if invalid:
            raise BrailleFormatError('BRF accepts only translated Braille cells and LF line breaks.')
    with StringIO() as output:
        rows = 0
        for number, (line, _) in enumerate(_logical_lines(braille), 1):
            _check_cancelled(cancelled)
            # translate_text emits only LF between its logical lines. Do not
            # allow a caller to smuggle an unvalidated layout control through.
            for offset in range(0, len(line), 65536):
                _check_cancelled(cancelled)
                invalid = any(not 0x2800 <= ord(cell) <= 0x283f
                              for cell in line[offset:offset + 65536])
                _check_cancelled(cancelled)
                if invalid:
                    raise BrailleFormatError(
                        'BRF line {line} contains a cell outside six-dot Braille. Choose Unicode Braille.',
                        line=number)
            if len(line) > cells_per_line:
                raise BrailleFormatError(
                    'BRF line {line} has {cells} cells; the selected width is {width}. Reflow the source or choose Unicode Braille.',
                    line=number, cells=len(line), width=cells_per_line)
            if output.tell() + len(line) + 2 + (rows == lines_per_page) > MAX_OUTPUT_CHARACTERS:
                raise BrailleFormatError('BRF export exceeded its output size limit.')
            if rows == lines_per_page:
                output.write('\f')
                rows = 0
            output.write(''.join(_BRF_ASCII[ord(cell) - 0x2800] for cell in line))
            output.write('\r\n')
            rows += 1
        _check_cancelled(cancelled)
        return output.getvalue()


def export_reading_file(source, destination, *, table, private_root, approval=None, cancelled=lambda: False,
                        output_format='unicode', cells_per_line=BRF_CELLS_PER_LINE,
                        lines_per_page=BRF_LINES_PER_PAGE):
    """Publish a separate Unicode UTF-8 or explicitly paginated ASCII BRF file."""
    _check_cancelled(cancelled)
    _check_table(table)
    if type(output_format) is not str or output_format not in ('unicode', 'brf'):
        raise BrailleFormatError('Choose Unicode Braille or six-dot BRF output.')
    validate_brf_layout(cells_per_line, lines_per_page)
    if output_format == 'unicode' and (cells_per_line, lines_per_page) != (BRF_CELLS_PER_LINE, BRF_LINES_PER_PAGE):
        raise BrailleFormatError('BRF layout settings require BRF output.')
    source = Path(source).absolute()
    protect_original_path(str(source), destination)
    new_only = approval is None
    if new_only:
        approval = capture_export_destination(destination, private_root=private_root, cancelled=cancelled)
    _check_cancelled(cancelled)
    # Retain the single verified reader and one-byte overflow sentinel, but
    # allow Stop between bounded reads before native translation or publication.
    raw = bytearray()
    with verified_reader(source) as stream:
        while len(raw) <= MAX_INPUT_BYTES:
            _check_cancelled(cancelled)
            block = stream.read(min(65536, MAX_INPUT_BYTES + 1 - len(raw)))
            _check_cancelled(cancelled)
            if not block:
                break
            raw.extend(block)
    _check_cancelled(cancelled)
    if len(raw) > MAX_INPUT_BYTES:
        raise ValueError('Choose a UTF-8 text file of at most 8 MiB.')
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeError as exc:
        raise ValueError('Braille export requires a valid UTF-8 text file.') from exc
    braille = translate_text(text, table, cancelled=cancelled)
    if output_format == 'brf':
        braille = format_brf(braille, cells_per_line=cells_per_line,
                            lines_per_page=lines_per_page, cancelled=cancelled)
    _check_cancelled(cancelled)
    return write_export(destination, braille, private_root=private_root, approval=approval,
                        require_absent=new_only, cancelled=cancelled)
