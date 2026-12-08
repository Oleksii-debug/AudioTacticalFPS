"""Pure contracts for choosing a single modal on director failure."""
import importlib.util
from pathlib import Path
import unittest


_spec = importlib.util.spec_from_file_location(
    "native_director_probe", Path(__file__).with_name("native_nvda_research_smoke.py"))
_probe = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_probe)
choose = _probe.director_modal_to_close


class Modal:
    def __init__(self, handle):
        self.handle = handle

    def GetHandle(self):
        return self.handle


class DirectorModalCleanupTests(unittest.TestCase):
    def setUp(self):
        self.assistant = Modal(1)
        self.studio = Modal(2)
        self.error = Modal(3)
        self.stack = [self.assistant, self.studio]

    def test_child_before_parent_even_if_parent_is_foreground(self):
        self.assertIs(choose([self.assistant, self.studio], self.stack, 1),
                      self.studio)

    def test_known_stack_independent_of_enumeration(self):
        self.assertIs(choose([self.studio, self.assistant], self.stack, 0),
                      self.studio)

    def test_unknown_foreground_error_before_known_child(self):
        self.assertIs(choose([self.assistant, self.studio, self.error], self.stack, 3),
                      self.error)

    def test_parent_only_after_child_has_returned(self):
        self.assertIs(choose([self.assistant], self.stack, 0), self.assistant)

    def test_empty_returns_none(self):
        self.assertIsNone(choose([], self.stack, 0))

    def test_unknown_modal_fallback(self):
        self.assertIs(choose([self.error], [], 0), self.error)


if __name__ == "__main__":
    unittest.main()
