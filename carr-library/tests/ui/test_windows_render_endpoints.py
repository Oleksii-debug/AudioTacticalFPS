"""Portable ABI and ownership contracts; fake COM never claims native Windows observation."""
from contextlib import redirect_stdout
import ctypes as C
import importlib.util
import io
import json
import struct
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch
from uuid import UUID

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/windows_render_endpoints.py"
SPEC = importlib.util.spec_from_file_location("render_endpoint_contract_subject", SCRIPT)
subject = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(subject)
FAILURE = -2147467259


class _Function:
    def __init__(self, call):
        self.call = call

    def __call__(self, *args):
        return self.call(*args)


class FakeMMDevice:
    """Only native DLL/COM boundaries are synthetic; the shipped walker runs."""
    def __init__(self, snapshots=None):
        row = dict(endpoint="opaque endpoint/Україна&{x}", adapter="opaque topology node",
                   instance=r"ROOT\OWNED_AUDIO\0000", state=1, flow=0, connectors=1, vt=31)
        self.snapshots = snapshots or [[row], [dict(row)]]
        self.objects, self.buffers, self.events, self.callback_errors = [], {}, [], []
        self.names, self.references = {}, {}
        self.pass_number, self.initialized, self.cleared = 0, 0, 0
        self.initialize_result, self.clear_result, self.uninitialize_error = 0, 0, None
        self.forced_count, self.expire_on, self.now = None, None, 0.0
        self.block_on, self.worker = None, None
        self.blocked, self.resume = threading.Event(), threading.Event()
        self.library = type("FakeOle32", (), {})()
        for name, callback in (
                ("CoInitializeEx", self.initialize), ("CoUninitialize", self.uninitialize),
                ("CoCreateInstance", self.create), ("CoTaskMemFree", self.free),
                ("PropVariantClear", self.clear)):
            setattr(self.library, name, _Function(callback))
        self.enumerator = self.com("enumerator", {
            3: ([subject.HRESULT, subject.DWORD, C.POINTER(subject.PVOID)], self.enumerate),
            5: ([C.c_wchar_p, C.POINTER(subject.PVOID)], self.adapter),
        })

    def event(self, name):
        self.events.append((name, threading.get_ident()))

    def clock(self):
        return self.now

    def com(self, name, methods):
        callbacks = []
        table = (subject.PVOID * 11)()
        def unknown(this):
            self.callback_errors.append("Unexpected vtable slot: " + name)
            return FAILURE
        default = subject.CALL(subject.HRESULT, subject.PVOID)(unknown)
        callbacks.append(default)
        for index in range(len(table)):
            table[index] = C.cast(default, subject.PVOID).value
        def release(this):
            self.event("release:" + name)
            self.references[this] -= 1
            return self.references[this]
        methods = dict(methods)
        methods[2] = ([], release)
        for index, (arguments, callback) in methods.items():
            def invoke(*values, callback=callback, label=name + ":" + str(index)):
                try:
                    self.event(label)
                    result = callback(*values)
                    if label == self.block_on:
                        self.blocked.set()
                        if not self.resume.wait(5):
                            raise TimeoutError("The controlled native substitute was not released.")
                    if label == self.expire_on:
                        self.now = subject.MAX_SECONDS + 1
                    return result
                except BaseException as error:
                    self.callback_errors.append(repr(error))
                    return FAILURE
            function = subject.CALL(subject.DWORD if index == 2 else subject.HRESULT,
                                    subject.PVOID, *arguments)(invoke)
            callbacks.append(function)
            table[index] = C.cast(function, subject.PVOID).value
        instance = (subject.PVOID * 1)(C.cast(table, subject.PVOID).value)
        pointer = C.cast(instance, subject.PVOID)
        self.objects.append((callbacks, table, instance, pointer))
        self.names[pointer.value] = name
        self.references[pointer.value] = 0
        return pointer

    def out(self, output, pointer):
        C.cast(output, C.POINTER(subject.PVOID))[0] = pointer
        self.references[pointer.value] += 1
        return 0

    def string(self, output, text):
        raw = text.encode("utf-16-le")
        units = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)] + [0]
        buffer = (subject.WORD * len(units))(*units)
        pointer = C.cast(buffer, subject.PVOID)
        self.buffers[pointer.value] = buffer
        C.cast(output, C.POINTER(subject.PVOID))[0] = pointer
        return 0

    def number(self, output, value, kind=subject.DWORD):
        C.cast(output, C.POINTER(kind))[0] = value
        return 0

    def initialize(self, reserved, mode):
        if reserved is not None or mode != 0:
            return FAILURE
        self.event("initialize")
        self.worker = threading.current_thread()
        if self.initialize_result >= 0:
            self.initialized += 1
        return self.initialize_result

    def uninitialize(self):
        self.event("uninitialize")
        self.initialized -= 1
        if self.uninitialize_error is not None:
            raise self.uninitialize_error

    def create(self, clsid, outer, context, iid, output):
        if (bytes(clsid._obj) != bytes(subject.CLSID_ENUMERATOR) or outer is not None
                or context != 1 or bytes(iid._obj) != bytes(subject.IID_ENUMERATOR)):
            return FAILURE
        return self.out(output, self.enumerator)

    def free(self, pointer):
        self.event("free")
        del self.buffers[pointer.value]

    def clear(self, pointer):
        self.event("clear")
        self.cleared += 1
        value = pointer._obj
        if value.value.pointer:
            self.free(subject.PVOID(value.value.pointer))
        value.vt, value.value.pointer = 0, None
        return self.clear_result

    def enumerate(self, this, flow, state, output):
        if flow != 0 or state != 1 or self.pass_number >= len(self.snapshots):
            return FAILURE
        rows = self.snapshots[self.pass_number]
        self.current_rows = rows
        self.pass_number += 1
        collection = self.com("collection" + str(self.pass_number), {
            3: ([C.POINTER(subject.DWORD)], lambda this, out: self.number(
                out, len(rows) if self.forced_count is None else self.forced_count)),
            4: ([subject.DWORD, C.POINTER(subject.PVOID)],
                lambda this, index, out: self.out(out, self.device(rows[index]))),
        })
        return self.out(output, collection)

    def device(self, row):
        def query(this, iid, out):
            if bytes(iid.contents) != bytes(subject.IID_ENDPOINT):
                return FAILURE
            endpoint = self.com("flow", {3: ([C.POINTER(subject.HRESULT)],
                lambda this, flow: self.number(flow, row["flow"], subject.HRESULT))})
            return self.out(out, endpoint)
        def activate(this, iid, context, parameters, out):
            if bytes(iid.contents) != bytes(subject.IID_TOPOLOGY) or context != 23 or parameters:
                return FAILURE
            connector = self.com("connector", {10: ([C.POINTER(subject.PVOID)],
                lambda this, out: self.string(out, row["adapter"]))})
            topology = self.com("topology", {
                3: ([C.POINTER(subject.DWORD)], lambda this, out: self.number(out, row["connectors"])),
                4: ([subject.DWORD, C.POINTER(subject.PVOID)],
                    lambda this, index, out: self.out(out, connector) if index == 0 else FAILURE),
            })
            return self.out(out, topology)
        return self.com("endpoint", {
            0: ([C.POINTER(subject._GUID), C.POINTER(subject.PVOID)], query),
            3: ([C.POINTER(subject._GUID), subject.DWORD, subject.PVOID, C.POINTER(subject.PVOID)], activate),
            5: ([C.POINTER(subject.PVOID)], lambda this, out: self.string(out, row["endpoint"])),
            6: ([C.POINTER(subject.DWORD)], lambda this, out: self.number(out, row["state"])),
        })

    def adapter(self, this, identity, output):
        row, = [row for row in self.current_rows if row["adapter"] == identity]
        def value(this, key, output):
            if bytes(key.contents) != bytes(subject.INSTANCE_ID):
                return FAILURE
            output.contents.vt = row["vt"]
            if row["vt"] == 31:
                pointer = subject.PVOID()
                self.string(C.byref(pointer), row["instance"])
                output.contents.value.pointer = pointer.value
            return 0
        def properties(this, mode, out):
            if mode != 0:
                return FAILURE
            store = self.com("properties", {
                5: ([C.POINTER(subject._PropertyKey), C.POINTER(subject._PropVariant)], value)})
            return self.out(out, store)
        device = self.com("adapter", {
            4: ([subject.DWORD, C.POINTER(subject.PVOID)], properties),
            5: ([C.POINTER(subject.PVOID)], lambda this, out: self.string(out, row["adapter"])),
        })
        return self.out(output, device)

    def assert_clean(self, case, *, owner_thread=None):
        case.assertFalse(self.buffers)
        case.assertTrue(all(value == 0 for value in self.references.values()), self.references)
        case.assertEqual(self.initialized, 0)
        case.assertFalse(self.callback_errors, self.callback_errors)
        case.assertEqual({thread for _, thread in self.events},
                         {threading.get_ident() if owner_thread is None else owner_thread})



class PropertyMMDevice(FakeMMDevice):
    """Actual shipped property walker over owned ctypes COM boundary fixtures."""
    def __init__(self):
        template = dict(state=1, flow=0, connectors=1, vt=31)
        self.property_rows = {
            "one": [("1da5d803-d492-4edd-8c23-e0c0ffee7f0e", 2, 31, "{literal association}"),
                    ("f19f064d-082c-4e27-bc73-6882a1bb8e4c", 0, 65,
                     struct.pack("<HHIIHHH", 1, 2, 48000, 192000, 4, 16, 0)),
                    ("00000000-0000-0000-0000-000000000001", 1, 19, 3),
                    ("00000000-0000-0000-0000-000000000001", 2, 0x777, None)],
            "two": [("1da5d803-d492-4edd-8c23-e0c0ffee7f0e", 2, 31, "{second association}")],
            "foreign": []}
        rows = [dict(template, endpoint=name, adapter="topology-" + name,
                     instance="ROOT\\OWNED_AUDIO\\0000" if name != "foreign" else "ROOT\\FOREIGN\\0000",
                     part="opaque connected part " + name) for name in ("one", "two", "foreign")]
        self.property_reads = []
        self.property_count_override, self.change_property_count = None, False
        self.bad_property_pointer, self.fail_property_clear = False, False
        self.property_count_calls = 0
        super().__init__([rows, [dict(row) for row in rows]])

    def com(self, name, methods):
        if name == "connector":
            row = self.active_row
            methods = dict(methods)
            methods[9] = ([C.POINTER(subject.PVOID)],
                          lambda this, output: self.string(output, row["part"]))
        return super().com(name, methods)

    def device(self, row):
        self.active_row = row
        pointer = super().device(row)
        def properties(this, mode, output):
            if mode != 0:
                return FAILURE
            return self.out(output, self.property_store(row["endpoint"]))
        # Extend the existing actual fixture vtable; only native method 4 changes.
        def invoke(this, mode, output):
            try:
                self.event("endpoint-properties:" + row["endpoint"])
                return properties(this, mode, output)
            except BaseException as error:
                self.callback_errors.append(repr(error))
                return FAILURE
        callback = subject.CALL(subject.HRESULT, subject.PVOID, subject.DWORD,
                                C.POINTER(subject.PVOID))(invoke)
        callbacks, table, _, _ = self.objects[-1]
        callbacks.append(callback)
        table[4] = C.cast(callback, subject.PVOID).value
        return pointer

    def property_store(self, endpoint):
        rows = self.property_rows[endpoint]
        count_calls = 0
        def count(this, output):
            nonlocal count_calls
            count_calls += 1
            value = len(rows) if self.property_count_override is None else self.property_count_override
            if self.change_property_count and count_calls > 1:
                value += 1
            return self.number(output, value)
        def key(this, index, output):
            value = subject._PropertyKey(subject._GUID.parse(rows[index][0]), rows[index][1])
            C.memmove(output, C.byref(value), C.sizeof(value))
            return 0
        def value(this, identity, output):
            target = (str(UUID(bytes_le=bytes(identity.contents.fmtid))), identity.contents.pid)
            row = next(item for item in rows if item[:2] == target)
            self.property_reads.append((endpoint, target))
            output.contents.vt = row[2]
            if row[2] == 31:
                if self.bad_property_pointer:
                    output.contents.value.pointer = None
                else:
                    pointer = subject.PVOID()
                    self.string(C.byref(pointer), row[3])
                    output.contents.value.pointer = pointer.value
            elif row[2] == 65:
                data = C.create_string_buffer(row[3])
                pointer = C.cast(data, subject.PVOID)
                self.buffers[pointer.value] = data
                output.contents.value.blob.size = len(row[3])
                output.contents.value.blob.data = pointer.value
            elif row[2] in (19, 21):
                output.contents.value.integer = row[3]
            return 0
        return self.com("endpoint-property-store:" + endpoint, {
            3: ([C.POINTER(subject.DWORD)], count),
            4: ([subject.DWORD, C.POINTER(subject._PropertyKey)], key),
            5: ([C.POINTER(subject._PropertyKey), C.POINTER(subject._PropVariant)], value)})

    def clear(self, pointer):
        self.event("clear")
        self.cleared += 1
        value = pointer._obj
        if value.vt == 31 and value.value.pointer:
            self.free(subject.PVOID(value.value.pointer))
        elif value.vt == 65 and value.value.blob.data:
            self.free(subject.PVOID(value.value.blob.data))
        value.vt, value.value.pointer = 0, None
        return FAILURE if self.fail_property_clear and self.property_reads else self.clear_result

    def expected(self):
        return sorted([dict(endpoint_id=row["endpoint"], adapter_device_id=row["adapter"],
                            adapter_instance_id=row["instance"], state=1,
                            data_flow="eRender", connector_count=1)
                       for row in self.snapshots[0]], key=lambda row: row["endpoint_id"])


class RenderEndpointContracts(unittest.TestCase):
    def test_reviewed_native_abi_and_property_identity(self):
        self.assertEqual((C.sizeof(subject.HRESULT), C.sizeof(subject.DWORD)), (4, 4))
        self.assertEqual((C.sizeof(subject._GUID), C.sizeof(subject._PropertyKey)), (16, 20))
        self.assertEqual((C.sizeof(subject._PropVariant), subject._PropVariant.value.offset), (24, 8))
        self.assertEqual(bytes(subject.INSTANCE_ID.fmtid), UUID("78c34fc8-104a-4aca-9ea4-524d52996e57").bytes_le)
        self.assertEqual(subject.INSTANCE_ID.pid, 256)

    def test_actual_walker_follows_topology_twice_and_frees_every_owned_result(self):
        fake = FakeMMDevice()
        native = subject._Native(fake.library, clock=fake.clock)
        rows = native.observe()
        self.assertEqual(rows, [dict(endpoint_id="opaque endpoint/Україна&{x}",
            adapter_device_id="opaque topology node", adapter_instance_id=r"ROOT\OWNED_AUDIO\0000",
            state=1, data_flow="eRender", connector_count=1)])
        self.assertEqual(subject.select_endpoint(rows, r"ROOT\OWNED_AUDIO\0000"), rows[0]["endpoint_id"])
        self.assertEqual((fake.pass_number, fake.cleared), (2, 2))
        fake.assert_clean(self)

    def test_selection_requires_one_complete_literal_adapter_id(self):
        row = dict(endpoint_id="opaque/one", adapter_instance_id=r"ROOT\OWNED_AUDIO\0000")
        for requested in (r"ROOT\OWNED_AUDIO", r"root\owned_audio\0000", row["adapter_instance_id"] + " "):
            with self.subTest(requested=requested):
                with self.assertRaisesRegex(subject.InventoryError, "found 0"):
                    subject.select_endpoint([row], requested)
        with self.assertRaisesRegex(subject.InventoryError, "found 2"):
            subject.select_endpoint([row, dict(row, endpoint_id="opaque/two")], row["adapter_instance_id"])
        with self.assertRaises(subject.InventoryError):
            subject.select_endpoint([row] * (subject.MAX_ENDPOINTS + 1), row["adapter_instance_id"])
        with self.assertRaises(subject.InventoryError):
            subject.select_endpoint([dict(row, endpoint_id=None)], row["adapter_instance_id"])

    def test_count_flow_state_property_and_topology_refusals_release_owned_com(self):
        cases = (("state", 2, "no longer active"), ("flow", 1, "not eRender"),
                 ("connectors", 2, "single documented connector"), ("vt", 0, "not a VT_LPWSTR"))
        for field, value, message in cases:
            with self.subTest(field=field):
                fake = FakeMMDevice()
                fake.snapshots[0][0][field] = value
                with self.assertRaisesRegex(subject.InventoryError, message):
                    subject._Native(fake.library, clock=fake.clock).observe()
                fake.assert_clean(self)
        fake = FakeMMDevice()
        fake.forced_count = subject.MAX_ENDPOINTS + 1
        with self.assertRaisesRegex(subject.InventoryError, "endpoint bound"):
            subject._Native(fake.library, clock=fake.clock).observe()
        fake.assert_clean(self)

    def test_second_observation_rejects_changed_adapter_binding(self):
        fake = FakeMMDevice()
        fake.snapshots[1][0]["instance"] = r"ROOT\FOREIGN_AUDIO\0000"
        with self.assertRaisesRegex(subject.InventoryError, "changed between"):
            subject._Native(fake.library, clock=fake.clock).observe()
        fake.assert_clean(self)

    def test_duplicate_opaque_endpoint_ids_are_not_silently_deduplicated(self):
        fake = FakeMMDevice()
        row = fake.snapshots[0][0]
        fake.snapshots[0].append(dict(row, adapter="other adapter", instance="other instance"))
        with self.assertRaisesRegex(subject.InventoryError, "duplicate endpoint"):
            subject._Native(fake.library, clock=fake.clock).observe()
        fake.assert_clean(self)

    def test_property_error_survives_cleanup_errors_and_all_releases_continue(self):
        fake = FakeMMDevice()
        fake.snapshots[0][0]["vt"] = 0
        fake.clear_result = FAILURE
        fake.uninitialize_error = OSError("secondary apartment cleanup")
        native = subject._Native(fake.library, clock=fake.clock)
        release = native.release
        def failed_release(pointer):
            release(pointer)
            if fake.names[pointer.value] == "properties":
                raise OSError("secondary interface cleanup")
        with patch.object(native, "release", failed_release):
            with self.assertRaisesRegex(subject.InventoryError, "not a VT_LPWSTR") as caught:
                native.observe()
        notes = "\n".join(caught.exception.__notes__)
        self.assertIn("PropVariantClear", notes)
        self.assertIn("secondary interface cleanup", notes)
        self.assertIn("secondary apartment cleanup", notes)
        fake.assert_clean(self)

    def test_cleanup_only_failure_cannot_return_an_inventory(self):
        fake = FakeMMDevice()
        primary = OSError("final apartment close")
        fake.uninitialize_error = primary
        with self.assertRaises(OSError) as caught:
            subject._Native(fake.library, clock=fake.clock).observe()
        self.assertIs(caught.exception, primary)
        fake.assert_clean(self)

    def test_com_initialization_lifetime_is_exact_even_for_s_false_or_failure(self):
        for result in (1, -2147417850):
            with self.subTest(result=result):
                fake = FakeMMDevice()
                fake.initialize_result = result
                native = subject._Native(fake.library, clock=fake.clock)
                if result == 1:
                    self.assertEqual(len(native.observe()), 1)
                else:
                    with self.assertRaisesRegex(subject.InventoryError, "CoInitializeEx"):
                        native.observe()
                    self.assertNotIn("uninitialize", [name for name, _ in fake.events])
                fake.assert_clean(self)

    def test_deadline_does_not_skip_cleanup_and_other_threads_cannot_use_owner(self):
        fake = FakeMMDevice()
        fake.expire_on = "collection1:3"
        native = subject._Native(fake.library, clock=fake.clock)
        with self.assertRaisesRegex(subject.InventoryError, "time bound"):
            native.observe()
        fake.assert_clean(self)
        untouched = FakeMMDevice()
        native = subject._Native(untouched.library, clock=untouched.clock)
        errors = []
        def foreign():
            try:
                native.observe()
            except BaseException as error:
                errors.append(error)
        thread = threading.Thread(target=foreign)
        thread.start()
        thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertEqual(len(errors), 1)
        self.assertIn("cross threads", str(errors[0]))
        self.assertFalse(untouched.events)

    def test_utf16_bounds_nulls_and_surrogates_are_checked_without_id_parsing(self):
        for value in ("", None, "x\0y", "\ud800", "x" * (subject.MAX_UTF16_UNITS + 1)):
            with self.subTest(value=repr(value)[:30]):
                with self.assertRaises(subject.InventoryError):
                    subject._text(value, "identity")
        unterminated = (subject.WORD * (subject.MAX_UTF16_UNITS + 1))(*([65] * (subject.MAX_UTF16_UNITS + 1)))
        malformed = (subject.WORD * 2)(0xD800, 0)
        for pointer in (None, C.cast(unterminated, subject.PVOID), C.cast(malformed, subject.PVOID)):
            with self.assertRaises(subject.InventoryError):
                subject._wide(pointer, "identity")
        value = "opaque 😀 / & {literal}"
        fake = FakeMMDevice()
        pointer = subject.PVOID()
        fake.string(C.byref(pointer), value)
        self.assertEqual(subject._wide(pointer, "identity"), value)
        fake.free(pointer)

    def test_public_observer_owns_a_fresh_thread_and_preserves_worker_failure(self):
        for fail_cleanup in (False, True):
            with self.subTest(fail_cleanup=fail_cleanup):
                fake = FakeMMDevice()
                primary = OSError("owned worker apartment cleanup")
                if fail_cleanup:
                    fake.uninitialize_error = primary
                with patch.object(subject, "IS_WINDOWS", True), patch.object(
                        subject, "_system_library", return_value=fake.library):
                    if fail_cleanup:
                        with self.assertRaises(OSError) as caught:
                            subject.observe_endpoints(timeout=1.0)
                        self.assertIs(caught.exception, primary)
                    else:
                        rows = subject.observe_endpoints(timeout=1.0)
                        self.assertEqual(len(rows), 1)
                self.assertIsNotNone(fake.worker)
                self.assertFalse(fake.worker.is_alive())
                self.assertNotEqual(fake.worker.ident, threading.get_ident())
                fake.assert_clean(self, owner_thread=fake.worker.ident)

    def test_blocked_native_worker_admits_no_partial_result_and_keeps_cleanup_on_owner(self):
        fake = FakeMMDevice()
        fake.block_on = "collection1:3"
        try:
            with patch.object(subject, "IS_WINDOWS", True), patch.object(
                    subject, "_system_library", return_value=fake.library), patch.object(
                    subject, "CLEANUP_WAIT_SECONDS", 0.05):
                with self.assertRaises(subject.InventoryCleanupPending):
                    subject.observe_endpoints(timeout=1.0)
            self.assertTrue(fake.blocked.is_set())
            self.assertTrue(fake.worker.is_alive())
        finally:
            fake.resume.set()
            if fake.worker is not None:
                fake.worker.join(3)
        self.assertIsNotNone(fake.worker)
        self.assertFalse(fake.worker.is_alive())
        fake.assert_clean(self, owner_thread=fake.worker.ident)

    def test_non_windows_cli_never_claims_native_success_or_overwrites_a_report(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "inventory.json"
            with patch.object(subject, "IS_WINDOWS", False), patch.object(subject, "observe_endpoints") as observe:
                with redirect_stdout(io.StringIO()):
                    code = subject.main(["--output", str(path)])
                self.assertEqual(code, 77)
                observe.assert_not_called()
            raw = path.read_bytes()
            report = json.loads(raw)
            self.assertEqual((report["status"], report["actual_native"]), ("NOT_RUN", "NOT_RUN"))
            self.assertNotIn("endpoints", report)
            with self.assertRaises(FileExistsError):
                subject._save(path, dict(status="PASS"))
            self.assertEqual(path.read_bytes(), raw)


    def test_property_walker_retains_all_owned_keys_and_opaque_parts_twice(self):
        fake = PropertyMMDevice()
        native = subject._PropertyDiagnosticNative(fake.library, clock=fake.clock,
            adapter_instance_id=r"ROOT\OWNED_AUDIO\0000")
        self.assertEqual(native.observe(), fake.expected())
        self.assertEqual(len(native.observations), 2)
        self.assertEqual(native.observations[0], native.observations[1])
        self.assertEqual([item["endpoint"]["endpoint_id"] for item in native.observations[0]],
                         ["one", "two"])
        self.assertEqual([item["connected_connector_id"] for item in native.observations[0]],
                         ["opaque connected part one", "opaque connected part two"])
        properties = native.observations[0][0]["properties"]
        self.assertEqual(len(properties), 4)
        wave = next(row for row in properties if row["vartype"] == 65)
        self.assertEqual(bytes.fromhex(wave["hex"]), fake.property_rows["one"][1][3])
        self.assertEqual(wave["waveformat_fields"]["channels"], 2)
        self.assertEqual(wave["waveformat_fields"]["format_admission"], "NOT_PERFORMED")
        unsupported = next(row for row in properties if row["vartype"] == 0x777)
        self.assertEqual(unsupported["status"], "TYPE_NOT_DECODED")
        self.assertNotIn("value", unsupported)
        self.assertNotIn("foreign", [row[0] for row in fake.property_reads])
        self.assertEqual(len(fake.property_reads), 10)
        fake.assert_clean(self)

    def test_property_decoding_bounds_precede_pointer_access_and_do_not_invent_values(self):
        value = subject._PropVariant()
        value.vt, value.value.pointer = 0x777, 1
        self.assertEqual(subject._property_payload(value),
                         dict(vartype=0x777, status="TYPE_NOT_DECODED"))
        for vt, size in ((65, subject.MAX_PROPERTY_BLOB + 1),
                         (0x101F, subject.MAX_PROPERTY_VECTOR + 1)):
            value.vt, value.value.blob.size, value.value.blob.data = vt, size, 1
            with self.subTest(vartype=vt):
                with self.assertRaisesRegex(subject.InventoryError, "bound"):
                    subject._property_payload(value)
        value.vt, value.value.integer = 3, 0xFFFFFFFF
        self.assertEqual(subject._property_payload(value)["value"], -1)
        value.vt, value.value.integer = 11, 1
        with self.assertRaisesRegex(subject.InventoryError, "canonical"):
            subject._property_payload(value)
        empty = (subject.WORD * 1)(0)
        value.vt, value.value.pointer = 31, C.cast(empty, subject.PVOID).value
        self.assertEqual(subject._property_payload(value)["value"], "")
        self.assertEqual(subject._format_property(dict(hex="0000"))["status"],
                         "INCOMPLETE_WAVEFORMATEX")

    def test_property_primary_error_survives_clear_failure_and_all_com_owners_release(self):
        fake = PropertyMMDevice()
        fake.bad_property_pointer, fake.fail_property_clear = True, True
        native = subject._PropertyDiagnosticNative(fake.library, clock=fake.clock,
            adapter_instance_id=r"ROOT\OWNED_AUDIO\0000")
        with self.assertRaisesRegex(subject.InventoryError, "null pointer") as caught:
            native.observe()
        self.assertTrue(any("PropVariantClear" in note for note in caught.exception.__notes__))
        fake.assert_clean(self)

    def test_property_count_duplicate_and_changed_count_refuse_partial_diagnostics(self):
        for mode, message in (("large", "property count exceeds"),
                              ("duplicate", "duplicate keys"),
                              ("changed", "count changed")):
            with self.subTest(mode=mode):
                fake = PropertyMMDevice()
                if mode == "large":
                    fake.property_count_override = subject.MAX_PROPERTIES + 1
                elif mode == "duplicate":
                    fake.property_rows["one"].append(fake.property_rows["one"][0])
                else:
                    fake.change_property_count = True
                native = subject._PropertyDiagnosticNative(fake.library, clock=fake.clock,
                    adapter_instance_id=r"ROOT\OWNED_AUDIO\0000")
                with self.assertRaisesRegex(subject.InventoryError, message):
                    native.observe()
                fake.assert_clean(self)

    def test_public_property_diagnostic_checks_exact_topology_and_settles_its_worker(self):
        for changed in (False, True):
            with self.subTest(changed=changed):
                fake = PropertyMMDevice()
                expected = fake.expected()
                if changed:
                    expected[1] = dict(expected[1], endpoint_id="a different original endpoint")
                with patch.object(subject, "IS_WINDOWS", True), patch.object(
                        subject, "_system_library", return_value=fake.library):
                    if changed:
                        with self.assertRaisesRegex(subject.InventoryError, "differs from"):
                            subject.endpoint_property_diagnostics(expected, r"ROOT\OWNED_AUDIO\0000", timeout=1.0)
                    else:
                        result = subject.endpoint_property_diagnostics(expected, r"ROOT\OWNED_AUDIO\0000", timeout=1.0)
                        self.assertEqual(result["selection"], "UNCHANGED_REFUSAL")
                        self.assertEqual(len(result["property_observations"]), 2)
                        self.assertTrue(result["property_values_equal"])
                self.assertFalse(fake.worker.is_alive())
                fake.assert_clean(self, owner_thread=fake.worker.ident)

    def test_ambiguous_cli_keeps_original_failure_even_when_property_diagnostics_fail(self):
        row = dict(endpoint_id="one", adapter_device_id="topology", adapter_instance_id="owned",
                   state=1, data_flow="eRender", connector_count=1)
        rows = [row, dict(row, endpoint_id="two")]
        for diagnostic_error in (None, OSError("secondary property diagnostic")):
            with self.subTest(diagnostic_error=diagnostic_error), TemporaryDirectory() as directory:
                target = Path(directory) / "report.json"
                with patch.object(subject, "IS_WINDOWS", True), patch.object(
                        subject, "observe_endpoints", return_value=rows), patch.object(
                        subject, "endpoint_property_diagnostics",
                        return_value=dict(status="OBSERVED_AFTER_REFUSAL", selection="UNCHANGED_REFUSAL"),
                        side_effect=diagnostic_error), redirect_stdout(io.StringIO()):
                    code = subject.main(["--output", str(target), "--adapter-instance-id", "owned"])
                report = json.loads(target.read_bytes())
                self.assertEqual(code, 1)
                self.assertEqual(report["status"], "FAIL")
                self.assertIn("Exactly one", report["error"])
                self.assertIn("found 2", report["error"])
                self.assertEqual(report["endpoints"], rows)
                self.assertNotIn("selected_endpoint", report)
                if diagnostic_error:
                    self.assertIn("secondary property diagnostic", report["error_notes"][0])
                    self.assertEqual(report["endpoint_property_diagnostics"]["status"], "ERROR")



def speaker_fixture(native=None):
    native = PropertyMMDevice() if native is None else native
    native.property_rows["one"] = [
        (subject.AUDIO_ENDPOINT_PROPERTIES, 0, 19, 1),
        (subject.AUDIO_ENDPOINT_PROPERTIES, 8, 31, "{DFF21CE1-F70F-11D0-B917-00A0C9223196}"),
        # Mutable display text and an unrelated integer cannot choose the route.
        ("a45c254e-df1c-4efd-8020-67d146a850e0", 14, 31, "Misleading 16-channel name")]
    native.property_rows["two"] = [
        (subject.AUDIO_ENDPOINT_PROPERTIES, 0, 19, 2),
        (subject.AUDIO_ENDPOINT_PROPERTIES, 8, 31, "{DFF21FE3-F70F-11D0-B917-00A0C9223196}"),
        ("a45c254e-df1c-4efd-8020-67d146a850e0", 14, 31, "Speakers")]
    return native


class SpeakerSelectionContracts(unittest.TestCase):
    def observe(self, native):
        with patch.object(subject, "IS_WINDOWS", True), patch.object(
                subject, "_system_library", return_value=native.library):
            return subject.observe_selected_endpoint(r"ROOT\OWNED_AUDIO\0000",
                selection_policy="owned-speakers-v1")
        
    def settled(self, native):
        self.assertFalse(native.callback_errors)
        self.assertFalse(native.buffers)
        self.assertTrue(all(count == 0 for count in native.references.values()))
        self.assertEqual(native.initialized, 0)
        self.assertEqual(len({thread for _, thread in native.events}), 1)


    def test_public_remaining_budget_preserves_coarse_clock_cap_and_expiration(self):
        tick = 6.036
        self.assertGreater((tick + subject.MAX_SECONDS) - tick, subject.MAX_SECONDS)
        for policy in (False, True):
            def read(native, ticks):
                with patch.object(subject, "IS_WINDOWS", True), patch.object(
                        subject, "_system_library", return_value=native.library), patch.object(
                        subject.time, "monotonic", side_effect=ticks):
                    if policy:
                        return subject.observe_selected_endpoint(r"ROOT\OWNED_AUDIO\0000",
                            selection_policy="owned-speakers-v1")
                    return subject.observe_endpoints()

            with self.subTest(policy=policy, clock="same coarse tick"):
                native = speaker_fixture() if policy else FakeMMDevice()
                result = read(native, (tick, tick))
                if policy:
                    self.assertEqual(result["selected_endpoint"]["endpoint_id"], "one")
                    self.assertEqual(result["observation_passes"], 2)
                else:
                    self.assertEqual(len(result), 1)
                self.assertEqual(native.pass_number, 2)
                self.assertFalse(native.worker.is_alive())
                native.assert_clean(self, owner_thread=native.worker.ident)

            with self.subTest(policy=policy, clock="expired before native initialization"):
                native = speaker_fixture() if policy else FakeMMDevice()
                with self.assertRaisesRegex(subject.InventoryError, "time bound before COM initialization"):
                    read(native, (tick, tick + subject.MAX_SECONDS))
                self.assertFalse(native.events)
                self.assertFalse(native.buffers)
                self.assertFalse(native.callback_errors)
                self.assertEqual(native.initialized, 0)
                self.assertTrue(all(value == 0 for value in native.references.values()))

    def test_real_walker_selects_typed_owned_speaker_without_names_or_order(self):
        native = speaker_fixture()
        native.snapshots = [list(reversed(rows)) for rows in native.snapshots]
        result = self.observe(native)
        self.assertEqual(result["selected_endpoint"]["endpoint_id"], "one")
        self.assertEqual(result["selection_policy"], "owned-speakers-v1")
        self.assertEqual(result["observation_passes"], 2)
        self.assertEqual(result["selection_observations"][0], result["selection_observations"][1])
        self.assertEqual(len(result["selection_observations"][0]), 2)
        self.assertEqual(result["selection_observations"][0][0]["connected_connector_id"],
                         "opaque connected part one")
        self.assertFalse(any(endpoint == "foreign" for endpoint, _ in native.property_reads))
        self.settled(native)

    def test_zero_or_multiple_native_speaker_matches_remain_refused(self):
        for count in (0, 2):
            with self.subTest(matches=count):
                native = speaker_fixture()
                if count == 0:
                    native.property_rows["one"] = list(native.property_rows["two"])
                else:
                    native.property_rows["two"] = list(native.property_rows["one"])
                with self.assertRaisesRegex(subject.InventoryError, "Exactly one") as caught:
                    self.observe(native)
                evidence = caught.exception.endpoint_selection_observation
                self.assertIsNone(evidence["selected_endpoint"])
                self.assertEqual(len(evidence["selection_observations"]), 2)
                self.settled(native)

    def test_wrong_native_types_missing_keys_and_invalid_guids_do_not_select(self):
        changes = ("factor-type", "jack-type", "missing", "duplicate", "guid", "range")
        for change in changes:
            with self.subTest(change=change):
                native = speaker_fixture()
                rows = native.property_rows["one"]
                if change == "factor-type":
                    rows[0] = (subject.AUDIO_ENDPOINT_PROPERTIES, 0, 31, "1")
                elif change == "jack-type":
                    rows[1] = (subject.AUDIO_ENDPOINT_PROPERTIES, 8, 19, 1)
                elif change == "missing":
                    rows.pop(1)
                elif change == "duplicate":
                    rows.append(rows[0])
                elif change == "guid":
                    rows[1] = (subject.AUDIO_ENDPOINT_PROPERTIES, 8, 31, "Speakers")
                else:
                    rows[0] = (subject.AUDIO_ENDPOINT_PROPERTIES, 0, 19, 99)
                with self.assertRaises(subject.InventoryError):
                    self.observe(native)
                self.settled(native)

    def test_changed_semantics_or_opaque_connector_between_passes_is_refused(self):
        for target in ("properties", "connector"):
            with self.subTest(target=target):
                class Changed(PropertyMMDevice):
                    def enumerate(self, *args):
                        if self.pass_number == 1:
                            if target == "properties":
                                self.property_rows["one"][0] = (subject.AUDIO_ENDPOINT_PROPERTIES, 0, 19, 2)
                            else:
                                self.snapshots[1][0]["part"] = "different opaque connected part"
                        return super().enumerate(*args)
                native = speaker_fixture(Changed())
                with self.assertRaisesRegex(subject.InventoryError, "changed between") as caught:
                    self.observe(native)
                self.assertIsNone(caught.exception.endpoint_selection_observation["selected_endpoint"])
                self.settled(native)

    def test_unknown_or_untyped_policy_stops_before_any_native_library(self):
        for value in (None, "", False, "default", "owned-speakers-v2"):
            with self.subTest(policy=value), patch.object(subject, "_system_library") as library:
                with self.assertRaises(subject.InventoryError):
                    subject.observe_selected_endpoint(r"ROOT\OWNED_AUDIO\0000", selection_policy=value)
                library.assert_not_called()

    def test_explicit_cli_retains_native_policy_observations_and_default_stays_strict(self):
        native = speaker_fixture()
        with TemporaryDirectory() as directory, redirect_stdout(io.StringIO()) as stdout, \
                patch.object(subject, "IS_WINDOWS", True), \
                patch.object(subject, "_system_library", return_value=native.library):
            path = Path(directory) / "selected.json"
            code = subject.main(["--output", str(path), "--adapter-instance-id",
                r"ROOT\OWNED_AUDIO\0000", "--selection-policy", "owned-speakers-v1"])
            report = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(code, 0)
            self.assertEqual(report["status"], "PASS")
            self.assertEqual(report["selected_endpoint"]["endpoint_id"], "one")
            self.assertEqual(len(report["selection_observations"]), 2)
            self.assertFalse(report["default_routing_changed"])
            self.assertEqual(json.loads(stdout.getvalue()), report)
        self.settled(native)
        with self.assertRaisesRegex(subject.InventoryError, "Exactly one"):
            subject.select_endpoint(native.expected(), r"ROOT\OWNED_AUDIO\0000")


if __name__ == "__main__":
    unittest.main()

