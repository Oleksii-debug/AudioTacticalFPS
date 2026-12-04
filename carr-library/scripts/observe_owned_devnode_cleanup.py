"""Bounded read-only devnode states for one already-owned cleanup attempt.

The original pnputil relations bytes define every selectable device identity.
Only CM NORMAL/PHANTOM lookups, immediate relations, ID and status reads exist.
A separate retained query family bounds native calls; no caller-selected device,
recursive adoption, removal, CANCELREMOVE or service/registry mutation exists.
"""
from __future__ import annotations

from contextlib import ExitStack
import ctypes as C
from hashlib import sha256
import json
import math
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import sys
import time

OBSERVER_PATH = "carr-library/scripts/observe_owned_devnode_cleanup.py"
CONTROLLER_PATH = "carr-library/scripts/qualify_current_product_nvda.py"
DIAGNOSTIC_PATH = "carr-library/scripts/observe_owned_endpoint_cleanup.py"
DIAGNOSTIC_BLOB = "ee5d30ecf35b5debf359e0d780f77c15f731f694"
SETUPAPI_PATH = "carr-library/scripts/observe_owned_setupapi_removal.py"
SETUPAPI_BLOB = "0a85351093936a5f0d0a396471e8cac92c56a7c4"
BEFORE, AFTER = "devnodes-before-removal", "devnodes-after-refusal"
MODES = (BEFORE, AFTER)
MAX_RESULT, MAX_ID, MAX_CHILDREN, MAX_CALLS = 65536, 512, 8, 128
SECONDS = 5.0
CR_SUCCESS, CR_NO_SUCH_DEVNODE = 0, 0x0D
NORMAL, PHANTOM, DN_HAS_PROBLEM = 0, 1, 0x400
LIMITS = dict(maximum_children=MAX_CHILDREN, maximum_targets=MAX_CHILDREN + 1,
    maximum_id_utf16_units=MAX_ID, maximum_native_calls=MAX_CALLS,
    maximum_result_bytes=MAX_RESULT, timeout_seconds=SECONDS, maximum_attempts=1)
API_NAMES = ("CM_Locate_DevNodeW", "CM_Get_Device_IDW", "CM_Get_DevNode_Status",
             "CM_Get_Parent", "CM_Get_Child", "CM_Get_Sibling")
ROOT_ID = re.compile(r"ROOT\\MEDIA\\[0-9A-Fa-f]{4}")
CHILD_ID = re.compile(
    r"SWD\\MMDEVAPI\\\{0\.0\.[01]\.00000000\}\.\{"
    r"[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}")


def require(value, message):
    if not value:
        raise ValueError(message)


def same(left, right):
    return json.dumps(left, sort_keys=True, allow_nan=False) == json.dumps(
        right, sort_keys=True, allow_nan=False)


def device_id_key(value):
    """Compare one whole bounded ASCII ID while retaining every original spelling."""
    require(type(value) is str and 0 < len(value) < MAX_ID
            and all(32 <= ord(char) < 127 for char in value),
            "A device identity comparison requires one complete bounded literal ASCII string.")
    return value.casefold()


def digest(raw):
    return dict(bytes=len(raw), sha256=sha256(raw).hexdigest())


def keep(first, error, label):
    if first is None:
        return error
    if error is not first and len(getattr(first, "__notes__", ())) < 16:
        first.add_note(label + ": " + type(error).__name__ + ": " + str(error)[:512])
    return first


def packed(value):
    raw = (json.dumps(value, ensure_ascii=True, allow_nan=False,
                      separators=(",", ":")) + "\n").encode("ascii")
    require(len(raw) <= MAX_RESULT, "The complete devnode original exceeds its fixed byte bound.")
    return raw


def target_ids(value):
    require(type(value) is list and 1 <= len(value) <= MAX_CHILDREN + 1
            and all(type(item) is str and len(item) < MAX_ID for item in value)
            and ROOT_ID.fullmatch(value[0]) is not None
            and all(CHILD_ID.fullmatch(item) is not None for item in value[1:])
            and len({device_id_key(item) for item in value}) == len(value),
            "Only the exact bounded root and distinct original immediate MMDEVAPI identities are admitted.")
    return list(value)


def relation_targets(raw, device, published_inf):
    """Read the one complete English record actually emitted by this producer.

    Unknown/localized framing is unobserved. No text search for arbitrary device
    IDs, inferred GUID, partial prefix, or additional record can select a target.
    """
    require(type(raw) is bytes and 0 < len(raw) <= MAX_RESULT,
            "A complete bounded original relations stream is required.")
    text = raw.decode("ascii", "strict")
    require("\0" not in text and "\r" not in text.replace("\r\n", ""),
            "The original relations framing contains invalid control characters.")
    normalized = text.replace("\r\n", "\n")
    require(normalized.endswith("\n\n"), "The complete relations record terminator is missing.")
    lines = normalized.split("\n")
    require(len(lines) <= 32 and lines[0] == "Microsoft PnP Utility"
            and all(len(line) <= 1024 for line in lines),
            "Only one bounded complete original PnP Utility record is admitted.")
    labels = ("Instance ID", "Device Description", "Class Name", "Class GUID",
              "Manufacturer Name", "Status", "Driver Name", "Parent", "Children")
    fields, children, in_children = {}, [], False
    for line in lines[1:]:
        if not line.strip():
            continue
        match = re.fullmatch(r"([A-Za-z ]{1,32}):[ \t]*(.*)", line)
        if match is not None:
            name, value = match.groups()
            require(not in_children and name in labels and name not in fields
                    and all(32 <= ord(char) < 127 for char in value),
                    "The relations original has another record or an unknown/repeated field.")
            fields[name] = value.strip()
            if name == "Children":
                in_children = True
                if fields[name]:
                    children.append(fields[name])
        else:
            require(in_children and line[:1] in (" ", "\t") and line.strip(),
                    "A relations continuation is outside the one original child list.")
            children.append(line.strip())
        require(len(children) <= MAX_CHILDREN, "The immediate original child list exceeds its cap.")
    require(set(fields) == set(labels)
            and device_id_key(fields["Instance ID"]) == device_id_key(device)
            and fields["Driver Name"] == published_inf and fields["Class Name"] == "MEDIA"
            and fields["Class GUID"].lower() == "{4d36e96c-e325-11ce-bfc1-08002be10318}"
            and device_id_key(fields["Parent"]) == device_id_key(r"HTREE\ROOT\0"),
            "The complete relations record differs from the admitted owned root/package.")
    return target_ids([device, *children])


def windows_root(value):
    require(type(value) is str and 0 < len(value) <= 260 and "\0" not in value
            and PureWindowsPath(value).is_absolute()
            and re.fullmatch(r"[A-Za-z]:", PureWindowsPath(value).drive) is not None
            and not any(part in (".", "..") for part in value.replace("/", "\\").split("\\"))
            and type(os.environ.get("SystemRoot")) is str
            and PureWindowsPath(value) == PureWindowsPath(os.environ["SystemRoot"]),
            "The DLL root must be the one original local Windows directory.")
    return value


class NativeApi:
    """Actual ctypes signatures; an inert DLL boundary is used by source tests."""
    def __init__(self, dll, *, clock=time.monotonic):
        self.clock, self.started, self.calls = clock, clock(), []
        require(C.sizeof(C.c_uint32) == 4, "CONFIGRET, DEVINST and ULONG require 32-bit operands.")
        u, p = C.c_uint32, C.POINTER(C.c_uint32)
        w = C.POINTER(C.c_wchar)
        signatures = {
            "CM_Locate_DevNodeW": (p, w, u),
            "CM_Get_Device_IDW": (u, w, u, u),
            "CM_Get_DevNode_Status": (p, p, u, u),
            "CM_Get_Parent": (p, u, u),
            "CM_Get_Child": (p, u, u),
            "CM_Get_Sibling": (p, u, u),
        }
        self.functions = {}
        for name in API_NAMES:
            function = getattr(dll, name)
            function.argtypes, function.restype = list(signatures[name]), u
            self.functions[name] = function

    @classmethod
    def system(cls, windows):
        require(os.name == "nt" and sys.platform == "win32" and C.sizeof(C.c_void_p) == 8
                and C.sizeof(C.c_wchar) == 2, "The devnode reader requires the actual x64 Windows ABI.")
        root = Path(windows_root(windows))
        path = root / "System32" / "cfgmgr32.dll"
        for item in (root, path.parent, path):
            info = item.lstat()
            require((stat.S_ISREG(info.st_mode) if item == path else stat.S_ISDIR(info.st_mode))
                    and not stat.S_ISLNK(info.st_mode)
                    and not getattr(info, "st_file_attributes", 0) & 0x400
                    and item.resolve(strict=True) == item,
                    "The configuration-manager DLL and directories must be fixed ordinary system paths.")
        # LOAD_LIBRARY_SEARCH_SYSTEM32; no ambient DLL search directory is added.
        return cls(C.WinDLL(str(path), winmode=0x00000800))

    def call(self, name, operands, *args):
        elapsed = self.clock() - self.started
        require(math.isfinite(elapsed) and 0 <= elapsed <= SECONDS
                and len(self.calls) < MAX_CALLS, "The finite devnode API budget is exhausted.")
        require(name in self.functions, "An unadmitted native API was requested.")
        row = dict(number=len(self.calls), function=name, operands=operands,
                   return_code=None, elapsed_seconds=elapsed)
        self.calls.append(row)
        result = self.functions[name](*args)
        require(type(result) is int and 0 <= result <= 0xFFFFFFFF,
                "A configuration-manager return code is not an unsigned 32-bit value.")
        row["return_code"] = result
        elapsed = self.clock() - self.started
        row["elapsed_seconds"] = elapsed
        require(math.isfinite(elapsed) and 0 <= elapsed <= SECONDS,
                "The finite devnode API call exceeded its deadline.")
        return result

    def locate(self, device, flags):
        require(type(flags) is int and flags in (NORMAL, PHANTOM)
                and type(device) is str and 0 < len(device) < MAX_ID
                and "\0" not in device, "Only literal NORMAL/PHANTOM device lookups are permitted.")
        node, text = C.c_uint32(), C.create_unicode_buffer(device)
        result = self.call("CM_Locate_DevNodeW", dict(device_id=device, flags=flags),
                           C.byref(node), text, C.c_uint32(flags))
        require(result != CR_SUCCESS or node.value != 0, "A successful lookup returned no devnode.")
        return dict(return_code=result, devinst=node.value if result == CR_SUCCESS else None)

    def identify(self, node):
        require(type(node) is int and 0 < node <= 0xFFFFFFFF, "Use one returned local devnode.")
        text = C.create_unicode_buffer(MAX_ID)
        result = self.call("CM_Get_Device_IDW", dict(devinst=node, buffer_units=MAX_ID, flags=0),
                           C.c_uint32(node), text, C.c_uint32(MAX_ID), C.c_uint32(0))
        value = None
        if result == CR_SUCCESS:
            units = list(text)
            require("\0" in units, "The native device identity is unterminated.")
            value = "".join(units[:units.index("\0")])
            require(0 < len(value) < MAX_ID and all(32 <= ord(char) < 127 for char in value),
                    "The native device identity is empty, nonliteral or outside its bound.")
        return dict(return_code=result, device_id=value)

    def status(self, node):
        require(type(node) is int and 0 < node <= 0xFFFFFFFF, "Use one returned local status devnode.")
        flags, problem = C.c_uint32(), C.c_uint32()
        result = self.call("CM_Get_DevNode_Status", dict(devinst=node, flags=0),
                           C.byref(flags), C.byref(problem), C.c_uint32(node), C.c_uint32(0))
        present = result == CR_SUCCESS and bool(flags.value & DN_HAS_PROBLEM)
        return dict(return_code=result, flags=flags.value if result == CR_SUCCESS else None,
                    has_problem=present if result == CR_SUCCESS else None,
                    problem_number=problem.value if present else None)

    def relation(self, name, node):
        require(name in ("CM_Get_Parent", "CM_Get_Child", "CM_Get_Sibling")
                and type(node) is int and 0 < node <= 0xFFFFFFFF,
                "Only a returned local devnode's bounded relation can be queried.")
        related = C.c_uint32()
        result = self.call(name, dict(devinst=node, flags=0),
                           C.byref(related), C.c_uint32(node), C.c_uint32(0))
        require(result != CR_SUCCESS or related.value != 0, "A successful relation returned no devnode.")
        return dict(return_code=result, devinst=related.value if result == CR_SUCCESS else None)


def lookup(api, device, flags, roots, rows, *, is_root):
    row = dict(device_id=device, flags=flags, locate=None, identity=None, status=None, parent=None,
               calls_start=len(api.calls), calls_end=None)
    rows.append(row)
    try:
        row["locate"] = api.locate(device, flags)
        node = row["locate"]["devinst"]
        if node is not None:
            row["identity"] = api.identify(node)
            require(type(row["identity"]) is dict
                    and same(row["identity"], dict(return_code=0, device_id=row["identity"].get("device_id")))
                    and device_id_key(row["identity"]["device_id"]) == device_id_key(device),
                    "The native lookup changed the selected device identity; no further query is admitted.")
            row["status"] = api.status(node)
            if not is_root:
                parent = api.relation("CM_Get_Parent", node)
                known = parent["devinst"] in roots if parent["devinst"] is not None and roots else None
                row["parent"] = dict(parent, is_original_root=known,
                    identity_followed=False)
                # A different parent is recorded as an opaque result, never
                # looked up, traversed, queried for status or adopted as a target.
    finally:
        row["calls_end"] = len(api.calls)
    return row


def collect_native(phase, targets, request_sha256, api):
    targets = target_ids(targets)
    require(phase in MODES and type(request_sha256) is str
            and re.fullmatch(r"[0-9a-f]{64}", request_sha256), "The native request binding is invalid.")
    result = dict(schema="resonance-readonly-owned-devnode-native/1", phase=phase,
        request_sha256=request_sha256, targets=targets, limits=dict(LIMITS),
        endpoint_cleanup_authority="UNCHANGED", system_mutation="NOT_RUN", atomic_snapshot=False,
        status="UNOBSERVED", lookups=[], enumeration=None, api_calls=api.calls, error=None)
    try:
        roots = []
        for flag in ((NORMAL,) if phase == BEFORE else (NORMAL, PHANTOM)):
            row = lookup(api, targets[0], flag, roots, result["lookups"], is_root=True)
            if row["locate"]["devinst"] is not None:
                roots.append(row["locate"]["devinst"])
        if phase == BEFORE:
            require(len(roots) == 1 and result["lookups"][0]["status"]["return_code"] == 0,
                    "The original root has no complete configured baseline.")
        for device in targets[1:]:
            for flag in ((NORMAL,) if phase == BEFORE else (NORMAL, PHANTOM)):
                row = lookup(api, device, flag, roots, result["lookups"], is_root=False)
                if phase == BEFORE:
                    require(row["locate"]["return_code"] == 0 and row["status"]["return_code"] == 0
                            and row["parent"]["return_code"] == 0
                            and row["parent"]["is_original_root"] is True,
                            "An original immediate child lacks its complete configured parent-bound baseline.")
        if phase == BEFORE:
            enumeration = dict(children=[], completed=False, terminal_return_code=None)
            result["enumeration"] = enumeration
            children_by_id = {device_id_key(row["device_id"]): row["locate"]["devinst"]
                              for row in result["lookups"][1:]}
            seen = set()
            current = api.relation("CM_Get_Child", roots[0])
            while current["return_code"] == 0:
                node = current["devinst"]
                require(len(seen) < MAX_CHILDREN and node not in seen,
                        "The immediate child enumeration is cyclic or exceeds its count bound.")
                seen.add(node)
                identity = api.identify(node)
                enumeration["children"].append(dict(devinst=node, identity=identity))
                require(identity["return_code"] == 0
                        and device_id_key(identity["device_id"]) in children_by_id
                        and node == children_by_id[device_id_key(identity["device_id"])],
                        "A child identity or handle differs from its original lookup; it is not adopted.")
                current = api.relation("CM_Get_Sibling", node)
            enumeration["terminal_return_code"] = current["return_code"]
            actual = [device_id_key(item["identity"]["device_id"]) for item in enumeration["children"]]
            require(current["return_code"] == CR_NO_SUCH_DEVNODE and len(actual) == len(set(actual))
                    and set(actual) == set(children_by_id),
                    "The complete native immediate child set differs from the original relations.")
            enumeration["completed"] = True
        result["status"] = "BASELINE_OBSERVED" if phase == BEFORE else "READ_ONLY_RESULTS_RETAINED"
    except BaseException as first:
        result["error"] = (type(first).__name__ + ": " + str(first))[:512]
    packed(result)
    return result


def require_native(value, phase, targets, request_raw, *, baseline=False):
    """A worker stdout is evidence only after complete request/scope validation."""
    require(type(value) is dict and set(value) == {"schema", "phase", "request_sha256", "targets",
        "limits", "endpoint_cleanup_authority", "system_mutation", "atomic_snapshot", "status",
        "lookups", "enumeration", "api_calls", "error"}
        and value["schema"] == "resonance-readonly-owned-devnode-native/1"
        and value["phase"] == phase and value["request_sha256"] == sha256(request_raw).hexdigest()
        and same(value["targets"], target_ids(targets)) and same(value["limits"], LIMITS)
        and value["endpoint_cleanup_authority"] == "UNCHANGED" and value["system_mutation"] == "NOT_RUN"
        and value["atomic_snapshot"] is False, "The native original changed its exact request or authority.")
    complete = "BASELINE_OBSERVED" if phase == BEFORE else "READ_ONLY_RESULTS_RETAINED"
    require(value["status"] in ("UNOBSERVED", complete)
        and ((value["status"] == complete and value["error"] is None) or
             (value["status"] == "UNOBSERVED" and type(value["error"]) is str and 0 < len(value["error"]) <= 512)),
        "A native observation cannot discard its original error.")
    calls = value["api_calls"]
    require(type(calls) is list and len(calls) <= MAX_CALLS, "The native call original exceeds its cap.")
    for number, call in enumerate(calls):
        require(type(call) is dict and set(call) == {"number", "function", "operands", "return_code", "elapsed_seconds"}
            and type(call["number"]) is int and call["number"] == number and call["function"] in API_NAMES
            and type(call["operands"]) is dict and type(call["elapsed_seconds"]) in (int, float)
            and math.isfinite(call["elapsed_seconds"]) and call["elapsed_seconds"] >= 0
            and (call["return_code"] is None or
                 type(call["return_code"]) is int and 0 <= call["return_code"] <= 0xFFFFFFFF),
            "A native call record is malformed.")
        operands = call["operands"]
        if call["function"] == "CM_Locate_DevNodeW":
            require(set(operands) == {"device_id", "flags"} and operands["device_id"] in targets
                    and type(operands["flags"]) is int and operands["flags"] in (NORMAL, PHANTOM),
                    "A native lookup adopted another target or a mutating flag.")
        else:
            expected = {"devinst", "flags", "buffer_units"} if call["function"] == "CM_Get_Device_IDW" else {"devinst", "flags"}
            require(set(operands) == expected and type(operands["devinst"]) is int
                    and 0 < operands["devinst"] <= 0xFFFFFFFF
                    and type(operands["flags"]) is int and operands["flags"] == 0
                    and ("buffer_units" not in operands or
                         type(operands["buffer_units"]) is int and operands["buffer_units"] == MAX_ID),
                    "A native relation/status/identity operand changed.")
        if value["status"] == complete:
            require(call["return_code"] is not None and call["elapsed_seconds"] <= SECONDS,
                    "An incomplete or late native call cannot be complete evidence.")
    rows = value["lookups"]
    require(type(rows) is list and len(rows) <= len(targets) * (1 if phase == BEFORE else 2),
            "The native lookup inventory exceeds its exact scope.")
    expected_rows = [(target, flag) for target in targets
                     for flag in ((NORMAL,) if phase == BEFORE else (NORMAL, PHANTOM))]
    for number, row in enumerate(rows):
        require(type(row) is dict and set(row) == {"device_id", "flags", "locate", "identity",
            "status", "parent", "calls_start", "calls_end"}
            and (row["device_id"], row["flags"]) == expected_rows[number]
            and type(row["flags"]) is int and type(row["calls_start"]) is int
            and type(row["calls_end"]) is int and 0 <= row["calls_start"] <= row["calls_end"] <= len(calls),
            "A native lookup is missing, duplicated, reordered or outside its original call range.")
        if value["status"] == "UNOBSERVED":
            # Partial native outputs stay in the bounded original. They never
            # supply a baseline or authorize another target.
            continue
        require(row["calls_start"] < row["calls_end"], "A complete lookup has no native call.")
        located = row["locate"]
        require(type(located) is dict and set(located) == {"return_code", "devinst"}
                and type(located["return_code"]) is int and 0 <= located["return_code"] <= 0xFFFFFFFF,
                "A lookup did not retain its native return code.")
        if located["return_code"] != 0:
            require(located["devinst"] is None and row["identity"] is None
                    and row["status"] is None and row["parent"] is None,
                    "A failed lookup invented a device identity or state.")
            continue
        require(type(located["devinst"]) is int and 0 < located["devinst"] <= 0xFFFFFFFF
                and type(row["identity"]) is dict
                and same(row["identity"], dict(return_code=0, device_id=row["identity"].get("device_id")))
                and device_id_key(row["identity"]["device_id"]) == device_id_key(row["device_id"]),
                "A native row adopted another devnode identity.")
        status = row["status"]
        require(type(status) is dict and set(status) == {"return_code", "flags", "has_problem", "problem_number"}
                and type(status["return_code"]) is int and 0 <= status["return_code"] <= 0xFFFFFFFF,
                "The native status original is incomplete.")
        if status["return_code"] == 0:
            require(type(status["flags"]) is int and 0 <= status["flags"] <= 0xFFFFFFFF
                    and type(status["has_problem"]) is bool
                    and status["has_problem"] == bool(status["flags"] & DN_HAS_PROBLEM)
                    and ((status["has_problem"] and type(status["problem_number"]) is int
                          and 0 <= status["problem_number"] <= 0xFFFFFFFF)
                         or (not status["has_problem"] and status["problem_number"] is None)),
                    "A problem value was invented without DN_HAS_PROBLEM.")
        else:
            require(status["flags"] is status["has_problem"] is status["problem_number"] is None,
                    "A failed status call invented state.")
        if row["device_id"] == targets[0]:
            require(row["parent"] is None, "The root's outside parent must not become another target.")
        else:
            parent = row["parent"]
            require(type(parent) is dict and set(parent) == {"return_code", "devinst", "is_original_root", "identity_followed"}
                    and type(parent["return_code"]) is int and 0 <= parent["return_code"] <= 0xFFFFFFFF
                    and parent["identity_followed"] is False
                    and (parent["is_original_root"] is None or type(parent["is_original_root"]) is bool)
                    and ((parent["return_code"] == 0 and type(parent["devinst"]) is int
                          and 0 < parent["devinst"] <= 0xFFFFFFFF)
                         or (parent["return_code"] != 0 and parent["devinst"] is None
                             and parent["is_original_root"] is None)),
                    "A foreign parent was followed or a failed relation invented an identity.")
    if value["status"] == complete:
        offset = 0
        root_nodes = {row["locate"]["devinst"] for row in rows
                      if row["device_id"] == targets[0] and row["locate"]["return_code"] == 0}
        for row in rows:
            require(row["calls_start"] == offset, "The complete native lookup call ranges are discontinuous.")
            expected = [("CM_Locate_DevNodeW", dict(device_id=row["device_id"], flags=row["flags"]),
                         row["locate"]["return_code"])]
            if row["locate"]["return_code"] == 0:
                node = row["locate"]["devinst"]
                expected += [
                    ("CM_Get_Device_IDW", dict(devinst=node, buffer_units=MAX_ID, flags=0),
                     row["identity"]["return_code"]),
                    ("CM_Get_DevNode_Status", dict(devinst=node, flags=0), row["status"]["return_code"])]
                if row["parent"] is not None:
                    parent = row["parent"]
                    expected.append(("CM_Get_Parent", dict(devinst=node, flags=0), parent["return_code"]))
                    known = parent["devinst"] in root_nodes if parent["devinst"] is not None and root_nodes else None
                    require(parent["is_original_root"] is known,
                            "The observed parent relation differs from the actual original root handles.")
            trace = calls[offset:row["calls_end"]]
            require(len(trace) == len(expected) and all(
                call["function"] == name and same(call["operands"], operands) and call["return_code"] == code
                for call, (name, operands, code) in zip(trace, expected)),
                "The native lookup fields differ from the complete actual API call trace.")
            offset = row["calls_end"]
        if phase == AFTER:
            require(offset == len(calls), "The post-refusal reader executed an extra unadmitted API call.")
        require(len(rows) == len(expected_rows), "A complete observation omitted an original lookup.")
        admitted_nodes = {row["locate"]["devinst"] for row in rows if row["locate"]["return_code"] == 0}
        require(all(call["function"] == "CM_Locate_DevNodeW"
                    or call["operands"]["devinst"] in admitted_nodes for call in calls),
                "A complete observation followed a devnode outside the original target lookups.")
    if phase == AFTER:
        require(value["enumeration"] is None and not any(
            call["function"] in ("CM_Get_Child", "CM_Get_Sibling") for call in calls),
            "The post-refusal observation must not discover or adopt new child targets.")
    if baseline or value["status"] == "BASELINE_OBSERVED":
        require(phase == BEFORE and value["status"] == "BASELINE_OBSERVED" and len(rows) == len(targets),
                "A complete original native baseline is required.")
        root = rows[0]["locate"]["devinst"]
        require(len({row["locate"]["devinst"] for row in rows}) == len(rows),
                "Distinct baseline identities cannot share one devnode handle.")
        require(all(row["locate"]["return_code"] == 0 and row["status"]["return_code"] == 0 for row in rows)
                and all(row["parent"]["return_code"] == 0 and row["parent"]["devinst"] == root
                        and row["parent"]["is_original_root"] is True for row in rows[1:]),
                "The baseline has no complete exact parent/status witnesses.")
        enumeration = value["enumeration"]
        require(type(enumeration) is dict and set(enumeration) == {"children", "completed", "terminal_return_code"}
                and enumeration["completed"] is True
                and type(enumeration["terminal_return_code"]) is int
                and enumeration["terminal_return_code"] == CR_NO_SUCH_DEVNODE
                and type(enumeration["children"]) is list and len(enumeration["children"]) == len(targets) - 1,
                "The complete immediate-child baseline is absent.")
        by_id = {device_id_key(row["device_id"]): row["locate"]["devinst"] for row in rows[1:]}
        seen = set()
        for child in enumeration["children"]:
            require(type(child) is dict and set(child) == {"devinst", "identity"}
                    and type(child["identity"]) is dict
                    and same(child["identity"], dict(return_code=0, device_id=child["identity"].get("device_id")))
                    and device_id_key(child["identity"]["device_id"]) in by_id
                    and device_id_key(child["identity"]["device_id"]) not in seen
                    and type(child["devinst"]) is int
                    and child["devinst"] == by_id[device_id_key(child["identity"]["device_id"])],
                    "The native enumeration differs from the individually admitted original children.")
            seen.add(device_id_key(child["identity"]["device_id"]))
        tail = calls[rows[-1]["calls_end"]:]
        expected = [("CM_Get_Child", root, 0 if enumeration["children"] else CR_NO_SUCH_DEVNODE)]
        for index, child in enumerate(enumeration["children"]):
            expected.append(("CM_Get_Device_IDW", child["devinst"], 0))
            expected.append(("CM_Get_Sibling", child["devinst"],
                             0 if index + 1 < len(enumeration["children"]) else CR_NO_SUCH_DEVNODE))
        require(len(tail) == len(expected) and all(
            call["function"] == name and call["operands"]["devinst"] == node and call["return_code"] == code
            for call, (name, node, code) in zip(tail, expected)),
            "The complete native immediate-child enumeration differs from its actual API call trace.")
    return value


def _dependencies(helpers, driver, current):
    require(current.DIAGNOSTIC_PATH == DIAGNOSTIC_PATH and current.DIAGNOSTIC_BLOB == DIAGNOSTIC_BLOB
            and current.SETUPAPI_PATH == SETUPAPI_PATH and current.SETUPAPI_BLOB == SETUPAPI_BLOB
            and current.PNP_PATH == OBSERVER_PATH, "A reviewed diagnostic dependency pin changed.")
    diagnostic = current.load_file(current.CONTROL / DIAGNOSTIC_PATH,
                                   "_devnodes_original_endpoint_validator", DIAGNOSTIC_BLOB)
    caller = driver.load_exact(Path(helpers) / "carr-library/scripts/windows_nvda_process_loopback_smoke.py",
                               "_devnodes_original_receipt_caller", driver.CALLER_BLOB)
    reader = caller.load_source("windows_nvda_reader_smoke")
    family = caller.load_source("windows_process_loopback").owned_job_support()
    return diagnostic, caller, reader, family


def _source_records(driver, current):
    records = {}
    for name, relative in (("controller", CONTROLLER_PATH), ("observer", OBSERVER_PATH)):
        path = (current.CONTROL / relative).resolve(strict=True)
        raw = driver.source_bytes(path)
        require(0 < len(raw) <= 512 * 1024, "A complete diagnostic source exceeds its bound.")
        if name == "observer":
            require(driver.blob(raw) == current.PNP_BLOB
                    and path == Path(__file__).resolve(strict=True),
                    "The executing devnode observer differs from the pinned complete source.")
        else:
            require(path == Path(current.__file__).resolve(strict=True),
                    "The worker controller path differs from the executing current controller.")
        records[name] = dict(path=str(path), git_blob_sha1=driver.blob(raw), **digest(raw))
    return records


def _before_context(evidence, helpers, control_commit, driver, native_control, current, *, historical=False):
    diagnostic, caller, reader, family = _dependencies(helpers, driver, current)
    run_id, run_attempt = os.environ.get("GITHUB_RUN_ID"), os.environ.get("GITHUB_RUN_ATTEMPT")
    require(type(run_id) is str and re.fullmatch(r"[1-9][0-9]{0,19}", run_id)
            and type(run_attempt) is str and re.fullmatch(r"[1-9][0-9]{0,9}", run_attempt)
            and type(control_commit) is str and re.fullmatch(r"[0-9a-f]{40}", control_commit),
            "The devnode observation requires this exact current run and control identity.")
    originals = {}

    def read(name, maximum=8 * 1024 * 1024, empty=False):
        raw = native_control.original(evidence / name, maximum, allow_empty=empty)
        originals[name] = (raw, maximum, empty)
        return raw

    attempt = native_control.decode(read("native-attempt.json", 65536))
    settled = native_control.decode(read("family-settlement.json", 65536))
    report_raw = read("native/report.json", driver.MAX_REPORT)
    native_control.require_cleanup_boundary(attempt, settled, report_raw, control_commit, run_id, run_attempt)
    report = native_control.decode(report_raw)
    require(report.get("product") == driver.PRODUCT and report.get("helpers") == driver.HELPERS
            and report.get("control") == control_commit, "The native report belongs to another product attempt.")
    owners = current.product_settlement(report)
    prepared_raw = read("nvda-runtime.json")
    prepared = native_control.decode(prepared_raw)
    prefix = "readonly-endpoint/device-relations"
    audio_raw = read(prefix + ".audio.json")
    audio = native_control.decode(audio_raw)
    spec = diagnostic.query_spec("device-relations", audio, prepared, reader, driver.HELPERS, run_id, run_attempt)
    request_raw = read(prefix + ".request.json", MAX_RESULT)
    request, receipt = native_control.decode(request_raw), native_control.decode(read(prefix + ".json"))
    streams = {name: read(prefix + "." + name + ".bin", MAX_RESULT, True) for name in ("stdout", "stderr")}
    windows = prepared["audio_endpoint"]["windows_directory"]
    executable = str(PureWindowsPath(windows) / "System32" / "pnputil.exe")
    relation_settlement = current.require_readonly_settlement(receipt, request, request_raw, streams,
        spec, report_raw, prepared_raw, audio_raw, executable, driver.PRODUCT, driver.HELPERS,
        control_commit, run_id, run_attempt, list(family.records))
    require(receipt["status"] == "COMPLETE_READ_ONLY_OBSERVATION"
            and receipt.get("exit_code") == 0 and streams["stderr"] == b"",
            "Only a complete successful original relations record can supply child identities.")
    owned = prepared["audio_endpoint"]["ownership"]
    published_inf = owned.get("package", {}).get("published_inf")
    require(type(published_inf) is str and re.fullmatch(r"oem[0-9]{1,6}\.inf", published_inf),
            "The exact original owned published INF is absent.")
    targets = relation_targets(streams["stdout"], spec["ownership"]["device_id"], published_inf)
    stable = {name: digest(raw) for name, (raw, _, _) in originals.items()}
    if not historical:
        require(read("nvda-audio.json") == audio_raw,
                "The live ownership changed before the native baseline query.")
    sources = _source_records(driver, current)
    runtime = Path(sys.executable).resolve(strict=True)
    require(runtime == Path(os.environ["PROCESS_SOURCE_PYTHON"]).resolve(strict=True),
            "The query worker requires this exact already-prepared source interpreter.")
    binding = dict(product=driver.PRODUCT, helpers=driver.HELPERS, control=control_commit,
        run_id=run_id, run_attempt=run_attempt,
        ownership=dict(device_id=targets[0], service=spec["ownership"]["service"], published_inf=published_inf),
        original_relations=relation_settlement, original_inputs=stable,
        native_family_settlement=settled["status"], product_owner_settlement=owners)
    query = dict(mode=BEFORE, executable="CURRENT_SOURCE_PYTHON",
        arguments=["-I", "-B", "-X", "utf8", sources["controller"]["path"], "--devnode-worker", BEFORE],
        targets=targets, binding=binding, sources=sources, limits=dict(LIMITS),
        authority="READ_ONLY_NO_REMOVAL_AUTHORITY")
    return dict(evidence=evidence, helpers=helpers, control_commit=control_commit, driver=driver,
        native_control=native_control, current=current, diagnostic=diagnostic, caller=caller,
        reader=reader, family=family, originals=originals, sources=sources, spec=query,
        targets=targets, runtime=runtime, windows=windows, prepared=prepared, prepared_raw=prepared_raw,
        audio_raw=audio_raw, report_raw=report_raw, family_settlement=settled, product_owners=owners)


def _query_originals(context, *, baseline=False):
    mode = context["spec"]["mode"]
    support, current = context["native_control"], context["current"]
    directory = context["evidence"] / "readonly-endpoint"
    additions = {}

    def read(suffix, maximum=MAX_RESULT, empty=False):
        name = "readonly-endpoint/" + mode + suffix
        raw = support.original(context["evidence"] / name, maximum, allow_empty=empty)
        additions[name] = (raw, maximum, empty)
        return raw

    audio_raw = read(".audio.json", 8 * 1024 * 1024)
    require(audio_raw == context["audio_raw"], "The devnode query retained another audio original.")
    request_raw = read(".request.json")
    request, record = support.decode(request_raw), support.decode(read(".json"))
    streams = {name: read("." + name + ".bin", MAX_RESULT, True) for name in ("stdout", "stderr")}
    settled = current.require_readonly_settlement(record, request, request_raw, streams,
        context["spec"], context["report_raw"], context["prepared_raw"], audio_raw,
        str(context["runtime"]), context["driver"].PRODUCT, context["driver"].HELPERS,
        context["control_commit"], os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"],
        list(context["family"].records))
    if baseline:
        require(record["status"] == "COMPLETE_READ_ONLY_OBSERVATION"
                and record.get("exit_code") == 0 and streams["stderr"] == b""
                and record.get("original_receipts_rechecked") is True,
                "The original configured baseline did not complete with unchanged inputs.")
        native = require_native(support.decode(streams["stdout"]), BEFORE, context["targets"],
                                request_raw, baseline=True)
        require(same(record.get("native_observation"), native),
                "The baseline receipt differs from its complete original native stdout.")
    context["originals"].update(additions)
    return settled, record


def admit(phase, evidence, product, helpers, control_commit, driver, native_control, current):
    require(phase in MODES, "Only the two literal devnode observation phases exist.")
    evidence = Path(evidence)
    context = _before_context(evidence, helpers, control_commit, driver, native_control, current,
                              historical=phase == AFTER)
    if phase == BEFORE:
        return context
    # The unchanged reviewed SetupAPI admission is reused solely to validate
    # originals, both old query families, exact cleanup refusal and its window.
    # It does not open or read the Windows SetupAPI log here.
    setup = current.load_file(current.CONTROL / SETUPAPI_PATH,
                              "_devnodes_original_cleanup_validator", SETUPAPI_BLOB)
    cleanup, originals, prepared = setup._admit(
        evidence, helpers, control_commit, driver, native_control, current)
    require(same(cleanup["ownership"], dict(context["spec"]["binding"]["ownership"],
            origin="SAME_RUN_VALIDATED_INITIAL_ABSENT_OWNERSHIP"))
            and same(prepared, context["prepared"]),
            "The cleanup refusal changed the original baseline ownership.")
    settled, baseline = _query_originals(context, baseline=True)
    before_phase_raw = native_control.original(evidence / (BEFORE + ".json"), 8 * 1024 * 1024)
    before_phase = native_control.decode(before_phase_raw)
    setup._phase(before_phase, BEFORE, ("COMPLETE_READ_ONLY_OBSERVATION",), driver, control_commit,
        os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"],
        context["family_settlement"], context["product_owners"])
    require(same(before_phase.get("devnode_observation"), baseline),
            "The baseline phase did not retain its exact original native query.")
    admission = native_control.decode(originals["cleanup-readonly-admission.json"][0])
    require(same(admission.get("devnode_family_settlement"), settled),
            "Ordinary cleanup was not preceded by this exact settled devnode query.")
    context["originals"].update(originals)
    context["originals"][BEFORE + ".json"] = (before_phase_raw, 8 * 1024 * 1024, False)
    audio_raw = originals["nvda-audio.json"][0]
    context["audio_raw"] = audio_raw
    context["spec"] = dict(context["spec"], mode=AFTER,
        arguments=["-I", "-B", "-X", "utf8", context["sources"]["controller"]["path"],
                   "--devnode-worker", AFTER],
        binding=dict(context["spec"]["binding"], original_cleanup=cleanup,
            original_baseline=digest(originals_raw(context, "readonly-endpoint/" + BEFORE + ".stdout.bin")),
            baseline_family_settlement=settled,
            after_inputs={name: digest(raw) for name, (raw, _, _) in context["originals"].items()}))
    return context


def originals_raw(context, name):
    return context["originals"][name][0]


def recheck(context):
    for name, (raw, maximum, empty) in context["originals"].items():
        require(context["native_control"].original(context["evidence"] / name, maximum,
                    allow_empty=empty) == raw, "An original devnode admission receipt changed: " + name)
    for record in context["sources"].values():
        require(digest(context["driver"].source_bytes(Path(record["path"]))) ==
                {key: record[key] for key in ("bytes", "sha256")},
                "A complete devnode source changed during the owned query.")


def require_before_settlement(evidence, product, helpers, control_commit, driver, native_control, current):
    directory = Path(evidence) / "readonly-endpoint"
    request = directory / (BEFORE + ".request.json")
    if not request.exists():
        require(not any((directory / (BEFORE + suffix)).exists()
                        for suffix in (".json", ".stdout.bin", ".stderr.bin")),
                "A devnode result exists without its exclusive original creation request.")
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
                        "The exact devnode command family has no positive settlement.")
                if record.get("status") != "COMPLETE_READ_ONLY_OBSERVATION":
                    record["command_error_original"] = record.get("error", "Incomplete owned query.")
                    first = ValueError(record["command_error_original"])
                elif record.get("exit_code") != 0:
                    first = ValueError("The bounded native worker exited nonzero; original streams are retained.")
                else:
                    require(streams.get("stderr") == b"", "A successful native worker produced unexpected stderr.")
                    native = native_control.decode(streams["stdout"])
                    record["native_observation"] = require_native(native, phase, context["targets"], request_raw)
                    if native["error"] is not None:
                        first = ValueError(native["error"])
                # The shared runner returns only after positive settlement or retains
                # its owner internally. No data/error path can bypass this boundary.
            except BaseException as error:
                first = keep(first, error, "Owned devnode query before retained source close")
        recheck(context)
        record["original_receipts_rechecked"] = True
    except BaseException as error:
        first = keep(first, error, "Owned devnode query source/original close")
    for name in ("stdout", "stderr"):
        try:
            raw = streams.get(name, b"")
            require(type(raw) is bytes and len(raw) <= MAX_RESULT,
                    "A devnode original command stream exceeded its fixed cap.")
            saved = caller.write_new(directory / (phase + "." + name + ".bin"), raw)
            record[name + "_original"] = dict(path=phase + "." + name + ".bin", **saved)
            if name not in streams:
                record[name + "_complete"] = False
        except BaseException as error:
            first = keep(first, error, "Original devnode query stream retention")
    if first is not None:
        record["status"] = "INCOMPLETE_READ_ONLY_OBSERVATION"
        record["error"] = (type(first).__name__ + ": " + str(first))[:2048]
        record["secondary_notes"] = list(getattr(first, "__notes__", ()))
    try:
        caller.write_new(directory / (phase + ".json"), packed(record))
    except BaseException as error:
        first = keep(first, error, "Complete devnode query receipt retention")
        raise first
    return record


def worker(phase, evidence, product, helpers, control_commit, driver, native_control, current):
    """Called only by the source-gated controller's fixed --devnode-worker path."""
    context = admit(phase, evidence, product, helpers, control_commit, driver, native_control, current)
    path = Path(evidence) / "readonly-endpoint" / (phase + ".request.json")
    raw = native_control.original(path, MAX_RESULT)
    require(same(native_control.decode(raw), dict(context["spec"], executable=str(context["runtime"]))),
            "The worker request differs from independently re-admitted original scope and sources.")
    recheck(context)
    windows_root(context["windows"])
    api = None
    try:
        api = NativeApi.system(context["windows"])
        result = collect_native(phase, context["targets"], sha256(raw).hexdigest(), api)
    except BaseException as error:
        result = dict(schema="resonance-readonly-owned-devnode-native/1", phase=phase,
            request_sha256=sha256(raw).hexdigest(), targets=context["targets"], limits=dict(LIMITS),
            endpoint_cleanup_authority="UNCHANGED", system_mutation="NOT_RUN", atomic_snapshot=False,
            status="UNOBSERVED", lookups=[], enumeration=None,
            api_calls=[] if api is None else api.calls,
            error=(type(error).__name__ + ": " + str(error))[:512])
    try:
        recheck(context)
        require(native_control.original(path, MAX_RESULT) == raw,
                "The original worker request changed during the native observation.")
    except BaseException as error:
        if result["error"] is None:
            result["error"] = (type(error).__name__ + ": " + str(error))[:512]
        result["status"] = "UNOBSERVED"
    output = packed(result)
    require(sys.stdout.buffer.write(output) == len(output), "The complete native worker stdout write was short.")
    sys.stdout.buffer.flush()
    return 0
