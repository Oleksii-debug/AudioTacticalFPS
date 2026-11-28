"""Explicit selected-scope index preparation and retrieval using LibraryApp."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sqlite3
import sys


def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Prepare a resumable selected-scope index or query a completed generation.')
    parser.add_argument('--data-dir', type=Path, required=True,
                        help='Existing local library directory')
    parser.add_argument('--workspace', help='One exact active library ID for prepare/query')
    parser.add_argument('--collection', help='Exact active collection in that library')
    parser.add_argument('--title', help='Current literal title filter')
    parser.add_argument('--author', help='Current literal author filter')
    parser.add_argument('--language', help='Exact language filter')
    parser.add_argument('--edition', help='Exact edition filter')
    parser.add_argument('--model-dir', type=Path, help='Already installed approved local MiniLM bundle')
    parser.add_argument('--model-manifest', type=Path, help='Its independently pinned manifest')
    parser.add_argument('--timeout', type=float, default=60.0,
                        help='One bounded checkpoint or query, greater than zero and at most 60 seconds')
    commands = parser.add_subparsers(dest='operation', required=True)
    prepare = commands.add_parser('prepare', help='Commit one source checkpoint; repeat to resume')
    prepare.add_argument('--semantic', action='store_true',
                         help='Include the explicitly installed approved model and native vector runtime')
    prepare.add_argument('--page-budget', type=int, default=32, help='At most 500 whole source pages')
    prepare.add_argument('--character-budget', type=int, default=5_000_000,
                         help='At most 5000000 raw characters in this checkpoint')
    prepare.add_argument('--generation', help='Require the exact generation from the previous checkpoint')
    query = commands.add_parser('query', help='Query a complete and freshly authorized scope')
    query.add_argument('text')
    query.add_argument('--mode', choices=('thematic', 'semantic'), default='thematic')
    query.add_argument('--limit', type=int, default=100, help='Results on this page, 1 to 100')
    query.add_argument('--candidate-limit', type=int, default=2048,
                       help='Semantic lexical/vector pool size, 1 to 2048; never caps thematic continuation')
    query.add_argument('--cursor', help='Exact continuation for unchanged scope/query/ranking options')
    query.add_argument('--result-mode', choices=('short', 'thematic'), default='short')
    reset = commands.add_parser('reset', help='Explicitly clear known derived indexes for the entire data folder')
    reset.add_argument('--confirm', action='store_true', help='Confirm removal of all derived search indexes only')
    args = parser.parse_args(argv)
    if args.operation != 'reset' and not args.workspace:
        parser.error('prepare and query require exactly one --workspace.')
    if args.operation == 'reset':
        if not args.confirm:
            parser.error('reset requires --confirm; it clears derived indexes for every library in this data folder.')
        if any((args.workspace, args.collection, args.title, args.author, args.language,
                args.edition, args.model_dir, args.model_manifest)):
            parser.error('reset targets the entire data folder; workspace/filter/model options do not apply.')
    if (args.model_dir is None) != (args.model_manifest is None):
        parser.error('Supply both --model-dir and --model-manifest.')
    native_handle = None
    try:
        from .audio.jobs import checked_directory, regular_file
        from .native_runtime import activate_bundled_runtime
        root = checked_directory(args.data_dir)
        regular_file(root / 'library.sqlite')
        native_handle = activate_bundled_runtime()
        ranker = None
        if args.model_dir is not None:
            from .semantic import OfflineSemanticRanker
            ranker = OfflineSemanticRanker(args.model_dir, args.model_manifest)
        from .application import LibraryApp
        app = LibraryApp(root, semantic_ranker=ranker)
        filters = dict(collection=args.collection, title=args.title, author=args.author,
                       language=args.language, edition=args.edition)
        if args.operation == 'reset':
            result = app.reset_search_indexes(timeout=args.timeout)
            report = dict(operation='reset', status=result.status, **asdict(result))
        elif args.operation == 'prepare':
            status = app.index_search_scope(args.workspace, semantic=args.semantic,
                **filters, timeout=args.timeout, page_budget=args.page_budget,
                character_budget=args.character_budget, expected_generation=args.generation)
            report = dict(operation='prepare', status=status.status, **asdict(status))
            report['continuation'] = ('complete' if status.complete else
                'Repeat prepare with the same filters and --generation to continue committed work.')
        else:
            page = app.search_indexed_page(args.workspace, args.text, mode=args.mode,
                **filters, timeout=args.timeout, limit=args.limit,
                candidate_limit=args.candidate_limit, cursor=args.cursor,
                result_mode=args.result_mode)
            report = dict(operation='query', workspace=args.workspace, query=args.text,
                mode=args.mode, complete=page.complete, **asdict(page))
            report['quotation_handles'] = 'Session-local; a later process must search and reauthorize again.'
        # ASCII escapes preserve exact decoded source text on redirected Windows
        # consoles whose default encoding cannot represent that text.
        print(json.dumps(report, ensure_ascii=True, indent=2, allow_nan=False))
        return 0
    except (ValueError, RuntimeError, OSError, sqlite3.Error, ImportError) as error:
        print('Selected-scope search: ' + str(error), file=sys.stderr)
        return 1
    finally:
        if native_handle is not None:
            native_handle.close()


if __name__ == '__main__':
    raise SystemExit(main())
