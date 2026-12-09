"""Read-only parser/native-grammar checks; never starts a model or updates QA."""
import copy
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import types
import zipfile

from carr_library.assistant.models import canonical
from carr_library.citations.anchors import Anchor, Identity, Locator, Metadata, make_anchor
from carr_library.research import local_answers as current

BASE = '0aabd47d669eb08b510648dc3fe7056c9815f007'
REPO = Path(sys.argv[1]).resolve()
ORIGINALS = Path(sys.argv[2]).resolve()
OUTPUT = Path(sys.argv[3]).resolve()
OUTPUT.mkdir(parents=True, exist_ok=True)
old_source = subprocess.check_output(['git', 'show',
    BASE + ':carr-library/src/carr_library/research/local_answers.py'], cwd=REPO)
old = types.ModuleType('carr_library.research._historical_schema3_proof')
old.__package__ = 'carr_library.research'
sys.modules[old.__name__] = old
exec(compile(old_source, BASE + '/local_answers.py', 'exec'), old.__dict__)


def selected_from(data, module):
    data = copy.deepcopy(data)
    sources = []
    for row in data.pop('sources'):
        value = row.pop('anchor')
        value['identity'] = Identity(**value['identity'])
        value['locator'] = Locator(**value['locator'])
        value['metadata'] = Metadata(**value['metadata'])
        sources.append(module.ResearchSource(anchor=Anchor(**value), **row))
    return module.ResearchInput(sources=tuple(sources), **data)


def parse(module, raw, selected):
    try:
        status, _, _ = module._parse(raw, selected)
        return dict(accepted=True, status=status, error=None)
    except ValueError as exc:
        return dict(accepted=False, status=None, error=str(exc))


raw = 'The synthetic reed observation lasted 37 minutes. No temperature was recorded.'
anchor = make_anchor(Identity('synthetic-workspace', 'synthetic-edition',
    sha256(raw.encode()).hexdigest(), 'synthetic-revision'),
    Locator('logical_segment', 1), raw, 0, len(raw),
    Metadata('Synthetic author', 'Synthetic source'), text_verified=True)
native_cases, parser_cases = [], []
variants = [
    ('supported-answer', 'answer', [True], True, True),
    ('missing-only-abstention', 'abstain', [False], True, True),
    ('all-true-abstention-contradiction', 'abstain', [True], True, False),
    ('mixed-true-false-abstention', 'abstain', [True, False], True, False),
    ('mixed-false-true-abstention', 'abstain', [False, True], True, False),
    ('false-answer', 'answer', [False], False, False),
    ('eight-missing-parts', 'abstain', [False] * 8, True, True),
    ('eight-supported-parts', 'answer', [True] * 8, True, True),
]
for language in ('en', 'uk'):
    for mode in ('answer', 'summary'):
        for module, name in ((old, 'old3'), (current, 'new4')):
            selected = module.ResearchInput('synthetic-workspace', 'synthetic-topic',
                'Synthetic structural proof only', mode, language,
                (module.ResearchSource('E1', 'synthetic-evidence', 'a' * 64, anchor),))
            schema = json.loads(module.research_request(selected).response_schema)
            for label, status, flags, old_grammar, new_grammar in variants:
                parts = [dict(requirement=(f'Частина {n}?' if language == 'uk' else f'Part {n}?'),
                    source_id='E1', span_ids=['E1.1'], sufficient=flag)
                    for n, flag in enumerate(flags, 1)]
                claims = ([dict(text=('Синтетичне твердження.' if language == 'uk' else
                    'Synthetic claim.'), evidence=['E1'], covers=list(range(1, len(flags) + 1)))]
                    if status == 'answer' else [])
                document = dict(schema=module.SCHEMA, assessment=parts, status=status,
                    reason=module._abstention(language) if status == 'abstain' else '', claims=claims)
                document_text = canonical(document)
                identifier = f'{name}/{language}/{mode}/{label}'
                expected = old_grammar if module is old else new_grammar
                native_cases.append(dict(id=identifier, schema=schema,
                    document=document_text, expected=expected))
                parsed = parse(module, document_text, selected)
                expected_parser = expected and label != 'all-true-abstention-contradiction'
                assert parsed['accepted'] == expected_parser, (identifier, parsed)
                parser_cases.append(dict(id=identifier, expected=expected_parser, **parsed))

original_hashes = {}
artifact_hashes = {f'v{cohort}.zip': sha256((ORIGINALS / f'v{cohort}.zip').read_bytes()).hexdigest()
                   for cohort in range(1, 8)}


def read_original(relative):
    cohort, member = relative.split('/', 1)
    with zipfile.ZipFile(ORIGINALS / (cohort + '.zip')) as archive:
        return archive.read(member)


replay = []
for cohort in range(1, 8):
    for number in range(1, 11):
        directory = ORIGINALS / f'v{cohort}' / 'actual' / f'case-{number:02d}'
        files = {}
        for filename in ('input.json', 'request.json', 'response.json', 'result.json'):
            path = directory / filename
            relative = str(path.relative_to(ORIGINALS))
            data = read_original(relative)
            digest = sha256(data).hexdigest()
            original_hashes[relative] = digest
            files[filename] = json.loads(data)
        selected_old = selected_from(files['input.json'], old)
        selected_new = selected_from(files['input.json'], current)
        actual = files['response.json']['choices'][0]['message']['content']
        request = files['request.json']
        old_request = old.research_request(selected_old)
        assert request['response_format']['schema'] == json.loads(old_request.response_schema)
        assert request['messages'][0]['content'] == old_request.system_text
        assert request['messages'][1]['content'] == old_request.text
        assert files['response.json']['system_fingerprint'] == 'b6000-4762ad73'
        old_parsed = parse(old, actual, selected_old)
        new_parsed = parse(current, actual, selected_new)
        assert not new_parsed['accepted']
        identifier = f'original-v{cohort}-case-{number:02d}'
        native_cases.append(dict(id=identifier + '/original-schema3',
            schema=request['response_format']['schema'], document=actual, expected=True))
        native_cases.append(dict(id=identifier + '/new-schema4-unchanged-output',
            schema=json.loads(current.research_request(selected_new).response_schema),
            document=actual, expected=False))
        diagnostic = None
        if not old_parsed['accepted']:
            # A separate counterfactual parser/grammar input, never a response
            # replacement: only the version changes so it tests the branch
            # constraint rather than the deliberately incompatible version.
            diagnostic_document = json.loads(actual)
            assert diagnostic_document['status'] == 'abstain'
            assert all(item['sufficient'] for item in diagnostic_document['assessment'])
            diagnostic_document['schema'] = current.SCHEMA
            diagnostic_raw = canonical(diagnostic_document)
            diagnostic = parse(current, diagnostic_raw, selected_new)
            assert not diagnostic['accepted'] and 'sufficiency assessment' in diagnostic['error']
            native_cases.append(dict(id=identifier + '/diagnostic-version-only-copy-not-model-output',
                schema=json.loads(current.research_request(selected_new).response_schema),
                document=diagnostic_raw, expected=False))
        replay.append(dict(id=identifier, model=files['response.json']['model'],
            system_fingerprint=files['response.json']['system_fingerprint'],
            original_result=files['result.json']['status'],
            original_automatic_pass=files['result.json'].get('all_automatic_checks_pass', False),
            old_parser=old_parsed, new_parser_unchanged_output=new_parsed,
            diagnostic_version_only_copy_parser=diagnostic,
            schema_sha256=sha256(old_request.response_schema.encode()).hexdigest(),
            prompt_sha256=sha256(old_request.system_text.encode()).hexdigest(),
            input_sha256=original_hashes[str((directory / 'input.json').relative_to(ORIGINALS))],
            response_sha256=original_hashes[str((directory / 'response.json').relative_to(ORIGINALS))]))

for relative, digest in original_hashes.items():
    assert sha256(read_original(relative)).hexdigest() == digest
for filename, digest in artifact_hashes.items():
    assert sha256((ORIGINALS / filename).read_bytes()).hexdigest() == digest
summary = dict(scope='SOURCE_PROTOCOL_ONLY_NO_MODEL_INFERENCE_OR_QUALITY_RELABEL',
    parent_sha=BASE, old_source_sha256=sha256(old_source).hexdigest(),
    current_source_sha256=sha256(Path(current.__file__).read_bytes()).hexdigest(),
    synthetic_parser_cases=len(parser_cases), synthetic_parser_expected_results=True,
    original_model_calls_replayed=len(replay), new_model_calls=0,
    original_artifact_files_verified_unchanged=len(original_hashes),
    original_cohort_artifact_sha256=artifact_hashes,
    old_parser_accepted=sum(row['old_parser']['accepted'] for row in replay),
    new_parser_accepted_unchanged_schema3=0,
    original_automatic_pass=sum(row['original_automatic_pass'] for row in replay),
    original_failed_cases=[row['id'] for row in replay if not row['original_automatic_pass']],
    original_parser_rejected=[row for row in replay if not row['old_parser']['accepted']],
    quality='NOT_RUN; existing original failures retain their status')
minimal_case = next(row for row in native_cases
    if row['id'] == 'new4/en/answer/missing-only-abstention')
false_item = minimal_case['schema']['anyOf'][1]['properties']['assessment']['items']
boolean_item = copy.deepcopy(false_item)
boolean_item['properties']['sufficient'] = dict(type='boolean')
false_bytes = len(canonical(false_item).encode())
boolean_bytes = len(canonical(boolean_item).encode())
tuple_bound = dict(source_case=minimal_case['id'], sources=1, spans=1,
    fixed_tuple_variants=sum(range(1, 9)), repeated_items=sum(n*n for n in range(1, 9)),
    false_item_occurrences=36, arbitrary_boolean_item_occurrences=168,
    false_item_bytes=false_bytes, arbitrary_boolean_item_bytes=boolean_bytes,
    item_content_only_lower_bound_bytes=36*false_bytes+168*boolean_bytes,
    existing_schema_limit_bytes=65536,
    excludes='All array, union, root, claim, status and reason overhead',
    false_item=false_item, arbitrary_boolean_item=boolean_item)
assert tuple_bound['item_content_only_lower_bound_bytes'] > tuple_bound['existing_schema_limit_bytes']
for filename, value in (('native-cases.json', native_cases),
                        ('synthetic-parser-results.json', parser_cases),
                        ('original70-replay.json', replay),
                        ('original-file-hashes.json', original_hashes),
                        ('schema-size-bound.json', tuple_bound),
                        ('summary.json', summary)):
    (OUTPUT / filename).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
print(json.dumps(summary, ensure_ascii=False, indent=2))
