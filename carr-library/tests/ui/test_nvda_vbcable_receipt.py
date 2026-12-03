"""Receipt/file boundaries only; driver trust, installation and NVDA NOT_RUN."""
from copy import deepcopy
from hashlib import sha256
import importlib.util
import json
import re
from pathlib import Path, PureWindowsPath
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile


ROOT = Path(__file__).resolve().parents[2]


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cable = load("vbcable_receipt_contract", "scripts/nvda_vbcable_receipt.py")
reader = load("vbcable_reader_contract", "scripts/windows_nvda_reader_smoke.py")
binding = load("vbcable_binding_contract", "scripts/nvda_render_capture.py")
old = load("vbcable_original_fixture", "tests/ui/test_nvda_acceptance_evidence.py")
INSTANCE = r"ROOT\MEDIA\0001"


def observed_file(location, pin=(48, "a" * 64)):
    return dict(path=str(location), bytes=pin[0], sha256=pin[1])


def result(log):
    sources = []
    for relative in cable.PROCESS_SOURCES:
        payload = (ROOT / relative).read_bytes()
        sources.append(dict(path=relative, bytes=len(payload), sha256=sha256(payload).hexdigest()))
    return dict(exit_code=0, stdout=observed_file(log),
                stderr=observed_file(str(log) + ".stderr", (0, sha256(b"").hexdigest())),
                owner=dict(source_commit="1" * 40,
                    script_sha256=sha256((ROOT / "scripts/windows_prerequisite_command.py").read_bytes()).hexdigest(),
                    source_files=sources, request=observed_file(str(log) + ".request.json"),
                    receipt=observed_file(str(log) + ".process.json"), owned_family_cleanup="SETTLED"))


def receipt():
    """Synthetic metadata, never a driver or native acceptance result."""
    runtime = old.RuntimePinTests().receipt()
    work = PureWindowsPath(runtime["audio_endpoint"]["work_directory"])
    package = work / "audio" / "package"
    windows = PureWindowsPath(r"C:\Windows")
    store = windows / "System32" / "DriverStore" / "FileRepository" / "vbmmecable64_win10.inf_amd64_0123456789abcdef"
    pins = cable.PINS
    staged = [dict(name=name, file=observed_file(package / name, pin)) for name, pin in pins.items()]
    inventory = [dict(name=name, bytes=pin[0], sha256=pin[1]) for name, pin in pins.items()]
    inventory += [dict(name=f"unexecuted-{index}.txt", bytes=1, sha256="e" * 64) for index in range(26)]
    verifier = deepcopy(runtime["audio_endpoint"]["devcon"]["source"])
    verifier.update(path=r"C:\Program Files (x86)\Windows Kits\10\bin\10.0.26100.0\x64\signtool.exe",
                    original_filename="SIGNTOOL.EXE")
    checks = []
    for index, (name, cat) in enumerate(((cable.CAT, None), (cable.INF, cable.CAT),
                                        (cable.SYS, cable.CAT), (cable.ARM, cable.CAT))):
        args = ["verify", "/kp", "/v"]
        if cat:
            args += ["/c", str(package / cat)]
        args.append(str(package / name))
        checks.append(dict(file=name, catalog=cat, os_policy=None, arguments=args,
                           file_evidence=observed_file(package / name, pins[name]),
                           catalog_evidence=observed_file(package / cat, pins[cat]) if cat else None,
                           result=result(work / f"vbcable-kernel-{index}.log")))
    owner = dict(
        schema=1, device_id=INSTANCE, hardware_ids=["VBAudioVACWDM"], service="VBAudioVACMME",
        class_guid="{4d36e96c-e325-11ce-bfc1-08002be10318}",
        driver_key=r"{4d36e96c-e325-11ce-bfc1-08002be10318}\0004", driver_version="3.5.2.0",
        service_image_raw=r"\SystemRoot\System32\DriverStore\FileRepository\vbmmecable64_win10.inf_amd64_0123456789abcdef\vbaudio_cable64_win10.sys",
        service_image=str(store / cable.SYS), service_type=1, service_start=3, service_error_control=1,
        package=dict(published_inf="oem42.inf", provider="VB-Audio Software", version="3.5.2.0",
                     original_inf=str(store / cable.INF),
                     published_file=observed_file(windows / "INF" / "oem42.inf", pins[cable.INF]),
                     files=[dict(name=name, file=observed_file(store / name, pins[name]))
                            for name in (cable.INF, cable.CAT, cable.SYS)]),
        device_status=dict(PNPDeviceID=INSTANCE, ConfigManagerErrorCode=0), driver_state="Running")
    runtime["audio_endpoint"] = dict(
        schema=1, status="PASS", preparation=cable.PREPARATION, official_source="https://vb-audio.com/Cable/",
        license_source="https://vb-audio.com/Services/licensing.htm", source_commit="1" * 40,
        work_directory=str(work), windows_directory=str(windows), initial_state="ABSENT",
        capture_backend="wasapi-loopback", signing_policy="UNCHANGED", trust_store_changes="NOT_RUN",
        default_audio_route_changes="NOT_RUN", physical_hearing="NOT_RUN",
        run_id=runtime["run_id"], run_attempt=runtime["run_attempt"],
        initial_device_ids=[r"ROOT\SYNTHETIC\0000"], archive=dict(source=cable.ARCHIVE_URL,
            file=observed_file(work / "audio" / "VBCABLE_Driver_Pack46.zip",
                               (cable.ARCHIVE_BYTES, cable.ARCHIVE_SHA256))),
        package_inventory=inventory, files=staged,
        signatures=[dict(file=name, status="Valid", signature_type="Authenticode",
                         subject="Synthetic ordinary trust boundary", thumbprint="D" * 40)
                    for name in (cable.CAT, cable.SYS, cable.ARM)],
        kernel_verifications=checks, kernel_policy_status="PASS", signtool=verifier,
        kernel_verification_scope="CURRENT_HOST_KERNEL_POLICY", host_os_version="2:10.0.26100",
        explicit_os_target_qualification="NOT_QUALIFIED",
        devcon=deepcopy(old.RuntimePinTests().receipt()["audio_endpoint"]["devcon"]),
        install_started=True, installation=result(work / "vbcable-install.log"),
        device_ids=[INSTANCE], device_status=[deepcopy(owner["device_status"])], ownership=owner, error=None)
    runtime["render_capture"] = dict(schema=1, backend="wasapi-loopback",
        selection_policy="owned-speakers-v1", endpoint=dict(
        endpoint_id="{0.0.0.00000000}.{literal-owned-endpoint}", adapter_device_id=r"\\?\ROOT#MEDIA#0001#topology",
        adapter_instance_id=INSTANCE, state=1, data_flow="eRender", connector_count=1))
    return runtime


class VbCableReceiptTests(unittest.TestCase):
    def assert_rejected(self, runtime):
        with self.assertRaises((AssertionError, KeyError, TypeError, ValueError)):
            reader.validate_runtime_receipt(runtime)

    def test_complete_synthetic_contract_is_admitted_without_executing_a_native_api(self):
        value = receipt()
        reader.validate_runtime_receipt(value)
        self.assertEqual(binding.receipt_endpoint(value), value["render_capture"]["endpoint"])
        self.assertEqual(binding.receipt_selection_policy(value), "owned-speakers-v1")
        with patch.object(reader, "render_capture_support", return_value=binding):
            capture = reader.create_render_capture(value, Path("unused.wav"))
        self.assertIsInstance(capture, binding.OwnedWasapiCapture)
        self.assertEqual(capture.selection_policy, "owned-speakers-v1")
        audio = value["audio_endpoint"]
        self.assertEqual({row["name"] for row in audio["ownership"]["package"]["files"]},
                         {cable.INF, cable.CAT, cable.SYS})
        self.assertIn(cable.ARM, {row["name"] for row in audio["files"]})
        self.assertEqual([row["file"] for row in audio["kernel_verifications"]],
                         [cable.CAT, cable.INF, cable.SYS, cable.ARM])

    def test_producer_and_consumer_pin_the_same_complete_declared_source_closure(self):
        source = (ROOT / "scripts/vbcable_audio.ps1").read_text(encoding="utf-8")
        block = source.split("function Get-VbCablePins {", 1)[1].split("\nfunction ", 1)[0]
        actual = {name: (int(size), digest) for name, size, digest in
                  re.findall(r"'([^']+)'\s*=\s*@\((\d+), '([0-9a-f]{64})'\)", block)}
        self.assertEqual(actual, cable.PINS)
        self.assertIn(cable.ARCHIVE_URL, source)
        self.assertIn(cable.ARCHIVE_SHA256, source)

    def test_original_scream_contract_and_absent_selection_still_work(self):
        value = old.RuntimePinTests().receipt()
        reader.validate_runtime_receipt(value)
        self.assertIsNone(binding.receipt_endpoint(value))
        with patch.object(reader, "render_capture_support", return_value=binding):
            self.assertIsInstance(reader.create_render_capture(value, Path("unused.wav")), reader.LoopbackPcmCapture)

    def test_missing_wasapi_cannot_reach_udp_even_when_factory_is_called_directly(self):
        value = receipt()
        del value["render_capture"]
        self.assert_rejected(value)
        with patch.object(reader, "render_capture_support", return_value=binding), \
             patch.object(reader, "LoopbackPcmCapture") as udp:
            with self.assertRaisesRegex(AssertionError, "WASAPI"):
                reader.create_render_capture(value, Path("unused.wav"))
        udp.assert_not_called()

    def test_present_malformed_or_foreign_selection_never_falls_back(self):
        changes = (None, {}, dict(schema=1, backend="udp", endpoint=receipt()["render_capture"]["endpoint"]))
        for selected in changes:
            value = receipt()
            value["render_capture"] = selected
            with self.subTest(selected=selected):
                self.assert_rejected(value)
        value = receipt()
        value["render_capture"]["endpoint"]["adapter_instance_id"] = r"ROOT\MEDIA\0002"
        self.assert_rejected(value)
        for policy in (None, "", False, "default", "owned-speakers-v2"):
            value = receipt()
            value["render_capture"]["selection_policy"] = policy
            with self.subTest(policy=policy):
                self.assert_rejected(value)
                with patch.object(reader, "render_capture_support", return_value=binding), \
                        patch.object(binding, "_load_script") as native, \
                        self.assertRaises(AssertionError):
                    reader.create_render_capture(value, Path("unused.wav"))
                native.assert_not_called()
        value = receipt()
        del value["render_capture"]["selection_policy"]
        self.assert_rejected(value)


    def test_archive_source_and_all_declared_members_are_required(self):
        for field, changed in (("source", "https://example.test/cable.zip"),
                               ("bytes", cable.ARCHIVE_BYTES + 1), ("sha256", "0" * 64)):
            value = receipt()
            if field == "source":
                value["audio_endpoint"]["archive"][field] = changed
            else:
                value["audio_endpoint"]["archive"]["file"][field] = changed
            with self.subTest(field=field):
                self.assert_rejected(value)
        for member in (cable.INF, cable.CAT, cable.SYS, cable.ARM, cable.README):
            value = receipt()
            value["audio_endpoint"]["files"] = [row for row in value["audio_endpoint"]["files"] if row["name"] != member]
            with self.subTest(member=member):
                self.assert_rejected(value)

    def test_full_inventory_and_nonexecuted_license_material_cannot_be_omitted_or_aliased(self):
        for change in ("missing", "duplicate", "traversal", "oversize", "license"):
            value = receipt()
            rows = value["audio_endpoint"]["package_inventory"]
            if change == "missing":
                rows.pop()
            elif change == "duplicate":
                rows[-1] = deepcopy(rows[0])
            elif change == "traversal":
                rows[-1]["name"] = "../outside"
            elif change == "oversize":
                rows[-1]["bytes"] = 16 * 1024 * 1024 + 1
            else:
                next(row for row in rows if row["name"] == cable.README)["sha256"] = "0" * 64
            with self.subTest(change=change):
                self.assert_rejected(value)

    def test_current_attempt_initial_absence_and_unchanged_policy_are_mandatory(self):
        fields = dict(schema=True, status="INSPECTED", source_commit="unknown", initial_state="PRESENT",
                      capture_backend="udp", signing_policy="TESTSIGNING", trust_store_changes="ADDED",
                      default_audio_route_changes="CHANGED", physical_hearing="PASS", run_id="other",
                      run_attempt="2", install_started=False, kernel_policy_status="NOT_RUN")
        for key, replacement in fields.items():
            value = receipt()
            value["audio_endpoint"][key] = replacement
            with self.subTest(field=key):
                self.assert_rejected(value)
        value = receipt()
        value["audio_endpoint"]["destination"] = "127.0.0.1:4010"
        self.assert_rejected(value)

    def test_each_kernel_verdict_must_be_present_ordered_and_have_actual_zero_exit(self):
        for index in range(4):
            for replacement in (None, {"status": "PASS"}, True, 1, -1):
                value = receipt()
                if type(replacement) is int or replacement is True:
                    value["audio_endpoint"]["kernel_verifications"][index]["result"]["exit_code"] = replacement
                else:
                    value["audio_endpoint"]["kernel_verifications"][index] = replacement
                with self.subTest(index=index, replacement=replacement):
                    self.assert_rejected(value)
        for change in ("missing", "duplicate"):
            value = receipt()
            rows = value["audio_endpoint"]["kernel_verifications"]
            if change == "missing":
                rows.pop()
            else:
                rows[-1] = deepcopy(rows[-2])
            with self.subTest(change=change):
                self.assert_rejected(value)

    def test_ordinary_kernel_policy_catalog_and_actual_arguments_cannot_be_weakened(self):
        for change in ("kp", "os", "catalog", "member", "log", "empty_log",
                       "standalone_os", "standalone_old_arguments", "standalone_authenticode",
                       "member_old_arguments", "member_missing_policy_record",
                       "host_missing", "host_malformed", "target_claim", "scope"):
            value = receipt()
            audio = value["audio_endpoint"]
            row = audio["kernel_verifications"][2]
            if change == "kp":
                row["arguments"].remove("/kp")
            elif change == "os":
                row["os_policy"] = "2:10.0.12345"
            elif change == "catalog":
                row["arguments"][3] = "/pa"
            elif change == "member":
                row["file_evidence"]["sha256"] = "0" * 64
            elif change == "log":
                row["result"]["stdout"]["path"] = r"C:\unowned\kernel.log"
            elif change == "empty_log":
                row["result"]["stdout"]["bytes"] = 0
            elif change.startswith("standalone"):
                row = audio["kernel_verifications"][0]
                if change == "standalone_os":
                    row["os_policy"] = "2:10.0.26100"
                elif change == "standalone_old_arguments":
                    row["arguments"][3:3] = ["/o", "2:10.0.26100"]
                else:
                    row["arguments"][1] = "/pa"
            elif change == "member_old_arguments":
                row["arguments"][3:3] = ["/o", "2:10.0.26100"]
            elif change == "member_missing_policy_record":
                del row["os_policy"]
            elif change == "host_missing":
                del audio["host_os_version"]
            elif change == "host_malformed":
                audio["host_os_version"] = "unobserved"
            elif change == "target_claim":
                audio["explicit_os_target_qualification"] = "PASS"
            else:
                audio["kernel_verification_scope"] = "AUTHENTICODE_ONLY"
            with self.subTest(change=change):
                self.assert_rejected(value)

    def test_no_status_flag_can_replace_current_source_family_settlement(self):
        for change in ("missing", "pending", "foreign_source", "missing_module", "foreign_receipt"):
            value = receipt()
            record = value["audio_endpoint"]["kernel_verifications"][0]["result"]
            if change == "missing":
                del record["owner"]
            elif change == "pending":
                record["owner"]["owned_family_cleanup"] = "PENDING"
            elif change == "foreign_source":
                record["owner"]["source_commit"] = "2" * 40
            elif change == "missing_module":
                record["owner"]["source_files"].pop()
            else:
                record["owner"]["receipt"]["path"] = r"C:\unowned\process.json"
            with self.subTest(change=change):
                self.assert_rejected(value)

    def test_each_signed_binary_and_installed_sdk_identity_remain_required(self):
        for index in range(3):
            value = receipt()
            value["audio_endpoint"]["signatures"][index]["status"] = "UnknownError"
            with self.subTest(signature=index):
                self.assert_rejected(value)
        for field, replacement in (("path", r"C:\arbitrary\signtool.exe"),
                                   ("machine", "x86"), ("original_filename", "other.exe"),
                                   ("sha256", "bad"), ("bytes", True)):
            value = receipt()
            value["audio_endpoint"]["signtool"][field] = replacement
            with self.subTest(field=field):
                self.assert_rejected(value)
        value = receipt()
        value["audio_endpoint"]["signtool"]["signature"]["organization"] = "Synthetic attacker"
        self.assert_rejected(value)

    def test_all_native_device_service_software_key_and_image_fields_are_binding(self):
        fields = dict(device_id=r"ROOT\MEDIA\*", hardware_ids=["VBAudioVACWDM-alias"],
                      service="Scream", class_guid="{00000000-0000-0000-0000-000000000000}",
                      driver_key=r"{4d36e96c-e325-11ce-bfc1-08002be10318}\0004\other",
                      driver_version="3.5.1.0", service_type=True, service_start=2,
                      service_error_control=0, driver_state="Stopped",
                      service_image=r"C:\Windows\System32\drivers\vbaudio_cable64_win10.sys",
                      service_image_raw=r"C:\unowned\vbaudio_cable64_win10.sys")
        for field, replacement in fields.items():
            value = receipt()
            value["audio_endpoint"]["ownership"][field] = replacement
            with self.subTest(field=field):
                self.assert_rejected(value)
        for field, replacement in (("published_inf", "oem*.inf"), ("provider", "other"),
                                   ("version", "3.5.1.0"), ("original_inf", r"C:\elsewhere\vbMmeCable64_win10.inf")):
            value = receipt()
            value["audio_endpoint"]["ownership"]["package"][field] = replacement
            with self.subTest(package=field):
                self.assert_rejected(value)

    def test_driverstore_closure_health_and_original_inventory_are_independent_checks(self):
        for change in ("sys_missing", "inf_missing", "cat_missing", "duplicate", "arm_substitute",
                       "arm_extra", "sys_changed", "unhealthy", "bool_health", "preexisting", "foreign_state"):
            value = receipt()
            audio = value["audio_endpoint"]
            owner = audio["ownership"]
            files = owner["package"]["files"]
            if change in ("sys_missing", "inf_missing", "cat_missing"):
                missing = {"sys_missing": cable.SYS, "inf_missing": cable.INF, "cat_missing": cable.CAT}[change]
                owner["package"]["files"] = [row for row in files if row["name"] != missing]
            elif change == "duplicate":
                files[-1] = deepcopy(files[0])
            elif change in ("arm_substitute", "arm_extra"):
                arm = dict(name=cable.ARM, file=observed_file(
                    PureWindowsPath(owner["package"]["original_inf"]).parent / cable.ARM, cable.PINS[cable.ARM]))
                if change == "arm_substitute":
                    files[2] = arm
                else:
                    files.append(arm)
            elif change == "sys_changed":
                files[2]["file"]["sha256"] = "0" * 64
            elif change in ("unhealthy", "bool_health"):
                owner["device_status"]["ConfigManagerErrorCode"] = True if change == "bool_health" else 10
                audio["device_status"] = [deepcopy(owner["device_status"])]
            elif change == "preexisting":
                audio["initial_device_ids"].append(INSTANCE)
            else:
                audio["device_status"][0]["PNPDeviceID"] = r"ROOT\MEDIA\0002"
            with self.subTest(change=change):
                self.assert_rejected(value)

    def test_installation_nonzero_reboot_and_status_only_results_cannot_be_admitted(self):
        for replacement in ({"status": "PASS"}, None, {"exit_code": 0}):
            value = receipt()
            value["audio_endpoint"]["installation"] = replacement
            with self.subTest(replacement=replacement):
                self.assert_rejected(value)
        for code in (1, 3010, True):
            value = receipt()
            value["audio_endpoint"]["installation"]["exit_code"] = code
            with self.subTest(code=code):
                self.assert_rejected(value)

    def test_device_image_accepts_only_exact_ordinary_windows_path_forms(self):
        for raw in (r"\??\C:\Windows\System32\DriverStore\FileRepository\vbmmecable64_win10.inf_amd64_0123456789abcdef\vbaudio_cable64_win10.sys",
                    r"%SystemRoot%\System32\DriverStore\FileRepository\vbmmecable64_win10.inf_amd64_0123456789abcdef\vbaudio_cable64_win10.sys",
                    r"System32\DriverStore\FileRepository\vbmmecable64_win10.inf_amd64_0123456789abcdef\vbaudio_cable64_win10.sys"):
            value = receipt()
            value["audio_endpoint"]["ownership"]["service_image_raw"] = raw
            with self.subTest(raw=raw):
                reader.validate_runtime_receipt(value)


class VbCableActualFileTests(unittest.TestCase):
    def test_real_file_change_and_link_cannot_reuse_an_old_file_observation(self):
        with TemporaryDirectory() as temporary:
            # The positive fixture must satisfy the canonical-path contract;
            # the explicit ".." alias below remains deliberately unnormalized.
            root = Path(temporary).resolve(strict=True)
            target = root / "original.sys"
            target.write_bytes(b"synthetic current-file fixture")
            observation = dict(path=str(target), bytes=target.stat().st_size,
                               sha256=sha256(target.read_bytes()).hexdigest())
            cable.actual_file(observation)
            target.write_bytes(b"changed current-file fixture")
            with self.assertRaisesRegex(AssertionError, "bytes differ"):
                cable.actual_file(observation)
            nested = root / "nested"
            nested.mkdir()
            alias = nested / ".." / "original.sys"
            changed = dict(path=str(alias), bytes=target.stat().st_size, sha256=sha256(target.read_bytes()).hexdigest())
            with self.assertRaisesRegex(AssertionError, "link"):
                cable.actual_file(changed)

    def test_current_runner_policy_is_checked_before_any_recorded_file_is_admitted(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            work = root / "owned"
            windows = root / "Windows"
            work.mkdir()
            windows.mkdir()
            audio = receipt()["audio_endpoint"]
            audio["work_directory"] = str(work)
            audio["windows_directory"] = str(windows)
            with patch.object(cable, "actual_file") as readback:
                with self.assertRaisesRegex(AssertionError, "running Windows host"):
                    cable.validate_files(audio, root, windows, r"C:\Program Files (x86)", "2:10.0.12345")
            readback.assert_not_called()

    def test_full_archive_and_member_readback_rejects_changed_retained_material(self):
        # Only the installed Windows SDK file is a native boundary stub. All
        # package, DriverStore, archive and command-log bytes below are real
        # temporary files. This does not qualify any signature or installation.
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            work = root / "owned"
            windows = root / "Windows"
            package = work / "audio" / "package"
            installed = windows / "store"
            package.mkdir(parents=True)
            installed.mkdir(parents=True)
            audio = receipt()["audio_endpoint"]
            audio["work_directory"] = str(work)
            audio["windows_directory"] = str(windows)
            def write(location, payload):
                location.parent.mkdir(parents=True, exist_ok=True)
                location.write_bytes(payload)
                return dict(path=str(location), bytes=len(payload), sha256=sha256(payload).hexdigest())
            payloads = {row["name"]: ("retained " + row["name"]).encode("utf-8") for row in audio["package_inventory"]}
            audio["package_inventory"] = [dict(name=name, bytes=len(payload), sha256=sha256(payload).hexdigest())
                                          for name, payload in payloads.items()]
            for name, payload in payloads.items():
                write(package / name, payload)
            for row in audio["files"]:
                row["file"] = write(package / row["name"], payloads[row["name"]])
            for row in audio["ownership"]["package"]["files"]:
                row["file"] = write(installed / row["name"], payloads[row["name"]])
            audio["ownership"]["package"]["published_file"] = write(windows / "INF/oem42.inf", payloads[cable.INF])
            for index, row in enumerate(audio["kernel_verifications"]):
                row["result"]["stdout"] = write(work / f"vbcable-kernel-{index}.log", b"synthetic recorded verifier output")
                row["result"]["stderr"] = write(work / f"vbcable-kernel-{index}.log.stderr", b"")
            audio["installation"]["stdout"] = write(work / "vbcable-install.log", b"synthetic recorded install output")
            audio["installation"]["stderr"] = write(work / "vbcable-install.log.stderr", b"")
            archive_path = work / "audio/VBCABLE_Driver_Pack46.zip"
            with zipfile.ZipFile(archive_path, "x") as archive:
                for name, payload in payloads.items():
                    archive.writestr(name, payload)
            audio["archive"]["file"] = dict(path=str(archive_path), bytes=archive_path.stat().st_size,
                                            sha256=sha256(archive_path.read_bytes()).hexdigest())
            commands = [(row["result"], audio["signtool"]["path"], row["arguments"])
                        for row in audio["kernel_verifications"]]
            commands.append((audio["installation"], audio["devcon"]["used"]["path"],
                             ["install", str(PureWindowsPath(str(work)) / "audio" / "package" / cable.INF),
                              "VBAudioVACWDM"]))
            for outcome, executable, arguments in commands:
                owner = outcome["owner"]
                log = outcome["stdout"]["path"]
                command_request = dict(schema=1, source_commit=audio["source_commit"],
                    executable=executable, arguments=arguments, work_directory=str(work),
                    log_path=log, timeout=30)
                owner["request"] = write(Path(log + ".request.json"),
                    json.dumps(command_request).encode("utf-8"))
                completion = dict(schema=1, kind="carr-owned-prerequisite-command", status="COMPLETE",
                    source_commit=owner["source_commit"], script_sha256=owner["script_sha256"],
                    source_files=owner["source_files"], owned_family_cleanup="SETTLED",
                    request_sha256=owner["request"]["sha256"], exit_code=outcome["exit_code"],
                    stdout=outcome["stdout"], stderr=outcome["stderr"])
                owner["receipt"] = write(Path(log + ".process.json"), json.dumps(completion).encode("utf-8"))
            actual = cable.actual_file
            def readback(record):
                if record["path"] != audio["signtool"]["path"]:
                    actual(record)
            with patch.object(cable, "actual_file", side_effect=readback):
                cable.validate_files(audio, root, windows, r"C:\Program Files (x86)", "2:10.0.26100")
                retained = package / cable.README
                retained.write_bytes(b"replaced license")
                with self.assertRaisesRegex(AssertionError, "bytes differ"):
                    cable.validate_files(audio, root, windows, r"C:\Program Files (x86)", "2:10.0.26100")
                retained.write_bytes(payloads[cable.README])
                audio["package_inventory"][-1]["sha256"] = "0" * 64
                with self.assertRaisesRegex(AssertionError, "original archive"):
                    cable.validate_files(audio, root, windows, r"C:\Program Files (x86)", "2:10.0.26100")


if __name__ == "__main__":
    unittest.main()
