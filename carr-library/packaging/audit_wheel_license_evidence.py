"""Read-only, exact selected-wheel license evidence; not distribution clearance.

Reuse the canonical Windows wheel/lock/SBOM admission functions. No extraction,
installation, execution or redistribution of downloaded wheel contents.
"""
from __future__ import annotations

import argparse
from collections import Counter
from itertools import islice
from email.header import Header, decode_header
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import tempfile
import stat
import os
import re
import zipfile
from zipfile import ZipFile

from packaging.licenses import InvalidLicenseExpression, canonicalize_license_expression

import build_windows_bundle as bundle

MAX_LICENSE_BYTES = 4 * 1024 * 1024
MAX_LICENSE_FILES = 128
MAX_LICENSE_TOTAL = 32 * 1024 * 1024
# Locked Windows wheels only; not a model or general asset archive limit.
MAX_AUDIT_WHEEL_BYTES = 1024 * 1024 * 1024
MAX_AUDIT_WHEEL_MEMBERS = 100_000
MAX_AUDIT_WHEEL_DIRECTORY_BYTES = 32 * 1024 * 1024
# A local audit admission policy, not a claim that other ZIP methods are invalid.
# CPython 3.11's BZIP2/LZMA ZIP readers can decompress beyond the requested
# output length before slicing it to the declared size.
AUDIT_COMPRESSION = (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)

# A reviewed text encoding is not legal clearance. Bind the exception to the
# exact selected wheel, member path, original bytes and upstream UTF-8 bytes.
REVIEWED_NOTICE_ENCODINGS = {
    ("pypdfium2-5.13.0-py3-none-win_amd64.whl",
     "pypdfium2-5.13.0.dist-info/licenses/data/windows_x64/BUILD_LICENSES/freetype.txt"): {
        "encoding": "iso-8859-1",
        "wheel_sha256": "47dcca2a8d507b5fd24f94c3c9d48fb379430f097bc20f01beff6c963ffbcedb",
        "member_sha256": "f4b133e25df1f86ad3ffea453aa0e613f0474f34778dbbb3e437e7b2724937d8",
        "source_utf8_sha256": "4a9a548027a2c1d37788519dea833294c9c81f1ebc280e817f41f50d0c642d78",
        "source_commit": "a4659102e4c258ee18c661232c0f9763f6c85ad0",
        "source": "https://github.com/pypdfium2-team/pypdfium2/blob/"
                  "a4659102e4c258ee18c661232c0f9763f6c85ad0/BUILD_LICENSES/freetype.txt",
    },
}


def _safe_notice_path(name):
    """Admit an ordinary relative path representable by Windows file APIs."""
    if (not isinstance(name, str) or not name or PurePosixPath(name).is_absolute()
            or any(ord(c) < 32 or 127 <= ord(c) <= 159 or 0xd800 <= ord(c) <= 0xdfff
                   or c in '\\:<>"|?*' for c in name)):
        return False
    reserved = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    reserved.update(prefix + digit for prefix in ("COM", "LPT")
                    for digit in "123456789¹²³")
    return all(part not in ("", ".", "..") and not part.endswith((" ", "."))
               and len(part.encode("utf-16-le")) <= 510
               and part.split(".", 1)[0].rstrip(" ").upper() not in reserved
               for part in name.split("/"))


def _declared_notice_path(value):
    # The shared wheel parser uses email's compat32 policy. Its Header object
    # preserves non-ASCII raw header bytes; str(value) would replace them.
    if isinstance(value, Header):
        chunks = decode_header(value)
        if (len(chunks) != 1 or chunks[0][1] != "unknown-8bit"
                or not isinstance(chunks[0][0], bytes)):
            raise ValueError("unsafe declared license path encoding")
        try:
            value = chunks[0][0].decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise ValueError("unsafe declared license path encoding") from exc
    if not _safe_notice_path(value):
        raise ValueError("unsafe declared license path")
    return value


def _bounded_bytes(path, maximum):
    with bundle.regular(path).open("rb") as stream:
        raw = stream.read(maximum + 1)
    if not 0 < len(raw) <= maximum:
        raise ValueError("audit input exceeds byte budget or is empty")
    return raw


def _copy_wheel_snapshot(path, snapshot):
    """Bound the copy by its opened size; parse only hash-admitted private bytes."""
    with bundle.regular(path).open("rb") as source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("expected a regular wheel")
        if not 0 < info.st_size <= MAX_AUDIT_WHEEL_BYTES:
            raise ValueError("wheel exceeds audit byte budget or is empty")
        remaining = info.st_size
        digest = sha256()
        with snapshot.open("xb") as target:
            while remaining:
                block = source.read(min(1024 * 1024, remaining))
                if not block:
                    raise ValueError("wheel was truncated during the evidence audit")
                if target.write(block) != len(block):
                    raise OSError("short wheel snapshot write")
                digest.update(block)
                remaining -= len(block)
            if source.read(1):
                raise ValueError("wheel grew during the evidence audit")
    expected = digest.hexdigest()
    # The source digest alone cannot establish what the parser will read.
    # Verify the completed private snapshot after the writer has closed.
    if snapshot.stat().st_size != info.st_size or bundle.sha256(bundle.regular(snapshot)) != expected:
        raise OSError("wheel snapshot differs from copied bytes")
    return expected, info.st_size


def _notice_text_candidate(raw):
    """Classify readable text conservatively; never infer legal clearance."""
    # UTF-32 signatures overlap the UTF-16 little-endian signature.
    if raw.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        encoding = "utf-32"
    elif raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        encoding = "utf-16"
    else:
        encoding = "utf-8-sig"
    try:
        text = raw.decode(encoding)
    except UnicodeDecodeError:
        return False
    # Preserve hashes even for unknown encodings or opaque documents; they
    # require human review rather than being accepted as sufficient notices.
    return bundle.notice_text_candidate(text)


def _reviewed_notice_encoding(path, member, raw):
    review = REVIEWED_NOTICE_ENCODINGS.get((path.name, member))
    if (review is None or review["encoding"] != "iso-8859-1"
            or sha256(raw).hexdigest() != review["member_sha256"]
            or not re.fullmatch(r"[0-9a-f]{40}", review["source_commit"])
            or not bundle._notice_source_is_pinned(review["source"], review["source_commit"])):
        return None
    text = raw.decode("iso-8859-1")
    if (not bundle.notice_text_candidate(text)
            or sha256(text.encode("utf-8")).hexdigest() != review["source_utf8_sha256"]
            or bundle.sha256(path) != review["wheel_sha256"]):
        return None
    return dict(review)


def _license_members(path, metadata):
    prefix = "-".join(path.name.split("-")[:2]) + ".dist-info/"
    declared = metadata.get_all("License-File", [])
    if len(declared) > MAX_LICENSE_FILES:
        raise ValueError("license declaration exceeds file-count budget")
    declared = [_declared_notice_path(value) for value in declared]
    if len({name.casefold() for name in declared}) != len(declared):
        raise ValueError("ambiguous declared license path")
    with ZipFile(path) as archive:
        # Bounds the license scan after ZIP central-directory parsing, not
        # the parser's initial memory allocation.
        members = archive.infolist()
        if len(members) > MAX_AUDIT_WHEEL_MEMBERS:
            raise ValueError("wheel license scan exceeds archive-member budget")
        counts = Counter(info.filename for info in members)
        by_name = {}
        root = prefix + "licenses/"
        root_key = tuple(root.rstrip("/").casefold().split("/"))
        for info in members:
            name = info.filename
            # A notice can have an arbitrary leaf name inside the PEP 639 root.
            # Do not silently omit a noncanonical alias of that root on Windows.
            under_root = any(key[:len(root_key)] == root_key
                             for key in bundle._archive_path_keys(name))
            if under_root:
                spelling = name[:-1] if info.is_dir() else name
                if (not name.startswith(root) or not _safe_notice_path(spelling)
                        or info.orig_filename != name):
                    raise ValueError("unsafe license archive member")
                if (info.is_dir() and info.create_system == 3
                        and stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFDIR)):
                    raise ValueError("expected an ordinary license directory")
            if info.is_dir():
                continue
            leaf = PurePosixPath(name.replace("\\", "/")).name.split(":", 1)[0].rstrip(" .").lower()
            # Some binary distributions keep licenses in their import package,
            # e.g. onnxruntime/LICENSE and ThirdPartyNotices.txt. Include actual
            # notice documents throughout the wheel, not executable modules.
            stem = PurePosixPath(leaf).stem if PurePosixPath(leaf).suffix in (
                ".txt", ".md", ".rst", ".html", ".htm", ".xml", ".rtf", ".json") else leaf
            forms = ("license", "licence", "licenses", "copying", "notice", "notices",
                     "copyright", "authors", "thirdpartynotices", "third_party_notices",
                     "third-party-notices")
            recognized = (stem in forms or any(stem.startswith(value + separator)
                          for value in forms for separator in ("-", "_")))
            if name.startswith(prefix + "licenses/") or recognized:
                if not _safe_notice_path(name) or info.orig_filename != name:
                    raise ValueError("unsafe license archive member")
                if name in by_name:
                    raise ValueError("ambiguous license archive member")
                by_name[name] = info
        missing = []
        for name in declared:
            matches = [candidate for candidate in (prefix + "licenses/" + name, prefix + name)
                       if candidate in counts]
            if len(matches) > 1:
                raise ValueError("ambiguous declared license path")
            if not matches:
                missing.append(name)
            else:
                candidate = matches[0]
                if counts[candidate] != 1:
                    raise ValueError("ambiguous declared license archive member")
                by_name[candidate] = archive.getinfo(candidate)
        if len(by_name) > MAX_LICENSE_FILES:
            raise ValueError("license inventory exceeds file-count budget")
        bundle.reject_archive_aliases(archive, by_name, label="license")
        total = 0
        evidence = []
        for name, info in sorted(by_name.items()):
            if info.orig_filename != name:
                raise ValueError("unsafe license archive member")
            if info.is_dir() or info.file_size > MAX_LICENSE_BYTES:
                raise ValueError("license member exceeds byte budget or is a directory")
            if (info.external_attr & 0x10 or (info.create_system == 3
                    and stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG))):
                raise ValueError("expected an ordinary license document")
            total += info.file_size
            if total > MAX_LICENSE_TOTAL:
                raise ValueError("license inventory exceeds total byte budget")
            if info.compress_type not in AUDIT_COMPRESSION:
                raise ValueError("unsupported license member compression for bounded audit")
            with archive.open(info) as stream:
                raw = stream.read(info.file_size + 1)
            if len(raw) != info.file_size:
                raise ValueError("license member length differs from its ZIP record")
            candidate = _notice_text_candidate(raw)
            review = None if candidate else _reviewed_notice_encoding(path, name, raw)
            entry = {"path": name, "bytes": len(raw), "sha256": sha256(raw).hexdigest(),
                     "nonblank": bool(raw.strip()), "text_candidate": candidate or review is not None}
            if review is not None:
                entry["reviewed_encoding"] = review
            evidence.append(entry)
    return declared, missing, evidence


# Reviewed short legacy declaration aliases for exact Windows x64 CP311 wheels.
# Evidence: Actions run 46818948946, artifact 15575155224, source e8960105.
# These are package declarations, not native dependency or redistribution clearance.
_REVIEWED_LEGACY_LICENSE_ALIASES = {
    ("flatbuffers", "25.12.19",
     "7634f50c427838bb021c2d66a3d1168e9d199b0607e6329399f04846d42e20b4"): ("Apache 2.0", "Apache-2.0"),
    ("onnxruntime", "1.32.0",
     "d7e0c45cc5f456ad7805e6dd256a7662736cda9c2fd17becae194eb3c2f6df72"): ("MIT License", "MIT"),
    ("protobuf", "7.36.2",
     "a300819d441e078a5608c0d3c709796bb548136058fda017ae51d425b44fd353"): ("3-Clause BSD License", "BSD-3-Clause"),
    ("shellingham", "1.5.4",
     "7ecfff8f2fd72616f7481040475a65b2bf8af90a56c89140852d1120324e8686"): ("ISC License", "ISC"),
    ("win32-setctime", "1.2.1",
     "a9edc685b35414bec69392c866ed82456ad125ac4a6a4b703ec1d8b462d4f477"): ("MIT license", "MIT"),
}


# Exact upstream release LICENSE evidence for wheels without a declaration.
# Source tags and document blobs verified against the retained notice records.
# This records the upstream project license, not a native/dependency clearance.
_REVIEWED_UPSTREAM_LICENSES = {
    ("loguru", "0.7.3",
     "31a33c10c8e1e10422bfd431aeb5d351c7cf7fa671e3c4df004162264b28220c"): (
        "MIT",
        {
            "component": "loguru",
            "version": "0.7.3",
            "commit": "ae3bfd1b85b6b4a3db535f69b975687c79498be4",
            "source": "https://github.com/Delgan/loguru/blob/ae3bfd1b85b6b4a3db535f69b975687c79498be4/LICENSE",
            "file": "loguru-LICENSE.txt",
            "sha256": "b35d026cc7aca9d5859a02eb87ddf7a386a24c986838651bd1f283f94e003327"
        }),
    ("tokenizers", "0.23.3",
     "1f0823bb00c5fdc98e487354d54dd55a03848d61a1a0bf29a68c77f24f3b26c3"): (
        "Apache-2.0",
        {
            "component": "tokenizers",
            "version": "0.23.3",
            "commit": "301277072263fb3830eb66eec7e47adadf76f1dc",
            "source": "https://github.com/huggingface/tokenizers/blob/301277072263fb3830eb66eec7e47adadf76f1dc/LICENSE",
            "file": "tokenizers-LICENSE.txt",
            "sha256": "c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4"
        }),
}


def _validate_reviewed_upstream_license(component, metadata, digest, notices):
    identity = (component.get("name"), component.get("version"), digest)
    reviewed = _REVIEWED_UPSTREAM_LICENSES.get(identity)
    if reviewed is None:
        raise ValueError("unreviewed upstream license identity")
    expression, record = reviewed
    if metadata.get_all("License", []) or metadata.get_all("License-Expression", []):
        raise ValueError("upstream license source conflicts with wheel declaration")
    if notices != [record]:
        raise ValueError("upstream license notice differs from exact reviewed provenance")
    if component.get("licenses") != [{"expression": expression}]:
        raise ValueError("SBOM upstream license expression differs from reviewed source")
    digests = [row["content"].lower() for row in component.get("hashes", [])
               if row["alg"] == "SHA-256"]
    if digests != [digest]:
        raise ValueError("SBOM upstream license source is not bound to exact selected digest")


# Exact embedded notice identities, independently matched to pinned upstream
# release documents in docs/acceptance/RES14_SOURCE_LICENSE_EVIDENCE_20261202.md.
# Only selected-wheel declaration evidence, not dependency/distribution clearance.
_REVIEWED_EMBEDDED_LICENSES = {
    # Selected Windows NumPy 2.3.5 notice contract; not full native clearance.
    ("numpy", "2.3.5",
     "a414504bef8945eae5f2d7cb7be2d4af77c5d1cb5e20b296c2c25b61dff2900c"): (
        "BSD-3-Clause AND MIT AND Zlib AND BSD-3-Clause-Open-MPI AND (GPL-3.0-or-later WITH GCC-exception-3.1) AND (NCSA OR BSD-3-Clause)", (
            ("numpy-2.3.5.dist-info/LICENSE.txt",
             "596b953e1dcbe829b32ae444387efa15003fc6abdeca8a2179f364a6364c286e"),
            ("numpy/_core/include/numpy/random/LICENSE.txt",
             "d544761558b510866c21f7e8a2d5716fca76e0b98117e3b6b86314db7244d150"),
            ("numpy/ma/LICENSE",
             "d78dbb208b80d92b4d333e41a4baae50d12444f46e53199fa7726a91de6e2da7"),
            ("numpy/random/LICENSE.md",
             "b4bc2f4fa1c95778f1ed3dd8f14706bece399475b978f9f34b5d3cd72521b48a"),
        )),
    # Reviewed wrapper/SIP/PubSub notices only. Native dependency rights remain open.
    ("wxpython", "4.2.4",
     "f48fe7b9f22c7733a06b5901559b5b7e4835fa852cbef0f620ffd0a0030aaf73"): (
        "LGPL-2.0-or-later WITH WxWindows-exception-3.1 AND BSD-2-Clause", (
            ("wx/lib/pubsub/LICENSE_BSD_Simple.txt",
             "42b972151ea0ca1fba614bec8a057abafba9aefca49130e1d86473aad33a2950"),
            ("wxpython-4.2.4.dist-info/licenses/LICENSE.txt",
             "0d5cca7fb8ee32d9313e3b1660a009846caaef4fe166e493c7ca4dfd95a0ab5c"),
        )),
    ("defusedxml", "0.7.1",
     "a352e7e428770286cc899e2542b6cdaedb2b4953ff269a210103ec58f6198a61"): (
        "PSF-2.0", (
            ("defusedxml-0.7.1.dist-info/LICENSE",
             "b80ce9da8c42a1f91079627fbbe2bf27210ae108a0ffe5f077d5b08e076c24c8"),
        )),
    ("quickjs-ng", "0.18.0.2",
     "b8d7376657094402ea6c214c9017633fb015568d0242ed1cb41c19620388864d"): (
        "MIT", (
            ("quickjs_ng-0.18.0.2.dist-info/licenses/LICENSE",
             "eac6e04a1feb150e577c140f4897b23be9e95384292482b4da74f493358c6f4d"),
        )),
    ("mmh3", "5.3.1",
     "dbb93d9ce4ce756952329aa4c583c54140f95dabe226f2b6937b17cb1ab4d817"): (
        "MIT", (
            ("mmh3-5.3.1.dist-info/licenses/LICENSE",
             "3bb6a905a54b7e1fbcaf21f60c35cbec5d19355e0ad428666e8e24017c2e52cd"),
        )),
    ("py-rust-stemmers", "0.1.8",
     "13b25ce65509ff7e37725bd38c62704f32ae0604ac0899f43c8cce41d5543212"): (
        "MIT", (
            ("py_rust_stemmers-0.1.8.dist-info/licenses/LICENSE",
             "9449057776c984e88e29ea1ee135caeba2347756d0c74480f7afc4f16f636f68"),
        )),
    ("colorama", "0.4.6",
     "4f1d9991f5acc0ca119f9d443620b77f9d6b33703e51011c16baf57afb285fc6"): (
        "BSD-3-Clause", (
            ("colorama-0.4.6.dist-info/licenses/LICENSE.txt",
             "cac35c02686e5d04a5a7140bfb3b36e73aed496656e891102e428886d7930318"),
        )),
    ("markdown-it-py", "4.3.0",
     "7aa1511a46c39138de78d9eba92ce47e63124d8003fc98b3a351909e04239efa"): (
        "MIT", (
            ("markdown_it_py-4.3.0.dist-info/licenses/LICENSE",
             "4a2260d6e2cd0f5a151a1e86dbfe7d3ed552b1e2beabf9941c1ba5c49cbce484"),
            ("markdown_it_py-4.3.0.dist-info/licenses/LICENSE.markdown-it",
             "792c48c5a849a15fdf9e37e8bcf9e6d1dd13b32b46c642a748a0a46a9919d473"),
        )),
    ("mdurl", "0.1.2",
     "84008a41e51615a49fc9966191ff91509e3c40b939176e643fd50a5c2196b8f8"): (
        "MIT", (
            ("mdurl-0.1.2.dist-info/LICENSE",
             "7c605df6e28667a9603118e98274f64a49ce3eed0d26fccce9534a345e0ef955"),
        )),
}


# Some reviewed embedded wheels also carry exact legacy License headers. Bind
# the exact parser-returned UTF-8 bytes; do not normalize arbitrary prose.
_REVIEWED_EMBEDDED_LEGACY_FIELDS = {
    ("numpy", "2.3.5",
     "a414504bef8945eae5f2d7cb7be2d4af77c5d1cb5e20b296c2c25b61dff2900c"):
        "9c6fafd6916bb00a57a06ce44af52ee0ab2b7c89a382156c1a2ee83d465e9cd9",
    ("wxpython", "4.2.4",
     "f48fe7b9f22c7733a06b5901559b5b7e4835fa852cbef0f620ffd0a0030aaf73"):
        "89643cd33e971bdf98244c8ab7060c6e26d973919d5ac4e2d7c2489013688e65",
    ("defusedxml", "0.7.1",
     "a352e7e428770286cc899e2542b6cdaedb2b4953ff269a210103ec58f6198a61"):
        "0c2f49e924f843224c80690cefd02e03d44fcf8e4e21cb3a8af5ba0b4e0990e0",
    ("mmh3", "5.3.1",
     "dbb93d9ce4ce756952329aa4c583c54140f95dabe226f2b6937b17cb1ab4d817"):
        "bf21099c0467d62bec84c722f876b30dee1d1def307e3cd6778ec31636872925",
}


# Exact supplemental LAPACK notices, distinct from wheel metadata and embedded
# notices. Native binary matches: Actions 47316072094 and 47324642943.
# Retain original publisher bytes and do not infer redistribution clearance.
_REVIEWED_NATIVE_SUPPLEMENTAL_NOTICES = {
    ("numpy", "2.3.5",
     "a414504bef8945eae5f2d7cb7be2d4af77c5d1cb5e20b296c2c25b61dff2900c"): {
        "component": "numpy",
        "version": "2.3.5",
        "commit": "b5456c1b41ea88d4e0041778aa8ec09ee2a111a0",
        "source": "https://github.com/OpenMathLib/OpenBLAS/blob/b5456c1b41ea88d4e0041778aa8ec09ee2a111a0/lapack-netlib/LICENSE",
        "file": "numpy-2_3_5-LAPACK-LICENSE.txt",
        "sha256": "978539245c405775bf347b1256c36df4daf8b69a64b099e94b1d53742201621e",
    },
    ("numpy", "2.4.6",
     "1e254a00cdf42b1e4d5b3d68d33af63268d41340d8885df2ab6470f2e1500147"): {
        "component": "numpy",
        "version": "2.4.6",
        "commit": "4956446ca26d365f209bf729123349f19dd820b6",
        "source": "https://github.com/OpenMathLib/OpenBLAS/blob/4956446ca26d365f209bf729123349f19dd820b6/lapack-netlib/LICENSE",
        "file": "numpy-2_4_6-LAPACK-LICENSE.txt",
        "sha256": "978539245c405775bf347b1256c36df4daf8b69a64b099e94b1d53742201621e",
    },
}


def _validate_native_supplemental_notice(identity, notices, *, required=False):
    expected = _REVIEWED_NATIVE_SUPPLEMENTAL_NOTICES.get(identity)
    if identity[0] != "numpy":
        return
    if expected is None:
        if notices or (required and identity[1] in ("2.3.5", "2.4.6")):
            raise ValueError("unreviewed native supplemental notice identity")
    elif (notices or required) and notices != [expected]:
        raise ValueError("native supplemental notice differs from exact reviewed provenance")


def _validate_reviewed_embedded_license(component, metadata, digest, notices, files, missing):
    identity = (component.get("name"), component.get("version"), digest)
    reviewed = _REVIEWED_EMBEDDED_LICENSES.get(identity)
    if reviewed is None:
        raise ValueError("unreviewed embedded license identity")
    expression, expected = reviewed
    legacy = metadata.get_all("License", [])
    expected_legacy = _REVIEWED_EMBEDDED_LEGACY_FIELDS.get(identity)
    if metadata.get_all("License-Expression", []):
        raise ValueError("embedded license source conflicts with wheel declaration")
    if expected_legacy is None:
        if legacy:
            raise ValueError("embedded license source conflicts with wheel declaration")
    elif len(legacy) != 1 or sha256(str(legacy[0]).encode("utf-8")).hexdigest() != expected_legacy:
        raise ValueError("embedded license legacy declaration differs from reviewed source")
    supplemental = _REVIEWED_NATIVE_SUPPLEMENTAL_NOTICES.get(identity)
    if (missing or files is None
            or (notices and (supplemental is None or notices != [supplemental]))):
        raise ValueError("embedded license notice inventory is incomplete or conflicting")
    actual = tuple((row["path"], row["sha256"]) for row in files
                   if row.get("text_candidate") is True and row.get("nonblank") is True)
    if len(actual) != len(files) or actual != expected:
        raise ValueError("embedded license notice differs from exact reviewed inventory")
    if component.get("licenses") != [{"expression": expression}]:
        raise ValueError("SBOM embedded license expression differs from reviewed source")
    digests = [row["content"].lower() for row in component.get("hashes", [])
               if row["alg"] == "SHA-256"]
    if digests != [digest]:
        raise ValueError("SBOM embedded license source is not bound to exact selected digest")


def _validate_wheel_license_declaration(component, metadata, digest, notices=None, files=None, missing=None,
                                        *, require_native_supplemental=False):
    """Check selected-wheel declarations or exact reviewed source notices; not clearance."""
    properties = component.get("properties", [])
    if not isinstance(properties, list) or any(not isinstance(row, dict) for row in properties):
        raise ValueError("invalid SBOM component properties")
    markers = [row for row in properties if row.get("name") == "carr:license-source"]
    name = component.get("name")
    identity = (bundle.canonicalize_name(name) if isinstance(name, str) else name,
                component.get("version"), digest)
    _validate_native_supplemental_notice(identity, notices, required=require_native_supplemental)
    required_source = next((source for records, source in (
        (_REVIEWED_LEGACY_LICENSE_ALIASES, "wheel-metadata:License-reviewed-alias"),
        (_REVIEWED_UPSTREAM_LICENSES, "reviewed-upstream:LICENSE"),
        (_REVIEWED_EMBEDDED_LICENSES, "reviewed-embedded:LICENSE"),
    ) if identity in records), None)
    if required_source is not None and (len(markers) != 1
            or markers[0].get("value") != required_source):
        raise ValueError("SBOM reviewed wheel license source missing or substituted")
    if not markers:
        # Unresolved entries may remain inventory-only. A populated license
        # claim must not bypass exact source validation by dropping its marker.
        if component.get("licenses", []) != []:
            raise ValueError("SBOM license declaration requires an explicit source")
        modern = metadata.get_all("License-Expression", [])
        legacy = metadata.get_all("License", [])
        if modern and legacy:
            raise ValueError("modern wheel License-Expression conflicts with legacy declaration")
        if len(modern) > 1 or len(legacy) > 1:
            raise ValueError("ambiguous wheel license declaration")
        return
    if len(markers) != 1:
        raise ValueError("ambiguous SBOM wheel license source")
    source = markers[0].get("value")
    if source == "reviewed-upstream:LICENSE":
        return _validate_reviewed_upstream_license(component, metadata, digest, notices)
    if source == "reviewed-embedded:LICENSE":
        return _validate_reviewed_embedded_license(component, metadata, digest, notices, files, missing)
    if source == "wheel-metadata:License-Expression":
        field = "License-Expression"
        if metadata.get_all("License", []):
            raise ValueError("modern wheel License-Expression conflicts with legacy declaration")
    elif source in ("wheel-metadata:License", "wheel-metadata:License-reviewed-alias"):
        # Legacy metadata can contain arbitrary prose. Admit only canonical SPDX
        # or a reviewed alias tied to the exact selected wheel; never infer a
        # classifier or substitute for a modern declaration.
        field = "License"
        if metadata.get_all("License-Expression", []):
            raise ValueError("legacy wheel License conflicts with modern declaration")
    else:
        raise ValueError("ambiguous SBOM wheel license source")
    fields = metadata.get_all(field, [])
    if len(fields) != 1:
        raise ValueError(f"missing or ambiguous wheel {field}")
    if source == "wheel-metadata:License-reviewed-alias":
        identity = (component.get("name"), component.get("version"), digest)
        reviewed = _REVIEWED_LEGACY_LICENSE_ALIASES.get(identity)
        if reviewed is None or fields[0] != reviewed[0]:
            raise ValueError("unreviewed legacy wheel license alias")
        expression = reviewed[1]
    else:
        try:
            expression = canonicalize_license_expression(fields[0])
        except InvalidLicenseExpression as exc:
            raise ValueError(f"invalid wheel {field}") from exc
        if expression != fields[0]:
            raise ValueError("SBOM wheel license expression differs from admitted metadata")
    if component.get("licenses") != [{"expression": expression}]:
        raise ValueError("SBOM wheel license expression differs from admitted metadata")
    digests = [row["content"].lower() for row in component.get("hashes", [])
               if row["alg"] == "SHA-256"]
    if digests != [digest]:
        raise ValueError("SBOM wheel license source is not bound to the exact selected digest")


def _license_metadata_text(value, field):
    """Recover exact UTF-8 header text without replacement or MIME reinterpretation."""
    if isinstance(value, Header):
        chunks = decode_header(value)
        if (len(chunks) != 1 or chunks[0][1] != "unknown-8bit"
                or not isinstance(chunks[0][0], bytes)):
            raise ValueError(f"invalid wheel {field} encoding")
        try:
            return chunks[0][0].decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise ValueError(f"invalid wheel {field} encoding") from exc
    if not isinstance(value, str):
        raise ValueError(f"invalid wheel {field} type")
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise ValueError(f"invalid wheel {field} encoding") from exc
    return value


def _report_license_metadata(metadata):
    old_license = metadata.get("License")
    legacy = None if old_license is None else _license_metadata_text(old_license, "License")
    modern = metadata.get("License-Expression")
    modern = None if modern is None else _license_metadata_text(modern, "License-Expression")
    classifiers = [_license_metadata_text(value, "Classifier")
                   for value in metadata.get_all("Classifier", [])]
    return dict(license_expression=modern,
                legacy_license=legacy[:4096] if legacy is not None else None,
                legacy_license_sha256=sha256(legacy.encode("utf-8")).hexdigest() if legacy is not None else None,
                license_classifiers=[value for value in classifiers if value.startswith("License ::")])


def _wheelhouse_entries(wheelhouse, expected_count, *, final=False):
    """Bound directory enumeration by the lock before and after the audit."""
    # CPython 3.11 Path.iterdir may materialize os.listdir first.
    with os.scandir(wheelhouse) as directory:
        entries = [Path(entry.path) for entry in islice(directory, expected_count + 1)]
    if len(entries) != expected_count:
        if final:
            raise ValueError("audit inputs changed during the evidence audit")
        raise ValueError("wheelhouse inventory is incomplete or excessive")
    return sorted(entries)


def _bound_wheel_directory(path):
    """Reject excessive declared ZIP directory size before either full parser."""
    # Use the same CPython end-record reader as ZipFile, including ZIP64 and
    # archive comments. This is a private stdlib API, not a second ZIP parser.
    with path.open("rb") as stream:
        try:
            record = zipfile._EndRecData(stream)
        except zipfile.BadZipFile as exc:
            raise ValueError("invalid wheel central directory") from exc
    if record is None:
        raise ValueError("invalid wheel central directory")
    if not 0 <= record[zipfile._ECD_SIZE] <= MAX_AUDIT_WHEEL_DIRECTORY_BYTES:
        raise ValueError("wheel exceeds central-directory byte budget")
    if not 0 <= record[zipfile._ECD_ENTRIES_TOTAL] <= MAX_AUDIT_WHEEL_MEMBERS:
        raise ValueError("wheel license scan exceeds archive-member budget")


def _preflight_wheelhouse(wheelhouse, pins):
    """Reject wrong inventory before copying any unadmitted wheel bytes."""
    planned, seen = [], set()
    for path in _wheelhouse_entries(wheelhouse, len(pins)):
        bundle.regular(path)
        if path.suffix != ".whl":
            raise ValueError("unexpected wheelhouse entry")
        name, version, _build, tags = bundle.parse_wheel_filename(path.name)
        if name in seen or name not in pins or str(version) != pins[name][0]:
            raise ValueError("wheelhouse identity differs from dependency lock")
        if not tags.intersection(bundle.TAGS):
            raise ValueError(f"wheel does not target {bundle.TARGET}: {path.name}")
        seen.add(name)
        planned.append((path, name, version))
    if seen != set(pins):
        raise ValueError("wheelhouse inventory is incomplete")
    return planned


def _verify_selected_wheel(path, expected_size, expected_digest):
    """Revalidate the selected file without reading beyond its admitted size."""
    if not 0 < expected_size <= MAX_AUDIT_WHEEL_BYTES:
        raise ValueError("wheel exceeds audit byte budget or is empty")
    try:
        with bundle.regular(path).open("rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size != expected_size:
                raise ValueError("wheel bytes changed during the evidence audit")
            remaining = expected_size
            digest = sha256()
            while remaining:
                block = stream.read(min(1024 * 1024, remaining))
                if not block:
                    raise ValueError("wheel bytes changed during the evidence audit")
                digest.update(block)
                remaining -= len(block)
            if stream.read(1) or digest.hexdigest() != expected_digest:
                raise ValueError("wheel bytes changed during the evidence audit")
    except FileNotFoundError as exc:
        raise ValueError("wheel inputs changed during the evidence audit (selected wheel disappeared)") from exc


def audit(lock, sbom, wheelhouse, notices=None):
    lock, sbom, wheelhouse = map(Path, (lock, sbom, wheelhouse))
    lock_raw = _bounded_bytes(lock, 1024 * 1024)
    # Parse precisely the same bytes whose digest is reported; retain the shared parser.
    with tempfile.TemporaryDirectory(prefix="carr-lock-audit-") as directory:
        snapshot = Path(directory) / "runtime.lock"
        if snapshot.write_bytes(lock_raw) != len(lock_raw):
            raise OSError("short lock snapshot write")
        if _bounded_bytes(snapshot, 1024 * 1024) != lock_raw:
            raise OSError("lock snapshot differs from admitted bytes")
        pins = bundle.read_lock(snapshot)
    raw = _bounded_bytes(sbom, 4 * 1024 * 1024)
    bom = bundle.load_runtime_sbom(raw)
    bundle.validate_runtime_sbom(bom, pins)
    selected, inventory, license_details = {}, {}, {}
    for path, name, version in _preflight_wheelhouse(wheelhouse, pins):
        with tempfile.TemporaryDirectory(prefix="carr-wheel-audit-") as directory:
            snapshot = Path(directory) / path.name
            digest, size = _copy_wheel_snapshot(path, snapshot)
            if digest not in pins[name][1]:
                raise ValueError("wheelhouse identity differs from dependency lock")
            # Before either ZipFile constructor allocates the central directory.
            # Keep the actual member-count check in _license_members: a declared
            # count is not proof of the number of parsed entries.
            _bound_wheel_directory(snapshot)
            actual_name, actual_version, metadata = bundle.wheel_metadata(
                snapshot, max_members=MAX_AUDIT_WHEEL_MEMBERS,
                allowed_compression=AUDIT_COMPRESSION)
            if actual_name != name or actual_version != version:
                raise ValueError('wheel metadata differs from admitted identity')
            license_details[name] = (size, *_license_members(snapshot, metadata))
        selected[name] = (path, version, metadata)
        inventory[path.name] = digest
    if set(selected) != set(pins):
        raise ValueError("wheelhouse inventory is incomplete")
    bundle.validate_selected_sbom(bom, selected, inventory)
    extra_notices = {}
    if notices is not None:
        with tempfile.TemporaryDirectory(prefix="carr-notice-audit-") as directory:
            stage = Path(directory)
            approved, _ = bundle.copy_wheel_notices(
                Path(notices),
                {name: str(version) for name, (_, version, _) in selected.items()}, stage)
            # The verified source records, not another read of a mutable
            # temporary manifest, are the authority for evidence.
            for entry in approved:
                extra_notices.setdefault(entry["component"], []).append(entry)
    sbom_components = {bundle.canonicalize_name(item['name']): item for item in bom['components']}
    records = []
    for name, (path, version, metadata) in sorted(selected.items()):
        size, declared, missing, files = license_details[name]
        _validate_wheel_license_declaration(sbom_components[name], metadata, inventory[path.name],
                                            extra_notices.get(name, []), files, missing,
                                            require_native_supplemental=notices is not None)
        row = dict(name=name, version=str(version), wheel=path.name, bytes=size,
                   sha256=inventory[path.name], **_report_license_metadata(metadata),
                   declared_license_files=declared, missing_declared_files=missing,
                   license_members=files, reviewed_supplemental_notices=extra_notices.get(name, []),
                   source_sbom_licenses=sbom_components[name].get('licenses', []))
        row["notice_review_required"] = bool(missing or any(not item["text_candidate"] for item in files)
                                             or not (files or extra_notices.get(name))
                                             or ((name, str(version), inventory[path.name])
                                                 in _REVIEWED_NATIVE_SUPPLEMENTAL_NOTICES
                                                 and not extra_notices.get(name)))
        records.append(row)
    for name, (path, _version, _metadata) in selected.items():
        _verify_selected_wheel(path, license_details[name][0], inventory[path.name])
    if (_bounded_bytes(lock, 1024 * 1024) != lock_raw
            or _bounded_bytes(sbom, 4 * 1024 * 1024) != raw
            or {path.name for path in _wheelhouse_entries(wheelhouse, len(pins), final=True)} != set(inventory)):
        raise ValueError("audit inputs changed during the evidence audit")
    return dict(schema=1, target=bundle.TARGET, lock=lock.name, lock_sha256=sha256(lock_raw).hexdigest(),
                source_sbom=sbom.name, source_sbom_sha256=sha256(raw).hexdigest(),
                redistribution_clearance="NOT_ESTABLISHED", components=records)


def _publish_evidence(output, evidence):
    """Publish a complete strict JSON report without replacing any destination."""
    # Serialize before publication; failure cannot leave a partial receipt.
    raw = (json.dumps(evidence, indent=2, ensure_ascii=False, sort_keys=True,
                      allow_nan=False) + "\n").encode("utf-8")
    with tempfile.TemporaryDirectory(prefix=".carr-evidence-", dir=output.parent) as directory:
        staged = Path(directory) / "report.json"
        with staged.open("xb") as stream:
            if stream.write(raw) != len(raw):
                raise OSError("short evidence report write")
            stream.flush()
            os.fsync(stream.fileno())
        # A successful write/fsync does not prove that the persisted bytes match.
        with staged.open("rb") as stream:
            if stream.read(len(raw) + 1) != raw:
                raise OSError("evidence report differs from approved bytes")
        # Same-filesystem exclusive publication, including a competing writer.
        # Fail closed on filesystems without hard-link support.
        os.link(staged, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lock", required=True, type=Path)
    parser.add_argument("--sbom", required=True, type=Path)
    parser.add_argument("--wheelhouse", required=True, type=Path)
    parser.add_argument("--notices", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    evidence = audit(args.lock, args.sbom, args.wheelhouse, args.notices)
    _publish_evidence(args.output, evidence)
    print("Selected wheel evidence:", len(evidence["components"]),
          "notice review required:", sum(row["notice_review_required"] for row in evidence["components"]))


if __name__ == "__main__":
    main()
