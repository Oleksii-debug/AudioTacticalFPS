"""Passive canonical CSL-to-Word projection and preflight, without Office."""
import pytest

from carr_library.citations import word_transport as transport
from carr_library.citations.word_bridge import _runs


@pytest.mark.parametrize('inner', [
    '<span>Київ</span>',
    '<span class="csl-entry">Київ</span>',
    '<span style="color:red" onclick="bad()">Київ</span>',
    '<span><span>Київ</span></span>',
    '<span style="font-variant:small-caps">Київ</span>',
    'Київ',
])
def test_transparent_span_does_not_close_outer_word_typography(inner):
    markup = '<span style="font-variant:small-caps">A' + inner + '😀Z</span> Outside'
    plain, safe = transport.safe_markup(markup)
    assert plain == 'AКиїв😀Z Outside'
    assert 'color:' not in safe and 'onclick' not in safe and 'class=' not in safe
    runs = _runs(safe, plain)
    styles = [(char, tuple(run['styles'])) for run in runs for char in run['text']]
    assert styles == [(char, ('small_caps',)) for char in 'AКиїв😀Z'] + [
        (char, ()) for char in ' Outside']


@pytest.mark.parametrize('markup,plain,safe', [
    ('<span><b>A</b></span> B', 'A B', '<b>A</b> B'),
    ('<span style="font-variant:small-caps">A<span/><u>B</u>C</span>',
     'ABC', '<span style="font-variant:small-caps">A<u>B</u>C</span>'),
    ('<span style="font-variant:small-caps">A<span><script>bad()</script>B</span>C</span>',
     'ABC', '<span style="font-variant:small-caps">ABC</span>'),
    ('<span style="font-variant:small-caps">A<span>B',
     'AB', '<span style="font-variant:small-caps">AB</span>'),
    ('<div class="csl-left-margin">[1]</div><div class="csl-right-inline">Title</div>',
     '[1] Title', '[1] Title'),
])
def test_projection_retains_balanced_allowed_markup_only(markup, plain, safe):
    assert transport.safe_markup(markup) == (plain, safe)
    assert ''.join(run['text'] for run in _runs(safe, plain)) == plain


@pytest.mark.parametrize('budget', [10**400, -(10**400), float('nan'), float('inf'),
                                    -float('inf'), True, 0, 31, '30'],
                         ids=['huge-positive', 'huge-negative', 'nan', 'inf', 'negative-inf',
                              'bool', 'zero', 'too-long', 'text'])
@pytest.mark.parametrize('boundary', ['parent', 'worker'])
def test_invalid_word_budget_rejected_on_both_boundaries(tmp_path, budget, boundary):
    with pytest.raises(ValueError, match='finite allowance'):
        if boundary == 'parent':
            transport.render_interchange([], style='apa', locale='en-US', citations=(),
                                         directory=tmp_path, timeout=budget)
        else:
            transport._format_payload({'schema': 'resonance-word-format/1', 'references': [],
                'style': None, 'locale': 'en-US', 'clusters': [], 'cpu_seconds': budget})
    assert not list(tmp_path.iterdir())
