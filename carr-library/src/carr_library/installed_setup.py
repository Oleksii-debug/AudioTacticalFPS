"""Open the fixed shipped voice setup from the running Windows installation.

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


class SetupUnavailable(RuntimeError):
    """A missing or changed shipped setup must never become executable input."""


def _running_installation():
    environment = Path(sys.prefix)
    if sys.platform != 'win32' or not environment.is_absolute() or environment.name.casefold() != '.venv':
        raise SetupUnavailable(NOT_INSTALLED)
    root = environment.parent
    # Discover only this interpreter's installed layout. CWD, PATH, user files
    # and CARR_PROGRAM_DIR are never execution authority for this command.
    if (Path(sys.executable) != environment / 'Scripts/python.exe'
            or Path(sys.base_prefix) != root / 'runtime'
            or not Path(__file__).absolute().is_relative_to(environment / 'Lib/site-packages')):
        raise SetupUnavailable(NOT_INSTALLED)
    plain(environment, directory=True)
    plain(Path(sys.executable))
    plain(environment / '.installation-complete')
    return root, environment


def _setup_inventory(root, manifest):
    prefix = SETUP_DIRECTORY + '/'
    selected = {name: digest for name, digest in manifest['files'].items()
                if name == LAUNCHER or name.startswith(prefix)}
    if not REQUIRED <= selected.keys():
        raise SetupUnavailable(NOT_INSTALLED)
    if len(selected) > MAX_SETUP_FILES:
        raise ValueError('The shipped setup exceeds its file limit.')
    directory = checked_directory(root / SETUP_DIRECTORY)
    actual, entries = {LAUNCHER}, 0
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


def open_ukrainian_voice_setup(opener):
    """Verify fixed shipped files, then use the ordinary native file opener.

    The parent application and the existing setup both hold the standard
    installation lease. Held file readers also deny Windows writes/renames
    during verification and dispatch. No command text or arguments are built.
    """
    if not callable(opener):
        raise TypeError('Use the native application opener.')
    try:
        root, environment = _running_installation()
        with application_lease(prefix=environment), ExitStack() as held:
            manifest_path = root / 'bundle-manifest.json'
            plain(manifest_path)
            held.enter_context(verified_reader(manifest_path))
            inventory = _setup_inventory(root, _manifest(root))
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
            launcher = root / LAUNCHER
            if not opener(str(launcher)):
                raise SetupUnavailable(NOT_OPENED)
            return launcher
    except SetupUnavailable:
        raise
    except (OSError, ValueError, RuntimeError) as error:
        raise SetupUnavailable(NOT_VERIFIED) from error
