"""Refuse unrelated/stale NVDA receipts; these are synthetic source contracts."""
from copy import deepcopy
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest


PATH = Path(__file__).with_name("native_res06_resource_nvda_flow.py")
spec = importlib.util.spec_from_file_location("resource_nvda_contract", PATH)
flow = importlib.util.module_from_spec(spec)
spec.loader.exec_module(flow)


def speech_row(sequence, name, value, *, handle=101, language="en"):
    return {"sequence": sequence, "kind": "synth_speech", "pid": 402,
            "synth": "espeak", "text": name + " spin button " + value,
            "focus": {"name": name, "window_handle": handle,
                      "process_id": 301, "role": "EDITABLETEXT", "states": ["FOCUSED"]}}


class NativeFieldHandleTests(unittest.TestCase):
    """Synthetic HWND contracts; these do not claim a native Windows result."""

    def control(self, handle, children=()):
        return SimpleNamespace(GetHandle=lambda: handle, GetChildren=lambda: children)

    def native(self, *, focus, buddy=None, child=False):
        calls = []

        def send(hwnd, message, wparam, lparam):
            calls.append((hwnd, message, wparam, lparam))
            return buddy

        return SimpleNamespace(GetFocus=lambda: focus, IsChild=lambda parent, hwnd: child,
                               SendMessageW=send, calls=calls)

    def test_spin_buddy_is_admitted_without_a_parent_child_relationship(self):
        # wxMSW 3.2.8 creates the edit and up-down HWNDs as siblings. Keep
        # pointer-width values to catch accidental truncation in this bridge.
        spin, edit = 0x100000123, 0x100000456
        native = self.native(focus=edit, buddy=edit)
        self.assertEqual(flow.native_field_handles(self.control(spin), native, spin=True),
                         {spin, edit})
        self.assertEqual(native.calls, [(spin, 0x046A, 0, 0)])

    def test_another_spin_buddy_or_unrelated_sibling_is_not_this_field(self):
        for focus in (202, 999):
            with self.subTest(focus=focus):
                native = self.native(focus=focus, buddy=102)
                with self.assertRaisesRegex(AssertionError, "exact field"):
                    flow.native_field_handles(self.control(101), native, spin=True)

    def test_spin_requires_a_distinct_nonzero_native_buddy(self):
        for buddy in (None, 0, 101):
            with self.subTest(buddy=buddy):
                native = self.native(focus=101, buddy=buddy)
                with self.assertRaisesRegex(AssertionError, "buddy"):
                    flow.native_field_handles(self.control(101), native, spin=True)

    def test_plain_text_field_cannot_borrow_a_buddy_handle(self):
        native = self.native(focus=102, buddy=102)
        with self.assertRaisesRegex(AssertionError, "exact field"):
            flow.native_field_handles(self.control(101), native)
        self.assertEqual(native.calls, [])

    def test_exact_plain_field_does_not_query_a_spin_message(self):
        native = self.native(focus=101)
        self.assertEqual(flow.native_field_handles(self.control(101), native), {101})
        self.assertEqual(native.calls, [])

    def test_exact_wrapped_and_native_children_remain_admitted(self):
        child = self.control(102)
        self.assertEqual(flow.native_field_handles(self.control(101, [child]),
                         self.native(focus=102)), {101, 102})
        self.assertEqual(flow.native_field_handles(self.control(101),
                         self.native(focus=102, child=True)), {101, 102})

    def test_missing_native_focus_cannot_be_admitted(self):
        for focus in (None, 0):
            with self.subTest(focus=focus):
                with self.assertRaisesRegex(AssertionError, "exact field"):
                    flow.native_field_handles(self.control(101), self.native(focus=focus))


class FieldSpeechTests(unittest.TestCase):
    def setUp(self):
        self.name = flow.LABELS["en"]["deadline"]
        self.row = speech_row(12, self.name, "3600")
        self.options = dict(after=10, nvda_pid=402, product_pid=301,
                            handles={101}, name=self.name, value="3600")

    def test_exact_fresh_synth_field_and_value_are_retained(self):
        observation = flow.field_speech([self.row], **self.options)
        self.assertEqual(observation["sequences"], [12])
        self.assertEqual(observation["actual_text"], [self.row["text"]])
        self.assertEqual(observation["text_evidence"], "synth")
        self.assertEqual(observation["focus_handles"], [101])

    def test_unrelated_event_or_process_cannot_supply_speech(self):
        for key, value in (("kind", "generated_speech"), ("kind", "focus"),
                           ("synth", "silence"), ("pid", 403), ("sequence", 10),
                           ("sequence", True), ("text", None), ("text", "")):
            with self.subTest(key=key, value=value):
                row = dict(self.row, **{key: value})
                self.assertIsNone(flow.field_speech([row], **self.options))

    def test_same_text_on_another_native_field_is_refused(self):
        for key, value in (("name", self.name + " other"),
                           ("window_handle", 102), ("process_id", 302)):
            with self.subTest(key=key):
                row = deepcopy(self.row)
                row["focus"][key] = value
                self.assertIsNone(flow.field_speech([row], **self.options))

    def test_substring_number_or_missing_caption_is_not_the_selected_value(self):
        for text in (self.name + " 36000", "3600", self.name, "unrelated field 3600"):
            with self.subTest(text=text):
                self.assertIsNone(flow.field_speech([dict(self.row, text=text)], **self.options))

    def linked(self):
        name, value = flow.LABELS["uk"]["uuid"], flow.GPU_UUID
        generated = speech_row(11, name, value)
        generated["kind"] = "generated_speech"
        synth = deepcopy(generated)
        synth.update(sequence=12, kind="synth_speech", text="UUID датчика NVIDIA GPU GPU dash 01234567",
                     speech_indices=[8], speech_link={"schema": "nvda-generated-synth-link/1",
                                                      "generated_sequence": 11, "utterance_index": 8})
        options = dict(self.options, name=name, value=value)
        return generated, synth, options

    def test_uuid_punctuation_requires_actual_bound_synth_utterance(self):
        generated, synth, options = self.linked()
        result = flow.field_speech([generated, synth], **options)
        self.assertEqual(result["text_evidence"], "linked_generated_and_synth")
        self.assertEqual(result["generated_sequence"], 11)
        self.assertEqual(result["sequences"], [12])

    def test_generated_uuid_text_without_its_bound_actual_speech_is_refused(self):
        generated, synth, options = self.linked()
        for changed in ({}, {"schema": "other", "generated_sequence": 11, "utterance_index": 8},
                        {"schema": "nvda-generated-synth-link/1", "generated_sequence": 9, "utterance_index": 8},
                        {"schema": "nvda-generated-synth-link/1", "generated_sequence": 11, "utterance_index": 7}):
            with self.subTest(link=changed):
                self.assertIsNone(flow.field_speech([generated, dict(synth, speech_link=changed)], **options))
        self.assertIsNone(flow.field_speech([generated], **options))

    def test_link_cannot_borrow_old_foreign_or_changed_generated_event(self):
        for key, value in (("sequence", 10), ("pid", 403), ("kind", "synth_done"),
                           ("synth", "silence"), ("text", flow.GPU_UUID)):
            with self.subTest(key=key):
                generated, synth, options = self.linked()
                generated[key] = value
                if key == "sequence":
                    synth["speech_link"]["generated_sequence"] = value
                self.assertIsNone(flow.field_speech([generated, synth], **options))
        generated, synth, options = self.linked()
        generated["focus"]["window_handle"] = 999
        self.assertIsNone(flow.field_speech([generated, synth], **options))

    def test_duplicate_transcript_sequence_is_refused(self):
        self.assertIsNone(flow.field_speech([self.row, dict(self.row)], **self.options))

    def test_native_uk_labels_and_values_do_not_depend_on_english_fallback(self):
        for key in flow.VALUES:
            with self.subTest(key=key):
                name, value = flow.LABELS["uk"][key], flow.VALUES[key]
                row = speech_row(12, name, value)
                self.assertIsNotNone(flow.field_speech([row], **dict(self.options, name=name, value=value)))
                self.assertIsNone(flow.field_speech([row], **dict(self.options,
                    name=flow.LABELS["en"][key], value=value)))


class CompleteEvidenceTests(unittest.TestCase):
    def setUp(self):
        from carr_library.operations import ResourceLimits
        from carr_library.operations.thermal import ThermalPolicy
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        policy = ResourceLimits(production_seconds=3600,
                                thermal=ThermalPolicy(flow.GPU_UUID, 78))
        raw = (json.dumps({"schema": "carr-resource-policy/1", "limits": policy.to_dict()}) + "\n").encode()
        for leaf in ("resource-policy-before.json", "resource-policy-after.json"):
            (self.root / leaf).write_bytes(raw)
        self.report = {"ui_language": "en", "nvda": {"pid": 402}, "product_pid": 301,
            "resource_policy": {"sha256_before": sha256(raw).hexdigest(),
                "sha256_after": sha256(raw).hexdigest(), "saved_by_native_flow": False,
                "active_leases_before": 0, "active_leases_after": 0, "actual_gpu": "NOT_RUN",
                "native_values": dict(flow.VALUES), "shift_modifier": 4, "tab_key": 9},
            "keyboard_events": [{"key": 9, "modifiers": 4}],
            "speech_assertions": [{"name": "resource dialog"}]}
        self.rows = []
        for index, (name, key) in enumerate(flow.FIELD_SPEECH, 1):
            row = speech_row(index + 1, flow.LABELS["en"][key], flow.VALUES[key], handle=index + 100)
            self.rows.append(row)
            observed = flow.field_speech([row], after=index, nvda_pid=402, product_pid=301,
                handles={index + 100}, name=flow.LABELS["en"][key], value=flow.VALUES[key])
            self.report["speech_assertions"].append(dict(observed, name=name))

    def verify(self):
        return flow.verify_resource_evidence(self.root, self.report, self.rows)

    def test_complete_ordered_original_evidence_passes(self):
        self.assertTrue(self.verify())

    def test_report_pass_cannot_hide_modified_policy_bytes(self):
        target = self.root / "resource-policy-after.json"
        target.write_bytes(target.read_bytes() + b" ")
        with self.assertRaisesRegex(AssertionError, "policy"):
            self.verify()

    def test_matching_hashes_cannot_substitute_another_selected_policy(self):
        raw = (self.root / "resource-policy-before.json").read_bytes().replace(b"3600", b"3601")
        for suffix in ("before", "after"):
            (self.root / ("resource-policy-" + suffix + ".json")).write_bytes(raw)
            self.report["resource_policy"]["sha256_" + suffix] = sha256(raw).hexdigest()
        with self.assertRaisesRegex(AssertionError, "fixture"):
            self.verify()

    def test_missing_repeated_or_reordered_field_receipts_fail(self):
        original = deepcopy(self.report["speech_assertions"])
        for replacement in (original[:-1], original + [original[-1]],
                            original[:1] + list(reversed(original[1:]))):
            with self.subTest(count=len(replacement)):
                self.report["speech_assertions"] = replacement
                with self.assertRaisesRegex(AssertionError, "checkpoint"):
                    self.verify()

    def test_summary_text_must_equal_its_original_synth_event(self):
        self.report["speech_assertions"][1]["actual_text"] = ["claimed success"]
        with self.assertRaisesRegex(AssertionError, "transcript"):
            self.verify()

    def test_receipt_must_keep_exact_value_and_nonoverlapping_fresh_marks(self):
        original = deepcopy(self.report["speech_assertions"])
        for key, value in (("expected_value", "3601"), ("marked_sequence", 0),
                           ("focus_name", "different")):
            with self.subTest(key=key):
                self.report["speech_assertions"] = deepcopy(original)
                self.report["speech_assertions"][2][key] = value
                with self.assertRaises(AssertionError):
                    self.verify()

    def test_claimed_hardware_work_or_policy_save_is_not_this_native_scope(self):
        original = deepcopy(self.report["resource_policy"])
        for key, value in (("saved_by_native_flow", True), ("active_leases_after", 1),
                           ("actual_gpu", "PASS")):
            with self.subTest(key=key):
                self.report["resource_policy"] = dict(original, **{key: value})
                with self.assertRaisesRegex(AssertionError, "read-only"):
                    self.verify()

    def test_backward_speech_without_backward_native_keys_fails(self):
        self.report["keyboard_events"] = [{"key": 9, "modifiers": 0}]
        with self.assertRaisesRegex(AssertionError, "Shift"):
            self.verify()


if __name__ == "__main__":
    unittest.main()
