"""Desktop launcher and installed-package diagnostic entrypoint.

CLI JSON uses ASCII escapes so redirected legacy Windows pipes preserve every
Unicode value after decoding, independently of the console's active code page.
"""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sqlite3
import sys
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
    parser.add_argument('--ui-language', choices=('en', 'uk'),
                        help='Desktop language for this launch; otherwise use the saved choice')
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
    from .acquisition.cli import add_arguments, validate_arguments
    add_arguments(parser, research)
    parser.add_argument('--workspace', action='append', dest='workspaces',
                        help='Library ID for --search; repeat to include another library')
    parser.add_argument('--search-mode', choices=('phrase', 'word', 'terms', 'thematic', 'semantic'),
                        default='phrase', help='Retrieval method for --search')
    parser.add_argument('--result-mode', choices=('short', 'thematic'), default='short',
                        help='Short quotations or contiguous thematic excerpts')
    parser.add_argument('--title', help='Source title filter for --search')
    parser.add_argument('--author', help='Source author filter for --search')
    parser.add_argument('--language', help='Exact language code filter for --search')
    parser.add_argument('--edition', help='Exact edition filter for --search')
    parser.add_argument('--edition-id', help='Stable source edition ID within one --workspace for --search')
    parser.add_argument('--limit-per-library', type=int, default=20,
                        help='Maximum results from each selected library, 1 to 100')
    parser.add_argument('--search-pages', action='store_true',
                        help='Use bounded resumable source pages, including scopes larger than 500 editions/20 libraries')
    parser.add_argument('--search-cursor',
                        help='Resume an exact --search-pages continuation with the same query and library selection')
    parser.add_argument('--search-page-sources', type=int, default=500,
                        help='Maximum source segments inspected per library page, 1 to 20000')
    parser.add_argument('--search-library-budget', type=int, default=20,
                        help='Maximum selected libraries inspected per request, 1 to 20')
    parser.add_argument('--search-timeout', type=float,
                        help='Cooperative seconds per request; paged search permits up to 3600')
    from .audio_cli import add_audio_arguments, audio_requested, validate_audio_arguments, run_audio
    add_audio_arguments(parser)
    args = parser.parse_args(arguments)
    if args.backup_capacity_profile is not None and args.backup is None:
        parser.error('--backup-capacity-profile requires --backup.')
    ocr_operation = (args.list_ocr_models or args.install_ocr_models is not None
                     or args.verify_ocr_models is not None)
    operations = (args.self_test, bool(args.backup), bool(args.restore), args.document_formats,
                  args.list_libraries, args.search is not None, args.lookup_doi is not None,
                  args.lookup_isbn is not None,
                  audio_requested(args), ocr_operation)
    if sum(bool(operation) for operation in operations) > 1:
        parser.error('Choose one operation: desktop, self-test, backup, restore, document formats, list libraries, search, DOI or ISBN lookup, audio, or OCR models.')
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
    if args.edition_id is not None and (args.search is None or not args.workspaces
                                      or len(set(args.workspaces)) != 1):
        parser.error('--edition-id requires --search and exactly one --workspace.')
    if args.workspaces and args.search is None and args.lookup_doi is None and args.lookup_isbn is None:
        parser.error('--workspace is used with --search, --lookup-doi or --lookup-isbn.')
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
            print(json.dumps(result, ensure_ascii=True, indent=2))
            return 0
        if args.self_test:
            print(json.dumps(self_test(), ensure_ascii=True))
            return 0
        if args.restore:
            if not args.data_dir or not args.manifest_sha256:
                parser.error('--restore requires a new --data-dir and --manifest-sha256')
            from .library_backup import restore_backup
            restore_backup(args.restore, args.data_dir, expected_manifest_sha256=args.manifest_sha256)
            print('Backup restored. Open the new data directory to continue.')
            return 0
        # Retain both desktop captions until the saved/one-launch language is
        # known. Headless results keep their existing English diagnostics and
        # must not read or change the desktop language preference.
        startup_notices = []
        if args.data_dir is None:
            from platformdirs import user_data_path
            from .preferences import selected_directory
            default = user_data_path('Universal Research Library', appauthor=False, roaming=False)
            try:
                selected = selected_directory()
                if selected is not None and not (selected / 'library.sqlite').is_file():
                    if any(operations):
                        raise ValueError('The saved library folder is unavailable.')
                    startup_notices.append((
                        'The last library folder is unavailable. Use Library, Open existing library folder to locate it.',
                        'Папка останньої бібліотеки недоступна. Щоб знайти її, виберіть «Бібліотека», '
                        'потім «Відкрити папку наявної бібліотеки».'))
                    selected = None
                args.data_dir = selected or default
            except (OSError, ValueError) as exc:
                if any(operations):
                    raise ValueError('Could not open the saved library location: '
                                     + str(exc) + ' Use --data-dir to choose the intended library.') from exc
                startup_notices.append((
                    f'Could not read the last library location: {exc}. Use Library, Open existing library folder.',
                    f'Не вдалося прочитати розташування останньої бібліотеки: {exc}. '
                    'Виберіть «Бібліотека», потім «Відкрити папку наявної бібліотеки».'))
                args.data_dir = default
        if args.backup and not (args.data_dir / 'library.sqlite').is_file():
            raise ValueError('The backup source library is unavailable. '
                             'Use --data-dir to choose an existing library.')
        from .application import LibraryApp
        ranker = None
        if args.model_dir or args.model_manifest:
            if not args.model_dir or not args.model_manifest:
                parser.error('Supply both --model-dir and --model-manifest')
            try:
                from .semantic import OfflineSemanticRanker
                ranker = OfflineSemanticRanker(args.model_dir, args.model_manifest)
            except (ImportError, ValueError, RuntimeError, OSError) as exc:
                startup_notices.append((
                    f'Local semantic model unavailable: {exc}. Literal and thematic keyword search remain available.',
                    f'Локальна семантична модель недоступна: {exc}. '
                    'Точний і тематичний пошук за ключовими словами залишаються доступними.'))
        app = LibraryApp(args.data_dir, semantic_ranker=ranker)
        app.semantic_notice = ' '.join(notice[0] for notice in startup_notices)
        if args.lookup_doi is not None or args.lookup_isbn is not None:
            from .acquisition.cli import run
            return run(app, args)
        if args.list_libraries:
            print(json.dumps([asdict(row) for row in app.workspaces()], ensure_ascii=True, indent=2))
            return 0
        if args.search is not None:
            from .search.federated import FederatedSearch
            notices = []
            service = FederatedSearch(app)
            options = dict(mode=args.search_mode, result_mode=args.result_mode, title=args.title,
                author=args.author, language=args.language, edition=args.edition,
                limit_per_library=args.limit_per_library, on_status=notices.append,
                timeout=args.search_timeout if args.search_timeout is not None else 60.0)
            if args.edition_id is not None:
                options['edition_id'] = args.edition_id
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
            print(json.dumps(report, ensure_ascii=True, indent=2))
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
        from .preferences import (remember_directory, remember_interface_language,
                                  selected_interface_language)
        language = args.ui_language
        if language is None:
            try:
                language = selected_interface_language() or 'en'
            except (OSError, ValueError, RuntimeError) as exc:
                language = 'en'
                notice = ('Could not read the interface language: ' + str(exc)
                          + '. Choose Options, Interface language to save a new choice.')
                startup_notices.append((notice, notice))
        app.semantic_notice = ' '.join(notice[1 if language == 'uk' else 0]
                                      for notice in startup_notices)
        desktop = wx.App(False)
        frame = DesktopFrame(app, remember_data_dir=remember_directory,
                             ui_language=language, remember_ui_language=remember_interface_language)
        frame.Show()
        desktop.MainLoop()
        return 0
    except (ValueError, RuntimeError, OSError, sqlite3.Error) as exc:
        print(f'Research Library: {exc}', file=sys.stderr)
        return 1
    finally:
        if native_handle is not None:
            native_handle.close()


if __name__ == '__main__':
    raise SystemExit(main())
