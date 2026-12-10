"""Inert synthetic tamper controls for the independent wire /4 auditor.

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

SOURCE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SOURCE / 'scripts'))
import audit_source_group_research_cohort as audit


# Preserve the original wire4 source/provider pins after the live service evolves.
SERVICE = SOURCE / 'tests/research/fixtures/historical_wire4_local_answers_c3f5.py.txt'
PROVIDER = SOURCE / 'tests/research/fixtures/historical_wire4_providers_c3f5.py.txt'
QUALIFIER = SOURCE / 'tests/research/fixtures/historical_wire4_qualifier_c3f5.py.txt'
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
    return dict(schema='carr-research-draft/4',
        evidence={row['key']: dict(basis=[row['key'] + '.1'],
            finding='The name "Alpha" is generated prose.', role='answer')
            for row in selected['sources']},
        result=dict(joint=dict(basis=[], text=''), requirements=[
            dict(question='What is supplied for this requested relation?',
                 units=[row['key']], verdict='established') for row in selected['sources']]))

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
            claims=[dict(text=response['evidence'][row['key']]['finding'], evidence=[row['key']]) for row in selected['sources']],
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


class SourceGroupAuditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        before = set(sys.modules)
        cls.frozen = audit.frozen_functions(SERVICE, PROVIDER, QUALIFIER)
        cls.added_modules = set(sys.modules) - before
        old = SOURCE / 'docs/evidence/res11-local-research-answers-20261209/v7/reviewer-tools/audit_span3_research_cohort.py'
        cls.old_hash = sha256(old.read_bytes()).hexdigest()

    def setUp(self):
        self.case, self.selected, self.binding = fixture()
        self.sources, _ = audit.source_checks(self.selected, self.case, self.binding)
        self.spans = audit.checked_spans(self.selected, self.frozen)
        self.response = answer(self.selected)

    def inspect(self, value):
        return audit.protocol_checks(value, self.sources, self.spans, 'en')

    def test_exact_frozen_sources_without_product_import(self):
        self.assertFalse(any(name == 'carr_library' or name.startswith('carr_library.') for name in self.added_modules))
        self.assertEqual(self.old_hash, audit.PREVIOUS_AUDITOR_SHA256)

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

    def test_schema_ids_only_and_finite_source_groups(self):
        schema = self.frozen.schema(audit.InertInput(self.selected))
        self.assertNotIn('anyOf', schema)
        self.assertEqual(schema['type'], 'object')
        self.assertEqual(set(schema['required']), {'evidence', 'result', 'schema'})
        self.assertEqual(sorted(schema['properties']), ['evidence', 'result', 'schema'])
        groups = schema['properties']['evidence']
        self.assertEqual(set(groups['required']), {'E1', 'E2'})
        self.assertEqual(set(groups['properties']), {'E1', 'E2'})
        self.assertFalse(groups['additionalProperties'])
        for key in ('E1', 'E2'):
            active, inactive = groups['properties'][key]['anyOf']
            fields = active['properties']
            self.assertEqual(inactive['properties']['basis'], {'const': []})
            self.assertEqual(inactive['properties']['finding']['const'], '')
            self.assertEqual(inactive['properties']['role']['const'], 'irrelevant')
            self.assertEqual(fields['basis']['maxItems'], 64)
            self.assertEqual(fields['basis']['items']['enum'], [key + '.1'])
            self.assertEqual(fields['finding']['maxLength'], 1800)
            self.assertNotIn('pattern', fields['finding'])
            self.assertEqual(sorted(fields), ['basis', 'finding', 'role'])
        result = schema['properties']['result']
        self.assertEqual(sorted(result['properties']), ['joint', 'requirements'])
        requirements = result['properties']['requirements']
        self.assertEqual(requirements['maxItems'], 33)
        established, missing = requirements['items']['anyOf']
        self.assertEqual(missing['properties']['units'], {'const': []})
        self.assertEqual(missing['properties']['verdict']['const'], 'missing')
        fields = established['properties']
        self.assertEqual(sorted(fields), ['question', 'units', 'verdict'])
        self.assertEqual(fields['question']['maxLength'], 240)
        self.assertEqual(set(fields['units']['items']['enum']), {'E1', 'E2', 'J'})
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
        projected = self.inspect(self.response)
        self.assertEqual(projected['status'], 'answer')
        self.assertEqual(len(projected['claims']), 2)
        for prose in ['A name “Beta” or «Gamma» is generated prose.', 'The literal name "Delta" remains a name.']:
            value = copy.deepcopy(self.response)
            value['evidence']['E1']['finding'] = prose
            self.inspect(value)
        for prose in ['See page 4.', 'At p. 6.', 'Див. стор. 8.', 'Див. сторінку 2.']:
            value = copy.deepcopy(self.response)
            value['evidence']['E1']['finding'] = prose
            with self.subTest(prose=prose), self.assertRaisesRegex(ValueError, 'page reference'):
                self.inspect(value)

    def test_requirement_240_boundary_controls_and_nonfinite_json(self):
        value = copy.deepcopy(self.response)
        value['result']['requirements'][0]['question'] = 'q' * 240
        self.inspect(value)
        for bad in ['q' * 241, ' ', 'q\x00', 'q\t']:
            value['result']['requirements'][0]['question'] = bad
            with self.subTest(bad=repr(bad[:8])), self.assertRaises(ValueError):
                self.inspect(value)
        for malformed in ['{"x":1,"x":2}', '{"x":NaN}', '{"x":1e9999}', '"\\ud800"']:
            with self.subTest(malformed=malformed), self.assertRaises((ValueError, UnicodeError)):
                audit.decode(malformed)

    def test_span_ids_64_bound_and_same_source_membership(self):
        table = {f'E1.{n}': SimpleNamespace(source_key='E1') for n in range(1, 66)}
        table['E2.1'] = SimpleNamespace(source_key='E2')
        value = copy.deepcopy(self.response)
        value['evidence']['E1']['basis'] = [f'E1.{n}' for n in range(1, 65)]
        audit.protocol_checks(value, self.sources, table, 'en')
        value['evidence']['E1']['basis'].append('E1.65')
        with self.assertRaises(ValueError):
            audit.protocol_checks(value, self.sources, table, 'en')
        for bad in [['E2.1'], ['E1.1', 'E1.1'], ['E1.999'], [True], []]:
            value = copy.deepcopy(self.response)
            value['evidence']['E1']['basis'] = bad
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.inspect(value)

    def test_any_missing_derives_empty_abstention_in_both_locales(self):
        value = copy.deepcopy(self.response)
        value['result']['requirements'][0].update(verdict='missing', units=[])
        for language, reason in (
            ('en', 'The supplied excerpts do not establish the requested fact.'),
            ('uk', 'Надані уривки не підтверджують запитуваного факту.')):
            projected = audit.protocol_checks(value, self.sources, self.spans, language)
            self.assertEqual(projected, {'status': 'abstain', 'claims': [], 'reason': reason})
        # Valid latent findings are retained only in raw evidence, never claims.
        self.assertTrue(value['evidence']['E1']['finding'])
        for field, data in [('status', 'answer'), ('claims', []), ('reason', '')]:
            invalid = copy.deepcopy(value)
            invalid[field] = data
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.inspect(invalid)
        value['result']['requirements'][0]['units'] = ['E1']
        with self.assertRaises(ValueError):
            self.inspect(value)

    def test_exact_source_set_and_all_answer_unit_coverage(self):
        edits = [
            lambda value: value['evidence'].pop('E2'),
            lambda value: value['evidence'].update(E3=copy.deepcopy(value['evidence']['E1'])),
            lambda value: value['result']['requirements'].pop(),
            lambda value: value['result']['requirements'].append(copy.deepcopy(value['result']['requirements'][0])),
            lambda value: value['result']['requirements'][0].update(units=[True]),
            lambda value: value['result']['requirements'][0].update(units=['E1', 'E1']),
            lambda value: value['result']['requirements'][0].update(units=[]),
            lambda value: value['result']['requirements'][0].update(verdict=True),
            lambda value: value['evidence']['E1'].update(role='unknown'),
            lambda value: value.update(unexpected='field'),
        ]
        for edit in edits:
            value = copy.deepcopy(self.response)
            edit(value)
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                self.inspect(value)

    def test_inert_full_cohort_preflight_save_reopen_restore_and_bytes(self):
        with tempfile.TemporaryDirectory(prefix='wire4-audit-inert-') as tmp:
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
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory(prefix='wire4-preflight-inert-') as tmp:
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
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory(prefix='wire4-wire-inert-') as tmp:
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
        with tempfile.TemporaryDirectory(prefix='wire4-truncation-inert-') as tmp:
            root = Path(tmp)
            args = inert_cohort(root, self.frozen)
            envelope = audit.read(root / 'case-01/response.json')
            envelope['choices'][0]['finish_reason'] = 'length'
            envelope['choices'][0]['message']['content'] = '{"evidence":{'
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
        with tempfile.TemporaryDirectory(prefix='wire4-accepted-invalid-inert-') as tmp:
            root = Path(tmp)
            args = inert_cohort(root, self.frozen)
            envelope = audit.read(root / 'case-01/response.json')
            content = json.loads(envelope['choices'][0]['message']['content'])
            content['result']['requirements'][0]['verdict'] = 'missing'
            envelope['choices'][0]['message']['content'] = canonical(content)
            write(root / 'case-01/response.json', envelope)
            report = audit.audit(args)
            self.assertEqual(report['mechanical_verdict'], 'FAIL')
            self.assertIn('accepted a protocol-invalid', report['cases'][0]['errors'][0])

    def test_no_response_attempt_remains_incomplete(self):
        with tempfile.TemporaryDirectory(prefix='wire4-no-response-inert-') as tmp:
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
        with tempfile.TemporaryDirectory(prefix='wire4-setup-failed-inert-') as tmp:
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
        with tempfile.TemporaryDirectory(prefix='wire4-orphan-inert-') as tmp:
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
        with tempfile.TemporaryDirectory(prefix='wire4-pin-inert-') as tmp:
            altered = Path(tmp) / 'service.py'
            altered.write_bytes(SERVICE.read_bytes() + b'\nraise RuntimeError(\"must not execute\")\n')
            with self.assertRaisesRegex(ValueError, 'frozen source changed'):
                audit.frozen_functions(altered, PROVIDER, QUALIFIER)

    def test_source_copy_corruption_refused(self):
        with tempfile.TemporaryDirectory(prefix='wire4-byte-corruption-inert-') as tmp:
            root = Path(tmp)
            args = inert_cohort(root, self.frozen)
            next((root / 'restored-library').rglob('*.txt')).write_bytes(b'Not the frozen original.')
            with self.assertRaisesRegex(ValueError, 'outside its frozen corpus'):
                audit.audit(args)

    def test_missing_save_reopen_receipt_is_not_a_pass(self):
        with tempfile.TemporaryDirectory(prefix='wire4-save-reopen-inert-') as tmp:
            root = Path(tmp)
            args = inert_cohort(root, self.frozen)
            result = audit.read(root / 'result.json')
            result['cases'][0].pop('notebook_reopen')
            write(root / 'case-01/result.json', result['cases'][0])
            write(root / 'result.json', result)
            report = audit.audit(args)
            self.assertEqual(report['mechanical_verdict'], 'FAIL')
            self.assertIn('save/reopen', report['cases'][0]['errors'][0])


    def test_joint_premises_derive_one_claim_with_selected_source_citation_order(self):
        value = copy.deepcopy(self.response)
        for item in value['evidence'].values():
            item['role'] = 'premise'
        value['result']['joint'] = dict(basis=['E2', 'E1'], text='A joint inert conclusion.')
        value['result']['requirements'] = [dict(question='What joint relation is supplied?',
            units=['J'], verdict='established')]
        expected = {'status': 'answer', 'reason': '', 'claims': [
            {'text': 'A joint inert conclusion.', 'evidence': ['E1', 'E2']}]}
        self.assertEqual(self.inspect(value), expected)
        # The auditor proves projection, never the conclusion's truth.
        self.assertNotIn('semantic_acceptance', expected)

    def test_irrelevant_source_cannot_hide_or_promote_generated_text(self):
        valid = copy.deepcopy(self.response)
        valid['evidence']['E1'] = dict(basis=[], finding='', role='irrelevant')
        valid['result']['requirements'] = [valid['result']['requirements'][1]]
        projected = self.inspect(valid)
        self.assertEqual(projected['claims'], [
            {'text': valid['evidence']['E2']['finding'], 'evidence': ['E2']}])
        mutations = [
            lambda v: v['evidence']['E1'].update(finding='An unrelated assertion.'),
            lambda v: v['evidence']['E1'].update(basis=['E1.1']),
            lambda v: v['result']['requirements'][0].update(units=['E1']),
            lambda v: v['result']['joint'].update(basis=['E1'], text='A hidden conclusion.'),
        ]
        for mutate in mutations:
            value = copy.deepcopy(valid)
            mutate(value)
            with self.subTest(mutate=mutate), self.assertRaises(ValueError):
                self.inspect(value)

    def test_premise_and_joint_use_obligations_cannot_be_bypassed(self):
        base = copy.deepcopy(self.response)
        for item in base['evidence'].values():
            item['role'] = 'premise'
        base['result']['joint'] = dict(basis=['E1', 'E2'], text='An inert relational conclusion.')
        base['result']['requirements'] = [dict(question='What is the requested relation?',
            units=['J'], verdict='established')]
        mutations = [
            lambda v: v['result']['requirements'][0].update(units=['E1']),
            lambda v: v['result']['joint'].update(basis=['E1']),
            lambda v: v['result']['joint'].update(basis=[]),
            lambda v: v['result']['joint'].update(text=''),
            lambda v: v['result']['joint'].update(basis=['E1', 'E1']),
            lambda v: v['result']['joint'].update(basis=['foreign']),
            lambda v: v['result']['joint'].update(text='See page 7.'),
        ]
        for mutate in mutations:
            value = copy.deepcopy(base)
            mutate(value)
            with self.subTest(mutate=mutate), self.assertRaises(ValueError):
                self.inspect(value)
        direct = copy.deepcopy(self.response)
        direct['result']['joint'] = dict(basis=['E1', 'E2'], text='Unused joint conclusion.')
        with self.assertRaisesRegex(ValueError, 'not used'):
            self.inspect(direct)
        direct['result']['requirements'][0]['units'].append('J')
        self.assertEqual(len(self.inspect(direct)['claims']), 3)

    def test_missing_still_validates_every_group_and_all_existing_references(self):
        value = copy.deepcopy(self.response)
        value['result']['requirements'][0].update(verdict='missing', units=[])
        self.assertEqual(self.inspect(value)['claims'], [])
        for mutate in [
            lambda v: v['evidence'].pop('E2'),
            lambda v: v['evidence']['E2'].update(basis=['foreign']),
            lambda v: v['result']['requirements'][1].update(units=['foreign']),
            lambda v: v['result']['joint'].update(basis=['E2'], text=''),
        ]:
            changed = copy.deepcopy(value)
            mutate(changed)
            with self.subTest(mutate=mutate), self.assertRaises(ValueError):
                self.inspect(changed)

    def test_all32_sources_and_optional_joint_are33_generated_claims(self):
        keys = [f'E{number}' for number in range(1, 33)]
        sources = {key: {} for key in keys}
        spans = {key + '.1': SimpleNamespace(source_key=key) for key in keys}
        value = dict(schema='carr-research-draft/4',
            evidence={key: dict(basis=[key + '.1'], finding='Inert finding ' + key + '.', role='answer')
                      for key in reversed(keys)},
            result=dict(joint=dict(basis=list(reversed(keys)), text='Inert joint conclusion.'),
                requirements=[dict(question='Which inert unit is supplied?', units=[key], verdict='established')
                              for key in keys] + [
                    dict(question='Which joint unit is supplied?', units=['J'], verdict='established')]))
        projected = audit.protocol_checks(value, sources, spans, 'en')
        self.assertEqual(len(projected['claims']), 33)
        self.assertEqual([c['evidence'] for c in projected['claims'][:-1]], [[key] for key in keys])
        self.assertEqual(projected['claims'][-1]['evidence'], keys)
        too_many = copy.deepcopy(value)
        too_many['result']['requirements'].append(
            dict(question='Another bounded item?', units=['J'], verdict='established'))
        with self.assertRaisesRegex(ValueError, 'bounded requested'):
            audit.protocol_checks(too_many, sources, spans, 'en')
        too_many = copy.deepcopy(value)
        too_many['evidence']['E33'] = dict(basis=[], finding='', role='irrelevant')
        with self.assertRaisesRegex(ValueError, 'source group'):
            audit.protocol_checks(too_many, {**sources, 'E33': {}}, spans, 'en')
        too_large = copy.deepcopy(value)
        for item in too_large['evidence'].values():
            item['finding'] = 'x' * 1800
        with self.assertRaisesRegex(ValueError, 'byte bound'):
            audit.protocol_checks(too_large, sources, spans, 'en')

    def test_32_source_schema_keeps_required_groups_and_provider_size_bound(self):
        selected = dict(language='en', mode='summary', sources=[
            dict(key=f'E{number}', anchor=dict(quote='Inert source.')) for number in range(1, 33)])
        schema = self.frozen.schema(audit.InertInput(selected))
        keys = [f'E{number}' for number in range(1, 33)]
        self.assertEqual(schema['properties']['evidence']['required'], keys)
        self.assertEqual(set(schema['properties']['evidence']['properties']), set(keys))
        self.assertLessEqual(len(canonical(schema).encode()), 64 * 1024)
        selected['sources'].append(dict(key='E33', anchor=dict(quote='Excess source.')))
        with self.assertRaises(ValueError):
            self.frozen.schema(audit.InertInput(selected))

    def test_finding1800_and_joint1800_bounds_are_independent(self):
        value = copy.deepcopy(self.response)
        value['evidence']['E1']['finding'] = 'x' * 1800
        self.inspect(value)
        value['evidence']['E1']['finding'] += 'x'
        with self.assertRaises(ValueError):
            self.inspect(value)
        value = copy.deepcopy(self.response)
        value['result']['joint'] = dict(basis=['E1'], text='j' * 1800)
        value['result']['requirements'][0]['units'].append('J')
        self.inspect(value)
        value['result']['joint']['text'] += 'j'
        with self.assertRaises(ValueError):
            self.inspect(value)

    def test_joint_only_missing_answer_is_not_promoted_to_an_answer(self):
        value = copy.deepcopy(self.response)
        for item in value['evidence'].values():
            item['role'] = 'premise'
        value['result']['joint'] = dict(basis=['E1', 'E2'], text='An inert proposed conclusion.')
        value['result']['requirements'] = [
            dict(question='A related established relation?', units=['J'], verdict='established'),
            dict(question='The original missing relation?', units=[], verdict='missing')]
        projected = self.inspect(value)
        self.assertEqual(projected['status'], 'abstain')
        self.assertEqual(projected['claims'], [])

    def test_response_and_raw_findings_cannot_silently_replace_generated_claims(self):
        with tempfile.TemporaryDirectory(prefix='wire4-promotion-inert-') as tmp:
            root = Path(tmp)
            args = inert_cohort(root, self.frozen)
            draft = audit.read(root / 'case-01/draft.json')
            draft['claims'][0]['text'] = draft['input']['sources'][0]['anchor']['quote']
            write(root / 'case-01/draft.json', draft)
            (root / 'case-01/draft.txt').write_text(rendered(draft), encoding='utf-8')
            report = audit.audit(args)
            self.assertEqual(report['mechanical_verdict'], 'FAIL')
            self.assertIn('retained product draft differ', report['cases'][0]['errors'][0])


    def test_nontext_response_cannot_be_reclassified_as_a_valid_saved_draft(self):
        for field, value in (
            ('tool_calls', [{'id': 'inert-tool-call'}]),
            ('function_call', {'name': 'inert'}),
            ('audio', {'id': 'inert'}),
            ('refusal', 'Inert refusal.')):
            with self.subTest(field=field), tempfile.TemporaryDirectory(prefix='wire4-envelope-inert-') as tmp:
                root = Path(tmp)
                args = inert_cohort(root, self.frozen)
                envelope = audit.read(root / 'case-01/response.json')
                envelope['choices'][0]['message'][field] = value
                write(root / 'case-01/response.json', envelope)
                report = audit.audit(args)
                self.assertEqual(report['mechanical_verdict'], 'FAIL')
                self.assertTrue(report['cases'][0]['protocol_errors'])



if __name__ == '__main__':
    unittest.main(verbosity=2)
