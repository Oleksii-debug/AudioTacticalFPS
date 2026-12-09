"""HTML logical boundaries must not change with the size of parser buffers."""
import hashlib
import time
import pytest

from carr_library.extract import document_formats_text as formats


def parse(source, *, prefix=(), **options):
    budget = formats._Budget(options.get('max_chars', 10_000_000),
                             options.get('cancelled'), options.get('deadline'))
    title = formats._html(source, budget, prefix)
    for i, row in enumerate(budget.records, 1):
        assert row['logical_locator'] == [*prefix, i]
        assert row['text_sha256'] == hashlib.sha256(row['raw_text'].encode()).hexdigest()
        assert row['physical_index'] is None and row['printed_label'] is None
        assert row['printed_label_verified'] is False
        assert len(row['raw_text']) <= formats._SEGMENT
    return [row['raw_text'] for row in budget.records], budget.warnings, title


@pytest.mark.parametrize('whitespace', [' ', '\t', '\n', '\u00a0'])
@pytest.mark.parametrize('position', ['leading', 'middle', 'trailing'])
def test_long_whitespace_in_visible_block_preserved(whitespace, position):
    gap = whitespace * (3 * formats._SEGMENT + 9)
    left, right = 'Київ e\u0301', 'Žilina 東京'
    expected = {'leading': gap + left + right, 'middle': left + gap + right,
                'trailing': left + right + gap}[position]
    records, _, _ = parse('<pre>' + expected + '</pre>', prefix=(2,))
    assert ''.join(records) == expected


def test_long_indentation_not_a_document_segment():
    gap = ' ' * (3 * formats._SEGMENT + 9)
    records, _, _ = parse('<div>' + gap + '</div><p>Visible</p>' + gap + '<p>Tail</p>')
    assert records == ['Visible', 'Tail']


@pytest.mark.parametrize('attribute', ['hidden', 'aria-hidden="true"',
    'style="display:none"', 'style="visibility:collapse !important"'])
def test_hidden_break_does_not_add_a_newline(attribute):
    records, warnings, _ = parse('<p>До<br ' + attribute + '>Після</p>')
    assert records == ['ДоПісля']
    assert 'html_hidden_content_omitted' in warnings


def test_visible_break_remains_and_hidden_parent_omits_content():
    records, _, _ = parse('<p>Before<br>After<span hidden>private<br>hidden</span>Tail</p>')
    assert records == ['Before\nAfter', 'Tail']


def test_cancel_and_budget_still_enforced():
    source = '<pre>' + ' ' * (3 * formats._SEGMENT) + 'Tail</pre>'
    with pytest.raises(ValueError, match='text budget'):
        parse(source, max_chars=formats._SEGMENT)
    with pytest.raises(InterruptedError):
        parse(source, cancelled=lambda: True)
    with pytest.raises(TimeoutError):
        parse(source, deadline=time.monotonic() - 1)


def test_html_revision_changes_extraction_identity():
    from carr_library.extract.document_formats import extraction_settings
    source = b'<p>Before<br hidden>After</p>'
    preview = formats.extract_text_document(source, '.html')
    assert preview['provenance']['asset_sha256'] == hashlib.sha256(source).hexdigest()
    assert preview['provenance']['html_preview_revision'] == 2
    assert preview['status'] == 'review_required'
    assert [row['raw_text'] for row in preview['records']] == ['BeforeAfter']
    settings = extraction_settings(preview, 'text/html')
    assert settings['provenance']['html_preview_revision'] == 2
    plain = formats.extract_text_document(b'# Markdown', '.md')
    assert 'html_preview_revision' not in plain['provenance']
