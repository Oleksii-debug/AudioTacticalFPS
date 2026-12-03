"""Independent Windows provider observations for the literature comparison dialog.

Reuse the existing Catalog Quality cross-process client. Synthetic research
only; no release installation, physical keyboard, speech or NVDA claims.
"""
import argparse
import ctypes
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time
from tempfile import TemporaryDirectory
from types import SimpleNamespace


# Expected Win32 native roles (UIA ControlType, MSAA ROLE_SYSTEM_*).
ROLES = {'choice': (50003, 46), 'text': (50004, 42), 'list': (50008, 33),
         'check': (50002, 44), 'button': (50000, 43)}
EXPECTED = {
    'en': (
        'Include subtopics', 'Theme or tag', 'Source comparison summary',
        'Sources and versions', 'Saved evidence in the selected source',
        'Exact source quotations, citations and separate research note',
        'Themes compared across source versions',
        'Open selected evidence and notes', 'Export comparison as CSV',
        'Export comparison as Markdown', 'Export research outline',
        'Refresh comparison', 'Close',
    ),
    'uk': (
        'Включити підтеми (S)', 'Тема або мітка', 'Підсумок порівняння джерел',
        'Джерела та версії', 'Збережені матеріали вибраного джерела',
        'Точні цитати, посилання та окрема дослідницька нотатка',
        'Теми в різних версіях джерел',
        'Відкрити вибраний матеріал і нотатки (O)', 'Експорт порівняння у CSV (C)',
        'Експорт порівняння у Markdown (M)', 'Експорт плану дослідження (U)',
        'Оновити порівняння (R)', 'Закрити (L)',
    ),
}


def observe(app, targets, timeout):
    client = Path(__file__).with_name('probe_catalog_quality_providers.py')
    with TemporaryDirectory(prefix='res13-matrix-providers-') as directory:
        out_path, err_path = Path(directory) / 'out.json', Path(directory) / 'err.txt'
        with out_path.open('w', encoding='utf-8') as out, err_path.open('w', encoding='utf-8') as err:
            process = subprocess.Popen([sys.executable, '-B', str(client), '--client',
                                        json.dumps(targets, ensure_ascii=False)], stdout=out, stderr=err)
            try:
                deadline = time.monotonic() + timeout
                while process.poll() is None and time.monotonic() < deadline:
                    app.Yield()
                    time.sleep(.01)
                if process.poll() is None:
                    raise TimeoutError('Matrix provider observation exceeded deadline')
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=5)
        if process.returncode:
            raise RuntimeError(f'Provider client exit {process.returncode}: {err_path.read_text(encoding="utf-8")}')
        response = json.loads(out_path.read_text(encoding='utf-8'))
    assert response['client_pid'] != os.getpid()
    assert len(response['rows']) == len(targets)
    return response['rows']


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def validate_rows(targets, rows):
    require(len(rows) == len(targets), 'Every actual provider target must be observed.')
    methods = ('IUIAutomationTextPattern.DocumentRange.GetText',
               'IUIAutomationValuePattern.CurrentValue',
               'IUIAutomationLegacyIAccessiblePattern.CurrentValue')
    for target, row in zip(targets, rows, strict=True):
        name = target['control']
        require(row.get('hwnd') == target['hwnd'] and row.get('control') == name,
                name + ': a response belongs to another native control.')
        uia, msaa = row['uia'], row['msaa']
        require(uia.get('result') == 'OBSERVED' and uia.get('name') == target['expected_name']
                and uia.get('role') == target['expected_uia_role']
                and uia.get('enabled') is True and uia.get('focusable') is True
                and uia.get('has_focus') is target['expected_focus'],
                name + ': actual UIA name, role, enabled state or focus did not match.')
        state = msaa.get('state')
        require(msaa.get('result') == 'OBSERVED' and msaa.get('name') == target['expected_name']
                and msaa.get('role') == target['expected_msaa_role']
                and type(state) is int and not state & 1 and bool(state & 0x100000)
                and bool(state & 4) is target['expected_focus'],
                name + ': actual MSAA name, role, enabled state or focus did not match.')
        if 'expected_value' not in target:
            continue
        require(bool(state & 0x40) is target['expected_readonly'],
                name + ': actual MSAA read-only state did not match.')
        for layer, actual in (('uia', uia), ('msaa', msaa)):
            value = actual.get('value_observation', {})
            method = ('IAccessible.accValue(CHILDID_SELF)' if layer == 'msaa'
                      else 'IUIAutomationValuePattern.CurrentValue')
            if layer == 'uia' and target['value_pattern'] == 'multiline':
                attempts = value.get('attempts')
                require(type(attempts) is list and 1 <= len(attempts) <= 3
                        and all(type(item) is dict for item in attempts)
                        and tuple(item.get('method') for item in attempts) == methods[:len(attempts)]
                        and all(item.get('result') == 'UNAVAILABLE' for item in attempts[:-1])
                        and attempts[-1] == {key: item for key, item in value.items() if key != 'attempts'},
                        name + ': UIA value observation omitted or hid an API result.')
                method = methods[len(attempts) - 1]
            require(value.get('result') == 'OBSERVED' and value.get('complete') is True
                    and value.get('method') == method and type(value.get('value')) is str,
                    name + ': ' + layer + ' did not return its complete observed value.')
            actual_text = value['value']
            if target['value_pattern'] == 'multiline':
                actual_text = actual_text.replace('\r\n', '\n')
            require(actual_text == target['expected_value'],
                    name + ': ' + layer + ' changed or truncated the expected display value.')


def fixture():
    item = SimpleNamespace(topic_id='root', topic_name='Тема {literal}', evidence_id='e1',
        tags=('Theme',), note='Synthetic note', quotes=('Exact quotation',),
        citations=('Synthetic citation',), locations=('Page 1',))
    source = SimpleNamespace(edition_id='edition', revision_id='rev', title='Книга {raw}',
        author='Author', edition='1', volume='2', evidence=(item,))
    return SimpleNamespace(topic_id='root', topic_name='Тема {literal}', sections=(),
        themes=('Theme',), sources=(source,))


def native(output, timeout):
    if sys.platform != 'win32':
        print('NOT_RUN: Windows desktop required')
        return 77
    import wx
    from carr_library.ui.literature_matrix import make_matrix_dialog

    app = wx.App(False)
    frame = wx.Frame(None, title='Synthetic matrix provider probe')
    frame.Show()
    records = []
    focus = []
    try:
        for language in ('en', 'uk'):
            frame.ui_language = language
            dialog = make_matrix_dialog(frame, fixture())
            try:
                dialog.Show()
                app.Yield()
                controls = [(key, getattr(dialog, key), role) for key, role in (
                    ('descendants', 'check'), ('tags', 'choice'), ('summary', 'text'),
                    ('sources', 'list'), ('evidence', 'list'), ('details', 'text'),
                    ('themes', 'text'))]
                buttons = [child for child in dialog.GetChildren() if isinstance(child, wx.Button)]
                controls.extend((f'button_{i}', button, 'button') for i, button in enumerate(buttons))
                assert len(controls) == len(EXPECTED[language])
                dialog.sources.SetFocus()
                app.Yield()
                user32 = ctypes.windll.user32
                user32.GetForegroundWindow.restype = ctypes.c_void_p
                foreground = int(user32.GetForegroundWindow() or 0)
                owns_foreground = foreground == int(dialog.GetHandle())
                targets = []
                for (key, control, role), expected in zip(controls, EXPECTED[language]):
                    handle = int(control.GetHandle())
                    assert handle
                    targets.append(dict(language=language, control=key, hwnd=handle,
                        expected_name=expected, expected_uia_role=ROLES[role][0],
                        expected_msaa_role=ROLES[role][1], wx_enabled=bool(control.IsEnabled())))
                observed = observe(app, targets, timeout)
                records.extend(observed)
                source = next(row for row in observed if row['control'] == 'sources')
                if owns_foreground and int(user32.GetForegroundWindow() or 0) == int(dialog.GetHandle()):
                    focus.append({'language': language, 'status': 'PASS' if
                        source['uia'].get('has_focus') and int(source['msaa'].get('state', 0)) & 4
                        else 'FAIL', 'reason': 'Foreground owned by synthetic dialog'})
                else:
                    focus.append({'language': language, 'status': 'NOT_RUN',
                                  'reason': 'Windows did not retain foreground for synthetic dialog'})
            finally:
                dialog.Destroy()
                app.Yield()
    finally:
        frame.Destroy()
        app.Yield()
        def counts(layer):
            return dict(observed=sum(r[layer]['result'] == 'OBSERVED' for r in records),
                exact_names=sum(r[layer].get('name') == r['expected_name'] for r in records),
                expected_roles=sum(r[layer].get('role') == r[f'expected_{layer}_role'] for r in records))
        result = dict(schema='resonance-literature-matrix-providers/1',
            source_sha=os.environ.get('TESTED_SHA'), platform=platform.platform(),
            python=sys.version, wx=wx.version(), uia=counts('uia'), msaa=counts('msaa'),
            focus=focus, rows=records, physical_keyboard='NOT_RUN', nvda='NOT_RUN', braille='NOT_RUN')
        Path(output).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps({k:v for k,v in result.items() if k != 'rows'}, ensure_ascii=False))
        for row in records:
            for layer in ('uia', 'msaa'):
                if (row[layer].get('name') != row['expected_name'] or
                        row[layer].get('role') != row[f'expected_{layer}_role']):
                    print(json.dumps({'language': row['language'], 'control': row['control'],
                        'layer': layer, 'expected_name': row['expected_name'],
                        'expected_role': row[f'expected_{layer}_role'], 'observed': row[layer]},
                        ensure_ascii=False))
    return int(len(records) != 26 or any(
        r[layer]['result'] != 'OBSERVED' or r[layer].get('name') != r['expected_name'] or
        r[layer].get('role') != r[f'expected_{layer}_role']
        for r in records for layer in ('uia', 'msaa')) or any(
            r['uia'].get('enabled') != r['wx_enabled'] or
            bool(int(r['msaa'].get('state', 1)) & 1) == r['wx_enabled'] for r in records)
        or any(row['status'] == 'FAIL' for row in focus))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', default='matrix-provider-observations.json')
    parser.add_argument('--timeout', type=float, default=30)
    args = parser.parse_args()
    raise SystemExit(native(args.output, args.timeout))
