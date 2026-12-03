"""Actual installed import, MiniLM, quotation, DOCX and backup/restore acceptance.

All originals are synthetic. No application services, inference engine, worker,
storage or exporter are replaced. CLI children use the installed Python -I -B.
The native GUI and existing strict suites are separate workflow stages.
"""
from argparse import ArgumentParser
from hashlib import sha256
import importlib.metadata
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from time import monotonic

def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', required=True, type=Path)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--work', required=True, type=Path)
    parser.add_argument('--evidence', required=True, type=Path)
    args = parser.parse_args()
    bundle, source = args.bundle.resolve(strict=True), args.source.resolve(strict=True)
    evidence = args.evidence.resolve(strict=True)
    report = {'status': 'RUNNING', 'source_commit': args.source_commit,
              'checks': [], 'cli': [], 'native_gui': 'SEPARATE_WORKFLOW_STAGE',
              'nvda': 'NOT_RUN', 'harness_sha256': sha256(Path(__file__).read_bytes()).hexdigest()}
    report_path = evidence / 'installed-research.json'
    def save():
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    def require(value, name):
        if not value:
            raise AssertionError(name)
        report['checks'].append(name)
        save()
    handle = None
    try:
        require(sys.platform == 'win32' and sys.flags.isolated and sys.dont_write_bytecode,
                'native Windows isolated interpreter without bytecode writes')
        require(Path(sys.executable).resolve(strict=True) == (bundle / '.venv/Scripts/python.exe').resolve(strict=True),
                'interpreter belongs to this installed bundle')
        require((bundle / '.venv/.installation-complete').is_file(), 'production installation completed')
        require(re.fullmatch('[0-9a-f]{40}', args.source_commit) is not None, 'immutable source identity')
        require(subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=source, text=True, timeout=15).strip()
                == args.source_commit, 'checkout matches qualified source')
        import carr_library
        package = Path(carr_library.__file__).resolve(strict=True).parent
        require(package.is_relative_to(bundle / '.venv') and not package.is_relative_to(source),
                'application imports from installed site-packages')
        from carr_library.native_runtime import activate_bundled_runtime
        handle = activate_bundled_runtime(bundle_root=bundle)
        bundle_manifest = json.loads((bundle / 'bundle-manifest.json').read_bytes())
        expected_supplement = bundle_manifest.get('bundled_native_runtime', False)
        require(type(expected_supplement) is bool and (handle is not None) == expected_supplement,
                'native activation matches the exact installed profile')
        report['bundled_native_runtime'] = expected_supplement
        from carr_library.application import LibraryApp
        from carr_library.semantic import APPROVED_MANIFEST, OfflineSemanticRanker, verify_model_bundle
        from carr_library.research.export_file import capture_export_destination, write_binary_export, write_export
        from docx import Document
        model, manifest = bundle / 'models/minilm', bundle / 'models/minilm-manifest.json'
        verify_model_bundle(model, manifest)
        require(json.loads(manifest.read_bytes()) == APPROVED_MANIFEST, 'installed model is the approved immutable MiniLM')
        work = args.work.absolute()
        work.mkdir(parents=True, exist_ok=False)
        inputs = work / 'originals'
        inputs.mkdir()
        library, restored = work / 'library', work / 'restored'
        app = LibraryApp(library)
        workspace = app.create_workspace('Installed synthetic research')
        topic = app.create_topic(workspace, 'Railway evidence')
        originals = {
            'railway.txt': 'Залізниця з’єднувала промислові міста.',
            'botany.txt': 'Botanists studied flowers in a garden.',
        }
        def cli(label, *arguments):
            command = [sys.executable, '-I', '-B', '-X', 'utf8', '-m', 'carr_library', *map(str, arguments)]
            env = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith(('PYTHON', 'PIP_'))}
            env.update(PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1', CARR_PROGRAM_DIR=str(bundle))
            started = monotonic()
            result = subprocess.run(command, cwd=work, env=env, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, timeout=240, check=False)
            (evidence / (label + '.stdout.txt')).write_bytes(result.stdout)
            (evidence / (label + '.stderr.txt')).write_bytes(result.stderr)
            report['cli'].append({'label': label, 'command': command, 'exit_code': result.returncode,
                                  'seconds': monotonic() - started,
                                  'stdout_sha256': sha256(result.stdout).hexdigest(),
                                  'stderr_sha256': sha256(result.stderr).hexdigest()})
            save()
            require(result.returncode == 0, label + ' completed through the real installed CLI')
            return result.stdout.decode('utf-8')
        imported = {}
        for name, raw in originals.items():
            path = inputs / name
            path.write_bytes(raw.encode('utf-8'))
            item = json.loads(cli('import-' + path.stem, 'import-text', '--data-dir', library,
                '--workspace', workspace, '--file', path, '--max-mib', '1',
                '--title', 'Synthetic ' + path.stem))
            require(item['state'] == 'complete', name + ' actual owned import completed')
            require(app.assets.resolve(item['asset']).read_bytes() == path.read_bytes(),
                    name + ' retained original bytes are exact')
            imported[name] = item
        require(not (library / 'semantic-cache').exists(), 'first semantic CLI starts without a prior embedding cache')
        query = 'How did trains link manufacturing towns?'
        result = json.loads(cli('semantic-search', '--data-dir', library,
            '--model-dir', model, '--model-manifest', manifest,
            '--search', query, '--workspace', workspace, '--search-mode', 'semantic'))
        rows = result['libraries'][0]['results']
        selected = [row for row in rows if row['edition_id'] == imported['railway.txt']['edition']]
        require(result['mode'] == 'semantic' and not result['notices'] and len(selected) == 1,
                'real MiniLM CLI search returns the selected railway source without fallback')
        report['cli_semantic_candidate_count'] = len(rows)
        raw = originals['railway.txt']
        require(selected[0]['quote'] == raw and selected[0]['verified'] is True and 'MiniLM' in selected[0]['reason'],
                'cross-language CLI result preserves the exact Ukrainian original')
        # The CLI model process has exited. This actual model is loaded afterward.
        ranker = OfflineSemanticRanker(model, manifest)
        app = LibraryApp(library, semantic_ranker=ranker)
        notices = []
        hits = app.search(workspace, query, mode='semantic', on_status=notices.append)
        hit, = (value for value in hits if value.edition_id == imported['railway.txt']['edition'])
        report['application_semantic_candidate_count'] = len(hits)
        require(not notices and hit.verified and hit.quote == raw and 'MiniLM' in hit.reason,
                'installed public application returns the same semantic source')
        page, = app.context(workspace, hit.ref, hit.revision).pages
        require(page.raw_text == raw and raw[page.anchor.start:page.anchor.end] == hit.quote,
                'fresh context binds quotation to exact original offsets')
        require(app.copy(workspace, hit.ref, hit.revision, 'quote') == raw,
                'copy returns original source bytes as text')
        note = 'Separate researcher note; never part of the original quotation.'
        saved_id = app.save_hit(workspace, topic, hit.ref, hit.revision, note)
        app.set_evidence_tags(workspace, topic, saved_id, ('Synthetic acceptance',))
        saved, = app.evidence(workspace, topic)
        require(saved.anchor.quote == raw and saved.note == note, 'saved quotation and research note remain separate')
        payload = app.export_topic(workspace, topic, format='docx')
        target = evidence / 'installed-research.docx'
        approval = capture_export_destination(target, private_root=library)
        receipt = write_binary_export(target, payload, private_root=library, approval=approval)
        require(receipt.path == target and target.read_bytes() == payload, 'actual document writer publishes complete DOCX')
        paragraphs = [p.text for p in Document(target).paragraphs]
        require(raw in paragraphs and any(note in text for text in paragraphs),
                'independent DOCX reader recovers exact quotation and separate note')
        bibliography = app.export_bibliography(workspace, format='csl-json')
        bibliography_path = evidence / 'installed-bibliography.json'
        write_export(bibliography_path, bibliography, private_root=library, require_absent=True)
        require(len(json.loads(bibliography)) == 2, 'bibliography contains both distinct imported sources')
        reopened = LibraryApp(library)
        require(reopened.evidence(workspace, topic) == (saved,), 'saved research survives an application reopen')
        checksum_output = cli('complete-backup', '--data-dir', library, '--backup', work / 'backup')
        checksum = re.search(r': ([0-9a-f]{64})\s*$', checksum_output)
        require(checksum is not None, 'CLI backup returns its durable manifest checksum')
        checksum = checksum.group(1)
        cli('complete-restore', '--data-dir', restored, '--restore', work / 'backup',
            '--manifest-sha256', checksum)
        recovered = LibraryApp(restored)
        require(recovered.evidence(workspace, topic) == (saved,), 'restored library retains exact historical evidence')
        require(recovered.evidence_tags(workspace, topic, saved_id) == ('Synthetic acceptance',),
                'restored research tags remain attached')
        require(json.loads(recovered.export_bibliography(workspace)) == json.loads(bibliography),
                'restored bibliography is unchanged')
        restored_payload = recovered.export_topic(workspace, topic, format='docx')
        restored_target = evidence / 'restored-research.docx'
        write_binary_export(restored_target, restored_payload, private_root=restored, require_absent=True)
        require([p.text for p in Document(restored_target).paragraphs] == paragraphs,
                'restored research independently exports the same document contents')
        for name, item in imported.items():
            expected = originals[name].encode('utf-8')
            require((inputs / name).read_bytes() == expected
                    and app.assets.resolve(item['asset']).read_bytes() == expected
                    and recovered.assets.resolve(item['asset']).read_bytes() == expected,
                    name + ' original is unchanged before and after backup/restore')
        with sqlite3.connect(recovered.database) as database:
            require(database.execute('PRAGMA integrity_check').fetchone()[0] == 'ok',
                    'restored SQLite passes its real integrity check')
        origins = {}
        for name, module in tuple(sys.modules.items()):
            if name != 'carr_library' and not name.startswith('carr_library.'):
                continue
            filename = getattr(module, '__file__', None)
            if filename is None:
                continue
            actual = Path(filename).resolve(strict=True)
            relative = actual.relative_to(package)
            expected = source / 'src/carr_library' / relative
            digest = sha256(actual.read_bytes()).hexdigest()
            require(expected.is_file() and digest == sha256(expected.read_bytes()).hexdigest(),
                    'installed module matches exact source: ' + name)
            origins[name] = digest
        report.update(status='PASS', model=APPROVED_MANIFEST, model_processes='SEQUENTIAL',
            source_quote=raw, source_anchor={'start': page.anchor.start, 'end': page.anchor.end,
                'locator_kind': page.anchor.locator.kind, 'locator_index': page.anchor.locator.index,
                'revision': hit.revision, 'citation': hit.citation}, installed_modules=origins,
            backup_manifest_sha256=checksum, docx_sha256=sha256(target.read_bytes()).hexdigest(),
            restored_docx_sha256=sha256(restored_target.read_bytes()).hexdigest(),
            versions={name: importlib.metadata.version(name) for name in
                      ('universal-research-library', 'fastembed', 'onnxruntime', 'tokenizers', 'numpy', 'python-docx')})
    except Exception as error:
        report.update(status='FAIL', error=type(error).__name__ + ': ' + str(error))
        raise
    finally:
        if handle is not None:
            handle.close()
        save()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
