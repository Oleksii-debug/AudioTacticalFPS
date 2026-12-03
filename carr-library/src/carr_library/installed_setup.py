"""Open fixed shipped setup commands from the running Windows installation.

This is a handoff to the existing interactive setup, not an engine registry or
an installer. The setup retains its own explicit consent and application lease.
"""
from contextlib import ExitStack
from hashlib import sha256
import os
from pathlib import Path
import sys

from .audio.jobs import checked_directory, verified_reader
from .installation_lease import application_lease, plain
from .native_checks import _manifest


LAUNCHER = 'SetupUkrainianVoices.cmd'
SETUP_DIRECTORY = 'tools/piper-setup'
REQUIRED = frozenset((LAUNCHER, SETUP_DIRECTORY + '/setup_local_piper.py',
                      SETUP_DIRECTORY + '/prepare_native_runtime.py',
                      SETUP_DIRECTORY + '/native-runtime/source-lock.json',
                      SETUP_DIRECTORY + '/native-runtime/pe-compatibility.json',
                      SETUP_DIRECTORY + '/native-runtime/README.txt'))
MAX_SETUP_FILES = 128
MAX_SETUP_BYTES = 8 * 1024**2
NOT_INSTALLED = ('Ukrainian voice setup is not installed with this copy. '
                 'Install the Windows desktop package to use this command.')
NOT_VERIFIED = ('Ukrainian voice setup could not be verified. '
                'Repair this installation and try again.')
NOT_OPENED = 'Windows could not open Ukrainian voice setup. Check this installation and try again.'

MODEL_SETUP_LAUNCHER = 'SetupLocalModel.cmd'
MODEL_START_LAUNCHER = 'StartLocalModel.cmd'
MODEL_DIRECTORY = 'tools/qwen-setup'
MODEL_REQUIRED = frozenset((MODEL_SETUP_LAUNCHER, MODEL_START_LAUNCHER,
    MODEL_DIRECTORY + '/setup_local_model.py', MODEL_DIRECTORY + '/source-lock.json',
    MODEL_DIRECTORY + '/LLAMA_LICENSE.txt', MODEL_DIRECTORY + '/LLVM_LICENSE.txt',
    MODEL_DIRECTORY + '/QWEN_LICENSE.txt', MODEL_DIRECTORY + '/QWEN_MODEL_CARD.md'))
MODEL_NOT_INSTALLED = ('Local model tools are not installed with this copy. '
                       'Install the Windows desktop package to use this command.')
MODEL_NOT_VERIFIED = ('Local model tools could not be verified. '
                      'Repair this installation and try again.')
MODEL_NOT_OPENED = 'Windows could not open the local model command. Check this installation and try again.'

QWEN3_SETUP_LAUNCHER = 'SetupLocalTranslation.cmd'
QWEN3_START_LAUNCHER = 'StartLocalTranslation.cmd'
QWEN3_DIRECTORY = 'tools/qwen3-setup'
QWEN3_REQUIRED = frozenset((QWEN3_SETUP_LAUNCHER, QWEN3_START_LAUNCHER,
    QWEN3_DIRECTORY + '/setup_local_qwen3.py', QWEN3_DIRECTORY + '/source-lock.json',
    QWEN3_DIRECTORY + '/LLAMA_LICENSE.txt', QWEN3_DIRECTORY + '/LLVM_LICENSE.txt',
    QWEN3_DIRECTORY + '/QWEN3_LICENSE.txt', QWEN3_DIRECTORY + '/QWEN3_MODEL_CARD.md'))
QWEN3_NOT_INSTALLED = ('Qwen3 translation tools are not installed with this copy. '
                       'Install the Windows desktop package to use this command.')
QWEN3_NOT_VERIFIED = ('Qwen3 translation tools could not be verified. '
                      'Repair this installation and try again.')
QWEN3_NOT_OPENED = 'Windows could not open Qwen3 translation. Check this installation and try again.'

AUDIO_LAUNCHER = 'SetupLocalAudio.cmd'
AUDIO_DIRECTORY = 'tools/audio-setup'
AUDIO_REQUIRED = frozenset((AUDIO_LAUNCHER,
    AUDIO_DIRECTORY + '/setup_local_audio.py', AUDIO_DIRECTORY + '/prepare_ffmpeg_runtime.py',
    AUDIO_DIRECTORY + '/audio-runtime/source-lock.json'))
AUDIO_NOT_INSTALLED = ('Local audio setup is not installed with this copy. '
                       'Install the Windows desktop package to use this command.')
AUDIO_NOT_VERIFIED = ('Local audio setup could not be verified. '
                      'Repair this installation and try again.')
AUDIO_NOT_OPENED = 'Windows could not open local audio setup. Check this installation and try again.'


class SetupUnavailable(RuntimeError):
    """A missing or changed shipped setup must never become executable input."""


def _running_installation(not_installed=NOT_INSTALLED):
    environment = Path(sys.prefix)
    if sys.platform != 'win32' or not environment.is_absolute() or environment.name.casefold() != '.venv':
        raise SetupUnavailable(not_installed)
    root = environment.parent
    # Discover only this interpreter's installed layout. CWD, PATH, user files
    # and CARR_PROGRAM_DIR are never execution authority for this command.
    if (Path(sys.executable) != environment / 'Scripts/python.exe'
            or Path(sys.base_prefix) != root / 'runtime'
            or not Path(__file__).absolute().is_relative_to(environment / 'Lib/site-packages')):
        raise SetupUnavailable(not_installed)
    plain(environment, directory=True)
    plain(Path(sys.executable))
    plain(environment / '.installation-complete')
    return root, environment


def _setup_inventory(root, manifest, *, setup_directory=SETUP_DIRECTORY,
                     launchers=(LAUNCHER,), required=REQUIRED, not_installed=NOT_INSTALLED):
    prefix = setup_directory + '/'
    selected = {name: digest for name, digest in manifest['files'].items()
                if name in launchers or name.startswith(prefix)}
    if not required <= selected.keys():
        raise SetupUnavailable(not_installed)
    if len(selected) > MAX_SETUP_FILES:
        raise ValueError('The shipped setup exceeds its file limit.')
    directory = checked_directory(root / setup_directory)
    actual, entries = set(launchers), 0
    for parent, directories, filenames in os.walk(directory, followlinks=False):
        entries += len(directories) + len(filenames)
        if entries > 2 * MAX_SETUP_FILES:
            raise ValueError('The shipped setup exceeds its path limit.')
        for name in directories:
            checked_directory(Path(parent) / name)
        for name in filenames:
            path = Path(parent) / name
            plain(path)
            actual.add(path.relative_to(root).as_posix())
    if actual != selected.keys():
        raise ValueError('The shipped setup inventory changed.')
    return selected


def _open_setup(opener, *, launcher, setup_directory, launchers, required,
                not_installed, not_verified, not_opened):
    """Verify fixed shipped files, then use the ordinary native file opener.

    The parent application and the existing setup both hold the standard
    installation lease. Held file readers also deny Windows writes/renames
    during verification and dispatch. No command text or arguments are built.
    """
    if not callable(opener):
        raise TypeError('Use the native application opener.')
    try:
        root, environment = _running_installation(not_installed)
        with application_lease(prefix=environment), ExitStack() as held:
            manifest_path = root / 'bundle-manifest.json'
            plain(manifest_path)
            held.enter_context(verified_reader(manifest_path))
            inventory = _setup_inventory(root, _manifest(root), setup_directory=setup_directory,
                launchers=launchers, required=required, not_installed=not_installed)
            remaining = MAX_SETUP_BYTES
            for name, expected in sorted(inventory.items()):
                path = root / name
                info = plain(path)
                if not 0 < info.st_size <= remaining:
                    raise ValueError('The shipped setup exceeds its byte limit.')
                stream = held.enter_context(verified_reader(path))
                raw = stream.read(info.st_size + 1)
                if len(raw) != info.st_size or sha256(raw).hexdigest() != expected:
                    raise ValueError('The shipped setup differs from its manifest.')
                remaining -= info.st_size
            path = root / launcher
            if not opener(str(path)):
                raise SetupUnavailable(not_opened)
            return path
    except SetupUnavailable:
        raise
    except (OSError, ValueError, RuntimeError) as error:
        raise SetupUnavailable(not_verified) from error


def open_ukrainian_voice_setup(opener):
    """Hand off only to the verified, shipped Ukrainian voice setup."""
    return _open_setup(opener, launcher=LAUNCHER, setup_directory=SETUP_DIRECTORY,
        launchers=(LAUNCHER,), required=REQUIRED, not_installed=NOT_INSTALLED,
        not_verified=NOT_VERIFIED, not_opened=NOT_OPENED)


def open_local_model_setup(opener):
    """Open fixed interactive setup; consent and registration remain separate."""
    return _open_setup(opener, launcher=MODEL_SETUP_LAUNCHER, setup_directory=MODEL_DIRECTORY,
        launchers=(MODEL_SETUP_LAUNCHER, MODEL_START_LAUNCHER), required=MODEL_REQUIRED,
        not_installed=MODEL_NOT_INSTALLED, not_verified=MODEL_NOT_VERIFIED, not_opened=MODEL_NOT_OPENED)


def open_local_model_start(opener):
    """Open fixed interactive start; the helper chooses and owns its runtime."""
    return _open_setup(opener, launcher=MODEL_START_LAUNCHER, setup_directory=MODEL_DIRECTORY,
        launchers=(MODEL_SETUP_LAUNCHER, MODEL_START_LAUNCHER), required=MODEL_REQUIRED,
        not_installed=MODEL_NOT_INSTALLED, not_verified=MODEL_NOT_VERIFIED, not_opened=MODEL_NOT_OPENED)


def open_local_audio_setup(opener):
    """Open the fixed FFmpeg setup; download consent and selection stay explicit."""
    return _open_setup(opener, launcher=AUDIO_LAUNCHER, setup_directory=AUDIO_DIRECTORY,
        launchers=(AUDIO_LAUNCHER,), required=AUDIO_REQUIRED, not_installed=AUDIO_NOT_INSTALLED,
        not_verified=AUDIO_NOT_VERIFIED, not_opened=AUDIO_NOT_OPENED)



def open_local_translation_setup(opener):
    """Open only the verified Qwen3 setup from this running installation."""
    return _open_setup(opener, launcher=QWEN3_SETUP_LAUNCHER, setup_directory=QWEN3_DIRECTORY,
        launchers=(QWEN3_SETUP_LAUNCHER, QWEN3_START_LAUNCHER), required=QWEN3_REQUIRED,
        not_installed=QWEN3_NOT_INSTALLED, not_verified=QWEN3_NOT_VERIFIED, not_opened=QWEN3_NOT_OPENED)


def open_local_translation_start(opener):
    """Open the fixed Qwen3 start; the helper verifies and owns its runtime."""
    return _open_setup(opener, launcher=QWEN3_START_LAUNCHER, setup_directory=QWEN3_DIRECTORY,
        launchers=(QWEN3_SETUP_LAUNCHER, QWEN3_START_LAUNCHER), required=QWEN3_REQUIRED,
        not_installed=QWEN3_NOT_INSTALLED, not_verified=QWEN3_NOT_VERIFIED, not_opened=QWEN3_NOT_OPENED)
