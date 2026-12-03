"""Full synthetic ZIP audit, including same-snapshot pin admission."""
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import pytest
import verify_comparison as audit
from test_portable_audit import fixture


def archive_files(model):
    def encoded(obj):
        return json.dumps(obj, ensure_ascii=False).encode()

    files = {'product-tree.txt': b'tree\n',
             ('product-commit.txt' if model == 'madlad' else 'commit.txt'): b'commit\n'}
    if model == 'madlad':
        notice = b'synthetic notice'
        manifest = '\n'.join(f'{v}  {k}' for k, v in audit.MADLAD_FILES.items()).encode()
        files.update({'model-before.sha256': manifest, 'model-after.sha256': manifest,
                      'model-notice.md': notice, 'provenance.txt': b'Nextcloud-AI/madlad400-3b-mt-ct2-int8\naa32bbdeba7880eff2096ec044cb155a340a9400\nUpstream: google/madlad400-3b-mt; declared Apache-2.0\nExperimental conversion; distribution not cleared\n'})
    elif model == 'hplt':
        manifest = b'\n'.join(str(i).encode() for i in range(14))
        files.update({'hplt-installed-before.sha256': manifest, 'hplt-installed-after.sha256': manifest})
        for direction in audit.DIRECTIONS:
            files[f'hplt-{direction}-provenance.json'] = encoded(dict(declared_license='CC-BY-4.0', distribution='NOT_CLEARED'))
    else:
        manifest = encoded(dict(packages=[dict(direction=d, archive_identity='PIN_MATCH', status='SELECTED_TREE_MATCH') for d in audit.DIRECTIONS]))
        files.update({'installed-before.json': manifest, 'installed-after.json': manifest})
    files['live-languages.json'] = encoded([dict(code=s, targets=[t] if model == 'madlad' else ['en', 'uk']) for s,t in [('en','uk'),('uk','en')]])
    directions = []
    for direction in audit.DIRECTIONS:
        docs, cases = fixture()
        original = ''.join(s['text'] for s in docs[0]['sections']).encode()
        derivative = ''.join(s['translated'] for s in docs[0]['sections']).encode()
        chunks = [dict(operation_id='op-1', response_sha256=audit.digest('response'))]
        exports = {'original.txt': original, 'translated.txt': derivative,
                   'translation-provenance.json': encoded(dict(source_sha256=audit.digest(original), chunks=chunks, billed_cost='zero remote reservation; runtime operating costs not measured')),
                   'structured-translation.json': encoded(dict(documents=docs)),
                   'extra1.txt': b'1', 'extra2.txt': b'2'}
        for name, value in exports.items():
            files[f'probe/{direction}/{name}'] = value
        review_path = f'{direction}-review.json'
        review = encoded(dict(direction=direction, cases=cases))
        files['probe/'+review_path] = review
        directions.append(dict(direction=direction, files={k:audit.digest(v) for k,v in exports.items()}, source_sha256=audit.digest(original), source_characters=len(original.decode()), posts=1, observed_response_sha256=[chunks[0]['response_sha256']], accepted_before_resume=1, quality_review=dict(path=review_path, sha256=audit.digest(review), cases=32)))
    files['probe/runtime-evidence.json'] = encoded(dict(status='APPLICATION_PATH_PASS', directions=directions))
    return files


def zip_bytes(files):
    stream = BytesIO()
    with ZipFile(stream, 'w') as archive:
        for name, value in files.items():
            archive.writestr(name, value)
    return stream.getvalue()


@pytest.fixture(params=['argos', 'hplt', 'madlad'])
def synthetic(request, monkeypatch):
    model = request.param
    monkeypatch.setitem(audit.MADLAD_FILES, 'README.md', audit.digest(b'synthetic notice'))
    return model, archive_files(model)


def run(tmp_path, monkeypatch, model, files):
    raw = zip_bytes(files)
    path = tmp_path / 'evidence.zip'
    path.write_bytes(raw)
    pin = audit.digest(raw)
    monkeypatch.setitem(audit.PINS, model, pin)
    return audit.audit(path, pin)


def test_full_archive(synthetic, tmp_path, monkeypatch):
    model, files = synthetic
    result = run(tmp_path, monkeypatch, model, files)
    assert result['commit'] == 'commit'
    assert result['tree'] == 'tree'
    assert all(len(d['cases']) == 32 and d['posts'] == 1 for d in result['directions'].values())


@pytest.mark.parametrize('name', ['live-languages.json', 'probe/runtime-evidence.json', 'probe/en-uk/original.txt', 'probe/uk-en-review.json'])
def test_full_archive_rejects_bad_evidence(synthetic, tmp_path, monkeypatch, name):
    model, files = synthetic
    if name == 'live-languages.json':
        files[name] = b'[]'
    elif name == 'probe/runtime-evidence.json':
        files[name] = b'{"status":"FAIL"}'
    else:
        files[name] += b'x'
    with pytest.raises(ValueError):
        run(tmp_path, monkeypatch, model, files)


def test_archive_replacement_after_pin_read(synthetic, tmp_path, monkeypatch):
    model, files = synthetic
    raw = zip_bytes(files)
    path = tmp_path / 'evidence.zip'
    path.write_bytes(raw)
    pin = audit.digest(raw)
    monkeypatch.setitem(audit.PINS, model, pin)
    files['product-tree.txt'] = b'forged-tree\n'
    replacement = zip_bytes(files)
    read_bytes = Path.read_bytes

    def swap_after_read(self):
        value = read_bytes(self)
        if self == path:
            path.write_bytes(replacement)
        return value

    monkeypatch.setattr(Path, 'read_bytes', swap_after_read)
    assert audit.audit(path, pin)['tree'] == 'tree'
    assert read_bytes(path) == replacement
