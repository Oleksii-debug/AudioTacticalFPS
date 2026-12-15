"""Probe input and verdict contracts; actual CMD transport has a Windows gate."""
from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('tested_online_qualification',
    ROOT / 'scripts/qualify_deferred_owner_setup.py')
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)
support = probe.load('tested_online_owner_support', ROOT / 'scripts/qualify_owner_setup_cmd.py')


def retained(tmp_path, answer, text):
    (tmp_path / 'case.stdin').write_bytes(answer)
    (tmp_path / 'case.stdout.log').write_text(text, encoding='utf-8')
    (tmp_path / 'case.stderr.log').write_bytes(b'')


@pytest.mark.parametrize('declined,answer', [(True, b'NO\r\n\r\n'), (False, b'YES\r\n\r\n')])
def test_original_eof_cancellation_cannot_qualify_either_answer(tmp_path, declined, answer):
    retained(tmp_path, answer, 'Введіть YES: Скасовано: підтвердження не отримано.\n')
    with pytest.raises(RuntimeError, match='reached EOF'):
        probe.consent_observation(tmp_path, 'case', answer, support, declined=declined)


def test_decline_requires_actual_declined_branch_and_exact_retained_input(tmp_path):
    answer = b'NO\r\n\r\n'
    retained(tmp_path, answer, 'Введіть YES: Скасовано. Наявні файли збережено.\n')
    result = probe.consent_observation(tmp_path, 'case', answer, support, declined=True)
    assert result == {'input': {'bytes': len(answer), 'sha256': hashlib.sha256(answer).hexdigest()},
                      'outcome': 'NO_DECLINED'}
    (tmp_path / 'case.stdin').write_bytes(b'XX\r\n\r\n')
    with pytest.raises(RuntimeError, match='exact requested bytes'):
        probe.consent_observation(tmp_path, 'case', answer, support, declined=True)


def test_successful_process_without_decline_message_is_not_decline_evidence(tmp_path):
    retained(tmp_path, b'NO\r\n', 'Process ended normally.\n')
    with pytest.raises(RuntimeError, match='ordinary declined-consent branch'):
        probe.consent_observation(tmp_path, 'case', b'NO\r\n', support, declined=True)


def test_yes_cannot_be_qualified_by_a_declined_or_receiptless_process(tmp_path):
    answer = b'YES\r\n'
    retained(tmp_path, answer, 'Скасовано. Наявні файли збережено.\n')
    with pytest.raises(RuntimeError, match='YES input was cancelled'):
        probe.consent_observation(tmp_path, 'case', answer, support, declined=False)
    with pytest.raises(RuntimeError, match='installation is not confirmed'):
        probe.required_receipt(tmp_path / 'absent-receipt.json', support)


@pytest.mark.parametrize('unsafe', ['& other', '| other', '< other', '> other', '^name',
                                   '%TEMP%', '!TEMP!', '"name', '(name)', 'line\nnext'])
@pytest.mark.parametrize('position', [1, 2])
def test_controlled_paths_cannot_change_shell_actions(unsafe, position):
    values = [r'C:\Windows\System32\cmd.exe', r'D:\Встановлення Україна', r'D:\Докази\case.stdin']
    values[position] = 'D:\\' + unsafe
    with pytest.raises(ValueError, match='unsafe shell syntax'):
        probe.setup_command(*values)


def test_non_cmd_executable_cannot_receive_shell_redirection():
    with pytest.raises(ValueError, match='explicit Windows CMD'):
        probe.setup_command(r'C:\Windows\powershell.exe', r'D:\output', r'D:\case.stdin')


def test_ukrainian_spaced_paths_keep_redirection_outside_quoted_values():
    output = r'D:\Перевірка програми\Installed Україна'
    incoming = r'D:\Збережені докази\accepted-setup.stdin'
    encoded = subprocess.list2cmdline(probe.setup_command(
        r'C:\Windows\System32\cmd.exe', output, incoming))
    assert '/d /v:off /c .\\SetupOnThisPC.cmd ' in encoded
    assert '--output "' + output + '" < "' + incoming + '"' in encoded
    assert encoded.count(' < ') == 1 and '\\"' not in encoded
