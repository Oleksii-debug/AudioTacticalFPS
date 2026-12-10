"""Original #3061 real FULL classifier / SpeechSession oracle for installed admission.

All 365 assertions retain their original expected spans, resume and cleanup
checks. PCM is deliberately synthetic; this does not prove a voice or playback.
"""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile



def deny_network(event, args):
    if event in {'socket.connect', 'socket.getaddrinfo', 'socket.gethostbyname',
                 'socket.gethostbyaddr', 'socket.sendto'}:
        raise RuntimeError('Network forbidden during reader session qualification')


sys.addaudithook(deny_network)
from carr_library.audio.engines import Voice
from carr_library.audio.ffmpeg import silence
from carr_library.reader import language_routing
from carr_library.reader.live_speech import (
    SpeechPositionStore, SpeechSelection, SpeechSession, SpeechSettings, text_hash,
)


class SyntheticEngine:
    """Same deterministic PCM boundary as the existing live-reader source fixtures."""
    def __init__(self):
        self.calls = []

    def voices(self, *, cancelled):
        cancelled()
        return (
            Voice('fixture:en', 'English fixture', ('en',), 'fixture'),
            Voice('fixture:uk', 'Ukrainian fixture', ('uk',), 'fixture'),
        )

    def cache_identity(self, voice, *, cancelled):
        cancelled()
        return {'engine': 'fixture', 'revision': 'synthetic-1', 'voice': voice}

    def synthesize(self, text, output, *, cancelled, **settings):
        cancelled()
        self.calls.append((text, dict(settings)))
        silence(output, 800, sample_rate=8000)
        cancelled()
        return output


def main(historical_path):
    assert importlib.util.find_spec('langid') is None
    data = json.loads(historical_path.read_text('utf-8'))
    checks = []

    def require(label, actual, expected):
        ok = actual == expected
        checks.append(ok)
        print(json.dumps({'check': label, 'actual': actual, 'expected': expected, 'pass': ok},
                         ensure_ascii=True), flush=True)
        if not ok:
            raise AssertionError(label)

    with tempfile.TemporaryDirectory(prefix='res02-session-') as tmp:
        parent = Path(tmp)
        for i, record in enumerate(data['records']):
            root = parent / str(i)
            root.mkdir()
            source = record['mixed_source']
            engine = SyntheticEngine()
            default = SpeechSettings('fixture:en', 'en')
            uk = SpeechSettings('fixture:uk', 'uk')

            def make(start=0, routes=(uk,)):
                return SpeechSession(root, source, default, SpeechSelection(start, len(source)),
                                     registry=engine, language_voices=routes, temporary_parent=root)

            cursor = 0
            for j, (start, end, language) in enumerate(record['expected']):
                label = f'{i}/{j}'
                active = make(cursor)
                try:
                    initial = active.render_next()
                    require(label + ' source start', initial.selection.start, start)
                    require(label + ' source end', initial.selection.end, end)
                    require(label + ' language', initial.language, language)
                    require(label + ' exact synthesized input', engine.calls[-1][0], source[start:end])
                    require(label + ' synthetic PCM frame/rate', [initial.frames, initial.sample_rate], [800, 8000])
                    active.release(completed=False)
                    require(label + ' uncompleted cursor retained', active.cursor, cursor)
                    require(label + ' abandoned WAV removed', initial.path.exists(), False)
                    require(label + ' stop checkpoint', active.checkpoint()['cursor'], cursor)
                finally:
                    active.close()
                saved = SpeechPositionStore(root).load(source)
                require(label + ' reopened checkpoint before retry', saved['cursor'], cursor)
                active = make(saved['cursor'])
                try:
                    retry = active.render_next()
                    require(label + ' retry span', [retry.selection.start, retry.selection.end], [start, end])
                    require(label + ' retry language', retry.language, language)
                    active.release(completed=True)
                    require(label + ' completed cursor', active.checkpoint()['cursor'], end)
                    require(label + ' accepted WAV removed', retry.path.exists(), False)
                    require(label + ' original unchanged', active.text, source)
                    if j == len(record['expected']) - 1:
                        require(label + ' no extra utterance', active.render_next() is None, True)
                finally:
                    active.close()
                cursor = SpeechPositionStore(root).load(source)['cursor']
                require(label + ' durable completed cursor', cursor, end)
            require(f'{i} exact source SHA-256', text_hash(source), record['source_sha256'])
            require(f'{i} exact full length', cursor, len(source))

        record = next(row for row in data['records'] if row['expected'][0][2] == 'uk')
        root = parent / 'missing-route'
        root.mkdir()
        source = record['mixed_source']
        engine = SyntheticEngine()
        active = SpeechSession(root, source, SpeechSettings('fixture:en', 'en'),
                               SpeechSelection(0, len(source)), registry=engine,
                               language_voices=(SpeechSettings('fixture:de', 'de'),),
                               temporary_parent=root)
        try:
            try:
                active.render_next()
            except ValueError as exc:
                require('confident missing language error', 'language uk' in str(exc), True)
            else:
                raise AssertionError('missing language silently synthesized')
            require('missing language makes no PCM request', len(engine.calls), 0)
            require('missing language preserves cursor', active.cursor, 0)
            require('missing language has no current PCM', active.current is None, True)
        finally:
            active.close()
    require('healthy classifier cached', language_routing._ranker.cache_info().currsize, 1)
    print(json.dumps({'checks': len(checks), 'passed': sum(checks), 'actual_classifier': True,
                      'actual_reader_session': True, 'synthetic_pcm_only': True,
                      'actual_synthesis': 'NOT_RUN', 'native_keyboard': 'NOT_RUN',
                      'nvda': 'NOT_RUN'}), flush=True)

    return {'checks': len(checks), 'passed': sum(checks), 'synthetic_pcm_only': True}
