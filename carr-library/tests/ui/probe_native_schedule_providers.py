"""Real wx schedule dialogs and independent UIA/MSAA client, synthetic plans only."""
import ctypes
import json
import os
import re
import sys
from types import SimpleNamespace

import pytest

from probe_literature_matrix_providers import observe

_LABELS = {
    'en': {
        'time': [('Exact reviewed plan and scope', 'text', None),
                 ('Approved plan SHA256', 'text', None),
                 ('Start time in UTC with Z or +00:00', 'text', None),
                 ('Start-window allowance in seconds; 1 to 86400', 'text', None),
                 ('Save time only', 'button', 'S'), ('Cancel', 'button', 'C')],
        'schedule': [('Saved concrete schedules', 'list', None),
                     ('Exact scheduled plan and permission scope', 'text', None),
                     ('Arm selected for this window', 'button', 'A'),
                     ('Disable saved time', 'button', 'D'), ('Close review', 'button', 'C')],
    },
    'uk': {
        'time': [('Точний переглянутий план і область дозволів', 'text', None),
                 ('SHA256 затвердженого плану', 'text', None),
                 ('Час початку в UTC із Z або +00:00', 'text', None),
                 ('Допустиме вікно запуску в секундах; від 1 до 86400', 'text', None),
                 ('Зберегти лише час', 'button', 'S'), ('Скасувати', 'button', 'C')],
        'schedule': [('Збережені конкретні розклади', 'list', None),
                     ('Точний запланований план і область дозволів', 'text', None),
                     ('Дозволити запуск вибраного в цьому вікні', 'button', 'A'),
                     ('Вимкнути збережений розклад', 'button', 'D'),
                     ('Закрити перегляд', 'button', 'C')],
    },
}


@pytest.mark.parametrize('language', ['en', 'uk'])
@pytest.mark.parametrize('kind', ['time', 'schedule'])
def test_schedule_real_providers(language, kind):
    if sys.platform != 'win32':
        pytest.skip('Native Windows required')
    import wx
    from carr_library.ui.assistant_schedule import choose_time, choose_schedule, plan_text

    app = wx.GetApp() or wx.App(False)
    frame = wx.Frame(None, title='Synthetic schedule provider host', size=(960, 800))
    frame.ui_language = language
    frame.Show()
    app.Yield()
    plan = {'text': 'Український текст & English {literal}', 'limit': 3}
    row = SimpleNamespace(id='a'*32, state='pending', job_status='queued',
                          due='2026-12-06T15:00:00+00:00',
                          expires='2026-12-06T16:00:00+00:00',
                          plan_sha256='b'*64, schedule_sha256='c'*64,
                          message='Raw journal message', local_binding_valid=True)
    records, mismatches, errors, focus = [], [], [], []
    roles = {'text': (50004, 42), 'list': (50008, 33), 'button': (50000, 43)}
    types = {'text': wx.TextCtrl, 'list': wx.ListBox, 'button': wx.Button}

    def modals():
        return [w for w in wx.GetTopLevelWindows()
                if isinstance(w, wx.Dialog) and w.GetParent() == frame and w.IsModal()]

    def abort():
        errors.append(RuntimeError('Native modal exceeded inspection deadline'))
        for dialog in modals():
            dialog.EndModal(wx.ID_CANCEL)

    def inspect():
        dialog = None
        try:
            active = modals()
            assert len(active) == 1
            dialog = active[0]
            children = list(dialog.GetChildren())
            controls = []
            targets = []
            for name, role, mnemonic in _LABELS[language][kind]:
                matches = [w for w in children if isinstance(w, types[role]) and w.GetName() == name]
                assert len(matches) == 1, (name, len(matches))
                control = matches[0]
                controls.append(control)
                accepted = [name]
                if mnemonic:
                    assert re.search(r'&([A-Za-z])', control.GetLabel()).group(1).upper() == mnemonic
                    if language == 'uk':
                        accepted.append(f'{name} ({mnemonic})')
                target = dict(language=language, control=name, hwnd=int(control.GetHandle()),
                              expected_names=accepted, expected_uia_role=roles[role][0],
                              expected_msaa_role=roles[role][1], wx_enabled=bool(control.IsEnabled()))
                if role == 'text':
                    target.update(value_pattern='multiline', expected_value=control.GetValue(),
                                  expected_readonly=not control.IsEditable())
                targets.append(target)

            if kind == 'time':
                assert controls[0].GetValue() == plan_text(plan)
                assert controls[1].GetValue() == row.plan_sha256
            else:
                assert controls[0].GetSelection() == 0
                assert plan_text(plan) in controls[1].GetValue()
                assert row.schedule_sha256 in controls[1].GetValue()

            user32 = ctypes.windll.user32
            user32.GetForegroundWindow.restype = ctypes.c_void_p
            owned = int(user32.GetForegroundWindow() or 0) == int(dialog.GetHandle())
            records.extend(observe(app, targets, 20))
            assert len(records) == len(targets)
            for target, result in zip(targets, records, strict=True):
                for provider in ('uia', 'msaa'):
                    p = result[provider]
                    enabled = p.get('enabled') if provider == 'uia' else not bool(int(p.get('state', 1)) & 1)
                    ok = (p.get('result') == 'OBSERVED' and p.get('name') in target['expected_names']
                          and p.get('role') == target[f'expected_{provider}_role']
                          and enabled == target['wx_enabled'])
                    if 'expected_value' in target:
                        value = p.get('value_observation', {})
                        ok = (ok and value.get('result') == 'OBSERVED' and value.get('complete') is True
                              and isinstance(value.get('value'), str)
                              and value['value'].replace('\r\n', '\n') == target['expected_value'])
                        if provider == 'msaa':
                            ok = ok and bool(int(p.get('state', 0)) & 64) is target['expected_readonly']
                    if not ok:
                        mismatches.append((target['control'], provider))
            if owned and int(user32.GetForegroundWindow() or 0) == int(dialog.GetHandle()):
                first = records[0]
                focus.append('PASS' if first['uia'].get('has_focus') and int(first['msaa'].get('state', 0)) & 4 else 'FAIL')
            else:
                focus.append('NOT_RUN: foreground not retained')
            # Real button command event, not a physical keypress.
            close = controls[-1]
            close.GetEventHandler().ProcessEvent(wx.CommandEvent(wx.EVT_BUTTON.typeId, close.GetId()))
            assert not dialog.IsShown(), 'Cancel command did not dismiss modal'
        except BaseException as exc:
            errors.append(exc)
        finally:
            if dialog is not None and dialog.IsModal() and dialog.IsShown():
                dialog.EndModal(wx.ID_CANCEL)

    watchdog = wx.CallLater(45000, abort)
    try:
        wx.CallAfter(inspect)
        if kind == 'time':
            result = choose_time(frame, plan, row.plan_sha256)
        else:
            result = choose_schedule(frame, [(row, plan)])
        assert result is None
        assert not modals()
    finally:
        watchdog.Stop()
        print(json.dumps(dict(language=language, kind=kind, source_sha=os.getenv('TESTED_SHA'),
                              observations=records, mismatches=mismatches, focus=focus,
                              errors=[repr(e) for e in errors], physical_keyboard='NOT_RUN',
                              nvda='NOT_RUN'), ensure_ascii=True))
        frame.Destroy()
        app.Yield()
    assert not errors, errors
    assert not mismatches, mismatches
    assert 'FAIL' not in focus
