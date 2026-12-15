"""Non-citation HTML containers must not supply a passive Word citation."""
import pytest
from carr_library.citations.word_transport import safe_markup


@pytest.mark.parametrize('tag', ['head', 'title', 'template', 'noembed', 'noframes', 'noscript'])
def test_nonvisible_container_excluded(tag):
    markup = f'<b>Київ</b><{tag}><i>not a citation</i></{tag}><u>Žilina</u>'
    assert safe_markup(markup) == ('КиївŽilina', '<b>Київ</b><u>Žilina</u>')


@pytest.mark.parametrize('outer,inner', [('template', 'template'), ('template', 'object'),
                                         ('noembed', 'iframe'), ('noframes', 'template'),
                                         ('head', 'title')])
def test_nested_hidden_scope_survives_mismatched_closer(outer, inner):
    markup = f'<{outer}><{inner}>'
    if outer != inner:
        markup += f'</{outer}>'
    markup += f'hidden1</{inner}>hidden2</{outer}><b>Visible</b>'
    assert safe_markup(markup) == ('Visible', '<b>Visible</b>')


@pytest.mark.parametrize('markup,expected', [
    ('<template><i>incomplete', ('', '')),
    ('<template/><b>Visible</b>', ('Visible', '<b>Visible</b>')),
    ('<i>&lt;title&gt;Book&lt;/title&gt;</i>', ('<title>Book</title>', '<i>&lt;title&gt;Book&lt;/title&gt;</i>')),
    ('<i>Київ</i><br><sup>2</sup>', ('Київ\n2', '<i>Київ</i><br><sup>2</sup>')),
    ('<div class="csl-left-margin">[1]</div><div class="csl-right-inline">Title</div>', ('[1] Title', '[1] Title')),
    ('<span style="font-variant:small-caps"><span>Smith</span></span>', ('Smith', '<span style="font-variant:small-caps">Smith</span>')),
])
def test_preserve_visible_and_escaped_text(markup, expected):
    assert safe_markup(markup) == expected
