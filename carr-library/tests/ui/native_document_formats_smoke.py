"""Native import/reading controls for actual additional-format source data.

Default execution imports the installed distribution. Use --source only for an
explicit checkout check. Synthetic input selection is supplied to Import Center;
native picker construction is checked, but operating the OS file picker and
manual NVDA/speech acceptance are not claimed. Missing wx/display exits 77.
The optional --res10-corpus --source profile adds the existing mixed-format
fixtures and checks each admitted document in the actual native reader.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory
from time import monotonic
import traceback


os.environ.update(ORT_DISABLE_TELEMETRY='1', HF_HUB_DISABLE_TELEMETRY='1',
                  HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', DO_NOT_TRACK='1')


def not_run(reason):
    print(json.dumps({'status': 'NOT_RUN', 'reason': reason, 'nvda': 'NOT_RUN'}), flush=True)
    return 77


def prepare_sources(selected, *, res10_corpus=False):
    """Keep the default two inputs; optionally reuse the RES-10 source corpus."""
    original = ('<!doctype html><html><head><script>Hiddenexecutor</script></head><body>'
                '<p>Native document first paragraph. Наукова бібліотека — štúdia.</p>'
                '<p>Native document second paragraph.</p></body></html>').encode('utf-8')
    html = selected / 'Дослідження.html'
    html.write_bytes(original)
    markdown = selected / 'notes.md'
    markdown.write_text('# Native Markdown\n\nOriginal symbolic **notation**.', encoding='utf-8')
    sources = {
        html.name: {'kind': 'html', 'marker': 'Native document first paragraph. Наукова бібліотека — štúdia.',
                    'sha256': sha256(original).hexdigest()},
        markdown.name: {'kind': 'md', 'marker': '# Native Markdown',
                        'sha256': sha256(markdown.read_bytes()).hexdigest()},
    }
    if res10_corpus:
        from tests.e2e.test_res10_mixed_corpus import make_corpus
        for name, (marker, kind, digest) in make_corpus(selected, per_format=1).items():
            sources[name] = {'kind': kind, 'marker': marker, 'sha256': digest}
    return sources


def res10_batch_report(batch, sources):
    """Validate actual worker outcomes; this alone does not claim native UI."""
    assert {item['kind'] for item in sources.values()} == {'html', 'md', 'txt', 'pdf', 'docx', 'epub'}
    rows = {row['file']: row for row in batch['rows']}
    assert len(rows) == len(batch['rows']) == 9
    assert batch['state'] == 'attention'
    counts = batch['counts']
    assert counts['complete'] == 6 and counts['duplicate'] == 1
    assert counts['failed'] + counts['rejected'] == 2
    assert all(counts[state] == 0 for state in ('queued', 'running', 'quarantined', 'excluded'))
    for name, source in sources.items():
        row = rows[name]
        assert row['state'] == 'complete'
        assert row['manifest']['sha256'] == source['sha256']
        assert row['result']['isolated'] is True
        assert row['result']['verified'] is (source['kind'] == 'txt')
    duplicate = rows['zz-duplicate.txt']
    assert duplicate['state'] == 'duplicate'
    assert duplicate['manifest']['sha256'] == sources['00-txt-Ґанок-ž.txt']['sha256']
    rejected = []
    for name in ('zz-corrupt.docx', 'zz-encrypted.pdf'):
        row = rows[name]
        assert row['state'] in ('rejected', 'failed')
        assert row['message'] or (row.get('result') or {}).get('message')
        rejected.append({'file': name, 'state': row['state']})
    return {'schema': 'res10-native-document-corpus/1', 'input_files': 9,
            'published': 6, 'duplicates': 1, 'rejected_or_failed': 2,
            'formats': sorted(item['kind'] for item in sources.values()),
            'rejections': rejected, 'reader_results': []}


def run_native(source=None, *, res10_corpus=False):
    if res10_corpus and source is None:
        raise ValueError('The RES-10 corpus requires an explicit --source checkout.')
    if sys.platform not in ('win32', 'darwin') and not (
            os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')):
        return not_run('A native display is unavailable.')
    try:
        import wx
    except (ImportError, OSError) as exc:
        return not_run('Native wxPython is unavailable: ' + str(exc))
    if source is not None:
        sys.path[:0] = [str(source / 'src'), str(source)]
    import carr_library.extract.document_formats as formats_module
    import carr_library.ui.import_center as import_module
    import carr_library.ui.desktop_app as desktop_module
    from carr_library.application import LibraryApp
    from carr_library.reader.reading_desk import ReadingDesk
    from carr_library.reader.reading_state import ReadingState
    from carr_library.ui.reading_desk import ReadingDialog

    try:
        application = wx.App(False)
    except (Exception, SystemExit) as exc:
        return not_run('Native wx application could not open: ' + str(exc))

    checks, errors, state = [], [], {}
    started = monotonic()
    origins = {module.__name__: str(Path(module.__file__).resolve())
               for module in (formats_module, import_module, desktop_module)}

    def check(name, condition):
        if not condition:
            raise AssertionError(name)
        checks.append(name)
        print('PASS:', name, flush=True)

    checkout = Path(__file__).resolve().parents[2]
    if source is None:
        check('native document modules are loaded from the installed distribution',
              all(not Path(origin).is_relative_to(checkout) for origin in origins.values()))

    def pump(predicate, timeout=10):
        deadline = monotonic() + timeout
        while monotonic() < deadline:
            application.Yield()
            if predicate():
                return True
            wx.MilliSleep(10)
        return False

    with TemporaryDirectory(prefix='carr-native-document-formats-') as temporary:
        root = Path(temporary)
        selected = root / 'selected'
        selected.mkdir()
        sources = prepare_sources(selected, res10_corpus=res10_corpus)
        html = selected / 'Дослідження.html'
        original = html.read_bytes()
        input_digests = {path.name: sha256(path.read_bytes()).hexdigest() for path in selected.iterdir()}
        library = LibraryApp(root / 'data')
        workspace = library.create_workspace('Native additional documents')
        frame = desktop_module.DesktopFrame(library)
        frame.Show()

        try:
            picker = wx.FileDialog(frame, 'Native format choices',
                wildcard=formats_module.file_dialog_wildcard(),
                style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST | wx.FD_MULTIPLE)
            try:
                wildcard = picker.GetWildcard()
                check('native file selector includes all additional formats',
                    all('*' + extension in wildcard for extension in
                        ('.html', '.md', '.eml', '.fb2', '.odt', '.ods', '.odp', '.pptx', '.xlsx')))
            finally:
                picker.Destroy()

            help_menu = None
            for index in range(frame.GetMenuBar().GetMenuCount()):
                menu = frame.GetMenuBar().GetMenu(index)
                for item in menu.GetMenuItems():
                    if item.GetItemLabelText() == 'Document formats':
                        help_menu = item
            check('document support help is reachable from the native menu', help_menu is not None)

            def inspect_help():
                dialog = None
                try:
                    dialog, = [window for window in wx.GetTopLevelWindows()
                               if window.GetTitle() == 'Document formats']
                    text, = [child for child in dialog.GetChildren() if isinstance(child, wx.TextCtrl)]
                    check('format help has a named read-only multiline text control',
                        text.GetName() == 'Document formats'
                        and bool(text.GetWindowStyleFlag() & wx.TE_READONLY)
                        and bool(text.GetWindowStyleFlag() & wx.TE_MULTILINE))
                    check('format help describes unverified text and unsupported conversions',
                        'unverified logical segments' in text.GetValue()
                        and 'RTF' in text.GetValue() and 'not handled' in text.GetValue())
                    text.SetFocus()
                    check('format help can receive native keyboard focus', pump(lambda: wx.Window.FindFocus() is text))
                except BaseException:
                    errors.append(traceback.format_exc())
                finally:
                    if dialog is not None:
                        dialog.EndModal(wx.ID_CANCEL)
            wx.CallAfter(inspect_help)
            event = wx.CommandEvent(wx.EVT_MENU.typeId, help_menu.GetId())
            check('native document help menu event is handled', frame.GetEventHandler().ProcessEvent(event))
            if errors:
                raise AssertionError('\n'.join(errors))

            def fail():
                errors.append(traceback.format_exc())
                frame.cancel_event.set()
                dialog = state.get('import')
                if dialog is not None:
                    dialog.EndModal(wx.ID_CANCEL)

            def poll(callback):
                try:
                    if monotonic() - started > 90:
                        raise TimeoutError('Native document import exceeded its acceptance deadline.')
                    if state['import'].busy:
                        wx.CallLater(50, poll, callback)
                    else:
                        callback()
                except BaseException:
                    fail()

            def imported():
                dialog = state['import']
                if res10_corpus:
                    state['corpus'] = res10_batch_report(dialog.batch, sources)
                    check('native mixed queue imports six originals and retains three non-imported outcomes', True)
                    for index, row in enumerate(dialog.batch['rows']):
                        dialog.rows.SetSelection(index)
                        event = wx.CommandEvent(wx.EVT_LISTBOX.typeId, dialog.rows.GetId())
                        event.SetEventObject(dialog.rows)
                        check('native corpus result selection is handled: ' + row['file'],
                              dialog.rows.GetEventHandler().ProcessEvent(event))
                        check('native corpus result details retain the actual source filename: ' + row['file'],
                              row['file'] in dialog.details.GetValue())
                    state['corpus_rows'] = [row for row in dialog.batch['rows'] if row['state'] == 'complete']
                else:
                    check('native queue completes both actual document imports',
                          dialog.batch['state'] == 'complete' and dialog.batch['counts']['complete'] == 2)
                    check('queue does not approve additional format text',
                          all(row['result']['verified'] is False for row in dialog.batch['rows']))
                html_index = next(i for i, row in enumerate(dialog.batch['rows']) if row['file'].endswith('.html'))
                dialog.rows.SetSelection(html_index)
                event = wx.CommandEvent(wx.EVT_LISTBOX.typeId, dialog.rows.GetId())
                event.SetEventObject(dialog.rows)
                check('native selected-file event is handled', dialog.rows.GetEventHandler().ProcessEvent(event))
                check('selected file details explain unverified logical segments',
                      'unverified logical segments' in dialog.details.GetValue())
                dialog.details.SetFocus()
                check('actual result details control can receive keyboard focus',
                      pump(lambda: wx.Window.FindFocus() is dialog.details))
                state['html_result'] = dialog.batch['rows'][html_index]['result']
                state['imported'] = True
                dialog.close()

            def planned():
                dialog = state['import']
                if res10_corpus:
                    rows = {row['file']: row for row in dialog.batch['rows']}
                    check('native queue recognizes all nine mixed-corpus files',
                          len(rows) == 9 and dialog.rows.GetCount() == 9)
                    check('native queue plans each of the six distinct originals',
                          all(rows[name]['state'] == 'queued' for name in sources))
                    check('native queue identifies the exact TXT duplicate before import',
                          dialog.batch['counts']['duplicate'] == 1
                          and rows['zz-duplicate.txt']['state'] == 'duplicate')
                else:
                    check('native queue recognizes HTML and Markdown as two documents',
                          dialog.batch['counts']['queued'] == 2 and dialog.rows.GetCount() == 2)
                button = next(child for child in dialog.body.GetChildren()
                              if isinstance(child, wx.Button) and child.GetLabel() == '&Start queued files')
                event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
                event.SetEventObject(button)
                check('native Start queued files button event launches work',
                      button.GetEventHandler().ProcessEvent(event) and dialog.busy)
                wx.CallLater(50, poll, imported)

            def begin_import():
                try:
                    dialog, = [window for window in wx.GetTopLevelWindows()
                               if window.GetTitle() == 'Import Center']
                    state['import'] = dialog
                    check('native import controls expose their spoken names',
                          dialog.rows.GetName() == 'Files and import status'
                          and dialog.details.GetName() == 'Selected file details'
                          and dialog.status.GetName() == 'Import Center status')
                    dialog.plan((selected,))
                    check('document preflight runs asynchronously with cancellation enabled',
                          dialog.busy and dialog.cancel.IsEnabled())
                    wx.CallLater(50, poll, planned)
                except BaseException:
                    fail()

            wx.CallAfter(begin_import)
            frame.import_center()
            if errors:
                raise AssertionError('\n'.join(errors))
            check('native document import workflow completed', state.get('imported') is True)
            imported = state['html_result']
            book = next(book for book in library.browse(workspace) if book.edition_id == imported['edition'])
            check('native import retains source bytes and digest exactly',
                  book.asset == sha256(original).hexdigest()
                  and library.assets.resolve(book.asset).read_bytes() == original and html.read_bytes() == original)
            check('script text is not searchable after real HTML parsing', library.search(workspace, 'Hiddenexecutor') == ())
            reader = ReadingDialog(frame, ReadingDesk(library, workspace, book.edition_id),
                                   ReadingState(library.root), lambda: None)
            reader.dialog.Show()
            reader.dialog.Raise()
            try:
                reader._run('Reading imported HTML', reader.controller.start, reader._page)
                check('native document reader loads asynchronously', pump(lambda: not reader.busy))
                check('native reader shows actual imported Unicode text',
                      'Native document first paragraph. Наукова бібліотека — štúdia.' in reader.text.GetValue())
                check('native reader exposes named read-only source text',
                      reader.text.GetName() == 'Full source page or text segment'
                      and bool(reader.text.GetWindowStyleFlag() & wx.TE_READONLY))
                check('native reader exposes the unverified logical source location',
                      reader.controller.current.locator.kind == 'logical_segment'
                      and reader.controller.current.verified is False
                      and 'unverified' in reader.location.GetValue().lower())
                check('native imported text receives keyboard focus', pump(lambda: wx.Window.FindFocus() is reader.text))
                next_button = next(button for button in reader.buttons if button.GetName() == 'Next source location')
                event = wx.CommandEvent(wx.EVT_BUTTON.typeId, next_button.GetId())
                event.SetEventObject(next_button)
                check('native next-document-segment button event is handled',
                      next_button.GetEventHandler().ProcessEvent(event))
                check('native next-segment reads second source paragraph',
                      pump(lambda: not reader.busy) and 'Native document second paragraph.' in reader.text.GetValue())
                check('reading never converts imported text into approved quotation',
                      reader.controller.current.verified is False)
                if res10_corpus:
                    state['corpus']['reader_results'].append({
                        'format': 'html', 'file': html.name, 'asset_sha256': book.asset,
                        'locator_kind': reader.controller.current.locator.kind,
                        'source_verified': reader.controller.current.verified,
                        'native_reader': 'PASS'})
            finally:
                reader.close()
                reader.dialog.Destroy()
            if res10_corpus:
                for row in state['corpus_rows']:
                    expected = sources[row['file']]
                    if expected['kind'] == 'html':
                        continue
                    check('native mixed-format run remains within its acceptance deadline',
                          monotonic() - started < 90)
                    book = next(book for book in library.browse(workspace)
                                if book.edition_id == row['edition_id'])
                    check('mixed source retains its exact original bytes: ' + expected['kind'],
                          book.asset == expected['sha256']
                          and sha256(library.assets.resolve(book.asset).read_bytes()).hexdigest() == book.asset)
                    reader = ReadingDialog(frame, ReadingDesk(library, workspace, book.edition_id),
                                           ReadingState(library.root), lambda: None)
                    reader.dialog.Show()
                    reader.dialog.Raise()
                    try:
                        reader._run('Reading imported ' + expected['kind'], reader.controller.start, reader._page)
                        check('native reader loads real source content: ' + expected['kind'],
                              pump(lambda: not reader.busy, timeout=min(10, max(0, 90 - (monotonic() - started))))
                              and expected['marker'] in reader.text.GetValue())
                        check('native reader preserves the original authority: ' + expected['kind'],
                              reader.controller.current.verified is (expected['kind'] == 'txt')
                              and reader.controller.current.locator.kind == (
                                  'physical_page' if expected['kind'] == 'pdf' else 'logical_segment'))
                        check('native reader exposes named read-only text: ' + expected['kind'],
                              reader.text.GetName() == 'Full source page or text segment'
                              and bool(reader.text.GetWindowStyleFlag() & wx.TE_READONLY))
                        check('native corpus text receives keyboard focus: ' + expected['kind'],
                              pump(lambda: wx.Window.FindFocus() is reader.text,
                                   timeout=min(10, max(0, 90 - (monotonic() - started)))))
                        state['corpus']['reader_results'].append({
                            'format': expected['kind'], 'file': row['file'], 'asset_sha256': book.asset,
                            'locator_kind': reader.controller.current.locator.kind,
                            'source_verified': reader.controller.current.verified,
                            'native_reader': 'PASS'})
                    finally:
                        reader.close()
                        reader.dialog.Destroy()
                check('native reader completed every mixed-corpus format',
                      sorted(item['format'] for item in state['corpus']['reader_results'])
                      == state['corpus']['formats'])
                check('mixed-corpus inputs remain byte-identical including failed originals',
                      {path.name: sha256(path.read_bytes()).hexdigest() for path in selected.iterdir()}
                      == input_digests)
                check('native mixed-format acceptance stayed within 90 seconds', monotonic() - started <= 90)
                state['corpus']['elapsed_seconds'] = round(monotonic() - started, 3)
        finally:
            frame._closing = True
            frame.cancel_event.set()
            frame.executor.shutdown(wait=True, cancel_futures=True)
            frame.Destroy()
            application.Yield()

    report = {'status': 'PASS', 'checks': len(checks), 'wx': wx.version(),
                      'platform': platform.system(), 'origins': origins,
                      'source_override': str(source) if source is not None else None,
                      'input_selection': 'synthetic paths supplied to actual Import Center',
                      'native_file_picker_operation': 'NOT_RUN', 'nvda': 'NOT_RUN'}
    if res10_corpus:
        report['res10_corpus'] = state['corpus']
    print(json.dumps(report, sort_keys=True), flush=True)
    return 0


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--native', action='store_true')
    parser.add_argument('--source', type=Path, default=None)
    parser.add_argument('--res10-corpus', action='store_true',
                        help='Use the nine-file RES-10 fixture corpus; requires --source.')
    args = parser.parse_args()
    if args.res10_corpus and args.source is None:
        parser.error('--res10-corpus requires --source.')
    return run_native(args.source.resolve() if args.source is not None else None,
                      res10_corpus=args.res10_corpus)


if __name__ == '__main__':
    raise SystemExit(main())
