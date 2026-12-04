"""Whole-module source contracts for the exact loaded-image discriminator.

Only inert ctypes buffers and finite ordinary Python children are used.
The original receipt validators, family owner and source readmission stay real.
No PSAPI library, NVDA, device, service or driver operation runs in these tests.
"""
from contextlib import contextmanager
from copy import deepcopy
import base64
import ctypes as C
from hashlib import sha256
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
prior = sys.modules["_current_product_nvda_source_3"]
base, wiring, pnp = prior.base, prior.wiring, prior.observer
control, support, diagnostic = prior.control, prior.support, prior.diagnostic
REAL_LOAD_FILE, REAL_LOAD_EXACT = control.load_file, wiring.route.load_exact
spec = importlib.util.spec_from_file_location("_owned_loaded_driver_contract",
    ROOT / "scripts/observe_owned_loaded_driver.py")
observer = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = observer
spec.loader.exec_module(observer)
IMAGE = (r"C:\Windows\System32\DriverStore\FileRepository"
         r"\vbmmecable64_win10.inf_amd64_0123456789abcdef\vbaudio_cable64_win10.sys")
RAW_IMAGE = r"\SystemRoot" + IMAGE[len(r"C:\Windows"):]
OTHER = r"\SystemRoot\System32\ntoskrnl.exe"
ADDRESSES = [0xFFFFF80012340000, 0xFFFFF80187650000]


def prepared():
    return dict(audio_endpoint=dict(windows_directory=r"C:\Windows", ownership=dict(
        service="VBAudioVACMME", service_type=1, service_image=IMAGE, service_image_raw=RAW_IMAGE,
        package=dict(files=[dict(name=observer.IMAGE_NAME, file=dict(path=IMAGE,
            bytes=observer.IMAGE_BYTES, sha256=observer.IMAGE_SHA256))]))))


TARGET = observer.target_image(prepared())


def number(value):
    return value.value if hasattr(value, "value") else value


class Dll:
    def __init__(self, names=None):
        self.addresses = list(ADDRESSES)
        self.names = dict(zip(self.addresses, [OTHER, RAW_IMAGE] if names is None else names))
        self.needed, self.returned, self.error = None, 1, 5
        self.counts, self.terminated, self.calls = {}, {}, []
        for name in observer.API_NAMES:
            setattr(self, name, prior.Function(name, self.invoke))

    def invoke(self, name, arguments):
        self.calls.append((name, arguments))
        if name == "EnumDeviceDrivers":
            addresses, capacity, needed = arguments
            for index, value in enumerate(self.addresses[:observer.MAX_DRIVERS]):
                addresses[index] = value
            count = len(self.addresses) * C.sizeof(C.c_void_p) if self.needed is None else self.needed
            C.cast(needed, C.POINTER(C.c_uint32))[0] = count
            return self.returned
        address, text, capacity = arguments
        address, capacity = number(address), number(capacity)
        value = self.names.get(address, "")
        for index, char in enumerate(value[:capacity]):
            text[index] = char
        if self.terminated.get(address, True) and len(value) < capacity:
            text[len(value)] = "\0"
        return self.counts.get(address, len(value))


def native(phase=observer.BEFORE, *, dll=None, target=TARGET, request=b"exact image request",
           clock=lambda: 0.0):
    dll = Dll() if dll is None else dll
    api = observer.NativeApi(dll, clock=clock, get_error=lambda: dll.error)
    result = observer.collect_native(phase, deepcopy(target), sha256(request).hexdigest(), api)
    observer.require_native(result, phase, target, request)
    return result, dll, api


class LoadedImageApiContracts(unittest.TestCase):
    def test_actual_ctypes_abi_uses_pointer_width_uint32_count_and_only_two_read_apis(self):
        dll = Dll()
        api = observer.NativeApi(dll, get_error=lambda: 0, clock=lambda: 0.0)
        self.assertEqual(set(api.functions), set(observer.API_NAMES))
        self.assertEqual(C.sizeof(C.c_void_p), 8)
        self.assertEqual(dll.EnumDeviceDrivers.argtypes,
            [C.POINTER(C.c_void_p), C.c_uint32, C.POINTER(C.c_uint32)])
        self.assertIs(dll.EnumDeviceDrivers.restype, C.c_int32)
        self.assertEqual(dll.GetDeviceDriverFileNameW.argtypes,
            [C.c_void_p, C.POINTER(C.c_wchar), C.c_uint32])
        self.assertIs(dll.GetDeviceDriverFileNameW.restype, C.c_uint32)
        self.assertEqual(dll.calls, [])

    def test_real_ctypes_callback_preserves_high_64bit_address_and_exact_filename_operand(self):
        dll, observed = Dll(), []
        factory = getattr(C, "WINFUNCTYPE", C.CFUNCTYPE)
        enum_type = factory(C.c_int32, C.POINTER(C.c_void_p), C.c_uint32, C.POINTER(C.c_uint32))
        name_type = factory(C.c_uint32, C.c_void_p, C.POINTER(C.c_wchar), C.c_uint32)
        def enumerate_(addresses, capacity, needed):
            observed.append(("enum", capacity))
            addresses[0], needed[0] = ADDRESSES[1], C.sizeof(C.c_void_p)
            return 1
        def filename(address, text, capacity):
            observed.append(("name", address, capacity))
            for index, char in enumerate(RAW_IMAGE + "\0"):
                text[index] = char
            return len(RAW_IMAGE)
        enum_owner, name_owner = enum_type(enumerate_), name_type(filename)
        dll.EnumDeviceDrivers, dll.GetDeviceDriverFileNameW = enum_owner, name_owner
        result, _, _ = native(dll=dll)
        self.assertEqual(result["enumeration"]["addresses"], [f"0x{ADDRESSES[1]:016x}"])
        self.assertEqual(observed, [("enum", observer.MAX_DRIVERS * 8),
                                   ("name", ADDRESSES[1], observer.MAX_PATH)])
        self.assertEqual(result["status"], "EXACT_IMAGE_BASELINE_OBSERVED")

    def test_whole_prepared_systemroot_and_drive_paths_match_without_changing_raw_operands(self):
        for text in (RAW_IMAGE, RAW_IMAGE.swapcase(), IMAGE, IMAGE.upper()):
            with self.subTest(path=text):
                result, dll, _ = native(dll=Dll([OTHER, text]))
                self.assertEqual(result["status"], "EXACT_IMAGE_BASELINE_OBSERVED")
                self.assertEqual(result["names"][1][3], text)
                self.assertEqual(result["target"], TARGET)
                self.assertEqual(result["matching_indices"], [1])
                observer.require_native(result, observer.BEFORE, TARGET, b"exact image request", baseline=True)
                addresses = [number(args[0]) for name, args in dll.calls if name == "GetDeviceDriverFileNameW"]
                self.assertEqual(addresses, ADDRESSES)

    def test_complete_after_inventory_distinguishes_present_and_not_observed_without_cleanup_claim(self):
        for names, expected in (([OTHER, IMAGE], "EXACT_IMAGE_OBSERVED"),
                                ([OTHER, r"\SystemRoot\System32\drivers\disk.sys"],
                                 "EXACT_IMAGE_NOT_IN_COMPLETE_ENUMERATION")):
            with self.subTest(expected=expected):
                result, _, _ = native(observer.AFTER, dll=Dll(names))
                self.assertEqual(result["status"], expected)
                self.assertEqual(result["api_calls"], 3)
                self.assertFalse(result["atomic_snapshot"])
                self.assertEqual(result["endpoint_cleanup_authority"], "UNCHANGED")
                self.assertEqual(result["system_mutation"], "NOT_RUN")
                self.assertEqual(result["privilege_adjustment"], "NOT_RUN")

    def test_same_basename_in_unbound_namespace_never_proves_absence_or_positive_identity(self):
        candidates = [r"\Device\HarddiskVolume9\Windows\System32\drivers" + "\\" + observer.IMAGE_NAME,
                      r"C:\other" + "\\" + observer.IMAGE_NAME, observer.IMAGE_NAME,
                      r"\??" + "\\" + IMAGE, IMAGE.replace("\\", "/")]
        for path in candidates:
            for phase in observer.MODES:
                with self.subTest(path=path, phase=phase):
                    value, _, _ = native(phase, dll=Dll([OTHER, path]))
                    self.assertEqual(value["status"], "UNOBSERVED")
                    self.assertIn("unbound namespace", value["error"])

    def test_actual_non_case_path_change_and_missing_image_cannot_establish_before_baseline(self):
        for path in (RAW_IMAGE + ".old", RAW_IMAGE.replace("0123456789abcdef", "1123456789abcdef"),
                     RAW_IMAGE.replace("win10.sys", "win11.sys")):
            with self.subTest(path=path):
                value, _, _ = native(dll=Dll([OTHER, path]))
                self.assertEqual(value["status"], "UNOBSERVED")
                with self.assertRaises(ValueError):
                    observer.require_native(value, observer.BEFORE, TARGET, b"exact image request", baseline=True)

    def test_all_null_partial_null_and_duplicate_addresses_stop_before_any_filename_read(self):
        for addresses in ([0, 0], [ADDRESSES[0], 0], [ADDRESSES[0], ADDRESSES[0]]):
            with self.subTest(addresses=addresses):
                dll = Dll()
                dll.addresses = addresses
                value, dll, _ = native(observer.AFTER, dll=dll)
                self.assertEqual(value["status"], "UNOBSERVED")
                self.assertIn("NULL or duplicate", value["error"])
                self.assertEqual([name for name, _ in dll.calls], ["EnumDeviceDrivers"])
                self.assertEqual(value["api_calls"], 1)

    def test_failed_empty_overflow_and_unaligned_enumerations_are_not_retried_or_called_absent(self):
        for returned, count in ((0, 16), (1, 0), (1, 17),
                                 (1, (observer.MAX_DRIVERS + 1) * 8), (1, 0xFFFFFFFF)):
            with self.subTest(returned=returned, count=count):
                dll = Dll()
                dll.returned, dll.needed = returned, count
                value, dll, _ = native(observer.AFTER, dll=dll)
                self.assertEqual(value["status"], "UNOBSERVED")
                self.assertEqual(len(dll.calls), 1)
                self.assertEqual(value["enumeration"]["needed_bytes"], count)
                self.assertEqual(value["enumeration"]["returned"], returned)

    def test_name_failure_truncation_missing_terminator_and_nul_remain_unobserved(self):
        for case in ("zero", "capacity", "edge", "unterminated", "embedded", "length"):
            with self.subTest(case=case):
                dll = Dll()
                address = ADDRESSES[0]
                if case == "zero":
                    dll.counts[address] = 0
                elif case == "capacity":
                    dll.names[address] = "x" * observer.MAX_PATH
                elif case == "edge":
                    dll.names[address] = "x" * (observer.MAX_PATH - 1)
                elif case == "unterminated":
                    dll.terminated[address] = False
                elif case == "embedded":
                    dll.names[address] = OTHER[:5] + "\0" + OTHER[6:]
                else:
                    dll.counts[address] = len(OTHER) + 1
                value, dll, _ = native(observer.AFTER, dll=dll)
                self.assertEqual(value["status"], "UNOBSERVED")
                self.assertEqual([name for name, _ in dll.calls],
                                 ["EnumDeviceDrivers", "GetDeviceDriverFileNameW"])
                self.assertEqual(len(value["names"]), 1)

    def test_non_ascii_or_control_filename_cannot_hide_an_unknown_name_in_a_negative_inventory(self):
        for path in (OTHER + "é", OTHER + "\n", OTHER + "\t", OTHER + "\x7f"):
            with self.subTest(path=repr(path)):
                value, dll, _ = native(observer.AFTER, dll=Dll([path, IMAGE]))
                self.assertEqual(value["status"], "UNOBSERVED")
                self.assertIn("printable ASCII", value["error"])
                self.assertEqual(len(dll.calls), 2)

    def test_two_exact_image_addresses_are_ambiguous_and_do_not_supply_a_baseline(self):
        for phase in observer.MODES:
            with self.subTest(phase=phase):
                value, _, _ = native(phase, dll=Dll([IMAGE, RAW_IMAGE]))
                self.assertEqual(value["status"], "UNOBSERVED")
                self.assertIn("Multiple image matches", value["error"])

    def test_finite_filename_inventory_budget_keeps_partial_originals_without_an_absence_result(self):
        dll = Dll()
        dll.addresses = [0xFFFFF80012340000 + index * 4096 for index in range(observer.MAX_DRIVERS)]
        dll.names = {address: r"\SystemRoot\System32\drivers" + "\\" + ("x" * 180) + str(index) + ".sys"
                     for index, address in enumerate(dll.addresses)}
        value, _, api = native(observer.AFTER, dll=dll)
        self.assertEqual(value["status"], "UNOBSERVED")
        self.assertIn("fixed byte bound", value["error"])
        self.assertGreater(len(value["names"]), 0)
        self.assertLess(len(value["names"]), observer.MAX_DRIVERS)
        self.assertLessEqual(api.calls, observer.MAX_DRIVERS + 1)
        self.assertLessEqual(len(observer.packed(value)), observer.MAX_NATIVE)

    def test_deadline_before_and_after_a_native_call_never_promotes_a_partial_result(self):
        for ticks, expected_calls in (([0.0, 6.0], 0), ([0.0, 0.0, 6.0], 1)):
            with self.subTest(ticks=ticks):
                values = iter(ticks)
                value, dll, api = native(observer.AFTER, clock=lambda: next(values))
                self.assertEqual(value["status"], "UNOBSERVED")
                self.assertIn("budget", value["error"])
                self.assertEqual(api.calls, expected_calls)
                self.assertEqual(len(dll.calls), expected_calls)

    def test_call_cap_and_null_filename_operand_are_refused_before_the_ctypes_boundary(self):
        dll = Dll()
        api = observer.NativeApi(dll, get_error=lambda: 0, clock=lambda: 0.0)
        for value in ("0x0000000000000000", "0x1234", 1234, True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                api.filename(value)
        self.assertEqual(dll.calls, [])
        api.calls = observer.MAX_DRIVERS + 1
        with self.assertRaisesRegex(ValueError, "budget"):
            api.enumerate()
        self.assertEqual(dll.calls, [])

    def test_complete_consumer_refuses_changed_request_target_limits_trace_names_and_typed_counts(self):
        original, _, _ = native()
        changes = [
            lambda v: v.update(request_sha256="0" * 64),
            lambda v: v["target"].update(image=IMAGE + ".other"),
            lambda v: v["limits"].update(maximum_drivers=1024),
            lambda v: v.update(api_calls=True),
            lambda v: v.update(api_calls=2),
            lambda v: v["enumeration"].update(pointer_bytes=4),
            lambda v: v["enumeration"].update(needed_bytes=8),
            lambda v: v["enumeration"]["addresses"].append("0x0000000000000000"),
            lambda v: v["names"][0].__setitem__(0, True),
            lambda v: v["names"][1].__setitem__(3, RAW_IMAGE + ".other"),
            lambda v: v.update(matching_indices=[True]),
            lambda v: v.update(status="EXACT_IMAGE_NOT_IN_COMPLETE_ENUMERATION"),
            lambda v: v.update(atomic_snapshot=True),
            lambda v: v.update(privilege_adjustment="ENABLED"),
        ]
        for change in changes:
            with self.subTest(change=change):
                value = deepcopy(original)
                change(value)
                with self.assertRaises(ValueError):
                    observer.require_native(value, observer.BEFORE, TARGET, b"exact image request", baseline=True)

    def test_unobserved_error_cannot_be_relabelled_as_success_or_used_as_a_positive_before(self):
        dll = Dll()
        dll.addresses = [0]
        value, _, _ = native(dll=dll)
        observer.require_native(value, observer.BEFORE, TARGET, b"exact image request")
        with self.assertRaises(ValueError):
            observer.require_native(value, observer.BEFORE, TARGET, b"exact image request", baseline=True)
        for key, changed in (("status", "EXACT_IMAGE_BASELINE_OBSERVED"), ("error", None),
                              ("error", ""), ("error", "x" * 513)):
            bad = deepcopy(value)
            bad[key] = changed
            with self.subTest(key=key), self.assertRaises(ValueError):
                observer.require_native(bad, observer.BEFORE, TARGET, b"exact image request")

    def test_target_uses_only_the_exact_prepared_kernel_image_full_path_and_byte_witness(self):
        original = prepared()
        self.assertEqual(observer.target_image(original)["matching_names"], [IMAGE, RAW_IMAGE])
        changes = [
            lambda o: o.update(service="other"),
            lambda o: o.update(service_type=True),
            lambda o: o.update(service_image=IMAGE.replace("0123456789abcdef", "1123456789abcdef")),
            lambda o: o.update(service_image_raw=r"C:\other" + "\\" + observer.IMAGE_NAME),
            lambda o: o["package"]["files"][0]["file"].update(bytes=True),
            lambda o: o["package"]["files"][0]["file"].update(sha256="0" * 64),
            lambda o: o["package"]["files"].append(deepcopy(o["package"]["files"][0])),
            lambda o: o.update(service_image=IMAGE.replace("System32", "System32\\..")),
        ]
        for change in changes:
            with self.subTest(change=change):
                value = deepcopy(original)
                change(value["audio_endpoint"]["ownership"])
                with self.assertRaises(ValueError):
                    observer.target_image(value)

    def test_full_result_and_native_byte_caps_are_enforced_before_any_stdout_publication(self):
        value, _, _ = native()
        value["error"] = "x" * observer.MAX_RESULT
        with self.assertRaises(ValueError):
            observer.packed(value)
        with self.assertRaises(ValueError):
            observer.packed(dict(extra="x" * observer.MAX_NATIVE), observer.MAX_NATIVE)


def source_module(path, name, expected):
    """Use the real byte-pinned exclusive loader; substitute only inert boundaries."""
    module = REAL_LOAD_FILE(path, name, expected)
    if Path(path) == control.CONTROL / pnp.SETUPAPI_PATH:
        module.datetime = base.Clock
    if Path(path) == control.CONTROL / pnp.DIAGNOSTIC_PATH:
        # Each private diagnostic is a distinct real module. Delegate its one
        # command boundary to the finite ordinary-child adapter of this fixture.
        module.execute = lambda *args, **kwargs: diagnostic.execute(*args, **kwargs)
    return module


def caller_module(driver, path, name, expected):
    module = REAL_LOAD_EXACT(path, name, expected)
    module.load_source = lambda selected: driver.fixture_caller.load_source(selected)
    module.held_file = lambda *args, **kwargs: driver.fixture_caller.held_file(*args, **kwargs)
    module.write_new = lambda *args, **kwargs: driver.fixture_caller.write_new(*args, **kwargs)
    return module


@contextmanager
def admitted_context():
    with prior.admitted_context():
        original = control.load_file
        def load(path, name, expected):
            if name.startswith(observer.ADMISSION_PREFIX):
                return source_module(path, name, expected)
            if path == control.CONTROL / observer.OBSERVER_PATH:
                if expected != control.LOADED_DRIVER_BLOB:
                    raise AssertionError("The new observer pin changed.")
                return observer
            return original(path, name, expected)
        with patch.object(control, "load_file", side_effect=load):
            yield


@contextmanager
def production_admission_loaders(driver):
    """Keep real namespace/hash admission for legacy and new dependency names."""
    created = []
    def source(path, name, expected):
        module = source_module(path, name, expected)
        created.append((name, module, str(path), expected, "control"))
        return module
    def caller(path, name, expected):
        module = caller_module(driver, path, name, expected)
        created.append((name, module, str(path), expected, "helpers"))
        return module
    try:
        with patch.object(control, "load_file", side_effect=source), \
                patch.object(driver, "load_exact", side_effect=caller):
            yield created
    finally:
        # Test cleanup owns only entries returned by these real loader calls.
        # The production new scope normally removes its own private entries.
        for name, module, _, _, _ in reversed(created):
            if sys.modules.get(name) is module:
                del sys.modules[name]


def arguments(evidence, driver, phase=observer.BEFORE):
    return (phase, evidence, wiring.PRODUCT, wiring.HELPERS, base.CONTROL, driver, support, control)


def admitted_fixture(root):
    evidence, driver = prior.admitted_fixture(root)
    driver.CALLER_BLOB = wiring.route.CALLER_BLOB
    original_loader = driver.load_exact
    def load_exact(path, name, expected):
        if name.startswith(observer.ADMISSION_PREFIX):
            return caller_module(driver, path, name, expected)
        return original_loader(path, name, expected)
    driver.load_exact = load_exact
    before_audio = prior.read_json(evidence / "readonly-endpoint/device-relations.audio.json")
    failed_audio = support.decode(driver.fixture_failed_audio)
    original_prepared = prior.read_json(evidence / "nvda-runtime.json")
    witness = prepared()["audio_endpoint"]["ownership"]
    for audio in (before_audio, failed_audio):
        audio["ownership"].update({key: deepcopy(witness[key])
            for key in ("service_type", "service_image", "service_image_raw")})
        audio["ownership"]["package"]["files"] = deepcopy(witness["package"]["files"])
    original_prepared["audio_endpoint"] = deepcopy(before_audio)
    prepared_raw = base.write(evidence / "nvda-runtime.json", original_prepared)
    before_raw = base.write(evidence / "nvda-audio.json", before_audio)
    failed_raw = (json.dumps(failed_audio, indent=2) + "\n").encode()
    report_raw = (evidence / "native/report.json").read_bytes()
    queries, settlements = {}, {}
    for mode, audio_raw in (("device-relations", before_raw), ("service-after-refusal", failed_raw)):
        value, settled, request, streams = base.query_record(mode, support.decode(audio_raw),
            original_prepared, report_raw, prepared_raw, audio_raw, driver, wiring.family)
        prefix = evidence / "readonly-endpoint" / mode
        for suffix, raw in ((".audio.json", audio_raw), (".request.json", request)):
            base.write(Path(str(prefix) + suffix), raw)
        for name, raw in streams.items():
            base.write(Path(str(prefix) + "." + name + ".bin"), raw)
        base.write(Path(str(prefix) + ".json"), value)
        queries[mode], settlements[mode] = value, settled
    prior.replace_query_stream(evidence, "device-relations", "stdout", prior.relations())
    phase = prior.read_json(evidence / "service-after-refusal.json")
    phase["readonly_observation"] = queries["service-after-refusal"]
    base.write(evidence / "service-after-refusal.json", phase)
    admission = prior.read_json(evidence / "cleanup-readonly-admission.json")
    admission["readonly_family_settlement"] = settlements["device-relations"]
    base.write(evidence / "cleanup-readonly-admission.json", admission)
    driver.fixture_failed_audio = failed_raw
    prior.complete_baseline(evidence, driver)
    base.write(evidence / "nvda-audio.json", before_raw)
    return evidence, driver


def run_observation(evidence, driver, *, phase=observer.BEFORE, dll=None, exit_code=0,
                    stderr=b"", mutation=None, raw_output=None, execute_failure=False):
    original_execute = diagnostic.execute
    invoked = []
    def execute(command, work, family, record, *, seconds):
        expected = [str(Path(sys.executable).resolve(strict=True)), "-I", "-B", "-X", "utf8",
            str((control.CONTROL / observer.CONTROLLER_PATH).resolve(strict=True)),
            "--loaded-driver-worker", phase]
        if command != expected or family is not wiring.family or seconds != observer.SECONDS:
            raise AssertionError("The exact loaded-image worker, owner or deadline changed.")
        invoked.append(tuple(command))
        raw = (evidence / "readonly-endpoint" / (phase + ".request.json")).read_bytes()
        value, _, _ = native(phase, dll=dll, request=raw)
        payload = observer.packed(value, observer.MAX_NATIVE) if raw_output is None else raw_output
        path = evidence / ("fixture-" + phase + "-stdout.bin")
        path.write_bytes(payload)
        code = ("import base64,pathlib,sys;"
                "sys.stdout.buffer.write(pathlib.Path(sys.argv[1]).read_bytes());"
                "assert sys.argv[3].startswith('b64:');"
                "sys.stderr.buffer.write(base64.b64decode(sys.argv[3][4:], validate=True));"
                "raise SystemExit(int(sys.argv[2]))")
        child = [str(Path(sys.executable).resolve(strict=True)), "-I", "-B", "-c", code,
                 str(path), str(exit_code), "b64:" + base64.b64encode(stderr).decode("ascii")]
        streams = original_execute(child, work, family, record, seconds=seconds)
        if mutation is not None:
            mutation()
        if execute_failure:
            raise RuntimeError("finite primary image execute failure after actual settlement")
        return streams
    with patch.object(diagnostic, "execute", side_effect=execute):
        result = observer.observe(*arguments(evidence, driver, phase))
    if len(invoked) != 1:
        raise AssertionError("Exactly one actual finite ordinary child was required.")
    return result


def complete_baseline(evidence, driver):
    value = run_observation(evidence, driver)
    if value["status"] != "COMPLETE_READ_ONLY_OBSERVATION":
        raise AssertionError(value)
    settled = observer.require_before_settlement(*arguments(evidence, driver)[1:])
    admission = prior.read_json(evidence / "cleanup-readonly-admission.json")
    admission["loaded_driver_family_settlement"] = settled
    base.write(evidence / "cleanup-readonly-admission.json", admission)
    base.write(evidence / (observer.BEFORE + ".json"), dict(admission, phase=observer.BEFORE,
        status=value["status"], started_at_utc="2026-01-01T12:00:09.500400+00:00",
        loaded_driver_observation=value))
    base.write(evidence / "nvda-audio.json", driver.fixture_failed_audio)
    dll = prior.Dll()
    dll.locates = {key: (13, 0) for key in dll.locates}
    after = prior.run_observation(evidence, driver, phase=pnp.AFTER, dll=dll)
    if after["status"] != "COMPLETE_READ_ONLY_OBSERVATION":
        raise AssertionError(after)
    base.write(evidence / (pnp.AFTER + ".json"), dict(admission, phase=pnp.AFTER,
        status=after["status"], started_at_utc="2026-01-01T12:00:51.000100+00:00",
        devnode_observation=after))
    return value, settled


def retain_worker_request(evidence, driver):
    context = observer.admit(*arguments(evidence, driver))
    raw = observer.packed(dict(context["spec"], executable=str(context["runtime"])))
    path = evidence / "readonly-endpoint" / (observer.BEFORE + ".request.json")
    path.write_bytes(raw)
    return context, path, raw


class LoadedImageOriginalContracts(unittest.TestCase):
    def test_actual_before_admission_binds_three_roots_completed_devnodes_and_exact_owned_image(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            context = observer.admit(*arguments(evidence, driver))
            self.assertEqual(context["target"], TARGET)
            self.assertEqual(context["spec"]["arguments"][-2:],
                             ["--loaded-driver-worker", observer.BEFORE])
            self.assertEqual(context["sources"]["loaded_driver_observer"]["git_blob_sha1"],
                             control.LOADED_DRIVER_BLOB)
            self.assertEqual(context["spec"]["binding"]["original_devnode_observation"]["phase"], pnp.BEFORE)
            self.assertEqual(context["spec"]["binding"]["product"], driver.PRODUCT)
            self.assertEqual(context["spec"]["binding"]["helpers"], driver.HELPERS)
            self.assertEqual(context["spec"]["binding"]["control"], base.CONTROL)
            observer.recheck(context)

    def test_stale_native_owner_changed_original_or_incomplete_devnode_refuses_before_query_creation(self):
        mutations = [
            ("native-attempt.json", lambda v: v.update(run_attempt="2")),
            ("family-settlement.json", lambda v: v.update(status="PENDING")),
            ("native/report.json", lambda v: v["product_owner_lifetime"].update(gui="PENDING")),
            ("readonly-endpoint/" + pnp.BEFORE + ".json",
             lambda v: v.update(status="INCOMPLETE_READ_ONLY_OBSERVATION", error="original failure")),
            (pnp.BEFORE + ".json", lambda v: v["devnode_observation"].update(owned_pid=999)),
        ]
        for name, change in mutations:
            with self.subTest(name=name), TemporaryDirectory() as tmp, admitted_context():
                evidence, driver = admitted_fixture(Path(tmp))
                value = prior.read_json(evidence / name)
                change(value)
                base.write(evidence / name, value)
                with patch.object(diagnostic, "execute") as execute:
                    with self.assertRaises(ValueError):
                        observer.observe(*arguments(evidence, driver))
                    execute.assert_not_called()
                self.assertFalse((evidence / "readonly-endpoint" /
                                  (observer.BEFORE + ".request.json")).exists())

    def test_real_child_retains_complete_originals_and_only_positive_family_settlement_authorizes_cleanup(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            audio = (evidence / "nvda-audio.json").read_bytes()
            value = run_observation(evidence, driver)
            self.assertEqual(value["status"], "COMPLETE_READ_ONLY_OBSERVATION")
            self.assertEqual(value["native_observation"]["status"], "EXACT_IMAGE_BASELINE_OBSERVED")
            self.assertEqual(value["family_settlement"], "SETTLED")
            self.assertEqual(value["exit_code"], value["settled_exit_code"])
            self.assertTrue(value["original_receipts_rechecked"])
            for name in ("stdout", "stderr"):
                raw = (evidence / "readonly-endpoint" / (observer.BEFORE + "." + name + ".bin")).read_bytes()
                self.assertEqual(value[name + "_original"],
                    dict(path=observer.BEFORE + "." + name + ".bin", **observer.digest(raw)))
            settled = observer.require_before_settlement(*arguments(evidence, driver)[1:])
            self.assertEqual(settled["status"], "READ_ONLY_QUERY_FAMILY_SETTLED")
            self.assertEqual(settled["owned_pid"], value["owned_pid"])
            self.assertEqual(audio, (evidence / "nvda-audio.json").read_bytes())

    def test_after_reads_positive_original_baseline_and_complete_devnodes_without_replacing_cleanup_failure(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            before, settled = complete_baseline(evidence, driver)
            context = observer.admit(*arguments(evidence, driver, observer.AFTER))
            self.assertEqual(context["spec"]["binding"]["loaded_image_baseline_family"], settled)
            self.assertEqual(context["target"], TARGET)
            value = run_observation(evidence, driver, phase=observer.AFTER,
                dll=Dll([OTHER, r"\SystemRoot\System32\drivers\disk.sys"]))
            self.assertEqual(value["status"], "COMPLETE_READ_ONLY_OBSERVATION")
            self.assertEqual(value["native_observation"]["status"], "EXACT_IMAGE_NOT_IN_COMPLETE_ENUMERATION")
            self.assertEqual(value["original_cleanup_status"], "FAIL")
            self.assertFalse(value["original_cleanup_result_replaced"])
            self.assertEqual(value["family_settlement"], "SETTLED")
            self.assertEqual(driver.fixture_failed_audio, (evidence / "nvda-audio.json").read_bytes())
            self.assertEqual(before["native_observation"]["status"], "EXACT_IMAGE_BASELINE_OBSERVED")

    def test_missing_changed_unobserved_or_foreign_before_original_cannot_open_after_worker(self):
        changes = [
            (observer.BEFORE + ".json", lambda v: v["loaded_driver_observation"].update(owned_pid=999)),
            ("readonly-endpoint/" + observer.BEFORE + ".json",
             lambda v: v.update(status="INCOMPLETE_READ_ONLY_OBSERVATION", error="no original image")),
            ("cleanup-readonly-admission.json",
             lambda v: v["loaded_driver_family_settlement"].update(owned_pid=999)),
            ("readonly-endpoint/" + pnp.AFTER + ".json",
             lambda v: v.update(family_settlement="NOT_CONFIRMED")),
            (pnp.AFTER + ".json", lambda v: v.update(run_attempt="2")),
            ("nvda-audio.json", lambda v: v.update(cleanup="PASS")),
        ]
        for name, change in changes:
            with self.subTest(name=name), TemporaryDirectory() as tmp, admitted_context():
                evidence, driver = admitted_fixture(Path(tmp))
                complete_baseline(evidence, driver)
                value = prior.read_json(evidence / name)
                change(value)
                base.write(evidence / name, value)
                with patch.object(diagnostic, "execute") as execute:
                    with self.assertRaises(ValueError):
                        observer.observe(*arguments(evidence, driver, observer.AFTER))
                    execute.assert_not_called()
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            complete_baseline(evidence, driver)
            (evidence / "readonly-endpoint" / (observer.BEFORE + ".stdout.bin")).unlink()
            with patch.object(diagnostic, "execute") as execute:
                with self.assertRaises((ValueError, FileNotFoundError)):
                    observer.observe(*arguments(evidence, driver, observer.AFTER))
                execute.assert_not_called()

    def test_no_creation_request_is_not_started_but_orphan_stream_or_missing_settlement_is_refused(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            self.assertEqual(observer.require_before_settlement(*arguments(evidence, driver)[1:]),
                dict(status="NOT_STARTED", endpoint_cleanup_authority="UNCHANGED"))
            names = ["readonly-endpoint/" + observer.BEFORE + suffix
                     for suffix in (".json", ".audio.json", ".stdout.bin", ".stderr.bin", "-work")]
            names.append(observer.BEFORE + ".json")
            for name in names:
                with self.subTest(orphan=name):
                    path = evidence / name
                    base.write(path, b"orphan")
                    with self.assertRaisesRegex(ValueError, "exclusive creation"):
                        observer.require_before_settlement(*arguments(evidence, driver)[1:])
                    path.unlink()
            original_lstat = Path.lstat
            orphan = evidence / "readonly-endpoint" / (observer.BEFORE + ".audio.json")
            def dangling(path):
                if path == orphan:
                    return SimpleNamespace(st_mode=0o120777)
                return original_lstat(path)
            with patch.object(Path, "lstat", dangling):
                with self.assertRaisesRegex(ValueError, "exclusive creation"):
                    observer.require_before_settlement(*arguments(evidence, driver)[1:])
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            run_observation(evidence, driver)
            path = evidence / "readonly-endpoint" / (observer.BEFORE + ".json")
            value = prior.read_json(path)
            value["family_settlement"] = "NOT_CONFIRMED"
            base.write(path, value)
            with self.assertRaisesRegex(ValueError, "positive same-attempt settlement"):
                observer.require_before_settlement(*arguments(evidence, driver)[1:])
            path.unlink()
            with self.assertRaises((ValueError, FileNotFoundError)):
                observer.require_before_settlement(*arguments(evidence, driver)[1:])

    def test_nonzero_or_null_native_result_keeps_settled_owner_and_raw_failure_without_positive_baseline(self):
        for kind in ("exit", "null"):
            with self.subTest(kind=kind), TemporaryDirectory() as tmp, admitted_context():
                evidence, driver = admitted_fixture(Path(tmp))
                dll = Dll()
                if kind == "null":
                    dll.addresses = [0]
                result = run_observation(evidence, driver, dll=dll,
                    exit_code=7 if kind == "exit" else 0, stderr=b"finite failure\n" if kind == "exit" else b"")
                self.assertEqual(result["status"], "INCOMPLETE_READ_ONLY_OBSERVATION")
                self.assertEqual(result["family_settlement"], "SETTLED")
                self.assertTrue(result["original_receipts_rechecked"])
                settled = observer.require_before_settlement(*arguments(evidence, driver)[1:])
                self.assertEqual(settled["query_status"], "INCOMPLETE_READ_ONLY_OBSERVATION")
                context = observer.admit(*arguments(evidence, driver))
                with self.assertRaisesRegex(ValueError, "successful settled before"):
                    observer._query_originals(context, baseline=True)

    def test_original_changed_during_actual_child_retains_native_original_and_first_readmission_failure(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            path = evidence / "nvda-runtime.json"
            result = run_observation(evidence, driver,
                mutation=lambda: path.write_bytes(path.read_bytes() + b" "))
            self.assertEqual(result["family_settlement"], "SETTLED")
            self.assertEqual(result["status"], "INCOMPLETE_READ_ONLY_OBSERVATION")
            self.assertFalse(result["original_receipts_rechecked"])
            self.assertIn("original devnode admission receipt changed", result["error"])
            self.assertEqual(result["native_observation"]["status"], "EXACT_IMAGE_BASELINE_OBSERVED")
            self.assertGreater(result["stdout_original"]["bytes"], 0)

    def test_source_pin_and_actual_source_bytes_change_refuse_without_an_alternative_loader(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            with patch.object(control, "LOADED_DRIVER_BLOB", "0" * 40):
                with self.assertRaisesRegex(ValueError, "exact source pin"):
                    observer.admit(*arguments(evidence, driver))
            context = observer.admit(*arguments(evidence, driver))
            original = driver.source_bytes
            driver.source_bytes = lambda path: original(path) + (b"\n" if Path(path).name ==
                "observe_owned_loaded_driver.py" else b"")
            with self.assertRaisesRegex(ValueError, "complete devnode source changed"):
                observer.recheck(context)

    def test_primary_execute_validation_and_nonzero_failures_survive_secondary_held_source_close(self):
        cases = [(dict(exit_code=7), "exited nonzero"),
                 (dict(execute_failure=True), "finite primary image execute failure"),
                 (dict(raw_output=b"not JSON\n"), "JSONDecodeError"),
                 (dict(raw_output=b'{"schema":"foreign"}\n'), "loaded-driver original")]
        for options, message in cases:
            with self.subTest(options=options), TemporaryDirectory() as tmp, admitted_context():
                evidence, driver = admitted_fixture(Path(tmp))
                original = driver.fixture_caller.held_file
                @contextmanager
                def held(path, maximum, expected=None):
                    with original(path, maximum, expected) as value:
                        yield value
                    if Path(path) == Path(sys.executable).resolve(strict=True):
                        raise OSError("finite secondary image retained close")
                driver.fixture_caller.held_file = held
                value = run_observation(evidence, driver, **options)
                self.assertIn(message, value["error"])
                self.assertEqual(value["family_settlement"], "SETTLED")
                self.assertTrue(any("finite secondary image retained close" in note
                                    for note in value["secondary_notes"]))

    def test_final_receipt_failure_preserves_first_command_error_and_cannot_authorize_cleanup(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            original = driver.fixture_caller.write_new
            def write(path, raw):
                if Path(path).name == observer.BEFORE + ".json":
                    raise OSError("finite secondary image receipt failure")
                return original(path, raw)
            driver.fixture_caller.write_new = write
            with self.assertRaisesRegex(ValueError, "exited nonzero") as caught:
                run_observation(evidence, driver, exit_code=7)
            self.assertTrue(any("finite secondary image receipt failure" in note
                                for note in getattr(caught.exception, "__notes__", ())))
            with self.assertRaises((ValueError, FileNotFoundError)):
                observer.require_before_settlement(*arguments(evidence, driver)[1:])

    def test_after_all_null_does_not_turn_prior_positive_image_or_original_cleanup_failure_into_absence(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            complete_baseline(evidence, driver)
            dll = Dll()
            dll.addresses = [0, 0]
            value = run_observation(evidence, driver, phase=observer.AFTER, dll=dll)
            self.assertEqual(value["status"], "INCOMPLETE_READ_ONLY_OBSERVATION")
            self.assertEqual(value["native_observation"]["status"], "UNOBSERVED")
            self.assertIn("NULL or duplicate", value["error"])
            self.assertEqual(value["original_cleanup_status"], "FAIL")
            self.assertEqual(driver.fixture_failed_audio, (evidence / "nvda-audio.json").read_bytes())


class LoadedImageWorkerContracts(unittest.TestCase):
    def test_worker_rechecks_actual_originals_before_inert_ctypes_and_emits_complete_request_bound_bytes(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            context, path, raw = retain_worker_request(evidence, driver)
            output, dll = io.BytesIO(), Dll()
            api = observer.NativeApi(dll, get_error=lambda: dll.error, clock=lambda: 0.0)
            with patch.object(observer.NativeApi, "system", return_value=api) as system, \
                    patch.object(observer.sys, "stdout", SimpleNamespace(buffer=output)):
                self.assertEqual(observer.worker(*arguments(evidence, driver)), 0)
            system.assert_called_once_with(r"C:\Windows")
            value = support.decode(output.getvalue())
            observer.require_native(value, observer.BEFORE, TARGET, raw, baseline=True)
            self.assertEqual(value["request_sha256"], sha256(raw).hexdigest())
            self.assertEqual(output.getvalue().count(b"\n"), 1)
            self.assertEqual(path.read_bytes(), raw)

    def test_changed_worker_target_arguments_source_or_budget_never_loads_psapi(self):
        changes = [
            lambda v: v["target"].update(image=IMAGE + ".foreign"),
            lambda v: v.update(mode=observer.AFTER),
            lambda v: v["limits"].update(maximum_drivers=1024),
            lambda v: v["sources"]["loaded_driver_observer"].update(git_blob_sha1="f" * 40),
            lambda v: v["arguments"].append("--image=foreign"),
            lambda v: v.update(executable="foreign"),
        ]
        for change in changes:
            with self.subTest(change=change), TemporaryDirectory() as tmp, admitted_context():
                evidence, driver = admitted_fixture(Path(tmp))
                _, path, raw = retain_worker_request(evidence, driver)
                value = support.decode(raw)
                change(value)
                path.write_bytes(observer.packed(value))
                with patch.object(observer.NativeApi, "system") as system:
                    with self.assertRaisesRegex(ValueError, "independently re-admitted"):
                        observer.worker(*arguments(evidence, driver))
                    system.assert_not_called()

    def test_systemroot_or_original_preparation_change_refuses_before_library_load(self):
        for which in ("root", "original"):
            with self.subTest(which=which), TemporaryDirectory() as tmp, admitted_context():
                evidence, driver = admitted_fixture(Path(tmp))
                retain_worker_request(evidence, driver)
                if which == "root":
                    observer.os.environ["SystemRoot"] = r"D:\Windows"
                else:
                    path = evidence / "nvda-runtime.json"
                    path.write_bytes(path.read_bytes() + b" ")
                with patch.object(observer.NativeApi, "system") as system:
                    with self.assertRaises(ValueError):
                        observer.worker(*arguments(evidence, driver))
                    system.assert_not_called()

    def test_loader_failure_has_zero_calls_and_remains_unobserved_with_original_error(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            _, _, raw = retain_worker_request(evidence, driver)
            output = io.BytesIO()
            with patch.object(observer.NativeApi, "system", side_effect=OSError("finite PSAPI loader failure")), \
                    patch.object(observer.sys, "stdout", SimpleNamespace(buffer=output)):
                self.assertEqual(observer.worker(*arguments(evidence, driver)), 0)
            value = support.decode(output.getvalue())
            self.assertEqual(value["api_calls"], 0)
            self.assertEqual(value["status"], "UNOBSERVED")
            self.assertIn("finite PSAPI loader failure", value["error"])
            observer.require_native(value, observer.BEFORE, TARGET, raw)
            with self.assertRaises(ValueError):
                observer.require_native(value, observer.BEFORE, TARGET, raw, baseline=True)

    def test_worker_preserves_native_failure_when_original_request_changes_during_the_query(self):
        for primary in (False, True):
            with self.subTest(primary=primary), TemporaryDirectory() as tmp, admitted_context():
                evidence, driver = admitted_fixture(Path(tmp))
                _, path, raw = retain_worker_request(evidence, driver)
                output, dll = io.BytesIO(), Dll()
                if primary:
                    dll.addresses = [0]
                def system(windows):
                    path.write_bytes(raw + b" ")
                    return observer.NativeApi(dll, get_error=lambda: dll.error, clock=lambda: 0.0)
                with patch.object(observer.NativeApi, "system", side_effect=system), \
                        patch.object(observer.sys, "stdout", SimpleNamespace(buffer=output)):
                    self.assertEqual(observer.worker(*arguments(evidence, driver)), 0)
                value = support.decode(output.getvalue())
                self.assertEqual(value["status"], "UNOBSERVED")
                self.assertIn("NULL or duplicate" if primary else "original worker request changed", value["error"])
                observer.require_native(value, observer.BEFORE, TARGET, raw)

    def test_stdout_short_write_and_flush_failure_do_not_claim_worker_completion(self):
        for failure in ("short", "flush"):
            with self.subTest(failure=failure), TemporaryDirectory() as tmp, admitted_context():
                evidence, driver = admitted_fixture(Path(tmp))
                retain_worker_request(evidence, driver)
                class Sink:
                    def write(self, raw):
                        return len(raw) - 1 if failure == "short" else len(raw)
                    def flush(self):
                        raise OSError("finite loaded-image flush failure")
                dll = Dll()
                with patch.object(observer.NativeApi, "system",
                        return_value=observer.NativeApi(dll, get_error=lambda: dll.error, clock=lambda: 0.0)), \
                        patch.object(observer.sys, "stdout", SimpleNamespace(buffer=Sink())):
                    with self.assertRaises(ValueError if failure == "short" else OSError):
                        observer.worker(*arguments(evidence, driver))


@contextmanager
def controller_context(evidence):
    evidence = Path(evidence).resolve(strict=True)
    events = []
    identity = dict(product=dict(commit="1" * 40), helpers=dict(commit="2" * 40),
                    control=dict(commit=base.CONTROL))
    def read_identity(path, expected):
        events.append("identity")
        return dict(expected)
    driver = SimpleNamespace(PRODUCT=identity["product"], HELPERS=identity["helpers"], identity=read_identity)
    def helper_gate(*args):
        events.append("helper-source")
        return dict(status="PASS", methods=163)
    native_control = SimpleNamespace(source_gate=helper_gate, write_new=support.write_new,
                                    original=support.original, ORIGINALS=support.ORIGINALS)
    current_gate = Mock(side_effect=lambda *args: events.append("current-source") or dict(status="PASS"))
    owners = Mock(side_effect=lambda *args: events.append("owners"))
    query = SimpleNamespace(worker=Mock(side_effect=lambda *args: events.append("worker") or 0),
        observe=Mock(return_value=dict(status="COMPLETE_READ_ONLY_OBSERVATION")),
        require_before_settlement=Mock(return_value=dict(status="READ_ONLY_QUERY_FAMILY_SETTLED")))
    devnodes = SimpleNamespace(require_before_settlement=Mock(
        return_value=dict(status="READ_ONLY_QUERY_FAMILY_SETTLED")))
    def load(path, name, expected):
        if path == control.CONTROL / control.LOADED_DRIVER_PATH and expected == control.LOADED_DRIVER_BLOB:
            events.append("load")
            return query
        if path == control.CONTROL / control.PNP_PATH and expected == control.PNP_BLOB:
            events.append("load-devnodes")
            return devnodes
        raise AssertionError("The controller selected another diagnostic source.")
    def context(args):
        return wiring.PRODUCT, wiring.HELPERS, evidence, driver, native_control, object(), deepcopy(identity)
    environment = dict(os.environ, CURRENT_PRODUCT_ROOT=str(wiring.PRODUCT),
        CURRENT_PRODUCT_HELPERS=str(wiring.HELPERS), PROCESS_NATIVE_EVIDENCE=str(evidence),
        CONTROL_COMMIT=base.CONTROL, GITHUB_RUN_ID="42", GITHUB_RUN_ATTEMPT="1")
    with patch.object(control.os, "environ", environment), \
            patch.object(control, "context", side_effect=context), \
            patch.object(control, "source_gate", current_gate), \
            patch.object(control, "cleanup_admission", owners), \
            patch.object(control, "load_file", side_effect=load), \
            patch.object(control, "emit"), patch.object(control, "emit_original"):
        yield SimpleNamespace(events=events, driver=driver, native=native_control, query=query,
                              devnodes=devnodes, current_gate=current_gate, owners=owners, identity=identity)


class LoadedImageControllerContracts(unittest.TestCase):
    def test_fixed_worker_requires_both_completed_source_receipts_and_all_owners_before_psapi_entry(self):
        with TemporaryDirectory() as tmp, controller_context(Path(tmp)) as fixture:
            self.assertEqual(control.main(["--loaded-driver-worker", observer.BEFORE]), 0)
            self.assertEqual(fixture.events,
                ["helper-source", "current-source", "owners", "load", "worker"] + ["identity"] * 3)
            self.assertEqual(fixture.query.worker.call_args.args[0], observer.BEFORE)
            self.assertIs(fixture.query.worker.call_args.args[-1], control)

    def test_invalid_worker_input_or_source_refusal_never_reaches_loaded_driver_worker(self):
        for argv in (["--loaded-driver-worker"], ["--loaded-driver-worker", "foreign"],
                     ["--loaded-driver-worker", observer.BEFORE, "--image=foreign"]):
            with self.subTest(argv=argv), TemporaryDirectory() as tmp, controller_context(Path(tmp)) as fixture:
                with self.assertRaises(ValueError):
                    control.main(argv)
                fixture.query.worker.assert_not_called()
                self.assertEqual(fixture.events, [])
        with TemporaryDirectory() as tmp, controller_context(Path(tmp)) as fixture:
            fixture.current_gate.side_effect = ValueError("finite source original refusal")
            with self.assertRaisesRegex(ValueError, "finite source original refusal"):
                control.main(["--loaded-driver-worker", observer.BEFORE])
            fixture.query.worker.assert_not_called()

    def test_parent_query_phases_read_complete_gates_and_retain_diagnostic_failures_as_originals(self):
        for phase in observer.MODES:
            with self.subTest(phase=phase), TemporaryDirectory() as tmp, controller_context(Path(tmp)) as fixture:
                fixture.query.observe.return_value = dict(status="INCOMPLETE_READ_ONLY_OBSERVATION",
                                                         error="finite original PSAPI failure")
                argv = ["--phase", phase, "--product", str(wiring.PRODUCT),
                        "--helpers", str(wiring.HELPERS), "--evidence", tmp, "--control-commit", base.CONTROL]
                self.assertEqual(control.main(argv), 0)
                self.assertEqual(fixture.events[:4], ["owners", "helper-source", "current-source", "load"])
                value = prior.read_json(Path(tmp) / (phase + ".json"))
                self.assertEqual(value["status"], "INCOMPLETE_READ_ONLY_OBSERVATION")
                self.assertEqual(value["loaded_driver_observation"]["error"], "finite original PSAPI failure")
                self.assertEqual(fixture.query.observe.call_args.args[0], phase)

    def test_cleanup_admission_keeps_original_and_devnode_owners_and_requires_the_new_query_family(self):
        for failure in (False, True):
            with self.subTest(failure=failure), TemporaryDirectory() as tmp, controller_context(Path(tmp)) as fixture:
                def original(*args):
                    fixture.events.append("original-owner")
                    args[-1]["readonly_family_settlement"] = dict(status="READ_ONLY_QUERY_FAMILY_SETTLED")
                if failure:
                    fixture.query.require_before_settlement.side_effect = ValueError("finite unsettled image family")
                with patch.object(control, "readonly_admission", side_effect=original):
                    argv = ["--phase", "cleanup-readonly-admission", "--product", str(wiring.PRODUCT),
                        "--helpers", str(wiring.HELPERS), "--evidence", tmp, "--control-commit", base.CONTROL]
                    if failure:
                        with self.assertRaisesRegex(ValueError, "finite unsettled image family"):
                            control.main(argv)
                    else:
                        self.assertEqual(control.main(argv), 0)
                fixture.devnodes.require_before_settlement.assert_called_once()
                fixture.query.require_before_settlement.assert_called_once()
                value = prior.read_json(Path(tmp) / "cleanup-readonly-admission.json")
                self.assertEqual(value["readonly_family_settlement"]["status"], "READ_ONLY_QUERY_FAMILY_SETTLED")
                self.assertEqual(value["devnode_family_settlement"]["status"], "READ_ONLY_QUERY_FAMILY_SETTLED")
                self.assertEqual(value["status"], "FAIL" if failure else "PASS")
                if failure:
                    self.assertNotIn("loaded_driver_family_settlement", value)
                else:
                    self.assertEqual(value["loaded_driver_family_settlement"]["status"],
                                     "READ_ONLY_QUERY_FAMILY_SETTLED")

    def test_worker_first_error_survives_source_close_and_fixed_original_inventory_has_all_twelve_leaves(self):
        with TemporaryDirectory() as tmp, controller_context(Path(tmp)) as fixture:
            fixture.query.worker.side_effect = ValueError("finite primary loaded image worker")
            fixture.driver.identity = Mock(side_effect=OSError("finite secondary source identity"))
            with self.assertRaisesRegex(ValueError, "finite primary loaded image worker") as caught:
                control.main(["--loaded-driver-worker", observer.AFTER])
            self.assertTrue(any("finite secondary source identity" in note
                                for note in getattr(caught.exception, "__notes__", ())))
        names = [phase + ".json" for phase in observer.MODES]
        names += ["readonly-endpoint/" + phase + suffix for phase in observer.MODES
                  for suffix in (".json", ".request.json", ".audio.json", ".stdout.bin", ".stderr.bin")]
        self.assertEqual(len(names), 12)
        self.assertTrue(all(name in control.EXTRA_ORIGINALS for name in names))
        for name in names:
            expected = control.MAX_JSON if name.endswith(".audio.json") or not name.startswith(
                "readonly-endpoint/") else observer.MAX_RESULT
            self.assertEqual(control.EXTRA_ORIGINALS[name], expected)
        self.assertNotIn("readonly-endpoint/loaded-driver-after-refusal/foreign.bin", control.EXTRA_ORIGINALS)



class LoadedImageAdmissionNamespaceContracts(unittest.TestCase):
    def test_real_exclusive_loaders_keep_prior_pnp_gate_and_admit_loaded_query_without_borrowing_modules(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            result = run_observation(evidence, driver)
            self.assertEqual(result["status"], "COMPLETE_READ_ONLY_OBSERVATION")
            with production_admission_loaders(driver) as created:
                old = control.load_file(control.CONTROL / control.PNP_PATH,
                    "_current_reader_devnode_cleanup_admission", control.PNP_BLOB)
                prior_settled = old.require_before_settlement(*arguments(evidence, driver)[1:])
                legacy = {name: module for name, module, _, _, _ in created}
                self.assertIn("_devnodes_original_endpoint_validator", legacy)
                self.assertIn("_devnodes_original_receipt_caller", legacy)
                current = control.load_file(control.CONTROL / control.LOADED_DRIVER_PATH,
                    "_current_reader_loaded_driver_cleanup_admission", control.LOADED_DRIVER_BLOB)
                settled = current.require_before_settlement(*arguments(evidence, driver)[1:])
                self.assertEqual(prior_settled["status"], "READ_ONLY_QUERY_FAMILY_SETTLED")
                self.assertEqual(settled["owned_pid"], result["owned_pid"])
                private = [(name, module) for name, module, _, _, _ in created
                           if name.startswith(observer.ADMISSION_PREFIX)]
                self.assertEqual(len(private), 4)
                self.assertTrue(all(name not in sys.modules for name, _ in private))
                self.assertTrue(all(sys.modules.get(name) is module for name, module in legacy.items()))
                self.assertTrue(all(module is not old for _, module in private))

    def test_real_after_and_historical_before_load_all_twelve_sources_and_retain_objects_after_registry_close(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            _, baseline = complete_baseline(evidence, driver)
            tokens = [SimpleNamespace(hex=char * 32) for char in ("b", "c", "d")]
            with production_admission_loaders(driver) as created, \
                    patch.object(observer, "uuid4", side_effect=tokens):
                context = observer.admit(*arguments(evidence, driver, observer.AFTER))
                self.assertEqual(len(created), observer.MAX_ADMISSION_LOADS)
                self.assertEqual(len({name for name, _, _, _, _ in created}), 12)
                self.assertEqual(len(context["_admission_modules"]), 12)
                self.assertTrue(all(type(module) is ModuleType
                    and module in context["_admission_modules"] for _, module, _, _, _ in created))
                self.assertTrue(all(name not in sys.modules for name, _, _, _, _ in created))
                self.assertEqual(context["spec"]["binding"]["loaded_image_baseline_family"], baseline)
                observer.recheck(context)
                repeated = observer.admit(*arguments(evidence, driver, observer.AFTER))
                original_request = observer.packed(dict(context["spec"], executable=str(context["runtime"])))
                repeated_request = observer.packed(dict(repeated["spec"], executable=str(repeated["runtime"])))
                self.assertEqual(original_request, repeated_request)
                self.assertNotIn(observer.ADMISSION_PREFIX.encode("ascii"), original_request)
                self.assertTrue(all(name.startswith(observer.ADMISSION_PREFIX + "b" * 32 + "_")
                                    for name, _, _, _, _ in created[:12]))
                self.assertTrue(all(name.startswith(observer.ADMISSION_PREFIX + "c" * 32 + "_")
                                    for name, _, _, _, _ in created[12:]))
                result = run_observation(evidence, driver, phase=observer.AFTER,
                    dll=Dll([OTHER, r"\SystemRoot\System32\drivers\disk.sys"]))
                self.assertEqual(result["status"], "COMPLETE_READ_ONLY_OBSERVATION")
                self.assertEqual(result["native_observation"]["status"], "EXACT_IMAGE_NOT_IN_COMPLETE_ENUMERATION")
                self.assertEqual(result["family_settlement"], "SETTLED")
                self.assertEqual(result["original_cleanup_status"], "FAIL")
                self.assertEqual(len(created), 36)
                self.assertEqual(len({name for name, _, _, _, _ in created}), 36)
                self.assertTrue(all(name not in sys.modules for name, _, _, _, _ in created))
                self.assertEqual(driver.fixture_failed_audio, (evidence / "nvda-audio.json").read_bytes())

    def test_fixed_source_pin_role_and_preoccupied_private_name_refuse_before_the_real_loader(self):
        path = control.CONTROL / observer.PNP_PATH
        cases = [("control", path, "_foreign_admission_name", observer.PNP_BLOB),
                 ("control", path, "_loaded_driver_original_devnodes", "0" * 40),
                 ("control", path.with_name("other.py"), "_loaded_driver_original_devnodes", observer.PNP_BLOB),
                 ("helpers", path, "_loaded_driver_original_devnodes", observer.PNP_BLOB)]
        for role, selected, name, expected in cases:
            with self.subTest(role=role, name=name, path=selected, expected=expected):
                with patch.object(control, "load_file", wraps=REAL_LOAD_FILE) as loader:
                    with observer._AdmissionModules(wiring.route, control, wiring.HELPERS) as scope:
                        with self.assertRaisesRegex(ValueError, "different complete source"):
                            scope.load(role, selected, name, expected)
                        loader.assert_not_called()
                        self.assertEqual(scope.owned, [])
        token = "a" * 32
        name = observer.ADMISSION_PREFIX + token + "_1"
        foreign = ModuleType("foreign_existing_module")
        with patch.object(observer, "uuid4", return_value=SimpleNamespace(hex=token)), \
                patch.dict(sys.modules, {name: foreign}), \
                patch.object(control, "load_file", wraps=REAL_LOAD_FILE) as loader:
            with observer._AdmissionModules(wiring.route, control, wiring.HELPERS) as scope:
                with self.assertRaisesRegex(ValueError, "occupied"):
                    scope.current.load_file(path, "_loaded_driver_original_devnodes", observer.PNP_BLOB)
                loader.assert_not_called()
            self.assertIs(sys.modules[name], foreign)

    def test_real_loader_hash_refuses_changed_complete_source_without_registering_or_executing_it(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve(strict=True)
            path = root / observer.PNP_PATH
            path.parent.mkdir(parents=True)
            raw = (control.CONTROL / observer.PNP_PATH).read_bytes()
            self.assertEqual(wiring.route.blob(raw), observer.PNP_BLOB)
            path.write_bytes(raw + b"\n")
            current = SimpleNamespace(CONTROL=root, load_file=REAL_LOAD_FILE)
            with observer._AdmissionModules(wiring.route, current, wiring.HELPERS) as scope:
                with self.assertRaisesRegex(ValueError, "complete pinned controller"):
                    scope.current.load_file(path, "_loaded_driver_original_devnodes", observer.PNP_BLOB)
                self.assertEqual(scope.owned, [])
                self.assertNotIn(scope.prefix + "1", sys.modules)
            self.assertEqual(path.read_bytes(), raw + b"\n")

    def test_owned_namespace_close_keeps_primary_error_and_never_removes_a_foreign_replacement(self):
        for primary in (False, True):
            with self.subTest(primary=primary):
                scope = observer._AdmissionModules(wiring.route, control, wiring.HELPERS)
                replacement, unrelated = ModuleType("replacement"), ModuleType("unrelated")
                unrelated_name = scope.prefix + "unrelated"
                name, error = None, ValueError("finite primary admission failure")
                try:
                    with patch.dict(sys.modules, {unrelated_name: unrelated}):
                        with self.assertRaisesRegex(ValueError,
                                "finite primary admission failure" if primary else "changed before close") as caught:
                            with scope:
                                module = scope.current.load_file(control.CONTROL / observer.PNP_PATH,
                                    "_loaded_driver_original_devnodes", observer.PNP_BLOB)
                                name = scope.owned[0][0]
                                self.assertIs(sys.modules[name], module)
                                sys.modules[name] = replacement
                                if primary:
                                    raise error
                        self.assertIs(sys.modules[name], replacement)
                        self.assertIs(sys.modules[unrelated_name], unrelated)
                        if primary:
                            self.assertIs(caught.exception, error)
                            self.assertTrue(any("Owned admission namespace close" in note
                                                for note in getattr(error, "__notes__", ())))
                finally:
                    if name is not None and sys.modules.get(name) is replacement:
                        del sys.modules[name]

    def test_twelve_actual_loads_are_finite_and_closed_views_cannot_load_again(self):
        scope = observer._AdmissionModules(wiring.route, control, wiring.HELPERS)
        with scope:
            for _ in range(observer.MAX_ADMISSION_LOADS):
                scope.current.load_file(control.CONTROL / observer.PNP_PATH,
                    "_loaded_driver_original_devnodes", observer.PNP_BLOB)
            self.assertEqual(scope.calls, 12)
            self.assertEqual(len(scope.owned), 12)
            self.assertTrue(all(sys.modules.get(name) is module for name, module in scope.owned))
            with self.assertRaisesRegex(ValueError, "load count"):
                scope.current.load_file(control.CONTROL / observer.PNP_PATH,
                    "_loaded_driver_original_devnodes", observer.PNP_BLOB)
        self.assertTrue(all(name not in sys.modules for name, _ in scope.owned))
        self.assertIs(scope.current.CONTROL, control.CONTROL)
        self.assertIs(scope.driver.source_bytes, wiring.route.source_bytes)
        with self.assertRaisesRegex(ValueError, "closed"):
            scope.current.load_file(control.CONTROL / observer.PNP_PATH,
                "_loaded_driver_original_devnodes", observer.PNP_BLOB)
        with self.assertRaisesRegex(ValueError, "entered twice"):
            with scope:
                self.fail("A closed namespace cannot be reopened.")



if __name__ == "__main__":
    unittest.main()
