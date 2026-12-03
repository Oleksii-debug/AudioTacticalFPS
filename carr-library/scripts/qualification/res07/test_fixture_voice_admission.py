"""Synthetic inventory and transactional corpus generation regression tests."""
import json

import pytest
import make_asr_fixture_corpus as corpus


HEADER = 'Pty Language Age/Gender VoiceName File Other Languages\n'
VOICES = (HEADER + ' 2 en-gb M english en (en-uk 2)(en 2)\n'
          ' 2 en-us M english-us en-us (en 3)\n'
          ' 5 en M default default\n'
          ' 5 uk M ukrainian europe/uk\n'
          ' 5 ru M russian europe/ru\n').encode()
VARIANTS = (HEADER + ' 5 variant M male3 !v/m3\n'
            ' 5 variant F female3 !v/f3\n').encode()


@pytest.fixture
def inventory(monkeypatch):
    def command(engine, *args):
        assert engine == 'espeak'
        if args == ('--voices',):
            return VOICES
        if args == ('--voices=variant',):
            return VARIANTS
        raise AssertionError('unexpected command ' + repr(args))
    monkeypatch.setattr(corpus, 'command', command)


@pytest.mark.parametrize('selector', ['uk', 'ukrainian', 'europe/uk', 'uk+m3', 'uk+male3', 'uk+!v/m3'])
def test_admit_declared_ukrainian(selector):
    row = corpus.admit_voice(corpus.parse_voice_inventory(VOICES),
                            corpus.parse_voice_inventory(VARIANTS), selector, 'uk')
    assert row['primary_languages'] == ['uk']
    assert row['voice_files'] == ['europe/uk']
    assert row['variant_file'] == ('!v/m3' if '+' in selector else None)


@pytest.mark.parametrize('selector', ['en-us', 'en-uk', 'english', 'en', 'ru', 'russian', 'europe/ru',
                                      'uk+missing', 'uk+', '+m3', 'uk+m3+f3', '', 'uk\n', ' uk', None, True])
def test_no_cross_language_or_invalid_variant(selector):
    with pytest.raises(ValueError):
        corpus.admit_voice(corpus.parse_voice_inventory(VOICES),
                           corpus.parse_voice_inventory(VARIANTS), selector, 'uk')


@pytest.mark.parametrize('raw', [b'', b'invalid', (HEADER + ' bad\n').encode(),
                                (HEADER + ' abc uk M ukrainian europe/uk\n').encode()])
def test_malformed_inventory(raw):
    with pytest.raises(ValueError):
        corpus.parse_voice_inventory(raw)


def test_ambiguous_cross_language_alias():
    rows = corpus.parse_voice_inventory(VOICES + b' 5 en M ukrainian en-conflict\n')
    with pytest.raises(ValueError):
        corpus.admit_voice(rows, [], 'ukrainian', 'uk')


@pytest.mark.parametrize('a,b', [('en-us','english-us'), ('en-us+m3','english-us+male3'),
                                ('en','english'), ('en-gb+f3','english+female3')])
def test_same_voice_alias_is_not_two_voices(inventory, a, b):
    with pytest.raises(ValueError, match='two distinct'):
        corpus.voice_admission('espeak', a, b, None)


def test_two_variants_and_ukrainian(inventory):
    result = corpus.voice_admission('espeak', 'en-us+m3', 'en-us+f3', 'uk')
    assert result['en_a']['variant_file'] == '!v/m3'
    assert result['en_b']['variant_file'] == '!v/f3'
    assert result['uk']['primary_languages'] == ['uk']
    assert 'not acoustic' in result['scope']


def test_invalid_voice_does_not_create_destination(inventory, tmp_path):
    output = tmp_path / 'not-created' / 'corpus'
    with pytest.raises(ValueError):
        corpus.generate(output, 'espeak', 'ffmpeg', 'en-us+m3', 'en-gb+f3', 'en-us')
    assert not output.parent.exists()


@pytest.mark.parametrize('failure', ['write', 'collision', 'success'])
def test_staged_corpus_never_replaces_existing(inventory, tmp_path, monkeypatch, failure):
    output = tmp_path / 'corpus'
    def generate(stage, engine, ffmpeg, en_a, en_b, uk, admission):
        assert not output.exists()
        (stage / 'en-clean.wav').write_bytes(b'synthetic')
        if failure == 'write':
            raise OSError('synthetic write failure')
        if failure == 'collision':
            output.mkdir()
            (output / 'other.txt').write_bytes(b'other writer')
        report = {'voice_admission': admission}
        (stage / 'manifest.json').write_text(json.dumps(report), encoding='utf-8')
        return report
    monkeypatch.setattr(corpus, '_generate', generate)
    if failure == 'success':
        result = corpus.generate(output, 'espeak', 'ffmpeg', 'en-us+m3', 'en-gb+f3')
        assert json.loads((output / 'manifest.json').read_text()) == result
        assert (output / 'en-clean.wav').read_bytes() == b'synthetic'
    else:
        with pytest.raises(OSError):
            corpus.generate(output, 'espeak', 'ffmpeg', 'en-us+m3', 'en-gb+f3')
        if failure == 'write':
            assert not output.exists()
        else:
            assert {x.name for x in output.iterdir()} == {'other.txt'}
            assert (output / 'other.txt').read_bytes() == b'other writer'
    assert not list(tmp_path.glob('.res07-fixtures-*'))


def test_existing_directory_is_untouched(tmp_path, monkeypatch):
    monkeypatch.setattr(corpus, 'command', lambda *args: pytest.fail('must not query engine'))
    with pytest.raises(FileExistsError):
        corpus.generate(tmp_path, 'espeak', 'ffmpeg', 'en-us+m3', 'en-gb+f3')
