"""Real loopback HTTP, actual DirectTransport/Gateway and SQLite receipts.

Only the server is synthetic. No external provider, credential, or model is used.
"""
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from threading import Event, Thread
from time import monotonic
from types import SimpleNamespace

import pytest
from carr_library.providers import (BudgetLedger, JobApproval, LocalTranslationRequest,
                                    ProviderError, ProviderGateway, ProviderProfile,
                                    decode_translation_response)


def encoded(value):
    return json.dumps(value, ensure_ascii=False).encode('utf-8')


class ForbiddenVault:
    def get(self, *args):
        pytest.fail('A local request must not retrieve credentials.')


@contextmanager
def endpoint(reply):
    requests = []
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def handle_one(self):
            body = self.rfile.read(int(self.headers.get('Content-Length', 0)))
            requests.append((self.command, self.path, dict(self.headers), body))
            response = reply(self.command, self.path, body)
            if response is None:
                return
            status, content_type, payload, length = response
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(length if length is not None else len(payload)))
            if status == 302:
                self.send_header('Location', '/must-not-follow')
            self.end_headers()
            self.wfile.write(payload)
        do_GET = do_POST = handle_one
    with HTTPServer(('127.0.0.1', 0), Handler) as server:
        worker = Thread(target=server.serve_forever, kwargs={'poll_interval':0.02}, daemon=True)
        worker.start()
        try:
            yield SimpleNamespace(origin='http://127.0.0.1:'+str(server.server_port), requests=requests)
        finally:
            server.shutdown()
            worker.join(timeout=3)
            assert not worker.is_alive()


def gateway(tmp_path, server, request):
    profile = ProviderProfile('local','Synthetic server','libretranslate-local',server.origin,'fixture',('translation',),local=True)
    ledger = BudgetLedger(tmp_path/'operations.sqlite')
    approval = JobApproval('job',profile.fingerprint,(request.fingerprint(profile),),allow_loopback=True)
    obj = ProviderGateway(ledger, vault=ForbiddenVault())
    return SimpleNamespace(profile=profile, ledger=ledger, approval=approval, obj=obj, request=request)


def perform(g, **kw):
    return g.obj.perform(g.profile,g.request,approval=kw.pop('approval',g.approval),operation_id='op',
                         estimated_micros=kw.pop('estimated_micros',0),**kw)


def assert_single_completed(g, raw):
    assert g.ledger.report('job') == [dict(id='op',job='job',request_hash=g.request.fingerprint(g.profile),
        estimate_micros=0,state='complete',output_sha256=sha256(raw).hexdigest())]


def assert_no_credential(headers):
    assert not {'authorization','x-goog-api-key','xi-api-key','cookie','proxy-authorization'} & {k.lower() for k in headers}


def test_real_discovery_is_get_and_has_no_text_or_credentials(tmp_path):
    value=[{'code':'uk','name':'Українська','targets':['en']},{'code':'en','name':'English','targets':['uk']}]
    with endpoint(lambda *args:(200,'application/json; charset=utf-8',encoded(value),None)) as server:
        g=gateway(tmp_path,server,LocalTranslationRequest(operation='languages'))
        raw=perform(g)
        assert decode_translation_response(g.request,raw,profile=g.profile)['languages']==[
            {'language':r['code'],'name':r['name'],'targets':r['targets']} for r in value]
        assert_single_completed(g,raw)
        method,path,headers,body=server.requests[0]
        assert (method,path,body)==('GET','/languages',b'')
        assert_no_credential(headers)
        assert len(server.requests)==1


@pytest.mark.parametrize('source,target,detected',[('uk','en',None),('en','uk',None),('auto','en','uk'),('auto','uk','en')])
def test_real_utf8_translation_and_exact_zero_budget_receipt(tmp_path,source,target,detected):
    example='Олена, 17 — Kyiv. “Bank”, берег, банк. <literal> &amp;\r\n'
    text=(example*100)[:4500]
    output='Synthetic derivative — 42, &amp;, “цитата”.'
    value={'translatedText':output}
    if detected:value['detectedLanguage']={'language':detected,'confidence':99}
    with endpoint(lambda *args:(200,'application/json',encoded(value),None)) as server:
        g=gateway(tmp_path,server,LocalTranslationRequest(text,source,target))
        raw=perform(g)
        assert decode_translation_response(g.request,raw,profile=g.profile)=={'text':output,'detected_source':detected}
        assert_single_completed(g,raw)
        method,path,headers,body=server.requests[0]
        assert (method,path)==('POST','/translate')
        assert json.loads(body.decode('utf-8'))=={'q':text,'source':source,'target':target,'format':'text'}
        assert_no_credential(headers)
        with pytest.raises(ProviderError):perform(g)
        assert len(server.requests)==1
        assert_single_completed(g,raw)


@pytest.mark.parametrize('case',['redirect','wrong_type','truncated','malformed','missing_detection','oversized'])
def test_real_failed_response_is_uncertain_and_never_automatically_replayed(tmp_path,case):
    good=encoded({'translatedText':'Synthetic derivative'})
    responses={'redirect':(302,'application/json',good,None), 'wrong_type':(200,'text/html',good,None),
        'truncated':(200,'application/json',good,len(good)+10), 'malformed':(200,'application/json',b'{',None),
        'missing_detection':(200,'application/json',good,None), 'oversized':(200,'application/json',good,1048577)}
    with endpoint(lambda *args:responses[case]) as server:
        g=gateway(tmp_path,server,LocalTranslationRequest('Привіт','auto' if case=='missing_detection' else 'uk','en'))
        with pytest.raises(ProviderError):perform(g)
        rows=g.ledger.report('job')
        assert len(rows)==1 and rows[0]['state']=='uncertain' and rows[0]['output_sha256'] is None
        assert rows[0]['estimate_micros']==0
        with pytest.raises(ProviderError):perform(g)
        assert len(server.requests)==1 and g.ledger.report('job')==rows


@pytest.mark.parametrize('case',['no_consent','paid_budget','paid_estimate','wrong_mode','wrong_hash','cancelled'])
def test_real_gateway_blocks_unapproved_local_requests_without_network(tmp_path,case):
    with endpoint(lambda *args:(200,'application/json',encoded({'translatedText':'Synthetic'}),None)) as server:
        g=gateway(tmp_path,server,LocalTranslationRequest('Привіт','uk','en'))
        options={}
        if case=='no_consent':options['approval']=replace(g.approval,allow_loopback=False)
        elif case=='paid_budget':options['approval']=replace(g.approval,budget_micros=1)
        elif case=='paid_estimate':options['estimated_micros']=1
        elif case=='wrong_mode':options['approval']=replace(g.approval,mode='APPROVED_REMOTE')
        elif case=='wrong_hash':options['approval']=replace(g.approval,request_hashes=('f'*64,))
        else:options['cancelled']=lambda:True
        with pytest.raises(ProviderError):perform(g,**options)
        assert server.requests==[] and g.ledger.report('job')==[]


def test_real_unsent_reservation_can_resume_once(tmp_path):
    with endpoint(lambda *args:(200,'application/json',encoded({'translatedText':'Synthetic'}),None)) as server:
        g=gateway(tmp_path,server,LocalTranslationRequest('Привіт','uk','en'))
        checks=iter((False,True))
        with pytest.raises(ProviderError,match='No request was sent'):
            perform(g,cancelled=lambda:next(checks))
        rows=g.ledger.report('job')
        assert len(rows)==1 and rows[0]['state']=='cancelled_before_send' and server.requests==[]
        raw=perform(g)
        assert_single_completed(g,raw)
        assert len(server.requests)==1


def test_real_quiet_local_inference_stops_without_replaying_sent_request(tmp_path):
    received, release = Event(), Event()

    def quiet_reply(*args):
        # A non-streaming model has accepted the request but has not emitted
        # even the first response byte. No model or elapsed clock is mocked.
        received.set()
        release.wait(timeout=5)
        return None

    with endpoint(quiet_reply) as server:
        g = gateway(tmp_path, server, LocalTranslationRequest('Привіт', 'uk', 'en'))
        try:
            started = monotonic()
            with pytest.raises(ProviderError):
                perform(g, cancelled=received.is_set)
            assert received.is_set()
            assert monotonic() - started < 2
            rows = g.ledger.report('job')
            assert len(rows) == 1 and rows[0]['state'] == 'uncertain'
            assert rows[0]['estimate_micros'] == 0 and rows[0]['output_sha256'] is None
            with pytest.raises(ProviderError):
                perform(g)
            assert len(server.requests) == 1 and g.ledger.report('job') == rows
        finally:
            release.set()



@pytest.mark.parametrize('source,target,words', [
    ('en', 'uk', ('Review', 'article', 'now', 'Olena 42: bank and bridge.')),
    ('uk', 'en', ('Огляд', 'стаття', 'зараз', 'Олена 42: замок та міст.')),
])
def test_local_mixed_heading_reopens_without_replay_and_refuses_changed_inventory(
        tmp_path, source, target, words):
    # Reuse the actual numeric-loopback HTTP fixture, not a second fake gateway.
    from copy import deepcopy
    from html import escape
    from carr_library.assistant.translation import TranslationService, language_approval, translation_approval
    from carr_library.assistant.translation_structure import capture_text, parts_and_mask
    from carr_library.providers import BudgetLedger, ProfileStore, ProviderGateway, ProviderProfile
    from tests.assistant.test_translation import Vault

    root = tmp_path / 'local-heading'
    root.mkdir()
    catalog = [dict(code='en', name='English', targets=['uk']),
               dict(code='uk', name='Українська', targets=['en'])]

    def reply(method, path, body):
        if (method, path) == ('GET', '/languages'):
            return 200, 'application/json', encoded(catalog), None
        if (method, path) == ('POST', '/translate'):
            value = json.loads(body)
            return 200, 'application/json', encoded({'translatedText': 'T: ' + value['q']}), None
        return 404, 'application/json', b'{}', None

    with endpoint(reply) as server:
        vault = Vault()
        vault.on_get = lambda: pytest.fail('Local translation must not retrieve credentials.')
        profiles = ProfileStore(root / 'api-connections.json', vault)
        profile = profiles.save(ProviderProfile(
            'local-heading', 'Synthetic local model', 'libretranslate-local',
            server.origin, 'fixture', ('translation',), local=True))
        gateway = ProviderGateway(BudgetLedger(root / 'api-operations.sqlite'), vault=vault)
        service = TranslationService(root, gateway=gateway, profiles=profiles)
        service.refresh_languages(profile, approval=language_approval(profile))

        code = chr(96) + 'keep_this(12)' + chr(96)
        first, label, last, paragraph = words
        value = (f'## {first} {code} QX-17 [{label}](https://a.invalid/a(b)) {last} ##\r\n'
                 f'\r\n{paragraph}')
        document = capture_text(value, markdown=True)
        parts, mask = parts_and_mask(value, document)
        expected = [part for part, remote in zip(parts, mask) if remote]
        assert expected == list(words)

        def posted():
            return [json.loads(body) for method, path, _, body in server.requests
                    if (method, path) == ('POST', '/translate')]

        preview = service.preview(profile, value, source, target, structure=document)
        assert preview['calls'] == len(expected) and preview['estimated_cost'] == '0'
        approval = translation_approval(profile, value, source, target, 0, structure=document)
        assert approval.mode == 'LOCAL_ONLY' and approval.budget_micros == 0
        identity = service.submit(profile, value, source, target, approval=approval, structure=document)
        assert not posted()

        stop = Event()

        def progress(*args):
            if posted():
                stop.set()

        assert service.resume(identity, cancelled=stop.is_set, progress=progress)['status'] == 'paused'
        assert [row['q'] for row in posted()] == expected[:1]
        paused = deepcopy(service.jobs.load(identity))
        accepted = deepcopy(paused['receipts'])

        # A fresh, well-formed but changed inventory must not authorize remaining chunks.
        catalog[0]['name'] = 'English changed'
        service.refresh_languages(profile, approval=language_approval(profile))
        with pytest.raises(ValueError, match='inventory changed'):
            service.resume(identity)
        assert service.jobs.load(identity) == paused
        assert [row['q'] for row in posted()] == expected[:1]

        catalog[0]['name'] = 'English'
        service.refresh_languages(profile, approval=language_approval(profile))
        reopened = TranslationService(root, gateway=gateway, profiles=profiles)
        assert reopened.resume(identity)['status'] == 'complete'
        reopened.resume(identity)
        assert [row['q'] for row in posted()] == expected
        assert all(row['source'] == source and row['target'] == target for row in posted())
        job = reopened.jobs.load(identity)
        assert job['receipts'][:len(accepted)] == accepted
        assert job['source_text'] == value and job['structure'] == document
        for part, remote, allocation, receipt in zip(parts, mask, job['allocations'], job['receipts']):
            if remote:
                assert allocation == 0 and receipt['operation_id'] is not None
            else:
                assert allocation is None and receipt['text'] == part and receipt['operation_id'] is None
        ledger = gateway.ledger.report(identity)
        assert len(ledger) == len(expected)
        assert all(row['estimate_micros'] == 0 and row['state'] == 'complete' for row in ledger)
        for _, _, headers, _ in server.requests:
            assert_no_credential(headers)
        destination = tmp_path / 'heading-export'
        reopened.export(identity, destination)
        assert (destination / 'original.txt').read_bytes() == value.encode('utf-8')
        derivative = ''.join('T: ' + part if remote else part for part, remote in zip(parts, mask))
        assert (destination / 'translated.txt').read_bytes() == derivative.encode('utf-8')
        page = (destination / 'structured-bilingual.html').read_text(encoding='utf-8')
        assert '<html lang="en">' in page
        assert page.count('<h2>') == 1
        assert page.count(f'<section lang="{target}"><h2>') == 1
        translated_heading = (f'T: {escape(first)} <code>keep_this(12)</code> '
            f'QX-17 [T: {escape(label)}](https://a.invalid/a(b)) T: {escape(last)}')
        original_heading = f'{first} {code} QX-17 [{label}](https://a.invalid/a(b)) {last}'
        assert (f'<section lang="{target}"><h2>{translated_heading}</h2>'
                '<details lang="en"><summary>Original</summary>'
                f'<pre lang="{source}">{escape(original_heading)}</pre></details></section>') in page
        assert page.count('<code>keep_this(12)</code>') == 1
        assert code in page and 'https://a.invalid/a(b)' in page


@pytest.mark.parametrize('source,target,words', [
    ('en', 'uk', ('Review the chapter.', 'Keep this', 'unchanged.', 'Read', 'Second paragraph.')),
    ('uk', 'en', ('Перегляньте розділ.', 'Залиште це', 'без змін.', 'Читайте', 'Другий абзац.')),
])
@pytest.mark.parametrize('ending', ['\n', '\r\n', '\r'], ids=['lf', 'crlf', 'cr'])
def test_multiline_paragraph_resume_and_offline_export(tmp_path, source, target, words, ending):
    """Use durable jobs and real HTTP; the synthetic reply only marks translated prose."""
    from copy import deepcopy
    from html import escape
    from carr_library.assistant.translation import TranslationService, language_approval, translation_approval
    from carr_library.assistant.translation_structure import capture_text
    from carr_library.providers import ProfileStore
    from tests.assistant.test_translation import Vault

    root = tmp_path / 'багаторядковий-переклад'
    root.mkdir()
    first, before_code, after_code, before_link, last = words
    code = '`keep_this(12)`'
    link = '<https://a.invalid/a(b)>'
    original = (f'QX-17 {first}{ending}{before_code} {code} '
                f'{after_code}{ending}{before_link} {link}{ending}{ending}{last}')
    expected_requests = [first + ending + before_code, after_code + ending + before_link, last]
    expected_first = (f'QX-17 T: {first}{ending}{before_code} {code} '
                      f'T: {after_code}{ending}{before_link} {link}')
    derivative = expected_first + ending + ending + 'T: ' + last
    catalog = [dict(code='en', name='English', targets=['uk']),
               dict(code='uk', name='Українська', targets=['en'])]

    def reply(method, path, body):
        if (method, path) == ('GET', '/languages'):
            return 200, 'application/json', encoded(catalog), None
        if (method, path) == ('POST', '/translate'):
            request = json.loads(body)
            return 200, 'application/json', encoded({'translatedText': 'T: ' + request['q']}), None
        return 404, 'application/json', b'{}', None

    with endpoint(reply) as server:
        vault = Vault()
        vault.on_get = lambda: pytest.fail('A local job must not retrieve credentials.')
        profiles = ProfileStore(root / 'api-connections.json', vault)
        profile = profiles.save(ProviderProfile(
            'multiline-local', 'Synthetic local model', 'libretranslate-local',
            server.origin, 'fixture', ('translation',), local=True))
        gateway = ProviderGateway(BudgetLedger(root / 'api-operations.sqlite'), vault=vault)
        service = TranslationService(root, gateway=gateway, profiles=profiles)
        service.refresh_languages(profile, approval=language_approval(profile))
        document = capture_text(original, markdown=True)
        before_structure = deepcopy(document)
        approval = translation_approval(profile, original, source, target, 0, structure=document)
        identity = service.submit(profile, original, source, target, approval=approval, structure=document)

        def posted():
            return [json.loads(body) for method, path, _, body in server.requests
                    if (method, path) == ('POST', '/translate')]

        stop = Event()

        def progress(*args):
            if posted():
                stop.set()

        assert service.resume(identity, cancelled=stop.is_set, progress=progress)['status'] == 'paused'
        assert [row['q'] for row in posted()] == expected_requests[:1]
        accepted = deepcopy(service.jobs.load(identity)['receipts'])
        reopened = TranslationService(root, gateway=gateway, profiles=profiles)
        assert reopened.resume(identity)['status'] == 'complete'
        reopened.resume(identity)
        assert [row['q'] for row in posted()] == expected_requests
        assert all(row['source'] == source and row['target'] == target for row in posted())
        assert all('QX-17' not in row['q'] and code not in row['q'] and link not in row['q']
                   for row in posted())
        job = reopened.jobs.load(identity)
        assert job['receipts'][:len(accepted)] == accepted
        assert job['source_text'] == original and job['structure'] == before_structure
        assert document == before_structure
        for _, _, headers, _ in server.requests:
            assert_no_credential(headers)
        ledger = gateway.ledger.report(identity)
        assert len(ledger) == 3
        assert all(row['estimate_micros'] == 0 and row['state'] == 'complete' for row in ledger)
        saved_job = reopened.jobs.path(identity).read_bytes()

    # The server is closed: a completed job must reopen and export wholly offline.
    offline = TranslationService(root, gateway=gateway, profiles=profiles)
    assert offline.resume(identity)['status'] == 'complete'
    destination = tmp_path / 'офлайн-експорт'
    offline.export(identity, destination)
    assert offline.jobs.path(identity).read_bytes() == saved_job
    assert gateway.ledger.report(identity) == ledger
    assert (destination / 'original.txt').read_bytes() == original.encode('utf-8')
    assert (destination / 'translated.txt').read_bytes() == derivative.encode('utf-8')
    structured = json.loads((destination / 'structured-translation.json').read_bytes())
    sections = structured['documents'][0]['sections']
    assert ''.join(section['text'] for section in sections) == original
    assert ''.join(section['translated'] for section in sections) == derivative
    assert [dict((key, value) for key, value in section.items() if key != 'translated')
            for section in sections] == before_structure['documents'][0]['sections']
    page = (destination / 'structured-bilingual.html').read_bytes().decode('utf-8')
    assert page.count(f'<section lang="{target}"><p>') == 2
    expected_markup = escape(expected_first).replace(escape(code), '<code>keep_this(12)</code>')
    assert '<p>' + expected_markup + '</p>' in page
    assert page.count('<code>keep_this(12)</code>') == 1
    assert '<pre lang="' + source + '">' + escape(original.split(ending + ending)[0]) + '</pre>' in page
    assert '<p>T: ' + escape(last) + '</p>' in page
