"""Independent provider observation for the task window; no NVDA or physical input claim."""
import ctypes
import json
import os
import sys

import pytest

from probe_literature_matrix_providers import observe


@pytest.mark.parametrize('language', ['en', 'uk'])
def test_task_window_independent_providers(tmp_path, language):
    if sys.platform != 'win32':
        pytest.skip('Native Windows required')
    wx = pytest.importorskip('wx')
    from threading import Event
    from carr_library.application import LibraryApp
    from carr_library.operations import OperationView, ResourceLimits
    from carr_library.ui.operations_dialog import create_operations_dialog

    app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None, title='Synthetic tasks provider host', size=(960, 800))
    frame.library = LibraryApp(tmp_path / 'library')
    frame.ui_language = language
    frame.cancel_event = Event()
    frame.working = False
    frame.Show()
    dialog = None
    observations, mismatches, focus_results = [], [], []
    uk = language == 'uk'
    names = {
        'listing': ('Saved jobs', 'Збережені завдання'),
        'detail': ('Selected operation details', 'Відомості про вибрану операцію'),
        'status': ('Tasks and resources status', 'Стан завдань і ресурсів'),
        'gpu': ('GPU devices and MiB allowances; one per line, for example cuda:0=4096',
                'Пристрої GPU та ліміти в МіБ; по одному на рядок, наприклад cuda:0=4096'),
        'reservations': ('Current resource reservations', 'Поточні резервування ресурсів'),
        'refresh': ('Refresh', 'Оновити'),
        'pause': ('Pause selected', 'Призупинити вибране'),
        'cancel': ('Cancel selected', 'Скасувати вибране'),
        'save': ('Save allowances', 'Зберегти ліміти'),
        'close': ('Close', 'Закрити'),
    }
    mnemonics = {'listing': 'J', 'gpu': 'G', 'refresh': 'R', 'pause': 'P',
                 'cancel': 'L', 'save': 'S', 'close': 'O'}
    roles = {'text': (50004, 42), 'list': (50008, 33), 'button': (50000, 43)}

    def target(key, control, kind):
        name = names[key][uk]
        accepted = [name]
        if uk and key in mnemonics:
            accepted.append(f'{name} ({mnemonics[key]})')
        result = dict(language=language, control=key, hwnd=int(control.GetHandle()),
                      expected_names=accepted, expected_uia_role=roles[kind][0],
                      expected_msaa_role=roles[kind][1], wx_enabled=bool(control.IsEnabled()))
        if kind == 'text':
            result.update(value_pattern='multiline', expected_value=control.GetValue(),
                          expected_readonly=not control.IsEditable())
        return result

    def inspect(controls, focused):
        focused.SetFocus()
        app.Yield()
        foreground = ctypes.windll.user32.GetForegroundWindow
        foreground.restype = ctypes.c_void_p
        owns = int(foreground() or 0) == int(dialog.GetHandle())
        targets = [target(*entry) for entry in controls]
        rows = observe(app, targets, 20)
        observations.extend(rows)
        for t, row in zip(targets, rows, strict=True):
            for layer in ('uia', 'msaa'):
                p = row[layer]
                enabled = p.get('enabled') if layer == 'uia' else not bool(int(p.get('state', 1)) & 1)
                ok = (p.get('result') == 'OBSERVED' and p.get('name') in t['expected_names']
                      and p.get('role') == t[f'expected_{layer}_role'] and enabled == t['wx_enabled'])
                if 'expected_value' in t:
                    v = p.get('value_observation', {})
                    ok = (ok and v.get('result') == 'OBSERVED' and v.get('complete') is True
                          and isinstance(v.get('value'), str)
                          and v['value'].replace('\r\n', '\n') == t['expected_value'])
                    if layer == 'msaa':
                        ok = ok and bool(int(p.get('state', 0)) & 64) is t['expected_readonly']
                if not ok:
                    mismatches.append((t['control'], layer))
        if owns and int(foreground() or 0) == int(dialog.GetHandle()):
            focused_row = next(row for row in rows if row['hwnd'] == int(focused.GetHandle()))
            good = (focused_row['uia'].get('has_focus') is True
                    and bool(int(focused_row['msaa'].get('state', 0)) & 4))
            focus_results.append('PASS' if good else 'FAIL')
        else:
            focus_results.append('NOT_RUN: foreground not retained')

    try:
        dialog = create_operations_dialog(frame)
        dialog.Show()
        app.Yield()
        policy = ResourceLimits(cpu_slots=2, memory_bytes=1048577,
                                disk_bytes=1073741824, min_free_disk_bytes=0,
                                gpu_devices=(('cuda:0', 4096 * 1024**2),))
        job = OperationView('asr', '1' * 32, None, 'running', 0, 3,
                            'Stored transcription checkpoint; verify outputs in Local speech transcription.',
                            '2026-12-06T12:00:00+00:00', ('pause', 'cancel'),
                            'transcription-jobs/' + '1' * 32 + '/job.json', None, 'files')
        dialog.controller.policy = policy
        dialog.controller.jobs = (job,)
        dialog.controller.snapshot = {'schema': 'carr-resource-view/1', 'limits': policy.to_dict(),
            'usage': {'cpu_slots': 0, 'memory_bytes': 0, 'disk_bytes': 0}, 'leases': [],
            'gpu_devices_reserved': [], 'exclusive_devices': [],
            'measurement': 'declared cooperative reservations, not measured CPU/RAM/VRAM usage'}
        dialog.controller.report('1 saved operations; 0 live reservations. Completion is a journal observation. '
                                 'Verify results and resume in the original workflow.')
        dialog.listing.SetSelection(0)
        dialog.selected()
        assert job.id in dialog.detail.GetValue()
        assert ('Перевірка результатів: не виконано' if uk else 'Output verification: not performed') in dialog.detail.GetValue()
        assert ('Збережені операції: 1;' if uk else '1 saved operations;') in dialog.status.GetValue()
        controls = [('listing', dialog.listing, 'list'), ('detail', dialog.detail, 'text'),
                    ('status', dialog.status, 'text')]
        controls.extend((key, dialog.buttons[key], 'button') for key in ('refresh', 'pause', 'cancel', 'save', 'close'))
        inspect(controls, dialog.detail)
        dialog.pages.ChangeSelection(1)
        app.Yield()
        assert dialog.gpu.GetValue() == 'cuda:0=4096'
        assert '1048577' in dialog.reservations.GetValue()
        inspect([('gpu', dialog.gpu, 'text'), ('reservations', dialog.reservations, 'text')], dialog.gpu)
        assert len(observations) == 10
    finally:
        print(json.dumps(dict(language=language, source_sha=os.getenv('TESTED_SHA'),
                              observations=observations, mismatches=mismatches, focus=focus_results,
                              spin_provider='NOT_RUN', physical_keyboard='NOT_RUN', nvda='NOT_RUN'),
                         ensure_ascii=True))
        if dialog is not None:
            dialog.Destroy()
        frame.Destroy()
        app.Yield()
    assert not mismatches, mismatches
    assert 'FAIL' not in focus_results
