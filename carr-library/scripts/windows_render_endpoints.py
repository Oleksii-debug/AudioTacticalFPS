"""Read-only Windows render-endpoint inventory and exact adapter selection.

Endpoint IDs are opaque. Mapping follows the endpoint's single connector:
IDeviceTopology -> GetDeviceIdConnectedTo -> IMMDeviceEnumerator.GetDevice ->
adapter IPropertyStore PKEY_Device_InstanceId. No default, volume, driver or
NVDA operation is performed. Native calls are synchronous; the finite deadline
is checked between calls, so the caller must also impose a process deadline.

Primary references:
https://learn.microsoft.com/windows/win32/coreaudio/device-topologies
https://learn.microsoft.com/windows/win32/api/devicetopology/nf-devicetopology-iconnector-getdeviceidconnectedto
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
import struct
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
INSTANCE_ID = _PropertyKey(_GUID.parse("78c34fc8-104a-4aca-9ea4-524d52996e57"), 256)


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

    data_flow = 0  # Default inventory remains eRender only.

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
            require(flow.value in (0, 1) and (self.data_flow == 2 or flow.value == self.data_flow),
                    "An enumerated endpoint is not eRender." if self.data_flow == 0 else
                    "An enumerated endpoint has a different native data flow.")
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
                    adapter_instance_id=instance_id, state=state,
                    data_flow="eRender" if flow.value == 0 else "eCapture", connector_count=1)

    def snapshot(self, enumerator):
        rows = []
        with self.pointer("IMMDeviceEnumerator.EnumAudioEndpoints",
                lambda out: self.call(enumerator, 3, [HRESULT, DWORD, C.POINTER(PVOID)], self.data_flow, 1, out)) as collection:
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



MAX_PROPERTIES = 128
MAX_PROPERTY_BLOB = 65536
MAX_PROPERTY_VECTOR = 128
MAX_PROPERTY_REPORT = 1024 * 1024


def _property_payload(value):
    """Copy only bounded documented PROPVARIANT payloads while it is owned.

    Unknown types retain their exact VARTYPE and are never dereferenced. This
    diagnostic is not an endpoint-selection, format or binary-admission rule.
    """
    vt = int(value.vt)
    result = dict(vartype=vt, status="OBSERVED")
    if vt in (0, 1):
        result["value"] = None
    elif vt in (2, 3, 16, 17, 18, 19, 20, 21, 22, 23):
        bits, signed = {2: (16, True), 3: (32, True), 16: (8, True),
            17: (8, False), 18: (16, False), 19: (32, False),
            20: (64, True), 21: (64, False), 22: (32, True), 23: (32, False)}[vt]
        number = int(value.value.integer) & ((1 << bits) - 1)
        if signed and number >= 1 << (bits - 1):
            number -= 1 << bits
        result["value"] = number
    elif vt == 11:
        number = C.c_int16(value.value.integer & 0xFFFF).value
        require(number in (0, -1), "The diagnostic VARIANT_BOOL is not canonical.")
        result["value"] = bool(number)
    elif vt == 31:
        # Empty strings are valid properties; opaque endpoint IDs remain strict.
        pointer = value.value.pointer
        require(bool(pointer), "The diagnostic VT_LPWSTR returned a null pointer.")
        units = C.cast(pointer, C.POINTER(WORD))
        result["value"] = "" if units[0] == 0 else _wide(pointer, "Endpoint property")
    elif vt == 72:
        require(bool(value.value.pointer), "The diagnostic VT_CLSID returned a null pointer.")
        result["value"] = str(UUID(bytes_le=C.string_at(value.value.pointer, 16)))
    elif vt in (65, 0x1011):
        size, pointer = int(value.value.blob.size), value.value.blob.data
        require(size <= MAX_PROPERTY_BLOB, "The endpoint property blob exceeds its byte bound.")
        require(bool(pointer) or size == 0, "A nonempty endpoint property blob has no pointer.")
        raw = C.string_at(pointer, size) if size else b""
        result.update(bytes=size, sha256=sha256(raw).hexdigest(), hex=raw.hex())
    elif vt == 0x101F:
        count, pointer = int(value.value.blob.size), value.value.blob.data
        require(count <= MAX_PROPERTY_VECTOR, "The endpoint string vector exceeds its item bound.")
        require(bool(pointer) or count == 0, "A nonempty endpoint string vector has no pointer.")
        entries = C.cast(pointer, C.POINTER(PVOID)) if count else ()
        copied = []
        for index in range(count):
            item = _PropVariant()
            item.vt, item.value.pointer = 31, entries[index]
            copied.append(_property_payload(item)["value"])
        result["value"] = copied
    else:
        result["status"] = "TYPE_NOT_DECODED"
    return result



def _format_property(payload):
    """Decode inert WAVEFORMAT fields without accepting a device or format."""
    raw = bytes.fromhex(payload["hex"])
    if len(raw) < 18:
        return dict(status="INCOMPLETE_WAVEFORMATEX", bytes=len(raw))
    tag, channels, rate, average, align, bits, extra = struct.unpack_from("<HHIIHHH", raw)
    result = dict(status="FIELDS_OBSERVED", format_tag=tag, channels=channels,
        sample_rate=rate, average_bytes_per_second=average, block_align=align,
        bits_per_sample=bits, extension_bytes=extra, bytes=len(raw),
        complete_declared_extent=len(raw) == 18 + extra, format_admission="NOT_PERFORMED")
    if tag == 0xFFFE and len(raw) >= 40:
        valid, mask = struct.unpack_from("<HI", raw, 18)
        result.update(valid_bits_per_sample=valid, channel_mask=mask,
                      subformat_guid=str(UUID(bytes_le=raw[24:40])))
    return result


class _PropertyDiagnosticNative(_Native):
    """Same native walker, with read-only properties only for the owned adapter."""
    def __init__(self, library, *, adapter_instance_id, timeout=MAX_SECONDS,
                 clock=time.monotonic):
        super().__init__(library, timeout=timeout, clock=clock)
        self.adapter_instance_id = _text(adapter_instance_id, "The diagnostic owned adapter ID")
        self.observations, self.current_properties = [], []

    def properties(self, store):
        count = DWORD()
        _hr(self.call(store, 3, [C.POINTER(DWORD)], C.byref(count)), "IPropertyStore.GetCount")
        require(count.value <= MAX_PROPERTIES, "The endpoint property count exceeds its bound.")
        rows = []
        for index in range(count.value):
            key = _PropertyKey()
            _hr(self.call(store, 4, [DWORD, C.POINTER(_PropertyKey)], index, C.byref(key)),
                "IPropertyStore.GetAt")
            identity = dict(fmtid=str(UUID(bytes_le=bytes(key.fmtid))), pid=int(key.pid))
            require(not any(item["key"] == identity for item in rows),
                    "The endpoint property store contains duplicate keys.")
            value, primary = _PropVariant(), None
            try:
                _hr(self.call(store, 5, [C.POINTER(_PropertyKey), C.POINTER(_PropVariant)],
                              C.byref(key), C.byref(value)), "IPropertyStore.GetValue")
                payload = _property_payload(value)
                if (value.vt == 65 and (identity["fmtid"], identity["pid"]) in {
                        ("f19f064d-082c-4e27-bc73-6882a1bb8e4c", 0),
                        ("e4870e26-3cc5-4cd2-ba46-ca0a9a70ed04", 3)}):
                    payload["waveformat_fields"] = _format_property(payload)
                rows.append(dict(key=identity, **payload))
            except BaseException as error:
                primary = error
                raise
            finally:
                def dispose():
                    self.thread_check()
                    _hr(self.library.PropVariantClear(C.byref(value)), "PropVariantClear")
                _cleanup(primary, "Diagnostic property cleanup", dispose)
            require(len(json.dumps(rows, ensure_ascii=True).encode("ascii")) <= MAX_PROPERTY_REPORT,
                    "The endpoint property observation exceeds its report bound.")
        final_count = DWORD()
        _hr(self.call(store, 3, [C.POINTER(DWORD)], C.byref(final_count)),
            "IPropertyStore.GetCount after diagnostic copy")
        require(final_count.value == count.value, "The endpoint property count changed while reading.")
        return sorted(rows, key=lambda item: (item["key"]["fmtid"], item["key"]["pid"]))

    def row(self, enumerator, device):
        row = super().row(enumerator, device)
        if row["adapter_instance_id"] == self.adapter_instance_id:
            with self.pointer("Endpoint IMMDevice.OpenPropertyStore(STGM_READ)",
                    lambda out: self.call(device, 4, [DWORD, C.POINTER(PVOID)], 0, out)) as store:
                properties = self.properties(store)
            require(self.state(device) == row["state"],
                    "The diagnostic endpoint state changed while reading properties.")
            with self.pointer("Diagnostic IMMDevice.Activate(IDeviceTopology)",
                    lambda out: self.call(device, 3, [C.POINTER(_GUID), DWORD, PVOID, C.POINTER(PVOID)],
                                          C.byref(IID_TOPOLOGY), 23, None, out)) as topology:
                count = DWORD()
                _hr(self.call(topology, 3, [C.POINTER(DWORD)], C.byref(count)), "GetConnectorCount")
                require(count.value == 1, "The diagnostic endpoint connector count changed.")
                with self.pointer("Diagnostic IDeviceTopology.GetConnector",
                        lambda out: self.call(topology, 4, [DWORD, C.POINTER(PVOID)], 0, out)) as connector:
                    connected_device = self.string("Diagnostic IConnector.GetDeviceIdConnectedTo",
                        lambda out: self.call(connector, 10, [C.POINTER(PVOID)], out))
                    require(connected_device == row["adapter_device_id"],
                            "The diagnostic connected topology device changed.")
                    connected_part = self.string("IConnector.GetConnectorIdConnectedTo",
                        lambda out: self.call(connector, 9, [C.POINTER(PVOID)], out))
            self.current_properties.append(dict(endpoint=dict(row), properties=properties,
                                                connected_connector_id=connected_part))
        return row

    def snapshot(self, enumerator):
        self.current_properties = []
        rows = super().snapshot(enumerator)
        self.observations.append(sorted(self.current_properties,
                                        key=lambda item: item["endpoint"]["endpoint_id"]))
        return rows


def endpoint_property_diagnostics(expected_rows, adapter_instance_id, *, timeout=MAX_SECONDS):
    """Observe two complete property stores after a refused ambiguous selection.

    No property participates in selection. This returns only after the original
    worker has released every COM allocation on its own thread. Changed topology
    is refused; property differences are retained as observations, not normalized.
    """
    expected = _text(adapter_instance_id, "The diagnostic owned adapter ID")
    require(type(expected_rows) is list and 1 < len(expected_rows) <= MAX_ENDPOINTS,
            "Property diagnostics require the original complete ambiguous inventory.")
    matches = [row for row in expected_rows if row["adapter_instance_id"] == expected]
    require(len(matches) > 1, "Property diagnostics require multiple exact owned-adapter endpoints.")
    outcome = _observe_worker(timeout=timeout, diagnostic_adapter=expected)
    require(outcome["rows"] == expected_rows, "The diagnostic topology differs from the refused original inventory.")
    observations = outcome["property_observations"]
    expected_matches = sorted(matches, key=lambda row: row["endpoint_id"])
    require(len(observations) == 2 and all(
        [item["endpoint"] for item in observation] == expected_matches for observation in observations),
        "The endpoint property observations are incomplete or belong to another adapter.")
    result = dict(status="OBSERVED_AFTER_REFUSAL", native_api="IMMDevice/IPropertyStore",
                  selection="UNCHANGED_REFUSAL", property_observations=observations,
                  property_values_equal=observations[0] == observations[1])
    require(len(json.dumps(result, ensure_ascii=True).encode("ascii")) <= MAX_PROPERTY_REPORT,
            "The complete endpoint diagnostic exceeds its report bound.")
    return result


def _system_library():
    # System32 only; never load a namesake DLL from the source or data directory.
    return C.WinDLL("ole32.dll", winmode=0x0800)


class _AllEndpointDiagnosticNative(_PropertyDiagnosticNative):
    """Read both real data flows without changing the render-only default."""
    data_flow = 2  # EDataFlow.eAll; row() retains each observed 0/1 value.


def _confirmed_thread_creation_failure(worker, error):
    """Confirm CPython 3.11's native creation refusal without using is_alive.

    Thread.start removes a never-created target from _limbo on the exact native
    RuntimeError. A successful handoff remains in _limbo until bootstrap sets
    its permanent ident and _started event. Unsupported or uncertain states
    never authorize releasing a possible native owner.
    """
    if (type(error) is not RuntimeError or str(error) != "can't start new thread"
            or sys.implementation.name != "cpython" or sys.version_info[:2] != (3, 11)
            or type(worker) is not threading.Thread):
        return False
    lock, limbo = getattr(threading, "_active_limbo_lock", None), getattr(threading, "_limbo", None)
    started = getattr(worker, "_started", None)
    if lock is None or type(limbo) is not dict or started is None:
        return False
    with lock:
        return worker.ident is None and not started.is_set() and worker not in limbo


def _retain_observer_until_settled(worker, completed, seconds):
    """The paired caller keeps its scopes across a late/failed native cleanup."""
    first, deadline, late, notes = None, None, False, 0
    while True:
        try:
            # Thread.is_alive() alone is not a completion witness after an
            # interrupted CPython 3.11 join. The native target owns this event.
            if completed.is_set():
                worker.join(.05)
                if not worker.is_alive():
                    break
            try:
                now = time.monotonic()
                if deadline is None:
                    deadline = now + seconds
                if now >= deadline and not late:
                    late = True
                    error = InventoryError(
                        "The paired endpoint observer exceeded its cleanup deadline; ownership stayed retained.")
                    if first is None:
                        first = error
                    elif notes < 16:
                        first.add_note(str(error))
                        notes += 1
            except BaseException as error:
                if first is None:
                    first = error
                elif notes < 16 and error is not first:
                    first.add_note("Paired observer clock also failed: " + str(error))
                    notes += 1
            completed.wait(.05)
        except BaseException as error:
            if first is None:
                first = error
            elif notes < 16 and error is not first:
                try:
                    first.add_note("Paired observer retained wait also failed: " + str(error))
                except BaseException:
                    pass
                notes += 1
    if first is not None:
        raise first


def _observe_worker(*, timeout=MAX_SECONDS, diagnostic_adapter=None, all_flows=False):
    """Observe on one fresh MTA worker, even when the caller already owns an STA.

    The deadline bounds native discovery; at most two additional seconds allow
    owned cleanup to finish. Windows cannot interrupt these synchronous calls.
    In the original render mode, a remaining worker raises InventoryCleanupPending
    and admits no result; its caller must stop the owned probe process. The
    opt-in paired diagnostic instead retains its enclosing scopes until its
    native target-finally witness and settled thread are both observed. Neither
    path permits another thread to touch that worker's COM objects.
    """
    require(IS_WINDOWS and C.sizeof(PVOID) == 8, "Native inventory requires 64-bit Windows.")
    require(C.sizeof(_GUID) == 16 and C.sizeof(_PropertyKey) == 20
            and C.sizeof(_PropVariant) == 24 and _PropVariant.value.offset == 8,
            "The native Windows property ABI differs from the reviewed layout.")
    require(type(timeout) in (int, float) and math.isfinite(timeout)
            and 0 < timeout <= MAX_SECONDS, "Choose a finite inventory deadline of at most ten seconds.")
    require(type(all_flows) is bool and (not all_flows or diagnostic_adapter is not None),
            "Both-flow diagnostics require an explicit owned adapter.")
    deadline, outcome = time.monotonic() + timeout, {}
    completed = threading.Event()
    def run():
        try:
            library = _system_library()
            # Equal coarse-clock readings can round this subtraction above the
            # admitted caller budget. Never pass more time than was requested.
            remaining = min(timeout, deadline - time.monotonic())
            require(remaining > 0, "Render-endpoint inventory exceeded its time bound before COM initialization.")
            if diagnostic_adapter is None:
                observer = _Native(library, timeout=remaining)
            else:
                observer_type = _AllEndpointDiagnosticNative if all_flows else _PropertyDiagnosticNative
                observer = observer_type(library, timeout=remaining,
                    adapter_instance_id=diagnostic_adapter)
            outcome["rows"] = observer.observe()
            if diagnostic_adapter is not None:
                outcome["property_observations"] = observer.observations
        except BaseException as error:
            outcome["error"] = error
        finally:
            completed.set()
    worker = threading.Thread(target=run, name="resonance-render-endpoints", daemon=not all_flows)
    try:
        worker.start()
    except BaseException as primary:
        if not all_flows:
            raise
        confirmed = False
        try:
            confirmed = _confirmed_thread_creation_failure(worker, primary)
        except BaseException as secondary:
            try:
                primary.add_note("Paired observer creation-state check also failed: " + str(secondary))
            except BaseException:
                pass
        if confirmed:
            raise
        # An interrupted handoff may already own native COM. It must provide
        # its own target-finally witness before the caller can unwind.
        try:
            _retain_observer_until_settled(worker, completed, timeout + CLEANUP_WAIT_SECONDS)
        except BaseException as secondary:
            try:
                primary.add_note("Paired observer retained startup cleanup also failed: " + str(secondary))
            except BaseException:
                pass
        raise
    if all_flows:
        try:
            _retain_observer_until_settled(worker, completed, timeout + CLEANUP_WAIT_SECONDS)
        except BaseException as primary:
            if "error" in outcome and outcome["error"] is not primary:
                try:
                    primary.add_note("Settled paired observer also reported: " + str(outcome["error"]))
                except BaseException:
                    pass
            raise
    else:
        worker.join(timeout + CLEANUP_WAIT_SECONDS)
        if worker.is_alive():
            raise InventoryCleanupPending(
                "The owned render-endpoint worker did not finish cleanup; stop this probe process.")
    if "error" in outcome:
        raise outcome["error"]
    require("rows" in outcome, "The owned render-endpoint worker returned no complete inventory.")
    return outcome


def observe_endpoints(*, timeout=MAX_SECONDS):
    """Return the original six-field topology rows, without property diagnostics."""
    return _observe_worker(timeout=timeout)["rows"]


def select_endpoint(rows, adapter_instance_id):
    expected = _text(adapter_instance_id, "The owned adapter instance ID")
    require(type(rows) in (list, tuple) and len(rows) <= MAX_ENDPOINTS, "The endpoint selection exceeds its finite inventory bound.")
    for row in rows:
        require(type(row) is dict, "An endpoint selection row is invalid.")
        _text(row.get("endpoint_id"), "Endpoint ID")
        _text(row.get("adapter_instance_id"), "Adapter instance ID")
    matches = [row["endpoint_id"] for row in rows if row["adapter_instance_id"] == expected]
    require(len(matches) == 1, "Exactly one active render endpoint must match the complete owned adapter instance ID; found "
            + str(len(matches)) + ".")
    return matches[0]



# Explicit qualification policy for the verified VBCABLE ordinary speaker route.
# Microsoft mmdeviceapi.h: Speakers=1 (VT_UI4); JackSubType is VT_LPWSTR.
# ksmedia.h blob9855433fe52151d5ba25a774e938ba50a0e14faa:
# KSNODETYPE_SPEAKER = DFF21CE1-F70F-11D0-B917-00A0C9223196.
OWNED_SPEAKERS_POLICY = "owned-speakers-v1"
AUDIO_ENDPOINT_PROPERTIES = "1da5d803-d492-4edd-8c23-e0c0ffee7f0e"
KSNODETYPE_SPEAKER = UUID("dff21ce1-f70f-11d0-b917-00a0c9223196")


def _speaker_rows(rows, observations, adapter_instance_id):
    """Admit only typed native semantics; names, formats and ID suffixes are unused."""
    matches = sorted((row for row in rows if row["adapter_instance_id"] == adapter_instance_id),
                     key=lambda row: row["endpoint_id"])
    require(matches and type(observations) is list and len(observations) == len(matches)
            and all(type(item) is dict for item in observations)
            and [item.get("endpoint") for item in observations] == matches,
            "The speaker property observations must cover every exact owned-adapter endpoint.")
    admitted = []
    for item in observations:
        properties = item.get("properties")
        require(type(properties) is list and len(properties) <= MAX_PROPERTIES,
                "The speaker property inventory is incomplete or exceeds its bound.")
        def property_value(pid, vartype):
            found = [value for value in properties if type(value) is dict
                     and value.get("key") == dict(fmtid=AUDIO_ENDPOINT_PROPERTIES, pid=pid)]
            require(len(found) == 1 and found[0].get("status") == "OBSERVED"
                    and type(found[0].get("vartype")) is int
                    and found[0]["vartype"] == vartype,
                    "An owned endpoint lacks one correctly typed native speaker property.")
            return found[0].get("value")
        factor = property_value(0, 19)  # PKEY_AudioEndpoint_FormFactor / VT_UI4.
        jack = property_value(8, 31)    # PKEY_AudioEndpoint_JackSubType / VT_LPWSTR.
        require(type(factor) is int and 0 <= factor <= 10,
                "The native endpoint form factor is outside the documented enumeration.")
        jack = _text(jack, "Native endpoint jack category GUID")
        try:
            UUID(jack)
        except (ValueError, AttributeError) as error:
            raise InventoryError("The native jack subtype is not a category GUID.") from error
        part = _text(item.get("connected_connector_id"), "Opaque connected connector ID")
        admitted.append(dict(endpoint=dict(item["endpoint"]),
            form_factor=dict(vartype=19, value=factor),
            jack_subtype=dict(vartype=31, value=jack), connected_connector_id=part))
    return admitted


def observe_selected_endpoint(adapter_instance_id, *, selection_policy, timeout=MAX_SECONDS):
    """Select one explicit speaker route after two complete owned native observations.

    This opt-in policy does not change the generic exact-one selector. It never
    uses a friendly name, default endpoint, format, ordering or opaque-ID suffix.
    """
    require(type(selection_policy) is str and selection_policy == OWNED_SPEAKERS_POLICY,
            "The native endpoint selection policy is not admitted.")
    expected = _text(adapter_instance_id, "The owned adapter instance ID")
    outcome = _observe_worker(timeout=timeout, diagnostic_adapter=expected)
    observations = outcome.get("property_observations")
    require(type(observations) is list and len(observations) == 2,
            "The speaker selection requires two complete native property observations.")
    evidence = dict(endpoints=outcome["rows"], selection_policy=selection_policy,
                    observation_passes=2, selected_endpoint=None)
    try:
        passes = [_speaker_rows(outcome["rows"], values, expected) for values in observations]
        evidence["selection_observations"] = passes
        require(passes[0] == passes[1],
                "The owned endpoint speaker semantics or opaque connector changed between observations.")
        matches = [item["endpoint"] for item in passes[0]
                   if item["form_factor"]["value"] == 1
                   and UUID(item["jack_subtype"]["value"]) == KSNODETYPE_SPEAKER]
        require(len(matches) == 1,
                "Exactly one active owned render endpoint must have Speakers and KSNODETYPE_SPEAKER; found "
                + str(len(matches)) + ".")
        evidence["selected_endpoint"] = dict(matches[0])
        return evidence
    except BaseException as error:
        # The worker has already settled. Retain its complete topology and any
        # typed property observations without converting a refusal to success.
        error.endpoint_selection_observation = evidence
        raise



# This diagnostic policy admits no new playback route. It pairs the already
# admitted speaker with exactly one active capture endpoint of the same native
# adapter. A shared container (including the system container) is corroboration.
PAIRED_CAPTURE_POLICY = "owned-speakers-and-single-capture-v1"
CONTAINER_PROPERTY = dict(fmtid="8c7ed206-3f8a-4827-b3ab-ae9e1faefc6c", pid=2)
SYSTEM_CONTAINER = UUID("00000000-0000-0000-ffff-ffffffffffff")


def _capture_pair(outcome, expected_render):
    rows, observations = outcome.get("rows"), outcome.get("property_observations")
    require(type(rows) is list and len(rows) <= MAX_ENDPOINTS
            and type(observations) is list and len(observations) == 2,
            "Paired capture requires two complete native topology/property observations.")
    fields = {"endpoint_id", "adapter_device_id", "adapter_instance_id",
              "state", "data_flow", "connector_count"}
    require(type(expected_render) is dict and set(expected_render) == fields,
            "Paired capture requires the previously admitted complete render row.")
    adapter = _text(expected_render.get("adapter_instance_id"), "The exact paired adapter")
    require(type(expected_render["state"]) is int and expected_render["state"] == 1
            and expected_render["data_flow"] == "eRender"
            and type(expected_render["connector_count"]) is int and expected_render["connector_count"] == 1,
            "The prepared paired render row must retain its exact active native types.")
    identifiers = []
    for row in rows:
        require(type(row) is dict and set(row) == fields
                and type(row["state"]) is int and row["state"] == 1
                and row["data_flow"] in ("eRender", "eCapture")
                and type(row["connector_count"]) is int and row["connector_count"] == 1,
                "The paired native topology row is incomplete or inactive.")
        for key in ("endpoint_id", "adapter_device_id", "adapter_instance_id"):
            _text(row[key], "The literal paired " + key)
        identifiers.append(row["endpoint_id"])
    require(len(set(identifiers)) == len(identifiers), "Paired endpoint IDs must remain unique.")
    owned = sorted((row for row in rows if row["adapter_instance_id"] == adapter),
                   key=lambda row: row["endpoint_id"])
    require(owned and all(type(items) is list and
            [item.get("endpoint") for item in items if type(item) is dict] == owned
            and len(items) == len(owned) for items in observations),
            "Both property passes must cover every exact owned endpoint.")
    require(observations[0] == observations[1],
            "The complete paired endpoint properties or connector identity changed.")
    render_rows = [row for row in rows if row["data_flow"] == "eRender"]
    render_properties = [item for item in observations[0]
                         if item["endpoint"]["data_flow"] == "eRender"]
    semantics = _speaker_rows(render_rows, render_properties, adapter)
    speakers = [item["endpoint"] for item in semantics if item["form_factor"]["value"] == 1
                and UUID(item["jack_subtype"]["value"]) == KSNODETYPE_SPEAKER]
    require(len(speakers) == 1 and speakers[0] == expected_render,
            "The actual speaker differs from the exact prepared render selection.")
    captures = [row for row in owned if row["data_flow"] == "eCapture"]
    require(len(captures) == 1,
            "Exactly one active capture endpoint must match the complete owned adapter; found "
            + str(len(captures)) + ".")
    capture = captures[0]
    containers = {}
    for endpoint in (expected_render, capture):
        item, = [item for item in observations[0] if item["endpoint"] == endpoint]
        _text(item.get("connected_connector_id"), "Opaque paired connector ID")
        properties = item.get("properties")
        require(type(properties) is list and len(properties) <= MAX_PROPERTIES,
                "The paired endpoint property inventory is incomplete.")
        found = [value for value in properties if type(value) is dict
                 and value.get("key") == CONTAINER_PROPERTY]
        require(len(found) == 1 and found[0].get("status") == "OBSERVED"
                and type(found[0].get("vartype")) is int and found[0]["vartype"] == 72,
                "The paired container ID must be an actual VT_CLSID property.")
        literal = _text(found[0].get("value"), "The native paired container GUID")
        try:
            identifier = UUID(literal)
        except (ValueError, AttributeError) as error:
            raise InventoryError("The paired native container ID is not a GUID.") from error
        require(identifier.int != 0, "The paired container ID is invalid.")
        containers[endpoint["data_flow"]] = dict(vartype=72, value=literal,
                                                 system_container=identifier == SYSTEM_CONTAINER)
    require(UUID(containers["eRender"]["value"]) == UUID(containers["eCapture"]["value"]),
            "The exact owned render and capture endpoints have different native container IDs.")
    return dict(status="OBSERVED", pair_policy=PAIRED_CAPTURE_POLICY,
                authority="EXACT_NATIVE_ADAPTER_INSTANCE_AND_DATA_FLOW",
                container_scope="CORROBORATION_ONLY", containers=containers,
                render_endpoint=dict(expected_render), capture_endpoint=dict(capture),
                endpoints=rows, observation_passes=2, property_observations=observations)


def observe_capture_pair(expected_render, *, selection_policy, timeout=MAX_SECONDS):
    """Diagnostic-only eAll inventory; retain all real native operands on refusal."""
    require(type(selection_policy) is str and selection_policy == OWNED_SPEAKERS_POLICY,
            "Paired capture requires the existing explicit owned-speaker policy.")
    require(type(expected_render) is dict, "The prepared render row is required.")
    adapter = _text(expected_render.get("adapter_instance_id"), "The exact paired adapter")
    outcome = _observe_worker(timeout=timeout, diagnostic_adapter=adapter, all_flows=True)
    try:
        result = _capture_pair(outcome, expected_render)
        require(len(json.dumps(result, ensure_ascii=True).encode("ascii")) <= MAX_REPORT_BYTES,
                "The paired endpoint observation exceeds its report bound.")
        return result
    except BaseException as error:
        error.paired_endpoint_observation = outcome
        raise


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
    parser.add_argument("--selection-policy", choices=(OWNED_SPEAKERS_POLICY,))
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
        if not IS_WINDOWS:
            report["status"], code = "NOT_RUN", 77
            report["reason"] = "Actual MMDevice enumeration requires Windows."
        elif args.selection_policy is not None:
            require(args.adapter_instance_id is not None,
                    "An explicit speaker policy requires the exact owned adapter instance ID.")
            selected = observe_selected_endpoint(args.adapter_instance_id,
                selection_policy=args.selection_policy, timeout=args.timeout_seconds)
            report.update(selected, endpoint_count=len(selected["endpoints"]),
                          actual_native="MMDEVICE_TOPOLOGY_OBSERVED")
            report["status"], code = "PASS", 0
        else:
            rows = observe_endpoints(timeout=args.timeout_seconds)
            report.update(endpoints=rows, endpoint_count=len(rows), observation_passes=2,
                          actual_native="MMDEVICE_TOPOLOGY_OBSERVED")
            try:
                selected = select_endpoint(rows, args.adapter_instance_id) if args.adapter_instance_id is not None else None
            except InventoryError as primary:
                # Preserve the original exact-one refusal. These read-only data
                # never authorize selecting an index, name, default or format.
                if args.adapter_instance_id is not None and sum(
                        row["adapter_instance_id"] == args.adapter_instance_id for row in rows) > 1:
                    try:
                        report["endpoint_property_diagnostics"] = endpoint_property_diagnostics(
                            rows, args.adapter_instance_id, timeout=args.timeout_seconds)
                    except BaseException as diagnostic:
                        report["endpoint_property_diagnostics"] = dict(status="ERROR",
                            error=type(diagnostic).__name__ + ": " + str(diagnostic))
                        primary.add_note("Read-only endpoint properties also failed: " + repr(diagnostic))
                raise
            report["selected_endpoint"] = next((row for row in rows if row["endpoint_id"] == selected), None)
            report["status"], code = "PASS", 0
    except BaseException as error:
        observed = getattr(error, "endpoint_selection_observation", None)
        if type(observed) is dict:
            report.update(observed, endpoint_count=len(observed["endpoints"]),
                          actual_native="MMDEVICE_TOPOLOGY_OBSERVED")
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

