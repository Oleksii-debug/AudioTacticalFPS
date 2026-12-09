"""Portable ABI and ownership contracts; fake COM never claims native Windows observation."""
from contextlib import redirect_stdout
import ctypes as C
import importlib.util
import io
import json
import math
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
                   form_factor=1, form_vt=19)
        self.snapshots = snapshots or [[row], [dict(row)]]
        self.objects, self.buffers, self.events, self.callback_errors = [], {}, [], []
        self.names, self.references = {}, {}
        self.pass_number, self.initialized, self.cleared = 0, 0, 0
        self.cleared_types = []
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
        self.cleared_types.append(value.vt)
        if value.vt == 31 and value.value.pointer:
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
        def property_value(this, key, output):
            expected = UUID("1da5d803-d492-4edd-8c23-e0c0ffee7f0e").bytes_le
            if bytes(key.contents.fmtid) != expected or key.contents.pid != 0:
                return FAILURE
            output.contents.vt = row["form_vt"]
            if row["form_vt"] == 19:
                # Write the Windows ULONG at the native union offset rather
                # than relying on the production union's attribute spelling.
                C.cast(C.byref(output.contents.value), C.POINTER(subject.DWORD))[0] = row["form_factor"]
            elif row["form_vt"] == 31:
                pointer = subject.PVOID()
                self.string(C.byref(pointer), str(row["form_factor"]))
                output.contents.value.pointer = pointer.value
            return 0
        def properties(this, mode, out):
            if mode != 0:
                return FAILURE
            store = self.com("endpoint-properties", {
                5: ([C.POINTER(subject._PropertyKey), C.POINTER(subject._PropVariant)], property_value)})
            return self.out(out, store)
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
            4: ([subject.DWORD, C.POINTER(subject.PVOID)], properties),
            5: ([C.POINTER(subject.PVOID)], lambda this, out: self.string(out, row["endpoint"])),
            6: ([C.POINTER(subject.DWORD)], lambda this, out: self.number(out, row["state"])),
        })

    def adapter(self, this, identity, output):
        rows = [row for row in self.current_rows if row["adapter"] == identity]
        if not rows:
            return FAILURE
        row = rows[0]
        if any((other["instance"], other["vt"]) != (row["instance"], row["vt"]) for other in rows):
            return FAILURE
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
        self.assertEqual(bytes(subject.FORM_FACTOR.fmtid), UUID("1da5d803-d492-4edd-8c23-e0c0ffee7f0e").bytes_le)
        self.assertEqual(subject.FORM_FACTOR.pid, 0)
        self.assertEqual((subject.SPEAKERS, C.sizeof(subject.DWORD)), (1, 4))

    def test_actual_walker_follows_topology_twice_and_frees_every_owned_result(self):
        fake = FakeMMDevice()
        native = subject._Native(fake.library, clock=fake.clock)
        rows = native.observe()
        self.assertEqual(rows, [dict(endpoint_id="opaque endpoint/Україна&{x}",
            adapter_device_id="opaque topology node", adapter_instance_id=r"ROOT\OWNED_AUDIO\0000",
            state=1, data_flow="eRender", connector_count=1, form_factor=1)])
        self.assertEqual(subject.select_endpoint(rows, r"ROOT\OWNED_AUDIO\0000"), rows[0]["endpoint_id"])
        self.assertEqual((fake.pass_number, fake.cleared), (2, 4))
        self.assertEqual(fake.cleared_types, [31, 19, 31, 19])
        fake.assert_clean(self)

    def test_native_speakers_and_line_share_adapter_but_require_explicit_selection(self):
        fake = FakeMMDevice()
        for rows in fake.snapshots:
            rows.append(dict(rows[0], endpoint="another opaque Line output", form_factor=2))
        rows = subject._Native(fake.library, clock=fake.clock).observe()
        self.assertEqual(len(rows), 2)
        self.assertEqual({row["form_factor"] for row in rows}, {1, 2})
        self.assertEqual({row["adapter_instance_id"] for row in rows}, {r"ROOT\OWNED_AUDIO\0000"})
        with self.assertRaisesRegex(subject.InventoryError, "found 2"):
            subject.select_endpoint(rows, r"ROOT\OWNED_AUDIO\0000")
        self.assertEqual(subject.select_endpoint(rows, r"ROOT\OWNED_AUDIO\0000", form_factor=1),
                         "opaque endpoint/Україна&{x}")
        self.assertEqual((fake.pass_number, fake.cleared), (2, 8))
        self.assertEqual(fake.cleared_types, [31, 19] * 4)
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

    def test_explicit_speakers_selection_is_order_independent_and_still_requires_one(self):
        speaker = dict(endpoint_id="opaque/speakers", adapter_instance_id=r"ROOT\OWNED_AUDIO\0000",
                       form_factor=1)
        line = dict(speaker, endpoint_id="opaque/line", form_factor=2)
        foreign = dict(speaker, endpoint_id="opaque/foreign", adapter_instance_id=r"ROOT\OTHER\0000")
        for rows in ([line, foreign, speaker], [speaker, line, foreign]):
            with self.subTest(order=[row["endpoint_id"] for row in rows]):
                self.assertEqual(subject.select_endpoint(rows, speaker["adapter_instance_id"], form_factor=1),
                                 speaker["endpoint_id"])
        with self.assertRaisesRegex(subject.InventoryError, "found 0"):
            subject.select_endpoint([line, foreign], speaker["adapter_instance_id"], form_factor=1)
        with self.assertRaisesRegex(subject.InventoryError, "found 2"):
            subject.select_endpoint([speaker, line, dict(speaker, endpoint_id="opaque/second-speakers")],
                                    speaker["adapter_instance_id"], form_factor=1)

    def test_form_factor_selection_rejects_untyped_missing_and_out_of_range_metadata(self):
        row = dict(endpoint_id="opaque/speakers", adapter_instance_id=r"ROOT\OWNED_AUDIO\0000", form_factor=1)
        invalid = (True, False, -1, 11, 0xFFFFFFFF, 1.0, "1", [], {})
        for factor in invalid:
            with self.subTest(requested=factor), self.assertRaises(subject.InventoryError):
                subject.select_endpoint([row], row["adapter_instance_id"], form_factor=factor)
        for factor in (*invalid, None):
            for requested in (None, 1):
                with self.subTest(observed=factor, requested=requested), self.assertRaises(subject.InventoryError):
                    subject.select_endpoint([dict(row, form_factor=factor)], row["adapter_instance_id"],
                                            form_factor=requested)
        missing = {key: value for key, value in row.items() if key != "form_factor"}
        with self.assertRaises(subject.InventoryError):
            subject.select_endpoint([missing], row["adapter_instance_id"], form_factor=1)
        malformed_other_adapter = dict(row, endpoint_id="opaque/foreign",
                                      adapter_instance_id="another adapter", form_factor=True)
        with self.assertRaises(subject.InventoryError):
            subject.select_endpoint([row, malformed_other_adapter], row["adapter_instance_id"], form_factor=1)

    def test_explicit_form_factor_never_hides_duplicate_endpoint_ids(self):
        row = dict(endpoint_id="same opaque id", adapter_instance_id=r"ROOT\OWNED_AUDIO\0000", form_factor=1)
        with self.assertRaisesRegex(subject.InventoryError, "duplicate endpoint"):
            subject.select_endpoint([row, dict(row, form_factor=2)], row["adapter_instance_id"], form_factor=1)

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

    def test_native_form_factor_requires_ui4_and_cleans_both_property_values(self):
        for vt in (0, 3, 31, 19 | 0x1000):
            with self.subTest(vt=vt):
                fake = FakeMMDevice()
                fake.snapshots[0][0]["form_vt"] = vt
                with self.assertRaisesRegex(subject.InventoryError, "not a VT_UI4"):
                    subject._Native(fake.library, clock=fake.clock).observe()
                self.assertEqual(fake.cleared_types, [31, vt])
                fake.assert_clean(self)
        for factor in (11, 0xFFFFFFFF):
            with self.subTest(form_factor=factor):
                fake = FakeMMDevice()
                fake.snapshots[0][0]["form_factor"] = factor
                with self.assertRaisesRegex(subject.InventoryError, "outside the native enumeration"):
                    subject._Native(fake.library, clock=fake.clock).observe()
                self.assertEqual(fake.cleared_types, [31, 19])
                fake.assert_clean(self)

    def test_second_observation_rejects_form_factor_change_and_keeps_native_cleanup(self):
        fake = FakeMMDevice()
        fake.snapshots[1][0]["form_factor"] = 2
        with self.assertRaisesRegex(subject.InventoryError, "changed between"):
            subject._Native(fake.library, clock=fake.clock).observe()
        self.assertEqual(fake.cleared_types, [31, 19, 31, 19])
        fake.assert_clean(self)

    def test_form_factor_error_is_primary_when_endpoint_cleanup_also_fails(self):
        fake = FakeMMDevice()
        fake.snapshots[0][0]["form_vt"] = 31
        original_clear = fake.library.PropVariantClear.call
        def failed_endpoint_clear(pointer):
            result = original_clear(pointer)
            return FAILURE if fake.cleared == 2 else result
        fake.library.PropVariantClear.call = failed_endpoint_clear
        native = subject._Native(fake.library, clock=fake.clock)
        original_release = native.release
        def failed_endpoint_release(pointer):
            original_release(pointer)
            if fake.names[pointer.value] == "endpoint-properties":
                raise OSError("secondary endpoint property store release")
        with patch.object(native, "release", failed_endpoint_release):
            with self.assertRaisesRegex(subject.InventoryError, "not a VT_UI4") as caught:
                native.observe()
        self.assertIn("PropVariantClear", "\n".join(caught.exception.__notes__))
        self.assertIn("secondary endpoint property store release", "\n".join(caught.exception.__notes__))
        self.assertEqual(fake.cleared_types, [31, 31])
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

    def test_worker_deadline_rounding_never_increases_the_validated_budget(self):
        native_type = subject._Native
        for timeout, start in ((10.0, math.nextafter(512.0, 0.0)),
                               (0.25, math.nextafter(4.0, 0.0))):
            with self.subTest(timeout=timeout):
                # Both clock readings agree, but subtraction of the rounded
                # deadline exceeds the original validated caller budget.
                self.assertGreater((start + timeout) - start, timeout)
                fake, budgets = FakeMMDevice(), []
                def admitted(library, *, timeout):
                    budgets.append(timeout)
                    return native_type(library, timeout=timeout, clock=fake.clock)
                with patch.object(subject, "IS_WINDOWS", True), patch.object(
                        subject, "_system_library", return_value=fake.library), patch.object(
                        subject.time, "monotonic", side_effect=[start, start]), patch.object(
                        subject, "_Native", side_effect=admitted):
                    rows = subject.observe_endpoints(timeout=timeout)
                self.assertEqual(len(rows), 1)
                self.assertEqual(budgets, [timeout])
                self.assertFalse(fake.worker.is_alive())
                fake.assert_clean(self, owner_thread=fake.worker.ident)

    def test_worker_deadline_rejects_expired_or_nonfinite_remaining_time(self):
        for observed in (110.0, 111.0, math.inf, -math.inf, math.nan):
            with self.subTest(observed=observed):
                with patch.object(subject, "IS_WINDOWS", True), patch.object(
                        subject, "_system_library"), patch.object(
                        subject.time, "monotonic", side_effect=[100.0, observed]), patch.object(
                        subject, "_Native") as native:
                    with self.assertRaisesRegex(subject.InventoryError, "finite time bound"):
                        subject.observe_endpoints(timeout=10.0)
                native.assert_not_called()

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

    def test_cli_speakers_selection_retains_requested_factor_and_complete_native_row(self):
        speaker = dict(endpoint_id="opaque/speakers", adapter_device_id="adapter topology",
                       adapter_instance_id=r"ROOT\OWNED_AUDIO\0000", state=1,
                       data_flow="eRender", connector_count=1, form_factor=1)
        line = dict(speaker, endpoint_id="opaque/line", form_factor=2)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "inventory.json"
            with patch.object(subject, "IS_WINDOWS", True), patch.object(
                    subject, "observe_endpoints", return_value=[line, speaker]) as observe, \
                    redirect_stdout(io.StringIO()):
                code = subject.main(["--output", str(path), "--adapter-instance-id",
                                     speaker["adapter_instance_id"], "--form-factor", "speakers"])
            self.assertEqual(code, 0)
            observe.assert_called_once_with(timeout=subject.MAX_SECONDS)
            report = json.loads(path.read_bytes())
            self.assertEqual((report["status"], report["requested_form_factor"]), ("PASS", 1))
            self.assertEqual(report["requested_adapter_instance_id"], speaker["adapter_instance_id"])
            self.assertEqual(report["selected_endpoint"], speaker)
            self.assertEqual(report["endpoints"], [line, speaker])
            self.assertEqual((report["endpoint_count"], report["observation_passes"]), (2, 2))
            self.assertFalse(report["default_routing_changed"])

    def test_cli_explicit_form_requires_owned_adapter_before_any_observation(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "inventory.json"
            with patch.object(subject, "IS_WINDOWS", True), patch.object(subject, "observe_endpoints") as observe, \
                    redirect_stdout(io.StringIO()):
                code = subject.main(["--output", str(path), "--form-factor", "speakers"])
            self.assertEqual(code, 1)
            observe.assert_not_called()
            report = json.loads(path.read_bytes())
            self.assertEqual((report["status"], report["actual_native"]), ("FAIL", "NOT_RUN"))
            self.assertIn("requires the complete owned adapter", report["error"])
            self.assertNotIn("selected_endpoint", report)

    def test_cli_adapter_only_does_not_infer_speakers_from_ambiguous_inventory(self):
        speaker = dict(endpoint_id="opaque/speakers", adapter_instance_id=r"ROOT\OWNED_AUDIO\0000", form_factor=1)
        line = dict(speaker, endpoint_id="opaque/line", form_factor=2)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "inventory.json"
            with patch.object(subject, "IS_WINDOWS", True), patch.object(
                    subject, "observe_endpoints", return_value=[speaker, line]), redirect_stdout(io.StringIO()):
                code = subject.main(["--output", str(path), "--adapter-instance-id", speaker["adapter_instance_id"]])
            self.assertEqual(code, 1)
            report = json.loads(path.read_bytes())
            self.assertEqual(report["status"], "FAIL")
            self.assertIn("found 2", report["error"])
            self.assertNotIn("requested_form_factor", report)
            self.assertNotIn("selected_endpoint", report)


if __name__ == "__main__":
    unittest.main()

