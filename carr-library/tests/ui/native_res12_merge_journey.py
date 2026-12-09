"""Additive ordinary keyboard/NVDA acceptance of reviewed backup merging.

Run inside the existing owned source/NVDA host. Fixture creation uses application
APIs and is labelled separately. Every claimed review, choice, cancellation,
merge and library opening uses foreground native keyboard input. This helper
keeps the host DesktopFrame, executor, progress lifetime and NVDA shutdown intact.
"""
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from time import monotonic
from uuid import uuid4


SOURCE_TEXT = 'Exact retained merge quotation. Незмінна цитата.'
WORKSPACE = 'Native merge sources'
SOURCE_TITLE = 'Retained merge original'
TOPIC = 'Merge review topic'
FIRST_NOTE = 'First editable note remains in checked history.'
SECOND_NOTE = 'Second editable note was explicitly selected.'


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def tree_identity(root):
    """The tiny authored fixture is bounded before any full-file read."""
    paths = sorted(path for path in root.rglob('*') if path.is_file())
    require(len(paths) <= 100, 'The synthetic merge fixture has too many files.')
    require(sum(path.stat().st_size for path in paths) <= 16 * 1024 * 1024,
            'The synthetic merge fixture exceeded its byte bound.')
    return {path.relative_to(root).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in paths}


def fixture(root):
    """Prepare two genuine verified backups; this is not a keyboard claim."""
    from carr_library.application import LibraryApp
    from carr_library.library_backup import create_backup, restore_backup
    root.mkdir(exist_ok=False)
    app = LibraryApp(root / 'authored-source')
    workspace = app.create_workspace(WORKSPACE)
    app.add_text(workspace, SOURCE_TITLE, SOURCE_TEXT)
    topic = app.create_topic(workspace, TOPIC)
    hit, = app.search(workspace, 'retained')
    evidence = app.save_hit(workspace, topic, hit.ref, hit.revision, 'Original editable note.')
    source = app.evidence(workspace, topic)[0]
    base = root / 'base-backup'
    base_hash = create_backup(app, base)
    folders, checksums = [], []
    for side, note in (('first', FIRST_NOTE), ('second', SECOND_NOTE)):
        branch = LibraryApp(restore_backup(base, root / (side + '-library'), base_hash))
        with branch.write(workspace) as db:
            db.execute('UPDATE research_evidence SET note=? WHERE id=?', (note, evidence))
        branch.create_topic(workspace, side + ' independently retained topic')
        folder = root / (side + '-backup')
        folders.append(folder)
        checksums.append(create_backup(branch, folder))
    return dict(root=root, workspace=workspace, topic=topic, evidence=evidence,
                anchor=source.anchor, source_citation=hit.citation, folders=folders, checksums=checksums,
                input_identity=[tree_identity(path) for path in folders],
                source_identity=tree_identity(app.root), source_root=app.root)


def verify_result(data, destination):
    """Read the real published catalog and authenticated history after UI work."""
    from carr_library.application import LibraryApp
    from carr_library import backup_merge_history as history
    from carr_library.library_backup import INCOMPLETE
    require(not (destination / INCOMPLETE).exists(), 'Merge retained an incomplete-publication marker.')
    result = LibraryApp(destination)
    evidence, = result.evidence(data['workspace'], data['topic'])
    require(evidence.note == SECOND_NOTE, 'The selected editable version was not published.')
    require(evidence.anchor == data['anchor'], 'Merging changed a frozen source/citation identity.')
    require(len(result.topics(data['workspace'])) == 3, 'A nonconflicting topic was lost.')
    hit, = result.search(data['workspace'], 'retained')
    require(hit.revision == data['anchor'].identity.revision and hit.quote == data['anchor'].quote
            and hit.citation == data['source_citation'],
            'The merged ordinary search did not return the exact retained source.')
    with result.read(data['workspace']) as db:
        raw, digest = db.execute('SELECT raw,digest FROM page WHERE revision=? AND ordinal=1',
            (data['anchor'].identity.revision,)).fetchone()
    require(raw == SOURCE_TEXT and digest == sha256(SOURCE_TEXT.encode()).hexdigest(),
            'The full retained source bytes changed during merging.')
    history.validate_state_tree(destination)
    archives = list((destination / history.DIRECTORY).iterdir())
    require(len(archives) == 1, 'Expected one authenticated merge history.')
    archive = archives[0]
    manifest = json.loads((archive / 'manifest.json').read_bytes())
    require(manifest['inputs'] == data['checksums'], 'History is not bound to both reviewed backups.')
    require(len(manifest['decisions']) == 1 and set(manifest['decisions'].values()) == {'second'},
            'History does not retain the explicit second-version choice.')
    losing = [row for row in manifest['entries'] if row['kind'] == 'catalog']
    require(len(losing) == 1, 'Expected exactly one losing editable record.')
    record = json.loads((archive / 'files' / losing[0]['sha256']).read_bytes())
    require(record['record']['note'] == FIRST_NOTE, 'The losing note was not preserved in history.')
    require([tree_identity(path) for path in data['folders']] == data['input_identity'],
            'A reviewed backup changed during merging.')
    require(tree_identity(data['source_root']) == data['source_identity'],
            'The authored source library changed during merging.')
    require(not any((destination / name).exists() for name in (
        'api-connections.json', 'api-operations.sqlite', 'api-preferences.json', 'api-task-reviews')),
        'Merge copied provider credentials, approval or runtime preferences.')
    return dict(root=str(destination), history_sha256=archive.name,
                review_sha256=manifest['review_sha256'], inputs=data['checksums'],
                decisions=manifest['decisions'], exact_source_and_citation=True,
                losing_note_retained=True, nonconflicting_topics=3,
                input_backups_unchanged=True, authored_library_unchanged=True)


def semantic_button(rows, caption, *, affirmative):
    matches = [row for row in rows if row['class_name'].casefold() == 'button'
               and row['visible'] and row['enabled']
               and row['text'].replace('&', '') == caption]
    allowed = {0, 6, 5103} if affirmative else {0, 7, 5104}
    require(len(matches) == 1 and matches[0]['control_id'] in allowed,
            'The owned merge-completion choice is ambiguous or contradictory.')
    return matches[0]['hwnd']


def menu_signature(menu):
    identifiers = tuple(item.GetId() for item in menu.GetMenuItems() if not item.IsSeparator())
    require(identifiers and len(set(identifiers)) == len(identifiers),
            'The native menu command inventory is empty or ambiguous.')
    return identifiers


def load_sibling(name):
    path = Path(__file__).with_name(name)
    require(path.is_file(), 'The current owned native support file is absent: ' + name)
    spec = importlib.util.spec_from_file_location('merge_' + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_merge_journey(context):
    wx, o, frame, state = context.wx, context.o, context.frame, context.state
    from carr_library.ui.backup_merge_dialog import translator
    from carr_library.ui.backup_dialog_labels import backup_translator
    from carr_library.ui.library_lifecycle_labels import library_text
    tr, backup_tr = translator(frame), backup_translator(frame)
    library_tr = lambda value: library_text(frame, value)
    old_root = Path(frame.library.root)
    frame_hwnd = int(frame.GetHandle())
    original_requests = len(context.peer.requests) if hasattr(context, 'peer') else None
    report = dict(status='FAIL', fixture_initiation='application_api',
                  acceptance_initiation='native emulated foreground keyboard',
                  physical_keyboard='NOT_RUN', manual_listening='NOT_RUN', checks=[],
                  menus=[], directories=[], speech_assertions=[], old_root=str(old_root),
                  frame_hwnd=frame_hwnd)
    context.report['merge_journey'] = report
    recovery = load_sibling('native_application_recovery_smoke.py')
    observer = load_sibling('probe_literature_matrix_providers.py')
    native = recovery.Foreground()
    report['helper_sha256'] = {name: sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
        for name in ('native_res12_merge_journey.py', 'native_application_recovery_smoke.py',
                     'probe_literature_matrix_providers.py', 'probe_catalog_quality_providers.py')}
    report['product_sha256'] = {
        module.__name__: sha256(Path(module.__file__).read_bytes()).hexdigest()
        for module in (importlib.import_module('carr_library.backup_merge'),
                       importlib.import_module('carr_library.backup_merge_catalog'),
                       importlib.import_module('carr_library.backup_merge_pending'),
                       importlib.import_module('carr_library.backup_merge_history'),
                       importlib.import_module('carr_library.ui.backup_merge_dialog'))}

    def check(label, condition):
        o.check('merge: ' + label, condition)
        report['checks'].append(label)

    def modal(title):
        return next((window for window in wx.GetTopLevelWindows()
                     if isinstance(window, wx.Dialog) and o.shown(window)
                     and window.GetTitle() == title), None)

    def text_prompt(title, value):
        yield from o.wait(lambda: modal(title), 'merge native text prompt: ' + title)
        dialog = modal(title)
        controls = [control for control in o.children(dialog)
                    if isinstance(control, wx.TextCtrl) and control.IsEditable()]
        require(len(controls) == 1, 'The merge prompt has no unique editable control.')
        yield from o.tab_to(controls[0])
        o.press(ord('A'), wx.MOD_CONTROL)
        o.type_ascii(value)
        yield from o.wait(lambda: controls[0].GetValue() == value, 'exact merge prompt input')
        check('exact keyboard text: ' + title, controls[0].GetValue() == value)
        o.press(wx.WXK_RETURN)
        yield from o.wait(lambda: not o.shown(dialog), 'merge text prompt accepted')

    def read(control, expected, label, speech_parts=None, *, seek_target=False):
        yield from o.tab_to(control)
        o.mark(label)
        reader = o.research.NativeReadAll(wx, o.simulator, o.native.GetForegroundWindow,
                                         o.actions, control, expected, seek_target=seek_target)
        state['reader'] = reader
        try:
            parts = speech_parts or [expected]
            yield from o.wait(lambda: reader() and o.spoken(label, parts),
                              'actual merge NVDA content: ' + label, 20)
            item = dict(name=label, required_text=expected, required_parts=parts,
                        source_sha256=sha256(control.GetValue().encode()).hexdigest(),
                        events=o.speech_rows(label))
            report['speech_assertions'].append(item)
            context.report.setdefault('speech_assertions', []).append(item)
        finally:
            state.pop('reader', None)
            reader.close(suppress_errors=state.get('failed', False))

    def menu(command_id):
        binding = frame.keyboard_commands.bindings.get(command_id)
        require(binding is not None, 'The ordinary native command is not registered: ' + command_id)
        bar, item = frame.GetMenuBar(), binding.item
        selected = bar.GetMenu(binding.top_index)
        signature = menu_signature(selected)
        wanted = item.GetId()
        require(wanted in signature and item.IsEnabled(), 'The requested native menu item is unavailable.')
        seen = {'menus': [], 'highlights': []}
        def opened(event):
            current = event.GetMenu()
            if current is not None:
                seen['menus'].append(menu_signature(current))
            event.Skip()
        def highlighted(event):
            seen['highlights'].append(event.GetId())
            event.Skip()
        frame.Bind(wx.EVT_MENU_OPEN, opened)
        frame.Bind(wx.EVT_MENU_HIGHLIGHT_ALL, highlighted)
        try:
            o.press(wx.WXK_F10)
            yield from o.tick('activate actual merge menu bar')
            o.press(wx.WXK_HOME)
            for _ in range(binding.top_index):
                o.press(wx.WXK_RIGHT)
                yield from o.tick('select actual merge top-level menu')
            o.press(wx.WXK_DOWN)
            yield from o.wait(lambda: signature in seen['menus'], 'exact native merge menu opened')
            o.press(wx.WXK_HOME)
            for _ in range(signature.index(wanted)):
                o.press(wx.WXK_DOWN)
                yield from o.tick('navigate actual merge command')
            yield from o.wait(lambda: bool(seen['highlights']) and seen['highlights'][-1] == wanted,
                              'exact native merge command highlighted')
            report['menus'].append(dict(command_id=command_id, complete_menu_ids=signature,
                                        selected_id=wanted, observed=seen))
            o.press(wx.WXK_RETURN)
            yield from o.tick('activate observed native merge command')
        finally:
            frame.Unbind(wx.EVT_MENU_OPEN, handler=opened)
            frame.Unbind(wx.EVT_MENU_HIGHLIGHT_ALL, handler=highlighted)

    def directory(title, destination):
        yield from o.wait(lambda: native.title(title), 'ordinary merge folder picker: ' + title)
        hwnd = native.title(title)
        deadline = monotonic() + 15
        observation = yield from recovery.native_folder_address(o.simulator, native,
            hwnd=hwnd, title=title, destination=destination, alt_key=wx.WXK_ALT,
            control_key=wx.WXK_CONTROL, enter_key=wx.WXK_RETURN, type_text=o.type_ascii,
            actions=o.actions, wait=o.wait)
        targets = [dict(hwnd=row['hwnd']) for row in native.children(hwnd)
                   if row['class_name'] == 'ToolbarWindow32' and row['visible']]
        require(targets and len(targets) <= 16, 'The native merge folder address is unavailable or unbounded.')
        remaining = deadline - monotonic()
        require(remaining > 0, 'Native merge folder navigation exceeded fifteen seconds.')
        rows = observer.observe(wx.GetApp(), targets, min(10.0, remaining))
        require(native.title(title) == hwnd, 'The independently observed native folder changed.')
        observation['shell_address'] = recovery.selected_folder_address(rows, str(destination))
        observation['provider_observations'] = rows
        report['directories'].append(dict(title=title, **observation))
        for _ in range(60):
            buttons = [row for row in native.children(hwnd) if row['class_name'] == 'Button'
                       and row['visible'] and row['enabled']
                       and row['text'].replace('&', '') in ('Select Folder', 'OK', 'Open')]
            require(len(buttons) == 1, 'The owned folder confirmation button is ambiguous.')
            if native.focus() == buttons[0]['hwnd']:
                break
            o.press(wx.WXK_TAB)
            yield from o.tick('Tab to actual merge folder confirmation')
        else:
            raise AssertionError('The actual folder confirmation was unreachable with Tab.')
        o.press(wx.WXK_RETURN)
        yield from o.wait(lambda: not native.title(title), 'native merge folder accepted')

    parent = old_root.parent / ('native-merge-' + uuid4().hex)
    future = frame.executor.submit(fixture, parent)
    yield from o.wait(future.done, 'prepare actual authored merge backups', 40)
    data = future.result()
    destination = parent / 'merged-library'
    report['fixture'] = dict(root=str(parent), input_backups=[str(path) for path in data['folders']],
                             input_sha256=data['checksums'], destination=str(destination))

    def review():
        yield from menu('library.merge_backups')
        title = backup_tr('Complete-backup capacity')
        yield from o.wait(lambda: modal(title), 'ordinary merge capacity chooser')
        chooser = modal(title)
        lists = [control for control in o.children(chooser) if isinstance(control, wx.ListBox)]
        require(len(lists) == 1, 'The ordinary capacity chooser has no unique native list.')
        yield from o.tab_to(lists[0])
        o.press(wx.WXK_HOME)
        yield from o.tick('select ordinary merge capacity')
        check('explicit ordinary capacity', lists[0].GetSelection() == 0)
        o.press(wx.WXK_RETURN)
        yield from o.wait(lambda: not o.shown(chooser), 'capacity selection accepted')
        for position, side in enumerate(('first', 'second')):
            yield from directory(tr('Select the ' + side + ' backup folder'), data['folders'][position])
            yield from text_prompt(tr(side.title() + ' backup checksum'), data['checksums'][position])
        yield from directory(backup_tr('Choose a parent folder for the new destination'), parent)
        yield from text_prompt(backup_tr('New folder name'), destination.name)
        yield from o.wait(lambda: modal(tr('Review backup conflicts')), 'actual complete conflict preview', 60)
        dialog = modal(tr('Review backup conflicts'))
        check('review shows one actual note conflict', len(dialog.rows) == 1 and len(dialog.conflicts) == 1)
        check('both note versions are visible', FIRST_NOTE in dialog.details.GetValue()
              and SECOND_NOTE in dialog.details.GetValue())
        check('review uses source and topic names', SOURCE_TITLE in dialog.inventory.GetString(0)
              and TOPIC in dialog.inventory.GetString(0))
        check('actual review starts unresolved', dialog.choice.GetSelection() == 0 and not dialog.decisions)
        check('native Merge disabled until choice', not dialog.merge.IsEnabled())
        check('native Cancel is the default', dialog.GetDefaultItem().GetId() == wx.ID_CANCEL)
        check('preview has no output publication', not destination.exists())
        yield from read(dialog.status, tr('Selected {done} of {total} conflicts.', done=0, total=1),
                        'merge-unresolved-' + str(len(report['menus'])))
        return dialog

    dialog = yield from review()
    yield from read(dialog.details, dialog.details.GetValue().splitlines()[0], 'merge-source-and-topic',
                    [SOURCE_TITLE, TOPIC])
    for label, note in (('merge-first-version', FIRST_NOTE), ('merge-second-version', SECOND_NOTE)):
        lines = [line for line in dialog.details.GetValue().splitlines() if note in line]
        require(len(lines) == 1, 'The native conflict reader does not have one exact editable version.')
        yield from read(dialog.details, lines[0], label, [note], seek_target=True)
    cancelled_hwnd = int(dialog.GetHandle())
    o.press(wx.WXK_ESCAPE)
    yield from o.wait(lambda: not o.native.IsWindow(cancelled_hwnd) and not frame.working,
                      'actual Cancel closes merge preview')
    check('Cancel publishes nothing', not destination.exists())
    check('Cancel keeps current library', Path(frame.library.root) == old_root)
    check('Cancel leaves both backups byte-identical',
          [tree_identity(path) for path in data['folders']] == data['input_identity'])

    dialog = yield from review()
    yield from o.tab_to(dialog.choice)
    o.press(wx.WXK_HOME)
    o.press(wx.WXK_DOWN)
    yield from o.tick('first editable merge version')
    o.press(wx.WXK_DOWN)
    yield from o.wait(lambda: dialog.choice.GetSelection() == 2, 'second editable merge version')
    check('actual choice binds exact conflict', len(dialog.decisions) == 1
          and set(dialog.decisions.values()) == {'second'})
    check('native Merge enabled after explicit choice', dialog.merge.IsEnabled())
    yield from read(dialog.status, tr('Selected {done} of {total} conflicts.', done=1, total=1),
                    'merge-explicit-choice')
    yield from o.tab_to(dialog.merge)
    o.press(wx.WXK_RETURN)
    complete_title = tr('Merge complete')
    yield from o.wait(lambda: native.title(complete_title), 'native verified merge completion', 60)
    completion_hwnd = native.title(complete_title)
    no_button = semantic_button(native.children(completion_hwnd), tr('Open later'), affirmative=False)
    check('native open-after-merge defaults to No', native.focus() == no_button)
    check('completion has not switched libraries', Path(frame.library.root) == old_root)
    o.press(wx.WXK_RETURN)
    yield from o.wait(lambda: modal(complete_title) is not None
                      and any(isinstance(control, wx.TextCtrl) for control in o.children(modal(complete_title))),
                      'default No opens the merge receipt')
    receipt_dialog = modal(complete_title)
    readers = [control for control in o.children(receipt_dialog) if isinstance(control, wx.TextCtrl)]
    require(len(readers) == 1, 'The merge receipt has no unique read-only native text control.')
    receipt_text = readers[0].GetValue()
    check('native receipt identifies new library', str(destination) in receipt_text)
    check('default No kept current library', Path(frame.library.root) == old_root)
    o.press(wx.WXK_ESCAPE)
    yield from o.wait(lambda: not o.shown(receipt_dialog), 'native merge receipt dismissed')
    verified = frame.executor.submit(verify_result, data, destination)
    yield from o.wait(verified.done, 'read exact published merge and authenticated history', 30)
    report['result'] = verified.result()
    check('receipt matches authenticated history', report['result']['history_sha256'] in receipt_text)

    for path, label in ((destination, 'new merged library'), (old_root, 'original restored library')):
        yield from menu('library.open')
        yield from directory(library_tr('Choose an existing research-library data folder'), path)
        yield from o.wait(lambda: not frame.working and Path(frame.library.root) == path,
                          'ordinary keyboard opens ' + label, 40)
        check('same actual frame after opening ' + label,
              int(frame.GetHandle()) == frame_hwnd and bool(o.native.IsWindow(frame_hwnd)))
        report.setdefault('opened_libraries', []).append(dict(root=str(frame.library.root),
            route='ordinary Library/Open existing library folder', frame_hwnd=int(frame.GetHandle())))
        if path == destination:
            row, = frame.library.evidence(data['workspace'], data['topic'])
            check('opened merged library has selected note and exact citation',
                  row.note == SECOND_NOTE and row.anchor == data['anchor'])
            check('ordinary merged search reads exact original',
                  frame.library.search(data['workspace'], 'retained')[0].quote == data['anchor'].quote)
    if original_requests is not None:
        check('merge did not send any provider request', len(context.peer.requests) == original_requests)
    check('host frame and progress remain live', not frame._closing and not frame.operation_progress.closed
          and wx.GetApp().IsMainLoopRunning())
    check('native evidence covers all merge dialogs', len(report['menus']) == 4
          and len(report['directories']) == 8 and len(report['speech_assertions']) == 6)
    report.update(status='PASS', final_root=str(frame.library.root),
                  actual_native_keys=True, owned_nvda=True,
                  probe_sha256=report['helper_sha256']['native_res12_merge_journey.py'],
                  same_frame=True, host_shutdown='deferred to unchanged owning probe')
    return report
