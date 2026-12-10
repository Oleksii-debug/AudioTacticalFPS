"""Actual Windows CMD-to-Python NO/YES transport, without any installation."""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import sys
import time

import pytest


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('native_online_input_qualification',
    ROOT / 'scripts/qualify_deferred_owner_setup.py')
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)
support = probe.load('native_online_input_support', ROOT / 'scripts/qualify_owner_setup_cmd.py')
builder = probe.load('native_online_input_delivery', ROOT / 'packaging/create_deferred_delivery.py')


@pytest.mark.parametrize('answer', ['NO', 'YES'])
def test_actual_owned_cmd_preserves_interactive_answer(tmp_path, answer):
    assert sys.platform == 'win32', 'This required module must execute on actual Windows; no skip.'
    from carr_library.audio import capture_process
    root = tmp_path / 'Розпаковано з пробілами'
    evidence = tmp_path / 'Збережені докази'
    root.mkdir()
    evidence.mkdir()
    script = root / 'read_input.py'
    script.write_text('import json\nvalue = input("CONSENT: ")\n'
                      'print("\\nRECEIVED=" + json.dumps(value), flush=True)\n', encoding='utf-8')
    batch = builder.entrypoint()
    executable = b'"%~dp0payload\\runtime\\python.exe"'
    original_script = b'"%~dp0setup_deferred_install.py"'
    invocations = [line for line in batch.splitlines(keepends=True)
                   if line.startswith(executable + b' ')]
    assert len(invocations) == 1 and invocations[0].count(original_script) == 1
    invocation = invocations[0]
    replacement = invocation.replace(executable, ('"' + sys.executable + '"').encode('utf-8'), 1)
    replacement = replacement.replace(original_script, b'"%~dp0read_input.py"', 1)
    # Keep the generated chcp, cd, guard, exit handling and pause byte-for-byte.
    # This inert file satisfies the guard; only the substituted host Python runs.
    sentinel = root / 'payload/runtime/python.exe'
    sentinel.parent.mkdir(parents=True)
    sentinel.write_bytes(b'Not executable: native input probe guard sentinel.\r\n')
    (root / 'SetupOnThisPC.cmd').write_bytes(batch.replace(invocation, replacement, 1))
    name = 'input-' + answer.lower()
    incoming = evidence / (name + '.stdin')
    expected = (answer + '\r\n\r\n').encode('ascii')
    command = probe.setup_command(Path(os.environ['SystemRoot']) / 'System32/cmd.exe',
                                  tmp_path / 'Невикористаний вихід', incoming)
    try:
        result = support.run_owned(command, root, evidence, name, 30, time.monotonic() + 40,
                                   capture_process, input_bytes=expected)
    finally:
        # Preserve bounded synthetic output in pytest failure diagnostics before
        # ci_check removes its owned temporary tree.
        for suffix in ('.stdout.log', '.stderr.log'):
            path = evidence / (name + suffix)
            if path.exists():
                with path.open('rb') as stream:
                    print(suffix + ': ' + repr(stream.read(4096)))
    assert result['status'] == 'PASS' and result['returncode'] == 0
    assert result['family_quiescent'] is True and result['pid'] is not None
    probe.verify_input(incoming, expected, support)
    raw = (evidence / (name + '.stdout.log')).read_text(encoding='utf-8')
    received = [line.partition('=')[2] for line in raw.splitlines() if line.startswith('RECEIVED=')]
    assert received == [json.dumps(answer)]
    assert 'EOFError' not in (evidence / (name + '.stderr.log')).read_text(encoding='utf-8')
