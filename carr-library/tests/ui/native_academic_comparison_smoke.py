"""Real wx academic workflow probe using only disposable synthetic research.

Windows CI runs this script with ``python -I ... --require-windows`` against the
installed package, or with explicit ``--source`` against this exact checkout.
``--ui-language en|uk`` selects the actual desktop language. A local wx/Xvfb run
is reported as Linux, never Windows or NVDA acceptance. No model, network lookup
or user corpus is used.
The RIS review dialog is native; the operating-system file picker is not tested.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import platform
import sys
from tempfile import TemporaryDirectory
from time import monotonic
import traceback

# These expectations are independent of the production translation dictionaries.
# Source quotations, metadata, research notes and user-created names remain literal.
EXPECTED_UK = {
    'Academic library...': 'Академічна бібліотека...',
    'DOI lookup and open-access sources...': 'Пошук за DOI й джерела у відкритому доступі...',
    'Add selected book to academic library': 'Додати вибрану книжку до академічної бібліотеки',
    'Compare sources in active topic': 'Порівняти джерела активної теми',
    'Export research outline with subtopics': 'Експортувати план дослідження з підтемами',
    'Import bibliographic metadata from RIS': 'Імпортувати бібліографічні дані з RIS',
    'Check catalog quality': 'Перевірити якість каталогу',
    'Open selected scope': 'Відкрити вибрану бібліотеку або тему',
    'Export research outline': 'Експортувати план дослідження',
    'Include subtopics in research outline': 'Включити підтеми до плану дослідження',
    'Exact tag for outline; blank includes all tags': 'Точна мітка для плану; порожнє поле включає всі мітки',
    'Research outline export format': 'Формат експорту плану дослідження',
    'Plain text (.txt)': 'Звичайний текст (.txt)',
    '&Export': 'Експортувати (&E)',
    '&Cancel': 'Скасувати (&C)',
    'Outline export cancelled. No file was written.': 'Експорт плану скасовано. Файл не записано.',
    'Compare sources in this topic': 'Порівняти джерела в цій темі',
    'Include subtopics in source comparison': 'Включити підтеми до порівняння джерел',
    'Filter source comparison by theme or tag': 'Фільтрувати порівняння джерел за темою або міткою',
    'Source comparison summary': 'Підсумок порівняння джерел',
    'Sources and versions in the literature review': 'Джерела й версії в огляді літератури',
    'Saved evidence in the selected comparison source': 'Збережені докази у вибраному джерелі порівняння',
    'Exact source quotations, citations and separate research note':
        'Точні цитати з джерел, посилання й окрема дослідницька нотатка',
    'Research note, separate from the source:': 'Дослідницька нотатка, окремо від джерела:',
    'All themes': 'Усі теми',
    '&Open selected evidence and notes': 'Відкрити вибраний доказ і нотатки (&O)',
    'Search saved research': 'Пошук збережених досліджень',
    'Search words': 'Слова для пошуку',
    'Search in': 'Шукати в',
    'Exact tag (optional)': 'Точна мітка (необов’язково)',
    'Quotations and notes': 'Цитати й примітки',
    'Quotations only': 'Лише цитати',
    'Notes only': 'Лише примітки',
    'Saved research results: topic, source, match field and archived state':
        'Результати пошуку досліджень: тема, джерело, поле збігу й стан архівування',
    'Exact source quotation (read only)': 'Дослівна цитата з джерела (лише читання)',
    'Source citation (read only)': 'Посилання на джерело (лише читання)',
    'Saved research note (read only)': 'Збережена дослідницька примітка (лише читання)',
    'Saved research search status': 'Стан пошуку збережених досліджень',
    '&Search saved research': 'Шукати збережені дослідження (&S)',
    'Search options changed. Choose Search saved research.':
        'Умови пошуку змінено. Натисніть «Шукати збережені дослідження».',
    'Open topic and evidence': 'Відкрити тему й джерельний запис',
    'Catalog quality': 'Якість каталогу',
    'Catalog quality summary and limitations': 'Підсумок перевірки каталогу та обмеження',
    'Collection to check': 'Колекція для перевірки',
    'Catalog issue filter': 'Фільтр проблем каталогу',
    'Editions requiring catalog review': 'Видання, які потребують перевірки каталогу',
    'Selected edition issues and related edition identities':
        'Проблеми вибраного видання та ідентифікатори пов’язаних видань',
    'Catalog quality status': 'Стан перевірки каталогу',
    'Edit metadata for the selected edition': 'Редагувати метадані вибраного видання',
    'Possible duplicate metadata': 'Можливі дублікати метаданих',
    'Missing title': 'Немає назви',
    'Edit book metadata': 'Редагувати метадані книжки',
    'Review RIS bibliography metadata': 'Перегляд бібліографічних метаданих RIS',
    'Target imported edition in this library': 'Цільове імпортоване видання в цій бібліотеці',
    'Unverified RIS record': 'Неперевірений запис RIS',
    'Current edition metadata and unverified RIS identifiers':
        'Поточні метадані видання та неперевірені ідентифікатори RIS',
    'RIS review status': 'Стан перегляду RIS',
    '&Apply selected fields': 'Застосувати вибрані поля (&A)',
    'Select at least one supported RIS field to apply.':
        'Виберіть принаймні одне підтримуване поле RIS для застосування.',
}


def main():
    # Isolated Python ignores PYTHONIOENCODING; native Ukrainian names must still
    # survive a redirected Windows console whose default encoding is cp1252.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--require-windows', action='store_true')
    parser.add_argument('--source', action='store_true',
                        help='Exercise this exact source checkout without application installation.')
    parser.add_argument('--ui-language', choices=('en', 'uk'), default='en')
    args = parser.parse_args()
    if args.require_windows and sys.platform != 'win32':
        raise RuntimeError('This workflow requires actual native Windows execution.')
    source_root = Path(__file__).resolve().parents[2] if args.source else None
    if source_root is not None:
        if not (source_root / 'src' / 'carr_library' / '__init__.py').is_file():
            raise RuntimeError('The explicit native source probe checkout is unavailable.')
        sys.path[:0] = [str(source_root / 'src'), str(source_root)]

    from carr_library.native_runtime import activate_bundled_runtime
    native_runtime_handle = activate_bundled_runtime()
    try:
        return _run_probe(args, source_root)
    finally:
        if native_runtime_handle is not None:
            native_runtime_handle.close()


def _run_probe(args, source_root):
    import wx
    from carr_library.application import LibraryApp
    from carr_library.catalog.ris_apply import apply_ris_metadata, read_ris_file
    from carr_library.citations.anchors import format_citation
    from carr_library.ui import (academic_tools, bibliography_import, catalog_quality,
                                 literature_matrix, notebook_search)
    from carr_library.ui.desktop_app import DesktopFrame

    failures, checks, timers = [], [], []
    state = {}

    def caption(english):
        return EXPECTED_UK[english] if args.ui_language == 'uk' else english

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            fail(traceback.format_exc())
            return False

    gui = ProbeApp(False)

    def check(name, condition):
        if not condition:
            raise AssertionError(name)
        checks.append(name)
        print('PASS: ' + name, flush=True)

    modules = (academic_tools, bibliography_import, catalog_quality, literature_matrix,
               notebook_search, sys.modules[LibraryApp.__module__],
               sys.modules[DesktopFrame.__module__], sys.modules[apply_ris_metadata.__module__],
               sys.modules[format_citation.__module__])
    if source_root is not None:
        check('all exercised UI and services originate in this exact source checkout', all(
            Path(module.__file__).resolve() ==
            (source_root / 'src' / Path(*module.__name__.split('.')).with_suffix('.py')).resolve()
            for module in modules))
    else:
        check('all exercised UI and services originate in the installed package', all(
            'site-packages' in tuple(part.casefold() for part in Path(module.__file__).resolve().parts)
            for module in modules))
    if args.require_windows:
        check('wx uses actual native Windows controls', wx.Platform == '__WXMSW__')

    def named_controls(pairs):
        for control, english in pairs:
            check('native control name in ' + args.ui_language + ': ' + english,
                  control.GetName() == caption(english))

    def fail(message):
        failures.append(message)
        for window in wx.GetTopLevelWindows():
            if isinstance(window, wx.Dialog) and window.IsModal():
                window.EndModal(wx.ID_CANCEL)
        gui.ExitMainLoop()

    def guarded(callback):
        if failures:
            return
        try:
            callback()
        except BaseException:
            fail(traceback.format_exc())

    def later(callback, milliseconds=25):
        timers.append(wx.CallLater(milliseconds, lambda: guarded(callback)))

    def wait_for(predicate, action, description, *, seconds=12):
        deadline = monotonic() + seconds

        def poll():
            value = predicate()
            if value:
                action(value)
            elif monotonic() >= deadline:
                raise TimeoutError('Native academic probe timed out waiting for ' + description)
            else:
                later(poll)
        later(poll)

    def event(control, kind, *, value=None, required=True):
        native = wx.CommandEvent(kind.typeId, control.GetId())
        native.SetEventObject(control)
        if value is not None:
            native.SetInt(value)
        handled = control.GetEventHandler().ProcessEvent(native)
        if required and not handled:
            raise AssertionError('Native event was not handled: ' + control.GetName())

    def choose(control, index, kind=wx.EVT_CHOICE, *, required=True):
        control.SetSelection(index)
        event(control, kind, value=index, required=required)

    def tick(control, value):
        control.SetValue(value)
        # Native checkbox state is read by Apply; it has no additional handler.
        event(control, wx.EVT_CHECKBOX, value=int(value), required=False)

    def click(button):
        check('native button enabled: ' + button.GetLabel().replace('&', ''), button.IsEnabled())
        event(button, wx.EVT_BUTTON)

    def dialog_named(title):
        return next((window for window in wx.GetTopLevelWindows()
                     if isinstance(window, wx.Dialog) and window.IsShown()
                     and window.GetTitle() == title), None)

    def await_dialog(title, action):
        wait_for(lambda: dialog_named(title), action, title)

    with TemporaryDirectory(prefix='carr-native-academic-') as temporary:
        root = Path(temporary)
        library = LibraryApp(root / 'private library')
        workspace = library.create_workspace('Synthetic academic research')
        with library.topic_transaction(workspace) as tree:
            tree.create('root', 'Research review')
            tree.create('child', 'Archive section', parent='root')
        sources = (
                ('edition-first', 'Railway archive alpha. Український точний текст.', 'First', 'I'),
                ('edition-revised', 'Railway archive beta. Slovenský presný text.', 'Revised', 'II'))
        for identity, raw, edition, volume in sources:
            result = library.add_text(workspace, 'Repeated title', raw, authors=('Олена',),
                language='uk', edition=edition, volume=volume, edition_id=identity,
                work_id='work-' + identity)
            check('actual TXT import completed: ' + identity, result['state'] == 'complete')
        with library.catalog_transaction(workspace) as catalog:
            catalog.create_collection('filed', 'Filed sources')
            catalog.assign('filed', 'edition-first')
        hits = {identity: next(hit for hit in library.search(workspace, raw)
                               if hit.edition_id == identity)
                for identity, raw, _, _ in sources}
        first, revised = hits['edition-first'], hits['edition-revised']
        evidence_id = library.save_hit(workspace, 'root', first.ref, first.revision, 'Saved root note')
        child_id = library.save_hit(workspace, 'child', revised.ref, revised.revision, 'Saved child note')
        library.set_evidence_tags(workspace, 'root', evidence_id, ('Method',))
        library.set_evidence_tags(workspace, 'child', child_id, ('Archive',))
        initial_saved = library.evidence(workspace, 'root')[0]
        original_assets = {path.name: sha256(path.read_bytes()).hexdigest()
                           for path in library.assets_dir.iterdir()}
        frame = DesktopFrame(library, ui_language=args.ui_language)
        frame.SetSize((1180, 1000))
        gui.SetTopWindow(frame)
        frame.Show()
        frame.Raise()

        def ready():
            return not frame.working and not frame.busy

        def canonical_menu(section):
            matches = [(menu, items) for menu, original, items in frame._canonical_menu_labels
                       if original.replace('&', '') == section]
            check('one actual native menu retains canonical identity: ' + section, len(matches) == 1)
            return matches[0]

        def invoke_menu(section, label):
            check('native menu is available for ' + label, ready())
            _, items = canonical_menu(section)
            item = next((item for item, _, original in items
                         if original.replace('&', '') == label), None)
            check('native menu item exists: ' + label, item is not None)
            expected = ('Шукати у збережених дослідженнях'
                        if args.ui_language == 'uk' and label == 'Search saved research'
                        else caption(label))
            check('native menu caption in ' + args.ui_language + ': ' + label,
                  item.GetItemLabelText() == expected)
            command = wx.CommandEvent(wx.EVT_MENU.typeId, item.GetId())
            command.SetEventObject(frame)
            check('native menu event handled: ' + label, frame.GetEventHandler().ProcessEvent(command))

        def invoke_academic(label):
            invoke_menu('Academic', label)

        def evidence_ready():
            return (ready() and frame.evidence is not None and frame.evidence.displayed is not None
                    and frame.evidence.displayed.evidence_id == evidence_id)

        def begin():
            menus = [frame.menu_bar.GetMenu(i) for i in range(frame.menu_bar.GetMenuCount())]
            shortcuts = [item.GetItemLabel().partition('\t')[2].casefold()
                         for menu in menus for item in menu.GetMenuItems()
                         if '\t' in item.GetItemLabel()]
            check('main window shortcuts have no conflicting actions',
                  len(shortcuts) == len(set(shortcuts)))
            labels = [frame.menu_bar.GetMenuLabel(i) for i in range(frame.menu_bar.GetMenuCount())]
            mnemonics = [label.split('&', 1)[1][0].casefold() for label in labels if '&' in label]
            check('main menu access keys are distinct', len(mnemonics) == len(set(mnemonics)))
            menu, _ = canonical_menu('Academic')
            academic_labels = [item.GetItemLabelText() for item in menu.GetMenuItems()]
            check('Academic menu contains all four integrated actions',
                  sorted(academic_labels) == sorted(caption(label) for label in (
                      'Academic library...',
                      'DOI lookup and open-access sources...',
                      'Add selected book to academic library',
                      'Compare sources in active topic',
                      'Export research outline with subtopics',
                      'Import bibliographic metadata from RIS',
                      'Check catalog quality',
                  )))
            frame.choice.SetSelection(frame.scopes.index((workspace, 'root')))
            button = next(button for button, original in frame._shell_buttons
                          if original == 'Open selected scope')
            check('native scope button uses the selected interface language',
                  button.GetLabel() == caption('Open selected scope'))
            click(button)
            wait_for(evidence_ready, lambda _: begin_outline_cancel(), 'initial saved evidence')

        def begin_outline_cancel():
            state['outline_exports'] = {str(path.relative_to(root))
                for suffix in ('*.txt', '*.md') for path in root.rglob(suffix)}
            await_dialog(caption('Export research outline'), drive_outline_cancel)
            invoke_academic('Export research outline with subtopics')

        def drive_outline_cancel(dialog):
            controls = tuple(dialog.GetChildren())
            def named(english):
                return next(control for control in controls if control.GetName() == caption(english))
            descendants = named('Include subtopics in research outline')
            tag = named('Exact tag for outline; blank includes all tags')
            kind = named('Research outline export format')
            check('outline options use actual named native controls in ' + args.ui_language,
                  isinstance(descendants, wx.CheckBox) and isinstance(tag, wx.TextCtrl)
                  and isinstance(kind, wx.Choice))
            check('outline format choices use the selected interface language',
                  kind.GetStrings() == ['Markdown (.md)', caption('Plain text (.txt)')])
            tag.SetValue('Archive — Метод {source}')
            check('outline tag input remains verbatim', tag.GetValue() == 'Archive — Метод {source}')
            cancel = next(control for control in controls if isinstance(control, wx.Button)
                          and control.GetId() == wx.ID_CANCEL)
            export = next(control for control in controls if isinstance(control, wx.Button)
                          and control.GetId() == wx.ID_OK)
            check('outline action labels use the selected interface language',
                  cancel.GetLabel() == caption('&Cancel') and export.GetLabel() == caption('&Export'))
            click(cancel)
            wait_for(lambda: ready() and dialog_named(caption('Export research outline')) is None,
                     outline_cancelled, 'cancelled outline options')

        def outline_cancelled(_):
            check('outline cancellation reports the actual localized result',
                  frame.status.GetValue() == caption('Outline export cancelled. No file was written.'))
            check('outline cancellation does not publish an export or change saved research',
                  state['outline_exports'] == {str(path.relative_to(root))
                    for suffix in ('*.txt', '*.md') for path in root.rglob(suffix)}
                  and library.evidence(workspace, 'root')[0] == initial_saved)
            compare()

        def compare(*, draft=False):
            await_dialog(caption('Compare sources in this topic'),
                         lambda dialog: drive_matrix(dialog, draft=draft))
            invoke_academic('Compare sources in active topic')

        def drive_matrix(dialog, *, draft):
            check('comparison uses actual native source and evidence lists',
                  isinstance(dialog.sources, wx.ListBox) and isinstance(dialog.evidence, wx.ListBox))
            check('comparison names its keyboard controls', all(control.GetName() for control in
                (dialog.sources, dialog.evidence, dialog.tags, dialog.descendants, dialog.details)))
            named_controls(((dialog.sources, 'Sources and versions in the literature review'),
                (dialog.evidence, 'Saved evidence in the selected comparison source'),
                (dialog.tags, 'Filter source comparison by theme or tag'),
                (dialog.descendants, 'Include subtopics in source comparison'),
                (dialog.summary, 'Source comparison summary'),
                (dialog.details, 'Exact source quotations, citations and separate research note')))
            check('comparison labels use the selected interface language',
                  dialog.tags.GetString(0) == caption('All themes')
                  and dialog.open_button.GetLabel() == caption('&Open selected evidence and notes'))
            if not draft:
                check('root and descendant source versions both appear', len(dialog.source_rows) == 2)
                choose(dialog.tags, dialog.tag_names.index('Archive'))
                check('native tag filter selects only descendant evidence', len(dialog.source_rows) == 1
                      and dialog.evidence_rows[0].topic_id == 'child')
                tick(dialog.descendants, False)
                check('native descendant checkbox removes out-of-scope evidence',
                      not dialog.source_rows and not dialog.open_button.IsEnabled())
                choose(dialog.tags, 0)
                check('root-only native filter keeps root evidence', len(dialog.source_rows) == 1
                      and dialog.evidence_rows[0].topic_id == 'root')
                tick(dialog.descendants, True)
                check('native descendant checkbox restores both versions', len(dialog.source_rows) == 2)
            index = next(index for index, (source, _) in enumerate(dialog.source_rows)
                         if source.edition_id == 'edition-first')
            choose(dialog.sources, index, wx.EVT_LISTBOX)
            chosen = next(index for index, item in enumerate(dialog.evidence_rows)
                          if item.evidence_id == evidence_id and item.topic_id == 'root')
            choose(dialog.evidence, chosen, wx.EVT_LISTBOX)
            check('comparison separates exact quotation from research note',
                  initial_saved.anchor.quote in dialog.details.GetValue()
                  and caption('Research note, separate from the source:') in dialog.details.GetValue()
                  and format_citation(initial_saved.anchor) in dialog.details.GetValue()
                  and 'Saved root note' in dialog.details.GetValue())
            click(dialog.open_button)
            if draft:
                wait_for(lambda: ready() and wx.Window.FindFocus() is frame.evidence.note,
                         check_draft, 'retained draft focus')
            else:
                wait_for(lambda: evidence_ready() and wx.Window.FindFocus() is frame.evidence.items,
                         opened_evidence, 'selected native evidence focus')

        def opened_evidence(_):
            panel = frame.evidence
            check('comparison selects the existing native evidence notebook page',
                  frame.book.GetPage(frame.book.GetSelection()) is panel)
            check('comparison opens the exact evidence identity and source quotation',
                  panel.displayed.evidence_id == evidence_id and panel.quote.GetValue() == initial_saved.anchor.quote)
            check('actual keyboard focus reaches the saved evidence list', wx.Window.FindFocus() is panel.items)
            state['draft'] = 'Unsaved independent note — зберегти дослівно.'
            panel.note.SetValue(state['draft'])
            compare(draft=True)

        def check_draft(_):
            panel = frame.evidence
            check('comparison drill-down preserves an unsaved note', panel.note.GetValue() == state['draft'])
            check('draft preservation returns actual keyboard focus to note', wx.Window.FindFocus() is panel.note)
            check('opening comparison did not publish the draft',
                  library.evidence(workspace, 'root')[0].note == 'Saved root note')
            click(panel.save_button)
            wait_for(lambda: ready() and panel.displayed.note == state['draft'],
                     lambda _: begin_notebook_search(), 'saving the retained synthetic draft')

        def begin_notebook_search():
            await_dialog(caption('Search saved research'), drive_notebook_search)
            invoke_menu('Research', 'Search saved research')

        def drive_notebook_search(dialog):
            check('saved research search uses the actual native dialog',
                  isinstance(dialog, notebook_search.NotebookSearchDialog)
                  and dialog.GetName() == caption('Search saved research'))
            named_controls(((dialog.query, 'Search words'), (dialog.field, 'Search in'),
                (dialog.tag, 'Exact tag (optional)'),
                (dialog.items, 'Saved research results: topic, source, match field and archived state'),
                (dialog.quote, 'Exact source quotation (read only)'),
                (dialog.citation, 'Source citation (read only)'),
                (dialog.note, 'Saved research note (read only)'),
                (dialog.status, 'Saved research search status'), (dialog.open, 'Open topic and evidence')))
            check('notebook field choices and action labels use the selected language',
                  dialog.field.GetStrings() == [caption(label) for label in
                    ('Quotations and notes', 'Quotations only', 'Notes only')]
                  and dialog.search.GetLabel() == caption('&Search saved research')
                  and dialog.open.GetLabel() == caption('Open topic and evidence'))
            # on_options deliberately calls event.Skip() after invalidating its
            # results. Verify its observable result rather than consumption.
            choose(dialog.field, 2, required=False)
            check('native notebook choice invalidates results and reports changed options',
                  dialog.field.GetStringSelection() == caption('Notes only')
                  and dialog.status.GetValue()
                      == caption('Search options changed. Choose Search saved research.')
                  and not dialog.hits and not dialog.open.IsEnabled())
            dialog.query.SetValue('зберегти')
            dialog.tag.SetValue('Method')
            click(dialog.search)
            wait_for(lambda: not dialog._busy and len(dialog.hits) == 1,
                     lambda _: notebook_results(dialog), 'actual saved-note search result')

        def notebook_results(dialog):
            hit, = dialog.hits
            check('notebook search resolves the exact saved evidence and match field',
                  hit.evidence.topic_id == 'root' and hit.evidence.evidence_id == evidence_id
                  and hit.matched_fields == ('note',) and not hit.archived)
            check('notebook preview preserves exact multilingual quotation, citation and saved note',
                  dialog.quote.GetValue() == initial_saved.anchor.quote
                  and dialog.citation.GetValue() == format_citation(initial_saved.anchor)
                  and dialog.note.GetValue() == state['draft'])
            prefix, match, active = (('1. Тема: ', 'Збіг у примітці', 'Активна тема')
                if args.ui_language == 'uk' else ('1. Topic: ', 'Matched note', 'Active topic'))
            label = dialog.items.GetString(0)
            check('notebook result labels localize while source and topic values remain literal',
                  label.startswith(prefix) and 'Research review' in label
                  and 'Repeated title' in label and match in label and active in label)
            click(dialog.open)
            wait_for(lambda: evidence_ready() and wx.Window.FindFocus() is frame.evidence.note,
                     notebook_reopened, 'notebook result reopening exact evidence and note focus')

        def notebook_reopened(_):
            check('native notebook route opens the exact saved evidence without changing content',
                  frame.active == (workspace, 'root')
                  and frame.evidence.displayed.evidence_id == evidence_id
                  and frame.evidence.quote.GetValue() == initial_saved.anchor.quote
                  and frame.evidence.citation.GetValue() == format_citation(initial_saved.anchor)
                  and frame.evidence.note.GetValue() == state['draft'])
            begin_quality()

        def begin_quality():
            state['saved_before_metadata'] = library.evidence(workspace, 'root')
            state['child_before_metadata'] = library.evidence(workspace, 'child')
            await_dialog(caption('Catalog quality'), drive_quality)
            invoke_academic('Check catalog quality')

        def drive_quality(dialog):
            named_controls(((dialog.summary, 'Catalog quality summary and limitations'),
                (dialog.collection, 'Collection to check'), (dialog.filter, 'Catalog issue filter'),
                (dialog.results, 'Editions requiring catalog review'),
                (dialog.details, 'Selected edition issues and related edition identities'),
                (dialog.status, 'Catalog quality status'),
                (dialog.edit, 'Edit metadata for the selected edition')))
            check('catalog quality displays scoped summary on a native text control',
                  isinstance(dialog.summary, wx.TextCtrl)
                  and ('Видань джерел: 2' if args.ui_language == 'uk' else '2 source editions')
                      in dialog.summary.GetValue())
            check('catalog issue choices use the selected interface language',
                  dialog.filter.GetString(dialog.category_ids.index('possible_duplicate'))
                      == caption('Possible duplicate metadata')
                  and dialog.filter.GetString(dialog.category_ids.index('missing_title'))
                      == caption('Missing title'))
            choose(dialog.filter, dialog.category_ids.index('possible_duplicate'))
            check('tentative metadata filter retains both different editions', len(dialog.visible) == 2)
            index = next(index for index, (row, _) in enumerate(dialog.visible)
                         if row.edition_id == 'edition-revised')
            choose(dialog.results, index, wx.EVT_LISTBOX)
            text = dialog.details.GetValue()
            check('repeated titles remain distinguishable by edition IDs and labels',
                  all(value in text for value in ('edition-first', 'edition-revised', 'First', 'Revised',
                    'попередня підказка' if args.ui_language == 'uk' else 'tentative')))
            check('catalog quality retains verbatim source metadata',
                  'Repeated title' in text and 'Олена' in text)
            choose(dialog.filter, dialog.category_ids.index('missing_title'))
            check('empty native quality filter disables metadata editing', not dialog.visible and not dialog.edit.IsEnabled())
            choose(dialog.filter, dialog.category_ids.index('possible_duplicate'))
            index = next(index for index, (row, _) in enumerate(dialog.visible)
                         if row.edition_id == 'edition-revised')
            choose(dialog.results, index, wx.EVT_LISTBOX)
            await_dialog(caption('Edit book metadata'), drive_metadata)
            click(dialog.edit)

        def drive_metadata(dialog):
            check('quality action opens the existing metadata editor for the exact edition',
                  dialog.fields['edition'].GetValue() == 'Revised' and dialog.fields['volume'].GetValue() == 'II')
            dialog.fields['language'].SetValue('sk')
            click(dialog.save_button)
            wait_for(lambda: ready() and dialog_named(caption('Edit book metadata')) is None,
                     metadata_saved, 'native metadata save')

        def metadata_saved(_):
            first = library.edition_metadata(workspace, 'edition-first')
            revised = library.edition_metadata(workspace, 'edition-revised')
            check('quality metadata callback updates only the chosen edition language',
                  first.language == 'uk' and revised.language == 'sk')
            check('quality metadata update preserves historical saved research',
                  library.evidence(workspace, 'root') == state['saved_before_metadata'] and
                  library.evidence(workspace, 'child') == state['child_before_metadata'])
            begin_ris()

        def begin_ris():
            path = root / 'synthetic bibliography.ris'
            path.write_text('TY  - BOOK\nTI  - First unverified record\nAU  - First author\nLA  - en\nER  -\n'
                'TY  - BOOK\nTI  - Reviewed RIS title\nAU  - Žan Novak\nAU  - Олена Коваль\n'
                'LA  - en\nDO  - 10.1234/unverified\nL1  - not-a-real-attachment.pdf\n'
                'N1  - Unsupported RIS note\nER  -\n', encoding='utf-8')
            records = read_ris_file(path)
            editions = library.browse(workspace)
            dialog = bibliography_import.BibliographyReviewDialog(frame, library, workspace,
                records, editions, edition_id='edition-first')
            later(lambda: drive_ris(dialog))
            try:
                result = dialog.ShowModal()
                reviewed = dialog.result
            finally:
                dialog.Destroy()
            if failures:
                return
            check('native RIS confirmation returned a reviewed selection', result == wx.ID_OK and reviewed is not None)
            review, selected = reviewed
            check('RIS native selection carries exact edition and only checked fields',
                  review.metadata.edition_id == 'edition-revised' and set(selected) == {'title', 'authors'})
            frame.run_job('Applying synthetic reviewed RIS metadata',
                lambda: apply_ris_metadata(library, workspace, review, selected,
                                           cancelled=frame.cancel_event.is_set), ris_saved)

        def drive_ris(dialog):
            check('RIS dialog title uses the selected interface language',
                  dialog.GetTitle() == caption('Review RIS bibliography metadata'))
            named_controls(((dialog.target, 'Target imported edition in this library'),
                (dialog.record, 'Unverified RIS record'),
                (dialog.details, 'Current edition metadata and unverified RIS identifiers'),
                (dialog.status, 'RIS review status')))
            field_names = (dict(title='назва', authors='автори в порядку RIS', language='мова',
                                edition='видання', volume='том') if args.ui_language == 'uk'
                           else dict(title='title', authors='authors, in ris order', language='language',
                                     edition='edition', volume='volume'))
            for key, field in field_names.items():
                expected = (f'Застосувати поле «{field}» з RIS' if args.ui_language == 'uk'
                            else f'Apply RIS {field}')
                check('native RIS field name in ' + args.ui_language + ': ' + key,
                      dialog.checks[key].GetName() == expected)
            check('RIS review uses actual native confirmation checkboxes',
                  all(isinstance(control, wx.CheckBox) for control in dialog.checks.values()))
            check('all RIS import checkboxes start unchecked', not any(c.GetValue() for c in dialog.checks.values()))
            button = next(child for child in dialog.GetChildren()
                          if isinstance(child, wx.Button) and child.GetId() == wx.ID_OK)
            check('RIS apply label uses the selected interface language',
                  button.GetLabel() == caption('&Apply selected fields'))
            click(button)
            check('unchecked RIS apply stays open and reports explicit selection requirement',
                  dialog.IsModal() and dialog.result is None
                  and dialog.status.GetValue() == caption('Select at least one supported RIS field to apply.'))
            tick(dialog.checks['title'], True)
            target = next(i for i, row in enumerate(dialog.editions) if row.edition_id == 'edition-revised')
            choose(dialog.target, target)
            check('changing native RIS target resets every confirmation', not any(c.GetValue() for c in dialog.checks.values()))
            tick(dialog.checks['authors'], True)
            choose(dialog.record, 1)
            check('changing native RIS record resets every confirmation', not any(c.GetValue() for c in dialog.checks.values()))
            check('missing RIS edition and volume cannot overwrite metadata',
                  not dialog.checks['edition'].IsEnabled() and not dialog.checks['volume'].IsEnabled())
            check('RIS native review labels identifiers and unsupported attachments unverified',
                  ('неперевірені' if args.ui_language == 'uk' else 'unverified')
                      in dialog.details.GetValue().lower()
                  and ('Файли не додаються й не завантажуються.' if args.ui_language == 'uk'
                       else 'No file is attached or downloaded') in dialog.details.GetValue())
            check('RIS preview preserves title, ordered author values and unverified DOI verbatim',
                  dialog.fields['title'].GetStringSelection() == 'Reviewed RIS title'
                  and dialog.fields['authors'].GetValue() == 'Žan Novak\nОлена Коваль'
                  and '10.1234/unverified' in dialog.details.GetValue())
            tick(dialog.checks['title'], True)
            tick(dialog.checks['authors'], True)
            click(button)

        def ris_saved(_):
            first = library.edition_metadata(workspace, 'edition-first')
            revised = library.edition_metadata(workspace, 'edition-revised')
            check('confirmed RIS title and ordered authors are published to the chosen work',
                  revised.title == 'Reviewed RIS title' and revised.authors == ('Žan Novak', 'Олена Коваль'))
            check('unchecked RIS fields and the other edition remain unchanged',
                  (revised.language, revised.edition, revised.volume) == ('sk', 'Revised', 'II')
                  and first.title == 'Repeated title' and first.authors == ('Олена',))
            check('RIS metadata preserves exact historical quotations, citations and notes',
                  library.evidence(workspace, 'root') == state['saved_before_metadata'] and
                  library.evidence(workspace, 'child') == state['child_before_metadata'])
            check('academic workflows preserve every retained original byte', original_assets ==
                  {path.name: sha256(path.read_bytes()).hexdigest() for path in library.assets_dir.iterdir()})
            check('academic worker restores scope controls and menus', ready() and frame.choice.IsEnabled()
                  and frame.book.IsEnabled() and all(frame.menu_bar.IsEnabledTop(i)
                                                   for i in range(frame.menu_bar.GetMenuCount())))
            state['complete'] = True
            frame.Close()

        timeout = wx.CallLater(60000, lambda: fail('Native academic probe exceeded 60 seconds.'))
        later(begin, 100)
        try:
            gui.MainLoop()
        finally:
            timeout.Stop()
            for timer in timers:
                timer.Stop()
            frame.cancel_event.set()
            frame.executor.shutdown(wait=True, cancel_futures=True)
            if frame:
                frame.Destroy()
                gui.ProcessPendingEvents()

    if not failures and not state.get('complete'):
        failures.append('Native academic workflow exited before all checks completed.')
    report = dict(status='FAIL' if failures else 'PASS', platform=platform.system(),
        wx_version=wx.version(), python=sys.version, isolated_imports=bool(sys.flags.isolated),
        package_mode='source' if source_root is not None else 'installed',
        ui_language=args.ui_language,
        check_count=len(checks), checks=checks, errors=failures,
        windows_native=('FAIL' if failures else 'PASS') if sys.platform == 'win32' else 'NOT_RUN',
        nvda='NOT_RUN', manual_keyboard='NOT_RUN', word='NOT_RUN', zotero='NOT_RUN',
        os_file_picker='NOT_EXERCISED', user_corpus='NOT_USED',
        module_origins={module.__name__: str(Path(module.__file__).resolve()) for module in modules},
        module_sha256={module.__name__: sha256(Path(module.__file__).read_bytes()).hexdigest()
                       for module in modules})
    print(json.dumps(report, ensure_ascii=False, sort_keys=True), flush=True)
    return int(bool(failures))


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception:
        print(json.dumps(dict(status='FAIL', error=traceback.format_exc(), nvda='NOT_RUN'),
                         ensure_ascii=False), flush=True)
        raise
