"""Audit one pinned current MADLAD evidence ZIP without model or HTTP calls.

The source oracle is reconstructed in a disposable synthetic library from the
exact qualified product checkout. Runtime and distribution verdicts are separate.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from io import BytesIO
from pathlib import Path

from carr_library.application import LibraryApp
from carr_library.assistant.translation_structure import capture_library, source_text, parts_and_mask
import res09_local_runtime_probe as probe
import res09_quality_cases as quality
from verify_comparison import bind_cases, madlad_manifest, MADLAD_FILES

if sys.flags.optimize:
    raise RuntimeError('Run the evidence auditor without Python optimization.')


def H(raw):
    return hashlib.sha256(raw).hexdigest()


def git(*args):
    return subprocess.check_output(['git', *args]).decode().strip()


source = os.environ['SOURCE_SHA']
assert git('rev-parse', 'HEAD') == source
raw = Path(sys.argv[1]).read_bytes()
assert H(raw) == os.environ['ARTIFACT_SHA256'].removeprefix('sha256:')
known = {
    'en-uk': (9952, '024352f061da8ad698f2beb5d15ed4794de80fd0ca2e95470b57f0423424b2c5', [4498, 2642]),
    'uk-en': (9437, 'ef3a7942232d444c3b29d9b85dd6cad9d4b65775d969c4f45ae38d37035976a9', [4497, 2163]),
}
expected_lengths = {
    'en-uk': [13,58,82,64,51,40,42,42,41,43,42,52,52,56,46,51,53,62,55,56,53,77,55,52,61,54,9,27,51,62,65,55,41,79,70,52,25,66,4498,2642],
    'uk-en': [15,58,77,61,44,45,39,51,30,49,52,53,55,56,58,48,53,44,53,55,51,80,70,52,66,47,8,26,39,48,53,49,57,79,64,43,27,65,4497,2163],
}
modules = {name: 'carr-library/src/' + name.replace('.', '/') + '.py' for name in (
    'carr_library.providers',
    'carr_library.assistant.translation',
    'carr_library.assistant.translation_state',
    'carr_library.assistant.translation_structure',
    'carr_library.assistant.translation_local',
    'carr_library.assistant.translation_literals',
)}
modules.update({name: 'carr-library/scripts/' + name + '.py' for name in (
    'res09_local_runtime_probe', 'res09_quality_cases',
)})
module_hashes = {name: H(subprocess.check_output(['git', 'show', source + ':' + path]))
                 for name, path in modules.items()}
summary = {'product_sha': source, 'archive_sha256': H(raw), 'directions': {}}
operations = []
with zipfile.ZipFile(BytesIO(raw)) as z, tempfile.TemporaryDirectory(prefix='res09-audit-source-') as tmp:
    assert len(z.namelist()) == len(set(z.namelist()))
    assert sum(info.file_size for info in z.infolist()) < 50 * 1024**2
    assert z.testzip() is None

    def J(name):
        return json.loads(z.read(name))

    assert z.read('product-commit.txt').decode().strip() == source
    assert z.read('diagnostic-commit.txt').decode().strip() == source
    assert z.read('product-tree.txt').decode().strip() == git('rev-parse', source + ':carr-library')
    madlad_manifest(z.read('model-before.sha256'))
    assert z.read('model-before.sha256') == z.read('model-after.sha256')
    assert H(z.read('model-notice.md')) == MADLAD_FILES['README.md']
    assert z.read('provenance.txt').decode().splitlines() == [
        'Nextcloud-AI/madlad400-3b-mt-ct2-int8',
        'aa32bbdeba7880eff2096ec044cb155a340a9400',
        'Upstream: google/madlad400-3b-mt; declared Apache-2.0',
        'Experimental conversion; distribution not cleared',
    ]
    runtime = J('probe/runtime-evidence.json')
    assert runtime['status'] == 'APPLICATION_PATH_PASS'
    assert runtime['module_sha256'] == module_hashes
    assert [row['direction'] for row in runtime['directions']] == ['en-uk', 'uk-en']
    serverlog = z.read('server.log').decode()
    starts = re.findall(r'^Inference start (en|uk) (en|uk) characters ([0-9]+)$', serverlog, re.M)
    ends = re.findall(r'^Inference (en|uk) (en|uk) ([0-9]+) ([0-9]+) ([0-9.]+)$', serverlog, re.M)
    assert len(starts) == len(ends) == 80 and 'Inference rejected' not in serverlog
    app = LibraryApp(Path(tmp))
    for row in runtime['directions']:
        direction = row['direction']
        src, dst = direction.split('-')
        workspace = app.create_workspace('Source contract ' + src)
        texts = (probe.FIXTURES[src][0] + '\n' + quality.render_cases(src), probe.FIXTURES[src][1])
        selection = []
        for title, text in zip(('Synthetic note', 'Synthetic long document'), texts):
            book = app.add_text(workspace, title, text)
            selection.append(dict(workspace=workspace, edition=book['edition'],
                                  first=1, last=None, kind='document'))
        structure = capture_library(app, selection, markdown=True)
        original = source_text(structure)
        parts, mask = parts_and_mask(original, structure)
        requests = [part for part, sent in zip(parts, mask) if sent]
        assert (len(original), H(original.encode())) == known[direction][:2]
        assert len(requests) == 40
        assert [len(part) for part in requests] == expected_lengths[direction]
        assert row['source_characters'] == len(original)
        assert row['source_sha256'] == H(original.encode())
        assert row['posts'] == 40 and row['accepted_before_resume'] == 1
        assert [item['asset_sha256'] for item in row['retained_sources']] == [H(text.encode()) for text in texts]
        assert row['negative_controls'] == [
            'absent_direction', 'changed_profile_label', 'synthetic_changed_cached_inventory',
        ]
        prefix = 'probe/' + direction + '/'
        assert z.read(prefix + 'original.txt') == original.encode()
        assert z.read(prefix + 'translated.txt') != original.encode()
        assert set(row['files']) == probe.FILES
        for name, pin in row['files'].items():
            assert H(z.read(prefix + name)) == pin
        provenance = J(prefix + 'translation-provenance.json')
        assert provenance['source_sha256'] == H(original.encode())
        assert provenance['billed_cost'] == 'zero remote reservation; runtime operating costs not measured'
        chunks = [chunk for chunk in provenance['chunks'] if chunk['operation_id'] is not None]
        assert [chunk['source_sha256'] for chunk in chunks] == [H(part.encode()) for part in requests]
        assert [chunk['response_sha256'] for chunk in chunks] == row['observed_response_sha256']
        operations.extend(chunk['operation_id'] for chunk in chunks)
        assert [int(size) for a, b, size in starts if (a, b) == (src, dst)] == [len(part) for part in requests]
        docs = J(prefix + 'structured-translation.json')['documents']
        assert len(docs) == 2
        for actual, expected in zip(docs, structure['documents']):
            assert [(s['kind'], s['level'], s['text']) for s in actual['sections']] == [
                (s['kind'], s['level'], s['text']) for s in expected['sections']]
        literals = [section for doc in docs for section in doc['sections'] if section['kind'] == 'literal']
        assert len(literals) == 176 and all(section['text'] == section['translated'] for section in literals)
        review = row['quality_review']
        assert review['cases'] == 32
        assert H(z.read('probe/' + review['path'])) == review['sha256']
        cases = bind_cases(docs, J('probe/' + review['path'])['cases'])
        for case, frozen in zip(cases, quality.CASES, strict=True):
            assert (case['id'], case['source'], case['reference'], case['checklist']) == (
                frozen[0], frozen[1 if src == 'en' else 2], frozen[2 if src == 'en' else 1], frozen[3])
            print('QUALITY_ROW ' + json.dumps({'direction': direction, **case}, ensure_ascii=False), flush=True)
        durations = [float(seconds) for a, b, _, _, seconds in ends if (a, b) == (src, dst)]
        assert len(durations) == 40
        summary['directions'][direction] = dict(
            source_characters=len(original), source_sha256=H(original.encode()),
            posts=40, accepted_before_resume=1, literal_sections=176, exports=6, quality_cases=32,
            elapsed_seconds=row['elapsed_seconds'],
            long_request_characters=[len(part) for part in requests[-2:]],
            long_request_seconds=durations[-2:],
            request_sha256=[H(part.encode()) for part in requests],
            exact_identifier_checks=sum(value for case in cases for value in case['exact_tokens'].values()))
    assert len(operations) == len(set(operations)) == 80
    print('NAMESPACE_LOG ' + json.dumps(z.read('namespace-run.log').decode().splitlines()[:8]))
summary['status'] = 'CURRENT_APPLICATION_AND_PINNED_MODEL_RUNTIME_AUDITED'
summary['linguistic_quality'] = 'PENDING_REVIEW_OF_64_PRINTED_ROWS'
summary['distribution'] = 'NOT_CLEARED'
print('AUDIT_SUMMARY ' + json.dumps(summary, ensure_ascii=False))
