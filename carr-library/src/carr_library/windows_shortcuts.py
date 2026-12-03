"""Unicode Windows Shell Links for the installed application's setup process.

Only the Windows IShellLinkW and IPersistFile interfaces are used. The caller
owns the private staging directory, the child-process deadline, and final
no-replace publication. Reading a link never resolves, repairs, or saves it.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import ctypes
import json
import os
from pathlib import Path
import sys
import uuid


HRESULT = ctypes.c_int32
DWORD = ctypes.c_uint32
BOOL = ctypes.c_int32
CALL = getattr(ctypes, 'WINFUNCTYPE', ctypes.CFUNCTYPE)
TEXT_LIMIT = 32768


class GUID(ctypes.Structure):
    _fields_ = [('Data1', ctypes.c_uint32), ('Data2', ctypes.c_uint16),
                ('Data3', ctypes.c_uint16), ('Data4', ctypes.c_ubyte * 8)]

    @classmethod
    def parse(cls, value):
        return cls.from_buffer_copy(uuid.UUID(value).bytes_le)


CLSID_SHELL_LINK = GUID.parse('00021401-0000-0000-c000-000000000046')
IID_SHELL_LINK_W = GUID.parse('000214f9-0000-0000-c000-000000000046')
IID_PERSIST_FILE = GUID.parse('0000010b-0000-0000-c000-000000000046')


def _result(value, operation, *, initialized=False):
    code = HRESULT(value).value
    if code != 0 and not (initialized and code == 1):
        raise OSError(operation + ' failed (HRESULT 0x' + format(code & 0xffffffff, '08X') + ').')


def _method(pointer, slot, result, *arguments):
    if not pointer:
        raise ValueError('The Windows Shell Link interface is null.')
    table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    address = table[slot]
    if not address:
        raise ValueError('The Windows Shell Link method is null.')
    return CALL(result, ctypes.c_void_p, *arguments)(address)


def _ole32():
    if sys.platform != 'win32':
        raise OSError('Windows Shell Links require Windows.')
    # LOAD_LIBRARY_SEARCH_SYSTEM32 prevents a local DLL from providing COM.
    api = ctypes.WinDLL('ole32.dll', winmode=0x00000800)
    api.CoInitializeEx.argtypes = [ctypes.c_void_p, DWORD]
    api.CoInitializeEx.restype = HRESULT
    api.CoCreateInstance.argtypes = [ctypes.POINTER(GUID), ctypes.c_void_p, DWORD,
                                    ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]
    api.CoCreateInstance.restype = HRESULT
    api.CoUninitialize.argtypes = []
    api.CoUninitialize.restype = None
    return api


@contextmanager
def _shell_link():
    api = _ole32()
    shell, persist = ctypes.c_void_p(), ctypes.c_void_p()
    initialized = False
    try:
        _result(api.CoInitializeEx(None, 2), 'CoInitializeEx', initialized=True)
        initialized = True
        _result(api.CoCreateInstance(ctypes.byref(CLSID_SHELL_LINK), None, 1,
                                     ctypes.byref(IID_SHELL_LINK_W), ctypes.byref(shell)),
                'CoCreateInstance(IShellLinkW)')
        _result(_method(shell, 0, HRESULT, ctypes.POINTER(GUID),
                        ctypes.POINTER(ctypes.c_void_p))(
                            shell, ctypes.byref(IID_PERSIST_FILE), ctypes.byref(persist)),
                'IShellLinkW.QueryInterface(IPersistFile)')
        if not persist:
            raise ValueError('Windows did not return an IPersistFile interface.')
        yield shell, persist
    finally:
        try:
            if persist:
                _method(persist, 2, DWORD)(persist)
        finally:
            try:
                if shell:
                    _method(shell, 2, DWORD)(shell)
            finally:
                if initialized:
                    api.CoUninitialize()


def _absolute(path):
    path = Path(path)
    if (not path.is_absolute() or '..' in path.parts or path.drive.startswith('\\\\')
            or '\0' in str(path)):
        raise ValueError('Use an absolute local Shell Link path.')
    return path


def _get_text(shell, slot, operation, *, target=False):
    text = ctypes.create_unicode_buffer(TEXT_LIMIT)
    arguments = [ctypes.POINTER(ctypes.c_wchar), ctypes.c_int32]
    values = [text, len(text)]
    if target:
        # SLGP_RAWPATH returns the stored target without resolving or repairing it.
        arguments += [ctypes.c_void_p, DWORD]
        values += [None, 4]
    _result(_method(shell, slot, HRESULT, *arguments)(shell, *values), operation)
    value = text.value
    if len(value) >= TEXT_LIMIT - 1:
        raise ValueError('The Windows Shell Link text exceeded its bounded read buffer.')
    return value


def read(link):
    """Load a persisted link through a fresh Unicode COM object, without writes."""
    link = _absolute(link)
    with _shell_link() as (shell, persist):
        _result(_method(persist, 5, HRESULT, ctypes.c_wchar_p, DWORD)(
                    persist, str(link), 0x20), 'IPersistFile.Load')
        # STGM_READ | STGM_SHARE_DENY_WRITE; no Resolve, Set*, or Save calls.
        target = _get_text(shell, 3, 'IShellLinkW.GetPath', target=True)
        working = _get_text(shell, 8, 'IShellLinkW.GetWorkingDirectory')
        arguments = _get_text(shell, 10, 'IShellLinkW.GetArguments')
        style = ctypes.c_int32()
        _result(_method(shell, 14, HRESULT, ctypes.POINTER(ctypes.c_int32))(
                    shell, ctypes.byref(style)), 'IShellLinkW.GetShowCmd')
    return dict(target=target, working_directory=working,
                arguments=arguments, window_style=style.value)


def _same_path(actual, expected):
    return (type(actual) is str and Path(actual).is_absolute()
            and os.path.normcase(os.path.normpath(actual))
                == os.path.normcase(os.path.normpath(str(expected))))


def create(link, target, working_directory):
    """Save a new private link, then admit only its exact persisted read-back."""
    link, target, working_directory = map(_absolute, (link, target, working_directory))
    if os.path.lexists(link):
        raise FileExistsError('The private Shell Link destination already exists: ' + str(link))
    if not target.is_file() or not working_directory.is_dir() or not link.parent.is_dir():
        raise ValueError('The shortcut target, working directory, or private directory is missing.')
    with _shell_link() as (shell, persist):
        for slot, value, operation in (
                (20, str(target), 'SetPath'),
                (9, str(working_directory), 'SetWorkingDirectory'),
                (11, '', 'SetArguments'),
                (7, 'Resonance', 'SetDescription')):
            _result(_method(shell, slot, HRESULT, ctypes.c_wchar_p)(shell, value),
                    'IShellLinkW.' + operation)
        _result(_method(shell, 15, HRESULT, ctypes.c_int32)(shell, 1),
                'IShellLinkW.SetShowCmd')
        _result(_method(persist, 6, HRESULT, ctypes.c_wchar_p, BOOL)(
                    persist, str(link), 1), 'IPersistFile.Save')
    observed = read(link)
    if (not _same_path(observed['target'], target)
            or not _same_path(observed['working_directory'], working_directory)
            or observed['arguments'] != '' or observed['window_style'] != 1):
        raise ValueError('The persisted Unicode Shell Link does not match this installation.')
    return observed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    create_parser = commands.add_parser('create')
    create_parser.add_argument('--link', required=True, type=Path)
    create_parser.add_argument('--target', required=True, type=Path)
    create_parser.add_argument('--working-directory', required=True, type=Path)
    read_parser = commands.add_parser('read')
    read_parser.add_argument('--link', required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        result = (create(args.link, args.target, args.working_directory)
                  if args.command == 'create' else read(args.link))
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (OSError, ValueError) as error:
        print('Windows Shell Link operation failed: ' + str(error), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
