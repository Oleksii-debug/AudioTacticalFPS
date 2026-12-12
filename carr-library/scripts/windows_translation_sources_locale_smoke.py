"""Native EN/UK translation-source selection with exact retained source capture.

Uses the real DesktopFrame worker, LibraryApp and TranslationSourcesDialog.
The existing owned-keyboard and cross-process UIA/MSAA helpers observe the
native controls. Only disposable authored text is used. No translation model,
network, installed application, physical keyboard or NVDA is exercised.
"""
from argparse import ArgumentParser
from hashlib import sha256
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
from time import monotonic
import traceback


ROOT = Path(__file__).resolve().parents[1]
TITLE = 'Original {first} & джерело'
SECOND = 'Second {last} & дослівний текст.'
SOURCE = 'First source position.\f' + SECOND
EXPECTED = {
    'en': dict(
        title='Choose translation documents and chapters', name='Translation document selection',
        fields=('Literal title filter; blank shows all available books',
            'Available retained editions; 50 per page', 'Selection type',
            'First reading-order source location or EPUB chapter ordinal',
            'Last reading-order source location; required for a range',
            'Ordered translation selections; at most 32', 'Markdown structure profile', 'Selection status'),
        buttons=('Search titles', 'Previous books', 'Next books', 'Add selected document or range',
            'Remove selected range', 'Move selection up', 'Move selection down',
            'Capture exact sources', 'Cancel selection'),
        choices=('Whole document', 'Inclusive source-location range', 'One actual EPUB chapter'),
        markdown='Preserve tested Markdown ATX headings and literal fenced code',
        invalid='Enter whole-number source positions for the selected range or chapter.',
        whole='Whole document', span='Source locations 2–2'),
    'uk': dict(
        title='Вибір документів і розділів для перекладу', name='Вибір джерел перекладу',
        fields=('Дослівний фільтр назв; порожнє поле показує всі доступні книги',
            'Доступні збережені видання; по 50 на сторінці', 'Тип вибору',
            'Перша позиція джерела в порядку читання або номер розділу EPUB',
            'Остання позиція джерела в порядку читання; обов’язкова для діапазону',
            'Джерела перекладу в заданому порядку; до 32', 'Профіль структури Markdown', 'Стан вибору'),
        buttons=('Шукати за назвами', 'Попередні книги', 'Наступні книги',
            'Додати вибраний документ або діапазон', 'Видалити вибраний діапазон',
            'Перемістити вибране вгору', 'Перемістити вибране вниз',
            'Підготувати точні джерела', 'Скасувати вибір'),
        choices=('Увесь документ', 'Діапазон позицій джерела включно', 'Один розділ EPUB'),
        markdown='Зберегти перевірені заголовки ATX Markdown і точний текст блоків коду (M)',
        invalid='Введіть цілі номери позицій для вибраного діапазону або розділу.',
        whole='Увесь документ', span='Позиції джерела 2–2'),
}


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def load_helper(relative, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def scenario(p):
    from carr_library.assistant.translation_structure import source_text, validate_current_sources
    from carr_library.ui.translation_sources import TranslationSourcesDialog
    wx, expected = p.wx, EXPECTED[p.language]
    imported = p.library.add_text(p.workspace, TITLE, SOURCE)
    original = p.library.assets.resolve(imported['asset'])
    p.originals[original] = sha256(original.read_bytes()).hexdigest()
    initial_books = p.library.browse(p.workspace)
    active = {}
    observed_busy = []
    original_run_job = p.frame.run_job
    busy_titles = {
        'en': ('Loading translation source choices', 'Capturing exact ordered translation sources'),
        'uk': ('Завантаження джерел перекладу', 'Підготовка точних джерел перекладу в заданому порядку'),
    }[p.language]

    def observe_modal_job(label, operation, **kwargs):
        if label in busy_titles:
            view = active['view']
            p.check('live native readonly modal status at actual worker admission: ' + label,
                view.busy and view.status.IsEnabled() and not view.status.IsEditable()
                and view.status.GetValue() == label + '…'
                and view.buttons['close'].IsEnabled()
                and not view.filter.IsEnabled() and not view.buttons['prepare'].IsEnabled())
            observed_busy.append(label)
        return original_run_job(label, operation, **kwargs)

    p.frame.run_job = observe_modal_job

    def launch():
        try:
            view = TranslationSourcesDialog(p.frame, p.frame,
                on_ready=lambda value: active.update(view=value))
            active['view'] = view
            active['result'] = view.show()
            active['closed'] = True
        except BaseException:
            p.errors.append(traceback.format_exc())

    def open_picker():
        active.clear()
        wx.CallAfter(launch)
        yield from p.wait(lambda: active.get('view'), 'The real source picker did not open.')
        view = active['view']
        yield from p.wait(lambda: view.dialog.IsModal() and p.owned(view.dialog)
            and not view.busy and not p.frame.working and len(view.rows) == 1,
            'The actual library worker did not load the source picker.')
        return view

    def alt(view, character, control=None):
        p.key(view.dialog, ord(character), wx.MOD_ALT)
        yield
        if control is not None:
            yield from p.wait(control.HasFocus, 'Native Alt+' + character + ' did not reach its named control.')

    def enter(view, character, control, value):
        yield from alt(view, character, control)
        p.key(view.dialog, ord('A'), wx.MOD_CONTROL)
        yield
        p.type_text(value)
        yield from p.wait(lambda: control.GetValue() == value, 'Native typing did not replace the exact field value.')

    yield from p.wait(p.settled, 'The actual desktop did not settle.')
    p.case = 'native_labels_range_reorder_capture'
    view = yield from open_picker()
    p.check('actual localized modal title, accessible name and frame ownership',
        view.dialog.GetTitle() == expected['title'] and view.dialog.GetName() == expected['name']
        and view.dialog.GetParent() is p.frame and not p.frame.IsEnabled())
    p.check('all three native source-kind choices use the selected language',
        tuple(view.kind.GetStrings()) == expected['choices'])
    captions = [child.GetLabel() for child in view.dialog.GetChildren()
        if isinstance(child, (wx.StaticText, wx.Button, wx.CheckBox)) and '&' in child.GetLabel()]
    keys = [caption.split('&', 1)[1][0].upper() for caption in captions]
    p.check('all sixteen native access keys are present and distinct',
        len(keys) == len(set(keys)) == 16)
    yield from p.focus(view.dialog, view.filter)
    controls = ((view.filter, 'text', '', False), (view.books, 'list', None, True),
        (view.kind, 'choice', None, True), (view.first, 'text', '1', False),
        (view.last, 'text', '', False), (view.selected, 'list', None, True),
        (view.markdown, 'check', None, True), (view.status, 'text', view.status.GetValue(), True))
    # Native Windows proxies read visible captions; wx names are a distinct
    # application property. Like the qualified narration-editor probe, retain
    # localized mnemonic suffixes in UIA/MSAA while checking wx names without
    # them. The checkbox's native name is its complete visible caption.
    native_fields = [name + (f' ({key})' if p.language == 'uk' and key else '')
        for name, key in zip(expected['fields'], ('F', 'B', 'T', 'I', 'L', 'O', None, None), strict=True)]
    native_fields[6] = expected['markdown']
    p.check('all eight exact wx field names omit only application mnemonic notation',
        [control.GetName() for control, _, _, _ in controls] == list(expected['fields']))
    p.check('all eight visible field captions use the exact current language',
        [child.GetLabel().replace('&', '') for child in view.dialog.GetChildren()
            if isinstance(child, (wx.StaticText, wx.CheckBox))] == native_fields)
    targets = [p.field('field_' + str(index), control, name, value,
        focused=control is view.filter, readonly=readonly, role=role)
        for index, ((control, role, value, readonly), name) in enumerate(zip(controls, native_fields, strict=True))]
    for (key, button), name, access_key in zip(view.buttons.items(), expected['buttons'],
            ('S', 'P', 'N', 'A', 'R', 'U', 'D', 'C', 'E'), strict=True):
        native_name = name + (f' ({access_key})' if p.language == 'uk' else '')
        p.check('exact wx name and visible localized caption: ' + key,
            button.GetName() == name and button.GetLabel().replace('&', '') == native_name)
        targets.append(p.field(key, button, native_name, role='button',
            enabled=key not in ('previous', 'next', 'prepare')))
    p.providers(targets)
    yield from alt(view, 'B', view.books)
    p.key(view.dialog, wx.WXK_TAB)
    yield from p.wait(view.kind.HasFocus, 'Native Tab did not move from available books to selection type.')
    p.key(view.dialog, wx.WXK_TAB, wx.MOD_SHIFT)
    yield from p.wait(view.books.HasFocus, 'Native Shift Tab did not restore the available books list.')
    yield from alt(view, 'A')
    yield from p.wait(lambda: len(view.selections) == 1, 'Native Add did not retain the whole document.')
    p.check('the whole-document review preserves the literal original title',
        view.selected.GetStrings() == [f'1. {TITLE} — {expected["whole"]}'])
    yield from alt(view, 'T', view.kind)
    p.key(view.dialog, wx.WXK_DOWN)
    yield from p.wait(lambda: view.kind.GetSelection() == 1, 'Native Down did not select the inclusive range.')
    yield from enter(view, 'I', view.first, 'not-a-number')
    yield from alt(view, 'A')
    yield from p.wait(lambda: view.status.GetValue() == expected['invalid'],
        'The invalid range did not produce the complete localized error.')
    p.check('invalid numeric input preserves the existing ordered selection', len(view.selections) == 1)
    yield from alt(view, 'I', view.first)
    for control in (view.last, view.selected, view.markdown, view.status):
        p.key(view.dialog, wx.WXK_TAB)
        yield from p.wait(control.HasFocus, 'Native Tab did not reach the next source field or readonly status.')
    p.providers([p.field('invalid_range_status', view.status, expected['fields'][-1], expected['invalid'], focused=True)])
    yield from enter(view, 'I', view.first, '2')
    yield from enter(view, 'L', view.last, '2')
    yield from alt(view, 'A')
    yield from p.wait(lambda: len(view.selections) == 2, 'The exact inclusive range was not added.')
    p.check('localized range review preserves both literal title and exact endpoints',
        view.selected.GetStrings()[-1] == f'2. {TITLE} — {expected["span"]}')
    yield from alt(view, 'U')
    yield from p.wait(lambda: [row['kind'] for row in view.selections] == ['range', 'document'],
        'Native Move up did not reorder the two real selections.')
    yield from alt(view, 'D')
    yield from p.wait(lambda: [row['kind'] for row in view.selections] == ['document', 'range'],
        'Native Move down did not restore the original ordering.')
    yield from alt(view, 'U')
    yield from alt(view, 'O', view.selected)
    p.key(view.dialog, wx.WXK_DOWN)
    yield from p.wait(lambda: view.selected.GetSelection() == 1, 'Native Down did not select the second ordered source.')
    yield from alt(view, 'R')
    yield from p.wait(lambda: len(view.selections) == 1 and view.selections[0]['kind'] == 'range',
        'Native Remove did not retain only the selected source range.')
    yield from alt(view, 'C')
    yield from p.wait(lambda: active.get('closed') and p.settled(), 'The real background capture did not close the picker.')
    result = active['result']
    p.check('real background capture returns only the literal second source position', source_text(result) == SECOND)
    document, = result['documents']
    origins = [section['origin'] for section in document['sections'] if section['origin'] is not None]
    p.check('capture retains title, range kind and original second-position provenance',
        document['title'] == TITLE and document['kind'] == 'range'
        and origins and {origin['ordinal'] for origin in origins} == {2})
    validate_current_sources(p.library, result)
    p.finish(captured_text_sha256=sha256(source_text(result).encode('utf-8')).hexdigest(),
        captured_structure_sha256=sha256(json.dumps(result, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest(),
        source_ordinals=[2], title=TITLE, real_current_source_validation='PASS')

    p.case = 'native_selection_cancel'
    view = yield from open_picker()
    yield from alt(view, 'A')
    yield from p.wait(lambda: len(view.selections) == 1, 'The reopened picker did not accept a cancellable selection.')
    p.key(view.dialog, wx.WXK_ESCAPE)
    yield from p.wait(lambda: active.get('closed') and p.settled(), 'Native Escape did not cancel the reopened picker.')
    p.check('cancel returns no capture and leaves the original library selection intact',
        active['result'] is None and p.library.browse(p.workspace) == initial_books
        and p.frame.active == (p.workspace, None))
    p.finish(cancellation='BEFORE_CAPTURE', capture_returned=False)
    p.check('all three actual modal worker admissions expose localized busy status',
        observed_busy == [busy_titles[0], busy_titles[1], busy_titles[0]])
    p.frame.run_job = original_run_job


def run_probe(p):
    procedure = scenario(p)
    def drive():
        if p.done:
            return
        try:
            require(monotonic() < p.deadline, 'The native source-picker deadline expired.')
            next(procedure)
        except StopIteration:
            p.done = True
            return
        except BaseException:
            p.errors.append(traceback.format_exc())
            p.done = True
            for window in p.wx.GetTopLevelWindows():
                if isinstance(window, p.wx.Dialog) and window.IsModal():
                    window.EndModal(p.wx.ID_CANCEL)
            return
        p.timers.append(p.wx.CallLater(30, drive))
    p.wx.CallAfter(drive)
    try:
        while not p.done:
            p.app.Yield()
            p.wx.MilliSleep(15)
        require(not p.errors, '\n'.join(p.errors))
        require([case['id'] for case in p.report['cases']] == [
            'native_labels_range_reorder_capture', 'native_selection_cancel'], 'A declared native route did not finish.')
        require([len(stage['targets']) for stage in p.report['provider_stages']] == [17, 1],
            'The complete declared native provider observations did not finish.')
    finally:
        p.done = True
        p.release.set()
        for timer in p.timers:
            timer.Stop()
        p.frame._closing = True
        p.frame.cancel_event.set()
        p.frame.executor.shutdown(wait=True, cancel_futures=True)
        p.frame.Destroy()
        p.app.Yield()
        del p.activation


def execute(report, timeout):
    require(sys.platform == 'win32', 'Actual Windows native controls are required.')
    require(30 <= timeout <= 600, 'Native timeout must remain finite and bounded.')
    require(not list(importlib.metadata.distributions(name='universal-research-library')),
        'This probe requires source execution without an installed application.')
    admission = load_helper('scripts/windows_incremental_backup_smoke.py', 'translation_sources_admission')
    head = subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', 'HEAD'], text=True).strip()
    report['source_commit'] = head
    context = admission.source_checkout(ROOT / 'src', head)
    helpers = load_helper('scripts/windows_remaining_dialog_locale_smoke.py', 'translation_sources_native_helpers')
    paths = ('scripts/windows_translation_sources_locale_smoke.py',
        'scripts/windows_remaining_dialog_locale_smoke.py', *helpers.HELPERS)
    for relative in paths:
        path = ROOT / relative
        require(admission._blob(path.read_bytes()) == context['inventory'].get(path.relative_to(context['repository']).as_posix()),
            'The native helper differs from its admitted committed bytes: ' + relative)
    report.update(source_tree=context['tree'], source_admission_sha256=context['script_sha256'],
        probe_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        helper_sha256={path: sha256((ROOT / path).read_bytes()).hexdigest() for path in paths[1:]})
    sys.path[:0] = [str(ROOT), str(ROOT / 'src')]
    main_thread = threading.get_ident()
    previous_profile = threading.getprofile()
    picker_path = str(ROOT / 'src/carr_library/ui/translation_sources.py')
    def worker_observer(frame, event, argument):
        if event == 'call' and frame.f_code.co_filename == picker_path and frame.f_code.co_name in ('read', 'prepare'):
            report['worker_calls'].append(dict(operation=frame.f_code.co_name,
                thread_id=threading.get_ident(), main_thread_id=main_thread,
                thread_name=threading.current_thread().name))
    threading.setprofile(worker_observer)
    try:
        with TemporaryDirectory(prefix='res09-source-picker-native-') as temporary:
            probe = helpers.Probe(report, timeout, Path(temporary).resolve())
            report['helper_sha256'].update({path: sha256((ROOT / path).read_bytes()).hexdigest()
                for path in paths[1:]})
            require(probe.wx.Platform == '__WXMSW__', 'wx must use actual Windows native controls.')
            run_probe(probe)
    finally:
        threading.setprofile(previous_profile)
    require([row['operation'] for row in report['worker_calls']] == ['read', 'prepare', 'read']
        and all(row['thread_id'] != main_thread and row['thread_name'].startswith('library')
                for row in report['worker_calls']), 'The real frame worker did not perform both loads and the exact capture.')
    report['source_modules'] = admission.source_module_proof(context,
        (name for name in sys.modules if name == 'carr_library' or name.startswith('carr_library.')))
    final = admission.source_checkout(ROOT / 'src', head)
    require(final['tree'] == context['tree'] and final['inventory'] == context['inventory'],
        'The native probe changed its admitted source checkout.')
    report['status'] = 'PASS'


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--language', choices=('en', 'uk'), required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--timeout', type=int, default=180)
    args = parser.parse_args(argv)
    report = dict(schema='resonance-translation-sources-native/1', status='FAIL',
        group='translation_sources', language=args.language, checks=[], cases=[],
        keyboard_events=[], menu_events=[], provider_stages=[], worker_calls=[],
        nvda='NOT_RUN', physical_keyboard='NOT_RUN', human_review='NOT_RUN',
        translation_quality='NOT_RUN', model_inference='NOT_RUN', network='NOT_RUN',
        inflight_worker_cancellation='NOT_RUN', application_build='NOT_RUN', application_install='NOT_RUN')
    stopped = threading.Event()
    def save():
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    def watchdog():
        if not stopped.wait(max(1, args.timeout) + 30):
            report.update(status='FAIL', error='The finite native watchdog expired; partial evidence retained.')
            save()
            os._exit(124)
    threading.Thread(target=watchdog, name='translation-sources-native-watchdog', daemon=True).start()
    try:
        execute(report, args.timeout)
    except Exception:
        report.update(status='FAIL', error=traceback.format_exc())
    finally:
        stopped.set()
    save()
    print(json.dumps(report, ensure_ascii=True), flush=True)
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
