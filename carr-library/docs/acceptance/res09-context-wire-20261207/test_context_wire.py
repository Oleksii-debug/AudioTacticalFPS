"""Source-only tests against the exact patched canonical transport, no model."""
from contextlib import contextmanager
import http.client
from http.server import HTTPServer
import importlib.util
import os
from pathlib import Path
import sys
import threading
import types
import unittest
from unittest.mock import patch

ROOT = Path(os.environ['RES09_CANONICAL']).resolve(strict=True)
SUPPORT = ROOT / 'carr-library/packaging/hymt3-setup'


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, SUPPORT / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


p = load('res09_protocol', 'resonance_hymt3_protocol.py')
# Only unavailable OS-process imports are controlled. The actual HTTP handler,
# JSON decoder, prompt, source admission and NativeSession.translate run.
pkg = types.ModuleType('carr_library')
audio = types.ModuleType('carr_library.audio')
process = types.ModuleType('carr_library.audio.capture_process')
def forbidden(*args, **kwargs):
    raise AssertionError('The source-only test must not start a native process.')
process.start_owned_process = process.stop_owned_process = forbidden
winjob = types.ModuleType('carr_library.audio.windows_job')
audio.windows_job = winjob
with patch.dict(sys.modules, {'carr_library':pkg, 'carr_library.audio':audio,
                              'carr_library.audio.capture_process':process,
                              'carr_library.audio.windows_job':winjob}):
    b = load('res09_bridge', 'resonance_hymt3_bridge.py')


def body(source='The spring broke.', direction='en-uk', **extra):
    a, z = direction.split('-')
    return {'q':source, 'source':a, 'target':z, 'format':'text', **extra}


class NativePeer:
    def __init__(self):
        self.calls = []
    def translate(self, source, direction, client, **kwargs):
        self.calls.append((source, direction, kwargs))
        return 'Synthetic result'


class ModelPeer:
    def __init__(self, *, bad_template=False, too_long=False):
        self.protocol = p
        self.calls = []
        self.bad_template = bad_template
        self.too_long = too_long
    @contextmanager
    def operation(self, seconds, client):
        assert seconds == b.REQUEST_SECONDS
        yield 'deadline'
    def request(self, route, payload, deadline):
        assert deadline == 'deadline'
        self.calls.append((route, payload))
        if route == '/apply-template':
            message = payload['messages'][0]['content']
            return {'prompt': 'wrong' if self.bad_template else 'BEGIN' + message + 'END'}
        if route == '/tokenize':
            return {'tokens': [1] * (p.CONTEXT - p.MAX_OUTPUT + 1) if self.too_long else [1,2]}
        if route == '/completion':
            return {'test':True}
        raise AssertionError(route)


class TransportTests(unittest.TestCase):
    def test_exact_legacy(self):
        for direction, source, target in (('en-uk','The spring broke.','Ukrainian'),
                                           ('uk-en','Пружина зламалася.','English')):
            expected = ('Translate the following text into ' + target
                        + '. Note that you should only output the translated result without any additional explanation:\n\n' + source)
            self.assertEqual(p.user_prompt(source,direction),expected)
            self.assertEqual(b.source_request(p,p.json_bytes(body(source,direction))),(source,direction))
            with self.assertRaises(b.RequestError):
                b.source_request(p,p.json_bytes(body(source,direction,background='A mechanism.')))

    def test_context_message_and_source(self):
        for direction, source in (('en-uk','The spring broke.\r\n  Next.'),('uk-en','Пружина зламалася.\n Далі.')):
            background = 'A mechanical component failed.\nNot a season.'
            raw=p.json_bytes(body(source,direction,background=background))
            self.assertEqual(b.context_source_request(p,raw),(source,direction,background))
            m=p.context_user_prompt(source,direction,background)
            self.assertTrue(m.endswith('[Source Text]\n'+source))
            self.assertIn('[Background Information]\n'+background+'\n',m)
            self.assertNotEqual(p.context_user_prompt(source,direction,'Another sense.'),m)
            self.assertNotEqual(p.digest(raw),p.digest(p.json_bytes(body(source,direction,background='Another sense.'))))
            self.assertEqual(p.rendered_context_prompt({'prompt':'BEGIN'+m+'END'},source,direction,background),'BEGIN'+m+'END')

    def test_negative_requests(self):
        for background in (None, '', ' \n', 1, 'x'*2049, 'ї'*1025, '\0', '\x01', '[Source Text]', '[Background Information]', '<|im_start|>', '\ud800'):
            with self.subTest(background=repr(background)[:50]), self.assertRaises(b.RequestError):
                b.context_source_request(p,p.json_bytes(body(background=background)))
        for data in (body(),body(background='valid',extra=True),body(direction='en-fr',background='valid'),
                     body(source='',background='valid'),body(source='[Source Text]',background='valid')):
            with self.subTest(data=data), self.assertRaises(b.RequestError):
                b.context_source_request(p,p.json_bytes(data))
        with self.assertRaises(b.RequestError):
            b.context_source_request(p,b'{"q":"x","source":"en","target":"uk","format":"text","background":"a","background":"b"}')
        self.assertEqual(b.context_source_request(p,p.json_bytes(body(background='ї'*1024)))[2],'ї'*1024)

    def test_template_and_budget_rejection(self):
        source, direction, background='The spring broke.','en-uk','Mechanical part.'
        m=p.context_user_prompt(source,direction,background)
        for v in ({}, {'prompt':''}, {'prompt':m+m}, {'prompt':m,'extra':True}, {'prompt':m.replace(source,'wrong')}):
            with self.subTest(v=str(v)[:70]), self.assertRaises(ValueError):
                p.rendered_context_prompt(v,source,direction,background)
        for options, exception, routes in (({'bad_template':True},ValueError,['/apply-template']),
                                           ({'too_long':True},b.RequestError,['/apply-template','/tokenize'])):
            peer=ModelPeer(**options)
            with self.assertRaises(exception):
                b.NativeSession.translate(peer,source,direction,None,background=background)
            self.assertEqual([x[0] for x in peer.calls],routes)

    def test_actual_native_session_dispatch(self):
        source, direction, background='The spring broke.','en-uk','Mechanical part.'
        for kwargs, expected in (({},p.user_prompt(source,direction)),
                                 ({'background':background},p.context_user_prompt(source,direction,background))):
            peer=ModelPeer()
            with patch.object(p,'complete_response',return_value='Synthetic result') as complete:
                self.assertEqual(b.NativeSession.translate(peer,source,direction,None,**kwargs),'Synthetic result')
                complete.assert_called_once_with({'test':True},[1,2])
            self.assertEqual([x[0] for x in peer.calls],['/apply-template','/tokenize','/completion'])
            self.assertEqual(peer.calls[0][1]['messages'][0]['content'],expected)
            self.assertEqual(peer.calls[1][1]['content'],'BEGIN'+expected+'END')
            self.assertEqual(peer.calls[2][1],p.completion_request([1,2]))

    def test_actual_http_handler(self):
        server=HTTPServer(('127.0.0.1',0),b.handler(p))
        peer=NativePeer(); server.native=peer
        thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
        def send(path,data,headers=None):
            conn=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=5)
            try:
                conn.request('POST',path,body=p.json_bytes(data),headers=headers or {'Content-Type':'application/json'})
                response=conn.getresponse(); return response.status,p.strict_json(response.read())
            finally: conn.close()
        try:
            self.assertEqual(send('/translate',body()),(200,{'translatedText':'Synthetic result'}))
            self.assertEqual(send('/translate-context',body(background='Mechanical part.')),(200,{'translatedText':'Synthetic result'}))
            self.assertEqual(peer.calls,[('The spring broke.','en-uk',{}),
                                         ('The spring broke.','en-uk',{'background':'Mechanical part.'})])
            for path,data,headers in (('/translate',body(background='Mechanical part.'),None),
                    ('/translate-context',body(),None),('/translate-context',body(background=''),None),
                    ('/translate-context',body(direction='en-fr',background='x'),None),
                    ('/unknown',body(background='x'),None),
                    ('/translate-context',body(background='x'),{'Content-Type':'application/json','Host':'localhost'}),
                    ('/translate-context',body(background='x'),{'Content-Type':'application/json','Origin':'https://example.invalid'})):
                with self.subTest(path=path,data=data,headers=headers):
                    self.assertEqual(send(path,data,headers)[0],400)
            self.assertEqual(len(peer.calls),2)
        finally:
            server.shutdown(); server.server_close(); thread.join(5)


if __name__ == '__main__':
    unittest.main()
