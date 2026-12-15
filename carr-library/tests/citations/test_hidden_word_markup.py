"""Passive Word projection must exclude explicitly hidden HTML elements."""
import pytest
from carr_library.citations.word_transport import safe_markup


@pytest.mark.parametrize('attribute', ['hidden', 'hidden=""', 'HIDDEN',
                                      'hidden="false"', 'hidden="until-found"'])
def test_hidden_attribute_excludes_content(attribute):
    markup = f'<b>Київ</b><span {attribute}><i>not a citation</i></span><u>Žilina</u>'
    assert safe_markup(markup) == ('КиївŽilina', '<b>Київ</b><u>Žilina</u>')


@pytest.mark.parametrize('tag', ['span', 'div', 'b', 'i', 'p', 'custom-element'])
def test_nested_same_tag_does_not_end_hidden_ancestor(tag):
    markup = f'<{tag} hidden>secret<{tag}>secret2</{tag}>secret3</{tag}><i>Visible</i>'
    assert safe_markup(markup) == ('Visible', '<i>Visible</i>')


@pytest.mark.parametrize('markup,expected', [
    ('<b>Before<span hidden><span>one</span>two</span>After</b>', ('BeforeAfter', '<b>BeforeAfter</b>')),
    ('<span hidden><div><span>one</span>two</div>three</span>Visible', ('Visible', 'Visible')),
    ('<span hidden><template><span>one</span></template>two</span>Visible', ('Visible', 'Visible')),
    ('<span hidden><object></span>one</object>two</span>Visible', ('Visible', 'Visible')),
    ('<i>Before</i><br hidden><b>After</b>', ('BeforeAfter', '<i>Before</i><b>After</b>')),
    ('<i>Before</i><br hidden/><b>After</b>', ('BeforeAfter', '<i>Before</i><b>After</b>')),
    ('<span hidden/>Visible', ('Visible', 'Visible')),
    ('<span hidden><img hidden><br>secret</span>Visible', ('Visible', 'Visible')),
    ('<span hidden><span>secret</span>remaining', ('', '')),
    ('<b aria-hidden="true">Visible</b>', ('Visible', '<b>Visible</b>')),
    ('<span data-hidden="true">Visible</span>', ('Visible', 'Visible')),
    ('<span style="font-variant:small-caps">Smith<span hidden>noise</span> Jones</span>',
     ('Smith Jones', '<span style="font-variant:small-caps">Smith Jones</span>')),
    ('<div class="csl-left-margin">[1]</div><div class="csl-right-inline" hidden>noise</div>'
     '<div class="csl-right-inline">Title</div>', ('[1] Title', '[1] Title')),
    ('<b>&lt;span hidden&gt;Book&lt;/span&gt;</b>', ('<span hidden>Book</span>', '<b>&lt;span hidden&gt;Book&lt;/span&gt;</b>')),
])
def test_hidden_scope_and_passive_output(markup, expected):
    assert safe_markup(markup) == expected


def test_hidden_depth_and_following_visible_same_tag():
    markup = '<span hidden>' + '<span>' * 2000 + 'noise' + '</span>' * 2000
    markup += 'also hidden</span><span>Visible</span>'
    assert safe_markup(markup) == ('Visible', 'Visible')
