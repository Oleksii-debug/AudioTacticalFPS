"""Bounded read-only loaded-image observations for one already-owned cleanup.

Only documented PSAPI enumeration and filename reads are available. The exact
prepared x64 image must be positively observed before any later non-observation.
Original native/cleanup results, ownership, process bounds and absence policy
remain independent. No service, registry, privilege or driver mutation exists.
"""
from __future__ import annotations

from contextlib import ExitStack
import ctypes as C
from hashlib import sha256
import json
import os
from pathlib import Path, PureWindowsPath
import re
import sys
import time
from types import ModuleType
from uuid import uuid4

OBSERVER_PATH = "carr-library/scripts/observe_owned_loaded_driver.py"
CONTROLLER_PATH = "carr-library/scripts/qualify_current_product_nvda.py"
PNP_PATH = "carr-library/scripts/observe_owned_devnode_cleanup.py"
PNP_BLOB = "aac8d38d1de0649406d112ac7702a4ca4bcb56e9"
BEFORE, AFTER = "loaded-driver-before-removal", "loaded-driver-after-refusal"
MODES = (BEFORE, AFTER)
MAX_RESULT, MAX_NATIVE, MAX_NAME_JSON = 65536, 40960, 24576
MAX_DRIVERS, MAX_PATH, SECONDS = 512, 1024, 5.0
IMAGE_NAME = "vbaudio_cable64_win10.sys"
IMAGE_SHA256 = "7ebcbbe7004d185f7b29613cd27fdc2dd71c1712224b767a74d2f66bdc33a7ef"
IMAGE_BYTES = 144632
API_NAMES = ("EnumDeviceDrivers", "GetDeviceDriverFileNameW")
LIMITS = dict(maximum_drivers=MAX_DRIVERS, maximum_filename_utf16_units=MAX_PATH,
    maximum_filename_json_bytes=MAX_NAME_JSON, maximum_native_bytes=MAX_NATIVE,
    maximum_result_bytes=MAX_RESULT, maximum_native_calls=MAX_DRIVERS + 1,
    timeout_seconds=SECONDS, maximum_attempts=1)
ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")


def require(value, message):
    if not value:
        raise ValueError(message)


def same(left, right):
    return json.dumps(left, sort_keys=True, ensure_ascii=True, allow_nan=False) == json.dumps(
        right, sort_keys=True, ensure_ascii=True, allow_nan=False)


def digest(raw):
    return dict(bytes=len(raw), sha256=sha256(raw).hexdigest())


def keep(first, error, label):
    if first is None:
        return error
    if error is not first and len(getattr(first, "__notes__", ())) < 16:
        first.add_note(label + ": " + type(error).__name__ + ": " + str(error)[:512])
    return first


def packed(value, maximum=MAX_RESULT):
    raw = (json.dumps(value, ensure_ascii=True, allow_nan=False,
                      separators=(",", ":")) + "\n").encode("ascii")
    require(len(raw) <= maximum, "The complete loaded-driver original exceeds its fixed byte bound.")
    return raw


def path_key(value):
    require(type(value) is str and 0 < len(value) < MAX_PATH - 1
            and all(32 <= ord(char) < 127 for char in value),
            "A complete printable ASCII filename is required; other forms remain unobserved.")
    return value.translate(ASCII_LOWER)


def target_image(prepared):
    """Derive two whole names from already-validated original ownership only."""
    audio = prepared["audio_endpoint"]
    owned = audio["ownership"]
    windows, image, raw = audio["windows_directory"], owned["service_image"], owned["service_image_raw"]
    require(owned["service"] == "VBAudioVACMME" and type(owned["service_type"]) is int
            and owned["service_type"] == 1,
            "The original exact x64 kernel service is absent.")
    window_key, image_key = path_key(windows), path_key(image)
    require(re.fullmatch(r"[a-z]:\\[^\\]+(?:\\[^\\]+)*", window_key)
            and not any(part in (".", "..") for part in windows.split("\\"))
            and image_key.startswith(window_key + "\\")
            and "\\" not in windows[-1:],
            "Only the original local Windows directory can expand this owned image.")
    suffix = image[len(windows):]
    require(re.fullmatch(
        r"\\System32\\DriverStore\\FileRepository\\vbmmecable64_win10\.inf_amd64_[0-9a-f]{16}\\"
        r"vbaudio_cable64_win10\.sys", suffix, re.IGNORECASE),
        "The target is outside the one prepared x64 DriverStore image.")
    path_key(raw)
    rows = owned["package"]["files"]
    require(type(rows) is list, "The original installed package closure is missing.")
    matches = [row for row in rows if type(row) is dict and row.get("name") == IMAGE_NAME]
    require(len(matches) == 1 and type(matches[0].get("file")) is dict,
            "The original installed image has no unique file witness.")
    file = matches[0]["file"]
    require(type(file.get("bytes")) is int and file["bytes"] == IMAGE_BYTES
            and file.get("sha256") == IMAGE_SHA256
            and path_key(file.get("path")) == image_key,
            "The original exact image bytes or installed path changed.")
    # These are explicit whole names, not basename, arbitrary-prefix or inferred
    # device-volume aliases. Unknown filename namespaces cannot prove absence.
    names = [image, "\\SystemRoot" + suffix]
    require(len({path_key(value) for value in names}) == 2
            and path_key(raw) in {path_key(value) for value in names},
            "The raw service image does not match the two exact whole original spellings.")
    return dict(service=owned["service"], image_raw=raw, image=image,
        matching_names=names, original_file=dict(file), matching="WHOLE_ASCII_CASE_ONLY")


class NativeApi:
    """Two documented read APIs; no kernel/service/registry handle is created."""
    def __init__(self, dll, *, clock=time.monotonic, get_error=None):
        require(C.sizeof(C.c_uint32) == 4 and C.sizeof(C.c_int32) == 4
                and C.sizeof(C.c_void_p) == 8, "This source-qualified image query requires a 64-bit ABI.")
        self.clock, self.started = clock, clock()
        self.get_error = C.get_last_error if get_error is None else get_error
        self.calls = 0
        self.functions = {name: getattr(dll, name) for name in API_NAMES}
        self.functions["EnumDeviceDrivers"].argtypes = [
            C.POINTER(C.c_void_p), C.c_uint32, C.POINTER(C.c_uint32)]
        self.functions["EnumDeviceDrivers"].restype = C.c_int32
        self.functions["GetDeviceDriverFileNameW"].argtypes = [
            C.c_void_p, C.POINTER(C.c_wchar), C.c_uint32]
        self.functions["GetDeviceDriverFileNameW"].restype = C.c_uint32

    @classmethod
    def system(cls, windows):
        require(os.name == "nt" and sys.platform == "win32"
                and C.sizeof(C.c_wchar) == 2, "Use only the native Windows UTF-16 read-only boundary.")
        library = Path(windows) / "System32" / "psapi.dll"
        return cls(C.WinDLL(str(library), use_last_error=True, winmode=0x00000800))

    def _call(self, name, *args):
        require(self.calls < MAX_DRIVERS + 1 and self.clock() - self.started <= SECONDS,
                "The fixed loaded-driver call or elapsed budget was reached.")
        self.calls += 1
        value = int(self.functions[name](*args))
        error = int(self.get_error()) if value == 0 else 0
        require(self.clock() - self.started <= SECONDS,
                "A native loaded-driver read exceeded its fixed elapsed budget.")
        return value, error

    def enumerate(self):
        addresses = (C.c_void_p * MAX_DRIVERS)()
        needed = C.c_uint32(0)
        returned, error = self._call("EnumDeviceDrivers", addresses,
            C.c_uint32(C.sizeof(addresses)), C.byref(needed))
        count = min(needed.value // C.sizeof(C.c_void_p), MAX_DRIVERS)
        return dict(returned=returned, winerror=error, needed_bytes=int(needed.value),
            buffer_bytes=C.sizeof(addresses), pointer_bytes=C.sizeof(C.c_void_p),
            addresses=[f"0x{int(addresses[index] or 0):016x}" for index in range(count)])

    def filename(self, address):
        require(type(address) is str and re.fullmatch(r"0x[0-9a-f]{16}", address)
                and int(address, 16) != 0, "A filename read requires one returned non-NULL address.")
        buffer = (C.c_wchar * MAX_PATH)(*("!" * MAX_PATH))
        count, error = self._call("GetDeviceDriverFileNameW", C.c_void_p(int(address, 16)),
                                 buffer, C.c_uint32(MAX_PATH))
        text = "".join(buffer[:min(count, MAX_PATH - 1)]) if count else ""
        terminated = count < MAX_PATH and buffer[count] == "\0"
        return [count, error, terminated, text]


def _complete_enumeration(value):
    require(type(value) is dict and set(value) == {
            "returned", "winerror", "needed_bytes", "buffer_bytes", "pointer_bytes", "addresses"}
            and type(value["returned"]) is int and -(2 ** 31) <= value["returned"] < 2 ** 31
            and type(value["winerror"]) is int and 0 <= value["winerror"] <= 0xFFFFFFFF
            and value["returned"] != 0 and value["winerror"] == 0
            and type(value["pointer_bytes"]) is int and value["pointer_bytes"] == 8
            and type(value["buffer_bytes"]) is int and value["buffer_bytes"] == MAX_DRIVERS * 8
            and type(value["needed_bytes"]) is int and 0 < value["needed_bytes"] <= value["buffer_bytes"]
            and value["needed_bytes"] % 8 == 0
            and type(value["addresses"]) is list
            and len(value["addresses"]) == value["needed_bytes"] // 8,
            "The driver enumeration is unsuccessful, empty, unaligned or exceeds its one fixed buffer.")
    addresses = value["addresses"]
    require(all(type(item) is str and re.fullmatch(r"0x[0-9a-f]{16}", item)
                and int(item, 16) != 0 for item in addresses)
            and len(set(addresses)) == len(addresses),
            "NULL or duplicate module addresses cannot establish absence; no privilege is enabled.")
    return addresses


def _complete_names(enumeration, names, target):
    addresses = _complete_enumeration(enumeration)
    require(type(names) is list and len(names) == len(addresses),
            "Every enumerated driver requires its one complete filename read.")
    matches, encoded = [], 0
    accepted = {path_key(value) for value in target["matching_names"]}
    for index, row in enumerate(names):
        require(type(row) is list and len(row) == 4
                and type(row[0]) is int and 0 < row[0] < MAX_PATH - 1
                and type(row[1]) is int and row[1] == 0 and row[2] is True
                and type(row[3]) is str and len(row[3]) == row[0],
                "A filename is unsuccessful, truncated, unterminated or has inconsistent UTF-16 length.")
        key = path_key(row[3])
        encoded += len(packed(row))
        require(encoded <= MAX_NAME_JSON, "The complete filename inventory exceeds its fixed byte bound.")
        if key in accepted:
            matches.append(index)
        else:
            require(key.replace("/", "\\").rsplit("\\", 1)[-1] != IMAGE_NAME,
                    "The owned basename appeared in an unbound namespace; no alias or absence is inferred.")
    require(len(matches) <= 1, "Multiple image matches cannot establish the one exact baseline.")
    return matches


def collect_native(phase, target, request_sha256, api):
    require(phase in MODES and type(request_sha256) is str
            and re.fullmatch(r"[0-9a-f]{64}", request_sha256), "The fixed image phase/request is invalid.")
    result = dict(schema="resonance-readonly-owned-loaded-driver-native/1",
        phase=phase, request_sha256=request_sha256, target=target, limits=dict(LIMITS),
        endpoint_cleanup_authority="UNCHANGED", system_mutation="NOT_RUN",
        privilege_adjustment="NOT_RUN", atomic_snapshot=False,
        status="UNOBSERVED", enumeration=None, names=[], matching_indices=[],
        api_calls=0, error=None)
    try:
        result["enumeration"] = api.enumerate()
        addresses = _complete_enumeration(result["enumeration"])
        retained = 0
        for address in addresses:
            row = api.filename(address)
            retained += len(packed(row))
            require(retained <= MAX_NAME_JSON, "The filename inventory exceeded its fixed byte bound.")
            result["names"].append(row)
            # Stop immediately at a failed filename; no negative conclusion can
            # be recovered from later names or a changed second enumeration.
            require(type(row[0]) is int and 0 < row[0] < MAX_PATH - 1
                    and row[1] == 0 and row[2] is True and len(row[3]) == row[0],
                    "A filename read failed, truncated or lacked its own terminator.")
            path_key(row[3])
        matches = _complete_names(result["enumeration"], result["names"], target)
        result["matching_indices"] = matches
        if phase == BEFORE:
            require(len(matches) == 1, "The exact prepared image has no positive before-removal witness.")
            result["status"] = "EXACT_IMAGE_BASELINE_OBSERVED"
        else:
            result["status"] = "EXACT_IMAGE_OBSERVED" if matches else "EXACT_IMAGE_NOT_IN_COMPLETE_ENUMERATION"
    except BaseException as error:
        result["error"] = (type(error).__name__ + ": " + str(error))[:512]
    result["api_calls"] = api.calls
    packed(result, MAX_NATIVE)
    return result


def require_native(value, phase, target, request_raw, *, baseline=False):
    require(type(value) is dict and set(value) == {
        "schema", "phase", "request_sha256", "target", "limits", "endpoint_cleanup_authority",
        "system_mutation", "privilege_adjustment", "atomic_snapshot", "status",
        "enumeration", "names", "matching_indices", "api_calls", "error"}
        and value["schema"] == "resonance-readonly-owned-loaded-driver-native/1"
        and value["phase"] == phase and phase in MODES and same(value["target"], target)
        and value["request_sha256"] == sha256(request_raw).hexdigest()
        and same(value["limits"], LIMITS) and value["endpoint_cleanup_authority"] == "UNCHANGED"
        and value["system_mutation"] == value["privilege_adjustment"] == "NOT_RUN"
        and value["atomic_snapshot"] is False and type(value["api_calls"]) is int
        and 0 <= value["api_calls"] <= MAX_DRIVERS + 1
        and type(value["names"]) is list and len(value["names"]) <= MAX_DRIVERS
        and type(value["matching_indices"]) is list,
        "The loaded-driver original has another request, target, ABI budget or authority.")
    packed(value, MAX_NATIVE)
    if value["error"] is not None:
        require(value["status"] == "UNOBSERVED" and type(value["error"]) is str
                and 0 < len(value["error"]) <= 512 and not baseline,
                "An incomplete loaded-image observation cannot provide the required positive baseline.")
        return value
    matches = _complete_names(value["enumeration"], value["names"], target)
    require(value["api_calls"] == 1 + len(value["names"])
            and same(value["matching_indices"], matches),
            "A complete loaded-driver result omits a call or changes the exact matching inventory.")
    expected = ("EXACT_IMAGE_BASELINE_OBSERVED" if phase == BEFORE else
                "EXACT_IMAGE_OBSERVED" if matches else "EXACT_IMAGE_NOT_IN_COMPLETE_ENUMERATION")
    require(value["status"] == expected and (phase != BEFORE or len(matches) == 1)
            and (not baseline or phase == BEFORE),
            "Only the actual positive before witness can authorize a later observation.")
    return value



# Only these existing reviewed admission loaders may use a private namespace.
# The original loaders still read and hash every complete source before exec.
ADMISSION_PREFIX = "_owned_loaded_driver_admission_"
MAX_ADMISSION_LOADS = 12
_ADMISSION_LOADS = {
    "_loaded_driver_original_devnodes": ("control", PNP_PATH, PNP_BLOB),
    "_devnodes_original_endpoint_validator": ("control",
        "carr-library/scripts/observe_owned_endpoint_cleanup.py",
        "ee5d30ecf35b5debf359e0d780f77c15f731f694"),
    "_setupapi_original_endpoint_validator": ("control",
        "carr-library/scripts/observe_owned_endpoint_cleanup.py",
        "ee5d30ecf35b5debf359e0d780f77c15f731f694"),
    "_devnodes_original_cleanup_validator": ("control",
        "carr-library/scripts/observe_owned_setupapi_removal.py",
        "0a85351093936a5f0d0a396471e8cac92c56a7c4"),
    "_loaded_driver_original_phase_validator": ("control",
        "carr-library/scripts/observe_owned_setupapi_removal.py",
        "0a85351093936a5f0d0a396471e8cac92c56a7c4"),
    "_loaded_driver_original_baseline_phase": ("control",
        "carr-library/scripts/observe_owned_setupapi_removal.py",
        "0a85351093936a5f0d0a396471e8cac92c56a7c4"),
    "_devnodes_original_receipt_caller": ("helpers",
        "carr-library/scripts/windows_nvda_process_loopback_smoke.py",
        "e051c893cb296a67b3c3e1f762043f6522969db1"),
    "_setupapi_original_receipt_caller": ("helpers",
        "carr-library/scripts/windows_nvda_process_loopback_smoke.py",
        "e051c893cb296a67b3c3e1f762043f6522969db1"),
}


class _AdmissionView:
    """Forward validators unchanged; isolate only their explicit source loader."""
    def __init__(self, original, scope, role):
        self._original, self._scope, self._role = original, scope, role

    def __getattr__(self, name):
        selected = "load_file" if self._role == "control" else "load_exact"
        if name == selected:
            return self._load
        return getattr(self._original, name)

    def _load(self, path, name, expected):
        return self._scope.load(self._role, path, name, expected)


class _AdmissionModules:
    """Own only fresh bounded registry entries, never borrowed module aliases.

    The current and historical admission paths can load the same source twice.
    Each real loader gets a different private name and keeps its exclusive-name
    predicate. On scope exit, only our exact returned objects are removed from
    the registry. The admitted context retains those module objects for its
    subsequent original rechecks and owned observation; no code is unloaded.
    """
    def __init__(self, driver, current, helpers):
        self.original_driver, self.original_current = driver, current
        self.roots = dict(control=Path(current.CONTROL), helpers=Path(helpers))
        self.driver = _AdmissionView(driver, self, "helpers")
        self.current = _AdmissionView(current, self, "control")
        self.prefix = ADMISSION_PREFIX + uuid4().hex + "_"
        self.owned, self.calls, self.active, self.closed = [], 0, False, False

    def __enter__(self):
        require(not self.active and not self.closed and not self.owned,
                "An admission namespace scope cannot be entered twice.")
        self.active = True
        return self

    def load(self, role, path, name, expected):
        require(self.active and not self.closed and self.calls < MAX_ADMISSION_LOADS,
                "The bounded admission namespace is closed or its load count is exhausted.")
        selected = _ADMISSION_LOADS.get(name)
        require(selected is not None and selected[0] == role
                and Path(path) == self.roots[role] / selected[1] and expected == selected[2],
                "An admission loader requested a different complete source, pin or role.")
        self.calls += 1
        private = self.prefix + str(self.calls)
        require(private not in sys.modules,
                "The new private admission namespace is occupied; no module is borrowed.")
        loader = (self.original_current.load_file if role == "control"
                  else self.original_driver.load_exact)
        module = loader(path, private, expected)
        if sys.modules.get(private) is module:
            self.owned.append((private, module))
        require(type(module) is ModuleType and sys.modules.get(private) is module
                and module.__name__ == private
                and Path(module.__file__).resolve(strict=True) == Path(path).resolve(strict=True),
                "The real admission loader did not return its exact newly registered source.")
        return module

    def __exit__(self, kind, error, traceback):
        first = error
        self.active, self.closed = False, True
        for name, module in reversed(self.owned):
            try:
                require(sys.modules.get(name) is module,
                        "An owned admission namespace changed before close.")
                del sys.modules[name]
            except BaseException as later:
                first = keep(first, later, "Owned admission namespace close")
        if first is not None and first is not error:
            raise first
        return False



def _source_records(context, driver, current):
    path = (current.CONTROL / OBSERVER_PATH).resolve(strict=True)
    raw = driver.source_bytes(path)
    require(current.LOADED_DRIVER_PATH == OBSERVER_PATH
            and 0 < len(raw) <= 512 * 1024
            and driver.blob(raw) == current.LOADED_DRIVER_BLOB
            and path == Path(__file__).resolve(strict=True),
            "The complete executing loaded-driver observer differs from its exact source pin.")
    context["sources"]["loaded_driver_observer"] = dict(
        path=str(path), git_blob_sha1=driver.blob(raw), **digest(raw))


def _completed_devnodes(context, pnp, phase):
    settled, record = pnp._query_originals(context, baseline=phase == pnp.BEFORE)
    support, current = context["native_control"], context["current"]
    prefix = "readonly-endpoint/" + phase
    require(record["status"] == "COMPLETE_READ_ONLY_OBSERVATION"
            and record.get("exit_code") == 0 and record.get("original_receipts_rechecked") is True
            and pnp.originals_raw(context, prefix + ".stderr.bin") == b"",
            "The original devnode query did not complete with settled unchanged inputs.")
    request_raw = pnp.originals_raw(context, prefix + ".request.json")
    stdout = pnp.originals_raw(context, prefix + ".stdout.bin")
    native = pnp.require_native(support.decode(stdout), phase, context["targets"], request_raw,
                                baseline=phase == pnp.BEFORE)
    require(native["error"] is None and same(record.get("native_observation"), native),
            "The devnode query is incomplete or differs from its original stdout.")
    wrapper_raw = support.original(context["evidence"] / (phase + ".json"), 8 * 1024 * 1024)
    wrapper = support.decode(wrapper_raw)
    setup = current.load_file(current.CONTROL / pnp.SETUPAPI_PATH,
                              "_loaded_driver_original_phase_validator", pnp.SETUPAPI_BLOB)
    setup._phase(wrapper, phase, ("COMPLETE_READ_ONLY_OBSERVATION",),
        context["driver"], context["control_commit"], os.environ["GITHUB_RUN_ID"],
        os.environ["GITHUB_RUN_ATTEMPT"], context["family_settlement"], context["product_owners"])
    require(same(wrapper.get("devnode_observation"), record),
            "The complete devnode phase did not retain this exact query.")
    context["originals"][phase + ".json"] = (wrapper_raw, 8 * 1024 * 1024, False)
    return dict(phase=phase, native=digest(stdout), wrapper=digest(wrapper_raw),
                query_family_settlement=settled)


def _context(phase, evidence, product, helpers, control_commit, driver, native_control,
             current, *, historical=False):
    require(current.PNP_PATH == PNP_PATH and current.PNP_BLOB == PNP_BLOB,
            "The exact original devnode admission source changed.")
    pnp = current.load_file(current.CONTROL / PNP_PATH, "_loaded_driver_original_devnodes", PNP_BLOB)
    pnp_phase = pnp.BEFORE if phase == BEFORE else pnp.AFTER
    if historical:
        require(phase == BEFORE, "Only a completed before query can be read historically.")
        context = pnp._before_context(Path(evidence), helpers, control_commit, driver,
                                      native_control, current, historical=True)
    else:
        context = pnp.admit(pnp_phase, evidence, product, helpers, control_commit,
                            driver, native_control, current)
    devnodes = _completed_devnodes(context, pnp, pnp_phase)
    context["pnp"] = pnp
    context["target"] = target_image(context["prepared"])
    _source_records(context, driver, current)
    context["spec"] = dict(mode=phase, executable="CURRENT_SOURCE_PYTHON",
        arguments=["-I", "-B", "-X", "utf8", context["sources"]["controller"]["path"],
                   "--loaded-driver-worker", phase],
        target=context["target"], sources=context["sources"], limits=dict(LIMITS),
        binding=dict(context["spec"]["binding"], original_devnode_observation=devnodes),
        authority="READ_ONLY_NO_REMOVAL_AUTHORITY")
    return context


def _query_originals(context, *, baseline=False):
    support, current, mode = context["native_control"], context["current"], context["spec"]["mode"]
    additions = {}

    def read(suffix, maximum=MAX_RESULT, empty=False):
        name = "readonly-endpoint/" + mode + suffix
        raw = support.original(context["evidence"] / name, maximum, allow_empty=empty)
        additions[name] = (raw, maximum, empty)
        return raw

    audio_raw = read(".audio.json", 8 * 1024 * 1024)
    require(audio_raw == context["audio_raw"], "The loaded-driver query retained another ownership original.")
    request_raw = read(".request.json")
    request, record = support.decode(request_raw), support.decode(read(".json"))
    streams = {name: read("." + name + ".bin", MAX_RESULT, True) for name in ("stdout", "stderr")}
    settled = current.require_readonly_settlement(record, request, request_raw, streams,
        context["spec"], context["report_raw"], context["prepared_raw"], audio_raw,
        str(context["runtime"]), context["driver"].PRODUCT, context["driver"].HELPERS,
        context["control_commit"], os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"],
        list(context["family"].records))
    if baseline:
        require(mode == BEFORE and record["status"] == "COMPLETE_READ_ONLY_OBSERVATION"
                and record.get("exit_code") == 0 and streams["stderr"] == b""
                and record.get("original_receipts_rechecked") is True,
                "The original loaded image has no successful settled before observation.")
        native = require_native(support.decode(streams["stdout"]), BEFORE, context["target"],
                                request_raw, baseline=True)
        require(same(record.get("native_observation"), native),
                "The positive loaded-image receipt differs from its exact original stdout.")
    context["originals"].update(additions)
    return settled, record


def _admit(phase, evidence, product, helpers, control_commit, driver, native_control, current):
    require(phase in MODES, "Only the two fixed loaded-driver phases exist.")
    context = _context(phase, evidence, product, helpers, control_commit,
                       driver, native_control, current)
    if phase == BEFORE:
        return context
    before = _context(BEFORE, evidence, product, helpers, control_commit,
                      driver, native_control, current, historical=True)
    settled, baseline = _query_originals(before, baseline=True)
    require(same(before["target"], context["target"]),
            "The after observation cannot adopt another original image.")
    wrapper_raw = native_control.original(Path(evidence) / (BEFORE + ".json"), 8 * 1024 * 1024)
    wrapper = native_control.decode(wrapper_raw)
    pnp = context["pnp"]
    setup = current.load_file(current.CONTROL / pnp.SETUPAPI_PATH,
                              "_loaded_driver_original_baseline_phase", pnp.SETUPAPI_BLOB)
    setup._phase(wrapper, BEFORE, ("COMPLETE_READ_ONLY_OBSERVATION",), driver, control_commit,
        os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"],
        context["family_settlement"], context["product_owners"])
    require(same(wrapper.get("loaded_driver_observation"), baseline),
            "The before phase does not retain the exact positive image query.")
    cleanup = native_control.decode(context["originals"]["cleanup-readonly-admission.json"][0])
    require(same(cleanup.get("loaded_driver_family_settlement"), settled),
            "Ordinary cleanup was not preceded by this exact settled loaded-image query.")
    for name, value in before["originals"].items():
        require(name not in context["originals"] or context["originals"][name][0] == value[0],
                "Historical and current original admission bytes disagree.")
        context["originals"][name] = value
    context["originals"][BEFORE + ".json"] = (wrapper_raw, 8 * 1024 * 1024, False)
    original_stdout = before["originals"]["readonly-endpoint/" + BEFORE + ".stdout.bin"][0]
    context["spec"]["binding"].update(original_loaded_image_baseline=digest(original_stdout),
        loaded_image_baseline_phase=digest(wrapper_raw), loaded_image_baseline_family=settled)
    return context



def admit(phase, evidence, product, helpers, control_commit, driver, native_control, current):
    with _AdmissionModules(driver, current, helpers) as modules:
        context = _admit(phase, evidence, product, helpers, control_commit,
                         modules.driver, native_control, modules.current)
        context["_admission_modules"] = tuple(module for _, module in modules.owned)
        # Later source/original rechecks use the unchanged actual validators.
        # All explicit dependency loading is finished before this scope closes.
        context["driver"], context["current"] = driver, current
    return context


def recheck(context):
    context["pnp"].recheck(context)


def require_before_settlement(evidence, product, helpers, control_commit, driver, native_control, current):
    directory = Path(evidence) / "readonly-endpoint"
    def present(path):
        try:
            path.lstat()
        except FileNotFoundError:
            return False
        return True
    request = directory / (BEFORE + ".request.json")
    if not present(request):
        orphans = [directory / (BEFORE + suffix)
                   for suffix in (".json", ".audio.json", ".stdout.bin", ".stderr.bin", "-work")]
        orphans.append(Path(evidence) / (BEFORE + ".json"))
        require(not any(present(path) for path in orphans),
                "A loaded-image query original or work path exists without its exclusive creation request.")
        return dict(status="NOT_STARTED", endpoint_cleanup_authority="UNCHANGED")
    context = admit(BEFORE, evidence, product, helpers, control_commit, driver, native_control, current)
    settled, _ = _query_originals(context)
    recheck(context)
    return settled


def observe(phase, evidence, product, helpers, control_commit, driver, native_control, current):
    """Parent side: retain the existing owner through exact child settlement."""
    context = admit(phase, evidence, product, helpers, control_commit, driver, native_control, current)
    caller, family, diagnostic = context["caller"], context["family"], context["diagnostic"]
    directory = Path(evidence) / "readonly-endpoint"
    directory.mkdir(exist_ok=True)
    request = dict(context["spec"], executable=str(context["runtime"]))
    request_raw = packed(request)
    record = dict(schema="resonance-readonly-owned-endpoint-observation/1", status="FAIL",
        product=driver.PRODUCT, helpers=driver.HELPERS, control=control_commit,
        run_id=os.environ["GITHUB_RUN_ID"], run_attempt=os.environ["GITHUB_RUN_ATTEMPT"],
        request=context["spec"], native_report=digest(context["report_raw"]),
        original_preparation=digest(context["prepared_raw"]), original_audio=digest(context["audio_raw"]),
        endpoint_cleanup_authority="UNCHANGED", original_cleanup_result_replaced=False,
        original_cleanup_status=native_control.decode(context["audio_raw"]).get("cleanup", "NOT_ENTERED"),
        original_receipts_rechecked=False, native_observation=None)
    first, streams = None, {}
    try:
        record["original_audio_file"] = dict(path=phase + ".audio.json",
            **caller.write_new(directory / (phase + ".audio.json"), context["audio_raw"]))
        saved = caller.write_new(directory / (phase + ".request.json"), request_raw)
        record["request_file"] = dict(saved, path=phase + ".request.json")
        with ExitStack() as retained:
            try:
                runtime = retained.enter_context(caller.held_file(context["runtime"], 8 * 1024 * 1024))
                record["system_executable"] = dict(path=str(context["runtime"]), **runtime)
                for item in context["sources"].values():
                    retained.enter_context(caller.held_file(Path(item["path"]), 512 * 1024,
                        {key: item[key] for key in ("bytes", "sha256")}))
                for item in family.records:
                    retained.enter_context(caller.held_file(Path(helpers) / "carr-library" / item["path"],
                        256 * 1024, {key: item[key] for key in ("bytes", "sha256")}))
                record["process_family_sources"] = list(family.records)
                recheck(context)
                streams = diagnostic.execute([str(context["runtime"]), *context["spec"]["arguments"]],
                    directory / (phase + "-work"), family, record, seconds=SECONDS)
                # Capture the first command/native failure before closing any held
                # source. A secondary close/read failure must not replace it.
                require(record.get("family_settlement") == "SETTLED",
                        "The exact loaded-driver command family has no positive settlement.")
                if record.get("status") != "COMPLETE_READ_ONLY_OBSERVATION":
                    record["command_error_original"] = record.get("error", "Incomplete owned query.")
                    first = ValueError(record["command_error_original"])
                elif record.get("exit_code") != 0:
                    first = ValueError("The bounded native worker exited nonzero; original streams are retained.")
                else:
                    require(streams.get("stderr") == b"", "A successful native worker produced unexpected stderr.")
                    native = native_control.decode(streams["stdout"])
                    record["native_observation"] = require_native(native, phase, context["target"], request_raw)
                    if native["error"] is not None:
                        first = ValueError(native["error"])
                # The shared runner returns only after positive settlement or retains
                # its owner internally. No data/error path can bypass this boundary.
            except BaseException as error:
                first = keep(first, error, "Owned loaded-driver query before retained source close")
        recheck(context)
        record["original_receipts_rechecked"] = True
    except BaseException as error:
        first = keep(first, error, "Owned loaded-driver query source/original close")
    for name in ("stdout", "stderr"):
        try:
            raw = streams.get(name, b"")
            require(type(raw) is bytes and len(raw) <= MAX_RESULT,
                    "A loaded-driver original command stream exceeded its fixed cap.")
            saved = caller.write_new(directory / (phase + "." + name + ".bin"), raw)
            record[name + "_original"] = dict(path=phase + "." + name + ".bin", **saved)
            if name not in streams:
                record[name + "_complete"] = False
        except BaseException as error:
            first = keep(first, error, "Original loaded-driver query stream retention")
    if first is not None:
        record["status"] = "INCOMPLETE_READ_ONLY_OBSERVATION"
        record["error"] = (type(first).__name__ + ": " + str(first))[:2048]
        record["secondary_notes"] = list(getattr(first, "__notes__", ()))
    try:
        caller.write_new(directory / (phase + ".json"), packed(record))
    except BaseException as error:
        first = keep(first, error, "Complete loaded-driver query receipt retention")
        raise first
    return record



def worker(phase, evidence, product, helpers, control_commit, driver, native_control, current):
    """The fixed source-gated worker re-reads completed originals; it reruns no gate."""
    context = admit(phase, evidence, product, helpers, control_commit, driver, native_control, current)
    path = Path(evidence) / "readonly-endpoint" / (phase + ".request.json")
    raw = native_control.original(path, MAX_RESULT)
    require(same(native_control.decode(raw), dict(context["spec"], executable=str(context["runtime"]))),
            "The worker request differs from independently re-admitted original scope and sources.")
    recheck(context)
    context["pnp"].windows_root(context["windows"])
    api = None
    try:
        api = NativeApi.system(context["windows"])
        result = collect_native(phase, context["target"], sha256(raw).hexdigest(), api)
    except BaseException as error:
        result = dict(schema="resonance-readonly-owned-loaded-driver-native/1", phase=phase,
            request_sha256=sha256(raw).hexdigest(), target=context["target"], limits=dict(LIMITS),
            endpoint_cleanup_authority="UNCHANGED", system_mutation="NOT_RUN",
            privilege_adjustment="NOT_RUN", atomic_snapshot=False, status="UNOBSERVED",
            enumeration=None, names=[], matching_indices=[], api_calls=0 if api is None else api.calls,
            error=(type(error).__name__ + ": " + str(error))[:512])
    try:
        recheck(context)
        require(native_control.original(path, MAX_RESULT) == raw,
                "The original worker request changed during the native observation.")
    except BaseException as error:
        if result["error"] is None:
            result["error"] = (type(error).__name__ + ": " + str(error))[:512]
        result["status"] = "UNOBSERVED"
    output = packed(result, MAX_NATIVE)
    require(sys.stdout.buffer.write(output) == len(output),
            "The complete loaded-driver worker stdout write was short.")
    sys.stdout.buffer.flush()
    return 0
