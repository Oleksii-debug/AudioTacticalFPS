"""Inert synthetic tamper controls for the independent wire /7 auditor.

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
import audit_whole_request_research_cohort as audit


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
    receipt = dict(schema='carr-research-fixture-metadata-binding/2', case_id=case['id'],
        workspace=selected['workspace'], topic=selected['topic'], bindings=bindings,
        source_bytes_changed=False, declared_work_groups_changed=False,
        model_request_metadata_fields=['title', 'edition'], model_calls=0)
    return case, selected, receipt


def answer(selected):
    return dict(schema='carr-research-draft/7', audit=dict(
        reasoning='The cited inert spans supply the synthetic test findings.', verdict='answer'),
        findings=[dict(basis=[row['key'] + '.1'], text='Generated finding ' + row['key'] + ' names "Alpha".')
                  for row in selected['sources']])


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
            claims=[dict(text=response['findings'][number]['text'], evidence=[row['key']])
                    for number, row in enumerate(selected['sources'])],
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


class WholeRequestAuditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        before = set(sys.modules)
        cls.frozen = audit.frozen_functions(SERVICE, PROVIDER, QUALIFIER)
        cls.added_modules = set(sys.modules) - before
        old = SOURCE / 'scripts/audit_part_grounded_research_cohort.py'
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

    def test_typed_wire_has_1536_and_only_authenticated_label_fields(self):
        wire, _, document, prompt, schema = audit.expected_request(self.selected, self.frozen)
        self.assertEqual(wire['max_tokens'], 1536)
        self.assertEqual([row['role'] for row in wire['messages']], ['system', 'user'])
        self.assertEqual(set(document), {'mode', 'language', 'question', 'sources'})
        self.assertEqual(set(document['sources'][0]), {'id', 'labels', 'spans'})
        for source, row in zip(document['sources'], self.selected['sources']):
            self.assertEqual(source['labels'], {field: row['anchor']['metadata'][field]
                for field in ('title', 'edition')})
            self.assertNotIn(row['evidence_id'], canonical(document))
        self.assertNotIn(self.selected['workspace'], canonical(document))
        self.assertNotIn(self.selected['topic'], canonical(document))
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

    def test_inert_full_cohort_preflight_save_reopen_restore_and_bytes(self):
        with tempfile.TemporaryDirectory(prefix='wire6-audit-inert-') as tmp:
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
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory(prefix='wire6-preflight-inert-') as tmp:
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
            with self.subTest(mutation=mutation), tempfile.TemporaryDirectory(prefix='wire6-wire-inert-') as tmp:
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
        with tempfile.TemporaryDirectory(prefix='wire6-truncation-inert-') as tmp:
            root = Path(tmp)
            args = inert_cohort(root, self.frozen)
            envelope = audit.read(root / 'case-01/response.json')
            envelope['choices'][0]['finish_reason'] = 'length'
            envelope['choices'][0]['message']['content'] = '{"findings":['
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
        with tempfile.TemporaryDirectory(prefix='wire6-accepted-invalid-inert-') as tmp:
            root = Path(tmp)
            args = inert_cohort(root, self.frozen)
            envelope = audit.read(root / 'case-01/response.json')
            content = json.loads(envelope['choices'][0]['message']['content'])
            content['findings'][0]['basis'] = []
            envelope['choices'][0]['message']['content'] = canonical(content)
            write(root / 'case-01/response.json', envelope)
            report = audit.audit(args)
            self.assertEqual(report['mechanical_verdict'], 'FAIL')
            self.assertIn('accepted a protocol-invalid', report['cases'][0]['errors'][0])

    def test_no_response_attempt_remains_incomplete(self):
        with tempfile.TemporaryDirectory(prefix='wire6-no-response-inert-') as tmp:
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
        with tempfile.TemporaryDirectory(prefix='wire6-setup-failed-inert-') as tmp:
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
        with tempfile.TemporaryDirectory(prefix='wire6-orphan-inert-') as tmp:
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
        with tempfile.TemporaryDirectory(prefix='wire6-pin-inert-') as tmp:
            altered = Path(tmp) / 'service.py'
            altered.write_bytes(SERVICE.read_bytes() + b'\nraise RuntimeError(\"must not execute\")\n')
            with self.assertRaisesRegex(ValueError, 'frozen source changed'):
                audit.frozen_functions(altered, PROVIDER, QUALIFIER)

    def test_source_copy_corruption_refused(self):
        with tempfile.TemporaryDirectory(prefix='wire6-byte-corruption-inert-') as tmp:
            root = Path(tmp)
            args = inert_cohort(root, self.frozen)
            next((root / 'restored-library').rglob('*.txt')).write_bytes(b'Not the frozen original.')
            with self.assertRaisesRegex(ValueError, 'outside its frozen corpus'):
                audit.audit(args)

    def test_missing_save_reopen_receipt_is_not_a_pass(self):
        with tempfile.TemporaryDirectory(prefix='wire6-save-reopen-inert-') as tmp:
            root = Path(tmp)
            args = inert_cohort(root, self.frozen)
            result = audit.read(root / 'result.json')
            result['cases'][0].pop('notebook_reopen')
            write(root / 'case-01/result.json', result['cases'][0])
            write(root / 'result.json', result)
            report = audit.audit(args)
            self.assertEqual(report['mechanical_verdict'], 'FAIL')
            self.assertIn('save/reopen', report['cases'][0]['errors'][0])

    def test_nontext_response_cannot_be_reclassified_as_a_valid_saved_draft(self):
        for field, value in (
            ('tool_calls', [{'id': 'inert-tool-call'}]),
            ('function_call', {'name': 'inert'}),
            ('audio', {'id': 'inert'}),
            ('refusal', 'Inert refusal.')):
            with self.subTest(field=field), tempfile.TemporaryDirectory(prefix='wire6-envelope-inert-') as tmp:
                root = Path(tmp)
                args = inert_cohort(root, self.frozen)
                envelope = audit.read(root / 'case-01/response.json')
                envelope['choices'][0]['message'][field] = value
                write(root / 'case-01/response.json', envelope)
                report = audit.audit(args)
                self.assertEqual(report['mechanical_verdict'], 'FAIL')
                self.assertTrue(report['cases'][0]['protocol_errors'])


    def test_schema_has_one_bounded_whole_request_audit_and_only_authentic_spans(self):
        schema=self.frozen.schema(audit.InertInput(self.selected))
        self.assertEqual(schema['type'],'object')
        self.assertEqual(set(schema['required']),{'audit','findings','schema'})
        self.assertEqual(set(schema['properties']),{'audit','findings','schema'})
        self.assertFalse(schema['additionalProperties'])
        fields=schema['properties']['audit']['properties']
        self.assertEqual(list(fields),['reasoning','verdict'])
        self.assertEqual(schema['properties']['audit']['required'],['reasoning','verdict'])
        self.assertFalse(schema['properties']['audit']['additionalProperties'])
        self.assertEqual(fields['reasoning']['type'],'string')
        self.assertEqual((fields['reasoning']['minLength'],fields['reasoning']['maxLength']),(1,800))
        self.assertEqual(fields['verdict'],{'type':'string','enum':['answer','abstain']})
        self.assertEqual(schema['properties']['schema']['const'],'carr-research-draft/7')
        findings=schema['properties']['findings']
        self.assertEqual((findings['minItems'],findings['maxItems']),(0,33))
        self.assertFalse(findings['items']['additionalProperties'])
        self.assertEqual(set(findings['items']['required']),{'basis','text'})
        item=findings['items']['properties']
        self.assertEqual(set(item),{'basis','text'})
        self.assertEqual(item['basis']['items']['enum'],['E1.1','E2.1'])
        self.assertEqual((item['basis']['minItems'],item['basis']['maxItems']),(1,64))
        self.assertEqual(item['text']['maxLength'],1800)
        self.assertNotIn('First inert passage',canonical(schema))
        self.assertNotIn('ask',schema['properties'])

    def test_finding_order_is_preserved_and_citations_use_selected_source_order(self):
        value=copy.deepcopy(self.response)
        value['findings']=[dict(basis=['E2.1','E1.1'],text='Second requested finding.'),
                           dict(basis=['E2.1'],text='First requested finding.')]
        self.assertEqual(self.inspect(value),dict(status='answer',reason='',claims=[
            dict(text='Second requested finding.',evidence=['E1','E2']),
            dict(text='First requested finding.',evidence=['E2'])]))

    def test_supported_negative_is_displayed_and_whole_audit_is_not(self):
        value=copy.deepcopy(self.response)
        value['audit']['reasoning']='An inert rule explicitly prohibits it.'
        value['findings']=[dict(basis=['E1.1'],text='No; the supplied rule prohibits that step.')]
        projected=self.inspect(value)
        self.assertEqual(projected,dict(status='answer',reason='',claims=[
            dict(text='No; the supplied rule prohibits that step.',evidence=['E1'])]))
        self.assertNotIn('An inert rule',canonical(projected))
        self.assertNotIn('semantic_acceptance',projected)

    def test_focused_summary_uses_relevant_subset_without_truncating_original_input(self):
        selected=copy.deepcopy(self.selected)
        selected['mode']='summary';selected['question']='Summarize only the second supplied subject.'
        _,spans,document,_,_=audit.expected_request(selected,self.frozen)
        self.assertEqual([source['id'] for source in document['sources']],['E1','E2'])
        self.assertEqual(set(spans),{'E1.1','E2.1'})
        self.assertEqual(document['question'],selected['question'])
        value=copy.deepcopy(self.response);value['findings']=[value['findings'][1]]
        self.assertEqual(self.inspect(value)['claims'],[dict(text=value['findings'][0]['text'],evidence=['E2'])])

    def test_ordinary_names_and_verbatim_finding_are_preserved_pages_are_refused(self):
        for prose in ['  A name “Beta” or «Gamma» remains prose.\n','The literal name "Delta" remains a name.']:
            value=copy.deepcopy(self.response);value['findings'][0]['text']=prose
            self.assertEqual(self.inspect(value)['claims'][0]['text'],prose)
        for prose in ['See page 4.','At p. 6.','Див. стор. 8.','Див. сторінку 2.']:
            value=copy.deepcopy(self.response);value['findings'][0]['text']=prose
            with self.subTest(prose=prose),self.assertRaisesRegex(ValueError,'page reference'):
                self.inspect(value)

    def test_reasoning_800_codepoint_bound_preserves_unicode_and_newlines(self):
        for reasoning in ('r'*800, 'ї'*799+'\n', '🙂'*800, 'e\u0301'*400):
            self.assertEqual(len(reasoning),800)
            for verdict in ('answer','abstain'):
                with self.subTest(reasoning=reasoning[:4],verdict=verdict):
                    value=copy.deepcopy(self.response)
                    value['audit']=dict(reasoning=reasoning,verdict=verdict)
                    before=copy.deepcopy(value)
                    self.assertEqual(self.inspect(value)['status'],verdict)
                    self.assertEqual(value,before)
                    value['audit']['reasoning']+='x'
                    with self.assertRaisesRegex(ValueError,'reasoning'):self.inspect(value)
        value=copy.deepcopy(self.response)
        value['audit']['reasoning']='  Збережено точні символи.\nSecond line.  '
        self.assertEqual(self.inspect(value)['status'],'answer')

    def test_finding_text_1800_and_structural_text_scalars(self):
        value=copy.deepcopy(self.response);value['findings'][0]['text']='x'*1800
        self.inspect(value)
        for bad in ('x'*1801,'',' ','x\x00','x\t','\ud800',None,True,[]):
            value['findings'][0]['text']=bad
            with self.subTest(bad=repr(bad)[:20]),self.assertRaises((ValueError,UnicodeError)):self.inspect(value)
        for bad in ('x\x00','x\t','\ud800',None,True,[]):
            value=copy.deepcopy(self.response);value['audit']['reasoning']=bad
            with self.subTest(bad=repr(bad)),self.assertRaises((ValueError,UnicodeError)):self.inspect(value)
        for malformed in ['{"x":1,"x":2}','{"x":NaN}','{"x":1e9999}','"\\ud800"']:
            with self.subTest(malformed=malformed),self.assertRaises((ValueError,UnicodeError)):audit.decode(malformed)

    def test_span64_bound_distinctness_and_cross_source_support(self):
        table={f'E1.{number}':SimpleNamespace(source_key='E1') for number in range(1,66)}
        table['E2.1']=SimpleNamespace(source_key='E2')
        value=copy.deepcopy(self.response)
        value['findings'][0]['basis']=[f'E1.{number}' for number in range(1,65)]
        audit.protocol_checks(value,self.sources,table,'en')
        value['findings'][0]['basis'].append('E1.65')
        with self.assertRaises(ValueError):audit.protocol_checks(value,self.sources,table,'en')
        value=copy.deepcopy(self.response);value['findings'][0]['basis']=['E2.1','E1.1']
        self.assertEqual(self.inspect(value)['claims'][0]['evidence'],['E1','E2'])
        for bad in [['E1.1','E1.1'],['foreign'],['E1.999'],[True],[{}],[],'E1.1']:
            value=copy.deepcopy(self.response);value['findings'][0]['basis']=bad
            with self.subTest(bad=bad),self.assertRaises(ValueError):self.inspect(value)
        table={'E1.1':SimpleNamespace(source_key='outside'),'E2.1':SimpleNamespace(source_key='E2')}
        with self.assertRaises(ValueError):audit.protocol_checks(self.response,self.sources,table,'en')

    def test_duplicate_finding_identity_ignores_span_order_but_preserves_distinct_prose(self):
        value=copy.deepcopy(self.response)
        value['findings']=[dict(basis=['E1.1','E2.1'],text='One inert finding.'),
                           dict(basis=['E2.1','E1.1'],text='One inert finding.')]
        with self.assertRaisesRegex(ValueError,'Duplicate original'):self.inspect(value)
        value['findings'][1]['text']='A different inert finding.'
        self.assertEqual(len(self.inspect(value)['claims']),2)
        value['findings'][1]=dict(basis=['E2.1'],text='One inert finding.')
        self.assertEqual(len(self.inspect(value)['claims']),2)

    def test_abstain_verdict_returns_only_localized_abstention_after_all_findings_validated(self):
        value=copy.deepcopy(self.response);value['audit']['verdict']='abstain'
        for language,reason in [('en','The supplied excerpts do not establish the requested fact.'),
                                ('uk','Надані уривки не підтверджують запитуваного факту.')]:
            self.assertEqual(audit.protocol_checks(value,self.sources,self.spans,language),
                             dict(status='abstain',claims=[],reason=reason))
        self.assertTrue(value['findings'][1]['text'])
        for change in [lambda x:x['findings'][1].update(basis=['outside']),
                       lambda x:x['findings'][1].update(text='See page 9.'),
                       lambda x:x['findings'][1].update(text=''),
                       lambda x:x['findings'][1].update(ask='Another question?'),
                       lambda x:x['audit'].pop('reasoning')]:
            bad=copy.deepcopy(value);change(bad)
            with self.subTest(change=change),self.assertRaises(ValueError):self.inspect(bad)

    def test_empty_finding_list_is_only_allowed_with_abstain_verdict(self):
        value=copy.deepcopy(self.response);value['findings']=[]
        with self.assertRaisesRegex(ValueError,'at least one displayed'):self.inspect(value)
        value['audit']['verdict']='abstain'
        self.assertEqual(self.inspect(value),dict(status='abstain',claims=[],
            reason='The supplied excerpts do not establish the requested fact.'))
        for bad in ('',' ','\n',' \n '):
            value['audit']['reasoning']=bad
            with self.subTest(bad=repr(bad)),self.assertRaises(ValueError):self.inspect(value)

    def test_exact_root_audit_finding_shapes_and_old_formats_are_refused(self):
        legacy=dict(schema='carr-research-draft/6',audit=dict(evidence='Inert legacy audit.',
            request_coverage=dict(action_method_order='',attributes_units_editions='',
                conditions_exceptions='',current_state_or_relation='',intervals=''),unresolved=[]),
            findings=copy.deepcopy(self.response['findings']))
        for value in [legacy,dict(legacy,schema='carr-research-draft/7'),
                      dict(schema='carr-research-draft/5',parts=[]),
                      dict(schema='carr-research-draft/4',evidence={},result={}),
                      dict(schema='carr-research-draft/1',status='answer',claims=[],reason='')]:
            with self.subTest(value=value),self.assertRaises(ValueError):self.inspect(value)
        changes=[lambda x:x.update(status='answer'),lambda x:x.update(claims=[]),
                 lambda x:x.update(reason=''),lambda x:x.update(parts=[]),
                 lambda x:x.update(schema='carr-research-draft/6'),lambda x:x.update(findings={}),
                 lambda x:x['audit'].update(ask='An easier generated question?'),
                 lambda x:x['audit'].update(evidence='Inert extra field.'),
                 lambda x:x['audit'].update(request_coverage={}),
                 lambda x:x['audit'].update(unresolved=[]),
                 lambda x:x['audit'].pop('reasoning'),lambda x:x['audit'].pop('verdict'),
                 lambda x:x.update(audit=None),
                 lambda x:x['findings'][0].update(role='answer'),
                 lambda x:x['findings'][0].update(verdict='established'),
                 lambda x:x['findings'][0].pop('text'),
                 lambda x:x['findings'].append(copy.deepcopy(x['findings'][0]))]
        for change in changes:
            bad=copy.deepcopy(self.response);change(bad)
            with self.subTest(change=change),self.assertRaises(ValueError):self.inspect(bad)

    def test_all32_sources_support33_findings_but_bounds_are_not_extended(self):
        keys=[f'E{number}' for number in range(1,33)]
        sources={key:{} for key in keys}
        spans={key+'.1':SimpleNamespace(source_key=key) for key in keys}
        value=copy.deepcopy(self.response)
        value['findings']=[dict(basis=[key+'.1'],text='Inert finding '+key+'.') for key in reversed(keys)]
        value['findings'].append(dict(basis=[key+'.1' for key in reversed(keys)],text='Inert combined finding.'))
        projected=audit.protocol_checks(value,sources,spans,'en')
        self.assertEqual(len(projected['claims']),33)
        self.assertEqual([claim['evidence'] for claim in projected['claims'][:-1]],[[key] for key in reversed(keys)])
        self.assertEqual(projected['claims'][-1]['evidence'],keys)
        excess=copy.deepcopy(value);excess['findings'].append(dict(basis=['E1.1'],text='Another finding.'))
        with self.assertRaisesRegex(ValueError,'bounded original'):audit.protocol_checks(excess,sources,spans,'en')
        with self.assertRaisesRegex(ValueError,'selected source count'):
            audit.protocol_checks(value,{**sources,'E33':{}},spans,'en')
        too_large=copy.deepcopy(value)
        for finding in too_large['findings']:finding['text']='🙂'*500
        with self.assertRaisesRegex(ValueError,'byte bound'):audit.protocol_checks(too_large,sources,spans,'en')

    def test_32_source_and256_span_grammars_are_bounded_without_source_facts(self):
        selected=dict(language='en',mode='summary',sources=[
            dict(key=f'E{number}',anchor=dict(quote='Inert source.')) for number in range(1,33)])
        schema=self.frozen.schema(audit.InertInput(selected))
        enum=schema['properties']['findings']['items']['properties']['basis']['items']['enum']
        self.assertEqual(enum,[f'E{number}.1' for number in range(1,33)])
        self.assertLessEqual(len(canonical(schema).encode()),64*1024)
        self.assertNotIn('Inert source.',canonical(schema))
        selected['sources'].append(dict(key='E33',anchor=dict(quote='Excess source.')))
        with self.assertRaises(ValueError):self.frozen.schema(audit.InertInput(selected))
        selected['sources']=[dict(key='E1',anchor=dict(quote='x'*(384*256)))]
        schema=self.frozen.schema(audit.InertInput(selected))
        enum=schema['properties']['findings']['items']['properties']['basis']['items']['enum']
        self.assertEqual(len(enum),256)
        self.assertLessEqual(len(canonical(schema).encode()),64*1024)

    def test_original_utf8_response_bound_precedes_canonical_decode(self):
        with tempfile.TemporaryDirectory(prefix='wire6-raw-bound-inert-') as tmp:
            root=Path(tmp);args=inert_cohort(root,self.frozen)
            envelope=audit.read(root/'case-01/response.json')
            value=envelope['choices'][0]['message']['content']
            self.assertLess(len(value.encode()),audit.MAX_RESPONSE_BYTES)
            envelope['choices'][0]['message']['content']=value+' '*audit.MAX_RESPONSE_BYTES
            write(root/'case-01/response.json',envelope)
            report=audit.audit(args)
            self.assertEqual(report['mechanical_verdict'],'FAIL')
            self.assertTrue(any('byte bound' in item for item in report['cases'][0]['protocol_errors']))

    def test_whole_audit_or_original_quotes_cannot_replace_displayed_findings(self):
        for replacement in ('audit','verdict','original'):
            with self.subTest(replacement=replacement),tempfile.TemporaryDirectory(prefix='wire6-promotion-inert-') as tmp:
                root=Path(tmp);args=inert_cohort(root,self.frozen)
                draft=audit.read(root/'case-01/draft.json')
                envelope=audit.read(root/'case-01/response.json')
                content=json.loads(envelope['choices'][0]['message']['content'])
                if replacement=='audit':prose=content['audit']['reasoning']
                elif replacement=='verdict':prose=content['audit']['verdict']
                else:prose=draft['input']['sources'][0]['anchor']['quote']
                draft['claims'][0]['text']=prose
                write(root/'case-01/draft.json',draft)
                (root/'case-01/draft.txt').write_text(rendered(draft),encoding='utf-8')
                report=audit.audit(args)
                self.assertEqual(report['mechanical_verdict'],'FAIL')
                self.assertIn('retained product draft differ',report['cases'][0]['errors'][0])


    def test_resource_successor_alias_changes_only_the_model_and_approval_identity(self):
        from unittest.mock import patch
        self.assertEqual(audit.MODEL, 'qwen3-30b-a3b-instruct-2507-iq3_xxs')
        wire, spans, document, prompt, schema = audit.expected_request(self.selected, self.frozen)
        fingerprint = audit.request_fingerprint(prompt, document, schema)
        with patch.object(audit, 'MODEL', 'qwen2.5-7b-instruct-q4_k_m'):
            prior, prior_spans, prior_document, prior_prompt, prior_schema = audit.expected_request(
                self.selected, self.frozen)
            prior_fingerprint = audit.request_fingerprint(prior_prompt, prior_document, prior_schema)
        self.assertEqual(dict(wire, model='qwen2.5-7b-instruct-q4_k_m'), prior)
        self.assertEqual((document, prompt, schema), (prior_document, prior_prompt, prior_schema))
        self.assertEqual(list(spans), list(prior_spans))
        self.assertNotEqual(fingerprint, prior_fingerprint)
        self.assertEqual(wire['max_tokens'], 1536)

    def test_retired_model_alias_cannot_be_relabelled_as_the_new_original_request(self):
        with tempfile.TemporaryDirectory(prefix='qwen3-alias-inert-') as tmp:
            root = Path(tmp)
            args = inert_cohort(root, self.frozen)
            request = audit.read(root/'case-01/request.json')
            request['model'] = 'qwen2.5-7b-instruct-q4_k_m'
            write(root/'case-01/request.json', request)
            report = audit.audit(args)
            self.assertEqual(report['mechanical_verdict'], 'FAIL')
            self.assertTrue(any('Original wire differs' in error
                                for error in report['cases'][0]['errors']))



    def test_moe_resource_keeps_the_exact_4b_protocol_and_only_changes_model_identity(self):
        from unittest.mock import patch
        wire, spans, document, prompt, schema = audit.expected_request(self.selected, self.frozen)
        fingerprint = audit.request_fingerprint(prompt, document, schema)
        with patch.object(audit, 'MODEL', 'qwen3-4b-instruct-2507-q8_0'):
            prior, prior_spans, prior_document, prior_prompt, prior_schema = audit.expected_request(
                self.selected, self.frozen)
            prior_fingerprint = audit.request_fingerprint(prior_prompt, prior_document, prior_schema)
        self.assertEqual(dict(wire, model='qwen3-4b-instruct-2507-q8_0'), prior)
        self.assertEqual((document, prompt, schema), (prior_document, prior_prompt, prior_schema))
        self.assertEqual(list(spans), list(prior_spans))
        self.assertNotEqual(fingerprint, prior_fingerprint)
        self.assertEqual(wire['max_tokens'], 1536)

    def test_original_4b_alias_cannot_be_relabelled_as_a_moe_first_response(self):
        with tempfile.TemporaryDirectory(prefix='qwen3-moe-alias-inert-') as tmp:
            root = Path(tmp)
            args = inert_cohort(root, self.frozen)
            request = audit.read(root/'case-01/request.json')
            request['model'] = 'qwen3-4b-instruct-2507-q8_0'
            write(root/'case-01/request.json', request)
            report = audit.audit(args)
            self.assertEqual(report['mechanical_verdict'], 'FAIL')
            self.assertTrue(any('Original wire differs' in error
                                for error in report['cases'][0]['errors']))

    def test_reasoning_rejects_nonprintable_unicode_without_repair(self):
        for bad in ('x\u00ad','x\u200b','x\u200d','x\u202e','x\ufeff','x\u2028',
                    'x\u0085','x\u00a0','x\r','x\r\n','x\t','x\x00','x\x7f','x\udfff'):
            for verdict in ('answer','abstain'):
                with self.subTest(bad=repr(bad),verdict=verdict):
                    value=copy.deepcopy(self.response)
                    value['audit']=dict(reasoning=bad,verdict=verdict)
                    before=copy.deepcopy(value)
                    with self.assertRaises((ValueError,UnicodeError)):self.inspect(value)
                    self.assertEqual(value,before)
        for valid in ('Valid LF\nSecond line.','ї中🙂','e\u0301 and é remain distinct.'):
            value=copy.deepcopy(self.response);value['audit']['reasoning']=valid
            self.assertEqual(self.inspect(value)['status'],'answer')
            self.assertEqual(value['audit']['reasoning'],valid)

    def test_reasoning_and_verdict_require_exact_string_types(self):
        class StringSubclass(str):
            pass
        for field,subclass_value in [('reasoning','Inert reasoning.'),('verdict','answer')]:
            for bad in (None,True,False,0,1,0.5,[],{},StringSubclass(subclass_value)):
                with self.subTest(field=field,bad=repr(bad)):
                    value=copy.deepcopy(self.response);value['audit'][field]=bad
                    with self.assertRaises(ValueError):self.inspect(value)

    def test_closed_verdict_is_not_inferred_or_normalized_from_reasoning(self):
        for bad in ('',' ','Answer','ANSWER','answer\n',' answer','abstain ',
                    'yes','no','established','unresolved'):
            value=copy.deepcopy(self.response);value['audit']['verdict']=bad
            with self.subTest(bad=repr(bad)),self.assertRaises(ValueError):self.inspect(value)
        value=copy.deepcopy(self.response)
        value['audit']['reasoning']='This inert reasoning contains the words missing and abstain.'
        self.assertEqual(self.inspect(value)['status'],'answer')
        value['audit']=dict(reasoning='This inert reasoning says answer and fully supported.',verdict='abstain')
        self.assertEqual(self.inspect(value),dict(status='abstain',claims=[],
            reason='The supplied excerpts do not establish the requested fact.'))
        reversed_members=dict(verdict=value['audit']['verdict'],reasoning=value['audit']['reasoning'])
        value['audit']=reversed_members
        self.assertEqual(self.inspect(value)['status'],'abstain')

    def test_saved_abstention_remains_localized_and_claimless(self):
        for mutation in (None,'claims','reason','status'):
            with self.subTest(mutation=mutation),tempfile.TemporaryDirectory(prefix='wire7-abstain-inert-') as tmp:
                root=Path(tmp);args=inert_cohort(root,self.frozen)
                folder=root/'case-02'
                envelope=audit.read(folder/'response.json')
                content=json.loads(envelope['choices'][0]['message']['content'])
                content['audit']['verdict']='abstain'
                envelope['choices'][0]['message']['content']=canonical(content)
                write(folder/'response.json',envelope)
                draft=audit.read(folder/'draft.json')
                previous_claims=copy.deepcopy(draft['claims'])
                draft.update(status='abstain',claims=[],reason='Надані уривки не підтверджують запитуваного факту.')
                if mutation=='claims':draft['claims']=previous_claims
                elif mutation=='reason':draft['reason']=content['audit']['reasoning']
                elif mutation=='status':draft['status']='answer'
                write(folder/'draft.json',draft)
                (folder/'draft.txt').write_text(rendered(draft),encoding='utf-8')
                before=(folder/'response.json').read_bytes()
                report=audit.audit(args)
                self.assertEqual(report['mechanical_verdict'],'PASS' if mutation is None else 'FAIL')
                self.assertEqual(report['independent_semantic_verdict'],'NOT_ASSESSED')
                self.assertEqual(report['model_calls_by_reviewer'],0)
                self.assertEqual((folder/'response.json').read_bytes(),before)
                if mutation is None:
                    self.assertEqual(report['cases'][1]['derived'],dict(status='abstain',claims=[],
                        reason='Надані уривки не підтверджують запитуваного факту.'))
                else:
                    self.assertTrue(any('retained product draft differ' in error
                                        for error in report['cases'][1]['errors']))

    def test_original_invalid_reasoning_rejection_is_retained_without_repair(self):
        with tempfile.TemporaryDirectory(prefix='wire7-unicode-rejection-inert-') as tmp:
            root=Path(tmp);args=inert_cohort(root,self.frozen)
            folder=root/'case-01'
            envelope=audit.read(folder/'response.json')
            content=json.loads(envelope['choices'][0]['message']['content'])
            content['audit']['reasoning']='Inert retained text ends in a soft hyphen.\u00ad'
            envelope['choices'][0]['message']['content']=canonical(content)
            write(folder/'response.json',envelope)
            for name in ('draft.json','draft.txt'):(folder/name).unlink()
            result=audit.read(root/'result.json')
            result['cases'][0].update(status='FAIL',error='Inert original reasoning was not printable.')
            write(folder/'result.json',result['cases'][0])
            result.update(status='FAIL',automatic_passes=9)
            write(root/'result.json',result)
            before=(folder/'response.json').read_bytes()
            report=audit.audit(args)
            row=report['cases'][0]
            self.assertEqual(row['mechanical_verdict'],'ORIGINAL_PRODUCT_REJECTION_RETAINED')
            self.assertFalse(row['complete_draft'])
            self.assertIsNone(row['derived'])
            self.assertTrue(any('reasoning' in error for error in row['protocol_errors']))
            self.assertEqual(report['original_status'],'FAIL')
            self.assertEqual(report['counts']['saved_reopened_drafts'],9)
            self.assertEqual(report['counts']['retained_protocol_failures'],1)
            self.assertEqual(report['independent_semantic_verdict'],'NOT_ASSESSED')
            self.assertEqual(report['model_calls_by_reviewer'],0)
            self.assertEqual((folder/'response.json').read_bytes(),before)
            self.assertFalse((folder/'draft.json').exists())


    def test_request_labels_preserve_exact_values_and_exclude_other_metadata(self):
        source=copy.deepcopy(self.selected['sources'][0])
        source['anchor']['metadata']=dict(author='PRIVATE_AUTHOR',volume='PRIVATE_VOLUME',
            title='  Українська e\u0301\t\r\nTitle  ',edition=None)
        before=copy.deepcopy(source)
        labels=audit.request_labels(source)
        self.assertEqual(labels,dict(title='  Українська e\u0301\t\r\nTitle  ',edition=None))
        self.assertNotIn('PRIVATE',canonical(labels))
        self.assertEqual(source,before)
        for row in self.selected['sources']:
            labels=audit.request_labels(row)
            self.assertEqual(labels['title'],row['anchor']['metadata']['title'])
            self.assertEqual(labels['edition'],row['anchor']['metadata']['edition'])
        self.assertTrue(all('Synthetic qualification work: ' in audit.request_labels(row)['title']
                            for row in self.selected['sources']))

    def test_request_label_scalar_utf8_and_per_field_bounds_are_not_repaired(self):
        for field in ('title','edition'):
            for valid in (None,'','  ','ї'*24000):
                source=copy.deepcopy(self.selected['sources'][0])
                source['anchor']['metadata'][field]=valid
                self.assertEqual(audit.request_labels(source)[field],valid)
            for invalid in (True,0,[],{},'x\x00','x\ud800','x'*24001):
                with self.subTest(field=field,invalid=repr(invalid)[:32]):
                    source=copy.deepcopy(self.selected['sources'][0])
                    source['anchor']['metadata'][field]=invalid
                    before=copy.deepcopy(source)
                    with self.assertRaises((ValueError,UnicodeError)):audit.request_labels(source)
                    self.assertEqual(source,before)

    def test_combined_original_quote_and_label_budget_24000_bytes_is_exact(self):
        def candidate(length):
            case,selected,receipt=fixture()
            original=case['sources'][0]
            original['text']='x'*length
            row=next(item for item in selected['sources']
                     if item['anchor']['identity']['edition_id']==original['id'])
            anchor=row['anchor'];digest=sha256(original['text'].encode()).hexdigest()
            anchor.update(raw_sha256=digest,raw_length=length,start=0,end=length,quote=original['text'])
            anchor['identity']['asset_sha256']=digest
            row['evidence_checksum']=sha256(canonical(dict(version=1,anchors=[anchor])).encode()).hexdigest()
            selected['sources'].sort(key=lambda item:canonical(item['anchor']))
            for number,item in enumerate(selected['sources'],1):item['key']=f'E{number}'
            receipt['bindings']=audit.expected_metadata(case)
            return case,selected,receipt
        case,selected,_=fixture()
        label_bytes=sum(len(canonical({field:row['anchor']['metadata'][field]
            for field in ('title','edition')}).encode('utf-8')) for row in selected['sources'])
        other_bytes=len(case['sources'][1]['text'].encode('utf-8'))
        length=24000-label_bytes-other_bytes
        self.assertGreater(length,0)
        for extra in (0,1):
            case,selected,receipt=candidate(length+extra)
            quote_bytes=sum(len(row['anchor']['quote'].encode('utf-8')) for row in selected['sources'])
            self.assertEqual(quote_bytes+label_bytes,24000+extra)
            self.assertLess(quote_bytes,24000)
            if extra:
                with self.assertRaisesRegex(ValueError,'byte bound'):
                    audit.source_checks(selected,case,receipt)
            else:
                sources,_=audit.source_checks(selected,case,receipt)
                self.assertEqual(len(sources),2)

    def test_relabelled_catalog_fails_even_with_recomputed_bindings_and_checksums(self):
        for field in ('title','edition'):
            for rewrite_receipt in (False,True):
                with self.subTest(field=field,rewrite_receipt=rewrite_receipt):
                    selected=copy.deepcopy(self.selected);receipt=copy.deepcopy(self.binding)
                    row=selected['sources'][0]
                    row['anchor']['metadata'][field]='Forged authenticated-looking label.'
                    row['evidence_checksum']=sha256(canonical(dict(version=1,
                        anchors=[row['anchor']])).encode()).hexdigest()
                    selected['sources'].sort(key=lambda item:canonical(item['anchor']))
                    for number,item in enumerate(selected['sources'],1):item['key']=f'E{number}'
                    if rewrite_receipt:
                        binding=next(item for item in receipt['bindings']
                            if item['source_id']==row['anchor']['identity']['edition_id'])
                        binding['catalog_'+field]='Forged authenticated-looking label.'
                    with self.assertRaises(ValueError):
                        audit.source_checks(selected,self.case,receipt)

    def test_retained_request_cannot_relabel_or_extend_source_metadata(self):
        for mutation in ('title','edition','author','missing-labels'):
            with self.subTest(mutation=mutation),tempfile.TemporaryDirectory(prefix='wire7-label-wire-inert-') as tmp:
                root=Path(tmp);args=inert_cohort(root,self.frozen)
                path=root/'case-01/request.json'
                request=audit.read(path);document=json.loads(request['messages'][1]['content'])
                row=document['sources'][0]
                if mutation=='missing-labels':row.pop('labels')
                else:row['labels'][mutation]='Forged or nonallowlisted metadata.'
                request['messages'][1]['content']=canonical(document)
                write(path,request);before=path.read_bytes()
                report=audit.audit(args)
                self.assertEqual(report['mechanical_verdict'],'FAIL')
                self.assertTrue(any('Original wire differs' in error for error in report['cases'][0]['errors']))
                self.assertEqual(report['independent_semantic_verdict'],'NOT_ASSESSED')
                self.assertEqual(report['model_calls_by_reviewer'],0)
                self.assertEqual(path.read_bytes(),before)


if __name__=='__main__':
    unittest.main(verbosity=2)
