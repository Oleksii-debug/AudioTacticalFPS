"""Caret-reading control-flow contracts; actual NVDA acceptance remains native."""
import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

SPEC = importlib.util.spec_from_file_location(
    "_native_research_line_reading_contracts",
    Path(__file__).with_name("native_nvda_research_smoke.py"))
PROBE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PROBE)


class ReadingFixture:
    def __init__(self, lines=None):
        self.lines = lines or ["Library: synthetic", "x" * 580, PROBE.QUOTE]
        self.value = "\n".join(self.lines)
        self.index, self.position, self.now = 0, 0, 0.0
        self.events, self.keys = [], []
        self.enabled, self.shown, self.editable, self.emit = True, True, False, True
        self.handle, self.name = 101, "Selected source details, excerpt and verification status"
        self.owner = SimpleNamespace(GetHandle=lambda: 200)
        self.focus, self.foreground_handle = self, 200
        self.wx = SimpleNamespace(
            WXK_HOME=313, WXK_DOWN=317, MOD_CONTROL=2,
            Window=SimpleNamespace(FindFocus=lambda: self.focus),
            GetTopLevelParent=lambda control: self.owner)

    def GetValue(self):
        return self.value

    def GetHandle(self):
        return self.handle

    def GetName(self):
        return self.name

    def GetInsertionPoint(self):
        return self.position

    def IsEnabled(self):
        return self.enabled

    def IsShownOnScreen(self):
        return self.shown

    def IsEditable(self):
        return self.editable

    def event(self, text=None):
        return {"text": self.lines[self.index] if text is None else text,
                "focus": {"process_id": os.getpid(), "window_handle": self.handle, "name": self.name}}

    def press(self, key, modifiers=0):
        self.keys.append((key, modifiers))
        self.now += 0.1
        if key == self.wx.WXK_HOME and modifiers == self.wx.MOD_CONTROL:
            self.index, self.position = 0, 0
        elif key == self.wx.WXK_DOWN and not modifiers:
            self.index = min(self.index + 1, len(self.lines) - 1)
            self.position = sum(len(value) + 1 for value in self.lines[:self.index])
        else:
            raise AssertionError("Only native Home and Down caret keys are admitted.")
        if self.emit:
            self.events.append(self.event())

    def driver(self):
        return PROBE.read_native_lines(
            self.wx, self, self.press, lambda: self.events, [PROBE.QUOTE],
            lambda: self.foreground_handle, clock=lambda: self.now)


class NativeTextReadingContracts(unittest.TestCase):
    def drain(self, driver):
        for predicate, label, seconds in driver:
            self.assertGreater(seconds, 0, label)
            self.assertLessEqual(seconds, 12, label)
            self.assertTrue(predicate(), label)

    def test_long_details_use_real_caret_keys_and_fresh_field_text_without_select_all(self):
        fixture = ReadingFixture()
        before = fixture.value
        self.assertGreater(len(before), 512)
        fixture.events.append(fixture.event("635 characters selected"))
        self.drain(fixture.driver())
        self.assertEqual(fixture.keys, [(313, 2), (317, 0), (317, 0)])
        self.assertEqual(fixture.value, before)
        self.assertIn(PROBE.QUOTE, [event["text"] for event in fixture.events])

    def test_stale_or_foreign_speech_cannot_complete_a_native_reading_turn(self):
        for field, value in (("process_id", os.getpid() + 1),
                             ("window_handle", 999), ("name", "another field")):
            with self.subTest(field=field):
                fixture = ReadingFixture()
                fixture.events.append(fixture.event())
                fixture.emit = False
                driver = fixture.driver()
                ready, _, _ = next(driver)
                self.assertFalse(ready())
                wrong = fixture.event()
                wrong["focus"][field] = value
                fixture.events.append(wrong)
                self.assertFalse(ready())
                fixture.events.append(fixture.event())
                self.assertTrue(ready())

    def test_actual_focus_or_foreground_loss_stops_before_another_key(self):
        for field, value in (("focus", None), ("foreground_handle", 999)):
            with self.subTest(field=field):
                fixture = ReadingFixture()
                ready, _, _ = next(fixture.driver())
                setattr(fixture, field, value)
                with self.assertRaisesRegex(AssertionError, "unchanged focused read-only"):
                    ready()
                self.assertEqual(fixture.keys, [(313, 2)])

    def test_live_field_content_and_read_only_state_cannot_change_during_reading(self):
        for field, value in (("value", "changed content"), ("editable", True),
                             ("enabled", False), ("shown", False)):
            with self.subTest(field=field):
                fixture = ReadingFixture()
                ready, _, _ = next(fixture.driver())
                setattr(fixture, field, value)
                with self.assertRaisesRegex(AssertionError, "unchanged focused read-only"):
                    ready()

    def test_all_lines_share_the_original_twelve_second_deadline(self):
        fixture = ReadingFixture()
        driver = fixture.driver()
        ready, _, _ = next(driver)
        self.assertTrue(ready())
        ready, _, seconds = next(driver)
        self.assertLess(seconds, 12)
        fixture.events.append(fixture.event(PROBE.QUOTE))
        fixture.now = 12.001
        with self.assertRaisesRegex(TimeoutError, "exact quotation in native details"):
            ready()

    def test_new_speech_without_actual_forward_caret_movement_is_rejected(self):
        fixture = ReadingFixture()
        driver = fixture.driver()
        ready, _, _ = next(driver)
        self.assertTrue(ready())
        ready, _, _ = next(driver)
        fixture.position = 0
        self.assertFalse(ready())

    def test_missing_quotation_cannot_walk_more_than_sixty_four_native_lines(self):
        fixture = ReadingFixture(["synthetic line " + str(index) for index in range(100)])
        with self.assertRaisesRegex(AssertionError, "within64 native lines"):
            self.drain(fixture.driver())
        self.assertEqual(len(fixture.keys), 65)
        self.assertEqual(fixture.keys[0], (313, 2))
        self.assertTrue(all(key == (317, 0) for key in fixture.keys[1:]))


if __name__ == "__main__":
    unittest.main()
