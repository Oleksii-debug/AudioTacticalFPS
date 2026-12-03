"""Current CSL owner and actual fixed formatting children; no Office claim."""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess

import pytest

from carr_library.citations import csl, word_transport as transport
from carr_library.citations.word_records import validate_interchange

_spec = importlib.util.spec_from_file_location(
    'current_word_format_fixtures', Path(__file__).with_name('word_fixtures.py'))
fixture = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fixture)


CUSTOM_SOURCE = '''<style xmlns="http://purl.org/net/xbiblio/csl"
version="1.0" class="in-text"><info><title>Captured local Word style</title>
<id>urn:uuid:4991f1d9-1dc5-4ced-995c-572015e883be</id>
<updated>2026-11-26T00:00:00Z</updated></info>
<citation><layout prefix="[" suffix="]"><text variable="title"/></layout></citation>
<bibliography><layout><text variable="title" font-style="italic"/></layout></bibliography>
</style>'''


def observe_children(monkeypatch):
    children = []
    if os.name == 'nt':
        from carr_library.audio.windows_job import JobProcess
        selected = JobProcess
    else:
        selected = subprocess.Popen
    original = selected.__init__

    def observe(child, *args, **kwargs):
        original(child, *args, **kwargs)
        children.append(child)
    monkeypatch.setattr(selected, '__init__', observe)
    return children


def quiescent(children):
    assert children and all(child.poll() is not None for child in children)
    for child in children:
        for name in ('stdout', 'stderr'):
            stream = getattr(child, name, None)
            assert stream is None or stream.closed
        if os.name == 'nt':
            assert child._job is None


def cluster(*, note=None):
    return transport.CitationCluster(
        (transport.CitationRequest('ref', locator='12', locator_verified=True),),
        fixture.CITATION, note)


@pytest.mark.parametrize('style,note', [('apa', None), ('ieee', None), ('chicago-note', 7)])
def test_actual_fixed_child_preserves_current_style_context_and_installed_provenance(tmp_path, monkeypatch, style, note):
    children = observe_children(monkeypatch)
    original = transport.run_process
    captured = []
    monkeypatch.setenv('PYTHONPATH', 'untrusted-import-root')
    monkeypatch.setenv('PYTHONHOME', 'untrusted-runtime-root')
    monkeypatch.setenv('__PYVENV_LAUNCHER__', 'untrusted-launcher')

    def run(argv, **options):
        captured.append((tuple(argv), options))
        assert argv[1:3] == ['-I', '-B'] and argv[4] == '--format' and len(argv) == 6
        assert Path(argv[3]).name == 'word_worker.py'
        assert options['owned_tree'] is True and options['budget'].timeout == 30
        assert not ({key.casefold() for key in options['env']}
                    & {'pythonpath', 'pythonhome', 'pythonexecutable', '__pyvenv_launcher__'})
        return original(argv, **options)
    monkeypatch.setattr(transport, 'run_process', run)
    references = [dict(fixture.reference(), title='Source \u041a\u0438\u0457\u0432 \U0001f600')]
    before = deepcopy(references)
    result = transport.render_interchange(references, style=style, locale='en-US',
        citations=(cluster(note=note),), directory=tmp_path)
    assert validate_interchange(result) is result
    assert result['references'] == before and references == before
    assert result['style']['id'] == style
    selected = next(row for row in csl.available_styles() if row.id == style)
    assert result['style']['sha256'] == csl._HASHES['styles/' + selected.filename]
    assert result['processor']['sha256'] == csl._HASHES['_vendor_citeproc/citeproc.js']
    assert result['processor']['name'] == 'citeproc-js' and result['attribution'] == csl.ATTRIBUTION
    assert result['clusters'][0]['id'] == fixture.CITATION
    assert result['clusters'][0]['note_index'] == note
    assert result['clusters'][0]['locator_evidence'] == [
        {'reference_id': 'ref', 'locator_verified': True}]
    assert result['citations'][0]['note_index'] == note
    assert '12' in result['citations'][0]['text'] and result['bibliography_parameters'] == {}
    assert len(captured) == len(children) == 1
    quiescent(children)


def test_actual_custom_style_is_captured_xml_not_a_path_or_second_engine(tmp_path, monkeypatch):
    children = observe_children(monkeypatch)
    source = CUSTOM_SOURCE.encode('utf-8')
    selected = csl.load_custom_style(source)
    result = transport.render_interchange([fixture.reference()], style=selected, locale='en-US',
        citations=(cluster(),), directory=tmp_path)
    request, _ = transport.read_json_snapshot(tmp_path / 'format-request.json')
    assert request['style']['source'].encode('utf-8') == source
    assert request['style']['sha256'] == sha256(source).hexdigest()
    assert result['style']['id'] == selected.info.id
    assert result['style']['sha256'] == selected.sha256
    assert result['style']['source'] == 'Explicit local CSL snapshot'
    assert not list(tmp_path.glob('*.csl'))
    assert result['references'] == [fixture.reference()] and len(children) == 1
    quiescent(children)


@pytest.mark.parametrize('mutation', ['request', 'reference', 'processor', 'directory'])
def test_real_child_reply_requires_fresh_complete_request_and_directory_authority(tmp_path, monkeypatch, mutation):
    stage = tmp_path / 'stage'
    stage.mkdir()
    children = observe_children(monkeypatch)
    original = transport.run_process

    def run(argv, **options):
        result = original(argv, **options)
        quiescent(children)
        request = stage / 'format-request.json'
        reply = stage / 'format-result.json'
        if mutation == 'directory':
            old = tmp_path / 'old-stage'
            stage.rename(old)
            stage.mkdir()
            shutil.copyfile(old / request.name, request)
            shutil.copyfile(old / reply.name, reply)
        else:
            path = request if mutation == 'request' else reply
            value, _ = transport.read_json_snapshot(path)
            if mutation == 'request':
                value['references'][0]['title'] = 'Changed after the child read'
            elif mutation == 'reference':
                value['references'][0]['title'] = 'Changed returned source'
            else:
                value['processor']['sha256'] = '0' * 64
            path.unlink()
            transport.atomic_json(path, value)
        return result
    monkeypatch.setattr(transport, 'run_process', run)
    references = [fixture.reference()]
    before = deepcopy(references)
    with pytest.raises(ValueError, match='changed|differs'):
        transport.render_interchange(references, style='apa', locale='en-US',
            citations=(cluster(),), directory=stage)
    assert references == before and len(children) == 1
    quiescent(children)


@pytest.mark.parametrize('stop', ['return', 'interrupt', 'deadline'])
def test_actual_current_format_child_settles_before_original_stop_is_delivered(tmp_path, monkeypatch, stop):
    children = observe_children(monkeypatch)
    error = InterruptedError('Exact current callback stop') if stop == 'interrupt' else TimeoutError(
        'Exact current callback deadline')

    def cancelled():
        if not children:
            return False
        if stop == 'return':
            return True
        raise error
    with pytest.raises(InterruptedError if stop != 'deadline' else TimeoutError) as caught:
        transport.render_interchange([fixture.reference()], style='apa', locale='en-US',
            citations=(cluster(),), directory=tmp_path, cancelled=cancelled)
    if stop != 'return':
        assert caught.value is error
    assert len(children) == 1
    quiescent(children)


@pytest.mark.parametrize('bad', ['duplicate-item', 'missing-reference', 'unverified-locator',
                                 'uninstalled-style', 'forged-custom-style', 'long-timeout', 'boolean-timeout'])
def test_current_csl_admission_refuses_before_any_child_or_transport_publication(tmp_path, monkeypatch, bad):
    monkeypatch.setattr(transport, 'run_process',
        lambda *args, **kwargs: pytest.fail('Invalid current CSL authority launched a child.'))
    items = (cluster(),)
    style, timeout = 'apa', 30
    if bad == 'duplicate-item':
        items = (replace(cluster(), items=cluster().items * 2),)
    elif bad == 'missing-reference':
        items = (replace(cluster(), items=(transport.CitationRequest('absent'),)),)
    elif bad == 'unverified-locator':
        items = (replace(cluster(), items=(transport.CitationRequest('ref', locator='12'),)),)
    elif bad == 'uninstalled-style':
        style = 'chicago-notes'
    elif bad == 'forged-custom-style':
        style = replace(csl.load_custom_style(CUSTOM_SOURCE), sha256='0' * 64)
    elif bad == 'long-timeout':
        timeout = 31
    else:
        timeout = True
    references = [fixture.reference()]
    before = deepcopy(references)
    with pytest.raises(ValueError):
        transport.render_interchange(references, style=style, locale='en-US',
            citations=items, directory=tmp_path, timeout=timeout)
    assert references == before and list(tmp_path.iterdir()) == []


@pytest.mark.parametrize('change', ['exact', 'bytes', 'hardlink'])
def test_current_upstream_provenance_uses_exact_regular_held_bytes(tmp_path, monkeypatch, change):
    source = csl._ROOT / '_vendor_citeproc' / 'UPSTREAM.json'
    raw = source.read_bytes()
    directory = tmp_path / '_vendor_citeproc'
    directory.mkdir()
    target = directory / 'UPSTREAM.json'
    target.write_bytes(raw)
    if change == 'bytes':
        target.write_bytes(raw + b' ')
    elif change == 'hardlink':
        os.link(target, tmp_path / 'alias.json')
    monkeypatch.setattr(csl, '_ROOT', tmp_path)
    if change == 'exact':
        manifest, processor = transport._provenance()
        assert processor['revision'] == manifest['processor']['git_revision']
        assert processor['sha256'] == csl._HASHES['_vendor_citeproc/citeproc.js']
    else:
        with pytest.raises(ValueError):
            transport._provenance()
    assert source.read_bytes() == raw


@pytest.mark.parametrize('change', ['same-name', 'hardlink'])
def test_current_create_only_records_and_held_reads_preserve_original_bytes(tmp_path, change):
    path = tmp_path / 'record.json'
    transport.atomic_json(path, {'value': '\u041a\u0438\u0457\u0432 \U0001f600'})
    raw = path.read_bytes()
    value, digest = transport.read_json_snapshot(path)
    assert value == {'value': '\u041a\u0438\u0457\u0432 \U0001f600'} and digest == sha256(raw).hexdigest()
    if change == 'same-name':
        with pytest.raises(FileExistsError):
            transport.atomic_json(path, {'value': 'replacement'})
    else:
        os.link(path, tmp_path / 'alias.json')
        with pytest.raises(ValueError):
            transport.read_json_snapshot(path)
    assert path.read_bytes() == raw


@pytest.mark.parametrize('markup,plain,fragment', [
    ('<div class="csl-entry"><i>Title</i></div>', 'Title', '<i>Title</i>'),
    ('<div class="csl-left-margin">[1]</div><div class="csl-right-inline">Title</div>',
     '[1] Title', '[1] Title'),
    ('<span style="font-variant: small-caps;">Smith</span>', 'Smith',
     '<span style="font-variant:small-caps">Smith</span>'),
    ('<b>\u041a\u0438\u0457\u0432 \U0001f600 &amp; text</b>', '\u041a\u0438\u0457\u0432 \U0001f600 & text', '<b>'),
    ('<script>active()</script><a href="https://example.invalid">literal</a>',
     'literal', 'literal'),
])
def test_current_inline_projection_keeps_text_without_new_layout_or_active_markup(markup, plain, fragment):
    actual, html = transport.safe_markup(markup)
    assert actual == plain and fragment in html
    assert 'script' not in html and 'href=' not in html and 'active()' not in html
