"""Synthetic offline classifier protocol checks; not real LangID qualification."""
import pytest
from carr_library.reader import language_routing as routing


SAMPLE = 'Українське озвучення: за́мок, замо́к. New York 42.'


def install_ranking(monkeypatch, ranked):
    monkeypatch.setattr(routing, '_ranker', lambda: lambda text: ranked)


@pytest.mark.parametrize('bad', [
    None, 4, '', [], [('uk', -10.)], {'uk': -10, 'en': -30},
    [('uk', -10.), ('uk', -30.)],
    [('uk', -30.), ('en', -10.)],
    [('uk', float('nan')), ('en', -30.)],
    [('uk', -10.), ('en', float('-inf'))],
    [('uk', float('inf')), ('en', -30.)],
    [('uk', 1e308), ('en', -1e308)],
    [('uk', True), ('en', -30.)],
    [('uk', '0'), ('en', -30.)],
    [('uk', 10**400), ('en', -30.)],
    [('uk-UA', -10.), ('en', -30.)],
    [('UK', -10.), ('en', -30.)],
    [('uk\x00', -10.), ('en', -30.)],
    [(None, -10.), ('en', -30.)],
    [('uk', -10.), ('en',)],
    [('uk', -10.), ('en', -30., 'extra')],
    [('uk', -10.), ('', -30.)],
])
def test_invalid_ranking_is_not_default_voice(monkeypatch, bad):
    install_ranking(monkeypatch, bad)
    with pytest.raises(ValueError, match='invalid ranking'):
        routing.resolve_language(SAMPLE, 'en-US', {'uk': object()})


@pytest.mark.parametrize('text', [None, 42, b'not Unicode', ['letters'],
                                  SAMPLE + '\x00', SAMPLE + '\ud800',
                                  'a' * 2_000_001],
                         ids=['none', 'integer', 'bytes', 'list', 'nul', 'surrogate', 'oversize'])
def test_invalid_input_never_invokes_classifier(monkeypatch, text):
    monkeypatch.setattr(routing, '_ranker', lambda: pytest.fail('ranker loaded'))
    with pytest.raises(ValueError, match='bounded Unicode'):
        routing.detect_language(text)


def test_backend_failure_has_actionable_status(monkeypatch):
    def failed(text):
        raise RuntimeError('fixture native classifier error')
    monkeypatch.setattr(routing, '_ranker', lambda: failed)
    with pytest.raises(ValueError, match='explicitly selected voice') as exc:
        routing.resolve_language(SAMPLE, 'en-US', {'uk': object()})
    assert isinstance(exc.value.__cause__, RuntimeError)


def test_missing_component_status_is_preserved(monkeypatch):
    def missing():
        raise ValueError('Automatic language switching needs the local LangID component.')
    monkeypatch.setattr(routing, '_ranker', missing)
    with pytest.raises(ValueError, match='needs the local LangID component'):
        routing.detect_language(SAMPLE)


@pytest.mark.parametrize('score, expected', [(-20., 'uk'), (-20.0001, None), (-30., None)])
def test_threshold_and_exact_source(monkeypatch, score, expected):
    seen = []
    def rank(text):
        seen.append(text)
        return [('uk', score), ('en', -30.)]
    monkeypatch.setattr(routing, '_ranker', lambda: rank)
    assert routing.detect_language(SAMPLE) == expected
    assert seen == [SAMPLE]


def test_explicit_route_default_and_unassigned(monkeypatch):
    install_ranking(monkeypatch, [('uk', -20.), ('en', -30.)])
    assert routing.resolve_language(SAMPLE, 'uk-UA', {}) is None
    assert routing.resolve_language(SAMPLE, 'en_US', {'uk': object()}) == 'uk'
    with pytest.raises(ValueError, match='No automatic reading voice is selected for language uk'):
        routing.resolve_language(SAMPLE, 'en-US', {})


def test_short_sample_does_not_load_ranker(monkeypatch):
    monkeypatch.setattr(routing, '_ranker', lambda: pytest.fail('ranker loaded'))
    assert routing.detect_language('а' * 19 + ' 42 !') is None


def test_numpy_log_scores_are_supported(monkeypatch):
    np = pytest.importorskip('numpy')
    install_ranking(monkeypatch, [('uk', np.float32(-20.)), ('en', np.float32(-30.))])
    assert routing.detect_language(SAMPLE) == 'uk'


@pytest.mark.parametrize('tail', [
    [('de', -1.)], [('de', -21.)], [('uk', -40.)], [('en', -40.)],
    [('de', -40.), ('de', -50.)], [('de', -40.), ('fr', -35.)],
    [('de', float('nan'))], [('de', float('-inf'))], [('DE', -40.)],
    [('de', True)], [('de',)], [None],
])
def test_invalid_tail_cannot_select_voice(monkeypatch, tail):
    ranked = [('uk', -10.), ('en', -30.)] + tail
    monkeypatch.setattr(routing, '_ranker', lambda: lambda _: ranked)
    with pytest.raises(ValueError, match='invalid ranking'):
        routing.resolve_language(SAMPLE, 'en-US', {'uk': object()})


def test_oversized_ranking_rejected(monkeypatch):
    ranked = [('uk', -10.), ('en', -30.)] + [('de', -40.)] * (26**2 + 26**3)
    monkeypatch.setattr(routing, '_ranker', lambda: lambda _: ranked)
    with pytest.raises(ValueError, match='invalid ranking'):
        routing.detect_language(SAMPLE)


@pytest.mark.parametrize('ranked, expected', [
    ([('uk', -10.), ('en', -30.), ('de', -30.), ('fra', -40.)], 'uk'),
    ((('uk', -10.), ('en', -10.), ('de', -40.)), None),
    ([('uk', -20.), ('en', -30.), ('de', -40.)], 'uk'),
    ([('uk', -20.01), ('en', -30.), ('de', -40.)], None),
])
def test_valid_tail_preserves_confidence(monkeypatch, ranked, expected):
    monkeypatch.setattr(routing, '_ranker', lambda: lambda _: ranked)
    assert routing.detect_language(SAMPLE) == expected


def test_ambiguous_top_does_not_hide_invalid_tail(monkeypatch):
    ranked = [('uk', -10.), ('en', -10.), ('de', -1.)]
    monkeypatch.setattr(routing, '_ranker', lambda: lambda _: ranked)
    with pytest.raises(ValueError, match='invalid ranking'):
        routing.resolve_language(SAMPLE, 'en-US', {})

UK_CLAUSE = 'Український голос читає повний абзац із наголосами'
EN_CLAUSE = 'The English voice reads the complete paragraph aloud'


def rank_script(text):
    import unicodedata
    names = [unicodedata.name(ch, '') for ch in text if ch.isalpha()]
    if names and all(name.startswith('LATIN ') for name in names):
        return [('en', -10.), ('de', -30.)]
    if names and all(name.startswith('CYRILLIC ') for name in names):
        return [('uk', -10.), ('ru', -30.)]
    return [('uk', -10.), ('en', -11.)]


@pytest.mark.parametrize('separator', ['; ', ': ', ' — ', ' – '])
@pytest.mark.parametrize('first,second,expected', [(UK_CLAUSE, EN_CLAUSE, 'uk'),
                                                   (EN_CLAUSE, UK_CLAUSE, 'en')])
def test_confident_mixed_clause_retains_exact_boundary(monkeypatch, separator, first, second, expected):
    calls = []
    def rank(text):
        calls.append(text)
        return rank_script(text)
    monkeypatch.setattr(routing, '_ranker', lambda: rank)
    source = first + separator + second + '.'
    end, language = routing.mixed_language_prefix(source)
    assert language == expected
    assert source[:end] == (first + separator).rstrip()
    assert source[end:].lstrip() == second + '.'
    assert calls == [source[:end], source[end:].strip()]


@pytest.mark.parametrize('source', [
    UK_CLAUSE + '; New York 42.',
    EN_CLAUSE + '; ' + UK_CLAUSE + ' SAPI.',
    EN_CLAUSE + '; ' + EN_CLAUSE,
    UK_CLAUSE + ' ' + EN_CLAUSE,
    UK_CLAUSE + '; 123; ' + EN_CLAUSE,
    UK_CLAUSE + '; 日本語; ' + EN_CLAUSE,
    'a' * 1201,
    '; '.join([UK_CLAUSE, EN_CLAUSE] * 5),
])
def test_unsupported_mixed_shapes_keep_existing_policy_without_extra_model_calls(monkeypatch, source):
    monkeypatch.setattr(routing, '_ranker', lambda: pytest.fail('unexpected classifier'))
    assert routing.mixed_language_prefix(source) is None


@pytest.mark.parametrize('second_ranking', [
    [('uk', -10.), ('en', -11.)],
    [('de', -10.), ('en', -30.)],
])
def test_script_alone_cannot_choose_language(monkeypatch, second_ranking):
    monkeypatch.setattr(routing, '_ranker', lambda: lambda text:
                        rank_script(text) if text.startswith(UK_CLAUSE) else second_ranking)
    assert routing.mixed_language_prefix(UK_CLAUSE + '; ' + EN_CLAUSE) is None


def test_mixed_prefix_merges_same_script_clauses_and_rechecks_later_group(monkeypatch):
    monkeypatch.setattr(routing, '_ranker', lambda: rank_script)
    source = UK_CLAUSE + '; ' + UK_CLAUSE + ' — ' + EN_CLAUSE + '; ' + UK_CLAUSE
    end, code = routing.mixed_language_prefix(source)
    assert code == 'uk' and source[:end] == UK_CLAUSE + '; ' + UK_CLAUSE + ' —'
    remainder = source[end:].lstrip()
    end, code = routing.mixed_language_prefix(remainder)
    assert code == 'en' and remainder[:end] == EN_CLAUSE + ';'
