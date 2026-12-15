"""Real Windows executable sharing checks, separate from portable guard cases."""
import os
from pathlib import Path
import shutil
import subprocess

import pytest
from carr_library.audio import music_binary


@pytest.fixture
def binary(tmp_path):
    p = tmp_path / 'ffmpeg.exe'
    p.write_bytes(b'local executable test bytes' * 4096)
    return p


@pytest.mark.skipif(os.name != 'nt', reason='Requires actual Windows sharing semantics')
def test_native_windows_guard_blocks_write_rename_and_allows_execute(tmp_path):
    from carr_library.audio.runtime import resolve_ffmpeg
    executable = resolve_ffmpeg()
    if not executable:
        pytest.skip('Requires installed local FFmpeg.')
    # Copy only to an isolated local test directory; never mutate the installation.
    binary = tmp_path / Path(executable).name
    shutil.copy2(executable, binary)
    replacement = tmp_path / 'replacement.exe'
    shutil.copy2(binary, replacement)
    with music_binary.music_binary_guard(binary, cancelled=lambda: False) as (_, check, finish):
        with pytest.raises(OSError):
            with binary.open('r+b'):
                pass
        with pytest.raises(OSError):
            os.replace(replacement, binary)
        check()
        subprocess.run([str(binary), '-version'], capture_output=True, check=True, timeout=15)
        check()
        finish()
    # The handle must be released, including the final checked close.
    with binary.open('r+b'):
        pass
    os.replace(replacement, binary)


@pytest.mark.skipif(os.name != 'nt', reason='Requires actual Windows sharing semantics')
def test_native_windows_existing_writer_is_rejected(binary):
    with binary.open('r+b'):
        with pytest.raises(OSError):
            with music_binary.music_binary_guard(binary, cancelled=lambda: False):
                pytest.fail('A concurrent writer must prevent opening the executable lease')
