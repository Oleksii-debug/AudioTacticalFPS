"""False-positive and ownership boundaries for the independent reader probe.

Synthetic WAVs test the receipt analyzer, never assert native reader success.
The separate Windows workflow executes the original packaged application.
"""
from hashlib import sha256
import importlib.util
import json
import math
import os
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile


ROOT = Path(__file__).resolve().parents[2]


def load(name):
    path = ROOT / 'scripts' / (name + '.py')
    spec = importlib.util.spec_from_file_location('test_' + name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


probe = load('windows_thorium_reader_smoke')
prepare = load('prepare_thorium_acceptance')
control = load('res13_reader_control')


class NativeReceiptContracts(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory(prefix='thorium-contract-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def test_native_digit_shortcut_has_scan_identity_and_balanced_modifier(self):
        scans = {17: 0x1D, ord('2'): 0x03}
        mapped = []
        def mapping(key, mode):
            mapped.append((key, mode))
            return scans[key]
        rows = probe.native_key_sequence(ord('2'), True, mapping)
        self.assertEqual([(r['vk'], r['scan'], r['flags']) for r in rows],
                         [(17, 0x1D, 8), (50, 3, 8), (50, 3, 10), (17, 0x1D, 10)])
        self.assertTrue(all(mode == 4 for _, mode in mapped))

    def test_native_key_rejects_missing_or_unsupported_scan_before_injection(self):
        for scan in (0, 0xE145):
            with self.subTest(scan=scan), self.assertRaisesRegex(AssertionError, 'scan identity'):
                probe.native_key_sequence(32, False, lambda key, mode: scan)

    def test_native_extended_key_preserves_both_prefix_and_release(self):
        rows = probe.native_key_sequence(39, False, lambda key, mode: 0xE04D)
        self.assertEqual([(r['scan'], r['flags']) for r in rows], [(0x4D, 9), (0x4D, 11)])

    def nvda_event(self, kind, when, name='TTS options', *, pid=123):
        return dict(kind=kind, target_pid=pid, perf_counter_ns=when,
                    focus=dict(process_id=pid, name=name, states=['FOCUSED']),
                    **({'text': ['TTS options', 'button']} if kind == 'speech' else {}))

    def test_uia_focus_alone_or_stale_nvda_speech_cannot_release_native_key(self):
        focus = self.nvda_event('focus', 200)
        for events in ([], [focus], [self.nvda_event('speech', 190), focus],
                       [self.nvda_event('focus', 100), self.nvda_event('speech', 110)]):
            with self.subTest(events=events):
                self.assertIsNone(probe.observed_nvda_focus(events, target_pid=123,
                                                           name='TTS options', since_ns=150))

    def test_later_different_nvda_target_or_foreign_process_rejects_old_match(self):
        good = [self.nvda_event('focus', 200), self.nvda_event('speech', 210)]
        for later in (self.nvda_event('focus', 220, 'toolbar'), self.nvda_event('focus', 220, pid=456)):
            with self.subTest(later=later):
                self.assertIsNone(probe.observed_nvda_focus(good + [later], target_pid=123,
                                                           name='TTS options', since_ns=150))

    def test_actual_owned_focus_followed_by_its_speech_releases_target(self):
        focus, speech = self.nvda_event('focus', 200), self.nvda_event('speech', 210)
        self.assertEqual(probe.observed_nvda_focus([focus, speech], target_pid=123,
                                                  name='TTS options', since_ns=150),
                         dict(focus=focus, speech=speech))

    def renamed_focus_fixture(self, *, already_observed=False, tab_leaves=True):
        actions, record = [], dict(keyboard_events=[])
        old_name = 'Play Readaloud' if already_observed else 'Pause Readaloud'
        events = [self.nvda_event('focus', 200, old_name), self.nvda_event('speech', 210, 'Play Readaloud')]
        class Element:
            CurrentName = 'Play Readaloud'
            CurrentHasKeyboardFocus = True
            def SetFocus(self):
                actions.append(('focus', self.CurrentName))
                if not self.CurrentHasKeyboardFocus:
                    events.extend([dict(kind='focus',target_pid=123,perf_counter_ns=400,
                        focus=dict(process_id=123,name=self.CurrentName,states=['FOCUSED'])),
                        dict(kind='speech',target_pid=123,perf_counter_ns=410,text=['Play Readaloud'],
                             focus=dict(process_id=123,name=self.CurrentName,states=['FOCUSED']))])
                self.CurrentHasKeyboardFocus = True
        element = Element()
        def key(code):
            actions.append(('key', code))
            record['keyboard_events'].append(dict(vk=code, control=False, hwnd=456, perf_counter_ns=250))
            if tab_leaves:
                element.CurrentHasKeyboardFocus = False
        def wait(action, message, seconds):
            for _ in range(4):
                result = action()
                if result:
                    return result
            raise TimeoutError(message)
        desktop = SimpleNamespace(hwnd=456, user=SimpleNamespace(GetForegroundWindow=lambda: 456),
            pid=lambda hwnd:123, process=SimpleNamespace(pid=123,_process_ids=lambda:[123]),
            support=SimpleNamespace(read_events=lambda path:events), events=self.root/'events.ndjson',
            record=record, key=key, wait=wait, describe=lambda el:dict(runtime_id=[1,2,3],
                name=el.CurrentName, focused=el.CurrentHasKeyboardFocus))
        return desktop, element, actions

    def test_renamed_focused_button_gets_real_departure_before_new_focus_observation(self):
        desktop, element, actions = self.renamed_focus_fixture()
        with patch.object(probe, 'perf_counter_ns', side_effect=[300,500]), \
             patch.object(probe, 'monotonic', side_effect=[1,1.1,1.3]):
            probe.NativeDesktop.focus(desktop, element)
        self.assertEqual(actions, [('key',9),('focus','Play Readaloud')])
        reentry = desktop.record['focus_reentries'][0]
        self.assertTrue(reentry['before']['focused'])
        self.assertFalse(reentry['after_tab']['focused'])
        self.assertEqual(reentry['requested_after_ns'],300)
        observed = desktop.record['focus_observations'][0]
        self.assertEqual(observed['requested_after_ns'],300)
        self.assertEqual(observed['focus']['perf_counter_ns'],400)
        self.assertEqual(observed['speech']['perf_counter_ns'],410)

    def test_matching_observed_focus_does_not_inject_unneeded_tab(self):
        desktop, element, actions = self.renamed_focus_fixture(already_observed=True)
        with patch.object(probe, 'perf_counter_ns', return_value=500), \
             patch.object(probe, 'monotonic', side_effect=[1,1.1,1.3]):
            probe.NativeDesktop.focus(desktop, element)
        self.assertEqual(actions,[('focus','Play Readaloud')])
        self.assertNotIn('focus_reentries',desktop.record)

    def test_failed_native_focus_departure_cannot_reuse_old_focus_event(self):
        desktop, element, actions = self.renamed_focus_fixture(tab_leaves=False)
        with self.assertRaisesRegex(TimeoutError,'native Tab did not leave'):
            probe.NativeDesktop.focus(desktop,element)
        self.assertEqual(actions,[('key',9)])
        self.assertNotIn('focus_observations',desktop.record)

    def caption_rows(self):
        document = dict(name='Thorium - Audio project', role=probe.DOCUMENT,
                        runtime_id=[1, 2, 1], process_id=123)
        caption = dict(name=probe.FIRST, role=probe.TEXT, offscreen=False,
                       runtime_id=[1, 2, 9], process_id=123)
        return caption, document

    def chapter_fixture(self, format_name='epub'):
        epub = format_name == 'epub'
        name, identity, role = ('Closing Narrator: The final line.', 'chapter-2', 'SECTION') if epub else (
            'Closing', 'par-interval-4', 'PARAGRAPH')
        outer = dict(name='Thorium - Audio project', role=probe.DOCUMENT, runtime_id=[1, 1], process_id=123)
        document = dict(outer, name='Audio project' if epub else 'book.smil', runtime_id=[1, 2])
        row = dict(name=name, role=probe.GROUP, runtime_id=[1, 2, 4], process_id=123,
                   automation_id=identity, class_name='r2-link-target r2-no-focus-outline',
                   enabled=True, focusable=True, offscreen=False, focused=False)
        focus, speech = self.nvda_event('focus', 300, name), self.nvda_event('speech', 310, name)
        focus['focus']['role'] = speech['focus']['role'] = role
        speech['text'] = [name]
        events = [focus, speech]
        record = dict(role='product', format=format_name, title='Audio project',
            chapter_document_name=document['name'], keyboard_events=[
            dict(vk=13, control=False, hwnd=456, perf_counter_ns=100)], focus_observations=[])
        def wait(action, message, seconds):
            self.assertEqual(seconds, 8)
            for _ in range(10):
                result = action()
                if result:
                    return result
            raise TimeoutError(message)
        desktop = SimpleNamespace(hwnd=456, user=SimpleNamespace(GetForegroundWindow=lambda: 456),
            pid=lambda hwnd:123, process=SimpleNamespace(pid=123, _process_ids=lambda:[123]),
            support=SimpleNamespace(read_events=lambda path:events), events=self.root/'chapter.ndjson',
            record=record, main_document=outer, wait=wait, last=[row, document],
            elements=lambda:[('chapter', row)], caption_ancestors=lambda element:[document],
            describe=lambda element:dict(row))
        return desktop, row, document, events

    def chapter_clock(self):
        counter = [0]
        def tick():
            counter[0] += 1
            return counter[0] / 10
        return tick

    def test_chapter_document_name_is_bound_to_the_original_package(self):
        epub, daisy = self.root / 'original.epub', self.root / 'original.zip'
        with zipfile.ZipFile(epub, 'w') as archive:
            archive.writestr('EPUB/package.opf', '<package xmlns:dc="http://purl.org/dc/elements/1.1/">'
                             '<dc:title>Audio project</dc:title></package>')
        with zipfile.ZipFile(daisy, 'w') as archive:
            archive.writestr('book.smil', '<smil/>')
        self.assertEqual(probe.chapter_document_name(epub, 'epub'), 'Audio project')
        self.assertEqual(probe.chapter_document_name(daisy, 'daisy-2.02'), 'book.smil')
        for entries in ([], ['first.smil', 'second.smil']):
            with self.subTest(entries=entries):
                with zipfile.ZipFile(daisy, 'w') as archive:
                    for entry in entries:
                        archive.writestr(entry, '<smil/>')
                with self.assertRaisesRegex(AssertionError, 'one exact original SMIL entry'):
                    probe.chapter_document_name(daisy, 'daisy-2.02')
        with self.assertRaisesRegex(AssertionError, 'format is not admitted'):
            probe.chapter_document_name(daisy, 'unsupported')

    def test_retained_daisy_rows_require_exact_smil_document_and_fresh_owned_focus(self):
        # Raw values from run48366779578/artifact16313114536. The previous
        # rejected observation did not retain target ancestry: [document]
        # below is a modeled nearest-parent connection, not historical proof.
        retained = {'provider': {'runtime_id': [42, 459184, 4, 7, 4, 32],
                      'name': 'Closing',
                      'role': 50026,
                      'automation_id': 'par-interval-4',
                      'class_name': 'smil-par r2-no-focus-outline',
                      'process_id': 6528,
                      'enabled': True,
                      'focusable': True,
                      'focused': True,
                      'offscreen': False,
                      'bounds': [272, 530, 812, 576]},
         'document': {'runtime_id': [42, 459184, 4, 7, 4, 1],
                      'name': 'book.smil',
                      'role': 50030,
                      'automation_id': 'RootWebArea',
                      'class_name': '',
                      'process_id': 6528,
                      'enabled': True,
                      'focusable': True,
                      'focused': False,
                      'offscreen': False,
                      'bounds': [88, 206, 996, 631]},
         'outer': {'runtime_id': [42, 459184, 4, 5, 1, 1],
                   'name': 'Thorium - Audio project',
                   'role': 50030,
                   'automation_id': 'RootWebArea',
                   'class_name': '',
                   'process_id': 6528,
                   'enabled': True,
                   'focusable': True,
                   'focused': False,
                   'offscreen': False,
                   'bounds': [38, 61, 1046, 750]},
         'events': [{'sequence': 56,
                     'kind': 'focus',
                     'monotonic_ns': 466317789900,
                     'perf_counter_ns': 466317790200,
                     'nvda_pid': 3084,
                     'target_pid': 6528,
                     'focus': {'process_id': 6528,
                               'hwnd': 459184,
                               'name': 'Closing',
                               'value': '',
                               'text_info': None,
                               'role': 'PARAGRAPH',
                               'states': ['FOCUSABLE', 'FOCUSED']}},
                    {'sequence': 57,
                     'kind': 'speech',
                     'monotonic_ns': 466324662400,
                     'perf_counter_ns': 466324662600,
                     'nvda_pid': 3084,
                     'target_pid': 6528,
                     'focus': {'process_id': 6528,
                               'hwnd': 459184,
                               'name': 'Closing',
                               'value': '',
                               'text_info': None,
                               'role': 'PARAGRAPH',
                               'states': ['FOCUSABLE', 'FOCUSED']},
                     'text': ['clickable  ',
                              'main content  ',
                              'main landmark  ',
                              'frame  ',
                              '  ',
                              'separator  ',
                              'Closing  '],
                     'command_types': ['LangChangeCommand', 'LangChangeCommand']}],
         'since_ns': 465211009200}
        row, document, outer = retained['provider'], retained['document'], retained['outer']
        def accepted(candidate, parent, expected='book.smil'):
            return probe.native_chapter_candidate(candidate, 'Closing', 'par-interval-4', [parent],
                                                   'Audio project', outer, expected)
        self.assertTrue(accepted(row, document))
        for parent in (dict(document, name='Audio project'), dict(document, name='other.smil'),
                       dict(document, process_id=999), outer):
            with self.subTest(parent=parent):
                self.assertFalse(accepted(row, parent))
        other = self.root / 'mismatched-original.zip'
        with zipfile.ZipFile(other, 'w') as archive:
            archive.writestr('other.smil', '<smil/>')
        self.assertFalse(accepted(row, document, probe.chapter_document_name(other, 'daisy-2.02')))
        self.assertFalse(accepted(dict(row, process_id=999), document))
        events = retained['events']
        result = probe.observed_nvda_focus(events, target_pid=6528, name='Closing', since_ns=retained['since_ns'])
        self.assertEqual(result, dict(focus=events[0], speech=events[1]))
        self.assertEqual(result['focus']['focus']['role'], 'PARAGRAPH')
        self.assertIsNone(probe.observed_nvda_focus(events, target_pid=999, name='Closing',
                                                   since_ns=retained['since_ns']))
        self.assertIsNone(probe.observed_nvda_focus(events, target_pid=6528, name='Closing',
                                                   since_ns=events[1]['perf_counter_ns'] + 1))

    def test_chapter_target_requires_current_owned_destination_and_book_document(self):
        desktop, row, document, _ = self.chapter_fixture()
        def accepted(candidate, ancestors):
            return probe.native_chapter_candidate(candidate, row['name'], 'chapter-2', ancestors,
                                                   'Audio project', desktop.main_document, 'Audio project')
        self.assertTrue(accepted(row, [document]))
        for delta in (dict(name='Closing'), dict(role=probe.TEXT), dict(offscreen=True), dict(enabled=False), dict(focusable=False),
                      dict(automation_id='chapter-1'), dict(process_id=456)):
            with self.subTest(delta=delta):
                self.assertFalse(accepted(dict(row, **delta), [document]))
        for ancestors in ([], [desktop.main_document], [dict(document, name='Another book')],
                          [dict(document, process_id=456)], [document] * 65):
            with self.subTest(ancestors=ancestors):
                self.assertFalse(accepted(row, ancestors))

    def test_chapter_settlement_waits_for_deferred_real_content_focus_without_input(self):
        for format_name in ('epub', 'daisy-2.02'):
            with self.subTest(format_name=format_name):
                desktop, row, document, good = self.chapter_fixture(format_name)
                reads = []
                toolbar = [self.nvda_event('focus', 200, 'Activate Readaloud'),
                           self.nvda_event('speech', 210, 'Activate Readaloud')]
                def read(path):
                    reads.append(path)
                    return toolbar if len(reads) <= 2 else toolbar + good
                desktop.support.read_events = read
                original_keys = list(desktop.record['keyboard_events'])
                with patch.object(probe, 'monotonic', side_effect=self.chapter_clock()), \
                     patch.object(probe, 'perf_counter_ns', return_value=500):
                    result = probe.wait_chapter_navigation(desktop)
                self.assertGreater(len(reads), 2)
                self.assertEqual(result['focus'], good[0])
                self.assertEqual(result['speech'], good[1])
                self.assertEqual(result['provider'], row)
                self.assertFalse(result['provider']['focused'])  # Raw nested UIA state remains truthful.
                self.assertEqual(result['navigation_key_index'], 0)
                self.assertEqual(result['requested_after_ns'], 100)
                self.assertEqual(desktop.record['keyboard_events'], original_keys)
                self.assertEqual(desktop.record['chapter_navigation_focus'], result)
                inputs = desktop.record['last_chapter_observation']
                self.assertEqual(inputs['targets'], [dict(provider=row, ancestors=[document], candidate_valid=True)])
                self.assertEqual(inputs['matching_nvda'], dict(focus=good[0], speech=good[1]))
                self.assertEqual(inputs['expected_document_name'], document['name'])

    def test_chapter_settlement_survives_temporary_outline_expiry_without_accepting_stale_focus(self):
        for format_name in ('epub', 'daisy-2.02'):
            for stale in (False, True):
                with self.subTest(format_name=format_name, stale=stale):
                    desktop, row, _, events = self.chapter_fixture(format_name)
                    expired = dict(row, class_name='smil-par r2-no-focus-outline' if format_name == 'daisy-2.02'
                                   else 'r2-no-focus-outline', focused=True)
                    reads = []
                    def elements():
                        reads.append(True)
                        return [('chapter', row if len(reads) == 1 else expired)]
                    desktop.elements = elements
                    desktop.describe = lambda element: dict(expired)
                    if stale:
                        events[0]['perf_counter_ns'], events[1]['perf_counter_ns'] = 50, 60
                    original_keys = list(desktop.record['keyboard_events'])
                    with patch.object(probe, 'monotonic', side_effect=self.chapter_clock()), \
                         patch.object(probe, 'perf_counter_ns', return_value=500):
                        if stale:
                            with self.assertRaisesRegex(TimeoutError, 'chapter destination focus'):
                                probe.wait_chapter_navigation(desktop)
                            self.assertNotIn('chapter_navigation_focus', desktop.record)
                        else:
                            result = probe.wait_chapter_navigation(desktop)
                            self.assertGreater(len(reads), 1)
                            self.assertEqual(result['provider'], expired)
                            self.assertEqual(result['after'], expired)
                            self.assertEqual(result['focus'], events[0])
                            self.assertEqual(result['speech'], events[1])
                    self.assertEqual(desktop.record['keyboard_events'], original_keys)

    def test_chapter_settlement_rejects_stale_link_toolbar_or_incomplete_focus(self):
        desktop, row, _, good = self.chapter_fixture()
        wrong_role = json.loads(json.dumps(good))
        wrong_role[0]['focus']['role'] = 'LINK'
        stale = json.loads(json.dumps(good))
        stale[0]['perf_counter_ns'], stale[1]['perf_counter_ns'] = 50, 60
        foreign = json.loads(json.dumps(good))
        foreign[0]['focus']['process_id'] = 456
        for events in ([], good[:1], stale, wrong_role, foreign,
                       good + [self.nvda_event('focus', 400, 'Activate Readaloud')]):
            with self.subTest(events=events), patch.object(probe, 'monotonic', side_effect=self.chapter_clock()):
                desktop.support.read_events = lambda path: events
                with self.assertRaisesRegex(TimeoutError, 'chapter destination focus'):
                    probe.wait_chapter_navigation(desktop)
                self.assertNotIn('chapter_navigation_focus', desktop.record)
                self.assertEqual(desktop.record['last_chapter_observation']['expected_name'], row['name'])
                self.assertEqual(desktop.record['last_chapter_observation']['latest_nvda_focus'],
                                 next((r for r in reversed(events) if r.get('kind') == 'focus'), None))

    def test_chapter_settlement_refuses_foreign_foreground_and_ambiguous_source(self):
        desktop, row, _, _ = self.chapter_fixture()
        desktop.user.GetForegroundWindow = lambda:999
        with self.assertRaisesRegex(AssertionError, 'owned foreground'):
            probe.wait_chapter_navigation(desktop)
        desktop.user.GetForegroundWindow = lambda:456
        desktop.elements = lambda:[('first',row), ('duplicate',dict(row, runtime_id=[1, 2, 5]))]
        with self.assertRaisesRegex(AssertionError, 'destination is ambiguous'):
            probe.wait_chapter_navigation(desktop)
        self.assertNotIn('chapter_navigation_focus', desktop.record)

    def test_chapter_settlement_cannot_accept_control_or_an_unrelated_native_key(self):
        desktop, _, _, _ = self.chapter_fixture()
        desktop.record['role'] = 'experimental-control'
        with self.assertRaisesRegex(AssertionError, 'retained product'):
            probe.wait_chapter_navigation(desktop)
        desktop.record['role'] = 'product'
        for delta in (dict(vk=9), dict(control=True), dict(hwnd=999)):
            with self.subTest(delta=delta):
                desktop.record['keyboard_events'][0] = dict(vk=13, control=False, hwnd=456,
                                                           perf_counter_ns=100) | delta
                with self.assertRaisesRegex(AssertionError, 'preceding owned native TOC Return'):
                    probe.wait_chapter_navigation(desktop)

    def test_caption_accepts_exact_visible_outer_reader_text(self):
        caption, document = self.caption_rows()
        ancestors = [dict(role=50026, name='', runtime_id=[1, 2, 8], process_id=123), document]
        self.assertTrue(probe.native_caption_candidate(caption, probe.FIRST, ancestors, document))

    def test_new_same_text_book_webview_cannot_substitute_for_reader_caption(self):
        caption, document = self.caption_rows()
        # A re-created source span has a new runtime ID and the exact text. Its
        # nearest native document still identifies the embedded publication.
        embedded = dict(document, name='Audio project', runtime_id=[1, 4, 1])
        self.assertFalse(probe.native_caption_candidate(caption, probe.FIRST, [embedded, document], document))

    def test_caption_refuses_foreign_hidden_or_nontext_provider(self):
        caption, document = self.caption_rows()
        for changed in (dict(name=probe.SECOND), dict(role=50026), dict(offscreen=True), dict(process_id=456)):
            with self.subTest(changed=changed):
                self.assertFalse(probe.native_caption_candidate(dict(caption, **changed), probe.FIRST,
                                                                [document], document))
        for ancestors in ([], [dict(document, runtime_id=[1, 3, 1])], [dict(document, process_id=456)]):
            with self.subTest(ancestors=ancestors):
                self.assertFalse(probe.native_caption_candidate(caption, probe.FIRST, ancestors, document))

    def test_epub_and_fulltext_control_keep_literal_text_contracts(self):
        epub = probe.caption_contract('epub', 'product')
        self.assertEqual(epub['expected'], ['Exact &lt;source&gt; &amp; preserved words.', probe.SECOND, probe.THIRD])
        self.assertEqual(epub['source_sentences'], [probe.FIRST, probe.SECOND, probe.THIRD])
        self.assertEqual(epub['source_ids'], ['interval-1', 'interval-3', 'interval-4'])
        self.assertEqual(epub['source_sentence_captions'], 'LITERAL_HIGHLIGHT_WITH_ESCAPED_OUTER_CAPTION')
        self.assertEqual(epub['limitations'], ['THORIUM_3_5_1_OVERLAY_ESCAPES_LITERAL_TEXT',
                                              'THORIUM_STOP_RESETS_PAGINATED_EPUB_POSITION'])
        control = probe.caption_contract('daisy-2.02', 'experimental-control', 'audioFullText')
        self.assertEqual(control['expected'], [probe.CONTROL])
        self.assertEqual(control['kind'], 'CONTROL_TEXT')

    def source_rows(self):
        caption, outer = self.caption_rows()
        document = dict(outer, name='Audio project', runtime_id=[1, 4, 1])
        row = dict(caption, role=probe.GROUP, runtime_id=[1, 4, 8], automation_id='interval-1',
                   class_name='r2-no-focus-outline active-line')
        return row, document

    def test_literal_source_requires_exact_active_interval_not_matching_page_text(self):
        row, document = self.source_rows()
        self.assertTrue(probe.native_source_candidate(row, probe.FIRST, 'interval-1', [document], document))
        for changed in (dict(name=probe.SECOND), dict(role=probe.TEXT), dict(class_name='inactive-line'),
                        dict(class_name='not-active-line'), dict(automation_id='interval-3'),
                        dict(process_id=456), dict(offscreen=True)):
            with self.subTest(changed=changed):
                self.assertFalse(probe.native_source_candidate(dict(row, **changed), probe.FIRST,
                                                               'interval-1', [document], document))

    def test_literal_highlight_from_another_native_document_is_refused(self):
        row, document = self.source_rows()
        for ancestors in ([], [dict(document, name='Different book')], [dict(document, runtime_id=[2, 4, 1])]):
            with self.subTest(ancestors=ancestors):
                self.assertFalse(probe.native_source_candidate(row, probe.FIRST, 'interval-1', ancestors, document))

    def test_escaped_overlay_needs_separate_literal_active_source_and_preserves_both(self):
        caption, outer = self.caption_rows()
        caption.update(name='Exact &lt;source&gt; &amp; preserved words.', automation_id='', class_name='')
        source, book = self.source_rows()
        current = [(object(), caption)]
        desktop = SimpleNamespace(elements=lambda: current, main_document=outer, book_document=book,
            caption_ancestors=lambda element: [book if element is source_element else outer],
            describe=lambda element: source, record={})
        def wait(action, message, seconds):
            result = action()
            if result is None:
                raise TimeoutError(message)
            return result
        desktop.wait = wait
        source_element = object()
        with self.assertRaises(TimeoutError):
            probe.wait_caption(desktop, caption['name'], set(), source_text=probe.FIRST, source_id='interval-1')
        current.append((source_element, source))
        result = probe.wait_caption(desktop, caption['name'], set(), source_text=probe.FIRST, source_id='interval-1')
        self.assertEqual(result['text'], caption['name'])
        self.assertEqual(result['provider']['name'], caption['name'])
        self.assertEqual(result['literal_source']['provider']['name'], probe.FIRST)
        self.assertEqual(result['literal_source']['after']['name'], probe.FIRST)
        self.assertNotEqual(result['text'], result['literal_source']['text'])

    def test_partial_text_daisy_declares_generated_labels_and_no_sentence_claim(self):
        contract = probe.caption_contract('daisy-2.02', 'product', 'audioPartText')
        self.assertEqual(contract['kind'], 'NATIVE_NAVIGATION_INTERVAL')
        self.assertEqual(contract['expected'], ['Архів &amp; letters', '... [2]', 'Closing'])
        self.assertEqual(contract['source_sentence_captions'], 'UNSUPPORTED_AUDIO_PART_TEXT_BY_PINNED_READER')
        self.assertEqual(contract['limitations'], ['THORIUM_3_5_1_DROPS_AUDIO_PART_TEXT',
                                                  'GENERATED_NAVIGATION_LABEL_RETAINS_ENCODED_ENTITY'])
        self.assertNotIn(probe.FIRST, contract['expected'])

    def test_caption_contract_refuses_reclassification_or_unadmitted_route(self):
        for args in (('daisy-2.02', 'product', 'audioFullText'),
                     ('daisy-2.02', 'experimental-control', 'audioPartText'),
                     ('epub', 'product', 'audioFullText'), ('daisy-3', 'product', None)):
            with self.subTest(args=args), self.assertRaises(AssertionError):
                probe.caption_contract(*args)

    def test_daisy_type_is_read_from_original_ncc_and_duplicate_is_refused(self):
        for index, content in enumerate((
            '<meta name="ncc:multimediaType" content="audioPartText"/>',
            '<meta name="ncc:multimediaType" content="audioPartText"/>' * 2)):
            book = self.root / ('original-' + str(index) + '.zip')
            with zipfile.ZipFile(book, 'x') as archive:
                archive.writestr('ncc.html', '<html><head>' + content + '</head></html>')
            before = book.read_bytes()
            if index == 0:
                self.assertEqual(probe.daisy_multimedia_type(book), 'audioPartText')
            else:
                with self.assertRaises(AssertionError):
                    probe.daisy_multimedia_type(book)
            self.assertEqual(book.read_bytes(), before)

    def test_pcm_phase_follows_real_speech_control_and_unchanged_play_state(self):
        record, actions = dict(keyboard_events=[]), []
        def key(code):
            actions.append(('key', code))
            record['keyboard_events'].append(dict(vk=code))
        desktop = SimpleNamespace(key=key)
        with patch.object(probe, 'sleep', side_effect=lambda seconds: actions.append(('wait', seconds))), \
             patch.object(probe, 'pause_state', side_effect=lambda obj, paused: actions.append(('paused', paused))), \
             patch.object(probe, 'perf_counter_ns', side_effect=[1000, 2000]):
            probe.audio_phase(desktop, record, 'unchanged-tone-window', tone=True)
        self.assertEqual(actions, [('key', 17), ('wait', .35), ('paused', False), ('wait', 1.6)])
        self.assertEqual(record['audio_phases'], [dict(name='unchanged-tone-window', start_ns=1000,
            end_ns=2000, tone=True, nvda_speech_control='OWNED_NATIVE_CONTROL_KEY', speech_key_index=0)])

    def test_original_owned_locator_is_copied_without_rewriting_utf8_or_state(self):
        profile, output = self.root/'profile', self.root/'evidence'
        output.mkdir()
        path = profile/'config-data-json/publication/owned/locator.json'
        path.parent.mkdir(parents=True)
        raw = json.dumps(dict(locator=dict(href='content.xhtml', locations=dict(cssSelector='#interval-4')),
                              title='Original Україна & <source>'), ensure_ascii=False).encode('utf-8')
        path.write_bytes(raw)
        result = probe.retained_reader_locator(profile,output,'before_close')
        self.assertEqual(path.read_bytes(),raw)
        self.assertEqual((output/result['artifact']).read_bytes(),raw)
        self.assertEqual(result['sha256'],sha256(raw).hexdigest())
        self.assertEqual(result['original'],json.loads(raw))
        self.assertEqual(result['source_path'],'config-data-json/publication/owned/locator.json')

    def test_missing_ambiguous_profile_output_or_oversized_locator_is_not_admitted(self):
        for kind in ('missing','ambiguous','profile-output','oversized'):
            with self.subTest(kind=kind):
                profile, output = self.root/kind, self.root/(kind+'-evidence')
                profile.mkdir()
                if kind == 'profile-output':
                    output = profile/'evidence'
                output.mkdir()
                path = profile/'config-data-json/publication/owned/locator.json'
                path.parent.mkdir(parents=True)
                if kind == 'ambiguous':
                    path.write_text('{}')
                    other = path.parent.parent/'second/locator.json';other.parent.mkdir();other.write_text('{}')
                elif kind == 'oversized':
                    path.write_bytes(b' ' * 131073)
                with self.assertRaises(AssertionError):
                    probe.retained_reader_locator(profile,output,'before_close')
                self.assertEqual(list(output.iterdir()),[])

    def test_first_source_locator_stays_failure_and_its_original_bytes_are_retained(self):
        profile, output = self.root/'profile', self.root/'evidence';output.mkdir()
        path = profile/'config-data-json/publication/owned/locator.json';path.parent.mkdir(parents=True)
        raw = b'{"locator":{"locations":{"cssSelector":"#interval-1"}}}'
        path.write_bytes(raw)
        with self.assertRaisesRegex(AssertionError,'last literal EPUB'):
            probe.retained_reader_locator(profile,output,'before_close')
        self.assertEqual(path.read_bytes(),raw)
        self.assertEqual((output/'reader-locator-before_close.json').read_bytes(),raw)

    def close_boundary_fixture(self, format_name, role, *, focused=True):
        record = dict(format=format_name,role=role,keyboard_events=[],audio_phases=[dict(name='existing')])
        actions = []
        button = dict(name='Play Readaloud',focused=focused,enabled=True,offscreen=False)
        def key(code):
            actions.append(('key',code));record['keyboard_events'].append(dict(vk=code))
        desktop = SimpleNamespace(activate=lambda name:actions.append(('activate',name)),
            find=lambda name,role:True,wait=lambda action,message:action(),key=key,
            snapshot=lambda phase:actions.append(('snapshot',phase)))
        return desktop,record,actions,button

    def test_only_product_epub_uses_paused_close_and_all_regular_phases_remain(self):
        for format_name,role in (('epub','product'),('epub','experimental-control'),
                                 ('daisy-2.02','product'),('daisy-2.02','experimental-control')):
            with self.subTest(format_name=format_name,role=role):
                desktop,record,actions,button = self.close_boundary_fixture(format_name,role)
                with patch.object(probe,'pause_state',return_value=(None,button)), \
                     patch.object(probe,'sleep'),patch.object(probe,'perf_counter_ns',side_effect=[1000,2000]):
                    probe.prepare_native_close(desktop,record)
                self.assertEqual(record['audio_phases'],[dict(name='existing')])
                if (format_name,role)==('epub','product'):
                    self.assertEqual(actions,[('activate','Pause Readaloud'),('key',17),('snapshot','paused_before_close')])
                    self.assertEqual(record['close_state'],'PAUSED_AT_CURRENT_SOURCE')
                    self.assertEqual(record['close_boundary_pause']['start_ns'],1000)
                    self.assertEqual(record['close_boundary_pause']['end_ns'],2000)
                else:
                    self.assertEqual(actions,[('activate','Stop Readaloud'),('snapshot','stopped_before_close')])
                    self.assertEqual(record['close_state'],'STOPPED_BEFORE_CLOSE')
                    self.assertNotIn('close_boundary_pause',record)

    def test_close_pause_without_actual_native_focused_button_cannot_qualify(self):
        desktop,record,actions,button = self.close_boundary_fixture('epub','product',focused=False)
        with patch.object(probe,'pause_state',return_value=(None,button)), \
             self.assertRaisesRegex(AssertionError,'paused button'):
            probe.prepare_native_close(desktop,record)
        self.assertNotIn('close_boundary_pause',record)
        self.assertEqual(record['keyboard_events'],[])

    def wave(self, frequency=440, *, amplitude=.1, seconds=2, floating=False, channels=1):
        rate = 8000
        frames = int(seconds * rate)
        values = [amplitude * math.sin(2 * math.pi * frequency * index / rate) for index in range(frames)]
        if floating:
            data = b''.join(struct.pack('<f', value) * channels for value in values)
            bits, kind, tag = 32, 'float', 3
        else:
            data = b''.join(struct.pack('<h', int(value * 32767)) * channels for value in values)
            bits, kind, tag = 16, 'pcm', 1
        align = channels * (bits // 8)
        fmt = struct.pack('<HHIIHHH', tag, channels, rate, rate * align, align, bits, 0)
        body = b'WAVEfmt ' + struct.pack('<I', len(fmt)) + fmt + b'data' + struct.pack('<I', len(data)) + data
        raw = b'RIFF' + struct.pack('<I', len(body)) + body
        target = self.root / ('sample-' + str(len(list(self.root.iterdir()))) + '.wav')
        target.write_bytes(raw)
        packets = [dict(frames=min(400, frames - start), qpc_100ns=100000000 + start * 10000000 // rate,
                        payload_sha256=sha256(data[start * align:min(start + 400, frames) * align]).hexdigest())
                   for start in range(0, frames, 400)]
        return target, dict(wav_sha256=sha256(raw).hexdigest(), wav_bytes=len(raw),
                            audio_sha256=sha256(data).hexdigest(), audio_bytes=len(data), frames=frames,
                            format=dict(sample_rate=rate, channels=channels, block_align=align,
                                        container_bits=bits, kind=kind, waveformat_hex=fmt.hex()),
                            packets=packets, timestamp_errors=0)

    def analyze(self, frequency=440, **kwargs):
        path, record = self.wave(frequency, **kwargs)
        return probe.pcm_windows(path, record)

    def test_native_button_enter_is_bound_to_exact_focused_provider(self):
        target = object()
        row = dict(name='TTS options', role=probe.BUTTON, focused=True,
                   offscreen=False, enabled=True)
        actions = []
        desktop = SimpleNamespace(
            target=lambda name, role: (target, row),
            focus=lambda element: actions.append(('focus', element)),
            describe=lambda element: row,
            key=lambda key: actions.append(('key', key)),
            record={})
        self.assertIs(probe.NativeDesktop.activate(desktop, 'TTS options'), row)
        self.assertEqual(actions, [('focus', target), ('key', 13)])
        self.assertEqual(desktop.record['native_activations'],
                         [dict(name='TTS options', role=probe.BUTTON, vk=13, provider=row)])

    def test_native_button_refuses_changed_focus_before_enter(self):
        target = object()
        row = dict(name='Activate Readaloud', role=probe.BUTTON, focused=False,
                   offscreen=False, enabled=True)
        desktop = SimpleNamespace(
            target=lambda name, role: (target, row),
            focus=lambda element: None,
            describe=lambda element: row,
            key=lambda key: self.fail('Changed focus must not receive native input'),
            record={})
        with self.assertRaises(AssertionError):
            probe.NativeDesktop.activate(desktop, 'Activate Readaloud')
        self.assertEqual(desktop.record, {})

    def test_exact_tone_qualifies_packet_backed_play_phase(self):
        windows = self.analyze()
        result = probe.evaluate_phase(windows, 10000000000, 11600000000, tone=True)
        self.assertEqual(result['status'], 'PASS')
        self.assertGreaterEqual(result['authored_tone_fraction'], .99)

    def test_unrelated_tone_does_not_count_as_authored_content(self):
        with self.assertRaises(AssertionError):
            probe.evaluate_phase(self.analyze(1000), 10000000000, 11600000000, tone=True)

    def test_silence_does_not_count_as_playback(self):
        with self.assertRaises(AssertionError):
            probe.evaluate_phase(self.analyze(amplitude=0), 10000000000, 11600000000, tone=True)

    def test_quiet_numerical_tone_below_signal_floor_is_not_playback(self):
        with self.assertRaises(AssertionError):
            probe.evaluate_phase(self.analyze(amplitude=.0001), 10000000000, 11600000000, tone=True)

    def test_real_captured_silence_can_qualify_pause(self):
        result = probe.evaluate_phase(self.analyze(amplitude=0), 10000000000, 11600000000, tone=False)
        self.assertEqual(result['authored_tone_windows'], 0)

    def test_continued_authored_tone_refuses_pause(self):
        with self.assertRaises(AssertionError):
            probe.evaluate_phase(self.analyze(), 10000000000, 11600000000, tone=False)

    def test_missing_packets_are_not_silence(self):
        with self.assertRaises(AssertionError):
            probe.evaluate_phase([], 10000000000, 11600000000, tone=False)

    def test_capture_gap_cannot_qualify_a_pause(self):
        windows = self.analyze(amplitude=0)
        for row in windows[20:]:
            row['qpc_100ns'] += 20000000
        with self.assertRaises(AssertionError):
            probe.evaluate_phase(windows, 10000000000, 14000000000, tone=False)

    def test_nonmonotonic_packets_cannot_qualify_a_phase(self):
        windows = self.analyze()
        windows[10]['qpc_100ns'] = windows[9]['qpc_100ns']
        with self.assertRaises(AssertionError):
            probe.evaluate_phase(windows, 10000000000, 11600000000, tone=True)

    def test_short_observation_does_not_qualify(self):
        with self.assertRaises(AssertionError):
            probe.evaluate_phase(self.analyze(seconds=.5), 10000000000, 10500000000, tone=True)

    def test_invalid_phase_boundaries_refused(self):
        with self.assertRaises(AssertionError):
            probe.evaluate_phase(self.analyze(), 11600000000, 10000000000, tone=True)

    def test_float_stereo_capture_is_measured_without_pcm_reinterpretation(self):
        result = probe.evaluate_phase(self.analyze(floating=True, channels=2), 10000000000, 11600000000, tone=True)
        self.assertEqual(result['status'], 'PASS')

    def test_modified_wave_is_refused_before_analysis(self):
        path, record = self.wave()
        with path.open('ab') as stream:
            stream.write(b'changed')
        with self.assertRaises(AssertionError):
            probe.pcm_windows(path, record)

    def test_missing_frame_receipt_is_refused(self):
        path, record = self.wave()
        record['frames'] += 1
        with self.assertRaises(AssertionError):
            probe.pcm_windows(path, record)

    def test_timestamp_error_is_not_an_alignment_oracle(self):
        path, record = self.wave()
        record['timestamp_errors'] = 1
        with self.assertRaises(AssertionError):
            probe.pcm_windows(path, record)

    def test_incomplete_packet_inventory_is_refused(self):
        path, record = self.wave()
        record['packets'].pop()
        with self.assertRaises(AssertionError):
            probe.pcm_windows(path, record)

    def test_packet_payload_digest_cannot_describe_different_wav_samples(self):
        path, record = self.wave()
        record['packets'][4]['payload_sha256'] = '0' * 64
        with self.assertRaises(AssertionError):
            probe.pcm_windows(path, record)

    def test_packet_extents_cannot_be_shifted_while_preserving_total_frames(self):
        path, record = self.wave()
        record['packets'][4]['frames'] += 1
        record['packets'][5]['frames'] -= 1
        with self.assertRaises(AssertionError):
            probe.pcm_windows(path, record)

    def test_payload_digest_cannot_be_replaced_by_a_matching_container_digest(self):
        path, record = self.wave()
        record['audio_sha256'] = record['wav_sha256']
        with self.assertRaises(AssertionError):
            probe.pcm_windows(path, record)

    def test_wrong_negotiated_format_is_refused(self):
        path, record = self.wave()
        record['format']['waveformat_hex'] = bytes(18).hex()
        with self.assertRaises(AssertionError):
            probe.pcm_windows(path, record)

    def test_positive_control_supports_the_python311_winsound_surface(self):
        # Public API compatibility only. The driver, decoder and packet receipt
        # below are explicit doubles and never establish native playback.
        from carr_library.audio import runtime
        wave, record = self.wave()
        raw = wave.read_bytes()
        fixtures = self.root / 'fixtures'
        fixtures.mkdir()
        audio = b'synthetic retained MP3 identity for API compatibility'
        with zipfile.ZipFile(fixtures / 'epub-narrated-from-wav.epub', 'x') as out:
            out.writestr('audio/master.mp3', audio)
        processor = self.root / 'decoder-fixture'
        processor.write_bytes(b'Not a native executable')
        calls = []
        sound = SimpleNamespace(SND_FILENAME=0x20000, PlaySound=lambda path, flags: calls.append((path, flags)))
        class Capture:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def evidence(self):
                return record
        def capture(receipt, path):
            path.write_bytes(raw)
            return Capture()
        def decode(argv, **kwargs):
            Path(argv[-1]).write_bytes(raw)
        with (patch.dict(sys.modules, {'winsound': sound, 'prepare_thorium_acceptance': prepare}),
              patch.dict(prepare.PIN['fixture_artifact'], {'audio_sha256': sha256(audio).hexdigest()}),
              patch.object(runtime, 'resolve_ffmpeg', return_value=processor),
              patch.object(probe.subprocess, 'run', side_effect=decode),
              patch.object(probe, 'same_default_endpoint', return_value={}),
              patch.object(probe, 'perf_counter_ns', side_effect=[10000000000, 12000000000]),
              patch.object(probe, 'sleep')):
            result = probe.positive_control(fixtures, self.root / 'control', {},
                                            SimpleNamespace(create_render_capture=capture), self.root)
        self.assertEqual(len(calls), 1)
        self.assertEqual(Path(calls[0][0]).name, 'positive.wav')
        self.assertEqual(calls[0][1], sound.SND_FILENAME)
        self.assertEqual(result['measurement']['status'], 'PASS')

    def test_unmodified_documented_import_and_read_commands(self):
        executable, profile, book = self.root / 'Thorium.exe', self.root / 'profile', self.root / 'book.epub'
        self.assertEqual(probe.reader_arguments(executable, profile, publication=book),
                         [str(executable), '--user-data-dir=' + str(profile), str(book)])
        self.assertEqual(probe.reader_arguments(executable, profile, title='Назва & original'),
                         [str(executable), '--user-data-dir=' + str(profile), 'read', 'Назва & original'])

    def test_conflicting_native_launch_routes_are_refused(self):
        with self.assertRaises(AssertionError):
            probe.reader_arguments(self.root / 'Thorium.exe', self.root / 'profile', publication='x', title='y')

    def test_upstream_guard_cannot_be_bypassed_by_a_path_argument(self):
        with self.assertRaises(AssertionError):
            probe.reader_arguments(self.root / 'Thorium.exe', self.root / '--remote-debugging-profile', title='Book')

    def test_fresh_environment_is_owned_and_does_not_mutate_parent(self):
        before = dict(os.environ)
        with patch.dict(os.environ, {'ELECTRON_TEST': '1', 'NODE_OPTIONS': '--inspect', 'NODE_EXTRA_CA_CERTS': 'x'}):
            environment = probe.clean_environment(self.root)
            self.assertNotIn('ELECTRON_TEST', environment)
            self.assertNotIn('NODE_OPTIONS', environment)
            for key in ('APPDATA', 'LOCALAPPDATA', 'TEMP', 'TMP'):
                self.assertTrue(Path(environment[key]).is_relative_to(self.root))
            self.assertEqual(os.environ['NODE_OPTIONS'], '--inspect')
        self.assertEqual(dict(os.environ), before)

    def test_literal_epub_title_is_preserved(self):
        path = self.root / 'title.epub'
        with zipfile.ZipFile(path, 'x') as out:
            out.writestr('package.opf', '<package xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Україна &amp; source</dc:title></package>')
        self.assertEqual(probe.publication_title(path), 'Україна & source')

    def test_ambiguous_package_title_is_refused(self):
        path = self.root / 'title.epub'
        with zipfile.ZipFile(path, 'x') as out:
            out.writestr('first.opf', '<package/>')
            out.writestr('second.opf', '<package/>')
        with self.assertRaises(AssertionError):
            probe.publication_title(path)

    def test_wrong_official_archive_never_executes_an_unpacker(self):
        path = self.root / 'unqualified.exe'
        path.write_bytes(b'Not the official reader')
        with patch.object(prepare.subprocess, 'run') as execute:
            with self.assertRaises(ValueError):
                prepare.prepare_runtime(path, self.root / 'payload', self.root / '7z.exe')
        execute.assert_not_called()
        self.assertFalse((self.root / 'payload').exists())

    def test_wrong_retained_artifact_creates_no_fixture_directory(self):
        path = self.root / 'unqualified.zip'
        path.write_bytes(b'Not the retained artifact')
        with self.assertRaises(ValueError):
            prepare.prepare_fixtures(path, self.root / 'fixtures', 'a' * 40)
        self.assertFalse((self.root / 'fixtures').exists())

    def test_inventory_detects_changed_original_reader_bytes(self):
        payload = self.root / 'payload'
        payload.mkdir()
        path = payload / 'Thorium.exe'
        path.write_bytes(b'Original synthetic byte inventory')
        before = prepare.file_inventory(payload)
        path.write_bytes(b'Changed synthetic byte inventory')
        self.assertNotEqual(before, prepare.file_inventory(payload))

    def test_control_generator_preserves_exact_common_audio_and_original(self):
        source = self.root / 'product.epub'
        audio = b'synthetic codec bytes, not a decoded/native evidence claim'
        with zipfile.ZipFile(source, 'x') as book:
            book.writestr('audio/master.mp3', audio)
        original = source.read_bytes()
        rows = control.controls(self.root, dict(file=source.name, sha256=sha256(original).hexdigest(), intervals=[dict(end=54.2)]))
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual({row['format'] for row in rows}, {'epub', 'daisy-2.02'})
        for row in rows:
            with zipfile.ZipFile(self.root / row['file']) as book:
                self.assertEqual(book.read('EPUB/tone.mp3' if row['format'] == 'epub' else 'tone.mp3'), audio)

    def test_control_generator_refuses_unqualified_short_audio(self):
        source = self.root / 'product.epub'
        with zipfile.ZipFile(source, 'x') as book:
            book.writestr('audio/master.mp3', b'codec bytes')
        with self.assertRaises(ValueError):
            control.controls(self.root, dict(file=source.name, sha256=sha256(source.read_bytes()).hexdigest(), intervals=[dict(end=.8)]))

    def test_non_windows_entry_never_reports_native_pass(self):
        output = self.root / 'failure'
        with patch.object(probe.sys, 'platform', 'linux'):
            result = probe.main(['--runtime-report', str(self.root / 'runtime.json'),
                '--nvda-receipt', str(self.root / 'nvda.json'), '--fixtures', str(self.root / 'fixtures'),
                '--source-commit', 'a' * 40, '--output', str(output)])
        self.assertEqual(result, 1)
        report = json.loads((output / 'report.json').read_text(encoding='utf-8'))
        self.assertEqual(report['status'], 'FAIL')
        self.assertEqual(report['native_keyboard'], 'NOT_RUN')
        self.assertEqual(report['results'], [])


if __name__ == '__main__':
    unittest.main()
