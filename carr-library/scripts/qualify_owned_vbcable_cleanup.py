"""Explicit source-bound receiver for the single owned VBCABLE service cleanup.

The original helper checkout and its two ordinary PnP commands stay immutable.
Only this new receiver can launch the explicit cleanup successor. Its complete
baseline, fixed current-attempt target, existing owners, original command bytes,
one absolute post-package QPC deadline and all actual worker families are admitted
independently. No failed baseline grants ordinary or service removal authority.
"""
from __future__ import annotations

import base64
import ctypes as C
from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
import math
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import subprocess
import sys
import traceback
from uuid import uuid4

CORE_PATH = "carr-library/scripts/owned_vbcable_service.py"
CORE_BLOB = "f34765646e867af04a87aa4d1c81b32f229ec3f7"
RECEIVER_PATH = "carr-library/scripts/qualify_owned_vbcable_cleanup.py"
CLEANUP_PATH = "carr-library/scripts/cleanup_current_product_vbcable.ps1"
CLEANUP_BLOB = "13cd686ba859d780f09f42ed84cc89255016cebc"
HELPER_PATH = "carr-library/scripts/vbcable_audio.ps1"
HELPER_BLOB = "ece0ea4366c1da1a4d83b3744640887bf257cbc7"
BRIDGE_PATH = "carr-library/scripts/windows_prerequisite_command.py"
BRIDGE_BLOB = "78e68753b4fdd89b886cfadb3346d9af1db739e2"
LOADED_PATH = "carr-library/scripts/observe_owned_loaded_driver.py"
LOADED_BLOB = "50971ca50108d92accd09ce7c983ee2666ab778f"
MAX_JSON, MAX_STREAM, MAX_REQUEST = 8 * 1024 * 1024, 256 * 1024, 65536
PHASES = ("baseline", "finalize")
PHASE_NAMES = dict(baseline="owned-service-baseline", finalize="owned-service-finalize")
ALLOW_ORDINARY = "EXACT_ORDINARY_SCOPE_AND_SINGLE_SERVICE_FINALIZATION"
BASE_CALLS = ["OpenSCManagerW", "OpenServiceW", "QueryServiceConfigW", "QueryServiceStatusEx",
              "EnumDependentServicesW", "CM_Get_Device_ID_List_SizeW", "CM_Get_Device_ID_ListW"]
POST_PREFIX = ["CM_Get_Device_ID_List_SizeW", "CM_Get_Device_ID_ListW"] + ["CM_Locate_DevNodeW"] * 8
POST_PRESENT = ["OpenSCManagerW", "OpenServiceW", "QueryServiceConfigW", "QueryServiceStatusEx",
    "EnumDependentServicesW", "QueryServiceConfigW", "QueryServiceStatusEx",
    "CM_Get_Device_ID_List_SizeW", "CM_Get_Device_ID_ListW", "EnumDependentServicesW", "DeleteService"]
COMMON_KEYS = {"schema", "phase", "status", "target", "deadline", "configuration", "service_status",
    "consumers", "dependent_services", "exact_node_absence", "disposition", "delete_calls",
    "all_opened_handles_closed", "completed_within_deadline", "handle_closes_within_deadline",
    "absence_gate_authorized", "cleanup_acceptance", "trace", "error", "secondary_notes",
    "opened_handles", "positively_closed_handles"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def same(left, right):
    return type(left) is type(right) and (
        left.keys() == right.keys() and all(same(left[k], right[k]) for k in left)
        if type(left) is dict else
        len(left) == len(right) and all(same(a, b) for a, b in zip(left, right))
        if type(left) is list else left == right)


def keep(first, error, where):
    if first is None:
        return error
    first.add_note(where + ": " + repr(error))
    return first


def digest(raw):
    return dict(bytes=len(raw), sha256=sha256(raw).hexdigest())


def packed(value, maximum=MAX_JSON):
    raw = (json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":")) + "\n").encode("ascii")
    require(len(raw) <= maximum, "The complete service receiver record exceeds its fixed bound.")
    return raw


def uint(value, bits=32):
    return type(value) is int and 0 <= value < 2**bits


def decode_cm(raw, units, core):
    require(type(raw) is bytes and uint(units) and 1 <= units <= core.MAX_LIST_UNITS
            and len(raw) == 2 * units, "The original CM buffer has another complete allocation.")
    values = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)]
    output, start = [], 0
    while True:
        try:
            end = values.index(0, start)
        except ValueError as error:
            raise ValueError("The original complete CM list has no terminator.") from error
        if end == start:
            break
        text = b"".join(unit.to_bytes(2, "little") for unit in values[start:end]).decode("utf-16-le", "strict")
        core.device_key(text)
        output.append(text)
        require(len(output) <= 16, "The original complete CM list exceeds its record cap.")
        start = end + 1
    require(len({core.device_key(text) for text in output}) == len(output),
            "The complete CM list repeats a whole case-equivalent identity.")
    return output, end + 1


def require_complete_api(value, phase, target, deadline, core, *, baseline=None):
    """Read the exact emitted raw API buffers; never infer success from a label."""
    require(phase in PHASES and type(value) is dict, "The fixed API result phase or object differs.")
    core.validate_target(target)
    absent = phase == "finalize" and value.get("disposition") == "SERVICE_ABSENT_OBSERVATION"
    extra = {"configuration_recheck", "service_status_recheck", "consumers_recheck",
             "dependent_services_recheck"} if phase == "finalize" and not absent else set()
    expected_status = "COMPLETE_BASELINE" if phase == "baseline" else "READY_FOR_ORIGINAL_ABSENCE_GATE"
    require(type(value) is dict and set(value) == COMMON_KEYS | extra
            and value["schema"] == "resonance-owned-vbcable-service/1" and value["phase"] == phase
            and value["status"] == expected_status and same(value["target"], target)
            and same(value["deadline"], deadline) and value["error"] is None and value["secondary_notes"] == []
            and value["cleanup_acceptance"] == "NOT_ESTABLISHED"
            and value["all_opened_handles_closed"] is True
            and value["handle_closes_within_deadline"] is True and value["completed_within_deadline"] is True
            and value["absence_gate_authorized"] is (phase == "finalize"),
            "The original service API result is incomplete or another operation.")
    packed(value, core.MAX_RESULT)
    if phase == "baseline":
        core.require_baseline(value, target)
        sequence = BASE_CALLS + ["CloseServiceHandle"] * 2
        require(value["disposition"] == "BASELINE_RECORDED", "The baseline contains another operation.")
    elif absent:
        sequence = POST_PREFIX + ["OpenSCManagerW", "OpenServiceW", "CloseServiceHandle"]
        require(value["configuration"] is None and value["service_status"] is None
                and value["dependent_services"] is None, "An absent service has invented current SCM state.")
    else:
        core.require_baseline(baseline, target)
        sequence = POST_PREFIX + POST_PRESENT + ["CloseServiceHandle"] * 2
        require(value["disposition"] in ("DELETE_REQUEST_RECORDED", "ALREADY_MARKED_OBSERVATION"),
                "The service result contains another finalization action.")
    trace = value["trace"]
    require(type(trace) is list and len(trace) == len(sequence) <= core.MAX_CALLS
            and [row.get("api") for row in trace] == sequence,
            "The complete original service API order changed.")
    manager = service = None
    configurations, statuses, consumers, dependent_counts, nodes, closes = [], [], [], [], [], []
    list_units = None
    previous_tick = deadline["started_ticks"]
    for number, row in enumerate(trace):
        name = row["api"]
        require(type(row) is dict and row.get("number") == number and type(row.get("number")) is int
                and row.get("completed") is True and "error" not in row and type(row.get("returned")) is int
                and type(row.get("operands")) is dict and type(row.get("clock")) is dict
                and set(row["clock"]) == {"ticks", "within_deadline"}
                and type(row["clock"]["ticks"]) is int
                and previous_tick <= row["clock"]["ticks"] < deadline["deadline_ticks"]
                and row["clock"]["within_deadline"] is True,
                "An original API call is partial, reordered or outside the shared deadline.")
        previous_tick = row["clock"]["ticks"]
        returned, operands = row["returned"], row["operands"]
        require((0 <= returned < 2**64) if name in ("OpenSCManagerW", "OpenServiceW") else
                (0 <= returned < 2**32) if name.startswith("CM_") else
                (-2**31 <= returned < 2**31), "The original API return has another ABI width.")
        is_cm = name.startswith("CM_")
        require((row.get("last_error") is None and row.get("last_error_valid") is False) if is_cm else
                (uint(row.get("last_error")) and row.get("last_error_valid") is (returned == 0)),
                "The original API return/error validity changed.")
        if name == "OpenSCManagerW":
            require(same(operands, dict(machine=None, database=None, rights=1))
                    and 0 < returned < 2**64, "The SCM manager is not the one minimal local handle.")
            manager = returned
        elif name == "OpenServiceW":
            require(same(operands, dict(manager=manager, service=core.SERVICE,
                    rights=core.READ_RIGHTS if phase == "baseline" else core.FINAL_RIGHTS)),
                    "The exact service name, manager or minimal rights changed.")
            if absent:
                require(returned == 0 and row["last_error"] == 1060,
                        "Service absence is not the actual OpenService 1060 return.")
            else:
                require(0 < returned < 2**64, "The exact queried service handle is missing.")
                service = returned
        elif name == "QueryServiceConfigW":
            require(same(operands, dict(service_handle=service, buffer_bytes=8192))
                    and returned != 0 and row.get("bytes_needed_valid") is False
                    and uint(row.get("bytes_needed")), "The configuration query did not complete on the owned handle.")
            raw = base64.b64decode(row["buffer_base64"], validate=True)
            config = core.decode_config_buffer(raw, row["buffer_address"])
            require(same(config, row.get("configuration")),
                    "Decoded configuration differs from its original pointer-bounded buffer.")
            core.require_config(config, target, baseline=baseline["configuration"] if phase == "finalize" else None)
            configurations.append(config)
        elif name == "QueryServiceStatusEx":
            require(same(operands, dict(service_handle=service, info_level=0, buffer_bytes=36))
                    and returned != 0 and row.get("bytes_needed_valid") is False
                    and uint(row.get("bytes_needed")), "The exact service-status query is incomplete.")
            status = row.get("status")
            require(type(status) is dict and set(status) == {key for key, _ in core.ServiceStatus._fields_}
                    and all(uint(item) for item in status.values())
                    and status["service_type"] == 1
                    and status["current_state"] in ((1,) if phase == "finalize" else (1, 4)),
                    "The original service status is not the admitted stable kernel state.")
            statuses.append(status)
        elif name == "EnumDependentServicesW":
            require(same(operands, dict(service_handle=service, state=3, buffer_bytes=64000))
                    and returned != 0 and uint(row.get("services_returned")) and row["services_returned"] == 0
                    and uint(row.get("bytes_needed")) and row.get("bytes_needed_valid") is False,
                    "The complete all-state dependent-service set was not empty.")
            dependent_counts.append(0)
        elif name == "CM_Get_Device_ID_List_SizeW":
            require(same(operands, dict(service=core.SERVICE, flags=0x10000042))
                    and returned == 0 and uint(row.get("required_utf16_units"))
                    and 1 <= row["required_utf16_units"] <= 4096,
                    "The complete non-generating service-consumer size changed.")
            list_units = row["required_utf16_units"]
        elif name == "CM_Get_Device_ID_ListW":
            require(same(operands, dict(service=core.SERVICE, flags=0x10000042,
                    buffer_utf16_units=list_units)) and returned == 0,
                    "The service-consumer flags, allocation or completion changed.")
            devices, used = decode_cm(base64.b64decode(row["buffer_base64"], validate=True), list_units, core)
            require(same(devices, row.get("devices")) and type(row.get("used_utf16_units")) is int
                    and used == row["used_utf16_units"], "The retained CM strings differ from their original buffer.")
            if phase == "baseline":
                require(len(devices) == 1 and core.device_key(devices[0]) == core.device_key(target["device_id"]),
                        "A complete foreign baseline service consumer blocks all cleanup.")
            else:
                require(devices == [], "A current service consumer blocks the exact deletion.")
            consumers.append(devices)
        elif name == "CM_Locate_DevNodeW":
            node, flag = [(item, flag) for item in [target["device_id"], *target["children"]]
                          for flag in (0, 1)][len(nodes)]
            require(same(operands, dict(device=node, flags=flag)) and returned == 13
                    and uint(row.get("devinst_output")), "An exact node was not absent in both modes.")
            nodes.append(dict(device=node, flags=flag, returned=13, devinst_output=row["devinst_output"]))
        elif name == "DeleteService":
            require(same(operands, dict(service=core.SERVICE, service_handle=service, same_open_handle=True))
                    and (returned != 0 or row["last_error"] == 1072),
                    "The sole documented deletion request or same-handle binding changed.")
            require(value["disposition"] == ("DELETE_REQUEST_RECORDED" if returned else "ALREADY_MARKED_OBSERVATION"),
                    "The service disposition differs from its actual API return.")
        elif name == "CloseServiceHandle":
            label = "manager" if absent or closes else "service"
            handle = manager if label == "manager" else service
            require(same(operands, dict(handle=handle, owner=label)) and returned != 0,
                    "An actual newly acquired SCM handle lacks a positive close.")
            closes.append(label)
    require(same(value["opened_handles"], ["manager"] if absent else ["manager", "service"])
            and same(value["positively_closed_handles"], closes)
            and type(value["delete_calls"]) is int and value["delete_calls"] == int(phase == "finalize" and not absent),
            "The complete handle lifetime or one-call mutation count differs.")
    if phase == "baseline":
        require(same(value["configuration"], configurations[0]) and same(value["service_status"], statuses[0])
                and type(value["dependent_services"]) is int and value["dependent_services"] == 0
                and value["consumers"] == [target["device_id"]]
                and value["exact_node_absence"] is None, "The baseline summary differs from its complete actual calls.")
    else:
        require(same(value["exact_node_absence"], nodes) and value["consumers"] == [],
                "The finalizer summary omitted its complete fresh no-consumer/no-node observations.")
        if not absent:
            require(same(value["configuration"], configurations[0])
                    and same(value["configuration_recheck"], configurations[1])
                    and same(value["configuration"], value["configuration_recheck"])
                    and same(value["service_status"], statuses[0])
                    and same(value["service_status_recheck"], statuses[1])
                    and value["consumers_recheck"] == []
                    and type(value["dependent_services"]) is int and value["dependent_services"] == 0
                    and type(value["dependent_services_recheck"]) is int and value["dependent_services_recheck"] == 0,
                    "The finalizer summary differs from the rechecked complete same-handle calls.")
    return value


@contextmanager
def owned_module(current, relative, expected, role):
    require((relative, expected, role) in (
        (CORE_PATH, CORE_BLOB, "core"), (LOADED_PATH, LOADED_BLOB, "loaded")),
        "Only the two exact reviewed service-admission dependencies may be loaded.")
    name = "_owned_vbcable_cleanup_" + role + "_" + uuid4().hex
    require(name not in sys.modules, "The new private service dependency name already exists.")
    module, first = None, None
    try:
        module = current.load_file(current.CONTROL / relative, name, expected)
        require(sys.modules.get(name) is module, "The admitted module did not retain its exact registry owner.")
        yield module
    except BaseException as error:
        first = error
    finally:
        if module is not None:
            try:
                require(sys.modules.get(name) is module, "An unrelated module replaced the owned service dependency.")
                del sys.modules[name]
            except BaseException as error:
                first = keep(first, error, "Owned service admission module close")
    if first is not None:
        raise first


def _read(context, name, maximum=MAX_JSON, empty=False):
    raw = context["native_control"].original(context["evidence"] / name, maximum, allow_empty=empty)
    context["originals"][name] = (raw, maximum, empty)
    return raw


def _source(context, name, path, expected, maximum=512 * 1024):
    driver = context["driver"]
    path = Path(path).resolve(strict=True)
    raw = driver.source_bytes(path)
    require(0 < len(raw) <= maximum and driver.blob(raw) == expected,
            "An exact service receiver/source dependency changed: " + name)
    context["sources"][name] = dict(path=str(path), git_blob_sha1=expected, **digest(raw))
    return raw


def _binding(context):
    driver = context["driver"]
    return dict(product=driver.PRODUCT, helpers=driver.HELPERS, control=context["control_commit"],
        run_id=os.environ["GITHUB_RUN_ID"], run_attempt=os.environ["GITHUB_RUN_ATTEMPT"],
        evidence=str(context["evidence"]), work_directory=str(context["work"]),
        product_root=str(context["product"]), helper_root=str(context["helpers"]),
        initial_audio=digest(context["initial_audio_raw"]), target=context["service_target"])


def _common_inputs(context):
    return {name: digest(context["originals"][name][0]) for name in context["common_original_names"]}


def _cleanup_request(context):
    return dict(schema="resonance-owned-vbcable-cleanup-request/1", mode="cleanup",
        binding=_binding(context), sources=context["sources"], inputs=_common_inputs(context),
        executable=str(context["powershell"]),
        arguments=["-NoProfile", "-NonInteractive", "-File", str(context["cleanup_script"])],
        deadline=outer_window_value(), maximum_outer_seconds=180, post_package_seconds=15, maximum_attempts=1,
        authority="EXACT_ORIGINAL_DEVICE_PACKAGE_AND_ONE_ADMITTED_SERVICE_ONLY")


SOURCE_ENTRY_SCHEMA = "resonance-source-interpreter-entry/1"
SOURCE_CONFIG_MAX = 16384
SOURCE_LAUNCHER_ENV = "__PYVENV_LAUNCHER__"


def runtime_snapshot():
    return dict(implementation=sys.implementation.name, platform=sys.platform,
        version=list(sys.version_info[:3]),
        executable=str(Path(sys.executable).resolve(strict=True)),
        base_executable=str(Path(sys._base_executable).resolve(strict=True)),
        prefix=str(Path(sys.prefix).resolve(strict=True)),
        exec_prefix=str(Path(sys.exec_prefix).resolve(strict=True)),
        base_prefix=str(Path(sys.base_prefix).resolve(strict=True)),
        base_exec_prefix=str(Path(sys.base_exec_prefix).resolve(strict=True)),
        flags=dict(isolated=sys.flags.isolated, no_user_site=sys.flags.no_user_site,
                   utf8_mode=sys.flags.utf8_mode, dont_write_bytecode=sys.dont_write_bytecode))


def require_source_environment(environment):
    require(type(environment) is dict and all(type(key) is str and type(value) is str
            for key, value in environment.items()), "The source child environment is not a string mapping.")
    require(not any(key.upper() in ("PYTHONEXECUTABLE", SOURCE_LAUNCHER_ENV)
                    for key in environment),
            "An ambient source-interpreter override is outside the exact worker handoff.")


def process_image_api(function, get_error):
    """One bounded, read-only current-process image query; opens no handle."""
    function.argtypes = [C.c_void_p, C.POINTER(C.c_uint16), C.c_uint32]
    function.restype = C.c_uint32
    maximum = 32768
    buffer = (C.c_uint16 * maximum)(*([0xFFFF] * maximum))
    count = function(None, buffer, maximum)
    error = get_error()
    require(type(count) is int and type(error) is int and 0 <= error <= 0xFFFFFFFF
            and 0 < count < maximum,
            "The current process image query failed or truncated: result=" + str(count)
            + ", last_error=" + str(error) + ".")
    require(buffer[count] == 0 and all(buffer[index] not in (0, 0xFFFF) for index in range(count)),
            "The current process image has no complete bounded terminator.")
    raw = bytes(byte for index in range(count)
                for byte in (buffer[index] & 0xFF, buffer[index] >> 8))
    path = raw.decode("utf-16-le", errors="strict")
    require(path and "\0" not in path, "The current process image path is empty or contains NUL.")
    return dict(api="GetModuleFileNameW", module=0, capacity_units=maximum,
                returned_units=count, last_error=error, raw_path=path)


def current_process_image(context):
    windows = Path(context["windows"]).resolve(strict=True)
    require(os.name == "nt" and C.sizeof(C.c_void_p) == 8
            and windows == Path(os.environ["SystemRoot"]).resolve(strict=True)
            and Path(context["windows"]) == windows,
            "The read-only current-process image query has no exact system directory.")
    kernel = C.WinDLL(str(windows / "System32" / "kernel32.dll"), use_last_error=True)
    C.set_last_error(0)
    return process_image_api(kernel.GetModuleFileNameW, C.get_last_error)


def require_process_image(value, entry):
    if entry["mode"] == "DIRECT_SOURCE_INTERPRETER":
        require(value is None, "A direct source entry has an unexpected Windows image observation.")
        return
    require(type(value) is dict and set(value) ==
            {"api", "module", "capacity_units", "returned_units", "last_error", "raw_path"}
            and value["api"] == "GetModuleFileNameW" and type(value["module"]) is int
            and value["module"] == 0 and type(value["capacity_units"]) is int
            and value["capacity_units"] == 32768
            and type(value["returned_units"]) is int and 0 < value["returned_units"] < 32768
            and type(value["last_error"]) is int and 0 <= value["last_error"] <= 0xFFFFFFFF
            and type(value["raw_path"]) is str and "\0" not in value["raw_path"]
            and len(value["raw_path"].encode("utf-16-le")) // 2 == value["returned_units"],
            "The actual Windows interpreter image observation is incomplete.")
    path = value["raw_path"]
    if path.startswith("\\\\?\\"):
        path = path[4:]
    require(PureWindowsPath(path).is_absolute()
            and PureWindowsPath(path) == PureWindowsPath(entry["physical"]["path"]),
            "The live physical interpreter image differs from the exact created executable.")


def parse_source_configuration(raw, version):
    require(type(raw) is bytes and 0 < len(raw) <= SOURCE_CONFIG_MAX,
            "The complete source venv configuration exceeds its fixed bound.")
    text = raw.decode("utf-8", errors="strict")
    require("\0" not in text and len(text.splitlines()) <= 16,
            "The source venv configuration is ambiguous or incomplete.")
    fields = {}
    for line in text.splitlines():
        key, separator, value = line.partition("=")
        key, value = key.strip().lower(), value.strip()
        require(separator == "=" and key and value and key not in fields,
                "The source venv configuration has an empty or duplicate field.")
        fields[key] = value
    require(set(fields) == {"home", "include-system-site-packages", "version", "executable", "command"}
            and fields["include-system-site-packages"] == "false"
            and fields["version"] == ".".join(map(str, version)),
            "The exact isolated source venv configuration changed.")
    return fields


def require_no_source_shadow(logical):
    shadow = Path(logical).parent / "pyvenv.cfg"
    require(not shadow.exists() and not shadow.is_symlink(),
            "An adjacent source venv configuration would override the retained parent config.")


def source_runtime_entry(context):
    require_source_environment(dict(os.environ))
    snapshot = runtime_snapshot()
    require(snapshot["implementation"] == "cpython"
            and snapshot["platform"] in ("win32", "linux")
            and snapshot["version"] == ([3, 11, 9] if snapshot["platform"] == "win32" else [3, 11, 18])
            and snapshot["flags"] == dict(isolated=1, no_user_site=1, utf8_mode=1, dont_write_bytecode=True),
            "The exact isolated source interpreter identity or flags changed.")
    logical = Path(context["runtime"]).resolve(strict=True)
    require(logical == Path(snapshot["executable"])
            and logical == Path(os.environ["PROCESS_SOURCE_PYTHON"]).resolve(strict=True),
            "The logical source interpreter differs from the original admitted source venv.")
    originals = {}
    def retain(path, maximum):
        path = Path(path).resolve(strict=True)
        raw = context["native_control"].original(path, maximum)
        originals[str(path)] = (raw, maximum)
        return dict(path=str(path), **digest(raw))
    logical_identity = retain(logical, 8 * 1024 * 1024)
    entry = dict(schema=SOURCE_ENTRY_SCHEMA, mode="DIRECT_SOURCE_INTERPRETER",
        logical=logical_identity, physical=dict(logical_identity), configuration=None,
        environment={}, runtime=snapshot)
    image = None
    if os.name == "nt":
        require(snapshot["platform"] == "win32" and logical.name.lower() == "python.exe"
                and logical.parent.name.lower() == "scripts",
                "The logical Windows source entry is not the original Scripts/python.exe.")
        root = logical.parent.parent
        physical = Path(snapshot["base_executable"]).resolve(strict=True)
        require(physical != logical and physical.name.lower() == "python.exe"
                and Path(snapshot["prefix"]) == Path(snapshot["exec_prefix"]) == root
                and Path(snapshot["base_prefix"]) == Path(snapshot["base_exec_prefix"]) == physical.parent
                and physical.parent != root and not physical.is_relative_to(root),
                "The physical source base interpreter or exact virtual environment layout changed.")
        require_no_source_shadow(logical)
        configuration_path = root / "pyvenv.cfg"
        require(configuration_path == configuration_path.resolve(strict=True)
                and not configuration_path.is_symlink(),
                "The source venv configuration is not its exact owned parent file.")
        configuration = retain(configuration_path, SOURCE_CONFIG_MAX)
        raw = originals[str(configuration_path)][0]
        fields = parse_source_configuration(raw, snapshot["version"])
        home, executable = Path(fields["home"]), Path(fields["executable"])
        require(home.is_absolute() and executable.is_absolute()
                and home == home.resolve(strict=True) == physical.parent
                and executable == executable.resolve(strict=True) == physical,
                "The source venv home/executable does not name the live physical base interpreter.")
        configuration.update(raw_base64=base64.b64encode(raw).decode("ascii"), fields=fields)
        entry.update(mode="WINDOWS_VENV_BASE_PROCESS", physical=retain(physical, 8 * 1024 * 1024),
                     configuration=configuration, environment={SOURCE_LAUNCHER_ENV: str(logical)})
        image = current_process_image(context)
        require_process_image(image, entry)
    else:
        require(snapshot["platform"] == "linux",
                "Only the original Linux direct source entry is admitted without a Windows handoff.")
    return entry, originals, image


def recheck_runtime_entry(context):
    entry, originals, image = source_runtime_entry(context)
    require(same(entry, context["runtime_entry"])
            and originals == context["runtime_originals"],
            "The exact physical/logical source interpreter or retained config changed.")
    require_process_image(image, entry)
    return entry


def worker_environment(entry, command):
    environment = dict(os.environ)
    require_source_environment(environment)
    require(type(entry) is dict and set(entry) ==
            {"schema", "mode", "logical", "physical", "configuration", "environment", "runtime"}
            and entry["schema"] == SOURCE_ENTRY_SCHEMA
            and same(entry["runtime"], runtime_snapshot())
            and type(command) is list and command and command[0] == entry["physical"]["path"],
            "The source worker command does not retain its admitted physical/logical entry.")
    if entry["mode"] == "WINDOWS_VENV_BASE_PROCESS":
        require(entry["runtime"]["platform"] == "win32"
                and same(entry["environment"], {SOURCE_LAUNCHER_ENV: entry["logical"]["path"]}),
                "The Windows source worker has an unbound environment handoff.")
        environment[SOURCE_LAUNCHER_ENV] = entry["logical"]["path"]
    else:
        require(entry["mode"] == "DIRECT_SOURCE_INTERPRETER"
                and entry["runtime"]["platform"] == "linux"
                and same(entry["logical"], entry["physical"])
                and entry["configuration"] is None and entry["environment"] == {},
                "The direct source worker entry was expanded.")
    return environment


def admit(stage, evidence, product, helpers, control_commit, driver, native_control, current):
    require(stage in ("cleanup", "baseline", "finalize", "readmission"),
            "The fixed owned-service receiver stage differs.")
    require(current.LOADED_DRIVER_PATH == LOADED_PATH and current.LOADED_DRIVER_BLOB == LOADED_BLOB
            and current.OWNED_SERVICE_CORE_PATH == CORE_PATH and current.OWNED_SERVICE_CORE_BLOB == CORE_BLOB
            and current.OWNED_SERVICE_CLEANUP_PATH == CLEANUP_PATH
            and current.OWNED_SERVICE_CLEANUP_BLOB == CLEANUP_BLOB
            and current.OWNED_SERVICE_PATH == RECEIVER_PATH,
            "The complete current service source closure differs.")
    evidence, product, helpers = map(lambda item: Path(item).resolve(strict=True), (evidence, product, helpers))
    with owned_module(current, CORE_PATH, CORE_BLOB, "core") as core, \
            owned_module(current, LOADED_PATH, LOADED_BLOB, "loaded") as loaded:
        with loaded._AdmissionModules(driver, current, helpers) as modules:
            context = loaded._context(loaded.BEFORE, evidence, product, helpers, control_commit,
                modules.driver, native_control, modules.current, historical=stage in ("finalize", "readmission"))
            image_family, image_record = loaded._query_originals(context, baseline=True)
            context["_admitted_modules"] = tuple(module for _, module in modules.owned)
            setup_modules = [module for _, module in modules.owned
                             if Path(module.__file__).resolve(strict=True) ==
                                (current.CONTROL / current.SETUPAPI_PATH).resolve(strict=True)]
            require(len(setup_modules) == 1, "The exact existing phase validator was not retained once.")
            setup = setup_modules[0]
            context["driver"], context["current"] = driver, current
            context.update(core=core, loaded=loaded, setup=setup, product=product, helpers=helpers,
                           evidence=evidence, control_commit=control_commit, work_originals={})
            before_wrapper = native_control.decode(_read(context, loaded.BEFORE + ".json"))
            setup._phase(before_wrapper, loaded.BEFORE, ("COMPLETE_READ_ONLY_OBSERVATION",), driver,
                control_commit, os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"],
                context["family_settlement"], context["product_owners"])
            require(same(before_wrapper.get("loaded_driver_observation"), image_record),
                    "The exact positive loaded image baseline differs from its original phase.")
            admission = native_control.decode(_read(context, "cleanup-readonly-admission.json"))
            setup._phase(admission, "cleanup-readonly-admission", ("PASS",), driver, control_commit,
                os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"],
                context["family_settlement"], context["product_owners"])
            binding = context["spec"]["binding"]
            require(same(admission.get("readonly_family_settlement"), binding["original_relations"])
                    and same(admission.get("devnode_family_settlement"),
                             binding["original_devnode_observation"]["query_family_settlement"])
                    and same(admission.get("loaded_driver_family_settlement"), image_family),
                    "The complete three original query families were not settled before cleanup.")
        # Completed source receipts are re-admitted by the current controller
        # in both parent and worker. Their original bytes also bind this exact
        # operation request; no tests, network or native producer is rerun here.
        for name in ("source163/qualification.json", "source163/unittest-original.log",
                     "product-source/qualification.json", "product-source/unittest-original.log"):
            _read(context, name)
        context["common_original_names"] = tuple(name for name in context["originals"] if name != "nvda-audio.json")
        original_audio = native_control.decode(context["audio_raw"])
        live_raw = _read(context, "nvda-audio.json")
        live_audio = native_control.decode(live_raw)
        context["reader"].validate_audio_receipt(live_audio, context["prepared"])
        require(all(same(live_audio.get(key), value) for key, value in original_audio.items()
                    if key not in ("device_removal", "package_removal"))
                and live_audio.get("initial_state") == "ABSENT" and live_audio.get("install_started") is True
                and same(live_audio.get("ownership"), original_audio["ownership"]),
                "The current audio receipt changed an original new-device ownership field.")
        if stage in ("cleanup", "baseline"):
            require(live_raw == context["audio_raw"], "A baseline cannot adopt ownership after cleanup started.")
        context["initial_audio_raw"], context["live_audio_raw"] = context["audio_raw"], live_raw
        context["live_audio"] = live_audio
        owner = original_audio["ownership"]
        target = dict(service=owner["service"], device_id=owner["device_id"],
            children=list(context["targets"][1:]), service_image_raw=owner["service_image_raw"],
            service_type=owner["service_type"], service_start=owner["service_start"],
            service_error_control=owner["service_error_control"])
        core.validate_target(target)
        context["service_target"] = target
        work = Path(original_audio["work_directory"]).resolve(strict=True)
        runner = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
        require(work == Path(os.environ["PROCESS_NATIVE_WORK"]).resolve(strict=True)
                and work.is_relative_to(runner) and evidence.is_relative_to(runner)
                and Path(os.environ["PROCESS_NATIVE_EVIDENCE"]).resolve(strict=True) == evidence,
                "The service cleanup work/evidence directory is not this original disposable attempt.")
        context["work"] = work
        powershell = Path(os.environ["ProgramFiles"]) / "PowerShell" / "7" / "pwsh.exe"
        context["powershell"] = powershell.resolve(strict=True)
        require(context["powershell"] == powershell and powershell.is_absolute(),
                "The exact installed PowerShell path is not canonical.")
        context["cleanup_script"] = (current.CONTROL / CLEANUP_PATH).resolve(strict=True)
        _source(context, "service_core", current.CONTROL / CORE_PATH, CORE_BLOB)
        _source(context, "service_receiver", current.CONTROL / RECEIVER_PATH, current.OWNED_SERVICE_BLOB)
        require(Path(__file__).resolve(strict=True) == current.CONTROL / RECEIVER_PATH,
                "The executing service receiver came from another source.")
        _source(context, "service_cleanup", context["cleanup_script"], CLEANUP_BLOB)
        _source(context, "original_vbcable_helper", helpers / HELPER_PATH, HELPER_BLOB)
        _source(context, "original_prerequisite_bridge", helpers / BRIDGE_PATH, BRIDGE_BLOB)
        for number, (relative, expected) in enumerate(PROCESS_SOURCE_PINS):
            _source(context, "prerequisite_source_" + str(number), helpers / "carr-library" / relative,
                    expected, 256 * 1024)
        context["runtime_entry"], context["runtime_originals"], context["runtime_image"] = source_runtime_entry(context)
        context["outer_spec"] = _cleanup_request(context)
        if stage != "cleanup":
            snapshot = _read(context, "owned-service/cleanup.audio.json")
            require(snapshot == context["initial_audio_raw"], "The outer cleanup owner retained another initial audio.")
            request_raw = _read(context, "owned-service/cleanup.request.json", MAX_REQUEST)
            require(same(native_control.decode(request_raw), context["outer_spec"]),
                    "The original outer cleanup creation request changed.")
            context["outer_request_raw"] = request_raw
        if stage in ("finalize", "readmission"):
            require_ordinary_commands(context)
            baseline_record = original_operation(context, "baseline")
            context["baseline_record"] = baseline_record
            context["baseline"] = baseline_record["native_result"]
            require(baseline_record["ordinary_cleanup_admission"] == ALLOW_ORDINARY,
                    "No failed baseline can authorize this cleanup successor.")
            baseline_phase = native_control.decode(_read(context, PHASE_NAMES["baseline"] + ".json"))
            setup._phase(baseline_phase, PHASE_NAMES["baseline"], ("COMPLETE_BASELINE",), driver,
                control_commit, os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"],
                context["family_settlement"], context["product_owners"])
            require(same(baseline_phase.get("owned_service_observation"), baseline_record),
                    "The complete service baseline phase differs from its actual worker originals.")
            handoff_raw = _read(context, "owned-service/finalize.handoff.json", MAX_REQUEST)
            handoff = native_control.decode(handoff_raw)
            phase_raw = context["originals"][PHASE_NAMES["baseline"] + ".json"][0]
            require(type(handoff) is dict and set(handoff) == {"schema", "phase", "control", "helper_commit",
                    "run_id", "run_attempt", "work_directory", "deadline", "package_removal_receipt", "baseline_phase"}
                    and handoff["schema"] == "resonance-owned-vbcable-service-handoff/1"
                    and handoff["phase"] == "finalize" and handoff["control"] == control_commit
                    and handoff["helper_commit"] == driver.HELPERS["commit"]
                    and handoff["run_id"] == os.environ["GITHUB_RUN_ID"]
                    and handoff["run_attempt"] == os.environ["GITHUB_RUN_ATTEMPT"]
                    and handoff["work_directory"] == str(work)
                    and same(handoff["package_removal_receipt"], live_audio["package_removal"]["owner"]["receipt"])
                    and same(handoff["baseline_phase"], dict(path=str(evidence / (PHASE_NAMES["baseline"] + ".json")),
                                                             **digest(phase_raw)))
                    and same(handoff["deadline"], live_audio.get("service_finalization_deadline")),
                    "The original post-package handoff changed its attempt, completed command or baseline.")
            validate_deadline(handoff["deadline"], "finalize")
            context["deadline"] = handoff["deadline"]
        recheck(context)
        return context


def validate_deadline(value, phase):
    seconds = 5 if phase == "baseline" else 15
    require(phase in PHASES and type(value) is dict and set(value) ==
            {"clock", "frequency", "started_ticks", "deadline_ticks", "maximum_seconds"}
            and value["clock"] == "WINDOWS_QPC"
            and all(type(value[key]) is int for key in ("frequency", "started_ticks", "deadline_ticks", "maximum_seconds"))
            and value["frequency"] > 0 and 0 <= value["started_ticks"] < value["deadline_ticks"] < 2**63
            and value["maximum_seconds"] == seconds
            and value["deadline_ticks"] - value["started_ticks"] == seconds * value["frequency"],
            "The original operation does not retain its one absolute QPC deadline.")
    return value


def recheck(context):
    recheck_runtime_entry(context)
    for name, (raw, maximum, empty) in context["originals"].items():
        require(context["native_control"].original(context["evidence"] / name, maximum,
            allow_empty=empty) == raw, "An original owned service admission input changed: " + name)
    for path, (raw, maximum, empty) in context["work_originals"].items():
        require(context["native_control"].original(Path(path), maximum, allow_empty=empty) == raw,
                "An exact ordinary command original changed during service admission.")
    for value in context["sources"].values():
        raw = context["driver"].source_bytes(Path(value["path"]))
        require(digest(raw) == {key: value[key] for key in ("bytes", "sha256")}
                and context["driver"].blob(raw) == value["git_blob_sha1"],
                "A complete service receiver dependency changed during the owned operation.")


PROCESS_SOURCE_PINS = (
    ("src/carr_library/__init__.py", "e1c00d8eef35e3406c7bf4240adea8fd61a2793f"),
    ("src/carr_library/offline_policy.py", "8af7970729ebdbad82c2ebc6888b78efd140bbe5"),
    ("src/carr_library/audio/__init__.py", "fa4f87daacff1691f322fa3f67ea92bf0983dd50"),
    ("src/carr_library/audio/capture_types.py", "a94b63e644f800b80b0cb507d52377c8416052bb"),
    ("src/carr_library/audio/cleanup.py", "f73a023a1078cce32138bfe0d8ba88076f40da4c"),
    ("src/carr_library/audio/windows_job.py", "64953a31f6949c9f85ff5a2c6426f6126715e473"),
    ("src/carr_library/audio/capture_process.py", "ab51ef39e38ef55577d4c631ef22f66b0cff67f8"),
)
OPERATION_SUFFIXES = (".audio.json", ".request.json", ".json", ".stdout.bin", ".stderr.bin")


def validate_ordinary_wire(value, raws, log, executable, arguments, source_commit, source_files, bridge_raw, cable):
    cable.process_result(value, log, source_commit)
    request, response = json.loads(raws["request"]), json.loads(raws["receipt"])
    require(type(request) is dict and same(request, dict(schema=1, source_commit=source_commit,
        executable=executable, arguments=arguments, work_directory=str(log.parent),
        log_path=str(log), timeout=30)), "An original ordinary command changed its exact target or command flags.")
    require(type(response) is dict and response.get("schema") == 1
            and type(response.get("schema")) is int and response.get("kind") == "carr-owned-prerequisite-command"
            and response.get("status") == "COMPLETE" and response.get("source_commit") == source_commit
            and response.get("request_sha256") == sha256(raws["request"]).hexdigest()
            and response.get("script_sha256") == sha256(bridge_raw).hexdigest()
            and response.get("owned_family_cleanup") == "SETTLED"
            and type(response.get("exit_code")) is int and response["exit_code"] == 0
            and same(response.get("source_files"), source_files)
            and same(value["owner"]["source_files"], source_files)
            and value["owner"]["script_sha256"] == response["script_sha256"],
            "The exact ordinary command did not complete with its original source-bound owner.")
    expected = dict(stdout=dict(path=str(log), **digest(raws["stdout"])),
        stderr=dict(path=str(PureWindowsPath(str(log) + ".stderr")), **digest(raws["stderr"])),
        request=dict(path=str(PureWindowsPath(str(log) + ".request.json")), **digest(raws["request"])),
        receipt=dict(path=str(PureWindowsPath(str(log) + ".process.json")), **digest(raws["receipt"])))
    require(same(value["stdout"], expected["stdout"]) and same(value["stderr"], expected["stderr"])
            and same(value["owner"]["request"], expected["request"])
            and same(value["owner"]["receipt"], expected["receipt"])
            and same(response.get("stdout"), expected["stdout"])
            and same(response.get("stderr"), expected["stderr"]),
            "An ordinary command changed its complete original request, receipt or streams.")
    return dict(request=expected["request"], receipt=expected["receipt"], stdout=expected["stdout"],
                stderr=expected["stderr"], owned_family_cleanup="SETTLED", exit_code=0)


def require_ordinary_commands(context):
    support, driver = context["native_control"], context["driver"]
    source_files = []
    for relative, pin in PROCESS_SOURCE_PINS:
        raw = driver.source_bytes(context["helpers"] / "carr-library" / relative)
        require(0 < len(raw) <= 256 * 1024 and driver.blob(raw) == pin,
                "A prerequisite bridge source differs from its original helper blob.")
        source_files.append(dict(path=relative, **digest(raw)))
    bridge_raw = driver.source_bytes(context["helpers"] / BRIDGE_PATH)
    require(driver.blob(bridge_raw) == BRIDGE_BLOB, "The exact original prerequisite bridge changed.")
    work = context["work"]
    owned = context["prepared"]["audio_endpoint"]["ownership"]
    executable = str(PureWindowsPath(context["windows"]) / "System32" / "pnputil.exe")
    cable = context["reader"].vbcable_support()
    commands = {}
    for name, leaf, arguments in (
        ("device_removal", "vbcable-remove-device.log", ["/remove-device", owned["device_id"]]),
        ("package_removal", "vbcable-delete-package.log", ["/delete-driver", owned["package"]["published_inf"]])):
        raws = {}
        for kind, suffix, cap, empty in (("stdout", "", 1024 * 1024, False),
                ("stderr", ".stderr", 1024 * 1024, True), ("request", ".request.json", 65536, False),
                ("receipt", ".process.json", 65536, False)):
            path = work / (leaf + suffix)
            raw = support.original(path, cap, allow_empty=empty)
            context["work_originals"][str(path)] = (raw, cap, empty)
            raws[kind] = raw
        commands[name] = validate_ordinary_wire(context["live_audio"][name], raws,
            PureWindowsPath(str(work)) / leaf, executable, arguments, driver.HELPERS["commit"],
            source_files, bridge_raw, cable)
    context["ordinary_commands"] = commands
    return commands


def _operation_inputs(context, phase, audio_raw):
    result = _common_inputs(context)
    result["nvda-audio.json"] = digest(audio_raw)
    result["owned-service/cleanup.audio.json"] = digest(context["initial_audio_raw"])
    result["owned-service/cleanup.request.json"] = digest(context["outer_request_raw"])
    if phase == "finalize":
        for suffix in OPERATION_SUFFIXES:
            name = "owned-service/baseline" + suffix
            result[name] = digest(context["originals"][name][0])
        for name in (PHASE_NAMES["baseline"] + ".json", "owned-service/finalize.handoff.json"):
            result[name] = digest(context["originals"][name][0])
    return result


def _operation_request(context, phase, deadline, audio_raw):
    validate_deadline(deadline, phase)
    if phase == "finalize":
        require(same(deadline, context["deadline"]),
                "The finalizer request shifted the authenticated original post-package deadline.")
    return dict(schema="resonance-owned-vbcable-service-request/2", phase=phase,
        binding=_binding(context), deadline=deadline, sources=context["sources"],
        inputs=_operation_inputs(context, phase, audio_raw),
        ordinary_commands={} if phase == "baseline" else context["ordinary_commands"],
        work_originals={} if phase == "baseline" else {
            Path(name).name: digest(raw) for name, (raw, _, _) in context["work_originals"].items()},
        executable=context["runtime_entry"]["physical"]["path"], runtime_entry=context["runtime_entry"],
        arguments=["-I", "-B", "-X", "utf8", context["sources"]["controller"]["path"],
                   "--owned-service-worker", phase],
        maximum_stream_bytes=MAX_STREAM, maximum_attempts=1,
        authority="READ_ONLY_BASELINE" if phase == "baseline" else "ONE_EXACT_OWNED_DELETE_SERVICE")


def require_claim(raw, request_raw, request, pid, core):
    require(type(raw) is bytes and 0 < len(raw) <= 4096, "The complete original worker creation claim is absent.")
    value = json.loads(raw)
    require(type(value) is dict and set(value) ==
            {"schema", "phase", "request", "pid", "deadline", "qpc_ticks", "native_calls_started"}
            and value["schema"] == "resonance-owned-vbcable-service-claim/1"
            and value["phase"] == request["phase"] and same(value["request"], digest(request_raw))
            and type(value["pid"]) is int and value["pid"] == pid > 0
            and same(value["deadline"], request["deadline"])
            and type(value["qpc_ticks"]) is int
            and request["deadline"]["started_ticks"] <= value["qpc_ticks"] < request["deadline"]["deadline_ticks"]
            and value["native_calls_started"] is False,
            "The exact worker creation claim belongs to another process, request or deadline.")
    return value


def require_operation(record, request_raw, request, streams, claim_raw, context, phase):
    require(type(record) is dict and record.get("schema") == "resonance-owned-vbcable-service-operation/1"
            and record.get("phase") == phase and same(record.get("binding"), _binding(context))
            and same(record.get("request"), request) and same(record.get("request_file"),
                dict(path=phase + ".request.json", **digest(request_raw)))
            and record.get("family_settlement") == "SETTLED"
            and type(record.get("attempts")) is int and record["attempts"] == 1
            and type(record.get("owned_pid")) is int and 0 < record["owned_pid"] <= 0xFFFFFFFF
            and type(record.get("exit_code")) is int and record["exit_code"] == 0
            and record.get("settled_exit_code") == 0 and type(record.get("settled_exit_code")) is int
            and record.get("original_receipts_rechecked") is True
            and same(record.get("process_family_sources"), list(context["family"].records))
            and record.get("error") is None and record.get("secondary_notes") == [],
            "The exact service worker or its original source/receipt owner did not complete.")
    entry = recheck_runtime_entry(context)
    require(same(request.get("runtime_entry"), entry) and request.get("executable") == entry["physical"]["path"]
            and same(record.get("system_executable"), entry["physical"])
            and same(record.get("worker_environment"), entry["environment"]),
            "The exact physical interpreter, logical venv or worker-only handoff changed.")
    require_process_image(record.get("runtime_image"), entry)
    claim = require_claim(claim_raw, request_raw, request, record["owned_pid"], context["core"])
    require(same(record.get("worker_claim"), digest(claim_raw))
            and base64.b64decode(record["worker_claim_base64"], validate=True) == claim_raw
            and record.get("stdout_complete") is True and record.get("stderr_complete") is True,
            "The exact retained worker claim or complete original streams changed.")
    for name in ("stdout", "stderr"):
        require(type(streams.get(name)) is bytes and len(streams[name]) <= MAX_STREAM
                and same(record.get(name + "_original"), dict(path=phase + "." + name + ".bin",
                                                              **digest(streams[name]))),
                "A complete owned service command stream changed.")
        require(same(record.get(name), dict(observed_total_bytes=len(streams[name]),
                    retained_bytes=len(streams[name]), **digest(streams[name]), complete=True)),
                "A complete service stream was relabelled or no longer matches its actual counted spool.")
    require(streams["stderr"] == b"", "A successful exact service worker emitted unexpected stderr.")
    output = json.loads(streams["stdout"])
    require(type(output) is dict and set(output) == {"schema", "phase", "request", "claim", "native_result", "error", "secondary_notes", "runtime", "runtime_image"}
            and output["schema"] == "resonance-owned-vbcable-service-output/2"
            and same(output["runtime"], entry["runtime"])
            and output["phase"] == phase and same(output["request"], digest(request_raw))
            and same(output["claim"], digest(claim_raw)) and output["error"] is None
            and output["secondary_notes"] == [], "The worker output differs from its exact creation request.")
    require_process_image(output["runtime_image"], entry)
    native = require_complete_api(output["native_result"], phase, context["service_target"],
        request["deadline"], context["core"], baseline=context.get("baseline"))
    require(same(record.get("native_result"), native) and record.get("status") == native["status"]
            and record.get("ordinary_cleanup_admission") == (ALLOW_ORDINARY if phase == "baseline" else "NOT_A_BASELINE"),
            "The retained service result or baseline authority differs from actual original output.")
    outer = context["outer_spec"]["deadline"]
    require(request["deadline"]["frequency"] == outer["frequency"]
            and outer["started_ticks"] <= request["deadline"]["started_ticks"],
            "The phase clock differs from the original outer cleanup QPC domain.")
    require(outer["started_ticks"] <= claim["qpc_ticks"] <= native["trace"][0]["clock"]["ticks"]
            and all(row["clock"]["ticks"] < outer["deadline_ticks"] for row in native["trace"]),
            "The worker creation claim occurs after its first actual API observation.")
    window = record.get("family_settled_clock")
    require(type(window) is dict and set(window) == {"ticks", "within_deadline"}
            and type(window["ticks"]) is int and window["within_deadline"] is True
            and native["trace"][-1]["clock"]["ticks"] <= window["ticks"] < request["deadline"]["deadline_ticks"]
            and window["ticks"] < outer["deadline_ticks"],
            "The actual service worker family did not settle inside the same original deadline.")
    return record


def original_operation(context, phase):
    prefix = "owned-service/" + phase
    raw_audio = _read(context, prefix + ".audio.json")
    if phase == "baseline":
        require(raw_audio == context["initial_audio_raw"], "The baseline audio original was changed or taken after removal.")
    else:
        audio = context["native_control"].decode(raw_audio)
        context["reader"].validate_audio_receipt(audio, context["prepared"])
        require(same(audio.get("ownership"), context["prepared"]["audio_endpoint"]["ownership"])
                and same(audio.get("device_removal"), context["live_audio"].get("device_removal"))
                and same(audio.get("package_removal"), context["live_audio"].get("package_removal"))
                and same(audio.get("service_finalization_deadline"), context["deadline"]),
                "The finalizer snapshot changed its exact owned commands or original deadline.")
    raw_request = _read(context, prefix + ".request.json", MAX_REQUEST)
    request = context["native_control"].decode(raw_request)
    expected = _operation_request(context, phase, request.get("deadline"), raw_audio)
    require(same(request, expected), "The original service request changed its complete source/input admission.")
    raw_record = _read(context, prefix + ".json")
    record = context["native_control"].decode(raw_record)
    streams = {name: _read(context, prefix + "." + name + ".bin", MAX_STREAM, True)
               for name in ("stdout", "stderr")}
    claim_raw = base64.b64decode(record["worker_claim_base64"], validate=True)
    require_operation(record, raw_request, request, streams, claim_raw, context, phase)
    # Self metadata is added only after the complete original receipt exists;
    # it is not silently substituted into its own serialized bytes.
    return dict(record, worker_receipt=dict(path=str(context["evidence"] / (prefix + ".json")),
                                           **digest(raw_record)))


def system_clock(context):
    require(os.name == "nt" and C.sizeof(C.c_void_p) == 8
            and os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.environ.get("RUNNER_OS") == "Windows",
            "The service APIs require the exact disposable x64 Windows receiver.")
    windows = Path(context["windows"])
    require(windows.is_absolute() and windows == windows.resolve(strict=True)
            and windows == Path(os.environ["SystemRoot"]).resolve(strict=True)
            and type(context["windows"]) is str and "\0" not in context["windows"],
            "The fixed system DLL directory differs from the original prepared Windows directory.")
    kernel = C.WinDLL(str(windows / "System32" / "kernel32.dll"), use_last_error=True)
    return context["core"].QpcClock(kernel)


def service_libraries(context):
    windows = Path(context["windows"])
    return (C.WinDLL(str(windows / "System32" / "advapi32.dll"), use_last_error=True),
            C.WinDLL(str(windows / "System32" / "cfgmgr32.dll"), use_last_error=True))



def outer_window_value():
    values = [os.environ.get(name) for name in
              ("CURRENT_CLEANUP_QPC_STARTED", "CURRENT_CLEANUP_QPC_FREQUENCY")]
    require(all(type(value) is str and re.fullmatch(r"[0-9]{1,19}", value) for value in values),
            "The unchanged three-minute cleanup step has no exact original QPC start.")
    started, frequency = map(int, values)
    require(0 <= started < 2**63 and 0 < frequency < 2**63
            and started + 180 * frequency < 2**63, "The original cleanup step QPC fields overflow.")
    return dict(clock="WINDOWS_QPC", frequency=frequency, started_ticks=started,
                deadline_ticks=started + 180 * frequency, maximum_seconds=180)


class OuterWindow:
    def __init__(self, clock, value):
        require(same(value, outer_window_value()) and value["frequency"] == clock.frequency,
                "The outer cleanup window does not retain the actual step's QPC domain.")
        self.clock, self.value = clock, value
        self.check()

    def require_tick(self, tick):
        require(type(tick) is int and self.value["started_ticks"] <= tick < self.value["deadline_ticks"],
                "The original three-minute cleanup step deadline expired.")
        return tick

    def check(self):
        return self.require_tick(self.clock.ticks())

    def observe(self):
        tick = self.clock.ticks()
        require(type(tick) is int and tick >= self.value["started_ticks"], "The cleanup QPC clock changed.")
        return dict(ticks=tick, within_deadline=tick < self.value["deadline_ticks"])


class SharedWindow:
    def __init__(self, phase, outer):
        require(phase.clock is outer.clock, "The service and cleanup deadlines use different clocks.")
        self.phase, self.outer, self.clock, self.value = phase, outer, phase.clock, phase.value
        self.check()

    def check(self):
        return self.outer.require_tick(self.phase.check())

    def observe(self):
        value = self.phase.observe()
        value["within_deadline"] = (value["within_deadline"]
            and self.outer.value["started_ticks"] <= value["ticks"] < self.outer.value["deadline_ticks"])
        return value

def execute_owned(command, work, family, diagnostic, record, deadline, *, stream_cap=MAX_STREAM, worker_entry=None):
    require(type(command) is list and 1 <= len(command) <= 8
            and all(type(item) is str and 0 < len(item) <= 4096 and "\0" not in item for item in command)
            and Path(command[0]).is_absolute() and stream_cap in (MAX_STREAM, MAX_JSON),
            "The fixed service/cleanup command or complete stream cap differs.")
    deadline.check()
    environment = dict(os.environ) if worker_entry is None else worker_environment(worker_entry, command)
    limits = dict(stdout=stream_cap, stderr=MAX_STREAM)
    work = Path(work)
    work.mkdir()
    process, first, streams, observed = None, None, {}, {}
    record.update(attempts=1, status="FAIL", family_settlement="NOT_CONFIRMED",
                  stdout_complete=False, stderr_complete=False)
    if worker_entry is not None:
        record["worker_environment"] = dict(worker_entry["environment"])
    try:
        for name in ("stdout", "stderr"):
            streams[name] = (work / (name + ".spool")).open("x+b")
        try:
            deadline.check()
            process = family.process.start_owned_process(command, cwd=work, env=environment,
                stdout=streams["stdout"], stderr=streams["stderr"])
            record["owned_pid"] = process.pid
            while True:
                deadline.check()
                counts = {name: os.fstat(stream.fileno()).st_size for name, stream in streams.items()}
                require(all(0 <= count <= limits[name] for name, count in counts.items()),
                        "The exact service/cleanup child exceeded its complete stream bound.")
                if process.poll() is not None:
                    record["exit_code"] = process.returncode
                    if type(process.returncode) is not int or process.returncode != 0:
                        first = ValueError("The exact owned child exited " + str(process.returncode) + ".")
                    break
                try:
                    observed_exit = process.wait(timeout=.02)
                except subprocess.TimeoutExpired:
                    pass
                else:
                    # wait() also observes completion. Retain its actual result
                    # before any later deadline, spool or ownership observation.
                    record["exit_code"] = observed_exit
                    if type(observed_exit) is not int or observed_exit != 0:
                        first = ValueError("The exact owned child exited " + str(observed_exit) + ".")
                    break
        except BaseException as error:
            first = error
        finally:
            # This existing owner remains live until actual family settlement.
            # Time spent retaining it never grants a later API/absence window.
            first = diagnostic.stop_retained(process, family, record, first)
            try:
                record["family_settled_clock"] = deadline.observe()
                deadline.check()
            except BaseException as error:
                first = keep(first, error, "Original shared deadline after actual family settlement")
        for name, stream in streams.items():
            count = os.fstat(stream.fileno()).st_size
            stream.seek(0)
            cap = limits[name]
            raw = stream.read(min(count, cap))
            require(len(raw) == min(count, cap), "A settled original command stream changed.")
            observed[name] = raw
            record[name + "_complete"] = count <= cap
            record[name] = dict(observed_total_bytes=count, retained_bytes=len(raw), **digest(raw),
                                complete=count <= cap)
            if count > cap:
                first = keep(first, ValueError("The original " + name + " stream is incomplete."),
                             "Bounded service command retention")
        if first is None:
            record["status"] = "COMPLETE_OWNED_COMMAND"
    except BaseException as error:
        first = keep(first, error, "Original owned service command retention")
    finally:
        if process is not None and record["family_settlement"] != "SETTLED":
            first = diagnostic.stop_retained(process, family, record, first)
        for stream in streams.values():
            try:
                stream.close()
            except BaseException as error:
                first = keep(first, error, "Owned service private stream close")
    if first is not None:
        record["status"] = "FAIL"
        record["error"] = type(first).__name__ + ": " + str(first)
        record["secondary_notes"] = list(getattr(first, "__notes__", ()))
    return observed, first


def hold_sources(retained, context, executable):
    caller = context["caller"]
    identity = retained.enter_context(caller.held_file(Path(executable), 8 * 1024 * 1024))
    for source in context["sources"].values():
        retained.enter_context(caller.held_file(Path(source["path"]), 512 * 1024,
            {key: source[key] for key in ("bytes", "sha256")}))
    for row in context["family"].records:
        retained.enter_context(caller.held_file(context["helpers"] / "carr-library" / row["path"],
            256 * 1024, {key: row[key] for key in ("bytes", "sha256")}))
    for path, (raw, maximum) in context["runtime_originals"].items():
        if Path(path) != Path(executable):
            retained.enter_context(caller.held_file(Path(path), maximum, digest(raw)))
    return dict(path=str(executable), **identity)


def operation(phase, evidence, product, helpers, control_commit, driver, native_control, current):
    require(phase in PHASES, "Only the two literal service operation phases exist.")
    context = admit(phase, evidence, product, helpers, control_commit, driver, native_control, current)
    clock = system_clock(context)
    if phase == "baseline":
        started = clock.ticks()
        context["deadline"] = dict(clock="WINDOWS_QPC", frequency=clock.frequency,
            started_ticks=started, deadline_ticks=started + 5 * clock.frequency, maximum_seconds=5)
    deadline = SharedWindow(context["core"].Deadline(clock, context["deadline"], phase),
                            OuterWindow(clock, context["outer_spec"]["deadline"]))
    request = _operation_request(context, phase, context["deadline"], context["live_audio_raw"])
    request_raw = packed(request, MAX_REQUEST)
    directory = context["evidence"] / "owned-service"
    require(directory.is_dir(), "The exact outer cleanup owner did not create its private evidence directory.")
    record = dict(schema="resonance-owned-vbcable-service-operation/1", phase=phase, status="FAIL",
        binding=_binding(context), request=request, native_result=None, error=None, secondary_notes=[],
        original_receipts_rechecked=False, ordinary_cleanup_admission="REFUSED",
        process_family_sources=list(context["family"].records))
    first, streams = None, {}
    try:
        context["caller"].write_new(directory / (phase + ".audio.json"), context["live_audio_raw"])
        record["request_file"] = dict(path=phase + ".request.json",
            **context["caller"].write_new(directory / (phase + ".request.json"), request_raw))
        with ExitStack() as retained:
            try:
                record["system_executable"] = hold_sources(retained, context, request["executable"])
                record["runtime_image"] = context["runtime_image"]
                recheck(context)
                streams, first = execute_owned([request["executable"], *request["arguments"]],
                    directory / (phase + "-work"), context["family"], context["diagnostic"],
                    record, deadline, worker_entry=context["runtime_entry"])
                require(record.get("family_settlement") == "SETTLED",
                        "The exact new service worker has no positive family settlement.")
                if first is None and record.get("exit_code") != 0:
                    first = ValueError("The exact owned service worker exited " + str(record.get("exit_code")) + ".")
                claim_path = directory / (phase + ".claim.json")
                claim_raw = native_control.original(claim_path, 4096)
                # Retain the bounded actual bytes even if the unchanged claim
                # predicate refuses them; raw retention is not worker authority.
                record["worker_claim"] = digest(claim_raw)
                record["worker_claim_base64"] = base64.b64encode(claim_raw).decode("ascii")
                require_claim(claim_raw, request_raw, request, record["owned_pid"], context["core"])
                if "stdout" in streams:
                    output = native_control.decode(streams["stdout"])
                    record["native_result"] = output.get("native_result")
                    if output.get("error") is not None:
                        error = ValueError(str(output["error"]))
                        for note in output.get("secondary_notes", ()):
                            if type(note) is str:
                                error.add_note(note)
                        # The actual child's serialized first reason is retained,
                        # as are the nonzero exit and the complete original stderr.
                        record["worker_first_error"] = str(output["error"])
                        first = keep(first, error, "Original service worker failure")
                recheck(context)
                require(native_control.original(directory / (phase + ".request.json"), MAX_REQUEST) == request_raw,
                        "The service request changed during its actual owned child.")
                record["original_receipts_rechecked"] = True
            except BaseException as error:
                first = keep(first, error, "Service operation before retained source close")
    except BaseException as error:
        first = keep(first, error, "Service operation source/original close")
    for name in ("stdout", "stderr"):
        try:
            raw = streams.get(name, b"")
            require(type(raw) is bytes and len(raw) <= MAX_STREAM, "A service original stream exceeded its bound.")
            saved = context["caller"].write_new(directory / (phase + "." + name + ".bin"), raw)
            record[name + "_original"] = dict(path=phase + "." + name + ".bin", **saved)
            if name not in streams:
                record[name + "_complete"] = False
        except BaseException as error:
            first = keep(first, error, "Complete original service stream retention")
    if first is None:
        try:
            native = record["native_result"]
            record["status"] = native["status"]
            record["ordinary_cleanup_admission"] = ALLOW_ORDINARY if phase == "baseline" else "NOT_A_BASELINE"
            require_operation(record, request_raw, request, streams, claim_raw, context, phase)
            deadline.check()
        except BaseException as error:
            first = error
    if first is not None:
        record.update(status="FAIL", ordinary_cleanup_admission="REFUSED",
            error=type(first).__name__ + ": " + str(first),
            secondary_notes=list(getattr(first, "__notes__", ())))
    try:
        raw = packed(record)
        saved = context["caller"].write_new(directory / (phase + ".json"), raw)
    except BaseException as error:
        first = keep(first, error, "Complete original service operation receipt retention")
        raise first
    return dict(record, worker_receipt=dict(path=str(directory / (phase + ".json")), **saved))


def worker(phase, evidence, product, helpers, control_commit, driver, native_control, current):
    require(phase in PHASES and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode == 1,
            "The exact service worker requires its literal phase and isolated interpreter.")
    context = admit(phase, evidence, product, helpers, control_commit, driver, native_control, current)
    directory = context["evidence"] / "owned-service"
    request_path = directory / (phase + ".request.json")
    request_raw = native_control.original(request_path, MAX_REQUEST)
    request = native_control.decode(request_raw)
    require(same(request, _operation_request(context, phase, request.get("deadline"), context["live_audio_raw"])),
            "The actual service worker request differs from independently admitted originals.")
    clock = system_clock(context)
    deadline = SharedWindow(context["core"].Deadline(clock, request["deadline"], phase),
                            OuterWindow(clock, context["outer_spec"]["deadline"]))
    first, result, claim_raw = None, None, None
    try:
        with ExitStack() as retained:
            try:
                hold_sources(retained, context, request["executable"])
                recheck(context)
                deadline.check()
                claim = dict(schema="resonance-owned-vbcable-service-claim/1", phase=phase,
                    request=digest(request_raw), pid=os.getpid(), deadline=request["deadline"],
                    qpc_ticks=deadline.check(), native_calls_started=False)
                claim_raw = packed(claim, 4096)
                # This fixed, exclusive original is never removed or reused.
                # The parent receipt embeds its complete bytes losslessly.
                context["caller"].write_new(directory / (phase + ".claim.json"), claim_raw)
                deadline.check()
                advapi, cfgmgr = service_libraries(context)
                native = context["core"].Native(advapi, cfgmgr, deadline, C.get_last_error)
                try:
                    result = context["core"].perform(native, phase, context["service_target"],
                                                     baseline=context.get("baseline"))
                except BaseException as error:
                    result = getattr(error, "_owned_service_result", None)
                    raise
                if result["error"] is not None:
                    first = ValueError(result["error"])
                    for note in result["secondary_notes"]:
                        first.add_note(note)
                recheck(context)
                require(native_control.original(request_path, MAX_REQUEST) == request_raw,
                        "The exact service request changed after the native operation.")
                if first is None:
                    require_complete_api(result, phase, context["service_target"], request["deadline"],
                        context["core"], baseline=context.get("baseline"))
                    deadline.check()
            except BaseException as error:
                first = keep(first, error, "Service API before retained original/source close")
    except BaseException as error:
        first = keep(first, error, "Service API retained source close")
    output = dict(schema="resonance-owned-vbcable-service-output/2", phase=phase,
        runtime=context["runtime_entry"]["runtime"], runtime_image=context["runtime_image"],
        request=digest(request_raw), claim=digest(claim_raw) if claim_raw is not None else None,
        native_result=result, error=None if first is None else type(first).__name__ + ": " + str(first),
        secondary_notes=list(getattr(first, "__notes__", ())) if first is not None else [])
    try:
        raw = packed(output, MAX_STREAM)
        require(sys.stdout.buffer.write(raw) == len(raw), "The complete original service worker write was short.")
        sys.stdout.buffer.flush()
    except BaseException as error:
        first = keep(first, error, "Original service worker output retention")
    if first is not None:
        raise first
    return 0


def _phase_original(context, phase, operation):
    raw = _read(context, PHASE_NAMES[phase] + ".json")
    value = context["native_control"].decode(raw)
    expected = "COMPLETE_BASELINE" if phase == "baseline" else "READY_FOR_ORIGINAL_ABSENCE_GATE"
    context["setup"]._phase(value, PHASE_NAMES[phase], (expected,), context["driver"],
        context["control_commit"], os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"],
        context["family_settlement"], context["product_owners"])
    require(same(value.get("owned_service_observation"), operation),
            "The exact service phase differs from the independently read original operation.")
    return dict(path=str(context["evidence"] / (PHASE_NAMES[phase] + ".json")), **digest(raw))


def require_audio_finish(context, finalized, final_phase):
    """The API result never substitutes for the original package/key absence."""
    audio, initial = context["live_audio"], context["native_control"].decode(context["initial_audio_raw"])
    deadline, outer = context["deadline"], context["outer_spec"]["deadline"]
    require(audio.get("cleanup") == "PASS" and "cleanup_error" not in audio
            and "cleanup_phase_failure" not in audio and same(audio["ownership"], initial["ownership"])
            and deadline["frequency"] == outer["frequency"]
            and outer["started_ticks"] <= deadline["started_ticks"] < deadline["deadline_ticks"],
            "The complete original audio cleanup is not an error-free owned absence result.")
    baseline = context["baseline_record"]
    baseline_phase = dict(path=str(context["evidence"] / (PHASE_NAMES["baseline"] + ".json")),
        **digest(context["originals"][PHASE_NAMES["baseline"] + ".json"][0]))
    require(same(audio.get("service_baseline"), dict(phase_receipt=baseline_phase,
        status="COMPLETE_BASELINE", ordinary_cleanup_admission=ALLOW_ORDINARY,
        worker_receipt=baseline["worker_receipt"])),
        "The audio receipt changed its complete baseline or its original owner receipt.")
    native = finalized["native_result"]
    require(same(audio.get("service_finalization"), dict(phase_receipt=final_phase,
        status="READY_FOR_ORIGINAL_ABSENCE_GATE", worker_receipt=finalized["worker_receipt"],
        disposition=native["disposition"], delete_calls=native["delete_calls"])),
        "The audio receipt substituted a label for the actual single service operation.")
    require(baseline["family_settled_clock"]["ticks"] <= deadline["started_ticks"],
            "The baseline worker was still active after the original package-removal return.")
    settlement = audio.get("cleanup_registry_settlement")
    require(type(settlement) is dict and set(settlement) ==
            {"schema", "status", "maximum_seconds", "maximum_observations", "elapsed_seconds",
             "observations", "deadline", "additional_removal", "scope"}
            and type(settlement["schema"]) is int and settlement["schema"] == 1
            and settlement["status"] == "OBSERVED_ABSENCE"
            and type(settlement["maximum_seconds"]) is int and settlement["maximum_seconds"] == 15
            and type(settlement["maximum_observations"]) is int and settlement["maximum_observations"] == 64
            and same(settlement["deadline"], deadline)
            and settlement["additional_removal"] == "SEPARATELY_RECORDED_EXACT_SERVICE_FINALIZATION"
            and settlement["scope"] == "EXACT_PREVIOUSLY_OWNED_SERVICE_AND_SOFTWARE_KEYS",
            "The original strict absence poll changed its scope, count or single shared deadline.")
    observations = settlement["observations"]
    require(type(observations) is list and 1 <= len(observations) <= 64,
            "The complete original strict absence observations are missing or oversized.")
    previous = finalized["family_settled_clock"]["ticks"]
    for number, row in enumerate(observations):
        require(type(row) is dict and set(row) ==
                {"elapsed_seconds", "service_key_present", "software_key_present", "qpc_ticks"}
                and type(row["qpc_ticks"]) is int
                and max(previous, deadline["started_ticks"]) <= row["qpc_ticks"] < deadline["deadline_ticks"]
                and row["qpc_ticks"] < outer["deadline_ticks"]
                and type(row["service_key_present"]) is bool and type(row["software_key_present"]) is bool
                and type(row["elapsed_seconds"]) in (int, float) and math.isfinite(row["elapsed_seconds"])
                and math.isclose(row["elapsed_seconds"],
                    (row["qpc_ticks"] - deadline["started_ticks"]) / deadline["frequency"],
                    rel_tol=0, abs_tol=1e-9),
                "An actual absence observation is malformed, reordered or outside the inherited deadline.")
        absent = row["service_key_present"] is False and row["software_key_present"] is False
        require(absent is (number == len(observations) - 1),
                "The absence poll omitted its first observed absence or never reached absence.")
        previous = row["qpc_ticks"]
    require(type(settlement["elapsed_seconds"]) in (int, float)
            and math.isfinite(settlement["elapsed_seconds"])
            and settlement["elapsed_seconds"] == observations[-1]["elapsed_seconds"],
            "The strict absence summary differs from its last complete original observation.")
    final = audio.get("cleanup_final_absence")
    require(type(final) is dict and set(final) ==
            {"published_inf", "matching_packages", "service_key_present", "software_key_present",
             "qpc_ticks", "frequency"}
            and final["published_inf"] == audio["ownership"]["package"]["published_inf"]
            and type(final["matching_packages"]) is int and final["matching_packages"] == 0
            and final["service_key_present"] is False and final["software_key_present"] is False
            and type(final["frequency"]) is int and final["frequency"] == deadline["frequency"]
            and type(final["qpc_ticks"]) is int
            and previous <= final["qpc_ticks"] < min(deadline["deadline_ticks"], outer["deadline_ticks"]),
            "The fresh final package/service/software reads did not complete before both original deadlines.")
    return dict(status="OBSERVED_ORIGINAL_PACKAGE_AND_EXACT_KEYS_ABSENT",
        original_audio=digest(context["live_audio_raw"]), registry_observations=len(observations),
        final_qpc_ticks=final["qpc_ticks"], deadline=deadline, final_absence=final)


def completed_cleanup(context):
    finalized = original_operation(context, "finalize")
    phase = _phase_original(context, "finalize", finalized)
    absence = require_audio_finish(context, finalized, phase)
    return dict(baseline_worker=context["baseline_record"]["worker_receipt"],
        finalize_worker=finalized["worker_receipt"], finalize_phase=phase,
        finalizer_family_settled_clock=finalized["family_settled_clock"], absence=absence)


def _recheck_outer_inputs(context):
    # Only the one deliberate audio receipt may change inside the owned PS
    # successor. Every other retained admission original remains byte-exact.
    require("nvda-audio.json" in context["originals"]
            and context["originals"]["nvda-audio.json"][0] == context["initial_audio_raw"],
            "The outer cleanup did not retain its original pre-removal audio.")
    originals = {name: value for name, value in context["originals"].items() if name != "nvda-audio.json"}
    recheck(dict(context, originals=originals))


def require_outer_execution(record, request_raw, request, streams, audio_raw, context, completed):
    require(type(record) is dict and record.get("schema") == "resonance-owned-vbcable-cleanup-owner/1"
            and record.get("status") == "COMPLETE_OWNED_CLEANUP"
            and same(record.get("binding"), _binding(context)) and same(record.get("request"), request)
            and same(record.get("request_file"), dict(path="cleanup.request.json", **digest(request_raw)))
            and record.get("family_settlement") == "SETTLED"
            and type(record.get("attempts")) is int and record["attempts"] == 1
            and type(record.get("owned_pid")) is int and 0 < record["owned_pid"] <= 0xFFFFFFFF
            and type(record.get("exit_code")) is int and record["exit_code"] == 0
            and type(record.get("settled_exit_code")) is int and record["settled_exit_code"] == 0
            and same(record.get("process_family_sources"), list(context["family"].records))
            and record.get("original_receipts_rechecked") is True
            and record.get("error") is None and record.get("secondary_notes") == []
            and same(record.get("completed_cleanup"), completed)
            and same(record.get("final_audio"), dict(path="cleanup.final-audio.json", **digest(audio_raw)))
            and audio_raw == context["live_audio_raw"],
            "The actual outer cleanup owner did not finish with all exact originals and owners.")
    require(same(request, context["outer_spec"]), "The outer request no longer matches the original fixed operation.")
    executable_raw = context["native_control"].original(context["powershell"], 8 * 1024 * 1024)
    require(same(record.get("system_executable"), dict(path=str(context["powershell"]), **digest(executable_raw))),
            "The actual retained PowerShell executable changed.")
    for name, leaf, maximum in (("stdout", "cleanup.txt", MAX_JSON),
                                ("stderr", "owned-service/cleanup.stderr.bin", MAX_STREAM)):
        raw = streams.get(name)
        require(type(raw) is bytes and len(raw) <= maximum and record.get(name + "_complete") is True
                and same(record.get(name + "_original"), dict(path=leaf, **digest(raw)))
                and same(record.get(name), dict(observed_total_bytes=len(raw), retained_bytes=len(raw),
                                               **digest(raw), complete=True)),
                "The complete original outer cleanup stream or its actual byte count changed.")
    require(streams["stderr"] == b"", "The successful outer cleanup wrote unexpected stderr.")
    window = record.get("family_settled_clock")
    deadline, outer = context["deadline"], context["outer_spec"]["deadline"]
    require(type(window) is dict and set(window) == {"ticks", "within_deadline"}
            and type(window["ticks"]) is int and window["within_deadline"] is True
            and completed["absence"]["final_qpc_ticks"] <= window["ticks"] <
                min(deadline["deadline_ticks"], outer["deadline_ticks"]),
            "The actual whole cleanup family settled after its original package/outer deadline.")
    return record


def require_parent_completion(record, context):
    parent, family = record.get("parent_completed_clock"), record["family_settled_clock"]
    deadline, outer = context["deadline"], context["outer_spec"]["deadline"]
    require(type(parent) is dict and set(parent) == {"ticks", "within_deadline"}
            and type(parent["ticks"]) is int and parent["within_deadline"] is True
            and family["ticks"] <= parent["ticks"] < min(deadline["deadline_ticks"], outer["deadline_ticks"]),
            "The parent cleanup readmission did not finish within both original windows.")
    return record


def require_outer_owner(record, request_raw, request, streams, audio_raw, context, completed):
    require_outer_execution(record, request_raw, request, streams, audio_raw, context, completed)
    return require_parent_completion(record, context)


def cleanup(evidence, product, helpers, control_commit, driver, native_control, current):
    context = admit("cleanup", evidence, product, helpers, control_commit, driver, native_control, current)
    clock = system_clock(context)
    deadline = OuterWindow(clock, context["outer_spec"]["deadline"])
    request, request_raw = context["outer_spec"], packed(context["outer_spec"], MAX_REQUEST)
    directory = context["evidence"] / "owned-service"
    record = dict(schema="resonance-owned-vbcable-cleanup-owner/1", status="FAIL",
        binding=_binding(context), request=request, error=None, secondary_notes=[],
        original_receipts_rechecked=False, process_family_sources=list(context["family"].records),
        cleanup_acceptance="NOT_ESTABLISHED")
    first, streams, final_audio, finished = None, {}, None, None
    try:
        # Exclusive directory/request creation supplies the one outer attempt.
        directory.mkdir()
        context["caller"].write_new(directory / "cleanup.audio.json", context["initial_audio_raw"])
        record["request_file"] = dict(path="cleanup.request.json",
            **context["caller"].write_new(directory / "cleanup.request.json", request_raw))
        with ExitStack() as retained:
            try:
                record["system_executable"] = hold_sources(retained, context, context["powershell"])
                recheck(context)
                streams, first = execute_owned([str(context["powershell"]), *request["arguments"]],
                    directory / "cleanup-work", context["family"], context["diagnostic"], record,
                    deadline, stream_cap=MAX_JSON)
                require(record.get("family_settlement") == "SETTLED",
                        "The whole explicit cleanup child family is not positively settled.")
                if first is None and record.get("exit_code") != 0:
                    first = ValueError("The exact owned cleanup child exited " + str(record.get("exit_code")) + ".")
                _recheck_outer_inputs(context)
                require(native_control.original(directory / "cleanup.request.json", MAX_REQUEST) == request_raw,
                        "The retained outer cleanup request changed during its actual owned child.")
                record["original_receipts_rechecked"] = True
            except BaseException as error:
                first = keep(first, error, "Outer cleanup before retained original/source close")
    except BaseException as error:
        first = keep(first, error, "Outer cleanup retained source/original close")
    # Keep exact returned bytes even on FAIL, including a partial/failed service
    # phase. No missing baseline, handoff or positive family is synthesized.
    try:
        final_audio = native_control.original(context["evidence"] / "nvda-audio.json", MAX_JSON)
        record["final_audio"] = dict(path="cleanup.final-audio.json",
            **context["caller"].write_new(directory / "cleanup.final-audio.json", final_audio))
        actual = native_control.decode(final_audio)
        if actual.get("cleanup_error") is not None:
            record["audio_first_error"] = actual["cleanup_error"]
            if first is None:
                first = ValueError(str(actual["cleanup_error"]))
            else:
                first.add_note("Original audio cleanup failure: " + str(actual["cleanup_error"]))
    except BaseException as error:
        first = keep(first, error, "Complete original final audio retention")
    for name, path, cap in (("stdout", context["evidence"] / "cleanup.txt", MAX_JSON),
                            ("stderr", directory / "cleanup.stderr.bin", MAX_STREAM)):
        try:
            raw = streams.get(name, b"")
            require(type(raw) is bytes and len(raw) <= cap, "A complete cleanup stream exceeded its fixed bound.")
            saved = context["caller"].write_new(path, raw)
            record[name + "_original"] = dict(path=path.relative_to(context["evidence"]).as_posix(), **saved)
            if name not in streams:
                record[name + "_complete"] = False
        except BaseException as error:
            first = keep(first, error, "Original complete cleanup stream retention")
    if first is None:
        try:
            # This fresh context independently reads the old ownership/ordinary
            # command originals and both exact service worker/phase receipts.
            finished = admit("readmission", evidence, product, helpers, control_commit, driver, native_control, current)
            complete = completed_cleanup(finished)
            record.update(status="COMPLETE_OWNED_CLEANUP", completed_cleanup=complete)
            require_outer_execution(record, request_raw, request, streams, final_audio, finished, complete)
            recheck(finished)
            # Capture completion only AFTER the last executable/original read
            # and every parent admission predicate. The remaining check is pure.
            tick = deadline.check()
            record["parent_completed_clock"] = dict(ticks=tick,
                within_deadline=finished["deadline"]["started_ticks"] <= tick < finished["deadline"]["deadline_ticks"])
            require_parent_completion(record, finished)
            record["cleanup_acceptance"] = "ORIGINAL_ABSENCE_AND_ALL_OWNERS_SETTLED"
        except BaseException as error:
            first = error
    if first is not None:
        record.update(status="FAIL", cleanup_acceptance="NOT_ESTABLISHED",
            error=type(first).__name__ + ": " + str(first),
            secondary_notes=list(getattr(first, "__notes__", ())))
    try:
        saved = context["caller"].write_new(directory / "cleanup.owner.json", packed(record))
    except BaseException as error:
        first = keep(first, error, "Complete outer cleanup owner receipt retention")
        raise first
    return dict(record, owner_receipt=dict(path=str(directory / "cleanup.owner.json"), **saved))


def verify_cleanup(evidence, product, helpers, control_commit, driver, native_control, current):
    context = admit("readmission", evidence, product, helpers, control_commit, driver, native_control, current)
    completed = completed_cleanup(context)
    request_raw = context["outer_request_raw"]
    record_raw = _read(context, "owned-service/cleanup.owner.json")
    record = native_control.decode(record_raw)
    audio_raw = _read(context, "owned-service/cleanup.final-audio.json")
    streams = dict(stdout=_read(context, "cleanup.txt", MAX_JSON, True),
                   stderr=_read(context, "owned-service/cleanup.stderr.bin", MAX_STREAM, True))
    require_outer_owner(record, request_raw, context["outer_spec"], streams, audio_raw, context, completed)
    require(record.get("cleanup_acceptance") == "ORIGINAL_ABSENCE_AND_ALL_OWNERS_SETTLED",
            "The completed cleanup parent did not admit its original absence and all actual owners.")
    result = dict(record, owner_receipt=dict(path=str(context["evidence"] / "owned-service/cleanup.owner.json"),
                                            **digest(record_raw)))
    phase_raw = _read(context, "owned-endpoint-cleanup.json")
    phase = native_control.decode(phase_raw)
    context["setup"]._phase(phase, "owned-endpoint-cleanup", ("COMPLETE_OWNED_CLEANUP",), driver,
        control_commit, os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"],
        context["family_settlement"], context["product_owners"])
    require(same(phase.get("owned_endpoint_cleanup"), result),
            "The final cleanup phase differs from its complete original outer owner receipt.")
    recheck(context)
    return dict(status="ORIGINAL_ABSENCE_AND_ALL_OWNERS_SETTLED", owner=result["owner_receipt"],
        phase=dict(path="owned-endpoint-cleanup.json", **digest(phase_raw)), completed_cleanup=completed)
