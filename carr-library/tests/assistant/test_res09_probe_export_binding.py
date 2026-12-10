"""Reject rehashed semantic corruption; no actual model or full application."""
from copy import deepcopy
from html import escape
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import pytest

from carr_library.assistant.translation_structure import capture_text

SPEC = importlib.util.spec_from_file_location('res09_probe', Path(__file__).resolve().parents[2] / 'scripts/res09_local_runtime_probe.py')
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def section_parts(section):
    # The fixture has one chunk per section, except its first heading.
    return ('Heading ', '42') if section['text'] == 'Heading 42' else (section['text'],)


def render_html(documents):
    # These synthetic jobs select English to Ukrainian; literal text has no assigned language.
    result = '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Translation derivative</title></head><body><p>Machine translation derivative; original source retained.</p>'
    for document in documents:
        result += '\n<article><h1 lang="">' + escape(document['title']) + '</h1>'
        for section in document['sections']:
            tag = {'heading': 'h2', 'paragraph': 'p', 'literal': 'pre'}[section['kind']]
            translated_language = '' if section['kind'] == 'literal' else 'uk'
            original_language = '' if section['kind'] == 'literal' else 'en'
            result += f'\n<section lang="{translated_language}"><{tag}>{escape(section["translated"])}</{tag}><details lang="en"><summary>Original</summary><pre lang="{original_language}">{escape(section["text"])}</pre></details></section>'
        result += '\n</article>'
    return result + '\n</body></html>'


def render_legacy_html(documents):
    """Keep synthetic historical fixtures explicitly untagged."""
    value = render_html(documents)
    for attribute in (' lang="en"', ' lang="uk"', ' lang=""'):
        value = value.replace(attribute, '')
    return value


@pytest.fixture
def exported(tmp_path):
    structure = capture_text('## Heading 42\nOlena\n\n```<x>\n```',
                             title='Note <&>', markdown=True)
    structure['documents'].extend(capture_text('bank', title='Second')['documents'])
    documents = structure['documents']
    parts = []
    for index, document in enumerate(documents):
        if index:
            parts.append('\n\n')
        parts.extend(part for section in document['sections'] for part in section_parts(section))
    translated = {'Heading ': 'Заголовок ', '42': '42', 'Olena': 'Олена', 'bank': 'банк'}
    outputs = [translated.get(part, part) for part in parts]
    source, translation = ''.join(parts), ''.join(outputs)
    assert source == '## Heading 42\nOlena\n\n```<x>\n```\n\nbank'
    receipts = [dict(index=i, text=output, source_sha256=probe.digest(part.encode()),
                     translation_sha256=probe.digest(output.encode())) for i, (part, output) in enumerate(zip(parts, outputs))]
    job = dict(id='job', source_text=source, source_language='en', target_language='uk', receipts=receipts,
               structure=structure, profile=dict(provider='libretranslate-local', endpoint='http://127.0.0.1:5000', model='fixture'))
    structured = deepcopy(documents)
    for document in structured:
        for row in document['sections']:
            row['translated'] = ''.join(translated.get(part, part) for part in section_parts(row))
    (tmp_path/'original.txt').write_bytes(source.encode())
    (tmp_path/'translated.txt').write_bytes(translation.encode())
    (tmp_path/'bilingual.txt').write_bytes(('MACHINE TRANSLATION DERIVATIVE; NOT SOURCE QUOTATION AUTHORITY\n\n' + '\n\n'.join('ORIGINAL\n'+p+'\nTRANSLATION\n'+o for p,o in zip(parts,outputs))).encode())
    write_json(tmp_path/'translation.narration.json', dict(kind='research-narration-draft', version=1,
        source_id='translation-source:'+probe.digest(source.encode()), source_text=source,
        source_sha256=probe.digest(source.encode()), reading_sha256=probe.digest(translation.encode()),
        edits=[dict(start=0, end=len(source), before=source, after=translation,
                    reason='Machine translation derivative; not a source quotation', substitutions=[])]))
    write_json(tmp_path/'structured-translation.json', dict(schema='carr-structured-translation-export/1',
        documents=structured, source_is_immutable=True, quotation_authority=False))
    (tmp_path/'structured-bilingual.html').write_bytes(render_html(structured).encode())
    report = dict(schema='carr-translation-export/4', job_id='job', source_sha256=probe.digest(source.encode()),
        documents=2, source_language='en', target_language='uk', quotation_authority=False, source_is_immutable=True,
        local_runtime_identity='not attested by the local API', **job['profile'],
        structure_sha256=probe.digest(json.dumps(job['structure'], ensure_ascii=False, sort_keys=True,
            separators=(',', ':'), allow_nan=False).encode()), chunks=[{k:v for k,v in row.items() if k!='text'} for row in receipts],
        files={name: probe.digest((tmp_path/name).read_bytes()) for name in probe.FILES})
    write_json(tmp_path/'translation-provenance.json', report)
    return tmp_path, job, parts, report


def verify(folder, job, parts):
    probe.verify_export(folder, job)
    probe.verify_export_details(folder, job, parts, section_parts, html_profile='legacy')


def test_exact_all_exports(exported):
    folder, job, parts, _ = exported
    verify(folder, job, parts)


def mutate_export(exported, case):
    folder, job, parts, report = exported
    if case in ('bilingual', 'html'):
        name = 'bilingual.txt' if case == 'bilingual' else 'structured-bilingual.html'
        (folder/name).write_bytes(b'<script>unrelated</script>')
    elif case.startswith('narration'):
        name = 'translation.narration.json'
        value = read_json(folder/name)
        if case == 'narration_text': value['edits'][0]['after'] += 'wrong'
        elif case == 'narration_source': value['source_id'] = 'another-source'
        elif case == 'narration_hash': value['reading_sha256'] = '0'*64
        else: value['edits'][0]['substitutions'] = [{'wrong': True}]
        write_json(folder/name, value)
    elif case == 'section_shift':
        name = 'structured-translation.json'
        value = read_json(folder/name)
        first, second = [row for row in value['documents'][0]['sections']
                         if row['kind'] in ('heading', 'paragraph')]
        second['translated'] = first['translated'][-1:] + second['translated']
        first['translated'] = first['translated'][:-1]
        write_json(folder/name, value)
        (folder/'structured-bilingual.html').write_bytes(render_html(value['documents']).encode())
        report['files']['structured-bilingual.html'] = probe.digest((folder/'structured-bilingual.html').read_bytes())
    else:
        name = None
        if case.startswith('profile'): report[case.split('_')[1]] = 'different'
        elif case == 'structure_hash': report['structure_sha256'] = '0'*64
        elif case == 'chunk_hash': report['chunks'][0]['source_sha256'] = '0'*64
        else: report['chunks'].reverse()
    if name: report['files'][name] = probe.digest((folder/name).read_bytes())
    write_json(folder/'translation-provenance.json', report)


@pytest.mark.parametrize('case', ['bilingual', 'html', 'narration_text', 'narration_source', 'narration_hash',
    'narration_edit', 'section_shift', 'profile_model', 'profile_endpoint', 'profile_provider', 'structure_hash', 'chunk_hash', 'chunk_order'])
def test_rehashed_export_cannot_pass_acceptance(exported, case):
    mutate_export(exported, case)
    folder, job, parts, _ = exported
    with pytest.raises(RuntimeError):
        verify(folder, job, parts)


@pytest.mark.parametrize('method', ['get', 'post'])
@pytest.mark.parametrize('change', ['endpoint', 'fingerprint', 'provider', 'local'])
def test_counter_binds_exact_selected_profile(method, change):
    profile = SimpleNamespace(local=True, provider='libretranslate-local', endpoint='http://127.0.0.1:5000', fingerprint='selected')
    delegate = SimpleNamespace(get=lambda *a, **k: pytest.fail('Unexpected GET'), post=lambda *a, **k: pytest.fail('Unexpected POST'))
    counter = probe.CountedTransport(delegate, profile)
    other = deepcopy(profile)
    setattr(other, change, dict(endpoint='http://127.0.0.1:5001', fingerprint='different', provider='other', local=False)[change])
    with pytest.raises(RuntimeError, match='Unexpected local translation profile'):
        if method == 'get': counter.get(other, '/languages', {})
        else: counter.post(other, '/translate', b'{"q":"text","source":"en","target":"uk","format":"text"}', {})
    assert counter.calls == [] and counter.posts == []


@pytest.mark.parametrize('before,after', [
    ('<html lang="en">', '<html lang="uk">'),
    ('<h1 lang="">', '<h1 lang="uk">'),
    ('<section lang="uk">', '<section lang="en">'),
    ('<section lang=""><pre>', '<section lang="uk"><pre>'),
    ('<details lang="en">', '<details lang="uk">'),
    ('<pre lang="en">', '<pre lang="uk">'),
])
def test_rehashed_html_language_change_is_rejected(exported, before, after):
    folder, job, parts, report = exported
    path = folder / 'structured-bilingual.html'
    original = path.read_text(encoding='utf-8')
    assert before in original
    path.write_text(original.replace(before, after, 1), encoding='utf-8')
    report['files'][path.name] = probe.digest(path.read_bytes())
    write_json(folder / 'translation-provenance.json', report)
    with pytest.raises(RuntimeError, match='Current structured HTML'):
        verify(folder, job, parts)

