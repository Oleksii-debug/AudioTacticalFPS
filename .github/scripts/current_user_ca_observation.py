"""Bounded actual CurrentUser Root consent observation for one synthetic CA.

This does not qualify the installed update UI, a public publisher, or TLS
transport. It executes the same X509Store.Add used by the pending native gate,
observes its own actual dialog, and restores the entire original Root inventory.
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
import struct
import sys
import threading
import time
import traceback
import unittest

PRODUCT_SHA = "7c61dc7f2cb20c1d89b816a57cd7427ea6633bf6"
PRODUCT_TREE = "9876c1e935cbf3e73c760da64a07b7027de41523"
UTILITY_BLOB = "2791de9b993ce9ac3f583e5312af509939dabfb9"
FIXTURE_BLOB = "ce885b4e18b40af051f1f2b21642021f1e31ac47"
OWNER_BLOB = "5f51c4c5ae0d1f6a067ce2ba5c690df4cafcaa27"
PS_BLOB = "133afa57ac3fd7e9ea87e2cbb3f8b0afc6a5d4ad"
SUBJECT = "Resonance synthetic local update qualification"
SCOPE = "CurrentUser/Root"
MAXIMUM = 1024**2
MAX_CHILDREN = 128


def ordinary_bytes(path, maximum=MAXIMUM):
    path = Path(path)
    before = path.lstat()
    if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
            or getattr(before, "st_file_attributes", 0) & 1024
            or before.st_size > maximum):
        raise ValueError("Use one bounded ordinary owned file.")
    with path.open("rb") as stream:
        held = os.fstat(stream.fileno())
        raw = stream.read(maximum + 1)
        after = os.fstat(stream.fileno())
    current = path.lstat()
    identity = lambda item: (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns)
    if (identity(before) != identity(held) or identity(held) != identity(after)
            or identity(after) != identity(current) or len(raw) != before.st_size):
        raise ValueError("The owned file changed while reading.")
    return raw


def source(path, blob):
    raw = ordinary_bytes(path, 2 * MAXIMUM)
    if sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest() != blob:
        raise ValueError("An exact reviewed diagnostic source changed.")
    return raw


def write_new(path, value):
    raw = (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode()
    if len(raw) > MAXIMUM:
        raise ValueError("The bounded owned receipt is too large.")
    with Path(path).open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return sha256(raw).hexdigest()


def roots(rows):
    if type(rows) is not list or len(rows) > 4096:
        raise ValueError("A complete bounded root inventory is required.")
    result = []
    for row in rows:
        if (type(row) is not dict or set(row) != {"thumbprint", "sha256"}
                or not re.fullmatch("[0-9A-F]{40}", row["thumbprint"])
                or not re.fullmatch("[0-9a-f]{64}", row["sha256"])):
            raise ValueError("Malformed actual root inventory.")
        result.append((row["thumbprint"], row["sha256"]))
    if len(result) != len(set(result)):
        raise ValueError("Ambiguous duplicate root inventory.")
    return sorted(result)


def child_receipt(value, mode, pid, expected):
    if (type(value) is not dict
            or value.get("schema") != "resonance-owned-current-user-ca-child/1"
            or value.get("mode") != mode or value.get("pid") != pid
            or value.get("scope") != SCOPE
            or value.get("thumbprint") != expected["tls_thumbprint"]
            or value.get("der_sha256") != expected["tls_der_sha256"]
            or value.get("subject") != "CN=" + SUBJECT):
        raise ValueError("The native store receipt has the wrong owned identity.")
    roots(value["before"])
    if value.get("after") is not None:
        roots(value["after"])
    return value



def receipt_summary(path, value):
    """A failed native call may honestly have no after-inventory yet."""
    raw = ordinary_bytes(path)
    return {"file": Path(path).name, "sha256": sha256(raw).hexdigest(),
        "status": value.get("status"), "before_count": len(value["before"]),
        "after_count": None if value["after"] is None else len(value["after"]),
        "native_error": None if value.get("error") is None else str(value["error"])[:4096]}


def retained_baseline(path, expected_sha256, expected):
    """Restore only the previously admitted exact absent-certificate baseline."""
    if not re.fullmatch("[0-9a-f]{64}", expected_sha256 or ""):
        raise ValueError("The independently retained baseline hash is required.")
    raw = ordinary_bytes(path)
    if sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("The independently retained baseline bytes changed.")
    value = json.loads(raw)
    if (type(value) is not dict
            or set(value) != {"schema", "thumbprint", "der_sha256", "roots"}
            or value["schema"] != "resonance-owned-current-user-ca-baseline/1"
            or value["thumbprint"] != expected["tls_thumbprint"]
            or value["der_sha256"] != expected["tls_der_sha256"]):
        raise ValueError("The retained baseline belongs to another exact certificate.")
    roots(value["roots"])
    if any(row["thumbprint"] == value["thumbprint"] for row in value["roots"]):
        raise ValueError("Never adopt or delete a certificate present before this diagnostic.")
    return value

def displayed_thumbprints(text):
    # Accept only actual displayed hexadecimal digits with spaces/colons.
    pattern = r"(?<![0-9A-Fa-f])(?:[0-9A-Fa-f][\s:]*){39}[0-9A-Fa-f](?![0-9A-Fa-f])"
    return {re.sub(r"[\s:]", "", item).upper() for item in re.findall(pattern, text)}


def admitted_prompt(row, pid, thumbprint, mode="add", *, initial=True):
    prompts = {
        "add": ("Security Warning", "Do you want to install this certificate?"),
        "remove": ("Root Certificate Store", "Do you want to DELETE the following certificate from the Root Store?"),
    }
    if mode not in prompts:
        raise ValueError("Consent is limited to the exact owned add or removal.")
    title, action = prompts[mode]
    if (row.get("pid") != pid or row.get("class") != "#32770"
            or row.get("title") != title
            or not row.get("visible") or not row.get("enabled")
            or row.get("root") != row.get("hwnd")
            or any(owner.get("pid") != pid for owner in row.get("owners", []))):
        raise ValueError("The visible warning is not owned by the actual certificate child.")
    children = row.get("children")
    if type(children) is not list or not 1 <= len(children) <= MAX_CHILDREN:
        raise ValueError("A bounded actual descendant inventory is required.")
    texts = "\n".join(item["text"] for item in children)
    if SUBJECT not in texts or action not in texts or thumbprint not in displayed_thumbprints(texts):
        raise ValueError("The actual warning does not identify the exact generated certificate.")
    selected = {}
    for control_id, caption in ((6, "Yes"), (7, "No")):
        found = [item for item in children if item["id"] == control_id]
        if (len(found) != 1 or found[0]["class"] != "Button"
                or found[0]["text"].replace("&", "") != caption
                or found[0]["pid"] != pid or found[0]["root"] != row["hwnd"]
                or not found[0]["visible"] or not found[0]["enabled"]):
            raise ValueError("The actual owned Yes/No controls are not ready.")
        selected[caption.lower()] = found[0]["hwnd"]
    if row.get("focus") not in selected.values():
        raise ValueError("Keyboard consent requires focus on an actual owned choice.")
    if mode == "remove" and initial and row["focus"] != selected["no"]:
        raise ValueError("Removal consent must first observe the actual default No focus.")
    if row.get("modifiers"):
        raise ValueError("Unexpected live keyboard modifiers prevent consent.")
    return selected



def advance_consent(row, observed, choices, step, thumbprint, keyboard, wx):
    """Send each owned key once; native focus, not delivery, acknowledges it."""
    if step not in (0, 1):
        raise ValueError("Consent input has already completed or has an invalid phase.")
    if observed["focus"] == choices["no"]:
        if step == 1:
            return step  # The actual native dialog has not acknowledged Shift+Tab yet.
        try:
            if not keyboard.Char(wx.WXK_TAB, wx.MOD_SHIFT):
                raise RuntimeError("Native Shift+Tab delivery failed.")
        finally:
            keyboard.KeyUp(wx.WXK_SHIFT)
        row["keys"].append("Shift+Tab")
        return 1
    if observed["focus"] != choices["yes"]:
        raise ValueError("The exact admitted native Yes focus is required before consent.")
    if not keyboard.Char(wx.WXK_SPACE):
        raise RuntimeError("Native consent Space delivery failed.")
    row["keys"].append("Space on exact owned Yes")
    row["consent"] = {"hwnd": observed["hwnd"], "pid": row["pid"],
        "thumbprint": thumbprint, "subject": SUBJECT, "button": choices["yes"],
        "operation": row["mode"], "title": observed["title"]}
    return 2


def snapshot(native, pid):
    import ctypes
    from ctypes import wintypes
    user = native.user
    user.GetDlgCtrlID.argtypes = (wintypes.HWND,)
    user.GetDlgCtrlID.restype = ctypes.c_int
    user.GetAsyncKeyState.argtypes = (ctypes.c_int,)
    user.GetAsyncKeyState.restype = ctypes.c_short
    hwnd = int(user.GetForegroundWindow() or 0)
    found_pid = native.process_id(hwnd) if hwnd else 0
    row = {"hwnd": hwnd, "pid": found_pid}
    if not hwnd or found_pid != pid:
        return row  # Never read an unrelated foreground title or descendant text.
    row.update({"class": native.text(hwnd, class_name=True), "title": native.text(hwnd),
        "visible": bool(user.IsWindowVisible(hwnd)), "enabled": bool(user.IsWindowEnabled(hwnd)),
        "root": int(user.GetAncestor(hwnd, 2) or 0), "focus": native.focus(),
        "modifiers": [key for key in (16, 17, 18, 91, 92)
                      if user.GetAsyncKeyState(key) & 0x8000]})
    owners, current = [], int(user.GetWindow(hwnd, 4) or 0)
    while current:
        if len(owners) >= 8 or any(item["hwnd"] == current for item in owners):
            raise ValueError("The native warning owner chain is ambiguous.")
        owners.append({"hwnd": current, "pid": native.process_id(current)})
        current = int(user.GetWindow(current, 4) or 0)
    row["owners"] = owners
    rows, errors, used = [], [], [0]
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def collect(handle, _data):
        try:
            if len(rows) >= MAX_CHILDREN:
                raise ValueError("The owned warning has too many descendants.")
            handle = int(handle)
            child_pid = native.process_id(handle)
            if child_pid != pid:
                raise ValueError("An owned warning contains a foreign descendant.")
            text = native.text(handle)
            used[0] += len(text)
            if len(text) > 4096 or used[0] > 16384:
                raise ValueError("The owned warning text exceeds its bound.")
            rows.append({"hwnd": handle, "pid": child_pid,
                "class": native.text(handle, class_name=True), "text": text,
                "id": int(user.GetDlgCtrlID(handle)),
                "root": int(user.GetAncestor(handle, 2) or 0),
                "visible": bool(user.IsWindowVisible(handle)),
                "enabled": bool(user.IsWindowEnabled(handle))})
            return True
        except BaseException as error:
            errors.append(type(error).__name__ + ": " + str(error))
            return False
    callback = callback_type(collect)
    user.EnumChildWindows.argtypes = (wintypes.HWND, callback_type, wintypes.LPARAM)
    user.EnumChildWindows.restype = wintypes.BOOL
    user.EnumChildWindows(hwnd, callback, 0)
    if errors:
        row["descendant_error"] = errors[0]
        row["children"] = rows
        return row
    row["children"] = rows
    return row


def record_observation(operation, row):
    rows = operation.setdefault("windows", [])
    if not rows or rows[-1] != row:
        if len(rows) >= 8:
            operation["observation_limit_reached"] = True
            return
        rows.append(row)


def inspect_certificate(fixture, expected):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.x509.oid import NameOID
    raw = ordinary_bytes(fixture / "tls.der", 16384)
    cert = x509.load_der_x509_certificate(raw)
    if (sha256(raw).hexdigest() != expected["tls_der_sha256"]
            or cert.fingerprint(hashes.SHA1()).hex().upper() != expected["tls_thumbprint"]
            or cert.subject != cert.issuer
            or cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value != SUBJECT
            or not cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca):
        raise ValueError("This is not the admitted fresh synthetic root.")
    return raw


def main(args):
    if os.name != "nt" or sys.version_info[:3] != (3, 11, 9) or struct.calcsize("P") != 8:
        raise RuntimeError("This diagnostic requires the exact hosted Windows control Python.")
    checkout, tooling, fixture = (path.resolve(strict=True)
                                  for path in (args.checkout, args.tooling, args.fixture))
    output = args.output.absolute()
    output.mkdir(parents=False, exist_ok=False)
    output_identity = output.stat()
    report = {"schema": "resonance-owned-current-user-ca-observation/1",
        "source_commit": PRODUCT_SHA, "source_tree": PRODUCT_TREE,
        "status": "RUNNING", "scope": SCOPE, "operations": [], "first_error": None,
        "cleanup_errors": [], "root_cleanup": "NOT_CONFIRMED",
        "installed_update_ui": "NOT_RUN", "public_publisher": "NOT_ATTESTED"}
    report_path = output / "qualification.json"
    def persist():
        if not os.path.samestat(output_identity, output.stat()):
            raise RuntimeError("The owned diagnostic output directory changed.")
        raw = (json.dumps(report, sort_keys=True, ensure_ascii=True, indent=2) + "\n").encode()
        if len(raw) > MAXIMUM:
            raise RuntimeError("The complete diagnostic receipt exceeds its bound.")
        if report_path.exists():
            ordinary_bytes(report_path)
        report_path.write_bytes(raw)
    persist()
    sys.path[:0] = [str(checkout / "src"), str(checkout)]
    source(checkout / "src/carr_library/audio/capture_process.py", OWNER_BLOB)
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process
    utility = checkout / "scripts/windows_local_companion_gui_smoke.py"
    source(utility, UTILITY_BLOB)
    NativeWindows = runpy.run_path(str(utility), run_name="owned_ca_native_support")["NativeWindows"]
    fixture_helper = tooling / "carr-library/scripts/signed_update_native_fixture.py"
    source(fixture_helper, FIXTURE_BLOB)
    expected = runpy.run_path(str(fixture_helper), run_name="owned_ca_fixture")["read_state"](fixture)
    if (expected["source_commit"], expected["source_tree"]) != (PRODUCT_SHA, PRODUCT_TREE):
        raise ValueError("The synthetic CA belongs to another source fixture.")
    inspect_certificate(fixture, expected)
    child_script = tooling / ".github/scripts/owned_current_user_ca.ps1"
    source(child_script, PS_BLOB)
    powershell = args.powershell.resolve(strict=True)
    if powershell.name.lower() != "pwsh.exe" or not powershell.is_file():
        raise ValueError("Use the workflow's exact existing absolute PowerShell host.")
    import wx
    app = wx.App(False)
    native, keyboard = NativeWindows(), wx.UIActionSimulator()
    report.update({"thumbprint": expected["tls_thumbprint"],
        "der_sha256": expected["tls_der_sha256"], "subject": SUBJECT,
        "powershell": str(powershell), "phase": "inventory"})
    baseline = None
    baseline_path = output / "baseline.json"
    baseline_sha = None
    restoring = args.restore_baseline is not None
    report["operation"] = "restore-only" if restoring else "add-remove-cycle"
    if restoring:
        baseline_path = args.restore_baseline.resolve(strict=True)
        baseline_sha = args.baseline_sha256
        baseline = retained_baseline(baseline_path, baseline_sha, expected)
        report["baseline_sha256"] = baseline_sha
    started = time.monotonic()
    finished = threading.Event()
    def watchdog():
        if not finished.wait(150):
            report["status"] = "FAIL"
            report["watchdog"] = "The original 150-second diagnostic lifetime expired."
            try:
                persist()
            finally:
                os._exit(3)
    threading.Thread(target=watchdog, daemon=True, name="owned-ca-diagnostic-watchdog").start()

    def operation(mode, seconds, consent=False):
        if mode == "add" and time.monotonic() - started >= 120:
            raise TimeoutError("The original aggregate observation deadline expired.")
        index = len(report["operations"])
        receipt = output / (str(index) + "-" + mode + ".json")
        row = {"mode": mode, "status": "RUNNING", "keys": [], "owned_cleanup": "NOT_CONFIRMED"}
        report["operations"].append(row)
        report["phase"] = mode
        persist()
        command = [str(powershell), "-NoLogo", "-NoProfile", "-NonInteractive",
            "-File", str(child_script), "-Mode", mode,
            "-Certificate", str(fixture / "tls.der"), "-DerSha256", expected["tls_der_sha256"],
            "-Thumbprint", expected["tls_thumbprint"], "-Result", str(receipt)]
        if baseline is not None:
            command += ["-Baseline", str(baseline_path), "-BaselineSha256", baseline_sha]
        process = None
        deadline = time.monotonic() + seconds
        step, last_error, primary = 0, None, None
        out_path, err_path = output / (str(index) + ".out.txt"), output / (str(index) + ".err.txt")
        with out_path.open("xb") as out, err_path.open("xb") as err:
            try:
                process = start_owned_process(command, cwd=str(output), stdout=out, stderr=err)
                row["pid"] = process.pid
                persist()
                while process.poll() is None:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("Timed out: actual owned certificate " + mode)
                    if out_path.stat().st_size + err_path.stat().st_size > MAXIMUM:
                        raise RuntimeError("The owned native child exceeded its output bound.")
                    observed = snapshot(native, process.pid)
                    record_observation(row, observed)
                    if consent and step < 2:
                        try:
                            initial = json.loads(ordinary_bytes(Path(str(receipt) + ".started.json")))
                            child_receipt(initial, mode, process.pid, expected)
                            choices = admitted_prompt(observed, process.pid, expected["tls_thumbprint"],
                                                      mode, initial=(step == 0))
                            if observed.get("descendant_error"):
                                raise ValueError("The complete warning inventory was not readable.")
                        except (OSError, ValueError, KeyError, TypeError) as error:
                            last_error = type(error).__name__ + ": " + str(error)
                        else:
                            if process.poll() is not None:
                                raise RuntimeError("The actual consent child ended before input.")
                            step = advance_consent(row, observed, choices, step,
                                expected["tls_thumbprint"], keyboard, wx)
                            persist()
                    wx.YieldIfNeeded()
                    time.sleep(.02)
                row["exit_code"] = process.returncode
                value = child_receipt(json.loads(ordinary_bytes(receipt)), mode, process.pid, expected)
                row["receipt"] = receipt_summary(receipt, value)
                if process.returncode != 0 or value.get("status") != "PASS":
                    raise RuntimeError("The actual certificate store operation failed: " + str(value.get("error"))[:4096])
                if consent and not row.get("consent"):
                    row["consent"] = "NO_DIALOG_OBSERVED"
                row["status"] = "PASS"
                return value
            except BaseException as error:
                primary = error
                row["status"] = "FAIL"
                row["error"] = type(error).__name__ + ": " + str(error)
                if last_error:
                    row["last_prompt_refusal"] = last_error
                raise
            finally:
                cleanup_error = None
                try:
                    if process is not None:
                        stop_owned_process(process)
                        row["owned_cleanup"] = "PASS"
                except BaseException as error:
                    cleanup_error = error
                    row["cleanup_error"] = type(error).__name__ + ": " + str(error)
                try:
                    out.flush(); err.flush()
                    row["stdout_bytes"] = out_path.stat().st_size
                    row["stderr_bytes"] = err_path.stat().st_size
                    persist()
                except BaseException as error:
                    if cleanup_error is None:
                        cleanup_error = error
                if cleanup_error is not None:
                    if primary is not None:
                        primary.add_note("Owned certificate cleanup/receipt failed: " + str(cleanup_error))
                    else:
                        raise cleanup_error

    try:
        if not restoring:
            original = operation("inventory", 20)
            baseline = {"schema": "resonance-owned-current-user-ca-baseline/1",
                "thumbprint": expected["tls_thumbprint"], "der_sha256": expected["tls_der_sha256"],
                "roots": original["after"]}
            if any(row["thumbprint"] == expected["tls_thumbprint"] for row in baseline["roots"]):
                baseline = None
                raise ValueError("Do not adopt a certificate present before this diagnostic.")
            baseline_sha = write_new(baseline_path, baseline)
            report["baseline_sha256"] = baseline_sha
            added = operation("add", 35, consent=True)
            if roots(added["after"]) != sorted(roots(baseline["roots"]) + [
                    (expected["tls_thumbprint"], expected["tls_der_sha256"])]):
                raise ValueError("The observed add changed more than its exact owned certificate.")
            report["added"] = True
    except BaseException as error:
        report["first_error"] = type(error).__name__ + ": " + str(error)
        report["traceback"] = traceback.format_exc()[-16384:]
    finally:
        if baseline is not None and baseline_sha is not None:
            try:
                removed = operation("remove", 20, consent=True)
                final = operation("inventory", 20)
                if roots(removed["after"]) != roots(baseline["roots"]) or roots(final["after"]) != roots(baseline["roots"]):
                    raise ValueError("The complete original Root inventory was not restored.")
                report["root_cleanup"] = "PASS"
            except BaseException as error:
                report["cleanup_errors"].append(type(error).__name__ + ": " + str(error))
        report["elapsed"] = time.monotonic() - started
        report["status"] = ("PASS" if (restoring or report.get("added")) and report["first_error"] is None
            and not report["cleanup_errors"] and report["root_cleanup"] == "PASS" else "FAIL")
        report["phase"] = "finished"
        finished.set()
        persist()
    print(json.dumps({"status": report["status"], "root_cleanup": report["root_cleanup"],
        "source_commit": PRODUCT_SHA, "scope": SCOPE}), flush=True)
    return 0 if report["status"] == "PASS" else 1


def sample_prompt():
    pid, hwnd = 321, 654
    result = {"pid": pid, "hwnd": hwnd, "root": hwnd, "class": "#32770",
        "title": "Security Warning", "visible": True, "enabled": True, "owners": [],
        "focus": 702, "modifiers": [], "children": []}
    for handle, number, caption in ((701, 6, "&Yes"), (702, 7, "&No")):
        result["children"].append({"hwnd": handle, "id": number, "text": caption,
            "class": "Button", "pid": pid, "root": hwnd, "visible": True, "enabled": True})
    result["children"].append({"hwnd": 703, "id": 1, "text": SUBJECT + "\n" + "AB " * 19 + "AB",
        "class": "Static", "pid": pid, "root": hwnd, "visible": True, "enabled": True})
    result["children"][-1]["text"] += "\nDo you want to install this certificate?"
    return result


class Contracts(unittest.TestCase):
    def test_exact_displayed_subject_thumbprint_and_choices(self):
        self.assertEqual(admitted_prompt(sample_prompt(), 321, "AB" * 20), {"yes": 701, "no": 702})

    def test_wrong_certificate_is_never_admitted(self):
        with self.assertRaises(ValueError):
            admitted_prompt(sample_prompt(), 321, "AC" * 20)

    def test_foreign_owner_is_never_admitted(self):
        row = sample_prompt(); row["owners"] = [{"hwnd": 3, "pid": 999}]
        with self.assertRaises(ValueError):
            admitted_prompt(row, 321, "AB" * 20)

    def test_invisible_warning_is_not_ready(self):
        row = sample_prompt(); row["visible"] = False
        with self.assertRaises(ValueError):
            admitted_prompt(row, 321, "AB" * 20)

    def test_unrelated_focused_control_cannot_receive_consent(self):
        row = sample_prompt(); row["focus"] = 703
        with self.assertRaises(ValueError):
            admitted_prompt(row, 321, "AB" * 20)

    def test_wrong_button_root_is_refused(self):
        row = sample_prompt(); row["children"][0]["root"] = 777
        with self.assertRaises(ValueError):
            admitted_prompt(row, 321, "AB" * 20)

    def test_pending_native_modifier_is_refused(self):
        row = sample_prompt(); row["modifiers"] = [17]
        with self.assertRaises(ValueError):
            admitted_prompt(row, 321, "AB" * 20)

    def test_no_partial_fingerprint_match(self):
        self.assertNotIn("AB" * 20, displayed_thumbprints("AB" * 21))

    def test_thumbprint_accepts_only_hex_with_space_colon(self):
        self.assertIn("AB" * 20, displayed_thumbprints(": ".join(["AB"] * 20)))
        self.assertNotIn("AB" * 20, displayed_thumbprints("-".join(["AB"] * 20)))

    def test_duplicate_root_inventory_is_refused(self):
        row = {"thumbprint": "AB" * 20, "sha256": "1" * 64}
        with self.assertRaises(ValueError):
            roots([row, row])

    def test_sorted_complete_root_inventory_preserves_every_hash(self):
        rows = [{"thumbprint": "CD" * 20, "sha256": "2" * 64},
                {"thumbprint": "AB" * 20, "sha256": "1" * 64}]
        self.assertEqual(roots(rows), [("AB" * 20, "1" * 64), ("CD" * 20, "2" * 64)])

    def test_wrong_owned_child_receipt_is_refused(self):
        expected = {"tls_thumbprint": "AB" * 20, "tls_der_sha256": "1" * 64}
        row = {"schema": "resonance-owned-current-user-ca-child/1", "mode": "add",
               "pid": 321, "scope": SCOPE, "thumbprint": "AB" * 20,
               "der_sha256": "1" * 64, "subject": "CN=" + SUBJECT, "before": [], "after": []}
        self.assertIs(child_receipt(row, "add", 321, expected), row)
        with self.assertRaises(ValueError):
            child_receipt(row, "add", 999, expected)

    def test_actual_file_limit_and_replacement_contract(self):
        import tempfile
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / "receipt.json"
            raw = b'{"actual":"bytes"}'
            path.write_bytes(raw)
            self.assertEqual(ordinary_bytes(path), raw)
            with self.assertRaises(ValueError):
                ordinary_bytes(path, 2)
            with self.assertRaises(FileExistsError):
                write_new(path, {"overwrite": True})

    def test_snapshot_retention_is_bounded_without_mutating_rows(self):
        operation = {}
        for number in range(30):
            record_observation(operation, {"hwnd": number})
        self.assertEqual(len(operation["windows"]), 8)
        self.assertTrue(operation["observation_limit_reached"])

    def test_wrong_visible_title_never_admits_a_button(self):
        row = sample_prompt(); row["title"] = "Unrelated security dialog"
        with self.assertRaises(ValueError):
            admitted_prompt(row, 321, "AB" * 20)

    def test_duplicate_actual_yes_is_refused(self):
        row = sample_prompt(); row["children"].append(dict(row["children"][0]))
        with self.assertRaises(ValueError):
            admitted_prompt(row, 321, "AB" * 20)


    def test_actual_failed_native_receipt_retains_null_after_and_original_error(self):
        import tempfile
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / "failed-child.json"
            value = {"status": "FAIL", "before": [], "after": None,
                     "error": "System.RuntimeException: exact original native refusal"}
            raw = json.dumps(value).encode("utf-8")
            path.write_bytes(raw)
            row = receipt_summary(path, json.loads(ordinary_bytes(path)))
            self.assertEqual(row["status"], "FAIL")
            self.assertEqual(row["before_count"], 0)
            self.assertIsNone(row["after_count"])
            self.assertEqual(row["native_error"], value["error"])
            self.assertEqual(row["sha256"], sha256(raw).hexdigest())



    def removal_prompt(self):
        row = sample_prompt()
        row["title"] = "Root Certificate Store"
        row["children"][-1]["text"] = (
            "Do you want to DELETE the following certificate from the Root Store?\r\n"
            "Subject : " + SUBJECT + "\r\nThumbprint (sha1) : " + "AB " * 19 + "AB")
        return row

    def test_actual_removal_title_action_identity_and_default_no(self):
        row = self.removal_prompt()
        self.assertEqual(admitted_prompt(row, 321, "AB" * 20, "remove"),
                         {"yes": 701, "no": 702})
        self.assertEqual(row["focus"], 702)

    def test_removal_prompt_cannot_authorize_an_add(self):
        with self.assertRaises(ValueError):
            admitted_prompt(self.removal_prompt(), 321, "AB" * 20, "add")

    def test_removal_requires_the_actual_delete_action_text(self):
        row = sample_prompt(); row["title"] = "Root Certificate Store"
        with self.assertRaises(ValueError):
            admitted_prompt(row, 321, "AB" * 20, "remove")

    def test_removal_refuses_another_certificate_thumbprint(self):
        with self.assertRaises(ValueError):
            admitted_prompt(self.removal_prompt(), 321, "AC" * 20, "remove")

    def test_removal_never_starts_with_an_unobserved_yes_default(self):
        row = self.removal_prompt(); row["focus"] = 701
        with self.assertRaises(ValueError):
            admitted_prompt(row, 321, "AB" * 20, "remove")

    def test_removal_yes_requires_the_preceding_owned_choice_navigation(self):
        row = self.removal_prompt(); row["focus"] = 701
        self.assertEqual(admitted_prompt(row, 321, "AB" * 20, "remove", initial=False)["yes"], 701)

    def baseline_file(self, directory, *, thumbprint="AB" * 20, roots_rows=None):
        value = {"schema": "resonance-owned-current-user-ca-baseline/1",
                 "thumbprint": thumbprint, "der_sha256": "1" * 64,
                 "roots": [] if roots_rows is None else roots_rows}
        path = Path(directory) / "actual-baseline.json"
        checksum = write_new(path, value)
        return path, checksum, value

    def test_restore_requires_the_exact_retained_original_file(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            path, checksum, value = self.baseline_file(directory)
            expected = {"tls_thumbprint": "AB" * 20, "tls_der_sha256": "1" * 64}
            self.assertEqual(retained_baseline(path, checksum, expected), value)
            self.assertEqual(sha256(ordinary_bytes(path)).hexdigest(), checksum)

    def test_restore_rejects_changed_baseline_bytes(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            path, checksum, _value = self.baseline_file(directory)
            path.write_bytes(ordinary_bytes(path) + b" ")
            with self.assertRaises(ValueError):
                retained_baseline(path, checksum,
                    {"tls_thumbprint": "AB" * 20, "tls_der_sha256": "1" * 64})

    def test_restore_rejects_a_valid_file_for_another_certificate(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            path, checksum, _value = self.baseline_file(directory, thumbprint="CD" * 20)
            with self.assertRaises(ValueError):
                retained_baseline(path, checksum,
                    {"tls_thumbprint": "AB" * 20, "tls_der_sha256": "1" * 64})

    def test_restore_cannot_adopt_a_preexisting_root(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            path, checksum, _value = self.baseline_file(directory,
                roots_rows=[{"thumbprint": "AB" * 20, "sha256": "1" * 64}])
            with self.assertRaises(ValueError):
                retained_baseline(path, checksum,
                    {"tls_thumbprint": "AB" * 20, "tls_der_sha256": "1" * 64})


    def input_fixture(self, mode="add"):
        from types import SimpleNamespace
        from unittest.mock import Mock
        observed = self.removal_prompt() if mode == "remove" else sample_prompt()
        row = {"pid": 321, "mode": mode, "keys": []}
        keyboard = Mock()
        keyboard.Char.return_value = True
        wx = SimpleNamespace(WXK_TAB=9, MOD_SHIFT=4, WXK_SHIFT=306, WXK_SPACE=32)
        return row, observed, keyboard, wx

    def test_native_focus_acknowledgment_waits_without_repeating_either_key(self):
        from unittest.mock import call
        for mode in ("add", "remove"):
            with self.subTest(mode=mode):
                row, observed, keyboard, wx = self.input_fixture(mode)
                step = 0
                for _ in range(4):
                    choices = admitted_prompt(observed, 321, "AB" * 20, mode, initial=(step == 0))
                    step = advance_consent(row, observed, choices, step, "AB" * 20, keyboard, wx)
                    self.assertEqual(step, 1)
                    self.assertNotIn("consent", row)
                self.assertEqual(keyboard.Char.call_args_list, [call(wx.WXK_TAB, wx.MOD_SHIFT)])
                self.assertEqual(keyboard.KeyUp.call_args_list, [call(wx.WXK_SHIFT)])
                observed["focus"] = 701
                choices = admitted_prompt(observed, 321, "AB" * 20, mode, initial=False)
                step = advance_consent(row, observed, choices, step, "AB" * 20, keyboard, wx)
                self.assertEqual(step, 2)
                self.assertEqual(keyboard.Char.call_args_list,
                    [call(wx.WXK_TAB, wx.MOD_SHIFT), call(wx.WXK_SPACE)])
                self.assertEqual(row["keys"], ["Shift+Tab", "Space on exact owned Yes"])
                self.assertEqual(row["consent"]["operation"], mode)
                self.assertEqual(row["consent"]["button"], observed["focus"])
                with self.assertRaises(ValueError):
                    advance_consent(row, observed, choices, step, "AB" * 20, keyboard, wx)
                self.assertEqual(keyboard.Char.call_count, 2)

    def test_navigation_failure_releases_only_the_owned_shift_and_never_consents(self):
        for failure in (False, RuntimeError("actual keyboard delivery failure")):
            with self.subTest(failure=repr(failure)):
                row, observed, keyboard, wx = self.input_fixture()
                choices = admitted_prompt(observed, 321, "AB" * 20)
                if isinstance(failure, BaseException):
                    keyboard.Char.side_effect = failure
                else:
                    keyboard.Char.return_value = failure
                with self.assertRaises(RuntimeError):
                    advance_consent(row, observed, choices, 0, "AB" * 20, keyboard, wx)
                keyboard.KeyUp.assert_called_once_with(wx.WXK_SHIFT)
                keyboard.Char.assert_called_once_with(wx.WXK_TAB, wx.MOD_SHIFT)
                self.assertEqual(row["keys"], [])
                self.assertNotIn("consent", row)

    def test_waiting_for_yes_keeps_full_prompt_admission_before_any_followup_input(self):
        row, observed, keyboard, wx = self.input_fixture("remove")
        choices = admitted_prompt(observed, 321, "AB" * 20, "remove")
        step = advance_consent(row, observed, choices, 0, "AB" * 20, keyboard, wx)
        observed["focus"] = 701
        observed["pid"] = 999
        with self.assertRaises(ValueError):
            choices = admitted_prompt(observed, 321, "AB" * 20, "remove", initial=False)
            advance_consent(row, observed, choices, step, "AB" * 20, keyboard, wx)
        self.assertEqual(keyboard.Char.call_count, 1)
        self.assertNotIn("consent", row)

    def test_failed_space_cannot_record_successful_native_consent(self):
        row, observed, keyboard, wx = self.input_fixture()
        observed["focus"] = 701
        choices = admitted_prompt(observed, 321, "AB" * 20)
        keyboard.Char.return_value = False
        with self.assertRaises(RuntimeError):
            advance_consent(row, observed, choices, 1, "AB" * 20, keyboard, wx)
        keyboard.Char.assert_called_once_with(wx.WXK_SPACE)
        keyboard.KeyUp.assert_not_called()
        self.assertNotIn("consent", row)


if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Contracts))
        print(json.dumps({"tests": result.testsRun, "failures": len(result.failures),
            "errors": len(result.errors), "skipped": len(result.skipped)}))
        raise SystemExit(0 if result.wasSuccessful() and result.testsRun == 31 and not result.skipped else 1)
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("checkout", "tooling", "fixture", "powershell", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--restore-baseline", type=Path)
    parser.add_argument("--baseline-sha256")
    args = parser.parse_args()
    if (args.restore_baseline is None) != (args.baseline_sha256 is None):
        parser.error("Restore-only requires the original baseline and its independently retained digest together.")
    raise SystemExit(main(args))
