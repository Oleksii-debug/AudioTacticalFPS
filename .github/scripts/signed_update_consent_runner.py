"""Observe only the two actual CA prompts of the owned installed-update driver.

The original PowerShell driver performs installation, both actual GUI locales,
and its original certificate/firewall finally. This observer supplies native
input only after the exact source-bound add/remove phase and certificate prompt.
"""
from __future__ import annotations

import argparse
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import re
import runpy
import stat
import sys
import time
import traceback
import unittest

PRODUCT_SHA = "c5119c4ba3cf4dc605b7dc569ca785f0b16b4222"
PRODUCT_TREE = "749810016d73521acf99aba47a0f6c50622023f4"
CA_HELPER = "2c3d6c386202d0ea73ee6dc564d21eee8b93c06f"
PLATFORM = "fe54f7e1ffbb864e3378a92885afcd0e94eccecf"
NATIVE_SECONDS = 1170  # Reserve owned-family cleanup inside the original 20-minute step.
MAX_OUTPUT = 16 * 1024**2
PHASE_SECONDS = {"add": 35, "remove": 20}
CONSENT = None


def require(value, message):
    if not value:
        raise ValueError(message)


def load_consent(root):
    path = Path(root) / ".github/scripts/current_user_ca_observation.py"
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and not getattr(before, "st_file_attributes", 0) & 1024
            and before.st_size <= 256 * 1024, "Use the fixed ordinary consent helper.")
    raw = path.read_bytes()
    require(len(raw) == before.st_size
            and sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest() == CA_HELPER,
            "The already native-qualified consent implementation changed.")
    namespace = {"__name__": "signed_update_owned_consent", "__file__": str(path)}
    exec(compile(raw, str(path), "exec"), namespace)
    return namespace


def program_paths(work):
    bundle = Path(work) / "bundle"
    return [os.path.normcase(os.path.abspath(bundle / name)) for name in (
        "runtime/python.exe", "runtime/pythonw.exe", ".venv/Scripts/python.exe", ".venv/Scripts/pythonw.exe")]


def checked_platform(value, work):
    require(type(value) is dict and set(value) == {"rules", "programs", "original_profiles"},
            "The original platform restoration record has changed.")
    rules, programs, profiles = value["rules"], value["programs"], value["original_profiles"]
    require(type(rules) is list and len(rules) == len(set(rules)) == 4
            and all(type(name) is str and re.fullmatch("resonance-update-native-[0-9a-f]{32}", name) for name in rules),
            "Only the four exact new owned rules may be restored.")
    require(type(programs) is list and len(programs) == 4
            and [os.path.normcase(os.path.abspath(name)) for name in programs] == program_paths(work),
            "A platform phase names another application interpreter.")
    require(type(profiles) is list and len(profiles) == 3
            and all(type(row) is dict and set(row) == {"name", "enabled"} for row in profiles)
            and {row["name"] for row in profiles} == {"Domain", "Private", "Public"}
            and all(row["enabled"] in ("True", "False", "NotConfigured") for row in profiles),
            "The complete original persistent profile states are required.")
    return value


def read_phase(path, mode, phase, pid, expected, work, tooling, fixture_sha256):
    raw = CONSENT["ordinary_bytes"](path, 256 * 1024)
    value = json.loads(raw)
    CONSENT["child_receipt"](value, mode, pid, expected)
    require(value.get("source_commit") == PRODUCT_SHA and value.get("source_tree") == PRODUCT_TREE
            and value.get("tooling_commit") == tooling and value.get("fixture_sha256") == fixture_sha256
            and value.get("platform_script_blob") == PLATFORM,
            "The native phase does not belong to this exact owned platform driver.")
    require(value.get("status") == ("STARTED" if phase == "start" else "PASS"),
            "The native phase has not completed its declared operation.")
    baseline = CONSENT["retained_baseline"](Path(work) / "evidence/ca/baseline.json",
                                           value.get("baseline_sha256"), expected)
    original = CONSENT["roots"](baseline["roots"])
    augmented = sorted(original + [(expected["tls_thumbprint"], expected["tls_der_sha256"])])
    require(CONSENT["roots"](value["before"]) == (original if mode == "add" else augmented),
            "The native phase did not start with the exact original certificate inventory.")
    if phase == "start":
        require(value.get("after") is None, "A starting phase cannot invent its final inventory.")
    else:
        require(CONSENT["roots"](value["after"]) == (augmented if mode == "add" else original),
                "The native phase changed an unrelated certificate.")
    checked_platform(value.get("platform"), work)
    return value, sha256(raw).hexdigest()


def operation_row(mode, pid):
    return {"mode": mode, "pid": pid, "keys": [], "status": "WAITING",
            "first_observed": None, "last_prompt_refusal": None}


def observe_phase(mode, row, observed, expected, keyboard, wx, now, deadline, step):
    require(now < deadline, "The original bounded native certificate " + mode + " deadline expired.")
    CONSENT["record_observation"](row, observed)
    try:
        choices = CONSENT["admitted_prompt"](observed, row["pid"], expected["tls_thumbprint"],
                                             mode, initial=(step == 0))
        require(not observed.get("descendant_error"), "The complete native warning could not be read.")
        require(step != 0 or observed["focus"] == choices["no"],
                "First observe the actual default No before the owned choice navigation.")
    except (OSError, ValueError, KeyError, TypeError) as error:
        row["last_prompt_refusal"] = type(error).__name__ + ": " + str(error)[:2048]
        return step
    return CONSENT["advance_consent"](row, observed, choices, step,
                                      expected["tls_thumbprint"], keyboard, wx)


def full_result(path, expected, baseline):
    raw = CONSENT["ordinary_bytes"](path, 256 * 1024)
    value = json.loads(raw)
    require(value.get("schema") == "resonance-installed-signed-update-platform/1"
            and value.get("status") == "PASS"
            and value.get("source_commit") == PRODUCT_SHA and value.get("source_tree") == PRODUCT_TREE
            and value.get("owner_authority") == "EXPLICIT_SYNTHETIC_PROFILE"
            and value.get("live_publisher") == "NOT_QUALIFIED"
            and value.get("production_update_activation") == "NOT_RUN"
            and value.get("cleanup_errors") == []
            and value.get("policy_cleanup", {}).get("status") == "PASS"
            and set(value.get("locales", {})) == {"en", "uk"}
            and all(row.get("status") == "PASS" for row in value["locales"].values()),
            "The complete original installed native platform gate did not pass.")
    certificate = value.get("current_user_certificate", {})
    require(certificate.get("added") is True and certificate.get("store") == "CurrentUser/Root"
            and certificate.get("thumbprint") == expected["tls_thumbprint"]
            and certificate.get("sha256") == expected["tls_der_sha256"]
            and CONSENT["roots"](certificate.get("original")) == CONSENT["roots"](baseline["roots"])
            and CONSENT["roots"](certificate.get("restored")) == CONSENT["roots"](baseline["roots"]),
            "The complete original certificate inventory was not restored.")
    return {"sha256": sha256(raw).hexdigest(), "bytes": len(raw), "status": "PASS",
            "locales": value["locales"], "root_cleanup": "PASS", "policy_cleanup": "PASS"}


def main(args):
    require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 9)
            and sys.flags.isolated and sys.flags.utf8_mode and sys.dont_write_bytecode,
            "Use the isolated UTF-8 control host; the GUI retains its full-f317 host.")
    product = args.product.resolve(strict=True)
    tooling = args.tooling.resolve(strict=True)
    work = args.work.resolve(strict=True)
    evidence = work / "evidence"
    ca = evidence / "ca"
    ca.mkdir()
    ca_identity = ca.stat()
    report = {"schema": "resonance-installed-update-native-consent/1", "status": "FAIL",
        "source_commit": PRODUCT_SHA, "source_tree": PRODUCT_TREE,
        "tooling_commit": os.environ["GITHUB_SHA"], "fixture_sha256": args.fixture_sha256,
        "consent_helper_blob": CA_HELPER, "platform_blob": PLATFORM,
        "operations": [], "owned_cleanup": "NOT_CONFIRMED", "root_cleanup": "NOT_CONFIRMED",
        "first_error": None, "cleanup_errors": [], "installed_update_ui": "NOT_RUN",
        "public_publisher": "NOT_ATTESTED"}
    report_path = ca / "qualification.json"
    def persist():
        require(os.path.samestat(ca_identity, ca.stat()), "The owned evidence directory changed.")
        raw = (json.dumps(report, sort_keys=True, ensure_ascii=True, indent=2) + "\n").encode()
        require(len(raw) <= 256 * 1024, "The complete native consent receipt is too large.")
        if report_path.exists():
            CONSENT["ordinary_bytes"](report_path, 256 * 1024)
        report_path.write_bytes(raw)
    persist()
    sys.path[:0] = [str(product / "src"), str(product)]
    CONSENT["source"](product / "src/carr_library/audio/capture_process.py", CONSENT["OWNER_BLOB"])
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process
    native_source = CONSENT["source"](product / "scripts/windows_local_companion_gui_smoke.py", CONSENT["UTILITY_BLOB"])
    native_module = {"__name__": "signed_update_native_support",
                     "__file__": str(product / "scripts/windows_local_companion_gui_smoke.py")}
    exec(compile(native_source, native_module["__file__"], "exec"), native_module)
    fixture = work / "synthetic-authority"
    fixture_raw = CONSENT["ordinary_bytes"](fixture / "fixture.json")
    require(re.fullmatch("[0-9a-f]{64}", args.fixture_sha256)
            and sha256(fixture_raw).hexdigest() == args.fixture_sha256,
            "The original source-bound synthetic fixture changed.")
    fixed_fixture = tooling / "carr-library/scripts/signed_update_native_fixture.py"
    CONSENT["source"](fixed_fixture, CONSENT["FIXTURE_BLOB"])
    expected = runpy.run_path(str(fixed_fixture), run_name="signed_update_fixture")["read_state"](fixture)
    CONSENT["inspect_certificate"](fixture, expected)
    require((expected["source_commit"], expected["source_tree"]) == (PRODUCT_SHA, PRODUCT_TREE),
            "The actual CA belongs to another product.")
    platform = tooling / ".github/scripts/invoke-signed-update-native.ps1"
    CONSENT["source"](platform, PLATFORM)
    require(os.environ.get("PLATFORM_BLOB") == PLATFORM, "The workflow's platform input differs.")
    powershell = args.powershell.resolve(strict=True)
    require(powershell.name.lower() == "pwsh.exe" and powershell.is_file(), "Use the exact existing native PowerShell host.")
    import wx
    app = wx.App(False)
    native, keyboard = native_module["NativeWindows"](), wx.UIActionSimulator()
    process = None
    primary = None
    begun = time.monotonic()
    phase_state = {}
    out_path, err_path = ca / "platform.stdout.txt", ca / "platform.stderr.txt"
    try:
        with out_path.open("xb") as out, err_path.open("xb") as err:
            command = [str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive",
                "-File", str(platform), "-Work", str(work), "-Product", str(product),
                "-Tooling", str(tooling / "carr-library"), "-FixtureSha256", args.fixture_sha256]
            process = start_owned_process(command, cwd=str(product), stdout=out, stderr=err)
            report["pid"] = process.pid
            persist()
            while process.poll() is None:
                require(time.monotonic() - begun < NATIVE_SECONDS,
                        "The original native step is ending; reserve time for owned cleanup.")
                require(out_path.stat().st_size + err_path.stat().st_size <= MAX_OUTPUT,
                        "The bounded original platform diagnostics are full.")
                for mode in ("add", "remove"):
                    if mode in phase_state and phase_state[mode]["row"]["status"] == "PASS":
                        continue
                    start_path, done_path = ca / (mode + "-start.json"), ca / (mode + "-done.json")
                    if not start_path.exists():
                        continue
                    start, start_hash = read_phase(start_path, mode, "start", process.pid, expected,
                                                  work, report["tooling_commit"], args.fixture_sha256)
                    if mode not in phase_state:
                        if mode == "remove":
                            require("add" in phase_state and phase_state["add"]["row"].get("status") == "PASS",
                                    "Removal cannot precede the actual observed complete add.")
                        row = operation_row(mode, process.pid)
                        row.update(first_observed=time.monotonic(), phase_sha256=start_hash,
                                   baseline_sha256=start["baseline_sha256"])
                        phase_state[mode] = {"row": row, "step": 0, "phase": start}
                        report["operations"].append(row)
                        persist()
                    state, row = phase_state[mode], phase_state[mode]["row"]
                    require(row["phase_sha256"] == start_hash, "The retained native start phase changed.")
                    if row["status"] == "PASS":
                        continue
                    if done_path.exists():
                        done, done_hash = read_phase(done_path, mode, "done", process.pid, expected,
                                                    work, report["tooling_commit"], args.fixture_sha256)
                        require(state["step"] == 2 and type(row.get("consent")) is dict,
                                "Native store success does not substitute for actual observed consent.")
                        require(done["platform"] == start["platform"]
                                and done["baseline_sha256"] == start["baseline_sha256"],
                                "The native phase changed its original restoration authority.")
                        row.update(status="PASS", completion_sha256=done_hash)
                        persist()
                        continue
                    if state["step"] < 2:
                        require(process.poll() is None, "The owned native platform ended before input.")
                        observed = CONSENT["snapshot"](native, process.pid)
                        state["step"] = observe_phase(mode, row, observed, expected, keyboard, wx,
                            time.monotonic(), row["first_observed"] + PHASE_SECONDS[mode], state["step"])
                    else:
                        require(time.monotonic() < row["first_observed"] + PHASE_SECONDS[mode],
                                "The original native certificate operation has not returned.")
                    persist()
                wx.YieldIfNeeded()
                time.sleep(.02)
            report["exit_code"] = process.returncode
            require(process.returncode == 0, "The original installed native platform driver failed.")
            # The last complete phase may have been committed immediately before process exit.
            for mode in ("add", "remove"):
                require(mode in phase_state, "The actual owned certificate phase was not observed.")
                state, row = phase_state[mode], phase_state[mode]["row"]
                _start, start_hash = read_phase(ca / (mode + "-start.json"), mode, "start", process.pid,
                    expected, work, report["tooling_commit"], args.fixture_sha256)
                require(start_hash == row["phase_sha256"], "The original admitted start phase changed.")
                done, done_hash = read_phase(ca / (mode + "-done.json"), mode, "done", process.pid,
                    expected, work, report["tooling_commit"], args.fixture_sha256)
                require(state["step"] == 2 and type(row.get("consent")) is dict
                        and done["platform"] == state["phase"]["platform"]
                        and done["baseline_sha256"] == row["baseline_sha256"],
                        "Final native phase or actual consent differs.")
                row.update(status="PASS", completion_sha256=done_hash)
            baseline_hash = phase_state["add"]["row"]["baseline_sha256"]
            baseline = CONSENT["retained_baseline"](ca / "baseline.json", baseline_hash, expected)
            report["platform"] = full_result(evidence / "native-platform.json", expected, baseline)
            report.update(root_cleanup="PASS", installed_update_ui="PASS",
                          baseline_sha256=baseline_hash, status="PASS")
    except BaseException as error:
        primary = error
        report["first_error"] = type(error).__name__ + ": " + str(error)[:4096]
        report["traceback"] = traceback.format_exc()[-8192:]
        report["status"] = "FAIL"
    finally:
        if process is not None:
            try:
                stop_owned_process(process)
                require(process.poll() is not None and getattr(process, "_carr_family_quiescent", False),
                        "The original platform family has not stopped.")
                report["owned_cleanup"] = "PASS"
            except BaseException as error:
                report["status"] = "FAIL"
                report["cleanup_errors"].append(type(error).__name__ + ": " + str(error)[:2048])
                if primary is not None:
                    primary.add_note("Original native platform cleanup: " + str(error)[:2048])
        try:
            CONSENT["source"](platform, PLATFORM)
            CONSENT["source"](product / "src/carr_library/audio/capture_process.py", CONSENT["OWNER_BLOB"])
        except BaseException as error:
            report["status"] = "FAIL"
            report["cleanup_errors"].append("Retained source: " + str(error)[:2048])
        report["elapsed"] = time.monotonic() - begun
        persist()
    print(json.dumps({"status": report["status"], "first_error": report["first_error"],
                      "owned_cleanup": report["owned_cleanup"], "root_cleanup": report["root_cleanup"]}))
    return 0 if report["status"] == "PASS" else 1


def cleanup_request(args):
    """Admit only the already observed owned phase; this function cannot add trust."""
    work = args.work.resolve(strict=True)
    ca = work / "evidence/ca"
    raw_fixture = CONSENT["ordinary_bytes"](work / "synthetic-authority/fixture.json")
    require(sha256(raw_fixture).hexdigest() == args.fixture_sha256, "The original fixture receipt changed.")
    expected = json.loads(raw_fixture)
    CONSENT["inspect_certificate"](work / "synthetic-authority", expected)
    report = json.loads(CONSENT["ordinary_bytes"](ca / "qualification.json", 256 * 1024))
    require(report.get("schema") == "resonance-installed-update-native-consent/1"
            and report.get("source_commit") == PRODUCT_SHA and report.get("source_tree") == PRODUCT_TREE
            and report.get("tooling_commit") == os.environ["GITHUB_SHA"]
            and report.get("fixture_sha256") == args.fixture_sha256
            and report.get("platform_blob") == PLATFORM and report.get("consent_helper_blob") == CA_HELPER,
            "Only the original owned platform receipt can authorize independent restoration.")
    phase, checksum = read_phase(ca / "add-start.json", "add", "start", report["pid"], expected,
                                work, report["tooling_commit"], args.fixture_sha256)
    observed = [row for row in report["operations"] if row["mode"] == "add"]
    require(len(observed) == 1 and observed[0].get("phase_sha256") == checksum
            and observed[0].get("baseline_sha256") == phase["baseline_sha256"],
            "Independent restoration needs the originally admitted actual start phase.")
    request = {"schema": "resonance-installed-update-owned-restoration/1",
        "source_commit": PRODUCT_SHA, "source_tree": PRODUCT_TREE,
        "tooling_commit": report["tooling_commit"], "platform_blob": PLATFORM,
        "consent_helper_blob": CA_HELPER, "fixture_sha256": args.fixture_sha256,
        "baseline_sha256": phase["baseline_sha256"], "phase_sha256": checksum,
        "thumbprint": expected["tls_thumbprint"], "der_sha256": expected["tls_der_sha256"],
        "platform": phase["platform"]}
    checksum = CONSENT["write_new"](ca / "cleanup-request.json", request)
    print(json.dumps({"status": "ADMITTED", "cleanup_request_sha256": checksum}))
    return 0


class Contracts(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.work = Path(self.temporary.name)
        (self.work / "evidence/ca").mkdir(parents=True)
        self.expected = {"tls_thumbprint": "AB" * 20, "tls_der_sha256": "1" * 64}
        self.original = [{"thumbprint": "CD" * 20, "sha256": "3" * 64}]
        self.augmented = self.original + [{"thumbprint": "AB" * 20, "sha256": "1" * 64}]
        self.baseline = {"schema": "resonance-owned-current-user-ca-baseline/1",
            "thumbprint": "AB" * 20, "der_sha256": "1" * 64, "roots": self.original}
        self.baseline_path = self.work / "evidence/ca/baseline.json"
        self.baseline_sha = CONSENT["write_new"](self.baseline_path, self.baseline)
        self.platform = {
            "rules": ["resonance-update-native-" + (str(index) * 32) for index in range(4)],
            "programs": program_paths(self.work),
            "original_profiles": [{"name": name, "enabled": enabled} for name, enabled in
                (("Domain", "True"), ("Private", "False"), ("Public", "NotConfigured"))]}

    def phase(self, mode="add", phase="start"):
        return {"schema": "resonance-owned-current-user-ca-child/1",
            "mode": mode, "pid": 321, "scope": "CurrentUser/Root",
            "thumbprint": "AB" * 20, "der_sha256": "1" * 64,
            "subject": "CN=" + CONSENT["SUBJECT"],
            "before": self.original if mode == "add" else self.augmented,
            "after": None if phase == "start" else (self.augmented if mode == "add" else self.original),
            "status": "STARTED" if phase == "start" else "PASS",
            "source_commit": PRODUCT_SHA, "source_tree": PRODUCT_TREE, "tooling_commit": "2" * 40,
            "fixture_sha256": "4" * 64, "platform_script_blob": PLATFORM,
            "baseline_sha256": self.baseline_sha, "platform": self.platform}

    def read(self, value, mode="add", phase="start", pid=321):
        path = self.work / (mode + "-" + phase + ".json")
        path.write_bytes(json.dumps(value).encode("utf-8"))
        return read_phase(path, mode, phase, pid, self.expected, self.work, "2" * 40, "4" * 64)

    def test_actual_files_bind_both_operation_inventories_to_original_baseline(self):
        for mode in ("add", "remove"):
            for phase in ("start", "done"):
                value = self.phase(mode, phase)
                admitted, checksum = self.read(value, mode, phase)
                self.assertEqual(admitted, value)
                self.assertEqual(len(checksum), 64)
                self.assertEqual(CONSENT["ordinary_bytes"](self.baseline_path),
                    (json.dumps(self.baseline, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode())

    def test_wrong_live_child_identity_is_refused(self):
        with self.assertRaises(ValueError):
            self.read(self.phase(), pid=999)

    def test_other_source_tooling_fixture_or_driver_cannot_supply_phases(self):
        for field in ("source_commit", "source_tree", "tooling_commit", "fixture_sha256", "platform_script_blob"):
            with self.subTest(field=field):
                value = self.phase()
                value[field] = "0" * len(value[field])
                with self.assertRaises(ValueError):
                    self.read(value)

    def test_changed_original_baseline_file_is_not_reaccepted(self):
        self.baseline_path.write_bytes(CONSENT["ordinary_bytes"](self.baseline_path) + b" ")
        with self.assertRaises(ValueError):
            self.read(self.phase())

    def test_unrelated_root_before_the_mutation_is_refused(self):
        value = self.phase()
        value["before"] = []
        with self.assertRaises(ValueError):
            self.read(value)

    def test_unrelated_root_after_the_mutation_is_refused(self):
        value = self.phase("remove", "done")
        value["after"] = self.augmented
        with self.assertRaises(ValueError):
            self.read(value, "remove", "done")

    def test_starting_phase_cannot_claim_its_own_completion(self):
        value = self.phase()
        value["after"] = self.augmented
        with self.assertRaises(ValueError):
            self.read(value)

    def test_incomplete_native_completion_is_refused(self):
        value = self.phase("add", "done")
        value["status"] = "FAIL"
        with self.assertRaises(ValueError):
            self.read(value, "add", "done")

    def test_foreign_or_reordered_interpreter_program_is_refused(self):
        for mode in ("foreign", "reordered"):
            with self.subTest(mode=mode):
                value = self.phase()
                value["platform"] = dict(self.platform, programs=list(self.platform["programs"]))
                if mode == "foreign":
                    value["platform"]["programs"][0] = str(self.work / "unrelated.exe")
                else:
                    value["platform"]["programs"].reverse()
                with self.assertRaises(ValueError):
                    self.read(value)

    def test_existing_or_duplicate_rule_authority_is_refused(self):
        for rules in (["Unrelated-existing-rule"] * 4, [self.platform["rules"][0]] * 4):
            value = self.phase()
            value["platform"] = dict(self.platform, rules=rules)
            with self.assertRaises(ValueError):
                self.read(value)

    def test_missing_or_changed_persistent_profile_state_is_refused(self):
        for profiles in (self.platform["original_profiles"][:2],
                         [{"name": "Domain", "enabled": "invented"}] * 3):
            value = self.phase()
            value["platform"] = dict(self.platform, original_profiles=profiles)
            with self.assertRaises(ValueError):
                self.read(value)

    def test_full_actual_prompt_waits_for_yes_without_repeating_navigation(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        row, observed = operation_row("add", 321), CONSENT["sample_prompt"]()
        keyboard = Mock()
        keyboard.Char.return_value = True
        wx = SimpleNamespace(WXK_TAB=9, MOD_SHIFT=4, WXK_SHIFT=306, WXK_SPACE=32)
        step = 0
        for now in (1, 1.02, 1.04):
            step = observe_phase("add", row, observed, self.expected, keyboard, wx, now, 35, step)
        self.assertEqual(step, 1)
        keyboard.Char.assert_called_once_with(wx.WXK_TAB, wx.MOD_SHIFT)
        observed["focus"] = 701
        self.assertEqual(observe_phase("add", row, observed, self.expected, keyboard, wx, 1.06, 35, step), 2)
        self.assertEqual(keyboard.Char.call_count, 2)
        self.assertEqual(row["consent"]["button"], 701)

    def test_expired_original_phase_deadline_never_sends_another_key(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        row, observed, keyboard = operation_row("remove", 321), CONSENT["sample_prompt"](), Mock()
        with self.assertRaises(ValueError):
            observe_phase("remove", row, observed, self.expected, keyboard, SimpleNamespace(), 20, 20, 1)
        keyboard.Char.assert_not_called()

    def test_platform_pass_requires_complete_original_root_and_both_gui_locales(self):
        certificate = {"added": True, "store": "CurrentUser/Root", "thumbprint": "AB" * 20,
            "sha256": "1" * 64, "original": self.original, "restored": self.original}
        value = {"schema": "resonance-installed-signed-update-platform/1", "status": "PASS",
            "source_commit": PRODUCT_SHA, "source_tree": PRODUCT_TREE,
            "owner_authority": "EXPLICIT_SYNTHETIC_PROFILE", "live_publisher": "NOT_QUALIFIED",
            "production_update_activation": "NOT_RUN", "cleanup_errors": [],
            "policy_cleanup": {"status": "PASS"}, "locales": {"en": {"status": "PASS"}, "uk": {"status": "PASS"}},
            "current_user_certificate": certificate}
        path = self.work / "native-platform.json"
        path.write_bytes(json.dumps(value).encode())
        self.assertEqual(full_result(path, self.expected, self.baseline)["root_cleanup"], "PASS")
        certificate["restored"] = self.augmented
        path.write_bytes(json.dumps(value).encode())
        with self.assertRaises(ValueError):
            full_result(path, self.expected, self.baseline)
        certificate["restored"] = self.original
        value["locales"].pop("uk")
        path.write_bytes(json.dumps(value).encode())
        with self.assertRaises(ValueError):
            full_result(path, self.expected, self.baseline)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ca-tooling", type=Path, required=True)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--cleanup-request", action="store_true")
    for name in ("product", "tooling", "work", "powershell"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--fixture-sha256")
    args = parser.parse_args()
    CONSENT = load_consent(args.ca_tooling.resolve(strict=True))
    if args.self_test:
        result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Contracts))
        print(json.dumps({"tests": result.testsRun, "failures": len(result.failures),
                          "errors": len(result.errors), "skipped": len(result.skipped)}))
        raise SystemExit(0 if result.wasSuccessful() and result.testsRun == 14 and not result.skipped else 1)
    if any(getattr(args, name) is None for name in ("product", "tooling", "work", "powershell", "fixture_sha256")):
        parser.error("The exact existing product, tooling, work, fixture and PowerShell host are required.")
    raise SystemExit(cleanup_request(args) if args.cleanup_request else main(args))
