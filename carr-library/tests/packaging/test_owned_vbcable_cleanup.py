"""Whole receiver contracts over real source loaders, files and finite children.

SCM/CM work uses the already-reviewed core's real ctypes buffer callbacks.
No service, driver, PnP command or registry operation is executed.
Windows uses the existing owned-process APIs and a read-only current-process image
query. SCM/CM callbacks stay inert; source loading, raw admission and owners stay real.
"""
from contextlib import ExitStack, contextmanager
from copy import deepcopy
from hashlib import sha256
import base64
import ctypes as C
import importlib.util
import io
import json
import os
from pathlib import Path, PureWindowsPath
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
loaded = sys.modules["_current_product_nvda_source_4"]
abi = sys.modules["_current_product_nvda_source_5"]
core = abi.core
base, prior, wiring = loaded.base, loaded.prior, loaded.wiring
control, support, diagnostic = loaded.control, loaded.support, loaded.diagnostic
SPEC = importlib.util.spec_from_file_location("_owned_vbcable_receiver_contract",
    ROOT / "scripts/qualify_owned_vbcable_cleanup.py")
receiver = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = receiver
SPEC.loader.exec_module(receiver)
REAL_EXECUTE = receiver.execute_owned


def api_result(phase="baseline", *, target=abi.TARGET, baseline=None, started=100000, change=None):
    fixture = abi.ApiFixture(phase)
    fixture.clock.value = started
    fixture.deadline_value = fixture.clock.deadline(phase)
    fixture.consumer_values = [target["device_id"]] if phase == "baseline" else []
    fixture.config_override["binary"] = target["service_image_raw"]
    if change is not None:
        change(fixture)
    result = fixture.run(baseline=baseline, target=target)
    return result, fixture


class RealClock:
    frequency = 1_000_000_000
    def ticks(self):
        return time.monotonic_ns()


class FiniteWindow:
    """Ordinary-child test window; production always uses its inherited QPC."""
    def __init__(self, seconds=5):
        self.clock = RealClock()
        start = self.clock.ticks()
        self.value = dict(started_ticks=start, deadline_ticks=start + int(seconds * self.clock.frequency))
    def check(self):
        tick = self.clock.ticks()
        if tick >= self.value["deadline_ticks"]:
            raise ValueError("finite original child deadline")
        return tick
    def observe(self):
        tick = self.clock.ticks()
        return dict(ticks=tick, within_deadline=tick < self.value["deadline_ticks"])


def run_child(root, code, *, window=None, record=None, cap=receiver.MAX_STREAM):
    command = [str(Path(sys.executable).resolve(strict=True)), "-I", "-B", "-c", code]
    record = {} if record is None else record
    streams, first = receiver.execute_owned(command, root / "child-work", wiring.family,
        diagnostic, record, FiniteWindow() if window is None else window, stream_cap=cap)
    return record, streams, first


def source_kwargs(evidence, driver):
    return (evidence, wiring.PRODUCT, wiring.HELPERS, base.CONTROL, driver, support, control)


def admission(stage, evidence, driver):
    return receiver.admit(stage, *source_kwargs(evidence, driver))


@contextmanager
def admitted_caller_fault(stage, method, make_fault):
    """Inject only after the real exclusive admission returns its actual caller."""
    real_admit, contexts = receiver.admit, []
    with ExitStack() as patches:
        def admit(actual_stage, *args, **kwargs):
            context = real_admit(actual_stage, *args, **kwargs)
            if actual_stage == stage:
                caller = context["caller"]
                if caller is wiring.caller:
                    raise AssertionError("The real admission must return its freshly owned caller.")
                fault = make_fault(context, getattr(caller, method))
                patches.enter_context(patch.object(caller, method, side_effect=fault))
                contexts.append(context)
            return context
        with patch.object(receiver, "admit", side_effect=admit):
            yield contexts


def phase_wrapper(evidence, phase, result, field="owned_service_observation"):
    original = prior.read_json(evidence / "cleanup-readonly-admission.json")
    return base.write(evidence / (phase + ".json"), dict(original, phase=phase,
        status=result["status"], **{field: result}))


def rewrite_query(evidence, driver, audio, prepared):
    prepared_raw = base.write(evidence / "nvda-runtime.json", prepared)
    audio_raw = base.write(evidence / "nvda-audio.json", audio)
    report_raw = (evidence / "native/report.json").read_bytes()
    value, settled, request, streams = base.query_record("device-relations", audio, prepared,
        report_raw, prepared_raw, audio_raw, driver, wiring.family)
    prefix = evidence / "readonly-endpoint/device-relations"
    for suffix, raw in ((".audio.json", audio_raw), (".request.json", request), (".json", receiver.packed(value))):
        base.write(Path(str(prefix) + suffix), raw)
    for name, raw in streams.items():
        base.write(Path(str(prefix) + "." + name + ".bin"), raw)
    prior.replace_query_stream(evidence, "device-relations", "stdout", prior.relations())
    value = prior.read_json(evidence / "cleanup-readonly-admission.json")
    value["readonly_family_settlement"] = settled
    base.write(evidence / "cleanup-readonly-admission.json", value)
    return audio_raw


def fixture_cable():
    actual = wiring.reader_helper.vbcable_support()
    if os.name == "nt":
        return actual
    def process_result(value, log, source_commit):
        # The POSIX fixture has real POSIX temporary files. Project only their
        # Windows wire path spelling into a fixed C: drive for the unchanged
        # Windows-path parser; its bytes/fields/targets stay real and unchanged.
        def project(path):
            parsed = PureWindowsPath(path)
            if parsed.drive or not parsed.root:
                raise AssertionError("Only the finite POSIX fixture root is projected.")
            return "C:" + str(parsed)
        changed = deepcopy(value)
        for entry in (changed["stdout"], changed["stderr"],
                      changed["owner"]["request"], changed["owner"]["receipt"]):
            entry["path"] = project(entry["path"])
        return actual.process_result(changed, PureWindowsPath(project(str(log))), source_commit)
    return SimpleNamespace(process_result=process_result)


@contextmanager
def service_fixture(root):
    root = Path(root).resolve(strict=True)
    work = root / "native-work"
    work.mkdir()
    program = root / "ProgramFiles"
    pwsh = program / "PowerShell/7/pwsh.exe"
    pwsh.parent.mkdir(parents=True)
    pwsh.write_bytes(b"ordinary retained PowerShell identity fixture\n")
    original_fixture = base.admitted_fixture
    def complete_initial(selected):
        evidence, driver = original_fixture(selected)
        before = prior.read_json(evidence / "readonly-endpoint/device-relations.audio.json")
        before["work_directory"] = str(work)
        before["ownership"].update(service_type=1, service_start=3, service_error_control=1,
            driver_key=r"{4d36e96c-e325-11ce-bfc1-08002be10318}\0000")
        prepared = prior.read_json(evidence / "nvda-runtime.json")
        prepared["audio_endpoint"] = deepcopy(before)
        rewrite_query(evidence, driver, before, prepared)
        # The old fixture also retains a failed historical branch. It is never
        # used as this successor's cleanup authority.
        failed = deepcopy(before)
        failed.update(cleanup="FAIL", cleanup_error="Original inert ordinary cleanup refusal.")
        for name in ("device_removal", "package_removal"):
            failed[name] = dict(exit_code=0, owner=dict(owned_family_cleanup="SETTLED",
                source_commit=driver.HELPERS["commit"]))
        base.write(evidence / "nvda-audio.json", failed)
        return evidence, driver
    with loaded.admitted_context(), patch.object(base, "admitted_fixture", side_effect=complete_initial):
        evidence, driver = loaded.admitted_fixture(root)
        environment = dict(os.environ, RUNNER_TEMP=str(root), PROCESS_NATIVE_WORK=str(work),
            PROCESS_NATIVE_EVIDENCE=str(evidence), ProgramFiles=str(program),
            CURRENT_CLEANUP_QPC_STARTED="99000", CURRENT_CLEANUP_QPC_FREQUENCY="1000",
            CURRENT_PRODUCT_ROOT=str(wiring.PRODUCT), CURRENT_PRODUCT_HELPERS=str(wiring.HELPERS),
            CONTROL_COMMIT=base.CONTROL)
        with patch.object(receiver.os, "environ", environment), loaded.production_admission_loaders(driver) as created:
            before = loaded.run_observation(evidence, driver)
            if before["status"] != "COMPLETE_READ_ONLY_OBSERVATION":
                raise AssertionError(before)
            settled = loaded.observer.require_before_settlement(*loaded.arguments(evidence, driver)[1:])
            value = prior.read_json(evidence / "cleanup-readonly-admission.json")
            value["loaded_driver_family_settlement"] = settled
            base.write(evidence / "cleanup-readonly-admission.json", value)
            phase_wrapper(evidence, loaded.observer.BEFORE, before, "loaded_driver_observation")
            for name in ("source163/qualification.json", "source163/unittest-original.log",
                         "product-source/qualification.json", "product-source/unittest-original.log"):
                base.write(evidence / name, b"complete inert completed-source original\n")
            driver.reader.vbcable_support = fixture_cable
            yield SimpleNamespace(root=root, evidence=evidence, work=work, driver=driver,
                powershell=pwsh, created=created, clock=abi.Clock())


def create_outer_request(scene):
    context = admission("cleanup", scene.evidence, scene.driver)
    directory = scene.evidence / "owned-service"
    directory.mkdir()
    wiring.caller.write_new(directory / "cleanup.audio.json", context["initial_audio_raw"])
    wiring.caller.write_new(directory / "cleanup.request.json", receiver.packed(context["outer_spec"], receiver.MAX_REQUEST))
    return context


def finite_operation(scene, phase="baseline", *, change=None, exit_code=0, stderr=b"", mutate=None):
    """Real direct worker retains its own PID and actual logical/base venv state."""
    real_execute = REAL_EXECUTE
    invoked = []
    def execute(command, work, family, diagnostics, record, deadline, **kwargs):
        physical = sys._base_executable if os.name == "nt" else sys.executable
        expected = [str(Path(physical).resolve(strict=True)), "-I", "-B", "-X", "utf8",
            str(control.CONTROL / "carr-library/scripts/qualify_current_product_nvda.py"),
            "--owned-service-worker", phase]
        request_path = scene.evidence / "owned-service" / (phase + ".request.json")
        request_raw = request_path.read_bytes()
        request = json.loads(request_raw)
        if command != expected or family is not wiring.family or kwargs.get("worker_entry") != request["runtime_entry"]:
            raise AssertionError("The selected physical worker, logical entry or family changed.")
        invoked.append(tuple(command))
        target = request["binding"]["target"]
        baseline = None if phase == "baseline" else prior.read_json(
            scene.evidence / "owned-service/baseline.json")["native_result"]
        native, fixture = api_result(phase, target=target, baseline=baseline,
            started=request["deadline"]["started_ticks"], change=change)
        claim_path = scene.evidence / "owned-service" / (phase + ".claim.json")
        raw = receiver.packed(dict(native=native, stderr=base64.b64encode(stderr).decode("ascii"),
            exit=exit_code, request_path=str(request_path), claim_path=str(claim_path)))
        payload = scene.evidence / ("finite-service-" + phase + ".json")
        payload.write_bytes(raw)
        code = (
            "import base64,hashlib,json,os,pathlib,sys,types;"
            "p=json.loads(pathlib.Path(sys.argv[1]).read_bytes());"
            "rp=pathlib.Path(p['request_path']);cp=pathlib.Path(p['claim_path']);"
            "rr=rp.read_bytes();r=json.loads(rr);"
            "d=lambda b:dict(bytes=len(b),sha256=hashlib.sha256(b).hexdigest());"
            "s=r['sources']['service_receiver'];sp=pathlib.Path(s['path']);"
            "assert 0<sp.stat().st_size<=512*1024;"
            "sr=sp.read_bytes();assert d(sr)=={k:s[k] for k in ('bytes','sha256')};"
            "m=types.ModuleType('_finite_service_runtime');m.__file__=str(sp);"
            "assert m.__name__ not in sys.modules;sys.modules[m.__name__]=m;"
            "exec(compile(sr,str(sp),'exec',dont_inherit=True),m.__dict__);"
            "c=dict(schema='resonance-owned-vbcable-service-claim/1',phase=r['phase'],"
            "request=d(rr),pid=os.getpid(),deadline=r['deadline'],"
            "qpc_ticks=r['deadline']['started_ticks'],native_calls_started=False);"
            "cr=(json.dumps(c,separators=(',',':'))+'\\n').encode('ascii');"
            "f=cp.open('xb');f.write(cr);f.close();"
            "image=m.current_process_image({'windows':os.environ['SystemRoot']}) if os.name=='nt' else None;"
            "o=dict(schema='resonance-owned-vbcable-service-output/2',phase=r['phase'],request=d(rr),"
            "claim=d(cr),native_result=p['native'],error=p['native']['error'],"
            "secondary_notes=p['native']['secondary_notes'],runtime=m.runtime_snapshot(),runtime_image=image);"
            "sys.stdout.buffer.write((json.dumps(o,separators=(',',':'))+'\\n').encode('ascii'));"
            "sys.stderr.buffer.write(base64.b64decode(p['stderr']));"
            "raise SystemExit(p['exit'])")
        child = [str(Path(physical).resolve(strict=True)), "-I", "-B", "-X", "utf8", "-c", code, str(payload)]
        output, first = real_execute(child, work, family, diagnostics, record, deadline, **kwargs)
        if mutate is not None:
            mutate()
        return output, first
    with patch.object(receiver, "system_clock", return_value=scene.clock), \
            patch.object(receiver, "execute_owned", side_effect=execute):
        result = receiver.operation(phase, *source_kwargs(scene.evidence, scene.driver))
    if len(invoked) != 1:
        raise AssertionError("Exactly one finite service child must execute.")
    return result


def ordinary_files(scene, audio):
    driver, work = scene.driver, scene.work
    sources = []
    for relative, pin in receiver.PROCESS_SOURCE_PINS:
        raw = driver.source_bytes(wiring.HELPERS / "carr-library" / relative)
        if driver.blob(raw) != pin:
            raise AssertionError("The real original bridge source changed.")
        sources.append(dict(path=relative, **receiver.digest(raw)))
    bridge = driver.source_bytes(wiring.HELPERS / receiver.BRIDGE_PATH)
    for name, leaf, arguments in (
        ("device_removal", "vbcable-remove-device.log", ["/remove-device", audio["ownership"]["device_id"]]),
        ("package_removal", "vbcable-delete-package.log", ["/delete-driver", audio["ownership"]["package"]["published_inf"]])):
        # Keep Windows wire spellings even on the inert POSIX fixture host.
        log = PureWindowsPath(str(work)) / leaf
        request = dict(schema=1, source_commit=driver.HELPERS["commit"],
            executable=str(PureWindowsPath(r"C:\Windows") / "System32/pnputil.exe"),
            arguments=arguments, work_directory=str(log.parent), log_path=str(log), timeout=30)
        raw_request = receiver.packed(request)
        stdout, stderr = b"finite original successful pnputil fixture\r\n", b""
        metadata = lambda suffix, raw: dict(path=str(PureWindowsPath(str(log) + suffix)), **receiver.digest(raw))
        response = dict(schema=1, kind="carr-owned-prerequisite-command", status="COMPLETE",
            source_commit=driver.HELPERS["commit"], request_sha256=sha256(raw_request).hexdigest(),
            script_sha256=sha256(bridge).hexdigest(), owned_family_cleanup="SETTLED", exit_code=0,
            source_files=sources, stdout=metadata("", stdout), stderr=metadata(".stderr", stderr))
        raw_response = receiver.packed(response)
        value = dict(exit_code=0, stdout=metadata("", stdout), stderr=metadata(".stderr", stderr),
            owner=dict(owned_family_cleanup="SETTLED", source_commit=driver.HELPERS["commit"],
                source_files=sources, script_sha256=sha256(bridge).hexdigest(),
                request=metadata(".request.json", raw_request), receipt=metadata(".process.json", raw_response)))
        for suffix, raw in (("", stdout), (".stderr", stderr), (".request.json", raw_request), (".process.json", raw_response)):
            (work / (leaf + suffix)).write_bytes(raw)
        audio[name] = value
    return audio


def after_package(scene, baseline):
    phase = phase_wrapper(scene.evidence, receiver.PHASE_NAMES["baseline"], baseline)
    audio = prior.read_json(scene.evidence / "nvda-audio.json")
    audio["service_baseline"] = dict(phase_receipt=dict(
        path=str(scene.evidence / (receiver.PHASE_NAMES["baseline"] + ".json")), **receiver.digest(phase)),
        status="COMPLETE_BASELINE", ordinary_cleanup_admission=receiver.ALLOW_ORDINARY,
        worker_receipt=baseline["worker_receipt"])
    ordinary_files(scene, audio)
    scene.clock.value = 101000
    deadline = scene.clock.deadline("finalize")
    audio["service_finalization_deadline"] = deadline
    base.write(scene.evidence / "nvda-audio.json", audio)
    handoff = dict(schema="resonance-owned-vbcable-service-handoff/1", phase="finalize", control=base.CONTROL,
        helper_commit=scene.driver.HELPERS["commit"], run_id="42", run_attempt="1",
        work_directory=str(scene.work), deadline=deadline,
        package_removal_receipt=audio["package_removal"]["owner"]["receipt"],
        baseline_phase=audio["service_baseline"]["phase_receipt"])
    base.write(scene.evidence / "owned-service/finalize.handoff.json", handoff)
    return audio


def successful_audio(scene, finalized, *, absent_disposition=False):
    phase = phase_wrapper(scene.evidence, receiver.PHASE_NAMES["finalize"], finalized)
    audio = prior.read_json(scene.evidence / "nvda-audio.json")
    audio["service_finalization"] = dict(phase_receipt=dict(
        path=str(scene.evidence / (receiver.PHASE_NAMES["finalize"] + ".json")), **receiver.digest(phase)),
        status="READY_FOR_ORIGINAL_ABSENCE_GATE", worker_receipt=finalized["worker_receipt"],
        disposition=finalized["native_result"]["disposition"], delete_calls=finalized["native_result"]["delete_calls"])
    deadline = audio["service_finalization_deadline"]
    rows = [dict(elapsed_seconds=.1, service_key_present=True, software_key_present=False, qpc_ticks=101100),
            dict(elapsed_seconds=.2, service_key_present=False, software_key_present=False, qpc_ticks=101200)]
    audio["cleanup_registry_settlement"] = dict(schema=1, status="OBSERVED_ABSENCE", maximum_seconds=15,
        maximum_observations=64, elapsed_seconds=.2, observations=rows, deadline=deadline,
        additional_removal="SEPARATELY_RECORDED_EXACT_SERVICE_FINALIZATION",
        scope="EXACT_PREVIOUSLY_OWNED_SERVICE_AND_SOFTWARE_KEYS")
    audio["cleanup_final_absence"] = dict(published_inf=audio["ownership"]["package"]["published_inf"],
        matching_packages=0, service_key_present=False, software_key_present=False,
        qpc_ticks=101300, frequency=1000)
    audio["cleanup"] = "PASS"
    base.write(scene.evidence / "nvda-audio.json", audio)
    return audio


def completed_fixture(scene):
    create_outer_request(scene)
    baseline = finite_operation(scene)
    if baseline["status"] != "COMPLETE_BASELINE":
        raise AssertionError(baseline)
    after_package(scene, baseline)
    finalized = finite_operation(scene, "finalize")
    if finalized["status"] != "READY_FOR_ORIGINAL_ABSENCE_GATE":
        raise AssertionError(finalized)
    successful_audio(scene, finalized)
    return admission("readmission", scene.evidence, scene.driver), baseline, finalized


def operation_original(scene, phase):
    directory = scene.evidence / "owned-service"
    request_raw = (directory / (phase + ".request.json")).read_bytes()
    record = prior.read_json(directory / (phase + ".json"))
    streams = {name: (directory / (phase + "." + name + ".bin")).read_bytes()
               for name in ("stdout", "stderr")}
    claim_raw = base64.b64decode(record["worker_claim_base64"], validate=True)
    return record, request_raw, json.loads(request_raw), streams, claim_raw


def change_output(record, streams, output):
    raw = receiver.packed(output, receiver.MAX_STREAM)
    streams["stdout"] = raw
    record["native_result"] = deepcopy(output["native_result"])
    record["stdout"] = dict(observed_total_bytes=len(raw), retained_bytes=len(raw), **receiver.digest(raw), complete=True)
    record["stdout_original"] = dict(path=record["phase"] + ".stdout.bin", **receiver.digest(raw))


def outer_simulation(scene, *, expire_final_read=False, fail_baseline=False, exit_code=0):
    calls, final_read = [], []
    original_read = support.original
    def read(path, maximum, *, allow_empty=False):
        raw = original_read(path, maximum, allow_empty=allow_empty)
        if Path(path) == scene.powershell and final_read:
            if expire_final_read:
                scene.clock.value = 116000
        return raw
    def execute(command, work, family, diagnostics, record, window, **kwargs):
        if command != [str(scene.powershell), "-NoProfile", "-NonInteractive", "-File",
                       str(control.CONTROL / receiver.CLEANUP_PATH)]:
            raise AssertionError("The single fixed outer cleanup command changed.")
        calls.append(tuple(command))
        def failed(fixture):
            fixture.dependent_count = 1
        baseline = finite_operation(scene, change=failed if fail_baseline else None,
            exit_code=7 if fail_baseline else 0)
        phase_wrapper(scene.evidence, receiver.PHASE_NAMES["baseline"], baseline)
        code = exit_code
        if fail_baseline:
            audio = prior.read_json(scene.evidence / "nvda-audio.json")
            audio.update(cleanup="FAIL", cleanup_error=baseline["error"])
            base.write(scene.evidence / "nvda-audio.json", audio)
            code = 7
        else:
            after_package(scene, baseline)
            finalized = finite_operation(scene, "finalize")
            if finalized["status"] != "READY_FOR_ORIGINAL_ABSENCE_GATE":
                raise AssertionError(finalized)
            successful_audio(scene, finalized)
            scene.clock.value = 101400
        ordinary = [str(Path(sys.executable).resolve(strict=True)), "-I", "-B", "-c",
                    "import sys;sys.stdout.buffer.write(b'finite original cleanup output\\n');raise SystemExit(" + str(code) + ")"]
        streams, first = REAL_EXECUTE(ordinary, work, family, diagnostics, record, window, **kwargs)
        final_read.append(True)
        return streams, first
    with patch.object(receiver, "system_clock", return_value=scene.clock), \
            patch.object(receiver, "execute_owned", side_effect=execute), \
            patch.object(support, "original", side_effect=read):
        value = receiver.cleanup(*source_kwargs(scene.evidence, scene.driver))
    if len(calls) != 1:
        raise AssertionError("The cleanup parent must create exactly one fixed child.")
    return value


class ServiceRawReceiverContracts(unittest.TestCase):
    def test_real_ctypes_baseline_and_present_finalize_are_independently_decoded_from_raw_buffers(self):
        baseline, before = api_result()
        self.assertIs(receiver.require_complete_api(baseline, "baseline", abi.TARGET,
            before.deadline_value, core), baseline)
        final, after = api_result("finalize", baseline=baseline)
        self.assertIs(receiver.require_complete_api(final, "finalize", abi.TARGET,
            after.deadline_value, core, baseline=baseline), final)
        self.assertEqual([row["api"] for row in final["trace"]].count("DeleteService"), 1)
        self.assertEqual(final["cleanup_acceptance"], "NOT_ESTABLISHED")
        self.assertEqual(len(final["trace"]), 23)

    def test_absent_and_already_marked_actual_returns_remain_observations_only(self):
        baseline, _ = api_result()
        for absent in (False, True):
            with self.subTest(absent=absent):
                def change(fixture):
                    api = "OpenServiceW" if absent else "DeleteService"
                    fixture.returns[api], fixture.errors[api] = 0, 1060 if absent else 1072
                result, fixture = api_result("finalize", baseline=baseline, change=change)
                receiver.require_complete_api(result, "finalize", abi.TARGET,
                    fixture.deadline_value, core, baseline=baseline)
                self.assertEqual(result["delete_calls"], 0 if absent else 1)
                self.assertEqual(result["cleanup_acceptance"], "NOT_ESTABLISHED")
                self.assertEqual(result["opened_handles"], ["manager"] if absent else ["manager", "service"])

    def test_config_pointer_base_raw_content_and_all_decoded_fields_must_agree(self):
        original, fixture = api_result()
        index = next(i for i, row in enumerate(original["trace"]) if row["api"] == "QueryServiceConfigW")
        changes = [
            lambda row: row.update(buffer_address=row["buffer_address"] + 2),
            lambda row: row.update(buffer_base64=base64.b64encode(b"\0" * 8192).decode()),
            lambda row: row["configuration"].update(display_name="foreign display"),
            lambda row: row["configuration"].update(tag=True),
            lambda row: row.update(bytes_needed_valid=True),
        ]
        for change in changes:
            with self.subTest(change=change):
                value = deepcopy(original)
                change(value["trace"][index])
                with self.assertRaises(ValueError):
                    receiver.require_complete_api(value, "baseline", abi.TARGET, fixture.deadline_value, core)

    def test_cm_allocation_tail_case_equivalence_and_raw_list_cannot_be_relabelled(self):
        original, fixture = api_result(change=lambda f: setattr(f, "consumer_values", [abi.ROOT.lower()]))
        receiver.require_complete_api(original, "baseline", abi.TARGET, fixture.deadline_value, core)
        row = next(v for v in original["trace"] if v["api"] == "CM_Get_Device_ID_ListW")
        self.assertEqual(row["devices"], [abi.ROOT.lower()])
        self.assertEqual(original["consumers"], [abi.ROOT])
        changes = [
            lambda v: v.update(devices=[abi.ROOT]),
            lambda v: v.update(used_utf16_units=v["used_utf16_units"] + 1),
            lambda v: v.update(buffer_base64=base64.b64encode(b"\xff" * 2048).decode()),
            lambda v: v["operands"].update(flags=0x10000142),
        ]
        for change in changes:
            with self.subTest(change=change):
                value = deepcopy(original)
                selected = next(v for v in value["trace"] if v["api"] == "CM_Get_Device_ID_ListW")
                change(selected)
                with self.assertRaises(ValueError):
                    receiver.require_complete_api(value, "baseline", abi.TARGET, fixture.deadline_value, core)

    def test_expanded_rights_foreign_service_extra_api_and_false_error_validity_refuse(self):
        original, fixture = api_result()
        changes = [
            lambda v: v["trace"][0]["operands"].update(rights=0xF003F),
            lambda v: v["trace"][1]["operands"].update(service="AudioSrv"),
            lambda v: v["trace"][1]["operands"].update(rights=0x1000D),
            lambda v: v["trace"][2].update(last_error_valid=True),
            lambda v: v["trace"].append(deepcopy(v["trace"][-1])),
            lambda v: v["trace"][0].update(returned=True),
        ]
        for change in changes:
            with self.subTest(change=change):
                value = deepcopy(original)
                change(value)
                with self.assertRaises(ValueError):
                    receiver.require_complete_api(value, "baseline", abi.TARGET, fixture.deadline_value, core)

    def test_actual_failed_foreign_consumer_dependent_changed_config_or_unclosed_handle_never_admits(self):
        for change in (lambda f: setattr(f, "consumer_values", [r"ROOT\FOREIGN\0001"]),
                       lambda f: setattr(f, "dependent_count", 1),
                       lambda f: f.config_override.update(binary=r"\SystemRoot\System32\drivers\foreign.sys"),
                       lambda f: f.returns.update(CloseServiceHandle=0)):
            with self.subTest(change=change):
                result, fixture = api_result(change=change)
                self.assertEqual(result["status"], "FAIL")
                with self.assertRaises(ValueError):
                    receiver.require_complete_api(result, "baseline", abi.TARGET, fixture.deadline_value, core)
                self.assertEqual(result["delete_calls"], 0)

    def test_exact_no_node_results_complete_rechecks_and_same_handle_delete_are_required(self):
        baseline, _ = api_result()
        original, fixture = api_result("finalize", baseline=baseline)
        changes = [
            lambda v: v["trace"][2].update(returned=0),
            lambda v: v["trace"][2]["operands"].update(flags=2),
            lambda v: v["trace"][2]["operands"].update(device=r"ROOT\FOREIGN\0001"),
            lambda v: v["trace"][-3]["operands"].update(service_handle=abi.ApiFixture.manager),
            lambda v: v.update(consumers_recheck=[abi.ROOT]),
            lambda v: v.update(dependent_services_recheck=1),
            lambda v: v.update(delete_calls=True),
            lambda v: v.update(positively_closed_handles=["manager"]),
        ]
        for change in changes:
            with self.subTest(change=change):
                value = deepcopy(original)
                change(value)
                with self.assertRaises(ValueError):
                    receiver.require_complete_api(value, "finalize", abi.TARGET,
                        fixture.deadline_value, core, baseline=baseline)

    def test_api_clock_equality_reordering_boolean_tick_and_late_physical_close_refuse(self):
        original, fixture = api_result()
        changes = [
            lambda v: v["trace"][0]["clock"].update(ticks=fixture.deadline_value["deadline_ticks"]),
            lambda v: v["trace"][1]["clock"].update(ticks=99999),
            lambda v: v["trace"][0]["clock"].update(ticks=True),
            lambda v: v["trace"][-1]["clock"].update(within_deadline=False),
        ]
        for change in changes:
            with self.subTest(change=change):
                value = deepcopy(original)
                change(value)
                with self.assertRaises(ValueError):
                    receiver.require_complete_api(value, "baseline", abi.TARGET, fixture.deadline_value, core)

    def test_deadline_shape_requires_exact_phase_span_and_no_boolean_or_overflow_clock(self):
        baseline, fixture = api_result()
        for key, value in (("maximum_seconds", 15), ("frequency", True),
                           ("started_ticks", -1), ("deadline_ticks", 2**63), ("clock", "MONOTONIC")):
            with self.subTest(key=key):
                deadline = deepcopy(fixture.deadline_value)
                deadline[key] = value
                with self.assertRaises(ValueError):
                    receiver.validate_deadline(deadline, "baseline")
        with self.assertRaises(ValueError):
            receiver.validate_deadline(dict(fixture.deadline_value, arbitrary=True), "baseline")

    def test_original_outer_and_phase_windows_share_one_qpc_domain_without_reset(self):
        clock = abi.Clock()
        env = dict(os.environ, CURRENT_CLEANUP_QPC_STARTED="99000", CURRENT_CLEANUP_QPC_FREQUENCY="1000")
        with patch.object(receiver.os, "environ", env):
            outer = receiver.OuterWindow(clock, receiver.outer_window_value())
            phase = core.Deadline(clock, clock.deadline("finalize"), "finalize")
            shared = receiver.SharedWindow(phase, outer)
            self.assertEqual(shared.check(), 100000)
            clock.value = phase.value["deadline_ticks"]
            self.assertFalse(shared.observe()["within_deadline"])
            with self.assertRaises(ValueError):
                shared.check()
            clock.value = 100000
            for raw in ("", "-1", "1000.0", "9" * 20):
                with self.subTest(raw=raw), patch.dict(env, CURRENT_CLEANUP_QPC_STARTED=raw):
                    with self.assertRaises(ValueError):
                        receiver.outer_window_value()


class ServiceActualOwnerContracts(unittest.TestCase):
    def test_actual_finite_child_streams_pid_exit_and_whole_family_are_retained(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve(strict=True)
            record, streams, first = run_child(root,
                "import sys;sys.stdout.buffer.write(b'original stdout');sys.stderr.buffer.write(b'original stderr')")
            self.assertIsNone(first)
            self.assertEqual(record["status"], "COMPLETE_OWNED_COMMAND")
            self.assertEqual(record["family_settlement"], "SETTLED")
            self.assertEqual(record["exit_code"], record["settled_exit_code"])
            self.assertGreater(record["owned_pid"], 0)
            self.assertEqual(streams, dict(stdout=b"original stdout", stderr=b"original stderr"))
            self.assertTrue(record["family_settled_clock"]["within_deadline"])
            self.assertTrue(record["stdout_complete"] and record["stderr_complete"])

    def test_observed_exit7_stays_primary_when_later_actual_settlement_reports_an_error(self):
        original = diagnostic.stop_retained
        def stop(process, family, record, first):
            first = original(process, family, record, first)
            return receiver.keep(first, OSError("finite later settlement note"), "Ordinary fixture settlement")
        with TemporaryDirectory() as tmp, patch.object(diagnostic, "stop_retained", side_effect=stop):
            record, streams, first = run_child(Path(tmp).resolve(strict=True),
                "print('retained failure output');raise SystemExit(7)")
            self.assertIsInstance(first, ValueError)
            self.assertIn("exited 7", str(first))
            self.assertTrue(any("finite later settlement note" in note for note in first.__notes__))
            self.assertEqual(record["exit_code"], 7)
            self.assertEqual(record["family_settlement"], "SETTLED")
            self.assertIn(b"retained failure output", streams["stdout"])

    def test_observed_exit7_stays_primary_when_settled_spool_read_fails(self):
        original_open = Path.open
        class FailingReader:
            def __init__(self, stream):
                self.stream = stream
            def __getattr__(self, name):
                return getattr(self.stream, name)
            def read(self, count=-1):
                raise OSError("finite later spool read")
        def open_(path, *args, **kwargs):
            stream = original_open(path, *args, **kwargs)
            return FailingReader(stream) if path.name == "stdout.spool" else stream
        with TemporaryDirectory() as tmp, patch.object(Path, "open", open_):
            record, _, first = run_child(Path(tmp).resolve(strict=True), "raise SystemExit(7)")
            self.assertIn("exited 7", str(first))
            self.assertTrue(any("finite later spool read" in note for note in first.__notes__))
            self.assertEqual(record["family_settlement"], "SETTLED")
            self.assertEqual(record["settled_exit_code"], 7)

    def test_fixed_complete_stream_cap_keeps_bounded_prefix_and_actual_total_without_success(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve(strict=True)
            record, streams, first = run_child(root,
                "import sys;sys.stdout.buffer.write(b'x' * " + str(receiver.MAX_STREAM + 1) + ")")
            self.assertIsNotNone(first)
            self.assertEqual(record["status"], "FAIL")
            self.assertEqual(len(streams["stdout"]), receiver.MAX_STREAM)
            self.assertEqual(record["stdout"]["observed_total_bytes"], receiver.MAX_STREAM + 1)
            self.assertFalse(record["stdout"]["complete"])
            self.assertEqual(record["family_settlement"], "SETTLED")

    def test_expired_or_invalid_fixed_child_never_starts_and_no_owner_is_fabricated(self):
        command = [str(Path(sys.executable).resolve(strict=True)), "-I", "-B", "-c", "pass"]
        class Expired:
            def check(self):
                raise ValueError("finite already expired")
        with TemporaryDirectory() as tmp, patch.object(wiring.family.process, "start_owned_process") as launch:
            record = {}
            with self.assertRaisesRegex(ValueError, "already expired"):
                receiver.execute_owned(command, Path(tmp) / "unused", wiring.family, diagnostic, record, Expired())
            with self.assertRaises(ValueError):
                receiver.execute_owned(command + [""], Path(tmp) / "unused", wiring.family, diagnostic,
                    record, FiniteWindow())
            launch.assert_not_called()
            self.assertEqual(record, {})
            self.assertFalse((Path(tmp) / "unused").exists())

    def test_failed_creation_retains_no_returned_owner_and_cannot_admit_vacuous_closed_handles(self):
        with TemporaryDirectory() as tmp, patch.object(wiring.family.process, "start_owned_process",
                side_effect=OSError("finite creation refusal")):
            record, streams, first = run_child(Path(tmp).resolve(strict=True), "pass")
            self.assertIn("finite creation refusal", str(first))
            self.assertEqual(record["family_settlement"], "NO_RETURNED_PROCESS_OWNER")
            self.assertNotIn("owned_pid", record)
            self.assertEqual(record["status"], "FAIL")
            self.assertEqual(streams, dict(stdout=b"", stderr=b""))


    def test_completed_wait7_is_recorded_before_the_next_deadline_failure(self):
        original_start = wiring.family.process.start_owned_process
        waited, returned = [], []
        class Window(FiniteWindow):
            def check(self):
                if waited:
                    raise ValueError("finite clock failure after wait7")
                return super().check()
        def start(*args, **kwargs):
            process = original_start(*args, **kwargs)
            returned.append(process)
            original_wait, original_poll = process.wait, process.poll
            state = dict(in_wait=False, completed=False)
            def poll():
                # Force only the receiver's outer poll into wait. Windows'
                # real JobProcess.wait itself polls and must keep that behavior.
                return original_poll() if state["in_wait"] or state["completed"] else None
            def wait(*args, **kwargs):
                state["in_wait"] = True
                try:
                    code = original_wait(*args, **kwargs)
                    state["completed"] = True
                    if code == 7:
                        waited.append(code)
                    return code
                finally:
                    state["in_wait"] = False
            process.poll, process.wait = poll, wait
            return process
        with TemporaryDirectory() as tmp, patch.object(wiring.family.process, "start_owned_process", side_effect=start):
            record, _, first = run_child(Path(tmp).resolve(strict=True), "raise SystemExit(7)", window=Window())
            self.assertTrue(waited)
            self.assertIn("exited 7", str(first))
            self.assertTrue(any("finite clock failure after wait7" in note for note in first.__notes__))
            self.assertEqual(record["exit_code"], 7)
            self.assertEqual(record["family_settlement"], "SETTLED")
            self.assertIsNotNone(returned[0].poll())


class ServiceOriginalAdmissionContracts(unittest.TestCase):
    def test_real_loaders_retain_before_originals_sources_and_close_only_their_private_namespace(self):
        with TemporaryDirectory() as tmp, service_fixture(Path(tmp)) as scene:
            first = admission("cleanup", scene.evidence, scene.driver)
            second = admission("cleanup", scene.evidence, scene.driver)
            self.assertEqual(first["outer_spec"], second["outer_spec"])
            self.assertEqual(first["service_target"]["device_id"], base.DEVICE)
            self.assertEqual(len(first["service_target"]["children"]), 3)
            self.assertEqual(first["sources"]["service_core"]["git_blob_sha1"], receiver.CORE_BLOB)
            self.assertEqual(first["sources"]["service_cleanup"]["git_blob_sha1"], receiver.CLEANUP_BLOB)
            self.assertEqual(first["outer_spec"]["deadline"]["maximum_seconds"], 180)
            self.assertFalse(any(name.startswith("_owned_vbcable_cleanup_") for name in sys.modules))
            self.assertTrue(all(name not in sys.modules for name, _, _, _, _ in scene.created
                                if name.startswith(loaded.observer.ADMISSION_PREFIX)))
            receiver.recheck(first)

    def test_exact_source_pin_occupied_name_and_foreign_replacement_cannot_be_borrowed_or_removed(self):
        token = "e" * 32
        name = "_owned_vbcable_cleanup_core_" + token
        foreign = ModuleType("finite_foreign")
        with patch.object(receiver, "uuid4", return_value=SimpleNamespace(hex=token)), \
                patch.dict(sys.modules, {name: foreign}), \
                patch.object(control, "load_file", wraps=loaded.REAL_LOAD_FILE) as loader:
            with self.assertRaisesRegex(ValueError, "already exists"):
                with receiver.owned_module(control, receiver.CORE_PATH, receiver.CORE_BLOB, "core"):
                    self.fail("A foreign module cannot be borrowed.")
            self.assertIs(sys.modules[name], foreign)
            loader.assert_not_called()
        with self.assertRaisesRegex(ValueError, "two exact"):
            with receiver.owned_module(control, receiver.CORE_PATH, "0" * 40, "core"):
                self.fail("A changed source cannot be loaded.")
        original = ValueError("finite primary admission")
        try:
            with patch.object(receiver, "uuid4", return_value=SimpleNamespace(hex=token)):
                with self.assertRaisesRegex(ValueError, "finite primary admission") as caught:
                    with receiver.owned_module(control, receiver.CORE_PATH, receiver.CORE_BLOB, "core"):
                        sys.modules[name] = foreign
                        raise original
                self.assertIs(caught.exception, original)
                self.assertIs(sys.modules[name], foreign)
                self.assertTrue(any("Owned service admission module close" in n for n in original.__notes__))
        finally:
            if sys.modules.get(name) is foreign:
                del sys.modules[name]

    def test_changed_attempt_family_prepared_ownership_or_missing_positive_baseline_stops_before_creation(self):
        mutations = [
            ("native-attempt.json", lambda v: v.update(run_attempt="2")),
            ("family-settlement.json", lambda v: v.update(status="PENDING")),
            ("cleanup-readonly-admission.json", lambda v: v["loaded_driver_family_settlement"].update(owned_pid=999)),
            ("readonly-endpoint/" + loaded.observer.BEFORE + ".json",
             lambda v: v.update(status="INCOMPLETE_READ_ONLY_OBSERVATION")),
            ("nvda-audio.json", lambda v: v["ownership"].update(service="AudioSrv")),
        ]
        for name, mutate in mutations:
            with self.subTest(name=name), TemporaryDirectory() as tmp, service_fixture(Path(tmp)) as scene:
                value = prior.read_json(scene.evidence / name)
                mutate(value)
                base.write(scene.evidence / name, value)
                with patch.object(receiver, "execute_owned") as launch:
                    with self.assertRaises(ValueError):
                        receiver.cleanup(*source_kwargs(scene.evidence, scene.driver))
                    launch.assert_not_called()
                self.assertFalse((scene.evidence / "owned-service/cleanup.request.json").exists())

    def test_actual_baseline_child_is_complete_and_exclusive_request_cannot_be_reused(self):
        with TemporaryDirectory() as tmp, service_fixture(Path(tmp)) as scene:
            create_outer_request(scene)
            value = finite_operation(scene)
            self.assertEqual(value["status"], "COMPLETE_BASELINE")
            self.assertEqual(value["ordinary_cleanup_admission"], receiver.ALLOW_ORDINARY)
            self.assertEqual(value["family_settlement"], "SETTLED")
            self.assertEqual(value["exit_code"], 0)
            context = admission("baseline", scene.evidence, scene.driver)
            read = receiver.original_operation(context, "baseline")
            self.assertEqual(read, value)
            claim = base64.b64decode(value["worker_claim_base64"], validate=True)
            self.assertEqual(json.loads(claim)["pid"], value["owned_pid"])
            with patch.object(receiver, "system_clock", return_value=scene.clock), \
                    patch.object(receiver, "execute_owned") as launch:
                with self.assertRaises(FileExistsError):
                    receiver.operation("baseline", *source_kwargs(scene.evidence, scene.driver))
                launch.assert_not_called()

    def test_failed_actual_baseline_retains_native_originals_and_has_no_ordinary_authority(self):
        with TemporaryDirectory() as tmp, service_fixture(Path(tmp)) as scene:
            create_outer_request(scene)
            value = finite_operation(scene, change=lambda f: setattr(f, "dependent_count", 1), exit_code=7)
            self.assertEqual(value["status"], "FAIL")
            self.assertEqual(value["ordinary_cleanup_admission"], "REFUSED")
            self.assertIn("exited 7", value["error"])
            self.assertIn("dependent", value["worker_first_error"].lower())
            self.assertTrue(value["native_result"]["all_opened_handles_closed"])
            self.assertEqual(value["family_settlement"], "SETTLED")
            self.assertFalse((scene.work / "vbcable-remove-device.log.request.json").exists())
            self.assertFalse((scene.evidence / "owned-service/finalize.request.json").exists())
            context = admission("baseline", scene.evidence, scene.driver)
            with self.assertRaises(ValueError):
                receiver.original_operation(context, "baseline")

    def test_real_completed_ordinary_wires_and_finalizer_originals_replay_under_same_exact_handoff(self):
        with TemporaryDirectory() as tmp, service_fixture(Path(tmp)) as scene:
            context, baseline, finalized = completed_fixture(scene)
            complete = receiver.completed_cleanup(context)
            self.assertEqual(complete["absence"]["status"], "OBSERVED_ORIGINAL_PACKAGE_AND_EXACT_KEYS_ABSENT")
            self.assertEqual(len(context["work_originals"]), 8)
            self.assertEqual(context["ordinary_commands"]["device_removal"]["exit_code"], 0)
            self.assertEqual(finalized["request"]["deadline"], context["deadline"])
            self.assertLessEqual(baseline["family_settled_clock"]["ticks"], context["deadline"]["started_ticks"])
            self.assertEqual(finalized["native_result"]["delete_calls"], 1)
            self.assertFalse(any(name.startswith("_owned_vbcable_cleanup_") for name in sys.modules))
            receiver.recheck(context)

    def test_shifted_self_consistent_final_request_is_refused_against_the_unchanged_ps_handoff(self):
        with TemporaryDirectory() as tmp, service_fixture(Path(tmp)) as scene:
            context, _, _ = completed_fixture(scene)
            request_path = scene.evidence / "owned-service/finalize.request.json"
            request = prior.read_json(request_path)
            request["deadline"]["started_ticks"] += 1000
            request["deadline"]["deadline_ticks"] += 1000
            base.write(request_path, request)
            with patch.object(receiver, "service_libraries") as libraries, \
                    patch.object(receiver, "execute_owned") as launch:
                with self.assertRaisesRegex(ValueError, "authenticated original post-package"):
                    receiver.worker("finalize", *source_kwargs(scene.evidence, scene.driver))
                libraries.assert_not_called()
                launch.assert_not_called()
            self.assertEqual(prior.read_json(scene.evidence / "owned-service/finalize.handoff.json")["deadline"],
                             context["deadline"])

    def test_original_operation_requires_claim_before_api_and_close_before_actual_family_settlement(self):
        for corrupted in ("pid", "request", "deadline"):
            with self.subTest(corrupted=corrupted), TemporaryDirectory() as tmp, service_fixture(Path(tmp)) as scene:
                create_outer_request(scene)
                changed = []
                def corrupt_claim():
                    path = scene.evidence / "owned-service/baseline.claim.json"
                    value = json.loads(path.read_bytes())
                    if corrupted == "pid":
                        value["pid"] = 0
                    elif corrupted == "request":
                        value["request"]["sha256"] = "0" * 64
                    else:
                        value["deadline"]["started_ticks"] += 1
                        value["deadline"]["deadline_ticks"] += 1
                        value["qpc_ticks"] += 1
                    raw = receiver.packed(value, 4096)
                    path.write_bytes(raw)
                    changed.append(raw)
                value = finite_operation(scene, mutate=corrupt_claim)
                self.assertEqual(len(changed), 1)
                self.assertEqual(value["status"], "FAIL")
                self.assertEqual(value["ordinary_cleanup_admission"], "REFUSED")
                self.assertEqual(value["family_settlement"], "SETTLED")
                self.assertEqual(value["exit_code"], 0)
                self.assertIsNone(value["native_result"])
                self.assertIn("worker creation claim", value["error"])
                self.assertEqual(base64.b64decode(value["worker_claim_base64"], validate=True), changed[0])
                self.assertEqual(value["worker_claim"], receiver.digest(changed[0]))
                retained = prior.read_json(scene.evidence / "owned-service/baseline.json")
                self.assertEqual(retained["worker_claim_base64"], value["worker_claim_base64"])
                self.assertEqual(retained["worker_claim"], value["worker_claim"])
                self.assertEqual(retained["error"], value["error"])
                self.assertFalse((scene.work / "vbcable-remove-device.log.request.json").exists())
                self.assertFalse((scene.evidence / "owned-service/finalize.request.json").exists())
                context = admission("baseline", scene.evidence, scene.driver)
                with self.assertRaises(ValueError):
                    receiver.original_operation(context, "baseline")
        with TemporaryDirectory() as tmp, service_fixture(Path(tmp)) as scene:
            context, _, _ = completed_fixture(scene)
            original, request_raw, request, original_streams, original_claim = operation_original(scene, "finalize")
            for case in ("claim_after_api", "family_before_close"):
                with self.subTest(case=case):
                    record, streams = deepcopy(original), dict(original_streams)
                    claim_raw = original_claim
                    if case == "claim_after_api":
                        claim = json.loads(claim_raw)
                        claim["qpc_ticks"] += 1
                        claim_raw = receiver.packed(claim, 4096)
                        record["worker_claim"] = receiver.digest(claim_raw)
                        record["worker_claim_base64"] = base64.b64encode(claim_raw).decode()
                        output = json.loads(streams["stdout"])
                        output["claim"] = receiver.digest(claim_raw)
                        change_output(record, streams, output)
                    else:
                        record["family_settled_clock"]["ticks"] -= 1
                    with self.assertRaises(ValueError):
                        receiver.require_operation(record, request_raw, request, streams, claim_raw, context, "finalize")

    def test_original_ordinary_command_flags_target_source_bytes_and_family_are_not_replaceable(self):
        with TemporaryDirectory() as tmp, service_fixture(Path(tmp)) as scene:
            context, _, _ = completed_fixture(scene)
            path = scene.work / "vbcable-delete-package.log.request.json"
            saved = path.read_bytes()
            changes = [
                lambda v: v["arguments"].append("/force"),
                lambda v: v["arguments"].__setitem__(1, "oem999.inf"),
                lambda v: v.update(timeout=45),
                lambda v: v.update(source_commit="0" * 40),
            ]
            for change in changes:
                with self.subTest(change=change):
                    value = json.loads(saved)
                    change(value)
                    path.write_bytes(receiver.packed(value))
                    with self.assertRaises(ValueError):
                        receiver.require_ordinary_commands(context)
            path.write_bytes(saved)
            receipt = scene.work / "vbcable-delete-package.log.process.json"
            value = prior.read_json(receipt)
            value["owned_family_cleanup"] = "PENDING"
            base.write(receipt, value)
            with self.assertRaises(ValueError):
                receiver.require_ordinary_commands(context)

    def test_actual_operation_primary_survives_held_source_close_and_final_receipt_write_failures(self):
        for failure in ("close", "receipt"):
            with self.subTest(failure=failure), TemporaryDirectory() as tmp, service_fixture(Path(tmp)) as scene:
                create_outer_request(scene)
                reached = []
                def make_held(context, original_held):
                    @contextmanager
                    def held(path, *args, **kwargs):
                        with original_held(path, *args, **kwargs) as identity:
                            yield identity
                        if Path(path) == Path(sys.executable).resolve(strict=True):
                            reached.append(context["caller"])
                            raise OSError("finite secondary source close")
                    return held
                def make_write(context, original_write):
                    def write(path, raw):
                        if Path(path) == scene.evidence / "owned-service/baseline.json":
                            reached.append(context["caller"])
                            raise OSError("finite secondary receipt write")
                        return original_write(path, raw)
                    return write
                if failure == "close":
                    with admitted_caller_fault("baseline", "held_file", make_held) as contexts:
                        value = finite_operation(scene, exit_code=7)
                    self.assertIn("exited 7", value["error"])
                    self.assertTrue(any("finite secondary source close" in n for n in value["secondary_notes"]))
                else:
                    with admitted_caller_fault("baseline", "write_new", make_write) as contexts:
                        with self.assertRaisesRegex(ValueError, "exited 7") as caught:
                            finite_operation(scene, exit_code=7)
                    self.assertTrue(any("finite secondary receipt write" in n for n in caught.exception.__notes__))
                    self.assertTrue((scene.evidence / "owned-service/baseline.stdout.bin").exists())
                self.assertEqual(len(contexts), 1)
                self.assertEqual(len(reached), 1)
                self.assertIs(reached[0], contexts[0]["caller"])
                self.assertIsNot(reached[0], wiring.caller)


def worker_context(scene, phase="baseline"):
    context = admission(phase, scene.evidence, scene.driver)
    deadline = scene.clock.deadline(phase) if phase == "baseline" else context["deadline"]
    request = receiver._operation_request(context, phase, deadline, context["live_audio_raw"])
    directory = scene.evidence / "owned-service"
    base.write(directory / (phase + ".audio.json"), context["live_audio_raw"])
    base.write(directory / (phase + ".request.json"), receiver.packed(request, receiver.MAX_REQUEST))
    return context, request


class ServiceActualWorkerContracts(unittest.TestCase):
    def test_actual_worker_claims_once_and_emits_the_complete_real_ctypes_result(self):
        with TemporaryDirectory() as tmp, service_fixture(Path(tmp)) as scene:
            create_outer_request(scene)
            context, request = worker_context(scene)
            fixture = abi.ApiFixture()
            fixture.consumer_values = [context["service_target"]["device_id"]]
            fixture.config_override["binary"] = context["service_target"]["service_image_raw"]
            output = io.BytesIO()
            with patch.object(receiver, "system_clock", return_value=scene.clock), \
                    patch.object(receiver, "service_libraries", return_value=(fixture.advapi, fixture.cfgmgr)), \
                    patch.object(receiver.C, "get_last_error", lambda: fixture.error, create=True), \
                    patch.object(receiver.sys, "stdout", SimpleNamespace(buffer=output)):
                self.assertEqual(receiver.worker("baseline", *source_kwargs(scene.evidence, scene.driver)), 0)
            value = json.loads(output.getvalue())
            self.assertIsNone(value["error"])
            self.assertEqual(value["native_result"]["status"], "COMPLETE_BASELINE")
            self.assertEqual(value["runtime"], context["runtime_entry"]["runtime"])
            receiver.require_process_image(value["runtime_image"], context["runtime_entry"])
            raw_claim = (scene.evidence / "owned-service/baseline.claim.json").read_bytes()
            claim = json.loads(raw_claim)
            self.assertEqual(claim["pid"], os.getpid())
            self.assertFalse(claim["native_calls_started"])
            self.assertEqual(value["claim"], receiver.digest(raw_claim))
            self.assertEqual(value["request"], receiver.digest(
                (scene.evidence / "owned-service/baseline.request.json").read_bytes()))
            with patch.object(receiver, "system_clock", return_value=scene.clock), \
                    patch.object(receiver, "service_libraries") as dlls, \
                    patch.object(receiver.sys, "stdout", SimpleNamespace(buffer=io.BytesIO())):
                with self.assertRaises(FileExistsError):
                    receiver.worker("baseline", *source_kwargs(scene.evidence, scene.driver))
                dlls.assert_not_called()

    def test_worker_keeps_original_api_failure_and_actual_packing_notes_outside_partial_result(self):
        with TemporaryDirectory() as tmp, service_fixture(Path(tmp)) as scene:
            create_outer_request(scene)
            context, _ = worker_context(scene)
            fixture = abi.ApiFixture()
            fixture.returns["QueryServiceConfigW"], fixture.errors["QueryServiceConfigW"] = 0, 5
            output = io.BytesIO()
            with patch.object(receiver, "admit", return_value=context), \
                    patch.object(receiver, "system_clock", return_value=scene.clock), \
                    patch.object(receiver, "service_libraries", return_value=(fixture.advapi, fixture.cfgmgr)), \
                    patch.object(receiver.C, "get_last_error", lambda: fixture.error, create=True), \
                    patch.object(context["core"], "packed", side_effect=OSError("finite secondary core packing")), \
                    patch.object(receiver.sys, "stdout", SimpleNamespace(buffer=output)):
                with self.assertRaises(ValueError) as caught:
                    receiver.worker("baseline", *source_kwargs(scene.evidence, scene.driver))
            self.assertIn("QueryServiceConfigW", str(caught.exception))
            value = json.loads(output.getvalue())
            self.assertEqual(value["native_result"]["status"], "FAIL")
            self.assertTrue(value["native_result"]["all_opened_handles_closed"])
            self.assertTrue(any("finite secondary core packing" in note for note in value["secondary_notes"]))
            self.assertEqual(fixture.close_handles, [fixture.service, fixture.manager])

    def test_changed_request_authority_or_inputs_refuse_before_claim_and_before_any_api(self):
        for case in ("authority", "input", "argv"):
            with self.subTest(case=case), TemporaryDirectory() as tmp, service_fixture(Path(tmp)) as scene:
                create_outer_request(scene)
                _, request = worker_context(scene)
                if case == "authority":
                    request["authority"] = "ONE_EXACT_OWNED_DELETE_SERVICE"
                elif case == "input":
                    request["inputs"]["nvda-audio.json"]["sha256"] = "0" * 64
                else:
                    request["arguments"][-1] = "finalize"
                base.write(scene.evidence / "owned-service/baseline.request.json", request)
                with patch.object(receiver, "service_libraries") as dlls:
                    with self.assertRaises(ValueError):
                        receiver.worker("baseline", *source_kwargs(scene.evidence, scene.driver))
                    dlls.assert_not_called()
                self.assertFalse((scene.evidence / "owned-service/baseline.claim.json").exists())

    def test_worker_short_or_failed_output_keeps_primary_api_error_and_actual_closed_handles(self):
        class Short:
            def write(self, raw):
                return len(raw) - 1
            def flush(self):
                raise AssertionError("A short write must not be followed by flush.")
        with TemporaryDirectory() as tmp, service_fixture(Path(tmp)) as scene:
            create_outer_request(scene)
            context, _ = worker_context(scene)
            fixture = abi.ApiFixture()
            fixture.returns["QueryServiceConfigW"], fixture.errors["QueryServiceConfigW"] = 0, 5
            with patch.object(receiver, "system_clock", return_value=scene.clock), \
                    patch.object(receiver, "service_libraries", return_value=(fixture.advapi, fixture.cfgmgr)), \
                    patch.object(receiver.C, "get_last_error", lambda: fixture.error, create=True), \
                    patch.object(receiver.sys, "stdout", SimpleNamespace(buffer=Short())):
                with self.assertRaises(ValueError) as caught:
                    receiver.worker("baseline", *source_kwargs(scene.evidence, scene.driver))
            self.assertIn("QueryServiceConfigW", str(caught.exception))
            self.assertTrue(any("write was short" in note for note in caught.exception.__notes__))
            self.assertEqual(fixture.close_handles, [fixture.service, fixture.manager])


class ServiceAbsenceAndOuterContracts(unittest.TestCase):
    def test_all_service_dispositions_still_require_actual_package_and_both_exact_keys_absent(self):
        with TemporaryDirectory() as tmp, service_fixture(Path(tmp)) as scene:
            context, _, finalized = completed_fixture(scene)
            complete = receiver.completed_cleanup(context)
            original = deepcopy(context["live_audio"])
            changes = [
                lambda v: v.update(cleanup="FAIL"),
                lambda v: v.update(cleanup_error="original refusal"),
                lambda v: v["cleanup_final_absence"].update(matching_packages=1),
                lambda v: v["cleanup_final_absence"].update(service_key_present=True),
                lambda v: v["cleanup_final_absence"].update(software_key_present=True),
                lambda v: v["cleanup_registry_settlement"]["observations"][-1].update(service_key_present=True),
                lambda v: v["service_finalization"].update(disposition="SERVICE_ABSENT_OBSERVATION"),
            ]
            for change in changes:
                with self.subTest(change=change):
                    value = deepcopy(original)
                    change(value)
                    candidate = dict(context, live_audio=value, live_audio_raw=receiver.packed(value))
                    with self.assertRaises(ValueError):
                        receiver.require_audio_finish(candidate, finalized, complete["finalize_phase"])

    def test_absence_clock_before_family_at_deadline_wrong_frequency_or_extra_poll_is_refused(self):
        with TemporaryDirectory() as tmp, service_fixture(Path(tmp)) as scene:
            context, _, finalized = completed_fixture(scene)
            complete = receiver.completed_cleanup(context)
            original = deepcopy(context["live_audio"])
            changes = [
                lambda v: v["cleanup_registry_settlement"]["observations"][0].update(qpc_ticks=100999),
                lambda v: v["cleanup_final_absence"].update(qpc_ticks=116000),
                lambda v: v["cleanup_final_absence"].update(frequency=1001),
                lambda v: v["cleanup_final_absence"].update(matching_packages=False),
                lambda v: v["cleanup_registry_settlement"].update(maximum_observations=65),
                lambda v: v["cleanup_registry_settlement"]["observations"].append(
                    deepcopy(v["cleanup_registry_settlement"]["observations"][-1])),
                lambda v: v["cleanup_registry_settlement"].update(elapsed_seconds=float("nan")),
            ]
            for change in changes:
                with self.subTest(change=change):
                    value = deepcopy(original)
                    change(value)
                    candidate = dict(context, live_audio=value)
                    with self.assertRaises(ValueError):
                        receiver.require_audio_finish(candidate, finalized, complete["finalize_phase"])

    def test_actual_outer_family_and_all_inner_originals_complete_before_parent_acceptance(self):
        with TemporaryDirectory() as tmp, service_fixture(Path(tmp)) as scene:
            value = outer_simulation(scene)
            self.assertEqual(value["status"], "COMPLETE_OWNED_CLEANUP")
            self.assertEqual(value["family_settlement"], "SETTLED")
            self.assertEqual(value["cleanup_acceptance"], "ORIGINAL_ABSENCE_AND_ALL_OWNERS_SETTLED")
            self.assertEqual(value["parent_completed_clock"]["ticks"], 101400)
            self.assertEqual(value["completed_cleanup"]["absence"]["final_qpc_ticks"], 101300)
            phase_wrapper(scene.evidence, "owned-endpoint-cleanup", value, "owned_endpoint_cleanup")
            read = receiver.verify_cleanup(*source_kwargs(scene.evidence, scene.driver))
            self.assertEqual(read["status"], "ORIGINAL_ABSENCE_AND_ALL_OWNERS_SETTLED")
            self.assertEqual(read["owner"], value["owner_receipt"])
            self.assertEqual((scene.evidence / "cleanup.txt").read_bytes(), b"finite original cleanup output\n")
            self.assertEqual((scene.evidence / "owned-service/cleanup.stderr.bin").read_bytes(), b"")

    def test_clock_expiry_during_actual_last_executable_read_retains_fail_after_positive_physical_absence(self):
        with TemporaryDirectory() as tmp, service_fixture(Path(tmp)) as scene:
            value = outer_simulation(scene, expire_final_read=True)
            self.assertEqual(value["status"], "FAIL")
            self.assertEqual(value["cleanup_acceptance"], "NOT_ESTABLISHED")
            self.assertEqual(value["family_settlement"], "SETTLED")
            self.assertEqual(prior.read_json(scene.evidence / "nvda-audio.json")["cleanup"], "PASS")
            self.assertEqual(value["parent_completed_clock"], dict(ticks=116000, within_deadline=False))
            self.assertIn("parent cleanup readmission", value["error"])
            retained = prior.read_json(scene.evidence / "owned-service/cleanup.owner.json")
            self.assertEqual(retained["status"], "FAIL")
            self.assertEqual(retained["error"], value["error"])

    def test_failed_baseline_outer_result_retains_original_failure_and_never_writes_ordinary_commands(self):
        with TemporaryDirectory() as tmp, service_fixture(Path(tmp)) as scene:
            value = outer_simulation(scene, fail_baseline=True)
            self.assertEqual(value["status"], "FAIL")
            self.assertEqual(value["cleanup_acceptance"], "NOT_ESTABLISHED")
            self.assertIn("exited 7", value["error"])
            self.assertEqual(value["family_settlement"], "SETTLED")
            baseline = prior.read_json(scene.evidence / "owned-service/baseline.json")
            final_audio = prior.read_json(scene.evidence / "owned-service/cleanup.final-audio.json")
            self.assertIn("exited 7", value["audio_first_error"])
            self.assertEqual(value["audio_first_error"], baseline["error"])
            self.assertEqual(final_audio["cleanup_error"], baseline["error"])
            self.assertIn("dependent", baseline["worker_first_error"].lower())
            self.assertEqual(baseline["worker_first_error"], baseline["native_result"]["error"])
            self.assertTrue(any("dependent" in note.lower() for note in baseline["secondary_notes"]))
            self.assertEqual(baseline["ordinary_cleanup_admission"], "REFUSED")
            self.assertFalse((scene.work / "vbcable-remove-device.log.request.json").exists())
            self.assertFalse((scene.work / "vbcable-delete-package.log.request.json").exists())
            self.assertFalse((scene.evidence / "owned-service/finalize.handoff.json").exists())
            self.assertFalse((scene.evidence / "owned-service/finalize.request.json").exists())
            self.assertTrue((scene.evidence / "owned-service/cleanup.final-audio.json").exists())


    def test_late_outer_family_changed_final_audio_or_missing_parent_owner_cannot_be_readmitted(self):
        with TemporaryDirectory() as tmp, service_fixture(Path(tmp)) as scene:
            value = outer_simulation(scene)
            phase_wrapper(scene.evidence, "owned-endpoint-cleanup", value, "owned_endpoint_cleanup")
            path = scene.evidence / "owned-service/cleanup.owner.json"
            original = path.read_bytes()
            record = json.loads(original)
            record["family_settled_clock"]["ticks"] = 116000
            base.write(path, record)
            with self.assertRaises(ValueError):
                receiver.verify_cleanup(*source_kwargs(scene.evidence, scene.driver))
            path.write_bytes(original)
            snapshot = scene.evidence / "owned-service/cleanup.final-audio.json"
            old = snapshot.read_bytes()
            snapshot.write_bytes(old + b" ")
            with self.assertRaises(ValueError):
                receiver.verify_cleanup(*source_kwargs(scene.evidence, scene.driver))
            snapshot.write_bytes(old)
            path.unlink()
            with self.assertRaises(FileNotFoundError):
                receiver.verify_cleanup(*source_kwargs(scene.evidence, scene.driver))


    def test_outer_exit_failure_remains_primary_when_its_final_owner_receipt_cannot_be_written(self):
        with TemporaryDirectory() as tmp, service_fixture(Path(tmp)) as scene:
            reached = []
            def make_write(context, original_write):
                def write(path, raw):
                    if Path(path) == scene.evidence / "owned-service/cleanup.owner.json":
                        reached.append(context["caller"])
                        raise OSError("finite secondary outer receipt write")
                    return original_write(path, raw)
                return write
            with admitted_caller_fault("cleanup", "write_new", make_write) as contexts:
                with self.assertRaisesRegex(ValueError, "exited 7") as caught:
                    outer_simulation(scene, exit_code=7)
            self.assertEqual(len(contexts), 1)
            self.assertEqual(len(reached), 1)
            self.assertIs(reached[0], contexts[0]["caller"])
            self.assertIsNot(reached[0], wiring.caller)
            self.assertTrue(any("finite secondary outer receipt write" in note for note in caught.exception.__notes__))
            self.assertTrue((scene.evidence / "owned-service/cleanup.final-audio.json").exists())
            self.assertTrue((scene.evidence / "cleanup.txt").exists())


class ServiceControllerContracts(unittest.TestCase):
    def test_actual_worker_controller_reads_both_whole_gates_and_owners_before_the_fixed_worker(self):
        for phase in ("baseline", "finalize"):
            with self.subTest(phase=phase), TemporaryDirectory() as tmp, loaded.controller_context(Path(tmp)) as fixture:
                query = SimpleNamespace(worker=Mock(side_effect=lambda *args: fixture.events.append("service-worker") or 0))
                @contextmanager
                def receiver_scope():
                    fixture.events.append("service-load")
                    yield query
                with patch.object(control, "service_receiver", receiver_scope):
                    self.assertEqual(control.main(["--owned-service-worker", phase]), 0)
                self.assertEqual(fixture.events[:5],
                    ["helper-source", "current-source", "owners", "service-load", "service-worker"])
                self.assertEqual(fixture.events[5:], ["identity"] * 3)
                self.assertEqual(query.worker.call_args.args[0], phase)
                self.assertEqual(query.worker.call_count, 1)

    def test_actual_parent_failure_receipt_cannot_fall_through_to_pass_or_call_another_cleanup(self):
        cases = (("owned-service-baseline", "operation", "owned_service_observation"),
                 ("owned-service-finalize", "operation", "owned_service_observation"),
                 ("owned-endpoint-cleanup", "cleanup", "owned_endpoint_cleanup"))
        for phase, method, field in cases:
            with self.subTest(phase=phase), TemporaryDirectory() as tmp, loaded.controller_context(Path(tmp)) as fixture:
                failure = dict(status="FAIL", error="finite original exact service failure",
                               family_settlement="SETTLED", ordinary_cleanup_admission="REFUSED")
                query = SimpleNamespace(operation=Mock(return_value=deepcopy(failure)),
                    cleanup=Mock(return_value=deepcopy(failure)), worker=Mock())
                @contextmanager
                def receiver_scope():
                    yield query
                argv = ["--phase", phase, "--product", str(wiring.PRODUCT),
                    "--helpers", str(wiring.HELPERS), "--evidence", tmp, "--control-commit", base.CONTROL]
                with patch.object(control, "service_receiver", receiver_scope):
                    with self.assertRaisesRegex(ValueError, "finite original exact service failure"):
                        control.main(argv)
                record = prior.read_json(Path(tmp) / (phase + ".json"))
                self.assertEqual(record["status"], "FAIL")
                self.assertEqual(record[field], failure)
                self.assertEqual(getattr(query, method).call_count, 1)
                self.assertEqual(query.worker.call_count, 0)
                self.assertEqual(getattr(query, "cleanup" if method == "operation" else "operation").call_count, 0)

    def test_real_controller_receiver_namespace_is_exclusive_and_primary_survives_foreign_close(self):
        token = "f" * 32
        name = "_current_reader_owned_service_" + token
        replacement = ModuleType("finite_replacement")
        primary = ValueError("finite primary controller body")
        with patch.object(control, "uuid4", return_value=SimpleNamespace(hex=token)):
            with control.service_receiver() as module:
                self.assertIs(sys.modules[name], module)
                self.assertEqual(Path(module.__file__).resolve(strict=True), control.CONTROL / receiver.RECEIVER_PATH)
            self.assertNotIn(name, sys.modules)
            try:
                with self.assertRaisesRegex(ValueError, "finite primary controller body") as caught:
                    with control.service_receiver():
                        sys.modules[name] = replacement
                        raise primary
                self.assertIs(caught.exception, primary)
                self.assertIs(sys.modules[name], replacement)
                self.assertTrue(any("receiver namespace close" in note for note in primary.__notes__))
            finally:
                if sys.modules.get(name) is replacement:
                    del sys.modules[name]

    def test_exact_nineteen_new_originals_and_two_interpreted_sources_are_whole_gate_inputs(self):
        expected = {
            "owned-service-baseline.json": control.MAX_JSON,
            "owned-service-finalize.json": control.MAX_JSON,
            "owned-endpoint-cleanup.json": control.MAX_JSON,
            "owned-service/cleanup.audio.json": control.MAX_JSON,
            "owned-service/cleanup.request.json": 65536,
            "owned-service/cleanup.owner.json": control.MAX_JSON,
            "owned-service/cleanup.final-audio.json": control.MAX_JSON,
            "owned-service/cleanup.stderr.bin": receiver.MAX_STREAM,
            "owned-service/finalize.handoff.json": 65536,
        }
        expected.update({"owned-service/" + phase + suffix:
            control.MAX_JSON if suffix in (".json", ".audio.json") else
            65536 if suffix == ".request.json" else receiver.MAX_STREAM
            for phase in receiver.PHASES
            for suffix in (".audio.json", ".request.json", ".json", ".stdout.bin", ".stderr.bin")})
        self.assertEqual(len(expected), 19)
        self.assertTrue(all(control.EXTRA_ORIGINALS.get(name) == maximum for name, maximum in expected.items()))
        self.assertEqual(len({**support.ORIGINALS, **control.EXTRA_ORIGINALS}), 126)
        self.assertNotIn("owned-service/foreign.claim.json", control.EXTRA_ORIGINALS)
        fixture_module = sys.modules["_current_product_nvda_source_1"]
        values = fixture_module.source_fixture()
        control.require_product_source(*values)
        for case in ("missing", "changed", "compiled"):
            with self.subTest(case=case):
                record = deepcopy(values[0])
                if case == "missing":
                    record.pop("interpreted_sources")
                elif case == "changed":
                    next(iter(record["interpreted_sources"].values()))["git_blob_sha1"] = "0" * 40
                else:
                    record["compiled_sources"].update(record["interpreted_sources"])
                with self.assertRaises(ValueError):
                    control.require_product_source(record, *values[1:])


class ServiceRuntimeEntryContracts(unittest.TestCase):
    def test_real_direct_worker_pid_logical_venv_base_and_prefix_match_admitted_originals(self):
        with TemporaryDirectory() as tmp, service_fixture(Path(tmp)) as scene:
            create_outer_request(scene)
            environment_before = dict(os.environ)
            value = finite_operation(scene)
            self.assertEqual(value["status"], "COMPLETE_BASELINE", value)
            record, request_raw, request, streams, claim_raw = operation_original(scene, "baseline")
            output, claim = json.loads(streams["stdout"]), json.loads(claim_raw)
            entry = request["runtime_entry"]
            self.assertEqual(dict(os.environ), environment_before)
            self.assertEqual(claim["pid"], value["owned_pid"])
            self.assertNotEqual(claim["pid"], os.getpid())
            self.assertEqual(output["runtime"], entry["runtime"])
            self.assertEqual(output["runtime"]["executable"], str(Path(sys.executable).resolve(strict=True)))
            self.assertEqual(output["runtime"]["base_executable"], str(Path(sys._base_executable).resolve(strict=True)))
            self.assertEqual(output["runtime"]["prefix"], str(Path(sys.prefix).resolve(strict=True)))
            self.assertEqual(output["runtime"]["flags"],
                             dict(isolated=1, no_user_site=1, utf8_mode=1, dont_write_bytecode=True))
            self.assertEqual(value["system_executable"], entry["physical"])
            self.assertEqual(value["worker_environment"], entry["environment"])
            receiver.require_process_image(output["runtime_image"], entry)
            if os.name == "nt":
                self.assertEqual(entry["mode"], "WINDOWS_VENV_BASE_PROCESS")
                self.assertEqual(entry["physical"]["path"], output["runtime"]["base_executable"])
                self.assertNotEqual(entry["physical"]["path"], entry["logical"]["path"])
                self.assertEqual(entry["environment"],
                                 {receiver.SOURCE_LAUNCHER_ENV: entry["logical"]["path"]})
                raw = base64.b64decode(entry["configuration"]["raw_base64"], validate=True)
                self.assertEqual(raw, (Path(sys.prefix) / "pyvenv.cfg").read_bytes())
                self.assertEqual(entry["configuration"]["fields"],
                                 receiver.parse_source_configuration(raw, list(sys.version_info[:3])))
            else:
                self.assertEqual(entry["mode"], "DIRECT_SOURCE_INTERPRETER")
                self.assertEqual(entry["logical"], entry["physical"])
                self.assertEqual(entry["environment"], {})
                self.assertIsNone(entry["configuration"])
            context = admission("baseline", scene.evidence, scene.driver)
            self.assertEqual(receiver.original_operation(context, "baseline"), value)

    def test_runtime_originals_are_actually_held_once_and_changed_witnesses_fail_fresh_readmission(self):
        with TemporaryDirectory() as tmp, service_fixture(Path(tmp)) as scene:
            create_outer_request(scene)
            context = admission("baseline", scene.evidence, scene.driver)
            entry, observed = context["runtime_entry"], []
            real_held = context["caller"].held_file
            @contextmanager
            def held(path, *args, **kwargs):
                with real_held(path, *args, **kwargs) as identity:
                    observed.append(Path(path))
                    yield identity
            with patch.object(context["caller"], "held_file", side_effect=held), ExitStack() as retained:
                witness = receiver.hold_sources(retained, context, entry["physical"]["path"])
                self.assertEqual(witness, entry["physical"])
            for path, (raw, maximum) in context["runtime_originals"].items():
                self.assertEqual(observed.count(Path(path)), 1)
                self.assertEqual(support.original(Path(path), maximum), raw)
            changes = [
                lambda value: value["logical"].update(sha256="0" * 64),
                lambda value: value["physical"].update(bytes=value["physical"]["bytes"] + 1),
                lambda value: value["runtime"].update(prefix=str(scene.root)),
                lambda value: value["environment"].update(PYTHONPATH=str(scene.root)),
            ]
            if entry["configuration"] is not None:
                changes.append(lambda value: value["configuration"].update(raw_base64="AA=="))
            for change in changes:
                with self.subTest(change=change):
                    changed = deepcopy(entry)
                    change(changed)
                    with self.assertRaisesRegex(ValueError, "retained config changed"):
                        receiver.recheck_runtime_entry(dict(context, runtime_entry=changed))
            self.assertEqual(receiver.recheck_runtime_entry(context), entry)

    def test_actual_config_bytes_reject_duplicate_isolation_version_and_adjacent_shadow(self):
        raw = (Path(sys.prefix) / "pyvenv.cfg").read_bytes()
        fields = receiver.parse_source_configuration(raw, list(sys.version_info[:3]))
        self.assertEqual(fields["include-system-site-packages"], "false")
        cases = [
            b"", b"x" * (receiver.SOURCE_CONFIG_MAX + 1), b"\xef\xbb\xbf" + raw,
            raw + b"\0", raw + b"HOME = duplicate\n", raw + b"unknown = foreign\n",
            raw.replace(b"include-system-site-packages = false", b"include-system-site-packages = true"),
            raw.replace(fields["version"].encode(), b"0.0.0"),
            raw.replace(b"home = ", b"home = \nforeign = "),
        ]
        for changed in cases:
            with self.subTest(raw=changed[:80]), self.assertRaises(ValueError):
                receiver.parse_source_configuration(changed, list(sys.version_info[:3]))
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve(strict=True)
            logical = root / "Scripts/python.exe"
            logical.parent.mkdir()
            logical.write_bytes(b"finite retained logical source fixture\n")
            (root / "pyvenv.cfg").write_bytes(raw)
            receiver.require_no_source_shadow(logical)
            shadow = logical.parent / "pyvenv.cfg"
            shadow.write_bytes(raw)
            with self.assertRaisesRegex(ValueError, "adjacent"):
                receiver.require_no_source_shadow(logical)
            shadow.unlink()
            shadow.mkdir()
            with self.assertRaisesRegex(ValueError, "adjacent"):
                receiver.require_no_source_shadow(logical)
            shadow.rmdir()
            receiver.require_no_source_shadow(logical)

    def test_ambient_overrides_refuse_before_creation_and_only_bound_worker_environment_changes(self):
        with TemporaryDirectory() as tmp, service_fixture(Path(tmp)) as scene:
            create_outer_request(scene)
            context = admission("baseline", scene.evidence, scene.driver)
            entry = context["runtime_entry"]
            before = dict(os.environ)
            command = [entry["physical"]["path"], "-I"]
            mapped = receiver.worker_environment(entry, command)
            expected = dict(before, **entry["environment"])
            self.assertEqual(mapped, expected)
            self.assertEqual(dict(os.environ), before)
            forged = deepcopy(entry)
            forged["environment"]["PYTHONPATH"] = str(scene.root)
            with self.assertRaises(ValueError):
                receiver.worker_environment(forged, command)
            for name in ("PYTHONEXECUTABLE", "pythonexecutable",
                         "__PYVENV_LAUNCHER__", "__pyvenv_launcher__"):
                with self.subTest(name=name), patch.object(receiver.os, "environ",
                        dict(before, **{name: str(scene.root / "foreign-python.exe")})), \
                        patch.object(receiver, "execute_owned") as launch, \
                        patch.object(receiver, "service_libraries") as libraries:
                    with self.assertRaisesRegex(ValueError, "ambient"):
                        receiver.operation("baseline", *source_kwargs(scene.evidence, scene.driver))
                    launch.assert_not_called()
                    libraries.assert_not_called()
                self.assertFalse((scene.evidence / "owned-service/baseline.request.json").exists())

    def test_current_process_image_uses_real_ctypes_buffer_and_refuses_truncation_foreign_or_incomplete_path(self):
        factory = getattr(C, "WINFUNCTYPE", C.CFUNCTYPE)
        prototype = factory(C.c_uint32, C.c_void_p, C.POINTER(C.c_uint16), C.c_uint32)
        target = r"C:\Finite\Python\python.exe"
        for case in ("complete", "zero", "truncated", "unterminated", "embedded_nul", "surrogate"):
            with self.subTest(case=case):
                seen = []
                last = 5 if case == "zero" else 122 if case == "truncated" else 0
                def callback(module, buffer, maximum):
                    seen.append((module, maximum))
                    if case == "zero":
                        return 0
                    if case == "truncated":
                        return maximum
                    text = target.lower() if case == "complete" else target
                    payload = (text + "\0").encode("utf-16-le")
                    count = len(payload) // 2 - 1
                    if case == "unterminated":
                        payload = payload[:-2]
                    elif case == "embedded_nul":
                        payload = (target[:3] + "\0" + target[4:] + "\0").encode("utf-16-le")
                    elif case == "surrogate":
                        payload, count = b"\x00\xd8\x00\x00", 1
                    C.memmove(buffer, payload, len(payload))
                    return count
                function = prototype(callback)
                if case == "complete":
                    value = receiver.process_image_api(function, lambda: last)
                    entry = dict(mode="WINDOWS_VENV_BASE_PROCESS", physical=dict(path=target))
                    receiver.require_process_image(value, entry)
                    self.assertEqual(value["raw_path"], target.lower())
                    changed = dict(value, raw_path=r"C:\Foreign\Python\python.exe")
                    changed["returned_units"] = len(changed["raw_path"].encode("utf-16-le")) // 2
                    with self.assertRaisesRegex(ValueError, "physical interpreter"):
                        receiver.require_process_image(changed, entry)
                else:
                    with self.assertRaises(ValueError):
                        receiver.process_image_api(function, lambda: last)
                self.assertEqual(seen, [(None, 32768)])
        receiver.require_process_image(None, dict(mode="DIRECT_SOURCE_INTERPRETER"))
        with self.assertRaises(ValueError):
            receiver.require_process_image({}, dict(mode="DIRECT_SOURCE_INTERPRETER"))

    def test_changed_entry_request_or_actual_child_runtime_output_cannot_supply_worker_authority(self):
        with TemporaryDirectory() as tmp, service_fixture(Path(tmp)) as scene:
            create_outer_request(scene)
            value = finite_operation(scene)
            self.assertEqual(value["status"], "COMPLETE_BASELINE", value)
            context = admission("baseline", scene.evidence, scene.driver)
            original, request_raw, request, streams, claim_raw = operation_original(scene, "baseline")
            path = scene.evidence / "owned-service/baseline.request.json"
            changes = [
                lambda item: item["runtime_entry"]["logical"].update(sha256="0" * 64),
                lambda item: item["runtime_entry"]["physical"].update(path=str(scene.root / "foreign-python.exe")),
                lambda item: item["runtime_entry"]["environment"].update(PYTHONEXECUTABLE=str(scene.root)),
            ]
            for change in changes:
                with self.subTest(change=change):
                    altered = deepcopy(request)
                    change(altered)
                    path.write_bytes(receiver.packed(altered, receiver.MAX_REQUEST))
                    with self.assertRaisesRegex(ValueError, "complete source/input admission"):
                        receiver.original_operation(context, "baseline")
                    path.write_bytes(request_raw)
            self.assertEqual(receiver.original_operation(context, "baseline"), value)
            output_original = json.loads(streams["stdout"])
            for field in ("executable", "base_executable", "prefix"):
                with self.subTest(field=field):
                    output = deepcopy(output_original)
                    output["runtime"][field] = str(scene.root / "foreign")
                    record, changed_streams = deepcopy(original), dict(streams)
                    change_output(record, changed_streams, output)
                    with self.assertRaisesRegex(ValueError, "worker output"):
                        receiver.require_operation(record, request_raw, request,
                            changed_streams, claim_raw, context, "baseline")
            record, changed_streams, output = deepcopy(original), dict(streams), deepcopy(output_original)
            if output["runtime_image"] is None:
                output["runtime_image"] = {}
            else:
                output["runtime_image"]["raw_path"] = r"C:\Foreign\python.exe"
                output["runtime_image"]["returned_units"] = len(output["runtime_image"]["raw_path"].encode("utf-16-le")) // 2
            change_output(record, changed_streams, output)
            with self.assertRaises(ValueError):
                receiver.require_operation(record, request_raw, request,
                    changed_streams, claim_raw, context, "baseline")


if __name__ == "__main__":
    unittest.main()
