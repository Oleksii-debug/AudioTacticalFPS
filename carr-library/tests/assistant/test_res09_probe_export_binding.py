"""Reject rehashed semantic corruption; no actual model or full application."""
from copy import deepcopy
from html import escape
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import pytest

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


def render_html(documents, *, source='en', target='uk'):
    # Fixtures specify their presentation blocks explicitly. This helper does
    # not discover source groups or invoke either renderer under test.
    result = '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Translation derivative</title></head><body><p>Machine translation derivative; original source retained.</p>'
    for document in documents:
        result += '\n<article><h1 lang="">' + escape(document['title']) + '</h1>'
        for section in document['sections']:
            tag = {'heading': 'h2', 'paragraph': 'p', 'literal': 'pre'}[section['kind']]
            literal = section['kind'] == 'literal'
            translated_language = '' if literal else target
            original_language = '' if literal or source == 'auto' else source
            body = escape(section['translated'])
            if section.get('code'):
                body = '<code>' + body + '</code>'
            result += f'\n<section lang="{translated_language}"><{tag}>{body}</{tag}><details lang="en"><summary>Original</summary><pre lang="{original_language}">{escape(section["text"])}</pre></details></section>'
        result += '\n</article>'
    return result + '\n</body></html>'


@pytest.fixture
def exported(tmp_path):
    documents = [dict(title='Note <&>', sections=[dict(kind='heading', level=2, text='Heading 42'),
                  dict(kind='paragraph', text='Olena'), dict(kind='literal', text='\n'),
                  dict(kind='literal', text='```text\n'),
                  dict(kind='literal', text='KEEP_LITERAL_42 <x> &amp;\n'),
                  dict(kind='literal', text='```\n')]),
                 dict(title='Second', sections=[dict(kind='paragraph', text='bank '),
                  dict(kind='literal', text='QX-17'), dict(kind='paragraph', text=' river')])]
    parts = ['Heading ', '42', 'Olena', '\n', '```text\n', 'KEEP_LITERAL_42 <x> &amp;\n',
             '```\n', '\n\n', 'bank ', 'QX-17', ' river']
    outputs = ['Заголовок ', '42', 'Олена', *parts[3:8], 'банк ', 'QX-17', ' річка']
    source, translation = ''.join(parts), ''.join(outputs)
    receipts = [dict(index=i, text=output, source_sha256=probe.digest(part.encode()),
                     translation_sha256=probe.digest(output.encode())) for i, (part, output) in enumerate(zip(parts, outputs))]
    job = dict(id='job', source_text=source, source_language='en', target_language='uk', receipts=receipts,
               structure={'documents': documents}, profile=dict(provider='libretranslate-local', endpoint='http://127.0.0.1:5000', model='fixture'))
    structured = deepcopy(documents)
    for row, output in zip(structured[0]['sections'] + structured[1]['sections'],
                           [outputs[0]+outputs[1], *outputs[2:7], *outputs[8:]]):
        row['translated'] = output
    # These are the prescribed display blocks, independent of the source
    # section grouping implemented by the probe or application.
    presentation = deepcopy(structured)
    presentation[0]['sections'][3:] = [dict(kind='literal', code=True,
        text='```text\nKEEP_LITERAL_42 <x> &amp;\n```\n', translated='KEEP_LITERAL_42 <x> &amp;\n')]
    presentation[1]['sections'] = [dict(kind='paragraph',
        text='bank QX-17 river', translated='банк QX-17 річка')]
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
    (tmp_path/'structured-bilingual.html').write_bytes(render_html(presentation).encode())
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
    probe.verify_export_details(folder, job, parts, section_parts)


def test_exact_all_exports(exported):
    folder, job, parts, _ = exported
    verify(folder, job, parts)


@pytest.mark.parametrize('source,target', [('en', 'uk'), ('uk', 'en'), ('auto', 'uk')])
def test_exact_selected_html_language_direction(exported, source, target):
    folder, job, parts, report = exported
    job.update(source_language=source, target_language=target)
    report.update(source_language=source, target_language=target)
    path = folder / 'structured-bilingual.html'
    page = path.read_text(encoding='utf-8').replace('<section lang="uk">', f'<section lang="{target}">')
    page = page.replace('<pre lang="en">', f'<pre lang="{"" if source == "auto" else source}">')
    path.write_bytes(page.encode())
    report['files'][path.name] = probe.digest(path.read_bytes())
    write_json(folder / 'translation-provenance.json', report)
    verify(folder, job, parts)


def mutate_export(exported, case):
    folder, job, parts, report = exported
    if case.startswith('html_'):
        name = 'structured-bilingual.html'
        substitutions = {
            'html_document_language': ('<html lang="en">', '<html lang="uk">'),
            'html_title_language': ('<h1 lang="">', '<h1 lang="uk">'),
            'html_target_language': ('<section lang="uk">', '<section lang="en">'),
            'html_source_language': ('<pre lang="en">', '<pre lang="uk">'),
            'html_literal_language': ('<section lang=""><pre><code>', '<section lang="uk"><pre><code>'),
            'html_code_escape': ('&lt;x&gt;', '<x>'),
            'html_code_text': ('KEEP_LITERAL_42', 'KEEP_LITERAL_43'),
            'html_code_boundary': ('<pre><code>', '<pre>'),
            'html_identifier_boundary': ('<p>банк QX-17 річка</p>', '<p>банк </p><pre>QX-17</pre><p> річка</p>'),
        }
        old, new = substitutions[case]
        page = (folder/name).read_text(encoding='utf-8')
        assert old in page
        (folder/name).write_bytes(page.replace(old, new, 1).encode())
    elif case in ('bilingual', 'html'):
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
        first, second = value['documents'][0]['sections'][:2]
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
    'narration_edit', 'section_shift', 'profile_model', 'profile_endpoint', 'profile_provider', 'structure_hash', 'chunk_hash', 'chunk_order',
    'html_document_language', 'html_title_language', 'html_target_language', 'html_source_language',
    'html_literal_language', 'html_code_escape', 'html_code_text', 'html_code_boundary', 'html_identifier_boundary'])
def test_rehashed_export_cannot_pass_acceptance(exported, case):
    mutate_export(exported, case)
    folder, job, parts, _ = exported
    with pytest.raises(RuntimeError, match='Structured HTML derivative changed' if case.startswith('html_') else None):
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
