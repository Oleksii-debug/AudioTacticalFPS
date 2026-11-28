"""Desktop launcher and installed-package diagnostic entrypoint."""
import argparse
from contextlib import contextmanager
from dataclasses import asdict
import json
from pathlib import Path
import sqlite3
import sys
import threading
from tempfile import TemporaryDirectory


def self_test():
    """Exercise real SQLite and retained originals without touching user data."""
    from .application import LibraryApp
    with TemporaryDirectory(prefix='research-library-check-') as temp:
        app = LibraryApp(Path(temp) / 'library')
        first = app.create_workspace('Synthetic research')
        second = app.create_workspace('Separate research')
        collection = app.create_collection(first, 'Transport')
        topic = app.create_topic(first, 'Railways')
        text = 'Railway transport connected industrial cities.\r\nЗалізниця з’єднувала міста.'
        imported = app.add_text(first, 'Synthetic source', text, authors=('Test author',),
                                collections=(collection,))
        if imported['state'] != 'complete':
            raise RuntimeError('Import did not complete.')
        hit, = app.search(first, 'Railway transport', collection=collection)
        if app.copy(first, hit.ref, hit.revision, 'quote') != 'Railway transport':
            raise RuntimeError('Exact quotation check failed.')
        if app.search(second, 'Railway transport'):
            raise RuntimeError('Workspace isolation failed.')
        evidence = app.save_hit(first, topic, hit.ref, hit.revision, 'A separate test note.')
        reopened = LibraryApp(app.root)
        saved, = reopened.evidence(first, topic)
        if saved.evidence_id != evidence or 'A separate test note.' not in reopened.export_topic(first, topic):
            raise RuntimeError('Saved research did not survive reopening.')
        from .research.academic_library import AcademicLibrary
        with reopened.write(first) as db:
            references = AcademicLibrary(db, first)
            reference = references.create(title='Synthetic academic reference',
                authors=('Synthetic researcher',), year='2026', reading_status='reading',
                priority='high', progress=25, tags=('Installation check',),
                edition_id=imported['edition'])
        with reopened.read(first) as db:
            references = AcademicLibrary(db, first)
            if references.list(status='reading') != (reference,):
                raise RuntimeError('Academic reading-list check failed.')
            if 'Synthetic academic reference' not in references.export(format='ris'):
                raise RuntimeError('Academic bibliography export check failed.')
        backup = Path(temp) / 'backup'
        checksum = app.backup(backup)
        from .library_backup import restore_backup
        restored = Path(temp) / 'restored'
        restore_backup(backup, restored, expected_manifest_sha256=checksum)
        recovered = LibraryApp(restored)
        if recovered.evidence(first, topic)[0].anchor.quote != hit.quote:
            raise RuntimeError('Backup quotation check failed.')
        with recovered.read(first) as db:
            if AcademicLibrary(db, first).get(reference.id) != reference:
                raise RuntimeError('Academic reference backup check failed.')
        return {'status': 'PASS', 'checks': ['original import', 'scoped search', 'exact quotation',
            'workspace isolation', 'saved research', 'reopen persistence', 'academic reading list',
            'bibliography export', 'backup and restore'],
            'native_gui': 'NOT_RUN', 'windows_nvda': 'NOT_RUN'}


@contextmanager
def _semantic_cancellation():
    """Keep Ctrl+C with this bounded invocation and restore the prior handler."""
    import signal
    stopped = threading.Event()
    main_thread = threading.current_thread() is threading.main_thread()
    if main_thread:
        previous = signal.signal(signal.SIGINT, lambda number, frame: stopped.set())
    try:
        yield stopped.is_set
    finally:
        if main_thread:
            signal.signal(signal.SIGINT, previous)


def _run_semantic_operation(app, args):
    """Expose the one existing corpus owner without accepting partial search."""
    from .operations import ResourceCancelled
    workspace, = args.workspaces
    options = {name: getattr(args, name) for name in
               ('collection', 'title', 'author', 'language', 'edition')}
    with _semantic_cancellation() as cancelled:
        try:
            if args.semantic_index_status:
                status = app.semantic_index_status(workspace, cancelled=cancelled, **options)
                report = status.to_dict()
                exit_code = 0
            elif args.index_semantic:
                if app.semantic_ranker is None:
                    raise RuntimeError('Building the semantic index requires the verified local model. '
                                       + app.semantic_notice)
                status = app.index_semantic(workspace, cancelled=cancelled, **options,
                    batch_windows=args.index_batch_windows, max_batches=args.index_max_batches,
                    timeout=args.index_timeout)
                report = status.to_dict()
                # A committed batch checkpoint is resumable, not a complete index.
                exit_code = 0 if status.complete else 3
            else:
                if app.semantic_ranker is None:
                    raise RuntimeError('Indexed search requires the verified local model. '
                                       + app.semantic_notice)
                if not 1 <= args.limit_per_library <= 10000:
                    raise ValueError('Indexed --limit-per-library must be from 1 to 10000.')
                notices = []
                page = app.search_indexed(workspace, args.search, **options,
                    limit=args.limit_per_library, result_mode=args.result_mode,
                    timeout=args.search_timeout if args.search_timeout is not None else 60.0,
                    cancelled=cancelled, on_status=notices.append)
                report = {'query': args.search, 'mode': 'indexed', 'workspace': workspace,
                    'generation': page.generation, 'indexed_windows': page.indexed_windows,
                    'requested_limit': page.requested_limit, 'scope_editions': page.scope_editions,
                    'scanned_segments': page.scanned_segments, 'next_cursor': None,
                    'ordering': page.ordering, 'notices': notices,
                    'results': [asdict(hit) for hit in page.results]}
                exit_code = 0
            if cancelled():
                raise InterruptedError('Semantic operation cancelled; committed index batches remain resumable.')
        except (TimeoutError, InterruptedError, ResourceCancelled):
            if not cancelled():
                raise
            print('Research Library: Semantic operation cancelled. Build or resume the index '
                  'with the same library and filters to continue.', file=sys.stderr)
            return 130
        # Keep exact decoded Unicode through isolated Windows console encodings.
        print(json.dumps(report, ensure_ascii=True, allow_nan=False, indent=2))
        return exit_code


from .installation_lease import installed_entrypoint


@installed_entrypoint(allow_bootstrap_self_test=True)
def main(argv=None):
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments and arguments[0] == 'books':
        from .audio.book_cli import main as books_main
        return books_main(arguments[1:])
    if arguments and arguments[0] == 'backup-repository':
        from .incremental_backup_cli import main as repository_main
        return repository_main(arguments[1:])
    if arguments and arguments[0] == 'sync':
        from .sync.cli import main as sync_main
        return sync_main(arguments[1:])
    if arguments and arguments[0] == 'operations':
        from .operations_cli import main as operations_main
        return operations_main(arguments[1:])
    if arguments and arguments[0] == 'transcription':
        from .transcription_cli import main as transcription_main
        return transcription_main(arguments[1:])
    if arguments and arguments[0] == 'translation':
        from .translation_cli import main as translation_main
        return translation_main(arguments[1:])
    if arguments and arguments[0] == 'assistant':
        from .assistant.cli import main as assistant_main
        return assistant_main(arguments[1:])
    if arguments and arguments[0] == 'import-large':
        from .large_import_cli import main as large_main
        return large_main(arguments[1:])
    if arguments and arguments[0] == 'import-text':
        from .streamed_import_cli import main as streamed_main
        return streamed_main(arguments[1:])
    from . import __version__
    parser = argparse.ArgumentParser(description='Resonance — offline libraries, reading and audio')
    parser.add_argument('--version', action='version', version=__version__)
    parser.add_argument('--data-dir', type=Path, help='Private persistent data directory')
    parser.add_argument('--update-configuration', type=Path,
                        help='Explicit independently provisioned external update-host configuration')
    parser.add_argument('--update-configuration-sha256',
                        help='Configuration SHA256 obtained independently from the selected file')
    parser.add_argument('--self-test', action='store_true', help='Check an isolated synthetic library and exit')
    parser.add_argument('--model-dir', type=Path, help='Verified local MiniLM model directory')
    parser.add_argument('--model-manifest', type=Path, help='Pinned model manifest outside the model directory')
    parser.add_argument('--backup', type=Path, help='Back up all local libraries to a new directory')
    parser.add_argument('--backup-capacity-profile', choices=('large-source-v1',),
                        help='Explicit larger complete-backup budget; ordinary limits remain the default')
    parser.add_argument('--restore', type=Path, help='Restore a backup to a new --data-dir')
    parser.add_argument('--manifest-sha256', help='Previously recorded backup manifest checksum')
    ocr = parser.add_mutually_exclusive_group()
    ocr.add_argument('--list-ocr-models', action='store_true',
                     help='List the pinned official OCR catalogue; never downloads models')
    ocr.add_argument('--install-ocr-models', type=Path, metavar='FOLDER',
                     help='Verify and install selected OCR models from a local offline folder')
    ocr.add_argument('--verify-ocr-models', metavar='LANGUAGES',
                     help='Verify installed selected models, for example eng+ukr+script/Latin')
    parser.add_argument('--ocr-profile', choices=('fast', 'best'),
                        help='Pinned Fast or Best model family for OCR model operations')
    parser.add_argument('--ocr-model-store', type=Path,
                        help='Absolute local OCR model-store folder')
    parser.add_argument('--ocr-model', action='append', default=[],
                        help='Model identifier for offline installation; repeat for mixed languages')
    parser.add_argument('--ocr-all-models', action='store_true',
                        help='Explicitly install the complete selected profile from the local folder')
    parser.add_argument('--ocr-model-search', default='',
                        help='Filter --list-ocr-models by language, script or model identifier')
    research = parser.add_mutually_exclusive_group()
    research.add_argument('--document-formats', action='store_true',
                          help='Print supported import formats and fidelity limits without opening a library')
    research.add_argument('--list-libraries', action='store_true',
                          help='Print active library names and stable IDs as JSON, without opening the desktop')
    research.add_argument('--search', metavar='TEXT',
                          help='Search explicitly selected libraries and print source excerpts as JSON')
    research.add_argument('--semantic-index-status', action='store_true',
                          help='Report the durable semantic index for one selected library and its filters')
    research.add_argument('--index-semantic', action='store_true',
                          help='Build or resume the durable semantic index for one selected library and its filters')
    from .acquisition.cli import add_arguments, validate_arguments
    add_arguments(parser, research)
    parser.add_argument('--workspace', action='append', dest='workspaces',
                        help='Library ID for search or indexing; indexed operations require exactly one')
    parser.add_argument('--collection', help='Collection ID for semantic index status, build, or indexed search')
    parser.add_argument('--index-batch-windows', type=int, default=128,
                        help='Source windows per durable semantic-index batch')
    parser.add_argument('--index-max-batches', type=int, default=10000,
                        help='Maximum batches in this invocation, up to 1000000; incomplete checkpoints return exit 3')
    parser.add_argument('--index-timeout', type=float, default=3600.0,
                        help='Cooperative build/resume deadline in seconds, at most 86400')
    parser.add_argument('--search-mode', choices=('phrase', 'word', 'terms', 'thematic', 'semantic', 'indexed'),
                        default='phrase', help='Retrieval method for --search')
    parser.add_argument('--result-mode', choices=('short', 'thematic'), default='short',
                        help='Short quotations or contiguous thematic excerpts')
    parser.add_argument('--title', help='Source title filter for --search')
    parser.add_argument('--author', help='Source author filter for --search')
    parser.add_argument('--language', help='Exact language code filter for --search')
    parser.add_argument('--edition', help='Exact edition filter for --search')
    parser.add_argument('--limit-per-library', type=int, default=20,
                        help='Maximum results per library: 1 to 100, or 1 to 10000 for indexed search')
    parser.add_argument('--search-pages', action='store_true',
                        help='Use bounded resumable source pages, including scopes larger than 500 editions/20 libraries')
    parser.add_argument('--search-cursor',
                        help='Resume an exact --search-pages continuation with the same query and library selection')
    parser.add_argument('--search-page-sources', type=int, default=500,
                        help='Maximum source segments inspected per library page, 1 to 20000')
    parser.add_argument('--search-library-budget', type=int, default=20,
                        help='Maximum selected libraries inspected per request, 1 to 20')
    parser.add_argument('--search-timeout', type=float,
                        help='Cooperative seconds per request; paged and indexed search permit up to 3600')
    from .audio_cli import add_audio_arguments, audio_requested, validate_audio_arguments, run_audio
    add_audio_arguments(parser)
    args = parser.parse_args(arguments)
    if (args.update_configuration is None) != (args.update_configuration_sha256 is None):
        parser.error('An update configuration requires its independently supplied SHA256.')
    if args.backup_capacity_profile is not None and args.backup is None:
        parser.error('--backup-capacity-profile requires --backup.')
    ocr_operation = (args.list_ocr_models or args.install_ocr_models is not None
                     or args.verify_ocr_models is not None)
    operations = (args.self_test, bool(args.backup), bool(args.restore), args.document_formats,
                  args.list_libraries, args.search is not None, args.semantic_index_status,
                  args.index_semantic, args.lookup_doi is not None,
                  audio_requested(args), ocr_operation)
    if sum(bool(operation) for operation in operations) > 1:
        parser.error('Choose one operation: desktop, self-test, backup, restore, document formats, list libraries, search, semantic index status/build, DOI lookup, audio, or OCR models.')
    validate_audio_arguments(args, parser)
    validate_arguments(parser, args)
    if (args.search_pages or args.search_cursor is not None or args.search_timeout is not None
            or args.search_page_sources != 500 or args.search_library_budget != 20) and args.search is None:
        parser.error('Search continuation/budget options require --search and --workspace.')
    if (args.ocr_model or args.ocr_all_models) and not args.install_ocr_models:
        parser.error('--ocr-model and --ocr-all-models require --install-ocr-models.')
    if args.ocr_all_models and args.ocr_model:
        parser.error('Choose explicit --ocr-model entries or --ocr-all-models, not both.')
    if args.ocr_model_search and not args.list_ocr_models:
        parser.error('--ocr-model-search requires --list-ocr-models.')
    if args.ocr_model_store and not ocr_operation:
        parser.error('--ocr-model-store requires an OCR model operation.')
    if args.ocr_profile and not ocr_operation:
        parser.error('--ocr-profile requires an OCR model operation.')
    args.ocr_profile = args.ocr_profile or 'fast'
    if args.search is not None and not args.workspaces:
        parser.error('--search requires at least one --workspace; use --list-libraries to find its ID.')
    indexed_operation = (args.semantic_index_status or args.index_semantic or
                         (args.search is not None and args.search_mode == 'indexed'))
    if indexed_operation and (not args.workspaces or len(args.workspaces) != 1):
        parser.error('Semantic index operations require exactly one --workspace.')
    if args.workspaces and args.search is None and args.lookup_doi is None and not indexed_operation:
        parser.error('--workspace is used with --search, --lookup-doi, or a semantic index operation.')
    if args.collection is not None and not indexed_operation:
        parser.error('--collection requires a semantic index operation.')
    if not args.index_semantic and (args.index_batch_windows != 128 or
            args.index_max_batches != 10000 or args.index_timeout != 3600.0):
        parser.error('Index build budgets require --index-semantic.')
    if args.index_semantic and (not 1 <= args.index_batch_windows <= 512 or
            not 1 <= args.index_max_batches <= 1000000 or not 0 < args.index_timeout <= 86400.0):
        parser.error('Use 1–512 windows, 1–1000000 batches, and a finite index deadline of at most 86400 seconds.')
    if args.search_mode == 'indexed' and args.search_timeout is not None and not 0 < args.search_timeout <= 3600.0:
        parser.error('Indexed search requires a finite deadline of at most 3600 seconds.')
    if args.search_mode == 'indexed' and args.search is None:
        parser.error('--search-mode indexed requires --search.')
    if args.search_mode == 'indexed' and (args.search_pages or args.search_cursor is not None or
            args.search_page_sources != 500 or args.search_library_budget != 20):
        parser.error('Indexed search ranks the complete selected scope and does not accept source-page cursors or budgets.')
    native_handle = None
    try:
        if args.document_formats:
            from .extract.document_formats import supported_formats_text
            print(supported_formats_text())
            return 0
        from .native_runtime import activate_bundled_runtime
        native_handle = activate_bundled_runtime()
        if audio_requested(args):
            return run_audio(args)
        if ocr_operation:
            from .extract.model_catalog import models, profile_provenance
            from .extract.ocr_model_store import OcrModelStore
            store = OcrModelStore(args.ocr_model_store)
            if args.list_ocr_models:
                installed = set(store.available(args.ocr_profile))
                entries = models(args.ocr_profile, args.ocr_model_search)
                result = {**profile_provenance(args.ocr_profile),
                          'network_access': False,
                          'models': [{**asdict(model), 'installed': model.identifier in installed,
                                      'source_url': model.download_url} for model in entries],
                          'total_bytes': sum(model.size for model in entries)}
            elif args.install_ocr_models:
                selected = ([m.identifier for m in models(args.ocr_profile)]
                            if args.ocr_all_models else args.ocr_model)
                if not selected:
                    parser.error('Choose one or more --ocr-model entries, or --ocr-all-models.')
                result = asdict(store.install(args.ocr_profile, args.install_ocr_models, selected))
            else:
                result = store.select(args.ocr_profile, args.verify_ocr_models).fingerprint()
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.self_test:
            print(json.dumps(self_test(), ensure_ascii=False))
            return 0
        if args.restore:
            if not args.data_dir or not args.manifest_sha256:
                parser.error('--restore requires a new --data-dir and --manifest-sha256')
            from .library_backup import restore_backup
            restore_backup(args.restore, args.data_dir, expected_manifest_sha256=args.manifest_sha256)
            print('Backup restored. Open the new data directory to continue.')
            return 0
        location_notice = ''
        if args.data_dir is None:
            from platformdirs import user_data_path
            from .preferences import selected_directory
            default = user_data_path('Universal Research Library', appauthor=False, roaming=False)
            try:
                selected = selected_directory()
                if selected is not None and not (selected / 'library.sqlite').is_file():
                    location_notice = 'The last library folder is unavailable. Use Library, Open existing library folder to locate it.'
                    selected = None
                args.data_dir = selected or default
            except (OSError, ValueError) as exc:
                location_notice = f'Could not read the last library location: {exc}. Use Library, Open existing library folder.'
                args.data_dir = default
        from .application import LibraryApp
        ranker = None
        model_notice = ''
        if args.model_dir or args.model_manifest:
            if not args.model_dir or not args.model_manifest:
                parser.error('Supply both --model-dir and --model-manifest')
            try:
                from .semantic import OfflineSemanticRanker
                ranker = OfflineSemanticRanker(args.model_dir, args.model_manifest)
            except (ImportError, ValueError, RuntimeError, OSError) as exc:
                model_notice = f'Local semantic model unavailable: {exc}. Literal and thematic keyword search remain available.'
        app = LibraryApp(args.data_dir, semantic_ranker=ranker)
        app.semantic_notice = ' '.join(filter(None, (location_notice, model_notice)))
        if indexed_operation:
            return _run_semantic_operation(app, args)
        if args.lookup_doi is not None:
            from .acquisition.cli import run
            return run(app, args)
        if args.list_libraries:
            print(json.dumps([asdict(row) for row in app.workspaces()], ensure_ascii=False, indent=2))
            return 0
        if args.search is not None:
            from .search.federated import FederatedSearch
            notices = []
            service = FederatedSearch(app)
            options = dict(mode=args.search_mode, result_mode=args.result_mode, title=args.title,
                author=args.author, language=args.language, edition=args.edition,
                limit_per_library=args.limit_per_library, on_status=notices.append,
                timeout=args.search_timeout if args.search_timeout is not None else 60.0)
            page = None
            if args.search_pages or args.search_cursor is not None:
                page = service.search_page(args.workspaces, args.search, **options,
                    cursor=args.search_cursor, page_budget=args.search_page_sources,
                    library_budget=args.search_library_budget)
                session = page.session
            else:
                session = service.search(args.workspaces, args.search, **options)
            report = {'query': session.query, 'mode': session.mode,
                'limit_per_library': session.limit_per_library,
                'ordering': 'Selected libraries in selection order; relevance is local to each library.',
                'notices': [*([app.semantic_notice] if app.semantic_notice else []), *notices],
                'libraries': [{'id': group.workspace, 'name': group.library_name,
                               'results': [asdict(hit.result) for hit in group.hits]}
                              for group in session.groups]}
            if page is not None:
                report.update(next_cursor=page.next_cursor, complete=page.complete,
                    selected_libraries=page.selected_libraries,
                    scanned_libraries=page.scanned_libraries,
                    scanned_segments=page.scanned_segments,
                    ordering='Selected libraries in order; source windows in edition/segment order; '
                             'relevance is local to each bounded window.')
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0
        if args.backup:
            checksum = app.backup(args.backup, capacity_profile=args.backup_capacity_profile)
            print(f'Backup complete. Keep this manifest checksum separately: {checksum}')
            return 0
        try:
            import wx
        except ImportError as exc:
            raise RuntimeError('The desktop components are missing. Run the supplied installer or install the desktop extra.') from exc
        from .ui.desktop_app import DesktopFrame
        from .preferences import remember_directory
        desktop = wx.App(False)
        frame = DesktopFrame(app, remember_data_dir=remember_directory)
        if args.update_configuration is not None:
            try:
                from .security.controller import configured_update_controller
                frame.trust_controller = configured_update_controller(args.update_configuration,
                    args.update_configuration_sha256, app)
            except (ValueError, RuntimeError, OSError, ImportError) as error:
                frame.report('Updates are unavailable for this explicit configuration: ' + str(error)
                             + '\nReading, saving, export, backup and recovery remain available.')
        from .ui.trust_status import run_update_aware_desktop
        run_update_aware_desktop(desktop, frame)
        return 0
    except (ValueError, RuntimeError, OSError, sqlite3.Error) as exc:
        print(f'Research Library: {exc}', file=sys.stderr)
        return 1
    finally:
        if native_handle is not None:
            native_handle.close()


if __name__ == '__main__':
    raise SystemExit(main())
