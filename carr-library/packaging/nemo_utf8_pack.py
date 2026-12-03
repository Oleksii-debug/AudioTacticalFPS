"""Prepare one UTF-8 NeMo executable through an owned, bounded helper process.

The caller must first admit the unchanged public archive and every original
asset. This module does not run the NeMo executable, a model, or an installer.
The only native commands inspect Authenticode through Windows PowerShell.

A resource-update handle with uncertain lifetime belongs to the helper process.
Its private files remain owned until that entire process family is quiescent.
Only two equal, independently verified copies may produce a published result.
"""
from __future__ import annotations

import base64
from contextlib import contextmanager
import ctypes
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
sys.path.insert(0, str(PROJECT / "src"))

from carr_library.audio import capture_process
from carr_library.audio.capture_types import AudioBudget, AudioCleanupPending
from carr_library.file_publication import publish_file_no_replace

UTILITY_PATH = PROJECT / "scripts/nemo_utf8_manifest.py"
_SPEC = importlib.util.spec_from_file_location("resonance_nemo_utf8_manifest", UTILITY_PATH)
utility = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(utility)

MAX_RECORD = 4 * 1024**2
MAX_LOG = 128 * 1024
MAX_SYSTEM_EXE = 16 * 1024**2
WORKER_TIMEOUT = 180
SIGNATURE_TIMEOUT = 30
COPY_NAMES = ("copy-a.exe", "copy-b.exe")
REQUEST_NAME = "request.json"
RECEIPT_NAME = "receipt.json"
OBSERVER = "NATIVE_SYSTEM_POWERSHELL_AUTHENTICODE"


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _windows_required():
    _require(os.name == "nt", "UTF-8 NeMo preparation requires Windows.")


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _json_bytes(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, allow_nan=False,
                       separators=(",", ":")) + "\n").encode("utf-8")


def _unique(pairs):
    value = {}
    for key, item in pairs:
        _require(key not in value, "Duplicate preparation receipt field.")
        value[key] = item
    return value


def _invalid_constant(value):
    raise ValueError("Non-finite preparation receipt number.")


def _decode(raw):
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique,
                      parse_constant=_invalid_constant)


def _read(path, maximum):
    path, before = utility._plain(path)
    _require(0 < before.st_size <= maximum, "Preparation file exceeds its byte bound.")
    reader, primary, raw = utility._open_reader(path), None, None
    try:
        _require(utility._stamp(os.fstat(reader.fileno())) == utility._stamp(before),
                 "Preparation file identity changed before reading.")
        raw = reader.read(maximum + 1)
        _require(len(raw) == before.st_size
                 and utility._stamp(os.fstat(reader.fileno())) == utility._stamp(before)
                 and utility._stamp(path.lstat()) == utility._stamp(before),
                 "Preparation file changed during reading.")
    except BaseException as error:
        primary = error
    finally:
        try:
            reader.close()
        except BaseException as error:
            primary = utility._retain(primary, error)
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return raw


def _record(raw):
    return dict(bytes=len(raw), sha256=_sha(raw))


def _write_json(path, value):
    raw = _json_bytes(value)
    _require(len(raw) <= MAX_RECORD, "Preparation receipt exceeds its byte bound.")
    stream, primary = Path(path).open("xb"), None
    try:
        _require(stream.write(raw) == len(raw), "Preparation receipt was only partly written.")
        stream.flush()
        os.fsync(stream.fileno())
    except BaseException as error:
        primary = error
    finally:
        try:
            stream.close()
        except BaseException as error:
            primary = utility._retain(primary, error)
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)


@contextmanager
def _private_stage(parent):
    """Attempt owned staging cleanup without replacing the first failure."""
    owner = TemporaryDirectory(prefix="res07-nemo-utf8-", dir=parent)
    primary = None
    try:
        yield Path(owner.name)
    except BaseException as error:
        primary = error
    finally:
        # The caller cannot leave this scope while its native family remains
        # unsettled: _owned_call retains it until confirmed quiescence.
        try:
            owner.cleanup()
        except BaseException as error:
            primary = utility._retain(primary, error)
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)


def _owned_call(command, **kwargs):
    """Keep all surrounding scopes until the existing owner confirms shutdown."""
    try:
        return capture_process.run_process(command, owned_tree=True, **kwargs)
    except AudioCleanupPending as primary:
        # wait_for_cleanup defers its own interrupts until actual settlement.
        # If another cleanup operation reports an error, retain the same owner
        # and stage; no failure is permission to delete an uncertain target.
        while True:
            try:
                if primary.cleanup_owner.quiescent_event.is_set():
                    break
                capture_process.wait_for_cleanup(primary)
            except BaseException as later:
                if len(getattr(primary, "__notes__", ())) < 16:
                    utility._retain(primary, later)
                try:
                    primary.cleanup_owner.quiescent_event.wait(.25)
                except BaseException as interruption:
                    if len(getattr(primary, "__notes__", ())) < 16:
                        utility._retain(primary, interruption)
        raise


def _require_success(result, label):
    _require(type(result.returncode) is int, "The owned helper returned an invalid exit status.")
    if result.returncode == 0:
        return
    error = RuntimeError(label + " failed (exit " + str(result.returncode) + ").")
    for name in ("stdout", "stderr"):
        raw = getattr(result, name, b"")
        if type(raw) is bytes and raw:
            # The shared process owner already enforces this cap, including a
            # fast child which exits between polls. Keep the original failure.
            error.add_note(name + ": " + raw[:MAX_LOG].decode("utf-8", "replace"))
    raise error


def _system_powershell():
    """Only this fixed OS component may have normal Windows component links."""
    _windows_required()
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    operation = kernel.GetSystemDirectoryW
    operation.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32]
    operation.restype = ctypes.c_uint32
    buffer = ctypes.create_unicode_buffer(32768)
    count = operation(buffer, len(buffer))
    _require(0 < count < len(buffer), "Cannot identify the native system directory.")
    directory, _ = utility._plain(Path(buffer.value), directory=True)
    executable = directory / "WindowsPowerShell/v1.0/powershell.exe"
    utility._plain(executable.parent, directory=True)
    before = executable.lstat()
    _require(executable.resolve(strict=True) == executable
             and stat.S_ISREG(before.st_mode) and before.st_nlink >= 1
             and not getattr(before, "st_file_attributes", 0) & 0x400
             and 0 < before.st_size <= MAX_SYSTEM_EXE,
             "The fixed native system PowerShell is not an ordinary bounded file.")
    return executable, before


_SIGNATURE_SCRIPT = (
    "$ErrorActionPreference='Stop';"
    "[Console]::OutputEncoding=New-Object System.Text.UTF8Encoding($false);"
    "$module=Join-Path $PSHOME 'Modules\\Microsoft.PowerShell.Security\\Microsoft.PowerShell.Security.psd1';"
    "Import-Module -Name $module -ErrorAction Stop;"
    "$commands=@(Get-Command -Name Get-AuthenticodeSignature "
    "-Module Microsoft.PowerShell.Security -CommandType Cmdlet -ErrorAction Stop);"
    "if($commands.Count -ne 1){throw 'Require the exact Security signature cmdlet'};"
    "$command=$commands[0];$signature=& $command -LiteralPath $env:RESONANCE_NEMO_SIGNATURE_INPUT;"
    "@{path=$env:RESONANCE_NEMO_SIGNATURE_INPUT;status=[string]$signature.Status;"
    "signer_present=($null -ne $signature.SignerCertificate);"
    "timestamp_present=($null -ne $signature.TimeStamperCertificate);"
    "signature_type=[string]$signature.SignatureType}|ConvertTo-Json -Compress"
)


def _signature_status(value, path):
    _require(type(value) is dict and set(value) == {
        "path", "status", "signer_present", "timestamp_present", "signature_type"},
        "Incomplete native Authenticode observation.")
    _require(value["path"] == str(path) and value["status"] == "NotSigned"
             and value["signer_present"] is False and value["timestamp_present"] is False
             and type(value["signature_type"]) is str and len(value["signature_type"]) <= 64,
             "Each original and derived executable must independently be NotSigned.")
    return value


def _locked_bytes(path, stream, before, maximum):
    utility._plain(path.parent, directory=True)
    current, opened = path.lstat(), os.fstat(stream.fileno())
    _require(utility._stamp(current) == utility._stamp(opened) == utility._stamp(before)
             and current.st_nlink == opened.st_nlink == before.st_nlink
             and stat.S_ISREG(current.st_mode)
             and not getattr(current, "st_file_attributes", 0) & 0x400,
             "A retained signature input changed identity.")
    stream.seek(0)
    raw = stream.read(maximum + 1)
    _require(0 < len(raw) == before.st_size <= maximum
             and utility._stamp(os.fstat(stream.fileno())) == utility._stamp(before)
             and utility._stamp(path.lstat()) == utility._stamp(before),
             "A retained signature input changed bytes.")
    return raw


def _locked_record(path, stream, before, maximum):
    return _record(_locked_bytes(path, stream, before, maximum))


def _native_signature(path):
    """Retain exact inputs during independent native inspection; never load a PE."""
    path, payload_before = utility._plain(path)
    payload_stream = utility._open_reader(path)
    system_stream, primary, observed, observer, payload = None, None, None, None, None
    executable, system_before = None, None
    try:
        payload = _locked_record(path, payload_stream, payload_before, utility.MAX_PE_BYTES)
        executable, system_before = _system_powershell()
        system_stream = utility._open_reader(executable)
        observer = _locked_record(executable, system_stream, system_before, MAX_SYSTEM_EXE)
        environment = {key: value for key, value in os.environ.items()
                       if key.casefold() != "psmodulepath"}
        environment["RESONANCE_NEMO_SIGNATURE_INPUT"] = str(path)
        result = _owned_call(
            [str(executable), "-NoLogo", "-NoProfile", "-NonInteractive",
             "-Command", _SIGNATURE_SCRIPT],
            budget=AudioBudget(timeout=SIGNATURE_TIMEOUT, max_log_bytes=MAX_LOG),
            env=environment, allow_failure=True)
        _require_success(result, "Native Authenticode inspection")
        observed = _signature_status(_decode(result.stdout), path)
    except BaseException as error:
        primary = error
    finally:
        for selected, stream, before, maximum, expected in (
                (executable, system_stream, system_before, MAX_SYSTEM_EXE, observer),
                (path, payload_stream, payload_before, utility.MAX_PE_BYTES, payload)):
            if stream is None:
                continue
            try:
                _require(_locked_record(selected, stream, before, maximum) == expected,
                         "A retained signature input changed during native inspection.")
            except BaseException as error:
                primary = utility._retain(primary, error)
            try:
                stream.close()
            except BaseException as error:
                primary = utility._retain(primary, error)
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return dict(path=str(path), file=payload, observed=observed,
                observer=dict(authority=OBSERVER, executable=observer))


def _sources():
    return dict(recipe_sha256=_sha(_read(Path(__file__).resolve(), MAX_RECORD)),
                manifest_helper_sha256=_sha(_read(UTILITY_PATH, MAX_RECORD)))


def _pin(raw, expected):
    _require(type(expected) is dict and set(expected) == {"bytes", "sha256"}
             and type(expected["bytes"]) is int and 0 < expected["bytes"] <= utility.MAX_PE_BYTES
             and type(expected["sha256"]) is str
             and re.fullmatch(r"[0-9a-f]{64}", expected["sha256"])
             and _record(raw) == expected, "The original executable differs from its admitted pin.")


def _admit_derivation(row, source, target, source_raw, target_raw):
    """Recompute every inert PE/XML observation after the helper family exits."""
    _require(type(row) is dict and type(row.get("schema")) is int,
             "Incomplete native derivation receipt.")
    original, derived = utility._pe(source_raw), utility._pe(target_raw)
    key = original["manifest_key"]
    manifest_before = original["resources"][key][1]
    manifest_after = utility._manifest(manifest_before)
    manifest = row.get("manifest")
    _require(type(manifest) is dict and type(manifest.get("codepage")) is dict,
             "Missing native resource writer observation.")
    writer = manifest["codepage"]
    _require(set(writer) == {"original", "native_before", "native_after", "derived"}
             and all(type(value) is int and 0 <= value <= 0xFFFFFFFF for value in writer.values())
             and writer["native_before"] > 0
             and writer["native_before"] == writer["native_after"] == writer["derived"],
             "The native resource writer observation is inconsistent.")
    utility._verify(original, derived, manifest_after, expected_codepage=writer["native_before"])
    expected = dict(
        schema=1, kind="nemo-utf8-manifest-copy", status="DERIVED_ONLY",
        source=dict(path=str(source), **_record(source_raw)),
        target=dict(path=str(target), **_record(target_raw)),
        manifest=dict(type=24, name=1, language=key[2],
            codepage=dict(original=original["resources"][key][0],
                          native_before=writer["native_before"], native_after=writer["native_before"],
                          derived=derived["resources"][key][0]),
            original_bytes=len(manifest_before), original_sha256=_sha(manifest_before),
            original_base64=base64.b64encode(manifest_before).decode("ascii"),
            derived_bytes=len(manifest_after), derived_sha256=_sha(manifest_after),
            derived_utf8=manifest_after.decode("utf-8")),
        original_pe=utility._audit_pe(original), derived_pe=utility._audit_pe(derived),
        preservation="EXACT_NON_RESOURCE_SECTIONS_AND_OTHER_RESOURCES",
        signature_scope="NO_EMBEDDED_CERTIFICATE_TABLE; EXTERNAL_CATALOG_NOT_INSPECTED",
        native_execution="NOT_RUN", unicode_model_path="NOT_RUN")
    _require(_json_bytes(row) == _json_bytes(expected),
             "The derivation receipt differs from independently read executable bytes.")
    return expected


def _admit_signatures(rows, paths, records):
    _require(type(rows) is list and len(rows) == 3,
             "All three independent native signature observations are required.")
    admitted, observer = [], None
    for row, path, record in zip(rows, paths, records):
        _require(type(row) is dict and set(row) == {"path", "file", "observed", "observer"}
                 and row["path"] == str(path) and row["file"] == record,
                 "The native signature observation is not bound to this executable.")
        observed = _signature_status(row["observed"], path)
        current = row["observer"]
        _require(type(current) is dict and set(current) == {"authority", "executable"}
                 and current["authority"] == OBSERVER and type(current["executable"]) is dict,
                 "The native signature observer is incomplete.")
        executable = current["executable"]
        _require(set(executable) == {"bytes", "sha256"}
                 and type(executable["bytes"]) is int and 0 < executable["bytes"] <= MAX_SYSTEM_EXE
                 and type(executable["sha256"]) is str
                 and re.fullmatch(r"[0-9a-f]{64}", executable["sha256"]),
                 "The native signature observer is outside its bounds.")
        _require(observer is None or observer == current,
                 "The native signature observer changed between copies.")
        observer = current
        admitted.append({key: value for key, value in observed.items() if key != "path"})
    return dict(observer=observer, original=admitted[0], first=admitted[1], second=admitted[2])


def _worker(request_path):
    """No temporary-directory owner or cleanup of uncertain copies lives here."""
    _windows_required()
    request_path, _ = utility._plain(request_path)
    root, _ = utility._plain(request_path.parent, directory=True)
    _require(request_path.name == REQUEST_NAME
             and {entry.name for entry in root.iterdir()} == {REQUEST_NAME},
             "Use a fresh private resource-update stage.")
    raw = _read(request_path, MAX_RECORD)
    request = _decode(raw)
    _require(type(request) is dict and set(request) == {
        "schema", "kind", "source", "pin", "sources"}
        and type(request["schema"]) is int and request["schema"] == 1
        and request["kind"] == "nemo-utf8-pack-request"
        and type(request["source"]) is str and request["sources"] == _sources(),
        "The helper request differs from its admitted recipe.")
    source, _ = utility._plain(Path(request["source"]))
    _require(not source.is_relative_to(root), "Keep the admitted source outside the helper stage.")
    _pin(_read(source, utility.MAX_PE_BYTES), request["pin"])
    signatures = [_native_signature(source)]
    copies = []
    for name in COPY_NAMES:
        copies.append(utility.prepare_utf8_copy(source, root / name,
            expected_sha256=request["pin"]["sha256"], expected_bytes=request["pin"]["bytes"]))
    # Any EndUpdateResource error has already left this function. Do not inspect,
    # unlink, retry, or unwind a TemporaryDirectory around that uncertain target.
    for name in COPY_NAMES:
        signatures.append(_native_signature(root / name))
    _pin(_read(source, utility.MAX_PE_BYTES), request["pin"])
    _require(_sources() == request["sources"], "The helper source changed during preparation.")
    _write_json(root / RECEIPT_NAME, dict(schema=1, kind="nemo-utf8-pack-worker",
        status="COMPLETE", request_sha256=_sha(raw), copies=copies, signatures=signatures))


def prepare_utf8_executable(source, target, *, expected_sha256, expected_bytes):
    """Publish a new private executable; return portable preparation evidence.

    The original must already be admitted from the exact public archive.
    The result records this host's measured writer code page and derived hash;
    it never uses a diagnostic machine's hash as a universal executable pin.
    """
    _windows_required()
    source, source_before = utility._plain(source)
    target = Path(target).absolute()
    parent, _ = utility._plain(target.parent, directory=True)
    _require(target.parent == parent and target.suffix.casefold() == ".exe"
             and os.path.normcase(str(target)) != os.path.normcase(str(source)),
             "Use a distinct absent executable in a canonical private directory.")
    try:
        target.lstat()
    except FileNotFoundError:
        pass
    else:
        raise FileExistsError(target)
    pin = dict(bytes=expected_bytes, sha256=expected_sha256)
    source_raw = _read(source, utility.MAX_PE_BYTES)
    _pin(source_raw, pin)
    interpreter = Path(sys.executable)
    _require(interpreter.is_absolute(), "Use the current absolute Python interpreter.")
    with _private_stage(parent) as root:
        reader = utility._open_reader(source)
        primary, portable = None, None
        try:
            _require(_locked_bytes(source, reader, source_before, utility.MAX_PE_BYTES) == source_raw,
                     "The retained original changed before helper admission.")
            request = dict(schema=1, kind="nemo-utf8-pack-request", source=str(source),
                           pin=pin, sources=_sources())
            request_raw = _json_bytes(request)
            _write_json(root / REQUEST_NAME, request)
            result = _owned_call(
                [str(interpreter), "-I", "-B", "-X", "utf8",
                 str(Path(__file__).resolve()), "--worker", str(root / REQUEST_NAME)],
                budget=AudioBudget(timeout=WORKER_TIMEOUT,
                    max_output_bytes=2 * utility.MAX_PE_BYTES + 2 * MAX_RECORD,
                    max_log_bytes=MAX_LOG, max_staging_files=4),
                watch=(root,), cwd=str(root), allow_failure=True)
            _require_success(result, "The owned resource-update helper")
            _require({entry.name for entry in root.iterdir()} ==
                     {REQUEST_NAME, RECEIPT_NAME, *COPY_NAMES},
                     "The helper stage is incomplete or has unexpected files.")
            _require(_read(root / REQUEST_NAME, MAX_RECORD) == request_raw
                     and _sources() == request["sources"], "The admitted helper request or source changed.")
            receipt = _decode(_read(root / RECEIPT_NAME, MAX_RECORD))
            _require(type(receipt) is dict and set(receipt) == {
                "schema", "kind", "status", "request_sha256", "copies", "signatures"}
                and type(receipt["schema"]) is int and receipt["schema"] == 1
                and receipt["kind"] == "nemo-utf8-pack-worker" and receipt["status"] == "COMPLETE"
                and receipt["request_sha256"] == _sha(request_raw)
                and type(receipt["copies"]) is list and len(receipt["copies"]) == 2,
                "The owned helper did not produce a complete matching receipt.")
            _require(_locked_bytes(source, reader, source_before, utility.MAX_PE_BYTES) == source_raw,
                     "The retained original changed during preparation.")
            paths = [root / name for name in COPY_NAMES]
            first_raw, second_raw = [_read(path, utility.MAX_PE_BYTES) for path in paths]
            _require(first_raw == second_raw and first_raw != source_raw,
                     "Two independent resource updates must produce identical changed bytes.")
            copies = [_admit_derivation(row, source, path, source_raw, raw)
                      for row, path, raw in zip(receipt["copies"], paths, (first_raw, second_raw))]
            for field in ("manifest", "original_pe", "derived_pe"):
                _require(copies[0][field] == copies[1][field],
                         "The independent native derivation observations differ.")
            signatures = _admit_signatures(receipt["signatures"],
                [source, *paths], [pin, _record(first_raw), _record(second_raw)])
            portable = dict(schema=1, kind="nemo-utf8-pack-derivation", status="DERIVED_ONLY",
                sources=request["sources"], original=pin, derived=_record(first_raw),
                manifest=copies[0]["manifest"], original_pe=copies[0]["original_pe"],
                derived_pe=copies[0]["derived_pe"], preservation=copies[0]["preservation"],
                two_independent_copies_equal=True, signatures=signatures,
                native_execution="NOT_RUN", unicode_model_path="NOT_RUN")
        except BaseException as error:
            primary = error
        finally:
            try:
                _require(_locked_bytes(source, reader, source_before, utility.MAX_PE_BYTES) == source_raw,
                         "The retained original changed before its reader was released.")
            except BaseException as error:
                primary = utility._retain(primary, error)
            try:
                reader.close()
            except BaseException as error:
                primary = utility._retain(primary, error)
        if primary is not None:
            raise primary.with_traceback(primary.__traceback__)
        # Evidence, retained-input revalidation and reader close all precede
        # the commit point. The caller still owns the unpublished whole pack.
        publish_file_no_replace(paths[0], target)
    return portable


def _worker_failure(error):
    """Emit bounded primary diagnostics without inspecting any failed target."""
    def detail(selected):
        try:
            message = str(selected)
        except BaseException:
            message = "<exception message unavailable>"
        notes = getattr(selected, "__notes__", ())
        if not isinstance(notes, (list, tuple)):
            notes = ()
        return dict(type=type(selected).__name__[:128], message=message[:2048],
                    message_truncated=len(message) > 2048,
                    notes=[note[:1024] for note in notes[:8] if isinstance(note, str)],
                    notes_truncated=len(notes) > 8 or any(
                        isinstance(note, str) and len(note) > 1024 for note in notes[:8]))

    try:
        row = dict(schema=1, kind="nemo-utf8-pack-worker-failure", status="FAIL",
            error=detail(error), native_execution="NOT_RUN", failed_outputs="UNACCEPTED",
            uncertain_resource_update=bool(getattr(error, "retained_resource_update", None)))
        if error.__cause__ is not None:
            row["cause"] = detail(error.__cause__)
        raw = _json_bytes(row)
        # Retain the primary type/message even when escaped Unicode and notes
        # exceed the frame cap. Explicitly mark every diagnostic truncation.
        if len(raw) > 24 * 1024:
            for key in ("error", "cause"):
                if key in row:
                    row[key]["notes_truncated"] = bool(row[key]["notes"]) or row[key]["notes_truncated"]
                    row[key]["notes"] = []
            raw = _json_bytes(row)
        while len(raw) > 24 * 1024:
            for key in ("error", "cause"):
                if key in row:
                    message = row[key]["message"]
                    row[key]["message"] = message[:max(1, len(message) // 2)]
                    row[key]["message_truncated"] = True
            raw = _json_bytes(row)
        sys.stderr.buffer.write(raw)
        sys.stderr.buffer.flush()
    except BaseException:
        pass


def main(argv=None):
    arguments = sys.argv[1:] if argv is None else list(argv)
    _require(len(arguments) == 2 and arguments[0] == "--worker",
             "Use the packaging API; this entry point is its private owned helper.")
    _require(sys.flags.isolated and sys.flags.dont_write_bytecode and sys.flags.utf8_mode,
             "The owned helper requires isolated UTF-8 Python without bytecode writes.")
    _worker(Path(arguments[1]))


if __name__ == "__main__":
    try:
        main()
    except BaseException as error:
        _worker_failure(error)
        # A failed native End may leave a resource-update owner uncertain.
        # Only process exit resolves that lifetime. Do not retry End or touch
        # failed targets during interpreter teardown or best-effort cleanup.
        os._exit(1)
    os._exit(0)
