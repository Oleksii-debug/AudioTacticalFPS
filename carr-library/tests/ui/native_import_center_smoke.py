"""Real wx controls and isolated queue execution; this does not run NVDA."""
from pathlib import Path
import json
import os
import sys
from tempfile import TemporaryDirectory
import time
import traceback

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]
os.environ.update(ORT_DISABLE_TELEMETRY='1', HF_HUB_OFFLINE='1',
                  HF_HUB_DISABLE_TELEMETRY='1', TRANSFORMERS_OFFLINE='1', DO_NOT_TRACK='1')

import wx

from carr_library.application import LibraryApp
from carr_library.ui.desktop_app import DesktopFrame
from carr_library.ingest import worker as import_worker
from carr_library.ingest.group_policy import AtomicImportGroup
from carr_library.ingest.source_profiles import OriginalTextProfile


def main():
    application = wx.App(False)
    errors, state = [], {}
    started = time.monotonic()
    with TemporaryDirectory(prefix='carr-import-center-') as directory:
        root = Path(directory)
        sources = root / 'selected'
        sources.mkdir()
        (sources / 'one.txt').write_text('Synthetic railway manuscript quotation.', encoding='utf-8')
        (sources / 'two.txt').write_text('Synthetic second academic source.', encoding='utf-8')
        library = LibraryApp(root / 'data')
        workspace = library.create_workspace('Import Center native acceptance')
        library.create_collection(workspace, 'Sources')
        frame = DesktopFrame(library)
        frame.Show()
        geometry = []
        desktop_executor = frame.executor
        original_invoke = import_worker._invoke
        group_calls = []
        group_sources = root / 'selected atomic TXT'
        group_sources.mkdir()
        group_originals = {
            'group-one.txt': b'Atomic railway source.\r\n\f\fExact empty middle field.',
            'group-two.txt': 'Pôvodný druhý text.\fExact atomic ending.'.encode('utf-8'),
        }
        for name, raw in group_originals.items():
            (group_sources / name).write_bytes(raw)

        def observed_group_invoke(message, **options):
            result = original_invoke(message, **options)
            group_calls.append((json.loads(json.dumps(message)), json.loads(json.dumps(result))))
            return result

        def bounds(window, *, client=False):
            point = window.ClientToScreen((0, 0)) if client else window.GetScreenPosition()
            size = window.GetClientSize() if client else window.GetSize()
            return [point.x, point.y, size.width, size.height]

        def assert_visible(control, parent):
            left, top, width, height = bounds(control)
            x, y, available_width, available_height = bounds(parent, client=True)
            assert control.IsShown() and width > 0 and height > 0
            assert (x <= left and y <= top and
                    left + width <= x + available_width and
                    top + height <= y + available_height), (
                        control.GetName(), bounds(control), bounds(parent, client=True))

        def measure(phase):
            dialog = state['dialog']
            body = getattr(dialog, 'body', None)
            minimum = dialog.GetSizer().GetMinSize()
            report = dict(phase=phase, dialog=bounds(dialog),
                          client=bounds(dialog, client=True),
                          minimum=[minimum.width, minimum.height])
            if body is not None:
                virtual, position = body.GetVirtualSize(), body.GetViewStart()
                report.update(body=bounds(body, client=True),
                              virtual=[virtual.width, virtual.height],
                              scroll=list(position))
            geometry.append(report)
            print('Import Center geometry: ' + json.dumps(report), flush=True)

        def assert_footer():
            dialog = state['dialog']
            close, = [child for child in dialog.GetChildren()
                      if isinstance(child, wx.Button) and child.GetId() == wx.ID_CANCEL]
            for control in (dialog.status, dialog.cancel, close):
                assert control.GetParent() is dialog
                assert_visible(control, dialog)

        def fail():
            errors.append(traceback.format_exc())
            print('Import Center native phase: ' + state.get('phase', 'unknown'), flush=True)
            print(errors[-1], flush=True)
            frame.cancel_event.set()
            dialog = state.get('dialog')
            if dialog is not None:
                dialog.EndModal(wx.ID_CANCEL)

        def poll(callback):
            try:
                if time.monotonic() - started > 90:
                    raise AssertionError('Import Center native acceptance exceeded its deadline.')
                if state['dialog'].busy:
                    wx.CallLater(50, poll, callback)
                else:
                    callback()
            except BaseException:
                fail()

        def imported():
            dialog = state['dialog']
            assert dialog.batch['counts']['complete'] == 1, dialog.status.GetValue()
            assert dialog.batch['counts']['excluded'] == 1
            assert len(library.browse(workspace)) == 1
            hit, = library.search(workspace, 'manuscript quotation')
            assert library.copy(workspace, hit.ref, hit.revision, 'quote') == 'manuscript quotation'
            reopened = LibraryApp(library.root)
            saved = reopened.import_batch(workspace, dialog.batch['batch_id'])
            assert saved['counts']['complete'] == 1
            assert saved['rows'][0]['request_id'] == state['request_id']
            dialog.status.SetFocus()
            wx.YieldIfNeeded()
            assert wx.Window.FindFocus() is dialog.status
            assert_footer()
            state['ordinary_batch_id'] = dialog.batch['batch_id']
            state['completed'] = True
            dialog.close()

        def planned():
            dialog = state['dialog']
            assert dialog.batch['counts']['queued'] == 2, dialog.status.GetValue()
            assert library.browse(workspace) == ()
            assert dialog.rows.GetCount() == 2
            dialog.rows.SetSelection(1)
            dialog.toggle_row()
            assert dialog.batch['counts']['excluded'] == 1
            state['request_id'] = dialog.batch['rows'][0]['request_id']
            dialog.run()
            assert dialog.busy
            dialog.close()
            assert not dialog.closed
            assert 'before closing' in dialog.status.GetValue()
            wx.CallLater(50, poll, imported)

        def tab_to_lower_action():
            try:
                if errors:
                    return
                if time.monotonic() - started > 90:
                    raise AssertionError('Import Center native acceptance exceeded its deadline.')
                dialog = state['dialog']
                if wx.Window.FindFocus() is state['lower_action']:
                    state['phase'] = 'lower action reached by native Tab after resize'
                    measure(state['phase'])
                    assert state['tabs'] > 0 and dialog.body.GetViewStart()[1] > 0
                    assert_visible(state['lower_action'], dialog.body)
                    assert_footer()
                    state['keyboard_scrolling'] = True
                    dialog.plan((sources,))
                    assert dialog.busy and dialog.cancel.IsEnabled()
                    wx.CallLater(50, poll, planned)
                    return
                assert state['tabs'] < 80, 'Native Tab did not reach the lower import action.'
                state['tabs'] += 1
                assert state['simulator'].Char(wx.WXK_TAB)
                wx.CallLater(30, tab_to_lower_action)
            except BaseException:
                fail()

        def resized():
            try:
                if errors:
                    return
                dialog = state['dialog']
                state['phase'] = 'resized to existing minimum'
                measure(state['phase'])
                assert dialog.GetSizer().GetMinSize().width <= dialog.GetClientSize().width
                assert dialog.GetSizer().GetMinSize().height <= dialog.GetClientSize().height
                assert dialog.body.GetSizer().GetMinSize().width <= dialog.body.GetClientSize().width
                assert dialog.body.GetVirtualSize().height > dialog.body.GetClientSize().height
                assert_footer()
                state['simulator'], state['tabs'] = wx.UIActionSimulator(), 0
                dialog.collection.SetFocus()
                wx.CallAfter(tab_to_lower_action)
            except BaseException:
                fail()

        def begin():
            try:
                dialog, = [window for window in wx.GetTopLevelWindows()
                           if window.GetTitle() == 'Import Center']
                state['dialog'] = dialog
                state['phase'] = 'initial layout'
                measure(state['phase'])
                assert dialog.batches.GetName() == 'Saved import batches'
                assert dialog.rows.GetName() == 'Files and import status'
                assert dialog.details.GetName() == 'Selected file details'
                assert dialog.status.GetName() == 'Import Center status'
                assert not dialog.cancel.IsEnabled()
                assert dialog.GetSizer().GetMinSize().width <= dialog.GetClientSize().width
                assert dialog.GetSizer().GetMinSize().height <= dialog.GetClientSize().height
                assert dialog.body.GetName() == 'Import plan settings and saved batches'
                assert_footer()
                lower, = [child for child in dialog.body.GetChildren()
                          if isinstance(child, wx.Button) and child.GetLabel() == 'Save re&port...']
                state['lower_action'] = lower
                dialog.SetSize(dialog.GetMinSize())
                wx.CallAfter(resized)
            except BaseException:
                fail()

        def reopened():
            try:
                dialog, = [window for window in wx.GetTopLevelWindows()
                           if window.GetTitle() == 'Import Center' and window.IsShown()]
                state['dialog'] = dialog
                state['phase'] = 'saved batch focused after reopening'
                measure(state['phase'])
                assert dialog.batch['counts']['complete'] == 1
                assert wx.Window.FindFocus() is dialog.batches
                assert_visible(dialog.batches, dialog.body)
                assert_footer()
                state['reopened'] = True
                dialog.close()
            except BaseException:
                fail()

        def group_wait(predicate, callback):
            try:
                if errors:
                    return
                if time.monotonic() - started > 90:
                    raise AssertionError('Import Center native acceptance exceeded its deadline.')
                if predicate():
                    callback()
                else:
                    wx.CallLater(30, group_wait, predicate, callback)
            except BaseException:
                fail()

        def group_imported():
            dialog = state['dialog']
            assert not dialog.busy and dialog.batch['counts']['complete'] == 2, dialog.status.GetValue()
            assert frame.executor is desktop_executor
            assert len(group_calls) == 1
            message, result = group_calls[0]
            assert message['action'] == 'import_group'
            assert message['atomic_group'] == AtomicImportGroup().to_dict()
            assert result['state'] == 'complete' and result['completed'] == 2
            assert {row['request_id'] for row in message['requests']} == state['group_request_ids']
            assert all(row['result']['isolated'] for row in dialog.batch['rows'])
            with library.read(workspace) as db:
                assert db.execute('SELECT count(*) FROM import_publication').fetchone()[0] == 3
            hit, = library.search(workspace, 'Atomic railway source')
            assert library.copy(workspace, hit.ref, hit.revision, 'quote') == 'Atomic railway source'
            for name, raw in group_originals.items():
                assert (group_sources / name).read_bytes() == raw
            state['group_batch_id'] = dialog.batch['batch_id']
            saved = library.import_batch(workspace, state['group_batch_id'])
            assert saved['source_profile'] == OriginalTextProfile(
                64*1024**2, 8*1024**2, 256).to_dict()
            assert 'atomic_group' not in saved
            state['atomic_group_completed'] = True
            import_worker._invoke = original_invoke
            dialog.close()

        def group_start_key():
            try:
                dialog = state['dialog']
                start = state['group_start']
                assert wx.Window.FindFocus() is start
                assert_visible(start, dialog.body)
                assert state['simulator'].Char(wx.WXK_SPACE)
                group_wait(lambda: dialog.busy or dialog.batch['counts'].get('complete') == 2,
                           lambda: poll(group_imported))
            except BaseException:
                fail()

        def group_planned():
            dialog = state['dialog']
            assert dialog.batch['version'] == 3 and dialog.batch['counts']['queued'] == 2
            assert dialog.batch['source_profile'] == OriginalTextProfile(
                64*1024**2, 8*1024**2, 256).to_dict()
            assert dialog.atomic_txt.GetValue()
            assert len(library.browse(workspace)) == 1 and not group_calls
            state['group_request_ids'] = {row['request_id'] for row in dialog.batch['rows']}
            start, = [child for child in dialog.body.GetChildren()
                      if isinstance(child, wx.Button) and child.GetLabel() == '&Start queued files']
            state['group_start'] = start
            import_worker._invoke = observed_group_invoke
            start.SetFocus()
            wx.CallAfter(group_start_key)

        def group_selected():
            dialog = state['dialog']
            assert dialog.atomic_txt.GetValue()
            old = library.root / 'import-batches' / (state['ordinary_batch_id'] + '.json')
            before = old.read_bytes()
            dialog.run()
            assert not dialog.busy and 'saved original-TXT plan' in dialog.status.GetValue()
            assert old.read_bytes() == before and not group_calls
            state['ordinary_plan_group_refused'] = True
            dialog.plan((group_sources,))
            assert dialog.busy and not dialog.atomic_txt.IsEnabled()
            wx.CallLater(50, poll, group_planned)

        def group_toggle_key():
            try:
                dialog = state['dialog']
                assert wx.Window.FindFocus() is dialog.atomic_txt
                assert_visible(dialog.atomic_txt, dialog.body)
                assert state['simulator'].Char(wx.WXK_SPACE)
                group_wait(lambda: dialog.atomic_txt.GetValue(), group_selected)
            except BaseException:
                fail()

        def group_begin():
            try:
                dialog, = [window for window in wx.GetTopLevelWindows()
                           if window.GetTitle() == 'Import Center' and window.IsShown()]
                state['dialog'] = dialog
                state['phase'] = 'explicit original-TXT group control'
                assert dialog.atomic_txt.GetName() == 'Atomic groups for original TXT sources'
                assert not dialog.atomic_txt.GetValue() and dialog.atomic_txt.IsEnabled()
                assert dialog.batch['batch_id'] == state['ordinary_batch_id']
                assert frame.executor is desktop_executor
                dialog.atomic_txt.SetFocus()
                wx.CallAfter(group_toggle_key)
            except BaseException:
                fail()

        def group_reopened():
            try:
                dialog, = [window for window in wx.GetTopLevelWindows()
                           if window.GetTitle() == 'Import Center' and window.IsShown()]
                state['dialog'] = dialog
                state['phase'] = 'atomic result reopened without default opt-in'
                assert dialog.batch['batch_id'] == state['group_batch_id']
                assert dialog.batch['counts']['complete'] == 2
                assert not dialog.atomic_txt.GetValue()
                assert {row['request_id'] for row in dialog.batch['rows']} == state['group_request_ids']
                assert frame.executor is desktop_executor
                assert_footer()
                state['atomic_result_reopened'] = True
                dialog.close()
            except BaseException:
                fail()

        # ScrolledPanel queues its size setup during construction. Let that
        # real event settle before checking geometry or injecting native keys.
        try:
            wx.CallAfter(lambda: wx.CallAfter(begin))
            frame.import_center()
            if not errors:
                wx.CallAfter(lambda: wx.CallAfter(reopened))
                frame.import_center()
            if not errors:
                wx.CallAfter(lambda: wx.CallAfter(group_begin))
                frame.import_center()
            if not errors:
                wx.CallAfter(lambda: wx.CallAfter(group_reopened))
                frame.import_center()
        finally:
            import_worker._invoke = original_invoke
        frame._closing = True
        frame.executor.shutdown(wait=True, cancel_futures=True)
        frame.Destroy()
        application.ProcessPendingEvents()
        if errors:
            raise AssertionError('\n'.join(errors))
        assert state.get('completed'), 'Import Center did not complete the native workflow.'
        assert state.get('keyboard_scrolling') and state.get('reopened')
        assert state.get('ordinary_plan_group_refused')
        assert state.get('atomic_group_completed') and state.get('atomic_result_reopened')
        print(json.dumps({'status': 'PASS', 'native_controls': 'PASS',
                          'planned_import_search_reopen': 'PASS',
                          'native_tab_scroll_after_resize': 'PASS',
                          'saved_batch_focus_visible_on_reopen': 'PASS',
                          'fixed_status_cancel_close': 'PASS',
                          'atomic_checkbox_native_keyboard': 'PASS',
                          'ordinary_plan_group_refused': 'PASS',
                          'actual_two_member_group_one_owned_worker': 'PASS',
                          'atomic_result_reopened_without_default_opt_in': 'PASS',
                          'group_native_invocations': len(group_calls),
                          'group_actual_members': len(group_calls[0][0]['requests']),
                          'controlled_seams': ['authored selected source folders',
                              'delegating observation of the unchanged owned worker'],
                          'geometry': geometry, 'nvda': 'NOT_RUN'}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
