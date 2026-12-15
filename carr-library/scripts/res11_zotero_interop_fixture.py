#!/usr/bin/env python3
"""Prepare/verify a synthetic library exchanged with an actual pinned Zotero app.

This program cannot produce a passing receipt by itself. ``verify`` requires
the files emitted by Zotero's own translator/citation engine in the native
application, plus the upstream build provenance from the qualification job.
Bibliographic interchange never grants source-quotation or Word authority.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys


ZOTERO_COMMIT = '0bb71e3d9a14b5f1ccfe71c71f246c7b310de948'  # 10.0.10
TRANSLATORS_COMMIT = 'b8ffbf0fae5f4017ecf6250b95072e25ca7f6d5d'
TRANSLATORS = {
    'ris': ('32d59d2d-b65a-4da4-b0a3-bdd3cfb979e7', 'RIS.js'),
    'csl-json': ('bc03b4fe-436d-4a1f-ba59-de4d2d7a63f7', 'CSL JSON.js'),
}
PRIVATE_MARKERS = ('RESONANCE_PRIVATE_REFERENCE_NOTE_64229',
                   'RESONANCE_PRIVATE_RESEARCH_NOTE_64229')
FIELDS = ('title', 'authors', 'item_type', 'year', 'publisher', 'edition',
          'volume', 'doi', 'isbn', 'url', 'abstract')
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'carr-library' / 'src'), str(ROOT / 'carr-library')]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def git(path, *args):
    return subprocess.check_output(['git', '-C', str(path), *args], text=True).rstrip('\n')


def read_json(path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 2_000_000,
            f'Missing or invalid qualification file: {path.name}')
    return json.loads(path.read_text(encoding='utf-8'))


def write_json(path, value):
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write('\n')


def metadata(row):
    return {name: list(getattr(row, name)) if name == 'authors' else getattr(row, name)
            for name in FIELDS}


def safe_exports(directory):
    """The artifact directory contains synthetic data only and no private notes."""
    for path in directory.rglob('*'):
        if path.is_file() and path.suffix in ('.ris', '.json', '.txt', '.html'):
            data = path.read_bytes()
            require(len(data) <= 2_000_000, f'Unexpectedly large evidence: {path.name}')
            for marker in PRIVATE_MARKERS:
                require(marker.encode() not in data, f'Private note escaped in {path.name}')


def source_ledger(app, workspace, topic, controller):
    from carr_library.citations.anchors import format_citation
    result = []
    for saved in app.evidence(workspace, topic):
        anchor = saved.anchor
        reference, = [r for r in controller.list() if r.edition_id == anchor.identity.edition_id]
        require(saved.note == PRIVATE_MARKERS[1], 'The private research note changed')
        require(reference.notes == PRIVATE_MARKERS[0], 'The private reference note changed')
        source = app.assets.resolve(anchor.identity.asset_sha256)
        require(digest(source) == anchor.identity.asset_sha256, 'Retained original changed')
        result.append(dict(reference_id=reference.id, metadata=metadata(reference),
                           evidence_id=saved.evidence_id, anchor=asdict(anchor),
                           evidence_checksum=saved.checksum,
                           citation=format_citation(anchor)))
    return sorted(result, key=lambda row: row['metadata']['edition'])


def prepare(work):
    from carr_library.application import LibraryApp
    from carr_library.citations.bibliography_workbench import BibliographyWorkbench
    from carr_library.citations.documents import read_citation_docx
    from carr_library.ui.academic_library_dialog import AcademicController

    work.mkdir(parents=True, exist_ok=False)
    evidence = work / 'evidence'
    evidence.mkdir()
    app = LibraryApp(work / 'private-resonance')
    workspace = app.create_workspace('Synthetic Zotero interoperability')
    topic = app.create_topic(workspace, 'Exact quotation ledger')
    controller = AcademicController(app, workspace)
    title = 'Джерела дослідження / Research sources / Výskumné zdroje'
    authors = ('Коваль, Олена', 'Novák, Ján')
    for edition, year, isbn, phrase in (
            ('1', '2021', '9780306406157', 'Перше видання зберігає точну цитату.'),
            ('2', '2024', '9781861972712', 'Druhé vydanie zachováva presný citát.')):
        raw = f'Synthetic publication edition {edition}.\n{phrase}\nSeparate immutable source.\n'
        imported = app.add_text(workspace, title, raw, authors=authors, language='uk',
                                edition=edition, work_id='synthetic-shared-work',
                                edition_id=f'synthetic-edition-{edition}')
        require(imported['state'] == 'complete' and imported['verified'] is True,
                'Actual source import did not complete with verified text')
        row = controller.create(dict(title=title, authors=authors, year=year, item_type='book',
            publisher='Synthetic Research Press', edition=edition, volume='I', isbn=isbn,
            url=f'https://example.invalid/synthetic-source?edition={edition}',
            abstract=f'Synthetic bibliography metadata for edition {edition}.',
            edition_id=imported['edition'], notes=PRIVATE_MARKERS[0]))
        hit, = app.search(workspace, phrase, edition=edition)
        require(hit.verified and hit.quote == phrase and hit.edition_id == row.edition_id,
                'Exact citation resolved to the wrong edition')
        require(app.copy(workspace, hit.ref, hit.revision, 'quote') == phrase,
                'Ordinary citation copying changed source text')
        app.save_hit(workspace, topic, hit.ref, hit.revision, note=PRIVATE_MARKERS[1])

    ledger = source_ledger(app, workspace, topic, controller)
    require(len(ledger) == 2, 'Expected two independently retained editions')
    for field in ('edition_id', 'revision', 'asset_sha256'):
        require(len({row['anchor']['identity'][field] for row in ledger}) == 2,
                f'Two editions share {field}')

    inputs = []
    for format, name in (('ris', 'resonance-ris.ris'), ('csl-json', 'resonance-csl.json')):
        path = evidence / name
        controller.export_to(path, format=format)
        inputs.append(dict(format=format, file=name, sha256=digest(path)))

    # Real product citeproc/OOXML lifecycle; this is never described as running Word.
    workbench = BibliographyWorkbench(controller)
    preview = workbench.preview(name_mode='family-given')
    docx = evidence / 'resonance-citations.docx'
    workbench.export(preview, docx, format='docx-citations')
    snapshot = read_citation_docx(docx)
    require({row['edition'] for row in snapshot['records']} == {'1', '2'},
            'Citation document lost publication edition metadata')
    regenerated = evidence / 'resonance-citations-regenerated.docx'
    workbench.regenerate_document(docx, regenerated)
    require(read_citation_docx(regenerated)['records'] == snapshot['records'],
            'Document regeneration changed saved reference identities')
    (evidence / 'resonance-bibliography.txt').write_text(preview.bibliography, encoding='utf-8')

    manifest = dict(schema='res11-zotero-interoperability-fixture/1',
        fixture_kind='public synthetic data; no user library',
        product_commit=git(ROOT, 'rev-parse', 'HEAD'),
        product_source_tree=git(ROOT, 'rev-parse', 'HEAD:carr-library/src'),
        zotero_commit=ZOTERO_COMMIT, translators_commit=TRANSLATORS_COMMIT,
        workspace=workspace, topic=topic, inputs=inputs, source_ledger=ledger,
        expected=[row['metadata'] for row in ledger],
        edit={'edition': '2', 'title': 'Revised synthetic metadata / Уточнені дані / Upravené údaje'},
        source_links_in_interchange=False,
        word_com='NOT_RUN', nvda='NOT_RUN', zotero_application_restart='NOT_RUN',
        product_docx_export_regeneration='PASS')
    write_json(evidence / 'fixture.json', manifest)
    reopened = LibraryApp(app.root)
    require(source_ledger(reopened, workspace, topic, AcademicController(reopened, workspace)) == ledger,
            'Reopening Resonance changed the saved citation ledger')
    safe_exports(evidence)
    print(json.dumps(dict(status='PREPARED', product_commit=manifest['product_commit'],
                          real_zotero='NOT_RUN', editions=2, directory=str(evidence))))


def provenance(work, zotero_root):
    require(git(zotero_root, 'rev-parse', 'HEAD') == ZOTERO_COMMIT, 'Unexpected Zotero revision')
    require(git(zotero_root / 'translators', 'rev-parse', 'HEAD') == TRANSLATORS_COMMIT,
            'Unexpected translator revision')
    require(not git(zotero_root, 'diff', '--name-only', 'HEAD'), 'Upstream Zotero tracked code changed')
    injected = zotero_root / 'test/tests/resonanceInteropTest.js'
    source_test = ROOT / 'carr-library/scripts/qualification/res11/zotero_interop_test.js'
    require(digest(injected) == digest(source_test), 'Injected qualification test differs')
    launchers = list((zotero_root / 'app/staging').glob('Zotero_linux-*/zotero'))
    require(len(launchers) == 1, 'Expected one native Zotero launcher')
    runtime = read_json(work / 'evidence' / 'zotero-runtime.json')
    executable = Path(runtime['native_executable']).resolve()
    require(executable.parent == launchers[0].resolve().parent and
            executable.name in ('zotero', 'zotero-bin') and executable.is_file(),
            'Runtime executable is outside the pinned upstream app build')
    value = dict(schema='res11-zotero-build/1', zotero_commit=ZOTERO_COMMIT,
        translators_commit=TRANSLATORS_COMMIT,
        submodules=git(zotero_root, 'submodule', 'status', '--recursive').splitlines(),
        native_executable=str(executable), native_sha256=digest(executable),
        launcher_sha256=digest(launchers[0]),
        test_sha256=digest(injected), package_lock_sha256=digest(zotero_root / 'package-lock.json'),
        config_sha256=digest(zotero_root / 'app/config.sh'),
        translators={format: dict(id=identity, sha256=digest(zotero_root / 'translators' / name))
                     for format, (identity, name) in TRANSLATORS.items()})
    require(all(line.startswith(' ') for line in value['submodules']),
            'Uninitialized or changed upstream submodule')
    write_json(work / 'evidence' / 'zotero-build.json', value)


def verify(work):
    from carr_library.application import LibraryApp
    from carr_library.citations.bibliography_workbench import BibliographyWorkbench
    from carr_library.research.academic_library import normalize_isbn
    from carr_library.ui.academic_library_dialog import AcademicController

    evidence = work / 'evidence'
    manifest = read_json(evidence / 'fixture.json')
    build = read_json(evidence / 'zotero-build.json')
    runtime = read_json(evidence / 'zotero-runtime.json')
    require(manifest['product_commit'] == git(ROOT, 'rev-parse', 'HEAD'), 'Product checkout changed')
    require(manifest['product_source_tree'] == git(ROOT, 'rev-parse', 'HEAD:carr-library/src'),
            'Product source tree changed')
    require(build['zotero_commit'] == runtime['zotero_commit'] == ZOTERO_COMMIT,
            'Runtime is not the pinned Zotero source')
    require(build['translators_commit'] == TRANSLATORS_COMMIT, 'Unexpected translators')
    require(build['translators'] == runtime['translators'],
            'Installed translators differ from the pinned upstream source files')
    require(runtime['schema'] == 'res11-zotero-runtime/1' and runtime['status'] == 'PASS',
            'Native Zotero qualification did not pass')
    require(runtime['product_commit'] == manifest['product_commit'], 'Runtime used another product fixture')
    require(runtime['fixture_sha256'] == digest(evidence / 'fixture.json'), 'Runtime fixture changed')
    require(runtime['native_executable'] == build['native_executable'] and runtime['process_id'] > 0,
            'Native application identity mismatch')
    require(runtime['word_com'] == runtime['nvda'] == runtime['application_restart'] == 'NOT_RUN',
            'Unsupported native Word/NVDA/restart claim')
    require(runtime['actual_ui_import'] is True and runtime['actual_sqlite_reload'] is True
            and runtime['actual_citeproc_refresh'] is True, 'Missing real application operations')
    require(len(runtime['cases']) == 2 and {c['input_format'] for c in runtime['cases']} == {'ris', 'csl-json'},
            'Both actual Zotero import formats are required')
    outputs = []
    for case in runtime['cases']:
        original = next(row for row in manifest['inputs'] if row['format'] == case['input_format'])
        require(case['input_sha256'] == original['sha256'] == digest(evidence / original['file']),
                'Zotero imported changed interchange bytes')
        require(case['records_before_edit'] == manifest['expected'], 'Zotero changed publication metadata')
        for key in ('isbn_display_before', 'isbn_display_after'):
            require(len(case[key]) == 2 and [normalize_isbn(value) for value in case[key]] ==
                    [row['isbn'] for row in manifest['expected']],
                    'Native ISBN display changed the canonical identifier or checksum')
        expected_edited = [dict(row) for row in manifest['expected']]
        expected_edited[1]['title'] = manifest['edit']['title']
        require(case['records_after_reload'] == expected_edited, 'Zotero edit or SQLite reload lost identity')
        require(case['item_keys_before'] == case['item_keys_after'] and len(set(case['item_keys_after'])) == 2,
                'Zotero conflated distinct editions or replaced the edited identity')
        require(len(case['exports']) == 3, 'Missing Zotero roundtrip exports')
        require({(output['format'], output['after_edit']) for output in case['exports']} ==
                {('ris', False), ('csl-json', False), ('csl-json', True)},
                'Both unchanged formats and the edited CSL export are required')
        for output in case['exports']:
            name, format = output['file'], output['format']
            require(name == Path(name).name and format in TRANSLATORS, 'Invalid output descriptor')
            path = evidence / name
            require(digest(path) == output['sha256'], 'Zotero output changed')
            workspace_app = LibraryApp(work / ('returned-' + Path(name).stem))
            workspace = workspace_app.create_workspace('Returned Zotero metadata')
            controller = AcademicController(workspace_app, workspace)
            preview = controller.preview(path.read_bytes(), format)
            require(len(preview.entries) == 2 and not controller.list(), 'Preview mutated or lost references')
            imported = controller.import_selected(preview, list(range(len(preview.entries))))
            require(len(imported.imported_ids) == 2, 'Normal import did not commit both references')
            rows = sorted(controller.list(), key=lambda row: row.edition)
            expected = expected_edited if output['after_edit'] else manifest['expected']
            require([metadata(row) for row in rows] == expected, 'Roundtrip publication metadata differs')
            require(all(row.edition_id is None and not row.notes for row in rows),
                    'Metadata import invented a source link or imported a private note')
            require(not workspace_app.browse(workspace), 'Metadata import invented a source edition')
            require(not workspace_app.search(workspace, 'точну цитату'), 'Metadata became verified source text')
            formatted = BibliographyWorkbench(controller).preview(name_mode='family-given')
            require('2021' in formatted.bibliography and '2024' in formatted.bibliography,
                    'Returned editions failed ordinary bibliography rendering')
            reopened = LibraryApp(workspace_app.root)
            require([metadata(row) for row in sorted(AcademicController(reopened, workspace).list(),
                    key=lambda row: row.edition)] == expected, 'Returned metadata did not survive reopen')
            outputs.append(dict(file=name, format=format, after_edit=output['after_edit'],
                                sha256=output['sha256'], imported_count=2,
                                warnings=list(preview.warnings) + [warning for entry in preview.entries
                                                                   for warning in entry.warnings]))
    require(len({output['file'] for output in outputs}) == 6, 'Roundtrip output names are not distinct')
    app = LibraryApp(work / 'private-resonance')
    require(source_ledger(app, manifest['workspace'], manifest['topic'],
            AcademicController(app, manifest['workspace'])) == manifest['source_ledger'],
            'External metadata exchange changed retained citations, revisions or private notes')
    safe_exports(evidence)
    receipt = dict(schema='res11-zotero-interoperability-result/1', status='PASS',
        scope='Actual Zotero RIS/CSL exchange and citation refresh; two distinct retained source editions',
        product_commit=manifest['product_commit'], product_source_tree=manifest['product_source_tree'],
        zotero_commit=ZOTERO_COMMIT, zotero_version=runtime['zotero_version'],
        fixture_sha256=digest(evidence / 'fixture.json'),
        native_runtime_sha256=digest(evidence / 'zotero-runtime.json'),
        build_provenance_sha256=digest(evidence / 'zotero-build.json'),
        returned_exports=outputs, original_exact_citations_after_reopen='PASS',
        metadata_only_authority='PASS', private_note_exclusion='PASS',
        product_docx_export_regeneration='PASS', word_com='NOT_RUN', nvda='NOT_RUN',
        zotero_application_restart='NOT_RUN')
    write_json(evidence / 'result.json', receipt)
    print(json.dumps(receipt, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('prepare', 'provenance', 'verify'))
    parser.add_argument('--work-dir', required=True, type=Path)
    parser.add_argument('--zotero-root', type=Path)
    args = parser.parse_args()
    if args.action == 'prepare':
        prepare(args.work_dir.resolve())
    elif args.action == 'provenance':
        require(args.zotero_root is not None, '--zotero-root is required')
        provenance(args.work_dir.resolve(), args.zotero_root.resolve())
    else:
        verify(args.work_dir.resolve())


if __name__ == '__main__':
    main()
