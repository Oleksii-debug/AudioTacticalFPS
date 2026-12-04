"""Finite actual-buffer contracts for the exact-owned SCM API core.

All native entry points below are ordinary ctypes callbacks over caller-owned
buffers. These tests do not open the SCM, a registry key, a device or a driver.
They do not create Windows services or execute DeleteService.
"""
from __future__ import annotations

import base64
import copy
import ctypes as C
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

PATH = Path(__file__).resolve().parents[2] / "scripts" / "owned_vbcable_service.py"
SPEC = importlib.util.spec_from_file_location("_owned_service_core_contracts", PATH)
core = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = core
SPEC.loader.exec_module(core)

ROOT = r"ROOT\MEDIA\0000"
CHILDREN = [r"SWD\MMDEVAPI\{0.0.0.00000000}.{00000000-0000-0000-0000-00000000000%d}" % n
            for n in (1, 2, 3)]
TARGET = dict(service="VBAudioVACMME", device_id=ROOT, children=CHILDREN,
    service_image_raw=r"\SystemRoot\System32\DriverStore\FileRepository\vbmmecable64_win10.inf_amd64_9ed1e8995f3f9e21\vbaudio_cable64_win10.sys",
    service_type=1, service_start=3, service_error_control=1)
STATUS_KEYS = [name for name, _ in core.ServiceStatus._fields_]


def wide(pointer, maximum=4096):
    values = C.cast(pointer, C.POINTER(core.U16))
    raw = bytearray()
    for index in range(maximum):
        unit = int(values[index])
        if unit == 0:
            return bytes(raw).decode("utf-16-le")
        raw.extend(unit.to_bytes(2, "little"))
    raise AssertionError("The fixture input has no bounded UTF-16 terminator.")


class Clock:
    frequency = 1000
    def __init__(self):
        self.value, self.reads, self.fail_read = 100000, 0, None
    def ticks(self):
        self.reads += 1
        if self.fail_read == self.reads:
            raise OSError("finite QPC fixture failure")
        return self.value
    def deadline(self, phase):
        seconds = 5 if phase == "baseline" else 15
        return dict(clock="WINDOWS_QPC", frequency=self.frequency, started_ticks=self.value,
                    deadline_ticks=self.value + seconds * self.frequency, maximum_seconds=seconds)


class ApiFixture:
    """Real ctypes ABI callbacks with finite ordinary output-buffer changes."""
    manager = 0x123456789ABC
    service = 0x23456789ABCD

    def __init__(self, phase="baseline"):
        self.phase, self.clock = phase, Clock()
        self.deadline_value = self.clock.deadline(phase)
        self.error = 777
        self.returns, self.errors, self.after = {}, {}, {}
        self.calls, self.close_handles = [], []
        self.config_calls = self.status_calls = 0
        self.config_override = {}
        self.second_config_override = {}
        self.config_pointer = None
        self.config_raw_mutator = None
        self.configs = []
        self.status_overrides = []
        self.consumer_values = [ROOT] if phase == "baseline" else []
        self.consumer_size = 1024
        self.consumer_raw = None
        self.consumer_flags = []
        self.consumer_reads = 0
        self.second_consumer_values = None
        self.node_results = {}
        self.dependent_count = 0
        self.dependent_reads, self.second_dependent_count = 0, None
        self.dependent_needed = 987654321  # Undefined on success; never a used length.
        self.advapi, self.cfgmgr = SimpleNamespace(), SimpleNamespace()
        self.callbacks = []

        def bind(library, name, result, arguments, implementation):
            def callback(*args):
                self.calls.append((name, args))
                if name in self.errors:
                    self.error = self.errors[name]
                value = implementation(*args)
                if name in self.returns:
                    value = self.returns[name]
                after = self.after.get(name)
                if after is not None:
                    after()
                return value
            function = C.CFUNCTYPE(result, *arguments)(callback)
            self.callbacks.append(function)
            setattr(library, name, function)

        bind(self.advapi, "OpenSCManagerW", core.HANDLE,
             [core.HANDLE, core.HANDLE, core.U32], lambda *args: self.manager)
        bind(self.advapi, "OpenServiceW", core.HANDLE,
             [core.HANDLE, C.POINTER(core.U16), core.U32], lambda *args: self.service)
        bind(self.advapi, "QueryServiceConfigW", C.c_int32,
             [core.HANDLE, core.HANDLE, core.U32, C.POINTER(core.U32)], self.config)
        bind(self.advapi, "QueryServiceStatusEx", C.c_int32,
             [core.HANDLE, core.U32, core.HANDLE, core.U32, C.POINTER(core.U32)], self.status)
        bind(self.advapi, "EnumDependentServicesW", C.c_int32,
             [core.HANDLE, core.U32, core.HANDLE, core.U32, C.POINTER(core.U32), C.POINTER(core.U32)],
             self.dependents)
        bind(self.advapi, "DeleteService", C.c_int32, [core.HANDLE], lambda *args: 1)
        bind(self.advapi, "CloseServiceHandle", C.c_int32, [core.HANDLE], self.close)
        bind(self.cfgmgr, "CM_Get_Device_ID_List_SizeW", core.U32,
             [C.POINTER(core.U32), C.POINTER(core.U16), core.U32], self.consumer_length)
        bind(self.cfgmgr, "CM_Get_Device_ID_ListW", core.U32,
             [C.POINTER(core.U16), C.POINTER(core.U16), core.U32, core.U32], self.consumer_list)
        bind(self.cfgmgr, "CM_Locate_DevNodeW", core.U32,
             [C.POINTER(core.U32), C.POINTER(core.U16), core.U32], self.locate)

    def config(self, service, buffer, size, needed):
        self.config_calls += 1
        value = dict(service_type=1, start_type=3 if self.phase == "baseline" else 4,
            error_control=1, binary=TARGET["service_image_raw"], group="MediaFixture",
            tag=17, dependencies=["FixtureA", "+FixtureGroup"], start_name=r"\Driver\VBAudioVACMME",
            display_name="VB-Audio Virtual Cable (WDM)")
        value.update(self.config_override)
        if self.config_calls == 2:
            value.update(self.second_config_override)
        structure = core.QueryConfig.from_address(buffer)
        for name in ("service_type", "start_type", "error_control", "tag"):
            setattr(structure, name, value[name])
        offset = C.sizeof(core.QueryConfig)
        for name in ("binary", "group", "dependencies", "start_name", "display_name"):
            item = value[name]
            if item is None:
                setattr(structure, name, None)
                continue
            if name == "dependencies":
                text = "\0".join(item) + "\0\0" if item else "\0"
            else:
                text = item + "\0"
            raw = text.encode("utf-16-le")
            if offset + len(raw) > size:
                return 0
            C.memmove(buffer + offset, raw, len(raw))
            setattr(structure, name, buffer + offset)
            offset += len(raw)
        if self.config_pointer is not None:
            field, adjustment = self.config_pointer
            setattr(structure, field, None if adjustment is None else buffer + adjustment)
        if self.config_raw_mutator is not None:
            self.config_raw_mutator(buffer, size, structure)
        needed[0] = 0xFFFFFFFF  # Undefined after success.
        self.configs.append(value)
        return 1

    def status(self, service, level, buffer, size, needed):
        index = self.status_calls
        self.status_calls += 1
        value = dict(zip(STATUS_KEYS, [1, 4 if self.phase == "baseline" else 1, 0, 31, 0, 0, 0, 0, 0]))
        if index < len(self.status_overrides):
            value.update(self.status_overrides[index])
        structure = core.ServiceStatus.from_address(buffer)
        for name, item in value.items():
            setattr(structure, name, item)
        needed[0] = 0xFFFFFFFF
        return 1

    def dependents(self, service, state, buffer, size, needed, count):
        self.dependent_reads += 1
        value = self.second_dependent_count if self.dependent_reads == 2 and self.second_dependent_count is not None else self.dependent_count
        needed[0], count[0] = self.dependent_needed, value
        return 1

    def consumer_length(self, output, name, flags):
        self.consumer_flags.append((wide(name), flags, "size"))
        output[0] = self.consumer_size
        return 0

    def consumer_list(self, name, buffer, size, flags):
        self.consumer_flags.append((wide(name), flags, "data"))
        self.consumer_reads += 1
        values = self.second_consumer_values if self.consumer_reads == 2 and self.second_consumer_values is not None else self.consumer_values
        raw = self.consumer_raw
        if raw is None:
            text = "\0".join(values) + "\0\0" if values else "\0"
            raw = text.encode("utf-16-le")
        C.memmove(buffer, raw, min(len(raw), size * 2))
        return 0

    def locate(self, output, name, flags):
        value = self.node_results.get((wide(name), flags), (13, 0))
        output[0] = value[1]
        return value[0]

    def close(self, handle):
        self.close_handles.append(handle)
        return 1

    def native(self):
        deadline = core.Deadline(self.clock, self.deadline_value, self.phase)
        return core.Native(self.advapi, self.cfgmgr, deadline, lambda: self.error)

    def run(self, *, baseline=None, target=TARGET):
        self.api = self.native()
        return core.perform(self.api, self.phase, copy.deepcopy(target), baseline=baseline)

    def names(self):
        return [name for name, _ in self.calls]

    def expire(self):
        self.clock.value = self.deadline_value["deadline_ticks"] + 1


def baseline():
    fixture = ApiFixture()
    result = fixture.run()
    if result["status"] != "COMPLETE_BASELINE":
        raise AssertionError(result)
    return result


class OwnedServiceAbiContracts(unittest.TestCase):
    def test_actual_ctypes_structures_use_uint32_pointer_width_and_only_documented_calls(self):
        fixture = ApiFixture()
        api = fixture.native()
        self.assertEqual(C.sizeof(core.QueryConfig), 64)
        self.assertEqual(C.sizeof(core.ServiceStatus), 36)
        self.assertEqual(C.sizeof(core.U32), 4)
        self.assertEqual(C.sizeof(core.U16), 2)
        self.assertEqual(set(api.functions), {
            "OpenSCManagerW", "OpenServiceW", "QueryServiceConfigW", "QueryServiceStatusEx",
            "EnumDependentServicesW", "DeleteService", "CloseServiceHandle",
            "CM_Get_Device_ID_List_SizeW", "CM_Get_Device_ID_ListW", "CM_Locate_DevNodeW"})
        self.assertIs(api.functions["OpenServiceW"].restype, C.c_void_p)
        self.assertEqual(api.functions["QueryServiceConfigW"].argtypes,
            [C.c_void_p, C.c_void_p, C.c_uint32, C.POINTER(C.c_uint32)])
        self.assertEqual(core.CM_FLAGS, 0x10000042)
        self.assertEqual(core.CM_FLAGS & 0x100, 0)

    def test_actual_config_buffer_retains_every_field_and_does_not_treat_needed_as_used_size(self):
        fixture = ApiFixture()
        result = fixture.run()
        self.assertEqual(result["status"], "COMPLETE_BASELINE")
        self.assertEqual(result["configuration"], fixture.configs[0])
        row = next(item for item in result["trace"] if item["api"] == "QueryServiceConfigW")
        self.assertEqual(len(base64.b64decode(row["buffer_base64"])), 8192)
        self.assertEqual(row["bytes_needed"], 0xFFFFFFFF)
        self.assertFalse(row["bytes_needed_valid"])
        self.assertEqual(row["configuration"]["dependencies"], ["FixtureA", "+FixtureGroup"])
        self.assertEqual(row["configuration"]["start_name"], r"\Driver\VBAudioVACMME")
        self.assertEqual(row["configuration"]["tag"], 17)
        self.assertEqual(fixture.close_handles, [fixture.service, fixture.manager])

    def test_high_pointer_handles_are_not_truncated_and_rights_are_minimal(self):
        for phase in ("baseline", "finalize"):
            with self.subTest(phase=phase):
                fixture = ApiFixture(phase)
                result = fixture.run(baseline=baseline() if phase == "finalize" else None)
                self.assertIsNone(result["error"])
                manager = next(row for row in result["trace"] if row["api"] == "OpenSCManagerW")
                service = next(row for row in result["trace"] if row["api"] == "OpenServiceW")
                self.assertEqual(manager["returned"], fixture.manager)
                self.assertEqual(service["returned"], fixture.service)
                self.assertEqual(manager["operands"], dict(machine=None, database=None, rights=1))
                self.assertEqual(service["operands"], dict(manager=fixture.manager,
                    service="VBAudioVACMME", rights=0xD if phase == "baseline" else 0x1000D))
                self.assertEqual(fixture.close_handles, [fixture.service, fixture.manager])
                self.assertFalse(any(name in fixture.names() for name in (
                    "ControlService", "StartServiceW", "ChangeServiceConfigW", "RegDeleteKeyW")))

    def test_null_optional_config_fields_and_empty_dependencies_are_preserved_exactly(self):
        for dependency in (None, []):
            with self.subTest(dependency=dependency):
                fixture = ApiFixture()
                fixture.config_override = dict(group=None, dependencies=dependency,
                                               start_name=None, display_name=None)
                before = fixture.run()
                self.assertEqual(before["status"], "COMPLETE_BASELINE")
                after = ApiFixture("finalize")
                after.config_override = dict(fixture.config_override)
                result = after.run(baseline=before)
                self.assertEqual(result["status"], "READY_FOR_ORIGINAL_ABSENCE_GATE")
                self.assertIs(result["configuration"]["group"], None)
                self.assertEqual(result["configuration"]["dependencies"], dependency)

    def test_outside_header_unaligned_null_and_unterminated_config_pointers_refuse_before_delete(self):
        cases = [("binary", None), ("binary", 0), ("binary", 63), ("binary", 65),
                 ("binary", 8192), ("binary", 8190)]
        for pointer in cases:
            with self.subTest(pointer=pointer):
                fixture = ApiFixture("finalize")
                fixture.config_pointer = pointer
                result = fixture.run(baseline=baseline())
                self.assertEqual(result["status"], "FAIL")
                self.assertEqual(result["delete_calls"], 0)
                self.assertNotIn("DeleteService", fixture.names())
                self.assertEqual(fixture.close_handles, [fixture.service, fixture.manager])
        fixture = ApiFixture("finalize")
        def invalid_surrogate(address, size, structure):
            pointer = int(structure.binary)
            C.memmove(pointer, b"\x00\xd8\0\0", 4)
        fixture.config_raw_mutator = invalid_surrogate
        result = fixture.run(baseline=baseline())
        self.assertIn("UnicodeDecodeError", result["error"])
        self.assertNotIn("DeleteService", fixture.names())


class OwnedServiceConsumerContracts(unittest.TestCase):
    def test_complete_service_multisz_can_be_smaller_than_its_admitted_allocation(self):
        for phase in ("baseline", "finalize"):
            with self.subTest(phase=phase):
                fixture = ApiFixture(phase)
                result = fixture.run(baseline=baseline() if phase == "finalize" else None)
                self.assertIsNone(result["error"])
                self.assertEqual(fixture.consumer_flags, [
                    ("VBAudioVACMME", 0x10000042, "size"),
                    ("VBAudioVACMME", 0x10000042, "data")] * (1 if phase == "baseline" else 2))
                row = next(item for item in result["trace"] if item["api"] == "CM_Get_Device_ID_ListW")
                self.assertLess(row["used_utf16_units"], row["operands"]["buffer_utf16_units"])
                tail = base64.b64decode(row["buffer_base64"])[row["used_utf16_units"] * 2:]
                self.assertEqual(tail, b"\xff" * len(tail))

    def test_single_unit_complete_empty_list_is_distinct_from_unwritten_output(self):
        fixture = ApiFixture("finalize")
        fixture.consumer_size = 1
        result = fixture.run(baseline=baseline())
        self.assertEqual(result["consumers"], [])
        self.assertTrue(result["absence_gate_authorized"])
        fixture = ApiFixture("finalize")
        fixture.consumer_size, fixture.consumer_raw = 1, b""
        result = fixture.run(baseline=baseline())
        self.assertEqual(result["status"], "FAIL")
        self.assertNotIn("OpenSCManagerW", fixture.names())

    def test_nonpresent_foreign_service_consumer_is_retained_and_refuses_without_adoption(self):
        fixture = ApiFixture("finalize")
        fixture.consumer_values = [r"ROOT\FOREIGN\0001"]
        result = fixture.run(baseline=baseline())
        self.assertEqual(result["consumers"], [r"ROOT\FOREIGN\0001"])
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(fixture.names(), ["CM_Get_Device_ID_List_SizeW", "CM_Get_Device_ID_ListW"])
        self.assertFalse(result["absence_gate_authorized"])
        self.assertNotIn("CM_Locate_DevNodeW", fixture.names())

    def test_cm_error_overflow_and_incomplete_multisz_never_mean_no_consumers(self):
        for case in ("size_error", "zero", "overflow", "list_error", "unterminated", "no_extra_null"):
            with self.subTest(case=case):
                fixture = ApiFixture("finalize")
                if case == "size_error":
                    fixture.returns["CM_Get_Device_ID_List_SizeW"] = 0x1A
                elif case == "zero":
                    fixture.consumer_size = 0
                elif case == "overflow":
                    fixture.consumer_size = 4097
                elif case == "list_error":
                    fixture.returns["CM_Get_Device_ID_ListW"] = 0x1A
                elif case == "unterminated":
                    fixture.consumer_raw = b"\xff\xff" * 1024
                else:
                    fixture.consumer_raw = (ROOT + "\0").encode("utf-16-le")
                result = fixture.run(baseline=baseline())
                self.assertEqual(result["status"], "FAIL")
                self.assertIsNone(result["consumers"])
                self.assertNotIn("DeleteService", fixture.names())
                self.assertNotIn("OpenSCManagerW", fixture.names())

    def test_baseline_accepts_only_whole_case_equivalent_root_and_keeps_raw_cm_bytes(self):
        fixture = ApiFixture()
        fixture.consumer_values = [ROOT.lower()]
        result = fixture.run()
        self.assertEqual(result["status"], "COMPLETE_BASELINE")
        self.assertEqual(result["consumers"], [ROOT])
        row = next(item for item in result["trace"] if item["api"] == "CM_Get_Device_ID_ListW")
        self.assertEqual(row["devices"], [ROOT.lower()])
        for values in ([ROOT, ROOT.lower()], [ROOT + "0"], [ROOT, r"ROOT\FOREIGN\0000"]):
            with self.subTest(values=values):
                fixture = ApiFixture()
                fixture.consumer_values = values
                result = fixture.run()
                self.assertEqual(result["status"], "FAIL")
                self.assertNotIn("DeleteService", fixture.names())

    def test_all_four_prior_nodes_require_fresh_normal_and_phantom_absence(self):
        fixture = ApiFixture("finalize")
        result = fixture.run(baseline=baseline())
        rows = result["exact_node_absence"]
        self.assertEqual([(row["device"], row["flags"], row["returned"]) for row in rows],
                         [(node, flag, 13) for node in [ROOT, *CHILDREN] for flag in (0, 1)])
        for node, flag, returned in ((ROOT, 0, 0), (CHILDREN[2], 1, 0), (ROOT, 1, 0x33)):
            with self.subTest(node=node, flag=flag, returned=returned):
                fixture = ApiFixture("finalize")
                fixture.node_results[node, flag] = (returned, 0xFEDCBA98)
                result = fixture.run(baseline=baseline())
                self.assertEqual(result["status"], "FAIL")
                self.assertNotIn("OpenSCManagerW", fixture.names())
                self.assertNotIn("DeleteService", fixture.names())
                last = result["trace"][-1]
                self.assertEqual(last["devinst_output"], 0xFEDCBA98)
                self.assertEqual(last["operands"], dict(device=node, flags=flag))

    def test_all_state_dependents_must_be_complete_empty_without_a_success_used_length_claim(self):
        fixture = ApiFixture("finalize")
        result = fixture.run(baseline=baseline())
        row = next(item for item in result["trace"] if item["api"] == "EnumDependentServicesW")
        self.assertEqual(row["operands"], dict(service_handle=fixture.service, state=3, buffer_bytes=64000))
        self.assertFalse(row["bytes_needed_valid"])
        self.assertEqual(row["bytes_needed"], 987654321)
        for count, returned, error in ((1, 1, 777), (0, 0, 234), (1, 0, 234)):
            with self.subTest(count=count, returned=returned):
                fixture = ApiFixture("finalize")
                fixture.dependent_count = count
                fixture.returns["EnumDependentServicesW"] = returned
                fixture.errors["EnumDependentServicesW"] = error
                result = fixture.run(baseline=baseline())
                self.assertEqual(result["status"], "FAIL")
                self.assertNotIn("DeleteService", fixture.names())
                self.assertEqual(fixture.close_handles, [fixture.service, fixture.manager])


class OwnedServiceMutationContracts(unittest.TestCase):
    def test_one_delete_uses_same_rechecked_handle_and_only_authorizes_original_absence_gate(self):
        fixture = ApiFixture("finalize")
        result = fixture.run(baseline=baseline())
        self.assertEqual(result["status"], "READY_FOR_ORIGINAL_ABSENCE_GATE")
        self.assertEqual(result["cleanup_acceptance"], "NOT_ESTABLISHED")
        self.assertEqual(result["delete_calls"], 1)
        self.assertEqual(fixture.names().count("DeleteService"), 1)
        self.assertEqual(fixture.names()[-8:], ["QueryServiceConfigW", "QueryServiceStatusEx",
            "CM_Get_Device_ID_List_SizeW", "CM_Get_Device_ID_ListW", "EnumDependentServicesW",
            "DeleteService", "CloseServiceHandle", "CloseServiceHandle"])
        delete = next(row for row in result["trace"] if row["api"] == "DeleteService")
        self.assertEqual(delete["operands"], dict(service="VBAudioVACMME",
            service_handle=fixture.service, same_open_handle=True))
        self.assertTrue(result["all_opened_handles_closed"])
        self.assertTrue(result["completed_within_deadline"])
        self.assertEqual(result["service_status"]["win32_exit_code"], 31)
        self.assertEqual(result["service_status_recheck"]["current_state"], 1)

    def test_already_marked_delete_return_is_preserved_and_is_never_itself_cleanup_pass(self):
        fixture = ApiFixture("finalize")
        fixture.returns["DeleteService"], fixture.errors["DeleteService"] = 0, 1072
        result = fixture.run(baseline=baseline())
        self.assertEqual(result["disposition"], "ALREADY_MARKED_OBSERVATION")
        self.assertEqual(result["status"], "READY_FOR_ORIGINAL_ABSENCE_GATE")
        self.assertEqual(result["cleanup_acceptance"], "NOT_ESTABLISHED")
        row = next(item for item in result["trace"] if item["api"] == "DeleteService")
        self.assertEqual((row["returned"], row["last_error"], row["last_error_valid"]), (0, 1072, True))
        self.assertEqual(fixture.names().count("DeleteService"), 1)
        self.assertEqual(fixture.close_handles, [fixture.service, fixture.manager])

    def test_already_absent_service_still_requires_current_consumers_nodes_and_closed_manager(self):
        fixture = ApiFixture("finalize")
        fixture.returns["OpenServiceW"], fixture.errors["OpenServiceW"] = 0, 1060
        result = fixture.run(baseline=baseline())
        self.assertEqual(result["disposition"], "SERVICE_ABSENT_OBSERVATION")
        self.assertEqual(result["status"], "READY_FOR_ORIGINAL_ABSENCE_GATE")
        self.assertIsNone(result["configuration"])
        self.assertIsNone(result["service_status"])
        self.assertEqual(len(result["exact_node_absence"]), 8)
        self.assertEqual(result["consumers"], [])
        self.assertEqual(result["delete_calls"], 0)
        self.assertEqual(fixture.close_handles, [fixture.manager])
        self.assertNotIn("DeleteService", fixture.names())
        self.assertEqual(result["cleanup_acceptance"], "NOT_ESTABLISHED")

    def test_denied_or_unexpected_scm_returns_keep_failure_and_close_every_acquired_handle(self):
        for name, error in (("OpenSCManagerW", 5), ("OpenServiceW", 5), ("OpenServiceW", 1072),
                            ("QueryServiceConfigW", 122), ("QueryServiceStatusEx", 5),
                            ("DeleteService", 5), ("DeleteService", 1060)):
            with self.subTest(name=name, error=error):
                fixture = ApiFixture("finalize")
                fixture.returns[name], fixture.errors[name] = 0, error
                result = fixture.run(baseline=baseline())
                self.assertEqual(result["status"], "FAIL")
                self.assertIn(str(error), result["error"])
                self.assertFalse(result["absence_gate_authorized"])
                expected = [] if name == "OpenSCManagerW" else [fixture.manager] if name == "OpenServiceW" else [
                    fixture.service, fixture.manager]
                self.assertEqual(fixture.close_handles, expected)
                self.assertLessEqual(fixture.names().count("DeleteService"), 1)

    def test_any_config_field_change_beyond_observed_start_transition_refuses_delete(self):
        before = baseline()
        changes = dict(service_type=2, start_type=3, error_control=0,
            binary=TARGET["service_image_raw"].replace("vbaudio_", "other_"),
            group="OtherGroup", tag=18, dependencies=["Other"], start_name=r"\Driver\Other",
            display_name="Other display")
        for field, value in changes.items():
            with self.subTest(field=field):
                fixture = ApiFixture("finalize")
                fixture.config_override[field] = value
                result = fixture.run(baseline=before)
                self.assertEqual(result["status"], "FAIL")
                self.assertEqual(result["delete_calls"], 0)
                self.assertNotIn("DeleteService", fixture.names())
                self.assertEqual(fixture.close_handles, [fixture.service, fixture.manager])

    def test_config_or_status_change_during_fresh_recheck_cannot_reach_delete(self):
        for field in ("group", "display_name"):
            with self.subTest(field=field):
                fixture = ApiFixture("finalize")
                fixture.second_config_override[field] = "changed during query"
                result = fixture.run(baseline=baseline())
                self.assertEqual(result["status"], "FAIL")
                self.assertNotIn("DeleteService", fixture.names())
                self.assertEqual(result["configuration_recheck"][field], "changed during query")
        for index in (0, 1):
            for field, value in (("current_state", 4), ("current_state", 3), ("service_type", 0x10)):
                with self.subTest(index=index, field=field, value=value):
                    fixture = ApiFixture("finalize")
                    fixture.status_overrides = [{}, {}]
                    fixture.status_overrides[index][field] = value
                    result = fixture.run(baseline=baseline())
                    self.assertEqual(result["status"], "FAIL")
                    self.assertNotIn("DeleteService", fixture.names())

    def test_foreign_target_or_incomplete_baseline_is_refused_before_any_native_call(self):
        targets = []
        for key, value in (("service", "Audiosrv"), ("service_type", True), ("service_start", 4),
                           ("device_id", r"ROOT\FOREIGN\0000"), ("children", CHILDREN[:2]),
                           ("service_image_raw", r"C:\other\vbaudio_cable64_win10.sys")):
            target = copy.deepcopy(TARGET)
            target[key] = value
            targets.append(target)
        for target in targets:
            with self.subTest(target=target):
                fixture = ApiFixture("finalize")
                with self.assertRaises(ValueError):
                    fixture.run(baseline=baseline(), target=target)
                self.assertEqual(fixture.calls, [])
        for key, value in (("all_opened_handles_closed", False), ("completed_within_deadline", False),
                           ("delete_calls", False), ("status", "FAIL"), ("consumers", []),
                           ("error", "original baseline error")):
            with self.subTest(key=key):
                before = baseline()
                before[key] = value
                fixture = ApiFixture("finalize")
                with self.assertRaises(ValueError):
                    fixture.run(baseline=before)
                self.assertEqual(fixture.calls, [])


class OwnedServiceDeadlineAndCloseContracts(unittest.TestCase):
    def test_exact_qpc_domain_duration_and_absolute_deadline_are_required_without_reset(self):
        for change in (dict(clock="MONOTONIC_SECONDS"), dict(frequency=999), dict(maximum_seconds=30),
                       dict(started_ticks=True), dict(deadline_ticks=115001)):
            with self.subTest(change=change):
                fixture = ApiFixture("finalize")
                fixture.deadline_value.update(change)
                with self.assertRaises(ValueError):
                    fixture.run(baseline=baseline())
                self.assertEqual(fixture.calls, [])
        fixture = ApiFixture("finalize")
        fixture.expire()
        with self.assertRaises(ValueError):
            fixture.run(baseline=baseline())
        self.assertEqual(fixture.calls, [])
        self.assertEqual(fixture.deadline_value["started_ticks"], 100000)

    def test_qpc_counter_and_frequency_use_real_signed64_output_operands(self):
        counter_values = [123456789012345, 123456789012346]
        calls = []
        @C.CFUNCTYPE(C.c_int32, C.POINTER(C.c_int64))
        def frequency(pointer):
            calls.append("frequency")
            pointer[0] = 10_000_000
            return 1
        @C.CFUNCTYPE(C.c_int32, C.POINTER(C.c_int64))
        def counter(pointer):
            calls.append("counter")
            pointer[0] = counter_values.pop(0)
            return 1
        clock = core.QpcClock(SimpleNamespace(QueryPerformanceFrequency=frequency,
                                              QueryPerformanceCounter=counter))
        self.assertEqual(clock.frequency, 10_000_000)
        self.assertEqual(clock.ticks(), 123456789012345)
        self.assertEqual(clock.ticks(), 123456789012346)
        self.assertEqual(calls, ["frequency", "counter", "counter"])

    def test_successful_open_returning_after_deadline_still_owns_and_closes_its_handle(self):
        for name in ("OpenSCManagerW", "OpenServiceW"):
            with self.subTest(name=name):
                fixture = ApiFixture("finalize")
                fixture.after[name] = fixture.expire
                result = fixture.run(baseline=baseline())
                self.assertEqual(result["status"], "FAIL")
                self.assertFalse(result["completed_within_deadline"])
                self.assertTrue(result["all_opened_handles_closed"])
                self.assertFalse(result["handle_closes_within_deadline"])
                self.assertFalse(result["absence_gate_authorized"])
                expected = [fixture.manager] if name == "OpenSCManagerW" else [fixture.service, fixture.manager]
                self.assertEqual(fixture.close_handles, expected)
                self.assertNotIn("DeleteService", fixture.names())
                close_rows = [row for row in result["trace"] if row["api"] == "CloseServiceHandle"]
                self.assertTrue(all(row["returned"] == 1 and not row["clock"]["within_deadline"]
                                    for row in close_rows))

    def test_query_or_delete_returning_late_cannot_turn_real_close_into_budget_success(self):
        for name in ("QueryServiceConfigW", "QueryServiceStatusEx", "DeleteService"):
            with self.subTest(name=name):
                fixture = ApiFixture("finalize")
                fixture.after[name] = fixture.expire
                result = fixture.run(baseline=baseline())
                self.assertEqual(result["status"], "FAIL")
                self.assertFalse(result["absence_gate_authorized"])
                self.assertEqual(fixture.close_handles, [fixture.service, fixture.manager])
                self.assertEqual(fixture.names().count("DeleteService"), int(name == "DeleteService"))
                if name == "DeleteService":
                    self.assertEqual(result["disposition"], "DELETE_REQUEST_RECORDED")
                if name == "QueryServiceConfigW":
                    row = next(row for row in result["trace"] if row["api"] == name)
                    self.assertEqual(len(base64.b64decode(row["buffer_base64"])), 8192)

    def test_first_native_error_survives_both_secondary_close_failures_without_retry(self):
        fixture = ApiFixture("finalize")
        fixture.returns["DeleteService"], fixture.errors["DeleteService"] = 0, 5
        fixture.returns["CloseServiceHandle"], fixture.errors["CloseServiceHandle"] = 0, 6
        result = fixture.run(baseline=baseline())
        self.assertEqual(result["error"], "ValueError: DeleteService failed with error 5.")
        self.assertEqual(len(result["secondary_notes"]), 2)
        self.assertTrue(all("handle close" in note and "error 6" in note for note in result["secondary_notes"]))
        self.assertEqual(fixture.close_handles, [fixture.service, fixture.manager])
        self.assertEqual(result["positively_closed_handles"], [])
        self.assertFalse(result["all_opened_handles_closed"])
        self.assertFalse(result["absence_gate_authorized"])
        self.assertEqual(fixture.names().count("DeleteService"), 1)

    def test_close_error_is_primary_after_success_and_late_close_never_claims_positive_release(self):
        for late in (False, True):
            with self.subTest(late=late):
                fixture = ApiFixture("finalize")
                if late:
                    fixture.after["CloseServiceHandle"] = fixture.expire
                else:
                    fixture.returns["CloseServiceHandle"], fixture.errors["CloseServiceHandle"] = 0, 6
                result = fixture.run(baseline=baseline())
                self.assertEqual(result["status"], "FAIL")
                self.assertEqual(result["all_opened_handles_closed"], late)
                self.assertFalse(result["handle_closes_within_deadline"])
                self.assertFalse(result["absence_gate_authorized"])
                self.assertEqual(fixture.close_handles, [fixture.service, fixture.manager])
                self.assertEqual(fixture.names().count("DeleteService"), 1)

    def test_acquired_handle_is_not_lost_when_clock_observation_itself_raises(self):
        for name in ("OpenSCManagerW", "OpenServiceW"):
            with self.subTest(name=name):
                fixture = ApiFixture("finalize")
                fixture.after[name] = lambda: setattr(fixture.clock, "fail_read", fixture.clock.reads + 1)
                result = fixture.run(baseline=baseline())
                self.assertEqual(result["status"], "FAIL")
                self.assertIn("finite QPC fixture failure", result["error"])
                expected = [fixture.manager] if name == "OpenSCManagerW" else [fixture.service, fixture.manager]
                self.assertEqual(fixture.close_handles, expected)
                self.assertFalse(result["absence_gate_authorized"])

    def test_native_call_cap_reserves_two_owned_close_calls_and_a_used_owner_cannot_be_replayed(self):
        fixture = ApiFixture()
        api = fixture.native()
        api.scm()
        api.service(fixture.manager, False)
        for _ in range(core.MAX_CALLS - 4):
            api.call("CM_Get_Device_ID_List_SizeW",
                [C.byref(core.U32()), core.text_units(core.SERVICE), core.U32(core.CM_FLAGS)],
                dict(service=core.SERVICE, flags=core.CM_FLAGS))
        with self.assertRaisesRegex(ValueError, "call cap"):
            api.call("DeleteService", [core.HANDLE(fixture.service)], {})
        api.close(fixture.service, "service")
        api.close(fixture.manager, "manager")
        self.assertEqual(len(api.trace), 32)
        self.assertEqual(fixture.close_handles, [fixture.service, fixture.manager])
        with self.assertRaisesRegex(ValueError, "reuse"):
            core.perform(api, "baseline", TARGET)

    def test_receipts_retain_complete_bounded_trace_and_never_contain_cleanup_pass(self):
        for mode in ("baseline", "delete", "marked", "absent", "denied"):
            with self.subTest(mode=mode):
                fixture = ApiFixture("baseline" if mode == "baseline" else "finalize")
                if mode == "marked":
                    fixture.returns["DeleteService"], fixture.errors["DeleteService"] = 0, 1072
                elif mode == "absent":
                    fixture.returns["OpenServiceW"], fixture.errors["OpenServiceW"] = 0, 1060
                elif mode == "denied":
                    fixture.returns["DeleteService"], fixture.errors["DeleteService"] = 0, 5
                result = fixture.run(baseline=None if mode == "baseline" else baseline())
                raw = core.packed(result)
                self.assertLessEqual(len(raw), 256 * 1024)
                self.assertEqual(json.loads(raw), result)
                self.assertEqual(result["cleanup_acceptance"], "NOT_ESTABLISHED")
                self.assertNotEqual(result["status"], "PASS")
                self.assertEqual([row["number"] for row in result["trace"]], list(range(len(result["trace"]))))
                self.assertLessEqual(len(result["trace"]), 32)
                self.assertTrue(all(row["completed"] for row in result["trace"]))

    def test_query_buffer_base_retains_independently_decodable_original_pointer_provenance(self):
        fixture = ApiFixture("finalize")
        result = fixture.run(baseline=baseline())
        rows = [row for row in result["trace"] if row["api"] == "QueryServiceConfigW"]
        self.assertEqual(len(rows), 2)
        for row in rows:
            raw = base64.b64decode(row["buffer_base64"], validate=True)
            self.assertEqual(core.decode_config_buffer(raw, row["buffer_address"]), row["configuration"])
            with self.assertRaises(ValueError):
                core.decode_config_buffer(raw, row["buffer_address"] + 8192)
            with self.assertRaises(ValueError):
                core.decode_config_buffer(raw[:-2], row["buffer_address"])

    def test_exact_deadline_equality_prevents_a_new_native_call_and_physical_close_remains_true(self):
        fixture = ApiFixture("finalize")
        def expire_exactly():
            if fixture.status_calls == 2:
                fixture.clock.value = fixture.deadline_value["deadline_ticks"]
        fixture.after["QueryServiceStatusEx"] = expire_exactly
        result = fixture.run(baseline=baseline())
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["delete_calls"], 0)
        self.assertNotIn("DeleteService", fixture.names())
        self.assertEqual(fixture.close_handles, [fixture.service, fixture.manager])
        self.assertTrue(result["all_opened_handles_closed"])
        self.assertFalse(result["handle_closes_within_deadline"])
        self.assertFalse(result["completed_within_deadline"])
        self.assertFalse(result["absence_gate_authorized"])

    def test_new_consumer_or_dependent_in_final_refresh_refuses_the_only_delete(self):
        for field in ("consumer", "dependent"):
            with self.subTest(field=field):
                fixture = ApiFixture("finalize")
                if field == "consumer":
                    fixture.second_consumer_values = [r"ROOT\FOREIGN\0001"]
                else:
                    fixture.second_dependent_count = 1
                result = fixture.run(baseline=baseline())
                self.assertEqual(result["status"], "FAIL")
                self.assertNotIn("DeleteService", fixture.names())
                self.assertEqual(result["delete_calls"], 0)
                self.assertEqual(fixture.consumer_reads, 2)
                self.assertEqual(fixture.close_handles, [fixture.service, fixture.manager])
                if field == "consumer":
                    self.assertEqual(result["consumers_recheck"], [r"ROOT\FOREIGN\0001"])
                else:
                    self.assertEqual(fixture.dependent_reads, 2)
                    self.assertEqual(result["trace"][-3]["services_returned"], 1)

    def test_final_packing_failure_preserves_the_actual_first_api_and_secondary_close_errors(self):
        before = baseline()
        fixture = ApiFixture("finalize")
        fixture.returns["QueryServiceConfigW"], fixture.errors["QueryServiceConfigW"] = 0, 122
        fixture.returns["CloseServiceHandle"], fixture.errors["CloseServiceHandle"] = 0, 6
        packing = OSError("finite complete service packing failure")
        with patch.object(core, "packed", side_effect=packing):
            with self.assertRaises(ValueError) as caught:
                fixture.run(baseline=before)
        self.assertEqual(str(caught.exception), "QueryServiceConfigW failed with error 122.")
        self.assertTrue(any("packing failure" in note for note in caught.exception.__notes__))
        self.assertEqual(len(caught.exception.__notes__), 3)
        retained = caught.exception._owned_service_result
        self.assertEqual(retained["status"], "FAIL")
        self.assertEqual(retained["delete_calls"], 0)
        self.assertEqual(fixture.close_handles, [fixture.service, fixture.manager])
        self.assertFalse(retained["absence_gate_authorized"])


if __name__ == "__main__":
    unittest.main()
