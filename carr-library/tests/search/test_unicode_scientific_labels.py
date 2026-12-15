"""A label in any alphabet must not disappear during partial discovery."""
from hashlib import sha256
import pytest
from carr_library.search.thematic import Passage, search, _groups, _quote
from carr_library.search.question_terms import question_match


def passage(raw):
    return Passage('w', 'work', 'edition', 'revision', 'page', 1,
                   0, len(raw), raw, sha256(raw.encode()).hexdigest())


@pytest.mark.parametrize('query,decoy', [
    ('Який вітамін в підтримує здоров’я?', 'вітамін с підтримує здоров’я'),
    ('Який вітамін-в підтримує здоров’я?', 'вітамін-с підтримує здоров’я'),
    ('Який вітамін-а покращує зір?', 'вітамін-с покращує зір'),
    ('Який білок-α регулює транспорт?', 'білок-β регулює транспорт'),
    ('Який фактор-β впливає на ріст?', 'фактор-α впливає на ріст'),
    ('Яка група-о забезпечує сумісність крові?', 'група-а забезпечує сумісність крові'),
    ('Який білок α-залежний регулює транспорт?', 'білок β-залежний регулює транспорт'),
    ('What protein-α regulates transport?', 'protein-β regulates transport'),
    ('What factor-β affects growth?', 'factor-α affects growth'),
    ('What protein α-dependent regulates transport?', 'protein β-dependent regulates transport'),
    ('Aký proteín-α reguluje transport?', 'proteín-β reguluje transport'),
    ('Aký faktor β-závislý ovplyvňuje rast?', 'faktor α-závislý ovplyvňuje rast'),
    ('What gene-δ controls growth?', 'gene-γ controls growth'),
    ('What subunit-λ regulates transport?', 'subunit-κ regulates transport'),
    ('Яка субодиниця-δ регулює транспорт?', 'субодиниця-γ регулює транспорт'),
    ('What vitamin-a deficiency damages vision?', 'vitamin-b deficiency damages vision'),
])
def test_scientific_label_is_not_optional(query, decoy):
    docs = [passage(decoy)]
    assert search('w', docs, query) == []
    assert search('w', docs, query, question_fallback=True) == []
    assert question_match(query, _groups, _quote) is None


@pytest.mark.parametrize('query,positive', [
    ('Який вітамін покращує зір?', 'вітамін зір'),
    ('Який білок регулює транспорт?', 'білок транспорт'),
    ('What protein-dependent mechanism regulates transport?', 'protein-dependent mechanism'),
    ('Aký faktor ovplyvňuje rast?', 'faktor rast'),
    ('Where is north-west railway archive?', 'north-west railway'),
])
def test_ordinary_discovery_remains_available(query, positive):
    hit, = search('w', [passage(positive)], query, question_fallback=True)
    assert hit['raw_quote'] == positive
    assert hit['question_fallback'] is True
    assert hit['page_sha256'] == sha256(positive.encode()).hexdigest()
