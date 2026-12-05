"""Prepare one ephemeral public base18 portable installation for Hy3 integration.

This helper never publishes binaries. The caller owns every process through one
positively settled family runner and authenticates the complete source375 proof
before this helper receives its exact admitted original. This is not the
private full57 installer, managed maintenance, or a translation quality claim.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from hashlib import sha1, sha256
import importlib.metadata
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
import stat
import sys
import time
import tomllib
import types
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from uuid import uuid4

PRODUCT = "4406cd27de1f3542a93e8ea3d3c23589d66494cb"
TREE = "3f554041da0af82824e59a1a69699e2e9f347fcc"
INPUT_BLOB = "2d01a57ea222cc4a00dcaf12fc56577adb820fa6"
IMAGE_HELPER_BLOB = "8c6d97b1e9e38ce445226f92607a2146c4d05c9a"
SCOPE = "PORTABLE_INSTALLED_BASE18_HY3_ONLY"
MAX_TEXT = 8 * 1024**2
MAX_WHEELHOUSE = 512 * 1024**2
MAX_DEPENDENCY_EXPANDED = 2 * 1024**3
MIN_FREE = 2 * 1024**3
INITIAL_SPACE = (2 * 512 * 1024**2 + 2 * 1024**3
                 + 3 * MAX_WHEELHOUSE + 3 * 64 * 1024**2
                 + MAX_DEPENDENCY_EXPANDED + 256 * 1024**2 + MIN_FREE)
INPUT_NAME = "hymt3_integration_carrier_inputs.json"
TEXT_ORIGINALS = (
    "source-admission.json", "source-before.json", "payload-authority.json", "python-archive.json",
    "zig-archive.json", "zig-extraction.json", "wheelhouse.json",
    "source-wheel-proof.json", "launcher-build.json", "bundle-manifest.json",
    "application-source.json", "python-provenance.json", "install.lock",
    "pyvenv.cfg", "installed-authority.json", "installed-identity.json",
    "source-after.json", "carrier-result.json",
)
DOWNLOAD_HOSTS = frozenset((
    "github.com", "release-assets.githubusercontent.com",
    "objects.githubusercontent.com", "ziglang.org", "www.ziglang.org",
))


def require(value, message):
    if not value:
        raise ValueError(message)


def retain(first, later, label):
    if first is None:
        return later
    if later is not None and later is not first:
        try:
            first.add_note(label + ": " + type(later).__name__ + ": " + str(later)[:2048])
        except BaseException:
            pass
    return first


def git_blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def decode(raw):
    def unique(rows):
        result = {}
        for key, value in rows:
            require(key not in result, "A carrier original has a duplicate JSON key.")
            result[key] = value
        return result
    def invalid(value):
        raise ValueError("Non-finite carrier JSON: " + value)
    return json.loads(raw.decode("utf-8", errors="strict"),
                      object_pairs_hook=unique, parse_constant=invalid)


def encoded(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True,
                       separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def identity(info):
    return (info.st_dev, info.st_ino, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def plain(path, *, directory=False):
    path = Path(path)
    value = path.lstat()
    require(not path.is_symlink()
            and not getattr(value, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
            and (stat.S_ISDIR(value.st_mode) if directory else stat.S_ISREG(value.st_mode)),
            "Carrier inputs and output paths must be ordinary files or directories.")
    return value


def directory(path):
    path = Path(path).absolute()
    plain(path, directory=True)
    require(path == path.resolve(strict=True), "A carrier directory has an unresolved alias.")
    return path


def read(path, maximum=MAX_TEXT):
    """One retained descriptor; a later close cannot replace the first read error."""
    path = Path(path)
    before, stream, primary, raw = plain(path), None, None, None
    require(type(maximum) is int and maximum >= 0 and before.st_size <= maximum,
            "A carrier original exceeds its finite byte bound.")
    try:
        stream = path.open("rb")
        require(identity(os.fstat(stream.fileno())) == identity(before),
                "A carrier original changed before opening.")
        raw = stream.read(maximum + 1)
        require(len(raw) == before.st_size
                and identity(os.fstat(stream.fileno())) == identity(before)
                and identity(plain(path)) == identity(before),
                "A carrier original changed during its complete read.")
    except BaseException as error:
        primary = error
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as error:
                primary = retain(primary, error, "Carrier original reader close")
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return raw


def digest_file(path, maximum, *, check=lambda: None):
    path = Path(path)
    before, stream, primary = plain(path), None, None
    require(0 <= before.st_size <= maximum, "A carrier binary exceeds its fixed finite bound.")
    count, digest = 0, sha256()
    try:
        stream = path.open("rb")
        require(identity(os.fstat(stream.fileno())) == identity(before),
                "A carrier binary changed before opening.")
        while True:
            check()
            block = stream.read(min(1024**2, maximum - count + 1))
            check()
            if not block:
                break
            count += len(block)
            require(count <= maximum, "A carrier binary grew beyond its finite bound.")
            digest.update(block)
        require(count == before.st_size
                and identity(os.fstat(stream.fileno())) == identity(before)
                and identity(plain(path)) == identity(before),
                "A carrier binary changed during complete hashing.")
    except BaseException as error:
        primary = error
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as error:
                primary = retain(primary, error, "Carrier binary reader close")
        try:
            check()
        except BaseException as error:
            primary = retain(primary, error, "Carrier final hashing deadline")
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return dict(path=str(path), bytes=count, sha256=digest.hexdigest(),
                file_identity=list(identity(before)))


def write(path, raw):
    path = Path(path)
    require(type(raw) is bytes and len(raw) <= MAX_TEXT,
            "Only a bounded original text record may be retained.")
    raw.decode("utf-8", errors="strict")
    parent = directory(path.parent)
    parent_id = (plain(parent, directory=True).st_dev, plain(parent, directory=True).st_ino)
    stream, primary, owned = None, None, None
    try:
        stream = path.open("xb")
        require(stream.write(raw) == len(raw), "Incomplete carrier original write.")
        stream.flush()
        os.fsync(stream.fileno())
        owned = identity(os.fstat(stream.fileno()))
    except BaseException as error:
        primary = error
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as error:
                primary = retain(primary, error, "Carrier original writer close")
    try:
        actual = plain(parent, directory=True)
        require((actual.st_dev, actual.st_ino) == parent_id
                and owned is not None and identity(plain(path)) == owned
                and read(path) == raw, "The closed carrier original did not read back exactly.")
    except BaseException as error:
        primary = retain(primary, error, "Carrier original final readback")
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return dict(path=str(path), bytes=len(raw), sha256=sha256(raw).hexdigest())


@contextmanager
def module(path, expected, name):
    """Own one fresh pinned helper name for exactly the calling scope."""
    raw = read(path)
    require(git_blob(raw) == expected, "A fixed first-party carrier helper changed.")
    selected = name + "_" + uuid4().hex
    require(selected not in sys.modules, "A carrier helper name is already owned.")
    value = types.ModuleType(selected)
    value.__file__ = str(Path(path).absolute())
    value.__package__ = ""
    primary = None
    sys.modules[selected] = value
    try:
        exec(compile(raw, value.__file__, "exec"), value.__dict__)
        yield value
    except BaseException as error:
        primary = error
    finally:
        try:
            require(sys.modules.get(selected) is value,
                    "The owned carrier helper registration changed.")
            del sys.modules[selected]
        except BaseException as error:
            primary = retain(primary, error, "Carrier helper registration close")
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)


def inputs(path):
    raw = read(path)
    require(git_blob(raw) == INPUT_BLOB, "The complete fixed carrier input declaration changed.")
    value = decode(raw)
    require(value["schema"] == "hymt3-portable-integration-carrier-inputs/1"
            and value["scope"] == SCOPE
            and value["product"]["commit"] == PRODUCT and value["product"]["tree"] == TREE
            and len(value["payloads"]) == value["expected_payloads"] == 589
            and sum(row["required_runtime"] is True for row in value["payloads"])
                == value["expected_runtime"] == 498
            and value["expected_dependencies"] == 18,
            "The exact public base18 and complete589/498 source declaration are required.")
    names = [row["installed_relative"] for row in value["payloads"]]
    require(names == sorted(set(names)), "The complete carrier payload order or uniqueness changed.")
    return value


def require_source_admission(plan, raw):
    """Fail UNBOUND before a process, package import, credential or download."""
    pin = plan["source_gate"]
    require(pin["status"] == "ROOT_ACCEPTED"
            and type(pin["run_id"]) is int and pin["run_id"] > 0
            and type(pin["run_attempt"]) is int and pin["run_attempt"] == 1
            and all(type(pin[name]) is str and re.fullmatch("[0-9a-f]{40}", pin[name])
                    for name in ("proof_commit", "proof_tree"))
            and type(pin["admission_bytes"]) is int and 0 < pin["admission_bytes"] <= MAX_TEXT
            and type(pin["admission_sha256"]) is str
            and re.fullmatch("[0-9a-f]{64}", pin["admission_sha256"]),
            "The complete current source375 originals are still UNBOUND.")
    require(type(raw) is bytes and len(raw) == pin["admission_bytes"]
            and sha256(raw).hexdigest() == pin["admission_sha256"],
            "The independently reviewed current source admission original changed.")
    value = decode(raw)
    require(value["schema"] == "resonance-current-prebuild-source-admission/1"
            and value["status"] == "PASS" and value["source_commit"] == PRODUCT
            and value["source_tree"] == TREE and value["control_commit"] == pin["control"]
            and value["run_id"] == pin["run_id"] and value["run_attempt"] == 1
            and value["proof_commit"] == pin["proof_commit"]
            and value["source_scope"] == "DECLARED_375_MODULE_COMPOSITION"
            and value["complete_repository_scope"] is False,
            "The exact current source375 proof is required before any carrier build.")
    for platform, count in pin["platform_modules"].items():
        row = value["original_totals"][platform]
        require(row["modules"] == count and type(row["passed"]) is int and row["passed"] > 0
                and row["failed"] == 0 and row["skipped"] == (4 if platform == "linux" else 15),
                "A complete original current platform result is missing.")
    return value


def _source_row(path, row):
    raw = read(path, row["bytes"])
    require(len(raw) == row["bytes"] and git_blob(raw) == row["git_blob"],
            "A current committed source payload changed: " + row.get("source_relative", str(path)))
    return {**row, "sha256": sha256(raw).hexdigest()}


def installed_identity(program, authority, physical_donor):
    """Run only in the actual isolated installed child; never add source packages."""
    require(authority["schema"] == "hymt3-portable-installed-authority/1"
            and authority["scope"] == SCOPE and authority["product_commit"] == PRODUCT
            and authority["product_tree"] == TREE and len(authority["payloads"]) == 589,
            "The current closed installed payload authority is required.")
    program = directory(program)
    logical = program / ".venv/Scripts/python.exe"
    physical = program / "runtime/python.exe"
    require(str(logical) == authority["logical_python"] and str(physical) == authority["physical_python"],
            "The installed interpreter paths differ from the sealed carrier.")
    with module(physical_donor, IMAGE_HELPER_BLOB, "_hy3_carrier_physical_api") as donor:
        donor.require_source_environment(dict(os.environ))
        snapshot = donor.runtime_snapshot()
        require(snapshot["implementation"] == "cpython" and snapshot["platform"] == "win32"
                and snapshot["version"] == [3, 11, 18]
                and snapshot["flags"] == dict(isolated=1, no_user_site=1, utf8_mode=1, dont_write_bytecode=True)
                and Path(snapshot["executable"]) == logical
                and Path(snapshot["base_executable"]) == physical
                and Path(snapshot["prefix"]) == Path(snapshot["exec_prefix"]) == program / ".venv"
                and Path(snapshot["base_prefix"]) == Path(snapshot["base_exec_prefix"]) == program / "runtime",
                "The actual installed logical/physical CPython3.11.18 identity changed.")
        donor.require_no_source_shadow(logical)
        configuration_raw = read(program / ".venv/pyvenv.cfg", 16384)
        require(sha256(configuration_raw).hexdigest() == authority["configuration"]["sha256"]
                and len(configuration_raw) == authority["configuration"]["bytes"],
                "The installed venv configuration changed.")
        fields = donor.parse_source_configuration(configuration_raw, (3, 11, 18))
        require(Path(fields["home"]).resolve(strict=True) == program / "runtime"
                and Path(fields["executable"]).resolve(strict=True) == physical,
                "The installed venv configuration names another base interpreter.")
        entry = dict(mode="WINDOWS_VENV_BASE_PROCESS", physical=dict(path=str(physical)))
        image = donor.current_process_image(dict(windows=os.environ["SystemRoot"]))
        donor.require_process_image(image, entry)
        from carr_library.installed_setup import _running_installation
        from carr_library.installation_lease import application_lease
        actual_program, environment = _running_installation()
        require(actual_program == program and environment == program / ".venv",
                "The application's actual installed-origin guard selected another installation.")
        rows = []
        with application_lease(prefix=environment):
            completion = plain(environment / ".installation-complete")
            require(completion.st_size == 0 and list(identity(completion)) == authority["installation_complete"],
                    "The real final installation-complete witness changed.")
            for name, expected in authority["sealed_text"].items():
                raw = read(program / name)
                require(len(raw) == expected["bytes"] and sha256(raw).hexdigest() == expected["sha256"],
                        "A sealed carrier original changed in the installed child: " + name)
            for name in ("logical_python", "physical_python"):
                expected = authority["interpreters"][name]
                actual = digest_file(authority[name], 8 * 1024**2)
                require(actual == expected, "A retained installed interpreter changed.")
            package = environment / "Lib/site-packages"
            for expected in authority["payloads"]:
                path = package / expected["installed_relative"]
                raw = read(path, expected["bytes"])
                require(len(raw) == expected["bytes"] and git_blob(raw) == expected["git_blob"]
                        and sha256(raw).hexdigest() == expected["sha256"],
                        "An installed payload differs from the exact current source: " + expected["installed_relative"])
                rows.append({**expected, "installed_path": str(path)})
            actual_python = set()
            for name in ("carr_library", "bootstrap"):
                for path in (package / name).rglob("*.py"):
                    plain(path)
                    actual_python.add(path.relative_to(package).as_posix())
            expected_python = {row["installed_relative"] for row in rows if row["required_runtime"]}
            require(actual_python == expected_python and len(actual_python) == 498,
                    "The installed package contains missing or unexpected Python code.")
            require(donor.runtime_snapshot() == snapshot, "The installed interpreter changed during readmission.")
        return dict(schema="hymt3-portable-installed-identity/1",
            status="INSTALLED_PAYLOAD_OBSERVED", scope=SCOPE,
            product_commit=PRODUCT, product_tree=TREE, pid=os.getpid(),
            runtime=snapshot, process_image=image, configuration=fields,
            configuration_original_utf8=configuration_raw.decode("utf-8"),
            payload_files=len(rows), runtime_files=len(actual_python), payloads=rows,
            payload_sha256=sha256(encoded(authority["payloads"])).hexdigest(),
            application_lease="UNCHANGED_PORTABLE_API_NO_MANAGED_LOCK_CLAIM",
            model_inference="NOT_RUN", translation_quality="NOT_ACCEPTED")


def _download_url(value):
    parsed = urllib.parse.urlsplit(value)
    require(parsed.scheme == "https" and parsed.hostname in DOWNLOAD_HOSTS
            and not parsed.username and not parsed.password and not parsed.fragment
            and parsed.port in (None, 443),
            "Only the fixed credential-free HTTPS carrier inputs are permitted.")
    return value


class _Redirects(urllib.request.HTTPRedirectHandler):
    max_redirections = 5
    max_repeats = 2

    def __init__(self, remaining=None):
        self._remaining = remaining

    def redirect_request(self, request, fp, code, message, headers, newurl):
        return urllib.request.Request(_download_url(newurl), headers={
            "Accept-Encoding": "identity", "User-Agent": "Resonance-public-carrier/1"})

    def http_error_302(self, request, source, code, message, headers):
        """Close each intermediate original without reading its unused body.

        The inherited dispatcher drains fp.read() before closing. This owned
        replacement keeps the fixed GET route and one original download window,
        including rejected redirects and intermediate response-close failures.
        """
        first, selected, left = None, None, None
        try:
            require(callable(self._remaining),
                    "A carrier redirect requires the original download deadline.")
            self._remaining()
            require(type(code) is int and code in (301, 302, 303, 307, 308)
                    and request.get_method() == "GET",
                    "Only the fixed carrier GET redirects are admitted.")
            locations = headers.get_all("Location", []) or headers.get_all("URI", [])
            require(type(locations) is list and len(locations) == 1
                    and type(locations[0]) is str and 0 < len(locations[0]) <= 32768
                    and all(33 <= ord(char) <= 126 for char in locations[0]),
                    "A carrier redirect requires one bounded unambiguous target.")
            target = urllib.parse.urljoin(request.full_url, locations[0])
            selected = self.redirect_request(request, source, code, message, headers, target)
            count = getattr(request, "_carrier_redirect_count", 0)
            visits = getattr(request, "redirect_dict", {})
            require(type(count) is int and 0 <= count < self.max_redirections
                    and type(visits) is dict and len(visits) <= self.max_redirections
                    and all(type(name) is str and type(value) is int
                            and 0 < value <= self.max_repeats
                            for name, value in visits.items())
                    and visits.get(target, 0) < self.max_repeats,
                    "The fixed carrier redirect allowance is exhausted.")
            selected._carrier_redirect_count = count + 1
            selected.redirect_dict = {**visits, target: visits.get(target, 0) + 1}
        except BaseException as error:
            first = error
        finally:
            try:
                source.close()
            except BaseException as error:
                first = retain(first, error, "Carrier intermediate redirect close")
            if callable(self._remaining):
                try:
                    left = self._remaining()
                except BaseException as error:
                    first = retain(first, error, "Carrier intermediate redirect deadline")
        if first is not None:
            raise first.with_traceback(first.__traceback__)
        # The previous original is physically closed before another request.
        # Only the exact remaining portion of the same download window is used.
        return self.parent.open(selected, timeout=min(30, left))

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302


def download_input(row, destination, *, seconds=180, opener=None, clock=time.monotonic):
    """Fixed original HTTP bytes; the caller also enforces the same outer180s."""
    destination = Path(destination)
    directory(destination.parent)
    deadline = clock() + seconds
    maximum = row.get("maximum_bytes", row.get("bytes"))
    require(type(maximum) is int and 0 < maximum <= 512 * 1024**2,
            "A fixed archive byte cap is required.")
    def remaining():
        value = deadline - clock()
        if value <= 0:
            raise TimeoutError("Carrier input exceeded its unchanged180-second acquisition allowance.")
        return value
    source, output, first, result = None, None, None, None
    count, checksum = 0, sha256()
    try:
        request = urllib.request.Request(_download_url(row["url"]), headers={
            "Accept-Encoding": "identity", "User-Agent": "Resonance-public-carrier/1"})
        selected = opener or urllib.request.build_opener(
            urllib.request.ProxyHandler({}), _Redirects(remaining))
        source = selected.open(request, timeout=min(30, remaining()))
        remaining()
        require(type(source.status) is int and source.status == 200
                and source.getheader("Content-Encoding", "identity") == "identity"
                and source.getheader("Transfer-Encoding") is None,
                "The fixed carrier archive requires an ordinary identity-encoded response.")
        length = source.getheader("Content-Length")
        require(type(length) is str and re.fullmatch("[0-9]+", length)
                and 0 < int(length) <= maximum
                and ("bytes" not in row or int(length) == row["bytes"]),
                "The fixed archive response has an absent, ambiguous or unexpected byte count.")
        transport = source.fp.raw._sock
        require(callable(getattr(transport, "settimeout", None)),
                "The actual HTTP response has no retained deadline-controlled transport.")
        output = destination.open("xb")
        while True:
            left = remaining()
            # HTTPResponse.read1 closes its socket after exact Content-Length.
            # Its following EOF remains checked without touching that closed socket.
            if not source.isclosed():
                transport.settimeout(min(30, left))
            block = source.read1(min(65536, maximum - count + 1))
            remaining()
            if not block:
                break
            count += len(block)
            require(count <= maximum, "The carrier archive exceeded its unchanged byte allowance.")
            checksum.update(block)
            require(output.write(block) == len(block), "The carrier archive write was incomplete.")
        require(count == int(length) and ("bytes" not in row or count == row["bytes"])
                and checksum.hexdigest() == row["sha256"],
                "The complete fixed carrier archive checksum or length differs.")
        output.flush()
        os.fsync(output.fileno())
        result = dict(bytes=count, sha256=checksum.hexdigest(), url=row["url"])
    except BaseException as error:
        first = error
        if source is None and isinstance(error, urllib.error.HTTPError):
            source = error
    finally:
        for stream, label in ((output, "archive writer"), (source, "HTTP response")):
            if stream is not None:
                try:
                    stream.close()
                except BaseException as error:
                    first = retain(first, error, "Carrier " + label + " close")
        try:
            remaining()
        except BaseException as error:
            first = retain(first, error, "Carrier final acquisition deadline")
    if first is not None:
        raise first.with_traceback(first.__traceback__)
    observed = digest_file(destination, maximum, check=remaining)
    require(observed["bytes"] == result["bytes"] and observed["sha256"] == result["sha256"],
            "The closed carrier archive changed before admission.")
    return {**result, "file_identity": observed["file_identity"]}


def _archive_relative(name):
    require(type(name) is str and name and "\\" not in name and ":" not in name
            and PurePosixPath(name).as_posix() == name and not name.startswith("/")
            and all(part not in ("", ".", "..") and part.rstrip(" .") == part
                    and not PureWindowsPath(part).is_reserved()
                    and not any(ord(c) < 32 or ord(c) == 127 or c in '<>:"|?*' for c in part)
                    for part in name.split("/")),
            "A compiler archive member has an unsafe or aliased path.")
    return name


def extract_zig(archive, output, row, *, check=lambda: None):
    """Authenticate the fixed ZIP, then read every ordinary member through CRC."""
    archive, output = Path(archive), Path(output)
    source = digest_file(archive, row["bytes"], check=check)
    require(source["bytes"] == row["bytes"] and source["sha256"] == row["sha256"],
            "The complete compiler archive differs from its existing fixed pin.")
    require(not output.exists() and not output.is_symlink(), "Use a fresh ephemeral compiler folder.")
    output.mkdir()
    stream, zipped, first, result = None, None, None, None
    try:
        stream = archive.open("rb")
        require(list(identity(os.fstat(stream.fileno()))) == source["file_identity"],
                "The compiler archive changed before CRC inspection.")
        zipped = zipfile.ZipFile(stream)
        infos = zipped.infolist()
        require(0 < len(infos) <= row["maximum_entries"]
                and sum(info.file_size for info in infos) <= row["maximum_expanded_bytes"],
                "The fixed compiler archive exceeds its existing expanded inventory allowance.")
        aliases, inventory, total = set(), [], 0
        for info in infos:
            check()
            name = info.filename[:-1] if info.is_dir() else info.filename
            _archive_relative(name)
            require(info.orig_filename == info.filename and unicodedata.normalize("NFC", name).casefold() not in aliases
                    and name.split("/")[0] == row["top_directory"]
                    and not info.flag_bits & 1
                    and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                    "The fixed compiler archive has an unexpected member.")
            aliases.add(unicodedata.normalize("NFC", name).casefold())
            mode = stat.S_IFMT(info.external_attr >> 16)
            target = output / name
            if info.is_dir():
                require(mode in (0, stat.S_IFDIR) and info.file_size == 0,
                        "A compiler directory entry is not ordinary.")
                target.mkdir(parents=True, exist_ok=True)
                directory(target)
                inventory.append(dict(path=name, kind="directory", bytes=0))
                continue
            require(mode in (0, stat.S_IFREG) and info.file_size >= 0,
                    "A compiler member is not an ordinary file.")
            target.parent.mkdir(parents=True, exist_ok=True)
            directory(target.parent)
            member, writer, failure = None, None, None
            count, checksum = 0, sha256()
            try:
                member = zipped.open(info)
                writer = target.open("xb")
                while True:
                    check()
                    block = member.read(min(1024**2, info.file_size - count + 1))
                    check()
                    if not block:
                        break
                    count += len(block)
                    require(count <= info.file_size and total + count <= row["maximum_expanded_bytes"],
                            "A compiler member exceeded its original ZIP declaration.")
                    checksum.update(block)
                    require(writer.write(block) == len(block), "Incomplete compiler member write.")
                require(count == info.file_size, "A complete compiler member is missing bytes.")
                writer.flush()
                os.fsync(writer.fileno())
            except BaseException as error:
                failure = error
            finally:
                for value in (writer, member):
                    if value is not None:
                        try:
                            value.close()
                        except BaseException as error:
                            failure = retain(failure, error, "Compiler member close")
                try:
                    check()
                except BaseException as error:
                    failure = retain(failure, error, "Compiler member final deadline")
            if failure is not None:
                raise failure.with_traceback(failure.__traceback__)
            total += count
            inventory.append(dict(path=name, kind="file", bytes=count, sha256=checksum.hexdigest()))
        require(list(identity(os.fstat(stream.fileno()))) == source["file_identity"]
                and list(identity(plain(archive))) == source["file_identity"],
                "The original compiler ZIP changed during extraction.")
        compiler = output / row["top_directory"] / "zig.exe"
        plain(compiler)
        require([p for p in output.rglob("zig.exe")] == [compiler],
                "The fixed archive must expose exactly its original compiler executable.")
        result = dict(archive=source, members=len(inventory), expanded_bytes=total,
            inventory_sha256=sha256(encoded(inventory)).hexdigest(), compiler=str(compiler))
    except BaseException as error:
        first = error
    finally:
        for value in (zipped, stream):
            if value is not None:
                try:
                    value.close()
                except BaseException as error:
                    first = retain(first, error, "Compiler archive close")
        try:
            check()
        except BaseException as error:
            first = retain(first, error, "Compiler extraction final deadline")
    if first is not None:
        raise first.with_traceback(first.__traceback__)
    after = digest_file(archive, row["bytes"], check=check)
    require(after == source, "The original fixed compiler ZIP changed after all member CRC checks.")
    return result


def _space(path, required):
    actual = shutil.disk_usage(path).free
    require(type(required) is int and required > 0 and actual >= required,
            "The disposable carrier workspace lacks its explicit remaining disk allowance.")
    return dict(path=str(path), free_bytes=actual, required_bytes=required)


def _worker(mode, *, plan, product, work, physical_donor=None, authority=None):
    if mode in ("python", "zig"):
        row = plan["python_archive"] if mode == "python" else plan["zig_archive"]
        result = download_input(row, work / "cache" / (mode + (".tar.gz" if mode == "python" else ".zip")))
    elif mode == "extract-zig":
        result = extract_zig(work / "cache/zig.zip", work / "zig", plan["zig_archive"])
    elif mode == "verify-wheel":
        wheels = list((work / "application").glob("*.whl"))
        require(len(wheels) == 1, "Exactly one first-party wheel is required.")
        with module(product / "packaging/source_wheel.py",
                    "8e74ae23a7f299824dcee67c326580738be98651",
                    "_hy3_carrier_wheel_verifier") as verifier:
            result = verifier.verify_application_wheel(wheels[0], product.parent, PRODUCT)
    elif mode == "installed-identity":
        result = installed_identity(work / "program", authority, physical_donor)
    else:
        raise ValueError("Unknown fixed carrier worker.")
    print(encoded(result).decode("ascii"), end="", flush=True)
    return result


def process_json(record, maximum=MAX_TEXT):
    require(type(record) is dict and type(record.get("returncode")) is int and record["returncode"] == 0
            and record.get("owned_family_settled") is True
            and type(record.get("owned_pid")) is int and record["owned_pid"] > 0,
            "An actual successful positively settled process record is required.")
    row = record["stdout"]
    raw = read(row["path"], maximum)
    require(len(raw) == row["bytes"] and sha256(raw).hexdigest() == row["sha256"],
            "A closed original command output changed before consumption.")
    return decode(raw)


def _source_identity(product, run, environment, phase):
    git = shutil.which("git")
    require(git is not None and Path(git).is_absolute(), "The existing absolute Git executable is required.")
    record = run("carrier-source-" + phase, [git, "--no-replace-objects", "-C", str(product.parent),
        "rev-parse", "HEAD", "HEAD^{tree}", "HEAD:carr-library/src", "HEAD:carr-library/bootstrap",
        "HEAD:carr-library/scripts/ci_check.py"], cwd=product, environment=environment, timeout=30)
    raw = read(record["stdout"]["path"], 4096)
    require(len(raw) == record["stdout"]["bytes"] and sha256(raw).hexdigest() == record["stdout"]["sha256"],
            "The closed source identity original changed.")
    actual = raw.decode("ascii").splitlines()
    run("carrier-source-" + phase + "-unchanged",
        [git, "--no-replace-objects", "-C", str(product.parent), "diff", "--exit-code", "--quiet", "HEAD", "--"],
        cwd=product, environment=environment, timeout=30)
    return dict(zip(("commit", "tree", "source_tree", "bootstrap_tree", "ci_check_blob"), actual)), actual


def source_payloads(product, plan, run, environment):
    git = shutil.which("git")
    record = run("carrier-source-inventory", [git, "--no-replace-objects", "-C", str(product.parent),
        "ls-tree", "-rz", "--full-tree", PRODUCT, "--", "carr-library"],
        cwd=product, environment=environment, timeout=30)
    raw = read(record["stdout"]["path"], 4 * 1024**2)
    require(len(raw) == record["stdout"]["bytes"] and sha256(raw).hexdigest() == record["stdout"]["sha256"],
            "The original committed source-tree inventory changed.")
    entries = {}
    for value in raw.split(b"\0"):
        if not value:
            continue
        header, path = value.split(b"\t", 1)
        name = path.decode("utf-8", errors="strict")
        require(name not in entries, "A committed source path was duplicated.")
        entries[name] = tuple(header.decode("ascii").split())
    for row in plan["fixed_source_files"]:
        require(entries.get(row["path"]) == ("100644", "blob", row["git_blob"]),
                "A fixed current public build helper is not the exact regular committed file.")
        _source_row(product.parent / row["path"], row)
    with module(product / "packaging/source_wheel.py",
                "8e74ae23a7f299824dcee67c326580738be98651",
                "_hy3_carrier_inventory") as verifier:
        project = tomllib.loads(read(product / "pyproject.toml").decode("utf-8"))
        admitted, required = verifier._inventory(project, entries)
        expected = {row["installed_relative"]: row["source_relative"] for row in plan["payloads"]}
        require(admitted == expected
                and required == {row["installed_relative"] for row in plan["payloads"] if row["required_runtime"]},
                "The actual fixed setuptools recipe differs from the complete589/498 payload inventory.")
        result = []
        for row in plan["payloads"]:
            require(entries.get(row["source_relative"]) == ("100644", "blob", row["git_blob"]),
                    "A complete wheel payload is not its exact regular committed source.")
            result.append(_source_row(product.parent / row["source_relative"], row))
        return result


def wheelhouse_inventory(product, work, plan):
    with module(product / "packaging/build_windows_bundle.py",
                "f2fc3c26becc988e26aa70889597f3f6ba851796",
                "_hy3_carrier_bundle_profile") as builder:
        pins = builder.read_lock(product / "packaging/windows-cp311.lock")
        bom = builder.load_runtime_sbom(read(product / "packaging/windows-sbom.cdx.json"))
        builder.validate_runtime_sbom(bom, pins)
        require(len(pins) == 18, "The unchanged public base18 profile is required.")
        paths = sorted((work / "wheelhouse").iterdir())
        require(len(paths) == 18 and sum(plain(path).st_size for path in paths) <= MAX_WHEELHOUSE,
                "The complete fixed public wheelhouse exceeds its selected file/byte inventory.")
        selected, expanded, result = set(), 0, []
        for path in paths:
            require(path.suffix == ".whl", "The base18 input directory must contain only its exact wheels.")
            digest = digest_file(path, MAX_WHEELHOUSE)
            name, version, metadata = builder.wheel_metadata(path)
            require(name in pins and name not in selected
                    and str(version) == pins[name][0] and digest["sha256"] in pins[name][1],
                    "A wheel differs from the actual complete public base18 hash lock.")
            selected.add(name)
            archive, failure = None, None
            try:
                archive = zipfile.ZipFile(path)
                infos = archive.infolist()
                require(len(infos) <= 50000, "A dependency wheel exceeds its finite member allowance.")
                expanded += sum(info.file_size for info in infos)
                require(expanded <= MAX_DEPENDENCY_EXPANDED,
                        "The complete public base18 installed expansion exceeds its finite allowance.")
            except BaseException as error:
                failure = error
            finally:
                if archive is not None:
                    try:
                        archive.close()
                    except BaseException as error:
                        failure = retain(failure, error, "Dependency wheel metadata close")
            if failure is not None:
                raise failure.with_traceback(failure.__traceback__)
            result.append(dict(name=name, version=str(version), filename=path.name,
                               bytes=digest["bytes"], sha256=digest["sha256"]))
        require(selected == set(pins), "The fixed public base18 wheelhouse is incomplete.")
        return dict(profile="PUBLIC_BASE18", dependency_count=18, wheels=result,
            bytes=sum(row["bytes"] for row in result), expanded_bytes=expanded,
            sbom_sha256=sha256(read(product / "packaging/windows-sbom.cdx.json")).hexdigest())


def _environment(work, given):
    allowed = {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP",
               "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "SYSTEMDRIVE"}
    result = {key: value for key, value in given.items() if key.upper() in allowed}
    result.update(PIP_CONFIG_FILE=os.devnull, PIP_DISABLE_PIP_VERSION_CHECK="1",
        GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_OPTIONAL_LOCKS="0",
        GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="",
        LOCALAPPDATA=str(work / "profile/local"), APPDATA=str(work / "profile/roaming"),
        ZIG_GLOBAL_CACHE_DIR=str(work / "zig-cache"))
    require("SystemRoot" in result or "SYSTEMROOT" in result, "The exact Windows system directory is required.")
    return result


def prepare(product, work, evidence, *, call, source_admission, physical_donor,
            input_path=None, environment=None, check=lambda: None):
    """Return a genuine portable installed carrier plus only allowlisted text.

    call(label, argv, *, cwd, environment, timeout) must retain real originals,
    defer cleanup interruption until positive whole-family settlement and return
    the fixed process schema. The one caller owns the overall14400s allowance;
    every stage receives at most its existing finite per-command budget.
    """
    input_path = Path(input_path or Path(__file__).with_name(INPUT_NAME)).absolute()
    plan = inputs(input_path)
    admitted = require_source_admission(plan, source_admission)
    check()
    require(sys.platform == "win32" and sys.version_info[:2] == (3, 11)
            and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode == 1,
            "Use the declared isolated Windows control interpreter.")
    product, evidence = directory(product), directory(evidence)
    work = Path(work).absolute()
    runner = directory(os.environ["RUNNER_TEMP"])
    require(work.is_relative_to(runner) and not work.exists() and not work.is_symlink()
            and not work.is_relative_to(product) and not product.is_relative_to(work)
            and not evidence.is_relative_to(work) and not work.is_relative_to(evidence)
            and not any(evidence.iterdir()),
            "Use separate new ephemeral binary and empty text-evidence directories.")
    require(all(importlib.metadata.version(name) == version for name, version in plan["build_tools"].items()),
            "The existing exact first-party wheel build tools changed.")
    require(git_blob(read(physical_donor)) == IMAGE_HELPER_BLOB,
            "The reviewed physical interpreter API donor changed.")
    commands, saved, stage, primary, result = [], {}, "source-admission", None, None
    failed_stage, owner_settled = None, True
    environment = _environment(work, os.environ if environment is None else environment)
    def save(name, value, *, raw=False):
        require(name in TEXT_ORIGINALS, "Only a fixed carrier text original may be retained.")
        selected = value if raw else encoded(value)
        saved[name] = write(evidence / name, selected)
        return saved[name]
    def run(label, command, *, cwd, environment, timeout):
        nonlocal stage, owner_settled
        stage = label
        check()
        owner_settled = False
        record = call(label, [str(x) for x in command], cwd=cwd, environment=environment, timeout=timeout)
        commands.append(record)
        owner_settled = type(record) is dict and record.get("owned_family_settled") is True
        require(type(record) is dict and type(record.get("returncode")) is int and record["returncode"] == 0
                and record.get("owned_family_settled") is True
                and type(record.get("owned_pid")) is int and record["owned_pid"] > 0,
                "No carrier step may continue before actual successful whole-family settlement.")
        check()
        return record
    try:
        _space(runner, INITIAL_SPACE)
        work.mkdir()
        for name in ("cache", "application", "wheelhouse", "profile/local", "profile/roaming"):
            (work / name).mkdir(parents=True)
        # This exact admitted text is inherited by each bounded worker; no new
        # receipt is synthesized from a success-looking workflow conclusion.
        admission_file = work / "source-admission.json"
        write(admission_file, source_admission)
        save("source-admission.json", source_admission, raw=True)
        original, values = _source_identity(product, run, environment, "before")
        require(len(values) == 5 and original == plan["product"], "The complete current product source identity changed.")
        save("source-before.json", original)
        payloads = source_payloads(product, plan, run, environment)
        save("payload-authority.json", dict(schema="hymt3-carrier-source-payloads/1",
            product=plan["product"], payloads=payloads, payload_files=589, runtime_files=498))
        def worker(mode, *, timeout, executable=None, extra_environment=None, extra=()):
            selected = dict(environment)
            if extra_environment:
                selected.update(extra_environment)
            argv = [executable or sys.executable, "-I", "-B", "-X", "utf8", Path(__file__).absolute(),
                "--worker", mode, "--inputs", input_path, "--source-admission", admission_file,
                "--product", product, "--work", work, *extra]
            record = run("carrier-" + mode, argv, cwd=product, environment=selected, timeout=timeout)
            return process_json(record), record
        python_record, _ = worker("python", timeout=180)
        save("python-archive.json", python_record)
        zig_record, _ = worker("zig", timeout=180)
        save("zig-archive.json", zig_record)
        compiler, _ = worker("extract-zig", timeout=300)
        save("zig-extraction.json", compiler)
        run("carrier-base18-wheels", [sys.executable, "-I", "-B", "-X", "utf8", "-m", "pip",
            "--isolated", "--disable-pip-version-check", "download", "--index-url", "https://pypi.org/simple",
            "--only-binary=:all:", "--no-deps", "--require-hashes",
            "-r", product / "packaging/windows-cp311.lock", "--dest", work / "wheelhouse"],
            cwd=product, environment=environment, timeout=900)
        wheelhouse = wheelhouse_inventory(product, work, plan)
        save("wheelhouse.json", wheelhouse)
        _space(work, MIN_FREE + 2 * (512 * 1024**2 + wheelhouse["bytes"] + 64 * 1024**2)
               + wheelhouse["expanded_bytes"] + 256 * 1024**2)
        run("carrier-build-wheel", [sys.executable, "-I", "-B", "-X", "utf8", "-m", "pip",
            "--isolated", "--disable-pip-version-check", "wheel", "--no-deps", "--no-build-isolation",
            "--no-index", "--wheel-dir", work / "application", product],
            cwd=product, environment=environment, timeout=180)
        wheel_proof, _ = worker("verify-wheel", timeout=180)
        require(wheel_proof["source_commit"] == PRODUCT and wheel_proof["source_tree"] == TREE
                and wheel_proof["payload_files"] == 589 and wheel_proof["required_runtime_files"] == 498,
                "The actual first-party wheel is not the complete source-bound current payload.")
        save("source-wheel-proof.json", wheel_proof)
        entry = ("import runpy,sys; sys.path.insert(0,sys.argv[1]); "
                 "sys.argv=sys.argv[2:]; runpy.run_path(sys.argv[0],run_name='__main__')")
        launch_script = product / "packaging/native-launcher/build_launcher.py"
        run("carrier-build-launcher", [sys.executable, "-I", "-B", "-X", "utf8", "-c", entry,
            launch_script.parent, launch_script, "--zig", compiler["compiler"],
            "--toolchain-archive", work / "cache/zig.zip", "--output-dir", work / "launcher"],
            cwd=product, environment=environment, timeout=660)
        save("launcher-build.json", read(work / "launcher/build-evidence.json"), raw=True)
        wheels = list((work / "application").glob("*.whl"))
        require(len(wheels) == 1, "The source-bound application wheel inventory changed.")
        _space(work, MIN_FREE + 2 * (512 * 1024**2 + wheelhouse["bytes"] + 64 * 1024**2)
               + wheelhouse["expanded_bytes"])
        run("carrier-seal-bundle", [sys.executable, "-I", "-B", "-X", "utf8",
            product / "packaging/build_windows_bundle.py", "--wheel", wheels[0],
            "--wheelhouse", work / "wheelhouse", "--lock", product / "packaging/windows-cp311.lock",
            "--sbom", product / "packaging/windows-sbom.cdx.json",
            "--python-archive", work / "cache/python.tar.gz", "--launcher-dir", work / "launcher",
            "--source-commit", PRODUCT, "--output", work / "program"],
            cwd=product, environment=environment, timeout=900)
        program = directory(work / "program")
        sealed = {}
        for name in ("bundle-manifest.json", "application-source.json", "python-provenance.json", "install.lock"):
            raw = read(program / name)
            save(name, raw, raw=True)
            sealed[name] = dict(bytes=len(raw), sha256=sha256(raw).hexdigest())
        manifest, app_source = decode(read(program / "bundle-manifest.json")), decode(read(program / "application-source.json"))
        require(app_source == wheel_proof and manifest["source_commit"] == PRODUCT
                and manifest["source_tree"] == TREE and manifest["bundled_python"] is True
                and manifest["bundled_launcher"] is True
                and all(manifest.get(name, False) is False
                        for name in ("bundled_model", "bundled_ocr", "bundled_audio_runtime", "bundled_native_runtime")),
                "The sealed portable base18 scope or source-wheel authority changed.")
        _space(work, MIN_FREE + wheelhouse["expanded_bytes"] + 512 * 1024**2)
        physical = program / "runtime/python.exe"
        run("carrier-offline-install", [physical, "-I", "-B", "-X", "utf8", program / "install_windows.py"],
            cwd=program, environment=environment, timeout=1200)
        logical = program / ".venv/Scripts/python.exe"
        configuration = read(program / ".venv/pyvenv.cfg", 16384)
        save("pyvenv.cfg", configuration, raw=True)
        completion = plain(program / ".venv/.installation-complete")
        require(completion.st_size == 0, "The actual final installation-complete witness is absent or invalid.")
        authority = dict(schema="hymt3-portable-installed-authority/1", scope=SCOPE,
            product_commit=PRODUCT, product_tree=TREE, source_admission_sha256=sha256(source_admission).hexdigest(),
            logical_python=str(logical), physical_python=str(physical),
            interpreters=dict(logical_python=digest_file(logical, 8 * 1024**2, check=check),
                              physical_python=digest_file(physical, 8 * 1024**2, check=check)),
            configuration=dict(bytes=len(configuration), sha256=sha256(configuration).hexdigest()),
            installation_complete=list(identity(completion)), sealed_text=sealed, payloads=payloads,
            wheel_proof=wheel_proof, dependency_count=18)
        authority_path = work / "installed-authority.json"
        write(authority_path, encoded(authority))
        save("installed-authority.json", authority)
        actual, identity_process = worker("installed-identity", timeout=180, executable=physical,
            extra_environment={"__PYVENV_LAUNCHER__": str(logical)},
            extra=("--physical-donor", physical_donor, "--authority", authority_path))
        require(actual["status"] == "INSTALLED_PAYLOAD_OBSERVED"
                and actual["pid"] == identity_process["owned_pid"]
                and actual["scope"] == SCOPE and actual["product_commit"] == PRODUCT
                and actual["payload_files"] == 589 and actual["runtime_files"] == 498
                and actual["payload_sha256"] == sha256(encoded(payloads)).hexdigest(),
                "The actual installed child identity is not the positively owned current installed process.")
        save("installed-identity.json", actual)
        _space(work, MIN_FREE)
        result = dict(schema="hymt3-portable-carrier-result/1", status="INSTALLED_BASE18_CARRIER_OBSERVED",
            scope=SCOPE, product=plan["product"], program_root=str(program),
            logical_python=str(logical), physical_python=str(physical), authority=authority,
            source_admission=admitted, installed_identity=actual,
            private_full57_acceptance="NOT_RUN", managed_installation_acceptance="NOT_RUN",
            translation_inference="NOT_RUN", translation_quality="NOT_ACCEPTED",
            binaries="EPHEMERAL_ONLY", text_originals=saved)
    except BaseException as error:
        primary, failed_stage = error, stage
    finally:
        try:
            if owner_settled:
                original, values = _source_identity(product, run, environment, "after")
                require(len(values) == 5 and original == plan["product"], "The current source changed during carrier work.")
                save("source-after.json", original)
            else:
                save("source-after.json", dict(status="NOT_OBSERVED_AFTER_OWNER_FAILURE",
                    source_identity_claim=False, new_child_started=False))
        except BaseException as error:
            primary = retain(primary, error, "Carrier final current source readmission")
        try:
            check()
        except BaseException as error:
            primary = retain(primary, error, "Carrier final total deadline")
        record = dict(schema="hymt3-portable-carrier-outcome/1",
            status="PASS" if primary is None else "FAIL", scope=SCOPE, product=plan["product"],
            last_stage=stage, first_failure_stage=failed_stage, owned_processes_settled=owner_settled,
            commands=commands, text_originals=dict(saved),
            binaries="EPHEMERAL_ONLY", inference="NOT_RUN", quality="NOT_ACCEPTED",
            error=None if primary is None else dict(type=type(primary).__name__, message=str(primary),
                                                   notes=list(getattr(primary, "__notes__", ()))))
        try:
            save("carrier-result.json", record)
        except BaseException as error:
            primary = retain(primary, error, "Carrier final original outcome retention")
        try:
            check()
        except BaseException as error:
            primary = retain(primary, error, "Carrier post-retention total deadline")
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", choices=("python", "zig", "extract-zig", "verify-wheel", "installed-identity"), required=True)
    for name in ("inputs", "source-admission", "product", "work"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--physical-donor", type=Path)
    parser.add_argument("--authority", type=Path)
    args = parser.parse_args()
    plan = inputs(args.inputs)
    require_source_admission(plan, read(args.source_admission))
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode == 1,
            "Every fixed carrier worker retains isolated no-bytecode UTF8 entry.")
    return _worker(args.worker, plan=plan, product=directory(args.product), work=directory(args.work),
                   physical_donor=args.physical_donor,
                   authority=None if args.authority is None else decode(read(args.authority)))


if __name__ == "__main__":
    main()
