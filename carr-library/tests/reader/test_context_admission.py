"""Reject invalid reader requests before invoking an authorized source loader."""
from dataclasses import replace

import pytest

from carr_library.citations.anchors import Identity, Locator, Metadata, make_anchor
from carr_library.reader.context import open_context


RAW = 'Київ: за́мок — New York 42.\n'
IDENTITY = Identity('A', 'book', 'b' * 64, 'revision')
META = Metadata('Автор', 'Book')


def anchor(index):
    return make_anchor(IDENTITY, Locator('logical_segment', index), RAW,
                       0, len(RAW), META, text_verified=True)


def load(identity, locator):
    return identity, locator, RAW, True


def forbidden(*args):
    pytest.fail('Invalid request must not load a source page')


@pytest.mark.parametrize('position', [-1, 2, True, 0.0, '0', None])
def test_invalid_clipboard_position_precedes_io(position):
    context = open_context('A', [anchor(1), anchor(2)], load)
    with pytest.raises(IndexError):
        context.clipboard('A', position, 'quote', forbidden)


@pytest.mark.parametrize('mode', ['html', '', None, 1, ['quote']])
def test_invalid_clipboard_mode_precedes_io(mode):
    context = open_context('A', [anchor(1)], load)
    with pytest.raises(ValueError):
        context.clipboard('A', 0, mode, forbidden)


@pytest.mark.parametrize('field,value', [
    ('start', True), ('start', -1), ('end', 0), ('end', len(RAW) + 1),
    ('raw_length', float(len(RAW))), ('raw_length', 0), ('raw_sha256', 'not-a-digest'),
    ('quote', None), ('quote', 'wrong length'), ('locator', None),
    ('identity', None), ('metadata', None),
])
def test_malformed_second_anchor_precedes_any_io(field, value):
    # The first page must not be loaded even if the invalid slice comes later.
    with pytest.raises(ValueError):
        open_context('A', [anchor(1), replace(anchor(2), **{field: value})], forbidden)


@pytest.mark.parametrize('anchors', [None, [object()], [anchor(1), None]])
def test_invalid_anchor_container_is_controlled(anchors):
    with pytest.raises(ValueError):
        open_context('A', anchors, forbidden)


def test_non_callable_source_loader_is_controlled():
    with pytest.raises(ValueError):
        open_context('A', [anchor(1)], None)


def test_overlong_generator_stops_at_existing_span_limit_plus_one():
    # Saved evidence already admits at most 64 contiguous pages. A direct
    # context request should neither exhaust a longer iterable nor load pages.
    consumed = []

    def source():
        for index in range(1, 66):
            consumed.append(index)
            yield anchor(index)
        pytest.fail('Context exhausted more than the maximum plus one')

    with pytest.raises(ValueError):
        open_context('A', source(), forbidden)
    assert consumed == list(range(1, 66))


def test_exact_64_page_span_and_unicode_remain_supported():
    context = open_context('A', (anchor(i) for i in range(1, 65)), load)
    assert len(context.pages) == 64
    assert context.page(63).raw_text == RAW
    assert context.clipboard('A', 63, 'quote', load) == RAW
    assert context.clipboard('A', 0, 'citation', load).endswith('Segment 1 (unpaginated)')


def test_valid_copy_still_checks_every_page_and_preserves_original():
    context = open_context('A', [anchor(1), anchor(2)], load)
    seen = []

    def drift(identity, locator):
        seen.append(locator.index)
        return identity, locator, RAW if locator.index == 1 else RAW + '!', True

    with pytest.raises(ValueError):
        context.clipboard('A', 0, 'quote', drift)
    assert seen == [1, 2]
    assert context.page(0).raw_text == RAW
    assert context.clipboard('A', 0, 'both', load).startswith(RAW + '\n\nCitation: ')


@pytest.mark.parametrize('field,value', [('author', 7), ('title', []), ('volume', {}), ('edition', True)])
def test_invalid_metadata_field_precedes_io(field, value):
    entry = replace(anchor(1), metadata=replace(META, **{field: value}))
    with pytest.raises(ValueError):
        open_context('A', [entry], forbidden)


def test_missing_optional_metadata_still_has_accessible_fallback():
    entry = replace(anchor(1), metadata=Metadata(None, None))
    context = open_context('A', [entry], load)
    assert context.clipboard('A', 0, 'citation', load) == (
        'Unknown author, Unknown title, edition unknown, Segment 1 (unpaginated)')
