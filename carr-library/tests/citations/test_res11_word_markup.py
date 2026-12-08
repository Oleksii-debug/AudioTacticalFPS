"""Active markup may not contribute hidden text to Word citations."""
import pytest
from carr_library.citations.word_transport import safe_markup


@pytest.mark.parametrize('outer', ['object', 'iframe'])
@pytest.mark.parametrize('wrong', ['script', 'style', 'object', 'iframe'])
def test_mismatched_closer_does_not_end_suppression(outer, wrong):
    if outer == wrong:
        # Valid closing tags still restore the ordinary visible stream.
        markup = f'<b>До</b><{outer}>hidden</{wrong}><i>After</i>'
    else:
        markup = f'<b>До</b><{outer}></{wrong}>hidden</{outer}><i>After</i>'
    assert safe_markup(markup) == ('ДоAfter', '<b>До</b><i>After</i>')


@pytest.mark.parametrize('outer,inner', [('object', 'iframe'), ('iframe', 'object')])
def test_mismatched_nested_closer_keeps_outer_scope(outer, inner):
    markup = (f'<{outer}><{inner}></{outer}>hidden1</{inner}>'
              f'hidden2</{outer}><u>Žilina &amp; Київ</u>')
    assert safe_markup(markup) == ('Žilina & Київ', '<u>Žilina &amp; Київ</u>')


@pytest.mark.parametrize('tag', ['object', 'iframe', 'script', 'style'])
def test_well_formed_active_content_is_discarded(tag):
    markup = f'<i>A</i><{tag}>hidden</{tag}><b>B</b>'
    assert safe_markup(markup) == ('AB', '<i>A</i><b>B</b>')


@pytest.mark.parametrize('markup,expected', [
    ('<object></iframe>hidden', ('', '')),
    ('<object><iframe></object>hidden</iframe>more', ('', '')),
    ('<object/><b>Visible</b>', ('Visible', '<b>Visible</b>')),
    ('<span style="font-variant:small-caps"><span>Smith</span></span>',
     ('Smith', '<span style="font-variant:small-caps">Smith</span>')),
    ('<div class="csl-left-margin">[1]</div><div class="csl-right-inline">Title</div>',
     ('[1] Title', '[1] Title')),
    ('<i>Київ</i><br><sup>2</sup>', ('Київ\n2', '<i>Київ</i><br><sup>2</sup>')),
])
def test_unclosed_and_ordinary_markup(markup, expected):
    assert safe_markup(markup) == expected
