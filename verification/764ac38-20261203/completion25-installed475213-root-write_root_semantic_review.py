from __future__ import annotations
import collections
import hashlib
import json
from pathlib import Path

ROOT = Path('/tmp/resonance-installed475213-764ac38')
EVIDENCE = ROOT / 'work/evidence'
def identity(raw):
    return {'blob': hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest(),
            'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
def read(path):
    return json.loads(path.read_bytes())
authority = read(ROOT / 'inputs/authority.json')
direct = read(ROOT / 'work/direct-local-materialization.json')
invocation = read(ROOT / 'audit/integrity-invocation.json')
reconstruction = read(ROOT / 'audit/export-reconstruction.json')
assert authority['actual']['run_id'] == 47521320880
assert authority['actual']['qualifier'] == '1219121569a63db6ded6cef8d45a8ae95dc2383a'
assert direct['schema'] == 'resonance-madlad7-v2-direct-local-original-zip/2'
assert direct['status'] == 'DATA_ONLY_VERIFIED' and direct['authority'] == authority
assert invocation['status'] == reconstruction['status'] == 'PASS'
original_identities = {}
def original(name):
    raw = (EVIDENCE / name).read_bytes()
    observed = identity(raw)
    assert {k: observed[k] for k in ('bytes', 'sha256')} == {
        k: direct['files'][name][k] for k in ('bytes', 'sha256')}
    original_identities[name] = observed
    return raw
all64_raw = original('native/run/all64-review.json')
all64 = json.loads(all64_raw)
assert all64['linguistic_quality'] == 'NOT_REVIEWED'
rows = all64['rows']
assert len(rows) == 64
assert {(r['direction'], r['id']) for r in rows} == {
    (d, f'Q{i:03}') for d in ('en-uk', 'uk-en') for i in range(1, 33)}

# These are the root's assessments after reading the complete current pairs.
# The actual source, reference and derivative fields below remain verbatim data.
common = {
 1: 'The paying person, 42 euros, financial bank, later riverside location and event order remain identifiable.',
 2: 'Castle/building and lock are rendered in the complete sentence; the unlocked-door negation remains.',
 3: 'Illumination is on while the bag has low weight; the two senses of light remain distinct.',
 4: 'The mechanical spring breaks in the spring season, explicitly not in winter.',
 5: 'The polite envelope-sealing request and its precedence over leaving remain; the EN-to-UK narrowing is recorded separately.',
 6: 'The patient, negative taking event and second dose remain; no new treatment instruction is introduced.',
 7: 'Only three of seventeen samples pass; the output does not invert this into fourteen passes.',
 8: 'At least five remains a lower bound; the obligation to leave those files unchanged remains.',
 9: 'The temperature falls from negative three to negative twelve degrees Celsius; minus glyph variation does not change either value.',
 10: '1.25 is contrasted with, and not replaced by, 12.5 metres; decimal punctuation is a valid locale change.',
 11: '24 November 2026, the named traveller, Kyiv as origin and Lviv as destination remain; naming precision is recorded for UK-to-EN.',
 12: 'The female speaker tells the male recipient to retain his own copy; speaker, recipient and ownership are not reversed.',
 13: 'The meeting moves from Monday to Thursday, with 09:30 retained.',
 14: 'The failed-verification condition continues to prohibit installing that archive.',
 15: 'A server response coexists with an incomplete translation; response is not promoted into successful completion.',
 16: 'The reported question still distinguishes cancellation from a paused/suspended state; UK-to-EN task terminology is qualified separately.',
 17: 'The original and editable derivative remain contrasted; the exact permission/state precision issue is recorded separately.',
 18: 'Resonance increases the response and damping decreases it; both technical concepts and opposing effects remain.',
 19: 'The first paragraph defines resonance and the next reuses the same term; cross-sentence reference is preserved.',
 20: 'Association/connection is explicitly not presented as proof of causation.',
 21: 'The narrator says they will return but not today; attribution, future return and temporal negation remain.',
 22: 'The quoted label continues to mean draft and finality remains negated; the EN-to-UK target-language defect is recorded separately.',
 23: 'The exact neutral identifier QX-17 identifies the record, and the prohibition against changing it remains.',
 24: 'The exact neutral label A_B-09 is explicitly not a password.',
 25: 'Volume is lowered before recording begins; the direction and order of the request remain.',
 26: 'A clear voice and audible background noise remain simultaneously true.',
 27: 'The narrator reads the quotation aloud without changing its words.',
 28: 'The construction-site context disambiguates cranes as machines.',
 29: 'The flying-at-dawn wetland context disambiguates cranes as birds, consistently contrasting with the construction example.',
 30: 'After restart, continuation is at the next unfinished section and explicitly not the beginning.',
 31: 'Eight observations precede lunch and six follow it; two groups are compared without combining, with the paragraph boundary preserved.',
 32: 'The ordered source verification, separate translation and retention of both versions remain across both paragraphs.'
}
precision = {
 ('en-uk','Q005'): "The original 'leave' is broader than 'перед від'їздом', which favours departure by transport. The request and temporal order survive, but the situation is narrowed.",
 ('en-uk','Q022'): "The output uses the Russian-form quoted label 'черновик' where standard Ukrainian would use 'чернетка'. Draft/non-final meaning is retained, but target-language lexical quality is weaker.",
 ('uk-en','Q011'): "'Nikolay' and 'Kiev' are not the preferred Ukrainian-based forms 'Mykola' and 'Kyiv'. The fixed checklist allows transliteration variation, and date/origin/destination remain intact; exact naming needs review.",
 ('uk-en','Q016'): "'Mission' narrows the generic task/job wording. Canceled versus suspended is still distinguished and the reported question is retained.",
 ('uk-en','Q017'): "'Unchanged' states a current state more directly than the stronger immutable/cannot-edit sense. The editable derivative contrast is retained, but permission precision is weakened."
}
editorial = {
 ('en-uk','Q003'): "'Світло було включено' is less idiomatic than 'ввімкнене'; the on-state versus light-weight contrast is intact.",
 ('en-uk','Q017'): "The substantivized 'похідний' omits an explicit material/document noun and reads awkwardly, while the differing edit permissions remain clear.",
 ('en-uk','Q026'): "'Фоновий шум був чутно' has awkward agreement; the noise's audibility and the voice's clarity are both preserved.",
 ('en-uk','Q030'): "'Продовжуйте на ... розділі' is an awkward prepositional choice, but next-unfinished-section and not-the-beginning are explicit.",
 ('uk-en','Q006'): "The sentence omits English articles but retains the patient, second dose and negation."
}
secondary = {
 ('en-uk','Q006'): 'Imperfective aspect differs from the reference without changing the tested negative second-dose proposition.',
 ('en-uk','Q025'): "The form 'Зменшіть' is retained as an editorial observation against the reference 'Зменште'; lowering and before-recording meaning remain clear.",
 ('en-uk','Q027'): 'The past imperfective reading does not alter aloud quotation reading or word preservation.',
 ('uk-en','Q001'): 'Elena is an adapted name form; financial-bank versus riverbank disambiguation and agent continuity remain.',
 ('uk-en','Q012'): 'Irina/Peter are adapted forms rather than preferred Ukrainian-based transliterations. Had to remains compatible with має; roles and ownership remain.',
 ('uk-en','Q019'): 'The definite article in the resonance is stylistically unnecessary in this context, without introducing a different concept.',
 ('uk-en','Q025'): 'Added Please changes politeness, not the action, direction or order.'
}
review_rows = []
for row in rows:
    key = (row['direction'], row['id'])
    assert hashlib.sha256(row['source'].encode()).hexdigest() == row['source_sha256']
    assert hashlib.sha256(row['derivative'].encode()).hexdigest() == row['derivative_sha256']
    category = 'precision' if key in precision else 'editorial' if key in editorial else 'adequate'
    reason = common[int(row['id'][1:])]
    limit = precision.get(key, editorial.get(key))
    review_rows.append({'original_row': row,
        'root_assessment': {'category': category, 'complete_pair_read': True,
            'reason': reason, 'limitation': limit, 'secondary_observation': secondary.get(key),
            'confirmed_material_error': False, 'reference_is_nonexclusive': True}})
counts = dict(collections.Counter(r['root_assessment']['category'] for r in review_rows))
assert counts == {'adequate': 54, 'editorial': 5, 'precision': 5}

notes, longs = {}, {}
for direction in ('en-uk','uk-en'):
    original('native/run/matrix/quality-review-' + direction + '.json')
    original('native/run/matrix/' + direction + '/structured-translation.json')
    original('native/run/matrix/' + direction + '/bilingual.txt')
    data = reconstruction['reconstructed_documents'][direction]
    assert len(data['documents']) == 2
    note = data['documents'][0]
    note_source = ''.join(x['text'] for x in note['sections'])
    note_derivative = ''.join(x['translated'] for x in note['sections'])
    assert len(note['sections']) == 216
    assert '\n\n'.join(''.join(x['text'] for x in document['sections']) for document in data['documents']) == data['source']
    assert '\n\n'.join(''.join(x['translated'] for x in document['sections']) for document in data['documents']) == data['derivative']
    assert original('native/run/matrix/' + direction + '/original.txt').decode('utf-8') == data['source']
    assert original('native/run/matrix/' + direction + '/translated.txt').decode('utf-8') == data['derivative']
    notes[direction] = {'full_source': note_source, 'full_derivative': note_derivative,
        'source_identity': identity(note_source.encode()), 'derivative_identity': identity(note_derivative.encode()),
        'all_216_sections_read': True, 'all_32_formal_pairs_also_read_in_full_context': True,
        'original_inter_document_separator': '\n\n',
        'complete_exports_equal_whole_documents_joined_by_original_separator': True,
        'heading_and_both_introduction_paragraphs': data['note_introduction'],
        'literal_fences_markers_identifiers_and_spacing_preserved': all(
            x['text'] == x['translated'] for x in note['sections'] if x['kind'] == 'literal'),
        'assessment': ('The research-note heading, payment of42euros, bank/riverbank contrast, castle/lock wording in Ukrainian, resonance term, speaker and unlocked-door negation are retained. The complete note also retains all32 reviewed pairs and literal context.'
            if direction == 'en-uk' else
            'The scientific-note heading, payment of42euros, bank/riverbank contrast, resonance and unlocked-door negation remain. The introductory castle/castle reading is weaker contextual disambiguation and is recorded as precision, not unqualified adequacy. The complete note retains all32 reviewed pairs and literal context.'),
        'confirmed_material_errors': 0}
    if direction == 'uk-en':
        notes[direction]['homograph_limitation'] = {
            'exact_source': data['note_introduction'][2]['text'],
            'exact_output': data['note_introduction'][2]['translated'],
            'classification': 'precision',
            'explanation': 'The unaccented source замок admits castle/lock senses. The following unlocked-door sentence makes lock the preferred contextual reading. Castle/castle is therefore not labelled equally preferred or fully adequate, but the fixed nonexclusive-source rubric does not establish a unique material proposition contradiction from this homograph alone. No accent, replacement noun or repaired output is introduced.',
            'formal_Q002_is_separately_reviewed': True,
            'preferred_contextual_translation_not_substituted': True}
    long = data['long']
    units = {}
    for name, text in long.items():
        assert len(text) % 60 == 0
        unit = text[:len(text)//60]
        assert text == unit * 60
        units[name] = {'full_text': text, 'complete_identity': identity(text.encode()),
            'fully_reviewed_unit': unit, 'exact_repetitions': 60,
            'whole_string_equals_all_60_units': True, 'remainder_characters': 0}
    longs[direction] = {'complete_source_and_derivative': units,
        'full_review_method': 'Read the complete retained strings and the full distinct source/output unit; exact whole-string equality proves every one of60 occurrences and leaves no omitted or unexamined remainder. No beginning/end sample is used as a substitute for the whole.',
        'numbers_city_technical_term_and_consistency_requirement_retained_in_all_60_units': True,
        'omitted_or_condensed_units': 0, 'extra_units': 0, 'confirmed_material_errors': 0,
        'limitations': (["'названий у джерелі' and 'термін ... послідовним' are literal/awkward wording; the named city,17observations and continuing resonance-term consistency remain."]
            if direction == 'en-uk' else ["Kiev is a conventional but nonpreferred Ukrainian city spelling.", "Should is less categorical than must but remains a normative reading of має; the requirement is not negated or omitted."])}

exports = []
for entry in reconstruction['exports']:
    name = 'native/run/matrix/' + entry['path']
    raw = original(name)
    assert len(raw) == entry['bytes'] and hashlib.sha256(raw).hexdigest() == entry['sha256']
    exports.append({'path': name, 'role': entry['role'], **identity(raw)})
assert len(exports) == 14 and sum(x['role'] == 'payload' for x in exports) == 12
for name, expected in original_identities.items():
    assert identity((EVIDENCE / name).read_bytes()) == expected

report = {
 'schema': 'resonance-madlad7-v2-current-installed-root-semantic-review/1',
 'status': 'PASS_WITH_RECORDED_NONMATERIAL_LIMITATIONS', 'reviewer': 'root',
 'scope': 'Fresh independent root semantic assessment of all actual selected64 pairs, both whole notes and both complete longs from successful installed run47521320880. This document does not publish a release or alter original output.',
 'actual_authority': authority,
 'application_commit': '016373a0dbb7270d5f2da8ba45112a91b4d784fa',
 'application_tree': 'a3f2de3c828f153484be9fb28efb37d6c1051203',
 'criteria': {'reference_is_nonexclusive': True,
    'material': 'Confirmed changed/omitted/invented proposition, entity/number/negation/order or operational meaning under the unchanged source-sensitive rubric.',
    'precision': 'Nonmaterial lexical, contextual, naming, sense or modality narrowing retained explicitly for review.',
    'editorial': 'Awkward grammar, phrase or style with the source proposition retained.',
    'zero_confirmed_material_does_not_mean_error_free_or_preferred_in_every_word': True},
 'coverage': {'short_cases': 64, 'directions': ['en-to-uk','uk-to-en'], 'note_sources': 2,
    'long_sources': 2, 'source_parts': 464, 'export_files': 14, 'provider_posts': 93,
    'retained_wire': 94, 'native_generation_calls': 328, 'native_scoring_calls': 2624},
 'formal_64_counts': {**counts, 'material': 0},
 'all_64_assessments': review_rows, 'complete_notes': notes, 'complete_longs': longs,
 'complete_original_semantic_and_export_identities': original_identities,
 'all14_complete_exports': exports,
 'all_originals_rehashed_after_review': True,
 'current_direct_receipt': identity((ROOT/'work/direct-local-materialization.json').read_bytes()),
 'current_integrity_invocation': identity((ROOT/'audit/integrity-invocation.json').read_bytes()),
 'full_current_export_reconstruction': identity((ROOT/'audit/export-reconstruction.json').read_bytes()),
 'producer_not_reviewed_labels_preserved': True, 'output_repair': False,
 'all_original_candidates_retained': True,
 'prior_failed_results': 'PRESERVED_SEPARATELY_NOT_RELABELLED',
 'prior_run_acceptance_or_selected_outputs_reused': False,
 'semantic_conclusion': 'No confirmed material error found in the complete actual requested matrix under the unchanged rubric; the five formal precision issues, five formal editorial issues, contextual homograph limitation and long-text naming/modality/style limitations are retained explicitly.',
 'publication_or_final_product_completion_claimed_by_this_review': False
}
destination = ROOT / 'reviews/root-review.json'
destination.parent.mkdir(exist_ok=True)
raw = (json.dumps(report, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
with destination.open('xb') as stream:
    stream.write(raw)
assert destination.read_bytes() == raw
print(json.dumps({'path': str(destination), **identity(raw), 'status': report['status'],
                  'formal_counts': report['formal_64_counts'], 'complete_notes': len(notes),
                  'complete_longs': len(longs), 'exports': len(exports),
                  'export_bytes': sum(x['bytes'] for x in exports)}, indent=2))
