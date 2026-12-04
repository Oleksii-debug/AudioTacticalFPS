"""Finite SCM operations for one independently admitted, newly owned VBCABLE service.

This module has no command-line entry and grants no ownership by itself. The
explicit cleanup receiver must first admit the current attempt, original absent
state, exact device/package ownership, completed source gates and settled owners.
It retains the complete baseline and result before the original absence gate.

No stop, configuration change, privilege adjustment, registry write, reboot,
device creation or recursive adoption is performed. DeleteService is called at
most once, on the same handle whose complete configuration and STOPPED status
were just checked. A successful/1072 return is never a cleanup PASS.
"""
from __future__ import annotations

import base64
import ctypes as C
from hashlib import sha256
import json
import os
import re

SERVICE = "VBAudioVACMME"
SC_MANAGER_CONNECT = 0x0001
SERVICE_QUERY_CONFIG, SERVICE_QUERY_STATUS = 0x0001, 0x0004
SERVICE_ENUMERATE_DEPENDENTS, DELETE = 0x0008, 0x00010000
READ_RIGHTS = SERVICE_QUERY_CONFIG | SERVICE_QUERY_STATUS | SERVICE_ENUMERATE_DEPENDENTS
FINAL_RIGHTS = READ_RIGHTS | DELETE
SERVICE_KERNEL_DRIVER, SERVICE_STOPPED, SERVICE_RUNNING = 1, 1, 4
SERVICE_STATE_ALL, SC_STATUS_PROCESS_INFO = 3, 0
ERROR_SERVICE_DOES_NOT_EXIST, ERROR_SERVICE_MARKED_FOR_DELETE = 1060, 1072
CM_GETIDLIST_FILTER_SERVICE, CM_GETIDLIST_DONOTGENERATE = 0x00000002, 0x10000040
CM_FLAGS = CM_GETIDLIST_FILTER_SERVICE | CM_GETIDLIST_DONOTGENERATE
CR_SUCCESS, CR_NO_SUCH_DEVNODE = 0, 13
MAX_CONFIG, MAX_DEPENDENTS, MAX_LIST_UNITS = 8192, 64000, 4096
MAX_TARGETS, MAX_CALLS, MAX_RESULT = 4, 32, 256 * 1024
BASELINE_SECONDS, FINAL_SECONDS = 5, 15
U32, U16, HANDLE = C.c_uint32, C.c_uint16, C.c_void_p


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


def packed(value):
    raw = (json.dumps(value, ensure_ascii=True, allow_nan=False,
                      separators=(",", ":")) + "\n").encode("ascii")
    require(len(raw) <= MAX_RESULT, "The complete owned service result exceeds its fixed bound.")
    return raw


def original(raw):
    return dict(bytes=len(raw), sha256=sha256(raw).hexdigest())


def text_units(text):
    require(type(text) is str and "\0" not in text, "A native input contains an embedded terminator.")
    raw = text.encode("utf-16-le", "strict") + b"\0\0"
    return (U16 * (len(raw) // 2)).from_buffer_copy(raw)


def device_key(text):
    require(type(text) is str and 0 < len(text) < 200
            and text.isascii() and all(32 <= ord(c) < 127 for c in text)
            and text.count("\\") >= 2, "An owned device identifier is incomplete.")
    return text.upper()


class QueryConfig(C.Structure):
    _fields_ = [("service_type", U32), ("start_type", U32), ("error_control", U32),
                ("binary", HANDLE), ("group", HANDLE), ("tag", U32),
                ("dependencies", HANDLE), ("start_name", HANDLE), ("display_name", HANDLE)]


class ServiceStatus(C.Structure):
    _fields_ = [(name, U32) for name in (
        "service_type", "current_state", "controls_accepted", "win32_exit_code",
        "service_specific_exit_code", "checkpoint", "wait_hint", "process_id", "service_flags")]


def decode_config_buffer(raw, base):
    require(type(raw) is bytes and len(raw) == MAX_CONFIG
            and type(base) is int and 0 < base < 2**64 - MAX_CONFIG and base % 8 == 0,
            "The original configuration buffer has no complete x64 address provenance.")
    values = QueryConfig.from_buffer_copy(raw)

    def read(pointer, multiple=False, required=False):
        if pointer is None or pointer == 0:
            require(not required, "A required configuration string pointer is NULL.")
            return None
        offset = int(pointer) - base
        require(C.sizeof(QueryConfig) <= offset <= MAX_CONFIG - 2 and offset % 2 == 0,
                "A configuration string pointer escapes its complete owned buffer.")
        units = [int.from_bytes(raw[n:n + 2], "little") for n in range(offset, MAX_CONFIG, 2)]
        strings, start = [], 0
        while True:
            try:
                end = units.index(0, start)
            except ValueError as error:
                raise ValueError("A configuration string has no in-buffer terminator.") from error
            value = b"".join(unit.to_bytes(2, "little") for unit in units[start:end]).decode("utf-16-le", "strict")
            if not multiple:
                return value
            if end == start:
                return strings
            strings.append(value)
            start = end + 1

    return dict(service_type=int(values.service_type), start_type=int(values.start_type),
        error_control=int(values.error_control), binary=read(values.binary, required=True),
        group=read(values.group), tag=int(values.tag), dependencies=read(values.dependencies, True),
        start_name=read(values.start_name), display_name=read(values.display_name))


class QpcClock:
    """One Windows QPC domain, shared with PowerShell Stopwatch ticks/frequency."""
    def __init__(self, kernel):
        self.counter = kernel.QueryPerformanceCounter
        self.counter.argtypes, self.counter.restype = [C.POINTER(C.c_int64)], C.c_int32
        self.frequency_call = kernel.QueryPerformanceFrequency
        self.frequency_call.argtypes, self.frequency_call.restype = [C.POINTER(C.c_int64)], C.c_int32
        frequency = C.c_int64()
        require(self.frequency_call(C.byref(frequency)) != 0 and frequency.value > 0,
                "The current QPC frequency could not be established.")
        self.frequency = frequency.value

    def ticks(self):
        value = C.c_int64()
        require(self.counter(C.byref(value)) != 0 and value.value >= 0,
                "The current QPC counter could not be read.")
        return value.value


class Deadline:
    def __init__(self, clock, value, phase):
        seconds = BASELINE_SECONDS if phase == "baseline" else FINAL_SECONDS
        require(phase in ("baseline", "finalize") and type(value) is dict
                and set(value) == {"clock", "frequency", "started_ticks", "deadline_ticks", "maximum_seconds"}
                and value["clock"] == "WINDOWS_QPC"
                and all(type(value[name]) is int for name in
                        ("frequency", "started_ticks", "deadline_ticks", "maximum_seconds"))
                and value["frequency"] == clock.frequency and value["frequency"] > 0
                and 0 <= value["started_ticks"] <= value["deadline_ticks"] < 2**63
                and value["maximum_seconds"] == seconds
                and value["deadline_ticks"] - value["started_ticks"] == seconds * value["frequency"],
                "The service operation does not carry the exact original QPC deadline.")
        self.clock, self.value = clock, dict(value)
        self.check()

    def check(self):
        tick = self.clock.ticks()
        require(type(tick) is int and self.value["started_ticks"] <= tick < self.value["deadline_ticks"],
                "The original owned-service deadline expired or its clock changed.")
        return tick

    def observe(self):
        tick = self.clock.ticks()
        require(type(tick) is int and tick >= self.value["started_ticks"],
                "The service clock moved before its admitted start.")
        return dict(ticks=tick, within_deadline=tick < self.value["deadline_ticks"])


class Native:
    """Explicit Windows ABI. Fixtures supply ordinary ctypes callbacks only."""
    def __init__(self, advapi, cfgmgr, deadline, last_error):
        self.deadline, self.last_error = deadline, last_error
        self.trace, self.acquired, self.closed, self.close_attempted = [], {}, {}, set()
        signatures = {
            "OpenSCManagerW": (advapi, [HANDLE, HANDLE, U32], HANDLE),
            "OpenServiceW": (advapi, [HANDLE, C.POINTER(U16), U32], HANDLE),
            "QueryServiceConfigW": (advapi, [HANDLE, HANDLE, U32, C.POINTER(U32)], C.c_int32),
            "QueryServiceStatusEx": (advapi, [HANDLE, U32, HANDLE, U32, C.POINTER(U32)], C.c_int32),
            "EnumDependentServicesW": (advapi, [HANDLE, U32, HANDLE, U32,
                                               C.POINTER(U32), C.POINTER(U32)], C.c_int32),
            "DeleteService": (advapi, [HANDLE], C.c_int32),
            "CloseServiceHandle": (advapi, [HANDLE], C.c_int32),
            "CM_Get_Device_ID_List_SizeW": (cfgmgr, [C.POINTER(U32), C.POINTER(U16), U32], U32),
            "CM_Get_Device_ID_ListW": (cfgmgr, [C.POINTER(U16), C.POINTER(U16), U32, U32], U32),
            "CM_Locate_DevNodeW": (cfgmgr, [C.POINTER(U32), C.POINTER(U16), U32], U32),
        }
        self.functions = {}
        for name, (library, arguments, result) in signatures.items():
            function = getattr(library, name)
            function.argtypes, function.restype = arguments, result
            self.functions[name] = function

    def call(self, name, args, operands, *, closing=False):
        require(name in self.functions and len(self.trace) < MAX_CALLS - (0 if closing else 2),
                "The fixed owned-service API inventory or call cap differs.")
        if not closing:
            self.deadline.check()
        row = dict(number=len(self.trace), api=name, operands=operands, returned=None,
                   last_error=None, last_error_valid=False, completed=False)
        self.trace.append(row)
        try:
            returned = self.functions[name](*args)
            returned = 0 if returned is None else int(returned)
            row["returned"] = returned
            if returned and name in ("OpenSCManagerW", "OpenServiceW"):
                label = "manager" if name == "OpenSCManagerW" else "service"
                require(label not in self.acquired, "An owned SCM handle was acquired twice.")
                # Register ownership before clock/error observation can fail.
                self.acquired[label] = returned
            if returned and name == "CloseServiceHandle":
                self.closed[operands["owner"]] = operands["handle"]
            if not name.startswith("CM_"):
                row["last_error"] = int(self.last_error())
                row["last_error_valid"] = returned == 0
            row["completed"] = True
            # Resource release is attempted even after expiry. A late release
            # remains explicitly late and cannot authorize the absence gate.
            row["clock"] = self.deadline.observe()
            return returned, row["last_error"] if row["last_error_valid"] else None, row
        except BaseException as error:
            row["error"] = (type(error).__name__ + ": " + str(error))[:2048]
            raise

    def scm(self):
        return self.call("OpenSCManagerW", [None, None, U32(SC_MANAGER_CONNECT)],
                         dict(machine=None, database=None, rights=SC_MANAGER_CONNECT))

    def service(self, manager, finalizing):
        rights = FINAL_RIGHTS if finalizing else READ_RIGHTS
        name = text_units(SERVICE)
        return self.call("OpenServiceW", [HANDLE(manager), name, U32(rights)],
                         dict(manager=manager, service=SERVICE, rights=rights))

    def config(self, service):
        buffer = (C.c_ubyte * MAX_CONFIG)(*([255] * MAX_CONFIG))
        needed = U32(0)
        returned, error, row = self.call("QueryServiceConfigW",
            [HANDLE(service), C.cast(buffer, HANDLE), U32(MAX_CONFIG), C.byref(needed)],
            dict(service_handle=service, buffer_bytes=MAX_CONFIG))
        row["bytes_needed"] = needed.value
        row["bytes_needed_valid"] = returned == 0
        row["buffer_base64"] = base64.b64encode(bytes(buffer)).decode("ascii")
        require(returned != 0, "QueryServiceConfigW failed with error " + str(error) + ".")
        row["buffer_address"] = C.addressof(buffer)
        result = decode_config_buffer(bytes(buffer), row["buffer_address"])
        row["configuration"] = result
        return result

    def status(self, service):
        status, needed = ServiceStatus(), U32(0)
        returned, error, row = self.call("QueryServiceStatusEx",
            [HANDLE(service), U32(SC_STATUS_PROCESS_INFO), C.cast(C.byref(status), HANDLE),
             U32(C.sizeof(status)), C.byref(needed)],
            dict(service_handle=service, info_level=SC_STATUS_PROCESS_INFO, buffer_bytes=C.sizeof(status)))
        row["bytes_needed"], row["bytes_needed_valid"] = needed.value, returned == 0
        row["status"] = {name: int(getattr(status, name)) for name, _ in ServiceStatus._fields_}
        require(returned != 0, "QueryServiceStatusEx failed with error " + str(error) + ".")
        return row["status"]

    def consumers(self):
        name, size = text_units(SERVICE), U32(0)
        returned, _, row = self.call("CM_Get_Device_ID_List_SizeW",
            [C.byref(size), name, U32(CM_FLAGS)], dict(service=SERVICE, flags=CM_FLAGS))
        row["required_utf16_units"] = size.value
        require(returned == CR_SUCCESS and 1 <= size.value <= MAX_LIST_UNITS,
                "The complete service-consumer size is unavailable or exceeds its fixed bound.")
        buffer = (U16 * size.value)(*([0xFFFF] * size.value))
        returned, _, row = self.call("CM_Get_Device_ID_ListW",
            [name, buffer, U32(size.value), U32(CM_FLAGS)],
            dict(service=SERVICE, flags=CM_FLAGS, buffer_utf16_units=size.value))
        raw = bytes(buffer)
        row["buffer_base64"] = base64.b64encode(raw).decode("ascii")
        require(returned == CR_SUCCESS, "The complete service-consumer list was not returned.")
        # SizeW may overestimate; only the complete real MULTI_SZ terminator
        # defines the result. A single initial NUL is the complete empty set.
        units, values, start = list(buffer), [], 0
        while True:
            try:
                end = units.index(0, start)
            except ValueError as error:
                raise ValueError("The service-consumer list has no complete terminator.") from error
            if end == start:
                break
            value = b"".join(unit.to_bytes(2, "little") for unit in units[start:end]).decode("utf-16-le", "strict")
            device_key(value)
            values.append(value)
            require(len(values) <= 16, "The service-consumer list exceeds its fixed record bound.")
            start = end + 1
        require(len({device_key(item) for item in values}) == len(values),
                "The service-consumer list contains duplicate whole device identities.")
        row["devices"], row["used_utf16_units"] = values, end + 1
        return values

    def dependents(self, service):
        buffer = (C.c_ubyte * MAX_DEPENDENTS)()
        needed, count = U32(0), U32(0)
        returned, error, row = self.call("EnumDependentServicesW",
            [HANDLE(service), U32(SERVICE_STATE_ALL), C.cast(buffer, HANDLE), U32(MAX_DEPENDENTS),
             C.byref(needed), C.byref(count)],
            dict(service_handle=service, state=SERVICE_STATE_ALL, buffer_bytes=MAX_DEPENDENTS))
        row["bytes_needed"], row["bytes_needed_valid"] = needed.value, returned == 0
        row["services_returned"] = count.value
        require(returned != 0, "EnumDependentServicesW failed with error " + str(error) + ".")
        require(count.value == 0, "The exact service has another dependent service.")
        return 0

    def absent_nodes(self, targets):
        observations = []
        for target in targets:
            for flags in (0, 1):
                name, devinst = text_units(target), U32(0)
                returned, _, row = self.call("CM_Locate_DevNodeW",
                    [C.byref(devinst), name, U32(flags)], dict(device=target, flags=flags))
                row["devinst_output"] = devinst.value
                observations.append(dict(device=target, flags=flags, returned=returned,
                                         devinst_output=devinst.value))
                require(returned == CR_NO_SUCH_DEVNODE,
                        "An exact previously owned node is present or its absence is unobserved.")
        return observations

    def close(self, handle, label):
        require(label in ("service", "manager") and self.acquired.get(label) == handle
                and label not in self.close_attempted, "Only one exact newly acquired handle may be closed once.")
        self.close_attempted.add(label)
        returned, error, row = self.call("CloseServiceHandle", [HANDLE(handle)],
                                        dict(handle=handle, owner=label), closing=True)
        require(returned != 0, "Closing the exact " + label + " handle failed with error " + str(error) + ".")
        return row


def validate_target(target):
    require(type(target) is dict and set(target) == {"service", "device_id", "children",
            "service_image_raw", "service_type", "service_start", "service_error_control"}
            and target["service"] == SERVICE and type(target["service_type"]) is int
            and target["service_type"] == SERVICE_KERNEL_DRIVER
            and type(target["service_start"]) is int and target["service_start"] == 3
            and type(target["service_error_control"]) is int and target["service_error_control"] == 1,
            "The exact service target differs from the admitted newly owned kernel driver.")
    root = target["device_id"]
    require(type(root) is str and re.fullmatch(r"ROOT\\MEDIA\\[0-9A-Fa-f]{4}", root) is not None,
            "The service target has no exact owned ROOT media identity.")
    children = target["children"]
    require(type(children) is list and len(children) == 3
            and all(type(child) is str and device_key(child).startswith("SWD\\MMDEVAPI\\")
                    for child in children)
            and len({device_key(item) for item in [root, *children]}) == MAX_TARGETS,
            "The service target differs from the three previously admitted endpoint children.")
    image = target["service_image_raw"]
    require(type(image) is str and image.isascii() and len(image) < 1024
            and re.fullmatch(r"\\SystemRoot\\System32\\DriverStore\\FileRepository\\"
                r"vbmmecable64_win10\.inf_amd64_[0-9a-f]{16}\\vbaudio_cable64_win10\.sys", image) is not None,
            "The service image differs from the previously admitted exact DriverStore image.")
    return target


def require_config(config, target, *, baseline=None):
    require(type(config) is dict and set(config) == {"service_type", "start_type", "error_control",
            "binary", "group", "tag", "dependencies", "start_name", "display_name"}
            and all(type(config[name]) is int and 0 <= config[name] < 2**32
                    for name in ("service_type", "start_type", "error_control", "tag"))
            and type(config["binary"]) is str
            and all(config[name] is None or type(config[name]) is str
                    for name in ("group", "start_name", "display_name"))
            and (config["dependencies"] is None or type(config["dependencies"]) is list
                 and all(type(item) is str and item for item in config["dependencies"])),
            "The complete typed service configuration is missing.")
    require(config["service_type"] == target["service_type"]
            and config["error_control"] == target["service_error_control"]
            and config["binary"] == target["service_image_raw"],
            "The SCM configuration differs from the exact owned driver configuration.")
    if baseline is None:
        require(config["start_type"] == target["service_start"],
                "The pre-removal service start configuration differs from the owned original.")
    else:
        expected = dict(baseline, start_type=4)
        require(same(config, expected), "The complete post-removal service configuration changed beyond Start 3 to 4.")


def require_baseline(value, target):
    require(type(value) is dict and value.get("schema") == "resonance-owned-vbcable-service/1"
            and value.get("phase") == "baseline" and value.get("status") == "COMPLETE_BASELINE"
            and same(value.get("target"), target) and value.get("error") is None
            and value.get("all_opened_handles_closed") is True
            and value.get("completed_within_deadline") is True
            and value.get("handle_closes_within_deadline") is True
            and type(value.get("delete_calls")) is int and value["delete_calls"] == 0
            and type(value.get("configuration")) is dict,
            "The service finalizer has no complete current-attempt baseline.")
    require_config(value["configuration"], target)
    require(value.get("consumers") == [target["device_id"]]
            and value.get("dependent_services") == 0,
            "The baseline does not establish the single owned service consumer.")
    status = value.get("service_status")
    require(type(status) is dict and set(status) == {name for name, _ in ServiceStatus._fields_}
            and all(type(item) is int and 0 <= item < 2**32 for item in status.values())
            and status.get("service_type") == SERVICE_KERNEL_DRIVER
            and status.get("current_state") in (SERVICE_STOPPED, SERVICE_RUNNING),
            "The baseline contains no complete stable kernel-service status.")
    return value


def perform(native, phase, target, *, baseline=None):
    """API core. Only the separately admitted receiver may call this in Windows."""
    validate_target(target)
    require(phase in ("baseline", "finalize"), "The fixed service phase differs.")
    if phase == "finalize":
        require_baseline(baseline, target)
    require(native.trace == [] and native.acquired == {} and native.closed == {}, "A service operation cannot reuse a prior API owner.")
    require(native.deadline.value["maximum_seconds"] ==
            (BASELINE_SECONDS if phase == "baseline" else FINAL_SECONDS),
            "The API core does not carry its original phase deadline.")
    result = dict(schema="resonance-owned-vbcable-service/1", phase=phase, status="FAIL",
        target=target, deadline=native.deadline.value, configuration=None, service_status=None,
        consumers=None, dependent_services=None, exact_node_absence=None,
        disposition="NOT_ATTEMPTED", delete_calls=0, all_opened_handles_closed=False,
        completed_within_deadline=False, handle_closes_within_deadline=False, absence_gate_authorized=False,
        cleanup_acceptance="NOT_ESTABLISHED", trace=native.trace, error=None, secondary_notes=[])
    manager = service = 0
    opened, closed, first = [], [], None
    try:
        # For an already absent service, all non-SCM consumer predicates still
        # precede the 1060 observation. No STOPPED/configuration is invented.
        if phase == "finalize":
            result["consumers"] = native.consumers()
            require(result["consumers"] == [], "Another installed device still consumes the exact service.")
            result["exact_node_absence"] = native.absent_nodes([target["device_id"], *target["children"]])
        manager, error, _ = native.scm()
        require(manager != 0, "OpenSCManagerW failed with error " + str(error) + ".")
        opened.append("manager")
        service, error, _ = native.service(manager, phase == "finalize")
        if service == 0:
            require(phase == "finalize" and error == ERROR_SERVICE_DOES_NOT_EXIST,
                    "OpenServiceW failed with error " + str(error) + ".")
            result["disposition"] = "SERVICE_ABSENT_OBSERVATION"
        else:
            opened.append("service")
            result["configuration"] = native.config(service)
            require_config(result["configuration"], target,
                           baseline=baseline["configuration"] if phase == "finalize" else None)
            result["service_status"] = native.status(service)
            require(result["service_status"]["service_type"] == SERVICE_KERNEL_DRIVER
                    and result["service_status"]["current_state"] in (
                        (SERVICE_STOPPED,) if phase == "finalize" else (SERVICE_STOPPED, SERVICE_RUNNING)),
                    "The exact kernel service is not in the admitted stable state.")
            result["dependent_services"] = native.dependents(service)
            if phase == "baseline":
                result["consumers"] = native.consumers()
                require(len(result["consumers"]) == 1
                        and device_key(result["consumers"][0]) == device_key(target["device_id"]),
                        "The baseline service has a foreign or incomplete installed consumer.")
                # Preserve the API's original casing in its trace. The target
                # is the original root witness and supplies the baseline key.
                result["consumers"] = [target["device_id"]]
                result["disposition"] = "BASELINE_RECORDED"
            else:
                # Recheck configuration/status on the same still-owned handle
                # immediately before the only permitted mutating API.
                result["configuration_recheck"] = native.config(service)
                require(same(result["configuration_recheck"], result["configuration"]),
                        "The exact service configuration changed during final admission.")
                result["service_status_recheck"] = native.status(service)
                require(result["service_status_recheck"]["service_type"] == SERVICE_KERNEL_DRIVER
                        and result["service_status_recheck"]["current_state"] == SERVICE_STOPPED,
                        "The exact service stopped being STOPPED before deletion.")
                result["consumers_recheck"] = native.consumers()
                require(result["consumers_recheck"] == [],
                        "A new installed consumer appeared before the exact service deletion.")
                result["dependent_services_recheck"] = native.dependents(service)
                result["delete_calls"] = 1
                returned, error, _ = native.call("DeleteService", [HANDLE(service)],
                                                dict(service=SERVICE, service_handle=service, same_open_handle=True))
                require(returned != 0 or error == ERROR_SERVICE_MARKED_FOR_DELETE,
                        "DeleteService failed with error " + str(error) + ".")
                result["disposition"] = ("DELETE_REQUEST_RECORDED" if returned != 0
                                         else "ALREADY_MARKED_OBSERVATION")
    except BaseException as error:
        first = error
    finally:
        # Never let deadline expiry skip resource release, and never relabel a
        # failed/late close as a positively completed within-budget close.
        opened = [label for label in ("manager", "service") if label in native.acquired]
        for label in ("service", "manager"):
            handle = native.acquired.get(label, 0)
            if handle:
                try:
                    native.close(handle, label)
                except BaseException as error:
                    first = keep(first, error, "Exact owned SCM handle close")
        closed = [label for label in ("service", "manager")
                  if label in native.acquired and native.closed.get(label) == native.acquired[label]]
        result["opened_handles"], result["positively_closed_handles"] = opened, closed
        close_rows = [row for row in native.trace if row["api"] == "CloseServiceHandle"]
        result["handle_closes_within_deadline"] = len(close_rows) == len(opened) and all(
            row.get("returned") != 0 and row.get("clock", {}).get("within_deadline") is True
            for row in close_rows)
        result["all_opened_handles_closed"] = len(opened) == len(closed)
        try:
            native.deadline.check()
            result["completed_within_deadline"] = True
        except BaseException as error:
            first = keep(first, error, "Original service deadline after owned close")
    if first is None:
        result["status"] = "COMPLETE_BASELINE" if phase == "baseline" else "READY_FOR_ORIGINAL_ABSENCE_GATE"
        result["absence_gate_authorized"] = phase == "finalize"
    else:
        result["error"] = type(first).__name__ + ": " + str(first)
        result["secondary_notes"] = list(getattr(first, "__notes__", ()))
    try:
        packed(result)
    except BaseException as error:
        first = keep(first, error, "Complete owned service result packing")
        first._owned_service_result = result
        raise first
    return result
