"""Portable ABI and ownership contracts; fake COM never claims native Windows observation."""
from contextlib import redirect_stdout
import ctypes as C
import importlib.util
import io
import json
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
                   instance=r"ROOT\OWNED_AUDIO\0000", state=1, flow=0, connectors=1, vt=31,
                   category="b961f7fd-8c2d-4378-9da3-5a3a89511b74")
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
        table = (subject.PVOID * 13)()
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
            def owned(output, pointer, operation):
                self.out(output, pointer)
                return row.get(operation, 0)
            def subtype(this, output):
                output[0] = subject._GUID.parse(row["category"])
                return row.get("subtype_result", 0)
            pin_topology = self.com("pin-topology", {8: ([C.POINTER(subject.PVOID)],
                lambda this, out: self.string(out, row.get("pin_adapter", row["adapter"])))})
            part = self.com("connected-part", {
                7: ([C.POINTER(subject._GUID)], subtype),
                12: ([C.POINTER(subject.PVOID)],
                     lambda this, out: owned(out, pin_topology, "pin_topology_result")),
            })
            def part_query(this, iid, out):
                if bytes(iid.contents) != UUID("ae2de0e4-5bca-4f2d-aa46-5d13f8fdb3a9").bytes_le:
                    return FAILURE
                return owned(out, part, "part_query_result")
            connected = self.com("connected-connector", {
                0: ([C.POINTER(subject._GUID), C.POINTER(subject.PVOID)], part_query),
            })
            connector = self.com("connector", {
                8: ([C.POINTER(subject.PVOID)],
                    lambda this, out: owned(out, connected, "connected_result")),
                10: ([C.POINTER(subject.PVOID)], lambda this, out: self.string(out, row["adapter"])),
            })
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
        rows = [row for row in self.current_rows if row["adapter"] == identity]
        # Multiple endpoints may share one adapter; that adapter's properties agree.
        assert rows and len({(row["instance"], row["vt"]) for row in rows}) == 1
        row = rows[0]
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


class RenderEndpointContracts(unittest.TestCase):
    def test_reviewed_native_abi_and_property_identity(self):
        self.assertEqual((C.sizeof(subject.HRESULT), C.sizeof(subject.DWORD)), (4, 4))
        self.assertEqual((C.sizeof(subject._GUID), C.sizeof(subject._PropertyKey)), (16, 20))
        self.assertEqual((C.sizeof(subject._PropVariant), subject._PropVariant.value.offset), (24, 8))
        self.assertEqual(bytes(subject.INSTANCE_ID.fmtid), UUID("78c34fc8-104a-4aca-9ea4-524d52996e57").bytes_le)
        self.assertEqual(subject.INSTANCE_ID.pid, 256)
        self.assertEqual(bytes(subject.IID_PART), UUID("ae2de0e4-5bca-4f2d-aa46-5d13f8fdb3a9").bytes_le)

    def test_actual_walker_follows_topology_twice_and_frees_every_owned_result(self):
        fake = FakeMMDevice()
        native = subject._Native(fake.library, clock=fake.clock)
        rows = native.observe()
        self.assertEqual(rows, [dict(endpoint_id="opaque endpoint/Україна&{x}",
            adapter_device_id="opaque topology node", adapter_instance_id=r"ROOT\OWNED_AUDIO\0000",
            state=1, data_flow="eRender", connector_count=1,
            adapter_pin_category="b961f7fd-8c2d-4378-9da3-5a3a89511b74")])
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

    def test_two_native_output_categories_select_only_the_exact_required_adapter_pin(self):
        fake = FakeMMDevice()
        first = fake.snapshots[0][0]
        second = dict(first, endpoint="opaque/second", category="b961f7fd-8c2d-4378-9da3-5a3a89511b75")
        fake.snapshots = [[first, second], [dict(second), dict(first)]]
        rows = subject._Native(fake.library, clock=fake.clock).observe()
        self.assertEqual(len(rows), 2)
        self.assertEqual(subject.select_endpoint(rows, first["instance"],
            required_pin_category=first["category"]), first["endpoint"])
        with self.assertRaisesRegex(subject.InventoryError, "found 2"):
            subject.select_endpoint(rows, first["instance"])
        self.assertEqual((fake.pass_number, fake.cleared), (2, 4))
        fake.assert_clean(self)
        with TemporaryDirectory() as directory:
            report_path = Path(directory) / "synthetic-inventory.json"
            with patch.object(subject, "IS_WINDOWS", True), patch.object(
                    subject, "observe_endpoints", return_value=rows), redirect_stdout(io.StringIO()):
                code = subject.main(["--output", str(report_path), "--adapter-instance-id", first["instance"],
                                     "--required-pin-category", first["category"]])
            self.assertEqual(code, 0)
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(report["required_pin_category"], first["category"])
            self.assertEqual(report["selected_endpoint"]["endpoint_id"], first["endpoint"])
            self.assertEqual(report["endpoint_count"], 2)

    def test_required_category_refuses_missing_unknown_duplicate_and_wrong_native_mappings(self):
        fake = FakeMMDevice()
        row = subject._Native(fake.library, clock=fake.clock).observe()[0]
        required = "b961f7fd-8c2d-4378-9da3-5a3a89511b74"
        other = "b961f7fd-8c2d-4378-9da3-5a3a89511b75"
        for category in (None, "", "00000000-0000-0000-0000-000000000000", required.upper()):
            malformed = dict(row, endpoint_id="opaque/unknown", adapter_pin_category=category)
            with self.subTest(category=category), self.assertRaisesRegex(subject.InventoryError, "missing or unknown"):
                subject.select_endpoint([row, malformed], row["adapter_instance_id"], required_pin_category=required)
        missing = dict(row)
        missing.pop("adapter_pin_category")
        with self.assertRaisesRegex(subject.InventoryError, "missing or unknown"):
            subject.select_endpoint([missing], row["adapter_instance_id"], required_pin_category=required)
        for category in (required, other):
            duplicate = dict(row, adapter_pin_category=category)
            with self.subTest(duplicate=category), self.assertRaisesRegex(subject.InventoryError, "duplicate native"):
                subject.select_endpoint([duplicate, dict(duplicate, endpoint_id="opaque/duplicate")],
                    row["adapter_instance_id"], required_pin_category=required)
        with self.assertRaisesRegex(subject.InventoryError, "found 0"):
            subject.select_endpoint([dict(row, adapter_pin_category=other)],
                row["adapter_instance_id"], required_pin_category=required)
        with self.assertRaisesRegex(subject.InventoryError, "exact admitted INF"):
            subject.select_endpoint([row], row["adapter_instance_id"], required_pin_category=other)
        with self.assertRaisesRegex(subject.InventoryError, "duplicate endpoint IDs"):
            subject.select_endpoint([row, dict(row, adapter_pin_category=other)],
                row["adapter_instance_id"], required_pin_category=required)
        for field, value in (("state", True), ("state", 2), ("data_flow", "eCapture"),
                             ("connector_count", True), ("connector_count", 2), ("adapter_device_id", ""),
                             ("endpoint_id", "default")):
            with self.subTest(field=field, value=value), self.assertRaises(subject.InventoryError):
                subject.select_endpoint([dict(row, **{field: value})],
                    row["adapter_instance_id"], required_pin_category=required)
        fake.assert_clean(self)

    def test_connected_pin_topology_must_match_before_its_category_is_read(self):
        fake = FakeMMDevice()
        fake.snapshots[0][0]["pin_adapter"] = "foreign topology"
        with self.assertRaisesRegex(subject.InventoryError, "different adapter topology"):
            subject._Native(fake.library, clock=fake.clock).observe()
        self.assertNotIn("connected-part:7", [name for name, _ in fake.events])
        fake.assert_clean(self)

    def test_second_observation_refuses_a_changed_connected_pin_category(self):
        fake = FakeMMDevice()
        fake.snapshots[1][0]["category"] = "b961f7fd-8c2d-4378-9da3-5a3a89511b75"
        with self.assertRaisesRegex(subject.InventoryError, "changed between"):
            subject._Native(fake.library, clock=fake.clock).observe()
        fake.assert_clean(self)

    def test_connected_interface_and_subtype_failures_release_every_acquired_reference(self):
        for operation, label in (("connected_result", "IConnector.GetConnectedTo"),
                                 ("part_query_result", "QueryInterface"),
                                 ("pin_topology_result", "GetTopologyObject"),
                                 ("subtype_result", "GetSubType")):
            fake = FakeMMDevice()
            fake.snapshots[0][0][operation] = FAILURE
            with self.subTest(operation=operation), self.assertRaisesRegex(subject.InventoryError, label):
                subject._Native(fake.library, clock=fake.clock).observe()
            fake.assert_clean(self)

    def test_subtype_primary_error_survives_connected_reference_cleanup_failures(self):
        fake = FakeMMDevice()
        fake.snapshots[0][0]["subtype_result"] = FAILURE
        fake.uninitialize_error = OSError("secondary apartment cleanup")
        native = subject._Native(fake.library, clock=fake.clock)
        release = native.release
        def failed_release(pointer):
            release(pointer)
            if fake.names[pointer.value] in ("connected-part", "connected-connector"):
                raise OSError("secondary " + fake.names[pointer.value] + " cleanup")
        with patch.object(native, "release", failed_release):
            with self.assertRaisesRegex(subject.InventoryError, "GetSubType") as caught:
                native.observe()
        notes = "\n".join(caught.exception.__notes__)
        self.assertIn("secondary connected-part cleanup", notes)
        self.assertIn("secondary connected-connector cleanup", notes)
        self.assertIn("secondary apartment cleanup", notes)
        fake.assert_clean(self)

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


if __name__ == "__main__":
    unittest.main()

