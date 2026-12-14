"""Headless controller probe with real scoped SQLite services and export files.

The dialogs are explicit doubles. Jobs execute on a worker thread, while every
dialog/control assertion runs on the caller thread. This is not NVDA acceptance.
Run directly or include this explicit path in pytest collection.
"""
from dataclasses import replace
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from carr_library.application import LibraryApp
from carr_library.ui import catalog_insights_actions as ui


class Control:
    def __init__(self, thread, value=''):
        self.thread, self.value, self.focused = thread, value, False

    def SetFocus(self):
        assert threading.get_ident() == self.thread, 'wx focus used from a worker'
        self.focused = True


class Frame:
    def __init__(self, library, workspace, topic):
        self.main_thread = threading.get_ident()
        self.library = library
        self.active = workspace, topic
        self.book = object()
        self.cancel_event = threading.Event()
        self.choice, self.status = Control(self.main_thread), Control(self.main_thread)
        self.origin = Control(self.main_thread, 'UNSAVED PRIVATE DRAFT')
        self.evidence = SimpleNamespace(note=self.origin)
        self.working = self.busy = self._closing = False
        self.jobs, self.messages, self.errors = [], [], []
        self.before_worker = self.after_worker = None

    def report(self, value):
        assert threading.get_ident() == self.main_thread, 'wx report used from a worker'
        self.messages.append(value)
        self.status.value = value
        self.status.SetFocus()

    def run_job(self, title, operation, done=None, failed=None):
        self.jobs.append(title)
        self.working = self.busy = True
        self.cancel_event.clear()
        if self.before_worker:
            self.before_worker()
        result, errors = [], []

        def execute():
            try:
                result.append(operation())
            except BaseException as exc:
                errors.append(exc)

        worker = threading.Thread(target=execute)
        worker.start()
        worker.join(10)
        assert not worker.is_alive(), 'Bounded report worker did not complete'
        self.working = self.busy = False
        if self.after_worker:
            self.after_worker()
        try:
            if errors:
                raise errors[0]
            if done:
                done(result[0])
        except Exception as exc:
            self.errors.append(exc)
            if failed:
                failed(exc)
            else:
                raise


class Dialogs:
    def __init__(self, frame, answers=(0,), destination=None, during=None):
        self.frame = frame
        self.answers = iter(answers)
        self.path = destination
        self.during = dict(during or {})
        self.choices, self.shown, self.destinations = [], [], []

    def _main(self):
        assert threading.get_ident() == self.frame.main_thread, 'Dialog used from a worker'

    def focused_control(self, parent):
        self._main()
        return parent.origin

    def choose(self, parent, title, label, choices):
        self._main()
        self.choices.append((title, label, list(choices)))
        callback = self.during.get(len(self.choices))
        if callback:
            callback()
        return next(self.answers)

    def destination(self, parent, format):
        self._main()
        self.destinations.append(format)
        if self.during.get('destination'):
            self.during['destination']()
        return self.path

    def show(self, parent, title, value):
        self._main()
        self.shown.append((title, value))
        if self.during.get('show'):
            self.during['show']()


class CatalogInsightsActionsTests(unittest.TestCase):
    def setUp(self):
        consent = patch('carr_library.ui.export_destination._confirm_replace', return_value=True)
        consent.start()
        self.addCleanup(consent.stop)
        temporary = TemporaryDirectory(prefix='catalog-insights-actions-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.library = LibraryApp(self.root / 'private library')
        self.workspace = self.library.create_workspace('Дослідження')
        self.topic = self.library.create_topic(self.workspace, 'Visible research')
        self.library.add_text(self.workspace, 'Історія', 'Private railway quotation — exact source text.')
        self.library.add_text(self.workspace, 'Complete source', 'Another source.',
                              authors=('Known author',), language='en')
        hit, = self.library.search(self.workspace, 'railway')
        self.library.save_hit(self.workspace, self.topic, hit.ref, hit.revision, 'PRIVATE SAVED NOTE')
        self.edition = hit.edition_id
        self.collection = self.library.create_collection(self.workspace, 'Selected collection')
        with self.library.catalog_transaction(self.workspace) as catalog:
            catalog.assign(self.collection, self.edition)
        other = self.library.create_workspace('Foreign library')
        self.library.add_text(other, 'FOREIGN SECRET TITLE', 'Not part of this report.')
        self.other_workspace = other
        self.frame = Frame(self.library, self.workspace, self.topic)
        self.destination = self.root / 'matrix.csv'

    def actions(self, answers=(0,), *, during=None, destination=None):
        dialogs = Dialogs(self.frame, answers,
                          self.destination if destination is None else destination, during)
        return ui.CatalogInsightsActions(self.frame, dialogs), dialogs

    def clone_library(self):
        destination = self.root / 'same identities in another root'
        shutil.copytree(self.library.root, destination)
        return LibraryApp(destination)

    def archive_topic(self):
        with self.library.topic_transaction(self.workspace) as tree:
            tree.archive(self.topic)

    def archive_collection(self):
        with self.library.catalog_transaction(self.workspace) as catalog:
            catalog.archive(self.collection)

    def assert_private_content_absent(self, value):
        self.assertNotIn('Private railway quotation', value)
        self.assertNotIn('PRIVATE SAVED NOTE', value)
        self.assertNotIn('UNSAVED PRIVATE DRAFT', value)
        self.assertNotIn('FOREIGN SECRET TITLE', value)
        self.assertNotIn(str(self.library.root), value)

    def test_overview_real_service_keeps_scope_and_draft(self):
        before = self.library.evidence(self.workspace, self.topic)
        actions, dialogs = self.actions()
        with patch.object(ui, 'analyze_catalog', wraps=ui.analyze_catalog) as analyze:
            actions.overview()
        self.assertEqual(self.frame.errors, [])
        self.assertEqual(len(self.frame.jobs), 1)
        self.assertEqual(dialogs.shown[0][0], 'Library overview')
        text = dialogs.shown[0][1]
        self.assertIn('Source editions: 2.', text)
        self.assertIn('Saved evidence links in visible topics: 1.', text)
        self.assertIn('not a fresh check', text)
        self.assert_private_content_absent(text)
        self.assertIs(analyze.call_args.args[0], self.library)
        self.assertEqual(analyze.call_args.kwargs['authorized_topic'], self.topic)
        self.assertIs(analyze.call_args.kwargs['cancelled'].__self__, self.frame.cancel_event)
        self.assertEqual(self.frame.origin.value, 'UNSAVED PRIVATE DRAFT')
        self.assertTrue(self.frame.origin.focused)
        self.assertEqual(self.library.evidence(self.workspace, self.topic), before)

    def test_collection_scope_and_metadata_checklist(self):
        actions, dialogs = self.actions((1,))
        actions.checklist()
        self.assertEqual(self.frame.errors, [])
        self.assertIn('Collection: Selected collection', dialogs.shown[0][1])
        self.assertIn('Історія', dialogs.shown[0][1])
        self.assertIn(self.edition, dialogs.shown[0][1])
        self.assertIn('Add author names if known', dialogs.shown[0][1])
        self.assertNotIn('Complete source', dialogs.shown[0][1])
        self.assert_private_content_absent(dialogs.shown[0][1])

    def test_empty_collection_report_is_explicit(self):
        with self.library.catalog_transaction(self.workspace) as catalog:
            catalog.remove(self.collection, self.edition)
        actions, dialogs = self.actions((1,))
        actions.overview()
        self.assertIn('Source editions: 0.', dialogs.shown[0][1])
        self.assertIn('No sources in this scope', dialogs.shown[0][1])

    def test_scope_cancel_restores_original_focus_without_job(self):
        actions, dialogs = self.actions((None,))
        actions.overview()
        self.assertEqual(self.frame.jobs, [])
        self.assertEqual(dialogs.shown, [])
        self.assertTrue(self.frame.origin.focused)

    def test_format_and_destination_cancel_preserve_file_and_focus(self):
        self.destination.write_text('Existing output', encoding='utf-8')
        for answers, destination in (((0, None), self.destination), ((0, 0), None)):
            with self.subTest(answers=answers):
                dialogs = Dialogs(self.frame, answers, destination)
                ui.CatalogInsightsActions(self.frame, dialogs).export_matrix()
                self.assertEqual(self.frame.jobs, [])
                self.assertTrue(self.frame.origin.focused)
                self.assertEqual(self.destination.read_text(encoding='utf-8'), 'Existing output')

    def test_busy_or_missing_scope_never_opens_dialog(self):
        for busy in (True, False):
            with self.subTest(busy=busy):
                self.frame.working = busy
                self.frame.active = (self.workspace, self.topic) if busy else None
                actions, dialogs = self.actions()
                actions.overview()
                self.assertEqual(dialogs.choices, [])
                self.assertEqual(self.frame.jobs, [])

    def test_closed_frame_does_not_report_or_open_dialog(self):
        self.frame._closing = True
        actions, dialogs = self.actions()
        actions.overview()
        self.assertEqual(dialogs.choices, [])
        self.assertEqual(self.frame.messages, [])

    def test_scope_change_during_choice_blocks_work(self):
        actions, dialogs = self.actions(during={1: lambda: setattr(
            self.frame, 'active', (self.other_workspace, None))})
        actions.overview()
        self.assertEqual(self.frame.jobs, [])
        self.assertEqual(dialogs.shown, [])
        self.assertIn('changed', self.frame.messages[-1])

    def test_same_ids_other_library_object_during_dialog_are_rejected(self):
        other = self.clone_library()
        actions, dialogs = self.actions(during={1: lambda: setattr(self.frame, 'library', other)})
        actions.overview()
        self.assertEqual(self.frame.jobs, [])
        self.assertEqual(dialogs.shown, [])
        self.assertIn('changed', self.frame.messages[-1])

    def test_rebuilt_panel_with_same_ids_is_rejected(self):
        actions, _ = self.actions(during={1: lambda: setattr(self.frame, 'book', object())})
        actions.checklist()
        self.assertEqual(self.frame.jobs, [])
        self.assertIn('changed', self.frame.messages[-1])

    def test_archived_topic_during_dialog_is_reauthorized(self):
        actions, dialogs = self.actions(during={1: self.archive_topic})
        actions.overview()
        self.assertEqual(self.frame.jobs, [])
        self.assertEqual(dialogs.shown, [])
        self.assertIn('archived topic', self.frame.messages[-1])

    def test_renamed_collection_during_dialog_is_rejected(self):
        actions, dialogs = self.actions((1,), during={1: lambda: self.library.rename_collection(
            self.workspace, self.collection, 'Changed collection')})
        actions.overview()
        self.assertEqual(self.frame.jobs, [])
        self.assertEqual(dialogs.shown, [])
        self.assertIn('collection changed', self.frame.messages[-1])

    def test_worker_rejects_same_id_data_root_replacement(self):
        other = self.clone_library()
        self.frame.before_worker = lambda: setattr(self.frame, 'library', other)
        actions, dialogs = self.actions()
        with patch.object(ui, 'analyze_catalog', wraps=ui.analyze_catalog) as analyze:
            actions.overview()
        analyze.assert_not_called()
        self.assertEqual(dialogs.shown, [])
        self.assertIn('changed', self.frame.messages[-1])

    def test_worker_rejects_archived_workspace(self):
        self.frame.before_worker = lambda: self.library.archive_workspace(self.workspace)
        actions, dialogs = self.actions()
        actions.overview()
        self.assertEqual(dialogs.shown, [])
        self.assertIn('archived', self.frame.messages[-1])

    def test_cancellation_before_analysis_suppresses_output(self):
        self.frame.before_worker = self.frame.cancel_event.set
        actions, dialogs = self.actions()
        with patch.object(ui, 'analyze_catalog', wraps=ui.analyze_catalog) as analyze:
            actions.overview()
        analyze.assert_not_called()
        self.assertEqual(dialogs.shown, [])
        self.assertIn('cancelled', self.frame.messages[-1])

    def test_callback_reauthorizes_topic_before_showing(self):
        self.frame.after_worker = self.archive_topic
        actions, dialogs = self.actions()
        actions.checklist()
        self.assertEqual(dialogs.shown, [])
        self.assertIn('archived topic', self.frame.messages[-1])

    def test_callback_rejects_same_ids_other_root(self):
        other = self.clone_library()
        self.frame.after_worker = lambda: setattr(self.frame, 'library', other)
        actions, dialogs = self.actions()
        actions.overview()
        self.assertEqual(dialogs.shown, [])
        self.assertIn('changed', self.frame.messages[-1])

    def test_callback_rejects_archived_collection(self):
        self.frame.after_worker = self.archive_collection
        actions, dialogs = self.actions((1,))
        actions.overview()
        self.assertEqual(dialogs.shown, [])
        self.assertIn('collection changed', self.frame.messages[-1])

    def test_callback_observes_late_cancellation(self):
        self.frame.after_worker = self.frame.cancel_event.set
        actions, dialogs = self.actions()
        actions.checklist()
        self.assertEqual(dialogs.shown, [])
        self.assertIn('cancelled', self.frame.messages[-1])

    def test_foreign_analysis_is_not_displayed(self):
        original = ui.analyze_catalog

        def foreign(*args, **kwargs):
            return replace(original(*args, **kwargs), workspace=self.other_workspace)

        actions, dialogs = self.actions()
        with patch.object(ui, 'analyze_catalog', foreign):
            actions.overview()
        self.assertEqual(dialogs.shown, [])
        self.assertIn('does not match', self.frame.messages[-1])

    def test_collection_labels_escape_direction_controls(self):
        self.library.rename_collection(self.workspace, self.collection, 'А\u202eB\nC')
        actions, dialogs = self.actions((None,))
        actions.overview()
        label = dialogs.choices[0][2][1]
        self.assertNotIn('\u202e', label)
        self.assertNotIn('\n', label)
        self.assertIn('А\\u202eB C', label)

    def test_all_matrix_formats_use_real_renderer_without_notes_or_quotes(self):
        for index, format in enumerate(('csv', 'markdown', 'text')):
            with self.subTest(format=format):
                actions, dialogs = self.actions((1, index))
                actions.export_matrix()
                self.assertEqual(self.frame.errors, [])
                text = self.destination.read_text(encoding='utf-8')
                self.assertIn('Історія', text)
                self.assertNotIn('Complete source', text)
                self.assert_private_content_absent(text)
                self.assertNotIn(self.edition, text)
                self.assertNotIn('asset_sha256', text)
                self.assertEqual(dialogs.destinations, [format])
                self.assertIn('matrix saved', self.frame.messages[-1])
                self.assertEqual(self.frame.origin.value, 'UNSAVED PRIVATE DRAFT')

    def test_changed_library_after_save_dialog_never_writes(self):
        other = self.clone_library()
        self.destination.write_text('Keep existing', encoding='utf-8')
        actions, _ = self.actions((0, 0), during={'destination': lambda: setattr(
            self.frame, 'library', other)})
        actions.export_matrix()
        self.assertEqual(self.frame.jobs, [])
        self.assertEqual(self.destination.read_text(encoding='utf-8'), 'Keep existing')

    def test_matrix_rechecks_topic_after_rendering_before_publication(self):
        from carr_library.research import literature_matrix

        original = literature_matrix.render_literature_matrix

        def revoke(*args, **kwargs):
            text = original(*args, **kwargs)
            self.archive_topic()
            return text

        self.destination.write_text('Keep existing', encoding='utf-8')
        actions, _ = self.actions((0, 0))
        with patch.object(literature_matrix, 'render_literature_matrix', revoke):
            actions.export_matrix()
        self.assertEqual(self.destination.read_text(encoding='utf-8'), 'Keep existing')
        self.assertIn('archived topic', self.frame.messages[-1])

    def test_matrix_late_cancellation_before_publication_keeps_existing(self):
        from carr_library.research import literature_matrix

        original = literature_matrix.render_literature_matrix

        def cancel(*args, **kwargs):
            text = original(*args, **kwargs)
            self.frame.cancel_event.set()
            return text

        self.destination.write_text('Keep existing', encoding='utf-8')
        actions, _ = self.actions((0, 0))
        with patch.object(literature_matrix, 'render_literature_matrix', cancel):
            actions.export_matrix()
        self.assertEqual(self.destination.read_text(encoding='utf-8'), 'Keep existing')
        self.assertIn('cancelled', self.frame.messages[-1])

    def test_cancellation_after_publication_is_reported_as_saved(self):
        original = ui.write_export

        def cancel_after_write(*args, **kwargs):
            original(*args, **kwargs)
            self.frame.cancel_event.set()

        actions, _ = self.actions((0, 0))
        with patch.object(ui, 'write_export', cancel_after_write):
            actions.export_matrix()
        self.assertTrue(self.destination.is_file())
        self.assertEqual(self.frame.errors, [])
        self.assertIn('file was saved before cancellation', self.frame.messages[-1])

    def test_cancellation_during_file_write_preserves_destination_and_removes_temporary(self):
        from carr_library.research import export_file

        original_fsync = export_file.os.fsync
        synced_sizes = []

        def cancel_after_sync(descriptor):
            original_fsync(descriptor)
            synced_sizes.append(export_file.os.fstat(descriptor).st_size)
            self.frame.cancel_event.set()

        self.destination.write_text('Keep existing', encoding='utf-8')
        actions, _ = self.actions((0, 0))
        with (patch.object(export_file.os, 'fsync', side_effect=cancel_after_sync),
              patch.object(export_file.os, 'replace', wraps=export_file.os.replace) as publish,
              patch.object(ui, 'write_export', wraps=ui.write_export) as write):
            actions.export_matrix()
        self.assertEqual(len(synced_sizes), 1)
        self.assertGreater(synced_sizes[0], 0)
        self.assertIs(write.call_args.kwargs['cancelled'].__self__, self.frame.cancel_event)
        publish.assert_not_called()
        self.assertEqual(self.destination.read_text(encoding='utf-8'), 'Keep existing')
        self.assertEqual(list(self.root.glob('.research-export-*')), [])
        self.assertIn('cancelled; the destination was not changed', self.frame.messages[-1])

    def test_completed_export_does_not_claim_new_scope_owns_it(self):
        other = self.clone_library()
        self.frame.after_worker = lambda: setattr(self.frame, 'library', other)
        actions, _ = self.actions((0, 0))
        actions.export_matrix()
        self.assertTrue(self.destination.is_file())
        self.assertIn('file was saved', self.frame.messages[-1])
        self.assertNotIn(str(self.destination), self.frame.messages[-1])

    def test_checked_export_rejects_private_library_destination(self):
        protected = self.library.root / 'matrix.csv'
        actions, _ = self.actions((0, 0), destination=protected)
        actions.export_matrix()
        self.assertFalse(protected.exists())
        self.assertIn('outside the private library', self.frame.messages[-1])

    def test_matrix_keeps_a_destination_changed_before_the_worker(self):
        self.destination.write_bytes(b'Approved previous matrix')
        self.frame.before_worker = lambda: self.destination.write_bytes(b'Newer external matrix')
        actions, _ = self.actions((0, 0))
        actions.export_matrix()
        self.assertEqual(self.destination.read_bytes(), b'Newer external matrix')
        self.assertIn('destination changed', self.frame.messages[-1])

    def test_matrix_new_filename_cannot_clobber_a_file_that_appears_before_worker(self):
        self.frame.before_worker = lambda: self.destination.write_bytes(b'Competing new matrix')
        actions, _ = self.actions((0, 0))
        actions.export_matrix()
        self.assertEqual(self.destination.read_bytes(), b'Competing new matrix')
        self.assertIn('destination changed', self.frame.messages[-1])

    def test_checked_export_failure_keeps_existing_destination(self):
        self.destination.write_text('Keep existing', encoding='utf-8')
        actions, _ = self.actions((0, 0))
        with patch('carr_library.research.export_file.os.replace', side_effect=OSError('Synthetic disk error')):
            actions.export_matrix()
        self.assertEqual(self.destination.read_text(encoding='utf-8'), 'Keep existing')
        self.assertIn('Synthetic disk error', self.frame.messages[-1])
        self.assertEqual(list(self.root.glob('.research-export-*')), [])

    def test_cancelled_dialog_after_root_change_does_not_focus_old_control(self):
        actions, _ = self.actions((None,), during={1: lambda: setattr(
            self.frame, 'library', self.clone_library())})
        actions.overview()
        self.assertFalse(self.frame.origin.focused)
        self.assertEqual(self.frame.jobs, [])


    def test_matrix_saved_receipt_preserves_cleanup_notice_after_late_cancel(self):
        from carr_library.research.export_file import ExportReceipt
        writer, receipts = ui.write_export, []
        def saved(*args, **kwargs):
            receipt = writer(*args, **kwargs)
            receipts.append(receipt)
            return ExportReceipt(receipt.path, 'Saved; temporary cleanup needs attention.')
        self.frame.after_worker = self.frame.cancel_event.set
        actions, _ = self.actions((0, 0))
        with patch.object(ui, 'write_export', saved):
            actions.export_matrix()
        self.assertEqual(len(receipts), 1)
        self.assertTrue(self.destination.is_file())
        self.assertIn('saved before cancellation', self.frame.messages[-1])
        self.assertIn('Saved; temporary cleanup needs attention.', self.frame.messages[-1])


    def test_raw_picker_terminal_dot_is_rejected_before_matrix_analysis_or_approval(self):
        self.destination.write_bytes(b'Previous source comparison matrix.')
        actions, _ = self.actions((0, 0), destination=str(self.destination) + '/.')
        with patch.object(ui, 'analyze_catalog', wraps=ui.analyze_catalog) as analyze, \
             patch('carr_library.ui.export_destination._confirm_replace', return_value=True) as question:
            actions.export_matrix()
        self.assertEqual(self.destination.read_bytes(), b'Previous source comparison matrix.')
        self.assertEqual(self.frame.jobs, [])
        analyze.assert_not_called()
        question.assert_not_called()
        self.assertEqual(self.frame.origin.value, 'UNSAVED PRIVATE DRAFT')
        self.assertIn('not an empty path or folder', self.frame.messages[-1])

    def test_native_destination_picker_keeps_exact_raw_string_for_admission(self):
        for suffix in ('/.', '\\.'):
            with self.subTest(suffix=suffix):
                raw = str(self.destination) + suffix
                picker = Mock()
                picker.ShowModal.return_value = 1
                picker.GetPath.return_value = raw
                with patch.dict(sys.modules, {'wx': SimpleNamespace(
                        ID_OK=1, FD_SAVE=2, FileDialog=Mock(return_value=picker))}):
                    result = ui.InsightsDialogs().destination(self.frame, 'csv')
                self.assertIs(type(result), str)
                self.assertEqual(result, raw)
                picker.Destroy.assert_called_once()

    def test_cancelled_native_destination_picker_never_reads_a_path(self):
        picker = Mock()
        picker.ShowModal.return_value = 0
        with patch.dict(sys.modules, {'wx': SimpleNamespace(
                ID_OK=1, FD_SAVE=2, FileDialog=Mock(return_value=picker))}):
            result = ui.InsightsDialogs().destination(self.frame, 'csv')
        self.assertIsNone(result)
        picker.GetPath.assert_not_called()
        picker.Destroy.assert_called_once()

    def test_native_destination_preserves_primary_error_through_cleanup(self):
        for method in ('ShowModal', 'GetPath'):
            with self.subTest(method=method):
                picker = Mock()
                picker.ShowModal.return_value = 1
                primary = RuntimeError('primary picker failure')
                getattr(picker, method).side_effect = primary
                picker.Destroy.side_effect = OSError('secondary close failure')
                wx = SimpleNamespace(ID_OK=1, FD_SAVE=2, FileDialog=Mock(return_value=picker))
                with patch.dict(sys.modules, {'wx': wx}):
                    with self.assertRaises(RuntimeError) as caught:
                        ui.InsightsDialogs().destination(self.frame, 'csv')
                self.assertIs(caught.exception, primary)
                self.assertIn('Source comparison destination dialog cleanup also failed.',
                              primary.__notes__)
                picker.Destroy.assert_called_once()
                if method == 'ShowModal':
                    picker.GetPath.assert_not_called()
                fresh = Mock()
                fresh.ShowModal.return_value = 1
                raw = str(self.destination) + ' Україна {literal}.csv'
                fresh.GetPath.return_value = raw
                wx.FileDialog.return_value = fresh
                with patch.dict(sys.modules, {'wx': wx}):
                    self.assertEqual(ui.InsightsDialogs().destination(self.frame, 'csv'), raw)
                fresh.Destroy.assert_called_once()

    def test_native_destination_cleanup_failure_blocks_selection_and_cancel(self):
        for accepted in (0, 1):
            with self.subTest(accepted=accepted):
                picker = Mock()
                picker.ShowModal.return_value = accepted
                failure = OSError('cleanup failure')
                picker.Destroy.side_effect = failure
                with patch.dict(sys.modules, {'wx': SimpleNamespace(
                        ID_OK=1, FD_SAVE=2, FileDialog=Mock(return_value=picker))}):
                    with self.assertRaises(OSError) as caught:
                        ui.InsightsDialogs().destination(self.frame, 'csv')
                self.assertIs(caught.exception, failure)
                self.assertEqual(picker.GetPath.call_count, accepted)
                picker.Destroy.assert_called_once()

    def test_bilingual_reports_keep_literal_catalog_values_and_private_notes(self):
        from carr_library.catalog.insights import analyze_catalog, format_overview, format_checklist
        from carr_library.ui.studio_dialog_language import dialog_translator
        self.library.rename_workspace(self.workspace, 'Unknown {library} & Україна', '')
        before = self.library.evidence(self.workspace, self.topic)
        for language, scope_title, report_title, job, scope_prefix in (
            ('en', 'Report scope', 'Library overview', 'Preparing library overview', 'Library: '),
            ('uk', 'Область звіту', 'Огляд бібліотеки', 'Підготовка: огляд бібліотеки', 'Бібліотека: '),
        ):
            with self.subTest(language=language):
                self.frame.ui_language = language
                actions, dialogs = self.actions()
                actions.overview()
                self.assertEqual(dialogs.choices[0][0], scope_title)
                self.assertEqual(dialogs.shown[0][0], report_title)
                self.assertEqual(self.frame.jobs[-1], job)
                text = dialogs.shown[0][1]
                self.assertIn(scope_prefix + 'Unknown {library} & Україна', text)
                self.assertNotIn('PRIVATE SAVED NOTE', text)
                self.assertNotIn('Private railway quotation', text)
                self.assertEqual(self.library.evidence(self.workspace, self.topic), before)
                self.assertEqual(self.frame.origin.value, 'UNSAVED PRIVATE DRAFT')
                self.assertTrue(self.frame.origin.focused)
        # Stored strings that happen to equal English fallback labels are data.
        self.library.add_text(self.workspace, 'Untitled source {title}', 'Literal label input',
                              language='Unknown language')
        tr = dialog_translator(SimpleNamespace(ui_language='uk'), ui._UK)
        analysis = analyze_catalog(self.library, self.workspace)
        text = format_overview(analysis, translate=tr)
        self.assertIn('Unknown language: джерел — 1.', text)
        self.assertIn('Невідома мова: джерел — 1.', text)
        checklist = format_checklist(analysis, translate=tr)
        self.assertIn('Untitled source {title}', checklist)
        self.assertIn('Додайте імена авторів', checklist)
        self.assertNotIn('PRIVATE SAVED NOTE', checklist)

    def test_language_overview_does_not_merge_literal_localized_caption_with_missing(self):
        from carr_library.catalog.insights import analyze_catalog, format_overview
        from carr_library.ui.studio_dialog_language import dialog_translator

        for value in ('Unknown language', 'Невідома мова'):
            self.library.add_text(self.workspace, 'Literal ' + value, 'Text for ' + value,
                                  language=value)
        analysis = analyze_catalog(self.library, self.workspace)
        missing = sum(not row.language or not row.language.strip() for row in analysis.sources)
        self.assertGreater(missing, 0)
        for value in ('Unknown language', 'Невідома мова'):
            self.assertEqual(sum(row.language == value for row in analysis.sources), 1)
        with self.library.read() as db:
            before = tuple(db.iterdump())
        for locale in ('en', 'uk'):
            with self.subTest(locale=locale):
                tr = dialog_translator(SimpleNamespace(ui_language=locale), ui._UK)
                caption = tr('Unknown language')
                one = tr('{name}: {count} source(s).', name=caption, count=1)
                absent = tr('{name}: {count} source(s).', name=caption, count=missing)
                merged = tr('{name}: {count} source(s).', name=caption, count=missing + 1)
                other = 'Невідома мова' if locale == 'en' else 'Unknown language'
                report = format_overview(analysis, translate=tr)
                lines = report.splitlines()
                self.assertEqual(lines.count(one), 2 if missing == 1 else 1)
                self.assertIn(tr('Not recorded') + '\n' + absent, report)
                self.assertNotIn(merged, lines)
                self.assertIn(tr('{name}: {count} source(s).', name=other, count=1), lines)
        with self.library.read() as db:
            self.assertEqual(tuple(db.iterdump()), before)
        self.assertEqual(analyze_catalog(self.library, self.workspace), analysis)

    def test_owned_invalid_evidence_warning_is_bilingual_in_both_reports(self):
        # Actual stored corrupt evidence is excluded by the ordinary catalog route.
        with self.library.write(self.workspace) as db:
            db.execute('INSERT INTO research_evidence VALUES(?,?,?,?,?,?)',
                       (self.workspace, self.topic, 'invalid-report-evidence',
                        '{}', '0' * 64, 'INVALID PRIVATE WARNING NOTE'))
        with self.library.read() as db:
            before = tuple(db.iterdump())
        english = ('1 stored evidence record(s) could not be linked to a source. '
                   'Their counts, topics and tags are omitted; inspect Evidence and Notes.')
        ukrainian = ('Збережених записів джерельних свідчень, які не вдалося пов’язати '
                     'з джерелом: 1. Їхні кількісні показники, теми й мітки пропущено; '
                     'перевірте розділ «Джерельні свідчення й нотатки».')
        for language, expected in (('en', english), ('uk', ukrainian)):
            self.frame.ui_language = language
            for command in ('overview', 'checklist'):
                with self.subTest(language=language, command=command):
                    actions, dialogs = self.actions()
                    getattr(actions, command)()
                    self.assertEqual(self.frame.errors, [])
                    self.assertEqual(len(dialogs.shown), 1)
                    report = dialogs.shown[0][1]
                    self.assertIn(expected, report)
                    if language == 'uk':
                        self.assertNotIn(english, report)
                    self.assertNotIn('INVALID PRIVATE WARNING NOTE', report)
                    self.assert_private_content_absent(report)
                    self.assertTrue(self.frame.origin.focused)
                    self.assertEqual(self.frame.origin.value, 'UNSAVED PRIVATE DRAFT')
        with self.library.read() as db:
            self.assertEqual(tuple(db.iterdump()), before)

    def test_noncanonical_catalog_warnings_stay_literal_and_bounded(self):
        from carr_library.catalog.insights import analyze_catalog, format_overview, format_checklist
        from carr_library.ui.studio_dialog_language import dialog_translator
        tr = dialog_translator(SimpleNamespace(ui_language='uk'), ui._UK)
        analysis = analyze_catalog(self.library, self.workspace)
        suffix = (' stored evidence record(s) could not be linked to a source. '
                  'Their counts, topics and tags are omitted; inspect Evidence and Notes.')
        warnings = ('01' + suffix, '50001' + suffix, '1' + suffix + ' {literal}',
                    'Opaque {literal}\nwarning\u202e')
        changed = replace(analysis, warnings=warnings)
        for formatter in (format_overview, format_checklist):
            value = formatter(changed, translate=tr)
            for warning in warnings[:3]:
                self.assertIn(warning, value)
            self.assertIn('Opaque {literal} warning\\u202e', value)

    def test_ukrainian_report_cancel_failure_and_actual_matrix_do_not_translate_data(self):
        self.frame.ui_language = 'uk'
        actions, dialogs = self.actions((None,))
        actions.overview()
        self.assertEqual(self.frame.messages[-1], 'Підготовку звіту скасовано. Жодного файла експорту не змінено.')
        self.assertTrue(self.frame.origin.focused)
        self.frame.busy = True
        actions, dialogs = self.actions()
        actions.checklist()
        self.assertEqual(self.frame.messages[-1], 'Перелік перевірки метаданих та індексування джерел — не завершено: '
                         'Операція вже виконується. Зачекайте або виберіть «Скасувати поточну операцію».')
        self.assertFalse(dialogs.choices)
        self.frame.busy = False
        self.destination = self.root / 'matrix {literal}.csv'
        actions, dialogs = self.actions((0, 0))
        actions.export_matrix()
        self.assertTrue(self.destination.is_file())
        self.assertEqual(dialogs.choices[-1][0], 'Формат порівняльної матриці джерел')
        self.assertEqual(dialogs.choices[-1][2], ['Таблиця CSV (*.csv)', 'Таблиця Markdown (*.md)', 'Звичайний текст (*.txt)'])
        self.assertEqual(self.frame.jobs[-1], 'Експорт порівняльної матриці джерел')
        self.assertIn(str(self.destination), self.frame.messages[-1])
        self.assertTrue(self.frame.messages[-1].startswith('Порівняльну матрицю джерел збережено до '))
        self.assertIn('Історія', self.destination.read_text(encoding='utf-8-sig'))
        self.assertNotIn('PRIVATE SAVED NOTE', self.destination.read_text(encoding='utf-8-sig'))
        actions._failed('Library overview', ValueError('literal {failure} & Unknown'))
        self.assertEqual(self.frame.messages[-1], 'Огляд бібліотеки — не завершено: literal {failure} & Unknown')

class MenuRegistrationTests(unittest.TestCase):
    def test_reuses_existing_item_and_installs_only_once(self):
        class Item:
            sequence = 0

            def __init__(self, label):
                Item.sequence += 1
                self.identity, self.label = Item.sequence, label

            def GetId(self): return self.identity
            def GetItemLabel(self): return self.label
            def SetItemLabel(self, label): self.label = label
            def IsSeparator(self): return self.label is None

        class Menu:
            def __init__(self): self.items = []
            def GetMenuItems(self): return tuple(self.items)
            def Append(self, identity, label):
                item = Item(label)
                self.items.append(item)
                return item
            def AppendSeparator(self): self.items.append(Item(None))
            def Delete(self, identity):
                self.items = [item for item in self.items if item.identity != identity]

        menu, bound, unbound = Menu(), [], []
        keep = menu.Append(-1, 'Library overview')
        duplicate = menu.Append(-1, 'Library overview...')
        unrelated = menu.Append(-1, 'Save a topic search')
        frame = SimpleNamespace(menu_bar=SimpleNamespace(
            FindMenu=lambda title: 1 if title == 'Research' else -1,
            GetMenu=lambda index: menu),
            Bind=lambda event, callback, item: bound.append((callback, item)),
            Unbind=lambda event, id: unbound.append(id))
        with patch.dict(sys.modules, {'wx': SimpleNamespace(ID_ANY=-1, EVT_MENU='menu')}):
            installed = ui.install_catalog_insights_actions(frame)
            self.assertIs(ui.install_catalog_insights_actions(frame), installed)
        self.assertEqual(len(bound), 3)
        self.assertIs(bound[0][1], keep)
        self.assertEqual(unbound, [keep.identity, duplicate.identity])
        self.assertIn(unrelated, menu.items)
        self.assertNotIn(duplicate, menu.items)
        self.assertEqual([callback.__name__ for callback, _ in bound],
                         ['overview', 'checklist', 'export_matrix'])
        self.assertEqual(bound[-1][1].GetItemLabel(), 'Export source comparison &matrix...')

if __name__ == '__main__':
    unittest.main()
