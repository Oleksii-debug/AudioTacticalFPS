"""Read-only Windows render-endpoint inventory and exact adapter selection.

Endpoint IDs are opaque. Mapping follows the endpoint's single connector:
IDeviceTopology -> GetDeviceIdConnectedTo -> IMMDeviceEnumerator.GetDevice ->
adapter IPropertyStore PKEY_Device_InstanceId. The connected adapter connector's
IPart subtype is observed only after its topology device ID agrees. No default, volume, driver or
NVDA operation is performed. Native calls are synchronous; the finite deadline
is checked between calls, so the caller must also impose a process deadline.

Primary references:
https://learn.microsoft.com/windows/win32/coreaudio/device-topologies
https://learn.microsoft.com/windows/win32/api/devicetopology/nf-devicetopology-iconnector-getdeviceidconnectedto
https://learn.microsoft.com/windows/win32/api/devicetopology/nf-devicetopology-iconnector-getconnectedto
https://learn.microsoft.com/windows/win32/api/devicetopology/nf-devicetopology-ipart-getsubtype
https://learn.microsoft.com/windows/win32/api/mmdeviceapi/nf-mmdeviceapi-immdeviceenumerator-enumaudioendpoints
Chromium media/audio/win/device_enumeration_win.cc blob ef22d8b47f2e8d90f6cf70d036a44455c127d954
SDK devicetopology.h blob 3ec62e4699c8666c88cef3a84ceb7db5cc703ef4
SDK functiondiscoverykeys_devpkey.h blob 6122f3102398235fc0d1a5743fe0115d356ad4e5
SDK PropIdlBase.h blob 4d7505f2daa6e5a8d8ce86a555b478591e213267
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import ctypes as C
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import sys
import threading
import time
from uuid import UUID

IS_WINDOWS = os.name == "nt"
MAX_ENDPOINTS = 64
MAX_UTF16_UNITS = 4096
MAX_SECONDS = 10.0
CLEANUP_WAIT_SECONDS = 2.0
MAX_REPORT_BYTES = 4 * 1024**2
HRESULT, DWORD, WORD, PVOID = C.c_int32, C.c_uint32, C.c_uint16, C.c_void_p
CALL = getattr(C, "WINFUNCTYPE", C.CFUNCTYPE)


class InventoryError(RuntimeError):
    pass


class InventoryCleanupPending(InventoryError):
    """No inventory is admitted; the caller must stop its owned probe process."""


def require(condition, message):
    if not condition:
        raise InventoryError(message)


class _GUID(C.Structure):
    _fields_ = [("data1", DWORD), ("data2", WORD), ("data3", WORD), ("data4", C.c_ubyte * 8)]

    @classmethod
    def parse(cls, value):
        return cls.from_buffer_copy(UUID(value).bytes_le)


class _PropertyKey(C.Structure):
    _fields_ = [("fmtid", _GUID), ("pid", DWORD)]


class _Blob(C.Structure):
    _fields_ = [("size", DWORD), ("data", PVOID)]


class _VariantValue(C.Union):
    _fields_ = [("pointer", PVOID), ("blob", _Blob), ("integer", C.c_uint64)]


class _PropVariant(C.Structure):
    # The native x64 union is 16 bytes, beginning at offset 8; total size 24.
    _fields_ = [("vt", WORD), ("reserved1", WORD), ("reserved2", WORD),
                ("reserved3", WORD), ("value", _VariantValue)]


CLSID_ENUMERATOR = _GUID.parse("bcde0395-e52f-467c-8e3d-c4579291692e")
IID_ENUMERATOR = _GUID.parse("a95664d2-9614-4f35-a746-de8db63617e6")
IID_ENDPOINT = _GUID.parse("1be09788-6894-4089-8586-9a2a6c265ac5")
IID_TOPOLOGY = _GUID.parse("2a07407e-6497-4a18-9787-32f79bd0d98f")
IID_PART = _GUID.parse("ae2de0e4-5bca-4f2d-aa46-5d13f8fdb3a9")
INSTANCE_ID = _PropertyKey(_GUID.parse("78c34fc8-104a-4aca-9ea4-524d52996e57"), 256)
# Original vbMmeCable64_win10.inf (11361 bytes, SHA-256
# cecf9181b6c85842d707330efc594824a749a1d9e01db46eba0e60e72f0a66ee)
# declares these two output pin categories. Names and negotiated formats are not selectors.
VBCABLE_RENDER_PIN_CATEGORIES = (
    "b961f7fd-8c2d-4378-9da3-5a3a89511b74",
    "b961f7fd-8c2d-4378-9da3-5a3a89511b75",
)


def _hr(value, operation):
    require(value >= 0, operation + " failed (HRESULT 0x%08X)." % (value & 0xFFFFFFFF))


def _cleanup(primary, label, operation):
    try:
        operation()
    except BaseException as error:
        if primary is None:
            raise
        primary.add_note(label + " also failed: " + repr(error))


def _text(value, label):
    require(type(value) is str and bool(value) and "\0" not in value, label + " is empty or invalid.")
    try:
        encoded = value.encode("utf-16-le", "strict")
    except UnicodeError as error:
        raise InventoryError(label + " is not valid UTF-16.") from error
    require(len(encoded) <= 2 * MAX_UTF16_UNITS, label + " exceeds the string bound.")
    return value


def _wide(pointer, label):
    require(bool(pointer), label + " returned a null string.")
    units = C.cast(pointer, C.POINTER(WORD))
    raw = bytearray()
    for index in range(MAX_UTF16_UNITS + 1):
        unit = units[index]
        if unit == 0:
            try:
                return _text(raw.decode("utf-16-le", "strict"), label)
            except UnicodeError as error:
                raise InventoryError(label + " is not valid UTF-16.") from error
        require(index < MAX_UTF16_UNITS, label + " has no terminator within the string bound.")
        raw.extend(unit.to_bytes(2, "little"))
    raise InventoryError(label + " exceeds the string bound.")


def _method(pointer, index, result, arguments, *values):
    require(bool(pointer), "A native interface pointer is null.")
    table = C.cast(pointer, C.POINTER(C.POINTER(PVOID))).contents
    return CALL(result, PVOID, *arguments)(table[index])(pointer, *values)


class _Native:
    """One-thread owner; the injectable DLL is only for portable ABI contracts."""

    def __init__(self, library, *, timeout=MAX_SECONDS, clock=time.monotonic):
        require(type(timeout) in (int, float) and math.isfinite(timeout)
                and 0 < timeout <= MAX_SECONDS, "Choose a finite inventory deadline of at most ten seconds.")
        self.library, self.clock = library, clock
        self.thread, self.deadline = threading.get_ident(), clock() + timeout
        prototypes = (
            ("CoInitializeEx", [PVOID, DWORD], HRESULT),
            ("CoUninitialize", [], None),
            ("CoCreateInstance", [C.POINTER(_GUID), PVOID, DWORD, C.POINTER(_GUID), C.POINTER(PVOID)], HRESULT),
            ("CoTaskMemFree", [PVOID], None),
            ("PropVariantClear", [C.POINTER(_PropVariant)], HRESULT),
        )
        for name, arguments, result in prototypes:
            function = getattr(library, name)
            function.argtypes, function.restype = arguments, result

    def thread_check(self):
        require(threading.get_ident() == self.thread, "COM inventory ownership cannot cross threads.")

    def check(self):
        self.thread_check()
        require(self.clock() < self.deadline, "Render-endpoint inventory exceeded its time bound.")

    def call(self, pointer, index, arguments, *values):
        self.check()
        result = _method(pointer, index, HRESULT, arguments, *values)
        self.check()
        return result

    def release(self, pointer):
        self.thread_check()
        _method(pointer, 2, DWORD, [])

    @contextmanager
    def pointer(self, label, invoke, *, string=False):
        pointer, primary = PVOID(), None
        try:
            self.check()
            _hr(invoke(C.byref(pointer)), label)
            self.check()
            require(bool(pointer), label + " returned no owned object.")
            yield pointer
        except BaseException as error:
            primary = error
            raise
        finally:
            if pointer.value:
                def dispose():
                    self.thread_check()
                    if string:
                        self.library.CoTaskMemFree(pointer)
                    else:
                        self.release(pointer)
                _cleanup(primary, label + " cleanup", dispose)

    def string(self, label, invoke):
        with self.pointer(label, invoke, string=True) as value:
            return _wide(value, label)

    def instance_id(self, properties):
        value, primary = _PropVariant(), None
        try:
            _hr(self.call(properties, 5, [C.POINTER(_PropertyKey), C.POINTER(_PropVariant)],
                          C.byref(INSTANCE_ID), C.byref(value)), "GetValue(PKEY_Device_InstanceId)")
            require(value.vt == 31, "The adapter instance ID is not a VT_LPWSTR property.")
            return _wide(value.value.pointer, "Adapter instance ID")
        except BaseException as error:
            primary = error
            raise
        finally:
            def dispose():
                self.thread_check()
                _hr(self.library.PropVariantClear(C.byref(value)), "PropVariantClear")
            _cleanup(primary, "Adapter property cleanup", dispose)

    def state(self, device):
        value = DWORD()
        _hr(self.call(device, 6, [C.POINTER(DWORD)], C.byref(value)), "IMMDevice.GetState")
        require(value.value == 1, "An enumerated render endpoint is no longer active.")
        return value.value

    def row(self, enumerator, device):
        state = self.state(device)
        endpoint_id = self.string("IMMDevice.GetId",
            lambda out: self.call(device, 5, [C.POINTER(PVOID)], out))
        with self.pointer("IMMEndpoint.QueryInterface",
                lambda out: self.call(device, 0, [C.POINTER(_GUID), C.POINTER(PVOID)],
                                      C.byref(IID_ENDPOINT), out)) as endpoint:
            flow = HRESULT()
            _hr(self.call(endpoint, 3, [C.POINTER(HRESULT)], C.byref(flow)), "IMMEndpoint.GetDataFlow")
            require(flow.value == 0, "An enumerated endpoint is not eRender.")
        with self.pointer("IMMDevice.Activate(IDeviceTopology)",
                lambda out: self.call(device, 3, [C.POINTER(_GUID), DWORD, PVOID, C.POINTER(PVOID)],
                                      C.byref(IID_TOPOLOGY), 23, None, out)) as topology:
            count = DWORD()
            _hr(self.call(topology, 3, [C.POINTER(DWORD)], C.byref(count)), "GetConnectorCount")
            require(count.value == 1, "An endpoint topology must have its single documented connector.")
            with self.pointer("IDeviceTopology.GetConnector",
                    lambda out: self.call(topology, 4, [DWORD, C.POINTER(PVOID)], 0, out)) as connector:
                adapter_id = self.string("IConnector.GetDeviceIdConnectedTo",
                    lambda out: self.call(connector, 10, [C.POINTER(PVOID)], out))
                with self.pointer("IConnector.GetConnectedTo",
                        lambda out: self.call(connector, 8, [C.POINTER(PVOID)], out)) as connected:
                    with self.pointer("Connected IConnector.QueryInterface(IPart)",
                            lambda out: self.call(connected, 0, [C.POINTER(_GUID), C.POINTER(PVOID)],
                                                  C.byref(IID_PART), out)) as part:
                        with self.pointer("IPart.GetTopologyObject",
                                lambda out: self.call(part, 12, [C.POINTER(PVOID)], out)) as adapter_topology:
                            pin_adapter_id = self.string("Connected IPart topology.GetDeviceId",
                                lambda out: self.call(adapter_topology, 8, [C.POINTER(PVOID)], out))
                        require(pin_adapter_id == adapter_id,
                                "The connected pin belongs to a different adapter topology.")
                        subtype = _GUID()
                        _hr(self.call(part, 7, [C.POINTER(_GUID)], C.byref(subtype)),
                            "Connected IPart.GetSubType")
                        pin_category = str(UUID(bytes_le=bytes(subtype)))
        with self.pointer("IMMDeviceEnumerator.GetDevice(adapter)",
                lambda out: self.call(enumerator, 5, [C.c_wchar_p, C.POINTER(PVOID)], adapter_id, out)) as adapter:
            actual_id = self.string("Adapter IMMDevice.GetId",
                lambda out: self.call(adapter, 5, [C.POINTER(PVOID)], out))
            require(actual_id == adapter_id, "The connected adapter identity changed during resolution.")
            with self.pointer("IMMDevice.OpenPropertyStore(STGM_READ)",
                    lambda out: self.call(adapter, 4, [DWORD, C.POINTER(PVOID)], 0, out)) as properties:
                instance_id = self.instance_id(properties)
        require(self.state(device) == state, "The endpoint state changed during observation.")
        return dict(endpoint_id=endpoint_id, adapter_device_id=adapter_id,
                    adapter_instance_id=instance_id, state=state, data_flow="eRender", connector_count=1,
                    adapter_pin_category=pin_category)

    def snapshot(self, enumerator):
        rows = []
        with self.pointer("IMMDeviceEnumerator.EnumAudioEndpoints",
                lambda out: self.call(enumerator, 3, [HRESULT, DWORD, C.POINTER(PVOID)], 0, 1, out)) as collection:
            count = DWORD()
            _hr(self.call(collection, 3, [C.POINTER(DWORD)], C.byref(count)), "IMMDeviceCollection.GetCount")
            require(count.value <= MAX_ENDPOINTS, "The active render inventory exceeds its endpoint bound.")
            for index in range(count.value):
                with self.pointer("IMMDeviceCollection.Item",
                        lambda out: self.call(collection, 4, [DWORD, C.POINTER(PVOID)], index, out)) as device:
                    rows.append(self.row(enumerator, device))
        identifiers = [row["endpoint_id"] for row in rows]
        require(len(set(identifiers)) == len(identifiers), "The native collection contains duplicate endpoint IDs.")
        return sorted(rows, key=lambda row: row["endpoint_id"])

    def observe(self):
        self.check()
        initialized, primary = False, None
        try:
            result = self.library.CoInitializeEx(None, 0)
            initialized = result >= 0
            _hr(result, "CoInitializeEx")
            require(result in (0, 1), "CoInitializeEx returned an unexpected success code.")
            with self.pointer("CoCreateInstance(IMMDeviceEnumerator)",
                    lambda out: self.library.CoCreateInstance(C.byref(CLSID_ENUMERATOR), None, 1,
                                                               C.byref(IID_ENUMERATOR), out)) as enumerator:
                first = self.snapshot(enumerator)
                second = self.snapshot(enumerator)
                require(first == second, "The active render topology changed between observations.")
                self.check()
                return first
        except BaseException as error:
            primary = error
            raise
        finally:
            if initialized:
                def dispose():
                    self.thread_check()
                    self.library.CoUninitialize()
                _cleanup(primary, "COM apartment cleanup", dispose)


def _system_library():
    # System32 only; never load a namesake DLL from the source or data directory.
    return C.WinDLL("ole32.dll", winmode=0x0800)


def observe_endpoints(*, timeout=MAX_SECONDS):
    """Observe on one fresh MTA worker, even when the caller already owns an STA.

    The deadline bounds native discovery; at most two additional seconds allow
    owned cleanup to finish. Windows cannot interrupt these synchronous calls.
    If the worker remains alive, raise InventoryCleanupPending and admit no
    result. The caller must then terminate its owned probe process; it must not
    touch that worker's COM objects or continue to a capture acceptance claim.
    """
    require(IS_WINDOWS and C.sizeof(PVOID) == 8, "Native inventory requires 64-bit Windows.")
    require(C.sizeof(_GUID) == 16 and C.sizeof(_PropertyKey) == 20
            and C.sizeof(_PropVariant) == 24 and _PropVariant.value.offset == 8,
            "The native Windows property ABI differs from the reviewed layout.")
    require(type(timeout) in (int, float) and math.isfinite(timeout)
            and 0 < timeout <= MAX_SECONDS, "Choose a finite inventory deadline of at most ten seconds.")
    deadline, outcome = time.monotonic() + timeout, {}
    def run():
        try:
            library = _system_library()
            remaining = deadline - time.monotonic()
            require(remaining > 0, "Render-endpoint inventory exceeded its time bound before COM initialization.")
            outcome["rows"] = _Native(library, timeout=remaining).observe()
        except BaseException as error:
            outcome["error"] = error
    worker = threading.Thread(target=run, name="resonance-render-endpoints", daemon=True)
    worker.start()
    worker.join(timeout + CLEANUP_WAIT_SECONDS)
    if worker.is_alive():
        raise InventoryCleanupPending(
            "The owned render-endpoint worker did not finish cleanup; stop this probe process.")
    if "error" in outcome:
        raise outcome["error"]
    require("rows" in outcome, "The owned render-endpoint worker returned no complete inventory.")
    return outcome["rows"]


def select_endpoint(rows, adapter_instance_id, *, required_pin_category=None):
    expected = _text(adapter_instance_id, "The owned adapter instance ID")
    require(type(rows) in (list, tuple) and len(rows) <= MAX_ENDPOINTS, "The endpoint selection exceeds its finite inventory bound.")
    for row in rows:
        require(type(row) is dict, "An endpoint selection row is invalid.")
        _text(row.get("endpoint_id"), "Endpoint ID")
        _text(row.get("adapter_instance_id"), "Adapter instance ID")
    identifiers = [row["endpoint_id"] for row in rows]
    require(len(set(identifiers)) == len(identifiers),
            "The native selection contains duplicate endpoint IDs.")
    owned = [row for row in rows if row["adapter_instance_id"] == expected]
    if required_pin_category is not None:
        require(type(required_pin_category) is str
                and required_pin_category == VBCABLE_RENDER_PIN_CATEGORIES[0],
                "Only the exact admitted INF output pin category may be requested.")
        categories = []
        for row in owned:
            category = row.get("adapter_pin_category")
            require(type(category) is str and category in VBCABLE_RENDER_PIN_CATEGORIES,
                    "An owned render endpoint has a missing or unknown native pin category.")
            require(type(row.get("state")) is int and row["state"] == 1
                    and row.get("data_flow") == "eRender"
                    and type(row.get("connector_count")) is int and row["connector_count"] == 1
                    and row["endpoint_id"] != "default",
                    "The pin category must belong to one active native render connector.")
            _text(row.get("adapter_device_id"), "Adapter topology ID")
            categories.append(category)
        require(len(set(categories)) == len(categories),
                "The owned adapter has duplicate native render pin categories.")
        owned = [row for row in owned if row["adapter_pin_category"] == required_pin_category]
    matches = [row["endpoint_id"] for row in owned]
    require(len(matches) == 1, "Exactly one active render endpoint must match the complete owned adapter instance ID; found "
            + str(len(matches)) + ".")
    return matches[0]


def _save(path, report):
    raw = (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    require(len(raw) <= MAX_REPORT_BYTES, "The inventory report exceeds its byte bound.")
    stream, primary = path.open("xb"), None
    try:
        require(stream.write(raw) == len(raw), "The inventory report write was incomplete.")
        stream.flush()
    except BaseException as error:
        primary = error
        raise
    finally:
        _cleanup(primary, "Inventory report close", stream.close)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--adapter-instance-id")
    parser.add_argument("--required-pin-category")
    parser.add_argument("--timeout-seconds", type=float, default=MAX_SECONDS)
    args = parser.parse_args(argv)
    report = dict(status="FAIL", schema=1, kind="carr-render-endpoint-inventory",
                  actual_native="NOT_RUN", observed_at_utc=datetime.now(timezone.utc).isoformat(),
                  pid=os.getpid(), caller_thread_id=threading.get_ident(),
                  source_script_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                  default_routing_changed=False, driver_operations="NOT_RUN",
                  audio_capture="NOT_RUN", nvda="NOT_RUN")
    code = 1
    try:
        if args.adapter_instance_id is not None:
            report["requested_adapter_instance_id"] = _text(args.adapter_instance_id, "The owned adapter instance ID")
        if args.required_pin_category is not None:
            require(args.adapter_instance_id is not None,
                    "A requested pin category requires the complete owned adapter instance ID.")
            require(args.required_pin_category == VBCABLE_RENDER_PIN_CATEGORIES[0],
                    "Only the exact admitted INF output pin category may be requested.")
            report["required_pin_category"] = args.required_pin_category
        if not IS_WINDOWS:
            report["status"], code = "NOT_RUN", 77
            report["reason"] = "Actual MMDevice enumeration requires Windows."
        else:
            rows = observe_endpoints(timeout=args.timeout_seconds)
            report.update(endpoints=rows, endpoint_count=len(rows), observation_passes=2,
                          actual_native="MMDEVICE_TOPOLOGY_OBSERVED")
            selected = select_endpoint(rows, args.adapter_instance_id,
                required_pin_category=args.required_pin_category) if args.adapter_instance_id is not None else None
            report["selected_endpoint"] = next((row for row in rows if row["endpoint_id"] == selected), None)
            report["status"], code = "PASS", 0
    except BaseException as error:
        report.update(error=type(error).__name__ + ": " + str(error),
                      error_notes=list(getattr(error, "__notes__", ())))
    try:
        _save(args.output, report)
    except BaseException as error:
        report.update(status="FAIL", output_error=type(error).__name__ + ": " + str(error))
        code = 1
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())

