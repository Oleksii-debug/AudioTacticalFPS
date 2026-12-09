"""Reproduce real retained-TXT capture with default budgets; no engine/network."""
import argparse
import json
from pathlib import Path
import platform
import sqlite3
import subprocess
import sys
import tempfile
import time

parser = argparse.ArgumentParser()
parser.add_argument('checkout', type=Path)
parser.add_argument('--pages', type=int, default=330)
args = parser.parse_args()
root = args.checkout.resolve()
product = root / 'carr-library'
sys.path[:0] = [str(product / 'src'), str(product)]
from carr_library.application import LibraryApp
from carr_library.audio import jobs
from carr_library.reader.book_source import capture_source, validate_source

print(json.dumps(dict(phase='runtime', python=platform.python_version(),
    platform=platform.system(), sqlite=sqlite3.sqlite_version,
    source_head=subprocess.check_output(['git', '-C', str(root), 'rev-parse', 'HEAD'], text=True).strip())), flush=True)
with tempfile.TemporaryDirectory() as name:
    app = LibraryApp(Path(name) / 'library')
    workspace = app.create_workspace('Synthetic performance')
    raw = '\f'.join('Page ' + str(i) + '. ' + 'sample text ' * 500
                    for i in range(args.pages))
    book = app.add_text(workspace, str(args.pages) + ' pages', raw, language='en')
    assert book['state'] == 'complete', book
    print(json.dumps(dict(phase='imported', pages=args.pages, input_bytes=len(raw.encode()),
        selected_characters=len(raw) + args.pages - 1)), flush=True)
    actual = jobs.sha256_file
    reads = []

    def measured(path, **options):
        if Path(path).parent == app.assets_dir:
            reads.append(Path(path).stat().st_size)
        return actual(path, **options)

    jobs.sha256_file = measured
    started = time.monotonic()
    try:
        captured = capture_source(app, workspace, book['edition'])
        outcome = dict(state='complete', text_characters=len(captured['text']))
    except Exception as error:
        outcome = dict(state='failed', error_type=type(error).__name__, error=str(error))
    finally:
        jobs.sha256_file = actual
    result = dict(phase='capture', pages=args.pages, input_bytes=len(raw.encode()),
        repeated_full_hashes=len(reads), total_hashed_bytes=sum(reads),
        elapsed_seconds=time.monotonic() - started, **outcome)
    print(json.dumps(result), flush=True)
    if outcome['state'] != 'complete':
        raise SystemExit(1)
    reads.clear()
    jobs.sha256_file = measured
    started = time.monotonic()
    try:
        validated = validate_source(app, captured['text'], captured['source_anchor'],
                                    captured['source_metadata'])
        assert validated == captured
    finally:
        jobs.sha256_file = actual
    print(json.dumps(dict(phase='validate', pages=args.pages, state='complete',
        repeated_full_hashes=len(reads), total_hashed_bytes=sum(reads),
        elapsed_seconds=time.monotonic() - started)), flush=True)
