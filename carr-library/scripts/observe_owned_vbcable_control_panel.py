"""Read the pinned VB-CABLE panel on this attempt's newly owned adapter.

Run only before NVDA starts or after all owned NVDA processes have exited.
This diagnostic never qualifies speech, sound, or an acceptance scenario. The
default observer sends no menu commands and changes no settings. The explicit
--enable-owned-loopback mode, only before NVDA, may enable the documented
loopback option on this freshly owned adapter. Neither mode opens audio streams.
The vendor's owner-drawn statistics are retained as original window pixels;
unexposed numeric text is never inferred from static labels.
"""
from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager
import ctypes
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import struct
import subprocess
import sys
import threading
import time
import zlib


CHECKOUT = Path(__file__).resolve().parents[1]
PANEL = 'VBCABLE_ControlPanel.exe'
PANEL_BYTES = 930848
PANEL_SHA256 = '057d0965a633924acbb6bf6f74f3920e7abc65920f56976bb1d8d1e9fb8c43a1'
SIGNER = '762B6D6B2958E709F24C8DEA080150E2D4FB5889'
WINDOW_CLASS = 'VBCABLE0ControlPanel0MainWindow0'
# The pinned pack46 binary formats these exact two embedded strings through
# "%s (Version %s)" immediately before CreateWindowExA (VA 0x4096c7..0x4096e7).
WINDOW_TITLE = 'VB-Audio Virtual Cable Control Panel (Version 3.3.2.0)'
LOOPBACK_ID = 99
VOLUME_ID = 98
SOURCE_INPUTS = (
    'scripts/observe_owned_vbcable_control_panel.py', 'scripts/prepare_owned_audio_gain.py',
    'scripts/prepare_nvda_portable.py', 'scripts/ci_check.py',
    'scripts/windows_wasapi_capture.py', 'scripts/windows_render_endpoints.py',
    'scripts/windows_nvda_reader_smoke.py', 'scripts/nvda_render_capture.py',
    'src/carr_library/audio/capture_process.py', 'src/carr_library/audio/capture_types.py',
    'src/carr_library/audio/cleanup.py', 'src/carr_library/audio/windows_job.py',
    'src/carr_library/file_publication.py',
)
P = ctypes.c_void_p
U = ctypes.c_uint32
I = ctypes.c_int32
UP = ctypes.c_size_t
IP = ctypes.c_ssize_t


def require(value, message):
    if not value:
        raise RuntimeError(message)


def load(name):
    require(name in ('prepare_owned_audio_gain', 'prepare_nvda_portable',
                     'windows_nvda_reader_smoke', 'windows_wasapi_capture',
                     'windows_render_endpoints'), 'Unexpected diagnostic helper.')
    path = CHECKOUT / 'scripts' / (name + '.py')
    key = '_vbcable_observer_' + name
    spec = importlib.util.spec_from_file_location(key, path)
    require(spec is not None and spec.loader is not None, 'Diagnostic helper is absent.')
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    spec.loader.exec_module(module)
    require(Path(module.__file__).resolve() == path.resolve(), 'Diagnostic helper origin changed.')
    return module


def admit_source(commit):
    load('prepare_owned_audio_gain').admit_source(commit)
    for args in (['ls-files', '--error-unmatch', '--', *SOURCE_INPUTS],
                 ['diff', '--no-ext-diff', '--exit-code', 'HEAD', '--', *SOURCE_INPUTS]):
        outcome = subprocess.run(['git', '--no-replace-objects', *args], cwd=CHECKOUT,
                                 capture_output=True, timeout=10, check=False)
        require(outcome.returncode == 0, 'Use only unchanged committed diagnostic inputs.')


def _api(dll, name, result, *arguments):
    function = getattr(dll, name)
    function.restype, function.argtypes = result, list(arguments)
    return function


@contextmanager
def held_panel(path):
    """Deny writes/deletion while hashing, verifying, running and observing."""
    import msvcrt
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and not
            getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            'The control panel must be an ordinary original package file.')
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    create = _api(kernel, 'CreateFileW', P, ctypes.c_wchar_p, U, U, P, U, U, P)
    close = _api(kernel, 'CloseHandle', I, P)
    handle = create(str(path), 0x80000000, 1, None, 3, 0x80, None)
    require(handle not in (None, P(-1).value), 'Cannot hold the exact control panel read-only.')
    try:
        descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        close(handle)
        raise
    with os.fdopen(descriptor, 'rb', buffering=0) as stream:
        verify_panel_stream(stream)
        primary = None
        try:
            yield stream
        except BaseException as error:
            primary = error
            raise
        finally:
            try:
                verify_panel_stream(stream)
            except BaseException as error:
                if primary is None:
                    raise
                primary.add_note('Held panel readback also failed: ' + str(error))


def verify_panel_stream(stream):
    stream.seek(0)
    data = stream.read(PANEL_BYTES + 1)
    require(len(data) == PANEL_BYTES and hashlib.sha256(data).hexdigest() == PANEL_SHA256,
            'The held original control-panel bytes changed.')
    stream.seek(0)


def signature_output(raw):
    raw = b'' if raw is None else raw
    require(type(raw) is bytes, 'Native signature output is not original bytes.')
    preview = raw[:8192]
    return dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
                base64=base64.b64encode(preview).decode('ascii'),
                utf8_preview=preview.decode('utf-8', errors='replace'),
                truncated=len(raw) > len(preview))


def verify_signature(path, *, evidence=None):
    # The binary remains held with FILE_SHARE_READ throughout this real Windows
    # trust check. The embedded certificate alone is not a trust assertion.
    command = """$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
try {
$s = Get-AuthenticodeSignature -LiteralPath $env:CARR_PANEL_SIGNATURE_PATH
$row = [ordered]@{status=[string]$s.Status; signature_type=[string]$s.SignatureType;
thumbprint=$s.SignerCertificate.Thumbprint; subject=$s.SignerCertificate.Subject;
timestamp_thumbprint=$s.TimeStamperCertificate.Thumbprint}
[Console]::Out.WriteLine(($row | ConvertTo-Json -Compress))
} catch {
$detail = $_.Exception.ToString() + [Environment]::NewLine + $_.FullyQualifiedErrorId
if ($detail.Length -gt 4096) { $detail = $detail.Substring(0, 4096) }
[Console]::Error.WriteLine($detail)
exit 1
}
"""
    shell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    # A Python child of pwsh can inherit that different host's module search
    # path. This operation needs only the selected Windows host's own modules.
    environment = {key: value for key, value in os.environ.items()
                   if key.casefold() != 'psmodulepath'}
    environment.update(CARR_PANEL_SIGNATURE_PATH=str(path),
                       PSMODULEPATH=str(shell.parent / 'Modules'))
    encoded = base64.b64encode(command.encode('utf-16-le')).decode('ascii')
    probe = dict(shell=str(shell), literal_path=str(path), command_encoding='BASE64_UTF16LE',
                 command_sha256=hashlib.sha256(command.encode('utf-8')).hexdigest(),
                 module_path=environment['PSMODULEPATH'], process_status='STARTING',
                 trust_admission='REFUSED')
    if evidence is not None:
        evidence['signature_probe'] = probe
    try:
        outcome = subprocess.run([str(shell), '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
            env=environment, capture_output=True, timeout=20, check=False)
    except subprocess.TimeoutExpired as error:
        probe.update(process_status='TIMEOUT', timeout_seconds=20,
                     stdout=signature_output(error.stdout), stderr=signature_output(error.stderr),
                     error_type=type(error).__name__, error=str(error)[:4096])
        raise
    except OSError as error:
        probe.update(process_status='START_FAILED', error_type=type(error).__name__,
                     error=str(error)[:4096])
        raise
    probe.update(process_status='EXITED', returncode=outcome.returncode,
                 stdout=signature_output(outcome.stdout), stderr=signature_output(outcome.stderr))
    require(len(outcome.stdout) <= 8192 and len(outcome.stderr) <= 8192,
            'Signature diagnostics exceeded their finite bound.')
    require(type(outcome.returncode) is int and outcome.returncode == 0,
            'Windows signature verification failed; original bounded diagnostics are in signature_probe.')
    row = json.loads(outcome.stdout.decode('utf-8-sig'))
    require(type(row) is dict and row.get('status') == 'Valid'
            and row.get('signature_type') == 'Authenticode' and row.get('thumbprint') == SIGNER
            and type(row.get('subject')) is str
            and row['subject'].startswith('CN=BUREL VINCENT Entrepreneur individuel,'),
            'Windows did not trust the exact original vendor control panel.')
    probe['trust_admission'] = 'ACCEPTED'
    return row


def require_quiet(processes, *, allow_panel_pid=None):
    require(type(processes) is list and len(processes) <= 4096,
            'The native process inventory is absent or unbounded.')
    for row in processes:
        require(type(row) is dict and type(row.get('pid')) is int and row['pid'] > 0
                and type(row.get('name')) is str, 'Malformed process observation.')
        name = row['name'].casefold()
        require(name not in ('nvda.exe', 'nvda_nouiaccess.exe', 'nvda_slave.exe'),
                'Run the passive panel diagnostic only when all NVDA processes are absent.')
        require(name != PANEL.casefold() or row['pid'] == allow_panel_pid,
                'A pre-existing or foreign VB-CABLE panel must not be used or closed.')


def owned_rows(rows, selected):
    require(type(rows) is list and 0 < len(rows) <= 256, 'Invalid native endpoint inventory.')
    require(len({row.get('endpoint_id') for row in rows}) == len(rows),
            'Repeated native endpoint IDs are ambiguous.')
    own = [row for row in rows if row.get('adapter_instance_id') == selected['adapter_instance_id']]
    require(len(own) == 2 and selected in own and {row.get('form_factor') for row in own} == {1, 2}
            and all(type(row.get('form_factor')) is int and row.get('state') == 1
                    and row.get('data_flow') == 'eRender' and row.get('connector_count') == 1
                    and row.get('adapter_device_id') == selected['adapter_device_id'] for row in own),
            'Require the exact owned active Speakers and Line render topology.')
    return sorted(own, key=lambda row: row['endpoint_id'])


def loopback_row(menu):
    require(type(menu) is list and 0 < len(menu) <= 160,
            'The original native panel menu is absent or unbounded.')
    rows = [row for row in menu if type(row) is dict and row.get('id') == LOOPBACK_ID]
    require(len(rows) == 1, 'The documented loopback control is ambiguous.')
    row = rows[0]
    require(row.get('text') == 'Enable Loopback Streaming'
            and type(row.get('checked')) is bool and type(row.get('disabled')) is bool
            and type(row.get('native_flags')) is int and 0 <= row['native_flags'] < 0xFFFFFFFF
            and row['checked'] == bool(row['native_flags'] & 8)
            and row['disabled'] == bool(row['native_flags'] & 3),
            'The exact native loopback state is malformed.')
    return row


def prepared_loopback_menu(before, after):
    expected = [dict(row) for row in before]
    row = loopback_row(expected)
    row.update(checked=True, native_flags=row['native_flags'] | 8)
    require(after == expected, 'Loopback preparation changed another native menu state.')


def _open_passive(native, capture, ole):
    """Only MMDevice, endpoint gain and session enumeration; no audio client."""
    native.thread, native.ole = threading.get_ident(), ole
    _api(ole, 'CoInitializeEx', I, P, U)
    _api(ole, 'CoUninitialize', None)
    _api(ole, 'CoTaskMemFree', None, P)
    _api(ole, 'CoCreateInstance', I, ctypes.POINTER(capture.GUID), P, U,
         ctypes.POINTER(capture.GUID), ctypes.POINTER(P))
    code = int(ole.CoInitializeEx(None, 0)) & 0xFFFFFFFF
    require(code in (0, 1), 'Cannot initialize passive audio COM observation.')
    native.initialized = True
    clsid = capture._guid('BCDE0395-E52F-467C-8E3D-C4579291692E')
    iid = capture._guid('A95664D2-9614-4F35-A746-DE8DB63617E6')
    result = P()
    code = int(ole.CoCreateInstance(ctypes.byref(clsid), None, 1,
               ctypes.byref(iid), ctypes.byref(result))) & 0xFFFFFFFF
    require(code == 0, 'Cannot create passive MMDevice enumerator.')
    enumerator = native._owned(result, 'MMDeviceEnumerator')
    native.device = native._interface(enumerator, 5, (ctypes.c_wchar_p,),
                                     (native.endpoint_id,), 'IMMDeviceEnumerator.GetDevice')
    iid = capture._guid('1BE09788-6894-4089-8586-9A2A6C265AC5')
    native.endpoint = native._interface(native.device, 0, (ctypes.POINTER(capture.GUID),),
        (ctypes.byref(iid),), 'IMMDevice.QueryInterface(IMMEndpoint)')
    capture._same_endpoint(native.snapshot(), native.endpoint_id)


def passive_levels(endpoint, capture):
    native = capture._NativeWasapi(endpoint['endpoint_id'])
    primary = None
    try:
        _open_passive(native, capture, ctypes.WinDLL('ole32', use_last_error=True))
        result = native.render_levels()
        require(result.get('endpoint_id') == endpoint['endpoint_id'], 'Passive session target changed.')
        return result
    except BaseException as error:
        primary = error
        raise
    finally:
        if native.thread is not None:
            try:
                native.close()
            except BaseException as error:
                if primary is None:
                    raise
                primary.add_note('Passive COM cleanup also failed: ' + str(error))


class Rect(ctypes.Structure):
    _fields_ = [('left', I), ('top', I), ('right', I), ('bottom', I)]


class ProcessEntry(ctypes.Structure):
    _fields_ = [('size', U), ('usage', U), ('pid', U), ('heap', UP), ('module', U),
               ('threads', U), ('parent', U), ('priority', I), ('flags', U),
               ('name', ctypes.c_wchar * 260)]


class BitmapInfo(ctypes.Structure):
    _fields_ = [('size', U), ('width', I), ('height', I), ('planes', ctypes.c_uint16),
               ('bits', ctypes.c_uint16), ('compression', U), ('image_bytes', U),
               ('x_pixels', I), ('y_pixels', I), ('colors', U), ('important', U)]


def png_from_bgra(width, height, pixels):
    require(type(width) is int and type(height) is int and 0 < width <= 1600
            and 0 < height <= 1200 and len(pixels) == width * height * 4,
            'Native control-panel image exceeds its fixed bounds.')
    def chunk(name, data):
        return struct.pack('>I', len(data)) + name + data + struct.pack('>I', zlib.crc32(name + data))
    scan = bytearray()
    for y in range(height):
        scan.append(0)
        row = pixels[y * width * 4:(y + 1) * width * 4]
        for x in range(0, len(row), 4):
            scan.extend((row[x + 2], row[x + 1], row[x]))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(bytes(scan))) + chunk(b'IEND', b''))


class NativePanel:
    def __init__(self, *, evidence=None):
        require(sys.platform == 'win32', 'Native panel observation requires Windows.')
        self.evidence = evidence if evidence is not None else {}
        self.user = ctypes.WinDLL('user32', use_last_error=True)
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.gdi = ctypes.WinDLL('gdi32', use_last_error=True)
        self.callback = ctypes.WINFUNCTYPE(I, P, IP)
        for name, result, args in (
            ('EnumWindows', I, (self.callback, IP)), ('EnumChildWindows', I, (P, self.callback, IP)),
            ('GetWindowThreadProcessId', U, (P, ctypes.POINTER(U))),
            ('GetClassNameW', I, (P, ctypes.c_wchar_p, I)),
            ('GetWindowTextW', I, (P, ctypes.c_wchar_p, I)),
            ('GetMenu', P, (P,)), ('GetSubMenu', P, (P, I)),
            ('GetMenuItemCount', I, (P,)), ('GetMenuItemID', U, (P, I)),
            ('GetMenuState', U, (P, U, U)),
            ('GetMenuStringW', I, (P, U, ctypes.c_wchar_p, I, U)),
            ('SendMessageTimeoutW', IP, (P, U, UP, IP, U, U, ctypes.POINTER(UP))),
            ('GetClientRect', I, (P, ctypes.POINTER(Rect))), ('GetDC', P, (P,)),
            ('ReleaseDC', I, (P, P)), ('GetForegroundWindow', P, ()),
            ('IsWindowVisible', I, (P,)), ('IsIconic', I, (P,)),
        ):
            _api(self.user, name, result, *args)

    def processes(self):
        create = _api(self.kernel, 'CreateToolhelp32Snapshot', P, U, U)
        first = _api(self.kernel, 'Process32FirstW', I, P, ctypes.POINTER(ProcessEntry))
        following = _api(self.kernel, 'Process32NextW', I, P, ctypes.POINTER(ProcessEntry))
        close = _api(self.kernel, 'CloseHandle', I, P)
        handle = create(2, 0)
        require(handle not in (None, P(-1).value), 'Cannot obtain native process inventory.')
        primary = None
        try:
            row = ProcessEntry(size=ctypes.sizeof(ProcessEntry))
            require(bool(first(handle, ctypes.byref(row))), 'Cannot read native process inventory.')
            result = []
            while True:
                if row.pid:
                    result.append(dict(pid=int(row.pid), name=row.name))
                require(len(result) <= 4096, 'Native process inventory exceeded its bound.')
                if not following(handle, ctypes.byref(row)):
                    require(ctypes.get_last_error() == 18, 'Native process enumeration failed.')
                    return result
        except BaseException as error:
            primary = error
            raise
        finally:
            try:
                require(bool(close(handle)), 'Native process snapshot cleanup failed.')
            except BaseException as error:
                if primary is None:
                    raise
                primary.add_note('Native process snapshot cleanup also failed: ' + str(error))

    def pid(self, hwnd):
        value = U()
        require(bool(self.user.GetWindowThreadProcessId(hwnd, ctypes.byref(value))),
                'The observed owned window disappeared.')
        return value.value

    def text(self, hwnd, *, class_name=False):
        text = ctypes.create_unicode_buffer(1024)
        function = self.user.GetClassNameW if class_name else self.user.GetWindowTextW
        size = function(hwnd, text, len(text))
        require(0 <= size < len(text) - 1, 'Native window text exceeded its bound.')
        return text.value

    def windows(self, pid):
        windows, errors = [], []
        @self.callback
        def callback(hwnd, unused):
            try:
                # Unrelated top-level windows may close during enumeration.
                # Identity becomes mandatory once this process is selected.
                value = U()
                live = self.user.GetWindowThreadProcessId(hwnd, ctypes.byref(value))
                if live and value.value == pid:
                    windows.append(int(hwnd))
                require(len(windows) <= 16, 'Owned panel window count exceeded its bound.')
                return 1
            except BaseException as error:
                errors.append(error)
                return 0
        ok = self.user.EnumWindows(callback, 0)
        if errors:
            raise errors[0]
        require(bool(ok), 'Cannot enumerate the owned panel windows.')
        return windows

    def require_window(self, hwnd, pid):
        observed = dict(hwnd=int(hwnd), expected_pid=pid)
        try:
            observed['pid'] = self.pid(hwnd)
            observed['class_name'] = self.text(hwnd, class_name=True)
            observed['title'] = self.text(hwnd)
        except BaseException as error:
            observed['read_error'] = str(error)[:512]
            self.record_window(observed)
            raise
        self.record_window(observed)
        require(observed['pid'] == pid and observed['class_name'] == WINDOW_CLASS,
                'Refuse a foreign or changed native panel window.')
        require(observed['title'] == WINDOW_TITLE, 'The pinned panel window title differs.')

    def record_window(self, observed):
        records = self.evidence.setdefault('window_observations', [])
        if observed not in records:
            if len(records) < 32:
                records.append(observed)
            else:
                records[-1] = observed
                self.evidence['window_observations_truncated'] = True

    def message(self, hwnd, message, wparam=0, lparam=0):
        require(message in (0x0010, 0x0116, 0x0117),
                'Only ordinary close and read-only menu initialization messages are permitted.')
        outcome = UP()
        require(bool(self.user.SendMessageTimeoutW(hwnd, message, wparam, lparam,
                    0x0001 | 0x0002 | 0x0020, 1000, ctypes.byref(outcome))),
                'Owned panel message exceeded its bounded native call.')

    def menu(self, hwnd, pid):
        self.require_window(hwnd, pid)
        menu = self.user.GetMenu(hwnd)
        require(bool(menu), 'The pinned panel has no native menu.')
        self.message(hwnd, 0x0116, menu)
        result = []
        count = self.user.GetMenuItemCount(menu)
        require(1 <= count <= 4, 'Unexpected control-panel menu structure.')
        for index in range(count):
            sub = self.user.GetSubMenu(menu, index)
            require(bool(sub), 'The expected native panel submenu is absent.')
            self.message(hwnd, 0x0117, sub, index)
            length = self.user.GetMenuItemCount(sub)
            require(1 <= length <= 40, 'Unexpected control-panel submenu size.')
            for position in range(length):
                ident = int(self.user.GetMenuItemID(sub, position))
                require(ident != 0xFFFFFFFF, 'Unexpected nested panel submenu.')
                if not ident:
                    continue
                caption = ctypes.create_unicode_buffer(256)
                size = self.user.GetMenuStringW(sub, ident, caption, len(caption), 0)
                flags = int(self.user.GetMenuState(sub, ident, 0))
                require(0 < size < len(caption) - 1 and flags != 0xFFFFFFFF,
                        'Cannot read an original panel menu item.')
                result.append(dict(id=ident, text=caption.value, checked=bool(flags & 8),
                                   disabled=bool(flags & 3), native_flags=flags))
        require(len({row['id'] for row in result}) == len(result), 'Ambiguous panel command IDs.')
        for ident, text in ((LOOPBACK_ID, 'Enable Loopback Streaming'),
                            (VOLUME_ID, 'Enable Windows Volume Control')):
            require(len([row for row in result if row['id'] == ident and row['text'] == text]) == 1,
                    'The exact documented panel menu item is absent or changed.')
        self.require_window(hwnd, pid)
        return result

    def enable_loopback(self, hwnd, pid, expected_menu):
        # This is deliberately separate from message(): the ordinary observer
        # cannot send WM_COMMAND. Only explicit owned preparation reaches here.
        self.require_window(hwnd, pid)
        current = self.menu(hwnd, pid)
        require(current == expected_menu, 'Native panel state changed before loopback preparation.')
        row = loopback_row(current)
        require(not row['checked'] and not row['disabled'],
                'Only the unchecked enabled loopback control may be activated.')
        self.require_window(hwnd, pid)
        outcome = UP()
        require(bool(self.user.SendMessageTimeoutW(hwnd, 0x0111, LOOPBACK_ID, 0,
                    0x0001 | 0x0002 | 0x0020, 1000, ctypes.byref(outcome))),
                'Owned loopback menu command exceeded its bounded native call.')
        self.require_window(hwnd, pid)

    def screenshot(self, hwnd, pid, path):
        self.require_window(hwnd, pid)
        rect = Rect()
        require(bool(self.user.GetClientRect(hwnd, ctypes.byref(rect))), 'Cannot read panel bounds.')
        width, height = rect.right - rect.left, rect.bottom - rect.top
        require(0 < width <= 1600 and 0 < height <= 1200, 'Control-panel dimensions exceed their bound.')
        create_dc = _api(self.gdi, 'CreateCompatibleDC', P, P)
        create_bitmap = _api(self.gdi, 'CreateDIBSection', P, P, ctypes.POINTER(BitmapInfo), U,
                             ctypes.POINTER(P), P, U)
        select = _api(self.gdi, 'SelectObject', P, P, P)
        copy = _api(self.gdi, 'BitBlt', I, P, I, I, I, I, P, I, I, U)
        delete = _api(self.gdi, 'DeleteObject', I, P)
        delete_dc = _api(self.gdi, 'DeleteDC', I, P)
        dc = memory = bitmap = old = None
        primary = None
        try:
            dc = self.user.GetDC(hwnd)
            require(bool(dc), 'Cannot read the owned client pixels.')
            memory = create_dc(dc)
            require(bool(memory), 'Cannot allocate the bounded diagnostic image.')
            info = BitmapInfo(size=ctypes.sizeof(BitmapInfo), width=width, height=-height,
                              planes=1, bits=32, image_bytes=width * height * 4)
            pixels = P()
            bitmap = create_bitmap(dc, ctypes.byref(info), 0, ctypes.byref(pixels), None, 0)
            require(bool(bitmap) and bool(pixels.value), 'Cannot allocate the native pixel buffer.')
            old = select(memory, bitmap)
            require(old not in (None, P(-1).value), 'Cannot select the owned bitmap.')
            require(bool(copy(memory, 0, 0, width, height, dc, 0, 0, 0x00CC0020)),
                    'Cannot copy the actual owned client image.')
            raw = png_from_bgra(width, height, ctypes.string_at(pixels, width * height * 4))
            self.require_window(hwnd, pid)
            with path.open('xb') as stream:
                stream.write(raw)
            return dict(path=str(path), bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest(),
                        width=width, height=height, method='GDI_OWNED_CLIENT_PIXELS',
                        visible=bool(self.user.IsWindowVisible(hwnd)),
                        minimized=bool(self.user.IsIconic(hwnd)),
                        foreground=self.user.GetForegroundWindow() == hwnd)
        except BaseException as error:
            primary = error
            raise
        finally:
            release_image_resources(primary,
                [('restore original bitmap', lambda: select(memory, old))]
                    if old not in (None, P(-1).value) else [],
                [('delete owned bitmap', lambda: delete(bitmap))] if bitmap else [],
                [('delete owned image DC', lambda: delete_dc(memory))] if memory else [],
                [('release owned window DC', lambda: self.user.ReleaseDC(hwnd, dc))] if dc else [])

    def snapshot(self, hwnd, pid, image):
        menu = self.menu(hwnd, pid)
        children, errors = [], []
        @self.callback
        def callback(child, unused):
            try:
                require(self.pid(child) == pid, 'A child panel window changed its owner.')
                children.append(dict(hwnd=int(child), class_name=self.text(child, class_name=True),
                                     text=self.text(child)))
                require(len(children) <= 64, 'Panel child count exceeds its bound.')
                return 1
            except BaseException as error:
                errors.append(error)
                return 0
        self.user.EnumChildWindows(hwnd, callback, 0)
        if errors:
            raise errors[0]
        return dict(pid=pid, hwnd=hwnd, class_name=WINDOW_CLASS, title=self.text(hwnd), menu=menu,
            loopback=next(row for row in menu if row['id'] == LOOPBACK_ID),
            windows_volume=next(row for row in menu if row['id'] == VOLUME_ID),
            native_children=children, statistics=dict(status='ORIGINAL_PIXELS_UNPARSED',
                fields=['stream_count', 'internal_sample_rate', 'input_output_formats',
                        'max_latency', 'current_latency', 'dma_size', 'dma_full_half_errors'],
                image=self.screenshot(hwnd, pid, image)))

    def close(self, hwnd, pid):
        self.require_window(hwnd, pid)
        self.message(hwnd, 0x0010)


def release_image_resources(primary, *groups):
    errors = []
    for group in groups:
        for label, release in group:
            try:
                require(release() not in (None, 0, P(-1).value), 'Cannot ' + label + '.')
            except BaseException as error:
                errors.append(error)
    if errors:
        if primary is None:
            raise RuntimeError('Native image cleanup failed: ' + '; '.join(str(error) for error in errors))
        for error in errors:
            primary.add_note('Native image cleanup also failed: ' + str(error))


def observe(panel, endpoint, image, *, native, owner, endpoints, levels, evidence,
            enable_loopback=False):
    require_quiet(native.processes())
    before = owned_rows(endpoints.observe_endpoints(timeout=10.0), endpoint)
    evidence['endpoints_before'] = [dict(endpoint=row, levels=levels(row)) for row in before]
    require_quiet(native.processes())
    process, hwnd, primary = None, None, None
    try:
        process = owner.start_owned_process([str(panel)], cwd=str(panel.parent),
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        evidence['owned_pid'] = process.pid
        deadline = time.monotonic() + 8.0
        while hwnd is None:
            require(process.poll() is None, 'The exact owned control panel exited before observation.')
            candidates = [item for item in native.windows(process.pid)
                          if native.text(item, class_name=True) == WINDOW_CLASS]
            require(len(candidates) <= 1, 'The owned control-panel window is ambiguous.')
            if candidates:
                hwnd = candidates[0]
                break
            require(time.monotonic() < deadline, 'The owned control panel did not open within eight seconds.')
            time.sleep(.1)
        time.sleep(.3)
        require_quiet(native.processes(), allow_panel_pid=process.pid)
        evidence['panel'] = native.snapshot(hwnd, process.pid, image)
        if enable_loopback:
            menu = evidence['panel']['menu']
            row = loopback_row(menu)
            preparation = dict(status='NOT_COMPLETED', command_attempted=False, command_id=LOOPBACK_ID,
                               before=dict(row), after=None)
            evidence['loopback_preparation'] = preparation
            evidence['settings_changed'] = False
            if not row['checked']:
                require(not row['disabled'], 'The native loopback menu control is disabled.')
                require_quiet(native.processes(), allow_panel_pid=process.pid)
                require(owned_rows(endpoints.observe_endpoints(timeout=10.0), endpoint) == before,
                        'The owned topology changed before loopback preparation.')
                require(process.poll() is None, 'The owned panel exited before loopback preparation.')
                preparation['command_attempted'] = True
                # Until the fresh checked-state readback succeeds, a failed
                # native send cannot claim that settings stayed unchanged.
                evidence['settings_changed'] = None
                native.enable_loopback(hwnd, process.pid, menu)
                deadline = time.monotonic() + 2.0
                while True:
                    current = native.menu(hwnd, process.pid)
                    current_row = loopback_row(current)
                    if current_row['checked']:
                        prepared_loopback_menu(menu, current)
                        break
                    require(current == menu, 'Native menu changed without enabling owned loopback.')
                    require(time.monotonic() < deadline,
                            'The owned loopback option did not become checked within two seconds.')
                    time.sleep(.1)
                evidence['settings_changed'] = True
                prepared_image = image.with_name(image.stem + '.prepared.png')
                evidence['panel_after_loopback'] = native.snapshot(hwnd, process.pid, prepared_image)
                prepared_loopback_menu(menu, evidence['panel_after_loopback']['menu'])
                preparation['after'] = dict(loopback_row(evidence['panel_after_loopback']['menu']))
            else:
                preparation['after'] = dict(row)
        after = owned_rows(endpoints.observe_endpoints(timeout=10.0), endpoint)
        require(after == before, 'The complete owned two-endpoint topology changed during observation.')
        evidence['endpoints_after'] = [dict(endpoint=row, levels=levels(row)) for row in after]
        require_quiet(native.processes(), allow_panel_pid=process.pid)
    except BaseException as error:
        primary = error
        raise
    finally:
        if process is not None:
            cleanup_errors = []
            try:
                if process.poll() is None:
                    if hwnd is None:
                        candidates = [item for item in native.windows(process.pid)
                                      if native.text(item, class_name=True) == WINDOW_CLASS]
                        if len(candidates) == 1:
                            hwnd = candidates[0]
                    require(hwnd is not None, 'No owned window is available for ordinary close.')
                    native.close(hwnd, process.pid)
                    process.wait(timeout=3)
                    evidence['ordinary_close'] = 'WM_CLOSE'
                require(process.poll() == 0, 'The owned control panel did not exit normally.')
            except BaseException as error:
                cleanup_errors.append(error)
            try:
                require(owner.stop_owned_process(process) is True, 'The exact panel family did not settle.')
                evidence['owned_family'] = 'SETTLED'
            except BaseException as error:
                cleanup_errors.append(error)
            if cleanup_errors:
                evidence['cleanup_errors'] = [str(error) for error in cleanup_errors]
                if primary is None:
                    raise RuntimeError('; '.join(evidence['cleanup_errors']))
                for error in cleanup_errors:
                    primary.add_note('Owned panel cleanup also failed: ' + str(error))
    require_quiet(native.processes())
    if enable_loopback:
        evidence['loopback_preparation']['status'] = 'PREPARED'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--audio-receipt', type=Path, required=True)
    parser.add_argument('--render-receipt', type=Path, required=True)
    parser.add_argument('--phase', choices=('before-nvda', 'after-nvda'), required=True)
    parser.add_argument('--enable-owned-loopback', action='store_true',
                        help='Prepare only the documented owned loopback option before NVDA starts.')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    require(not args.enable_owned_loopback or args.phase == 'before-nvda',
            'Owned loopback preparation is permitted only before NVDA starts.')
    admit_source(args.source_commit)
    require(not args.output.exists() and args.output.parent.is_dir(), 'Use a new diagnostic output file.')
    image = args.output.with_suffix('.png')
    require(image != args.output and not image.exists(), 'Use a new diagnostic image file.')
    if args.enable_owned_loopback:
        require(not image.with_name(image.stem + '.prepared.png').exists(),
                'Use a new prepared-state diagnostic image file.')
    result = dict(schema=1, status='DIAGNOSTIC_FAILED', mode='READ_ONLY_DIAGNOSTIC',
        nvda_acceptance='NOT_RUN', sound_acceptance='NOT_RUN', settings_changed=False,
        default_route_changed=False, audio_streams_opened=False, phase=args.phase,
        source_commit=args.source_commit, run_id=os.environ['GITHUB_RUN_ID'],
        run_attempt=os.environ['GITHUB_RUN_ATTEMPT'])
    if args.enable_owned_loopback:
        result['mode'] = 'OWNED_LOOPBACK_PREPARATION'
    try:
        inputs = []
        for path in (args.audio_receipt, args.render_receipt):
            require(path.is_file() and 0 < path.stat().st_size <= 4 * 1024**2,
                    'Owned diagnostic prerequisite is absent or unbounded.')
            inputs.append(json.loads(path.read_text(encoding='utf-8-sig')))
        audio, observation = inputs
        temp = Path(os.environ['RUNNER_TEMP']).resolve(strict=True)
        gain = load('prepare_owned_audio_gain')
        endpoint = gain.admit_owned_endpoint(audio, observation, runner_temp=temp,
            run_id=result['run_id'], run_attempt=result['run_attempt'])
        load('windows_nvda_reader_smoke').validate_vbcable_files(
            audio, temp, os.environ['ProgramFiles(x86)'], os.environ['SystemRoot'])
        panel = Path(audio['work_directory']).resolve(strict=True) / 'audio' / 'package' / PANEL
        require(panel.resolve(strict=True) == panel and panel.is_relative_to(temp),
                'The panel is outside the exact owned original package.')
        with held_panel(panel):
            result['binary'] = dict(path=str(panel), bytes=PANEL_BYTES, sha256=PANEL_SHA256)
            result['signature'] = verify_signature(panel, evidence=result)
            capture = load('windows_wasapi_capture')
            observe(panel, endpoint, image, native=NativePanel(evidence=result),
                owner=load('prepare_nvda_portable').process_owner(),
                endpoints=load('windows_render_endpoints'),
                levels=lambda row: passive_levels(row, capture), evidence=result,
                enable_loopback=args.enable_owned_loopback)
        result['held_inputs_unchanged'] = True
        result['status'] = 'PREPARED' if args.enable_owned_loopback else 'OBSERVED'
    except Exception as error:
        result['error'] = str(error)
        result['error_notes'] = getattr(error, '__notes__', [])
    raw = (json.dumps(result, ensure_ascii=True, indent=2) + '\n').encode('ascii')
    require(len(raw) <= 1024 * 1024, 'Panel diagnostics exceeded their finite allowance.')
    with args.output.open('xb') as stream:
        stream.write(raw)
    print(json.dumps(dict(status=result['status'], output=str(args.output),
                         nvda_acceptance='NOT_RUN')), flush=True)
    return 0 if result['status'] in ('OBSERVED', 'PREPARED') else 1


if __name__ == '__main__':
    raise SystemExit(main())
