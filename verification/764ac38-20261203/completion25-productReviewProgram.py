"""Data-only record of a fresh complete bilingual review of actual run 47521320880.

The judgments below were written after reading every current formal pair, both
complete notes and all 120 long-output units. This script binds those judgments
to unchanged admitted originals; it is neither a model nor a source test runner.
"""
from __future__ import annotations
import ast
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

ROOT = Path('/tmp/resonance-completion25-764ac38/originals')
BASE = ROOT.parent
OUT = Path('/tmp/resonance-installed475213-764ac38/reviews')
SOURCES = Path('/tmp/resonance-workflow-transport-764ac38/staged')

# Labels concern this actual output only. References are nonexclusive.
EN = [
('adequate', 'Preserves Olena, 42 euros, payment at the financial bank and the subsequent river-bank action. The two senses of bank remain distinct.'),
('adequate', 'Preserves the castle, its lock and the explicitly negated locked state of the door; the full proposition is intact.'),
('editorial', 'Both illumination and low weight are correctly distinguished. The calqued wording «Світло було включено» is less natural Ukrainian than the ordinary switched-on construction; this is a fluency issue without proposition loss.'),
('adequate', 'Mechanical spring and the spring season are correctly distinguished, with winter explicitly excluded.'),
('precision', 'The request to seal the envelope before leaving is present, but «перед від\'їздом» narrows the unspecific act of leaving to departure/travel. It does not reverse the order or omit the requested action.'),
('adequate', 'Retains the patient, second dose and negated taking. The aspect choice does not invent an instruction or change the dose number.'),
('adequate', 'Retains only three successful samples out of seventeen. «Проб» is an acceptable sample rendering in this short context.'),
('adequate', 'Retains the lower bound of five, obligation and the unchanged state of the files.'),
('adequate', 'Retains both negative endpoints, Celsius units and a fall from −3 to −12.'),
('adequate', 'Retains 1.25 versus 12.5 metres and their negated contrast; decimal-comma localization is appropriate.'),
('adequate', 'Retains 24 November 2026, Mykola, Kyiv as origin and Lviv as destination. The travel verb remains compatible with the source.'),
('adequate', 'Retains Iryna as speaker, Petro as recipient, the obligation and the recipient\'s ownership of the copy.'),
('adequate', 'Retains movement from Monday to Thursday and 09:30. «Засідання» is a reasonable meeting rendering here.'),
('adequate', 'Retains the verification-failure condition and the instruction not to install. The Ukrainian aspect/tense formulation does not reverse that restriction.'),
('adequate', 'Retains the concession that a responding server still produced an incomplete translation.'),
('adequate', 'Retains the reported question and distinguishes cancellation from suspension/pause. The broader «робота» does not collapse the two states.'),
('editorial', 'Retains the immutable original and editability of the derivative. The substantivized «похідний» lacks a natural explicit noun in this sentence, producing awkward prose rather than changed permission.'),
('adequate', 'Retains resonance amplifying the response and damping reducing it; the opposing scientific effects and terminology are intact.'),
('adequate', 'Retains the first-paragraph definition and the following paragraph\'s reuse of the same term, with consistent resonance terminology.'),
('adequate', 'Retains an association and explicitly denies proof of causation. The statistical use of «асоціацію» is understandable and does not assert causality.'),
('adequate', 'Retains the narrator, promised return and exclusion of today. Ukrainian dialogue dashes are an acceptable rendering of the quoted speech.'),
('precision', 'The quoted «черновик» is a Russian-form lexical intrusion in a Ukrainian output. The draft status and statement that this is not a final version remain clear; record the language/terminology defect without claiming a reversed status.'),
('adequate', 'Retains key QX-17 as the record identifier and the prohibition on changing it; the neutral identifier is exact.'),
('adequate', 'Retains value A_B-09 as a label and not a password; the exact identifier and semantic contrast are present.'),
('adequate', 'Retains lowering the volume before recording starts. The imperative meaning and temporal order are unambiguous.'),
('editorial', 'Retains clear voice and audible background noise together. «Фоновий шум був чутно» has an agreement/construction problem, while its meaning remains clear.'),
('adequate', 'Retains the narrator reading the quotation aloud without changing its words; the Ukrainian aspect is compatible with the source.'),
('adequate', 'Uses construction cranes in the construction-site context and retains the children seeing them nearby.'),
('adequate', 'Uses birds rather than machinery, retaining flight over wetland and the dawn timing.'),
('editorial', 'Retains resuming at the next unfinished section and not the beginning. «Продовжуйте на ... розділі» is an awkward preposition/construction, not a changed resume boundary.'),
('adequate', 'Retains 8 before lunch, 6 afterwards and comparison without combining the groups. Both original paragraphs remain represented.'),
('adequate', 'Retains source verification first, a separate translation next, and keeping both versions finally. Paragraph separation and all three ordered steps remain intact.'),
]
UK = [
('adequate', 'Retains the payer, 42 euros, financial bank and subsequent river-bank action. Elena is a recognizable localized personal-name rendering; it does not introduce another agent.'),
('adequate', 'Correctly renders castle versus lock within the full sentence and retains the door\'s negated locked state.'),
('adequate', 'Correctly distinguishes illumination being on from the bag being light in weight.'),
('adequate', 'Correctly distinguishes the mechanical spring and season and excludes winter.'),
('adequate', 'Preserves the polite request to seal the envelope before leaving, without narrowing it to travel.'),
('editorial', 'The patient, negation and second dose are intact. Missing articles make the English telegraphic rather than ordinary complete prose; no medical instruction is added.'),
('adequate', 'Retains only three out of seventeen samples passing verification/test.'),
('adequate', 'Retains at least five, the obligation and unchanged files.'),
('adequate', 'Retains the negative endpoints, Celsius units and downward change. ASCII minus signs do not alter the values.'),
('adequate', 'Retains 1.25 metres rather than 12.5; decimal dots and US spelling meters are acceptable locale variants.'),
('precision', 'Date, person and Kyiv-to-Lviv route remain recognizable, but Nikolay and Kiev localize the Ukrainian names away from Mykola/Kyiv. This is a naming precision concern, not a demonstrated change to another person, place or journey.'),
('adequate', 'Retains the speaker, recipient and his copy, with an obligation to keep it. Irina/Peter are recognizable conventional localized forms in this nonexclusive-name rubric.'),
('adequate', 'Retains the rescheduled meeting, Monday-to-Thursday change and 09:30.'),
('adequate', 'Retains the failed verification/test condition and the instruction not to install the archive.'),
('adequate', 'Retains the contrast between server response and incomplete translation.'),
('precision', 'Cancellation and suspension are correctly distinguished in a question, but mission narrows the neutral task/job to a more specific purpose. The two operational states are not collapsed or reversed.'),
('precision', 'Unchanged describes the original\'s present state more weakly than immutable describes its editing constraint. The derivative remains explicitly editable and the output does not authorize editing the original; record the loss of precision without inventing a contradictory permission.'),
('adequate', 'Retains resonance amplifying the response and damping decreasing it, with the scientific opposition intact.'),
('adequate', 'Retains the first paragraph\'s definition and the following paragraph\'s use of the same term. The article choice does not alter the relation.'),
('adequate', 'Retains association and the explicit absence of causal proof.'),
('adequate', 'Retains the narrator\'s quoted return promise and not-today restriction; straight quotation marks are harmless formatting.'),
('adequate', 'Retains the visible draft marking and the fact that the document is not final.'),
('adequate', 'Retains exact QX-17, record/entry identification and prohibition on changing it. Article omission before the named key is acceptable technical phrasing.'),
('adequate', 'Retains exact A_B-09 as a value/label rather than a password. Mark is a broad but context-compatible label rendering.'),
('adequate', 'Retains lowering the volume before recording. Added politeness does not change the requested action or order.'),
('adequate', 'Retains clear voice and audible background noise at the same time.'),
('adequate', 'Retains the narrator reading the quote aloud and preserving its words.'),
('adequate', 'Retains children seeing cranes by the construction site; that context supports machinery rather than birds.'),
('adequate', 'Flight, swampland and dawn clearly preserve the bird sense and contrast with the preceding case.'),
('adequate', 'Retains restart, continuation from the next unfinished section and exclusion of the beginning.'),
('adequate', 'Retains the two paragraphs, 8 before lunch and 6 afterwards, and comparison without pooling the groups.'),
('adequate', 'Retains first checking the source, then creating a separate translation, and finally keeping both versions, with the source paragraph division.'),
]


def parse(raw):
    def pairs(values):
        d = {}
        for k, v in values:
            if k in d:
                raise ValueError('Duplicate JSON key')
            d[k] = v
        return d
    return json.loads(raw, object_pairs_hook=pairs,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))


def identity(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
            'git_blob': hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()}


manifest_raw = (BASE/'original-members.json').read_bytes()
assert identity(manifest_raw)['bytes'] == 119889
assert identity(manifest_raw)['sha256'] == 'de45d0f3588ddb1a6fdf9d86c1fa168daa81c84d66dbceda6634dcfa0368239e'
manifest = parse(manifest_raw)
by_path = {r['path']: r for r in manifest}
assert len(by_path) == len(manifest) == 310
inventory_raw = (ROOT/'evidence-inventory.json').read_bytes()
assert identity(inventory_raw)['sha256'] == 'a3132e0b3829a7f08b427b69b4df16628630fe5aed457077f96371f0d04e7ee3'
inventory = parse(inventory_raw)
selected = {}
cache = {}


def original(name):
    raw = (ROOT/name).read_bytes()
    row = identity(raw)
    assert row == {k: by_path[name][k] for k in row}, name
    if name != 'evidence-inventory.json':
        assert {k: row[k] for k in ('bytes', 'sha256')} == inventory['files'][name], name
    selected[name] = {'path': name, **row}
    cache[name] = raw
    return raw


original('evidence-inventory.json')
q = parse(original('native/qualification.json'))
assert q['status'] == 'PASS' and q['start_cli_exit'] == 0
assert q['qualification_commit'] == '1219121569a63db6ded6cef8d45a8ae95dc2383a'
assert q['application_commit'] == '016373a0dbb7270d5f2da8ba45112a91b4d784fa'
assert q['application_tree'] == 'a3f2de3c828f153484be9fb28efb37d6c1051203'
assert q['linguistic_quality'] == 'NOT_REVIEWED'
admission_raw = (BASE/'original-archive-admission.json').read_bytes()
admission = parse(admission_raw)
assert admission['run_id'] == 47521320880 and admission['job_id'] == 145678115744
assert admission['status'] == 'COMPLETE_ORIGINAL_BYTES_ADMITTED_NOT_ACCEPTANCE'

geometry_raw = (SOURCES/'frozen-request-geometry.json').read_bytes()
corpus_raw = (SOURCES/'res09_quality_cases.py').read_bytes()
assert identity(geometry_raw)['git_blob'] == '87c51b0af5e7844f04bd6a0d5db1714125b2b763'
assert identity(corpus_raw)['git_blob'] == '38e65befbed5872258cb8a0da12fa882f98d9a25'
geometry = parse(geometry_raw)
tree = ast.parse(corpus_raw)
cases = ast.literal_eval(next(n.value for n in tree.body if isinstance(n, ast.Assign)
                              and any(isinstance(x, ast.Name) and x.id == 'CASES' for x in n.targets)))
assert len(cases) == 32
all64_raw = original('native/run/all64-review.json')
all64 = parse(all64_raw)
assert all64['linguistic_quality'] == 'NOT_REVIEWED' and len(all64['rows']) == 64

# Bind the reviewed current text to every original application POST and the
# frozen lossless part geometry, without invoking the application/model.
outputs = {}
for r in geometry['all_expected_ordered_requests']:
    request = parse(original(f"native/run/matrix/wire/request-{r['index']}.json"))
    response = parse(original(f"native/run/matrix/wire/response-{r['index']}.json"))
    assert request == {'format': 'text', 'q': r['q'], 'source': r['source'], 'target': r['target']}
    assert set(response) == {'translatedText'} and isinstance(response['translatedText'], str)
    key = (r['source'], r['target'], r['document'], r['section'], r['part'])
    assert key not in outputs
    outputs[key] = response['translatedText']
assert len(outputs) == 93
groups = defaultdict(list)
document_separators = []
for part in geometry['all_source_parts']:
    if part['section'] is None:
        assert part == {'source': part['source'], 'target': part['target'],
                        'document': 1, 'section': None, 'remote': False, 'q': '\n\n'}
        document_separators.append(part)
    else:
        assert hashlib.sha256(part['q'].encode()).hexdigest() == part['source_sha256']
        groups[(part['source'], part['target'], part['document'], part['section'])].append(part)
assert len(geometry['all_source_parts']) == 464 and len(groups) == 434
assert [(p['source'], p['target']) for p in document_separators] == [('en', 'uk'), ('uk', 'en')]

reviews = []
documents = []
longs = []
literal_count = 0
for direction, judgments in [('en-uk', EN), ('uk-en', UK)]:
    assert len(judgments) == 32
    language, target = direction.split('-')
    direction_raw = original(f'native/run/matrix/quality-review-{direction}.json')
    direction_review = parse(direction_raw)
    assert direction_review['linguistic_quality'] == 'NOT_RUN'
    actual_rows = [r for r in all64['rows'] if r['direction'] == direction]
    assert direction_review['cases'] == [{k: v for k, v in r.items() if k != 'direction'} for r in actual_rows]
    structured_path = f'native/run/matrix/{direction}/structured-translation.json'
    structured = parse(original(structured_path))
    assert structured['schema'] == 'carr-structured-translation-export/1'
    assert structured['source_is_immutable'] is True and structured['quotation_authority'] is False
    assert len(structured['documents']) == 2
    direction_parts = [p for p in geometry['all_source_parts'] if p['source'] == language]
    whole_source = ''.join(p['q'] for p in direction_parts)
    whole_actual = ''.join(outputs[(language, target, p['document'], p['section'], p['part'])]
                           if p['remote'] else p['q'] for p in direction_parts)
    assert original(f'native/run/matrix/{direction}/original.txt').decode() == whole_source
    assert original(f'native/run/matrix/{direction}/translated.txt').decode() == whole_actual
    assert '\n\n'.join(''.join(s['text'] for s in d['sections'])
                       for d in structured['documents']) == whole_source
    assert '\n\n'.join(''.join(s['translated'] for s in d['sections'])
                       for d in structured['documents']) == whole_actual
    for doc_index, doc in enumerate(structured['documents']):
        for section_index, section in enumerate(doc['sections']):
            parts = groups[(language, target, doc_index, section_index)]
            assert [p['part'] for p in parts] == list(range(len(parts)))
            source = ''.join(p['q'] for p in parts)
            actual = ''.join(outputs[(language, target, doc_index, section_index, p['part'])]
                             if p['remote'] else p['q'] for p in parts)
            assert source == section['text'] and actual == section['translated']
            if section['kind'] == 'literal':
                literal_count += 1
                assert section['text'] == section['translated']
    sections = structured['documents'][0]['sections']
    marker_rows = [(i, s['text'].strip()[6:]) for i, s in enumerate(sections)
                   if s['kind'] == 'literal' and s['text'].strip().startswith('RES09-Q')]
    assert [x[1] for x in marker_rows] == [r[0] for r in cases]
    for i, (row, authored, judgment) in enumerate(zip(actual_rows, cases, judgments, strict=True)):
        case_id, en, uk, checklist = authored
        expected_source, expected_ref = (en, uk) if language == 'en' else (uk, en)
        assert row['id'] == case_id and row['source'] == expected_source
        assert row['reference'] == expected_ref and row['checklist'] == checklist
        assert row['semantic_review'] == row['fluency_review'] == 'NOT_RUN'
        start = marker_rows[i][0] + 2
        stop = marker_rows[i+1][0] - 1 if i+1 < 32 else len(sections)
        body = sections[start:stop]
        assert ''.join(s['text'] for s in body) == expected_source + '\n\n'
        assert ''.join(s['translated'] for s in body).rstrip('\r\n') == row['derivative']
        assert hashlib.sha256(row['source'].encode()).hexdigest() == row['source_sha256']
        assert hashlib.sha256(row['derivative'].encode()).hexdigest() == row['derivative_sha256']
        assert all(row['exact_tokens'].values())
        reviews.append({'direction': direction, 'id': case_id,
                        'classification': judgment[0], 'assessment': judgment[1],
                        'original_observation': row})
    note = structured['documents'][0]
    note_source = ''.join(s['text'] for s in note['sections'])
    note_actual = ''.join(s['translated'] for s in note['sections'])
    intro_source = note_source.split('```text\nRES09-Q001\n```\n', 1)[0]
    intro_actual = note_actual.split('```text\nRES09-Q001\n```\n', 1)[0]
    note_status = 'adequate_with_formal_limits_recorded' if direction == 'en-uk' else 'precision_with_formal_limits_recorded'
    note_assessment = (
        'The heading is a single research-note translation. Both payment/river-bank sentences, 42 euros, speaker, castle/lock relation, resonance terminology and door negation are present. The protected KEEP_LITERAL_42 &amp; block and all formal-case frames are unchanged. The appended 32 cases carry the individual findings recorded above.'
        if direction == 'en-uk' else
        'The heading and both payment/river-bank sentences are present. The quoted first sentence chooses castle/castle, a weak contextual choice given the later door sentence, while the speaker, resonance statement and not-locked sentence remain intact. The unaccented source homographs admit more than one lexical reading and do not explicitly corefer the door to the second noun. Under the unchanged nonexclusive-source rubric this is recorded precision, not a proved contradictory entity substitution. It is not unqualified adequacy. The protected literal and all 32 appended cases are preserved; formal Q002 itself correctly chooses lock in its full sentence.'
    )
    documents.append({'direction': direction, 'kind': 'complete_note',
                      'classification': note_status, 'assessment': note_assessment,
                      'original_export': selected[structured_path],
                      'source': note_source, 'actual_derivative': note_actual,
                      'source_identity': identity(note_source.encode()),
                      'derivative_identity': identity(note_actual.encode()),
                      'supplemental_introduction_source': intro_source,
                      'supplemental_introduction_actual': intro_actual,
                      'formal_cases_already_counted': 32,
                      'source_and_output_complete_untrimmed': True})
    long_doc = structured['documents'][1]
    source = ''.join(s['text'] for s in long_doc['sections'])
    actual = ''.join(s['translated'] for s in long_doc['sections'])
    assert len(source) % 60 == len(actual) % 60 == 0
    su, tu = source[:len(source)//60], actual[:len(actual)//60]
    assert source == su*60 and actual == tu*60
    expected_source_unit = ('The sample contains 17 observations. Kyiv is named in the source; '
                            'the technical term resonance must remain consistent. ') if language == 'en' else (
                            'Вибірка містить 17 спостережень. Київ названо в джерелі; '
                            'технічний термін резонанс має залишатися послідовним. ')
    assert su == expected_source_unit
    counts = {'observation_number_17': actual.count('17'),
              'city': actual.count('Київ' if language == 'en' else 'Kiev'),
              'technical_term_resonance': actual.count('резонанс' if language == 'en' else 'resonance'),
              'consistency': actual.count('послідовним' if language == 'en' else 'consistent')}
    assert set(counts.values()) == {60}
    longs.append({'direction': direction, 'kind': 'complete_long',
                  'classification': 'adequate' if language == 'en' else 'precision',
                  'assessment': ('All 60 complete units preserve 17 observations, Kyiv being named in the source and the requirement for consistent resonance terminology. The full output is exactly the reviewed complete translated unit repeated 60 times, including its original spaces; no source unit, clause or tail is missing.' if language == 'en' else
                                 'All 60 complete units preserve 17 observations, the named city, source relationship and consistent resonance terminology. The whole output is exactly the reviewed unit repeated 60 times. Kiev is a legacy localized city form and should is a softer modal rendering than the source\'s obligation reading; record those precision limits. There is no omitted unit, numerical change, terminology drift or condensation.'),
                  'source': source, 'actual_derivative': actual,
                  'source_identity': identity(source.encode()),
                  'derivative_identity': identity(actual.encode()),
                  'source_unit': su, 'actual_unit': tu,
                  'whole_source_equals_complete_unit_times_60': True,
                  'whole_actual_equals_complete_unit_times_60': True,
                  'complete_unit_count': 60, 'proposition_counts': counts,
                  'method': 'Every actual unit was displayed/read; full-string equality accounts for every original character and trailing space. The comparison is to the actual reviewed output unit, not an exact-reference quality oracle.'})
assert literal_count == 354 and len(reviews) == 64

export_names = ['bilingual.txt', 'original.txt', 'structured-bilingual.html',
                'structured-translation.json', 'translated.txt', 'translation.narration.json',
                'translation-provenance.json']
exports = []
for direction in ['en-uk', 'uk-en']:
    for name in export_names:
        path = f'native/run/matrix/{direction}/{name}'
        original(path)
        exports.append(selected[path])
assert len(exports) == 14

counts = Counter(r['classification'] for r in reviews)
assert dict(counts) == {'adequate': 54, 'editorial': 5, 'precision': 5}
by_direction = {direction: dict(Counter(r['classification'] for r in reviews
                                     if r['direction'] == direction)) for direction in ('en-uk', 'uk-en')}
for name, raw in cache.items():
    assert (ROOT/name).read_bytes() == raw, name
assert (BASE/'original-members.json').read_bytes() == manifest_raw
assert (BASE/'original-archive-admission.json').read_bytes() == admission_raw

input_manifest = {
    'schema': 'resonance-current-installed-semantic-selected-originals/1',
    'status': 'COMPLETE_SELECTED_ORIGINAL_BYTES_REHASHED',
    'run_id': 47521320880, 'job_id': 145678115744,
    'complete_original_member_manifest': identity(manifest_raw),
    'all_selected_inputs_unchanged_after_review': True,
    'files': [selected[n] for n in sorted(selected)],
}
input_raw = (json.dumps(input_manifest, ensure_ascii=False, indent=2)+'\n').encode()
generator_raw = Path(__file__).read_bytes()
report = {
    'schema': 'resonance-current-installed-complete-product-semantic-review/1',
    'status': 'PASS_COMPLETE_SEMANTIC_REVIEW_WITH_RECORDED_PRECISION_LIMITS',
    'reviewer': 'product_failures',
    'scope': 'Fresh independent review of the unchanged selected outputs from actual installed run 47521320880. This separate review does not overwrite original NOT_REVIEWED labels or create final product/publication acceptance.',
    'actual': {'run_id': 47521320880, 'job_id': 145678115744, 'attempt': 1,
               'qualification_commit': q['qualification_commit'],
               'workflow_blob': 'e976487536f4d4f47e0e1011c59279af3bdde95d',
               'application_commit': q['application_commit'], 'application_tree': q['application_tree'],
               'execution': q['execution'], 'observed_qualification_status': q['status'],
               'observed_start_cli_exit': q['start_cli_exit'],
               'original_qualification_linguistic_label': q['linguistic_quality']},
    'runtime_model_recipe': {k: q[k] for k in ('protocol', 'engine', 'profile_id', 'profile_name',
                                           'model_label', 'core_sha256', 'model', 'recipe', 'recipe_sha256')},
    'current_original_byte_admission': {'path': str(BASE/'original-archive-admission.json'),
                                      **identity(admission_raw), 'full_record': admission},
    'original_inventory': selected['evidence-inventory.json'],
    'selected_originals_manifest': {'path': 'product-semantic-selected-originals.json', **identity(input_raw)},
    'data_only_record_generator': {'path': 'product-build-semantic-review.py', **identity(generator_raw)},
    'frozen_sources': {'geometry': identity(geometry_raw), 'corpus': identity(corpus_raw),
                      'geometry_scope': 'Historical frozen source/part geometry only; its old model/application label is not relabelled as this installed runtime.'},
    'rubric': {
        'reference': 'One acceptable rendering, not an exact-match oracle; judgments concern meaning, terminology, completeness and fluency.',
        'material': 'A definite meaningful omission, contradiction, reversed negation/relation/order, wrong quantity or unambiguous entity substitution, or unsupported factual addition.',
        'precision': 'A recorded lexical narrowing, weaker wording, localization or unresolved contextual disambiguation whose defect does not establish a material contradiction under the source and nonexclusive reference.',
        'editorial': 'Awkward grammar or fluency while the proposition remains clear.',
        'adequate': 'The relevant source propositions and checklist requirements are preserved; a wording difference alone is not an error.',
        'long_coverage': 'All 60 complete source units in each direction must remain; counts alone are insufficient, so whole strings are reconstructed and exactly accounted for.',
        'unchanged_from_prior_review_boundary': True,
        'prior_failed_or_standalone_review_used_as_current_acceptance': False,
    },
    'coverage': {'quality_cases': 64, 'cases_per_direction': 32, 'complete_notes': 2,
                 'complete_longs': 2, 'source_parts': 464, 'structured_sections': 434,
                 'unchanged_literal_sections': 354, 'application_post_bodies_bound': 93,
                 'export_original_identities_rehashed': 14},
    'original_output_binding': {
        'all64_equals_both_original_directional_reviews': True,
        'every_case_source_reference_checklist_equals_frozen_corpus': True,
        'every_case_source_and_derivative_hash_recomputed': True,
        'all93_original_post_bodies_equal_frozen_requests': True,
        'all93_original_response_texts_reconstruct_every_nonliteral_part': True,
        'all464_parts_reconstruct_all434_structured_sections': True,
        'both_explicit_cross_document_separators_retained': document_separators,
        'all464_parts_reconstruct_both_full_source_and_translated_plain_exports': True,
        'all354_literal_sections_unchanged': True,
        'all64_cases_reextracted_from_complete_current_structured_documents': True,
        'all_selected_original_files_match_current_inventory_and_member_manifest': True,
        'complete_selected_file_readback_after_review': True,
        'scope_limit': 'This is source/output and semantic binding. The complete native candidate/token-score/runtime/Job integrity audit remains the separate designated technical review.'},
    'formal_summary': {'adequate': counts['adequate'], 'precision': counts['precision'],
                       'editorial': counts['editorial'], 'material': 0, 'by_direction': by_direction},
    'formal_case_reviews': reviews,
    'complete_note_reviews': documents,
    'complete_long_reviews': longs,
    'full_export_original_identities': exports,
    'supplemental_boundary': {
        'material_errors': 0,
        'note_homograph_classification': 'precision',
        'contextual_limit': 'The later not-locked door sentence favors the lock reading but does not explicitly exclude a castle within a castle or corefer the door with the second noun. The parallel English reference documents intent but is not exclusive evidence. The awkward choice is retained and disclosed, not repaired or declared fully adequate.',
        'long_uk_en_limits': 'Kiev naming and the softer should modal remain explicitly recorded with complete 60-unit preservation.'},
    'guardrails': {'original_semantic_NOT_RUN_and_NOT_REVIEWED_fields_preserved': True,
                   'output_repair_or_replacement': False, 'model_or_recipe_changed': False,
                   'corpus_or_case_checklist_changed': False, 'reference_equality_used_as_quality_verdict': False,
                   'source_software_tests_or_model_inference_invoked': False,
                   'private_or_final_publication_performed': False,
                   'prior_failed_run_output_reused': False,
                   'unqualified_general_translation_quality_claim': False,
                   'final_acceptance_requires_current_root_and_complete_integrity_reviews': True},
}
report_raw = (json.dumps(report, ensure_ascii=False, indent=2)+'\n').encode()
OUT.mkdir(parents=True, exist_ok=True)
for name, raw in [('product-semantic-selected-originals.json', input_raw),
                  ('product-semantic-review.json', report_raw)]:
    with (OUT/name).open('xb') as stream:
        assert stream.write(raw) == len(raw)
    assert (OUT/name).read_bytes() == raw
print(json.dumps({'status': report['status'], 'summary': report['formal_summary'],
                  'coverage': report['coverage'], 'selected_inputs': len(selected),
                  'report': identity(report_raw), 'selected_originals': identity(input_raw),
                  'generator': identity(generator_raw)}, indent=2))
