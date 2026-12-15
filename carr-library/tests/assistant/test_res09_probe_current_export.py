"""Current service exports qualify independently; no model or network is used."""
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re
from types import SimpleNamespace

import pytest

from carr_library.assistant.translation import translation_approval
from carr_library.assistant.translation_state import job_parts
from carr_library.assistant.translation_structure import capture_text, section_parts, source_text
from tests.assistant.test_res09_chunk_separators import LocalTransport, local_ready
from tests.assistant.test_res09_probe_export_binding import probe, render_html, render_legacy_html


def exported(local_ready, tmp_path, source, *, markdown=False, direction=('en', 'uk')):
    service, profile, _, transport = local_ready
    structure = capture_text(source, title='Note <&>', markdown=markdown)
    structure['documents'].extend(capture_text('Second document.', title='Second')['documents'])
    value = source_text(structure)
    language, target = direction
    identity = service.submit(profile, value, language, target, structure=structure,
        approval=translation_approval(profile, value, language, target, 0, structure=structure))
    assert service.resume(identity)['status'] == 'complete'
    folder = tmp_path / 'export'
    service.export(identity, folder)
    job = service.jobs.load(identity)
    parts, _ = job_parts(job)
    return SimpleNamespace(service=service, identity=identity, transport=transport,
        folder=folder, job=job, parts=parts,
        checkpoint=service.jobs.path(identity).read_bytes(), calls=list(transport.calls))


def verify(value, **kwargs):
    probe.verify_export(value.folder, value.job, parts=value.parts, section_parts=section_parts)
    probe.verify_export_details(value.folder, value.job, value.parts, section_parts, **kwargs)
    assert value.service.jobs.path(value.identity).read_bytes() == value.checkpoint
    assert value.transport.calls == value.calls


def rewrite_html(value, html):
    path = value.folder / 'structured-bilingual.html'
    path.write_bytes(html.encode('utf-8'))
    report_path = value.folder / 'translation-provenance.json'
    report = json.loads(report_path.read_bytes())
    report['files'][path.name] = sha256(path.read_bytes()).hexdigest()
    report_path.write_bytes(json.dumps(report, ensure_ascii=False).encode())


@pytest.mark.parametrize('direction', [('en', 'uk'), ('uk', 'en'), ('auto', 'uk')])
@pytest.mark.parametrize('source,markdown', [
    ('First text.', False),
    ('Before \x60code & <literal>\x60 after.', True),
    ('QX-17 first line.\nSecond line.', False),
    ('First line.\nSecond line QX-17', False),
    ('\x60code\x60\nFirst line.\nSecond line.', True),
    ('First line.\r\nSecond QX-17 line.\r\nThird line.', False),
    ('# Heading \x60code\x60 end\n\nNext paragraph.', True),
    ('# \x60code\x60\n\nNext paragraph.', True),
    ('First.\n\n\x60\x60\x60text\nDO_NOT_SEND(42)\n\x60\x60\x60\n\nLast.', True),
])
def test_current_service_export_qualifies_without_renderer_oracle(local_ready, tmp_path, monkeypatch,
                                                                 source, markdown, direction):
    if direction[0] == 'auto':
        # This fixture previously served only explicit source languages. Supply
        # the required synthetic detection receipt for the retained auto case.
        transport = local_ready[3]
        original_post = transport.post

        def detected_response(*args, **kwargs):
            value = json.loads(original_post(*args, **kwargs))
            value['detectedLanguage'] = {'language': 'en', 'confidence': 100}
            return json.dumps(value).encode('utf-8')

        monkeypatch.setattr(transport, 'post', detected_response)
    value = exported(local_ready, tmp_path, source, markdown=markdown, direction=direction)
    verify(value)


@pytest.mark.parametrize('case', [
    'root_language', 'target_language', 'source_language', 'details_language',
    'title_language', 'all_languages_removed', 'source', 'derivative', 'tag',
    'raw_script', 'extra_content', 'missing_section',
])
def test_rehashed_current_html_corruption_is_rejected(local_ready, tmp_path, case):
    value = exported(local_ready, tmp_path, 'First text.')
    html = (value.folder / 'structured-bilingual.html').read_bytes().decode('utf-8')
    if case == 'root_language':
        changed = html.replace('<html lang="en">', '<html lang="uk">', 1)
    elif case == 'target_language':
        changed = html.replace('<section lang="uk">', '<section lang="en">', 1)
    elif case == 'source_language':
        changed = html.replace('<pre lang="en">', '<pre lang="uk">', 1)
    elif case == 'details_language':
        changed = html.replace('<details lang="en">', '<details lang="uk">', 1)
    elif case == 'title_language':
        changed = html.replace('<h1 lang="">', '<h1 lang="en">', 1)
    elif case == 'all_languages_removed':
        changed = re.sub(r' lang="[^"]*"', '', html)
    elif case == 'source':
        changed = html.replace('<pre lang="en">First text.', '<pre lang="en">Changed text.', 1)
    elif case == 'derivative':
        changed = html.replace('<p>First text.</p>', '<p>Changed text.</p>', 1)
    elif case == 'tag':
        changed = html.replace('<p>First text.</p>', '<h2>First text.</h2>', 1)
    elif case == 'raw_script':
        changed = html.replace('<p>First text.</p>', '<p><script>First text.</script></p>', 1)
    elif case == 'extra_content':
        changed = html.replace('</body>', '<p>Unbound text.</p></body>', 1)
    else:
        changed = re.sub(r'\n<section[^>]*>.*?</section>', '', html, count=1, flags=re.DOTALL)
    assert changed != html
    rewrite_html(value, changed)
    with pytest.raises(RuntimeError):
        verify(value)
    assert value.service.jobs.path(value.identity).read_bytes() == value.checkpoint
    assert value.transport.calls == value.calls


@pytest.mark.parametrize('source', [
    'First paragraph.\n\nSecond paragraph.',
    'First.\n\n\x60\x60\x60text\nDO_NOT_SEND(42)\n\x60\x60\x60\n\nLast.',
    'First.\n# Heading\nLast.',
])
def test_html_cannot_merge_explicit_source_boundaries(local_ready, tmp_path, source):
    value = exported(local_ready, tmp_path, source, markdown=True)
    payload = json.loads((value.folder / 'structured-translation.json').read_bytes())
    rows = payload['documents'][0]['sections']
    original = ''.join(row['text'] for row in rows)
    translated = ''.join(row['translated'] for row in rows)
    forged = ('\n<section lang="uk"><p>' + escape(translated) + '</p>'
              '<details lang="en"><summary>Original</summary><pre lang="en">'
              + escape(original) + '</pre></details></section>')
    html = (value.folder / 'structured-bilingual.html').read_bytes().decode('utf-8')
    heading = '<article><h1 lang="">Note &lt;&amp;&gt;</h1>'
    start = html.index(heading) + len(heading)
    end = html.index('\n</article>', start)
    rewrite_html(value, html[:start] + forged + html[end:])
    with pytest.raises(RuntimeError, match='boundary'):
        verify(value)


def test_legacy_html_requires_explicit_historical_profile(local_ready, tmp_path):
    value = exported(local_ready, tmp_path, 'First text.')
    payload = json.loads((value.folder / 'structured-translation.json').read_bytes())
    rewrite_html(value, render_legacy_html(payload['documents']))
    with pytest.raises(RuntimeError, match='Current structured HTML'):
        verify(value)
    verify(value, html_profile='legacy')
    with pytest.raises(RuntimeError, match='Unsupported structured HTML'):
        verify(value, html_profile='automatic')


@pytest.mark.parametrize('source', [
    'QX-17 first line.\nSecond line.',
    'First line.\nSecond line QX-17',
    '# Heading \x60code\x60 end\n\nNext paragraph.',
])
def test_rehashed_fragmentation_of_proven_html_group_is_rejected(local_ready, tmp_path, source):
    value = exported(local_ready, tmp_path, source, markdown=True)
    payload = json.loads((value.folder / 'structured-translation.json').read_bytes())
    fragments = []
    for row in payload['documents'][0]['sections']:
        tag = 'pre' if row['kind'] == 'literal' else 'h' + str(row['level']) if row['kind'] == 'heading' else 'p'
        translated_language = '' if row['kind'] == 'literal' else 'uk'
        original_language = '' if row['kind'] == 'literal' else 'en'
        fragments.append(f'\n<section lang="{translated_language}"><{tag}>'
            + escape(row['translated']) + f'</{tag}><details lang="en"><summary>Original</summary>'
            + f'<pre lang="{original_language}">' + escape(row['text']) + '</pre></details></section>')
    html = (value.folder / 'structured-bilingual.html').read_bytes().decode('utf-8')
    heading = '<article><h1 lang="">Note &lt;&amp;&gt;</h1>'
    start = html.index(heading) + len(heading)
    end = html.index('\n</article>', start)
    changed = html[:start] + ''.join(fragments) + html[end:]
    assert changed != html
    rewrite_html(value, changed)
    with pytest.raises(RuntimeError, match='group|boundary'):
        verify(value)


@pytest.mark.parametrize('quality_review', [False, True])
def test_full_synthetic_probe_uses_current_service_exports(monkeypatch, tmp_path, quality_review):
    from carr_library import providers
    transport = LocalTransport()
    monkeypatch.setattr(providers, 'DirectTransport', lambda: transport)
    monkeypatch.syspath_prepend(str(Path(probe.__file__).parent))
    report = probe.run('http://127.0.0.1:55123', 'synthetic-only', tmp_path / 'probe',
                       quality_review=quality_review)
    assert report['status'] == 'APPLICATION_PATH_PASS'
    assert [row['direction'] for row in report['directions']] == ['en-uk', 'uk-en']
    assert report['actual_model_inference'] == 'NOT_INDEPENDENTLY_ATTESTED'
    assert report['linguistic_quality'] == 'NOT_RUN'
    assert report['nvda'] == 'NOT_RUN'
    for row in report['directions']:
        if quality_review:
            review = row['quality_review']
            raw = (tmp_path / 'probe' / review['path']).read_bytes()
            assert review['sha256'] == sha256(raw).hexdigest()
            payload = json.loads(raw)
            assert payload['direction'] == row['direction']
            assert review['cases'] == len(payload['cases']) == 32
            assert payload['linguistic_quality'] == 'NOT_RUN'
            assert [case['id'] for case in payload['cases']] == [f'Q{i:03}' for i in range(1, 33)]
        else:
            assert 'quality_review' not in row


@pytest.mark.parametrize('change', ['changed_prefix', 'missing_prefix'])
def test_quality_capture_rechecks_frozen_source_after_export_verification(monkeypatch, tmp_path, change):
    from carr_library import providers
    transport = LocalTransport()
    monkeypatch.setattr(providers, 'DirectTransport', lambda: transport)
    monkeypatch.syspath_prepend(str(Path(probe.__file__).parent))
    original_verify = probe.verify_export_details
    verified = []

    def replace_prefix_after_verification(folder, *args, **kwargs):
        original_verify(folder, *args, **kwargs)
        verified.append(folder)
        path = folder / 'structured-translation.json'
        payload = json.loads(path.read_bytes())
        section = payload['documents'][0]['sections'][0]
        assert section['text'] and 'RES09-Q' not in section['text']
        section['text'] = 'Changed unreviewed prefix.\n' if change == 'changed_prefix' else ''
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')

    monkeypatch.setattr(probe, 'verify_export_details', replace_prefix_after_verification)
    output = tmp_path / 'probe'
    with pytest.raises(RuntimeError, match='Quality source prefix or frozen corpus changed'):
        probe.run('http://127.0.0.1:55123', 'synthetic-only', output, quality_review=True)
    assert verified == [output / 'en-uk']
    assert not list(output.glob('quality-review-*.json'))


@pytest.mark.parametrize('case', ['missing', 'changed', 'attribute', 'nested', 'invented', 'source'])
def test_rehashed_inline_code_markup_corruption_is_rejected(local_ready, tmp_path, case):
    value = exported(local_ready, tmp_path, 'Before `code` after.', markdown=True)
    page = (value.folder / 'structured-bilingual.html').read_bytes().decode('utf-8')
    assert '<code>code</code>' in page
    if case == 'missing':
        changed = page.replace('<code>code</code>', '`code`', 1)
    elif case == 'changed':
        changed = page.replace('<code>code</code>', '<code>wrong</code>', 1)
    elif case == 'attribute':
        changed = page.replace('<code>code</code>', '<code onclick="bad()">code</code>', 1)
    elif case == 'nested':
        changed = page.replace('<code>code</code>', '<code><code>code</code></code>', 1)
    elif case == 'invented':
        changed = page.replace('<code>code</code>', '<code>code</code><code>invented</code>', 1)
    else:
        changed = page.replace('`code`', '<code>code</code>', 1)
    assert changed != page
    rewrite_html(value, changed)
    with pytest.raises(RuntimeError):
        verify(value)
    if case == 'missing':
        verify(value, html_profile='grouped-escaped')
    else:
        with pytest.raises(RuntimeError):
            verify(value, html_profile='grouped-escaped')


def test_current_semantic_html_never_uses_historical_profile_implicitly(local_ready, tmp_path):
    value = exported(local_ready, tmp_path, 'Before `code` after.', markdown=True)
    verify(value)
    with pytest.raises(RuntimeError, match='inline code'):
        verify(value, html_profile='grouped-escaped')


@pytest.mark.parametrize('case', ['missing', 'changed', 'attribute', 'nested', 'extra',
                                  'literal-language', 'unescaped-code'])
def test_rehashed_fenced_code_markup_corruption_is_rejected(local_ready, tmp_path, case):
    value = exported(local_ready, tmp_path, 'Before.\n\n~~~text\nx & <y>\nsecond\n~~~\nAfter.', markdown=True)
    page = (value.folder / 'structured-bilingual.html').read_bytes().decode('utf-8')
    markup = '<code>x &amp; &lt;y&gt;\nsecond\n</code>'
    assert markup in page
    replacements = {
        'missing': 'x &amp; &lt;y&gt;\nsecond\n',
        'changed': '<code>x &amp; &lt;y&gt;\nchanged\n</code>',
        'attribute': '<code onclick="bad()">x &amp; &lt;y&gt;\nsecond\n</code>',
        'nested': '<code><code>x &amp; &lt;y&gt;\nsecond\n</code></code>',
        'extra': markup + '<code>invented</code>',
        'unescaped-code': '<code>x &amp; <y>\nsecond\n</code>',
    }
    changed = (page.replace('<section lang=""><pre><code>', '<section lang="uk"><pre><code>', 1)
               if case == 'literal-language' else page.replace(markup, replacements[case], 1))
    assert changed != page
    rewrite_html(value, changed)
    with pytest.raises(RuntimeError):
        verify(value)


def test_historical_inline_only_profile_requires_explicit_selection(local_ready, tmp_path):
    source = 'Before ' + chr(96) + 'x' + chr(96) + ' now.\n\n~~~text\nline\n~~~\nAfter.'
    value = exported(local_ready, tmp_path, source, markdown=True)
    verify(value)
    page = (value.folder / 'structured-bilingual.html').read_bytes().decode('utf-8')
    grouped = ('\n<section lang=""><pre><code>line\n</code></pre>'
               '<details lang="en"><summary>Original</summary><pre lang="">~~~text\nline\n~~~\n</pre></details></section>')
    assert grouped in page
    old = ''.join('\n<section lang=""><pre>' + escape(part) +
                  '</pre><details lang="en"><summary>Original</summary><pre lang="">' +
                  escape(part) + '</pre></details></section>'
                  for part in ('~~~text\n', 'line\n', '~~~\n'))
    rewrite_html(value, page.replace(grouped, old, 1))
    with pytest.raises(RuntimeError, match='group|boundary'):
        verify(value)
    verify(value, html_profile='inline-code')
    with pytest.raises(RuntimeError):
        verify(value, html_profile='grouped-escaped')
