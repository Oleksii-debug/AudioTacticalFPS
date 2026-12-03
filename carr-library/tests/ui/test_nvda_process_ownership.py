"""Synthetic process-admission regressions; actual Windows/NVDA is separate."""
import importlib.util
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "nvda_fixture_ownership_contract", ROOT / "scripts/windows_fixture_ownership.py")
ownership = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ownership)
NONCE = "a" * 32


class NativeAPI:
    def __init__(self):
        self.members = {1000, 2000}
        self.waits = {1000: 0x102, 2000: 0x102, 3000: 0x102}
        self.codes = {1000: 0, 2000: 0, 3000: 0}
        self.calls = []
        self.membership_ok = True
        self.exit_ok = True

    def IsProcessInJob(self, handle, job, result):
        self.calls.append(("membership", handle, job))
        result._obj.value = int(handle in self.members)
        return int(self.membership_ok)

    def WaitForSingleObject(self, handle, timeout):
        self.calls.append(("wait", handle, timeout))
        return self.waits[handle]

    def GetExitCodeProcess(self, handle, result):
        self.calls.append(("exit", handle))
        result._obj.value = self.codes[handle]
        return int(self.exit_ok)


class Owner:
    def __init__(self):
        self.pid = 100
        self._job = 55
        self._members = {}
        self._verified_members = set()
        self._api = NativeAPI()
        self.listed = {100: 1000, 200: 2000}
        self.captures = 0

    def _capture_members(self, deadline):
        self.captures += 1
        for pid, handle in self.listed.items():
            self._members.setdefault(pid, handle)


class NativeFixtureOwnership(unittest.TestCase):
    def test_redirector_child_is_bound_by_held_native_job_handle(self):
        owner = Owner()
        self.assertNotEqual(owner.pid, 200)
        self.assertEqual(ownership.admit_fixture_state(
            owner, {"pid": 200, "nonce": NONCE}, nonce=NONCE), 200)
        self.assertEqual(owner._members[200], 2000)
        self.assertEqual(owner._verified_members, {200})
        self.assertEqual(owner.captures, 1)
        self.assertEqual(ownership.require_live_member(owner, 200), 200)
        self.assertEqual(owner.captures, 1)
        self.assertTrue(all(row[0] in ("membership", "wait") for row in owner._api.calls))

    def test_wrong_nonce_is_rejected_before_native_admission(self):
        for nonce in (None, "", "b" * 32):
            with self.subTest(nonce=nonce):
                owner = Owner()
                with self.assertRaisesRegex(AssertionError, "another launch"):
                    ownership.admit_fixture_state(
                        owner, {"pid": 200, "nonce": nonce}, nonce=NONCE)
                self.assertEqual(owner.captures, 0)
                self.assertEqual(owner._api.calls, [])

    def test_wrong_reported_pid_cannot_replace_an_admitted_fixture(self):
        owner = Owner()
        ownership.admit_fixture_state(owner, {"pid": 200, "nonce": NONCE}, nonce=NONCE)
        with self.assertRaisesRegex(AssertionError, "identity changed"):
            ownership.admit_fixture_state(
                owner, {"pid": 100, "nonce": NONCE}, nonce=NONCE, expected_pid=200)
        self.assertEqual(owner._verified_members, {200})

    def test_invalid_or_unlisted_pid_is_not_an_owned_fixture(self):
        for pid in (True, None, 0, -1, 0x100000000, 300):
            with self.subTest(pid=pid):
                owner = Owner()
                with self.assertRaises(AssertionError):
                    ownership.admit_fixture_state(owner, {"pid": pid, "nonce": NONCE}, nonce=NONCE)
                self.assertEqual(owner._verified_members, set())

    def test_recycled_foreign_pid_keeps_handle_for_existing_safe_cleanup(self):
        owner = Owner()
        owner.listed[200] = 3000
        with self.assertRaisesRegex(AssertionError, "foreign or recycled"):
            ownership.admit_live_member(owner, 200)
        self.assertEqual(owner._members[200], 3000)
        self.assertEqual(owner._verified_members, set())
        self.assertTrue(all(row[0] == "membership" for row in owner._api.calls))

    def test_membership_query_failure_never_becomes_an_admission(self):
        owner = Owner()
        owner._api.membership_ok = False
        with self.assertRaises(OSError):
            ownership.admit_live_member(owner, 200)
        self.assertEqual(owner._verified_members, set())
        self.assertEqual(owner._members[200], 2000)

    def test_exited_member_is_rejected_before_any_gui_observation(self):
        for wait in (0, 0xffffffff, 0x80):
            with self.subTest(wait=wait):
                owner = Owner()
                owner._api.waits[2000] = wait
                with self.assertRaisesRegex(AssertionError, "already exited"):
                    ownership.admit_live_member(owner, 200)
                self.assertEqual(owner._verified_members, set())

    def test_admitted_handle_is_not_replaced_by_reused_numeric_pid(self):
        owner = Owner()
        ownership.admit_live_member(owner, 200)
        owner._api.waits[2000] = 0
        owner.listed[200] = 3000
        with self.assertRaisesRegex(AssertionError, "no longer live"):
            ownership.admit_live_member(owner, 200)
        self.assertEqual(owner.captures, 1)
        self.assertEqual(owner._members[200], 2000)

    def test_actual_member_exit_is_independent_of_launcher_exit(self):
        owner = Owner()
        ownership.admit_live_member(owner, 200)
        owner._api.waits[1000] = 0
        with self.assertRaisesRegex(AssertionError, "did not exit ordinarily"):
            ownership.completed_member_exit(owner, 200)
        owner._api.waits[2000] = 0
        owner._api.codes[2000] = 7
        self.assertEqual(ownership.completed_member_exit(owner, 200), 7)
        owner._api.codes[2000] = 0
        self.assertEqual(ownership.completed_member_exit(owner, 200), 0)

    def test_closed_job_or_released_handle_is_not_live_evidence(self):
        for lost in ("job", "handle", "admission"):
            with self.subTest(lost=lost):
                owner = Owner()
                ownership.admit_live_member(owner, 200)
                if lost == "job":
                    owner._job = None
                elif lost == "handle":
                    del owner._members[200]
                else:
                    owner._verified_members.clear()
                with self.assertRaises(AssertionError):
                    ownership.require_live_member(owner, 200)
                with self.assertRaises(AssertionError):
                    ownership.completed_member_exit(owner, 200)


if __name__ == "__main__":
    unittest.main()
