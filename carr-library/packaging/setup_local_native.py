"""Prepare the official Microsoft C++ prerequisite before the offline installer.

Default is a read-only plan. --interactive requires YES before a fixed official
download and opens Microsoft's ordinary installer, including its EULA and UAC.
No Microsoft executable or DLL is shipped inside a Resonance delivery.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import ctypes
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import platform
import shutil
import ssl
import stat
import struct
import subprocess
import sys
import tempfile
import time
import types
import urllib.error
import urllib.parse
import urllib.request

VERSION = (14, 52, 37029, 0)
SHA256 = '9c02c9ed120f671b900e6b9471d890e3b2414117a7e53f4ae2e855466fa2b7c9'
URL = ('https://download.visualstudio.microsoft.com/download/pr/'
       '78d061c5-9ef3-42ab-98ed-3309d1095dc4/'
       '9C02C9ED120F671B900E6B9471D890E3B2414117A7E53F4AE2E855466FA2B7C9/VC_redist.x64.exe')
PROVENANCE = ('https://github.com/microsoft/winget-pkgs/blob/master/manifests/m/'
              'Microsoft/VCRedist/2015%2B/x64/14.52.37029.0/'
              'Microsoft.VCRedist.2015%2B.x64.installer.yaml')
PROVENANCE_BLOB = '9acc8242a034d613ef17dd0129c3fb96676b2dbd'
MAX_DOWNLOAD = 64 * 1024 * 1024
DOWNLOAD_SECONDS = 600
RESERVE_BYTES = 64 * 1024 * 1024
HELPER = 'tools/native-setup/setup_local_native.py'
HERE = Path(__file__).absolute().parent

LANGUAGE = 'uk'
DETAILS = False
LAST_RECEIPT_FOLDER = None
TEXT = {
    'uk': {
        'title': 'Resonance: підготовка до встановлення.',
        'needed': 'Для запуску потрібен Microsoft Visual C++ для Windows x64.',
        'present': 'Потрібні компоненти Microsoft уже зареєстровано. Перевірю їх перед встановленням.',
        'network': 'Завантажу інсталятор з офіційного сайту Microsoft. Ваші документи нікуди не надсилаються.',
        'license': 'У вікні Microsoft потрібно переглянути умови ліцензії та дозволити встановлення. Автоматичного перезапуску не буде.',
        'plan': 'Це лише план. Завантаження та встановлення ще не почалися.',
        'confirm': 'Введіть YES, щоб завантажити та відкрити інсталятор Microsoft: ',
        'cancel': 'Скасовано. Завантаження та встановлення програми не почалися.',
        'download': 'Завантажую та перевіряю інсталятор Microsoft...',
        'open': 'Відкриваю вікно Microsoft. Перегляньте ліцензію та запит дозволу Windows.',
        'restart': 'Потрібно перезавантажити Windows. Після перезапуску знову відкрийте той самий інсталятор Resonance. Resonance ще не встановлено.',
        'ready': 'Компоненти Windows перевірено. Тепер можна встановити Resonance.',
        'logs': 'Журнал і перевірені тимчасові файли: ',
        'interrupted': 'Підготовку перервано. Якщо вікно Microsoft ще відкрите, завершіть або скасуйте його перед повторною спробою.',
        'error': 'Підготовка не завершилася. Встановлення Resonance не почалося; наявні файли збережено.',
        'details': 'Збережіть журнал налаштування й показану нижче теку, якщо її створено. Для ZIP-пакета технічні подробиці доступні через Setup.cmd --details.',
    },
    'en': {
        'title': 'Resonance: preparing installation.',
        'needed': 'Microsoft Visual C++ for Windows x64 is required to start the application.',
        'present': 'The Microsoft components are already registered. I will check them before installation.',
        'network': 'The installer will be downloaded from Microsoft. Your documents are not sent.',
        'license': 'Review the license and Windows permission request in the Microsoft window. There is no automatic restart.',
        'plan': 'Plan only. No download or installation has started.',
        'confirm': 'Type YES to download and open the Microsoft installer: ',
        'cancel': 'Cancelled. Download and application installation have not started.',
        'download': 'Downloading and verifying the Microsoft installer...',
        'open': 'Opening Microsoft setup. Review its license and the Windows permission request.',
        'restart': 'Windows must restart. After restarting, open the same Resonance installer again. Resonance is not installed yet.',
        'ready': 'Windows components are verified. Resonance can now be installed.',
        'logs': 'Log and verified temporary files: ',
        'interrupted': 'Setup interrupted. If a Microsoft window is open, finish or cancel it before retrying.',
        'error': 'Preparation did not finish. Resonance installation has not started; existing files are retained.',
        'details': 'Keep the setup log and any folder shown below. For a ZIP package, technical details are available through Setup.cmd --details.',
    },
}


def _say(key):
    print(TEXT[LANGUAGE][key], flush=True)


def _write_report(directory, name, report):
    _plain(directory, directory=True)
    with (directory / name).open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())



def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError('Duplicate setup metadata field.')
        result[key] = value
    return result


def _plain(path, *, directory=False, private=True):
    path = Path(path).absolute()
    if str(path).startswith(('\\\\', '//')) or '..' in path.parts or any(':' in p for p in path.parts[1:]):
        raise ValueError('Setup requires ordinary local paths.')
    for parent in path.parents:
        info = parent.lstat()
        if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
            raise ValueError('Setup paths may not have redirected parents.')
    info = path.lstat()
    ordinary = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and (not private or info.st_nlink == 1)
    if not ordinary or stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
        raise ValueError('Setup requires an ordinary private file or directory.')
    return info


def _read(path, maximum):
    before = _plain(path)
    if not 0 < before.st_size <= maximum:
        raise ValueError('Setup input exceeds its byte budget.')
    with Path(path).open('rb') as stream:
        opened = os.fstat(stream.fileno())
        data = stream.read(maximum + 1)
        after = os.fstat(stream.fileno())
    if (len(data) != before.st_size or len(data) > maximum
            or (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
            != (opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns)
            or (opened.st_size, opened.st_mtime_ns) != (after.st_size, after.st_mtime_ns)):
        raise ValueError('Setup input changed while being read.')
    return data


def _bundle_root():
    if HERE.name != 'native-setup' or HERE.parent.name != 'tools':
        raise ValueError('Run Setup.cmd from the extracted complete bundle.')
    return HERE.parent.parent


def _bundle(root=None):
    """Reuse the sealed bundle verifier; never import a supplied wheel."""
    root = _bundle_root() if root is None else Path(root).absolute()
    _plain(root, directory=True)
    raw = _read(root / 'bundle-manifest.json', 8 * 1024 * 1024)
    manifest = json.loads(raw, object_pairs_hook=_unique)
    files = manifest.get('files') if type(manifest) is dict else None
    if type(files) is not dict:
        raise ValueError('A sealed installation manifest is required.')
    admitted = {}
    for relative in ('install_windows.py', 'Setup.cmd', HELPER):
        data = _read(root / relative, 1024 * 1024)
        if hashlib.sha256(data).hexdigest() != files.get(relative):
            raise ValueError('Sealed setup source changed: ' + relative)
        admitted[relative] = data
    if admitted[HELPER] != _read(Path(__file__), 1024 * 1024):
        raise ValueError('The running helper does not belong to this bundle.')
    verifier = types.ModuleType('carr_reviewed_native_setup_verifier')
    verifier.__file__ = str(root / 'install_windows.py')
    exec(compile(admitted['install_windows.py'], verifier.__file__, 'exec'), verifier.__dict__)
    verifier.verify(root, manifest_bytes=raw)
    return root, raw, verifier


def _recheck(bundle):
    root, raw, verifier = bundle
    if _read(root / 'bundle-manifest.json', 8 * 1024 * 1024) != raw:
        raise ValueError('The reviewed bundle manifest changed.')
    verifier.verify(root, manifest_bytes=raw)
    if os.path.lexists(root / '.venv'):
        raise ValueError('This folder already has an environment. Use CheckInstallation.cmd or extract a fresh package.')


def _windows():
    if sys.platform != 'win32' or struct.calcsize('P') != 8 or platform.machine().lower() not in ('amd64', 'x86_64'):
        raise ValueError('This prerequisite is for Windows x64.')


def _installed_version():
    import winreg
    versions = []
    for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                    r'SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64',
                    0, winreg.KEY_READ | view) as key:
                if winreg.QueryValueEx(key, 'Installed')[0] != 1:
                    continue
                values = tuple(winreg.QueryValueEx(key, field)[0] for field in ('Major', 'Minor', 'Bld', 'Rbld'))
                if all(type(value) is int and value >= 0 for value in values):
                    versions.append(values)
        except FileNotFoundError:
            continue
    return max(versions, default=None)


def _system_directory():
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.GetSystemDirectoryW.argtypes = [wintypes.LPWSTR, wintypes.UINT]
    kernel.GetSystemDirectoryW.restype = wintypes.UINT
    buffer = ctypes.create_unicode_buffer(32768)
    length = kernel.GetSystemDirectoryW(buffer, len(buffer))
    if not 0 < length < len(buffer):
        raise ctypes.WinError(ctypes.get_last_error())
    root = Path(buffer.value)
    _plain(root, directory=True)
    return root


def _powershell(script, *, path, log=None, capture=True):
    executable = _system_directory() / 'WindowsPowerShell' / 'v1.0' / 'powershell.exe'
    _plain(executable, private=False)
    environment = dict(os.environ, CARR_NATIVE_INSTALLER=str(path))
    if log is not None:
        environment['CARR_NATIVE_INSTALL_LOG'] = str(log)
    command = [str(executable), '-NoLogo', '-NoProfile', '-NonInteractive', '-Command', script]
    return subprocess.run(command, env=environment, capture_output=capture,
                          text=capture, encoding='utf-8' if capture else None,
                          timeout=90 if capture else None)


def _authenticity(path):
    script = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$s = Get-AuthenticodeSignature -LiteralPath $env:CARR_NATIVE_INSTALLER
$f = (Get-Item -LiteralPath $env:CARR_NATIVE_INSTALLER).VersionInfo
@{status=[string]$s.Status;
  publisher=$s.SignerCertificate.GetNameInfo([System.Security.Cryptography.X509Certificates.X509NameType]::SimpleName,$false);
  thumbprint=$s.SignerCertificate.Thumbprint;
  version=@($f.FileMajorPart,$f.FileMinorPart,$f.FileBuildPart,$f.FilePrivatePart)} | ConvertTo-Json -Compress
"""
    result = _powershell(script, path=path)
    if result.returncode:
        raise RuntimeError('Windows could not verify the Microsoft installer signature.')
    report = json.loads(result.stdout, object_pairs_hook=_unique)
    if (type(report) is not dict or report.get('status') != 'Valid'
            or report.get('publisher') != 'Microsoft Corporation'
            or type(report.get('version')) is not list
            or any(type(value) is not int for value in report['version'])
            or tuple(report['version']) != VERSION):
        raise ValueError('The installer must have a valid Microsoft signature and the exact reviewed version.')
    return report


def _url(value):
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != 'https' or parsed.hostname != 'download.visualstudio.microsoft.com'
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443) or parsed.fragment):
        raise ValueError('The prerequisite download must remain on the reviewed official HTTPS host.')
    return value


def _remaining(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError('The prerequisite download exceeded its time budget.')
    return min(15, remaining)


@contextmanager
def _download_owner(resource, deadline, closer=None):
    """Close the original owner without replacing a transfer or deadline error."""
    first = None
    try:
        yield resource
    except BaseException as error:
        first = error
    try:
        (resource.close if closer is None else closer)()
    except BaseException as error:
        if first is None:
            first = error
    try:
        _remaining(deadline)
    except BaseException as error:
        if first is None:
            first = error
    if first is not None:
        raise first


class _DownloadInput(io.RawIOBase):
    """Bound every actual socket read, including status/header line filling."""
    def __init__(self, stream, sock, deadline):
        super().__init__()
        self._stream, self._sock, self._deadline = stream, sock, deadline

    def readable(self):
        return True

    def readinto(self, target):
        self._sock.settimeout(_remaining(self._deadline))
        count = self._stream.readinto(memoryview(target)[:65536])
        _remaining(self._deadline)
        return count

    def close(self):
        if self.closed:
            return
        first = None
        try:
            self._stream.close()
        except BaseException as error:
            first = error
        try:
            super().close()
        except BaseException as error:
            if first is None:
                first = error
        if first is not None:
            raise first


class _DownloadSocket:
    def __init__(self, sock, deadline):
        self.sock, self.deadline = sock, deadline

    def makefile(self, mode):
        if mode != 'rb':
            raise ValueError('The prerequisite response requires read-only binary input.')
        stream = self.sock.makefile('rb', buffering=0)
        try:
            return io.BufferedReader(_DownloadInput(stream, self.sock, self.deadline), 65536)
        except BaseException as error:
            try:
                stream.close()
            except BaseException:
                pass
            raise error


class _DownloadResponse(http.client.HTTPResponse):
    def __init__(self, sock, debuglevel=0, method=None, url=None, *, deadline, remember=None):
        self._download_remember = remember
        super().__init__(_DownloadSocket(sock, deadline), debuglevel=debuglevel, method=method, url=url)

    def begin(self):
        try:
            return super().begin()
        except BaseException as error:
            # getresponse closes this response before returning its error.
            # Retain the authentic header/read failure before that close.
            if self._download_remember is not None:
                self._download_remember(error)
            raise


class _DownloadConnection(http.client.HTTPSConnection):
    def __init__(self, host, *, deadline, **kwargs):
        super().__init__(host, **kwargs)
        self._download_deadline, self._download_first = deadline, None
        self.response_class = lambda sock, debuglevel=0, **options: _DownloadResponse(
            sock, debuglevel=debuglevel, deadline=deadline, remember=self._remember_error, **options)

    def _remember_error(self, error):
        if self._download_first is None:
            self._download_first = error
        return self._download_first

    def request(self, *args, **kwargs):
        try:
            return super().request(*args, **kwargs)
        except BaseException as error:
            self._remember_error(error)
            raise

    def getresponse(self):
        try:
            return super().getresponse()
        except BaseException as error:
            raise self._remember_error(error)

    def close(self):
        earlier = self._download_first
        socket, self.sock = self.sock, None
        if socket is not None:
            try:
                socket.close()
            except BaseException as error:
                self._remember_error(error)
        try:
            # Reset the real connection state and close any retained response,
            # even if closing its original socket already failed.
            super().close()
        except BaseException as error:
            self._remember_error(error)
        if earlier is None and self._download_first is not None:
            raise self._download_first

    def connect(self):
        self.timeout = _remaining(self._download_deadline)
        super().connect()
        _remaining(self._download_deadline)

    def send(self, data):
        timeout = _remaining(self._download_deadline)
        if self.sock is not None:
            self.sock.settimeout(timeout)
        super().send(data)
        _remaining(self._download_deadline)


class _DownloadHTTPS(urllib.request.HTTPSHandler):
    def https_open(self, request):
        deadline, owner = request._resonance_download_deadline, None
        def connection(host, **kwargs):
            nonlocal owner
            owner = _DownloadConnection(host, deadline=deadline, **kwargs)
            return owner
        try:
            return self.do_open(connection, request, context=self._context, check_hostname=self._check_hostname)
        except BaseException as error:
            # Also cover do_open's final socket close after getresponse.
            if owner is not None:
                owner._remember_error(error)
                try:
                    owner.close()
                except BaseException:
                    pass
            raise


class _Redirects(urllib.request.HTTPRedirectHandler):
    def http_error_302(self, request, response, code, message, headers):
        # Return this exact response to its owner. Do not drain a redirect body
        # or let urllib start another request with a reset timeout.
        return response

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302


def _opener():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _Redirects(),
                                      _DownloadHTTPS(context=context))


def _download_body(response, output, directory, deadline):
    if not isinstance(response, http.client.HTTPResponse):
        raise ValueError('Expected the ordinary HTTPS response implementation.')
    if response.headers.get_all('Transfer-Encoding', []):
        raise ValueError('Transfer-Encoding is not admitted for the fixed installer download.')
    encodings = response.headers.get_all('Content-Encoding', [])
    if encodings and (len(encodings) != 1 or encodings[0].strip().lower() != 'identity'):
        raise ValueError('The installer response must preserve its original bytes.')
    lengths = response.headers.get_all('Content-Length', [])
    declared = None
    if lengths:
        if (len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit()
                or not 0 < int(lengths[0]) <= MAX_DOWNLOAD):
            raise ValueError('The installer response has an invalid declared size.')
        declared = int(lengths[0])
    digest, count = hashlib.sha256(), 0
    while declared is None or count < declared:
        _remaining(deadline)
        socket = getattr(getattr(response.fp, 'raw', None), '_sock', None)
        if socket is None or not callable(getattr(socket, 'settimeout', None)):
            raise ValueError('The installer response has no owned socket timeout.')
        socket.settimeout(_remaining(deadline))
        block = response.read1(min(1024 * 1024, MAX_DOWNLOAD - count + 1))
        _remaining(deadline)
        if not block:
            break
        count += len(block)
        if count > MAX_DOWNLOAD:
            raise ValueError('The prerequisite download exceeded its byte budget.')
        if shutil.disk_usage(directory).free < len(block) + RESERVE_BYTES:
            raise OSError('Not enough free disk space for the prerequisite download.')
        _remaining(deadline)
        digest.update(block)
        if output.write(block) != len(block):
            raise OSError('The prerequisite download could not be completely written.')
        _remaining(deadline)
    if count == 0 or (declared is not None and count != declared) or digest.hexdigest() != SHA256:
        raise ValueError('The prerequisite download failed its exact size or SHA-256 check.')
    _remaining(deadline)
    return count


def _discard_owned(path, identity):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if (info.st_dev, info.st_ino) == identity:
        path.unlink()


def _download(directory):
    directory = Path(directory)
    _plain(directory, directory=True)
    target = directory / 'VC_redist.x64.exe'
    if os.path.lexists(target):
        raise FileExistsError('An existing installer is never replaced.')
    deadline = time.monotonic() + DOWNLOAD_SECONDS
    descriptor, name = tempfile.mkstemp(prefix='.microsoft-', suffix='.partial', dir=directory)
    stage, info = Path(name), os.fstat(descriptor)
    owner = info.st_dev, info.st_ino
    with _download_owner(stage, deadline, lambda: _discard_owned(stage, owner)):
        try:
            output = os.fdopen(descriptor, 'wb')
        except BaseException as error:
            try:
                os.close(descriptor)
            except BaseException:
                pass
            raise error
        with _download_owner(output, deadline):
            opener, url, visited = _opener(), _url(URL), set()
            completed = False
            count = 0
            for attempt in range(4):
                _remaining(deadline)
                if url in visited:
                    raise ValueError('The prerequisite redirect repeats an earlier URL.')
                visited.add(url)
                request = urllib.request.Request(url, headers={
                    'User-Agent': 'Resonance-explicit-Microsoft-prerequisite/1', 'Accept-Encoding': 'identity'})
                request._resonance_download_deadline = deadline
                try:
                    response = opener.open(request, timeout=_remaining(deadline))
                except urllib.error.HTTPError as error:
                    with _download_owner(error, deadline):
                        raise
                with _download_owner(response, deadline):
                    _remaining(deadline)
                    if (not isinstance(response, http.client.HTTPResponse)
                            or _url(response.geturl()) != url):
                        raise ValueError('The fixed installer response identity changed.')
                    if response.status in (301, 302, 303, 307, 308):
                        locations = response.headers.get_all('Location', [])
                        if attempt == 3 or len(locations) != 1 or not locations[0].strip():
                            raise ValueError('The prerequisite redirect exceeded its fixed admission.')
                        url = _url(urllib.parse.urljoin(url, locations[0]))
                    elif response.status == 200:
                        count = _download_body(response, output, directory, deadline)
                        completed = True
                    else:
                        raise ValueError('The installer server did not return a complete response.')
                if completed:
                    break
            if not completed:
                raise ValueError('The prerequisite response did not complete.')
            _remaining(deadline)
            output.flush()
            _remaining(deadline)
            os.fsync(output.fileno())
            _remaining(deadline)
        current = _plain(stage)
        if (current.st_dev, current.st_ino) != owner or current.st_size != count:
            raise ValueError('The owned prerequisite stage changed.')
        _remaining(deadline)
        if os.path.lexists(target):
            raise FileExistsError('An existing installer is never replaced.')
        # This entry point runs on Windows; rename does not replace a target.
        os.rename(stage, target)
        _remaining(deadline)
        return target


@contextmanager
def _held_installer(path):
    """Keep write/delete sharing denied from hashing through installer exit."""
    from ctypes import wintypes
    import msvcrt
    before = _plain(path)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
        wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.CreateFileW(str(path), 0x80000000, 1, None, 3, 0x00200000, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        kernel.CloseHandle(handle)
        raise
    with os.fdopen(descriptor, 'rb') as stream:
        current = os.fstat(stream.fileno())
        if ((current.st_dev, current.st_ino) != (before.st_dev, before.st_ino)
                or not 0 < current.st_size <= MAX_DOWNLOAD
                or hashlib.file_digest(stream, 'sha256').hexdigest() != SHA256):
            raise ValueError('The admitted Microsoft installer changed.')
        yield


def _file_version(path):
    from ctypes import wintypes
    library = ctypes.WinDLL(str(_system_directory() / 'version.dll'), winmode=0x00000800, use_last_error=True)
    library.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
    library.GetFileVersionInfoSizeW.restype = wintypes.DWORD
    library.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID]
    library.GetFileVersionInfoW.restype = wintypes.BOOL
    library.VerQueryValueW.argtypes = [wintypes.LPCVOID, wintypes.LPCWSTR,
        ctypes.POINTER(wintypes.LPVOID), ctypes.POINTER(wintypes.UINT)]
    library.VerQueryValueW.restype = wintypes.BOOL
    size = library.GetFileVersionInfoSizeW(str(path), None)
    if not 0 < size <= 1024 * 1024:
        raise ValueError('The system C++ library has no bounded version resource.')
    buffer = ctypes.create_string_buffer(size)
    if not library.GetFileVersionInfoW(str(path), 0, size, buffer):
        raise ctypes.WinError(ctypes.get_last_error())
    pointer, length = wintypes.LPVOID(), wintypes.UINT()
    if not library.VerQueryValueW(buffer, '\\', ctypes.byref(pointer), ctypes.byref(length)) or length.value < 52:
        raise ValueError('The system C++ library has no fixed version resource.')
    values = ctypes.cast(pointer, ctypes.POINTER(ctypes.c_uint32 * 13)).contents
    if values[0] != 0xFEEF04BD:
        raise ValueError('Invalid native version resource.')
    return values[2] >> 16, values[2] & 65535, values[3] >> 16, values[3] & 65535


def _native_check():
    registered = _installed_version()
    if registered is None or registered < VERSION:
        raise RuntimeError('Microsoft did not register the required x64 runtime.')
    system = _system_directory()
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    kernel.GetModuleFileNameW.restype = wintypes.DWORD
    loaded = []
    for name in ('msvcp140.dll', 'msvcp140_1.dll'):
        path = system / name
        version = _file_version(path)
        if version < VERSION:
            raise RuntimeError('The system C++ runtime still needs an update or restart.')
        handle = ctypes.WinDLL(str(path), winmode=0x00000800)
        actual = ctypes.create_unicode_buffer(32768)
        length = kernel.GetModuleFileNameW(handle._handle, actual, len(actual))
        if not 0 < length < len(actual) or os.path.normcase(actual.value) != os.path.normcase(str(path)):
            raise ValueError('Windows loaded an unexpected C++ runtime location.')
        loaded.append({'path': actual.value, 'version': list(version)})
        # Keep each native module referenced until the complete check finishes.
        loaded[-1]['_handle'] = handle
    return {'status': 'PASS', 'registry_version': list(registered),
            'libraries': [{k: v for k, v in row.items() if k != '_handle'} for row in loaded]}


def _launch_installer(path, log):
    # The ordinary Microsoft UI retains EULA acceptance and UAC. No quiet,
    # passive, repair or license-acceptance switch is injected.
    script = r"""
$ErrorActionPreference = 'Stop'
$p = Start-Process -FilePath $env:CARR_NATIVE_INSTALLER -Verb RunAs -Wait -PassThru -ArgumentList @('/install','/norestart','/log',('"' + $env:CARR_NATIVE_INSTALL_LOG + '"'))
exit $p.ExitCode
"""
    return _powershell(script, path=path, log=log, capture=False).returncode


def _prepare(bundle):
    global LAST_RECEIPT_FOLDER
    _windows()
    _recheck(bundle)
    installed = _installed_version()
    if installed is not None and installed >= VERSION:
        report = _native_check()
        if DETAILS:
            print(json.dumps({'prerequisite': report, 'download': 'NOT_NEEDED', 'application_installation': 'NOT_RUN'}))
        _say('ready')
        return 0
    root, raw, _ = bundle
    base = Path(tempfile.gettempdir()).absolute()
    _plain(base, directory=True)
    if base.is_relative_to(root):
        raise ValueError('Use the ordinary external Windows temporary directory.')
    cache = Path(tempfile.mkdtemp(prefix='Resonance-Microsoft-', dir=base))
    LAST_RECEIPT_FOLDER = cache
    intent = {'schema': 1, 'source_manifest_sha256': hashlib.sha256(raw).hexdigest(),
              'installer_url': URL, 'installer_sha256': SHA256, 'version': list(VERSION),
              'provenance_git_blob': PROVENANCE_BLOB, 'maximum_download_bytes': MAX_DOWNLOAD,
              'application_installation': 'NOT_RUN'}
    _write_report(cache, 'intent.json', intent)
    _say('download')
    try:
        target = _download(cache)
        with _held_installer(target):
            signature = _authenticity(target)
            _write_report(cache, 'download-and-signature.json',
                dict(intent, signature=signature, bytes=target.stat().st_size,
                     status='VERIFIED_OFFICIAL_INSTALLER'))
            _recheck(bundle)
            _say('open')
            code = _launch_installer(target, cache / 'microsoft-install.log')
        result = dict(intent, installer_exit_code=code,
                      status='RESTART_REQUIRED' if code == 3010 else 'NATIVE_CHECK_PENDING' if code == 0 else 'FAIL')
        _write_report(cache, 'installer-result.json', result)
        if code == 3010:
            _say('restart')
            return 3010
        if code != 0:
            raise RuntimeError('Microsoft installer returned ' + str(code) + '. Keep its log.')
        report = _native_check()
        _recheck(bundle)
        _write_report(cache, 'setup-receipt.json',
            dict(intent, signature=signature, prerequisite=report,
                 installer_exit_code=code, status='PREREQUISITE_READY'))
        _say('ready')
        return 0
    except BaseException as error:
        try:
            _write_report(cache, 'failure.json',
                dict(intent, status='FAILED_OR_INTERRUPTED', error=type(error).__name__ + ': ' + str(error)))
        except Exception as receipt_error:
            error.add_note('The local failure receipt could not be written: ' + type(receipt_error).__name__)
        raise


def main(argv=None):
    global LANGUAGE, DETAILS, LAST_RECEIPT_FOLDER
    parser = argparse.ArgumentParser(description=__doc__, add_help=False)
    parser.add_argument('-h', '--help', action='store_true',
                        help='Show these instructions without preparing or installing anything.')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--interactive', action='store_true', help='Require YES before the official download and installation.')
    mode.add_argument('--check-only', action='store_true',
                      help='Check the existing system prerequisite without download, installation or consent prompts.')
    parser.add_argument('--language', choices=('uk', 'en'), default='uk', help='Language of the setup instructions.')
    parser.add_argument('--details', action='store_true', help='Show the exact source URL, hash and diagnostic details.')
    args = parser.parse_args(argv)
    if args.help:
        parser.print_help()
        # Setup.cmd continues to Install.cmd only on zero. Help must not
        # authorize that transition; direct read-only help keeps exit zero.
        return 130 if args.interactive or args.check_only else 0
    LANGUAGE, DETAILS, LAST_RECEIPT_FOLDER = args.language, args.details, None
    try:
        _windows()
        bundle = _bundle()
        _recheck(bundle)
        if args.check_only:
            report = _native_check()
            _recheck(bundle)
            if DETAILS:
                print(json.dumps({'prerequisite': report, 'download': 'NOT_REQUESTED',
                                  'application_installation': 'NOT_RUN'}))
            _say('ready')
            return 0
        installed = _installed_version()
        _say('title')
        _say('present' if installed is not None and installed >= VERSION else 'needed')
        if installed is None or installed < VERSION:
            _say('network')
            _say('license')
        if DETAILS:
            print('Version: ' + '.'.join(map(str, VERSION)))
            print('Official installer: ' + URL)
            print('SHA-256: ' + SHA256 + '; download limit: 64 MiB.')
        if not args.interactive:
            _say('plan')
            return 0
        if installed is None or installed < VERSION:
            if input(TEXT[LANGUAGE]['confirm']).strip() != 'YES':
                _say('cancel')
                return 130
        return _prepare(bundle)
    except (EOFError, KeyboardInterrupt):
        _say('interrupted')
        return 130
    except Exception as error:
        _say('error')
        if DETAILS:
            print(type(error).__name__ + ': ' + str(error), file=sys.stderr)
        else:
            _say('details')
        return 1
    finally:
        if LAST_RECEIPT_FOLDER is not None:
            print(TEXT[LANGUAGE]['logs'] + str(LAST_RECEIPT_FOLDER), flush=True)


if __name__ == '__main__':
    raise SystemExit(main())
