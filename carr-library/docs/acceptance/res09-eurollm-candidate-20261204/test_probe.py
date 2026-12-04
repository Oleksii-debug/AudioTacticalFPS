import json
import hashlib
import unittest
import probe


def valid(req):
    return dict(index=0, content='Переклад', model=probe.MODEL_ALIAS, prompt=probe.expected_echo(req['prompt']), stop=True,
                stop_type='eos', stopping_word='', truncated=False, tokens_evaluated=40, tokens_predicted=5,
                generation_settings=dict(max_tokens=512, temperature=0, seed=42, top_k=1, top_p=1,
                min_p=0, repeat_penalty=1, ignore_eos=False, stream=False, stop=[]))


def raw(value):
    return json.dumps(value, ensure_ascii=False).encode()


class Tests(unittest.TestCase):
    def test_bidirectional_exact_prompt(self):
        for direction, src, dst in [('en-uk','English','Ukrainian'),('uk-en','Ukrainian','English')]:
            with self.subTest(direction=direction):
                source='QX-17 42\n\nТест'
                result=probe.wire(source,direction)
                self.assertIn(f'{src}: {source}\n{dst}: ', result['prompt'])
                self.assertNotIn('reference', result)
                self.assertEqual(result['n_predict'],512)

    def test_invalid_inputs(self):
        for value,direction in [('', 'en-uk'),(' ', 'en-uk'),('text','auto-en'),('a\x00b','en-uk'),
                                ('<|im_end|>','en-uk'),('a|>','uk-en'),('x'*3000,'en-uk')]:
            with self.subTest(value=value[:20],direction=direction), self.assertRaises(ValueError):
                probe.wire(value,direction)

    def test_receipt_mutations(self):
        req=probe.wire('A test','en-uk')
        self.assertEqual(probe.accept(raw(valid(req)),req),'Переклад')
        for field,value in [('model','wrong'),('prompt','other'),('index',True),('stop',False),
                            ('stop_type','limit'),('stopping_word','x'),('truncated',True),
                            ('tokens_evaluated',2049),('tokens_predicted',513),('content','  '),
                            ('content','x<|im_end|>'),('content','x\x00')]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                v=valid(req);v[field]=value;probe.accept(raw(v),req)
        for field,value in [('temperature',1),('seed',43),('top_k',True),('max_tokens',513),('stream',0)]:
            with self.subTest(setting=field), self.assertRaises(ValueError):
                v=valid(req);v['generation_settings'][field]=value;probe.accept(raw(v),req)

    def test_exact_detokenized_echo(self):
        req=probe.wire('A  test\n\nQX-17', 'en-uk')
        echo='<s>'+req['prompt'].replace('<|im_start|>', '<|im_start|> ').replace('<|im_end|>\n','<|im_end|> \n')
        self.assertEqual(probe.expected_echo(req['prompt']),echo)
        self.assertEqual(probe.accept(raw(valid(req)),req),'Переклад')
        for altered in (req['prompt'], echo.replace('A  test','A test'), echo.replace('QX-17','QX-18'), echo[3:], echo+' ', echo.replace('user\n','system\n')):
            with self.subTest(altered=altered), self.assertRaises(ValueError):
                v=valid(req);v['prompt']=altered;probe.accept(raw(v),req)

    def test_json_duplicate_and_nonfinite(self):
        for v in [b'{"a":1,"a":2}',b'{"a":NaN}',b'{"a":1e999}',b'']:
            with self.subTest(v=v), self.assertRaises(ValueError):probe.decode(v)

    def test_corpus(self):
        rows=[dict(direction=d,id=f'Q{i:03}',source='source',derivative='target',
                   source_sha256=probe.text_sha('source'),derivative_sha256=probe.text_sha('target'))
              for d in ('en-uk','uk-en') for i in range(1,33)]
        def encoded(rs):
            data=b'\n'.join(raw(r) for r in rs);return data,hashlib.sha256(data).hexdigest()
        self.assertEqual(len(probe.read_corpus(*encoded(rows))),64)
        for bad in [rows[:-1],rows[:-1]+[rows[0]],[{**rows[0],'source':'other'}]+rows[1:]]:
            with self.assertRaises(ValueError):probe.read_corpus(*encoded(bad))
        with self.assertRaises(ValueError):probe.read_corpus(encoded(rows)[0])

    def test_only_numeric_loopback(self):
        for port,endpoint in [(0,'/health'),(80,'http://external'),('80','/health'),(80,'/other')]:
            with self.subTest(port=port,endpoint=endpoint),self.assertRaises(ValueError):probe.call(port,endpoint)
        with self.assertRaises(ValueError):probe.NoRedirect().redirect_request()

    def test_owns_port(self):
        import socket, os
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0));sock.listen()
            self.assertTrue(probe.owns_port(os.getpid(),sock.getsockname()[1]))
            self.assertFalse(probe.owns_port(os.getpid(),1))


if __name__=='__main__':unittest.main()
