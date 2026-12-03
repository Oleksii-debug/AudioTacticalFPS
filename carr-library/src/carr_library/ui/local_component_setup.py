"""Launch shipped, verified optional-component setup from the installed desktop.

The helpers display their exact acquisition plan and require explicit consent.
This module starts neither a model nor a downloader itself. The installation
manifest is a consistency check, not a publisher-signature assertion.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
import subprocess
import sys

from ..audio.jobs import verified_reader
from ..installation_lease import plain
from ..native_checks import _manifest


_QWEN_INPUTS = (
    'tools/qwen-setup/setup_local_model.py',
    'tools/qwen-setup/source-lock.json',
    'tools/qwen-setup/LLAMA_LICENSE.txt',
    'tools/qwen-setup/LLVM_LICENSE.txt',
    'tools/qwen-setup/QWEN_LICENSE.txt',
    'tools/qwen-setup/QWEN_MODEL_CARD.md',
)
_COMPONENTS = {
    'local_model_setup': _QWEN_INPUTS,
    'local_model_start': _QWEN_INPUTS,
    'audio': (
        'tools/audio-setup/setup_local_audio.py',
        'tools/audio-setup/prepare_ffmpeg_runtime.py',
        'tools/audio-setup/audio-runtime/source-lock.json',
    ),
    'musicgen': (
        'tools/musicgen-setup/setup_local_musicgen.py',
        'tools/musicgen-setup/source-lock.json',
        'tools/musicgen-setup/TRANSFORMERS_LICENSE.txt',
        'tools/musicgen-setup/MUSICGEN_MODEL_CARD.md',
    ),
    'ukrainian_voices': (
        'tools/ukrainian-voices/setup_ukrainian_voices.py',
        'tools/ukrainian-voices/prepare_piper_voice.py',
        'tools/ukrainian-voices/piper-windows.lock.json',
    ),
}
_MAX_HELPER_BYTES = 1024 * 1024


def _installed_root():
    if sys.platform != 'win32':
        raise RuntimeError('This setup is available in the installed Windows application.')
    environment = Path(sys.prefix).absolute()
    if environment.name.casefold() != '.venv':
        raise RuntimeError('Install the application before opening local component setup.')
    plain(environment, directory=True)
    plain(environment / '.installation-complete')
    executable = environment / 'Scripts' / 'python.exe'
    plain(executable)
    return environment.parent, executable


def _verified_helper(root, name, inventory):
    expected = inventory.get(name)
    if expected is None:
        raise ValueError('This installation does not include the requested setup helper. Install the current application package.')
    path = root.joinpath(*name.split('/'))
    info = plain(path)
    if not 0 < info.st_size <= _MAX_HELPER_BYTES:
        raise ValueError('A local setup helper exceeds its byte budget.')
    with verified_reader(path) as stream:
        raw = stream.read(_MAX_HELPER_BYTES + 1)
    if len(raw) != info.st_size or hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError('A local setup helper changed. Repair the application before continuing.')
    return path


def launch_component_setup(component, *, library_root=None, ui_language=None):
    """Open one fixed setup program in a readable console without a shell."""
    if component not in _COMPONENTS:
        raise ValueError('Choose a supported local component.')
    if ui_language is not None and (component != 'audio' or type(ui_language) is not str
                                    or ui_language not in ('en', 'uk')):
        raise ValueError('Choose English or Ukrainian for audio setup.')
    if component in ('ukrainian_voices', 'musicgen'):
        if library_root is None:
            raise ValueError('Open the library that will receive the Ukrainian voices.'
                             if component == 'ukrainian_voices' else
                             'Open the library that will receive the MusicGen profile.')
        library = Path(library_root)
        if (not library.is_absolute() or '..' in library.parts
                or str(library).startswith(('\\\\', '//'))):
            raise ValueError('Choose an absolute local library folder.')
        plain(library, directory=True)
    elif library_root is not None:
        raise ValueError('This component command does not select or change a library.')
    root, executable = _installed_root()
    plain(root / 'bundle-manifest.json')
    inventory = _manifest(root)['files']
    helpers = [_verified_helper(root, name, inventory) for name in _COMPONENTS[component]]
    action = '--start-interactive' if component == 'local_model_start' else '--interactive'
    command = [str(executable), '-I', '-B', '-X', 'utf8', str(helpers[0]), action]
    if component == 'audio':
        command.append('--activate')
        if ui_language is not None:
            command.extend(('--language', ui_language))
    elif component in ('ukrainian_voices', 'musicgen'):
        command.extend(('--library', str(library)))
    command.append('--pause')
    return subprocess.Popen(
        command, cwd=str(root), shell=False, close_fds=True,
        creationflags=getattr(subprocess, 'CREATE_NEW_CONSOLE', 0x00000010),
    )
