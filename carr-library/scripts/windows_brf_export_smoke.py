"""Actual source-only six-dot BRF through the pinned portable Liblouis and wx.

Only installed-runtime discovery is replaced, with the exact admitted official
portable DLL/table paths. Translation, source guards, dialogs, DesktopFrame
worker and file publication are production implementations. Native keys target
owned foreground windows. No NVDA process, profile, installation, physical
Braille display or human language/reading assessment is claimed.
"""
from argparse import ArgumentParser
from contextlib import contextmanager
import ctypes
from hashlib import sha256
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread, get_ident
from time import monotonic
import traceback


ROOT = Path(__file__).resolve().parents[1]
DLL_SHA256 = '45ff2a7c2885c30445905b01e140bb18adb179268d53bb7187e2e6b49064ce09'
FIXTURES = (
    ('uk.utb', 'Привіт світе!', '⠏⠗⠊⠺⠽⠞⠀⠎⠺⠽⠞⠑⠖', 'PRIWYT SWYTE6',
     'cd2cabb0db2d64d10ea33418d1f7e45a27d04e0bec741179d00edaffd8c21c41'),
    ('en-ueb-g1.ctb', 'hello world', '⠓⠑⠇⠇⠕⠀⠺⠕⠗⠇⠙', 'HELLO WORLD',
     '446717b55e49ff41aef2c204b58ea1d2872a77a4473a821e766bffd51cee0b4d'),
    ('en-ueb-g2.ctb', 'the and', '⠮⠀⠯', '! &',
     '223c22b450b67c2eb9178e193f8bf323d789ab72b4888afe65f973ed016d5e14'),
    ('sk-g1.ctb', 'Dobrý deň!', '⠠⠙⠕⠃⠗⠯⠀⠙⠑⠫⠖', ',DOBR& DE$6',
     '2725330a91ca3e1cf986340f530f8f644e0c523eb5d5c80f753327efa187a3af'),
)
CASES = ('source_cancel', 'table_cancel', 'format_cancel', 'layout_cancel',
         'destination_cancel', 'brf_uk', 'brf_en_g1', 'brf_en_g2', 'brf_sk',
         'unicode_compatibility', 'layout_invalid', 'overflow_refused',
         'overwrite_cancel', 'source_destination_refused', 'private_destination_refused')
LABELS = {
    'en': dict(source='Choose UTF-8 reading text for Braille export',
        table='Choose a Braille translation table',
        table_prompt='Choose the table for the language and grade of this text.',
        tables=('Українська', 'English, Unified English Braille, uncontracted',
                'English, Unified English Braille, contracted', 'Slovenčina'),
        format='Choose a Braille output format',
        format_prompt='Choose Unicode text or six-dot BRF. BRF keeps line breaks and refuses lines wider than the selected page.',
        formats=('Unicode Braille (UTF-8 text)', 'Six-dot BRF (North American Braille ASCII)'),
        layout='BRF page layout', cells='Cells per line (1–255; lines are not wrapped)',
        lines='Lines per page (1–100)', target='Export six-dot BRF',
        unicode_target='Export Unicode Braille as UTF-8 text', ok='OK', cancel='Cancel',
        replace='Replace export file', status='Library operation status',
        complete='Six-dot BRF exported to {path}: 40 cells per line, 2 lines per page.',
        unicode_complete='Unicode Braille exported to {path}.',
        invalid='Braille export could not start: BRF cells per line must be an integer from 1 to 255.',
        overflow='Braille export failed: BRF line 1 has 11 cells; the selected width is 1. Reflow the source or choose Unicode Braille.'),
    'uk': dict(source='Виберіть текст UTF-8 для експорту шрифтом Брайля',
        table='Виберіть таблицю перетворення шрифту Брайля',
        table_prompt='Виберіть таблицю відповідно до мови тексту та ступеня скорочення.',
        tables=('Українська', 'Англійська, UEB, без скорочень', 'Англійська, UEB, зі скороченнями', 'Словацька'),
        format='Виберіть формат експорту шрифтом Брайля',
        format_prompt='Виберіть текст Unicode або шестикрапковий BRF. BRF зберігає переноси рядків і відхиляє рядки, ширші за вибрану сторінку.',
        formats=('Шрифт Брайля Unicode (текст UTF-8)', 'Шестикрапковий BRF (північноамериканський Braille ASCII)'),
        layout='Розміри сторінки BRF', cells='Клітинок у рядку (1–255; рядки не переносяться автоматично)',
        lines='Рядків на сторінці (1–100)', target='Експорт шестикрапкового BRF',
        unicode_target='Експорт шрифту Брайля Unicode як тексту UTF-8', ok='Гаразд (O)', cancel='Скасувати (C)',
        replace='Заміна файла експорту', status='Стан операцій бібліотеки',
        complete='Шестикрапковий BRF експортовано до {path}: 40 клітинок у рядку, 2 рядків на сторінці.',
        unicode_complete='Шрифт Брайля Unicode експортовано до {path}.',
        invalid='Не вдалося розпочати експорт шрифтом Брайля: Кількість клітинок у рядку BRF має бути цілим числом від 1 до 255.',
        overflow='Не вдалося експортувати шрифт Брайля: Рядок BRF 1 містить 11 клітинок; вибрана ширина — 1. Змініть переноси в джерелі або виберіть шрифт Брайля Unicode.'),
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def write_report(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(path.suffix + '.pending')
    pending.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    pending.replace(path)


def parse_display_table(raw):
    """Independent decoder from the original Liblouis display-table syntax."""
    require(type(raw) is bytes and 0 < len(raw) < 65536, 'The display table is not bounded bytes.')
    result = {}
    for line in raw.decode('utf-8-sig').splitlines():
        parts = line.split()
        if not parts or parts[0].startswith('#'):
            continue
        require(len(parts) == 3 and parts[0] == 'display', 'Unexpected BRF display-table instruction.')
        encoded, dots = parts[1:]
        character = {'\\s': ' ', '\\\\': '\\'}.get(encoded, encoded)
        require(len(character) == 1 and 32 <= ord(character) <= 95, 'BRF display character is not admitted ASCII.')
        require(dots == '0' or (set(dots) <= set('123456') and len(set(dots)) == len(dots)),
                'BRF display dots are invalid or exceed six-dot Braille.')
        value = 0 if dots == '0' else sum(1 << (int(dot) - 1) for dot in dots)
        require(character not in result and value not in result.values(), 'Duplicate BRF display mapping.')
        result[character] = value
    require(set(result) == set(map(chr, range(32, 96))) and set(result.values()) == set(range(64)),
            'The original BRF display table does not cover exactly 64 cells.')
    return result


def decode_brf(raw, mapping, cells=40, lines=2):
    require(type(raw) is bytes and raw and len(raw) <= 10 * 1024**2, 'The BRF output is not bounded bytes.')
    require(type(cells) is int and 1 <= cells <= 255 and type(lines) is int and 1 <= lines <= 100,
            'The independent layout dimensions are invalid.')
    pages, decoded = [], []
    for index, page in enumerate(raw.decode('ascii').split('\f')):
        require(page and page.endswith('\r\n'), 'BRF page is empty or lacks its exact final CRLF.')
        rows = page[:-2].split('\r\n')
        require(0 < len(rows) <= lines, 'BRF page exceeds its selected line count.')
        for row in rows:
            require(len(row) <= cells and all(character in mapping for character in row),
                    'BRF line exceeds width or contains non-Braille-ASCII data.')
            decoded.append(''.join(chr(0x2800 + mapping[character]) for character in row))
        pages.append(dict(page=index + 1, line_cells=[len(row) for row in rows]))
    require(all(len(page['line_cells']) == lines for page in pages[:-1]), 'BRF starts a new page before the selected boundary.')
    return dict(pages=pages, unicode_lines=decoded, bytes=len(raw), sha256=sha256(raw).hexdigest())


def fixture_bytes(index):
    text = FIXTURES[index][1]
    return b'\xef\xbb\xbf' + (text + '\r\n\r\n' + text + '\n').encode('utf-8')


def output_evidence(path, index, mapping, *, unicode=False):
    table, _, braille, ascii_line, table_hash = FIXTURES[index]
    raw = path.read_bytes()
    expected = ((braille + '\n\n' + braille + '\n').encode('utf-8') if unicode else
                (ascii_line + '\r\n\r\n\f' + ascii_line + '\r\n').encode('ascii'))
    require(raw == expected, 'Actual native translator output differs from the independent fixed table fixture.')
    decoded = None if unicode else decode_brf(raw, mapping)
    if decoded is not None:
        require(decoded['unicode_lines'] == [braille, '', braille], 'BRF display decoding did not preserve the translated cells.')
    return dict(file=path.name, table=table, table_sha256=table_hash,
        output_format='unicode' if unicode else 'brf', bytes=len(raw), sha256=sha256(raw).hexdigest(),
        cells_per_line=None if unicode else 40, lines_per_page=None if unicode else 2,
        reference_unicode=braille, reference_ascii=ascii_line, independent_decode=decoded)


def load_helper(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@contextmanager
def actual_runtime(args, report, evidence):
    import prepare_nvda_portable as preparation
    from carr_library.reader import braille_export
    portable = args.portable.resolve(strict=True)
    runner_temp = Path(os.environ['RUNNER_TEMP']).resolve(strict=True)
    require(portable.is_relative_to(runner_temp), 'Use the owned disposable runner portable payload.')
    before = preparation.reviewed_tree_manifest(portable)
    receipt_raw = args.runtime_receipt.read_bytes()
    require(len(receipt_raw) <= preparation.MAX_LOG_BYTES, 'Runtime preparation receipt is unbounded.')
    receipt = json.loads(receipt_raw)
    require(receipt['status'] == 'PREPARED' and receipt['preparation'] == 'pinned_distribution_portable_copy'
            and receipt['source_commit'] == args.source_commit and receipt['nvda_started'] is False
            and receipt['owned_family'] == 'SETTLED' and receipt['temporary_stage'] == 'REMOVED'
            and receipt['installer_sha256'] == preparation.ASSET_SHA256
            and receipt['installer_bytes'] == preparation.ASSET_BYTES
            and receipt['manifest'] == before, 'The official runtime receipt does not bind this exact source and payload.')
    binary, tables = portable / 'liblouis.dll', portable / 'louis/tables'
    raw = binary.read_bytes()
    require(sha256(raw).hexdigest() == DLL_SHA256 and raw[:2] == b'MZ', 'The original Liblouis DLL identity differs.')
    pe = struct.unpack_from('<I', raw, 0x3c)[0]
    require(raw[pe:pe + 4] == b'PE\0\0' and struct.unpack_from('<H', raw, pe + 4)[0] == 0x8664
            and struct.calcsize('P') == 8, 'The native Liblouis/Python architecture is not x64.')
    library = ctypes.WinDLL(str(binary), winmode=0x0900)
    library.lou_version.argtypes, library.lou_version.restype = [], ctypes.c_char_p
    library.lou_charSize.argtypes, library.lou_charSize.restype = [], ctypes.c_int
    version, width = library.lou_version().decode('ascii'), library.lou_charSize()
    require(version == '3.39.0' and width == 4, 'The actual Liblouis version or Unicode ABI differs from the official pin.')
    table_hashes = {row[0]: digest(tables / row[0]) for row in FIXTURES}
    require(all(table_hashes[row[0]] == row[4] for row in FIXTURES), 'An original translation table differs from its pin.')
    display = (tables / 'en-us-brf.dis').read_bytes()
    mapping = parse_display_table(display)
    require(braille_export.format_brf(''.join(chr(0x2800 + value) for value in range(64)),
            cells_per_line=64) == ''.join(next(character for character, cell in mapping.items() if cell == value)
                                        for value in range(64)) + '\r\n',
            'The product six-dot mapping differs from the original Liblouis display table.')
    (evidence / 'en-us-brf.dis').write_bytes(display)
    report['runtime'] = dict(version=version, unicode_width=width, machine='0x8664',
        python_pointer_bytes=struct.calcsize('P'), dll_sha256=DLL_SHA256, dll_path=str(binary),
        tables=table_hashes, display_sha256=sha256(display).hexdigest(), display_cells=len(mapping),
        preparation_sha256=sha256(receipt_raw).hexdigest(), before=preparation._manifest_identity(before),
        discovery='EXPLICIT_DIAGNOSTIC_PORTABLE_PATH_ONLY', resolver_calls=[])
    old = braille_export._installed_runtime

    def selected_runtime():
        report['runtime']['resolver_calls'].append(dict(thread=get_ident(),
            main_thread=report['main_thread'], case=report.get('current_case', args.stage)))
        return binary, tables

    braille_export._installed_runtime = selected_runtime
    try:
        yield mapping
    finally:
        braille_export._installed_runtime = old
        report['runtime']['resolver_restored'] = braille_export._installed_runtime is old
        after = preparation.reviewed_tree_manifest(portable)
        report['runtime']['after'] = preparation._manifest_identity(after)
        require(after == before, 'Actual translation changed the original portable runtime or tables.')


def run_runtime(report, evidence, mapping):
    import pytest
    from carr_library.reader import braille_export
    outcomes = []

    class Results:
        def pytest_runtest_logreport(self, report):
            if report.when == 'call' or report.failed or report.skipped:
                outcomes.append(dict(nodeid=report.nodeid, when=report.when, outcome=report.outcome))

    code = pytest.main(['-q', '-p', 'no:cacheprovider', str(ROOT / 'tests/reader/test_braille_export.py'),
                        '--junitxml=' + str(evidence / 'existing-liblouis-tests.xml')], plugins=[Results()])
    report['existing_runtime_tests'] = dict(exit_code=int(code), outcomes=outcomes)
    require(code == 0 and len(outcomes) == 6 and all(row['outcome'] == 'passed' and row['when'] == 'call'
            for row in outcomes), 'Every unchanged installed-runtime source test must execute against the actual portable DLL without skips.')
    with TemporaryDirectory(prefix='res13-brf-core-') as temporary:
        private = Path(temporary).resolve(strict=True)
        for index, fixture in enumerate(FIXTURES):
            source, target = evidence / ('source-' + str(index) + '.txt'), evidence / ('output-' + str(index) + '.brf')
            source.write_bytes(fixture_bytes(index))
            before = digest(source)
            receipt = braille_export.export_reading_file(source, target, table=fixture[0], private_root=private,
                output_format='brf', cells_per_line=40, lines_per_page=2)
            require(receipt.path == target and receipt.cleanup_warning is None and digest(source) == before,
                    'The actual runtime export did not preserve its original source or complete publication.')
            report['cases'].append(dict(case='runtime_' + str(index), status='PASS', source=source.name,
                source_sha256=before, output=output_evidence(target, index, mapping)))


def native_no_button(rows, focused, expected):
    """Bind the actual unique caption/focus, not undocumented TaskDialog HWND IDs.

    TaskDialog's semantic IDNO is a return value. The retained Windows run
    exposes child Button HWND control IDs of zero below CtrlNotifySink.
    """
    candidates = [row for row in rows if row['class_name'].casefold() == 'button'
        and row['visible'] is True and row['enabled'] is True
        and row['text'].replace('&', '') == expected]
    return candidates[0] if len(candidates) == 1 and candidates[0]['hwnd'] == focused else None


class Probe:
    def __init__(self, report, args, evidence, mapping):
        import wx
        require(wx.Platform == '__WXMSW__', 'The BRF route requires actual Windows wx controls.')
        self.wx, self.report, self.args, self.evidence, self.mapping = wx, report, args, evidence, mapping
        self.labels, self.deadline, self.errors, self.timers = LABELS[args.language], monotonic() + args.timeout, [], []
        self.done, self.case, self.active_title = False, 'initialization', None
        self.observer = load_helper('brf_provider_observer', ROOT / 'tests/ui/probe_literature_matrix_providers.py')
        self.native = load_helper('brf_foreground', ROOT / 'tests/ui/native_application_recovery_smoke.py').Foreground()
        probe = self

        class App(wx.App):
            def OnExceptionInMainLoop(self):
                probe.fail(traceback.format_exc())
                return False

        self.app, self.loop = App(False), wx.GUIEventLoop()
        self.activation, self.simulator = wx.EventLoopActivator(self.loop), wx.UIActionSimulator()
        report.update(wx=wx.version(), native_keyboard='EXECUTED', menu_dispatch='REAL_BOUND_WX_MENU_EVENTS',
            file_picker_system_chrome='host OS language; exact application-owned titles in requested locale')

    def owned(self, title):
        return self.native.title(title)

    def wait(self, predicate, description, seconds=15):
        until = min(self.deadline, monotonic() + seconds)
        while monotonic() < until:
            require(not self.errors, '\n'.join(self.errors))
            value = predicate()
            if value:
                return value
            yield
        raise TimeoutError(description)

    def key(self, title, code, modifiers=0):
        hwnd = self.owned(title)
        require(hwnd and self.simulator.Char(code, modifiers), 'The exact owned foreground window did not accept a native key.')
        self.report['keyboard_events'].append(dict(case=self.case, title=title, hwnd=hwnd, key=code, modifiers=modifiers))

    def type_text(self, title, value):
        hwnd = self.owned(title)
        require(hwnd and value.isascii() and self.simulator.Text(value.encode('ascii')),
                'The exact owned native ASCII input was refused.')
        self.report['keyboard_events'].append(dict(case=self.case, title=title, hwnd=hwnd, text=value))

    def modal(self, title):
        return next((window for window in self.wx.GetTopLevelWindows() if isinstance(window, self.wx.Dialog)
            and not window.IsBeingDeleted() and window.IsShown() and window.IsModal()
            and window.GetTitle() == title), None)

    def children(self, window):
        return [child for direct in window.GetChildren() for child in (direct, *self.children(direct))]

    def field(self, key, control, name, role, *, value=None):
        uia, msaa = {'list': (50008, 33), 'text': (50004, 42), 'button': (50000, 43)}[role]
        result = dict(control=key, hwnd=int(control.GetHandle()), expected_name=name,
            expected_uia_role=uia, expected_msaa_role=msaa, expected_focus=bool(control.HasFocus()), expected_enabled=True)
        if role == 'text':
            result.update(expected_value=value, expected_readonly=not control.IsEditable(), value_pattern='multiline')
        return result

    def providers(self, phase, targets):
        stage = dict(case=self.case, phase=phase, status='FAIL', targets=targets, rows=[])
        self.report['provider_stages'].append(stage)
        stage['rows'] = self.observer.observe(self.app, targets, min(25, max(1, self.deadline - monotonic())))
        for target, row in zip(targets, stage['rows'], strict=True):
            require(row['control'] == target['control'] and row['hwnd'] == target['hwnd'], 'Observed native provider identity changed.')
            for layer in ('uia', 'msaa'):
                observed = row[layer]
                require(observed['result'] == 'OBSERVED' and observed['name'] == target['expected_name']
                        and observed['role'] == target['expected_' + layer + '_role'], repr(row))
                if 'expected_value' in target:
                    value = observed['value_observation']
                    require(value['result'] == 'OBSERVED' and value['complete'] is True
                            and value['value'].replace('\r\n', '\n') == target['expected_value'], repr(row))
            state = row['msaa']['state']
            require(row['uia']['enabled'] is True and not state & 1
                    and row['uia']['has_focus'] is target['expected_focus']
                    and bool(state & 4) is target['expected_focus'], repr(row))
            if 'expected_readonly' in target:
                require(bool(state & 0x40) is target['expected_readonly'] and row['uia']['focusable'] is True
                        and bool(state & 0x100000), repr(row))
        stage['status'] = 'PASS'

    def buttons(self, dialog):
        return [self.field(key, dialog.FindWindow(identity), self.labels[key], 'button')
            for key, identity in (('ok', self.wx.ID_OK), ('cancel', self.wx.ID_CANCEL))]

    def pick(self, title, path):
        self.active_title = title
        hwnd = yield from self.wait(lambda: self.owned(title), 'The actual native file picker did not open: ' + title)
        require(not self.native.user.IsWindowEnabled(self.frame.GetHandle()),
                'The real modal picker did not disable its owned parent.')
        if path is None:
            self.key(title, self.wx.WXK_ESCAPE)
        else:
            self.key(title, ord('N'), self.wx.MOD_ALT)
            yield from self.wait(lambda: self.owned(title) == hwnd
                and self.native.text(self.native.focus(), class_name=True).casefold() == 'edit', 'The native filename edit did not receive focus.')
            edit = self.native.focus()
            self.key(title, ord('A'), self.wx.MOD_CONTROL)
            yield
            self.type_text(title, str(path))
            yield from self.wait(lambda: self.owned(title) == hwnd and self.native.focus() == edit
                and self.native.text(edit) == str(path), 'The full selected native filename was not delivered.')
            self.report['file_picker_inputs'].append(dict(case=self.case, title=title, hwnd=hwnd,
                edit_hwnd=edit, observed_path=self.native.text(edit), exact_focus=True))
            self.key(title, self.wx.WXK_RETURN)
        yield from self.wait(lambda: self.owned(title) != hwnd, 'The native picker did not close or advance.')

    def choose(self, kind, index, *, cancel=False):
        title, prompt = self.labels[kind], self.labels[kind + '_prompt']
        choices = self.labels['tables' if kind == 'table' else 'formats']
        self.active_title = title
        dialog = yield from self.wait(lambda: self.modal(title), 'The actual ' + kind + ' choice did not open.')
        box, = [child for child in self.children(dialog) if isinstance(child, self.wx.ListBox)]
        require(tuple(box.GetStrings()) == choices, 'The complete visible table/format choices differ from the selected language.')
        yield from self.wait(lambda: self.owned(title) and box.HasFocus(), 'The real choice list did not retain initial native focus.')
        self.providers(kind, [self.field(kind, box, prompt, 'list'), *self.buttons(dialog)])
        if cancel:
            self.key(title, self.wx.WXK_ESCAPE)
            return
        self.key(title, self.wx.WXK_HOME)
        yield from self.wait(lambda: box.GetSelection() == 0 and box.HasFocus(), 'Native Home did not select the first choice.')
        for selected in range(1, index + 1):
            self.key(title, self.wx.WXK_DOWN)
            yield from self.wait(lambda: box.GetSelection() == selected and box.HasFocus(), 'Native Down did not select the intended choice.')
        self.report['selections'].append(dict(case=self.case, kind=kind, index=box.GetSelection(), label=box.GetStringSelection()))
        self.key(title, self.wx.WXK_RETURN)

    def layout(self, cells, *, cancel=False):
        title = self.labels['layout']
        self.active_title = title
        dialog = yield from self.wait(lambda: self.modal(title), 'The actual BRF layout dialog did not open.')
        controls = [child for child in self.children(dialog) if isinstance(child, self.wx.TextCtrl)]
        require(len(controls) == 2 and [control.GetName() for control in controls] == [self.labels['cells'], self.labels['lines']],
                'The two actual layout fields have different visible names or order.')
        yield from self.wait(lambda: self.owned(title) and controls[0].HasFocus(), 'The first BRF layout field did not receive initial focus.')
        self.providers('layout', [self.field(name, control, self.labels[name], 'text', value=value)
            for name, control, value in zip(('cells', 'lines'), controls, ('40', '25'), strict=True)] + self.buttons(dialog))
        if cancel:
            self.key(title, self.wx.WXK_ESCAPE)
            return
        for index, value in enumerate((str(cells), '2')):
            require(controls[index].HasFocus(), 'Native Tab selected a different BRF layout field.')
            self.key(title, ord('A'), self.wx.MOD_CONTROL)
            yield
            self.type_text(title, value)
            yield from self.wait(lambda: self.owned(title) and controls[index].HasFocus()
                and controls[index].GetValue() == value, 'The exact native BRF layout text was not delivered.')
            self.report['layout_inputs'].append(dict(case=self.case, field=('cells', 'lines')[index],
                hwnd=int(controls[index].GetHandle()), value=controls[index].GetValue(), has_focus=True))
            self.key(title, self.wx.WXK_TAB)
            if index == 0:
                yield from self.wait(controls[1].HasFocus, 'Native Tab did not reach BRF lines per page.')
        ok = dialog.FindWindow(self.wx.ID_OK)
        yield from self.wait(ok.HasFocus, 'Native Tab did not reach the enabled layout OK button.')
        self.key(title, self.wx.WXK_RETURN)

    def settled(self):
        return (self.frame.IsEnabled() and not self.frame.working and not self.frame.busy
                and not getattr(self.frame, '_braille_export_modal_active', False))

    def replacement_snapshot(self):
        from ctypes import wintypes
        title = self.labels['replace']
        hwnd = self.owned(title)
        if not hwnd:
            return None
        require(self.native.text(hwnd, class_name=True) == '#32770', 'The replacement confirmation is not a native message dialog.')
        self.native.user.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        self.native.user.GetWindow.restype = wintypes.HWND
        owner, chain = self.native.user.GetWindow(hwnd, 4), []  # GW_OWNER.
        while owner and owner not in chain and len(chain) < 32:
            chain.append(int(owner))
            if owner == self.frame.GetHandle():
                break
            owner = self.native.user.GetWindow(owner, 4)
        require(int(self.frame.GetHandle()) in chain, 'The replacement prompt belongs to another window.')
        expected = 'No' if self.args.language == 'en' else 'Залишити наявний файл'
        rows, focus = self.native.children(hwnd), self.native.focus()
        button = native_no_button(rows, focus, expected)
        if button is None or self.owned(title) != hwnd:
            return None
        return dict(hwnd=hwnd, owner=int(self.frame.GetHandle()), owner_chain=chain, pid=os.getpid(),
            caption=title, window_class='#32770', button=button, expected_button_name=expected,
            focused_hwnd=focus, native_children=rows)

    def decline_replacement(self):
        refusal = yield from self.wait(self.replacement_snapshot,
            'The unique owned actual No/Keep-existing button did not hold native focus.')
        hwnd, title, button = refusal['hwnd'], refusal['caption'], refusal['button']
        target = dict(control='native_no', hwnd=button['hwnd'], expected_name=refusal['expected_button_name'],
            expected_uia_role=50000, expected_msaa_role=43, expected_enabled=True, expected_focus=True)
        rows = self.observer.observe(self.app, [target], min(25, max(1, self.deadline - monotonic())))
        require(len(rows) == 1, 'The actual native No button has no independent provider observation.')
        row = rows[0]
        require(row['control'] == 'native_no' and row['hwnd'] == button['hwnd'], 'The native No provider identity changed.')
        for layer, role in (('uia', 50000), ('msaa', 43)):
            require(row[layer]['result'] == 'OBSERVED' and row[layer]['role'] == role
                and row[layer]['name'] == refusal['expected_button_name'], repr(row))
        state = row['msaa']['state']
        require(row['uia']['enabled'] is True and row['uia']['focusable'] is True and row['uia']['has_focus'] is True
            and state & 4 and state & 0x100000 and not state & 1, repr(row))
        require(self.replacement_snapshot() == refusal, 'Native No ownership/focus changed during provider observation.')
        refusal.update(provider_targets=[target], provider_rows=rows,
            default_observation='MSAA_DEFAULT' if state & 0x100 else 'NOT_EXPOSED',
            keyboard_index=len(self.report['keyboard_events']), method='OWNED_FOCUSED_NATIVE_NO_ENTER')
        self.report['replacement_refusal'] = refusal
        # This YES_NO | NO_DEFAULT TaskDialog has no Cancel button. Semantic
        # IDNO is returned by TaskDialogIndirect, not its child HWND control ID.
        self.key(title, self.wx.WXK_RETURN)
        yield from self.wait(lambda: self.owned(title) != hwnd and self.settled(), 'Native No did not close the replacement confirmation.')
        returns = self.report['confirmation_returns']
        require(len(returns) == 1 and returns[0]['case'] == 'overwrite_cancel' and returns[0]['returned'] is False
            and returns[0]['destination'] == str(self.existing) and returns[0]['parent_hwnd'] == int(self.frame.GetHandle())
            and returns[0]['thread'] == self.report['main_thread'], 'The unchanged actual confirmation did not return False.')
        require(self.existing.read_bytes() == b'Existing BRF must remain unchanged.\r\n', 'Native No changed the existing destination.')
        refusal.update(closed=True, preserved_sha256=digest(self.existing))

    def invoke(self):
        try:
            binding = self.frame.keyboard_commands.bindings['conversion.braille']
            require(binding.item.IsEnabled(), 'The registered Braille menu command is not enabled.')
            self.report['menu_events'].append(dict(case=self.case, command='conversion.braille', native_id=binding.item.GetId()))
            event = self.wx.CommandEvent(self.wx.EVT_MENU.typeId, binding.item.GetId())
            event.SetEventObject(self.frame)
            require(self.frame.GetEventHandler().ProcessEvent(event), 'The actual bound Braille menu handler did not run.')
        except BaseException:
            self.fail(traceback.format_exc())

    def finish(self, *, output=None, expected_status=None, resolver_count=0):
        yield from self.wait(self.settled, 'The real Braille modal/worker route did not finish.', 30)
        if expected_status is not None:
            yield from self.wait(lambda: self.frame.status.GetValue() == expected_status
                and self.frame.status.HasFocus() and self.owned(self.frame.GetTitle()), 'The exact localized completed/refused status did not settle.')
            self.providers('status', [self.field('status', self.frame.status, self.labels['status'], 'text', value=expected_status)])
        calls = self.report['runtime']['resolver_calls'][self.before_calls:]
        require(len(calls) == resolver_count and all(row['thread'] != self.report['main_thread'] for row in calls),
                'The actual DesktopFrame translator worker count or thread differs from this route.')
        require({path.name: digest(path) for path in self.sources} == self.originals, 'The native route changed an original source.')
        require(self.existing.read_bytes() == b'Existing BRF must remain unchanged.\r\n',
                'The native route changed the retained existing destination.')
        require({path.name for path in self.evidence.iterdir()} == self.expected_files,
                'The route left an unexpected output or staging file.')
        require(not list(self.library.root.glob('*.brf')) and not list(self.library.root.glob('*.braille.txt')),
                'The native route published an output inside its private library.')
        self.report['cases'].append(dict(case=self.case, status='PASS', original_sha256=dict(self.originals),
            output=output, completed_status=expected_status, translator_worker_calls=len(calls),
            existing_sha256=digest(self.existing), retained_files=sorted(self.expected_files)))
        write_report(self.args.report, self.report)

    def scenario(self):
        wx, labels = self.wx, self.labels
        yield from self.wait(lambda: self.settled() and self.frame.active == (self.workspace, None)
                            and self.owned(self.frame.GetTitle()), 'The actual desktop library did not settle in foreground.')
        for case in CASES:
            self.case = self.report['current_case'] = case
            self.before_calls = len(self.report['runtime']['resolver_calls'])
            index = {'brf_uk': 0, 'brf_en_g1': 1, 'brf_en_g2': 2, 'brf_sk': 3}.get(case, 1)
            unicode = case in ('unicode_compatibility', 'source_destination_refused')
            target = self.evidence / (case + ('.braille.txt' if unicode else '.brf'))
            self.wx.CallAfter(self.invoke)
            yield from self.pick(labels['source'], None if case == 'source_cancel' else self.sources[index])
            if case == 'source_cancel':
                yield from self.finish()
                continue
            yield from self.choose('table', index, cancel=case == 'table_cancel')
            if case == 'table_cancel':
                yield from self.finish()
                continue
            yield from self.choose('format', 0 if unicode else 1, cancel=case == 'format_cancel')
            if case == 'format_cancel':
                yield from self.finish()
                continue
            if not unicode:
                cells = 0 if case == 'layout_invalid' else 1 if case == 'overflow_refused' else 40
                yield from self.layout(cells, cancel=case == 'layout_cancel')
                if case in ('layout_cancel', 'layout_invalid'):
                    yield from self.finish(expected_status=labels['invalid'] if case == 'layout_invalid' else None)
                    continue
            if case == 'overwrite_cancel':
                target = self.existing
            if case == 'source_destination_refused':
                target = self.sources[index]
            if case == 'private_destination_refused':
                target = self.library.root / 'forbidden.brf'
            yield from self.pick(labels['unicode_target'] if unicode else labels['target'],
                                 None if case == 'destination_cancel' else target)
            if case == 'overwrite_cancel':
                self.active_title = labels['replace']
                yield from self.decline_replacement()
                yield from self.finish()
            elif case == 'overflow_refused':
                yield from self.finish(expected_status=labels['overflow'], resolver_count=1)
            elif case in ('source_destination_refused', 'private_destination_refused'):
                yield from self.wait(self.settled, 'The protected target refusal did not settle.')
                value = self.frame.status.GetValue()
                prefix = 'Braille export could not start: ' if self.args.language == 'en' else 'Не вдалося розпочати експорт шрифтом Брайля: '
                detail = ('The original source file is immutable. Choose a separate reading-copy or project filename.'
                    if case == 'source_destination_refused' else 'Choose an export destination outside the private library folder.')
                if self.args.language == 'uk':
                    detail = ('Початковий файл джерела незмінний. Виберіть окреме ім’я файла копії для читання або проєкту.'
                        if case == 'source_destination_refused' else 'Виберіть місце експорту поза приватною папкою бібліотеки.')
                require(value == prefix + detail, 'The actual protected-target refusal is absent: ' + value)
                if case == 'private_destination_refused':
                    require(not target.exists(), 'The private-library target was created.')
                yield from self.finish(expected_status=value)
            elif case == 'destination_cancel':
                yield from self.finish()
            else:
                expected = labels['unicode_complete' if unicode else 'complete'].format(path=target)
                yield from self.wait(lambda: self.settled() and target.is_file(), 'The actual native translator worker did not publish its output.', 30)
                evidence = output_evidence(target, index, self.mapping, unicode=unicode)
                self.expected_files.add(target.name)
                yield from self.finish(output=evidence, expected_status=expected, resolver_count=1)
        require([row['case'] for row in self.report['cases']] == list(CASES), 'The complete ordered native BRF route inventory differs.')

    def fail(self, error):
        self.errors.append(error)
        self.report.setdefault('primary_error', error)
        self.report['error'] = '\n'.join(self.errors)
        self.done = True
        try:
            hwnd, pid = self.native.owner()
            self.report['failure_foreground'] = dict(hwnd=hwnd, pid=pid, title=self.native.text(hwnd),
                children=self.native.children(hwnd) if pid == os.getpid() else [])
            write_report(self.args.report, self.report)
            replacement = self.replacement_snapshot()
            if replacement is not None:
                # Cleanup follows the same exact owned negative decision; it
                # cannot change a FAIL receipt into accepted native evidence.
                self.report['failure_cleanup'] = dict(method='OWNED_FOCUSED_NATIVE_NO_ENTER', snapshot=replacement)
                self.key(replacement['caption'], self.wx.WXK_RETURN)
            elif pid == os.getpid() and self.native.text(hwnd) != self.labels['replace']:
                self.simulator.Char(self.wx.WXK_ESCAPE)
            for window in list(self.wx.GetTopLevelWindows()):
                if isinstance(window, self.wx.Dialog) and not isinstance(window, (self.wx.FileDialog, self.wx.MessageDialog)) and window.IsModal():
                    window.EndModal(self.wx.ID_CANCEL)
        except BaseException:
            self.errors.append(traceback.format_exc())

    def run(self):
        from carr_library.application import LibraryApp
        from carr_library.ui.desktop_app import DesktopFrame
        from carr_library.ui.export_destination import _confirm_replace
        with TemporaryDirectory(prefix='res13-brf-native-') as temporary:
            self.library = LibraryApp(Path(temporary).resolve(strict=True) / 'library')
            self.report['owned_library_root'] = str(self.library.root)
            self.workspace = self.library.create_workspace('Synthetic BRF interchange')
            self.sources = [self.evidence / ('source-' + str(index) + '.txt') for index in range(4)]
            for index, source in enumerate(self.sources):
                source.write_bytes(fixture_bytes(index))
            self.originals = {source.name: digest(source) for source in self.sources}
            self.report['original_sha256'] = dict(self.originals)
            self.existing = self.evidence / 'existing.brf'
            self.existing.write_bytes(b'Existing BRF must remain unchanged.\r\n')
            self.expected_files = {'en-us-brf.dis', 'existing.brf', *(path.name for path in self.sources)}
            self.frame = DesktopFrame(self.library, ui_language=self.args.language)
            self.report['desktop_hwnd'] = int(self.frame.GetHandle())
            self.app.SetTopWindow(self.frame)
            self.frame.Show()
            self.frame.Raise()
            self.frame._open_workspace(self.workspace)
            procedure = self.scenario()
            previous_profile = sys.getprofile()
            self.report['confirmation_returns'] = []

            def observe_confirmation(frame, event, result):
                if frame.f_code is _confirm_replace.__code__ and event == 'return':
                    parent = frame.f_locals.get('parent')
                    self.report['confirmation_returns'].append(dict(case=self.case, returned=result,
                        destination=str(frame.f_locals.get('destination')), thread=get_ident(),
                        parent_hwnd=int(parent.GetHandle()) if parent is self.frame else None))
                if previous_profile is not None:
                    previous_profile(frame, event, result)

            def drive():
                if self.done:
                    return
                try:
                    require(monotonic() < self.deadline, 'The native BRF probe exceeded its finite deadline.')
                    next(procedure)
                except StopIteration:
                    self.done = True
                except BaseException:
                    self.fail(traceback.format_exc())
                else:
                    self.timers.append(self.wx.CallLater(30, drive))

            try:
                sys.setprofile(observe_confirmation)
                self.wx.CallAfter(drive)
                while not self.done:
                    self.app.Yield()
                    self.wx.MilliSleep(15)
                require(not self.errors, '\n'.join(self.errors))
            finally:
                sys.setprofile(previous_profile)
                self.done = True
                for timer in self.timers:
                    timer.Stop()
                self.frame._closing = True
                self.frame.cancel_event.set()
                self.frame.executor.shutdown(wait=True, cancel_futures=True)
                self.frame.Destroy()
                self.app.Yield()
                self.activation = None
        self.report['owned_library_removed'] = not Path(temporary).exists()
        require(self.report['owned_library_removed'], 'The disposable native library remains after cleanup.')


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--stage', choices=('runtime', 'dialogs'), required=True)
    parser.add_argument('--language', choices=('en', 'uk'), default='en')
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--portable', type=Path, required=True)
    parser.add_argument('--runtime-receipt', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--timeout', type=int, default=300)
    args = parser.parse_args(argv)
    report = dict(status='FAIL', stage=args.stage, language=args.language, source_commit=args.source_commit,
        main_thread=get_ident(), product_pid=os.getpid(), cases=[], keyboard_events=[], provider_stages=[], menu_events=[],
        file_picker_inputs=[], selections=[], layout_inputs=[], application_installed=False,
        physical_keyboard='NOT_RUN', physical_braille_display='NOT_RUN', human_language_acceptance='NOT_RUN',
        nvda_speech='NOT_RUN', installed_runtime_discovery='NOT_RUN', application_build='NOT_RUN', application_install='NOT_RUN')
    settled = Event()

    def watchdog():
        if not settled.wait(args.timeout + 90):
            report.update(status='FAIL', watchdog_error='The actual native BRF workflow exceeded its watchdog.')
            report.setdefault('error', report['watchdog_error'])
            write_report(args.report, report)
            os._exit(124)

    try:
        require(sys.platform == 'win32' and sys.flags.isolated and sys.dont_write_bytecode,
                'The actual source probe requires Windows Python -I -B.')
        require(0 < args.timeout <= 300 and not list(importlib.metadata.distributions(name='universal-research-library')),
                'Use a bounded source-only probe without an installed application.')
        Thread(target=watchdog, daemon=True).start()
        sys.path.insert(0, str(ROOT / 'scripts'))
        from windows_incremental_backup_smoke import source_checkout, source_module_proof, _blob
        context = source_checkout(ROOT / 'src', args.source_commit)
        helpers = ('scripts/windows_brf_export_smoke.py', 'scripts/prepare_nvda_portable.py',
            'scripts/windows_incremental_backup_smoke.py', 'tests/ui/native_application_recovery_smoke.py',
            'tests/ui/probe_literature_matrix_providers.py', 'tests/ui/probe_catalog_quality_providers.py')
        for name in helpers:
            path = ROOT / name
            require(_blob(path.read_bytes()) == context['inventory'].get(path.relative_to(context['repository']).as_posix()),
                    'A native dependency differs from the exact committed source: ' + name)
        report['helper_sha256'] = {name: digest(ROOT / name) for name in helpers}
        sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]
        evidence = args.report.resolve().with_suffix('')
        evidence.mkdir(parents=True, exist_ok=False)
        report['evidence_directory'] = evidence.name
        with actual_runtime(args, report, evidence) as mapping:
            if args.stage == 'runtime':
                run_runtime(report, evidence, mapping)
            else:
                Probe(report, args, evidence, mapping).run()
        repeated = source_checkout(context['source'], args.source_commit)
        require(repeated['tree'] == context['tree'], 'The admitted source tree changed during actual execution.')
        report['source_tree'] = context['tree']
        report['source_modules'] = source_module_proof(context, [name for name in sys.modules
            if name == 'carr_library' or name.startswith('carr_library.')])
        report['status'] = 'PASS'
    except Exception:
        report.update(status='FAIL', error=traceback.format_exc())
    finally:
        settled.set()
    write_report(args.report, report)
    print(json.dumps(report, ensure_ascii=True), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
