"""Qualify the existing offline bibliography bridge with an actual Zotero client.

This program authors public synthetic originals and drives ordinary application
services.  It never opens a user's Zotero profile, invents an external response,
or upgrades imported metadata into source-verification authority.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys

from carr_library.application import LibraryApp
from carr_library.citations.bibliography_workbench import BibliographyWorkbench
from carr_library.citations.documents import CitationParagraph, citation_document, read_citation_docx
from carr_library.citations.regeneration import regenerate_citation_docx
from carr_library.library_backup import restore_backup, verify_backup
from carr_library.ui.academic_library_dialog import AcademicController


PRIVATE_NOTE = 'PRIVATE-NOTE-RES11-MUST-NOT-LEAVE-ORIGINAL-LIBRARY'
TITLE = 'Архів і дослідження — Archive and research'
AUTHOR = 'Koval, Olena'


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8')


def json_value(value):
    """Use JSON's list representation for the immutable receipt comparison."""
    return json.loads(json.dumps(value, ensure_ascii=False))


def git_identity():
    def git(*args):
        return subprocess.check_output(['git', *args], text=True, encoding='utf-8').strip()
    return {'commit': git('rev-parse', 'HEAD'),
            'runtime_tree': git('rev-parse', 'HEAD:carr-library/src'),
            'working_diff': git('diff', '--name-only', '--', 'src', 'bootstrap', 'pyproject.toml')}


def expected_fields(row):
    return {name: getattr(row, name) for name in (
        'title', 'authors', 'item_type', 'year', 'publisher', 'edition', 'pages')}


def verify_external_exports(directory):
    expected = {'csljson': 'export.csl.json', 'ris': 'export.ris',
                'bibtex': 'export.bib', 'bib': 'bibliography.html'}
    manifest = json.loads((directory / 'exports.json').read_text(encoding='utf-8'))
    assert set(manifest) == set(expected)
    for kind, filename in expected.items():
        record = manifest[kind]
        assert record['file'] == filename
        content = (directory / filename).read_bytes()
        assert content.strip() and len(content) == record['bytes']
        assert sha256(content).hexdigest() == record['sha256']
    return manifest


def verify_actual_bridge(directory, original_ris):
    report = json.loads((directory / 'summary.json').read_text(encoding='utf-8'))
    proof = json.loads((directory / 'proof.json').read_text(encoding='utf-8'))
    assert report['status'] == proof['status'] == 'PASS'
    assert report['version'] == '10.0.10' and report['imported_items'] == 2
    assert report['reopened'] is True and proof['owned_server_stopped'] is True
    assert proof['input']['sha256'] == digest(original_ris)
    assert proof['input']['bytes'] == original_ris.stat().st_size
    assert proof['helper_sha256'] == digest(Path(__file__).with_name('zotero_native_bridge.py'))
    assert proof['initial_item_keys'] == []
    assert proof['persistence'] == {
        'new_process': True, 'same_database_server_id': True,
        'all_imported_item_data_equal': True, 'all_export_bytes_equal': True,
        'citations_equal': True, 'reimported': False}
    processes = proof['processes']
    assert len(processes) == 2 and processes[0]['pid'] != processes[1]['pid']
    assert processes[0]['server_id'] == processes[1]['server_id']
    assert all(process['api_application_version'] == '10.0.10'
               and process['owned_processes_stopped'] is True for process in processes)
    manifest = verify_external_exports(directory)
    assert verify_external_exports(directory / 'reopened') == manifest
    for filename in ('items.json', 'references.json', 'citations.json'):
        first = json.loads((directory / filename).read_text(encoding='utf-8'))
        second = json.loads((directory / 'reopened' / filename).read_text(encoding='utf-8'))
        # Native item envelopes include transient sync metadata; the helper's
        # persisted-data comparison excludes only that envelope.
        if filename in ('items.json', 'references.json'):
            first = sorted((item['key'], item['data']) for item in first)
            second = sorted((item['key'], item['data']) for item in second)
        assert first == second, filename
    return report, manifest


def verify_source_locator_items(directory, prepared):
    actual = (directory / 'items.json').read_text(encoding='utf-8')
    assert PRIVATE_NOTE not in actual
    assert all(record['marker'] not in actual for record in prepared['source_records'])
    from html.parser import HTMLParser
    class Text(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.parts = []
        def handle_data(self, value):
            self.parts.append(value)
    items = json.loads(actual)
    parents = {item['key']: item['data'] for item in items if item['data']['itemType'] != 'note'}
    notes = [item['data'] for item in items if item['data']['itemType'] == 'note']
    assert len(parents) == len(notes) == 2
    assert {parent['extra'] for parent in parents.values()} == {'Edition: 1', 'Edition: 2'}
    assert all(parent['title'] == TITLE for parent in parents.values())
    assert {note['parentItem'] for note in notes} == set(parents)
    for note in notes:
        text = Text()
        text.feed(note['note'])
        assert ''.join(text.parts) == 'Source locator: Segment 1 (unpaginated)'


def prepare(root):
    if root.exists() and any(root.iterdir()):
        raise ValueError('Prepare requires a fresh disposable qualification directory.')
    root.mkdir(parents=True, exist_ok=True)
    inputs = root / 'authored-originals'
    inputs.mkdir()
    exports = root / 'exports'
    exports.mkdir()
    app = LibraryApp(root / 'source-library')
    workspace = app.create_workspace('Zotero bridge qualification')
    topic = app.create_topic(workspace, 'Exact sources, separate editions')
    controller = AcademicController(app, workspace)
    rows, source_records = [], []
    for number in (1, 2):
        marker = f'ArchiveEvidenceEdition{number}'
        content = f'Public synthetic edition {number}.\n{marker}: Незмінна цитата. Exact source statement {number}.\n'
        source = inputs / f'edition-{number}.txt'
        source.write_text(content, encoding='utf-8')
        source_hash = digest(source)
        edition_id = sha256(f'res11-zotero-edition-{number}'.encode()).hexdigest()[:32]
        imported = app.import_file(workspace, source, title=TITLE, authors=(AUTHOR,),
            edition=str(number), language='uk', edition_id=edition_id)
        assert imported['state'] == 'complete' and imported['verified'] is True, imported
        values = controller.from_book(edition_id)
        values.update(year=str(2000 + number), publisher='Synthetic Open Research Press',
                      pages='100-125' if number == 1 else '200-245', notes=PRIVATE_NOTE)
        row = controller.create(values)
        hit, = app.search(workspace, marker, edition_id=edition_id)
        assert hit.verified and hit.quote == marker and hit.edition_id == edition_id
        assert app.copy(workspace, hit.ref, hit.revision, 'quote') == marker
        evidence_id = app.save_hit(workspace, topic, hit.ref, hit.revision, note=PRIVATE_NOTE)
        rows.append(row)
        source_records.append({'edition_id': edition_id, 'revision_id': imported['id'],
            'asset_sha256': source_hash, 'marker': marker, 'evidence_id': evidence_id})
    for fmt, name in (('ris', 'references.ris'), ('csl-json', 'references.json'), ('bibtex', 'references.bib')):
        target = exports / name
        payload = controller.export_to(target, format=fmt)
        assert PRIVATE_NOTE not in payload
    source_ris = app.export_topic(workspace, topic, format='ris')
    assert PRIVATE_NOTE not in source_ris
    assert all(record['marker'] not in source_ris for record in source_records)
    (exports / 'source-locators.ris').write_text(source_ris, encoding='utf-8', newline='')
    workbench = BibliographyWorkbench(controller)
    preview = workbench.preview(style='apa', locale='uk-UA', name_mode='family-given')
    workbench.export(preview, exports / 'bibliography.html', format='html', require_absent=True)
    workbench.export(preview, exports / 'bibliography.docx', format='docx', require_absent=True)
    workbench.export(preview, exports / 'citation-snapshot.docx', format='docx-citations', require_absent=True)
    snapshot = read_citation_docx(exports / 'citation-snapshot.docx')
    assert len(snapshot['records']) == 2 and snapshot['quotation_verified'] is False
    assert {rec['edition'] for rec in snapshot['records']} == {'1', '2'}
    before_evidence = [asdict(item) for item in app.evidence(workspace, topic)]
    expected = {row.edition: expected_fields(row) for row in rows}
    manifest = {'schema': 'res11-actual-zotero-roundtrip/1', 'status': 'PREPARED',
        'identity': git_identity(), 'workspace': workspace, 'topic': topic,
        'expected_references': expected, 'source_records': source_records,
        'saved_evidence': before_evidence,
        'source_ris_sha256': digest(exports / 'source-locators.ris'),
        'export_sha256': {path.name: digest(path) for path in exports.iterdir()},
        'limits': ['Authored synthetic public sources; not a natural-language quality benchmark.',
                   'External bibliography metadata never verifies quotations or printed page labels.',
                   'Microsoft Word application is not exercised; Zotero is the explicitly permitted alternative.']}
    write_json(root / 'prepared.json', manifest)
    print(json.dumps({'status': 'PREPARED', 'references': 2, 'distinct_editions': 2,
                      'source_quotations': 2, 'private_note_excluded': True}))


def metadata_roundtrip(app, workspace, path, fmt, expected):
    controller = AcademicController(app, workspace)
    preview = controller.preview(path.read_bytes(), fmt)
    assert len(preview.entries) == 2, (fmt, len(preview.entries), preview.warnings)
    result = controller.import_selected(preview, tuple(range(2)))
    rows = controller.list()
    assert len(rows) == 2
    actual = {row.edition: expected_fields(row) for row in rows}
    assert set(actual) == set(expected), (fmt, actual)
    transformations = []
    for edition, fields in actual.items():
        for key, value in fields.items():
            target = expected[edition][key]
            if key == 'authors':
                target = tuple(target)
            if key == 'pages' and fmt in ('csl-json', 'bibtex'):
                # The actual Zotero BOOK translator maps RIS SP to the total
                # number-of-pages in CSL and omits that field from BibTeX.
                # Keep the original bibliography intact; never manufacture a
                # page extent or a verified citation locator on reimport.
                assert value == '', (fmt, edition, value)
                if fmt == 'csl-json':
                    exported = json.loads(path.read_text(encoding='utf-8'))
                    record, = (r for r in exported if str(r['edition']) == edition)
                    assert record.get('number-of-pages') == target and 'page' not in record
                    assert any('number-of-pages' in warning for entry in preview.entries for warning in entry.warnings)
                    reason = 'Zotero BOOK exports the value as number-of-pages; preview explicitly warns that total count is not imported as a page extent.'
                else:
                    assert 'pages =' not in path.read_text(encoding='utf-8').lower()
                    reason = 'Actual Zotero BibTeX BOOK export omits the page field; no absent value is inferred.'
                transformations.append({'edition': edition, 'field': key, 'original': target,
                                        'returned': value, 'reason': reason})
                continue
            assert value == target, (fmt, edition, key, value, target)
    assert all(row.edition_id is None and PRIVATE_NOTE not in row.notes for row in rows)
    if fmt == 'bibtex':
        assert all(row.notes.startswith('BibTeX import provenance\n') for row in rows)
    else:
        assert all(not row.notes for row in rows)
    assert not app.browse(workspace), 'Metadata import must not create fabricated source editions.'
    return {'format': fmt, 'references': len(rows), 'core_identity_fields_equal': True,
            'bibliographic_page_extent_equal': fmt == 'ris', 'external_transformations': transformations,
            'source_authority_not_inferred': True, 'import_result': asdict(result),
            'warnings': list(preview.warnings)}


def verify(root, zotero_dir, source_zotero_dir=None):
    assert source_zotero_dir is not None, 'Acceptance also requires the actual source-locator bridge.'
    prepared = json.loads((root / 'prepared.json').read_text(encoding='utf-8'))
    assert prepared['identity'] == git_identity(), 'Candidate changed between product preparation and verification.'
    assert prepared['identity']['working_diff'] == '', 'Qualification requires committed runtime bytes.'
    exports = root / 'exports'
    for name, value in prepared['export_sha256'].items():
        assert digest(exports / name) == value, 'Original export changed: ' + name
    app = LibraryApp(root / 'source-library')
    workspace, topic = prepared['workspace'], prepared['topic']
    controller = AcademicController(app, workspace)
    expected = prepared['expected_references']
    bridge_report, verified_external_exports = verify_actual_bridge(zotero_dir, exports / 'references.ris')
    roundtrips = []
    for fmt, filename in (('csl-json', 'export.csl.json'), ('ris', 'export.ris'), ('bibtex', 'export.bib')):
        target_workspace = app.create_workspace('Returned actual Zotero ' + fmt)
        roundtrips.append(metadata_roundtrip(app, target_workspace, zotero_dir / filename, fmt, expected))
    bib = (zotero_dir / 'bibliography.html').read_text(encoding='utf-8')
    assert PRIVATE_NOTE not in bib and '2001' in bib and '2002' in bib and 'Koval' in bib
    external_records = json.loads((zotero_dir / 'export.csl.json').read_text(encoding='utf-8'))
    if type(external_records) is dict:
        external_records = external_records['items']
    assert len(external_records) == 2
    assert all(rec.get('type') == 'book' for rec in external_records)
    for path in zotero_dir.glob('export.*'):
        assert PRIVATE_NOTE.encode() not in path.read_bytes()
    # External metadata is deliberately imported through preview into its own
    # workspace. Source identity remains in the immutable application evidence.
    assert json_value([asdict(item) for item in app.evidence(workspace, topic)]) == prepared['saved_evidence']
    references = json.loads(controller.export(format='csl-json'))
    by_edition = {str(record['edition']): record for record in references}
    citations = [dict(id='first-occurrence', items=[{'id': by_edition['1']['id'], 'locator': '1', 'label': 'page'}]),
                 dict(id='second-occurrence', items=[{'id': by_edition['2']['id'], 'locator': '1', 'label': 'page'}])]
    paragraphs = [CitationParagraph('First distinct source edition.', ('first-occurrence',)),
                  CitationParagraph('Second distinct source edition.', ('second-occurrence',))]
    initial = exports / 'source-citations.docx'
    initial.write_bytes(citation_document(references, style='ieee', citations=citations, paragraphs=paragraphs))
    first_bytes = initial.read_bytes()
    edited = deepcopy(citations)
    edited[0]['items'][0]['locator'] = '2'
    edited.insert(1, dict(id='inserted-occurrence', items=[{'id': by_edition['2']['id']}]))
    revised_paragraphs = [CitationParagraph('Explicitly revised locator, not verified evidence.', ('first-occurrence',)),
                         CitationParagraph('Inserted citation to edition two.', ('inserted-occurrence',)),
                         paragraphs[1]]
    revised = regenerate_citation_docx(initial, exports / 'edited-citations.docx',
        private_root=app.root, citations=edited, paragraphs=revised_paragraphs)
    result = read_citation_docx(revised)
    assert result['citation_ids'] == ['first-occurrence', 'inserted-occurrence', 'second-occurrence']
    assert result['rendered']['citations'] == ['[1, p. 2]', '[2]', '[2, p. 1]'], result['rendered']['citations']
    assert result['quotation_verified'] is False and result['visible_edits_verified'] is False
    assert initial.read_bytes() == first_bytes
    regenerated = regenerate_citation_docx(revised, exports / 'reopened-citations.docx', private_root=app.root)
    assert read_citation_docx(regenerated) == result
    # Actual backup, removal of only authored roots, restore and ordinary reopen.
    evidence_before = [asdict(item) for item in app.evidence(workspace, topic)]
    backup = root / 'backup'
    manifest_sha = app.backup(backup)
    manifest = verify_backup(backup, manifest_sha)
    assert len(manifest['assets']) == 2
    backup_hashes = {str(path.relative_to(backup)): digest(path) for path in backup.rglob('*') if path.is_file()}
    shutil.rmtree(app.root)
    shutil.rmtree(root / 'authored-originals')
    restored_root = restore_backup(backup, root / 'restored-library', manifest_sha)
    restored = LibraryApp(restored_root)
    assert [asdict(item) for item in restored.evidence(workspace, topic)] == evidence_before
    assert AcademicController(restored, workspace).export(format='ris') == (exports / 'references.ris').read_text(encoding='utf-8')
    assert restored.export_topic(workspace, topic, format='ris') == (exports / 'source-locators.ris').read_text(encoding='utf-8')
    for record in prepared['source_records']:
        hit, = restored.search(workspace, record['marker'], edition_id=record['edition_id'])
        assert hit.verified and hit.revision == record['revision_id'] and hit.quote == record['marker']
        assert digest(restored.assets.resolve(record['asset_sha256'])) == record['asset_sha256']
        assert restored.copy(workspace, hit.ref, hit.revision, 'quote') == record['marker']
    assert backup_hashes == {str(path.relative_to(backup)): digest(path) for path in backup.rglob('*') if path.is_file()}
    with restored.read(workspace) as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
    source_locator_report = None
    if source_zotero_dir is not None:
        source_locator_report, source_external_exports = verify_actual_bridge(source_zotero_dir, exports / 'source-locators.ris')
        verify_source_locator_items(source_zotero_dir, prepared)
    receipt = {'schema': prepared['schema'], 'status': 'PASS',
        'identity': prepared['identity'], 'current_identity': git_identity(),
        'zotero': bridge_report, 'roundtrips': roundtrips,
        'verified_external_exports': verified_external_exports,
        'actual_zotero_source_locators': source_locator_report,
        'distinct_editions': 2, 'exact_source_quotations': 2,
        'private_notes_excluded': True, 'citation_insert_edit_regenerate': True,
        'source_snapshot_preserved': True, 'real_delete_restore_reopen': True,
        'original_assets_equal': True, 'backup_unchanged': True,
        'limitations': prepared['limits']}
    write_json(root / 'acceptance.json', receipt)
    print(json.dumps({key: value for key, value in receipt.items() if key not in ('zotero', 'roundtrips', 'actual_zotero_source_locators')}, ensure_ascii=False, indent=2))


def reexchange_after_restore(root, executable, profiles):
    """Repeat real external exchange from the restored product, in new profiles."""
    prepared = json.loads((root / 'prepared.json').read_text(encoding='utf-8'))
    receipt = json.loads((root / 'acceptance.json').read_text(encoding='utf-8'))
    assert receipt['status'] == 'PASS' and receipt['real_delete_restore_reopen'] is True
    assert prepared['identity'] == receipt['identity'] == git_identity()
    assert not (root / 'source-library').exists() and not (root / 'authored-originals').exists()
    restored = LibraryApp(root / 'restored-library')
    workspace, topic = prepared['workspace'], prepared['topic']
    controller = AcademicController(restored, workspace)
    exports = root / 'exports'
    payloads = {'references': controller.export(format='ris'),
                'sources': restored.export_topic(workspace, topic, format='ris')}
    summaries = {}
    for name, payload in payloads.items():
        exported = exports / ('restored-' + name + '.ris')
        assert not exported.exists()
        if name == 'references':
            assert controller.export_to(exported, format='ris') == payload
        else:
            exported.write_bytes(payload.encode('utf-8'))
        original_name = 'references.ris' if name == 'references' else 'source-locators.ris'
        assert digest(exported) == prepared['export_sha256'][original_name]
        output = root / ('zotero-restored-' + name)
        subprocess.check_call([sys.executable, '-B',
            str(Path(__file__).with_name('zotero_native_bridge.py')),
            '--executable', str(executable), '--profile-root', str(profiles / name),
            '--input-ris', str(exported), '--output-dir', str(output)])
        summaries[name], _ = verify_actual_bridge(output, exported)
    returned = root / 'zotero-restored-references'
    roundtrips = []
    for fmt, filename in (('csl-json', 'export.csl.json'), ('ris', 'export.ris'), ('bibtex', 'export.bib')):
        target = restored.create_workspace('Returned Zotero after restoration ' + fmt)
        roundtrips.append(metadata_roundtrip(restored, target, returned / filename, fmt,
                                            prepared['expected_references']))
    verify_source_locator_items(root / 'zotero-restored-sources', prepared)
    before_doc = read_citation_docx(exports / 'reopened-citations.docx')
    regenerated = regenerate_citation_docx(exports / 'reopened-citations.docx',
        exports / 'restored-citations.docx', private_root=restored.root)
    assert read_citation_docx(regenerated) == before_doc
    assert json_value([asdict(item) for item in restored.evidence(workspace, topic)]) == prepared['saved_evidence']
    assert controller.export(format='ris') == payloads['references']
    for record in prepared['source_records']:
        hit, = restored.search(workspace, record['marker'], edition_id=record['edition_id'])
        assert hit.verified and hit.revision == record['revision_id'] and hit.quote == record['marker']
        assert digest(restored.assets.resolve(record['asset_sha256'])) == record['asset_sha256']
    receipt.update(actual_zotero_after_restore=True, citation_regenerated_after_restore=True,
        post_restore_roundtrips=roundtrips, post_restore_zotero=summaries,
        post_restore_identity=git_identity())
    write_json(root / 'acceptance.json', receipt)
    print(json.dumps({'status': 'PASS', 'actual_zotero_after_restore': True,
        'roundtrips_after_restore': len(roundtrips), 'fresh_zotero_libraries_after_restore': 2,
        'citation_regenerated_after_restore': True, 'source_evidence_unchanged': True}))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=('prepare', 'verify', 'reexchange'))
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--zotero-output', type=Path)
    parser.add_argument('--source-zotero-output', type=Path)
    parser.add_argument('--zotero-executable', type=Path)
    parser.add_argument('--profile-root', type=Path)
    args = parser.parse_args(argv)
    if args.stage == 'prepare':
        prepare(args.root.resolve())
    elif args.stage == 'verify':
        if args.zotero_output is None:
            parser.error('verify requires --zotero-output from the actual client helper')
        verify(args.root.resolve(), args.zotero_output.resolve(),
               args.source_zotero_output.resolve() if args.source_zotero_output else None)
    else:
        if args.zotero_executable is None or args.profile_root is None:
            parser.error('reexchange requires --zotero-executable and --profile-root')
        reexchange_after_restore(args.root.resolve(), args.zotero_executable.resolve(), args.profile_root.resolve())


if __name__ == '__main__':
    main()
