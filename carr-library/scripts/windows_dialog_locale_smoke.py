"""Construct the real EN/UK wx dialogs without inference, requests or file export.

Run on the pinned Windows source environment with PYTHONPATH=src. Domain inputs
are synthetic; wx controls and their lifecycle are real. This is not NVDA,
physical keyboard, translation quality or installed-package acceptance.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import platform
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace


def run(args, result):
    if sys.platform != 'win32':
        raise RuntimeError('This smoke requires actual Windows wx controls.')
    if not re.fullmatch(r'[0-9a-f]{40}', args.expected_source_commit):
        raise ValueError('Supply the complete expected Git source commit.')
    source = Path(args.expected_source_root).resolve(strict=True)
    project = source.parent
    actual = subprocess.check_output(
        ['git', '-C', str(project), 'rev-parse', 'HEAD'], text=True).strip()
    if actual != args.expected_source_commit:
        raise RuntimeError('The source checkout differs from the expected commit.')

    import wx
    import carr_library
    from carr_library.ui import citation_labels, citation_styles_dialog
    from carr_library.ui import studio_dialog_language, translation_dialog, translation_labels

    modules = (carr_library, citation_labels, citation_styles_dialog,
               studio_dialog_language, translation_dialog, translation_labels)
    result.update(source_commit=actual, python=sys.version, platform=platform.platform(),
                  wx_version=wx.version(), module_files={})
    for module in modules:
        path = Path(module.__file__).resolve(strict=True)
        if not path.is_relative_to(source / 'carr_library'):
            raise RuntimeError('An application module was imported outside the exact source checkout.')
        relative = path.relative_to(project).as_posix()
        committed = subprocess.check_output(['git', '-C', str(project), 'show',
                                            actual + ':carr-library/' + relative])
        raw = path.read_bytes()
        if raw != committed:
            raise RuntimeError('An imported application file differs from its committed bytes.')
        result['module_files'][relative] = sha256(raw).hexdigest()

    def check(identity, condition):
        result['checks'].append({'check': identity, 'status': 'PASS' if condition else 'FAIL'})
        if not condition:
            raise AssertionError(identity)

    class NoExecutor:
        def submit(self, *args, **kwargs):
            raise AssertionError('Opening the dialog must not render or export a bibliography.')

    class EmptyTranslationService:
        def __init__(self, root):
            self.root = root
            self.inventory_reads = 0

        def available_profiles(self):
            self.inventory_reads += 1
            return ()

        def __getattr__(self, name):
            raise AssertionError('Opening the dialog cannot invoke translation: ' + name)

    def descendants(window):
        yield window
        for child in window.GetChildren():
            yield from descendants(child)

    app = wx.App(False)
    literal = 'Original {name} & Джерело — Ångström\nNo selected text is sent.'
    original_title = 'Власна {title} & source'
    with TemporaryDirectory(prefix='resonance-dialog-locale-') as temporary:
        root = Path(temporary).resolve()
        for language in ('en', 'uk'):
            frame = wx.Frame(None, title='Synthetic locale smoke')
            frame.ui_language = language
            frame.library = SimpleNamespace(root=root)
            frame.cancel_event = Event()
            frame.working = frame._closing = False
            def no_job(*args, **kwargs):
                raise AssertionError('Opening the dialog must not start an operation.')
            frame.run_job = no_job
            parent = wx.Panel(frame)
            citation = None
            try:
                citation = citation_styles_dialog.create_citation_styles_dialog(parent,
                    SimpleNamespace(library=frame.library, workspace='synthetic-library'),
                    selected_identity='synthetic-reference', executor=NoExecutor())
                prefix = 'citation.' + language + '.'
                expected_title = ('Стилі цитування та бібліографія' if language == 'uk'
                                  else 'Citation styles and bibliography')
                check(prefix + 'native_dialog', isinstance(citation, wx.Dialog))
                check(prefix + 'title', citation.GetTitle() == expected_title)
                check(prefix + 'name', citation.GetName() == expected_title)
                check(prefix + 'style_name', citation.style_choice.GetName() ==
                      ('Стиль цитування' if language == 'uk' else 'Citation style'))
                check(prefix + 'preview_name', citation.generate.GetName() ==
                      ('Переглянути оформлення' if language == 'uk' else 'Preview formatting'))
                check(prefix + 'status_name', citation.status.GetName() ==
                      ('Стан бібліографічного оформлення' if language == 'uk' else 'Citation formatting status'))
                check(prefix + 'reference_scope', citation.scope_choice.GetSelection() == 1 and
                      citation.scope_choice.GetString(1) ==
                      ('Лише вибране джерело' if language == 'uk' else 'Selected reference only'))
                check(prefix + 'citation_language_unchanged', citation.locale_choice.GetSelection() == 0)
                check(prefix + 'no_render', citation.pending is None and citation.preview is None)
                citation.Destroy()
                citation = None
                app.Yield()

                service = EmptyTranslationService(root)
                errors = []
                active = [True]
                dialog_title = ('Переклад — похідні версії вибраного тексту' if language == 'uk'
                                else 'Translation — selected text derivatives')

                def inspect_and_close():
                    if not active[0]:
                        return
                    dialog = next((window for window in wx.GetTopLevelWindows()
                                   if isinstance(window, wx.Dialog) and window.GetTitle() == dialog_title), None)
                    try:
                        prefix = 'translation.' + language + '.'
                        check(prefix + 'native_dialog', dialog is not None)
                        check(prefix + 'name', dialog.GetName() ==
                              ('Робоче вікно перекладу' if language == 'uk' else 'Translation workspace'))
                        controls = list(descendants(dialog))
                        def named(name):
                            found = [control for control in controls if control.GetName() == name]
                            check(prefix + 'unique_name.' + name, len(found) == 1)
                            return found[0]
                        selected = named('Вибраний текст; оригінали залишаються без змін' if language == 'uk'
                                         else 'Selected text; originals remain unchanged')
                        check(prefix + 'literal_source', isinstance(selected, wx.TextCtrl) and selected.GetValue() == literal)
                        title = named('Назва перекладу' if language == 'uk' else 'Translation title')
                        check(prefix + 'literal_title', title.GetValue() == original_title)
                        preview = named('Переглянути' if language == 'uk' else 'Preview')
                        check(prefix + 'preview_button', isinstance(preview, wx.Button))
                        close = named('Закрити' if language == 'uk' else 'Close')
                        check(prefix + 'close_button', isinstance(close, wx.Button) and close.GetId() == wx.ID_CLOSE)
                        status = named('Перегляд, перелік мов і стан оплати' if language == 'uk'
                                       else 'Preview, language inventory and charge status')
                        check(prefix + 'status_language', status.GetValue().startswith(
                            'Необов’язковий локальний перекладач' if language == 'uk' else 'The optional local translator'))
                        check(prefix + 'no_request', service.inventory_reads == 1 and not frame.working)
                    except BaseException as error:
                        errors.append(error)
                    finally:
                        if dialog is not None:
                            dialog.EndModal(wx.ID_CLOSE)

                def timeout():
                    if active[0]:
                        errors.append(TimeoutError('Native translation dialog did not close within five seconds.'))
                        for window in wx.GetTopLevelWindows():
                            if isinstance(window, wx.Dialog) and window.IsModal():
                                window.EndModal(wx.ID_CLOSE)

                watchdog = wx.CallLater(5000, timeout)
                wx.CallAfter(inspect_and_close)
                try:
                    translation_dialog.show_translation(frame, initial_text=literal,
                        title=original_title, service=service)
                finally:
                    active[0] = False
                    watchdog.Stop()
                if errors:
                    raise errors[0]
                app.Yield()
                check('translation.' + language + '.destroyed', not any(
                    isinstance(window, wx.Dialog) and window.GetTitle() == dialog_title
                    for window in wx.GetTopLevelWindows()))
            finally:
                if citation is not None:
                    citation.Destroy()
                frame.Destroy()
                app.Yield()
    result['status'] = 'PASS'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--expected-source-root', required=True)
    parser.add_argument('--expected-source-commit', required=True)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    result = {'schema': 'resonance-dialog-locale-smoke/1', 'status': 'FAIL', 'checks': [],
              'boundaries': {'wx': 'real native Windows controls',
                             'domain': 'synthetic inert inputs; no translation or citation render',
                             'nvda': 'NOT_RUN', 'physical_keyboard': 'NOT_RUN',
                             'installed_package': 'NOT_RUN', 'model_quality': 'NOT_RUN'}}
    try:
        run(args, result)
    except Exception as error:
        result['error'] = {'type': type(error).__name__, 'message': str(error)}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'status': result['status'], 'checks': len(result['checks']),
                      'output': str(args.output)}, ensure_ascii=False))
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
