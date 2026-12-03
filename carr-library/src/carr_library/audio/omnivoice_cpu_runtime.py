"""Hold the independently qualified CPU OmniVoice companion without executing it.

The original legacy OmniVoice assets and profiles remain separate. A native DLL
build alone cannot authorize this complete interpreter, NumPy, binding and model
package. QUALIFIED_MANIFESTS is populated only from a genuine complete native
companion qualification.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
import re

from .. import local_companion_host as host
from ..installation_lease import plain
from .jobs import file_identity, verified_reader
from .model_manifest import (
    ModelManifestError, _complete_inventory, _read_json_snapshot, local_path,
)
from .models import digest


PROFILE_ID = "omnivoice-a5bd24f6-ggml-const-d4aae3ae-cpu-avx2-abi4"
SCHEMA = "resonance-omnivoice-cpu-companion/1"
PYTHON_ARCHIVE_SHA256 = "f31751f4a8483f5ac7cd77ad83f8dfb80d9f2a7245bff1585e27516c777fb46f"
SOURCE_COMMIT = "a5bd24f6b675335d1c9c0e945793d0de9fabe9a4"
GGML_COMMIT = "0d403add5cb6329935290f02462e1072045aacd2"
# Fixed whole companion qualified by the actual full-f317 installed worker on
# source 761bed66978c1151f17ad1da355a84763b5c04ef, private run 47144007248:
# two original EN/UK renders plus live native cancellation and complete integrity.
# Raw installed receipt SHA256:
# d1407e04671fa733eeb31c9c2848682ed043670aadf2d946601f37a5bd93dfa3
# This permits exact-package CPU use; listening, voice similarity and linguistic
# quality were not attested by that functional qualification.
QUALIFIED_MANIFESTS = frozenset((
    "5dafcae882f2643995f64ce6b2ece4049754fcf161fbda629245f1d74ae91779",
))
MANIFEST = "companion-manifest.json"
BINDING = "binding/unified_model.py"
CATALOG = "catalog/omnivoice_languages.tsv"
NATIVE_DLL = "native/libomnivoice.dll"
NATIVE_DLL_SHA256 = "d4aae3ae81b5f47bb681ce52b661c78182a6e4b68d64087cdccaec23a28406e9"
NATIVE_INPUTS_SHA256 = "19052720c3960ffe8cbc854d542f095ff37e3d33c01f0031c7775db367c99718"
DERIVATIVE_FILES = {
    "provenance/omnivoice-cpu-native-inputs.json": "19052720c3960ffe8cbc854d542f095ff37e3d33c01f0031c7775db367c99718",
    "provenance/original-native-qualification.json": "32772682db589406272f0d1ce96733468ce7eaa6762ce1159489937f0d7c1c65",
    "provenance/native-recovery/ggml-const-load.patch": "d00f043398a013dfc0511248821c267ea0ebfa0bebd18f3655aa2d20d513a928",
    "provenance/native-recovery/native-inputs.json": "a5687e20e2561a92516517cb4deed0dbc141b970ee068df969adcf7da2d4e15b",
    "provenance/native-recovery/notices/ggml-MIT.txt": "94f29bbed6a22c35b992c5c6ebf0e7c92f13b836b90f36f461c9cf2f0f1d010d",
    "provenance/native-recovery/notices/llvm/LICENSE.TXT": "8d85c1057d742e597985c7d4e6320b015a9139385cff4cbae06ffc0ebe89afee",
    "provenance/native-recovery/notices/llvm/aarch64-w64-mingw32/share/mingw32/COPYING": "99a69660981156c21336fdb5661f89341b013c94e4bf9e1c7467b4745718397f",
    "provenance/native-recovery/notices/llvm/aarch64-w64-mingw32/share/mingw32/COPYING.MinGW-w64-runtime.txt": "1db8da07b436c68833c0673ffee3d9fcb2526047f3820b81661865dfedc79a1f",
    "provenance/native-recovery/notices/llvm/aarch64-w64-mingw32/share/mingw32/COPYING.MinGW-w64.txt": "f38e6194bd3bfa1b654f118e5acefe0aead437bbe669eee43957ccc65a7127f1",
    "provenance/native-recovery/notices/llvm/aarch64-w64-mingw32/share/mingw32/COPYING.winpthreads.txt": "63263614cdd29f2f93cba85e992f041b31f9fc7b4033692f31269489a8a1b177",
    "provenance/native-recovery/notices/llvm/aarch64-w64-mingw32/share/mingw32/COPYING.winstorecompat.txt": "fa7368d1f93d890c173177475d8ec7aff265a7d08f1f364d66f74d138978ce36",
    "provenance/native-recovery/notices/llvm/armv7-w64-mingw32/share/mingw32/COPYING": "99a69660981156c21336fdb5661f89341b013c94e4bf9e1c7467b4745718397f",
    "provenance/native-recovery/notices/llvm/armv7-w64-mingw32/share/mingw32/COPYING.MinGW-w64-runtime.txt": "1db8da07b436c68833c0673ffee3d9fcb2526047f3820b81661865dfedc79a1f",
    "provenance/native-recovery/notices/llvm/armv7-w64-mingw32/share/mingw32/COPYING.MinGW-w64.txt": "f38e6194bd3bfa1b654f118e5acefe0aead437bbe669eee43957ccc65a7127f1",
    "provenance/native-recovery/notices/llvm/armv7-w64-mingw32/share/mingw32/COPYING.winpthreads.txt": "63263614cdd29f2f93cba85e992f041b31f9fc7b4033692f31269489a8a1b177",
    "provenance/native-recovery/notices/llvm/armv7-w64-mingw32/share/mingw32/COPYING.winstorecompat.txt": "fa7368d1f93d890c173177475d8ec7aff265a7d08f1f364d66f74d138978ce36",
    "provenance/native-recovery/notices/llvm/busybox/LICENSE.txt": "bbfc9843646d483c334664f651c208b9839626891d8f17604db2146962f43548",
    "provenance/native-recovery/notices/llvm/busybox/share/make/COPYING.txt": "e79e9c8a0c85d735ff98185918ec94ed7d175efc377012787aebcf3b80f0d90b",
    "provenance/native-recovery/notices/llvm/i686-w64-mingw32/share/mingw32/COPYING": "99a69660981156c21336fdb5661f89341b013c94e4bf9e1c7467b4745718397f",
    "provenance/native-recovery/notices/llvm/i686-w64-mingw32/share/mingw32/COPYING.MinGW-w64-runtime.txt": "1db8da07b436c68833c0673ffee3d9fcb2526047f3820b81661865dfedc79a1f",
    "provenance/native-recovery/notices/llvm/i686-w64-mingw32/share/mingw32/COPYING.MinGW-w64.txt": "f38e6194bd3bfa1b654f118e5acefe0aead437bbe669eee43957ccc65a7127f1",
    "provenance/native-recovery/notices/llvm/i686-w64-mingw32/share/mingw32/COPYING.winpthreads.txt": "63263614cdd29f2f93cba85e992f041b31f9fc7b4033692f31269489a8a1b177",
    "provenance/native-recovery/notices/llvm/i686-w64-mingw32/share/mingw32/COPYING.winstorecompat.txt": "fa7368d1f93d890c173177475d8ec7aff265a7d08f1f364d66f74d138978ce36",
    "provenance/native-recovery/notices/llvm/python/LICENSE.txt": "b0e25a78cffb43f4d92de8b61ccfa1f1f98ecbc22330b54b5251e7b6ba010231",
    "provenance/native-recovery/notices/llvm/python/lib/python3.14/LICENSE.txt": "b0e25a78cffb43f4d92de8b61ccfa1f1f98ecbc22330b54b5251e7b6ba010231",
    "provenance/native-recovery/notices/llvm/python/share/libffi/LICENSE.txt": "67894089811f93fca47a76f85e017da6f8582d4ba0905963c6e0f1ad6df7a195",
    "provenance/native-recovery/notices/llvm/share/gendef/COPYING.txt": "8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903",
    "provenance/native-recovery/notices/llvm/share/make/COPYING.txt": "e79e9c8a0c85d735ff98185918ec94ed7d175efc377012787aebcf3b80f0d90b",
    "provenance/native-recovery/notices/llvm/share/widl/COPYING.txt": "99a69660981156c21336fdb5661f89341b013c94e4bf9e1c7467b4745718397f",
    "provenance/native-recovery/notices/llvm/x86_64-w64-mingw32/share/mingw32/COPYING": "99a69660981156c21336fdb5661f89341b013c94e4bf9e1c7467b4745718397f",
    "provenance/native-recovery/notices/llvm/x86_64-w64-mingw32/share/mingw32/COPYING.MinGW-w64-runtime.txt": "1db8da07b436c68833c0673ffee3d9fcb2526047f3820b81661865dfedc79a1f",
    "provenance/native-recovery/notices/llvm/x86_64-w64-mingw32/share/mingw32/COPYING.MinGW-w64.txt": "f38e6194bd3bfa1b654f118e5acefe0aead437bbe669eee43957ccc65a7127f1",
    "provenance/native-recovery/notices/llvm/x86_64-w64-mingw32/share/mingw32/COPYING.winpthreads.txt": "63263614cdd29f2f93cba85e992f041b31f9fc7b4033692f31269489a8a1b177",
    "provenance/native-recovery/notices/llvm/x86_64-w64-mingw32/share/mingw32/COPYING.winstorecompat.txt": "fa7368d1f93d890c173177475d8ec7aff265a7d08f1f364d66f74d138978ce36",
    "provenance/native-recovery/notices/omnivoice-MIT.txt": "cddbecd5db98ec5bd44af3e7221b6d44c3e9fed1c92940a3be5b0080c9b86475",
    "provenance/native-recovery/source-derivative.json": "3896e2d94a175815e3bd1fa87e61bf93d0dd36a50e17f3d288fc855507da56f6"
}
MODELS = ("models/omnivoice-base-Q4_K_M.gguf",
          "models/omnivoice-tokenizer-Q4_K_M.gguf")
ORIGINAL_ASSETS = {
    BINDING: "cbb8c5bcaab838b5a53c6a2662e81e19be71b93149e2302d83bb24a40fe311dc",
    CATALOG: "0dd1fe85553a32c7b303740065186e64941ea7571ad49c2708ca8c0aaa603a27",
    "native/libc++.dll": "a0f7544c848fd671657423163220de50c2cd3ade55344a30846679759a795d0e",
    "native/libunwind.dll": "609c7eec28fb7e53c49b6d9affd5c0332c2997824a1eb8ba064dbaf2013140c4",
    MODELS[0]: "4836ba5affcb83c04d08b3e96b6e48ac839947ee3864188739807b68e0e159c6",
    MODELS[1]: "988fc32bc699bce361c44e9af8383be9811960441f293eb5ab4ec6bf6386378d",
}
MAX_MANIFEST = 16 * 1024**2
MAX_TOTAL_BYTES = 8 * 1024**3
_FIELDS = {"schema", "profile", "python_archive_sha256", "source_commit",
           "ggml_commit", "device", "abi_version", "files"}


def _cancel(cancelled):
    if cancelled():
        raise InterruptedError("OmniVoice CPU runtime verification cancelled.")


def require_qualified(checksum):
    """Accept only an independently qualified whole-package identity."""
    if (type(checksum) is not str or re.fullmatch(r"[0-9a-f]{64}", checksum) is None
            or checksum not in QUALIFIED_MANIFESTS):
        raise ModelManifestError("Choose a genuinely qualified complete OmniVoice CPU companion.")
    return checksum


def runtime_identity(checksum):
    return digest({"schema": SCHEMA, "profile": PROFILE_ID,
                   "manifest_sha256": require_qualified(checksum)})


def _manifest_files(manifest):
    expected = {"schema": SCHEMA, "profile": PROFILE_ID,
                "python_archive_sha256": PYTHON_ARCHIVE_SHA256,
                "source_commit": SOURCE_COMMIT, "ggml_commit": GGML_COMMIT,
                "device": "CPU"}
    if (type(manifest) is not dict or set(manifest) != _FIELDS
            or any(manifest[name] != value for name, value in expected.items())
            or type(manifest["abi_version"]) is not int or manifest["abi_version"] != 4):
        raise ModelManifestError("The OmniVoice companion is not the exact reviewed CPU ABI4 profile.")
    files = host._files(manifest["files"])
    if any(files.get(name) != checksum for name, checksum in ORIGINAL_ASSETS.items()):
        raise ModelManifestError("An original OmniVoice binding, catalog, runtime or model identity changed.")
    required = {NATIVE_DLL, "runtime/python.exe", "runtime/Lib/site-packages/numpy/__init__.py"}
    if not required <= files.keys() or not any(name.startswith("notices/") for name in files):
        raise ModelManifestError("The complete CPU interpreter, NumPy, native runtime and notices are required.")
    if (files.get(NATIVE_DLL) != NATIVE_DLL_SHA256
            or any(files.get(name) != checksum for name, checksum in DERIVATIVE_FILES.items())):
        raise ModelManifestError("The CPU library or its separately reviewed ggml derivative provenance changed.")
    for prefix, names in (
            ("binding/", {BINDING}), ("catalog/", {CATALOG}),
            ("models/", set(MODELS)),
            ("native/", {NATIVE_DLL, "native/libc++.dll", "native/libunwind.dll"})):
        if {name for name in files if name.startswith(prefix)} != names:
            raise ModelManifestError("The OmniVoice CPU component directory contains an unexpected file.")
    return files


def _inventory(root, manifest, files, checksum, cancelled):
    _cancel(cancelled)
    if (_complete_inventory(root, manifest, cancelled=cancelled) != files.keys()
            or _read_json_snapshot(manifest, max_bytes=MAX_MANIFEST)[1] != checksum):
        raise ModelManifestError("The complete OmniVoice CPU inventory changed during admission.")
    _cancel(cancelled)


def _payload_limit(name):
    if name == BINDING:
        return 512 * 1024
    if name == CATALOG:
        return 128 * 1024
    if name in MODELS:
        return 1024**3
    if name.startswith("native/"):
        return 256 * 1024**2
    return MAX_TOTAL_BYTES


def _close(held, recheck, primary):
    """Recheck success and close every reader without hiding a worker failure."""
    secondary = None
    try:
        if recheck is not None:
            recheck()
    except BaseException as error:
        secondary = error
    try:
        held.close()
    except BaseException as error:
        if secondary is None:
            secondary = error
        else:
            secondary.add_note("Retained OmniVoice CPU readers also failed to close cleanly: " +
                               type(error).__name__ + ": " + str(error))
    if secondary is not None:
        if primary is None:
            raise secondary
        primary.add_note("OmniVoice CPU runtime final verification also failed: " +
                         type(secondary).__name__ + ": " + str(secondary))


@contextmanager
def admitted_runtime(root, *, expected_manifest_sha256=None, cancelled=lambda: False):
    """Hold the complete admitted CPU package and installed host through use.

    This context must surround the caller's existing owned child operation on a
    background worker. It neither imports the binding/NumPy nor starts a model.
    A caller may omit the expected pin only when the observed manifest is already
    in the independent qualification allowlist.
    """
    if expected_manifest_sha256 is not None:
        expected_manifest_sha256 = require_qualified(expected_manifest_sha256)
    _cancel(cancelled)
    root = host.checked_directory(local_path(root))
    manifest_path = root / MANIFEST
    held, primary, recheck = ExitStack(), None, None
    try:
        info = plain(manifest_path)
        held.enter_context(verified_reader(manifest_path, expected_identity=file_identity(info)))
        manifest, checksum = _read_json_snapshot(manifest_path, max_bytes=MAX_MANIFEST)
        require_qualified(checksum)
        if expected_manifest_sha256 is not None and checksum != expected_manifest_sha256:
            raise ModelManifestError("The selected OmniVoice CPU manifest differs from its qualified pin.")
        files = _manifest_files(manifest)
        _inventory(root, manifest_path, files, checksum, cancelled)
        admitted_host = held.enter_context(host.admitted_companion_host(
            "voice-cpu", root, expected_manifest_sha256=checksum, cancelled=cancelled))
        total = admitted_host["runtime_bytes"]
        for name, expected in sorted(files.items()):
            if name.startswith("runtime/"):
                continue  # already hashed and held by the complete installed-host admission
            path = root / name
            if name == NATIVE_DLL and plain(path).st_size == 0:
                raise ModelManifestError("The independently qualified CPU native library is missing.")
            total += host._hold_bytes(held, path, expected,
                min(_payload_limit(name), MAX_TOTAL_BYTES - total), cancelled)
        # Reuse the existing language parser only after every original asset and
        # the complete qualified package have been admitted. The binding is inert.
        from .kx47_omnivoice import _catalog
        stream = held.enter_context(verified_reader(root / CATALOG))
        languages = frozenset(_catalog(stream))
        recheck = lambda: _inventory(root, manifest_path, files, checksum, cancelled)
        recheck()
        yield {"root": root, "python": admitted_host["python"],
               "interpreter_sha256": files["runtime/python.exe"],
               "languages": languages, "binding": root / BINDING,
               "binding_sha256": ORIGINAL_ASSETS[BINDING],
               "models": root / "models", "native": root / "native",
               "manifest_sha256": checksum, "profile": PROFILE_ID}
    except BaseException as error:
        primary = error
        raise
    finally:
        _close(held, recheck, primary)
