"""The passive projector must not inherit browser iframe raw-text parsing."""
from html.parser import HTMLParser

import pytest
from carr_library.citations.word_transport import safe_markup


@pytest.mark.parametrize('rawtext', [
    ('script', 'style'),
    ('script', 'style', 'xmp', 'iframe', 'noembed', 'noframes'),
])
@pytest.mark.parametrize('inner', ['object', 'iframe'])
def test_iframe_nested_suppression_is_independent_of_parser_defaults(monkeypatch, rawtext, inner):
    monkeypatch.setattr(HTMLParser, 'CDATA_CONTENT_ELEMENTS', rawtext)
    if inner == 'iframe':
        markup = '<iframe><iframe>hidden1</iframe>hidden2</iframe><b>Visible</b>'
    else:
        markup = '<iframe><object></iframe>hidden1</object>hidden2</iframe><b>Visible</b>'
    assert safe_markup(markup) == ('Visible', '<b>Visible</b>')
