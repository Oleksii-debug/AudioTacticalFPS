"""Independent read-only verification of the retained real Zotero exchanges."""
from hashlib import sha256
from html.parser import HTMLParser
import io
import json
from pathlib import Path
import subprocess
from urllib.parse import parse_qs, urlsplit
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).parent
REPO = ROOT.parent / 'repository'
HEAD = '03de044bc54a322474a51effc408603d089c7d8c'
TREE = '179081fa0b488638cb772ec11991f0239526ea88'
RUN = 48310428296
PRIVATE = b'PRIVATE-NOTE-RES11-MUST-NOT-LEAVE-ORIGINAL-LIBRARY'
ARTIFACTS = {
    'windows-retry': (16292600767, 148334497969, 2,
        'f6417b920290f55c0c50ecebe1875983377e0e917912a26685e4d5363392564b',
        '4775531feab0c6fdff944d4c17d60f5f7a965142d6845c1133d0c8a6d95dfd8e'),
    'linux-original': (16291605492, 148325810149, 1,
        '6724b788c40978dcbb1237e3f28f713dee5bb6de6fa8c4ba7f1728829b74bdb0',
        '2b2fbf300b3264e62a8acb5d944696001c3ff6631934620ce5f0b9621e85354d'),
}
PATHS = ('zotero-references', 'zotero-sources',
         'roundtrip/zotero-restored-references', 'roundtrip/zotero-restored-sources')


def source(path):
    return subprocess.check_output(['git', 'show', HEAD + ':' + path], cwd=REPO)


class Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
    def handle_data(self, data):
        self.parts.append(data)


helper_sha = sha256(source('carr-library/scripts/qualification/res11/zotero_native_bridge.py')).hexdigest()
assert helper_sha == '3b4c362641146f1126af55bb4f8cab91d56759a43dae5696b47c96a036dde781'
verified = []
for label, (artifact_id, job_id, attempt, archive_sha, package_sha) in ARTIFACTS.items():
    archive = ROOT / (label + '-' + str(RUN) + '.zip')
    assert sha256(archive.read_bytes()).hexdigest() == archive_sha
    with zipfile.ZipFile(archive) as z:
        def obj(name):
            return json.loads(z.read(name).decode('utf-8-sig'))
        def doc(name):
            with zipfile.ZipFile(io.BytesIO(z.read('roundtrip/exports/' + name))) as d:
                manifest = ET.fromstring(d.read('customXml/carr-citations.xml'))
                assert sha256(manifest.text.encode()).hexdigest() == manifest.attrib['sha256']
                assert PRIVATE not in d.read('word/document.xml')
                return json.loads(manifest.text)
        runtime = obj('runtime.json')
        assert runtime['control_sha'] == HEAD and runtime['runtime_tree'] == TREE
        assert runtime['version'] == '10.0.10' and runtime['sha256'] == package_sha
        assert runtime['application_build'] == 'NOT_RUN' and runtime['application_installed'] is False
        junit = ET.fromstring(z.read('source-junit.xml'))
        cases = junit.findall('.//testcase')
        assert len(cases) == 266
        assert not any(c.find(t) is not None for c in cases for t in ('failure', 'error', 'skipped'))
        acceptance, prepared = obj('roundtrip/acceptance.json'), obj('roundtrip/prepared.json')
        identity = dict(commit=HEAD, runtime_tree=TREE, working_diff='')
        assert acceptance['status'] == 'PASS' and prepared['status'] == 'PREPARED'
        assert prepared['identity'] == acceptance['identity'] == identity
        assert acceptance['current_identity'] == acceptance['post_restore_identity'] == identity
        assert acceptance['distinct_editions'] == acceptance['exact_source_quotations'] == 2
        for field in ('private_notes_excluded', 'citation_insert_edit_regenerate',
            'source_snapshot_preserved', 'real_delete_restore_reopen', 'original_assets_equal',
            'backup_unchanged', 'actual_zotero_after_restore', 'citation_regenerated_after_restore'):
            assert acceptance[field] is True
        for filename, digest in prepared['export_sha256'].items():
            assert sha256(z.read('roundtrip/exports/' + filename)).hexdigest() == digest
        for restored, original in [('restored-references.ris', 'references.ris'),
                                    ('restored-sources.ris', 'source-locators.ris')]:
            assert z.read('roundtrip/exports/' + restored) == z.read('roundtrip/exports/' + original)
        assert len(prepared['source_records']) == len(prepared['saved_evidence']) == 2
        for row in prepared['source_records']:
            evidence, = [e for e in prepared['saved_evidence'] if e['evidence_id'] == row['evidence_id']]
            assert evidence['note'].encode() == PRIVATE
            anchor = evidence['anchor']
            assert anchor['identity']['edition_id'] == row['edition_id']
            assert anchor['identity']['revision'] == row['revision_id']
            assert anchor['identity']['asset_sha256'] == row['asset_sha256']
            assert anchor['quote'] == row['marker']
            assert anchor['locator'] == dict(index=1, kind='logical_segment', printed=None, verified=False)
        for name in ('roundtrips', 'post_restore_roundtrips'):
            rows = acceptance[name]
            assert [r['format'] for r in rows] == ['csl-json', 'ris', 'bibtex']
            for row in rows:
                assert row['references'] == 2 and row['core_identity_fields_equal'] is True
                assert row['source_authority_not_inferred'] is True
                assert row['bibliographic_page_extent_equal'] is (row['format'] == 'ris')
                assert len(row['external_transformations']) == (0 if row['format'] == 'ris' else 2)
        initial = doc('source-citations.docx')
        assert initial['rendered']['citations'] == ['[1, p. 1]', '[2, p. 1]']
        edited = doc('edited-citations.docx')
        assert edited == doc('reopened-citations.docx') == doc('restored-citations.docx')
        assert edited['citation_ids'] == ['first-occurrence', 'inserted-occurrence', 'second-occurrence']
        assert edited['rendered']['citations'] == ['[1, p. 2]', '[2]', '[2, p. 1]']
        assert edited['quotation_verified'] is False and edited['visible_edits_verified'] is False
        assert initial['records'] == edited['records']
        profiles, servers, pids, forced = set(), set(), set(), 0
        bridges = []
        for path in PATHS:
            proof, summary = obj(path + '/proof.json'), obj(path + '/summary.json')
            assert proof['status'] == summary['status'] == 'PASS' and not summary['error']
            assert proof['helper_sha256'] == helper_sha and proof['initial_item_keys'] == []
            assert summary['version'] == '10.0.10' and summary['imported_items'] == 2 and summary['reopened'] is True
            assert proof['isolation'] == dict(fresh_profile=True, fresh_data_directory=True,
                sync_enabled=False, account_configured=False, local_api_enabled_in_disposable_profile=True)
            assert proof['persistence'] == dict(new_process=True, same_database_server_id=True,
                all_imported_item_data_equal=True, all_export_bytes_equal=True, citations_equal=True, reimported=False)
            assert proof['owned_server_stopped'] is True
            process = proof['processes']
            assert len(process) == 2 and [p['phase'] for p in process] == ['import', 'reopen']
            assert process[0]['pid'] != process[1]['pid'] and process[0]['server_id'] == process[1]['server_id']
            for p in process:
                assert p['api_application_version'] == '10.0.10' and p['owned_processes_stopped'] is True
                assert p['native_initialization_event_observed'] is True and p['ready'] is True
                assert p['launcher_exited'] is True
                pids.add(p['pid'])
                forced += bool(p.get('forced_stop'))
            profiles.add(proof['profile_root'])
            servers.add(process[0]['server_id'])
            input_name = ('restored-sources.ris' if path.endswith('restored-sources') else
                'restored-references.ris' if path.endswith('restored-references') else
                'source-locators.ris' if path.endswith('sources') else 'references.ris')
            data = z.read('roundtrip/exports/' + input_name)
            assert len(data) == proof['input']['bytes'] and sha256(data).hexdigest() == proof['input']['sha256']
            assert PRIVATE not in data
            first = obj(path + '/exports.json')
            assert first == obj(path + '/reopened/exports.json')
            assert set(first) == {'csljson', 'ris', 'bibtex', 'bib'}
            for entry in first.values():
                data = z.read(path + '/' + entry['file'])
                assert data == z.read(path + '/reopened/' + entry['file'])
                assert len(data) == entry['bytes'] and sha256(data).hexdigest() == entry['sha256']
                assert PRIVATE not in data
            for filename in ('items.json', 'references.json', 'citations.json'):
                a, b = obj(path + '/' + filename), obj(path + '/reopened/' + filename)
                if filename != 'citations.json':
                    a = sorted((x['key'], x['data']) for x in a)
                    b = sorted((x['key'], x['data']) for x in b)
                assert a == b
                assert PRIVATE not in z.read(path + '/' + filename)
            if path.endswith('sources'):
                items = obj(path + '/items.json')
                parents = {item['key']: item['data'] for item in items if item['data']['itemType'] != 'note'}
                notes = [item['data'] for item in items if item['data']['itemType'] == 'note']
                assert len(parents) == len(notes) == 2
                assert {p['extra'] for p in parents.values()} == {'Edition: 1', 'Edition: 2'}
                assert {n['parentItem'] for n in notes} == set(parents)
                for note in notes:
                    text = Text(); text.feed(note['note'])
                    assert ''.join(text.parts) == 'Source locator: Segment 1 (unpaginated)'
                assert all(row['marker'].encode() not in z.read(path + '/items.json') for row in prepared['source_records'])
            requests = proof['requests']
            assert len(requests) == 24 and not any(r.get('error') for r in requests)
            imports = [r for r in requests if r['path'].startswith('/connector/import?')]
            assert len(imports) == 1 and imports[0]['method'] == 'POST'
            for fmt, entry in first.items():
                exported = [r for r in requests if parse_qs(urlsplit(r['path']).query).get('format') == [fmt]]
                assert len(exported) == 2 and all(r['sha256'] == entry['sha256'] and r['bytes'] == entry['bytes'] for r in exported)
            bridges.append(dict(path=path, proof_sha256=sha256(z.read(path+'/proof.json')).hexdigest(),
                input_sha256=proof['input']['sha256'], profile=proof['profile_root'],
                pids=[p['pid'] for p in process], server_id=process[0]['server_id'],
                forced_stops=sum(bool(p.get('forced_stop')) for p in process), actual_api_requests=len(requests),
                restart_export_manifest=first))
        assert len(profiles) == len(servers) == 4 and len(pids) == 8
        assert forced == (8 if label.startswith('windows') else 0)
        (ROOT/(label+'-acceptance.json')).write_bytes(z.read('roundtrip/acceptance.json'))
        verified.append(dict(platform=label, artifact_id=artifact_id, job_id=job_id, attempt=attempt,
            archive_sha256=archive_sha, acceptance_sha256=sha256(z.read('roundtrip/acceptance.json')).hexdigest(),
            source_cases=266, source_failures=0, source_skips=0,
            source_seconds=float(junit.find('testsuite').attrib['time']),
            fresh_profiles=4, actual_process_launches=8, owned_forced_stops=forced,
            native_metadata_roundtrips=6, physical_delete_restore_reexchange=True,
            exact_source_editions=2, evidence_private_notes_preserved=True,
            runtime=runtime, bridges=bridges, independent_verification='PASS'))

failed_path = ROOT / 'windows-failed-48310428296.zip'
failed_sha = sha256(failed_path.read_bytes()).hexdigest()
assert failed_sha == '6cbdc88cfd7ef800bbf1dbdfac05ea5a42098de3755cf59900217a98ed3839e2'
with zipfile.ZipFile(failed_path) as z:
    assert set(z.namelist()) == {'runtime.json', 'source-junit.xml'}
    partial = ET.fromstring(z.read('source-junit.xml'))
    assert partial.find('testsuite').attrib['tests'] == '246'
    partial_cases = partial.findall('.//testcase')
    assert len(partial_cases) == 247
    assert len([case for case in partial_cases if case.attrib.get('name')]) == 246
assert 'timed out after 5 minutes' in (ROOT/'windows-failed.log').read_text()
report = dict(schema=1, verdict='QUALIFIED_ACTUAL_ZOTERO_RESTART_RESTORE_REEXCHANGE',
    pr=3645, tested_head=HEAD, runtime_tree=TREE, run_id=RUN, primary=verified,
    source_identities={p:dict(git_blob=subprocess.check_output(['git','rev-parse',HEAD+':'+p],cwd=REPO).decode().strip(),
        sha256=sha256(source(p)).hexdigest()) for p in (
            '.github/workflows/res11-plan6-zotero-native.yml',
            'carr-library/scripts/qualification/res11/zotero_product_roundtrip.py',
            'carr-library/scripts/qualification/res11/zotero_native_bridge.py')},
    prior_failure=dict(job_id=148325811015, attempt=1, status='FAIL_INCOMPLETE_SOURCE_GATE',
        passed_cases_before_timeout=246, required_cases=266, unchanged_step_timeout_minutes=5,
        junit_testcase_nodes=247, interrupted_anonymous_testcase_nodes=1,
        actual_external_exchange='NOT_RUN', artifact_id=16291226445, archive_sha256=failed_sha),
    latest_attempt_linux_carryover=dict(job_id=148334502311, original_job_id=148325810149,
        same_original_times=True, new_linux_execution=False),
    raw_log_retention=dict(encoding='UTF-8 decoded logs normalized to LF with final newline',
        files={p.name:sha256(p.read_bytes()).hexdigest() for p in ROOT.glob('*.log')}),
    limits=['No whole Plan6 acceptance.',
        'Actual Zotero10.0.10 on hosted Windows/Linux; Microsoft Word was not launched.',
        'Windows owned processes required forceful termination; no graceful-exit claim.',
        'RIS retains book page extents; Zotero CSL JSON maps them to number-of-pages and BibTeX omits them. Missing extents are not inferred.',
        'Citation locators are manually supplied metadata, not verified printed pages or quotations.',
        'Current PR42f78 renderer/source changes require their separate evidence; this receipt is solely for exact03de runtime.',
        'No application build/install, user profile, manual UI or physical-power-loss acceptance.'])
(ROOT/'zotero03-independent-review.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
print(json.dumps(dict(verdict=report['verdict'],primary=[{k:v for k,v in row.items() if k not in ('runtime','bridges')} for row in verified],
    prior_failure=report['prior_failure'],receipt=str(ROOT/'zotero03-independent-review.json')),indent=2))
