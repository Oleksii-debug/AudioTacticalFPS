"""Inert synthetic tamper controls for the independent wire /3 auditor.

These are fabricated test receipts, not product/model acceptance evidence.
No actual cohort facts, product module, server, or model is loaded.
"""
import copy
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

import audit_span3_research_cohort as audit


ROOT = Path('/workspace/scratch/37269e3e0ee9')
SOURCE = ROOT / 'resonance-plan6-compose/carr-library'
SERVICE = SOURCE / 'src/carr_library/research/local_answers.py'
PROVIDER = SOURCE / 'src/carr_library/providers.py'
QUALIFIER = SOURCE / 'scripts/qualify_local_research_answers.py'
POLICY = SOURCE / 'tests/research/fixtures/plan6_research_answer_acceptance_v1.json'


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n', encoding='utf-8')


def fixture(number=1, *, mapped=True, segments=False):
    lang = 'uk' if number % 2 == 0 else 'en'
    original_a = '\ufeffFirst inert segment.\r\nLine retained.\fSecond inert segment.' if segments else 'First inert passage.\r\nLine retained.'
    case = dict(id=f'inert-{number}', language=lang, mode='answer',
        question='Який уривок надано?' if lang == 'uk' else 'Which passage is supplied?',
        expected_status='answer', expected_facts=[], sources=[
            dict(id=f'edition-a-{number}', work=f'work-{number}', title='Display "Alpha"',
                 edition='first', text=original_a),
            dict(id=f'edition-b-{number}', work=f'work-{number}',
                 title='Display «Beta»' if mapped else 'Display "Alpha"',
                 edition='second', text='Second inert passage. No outside material.'),
        ])
    selected = dict(workspace=f'workspace-{number}', topic=f'topic-{number}',
        question=case['question'], mode=case['mode'], language=lang, sources=[])
    bindings = []
    for source in case['sources']:
        title = 'Synthetic qualification work: ' + source['work'] if mapped else source['title']
        edition = canonical({'edition': source['edition'], 'source_title': source['title']}) if mapped else source['edition']
        binding = dict(source_id=source['id'], declared_work_id=source['work'],
            original_title=source['title'], original_edition=source['edition'], catalog_title=title,
            catalog_edition=edition, mapping='EXPLICIT_SYNTHETIC_WORK_ALIAS_AND_REVERSIBLE_EDITION_LABEL' if mapped else 'UNCHANGED',
            source_sha256=sha256(source['text'].encode()).hexdigest())
        bindings.append(binding)
        anchors = []
        for index, value in enumerate(source['text'].encode().decode('utf-8-sig').split('\f'), 1):
            anchors.append(dict(identity=dict(workspace=selected['workspace'], edition_id=source['id'],
                revision='revision-' + source['id'], asset_sha256=sha256(source['text'].encode()).hexdigest()),
                locator=dict(kind='logical_segment', index=index, printed=None, verified=False),
                raw_sha256=sha256(value.encode()).hexdigest(), raw_length=len(value),
                start=0, end=len(value), quote=value,
                metadata=dict(author=None, title=title, volume=None, edition=edition)))
        checksum = sha256(canonical(dict(version=1, anchors=anchors)).encode()).hexdigest()
        selected['sources'].extend(dict(key='', evidence_id='evidence-' + source['id'],
            evidence_checksum=checksum, anchor=anchor) for anchor in anchors)
    selected['sources'].sort(key=lambda row: canonical(row['anchor']))
    for index, row in enumerate(selected['sources'], 1):
        row['key'] = f'E{index}'
    receipt = dict(schema='carr-research-fixture-metadata-binding/1', case_id=case['id'],
        workspace=selected['workspace'], topic=selected['topic'], bindings=bindings,
        source_bytes_changed=False, declared_work_groups_changed=False, metadata_sent_to_model=False)
    return case, selected, receipt


def answer(selected):
    return dict(schema='carr-research-draft/3', status='answer', reason='',
        assessment=[dict(requirement='What is supplied for this requested relation?',
            source_id=row['key'], span_ids=[row['key'] + '.1'], sufficient=True)
            for row in selected['sources']],
        claims=[dict(text='The name "Alpha" is generated prose.', evidence=[row['key']], covers=[i])
            for i, row in enumerate(selected['sources'], 1)])


def rendered(draft):
    selected = draft['input']
    lines = ['згенероване судження, не перевірена цитата' if selected['language'] == 'uk'
             else 'generated reasoning, not a verified quotation', draft['reason']]
    for i, claim in enumerate(draft['claims'], 1):
        lines.append(f"{i}. {claim['text']} [{', '.join(claim['evidence'])}]")
    for row in selected['sources']:
        anchor = row['anchor']
        lines.extend([anchor['metadata']['title'],
            'edition ' + str(anchor['metadata']['edition']),
            json.dumps(anchor['quote'], ensure_ascii=False),
            f"edition={anchor['identity']['edition_id']}; revision={anchor['identity']['revision']}; "
            f"raw-sha256={anchor['raw_sha256']}; offsets=[{anchor['start']},{anchor['end']})"])
    return '\n'.join(lines)


def inert_cohort(directory, frozen):
    """Create fake bytes locally solely to test audit behavior, never a model."""
    cases, originals, preflight_rows = [], [], []
    for number in range(1, 11):
        case, selected, binding = fixture(number)
        cases.append(case)
        folder = directory / f'case-{number:02}'
        write(folder / 'input.json', selected)
        write(folder / 'source-metadata-binding.json', binding)
        preflight_rows.append(dict(id=case['id'], directory=folder.name, status='PASS', model_calls=0,
            input_sha256=sha256((folder / 'input.json').read_bytes()).hexdigest(),
            metadata_binding_sha256=sha256((folder / 'source-metadata-binding.json').read_bytes()).hexdigest()))
        wire, spans, document, prompt, schema = audit.expected_request(selected, frozen)
        response = answer(selected)
        request_hash = audit.request_fingerprint(prompt, document, schema)
        result = dict(id=case['id'], language=case['language'], mode=case['mode'],
            status='AUTOMATIC_CHECKS_PASS', model_calls=1, seconds=0,
            operation_id=f'inert-operation-{number}', request_sha256=request_hash,
            prompt_sha256=sha256(prompt.encode()).hexdigest(), source_identity_checks='PASS',
            original_bytes_unchanged=True, saved_note_id=f'inert-note-{number}',
            notebook_reopen='PASS_WITHOUT_MODEL_CALL')
        draft = dict(input=selected, status='answer', reason='',
            claims=[dict(text=row['text'], evidence=row['evidence']) for row in response['claims']],
            model=audit.MODEL, operation_id=result['operation_id'], request_sha256=request_hash)
        write(folder / 'request.json', wire)
        write(folder / 'response.json', dict(model=audit.MODEL,
            choices=[dict(message=dict(role='assistant', content=canonical(response)), finish_reason='stop')],
            usage=dict(completion_tokens=100)))
        write(folder / 'draft.json', draft)
        (folder / 'draft.txt').write_text(rendered(draft), encoding='utf-8')
        write(folder / 'result.json', result)
        originals.append(result)
        for source in case['sources']:
            digest = sha256(source['text'].encode()).hexdigest()
            for store in ('synthetic-library', 'restored-library', 'research-backup'):
                target = directory / store / 'assets' / (digest + '.txt')
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(source['text'].encode())
    write(directory / 'frozen-corpus.json', dict(schema='inert-auditor-test/1', cases=cases))
    policy_raw = POLICY.read_bytes()
    assert sha256(policy_raw).hexdigest() == audit.POLICY
    (directory / 'frozen-policy.json').write_bytes(policy_raw)
    setup = dict(schema='carr-research-source-setup-preflight/1', status='PASS',
        model_calls=0, automatic_retry=False, cases=preflight_rows)
    write(directory / 'source-setup-preflight.json', setup)
    result = dict(source_commit=audit.FREEZE_COMMIT, module_sha256=audit.SERVICE_SHA256,
        fixture_sha256=sha256((directory / 'frozen-corpus.json').read_bytes()).hexdigest(),
        policy_sha256=audit.POLICY, automatic_retry=False,
        status='AUTOMATIC_CHECKS_PASS_PENDING_INDEPENDENT_CLAIM_REVIEW',
        model_calls=10, automatic_passes=10, cases=originals, errors=[],
        backup_restore='PASS_WITHOUT_MODEL_CALL', source_setup_preflight='PASS',
        source_setup_preflight_sha256=sha256((directory / 'source-setup-preflight.json').read_bytes()).hexdigest(),
        prompt_sha256_by_language_and_mode={language: {mode: sha256(frozen.prompt(language, mode).encode()).hexdigest()
            for mode in ('answer', 'summary')} for language in ('en', 'uk')})
    write(directory / 'result.json', result)
    return SimpleNamespace(cohort_directory=directory, cohort='INERT_TEST_ONLY', role='REGRESSION',
        source_commit=audit.FREEZE_COMMIT, service=SERVICE, provider=PROVIDER, qualifier=QUALIFIER,
        fixture_sha256=result['fixture_sha256'], output=directory / 'independent-test-review.json')


class Span3AuditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frozen = audit.frozen_functions(SERVICE, PROVIDER, QUALIFIER)
        cls.old_hash = sha256((ROOT / 'evidence/audit_assessed_research_cohort.py').read_bytes()).hexdigest()

    def setUp(self):
        self.case, self.selected, self.binding = fixture()
        self.sources, _ = audit.source_checks(self.selected, self.case, self.binding)
        self.spans = audit.checked_spans(self.selected, self.frozen)
        self.response = answer(self.selected)

    def inspect(self, value):
        return audit.protocol_checks(value, self.sources, self.spans, 'en')

    def test_exact_frozen_sources_without_product_import(self):
        self.assertFalse(any(name == 'carr_library' or name.startswith('carr_library.') for name in sys.modules))
        self.assertEqual(self.old_hash, 'f358e084fc3fc7b02d6a2efc88207f0e84bf23d0a5c414cb7f53db412a357b4e')

    def test_pure_span_exact_384_boundary(self):
        selected = {'language': 'en', 'sources': [{'key': 'E1', 'anchor': {'quote': 'x' * 384 + 'y'}}]}
        rows = list(audit.checked_spans(selected, self.frozen).values())
        self.assertEqual([(r.key, r.start, r.end, r.text) for r in rows],
            [('E1.1', 0, 384, 'x' * 384), ('E1.2', 384, 385, 'y')])

    def test_span_sentence_boundary_unicode_and_crlf_are_not_normalized(self):
        value = 'e\u0301' * 96 + '.\r\n' + '中🙂' * 150
        selected = {'language': 'uk', 'sources': [{'key': 'E1', 'anchor': {'quote': value}}]}
        rows = list(audit.checked_spans(selected, self.frozen).values())
        self.assertEqual(rows[0].end, 195)
        self.assertEqual(''.join(row.text for row in rows), value)
        self.assertTrue(all(row.end - row.start <= 384 for row in rows))

    def test_span_256_bound_and_257_refusal(self):
        value = {'language': 'en', 'sources': [{'key': 'E1', 'anchor': {'quote': 'x' * (384 * 256)}}]}
        self.assertEqual(len(audit.checked_spans(value, self.frozen)), 256)
        value['sources'][0]['anchor']['quote'] += 'x'
        with self.assertRaisesRegex(ValueError, 'span budget'):
            audit.checked_spans(value, self.frozen)

    def test_independent_coverage_rejects_bad_pure_span_result(self):
        for row in [audit.inert_span('E1.1', 'E1', 1, 2, 'x'),
                    audit.inert_span('E1.2', 'E1', 0, 2, 'xx'),
                    audit.inert_span('E1.1', 'E1', 0, 1, 'y')]:
            with self.subTest(row=row), self.assertRaises(ValueError):
                audit.checked_spans({'language': 'en', 'sources': [{'key': 'E1', 'anchor': {'quote': 'xx'}}]},
                    SimpleNamespace(spans=lambda _: (row,)))

    def test_schema_ids_only_and_finite_branch_bounds(self):
        schema = self.frozen.schema(audit.InertInput(self.selected))
        answer_branch, abstain_branch = schema['anyOf']
        fields = answer_branch['properties']['assessment']['items']['properties']
        self.assertEqual(fields['requirement'], {'type': 'string', 'minLength': 1, 'maxLength': 240})
        self.assertEqual(fields['span_ids']['maxItems'], 64)
        self.assertEqual(fields['span_ids']['items']['enum'], ['E1.1', 'E2.1'])
        self.assertEqual(fields['sufficient'], {'type': 'boolean', 'const': True})
        self.assertEqual(abstain_branch['properties']['claims'], {'const': []})
        self.assertEqual(abstain_branch['properties']['assessment']['items']['properties']['sufficient'], {'type': 'boolean'})
        self.assertNotIn('pattern', answer_branch['properties']['claims']['items']['properties']['text'])
        self.assertNotIn('First inert passage', canonical(schema))

    def test_metadata_same_titles_preserve_legacy_labels(self):
        case, selected, binding = fixture(mapped=False)
        audit.source_checks(selected, case, binding)
        self.assertEqual([x['catalog_edition'] for x in binding['bindings']], ['first', 'second'])

    def test_metadata_shared_work_preserves_each_original_title_and_edition(self):
        self.assertEqual(len({x['declared_work_id'] for x in self.binding['bindings']}), 1)
        for row, original in zip(self.binding['bindings'], self.case['sources']):
            self.assertEqual(json.loads(row['catalog_edition']), {
                'edition': original['edition'], 'source_title': original['title']})
            self.assertEqual(row['catalog_title'], 'Synthetic qualification work: work-1')

    def test_metadata_receipt_or_anchor_tampering_refused(self):
        edits = [
            lambda s, r: r['bindings'][0].update(original_title='Lost title'),
            lambda s, r: r['bindings'][0].update(declared_work_id='Other work'),
            lambda s, r: s['sources'][0]['anchor']['metadata'].update(edition='first'),
            lambda s, r: r.update(metadata_sent_to_model=True),
        ]
        for edit in edits:
            selected, binding = copy.deepcopy(self.selected), copy.deepcopy(self.binding)
            edit(selected, binding)
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                audit.source_checks(selected, self.case, binding)

    def test_whole_source_formfeed_bom_and_primary_span_checksum(self):
        case, selected, binding = fixture(segments=True)
        sources, exact = audit.source_checks(selected, case, binding)
        self.assertEqual(len(sources), 3)
        self.assertEqual(sorted(row['locator']['index'] for row in exact if row['edition_id'].startswith('edition-a')), [1, 2])
        selected['sources'][0]['evidence_checksum'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'checksum'):
            audit.source_checks(selected, case, binding)

    def test_missing_source_segment_and_wrong_opaque_identity_refused(self):
        case, selected, binding = fixture(segments=True)
        selected['sources'] = selected['sources'][:-1]
        with self.assertRaises(ValueError):
            audit.source_checks(selected, case, binding)
        selected = copy.deepcopy(self.selected)
        selected['sources'][0]['key'] = 'E999'
        with self.assertRaises(ValueError):
            audit.source_checks(selected, self.case, self.binding)

    def test_no_trim_or_partial_quote_even_with_recomputed_hash(self):
        changed = copy.deepcopy(self.selected)
        anchor = changed['sources'][0]['anchor']
        anchor['quote'] = anchor['quote'][:-1]
        anchor['raw_length'] -= 1
        anchor['end'] -= 1
        anchor['raw_sha256'] = sha256(anchor['quote'].encode()).hexdigest()
        with self.assertRaisesRegex(ValueError, 'Original source bytes'):
            audit.source_checks(changed, self.case, self.binding)

    def test_typed_wire_has_1536_and_no_metadata_fields(self):
        wire, _, document, prompt, schema = audit.expected_request(self.selected, self.frozen)
        self.assertEqual(wire['max_tokens'], 1536)
        self.assertEqual([row['role'] for row in wire['messages']], ['system', 'user'])
        self.assertEqual(set(document), {'mode', 'language', 'question', 'sources'})
        self.assertEqual(set(document['sources'][0]), {'id', 'spans'})
        self.assertNotIn('Display', canonical(document))
        profile = {'id': 'qualified-public-qwen', 'name': 'Existing approved local Qwen',
            'provider': 'openai-compatible', 'endpoint': 'http://127.0.0.1:18089/v1',
            'model': audit.MODEL, 'capabilities': ['llm'], 'credential_ref': None, 'local': True}
        request = dict(capability='llm', text=canonical(document), voice=None, duration_seconds=None,
            response_format='json_object', system_text=prompt, response_schema=canonical(schema), max_output_tokens=1536)
        expected = sha256(canonical({'profile': sha256(canonical(profile).encode()).hexdigest(), 'request': request}).encode()).hexdigest()
        self.assertEqual(audit.request_fingerprint(prompt, document, schema), expected)
        request['max_output_tokens'] = 512
        old = sha256(canonical({'profile': sha256(canonical(profile).encode()).hexdigest(), 'request': request}).encode()).hexdigest()
        self.assertNotEqual(old, expected)

    def test_ordinary_quotation_punctuation_allowed_pages_rejected(self):
        self.assertEqual(len(self.inspect(self.response)), 2)
        for prose in ['A name “Beta” or «Gamma» is generated prose.', 'The literal name "Delta" remains a name.']:
            value = copy.deepcopy(self.response)
            value['claims'][0]['text'] = prose
            self.inspect(value)
        for prose in ['See page 4.', 'At p. 6.', 'Див. стор. 8.', 'Див. сторінку 2.']:
            value = copy.deepcopy(self.response)
            value['claims'][0]['text'] = prose
            with self.subTest(prose=prose), self.assertRaisesRegex(ValueError, 'page reference'):
                self.inspect(value)

    def test_requirement_240_boundary_controls_and_nonfinite_json(self):
        value = copy.deepcopy(self.response)
        value['assessment'][0]['requirement'] = 'q' * 240
        self.inspect(value)
        for bad in ['q' * 241, ' ', 'q\x00', 'q\t']:
            value['assessment'][0]['requirement'] = bad
            with self.subTest(bad=repr(bad[:8])), self.assertRaises(ValueError):
                self.inspect(value)
        for malformed in ['{"x":1,"x":2}', '{"x":NaN}', '{"x":1e9999}', '"\\ud800"']:
            with self.subTest(malformed=malformed), self.assertRaises((ValueError, UnicodeError)):
                audit.decode(malformed)

    def test_span_ids_64_bound_and_same_source_membership(self):
        table = {f'E1.{n}': SimpleNamespace(source_key='E1') for n in range(1, 66)}
        value = copy.deepcopy(self.response)
        value['assessment'] = [value['assessment'][0]]
        value['claims'] = [value['claims'][0]]
        value['assessment'][0]['span_ids'] = list(table)[:64]
        audit.protocol_checks(value, self.sources, table, 'en')
        value['assessment'][0]['span_ids'] = list(table)
        with self.assertRaises(ValueError):
            audit.protocol_checks(value, self.sources, table, 'en')
        for bad in [['E2.1'], ['E1.1', 'E1.1'], ['E1.999'], [True], []]:
            value = copy.deepcopy(self.response)
            value['assessment'][0]['span_ids'] = bad
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.inspect(value)

    def test_status_sufficiency_abstention_and_locale(self):
        value = copy.deepcopy(self.response)
        value['assessment'][0]['sufficient'] = False
        with self.assertRaises(ValueError):
            self.inspect(value)
        value.update(status='abstain', claims=[], reason='The supplied excerpts do not establish the requested fact.')
        self.assertEqual(self.inspect(value), [])
        with self.assertRaises(ValueError):
            audit.protocol_checks(value, self.sources, self.spans, 'uk')
        value['reason'] = 'Надані уривки не підтверджують запитуваного факту.'
        audit.protocol_checks(value, self.sources, self.spans, 'uk')
        value['assessment'][0]['sufficient'] = True
        with self.assertRaises(ValueError):
            audit.protocol_checks(value, self.sources, self.spans, 'uk')

    def test_exact_source_set_and_all_assessment_coverage(self):
        edits = [
            lambda value: value['claims'][0].update(evidence=['E2']),
            lambda value: value['claims'][0].update(evidence=['E1', 'E1']),
            lambda value: value['claims'][0].update(covers=[True]),
            lambda value: value['claims'][0].update(covers=[1, 1]),
            lambda value: value['claims'].pop(),
            lambda value: value['assessment'].append(copy.deepcopy(value['assessment'][0])),
            lambda value: value['assessment'][0].update(sufficient='true'),
            lambda value: value.update(unexpected='field'),
        ]
        for edit in edits:
            value = copy.deepcopy(self.response)
            edit(value)
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                self.inspect(value)

    def test_inert_full_cohort_preflight_save_reopen_restore_and_bytes(self):
        with tempfile.TemporaryDirectory(prefix='span3-audit-inert-', dir='/tmp') as tmp:
            args = inert_cohort(Path(tmp), self.frozen)
            report = audit.audit(args)
            self.assertEqual(report['mechanical_verdict'], 'PASS')
            self.assertEqual(report['counts']['response_artifacts'], 10)
            self.assertEqual(report['counts']['saved_reopened_drafts'], 10)
            self.assertEqual(report['independent_semantic_verdict'], 'NOT_ASSESSED')
            self.assertEqual(report['model_calls_by_reviewer'], 0)
            self.assertEqual(report['source_setup_preflight']['prepared_slots'], 10)
            with self.assertRaisesRegex(ValueError, 'overwrite'):
                audit.audit(args)

    def test_preflight_tampered_late_input_or_absent_slot_is_refused(self):
        for mutation in ('late_input', 'missing_slot'):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory(prefix='span3-preflight-inert-', dir='/tmp') as tmp:
                root = Path(tmp)
                args = inert_cohort(root, self.frozen)
                if mutation == 'late_input':
                    value = audit.read(root / 'case-10/input.json')
                    value['question'] = 'Changed after source setup'
                    write(root / 'case-10/input.json', value)
                else:
                    value = audit.read(root / 'source-setup-preflight.json')
                    value['cases'].pop()
                    write(root / 'source-setup-preflight.json', value)
                    result = audit.read(root / 'result.json')
                    result['source_setup_preflight_sha256'] = sha256((root / 'source-setup-preflight.json').read_bytes()).hexdigest()
                    write(root / 'result.json', result)
                with self.assertRaises(ValueError):
                    audit.audit(args)

    def test_wire_budget_and_approval_tampering_are_mechanical_failures(self):
        for mutation in ('max_tokens', 'fingerprint'):
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory(prefix='span3-wire-inert-', dir='/tmp') as tmp:
                root = Path(tmp)
                args = inert_cohort(root, self.frozen)
                if mutation == 'max_tokens':
                    value = audit.read(root / 'case-01/request.json')
                    value['max_tokens'] = 512
                    write(root / 'case-01/request.json', value)
                else:
                    value = audit.read(root / 'case-01/result.json')
                    value['request_sha256'] = '0' * 64
                    write(root / 'case-01/result.json', value)
                    result = audit.read(root / 'result.json')
                    result['cases'][0] = value
                    write(root / 'result.json', result)
                report = audit.audit(args)
                self.assertEqual(report['mechanical_verdict'], 'FAIL')
                self.assertTrue(report['cases'][0]['errors'])

    def test_first_truncation_retained_without_a_product_or_semantic_pass(self):
        with tempfile.TemporaryDirectory(prefix='span3-truncation-inert-', dir='/tmp') as tmp:
            root = Path(tmp)
            args = inert_cohort(root, self.frozen)
            envelope = audit.read(root / 'case-01/response.json')
            envelope['choices'][0]['finish_reason'] = 'length'
            envelope['choices'][0]['message']['content'] = '{"assessment":['
            write(root / 'case-01/response.json', envelope)
            for name in ('draft.json', 'draft.txt'):
                (root / 'case-01' / name).unlink()
            result = audit.read(root / 'result.json')
            case = result['cases'][0]
            case.update(status='FAIL', error='Inert first response was truncated.')
            write(root / 'case-01/result.json', case)
            result.update(status='FAIL', automatic_passes=9)
            write(root / 'result.json', result)
            before = (root / 'case-01/response.json').read_bytes()
            report = audit.audit(args)
            row = report['cases'][0]
            self.assertEqual(row['finish_reason'], 'length')
            self.assertEqual(row['mechanical_verdict'], 'ORIGINAL_PRODUCT_REJECTION_RETAINED')
            self.assertFalse(row['complete_draft'])
            self.assertEqual(report['original_status'], 'FAIL')
            self.assertEqual(report['counts']['saved_reopened_drafts'], 9)
            self.assertEqual(report['independent_semantic_verdict'], 'NOT_ASSESSED')
            self.assertEqual((root / 'case-01/response.json').read_bytes(), before)

    def test_protocol_invalid_draft_acceptance_refused(self):
        with tempfile.TemporaryDirectory(prefix='span3-accepted-invalid-inert-', dir='/tmp') as tmp:
            root = Path(tmp)
            args = inert_cohort(root, self.frozen)
            envelope = audit.read(root / 'case-01/response.json')
            content = json.loads(envelope['choices'][0]['message']['content'])
            content['assessment'][0]['sufficient'] = False
            envelope['choices'][0]['message']['content'] = canonical(content)
            write(root / 'case-01/response.json', envelope)
            report = audit.audit(args)
            self.assertEqual(report['mechanical_verdict'], 'FAIL')
            self.assertIn('accepted a protocol-invalid', report['cases'][0]['errors'][0])

    def test_no_response_attempt_remains_incomplete(self):
        with tempfile.TemporaryDirectory(prefix='span3-no-response-inert-', dir='/tmp') as tmp:
            root = Path(tmp)
            args = inert_cohort(root, self.frozen)
            for name in ('response.json', 'draft.json', 'draft.txt'):
                (root / 'case-01' / name).unlink()
            result = audit.read(root / 'result.json')
            result['cases'][0].update(status='FAIL', error='Inert transport interruption.')
            write(root / 'case-01/result.json', result['cases'][0])
            result.update(status='FAIL', automatic_passes=9)
            write(root / 'result.json', result)
            report = audit.audit(args)
            self.assertEqual(report['mechanical_verdict'], 'INCOMPLETE')
            self.assertEqual(report['counts']['request_artifacts'], 10)
            self.assertEqual(report['counts']['response_artifacts'], 9)
            self.assertEqual(report['cases'][0]['execution_outcome'], 'ATTEMPT_WITHOUT_RESPONSE_RETAINED')

    def test_setup_failure_preserves_all_not_run_and_prohibits_any_call(self):
        with tempfile.TemporaryDirectory(prefix='span3-setup-failed-inert-', dir='/tmp') as tmp:
            root = Path(tmp)
            args = inert_cohort(root, self.frozen)
            setup = audit.read(root / 'source-setup-preflight.json')
            setup['status'] = 'FAIL'
            setup['cases'][0] = dict(id='inert-1', directory='case-01', status='FAIL', model_calls=0, error='Inert setup failure.')
            write(root / 'source-setup-preflight.json', setup)
            (root / 'case-01/input.json').unlink()
            (root / 'case-01/source-metadata-binding.json').unlink()
            result = audit.read(root / 'result.json')
            result.update(status='FAIL', model_calls=0, automatic_passes=0, source_setup_preflight='FAIL',
                source_setup_preflight_sha256=sha256((root / 'source-setup-preflight.json').read_bytes()).hexdigest())
            result.pop('backup_restore')
            for i, row in enumerate(result['cases'], 1):
                case = dict(id=row['id'], language=row['language'], mode=row['mode'],
                    status='NOT_RUN', model_calls=0, seconds=0, error='Inert cohort setup failure.')
                result['cases'][i - 1] = case
                folder = root / f'case-{i:02}'
                write(folder / 'result.json', case)
                for name in ('request.json', 'response.json', 'draft.json', 'draft.txt'):
                    (folder / name).unlink()
            write(root / 'result.json', result)
            report = audit.audit(args)
            self.assertEqual(report['mechanical_verdict'], 'INCOMPLETE')
            self.assertEqual(report['evidence_integrity'], 'PASS')
            self.assertEqual(report['counts']['not_run'], 10)
            self.assertEqual(report['counts']['response_artifacts'], 0)
            self.assertTrue(all(row['execution_outcome'] == 'SETUP_NOT_RUN_RETAINED' for row in report['cases']))
            for name in ('request.json', 'response.json', 'draft.json', 'draft.txt'):
                write(root / 'case-02' / name, {'unexpected': 'inert output'})
                args.output = root / 'second-review.json'
                with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'despite failed'):
                    audit.audit(args)
                (root / 'case-02' / name).unlink()

    def test_orphan_render_cannot_be_classified_as_zero_call_not_run(self):
        with tempfile.TemporaryDirectory(prefix='span3-orphan-inert-', dir='/tmp') as tmp:
            root = Path(tmp)
            args = inert_cohort(root, self.frozen)
            for name in ('request.json', 'response.json', 'draft.json'):
                (root / 'case-01' / name).unlink()
            result = audit.read(root / 'result.json')
            result['cases'][0].update(status='FAIL', model_calls=0, error='Inert pre-dispatch cancellation.')
            result.update(status='FAIL', model_calls=9, automatic_passes=9)
            write(root / 'case-01/result.json', result['cases'][0])
            write(root / 'result.json', result)
            report = audit.audit(args)
            self.assertEqual(report['mechanical_verdict'], 'FAIL')
            self.assertIn('zero-call case has output', report['cases'][0]['errors'][0])

    def test_frozen_hash_mismatch_fails_before_ast_execution(self):
        with tempfile.TemporaryDirectory(prefix='span3-pin-inert-', dir='/tmp') as tmp:
            altered = Path(tmp) / 'service.py'
            altered.write_bytes(SERVICE.read_bytes() + b'\nraise RuntimeError(\"must not execute\")\n')
            with self.assertRaisesRegex(ValueError, 'frozen source changed'):
                audit.frozen_functions(altered, PROVIDER, QUALIFIER)

    def test_source_copy_corruption_refused(self):
        with tempfile.TemporaryDirectory(prefix='span3-byte-corruption-inert-', dir='/tmp') as tmp:
            root = Path(tmp)
            args = inert_cohort(root, self.frozen)
            next((root / 'restored-library').rglob('*.txt')).write_bytes(b'Not the frozen original.')
            with self.assertRaisesRegex(ValueError, 'outside its frozen corpus'):
                audit.audit(args)

    def test_missing_save_reopen_receipt_is_not_a_pass(self):
        with tempfile.TemporaryDirectory(prefix='span3-save-reopen-inert-', dir='/tmp') as tmp:
            root = Path(tmp)
            args = inert_cohort(root, self.frozen)
            result = audit.read(root / 'result.json')
            result['cases'][0].pop('notebook_reopen')
            write(root / 'case-01/result.json', result['cases'][0])
            write(root / 'result.json', result)
            report = audit.audit(args)
            self.assertEqual(report['mechanical_verdict'], 'FAIL')
            self.assertIn('save/reopen', report['cases'][0]['errors'][0])


if __name__ == '__main__':
    unittest.main(verbosity=2)
