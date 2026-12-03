"""Produce the fixed manifest-only Windows UTF-8 derivative in a private copy.

The original native archive and its source stage are never modified. Only the
known unsigned native executable is accepted; the complete derivative must match
the independently reproduced bytes observed in run 47151164155. No native code
or neural model is executed while preparing the process resource.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes as w
from hashlib import sha256
import os
from pathlib import Path
import stat
import struct
import xml.etree.ElementTree as ET

from carr_library.audio.jobs import file_identity, verified_reader
from carr_library.audio.model_manifest import local_path

PROFILE = "nemo-speech-v0.3.1-cpu-x86_64-utf8-resource-6c187c82"
ORIGINAL_BYTES = 1866752
ORIGINAL_SHA256 = "f8e5ec31b3a171ec99e62b8ef87ef4e6cefab7edd09f29ddf1ad2ba19aecd46e"
DERIVATIVE_BYTES = 1867264
DERIVATIVE_SHA256 = "6c187c825ddfc6d477081ac70874b3f1c3f531beb59c4418a7932cbfd7be4a30"
ORIGINAL_MANIFEST_SHA256 = "4bb79dcea0a901f7d9eac5aa05728ae92acb42e0cb22e5dd14134f4421a3d8df"
DERIVATIVE_MANIFEST_SHA256 = "cd160e25588bfd145f18b844c70e4f63bf58ae97893b1f66300e8e1abd2e05d4"
RESOURCE = "urn:schemas-microsoft-com:asm.v3"
CODE_PAGE = "http://schemas.microsoft.com/SMI/2019/WindowsSettings"
ASSEMBLY = "urn:schemas-microsoft-com:asm.v1"


def require(value, message):
    if not value:
        raise ValueError(message)


def pe_identity(raw):
    require(raw[:2] == b"MZ" and len(raw) >= 256, "Expected the original Windows PE.")
    pe = struct.unpack_from("<I", raw, 60)[0]
    require(pe + 24 <= len(raw) and raw[pe:pe + 4] == b"PE\0\0", "Invalid PE header.")
    machine, count = struct.unpack_from("<HH", raw, pe + 4)
    optional_size = struct.unpack_from("<H", raw, pe + 20)[0]
    optional = pe + 24
    require(machine == 0x8664 and 1 <= count <= 32
            and optional_size >= 240 and optional + optional_size + count * 40 <= len(raw)
            and struct.unpack_from("<H", raw, optional)[0] == 0x20b,
            "Expected a bounded x64 PE32+ image.")
    # Never alter a signed original or claim that the derivative is signed.
    require(struct.unpack_from("<II", raw, optional + 112 + 4 * 8) == (0, 0),
            "A signed image must not be modified by this observation.")
    sections = {}
    for index in range(count):
        offset = optional + optional_size + index * 40
        name = raw[offset:offset + 8].split(b"\0", 1)[0].decode("ascii")
        virtual_size, address, size, start = struct.unpack_from("<IIII", raw, offset + 8)
        flags = struct.unpack_from("<I", raw, offset + 36)[0]
        require(name not in sections and start + size <= len(raw), "Invalid PE section map.")
        if name != ".rsrc":
            sections[name] = dict(virtual_size=virtual_size, address=address,
                bytes=size, flags=flags, sha256=sha256(raw[start:start + size]).hexdigest())
    require(".text" in sections, "Executable code section is required.")
    return dict(machine=machine, entry=struct.unpack_from("<I", raw, optional + 16)[0],
        imports=struct.unpack_from("<II", raw, optional + 112 + 8), sections=sections,
        signature="ABSENT_IN_ORIGINAL_AND_DERIVATIVE")

class Resources:
    def __init__(self):
        self.api = ctypes.WinDLL("kernel32", use_last_error=True)
        declarations = (
            ("LoadLibraryExW", [w.LPCWSTR, w.HANDLE, w.DWORD], w.HMODULE),
            ("FreeLibrary", [w.HMODULE], w.BOOL),
            ("FindResourceExW", [w.HMODULE, ctypes.c_void_p, ctypes.c_void_p, w.WORD], w.HRSRC),
            ("SizeofResource", [w.HMODULE, w.HRSRC], w.DWORD),
            ("LoadResource", [w.HMODULE, w.HRSRC], w.HGLOBAL),
            ("LockResource", [w.HGLOBAL], ctypes.c_void_p),
            ("BeginUpdateResourceW", [w.LPCWSTR, w.BOOL], w.HANDLE),
            ("UpdateResourceW", [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p,
                                 w.WORD, ctypes.c_void_p, w.DWORD], w.BOOL),
            ("EndUpdateResourceW", [w.HANDLE, w.BOOL], w.BOOL),
        )
        for name, arguments, result in declarations:
            function = getattr(self.api, name)
            function.argtypes, function.restype = arguments, result
        self.NameCallback = ctypes.WINFUNCTYPE(w.BOOL, w.HMODULE, ctypes.c_void_p,
                                              ctypes.c_void_p, ctypes.c_ssize_t)
        self.LanguageCallback = ctypes.WINFUNCTYPE(w.BOOL, w.HMODULE, ctypes.c_void_p,
                                                   ctypes.c_void_p, w.WORD, ctypes.c_ssize_t)
        self.api.EnumResourceNamesW.argtypes = [w.HMODULE, ctypes.c_void_p, self.NameCallback, ctypes.c_ssize_t]
        self.api.EnumResourceNamesW.restype = w.BOOL
        self.api.EnumResourceLanguagesW.argtypes = [w.HMODULE, ctypes.c_void_p, ctypes.c_void_p,
                                                    self.LanguageCallback, ctypes.c_ssize_t]
        self.api.EnumResourceLanguagesW.restype = w.BOOL

    def read(self, path):
        # Data/resource mapping only: no DllMain or executable entry point runs.
        module = self.api.LoadLibraryExW(str(path), None, 0x2 | 0x20)
        if not module:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            names, languages = [], []
            def name_callback(module, kind, name, parameter):
                names.append(int(name or 0))
                return len(names) <= 8
            callback = self.NameCallback(name_callback)
            if not self.api.EnumResourceNamesW(module, ctypes.c_void_p(24), callback, 0):
                raise ctypes.WinError(ctypes.get_last_error())
            require(names == [1], "Exactly the original process manifest resource is required.")
            def language_callback(module, kind, name, language, parameter):
                languages.append(int(language))
                return len(languages) <= 8
            callback_language = self.LanguageCallback(language_callback)
            if not self.api.EnumResourceLanguagesW(module, ctypes.c_void_p(24), ctypes.c_void_p(1),
                                                   callback_language, 0):
                raise ctypes.WinError(ctypes.get_last_error())
            require(len(languages) == 1, "The original manifest language must be unambiguous.")
            resource = self.api.FindResourceExW(module, ctypes.c_void_p(24), ctypes.c_void_p(1), languages[0])
            require(bool(resource), "Original process manifest is absent.")
            size = self.api.SizeofResource(module, resource)
            require(0 < size <= 65536, "Process manifest must be bounded.")
            loaded = self.api.LoadResource(module, resource)
            pointer = self.api.LockResource(loaded)
            require(bool(pointer), "Process manifest bytes are unavailable.")
            return languages[0], ctypes.string_at(pointer, size)
        finally:
            self.api.FreeLibrary(module)

    def replace(self, path, language, raw):
        handle = self.api.BeginUpdateResourceW(str(path), False)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        committed = False
        primary = None
        try:
            buffer = ctypes.create_string_buffer(raw)
            if not self.api.UpdateResourceW(handle, ctypes.c_void_p(24), ctypes.c_void_p(1),
                                            language, buffer, len(raw)):
                raise ctypes.WinError(ctypes.get_last_error())
            committed = True
        except BaseException as error:
            primary = error
            raise
        finally:
            if not self.api.EndUpdateResourceW(handle, not committed):
                failure = ctypes.WinError(ctypes.get_last_error())
                if primary is None:
                    raise failure
                primary.add_note("Discarding manifest update also failed: " + str(failure))

def utf8_manifest(original):
    require(b"<!DOCTYPE" not in original.upper() and b"<!ENTITY" not in original.upper(),
            "No external or declared manifest entities are admitted.")
    root = ET.fromstring(original)
    require(root.tag == "{" + ASSEMBLY + "}assembly"
            and root.get("manifestVersion") == "1.0", "Original manifest root differs.")
    original_tree = ET.tostring(root, encoding="utf-8")
    require(not list(root.iter("{" + CODE_PAGE + "}activeCodePage")),
            "The original process already declares a code page; inspect it first.")
    applications = root.findall("{" + RESOURCE + "}application")
    require(len(applications) <= 1, "Ambiguous process application manifest.")
    created_application = not applications
    application = ET.SubElement(root, "{" + RESOURCE + "}application") if created_application else applications[0]
    settings = application.findall("{" + RESOURCE + "}windowsSettings")
    require(len(settings) <= 1, "Ambiguous process Windows settings.")
    created_settings = not settings
    setting = ET.SubElement(application, "{" + RESOURCE + "}windowsSettings") if created_settings else settings[0]
    page = ET.SubElement(setting, "{" + CODE_PAGE + "}activeCodePage")
    page.text = "UTF-8"
    patched = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    setting.remove(page)
    if created_settings:
        application.remove(setting)
    if created_application:
        root.remove(application)
    require(ET.tostring(root, encoding="utf-8") == original_tree,
            "Only the process activeCodePage setting may change.")
    return patched


def _read(path, *, size, checksum):
    path = local_path(path)
    before = path.stat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and before.st_size == size, "The exact independent executable is required.")
    with verified_reader(path, expected_identity=file_identity(before)) as stream:
        raw = stream.read(size + 1)
    require(len(raw) == size and sha256(raw).hexdigest() == checksum,
            "The fixed complete executable identity differs.")
    return raw


def prepare(executable):
    """Modify only the independently extracted private executable, with exact pins."""
    require(os.name == "nt", "Preparing this Windows resource requires Windows.")
    executable = local_path(executable)
    parent_identity = executable.parent.stat()
    original = _read(executable, size=ORIGINAL_BYTES, checksum=ORIGINAL_SHA256)
    original_pe = pe_identity(original)
    resources = Resources()
    language, source_manifest = resources.read(executable)
    require(language == 1033 and sha256(source_manifest).hexdigest() == ORIGINAL_MANIFEST_SHA256,
            "The exact original process manifest is required.")
    replacement = utf8_manifest(source_manifest)
    require(sha256(replacement).hexdigest() == DERIVATIVE_MANIFEST_SHA256,
            "The reviewed UTF-8 process manifest differs.")
    resources.replace(executable, language, replacement)
    require(os.path.samestat(parent_identity, executable.parent.stat()),
            "The private preparation parent changed during resource replacement.")
    derived = _read(executable, size=DERIVATIVE_BYTES, checksum=DERIVATIVE_SHA256)
    observed_language, observed_manifest = resources.read(executable)
    require(observed_language == language and observed_manifest == replacement
            and pe_identity(derived) == original_pe,
            "The derivative must preserve every non-resource PE section and entry point.")
    return {
        "profile": PROFILE, "original_bytes": ORIGINAL_BYTES,
        "original_sha256": ORIGINAL_SHA256, "derived_bytes": DERIVATIVE_BYTES,
        "derived_sha256": DERIVATIVE_SHA256, "original_manifest_language": language,
        "original_manifest_sha256": ORIGINAL_MANIFEST_SHA256,
        "derived_manifest_sha256": DERIVATIVE_MANIFEST_SHA256,
        "original_manifest_hex": source_manifest.hex(),
        "derived_manifest_utf8": replacement.decode("utf-8"),
        "non_resource_pe_identity": original_pe,
        "modification": "Only RT_MANIFEST ID 1: process activeCodePage UTF-8.",
        "independent_native_path_observation_run": 47151164155,
        "signing": "NOT_SIGNED", "native_execution_by_preparer": "NOT_RUN",
    }
