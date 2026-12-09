"""Opt-in, synthetic Hy-MT3 background experiment; never a production default."""
import argparse
from hashlib import sha256
import http.client
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
from unittest import TestCase
from unittest.mock import patch

CANON = 'c03bda07538abcb40fefd5f7d52c33bffacfab98'
FAMILY = 'hy-mt3-7b-q8_0-llama-cpu-1'
WEIGHTS = 'f116ef733c802630375183ba5f6c8f92506f2d354ed708f5b2b9efb7cf621849'
LOCK = '18a5563388cb5f07fe5c211493d2969b023997ef8de6ef5bb034d80278409e51'
# The background describes the intended situation, not the expected translation.
CASES = (
    ('Q004', 'en-uk', 'The spring broke in spring, not in winter.', 'A mechanical component failed; the second occurrence refers to the season.'),
    ('Q028', 'en-uk', 'The children saw the cranes near the construction site.', 'The children were watching heavy construction machinery, not birds.'),
    ('H101', 'en-uk', 'The cranes nested by the river, far from the construction site.', 'This is a description of wildlife and nesting birds.'),
    ('H102', 'en-uk', 'Spring arrived after a long winter.', 'The passage is about the seasons of the year.'),
    ('Q004', 'uk-en', 'Пружина зламалася навесні, а не взимку.', 'The first noun refers to a mechanical component; the time is a season.'),
    ('Q028', 'uk-en', 'Діти побачили крани біля будівельного майданчика.', 'The objects are heavy construction machinery, not water taps.'),
    ('H103', 'uk-en', 'Майстер замінив кран на кухні, а не на будівництві.', 'The object controls the flow of water in a kitchen.'),
    ('H104', 'uk-en', 'Він знайшов ключ від дверей біля джерела.', 'The object opens a door; the location is a natural water source.'),
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(raw):
    return sha256(raw).hexdigest()


class ContextProtocol:
    """Wrap only template construction; retain every other native protocol check."""
    def __init__(self, base):
        self.base = base
        self.active = None
        self.seen = []

    def __getattr__(self, name):
        return getattr(self.base, name)

    def message(self, source, direction):
        require(self.active is not None, 'No selected synthetic case.')
        arm, (_, expected, text, context) = self.active
        require((source, direction) == (text, expected), 'Unexpected source or direction.')
        if arm == 'baseline':
            return self.base.user_prompt(source, direction)
        require(arm == 'context', 'Unknown comparison arm.')
        target = {'en-uk': 'Ukrainian', 'uk-en': 'English'}[direction]
        return ('[Background Information]\n' + context + '\nPlease translate the following text into '
                + target + ', taking the provided background information into consideration.\n'
                '[Source Text]\n' + source)

    def template_request(self, source, direction):
        message = self.message(source, direction)
        if self.active[0] == 'baseline':
            return self.base.template_request(source, direction)
        return {'messages': [{'role': 'user', 'content': message}], 'add_generation_prompt': True}

    def rendered_prompt(self, value, source, direction):
        message = self.message(source, direction)
        if self.active[0] == 'baseline':
            prompt = self.base.rendered_prompt(value, source, direction)
        else:
            require(type(value) is dict and set(value) == {'prompt'}, 'Invalid template response.')
            prompt = value['prompt']
            require(type(prompt) is str and 0 < len(prompt.encode('utf-8')) <= self.base.MAX_TEXT
                    and prompt.count(message) == 1, 'Template changed the selected message.')
        self.seen.append({'message_sha256': digest(message.encode()), 'prompt_sha256': digest(prompt.encode())})
        return prompt


def call(port, case, protocol):
    _, direction, source, _ = case
    a, b = direction.split('-')
    raw = protocol.json_bytes({'q': source, 'source': a, 'target': b, 'format': 'text'})
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=600)
    try:
        conn.request('POST', '/translate', body=raw, headers={'Content-Type': 'application/json'})
        response = conn.getresponse()
        require(response.status == 200, 'Owned bridge rejected request: ' + str(response.status))
        body = response.read(protocol.MAX_JSON + 1)
    finally:
        conn.close()
    result = protocol.strict_json(body)
    require(type(result) is dict and set(result) == {'translatedText'}
            and type(result['translatedText']) is str and bool(result['translatedText'].strip()), 'Invalid bridge reply.')
    return {'request_sha256': digest(raw), 'response_hex': body.hex(), 'response_sha256': digest(body),
            'translation': result['translatedText']}


def run(helper, manifest, output):
    original = helper._protocol
    stop, ready, done = threading.Event(), threading.Event(), threading.Event()
    proxies, infos, errors, results, loads = [], [], [], [], []
    def protocol(support):
        base = original(support)
        loads.append(base)
        if len(loads) == 1:  # verified_runtime inventory inspection
            return base
        require(len(loads) == 2, 'Unexpected protocol load inventory.')
        wrapper = ContextProtocol(base)  # actual bridge session
        proxies.append(wrapper)
        return wrapper
    def on_ready(info):
        infos.append(dict(info)); ready.set()
    def worker():
        try:
            results.append(helper.run(manifest, cancelled=stop.is_set, on_ready=on_ready))
        except BaseException as exc:
            errors.append((exc, stop.is_set()))
        finally:
            done.set()
    with patch.object(helper, '_protocol', protocol):
        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 600
            while not ready.wait(.1):
                require(not done.is_set() and time.monotonic() < deadline, 'Owned runtime not ready: ' + repr(errors))
            require(not done.is_set() and len(infos) == len(proxies) == 1 and len(loads) == 2, 'Unexpected ready inventory.')
            info, wrapper = infos[0], proxies[0]
            match = re.fullmatch(r'http://127\.0\.0\.1:([1-9][0-9]{0,4})', info['endpoint'])
            require(match and int(match[1]) <= 65535 and info['family'] == FAMILY
                    and info['model_sha256'] == WEIGHTS and info['source_lock_sha256'] == LOCK
                    and info['api_weight_attestation'] is False and info['bridge_pid'] == os.getpid()
                    and type(info['native_pid']) is int and info['native_pid'] > 0, 'Unexpected owned runtime identity.')
            with (output / 'wire.jsonl').open('x', encoding='utf-8', newline='\n') as log:
                for case in CASES:
                    for arm in ('baseline', 'context'):
                        require(not done.is_set(), 'Owned runtime stopped early.')
                        wrapper.active, wrapper.seen = (arm, case), []
                        row = call(int(match[1]), case, wrapper)
                        require(len(wrapper.seen) == 1, 'Template evidence missing or repeated.')
                        row.update(id=case[0], direction=case[1], arm=arm, source=case[2],
                                   source_sha256=digest(case[2].encode()), background=case[3] if arm == 'context' else None,
                                   **wrapper.seen[0])
                        log.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + '\n'); log.flush()
        finally:
            stop.set(); thread.join(90)
            require(not thread.is_alive() and done.is_set(), 'Owned runtime failed to settle.')
            if errors:
                require(len(errors) == 1 and not results and errors[0][1]
                        and type(errors[0][0]) is InterruptedError
                        and str(errors[0][0]) == 'The local translator was stopped.'
                        and not getattr(errors[0][0], '__notes__', ()) and errors[0][0].__cause__ is None,
                        'Unexpected owned runtime failure: ' + repr(errors))
            else:
                require(results == [{'status': 'STOPPED', 'owned_family_stopped': True, 'registered': False}], 'Owned stop unconfirmed.')
    (output / 'summary.json').write_text(json.dumps({'status': 'DIAGNOSTIC_COMPLETE', 'rows': 2 * len(CASES),
        'quality': 'NOT_RUN', 'ready': info}, ensure_ascii=False, allow_nan=False) + '\n', encoding='utf-8')


class FakeProtocol:
    MAX_TEXT = 128 * 1024
    def user_prompt(self, source, direction): return 'BASE ' + direction + '\n' + source
    def template_request(self, source, direction): return {'messages': [{'role': 'user', 'content': self.user_prompt(source, direction)}], 'add_generation_prompt': True}
    def rendered_prompt(self, value, source, direction):
        require(value['prompt'].count(self.user_prompt(source, direction)) == 1, 'Baseline mismatch.')
        return value['prompt']


class ContextTests(TestCase):
    def setUp(self): self.base = FakeProtocol(); self.proxy = ContextProtocol(self.base)
    def test_exact_baseline(self):
        for case in CASES:
            self.proxy.active = ('baseline', case)
            args = case[2], case[1]
            self.assertEqual(self.proxy.template_request(*args), self.base.template_request(*args))
            prompt = 'BEGIN' + self.base.user_prompt(*args) + 'END'
            self.assertEqual(self.proxy.rendered_prompt({'prompt': prompt}, *args), prompt)
    def test_context_retains_source(self):
        for case in CASES:
            self.proxy.active = ('context', case)
            args = case[2], case[1]
            message = self.proxy.template_request(*args)['messages'][0]['content']
            self.assertTrue(message.endswith('[Source Text]\n' + case[2]))
            self.assertEqual(message.count(case[2]), 1)
            self.assertIn(case[3], message)
            self.assertEqual(self.proxy.rendered_prompt({'prompt': message}, *args), message)
    def test_negative_templates(self):
        for case in CASES:
            self.proxy.active = ('context', case)
            args = case[2], case[1]
            message = self.proxy.message(*args)
            for value in ({}, {'prompt': ''}, {'prompt': message * 2}, {'prompt': message.replace(case[2], 'wrong')}, {'prompt': message, 'other': 1}, {'prompt': 123}):
                with self.subTest(case=case[0], value=str(value)[:50]), self.assertRaises(ValueError):
                    self.proxy.rendered_prompt(value, *args)
    def test_wrong_selection(self):
        for case in CASES:
            self.proxy.active = ('context', case)
            for args in ((case[2] + '!', case[1]), (case[2], 'en-fr'), ('', case[1])):
                with self.assertRaises(ValueError): self.proxy.template_request(*args)
        self.proxy.active = None
        with self.assertRaises(ValueError): self.proxy.template_request(CASES[0][2], CASES[0][1])
    def test_inventory(self):
        self.assertEqual(len({(c[0], c[1]) for c in CASES}), 8)
        self.assertEqual(len([c for c in CASES if c[1] == 'en-uk']), 4)
        self.assertTrue(all(len(c[2].encode()) <= 512 for c in CASES))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ('source', 'manifest', 'output'): p.add_argument('--' + key, required=True, type=Path)
    p.add_argument('--allow-loopback', required=True, action='store_true')
    a = p.parse_args()
    require(sys.platform == 'win32' and sys.version_info[:3] == (3, 11, 18)
            and sys.flags.isolated and sys.dont_write_bytecode, 'Use exact isolated Windows CPython 3.11.18.')
    root, manifest, output = a.source.resolve(strict=True), a.manifest.resolve(strict=True), a.output.resolve()
    def git(*args): return subprocess.check_output(['git', '-C', str(root), *args], timeout=60).decode().strip()
    require(git('rev-parse', 'HEAD') == CANON and not git('status', '--porcelain'), 'Wrong or dirty canonical source.')
    require(not output.exists() and not output.is_relative_to(root) and not output.is_relative_to(manifest.parent)
            and not manifest.is_relative_to(root), 'Use new disjoint external evidence folder.')
    project = root / 'carr-library'; sys.path[:0] = [str(project / 'src'), str(project)]
    spec = importlib.util.spec_from_file_location('context_owned_helper', project / 'packaging/setup_local_translation.py')
    helper = importlib.util.module_from_spec(spec); spec.loader.exec_module(helper)
    output.mkdir()
    try: run(helper, manifest, output)
    finally: require(not git('status', '--porcelain'), 'Canonical source changed.')


if __name__ == '__main__': main()
