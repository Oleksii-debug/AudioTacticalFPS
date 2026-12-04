"""Required optional-tool gate: actual selected LibreOffice, never a skip.

All binary inputs are generated from synthetic text locally. No office runtime,
third-party book, macro payload or proprietary fixture is embedded in git.
"""
from hashlib import sha256
import os
from pathlib import Path
import struct
import subprocess
import sys
from xml.sax.saxutils import escape

import pytest

from carr_library.conversion import ConversionBudget, ConversionError, ConversionService
from carr_library.conversion.office import PROFILE


def office():
    selected = os.environ.get('CARR_SOFFICE')
    assert selected, 'This acceptance gate must explicitly provision CARR_SOFFICE.'
    return Path(selected).absolute()


def flat_document(kind, text):
    body = {'doc': '<office:text><text:p>' + escape(text) + '</text:p></office:text>',
            'ppt': '<office:presentation><draw:page draw:name="Slide1"><draw:frame>'
                   '<draw:text-box><text:p>' + escape(text) + '</text:p></draw:text-box>'
                   '</draw:frame></draw:page></office:presentation>',
            'xls': '<office:spreadsheet><table:table table:name="Sheet1"><table:table-row>'
                   '<table:table-cell office:value-type="string"><text:p>' + escape(text) + '</text:p>'
                   '</table:table-cell></table:table-row></table:table></office:spreadsheet>'}[kind]
    mime = {'doc': 'text', 'ppt': 'presentation', 'xls': 'spreadsheet'}[kind]
    return ('''<?xml version="1.0" encoding="UTF-8"?>
<office:document xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
 xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"
 xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"
 xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0"
 office:version="1.3" office:mimetype="application/vnd.oasis.opendocument.''' + mime + '''">
<office:body>''' + body + '</office:body></office:document>').encode()


def legacy_office(tmp_path, kind, text):
    stage = tmp_path / ('fixture-' + kind)
    stage.mkdir()
    profile = stage / 'profile'
    (profile / 'user').mkdir(parents=True)
    (profile / 'user/registrymodifications.xcu').write_bytes(PROFILE)
    suffix = {'doc': 'fodt', 'ppt': 'fodp', 'xls': 'fods'}[kind]
    original = stage / ('synthetic.' + suffix)
    original.write_bytes(flat_document(kind, text))
    filter_name = {'doc': 'MS Word 97', 'ppt': 'MS PowerPoint 97', 'xls': 'MS Excel 97'}[kind]
    result = subprocess.run([str(office()), '-env:UserInstallation=' + profile.as_uri(),
        '--headless', '--nologo', '--norestore', '--convert-to', kind + ':' + filter_name,
        '--outdir', str(stage), str(original)], stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=40, check=True,
        env=dict(os.environ, SAL_USE_VCLPLUGIN='svp', SAL_DISABLE_OPENCL='1', MAX_CONCURRENCY='1'))
    generated = stage / ('synthetic.' + kind)
    assert generated.is_file(), result.stdout.decode('utf-8', 'replace')[:2000]
    assert generated.read_bytes().startswith(bytes.fromhex('d0cf11e0a1b11ae1'))
    return generated


def palmdoc(text):
    body = text.encode('ascii')
    header = bytearray(78)
    header[:18] = b'Synthetic PalmDoc\0'
    header[60:68] = b'TEXtREAd'
    header[76:78] = struct.pack('>H', 2)
    records = struct.pack('>II', 96, 0) + struct.pack('>II', 112, 1) + b'\0\0'
    metadata = struct.pack('>HHIHHI', 1, 0, len(body), 1, 4096, 0)
    return bytes(header) + records + metadata + body


def wordperfect(text):
    # Minimal WordPerfect 5 document-header family; text-only synthetic body.
    return b'\xffWPC' + struct.pack('<I', 32) + bytes((1, 10, 0, 0)) + b'\0' * 20 + text.encode('ascii')


@pytest.mark.parametrize('kind', ['doc', 'ppt', 'xls', 'wpd', 'pdb'])
def test_real_selected_legacy_filter_retains_original_and_exact_provenance(tmp_path, kind):
    text = 'Selected legacy reading document.'
    if kind in ('doc', 'ppt', 'xls'):
        source = legacy_office(tmp_path, kind, text)
    else:
        source = tmp_path / ('Оригінал.' + kind)
        source.write_bytes((wordperfect if kind == 'wpd' else palmdoc)(text))
    original = source.read_bytes()
    destination = tmp_path / 'Читальна копія'
    destination.mkdir()
    result = ConversionService(destination, input_roots=(source,), office=office()).extract(source, 'reading.txt')
    assert text in result.path.read_text(encoding='utf-8')
    assert source.read_bytes() == original
    assert result.report['source_sha256'] == sha256(original).hexdigest()
    assert result.report['text_sha256'] == sha256(result.path.read_bytes()).hexdigest()
    assert result.report['verified_for_quotation'] is False
    assert result.report['engine'] == 'selected-libreoffice-' + kind
    assert 'macros_active_content_and_untrusted_links_disabled' in result.report['warnings']
    for row in result.report['segments']:
        assert row['physical_index'] is None and row['printed_label'] is None
        assert row['status'] == 'review_required'
        assert row['logical_locator']['private_profile_sha256'] == sha256(PROFILE).hexdigest()
    assert len(list(destination.iterdir())) == 2


def test_selected_office_cancellation_settles_family_before_private_profile_cleanup(tmp_path, monkeypatch):
    source = legacy_office(tmp_path, 'doc', 'The original must survive cancellation.')
    before = source.read_bytes()
    output = tmp_path / 'output'
    output.mkdir()
    observed, private = [], []
    from carr_library.conversion import service
    real_invoke = service._invoke

    def observe(message, **kwargs):
        receipt = message.get('adapter', {}).get('profile')
        if receipt is not None:
            private.append(Path(receipt['path']))
        return real_invoke(message, **kwargs)

    monkeypatch.setattr(service, '_invoke', observe)

    def cancelled():
        profiles = list(output.glob('.carr-conversion-*/libreoffice-profile/user/registrymodifications.xcu'))
        profiles.extend(root / 'user/registrymodifications.xcu' for root in private
                        if (root / 'user/registrymodifications.xcu').is_file())
        if profiles:
            observed.append(profiles[0])
        return bool(observed)
    with pytest.raises(InterruptedError):
        ConversionService(output, input_roots=(source,), office=office()).extract(source, 'reading.txt', cancelled=cancelled)
    assert observed and not observed[0].exists()
    assert all(not root.exists() for root in private)
    assert list(output.iterdir()) == [] and source.read_bytes() == before


def test_selected_office_text_budget_keeps_destination_empty(tmp_path):
    source = legacy_office(tmp_path, 'doc', 'Longer than the selected reading text budget.')
    output = tmp_path / 'output'
    output.mkdir()
    with pytest.raises(ConversionError, match='budget|limit|characters'):
        ConversionService(output, input_roots=(source,), office=office(),
            budget=ConversionBudget(max_text_bytes=4)).extract(source, 'reading.txt')
    assert list(output.iterdir()) == []


@pytest.mark.parametrize('alphabet', ['a', 'Ч'], ids=['ascii', 'unicode'])
@pytest.mark.parametrize('parent_lang', (None, 'C', 'C.UTF-8') if sys.platform.startswith('linux') else ('inherit',),
                         ids=lambda lang: lang or 'unset')
def test_selected_office_deep_output_keeps_profile_private(tmp_path, monkeypatch, alphabet, parent_lang):
    from carr_library.conversion import service, office_profile

    text = 'Synthetic long output path.'
    source = legacy_office(tmp_path, 'xls', text)
    before = source.read_bytes()
    if parent_lang is None:
        monkeypatch.delenv('LANG', raising=False)
        monkeypatch.delenv('LC_ALL', raising=False)
        monkeypatch.delenv('LC_CTYPE', raising=False)
    elif parent_lang != 'inherit':
        monkeypatch.setenv('LANG', parent_lang)
        monkeypatch.setenv('LC_ALL', parent_lang)
    output = tmp_path / (alphabet * max(1, 180 - len(str(tmp_path)) - 1))
    output.mkdir()
    private = []
    real_invoke = service._invoke

    def observe(message, **kwargs):
        receipt = message.get('adapter', {}).get('profile')
        if receipt is not None:
            profile = Path(receipt['path'])
            assert profile.is_dir() and not list(profile.iterdir())
            assert not profile.is_relative_to(output)
            assert len(profile.as_uri()) < len((Path(message['source']).parent / 'libreoffice-profile').as_uri())
            private.append(profile)
        return real_invoke(message, **kwargs)

    monkeypatch.setattr(service, '_invoke', observe)
    result = ConversionService(output, input_roots=(source,), office=office()).extract(source, 'reading.txt')
    assert text in result.path.read_text(encoding='utf-8')
    assert result.report['source_sha256'] == sha256(before).hexdigest()
    assert result.report['verified_for_quotation'] is False
    assert source.read_bytes() == before
    assert len(list(output.iterdir())) == 2
    if os.name == 'nt':
        assert office_profile.short_profile_root() is not None
        assert private, 'This deep Windows gate must exercise the separate profile.'
    assert all(not profile.exists() for profile in private)


def test_parent_owned_short_profile_has_actual_private_windows_acl(tmp_path):
    """Read the actual native descriptor created by the selected interpreter."""
    from carr_library.conversion import office_profile

    root = office_profile.short_profile_root()
    if os.name != 'nt':
        assert root is None
        return
    assert root is not None, 'This required Windows gate needs private mkdir ACL support.'
    import ctypes
    from ctypes import wintypes
    import re

    advapi = ctypes.WinDLL('advapi32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    pointer = ctypes.c_void_p
    advapi.GetNamedSecurityInfoW.argtypes = (
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
        ctypes.POINTER(pointer), ctypes.POINTER(pointer), ctypes.POINTER(pointer),
        ctypes.POINTER(pointer), ctypes.POINTER(pointer))
    advapi.GetNamedSecurityInfoW.restype = wintypes.DWORD
    advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = (
        pointer, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(pointer),
        ctypes.POINTER(wintypes.ULONG))
    advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW.restype = wintypes.BOOL
    kernel.LocalFree.argtypes, kernel.LocalFree.restype = (pointer,), pointer
    stage = tmp_path / ('p' * 100)
    stage.mkdir()
    with office_profile.separate_profile(root, stage) as receipt:
        assert receipt is not None
        path, identity = office_profile.admit_profile(receipt, stage)
        descriptor, rendered = pointer(), pointer()
        try:
            error = advapi.GetNamedSecurityInfoW(str(path), 1, 4,
                None, None, None, None, ctypes.byref(descriptor))
            if error:
                raise ctypes.WinError(error)
            if not advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW(
                    descriptor, 1, 4, ctypes.byref(rendered), None):
                raise ctypes.WinError(ctypes.get_last_error())
            sddl = ctypes.wstring_at(rendered)
            # Protected DACL; only SYSTEM, administrators and the owner have
            # inheritable full control. No Users/Everyone or inherited ACEs.
            assert re.fullmatch(r'D:P(?:\([^()]+\)){3}', sddl), sddl
            entries = re.findall(r'\(([^()]+)\)', sddl)
            assert set(entries) == {
                'A;OICI;FA;;;SY', 'A;OICI;FA;;;BA', 'A;OICI;FA;;;OW'}, sddl
            assert path.stat().st_ino == identity[1]
        finally:
            if rendered.value:
                assert not kernel.LocalFree(rendered)
            if descriptor.value:
                assert not kernel.LocalFree(descriptor)
    assert not path.exists()
