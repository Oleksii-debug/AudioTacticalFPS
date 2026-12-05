"""Exercise real fixture children with a CP1252 parent capture decoder on Linux.

This changes only Python's parent locale lookup; it is not a Windows run.
Run with PYTHONUTF8=0 and PYTHONIOENCODING=utf-8.
"""
import json
import locale
import subprocess
import sys
from unittest import mock

import pytest

if sys.flags.utf8_mode:
    raise SystemExit('Run this probe with PYTHONUTF8=0')
with mock.patch.object(locale, 'getencoding', return_value='cp1252'), \
     mock.patch.object(locale, 'getpreferredencoding', return_value='cp1252'):
    assert subprocess._text_encoding() == 'cp1252'
    print(json.dumps({
        'qualification': 'Linux real children with emulated CP1252 parent decoder',
        'platform': sys.platform,
        'python': sys.version,
        'utf8_mode': sys.flags.utf8_mode,
        'default_subprocess_encoding': subprocess._text_encoding(),
        'stdio_encoding': sys.stdout.encoding,
    }), flush=True)
    raise SystemExit(pytest.main(sys.argv[1:]))
