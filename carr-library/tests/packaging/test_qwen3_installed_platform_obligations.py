"""Independent original-node contracts for the two complete UI modules."""
from __future__ import annotations
import importlib.util
import json
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    '_qwen3_installed_platform_receiver', ROOT / 'scripts/qualify_res09_qwen3_installed_source.py')
receiver = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(receiver)

# Exact node IDs from both original152c full-module logs, not generated from
# the receiver manifest or its classification code.
NODES = (
    "tests/ui/test_keyboard_labels.py::test_language_uses_current_frame[uk-uk]",
    "tests/ui/test_keyboard_labels.py::test_language_uses_current_frame[en-en]",
    "tests/ui/test_keyboard_labels.py::test_language_uses_current_frame[sk-en]",
    "tests/ui/test_keyboard_labels.py::test_language_uses_current_frame[None-en]",
    "tests/ui/test_keyboard_labels.py::test_standalone_manager_defaults_to_english",
    "tests/ui/test_keyboard_labels.py::test_main_label_reuses_menu_translation[uk-\\u041d\\u043e\\u0432\\u0430 \\u0431\\u0456\\u0431\\u043b\\u0456\\u043e\\u0442\\u0435\\u043a\\u0430]",
    "tests/ui/test_keyboard_labels.py::test_main_label_reuses_menu_translation[en-New library]",
    "tests/ui/test_keyboard_labels.py::test_search_both_languages_and_shortcut[\\u043d\\u043e\\u0432\\u0430]",
    "tests/ui/test_keyboard_labels.py::test_search_both_languages_and_shortcut[NEW LIB]",
    "tests/ui/test_keyboard_labels.py::test_search_both_languages_and_shortcut[ ctrl+n ]",
    "tests/ui/test_keyboard_labels.py::test_search_both_languages_and_shortcut[]",
    "tests/ui/test_keyboard_labels.py::test_search_does_not_return_unrelated_command",
    "tests/ui/test_keyboard_labels.py::test_reader_command_and_unknown_fallback",
    "tests/ui/test_keyboard_labels.py::test_dialog_labels[Command context-\\u041a\\u043e\\u043d\\u0442\\u0435\\u043a\\u0441\\u0442 \\u043a\\u043e\\u043c\\u0430\\u043d\\u0434\\u0438]",
    "tests/ui/test_keyboard_labels.py::test_dialog_labels[Cancel-\\u0421\\u043a\\u0430\\u0441\\u0443\\u0432\\u0430\\u0442\\u0438]",
    "tests/ui/test_keyboard_labels.py::test_dialog_labels[Not assigned-\\u041d\\u0435 \\u043f\\u0440\\u0438\\u0437\\u043d\\u0430\\u0447\\u0435\\u043d\\u043e]",
    "tests/ui/test_keyboard_labels.py::test_dialog_labels[Command availability-\\u0414\\u043e\\u0441\\u0442\\u0443\\u043f\\u043d\\u0456\\u0441\\u0442\\u044c \\u043a\\u043e\\u043c\\u0430\\u043d\\u0434\\u0438]",
    "tests/ui/test_keyboard_labels.py::test_dialog_labels[&Run command-\\u0412\\u0438\\u043a\\u043e\\u043d\\u0430\\u0442\\u0438 \\u043a\\u043e\\u043c\\u0430\\u043d\\u0434\\u0443 (&R)]",
    "tests/ui/test_keyboard_labels.py::test_dialog_labels[unavailable-\\u043d\\u0435\\u0434\\u043e\\u0441\\u0442\\u0443\\u043f\\u043d\\u043e]",
    "tests/ui/test_keyboard_labels.py::test_unknown_diagnostic_is_not_discarded",
    "tests/ui/test_keyboard_labels.py::test_native_ukrainian_keyboard_dialog_and_launcher",
    "tests/ui/test_main_menu_language.py::test_ukrainian_main_menu_switch_preserves_commands_and_saved_shortcuts",
    "tests/ui/test_main_menu_language.py::test_ukrainian_action_access_keys[&Save current changes-\\u0417\\u0431\\u0435\\u0440\\u0435\\u0433\\u0442\\u0438 \\u043f\\u043e\\u0442\\u043e\\u0447\\u043d\\u0456 \\u0437\\u043c\\u0456\\u043d\\u0438 (&S)]",
    "tests/ui/test_main_menu_language.py::test_ukrainian_action_access_keys[Save &all changes-\\u0417\\u0431\\u0435\\u0440\\u0435\\u0433\\u0442\\u0438 \\u0432\\u0441\\u0456 \\u0437\\u043c\\u0456\\u043d\\u0438 (&A)]",
    "tests/ui/test_main_menu_language.py::test_ukrainian_action_access_keys[&New reading copy...-\\u041d\\u043e\\u0432\\u0430 \\u043a\\u043e\\u043f\\u0456\\u044f \\u0434\\u043b\\u044f \\u0447\\u0438\\u0442\\u0430\\u043d\\u043d\\u044f... (&N)]",
    "tests/ui/test_main_menu_language.py::test_ukrainian_action_access_keys[&Import text as a reading copy...-\\u0406\\u043c\\u043f\\u043e\\u0440\\u0442\\u0443\\u0432\\u0430\\u0442\\u0438 \\u0442\\u0435\\u043a\\u0441\\u0442 \\u044f\\u043a \\u043a\\u043e\\u043f\\u0456\\u044e \\u0434\\u043b\\u044f \\u0447\\u0438\\u0442\\u0430\\u043d\\u043d\\u044f... (&I)]",
    "tests/ui/test_main_menu_language.py::test_ukrainian_action_access_keys[&Open saved reading copy...-\\u0412\\u0456\\u0434\\u043a\\u0440\\u0438\\u0442\\u0438 \\u0437\\u0431\\u0435\\u0440\\u0435\\u0436\\u0435\\u043d\\u0443 \\u043a\\u043e\\u043f\\u0456\\u044e \\u0434\\u043b\\u044f \\u0447\\u0438\\u0442\\u0430\\u043d\\u043d\\u044f... (&O)]",
    "tests/ui/test_main_menu_language.py::test_ukrainian_action_access_keys[&Read selected book...-\\u0427\\u0438\\u0442\\u0430\\u0442\\u0438 \\u0432\\u0438\\u0431\\u0440\\u0430\\u043d\\u0443 \\u043a\\u043d\\u0438\\u0436\\u043a\\u0443... (&R)]",
    "tests/ui/test_main_menu_language.py::test_ukrainian_action_access_keys[&Export reading positions and bookmarks...-\\u0415\\u043a\\u0441\\u043f\\u043e\\u0440\\u0442\\u0443\\u0432\\u0430\\u0442\\u0438 \\u043f\\u043e\\u0437\\u0438\\u0446\\u0456\\u0457 \\u0447\\u0438\\u0442\\u0430\\u043d\\u043d\\u044f \\u0439 \\u0437\\u0430\\u043a\\u043b\\u0430\\u0434\\u043a\\u0438... (&E)]",
    "tests/ui/test_main_menu_language.py::test_ukrainian_action_access_keys[&Import reading positions and bookmarks...-\\u0406\\u043c\\u043f\\u043e\\u0440\\u0442\\u0443\\u0432\\u0430\\u0442\\u0438 \\u043f\\u043e\\u0437\\u0438\\u0446\\u0456\\u0457 \\u0447\\u0438\\u0442\\u0430\\u043d\\u043d\\u044f \\u0439 \\u0437\\u0430\\u043a\\u043b\\u0430\\u0434\\u043a\\u0438... (&I)]",
    "tests/ui/test_main_menu_language.py::test_ukrainian_action_access_keys[Tasks and &resources...-\\u0417\\u0430\\u0432\\u0434\\u0430\\u043d\\u043d\\u044f \\u0439 \\u0440\\u0435\\u0441\\u0443\\u0440\\u0441\\u0438... (&R)]",
    "tests/ui/test_main_menu_language.py::test_ukrainian_action_access_keys[&Find a command...-\\u0417\\u043d\\u0430\\u0439\\u0442\\u0438 \\u043a\\u043e\\u043c\\u0430\\u043d\\u0434\\u0443... (&F)]",
    "tests/ui/test_main_menu_language.py::test_ukrainian_action_access_keys[&Keyboard shortcuts...-\\u041a\\u043b\\u0430\\u0432\\u0456\\u0430\\u0442\\u0443\\u0440\\u043d\\u0456 \\u0441\\u043a\\u043e\\u0440\\u043e\\u0447\\u0435\\u043d\\u043d\\u044f... (&K)]",
    "tests/ui/test_main_menu_language.py::test_ukrainian_action_access_keys[&Interface language...-\\u041c\\u043e\\u0432\\u0430 \\u0456\\u043d\\u0442\\u0435\\u0440\\u0444\\u0435\\u0439\\u0441\\u0443... (&I)]",
    "tests/ui/test_main_menu_language.py::test_ukrainian_action_access_keys[New library-\\u041d\\u043e\\u0432\\u0430 \\u0431\\u0456\\u0431\\u043b\\u0456\\u043e\\u0442\\u0435\\u043a\\u0430]",
    "tests/ui/test_main_menu_language.py::test_ukrainian_action_access_keys[Unknown &command-Unknown &command]",
    "tests/ui/test_main_menu_language.py::test_ukrainian_action_access_keys[A && B-A && B]",
    "tests/ui/test_main_menu_language.py::test_localized_menu_roundtrip_keeps_command_identity_and_custom_shortcut",
    "tests/ui/test_main_menu_language.py::test_menu_language_rejects_unsupported_locale",
)
KEYBOARD = 'tests/ui/test_keyboard_labels.py'
MENU = 'tests/ui/test_main_menu_language.py'
NATIVE = {
    KEYBOARD + '::test_native_ukrainian_keyboard_dialog_and_launcher':
        'Requires native Windows controls; NVDA is separate.',
    MENU + '::test_ukrainian_main_menu_switch_preserves_commands_and_saved_shortcuts':
        'Requires a native Windows desktop',
}


def observation(suite, platform):
    root = ET.Element('testsuites')
    group = ET.SubElement(root, 'testsuite', name='pytest')
    for node in NODES:
        if not node.startswith(suite + '::'):
            continue
        case = ET.SubElement(group, 'testcase', classname=suite[:-3].replace('/', '.'),
                             name=node.split('::', 1)[1], time='0.01')
        if platform == 'linux' and node in NATIVE:
            ET.SubElement(case, 'skipped', type='pytest.skip', message=NATIVE[node])
    return root


class InstalledPlatformObligations(unittest.TestCase):
    def setUp(self):
        self.manifest = receiver.platform_inventory()

    def admit(self, root, suite=KEYBOARD, platform='linux', exit_code=0):
        return receiver.validate_mixed_junit(ET.tostring(root, encoding='utf-8'),
                                             suite, platform, self.manifest, exit_code)

    def test_complete_original_node_inventory_both_platforms(self):
        self.assertEqual(tuple(self.manifest['mixed_platform']['node_ids']), NODES)
        for platform, passed, skipped in (('linux', 37, 2), ('windows', 39, 0)):
            with self.subTest(platform=platform):
                rows = [self.admit(observation(suite, platform), suite, platform)
                        for suite in (KEYBOARD, MENU)]
                self.assertEqual(sum(row['passed'] for row in rows), passed)
                self.assertEqual(sum(row['skipped'] for row in rows), skipped)
                self.assertEqual(sum(len(row['node_results']) for row in rows), 39)

    def test_missing_duplicate_and_substituted_nodes_are_refused(self):
        for mutation in ('missing', 'duplicate', 'substitute'):
            with self.subTest(mutation=mutation):
                root = observation(KEYBOARD, 'linux')
                group = root.find('testsuite')
                if mutation == 'missing':
                    group.remove(group[0])
                elif mutation == 'duplicate':
                    group[1].set('name', group[0].get('name'))
                else:
                    group[0].set('name', 'test_unreviewed')
                with self.assertRaisesRegex(AssertionError, 'omitted, duplicated or added'):
                    self.admit(root)

    def test_equal_skip_count_on_wrong_node_is_refused(self):
        root = observation(KEYBOARD, 'linux')
        cases = list(root.iter('testcase'))
        skipped = cases[-1].find('skipped')
        cases[-1].remove(skipped)
        cases[0].append(skipped)
        with self.assertRaisesRegex(AssertionError, 'skip set'):
            self.admit(root)

    def test_actual_skip_reasons_must_match_both_literal_source_guards(self):
        for suite in (KEYBOARD, MENU):
            for reason in ('', 'wx missing', 'Requires a different platform'):
                with self.subTest(suite=suite, reason=reason):
                    root = observation(suite, 'linux')
                    root.find('.//skipped').set('message', reason)
                    with self.assertRaisesRegex(AssertionError, 'skip reason'):
                        self.admit(root, suite)

    def test_windows_must_execute_every_native_case(self):
        for suite in (KEYBOARD, MENU):
            with self.subTest(suite=suite):
                root = observation(suite, 'linux')
                with self.assertRaisesRegex(AssertionError, 'skip set'):
                    self.admit(root, suite, 'windows')

    def test_failure_error_xfail_and_duplicate_skip_are_refused(self):
        for kind in ('failure', 'error', 'xfail', 'duplicate-skip'):
            with self.subTest(kind=kind):
                root = observation(KEYBOARD, 'linux')
                if kind in ('failure', 'error'):
                    ET.SubElement(root.find('.//testcase'), kind, message='Actual failure')
                elif kind == 'xfail':
                    root.find('.//skipped').set('type', 'pytest.xfail')
                else:
                    ET.SubElement(list(root.iter('testcase'))[-1], 'skipped',
                                  type='pytest.skip', message=NATIVE[next(iter(NATIVE))])
                with self.assertRaises(AssertionError):
                    self.admit(root)

    def test_nonzero_and_noninteger_child_exit_are_refused(self):
        for code in (1, 2, 5, -9, True, False, '0', None):
            with self.subTest(code=code), self.assertRaisesRegex(AssertionError, 'exit successfully'):
                self.admit(observation(KEYBOARD, 'linux'), exit_code=code)

    def test_same_names_from_another_module_are_refused(self):
        root = observation(KEYBOARD, 'linux')
        root.find('.//testcase').set('classname', 'tests.ui.other')
        with self.assertRaisesRegex(AssertionError, 'source identity'):
            self.admit(root)

    def test_absent_malformed_and_oversized_junit_are_refused(self):
        for raw in (None, b'', b'<testsuites', b'<other/>', b'x' * (256 * 1024 + 1)):
            with self.subTest(raw=repr(raw[:30]) if raw is not None else None):
                with self.assertRaises((AssertionError, ET.ParseError)):
                    receiver.validate_mixed_junit(raw, KEYBOARD, 'linux', self.manifest, 0)

    def test_no_strict_module_or_unreviewed_platform_can_borrow_the_exception(self):
        for suite, platform in (('tests/test_installed_setup.py', 'linux'),
                                (KEYBOARD, 'darwin'), (KEYBOARD, 'win32')):
            with self.subTest(suite=suite, platform=platform):
                with self.assertRaisesRegex(AssertionError, 'scope'):
                    self.admit(observation(KEYBOARD, 'linux'), suite, platform)


if __name__ == '__main__':
    unittest.main(verbosity=2)
