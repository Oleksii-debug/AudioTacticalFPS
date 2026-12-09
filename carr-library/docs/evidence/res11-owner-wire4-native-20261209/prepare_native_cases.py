"""Bounded synthetic native/parser proof for one exact grouped-wire source.

No provider, model, transport, fixture corpus, or frozen quality campaign is used.
Run with PYTHONPATH=src:. from carr-library; arguments: repository, output dir.
"""
import copy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import types

from carr_library.assistant.models import canonical
from carr_library.citations.anchors import Identity, Locator, Metadata, make_anchor

SOURCE = 'a26b7887611bc7c56df898ca7ec881c2ed048d55'
SOURCE_PATH = 'carr-library/src/carr_library/research/local_answers.py'
SOURCE_BLOB = 'ebf954cf0e535ad835e798e203794ac0bfa25323'
REPO = Path(sys.argv[1]).resolve()
OUTPUT = Path(sys.argv[2]).resolve()
OUTPUT.mkdir(parents=True, exist_ok=True)
blob = subprocess.check_output(['git', 'rev-parse', SOURCE + ':' + SOURCE_PATH],
                               cwd=REPO, text=True).strip()
assert blob == SOURCE_BLOB
source_bytes = subprocess.check_output(['git', 'show', SOURCE + ':' + SOURCE_PATH], cwd=REPO)
module = types.ModuleType('carr_library.research._a26b_native_proof')
module.__package__ = 'carr_library.research'
sys.modules[module.__name__] = module
exec(compile(source_bytes, SOURCE + '/' + SOURCE_PATH, 'exec'), module.__dict__)


def source(key, raw):
    digest = sha256(raw.encode()).hexdigest()
    anchor = make_anchor(Identity('synthetic-workspace', 'edition-' + key, digest,
        'synthetic-revision-' + key), Locator('logical_segment', 1), raw, 0, len(raw),
        Metadata('Synthetic author', 'Synthetic source ' + key), text_verified=True)
    return module.ResearchSource(key, 'synthetic-evidence-' + key, digest, anchor)


sources = (source('E1', 'The synthetic reed observation lasted 37 minutes.'),
           source('E2', 'The revised synthetic reed observation lasted 14 minutes.'))
schemas, cases, native_inputs, parser_results, prompt_hashes = {}, [], [], [], {}

for language in ('en', 'uk'):
    for mode in ('answer', 'summary'):
        selected = module.ResearchInput('synthetic-workspace', 'synthetic-topic',
            'Compare the supplied synthetic observations.', mode, language, sources)
        request = module.research_request(selected)
        schema = json.loads(request.response_schema)
        schema_hash = sha256(request.response_schema.encode()).hexdigest()
        assert schema_hash not in schemas or schemas[schema_hash] == schema
        schemas[schema_hash] = schema
        prompt_hashes[language + '/' + mode] = sha256(request.system_text.encode()).hexdigest()

        def part(number=1, sufficient=True, source_keys=('E1',)):
            return dict(requirement=(f'Частина {number}?' if language == 'uk' else f'Part {number}?'),
                evidence=[dict(source_id=key, span_ids=[key + '.1']) for key in source_keys],
                sufficient=sufficient)

        def document(status, parts, missing=None):
            evidence = sorted({ref['source_id'] for item in parts for ref in item['evidence']})
            claims = ([dict(text=('Синтетичне структурне твердження.' if language == 'uk'
                else 'Synthetic structural claim.'), evidence=evidence or ['E1'],
                covers=list(range(1, min(len(parts), 8) + 1)) or [1])]
                if status == 'answer' else [])
            return dict(schema=module.SCHEMA, assessment=dict(parts=parts, missing=missing),
                status=status, claims=claims,
                reason=module._abstention(language) if status == 'abstain' else '')

        matrix = [
            ('supported-answer-one-source', document('answer', [part()]), True),
            ('supported-answer-joint-sources', document('answer', [part(source_keys=('E1', 'E2'))]), True),
            ('abstain-missing-only', document('abstain', [], part(sufficient=False)), True),
            ('abstain-supported-plus-missing', document('abstain', [part()],
                part(2, False, ('E2',))), True),
            ('abstain-multiple-missing', document('abstain', [part(1, False)],
                part(2, False, ('E2',))), True),
            ('reject-all-true-abstain-missing-null', document('abstain', [part()]), False),
            ('reject-abstain-missing-marked-true', document('abstain', [part()],
                part(2, True, ('E2',))), False),
            ('reject-answer-with-missing-false', document('answer', [part()],
                part(2, False, ('E2',))), False),
            ('reject-answer-false-part', document('answer', [part(sufficient=False)]), False),
            ('answer-eight-parts', document('answer', [part(n) for n in range(1, 9)]), True),
            ('reject-answer-nine-parts', document('answer', [part(n) for n in range(1, 10)]), False),
            ('abstain-eight-total', document('abstain', [part(n) for n in range(1, 8)],
                part(8, False, ('E2',))), True),
            ('reject-abstain-nine-total', document('abstain', [part(n) for n in range(1, 9)],
                part(9, False, ('E2',))), False),
            ('abstain-eight-missing-parts', document('abstain',
                [part(n, False) for n in range(1, 8)], part(8, False, ('E2',))), True),
            ('reject-answer-empty-parts', document('answer', []), False),
        ]
        borrowed_answer = document('answer', [part()])
        borrowed_answer['assessment']['parts'][0]['evidence'][0]['span_ids'] = ['E2.1']
        borrowed_missing = document('abstain', [], part(sufficient=False))
        borrowed_missing['assessment']['missing']['evidence'][0]['span_ids'] = ['E2.1']
        matrix += [('reject-answer-borrowed-source-span', borrowed_answer, False),
                   ('reject-abstain-borrowed-source-span', borrowed_missing, False)]
        for label, value, expected in matrix:
            identifier = language + '/' + mode + '/' + label
            raw = canonical(value)
            try:
                parsed_status, _, _ = module._parse(raw, selected)
                accepted, error = True, None
            except ValueError as exc:
                accepted, parsed_status, error = False, None, str(exc)
            parser_results.append(dict(id=identifier, accepted=accepted, expected=expected,
                pass_expected=accepted == expected, status=parsed_status, error=error))
            cases.append(dict(id=identifier, language=language, mode=mode,
                schema_sha256=schema_hash, document=raw, expected=expected))
            native_inputs.append(dict(id=identifier, schema=schema, document=raw, expected=expected))

assert len(cases) == len({row['id'] for row in cases}) == 68
assert len(schemas) == 2
for name, value in (('schemas.json', schemas), ('native-input.json', native_inputs)):
    (OUTPUT / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
for name, rows in (('cases.jsonl', cases), ('parser-results.jsonl', parser_results)):
    (OUTPUT / name).write_text(''.join(canonical(row) + '\n' for row in rows))
binding = dict(scope='EXACT_SOURCE_STRUCTURAL_PROOF_ONLY', source_commit=SOURCE,
    source_tree=subprocess.check_output(['git', 'rev-parse', SOURCE + '^{tree}'],
                                       cwd=REPO, text=True).strip(),
    source_path=SOURCE_PATH, source_blob=blob, source_sha256=sha256(source_bytes).hexdigest(),
    wire=module.SCHEMA, assessment_reference='grouped_source_span_ids',
    schema_sha256_by_language={language: next(row['schema_sha256'] for row in cases
        if row['language'] == language) for language in ('en', 'uk')},
    prompt_sha256_by_language_and_mode=prompt_hashes,
    synthetic_cases=len(cases), unique_case_ids=len({row['id'] for row in cases}),
    expected_accepts=sum(row['expected'] for row in cases),
    expected_rejections=sum(not row['expected'] for row in cases),
    parser_expected_results=sum(row['pass_expected'] for row in parser_results),
    new_model_calls=0, corpus_files_read=0,
    quality='NOT_RUN; structural cases do not establish factual answer quality')
(OUTPUT / 'source-binding.json').write_text(json.dumps(binding, indent=2) + '\n')
print(json.dumps(binding, indent=2))
if any(not row['pass_expected'] for row in parser_results):
    raise SystemExit('Canonical parser disagrees with a synthetic expected result')
