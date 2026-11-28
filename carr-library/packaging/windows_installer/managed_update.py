"""Explicit entry for an independently configured external managed update host.

Run this trusted, retained host with: python -I -B -X utf8 managed_update.py ...
Install its carr_library dependencies in that external interpreter. The sibling
maintenance.py and its fixed helper files belong to that same reviewed host.
No selected repository, installed cached helper or downloaded file supplies code.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
import sys


def main(argv=None):
    if not sys.flags.isolated or not sys.flags.utf8_mode:
        raise RuntimeError('Use the trusted external interpreter with -I -B -X utf8.')
    from carr_library.installation_lease import plain
    from carr_library.security.__main__ import main as client_main
    source = Path(__file__).absolute().with_name('maintenance.py')
    plain(Path(__file__).absolute())
    plain(source)
    spec = importlib.util.spec_from_file_location('_resonance_external_managed_maintenance', source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return client_main(argv, maintenance=module)


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (ValueError, RuntimeError, OSError):
        print('The external managed update host is unavailable. Use its retained trusted runtime and helper files.',
              file=sys.stderr)
        raise SystemExit(2)
