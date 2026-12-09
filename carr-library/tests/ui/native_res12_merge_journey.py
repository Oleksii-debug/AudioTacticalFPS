"""Additive ordinary keyboard/NVDA acceptance of reviewed backup merging.

Run inside the existing owned source/NVDA host. Fixture creation uses application
APIs and is labelled separately. Every claimed review, choice, cancellation,
merge and library opening uses foreground native keyboard input. This helper
keeps the host DesktopFrame, executor, progress lifetime and NVDA shutdown intact.
"""
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
from time import monotonic
from uuid import uuid4


SOURCE_TEXT = 'Exact retained merge quotation. Незмінна цитата.'
WORKSPACE = 'Native merge sources'
SOURCE_TITLE = 'Retained merge original'
TOPIC = 'Merge review topic'
FIRST_NOTE = 'First editable note remains in checked history.'
SECOND_NOTE = 'Second editable note was explicitly selected.'
READING_TITLE = 'Saved merge reading copy'
FIRST_READING = 'First saved reading revision was explicitly selected.'
SECOND_READING = 'Second saved reading revision remains in checked history.'
CONTROL_CAPTIONS = {
    'summary': ('Merge summary', 'EDITABLETEXT'),
    'inventory': ('Conflicts and immutable blockers', 'LIST'),
    'details': ('Conflict details', 'EDITABLETEXT'),
    'choice': ('Version to retain in the merged library', 'COMBOBOX'),
    'status': ('Merge decisions', 'EDITABLETEXT'),
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def spoken_from_control(rows, expected, hwnd):
    """Require synthesized speech from the already observed owned control."""
    return any(row.get('kind') == 'synth_speech'
               and row.get('focus', {}).get('window_handle') == hwnd
               and isinstance(row.get('text'), str)
               and expected.casefold() in row['text'].casefold() for row in rows)


def native_caption_evidence(rows, controls, *, product_pid, nvda_pid):
    """Read owned names plus actual synthesized captions for every control.

    The native name event remains separate from its synthesized caption event.
    A ListItem exposes its parent in speech. The nine existing synthesized
    content assertions remain unchanged; no caption is added to observed text.
    """
    observed = {}
    for key, target in controls.items():
        for row in rows:
            if row.get('pid') != nvda_pid:
                continue
            focus = row if row.get('kind') == 'focus' else row.get('focus')
            if (not isinstance(focus, dict)
                    or focus.get('process_id') != product_pid
                    or focus.get('window_handle') != target['hwnd']
                    or not isinstance(focus.get('states'), list)
                    or 'FOCUSED' not in focus['states']):
                continue
            if (row.get('kind') in ('focus', 'synth_speech')
                    and (row['kind'] == 'focus' or row.get('synth') == 'espeak')
                    and focus.get('role') == target['role']
                    and focus.get('name') == target['caption']):
                observed[key] = dict(observation='native_focus_name', event=row)
                break
            # Native ListBox focus is its selected LISTITEM, whose name is the
            # row. NVDA announces the actual parent list caption separately.
            text = row.get('text')
            if (key == 'inventory' and target['role'] == 'LIST'
                    and row.get('kind') in ('generated_speech', 'synth_speech')
                    and row.get('synth') == 'espeak' and focus.get('role') == 'LISTITEM'
                    and isinstance(text, str)
                    and (text == target['caption']
                         or ' '.join(text.split()).startswith(target['caption'] + ' '))):
                observed[key] = dict(observation='native_parent_list_caption', event=row)
                break
        if key not in observed:
            return None
        for speech in rows:
            focus = speech.get('focus')
            text = speech.get('text')
            if (speech.get('kind') != 'synth_speech' or speech.get('synth') != 'espeak'
                    or speech.get('pid') != nvda_pid or not isinstance(focus, dict)
                    or focus.get('process_id') != product_pid
                    or focus.get('window_handle') != target['hwnd']
                    or not isinstance(focus.get('states'), list)
                    or 'FOCUSED' not in focus['states'] or not isinstance(text, str)
                    or not (text == target['caption']
                            or ' '.join(text.split()).startswith(target['caption'] + ' '))):
                continue
            if key == 'inventory' and target['role'] == 'LIST':
                if focus.get('role') != 'LISTITEM':
                    continue
            elif focus.get('role') != target['role'] or focus.get('name') != target['caption']:
                continue
            observed[key]['synth_event'] = speech
            break
        else:
            return None
    return observed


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
    from carr_library.reader.narration import NarrationStore, new_project, revise
    from carr_library.reader.reading_desk import ReadingDesk
    root.mkdir(exist_ok=False)
    app = LibraryApp(root / 'authored-source')
    workspace = app.create_workspace(WORKSPACE)
    imported = app.add_text(workspace, SOURCE_TITLE, SOURCE_TEXT)
    topic = app.create_topic(workspace, TOPIC)
    hit, = app.search(workspace, 'retained')
    evidence = app.save_hit(workspace, topic, hit.ref, hit.revision, 'Original editable note.')
    source = app.evidence(workspace, topic)[0]
    page = ReadingDesk(app, workspace, imported['edition']).page(1)
    reading = new_project(page.raw_text, title=READING_TITLE, source_location=page.location)
    NarrationStore(app.root).save(reading)
    reading_path = 'narration-projects/' + reading.id + '.json'
    base = root / 'base-backup'
    base_hash = create_backup(app, base)
    folders, checksums, reading_bytes = [], [], []
    for side, note, text in (('first', FIRST_NOTE, FIRST_READING),
                             ('second', SECOND_NOTE, SECOND_READING)):
        branch = LibraryApp(restore_backup(base, root / (side + '-library'), base_hash))
        with branch.evidence_transaction(workspace) as notes:
            notes.edit_note(topic, evidence, note)
        store = NarrationStore(branch.root)
        current, digest = store.load(reading.id)
        store.save(revise(current, text), expected_digest=digest)
        reading_bytes.append((branch.root / reading_path).read_bytes())
        branch.create_topic(workspace, side + ' independently retained topic')
        folder = root / (side + '-backup')
        folders.append(folder)
        checksums.append(create_backup(branch, folder))
    return dict(root=root, workspace=workspace, topic=topic, evidence=evidence,
                anchor=source.anchor, source_citation=hit.citation, folders=folders, checksums=checksums,
                input_identity=[tree_identity(path) for path in folders],
                source_identity=tree_identity(app.root), source_root=app.root,
                reading_id=reading.id, reading_path=reading_path, reading_bytes=reading_bytes,
                source_location=page.location)


def verify_result(data, destination):
    """Read the real published catalog and authenticated history after UI work."""
    from carr_library.application import LibraryApp
    from carr_library import backup_merge_history as history
    from carr_library.library_backup import INCOMPLETE
    from carr_library.reader.narration import NarrationStore, decode_project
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
    reading, reading_digest = NarrationStore(destination).load(data['reading_id'])
    require(reading.current_text == FIRST_READING and reading.source_location == data['source_location']
            and reading.original_text == SOURCE_TEXT
            and (destination / data['reading_path']).read_bytes() == data['reading_bytes'][0]
            and reading_digest == sha256(data['reading_bytes'][0]).hexdigest(),
            'The explicitly selected first saved component or its immutable source changed.')
    history.validate_state_tree(destination)
    archives = list((destination / history.DIRECTORY).iterdir())
    require(len(archives) == 1, 'Expected one authenticated merge history.')
    archive = archives[0]
    manifest = json.loads((archive / 'manifest.json').read_bytes())
    require(manifest['inputs'] == data['checksums'], 'History is not bound to both reviewed backups.')
    require(len(manifest['decisions']) == 2 and set(manifest['decisions'].values()) == {'first', 'second'},
            'History does not retain both opposite explicit version choices.')
    losing = [row for row in manifest['entries'] if row['kind'] == 'catalog']
    require(len(losing) == 1, 'Expected exactly one losing editable record.')
    record = json.loads((archive / 'files' / losing[0]['sha256']).read_bytes())
    require(losing[0]['source'] == 'first' and record['table'] == 'research_evidence'
            and record['record']['id'] == data['evidence'] and record['record']['note'] == FIRST_NOTE,
            'The losing note was not preserved in history.')
    components = [row for row in manifest['entries'] if row['kind'] == 'component']
    require(len(components) == 1 and components[0]['source'] == 'second'
            and components[0]['label'] == data['reading_path'],
            'The losing saved component has the wrong identity or source.')
    losing_reading = (archive / 'files' / components[0]['sha256']).read_bytes()
    retained = decode_project(losing_reading)
    require(losing_reading == data['reading_bytes'][1] and retained.current_text == SECOND_READING
            and retained.source_location == data['source_location'] and retained.original_text == SOURCE_TEXT,
            'The complete losing saved reading component was not preserved exactly.')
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
                losing_note_retained=True, selected_reading_sha256=reading_digest,
                losing_reading_sha256=components[0]['sha256'], opposite_component_choice=True,
                losing_component_retained=True, nonconflicting_topics=3,
                input_backups_unchanged=True, authored_library_unchanged=True)


def semantic_button(rows, caption, *, affirmative):
    matches = [row for row in rows if row['class_name'].casefold() == 'button'
               and row['visible'] and row['enabled'] and row.get('owned') is True
               and row['text'].replace('&', '') == caption]
    allowed = {0, 6, 5103} if affirmative else {0, 7, 5104}
    require(len(matches) == 1 and matches[0]['control_id'] in allowed,
            'The owned merge-completion choice is ambiguous or contradictory.')
    return matches[0]['hwnd']


def focused_negative_button(rows, caption, focus):
    """Observe asynchronous default focus; never move it or accept title alone."""
    ready = [row for row in rows if row['class_name'].casefold() == 'button'
             and row['visible'] and row['enabled'] and row.get('owned') is True
             and row['text'].replace('&', '') == caption]
    if not ready:
        return None
    hwnd = semantic_button(rows, caption, affirmative=False)
    return hwnd if focus == hwnd else None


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
                  menus=[], directories=[], speech_assertions=[], native_control_names=[], old_root=str(old_root),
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

    def observe_control_names(dialog):
        target = report['native_control_names'][-1]
        require(int(dialog.GetHandle()) == target['dialog_hwnd'],
                'Named controls belong to a different merge review.')

        def observed():
            require(o.native.GetForegroundWindow() == target['dialog_hwnd'],
                    'The merge review lost native foreground during name observation.')
            for control in target['controls'].values():
                hwnd = control['hwnd']
                require(o.native.IsWindow(hwnd) and o.native.IsWindowVisible(hwnd)
                        and o.native.IsWindowEnabled(hwnd)
                        and o.support.window_pid(o.native, hwnd) == os.getpid(),
                        'An observed merge control is not live, visible, enabled and owned.')
            events = o.support.read_events(o.events_path)
            result = native_caption_evidence(events[target['event_start']:], target['controls'],
                product_pid=os.getpid(), nvda_pid=o.nvda_pid)
            if result is None:
                return False
            target.update(observations=result, event_end=len(events))
            return True

        yield from o.wait(observed, 'actual owned NVDA names for all five merge controls')
        check('all five merge names came from actual owned NVDA events',
              set(target['observations']) == set(CONTROL_CAPTIONS))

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

    def select_row(dialog, position):
        require(type(position) is int and 0 <= position < len(dialog.rows),
                'The actual conflict row is absent.')
        yield from o.tab_to(dialog.inventory)
        o.press(wx.WXK_HOME)
        yield from o.wait(lambda: dialog.inventory.GetSelection() == 0, 'first actual conflict selected')
        for index in range(position):
            o.press(wx.WXK_DOWN)
            yield from o.wait(lambda index=index: dialog.inventory.GetSelection() == index + 1,
                              'next actual conflict selected')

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
        name_event_start = len(o.support.read_events(o.events_path))
        yield from text_prompt(backup_tr('New folder name'), destination.name)
        yield from o.wait(lambda: modal(tr('Review backup conflicts')), 'actual complete conflict preview', 60)
        dialog = modal(tr('Review backup conflicts'))
        controls = {key: dict(hwnd=int(getattr(dialog, key).GetHandle()),
                              caption=tr(caption), role=role)
                    for key, (caption, role) in CONTROL_CAPTIONS.items()}
        require(len({row['hwnd'] for row in controls.values()}) == 5
                and all(row['hwnd'] > 0 for row in controls.values()),
                'The five actual merge controls do not have distinct live handles.')
        report['native_control_names'].append(dict(dialog_hwnd=int(dialog.GetHandle()),
            event_start=name_event_start, controls=controls))
        check('review shows both catalog and saved-component conflicts', len(dialog.rows) == 2
              and len(dialog.conflicts) == 2
              and {row['kind'] for row in dialog.rows} == {'catalog', 'component'})
        summary = dialog.summary.GetValue()
        check('preview exposes both independently retained checksums and fresh destination',
              all(value in summary for value in [*data['checksums'], str(destination),
                  *(str(path) for path in data['folders'])]) and not dialog.summary.IsEditable())
        report.setdefault('previews', []).append(dict(summary=summary,
            summary_sha256=sha256(summary.encode()).hexdigest(), conflicts=dialog.rows))
        note_index, = [index for index, row in enumerate(dialog.rows)
                       if row['kind'] == 'catalog' and row['label'].startswith('research_evidence:')]
        reading_index, = [index for index, row in enumerate(dialog.rows)
                          if row['kind'] == 'component'
                          and row['label'] == 'narration-projects/' + data['reading_id']]
        require(note_index != reading_index, 'The two displayed conflicts do not have distinct identities.')
        yield from select_row(dialog, note_index)
        check('both note versions are visible', FIRST_NOTE in dialog.details.GetValue()
              and SECOND_NOTE in dialog.details.GetValue())
        check('review uses source and topic names', SOURCE_TITLE in dialog.inventory.GetString(note_index)
              and TOPIC in dialog.inventory.GetString(note_index))
        check('saved component uses its readable project name',
              READING_TITLE in dialog.inventory.GetString(reading_index))
        check('actual review starts unresolved', dialog.choice.GetSelection() == 0 and not dialog.decisions)
        check('native Merge disabled until choice', not dialog.merge.IsEnabled())
        check('native Cancel is the default', dialog.GetDefaultItem().GetId() == wx.ID_CANCEL)
        check('preview has no output publication', not destination.exists())
        yield from read(dialog.status, tr('Selected {done} of {total} conflicts.', done=0, total=2),
                        'merge-unresolved-' + str(len(report['menus'])))
        return dialog

    dialog = yield from review()
    yield from read(dialog.details, dialog.details.GetValue().splitlines()[0], 'merge-source-and-topic',
                    [SOURCE_TITLE, TOPIC])
    for label, note in (('merge-first-version', FIRST_NOTE), ('merge-second-version', SECOND_NOTE)):
        lines = [line for line in dialog.details.GetValue().splitlines() if note in line]
        require(len(lines) == 1, 'The native conflict reader does not have one exact editable version.')
        yield from read(dialog.details, lines[0], label, [note], seek_target=True)
    yield from observe_control_names(dialog)
    cancelled_hwnd = int(dialog.GetHandle())
    o.press(wx.WXK_ESCAPE)
    yield from o.wait(lambda: not o.native.IsWindow(cancelled_hwnd) and not frame.working,
                      'actual Cancel closes merge preview')
    check('Cancel publishes nothing', not destination.exists())
    check('Cancel keeps current library', Path(frame.library.root) == old_root)
    check('Cancel leaves both backups byte-identical',
          [tree_identity(path) for path in data['folders']] == data['input_identity'])

    dialog = yield from review()
    decisions = {}
    for kind, selection, choice in (('catalog', 2, 'second'), ('component', 1, 'first')):
        index, = [position for position, row in enumerate(dialog.rows) if row['kind'] == kind]
        yield from select_row(dialog, index)
        row = dialog.rows[index]
        if kind == 'component':
            details = dialog.details.GetValue()
            check('both saved-component identities are visible',
                  all(row[side + '_sha256'] in details for side in ('first', 'second')))
            yield from read(dialog.details, details.splitlines()[0], 'merge-saved-component', [READING_TITLE])
        yield from o.tab_to(dialog.choice)
        o.press(wx.WXK_HOME)
        yield from o.wait(lambda: dialog.choice.GetSelection() == 0, 'explicitly unresolved current conflict')
        for selected in range(1, selection + 1):
            o.press(wx.WXK_DOWN)
            yield from o.wait(lambda selected=selected: dialog.choice.GetSelection() == selected,
                              'actual per-conflict keyboard version choice')
        decisions[row['id']] = choice
        yield from o.wait(lambda: dialog.decisions == decisions, 'actual choice binds exact conflict identity')
        check('native Merge requires all explicit choices', dialog.merge.IsEnabled() == (len(decisions) == 2))
        yield from read(dialog.status, tr('Selected {done} of {total} conflicts.',
                        done=len(decisions), total=2), 'merge-explicit-' + kind + '-choice')
    report['explicit_decisions'] = dict(decisions)
    yield from observe_control_names(dialog)
    yield from o.tab_to(dialog.merge)
    o.mark('merge-open-default')
    o.press(wx.WXK_RETURN)
    complete_title = tr('Merge complete')
    yield from o.wait(lambda: native.title(complete_title), 'native verified merge completion', 60)
    completion_hwnd = native.title(complete_title)
    def default_open_later():
        if native.title(complete_title) != completion_hwnd:
            return False
        rows = [dict(row, owned=o.support.window_pid(o.native, row['hwnd']) == os.getpid())
                for row in native.children(completion_hwnd)]
        require(len(rows) <= 128, 'The owned merge-completion control inventory is unbounded.')
        focused = native.focus()
        button = focused_negative_button(rows, tr('Open later'), focused)
        if button is None:
            return False
        report['open_confirmation'] = dict(dialog_hwnd=completion_hwnd, focused_hwnd=focused,
            controls=rows, focus_moved_by_probe=False)
        return True
    yield from o.wait(default_open_later, 'exact owned default Open later button has actual native focus')
    # Keep the untouched native default observation. Its short button utterance
    # can be queued behind the full path/hash disclosure; an ordinary NVDA
    # report-current-focus gesture requests it without moving keyboard focus.
    speech_deadline = monotonic() + 20
    default_hwnd = report['open_confirmation']['focused_hwnd']
    def owned_default():
        require(monotonic() < speech_deadline,
                'Actual NVDA merge completion exceeded its existing twenty-second bound.')
        require(default_open_later()
                and report['open_confirmation']['focused_hwnd'] == default_hwnd,
                'The observed owned default Open later focus changed.')
    yield from o.wait(lambda: spoken_from_control(o.speech_rows('merge-open-default'),
                        complete_title, completion_hwnd),
                      'actual NVDA merge completion title', speech_deadline - monotonic())
    yield from recovery.native_chord(o.simulator, (wx.WXK_INSERT, wx.WXK_TAB),
                                    owned_default, o.actions, o.wait)
    owned_default()
    yield from o.wait(lambda: o.spoken('merge-open-default', [complete_title, tr('Open later')])
                      and spoken_from_control(o.speech_rows('merge-open-default'),
                                              tr('Open later'), default_hwnd),
                      'actual NVDA merge completion and default Open later', speech_deadline - monotonic())
    owned_default()
    report['open_focus_report'] = dict(dialog_hwnd=completion_hwnd, focused_hwnd=default_hwnd,
        input='owned native Insert+Tab with separately pumped key edges', focus_moved_by_probe=False,
        elapsed_seconds=20 - (speech_deadline - monotonic()), budget_seconds=20)
    spoken_default = dict(name='merge-open-default', required_text=tr('Open later'),
                         required_parts=[complete_title, tr('Open later')],
                         events=o.speech_rows('merge-open-default'))
    report['speech_assertions'].append(spoken_default)
    context.report.setdefault('speech_assertions', []).append(spoken_default)
    check('native open-after-merge defaults to No', default_open_later())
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
    check('authenticated history records the exact native per-conflict decisions',
          report['result']['decisions'] == report['explicit_decisions'])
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
          and len(report['directories']) == 8 and len(report['speech_assertions']) == 9)
    report.update(status='PASS', final_root=str(frame.library.root),
                  actual_native_keys=True, owned_nvda=True,
                  probe_sha256=report['helper_sha256']['native_res12_merge_journey.py'],
                  same_frame=True, host_shutdown='deferred to unchanged owning probe')
    return report
