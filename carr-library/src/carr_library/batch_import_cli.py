"""Run an existing saved import batch through its current owned worker."""
import argparse
import json
import math
from pathlib import Path
import re
import sqlite3


def main(arguments=None):
    parser = argparse.ArgumentParser(prog='carr_library import-batch', allow_abbrev=False,
        description='Run a saved import plan without changing its source profile or request IDs.')
    parser.add_argument('--data-dir', type=Path, required=True,
                        help='Existing private library directory')
    parser.add_argument('--workspace', required=True, help='Existing selected library ID')
    parser.add_argument('--batch', required=True, help='Saved import batch ID')
    parser.add_argument('--retry-failed', action='store_true',
                        help='Explicitly retry failed or independently reviewed saved requests')
    parser.add_argument('--atomic-txt-group', action='store_true',
                        help='Opt in to bounded atomic groups for a saved original-TXT plan; '
                             'at most 1000 requests and 64 MiB of original bytes per group. '
                             'Saved per-source fragment limits can reduce the group size.')
    parser.add_argument('--timeout', type=float, default=120,
                        help='Seconds per owned worker: 0.1–7200, or at most 600 for atomic groups; '
                             'the saved source profile may impose a lower limit (default 120)')
    args = parser.parse_args(arguments)
    if (not args.workspace.strip() or len(args.workspace) > 200
            or re.fullmatch('[0-9a-f]{32}', args.batch) is None):
        parser.error('Choose an existing library ID and a saved 32-character import batch ID.')
    if (not math.isfinite(args.timeout) or not 0.1 <= args.timeout <= 7200
            or args.atomic_txt_group and args.timeout > 600):
        parser.error('Choose a finite worker allowance within the selected import mode.')
    if not (args.data_dir / 'library.sqlite').is_file():
        parser.error('Choose an existing library directory; this command does not create one.')
    from .application import open_existing_library
    from .ingest.group_policy import AtomicImportGroup
    try:
        app = open_existing_library(args.data_dir)
        try:
            options = {'atomic_group': AtomicImportGroup()} if args.atomic_txt_group else {}
            result = app.run_import_batch(args.workspace, args.batch,
                timeout=args.timeout, retry_failed=args.retry_failed, **options)
        finally:
            if app.close_search() is not True:
                raise RuntimeError('The current library search owner did not close.')
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0 if result.get('state') == 'complete' else 2
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        print(json.dumps(dict(state='failed', message=str(exc)), ensure_ascii=False, sort_keys=True))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
