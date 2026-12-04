"""Finite actual producer/consumer and ctypes-boundary contracts.

No Windows devnode, service, registry, driver or NVDA operation runs here.
The complete existing ownership validators stay real. Native API return buffers
are inert; finite ordinary Python children use the actual reviewed family runner.
"""
from contextlib import contextmanager
from copy import deepcopy
import ctypes as C
import base64
from hashlib import sha256
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
base = sys.modules["_current_product_nvda_source_2"]
wiring = sys.modules["_current_product_nvda_source_0"]
control, support, diagnostic = base.control, base.support, base.diagnostic
spec = importlib.util.spec_from_file_location("_owned_devnode_observer_contract",
    ROOT / "scripts/observe_owned_devnode_cleanup.py")
observer = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = observer
spec.loader.exec_module(observer)
DEVICE, OEM = base.DEVICE, base.OEM
CHILDREN = [
    r"SWD\MMDEVAPI\{0.0.0.00000000}.{9644f25e-e351-41cd-b220-44cafc0e1279}",
    r"SWD\MMDEVAPI\{0.0.0.00000000}.{b5fdeb4c-68bc-4830-bd79-961c79d88900}",
    r"SWD\MMDEVAPI\{0.0.1.00000000}.{54237a31-a655-4642-8143-4de40ee421f7}",
]
TARGETS = [DEVICE, *CHILDREN]


def relations(children=CHILDREN, device=DEVICE, oem=OEM):
    first = children[0] if children else ""
    continuation = "".join("                            " + value + "\r\n" for value in children[1:])
    return ("Microsoft PnP Utility\r\n\r\nInstance ID:                " + device + "\r\n"
        "Device Description:         VB-Audio Virtual Cable\r\n"
        "Class Name:                 MEDIA\r\n"
        "Class GUID:                 {4d36e96c-e325-11ce-bfc1-08002be10318}\r\n"
        "Manufacturer Name:          VB-Audio Software\r\n"
        "Status:                     Started\r\nDriver Name:                " + oem + "\r\n"
        "Parent:                     HTREE\\ROOT\\0\r\nChildren:                   " + first + "\r\n"
        + continuation + "\r\n").encode("ascii")


def number(value):
    return value.value if isinstance(value, C.c_uint32) else value


def put(pointer, value):
    C.cast(pointer, C.POINTER(C.c_uint32))[0] = value


class Function:
    def __init__(self, name, implementation):
        self.name, self.implementation = name, implementation
        self.argtypes = self.restype = None

    def __call__(self, *arguments):
        return self.implementation(self.name, arguments)


class Dll:
    def __init__(self):
        self.ids = {100: DEVICE, **{201 + index: value for index, value in enumerate(CHILDREN)}}
        self.locates = {(value, flag): (0, node) for node, value in self.ids.items() for flag in (0, 1)}
        self.parents = {201: (0, 100), 202: (0, 100), 203: (0, 100)}
        self.statuses = {node: (0, 8, 0) for node in self.ids}
        self.children = {100: (0, 201)}
        self.siblings = {201: (0, 202), 202: (0, 203), 203: (13, 0)}
        self.identity_codes, self.unterminated, self.calls = {}, set(), []
        for name in observer.API_NAMES:
            setattr(self, name, Function(name, self.invoke))

    def invoke(self, name, arguments):
        self.calls.append((name, arguments))
        if name == "CM_Locate_DevNodeW":
            pointer, text, flag = arguments
            value = C.wstring_at(text)
            code, node = self.locates.get((value, number(flag)), (13, 0))
            if code == 0:
                put(pointer, node)
            return code
        if name == "CM_Get_Device_IDW":
            node, text, length, flag = arguments
            node = number(node)
            code = self.identity_codes.get(node, 0)
            if code == 0:
                if node in self.unterminated:
                    for index in range(number(length)):
                        text[index] = "x"
                else:
                    text.value = self.ids[node]
            return code
        if name == "CM_Get_DevNode_Status":
            status, problem, node, flag = arguments
            code, value, detail = self.statuses[number(node)]
            put(status, value)
            put(problem, detail)
            return code
        pointer, node, flag = arguments
        records = {"CM_Get_Parent": self.parents, "CM_Get_Child": self.children,
                   "CM_Get_Sibling": self.siblings}
        code, value = records[name].get(number(node), (13, 0))
        if code == 0:
            put(pointer, value)
        return code


def native(phase=observer.BEFORE, dll=None, request_raw=b"exact request", targets=TARGETS, clock=lambda: 0.0):
    dll = Dll() if dll is None else dll
    api = observer.NativeApi(dll, clock=clock)
    value = observer.collect_native(phase, list(targets), sha256(request_raw).hexdigest(), api)
    observer.require_native(value, phase, list(targets), request_raw)
    return value, dll, api


class RelationOriginalContracts(unittest.TestCase):
    def test_actual_original_relation_shape_selects_only_three_literal_immediate_children(self):
        raw = relations()
        self.assertEqual(observer.relation_targets(raw, DEVICE, OEM), TARGETS)
        self.assertEqual(observer.relation_targets(raw.replace(b"\r\n", b"\n"), DEVICE, OEM), TARGETS)
        self.assertEqual(raw.count(b"Instance ID:"), 1)

    def test_foreign_root_package_class_or_parent_cannot_supply_a_native_selector(self):
        raw = relations()
        for old, new in ((DEVICE.encode(), rb"ROOT\MEDIA\9999"), (OEM.encode(), b"oem18.inf"),
                         (b"MEDIA\r\n", b"OTHER\r\n"), (b"HTREE\\ROOT\\0", b"ROOT\\MEDIA\\9999"),
                         (b"4d36e96c", b"4d36e96d")):
            with self.subTest(value=new):
                with self.assertRaises(ValueError):
                    observer.relation_targets(raw.replace(old, new), DEVICE, OEM)

    def test_duplicate_record_unknown_localized_and_unterminated_framing_are_refused(self):
        raw = relations()
        for changed in (raw + raw, raw.rstrip(b"\r\n"),
                        raw.replace(b"Children:", b"Descendants:"),
                        raw.replace(b"Instance ID:", b"Identite:"),
                        raw.replace(b"Children:", b"Instance ID:"),
                        raw.replace(b"Microsoft PnP Utility", b"Prefix Microsoft PnP Utility"),
                        raw.replace(b"\r\n                            SWD", b"\r\nSWD")):
            with self.subTest(size=len(changed)):
                with self.assertRaises(ValueError):
                    observer.relation_targets(changed, DEVICE, OEM)

    def test_case_duplicate_prefix_lookalike_and_over_cap_children_never_expand_scope(self):
        extra = CHILDREN[0].replace("9644f25e", "8644f25e")
        cases = [CHILDREN + [CHILDREN[0]], CHILDREN + [CHILDREN[0].lower()],
                 [extra + "-suffix"], [r"ROOT\MEDIA\9999"],
                 [CHILDREN[0].replace("9644f25e", f"{index:08x}") for index in range(9)]]
        for children in cases:
            with self.subTest(children=len(children)):
                with self.assertRaises(ValueError):
                    observer.relation_targets(relations(children), DEVICE, OEM)

    def test_original_byte_and_line_bounds_refuse_nul_non_ascii_and_oversized_streams(self):
        for raw in (relations().replace(b"Started", b"Start\0ed"),
                    relations().replace(b"Started", b"Start\xffed"),
                    relations() + b"x" * 65536, relations().replace(b"Started", b"x" * 1025),
                    relations().replace(b"\r\n\r\n", b"\r\n" * 33, 1)):
            with self.subTest(size=len(raw)):
                with self.assertRaises((ValueError, UnicodeError)):
                    observer.relation_targets(raw, DEVICE, OEM)


class NativeBoundaryContracts(unittest.TestCase):
    def test_actual_ctypes_signatures_use_uint32_outputs_and_only_six_read_apis(self):
        dll, api = Dll(), None
        api = observer.NativeApi(dll, clock=lambda: 0.0)
        self.assertEqual(set(api.functions), set(observer.API_NAMES))
        self.assertEqual(C.sizeof(C.c_uint32), 4)
        for name in observer.API_NAMES:
            function = getattr(dll, name)
            self.assertIs(function.restype, C.c_uint32)
            self.assertEqual(function.argtypes[-1], C.c_uint32)
        self.assertEqual(dll.CM_Locate_DevNodeW.argtypes,
                         [C.POINTER(C.c_uint32), C.POINTER(C.c_wchar), C.c_uint32])
        self.assertEqual(dll.CM_Get_DevNode_Status.argtypes,
                         [C.POINTER(C.c_uint32), C.POINTER(C.c_uint32), C.c_uint32, C.c_uint32])

    def test_real_ctypes_callback_roundtrip_does_not_truncate_unsigned_devinst_or_return_code(self):
        dll, seen = Dll(), []
        factory = getattr(C, "WINFUNCTYPE", C.CFUNCTYPE)
        callback_type = factory(C.c_uint32, C.POINTER(C.c_uint32), C.POINTER(C.c_wchar), C.c_uint32)
        def callback(pointer, text, flags):
            seen.append((C.wstring_at(text, len(DEVICE)), flags))
            pointer[0] = 0xFEDCBA98
            return 0 if flags == 0 else 0x89ABCDEF
        callback_owner = callback_type(callback)
        dll.CM_Locate_DevNodeW = callback_owner
        api = observer.NativeApi(dll, clock=lambda: 0.0)
        self.assertEqual(api.locate(DEVICE, 0), dict(return_code=0, devinst=0xFEDCBA98))
        self.assertEqual(api.locate(DEVICE, 1), dict(return_code=0x89ABCDEF, devinst=None))
        self.assertEqual(seen, [(DEVICE, 0), (DEVICE, 1)])

    def test_actual_baseline_walk_matches_every_literal_lookup_parent_and_complete_child_set(self):
        value, dll, api = native()
        self.assertEqual(value["status"], "BASELINE_OBSERVED")
        self.assertEqual([row["device_id"] for row in value["lookups"]], TARGETS)
        self.assertEqual([row["parent"]["devinst"] for row in value["lookups"][1:]], [100] * 3)
        self.assertTrue(value["enumeration"]["completed"])
        self.assertEqual(value["enumeration"]["terminal_return_code"], 13)
        self.assertEqual(len(api.calls), 22)
        observer.require_native(value, observer.BEFORE, TARGETS, b"exact request", baseline=True)
        self.assertTrue(all(row["operands"]["flags"] == 0 for row in api.calls))

    def test_post_refusal_distinguishes_normal_phantom_unknown_and_conditional_problem_results(self):
        dll = Dll()
        dll.locates[(DEVICE, 0)] = (13, 0)
        dll.statuses[100] = (0, 0x400, 14)
        dll.statuses[201] = (0, 8, 999)
        dll.locates[(CHILDREN[1], 0)] = (5, 0)
        dll.locates[(CHILDREN[2], 0)] = dll.locates[(CHILDREN[2], 1)] = (13, 0)
        value, _, api = native(observer.AFTER, dll)
        self.assertEqual(value["status"], "READ_ONLY_RESULTS_RETAINED")
        self.assertEqual(len(value["lookups"]), 8)
        self.assertEqual(value["lookups"][0]["locate"]["return_code"], 13)
        self.assertEqual(value["lookups"][1]["status"]["problem_number"], 14)
        self.assertIsNone(value["lookups"][2]["status"]["problem_number"])
        self.assertEqual(value["lookups"][4]["locate"]["return_code"], 5)
        self.assertIsNone(value["lookups"][4]["identity"])
        self.assertIsNone(value["enumeration"])
        self.assertFalse(any(row["function"] in ("CM_Get_Child", "CM_Get_Sibling") for row in api.calls))

    def test_status_failure_never_invents_flags_or_a_problem_from_output_buffer_contents(self):
        dll = Dll()
        dll.statuses[201] = (23, 0xFFFFFFFF, 14)
        value, _, _ = native(observer.AFTER, dll)
        row = value["lookups"][2]["status"]
        self.assertEqual(row, dict(return_code=23, flags=None, has_problem=None, problem_number=None))
        baseline, _, _ = native(observer.BEFORE, dll)
        self.assertEqual(baseline["status"], "UNOBSERVED")
        with self.assertRaises(ValueError):
            observer.require_native(baseline, observer.BEFORE, TARGETS, b"exact request", baseline=True)

    def test_changed_native_identity_is_retained_without_status_parent_or_target_adoption(self):
        dll = Dll()
        dll.ids[201] = CHILDREN[0].replace("9644f25e", "8644f25e")
        value, _, api = native(observer.BEFORE, dll)
        self.assertEqual(value["status"], "UNOBSERVED")
        self.assertEqual(value["lookups"][-1]["identity"]["device_id"], dll.ids[201])
        self.assertIsNone(value["lookups"][-1]["status"])
        self.assertEqual(api.calls[-1]["function"], "CM_Get_Device_IDW")
        self.assertFalse(any(call["function"] == "CM_Get_Parent" for call in api.calls))

    def test_buffer_small_or_unterminated_native_identity_stays_unobserved(self):
        for kind in ("small", "unterminated"):
            dll = Dll()
            if kind == "small":
                dll.identity_codes[100] = 26
            else:
                dll.unterminated.add(100)
            value, _, api = native(observer.BEFORE, dll)
            self.assertEqual(value["status"], "UNOBSERVED")
            self.assertEqual(len(api.calls), 2)
            self.assertFalse(any(call["function"] == "CM_Get_DevNode_Status" for call in api.calls))

    def test_new_immediate_child_is_rejected_after_identity_only_without_recursive_or_status_query(self):
        dll = Dll()
        dll.siblings[203], dll.ids[999] = (0, 999), CHILDREN[0].replace("9644f25e", "8644f25e")
        value, _, api = native(observer.BEFORE, dll)
        self.assertEqual(value["status"], "UNOBSERVED")
        touches = [call for call in api.calls if call["operands"].get("devinst") == 999]
        self.assertEqual([call["function"] for call in touches], ["CM_Get_Device_IDW"])
        self.assertNotIn(dll.ids[999], value["targets"])
        self.assertFalse(value["enumeration"]["completed"])

    def test_changed_parent_is_not_followed_and_cannot_supply_a_baseline(self):
        dll = Dll()
        dll.parents[201] = (0, 999)
        value, _, api = native(observer.AFTER, dll)
        self.assertIs(value["lookups"][2]["parent"]["is_original_root"], False)
        self.assertFalse(value["lookups"][2]["parent"]["identity_followed"])
        self.assertFalse(any(call["operands"].get("devinst") == 999 for call in api.calls))
        baseline, _, _ = native(observer.BEFORE, dll)
        self.assertEqual(baseline["status"], "UNOBSERVED")

    def test_no_original_root_lookup_does_not_invent_a_parent_identity(self):
        dll = Dll()
        dll.locates[(DEVICE, 0)] = dll.locates[(DEVICE, 1)] = (13, 0)
        value, _, api = native(observer.AFTER, dll)
        self.assertIsNone(value["lookups"][2]["parent"]["is_original_root"])
        self.assertFalse(value["lookups"][2]["parent"]["identity_followed"])
        self.assertFalse(any(call["function"] == "CM_Get_Device_IDW"
                             and call["operands"]["devinst"] == 100 for call in api.calls))

    def test_cyclic_or_missing_immediate_child_enumeration_never_becomes_complete(self):
        for kind in ("cycle", "missing", "native-error"):
            dll = Dll()
            if kind == "cycle":
                dll.siblings[203] = (0, 201)
            elif kind == "missing":
                dll.siblings[201] = (13, 0)
            else:
                dll.siblings[203] = (23, 0)
            value, _, api = native(observer.BEFORE, dll)
            self.assertEqual(value["status"], "UNOBSERVED")
            self.assertFalse(value["enumeration"]["completed"])
            self.assertLessEqual(len(api.calls), observer.MAX_CALLS)

    def test_mutating_flags_zero_handles_and_call_count_cap_fail_before_the_native_boundary(self):
        dll, api = Dll(), observer.NativeApi(Dll(), clock=lambda: 0.0)
        for flags in (2, 4, 7, -1, True):
            with self.assertRaises(ValueError):
                api.locate(DEVICE, flags)
        for node in (0, -1, True, 2**32):
            with self.assertRaises(ValueError):
                api.status(node)
        self.assertEqual(api.calls, [])
        for _ in range(observer.MAX_CALLS):
            api.locate(DEVICE, 0)
        with self.assertRaisesRegex(ValueError, "budget"):
            api.locate(DEVICE, 0)
        self.assertEqual(len(api.calls), observer.MAX_CALLS)

    def test_before_and_after_native_call_deadlines_keep_finite_partial_originals(self):
        for values in ([0.0, 6.0], [0.0, 0.0, 6.0]):
            times = iter(values)
            dll = Dll()
            api = observer.NativeApi(dll, clock=lambda: next(times))
            value = observer.collect_native(observer.BEFORE, TARGETS, sha256(b"request").hexdigest(), api)
            self.assertEqual(value["status"], "UNOBSERVED")
            self.assertLessEqual(len(dll.calls), 1)
            self.assertIn("budget" if len(values) == 2 else "deadline", value["error"])

    def test_native_consumer_refuses_changed_request_targets_flags_trace_or_problem_semantics(self):
        original, _, _ = native()
        mutations = [
            lambda v: v.update(request_sha256="f" * 64),
            lambda v: v["targets"].append(CHILDREN[0].replace("9644f25e", "8644f25e")),
            lambda v: v["api_calls"][0]["operands"].update(flags=2),
            lambda v: v["api_calls"][1].update(function="CM_Remove_SubTree"),
            lambda v: v["lookups"][1]["status"].update(problem_number=14),
            lambda v: v["lookups"][1]["identity"].update(return_code=False),
            lambda v: v["enumeration"]["children"][0]["identity"].update(return_code=False),
            lambda v: v["lookups"][1]["parent"].update(identity_followed=True),
            lambda v: v["api_calls"][2].update(return_code=23),
            lambda v: v["lookups"].pop(),
            lambda v: v["enumeration"]["children"][0].update(devinst=999),
            lambda v: v.update(atomic_snapshot=True),
        ]
        for mutation in mutations:
            changed = deepcopy(original)
            mutation(changed)
            with self.subTest(mutation=mutation):
                with self.assertRaises((ValueError, KeyError, TypeError)):
                    observer.require_native(changed, observer.BEFORE, TARGETS, b"exact request", baseline=True)

    def test_post_refusal_consumer_rejects_extra_enumeration_and_unadmitted_parent_reads(self):
        value, _, _ = native(observer.AFTER)
        changed = deepcopy(value)
        changed["enumeration"] = dict(children=[])
        with self.assertRaises(ValueError):
            observer.require_native(changed, observer.AFTER, TARGETS, b"exact request")
        changed = deepcopy(value)
        changed["api_calls"][1]["operands"]["devinst"] = 999
        with self.assertRaises(ValueError):
            observer.require_native(changed, observer.AFTER, TARGETS, b"exact request")

    def test_system_root_validation_refuses_unc_parent_nul_and_foreign_directory_without_loading_dll(self):
        with patch.object(observer.os, "environ", {"SystemRoot": r"C:\Windows"}):
            self.assertEqual(observer.windows_root(r"C:\Windows"), r"C:\Windows")
            for value in (r"\\host\share\Windows", r"C:\Windows\..\Other", "C:\\Windows\0",
                          r"D:\Windows", "Windows", ""):
                with self.assertRaises(ValueError):
                    observer.windows_root(value)


def read_json(path):
    return json.loads(Path(path).read_bytes())


def replace_query_stream(evidence, mode, name, raw):
    prefix = evidence / "readonly-endpoint" / mode
    record = read_json(Path(str(prefix) + ".json"))
    base.write(Path(str(prefix) + "." + name + ".bin"), raw)
    record[name + "_original"] = dict(path=mode + "." + name + ".bin", **observer.digest(raw))
    record[name] = dict(observed_total_bytes=len(raw), retained_bytes=len(raw),
                       sha256=sha256(raw).hexdigest(), complete=True)
    record[name + "_complete"] = True
    base.write(Path(str(prefix) + ".json"), record)


def admitted_fixture(root):
    evidence, driver = base.admitted_fixture(root)
    failed_audio = (evidence / "nvda-audio.json").read_bytes()
    replace_query_stream(evidence, "device-relations", "stdout", relations())
    for mode in ("device-relations", "service-after-refusal"):
        path = evidence / "readonly-endpoint" / (mode + ".json")
        record = read_json(path)
        record["process_family_sources"] = list(wiring.family.records)
        base.write(path, record)
        if mode == "service-after-refusal":
            phase = read_json(evidence / (mode + ".json"))
            phase["readonly_observation"] = record
            base.write(evidence / (mode + ".json"), phase)
    caller = SimpleNamespace(
        load_source=lambda name: driver.reader if name == "windows_nvda_reader_smoke"
            else SimpleNamespace(owned_job_support=lambda: wiring.family),
        held_file=wiring.caller.held_file, write_new=wiring.caller.write_new)
    driver.load_exact = Mock(return_value=caller)
    driver.source_bytes, driver.blob = wiring.route.source_bytes, wiring.route.blob
    driver.fixture_caller, driver.fixture_failed_audio = caller, failed_audio
    base.write(evidence / "nvda-audio.json",
        (evidence / "readonly-endpoint/device-relations.audio.json").read_bytes())
    return evidence, driver


@contextmanager
def admitted_context():
    def loader(path, name, expected):
        allowed = {
            observer.DIAGNOSTIC_PATH: (observer.DIAGNOSTIC_BLOB, diagnostic),
            observer.SETUPAPI_PATH: (observer.SETUPAPI_BLOB, base.observer),
            observer.OBSERVER_PATH: (control.PNP_BLOB, observer),
        }
        for relative, (blob, module) in allowed.items():
            if path == control.CONTROL / relative and expected == blob:
                return module
        raise AssertionError("A different pinned dependency was requested.")
    # This is a plain mapping, never the process's Windows environment API.
    environment = dict(os.environ, GITHUB_RUN_ID="42", GITHUB_RUN_ATTEMPT="1",
        PROCESS_SOURCE_PYTHON=str(Path(sys.executable).resolve(strict=True)), SystemRoot=r"C:\Windows")
    with patch.object(observer.os, "environ", environment), \
            patch.object(base.observer, "datetime", base.Clock), \
            patch.object(control, "load_file", side_effect=loader):
        yield


def arguments(evidence, driver, phase=observer.BEFORE):
    return (phase, evidence, wiring.PRODUCT, wiring.HELPERS, base.CONTROL, driver, support, control)


def run_observation(evidence, driver, *, phase=observer.BEFORE, dll=None, exit_code=0,
                    stderr=b"", mutation=None, raw_output=None, execute_failure=False):
    """Execute the real owner with a finite ordinary child, never Windows APIs.

    The exact intended controller command is asserted first. Only the external
    native-worker boundary is replaced with an already-produced inert API result.
    """
    original_execute = diagnostic.execute
    invoked = []

    def execute(command, work, family, record, *, seconds):
        expected = [str(Path(sys.executable).resolve(strict=True)), "-I", "-B", "-X", "utf8",
                    str((control.CONTROL / observer.CONTROLLER_PATH).resolve(strict=True)),
                    "--devnode-worker", phase]
        if command != expected or family is not wiring.family or seconds != observer.SECONDS:
            raise AssertionError("The admitted worker command, owner or fixed bound changed.")
        invoked.append(tuple(command))
        request = (evidence / "readonly-endpoint" / (phase + ".request.json")).read_bytes()
        value, _, _ = native(phase, dll=dll, request_raw=request)
        payload = observer.packed(value) if raw_output is None else raw_output
        path = evidence / ("fixture-" + phase + "-stdout.bin")
        path.write_bytes(payload)
        code = ("import base64,pathlib,sys;"
                "sys.stdout.buffer.write(pathlib.Path(sys.argv[1]).read_bytes());"
                "assert sys.argv[3].startswith('b64:');"
                "sys.stderr.buffer.write(base64.b64decode(sys.argv[3][4:], validate=True));"
                "raise SystemExit(int(sys.argv[2]))")
        child = [str(Path(sys.executable).resolve(strict=True)), "-I", "-B", "-c",
                 code, str(path), str(exit_code), "b64:" + base64.b64encode(stderr).decode("ascii")]
        streams = original_execute(child, work, family, record, seconds=seconds)
        if mutation is not None:
            mutation()
        if execute_failure:
            raise RuntimeError("finite primary execute failure after actual settlement")
        return streams

    with patch.object(diagnostic, "execute", side_effect=execute):
        result = observer.observe(*arguments(evidence, driver, phase))
    if len(invoked) != 1:
        raise AssertionError("Exactly one finite actual query family was required.")
    return result


def complete_baseline(evidence, driver, *, dll=None):
    result = run_observation(evidence, driver, dll=dll)
    if result["status"] != "COMPLETE_READ_ONLY_OBSERVATION":
        raise AssertionError(result)
    settled = observer.require_before_settlement(*arguments(evidence, driver)[1:])
    admission = read_json(evidence / "cleanup-readonly-admission.json")
    admission["devnode_family_settlement"] = settled
    base.write(evidence / "cleanup-readonly-admission.json", admission)
    before = dict(admission, phase=observer.BEFORE, status=result["status"],
                  started_at_utc="2026-01-01T12:00:09.000400+00:00",
                  devnode_observation=result)
    base.write(evidence / (observer.BEFORE + ".json"), before)
    base.write(evidence / "nvda-audio.json", driver.fixture_failed_audio)
    return result, settled


class OriginalAdmissionContracts(unittest.TestCase):
    def test_complete_original_relations_and_three_source_bindings_admit_only_literal_targets(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            value = observer.admit(*arguments(evidence, driver))
            self.assertEqual(value["targets"], TARGETS)
            self.assertEqual(value["spec"]["arguments"][-2:], ["--devnode-worker", observer.BEFORE])
            self.assertEqual(value["spec"]["binding"]["product"], driver.PRODUCT)
            self.assertEqual(value["spec"]["binding"]["helpers"], driver.HELPERS)
            self.assertEqual(value["spec"]["binding"]["control"], base.CONTROL)
            self.assertEqual(value["sources"]["observer"]["git_blob_sha1"], control.PNP_BLOB)
            self.assertEqual(value["spec"]["binding"]["ownership"]["published_inf"], OEM)
            self.assertEqual(value["spec"]["limits"]["maximum_attempts"], 1)
            observer.recheck(value)

    def test_stale_attempt_unsettled_native_or_product_owner_is_refused_before_any_query(self):
        changes = [
            ("native-attempt.json", lambda v: v.update(run_attempt="2")),
            ("family-settlement.json", lambda v: v.update(status="PENDING")),
            ("native/report.json", lambda v: v["product_owner_lifetime"].update(gui="PENDING")),
            ("native/report.json", lambda v: v["nvda_shutdown"].update(whole_family_settled=False)),
        ]
        for name, mutation in changes:
            with self.subTest(name=name), TemporaryDirectory() as tmp, admitted_context():
                evidence, driver = admitted_fixture(Path(tmp))
                value = read_json(evidence / name)
                mutation(value)
                base.write(evidence / name, value)
                with patch.object(diagnostic, "execute") as execute:
                    with self.assertRaises(ValueError):
                        observer.observe(*arguments(evidence, driver))
                    execute.assert_not_called()
                self.assertFalse((evidence / "readonly-endpoint" /
                                  (observer.BEFORE + ".request.json")).exists())

    def test_incomplete_changed_foreign_or_nonzero_relations_cannot_supply_child_scope(self):
        mutations = [
            lambda v: v.update(status="INCOMPLETE_READ_ONLY_OBSERVATION", error="original query failed"),
            lambda v: v.update(exit_code=7, settled_exit_code=7),
            lambda v: v.update(family_settlement="NOT_CONFIRMED"),
            lambda v: v["request"].update(ownership=dict(device_id=r"ROOT\MEDIA\9999")),
            lambda v: v["stdout_original"].update(sha256="f" * 64),
        ]
        for mutation in mutations:
            with self.subTest(mutation=mutation), TemporaryDirectory() as tmp, admitted_context():
                evidence, driver = admitted_fixture(Path(tmp))
                path = evidence / "readonly-endpoint/device-relations.json"
                value = read_json(path)
                mutation(value)
                base.write(path, value)
                with self.assertRaises(ValueError):
                    observer.admit(*arguments(evidence, driver))
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            replace_query_stream(evidence, "device-relations", "stderr", b"original warning\n")
            with self.assertRaisesRegex(ValueError, "complete successful"):
                observer.admit(*arguments(evidence, driver))

    def test_original_request_stream_live_ownership_and_interpreter_changes_fail_before_creation(self):
        for name in ("readonly-endpoint/device-relations.request.json",
                     "readonly-endpoint/device-relations.stdout.bin", "nvda-audio.json"):
            with self.subTest(name=name), TemporaryDirectory() as tmp, admitted_context():
                evidence, driver = admitted_fixture(Path(tmp))
                path = evidence / name
                path.write_bytes(path.read_bytes() + b" ")
                with patch.object(diagnostic, "execute") as execute:
                    with self.assertRaises(ValueError):
                        observer.observe(*arguments(evidence, driver))
                    execute.assert_not_called()
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            with patch.dict(observer.os.environ, PROCESS_SOURCE_PYTHON=str(evidence)):
                with self.assertRaisesRegex(ValueError, "interpreter"):
                    observer.admit(*arguments(evidence, driver))

    def test_source_blob_pin_and_complete_source_bytes_are_rechecked(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            with patch.object(control, "PNP_BLOB", "0" * 40):
                with self.assertRaisesRegex(ValueError, "pinned complete source"):
                    observer.admit(*arguments(evidence, driver))
            value = observer.admit(*arguments(evidence, driver))
            original = driver.source_bytes
            driver.source_bytes = lambda path: original(path) + b"\n"
            with self.assertRaisesRegex(ValueError, "complete devnode source changed"):
                observer.recheck(value)

    def test_real_owned_query_produces_complete_originals_and_positive_before_family_gate(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            before_audio = (evidence / "nvda-audio.json").read_bytes()
            value = run_observation(evidence, driver)
            self.assertEqual(value["status"], "COMPLETE_READ_ONLY_OBSERVATION")
            self.assertEqual(value["family_settlement"], "SETTLED")
            self.assertEqual(value["exit_code"], 0)
            self.assertEqual(value["settled_exit_code"], 0)
            self.assertGreater(value["owned_pid"], 0)
            self.assertTrue(value["original_receipts_rechecked"])
            self.assertEqual(value["native_observation"]["status"], "BASELINE_OBSERVED")
            root = evidence / "readonly-endpoint"
            for name in ("stdout", "stderr"):
                raw = (root / (observer.BEFORE + "." + name + ".bin")).read_bytes()
                self.assertEqual(value[name + "_original"],
                    dict(path=observer.BEFORE + "." + name + ".bin", **observer.digest(raw)))
            settled = observer.require_before_settlement(*arguments(evidence, driver)[1:])
            self.assertEqual(settled["status"], "READ_ONLY_QUERY_FAMILY_SETTLED")
            self.assertEqual(settled["owned_pid"], value["owned_pid"])
            self.assertEqual(before_audio, (evidence / "nvda-audio.json").read_bytes())

    def test_after_query_reuses_only_complete_original_baseline_and_preserves_cleanup_failure(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            before, settled = complete_baseline(evidence, driver)
            context = observer.admit(*arguments(evidence, driver, observer.AFTER))
            self.assertEqual(context["targets"], TARGETS)
            self.assertEqual(context["spec"]["binding"]["baseline_family_settlement"], settled)
            dll = Dll()
            dll.locates[(DEVICE, 0)] = (13, 0)
            dll.statuses[100] = (0, 0x400, 14)
            value = run_observation(evidence, driver, phase=observer.AFTER, dll=dll)
            self.assertEqual(value["status"], "COMPLETE_READ_ONLY_OBSERVATION")
            self.assertEqual(value["original_cleanup_status"], "FAIL")
            self.assertFalse(value["original_cleanup_result_replaced"])
            self.assertEqual(value["native_observation"]["lookups"][0]["locate"]["return_code"], 13)
            self.assertEqual(value["native_observation"]["lookups"][1]["status"]["problem_number"], 14)
            self.assertIsNone(value["native_observation"]["enumeration"])
            self.assertEqual(driver.fixture_failed_audio, (evidence / "nvda-audio.json").read_bytes())

    def test_missing_or_incomplete_baseline_never_opens_an_after_native_worker(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            base.write(evidence / "nvda-audio.json", driver.fixture_failed_audio)
            with patch.object(diagnostic, "execute") as execute:
                with self.assertRaises((ValueError, FileNotFoundError)):
                    observer.observe(*arguments(evidence, driver, observer.AFTER))
                execute.assert_not_called()
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            complete_baseline(evidence, driver)
            path = evidence / "readonly-endpoint" / (observer.BEFORE + ".json")
            value = read_json(path)
            value.update(status="INCOMPLETE_READ_ONLY_OBSERVATION", error="original baseline error")
            base.write(path, value)
            with patch.object(diagnostic, "execute") as execute:
                with self.assertRaisesRegex(ValueError, "original configured baseline"):
                    observer.observe(*arguments(evidence, driver, observer.AFTER))
                execute.assert_not_called()

    def test_after_original_cleanup_wrapper_and_exact_baseline_family_cannot_be_swapped(self):
        changes = [
            ("cleanup-readonly-admission.json", lambda v: v["devnode_family_settlement"].update(owned_pid=999)),
            (observer.BEFORE + ".json", lambda v: v["devnode_observation"].update(owned_pid=999)),
            ("service-after-refusal.json", lambda v: v.update(run_attempt="2")),
            ("nvda-audio.json", lambda v: v.update(cleanup="PASS")),
        ]
        for name, mutation in changes:
            with self.subTest(name=name), TemporaryDirectory() as tmp, admitted_context():
                evidence, driver = admitted_fixture(Path(tmp))
                complete_baseline(evidence, driver)
                value = read_json(evidence / name)
                mutation(value)
                base.write(evidence / name, value)
                with patch.object(diagnostic, "execute") as execute:
                    with self.assertRaises(ValueError):
                        observer.observe(*arguments(evidence, driver, observer.AFTER))
                    execute.assert_not_called()

    def test_no_request_is_not_started_but_orphan_result_or_stream_is_refused(self):
        for suffix in (None, ".json", ".stdout.bin", ".stderr.bin"):
            with self.subTest(suffix=suffix), TemporaryDirectory() as tmp, admitted_context():
                evidence, driver = admitted_fixture(Path(tmp))
                if suffix is not None:
                    base.write(evidence / "readonly-endpoint" / (observer.BEFORE + suffix), b"original")
                    with self.assertRaisesRegex(ValueError, "without its exclusive"):
                        observer.require_before_settlement(*arguments(evidence, driver)[1:])
                else:
                    self.assertEqual(observer.require_before_settlement(*arguments(evidence, driver)[1:]),
                        dict(status="NOT_STARTED", endpoint_cleanup_authority="UNCHANGED"))

    def test_pending_or_missing_query_family_cannot_authorize_ordinary_cleanup(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            run_observation(evidence, driver)
            path = evidence / "readonly-endpoint" / (observer.BEFORE + ".json")
            value = read_json(path)
            value["family_settlement"] = "NOT_CONFIRMED"
            base.write(path, value)
            with self.assertRaisesRegex(ValueError, "positive same-attempt settlement"):
                observer.require_before_settlement(*arguments(evidence, driver)[1:])
            path.unlink()
            with self.assertRaises((ValueError, FileNotFoundError)):
                observer.require_before_settlement(*arguments(evidence, driver)[1:])

    def test_nonzero_original_worker_retains_raw_output_and_settled_owner_without_baseline_success(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            value = run_observation(evidence, driver, exit_code=7, stderr=b"finite worker failure\n")
            self.assertEqual(value["status"], "INCOMPLETE_READ_ONLY_OBSERVATION")
            self.assertEqual(value["settled_exit_code"], 7)
            self.assertEqual(value["family_settlement"], "SETTLED")
            self.assertIn("exited nonzero", value["error"])
            self.assertEqual((evidence / "readonly-endpoint" /
                (observer.BEFORE + ".stderr.bin")).read_bytes(), b"finite worker failure\n")
            settled = observer.require_before_settlement(*arguments(evidence, driver)[1:])
            self.assertEqual(settled["query_status"], "INCOMPLETE_READ_ONLY_OBSERVATION")
            context = observer.admit(*arguments(evidence, driver))
            with self.assertRaisesRegex(ValueError, "original configured baseline"):
                observer._query_originals(context, baseline=True)

    def test_changed_original_during_actual_query_retains_native_bytes_and_refuses_recheck(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            path = evidence / "nvda-runtime.json"
            value = run_observation(evidence, driver, mutation=lambda: path.write_bytes(path.read_bytes() + b" "))
            self.assertEqual(value["family_settlement"], "SETTLED")
            self.assertEqual(value["status"], "INCOMPLETE_READ_ONLY_OBSERVATION")
            self.assertFalse(value["original_receipts_rechecked"])
            self.assertIn("original devnode admission receipt changed", value["error"])
            self.assertGreater(value["stdout_original"]["bytes"], 0)
            self.assertEqual(value["native_observation"]["status"], "BASELINE_OBSERVED")

    def test_secondary_held_source_close_preserves_actual_nonzero_execute_and_validation_failures(self):
        cases = [
            (dict(exit_code=7), "exited nonzero"),
            (dict(execute_failure=True), "finite primary execute failure"),
            (dict(raw_output=b"not JSON\n"), "JSONDecodeError"),
            (dict(raw_output=b'{"schema":"foreign"}\n'), "native original changed"),
        ]
        for options, expected_error in cases:
            with self.subTest(options=options), TemporaryDirectory() as tmp, admitted_context():
                evidence, driver = admitted_fixture(Path(tmp))
                original = driver.fixture_caller.held_file
                @contextmanager
                def held(path, maximum, expected=None):
                    with original(path, maximum, expected) as value:
                        yield value
                    if Path(path) == Path(sys.executable).resolve(strict=True):
                        raise OSError("finite secondary held-file close")
                driver.fixture_caller.held_file = held
                value = run_observation(evidence, driver, **options)
                self.assertIn(expected_error, value["error"])
                self.assertTrue(any("finite secondary held-file close" in item for item in value["secondary_notes"]))
                self.assertEqual(value["family_settlement"], "SETTLED")
                self.assertFalse(value["original_receipts_rechecked"])

    def test_final_receipt_write_failure_cannot_replace_the_first_worker_failure(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            original = driver.fixture_caller.write_new
            def write(path, raw):
                if Path(path).name == observer.BEFORE + ".json":
                    raise OSError("finite secondary receipt write")
                return original(path, raw)
            driver.fixture_caller.write_new = write
            with self.assertRaisesRegex(ValueError, "exited nonzero") as caught:
                run_observation(evidence, driver, exit_code=7)
            self.assertTrue(any("finite secondary receipt write" in item
                                for item in getattr(caught.exception, "__notes__", ())))
            self.assertTrue((evidence / "readonly-endpoint" /
                             (observer.BEFORE + ".stdout.bin")).is_file())
            with self.assertRaises((ValueError, FileNotFoundError)):
                observer.require_before_settlement(*arguments(evidence, driver)[1:])


def retain_worker_request(evidence, driver):
    context = observer.admit(*arguments(evidence, driver))
    raw = observer.packed(dict(context["spec"], executable=str(context["runtime"])))
    path = evidence / "readonly-endpoint" / (observer.BEFORE + ".request.json")
    path.write_bytes(raw)
    return context, path, raw


class WorkerReadmissionContracts(unittest.TestCase):
    def test_worker_independently_readmits_exact_request_before_actual_inert_ctypes_collection(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            context, path, raw = retain_worker_request(evidence, driver)
            output, dll = io.BytesIO(), Dll()
            api = observer.NativeApi(dll, clock=lambda: 0.0)
            with patch.object(observer.NativeApi, "system", return_value=api) as system, \
                    patch.object(observer.sys, "stdout", SimpleNamespace(buffer=output)):
                self.assertEqual(observer.worker(*arguments(evidence, driver)), 0)
            system.assert_called_once_with(r"C:\Windows")
            actual = output.getvalue()
            self.assertLessEqual(len(actual), observer.MAX_RESULT)
            self.assertEqual(actual.count(b"\n"), 1)
            value = support.decode(actual)
            observer.require_native(value, observer.BEFORE, TARGETS, raw, baseline=True)
            self.assertEqual(value["request_sha256"], sha256(raw).hexdigest())
            self.assertEqual(path.read_bytes(), raw)

    def test_changed_worker_target_mode_limit_or_source_never_loads_a_native_library(self):
        changes = [
            lambda v: v["targets"].append(CHILDREN[0].replace("9644f25e", "8644f25e")),
            lambda v: v.update(mode=observer.AFTER),
            lambda v: v["limits"].update(maximum_native_calls=129),
            lambda v: v["sources"]["observer"].update(git_blob_sha1="f" * 40),
            lambda v: v["arguments"].append("--device=foreign"),
            lambda v: v.update(executable="foreign"),
        ]
        for mutation in changes:
            with self.subTest(mutation=mutation), TemporaryDirectory() as tmp, admitted_context():
                evidence, driver = admitted_fixture(Path(tmp))
                _, path, raw = retain_worker_request(evidence, driver)
                value = support.decode(raw)
                mutation(value)
                path.write_bytes(observer.packed(value))
                with patch.object(observer.NativeApi, "system") as system:
                    with self.assertRaisesRegex(ValueError, "independently re-admitted"):
                        observer.worker(*arguments(evidence, driver))
                    system.assert_not_called()

    def test_system_root_change_and_original_receipt_change_refuse_before_library_load(self):
        for change in ("root", "original"):
            with self.subTest(change=change), TemporaryDirectory() as tmp, admitted_context():
                evidence, driver = admitted_fixture(Path(tmp))
                retain_worker_request(evidence, driver)
                if change == "root":
                    observer.os.environ["SystemRoot"] = r"D:\Windows"
                else:
                    path = evidence / "nvda-runtime.json"
                    path.write_bytes(path.read_bytes() + b" ")
                with patch.object(observer.NativeApi, "system") as system:
                    with self.assertRaises(ValueError):
                        observer.worker(*arguments(evidence, driver))
                    system.assert_not_called()

    def test_worker_startup_native_error_is_retained_as_unobserved_with_zero_native_calls(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            _, path, raw = retain_worker_request(evidence, driver)
            output = io.BytesIO()
            with patch.object(observer.NativeApi, "system", side_effect=OSError("finite loader failure")), \
                    patch.object(observer.sys, "stdout", SimpleNamespace(buffer=output)):
                self.assertEqual(observer.worker(*arguments(evidence, driver)), 0)
            value = support.decode(output.getvalue())
            self.assertEqual(value["status"], "UNOBSERVED")
            self.assertIn("finite loader failure", value["error"])
            self.assertEqual(value["api_calls"], [])
            observer.require_native(value, observer.BEFORE, TARGETS, raw)
            with self.assertRaises(ValueError):
                observer.require_native(value, observer.BEFORE, TARGETS, raw, baseline=True)

    def test_post_native_request_mutation_retains_bytes_and_never_replaces_an_earlier_native_error(self):
        for primary in (False, True):
            with self.subTest(primary=primary), TemporaryDirectory() as tmp, admitted_context():
                evidence, driver = admitted_fixture(Path(tmp))
                _, path, raw = retain_worker_request(evidence, driver)
                output, dll = io.BytesIO(), Dll()
                if primary:
                    dll.statuses[100] = (23, 0, 0)
                def system(windows):
                    path.write_bytes(raw + b" ")
                    return observer.NativeApi(dll, clock=lambda: 0.0)
                with patch.object(observer.NativeApi, "system", side_effect=system), \
                        patch.object(observer.sys, "stdout", SimpleNamespace(buffer=output)):
                    self.assertEqual(observer.worker(*arguments(evidence, driver)), 0)
                value = support.decode(output.getvalue())
                self.assertEqual(value["status"], "UNOBSERVED")
                self.assertIn("configured baseline" if primary else "original worker request changed", value["error"])
                self.assertGreater(len(value["api_calls"]), 0)
                observer.require_native(value, observer.BEFORE, TARGETS, raw)

    def test_complete_worker_stdout_write_and_flush_failure_propagate_without_false_completion(self):
        for failure in ("short", "flush"):
            with self.subTest(failure=failure), TemporaryDirectory() as tmp, admitted_context():
                evidence, driver = admitted_fixture(Path(tmp))
                retain_worker_request(evidence, driver)
                class Sink:
                    def write(self, raw):
                        return len(raw) - 1 if failure == "short" else len(raw)
                    def flush(self):
                        raise OSError("finite stdout flush failure")
                with patch.object(observer.NativeApi, "system",
                        return_value=observer.NativeApi(Dll(), clock=lambda: 0.0)), \
                        patch.object(observer.sys, "stdout", SimpleNamespace(buffer=Sink())):
                    with self.assertRaises(ValueError if failure == "short" else OSError):
                        observer.worker(*arguments(evidence, driver))


@contextmanager
def controller_context(evidence):
    evidence = Path(evidence).resolve(strict=True)
    events = []
    product, helpers = wiring.PRODUCT, wiring.HELPERS
    product_identity, helper_identity = dict(commit="1" * 40), dict(commit="2" * 40)
    identity = dict(product=product_identity, helpers=helper_identity, control=dict(commit=base.CONTROL))
    def identity_reader(path, expected):
        events.append("identity")
        return dict(expected)
    driver = SimpleNamespace(PRODUCT=product_identity, HELPERS=helper_identity, identity=identity_reader)
    def helper_gate(*args):
        events.append("helper-source")
        return dict(status="PASS", methods=163)
    native_control = SimpleNamespace(source_gate=helper_gate, write_new=support.write_new,
        original=support.original, ORIGINALS=support.ORIGINALS)
    current_gate = Mock(side_effect=lambda *args: events.append("current-source") or dict(status="PASS"))
    cleanup = Mock(side_effect=lambda *args: events.append("owners"))
    worker = Mock(side_effect=lambda *args: events.append("worker") or 0)
    query = SimpleNamespace(worker=worker, observe=Mock(return_value=dict(status="COMPLETE_READ_ONLY_OBSERVATION")),
        require_before_settlement=Mock(return_value=dict(status="READ_ONLY_QUERY_FAMILY_SETTLED")))
    def load(path, name, expected):
        if path == control.CONTROL / control.LOADED_DRIVER_PATH and expected == control.LOADED_DRIVER_BLOB:
            return SimpleNamespace(require_before_settlement=Mock(return_value=dict(
                status="NOT_STARTED", endpoint_cleanup_authority="UNCHANGED")))
        if path != control.CONTROL / control.PNP_PATH or expected != control.PNP_BLOB:
            raise AssertionError("The controller selected a different diagnostic.")
        events.append("load")
        return query
    def context(args):
        return product, helpers, evidence, driver, native_control, object(), deepcopy(identity)
    environment = dict(os.environ, CURRENT_PRODUCT_ROOT=str(product), CURRENT_PRODUCT_HELPERS=str(helpers),
        PROCESS_NATIVE_EVIDENCE=str(evidence), CONTROL_COMMIT=base.CONTROL,
        GITHUB_RUN_ID="42", GITHUB_RUN_ATTEMPT="1")
    with patch.object(control.os, "environ", environment), patch.object(control, "context", side_effect=context), \
            patch.object(control, "source_gate", current_gate), \
            patch.object(control, "cleanup_admission", cleanup), \
            patch.object(control, "load_file", side_effect=load), \
            patch.object(control, "emit"), patch.object(control, "emit_original"):
        yield SimpleNamespace(events=events, driver=driver, native=native_control, query=query,
                              current_gate=current_gate, cleanup=cleanup, identity=identity)


class ControllerDiagnosticWiringContracts(unittest.TestCase):
    def test_fixed_worker_entry_requires_both_complete_source_gates_and_owners_before_native_boundary(self):
        with TemporaryDirectory() as tmp, controller_context(Path(tmp)) as fixture:
            self.assertEqual(control.main(["--devnode-worker", observer.BEFORE]), 0)
            self.assertEqual(fixture.events,
                             ["helper-source", "current-source", "owners", "load", "worker"] + ["identity"] * 3)
            self.assertEqual(fixture.query.worker.call_args.args[0], observer.BEFORE)
            self.assertIs(fixture.query.worker.call_args.args[-1], control)

    def test_invalid_worker_arguments_and_failed_source_gate_never_enter_observer(self):
        for argv in (["--devnode-worker"], ["--devnode-worker", observer.BEFORE, "--target=other"],
                     ["--devnode-worker", "foreign-mode"]):
            with self.subTest(argv=argv), TemporaryDirectory() as tmp, controller_context(Path(tmp)) as fixture:
                with self.assertRaises(ValueError):
                    control.main(argv)
                fixture.query.worker.assert_not_called()
                self.assertEqual(fixture.events, [])
        with TemporaryDirectory() as tmp, controller_context(Path(tmp)) as fixture:
            fixture.current_gate.side_effect = ValueError("finite source gate refusal")
            with self.assertRaisesRegex(ValueError, "finite source gate refusal"):
                control.main(["--devnode-worker", observer.BEFORE])
            fixture.query.worker.assert_not_called()
            fixture.cleanup.assert_not_called()
            self.assertEqual(fixture.events[-3:], ["identity"] * 3)

    def test_worker_failure_survives_secondary_final_checkout_identity_failure(self):
        with TemporaryDirectory() as tmp, controller_context(Path(tmp)) as fixture:
            fixture.query.worker.side_effect = ValueError("finite first worker refusal")
            fixture.driver.identity = Mock(side_effect=OSError("finite secondary checkout failure"))
            with self.assertRaisesRegex(ValueError, "finite first worker refusal") as caught:
                control.main(["--devnode-worker", observer.BEFORE])
            self.assertTrue(any("finite secondary checkout failure" in item
                                for item in getattr(caught.exception, "__notes__", ())))

    def test_each_phase_invokes_complete_gates_and_retains_query_failure_without_touching_cleanup(self):
        for phase in observer.MODES:
            with self.subTest(phase=phase), TemporaryDirectory() as tmp, controller_context(Path(tmp)) as fixture:
                fixture.query.observe.return_value = dict(
                    status="INCOMPLETE_READ_ONLY_OBSERVATION", error="finite original query failure")
                argv = ["--phase", phase, "--product", str(wiring.PRODUCT), "--helpers", str(wiring.HELPERS),
                        "--evidence", tmp, "--control-commit", base.CONTROL]
                self.assertEqual(control.main(argv), 0)
                self.assertEqual(fixture.events[:4], ["owners", "helper-source", "current-source", "load"])
                fixture.query.observe.assert_called_once()
                value = read_json(Path(tmp) / (phase + ".json"))
                self.assertEqual(value["status"], "INCOMPLETE_READ_ONLY_OBSERVATION")
                self.assertEqual(value["devnode_observation"]["error"], "finite original query failure")
                self.assertEqual(value["identity_before"], value["identity_after"])

    def test_ordinary_cleanup_gate_requires_old_and_new_query_families_and_preserves_refusal(self):
        for failure in (False, True):
            with self.subTest(failure=failure), TemporaryDirectory() as tmp, controller_context(Path(tmp)) as fixture:
                def old_gate(*args):
                    fixture.events.append("original-query-owner")
                    args[-1]["readonly_family_settlement"] = dict(status="READ_ONLY_QUERY_FAMILY_SETTLED")
                if failure:
                    fixture.query.require_before_settlement.side_effect = ValueError("finite unsettled devnode family")
                with patch.object(control, "readonly_admission", side_effect=old_gate):
                    argv = ["--phase", "cleanup-readonly-admission", "--product", str(wiring.PRODUCT),
                            "--helpers", str(wiring.HELPERS), "--evidence", tmp,
                            "--control-commit", base.CONTROL]
                    if failure:
                        with self.assertRaisesRegex(ValueError, "finite unsettled devnode family"):
                            control.main(argv)
                    else:
                        self.assertEqual(control.main(argv), 0)
                fixture.query.require_before_settlement.assert_called_once()
                self.assertEqual(fixture.events[:2], ["original-query-owner", "load"])
                value = read_json(Path(tmp) / "cleanup-readonly-admission.json")
                self.assertEqual(value["status"], "FAIL" if failure else "PASS")
                if failure:
                    self.assertNotIn("devnode_family_settlement", value)
                    self.assertIn("finite unsettled devnode family", value["error"])
                else:
                    self.assertEqual(value["devnode_family_settlement"]["status"],
                                     "READ_ONLY_QUERY_FAMILY_SETTLED")



def differently_cased_dll(transform):
    dll = Dll()
    # Native return buffers differ; the original lookup operands stay exact.
    dll.ids = {node: transform(value) for node, value in dll.ids.items()}
    return dll


class CaseInsensitiveDeviceIdentityContracts(unittest.TestCase):
    def test_actual_cm_returned_case_variants_preserve_raw_identity_and_complete_baseline(self):
        raw_relations = relations(device=DEVICE.lower()).replace(
            b"HTREE\\ROOT\\0", b"htree\\root\\0")
        self.assertEqual(observer.relation_targets(raw_relations, DEVICE, OEM), TARGETS)
        for transform in (str.upper, str.lower, str.swapcase):
            with self.subTest(transform=transform.__name__):
                value, dll, api = native(dll=differently_cased_dll(transform))
                self.assertEqual(value["status"], "BASELINE_OBSERVED")
                self.assertEqual(value["targets"], TARGETS)
                self.assertEqual([row["device_id"] for row in value["lookups"]], TARGETS)
                self.assertEqual([row["identity"]["device_id"] for row in value["lookups"]],
                                 [transform(target) for target in TARGETS])
                self.assertEqual([row["identity"]["device_id"]
                                  for row in value["enumeration"]["children"]],
                                 [transform(target) for target in CHILDREN])
                self.assertEqual([row["operands"]["device_id"] for row in api.calls
                                  if row["function"] == "CM_Locate_DevNodeW"], TARGETS)
                self.assertEqual(len(api.calls), 22)
                decoded = json.loads(observer.packed(value))
                self.assertEqual(decoded, value)
                observer.require_native(decoded, observer.BEFORE, TARGETS, b"exact request",
                                        baseline=True)

    def test_actual_post_refusal_case_variants_preserve_parent_scope_and_forbid_enumeration(self):
        dll = differently_cased_dll(str.swapcase)
        dll.parents[201] = (0, 999)
        value, _, api = native(observer.AFTER, dll)
        self.assertEqual(value["status"], "READ_ONLY_RESULTS_RETAINED")
        self.assertEqual([row["flags"] for row in value["lookups"]], [0, 1] * len(TARGETS))
        self.assertEqual([row["identity"]["device_id"] for row in value["lookups"]],
                         [target.swapcase() for target in TARGETS for _ in (0, 1)])
        self.assertIs(value["lookups"][2]["parent"]["is_original_root"], False)
        self.assertIs(value["lookups"][3]["parent"]["identity_followed"], False)
        self.assertFalse(any(row["operands"].get("devinst") == 999 for row in api.calls))
        self.assertFalse(any(row["function"] in ("CM_Get_Child", "CM_Get_Sibling")
                             for row in api.calls))
        self.assertIsNone(value["enumeration"])
        baseline, _, _ = native(observer.BEFORE, dll)
        self.assertEqual(baseline["status"], "UNOBSERVED")
        with self.assertRaises(ValueError):
            observer.require_native(baseline, observer.BEFORE, TARGETS, b"exact request",
                                    baseline=True)

    def test_non_case_native_identity_changes_and_non_ascii_never_reach_status_or_parent(self):
        foreign = CHILDREN[0].replace("9644f25e", "8644f25e")
        for identity in (foreign.upper(), CHILDREN[0] + " ", " " + CHILDREN[0],
                         CHILDREN[0] + "-suffix", CHILDREN[0].replace("\\", "/"),
                         CHILDREN[0].replace("SWD", "\u017fWD")):
            with self.subTest(identity=identity):
                dll = Dll()
                dll.ids[201] = identity
                value, _, api = native(dll=dll)
                self.assertEqual(value["status"], "UNOBSERVED")
                self.assertEqual(value["targets"], TARGETS)
                self.assertIsNone(value["lookups"][-1]["status"])
                self.assertIsNone(value["lookups"][-1]["parent"])
                self.assertEqual(api.calls[-1]["function"], "CM_Get_Device_IDW")
                touches = [row["function"] for row in api.calls
                           if row["operands"].get("devinst") == 201]
                self.assertEqual(touches, ["CM_Get_Device_IDW"])
                with self.assertRaises(ValueError):
                    observer.require_native(value, observer.BEFORE, TARGETS, b"exact request",
                                            baseline=True)

    def test_case_equivalent_original_or_enumerated_duplicates_and_changed_handles_are_refused(self):
        with self.assertRaises(ValueError):
            observer.relation_targets(relations(CHILDREN + [CHILDREN[0].upper()]), DEVICE, OEM)
        dll = differently_cased_dll(str.upper)
        dll.siblings[203], dll.ids[999] = (0, 999), CHILDREN[0].lower()
        value, _, api = native(dll=dll)
        self.assertEqual(value["status"], "UNOBSERVED")
        self.assertFalse(value["enumeration"]["completed"])
        self.assertEqual([row["function"] for row in api.calls
                          if row["operands"].get("devinst") == 999], ["CM_Get_Device_IDW"])
        original, _, _ = native(dll=differently_cased_dll(str.upper))
        for kind in ("duplicate", "different_admitted_handle"):
            with self.subTest(kind=kind):
                changed = deepcopy(original)
                children = changed["enumeration"]["children"]
                tail = changed["lookups"][-1]["calls_end"]
                if kind == "duplicate":
                    children[1]["identity"]["device_id"] = children[0]["identity"]["device_id"].lower()
                    children[1]["devinst"] = children[0]["devinst"]
                    positions, node = (tail + 3, tail + 4), children[0]["devinst"]
                else:
                    children[0]["devinst"] = children[1]["devinst"]
                    positions, node = (tail + 1, tail + 2), children[1]["devinst"]
                # Keep the trace internally consistent, so exact ID/handle and
                # duplicate checks must reject the altered enumeration.
                for position in positions:
                    changed["api_calls"][position]["operands"]["devinst"] = node
                with self.assertRaises(ValueError):
                    observer.require_native(changed, observer.BEFORE, TARGETS, b"exact request",
                                            baseline=True)

    def test_complete_case_variant_consumer_keeps_exact_request_and_non_case_identity_guards(self):
        original, _, _ = native(dll=differently_cased_dll(str.upper))
        mutations = [
            lambda v: v["targets"].__setitem__(1, CHILDREN[0].upper()),
            lambda v: v["lookups"][1].update(device_id=CHILDREN[0].upper()),
            lambda v: v["api_calls"][3]["operands"].update(device_id=CHILDREN[0].upper()),
            lambda v: v["lookups"][1]["identity"].update(return_code=False),
            lambda v: v["enumeration"]["children"][0]["identity"].update(return_code=False),
            lambda v: v["lookups"][1]["parent"].update(devinst=999, is_original_root=False),
        ]
        for mutation in mutations:
            changed = deepcopy(original)
            mutation(changed)
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                observer.require_native(changed, observer.BEFORE, TARGETS, b"exact request",
                                        baseline=True)
        for identity in (None, True, 1, "", "x" * observer.MAX_ID, CHILDREN[0] + "\0",
                         CHILDREN[0].replace("SWD", "\u017fWD"), CHILDREN[0] + " ",
                         CHILDREN[0].replace("9644f25e", "8644f25e").upper()):
            with self.subTest(identity=identity):
                changed = deepcopy(original)
                changed["lookups"][1]["identity"]["device_id"] = identity
                with self.assertRaises(ValueError):
                    observer.require_native(changed, observer.BEFORE, TARGETS, b"exact request",
                                            baseline=True)

    def test_real_owned_case_variant_baseline_and_after_readmission_preserve_originals_and_cleanup_failure(self):
        with TemporaryDirectory() as tmp, admitted_context():
            evidence, driver = admitted_fixture(Path(tmp))
            before, settled = complete_baseline(
                evidence, driver, dll=differently_cased_dll(str.upper))
            root = evidence / "readonly-endpoint"
            original_before = (root / (observer.BEFORE + ".stdout.bin")).read_bytes()
            raw_before = json.loads(original_before)
            self.assertEqual(raw_before["lookups"][1]["identity"]["device_id"], CHILDREN[0].upper())
            self.assertEqual(raw_before["targets"], TARGETS)
            context = observer.admit(*arguments(evidence, driver, observer.AFTER))
            self.assertEqual(context["targets"], TARGETS)
            self.assertEqual(context["spec"]["binding"]["original_baseline"],
                             observer.digest(original_before))
            self.assertEqual(context["spec"]["binding"]["baseline_family_settlement"], settled)
            after = run_observation(evidence, driver, phase=observer.AFTER,
                                    dll=differently_cased_dll(str.lower))
            self.assertEqual(before["status"], "COMPLETE_READ_ONLY_OBSERVATION")
            self.assertEqual(after["status"], "COMPLETE_READ_ONLY_OBSERVATION")
            self.assertEqual(after["family_settlement"], "SETTLED")
            self.assertEqual(after["exit_code"], 0)
            self.assertEqual(after["settled_exit_code"], 0)
            self.assertTrue(after["original_receipts_rechecked"])
            self.assertEqual(after["original_cleanup_status"], "FAIL")
            self.assertFalse(after["original_cleanup_result_replaced"])
            self.assertEqual((root / (observer.BEFORE + ".stdout.bin")).read_bytes(), original_before)
            self.assertEqual((evidence / "nvda-audio.json").read_bytes(), driver.fixture_failed_audio)
            raw_after = (root / (observer.AFTER + ".stdout.bin")).read_bytes()
            after_native = json.loads(raw_after)
            self.assertEqual(after_native["lookups"][2]["identity"]["device_id"], CHILDREN[0].lower())
            self.assertEqual(after_native["targets"], TARGETS)
            self.assertIsNone(after_native["enumeration"])
            self.assertEqual(after["stdout_original"],
                             dict(path=observer.AFTER + ".stdout.bin", **observer.digest(raw_after)))
            observer.require_native(after_native, observer.AFTER, TARGETS,
                (root / (observer.AFTER + ".request.json")).read_bytes())


if __name__ == "__main__":
    unittest.main()
