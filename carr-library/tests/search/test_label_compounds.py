import pytest
from hashlib import sha256
from carr_library.search.thematic import Passage


def passage(raw):
    return Passage("w", "work", "edition", "revision", "page", 1,
                   0, len(raw), raw, sha256(raw.encode()).hexdigest())
from carr_library.search.thematic import search, _groups, _quote
from carr_library.search.question_terms import question_match

@pytest.mark.parametrize('query,decoy', [
    ('What vitamin-a deficiency damages vision?', 'vitamin-B deficiency damages vision'),
    ('What vitamin A-related deficiency damages vision?', 'vitamin B-related deficiency damages vision'),
    ('What vitamin a-related deficiency damages vision?', 'vitamin b-related deficiency damages vision'),
    ('What blood group-o compatibility affects transfusion?', 'blood group-a compatibility affects transfusion'),
    ('What factor-v deficiency affects clotting?', 'factor-X deficiency affects clotting'),
    ('Який вітамін-a впливає на здоров’я?', 'вітамін-b впливає на здоров’я'),
    ('Який білок x-залежний регулює транспорт?', 'білок y-залежний регулює транспорт'),
    ('Яка група-o забезпечує сумісність крові?', 'група-a забезпечує сумісність крові'),
    ('Aký vitamín-a ovplyvňuje zdravie?', 'vitamín-b ovplyvňuje zdravie'),
    ('Aký faktor v-závislý ovplyvňuje zrážanie?', 'faktor x-závislý ovplyvňuje zrážanie'),
    ('Aká skupina-o ovplyvňuje kompatibilitu?', 'skupina-a ovplyvňuje kompatibilitu'),
    ('What blood-group-o compatibility affects transfusion?', 'blood-group-a compatibility affects transfusion'),
    ('What blood-group a compatibility affects transfusion?', 'blood-group b compatibility affects transfusion'),
    ("What vitamin A's deficiency damages vision?", "vitamin B's deficiency damages vision"),
    ('What protein a’s structure affects transport?', 'protein b’s structure affects transport'),
])
def test_label_compound_strict_only(query,decoy):
    docs=[passage(decoy)]
    assert search('w',docs,query)==[]
    assert search('w',docs,query,question_fallback=True)==[]
    assert question_match(query,_groups,_quote) is None

@pytest.mark.parametrize('query,positive', [
    ('What vitamin deficiency damages vision?', 'vitamin deficiency'),
    ('What factor-dependent process supports clotting?', 'factor-dependent process'),
    ('What DNA-based method repairs tissue?', 'DNA-based method'),
    ('Який білок регулює транспорт?', 'білок транспорт'),
    ('Aký vitamín ovplyvňuje zdravie?', 'vitamín zdravie'),
    ('Where is north-west railway archive?', 'north-west railway'),
])
def test_unambiguous_controls(query,positive):
    assert question_match(query,_groups,_quote) is not None
    hit,=search('w',[passage(positive)],query,question_fallback=True)
    assert hit['raw_quote']==positive
    assert hit['question_fallback'] is True
